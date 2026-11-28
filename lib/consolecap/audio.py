"""Pair a capture card with its own audio input (the same USB device)."""
import json
import subprocess


def list_sources():
    try:
        out = subprocess.run(["pactl", "-f", "json", "list", "sources"],
                             capture_output=True, text=True, timeout=3)
        return json.loads(out.stdout or "[]")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []


def match_source(sources, usb_path):
    """The input source whose sysfs path sits under the card's USB device."""
    if not usb_path:
        return None
    usb = usb_path.replace("/sys", "", 1).rstrip("/") + "/"
    for source in sources:
        props = source.get("properties") or {}
        if source.get("name", "").endswith(".monitor") or props.get("device.class") == "monitor":
            continue
        sysfs = props.get("sysfs.path", "")
        if sysfs.startswith(usb):
            return source.get("name")
    return None


def _console_stream():
    try:
        out = subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"], capture_output=True, text=True, timeout=3)
        streams = json.loads(out.stdout or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return next((s for s in streams if (s.get("properties") or {}).get("application.name") == "Console"), None)


def volume():
    """{"level": percent, "muted": bool} of the game sound stream, or None."""
    stream = _console_stream()
    if not stream:
        return None
    levels = [int(str(ch.get("value_percent", "100%")).rstrip("%") or 100) for ch in (stream.get("volume") or {}).values()]
    return {"level": max(levels) if levels else 100, "muted": bool(stream.get("mute"))}


def set_volume(value):
    """value: "up", "down", "mute" (toggle) or a percent."""
    stream = _console_stream()
    if not stream:
        return False
    index = str(stream["index"])
    if value == "mute":
        args = ["set-sink-input-mute", index, "toggle"]
    elif value in ("up", "down"):
        args = ["set-sink-input-volume", index, "+5%" if value == "up" else "-5%"]
    else:
        level = max(0, min(150, int(value)))
        args = ["set-sink-input-volume", index, "%d%%" % level]
    return subprocess.run(["pactl"] + args, capture_output=True, check=False).returncode == 0
