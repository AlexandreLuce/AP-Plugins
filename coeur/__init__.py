"""Le cœur d'AP-Plugins : ce qui garantit qu'un plugin tient dans AudioPiTx et dans AudioPiRx.

    source.py    la source neutre, et la version de chaque projet qui en est générée
    contrat.py   ce que chaque projet offre aux plugins, extrait de son code (contrats/)
    controle.py  chaque plugin confronté aux deux contrats
    approbation.py   le garant : examen d'un plugin, approbation de son contenu exact, sans laquelle rien n'est livré
    coordination.py  les travaux en cours dans les trois dépôts, l'ordre des fusions, les livraisons
    depot.py     écriture dans un projet, état des versions
    chantier.py  un dossier et une branche par plugin en développement
    banc.py      tous les plugins ensemble, sans Pi, sur un faux AudioPiTx et un faux AudioPiRx

Tout se lance par tools/apx.py. Bibliothèque standard seule."""
