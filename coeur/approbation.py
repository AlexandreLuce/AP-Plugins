"""Le garant : aucun plugin n'entre dans AudioPiTx ou AudioPiRx sans être approuvé, et une approbation veut dire « examiné, il ne
perturbe pas le cœur de ce projet ».

Examen, en trois parties :
    code      ce qu'un plugin ne fait jamais : commande système hors de la liste, priorité temps réel, signal à un autre programme,
              chemin hors de ses dossiers ; dans un fichier inclus par le moteur, rien qui puisse bloquer le son
    contrat   il ne demande que ce que ce projet offre (controle.py)
    mesures   sur le banc, avec tous les autres plugins : réglages du cœur, flux audio et fichiers des autres intacts ; processeur,
              mémoire et requêtes sous les limites ; aucun autre plugin arrêté

approbations.json garde, par plugin et par projet, l'empreinte exacte de ce qui a été examiné : un octet change, l'approbation tombe.
Celui qui a écrit un plugin ne l'approuve pas lui-même. L'examen ne voit pas tout : « motif » dit ce qui a été relu et essayé."""
import ast, hashlib, json, os, re, sys, threading, time

from . import contrat, controle
from .source import HOTES, ROOT, Erreur, ecrire, fiche, generer, git, lire, plugins, sources, versions

FICHIER = os.path.join(ROOT, "coeur", "approbations.json")
COMMANDES = {"aplay", "bluetoothctl", "busctl", "ffmpeg", "flac"}        # une de plus : à décider ici, pas dans un plugin
INTERDITS = {
    r"os\.(system|popen|kill|killpg|nice|setpriority|sched_\w+|exec\w*|spawn\w*|posix_spawn\w*|chown|setuid|setgid|mknod|symlink|link)":
        "commande par interpréteur, signal à un autre programme ou priorité",
    r"signal\.pthread_kill|ctypes\..*|(builtins\.)?(eval|exec|compile|__import__)": "code ou appel système que l'examen ne peut pas suivre",
    r"subprocess\.(getoutput|getstatusoutput)": "commande par interpréteur",
    r"gc\.disable|sys\.setswitchinterval": "réglage de Python qui prend du temps aux autres"}
# Chemins lus en dehors des dossiers du plugin, tous en lecture (le SDK donne les siens)
CHEMINS = re.compile(r"/(dev/(\Z|snd/|input/|lirc|shm\Z)|proc/(net/route|asound/|self/)|sys/class/(rc|net|bluetooth)/|etc/machine-id\Z"
                     r"|var/lib/dbus/machine-id\Z)")
SYSTEME = re.compile(r"/(etc|boot|opt|usr|var|run|dev|sys|proc|home|root|tmp|mnt|media|srv|lib|bin|sbin)(/|\Z)")
MOTEUR = re.compile(r"\b(printf|fprintf|puts|fopen|fwrite|system|popen|fork|exec[lv]\w*|sleep|usleep|nanosleep|pthread_mutex_lock|sem_wait"
                    r"|malloc|calloc|realloc|free|exit|abort|write|unlink|kill|sched_\w+|rand)\s*\(")
# Par plugin, au repos sur le banc avec du son. Un Pi 2 est environ dix fois plus lent que le PC où ces limites ont été réglées.
LIMITES = {"processeur": 8.0, "memoire": 120.0, "requetes": 12.0}
# Au repos : un plugin qui se prépare à son premier démarrage (sons du kit du sampler) a ce temps, en secondes, pour se calmer ; passé ce
# délai, il est mesuré tel qu'il est. Ce qu'il a pris est noté. Accord de l'utilisateur, 2027-01-01.
PREPARATION = 45.0
UNITES = {"processeur": "% d'un cœur de ce PC", "memoire": "Mo", "requetes": "requêtes/s à la page"}


# ---------------------------------------------------------------- code
def constantes(arbre):
    """{nom : texte} des constantes du module."""
    return {t.id: n.value.value for n in arbre.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
            and isinstance(n.value.value, str) for t in n.targets if isinstance(t, ast.Name)}


def code_python(rel, texte):
    """Ce que ce programme fait et qu'un plugin ne doit pas faire."""
    arbre = ast.parse(texte)
    noms = constantes(arbre)
    docs = {id(n.body[0].value) for n in ast.walk(arbre) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
            and isinstance(n.body[0], ast.Expr)}
    alias = {}
    for n in ast.walk(arbre):
        if isinstance(n, ast.ImportFrom) and n.module in ("os", "subprocess", "ctypes", "signal", "gc", "sys"):
            alias.update({a.asname or a.name: f"{n.module}.{a.name}" for a in n.names})
        elif isinstance(n, ast.Import):
            alias.update({a.asname: a.name for a in n.names if a.asname})
            if any(a.name.split(".")[0] == "ctypes" for a in n.names):
                yield f"{rel}:{n.lineno} : ctypes : appel système que l'examen ne peut pas suivre"
    for n in ast.walk(arbre):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and SYSTEME.match(n.value) and not CHEMINS.match(n.value):
            yield f"{rel}:{n.lineno} : chemin « {n.value[:60]} » hors des dossiers du plugin"
        if not isinstance(n, ast.Call):
            continue
        f = ast.unparse(n.func)
        tete, _, reste = f.partition(".")
        f = alias.get(tete, tete) + ("." + reste if reste else "")
        for motif, quoi in INTERDITS.items():
            if re.fullmatch(motif, f) and not (f == "__import__" and n.args and isinstance(n.args[0], ast.Constant)):
                yield f"{rel}:{n.lineno} : {f} : {quoi}"
        if re.fullmatch(r"subprocess\.(run|Popen|call|check_call|check_output)|asyncio\.create_subprocess_(exec|shell)", f):
            if f.endswith("_shell") or any(k.arg == "shell" and not (isinstance(k.value, ast.Constant) and not k.value.value) for k in n.keywords):
                yield f"{rel}:{n.lineno} : commande par interpréteur"
                continue
            a = n.args[0] if n.args else next((k.value for k in n.keywords if k.arg == "args"), None)
            a = a.elts[0] if isinstance(a, (ast.List, ast.Tuple)) and a.elts else a
            cmd = a.value if isinstance(a, ast.Constant) else noms.get(getattr(a, "id", None))
            if cmd is None and isinstance(a, ast.Name):         # FFMPEG = shutil.which("ffmpeg") or …
                m = re.search(rf'^{re.escape(a.id)} = shutil\.which\("([\w.-]+)"\)', texte, re.M)
                cmd = m.group(1) if m else None
            if cmd is None or os.path.basename(str(cmd)) not in COMMANDES:
                yield f"{rel}:{n.lineno} : commande « {cmd or ast.unparse(a)[:50] if a is not None else '?'} » non admise ({', '.join(sorted(COMMANDES))})"


def code_moteur(rel, texte):
    """Fichier inclus par le moteur : exécuté dans sa boucle temps réel, il ne doit ni attendre, ni allouer, ni écrire."""
    nu = re.sub(r"/\*.*?\*/|//[^\n]*|\"(?:\\.|[^\"\\])*\"", lambda m: "\n" * m.group().count("\n"), texte, flags=re.S)
    for n, ligne in enumerate(nu.splitlines(), 1):
        for m in MOTEUR.finditer(ligne):
            yield f"{rel}:{n} : {m.group(1)}() dans la boucle du moteur : peut couper le son"


def code(pid, fichiers):
    bad = []
    for rel, b in fichiers.items():
        if rel.startswith(pid + "/") and rel.endswith((".py", ".h", ".c")) and not (pid == "sdk"):
            try:
                bad += (code_python if rel.endswith(".py") else code_moteur)(rel, b.decode("utf-8"))
            except (SyntaxError, UnicodeDecodeError) as e:
                bad.append(f"{rel} : {e}")
        elif rel.startswith(pid + "/") and re.search(r"\.(so|dll|exe|bin|elf|o|a|pyc|whl|zip|gz)\Z", rel):
            bad.append(f"{rel} : fichier compilé ou archive, impossible à examiner")
    return bad


# ---------------------------------------------------------------- mesures
def usage(proc):
    """(secondes de processeur, Mo) d'un programme du banc."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes as w
        t = [w.FILETIME() for _ in range(4)]
        ctypes.windll.kernel32.GetProcessTimes(w.HANDLE(int(proc._handle)), *map(ctypes.byref, t))
        s = sum((x.dwHighDateTime << 32) + x.dwLowDateTime for x in t[2:]) / 1e7
        m = (ctypes.c_size_t * 10)()
        m[0] = ctypes.sizeof(m)
        ctypes.windll.kernel32.K32GetProcessMemoryInfo(w.HANDLE(int(proc._handle)), ctypes.byref(m), ctypes.sizeof(m))
        return s, m[2] / 1e6
    with open(f"/proc/{proc.pid}/stat") as f:
        c = f.read().rsplit(")", 1)[1].split()
    return (int(c[11]) + int(c[12])) / os.sysconf("SC_CLK_TCK"), int(c[21]) * os.sysconf("SC_PAGE_SIZE") / 1e6


def releve(page):
    """{fichier : empreinte} de ce qui n'appartient à aucun plugin, ou à un seul (« run » et « etat » : (dossier, …))."""
    out = {}
    for d, _, noms in os.walk(page.dossier):
        for f in noms:
            rel = os.path.relpath(os.path.join(d, f), page.dossier).replace(os.sep, "/")
            if rel.split("/")[0] in ("run", "etat", "journal", "audio") or rel.endswith((".banc", "-level")) or "__pycache__" in rel:
                continue
            try:
                out[rel] = hashlib.sha256(lire(os.path.join(page.dossier, *rel.split("/"))) or b"").hexdigest()
            except OSError:
                pass
    return out


def preparation(la, patience):
    """Attend que le processeur de chacun soit sous la limite. {plugin : (secondes, % au plus)} de ceux qu'il a fallu attendre."""
    out, t0, pas = {}, time.monotonic(), min(3.0, patience)
    while time.monotonic() - t0 < patience:
        u, t = {p: usage(q.proc)[0] for p, q in la.items() if q.proc.poll() is None}, time.monotonic()
        time.sleep(pas)
        dt = time.monotonic() - t
        pris = {p: 100 * (usage(la[p].proc)[0] - s) / dt for p, s in u.items() if la[p].proc.poll() is None}
        hauts = {p: v for p, v in pris.items() if v > LIMITES["processeur"]}
        if not hauts:
            break
        for p, v in hauts.items():
            out[p] = (round(time.monotonic() - t0), round(max(v, out.get(p, (0, 0))[1]), 1))
    return out


def mesurer(page, duree=8.0, patience=PREPARATION):
    """{plugin : (défauts, mesures)} ; None pour un plugin qui ne peut pas tourner ici. Ce qui touche aux autres est surveillé dès la
    préparation."""
    fin = time.monotonic() + 25
    vivants = lambda: {p: q for p, q in page.plugins.items() if q.proc.poll() is None}                    # noqa: E731
    while time.monotonic() < fin and any(not q.statut() for q in vivants().values()):
        time.sleep(0.2)
    time.sleep(2)                           # fin des démarrages
    la, avant, eq, zones = vivants(), releve(page), dict(page.eq), dict(page.zones)
    prep = preparation(la, patience)
    with page.verrou:
        page.appels.clear()
    u0, t0 = {p: usage(q.proc) for p, q in la.items() if q.proc.poll() is None}, time.monotonic()
    time.sleep(duree)
    dt = time.monotonic() - t0
    out, communs = {}, []
    if page.eq != eq or page.zones != zones:
        change = [k for k in {**eq, **zones} if {**page.eq, **page.zones}.get(k) != {**eq, **zones}[k]]
        communs.append(f"réglages du cœur changés sans qu'on le demande : {', '.join(change[:8])}")
    if page.moteur.abime or not page.moteur.intact():
        communs.append("flux audio du moteur abîmé")
    for rel in sorted(set(avant) ^ set(releve(page)) | {r for r, e in releve(page).items() if avant.get(r) not in (None, e)}):
        communs.append(f"fichier d'un autre changé : {rel}")
    for pid, q in page.plugins.items():
        if pid not in la:
            out[pid] = None if q.manque() else ([f"arrêté (code {q.proc.returncode})"], {})
            continue
        if q.proc.poll() is not None:
            out[pid] = ([f"arrêté pendant les mesures (code {q.proc.returncode})"], {})
            continue
        s, mo = usage(q.proc)
        ecrits = page.ecrits.get(pid, [])
        v = {"processeur": round(100 * (s - u0[pid][0]) / dt, 1), "memoire": round(mo, 1), "requetes": round(page.appels.get(pid, 0) / dt, 1)}
        if pid in prep:
            v["preparation"] = "{} s, {} % au plus".format(*prep[pid])
        bad = [f"{k} : {v[k]} {UNITES[k]}, limite {LIMITES[k]:g}" for k in LIMITES if v[k] > LIMITES[k]]
        if ecrits:
            bad.append(f"écrit des réglages du cœur au démarrage ou au repos : {', '.join(ecrits[:6])}")
        bad += list(dict.fromkeys(page.refus.get(pid, [])))
        out[pid] = (bad + communs, v)
    return out


# ---------------------------------------------------------------- examen et approbation
def empreinte(pid, fichiers):
    h = hashlib.sha256()
    for rel in sorted(r for r in fichiers if r.startswith(pid + "/")):
        h.update(rel.encode() + b"\0" + hashlib.sha256(fichiers[rel]).digest())
    return h.hexdigest()


def lues(ref=None):
    """Approbations du dossier de travail, ou de ce commit."""
    b = git("show", f"{ref}:coeur/approbations.json", brut=True) if ref else lire(FICHIER)
    return json.loads(b) if b else {}


def manquantes(hote, src, ref=None):
    """[(plugin, pourquoi)] des plugins livrés à ce projet et pas approuvés tels qu'ils sont."""
    f, a, out = generer(hote, src), lues(ref), []
    v = versions(f)
    for pid in sorted({r.split("/")[0] for r in f}):
        x = a.get(pid, {}).get(hote)
        if not x:
            out.append((pid, f"{v.get(pid)} jamais approuvé"))
        elif x["empreinte"] != empreinte(pid, f):
            out.append((pid, f"changé depuis son approbation ({x['version']})"))
    return out


def examiner(hotes, voulus=(), dire=print):
    """{(projet, plugin) : (défauts, mesures ou None)}. Tous les plugins tournent ensemble, même si un seul est examiné."""
    from . import banc, epreuve
    src, out = sources(), {}
    pages, (rang, verrou) = [], banc.rang_libre()
    try:
        for h in hotes:
            f, c = generer(h, src, ("livre", "essai")), contrat.charger(h)
            sdk = controle.noms_sdk(f[f"sdk/{HOTES[h].lower()}_plugin.py"].decode())
            ids = [p for p in plugins(src) if fiche(src, p)[h] != "absent"]
            page = banc.Page(h, ids, source=lambda: src, rang=rang)
            pages.append((h, page))
            for pid in ids:
                if not voulus or pid in voulus:
                    out[h, pid] = (code(pid, f) + controle.un_plugin(pid, f, c, sdk), None)
        for _, page in pages:
            page.demarrer()
        for h, page in pages:               # l'un après l'autre : le banc de l'autre tourne aussi, comme une charge de plus
            for pid, r in mesurer(page).items():
                if (h, pid) in out and r is not None:
                    out[h, pid] = (out[h, pid][0] + r[0], r[1])
        # mesures finies : commandes mal faites et réglages abîmés (epreuve.py), les deux projets à la fois
        durs = {}
        fils = [threading.Thread(target=lambda h=h, page=page: durs.update({h: epreuve.malmener(page, voulus)})) for h, page in pages]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        for (h, pid), (bad, v) in out.items():
            dur, note = durs.get(h, {}).get(pid, (["épreuve des commandes et des réglages pas faite"], ""))
            if v and note is None:                       # mesuré, donc il tournait
                dur = [*dur, "arrêté tout seul, après ses mesures"]
            out[h, pid] = (bad + dur, {**v, "epreuve": note} if v else v)
    finally:
        for _, page in pages:
            page.arreter()
        verrou.close()
    for h in hotes:
        dire(f"== {HOTES[h]}")
        for (hh, pid), (bad, v) in out.items():
            if hh == h:
                m = "pas mesurable sur ce PC" if v is None else f"{v.get('processeur')} %, {v.get('memoire')} Mo, {v.get('requetes')} req/s" if v else ""
                m += f" ; préparation : {v['preparation']}" if v and v.get("preparation") else ""
                m += f" ; {v['epreuve']}" if v and v.get("epreuve") else ""
                dire(f"{'REFUS' if bad else 'ok':6}{pid:16}{m}")
                for x in bad:
                    dire(f"      {x}")
    return out


def approuver(hotes, voulus, motif, dire=print):
    """Examine, puis note l'approbation de chaque plugin sans défaut. Un plugin refusé garde son ancienne approbation, qui ne vaut plus."""
    if len(motif or "") < 15:
        raise Erreur("--motif \"…\" : dire ce qui a été relu et où c'est essayé (15 caractères au moins)")
    src = sources()
    if set(voulus) - {*plugins(src), "sdk"}:
        raise Erreur(f"plugin inconnu : {', '.join(sorted(set(voulus) - {*plugins(src), 'sdk'}))}")
    r, a, rates = examiner(hotes, voulus, dire), lues(), 0
    for h in hotes:
        f = generer(h, src, ("livre", "essai"))
        v = versions(f)
        if not voulus or "sdk" in voulus:   # jugé par les plugins : tous ont tourné avec lui
            r[h, "sdk"] = ([x for (hh, _), (bad, _) in r.items() if hh == h for x in bad], None)
        for (hh, pid), (bad, m) in r.items():
            if hh != h or (pid != "sdk" and fiche(src, pid)[h] != "livre"):
                continue
            if bad:
                rates += 1
                continue
            a.setdefault(pid, {})[h] = {"version": v[pid], "empreinte": empreinte(pid, f), "date": time.strftime("%Y-%m-%d"), "motif": motif,
                                        "mesures": m if m else "faites par les plugins" if pid == "sdk" else f"pas faites sous {sys.platform} : voir la CI"}
    ecrire(os.path.dirname(FICHIER), {"approbations.json": (json.dumps(dict(sorted(a.items())), indent=1, ensure_ascii=False) + "\n").encode()})
    dire(f"\n{rates} refus" if rates else "\nTout est approuvé")
    return int(bool(rates))


def lister(ref=None, dire=print):
    src, mal = sources(ref), 0
    for h, nom in HOTES.items():
        for pid, pourquoi in manquantes(h, src, ref):
            dire(f"{nom} : {pid} : {pourquoi}")
            mal += 1
    dire(f"{mal} approbation(s) manquante(s)" if mal else "tous les plugins livrés sont approuvés, tels qu'ils sont")
    return int(bool(mal))
