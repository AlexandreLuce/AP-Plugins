# Consignes pour les sessions de travail

Plusieurs sessions développent ici en même temps, avec AudioPiTx et AudioPiRx à côté. Le cœur (`tools/apx.py`) les coordonne.

**Le cœur est le garant d'AudioPiTx et d'AudioPiRx** : aucun plugin n'y entre sans être approuvé, et approuver veut dire « examiné, il
ne perturbe en aucun cas le cœur de ce projet » (moteur audio, page web, réglages, autres plugins, système).

1. **Commencer par `python tools/apx.py suite`** : travaux en cours dans les trois dépôts, approbations manquantes, conflits, et quoi
   faire, dans l'ordre. Le relancer avant toute fusion, livraison ou version.
2. **Un plugin, un chantier** : `apx.py chantier ID`, et travailler dans son dossier, jamais dans celui d'une autre session. S'il faut
   aussi changer un moteur ou une page web : `--projets`, qui ouvre des branches liées, de même nom.
3. **Approbation** : la session qui a écrit un plugin ne l'approuve pas. Celle qui tient le cœur relit tout le changement, puis
   `apx.py approuver ID --motif "…"`. Le motif dit la vérité : ce qui a été relu, sur quel Pi c'est essayé, ce qui ne l'est pas.
   Le moindre changement ensuite fait tomber l'approbation.
4. **En cas de doute, refuser.** Ne jamais élargir une règle ou une limite de `coeur/approbation.py` pour faire passer un plugin sans
   l'accord de l'utilisateur, ni écrire `approbations.json` à la main.
5. **Ordre des fusions** : les projets d'abord, puis les contrats, puis ici. `livrer` ensuite. Jamais de copie à la main dans `plugins/`
   d'un projet, et jamais de `--force` ni d'`--essai` vers un `main`.
6. Pousser, fusionner, publier une version ou mettre à jour un Pi : avec l'accord de l'utilisateur.

Sous Windows : `PYTHONUTF8=1`. Contrôles avant de valider : `apx.py controler --depuis origin/main`, `apx.py banc --essai`,
`tests/test_*.py`.
