"""La source neutre et la version générée de chaque projet.

plugins/ et sdk/ sont écrits pour un projet au nom neutre : AudioPiXx, audiopixx, AUDIOPIXX. La version d'un projet
s'obtient en remplaçant ce nom, dans les fichiers et leurs noms, et en ne gardant que ses blocs :

    # [tx]
    ...lignes pour AudioPiTx seulement
    # [rx]
    ...lignes pour AudioPiRx seulement
    # [/]

Le repère est seul sur sa ligne, dans un commentaire « # », « // » ou « <!-- --> ». Un bloc peut n'avoir qu'un côté.

plugins/ID/ap.json est la fiche du plugin, jamais livrée : {"tx": "livre", "rx": "essai", "note": "pourquoi"}
    livre   déposé dans ce projet
    essai   généré pour les essais (banc, contrôles), jamais déposé ; aussi le cas d'un plugin sans fiche
    absent  ce plugin n'est pas pour ce projet (de même si le projet n'est pas cité)"""
import hashlib, io, json, os, re, subprocess, tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOTES = {"tx": "AudioPiTx", "rx": "AudioPiRx"}
ETATS = ("livre", "essai", "absent")
FICHE = "ap.json"
# La page d'AudioPiRx est en français seulement et n'installe pas lang.js : pas de dictionnaires pour lui
EXCLUS = {"tx": (), "rx": (r"^[^/]+/lang/",)}
IGNORE = re.compile(r"(^|/)(__pycache__|\.[^/]+)(/|$)")
REPERE = re.compile(r"^\s*(?:#|//|<!--)\s*\[(tx|rx|/)\]\s*(?:-->)?\s*$")


class Erreur(Exception):
    pass


def git(*a, ici=ROOT, brut=False, exige=False):
    """Sortie d'une commande git ; vide si elle échoue, ou Erreur si « exige ». Lire l'état d'un dossier n'y pose aucun verrou : il
    est souvent celui d'une autre session."""
    r = subprocess.run(["git", "--no-optional-locks", "-C", ici, *a], capture_output=True)
    if r.returncode and exige:
        raise Erreur(f"git {' '.join(a[:3])}… : {r.stderr.decode('utf-8', 'replace').strip()}")
    if brut:
        return r.stdout if not r.returncode else b""
    return r.stdout.decode("utf-8", "replace").strip() if not r.returncode else ""


def lire(p):
    try:
        with open(p, "rb") as f:
            return f.read().replace(b"\r\n", b"\n")
    except FileNotFoundError:
        return None


def ecrire(dossier, fichiers):
    for rel, b in fichiers.items():
        p = os.path.join(dossier, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b)


def empreinte(b):
    return hashlib.sha256(b).hexdigest()


def sources(ref=None, racine=ROOT):
    """{chemin dans plugins/ d'un projet : octets}, du dossier de travail ou d'un commit ; le SDK y est dans sdk/."""
    out = {}
    if ref:
        tar = git("archive", ref, "plugins", "sdk", ici=racine, brut=True)
        if not tar:
            raise Erreur(f"commit ou branche « {ref} » introuvable")
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            for m in t:
                rel = m.name.removeprefix("plugins/")
                if m.isfile() and not IGNORE.search(rel):
                    out[rel] = t.extractfile(m).read().replace(b"\r\n", b"\n")
    else:
        for base, prefixe in (("plugins", ""), ("sdk", "sdk/")):
            haut = os.path.join(racine, base)
            for d, _, noms in os.walk(haut):
                for f in noms:
                    rel = prefixe + os.path.relpath(os.path.join(d, f), haut).replace(os.sep, "/")
                    if not IGNORE.search(rel):
                        out[rel] = lire(os.path.join(d, f))
    return dict(sorted(out.items()))


def plugins(src):
    return sorted({r.split("/")[0] for r in src if "/" in r} - {"sdk"})


def fiche(src, pid):
    """{"tx": état, "rx": état, "note": …} ; Erreur si elle est mal écrite."""
    b = src.get(f"{pid}/{FICHE}")
    if b is None:
        return {"tx": "essai", "rx": "essai", "note": "", "defaut": True}
    try:
        f = json.loads(b)
        if not isinstance(f, dict) or set(f) - {*HOTES, "note"} or any(f.get(h, "absent") not in ETATS for h in HOTES):
            raise ValueError(f"attendu : {{\"tx\": …, \"rx\": …, \"note\": …}}, états : {', '.join(ETATS)}")
    except ValueError as e:
        raise Erreur(f"{pid}/{FICHE} : {e}") from None
    return {**{h: f.get(h, "absent") for h in HOTES}, "note": f.get("note", "")}


def nommer(texte, hote):
    nom = HOTES[hote]
    return texte.replace("AudioPiXx", nom).replace("audiopixx", nom.lower()).replace("AUDIOPIXX", nom.upper())


def choisir(texte, hote, chemin="?"):
    """Ne garde que les lignes communes et celles de ce projet."""
    out, cote, vus = [], None, set()
    for n, ligne in enumerate(texte.splitlines(keepends=True), 1):
        m = REPERE.match(ligne)
        if not m:
            if cote in (None, hote):
                out.append(ligne)
            continue
        r = m.group(1)
        if r == "/":
            if cote is None:
                raise Erreur(f"{chemin}:{n} : [/] sans bloc ouvert")
            cote, vus = None, set()
        elif r in vus:
            raise Erreur(f"{chemin}:{n} : deux fois [{r}] dans le même bloc ([/] oublié ?)")
        else:
            cote = r
            vus.add(r)
    if cote is not None:
        raise Erreur(f"{chemin} : bloc [{cote}] jamais fermé")
    return "".join(out)


def commun(texte):
    """Les lignes, None pour celles d'un bloc."""
    dans = False
    for ligne in texte.splitlines():
        m = REPERE.match(ligne)
        if m:
            dans = m.group(1) != "/"
        yield None if dans or m else ligne


def generer(hote, src=None, etats=("livre",), seuls=None):
    """{chemin : octets} de la version de ce projet, SDK compris. etats : ("livre", "essai") pour les essais."""
    src = sources() if src is None else src
    pris = {p for p in plugins(src) if fiche(src, p)[hote] in etats and (seuls is None or p in seuls)} | {"sdk"}
    out = {}
    for rel, brut in src.items():
        if rel.split("/")[0] not in pris or rel.endswith("/" + FICHE) or any(re.search(x, rel) for x in EXCLUS[hote]):
            continue
        try:
            brut = nommer(choisir(brut.decode("utf-8"), hote, rel), hote).encode("utf-8")
        except UnicodeDecodeError:          # fichier binaire : tel quel
            pass
        out[nommer(rel, hote)] = brut
    return out


def versions(fichiers):
    """{plugin : version} d'une version générée, SDK compris."""
    out = {}
    for rel, b in fichiers.items():
        if rel.endswith("/plugin.json"):
            try:
                out[rel.split("/")[0]] = str(json.loads(b).get("version"))
            except ValueError:
                pass
        elif rel.startswith("sdk/") and rel.endswith("_plugin.py"):
            m = re.search(rb'^__version__ = "([^"]+)"', b, re.M)
            out["sdk"] = m.group(1).decode() if m else None
    return out


def quel_hote(depot):
    for h, nom in HOTES.items():
        if os.path.isfile(os.path.join(depot, "web", nom.lower() + "_plugins.py")):
            return h
    raise Erreur(f"{depot} : ni AudioPiTx ni AudioPiRx (web/…_plugins.py absent)")


def requis(depot):
    """{fichier de plugins/ : programme du projet qui l'inclut} : sans lui, le moteur audio ne compile plus."""
    depot = os.path.abspath(depot)          # chemins comparables, même pour « ../AudioPiTx » sous Windows
    haut, out, vus = os.path.join(depot, "plugins"), {}, set()
    a_lire = []
    for d, dossiers, noms in os.walk(depot):
        dossiers[:] = [x for x in dossiers if not x.startswith(".") and os.path.join(d, x) != haut]
        a_lire += [os.path.join(d, f) for f in noms if f.endswith((".c", ".h"))]
    while a_lire:
        p = a_lire.pop()
        if p in vus:
            continue
        vus.add(p)
        for m in re.finditer(rb'^[ \t]*#[ \t]*include[ \t]*"([^"\n]+)"', lire(p) or b"", re.M):
            cible = os.path.normpath(os.path.join(os.path.dirname(p), m.group(1).decode("utf-8", "replace")))
            if cible.startswith(haut + os.sep):
                out.setdefault(os.path.relpath(cible, haut).replace(os.sep, "/"), os.path.relpath(p, depot).replace(os.sep, "/"))
                a_lire.append(cible)        # ce fichier peut en inclure d'autres
    return out


def dossier_principal():
    """Le premier dossier de travail du dépôt (celui des chantiers en est un autre)."""
    for ligne in git("worktree", "list", "--porcelain").splitlines():
        if ligne.startswith("worktree "):
            return os.path.normpath(ligne[9:])
    return ROOT


def projets():
    """{projet : dossier} des dépôts trouvés à côté de celui-ci."""
    haut = os.path.dirname(dossier_principal())
    return {h: os.path.join(haut, n) for h, n in HOTES.items() if os.path.isdir(os.path.join(haut, n, "web"))}


def publie():
    """La référence de ce qui est publié : ce que « deposer » livre."""
    return next((r for r in ("origin/main", "main") if git("rev-parse", "-q", "--verify", r + "^{commit}")), "HEAD")
