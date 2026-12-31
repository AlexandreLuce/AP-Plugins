"""Écriture des plugins livrés dans un projet, et état des versions partout."""
import json, os

from .source import (HOTES, IGNORE, ROOT, Erreur, dossier_principal, ecrire, empreinte, fiche, generer, git, lire, plugins,
                     projets, publie, quel_hote, requis, sources, versions)

SUIVI = "ap-plugins.json"                   # dans plugins/ du projet : commit d'origine et empreinte de chaque fichier


def suivi(depot):
    """Dernier dépôt ; avant le premier : les fichiers du projet au moment de l'import, pour voir s'ils ont changé depuis."""
    b = lire(os.path.join(depot, "plugins", SUIVI))
    if b:
        return json.loads(b)
    b = lire(os.path.join(ROOT, "integration", HOTES[quel_hote(depot)] + ".depart.json"))
    return dict(json.loads(b), commit=None) if b else {"commit": None, "fichiers": {}}


def en_essai(depot, src=None, nommes=()):
    """Plugins « essai » pour ce projet à déposer sur une branche d'essai : ceux que son moteur inclut (il ne compilerait pas sans eux),
    et ceux qu'on nomme. Les autres restent ici."""
    src, hote = sources() if src is None else src, quel_hote(depot)
    possibles = {p for p in plugins(src) if fiche(src, p)[hote] == "essai"}
    if set(nommes) - possibles:
        raise Erreur(f"pas en essai pour {HOTES[hote]} : {', '.join(sorted(set(nommes) - possibles))}")
    return sorted(possibles & {*nommes, *(r.split("/")[0] for r in requis(depot))})


def comparer(depot, src=None, essai=()):
    """(projet, version générée, {chemin : (état, modifié là-bas depuis le dernier dépôt)}). essai : plugins « essai » à compter aussi ;
    rien par défaut, pour qu'un tel plugin arrivé dans un main se voie."""
    hote = quel_hote(depot)
    src = sources() if src is None else src
    voulu, connu = generer(hote, src), suivi(depot)["fichiers"]
    if essai:
        voulu.update(generer(hote, src, ("essai",), essai))
    ecarts = {}
    for rel in sorted(set(voulu) | set(connu)):
        ici = lire(os.path.join(depot, "plugins", *rel.split("/")))
        neuf = voulu.get(rel)
        if ici == neuf:
            continue
        etat = "absent" if ici is None else "retiré de la source" if neuf is None else "différent"
        ecarts[rel] = (etat, ici is not None and empreinte(ici) != connu.get(rel))
    # fichier ajouté là-bas dans le dossier d'un plugin commun : inconnu ici
    for pid in sorted({r.split("/")[0] for r in voulu}):
        haut = os.path.join(depot, "plugins", pid)
        for d, _, noms in os.walk(haut):
            for f in noms:
                rel = pid + "/" + os.path.relpath(os.path.join(d, f), haut).replace(os.sep, "/")
                if rel not in voulu and rel not in connu and not IGNORE.search(rel):
                    ecarts[rel] = ("inconnu de la source", True)
    return hote, voulu, ecarts


def etat(depot, src=None):
    note = suivi(depot)
    essai, s = note.get("non_approuves", ()), note["commit"]
    hote, voulu, ecarts = comparer(depot, src, essai)
    print(f"{HOTES[hote]} : {len(voulu)} fichiers communs, dernier dépôt : {s or 'jamais'}")
    if essai:
        print(f"  dépôt d'essai, pas pour son main ; pas approuvés : {', '.join(essai)}")
    besoin = requis(depot)
    for rel, (quoi, local) in ecarts.items():
        print(f"  {quoi:22} {rel}" + ("   (modifié là-bas)" if local else "")
              + (f"   (inclus par {besoin[rel]} : « deposer » refusera)" if rel in besoin and rel not in voulu else ""))
    print("  à jour" if not ecarts else f"  {len(ecarts)} écart(s)")
    return bool(ecarts)


def deposer(depot, force=False, dire=print, src=None, commit=None, essai=()):
    """Écrit les plugins livrés de « src » (le dossier de travail par défaut) dans ce projet. essai : plugins pas approuvés, ou encore
    « essai » dans leur fiche, notés comme tels : les contrôles du projet les refusent, une branche d'essai ne peut donc pas finir dans
    son main."""
    hote, voulu, ecarts = comparer(depot, src, essai)
    # même avec --force : retirer un fichier que le moteur inclut l'empêcherait de compiler
    perdus = [f"{r} (inclus par {p})" for r, p in sorted(requis(depot).items()) if ecarts.get(r, ("",))[0] == "retiré de la source"]
    if perdus:
        raise Erreur(f"{HOTES[hote]} ne compilerait plus sans ces fichiers, qui ne lui sont pas livrés :\n  " + "\n  ".join(perdus)
                     + f"\nPasser leur plugin à « livre » pour {hote} dans son ap.json, une fois essayé sur un Pi, ou retirer d'abord "
                     "cette inclusion du projet. Sur une branche d'essai seulement : --essai. Rien n'a été écrit.")
    from .coordination import avance       # ici : coordination se sert de ce module
    recul = None if force else avance(depot, sources() if src is None else src, commit or git("rev-parse", "HEAD"))
    if recul:
        raise Erreur(f"{HOTES[hote]} est en avance, y déposer reviendrait en arrière : {recul}.\nFusionner d'abord ce travail ici "
                     "(apx.py suite), ou --force.")
    touches = [r for r, (quoi, local) in ecarts.items() if local and quoi != "inconnu de la source"]
    if touches and not force:
        raise Erreur(f"modifiés dans {HOTES[hote]} et pas dans la source :\n  " + "\n  ".join(touches)
                     + "\nReporter ces changements ici d'abord, ou --force pour les écraser.")
    ecrire(os.path.join(depot, "plugins"), {r: voulu[r] for r in ecarts if r in voulu})
    for rel, (quoi, _) in ecarts.items():
        if quoi == "retiré de la source":
            os.remove(os.path.join(depot, "plugins", *rel.split("/")))
        elif quoi == "inconnu de la source":
            dire(f"  laissé en place, inconnu de la source : {rel}")
    if commit is None:
        commit = (git("rev-parse", "HEAD") or "sans commit") + ("+modifié" if git("status", "--porcelain", "--", "plugins", "sdk") else "")
    note = {"source": "AP-Plugins", "commit": commit, "fichiers": {r: empreinte(b) for r, b in voulu.items()}}
    if essai:
        note["non_approuves"] = sorted(essai)
    ecrire(os.path.join(depot, "plugins"), {SUIVI: (json.dumps(note, indent=1, ensure_ascii=False) + "\n").encode()})
    dire(f"{HOTES[hote]} : {sum(r in voulu for r in ecarts)} fichier(s) écrit(s), source {commit[:12]}. Reste à régénérer son "
         "release.json, à lancer ses contrôles et à valider.")
    if essai:
        dire(f"  dépôt d'essai, pas pour son main : ses contrôles refuseront {', '.join(sorted(essai))}, pas approuvé(s).")


def tableau():
    """Versions : ce dossier, ce qui est publié, ce que chaque projet contient."""
    ici, ref = sources(), publie()
    pub = sources(ref)
    dep = projets()
    v = {h: versions(generer(h, ici, ("livre", "essai"))) for h in HOTES}
    vp = {h: versions(generer(h, pub, ("livre", "essai"))) for h in HOTES}
    chez = {}
    for h, d in dep.items():
        f = {}
        for pid in ["sdk", *plugins(ici)]:
            nom = f"sdk/{HOTES[h].lower()}_plugin.py" if pid == "sdk" else f"{pid}/plugin.json"
            b = lire(os.path.join(d, "plugins", *nom.split("/")))
            if b:
                f[nom] = b
        chez[h] = versions(f)
    print(f"Publié : {ref} ({git('rev-parse', '--short', ref)}), dossier : {os.path.basename(ROOT)}"
          f" ({git('branch', '--show-current') or 'sans branche'}), projets à côté de {os.path.basename(dossier_principal())}\n")
    print(f"{'plugin':16}{'ici':9}{'publié':9}" + "".join(f"{n:21}" for n in HOTES.values()))
    for pid in ["sdk", *plugins(ici)]:
        e = {"tx": "livre", "rx": "livre"} if pid == "sdk" else fiche(ici, pid)
        cases = []
        for h in HOTES:
            la = chez.get(h, {}).get(pid)
            retard = e[h] == "livre" and la != vp[h].get(pid)
            cases.append("—" if e[h] == "absent" else f"{e[h]} {la or '·'}" + (" à déposer" if retard and h in dep else ""))
        num = next((v[h][pid] for h in HOTES if pid in v[h]), "?")
        print(f"{pid:16}{num:9}{next((vp[h][pid] for h in HOTES if pid in vp[h]), '·'):9}" + "".join(f"{c:21}" for c in cases))
