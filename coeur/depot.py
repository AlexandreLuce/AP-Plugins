"""Écriture des plugins livrés dans un projet, et état des versions partout."""
import json, os, re

from .source import (HOTES, IGNORE, ROOT, Erreur, dossier_principal, ecrire, empreinte, fiche, generer, git, lire, plugins,
                     projets, publie, quel_hote, sources, versions)

SUIVI = "ap-plugins.json"                   # dans plugins/ du projet : commit d'origine et empreinte de chaque fichier


def suivi(depot):
    """Dernier dépôt ; avant le premier : les fichiers du projet au moment de l'import, pour voir s'ils ont changé depuis."""
    b = lire(os.path.join(depot, "plugins", SUIVI))
    if b:
        return json.loads(b)
    b = lire(os.path.join(ROOT, "integration", HOTES[quel_hote(depot)] + ".depart.json"))
    return dict(json.loads(b), commit=None) if b else {"commit": None, "fichiers": {}}


def requis(depot):
    """{fichier de plugins/ : programme du projet qui l'inclut} : sans lui, le moteur audio ne compile plus."""
    depot = os.path.abspath(depot)          # chemins comparables, même pour « ../AudioPiTx » sous Windows
    haut, out, vus = os.path.join(depot, "plugins"), {}, set()
    a_lire = []
    for d, dossiers, noms in os.walk(depot):
        dossiers[:] = [x for x in dossiers if not x.startswith(".") and os.path.join(d, x) != haut]
        a_lire += [os.path.join(d, f) for f in noms if f.endswith((".c", ".h"))]
    while a_lire:
        p = a_lire.pop()
        if p in vus:
            continue
        vus.add(p)
        for m in re.finditer(rb'^[ \t]*#[ \t]*include[ \t]*"([^"\n]+)"', lire(p) or b"", re.M):
            cible = os.path.normpath(os.path.join(os.path.dirname(p), m.group(1).decode("utf-8", "replace")))
            if cible.startswith(haut + os.sep):
                out.setdefault(os.path.relpath(cible, haut).replace(os.sep, "/"), os.path.relpath(p, depot).replace(os.sep, "/"))
                a_lire.append(cible)        # ce fichier peut en inclure d'autres
    return out


def comparer(depot, src=None):
    """(projet, version générée, {chemin : (état, modifié là-bas depuis le dernier dépôt)})."""
    hote = quel_hote(depot)
    voulu, connu = generer(hote, src), suivi(depot)["fichiers"]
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
    hote, voulu, ecarts = comparer(depot, src)
    s = suivi(depot)["commit"]
    print(f"{HOTES[hote]} : {len(voulu)} fichiers communs, dernier dépôt : {s or 'jamais'}")
    besoin = requis(depot)
    for rel, (quoi, local) in ecarts.items():
        print(f"  {quoi:22} {rel}" + ("   (modifié là-bas)" if local else "")
              + (f"   (inclus par {besoin[rel]} : « deposer » refusera)" if rel in besoin and rel not in voulu else ""))
    print("  à jour" if not ecarts else f"  {len(ecarts)} écart(s)")
    return bool(ecarts)


def deposer(depot, force=False, dire=print, src=None, commit=None):
    """Écrit les plugins livrés de « src » (le dossier de travail par défaut) dans ce projet."""
    hote, voulu, ecarts = comparer(depot, src)
    # même avec --force : retirer un fichier que le moteur inclut l'empêcherait de compiler
    perdus = [f"{r} (inclus par {p})" for r, p in sorted(requis(depot).items()) if ecarts.get(r, ("",))[0] == "retiré de la source"]
    if perdus:
        raise Erreur(f"{HOTES[hote]} ne compilerait plus sans ces fichiers, qui ne lui sont pas livrés :\n  " + "\n  ".join(perdus)
                     + f"\nPasser leur plugin à « livre » pour {hote} dans son ap.json, une fois essayé sur un Pi, ou retirer d'abord "
                     "cette inclusion du projet. Rien n'a été écrit.")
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
    ecrire(os.path.join(depot, "plugins"), {SUIVI: (json.dumps(note, indent=1, ensure_ascii=False) + "\n").encode()})
    dire(f"{HOTES[hote]} : {sum(r in voulu for r in ecarts)} fichier(s) écrit(s), source {commit[:12]}. Reste à régénérer son "
         "release.json, à lancer ses contrôles et à valider.")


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
