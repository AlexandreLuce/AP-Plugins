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
| `wled` [WLED Audio Sync](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-WLED-Audio-Sync) | ✓ | ✓ | texts |
| `bluetooth` [Bluetooth transmitter](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Bluetooth-transmitter) | ✓ | | |
| `discord` [Discord](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Discord) | ✓ | | to be tried on the receiver |
| `recorder` [Recorder](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-Recorder) | ✓ | | needs the plugins' USB drive support, which the receiver does not have |
| `zerotier` [ZeroTier remote access](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Plugin-ZeroTier-remote-access) | ✓ | | needs the ZeroTier package source managed by the web page |

To open a plugin to the other project, remove its name from `EXCLUS` in [`tools/apx.py`](tools/apx.py), then run the cross test.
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

## Everyday use

```sh
python tools/apx.py controler                             # check the source: markers, manifests, names
python tests/test_apx.py                                  # test the tool itself
python tests/test_synth.py                                # test the synth and its link with the MIDI control surface
python tests/test_mpk.py                                  # test the Synth and Siren programs of the MPK mini mk2 (simulated)
python tests/essai_croise.py ../AudioPiTx ../AudioPiRx    # cross test: the plugins in a copy of both projects, with their checks
python tools/apx.py etat ../AudioPiTx                     # show what differs in a project
python tools/apx.py deposer ../AudioPiTx                  # write the plugins into it
```

`deposer` records the fingerprint of each file in `plugins/ap-plugins.json` and **refuses to overwrite a plugin changed in the
project** since the last delivery: bring that change here first. Then, in the project:
`python3 web/audiopitx_update.py --manifest . release.json` (or `audiopirx_update.py`), its checks, and commit.

`deposer` takes the files as they are in the folder, unfinished work included: commit or set aside your current changes before
running it.

On Windows, set `PYTHONUTF8=1`. The cross test needs numpy, node and a browser (Chromium, Chrome or Edge); whatever is missing is
reported as "SAUTÉ" (skipped).

## Contributing

Fixes and new plugins are welcome, in English or French; the code and its comments are in French. Open a *pull request* here, one
topic at a time, with a new version number and a word on which Pi you tried it. To learn how a plugin is built, see
[Writing a plugin](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Writing-a-plugin).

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
