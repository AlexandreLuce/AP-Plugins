"""Essais de la coordination : un faux AudioPiTx et un faux AudioPiRx à côté d'une copie de ce dépôt, avec leurs origines.
python tests/test_coordination.py"""
import json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from coeur import contrat, source  # noqa: E402

MAJ = """import json, sys
v = {p: 1 for p in ()}
if "--manifest" in sys.argv:
    open(sys.argv[-1], "w").write("{}\\n")
"""


def moteur(*plugins):
    return "".join(f'#include "../plugins/{p}/{p}.h"\n' for p in plugins) + "int main(void) { return 0; }\n"


def faux_projet(h):
    """Ce que le cœur lit d'un projet : ses listes, tirées du contrat."""
    c, n = contrat.charger(h), source.HOTES[h].lower()
    eq = {k: (k, *v) for k, v in c["eq"].items()}
    zones = {k: (k, *v) for k, v in c["zones"].items()}
    essai = ("tools" if h == "tx" else "tests") + "/test_ap_plugins.py"
    return {f"web/{n}_plugins.py": "".join(f"{k.upper()} = {c[k.lower()]!r}\n" for k in ("APIS", "DSP", "HARDWARE", "STORAGE", "GROUPS",
                                                                                      "CATEGORIES") if k.lower() in c) + f"APIS = {c['api']!r}\n",
            f"web/{n}_web.py": f"EQ = {eq!r}\nEQ_SERVER = {c['eq_page']!r}\nDSPDEF = {zones!r}\nZONE_KEYS = {sorted(zones)!r}\n\n\n"
                               f"class H:\n    PLUGIN_API = { {(m, p): d for m, p, d in c['adresses']}!r}\n",
            f"web/{n}_update.py": MAJ, essai: "", "engine/moteur.c": moteur(*c["moteur"])}


class Coordination(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.haut = t.name
        o = os.path.join(t.name, "origines")
        for x in ("coeur", "plugins", "sdk", "tools", "integration"):
            shutil.copytree(os.path.join(ROOT, x), os.path.join(o, "AP-Plugins", x), ignore=shutil.ignore_patterns("__pycache__"))
        for h, nom in source.HOTES.items():
            source.ecrire(os.path.join(o, nom), {r: b.encode() for r, b in faux_projet(h).items()})
        for nom in ("AP-Plugins", *source.HOTES.values()):
            ici = os.path.join(o, nom)
            self.git(ici, "init", "-q", "-b", "main")
            self.git(ici, "config", "receive.denyCurrentBranch", "ignore")
            self.valider(ici)
            self.git(t.name, "clone", "-q", ici, os.path.join(t.name, nom))
            for k, v in (("user.name", "essai"), ("user.email", "essai@localhost"), ("core.autocrlf", "false")):
                self.git(os.path.join(t.name, nom), "config", k, v)
        self.d, self.tx, self.rx = (os.path.join(t.name, x) for x in ("AP-Plugins", "AudioPiTx", "AudioPiRx"))

    def git(self, ici, *a):
        r = subprocess.run(["git", "-C", ici, "-c", "user.name=essai", "-c", "user.email=essai@localhost", "-c", "core.autocrlf=false", *a],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def valider(self, ici, m="essai"):
        self.git(ici, "add", "-A")
        self.git(ici, "commit", "-q", "-m", m)

    def apx(self, *a, ici=None):
        r = subprocess.run([sys.executable, os.path.join(ici or self.d, "tools", "apx.py"), *a], capture_output=True, text=True,
                           encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1"))
        return r.returncode, r.stdout + r.stderr

    def approuver(self, ici):
        """Comme « approuver », sans l'examen (test_approbation.py)."""
        prog = ("import json; from coeur import approbation as A, source as S; s = S.sources(); a = A.lues()\n"
                "for h in S.HOTES:\n    f = S.generer(h, s)\n    for p in {r.split('/')[0] for r in f}:\n"
                "        a.setdefault(p, {})[h] = {'version': '?', 'empreinte': A.empreinte(p, f)}\n"
                "open(A.FICHIER, 'w', encoding='utf-8').write(json.dumps(a))\n")
        r = subprocess.run([sys.executable, "-c", prog], cwd=ici, capture_output=True, text=True, env=dict(os.environ, PYTHONUTF8="1"))
        self.assertEqual(r.returncode, 0, r.stderr)

    def version(self, ici, pid, v):
        p = os.path.join(ici, "plugins", pid, "plugin.json")
        m = json.loads(source.lire(p))
        m["version"] = v
        source.ecrire(ici, {f"plugins/{pid}/plugin.json": json.dumps(m, ensure_ascii=False).encode()})

    def test_livrer(self):
        """Une mise à jour part de main, dans un dossier à part, et le dossier de travail du projet n'est pas touché."""
        source.ecrire(self.tx, {"web/en_cours.py": b"travail d'une autre session\n"})
        code, t = self.apx("livrer")
        self.assertEqual(code, 0, t)
        for d in (self.tx, self.rx):
            ou = d + "-livraison"
            self.assertTrue(os.path.isfile(os.path.join(ou, "plugins", "delay", "main.py")), t)
            self.assertFalse(os.path.exists(os.path.join(d, "plugins")))
            self.assertEqual(self.git(ou, "rev-list", "--count", "origin/main..HEAD"), "1")
            self.assertEqual(self.git(ou, "status", "--porcelain"), "")
        self.assertFalse(os.path.exists(os.path.join(self.tx + "-livraison", "web", "en_cours.py")))
        self.assertEqual(self.git(os.path.join(self.haut, "origines", "AudioPiTx"), "branch"), "* main")      # rien de poussé
        # poussée, puis fusionnée : à jour, plus rien à garder
        self.assertEqual(self.apx("livrer", "tx", "--pousser")[0], 0)
        self.git(os.path.join(self.haut, "origines", "AudioPiTx"), "merge", "-q", "livraison/ap-plugins")
        code, t = self.apx("livrer", "tx")
        self.assertIn("AudioPiTx : déjà à jour", t)
        self.assertFalse(os.path.exists(self.tx + "-livraison"))
        self.assertIn("AudioPiTx : à jour", self.apx("suite")[1])

    def test_jamais_en_arriere(self):
        """Un projet qui a déjà reçu un travail pas encore publié ici : ni livraison ni dépôt."""
        self.git(self.d, "checkout", "-q", "-b", "plugin/delay")
        self.version(self.d, "delay", "99.0.0")
        self.approuver(self.d)
        self.valider(self.d)
        self.assertEqual(self.apx("deposer", self.rx, "--dossier")[0], 0)
        self.valider(self.rx)
        self.git(self.rx, "push", "-q", "origin", "main")
        code, t = self.apx("livrer", "rx")
        self.assertEqual(code, 1, t)
        self.assertIn("en avance", t)
        self.assertFalse(os.path.exists(self.rx + "-livraison"))
        code, t = self.apx("deposer", self.rx)
        self.assertNotEqual(code, 0)
        self.assertIn("reviendrait en arrière", t)
        self.assertIn('"99.0.0"', source.lire(os.path.join(self.rx, "plugins", "delay", "plugin.json")).decode())
        self.assertIn("AudioPiRx : en avance", self.apx("suite")[1])

    def test_ordre(self):
        """Branches liées : le projet d'abord, ici ensuite ; deux travaux sur les mêmes lignes sont signalés."""
        code, t = self.apx("chantier", "delay", "--projets")
        self.assertEqual(code, 0, t)
        c, lie = os.path.join(self.haut, "AP-Plugins-chantiers", "delay"), self.tx + "-delay"
        self.version(c, "delay", "50.0.0")
        self.valider(c)
        source.ecrire(lie, {"engine/moteur.c": b"/* delai */\n"})
        self.valider(lie)
        self.git(self.d, "checkout", "-q", "-b", "autre")
        self.version(self.d, "delay", "60.0.0")
        self.valider(self.d)
        code, t = self.apx("suite")
        self.assertEqual(code, 0, t)
        etapes = t[t.index("À faire maintenant"):]
        self.assertIn("AudioPiTx : pousser plugin/delay", etapes)
        self.assertLess(etapes.index("AudioPiTx : pousser plugin/delay"), etapes.index("ensuite seulement, ici"))
        self.assertIn("CONFLIT à prévoir entre autre et plugin/delay (delay)", t)
        # le chantier ne se ferme pas tant qu'un projet n'a pas reçu sa part
        self.git(self.d, "push", "-q", "origin", "plugin/delay:main")
        code, t = self.apx("chantier", "delay", "--fermer")
        self.assertIn("pas encore dans le main de AudioPiTx", t)
        self.assertTrue(os.path.isdir(c) and os.path.isdir(lie))
        self.git(lie, "push", "-q", "origin", "HEAD:main")
        code, t = self.apx("chantier", "delay", "--fermer")
        self.assertEqual(code, 0, t)
        self.assertFalse(os.path.isdir(c) or os.path.isdir(lie) or os.path.isdir(self.rx + "-delay"))

    def test_moteur(self):
        """Un plugin dont le son est fait par le moteur n'est pas livré à un projet qui ne le connaît pas."""
        source.ecrire(self.d, {"plugins/delay/delay.h": b""})
        self.version(self.d, "delay", "50.0.0")
        self.valider(self.d)
        self.git(self.d, "push", "-q", "origin", "main")
        code, t = self.apx("livrer")                          # publié sans approbation : rien ne part
        self.assertEqual(code, 1)
        self.assertEqual(t.count("delay : changé depuis son approbation"), 2, t)
        self.assertIn("PAS APPROUVÉ : delay", self.apx("suite")[1])
        self.approuver(self.d)
        self.valider(self.d)
        self.git(self.d, "push", "-q", "origin", "main")
        source.ecrire(self.rx, {"engine/moteur.c": moteur("delay", *contrat.charger("rx")["moteur"]).encode()})
        self.valider(self.rx)
        self.git(self.rx, "push", "-q", "origin", "main")
        code, t = self.apx("livrer")
        self.assertEqual(code, 1)
        self.assertIn("AudioPiTx : rien de livré", t)
        self.assertIn("celui de ce projet ne l'inclut pas", t)
        self.assertTrue(os.path.isfile(os.path.join(self.rx + "-livraison", "plugins", "delay", "delay.h")), t)
        self.assertIn("INCOMPATIBLE : AudioPiTx delay", self.apx("suite")[1])


if __name__ == "__main__":
    unittest.main()
