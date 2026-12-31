# Règles de plugin.json de AudioPiTx, extraites de web/audiopitx_plugins.py par « apx.py contrat » : ne pas modifier ici.
# ruff: noqa
# --- fin de l'en-tête
import json, os, re
ID_RX = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}\Z")
KEY_RX = re.compile(r"^[A-Z][A-Z0-9_]{0,39}\Z")
ACT_RX = re.compile(r"^[a-z0-9_-]{1,32}\Z")
CMD_RX = re.compile(r"^[A-Za-z0-9._+-]{1,40}\Z")
PKG_RX = re.compile(r"^[a-z0-9][a-z0-9+.-]{0,61}[a-z0-9+.]\Z")
CTRL_RX = re.compile(r"[\x00-\x1f\x7f]")
RESERVED = {"lib", "catalog"}
ENV_RESERVED = {"PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LANGUAGE", "TZ", "PWD", "TERM", "TMPDIR",
                "STATE_DIRECTORY", "RUNTIME_DIRECTORY", "INVOCATION_ID", "JOURNAL_STREAM", "NOTIFY_SOCKET"}
ENV_PREFIXES = ("AUDIOPITX_", "PYTHON", "LD_", "LC_", "SYSTEMD_")
GROUPS = ("audio", "gpio", "i2c", "spi", "dialout", "video")
APIS = ("eq", "plugins", "storage")
STORAGE = ("usb",)
DSP = {"peq": "égaliseur paramétrique", "geq10": "égaliseur 10 bandes", "filter": "filtre résonant",
       "echo": "écho et réverbération", "delay": "délai analogique", "siren": "sirène dub", "mixer": "mixage"}
CATEGORIES = {"tone": "Correction et égalisation", "effects": "Effets pour le direct", "capture": "Enregistrement et mesure",
              "stream": "Diffusion du son", "control": "Pilotage et domotique", "network": "Réseau et accès à distance",
              "other": "Autres plugins"}
OTHER = "other"
HARDWARE = {'ir-tx': 'émetteur infrarouge (GPIO12, broche 32)', 'ir-rx': 'récepteur infrarouge', 'bluetooth': 'Bluetooth (intégré ou clé USB)', 'zerotier': 'réseau privé ZeroTier (service zerotier-one)'}
TYPES = ("text", "password", "number", "bool", "select", "url")
INTERP = {"python3": "/usr/bin/python3", "sh": "/bin/sh", "bash": "/bin/bash"}
MAX_IMAGE = 256 << 10


def _txt(m, key, n, required=False):
    v = m.get(key)
    if v is None or v == "":
        if required:
            raise ValueError(f"plugin.json : « {key} » manquant")
        return ""
    if not isinstance(v, str) or len(v) > n or CTRL_RX.search(v):
        raise ValueError(f"plugin.json : « {key} » invalide ({n} caractères max, sans retour à la ligne)")
    return v


def _num(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"plugin.json : {what} doit être un nombre")
    return v


def clean_value(spec, v):
    """Valeur d'un réglage, vérifiée et mise sous forme de texte ; ValueError si elle est invalide."""
    t, label = spec["type"], spec["label"]
    if v is None:
        v = ""
    if t == "bool":
        s = str(v).strip().lower()
        if s in ("1", "true", "on", "oui", "yes"):
            return "1"
        if s in ("0", "false", "off", "non", "no", ""):
            return "0"
        raise ValueError(f"{label} : oui ou non")
    s = str(v).strip() if not isinstance(v, bool) else ""
    if s == "":
        if spec.get("required"):
            raise ValueError(f"{label} : obligatoire")
        return ""
    if t == "number":
        try:
            x = float(s.replace(",", "."))
        except ValueError:
            raise ValueError(f"{label} : nombre attendu") from None
        if x != x or x in (float("inf"), float("-inf")):
            raise ValueError(f"{label} : nombre attendu")
        if "min" in spec and x < spec["min"] or "max" in spec and x > spec["max"]:
            raise ValueError(f"{label} : entre {spec.get('min', '…')} et {spec.get('max', '…')}")
        if float(spec.get("step", 1)).is_integer():
            if not x.is_integer():
                raise ValueError(f"{label} : nombre entier attendu")
            return str(int(x))
        return repr(x)
    if t == "select":
        if s not in [o[0] for o in spec["options"]]:
            raise ValueError(f"{label} : choix inconnu")
        return s
    if len(s) > spec.get("maxlength", 200) or CTRL_RX.search(s):
        raise ValueError(f"{label} : {spec.get('maxlength', 200)} caractères max, sans retour à la ligne")
    if t == "url" and not re.match(r"^https?://[^\s\"'<>\\]+$", s):
        raise ValueError(f"{label} : adresse http:// ou https:// attendue")
    return s


def _settings(raw):
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > 40:
        raise ValueError("plugin.json : « settings » doit être une liste (40 réglages max)")
    out, seen = [], set()
    for i, s in enumerate(raw, 1):
        if not isinstance(s, dict):
            raise ValueError(f"plugin.json : réglage n° {i} invalide")
        key = s.get("key")
        if not isinstance(key, str) or not KEY_RX.match(key) or key in seen:
            raise ValueError(f"plugin.json : clé de réglage « {key} » invalide (MAJUSCULES_ET_CHIFFRES, unique)")
        if key in ENV_RESERVED or key.startswith(ENV_PREFIXES):
            raise ValueError(f"plugin.json : clé de réglage « {key} » réservée au système")
        seen.add(key)
        spec = {"key": key, "label": _txt(s, "label", 80) or key, "help": _txt(s, "help", 300),
                "type": s.get("type", "text"), "required": bool(s.get("required"))}
        if spec["type"] not in TYPES:
            raise ValueError(f"plugin.json : type « {spec['type']} » inconnu ({', '.join(TYPES)})")
        if spec["type"] == "number":
            for k in ("min", "max", "step"):
                if k in s:
                    spec[k] = _num(s[k], f"« {k} » de {key}")
            if spec.get("step", 1) <= 0:
                raise ValueError(f"plugin.json : « step » de {key} doit être positif")
        if spec["type"] in ("text", "password", "url"):
            spec["maxlength"] = min(1000, max(1, int(_num(s.get("maxlength", 500 if spec["type"] == "url" else 200),
                                                          f"« maxlength » de {key}"))))
        if spec["type"] == "text" and s.get("choices") is True:     # liste publiée par le plugin en marche (son état)
            spec["choices"] = True
        if spec["type"] == "select":
            opts = s.get("options")
            if not isinstance(opts, list) or not 1 <= len(opts) <= 50:
                raise ValueError(f"plugin.json : « options » de {key} : liste de 1 à 50 choix")
            spec["options"] = []
            for o in opts:
                val, lab = (o, o) if isinstance(o, (str, int, float)) and not isinstance(o, bool) else \
                    (o[0], o[1]) if isinstance(o, list) and len(o) == 2 else (None, None)
                if val is None or CTRL_RX.search(str(val)) or CTRL_RX.search(str(lab)):
                    raise ValueError(f"plugin.json : choix de {key} invalide (texte, ou [valeur, libellé])")
                spec["options"].append([str(val)[:100], str(lab)[:100]])
        default = s.get("default", spec["options"][0][0] if spec["type"] == "select" else "")
        try:
            spec["default"] = clean_value(dict(spec, required=False), default)
        except ValueError as e:
            raise ValueError(f"plugin.json : valeur par défaut de {key} : {e}") from None
        out.append(spec)
    return out


def load_manifest(d):
    """plugin.json du dossier d, vérifié ; ValueError avec un message lisible sinon."""
    try:
        with open(os.path.join(d, "plugin.json"), encoding="utf-8") as f:
            m = json.load(f)
    except FileNotFoundError:
        raise ValueError("plugin.json absent") from None
    except (OSError, ValueError) as e:
        raise ValueError(f"plugin.json illisible : {e}") from None
    if not isinstance(m, dict):
        raise ValueError("plugin.json : objet JSON attendu")
    pid = m.get("id")
    if not isinstance(pid, str) or not ID_RX.match(pid) or pid in RESERVED:
        raise ValueError("plugin.json : « id » invalide (2 à 32 caractères : a-z, 0-9, tiret)")
    out = {"id": pid, "name": _txt(m, "name", 64, True), "version": _txt(m, "version", 32) or "0",
           "description": _txt(m, "description", 500), "author": _txt(m, "author", 100),
           "homepage": _txt(m, "homepage", 300)}
    if out["homepage"] and not re.match(r"^https?://\S+$", out["homepage"]):
        raise ValueError("plugin.json : « homepage » doit commencer par http:// ou https://")
    cat = m.get("category")
    out["category"] = cat if isinstance(cat, str) and cat in CATEGORIES else OTHER

    exe = m.get("exec")
    if isinstance(exe, str):
        exe = [exe]
    if not isinstance(exe, list) or not 1 <= len(exe) <= 16 \
            or any(not isinstance(a, str) or not a or len(a) > 200 or CTRL_RX.search(a) for a in exe):
        raise ValueError("plugin.json : « exec » invalide, par exemple [\"python3\", \"main.py\"]")
    if exe[0] not in INTERP:
        p = os.path.normpath(exe[0])
        if os.path.isabs(p) or p.startswith("..") or not os.path.isfile(os.path.join(d, p)):
            raise ValueError(f"plugin.json : programme « {exe[0]} » absent du plugin "
                             f"(ou interpréteur : {', '.join(INTERP)})")
    out["exec"] = exe

    groups = m.get("groups") or []
    if not isinstance(groups, list) or any(g not in GROUPS for g in groups):
        raise ValueError(f"plugin.json : « groups » possibles : {', '.join(GROUPS)}")
    out["groups"] = sorted(set(groups))
    req = m.get("requires") or []
    if not isinstance(req, list) or len(req) > 10 or any(not isinstance(c, str) or not CMD_RX.match(c) for c in req):
        raise ValueError("plugin.json : « requires » : liste de commandes système (10 max)")
    out["requires"] = req
    pkgs = m.get("apt") or []
    if not isinstance(pkgs, list) or len(pkgs) > 10 or any(not isinstance(p, str) or not PKG_RX.match(p) for p in pkgs):
        raise ValueError("plugin.json : « apt » : liste de paquets Debian (10 max)")
    out["apt"] = pkgs
    apis = m.get("api") or []
    if not isinstance(apis, list) or any(a not in APIS for a in apis):
        raise ValueError(f"plugin.json : « api » possibles : {', '.join(APIS)}")
    out["api"] = sorted(set(apis))
    dsp = m.get("dsp") or []
    if not isinstance(dsp, list) or any(x not in DSP for x in dsp):
        raise ValueError(f"plugin.json : « dsp » possibles : {', '.join(DSP)}")
    out["dsp"] = sorted(set(dsp))
    storage = m.get("storage") or []
    if not isinstance(storage, list) or any(x not in STORAGE for x in storage):
        raise ValueError(f"plugin.json : « storage » possibles : {', '.join(STORAGE)}")
    out["storage"] = sorted(set(storage))
    out["settings"] = _settings(m.get("settings"))
    # « hardware » : {"ir-tx": {}, "ir-rx": {"pin": "RÉGLAGE"}, "bluetooth": {"setting": "RÉGLAGE"}} ; la broche du
    # récepteur infrarouge, la qualité SBC du Bluetooth viennent d'un réglage du plugin
    hw = m.get("hardware") or {}
    if isinstance(hw, list):
        hw = {k: {} for k in hw if isinstance(k, str)}
    if not isinstance(hw, dict) or any(k not in HARDWARE or not isinstance(v, dict) for k, v in hw.items()):
        raise ValueError(f"plugin.json : « hardware » possibles : {', '.join(HARDWARE)}")
    keys = [s["key"] for s in out["settings"]]
    out["hardware"] = {}
    for k, v in sorted(hw.items()):
        out["hardware"][k] = {}
        for field in ("pin", "setting"):
            ref = v.get(field)
            if ref is not None and ref not in keys:
                raise ValueError(f"plugin.json : « {field} » de {k} : clé d'un réglage du plugin attendue")
            if ref:
                out["hardware"][k][field] = ref

    acts = m.get("actions") or []
    if not isinstance(acts, list) or len(acts) > 32:
        raise ValueError("plugin.json : « actions » : liste de 32 boutons max")
    out["actions"] = []
    for a in acts:
        if not isinstance(a, dict) or not isinstance(a.get("id"), str) or not ACT_RX.match(a["id"]):
            raise ValueError("plugin.json : action invalide (id : a-z, 0-9, _ et -)")
        out["actions"].append({"id": a["id"], "label": _txt(a, "label", 40) or a["id"],
                               "confirm": _txt(a, "confirm", 200)})

    wp = m.get("web_port")
    if wp is not None and not (isinstance(wp, int) and not isinstance(wp, bool) and 1 <= wp <= 65535
                               or isinstance(wp, str) and wp in [s["key"] for s in out["settings"]]):
        raise ValueError("plugin.json : « web_port » : numéro de port, ou clé d'un réglage qui le contient")
    out["web_port"] = wp
    return out
