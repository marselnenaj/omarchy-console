"""The player: mpv on the capture node, the card's audio as a normal client, restarts.

mpv exit codes used by the bundled scripts:
  10 quit (q or the window closed)
  11 reconnect picture and sound (r, or the lag guard)
  12 restart with the current settings (framegen or target changed)
"""
import fcntl
import ipaddress
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time

from . import audio, devices, paths, recorder, screenhdr, settings as settings_mod
from .i18n import Strings

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP_ID = "console-capture"
SHADERS = {
    "artcnn": "ArtCNN_C4F16_DS.glsl",
    "artcnn-strong": "ArtCNN_C4F32_DS.glsl",
    "fsr": "FSR.glsl",
}
AA_SHADERS = {"fxaa": "FXAA.glsl", "smaa": "SMAA.glsl"}


def runtime_dir():
    return paths.runtime_dir()


def state_dir():
    path = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), APP_ID)
    os.makedirs(path, exist_ok=True)
    return path


def socket_path():
    return os.path.join(runtime_dir(), "mpv.sock")


def framegen_mpv():
    """An mpv with the vapoursynth filter and the live option, or None."""
    path = os.path.join(os.path.expanduser("~/.local/opt"), APP_ID, "mpv", "bin", "mpv")
    return path if os.access(path, os.X_OK) else None


def rate_fraction(mode):
    """59.94 -> 60000/1001: the exact NTSC-style rates capture cards report rounded."""
    fps = mode["fps"] if mode else 59.94
    for exact in (24, 25, 30, 50, 60, 120):
        if abs(fps - exact * 1000 / 1001) < 0.01:
            return "%d/1001" % (exact * 1000)
    return "%d/1" % round(fps)


def rife_plugin():
    for path in ("/usr/lib/vapoursynth/librife.so", os.path.expanduser("~/.local/lib/vapoursynth/rife/librife.so")):
        if os.path.exists(path):
            return path
    return None


def mvtools_plugin():
    for path in ("/usr/lib/vapoursynth/libmvtools.so", os.path.expanduser("~/.local/lib/vapoursynth/libmvtools.so"),
                 os.path.expanduser("~/.local/lib/vapoursynth/mvtools.so")):
        if os.path.exists(path):
            return path
    return None


def nvidia_gpu():
    return os.path.exists("/proc/driver/nvidia/version")


def dlss_ready():
    """DLSS 5 through the DLSSNR Vulkan layer: an NVIDIA GPU and its helper installed."""
    return nvidia_gpu() and shutil.which("dlssnr-helper") is not None


def framegen_plan(s):
    """(cadence, factor) for the chosen game fps and screen target, or None."""
    cadence = 2 if s["gameFps"] == 30 else 1  # capture runs at 60 Hz
    factor = s["framegenTarget"] // s["gameFps"]
    if factor not in (2, 4):
        return None
    return cadence, factor


def notify(text):
    try:
        subprocess.run(["notify-send", "-a", "Console", "-i", "input-gaming", "Console", text],
                       timeout=3, check=False, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        print(text, flush=True)


class Units:
    """User services to freeze while playing (GPU jobs that would back up the picture)."""

    def __init__(self, names):
        self.names = names
        self.frozen = set()
        self.stop = threading.Event()
        self.thread = None

    def _freeze_running(self):
        for unit in self.names:
            if unit in self.frozen:
                continue
            state = subprocess.run(["systemctl", "--user", "is-active", unit],
                                   capture_output=True, text=True, check=False).stdout.strip()
            if state == "active" and subprocess.run(["systemctl", "--user", "freeze", unit],
                                                    capture_output=True, check=False).returncode == 0:
                self.frozen.add(unit)

    def start(self):
        if not self.names:
            return
        self._freeze_running()

        def loop():
            while not self.stop.wait(30):
                self._freeze_running()
        self.thread = threading.Thread(target=loop, daemon=True)
        self.thread.start()

    def release(self):
        self.stop.set()
        for unit in sorted(self.frozen):
            subprocess.run(["systemctl", "--user", "thaw", unit], capture_output=True, check=False)
        self.frozen.clear()


class Sound:
    """parec | pacat: a normal client stream, which screen-share apps such as Discord pick up."""

    def __init__(self, source):
        self.source = source
        self.procs = []

    @staticmethod
    def _die_with_parent():
        """Child processes end when the player ends, even if it is killed without cleanup."""
        try:
            import ctypes
            ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
        except (OSError, AttributeError):
            pass

    def start(self):
        if not self.source or not shutil.which("parec") or not shutil.which("pacat"):
            return
        subprocess.run(["pactl", "set-source-mute", self.source, "0"], capture_output=True, check=False)
        rec = subprocess.Popen(["parec", "-d", self.source, "--raw", "--latency-msec=5",
                                "--process-time-msec=5", "--client-name=Console"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, preexec_fn=self._die_with_parent)
        play = subprocess.Popen(["pacat", "--raw", "--latency-msec=15", "--process-time-msec=5",
                                 "--client-name=Console", "--property=media.name=Console",
                                 "--property=application.icon_name=input-gaming"],
                                stdin=rec.stdout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                preexec_fn=self._die_with_parent)
        rec.stdout.close()
        self.procs = [rec, play]

    def stop(self):
        for proc in reversed(self.procs):  # pacat first: it is the one you hear
            proc.terminate()
        for proc in self.procs:
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
        self.procs = []

    def reset(self):
        """Toggle the card's audio profile: some cards go silent after many video restarts."""
        self.stop()
        try:
            cards = json.loads(subprocess.run(["pactl", "-f", "json", "list", "cards"], capture_output=True,
                                              text=True, timeout=3).stdout or "[]")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            cards = []
        prefix = (self.source or "").replace("alsa_input.", "alsa_card.").rsplit(".", 1)[0]
        for card in cards:
            if prefix and card.get("name") == prefix and card.get("active_profile"):
                subprocess.run(["pactl", "set-card-profile", card["name"], "off"], capture_output=True, check=False)
                time.sleep(0.5)
                subprocess.run(["pactl", "set-card-profile", card["name"], card["active_profile"]],
                               capture_output=True, check=False)
                time.sleep(0.5)
        self.start()


def theme_colours():
    """The Omarchy theme's colours for the window overlay (same source as the bar)."""
    base = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                        "omarchy", "current", "theme", "colors.toml")
    colours = {"accent": "#7aa2f7", "foreground": "#c0caf5", "background": "#1a1b26",
               "urgent": "#f7768e", "good": "#9ece6a", "warn": "#e0af68"}
    keys = {"accent": "accent", "foreground": "foreground", "background": "background",
            "red": "urgent", "green": "good", "yellow": "warn",
            "color1": "urgent", "color2": "good", "color3": "warn"}
    try:
        with open(base, encoding="utf-8") as handle:
            for line in handle:
                m = re.match(r'\s*([a-z_0-9]+)\s*=\s*"(#[0-9a-fA-F]{6})"', line)
                if m and m.group(1) in keys:
                    colours[keys[m.group(1)]] = m.group(2)
    except OSError:
        pass
    return colours


UI_STRINGS = (
    "remote.pinTitle", "remote.pinBody", "remote.pinRemember", "remote.on.short", "remote.off.short", "remote.connecting", "remote.waking", "remote.connectingBody",
    "ui.fullscreen", "ui.window", "ui.sharpen", "ui.frames", "ui.framesOff", "ui.record", "ui.stop",
    "ui.save", "ui.sound", "ui.muted", "ui.menu", "ui.quit", "ui.menuClose", "ui.menuNav", "ui.allKeys",
    "ui.keysTitle", "ui.keysClose", "ui.soundFrom", "ui.toastClip", "ui.toastRecording", "ui.openFolder",
    "ui.nopicKicker", "ui.nopicTitle", "ui.nopicOn", "ui.nopicCable", "ui.reconnect",
    "ui.starting", "ui.startingFramegen", "ui.startingRife", "ui.startingMvtools", "ui.dismiss",
    "key.fullscreen", "key.window", "key.reconnect", "key.sharpen", "key.antialias", "key.frames",
    "key.sound", "key.stats", "key.record", "key.saveReplay", "key.quit", "key.menu", "key.volume",
    "upscale.artcnn", "upscale.artcnn-strong", "upscale.fsr", "upscale.off", "upscale.dlss", "upscale.titlePlain",
    "antialias", "framegen.title", "framegen.for30", "framegen.off", "framegen.fps",
    "framegen.method.mvtools", "framegen.method.rife", "record.title", "record.start", "record.stop",
    "record.save", "replay.title", "latency.value", "live.fps", "tip.hdcp.playstation-5",
    "tip.hdcp.playstation-4", "tip.hdcp.other",
    "remote.waitingBody",
    "remote.reconnectingBody",
    "remote.stalledTitle",
    "remote.stalledBody",
)


def write_session(card, mode, source, s, strings, show_keys=False):
    shaders = {key: os.path.join(ROOT, "shaders", name) for key, name in SHADERS.items()}
    session = {
        "helper": os.path.join(ROOT, "bin", "console-capture"),
        "shaders": shaders,
        "aaShaders": {key: os.path.join(ROOT, "shaders", name) for key, name in AA_SHADERS.items()},
        "upscaler": s["upscaler"],
        "antialias": s["antialias"],
        "audioSource": source or "",
        "card": card["name"],
        "mode": mode,
        "guardFile": os.path.join(runtime_dir(), "lagguard-last"),
        "probeFile": os.path.join(runtime_dir(), "probe.jpg"),
        "showKeys": show_keys,
        "colours": theme_colours(),
        "device": s["consoles"].get(card.get("id", ""), "") if card else "",
        "framegen": s["framegen"],
        "remote": bool(card.get("remote")),
        "framegenMethod": s.get("framegenMethod", "mvtools"),
        "videos": os.path.join(os.path.expanduser("~/Videos"), "Console"),
        "ui": {key: strings.t(key) for key in UI_STRINGS},
        "strings": {key: strings.t(key) for key in (
            "osd.upscaler", "upscale.artcnn", "upscale.artcnn-strong", "upscale.fsr",
            "upscale.off", "osd.antialias.on", "osd.antialias.off", "osd.sound", "osd.lighten",
            "osd.reconnect", "osd.keys", "osd.recording", "osd.recordStopped", "osd.saved", "osd.noReplay")},
    }
    path = os.path.join(runtime_dir(), "session.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(session, handle)
    return path


# Show every frame the moment it is ready. --video-sync=desync must not be here: with it mpv
# ignores --untimed and shows every frame at the first frame's delay plus its timestamp, so
# whatever the start cost (a RIFE model load is about 200 ms) stays as lag for the whole session.
LIVE_TIMING = ["--untimed", "--video-sync=audio"]


def performance_prefix():
    """Run the player on the performance cores of a hybrid CPU (Intel P-cores): the frame
    generation threads then keep an even pace (p95 gap 27 to 20 ms in Fable's measurements)."""
    cores = ""
    try:
        with open("/sys/devices/cpu_core/cpus", encoding="utf-8") as handle:
            cores = handle.read().strip()
    except OSError:
        pass
    if not cores and os.uname().machine in ("aarch64", "arm64"):
        # ARM big.LITTLE (Apple M1 under Asahi): the cpufreq policies with the highest top speed.
        # Not on x86: AMD's preferred cores differ by a few MHz and would pin it to one or two.
        try:
            base = "/sys/devices/system/cpu/cpufreq"
            pol = {}
            for name in os.listdir(base):
                if name.startswith("policy"):
                    with open(os.path.join(base, name, "cpuinfo_max_freq")) as f1, \
                         open(os.path.join(base, name, "related_cpus")) as f2:
                        pol[name] = (int(f1.read()), f2.read().split())
            top = max(v[0] for v in pol.values()) if pol else 0
            if len({v[0] for v in pol.values()}) > 1:
                cores = ",".join(c for v in pol.values() if v[0] == top for c in v[1])
        except (OSError, ValueError):
            cores = ""
    if cores and shutil.which("taskset"):
        return ["taskset", "-c", cores]
    return []


_FEATURES = {}


def mpv_features(binary):
    """What this mpv offers beyond stock: the live filter and the 8-bit SDR swapchain
    (both from framegen/mpv-live.patch). Checked once per binary."""
    if binary in _FEATURES:
        return _FEATURES[binary]
    found = {"live": False, "sdr8": False, "vapoursynth": False}
    try:
        filters = subprocess.run([binary, "--vf=help"], capture_output=True, text=True, timeout=5).stdout
        options = subprocess.run([binary, "--list-options"], capture_output=True, text=True, timeout=5).stdout
        found["live"] = bool(re.search(r"^\s*live\s", filters, re.M))
        found["vapoursynth"] = bool(re.search(r"^\s*vapoursynth\s", filters, re.M))
        found["sdr8"] = "--vulkan-sdr-8bit" in options
    except (OSError, subprocess.TimeoutExpired):
        pass
    _FEATURES[binary] = found
    return found


def mpv_command(card, mode, s, session_path, use_framegen):
    rife = s.get("framegenMethod") == "rife" and rife_plugin() is not None and use_framegen
    if rife:
        s = dict(s, framegenTarget=60)  # RIFE keeps up with 30 to 60 fps only (measured on an RX 6800)
        if s["upscaler"] == "artcnn-strong":
            s = dict(s, upscaler="artcnn")  # ArtCNN+ plus RIFE is more GPU time than a frame has
    hdr_in = s.get("hdr") and devices.is_hdr(mode)
    if hdr_in:
        use_framegen = False  # the frame generation chain is 8-bit; HDR input plays without it for now
    own = framegen_mpv()
    # Frame generation needs the bundled mpv build; without it the player runs plain.
    plan = framegen_plan(s) if (use_framegen and own and mpv_features(own)["vapoursynth"]) else None
    binary = own if own and (plan or mpv_features(own)["live"]) else "mpv"
    features = mpv_features(binary) if binary != "mpv" else {"live": False, "sdr8": False, "vapoursynth": False}
    fmt = mode["format"] if mode else ""
    upscaling = s["upscaler"] in SHADERS
    remote_stream = bool(card.get("remote"))
    cmd = performance_prefix() + [binary or "mpv", "-" if remote_stream else "av://v4l2:" + card["node"],
           "--profile=low-latency", "--no-cache", "--demuxer-readahead-secs=0",
           "--swapchain-depth=1", "--wayland-content-type=game", "--vulkan-swap-mode=mailbox",
           "--no-audio", "--vo=gpu-next", "--gpu-api=vulkan",
           # With an upscaler shader mpv's own luma scaler is unused; a cheaper chroma
           # scaler saves about 0.8 ms of GPU per frame at 4K.
           "--scale=ewa_lanczossharp", "--cscale=" + ("catmull_rom" if upscaling else "ewa_lanczossharp"),
           "--wayland-app-id=" + APP_ID, "--title=Console", "--force-window=immediate", "--keep-open=no",
           # mpv's own REPL console is also a script named "console": without it, our
           # mpv/console.lua gets that name and live messages (upscaler, anti-aliasing,
           # the lag guard) reach it instead of mpv's console.
           "--load-console=no",
           "--osc=no", "--cursor-autohide=500", "--fullscreen=" + ("yes" if s["fullscreen"] else "no"),
           "--input-conf=" + os.path.join(ROOT, "mpv", "input.conf"),
           "--script=" + os.path.join(ROOT, "mpv", "console.lua"),
           "--script=" + os.path.join(ROOT, "mpv", "ui.lua"),
           "--script-opts=console-session=" + session_path,
           "--input-ipc-server=" + socket_path(), "--msg-level=all=error",
           "--screenshot-format=jpg", "--screenshot-jpeg-quality=70"]
    if s.get("hdr"):
        cmd += hdr_options(hdr_in)
    elif features["sdr8"]:
        # 8-bit swapchain: Hyprland can scan the full-screen window out directly without
        # switching the monitor's bit depth (which caused a black flash).
        cmd.append("--vulkan-sdr-8bit")
    if remote_stream:
        # Remote Play: console-remote-ps writes the console's own video (no re-encode) as NUT on
        # stdin; software decoding is ~80 ms faster here than the GPU decoders (Fable round 6).
        # One decoder thread (the low-latency profile) is fastest where a core decodes 1080p60
        # HEVC with room to spare. An Apple M1 under Linux (no hardware decoder yet) fell over a
        # second behind in busy scenes; two threads cost one frame and double the throughput.
        if os.uname().machine in ("aarch64", "arm64"):
            cmd.append("--vd-lavc-threads=2")
        cmd += ["--demuxer-lavf-format=nut", "--rebase-start-time=no", "--hwdec=no",
                # A compressed network stream shows banding in skies and shadows; debanding
                # smooths it for about 0.1 ms per frame (Fable round 4).
                "--deband=yes"]
    elif mode:
        lavf = "video_size=%dx%d,framerate=%s" % (mode["width"], mode["height"], mode["fps"])
        if fmt in ("MJPG", "JPEG"):
            lavf += ",input_format=mjpeg"
        elif fmt == "NV12":
            lavf += ",input_format=nv12"
        elif fmt == "YUYV":
            lavf += ",input_format=yuyv422"
        elif fmt == "P010":
            lavf += ",input_format=p010le"
        cmd.append("--demuxer-lavf-o=" + lavf)
    # Remote Play: the lag guard restarts the player, which would end the console's session
    # (and the next start finds it still busy); the bridge keeps the latency down itself.
    if s["lagGuard"] and not remote_stream:
        cmd.append("--script=" + os.path.join(ROOT, "mpv", "lagguard.lua"))
    if s["monitor"]:
        cmd += ["--screen-name=" + s["monitor"], "--fs-screen-name=" + s["monitor"]]
    if s["antialias"] in AA_SHADERS:  # on the 1080p picture, before the upscaler
        cmd.append("--glsl-shaders-append=" + os.path.join(ROOT, "shaders", AA_SHADERS[s["antialias"]]))
    if upscaling:  # dlss: no shader, the DLSSNR layer works on the presented frame
        cmd.append("--glsl-shaders-append=" + os.path.join(ROOT, "shaders", SHADERS[s["upscaler"]]))
    # The live filter drops frames that queued up after a stall and publishes picture
    # statistics (vf-metadata/live) for the no-signal check, at no cost.
    live = ""
    if plan:
        cadence, factor = plan
        method = "rife" if rife else "mvtools"
        if features["live"]:
            live = "@live:live=multiple=%d:cadence=%d," % (cadence, cadence) if cadence > 1 else "@live:live,"
        # RIFE makes its frames at 40 % size with the normal gate (35 ms instead of 52, Fable's
        # measurements); motion vectors search a little further (reach 6) for very fast pans.
        user_data = "cadence=%d;factor=%d;strips=2;margin=128;reach=6;gate=0;rate=%s;method=%s;model=65;scale=%d" % (
            cadence, factor, rate_fraction(mode), method, 40 if rife else 50)
        cmd.append("--vf=%sformat=yuv420p,vapoursynth=file=%s:buffered-frames=4:concurrent-frames=3:live=yes:user-data=[%s]"
                   % (live, os.path.join(ROOT, "framegen", "framegen.vpy"), user_data))
        if factor // cadence > 1:
            # More output frames than capture frames: let mpv pace them by timestamp.
            cmd.append("--video-sync=display-desync")
        else:
            cmd += LIVE_TIMING
    else:
        # vf live drops frames older than the freshest it has seen: right for a capture card,
        # whose frames all arrive equally fresh, but on a network stream the normal Wi-Fi jitter
        # made it throw away most frames (2480 of 2924 on a MacBook) and the picture stood still.
        if features["live"] and not remote_stream:
            cmd.append("--vf=@live:live")
        cmd += LIVE_TIMING
    if hdr_in:
        # UVC carries no colour description; HDR-capable cards send HDR10 in P010.
        cmd.append("--vf-pre=format=colormatrix=bt.2020-ncl:colorlevels=limited:primaries=bt.2020:gamma=pq")
    return cmd, bool(plan)


def hdr_options(hdr_in):
    """Hand the screen an HDR picture: real HDR10 from the card, or the SDR picture expanded
    to HDR (like Auto HDR). No fixed target: the screen is already in HDR when mpv starts, and
    mpv takes its colour space and its real peak brightness from Hyprland's colour management
    (a fixed 10000-nit PQ target made colours and highlights wrong on a 400-nit screen)."""
    opts = ["--target-colorspace-hint=yes"]
    if not hdr_in:
        opts.append("--inverse-tone-mapping=yes")
    return opts


def _closing_path():
    return os.path.join(runtime_dir(), "closing")


def _set_closing(on):
    try:
        if on:
            open(_closing_path(), "w").close()
        else:
            os.remove(_closing_path())
    except OSError:
        pass


def closing():
    """True while a player that was asked to quit still finishes its recordings."""
    return os.path.exists(_closing_path())


def remote_bridge():
    """console-remote-ps: the PlayStation Remote Play bridge (AGPL, its own program), if built."""
    path = os.path.expanduser("~/.local/opt/console-capture/remote/console-remote-ps")
    return path if os.access(path, os.X_OK) else None


def session_path():
    return os.path.join(runtime_dir(), "session.json")


def passcode_path():
    """The PS5 login passcode, when the person chose to remember it (0600, read by the bridge)."""
    return os.path.join(settings_mod.config_dir(), "ps5-passcode")


def remote_control_path():
    return os.path.join(runtime_dir(), "remote-in")


def remote_status_path():
    return os.path.join(runtime_dir(), "remote-session.json")


def _parse_ip(host):
    if not isinstance(host, str) or not host or host.startswith("-"):
        return None
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def _route_device(host):
    addr = _parse_ip(host)
    if not addr:
        return ""
    try:
        out = subprocess.run(["ip", "--", "route", "get", "to", addr], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    m = re.search(r"\bdev (\S+)", out)
    return m.group(1) if m else ""


def _ping_p95(host, count=40):
    """95th percentile round trip in ms over about a second, or None."""
    addr = _parse_ip(host)
    if not addr:
        return None
    try:
        out = subprocess.run(["ping", "-n", "-c", str(count), "-i", "0.025", "-W", "1", "--", addr],
                             capture_output=True, text=True, timeout=count * 0.025 + 4).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    times = sorted(float(t) for t in re.findall(r"time=([0-9.]+)", out))
    if len(times) < count // 2:
        return None  # many lost: treat as a bad link
    return times[min(len(times) - 1, int(len(times) * 0.95))]


def _lost_most_frames():
    try:
        with open(remote_status_path(), encoding="utf-8") as handle:
            st = json.load(handle)
    except (OSError, ValueError):
        return False
    return st.get("frames_lost", 0) > max(30, st.get("frames", 0) // 4)


def auto_bitrate(host):
    """Pick the Remote Play bitrate from the path to the console (the PS5 keeps it for the
    whole session): cable 100 (the bridge maximum), Tailscale 30, Wi-Fi by its jitter.
    Wi-Fi delivers in bursts; a high bitrate there turns every stall into lost frames."""
    dev = _route_device(host)
    if dev.startswith("tailscale"):
        return 30, "tailscale"
    if not os.path.exists("/sys/class/net/%s/wireless" % dev):
        return 100, "cable"
    p95 = _ping_p95(host)
    if p95 is None:
        return 10, "wifi-bad"
    # Not more than 30 on Wi-Fi: a link that pings 6 ms when idle still lost two thirds of
    # the frames at 50 once the stream ran (MacBook Air M1, 2026-11-29).
    if p95 < 25:
        return 30, "wifi %.0f ms" % p95
    if p95 < 50:
        return 15, "wifi %.0f ms" % p95
    return 10, "wifi %.0f ms" % p95


def _start_bridge(host, nickname, bitrate=100, loss_report=5):
    """Start the bridge for one session. Its stdout carries the stream to mpv; its stdin is a
    FIFO the helper writes to (`pin DIGITS` when the console asks for the login passcode)."""
    control = remote_control_path()
    try:
        os.remove(control)
    except OSError:
        pass
    os.mkfifo(control, 0o600)
    # Open both ends ourselves: reading would block until a writer appears, and the read end
    # must stay open so the helper can write at any time.
    fd = os.open(control, os.O_RDWR | os.O_NONBLOCK)
    os.set_blocking(fd, True)
    # Only the user may read it (the bridge never writes the passcode, but sessions are private).
    log = os.fdopen(os.open(os.path.join(state_dir(), "remote-bridge.log"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w")
    try:
        os.remove(remote_status_path())
    except OSError:
        pass
    args = [remote_bridge(), "--host", host, "--nickname", nickname, "--status", remote_status_path(),
            "--resolution", "1080", "--bitrate", str(bitrate), "--loss-report", str(loss_report)]
    if os.path.exists(passcode_path()):
        args += ["--passcode-file", passcode_path()]
    bridge = subprocess.Popen(args,
                              stdin=fd, stdout=subprocess.PIPE, stderr=log)
    os.close(fd)
    return bridge


def play(remote_nick=None):
    strings = Strings()
    lock = open(os.path.join(runtime_dir(), "lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        if not closing():
            focus()
            return 0
        # The last player is still finishing its recordings: start once it is done.
        deadline = time.monotonic() + 15
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    return 1
                time.sleep(0.1)
    _set_closing(False)  # a player that was killed may have left the mark behind

    s = settings_mod.load()
    host = ""
    if remote_nick:
        # Remote Play in the same window: the bridge brings picture and sound (as its own
        # "Console" audio stream), everything after the decoder is the capture path.
        from . import remote
        linked = next((h for h in remote.status()["ps"]["linked"] if h["nickname"] == remote_nick), None)
        host = linked["host"] if linked else ""
        if not host or not remote_bridge():
            notify(strings.t("remote.psAway"))
            return 1
        card = {"name": remote_nick, "node": "-", "id": "remote:" + remote_nick, "usbPath": "", "remote": True}
        source = ""
    else:
        card = devices.choose_card(devices.scan(), s["card"])
        if not card:
            notify(strings.t("notify.noCard"))
            return 1
        source = audio.match_source(audio.list_sources(), card["usbPath"])
        if not source:
            notify(strings.t("notify.noSound"))
    sound = Sound(source)
    units = Units(s["pauseUnits"])
    sound.start()
    units.start()
    screenhdr.restore(runtime_dir())  # a killed player may have left a screen in HDR
    proc = None
    bridge = None

    def finish(*_):
        if proc and proc.poll() is None:
            proc.terminate()
        if bridge and bridge.poll() is None:
            bridge.terminate()
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, finish)
    signal.signal(signal.SIGINT, finish)

    with open(session_path(), "w", encoding="utf-8") as handle:
        json.dump({"remote": remote_nick or "", "card": card}, handle)

    shader_fallback = False
    first_start = True
    rate_cap, drops, bridge_started, rate = 0, 0, 0.0, None  # Remote Play: bitrate after a drop
    try:
        while True:
            s = settings_mod.load()
            # HDR only while playing: the player's screen goes to HDR before mpv starts (so mpv
            # sees the screen's real HDR range) and back as soon as HDR is switched off or it quits.
            if s["hdr"]:
                screenhdr.enable(s["monitor"], runtime_dir())
            else:
                screenhdr.restore(runtime_dir())
            if shader_fallback:
                s["upscaler"], s["antialias"] = "off", "off"
            if remote_nick:
                mode = {"format": "NUT", "width": 1920, "height": 1080, "fps": 60.0}
            else:
                mode = devices.choose_mode(devices.parse_formats(devices.list_formats(card["node"])), s["mode"], s["hdr"])
            session = write_session(card, mode, source, s, strings, show_keys=first_start)
            first_start = False
            cmd, framegen_on = mpv_command(card, mode, s, session, s["framegen"])
            if s["framegen"] and s["hdr"] and devices.is_hdr(mode):
                notify(strings.t("notify.framegenHdr"))
            elif s["framegen"] and not framegen_on:
                notify(strings.t("notify.framegenMissing"))
            started = time.monotonic()
            env = dict(os.environ)
            if s["upscaler"] == "dlss" and dlss_ready():
                env["VKLayer_DLSS5"] = "1"  # the DLSSNR implicit layer picks up mpv's Vulkan swapchain
            with open(os.path.join(state_dir(), "mpv.log"), "w") as log:
                if remote_nick:
                    from . import remote as remote_mod
                    if s.get("autoRoutes"):
                        remote_mod.prefer_direct(host)   # at home directly, away through Tailscale
                    rate = s.get("remoteBitrate", "auto")
                    if rate == "auto":
                        rate, why = auto_bitrate(host)
                        if rate_cap:
                            rate, why = min(rate, rate_cap), why + ", lowered after a drop"
                        with open(os.path.join(state_dir(), "remote-bitrate.txt"), "w") as note:
                            note.write("%d Mbit/s, %s\n" % (rate, why))
                    # Report at most 5% loss to the console everywhere. Reporting the real loss on
                    # Wi-Fi (up to 25%) made the PS5 drop the stream after a few seconds instead of
                    # lowering its bitrate (MacBook Air, 2026-11-29); the bridge reconnects instead.
                    bridge = _start_bridge(host, remote_nick, rate, 5)
                    bridge_started = time.monotonic()
                proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=log, env=env,
                                        stdin=bridge.stdout if bridge else None)
                if bridge:
                    bridge.stdout.close()  # mpv holds the pipe; the bridge ends when mpv quits
                if s["replay"]:
                    # The replay buffer records the player window, so it starts once the window is up.
                    threading.Timer(2.5, lambda: recorder.replay_start(card)).start()
                rc = proc.wait()
            proc = None
            if bridge:
                try:
                    bridge.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    bridge.terminate()
                    try:
                        bridge.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        bridge.kill()
                bridge_rc, bridge = bridge.returncode, None
                if rc not in (10, 11, 12) and bridge_rc not in (0, None, -15):
                    # Lost early on a lossy link at a bitrate the link could not carry: start
                    # again at half (twice at most, not below 10 Mbit/s).
                    if (s.get("remoteBitrate", "auto") == "auto" and isinstance(rate, int) and rate > 10
                            and drops < 2 and time.monotonic() - bridge_started < 60 and _lost_most_frames()):
                        drops += 1
                        rate_cap = max(10, rate // 2)
                        continue
                    # The session ended on the console's side (it went to sleep, someone else
                    # took it over, the network dropped): say so and stop.
                    notify(strings.t("remote.sessionEnded"))
                    return 1
            if rc == 10:
                return 0  # quit: the sound stops before the recorders finish (finally below)
            recorder.replay_stop()  # the window is gone; a restart opens a new one
            quick = time.monotonic() - started < 3
            if rc == 11:
                sound.reset()
                continue
            if rc == 12:
                continue
            if quick and rc not in (10, 11, 12):
                # Keep what mpv said about the failed start; the next start overwrites mpv.log.
                shutil.copy(os.path.join(state_dir(), "mpv.log"), os.path.join(state_dir(), "mpv-failed.log"))
            if quick and framegen_on:
                s = settings_mod.load()
                s["framegen"] = False
                settings_mod.save(s)
                notify(strings.t("notify.framegenFailed"))
                continue
            if quick and not shader_fallback and (s["upscaler"] != "off" or s["antialias"] != "off"):
                shader_fallback = True
                notify(strings.t("notify.shaderFailed"))
                continue
            if remote_nick:
                time.sleep(1)
                continue
            if not os.path.exists(card["node"]):
                notify(strings.t("notify.cardGone"))
                return 1
            time.sleep(1)  # signal dropped (resolution change, console off): start again
    finally:
        _set_closing(True)
        # Sound first: finishing a recording or the replay buffer can take seconds,
        # and the game's sound must not play on after the window is gone.
        sound.stop()
        screenhdr.restore(runtime_dir())
        recorder.record_stop()
        recorder.replay_stop()
        units.release()
        try:
            os.remove(session_path())
        except OSError:
            pass
        _set_closing(False)


def focus():
    # Hyprland with the Lua config first, then the classic dispatcher.
    for args in (['hl.dsp.focus({ window = "class:%s" })' % APP_ID], ["focuswindow", "class:" + APP_ID]):
        out = subprocess.run(["hyprctl", "dispatch"] + args, capture_output=True, text=True, check=False)
        if out.returncode == 0 and "error" not in (out.stdout or "").lower():
            return


def ipc(command, timeout=1.0):
    import socket
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(socket_path())
            sock.sendall((json.dumps({"command": command}) + "\n").encode())
            data = b""
            while not data.endswith(b"\n"):
                chunk = sock.recv(65536)
                if not chunk:
                    break
                data += chunk
        for line in data.decode("utf-8", "replace").splitlines():
            reply = json.loads(line)
            if "error" in reply:
                return reply
    except (OSError, ValueError):
        return None
    return None
