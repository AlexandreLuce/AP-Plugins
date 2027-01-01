# Feuille de route d'AP-Plugins

Le fil conducteur du dépôt : les plugins communs à [AudioPiTx](https://github.com/AlexandreLuce/AudioPiTx) (ADTX) et
[AudioPiRx](https://github.com/AlexandreLuce/AudioPiRx) (ADRX), leur SDK, et le cœur qui garantit qu'ils tiennent dans les deux. Le
moteur audio, la page web et l'installation se développent dans chaque projet. Une case est cochée quand le chantier est dans `main`
et ses contrôles réussis.

L'état de chaque plugin (ici, publié, dans chaque projet) ne se note pas ici : `python tools/apx.py versions` le lit.

## Reprise (note du 2027-01-01)

Publiés ce jour : AudioPiTx 0.9.7 et AudioPiRx 0.4.3 (sampler, Bass33, Beat88, contrôleur MIDI à distance). Dans les trois `main` mais pas
encore dans une version : `midi` 2.12.0 (Firefox). Aucun travail en cours. Commencer par `python tools/apx.py suite`.

À faire, dans l'ordre conseillé :

1. Essai d'AudioPiTx 0.9.7 par l'utilisateur, après la mise à jour de son Pi depuis la page (Système).
2. Pi d'AudioPiTx, pendant qu'on joue du sampler : charge, coupures, pire période (point 33). Quand l'utilisateur le dira.
3. Pi d'AudioPiRx : deux coupures en trois heures, avec trois flux mélangés et des effets ; cause inconnue. Noter le moment s'il y en a d'autres.
4. `midi` : modèle du MPK mini pas reconnu à la première connexion depuis Firefox (point 37).
5. Plugin `discord` d'AudioPiTx : alerte de sécurité moyenne sur PyNaCl, corrigée en 1.6.2.
6. Avec l'accord de l'utilisateur : `midi` 2.12.0 sur le Pi d'AudioPiRx ; sauvegardes des essais à retirer des deux Pi ; branches et dossiers
   déjà fusionnés à fermer (`midi`, `mixer`, `sampler`, `bass33`, `beat88`).
7. Pi d'AudioPiTx : son alimentation a été trop faible au moins une fois ; réglage de l'horloge de la carte ADC à remettre sur auto (redémarre le moteur).
8. Plus tard : enregistrement avancé (point 34), écoute à faible retard (point 35).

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

- [ ] **15. Bass33, ligne de basse** (`bass33` 1.0.0) et **16. Beat88, boîte à rythmes** (`beat88` 1.0.0), avec `midi` 2.9.0 et `synth` 1.0.1 :
  écrites, relues, essayées sur un Pi de chaque projet et approuvées le 2026-12-31
  - [x] fusion dans les projets, puis ici ; les deux Pi mis à jour (2026-12-31), avec le Mixage 1.0.1 (voie « Sirène » renommée
    « Instruments ») et `midi` 2.9.1
  - [ ] versions des projets, avec l'accord de l'utilisateur
  - [ ] écoute par l'utilisateur, clavier et pads du MPK mini joués à la main
  - [ ] au prochain changement de `bass33` : les commentaires en tête de `bass33.h` et de `main.py` laissent croire que le départ calé avec la
    Beat88 existe déjà (point 26)
- [x] **17. Les instruments ensemble** (2026-12-31, deux Pi 3 B à 96 kHz, tempo le plus rapide, réglages rétablis ensuite) : `synth`,
  `bass33` et `beat88` jouent sans coupure du son. Moteur : 30 % d'un cœur sur AudioPiRx, période la plus chargée à 77 % ; 40 % sur
  AudioPiTx.
  - [x] Avec le limiteur à crêtes vraies et le son poussé à fond (2026-12-31) : 40 % d'un cœur sur AudioPiTx ; sur AudioPiRx, une zone,
    pas de coupure mais une période la plus chargée à 92 %
  - [ ] Quatre zones sur un Pi 3 à 96 kHz avec les trois instruments : trop, avec l'ancien limiteur comme avec le nouveau (3 coupures en
    3 minutes) ; à alléger dans le moteur d'AudioPiRx
  - [ ] Sur un Pi 2 : pas mesuré

### À décider

- [ ] **26. Synchro des instruments** (demandée par l'utilisateur le 2027-01-01) : bouton « Synchro » de la basse, de la boîte à rythmes et
  du sampler, même tempo et même mesure (`ap.Tempo`, kit 1.8.0, aucun moteur changé). Écrite et essayée sans Pi
  (`tests/test_synchro.py`) ; restent l'essai sur un Pi et l'approbation
- [ ] **Boîte à rythmes et basse renommées Beat88 et Bass33** (demandé par l'utilisateur le 2027-01-01) : identifiants `beat88` et `bass33`, surface
  MIDI 2.13.0, même branche `plugin/synchro` dans les trois dépôts. La page web remplace les anciens au démarrage, réglages et motifs gardés.
  À installer ensemble : moteur, page, midi, sampler et les deux instruments ; restent l'essai de ce passage sur un Pi et l'approbation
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
- [ ] **33. Sampler type MPC1000** : 1.0.0 approuvé le 2027-01-01, livré dans AudioPiTx 0.9.7 et AudioPiRx 0.4.3
  - [x] moteur entier mesuré sur le Pi 3 d'AudioPiRx (2026-12-31, 64 bits, 96 kHz, une zone, limiteur poussé, les trois instruments et seize voix) :
    25 minutes, 0 coupure ; seize voix ajoutent environ 5 points de charge. Des périodes dépassent 100 % un court instant, avec ou sans le sampler
  - [x] programme Sampler du MPK mini (`midi` 2.11.0) écrit : sa carte le joue par « Jouer avec », sans rien écrire dans le MPK ; essayé avec un
    MPK simulé, pas encore avec le vrai
  - [x] posé à l'essai sur les deux Pi, joué par l'utilisateur sur celui d'AudioPiRx (2027-01-01) : trois heures, avec trois flux mélangés et des
    effets, deux coupures de cause inconnue
  - [ ] charge, coupures et pire période du Pi d'AudioPiTx pendant qu'on joue (remis à plus tard par l'utilisateur) ; programme Sampler avec le vrai MPK
  - pas mesuré : 32 bits en moteur entier, plusieurs zones, Pi 2
  - noté avant de commencer :
    - charge : à mesurer tôt sur un Pi. Sur le Pi 3 d'AudioPiRx à 96 kHz, avec une zone, `synth`, `bass33`, `beat88` et le nouveau limiteur
      ensemble, le moteur atteint déjà 92 % du temps d'une période dans les pires moments
    - stockage des sons : AudioPiRx ne donne pas encore la clé USB aux plugins (point 21)
    - moteurs d'AudioPiTx et d'AudioPiRx à changer aussi : chantier dans les trois dépôts, le cœur prévenu avant ; ports 8944 à 8946 déjà pris
- [ ] **34. Enregistrement avancé** (demandé par l'utilisateur le 2026-12-31) : numériser un CD ou un vinyle et obtenir des morceaux
  séparés, nommés et étiquetés. Base : le plugin `recorder`
  - décidé par l'utilisateur (2026-12-31) : un nouveau plugin, parti du code de `recorder` ; `recorder` reste intact, il est pratique pour
    les longues sessions d'enregistrement
  - [ ] photo de la pochette dans l'appli compagnon (AudioPiTx-AndroidCompanion), pour un CD ou un vinyle : le texte est lu sur la photo
    (OCR) et proposé comme étiquettes (artiste, album, année, titres)
  - [ ] découpage automatique de l'enregistrement en morceaux
  - [ ] étiquettes remplies automatiquement dans chaque fichier
  - à prévoir avant de commencer :
    - les deux plugins installés ensemble : chacun son port, son dossier et sa place maximale, sans effacer les fichiers de l'autre
    - vérifier et corriger avant d'écrire : un texte lu sur une photo contient des erreurs, et des morceaux enchaînés ou un passage calme
      trompent un découpage par les silences ; garder l'enregistrement d'origine jusqu'à la validation
    - aujourd'hui, `recorder` n'écrit que la date et son nom dans ses fichiers FLAC, et sa page ne sait pas recevoir d'étiquettes ni de photo ;
      l'appli n'utilise pas encore l'appareil photo
    - quatre dépôts possibles : ici, AudioPiTx, l'appli, et AudioPiRx seulement après le point 21
- [ ] **35. Écoute à faible retard dans la page web d'AudioPiTx** (pour plus tard, décidé par l'utilisateur le 2026-12-31) : il sent un retard
  quand il joue du clavier et écoute par la page. À faire dans AudioPiTx, au choix de l'auditeur, le mode actuel restant celui d'origine
  - cause probable, lue dans `web/page/ecoute.js` et pas mesurée : la réserve de son de l'écoute ; la mesurer d'abord
  - risque : de petites coupures si le Wi-Fi est mauvais

- [ ] **37. Surface MIDI dans Firefox** (2027-01-01 ; `midi` 2.12.0, fusionné, sera dans les prochaines versions) : le contrôleur branché sur un PC se joue aussi depuis Firefox. Firefox
  refuse le MIDI à une page ouverte par une adresse IP : la page s'ouvre par le nom du Pi, s'il existe, et dit quoi accepter. Essayé dans
  Firefox 162 sur ce PC, ports MIDI simulés ; Chrome et Edge inchangés
  - [x] essayé par l'utilisateur sur le Pi d'AudioPiTx avec le vrai MPK (2027-01-01), 0 coupure ; approuvé
  - [ ] à la première connexion, le modèle du MPK n'a pas été reconnu (il l'a été après rechargement de la page) : reposer la question une fois
  - à décider : un nom donne d'abord une adresse IPv6, où ni les plugins ni les pages des projets n'écoutent ; Firefox échoue alors
    parfois (1 fois sur 12 en simulation), et réussit en réessayant

### Fait

- [x] **36. Clavier MIDI branché sur un PC ou une tablette** (2026-12-31 ; `midi` 2.10.0) : page du plugin en HTTPS, « Jouer avec », dessin du
  MPK mini. Essayé sur le Pi d'AudioPiTx, joué par l'utilisateur avec son clavier : 0 coupure. Fusionné et installé sur les deux Pi (celui d'AudioPiRx : pas encore joué). Éteint
  d'origine. Pas essayé : Chrome, Android, un MPK mini mk2
- [x] **5. Synthé analogique** (2026-12-31 ; `synth` 1.0.0, avec `midi` 2.7.0 et ses programmes Synthé et Sirène pour le premier MPK mini, 2010) :
  approuvé, installé, mesuré et écouté sur un Pi de chaque projet ; publié dans AudioPiTx 0.9.6 et AudioPiRx 0.4.1

## Cœur

- [ ] **8. Essai sur un Pi depuis le cœur** : installer un plugin en développement sur un Pi de test en une commande, réglages gardés, et
  revenir en arrière. Aujourd'hui fait à la main
- [ ] **9. Charge** : mesurer sur un Pi 2 ce que coûtent les plugins lancés ensemble ; le banc ne le dit pas
- [x] **24. `suite` montre tout** (2026-12-31) : les chantiers ouverts sans rien de validé, deux chantiers qui changent le même plugin, les
  versions en préparation des projets
- [x] **28. `plugin.json` lu par les règles de chaque projet** (2026-12-31) : une limite dépassée, comme le nombre de boutons, se voit ici
- [x] **29. Commandes mal faites et réglages abîmés dans `examiner`** (2026-12-31) : chaque plugin les reçoit avant d'être approuvé
- [x] **30. Dépôt d'essai d'un plugin encore « essai »** (2026-12-31) : `apx.py deposer --essai`, jamais vers un `main`
- [x] **31. Essais plus rapides** (2026-12-31) : `tests/tout.py` lance tous les essais par morceaux, en parallèle
- [x] **32. Télécommande infrarouge 1.1.4** (2026-12-31) : un `home-assistant.json` abîmé l'empêchait de démarrer ;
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
