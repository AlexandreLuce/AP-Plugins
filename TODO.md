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

## Plugins

- [ ] **5. Synthé analogique** (`synth` 1.0.0, avec `midi` 2.7.0 et ses programmes Synthé et Sirène pour le MPK mini ; écrit, sur la
  branche `synth` des trois dépôts, installé sur un Pi ADRX). Pour chaque projet, dans l'ordre : essai et écoute sur un vrai Pi, fiche
  `ap.json` passée à `livre`, fusion de sa branche `synth`. Ensuite : relever les contrats, fusionner ici. D'ici là, pas de `deposer` sur
  ces branches : il retirerait `synth.h`, que les moteurs incluent
- [ ] **6. Discord sur le récepteur** : en essai (`"rx": "essai"`), à essayer sur un Pi avant de le livrer
- [ ] **7. Fin des essais sur les Pi** : plugins mis à jour sur les deux le 2026-12-31, réglages gardés. Reste, avec du son en lecture :
  l'écoute, la surface MIDI jouée à la main, une vraie LED infrarouge

## Cœur

- [ ] **8. Essai sur un Pi depuis le cœur** : installer un plugin en développement sur un Pi de test en une commande, réglages gardés, et
  revenir en arrière. Aujourd'hui fait à la main
- [ ] **9. Charge** : mesurer sur un Pi 2 ce que coûtent les plugins lancés ensemble ; le banc ne le dit pas

## Sécurité

- [ ] **10. Relecture des plugins qui écoutent le réseau** (`analyzer`, `midi`, `recorder`, `ir`) : pages, mot de passe, requêtes venues
  d'un autre site. AudioPiTx a fait la sienne le 2026-12-25 ; à refaire ici à chaque nouvelle page
- [ ] **11. Dépôt signé** : aujourd'hui, `ap-plugins.json` dit d'où viennent les plugins, et chaque projet signe ses mises à jour
  (AudioPiTx) ; vérifier qu'un dépôt vient bien d'un commit publié pendant les contrôles de chaque projet

## Règles

- Un plugin se modifie ici, jamais dans `plugins/` d'un projet.
- Une nouvelle version à chaque changement, la même pour les deux projets.
- `livre` dans `ap.json` seulement après un essai sur un vrai Pi de ce projet.
- Quand un projet change ce qu'il offre aux plugins (droit, réglage, traitement), relever son contrat : `apx.py contrat DEPOT`.
