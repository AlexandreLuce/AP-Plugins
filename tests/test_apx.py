"""Essais de tools/apx.py sur un faux dépôt : blocs, noms, dépôt, refus d'écraser. python tests/test_apx.py"""
import json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import apx  # noqa: E402


def muet(*_):
    pass


class Blocs(unittest.TestCase):
    def test_cotes(self):
        s = "a\n# [tx]\nT\n# [rx]\nR\n# [/]\nb\n  // [rx]\nR2\n  // [/]\n<!-- [tx] -->\nT2\n<!-- [/] -->\n"
        self.assertEqual(apx.choisir(s, "tx"), "a\nT\nb\nT2\n")
        self.assertEqual(apx.choisir(s, "rx"), "a\nR\nb\nR2\n")

    def test_mal_fermes(self):
        for s in ("# [tx]\nT\n", "# [/]\n", "# [tx]\n# [rx]\n# [tx]\n# [/]\n"):
            with self.assertRaises(apx.Erreur):
                apx.choisir(s, "tx")

    def test_noms(self):
        self.assertEqual(apx.nommer("AudioPiXx audiopixx AUDIOPIXX", "rx"), "AudioPiRx audiopirx AUDIOPIRX")

    def test_source(self):
        self.assertEqual(apx.controler(), [])


class Depot(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = t.name
        os.makedirs(os.path.join(self.d, "web"))
        open(os.path.join(self.d, "web", "audiopirx_plugins.py"), "w").close()
        apx.deposer(self.d, dire=muet)
        self.f = os.path.join(self.d, "plugins", "delay", "main.py")

    def ecrire(self, p, s):
        with open(p, "w", encoding="utf-8") as f:
            f.write(s)

    def test_a_jour(self):
        self.assertEqual(apx.comparer(self.d)[2], {})
        self.assertTrue(os.path.isfile(os.path.join(self.d, "plugins", "sdk", "audiopirx_plugin.py")))
        self.assertFalse(os.path.exists(os.path.join(self.d, "plugins", "midi", "lang")))

    def test_modifie_la_bas(self):
        self.ecrire(self.f, "# correction faite dans le projet\n")
        with self.assertRaises(apx.Erreur):
            apx.deposer(self.d, dire=muet)
        self.assertIn("correction", apx.lire(self.f).decode())
        apx.deposer(self.d, force=True, dire=muet)
        self.assertEqual(apx.comparer(self.d)[2], {})

    def test_source_en_avance(self):
        """Fichier resté tel que déposé, source changée depuis : mis à jour sans --force."""
        self.ecrire(self.f, "# ancienne version\n")
        p = os.path.join(self.d, "plugins", apx.SUIVI)
        note = json.loads(apx.lire(p))
        note["fichiers"]["delay/main.py"] = apx.empreinte(apx.lire(self.f))
        self.ecrire(p, json.dumps(note))
        apx.deposer(self.d, dire=muet)
        self.assertEqual(apx.comparer(self.d)[2], {})

    def test_plugin_propre_au_projet(self):
        """Un plugin que la source ne connaît pas n'est ni signalé ni touché."""
        p = os.path.join(self.d, "plugins", "zerotier")
        os.makedirs(p)
        self.ecrire(os.path.join(p, "main.py"), "x = 1\n")
        self.assertEqual(apx.comparer(self.d)[2], {})
        apx.deposer(self.d, force=True, dire=muet)
        self.assertEqual(apx.lire(os.path.join(p, "main.py")), b"x = 1\n")


if __name__ == "__main__":
    unittest.main()
