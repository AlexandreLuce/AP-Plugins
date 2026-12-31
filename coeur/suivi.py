"""Ce qui est en cours sans se voir dans les branches, et ce qui tourne vraiment : dossiers ouverts, versions, Pi.

« suite » lit les branches qui ont un commit. Une session qui vient d'ouvrir son chantier, ou qui prépare la version d'un projet,
n'y paraît pas : deux sessions pouvaient alors publier ou installer la même chose. Rien n'est changé ici, ni sur les Pi."""
import http.client, json, re, time, urllib.error, urllib.request

from . import chantier
from .source import HOTES, ROOT, Erreur, generer, git, projets, publie, sources, versions

GENERES = ("release.json", "plugins/ap-plugins.json")
RECENT = 7 * 86400                          # s : une branche d'un seul projet, plus vieille et sans dossier, est oubliée


def lieux(deps):
    return [("AP-Plugins", ROOT), *((HOTES[h], d) for h, d in deps.items())]


def dossiers(ici):
    """[(branche, dossier)] des dossiers de travail de ce dépôt."""
    return [(w.get("branch", "").removeprefix("refs/heads/") or "sans branche", w["worktree"]) for w in chantier.dossiers_de_travail(ici)]


def ouverts(deps, connus):
    """[(branche, [(dépôt, fichiers non validés)])] : dossiers ouverts dont « suite » ne dit encore rien. Un dossier propre et sans
    commit ne compte que pour un chantier (plugin/ID) : ailleurs, c'est un travail fini."""
    out = {}
    for nom, ici in lieux(deps):
        for b, d in dossiers(ici):
            n = len(git("status", "--porcelain", "-uall", ici=d).splitlines())
            if b not in connus and (n or b.startswith("plugin/")):
                out.setdefault(b, []).append((nom, n))
    return sorted(out.items())


def d_un_projet(deps, branches, connus):
    """[(hôte, branche, référence, poussée)] : travaux d'un seul projet (moteur, page), encore actifs."""
    out = []
    for h, d in deps.items():
        la = {b for b, _ in dossiers(d)}
        for b, (ref, poussee) in sorted(branches[h].items()):
            age = time.time() - int(git("log", "-1", "--format=%ct", ref, ici=d) or 0)
            if b not in connus and (b in la or age < RECENT):
                out.append((h, b, ref, poussee))
    return out


def chevauchements(deps, connus):
    """[(dépôt, ce qui est touché, [branches])] : même plugin ici, même fichier dans un projet, changé dans plusieurs dossiers,
    validé ou non. Entre deux branches de « connus » où tout est validé, rien : « suite » a déjà essayé leur fusion."""
    out = []
    for nom, ici in lieux(deps):
        base, touche = "origin/main" if git("rev-parse", "-q", "--verify", "origin/main", ici=ici) else "main", {}
        for b, d in dossiers(ici):
            valides = b in connus and set(git("diff", "--name-only", f"{base}...HEAD", ici=d).splitlines())
            en_attente = {*git("diff", "--name-only", "HEAD", ici=d).splitlines(), *git("ls-files", "-o", "--exclude-standard", ici=d).splitlines()}
            for f in chantier.changes(d, base):
                if f not in GENERES:
                    x = chantier.sujet(f) or f if ici == ROOT else f
                    vu = touche.setdefault(x, {})
                    vu[b] = vu.get(b, True) and bool(valides) and f in valides and f not in en_attente
        out += [(nom, x, list(b)) for x, b in sorted(touche.items()) if len(b) > 1 and not (ici == ROOT and all(b.values()))]
    return out


def version(d, base, publiees):
    """État de la version que le main d'un projet annonce, ou None s'il n'en annonce pas. publiees : étiquettes des versions publiées,
    la plus récente d'abord ; None si GitHub ne répond pas."""
    try:
        v = json.loads(git("show", f"{base}:release.json", ici=d) or "{}").get("release")
    except ValueError:
        return None
    if not v:
        return None
    if publiees is None:
        return f"version {v}, publication inconnue"
    if f"v{v}" in publiees:
        n = int(git("rev-list", "--count", f"v{v}..{base}", ici=d) or 0)
        return f"version {v} publiée" + (f", {n} commit(s) depuis" if n else "")
    return (f"VERSION {v} EN PRÉPARATION, " + (f"la dernière publiée est la {publiees[0][1:]}" if publiees else "rien n'est encore publié")
            + " : voir la session qui s'en charge avant de pousser dans son main, de publier ou d'installer")


# ---------------------------------------------------------------- Pi

def demander(adresse, chemin):
    """Objet JSON lu sur la page d'un Pi. Lecture seule : jamais autre chose qu'un GET."""
    try:
        with urllib.request.urlopen(f"http://{adresse}{chemin}", timeout=8) as r:
            u = json.loads(r.read(1 << 20))
    except urllib.error.HTTPError as e:
        raise Erreur(f"{adresse} : " + ("page protégée par un mot de passe" if e.code == 401 else f"réponse {e.code} à {chemin}"))
    except (OSError, ValueError, OverflowError, RecursionError, http.client.HTTPException) as e:     # réponse coupée, port impossible…
        raise Erreur(f"{adresse} : page injoignable ou illisible ({e})")
    if not isinstance(u, dict):
        raise Erreur(f"{adresse} : réponse illisible à {chemin}")
    return u


def objet(x):
    return x if isinstance(x, dict) else {}


def quand(t):
    try:
        return time.strftime("%d/%m/%Y à %H:%M", time.localtime(t)) if t else "jamais"
    except (TypeError, ValueError, OverflowError, OSError):
        return "date illisible"


def pi(adresse, deps, dire=print):
    """Ce qui est installé sur ce Pi, face à la version que son projet annonce et aux plugins publiés ici. Vrai s'il est à jour."""
    if not re.fullmatch(r"[\w.-]+(:\d+)?", adresse):
        raise Erreur(f"« {adresse} » : adresse IP ou nom du Pi attendu")
    u = demander(adresse, "/api/update")
    i = objet(u.get("installed"))
    c = objet(i.get("components"))
    h = next((h for h, n in HOTES.items() if str(i.get("repo", "")).endswith("/" + n)), None)
    if h is None:
        raise Erreur(f"{adresse} : ni AudioPiTx ni AudioPiRx")
    try:
        marche = demander(adresse, "/api/level").get("version")
    except Erreur:
        marche = None
    dire(f"{adresse} : {HOTES[h]} {i.get('release')}, page {c.get('page')}, moteur {c.get('engine')}"
         + (f" (en marche : {marche})" if marche else ""))
    job = objet(u.get("job"))
    encours = job.get("state") == "running"
    if encours:
        dire(f"  MISE À JOUR EN COURS depuis le {quand(job.get('started'))} : ne rien y faire avant la fin")
    elif job:
        dire(f"  dernière mise à jour depuis la page : {job.get('state')}, {quand(job.get('finished') or job.get('started'))}")
    dire(f"  a cherché une nouvelle version : {quand(u.get('checked'))}")
    ecarts = []
    if not c:                               # sinon rien à comparer, donc « à jour »
        ecarts.append("liste des composants installés illisible")
    elif marche and marche != c.get("engine"):
        ecarts.append(f"moteur en marche {marche}, installé {c.get('engine')} : pas redémarré ?")
    if h in deps:
        r = json.loads(git("show", "origin/main:release.json", ici=deps[h]) or "{}")
        if r.get("release") and r["release"] != i.get("release"):
            ecarts.append(f"version {i.get('release')} installée, {r['release']} dans le main du projet")
    ici = versions(generer(h, sources(publie())))
    for k, v in sorted(c.items()):
        p = k.removeprefix("plugin:")
        if k.startswith("plugin:") and p in ici and ici[p] != v:
            ecarts.append(f"plugin {p} {v}, {ici[p]} publié ici")
    for x in ecarts:
        dire(f"  ÉCART : {x}")
    if not ecarts and not encours:
        dire("  à jour")
    return not ecarts and not encours


def les_pi(adresses, dire=print):
    """Chaque Pi, même si un autre ne répond pas. Code 1 s'il y a un écart, ou un Pi illisible."""
    deps, bons = projets(), 0
    for d in (ROOT, *deps.values()):
        git("fetch", "-q", "origin", ici=d)
    for a in adresses:
        try:
            bons += pi(a, deps, dire)
        except Erreur as e:
            dire(str(e))
    return int(bons != len(adresses))
