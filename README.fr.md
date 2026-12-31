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

## Au quotidien

```sh
python tools/apx.py controler                             # la source : repères, manifestes, noms
python tests/test_apx.py                                  # l'outil lui-même
python tests/test_synth.py                                # le synthé et sa liaison avec la surface MIDI
python tests/test_mpk.py                                  # programmes Synthé et Sirène du MPK mini mk2 (simulé)
python tests/essai_croise.py ../AudioPiTx ../AudioPiRx    # les plugins dans une copie des deux projets, avec leurs contrôles
python tools/apx.py etat ../AudioPiTx                     # ce qui diffère dans un projet
python tools/apx.py deposer ../AudioPiTx                  # y écrire les plugins
```

`deposer` note l'empreinte de chaque fichier dans `plugins/ap-plugins.json` et **refuse d'écraser un plugin modifié dans
le projet** depuis le dernier dépôt : reporter d'abord ce changement ici. Ensuite, dans le projet :
`python3 web/audiopitx_update.py --manifest . release.json` (ou `audiopirx_update.py`), ses contrôles, puis valider.

`deposer` prend les fichiers tels qu'ils sont dans le dossier, chantiers compris : valider ou mettre de côté les
changements en cours avant de le lancer.

Sous Windows, définir `PYTHONUTF8=1`. L'essai croisé demande numpy, node et un navigateur (Chromium, Chrome ou Edge) ; ce
qui manque est signalé « SAUTÉ ».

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
| `wled` WLED Audio Sync | ✓ | ✓ | textes |
| `bluetooth` Émetteur Bluetooth | ✓ | | |
| `discord` Discord | ✓ | | à essayer sur le récepteur |
| `recorder` Enregistreur | ✓ | | demande la clé USB des plugins, absente du récepteur |
| `zerotier` Accès à distance ZeroTier | ✓ | | demande le dépôt ZeroTier géré par la page |

Ouvrir un plugin à l'autre projet : retirer son nom d'`EXCLUS` dans [`tools/apx.py`](tools/apx.py), puis lancer l'essai croisé.
Les traductions (`lang/`) ne sont livrées qu'à AudioPiTx, la page d'AudioPiRx étant en français seulement.

## Participer

Corrections et nouveaux plugins sont les bienvenus, en français ou en anglais : une *pull request* ici, un sujet à la fois, avec un
nouveau numéro de version et le Pi sur lequel c'est essayé. Pour savoir comment un plugin est fait :
[Écrire un plugin](https://github.com/AlexandreLuce/AudioPiTx/wiki/Écrire-un-plugin).

Un plugin personnel peut aussi rester dans votre propre dépôt : il s'installe en collant son adresse dans l'onglet **Plugins**.

## Licence

[MIT](LICENSE)
