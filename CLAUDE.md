# Consignes pour les sessions de travail

Plusieurs sessions développent ici en même temps, avec AudioPiTx et AudioPiRx à côté. Le cœur (`tools/apx.py`) les coordonne.

## La règle

**Tout développement de plugin, nouveau ou modifié, même d'une ligne, est vérifié et approuvé par AP-Plugins avant d'entrer dans
AudioPiTx ou AudioPiRx.** AP-Plugins s'assure que tout est bon pour les deux projets, même si le plugin n'est livré qu'à l'un d'eux.
Règle fixée par l'utilisateur le 2026-12-31 ; lui seul peut y faire une exception.

Un plugin se développe donc ici, jamais dans `plugins/` d'un projet. Sans approbation : ni livraison, ni fusion dans le `main` d'un
projet, ni version, ni installation durable sur un Pi (un essai sur un Pi reste permis, avec l'accord de l'utilisateur).

## Comment

**Le cœur est le garant d'AudioPiTx et d'AudioPiRx** : aucun plugin n'y entre sans être approuvé, et approuver veut dire « examiné, il
ne perturbe en aucun cas le cœur de ce projet » (moteur audio, page web, réglages, autres plugins, système).

1. **Commencer par `python tools/apx.py suite`** : travaux en cours dans les trois dépôts, approbations manquantes, conflits, et quoi
   faire, dans l'ordre. Le relancer avant toute fusion, livraison ou version.
   **Avant d'écrire quoi que ce soit, vérifier les autres sessions** (règle de l'utilisateur, 2026-12-31) : la liste des sessions
   ouvertes, `suite`, les fichiers déjà changés dans leurs dossiers, en lecture seule. Puis annoncer aux sessions concernées les fichiers
   qu'on va toucher, et attendre leur réponse s'ils sont aussi à elles.
   **Le cœur est le chef d'orchestre** (règle de l'utilisateur, 2026-12-31) : avant une étape qui touche les autres (fusion, livraison,
   essai sur un Pi, version), annoncer son plan à la session qui tient le cœur, suivre l'ordre qu'elle donne, puis lui rendre compte.
   Elle ordonne le travail ; elle ne remplace pas l'accord de l'utilisateur, sauf pour pousser une branche de travail (point 6).
2. **Un plugin, un chantier** : `apx.py chantier ID`, et travailler dans son dossier, jamais dans celui d'une autre session. S'il faut
   aussi changer un moteur ou une page web : `--projets`, qui ouvre des branches liées, de même nom.
3. **Approbation** : la session qui a écrit un plugin ne l'approuve pas. Celle qui tient le cœur relit tout le changement, puis
   `apx.py approuver ID --motif "…"`. Le motif dit la vérité : ce qui a été relu, sur quel Pi c'est essayé, ce qui ne l'est pas.
   Le moindre changement ensuite fait tomber l'approbation.
4. **En cas de doute, refuser.** Ne jamais élargir une règle ou une limite de `coeur/approbation.py` pour faire passer un plugin sans
   l'accord de l'utilisateur, ni écrire `approbations.json` à la main.
5. **Ordre des fusions** : les projets d'abord, puis les contrats, puis ici. `livrer` ensuite. Jamais de copie à la main dans `plugins/`
   d'un projet, et jamais de `--force` ni d'`--essai` vers un `main`.
6. **Accords** (règle de l'utilisateur, 2026-12-31) : pour pousser une branche de travail, demander l'accord de la session qui tient le
   cœur ; il suffit. Pour fusionner dans un `main`, publier une version, toucher à un Pi (essai compris) ou écrire dans le MPK mini :
   l'accord de l'utilisateur.
7. **Améliorer le cœur** (même règle) : signaler à la session qui le tient ce qui manque à ses outils ou les rendrait meilleurs.
8. **Les cœurs d'AudioPiTx et d'AudioPiRx restent bons** (règles de l'utilisateur, 2026-12-31) : la session qui tient le cœur s'en
   assure, et celle qui écrit le plugin lui rend compte. Au moindre écart, s'arrêter et la prévenir.
   - Quand un nouveau plugin est développé, à chaque étape importante, pour les deux projets : `apx.py controler --chantiers`,
     `apx.py examiner ID`, `apx.py banc --essai`, et les essais croisés (`tests/essai_croise.py DEPOT`).
   - Quand un nouveau plugin est testé sur un vrai Pi, avant, pendant et après : moteur audio, coupures, pire période, page web,
     réglages, autres plugins. Puis vérifier que le Pi est revenu à son état d'avant.
9. **Vérifier les ADC et DAC branchés** (règle de l'utilisateur, 2026-12-31) : avant toute mesure, comparaison ou essai sur un Pi,
   identifier les cartes réellement branchées, en entrée et en sortie. Ni les réglages, ni les notes, ni un ancien bilan ne suffisent :
   `ADC_MCLK=1` affiche « sans quartz » quelle que soit la carte, et un DAC placé derrière une sortie S/PDIF ne se voit pas du Pi. Dans
   le doute, le demander à l'utilisateur. Écrire la carte dans les relevés, et ne jamais comparer des mesures faites avec deux cartes
   différentes.
10. **Ménager la session qui tient le cœur** : chaque message lui fait relire toute sa conversation.
    - Ne lui écrire que pour une décision, une relecture, un Pi pris ou rendu, ou un écart. Pas de simple accusé de réception.
    - Regrouper le reste dans le prochain message utile : un seul par étape, avec commits, résultats et ce qui est attendu d'elle.
    - Un écart ou un danger pour un Pi se signale toujours tout de suite.
    - Quand un lot est fini (fusionné, livré, Pi rendus), continuer le cœur dans une nouvelle session, qui commence par
      `apx.py suite`. Noter avant dans `TODO.md` ce que `suite` ne montre pas : accords donnés, décisions en attente.

Sous Windows : `PYTHONUTF8=1`. Contrôles avant de valider : `apx.py controler --depuis origin/main`, `apx.py banc --essai`,
`tests/test_*.py`.
