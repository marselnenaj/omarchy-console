"""Recording and the replay buffer through gpu-screen-recorder (what Omarchy's own recorder uses).

The picture comes from the screen, not from the capture card (which only one program can
read): the player's monitor when it is full screen, else the player window's area. The sound
comes straight from the card's audio input, so a clip holds only the game.
"""
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import time

from . import audio, paths, procs

APP_ID = "console-capture"


def available():
    return shutil.which("gpu-screen-recorder") is not None


def _runtime():
    return paths.runtime_dir()


def videos_dir():
    """XDG Videos/Console."""
    base = os.path.expanduser("~/Videos")
    try:
        with open(os.path.expanduser("~/.config/user-dirs.dirs"), encoding="utf-8") as handle:
            for line in handle:
                m = re.match(r'XDG_VIDEOS_DIR="(.+)"', line.strip())
                if m:
                    base = m.group(1).replace("$HOME", os.path.expanduser("~"))
    except OSError:
        pass
    path = os.path.join(base, "Console")
    os.makedirs(path, exist_ok=True)
    return path


def _hypr(what):
    try:
        return json.loads(subprocess.run(["hyprctl", what, "-j"], capture_output=True, text=True,
                                         timeout=2).stdout or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def capture_target():
    """gpu-screen-recorder -w arguments for the player window, or None when it is not open."""
    window = next((c for c in _hypr("clients") if c.get("class") == APP_ID), None)
    if not window:
        return None
    if window.get("fullscreen"):
        monitor = next((m for m in _hypr("monitors") if m.get("id") == window.get("monitor")), None)
        if monitor:
            return ["-w", monitor["name"]]
    (x, y), (w, h) = window.get("at", (0, 0)), window.get("size", (0, 0))
    if w < 16 or h < 16:
        return None
    return ["-w", "region", "-region", "%dx%d+%d+%d" % (w // 2 * 2, h // 2 * 2, x, y)]


def _sound(card):
    if card and card.get("remote"):
        return "app:Console"  # the bridge plays the game's sound as its own "Console" stream
    source = audio.match_source(audio.list_sources(), card.get("usbPath", "")) if card else None
    return source or "default_output"


def _identity(pid):
    """(start time, executable name) of a process of this user, or None: a PID alone can be
    reused by an unrelated process after the recorder died."""
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8") as handle:
            fields = handle.read().rpartition(")")[2].split()
        if os.stat("/proc/%d" % pid).st_uid != os.getuid():
            return None
        exe = os.path.basename(os.readlink("/proc/%d/exe" % pid)).removesuffix(" (deleted)")
        return fields[19], exe  # field 22 of stat: start time in clock ticks since boot
    except (OSError, ValueError, IndexError):
        return None


def _forget(name):
    try:
        os.remove(os.path.join(_runtime(), name + ".json"))
    except OSError:
        pass


def _alive(name):
    """The recorder's state, only while that very gpu-screen-recorder process still runs;
    stale state (it exited, or its PID now belongs to something else) is removed."""
    try:
        with open(os.path.join(_runtime(), name + ".json"), encoding="utf-8") as handle:
            info = json.load(handle)
        pid = int(info["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    ident = _identity(pid)
    if not ident or ident[1] != "gpu-screen-recorder" or ident[0] != info.get("start"):
        _forget(name)
        return None
    return info


def _signal(name, sig):
    """Signal the recorder, checked again right before; False when it is not that process."""
    info = _alive(name)
    if not info:
        return False
    try:
        os.kill(int(info["pid"]), sig)
    except OSError:
        return False
    return True


def _start(name, args, extra):
    log = open(os.path.join(_runtime(), name + ".log"), "w")
    proc = subprocess.Popen(["gpu-screen-recorder"] + args, stdout=log, stderr=log,
                            stdin=subprocess.DEVNULL, start_new_session=True)
    ident = _identity(proc.pid)
    info = dict(extra, pid=proc.pid, since=int(time.time()), start=ident[0] if ident else "")
    with open(os.path.join(_runtime(), name + ".json"), "w", encoding="utf-8") as handle:
        json.dump(info, handle)
    time.sleep(0.4)
    if proc.poll() is not None:
        os.remove(os.path.join(_runtime(), name + ".json"))
        return None
    return info


def _stop(name, sig=signal.SIGINT):
    info = _alive(name)
    if not info or not _signal(name, sig):
        return False
    pid, start = int(info["pid"]), info.get("start")
    for _ in range(50):  # the file is finished when the process exits
        ident = _identity(pid)
        if not ident or ident[0] != start:
            break
        time.sleep(0.1)
    _forget(name)
    return True


def record_start(card):
    if _alive("record") or not available():
        return _alive("record")
    target = capture_target()
    if not target:
        return None
    name = time.strftime("Console %Y-%m-%d %H-%M-%S.mp4")
    path = os.path.join(videos_dir(), name)
    return _start("record", target + ["-f", "60", "-a", _sound(card), "-q", "very_high", "-c", "mp4",
                                      "-o", path], {"file": path})


def record_stop():
    info = _alive("record")
    stopped = _stop("record")
    if stopped and info:
        _remember(info.get("file", ""))
    return stopped


class _Lock:
    """One start or stop at a time: the panel, the window and the player can all ask at once."""

    def __enter__(self):
        self.handle = open(os.path.join(_runtime(), "recorder.lock"), "w")
        fcntl.flock(self.handle, fcntl.LOCK_EX)
        return self

    def __exit__(self, *_):
        fcntl.flock(self.handle, fcntl.LOCK_UN)
        self.handle.close()


def _stray_replays():
    """gpu-screen-recorder replay processes this plugin started but no longer tracks: that very
    program, run by this user, with Console's replay arguments (-r 30 into Console's folder)."""
    known = (_alive("replay") or {}).get("pid")
    folder = videos_dir()
    stray = []
    for ident in procs.find(["gpu-screen-recorder"]):
        argv = ident["argv"]
        if ident["pid"] == known:
            continue
        if "-r" in argv and argv[argv.index("-r") + 1:argv.index("-r") + 2] == ["30"] \
                and "-o" in argv and argv[argv.index("-o") + 1:argv.index("-o") + 2] == [folder]:
            stray.append(ident)
    return stray


def _end_strays():
    for ident in _stray_replays():
        procs.send(ident, signal.SIGINT)


def replay_start(card):
    with _Lock():
        _end_strays()
        return _replay_start(card)


def _replay_start(card):
    if _alive("replay") or not available():
        return _alive("replay")
    target = capture_target()
    if not target:
        return None
    return _start("replay", target + ["-f", "60", "-a", _sound(card), "-q", "very_high", "-c", "mp4",
                                      "-r", "30", "-replay-storage", "ram", "-o", videos_dir()], {})


def replay_stop():
    with _Lock():
        _end_strays()
        return _stop("replay")


def replay_save():
    """Ask the replay buffer to write the last 30 seconds; returns the new file or ""."""
    info = _alive("replay")
    if not info:
        return ""
    before = set(os.listdir(videos_dir()))
    if not _signal("replay", signal.SIGUSR1):
        return ""
    for _ in range(60):
        time.sleep(0.1)
        new = [f for f in os.listdir(videos_dir()) if f not in before and f.endswith(".mp4")]
        if new:
            path = os.path.join(videos_dir(), sorted(new)[-1])
            _remember(path)
            return path
    return ""


def _remember(path):
    if path:
        with open(os.path.join(_runtime(), "last-saved"), "w", encoding="utf-8") as handle:
            handle.write(path)


def status():
    rec = _alive("record")
    last = ""
    try:
        with open(os.path.join(_runtime(), "last-saved"), encoding="utf-8") as handle:
            last = os.path.basename(handle.read().strip())
    except OSError:
        pass
    return {
        "available": available(),
        "recording": bool(rec),
        "since": rec.get("since", 0) if rec else 0,
        "replay": bool(_alive("replay")),
        "lastSaved": last,
    }
