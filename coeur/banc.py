"""Le banc : tous les plugins ensemble, sans Pi, sur un faux AudioPiTx et un faux AudioPiRx.

Chaque projet a sa fausse page web (mêmes adresses, mêmes droits, mêmes réglages et bornes que la vraie, d'après son
contrat) et son faux moteur (niveaux et flux audio, au même format). Les plugins sont les vrais, dans leur version générée,
chacun dans son programme, avec ses dossiers à lui. Ce que la vraie page refuserait ou ignorerait est noté comme un défaut.

Le banc ne remplace pas un essai sur un Pi : ni matériel, ni systemd, ni droits réduits, ni charge."""
import array, json, math, mmap, os, re, shutil, socket, struct, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import contrat
from .controle import ports
from .source import HOTES, Erreur, ecrire, fiche, generer, lire, plugins, sources

ICI = os.path.dirname(os.path.abspath(__file__))
PORT = {"tx": 8800, "rx": 8801}             # la fausse page de chaque projet (+2 par banc déjà lancé)
DECALAGE = {"tx": 0, "rx": 100}             # pages des plugins : les deux projets à la fois sur un même PC (+200 par banc)
VERROU = 8890                               # port tenu par chaque banc en marche, un par rang
FREQ, TAILLE = 48000, 1 << 17               # flux audio : trames de l'anneau
SYSTEME = {"fcntl", "termios", "grp", "pwd", "spwd"}        # modules que Windows n'a pas


def seul(s):
    """Port pour ce programme seul : sans cela, Windows laisse un second banc prendre le même."""
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        seul(self.socket)
        super().server_bind()


def rang_libre():
    """(rang de ce banc sur ce PC, verrou à fermer à la fin) : plusieurs chantiers peuvent avoir chacun le leur."""
    for n in range(5):
        s = socket.socket()
        seul(s)
        try:
            s.bind(("127.0.0.1", VERROU + n))
            return n, s
        except OSError:
            s.close()
    raise Erreur("cinq bancs tournent déjà")


def remplacer(p, donnees):
    """Écriture d'un coup ; sous Windows, un lecteur peut tenir le fichier un instant."""
    tmp = p + ".banc"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(donnees)
    for _ in range(50):
        try:
            return os.replace(tmp, p)
        except PermissionError:
            time.sleep(0.005)


class Moteur(threading.Thread):
    """Faux moteur audio : un son qui bat deux fois par seconde, dans l'anneau partagé (engine/audiobus.h) et les niveaux."""

    def __init__(self, page):
        super().__init__(daemon=True)
        self.page, self.fin, self.abime = page, threading.Event(), False
        nom = page.nom.lower()
        self.niveau = os.path.join(page.dossier, "shm", nom + "-level")
        self.flux = os.path.join(page.dossier, "audio")
        with open(self.flux, "wb") as f:
            f.truncate(4096 + TAILLE * 8)
        with open(self.flux, "r+b") as f:
            self.mm = mmap.mmap(f.fileno(), 0)
        onde = [math.exp(-6 * (i % (FREQ // 2)) / FREQ) * (0.35 * math.sin(2 * math.pi * 110 * i / FREQ)
                + 0.1 * math.sin(2 * math.pi * 2500 * i / FREQ)) for i in range(FREQ)]
        moyenne, son = sum(onde) / FREQ, array.array("i")
        for v in onde:                      # sans composante continue : le plugin d'analyse la signalerait
            son.extend((int((v - moyenne) * 0x7FFFFF) << 8, int((v - moyenne) * 0.8 * 0x7FFFFF) << 8))
        self.son = son.tobytes()
        self.pos = 0
        struct.pack_into("<8sIIIIIIII", self.mm, 0, b"APXBUS1\0", 1, 4096, FREQ, 2, 4, 24, TAILLE, 4096)
        self.publier(1)
        self.niveaux()

    def publier(self, etat):
        t = time.monotonic_ns()
        struct.pack_into("<IIqqIIII", self.mm, 40, 0, self.pos & 0xFFFFFFFF, t, t, etat, 0, 0, os.getpid())

    def niveaux(self):
        v = [[-8.5, -20.0, 0], [-10.4, -22.0, 0]]
        d = {"t": time.time(), "version": "banc", "rate": FREQ, "bits": 24, "ch": 2, "stall": 0, "in": v, "out": v,
             "eq": dict(self.page.eq), "source": "test"}
        z = self.page.zones
        if z:
            d["sources"] = [{"name": x, "state": "sound" if x in ("sendspin", "vban") else "idle"} for x in
                            ("vban", "snapcast", "airplay", "dlna", "bluetooth", "sendspin")]
            d["zones"] = [{"zone": n, "on": int(n <= 2), "source": "sendspin", "pref": z[f"zone{n}_source"], "in": v,
                           "volume_db": z[f"zone{n}_volume_db"], "mix": "", "mix_pref": z[f"zone{n}_mix_source"], "mix2": "",
                           "mix2_pref": z[f"zone{n}_mix2_source"], "eq": z[f"zone{n}_eq"], "lim_on": z[f"zone{n}_lim"], "lim": 0.0,
                           **{k: z[f"zone{n}_{k}"] for k in ("mix_a_db", "mix_b_db", "mix_c_db", "mix_b_on", "mix_c_on")}}
                          for n in range(1, 5)]
        remplacer(self.niveau, json.dumps(d))

    def intact(self):
        """L'anneau contient-il toujours ce que ce moteur y a écrit ? (un plugin n'a qu'à le lire)"""
        fin = self.pos - FREQ // 10         # loin de l'écriture en cours
        for pos in range(max(0, fin - TAILLE // 2), fin, 1024):
            a, b = pos % FREQ, pos % TAILLE
            if a + 64 < FREQ and b + 64 < TAILLE and self.mm[4096 + b * 8:4096 + (b + 64) * 8] != self.son[a * 8:(a + 64) * 8]:
                return False
        return self.mm[:8] == b"APXBUS1\0"

    def run(self):
        depart, tour = time.monotonic(), 0
        while not self.fin.wait(0.02):
            voulu = int((time.monotonic() - depart) * FREQ)
            while self.pos < voulu:
                a, b = self.pos % FREQ, self.pos % TAILLE
                n = min(voulu - self.pos, FREQ - a, TAILLE - b)
                self.mm[4096 + b * 8:4096 + (b + n) * 8] = self.son[a * 8:(a + n) * 8]
                self.pos += n
            self.publier(1)
            tour += 1
            if tour % 3 == 0:
                self.niveaux()
            if tour % 20 == 0 and not self.intact():        # relu souvent : ce moteur récrit tout l'anneau en moins de 3 s
                self.abime = True
        self.publier(0)


class Plugin:
    def __init__(self, page, pid):
        self.page, self.pid = page, pid
        self.dossier = os.path.join(page.dossier, "plugins", pid)
        self.run, self.etat = (os.path.join(page.dossier, x, f"{page.nom.lower()}-plugin-{pid}") for x in ("run", "etat"))
        self.jeton, self.proc, self.debut = f"banc-{page.hote}-{pid}", None, 0.0
        self.journal = os.path.join(page.dossier, "journal", pid + ".log")
        for d in (self.run, self.etat, os.path.dirname(self.journal)):
            os.makedirs(d, exist_ok=True)

    def lancer(self):
        self.m = json.loads(lire(os.path.join(self.dossier, "plugin.json")))
        N, p = self.page.nom.upper(), self.page
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AUDIOPI", "PYTHON"))}
        env.update({s["key"]: str(int(v) if isinstance(v, bool) else v) for s in self.m.get("settings") or ()
                    for v in [s.get("default")] if v is not None})
        self.port = ports(self.m)
        if self.port:
            self.port += DECALAGE[p.hote] + 200 * p.rang
            if isinstance(self.m["web_port"], str):
                env[self.m["web_port"]] = str(self.port)
        env.update({"PYTHONPATH": os.path.join(p.dossier, "lib"), "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
                    "PYTHONDONTWRITEBYTECODE": "1", "STATE_DIRECTORY": self.etat, "RUNTIME_DIRECTORY": self.run,
                    "BANC_RESEAU": "1" if p.reseau else "0",
                    N + "_PLUGIN_ID": self.pid, N + "_PLUGIN_DIR": self.dossier, N + "_SHM": os.path.join(p.dossier, "shm"),
                    N + "_BUS": os.path.join(p.dossier, "audio"), N + "_API": f"http://127.0.0.1:{p.port}",
                    N + "_API_TOKEN": self.jeton if self.m.get("api") else "", N + "_USB_STATE": os.path.join(p.dossier, "usb.json"),
                    N + "_USB_MOUNT": os.path.join(p.dossier, "usb"), N + "_WEB_AUTH": os.path.join(p.dossier, "web-auth")})
        py = sys.executable
        if os.name == "nt" and sys._base_executable != py:      # environnement virtuel : son python.exe n'est qu'un lanceur, le vrai
            env["__PYVENV_LAUNCHER__"], py = py, sys._base_executable           # programme serait un autre, ni mesuré ni arrêté
        exe = [py if self.m["exec"][0] == "python3" else self.m["exec"][0], *self.m["exec"][1:]]
        self.debut = time.time()
        with open(self.journal, "ab") as j:
            self.proc = subprocess.Popen(exe, cwd=self.dossier, env=env, stdout=j, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

    def arreter(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()

    def statut(self):
        """État publié par ce lancement du plugin, ou None."""
        try:
            s = json.loads(lire(os.path.join(self.run, "status.json")) or b"null")
            return s if s and s["t"] >= self.debut - 1 else None
        except (OSError, ValueError, KeyError):
            return None

    def fin_journal(self, n=30):
        return (lire(self.journal) or b"").decode("utf-8", "replace").splitlines()[-n:]

    def action(self, act):
        self.page.commandes.add(self.pid)
        remplacer(os.path.join(self.run, "cmd"), act)

    def manque(self):
        """Module ou paquet déclaré, absent de ce PC et cause de l'arrêt : il ne peut pas tourner ici, ce n'est pas un défaut."""
        t = "\n".join(self.fin_journal(8))
        m = re.search(r"^Programme ([\w.-]+) absent", t, re.M)
        if m and m.group(1) in (self.m.get("apt") or ()) and not shutil.which(m.group(1)):
            return m.group(1)
        m = re.search(r"No module named '([\w.]+)'", t)
        locaux = {f[:-3] for f in os.listdir(self.dossier) if f.endswith(".py")}
        return m.group(1) if m and m.group(1) not in locaux and (m.group(1) in SYSTEME or os.path.isfile(
            os.path.join(self.dossier, "requirements.txt")) or m.group(1) == "numpy") else None


class Page:
    """Fausse page web d'un projet : /api/eq, /api/siren, /api/zones, /api/plugins, /api/auth, /api/storage."""

    def __init__(self, hote, voulus, reseau=False, source=sources, rang=0):
        self.hote, self.nom, self.voulus, self.reseau, self.source, self.rang = hote, HOTES[hote], voulus, reseau, source, rang
        self.port, self.c, self.verrou = PORT[hote] + 2 * rang, contrat.charger(hote), threading.RLock()
        self.dossier = tempfile.mkdtemp(prefix=f"banc-{hote}-")
        self.eq = {k: v[2] for k, v in self.c["eq"].items()}
        self.zones = {k: v[2] for k, v in self.c["zones"].items()}
        self.chip = False
        self.appels, self.ecrits, self.commandes = {}, {}, set()       # par plugin : requêtes, réglages écrits, actions demandées
        self.refus = {}                     # plugin -> ce que la vraie page aurait refusé ou ignoré
        os.makedirs(os.path.join(self.dossier, "shm"))
        remplacer(os.path.join(self.dossier, "usb.json"), '{"state": "none"}')
        self.fichiers = {}
        self.generer()
        for m in {x for pid in voulus for x in json.loads(lire(os.path.join(self.dossier, "plugins", pid, "plugin.json"))).get("dsp") or ()}:
            for k in self.c["eq_page"]:     # traitement du plugin en service, comme le fait la page
                if k.split("_")[0] in {"peq": "eq", "geq10": "geq", "filter": "flt", "echo": "fx", "delay": "dly", "siren": "sir",
                                       "mixer": "mix"}.get(m, m):
                    self.eq[k] = 1
        self.plugins = {p: Plugin(self, p) for p in voulus}
        page = self

        class Requete(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                page.servir(self, "GET", None)

            def do_POST(self):
                b = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    page.servir(self, "POST", json.loads(b or b"{}"))
                except ValueError:
                    self.send_error(400)
        try:
            self.srv = Serveur(("127.0.0.1", self.port), Requete)
        except OSError as e:
            raise Erreur(f"port {self.port} pris : un autre programme s'en sert ({e})") from None
        self.moteur = Moteur(self)

    def generer(self):
        """Écrit la version générée ; renvoie les plugins changés (tous si le SDK l'est)."""
        self.src = self.source()
        f = generer(self.hote, self.src, ("livre", "essai"), self.voulus)
        lib = {r.split("/", 1)[1]: b for r, b in f.items() if r.startswith("sdk/")}
        bus = self.nom.lower() + "_bus.py"
        lib[bus] = lire(os.path.join(contrat.DOSSIER, bus))
        lib["sitecustomize.py"] = lire(os.path.join(ICI, "banc_plugin.py"))
        neuf = {**{"plugins/" + r: b for r, b in f.items() if not r.startswith("sdk/")}, **{"lib/" + r: b for r, b in lib.items()}}
        change = {r for r in set(neuf) | set(self.fichiers) if neuf.get(r) != self.fichiers.get(r)}
        ecrire(self.dossier, {r: neuf[r] for r in change if r in neuf})
        self.fichiers = neuf
        return set(self.voulus) if any(r.startswith("lib/") for r in change) else {r.split("/")[1] for r in change}

    def demarrer(self):
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.moteur.start()
        for p in self.plugins.values():
            p.lancer()

    def arreter(self):
        for p in self.plugins.values():
            p.arreter()
        self.moteur.fin.set()
        self.srv.shutdown()
        self.srv.server_close()
        if self.moteur.is_alive():
            self.moteur.join(2)
        self.moteur.mm.close()
        shutil.rmtree(self.dossier, ignore_errors=True)

    # ------------------------------------------------------------ requêtes
    def servir(self, h, methode, corps):
        chemin = h.path.split("?")[0]
        if (h.headers.get("Host") or "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
            return self.repondre(h, 403, b"{}", "application/json")
        jeton = h.headers.get(f"X-{self.nom}-Token")
        qui = next((p for p in self.plugins.values() if p.jeton == jeton), None)
        try:
            if chemin == "/api/auth":
                rep = {"ok": True}
            elif chemin in ("/", "/banc.json", "/banc/action", "/banc/relancer"):
                return self.tableau(h, methode, chemin, corps)
            else:
                rep = self.api(qui, methode, chemin, corps)
            code = 200
        except Erreur as e:
            code, rep = 400, {"error": str(e)}
            with self.verrou:
                self.refus.setdefault(qui.pid if qui else "?", []).append(f"{methode} {chemin} : {e}")
        self.repondre(h, code, json.dumps(rep, ensure_ascii=False).encode(), "application/json")

    @staticmethod
    def repondre(h, code, b, sorte):
        try:
            h.send_response(code)
            h.send_header("Content-Type", sorte + "; charset=utf-8")
            h.send_header("Content-Length", str(len(b)))
            h.send_header("Cache-Control", "no-store")
            h.end_headers()
            h.wfile.write(b)
        except OSError:
            pass

    def api(self, qui, methode, chemin, corps):
        droit = {(m, p): d for m, p, d in self.c["adresses"]}.get((methode, chemin))
        if droit is None:
            raise Erreur("adresse fermée aux plugins")
        if qui is None:
            raise Erreur("appel sans jeton (« api » absent de plugin.json ?)")
        if droit not in (qui.m.get("api") or []):
            raise Erreur(f"droit « {droit} » non déclaré")
        with self.verrou:
            self.appels[qui.pid] = self.appels.get(qui.pid, 0) + 1
            if methode == "POST" and qui.pid not in self.commandes:         # personne ne le lui a demandé
                self.ecrits.setdefault(qui.pid, []).append(f"{chemin} {', '.join(map(str, corps or {}))}")
            if chemin == "/api/eq":
                for k, v in (corps or {}).items():
                    b = self.c["eq"].get(k)
                    if b is None:
                        raise Erreur(f"réglage « {k} » inconnu, la vraie page l'ignorerait")
                    if k in self.c["eq_page"]:
                        raise Erreur(f"réglage « {k} » : écrit par la page seule")
                    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                        raise Erreur(f"réglage « {k} » : nombre attendu, reçu {v!r}")
                    if not b[0] <= v <= b[1]:
                        raise Erreur(f"réglage « {k} » : {v} hors des bornes {b[0]} à {b[1]}")
                    self.eq[k] = v
                return dict(self.eq)
            if chemin == "/api/zones":
                for k, v in (corps or {}).items():
                    if k not in self.zones:
                        raise Erreur(f"réglage de zone « {k} » inconnu")
                    sorte, bornes, _ = self.c["zones"][k]
                    if sorte == "choice" and v not in bornes or sorte == "num" and not bornes[0] <= v <= bornes[1]:
                        raise Erreur(f"réglage de zone « {k} » : {v!r} refusé ({bornes})")
                    self.zones[k] = v
                return {"zones": 2, **self.zones}
            if chemin == "/api/siren":
                c = corps or {}
                if "chip" in c:
                    self.chip = not self.chip if c.get("mode") == "toggle" else c.get("mode") not in ("stop", None)
                on = bool(c.get("gate") or c.get("toggle"))
                return {"gate": on, "mode": c.get("mode") if on else None, "left": 2.0 if on else 0.0, "chip": self.chip,
                        **{k: v for k, v in self.eq.items() if k.startswith("chp_")}}
            if chemin == "/api/storage":
                return {"state": "none"}
            if methode == "POST":           # /api/plugins : commander un autre plugin
                autre = self.plugins.get(corps.get("id"))
                if autre is None:
                    raise Erreur(f"plugin « {corps.get('id')} » non installé")
                act = corps.get("command")
                if corps.get("action") != "command":
                    raise Erreur(f"« {corps.get('action')} » : seules les commandes sont ouvertes aux plugins")
                if act not in [a["id"] for a in autre.m.get("actions") or ()]:
                    raise Erreur(f"action « {act} » inconnue de « {autre.pid} »")
                autre.action(act)
                return {"ok": True}
            return {"plugins": [{"id": p.pid, "name": p.m["name"], "version": p.m["version"], "enabled": True,
                                 "active": p.proc.poll() is None, "actions": [a["id"] for a in p.m.get("actions") or ()],
                                 "status": p.statut()} for p in self.plugins.values()]}

    def tableau(self, h, methode, chemin, corps):
        # page du banc : seule cette page peut commander (aucun autre site ouvert dans le navigateur)
        if methode == "POST":
            p = self.plugins.get((corps or {}).get("id"))
            if p is None or h.headers.get("X-Banc") != "1":
                return self.repondre(h, 400, b"{}", "application/json")
            if chemin == "/banc/relancer":
                p.arreter()
                p.lancer()
            elif corps.get("action") in [a["id"] for a in p.m.get("actions") or ()]:
                p.action(corps["action"])
            return self.repondre(h, 200, b"{}", "application/json")
        if chemin == "/":
            return self.repondre(h, 200, lire(os.path.join(ICI, "banc.html")), "text/html")
        d = {"projet": self.nom, "autre": [[HOTES[x], PORT[x] + 2 * self.rang] for x in HOTES if x != self.hote], "plugins": [
            {"id": p.pid, "nom": p.m["name"], "version": p.m["version"], "tourne": p.proc.poll() is None, "manque": p.manque() if
             p.proc.poll() is not None else None, "statut": p.statut(), "page": p.port, "actions": p.m.get("actions") or [],
             "refus": self.refus.get(p.pid, [])[-5:], "journal": p.fin_journal(12)} for p in self.plugins.values()]}
        self.repondre(h, 200, json.dumps(d, ensure_ascii=False).encode(), "application/json")


def verifier(page, dire=print):
    """Chaque plugin tourne, publie son état, sert sa page et accepte toutes ses actions, les autres tournant aussi."""
    def attendre(cond, s):
        fin = time.monotonic() + s
        while time.monotonic() < fin:
            if cond():
                return True
            time.sleep(0.1)
        return bool(cond())

    def un(p):
        mort = lambda: p.proc.poll() is not None                          # noqa: E731
        attendre(lambda: mort() or p.statut(), 25)
        if p.manque():
            res[p.pid] = ("SAUTÉ", f"{p.manque()} absent de ce PC")
            return
        if mort():
            res[p.pid] = ("ÉCHEC", f"arrêté (code {p.proc.returncode})")
            return
        bad = [] if p.statut() else ["aucun état publié en 25 s"]
        if p.port:
            def sert():
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{p.port}/", timeout=5) as r:
                        return r.status == 200 and b"<title" in r.read()
                except (OSError, urllib.error.URLError):
                    return False
            if not attendre(sert, 15):
                bad.append(f"page muette sur le port {p.port}")
        n = 0
        for a in p.m.get("actions") or ():
            p.action(a["id"])
            if not attendre(lambda: mort() or not os.path.exists(os.path.join(p.run, "cmd")), 10):
                bad.append(f"action « {a['id']} » jamais lue")
                break
            if mort():
                bad.append(f"arrêté par l'action « {a['id']} »")
                break
            n += 1
            time.sleep(0.15)
        time.sleep(1.5)
        if mort() and not bad:
            bad.append(f"arrêté (code {p.proc.returncode})")
        bad += [x for x in dict.fromkeys(page.refus.get(p.pid, []))]
        trace = [x for x in p.fin_journal(400) if x.startswith("Traceback")]
        if trace:
            bad.append("erreur Python dans le journal")
        s = p.statut() or {}
        res[p.pid] = ("ÉCHEC", " ; ".join(bad)) if bad else ("ok", f"{s.get('text', '')}"[:60] + (f", {n} action(s)" if n else "")
                                                               + (f", page {p.port}" if p.port else ""))
    res = {}
    fils = [threading.Thread(target=un, args=(p,)) for p in page.plugins.values()]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    if page.refus.get("?"):
        res["?"] = ("ÉCHEC", " ; ".join(dict.fromkeys(page.refus["?"])))
    rates = 0
    dire(f"== {page.nom}, {len(page.plugins)} plugin(s) ensemble")
    for pid, (r, texte) in sorted(res.items()):
        dire(f"{r:6}{pid:16}{texte}")
        if r == "ÉCHEC":
            livre = pid == "?" or fiche(page.src, pid)[page.hote] == "livre"
            rates += livre
            if not livre:
                dire("      (en essai dans ce projet : remarque, pas une erreur)")
            if pid in page.plugins:
                dire("\n".join("      | " + x for x in page.plugins[pid].fin_journal(12)))
    return rates


def lancer(hotes, voulus, essai=False, reseau=False, source=sources):
    src = source()
    inconnus = set(voulus) - set(plugins(src))
    if inconnus:
        raise Erreur(f"plugin inconnu : {', '.join(sorted(inconnus))}")
    pages = []
    rang, verrou = rang_libre()
    try:
        for h in hotes:
            ids = [p for p in plugins(src) if (not voulus or p in voulus) and fiche(src, p)[h] != "absent"]
            if ids:
                pages.append(Page(h, ids, reseau, source, rang))
        if not pages:
            raise Erreur("aucun de ces plugins n'est prévu pour ce projet")
        for p in pages:
            p.demarrer()
        if essai:
            sorties = [[] for _ in pages]
            comptes = [0] * len(pages)
            fils = [threading.Thread(target=lambda i=i, p=p: comptes.__setitem__(i, verifier(p, sorties[i].append))) for i, p in enumerate(pages)]
            for f in fils:
                f.start()
            for f in fils:
                f.join()
            print("\n".join("\n".join(s) for s in sorties))
            print(f"\n{sum(comptes)} échec(s)" if sum(comptes) else "\nTout est bon")
            return int(bool(sum(comptes)))
        for p in pages:
            print(f"{p.nom} : http://127.0.0.1:{p.port}/  ({', '.join(p.plugins)})")
        print("Réseau " + ("ouvert" if reseau else "coupé pour les plugins (--reseau pour l'ouvrir)") + ". Un plugin est relancé quand sa "
              "source change. Ctrl+C pour arrêter.")
        while True:
            time.sleep(1)
            for p in pages:
                try:
                    change = p.generer()
                except (Erreur, OSError) as e:
                    print("Source pas prête :", e)
                    continue
                for pid in sorted(change & set(p.plugins)):
                    p.plugins[pid].arreter()
                    try:
                        p.plugins[pid].lancer()
                        print(f"{time.strftime('%H:%M:%S')}  {p.nom} : {pid} relancé")
                    except (ValueError, OSError) as e:
                        print(f"{p.nom} : {pid} pas relancé : {e}")
    finally:
        for p in pages:
            p.arreter()
        verrou.close()

