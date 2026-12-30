# [tx]
"""Alerte de signal : appelle une adresse web quand le son arrive sur l'entrée ligne, puis quand il s'arrête.
# [rx]
"""Alerte de signal : appelle une adresse web quand le récepteur se met à jouer, puis quand il se tait.
# [/]

# [tx]
Exemple de plugin AudioPiXx : lit les niveaux publiés par l'émetteur (20 fois par seconde), sans flux audio.
# [rx]
Exemple de plugin AudioPiXx : lit les niveaux publiés par le moteur audio (20 fois par seconde), sans flux audio.
# [/]
"""
import json, time, urllib.request

import audiopixx_plugin as ap

URL_ON = ap.setting("URL_ON", "")
URL_OFF = ap.setting("URL_OFF", "")
METHOD = ap.setting("METHOD", "POST")
THRESHOLD = ap.setting("THRESHOLD_DB", -50.0, float)
ON_DELAY = ap.setting("ON_DELAY", 1.0, float)
OFF_DELAY = ap.setting("OFF_DELAY", 120.0, float)

# [tx]
RETRY_MIN, RETRY_MAX = 5.0, 300.0           # s avant un nouvel essai : doublé à chaque échec, jusqu'à 5 min

# [/]
last_call = "aucun"


def call(event, db):
# [tx]
    """Appel de l'adresse correspondant à l'événement (on / off) ; résultat noté pour la page web. True si l'appel a
    raté et mérite un nouvel essai (réseau coupé, serveur qui redémarre)."""
# [rx]
    """Appel de l'adresse correspondant à l'événement (on / off) ; résultat noté pour la page web."""
# [/]
    global last_call
    url = URL_ON if event == "on" else URL_OFF
    stamp = time.strftime("%H:%M:%S")
    if not url:
        last_call = f"{stamp} · {event} : pas d'adresse"
        return
# [tx]
    data, failed = None, None
# [rx]
    data = None
# [/]
    if METHOD == "POST":
        data = json.dumps({"event": event, "level_db": round(db, 1), "source": "AudioPiXx"}).encode()
    try:                                    # dès ici : une adresse sans http:// est refusée par Request
        req = urllib.request.Request(url, data=data, method=METHOD, headers={
            "Content-Type": "application/json", "User-Agent": f"AudioPiXx-plugin/{ap.__version__}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            last_call = f"{stamp} · {event} : HTTP {r.status}"
    except ValueError:                      # le message de Python citerait l'adresse entière
        last_call = f"{stamp} · {event} : échec (adresse invalide : http:// ou https:// attendu)"
    except Exception as e:                  # adresse injoignable, refus… : noté, on continue
        last_call = f"{stamp} · {event} : échec ({getattr(e, 'reason', e)})"
# [tx]
        failed = True
# [/]
    ap.log(f"Appel {event} -> {last_call}")      # sans l'adresse : elle contient souvent un jeton secret
# [tx]
    return failed


def notify(event, db, wait=0.0):
    """Appel, et nouvel essai à prévoir s'il rate : (événement, instant, attente), sinon None. Perdu, l'événement
    laisserait l'ampli allumé (ou éteint) jusqu'au prochain changement ; ce changement-là annule les essais en cours."""
    if not call(event, db):
        return None
    wait = min(wait * 2 or RETRY_MIN, RETRY_MAX)
    ap.log(f"Nouvel essai dans {wait:g} s")
    return event, time.monotonic() + wait, wait
# [/]


def main():
    present = False
# [tx]
    retry = None                            # appel raté à refaire : (événement, instant, attente)
# [/]
    since = time.monotonic()                # début de l'état contraire (son pendant le silence, ou l'inverse)
    shown = 0.0
    ap.log(f"Seuil {THRESHOLD:g} dBFS, son après {ON_DELAY:g} s, silence après {OFF_DELAY:g} s")
    while not ap.stopping.is_set():
        now = time.monotonic()
        lv = ap.level()
        db = ap.peak_db(lv)
        loud = db >= THRESHOLD
        if loud == present:
            since = now
        elif now - since >= (ON_DELAY if loud else OFF_DELAY):
            present = loud
            since = now
# [tx]
            retry = notify("on" if present else "off", db)
        if retry and now >= retry[1]:
            retry = notify(retry[0], db, retry[2])
# [rx]
            call("on" if present else "off", db)
# [/]

        act = ap.command()
        if act in ("test_on", "test_off"):
            call(act[5:], db)
        if now - shown >= 1 or act:
            shown = now
            if lv is None:
# [tx]
                text, ok = "Émetteur arrêté", False
# [rx]
                text, ok = "Moteur audio arrêté", False
# [/]
            else:
                text, ok = ("Son présent" if present else "Silence"), (True if present else None)
            ap.status(text, ok, Niveau=f"{db:.0f} dBFS" if db > -120 else "—",
                      Seuil=f"{THRESHOLD:g} dBFS", Dernier_appel=last_call)
        time.sleep(0.1)


if __name__ == "__main__":
    main()
