"""Essais du cœur : fiches, contrats, contrôle, chantiers, banc. python tests/test_coeur.py"""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from coeur import banc, contrat, controle, depot, source  # noqa: E402


def muet(*_):
    pass


def essai(src=None, **fichiers):
    """La source, plus un plugin « essayeur » livré partout ; None retire un fichier."""
    m = {"id": "essayeur", "name": "Essayeur", "version": "1.0.0", "category": "control", "exec": ["python3", "main.py"]}
    m.update(fichiers.pop("manifeste", {}))
    out = dict(src or source.sources())
    out.update({"essayeur/plugin.json": json.dumps(m).encode(), "essayeur/image.svg": b"<svg/>",
                "essayeur/main.py": fichiers.pop("main", "import audiopixx_plugin as ap\n").encode(),
                "essayeur/ap.json": json.dumps(fichiers.pop("fiche", {"tx": "livre", "rx": "livre"})).encode()})
    return out


class Fiches(unittest.TestCase):
    def test_livraison(self):
        src = essai(fiche={"tx": "livre", "rx": "essai"})
        self.assertIn("essayeur/main.py", source.generer("tx", src))
        self.assertNotIn("essayeur/main.py", source.generer("rx", src))
        self.assertIn("essayeur/main.py", source.generer("rx", src, ("livre", "essai")))
        self.assertFalse([r for r in source.generer("tx", src) if r.endswith("ap.json")])

    def test_sans_fiche(self):
        """Un plugin sans fiche n'est jamais déposé."""
        src = essai()
        del src["essayeur/ap.json"]
        for h in source.HOTES:
            self.assertNotIn("essayeur/main.py", source.generer(h, src))
        self.assertEqual(controle.controler(src)[0], [])

    def test_mal_ecrite(self):
        self.assertIn("ap.json", controle.controler(essai(fiche={"tx": "oui"}))[0][0])


class Controle(unittest.TestCase):
    def erreurs(self, **k):
        return "\n".join(controle.controler(essai(**k))[0])

    def test_bon(self):
        self.assertEqual(self.erreurs(manifeste={"api": ["eq"]}, main="import audiopixx_plugin as ap\nap.set_eq(sir_pitch=500)\n"), "")

    def test_defauts(self):
        for quoi, k in {
            "n'existe pas dans ce SDK": {"main": "import audiopixx_plugin as ap\nap.inventee()\n"},
            "demande le droit « eq »": {"main": "import audiopixx_plugin as ap\nap.set_eq(sir_pitch=500)\n"},
            "réglage « sir_frequence » inconnu": {"manifeste": {"api": ["eq"]},
                                                  "main": "import audiopixx_plugin as ap\nap.set_eq(sir_frequence=500)\n"},
            "n'est pas ouvert aux plugins": {"main": "import audiopixx_plugin as ap\nap.api('POST', '/api/system', {})\n"},
            "AudioPiRx essayeur/plugin.json : « api » « storage »": {"manifeste": {"api": ["storage"]}},
            "AudioPiTx essayeur/plugin.json : « api » « zones »": {"manifeste": {"api": ["zones"]}},
            "le port 8941 est pris par": {"manifeste": {"web_port": 8941}},
            "version « 1.0 »": {"manifeste": {"version": "1.0"}},
            "hors d'un bloc": {"main": "# AudioPiTx\n"},
        }.items():
            with self.subTest(quoi):
                self.assertIn(quoi, self.erreurs(**k))

    def test_regles_du_projet(self):
        """plugin.json est lu par les règles de chaque projet : ce que sa page refuserait est refusé ici (21 boutons passaient)."""
        def boutons(n):
            return {"actions": [{"id": f"a{i}", "label": f"Bouton {i}"} for i in range(n)]}

        def lire(m):
            f = {"essayeur/plugin.json": json.dumps({"id": "essayeur", "name": "Essayeur", "version": "1.0.0", "exec": ["python3", "main.py"],
                                                     **m}).encode(), "essayeur/main.py": b""}
            bad, r = controle.manifeste("essayeur", f, c)
            return "\n".join(bad), "\n".join(r)
        reglage = {"key": "PORT", "label": "Port", "type": "number", "default": 9000}
        for h, nom in source.HOTES.items():
            c = contrat.charger(h)
            self.assertEqual(lire({}), ("", ""))
            limite = next(n for n in range(1, 500) if lire(boutons(n + 1))[0])          # celle du projet
            self.assertGreaterEqual(limite, 16)
            self.assertIn("boutons max", lire(boutons(limite + 1))[0])
            for n, dit in ((limite * 3 // 4, False), (limite * 3 // 4 + 1, True), (limite, True)):          # prévenu avant d'y être
                bad, r = lire(boutons(n))
                self.assertEqual((bad, f"{n} boutons" in r), ("", dit), n)
            for quoi, m in {"action invalide": {"actions": [{"id": "Démarrer"}]}, "« name »": {"name": "x" * 65},
                            "« web_port »": {"web_port": "ABSENT", "settings": [reglage]}, "« exec »": {"exec": []},
                            "« apt »": {"apt": ["paquet; rm"]}, "refusé par": {"settings": [{**reglage, "key": "port"}]}}.items():
                with self.subTest(quoi, projet=nom):
                    self.assertIn(quoi, lire(m)[0])
            self.assertIn("image.svg : trop grande", controle.manifeste("essayeur", {
                **source.generer(h, essai()), "essayeur/image.svg": b" " * (1 << 20)}, c)[0][0])
        e = self.erreurs(manifeste=boutons(limite + 1))         # et le contrôle complet s'en sert, pour chaque projet
        for nom in source.HOTES.values():
            self.assertIn(f"{nom} essayeur : refusé par la page de ce projet", e)

    def test_en_essai(self):
        """Le même défaut dans un plugin en essai n'arrête rien, mais se voit."""
        e, r = controle.controler(essai(manifeste={"api": ["zones"]}, fiche={"tx": "essai", "rx": "livre"}))
        self.assertEqual(e, [])
        self.assertIn("en essai", "\n".join(r))

    def test_contrat(self):
        for h in source.HOTES:
            c = contrat.charger(h)
            self.assertEqual(contrat.differences(c, c), [])
            d = contrat.differences(c, {**c, "api": ["eq"], "eq": {**c["eq"], "sir_freq": [1, 2, 1]}})
            self.assertEqual({x[0] for x in d}, {"api", "eq"})
            # règles changées dans le projet : vues, et suivies aussitôt
            autre = {**c, "manifeste": re.sub(r"len\(acts\) > \d+", "len(acts) > 2", c["manifeste"])}
            self.assertEqual([x[0] for x in contrat.differences(c, autre)], ["manifeste"])
            src = essai(manifeste={"actions": [{"id": f"a{i}"} for i in range(3)]})
            self.assertEqual(controle.controler(src)[0], [])
            self.assertIn("refusé par la page", "\n".join(controle.controler(src, contrats={h: autre})[0]))


class Depot(unittest.TestCase):
    """Un vrai dépôt git dans un dossier temporaire, avec une origine."""

    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        origine, self.d = os.path.join(t.name, "origine"), os.path.join(t.name, "AP-Plugins")
        os.makedirs(origine)
        for x in ("coeur", "plugins", "sdk", "tools", "integration"):
            shutil.copytree(os.path.join(ROOT, x), os.path.join(origine, x), ignore=shutil.ignore_patterns("__pycache__"))
        # tout approuvé, sans l'examen (test_approbation.py) : un plugin qui attend la sienne ne fait échouer que le garant
        prog = ("import json; from coeur import approbation as A, source as S; s = S.sources(); a = {}\n"
                "for h in S.HOTES:\n f = S.generer(h, s)\n"
                " for p in S.versions(f): a.setdefault(p, {})[h] = {'version': S.versions(f)[p], 'empreinte': A.empreinte(p, f), "
                "'date': '2026-01-01', 'motif': 'essai du coeur'}\n"
                "open(A.FICHIER, 'w', encoding='utf-8', newline='\\n').write(json.dumps(a))")
        subprocess.run([sys.executable, "-B", "-c", prog], cwd=origine, check=True, env=dict(os.environ, PYTHONUTF8="1"))
        self.git(origine, "init", "-q", "-b", "main")
        self.git(origine, "add", "-A")
        self.git(origine, "commit", "-q", "-m", "départ")
        self.git(t.name, "clone", "-q", origine, self.d)
        self.haut = t.name

    def git(self, ici, *a):
        subprocess.run(["git", "-C", ici, "-c", "user.name=essai", "-c", "user.email=essai@localhost", "-c", "core.autocrlf=false", *a],
                       check=True, capture_output=True)

    def apx(self, *a, ici=None):
        r = subprocess.run([sys.executable, os.path.join(ici or self.d, "tools", "apx.py"), *a], capture_output=True, text=True,
                           encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1"))
        return r.returncode, r.stdout + r.stderr

    def changer(self, d, rel, avant, apres):
        p = os.path.join(d, *rel.split("/"))
        t = source.lire(p).decode()
        self.assertIn(avant, t)
        source.ecrire(d, {rel: t.replace(avant, apres, 1).encode()})

    def test_chantiers(self):
        c = os.path.join(self.haut, "AP-Plugins-chantiers")
        for pid in ("essai-un", "essai-deux", "delay"):
            code, t = self.apx("chantier", pid)
            self.assertEqual(code, 0, t)
        un, deux, delay = (os.path.join(c, x) for x in ("essai-un", "essai-deux", "delay"))
        self.assertEqual(json.loads(source.lire(os.path.join(un, "plugins", "essai-un", "plugin.json")))["id"], "essai-un")
        code, t = self.apx("controler", ici=un)
        self.assertEqual(code, 0, t)        # le modèle est sain
        # deux chantiers prennent le même port : chacun est bon seul, l'ensemble non
        for d, pid in ((un, "essai-un"), (deux, "essai-deux")):
            self.changer(d, f"plugins/{pid}/plugin.json", '"category"', '"web_port": 8999, "category"')
            self.changer(d, f"plugins/{pid}/ap.json", '"essai"', '"livre"')
            self.assertEqual(self.apx("controler", ici=d)[0], 0)
        code, t = self.apx("controler", "--chantiers")
        self.assertEqual(code, 1, t)
        self.assertIn("le port 8999 est pris", t)
        # même fichier touché par deux chantiers
        for d in (delay, un):
            self.changer(d, "plugins/delay/plugin.json", '"version": "', '"version": "9')
        code, t = self.apx("chantiers")
        self.assertIn("touché par plugin/delay et plugin/essai-un : plugins/delay/plugin.json", t.replace("plugin/essai-un et plugin/delay", "plugin/delay et plugin/essai-un"))
        # du travail non publié n'est jamais retiré
        code, t = self.apx("chantier", "delay", "--fermer")
        self.assertNotEqual(code, 0)
        self.assertIn("non validés", t)
        self.git(delay, "commit", "-aqm", "travail")
        code, t = self.apx("chantier", "delay", "--fermer")
        self.assertIn("pas encore dans", t)
        self.assertTrue(os.path.isdir(delay))
        self.git(delay, "push", "-q", "origin", "HEAD:refs/heads/publie")
        self.git(os.path.join(self.haut, "origine"), "merge", "-q", "publie")
        code, t = self.apx("chantier", "delay", "--fermer")
        self.assertEqual(code, 0, t)
        self.assertFalse(os.path.isdir(delay))

    def test_version_a_augmenter(self):
        self.changer(self.d, "plugins/delay/main.py", '"""', '"""Changé. ')
        code, t = self.apx("controler", "--depuis", "origin/main")
        self.assertEqual(code, 1)
        self.assertIn("delay : changé depuis origin/main", t)
        v = json.loads(source.lire(os.path.join(self.d, "plugins", "delay", "plugin.json")))["version"]
        self.changer(self.d, "plugins/delay/plugin.json", f'"version": "{v}"', '"version": "99.0.0"')
        self.assertEqual(self.apx("controler", "--depuis", "origin/main")[0], 0)

    def test_depose_ce_qui_est_publie(self):
        """Un travail en cours dans le dossier ne part jamais dans un projet, sauf --dossier et --essai."""
        p = os.path.join(self.haut, "AudioPiRx")
        source.ecrire(p, {"web/audiopirx_plugins.py": b""})
        self.changer(self.d, "plugins/delay/main.py", '"""', '"""En cours. ')
        self.assertEqual(self.apx("deposer", p)[0], 0)
        f, note = os.path.join(p, "plugins", "delay", "main.py"), os.path.join(p, "plugins", "ap-plugins.json")
        self.assertNotIn(b"En cours", source.lire(f))
        self.assertFalse(os.path.exists(os.path.join(p, "plugins", "discord")))
        self.assertEqual(self.apx("etat", p)[0], 0)
        self.assertNotIn(b"non_approuves", source.lire(note))
        code, t = self.apx("deposer", p, "--dossier")        # changé, donc plus approuvé
        self.assertNotEqual(code, 0)
        self.assertIn("delay : changé depuis son approbation", t)
        self.assertNotIn(b"En cours", source.lire(f))
        self.assertEqual(self.apx("deposer", p, "--dossier", "--essai")[0], 0)
        self.assertIn(b"En cours", source.lire(f))
        self.assertEqual(json.loads(source.lire(note))["non_approuves"], ["delay"])        # les contrôles du projet le refusent

    def test_depot_d_essai_d_un_plugin_en_essai(self):
        """« essai » : déposé seulement avec --essai, si le moteur du projet l'inclut ou s'il est nommé, et toujours noté non approuvé."""
        p = os.path.join(self.haut, "AudioPiRx")
        source.ecrire(p, {"web/audiopirx_plugins.py": b"", "engine/moteur.c": b'#include "../plugins/son/son.h"\n'})
        for pid in ("son", "calme"):
            source.ecrire(os.path.join(self.d, "plugins"), {
                f"{pid}/plugin.json": json.dumps({"id": pid, "version": "1.0.0"}).encode(), f"{pid}/{pid}.h": b"/* son */\n",
                f"{pid}/ap.json": b'{"tx": "absent", "rx": "essai"}'})
        self.git(self.d, "add", "-A")
        self.git(self.d, "commit", "-qm", "deux plugins en essai")
        self.git(self.d, "push", "-q", "origin", "HEAD:refs/heads/publie")
        self.git(os.path.join(self.haut, "origine"), "merge", "-q", "publie")
        self.git(self.d, "fetch", "-q")

        def la(pid):
            return os.path.exists(os.path.join(p, "plugins", pid, pid + ".h"))

        def note():
            return json.loads(source.lire(os.path.join(p, "plugins", "ap-plugins.json"))).get("non_approuves")
        self.assertEqual(self.apx("deposer", p)[0], 0)
        self.assertEqual((la("son"), la("calme"), note()), (False, False, None))
        code, t = self.apx("deposer", p, "--essai")
        self.assertEqual((code, la("son"), la("calme"), note()), (0, True, False, ["son"]), t)
        self.assertIn("ses contrôles refuseront son", t)
        code, t = self.apx("etat", p)       # ce dépôt d'essai est à jour, et le dit
        self.assertEqual(code, 0, t)
        self.assertIn("pas approuvés : son", t)
        # sans --essai, toujours refusé : ce plugin ne peut pas passer pour livré
        code, t = self.apx("deposer", p)
        self.assertNotEqual(code, 0)
        self.assertIn("ne compilerait plus", t)
        self.assertEqual(note(), ["son"])
        self.assertEqual(self.apx("deposer", p, "--essai", "calme")[0], 0)
        self.assertEqual((la("calme"), note()), (True, ["calme", "son"]))
        for a in (("deposer", p, "calme"), ("deposer", p, "--essai", "delay"), ("deposer", p, "--essai", "inconnu")):
            self.assertNotEqual(self.apx(*a)[0], 0, a)
        # arrivé dans un main sans être noté, il se voit
        self.assertTrue([r for r in depot.comparer(p, source.sources())[2] if r.startswith("son/")])


class Banc(unittest.TestCase):
    PROG = """import audiopixx_plugin as ap, socket, sys, time
ap.status("prêt", True)
for f in (lambda: ap.set_eq(sir_pitch=1e9), lambda: ap.set_eq(sir_pitch=500), lambda: ap.zones()):
    try:
        f()
    except Exception as e:
        print("refus", e, flush=True)
try:
    socket.create_connection(("192.0.2.1", 80), 2)
except OSError as e:
    print("reseau", e, flush=True)
while not ap.stopping.is_set():
    time.sleep(0.1)
"""

    def setUp(self):
        src = essai(manifeste={"api": ["eq"]}, main=self.PROG)
        rang, verrou = banc.rang_libre()
        self.addCleanup(verrou.close)
        self.p = banc.Page("tx", ["essayeur"], source=lambda: src, rang=rang)
        self.addCleanup(self.p.arreter)
        self.p.demarrer()

    def test_deux_bancs(self):
        """Un second banc ne prend ni le rang ni le port du premier."""
        rang, verrou = banc.rang_libre()
        self.addCleanup(verrou.close)
        self.assertNotEqual(rang, self.p.rang)
        with self.assertRaises(OSError):
            banc.Serveur(("127.0.0.1", self.p.port), None)

    def test_page(self):
        """La fausse page refuse ce que la vraie refuserait, et le plugin ne sort pas de ce PC."""
        q = self.p.plugins["essayeur"]
        fin = time.monotonic() + 20
        while "reseau" not in "".join(q.fin_journal()) and time.monotonic() < fin:
            time.sleep(0.1)
        journal, refus = "\n".join(q.fin_journal()), "\n".join(self.p.refus.get("essayeur", []))
        self.assertIn("hors des bornes", refus, journal)
        self.assertEqual(self.p.eq["sir_pitch"], 500)
        self.assertIn("coupé par le banc", journal)
        self.assertEqual(q.statut()["text"], "prêt")
        self.assertEqual(banc.verifier(self.p, muet), 1)
        with self.assertRaises(urllib.error.HTTPError):       # site ouvert dans le navigateur, sous un autre nom
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.p.port}/banc.json", headers={"Host": "ailleurs.test"}))


if __name__ == "__main__":
    unittest.main()
