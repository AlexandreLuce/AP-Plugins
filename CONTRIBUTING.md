# Contributing to AP-Plugins

Contributions are welcome in **English or French**. The code, its comments and the [roadmap](TODO.md) are in French; you do not need
to speak it to take part.

- **Report a problem with a plugin**: [open an issue](https://github.com/AlexandreLuce/AP-Plugins/issues/new/choose). For a security
  flaw, use the private form described in [SECURITY.md](SECURITY.md).
- **Fix or write a plugin**: `python tools/apx.py chantier ID` gives it its own folder and branch (a new plugin starts from a working
  template), `python tools/apx.py banc ID` runs it without a Pi. How a plugin is built:
  [Writing a plugin](https://github.com/AlexandreLuce/AudioPiTx/wiki/EN-Writing-a-plugin).
- **Change the core or the SDK**: open an issue first, since every plugin depends on them.

**The rule:** every plugin change, however small, is checked and approved by AP-Plugins for both AudioPiTx and AudioPiRx before it
enters either of them. The approval is recorded by the maintainer, never by the author of the change, and only holds for that exact
content. The check named "Approbation des plugins" therefore stays red on your pull request until the maintainer has reviewed it.

Before a *pull request*, one topic at a time:

1. raise the version number in `plugin.json`, the same for both projects;
2. set `ap.json`: `livre` (delivered) only for a project where the plugin was tried on a real Pi, `essai` (trial) otherwise;
3. run `python tools/apx.py controler --depuis origin/main` and `python tools/apx.py banc --essai`;
4. say which Pi you tried it on.

The automated checks also try your plugin in a copy of AudioPiTx and of AudioPiRx.
