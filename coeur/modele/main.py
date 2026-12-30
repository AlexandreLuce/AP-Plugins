"""mon-plugin : à décrire."""
import audiopixx_plugin as ap

THRESHOLD = ap.setting("THRESHOLD_DB", -50.0, float)


def main():
    while not ap.stopping.is_set():
        if ap.command() == "bonjour":
            ap.log("Bonjour depuis AudioPiXx")
        lv = ap.level()
        db = ap.peak_db(lv)
        if lv is None:
            ap.status("Moteur audio arrêté", False)
        else:
            ap.status("Son présent" if db >= THRESHOLD else "Silence", True if db >= THRESHOLD else None,
                      Niveau=f"{db:.0f} dBFS" if db > -120 else "—")
        ap.stopping.wait(1)


if __name__ == "__main__":
    main()
