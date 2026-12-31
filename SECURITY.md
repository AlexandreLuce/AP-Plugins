# Security policy

*[En français](#sécurité)*

**Supported versions**: only the plugins of the `main` branch receive security fixes. They reach a Pi through the
[AudioPiTx](https://github.com/AlexandreLuce/AudioPiTx/releases/latest) and [AudioPiRx](https://github.com/AlexandreLuce/AudioPiRx)
updates. Please update first and check that the problem is still there.

**Reporting a vulnerability**: please use the
[private reporting form](https://github.com/AlexandreLuce/AP-Plugins/security/advisories/new) (*Security* tab, *Report a
vulnerability*; a GitHub account is required). Only you and the maintainer can see the report and the discussion. Do not open a
public issue for a vulnerability. Include the plugin and its version, the project (AudioPiTx, AudioPiRx or both), the steps to
reproduce, what the vulnerability allows, and where it can be exploited from (local network, another plugin, a file, a MIDI or
infrared device…). English is fine.

This is a personal project with no guaranteed response time. A confirmed vulnerability is fixed in both projects at once, in a new
version of the plugin; tell us if you want to be credited.

**Scope**: the plugins, their SDK and the tools of this repository. The plugin sandbox, the rights given to a plugin, the web page
and the updates belong to each project: report those to [AudioPiTx](https://github.com/AlexandreLuce/AudioPiTx/security/advisories/new)
or [AudioPiRx](https://github.com/AlexandreLuce/AudioPiRx/security/advisories/new). Vulnerabilities in third-party software (FFmpeg, ZeroTier, BlueZ…)
should be reported to their authors.

**Known limits, not vulnerabilities**: the devices are meant for a **local network**; plugin pages use plain HTTP and follow the
password of the main page (no password there, none here); a plugin can use the network and read the audio, so only install plugins
you trust. The test bench runs the plugins **as you, without a sandbox**: do not run it on a plugin whose code you have not read.

**Protections in place**: a plugin only gets the rights it declares in `plugin.json`, and `apx.py controler` refuses a call it has
not declared. Only published plugins (`origin/main`) marked `livre` are written into a project, with the fingerprint of each file.
The bench only listens on this computer and cuts the plugins off from the network, unless `--reseau` is given; this prevents
accidents, it does not contain a hostile plugin.

---

# Sécurité

*[In English](#security-policy)*

## Versions corrigées

Seuls les plugins de la branche `main` reçoivent les corrections de sécurité. Ils arrivent sur un Pi par les mises à jour
d'[AudioPiTx](https://github.com/AlexandreLuce/AudioPiTx/releases/latest) et d'[AudioPiRx](https://github.com/AlexandreLuce/AudioPiRx).
Avant de signaler une faille, mettez le Pi à jour et vérifiez qu'elle est toujours là.

## Signaler une faille

**Utilisez le [formulaire de signalement privé](https://github.com/AlexandreLuce/AP-Plugins/security/advisories/new)** (onglet
*Security* du dépôt, *Report a vulnerability* ; il faut un compte GitHub). Vous et le mainteneur êtes seuls à voir le signalement et
la discussion. N'ouvrez pas d'issue publique pour une faille.

Indiquez :
- le plugin et sa version, et le projet : AudioPiTx, AudioPiRx ou les deux ;
- les étapes pour reproduire, et ce que la faille permet ;
- d'où elle s'exploite : réseau local, autre plugin, fichier, appareil MIDI ou infrarouge…

C'est un projet personnel, sans délai de réponse garanti. Une faille confirmée est corrigée dans les deux projets à la fois, par une
nouvelle version du plugin ; dites si vous voulez être cité.

## Ce qui est concerné

Les plugins, leur SDK et les outils de ce dépôt. Le bac à sable, les droits donnés à un plugin, la page web et les mises à jour
appartiennent à chaque projet : les signaler à [AudioPiTx](https://github.com/AlexandreLuce/AudioPiTx/security/advisories/new) ou à
[AudioPiRx](https://github.com/AlexandreLuce/AudioPiRx/security/advisories/new). Les failles des logiciels tiers (FFmpeg, ZeroTier, BlueZ…) se
signalent à leurs auteurs.

**Limites connues**, qui ne sont pas des failles :
- les appareils sont prévus pour un **réseau local** ; les pages des plugins sont en HTTP et suivent le mot de passe de la page
  principale (pas de mot de passe là-bas, pas de mot de passe ici) ;
- un plugin peut utiliser le réseau et lire le son : n'installez que des plugins de confiance ;
- le banc lance les plugins **sous votre compte, sans bac à sable** : ne l'utilisez pas sur un plugin dont vous n'avez pas lu le code.

## Protections en place

- Un plugin n'a que les droits déclarés dans `plugin.json` ; `apx.py controler` refuse un appel qu'il n'a pas déclaré.
- Seuls les plugins publiés (`origin/main`) et marqués `livre` sont écrits dans un projet, avec l'empreinte de chaque fichier.
- Le banc n'écoute que sur ce PC et coupe le réseau aux plugins, sauf avec `--reseau` : cela évite les accidents, pas un plugin
  malveillant.
