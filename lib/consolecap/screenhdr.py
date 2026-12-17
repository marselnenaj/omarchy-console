"""HDR on the player's screen only while playing.

Hyprland can run a monitor in HDR (cm "hdr", 10 bits), but most people do not want their
desktop in HDR all day. While the player runs with HDR on, Console switches only its own
screen to HDR and puts it back exactly as it was afterwards. Monitor daemons that reapply
their profile on any change (hyprmoncfg, kanshi, shikane) are paused for that time, or they
would switch the screen back within seconds.

A state file in the runtime directory lets a later start or `console-capture quit` restore
the screen when a player was killed before it could.
"""
import json
import os
import subprocess

DAEMONS = ("hyprmoncfgd.service", "kanshi.service", "shikane.service")


def _run(args, timeout=3):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def monitors():
    try:
        return json.loads(_run(["hyprctl", "monitors", "-j"]) or "[]")
    except ValueError:
        return []


def find(name):
    ms = monitors()
    return next((m for m in ms if m.get("name") == name), None) or \
        next((m for m in ms if m.get("focused")), None)


def is_hdr(m):
    return "hdr" in str(m.get("colorManagementPreset", "")).lower()


def _ten_bit(m):
    return "2101010" in str(m.get("currentFormat", ""))


def _lua_quote(value):
    """Encode value safely as a Lua double-quoted string literal."""
    out = []
    for ch in str(value):
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif code < 0x20 or code == 0x7F:
            out.append(f"\\{code:03d}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _legacy_clean(value):
    """Strip characters that would break comma/newline-delimited hyprctl keyword syntax."""
    return "".join(ch for ch in str(value) if ch not in ",\r\n" and ord(ch) >= 0x20 and ord(ch) != 0x7F)


def lua_rule(m, cm, bitdepth):
    """The monitor as an hl.monitor() rule for Hyprland's Lua config, with cm and bit depth."""
    fields = [
        "output = %s" % _lua_quote("desc:" + str(m.get("description", ""))),
        'mode = "%dx%d@%.2f"' % (m["width"], m["height"], m.get("refreshRate", 60)),
        'position = "%dx%d"' % (m.get("x", 0), m.get("y", 0)),
        "scale = %g" % m.get("scale", 1),
        "transform = %d" % m.get("transform", 0),
        "vrr = %d" % (1 if m.get("vrr") else 0),
        "bitdepth = %d" % bitdepth,
        "cm = %s" % _lua_quote(cm),
    ]
    if m.get("sdrMinLuminance") is not None:
        fields.append("sdr_min_luminance = %g" % m["sdrMinLuminance"])
    if m.get("sdrMaxLuminance") is not None:
        fields.append("sdr_max_luminance = %g" % m["sdrMaxLuminance"])
    return "hl.monitor({ %s })" % ", ".join(fields)


def legacy_rule(m, cm, bitdepth):
    """The same for the classic hyprland.conf `monitor =` syntax."""
    return "desc:%s,%dx%d@%.2f,%dx%d,%g,transform,%d,vrr,%d,bitdepth,%d,cm,%s" % (
        _legacy_clean(m.get("description", "")), m["width"], m["height"], m.get("refreshRate", 60),
        m.get("x", 0), m.get("y", 0), m.get("scale", 1), m.get("transform", 0),
        1 if m.get("vrr") else 0, bitdepth, _legacy_clean(cm))


def _apply(m, cm, bitdepth):
    out = _run(["hyprctl", "keyword", "monitor", legacy_rule(m, cm, bitdepth)])
    if "non-legacy" in out or "eval" in out.lower():
        _run(["hyprctl", "eval", lua_rule(m, cm, bitdepth)])


def _active(unit):
    return _run(["systemctl", "--user", "is-active", unit]).strip() == "active"


def _state_path(runtime):
    return os.path.join(runtime, "hdr-screen.json")


def enable(name, runtime):
    """Switch the screen to HDR; returns True when it changed something to undo later."""
    restore(runtime)  # a player that was killed may have left a screen in HDR
    m = find(name)
    if not m or is_hdr(m):
        return False
    paused = [u for u in DAEMONS if _active(u)]
    for unit in paused:
        _run(["systemctl", "--user", "freeze", unit])
    state = {"monitor": m, "paused": paused}
    with open(_state_path(runtime), "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    _apply(m, "hdr", 10)
    return True


def restore(runtime):
    """Put the screen back as it was and let the paused daemons run again."""
    try:
        with open(_state_path(runtime), encoding="utf-8") as handle:
            state = json.load(handle)
    except (OSError, ValueError):
        return False
    m = state.get("monitor") or {}
    if m.get("width"):
        _apply(m, m.get("colorManagementPreset") or "srgb", 10 if _ten_bit(m) else 8)
    for unit in state.get("paused", []):
        _run(["systemctl", "--user", "thaw", unit])
    try:
        os.remove(_state_path(runtime))
    except OSError:
        pass
    return True
