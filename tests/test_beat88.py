#!/usr/bin/env python3
"""Essai du plugin Boîte à rythmes Beat88, sans Pi : programmes, motifs, repères d'horloge donnés au moteur, enregistrement au
vol, notes et Program Change MIDI, commandes de la page, bloc lu par le moteur, bornes communes aux trois endroits qui les
écrivent (main.py, panneau.js, beat88.h). Sous Linux, aussi : messages reçus par la prise locale.

    python3 tests/test_beat88.py                    les deux versions générées (AudioPiTx, AudioPiRx)
    python3 tests/test_beat88.py DEPOT…             en plus : façade et beat88.h de ces dépôts identiques à la source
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
    sys.path[:0] = [os.path.join(tree, "sdk"), os.path.join(tree, "beat88")]
    s = importlib.util.spec_from_file_location("beat88", os.path.join(tree, "beat88", "main.py"))
    y = importlib.util.module_from_spec(s)
    s.loader.exec_module(y)
    ap, clock = y.ap, [10_000_000_000]
    y.time.monotonic_ns, real = (lambda: clock[0]), time.monotonic_ns           # l'horloge avance à la main
    y.load()
    check(len(json.load(open(os.path.join(os.path.dirname(y.__file__), "plugin.json"), encoding="utf-8"))["actions"]) <= 32, "trente-deux boutons au plus : les projets refusent le plugin sinon")
    check(y.S["prog"] == 1 and y.PROGS[0]["name"] == "Electro" and len(y.PROGS) == 16 and y.CC["bdd"] == 70, "premier démarrage : programme 1, seize programmes")

    def block():
        with open(y.VOICE if os.path.exists(y.VOICE) else y.VOICE + ".tmp", "rb") as f:
            d = f.read()
        v = struct.unpack("<IIqq35I46fI", d)
        assert len(d) == 352 and v[-1] == zlib.crc32(d[:348])
        return dict(zip(("magic", "seq", "beat", "start", "run", "pas", "pat", "pat0", "bar", "parts", "div"), v)) | {
            "mask": v[11:23], "trig": v[23:39], "vel": v[39:55], "tempo": v[55], "p": v[56:85]}

    def refused(*l):
        n = 0
        for x in l:
            try:
                y.command(x)
            except ValueError:
                n += 1
        return n == len(l), f"{n}/{len(l)}"
    y.VOICE_OUT.write()
    b = block()
    check(b["magic"] == 0x31385254 and b["run"] == 0 and b["beat"] == clock[0] and list(b["mask"]) == y.PROGS[0]["steps"][0], "bloc du moteur : version, repos, motif A")
    check(all(abs(a - y.V[k]) < 1e-3 for k, a in zip(y.ENGINE, b["p"])) and b["tempo"] == y.V["tempo"], "bloc du moteur : les 29 réglages, dans l'ordre")

    # départ, tempo, programme, variation : les repères
    y.command({"set": {"tempo": 120}})
    y.command({"run": 1})
    a, t0 = block(), clock[0]
    check(a["run"] == 1 and a["start"] == t0 + 40_000_000 and a["pas"] == 0 and a["pat0"] == 0, "départ : repère 40 ms à l'avance")
    clock[0] += 1_010_000_000                                                                   # 0,97 s de jeu, et 40 ms : pas 8,08
    y.command({"set": {"tempo": 240}})
    c = block()
    check(c["pas"] == 9 and c["start"] == a["start"] + c["pas"] * 125_000_000 and c["pat"] == a["pat"] and c["tempo"] == 240,
          "tempo changé en jouant : repère au pas suivant", (c["pas"], c["start"] - a["start"]))
    y.command({"set": {"tempo": 60}})
    d = block()
    check((d["pas"], d["start"], d["tempo"]) == (c["pas"], c["start"], 60), "tempo changé de nouveau avant ce pas : même repère", d["pas"])
    clock[0] = d["start"] + 1_000_000                                                           # pas atteint ; un pas dure alors 250 ms
    y.command({"prog": 4})
    e = block()
    check(e["pas"] == 16 and e["pat0"] == 16 and e["pat"] != d["pat"] and e["start"] == d["start"] + (16 - d["pas"]) * 250_000_000 and e["tempo"] == 124,
          "programme changé en jouant : au début de la mesure suivante, avec son tempo", (e["pas"], e["tempo"]))
    check(y.state()["prog"] == 4 and y.state()["seq"]["prog"] == 1, "la page sait que le programme 1 joue encore")
    y.command({"prog": 5})
    check(block()["start"] == e["start"] and block()["pat"] != e["pat"], "autre programme avant la mesure : il prend la place, même instant")
    clock[0] = e["start"] + 1
    check(y.state()["seq"]["prog"] == 5 and y.state()["seq"]["x"] == 0, "mesure atteinte : le nouveau programme joue")
    y.command({"set": {"var": 2}})
    f = block()
    check(f["parts"] == 2 and f["pas"] == 32 and f["mask"][0] == y.PROGS[4]["steps"][0][0] | y.PROGS[4]["steps"][1][0] << 16, "variations A puis B : 32 pas, à la mesure suivante", f["pas"])
    y.SEQ.sync({"beat88": [1, y.SEQ.at(clock[0]) + .25, y.SEQ.shape["pat"], clock[0], 16]})
    check(y.SEQ.at(clock[0]) == 16.25 or abs(y.SEQ.at(clock[0]) - 16.25) < 1e-3, "position recalée sur le relevé du moteur")
    was = y.SEQ.ref
    for x in ([1, 900, y.SEQ.shape["pat"], clock[0], 16], [1, 17, 12345, clock[0], 16], [1, 17, 1, clock[0] + 10 ** 10, 0], [1, None, 1, 1, 1], "x", [1]):
        y.SEQ.sync({"beat88": x})
    check(y.SEQ.ref == was, "relevé périmé ou abîmé : ignoré")
    y.command({"run": -1})
    check(block()["run"] == 0 and y.state()["seq"] is None, "arrêt")
    n = block()["pat"]
    y.command({"set": {"var": 0}}); y.command({"prog": 14}); y.command({"set": {"keep": 1}}); y.command({"set": {"tempo": 99.5}}); y.command({"prog": 1})
    check(block()["bar"] == 16 and block()["pat"] != n and y.V["tempo"] == 99.5 and y.PROGS[0]["values"]["tempo"] == 60, "tempo gardé d'un programme à l'autre")
    y.command({"set": {"keep": 0}}); y.command({"prog": 14})
    check(block()["bar"] == 12 and block()["div"] == 3 and y.V["tempo"] == 96, "programme en triolets : 12 pas, trois par noire")
    y.command({"step": 1}); a = y.S["prog"]; y.command({"prog": 16}); y.command({"step": 1})
    check(a == 15 and y.S["prog"] == 1, "programme suivant ; après le dernier, le premier")

    # MIDI : notes et changements de programme
    m = lambda *x, **k: y.midi(x, **k)                                         # noqa: E731
    a = block()["trig"]
    m(0x90, 9, 36, 127); m(0x90, 9, 100, 64); m(0x90, 9, 115, 100); m(0x90, 0, 36, 100); m(0x90, 9, 36, 0); m(0x80, 9, 36, 0); m(0x90, 9, 20, 90)
    c = block()
    check([q - p for p, q in zip(a, c["trig"])] == [2] + [0] * 14 + [1] and abs(c["vel"][0] - 64 / 127) < 1e-6, "pads : canal 10, notes GM et programme du MPK ; relâchements et autres canaux ignorés")
    m(0xC0, 9, 6); a = y.S["prog"]; m(0xC0, 9, 40); m(0xC0, 3, 2)
    check(a == 7 and y.S["prog"] == 7, "Program Change : programme 7 ; numéro trop grand ou autre canal : ignoré")
    y.datagram(b"m\xc3\x02"); y.datagram(b"m\x90\x24\x40")
    check(y.S["prog"] == 3 and block()["trig"][0] == c["trig"][0] + 1, "transmis par le plugin MIDI : pris quel que soit le canal")
    m(0xB0, 2, 70, 127); a = y.V["bdd"]; m(0xB0, 2, 70, 0)
    check(a == 100 and y.V["bdd"] == 0 and y.PROGS[2]["values"]["bdd"] == 0, "bouton du contrôleur : déclin d'un bout à l'autre, gardé dans le programme")
    y.command({"learn": "cyd"}); m(0xB0, 0, 21, 127)
    check(y.CC["cyd"] == 21 and y.V["cyd"] == 100 and y.S["learn"] is None, "apprentissage d'un bouton")

    # enregistrement au vol
    y.command({"prog": 16}); y.command({"set": {"tempo": 120, "var": 0}})
    y.command({"rec": 1})
    t = block()["start"]
    clock[0] = t + 4 * 125_000_000 + 20_000_000                                                 # 20 ms après le pas 5
    m(0x90, 9, 38, 90)
    check(y.PROGS[15]["steps"][0][1] == 1 << 4, "enregistrement : frappe en retard, inscrite au pas le plus proche", bin(y.PROGS[15]["steps"][0][1]))
    clock[0] = t + 8 * 125_000_000 - 30_000_000                                                 # 30 ms avant le pas 9 : une conga, forte
    m(0x90, 9, 64, 127)
    a = y.PROGS[15]["steps"][0][2]
    time.sleep(.25)
    st = y.PROGS[15]["steps"][0]
    check(a == 0 and st[2] == 1 << 8 and st[11] == 1 << 8 and y.V["ltc"] == 1, "frappe en avance : inscrite une fois le pas passé ; conga et accent avec elle", (a, st))
    y.command({"run": 0})
    check(not y.S["rec"], "arrêt : l'enregistrement aussi")

    # motifs et programmes
    y.command({"row": [1, "cb", 0xAAAA]}); y.command({"set": {"var": 1}})
    check(block()["mask"][7] == 0xAAAA, "pas posés : variation B")
    y.command({"set": {"bar": 12}})
    check(block()["mask"][7] == 0xAAA and y.PROGS[15]["steps"][1][7] == 0xAAAA, "motif raccourci : les pas cachés restent")
    y.command({"copy": 2}); y.command({"clear": 1}); y.command({"prog": 2})
    check(y.PROGS[1]["steps"][1][7] == 0xAAAA and not any(y.PROGS[15]["steps"][1]) and y.V["bar"] == 12, "copie d'un programme, variation vidée")
    y.command({"name": "  Essai  "}); y.command({"dup": 1})
    check(y.PROGS[1]["name"] == "Essai" and y.PROGS[1]["steps"][0] == y.PROGS[1]["steps"][1], "nom, A copiée dans B")
    keep, sec = y.time.monotonic, [time.monotonic()]
    y.time.monotonic = lambda: sec[0]
    for _ in range(4):
        sec[0] += .5
        y.command({"tap": 1})
    y.time.monotonic = keep
    check(y.V["tempo"] == 120, "tap tempo : quatre appuis à 0,5 s", y.V["tempo"])
    kept = json.dumps([y.V, y.PROGS])
    ok = refused({"set": {"tempo": "x"}}, {"set": {"tempo": float("nan")}}, {"set": {"bdl": True}}, {"set": {"inconnu": 1}}, {"set": 3}, {"prog": 0}, {"prog": 17}, {"prog": "1"},
                 {"prog": True}, {"row": [0, "bd", 65536]}, {"row": [2, "bd", 1]}, {"row": [0, "xx", 1]}, {"row": [0, "bd"]}, {"row": 3}, {"hit": "xx"}, {"hit": "bd", "vel": "f"},
                 {"run": 2}, {"run": True}, {"rec": "x"}, {"copy": 17}, {"learn": "x"}, {"cc": {"bdl": 200}}, [1], "x", None,
                 *(c for n in (10 ** 400, -10 ** 400, float("inf")) for c in ({"set": {"tempo": n}}, {"hit": "bd", "vel": n}, {"prog": n}, {"copy": n}, {"row": [0, "bd", n]}, {"cc": {"bdl": n}})))
    check(ok[0] and json.dumps([y.V, y.PROGS]) == kept, "commandes mal faites : refusées, rien ne change", ok[1])
    y.command({"set": {"tempo": 9999, "div": 5, "level": -100}})
    check(y.V["tempo"] == 300 and y.V["div"] in y.DIVS and y.V["level"] == -60, "valeurs hors bornes : ramenées dedans")

    # état gardé
    y.save()
    st = os.stat(y.SAVE_FILE).st_mtime_ns
    time.sleep(.02)
    y.save()
    v, p = dict(y.V), json.dumps(y.PROGS)
    y.V.update(y.DEFAULT); y.PROGS.clear(); y.S["prog"] = 9; y.load()
    check(os.stat(y.SAVE_FILE).st_mtime_ns == st and y.V == v and json.dumps(y.PROGS) == p and y.S["prog"] == 2, "état gardé d'un démarrage à l'autre ; rien d'écrit s'il n'a pas changé")
    # enregistrements en même temps, puis impossible, puis de nouveau possible
    logs, y.ap.log = [], lambda *a: logs.append(a)
    th = [threading.Thread(target=lambda i=i: [(y.V.update(level=-(i * 10 + k) % 50 - 53), y.save()) for k in range(20)]) for i in range(4)]
    [t.start() for t in th]; [t.join() for t in th]
    y.save()
    check(json.loads(read(y.SAVE_FILE))["v"]["level"] == y.V["level"] and not logs and not y.S["error"], "quatre enregistrements en même temps : aucun raté", logs[:2])
    dest, y.SAVE_FILE = y.SAVE_FILE, os.path.join(y.SAVE_FILE + ".absent", "x")
    y.save()
    a, y.SAVE_FILE = y.S["error"], dest
    y.save()
    b, y.UNSAVED[0], y.S["error"] = y.S["error"], "vieille", "autre"
    y.save()
    check("non enregistrés" in a and b == "" and y.S["error"] == "autre", "enregistrement raté : dit, puis effacé dès qu'il réussit ; une autre erreur reste", (a, b, y.S["error"]))
    y.S["error"] = ""
    for bad in ('{"progs": 3}', '{"progs": [{"name": "x", "steps": [[1], [2]], "values": {}}], "v": {}, "prog": 1, "cc": {}}', "[", '{"v": {}, "prog": 99, "progs": [], "cc": {"bdl": 5}}',
                '{"progs": [], "v": {"level": Infinity}, "prog": 1, "cc": {}}', '{"progs": [], "v": {}, "prog": 1, "cc": {"bdl": Infinity}}', '{"progs": [], "v": {"level": 1' + "0" * 400 + '}, "prog": 1, "cc": {}}',
                '{"progs": [{"name": "x", "steps": [[Infinity], [2]], "values": {}}], "v": {}, "prog": 1, "cc": {}}', "[" * 9000):
        with open(y.SAVE_FILE, "w") as f:
            f.write(bad)
        y.PROGS.clear(); y.load(); y.VOICE_OUT.write()
        check(len(y.PROGS) == 16 and y.CC and 1 <= y.S["prog"] <= 16, "fichier abîmé : le plugin démarre quand même", bad[:30])
    y.command({"prog": 3}); y.command({"set": {"bdl": 1}}); y.command({"restore": 1})
    check(y.PROGS[2] == y.stock(3) and y.V["bdl"] == y.stock(3)["values"]["bdl"], "programme remis comme à l'usine")
    y.command({"factory": 1})
    check(y.PROGS == y.stock() and all(y.clean(k, x) == x for q in y.FACTORY for k, x in q["values"].items()) and all(0 <= z < 1 << q["values"]["bar"] for q in y.FACTORY for r in q["steps"] for z in r),
          "programmes d'usine : au complet, valeurs et pas dans les bornes")
    check(all(any(q["steps"][0]) and q["steps"][0] != q["steps"][1] for q in y.FACTORY[:15]), "programmes d'usine : A et B différentes, le dernier vide")

    # moteur et contrôleur annoncés
    said = [y.engine({"beat88": [], "proto": p})[0] for p in ({"beat88": y.VOICE_OUT.MAGIC}, {"beat88": y.VOICE_OUT.MAGIC - 1}, {"beat88": y.VOICE_OUT.MAGIC + 1}, {}, 3)]
    check(said == ["ok", "old", "plugin", "ok", "ok"], "moteur et plugin de versions différentes : dit lequel mettre à jour", said)
    said = [y.engine(lv)[0] for lv in (None, {}, {"beat88": [], "stall": 1}, {"beat88": [], "zones": [{"eq": 0}]}, {"beat88": []}, {"beat88": [], "zones": [{"eq": 0}, {"eq": 1}]})]
    check(said == ["off", "old", "stall" if ap.__name__ == "audiopitx_plugin" else "ok", "zones", "ok", "ok"], "moteur arrêté, trop ancien, sans horloge, sans zone, prêt", said)
    said = []
    for y.S["fwd"], y.S["busy"] in (({}, None), ({"beat88": True, "connected": True}, "le synthé"), (None, "le synthé"), (None, None)):
        said.append(y.pads())
    check([x[1] for x in said] == [False, True, False, False] and "Mettre à jour" in said[0][0] and "synthé" in said[2][0], "contrôleur : plugin MIDI trop ancien, à jour, pris par le synthé, absent", said)
    y.publish()
    check(set(json.loads(read(y.STATE))) >= {"t", "v", "prog", "names", "steps", "run", "rec", "seq", "hits", "engine", "hint", "kbd", "cc"}, "état publié pour la console")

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
    check(st == 200 and b"function Beat88" in d and b".t8-case" in d and b"/* panneau" not in d, "page : façade comprise")
    ok, u = {"X-Beat88": "1"}, "/api/beat88"
    codes = [req("POST", u, '{"set":{"bdl":12}}', ok)[0], req("POST", u, '{"set":{"bdl":13}}')[0], req("POST", u, "{", ok)[0], req("POST", u, '{"prog":99}', ok)[0],
             req("POST", u, '{"set":{"bdl":1' + "0" * 400 + "}}", ok)[0], req("POST", u, "[" * 4000, ok)[0], req("POST", u, " " * 5000, ok)[0], req("GET", "/api/x")[0], req("GET", u)[0]]
    check(codes == [200, 403, 400, 400, 400, 400, 400, 404, 200] and y.V["bdl"] == 12, "page : réglage reçu ; sans en-tête, abîmé ou trop long : refusé", codes)
    srv.shutdown()

    # messages reçus par la prise : aucun n'arrête le fil qui les lit (fausse prise : l'essai passe aussi sous Windows)
    class Fil:
        AF_UNIX = SOCK_DGRAM = 0
        todo = [b'j{"set":{"level":1' + b"0" * 400 + b"}}", b'j{"hit":"bd","vel":1' + b"0" * 400 + b"}", b"j" + b"[" * 4000, b"j{\xff", b"m\x90", b"panne", b'j{"set":{"bdl":37}}']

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
    check(not died and y.V["bdl"] == 37 and not Fil.todo, "prise locale : nombre démesuré, message abîmé, défaut imprévu : le suivant passe quand même", died)

    socket = __import__("socket")
    # plugin MIDI : mêmes bornes, chaque fonction est une commande acceptée
    s = importlib.util.spec_from_file_location("midi", os.path.join(tree, "midi", "main.py"))
    sys.path.insert(0, os.path.join(tree, "midi"))
    d = importlib.util.module_from_spec(s)
    s.loader.exec_module(d)
    fn = {k[3:]: f for k, f in d.FUNCS.items() if k.startswith("tr_") and f["kind"] == "knob"}
    check(len(fn) == 25 and all((f["lo"], f["hi"], f["step"]) == (*y.PARAMS[k][:2], y.PARAMS[k][3]) for k, f in fn.items()), "plugin MIDI : mêmes bornes que la boîte à rythmes")
    btn = [f["to"][1] for k, f in d.FUNCS.items() if k.startswith("tr_") and f["kind"] == "button"]
    for c in btn:
        y.command(json.loads(json.dumps(c)))
    y.command({"run": 0, "rec": 0})
    check(len(btn) == 37 and [c["hit"] for c in btn if "hit" in c] == list(y.SOUNDS), "plugin MIDI : chaque fonction de pad est acceptée, les sons dans l'ordre", len(btn))
    check([f"tr_hit_{y.NOTES[100 + i]}" for i in range(16)] == d.MPK_KINDS["acid"]["pads"], "programme Bass33 + Beat88 : les pads jouent le son de leur note")

    if hasattr(socket, "AF_UNIX"):                                             # la vraie prise, comme sur le Pi
        threading.Thread(target=y.listener, daemon=True).start()
        time.sleep(.3)
        k, n = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM), block()["trig"][0]
        for x in (b"m\x99\x24\x64", b"jcass\xc3\xa9", b"", b"x", b'j{"prog": 99}', b'j{"set": {"bdl": 1' + b"0" * 400 + b"}}", b'j{"hit": "bd", "vel": Infinity}', b'j{"prog": 8}'):
            k.sendto(x, y.SOCK)
        time.sleep(.3)
        check(block()["trig"][0] == n + 1 and y.S["prog"] == 8, "prise locale : frappe et commande reçues, messages abîmés ignorés")
    else:
        print("info  prise locale : Linux seulement")
    sys.stdout.flush()
    os._exit(bool(FAILS))


def main():
    # bornes et valeurs de départ : main.py, façade, moteur
    src, js, h = (read(ROOT, "plugins", "beat88", n) for n in ("main.py", "panneau.js", "beat88.h"))
    py = {}
    exec("py.update(" + re.search(r"^PARAMS = (\{.*?^\})", src, re.S | re.M)[1] + ")", {"py": py})
    ui = {k: tuple(map(float, v)) for k, *v in re.findall(r'\b(\w+): \["[^"]*", "[^"]*", ([-\d.]+), ([-\d.]+), ([\d.]+), "[^"]*", ([-\d.]+)', js)}
    want = {k: (float(a), float(b), float(s), float(d)) for k, (a, b, _, s, d) in py.items()}
    check(ui == want, "bornes, pas et valeurs de départ : main.py et panneau.js", [k for k in want if ui.get(k) != want[k]])
    lim = [[float(x.strip().rstrip("f")) for x in re.search(rf"TR8_{w}\[T8P_N\] = \{{(.*?)\}}", h, re.S)[1].split(",")] for w in ("LO", "HI")]
    check(lim == [[float(v[i]) for v in list(py.values())[:29]] for i in (0, 1)], "bornes : main.py et beat88.h")
    for repo in sys.argv[1:]:
        tx = os.path.exists(os.path.join(repo, "web", "audiopitx_web.py"))
        page = read(repo, "web", "page", "beat88-panneau.js") + read(repo, "web", "page", "beat88-panneau.css") if os.path.exists(os.path.join(repo, "web", "page")) else read(repo, "web", "index.html")
        same = read(repo, "plugins", "beat88", "beat88.h") == h.replace("AudioPiXx", "AudioPiTx" if tx else "AudioPiRx").replace("audiopixx", "audiopitx" if tx else "audiopirx")
        check(js in page and read(ROOT, "plugins", "beat88", "panneau.css") in page and same, f"{os.path.basename(os.path.abspath(repo))} : façade de la console et beat88.h identiques à la source")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for h in ("tx", "rx"):
            tree, run = os.path.join(tmp, h), os.path.join(tmp, h + "-run")
            subprocess.run([sys.executable, os.path.join(ROOT, "tools", "apx.py"), "generer", h, tree], check=True, stdout=subprocess.DEVNULL)
            os.makedirs(run)
            print(f"--- AudioPi{h.capitalize()}", flush=True)
            env = {**os.environ, "STATE_DIRECTORY": os.path.join(run, "state"), "RUNTIME_DIRECTORY": os.path.join(run, "run"), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            check(subprocess.run([sys.executable, os.path.abspath(__file__), "--dedans", tree, run], env=env, timeout=60).returncode == 0, f"version AudioPi{h.capitalize()}")
    print("Boîte à rythmes Beat88 :", "tout est bon" if not FAILS else f"{FAILS} échec(s)")
    sys.exit(bool(FAILS))


if __name__ == "__main__":
    child(*sys.argv[2:4]) if sys.argv[1:2] == ["--dedans"] else main()
