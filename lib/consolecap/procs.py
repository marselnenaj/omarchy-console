"""This user's processes, found and signalled by what they are, never by a pattern in a command line.

A pattern (pgrep -f, pkill -f) also matches an editor with a file of that name open, a shell
loop, a log viewer. Here a process counts only when it belongs to this user and runs the expected
program (/proc/PID/exe), and it is checked again, start time included, right before the signal:
a PID can be reused by an unrelated process in between.
"""
import os
import signal as _signal

PROC = "/proc"


def identity(pid, proc=PROC):
    """{"pid", "start", "exe", "path", "argv"} of a process of this user, or None."""
    base = os.path.join(proc, str(pid))
    try:
        if os.stat(base).st_uid != os.getuid():
            return None
        with open(os.path.join(base, "stat"), encoding="utf-8", errors="replace") as handle:
            fields = handle.read().rpartition(")")[2].split()
        path = os.readlink(os.path.join(base, "exe")).removesuffix(" (deleted)")
        with open(os.path.join(base, "cmdline"), "rb") as handle:
            argv = [a.decode("utf-8", "replace") for a in handle.read().split(b"\0") if a]
        return {"pid": int(pid), "start": fields[19], "exe": os.path.basename(path), "path": path, "argv": argv}
    except (OSError, ValueError, IndexError):
        return None


def find(programs, proc=PROC):
    """Processes of this user whose executable's file name is one of `programs`."""
    names = set(programs)
    found = []
    try:
        pids = [int(p) for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return found
    for pid in sorted(pids):
        if pid == os.getpid():
            continue
        ident = identity(pid, proc)
        if ident and ident["exe"] in names:
            found.append(ident)
    return found


def same(ident, proc=PROC, program=True):
    """Is the process that `ident` describes still running as that very process? Owner, PID and
    start time identify it (a reused PID has another start time); with program, it must also
    still run the same executable. A process Console started itself may exec another program
    (an AppImage runs its AppRun, which runs the client): check those with program=False."""
    now = identity(ident["pid"], proc) if ident else None
    return bool(now) and now["start"] == ident["start"] and (not program or now["path"] == ident["path"])


def send(ident, sig=_signal.SIGTERM, group=False, program=True):
    """Signal that process (or, with group, the process group it leads), after checking once
    more that it is still the same process. False when it is gone or is something else now."""
    if not same(ident, program=program):
        return False
    try:
        if group:
            if os.getpgid(ident["pid"]) != ident["pid"]:
                return False   # not a group leader: never signal someone else's group
            os.killpg(ident["pid"], sig)
        else:
            os.kill(ident["pid"], sig)
        return True
    except OSError:
        return False
