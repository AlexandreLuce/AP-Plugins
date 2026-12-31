#!/usr/bin/env python3
"""Tous les essais de tests/test_*.py par morceaux indépendants, plusieurs à la fois : python tests/tout.py [mot…]
Un mot ne garde que les morceaux qui le contiennent. Les mêmes essais que lancés un par un ; les longs d'abord."""
import ast, glob, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

ICI = os.path.dirname(os.path.abspath(__file__))
SEPARES = ("test_coordination.py", "test_coeur.py", "test_approbation.py")       # chaque essai y prépare ses propres dossiers

DELAI = 300                                              # s par morceau ; au-delà, c'est un échec


def morceaux():
    for f in sorted(glob.glob(os.path.join(ICI, "test_*.py")), key=lambda f: (os.path.basename(f) not in SEPARES, f)):
        nom, a = os.path.basename(f), None
        if nom in SEPARES:
            with open(f, encoding="utf-8") as h:
                a = ast.parse(h.read())
        essais = [f"{c.name}.{m.name}" for c in (a.body if a else ()) if isinstance(c, ast.ClassDef)
                  for m in c.body if isinstance(m, ast.FunctionDef) and m.name.startswith("test")]
        yield from ((nom, e) for e in essais or [""])


def lancer(m):
    t = time.monotonic()
    try:
        r = subprocess.run([sys.executable, os.path.join(ICI, m[0]), *filter(None, m[1:])], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", timeout=DELAI,
                           env=dict(os.environ, PYTHONUTF8="1"))
    except subprocess.TimeoutExpired as e:
        return m, 1, f"{e.stdout.decode('utf-8', 'replace') if isinstance(e.stdout, bytes) else e.stdout or ''}\narrêté : plus de {DELAI} s", time.monotonic() - t
    return m, r.returncode, r.stdout, time.monotonic() - t


def main(mots):
    tous = [m for m in morceaux() if not mots or any(x in " ".join(m) for x in mots)]
    if not tous:
        print("aucun essai de ce nom")
        return 2
    with ThreadPoolExecutor(max(1, min(6, (os.cpu_count() or 2) // 2))) as ex:
        faits = list(ex.map(lancer, tous))
    for m, code, texte, _ in faits:
        if code:
            print(f"== ÉCHEC {' '.join(m)}\n{texte[-4000:]}")
    m, _, _, s = max(faits, key=lambda x: x[3])
    print(f"{len(faits)} morceaux, {sum(bool(f[1]) for f in faits)} échec(s) ; le plus long : {' '.join(m)}, {s:.0f} s")
    return int(any(f[1] for f in faits))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
