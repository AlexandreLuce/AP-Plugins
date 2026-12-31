"""Essais du garant : des plugins nuisibles sont refusés, et rien n'est livré sans approbation. python tests/test_approbation.py"""
import json, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from coeur import approbation as A, banc, source  # noqa: E402

DEBUT = "import audiopixx_plugin as ap, os, sys, time\nap.status('prêt', True)\n"
FIN = "\nwhile not ap.stopping.is_set():\n    time.sleep(0.2)\n"


def avec(progs, api=("eq",)):
    src = source.sources()
    for pid, prog in progs.items():
        m = {"id": pid, "name": pid, "version": "1.0.0", "category": "control", "exec": ["python3", "main.py"], "api": list(api)}
        src.update({f"{pid}/plugin.json": json.dumps(m).encode(), f"{pid}/image.svg": b"<svg/>", f"{pid}/main.py": prog.encode(),
                    f"{pid}/ap.json": b'{"tx": "livre", "rx": "livre"}'})
    return src


class Code(unittest.TestCase):
    def test_interdits(self):
        for prog, quoi in {
            "import os\nos.system('ls')\n": "os.system",
            "from os import kill as k\nk(1, 9)\n": "os.kill",
            "import os\nos.sched_setscheduler(0, 1, None)\n": "os.sched_setscheduler",
            "import subprocess as s\ns.run(['systemctl', 'stop', 'audiopixx-engine'])\n": "« systemctl » non admise",
            "import subprocess\nsubprocess.run('flac x', shell=True)\n": "interpréteur",
            "import subprocess\ndef f(x):\n    subprocess.run(x)\n": "non admise",
            "import ctypes\n": "ctypes",
            "eval('1')\n": "eval",
            "open('/etc/default/audiopixx', 'w')\n": "« /etc/default/audiopixx »",
            "x = '/dev/shm/audiopixx-level'\n": "« /dev/shm/audiopixx-level »",
        }.items():
            with self.subTest(prog):
                self.assertIn(quoi, "\n".join(A.code_python("x/main.py", prog)))

    def test_permis(self):
        for prog in ("import subprocess\nsubprocess.Popen(['flac', '-'])\n", '"""Lit /etc/passwd : une phrase, pas un accès."""\n',
                     "import shutil, subprocess\nFF = shutil.which(\"ffmpeg\")\nsubprocess.run([FF, '-version'])\n", "open('/proc/asound/cards')\n"):
            self.assertEqual(list(A.code_python("x/main.py", prog)), [], prog)

    def test_moteur(self):
        bad = "\n".join(A.code_moteur("x/x.h", "/* malloc() en commentaire */\nchar *s = \"free()\";\nvoid f(void) {\n    p = malloc(4);\n}\n"))
        self.assertIn("x/x.h:4 : malloc()", bad)
        self.assertEqual(bad.count("\n"), 0)

    def test_compile(self):
        self.assertIn("impossible à examiner", A.code("x", {"x/lib.so": b""})[0])


class Mesures(unittest.TestCase):
    def test_nuisibles(self):
        """Chacun gêne à sa façon ; le plugin sage à côté d'eux n'y est pour rien, mais tous tournent ensemble."""
        progs = {"sage": DEBUT + FIN,
                 "glouton": DEBUT + "x = 0\nwhile not ap.stopping.is_set():\n    x += 1\n",
                 "obese": DEBUT + "b = bytearray(os.urandom(1 << 20) * 200)\n" + FIN,
                 "bavard": DEBUT + "while not ap.stopping.is_set():\n    ap.api('GET', '/api/eq')\n    time.sleep(0.005)\n",
                 "regleur": DEBUT + "time.sleep(1)\nap.set_eq(sir_pitch=432)\n" + FIN,
                 "mort": DEBUT + "time.sleep(4)\nsys.exit(3)\n"}
        r = self.mesure(progs)
        self.assertEqual(r["sage"][0], [])
        self.assertGreater(r["sage"][1]["memoire"], 8)          # le vrai programme, pas son lanceur
        for pid, quoi in {"glouton": "processeur", "obese": "memoire", "bavard": "requetes", "regleur": "écrit des réglages du cœur",
                          "mort": "arrêté"}.items():
            self.assertIn(quoi, "\n".join(r[pid][0]), (pid, r[pid]))

    def test_flux_et_fichiers(self):
        prog = DEBUT + """time.sleep(5)
with open(os.environ["AUDIOPIXX_BUS"], "r+b") as f:
    f.seek(4096)
    f.write(b"\\1" * (1 << 20))
    f.flush()
with open(os.path.join(os.environ["AUDIOPIXX_PLUGIN_DIR"], "..", "autre", "main.py"), "a") as f:
    f.write("# touché")
""" + FIN
        r = self.mesure({"saboteur": prog, "autre": DEBUT + FIN})
        self.assertIn("flux audio du moteur abîmé", r["saboteur"][0])
        self.assertIn("fichier d'un autre changé : plugins/autre/main.py", r["saboteur"][0])

    def mesure(self, progs):
        src = avec(progs)
        rang, verrou = banc.rang_libre()
        self.addCleanup(verrou.close)
        p = banc.Page("tx", list(progs), source=lambda: src, rang=rang)
        self.addCleanup(p.arreter)
        p.demarrer()
        return A.mesurer(p, 5.0)


class Approbations(unittest.TestCase):
    def test_empreinte(self):
        f = source.generer("tx")
        e = A.empreinte("delay", f)
        self.assertNotEqual(e, A.empreinte("delay", {**f, "delay/main.py": f["delay/main.py"] + b"#"}))
        self.assertNotEqual(e, A.empreinte("delay", {**f, "delay/en_plus.py": b""}))
        self.assertEqual(e, A.empreinte("delay", {**f, "echo/main.py": b""}))

    def test_tous_approuves(self):
        src = source.sources()
        for h in source.HOTES:
            self.assertEqual(A.manquantes(h, src), [])
        src["delay/main.py"] += b"# un octet de plus\n"
        self.assertEqual([p for p, _ in A.manquantes("tx", src)], ["delay"])


if __name__ == "__main__":
    unittest.main()
