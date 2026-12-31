"""Chaque plugin confronté à ce que les deux projets offrent vraiment (contrats/).

Un défaut dans un plugin livré est une erreur. Le même dans un plugin en essai est une remarque : il a le droit d'attendre
quelque chose que le projet n'a pas encore, mais il ne peut pas être livré."""
import ast, json, os, re, tempfile

from . import contrat
from .source import HOTES, Erreur, commun, ecrire, fiche, generer, plugins, sources, versions

VERSION = re.compile(r"\d+\.\d+\.\d+\Z")
# Fonctions du SDK qui demandent un droit (« api » de plugin.json) ou un support (« storage »)
DROITS = {"eq": "eq", "set_eq": "eq", "effect": "eq", "plugins": "plugins", "plugin_command": "plugins",
          "zones": "zones", "set_zones": "zones"}


def numero(v):
    return tuple(map(int, v.split("."))) if v and VERSION.match(v) else (0,)


def noms_sdk(texte):
    out = {"__name__", "__file__"}
    for n in ast.walk(ast.parse(texte)):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            out.update((a.asname or a.name).split(".")[0] for a in n.names)
    return out


def programme(rel, texte, m, c, sdk):
    """Défauts d'un programme : SDK, droits, adresses de l'API, réglages du son écrits en toutes lettres."""
    droits = set(m.get("api") or [])
    adresses = {(x, p): d for x, p, d in c["adresses"]}
    for n in ast.walk(ast.parse(texte)):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "ap":
            if n.attr not in sdk:
                yield f"{rel}:{n.lineno} : ap.{n.attr} n'existe pas dans ce SDK"
            elif n.attr in DROITS and DROITS[n.attr] not in droits:
                yield f"{rel}:{n.lineno} : ap.{n.attr} demande le droit « {DROITS[n.attr]} » (« api » de plugin.json)"
            elif n.attr == "usb" and "usb" not in (m.get("storage") or []):
                yield f"{rel}:{n.lineno} : ap.usb demande « storage »: [\"usb\"] dans plugin.json"
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                and n.func.value.id == "ap"):
            continue
        if n.func.attr == "api" and len(n.args) >= 2 and all(isinstance(a, ast.Constant) for a in n.args[:2]):
            quoi = (n.args[0].value, str(n.args[1].value).split("?")[0])
            if quoi not in adresses:
                yield f"{rel}:{n.lineno} : {' '.join(quoi)} n'est pas ouvert aux plugins"
            elif adresses[quoi] not in droits:
                yield f"{rel}:{n.lineno} : {' '.join(quoi)} demande le droit « {adresses[quoi]} »"
        if n.func.attr in ("set_eq", "set_zones"):
            connus = set(c["eq"]) - set(c["eq_page"]) if n.func.attr == "set_eq" else set(c["zones"])
            for k in n.keywords:
                if k.arg and k.arg not in connus:
                    yield f"{rel}:{n.lineno} : réglage « {k.arg} » inconnu"


def refus(pid, fichiers, regles):
    """Ce que la page de ce projet répondrait à ce plugin.json, dit par ses propres règles ; None s'il lui va."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        ecrire(t, {r: b for r, b in fichiers.items() if r.startswith(pid + "/")})
        try:
            regles["load_manifest"](os.path.join(t, pid))
        except ValueError as e:
            return f"refusé par la page de ce projet : {e}"
        except Exception as e:                              # noqa: BLE001  valeur d'un type que la page n'attend pas
            return f"la page de ce projet échoue sur plugin.json : {e!r}"


def manifeste(pid, fichiers, c):
    """(défauts, remarques) de plugin.json et de l'illustration pour ce projet. Aucune limite n'est écrite ici : contrat.py relève les siennes."""
    regles = {}
    exec(compile(c["manifeste"], "règles de plugin.json", "exec"), regles)      # code du projet
    bad, remarques, r = [], [], refus(pid, fichiers, regles)
    if r:
        bad.append(f"{pid} : {r}")
    else:
        m = json.loads(fichiers[f"{pid}/plugin.json"])
        n = len(m.get("actions") or ())
        plus = {**m, "actions": [{"id": f"a{i}"} for i in range(n * 4 // 3)]}   # refusé avec un tiers de boutons en plus : il s'en approche
        if n and refus(pid, {**fichiers, f"{pid}/plugin.json": json.dumps(plus).encode()}, regles):
            remarques.append(f"{pid} : {n} boutons, plus des trois quarts de ce que la page de ce projet accepte")
    if len(fichiers.get(f"{pid}/image.svg", b"")) > regles["MAX_IMAGE"]:
        bad.append(f"{pid}/image.svg : trop grande, pas montrée ({regles['MAX_IMAGE'] >> 10} Kio au plus)")
    return bad, remarques


def un_plugin(pid, fichiers, c, sdk):
    """Défauts d'un plugin dans un projet."""
    nom = f"{pid}/plugin.json"
    try:
        m = json.loads(fichiers[nom])
    except KeyError:
        return [f"{nom} : absent"]
    except ValueError as e:
        return [f"{nom} : {e}"]
    if not isinstance(m, dict):
        return [f"{nom} : objet JSON attendu"]
    bad = manifeste(pid, fichiers, c)[0]
    if m.get("id") != pid:
        bad.append(f"{nom} : id « {m.get('id')} », dossier « {pid} »")
    if not VERSION.match(str(m.get("version"))):
        bad.append(f"{nom} : version « {m.get('version')} » (attendu : 1.2.3)")
    if f"{pid}/image.svg" not in fichiers:
        bad.append(f"{pid}/image.svg : absente")
    if m.get("category") not in c["categories"] or m.get("category") == "other":
        bad.append(f"{nom} : « category » absente ou inconnue ({', '.join(x for x in c['categories'] if x != 'other')})")
    for champ in ("api", "dsp", "hardware", "storage", "groups"):
        for x in m.get(champ) or ():
            if x not in c[champ]:
                bad.append(f"{nom} : « {champ} » « {x} » n'existe pas dans ce projet")
    if any(r.startswith(pid + "/") and r.endswith((".h", ".c")) for r in fichiers) and pid not in c["moteur"]:
        bad.append(f"{pid} : son son est fait par le moteur audio, et celui de ce projet ne l'inclut pas")
    for rel, b in fichiers.items():
        if rel.startswith(pid + "/"):
            try:
                if rel.endswith(".py"):
                    bad += programme(rel, b.decode("utf-8"), m, c, sdk)
                elif rel.endswith(".json"):
                    json.loads(b)
            except (SyntaxError, ValueError) as e:
                bad.append(f"{rel} : {e}")
    return bad


def ports(m):
    """Port de la page du plugin (valeur par défaut), ou None."""
    p = m.get("web_port")
    return next((s.get("default") for s in m.get("settings") or () if s.get("key") == p), None) if isinstance(p, str) else p


def controler(src=None, depuis=None, contrats=None):
    """(erreurs, remarques). depuis : commit auquel comparer, un plugin changé sans nouvelle version est une erreur."""
    src = sources() if src is None else src
    erreurs, remarques = [], []
    # source : le nom d'un projet n'a sa place que dans un bloc à lui, ailleurs l'autre projet le montrerait
    for rel, b in src.items():
        if rel.endswith("/ap.json"):
            continue
        for n, ligne in enumerate(commun(b.decode("utf-8", "replace")), 1):
            for nom in HOTES.values():
                if ligne is not None and nom.lower() in ligne.lower():
                    erreurs.append(f"{rel}:{n} : « {nom} » hors d'un bloc [tx] ou [rx] (écrire AudioPiXx)")
    fiches = {}
    for pid in plugins(src):
        try:
            fiches[pid] = fiche(src, pid)
        except Erreur as e:
            return [str(e)], []
        if fiches[pid].get("defaut"):
            remarques.append(f"{pid} : pas de fiche ap.json, donc en essai dans les deux projets, jamais déposé")
    vu = {}                                 # (projet, port) -> plugin
    numeros = {}
    for h, nom in HOTES.items():
        c = (contrats or {}).get(h) or contrat.charger(h)
        try:
            f = generer(h, src, ("livre", "essai"))
            sdk = noms_sdk(f[f"sdk/{nom.lower()}_plugin.py"].decode("utf-8"))
        except (Erreur, SyntaxError) as e:
            return [*erreurs, str(e)], remarques
        for rel, b in f.items():
            if re.search(rb"audiopixx", b, re.I):
                erreurs.append(f"{nom} {rel} : nom neutre resté dans la version générée (casse inattendue ?)")
        for pid in sorted({r.split("/")[0] for r in f} - {"sdk"}):
            livre = fiches[pid][h] == "livre"
            (erreurs if livre else remarques).extend(f"{nom} {x}" + ("" if livre else " (en essai)") for x in un_plugin(pid, f, c, sdk))
            try:
                m = json.loads(f[f"{pid}/plugin.json"])
            except (KeyError, ValueError):
                continue
            numeros.setdefault(pid, set()).add(m.get("version"))
            if isinstance(m, dict):
                remarques += [f"{nom} {x}" for x in manifeste(pid, f, c)[1]]
            port = ports(m)
            autre = vu.setdefault((h, port), pid) if port else pid
            if autre != pid:
                erreurs.append(f"{nom} : le port {port} est pris par « {autre} » et « {pid} » : ils ne pourraient pas tourner ensemble")
    erreurs += [f"{p} : versions différentes selon le projet : {', '.join(sorted(map(str, v)))}" for p, v in numeros.items() if len(v) > 1]
    if depuis:
        erreurs += versions_a_augmenter(src, depuis)
    return erreurs, remarques


def versions_a_augmenter(src, depuis):
    """Plugins livrés (et SDK) changés depuis ce commit sans nouvelle version : le Pi ne proposerait pas la mise à jour."""
    try:
        avant = sources(depuis)
    except Erreur as e:
        return [str(e)]
    bad = {}
    for h in HOTES:
        # une source d'avant les fiches : tout y est « essai » par défaut, donc prendre les deux états
        a, b = generer(h, avant, ("livre", "essai")), generer(h, src)
        va, vb = versions(a), versions(b)
        for pid in vb:
            if pid in va and {r: x for r, x in a.items() if r.startswith(pid + "/")} != {r: x for r, x in b.items() if r.startswith(pid + "/")} \
                    and numero(vb[pid]) <= numero(va[pid]):
                bad[pid] = f"{pid} : changé depuis {depuis}, mais toujours en version {vb[pid]} : l'augmenter"
    return list(bad.values())
