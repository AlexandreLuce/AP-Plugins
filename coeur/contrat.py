"""Le contrat d'un projet : ce qu'il offre aux plugins. Extrait de son code, jamais écrit à la main.

contrats/AudioPiTx.json : droits d'API et leurs adresses, traitements (dsp), matériel, supports, groupes, catégories,
plugins que le moteur connaît, réglages du son (bornes, valeur par défaut), réglages des zones, commit d'origine. contrats/audiopitx_bus.py : son lecteur
du flux audio, pour que le banc tourne sans les dépôts. contrats/audiopitx_manifeste.py : ses règles de plugin.json (load_manifest et ce
dont elle se sert), pour refuser ici ce que sa page refuserait : un plugin de 21 boutons passait, et restait invisible là-bas."""
import contextlib, io, json, os, subprocess, sys, tarfile, tempfile

from .source import Erreur, HOTES, ROOT, ecrire, git, lire, quel_hote, requis

DOSSIER = os.path.join(ROOT, "coeur", "contrats")
ENTETE_FIN = "# --- fin de l'en-tête\n"
# Lancé dans le dépôt du projet : ses modules chargés pour de vrai, et relus
RELEVE = r"""
import ast, json, os, sys, types
n = sys.argv[1]
for m in ("grp", "pwd", "fcntl", "termios", "spwd"):        # absents de Windows, et inutiles pour relire ces listes
    try:
        __import__(m)
    except ImportError:
        sys.modules[m] = types.ModuleType(m)
if not hasattr(os, "sysconf"):
    os.sysconf = lambda nom: 100
sys.dont_write_bytecode = True
sys.path[:0] = ["web", "engine"]
P, W = __import__(n + "_plugins"), __import__(n + "_web")
routes = next(c.PLUGIN_API for c in vars(W).values() if isinstance(c, type) and hasattr(c, "PLUGIN_API"))
zones = getattr(W, "ZONE_KEYS", ())


def regles(module, racines):
    # le code de ces fonctions et de tout ce qu'elles nomment dans leur module, dans l'ordre du fichier
    texte = open(module.__file__, encoding="utf-8").read().replace("\r\n", "\n")
    corps, defs = ast.parse(texte).body, {}
    for x in corps:
        cibles = x.targets if isinstance(x, ast.Assign) else [x.target] if isinstance(x, ast.AnnAssign) else []
        noms = [x.name] if isinstance(x, (ast.FunctionDef, ast.ClassDef)) else [
            (a.asname or a.name).split(".")[0] for a in x.names] if isinstance(x, (ast.Import, ast.ImportFrom)) else [
            y.id for t in cibles for y in ast.walk(t) if isinstance(y, ast.Name)]
        for k in noms:
            defs.setdefault(k, []).append(x)
    pris, vus, file = [], set(), list(racines)
    while file:
        k = file.pop()
        if k in vus:
            continue
        vus.add(k)
        for x in defs.get(k, ()):
            if x not in pris:
                pris.append(x)
                if not isinstance(x, (ast.Import, ast.ImportFrom)):
                    file += [y.id for y in ast.walk(x) if isinstance(y, ast.Name)]
    maison = {k for k in vus for x in defs.get(k, ()) if isinstance(x, ast.Import) for a in x.names
              if a.name.startswith(n + "_") and k == (a.asname or a.name)}
    out = []
    for x in corps:
        if x not in pris:
            continue
        if isinstance(x, (ast.Import, ast.ImportFrom)):
            x.names = [a for a in x.names if (a.asname or a.name).split(".")[0] in vus - maison]
            out += [ast.unparse(x)] if x.names else []
        elif maison & {y.id for y in ast.walk(x) if isinstance(y, ast.Name)}:       # valeur prise dans un autre module du projet
            assert isinstance(x, ast.Assign), "règles de plugin.json mêlées à un autre module : " + ast.unparse(x)[:80]
            for t in x.targets:
                v = getattr(module, t.id)
                assert ast.literal_eval(repr(v)) == v
                out.append(f"{t.id} = {v!r}")
        else:
            out.append(ast.get_source_segment(texte, x))
    return "\n".join(("\n\n" if o.startswith(("def ", "class ")) else "") + o for o in out) + "\n"


print("CONTRAT" + json.dumps({
    "manifeste": regles(P, ["load_manifest", "MAX_IMAGE"]),
    "api": sorted(P.APIS), "adresses": sorted([m, p, d] for (m, p), d in routes.items()), "dsp": sorted(P.DSP),
    "hardware": sorted(P.HARDWARE), "storage": sorted(P.STORAGE), "groups": sorted(P.GROUPS), "categories": sorted(P.CATEGORIES),
    "eq": {k: list(v[1:4]) for k, v in sorted(W.EQ.items())}, "eq_page": sorted(W.EQ_SERVER),
    "zones": {k: [W.DSPDEF[k][1], W.DSPDEF[k][2], W.DSPDEF[k][3]] for k in sorted(zones)}}, ensure_ascii=False))
"""


@contextlib.contextmanager
def arbre(depot, ref):
    """Copie temporaire d'un projet à ce commit : son dossier de travail, où quelqu'un travaille peut-être, n'est pas lu."""
    with tempfile.TemporaryDirectory(prefix="ap-projet-", ignore_cleanup_errors=True) as t:
        la = [x for x in git("ls-tree", "--name-only", ref, ici=depot).splitlines() if x in ("web", "engine", "plugins")]
        b = git("archive", ref, *la, ici=depot, brut=True) if "web" in la else b""
        if not b:
            raise Erreur(f"{depot} : {ref} illisible")
        with tarfile.open(fileobj=io.BytesIO(b)) as f:
            f.extractall(t, filter="data")
        yield t


def extraire(depot):
    """(projet, contrat) lus dans ce dépôt, tel qu'il est dans son dossier."""
    hote = quel_hote(depot)
    nom = HOTES[hote]
    with tempfile.TemporaryDirectory() as t:
        # rien de ce PC n'est lu ni écrit par la page qu'on charge
        env = dict(os.environ, PYTHONUTF8="1", **{f"{nom.upper()}_{k}": os.path.join(t, k) for k in (
            "SHM", "WEB_RUN", "EQ_LIVE", "EQ_SAVED", "DSP_SAVED", "CONF", "PLUGINS", "PLUGIN_CONF_DIR", "PLUGIN_RUN", "UNIT_DIR")})
        r = subprocess.run([sys.executable, "-c", RELEVE, nom.lower()], cwd=depot, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
    ligne = next((x for x in r.stdout.splitlines() if x.startswith("CONTRAT")), None)
    if r.returncode or not ligne:
        raise Erreur(f"{nom} : contrat illisible\n{r.stderr.strip()[-1500:]}")
    c = json.loads(ligne[7:])
    # plugins dont le son est fait par le moteur de ce projet : il inclut leur fichier .h
    return hote, {**c, "moteur": sorted({r.split("/")[0] for r in requis(depot)})}


def charger(hote):
    b = lire(os.path.join(DOSSIER, HOTES[hote] + ".json"))
    if b is None:
        raise Erreur(f"contrat de {HOTES[hote]} absent : apx.py contrat DEPOT")
    code = lire(os.path.join(DOSSIER, HOTES[hote].lower() + "_manifeste.py"))
    if code is None:
        raise Erreur(f"règles de plugin.json de {HOTES[hote]} absentes : apx.py contrat DEPOT")
    return {**json.loads(b), "manifeste": code.decode("utf-8").split(ENTETE_FIN, 1)[1]}


def differences(avant, apres):
    """Ce qui change d'un contrat à l'autre : [(rubrique, retirés, ajoutés, modifiés)]."""
    out = []
    for k in sorted((set(avant) | set(apres)) - {"commit"}):
        a, b = avant.get(k, []), apres.get(k, [])
        if k == "manifeste":
            if a != b:
                out.append((k, [], [], ["règles de plugin.json"]))
            continue
        cle = (lambda x: x) if isinstance(a, dict) else (lambda x: {json.dumps(v): v for v in x})
        a, b = cle(a), cle(b)
        moins, plus = sorted(set(a) - set(b)), sorted(set(b) - set(a))
        change = sorted(x for x in set(a) & set(b) if a[x] != b[x])
        if moins or plus or change:
            out.append((k, moins, plus, change))
    return out


def relever(depot, dire=print):
    """Met à jour contrats/ d'après ce dépôt."""
    hote, c = extraire(depot)
    nom = HOTES[hote]
    sale = bool(git("status", "--porcelain", "--", "web", "engine", ici=depot))
    c = {"commit": git("rev-parse", "HEAD", ici=depot) + ("+modifié" if sale else ""), **c}
    try:
        avant = charger(hote)
    except Erreur:                          # premier relevé
        avant = None
    for k, moins, plus, change in differences(avant, c) if avant else ():
        dire(f"  {k} :" + "".join(f" {s}{x}" for s, l in (("-", moins), ("+", plus), ("~", change)) for x in l))
    regles = (f"# Règles de plugin.json de {nom}, extraites de web/{nom.lower()}_plugins.py par « apx.py contrat » : ne pas modifier ici.\n"
              "# ruff: noqa\n" + ENTETE_FIN + c.pop("manifeste"))
    # une ligne par entrée : un changement se lit dans le diff
    lignes = [f' {json.dumps(k)}: ' + (json.dumps(v, ensure_ascii=False) if not isinstance(v, dict) or not v else
              "{\n" + ",\n".join(f"  {json.dumps(x)}: {json.dumps(y, ensure_ascii=False)}" for x, y in v.items()) + "\n }")
              for k, v in c.items()]
    bus = nom.lower() + "_bus.py"
    ecrire(DOSSIER, {nom + ".json": ("{\n" + ",\n".join(lignes) + "\n}\n").encode(),
                     bus: lire(os.path.join(depot, "engine", bus)), nom.lower() + "_manifeste.py": regles.encode()})
    dire(f"{nom} : contrat relevé ({c['commit'][:12]}, {len(c['eq'])} réglages du son, droits : {', '.join(c['api'])})")
