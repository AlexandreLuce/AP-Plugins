#!/usr/bin/env python3
"""Plugins communs à AudioPiTx et AudioPiRx : une source, deux versions générées.

La source (plugins/, sdk/) est écrite pour un projet au nom neutre : AudioPiXx, audiopixx, AUDIOPIXX. La version d'un
projet s'obtient en remplaçant ce nom, dans les fichiers et leurs noms, et en ne gardant que ses blocs :

    # [tx]
    ...lignes pour AudioPiTx seulement
    # [rx]
    ...lignes pour AudioPiRx seulement
    # [/]

Le repère est seul sur sa ligne, dans un commentaire « # », « // » ou « <!-- --> » ; il disparaît de la version générée.
Un bloc peut n'avoir qu'un côté. Mêmes repères dans plugin.json (la source admet donc des lignes « // »).
EXCLUS : fichiers qu'un projet ne reçoit pas.

    apx.py generer tx DOSSIER         la version AudioPiTx de tous les plugins, dans DOSSIER
    apx.py etat DEPOT                 compare un dépôt (AudioPiTx ou AudioPiRx, reconnu seul) à la source
    apx.py deposer DEPOT [--force]    écrit les plugins communs dans ce dépôt ; refuse d'écraser un fichier modifié
                                      là-bas depuis le dernier dépôt (--force : l'écrase quand même)
    apx.py controler                  repères, manifestes et noms de la source (aussi dans la CI)
"""
import hashlib, json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOTES = {"tx": "AudioPiTx", "rx": "AudioPiRx"}
# AudioPiRx : sa page est en français seulement et n'installe pas lang.js, donc pas de dictionnaires ; et il n'a pas
# encore ce que demandent ces plugins (clé USB pour l'enregistreur, dépôt ZeroTier), ou n'a pas été essayé avec eux
EXCLUS = {"tx": (), "rx": (r"(^|/)lang/", r"^(bluetooth|discord|recorder|zerotier)/")}
SUIVI = "ap-plugins.json"                   # dans plugins/ du projet : commit d'origine et empreinte de chaque fichier
IGNORE = re.compile(r"(^|/)(__pycache__|\.[^/]+)(/|$)")
REPERE = re.compile(r"^\s*(?:#|//|<!--)\s*\[(tx|rx|/)\]\s*(?:-->)?\s*$")
VERSION = re.compile(r"\d+\.\d+\.\d+\Z")


class Erreur(Exception):
    pass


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


def sources():
    """{chemin dans plugins/ d'un projet : fichier de la source} ; le SDK y est dans plugins/sdk/."""
    out = {}
    for base, prefixe in (("plugins", ""), ("sdk", "sdk/")):
        haut = os.path.join(ROOT, base)
        for d, _, noms in os.walk(haut):
            for f in noms:
                rel = os.path.relpath(os.path.join(d, f), haut).replace(os.sep, "/")
                if not IGNORE.search(rel):
                    out[prefixe + rel] = os.path.join(d, f)
    return dict(sorted(out.items()))


def generer(hote):
    """{chemin : octets} de la version de ce projet."""
    out = {}
    for rel, src in sources().items():
        if any(re.search(x, rel) for x in EXCLUS[hote]):
            continue
        with open(src, "rb") as f:
            brut = f.read()
        try:
            brut = nommer(choisir(brut.decode("utf-8"), hote, rel), hote).encode("utf-8")
        except UnicodeDecodeError:          # fichier binaire : tel quel
            pass
        out[nommer(rel, hote)] = brut
    return out


def quel_hote(depot):
    for h, nom in HOTES.items():
        if os.path.isfile(os.path.join(depot, "web", nom.lower() + "_plugins.py")):
            return h
    raise Erreur(f"{depot} : ni AudioPiTx ni AudioPiRx (web/…_plugins.py absent)")


def lire(p):
    try:
        with open(p, "rb") as f:
            return f.read().replace(b"\r\n", b"\n")
    except FileNotFoundError:
        return None


def empreinte(b):
    return hashlib.sha256(b).hexdigest()


def suivi(depot):
    """Dernier dépôt ; avant le premier : les fichiers du projet au moment de l'import, pour voir s'ils ont changé depuis."""
    b = lire(os.path.join(depot, "plugins", SUIVI))
    if b:
        return json.loads(b)
    b = lire(os.path.join(ROOT, "integration", HOTES[quel_hote(depot)] + ".depart.json"))
    return dict(json.loads(b), commit=None) if b else {"commit": None, "fichiers": {}}


def comparer(depot):
    """(projet, version générée, {chemin : (état, modifié là-bas depuis le dernier dépôt)})."""
    hote = quel_hote(depot)
    voulu, connu = generer(hote), suivi(depot)["fichiers"]
    ecarts = {}
    for rel in sorted(set(voulu) | set(connu)):
        ici = lire(os.path.join(depot, "plugins", *rel.split("/")))
        neuf = voulu.get(rel)
        if ici == neuf:
            continue
        etat = "absent" if ici is None else "retiré de la source" if neuf is None else "différent"
        ecarts[rel] = (etat, ici is not None and empreinte(ici) != connu.get(rel))
    # fichier ajouté là-bas dans le dossier d'un plugin commun : inconnu ici
    for pid in sorted({r.split("/")[0] for r in voulu}):
        haut = os.path.join(depot, "plugins", pid)
        for d, _, noms in os.walk(haut):
            for f in noms:
                rel = pid + "/" + os.path.relpath(os.path.join(d, f), haut).replace(os.sep, "/")
                if rel not in voulu and rel not in connu and not IGNORE.search(rel):
                    ecarts[rel] = ("inconnu de la source", True)
    return hote, voulu, ecarts


def ecrire(dossier, fichiers):
    for rel, b in fichiers.items():
        p = os.path.join(dossier, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b)


def commit():
    def git(*a):
        return subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True).stdout.strip()
    c = git("rev-parse", "HEAD")
    return (c or "sans commit") + ("+modifié" if git("status", "--porcelain", "--", "plugins", "sdk") else "")


def etat(depot):
    hote, voulu, ecarts = comparer(depot)
    s = suivi(depot)["commit"]
    print(f"{HOTES[hote]} : {len(voulu)} fichiers communs, dernier dépôt : {s or 'jamais'}")
    for rel, (quoi, local) in ecarts.items():
        print(f"  {quoi:22} {rel}" + ("   (modifié là-bas)" if local else ""))
    print("  à jour" if not ecarts else f"  {len(ecarts)} écart(s)")
    return bool(ecarts)


def deposer(depot, force=False, dire=print):
    hote, voulu, ecarts = comparer(depot)
    touches = [r for r, (quoi, local) in ecarts.items() if local and quoi != "inconnu de la source"]
    if touches and not force:
        raise Erreur(f"modifiés dans {HOTES[hote]} et pas dans la source :\n  " + "\n  ".join(touches)
                     + "\nReporter ces changements ici d'abord, ou --force pour les écraser.")
    ecrire(os.path.join(depot, "plugins"), {r: voulu[r] for r in ecarts if r in voulu})
    for rel, (quoi, _) in ecarts.items():
        if quoi == "retiré de la source":
            os.remove(os.path.join(depot, "plugins", *rel.split("/")))
        elif quoi == "inconnu de la source":
            dire(f"  laissé en place, inconnu de la source : {rel}")
    note = {"source": "AP-Plugins", "commit": commit(), "fichiers": {r: empreinte(b) for r, b in voulu.items()}}
    ecrire(os.path.join(depot, "plugins"), {SUIVI: (json.dumps(note, indent=1, ensure_ascii=False) + "\n").encode()})
    dire(f"{HOTES[hote]} : {sum(r in voulu for r in ecarts)} fichier(s) écrit(s). Reste à régénérer son release.json, "
          "à lancer ses contrôles et à valider.")


def controler():
    """Défauts de la source, sans les projets."""
    bad = []
    for rel, src in sources().items():
        b = lire(src)
        for nom in HOTES.values():
            # le nom d'un projet n'a sa place que dans un bloc à lui : ailleurs, l'autre projet le montrerait
            for n, ligne in enumerate(commun(b.decode("utf-8", "replace")), 1):
                if ligne is not None and nom.lower() in ligne.lower():
                    bad.append(f"{rel}:{n} : « {nom} » hors d'un bloc [tx] ou [rx] (écrire AudioPiXx)")
    versions = {}
    for h in HOTES:
        try:
            fichiers = generer(h)
        except Erreur as e:
            return [str(e)]
        for rel, b in fichiers.items():
            try:
                if rel.endswith(".py"):
                    compile(b, rel, "exec")
                elif rel.endswith(".json"):
                    m = json.loads(b)
                    if rel.endswith("/plugin.json"):
                        pid = rel.split("/")[0]
                        if m.get("id") != pid:
                            bad.append(f"{h} {rel} : id « {m.get('id')} », dossier « {pid} »")
                        if not VERSION.match(str(m.get("version"))):
                            bad.append(f"{h} {rel} : version « {m.get('version')} » (attendu : 1.2.3)")
                        versions.setdefault(pid, set()).add(m.get("version"))
                        if f"{pid}/image.svg" not in fichiers:
                            bad.append(f"{h} {pid} : image.svg absente")
            except (SyntaxError, ValueError) as e:
                bad.append(f"{h} {rel} : {e}")
            if re.search(rb"audiopixx", b, re.I):
                bad.append(f"{h} {rel} : nom neutre resté dans la version générée (casse inattendue ?)")
    bad += [f"{p} : versions différentes selon le projet : {v}" for p, v in versions.items() if len(v) > 1]
    return bad


def commun(texte):
    """Les lignes, None pour celles d'un bloc."""
    dans = False
    for ligne in texte.splitlines():
        m = REPERE.match(ligne)
        if m:
            dans = m.group(1) != "/"
        yield None if dans or m else ligne


def main(a):
    if len(a) == 3 and a[0] == "generer" and a[1] in HOTES:
        f = generer(a[1])
        ecrire(a[2], f)
        print(f"{HOTES[a[1]]} : {len(f)} fichiers dans {a[2]}")
        return 0
    if len(a) == 2 and a[0] == "etat":
        return int(etat(a[1]))
    if a[:1] == ["deposer"] and len(a) == 2 + ("--force" in a):
        deposer(next(x for x in a[1:] if x != "--force"), "--force" in a)
        return 0
    if a == ["controler"]:
        bad = controler()
        print("\n".join(bad) or "source : aucun défaut")
        return int(bool(bad))
    print(__doc__)
    return 2


if __name__ == "__main__":
    for flux in (sys.stdout, sys.stderr):
        flux.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main(sys.argv[1:]))
    except Erreur as e:
        sys.exit(f"Erreur : {e}")
