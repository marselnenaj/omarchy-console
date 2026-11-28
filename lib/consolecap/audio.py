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
