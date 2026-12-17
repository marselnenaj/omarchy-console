"""Remote Play without a capture card: PlayStation through chiaki-ng, Xbox (and Xbox Cloud
Gaming) through Greenlight. Both are open source clients; Console installs a pinned release
(SHA-256 checked), finds linked and nearby consoles, and starts the stream.

A client the person installed themselves (chiaki-ng or greenlight on PATH) is used as is.
"""
import configparser
import hashlib
import json
import ipaddress
import os
import re
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import tempfile
import time
import urllib.request

from . import paths, procs

APPS = {
    "ps": {
        "name": "chiaki-ng",
        "version": "1.10.1",
        "url": "https://github.com/chiaki-ng/chiaki-ng/releases/download/v1.10.1/chiaki-ng.AppImage_x86_64",
        "sha256": "060a39ad0a3ab6948e7ed280e07532ecfc63a9c5fb806cdeaf2a9bf6c73741d6",
        "file": "chiaki-ng.AppImage",
        "path_names": ("chiaki-ng", "chiaki"),
    },
    "xbox": {
        "name": "Greenlight",
        "version": "2.4.2",
        "url": "https://github.com/unknownskl/greenlight/releases/download/v2.4.2/Greenlight-2.4.2.AppImage",
        "sha256": "1ceb56c4b3b348480565f784083e3a4222ad782dd9cb9a0aa8934df070331777",
        "file": "Greenlight.AppImage",
        "path_names": ("greenlight",),
    },
}

# PlayStation discovery (the protocol chiaki-ng and the official app use): a search on UDP
# 9302 (PS5) and 987 (PS4); a console answers "200 Ok" when on, "620 Server Standby" in rest mode.
DISCOVERY_PORTS = (9302, 987)
SEARCH = b"SRCH * HTTP/1.1\ndevice-discovery-protocol-version:00030010\n"


def app_dir():
    return os.path.expanduser("~/.local/opt/console-capture/remote")


def _runtime():
    return paths.runtime_dir()


def find_app(kind):
    app = APPS[kind]
    pinned = os.path.join(app_dir(), app["file"])
    if os.access(pinned, os.X_OK):
        return pinned
    for name in app["path_names"]:
        found = shutil.which(name)
        if found:
            return found
    return None


def _installing_path(kind):
    return os.path.join(_runtime(), "installing-%s" % kind)


def installing(kind):
    try:
        with open(_installing_path(kind), encoding="utf-8") as handle:
            pid = int(handle.read().strip() or 0)
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


MAX_APP_BYTES = 512 * 1024 * 1024  # 512 MiB hard cap on downloaded AppImages


def install(kind):
    """Download the pinned release, check its SHA-256 and make it executable. Returns an error
    text or ''. Runs in the helper, which the panel starts in the background."""
    app = APPS[kind]
    if not str(app["url"]).startswith("https://"):
        return "refusing non-HTTPS download URL for %s" % app["name"]
    os.makedirs(app_dir(), exist_ok=True)
    with open(_installing_path(kind), "w", encoding="utf-8") as handle:
        handle.write(str(os.getpid()))
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=app_dir(), prefix=".download-")
        digest = hashlib.sha256()
        total = 0
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(app["url"], timeout=60) as response:
            while True:
                chunk = response.read(1 << 20)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_APP_BYTES:
                    return "download exceeded %d MiB limit for %s" % (MAX_APP_BYTES >> 20, app["name"])
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != app["sha256"]:
            return "checksum mismatch for %s %s" % (app["name"], app["version"])
        os.chmod(tmp, 0o755)
        os.replace(tmp, os.path.join(app_dir(), app["file"]))
        tmp = None
        return ""
    except OSError as error:
        return str(error)
    finally:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        try:
            os.remove(_installing_path(kind))
        except OSError:
            pass


def ps_linked():
    """Consoles linked in chiaki-ng: [{nickname, mac, target}] from its settings file."""
    path = os.path.expanduser("~/.config/Chiaki/Chiaki.conf")
    parser = configparser.RawConfigParser(strict=False)
    try:
        parser.read(path, encoding="utf-8")
    except (OSError, configparser.Error):
        return []
    if not parser.has_section("registered_hosts"):
        return []
    hosts = {}
    for key, value in parser.items("registered_hosts"):
        m = re.match(r"(\d+)\\(server_nickname|server_mac|target)$", key)
        if m:
            hosts.setdefault(m.group(1), {})[m.group(2)] = value.strip('"')
    return [{"nickname": h.get("server_nickname", ""), "mac": h.get("server_mac", ""),
             "ps5": "ps5" in h.get("target", "").lower() or h.get("target", "").startswith("1")}
            for _, h in sorted(hosts.items()) if h.get("server_nickname")]


def _known_path():
    return os.path.join(os.path.expanduser("~/.local/state/console-capture"), "playstations.json")


def _targets():
    """Where to ask: the broadcast address, every neighbour this computer knows on a private
    network (many firewalls drop answers to a broadcast, but let answers to a direct question
    through) and every PlayStation found before."""
    targets = {"255.255.255.255"}
    out = subprocess.run(["ip", "-4", "neigh"], capture_output=True, text=True, check=False).stdout
    for line in out.splitlines():
        parts = line.split()
        if parts and "lladdr" in parts and re.match(r"(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.", parts[0]):
            targets.add(parts[0])
    try:
        with open(_known_path(), encoding="utf-8") as handle:
            targets.update(json.load(handle))
    except (OSError, ValueError):
        pass
    return targets


def ps_discover(timeout=0.8):
    """PlayStations answering on this network: [{host, name, type, state}]."""
    found = {}
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(0.2)
        for target in _targets():
            for port in DISCOVERY_PORTS:
                try:
                    sock.sendto(SEARCH, (target, port))
                except OSError:
                    pass
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                data, (addr, _) = sock.recvfrom(2048)
            except socket.timeout:
                continue
            text = data.decode("utf-8", "replace")
            first = text.split("\n", 1)[0]
            fields = dict(line.split(":", 1) for line in text.splitlines()[1:] if ":" in line)
            found[addr] = {"host": addr, "name": fields.get("host-name", "").strip(),
                           "type": fields.get("host-type", "").strip(),
                           "state": "on" if " 200 " in first else "standby" if " 620 " in first else "unknown"}
        sock.close()
    except OSError:
        pass
    if found:
        try:
            os.makedirs(os.path.dirname(_known_path()), exist_ok=True)
            with open(_known_path(), "w", encoding="utf-8") as handle:
                json.dump(sorted(found), handle)
        except OSError:
            pass
    return list(found.values())


def _discover_cached():
    path = os.path.join(_runtime(), "ps-discovery.json")
    try:
        if time.time() - os.path.getmtime(path) < 8:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
    except (OSError, ValueError):
        pass
    found = ps_discover()
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(found, handle)
    return found


def want_discovery():
    """The panel's Remote Play page is open: search the network for the next minute."""
    open(os.path.join(_runtime(), "remote-wanted"), "w").close()


def _wanted():
    try:
        return time.time() - os.path.getmtime(os.path.join(_runtime(), "remote-wanted")) < 60
    except OSError:
        return False


def _last_discovery(max_age=300):
    path = os.path.join(_runtime(), "ps-discovery.json")
    try:
        if time.time() - os.path.getmtime(path) < max_age:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
    except (OSError, ValueError):
        pass
    return []


def tailscale():
    """Tailscale on this computer: running, which home networks devices share (subnet routes)
    and whether this computer accepts them. Away from home, a PlayStation is reached through
    such a shared network by its home address."""
    if not shutil.which("tailscale"):
        return {"running": False, "routes": []}
    try:
        d = json.loads(subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True,
                                      timeout=2).stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"running": False, "routes": []}
    routes = []
    for peer in (d.get("Peer") or {}).values():
        for route in peer.get("PrimaryRoutes") or []:
            if ":" not in route and not route.startswith("0.0.0.0"):
                routes.append({"route": route, "via": peer.get("HostName", ""), "online": bool(peer.get("Online"))})
    return {"running": d.get("BackendState") == "Running", "routes": routes}


def _covered(ip, routes):
    import ipaddress
    try:
        address = ipaddress.ip_address(ip)
        return next((r for r in routes if address in ipaddress.ip_network(r["route"], strict=False)), None)
    except ValueError:
        return None


def _local(ip):
    """Is the address on a network this computer is directly part of (not through Tailscale)?"""
    out = subprocess.run(["ip", "-4", "route", "get", ip], capture_output=True, text=True, check=False).stdout
    return "tailscale" not in out and " via " not in out.split("\n")[0]


def _lan_device():
    """The interface of the default route in the main table (Wi-Fi or cable, never Tailscale)."""
    out = subprocess.run(["ip", "-4", "route", "show", "table", "main", "default"], capture_output=True,
                         text=True, check=False).stdout
    m = re.search(r"\bdev (\S+)", out)
    return m.group(1) if m and not m.group(1).startswith("tailscale") else ""


def console_on_lan(host, timeout=0.6):
    """Does the console answer on the local network itself? The question goes out of the Wi-Fi
    or cable interface directly (SO_BINDTODEVICE), never through a Tailscale route, so an
    answer means this computer is at home with the console."""
    dev = _lan_device()
    if not dev:
        return False
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, dev.encode())
        sock.settimeout(0.15)
        for port in DISCOVERY_PORTS:
            try:
                sock.sendto(SEARCH, (host, port))
            except OSError:
                pass
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                _, (addr, _) = sock.recvfrom(2048)
            except socket.timeout:
                continue
            if addr == host:
                sock.close()
                return True
        sock.close()
    except OSError:
        pass
    return False


def prefer_direct(host):
    """At home, reach the console directly instead of through a Tailscale subnet route: on Linux
    an accepted route wins over the local network, so the stream would go through the device
    that shares the home network (a Pi) for nothing. Away, accept the routes again. Changes
    only this computer's "accept routes" setting, and only when this user may (Tailscale
    operator); returns "direct", "tailscale" or "" when nothing was decided."""
    if not shutil.which("tailscale"):
        return ""
    try:
        prefs = json.loads(subprocess.run(["tailscale", "debug", "prefs"], capture_output=True, text=True,
                                          timeout=2).stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""
    accepting = bool(prefs.get("RouteAll"))
    if console_on_lan(host):
        if accepting:
            subprocess.run(["tailscale", "set", "--accept-routes=false"], capture_output=True, timeout=5, check=False)
        return "direct"
    if not accepting and _covered(host, tailscale()["routes"]):
        subprocess.run(["tailscale", "set", "--accept-routes=true"], capture_output=True, timeout=5, check=False)
        return "tailscale"
    return "tailscale" if accepting and _covered(host, tailscale()["routes"]) else ""


def keep_chiaki_private():
    """chiaki-ng writes Chiaki.conf (Remote Play keys, account id) with the umask, often 0644:
    Console narrows it and the copies next to it to the user alone. Symlinks are left alone."""
    directory = os.path.dirname(_chiaki_conf())
    try:
        names = os.listdir(directory)
    except OSError:
        return
    for name in names:
        if not name.startswith("Chiaki.conf"):
            continue
        path = os.path.join(directory, name)
        try:
            st = os.lstat(path)
            if not (stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_mode & 0o077):
                continue
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                os.fchmod(fd, 0o600)
            finally:
                os.close(fd)
        except OSError:
            pass


def status(discover=True):
    keep_chiaki_private()
    discover = discover or _wanted() or bool(ps_linked())  # a linked console is worth a look
    nearby = _discover_cached() if discover else _last_discovery()
    linked = ps_linked()
    ts = tailscale()
    for host in linked:
        match = next((n for n in nearby if n["name"] == host["nickname"]), None)
        host.update(host=match["host"] if match else "", state=match["state"] if match else "away")
        route = _covered(host["host"], ts["routes"]) if host["host"] else None
        host["via"] = route["via"] if route and not _local(host["host"]) else ""
    return {
        "ps": {"installed": bool(find_app("ps")), "installing": installing("ps"), "linked": linked,
               "nearby": nearby, "version": APPS["ps"]["version"], "accountKnown": account_known(),
               "link": link_state()},
        "xbox": {"installed": bool(find_app("xbox")), "installing": installing("xbox"),
                 "version": APPS["xbox"]["version"]},
        "running": running(),
        "tailscale": ts,
    }


# The programs of each client, as /proc/PID/exe names them: the program inside the AppImage
# (chiaki-ng's is usr/bin/chiaki, Greenlight's greenlight-desktop) or a distribution package.
# Not the AppImage file itself: that process only serves the mount the client runs from.
CLIENT_PROGRAMS = {"ps": ("chiaki", "chiaki-ng"),
                   "xbox": ("greenlight-desktop", "greenlight")}


def _launched_path(name):
    return os.path.join(_runtime(), "remote-%s.json" % name)


def _launch(args, name):
    """Start a client in a session of its own and remember exactly which process that is
    (PID, start time, executable), so that stop() can only ever end this one."""
    with open(os.path.join(_runtime(), "remote-%s.log" % name), "w", encoding="utf-8") as log:
        proc = subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    ident = procs.identity(proc.pid)
    if ident:
        with open(_launched_path(name), "w", encoding="utf-8") as handle:
            json.dump({k: ident[k] for k in ("pid", "start", "path")}, handle)
    return proc


def _launched(name):
    """The client Console started for `name`, while that very process still runs."""
    try:
        with open(_launched_path(name), encoding="utf-8") as handle:
            ident = json.load(handle)
        ident["pid"] = int(ident["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if procs.same(ident, program=False):   # it execs its AppRun and then the client
        return ident
    try:
        os.remove(_launched_path(name))
    except OSError:
        pass
    return None


def running():
    """Which remote client is streaming or open now: 'ps', 'xbox' or ''."""
    for kind in ("ps", "xbox"):
        if _launched(kind) or procs.find(CLIENT_PROGRAMS[kind]):
            return kind
    return ""


def _chiaki_conf():
    return os.path.expanduser("~/.config/Chiaki/Chiaki.conf")


# Linking without chiaki-ng's window: agpl/psregist.py (a port of chiaki-ng's registration,
# AGPL-3.0, kept as its own program that this MIT plugin runs).
PSREGIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "agpl", "psregist.py")


def _psregist(*args, timeout=30, secret=None):
    """Run agpl/psregist.py; a secret (code, sign-in address) goes over stdin, never into the
    arguments, which every account on the computer can read."""
    try:
        out = subprocess.run(["python3", PSREGIST] + list(args), capture_output=True, text=True, timeout=timeout,
                             input=(secret or "") + "\n")
        data = json.loads(out.stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        data = {"ok": False, "error": "timeout"}
    if "ok" not in data:
        data["ok"] = "error" not in data
    return data


def account_known():
    """Has chiaki-ng (or an earlier link here) stored the PSN account number?"""
    try:
        with open(_chiaki_conf(), encoding="utf-8") as handle:
            return any(line.startswith("psn_account_id=") and len(line.strip()) > len("psn_account_id=")
                       for line in handle)
    except OSError:
        return False


def _link_result(data):
    with open(os.path.join(_runtime(), "ps-link.json"), "w", encoding="utf-8") as handle:
        json.dump(dict(data, at=time.time()), handle)


def link_state():
    try:
        with open(os.path.join(_runtime(), "ps-link.json"), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def psn_login():
    """Open Sony's sign-in page in the browser; the panel then pastes the address it ends on."""
    url = _psregist("login-url").get("url", "")
    if url:
        subprocess.Popen(["xdg-open", url], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return bool(url)


def psn_paste():
    """Take the redirect address from the clipboard and store the account number."""
    text = subprocess.run(["wl-paste", "--no-newline"], capture_output=True, text=True, check=False).stdout.strip()
    if "code=" not in text:
        _link_result({"step": "account", "ok": False, "error": "no_address"})
        return False
    _stop_chiaki_window()
    data = _psregist("redirect", "--save", _chiaki_conf(), secret=text)
    _link_result(dict(step="account", ok=bool(data.get("ok")), error=data.get("error", "")))
    return bool(data.get("ok"))


def _stop_chiaki_window():
    """chiaki-ng writes its settings back when it quits, so its window must not be open while
    Console stores a link (a running stream is left alone)."""
    stopped = False
    for ident in procs.find(CLIENT_PROGRAMS["ps"]):
        if "stream" not in ident["argv"][1:]:
            stopped = procs.send(ident, signal.SIGTERM) or stopped
    if stopped:
        time.sleep(0.5)


def register_ps(host, pin):
    """Link this computer with the PlayStation at host, using the code it shows."""
    _link_result({"step": "code", "ok": False, "busy": True})
    _stop_chiaki_window()
    data = _psregist("register", host, "--conf", _chiaki_conf(), "--save", _chiaki_conf(), timeout=40, secret=pin)
    _link_result(dict(step="code", ok=bool(data.get("ok")), error=data.get("error", ""),
                      nickname=data.get("server_nickname", "")))
    return bool(data.get("ok"))


def _write_private(path, data):
    """Atomically write data to path with mode 0600 (O_EXCL | O_NOFOLLOW, fsync, os.replace)."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, mode=0o700, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    base = os.path.basename(path)
    fd = None
    tmp = None
    for _ in range(32):
        candidate = os.path.join(directory, f".{base}.{secrets.token_hex(8)}.tmp")
        try:
            fd = os.open(candidate, flags, 0o600)
            tmp = candidate
            break
        except FileExistsError:
            continue
    if fd is None:
        raise OSError("could not create temporary file for private write")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            fd = None
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def add_manual_hosts(hosts):
    """Write PlayStations Console found into chiaki-ng's manual host list, so they show up in
    its window even where a firewall drops answers to chiaki-ng's own broadcast search.
    Only adds; existing entries and every other setting stay as they are. chiaki-ng must not
    be running (it writes its settings back when it quits)."""
    path = _chiaki_conf()
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        text = "[General]\nversion=2\n"
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip() == "[manual_hosts]"), None)
    end = len(lines)
    if start is not None:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("[")), len(lines))
    section = lines[start + 1:end] if start is not None else []
    known = {line.split("=", 1)[1].strip() for line in section if re.match(r"\d+\\host=", line)}
    entries = [line for line in section if not line.startswith("size=") and line.strip()]
    count = len({line.split("\\", 1)[0] for line in entries if re.match(r"\d+\\", line)})
    added = 0
    for host in hosts:
        if host in known:
            continue
        count += 1
        added += 1
        entries += ["%d\\host=%s" % (count, host), "%d\\id=%d" % (count, count - 1),
                    "%d\\registered_mac=@ByteArray()" % count]
    if not added:
        return 0
    block = ["[manual_hosts]"] + entries + ["size=%d" % count]
    if start is None:
        lines = lines + [""] + block
    else:
        lines = lines[:start] + block + lines[end:]
    _write_private(path, "\n".join(lines) + "\n")
    return added


def link(kind):
    """Open the client's own window for linking (PlayStation) or signing in (Xbox)."""
    app = find_app(kind)
    if not app:
        return False
    if running() == kind:
        _focus(kind)  # already open: bring it forward instead of a second copy
        return True
    if kind == "ps":
        add_manual_hosts([n["host"] for n in ps_discover() if n.get("host")])
    _launch([app], kind)
    return True


def _window(kind):
    pattern = "chiaki" if kind == "ps" else "greenlight"
    try:
        clients = json.loads(subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True,
                                            timeout=2).stdout or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return next((c for c in clients if pattern in c.get("class", "").lower()), None)


def fullscreen():
    """Full screen on or off for the Remote Play window (chiaki-ng's stream window has no double
    click or f key of its own; its keyboard is mapped to the controller)."""
    kind = running()
    window = _window(kind) if kind else None
    if not window:
        return False
    address = window["address"]
    lua = subprocess.run(["hyprctl", "dispatch", 'hl.dsp.focus({ window = "address:%s" })' % address],
                         capture_output=True, text=True, check=False).stdout
    if "ok" in lua:
        subprocess.run(["hyprctl", "dispatch", 'hl.dsp.window.fullscreen({ mode = "fullscreen" })'],
                       capture_output=True, check=False)
    else:  # the classic dispatcher config
        subprocess.run(["hyprctl", "dispatch", "focuswindow", "address:" + address], capture_output=True, check=False)
        subprocess.run(["hyprctl", "dispatch", "fullscreen", "0"], capture_output=True, check=False)
    return True


def stop():
    """End the Remote Play stream (chiaki-ng's or Greenlight's window) that Console started:
    the process group of exactly that process, checked again right before."""
    for kind in ("ps", "xbox"):
        ident = _launched(kind)
        if ident:
            procs.send(ident, signal.SIGTERM, group=True, program=False)
    return True


def _focus(kind):
    pattern = "chiaki" if kind == "ps" else "greenlight"
    for args in (['hl.dsp.focus({ window = "class:(?i).*%s.*" })' % pattern], ["focuswindow", "class:(?i).*%s.*" % pattern]):
        if subprocess.run(["hyprctl", "dispatch"] + args, capture_output=True, text=True, check=False).returncode == 0:
            return


def _safe_cli_target(nickname, host):
    if not nickname or nickname.startswith("-") or not host or host.startswith("-"):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def wake_ps(nickname):
    """Turn a linked PlayStation on from rest mode (it must allow that: Settings, System, Power
    Saving, Features Available in Rest Mode). Returns True once it answers as on."""
    app = find_app("ps")
    host = next((h for h in status()["ps"]["linked"] if h["nickname"] == nickname), None)
    if not app or not host or not host["host"]:
        return False
    if not _safe_cli_target(nickname, host["host"]):
        return False
    if host["state"] == "on":
        return True
    subprocess.run([app, "wakeup", nickname, host["host"]], capture_output=True, timeout=20, check=False)
    for _ in range(40):  # 10 to 30 s out of rest mode
        time.sleep(1)
        if any(n["host"] == host["host"] and n["state"] == "on" for n in ps_discover()):
            return True
    return False


def play_ps(nickname, fullscreen=False):
    """Wake the linked PlayStation if it rests, then stream it. False when it is not on this network."""
    app = find_app("ps")
    host = next((h for h in status()["ps"]["linked"] if h["nickname"] == nickname), None)
    if not app or not host or not host["host"]:
        return False
    if not _safe_cli_target(nickname, host["host"]):
        return False
    if host["state"] == "standby":
        subprocess.run([app, "wakeup", nickname, host["host"]], capture_output=True, timeout=20, check=False)
        for _ in range(40):  # a PS5 needs 10 to 30 s to come out of rest mode
            time.sleep(1)
            if any(n["host"] == host["host"] and n["state"] == "on" for n in ps_discover()):
                break
    args = [app, "--exit-app-on-stream-exit"] + (["--fullscreen"] if fullscreen else []) + ["stream", nickname, host["host"]]
    _launch(args, "ps")
    return True


def play_xbox(target="", fullscreen=False):
    """Greenlight: a console id (F000...) streams that Xbox, 'xcloud_<title>' a cloud game, ''
    opens its home with the consoles and the cloud library."""
    app = find_app("xbox")
    if not app:
        return False
    args = [app] + (["--fullscreen"] if fullscreen else [])
    if target:
        args.append("--connect=" + target)
    _launch(args, "xbox")
    return True
