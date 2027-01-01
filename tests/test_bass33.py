#!/usr/bin/env python3
"""Essai du plugin Basse acid et de sa liaison avec le plugin MIDI, sans Pi : clavier (jeu lié, accent, transposition), motifs,
horloge (départ, changement de tempo en jouant), changements de programme, commandes de la page, bloc lu par le moteur, bornes
communes aux trois endroits qui les écrivent (main.py, panneau.js, bass33.h) et aux fonctions du plugin MIDI. Sous Linux, aussi :
messages échangés par la prise locale.

    python3 tests/test_bass33.py                    les deux versions générées (AudioPiTx, AudioPiRx)
    python3 tests/test_bass33.py DEPOT…             en plus : façade et bass33.h de ces dépôts identiques à la source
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
    sys.path[:0] = [os.path.join(tree, "sdk"), os.path.join(tree, "midi"), os.path.join(tree, "bass33")]

    def load(pid):
        s = importlib.util.spec_from_file_location(pid, os.path.join(tree, pid, "main.py"))
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
        return m
    y = load("bass33")
    ap = y.ap
    y.load()
    check(y.S["preset"] == 1 and y.S["pat"] == 1 and y.CC["cut"] == 70 and len(y.PATS) == 16, "premier démarrage : son 1, motif 1, boutons du MPK mini")

    def block():
        with open(y.VOICE if os.path.exists(y.VOICE) else y.VOICE + ".tmp", "rb") as f:
            d = f.read()
        v = struct.unpack("<IIqqIIfIIIIffI11f16II", d)
        assert len(d) == 176 and v[-1] == zlib.crc32(d[:172])
        return dict(zip(("magic", "seq", "beat", "start", "pas", "run", "tempo", "pat", "len", "trig", "gate", "note", "acc", "pad"), v)) | {"p": v[14:25], "steps": list(v[25:41])}
    y.VOICE_OUT.write()
    b = block()
    check(b["magic"] == 0x31334254 and b["gate"] == 0 and b["run"] == 0 and abs(b["beat"] - time.monotonic_ns()) < 2e9, "bloc du moteur : version, repos, heure")
    check(all(abs(a - y.V[k]) < 1e-3 * max(1, abs(a)) for k, a in zip(y.ENGINE, b["p"])) and b["steps"] == y.PATS[0]["steps"] and b["len"] == 16,
          "bloc du moteur : les 11 réglages dans l'ordre, le motif")

    # clavier, motif arrêté : il joue
    m = lambda *a: y.midi(a)                                                   # noqa: E731
    m(0x90, 0, 60, 80)
    a = block()
    m(0x90, 0, 64, 127)
    c = block()
    check(a["gate"] == 1 and a["note"] == 48 and a["acc"] == 0 and a["trig"] == b["trig"] + 1 and c["note"] == 52 and c["trig"] == a["trig"] and c["acc"] == 0,
          "touches : départ, puis touche liée : glissée, sans départ")
    m(0x80, 0, 64, 0)
    a = block()
    m(0x90, 0, 60, 0)
    check(a["note"] == 48 and a["gate"] == 1 and block()["gate"] == 0, "touches : retour à la touche encore tenue, puis silence")
    m(0x90, 0, 60, 120)
    check(block()["acc"] == 1, "touche frappée fort : accentuée")
    m(0xB0, 0, 123, 0)
    check(block()["gate"] == 0 and not y.STACK, "tout relâcher (CC 123)")
    cut = y.V["cut"]
    m(0xB0, 0, 1, 127); a = block(); m(0xE0, 0, 0, 0); m(0xB0, 0, 1, 0); c = block(); m(0xE0, 0, 0, 64)
    check(a["p"][3] > cut * 7 and c["p"][3] < cut / 3 and abs(block()["p"][3] - cut) < 1e-3 and y.V["cut"] == cut, "joystick : ouvre et ferme le filtre, puis le rend", (a["p"][3], c["p"][3]))

    # horloge : départ un peu à l'avance, tempo changé en jouant
    t = time.monotonic_ns()
    y.command({"run": 1})
    a = block()
    check(a["run"] == 1 and a["pas"] == 0 and 35e6 < a["start"] - t < 80e6 and a["tempo"] == y.V["tempo"], "départ : repère au pas 0, 40 ms d'avance")
    y.CLOCK["ref"] = (t - 1_000_000_000, 0, 120.0)       # parti il y a une seconde, à 120 : huit pas joués
    y.V["tempo"] = 120
    y.put({"tempo": 180})
    ok = y.retime()
    c = block()
    on_grid = abs(c["start"] - (t - 1_000_000_000 + c["pas"] * 125_000_000)) < 1e5
    check(ok and c["pas"] in (9, 10) and c["tempo"] == 180 and c["start"] - time.monotonic_ns() > 30e6 and on_grid, "tempo changé : repère sur un pas à venir, à sa place sur l'ancienne grille", c)
    y.put({"tempo": 90}); y.retime()
    e = block()
    check((e["start"], e["pas"]) == (c["start"], c["pas"]) and e["tempo"] == 90, "bouton tourné vite : même pas, dernier tempo", e)
    time.sleep(max(0.0, (e["start"] - time.monotonic_ns()) / 1e9 + .01))
    now = time.monotonic_ns()
    check(abs(y.position(now) - (e["pas"] + (now - e["start"]) * 90 * 4 / 60e9)) < 1e-6 and y.CLOCK["next"] is None, "position : suit le nouveau repère une fois atteint")
    y.CLOCK["eng"] = [1, y.position(now) + .2, 1, now, 0]
    check(abs(y.position(now + 10 ** 8) - (y.CLOCK["eng"][1] + 1e8 * 90 * 4 / 60e9)) < 1e-6, "position : le relevé du moteur fait foi")
    y.CLOCK["eng"] = [1, 5000.0, 1, now, 0]
    check(abs(y.position(now) - 5000) > 100, "position : relevé absurde écarté")
    y.CLOCK["eng"] = None

    # motif en marche : le clavier transpose, ou joue par-dessus
    m(0x90, 0, 53, 100)
    a = block()
    check(a["gate"] == 0 and y.V["trans"] == 5 and a["steps"][0] & 127 == (y.PATS[0]["steps"][0] & 127) + 5 and a["steps"][0] >> 7 == y.PATS[0]["steps"][0] >> 7, "motif en marche : la touche le transpose")
    m(0x80, 0, 53, 0)
    y.command({"set": {"kb": 0, "trans": 0}}); m(0x90, 0, 60, 80)
    check(block()["gate"] == 1 and y.V["trans"] == 0, "clavier réglé sur « joue » : la note passe par-dessus")
    m(0x80, 0, 60, 0)
    y.command({"run": "toggle"})
    check(block()["run"] == 0 and not y.CLOCK["run"], "marche / arrêt")

    # changements de programme
    m(0xC0, 5, 6); a = y.S["pat"], block()["pat"]; m(0xC0, 9, 15); c = y.S["pat"]; m(0xC0, 0, 18); e = y.S["pat"], y.S["preset"]; m(0xC0, 0, 100)
    check(a == (7, 7) and c == 16 and e == (16, 3) and (y.S["pat"], y.S["preset"]) == (16, 3), "changement de programme : motifs 1 à 16, puis sons ; au-delà, rien", (a, c, e))
    y.command({"pstep": 1}); a = y.S["pat"]; y.command({"pstep": -1})
    check(a == 1 and y.S["pat"] == 16, "motif suivant après le dernier : le premier ; et retour")

    # motifs : écrits, copiés, tirés au sort
    st = [36 | 256] * 15 + [48 | 256 | 1024 | 2048]
    y.command({"edit": {"n": 16, "len": 12, "steps": st}})
    check(y.PATS[15] == {"len": 12, "steps": st} and block()["steps"] == st and block()["len"] == 12, "motif retouché : transmis au moteur")
    y.command({"copy": 3})
    check(y.PATS[2] == y.PATS[15] and y.PATS[2]["steps"] is not y.PATS[15]["steps"] and y.S["pat"] == 3, "motif copié")
    y.random.seed(1)
    ok = all(y.clean_pattern(y.alea()) for _ in range(300))
    y.command({"alea": 3})
    check(ok and y.PATS[2]["steps"] != st and y.PATS[15]["steps"] == st, "motif tiré au sort : toujours valable, et seulement celui-là")

    out = [e for x in ([0x90, 60], [0xF8, 100, 62], [90, 0xF0, 1, 2, 0xF7, 63, 3], [0xC0, 4, 5]) for e in PARSER.feed(x)] if (PARSER := y.Parser()) else []
    check(out == [(0x90, 0, 60, 100), (0x90, 0, 62, 90), (0xC0, 0, 4), (0xC0, 0, 5)], "flux MIDI : statut courant, horloge intercalée, SysEx sauté, changements de programme", out)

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
    m(0xB0, 2, 70, 127); a = y.V["cut"]; m(0xB0, 2, 70, 0)
    check(a == 5000 and y.V["cut"] == 100 and y.S["preset"] == 0, "bouton du contrôleur : coupure d'un bout à l'autre, réglage modifié")
    y.command({"learn": "shuf"}); m(0xB0, 0, 21, 127)
    check(y.CC["shuf"] == 21 and y.V["shuf"] == 75 and y.S["learn"] is None, "apprentissage d'un bouton")

    y.command({"keys": [60, 67], "id": "page1", "vel": .5})
    a = block()
    y.WEB["page1"] = (time.monotonic() - 1, y.WEB["page1"][1])
    threading.Thread(target=y.beat, daemon=True).start()
    time.sleep(.8)
    check(a["note"] == 55 and block()["gate"] == 0 and not y.WEB, "touches de la page : relâchées si elle disparaît")
    level, tempo = y.V["level"], y.V["tempo"]
    y.command({"set": {"cut": 777.7, "res": 1000}}); y.command({"save": 3, "name": "Essai"}); y.command({"preset": 1}); y.command({"preset": 3})
    check(y.V["cut"] == 777.7 and y.V["res"] == 100 and y.S["preset"] == 3 and (y.V["level"], y.V["tempo"]) == (level, tempo), "son enregistré puis rappelé, valeur bornée ; volume et tempo restent")
    w = y.V["wave"]; y.command({"wave": "toggle"})
    check(y.V["wave"] == 1 - w, "onde basculée")
    good = {"n": 1, "len": 16, "steps": [36] * 16}
    bad = [{"set": {"cut": "x"}}, {"set": {"cut": float("nan")}}, {"set": {"cut": 10 ** 400}}, {"set": {"cut": -10 ** 400}}, {"keys": [60], "id": "a", "vel": 10 ** 400}, {"keys": [60], "id": "a", "vel": float("inf")}, {"set": {"cut": True}}, {"set": {"inconnu": 1}}, {"set": 3}, {"preset": 9}, {"pattern": 17}, {"pattern": True}, {"pattern": "1"},
           {"edit": 3}, {"edit": {**good, "n": 0}}, {"edit": {**good, "len": 17}}, {"edit": {**good, "len": True}}, {"edit": {**good, "steps": [36] * 15}}, {"edit": {**good, "steps": [36] * 15 + [4]}},
           {"edit": {**good, "steps": [36] * 15 + [36 | 768]}}, {"edit": {**good, "steps": [36] * 15 + [1 << 40]}}, {"edit": {**good, "steps": [36] * 15 + [-1]}}, {"edit": {**good, "steps": [36] * 15 + ["a"]}},
           {"copy": 0}, {"alea": 99}, {"run": 7}, {"run": "x"}, {"keys": [128], "id": "a"}, {"keys": [60]}, {"keys": [60], "id": "midi"}, {"learn": "x"}, {"cc": {"cut": 200}}, [1], "x", None]
    kept = json.dumps([y.V, y.PATS, y.S["pat"], y.CLOCK["run"]])
    refused = []
    for x in bad:
        try:
            y.command(x)
            refused.append(x)
        except ValueError:
            pass
    check(not refused and json.dumps([y.V, y.PATS, y.S["pat"], y.CLOCK["run"]]) == kept, "commandes mal faites : refusées, rien ne change", refused)
    y.save()
    was = os.stat(y.SAVE_FILE).st_mtime_ns
    time.sleep(.02)
    y.save()
    v, p, n = dict(y.V), json.dumps(y.PATS), y.S["pat"]
    y.V.update(y.DEFAULT); y.PRESETS.clear(); y.PATS.clear(); y.S["pat"] = 9; y.load()
    check(os.stat(y.SAVE_FILE).st_mtime_ns == was and y.V == v and json.dumps(y.PATS) == p and y.S["pat"] == n and y.PRESETS[2]["name"] == "Essai", "état gardé d'un démarrage à l'autre ; rien d'écrit s'il n'a pas changé")
    for txt in ('{"v": {"cut": "x"}, "presets": 3}', '{"v": {}, "presets": [], "pats": [{"len": 99}], "cc": {}}', "[", "3", '{"v": {}, "presets": [], "pat": Infinity, "cc": {}}', '{"v": {"cut": 1' + "0" * 400 + '}, "presets": [], "cc": {}}', '{"v": {}, "cc": {"cut": 1e999}}', "[" * 100000):
        with open(y.SAVE_FILE, "w") as f:
            f.write(txt)
        y.PRESETS.clear(); y.PATS.clear(); y.load()
        check(len(y.PRESETS) == 8 and len(y.PATS) == 16, f"fichier abîmé : le plugin démarre quand même ({txt[:12]})")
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
    check([x["name"] for x in y.PRESETS] == [n for n, _ in y.FACTORY] and all(y.clean(k, x) == x for _, p in y.FACTORY for k, x in p.items()) and y.PATS == [y.clean_pattern(x) for x in y.STOCK] and len(y.STOCK) == 16,
          "sons et motifs d'usine : au complet, dans les bornes")

    # moteur et clavier annoncés
    said = []
    for lv in (None, {"synth": 0}, {"bass33": [0, -1, 1, 0, 0], "stall": 1}, {"bass33": [], "zones": [{"eq": 0}]}, {"bass33": []}):
        ap.level = lambda lv=lv: lv
        said.append(y.engine()[0])
        y.listen()
    check(said == ["off", "old", "stall" if ap.__name__ == "audiopitx_plugin" else "ok", "zones", "ok"], "moteur arrêté, trop ancien, sans horloge, sans zone, prêt", said)
    h, said = int(re.search(r"TB3_MAGIC\s+0x(\w+)u", read(ROOT, "plugins", "bass33", "bass33.h"))[1], 16), []
    for p in ({"bass33": h}, {"bass33": h - (1 << 24)}, {"bass33": h + (1 << 24)}, {"bass33": "x"}, 3, {}):
        ap.level = lambda p=p: {"bass33": [], "proto": p}
        said.append(y.engine()[0])
    check(said == ["ok", "old", "plugin", "ok", "ok", "ok"], "bloc d'une autre version que celle du moteur : lequel mettre à jour", said)
    ap.level = lambda: {"bass33": []}
    y.S["fwd"] = {"synth": True, "connected": True}
    a = y.keyboard()
    y.S["fwd"] = {"bass33": True, "connected": True}
    check(not a[1] and "Mettre à jour" in a[0] and y.keyboard()[1], "clavier : plugin MIDI trop ancien, puis à jour")
    y.S["fwd"] = None
    y.publish()
    s = json.loads(read(y.STATE))
    check(set(s) >= {"t", "v", "preset", "names", "run", "pat", "len", "steps", "used", "play", "plen", "at", "note", "keys", "engine", "hint", "kbd", "cc"} and s["at"] == -1 and len(s["used"]) == 16, "état publié pour la console")
    y.command({"pattern": 2}); y.command({"run": 1})
    now = time.monotonic_ns()
    y.CLOCK["ref"] = (now - 3_000_000_000, 0, y.V["tempo"])
    pos = y.position(now)
    y.CLOCK["eng"] = [1, pos, 1, now, 16]
    s = y.state()
    check(s["run"] == 1 and s["pat"] == 2 and s["play"] == 1 and s["plen"] == 16 and abs(s["at"] - (pos - 16)) < .2, "état : motif joué, motif choisi qui attend, position dans le motif", (s["play"], s["at"], pos))
    y.command({"panic": 1})
    check(not y.CLOCK["run"] and block()["run"] == 0, "tout arrêter")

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
    check(st == 200 and b"function Acid" in d and b".tb-case" in d and b"/* panneau" not in d, "page : façade comprise")
    ok = {"X-Bass33": "1"}
    codes = [req("POST", "/api/bass33", '{"set":{"res":12}}', ok)[0], req("POST", "/api/bass33", '{"set":{"res":13}}')[0], req("POST", "/api/bass33", "{", ok)[0], req("POST", "/api/bass33", '{"pattern":99}', ok)[0],
             req("POST", "/api/bass33", "[" * 4000, ok)[0], req("POST", "/api/bass33", " " * 5000, ok)[0], req("POST", "/api/bass33", '{"set":{"res":1' + "0" * 400 + "}}", ok)[0], req("GET", "/api/x")[0], req("GET", "/api/bass33")[0]]
    check(codes == [200, 403, 400, 400, 400, 400, 400, 404, 200] and y.V["res"] == 12, "page : réglage reçu ; sans en-tête, abîmé ou trop long : refusé", codes)
    srv.shutdown()

    # plugin MIDI : mêmes bornes, boutons et pads
    d = load("midi")
    d.load_map()
    fn = {k: f for k, f in d.FUNCS.items() if k.startswith("tb_") and f["kind"] == "knob"}
    check(len(fn) == 11 and all((f["lo"], f["hi"]) == y.PARAMS[k[3:]][:2] for k, f in fn.items()), "plugin MIDI : mêmes bornes que la basse")
    check(all(abs(d.to_pos(f, d.to_value(f, .4)) - .4) < .03 for f in fn.values()), "plugin MIDI : position et valeur d'un bouton, aller et retour")
    sent, x = [], d.INSTR["bass33"]
    x.on = lambda: True
    x.send = lambda b: sent.append(bytes(b)) or True
    d.eq_read = lambda: {"gain": 0.0}
    for f in [f for k, f in d.FUNCS.items() if k.startswith("tb_") and f["kind"] == "button"]:
        y.command(json.loads(json.dumps(f["to"][1])))
    y.command({"panic": 1})
    check(True, "plugin MIDI : chaque fonction de pad est une commande que la basse accepte")
    d.S["learn"] = "tb_run"
    d.handle((0xC0, 0, 3))
    check(d.find(("pc", 0, 3), d.MIDX)["fn"] == "tb_run" and not sent, "plugin MIDI : un changement de programme peut encore être appris")

    if hasattr(__import__("socket"), "AF_UNIX"):                               # la vraie prise, comme sur le Pi
        threading.Thread(target=y.listener, daemon=True).start()
        time.sleep(.3)
        x = load("midi").INSTR["bass33"]
        x.run = ap.RUN_DIR
        got = x.on() and x.send(b"m\x90\x40\x64")
        time.sleep(.2)
        a = block()
        x.set({"tb_cut": 1234})
        x.send(b"m\xb0\x7b\x00"); x.send(b"jcass\xc3\xa9"); x.send(b"m\xc0\x04")
        time.sleep(.3)
        y.publish()
        x.set_t = x.t = 0
        check(got and a["gate"] == 1 and a["note"] == 52 and block()["gate"] == 0 and y.S["pat"] == 5 and x.now()["tb_cut"] == 1234 and x.state["pat"] == 5,
              "prise locale : touches, réglages et changement de programme reçus, message abîmé ignoré, état relu")
    else:
        print("info  prise locale : Linux seulement")
    sys.stdout.flush()
    os._exit(bool(FAILS))


def main():
    # bornes et valeurs de départ : main.py, façade, moteur
    src, js, h = (read(ROOT, "plugins", "bass33", f) for f in ("main.py", "panneau.js", "bass33.h"))
    py = {}
    exec("py.update(" + re.search(r"^PARAMS = (\{.*?^\})", src, re.S | re.M)[1] + ")", {"py": py})
    ui = {k: (float(a), float(b), c, float(s), float(d)) for k, a, b, c, s, d in
          re.findall(r'^  (\w+): \["[^"]*", "[^"]*", ([-\d.]+), ([-\d.]+), "(\w+)", ([\d.]+), "[^"]*", ([-\d.]+)\]', js, re.M)}
    want = {k: tuple(x if isinstance(x, str) else float(x) for x in v) for k, v in py.items()}
    check(ui == want, "bornes, courbes, pas et valeurs de départ : main.py et panneau.js", [k for k in py if ui.get(k) != want[k]])
    lim = [[float(x.strip().rstrip("f")) for x in re.search(rf"TB3_{w}\[TBP_N\] = \{{(.*?)\}}", h, re.S)[1].split(",")] for w in ("LO", "HI")]
    check(lim == [[float(v[i]) for v in list(py.values())[:11]] for i in (0, 1)], "bornes : main.py et bass33.h")
    check([float(re.search(rf"TB3_BPM_{w} ([\d.]+)", h)[1]) for w in ("LO", "HI")] == [float(x) for x in py["tempo"][:2]], "tempo : mêmes bornes que le moteur")
    check([int(x) for x in re.search(r"TB_LOW = (\d+), TB_HIGH = (\d+)", js).groups()] == [int(x) for x in re.search(r"LOW, HIGH, NPAT = (\d+), (\d+)", src).groups()], "notes d'un pas : main.py et panneau.js")
    for repo in sys.argv[1:]:
        tx = os.path.exists(os.path.join(repo, "web", "audiopitx_web.py"))
        page = read(repo, "web", "page", "bass33-panneau.js") + read(repo, "web", "page", "bass33-panneau.css") if os.path.exists(os.path.join(repo, "web", "page")) else read(repo, "web", "index.html")
        nom = "AudioPiTx" if tx else "AudioPiRx"
        inc = os.path.join(repo, "plugins", "bass33", "bass33.h")
        same = not os.path.exists(inc) or read(inc) == h.replace("AudioPiXx", nom).replace("audiopixx", nom.lower())
        check(js in page and read(ROOT, "plugins", "bass33", "panneau.css") in page and same, f"{os.path.basename(os.path.abspath(repo))} : façade de la console et bass33.h identiques à la source")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for h in ("tx", "rx"):
            tree, run = os.path.join(tmp, h), os.path.join(tmp, h + "-run")
            subprocess.run([sys.executable, os.path.join(ROOT, "tools", "apx.py"), "generer", h, tree], check=True, stdout=subprocess.DEVNULL)
            os.makedirs(run)
            print(f"--- AudioPi{h.capitalize()}", flush=True)
            env = {**os.environ, "STATE_DIRECTORY": os.path.join(run, "state"), "RUNTIME_DIRECTORY": os.path.join(run, "run"), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
            check(subprocess.run([sys.executable, os.path.abspath(__file__), "--dedans", tree, run], env=env, timeout=60).returncode == 0, f"version AudioPi{h.capitalize()}")
    print("Basse acid :", "tout est bon" if not FAILS else f"{FAILS} échec(s)")
    sys.exit(bool(FAILS))


if __name__ == "__main__":
    child(*sys.argv[2:4]) if sys.argv[1:2] == ["--dedans"] else main()
