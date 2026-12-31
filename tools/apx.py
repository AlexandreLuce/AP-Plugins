#!/usr/bin/env python3
"""Plugins communs à AudioPiTx et AudioPiRx : une source, deux versions générées. Le programme est dans coeur/.

Coordonner
    apx.py suite                      où en est chaque travail dans les trois dépôts, et quoi faire maintenant, dans l'ordre
    apx.py pi ADRESSE…                ce qui est installé sur ces Pi, face aux versions publiées ; lecture seule, code 1 s'il y a un écart
    apx.py livrer [tx] [rx]           prépare la mise à jour des plugins de chaque projet (dossier à part, contrôlée, validée) ;
                                      --pousser : pousse sa branche et ouvre la demande de fusion. Ne fusionne jamais

Développer
    apx.py chantier ID                un dossier et une branche pour ce plugin (créé d'après un modèle s'il est nouveau)
    apx.py chantier ID --projets      de même dans AudioPiTx et AudioPiRx, s'il leur faut du neuf : branches liées, même nom
    apx.py chantier ID --fermer       les retire, une fois le travail publié
    apx.py chantiers                  les travaux en cours, et les fichiers touchés par plusieurs
    apx.py banc [tx] [rx] [ID…]       fait tourner ces plugins ensemble, sans Pi (tous et des deux côtés par défaut) ;
                                      relancés dès que leur source change. --reseau : les laisse sortir de ce PC
    apx.py banc --essai [tx] [rx] [ID…]   de même, vérifiés puis arrêtés : code 1 au moindre défaut
    apx.py banc --chantiers …         y ajoute les plugins en cours dans les autres chantiers, tous ensemble

Approuver (rien n'entre dans un projet sans cela)
    apx.py examiner [tx] [rx] [ID…]   ce plugin peut-il perturber le cœur d'AudioPiTx ou d'AudioPiRx ? Code, contrat, mesures
    apx.py approuver [tx] [rx] [ID…] --motif "relu, essayé où"   de même, puis note l'approbation de ce contenu exact
    apx.py approbations               les plugins livrés mais pas approuvés tels qu'ils sont ; code 1 s'il y en a

Contrôler
    apx.py controler [--depuis REF]   source, fiches, et chaque plugin face à ce que chaque projet offre ; --depuis : un
                                      plugin livré changé depuis ce commit doit avoir une nouvelle version
    apx.py controler --chantiers      de même, avec les plugins en cours dans tous les chantiers (deux fois le même port…)
    apx.py contrat DEPOT              relève ce que ce projet offre aux plugins (coeur/contrats/)
    apx.py contrat DEPOT --essai      contrôle les plugins face à ce dépôt tel qu'il est, sans rien écrire

Livrer
    apx.py versions                   chaque plugin : ici, publié, dans chaque projet
    apx.py etat DEPOT                 compare un dépôt (AudioPiTx ou AudioPiRx, reconnu seul) à ce qui est publié
    apx.py deposer DEPOT [--force]    y écrit les plugins publiés et livrés ; refuse d'écraser un fichier modifié là-bas
                                      depuis le dernier dépôt (--force : l'écrase quand même)
    apx.py deposer DEPOT --essai [ID…]  pour une branche d'essai : même pas approuvés, et les plugins « essai » que son moteur inclut
                                      ou qu'on nomme ; notés non approuvés, les contrôles du projet les refusent
    apx.py generer tx|rx DOSSIER      la version d'un projet, plugins en essai compris

« etat » et « deposer » partent de ce qui est publié (origin/main), jamais d'un travail en cours ; --dossier : partir de
ce dossier tel qu'il est."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from coeur import approbation, banc, chantier, contrat, controle, coordination, suivi  # noqa: E402
from coeur.depot import SUIVI, comparer, deposer, en_essai, etat, tableau  # noqa: E402, F401
from coeur.source import (HOTES, Erreur, choisir, ecrire, empreinte, generer, git, lire, nommer, publie, quel_hote,  # noqa: E402, F401
                          sources)


def controler(depuis=None):
    """Erreurs de la source (liste vide : rien à redire)."""
    return controle.controler(depuis=depuis)[0]


def montrer(erreurs, remarques):
    for x in remarques:
        print("remarque :", x)
    for x in erreurs:
        print("ERREUR   :", x)
    print(f"{len(erreurs)} erreur(s), {len(remarques)} remarque(s)" if erreurs or remarques else "source : aucun défaut")
    return int(bool(erreurs))


def main(a):
    options = {x for x in a if x.startswith("--")}
    depuis = None
    if "--depuis" in a:
        i = a.index("--depuis")
        depuis = a[i + 1] if i + 1 < len(a) else None
        if not depuis:
            raise Erreur("--depuis : commit ou branche attendu")
        a = a[:i] + a[i + 2:]
        options.discard("--depuis")
    motif = None
    if "--motif" in a:
        i = a.index("--motif")
        motif = a[i + 1] if i + 1 < len(a) else ""
        a = a[:i] + a[i + 2:]
        options.discard("--motif")
    cmd, *reste = [x for x in a if not x.startswith("--")] or [""]
    permis = {"deposer": {"--force", "--dossier", "--essai"}, "etat": {"--dossier"}, "chantier": {"--fermer", "--projets"}, "livrer": {"--pousser"}, "contrat": {"--essai"},
              "banc": {"--essai", "--reseau", "--chantiers"},
              "controler": {"--chantiers"}}.get(cmd, set())
    if options - permis or (depuis and cmd != "controler") or (motif is not None and cmd != "approuver"):
        raise Erreur(f"option inconnue ici : {' '.join(sorted(options - permis)) or '--depuis'}")
    source = sources
    if "--chantiers" in options:
        autres = chantier.en_cours()
        print("Avec les chantiers en cours :", ", ".join(p for p, _ in autres) or "aucun autre")

        def source():
            return chantier.ensemble(autres)
    if cmd == "generer" and len(reste) == 2 and reste[0] in HOTES:
        f = generer(reste[0], etats=("livre", "essai"))
        ecrire(reste[1], f)
        print(f"{HOTES[reste[0]]} : {len(f)} fichiers dans {reste[1]}")
        return 0
    if (cmd in ("etat", "deposer") and len(reste) == 1) or (cmd == "deposer" and reste and "--essai" in options):
        ref = None if "--dossier" in options else publie()
        src = sources(ref)
        if cmd == "etat":
            return int(etat(reste[0], src))
        refuses = approbation.manquantes(quel_hote(reste[0]), src, ref)
        if refuses and "--essai" not in options:
            raise Erreur("pas approuvés, rien n'est écrit :\n  " + "\n  ".join(f"{p} : {x}" for p, x in refuses)
                         + "\nLes faire examiner (apx.py approuver), ou --essai pour une branche d'essai de ce projet, jamais pour son main.")
        deposer(reste[0], "--force" in options, src=src, commit=git("rev-parse", ref) if ref else None,
                essai={*(p for p, _ in refuses), *(en_essai(reste[0], src, reste[1:]) if "--essai" in options else ())})
        return 0
    if cmd == "controler" and not reste:
        return montrer(*controle.controler(source(), depuis))
    if cmd == "contrat" and len(reste) == 1:
        if "--essai" not in options:
            contrat.relever(reste[0])
            return 0
        h, c = contrat.extraire(reste[0])
        for k, moins, plus, change in contrat.differences(contrat.charger(h), c):
            print(f"contrat de {HOTES[h]} différent, {k} :" + "".join(f" {s}{x}" for s, l in (("-", moins), ("+", plus), ("~", change)) for x in l))
        return montrer(*controle.controler(contrats={h: c}))
    if cmd == "chantier" and len(reste) == 1:
        (chantier.fermer if "--fermer" in options else chantier.ouvrir)(reste[0])
        if "--projets" in options and "--fermer" not in options:
            chantier.lier(reste[0])
        return 0
    if cmd in ("examiner", "approuver"):
        h, ids = [x for x in reste if x in HOTES] or list(HOTES), [x for x in reste if x not in HOTES]
        if cmd == "approuver":
            return approbation.approuver(h, ids, motif)
        return int(any(bad for bad, _ in approbation.examiner(h, ids).values()))
    if cmd == "approbations" and not reste:
        return approbation.lister()
    if cmd == "suite" and not reste:
        coordination.suite()
        return 0
    if cmd == "pi" and reste:
        return suivi.les_pi(reste)
    if cmd == "livrer" and not set(reste) - set(HOTES):
        return coordination.livrer(reste or list(HOTES), "--pousser" in options)
    if cmd == "chantiers" and not reste:
        chantier.lister()
        return 0
    if cmd == "versions" and not reste:
        tableau()
        return 0
    if cmd == "banc":
        return banc.lancer([x for x in reste if x in HOTES] or list(HOTES), [x for x in reste if x not in HOTES],
                           "--essai" in options, "--reseau" in options, source)
    print(__doc__)
    return 2


if __name__ == "__main__":
    for flux in (sys.stdout, sys.stderr):
        flux.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main(sys.argv[1:]))
    except Erreur as e:
        sys.exit(f"Erreur : {e}")
    except KeyboardInterrupt:
        sys.exit(130)
