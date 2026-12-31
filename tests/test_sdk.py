#!/usr/bin/env python3
"""Essai du kit commun (sdk/) sans Pi, dans ses deux versions générées : état publié, préréglages abîmés, accès aux pages des plugins ;
et de l'enregistreur face à une carte SD qui refuse l'écriture.

    python3 tests/test_sdk.py"""
import collections, json, os, subprocess, sys, tempfile, threading, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = 0


def check(ok, what, detail=""):
    global FAILS
    print(("ok    " if ok else "ÉCHEC ") + what + (f"  ({detail})" if detail != "" and not ok else ""))
    FAILS += not ok


def etat(ap):
    ap.status("Lit \udcff.wav", True, data={"n": 1})
    with open(ap.STATUS, encoding="utf-8") as f:
        check(json.load(f)["text"] == "Lit ?.wav", "état : nom au codage abîmé publié avec « ? », le plugin continue")
    rates, abimes, fini = [], [], threading.Event()
    ap.log = lambda *a: rates.append(a)

    def publie(c):
        for i in range(150):
            ap.status(c * (i % 40 * 50))

    def lit():
        while not fini.is_set():
            try:
                with open(ap.STATUS, encoding="utf-8") as f:
                    json.load(f)
            except ValueError as e:
                abimes.append(e)
            except OSError:
                pass
            time.sleep(.001)
    fils, lecteur = [threading.Thread(target=publie, args=(c,)) for c in "ab"], threading.Thread(target=lit)
    for t in (*fils, lecteur):
        t.start()
    for t in fils:
        t.join()
    fini.set()
    lecteur.join()
    check(not abimes, "état : deux fils publient, jamais illisible", len(abimes))
    # Windows (essais) refuse de remplacer un fichier ouvert par le lecteur
    check(os.name == "nt" or not rates, "état : aucune publication perdue", rates[:1])


def prereglages(ap):
    f = os.path.join(ap.STATE_DIR, "presets.json")
    for quoi, txt in (("NaN", '[{"values": {"a": NaN}}]'), ("infini", '[{"values": {"a": 1e999}}]'), ("nombre démesuré", '[{"values": {"a": 1%s}}]' % ("0" * 400)),
                      ("imbrication sans fin", "[" * 100000), ("vide", ""), ("autre chose", '{"a": 1}')):
        with open(f, "w", encoding="utf-8") as h:
            h.write(txt)
        try:
            p = ap.Presets(["a"], [("Usine", {"a": 1.0})], {"a": 0.0}, lambda v: f"{int(v['a'])}")
            vu = p.data({"a": 1.0})
        except Exception as e:                              # noqa: BLE001
            vu = repr(e)[:80]
        check(vu == {"preset": 1, "p1": "Usine", "p1d": "1"}, f"préréglages, fichier avec {quoi} : ceux d'usine", vu)
    p.list[0]["name"] = "Été"
    p.save()
    with open(f, encoding="utf-8") as h:
        check(json.load(h)[0]["name"] == "Été", "préréglages enregistrés et relus")


def acces(ap, tx):
    demandes, code = [], [200]

    class Reponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    def ouvrir(req, timeout=0):
        demandes.append({k.lower(): v for k, v in req.header_items()})
        if code[0] != 200:
            raise ap.urllib.error.HTTPError(req.full_url, code[0], "", {}, None)
        return Reponse()
    ap.urllib = types.SimpleNamespace(error=ap.urllib.error, request=types.SimpleNamespace(Request=ap.urllib.request.Request, urlopen=ouvrir))
    recu = []
    page = types.SimpleNamespace(headers={"Host": "pi:8940", "Authorization": "Basic eDp5"}, client_address=("192.0.2.7", 5), command="GET",
                                 send_response=recu.append, send_header=lambda *a: None, end_headers=lambda: None,
                                 wfile=types.SimpleNamespace(write=lambda b: None))
    nom = "x-audiopitx-client" if tx else "x-audiopirx-client"
    check(ap.web_guard(page) and demandes[-1].get(nom) == "192.0.2.7", "page d'un plugin : adresse du visiteur transmise", demandes)
    n = len(demandes)
    check(ap.web_guard(page) and len(demandes) == n, "page d'un plugin : réponse gardée, pas une demande par requête")
    vrai, code[0] = time.monotonic, 401
    ap.time = types.SimpleNamespace(monotonic=lambda: vrai() + (31 if tx else 6), time=time.time)
    check(ap.web_guard(page) is False and recu == [401], "page d'un plugin : accès retiré, refusé après la durée gardée", recu)
    ap.time = time


def enregistreur(ap, arbre):
    """Carte SD en lecture seule pendant qu'un son est présent."""
    sys.path.insert(0, os.path.join(arbre, "recorder"))
    import main as m
    bloc = collections.namedtuple("Bloc", "pcm rate bits ch frames seq")

    class Audio:
        n = 0

        def __init__(self, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def read(self):
            time.sleep(.01)
            self.n += 1
            return bloc(bytes(2880), 48000, 24, 2, 480, self.n)
    essais, journal, ecrits = [], [], []

    def refuse(*a):
        essais.append(time.monotonic())
        raise OSError(30, "Read-only file system")

    class Fragile:
        """Une seule écriture refusée, la dixième du premier fichier ; tout va bien ensuite."""
        name, dir, sup = "essai.wav", arbre, "sd"

        def __init__(self, rate, bits, ch, sup):
            essais.append(time.monotonic())
            self.rate, self.bits, self.ch, self.n = rate, bits, ch, 0

        def write(self, pcm):
            self.n += 1
            if len(essais) == 1 and self.n == 10:
                raise BrokenPipeError(32, "Broken pipe")
            ecrits.append(time.monotonic())

        def sync(self):
            pass
        close = sync

        def seconds(self):
            return 0
        disk = seconds

    def jouer(support, duree):
        for x in (essais, journal, ecrits, m.PENDING):
            x.clear()
        ap.stopping.clear()
        m.Wav = support
        m.PENDING.append("auto_on")
        threading.Timer(duree, ap.stopping.set).start()
        m.main()
    ap.Audio, ap.peak_db, ap.log = Audio, lambda *a: -10.0, lambda *a: journal.append(a)
    m.serve, m.cleanup = lambda: None, lambda *a: None
    m.Safe.ask = lambda self, rec: None
    threading.Timer(1.5, m.PENDING.append, ["start"]).start()
    jouer(refuse, 3)
    check(len(essais) == 3, "enregistreur, carte SD en erreur : un essai, une reprise, puis un autre seulement à la demande", len(essais))
    check(len(journal) < 10, "enregistreur, carte SD en erreur : le journal ne se remplit pas", len(journal))
    jouer(Fragile, 2.5)
    trou = max((b - a for a, b in zip(ecrits, ecrits[1:])), default=99)
    check(len(essais) == 2 and trou < 1, "enregistreur, une seule écriture refusée : reprise aussitôt", (len(essais), round(trou, 2)))


def enfant(arbre, h):
    sys.path.insert(0, os.path.join(arbre, "sdk"))
    ap = __import__(f"audiopi{h}_plugin")
    etat(ap)
    prereglages(ap)
    acces(ap, h == "tx")
    if h == "tx":
        enregistreur(ap, arbre)
    sys.exit(bool(FAILS))


def main():
    if len(sys.argv) == 3:
        enfant(*sys.argv[1:])
    sys.path.insert(0, ROOT)
    from coeur import source
    mal = 0
    for h, nom in source.HOTES.items():
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            source.ecrire(os.path.join(t, "plugins"), source.generer(h))
            print(f"--- {nom}", flush=True)
            env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", STATE_DIRECTORY=os.path.join(t, "etat"),
                       RUNTIME_DIRECTORY=os.path.join(t, "run"), FORMAT="wav", WEB_PORT="18940")
            mal += subprocess.run([sys.executable, os.path.abspath(__file__), os.path.join(t, "plugins"), h], env=env, timeout=60).returncode != 0
    print("Kit : tout est bon" if not mal else "Kit : des échecs")
    return int(bool(mal))


if __name__ == "__main__":
    sys.exit(main())
