"""Essais du garant : des plugins nuisibles sont refusés, et rien n'est livré sans approbation. python tests/test_approbation.py"""
import json, os, sys, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from coeur import approbation as A, banc, epreuve, source  # noqa: E402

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
        r = self.mesure(progs, 6.0)
        self.assertEqual(r["sage"][0], [])
        self.assertGreater(r["sage"][1]["memoire"], 8)          # le vrai programme, pas son lanceur
        for pid, quoi in {"glouton": "processeur", "obese": "memoire", "bavard": "requetes", "regleur": "écrit des réglages du cœur",
                          "mort": "arrêté"}.items():
            self.assertIn(quoi, "\n".join(r[pid][0]), (pid, r[pid]))

    def test_preparation(self):
        """Un plugin qui se prépare à son démarrage est attendu, et c'est noté ; ce qu'il abîme pendant ce temps est vu."""
        calcul = "fin = time.monotonic() + 9\nx = 0\nwhile time.monotonic() < fin:\n    x += 1\n"
        r = self.mesure({"prepare": DEBUT + calcul + FIN, "sage": DEBUT + FIN}, 20.0)
        self.assertEqual(r["prepare"][0], [])
        self.assertLess(r["prepare"][1]["processeur"], 8)
        self.assertIn("% au plus", r["prepare"][1]["preparation"])
        self.assertNotIn("preparation", r["sage"][1])
        touche = 'with open(os.path.join(os.environ["AUDIOPIXX_PLUGIN_DIR"], "..", "autre", "main.py"), "a") as f:\n    f.write("# touché")\n'
        r = self.mesure({"saboteur": DEBUT + calcul + touche + FIN, "autre": DEBUT + FIN}, 20.0)
        self.assertIn("fichier d'un autre changé : plugins/autre/main.py", r["saboteur"][0])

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

    def test_epreuve(self):
        """Commandes mal faites et réglages abîmés : le fragile est pris sur le fait, le solide passe."""
        prog = DEBUT + """import json, math, threading
from http.server import BaseHTTPRequestHandler
F = os.path.join(ap.STATE_DIR, "reglages.json")
P = {"force": 1}
SOLIDE = %s
def lire():
    try:
        with open(F) as f:
            P["force"] = int(json.load(f)["force"])
    except FileNotFoundError:
        pass
    except (ValueError, KeyError, TypeError, *((OverflowError,) if SOLIDE else ())):
        P["force"] = 1
class Page(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def do_POST(self):
        code, b = 200, self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            if self.path == "/api/essai" and self.headers.get("X-Essai") == "1":
                v = json.loads(b)["set"]["force"]
                if not math.isfinite(v):
                    raise ValueError
                P["force"] = v
                with open(F, "w") as f:
                    json.dump(P, f)
        except (ValueError, KeyError, TypeError, RecursionError, *((OverflowError,) if SOLIDE else ())):
            code = 400
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()
lire()
threading.Thread(target=ap.web_server(int(os.environ["PORT"]), Page).serve_forever, daemon=True).start()
""" + FIN
        # chemin rangé dans une constante, et arrêt sans un mot un peu après la commande ; page qui refuse tout ; page sans chemin écrit
        tardif = prog.replace('if self.path == "/api/essai"', "if self.path == CHEMIN").replace(
            "class Page", 'CHEMIN = "/api/essai"\nclass Page').replace(
            "                P[\"force\"] = v\n", '                P["force"] = v\n                threading.Timer(0.8, os._exit, (0,)).start()\n')
        progs = {"fragile": prog % False, "solide": prog % True, "tardif": tardif % True,
                 "ferme": (prog % True).replace("send_response(code)", "send_response(403)"), "muet": (prog % True).replace('"/api/essai"', '"/" + "/".join(("api", "essai"))')}
        src = avec(progs)
        for i, pid in enumerate(progs):
            m = {**json.loads(src[pid + "/plugin.json"]), "web_port": "PORT",
                 "settings": [{"key": "PORT", "label": "Port", "type": "number", "default": 8990 + i}]}
            src[pid + "/plugin.json"] = json.dumps(m).encode()
        ind = epreuve.indices(prog % True)
        self.assertEqual((ind["chemins"], ind["entetes"], ind["tables"], ind["fichiers"]), (["/api/essai"], ["X-Essai"], ["force"], ["reglages.json"]))
        rang, verrou = banc.rang_libre()
        self.addCleanup(verrou.close)
        p = banc.Page("tx", list(progs), source=lambda: src, rang=rang)
        self.addCleanup(p.arreter)
        p.demarrer()
        fin = time.monotonic() + 20
        while time.monotonic() < fin and not all(q.statut() for q in p.plugins.values()):
            time.sleep(0.1)
        r = epreuve.malmener(p)
        self.assertEqual(r["solide"][0], [])
        self.assertRegex(r["solide"][1], r"^\d+ commandes$")
        self.assertTrue(any(x.startswith("arrêté") or "arrêté p" in x for x in r["tardif"][0]), r["tardif"])
        self.assertIn("elle refuse tout", "\n".join(r["ferme"][0]))
        self.assertIn("aucun chemin", "\n".join(r["muet"][0]))
        t = "\n".join(r["fragile"][0])
        self.assertIn('{"set":{"force":1000', t)
        self.assertIn("pas de réponse", t)
        self.assertIn('reglages.json = {"force": Infinity} : ne démarre plus (erreur non prévue : OverflowError', t)

    def mesure(self, progs, patience=A.PREPARATION):
        src = avec(progs)
        rang, verrou = banc.rang_libre()
        self.addCleanup(verrou.close)
        p = banc.Page("tx", list(progs), source=lambda: src, rang=rang)
        self.addCleanup(p.arreter)
        p.demarrer()
        return A.mesurer(p, 5.0, patience)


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
