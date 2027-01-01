#!/usr/bin/env python3
"""Essai du contrôleur à distance (plugin MIDI), sans Pi ni navigateur : certificat, page HTTPS, liaison WebSocket et ses refus,
coupures, deux appareils à la fois, un MPK mini simulé au bout de la liaison, « Jouer avec ». Port éteint : rien n'écoute.

    python3 tests/test_midi_distance.py
"""
import base64, hashlib, json, os, re, select, socket, ssl, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = 0
AUTH = "Basic " + base64.b64encode(b"x:secret").decode()


def check(ok, what, detail=""):
    global FAILS
    print(("ok    " if ok else "ÉCHEC ") + what + (f"  ({detail})" if detail != "" and not ok else ""))
    FAILS += not ok


def until(f, s=4.0):
    end = time.monotonic() + s
    while time.monotonic() < end:
        if f():
            return True
        time.sleep(0.02)
    return bool(f())


PRIS = set()


def libre():
    """Un port libre, sous ceux que le système donne aux connexions : Windows laisserait deux programmes prendre le même."""
    for p in range(21000 + os.getpid() % 8000, 40000):
        with socket.socket() as s:
            if p in PRIS:
                continue
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                s.bind(("127.0.0.1", p))
            except OSError:
                continue
            PRIS.add(p)
            return p


class Client:
    """Le navigateur : TLS, requête, trames. Un fil peut envoyer pendant qu'un autre lit : jamais tous deux dans la connexion TLS."""
    def __init__(self, port, origin=None, auth=AUTH, path="/ws?name=MPK%20mini%202&by=Windows%2C%20Edge", ws=True, extra=(), host=None, link="Upgrade"):
        ctx = ssl._create_unverified_context()
        self.s = ctx.wrap_socket(socket.create_connection(("127.0.0.1", port), 5))
        self.s.settimeout(5)
        self.lock = threading.Lock()
        host, self.key = f"{host or '127.0.0.1'}:{port}", base64.b64encode(os.urandom(16)).decode()
        h = [f"GET {path} HTTP/1.1", f"Host: {host}", *extra]
        if auth:
            h.append("Authorization: " + auth)
        if ws:
            h += ["Upgrade: websocket", "Connection: " + link, f"Sec-WebSocket-Key: {self.key}", "Sec-WebSocket-Version: 13",
                  "Origin: " + (origin or "https://" + host)]
        self.s.sendall(("\r\n".join(h) + "\r\n\r\n").encode())
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            d = self.s.recv(4096)
            if not d:
                break
            self.buf += d
        self.head, _, self.buf = self.buf.partition(b"\r\n\r\n")
        self.code = int((self.head.split() + [b"", b"0"])[1])

    def send(self, data, op=2, fin=0x80, mask=True, size=None):
        n = len(data) if size is None else size
        m = os.urandom(4) if mask else b""
        flag = 0x80 if mask else 0
        head = bytes([fin | op, flag | n]) if n < 126 else bytes([fin | op, flag | 126]) + n.to_bytes(2, "big") if n < 65536 \
            else bytes([fin | op, flag | 127]) + n.to_bytes(8, "big")
        data = head + m + (bytes(b ^ m[i & 3] for i, b in enumerate(data)) if mask else data)
        with self.lock:
            self.s.settimeout(5)
            self.s.sendall(data)

    def recv(self, timeout=5.0, pong=True):
        """Prochain message (code, données) hors surveillance ; None à la fin de la liaison."""
        end = time.monotonic() + timeout

        def more():
            while time.monotonic() < end:
                with self.lock:
                    self.s.settimeout(0)
                    try:
                        return self.s.recv(4096)
                    except (ssl.SSLWantReadError, BlockingIOError):
                        pass
                select.select([self.s], [], [], 0.05)
            raise TimeoutError
        try:
            while True:
                while len(self.buf) < 2 or len(self.buf) < 2 + (self.buf[1] if self.buf[1] < 126 else 2 + int.from_bytes(self.buf[2:4], "big")):
                    d = more()
                    if not d:
                        return None
                    self.buf += d
                op, n, at = self.buf[0] & 15, self.buf[1], 2
                if n == 126:
                    n, at = int.from_bytes(self.buf[2:4], "big"), 4
                data, self.buf = self.buf[at:at + n], self.buf[at + n:]
                if op == 9:
                    if pong:
                        self.send(data, 10)
                    continue
                return op, data
        except OSError:
            return None

    def ended(self, s=4.0):
        end = time.monotonic() + s
        while time.monotonic() < end:
            r = self.recv(max(0.1, end - time.monotonic()), pong=False)
            if r is None:
                return time.monotonic() < end
            if r[0] == 8:
                return True
        return False


def verify(cert_pem, D):
    """Signature du certificat, refaite ici en coordonnées affines : un calcul différent de celui du plugin."""
    P, N, G = D.P, D.N, D.G

    def add(a, b):
        if a is None or b is None:
            return a or b
        if a[0] == b[0] and (a[1] + b[1]) % P == 0:
            return None
        m = (3 * a[0] ** 2 - 3) * pow(2 * a[1], -1, P) if a == b else (b[1] - a[1]) * pow(b[0] - a[0], -1, P)
        x = (m * m - a[0] - b[0]) % P
        return x, (m * (a[0] - x) - a[1]) % P

    def mul(k, q):
        out = None
        while k:
            out, q, k = add(out, q) if k & 1 else out, add(q, q), k >> 1
        return out

    def tlv(b):
        n, at = b[1], 2
        if n & 0x80:
            at += n & 0x7F
            n = int.from_bytes(b[2:at], "big")
        return b[at:at + n], b[:at + n], b[at + n:]
    der = ssl.PEM_cert_to_DER_cert(cert_pem.decode())
    inside, _, _ = tlv(der)
    _, body, rest = tlv(inside)
    _, _, rest = tlv(rest)
    sig, _, _ = tlv(tlv(rest)[0][1:])
    r, _, rest = tlv(sig)
    s, _, _ = tlv(rest)
    r, s = int.from_bytes(r, "big"), int.from_bytes(s, "big")
    at = body.index(b"\x03\x42\x00\x04") + 4
    q = int.from_bytes(body[at:at + 32], "big"), int.from_bytes(body[at + 32:at + 64], "big")
    e, w = int.from_bytes(hashlib.sha256(body).digest(), "big"), pow(s, -1, N)
    pt = add(mul(e * w % N, G), mul(r * w % N, q))
    return (q[1] ** 2 - q[0] ** 3 + 3 * q[0] - 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B) % P == 0 and pt[0] % N == r


def load(tree):
    import importlib.util
    sys.path[:0] = [os.path.join(tree, "sdk"), os.path.join(tree, "midi")]
    s = importlib.util.spec_from_file_location("midi", os.path.join(tree, "midi", "main.py"))
    d = importlib.util.module_from_spec(s)
    s.loader.exec_module(d)
    return d


def etat_eteint(tree):
    """Réglage d'origine : le plugin entier tourne, le port HTTPS est fermé, le certificat n'est pas fabriqué."""
    d = load(tree)
    d.eq_read = lambda: {"gain": 0.0}
    threading.Thread(target=d.main, daemon=True).start()
    check(until(lambda: socket.socket().connect_ex(("127.0.0.1", d.WEB_PORT)) == 0), "port éteint : la page habituelle répond")
    time.sleep(0.5)
    check(not d.FAR_ON and socket.socket().connect_ex(("127.0.0.1", d.FAR_PORT)) != 0 and "distance" not in sys.modules
          and not os.path.exists(os.path.join(d.ap.STATE_DIR, "distance.pem")), "port éteint : rien n'écoute, rien n'est chargé, aucune clé")
    st = d.state_json()
    check(not st["far"]["on"] and st["layer"] is None and st["board"] is None and json.dumps(st), "port éteint : état de la page", st["far"])


def etat_allume(tree):
    d = load(tree)
    import distance as D
    # ---- certificat
    check(D._mul(1) == D.G and D._mul(2) == (0x7CF27B188D034F7E8A52380304B51AC3C08969E277F21B35A60B48FC47669978, 0x07775510DB8ED040293D9AC69F7430DBBA7DADE63CE982299E04B79D227873D1)
          and D._mul(D.N - 1) == (D.G[0], D.P - D.G[1])
          and D._mul(112233445566778899)[0] == 0x339150844EC15234807FE862A86BE77977DBFB3AE3D96F4C22795513AEAAB82F, "P-256 : valeurs connues de la courbe")
    pairs = [D.make_certificate(["essai", "essai.local"]) for _ in range(5)]
    check(all(verify(c, D) for _, c in pairs) and len({k for k, _ in pairs}) == 5, "certificats : signature juste, clés toutes différentes")
    with open(D.__file__, encoding="utf-8") as f:
        check(not re.search(r"\brandom\b", re.sub(r'""".*?"""|#.*', "", f.read(), flags=re.S)), "aucun tirage par « random »")
    pem = os.path.join(d.ap.STATE_DIR, "distance.pem")
    D.context(d.ap.STATE_DIR)
    with open(pem, "rb") as f:
        first = f.read()
    D.context(d.ap.STATE_DIR)
    with open(pem, "rb") as f:
        check(f.read() == first, "certificat gardé d'un démarrage à l'autre")
    check(os.name == "nt" or os.stat(pem).st_mode & 0o777 == 0o600, "clé privée lisible du plugin seul")
    with open(pem, "w") as f:
        f.write("abîmé")
    D.context(d.ap.STATE_DIR)
    with open(pem, "rb") as f:
        check(b"EC PRIVATE KEY" in f.read(), "certificat abîmé : refait")

    # ---- nom du Pi sur le réseau : Firefox refuse le MIDI à une page ouverte par une adresse IP
    vrai, moi = socket.getaddrinfo, socket.gethostname().lower() + ".local"

    def nomme(ip):
        def cherche(*a, **k):
            if ip is None:
                raise socket.gaierror("inconnu")
            return [(socket.AF_INET, socket.SOCK_DGRAM, 0, "", (ip, 0))]
        socket.getaddrinfo = cherche
        try:
            return D.lan_name()
        finally:
            socket.getaddrinfo = vrai
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))                   # rien n'est envoyé : donne l'adresse de cette machine
            ici = s.getsockname()[0]
        except OSError:
            ici = ""
    check(not ici or ici.startswith("127.") or nomme(ici) == moi, "nom du réseau : donné s'il mène à cette machine", ici)
    check(nomme("192.0.2.77") == nomme(None) == nomme("127.0.1.1") == "", "nom du réseau : pris par un autre appareil, inconnu ou local : pas donné")
    D.lan_name = lambda: "essai.local"

    # ---- plugin en marche ; instruments et page d'AudioPiXx simulés
    D.Link.PING, D.Link.LOST = 0.3, 1.2
    got = {k: [] for k in d.INSTR}
    for k, x in d.INSTR.items():
        x.on, x.send = lambda: True, (lambda b, k=k: got[k].append(bytes(b)) or True)
    d.eq_read = lambda: {"gain": 0.0}
    d.ap.set_eq = lambda **k: {}
    d.ap.api = lambda *a, **k: {}
    d.load_map()
    threading.Thread(target=d.MIDI.run, daemon=True).start()
    threading.Thread(target=d.serve_far, daemon=True).start()
    port = d.FAR_PORT
    check(until(lambda: socket.socket().connect_ex(("127.0.0.1", port)) == 0), "port allumé : la page HTTPS écoute")

    # ---- refus
    mute = [socket.create_connection(("127.0.0.1", port)) for _ in range(6)]           # ne négocient jamais
    t = time.monotonic()
    c = Client(port, ws=False, path="/")
    check(c.code == 200 and time.monotonic() - t < 2, "visiteurs muets avant la négociation : les autres sont servis", c.head)
    for s in mute:
        s.close()
    check(Client(port, ws=False, path="/", extra=["Sec-Fetch-Site: cross-site"]).head.count(b"200") == 1, "arrivée depuis la page HTTP : servie")
    check(Client(port, auth=None).code == 401, "sans mot de passe : refusé")
    check(Client(port, auth=None, ws=False, path="/api/state").code == 401, "sans mot de passe : état refusé")
    check(Client(port, origin="https://ailleurs.example", host="essai.local").code == 403, "page ouverte par son nom, autre origine : refusée")
    check(until(lambda: d.state_json()["far"]["name"] == "essai.local"), "état : nom du réseau donné à la page", d.state_json()["far"])
    check(Client(port, origin="https://ailleurs.example").code == 403, "autre origine : refusée")
    check(Client(port, origin=f"http://127.0.0.1:{port}").code == 403, "origine en HTTP : refusée")
    check(Client(port, ws=False, path="/ws").code == 403, "sans demande de WebSocket : refusé")
    check(d.MIDI.fd is None and d.MIDI.next is None, "refusés : aucun contrôleur pris")
    s = socket.create_connection(("127.0.0.1", port))
    s.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
    s.settimeout(5)
    try:
        s.recv(100)
    except OSError:
        pass
    check(Client(port, ws=False, path="/api/state").code == 200, "HTTP sans TLS : renvoyé, le serveur continue")

    def join(**k):
        c = Client(port, **k)
        c.want = base64.b64encode(hashlib.sha1((c.key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        return c if c.code == 101 and c.want in c.head and until(lambda: d.MIDI.fd is not None and d.MIDI.next is None) else None

    c = join(host="essai.local", link="keep-alive, Upgrade", extra=["Sec-WebSocket-Extensions: permessage-deflate"])
    check(c and b"xtensions" not in c.head, "page ouverte par son nom, demande comme celle de Firefox : acceptée")
    c.s.close()
    until(lambda: d.S["device"] is None)

    def note(c, on, n=60):
        c.send(bytes([0x90 if on else 0x80, n, 100 if on else 0]))
    OFF = b"m\xb0\x7b\x00"
    for what, bad in (("trame trop grande", dict(data=b"", size=9000)), ("trame de 64 bits", dict(data=b"", size=1 << 40)),
                      ("trame non masquée", dict(data=b"\x90\x3c\x64", mask=False)), ("message coupé", dict(data=b"\x90", fin=0))):
        c = join()
        got["synth"].clear()
        note(c, True)
        held = until(lambda: got["synth"] == [b"m\x90\x3c\x64"])
        t = time.monotonic()
        c.send(**bad)
        check(held and c.ended() and time.monotonic() - t < 0.8 and until(lambda: OFF in got["synth"] and d.S["device"] is None), what + " : liaison fermée, note relâchée", got["synth"])
    c = join()
    try:
        for _ in range(3 * D.Link.RATE // 100):
            c.send(b"\xb0\x01\x00" * 300)
    except OSError:
        pass
    check(c.ended() and until(lambda: d.S["device"] is None), "débit sans limite : liaison fermée")

    held, rate, D.Link.HELD, D.Link.RATE = D.Link.HELD, D.Link.RATE, 20000, 1 << 30
    c = join()
    ln, end = d.MIDI.fd, time.monotonic() + 20
    try:
        while time.monotonic() < end:                    # demande sans cesse, ne lit jamais les réponses
            c.send(b"x" * 125, 9)
    except OSError:
        pass
    check("trop lente" in ln.why and until(lambda: d.S["device"] is None), "client qui ne lit pas les réponses : liaison fermée", ln.why)
    D.Link.HELD, D.Link.RATE = held, rate

    # ---- coupures
    c = join()
    got["synth"].clear(); got["sampler"].clear()
    note(c, True)
    until(lambda: got["synth"])
    c.s.close()
    check(until(lambda: OFF in got["synth"] and OFF in got["sampler"]) and until(lambda: d.S["device"] is None), "coupure pendant une note : relâchée, dans tous les instruments", got["synth"])
    c = join()
    got["synth"].clear()
    note(c, True)
    t = time.monotonic()
    check(until(lambda: OFF in got["synth"]) and time.monotonic() - t < 3, "client muet pendant une note : relâchée", got["synth"])
    c = join()
    end = time.monotonic() + 2.5
    while time.monotonic() < end:
        c.recv(0.2)                                       # répond aux demandes, sans jouer
    check(d.S["device"] == "MPK mini 2" and d.S["far"] == "Windows, Edge", "client qui répond sans jouer : gardé", (d.S["device"], d.S["far"]))

    # ---- deux appareils : le dernier arrivé joue, l'autre est prévenu
    got["synth"].clear()
    note(c, True)
    until(lambda: got["synth"])
    c2 = Client(port, path="/ws?name=nanoKONTROL2&by=Android")
    bye = c.recv()
    while bye and bye[0] == 2:                            # demandes d'identité encore en route
        bye = c.recv()
    check(bye and bye[0] == 1 and "remplacé" in json.loads(bye[1])["bye"] and until(lambda: OFF in got["synth"]), "second appareil : le premier est prévenu, ses notes relâchées", bye)
    check(until(lambda: d.S["device"] == "nanoKONTROL2" and d.S["detected"] == "nk2"), "second appareil : pris et reconnu", d.S["device"])
    c2.s.close()
    until(lambda: d.S["device"] is None)

    # ---- MPK mini simulé au bout de la liaison : SysEx dans les deux sens
    head = bytes(d.MPK_HEAD)
    progs = {p: d.mpk_preset([p, 0, 0, 4] + [p] * (d.MPK_LEN - 4)) for p in range(1, 5)}
    for p in progs:
        progs[p][1], progs[p][0], progs[p][4], progs[p][13] = 9, p, 12, 0
    progs[3][3:14] = [5, 10, 1, 3, 4, 0, 0, 3, 1, 12, 2]                 # octave +1, transposé de -2, horloge externe
    sent, c = [], join()

    def mpk():
        while (m := c.recv(8)) is not None:
            if m[0] != 2:
                continue
            x = m[1]
            sent.append(x)
            if x[1:5] == b"\x7e\x7f\x06\x01":
                c.send(b"\xf0\x7e\x00\x06\x02\x47\x7c\x00\x19\x00\xf7")
            elif x[1:4] == head and x[4] == 0x63:
                c.send(b"\xf0" + head + bytes([0x63, 0, d.MPK_LEN, *progs[x[7]]]) + b"\xf7")
            elif x[1:4] == head and x[4] == 0x64:
                c.send(b"\xf0" + head + bytes([0x64, 0, 1, 4]) + b"\xf7")
    threading.Thread(target=mpk, daemon=True).start()
    check(until(lambda: d.S["prog"] == 4 and len(d.S["programs"]) == 4, 8), "MPK mini à distance : reconnu, ses programmes lus", (d.S["model"], d.S["prog"]))
    check(all(x[:1] == b"\xf0" and x[-1:] == b"\xf7" and x.count(b"\xf0") == 1 for x in sent) and not any(x[4] == 0x61 for x in sent), "un message par trame ; rien n'est écrit dans le MPK")
    b = d.state_json()["board"]
    check(b and b["model"] == "mk1" and b["bend"] is None and b["mod"] is None and [i["key"] for i in b["knobs"]] == [f"cc:0:{n}" for n in range(70, 78)] and [i["key"] for i in b["pads"]] == [f"note:9:{n}" for n in range(36, 52)]
          and b["pad_cc"] == [progs[4][15 + 4 * i] for i in range(16)] and b["low"] == 48 and b["plays"] == "Synthé", "dessin : boutons, pads et clavier du programme choisi", b)
    lus, d.S["programs"] = d.S["programs"], {}
    st = d.state_json()
    check(st["board"]["model"] == "mk1" and st["board"]["bend"] is None and st["checked"] and not st["guess"], "programmes pas lus : dessiné en mk1 quand même", st["board"]["model"])
    d.S["programs"] = lus
    d.S["prog"] = 3
    g = d.S["programs"][3]
    check((g["octave"], g["transpose"], g["tempo"], g["arp"], g["arp_ext"]) == (1, -2, 140, ["1/8T", "RAND", 2], True) and d.state_json()["board"]["low"] == 58,
          "programme : octave, transposition et arpégiateur, comme dans la notice", g)
    faux = d.mpk_decode([3, 9, 0, 4, 99, 2, 8, 6, *progs[3][8:13], 4, *progs[3][14:]])
    check((faux["transpose"], faux["arp"], faux["arp_ext"]) == ("?", ["?", "?", "?"], "?"), "octets hors de la notice : inconnus, pas supposés", faux)
    d.S["programs"][3] = faux
    check(d.state_json()["board"]["low"] == 48, "transposition inconnue : dessin sans décalage")
    d.S["programs"][3] = g
    d.S["prog"] = 4

    # ---- « Jouer avec »
    def play(*evs):
        for x in got.values():
            x.clear()
        for e in evs:
            c.send(bytes(e))
        c.send(b"\xb0\x55\x01")                          # repère : tout est passé quand il est vu
        until(lambda: d.LIVE["v"].get(("cc", 0, 0x55)) == 1)
        d.LIVE["v"].pop(("cc", 0, 0x55), None)
        time.sleep(0.05)
        return {k: list(v) for k, v in got.items()}
    before = json.dumps(d.entry()["mapping"])
    d.do_action({"action": "layer", "kind": "acid"})
    r = play((0x90, 48, 100), (0x80, 48, 0), (0x99, 36, 127), (0x89, 36, 0), (0xB0, 70, 127))
    check(r["bass33"][:2] == [b"m\x90\x30\x64", b"m\x80\x30\x00"] and b'"cut"' in r["bass33"][-1] and [json.loads(x[1:]) for x in r["beat88"]] == [{"hit": "bd", "vel": 1.0}]
          and not r["synth"], "Jouer avec Bass33 + Beat88 : clavier, bouton et pad", r)
    check(all(i["fixed"] for i in d.state_json()["board"]["pads"]), "dessin : commandes prises, signalées")
    play((0x90, 50, 100))
    d.do_action({"action": "layer", "kind": "synth"})
    check(got["bass33"][-1] == b"m\x80\x32\x00", "changement pendant une note : relâchée", got["bass33"])
    r = play((0x90, 48, 100), (0x80, 48, 0), (0x99, 36, 127), (0x89, 36, 0))
    check(r["synth"] == [b"m\x90\x30\x64", b"m\x80\x30\x00", b'j{"preset": 1}'] and not r["beat88"], "Jouer avec Synthé", r)
    play((0x99, 50, 127), (0x89, 50, 0))                  # pad 15 : programme Sirène, pad 16 : principal
    check(d.MAP["layer"] == "siren" and until(lambda: d.sir_ch(0)), "pad 15 : passe à la Sirène, sans toucher au MPK", d.MAP["layer"])
    play((0x99, 51, 127), (0x89, 51, 0))
    check(d.MAP["layer"] == "siren", "Sirène : ses pads à elle", d.MAP["layer"]) if d.MPK_KINDS["siren"]["pads"][15] != "mpk_main" else \
        check(d.MAP["layer"] is None, "pad 16 : retour aux associations", d.MAP["layer"])
    for body in ({"action": "layer", "kind": "x"}, {"action": "layer", "kind": 3}):
        try:
            d.do_action(body)
            check(False, f"refusé : {body}")
        except ValueError:
            pass
    d.do_action({"action": "layer", "kind": "synth"})
    try:
        d.do_action({"action": "assign", "key": "note:9:36", "fn": "gain"})
        check(False, "associer une commande prise : refusé")
    except ValueError:
        pass
    d.MAP["layer"] = None
    d.load_map()
    check(d.MAP["layer"] == "synth", "Jouer avec : retenu au redémarrage")
    d.do_action({"action": "layer", "kind": None})
    check(json.dumps(d.entry()["mapping"]) == before and not any(x[4] == 0x61 for x in sent), "associations intactes, rien d'écrit dans le MPK")

    d.do_action({"action": "layer", "kind": "sampler"})
    r = play((0x99, 36, 90), (0x99, 37, 80), (0x89, 37, 0), (0xB0, 70, 127))
    check(r["sampler"][:3] == [b"m\x99\x24\x5a", b"m\x99\x25\x50", b"m\x89\x25\x00"] and json.loads(r["sampler"][3][1:]) == {"set": {"pvol": 100}} and not r["beat88"],
          "Jouer avec Sampler : pads avec leur force et leur relâchement, bouton", r)
    d.do_action({"action": "layer", "kind": None})
    check(got["sampler"][-1] == b"m\x89\x24\x00", "retour aux associations, pad tenu : relâché", got["sampler"])

    d.do_action({"action": "layer", "kind": "acid"})
    d.S["programs"][2] = d.mpk_decode(d.mpk_program("synth", [2, *progs[2][1:]]))
    d.mpk_changed(2)
    d.MAP["layer"] = "acid"
    d.load_map()
    check(d.MAP["layer"] is None, "programme dédié choisi sur le MPK : « Jouer avec » s'efface, au redémarrage aussi", d.MAP["layer"])
    d.S["programs"][2] = d.mpk_decode(progs[2])
    d.mpk_changed(4)

    # ---- dessin en direct
    n = d.live_since(0)["n"]
    with ThreadPoolExecutor(1) as ex:
        w = ex.submit(d.live_since, n)
        time.sleep(0.1)
        t = time.monotonic()
        c.send(b"\xb0\x46\x40")
        r = w.result()
    check(["cc:0:70", 64] in r["ev"] and time.monotonic() - t < 0.5 and r["n"] > n, "commande reçue : la page qui attend la voit aussitôt", r)
    r = Client(port, ws=False, path="/api/live?n=0")
    check(r.code == 200, "dessin en direct : servi en HTTPS")
    lat = []
    for i in range(100):
        got["synth"].clear()
        t = time.perf_counter()
        c.send(bytes([0x90, 60, i + 1]))
        while not got["synth"] and time.perf_counter() - t < 1:
            time.sleep(0)
        lat.append(time.perf_counter() - t)
    lat.sort()
    c.s.close()
    until(lambda: d.S["device"] is None)

    # ---- autre MPK mini (famille 26, le mk2) : son programme a un autre format, il n'est ni lu ni écrit
    c, seen = join(), []

    def other():
        while (m := c.recv(8)) is not None:
            if m[0] == 2:
                seen.append(m[1])
                if m[1][1:5] == b"\x7e\x7f\x06\x01":
                    c.send(b"\xf0\x7e\x00\x06\x02\x47\x26\x00\x19\x00\xf7")
    threading.Thread(target=other, daemon=True).start()
    until(lambda: d.S["model"] == "Akai 26 00", 8)
    time.sleep(0.5)
    refus = 0
    for a in ({"action": "read"}, {"action": "write"}, {"action": "write", "kind": "synth"}, {"action": "restore"}, {"action": "call", "kind": "synth"}):
        try:
            d.do_action({"prog": 1, **a})
        except ValueError:
            refus += 1
    check(d.S["model"] == "Akai 26 00" and refus == 5 and not d.S["programs"] and d.mpk_data() == {} and all(x[1] == 0x7E for x in seen),
          "autre MPK mini : rien demandé ni écrit, hors son identité", (d.S["model"], refus, seen))
    got["synth"].clear()
    note(c, True)
    st = d.state_json()
    check(d.S["active"] == "mpk2" and st["guess"] and not st["checked"] and "pas été essayé" in st["pnote"], "autre MPK mini : dit pas essayé, disposition supposée", (d.S["active"], st["pnote"]))
    check(until(lambda: got["synth"]) and st, "autre MPK mini : il joue comme un contrôleur simple", got["synth"])
    check(lat[98] < 0.05, f"latence ajoutée sur ce PC : médiane {lat[50] * 1000:.2f} ms, pire {lat[-1] * 1000:.1f} ms")


def child(tree, on):
    class Api(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            ok = self.path != "/api/auth" or self.headers.get("Authorization") == AUTH
            b = b"{}"
            self.send_response(200 if ok else 401)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        do_POST = do_GET
    srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ["ESSAI_API"])), Api)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ.update({f"AUDIOPI{x}X_API": f"http://127.0.0.1:{srv.server_address[1]}" for x in "TRX"})     # nom propre à chaque version générée
    try:
        (etat_allume if on else etat_eteint)(tree)
    except Exception:
        import traceback
        traceback.print_exc()
        check(False, "essai interrompu")
    sys.stdout.flush()
    os._exit(bool(FAILS))


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        jobs = []
        for h in ("tx", "rx"):
            tree = os.path.join(tmp, h)
            subprocess.run([sys.executable, os.path.join(ROOT, "tools", "apx.py"), "generer", h, tree], check=True, stdout=subprocess.DEVNULL)
            jobs += [(h, on, tree, {k: str(libre()) for k in ("WEB_PORT", "FAR_PORT", "ESSAI_API")}) for on in ("0", "1")]

        def run(j):
            h, on, tree, ports = j
            base = os.path.join(tmp, f"{h}{on}")
            os.makedirs(os.path.join(base, "state"))
            env = {**os.environ, "STATE_DIRECTORY": os.path.join(base, "state"), "RUNTIME_DIRECTORY": os.path.join(base, "run"), "PYTHONUTF8": "1",
                   "PYTHONDONTWRITEBYTECODE": "1", "FAR": on, **ports}
            return subprocess.run([sys.executable, os.path.abspath(__file__), "--dedans", tree, on], env=env, timeout=90, capture_output=True, text=True, encoding="utf-8", errors="replace")
        with ThreadPoolExecutor(4) as ex:
            for (h, on, *_), r in zip(jobs, ex.map(run, jobs)):
                print(f"--- AudioPi{h.capitalize()}, port {'allumé' if on == '1' else 'éteint'}")
                print(r.stdout + (r.stderr[-3000:] if r.returncode else ""), end="")
                check(r.returncode == 0, f"version AudioPi{h.capitalize()}, port {'allumé' if on == '1' else 'éteint'}")
    print("Contrôleur à distance :", "tout est bon" if not FAILS else f"{FAILS} échec(s)")
    sys.exit(bool(FAILS))


if __name__ == "__main__":
    child(sys.argv[2], sys.argv[3] == "1") if sys.argv[1:2] == ["--dedans"] else main()
