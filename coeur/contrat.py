"""Le contrat d'un projet : ce qu'il offre aux plugins. Extrait de son code, jamais écrit à la main.

contrats/AudioPiTx.json : droits d'API et leurs adresses, traitements (dsp), matériel, supports, groupes, catégories,
plugins que le moteur connaît, réglages du son (bornes, valeur par défaut), réglages des zones, commit d'origine. contrats/audiopitx_bus.py : son lecteur
du flux audio, pour que le banc tourne sans les dépôts."""
import contextlib, io, json, os, subprocess, sys, tarfile, tempfile

from .source import Erreur, HOTES, ROOT, ecrire, git, lire, quel_hote, requis

DOSSIER = os.path.join(ROOT, "coeur", "contrats")
# Lancé dans le dépôt du projet : ses modules chargés pour de vrai, et relus
RELEVE = r"""
import json, os, sys, types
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
print("CONTRAT" + json.dumps({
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
    return json.loads(b)


def differences(avant, apres):
    """Ce qui change d'un contrat à l'autre : [(rubrique, retirés, ajoutés, modifiés)]."""
    out = []
    for k in sorted((set(avant) | set(apres)) - {"commit"}):
        a, b = avant.get(k, []), apres.get(k, [])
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
    b = lire(os.path.join(DOSSIER, nom + ".json"))
    for k, moins, plus, change in differences(json.loads(b), c) if b else ():
        dire(f"  {k} :" + "".join(f" {s}{x}" for s, l in (("-", moins), ("+", plus), ("~", change)) for x in l))
    # une ligne par entrée : un changement se lit dans le diff
    lignes = [f' {json.dumps(k)}: ' + (json.dumps(v, ensure_ascii=False) if not isinstance(v, dict) or not v else
              "{\n" + ",\n".join(f"  {json.dumps(x)}: {json.dumps(y, ensure_ascii=False)}" for x, y in v.items()) + "\n }")
              for k, v in c.items()]
    bus = nom.lower() + "_bus.py"
    ecrire(DOSSIER, {nom + ".json": ("{\n" + ",\n".join(lignes) + "\n}\n").encode(),
                     bus: lire(os.path.join(depot, "engine", bus))})
    dire(f"{nom} : contrat relevé ({c['commit'][:12]}, {len(c['eq'])} réglages du son, droits : {', '.join(c['api'])})")
