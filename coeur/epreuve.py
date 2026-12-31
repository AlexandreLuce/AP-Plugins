"""Épreuve d'un plugin qui tourne au banc : des commandes mal faites par sa page et sa prise locale, puis des réglages enregistrés
abîmés. Il doit répondre à chacune, garder tous ses fils, et redémarrer.

Où frapper se lit dans son programme : chemins « /api/… », en-tête « X-… », clés des commandes, fichiers JSON de STATE_DIR. Une
commande qui n'est lue qu'avec d'autres clés bien choisies échappe donc à l'épreuve : elle aide la relecture, sans la remplacer."""
import ast, http.client, json, os, re, socket, threading, time

from .source import lire

ENORME = "1" + "0" * 400
MAUVAIS = (ENORME, "1e999", "NaN", "-1", '""', "[]", "{}", "null", "true", f"[{ENORME}]", '"' + "é" * 300 + '"')
ENTIERS = ("", "[", "[]", "null", "3", '"x"', "[" * 4000, '{"a":' * 700, ENORME)                  # corps entier
CASSES = (b"", b"\0" * 512, b'{"a":', b'{"a": "\xff\xfe', b"[]", b"null")                        # fichier entier : écriture coupée, carte abîmée
TEMPS = 12.0                                             # s de commandes par plugin, au plus
MOT = re.compile(r"[A-Za-z_][\w-]{0,23}\Z")


def indices(prog):
    """Ce que dit le programme : chemins, en-têtes, clés de commande, clés de ses tables, fichiers de réglages."""
    a, out = ast.parse(prog), {"chemins": [], "entetes": [], "cles": [], "tables": [], "fichiers": []}

    def noter(ou, *mots):
        out[ou] += [m for m in dict.fromkeys(mots) if m not in out[ou]]

    def texte(n):
        return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else ""
    for n in ast.walk(a):
        if isinstance(n, ast.FunctionDef) and n.name == "do_POST":
            noter("chemins", *(texte(x) for x in ast.walk(n) if re.fullmatch(r"/api/[\w/-]+", texte(x))))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.args:
            t = texte(n.args[0])
            if n.func.attr == "get" and t.startswith("X-"):
                noter("entetes", t)
            elif n.func.attr == "get" and MOT.match(t):
                noter("cles", t)
            elif n.func.attr == "join" and any(isinstance(x, ast.Attribute) and x.attr == "STATE_DIR" for x in n.args):
                noter("fichiers", *(texte(x) for x in n.args if re.fullmatch(r"[\w-]+\.json", texte(x))))
        elif isinstance(n, ast.Subscript) and MOT.match(texte(n.slice)):
            noter("cles", texte(n.slice))
        elif isinstance(n, ast.Compare) and isinstance(n.ops[0], ast.In) and MOT.match(texte(n.left)):
            noter("cles", texte(n.left))
    for n in a.body:                                     # tables du module : la première et la dernière clé suffisent
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict):
            cles = [texte(k) for k in n.value.keys if k is not None and MOT.match(texte(k))]
            noter("tables", *cles[:1], *cles[-1:])
    return out


def corps(ind):
    """Commandes à envoyer, les plus simples d'abord."""
    yield from ENTIERS
    for k in ind["cles"]:
        for v in MAUVAIS:
            yield f'{{"{k}":{v}}}'
    for v in (ENORME, "1e999", "1"):                     # « 1 » : un réglage changé pour de bon, donc un fichier enregistré
        for k in ind["cles"]:
            for t in ind["tables"]:
                yield f'{{"{k}":{{"{t}":{v}}}}}'


def court(b):
    return b if len(b) < 60 else b[:30] + "…" + b[-12:]


class Journal:
    """Erreurs Python écrites par le plugin depuis ce moment."""

    def __init__(self, q):
        self.q, self.de = q, len(lire(q.journal) or b"")

    def erreur(self):
        t = (lire(self.q.journal) or b"")[self.de:].decode("utf-8", "replace")
        i = t.find("Traceback (most recent call last)")
        if i < 0:
            return ""
        fil = " d'un de ses fils, arrêté depuis" if re.search(r"Exception in thread[^\n]*\n\Z", t[:i]) else ""
        fin = next((x for x in t[i:].splitlines()[1:] if x and not x[0].isspace()), "")
        return f"erreur non prévue{fil} : {fin[:120]}"


def commandes(q, ind, envoyer):
    """Envoie tout ; renvoie la première commande restée sans réponse, avec l'erreur du journal. Les suivantes partent quand même :
    elles changent des réglages, à enregistrer pour l'épreuve du redémarrage."""
    j, fin, bad = Journal(q), time.monotonic() + TEMPS, ""
    for b in corps(ind):
        if time.monotonic() > fin:
            break
        muet = envoyer(b.encode())
        if q.proc.poll() is not None:
            return f"arrêté par la commande {court(b)}"
        if muet and not bad:
            time.sleep(0.2)
            bad = f"commande {court(b)} : {muet}" + (f" ({j.erreur()})" if j.erreur() else "")
    time.sleep(0.5)
    return bad or j.erreur()


def par_page(q, ind):
    def envoyer(b, essais=2):
        nonlocal c
        try:
            c.request("POST", chemin, b, {**dict.fromkeys(ind["entetes"], "1"), "Content-Type": "application/json"})
            c.getresponse().read()
        except (OSError, http.client.HTTPException) as e:
            c.close()
            # connexion gardée que le plugin venait de fermer : c'est permis, la même commande repart sur une neuve
            c = http.client.HTTPConnection("127.0.0.1", q.port, timeout=8)
            return envoyer(b, essais - 1) if essais > 1 else f"pas de réponse ({type(e).__name__})"
    for chemin in ind["chemins"]:
        c = http.client.HTTPConnection("127.0.0.1", q.port, timeout=8)
        try:
            r = commandes(q, ind, envoyer)
        finally:
            c.close()
        if r:
            yield f"page, {chemin} : {r}"


def par_prise(q, ind):
    prise = os.path.join(q.run, "keys.sock")
    if not hasattr(socket, "AF_UNIX") or not os.path.exists(prise):
        return
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.settimeout(5)

        def envoyer(b):
            try:
                s.sendto(b"j" + b[:4000], prise)
            except OSError as e:
                return f"prise locale muette ({e})"
        r = commandes(q, ind, envoyer)
        for b in (b"", b"m", b"m\xc0\x7f", b"m\x90\x80\x80", b"m\xf0\x01", b"x", b"j\xff\xfe"):
            r = r or envoyer(b[1:] if b[:1] == b"j" else b)
    if r:
        yield f"prise locale : {r}"


def abimes(b):
    """Variantes abîmées d'un fichier de réglages : en entier, puis une clé à la fois, ses nombres démesurés ou sa valeur absente."""
    yield from CASSES
    try:
        d = json.loads(b or b"null")
    except ValueError:
        return
    if not isinstance(d, dict):
        return

    def demesure(x):
        if isinstance(x, dict):
            return {k: demesure(v) for k, v in x.items()}
        return [demesure(v) for v in x] if isinstance(x, list) else float("inf") if type(x) in (int, float) else x
    for k in d:
        yield json.dumps({**d, k: demesure(d[k])}).encode()
    yield json.dumps(dict.fromkeys(d)).encode()


def redemarrages(q, ind):
    """Relance le plugin avec chaque variante abîmée de ses réglages."""
    noms = sorted({*ind["fichiers"], *(f for f in os.listdir(q.etat) if f.endswith(".json"))})
    if not noms:
        return
    fin = time.monotonic() + 7                           # enregistrement différé, après les commandes
    while time.monotonic() < fin and not all(os.path.exists(os.path.join(q.etat, n)) for n in noms):
        time.sleep(0.2)
    q.arreter()
    bons = {n: lire(os.path.join(q.etat, n)) for n in noms}
    for nom in noms:
        for mal in abimes(bons[nom]):
            for n, b in {**bons, nom: mal}.items():
                p = os.path.join(q.etat, n)
                if b is not None:
                    with open(p, "wb") as f:
                        f.write(b)
                elif os.path.exists(p):              # absent au départ : l'essai d'avant ne compte plus
                    os.remove(p)
            j = Journal(q)
            q.lancer()
            fin = time.monotonic() + 15
            while time.monotonic() < fin and q.proc.poll() is None and not q.statut():
                time.sleep(0.05)
            time.sleep(0.3)
            r = "ne démarre plus" if q.proc.poll() is not None else "" if q.statut() else "ne publie plus son état"
            r, e = r or ("démarre mal" if j.erreur() else ""), j.erreur()
            q.arreter()
            if r:
                yield f"réglages abîmés, {nom} = {court(mal.decode('utf-8', 'replace'))} : {r}" + (f" ({e})" if e else "")
                break


def malmener(page, voulus=()):
    """{plugin : défauts}, les plugins éprouvés en même temps. À faire en dernier : ils sont arrêtés ensuite."""
    out = {}

    def un(pid, q):
        prog = lire(os.path.join(q.dossier, "main.py"))
        if prog is None or q.proc.poll() is not None:    # arrêté, ou ne peut pas tourner ici : dit par les mesures
            return
        try:
            ind, bad = indices(prog.decode("utf-8")), []
            for epreuve in (par_page if q.port else par_prise, par_prise, redemarrages):
                bad += [x for x in epreuve(q, ind) if x not in bad]
                if q.proc.poll() is not None and epreuve is not redemarrages:
                    break
            out[pid] = bad
        except Exception as e:                           # noqa: BLE001  une épreuve qui échoue n'approuve rien
            out[pid] = [f"épreuve impossible : {e!r}"]
    fils = [threading.Thread(target=un, args=(p, q)) for p, q in page.plugins.items() if not voulus or p in voulus]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    return out
