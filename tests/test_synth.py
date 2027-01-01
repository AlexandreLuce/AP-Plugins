#!/usr/bin/env python3
"""Essai du plugin Synthé et de sa liaison avec le plugin MIDI, sans Pi : clavier (priorité, jeu lié, pédale, molettes),
réglages et préréglages, commandes de la page, bloc lu par le moteur, bornes communes aux trois endroits qui les écrivent
(main.py, panneau.js, synth.h) et aux fonctions du plugin MIDI. Sous Linux, aussi : messages échangés par la prise locale.

    python3 tests/test_synth.py                    les deux versions générées (AudioPiTx, AudioPiRx)
    python3 tests/test_synth.py DEPOT…             en plus : façade et synth.h de ces dépôts identiques à la source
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
    """Dans un programme à part : une version générée, ses deux plugins chargés."""
    import importlib.util, threading
    sys.path[:0] = [os.path.join(tree, "sdk"), os.path.join(tree, "midi"), os.path.join(tree, "synth")]

    def load(pid):
        s = importlib.util.spec_from_file_location(pid, os.path.join(tree, pid, "main.py"))
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
        return m
    y = load("synth")
    ap = y.ap
    y.load()
    check(y.S["preset"] == 1 and y.CC["cut"] == 70, "premier démarrage : préréglage 1, boutons du MPK mini")

    def block():
        with open(y.VOICE if os.path.exists(y.VOICE) else y.VOICE + ".tmp", "rb") as f:
            d = f.read()
        v = struct.unpack("<IIqIIffff32fII", d)
        assert len(d) == 176 and v[-1] == zlib.crc32(d[:172])
        return dict(zip(("magic", "seq", "beat", "trig", "gate", "note", "vel", "bend", "mod"), v)) | {"p": v[9:41]}
    y.VOICE_OUT.write()
    b = block()
    check(b["magic"] == 0x31595341 and b["gate"] == 0 and abs(b["beat"] - time.monotonic_ns()) < 2e9, "bloc du moteur : version, repos, heure")
    check(all(abs(a - y.V[k]) < 1e-3 * max(1, abs(a)) for k, a in zip(y.ENGINE, b["p"])), "bloc du moteur : les 32 réglages, dans l'ordre")

    m = lambda *a: y.midi(a)                                                   # noqa: E731
    m(0x90, 0, 60, 100)
    a = block()
    m(0x90, 0, 64, 100)
    c = block()
    check(a["gate"] == 1 and a["note"] == 60 and a["trig"] == b["trig"] + 1 and c["note"] == 64 and c["trig"] == a["trig"],
          "touches : départ, puis jeu lié sans relancer les enveloppes")
    m(0x80, 0, 64, 0)
    a = block()
    m(0x90, 0, 60, 0)
    check(a["gate"] == 1 and a["note"] == 60 and block()["gate"] == 0, "touches : retour à la touche encore tenue, puis silence (vélocité 0)")
    y.command({"set": {"trig": 1, "prio": 1}})
    m(0x90, 0, 50, 90)
    t = block()["trig"]
    m(0x90, 0, 57, 90)
    a = block()
    m(0x90, 0, 45, 90)
    check(a["note"] == 50 and a["trig"] == t and block()["note"] == 45 and block()["trig"] == t + 1, "priorité à la note grave, enveloppes relancées")
    m(0xB0, 0, 123, 0)
    check(block()["gate"] == 0 and not y.STACK, "tout relâcher (CC 123)")
    y.command({"set": {"trig": 0, "prio": 0}})
    m(0xB0, 0, 64, 127); m(0x90, 0, 60, 90); m(0x80, 0, 60, 0)
    a = block()
    m(0x90, 0, 62, 90); m(0x80, 0, 62, 0)
    c = block()
    m(0xB0, 0, 64, 0)
    check(a["gate"] == 1 and c["gate"] == 1 and c["note"] == 62 and block()["gate"] == 0 and not y.STACK, "pédale : la dernière note sonne jusqu'à son relâchement")
    m(0xE0, 0, 127, 127); m(0xB0, 0, 1, 127)
    a = block()
    m(0xE0, 0, 0, 64); m(0xB0, 0, 1, 0)
    check(abs(a["bend"] - y.V["bend"]) < 1e-6 and a["mod"] == 1 and block()["bend"] == 0, "molettes : hauteur à fond, modulation, retour au milieu")
    m(0x90, 9, 40, 100)
    check(block()["gate"] == 0, "canal 10 (pads) : pas une touche")
    m(0xB0, 2, 70, 127); a = y.V["cut"]; m(0xB0, 2, 70, 0)
    check(a == 18000 and y.V["cut"] == 20 and y.S["preset"] == 0, "bouton du contrôleur : coupure d'un bout à l'autre, réglage modifié")
    y.command({"learn": "drive"}); m(0xB0, 0, 21, 5); m(0xB0, 0, 21, 127)
    check(y.CC["drive"] == 21 and y.V["drive"] == 100 and y.S["learn"] is None, "apprentissage d'un bouton")
    y.command({"cc": {"drive": None}})
    check("drive" not in y.CC, "association retirée")
    out = [e for x in ([0x90, 60], [0xF8, 100, 62], [90, 0xF0, 1, 2, 0xF7, 63, 3], [0x80, 60, 0]) for e in PARSER.feed(x)] if (PARSER := y.Parser()) else []
    check(out == [(0x90, 0, 60, 100), (0x90, 0, 62, 90), (0x80, 0, 60, 0)], "flux MIDI : statut courant, horloge intercalée, SysEx sauté", out)

    # messages reçus par la prise : aucun n'arrête le fil qui les lit (fausse prise : l'essai passe aussi sous Windows)
    class Fil:
        AF_UNIX = SOCK_DGRAM = 0
        todo = [b'j{"set":{"level":1' + b"0" * 400 + b"}}", b'j{"keys":[40],"id":"a","vel":1' + b"0" * 400 + b"}", b"j" + b"[" * 4000, b"j{\xff", b"m\x90", b"panne", b'j{"set":{"res":37}}']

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
    check(not died and y.V["res"] == 37 and not Fil.todo, "prise locale : nombre démesuré, message abîmé, défaut imprévu : le suivant passe quand même", died)

    y.command({"keys": [60, 67], "id": "page1", "vel": .5})
    a = block()
    y.command({"keys": [60], "id": "page1"})
    c = block()
    y.WEB["page1"] = (time.monotonic() - 1, y.WEB["page1"][1])
    th = threading.Thread(target=y.beat, daemon=True); th.start()
    time.sleep(.8)
    check(a["note"] == 67 and c["note"] == 60 and block()["gate"] == 0 and not y.WEB, "touches de la page : liste entière, relâchées si la page disparaît")
    n0 = len(y.PRESETS)
    y.command({"set": {"cut": 777.7, "res": 1000}}); y.command({"save": 3, "name": "Essai"}); y.command({"preset": 1}); y.command({"preset": 3})
    check(y.V["cut"] == 777.7 and y.V["res"] == 100 and y.S["preset"] == 3 and y.PRESETS[2]["name"] == "Essai" and n0 == 8, "préréglage enregistré puis rappelé, valeur bornée")
    level = y.V["level"]
    y.command({"step": 1}); a = y.S["preset"]; y.command({"step": -1}); y.command({"step": -1})
    check(a == 4 and y.S["preset"] == 2 and y.V["level"] == level, "préréglage suivant, précédent ; le niveau reste")
    y.command({"preset": 8}); y.command({"step": 1})
    check(y.S["preset"] == 1, "après le dernier préréglage : le premier")
    bad = [{"set": {"cut": "x"}}, {"set": {"cut": float("nan")}}, {"set": {"cut": 10 ** 400}}, {"set": {"cut": -10 ** 400}}, {"keys": [60], "id": "a", "vel": 10 ** 400}, {"keys": [60], "id": "a", "vel": float("inf")}, {"set": {"cut": True}}, {"set": {"inconnu": 1}}, {"set": 3}, {"preset": 9}, {"preset": "1"}, {"save": 0},
           {"keys": [128], "id": "a"}, {"keys": [60]}, {"keys": [60], "id": "midi"}, {"keys": list(range(17)), "id": "a"}, {"bend": "x"}, {"bend": 10 ** 400}, {"learn": "x"},
           {"cc": {"cut": 200}}, [1], "x", None]
    kept = json.dumps(y.V)
    refused = 0
    for x in bad:
        try:
            y.command(x)
        except ValueError:
            refused += 1
    check(refused == len(bad) and json.dumps(y.V) == kept, "commandes mal faites : refusées, rien ne change", f"{refused}/{len(bad)}")
    y.save()
    st = os.stat(y.SAVE_FILE).st_mtime_ns
    time.sleep(.02)
    y.save()
    v = dict(y.V)
    y.V.update(y.DEFAULT); y.PRESETS.clear(); y.load()
    check(os.stat(y.SAVE_FILE).st_mtime_ns == st and y.V == v and y.PRESETS[2]["name"] == "Essai", "état gardé d'un démarrage à l'autre ; rien d'écrit s'il n'a pas changé")
    for txt in ('{"v": {"cut": "x"}, "presets": 3}', '{"v": {}, "cc": {"cut": 1e999}}', '{"v": {"cut": 1' + "0" * 400 + "}}", "[" * 100000):
        with open(y.SAVE_FILE, "w") as f:
            f.write(txt)
        y.PRESETS.clear(); y.load()
        check(len(y.PRESETS) == 8 and y.CC, f"fichier abîmé : le plugin démarre quand même ({txt[:24]})")

    # enregistrements en même temps, puis impossible, puis de nouveau possible
    logs, y.ap.log = [], lambda *a: logs.append(a)
    th = [threading.Thread(target=lambda i=i: [(y.V.update(res=(i * 20 + k) % 100), y.save()) for k in range(20)]) for i in range(4)]
    [t.start() for t in th]; [t.join() for t in th]
    good = json.loads(read(y.SAVE_FILE))["v"] == y.V or (y.save(), json.loads(read(y.SAVE_FILE))["v"] == y.V)[1]
    check(good and not logs and not y.S["error"], "quatre enregistrements en même temps : aucun raté", logs[:2])
    dest, y.SAVE_FILE = y.SAVE_FILE, os.path.join(y.SAVE_FILE + ".absent", "x")
    y.save()
    a, y.SAVE_FILE = y.S["error"], dest
    y.save()
    b = y.S["error"]
    y.UNSAVED[0], y.S["error"] = "vieille", "autre"
    y.save()
    check("non enregistrés" in a and b == "" and y.S["error"] == "autre", "enregistrement raté : dit, puis effacé dès qu'il réussit ; une autre erreur reste", (a, b, y.S["error"]))
    y.S["error"] = ""
    y.command({"factory": 1})
    check([p["name"] for p in y.PRESETS] == [n for n, _ in y.FACTORY] and all(y.clean(k, x) == x for _, p in y.FACTORY for k, x in p.items()), "préréglages d'usine : au complet, valeurs dans les bornes")

    # moteur et clavier annoncés
    said = []
    for lv in (None, {}, {"synth": 0, "stall": 1}, {"synth": 0, "zones": [{"eq": 0}]}, {"synth": 0}, {"synth": 1, "zones": [{"eq": 0}, {"eq": 1}]}):
        ap.level = lambda lv=lv: lv
        said.append(y.engine()[0])
    # récepteur : « stall » dit seulement qu'aucune source ne joue, le synthé s'entend
    check(said == ["off", "old", "stall" if ap.__name__ == "audiopitx_plugin" else "ok", "zones", "ok", "ok"], "moteur arrêté, trop ancien, sans horloge, sans zone, prêt", said)
    h, said = int(re.search(r"SYN_MAGIC\s+0x(\w+)u", read(ROOT, "plugins", "synth", "synth.h"))[1], 16), []
    for p in ({"synth": h}, {"synth": h - (1 << 24)}, {"synth": h + (1 << 24)}, {"synth": "x"}, 3, {}):
        ap.level = lambda p=p: {"synth": 0, "proto": p}
        said.append(y.engine()[0])
    check(said == ["ok", "old", "plugin", "ok", "ok", "ok"], "bloc d'une autre version que celle du moteur : lequel mettre à jour", said)
    y.S["fwd"] = {}
    a = y.keyboard()
    y.S["fwd"] = {"synth": True, "connected": True}
    check(not a[1] and "Mettre à jour" in a[0] and y.keyboard()[1], "clavier : plugin MIDI trop ancien, puis à jour")
    y.S["fwd"] = None
    y.publish()
    check(set(json.loads(read(y.STATE))) >= {"t", "v", "preset", "names", "note", "keys", "engine", "hint", "kbd", "cc"}, "état publié pour la console")

    # page du plugin
    import http.client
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
    check(st == 200 and b"function Moog" in d and b".mg-case" in d and b"/* panneau" not in d, "page : façade comprise")
    ok = {"X-Synth": "1"}
    codes = [req("POST", "/api/synth", '{"set":{"res":12}}', ok)[0], req("POST", "/api/synth", '{"set":{"res":13}}')[0], req("POST", "/api/synth", "{", ok)[0],
             req("POST", "/api/synth", '{"preset":99}', ok)[0], req("POST", "/api/synth", "[" * 4000, ok)[0], req("POST", "/api/synth", " " * 5000, ok)[0], req("POST", "/api/synth", '{"set":{"res":1' + "0" * 400 + "}}", ok)[0], req("GET", "/api/x")[0], req("GET", "/api/synth")[0]]
    check(codes == [200, 403, 400, 400, 400, 400, 400, 404, 200] and y.V["res"] == 12, "page : réglage reçu ; sans en-tête, abîmé ou trop long : refusé", codes)
    srv.shutdown()

    # plugin MIDI : ce qu'il transmet, et mêmes bornes
    d = load("midi")
    d.load_map()
    fn = {k: f for k, f in d.FUNCS.items() if k.startswith("syn_") and f["kind"] == "knob"}
    check(len(fn) == 11 and all((f["lo"], f["hi"]) == y.PARAMS[k[4:]][:2] for k, f in fn.items()), "plugin MIDI : mêmes bornes que le synthé")
    check(all(abs(d.to_pos(f, d.to_value(f, .4)) - .4) < .02 for f in fn.values()), "plugin MIDI : position et valeur d'un bouton, aller et retour")
    sent, full = [], [True]

    class Sock:                                                                # prise locale dont la file est pleine une fois
        def sendto(self, x, to):
            if full.pop() if full else False:
                raise BlockingIOError
            sent.append(bytes(x))
    x = d.INSTR["synth"]
    x.sock = Sock()
    a = x.send(b"m\x80\x3c\x00"), x.send(b"m\x90\x3e\x40"), x.send(b"m\x80\x3e\x00")
    check(a == (False, True, True) and sent == [b"m\xb0\x7b\x00", b"m\x90\x3e\x40", b"m\x80\x3e\x00"], "plugin MIDI : message perdu : tout relâché avant le suivant", sent)
    x.sock = None
    sent.clear()
    x.on = lambda: True
    x.send = lambda b: sent.append(bytes(b)) or True
    d.eq_read = lambda: {"gain": 0.0}
    seen = dict(d.SEEN)
    for ev in ((0x90, 0, 60, 100), (0x80, 0, 60, 64), (0x90, 9, 36, 100), (0x90, 9, 36, 0), (0xE0, 0, 0, 64), (0xB0, 0, 1, 50), (0xB0, 0, 70, 64), ("cc14", 0, 1, 6400), (0xB0, 0, 64, 127), (0xB0, 0, 20, 3)):
        d.handle(ev)
    check(sent == [b"m\x90\x3c\x64", b"m\x80\x3c\x40", b"m\xe0\x00\x40", b"m\xb0\x01\x32", b"m\xb0\x01\x32", b"m\xb0\x40\x7f"],
          "plugin MIDI : clavier, molettes et pédale transmis ; pads et boutons gardés", sent)
    check(set(d.SEEN) - set(seen) <= {("note", 9, 36), ("cc", 0, 70), ("cc", 0, 20)}, "plugin MIDI : les touches n'encombrent pas les commandes à associer")
    e = d.entry()
    e["mapping"] = [x for x in e["mapping"] if d.mkey(x) != ("cc", 0, 70)] + [{"fn": "syn_cut", "type": "cc", "ch": 0, "num": 70, "mode": "abs"},
                                                                            {"fn": "syn_next", "type": "note", "ch": 9, "num": 36}]
    d.rebuild()
    d.CC_STATE.clear(); d.PENDING.clear(); sent.clear()
    d.handle((0xB0, 0, 70, 127)); d.handle((0x90, 9, 36, 100))
    check([json.loads(x[1:]) for x in sent] == [{"set": {"cut": 18000}}, {"step": 1}] and not d.PENDING, "plugin MIDI : bouton et pad associés au synthé", sent)
    d.S["learn"] = "syn_next"
    d.handle((0x90, 0, 61, 100))
    check(d.find(("note", 0, 61), d.MIDX)["fn"] == "syn_next", "plugin MIDI : une touche peut encore être apprise")

    if hasattr(__import__("socket"), "AF_UNIX"):                               # la vraie prise, comme sur le Pi
        threading.Thread(target=y.listener, daemon=True).start()
        time.sleep(.3)
        d2 = load("midi")
        x = d2.INSTR["synth"]
        x.run = ap.RUN_DIR
        got = x.on() and x.send(b"m\x90\x40\x64")
        time.sleep(.2)
        a = block()
        x.set({"syn_cut": 1234})
        x.send(b"m\xb0\x7b\x00"); x.send(b"jcass\xc3\xa9"); x.send(b'j{"preset": 5}')
        time.sleep(.3)
        y.publish()
        x.set_t = x.t = 0
        check(got and a["gate"] == 1 and a["note"] == 64 and block()["gate"] == 0 and y.S["preset"] == 5 and x.now()["syn_cut"] == y.V["cut"],
              "prise locale : touches et réglages reçus, message abîmé ignoré, état relu")
    else:
        print("info  prise locale : Linux seulement")
    os._exit(bool(FAILS))


def main():
    # bornes et valeurs de départ : main.py, façade, moteur
    src, js, h = read(ROOT, "plugins", "synth", "main.py"), read(ROOT, "plugins", "synth", "panneau.js"), read(ROOT, "plugins", "synth", "synth.h")
    py = {}
    exec("py.update(" + re.search(r"^PARAMS = (\{.*?^\})", src, re.S | re.M)[1] + ")", {"py": py})
    ui = {k: (float(a), float(b), c, float(s), float(d)) for k, a, b, c, s, d in
          re.findall(r'^  (\w+): \["[^"]*", "[^"]*", ([-\d.]+), ([-\d.]+), "(\w+)", ([\d.]+), "[^"]*", ([-\d.]+)\]', js, re.M)}
    check(ui == {k: tuple(map(lambda x: x if isinstance(x, str) else float(x), v)) for k, v in py.items()}, "bornes, courbes, pas et valeurs de départ : main.py et panneau.js",
          [k for k in py if ui.get(k) != tuple(x if isinstance(x, str) else float(x) for x in py[k])])
    lim = [[float(x.strip().rstrip("f")) for x in re.search(rf"SYN_{w}\[SYP_N\] = \{{(.*?)\}}", h, re.S)[1].split(",")] for w in ("LO", "HI")]
    check(lim == [[float(v[i]) for v in list(py.values())[:32]] for i in (0, 1)], "bornes : main.py et synth.h")
    for repo in sys.argv[1:]:
        tx = os.path.exists(os.path.join(repo, "web", "audiopitx_web.py"))
        page = read(repo, "web", "page", "synthe-panneau.js") + read(repo, "web", "page", "synthe-panneau.css") if os.path.exists(os.path.join(repo, "web", "page")) else read(repo, "web", "index.html")
        same = read(repo, "plugins", "synth", "synth.h") == h.replace("AudioPiXx", "AudioPiTx" if tx else "AudioPiRx").replace("audiopixx", "audiopitx" if tx else "audiopirx")
        check(js in page and read(ROOT, "plugins", "synth", "panneau.css") in page and same, f"{os.path.basename(os.path.abspath(repo))} : façade de la console et synth.h identiques à la source")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for h in ("tx", "rx"):
            tree, run = os.path.join(tmp, h), os.path.join(tmp, h + "-run")
            subprocess.run([sys.executable, os.path.join(ROOT, "tools", "apx.py"), "generer", h, tree], check=True, stdout=subprocess.DEVNULL)
            os.makedirs(run)
            print(f"--- AudioPi{h.capitalize()}")
            env = {**os.environ, "STATE_DIRECTORY": os.path.join(run, "state"), "RUNTIME_DIRECTORY": os.path.join(run, "run"), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            check(subprocess.run([sys.executable, os.path.abspath(__file__), "--dedans", tree, run], env=env, timeout=60).returncode == 0, f"version AudioPi{h.capitalize()}")
    print("Synthé :", "tout est bon" if not FAILS else f"{FAILS} échec(s)")
    sys.exit(bool(FAILS))


if __name__ == "__main__":
    child(*sys.argv[2:4]) if sys.argv[1:2] == ["--dedans"] else main()
