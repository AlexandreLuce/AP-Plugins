#!/usr/bin/env python3
"""Essai des programmes Synthé et Sirène du MPK mini (plugin MIDI), sans Pi : un MPK mini simulé répond aux SysEx.
Écriture à la place d'un programme inutilisé, original gardé et remis, programme choisi et retour, commandes de chaque
programme, associations faites à la main intactes, clavier vers le synthé ou la sirène.

    python3 tests/test_mpk.py
"""
import json, os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = 0


def check(ok, what, detail=""):
    global FAILS
    print(("ok    " if ok else "ÉCHEC ") + what + (f"  ({detail})" if detail != "" and not ok else ""))
    FAILS += not ok


def child(tree, run):
    """Dans un programme à part : le plugin MIDI d'une version générée."""
    import importlib.util
    sys.path[:0] = [os.path.join(tree, "sdk"), os.path.join(tree, "midi")]
    s = importlib.util.spec_from_file_location("midi", os.path.join(tree, "midi", "main.py"))
    d = importlib.util.module_from_spec(s)
    s.loader.exec_module(d)
    head = d.MPK_HEAD

    # MPK simulé : 4 programmes différents, le 4 choisi ; écrire un programme le choisit, comme le vrai
    orig = {p: d.mpk_preset([p, 0, p - 1, 4] + [p] * (d.MPK_LEN - 4)) for p in range(1, 5)}
    dev = {"prog": {p: list(x) for p, x in orig.items()}, "on": 4, "dead": False, "sent": []}

    def send(data):
        data = list(data)
        dev["sent"].append(data)
        if dev["dead"] or data[1:4] != head:
            return
        cmd, body, r = data[4], data[7:-1], None
        if cmd == 0x61:
            dev["prog"][body[0]], dev["on"] = list(body), body[0]
        elif cmd == 0x62:
            dev["on"] = body[0]
        elif cmd == 0x63:
            r = [*head, 0x63, 0, d.MPK_LEN, *dev["prog"][body[0]]]
        elif cmd == 0x64:
            r = [*head, 0x64, 0, 1, dev["on"]]
        if r:
            d.MIDI.sysq.append(r)
            d.MIDI.sysev.set()
    d.MIDI.send = send
    syn, eq, gate, bas, bass = [], [], [], [], {"on": True}
    d.INSTR["synth"].on = lambda: True
    d.INSTR["synth"].send = lambda x: syn.append(bytes(x)) or True
    d.INSTR["bass33"].on = lambda: bass["on"]
    d.INSTR["bass33"].send = lambda x: bas.append(bytes(x)) or True
    drm, box = [], {"on": False}
    d.INSTR["beat88"].on = lambda: box["on"]
    d.INSTR["beat88"].send = lambda x: drm.append(bytes(x)) or box["on"]
    d.eq_read = lambda: {"gain": 0.0, "sir_wave": 0}
    d.ap.set_eq = lambda **k: eq.append(k)
    d.ap.api = lambda m, p, b=None, **k: gate.append(b) or {"gate": (b or {}).get("gate", 0)}

    def drain():                                         # ce que ferait siren_keeper, sans attendre
        while not d.SIREN_Q.empty():
            _, b = d.SIREN_Q.get()
            d.sir_pitch() if "pitch" in b else d.siren(b)
    d.load_map()
    mine = d.entry("mpk2")
    mine["mapping"] = [{"fn": "sir_play", "type": "note", "ch": 9, "num": 47}, {"fn": "sir_pitch", "type": "cc", "ch": -1, "num": 74, "mode": "abs"},
                       {"fn": "gain", "type": "cc", "ch": -1, "num": 70, "mode": "abs"}]
    d.rebuild()
    before = json.dumps(mine)
    known = [f for k in d.MPK_KINDS.values() for f in k["knobs"] + k["pads"] if f]
    check(all(f in d.FUNCS for f in known) and all(d.FUNCS[f]["kind"] == "knob" for k in d.MPK_KINDS.values() for f in k["knobs"])
          and all(d.FUNCS[f]["kind"] != "knob" for k in d.MPK_KINDS.values() for f in k["pads"] if f) and all(len(k["pads"]) == 16 and len(k["knobs"]) == 8 for k in d.MPK_KINDS.values()),
          "fonctions des programmes : toutes connues, 8 boutons et 16 pads")
    check(d.mpk_data() == {}, "sans MPK mini : rien pour la console")
    try:
        d.mpk_call("synth", True)
        ok = False
    except ValueError:
        ok = not dev["sent"]
    check(ok, "sans MPK mini : appel refusé, rien d'envoyé")

    d.S.update(model=d.MPK, device="MPK mini", active="mpk2")
    for p in range(1, 5):
        d.MIDI.read_prog(p)
    d.MIDI.read_active()
    check(d.mpk_data() == {"mpk_prog": 4, "mpk_main": 4, "mpk_play": "", "mpk_synth": -2, "mpk_siren": -3, "mpk_acid": -1, "mpk_sampler": -1}, "MPK neuf : emplacements 2, 3 et 1 proposés", d.mpk_data())
    d.mpk_press("synth")
    check("pas encore écrit" in d.S["last"][1] and dev["prog"] == orig and dev["on"] == 4, "depuis un pad : un programme absent n'est jamais écrit", d.S["last"])
    d.mpk_press("synth", True)
    check(dev["on"] == 2 and d.mpk_kind(d.mpk_decode(dev["prog"][2])) == "synth" and all(dev["prog"][p] == orig[p] for p in (1, 3, 4)), "programme Synthé : écrit en 2 et choisi, les autres intacts")
    check(dev["prog"][2][0] == 2 and dev["prog"][2][3:14] == orig[2][3:14], "octave et arpégiateur gardés")
    d.mpk_press("siren", True)
    check(dev["on"] == 3 and d.mpk_data() == {"mpk_prog": 3, "mpk_main": 4, "mpk_play": "", "mpk_synth": 2, "mpk_siren": 3, "mpk_acid": -1, "mpk_sampler": -1}, "programme Sirène : écrit en 3 et choisi", d.mpk_data())
    d.mpk_press("synth", True)
    d.mpk_press("main", True)
    check(dev["on"] == 4 and sum(x[4] == 0x61 for x in dev["sent"] if x[1:4] == head) == 2, "déjà écrits : appelés sans être réécrits ; retour au principal")
    check(json.dumps(d.entry("mpk2")) == before, "associations de l'utilisateur inchangées")
    dev["dead"] = True
    d.mpk_press("siren", True)
    check("pas choisi" in d.S["last"][1] and d.S["prog"] == 4, "MPK muet : signalé, sans faux voyant", d.S["last"])
    dev["dead"] = False

    # commandes : programme de l'utilisateur, puis Synthé, puis Sirène
    def cc(ch, n, v):
        d.PENDING.clear(); syn.clear(); d.CAUGHT.clear(); d.LASTX.clear()
        d.handle((0xB0, ch, n, v))
        return dict(d.PENDING), [json.loads(x[1:]) for x in syn if x[:1] == b"j"]
    a, b, c = cc(3, 74, 127), cc(15, 70, 127), cc(14, 70, 127)
    check(list(a[0]) == ["sir_pitch"] and not a[1], "programme principal : ses boutons gardent leurs fonctions", a)
    check(b == ({}, [{"set": {"cut": 18000}}]), "programme Synthé : K1 règle la coupure, malgré l'association « tous canaux »", b)
    check(c == ({"sir_pitch": 5000}, []), "programme Sirène : K1 règle la hauteur", c)
    syn.clear()
    for n in (52, 59, 60):
        d.handle((0x90, 9, n, 100)); d.handle((0x80, 9, n, 0))
    check([json.loads(x[1:]) for x in syn] == [{"preset": 1}, {"preset": 8}, {"step": -1}], "programme Synthé : pads A, préréglages ; B1, précédent", syn)
    syn.clear()
    d.handle((0x90, 15, 60, 100)); d.handle((0x80, 15, 60, 0)); d.handle((0xE0, 15, 0, 70))
    check(syn == [b"m\x9f\x3c\x64", b"m\x8f\x3c\x00", b"m\xef\x00\x46"], "programme Synthé : le clavier joue le synthé", syn)
    syn.clear(); eq.clear(); gate.clear()
    for ev in ((0x90, 14, 69, 100), (0x90, 14, 81, 100), (0x80, 14, 81, 0), (0x80, 14, 69, 0)):
        d.handle(ev)
        drain()
    check(not syn and [e["sir_pitch"] for e in eq] == [440, 880, 440] and gate == [{"gate": 1, "mode": "hold"}, {"gate": 0}], "programme Sirène : le clavier la joue, dernière touche prioritaire", (syn, eq, gate))
    eq.clear(); gate.clear()
    d.handle((0x90, 14, 69, 100)); drain(); d.handle((0x90, 9, 76, 100)); d.handle((0x80, 9, 76, 0)); drain()
    held = d.SIREN["held"]
    d.handle((0x80, 14, 69, 0)); drain()
    check(held and not d.SIREN["held"] and gate[-1] == {"gate": 0}, "sirène : pad lâché pendant une touche tenue, elle continue ; touche lâchée, elle s'arrête", gate)
    d.handle((0x90, 9, 76, 100)); drain()
    held = d.SIREN["held"]
    d.handle((0x80, 9, 76, 0)); drain()
    check(held and not d.SIREN["held"], "programme Sirène : pad B1, tenue")

    # programme commun Bass33 + Beat88 : clavier canal 14 pour la basse, pads sans fonction ; changements de programme
    d.mpk_press("acid")
    check("pas encore écrit" in d.S["last"][1] and dev["prog"][1] == orig[1], "programme commun : jamais écrit depuis un pad")
    d.mpk_press("acid", True)
    check(dev["on"] == 1 and d.mpk_data() == {"mpk_prog": 1, "mpk_main": 4, "mpk_play": "", "mpk_synth": 2, "mpk_siren": 3, "mpk_acid": 1, "mpk_sampler": 0} and dev["prog"][4] == orig[4]
          and d.read_backup()["1"] == orig[1], "programme commun : écrit en 1, original sauvegardé, le principal intact", d.mpk_data())
    syn.clear(); bas.clear()
    b = cc(13, 76, 0)
    check(not b[0] and not b[1] and [json.loads(x[1:]) for x in bas] == [{"set": {"tempo": 40}}], "programme commun : K7 règle le tempo de la basse", (b, bas))
    bas.clear(); syn.clear()
    for ev in ((0x90, 13, 48, 100), (0x80, 13, 48, 0), (0x90, 15, 50, 100), (0x80, 15, 50, 0), (0x90, 0, 52, 90), (0x80, 0, 52, 0)):
        d.handle(ev)
    check(bas == [b"m\x9d\x30\x64", b"m\x8d\x30\x00"] and syn == [b"m\x9f\x32\x64", b"m\x8f\x32\x00", b"m\x90\x34\x5a", b"m\x80\x34\x00"],
          "canal 14 : la basse ; 16 et les autres : le synthé", (bas, syn))
    bas.clear(); syn.clear()
    for ch in (9, 0, 15):
        d.handle((0xC0, ch, 5))
    check(bas == [b"m\xc9\x05", b"m\xc0\x05", b"m\xcf\x05"] and not syn, "boîte à rythmes arrêtée, changement de programme : à la basse, quel que soit le canal", (bas, syn))
    box["on"] = True
    bas.clear(); syn.clear(); drm.clear()
    for i in range(16):
        d.handle((0x90, 9, 100 + i, 8 * i + 7)); d.handle((0x80, 9, 100 + i, 0))
    got = [json.loads(x[1:]) for x in drm]
    check([g["hit"] for g in got] == ["bd", "sd", "lt", "mt", "ht", "rs", "cp", "cb", "cy", "oh", "ch", "lc", "mc", "hc", "cl", "ma"] and not bas and not syn
          and [g["vel"] for g in got] == [round((8 * i + 7) / 127, 3) for i in range(16)], "programme commun : les seize pads jouent la boîte à rythmes, force comprise", got)
    drm.clear()
    d.handle((0x90, 9, 98, 64)); d.handle((0x80, 9, 98, 0)); d.handle((0xC0, 9, 5)); d.handle((0xC0, 0, 5)); d.handle((0x90, 0, 52, 90)); d.handle((0x80, 0, 52, 0))
    check(drm == [b"m\x99\x62\x40", b"m\x89\x62\x00", b"m\xc9\x05"] and bas == [b"m\xc0\x05"] and len(syn) == 2,
          "canal 10 sans fonction : notes et changements de programme à la boîte à rythmes ; le reste, aux autres", (drm, bas, syn))
    drm.clear()
    d.do_action({"action": "assign", "key": "note:9:98", "fn": "tr_run"})
    d.handle((0x90, 9, 98, 64)); d.handle((0x80, 9, 98, 0))
    check(drm == [b'j{"run": -1}'], "pad associé à lecture / arrêt : un seul ordre", drm)
    d.do_action({"action": "clear", "fn": "tr_run"})
    d.INSTR["beat88"].state = {"run": 1, "rec": False, "prog": 3}
    lit = [d.fn_state(k, {}) if hasattr(d, "fn_state") else None for k in ("tr_run", "tr_rec", "tr_prog3", "tr_prog4", "tr_tap")]
    check(lit == [True, False, True, False, None], "voyants : lecture, enregistrement, programme choisi", lit)
    real, d.INSTR["synth"].on, bass["on"] = d.INSTR["synth"].on, lambda: False, False
    drm.clear()
    d.handle((0x90, 0, 52, 90)); d.handle((0x80, 0, 52, 0))
    check(not drm, "boîte à rythmes seule : le clavier ne la joue pas", drm)
    d.INSTR["synth"].on, bass["on"], box["on"] = real, True, False
    bas.clear(); syn.clear()
    d.do_action({"action": "assign", "key": "pc:0:5", "fn": "tb_run"})
    bas.clear()
    d.handle((0xC0, 0, 5))
    check([x[:1] for x in bas] == [b"j"] and json.loads(bas[0][1:]) == {"run": "toggle"}, "changement de programme associé : sa fonction, pas un motif", bas)
    d.do_action({"action": "clear", "fn": "tb_run"})
    bass["on"] = False
    bas.clear(); syn.clear()
    d.handle((0x90, 13, 48, 100)); d.handle((0x80, 13, 48, 0)); d.handle((0xC0, 0, 5))
    check(not bas and not syn, "basse arrêtée : son clavier ne joue pas le synthé", (bas, syn))
    bass["on"] = True
    d.INSTR["synth"].on = lambda: False
    d.handle((0x90, 0, 52, 90)); d.handle((0x80, 0, 52, 0))
    check(len(bas) == 2, "synthé arrêté : un clavier ordinaire joue la basse", bas)
    d.INSTR["synth"].on = lambda: True

    # touche tenue pendant un changement de programme fait à la main (PROG SELECT)
    dev["on"] = 2
    d.S["evt"] = 0
    d.mpk_poll()
    check(d.S["prog"] == 2 and d.S["sections"][0]["title"].startswith("Programme Synthé"), "PROG SELECT : programme relevé, dessin à jour", d.S["prog"])
    d.handle((0x90, 15, 64, 100))
    syn.clear()
    dev["on"] = 3
    d.mpk_poll()
    check(d.S["prog"] == 2, "pas de relevé pendant qu'on joue")
    d.S["evt"] = 0
    d.mpk_poll()
    check(d.S["prog"] == 3 and syn == [b"m\x8f\x40\x00"] and not d.INSTR["synth"].held, "changement de programme : touche tenue relâchée", syn)
    d.handle((0x90, 14, 69, 100)); drain()
    dev["on"], d.S["evt"] = 4, 0
    d.mpk_poll(); drain()
    check(not d.SIREN["held"] and not d.SIREN["keys"] and d.S["sections"][0]["title"] == "Boutons rotatifs", "changement de programme : sirène relâchée, dessin du programme principal")

    # autre profil choisi (générique) : les programmes dédiés marchent quand même, ses associations restent
    d.S["evt"] = 0
    d.activate("generic")
    g = json.dumps(d.entry("generic")["mapping"])
    d.mpk_press("synth", True)
    b = cc(15, 70, 0)
    check(dev["on"] == 2 and d.mpk_data().get("mpk_synth") == 2 and b == ({}, [{"set": {"cut": 20}}]) and json.dumps(d.entry("generic")["mapping"]) == g, "profil générique : programme Synthé appelé et joué", (dev["on"], b))
    for body in ({"action": "adapt", "prog": 1}, {"action": "write", "prog": 1}):
        try:
            d.do_action(body)
            check(False, f"profil générique, refusé : {body}")
        except ValueError:
            pass
    d.mpk_press("main", True)
    d.activate("mpk2")

    # association à la main sur une commande d'un programme dédié : elle passe devant
    d.do_action({"action": "assign", "key": "cc:15:77", "fn": "syn_drive"})
    b = cc(15, 77, 127)
    check(b[1] == [{"set": {"drive": 100}}], "association faite à la main : passe devant", b)
    d.do_action({"action": "clear", "fn": "syn_drive"})
    check(cc(15, 77, 127)[1] == [{"set": {"level": -3}}], "retirée : la fonction du programme revient")

    for body in ({"action": "call", "kind": "x"}, {"action": "write", "prog": 2, "kind": "x"}, {"action": "write", "prog": 5, "kind": "synth"}, {"action": "adapt", "prog": 2}):
        try:
            d.do_action(body)
            check(False, f"refusé : {body}")
        except ValueError:
            pass
    st = d.state_json()
    check(st["prog"] == 4 and st["programs"][2]["own"] == "synth" and st["backup"] == [1, 2, 3] and json.dumps(st), "état de la page", st["backup"])
    d.do_action({"action": "restore", "prog": 2})
    check(dev["prog"][2] == orig[2] and d.mpk_data()["mpk_synth"] < 0 and d.state_json()["backup"] == [1, 3], "original remis à l'identique", d.mpk_data())
    dev["prog"][2][20] = 99                              # modifié ensuite avec l'éditeur d'Akai
    d.do_action({"action": "write", "prog": 2, "kind": "synth"})
    d.do_action({"action": "restore", "prog": 2})
    check(dev["prog"][2][20] == 99, "remis puis modifié : c'est la dernière version qui est sauvegardée")
    # cas limites de l'emplacement : programme principal en 2, puis en 3
    for on in (1, 2, 3, 4):
        dev.update(prog={p: list(x) for p, x in orig.items()}, on=on)
        d.S.update(programs={}, slots={}, prog=0, main=0)
        os.path.exists(d.BACKUP_FILE) and os.unlink(d.BACKUP_FILE)
        for p in range(1, 5):
            d.MIDI.read_prog(p)
        d.MIDI.read_active()
        d.mpk_press("synth", True); d.mpk_press("siren", True); d.mpk_press("main", True)
        check(dev["on"] == on and dev["prog"][on] == orig[on] and set(d.S["slots"]) == {"synth", "siren"}, f"programme principal {on} : jamais remplacé", d.S["slots"])
        d.mpk_press("acid", True)
        done = "acid" in d.S["slots"]
        check(done == (on == 4) and dev["prog"][on] == orig[on] and dev["prog"][4] == orig[4] and (done or "pas d'emplacement libre" in d.S["last"][1]),
              f"programme principal {on}, tout est pris : " + ("le 1 restait" if on == 4 else "refusé, rien d'écrit"), (d.S["slots"], d.S["last"]))
    # programme Sampler : pads A, ses huit premiers sons ; pads B, enregistrer ; clavier, ses 64 pads
    smp, sam = [], {"on": True}
    d.INSTR["sampler"].on = lambda: sam["on"]
    d.INSTR["sampler"].send = lambda x: smp.append(bytes(x)) or True
    dev.update(prog={p: list(x) for p, x in orig.items()}, on=4)
    d.S.update(programs={}, slots={}, prog=0, main=0)
    for p in range(1, 5):
        d.MIDI.read_prog(p)
    d.MIDI.read_active()
    n = len(dev["sent"])
    for con in (True, False):                                # depuis la console, puis depuis un pad
        d.mpk_press("sampler", con)
        check(d.MAP["layer"] == "sampler" and d.mpk_data()["mpk_play"] == "sampler" and d.mpk_data()["mpk_sampler"] == -1 and dev["on"] == 4,
              "programme Sampler, pas dans le MPK : « Jouer avec », " + ("depuis la console" if con else "depuis un pad"), (d.MAP["layer"], d.mpk_data()))
        g = d.S["programs"][4]
        d.handle((0x90, g["pad_ch"], g["pads"][0]["note"], 77)); d.handle((0x90, g["key_ch"], 60, 90))
        check(smp[-2:] == [b"m\x99\x24\x4d", bytes((0x6D, 0x90 | g["key_ch"], 60, 90))], "   ses pads et son clavier jouent le sampler", smp)
        d.mpk_press("sampler" if con else "main", con)
        check(d.MAP["layer"] is None and d.mpk_data()["mpk_play"] == "" and not d.INSTR["sampler"].held and len(smp) == 4 and {x[1] & 0xF0 for x in smp[2:]} == {0x80},
              "   second appui : retour aux associations, notes tenues relâchées", smp)
        smp.clear()
    check(dev["prog"] == orig and not any(x[4] in (0x61, 0x62) for x in dev["sent"][n:]), "   rien d'écrit ni de choisi dans le MPK")
    d.mpk_call("sampler", True)
    g = d.mpk_decode(dev["prog"][1])
    check(dev["on"] == 1 and d.mpk_kind(g) == "sampler" and g["key_ch"] == 12 and all(dev["prog"][p] == orig[p] for p in (2, 3, 4)) and d.read_backup()["1"] == orig[1],
          "programme Sampler : écrit en 1, original sauvegardé, les autres intacts", g)
    d.mpk_press("main", True); d.mpk_press("sampler", True)
    check(dev["on"] == 1 and d.MAP["layer"] is None, "programme Sampler, dans le MPK : la console l'y choisit", (dev["on"], d.MAP["layer"]))
    kinds = [(k["ch"], n) for k in d.MPK_KINDS.values() for n in range(k["pad"], k["pad"] + 16)]
    check(len({n for _, n in kinds}) == len(kinds) and len({c for c, _ in kinds}) == len(d.MPK_KINDS) and not {n for _, n in kinds} & set(d.PRESET_PAD_NOTES),
          "programmes dédiés : ni canal ni note de pad en commun")
    syn.clear(); bas.clear(); drm.clear(); smp.clear(); box["on"] = True
    for i in range(8):
        d.handle((0x90, 9, 84 + i, 10 * i + 5)); d.handle((0x80, 9, 84 + i, 0))
    check(smp == [m for i in range(8) for m in (bytes((0x6D, 0x99, 36 + i, 10 * i + 5)), bytes((0x6D, 0x89, 36 + i, 0)))] and not drm and not d.INSTR["sampler"].held,
          "pads A : les huit premiers sons, force et relâchement compris, sans la boîte à rythmes", smp)
    smp.clear()
    for i in range(8, 14):
        d.handle((0x90, 9, 84 + i, 90)); d.handle((0x80, 9, 84 + i, 0))
    check([json.loads(x[1:]) for x in smp] == [{"run": -1}, {"rec": -1}, {"undo": 1}, {"tap": 1}, {"step": -1}, {"step": 1}], "pads B : lecture, enregistrement, annuler, tap, programmes", smp)
    smp.clear()
    got = []
    for i, v in ((0, 127), (1, 0), (2, 127), (3, 0), (4, 64), (5, 127), (7, 127)):
        cc(12, 70 + i, v)
        got.append(json.loads(smp.pop()[1:])["set"])
    check(got == [{"pvol": 100}, {"ptune": -24}, {"swing": 75}, {"tempo": 30}, {"quant": 24}, {"bars": 4}, {"level": -3}], "boutons : pad frappé, balancement, tempo, quantification, mesures, volume", got)
    check(list(cc(12, 76, 127)[0]) == ["mix_sir_echo"], "bouton 7 : départ des instruments vers l'écho")
    smp.clear()
    for ev in ((0x90, 12, 84, 100), (0x80, 12, 84, 0)):
        d.handle(ev)
    check(smp == [b"m\x9c\x54\x64", b"m\x8c\x54\x00"] and not syn and not bas and not drm, "clavier, canal 13 : le sampler seul", (smp, syn, bas, drm))
    d.handle((0x90, 9, 86, 100)); d.handle((0x90, 12, 60, 100))
    smp.clear()
    dev["on"], d.S["evt"] = 4, 0
    d.mpk_poll()
    check(sorted(smp) == [b"m\x89\x26\x00", b"m\x8c\x3c\x00"] and not d.INSTR["sampler"].held, "changement de programme : pad et touche tenus relâchés", smp)
    smp.clear(); drm.clear()
    d.handle((0x90, 9, 98 + 20, 64)); d.handle((0x80, 9, 98 + 20, 0))
    box["on"] = False
    d.handle((0x90, 9, 99 + 20, 64)); d.handle((0x80, 9, 99 + 20, 0))
    check(len(drm) == 2 and len(smp) == 2, "pads sans fonction : à la Beat88 ; sans elle, au sampler", (drm, smp))
    sam["on"] = False
    smp.clear(); syn.clear()
    d.handle((0x90, 12, 60, 100)); d.handle((0x80, 12, 60, 0))
    check(not smp and not syn, "sampler arrêté : son clavier ne joue pas le synthé", (smp, syn))
    # emplacements 1 à 3 déjà pris par les autres programmes dédiés, le 4 par le principal
    sam["on"] = True
    for on in (4, 1):
        dev.update(prog={p: list(x) for p, x in orig.items()}, on=4)
        d.S.update(programs={}, slots={}, prog=0, main=0)
        for p in range(1, 5):
            d.MIDI.read_prog(p)
        d.MIDI.read_active()
        for k in ("acid", "synth", "siren"):
            d.mpk_call(k, True)
        d.mpk_call("main" if on == 4 else "acid")
        full, n, bk = {p: list(x) for p, x in dev["prog"].items()}, len(dev["sent"]), d.read_backup()
        check(d.S["slots"] == {"acid": 1, "synth": 2, "siren": 3} and dev["on"] == on and d.mpk_data()["mpk_sampler"] == 0, f"1 à 3 pris, programme {on} choisi : plus de place", d.mpk_data())
        try:
            d.do_action({"action": "call", "kind": "sampler"})
            check(False, "   écriture demandée : refusée")
        except ValueError as e:
            check("pas d'emplacement libre" in str(e), "   écriture demandée : refusée, et dit quoi faire", e)
        d.mpk_press("sampler", True)
        check(d.MAP["layer"] == "sampler", "   depuis la console : « Jouer avec »", d.S["last"])
        check(dev["prog"] == full and dev["prog"][4] == orig[4] and d.read_backup() == bk and not any(x[4] == 0x61 for x in dev["sent"][n:]), "   aucun programme touché, le 4 non plus")
        smp.clear(); bas.clear()
        g = d.S["programs"][on]
        d.handle((0x90, 9, g["pads"][1]["note"], 50)); d.handle((0x80, 9, g["pads"][1]["note"], 0)); d.handle((0x90, g["key_ch"], 48, 50)); d.handle((0x80, g["key_ch"], 48, 0))
        check(len(smp) == 4 and smp[0] == b"m\x99\x25\x32" and not bas, "   il joue, même quand le MPK est sur le programme d'un autre", (smp, bas))
        d.mpk_press("acid", True)
        check(dev["on"] == 1 and d.MAP["layer"] is None and dev["prog"] == full, "   autre programme demandé ensuite, même déjà choisi : il l'emporte", (dev["on"], d.MAP["layer"]))
    sys.stdout.flush()
    os._exit(bool(FAILS))


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for h in ("tx", "rx"):
            tree, run = os.path.join(tmp, h), os.path.join(tmp, h + "-run")
            subprocess.run([sys.executable, os.path.join(ROOT, "tools", "apx.py"), "generer", h, tree], check=True, stdout=subprocess.DEVNULL)
            os.makedirs(os.path.join(run, "state"))
            print(f"--- AudioPi{h.capitalize()}", flush=True)
            env = {**os.environ, "STATE_DIRECTORY": os.path.join(run, "state"), "RUNTIME_DIRECTORY": os.path.join(run, "run"), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            check(subprocess.run([sys.executable, os.path.abspath(__file__), "--dedans", tree, run], env=env, timeout=60).returncode == 0, f"version AudioPi{h.capitalize()}")
    print("MPK mini :", "tout est bon" if not FAILS else f"{FAILS} échec(s)")
    sys.exit(bool(FAILS))


if __name__ == "__main__":
    child(*sys.argv[2:4]) if sys.argv[1:2] == ["--dedans"] else main()
