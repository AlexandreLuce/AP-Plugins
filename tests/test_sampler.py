#!/usr/bin/env python3
"""Essai du plugin Sampler, sans Pi : kit d'usine, programmes, pads, séquence donnée au moteur (quantification, balancement), repères
d'horloge, enregistrement avec la force, découpe, annulation, MIDI, commandes de la page, bornes communes aux trois endroits qui les
écrivent (main.py, panneau.js, sampler.h). Sous Linux, aussi : messages reçus par la prise locale.

    python3 tests/test_sampler.py                    les deux versions générées (AudioPiTx, AudioPiRx)
    python3 tests/test_sampler.py --kit FICHIER      écrit la banque, pour « test_sampler banque FICHIER »
"""
import json, os, re, struct, subprocess, sys, tempfile, time, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = 0


def check(ok, what, detail=""):
    global FAILS
    print(("ok    " if ok else "ÉCHEC ") + what + (f"  ({detail})" if detail != "" and not ok else ""))
    FAILS += not ok


def read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


def child(tree, run):
    """Dans un programme à part : une version générée."""
    import importlib.util, threading
    sys.path[:0] = [os.path.join(tree, "sdk"), os.path.join(tree, "sampler")]
    s = importlib.util.spec_from_file_location("sampler", os.path.join(tree, "sampler", "main.py"))
    y = importlib.util.module_from_spec(s)
    s.loader.exec_module(y)
    ap, clock, kit = y.ap, [10_000_000_000], y.kit
    y.time.monotonic_ns, real = (lambda: clock[0]), time.monotonic_ns           # l'horloge avance à la main
    y.load()
    check(len(json.load(open(os.path.join(os.path.dirname(y.__file__), "plugin.json"), encoding="utf-8"))["actions"]) <= 32, "trente-deux boutons au plus : les projets refusent le plugin sinon")
    check(y.S["prog"] == 1 and y.PROGS[0]["name"] == "Boom bap" and len(y.PROGS) == 16 and y.CC["pvol"] == 70, "premier démarrage : programme 1, seize programmes")

    def block():
        with open(y.VOICE if os.path.exists(y.VOICE) else y.VOICE + ".tmp", "rb") as f:
            d = f.read()
        v = struct.unpack("<IIqqIIIIIII16IffI", d)
        assert len(d) == 128 and v[-1] == zlib.crc32(d[:124])
        return dict(zip(("magic", "seq", "beat", "start", "run", "pas", "pat", "pat0", "song", "bank", "nhit"), v)) | {"hit": v[11:27], "tempo": v[27], "level": v[28]}

    def song():
        with open(y.SONG, "rb") as f:
            d = f.read()
        assert len(d) == 6168 and struct.unpack_from("<I", d, 6164)[0] == zlib.crc32(d[:6164])
        h = struct.unpack_from("<5I", d)
        ev = [struct.unpack_from("<HBBHH", d, 2068 + 8 * i)[:4] for i in range(h[4])]
        return dict(zip(("magic", "id", "pat", "len", "nev"), h)) | {"pad": [struct.unpack_from("<6I2f", d, 20 + 32 * i) for i in range(64)], "ev": ev}

    def refused(*l):
        n = [x for x in l if not raises(x)]
        return not n, str(n)[:200]

    def raises(x):
        try:
            y.command(x)
        except ValueError:
            return True

    # sans la banque : rien n'est promis au moteur
    y.ENGINE.write(song=True)
    b, g = block(), song()
    check(b["magic"] == 0x31504D53 and b["run"] == 0 and b["bank"] == 0 and b["song"] == g["id"] != 0 and g["pat"] == b["pat"] and b["beat"] == clock[0], "blocs du moteur : versions, repos, pas encore de banque")
    check("Fabrication" in y.hint() and raises({"slice": [31, 16, 32]}), "kit pas prêt : dit, et rien à découper")

    # kit : fabriqué, gardé, vérifié, refait s'il est abîmé
    seen, one = [], y.kit.build
    y.kit.build = lambda p: (seen.append(1), one(lambda x: (seen.append(x), p(x))))[1]
    y.prepare()
    with open(y.BANK, "rb") as f:
        bank = f.read()
    ident = struct.unpack_from("<I", bank, 4)[0]
    check(block()["bank"] == ident == kit.check(bank) != 0 and y.S["kit"] == 1 and len(bank) < 8 << 20 and seen[-1] == 1, "kit fabriqué, annoncé au moteur une fois écrit", len(bank))
    kit.gentle(None)
    whole, naps = one()[0], []                                                      # d'un trait, puis avec des pauses : la même banque
    kit.gentle(lambda d: (naps.append(d), time.sleep(d)))
    t = time.perf_counter()
    paced, t = one()[0], time.perf_counter() - t
    naps.sort()
    check(whole == paced == bank and ident == 0xE3296CB8, "kit : le même à l'octet près, avec ou sans pauses, et celui de la version 1", f"{ident:08x}")
    check(len(naps) > 50 and sum(naps) > .42 * t and naps[len(naps) * 9 // 10] < .05, "fabrication : au repos la moitié du temps, travail en petits morceaux",
          f"{len(naps)} pauses, {sum(naps):.1f} s sur {t:.1f}, morceau {1000 * naps[len(naps) * 9 // 10]:.0f} ms")
    n = len(seen)
    y.prepare()
    check(len(seen) == n and y.SOUNDS["id"] == ident, "second démarrage : repris du fichier")
    with open(y.KIT_FILE, "r+b") as f:
        f.seek(500000)
        f.write(b"\xff\x7f\xff\x7f")
    y.kit.build = lambda p: (seen.append(2), (bank, None))[1]
    y.prepare()
    check(seen[-1] == 2 and kit.check(open(y.KIT_FILE, "rb").read()) == ident, "kit abîmé : refait")
    check(not any(kit.check(x) for x in (b"", bank[:100], bank[:-2], bank + b"\0\0", b"\0" * len(bank))), "banque abîmée ou incomplète : refusée")
    lens = y.SOUNDS["len"]
    check(len(lens) == len(y.KEYS) == 31 and all(len(p) == 160 and max(p) >= 20 and max(p) <= 99 for p in y.SOUNDS["peaks"]) and lens[y.KEYS.index("loop")] == 256000, "31 sons, longueurs et contours")
    check(y.HELD["bass"] < lens[y.KEYS.index("bass")] and y.HELD["strings"] + 48000 == lens[y.KEYS.index("strings")], "sons tenus : leur boucle tombe juste")

    # programmes d'usine
    ok = all(y.clean(k, v) == v for p in y.FACTORY for k, v in p["values"].items()) and all([y.bound(k, v, y.PAD) for k, v in zip(y.PAD, x)] == x for p in y.FACTORY for x in p["pads"]) \
        and all([y.clean_event(e) for e in p["events"]] == p["events"] and len(p["pads"]) == 64 and len(p["events"]) <= 512 for p in y.FACTORY)
    check(ok and all(e[0] < p["values"]["bars"] * 384 for p in y.FACTORY for e in p["events"]), "programmes d'usine : valeurs dans les bornes, frappes dans leurs mesures")
    check(all(p["events"] for p in y.FACTORY[:8]) and not any(p["events"] for p in y.FACTORY[8:]) and all(p["pads"][e[1]][0] >= 0 for p in y.FACTORY for e in p["events"]), "huit séquences d'usine, huit vides ; chaque frappe a un son")

    # séquence donnée au moteur
    y.command({"prog": 9})
    for k in ({"set": {"tempo": 120, "quant": 24, "swing": 50, "bars": 1}}, {"cell": [3, 0, 100]}, {"cell": [3, 5, 50]}, {"cell": [7, 15, 127]}):
        y.command(k)
    g, old = song(), song()["id"]
    check(g["len"] == 384 and g["ev"] == [(0, 3, 100, 24), (120, 3, 50, 24), (360, 7, 127, 24)], "cases posées : 96es de noire, dans l'ordre", g["ev"])
    check(g["pad"][0] == (y.KEYS.index("kick1"), 0, 0, 0xFFFFFFFF, 0, 0, 95.0, 0.0) and g["pad"][31][0] == 0xFFFFFFFF, "pads : dans l'ordre de sampler.h, vide = aucun son", g["pad"][0])
    y.command({"set": {"swing": 75}})
    check([e[0] for e in song()["ev"]] == [0, 132, 372] and song()["id"] != old, "balancement 75 : une double croche sur deux, retardée de moitié ; nouveau numéro", song()["ev"])
    y.command({"set": {"quant": 48}})
    check([e[0] for e in song()["ev"]] == [0, 0, 168], "en croches : ramenées sur la grille, la dernière au début", song()["ev"])
    y.command({"set": {"quant": 0}})
    check([e[0] for e in song()["ev"]] == [0, 120, 360], "libre : comme joué, rien n'est perdu")
    y.command({"set": {"quant": 24, "swing": 50}}); y.command({"cell": [3, 5, 0]})
    check([e[0] for e in song()["ev"]] == [0, 360], "case vidée")
    old = song()["id"]
    y.command({"sel": 4}); y.command({"set": {"level": -20}})
    check(song()["id"] == old and abs(block()["level"] + 20) < 1e-6, "volume général : la séquence n'est pas réécrite")
    ids = {song()["id"]}
    for i in range(20):
        y.command({"pad": [0, {"vol": i}]})
        ids.add(song()["id"])
    check(len(ids) == 21 and block()["song"] == song()["id"] and y.Output().song != y.Output().song, "un numéro par contenu, tiré au hasard à chaque démarrage")

    # pads
    y.command({"pad": [0, {"vol": 55, "tune": -3.5, "group": 4, "start": 100, "end": 2000}]})
    check(song()["pad"][0] == (0, 100, 2000, 0xFFFFFFFF, 0, 4, 55.0, -3.5), "réglages d'un pad")
    y.command({"pad": [0, {"sound": y.KEYS.index("bass")}]})
    check(song()["pad"][0][:6] == (y.KEYS.index("bass"), 0, 0, y.HELD["bass"], 1, 4), "autre son : ses propres bornes, tenu et en boucle s'il est fait pour", song()["pad"][0])
    y.command({"padcopy": [0, 5]})
    check(y.cur()["pads"][5] == y.cur()["pads"][0] and y.cur()["pads"][5] is not y.cur()["pads"][0], "pad copié")

    # frappes
    n = block()["nhit"]
    y.command({"hit": [1, 90]}); y.command({"hit": [1, 0]}); y.command({"hit": [0, 127]}); y.command({"hit": [0, 0]})
    b = block()
    check(b["nhit"] == n + 4 and [b["hit"][(n + i) % 16] for i in range(4)] == [1 | 90 << 8, 1, 0 | 127 << 8, 0], "frappes et leur force, chacune avec son relâchement", b["nhit"] - n)
    y.command({"hit": [1, 0]}); y.command({"hit": [0, 0]})
    check(block()["nhit"] == n + 4, "relâchement sans frappe : rien n'est envoyé")
    y.command({"hit": [0, 100]}); y.command({"pad": [0, {"hold": 0}]}); y.command({"hit": [0, 0]})
    check(block()["hit"][(n + 5) % 16] == 0 and block()["nhit"] == n + 6 and not y.DOWN, "pad retouché pendant qu'il est tenu : le relâchement part quand même")
    y.command({"pad": [0, {"hold": 1}]}); y.command({"hit": [0, 100]}); n = block()["nhit"]; y.command({"run": 0})
    check(block()["nhit"] == n + 1 and not y.DOWN, "arrêt demandé deux fois : les sons tenus sont relâchés")

    # départ, tempo, programme : les repères
    y.command({"run": 1})
    a, t0 = block(), clock[0]
    check(a["run"] == 1 and a["start"] == t0 + 40_000_000 and a["pas"] == 0 and a["pat0"] == 0, "départ : repère 40 ms à l'avance")
    clock[0] += 1_010_000_000                                                                   # 0,97 s de jeu, et 40 ms : pas 8,08
    y.command({"set": {"tempo": 240}})
    c = block()
    check(c["pas"] == 9 and c["start"] == a["start"] + 9 * 125_000_000 and c["pat"] == a["pat"] and c["tempo"] == 240, "tempo changé en jouant : repère au pas suivant", c["pas"])
    y.command({"set": {"tempo": 60}})
    d = block()
    check((d["pas"], d["start"], d["tempo"]) == (c["pas"], c["start"], 60), "tempo changé de nouveau avant ce pas : même repère")
    clock[0] = d["start"] + 1_000_000                                                           # pas atteint ; un pas dure alors 250 ms
    y.command({"prog": 4})
    e = block()
    check(e["pas"] == e["pat0"] == 16 and e["pat"] == song()["pat"] != d["pat"] and e["start"] == d["start"] + 7 * 250_000_000 and e["tempo"] == 124, "programme changé en jouant : à la mesure suivante, avec son tempo", e["pas"])
    st = json.loads(y.state())
    check(st["prog"] == 4 and st["seq"]["prog"] == 9 and st["seq"]["len"] == 384, "la page sait que l'autre programme joue encore")
    held = [y.PROGS[i - 1]["pads"][0][y.PK["hold"]] for i in (9, 4)]
    n = block()["nhit"]; y.command({"hit": [0, 100]}); y.midi((0x90, 9, 36 + 24, 90)); y.command({"hit": [0, 0]}); y.midi((0x80, 9, 36 + 24, 0))
    b = block()
    check(held == [1, 0] and b["nhit"] == n + 4 and [b["hit"][(n + i) % 16] for i in (2, 3)] == [0, 24] and not y.DOWN, "pad tenu dans le programme qui joue encore, pas dans celui choisi : relâché", (held, b["nhit"] - n))
    clock[0] = e["start"] + 1
    st = json.loads(y.state())
    check(st["seq"]["prog"] == 4 and st["seq"]["x"] == 0 and st["seq"]["len"] == 768, "mesure atteinte : le nouveau joue")
    y.SEQ.sync({"sampler": [1, y.SEQ.at(clock[0]) + .25, y.SEQ.shape["pat"], clock[0], 16, 1]})
    check(abs(y.SEQ.at(clock[0]) - 16.25) < 1e-3, "position recalée sur le relevé du moteur")
    was = y.SEQ.ref
    for x in ([1, 900, y.SEQ.shape["pat"], clock[0], 16], [1, 17, y.SEQ.shape["pat"] ^ 5, clock[0], 16], [1, None, 1, 1, 1], "x", [1]):
        y.SEQ.sync({"sampler": x})
    check(y.SEQ.ref == was, "relevé périmé ou abîmé : ignoré")
    y.command({"run": -1})
    check(block()["run"] == 0 and json.loads(y.state())["seq"] is None, "arrêt")
    y.command({"set": {"keep": 1}}); y.command({"set": {"tempo": 99.5}}); y.command({"prog": 3})
    check(y.V["tempo"] == 99.5 and y.PROGS[2]["values"]["tempo"] == 140, "tempo gardé d'un programme à l'autre")
    y.command({"set": {"keep": 0}}); y.command({"prog": 16}); y.command({"step": 1})
    check(y.S["prog"] == 1, "après le dernier programme, le premier")

    # enregistrement
    y.command({"prog": 10}); y.command({"set": {"tempo": 120, "bars": 1, "quant": 24}}); y.command({"rec": 1})
    t = block()["start"]
    ms = 1_000_000
    clock[0] = t + 500 * ms + 20 * ms                                                           # 20 ms après le deuxième temps
    y.command({"hit": [2, 77]})
    check(y.cur()["events"] == [[100, 2, 77, 24]] and song()["ev"] == [(96, 2, 77, 24)], "frappe en retard : gardée comme jouée, rendue sur la grille", y.cur()["events"])
    clock[0] = t + 1000 * ms - 30 * ms                                                          # 30 ms avant le troisième
    y.command({"hit": [3, 120]})
    a = len(y.cur()["events"])
    time.sleep(.3)
    check(a == 1 and [186, 3, 120, 24] in y.cur()["events"] and (192, 3, 120, 24) in song()["ev"], "frappe en avance : inscrite une fois son instant passé", y.cur()["events"])
    clock[0] = t + 1250 * ms
    y.command({"hit": [23, 100]}); clock[0] += 375 * ms; a = len(y.cur()["events"]); y.command({"hit": [23, 0]})
    check(a == 2 and [240, 23, 100, 72] in y.cur()["events"], "son tenu : inscrit au relâchement, avec sa durée", y.cur()["events"])
    y.command({"run": 0})
    check(not y.S["rec"] and json.loads(y.state())["undo"], "arrêt : l'enregistrement aussi")
    y.command({"undo": 1}); a = len(y.cur()["events"]); y.command({"undo": 1})
    check(a == 0 and len(y.cur()["events"]) == 3, "annuler, puis rétablir")
    y.command({"double": 1})
    check(y.V["bars"] == 2 and len(y.cur()["events"]) == 6 and song()["len"] == 768 and [484, 2, 77, 24] in y.cur()["events"], "séquence doublée")
    y.command({"erase": 2})
    check(len(y.cur()["events"]) == 4, "pad retiré de la séquence")
    y.command({"clear": 1})
    check(not y.cur()["events"] and song()["nev"] == 0, "séquence vidée")
    y.cur()["events"][:] = [[i % 768, i // 768, 100, 1] for i in range(512)]
    check(raises({"cell": [40, 0, 100]}) and raises({"double": 1}) and len(y.cur()["events"]) == 512, "512 frappes : la suivante est refusée")
    y.command({"clear": 1})

    # découpe
    y.command({"slice": [30, 16, 32, 1]})
    p = y.cur()
    check(raises({"slice": [31, 16, 32]}) and [x[5:7] for x in p["pads"][32:48]] == [[i * 16000, i * 16000 + 16000] for i in range(16)] and len({x[4] for x in p["pads"][32:48]}) == 1, "boucle en seize tranches, dans un groupe à elles")
    check(p["values"]["tempo"] == 90 and p["values"]["bars"] == 2 and [(e[0], e[1]) for e in p["events"]] == [(i * 48, 32 + i) for i in range(16)], "et la séquence qui la rejoue, à son tempo")
    check(refused({"slice": [0, 17, 0]}, {"slice": [30, 16, 60]}, {"slice": [4, 16, 32]}, {"slice": 3}, {"slice": [30, 16]})[0], "découpe impossible : refusée")
    y.command({"undo": 1})
    check(not y.cur()["events"], "découpe annulée")

    # MIDI
    m = lambda *x, **k: y.midi(x, **k)                                         # noqa: E731
    n = block()["nhit"]
    m(0x90, 9, 36, 127); m(0x90, 9, 99, 64); m(0x90, 0, 36, 100); m(0x90, 9, 36, 0); m(0x80, 9, 36, 0); m(0x90, 9, 100, 90); m(0x90, 9, 35, 90)
    b = block()
    check(b["nhit"] == n + 3 and [b["hit"][(n + i) % 16] for i in range(3)] == [127 << 8, 63 | 64 << 8, 0], "pads : canal 10, notes 36 à 99 ; les autres ignorées", b["nhit"] - n)
    m(0x80, 9, 99, 0)
    check(block()["nhit"] == n + 4 and 63 not in y.DOWN, "note relâchée : un son tenu s'arrête")
    m(0xC0, 9, 6); a = y.S["prog"]; m(0xC0, 9, 40); m(0xC0, 3, 2)
    check(a == 7 and y.S["prog"] == 7, "Program Change : programme 7 ; numéro trop grand ou autre canal : ignoré")
    y.datagram(b"m\xc3\x0a"); y.datagram(b"m\x90\x24\x40")
    check(y.S["prog"] == 11 and block()["nhit"] == n + 5, "transmis par le plugin MIDI : pris quel que soit le canal")
    y.DOWN.clear(); y.hit(5, 90); y.DOWN[5] = 1e18; y.datagram(b"m\x99\x24\x40"); y.datagram(b"m\x9c\x3b\x40"); a = sorted(y.DOWN)
    y.datagram(b"m\xb0\x7b\x00")
    check(a == [0, 5, 23] and sorted(y.DOWN) == [5], "« tout relâcher » du plugin MIDI (contrôleur débranché) : ses pads, quel que soit leur canal, pas celui de la page", y.DOWN)
    y.hit(5, 0)
    y.command({"sel": 8}); m(0xB0, 2, 70, 127); m(0xB0, 2, 71, 0)
    check(y.cur()["pads"][8][1:3] == [100, -24], "boutons du contrôleur : niveau et hauteur du pad choisi")
    y.command({"learn": "swing"}); m(0xB0, 0, 21, 127)
    check(y.CC["swing"] == 21 and y.V["swing"] == 75 and y.S["learn"] is None, "apprentissage d'un bouton")

    # commandes
    keep, sec = y.time.monotonic, [time.monotonic()]
    y.time.monotonic = lambda: sec[0]
    for _ in range(4):
        sec[0] += .5
        y.command({"tap": 1})
    y.time.monotonic = keep
    check(y.V["tempo"] == 120, "tap tempo : quatre appuis à 0,5 s", y.V["tempo"])
    y.command({"name": "  Essai  "}); y.command({"copy": 12}); y.command({"prog": 12})
    check(y.PROGS[11]["name"] == "Essai" and y.PROGS[11]["pads"] is not y.PROGS[10]["pads"], "nom, programme copié")
    m(0x90, 9, 36 + 5, 90); m(0x80, 9, 36 + 5, 0); y.command({"set": {"pvol": 33, "ptune": -7, "swing": 60}})
    v, x = json.loads(y.state())["v"], y.cur()["pads"][5]
    check(y.S["sel"] == 5 and (x[1], x[2], y.V["swing"]) == (33, -7, 60) and (v["pvol"], v["ptune"]) == (33, -7), "dernier pad frappé : choisi, ses volume et hauteur réglés d'un bouton", (y.S["sel"], x, v))
    y.command({"set": {"swing": 50}}); y.command({"sel": 8})
    kept = json.dumps([y.V, y.PROGS, y.S["sel"], y.CC])
    ok = refused({"set": {"tempo": "x"}}, {"set": {"tempo": float("nan")}}, {"set": {"bars": True}}, {"set": {"swing": 70, "pvol": "x"}}, {"set": {"ptune": True}}, {"set": {"inconnu": 1}}, {"set": 3}, {"prog": 0}, {"prog": 17}, {"prog": "1"}, {"prog": True},
                 {"pad": 3}, {"pad": [64, {}]}, {"pad": [0, 3]}, {"pad": [0, {"x": 1}]}, {"pad": [0, {"vol": None}]}, {"pad": [0, {"vol": 10, "x": 1}]}, {"sel": 64}, {"sel": None}, {"sel": 1.0}, {"hit": 3}, {"hit": [0, 128]},
                 {"hit": [64, 1]}, {"hit": [0, 1.5]}, {"cell": [0, 32, 1]}, {"cell": [0, 0]}, {"cell": [0, 0, 200]}, {"cell": [0, 0, 1, 0]}, {"erase": 64}, {"padcopy": [0, 64]}, {"padcopy": 1}, {"run": 2}, {"run": True},
                 {"rec": "x"}, {"copy": 17}, {"learn": "x"}, {"learn": []}, {"cc": {"pvol": 200}}, [1], "x", None,
                 *(c for n in (10 ** 400, -10 ** 400, float("inf")) for c in ({"set": {"tempo": n}}, {"hit": [0, n]}, {"prog": n}, {"copy": n}, {"cell": [0, n, 1]}, {"pad": [0, {"end": n}]}, {"cc": {"pvol": n}}, {"slice": [n, 2, 0]})))
    check(ok[0] and json.dumps([y.V, y.PROGS, y.S["sel"], y.CC]) == kept, "commandes mal faites : refusées, rien ne change", ok[1])
    y.command({"set": {"tempo": 9999, "quant": 25, "level": -100}})
    check(y.V["tempo"] == 300 and y.V["quant"] == 24 and y.V["level"] == -60, "valeurs hors bornes : ramenées dedans")

    # état gardé
    y.save()
    st = os.stat(y.SAVE_FILE).st_mtime_ns
    time.sleep(.02)
    y.save()
    v, p = dict(y.V), json.dumps(y.PROGS)
    y.PROGS.clear(); y.S.update(prog=9, sel=0); y.load()
    check(os.stat(y.SAVE_FILE).st_mtime_ns == st and y.V == v and json.dumps(y.PROGS) == p and (y.S["prog"], y.S["sel"]) == (12, 8), "état gardé d'un démarrage à l'autre ; rien d'écrit s'il n'a pas changé")
    logs, y.ap.log = [], lambda *a: logs.append(a)
    dest, y.SAVE_FILE = y.SAVE_FILE, os.path.join(y.SAVE_FILE + ".absent", "x")
    y.save()
    a, y.SAVE_FILE = y.S["error"], dest
    y.save()
    check("non enregistrés" in a and y.S["error"] == "", "enregistrement raté : dit, puis effacé dès qu'il réussit", a)
    full = json.loads(read(y.SAVE_FILE))
    for bad in ('{"progs": 3}', "[", "null", "[" * 9000, json.dumps({**full, "prog": 99}), json.dumps({**full, "sel": "x"}), json.dumps({**full, "progs": [{**full["progs"][0], "pads": [[1] * 8]}]}),
                json.dumps({**full, "progs": [{**full["progs"][0], "events": [[9999, 0, 1, 1]]}]}), json.dumps({**full, "progs": [{**full["progs"][0], "events": [[float("inf")] * 4]}]}),
                json.dumps({**full, "progs": [{**full["progs"][0], "pads": [[float("inf")] * 8] * 64}]}), json.dumps({**full, "v": {"level": float("inf")}}), json.dumps({**full, "cc": {"pvol": float("inf")}})):
        with open(y.SAVE_FILE, "w") as f:
            f.write(bad)
        y.PROGS.clear(); y.load(); y.ENGINE.write(song=True)
        check(len(y.PROGS) == 16 and y.CC and 1 <= y.S["prog"] <= 16 and all(len(p["pads"]) == 64 for p in y.PROGS), "fichier abîmé : le plugin démarre quand même", bad[:30])
    y.command({"factory": 1}); y.command({"prog": 3}); y.command({"set": {"tempo": 50}}); y.command({"pad": [0, {"vol": 1}]}); y.command({"restore": 1})
    check(y.PROGS == y.stock() and y.V["tempo"] == 140, "programme remis comme à l'usine")

    # moteur et contrôleur annoncés
    M = y.ENGINE.MAGIC
    said = [y.engine({"sampler": [], "proto": p})[0] for p in ({"sampler": M}, {"sampler": M - (1 << 24)}, {"sampler": M + (1 << 24)}, {}, 3)]
    check(said == ["ok", "old", "plugin", "ok", "ok"], "moteur et plugin de versions différentes : dit lequel mettre à jour", said)
    said = [y.engine(lv)[0] for lv in (None, {}, {"sampler": [], "stall": 1}, {"sampler": [], "zones": [{"eq": 0}]}, {"sampler": []})]
    check(said == ["off", "old", "stall" if ap.__name__ == "audiopitx_plugin" else "ok", "zones", "ok"], "moteur arrêté, trop ancien, sans horloge, sans zone, prêt", said)
    said = []
    for y.S["fwd"], y.S["busy"] in (({}, None), ({"sampler": True, "connected": True}, None), (None, "la TR-808"), (None, None)):
        said.append(y.pads())
    check([x[1] for x in said] == [False, True, False, False] and "Mettre à jour" in said[0][0] and "TR-808" in said[2][0], "contrôleur : plugin MIDI trop ancien, à jour, pris par un autre instrument, absent", said)
    y.publish()
    check(set(json.loads(read(y.STATE))) >= {"t", "v", "prog", "names", "pads", "events", "sounds", "run", "rec", "seq", "hit", "engine", "hint", "kbd", "cc"}, "état publié pour la console")

    # page du plugin
    import http.client
    y.time.monotonic_ns = real
    ap.web_guard = lambda h: True
    srv = ap.web_server(0, y.Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)

    def req(meth, path, body=None, head=None):
        c.request(meth, path, body, head or {})
        r = c.getresponse()
        d = r.read()
        return r.status, d
    st, d = req("GET", "/")
    check(st == 200 and b"function Mpc" in d and b".mp-case" in d and b"/* panneau" not in d, "page : façade comprise")
    ok, u = {"X-SAMPLER": "1"}, "/api/sampler"
    codes = [req("POST", u, '{"set":{"tempo":77}}', ok)[0], req("POST", u, '{"set":{"tempo":78}}')[0], req("POST", u, "{", ok)[0], req("POST", u, '{"prog":99}', ok)[0],
             req("POST", u, '{"set":{"tempo":1' + "0" * 400 + "}}", ok)[0], req("POST", u, "[" * 4000, ok)[0], req("POST", u, " " * 5000, ok)[0], req("GET", "/api/x")[0], req("GET", u)[0]]
    check(codes == [200, 403, 400, 400, 400, 400, 400, 404, 200] and y.V["tempo"] == 77, "page : réglage reçu ; sans en-tête, abîmé ou trop long : refusé", codes)
    a = json.loads(req("GET", u)[1])
    light, late = json.loads(req("GET", f"{u}?rev={a['rev']}")[1]), json.loads(req("POST", f"{u}?rev={a['rev']}", '{"pad":[0,{"vol":33}]}', ok)[1])
    check("pads" in a and "pads" not in light and late["pads"][0][1] == 33 and late["rev"] > a["rev"], "pads et séquence renvoyés seulement s'ils ont changé")
    srv.shutdown()

    # messages reçus par la prise : aucun n'arrête le fil qui les lit (fausse prise : l'essai passe aussi sous Windows)
    class Fil:
        AF_UNIX = SOCK_DGRAM = 0
        todo = [b'j{"set":{"level":1' + b"0" * 400 + b"}}", b'j{"hit":[0,1' + b"0" * 400 + b"]}", b"j" + b"[" * 4000, b"j{\xff", b"m\x90", b"panne", b'j{"set":{"tempo":37}}']

        def socket(self, *a):
            return self

        def bind(self, path):
            open(path, "w").close()

        def recv(self, n):
            if not self.todo:
                y.ap.stopping.set()
                raise OSError("fini")
            return self.todo.pop(0)
    real, on, one = y.socket, y.ap.stopping, y.datagram

    def datagram(b):
        if b == b"panne":
            raise ZeroDivisionError("défaut imprévu")
        one(b)
    y.socket, y.ap.stopping, y.datagram = Fil(), threading.Event(), datagram
    try:
        y.listener()
        died = ""
    except Exception as e:
        died = repr(e)
    y.socket, y.ap.stopping, y.datagram = real, on, one
    os.unlink(y.SOCK)
    check(not died and y.V["tempo"] == 37 and not Fil.todo, "prise locale : nombre démesuré, message abîmé, défaut imprévu : le suivant passe quand même", died)
    socket = __import__("socket")
    if hasattr(socket, "AF_UNIX"):                                             # la vraie prise, comme sur le Pi
        threading.Thread(target=y.listener, daemon=True).start()
        time.sleep(.3)
        k, n = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM), block()["nhit"]
        for x in (b"m\x99\x24\x64", b"jcass\xc3\xa9", b"", b"x", b'j{"prog": 99}', b'j{"hit": [0, Infinity]}', b'j{"prog": 8}'):
            k.sendto(x, y.SOCK)
        time.sleep(.3)
        check(block()["nhit"] == n + 1 and y.S["prog"] == 8, "prise locale : frappe et commande reçues, messages abîmés ignorés")
    else:
        print("info  prise locale : Linux seulement")

    # contrôleur perdu pendant une note tenue ; arrêt du plugin
    class Faux:                                                                # le module os, avec un contrôleur qui répond « todo »
        O_NONBLOCK = 0

        def __init__(self, *todo):
            self.todo = list(todo)

        def __getattr__(self, k):
            return getattr(os, k)

        def open(self, *a):
            return 99

        def close(self, fd):
            pass

        def read(self, fd, n):
            if self.todo:
                return self.todo.pop(0)
            raise BlockingIOError

    def lost(plugin, *todo):
        """Le lecteur, une seconde par tour : ce que dit le plugin MIDI à chacun, puis l'arrêt. Rend les pads encore enfoncés."""
        stop, plugin = threading.Event(), list(plugin)

        def said():
            if len(plugin) == 1:
                stop.set()
            return plugin.pop(0)
        keep = y.os, y.select, y.devices, y.midi_plugin, y.ap.stopping, time.monotonic
        sec[0] = keep[5]() + 100
        y.command({"hit": [0, 100]})                                           # un doigt sur la page, pendant ce temps
        y.os, y.select, y.devices, y.midi_plugin, y.ap.stopping = Faux(*todo), type("S", (), {"select": lambda r, *a: (r, [], [])}), lambda: [("x", "MPK")], said, stop
        y.S["fwd"], y.OTHERS = None, {}
        time.monotonic = lambda: sec.__setitem__(0, sec[0] + 1) or sec[0]
        try:
            y.reader()
        finally:
            y.os, y.select, y.devices, y.midi_plugin, y.ap.stopping, time.monotonic = keep
        left = sorted(y.DOWN)
        y.hit(0, 0); y.let_go()
        return left

    y.command({"run": 0}); y.DOWN.clear()
    note, n = b"\x99\x3b\x64", block()["nhit"]                                 # pad 23
    check(lost([None] * 2, note) == [0, 23] and block()["nhit"] == n + 4, "contrôleur branché : la note reste tenue")
    n = block()["nhit"]
    check(lost([None] * 4, note, b"") == [0] and block()["nhit"] == n + 4, "contrôleur débranché : ses notes sont relâchées, pas celles de la page")
    check(lost([None, None, {"connected": True}], note) == [0], "contrôleur laissé au plugin MIDI : de même")
    y.datagram(b"m" + note)
    check(lost([{"connected": True}] * 2) == [0, 23], "note transmise par le plugin MIDI : tenue")
    y.datagram(b"m" + note)
    check(lost([{"connected": True}, {"connected": False}]) == [0], "son contrôleur débranché : relâchée")
    y.datagram(b"m" + note)
    check(lost([{"connected": True}, None]) == [0], "plugin MIDI arrêté : relâchée")
    y.datagram(b"m" + note)
    check(lost([{"connected": False}] * 3) == [0, 23], "note jouée à distance, sans contrôleur : tenue")

    y.SOUNDS["id"] = 5
    y.ENGINE.write(); a = block()["bank"]
    y.ap.stopping, y.serve, y.listener = threading.Event(), lambda: None, lambda: None
    y.ap.stopping.set()
    y.hit(23, 100)
    y.main()
    t = threading.Thread(target=y.prepare)                                     # la fabrication finit après l'arrêt
    t.start(); t.join()
    y.ENGINE.write()
    b = block()
    check(a == 5 and b["bank"] == 0 and b["run"] == 0 and not y.DOWN, "arrêt du plugin : tout est relâché, la mémoire de la banque aussi", b["bank"])
    sys.stdout.flush()
    os._exit(bool(FAILS))


def main():
    if sys.argv[1:2] == ["--kit"]:
        sys.path.insert(0, os.path.join(ROOT, "plugins", "sampler"))
        sys.dont_write_bytecode = True
        import kit
        with open(sys.argv[2], "wb") as f:
            f.write(kit.build()[0])
        return
    # bornes et valeurs de départ : main.py, façade, moteur
    src, js, h = (read(ROOT, "plugins", "sampler", n) for n in ("main.py", "panneau.js", "sampler.h"))
    py = {}
    for name in ("PARAMS", "PAD"):
        exec("py.update(" + re.search(rf"^{name} = (\{{.*?\}})\n(?=[A-Z#])", src, re.S | re.M)[1] + ")", {"py": py, "FRAMES": 4 << 20})
    ui = {k: tuple(map(float, v)) for k, *v in re.findall(r'\b(\w+): \["[^"]*", "[^"]*", ([-\d.]+), ([-\d.]+), ([\d.]+), ([-\d.]+)', js)}
    want = {k: tuple(map(float, v)) for k, v in py.items()}
    check(ui == want and len(want) == 14, "bornes, pas et valeurs de départ : main.py et panneau.js", [k for k in want if ui.get(k) != want[k]])
    c = {k: int(v, 16) if v.startswith("0x") else float(v) for k, v in re.findall(r"#define SMP_(\w+) +(0x[0-9A-F]+|[\d.]+)[uf]*\b", h)}
    consts = {k: int(re.search(rf"\b{k}\b[^=\n]*= .*?(0x[0-9A-F]+)", src)[1], 16) for k in ("MAGIC", "SONG_MAGIC")}
    check((c["TEMPO_LO"], c["TEMPO_HI"], c["PADS"], c["EVENTS"], c["TICKS"] * 16, c["LEN_MAX"]) == (*want["tempo"][:2], 64, 512, 384, 1536), "bornes : main.py et sampler.h", c)
    check(consts["SONG_MAGIC"] == c["SONG_MAGIC"] and 'FMT, MAGIC = "<IIqqIIIIIII16IffI", 0x31504D53' in src and c["MAGIC"] == 0x31504D53, "versions des blocs : main.py et sampler.h")
    # textes de la page : chacun traduit
    lang = {x: json.loads(read(ROOT, "plugins", "sampler", "lang", x + ".json")) for x in ("en", "de")}
    check(lang["en"].keys() == lang["de"].keys(), "anglais et allemand : les mêmes textes", sorted(lang["en"].keys() ^ lang["de"].keys())[:5])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        runs = []
        for h in ("tx", "rx"):                                                # les deux versions en même temps
            tree, run = os.path.join(tmp, h), os.path.join(tmp, h + "-run")
            subprocess.run([sys.executable, os.path.join(ROOT, "tools", "apx.py"), "generer", h, tree], check=True, stdout=subprocess.DEVNULL)
            os.makedirs(run)
            env = {**os.environ, "STATE_DIRECTORY": os.path.join(run, "state"), "RUNTIME_DIRECTORY": os.path.join(run, "run"), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            runs.append((h, subprocess.Popen([sys.executable, os.path.abspath(__file__), "--dedans", tree, run], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")))
        for h, p in runs:
            print(f"--- AudioPi{h.capitalize()}\n{p.communicate(timeout=180)[0]}", end="")
            check(p.returncode == 0, f"version AudioPi{h.capitalize()}")
    print("Sampler :", "tout est bon" if not FAILS else f"{FAILS} échec(s)")
    sys.exit(bool(FAILS))


if __name__ == "__main__":
    child(*sys.argv[2:4]) if sys.argv[1:2] == ["--dedans"] else main()
