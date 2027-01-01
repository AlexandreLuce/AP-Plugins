#!/usr/bin/env python3
"""Synchro des instruments, sans Pi : les trois plugins à séquenceur et leurs trois moteurs ensemble, à la même horloge.

    python3 tests/test_synchro.py            demande un compilateur C : gcc, clang, ou celui de la variable CC

Chaque période, comme sur un Pi : le moteur lit les blocs écrits par les plugins, puis compte ses trames. Sa carte son n'a pas
l'heure du Pi (100 millionièmes d'écart) et la période est datée à 0,3 ms près. Ce qui est comparé est la position jouée par chaque
moteur dans sa mesure, pas ce que les plugins en disent."""
import ctypes, importlib.util, json, math, os, random, shlex, shutil, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IDS = ("bass33", "beat88", "sampler")
FAILS = 0


def check(ok, what, detail=""):
    global FAILS
    print(("ok    " if ok else "ÉCHEC ") + what + (f"  ({detail})" if detail != "" and not ok else ""))
    FAILS += not ok


class Pi:
    FS, N = 48000, 256

    def __init__(self, tree, run, lib, h, seed=1, drift=1e-4, loss=0.0):
        self.now, self.frames, self.rnd, self.drift, self.loss = 10_000_000_000, 0, random.Random(seed), drift, loss
        self.t0, self.mail, self.p, self.gap = self.now, [], {}, {}
        self.lib = lib
        lib.sy_init(ctypes.c_double(self.FS))
        for i in IDS:
            self.p[i] = self.plugin(tree, run, i, h)
        self.seen, self.song = dict.fromkeys(IDS), None
        self.pos = (ctypes.c_double * 9)()
        self.beat = self.sync = 0

    def plugin(self, tree, run, pid, h):
        os.environ.update(AUDIOPIXX_PLUGIN_ID=pid, STATE_DIRECTORY=os.path.join(run, "state", pid), RUNTIME_DIRECTORY=os.path.join(run, "run", f"audiopi{h}-plugin-{pid}"))
        for k in ("AUDIOPITX_PLUGIN_ID", "AUDIOPIRX_PLUGIN_ID"):
            os.environ[k] = pid
        name = f"audiopi{h}_plugin"
        for m in (name, "kit"):
            sys.modules.pop(m, None)
        sys.path[:0] = [os.path.join(tree, "sdk"), os.path.join(tree, pid)]
        try:
            s = importlib.util.spec_from_file_location(pid, os.path.join(tree, pid, "main.py"))
            y = importlib.util.module_from_spec(s)
            s.loader.exec_module(y)
        finally:
            del sys.path[:2]
        y.ap.log = lambda *a: None
        y.time.monotonic_ns = lambda: self.now
        y.load()
        self.out(y)
        publish = y.SYNC._publish

        def told(tell=True):
            publish(tell)
            if tell:                                     # ce que font les prises locales
                self.mail += [q for q in self.p.values() if q is not y and os.path.exists(q.SYNC.file) and self.rnd.random() >= self.loss]
        y.SYNC._publish = told
        return y

    @staticmethod
    def out(y):
        y.ENGINE.write(song=True) if hasattr(y.ENGINE, "write") else y.VOICE_OUT.write()

    def block(self, y):
        with open(y.VOICE if os.path.exists(y.VOICE) else y.VOICE + ".tmp", "rb") as f:
            return f.read()

    def period(self):
        mail, self.mail = self.mail, []
        for y in mail:
            y.datagram(b"h")
        new = []
        for i, y in self.p.items():
            seq = y.OUT["seq"]
            new.append(self.block(y) if seq != self.seen[i] else None)
            self.seen[i] = seq
        y = self.p["sampler"]
        if y.ENGINE.song != self.song:
            with open(y.SONG, "rb") as f:
                d = f.read()
            assert self.lib.sy_song(d, len(d)), "séquence refusée"
            self.song = y.ENGINE.song
        at = self.now + round(self.rnd.uniform(-3e5, 3e5))
        self.lib.sy_period(*new, ctypes.c_int64(at), self.N, self.pos)
        p = list(self.pos)
        # relevé du moteur, et le demi-tour de chaque plugin
        lv = {"bass33": [1, round(p[0], 3), int(p[2]), at, int(p[1])], "beat88": [1, round(p[3], 3), int(p[5]), at, int(p[4])], "sampler": [1, round(p[6], 3), int(p[8]), at, int(p[7]), 0]}
        if self.now >= self.beat:
            self.beat = self.now + 500_000_000
            b = self.p["bass33"]
            b.ap.level = lambda: lv
            if b.CLOCK["run"]:
                b.listen()
            for y in self.p.values():
                y.together()
                self.out(y)
        if self.now >= self.sync:
            self.sync = self.now + 2_000_000_000
            for i in ("beat88", "sampler"):
                self.p[i].SEQ.sync(lv)
        self.frames += self.N
        self.now = self.t0 + round(self.frames / self.FS * (1 + self.drift) * 1e9)
        return p

    def play(self, sec, among=None, skip=0.0):
        """Joue, et rend l'écart maximal (en doubles croches) entre les moteurs qui tournent, dans la mesure."""
        worst, end, begin = 0.0, self.now + sec * 1e9, self.now + skip * 1e9
        while self.now < end:
            p = self.period()
            at = [(p[3 * i] - p[3 * i + 1]) % 16 for i, k in enumerate(IDS) if (among is None or k in among) and p[3 * i] >= 0]
            if self.now >= begin and len(at) > 1:
                worst = max(worst, max(abs((a - at[0] + 8) % 16 - 8) for a in at))
        self.last = p
        return worst

    def running(self):
        return [self.last[3 * i] >= 0 for i in range(3)]

    def tempi(self):
        return [y.V["tempo"] for y in self.p.values()]


def child(tree, run, lib, h):
    lib = ctypes.CDLL(lib)
    lib.sy_song.argtypes = [ctypes.c_char_p, ctypes.c_int]
    lib.sy_period.argtypes = [ctypes.c_char_p] * 3 + [ctypes.c_int64, ctypes.c_int, ctypes.c_void_p]
    lib.sy_period.restype = None
    n = [0]

    def pi(**kw):
        n[0] += 1
        return Pi(tree, os.path.join(run, str(n[0])), lib, h, **kw)
    NEAR = 0.012                                         # doubles croches : 1,5 ms à 120 BPM

    x = pi()
    b, r, s = (x.p[i] for i in IDS)
    check(not any(y.V["sync"] for y in (b, r, s)) and not any(os.path.exists(y.SYNC.file) for y in (b, r, s)), "au départ : pas de synchro, aucun fichier")
    b.command({"run": 1})
    x.play(.7)
    r.command({"run": 1})
    x.play(1)
    check(r.V["tempo"] == 118 and b.V["tempo"] == 128, "sans synchro : chacun son tempo")
    b.command({"run": 0})
    r.command({"run": 0})
    x.play(.2)
    for y in (b, r, s):
        y.command({"set": {"sync": 1}})
    x.play(.1)
    check(x.tempi() == [128] * 3, "synchro à l'arrêt : le tempo du premier", x.tempi())
    r.command({"prog": 4})
    check(r.V["tempo"] == 128, "changer de programme garde le tempo commun")
    b.command({"run": 1})
    x.play(1.3)
    r.command({"run": 1})
    x.play(.1)
    check(x.running() == [True, False, False], "le deuxième attend la mesure")
    w = x.play(3)
    check(x.running()[1] and w < NEAR, "parti avec la mesure du premier", w)
    s.command({"run": 1})
    w = x.play(6)
    check(all(x.running()) and w < NEAR, "trois instruments calés", w)
    for who, v in ((r, 90), (s, 174), (b, 61.5)):
        who.command({"set": {"tempo": v}})
        w = x.play(5)
        check(x.tempi() == [v] * 3 and w < NEAR, f"tempo {v} choisi sur un instrument : les trois ensemble", (x.tempi(), w))
    w = 0
    for i in range(150):                                 # un bouton qu'on tourne
        (b, r, s)[i // 50].command({"set": {"tempo": 80 + i * .5}})
        w = max(w, x.play(.021))
    check(w < .12, "bouton tourné : jamais plus d'un dixième de pas d'écart", w)
    w = x.play(4, skip=.6)
    check(len(set(x.tempi())) == 1 and w < NEAR, "bouton lâché : calés", (x.tempi(), w))

    b.command({"run": 0})
    x.play(1.1)
    b.command({"run": 1})
    w = x.play(6)
    check(all(x.running()) and w < NEAR, "arrêté puis reparti : dans la mesure", w)
    r.command({"prog": 1})
    x.play(.05)
    s.command({"set": {"tempo": 140}})
    w = x.play(6, skip=2.5)
    check(r.V["tempo"] == 140 and x.last[5] == r.SEQ.pat and w < NEAR, "tempo changé pendant qu'un programme attend sa mesure : calés ensuite", w)
    s.command({"prog": 3})
    b.command({"pattern": 2})
    w = x.play(6)
    check(s.V["tempo"] == 140 and w < NEAR, "programme et motif changés en jouant", w)
    x.play(60)
    r.command({"run": 0})
    x.play(.5)
    r.command({"run": 1})
    w = x.play(6)
    check(w < NEAR, "après une minute, la carte son a dérivé : toujours la même mesure", w)

    b.command({"pattern": 5})
    b.PATS[4]["len"] = 12
    x.play(3.3)
    b.command({"pattern": 1})
    w = x.play(7, skip=5)
    check(w < NEAR, "après un motif de 12 pas : remis sur la mesure commune", w)
    s.command({"set": {"sync": 0}})
    check(not os.path.exists(s.SYNC.file), "synchro coupée : plus de fichier")
    b.command({"set": {"tempo": 100}})
    w = x.play(5, among=("bass33", "beat88"))
    check(x.tempi() == [100, 100, 140] and all(x.running()) and w < NEAR, "celui qui n'est plus calé continue à son tempo", (x.tempi(), w))
    s.command({"set": {"sync": 1}})
    w = x.play(8, skip=3)
    check(x.tempi() == [100] * 3 and w < NEAR, "calé de nouveau en jouant : rejoint la mesure des autres", (x.tempi(), w))
    r.command({"set": {"tempo": 300}})
    w = x.play(4)
    check(x.tempi() == [240] * 3 and w < NEAR, "tempo hors des bornes communes : ramené à 240", (x.tempi(), w))

    with open(b.SYNC.file) as f:
        good = json.load(f)
    fake = os.path.join(os.path.dirname(os.path.dirname(b.SYNC.file)), f"audiopi{h}-plugin-faux")
    os.makedirs(fake)
    for bad in ("", "[1]", "{", "[" * 1900, json.dumps({**good, "bpm": 1e9}), json.dumps({**good, "n": "9"}), json.dumps({**good, "n": 1 << 70}),
                json.dumps({**good, "bpm": float("nan")}), json.dumps({**good, "ref": [1]}), json.dumps({**good, "start": None}), json.dumps({**good, "pas": 1 << 50})):
        with open(os.path.join(fake, "tempo.json"), "w") as f:
            f.write(bad)
        if r.SYNC.peers() != [d for d in r.SYNC.peers() if d["by"] in (b.SYNC.line["by"], s.SYNC.line["by"])] or len(r.SYNC.peers()) != 2:
            check(False, "fichier abîmé pris pour bon", bad[:80])
    w = x.play(2)
    check(w < NEAR, "fichiers abîmés d'un autre : ignorés", w)
    shutil.rmtree(fake)

    # départs au même moment, sans s'être vus ; messages perdus
    for loss in (0.0, 1.0):
        for a in (b, r, s):
            a.command({"run": 0})
        x.loss = loss
        x.play(1)
        peers = [y.SYNC.peers for y in (b, r, s)]
        for y in (b, r, s):
            y.SYNC.peers = list
        for y in (r, s, b):
            y.command({"run": 1})
            x.now += 3_000_000
            x.t0 += 3_000_000
        for y, f in zip((b, r, s), peers):
            y.SYNC.peers = f
        w = x.play(12, skip=5)
        check(all(x.running()) and w < NEAR, "partis en même temps sans se voir" + (", messages perdus" if loss else "") + " : une seule mesure", w)
        s.command({"set": {"tempo": 97}})
        w = x.play(6, skip=.6)
        check(x.tempi() == [97] * 3 and w < NEAR, "tempo changé" + (", messages perdus : relu en une demi-seconde" if loss else ""), (x.tempi(), w))
    with open(b.SAVE_FILE, "w") as f:
        f.write("")
    b.save()
    b.V["sync"] = 0
    b.load()
    check(b.V["sync"] == 1, "réglage gardé au redémarrage")

    # au hasard : n'importe quoi, dans n'importe quel ordre ; à la fin, tous calés
    worst = 0
    for seed in range(6):
        x = pi(seed=seed, loss=.3 * (seed % 2), drift=(-1) ** seed * 2e-4)
        g, ys = random.Random(seed), list(x.p.values())
        for _ in range(40):
            y, a = g.choice(ys), g.randrange(7)
            if a < 2:
                y.command({"run": "toggle" if y is ys[0] else -1})
            elif a < 4:
                y.command({"set": {"tempo": g.randrange(50, 220)}})
            elif a == 4:
                y.command({"set": {"sync": g.randrange(2)}})
            elif a == 5:
                y.command({"pattern": g.randrange(1, 13)} if y is ys[0] else {"prog": g.randrange(1, 14)})
            x.play(g.choice((.01, .1, .4, 1.1)))
        for y in ys:
            y.command({"set": {"sync": 1}})
            y.command({"pattern": 1} if y is ys[0] else {"prog": 1})
            y.command({"run": 1})
        w = x.play(16, skip=13)
        worst = max(worst, w)
        check(all(x.running()) and w < NEAR and len(set(x.tempi())) == 1, f"suite au hasard {seed} : calés à la fin", (x.running(), w, x.tempi(), x.last))
    sys.stdout.flush()
    os._exit(bool(FAILS))


def main():
    cc = shlex.split(os.environ.get("CC", ""), posix=os.name != "nt") or next(([c] for c in ("gcc", "clang", "cc") if shutil.which(c)), None)
    if not cc:
        print("info  pas de compilateur C (gcc, clang ou variable CC) : essai non fait")
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        lib = os.path.join(tmp, "synchro.dll" if os.name == "nt" else "synchro.so")
        subprocess.run([*cc, "-O2", "-fno-math-errno", "-Wall", "-Wextra", "-Werror", "-shared", *([] if os.name == "nt" else ["-fPIC"]), "-o", lib,
                        os.path.join(ROOT, "tests", "synchro.c"), *([] if os.name == "nt" else ["-lm"])], check=True)
        jobs = []
        for h in ("tx", "rx"):                           # les deux versions en même temps
            tree, run = os.path.join(tmp, h), os.path.join(tmp, h + "-run")
            subprocess.run([sys.executable, os.path.join(ROOT, "tools", "apx.py"), "generer", h, tree], check=True, stdout=subprocess.DEVNULL)
            os.makedirs(run)
            jobs.append((h, subprocess.Popen([sys.executable, os.path.abspath(__file__), "--dedans", tree, run, lib, h], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                                             env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"})))
        for h, p in jobs:
            print(f"--- AudioPi{h.capitalize()}\n{p.communicate(timeout=240)[0]}", end="")
            check(p.returncode == 0, f"version AudioPi{h.capitalize()}")
    print("Synchro :", "tout est bon" if not FAILS else f"{FAILS} échec(s)")
    sys.exit(bool(FAILS))


if __name__ == "__main__":
    child(*sys.argv[2:6]) if sys.argv[1:2] == ["--dedans"] else main()
