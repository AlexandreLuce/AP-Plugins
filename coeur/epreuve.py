"""Épreuve d'un plugin qui tourne au banc : des commandes mal faites par sa page et sa prise locale, puis des réglages enregistrés
abîmés. Il doit répondre à chacune, garder tous ses fils, et redémarrer.

Où frapper se lit dans son programme : chemins « /api/… », en-tête « X-… », clés des commandes, fichiers JSON de STATE_DIR. Une
commande qui n'est lue qu'avec d'autres clés bien choisies échappe donc à l'épreuve : elle aide la relecture, sans la remplacer.

Laissé de côté exprès : un fichier de réglages imbriqué des milliers de fois. autoeq, midi et zerotier ne démarrent pas avec, mais ils
écrivent ces fichiers eux-mêmes, et ni une carte abîmée ni une écriture coupée ne donne cela."""
import ast, http.client, json, os, re, socket, threading, time, traceback
from urllib.parse import quote

from .source import lire

ENORME = "1" + "0" * 400
MAUVAIS = (ENORME, "1e999", "NaN", "-1", '""', "[]", "{}", "null", "true", f"[{ENORME}]", '"' + "é" * 300 + '"')
ENTIERS = ("", "[", "[]", "null", "3", '"x"', "[" * 4000, '{"a":' * 700, ENORME)                  # corps entier
CASSES = (b"", b"\0" * 512, b'{"a":', b'{"a": "\xff\xfe', b"[]", b"null")                        # fichier entier : écriture coupée, carte abîmée
MIDI = (b"", b"m", b"m\x90", b"m\xc0\x7f", b"m\x90\x80\x80", b"m\x90\xff\xff", b"m\xb0\x7f\x7f", b"m\xe0\x00", b"m\xf0\x01", b"m" + b"\x90" * 3000, b"x", b"j",
        b"j\xff\xfe")                                     # prise locale : « m » et des octets MIDI, « j » et une commande
REFUSE = {401, 403, 404, 405}                            # la requête n'est pas arrivée jusqu'à la commande
TEMPS = 15.0                                             # s de commandes par chemin, au plus
MOT = re.compile(r"[A-Za-z_][\w-]{0,23}\Z")


def proches(a, depart):
    """Fonctions du programme appelées depuis celles-ci, de proche en proche, d'après leur nom."""
    toutes = {n.name: n for n in ast.walk(a) if isinstance(n, ast.FunctionDef)}
    vus, reste = {}, [toutes[d] for d in depart if d in toutes]
    while reste:
        f = reste.pop(0)
        if f.name not in vus:
            vus[f.name] = f
            noms = {n.id if isinstance(n, ast.Name) else n.attr for n in ast.walk(f) if isinstance(n, (ast.Name, ast.Attribute))}
            reste += [toutes[n] for n in toutes if n in noms and n not in vus]
    return list(vus.values())


def indices(prog):
    """Ce que dit le programme : chemins, en-têtes, clés de commande, clés de ses tables, fichiers de réglages. Ce que do_POST peut
    atteindre passe d'abord. « page » : il a un do_POST."""
    a = ast.parse(prog)
    out = {"chemins": [], "entetes": [], "cles": [], "tables": [], "fichiers": [], "page": False}

    def noter(ou, *mots):
        out[ou] += [m for m in dict.fromkeys(mots) if m not in out[ou]]

    def texte(n):
        return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else ""

    def valeurs(n):
        return [texte(x) for x in ast.walk(n) if texte(x)]
    module = {t.id: n.value for n in ast.walk(a) if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    recu = proches(a, ["do_POST"])
    out["page"] = bool(recu)
    for f in recu[:1]:                                   # chemins écrits dans do_POST, ou dans une constante qu'il cite
        cites = {n.id if isinstance(n, ast.Name) else n.attr for n in ast.walk(f) if isinstance(n, (ast.Name, ast.Attribute))}
        ailleurs = [v for nom, n in module.items() if nom in cites for v in valeurs(n)]
        noter("chemins", *(t for t in [*valeurs(f), *ailleurs] if re.fullmatch(r"(/[\w-]+)+/?", t)))
        for c in [c for c in out["chemins"] if c.endswith("/")]:         # suite du chemin lue dans la requête
            out["chemins"].remove(c)
            noter("chemins", *(c + x for x in (*(v for v in ailleurs if MOT.match(v)), "x", "../x", "%00", "x/y", "é" * 200)))
    for n in [n for x in (*recu, a) for n in ast.walk(x)]:
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.args:
            t = texte(n.args[0])
            if n.func.attr == "get" and t.startswith("X-"):
                noter("entetes", t)
            elif n.func.attr == "get" and MOT.match(t):
                noter("cles", t)
            elif n.func.attr == "join" and any(isinstance(x, ast.Attribute) and x.attr == "STATE_DIR" for x in n.args):
                noter("fichiers", *(texte(x) for x in n.args if re.fullmatch(r"[\w-]+\.json", texte(x))))
        elif isinstance(n, ast.Subscript) and MOT.match(texte(n.slice)):
            noter("cles", texte(n.slice))
        elif isinstance(n, ast.Compare) and isinstance(n.ops[0], ast.In) and MOT.match(texte(n.left)):
            noter("cles", texte(n.left))
    cites = {n.id for f in recu for n in ast.walk(f) if isinstance(n, ast.Name)}
    for nom, n in sorted(module.items(), key=lambda x: x[0] not in cites):       # la première et la dernière clé suffisent
        if isinstance(n, ast.Dict):
            cles = [texte(k) for k in n.keys if k is not None and MOT.match(texte(k))]
            noter("tables", *cles[:1], *cles[-1:])
    return out


def corps(ind):
    """Commandes à envoyer. D'abord celles qui changent un réglage pour de bon, donc font enregistrer un fichier ; puis chaque mauvaise
    valeur, partout, avant la suivante : si le temps manque, rien n'est laissé de côté en entier."""
    yield from ENTIERS
    for v in ("1", *MAUVAIS):
        for k in ind["cles"]:
            yield f'{{"{k}":{v}}}'
        for t in ind["tables"] if v in ("1", ENORME, "1e999") else ():
            for k in ind["cles"]:
                yield f'{{"{k}":{{"{t}":{v}}}}}'


def court(b):
    return b if len(b) < 60 else b[:30] + "…" + b[-12:]


class Journal:
    """Erreurs Python écrites par le plugin depuis ce moment."""

    def __init__(self, q):
        self.q, self.de = q, len(lire(q.journal) or b"")

    def erreur(self):
        t = (lire(self.q.journal) or b"")[self.de:].decode("utf-8", "replace")
        i = t.find("Traceback (most recent call last)")
        if i < 0:
            return ""
        fil = " d'un de ses fils, arrêté depuis" if re.search(r"Exception in thread[^\n]*\n\Z", t[:i]) else ""
        fin = next((x for x in t[i:].splitlines()[1:] if x and not x[0].isspace()), "")
        return f"erreur non prévue{fil} : {fin[:120]}"


def commandes(q, ind, envoyer, compte):
    """Envoie tout ; renvoie la première commande restée sans réponse, avec l'erreur du journal. Les suivantes partent quand même :
    elles changent des réglages, à enregistrer pour l'épreuve du redémarrage. compte : [envoyées, prévues]."""
    j, fin, bad = Journal(q), time.monotonic() + TEMPS, ""
    tout = list(corps(ind))
    compte[1] += len(tout)
    for b in tout:
        if time.monotonic() > fin:
            break
        muet = envoyer(b.encode())
        compte[0] += 1
        if q.proc.poll() is not None:
            return f"arrêté par la commande {court(b)}"
        if muet and not bad:
            time.sleep(0.2)
            bad = f"commande {court(b)} : {muet}" + (f" ({j.erreur()})" if j.erreur() else "")
    return bad or fini(q, j)


def fini(q, j):
    """Ce qui n'arrive qu'après la dernière commande."""
    fin = time.monotonic() + 1
    while time.monotonic() < fin and q.proc.poll() is None:
        time.sleep(0.05)
    return j.erreur() or ("arrêté peu après les commandes" if q.proc.poll() is not None else "")


def par_page(q, ind, compte, notes):
    if not ind["page"]:
        return
    if not q.port:
        notes.append("page sans port connu")
        return
    if not ind["chemins"]:
        yield "page : aucun chemin de commande trouvé dans son do_POST, elle ne peut pas être éprouvée"
        return

    def envoyer(b, essais=2):
        nonlocal c
        try:
            c.request("POST", quote(chemin, safe="/%"), b, {**dict.fromkeys(ind["entetes"], "1"), "Content-Type": "application/json"})
            r = c.getresponse()
            r.read()
            codes.add(r.status)
        except (OSError, http.client.HTTPException) as e:
            c.close()
            if isinstance(e, ConnectionError) and not isinstance(e, http.client.RemoteDisconnected) and essais == 1:
                c = http.client.HTTPConnection("127.0.0.1", q.port, timeout=8)
                return ""                                # répondu sans lire la commande, le système coupe : le journal dira s'il y a une erreur
            # connexion gardée que le plugin venait de fermer : c'est permis, la même commande repart sur une neuve
            c = http.client.HTTPConnection("127.0.0.1", q.port, timeout=8)
            return envoyer(b, essais - 1) if essais > 1 else f"pas de réponse ({type(e).__name__})"
    fermes = []
    for chemin in ind["chemins"]:
        c, codes = http.client.HTTPConnection("127.0.0.1", q.port, timeout=8), set()
        try:
            envoyer(b"{}")
            # chemin refusé d'emblée : quelques commandes suffisent, le temps va aux autres
            r = commandes(q, ind if codes - REFUSE else {**ind, "cles": ind["cles"][:2], "tables": []}, envoyer, compte)
        finally:
            c.close()
        if not codes - REFUSE:
            fermes.append(chemin)
        if r:
            yield f"page, {chemin} : {r}"
        if q.proc.poll() is not None:
            return
    if len(fermes) == len(ind["chemins"]):
        yield f"page : elle refuse tout ({', '.join(fermes[:3])}), elle ne peut pas être éprouvée"
    elif fermes:
        notes.append(f"{len(fermes)} chemin(s) sur {len(ind['chemins'])} toujours refusé(s)")


def par_prise(q, ind, compte, notes):
    prise = os.path.join(q.run, "keys.sock")
    if not os.path.exists(prise):
        return
    if not hasattr(socket, "AF_UNIX"):
        notes.append("prise locale pas éprouvée sur ce PC")
        return
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.settimeout(5)

        def brut(b):
            try:
                s.sendto(b, prise)
            except OSError as e:
                return f"prise locale muette ({e})"
        r = commandes(q, ind, lambda b: brut(b"j" + b[:4000]), compte)
        j = Journal(q)
        for b in MIDI:
            r = r or brut(b)
        r = r or fini(q, j)
    if r:
        yield f"prise locale : {r}"


def abimes(b):
    """Variantes abîmées d'un fichier de réglages : en entier, puis une clé à la fois, ses nombres démesurés ou sa valeur absente."""
    yield from CASSES
    try:
        d = json.loads(b or b"null")
    except ValueError:
        return
    if not isinstance(d, dict):
        return

    def demesure(x):
        if isinstance(x, dict):
            return {k: demesure(v) for k, v in x.items()}
        return [demesure(v) for v in x] if isinstance(x, list) else float("inf") if type(x) in (int, float) else x
    for k in d:
        yield json.dumps({**d, k: demesure(d[k])}).encode()
        yield json.dumps({**d, k: None}).encode()


def redemarrages(q, ind, compte, notes):
    """Relance le plugin avec chaque variante abîmée de ses réglages."""
    noms = sorted({*ind["fichiers"], *(f for f in os.listdir(q.etat) if f.endswith(".json"))})
    if not noms:
        return
    fin = time.monotonic() + 7                           # enregistrement différé, après les commandes
    while time.monotonic() < fin and not all(os.path.exists(os.path.join(q.etat, n)) for n in noms):
        time.sleep(0.2)
    if q.proc.poll() is not None:
        yield "arrêté après les commandes"
    q.arreter()
    bons = {n: lire(os.path.join(q.etat, n)) for n in noms}
    notes += [f"{n} jamais enregistré : abîmé en entier seulement" for n in noms if bons[n] is None]
    for nom in noms:
        for mal in abimes(bons[nom]):
            for n, b in {**bons, nom: mal}.items():
                p = os.path.join(q.etat, n)
                if b is not None:
                    with open(p, "wb") as f:
                        f.write(b)
                elif os.path.exists(p):              # absent au départ : l'essai d'avant ne compte plus
                    os.remove(p)
            j, ancien = Journal(q), os.path.join(q.run, "status.json")
            if os.path.exists(ancien):                   # état du lancement d'avant : il ferait croire que celui-ci a démarré
                os.remove(ancien)
            q.lancer()
            fin = time.monotonic() + 15
            while time.monotonic() < fin and q.proc.poll() is None and not q.statut():
                time.sleep(0.05)
            time.sleep(0.3)
            r = "ne démarre plus" if q.proc.poll() is not None else "" if q.statut() else "ne publie plus son état"
            r, e = r or ("démarre mal" if j.erreur() else ""), j.erreur()
            q.arreter()
            if r:
                yield f"réglages abîmés, {nom} = {court(mal.decode('utf-8', 'replace'))} : {r}" + (f" ({e})" if e else "")
                break


def malmener(page, voulus=()):
    """{plugin : (défauts, ce qui n'a pas été éprouvé, None s'il ne tournait pas)}, les plugins éprouvés en même temps. À faire en dernier : ils sont arrêtés
    ensuite."""
    out = {}

    def un(pid, q):
        prog = lire(os.path.join(q.dossier, "main.py"))
        if prog is None or q.proc.poll() is not None:    # arrêté, ou ne peut pas tourner ici : « examiner » sait s'il tournait avant
            out[pid] = ([], None)
            return
        try:
            ind, bad, compte, notes = indices(prog.decode("utf-8")), [], [0, 0], []
            for epreuve in (par_page, par_prise, redemarrages):
                bad += [x for x in epreuve(q, ind, compte, notes) if x not in bad]
                if epreuve is not redemarrages and q.proc.poll() is not None:
                    bad = bad or ["arrêté pendant l'épreuve"]
                    break
            if compte[1]:
                notes.insert(0, f"{compte[0]} commandes" + (f" sur {compte[1]}" if compte[0] < compte[1] else ""))
            out[pid] = (bad, " ; ".join(notes))
        except Exception as e:                           # noqa: BLE001  une épreuve qui échoue n'approuve rien
            ou = traceback.extract_tb(e.__traceback__)[-1]
            out[pid] = ([f"épreuve impossible : {e!r} ({os.path.basename(ou.filename)}:{ou.lineno})"], "")
    fils = [threading.Thread(target=un, args=(p, q)) for p, q in page.plugins.items() if not voulus or p in voulus]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    return out
