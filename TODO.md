# Feuille de route d'AP-Plugins

Le fil conducteur du dépôt : les plugins communs à [AudioPiTx](https://github.com/AlexandreLuce/AudioPiTx) (ADTX) et
[AudioPiRx](https://github.com/AlexandreLuce/AudioPiRx) (ADRX), leur SDK, et le cœur qui garantit qu'ils tiennent dans les deux. Le
moteur audio, la page web et l'installation se développent dans chaque projet. Une case est cochée quand le chantier est dans `main`
et ses contrôles réussis.

L'état de chaque plugin (ici, publié, dans chaque projet) ne se note pas ici : `python tools/apx.py versions` le lit.

## Fondations

- [x] **1. Plugins des deux projets réunis en une source** (2026-12-31 ; versions générées identiques aux originaux)
- [x] **2. AudioPiTx et AudioPiRx raccordés** (2026-12-31 ; leurs contrôles signalent un plugin modifié sur place)
- [x] **3. Le cœur** (2026-12-31) : contrat de chaque projet extrait de son code, contrôle des plugins face aux deux, un chantier par
  plugin, banc sans Pi
- [x] **4. Sécurité et participation** (2026-12-31, sur le modèle d'AudioPiTx) : signalement privé des failles, analyse du code,
  recherche de secrets, `SECURITY.md`, `CONTRIBUTING.md`, formulaires de tickets
- [x] **12. Le cœur garant des projets** (2026-12-31) : aucun plugin livré sans approbation, liée à son contenu exact ; examen du code, du
  contrat et mesures sur le banc ; `suite` et `livrer` coordonnent les trois dépôts, jamais en arrière
- [x] **25. Rien d'invisible entre sessions** (2026-12-31) : `suite` montre aussi les chantiers sans commit, les travaux
  d'un seul projet, un même plugin changé à deux endroits et la version qu'un projet prépare ; `pi` dit ce qui est installé sur un Pi

## Plugins

Chaque plugin passe par les mêmes étapes : chantier, banc, examen et approbation (`apx.py approuver`), essai sur un Pi de chaque projet,
livraison.

### En cours

- [ ] **15. TB-303, ligne de basse** (`tb303` 1.0.0, avec `midi` 2.8.0 et `synth` 1.0.1 ; écrite et relue, branches `plugin/tb303`)
  - [ ] son et séquenceur 16 pas, avec accent et glissé, comptés en trames dans le moteur ; carte et page (port 8945)
  - [ ] moteurs d'AudioPiTx et d'AudioPiRx : plusieurs instruments additionnés, au lieu du seul synthé
  - [ ] `midi` 2.8.0 : touches transmises à plusieurs instruments ; programme commun « TB-303 + TR-808 » du MPK mini (emplacement 1) et
    son bouton d'appel commun
  - [ ] **à décider par l'utilisateur** : essai de la TB-303 seule sur les deux Pi, et par quelle session (celle de la TR-808 devait le faire).
    Versions figées pour cet essai : AP-Plugins `b405a39`, AudioPiTx `5431a0d`, AudioPiRx `f5dd15d` ; leurs contrôles n'ont plus de rouge
    que l'approbation et ce que corrige le point 30
  - [ ] essai et mesures sur un Pi de chaque projet, écoute, approbation, livraison
  - [ ] au prochain changement du plugin : les commentaires en tête de `tb303.h` et de `main.py` laissent croire que le départ calé avec la
    TR-808 existe déjà (point 26)
- [ ] **17. Les instruments ensemble** : `synth`, `tb303`, puis `tr808`, jouent en même temps sur le Pi le plus lent, sans coupure du son.
  Condition de l'approbation de la TB-303 (à deux) et de la TR-808 (à trois)

### En pause

- [ ] **16. TR-808, boîte à rythmes** (`tr808` 1.0.0, avec `midi` 2.9.0 ; en pause depuis le 2026-12-31, à la demande de l'utilisateur).
  Développement fini et relu ; rien n'est installé sur les Pi. Commits : AP-Plugins `dd370fa`, AudioPiTx `6089e91`, AudioPiRx `6f708ba`,
  branches `plugin/tr808`, sur le PC seulement : ne pas fermer ces trois chantiers. Pour reprendre :
  - [ ] reprendre les `main` et `plugin/tb303` du moment, refaire le dépôt d'essai et les contrôles ; relire ce qui a changé
  - [ ] avec l'accord de l'utilisateur, redemandé (essai, son dans les enceintes, Pi où le laisser pour l'écoute) : un Pi à la fois, avec
    sauvegarde et retour en arrière ; contrôles réservés à Linux (DSP, API, contrat, sécurité, prise locale, moteur isolé, dates extrêmes),
    puis mesures à trois instruments, limiteur compris, comparées à la version publiée du moment, du son en lecture
  - [ ] écoute, approbation, livraison
- [ ] **26. Départ calé de la TB-303 et de la TR-808** (à décider par l'utilisateur) : aujourd'hui, chacune part à son propre instant et à
  son propre tempo. Il manque de quoi partager le repère et le tempo ; les moteurs savent déjà compter à partir d'un repère commun
- [ ] **27. Programme « acid » du MPK mini depuis le pad B6** des programmes Synthé et Sirène (à décider par l'utilisateur)

### À essayer sur un Pi

- [ ] **7. Avec du son en lecture** : écoute de tous les plugins mis à jour le 2026-12-31, une vraie LED infrarouge, d'autres surfaces MIDI
  que le MPK mini
- [ ] **18. Mixage et sons 8 bits de la sirène** : à juger à l'oreille, et charge à mesurer sur un Pi 2
- [ ] **6. Discord sur le récepteur** : en essai (`"rx": "essai"`), à essayer sur un Pi avant de le livrer. À chaque version de discord.py :
  voir si PyNaCl peut passer en 1.6.2 (faille connue, sans effet sur la voix, notée dans `requirements.txt`)
- [ ] **19. Bluetooth** : liaison par Ethernet, autres appareils, Pi 2 (AudioPiTx, avant sa 1.0)

### À relire

- [ ] **14. Relecture ligne à ligne** des plugins approuvés d'office le 2026-12-31, parce que déjà publiés. Dans cet ordre, du plus exposé
  au moins exposé :
  - [x] `sdk` 1.7.1 (2026-12-31) : relu en entier, avec le lecteur du flux audio ; rien qui gêne un projet. Corrigé dans la 1.7.2, sauf le
    récepteur :
    - `status` : un texte au codage abîmé (nom de fichier ou d'appareil) arrête le plugin ; deux fils qui publient ensemble se gênent
    - préréglages : un fichier avec NaN, un infini ou une imbrication extrême empêche le plugin de démarrer, au lieu de rendre ceux d'usine
    - récepteur : l'adresse du visiteur n'est pas transmise, des erreurs de mot de passe sur la page d'un plugin bloquent donc cette
      façon de se connecter pour tous (à faire avec AudioPiRx) ; accès gardé 30 s après un changement de mot de passe
  - [ ] pages ouvertes sur le réseau : `analyzer`, `recorder`, `ir`, et le reste de `midi`. Fait le 2026-12-31 : ce qui reçoit les requêtes
    (accès, autres sites, tailles, chemins, délais), sans défaut trouvé ; reste : le fonctionnement d'`analyzer`, d'`ir` et de `midi`
  - [x] `recorder` 1.5.2 (2026-12-31) : relu en entier. Carte SD en erreur pendant qu'un son est présent, il
    réessayait quatre fois par seconde et remplissait le journal. Corrigé dans la 1.5.3
  - [ ] ceux qui parlent à l'extérieur ou au système : `discord`, `bluetooth`, `zerotier`, `wled`, `signal-webhook`
  - [ ] son : `siren`, `delay`, `echo`, `filter`, `autoeq`, `eq10`, `peq`, `mixer`
- [ ] **20. Pensés pour le récepteur aussi** : textes et réglages d'`analyzer`, `peq`, `eq10`, `ir`, `signal-webhook` et `wled`, essayés avec
  plusieurs zones (aujourd'hui, un plugin ne voit que la zone 1)

### À faire ensuite

- [ ] **21. Enregistreur sur le récepteur** : demande d'abord qu'AudioPiRx donne la clé USB aux plugins (`storage`)
- [ ] **22. Relais ou prise connectée de l'ampli** : allumé quand une zone joue (récepteur)
- [ ] **23. Touches de pré-écoute dans `midi`** : quand AudioPiRx aura la pré-écoute

### Fait

- [x] **5. Synthé analogique** (2026-12-31 ; `synth` 1.0.0, avec `midi` 2.7.0 et ses programmes Synthé et Sirène pour le MPK mini mk2) :
  approuvé, installé, mesuré et écouté sur un Pi de chaque projet ; publié dans AudioPiTx 0.9.6 et AudioPiRx 0.4.1

## Cœur

- [ ] **8. Essai sur un Pi depuis le cœur** : installer un plugin en développement sur un Pi de test en une commande, réglages gardés, et
  revenir en arrière. Aujourd'hui fait à la main
- [ ] **9. Charge** : mesurer sur un Pi 2 ce que coûtent les plugins lancés ensemble ; le banc ne le dit pas
- [x] **24. `suite` montre tout** (2026-12-31) : les chantiers ouverts sans rien de validé, deux chantiers qui changent le même plugin, les
  versions en préparation des projets
- [x] **28. `plugin.json` lu par les règles de chaque projet** (2026-12-31) : une limite dépassée, comme le nombre de boutons, se voit ici
- [ ] **29. Commandes mal faites et réglages abîmés dans `examiner`** (branche `hostiles`) : à fusionner avec `synth` 1.0.1, le 1.0.0 est refusé
- [ ] **30. Dépôt d'essai d'un plugin encore « essai »** (branche `depot-essai`, `642ebad`, relue, contrôles GitHub tous réussis) : **fusion
  dans `main` à décider par l'utilisateur**. Ensuite, `plugin/tb303` reprend `main` : l'essai croisé avec la TB-303 dans le moteur n'a
  tourné que sous Windows
- [ ] **31. Essais plus rapides** (branche `essais-rapides`, en relecture) : `tests/tout.py` lance tous les essais par morceaux, en parallèle
- [ ] **32. Télécommande infrarouge 1.1.4** (branche `ir-reglages`, en relecture) : un `home-assistant.json` abîmé l'empêchait de démarrer ;
  défaut trouvé par le point 29

## Sécurité

- [ ] **10. Relecture des plugins qui écoutent le réseau** (`analyzer`, `midi`, `recorder`, `ir`) : pages, mot de passe, requêtes venues
  d'un autre site. AudioPiTx a fait la sienne le 2026-12-25 ; à refaire ici à chaque nouvelle page
- [ ] **11. Dépôt signé** : aujourd'hui, `ap-plugins.json` dit d'où viennent les plugins, et chaque projet signe ses mises à jour
  (AudioPiTx) ; vérifier qu'un dépôt vient bien d'un commit publié pendant les contrôles de chaque projet
- [x] **13. Verrou dans les projets aussi** (2026-12-31) : leurs contrôles refusent un fichier de `plugins/` qui ne vient pas d'ici, et un
  plugin déposé pour essai

## Règles

- Tout développement de plugin est vérifié et approuvé ici, pour AudioPiTx et AudioPiRx, avant d'entrer dans l'un d'eux
  (`apx.py approuver`). L'approbation est donnée par une autre session que celle qui l'a écrit.
- Un plugin se modifie ici, jamais dans `plugins/` d'un projet.
- Une nouvelle version à chaque changement, la même pour les deux projets.
- `livre` dans `ap.json` seulement après un essai sur un vrai Pi de ce projet.
- Quand un projet change ce qu'il offre aux plugins (droit, réglage, traitement), relever son contrat : `apx.py contrat DEPOT`.
