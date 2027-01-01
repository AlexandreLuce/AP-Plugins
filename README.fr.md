<p align="center"><a href="README.md">English</a> · <b>Français</b></p>

# AP-Plugins

Plugins d'[AudioPiTx](https://github.com/AlexandreLuce/AudioPiTx) (émetteur) et
d'[AudioPiRx](https://github.com/AlexandreLuce/AudioPiRx) (récepteur) : **une seule source, la version de chaque projet
est générée**. Une correction faite ici arrive dans les deux.

> **Vous voulez seulement utiliser les plugins ?** Rien à télécharger ici : ils arrivent avec AudioPiTx et AudioPiRx et s'installent
> depuis l'onglet **Plugins** de la page web. Ce dépôt sert à les développer.

## Principe

- [`plugins/`](plugins) et [`sdk/`](sdk) sont écrits pour un projet au nom neutre : `AudioPiXx`, `audiopixx`,
  `AUDIOPIXX`. L'outil le remplace par le vrai nom, dans les fichiers et leurs noms.
- Ce qui diffère vraiment entre les deux appareils est dans un bloc, un repère seul sur sa ligne, en commentaire (`#`,
  `//` ou `<!-- -->`, aussi dans `plugin.json`) :

  ```python
  # [tx]
  CHANNELS = ("in", "sir")
  # [rx]
  CHANNELS = ("a", "b", "c", "sir")
  # [/]
  ```

- Les projets gardent leurs plugins dans leur dossier `plugins/` : installateur, page web et mises à jour ne changent
  pas, et un Pi n'a pas besoin de ce dépôt.
- Un plugin a **un seul numéro de version**, le même dans les deux projets. L'augmenter à chaque changement, même s'il ne
  touche qu'un côté : c'est lui qui propose la mise à jour sur le Pi.

## Le cœur

[`coeur/`](coeur) garantit que chaque plugin tient dans les deux projets, et permet d'en développer plusieurs à la fois. Tout se
lance par [`tools/apx.py`](tools/apx.py), avec Python seul.

- **Contrats** : ce que chaque projet offre vraiment aux plugins (droits, réglages du son et leurs bornes, traitements, matériel),
  extrait de son code dans [`coeur/contrats/`](coeur/contrats).
- **Contrôle** : chaque plugin face aux deux contrats. Appel sans le droit déclaré, réglage inconnu, fonction absente du SDK, deux
  plugins sur le même port, changement sans nouvelle version.
- **Approbation** : aucun plugin n'entre dans AudioPiTx ou AudioPiRx sans elle. Il est examiné (code, contrat, mesures pendant que
  tous les autres tournent) pour s'assurer qu'il ne perturbe ni le moteur audio, ni la page web, ni les réglages, ni les autres plugins.
  Elle est liée au contenu exact : un octet change, elle tombe.
- **Chantiers** : un dossier et une branche par plugin en cours, pour que personne ne travaille dans le même dossier.
- **Banc** : tous les plugins ensemble, sans Pi, sur un faux AudioPiTx et un faux AudioPiRx qui jouent un son et refusent ce que les
  vrais refuseraient. Il ne remplace pas un essai sur un Pi : ni matériel, ni bac à sable, ni mesure de charge.

### Développer

```sh
python tools/apx.py chantier mon-plugin       # dossier ../AP-Plugins-chantiers/mon-plugin, branche plugin/mon-plugin (modèle s'il est nouveau)
python tools/apx.py banc mon-plugin midi      # ces plugins, des deux côtés : http://127.0.0.1:8800/ et :8801/, relancés à chaque changement
python tools/apx.py banc --chantiers          # tous les plugins, avec ceux en cours dans chaque chantier
python tools/apx.py chantiers                 # travaux en cours, fichiers touchés par plusieurs, conflits à prévoir
python tools/apx.py chantier mon-plugin --fermer   # une fois publié : retire le dossier et la branche
```

Le banc coupe le réseau aux plugins, pour qu'aucune LED ni aucun appareil ne réagisse ; `--reseau` les laisse passer.

### Contrôler

```sh
python tools/apx.py controler --depuis origin/main        # tous les plugins face aux deux contrats
python tools/apx.py controler --chantiers                 # de même, avec tous les chantiers
python tools/apx.py banc --essai                          # chaque plugin tourne, sert sa page, accepte ses actions
python tests/tout.py                                      # tous les essais ci-dessous sauf le dernier, plusieurs à la fois
python tests/test_apx.py && python tests/test_coeur.py    # essais de l'outil lui-même
python tests/test_synth.py && python tests/test_mpk.py    # le synthé et sa liaison avec la surface MIDI ; programmes du premier MPK mini, 2010 (simulé)
python tests/test_bass33.py                                # la basse acid : motifs, horloge, clavier, liaison avec la surface MIDI
python tests/test_beat88.py                                # la boîte à rythmes Beat88 : programmes, motifs, séquenceur, MIDI, page
python tests/test_sampler.py                              # le sampler : kit d'usine, pads, enregistrement, découpe, MIDI, page
python tests/essai_croise.py ../AudioPiTx ../AudioPiRx    # les plugins dans une copie des deux projets, avec leurs contrôles
python tools/apx.py contrat ../AudioPiTx                  # relever un contrat, quand le projet change ce qu'il offre
```

### Approuver

```sh
python tools/apx.py examiner midi                         # peut-il perturber un des projets ? code, contrat, mesures, commandes mal faites, réglages abîmés
python tools/apx.py approuver midi --motif "…"            # de même, puis note l'approbation (par un autre que son auteur)
python tools/apx.py approbations                          # ce qui est livré sans être approuvé tel quel
```

### Livrer

```sh
python tools/apx.py suite                     # travaux en cours dans les trois dépôts, et quoi faire maintenant, dans l'ordre
python tools/apx.py pi 192.168.1.20            # ce qui est installé sur un Pi, face aux versions publiées (lecture seule)
python tools/apx.py livrer                    # prépare la mise à jour de chaque projet dans un dossier à part (--pousser : la pousse)
python tools/apx.py versions                  # chaque plugin : ici, publié, dans chaque projet
python tools/apx.py etat ../AudioPiTx         # ce qui diffère dans un projet
python tools/apx.py deposer ../AudioPiTx      # y écrire les plugins
```

`deposer` livre **ce qui est publié** (`origin/main`), jamais un travail en cours ; `--dossier` prend le dossier tel qu'il est. Il note
l'empreinte de chaque fichier dans `plugins/ap-plugins.json` et **refuse d'écraser un plugin modifié dans le projet** depuis le dernier
dépôt : reporter d'abord ce changement ici. Il refuse aussi, même avec `--force`, de retirer un fichier que le moteur audio du projet
inclut. Ensuite, dans le projet : `python3 web/audiopitx_update.py --manifest . release.json` (ou
`audiopirx_update.py`), ses contrôles, et valider.

Sous Windows, définir `PYTHONUTF8=1`. L'essai croisé demande numpy, node et un navigateur (Chromium, Chrome ou Edge) ; ce qui manque
est signalé « SAUTÉ », au banc aussi.

## Raccorder un projet (une fois)

**Fait le 2026-12-31 dans les deux projets**, gardé pour mémoire. [`integration/`](integration) contient pour chaque projet un correctif (contrôle qui signale un
plugin modifié sur place, note dans sa documentation) et l'état de ses plugins au moment de l'import.

```sh
python tools/apx.py etat ../AudioPiTx            # aucun « (modifié là-bas) » attendu
python tools/apx.py deposer ../AudioPiTx
cd ../AudioPiTx
git apply ../AP-Plugins/integration/AudioPiTx.patch
python3 web/audiopitx_update.py --manifest . release.json
```

De même pour AudioPiRx, avec `AudioPiRx.patch` et `web/audiopirx_update.py`.

## Plugins

| Plugin | AudioPiTx | AudioPiRx | Différences entre les deux |
|---|:-:|:-:|---|
| `analyzer` Analyse audio | ✓ | ✓ | textes |
| `autoeq` Égaliseur automatique | ✓ | ✓ | zone 1 et sources A, B, C du récepteur |
| `delay` Délai analogique | ✓ | ✓ | aucune |
| `echo` Écho et réverbération | ✓ | ✓ | aucune |
| `eq10` Égaliseur 10 bandes | ✓ | ✓ | textes |
| `filter` Filtre résonant | ✓ | ✓ | aucune |
| `ir` Télécommande infrarouge | ✓ | ✓ | textes |
| `midi` Surface de contrôle MIDI | ✓ | ✓ | enregistreur et gain d'entrée d'un côté, zones de l'autre |
| `mixer` Mixage | ✓ | ✓ | deux voies d'un côté, quatre de l'autre |
| `peq` Égaliseur paramétrique | ✓ | ✓ | le gain de sortie fait partie de l'égaliseur du récepteur |
| `signal-webhook` Alerte de signal | ✓ | ✓ | textes |
| `siren` Sirène dub | ✓ | ✓ | aucune |
| `synth` Synthé analogique | ✓ | ✓ | textes ; le son est fabriqué par le moteur du projet, avec `synth.h` |
| `bass33` Basse acid Bass33 | essai | essai | textes ; le son et le séquenceur sont calculés par le moteur du projet, avec `bass33.h` |
| `beat88` Boîte à rythmes Beat88 | essai | essai | textes ; le son est fabriqué par le moteur du projet, avec `beat88.h` |
| `sampler` Sampler (esprit MPC1000) | essai | essai | textes ; le son et le séquenceur sont calculés par le moteur du projet, avec `sampler.h` |
| `wled` WLED Audio Sync | ✓ | ✓ | textes |
| `bluetooth` Émetteur Bluetooth | ✓ | | |
| `discord` Discord | ✓ | | à essayer sur le récepteur |
| `recorder` Enregistreur | ✓ | | demande la clé USB des plugins, absente du récepteur |
| `zerotier` Accès à distance ZeroTier | ✓ | | demande le dépôt ZeroTier géré par la page |

Chaque plugin dit où il est livré dans son `ap.json` : `{"tx": "livre", "rx": "essai"}` (`essai` : généré pour les essais, jamais
déposé ; `absent` : pas pour ce projet). Sans ce fichier, il est en essai dans les deux.
Les traductions (`lang/`) ne sont livrées qu'à AudioPiTx, la page d'AudioPiRx étant en français seulement.

## Participer

Corrections et nouveaux plugins sont les bienvenus, en français ou en anglais : voir [CONTRIBUTING.md](CONTRIBUTING.md) (en anglais),
la [feuille de route](TODO.md) et, pour savoir comment un plugin est fait,
[Écrire un plugin](https://github.com/AlexandreLuce/AudioPiTx/wiki/Écrire-un-plugin). Pour une faille de sécurité, le formulaire privé :
[SECURITY.md](SECURITY.md#sécurité).

Un plugin personnel peut aussi rester dans votre propre dépôt : il s'installe en collant son adresse dans l'onglet **Plugins**.

## Licence

[MIT](LICENSE)
