"""User settings in ~/.config/console-capture/settings.json, validated on read."""
import json
import os
import tempfile

UPSCALERS = ("artcnn", "artcnn-strong", "fsr", "dlss", "off")
CAPTURE_CARD = ("auto", "on", "off")  # off: Remote Play only, nothing about capture cards shows
ANTIALIAS = ("off", "fxaa", "smaa")  # SMAA keeps edges and text sharp; FXAA is softer
FRAMEGEN_METHODS = ("mvtools", "rife")
CONSOLES = ("playstation-5", "playstation-4", "xbox-series", "xbox-one", "switch-2", "switch",
            "steam-deck", "pc", "camera", "other")
CONSOLE_NAMES = {
    "playstation-5": "PlayStation 5", "playstation-4": "PlayStation 4", "xbox-series": "Xbox Series X|S",
    "xbox-one": "Xbox One", "switch-2": "Nintendo Switch 2", "switch": "Nintendo Switch",
    "steam-deck": "Steam Deck", "pc": "PC", "camera": "Camera", "other": "",
}

DEFAULTS = {
    "card": "",
    "mode": "",
    "consoles": {},
    "upscaler": "fsr",
    "antialias": "smaa",
    "framegen": False,
    "framegenTarget": 60,
    "framegenMethod": "mvtools",
    "gameFps": 30,
    "fullscreen": False,
    "monitor": "",
    "autoOpen": False,
    "pauseUnits": [],
    "lagGuard": True,
    "replay": False,
    "hdr": False,
    "captureCard": "auto",  # auto: Remote Play only until a capture card has been seen once
    # Mbit/s for PlayStation Remote Play at 1080p60, or "auto": measured before each start
    # (cable 100, the bridge maximum; Wi-Fi 10 to 30 by its jitter; Tailscale 30).
    "remoteBitrate": "auto",
    # Switch this computer's Tailscale "accept routes" before each Remote Play start: off when
    # the console answers on the local network, on when it does not. Opt-in, since it is a
    # setting for the whole computer.
    "autoRoutes": False,
}


def config_dir():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "console-capture")


def path():
    return os.path.join(config_dir(), "settings.json")


def clean(raw):
    s = dict(DEFAULTS)
    if not isinstance(raw, dict):
        return s
    if isinstance(raw.get("card"), str):
        s["card"] = raw["card"][:200]
    if isinstance(raw.get("mode"), str):
        s["mode"] = raw["mode"][:40]
    if isinstance(raw.get("consoles"), dict):
        s["consoles"] = {str(k)[:200]: v for k, v in raw["consoles"].items() if v in CONSOLES}
    if raw.get("upscaler") in UPSCALERS:
        s["upscaler"] = raw["upscaler"]
    for key in ("framegen", "fullscreen", "autoOpen", "lagGuard", "replay", "hdr", "autoRoutes"):
        if isinstance(raw.get(key), bool):
            s[key] = raw[key]
    aa = raw.get("antialias")
    if aa in ANTIALIAS:
        s["antialias"] = aa
    elif isinstance(aa, bool):  # before 0.2: on meant FXAA; SMAA is the better default now
        s["antialias"] = "smaa" if aa else "off"
    if raw.get("captureCard") in CAPTURE_CARD:
        s["captureCard"] = raw["captureCard"]
    if raw.get("remoteBitrate") == "auto" or (isinstance(raw.get("remoteBitrate"), int) and 2 <= raw["remoteBitrate"] <= 100):
        s["remoteBitrate"] = raw["remoteBitrate"]
    if raw.get("framegenMethod") in FRAMEGEN_METHODS:
        s["framegenMethod"] = raw["framegenMethod"]
    if raw.get("framegenTarget") in (60, 120):
        s["framegenTarget"] = raw["framegenTarget"]
    if raw.get("gameFps") in (30, 60):
        s["gameFps"] = raw["gameFps"]
    if isinstance(raw.get("monitor"), str):
        s["monitor"] = raw["monitor"][:64]
    units = raw.get("pauseUnits")
    if isinstance(units, list):
        s["pauseUnits"] = [u for u in units if isinstance(u, str) and u and "/" not in u][:20]
    return s


def load():
    try:
        with open(path(), encoding="utf-8") as handle:
            return clean(json.load(handle))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(settings):
    os.makedirs(config_dir(), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=config_dir(), prefix=".settings-")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(clean(settings), handle, indent=2)
        handle.write("\n")
    os.replace(tmp, path())


def set_value(settings, key, value):
    """Apply one `set key value` from the panel; returns False when refused."""
    if key == "upscaler" and value in UPSCALERS:
        settings[key] = value
    elif key == "antialias" and value in ANTIALIAS + ("on",):
        settings[key] = "smaa" if value == "on" else value
    elif key in ("framegen", "fullscreen", "autoOpen", "lagGuard", "replay", "hdr") and value in ("on", "off"):
        settings[key] = value == "on"
    elif key == "remoteBitrate" and (value == "auto" or (value.isdigit() and 2 <= int(value) <= 100)):
        settings[key] = value if value == "auto" else int(value)
    elif key == "captureCard" and value in CAPTURE_CARD:
        settings[key] = value
    elif key == "framegenMethod" and value in FRAMEGEN_METHODS:
        settings[key] = value
    elif key == "framegenTarget" and value in ("60", "120"):
        settings[key] = int(value)
    elif key == "gameFps" and value in ("30", "60"):
        settings[key] = int(value)
    elif key == "mode":
        settings[key] = "" if value == "auto" else value[:40]
    elif key == "card":
        settings[key] = value[:200]
    elif key == "monitor":
        settings[key] = value[:64]
    else:
        return False
    return True
