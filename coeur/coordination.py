"""Coordination : plusieurs plugins en cours, et les mises à jour d'AudioPiTx et d'AudioPiRx, dans le bon ordre.

Un travail porte le même nom de branche partout. S'il demande quelque chose de neuf à un projet (un moteur qui connaît le
synthé, un droit de plus…), sa branche existe aussi là-bas : elles sont liées. L'ordre est toujours le même :

    1. chaque projet fusionne sa branche liée        (sinon le plugin arriverait dans un projet qui ne le connaît pas)
    2. le contrat de ce projet est relevé ici
    3. la branche d'ici est fusionnée
    4. les plugins publiés sont livrés aux deux projets (« livrer »), qui publient quand ils veulent

« suite » lit l'état des trois dépôts et dit où en est chaque travail et quoi faire maintenant. Il ne change rien. Les chantiers sans
commit, les travaux d'un seul projet, les fichiers changés à deux endroits et les versions en préparation sont lus par suivi.py.
« livrer » prépare la mise à jour de chaque projet dans un dossier à part. Il ne fusionne jamais."""
import json, os, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

from . import approbation, chantier, contrat, controle, depot, suivi
from .source import (HOTES, Erreur, ROOT, dossier_principal, generer, git, lire, projets, publie, sources, versions)

BRANCHE = "livraison/ap-plugins"            # dans chaque projet ; refaite à chaque livraison, jamais travaillée à la main


def github(depot_git):
    """« compte/dépôt » de l'origine, ou None."""
    m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?$", git("remote", "get-url", "origin", ici=depot_git))
    return m.group(1) if m else None


def gh(*a, ici=None, delai=60):
    """Sortie de gh, ou None (absent, hors ligne, pas connecté) : la coordination marche sans, avec moins de détails."""
    if not shutil.which("gh"):
        return None
    try:
        r = subprocess.run(["gh", *a], cwd=ici, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=delai)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def reference(ici):
    return next((r for r in ("origin/main", "main") if git("rev-parse", "-q", "--verify", r + "^{commit}", ici=ici)), None)


def branches(ici):
    """{branche : (référence la plus avancée, déjà poussée ?)} des travaux pas encore dans main."""
    base, out = reference(ici), {}
    for ref in git("for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes/origin", ici=ici).splitlines():
        nom = re.sub(r"^refs/(heads|remotes/origin)/", "", ref)
        if nom in ("HEAD", "main", BRANCHE) or git("rev-list", "--count", f"{base}..{ref}", ici=ici) in ("", "0"):
            continue
        vu = out.get(nom)
        if vu and git("rev-list", "--count", f"{vu[0]}..{ref}", ici=ici) == "0":
            continue
        out[nom] = (ref, bool(git("rev-parse", "-q", "--verify", f"refs/remotes/origin/{nom}^{{commit}}", ici=ici))
                    and git("rev-list", "--count", f"refs/remotes/origin/{nom}..{ref}", ici=ici) == "0")
    return out


def controles(ici, nom, ref):
    """Contrôles GitHub du dernier commit de cette branche : « réussis », « en échec », « en cours », ou None (inconnus)."""
    ou = github(ici)
    t = gh("run", "list", "-R", ou, "-b", nom, "-c", git("rev-parse", ref, ici=ici), "--json", "status,conclusion",
           delai=20) if ou else None
    r = json.loads(t) if t else []
    if not r:
        return None
    if any(x["status"] != "completed" for x in r):
        return "en cours"
    return "en échec" if any(x["conclusion"] not in ("success", "skipped", "neutral") for x in r) else "réussis"


def travaux(deps):
    """[{nom, ref, poussee, plugins, retard, projets : {hôte : (ref, poussée, retard)}}] ; ceux d'un seul projet : suivi.py."""
    ici, la = branches(ROOT), {h: branches(d) for h, d in deps.items()}
    base, out = reference(ROOT), []
    for nom, (ref, poussee) in sorted(ici.items()):
        f = git("diff", "--name-only", f"{base}...{ref}").splitlines()
        out.append({"nom": nom, "ref": ref, "poussee": poussee, "plugins": sorted({chantier.sujet(x) for x in f} - {None}),
                    "retard": int(git("rev-list", "--count", f"{ref}..{base}") or 0),
                    "projets": {h: (*b[nom], int(git("rev-list", "--count", f"{b[nom][0]}..{reference(deps[h])}", ici=deps[h]) or 0))
                                for h, b in la.items() if nom in b}})
    return out


def avance(depot_projet, src, commit):
    """Pourquoi ce projet est en avance sur « commit » (y livrer reviendrait en arrière), ou None."""
    la = depot.suivi(depot_projet)["commit"]
    la = la.removesuffix("+modifié") if la else None
    if la and commit and la != commit and git("cat-file", "-t", la) == "commit" and git("rev-list", "--count", f"{commit}..{la}") != "0":
        return f"ses plugins viennent de {la[:9]}, pas encore dans ce qui est publié ici"
    hote = depot.quel_hote(depot_projet)
    neuves, mieux = versions(generer(hote, src)), []
    for pid, v in versions(presents(depot_projet, neuves)).items():
        if controle.numero(v) > controle.numero(neuves.get(pid)):
            mieux.append(f"{pid} {v} là-bas, {neuves[pid]} ici")
    return ", ".join(mieux) or None


def presents(depot_projet, ids):
    nom = HOTES[depot.quel_hote(depot_projet)].lower()
    out = {}
    for pid in ids:
        rel = f"sdk/{nom}_plugin.py" if pid == "sdk" else f"{pid}/plugin.json"
        b = lire(os.path.join(depot_projet, "plugins", *rel.split("/")))
        if b:
            out[rel] = b
    return out


def publiees(ici):
    """Étiquettes des versions publiées sur GitHub, la plus récente d'abord ; préversions comptées, brouillons non. None : inconnues."""
    ou = github(ici)
    t = gh("release", "list", "-R", ou, "-L", "30", "--json", "tagName,isDraft", delai=20) if ou else None
    return None if t is None else [x["tagName"] for x in json.loads(t or "[]") if not x["isDraft"]]


def suite(dire=print):
    """État des travaux et prochaines étapes, dans l'ordre. Renvoie la liste des étapes."""
    deps = projets()
    with ThreadPoolExecutor(8) as ensemble:
        list(ensemble.map(lambda d: git("fetch", "-q", "origin", ici=d), (ROOT, *deps.values())))
        etapes, lots = [], travaux(deps)
        connus = {t["nom"] for t in lots}
        seuls = suivi.d_un_projet(deps, {h: branches(d) for h, d in deps.items()}, connus)
        ouverts = suivi.ouverts(deps, connus | {b for _, b, *_ in seuls})
        # GitHub, tout à la fois : contrôles de chaque branche, versions publiées de chaque projet
        voulus = [(ROOT, t["nom"], t["ref"]) for t in lots] + [(deps[h], t["nom"], x[0]) for t in lots for h, x in t["projets"].items()]
        voulus += [(deps[h], b, ref) for h, b, ref, _ in seuls]
        vus = dict(zip([(d, b) for d, b, _ in voulus], ensemble.map(lambda x: controles(*x), voulus)))
        parues = dict(zip(deps, ensemble.map(publiees, deps.values())))
    dire(f"Publié ici : {publie()} ({git('rev-parse', '--short', publie())})")
    for h in HOTES:
        if h not in deps:
            dire(f"{HOTES[h]} : dépôt absent à côté de {os.path.basename(dossier_principal())}, pas suivi")
    # --- travaux en cours
    dire("\nTravaux en cours" if lots or seuls or ouverts else "\nAucun travail en cours")
    for t in lots:
        etat = vus[ROOT, t["nom"]]
        lies = {h: (*x, vus[deps[h], t["nom"]]) for h, x in t["projets"].items()}
        dire(f"  {t['nom']} : {', '.join(t['plugins']) or 'documentation'} ; contrôles {etat or 'inconnus'}"
             + ("" if t["poussee"] else " ; pas poussé") + (f" ; {t['retard']} commit(s) de retard" if t["retard"] else ""))
        for h, (_, poussee, retard, e) in lies.items():
            dire(f"      liée dans {HOTES[h]} ; contrôles {e or 'inconnus'}" + ("" if poussee else " ; pas poussée")
                 + (f" ; {retard} commit(s) de retard" if retard else ""))
        faire = []
        for h, (_, poussee, retard, e) in lies.items():
            nom = HOTES[h]
            faire.append(f"{nom} : y fusionner main dans {t['nom']}" if retard else f"{nom} : pousser {t['nom']}" if not poussee else
                         f"{nom} : corriger {t['nom']}, contrôles en échec" if e == "en échec" else
                         f"{nom} : attendre les contrôles de {t['nom']}" if e == "en cours" else
                         f"{nom} : " + ("" if e else "vérifier les contrôles, puis ") + f"fusionner {t['nom']} dans main")
        if faire:
            faire.append(f"ensuite seulement, ici : relever les contrats, puis fusionner {t['nom']}")
        else:
            faire.append(f"ici : fusionner main dans {t['nom']}" if t["retard"] else f"ici : pousser {t['nom']}" if not t["poussee"] else
                         f"ici : corriger {t['nom']}, contrôles en échec" if etat == "en échec" else
                         f"ici : attendre les contrôles de {t['nom']}" if etat == "en cours" else
                         "ici : " + ("" if etat else "vérifier les contrôles, puis ") + f"fusionner {t['nom']} dans main")
        src = sources(t["ref"])
        for p in sorted({p for h in HOTES for p, _ in approbation.manquantes(h, src, t["ref"])}):
            dire(f"      {p} : pas encore approuvé dans cet état")
            faire.insert(0, f"faire examiner {p} (apx.py approuver), par une autre session que celle qui l'a écrit")
        etapes += [(t["nom"], x) for x in faire]
    for h, b, _, poussee in seuls:
        dire(f"  {b} : {HOTES[h]} seulement ; contrôles {vus[deps[h], b] or 'inconnus'}" + ("" if poussee else " ; pas poussé"))
    for b, ou in ouverts:
        dire(f"  {b} : ouvert, rien de validé encore (" + ", ".join(f"{n} : {x} fichier(s) changé(s)" if x else n for n, x in ou) + ")")
    for nom, x, b in suivi.chevauchements(deps, connus):
        dire(f"  ATTENTION, {nom} : {x} est changé dans {' et '.join(b)}")
    # --- ce qui se gêne
    for i, a in enumerate(lots):
        for b in lots[i + 1:]:
            commun = sorted(set(a["plugins"]) & set(b["plugins"]))
            if not git("merge-tree", "--write-tree", a["ref"], b["ref"]):
                dire(f"  CONFLIT à prévoir entre {a['nom']} et {b['nom']}" + (f" ({', '.join(commun)})" if commun else ""))
                etapes.append((b["nom"], f"ici : fusionner {a['nom']} avant de finir {b['nom']}, ils changent les mêmes lignes"))
            elif commun:
                dire(f"  {a['nom']} et {b['nom']} touchent tous deux {', '.join(commun)} (sans conflit)")
    # --- projets
    dire("\nProjets")
    pub, ref = sources(publie()), git("rev-parse", publie())
    attend = {h for t in lots for h in t["projets"]}
    for h, d in deps.items():
        try:
            with contrat.arbre(d, reference(d)) as neuf:
                pourquoi = avance(neuf, pub, ref)
                ecarts = depot.comparer(neuf, pub)[2]
                _, c = contrat.extraire(neuf)
                erreurs = [x for x in controle.controler(pub, contrats={h: c})[0] if HOTES[h] in x]
                change = contrat.differences(contrat.charger(h), c)
        except (Erreur, subprocess.TimeoutExpired) as e:
            dire(f"  {HOTES[h]} : illisible : {e}")
            etapes.insert(0, (HOTES[h], "son main est illisible par le cœur, voir ci-dessus"))
            continue
        if pourquoi:
            dire(f"  {HOTES[h]} : en avance ({pourquoi}) : rien à y livrer avant la fusion ici")
        elif ecarts:
            p = sorted({r.split("/")[0] for r in ecarts})
            dire(f"  {HOTES[h]} : à livrer : {', '.join(p)}")
            etapes.append((HOTES[h], f"python tools/apx.py livrer {h}" + (" (peut attendre la fusion de sa branche liée)" if h in attend else "")))
        else:
            dire(f"  {HOTES[h]} : à jour")
        v = suivi.version(d, reference(d), parues[h])
        if v:
            dire(f"  {HOTES[h]} : {v}")
        if change:
            dire(f"  {HOTES[h]} : ce qu'il offre aux plugins a changé ({', '.join(x[0] for x in change)})")
            etapes.append((HOTES[h], f"python tools/apx.py contrat, sur un {HOTES[h]} à jour"))
        for p, x in approbation.manquantes(h, pub, publie()):
            dire(f"  PAS APPROUVÉ : {p} : {x}")
            etapes.insert(0, (HOTES[h], f"examiner {p} avant toute livraison : python tools/apx.py approuver {h} {p} --motif …"))
        for x in erreurs:
            dire(f"  INCOMPATIBLE : {x}")
            etapes.insert(0, (HOTES[h], f"corriger : {x}"))
    dire("\nÀ faire maintenant" if etapes else "\nRien à faire")
    for n, (nom, x) in enumerate(etapes, 1):
        dire(f"  {n}. [{nom}] {x}")
    return etapes


def livrer(hotes, pousser=False, dire=print):
    """Prépare la mise à jour des plugins de chaque projet : dossier à part, partant de son main, contrôlé et validé."""
    deps, rates = projets(), 0
    pub, ref = sources(publie()), git("rev-parse", publie())
    for h in hotes:
        nom = HOTES[h]
        try:
            if h not in deps:
                raise Erreur(f"dépôt absent à côté de {os.path.basename(dossier_principal())}")
            un_projet(h, deps[h], pub, ref, pousser, dire)
        except (Erreur, subprocess.TimeoutExpired) as e:
            dire(f"{nom} : rien de livré. {e}")
            rates += 1
    return int(bool(rates))


def un_projet(h, d, pub, ref, pousser, dire):
    nom, bas = HOTES[h], HOTES[h].lower()
    git("fetch", "-q", "origin", ici=d)
    base, ou = reference(d), d + "-livraison"
    if os.path.isdir(ou):
        if git("status", "--porcelain", ici=ou) or git("branch", "--show-current", ici=ou) != BRANCHE:
            raise Erreur(f"{ou} contient un travail non validé : le ranger d'abord")
        git("worktree", "remove", ou, ici=d, exige=True)
    git("worktree", "prune", ici=d)
    git("worktree", "add", "-q", "--no-track", "-B", BRANCHE, ou, base, ici=d, exige=True)
    garde = False
    try:
        pourquoi = avance(ou, pub, ref)
        if pourquoi:
            raise Erreur(f"Il est en avance : {pourquoi}. Fusionner d'abord ce travail ici (apx.py suite)")
        avant = versions(presents(ou, ["sdk", *{r.split("/")[0] for r in pub if "/" in r}]))
        if not depot.comparer(ou, pub)[2]:
            dire(f"{nom} : déjà à jour")
            return
        refuses = approbation.manquantes(h, pub, publie())
        if refuses:
            raise Erreur("Pas approuvés :\n  " + "\n  ".join(f"{p} : {x}" for p, x in refuses))
        depot.deposer(ou, dire=lambda *_: None, src=pub, commit=ref)
        _, c = contrat.extraire(ou)
        mal = [x for x in controle.controler(pub, contrats={h: c})[0] if nom in x]
        if mal:
            raise Erreur("Incompatible avec son main :\n  " + "\n  ".join(mal))
        essai = next(x for x in ("tools/test_ap_plugins.py", "tests/test_ap_plugins.py") if os.path.isfile(os.path.join(ou, x)))
        maj = f"web/{bas}_update.py"
        for a in ([maj, "--manifest", ".", "release.json"], [maj, "--check-manifest"], [essai]):
            r = subprocess.run([sys.executable, *a], cwd=ou, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                               env=dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1"))
            if r.returncode:
                raise Erreur(f"{' '.join(a)} :\n{(r.stdout + r.stderr).strip()[-1500:]}")
        apres = versions(generer(h, pub))
        change = [f"{p} {avant.get(p, 'nouveau')} → {v}" if p in avant else f"{p} {v} (nouveau)" for p, v in apres.items() if avant.get(p) != v]
        change += [f"{p} (retiré)" for p in avant if p not in apres and not os.path.isdir(os.path.join(ou, "plugins", p))]
        titre = "Plugins d'AP-Plugins : " + (", ".join(change) or "mise à jour")
        git("add", "-A", ici=ou, exige=True)
        git("commit", "-q", "-m", (titre if len(titre) < 100 else "Plugins d'AP-Plugins mis à jour") + f"\n\nSource : AP-Plugins {ref}\n"
            + "\n".join("- " + x for x in change), ici=ou, exige=True)
        garde = True
        dire(f"{nom} : {', '.join(change) or 'fichiers mis à jour'}\n  prêt dans {ou}, branche {BRANCHE}")
        if not pousser:
            dire("  rien n'est poussé (--pousser : pousse la branche et ouvre la demande de fusion)")
            return
        git("push", "-q", "--force", "origin", f"{BRANCHE}:{BRANCHE}", ici=ou, exige=True)
        gh_ou = github(d)
        url = gh_ou and (gh("pr", "list", "-R", gh_ou, "-H", BRANCHE, "--json", "url", "-q", ".[0].url") or gh(
            "pr", "create", "-R", gh_ou, "-H", BRANCHE, "-B", "main", "-t", titre[:200], "-b",
            f"Plugins publiés par AP-Plugins ({ref[:12]}).\n\n" + "\n".join("- " + x for x in change)))
        dire(f"  poussé ; {url or 'demande de fusion à ouvrir sur GitHub'}")
    finally:
        if not garde:                       # rien à garder : ni dossier ni branche
            git("worktree", "remove", "--force", ou, ici=d)
            git("branch", "-D", BRANCHE, ici=d)
