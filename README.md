<p align="center"><b>English</b> · <a href="README.fr.md">Français</a></p>

# AP-Plugins: shared plugins for AudioPiTx and AudioPiRx

Audio plugins for two Raspberry Pi projects: [AudioPiTx](https://github.com/AlexandreLuce/AudioPiTx), a hi-res network line input
(transmitter), and [AudioPiRx](https://github.com/AlexandreLuce/AudioPiRx), a network audio receiver. Equalizers, filter, delay,
echo and reverb, dub siren, mixer, MIDI control, infrared remote, audio analysis and more: **one source, and the version for each
project is generated from it**. A fix made here reaches both.

<p align="center">
  <img src="https://raw.githubusercontent.com/AlexandreLuce/AudioPiTx/main/docs/img/en/interface-plugins.png" width="760" alt="Plugins tab of the AudioPiTx web page: illustrated plugins sorted by category, echo and reverb card unfolded">
</p>

> **Just want to use the plugins?** Nothing to download here: they come with AudioPiTx and AudioPiRx, and are installed from the
> **Plugins** tab of the web page. This repository is for developing them.

## Plugins

| Plugin | AudioPiTx | AudioPiRx | Differences between the two |
|---|:-:|:-:|---|
| `analyzer` [Audio analysis](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Audio-analysis) | ✓ | ✓ | texts |
| `autoeq` [Automatic equalizer](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Automatic-equalizer) | ✓ | ✓ | zone 1 and sources A, B, C on the receiver |
| `delay` [Analog delay](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Analog-delay) | ✓ | ✓ | none |
| `echo` [Echo and reverb](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Echo-and-reverb) | ✓ | ✓ | none |
| `eq10` [10-band equalizer](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-10-band-equalizer) | ✓ | ✓ | texts |
| `filter` [Resonant filter](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Resonant-filter) | ✓ | ✓ | none |
| `ir` [Infrared remote](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Infrared-remote) | ✓ | ✓ | texts |
| `midi` [MIDI control surface](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-MIDI-control-surface) | ✓ | ✓ | recorder and input gain on one side, zones on the other |
| `mixer` [Mixer](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Mixer) | ✓ | ✓ | two channels on one side, four on the other |
| `peq` [Parametric equalizer](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Parametric-equalizer) | ✓ | ✓ | the output gain is part of the equalizer on the receiver |
| `signal-webhook` [Signal alert](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Signal-alert) | ✓ | ✓ | texts |
| `siren` [Dub siren](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Dub-siren) | ✓ | ✓ | none |
| `synth` Analogue synth | ✓ | ✓ | texts; the sound is made by the audio engine of each project, with `synth.h` |
| `tb303` Acid bass (TB-303 style) | trial | trial | texts; the sound and the sequencer are computed by the audio engine of each project, with `tb303.h` |
| `tr808` 808 drum machine | trial | trial | texts; the sound is made by the audio engine of each project, with `tr808.h` |
| `sampler` Sampler (MPC1000 style) | trial | trial | texts; the sound and the sequencer are computed by the audio engine of each project, with `sampler.h` |
| `wled` [WLED Audio Sync](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-WLED-Audio-Sync) | ✓ | ✓ | texts |
| `bluetooth` [Bluetooth transmitter](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Bluetooth-transmitter) | ✓ | | |
| `discord` [Discord](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Discord) | ✓ | | to be tried on the receiver |
| `recorder` [Recorder](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Recorder) | ✓ | | needs the plugins' USB drive support, which the receiver does not have |
| `zerotier` [ZeroTier remote access](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-ZeroTier-remote-access) | ✓ | | needs the ZeroTier package source managed by the web page |

Each plugin states where it is delivered in its `ap.json`: `{"tx": "livre", "rx": "essai"}` (`livre`: delivered; `essai`: on trial,
never delivered; `absent`: not for this project). A plugin without this file is on trial in both.
Translations (`lang/`) are only delivered to AudioPiTx, since the AudioPiRx page is in French only.

## How it works

- [`plugins/`](plugins) and [`sdk/`](sdk) are written for a project with a neutral name: `AudioPiXx`, `audiopixx`, `AUDIOPIXX`. The
  tool replaces it with the real name, in the files and in their names.
- What really differs between the two devices goes in a block, with markers alone on their line, as comments (`#`, `//` or
  `<!-- -->`, in `plugin.json` too):

  ```python
  # [tx]
  CHANNELS = ("in", "sir")
  # [rx]
  CHANNELS = ("a", "b", "c", "sir")
  # [/]
  ```

- Each project keeps its plugins in its own `plugins/` folder: installer, web page and updates work as before, and a Pi does not
  need this repository.
- A plugin has **a single version number**, the same in both projects. Raise it at every change, even one that affects only one
  side: it is what makes the Pi offer the update.

## The core

[`coeur/`](coeur) guarantees that each plugin fits both projects, and lets several be developed at the same time. Everything runs
from [`tools/apx.py`](tools/apx.py), with Python alone.

- **Contracts**: what each project really offers to plugins (rights, sound settings and their limits, processing, hardware), extracted
  from its code into [`coeur/contrats/`](coeur/contrats).
- **Checks**: each plugin against both contracts. Call without the right declared, unknown setting, function missing from the SDK, two
  plugins on the same port, change without a new version number.
- **Approval**: no plugin enters AudioPiTx or AudioPiRx without it. A plugin is examined (code, contract, measurements while all the
  others are running) to make sure it cannot disturb the audio engine, the web page, the settings or the other plugins. The approval
  is tied to the exact content: change one byte, and it is void.
- **Worksites** (`chantier`): a folder and a branch for each plugin in progress, so that nobody works in the same folder.
- **Bench** (`banc`): all the plugins running together without a Pi, on a fake AudioPiTx and a fake AudioPiRx which play a sound and
  refuse what the real ones would refuse. It does not replace a trial on a Pi: no hardware, no sandbox, no load measurement.

### Developing

```sh
python tools/apx.py chantier my-plugin        # folder ../AP-Plugins-chantiers/my-plugin, branch plugin/my-plugin (template if new)
python tools/apx.py banc my-plugin midi       # these plugins, on both sides: http://127.0.0.1:8800/ and :8801/, restarted at each change
python tools/apx.py banc --chantiers          # all the plugins, with the ones in progress in every worksite
python tools/apx.py chantiers                 # work in progress, files touched by several, conflicts to come
python tools/apx.py chantier my-plugin --fermer   # once published: removes the folder and the branch
```

The bench cuts the plugins off from the network, so that no LED or device reacts; `--reseau` lets them through.

### Checking

```sh
python tools/apx.py controler --depuis origin/main        # all the plugins against both contracts
python tools/apx.py controler --chantiers                 # the same, with every worksite
python tools/apx.py banc --essai                          # each plugin runs, serves its page, accepts its actions
python tests/tout.py                                      # every test below but the last, several at a time
python tests/test_apx.py && python tests/test_coeur.py    # tests of the tool itself
python tests/test_synth.py && python tests/test_mpk.py    # the synth and its link with the MIDI control surface; the original MPK mini (2010) programs (simulated)
python tests/test_tb303.py                                # the acid bass: patterns, clock, keyboard, link with the MIDI control surface
python tests/test_tr808.py                                # the 808 drum machine: programs, patterns, sequencer, MIDI, page
python tests/test_sampler.py                              # the sampler: factory kit, pads, recording, slicing, MIDI, page
python tests/essai_croise.py ../AudioPiTx ../AudioPiRx    # the plugins in a copy of both projects, with their own checks
python tools/apx.py contrat ../AudioPiTx                  # update a contract, when the project changes what it offers
```

### Approving

```sh
python tools/apx.py examiner midi                         # can it disturb either project? code, contract, measurements, malformed commands, damaged settings
python tools/apx.py approuver midi --motif "…"            # the same, then records the approval (by someone else than its author)
python tools/apx.py approbations                          # what is delivered but not approved as it stands
```

### Delivering

```sh
python tools/apx.py suite                     # work in progress in the three repositories, and what to do next, in order
python tools/apx.py pi 192.168.1.20            # what is installed on a Pi, against the published versions (read only)
python tools/apx.py livrer                    # prepares the update of each project in a separate folder (--pousser: pushes it, opens the request)
python tools/apx.py versions                  # each plugin: here, published, in each project
python tools/apx.py etat ../AudioPiTx         # what differs in a project
python tools/apx.py deposer ../AudioPiTx      # write the plugins into it
```

`deposer` delivers **what is published** (`origin/main`), never work in progress; `--dossier` takes the folder as it is. It records the
fingerprint of each file in `plugins/ap-plugins.json` and **refuses to overwrite a plugin changed in the project** since the last
delivery: bring that change here first. It also refuses, even with `--force`, to remove a file that the audio engine of the project
includes. On a trial branch, `--essai [ID…]` also delivers plugins that are not approved, and those still marked `essai` that the engine
includes or that you name; they are recorded as not approved, so the checks of the project refuse them. Then, in the project: `python3 web/audiopitx_update.py --manifest . release.json` (or
`audiopirx_update.py`), its checks, and commit.

On Windows, set `PYTHONUTF8=1`. The cross test needs numpy, node and a browser (Chromium, Chrome or Edge); whatever is missing is
reported as "SAUTÉ" (skipped), on the bench too.

## Contributing

Fixes and new plugins are welcome, in English or French: see [CONTRIBUTING.md](CONTRIBUTING.md), the [roadmap](TODO.md) (in French)
and, to learn how a plugin is built, [Writing a plugin](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Writing-a-plugin). For a
security flaw, use the private form: [SECURITY.md](SECURITY.md).

A plugin of your own can also stay in your own repository: it is installed by pasting its address in the **Plugins** tab.

## Connecting a project (once)

**Done on 2026-12-31 in both projects**, kept for reference. For each project, [`integration/`](integration) holds a patch (a check
that reports a plugin changed in place, a note in its documentation) and the state of its plugins at import time.

```sh
python tools/apx.py etat ../AudioPiTx            # no "(modifié là-bas)" (changed there) expected
python tools/apx.py deposer ../AudioPiTx
cd ../AudioPiTx
git apply ../AP-Plugins/integration/AudioPiTx.patch
python3 web/audiopitx_update.py --manifest . release.json
```

Same for AudioPiRx, with `AudioPiRx.patch` and `web/audiopirx_update.py`.

## License

[MIT](LICENSE)
