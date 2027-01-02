#!/usr/bin/env python3
"""Choix de la zone Discord et compatibilité du flux unique AudioPiTx."""
import importlib.util, os, sys, threading, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, "plugins", "discord", "main.py")
fails = 0


def check(ok, what):
    global fails
    print(("ok    " if ok else "ÉCHEC ") + what, flush=True)
    fails += not ok


class Audio:
    def __init__(self, timeout=1.0, bits=24, block_ms=10, prefill=0.0, zone=1):
        pass


ap = types.ModuleType("audiopixx_plugin")
ap.setting = lambda key, default=None, cast=str: default
ap.Audio = Audio
ap.stopping = threading.Event()
discord = types.ModuleType("discord")
discord.AudioSource = type("AudioSource", (), {})
discord.Client = type("Client", (), {})

prior = {name: sys.modules.get(name) for name in ("audiopixx_plugin", "discord")}
sys.modules["audiopixx_plugin"], sys.modules["discord"] = ap, discord
spec = importlib.util.spec_from_file_location("discord_plugin_test", PLUGIN)
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

try:
    level = {"zones": [{"zone": 1, "on": 1}, {"zone": 2, "on": 0}, {"zone": 3, "on": 1}]}
    check(plugin.zone_choices(level) == [["1", "Zone 1"], ["3", "Zone 3"]],
          "réglage : seules les zones actives du relevé AudioPiRx sont proposées")
    check(plugin.zone_choices(None) == [["1", "Zone 1"]],
          "réglage : AudioPiTx et moteur arrêté gardent le flux unique")
    level["stall"] = 1  # la zone 1 est silencieuse, mais la zone 3 joue
    level["zones"][2]["peak_out"] = -18.0
    check(plugin.signal_peak(level, 3) == -18.0 and plugin.signal_peak(level, 2) == -120.0,
          "détection du son et des silences : seule la zone diffusée compte")
    ap.peak_db = lambda level: -30.0
    plugin.ZONE_API = False
    check(plugin.signal_peak(level, 1) == -30.0, "AudioPiTx garde sa mesure du flux unique")
    plugin.ZONE_API = True
    plugin.ZONE_SETTING = "3"
    check(plugin.selected_zone() == 3 and plugin.audio_options(3)["zone"] == 3,
          "réglage choisi : le flux AudioPiRx reçoit la zone correspondante")
    plugin.ZONE_SETTING = "5"
    check(plugin.selected_zone() is None, "réglage : une zone hors limites est refusée")
    plugin.ZONE_API = False
    check("zone" not in plugin.audio_options(1),
          "compatibilité : AudioPiTx conserve son flux sans argument de zone")
finally:
    for name, module in prior.items():
        if module is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = module

print(f"\n{'ÉCHEC' if fails else 'Tout est bon'} : {fails} échec(s)")
sys.exit(bool(fails))
