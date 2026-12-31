"""Plusieurs plugins en développement à la fois : un chantier par plugin, avec son dossier et sa branche.

Deux personnes, ou deux sessions, ne travaillent jamais dans le même dossier : chacune a le sien (git worktree), à côté de
celui-ci, dans AP-Plugins-chantiers/ID, sur la branche plugin/ID partie de ce qui est publié."""
import os, re, shutil

from .source import HOTES, ROOT, Erreur, dossier_principal, ecrire, git, lire, projets, publie, sources

ID = re.compile(r"[a-z0-9][a-z0-9-]{1,31}\Z")
MODELE = os.path.join(ROOT, "coeur", "modele")


def dossier(pid):
    return os.path.join(dossier_principal() + "-chantiers", pid)


def lies(pid):
    """{projet : (son dépôt, dossier du chantier lié)}"""
    return {h: (d, f"{d}-{pid}") for h, d in projets().items()}


def lier(pid, dire=print):
    """Le même chantier dans chaque projet, pour un plugin qui demande quelque chose de neuf au moteur ou à la page."""
    for h, (d, ou) in lies(pid).items():
        if os.path.isdir(ou):
            dire(f"{HOTES[h]} : déjà ouvert, {ou}")
            continue
        git("fetch", "-q", "origin", ici=d)
        branche = "plugin/" + pid
        if git("rev-parse", "-q", "--verify", "refs/heads/" + branche, ici=d):
            git("worktree", "add", ou, branche, ici=d, exige=True)
        else:
            base = "origin/main" if git("rev-parse", "-q", "--verify", "origin/main", ici=d) else "main"
            git("worktree", "add", "--no-track", "-b", branche, ou, base, ici=d, exige=True)
        dire(f"{HOTES[h]} : {ou}, branche {branche}")


def ouvrir(pid, dire=print):
    if not ID.match(pid) or pid in ("sdk", "lib", "catalog"):
        raise Erreur(f"« {pid} » : 2 à 32 caractères, a-z, 0-9 et tiret")
    d, branche = dossier(pid), "plugin/" + pid
    if os.path.exists(d):
        dire(f"Chantier déjà ouvert : {d}")
        return d
    git("fetch", "-q", "origin")            # sans réseau : ce qui est déjà connu ici
    os.makedirs(os.path.dirname(d), exist_ok=True)
    if git("rev-parse", "-q", "--verify", "refs/heads/" + branche):
        git("worktree", "add", d, branche, exige=True)
    else:
        git("worktree", "add", "--no-track", "-b", branche, d, publie(), exige=True)
    neuf = not os.path.isdir(os.path.join(d, "plugins", pid))
    if neuf:
        ecrire(os.path.join(d, "plugins", pid),
               {f: lire(os.path.join(MODELE, f)).replace(b"mon-plugin", pid.encode()) for f in sorted(os.listdir(MODELE))
                if os.path.isfile(os.path.join(MODELE, f))})
    dire(f"{'Nouveau plugin' if neuf else 'Chantier'} « {pid} », branche {branche} :\n  {d}\n"
         f"Dans ce dossier : python tools/apx.py banc {pid}")
    return d


def fermer(pid, dire=print):
    """Retire le dossier et la branche d'un chantier fini ; refuse s'il reste du travail non publié."""
    d, branche = dossier(pid), "plugin/" + pid
    if not os.path.isdir(d):
        raise Erreur(f"pas de chantier « {pid} » ({d})")
    git("fetch", "-q", "origin")
    if git("status", "--porcelain", ici=d):
        raise Erreur(f"changements non validés dans {d} : rien n'est retiré")
    if git("rev-list", "--count", f"{publie()}..HEAD", ici=d) != "0":
        raise Erreur(f"la branche {branche} n'est pas encore dans {publie()} : rien n'est retiré")
    for h, (dd, ou) in lies(pid).items():
        if os.path.isdir(ou) and git("branch", "--show-current", ici=ou) == branche:
            if git("status", "--porcelain", ici=ou) or git("rev-list", "--count", "origin/main..HEAD", ici=ou) != "0":
                raise Erreur(f"travail pas encore dans le main de {HOTES[h]} : {ou}. Rien n'est retiré")
            git("worktree", "remove", ou, ici=dd, exige=True)
            git("branch", "-D", branche, ici=dd)
    git("worktree", "remove", d, exige=True)
    git("branch", "-D", branche)            # vérifié ci-dessus : tout est publié
    if os.path.isdir(os.path.dirname(d)) and not os.listdir(os.path.dirname(d)):
        shutil.rmtree(os.path.dirname(d))
    dire(f"Chantier « {pid} » fermé")


def changes(d, base):
    """Fichiers changés dans un dossier de travail depuis « base », validés ou non."""
    depuis = git("merge-base", base, "HEAD", ici=d)
    vus = git("diff", "--name-only", depuis or base, ici=d).splitlines()
    return sorted({*vus, *git("ls-files", "--others", "--exclude-standard", ici=d).splitlines()})


def sujet(f):
    p = f.split("/")
    return p[1] if p[0] == "plugins" and len(p) > 2 else "cœur" if p[0] in ("coeur", "sdk", "tools") else None


def dossiers_de_travail(ici=ROOT):
    """[{"worktree": dossier, "HEAD": commit, "branch": …}] de ce dépôt, ou d'un projet."""
    dossiers, cur = [], {}
    for ligne in [*git("worktree", "list", "--porcelain", ici=ici).splitlines(), ""]:
        if not ligne:
            if cur.get("worktree"):
                dossiers.append(cur)
            cur = {}
        else:
            k, _, v = ligne.partition(" ")
            cur[k] = v
    return [w for w in dossiers if os.path.isdir(w["worktree"])]


def en_cours(dire=print):
    """[(plugin, dossier)] des plugins changés dans les autres dossiers de travail ; ce dossier-ci garde les siens."""
    base = publie()
    pris = {x: ROOT for x in {sujet(f) for f in changes(ROOT, base)} - {None, "cœur"}}
    for w in dossiers_de_travail():
        d = os.path.normpath(w["worktree"])
        if os.path.normcase(d) == os.path.normcase(os.path.normpath(ROOT)):
            continue
        for pid in sorted({sujet(f) for f in changes(d, base)} - {None, "cœur"}):
            if pid in pris:
                dire(f"« {pid} » est changé dans deux dossiers : celui de {pris[pid]} est pris")
            else:
                pris[pid] = d
    return [(p, d) for p, d in pris.items() if d != ROOT]


def ensemble(autres):
    """La source de ce dossier, avec les plugins en développement dans les autres (en_cours)."""
    src = sources()
    for pid, d in autres:
        src = {r: b for r, b in src.items() if not r.startswith(pid + "/")}
        src.update({r: b for r, b in sources(racine=d).items() if r.startswith(pid + "/")})
    return dict(sorted(src.items()))


def lister(dire=print):
    """Les dossiers de travail en cours et ce qui se chevauche. Renvoie les fichiers touchés par plusieurs."""
    base, touche, branches = publie(), {}, []
    for w in dossiers_de_travail():
        d, b = w["worktree"], w.get("branch", "").removeprefix("refs/heads/") or "sans branche"
        f = changes(d, base)
        attente = len(git("status", "--porcelain", ici=d).splitlines())
        avance = git("rev-list", "--count", f"{base}..HEAD", ici=d) or "0"
        retard = git("rev-list", "--count", f"HEAD..{base}", ici=d) or "0"
        quoi = sorted({sujet(x) for x in f} - {None})
        dire(f"{b:24} {', '.join(quoi) or 'rien de changé':32} +{avance} -{retard} commit(s), {attente} fichier(s) non validé(s)\n  {d}")
        for x in f:
            touche.setdefault(x, []).append(b)
        branches.append((b, w.get("HEAD")))
    double = {x: b for x, b in touche.items() if len(b) > 1}
    for x, b in sorted(double.items()):
        dire(f"  touché par {' et '.join(b)} : {x}")
    # fusion essayée en mémoire, deux à deux, sur ce qui est validé
    for i, (b1, c1) in enumerate(branches):
        for b2, c2 in branches[i + 1:]:
            if c1 and c2 and c1 != c2 and not git("merge-tree", "--write-tree", c1, c2):
                dire(f"  CONFLIT à prévoir entre {b1} et {b2} (git merge-tree {b1} {b2})")
    return double
