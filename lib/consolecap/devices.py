"""Find capture cards and pick their best video mode.

Everything here works on plain text and sysfs values, so the tests can feed
recorded dumps instead of hardware.
"""
import os
import re
import subprocess

SYS_V4L = "/sys/class/video4linux"
UDEV_DATA = "/run/udev/data"

# USB vendors that only make capture hardware (or whose UVC devices are
# almost always HDMI grabbers). Webcam makers are deliberately absent.
CAPTURE_VENDORS = {
    "0fd9": "Elgato",
    "07ca": "AVerMedia",
    "2935": "Magewell",
    "534d": "MacroSilicon",
    "345f": "MacroSilicon",
    "1164": "YUAN",
    "1532": "Razer",
    "2b77": "Epiphan",
    "1edb": "Blackmagic",
}
CAPTURE_WORDS = re.compile(
    r"cam ?link|game ?capture|capture|hdmi|hd60|4k ?x|4k ?pro|4k ?s\b|live ?gamer|ripsaw|"
    r"shadowcast|genki|magewell|usb3? ?video|ms21\d\d|ugreen|hagibis|avermedia|elgato",
    re.I)
WEBCAM_WORDS = re.compile(r"webcam|web cam|facecam|camera|brio|c9\d\d|kiyo|integrated|facetime|ir cam", re.I)
RAW_FORMATS = {"YUYV", "NV12", "UYVY", "YU12", "YV12", "P010", "RGB3", "BGR3", "XR24", "AR24"}
COMPRESSED_FORMATS = {"MJPG", "JPEG"}


def read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read().strip()
    except OSError:
        return default


def classify(name, vendor, webcam_hint=False):
    """Score how likely a video node is an HDMI capture card (higher is more likely)."""
    score = 0
    if vendor in CAPTURE_VENDORS:
        score += 3
    if CAPTURE_WORDS.search(name or ""):
        score += 2
    if WEBCAM_WORDS.search(name or "") or webcam_hint:
        score -= 6
    return score


def udev_properties(dev_numbers, base=UDEV_DATA):
    props = {}
    text = read(os.path.join(base, "c" + dev_numbers)) if dev_numbers else ""
    for line in text.splitlines():
        if line.startswith("E:") and "=" in line:
            key, value = line[2:].split("=", 1)
            props[key] = value
    return props


def scan(sys_root=SYS_V4L, udev_base=UDEV_DATA):
    """Every video capture node with its USB identity, best capture card first."""
    cards = []
    try:
        names = sorted(os.listdir(sys_root), key=lambda n: int(re.sub(r"\D", "", n) or 0))
    except OSError:
        return cards
    for node in names:
        if not node.startswith("video"):
            continue
        base = os.path.join(sys_root, node)
        props = udev_properties(read(os.path.join(base, "dev")), udev_base)
        caps = props.get("ID_V4L_CAPABILITIES")
        device = os.path.realpath(os.path.join(base, "device"))
        if "/virtual/" in device:
            continue  # v4l2loopback and friends
        if caps is not None:
            if ":capture:" not in caps:
                continue  # metadata or output nodes
        elif read(os.path.join(base, "index"), "0") != "0":
            continue
        usb = os.path.dirname(device) if re.search(r":\d+\.\d+$", device) else device
        vendor = read(os.path.join(usb, "idVendor")).lower()
        product = read(os.path.join(usb, "idProduct")).lower()
        raw_name = read(os.path.join(base, "name"))
        name = clean_name(raw_name, read(os.path.join(usb, "manufacturer")), read(os.path.join(usb, "product")))
        serial = read(os.path.join(usb, "serial"))
        speed = read(os.path.join(usb, "speed"))
        score = classify(raw_name, vendor)
        cards.append({
            "id": stable_id(vendor, product, serial, props.get("ID_PATH", "")),
            "node": "/dev/" + node,
            "name": name,
            "vendor": vendor,
            "product": product,
            "usbSpeed": int(speed) if speed.isdigit() else 0,
            "usbPath": usb if vendor else "",
            "capture": score > 0,
            "score": score,
        })
    cards.sort(key=lambda c: (-c["score"], c["node"]))
    return cards


def clean_name(raw, manufacturer="", product=""):
    """'Cam Link 4K: Cam Link 4K' -> 'Elgato Cam Link 4K'."""
    name = raw.split(":")[0].strip() if ":" in raw else raw.strip()
    name = name or product or "Video device"
    if manufacturer and not name.lower().startswith(manufacturer.lower()) and len(manufacturer) < 24:
        name = manufacturer + " " + name
    return name


def stable_id(vendor, product, serial, id_path):
    """Survives /dev renumbering: vendor:product plus serial, else the USB port."""
    if vendor and product:
        return "%s:%s:%s" % (vendor, product, serial or id_path or "port")
    return "path:" + (id_path or "unknown")


FORMAT_RE = re.compile(r"\[\d+\]: '(\w+)'")
SIZE_RE = re.compile(r"Size: Discrete (\d+)x(\d+)")
FPS_RE = re.compile(r"\(([\d.]+) fps\)")


def parse_formats(text):
    """`v4l2-ctl --list-formats-ext` -> [{format, width, height, fps}]."""
    modes, fmt, size = [], None, None
    for line in text.splitlines():
        m = FORMAT_RE.search(line)
        if m:
            fmt, size = m.group(1).upper(), None
            continue
        m = SIZE_RE.search(line)
        if m:
            size = (int(m.group(1)), int(m.group(2)))
            continue
        m = FPS_RE.search(line)
        if m and fmt and size:
            modes.append({"format": fmt, "width": size[0], "height": size[1], "fps": round(float(m.group(1)), 3)})
    return modes


HDR_FORMATS = {"P010"}  # 10-bit, what HDR-capable UVC cards send (HDR10: BT.2020, PQ)


def is_hdr(mode):
    return bool(mode) and mode.get("format") in HDR_FORMATS


def pick_mode(modes, hdr=False):
    """The mode a player wants: 50+ fps first, then resolution, then uncompressed.
    With hdr, a 10-bit HDR format wins at the same size and rate; without, it loses."""
    usable = [m for m in modes if m["format"] in RAW_FORMATS | COMPRESSED_FORMATS]
    if not usable:
        return None

    def rank(m):
        smooth = 2 if m["fps"] >= 59 else 1 if m["fps"] >= 49 else 0
        wide = (1 if hdr else -1) if m["format"] in HDR_FORMATS else 0
        raw = 1 if m["format"] in RAW_FORMATS else 0
        packed = 1 if m["format"] in ("YUYV", "UYVY") else 0  # 4:2:2 keeps more colour than NV12
        return (smooth, min(m["height"], 2160), wide, raw, packed, m["fps"])
    return max(usable, key=rank)


def list_formats(node):
    try:
        out = subprocess.run(["v4l2-ctl", "-d", node, "--list-formats-ext"],
                             capture_output=True, text=True, timeout=3)
        return out.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def choose_card(cards, preferred_id=""):
    if not cards:
        return None
    for card in cards:
        if preferred_id and card["id"] == preferred_id:
            return card
    capture = [c for c in cards if c["capture"]]
    return capture[0] if capture else None


def mode_id(mode):
    """'1920x1080@59.94:YUYV', stable text a setting can hold."""
    return "%dx%d@%s:%s" % (mode["width"], mode["height"], ("%g" % mode["fps"]), mode["format"])


def mode_choices(modes, hdr=False):
    """One entry per size and frame rate, with the format the player would pick for it."""
    best = {}
    for m in modes:
        key = (m["width"], m["height"], m["fps"])
        if key not in best or pick_mode([best[key], m], hdr) is m:
            best[key] = m
    chosen = sorted(best.values(), key=lambda m: (-m["height"], -m["fps"]))
    return [dict(m, id=mode_id(m), hdr=is_hdr(m)) for m in chosen if pick_mode([m], hdr)]


def choose_mode(modes, wanted="", hdr=False):
    """The mode the person picked when the card still offers it, else the automatic one."""
    for m in modes:
        if wanted and mode_id(m) == wanted:
            return m
    return pick_mode(modes, hdr)
