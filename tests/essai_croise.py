#!/usr/bin/env python3
"""Essai croisé : les plugins générés tiennent-ils dans les deux projets ?

Pour chaque dépôt donné, une copie de son dernier commit est faite dans un dossier temporaire (le dépôt n'est jamais
modifié), la version générée y est déposée, puis :
- chaque plugin.json est lu par le gestionnaire de plugins de ce projet, comme sur le Pi ;
- chaque fonction du SDK appelée par un plugin existe dans le SDK de ce projet ;
- les contrôles de ce projet qui touchent aux plugins sont lancés. Un contrôle raté est relancé sur la copie d'origine :
  s'il y échoue aussi, le défaut vient du projet et n'est que signalé.

    python tests/essai_croise.py ../AudioPiTx ../AudioPiRx
"""
import ast, concurrent.futures, glob, importlib.util, io, os, re, shutil, subprocess, sys, tarfile, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import apx  # noqa: E402

# (commande, programme requis, module Python requis)
CONTROLES = {
    "tx": [("tools/langues.py", None, None), ("tools/test_html.py", None, None), ("tools/ir/test_irproto.py", None, None),
           ("tools/test_bt_appareils.py", None, None), ("tools/test_bt_codec.py", None, None),
           ("tools/test_bt_connexion.py", None, None), ("tools/test_autoeq.py", None, "numpy"),
           # un navigateur par plugin : quatre fois plus vite qu'à la suite
           *((f"tools/test_pages_plugins.py {p}", None, "numpy") for p in ("midi", "ir", "analyzer", "recorder"))],
    "rx": [("tests/test_plugins.py", None, None), ("tests/check_pages.py", "node", None), ("tests/test_web.py", None, None),
           ("tests/test_api.py", None, None)],
}
MANIFESTES = """
import glob, os, sys
sys.path.insert(0, "web")
m = __import__(sys.argv[1])
for p in sorted(glob.glob("plugins/*/plugin.json")):
    try:
        m.load_manifest(os.path.dirname(p))
    except ValueError as e:
        print(p, ":", e)
        sys.exit(1)
"""


def copie(depot, ou):
    os.makedirs(ou)
    tar = subprocess.run(["git", "-C", depot, "archive", "HEAD"], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(ou, filter="data")


def lancer(cmd, ou):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    try:
        r = subprocess.run([sys.executable, *cmd], cwd=ou, env=env, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=600)
    except subprocess.TimeoutExpired:
        return 124, "délai de 10 min dépassé"
    return r.returncode, r.stdout + r.stderr


def sdk_manquant(ou, nom):
    """Fonctions « ap.… » appelées par un plugin et absentes du SDK de ce projet."""
    with open(os.path.join(ou, "plugins", "sdk", nom + "_plugin.py"), encoding="utf-8") as f:
        arbre = ast.parse(f.read())
    connus = {"__name__", "__file__"}
    for n in ast.walk(arbre):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            connus.add(n.name)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            connus.add(n.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            connus.update((a.asname or a.name).split(".")[0] for a in n.names)
    out = set()
    for p in glob.glob(os.path.join(ou, "plugins", "*", "*.py")):
        if os.path.basename(os.path.dirname(p)) == "sdk":
            continue
        with open(p, encoding="utf-8") as f:
            for n in ast.walk(ast.parse(f.read())):
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "ap" \
                        and n.attr not in connus:
                    out.add(f"{os.path.relpath(p, ou)}:{n.lineno} : ap.{n.attr}")
    return sorted(out)


def prete(depot, ou, deposer=True):
    """Copie du projet dans son propre dossier : les contrôles lancés ensemble ne se gênent pas."""
    copie(depot, ou)
    if deposer:
        apx.deposer(ou, force=True, dire=lambda *_: None, essai=apx.en_essai(ou))         # une branche liée peut inclure un plugin en essai
    return ou


def controle(depot, tmp, script, prog, module):
    """(texte à montrer, raté)."""
    manque = prog if prog and not shutil.which(prog) else \
        module if module and importlib.util.find_spec(module) is None else None
    if manque:                              # dans la CI tout est installé : un contrôle sauté est un défaut
        return f"SAUTÉ {script} ({manque} absent)", bool(os.environ.get("CI"))
    t, base = time.monotonic(), os.path.join(tmp, re.sub(r"[/ ]", "-", script))
    code, texte = lancer(script.split(), prete(depot, base + "-apres"))
    if not code:
        sauts = [x.strip() for x in texte.splitlines() if "saut" in x.lower() or "absent :" in x.lower()]
        return f"ok    {script} ({time.monotonic() - t:.0f} s)" + (f"  {sauts[0][:100]}" if sauts else ""), False
    fin = "\n".join("    " + x for x in texte.strip().splitlines()[-25:])
    if lancer(script.split(), prete(depot, base + "-avant", False))[0]:
        return f"DÉJÀ  {script} : échoue aussi sans les plugins d'ici\n{fin}", False
    return f"ÉCHEC {script}\n{fin}", True


def manifestes(depot, tmp, nom):
    ou = prete(depot, os.path.join(tmp, "manifestes"))
    code, texte = lancer(["-c", MANIFESTES, nom.lower() + "_plugins"], ou)
    manque = sdk_manquant(ou, nom.lower())
    return (("ÉCHEC " if code else "ok    ") + "plugin.json lus par la page" + (f"\n{texte}" if code else "") + "\n"
            + ("ÉCHEC " if manque else "ok    ") + "SDK : fonctions appelées présentes" + "".join("\n  " + x for x in manque),
            bool(code or manque))


def essais(depots):
    rates = 0
    with tempfile.TemporaryDirectory(prefix="ap-plugins-", ignore_cleanup_errors=True) as tmp, \
            concurrent.futures.ThreadPoolExecutor(max(2, min(8, (os.cpu_count() or 2) // 2))) as pool:
        suites = []
        for d in depots:
            hote = apx.quel_hote(d)
            nom, t = apx.HOTES[hote], os.path.join(tmp, hote)
            suites.append((nom, [pool.submit(manifestes, d, t, nom)]
                           + [pool.submit(controle, d, t, *c) for c in CONTROLES[hote]]))
        for nom, taches in suites:
            print(f"== {nom}")
            for x in taches:
                texte, rate = x.result()
                print(texte)
                rates += rate
    return rates


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    n = essais([os.path.abspath(d) for d in sys.argv[1:]])
    print(f"\n{n} échec(s)" if n else "\nTout est bon")
    sys.exit(bool(n))
