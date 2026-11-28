"""Engine tests on recorded dumps; no hardware needed."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))

from consolecap import audio, devices, player, settings  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures")


def fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as handle:
        return handle.read()


# Format lists written from the vendors' published mode tables; only the Cam
# Link dump is recorded from real hardware.
MS2109 = """ioctl: VIDIOC_ENUM_FMT
	Type: Video Capture

	[0]: 'MJPG' (Motion-JPEG, compressed)
		Size: Discrete 1920x1080
			Interval: Discrete 0.033s (30.000 fps)
		Size: Discrete 1280x720
			Interval: Discrete 0.017s (60.000 fps)
	[1]: 'YUYV' (YUYV 4:2:2)
		Size: Discrete 1920x1080
			Interval: Discrete 0.200s (5.000 fps)
		Size: Discrete 1280x720
			Interval: Discrete 0.100s (10.000 fps)
"""
CAMLINK_4K_INPUT = """ioctl: VIDIOC_ENUM_FMT
	Type: Video Capture

	[0]: 'YUYV' (YUYV 4:2:2)
		Size: Discrete 3840x2160
			Interval: Discrete 0.033s (29.970 fps)
		Size: Discrete 1920x1080
			Interval: Discrete 0.017s (59.940 fps)
	[1]: 'NV12' (Y/UV 4:2:0)
		Size: Discrete 3840x2160
			Interval: Discrete 0.033s (29.970 fps)
"""


class Modes(unittest.TestCase):
    def test_camlink_recorded(self):
        modes = devices.parse_formats(fixture("camlink4k-formats.txt"))
        self.assertEqual(len(modes), 2)
        self.assertEqual(devices.pick_mode(modes), {"format": "YUYV", "width": 1920, "height": 1080, "fps": 59.94})

    def test_60fps_beats_4k30(self):
        mode = devices.pick_mode(devices.parse_formats(CAMLINK_4K_INPUT))
        self.assertEqual((mode["height"], mode["fps"]), (1080, 59.94))

    def test_cheap_card_takes_720p60_mjpeg(self):
        mode = devices.pick_mode(devices.parse_formats(MS2109))
        self.assertEqual((mode["format"], mode["height"], mode["fps"]), ("MJPG", 720, 60.0))

    def test_choices_and_picked_mode(self):
        modes = devices.parse_formats(CAMLINK_4K_INPUT)
        ids = [c["id"] for c in devices.mode_choices(modes)]
        self.assertEqual(ids, ["3840x2160@29.97:YUYV", "1920x1080@59.94:YUYV"])
        self.assertEqual(devices.choose_mode(modes, "3840x2160@29.97:YUYV")["height"], 2160)
        self.assertEqual(devices.choose_mode(modes, "gone")["height"], 1080)  # falls back to auto
        self.assertEqual(devices.choose_mode(modes, "")["height"], 1080)

    def test_nothing_usable(self):
        self.assertIsNone(devices.pick_mode([]))


class Classify(unittest.TestCase):
    def test_capture_cards(self):
        self.assertGreater(devices.classify("Cam Link 4K: Cam Link 4K", "0fd9"), 0)
        self.assertGreater(devices.classify("USB3 Video: USB3 Video", "345f"), 0)
        self.assertGreater(devices.classify("Live Gamer Ultra", "07ca"), 0)

    def test_webcams(self):
        self.assertLess(devices.classify("Elgato Facecam", "0fd9"), 1)
        self.assertLess(devices.classify("HD Pro Webcam C920", "046d"), 1)
        self.assertLess(devices.classify("Integrated Camera", "04f2"), 1)

    def test_clean_name(self):
        self.assertEqual(devices.clean_name("Cam Link 4K: Cam Link 4K", "Elgato"), "Elgato Cam Link 4K")

    def test_stable_id(self):
        self.assertEqual(devices.stable_id("0fd9", "007b", "S1", "p"), "0fd9:007b:S1")
        self.assertEqual(devices.stable_id("534d", "2109", "", "pci-0:4"), "534d:2109:pci-0:4")


class Scan(unittest.TestCase):
    def test_sysfs_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            usb = os.path.join(tmp, "devices", "usb2", "2-4")
            iface = os.path.join(usb, "2-4:1.0")
            os.makedirs(iface)
            for name, value in {"idVendor": "0fd9", "idProduct": "007b", "serial": "S1", "speed": "5000",
                                "manufacturer": "Elgato", "product": "Cam Link 4K"}.items():
                with open(os.path.join(usb, name), "w") as handle:
                    handle.write(value + "\n")
            v4l = os.path.join(tmp, "v4l")
            udev = os.path.join(tmp, "udev")
            os.makedirs(udev)
            for node, minor, caps in (("video0", "0", ":capture:"), ("video1", "1", ":")):
                os.makedirs(os.path.join(v4l, node))
                os.symlink(iface, os.path.join(v4l, node, "device"))
                for name, value in {"name": "Cam Link 4K: Cam Link 4K", "dev": "81:" + minor,
                                    "index": minor}.items():
                    with open(os.path.join(v4l, node, name), "w") as handle:
                        handle.write(value + "\n")
                with open(os.path.join(udev, "c81:" + minor), "w") as handle:
                    handle.write("E:ID_V4L_CAPABILITIES=%s\n" % caps)
            cards = devices.scan(v4l, udev)
            self.assertEqual([c["node"] for c in cards], ["/dev/video0"])
            self.assertEqual(cards[0]["id"], "0fd9:007b:S1")
            self.assertEqual(cards[0]["usbSpeed"], 5000)
            self.assertEqual(devices.choose_card(cards)["name"], "Elgato Cam Link 4K")


class Audio(unittest.TestCase):
    def test_pairs_by_usb_device(self):
        sources = json.loads(fixture("pactl-sources.json"))
        name = audio.match_source(sources, "/sys/devices/pci0000:00/0000:00:14.0/usb2/2-4")
        self.assertEqual(name, "alsa_input.usb-Elgato_Cam_Link_4K_A00000000000000-02.analog-stereo")

    def test_other_port_has_no_sound(self):
        sources = json.loads(fixture("pactl-sources.json"))
        self.assertIsNone(audio.match_source(sources, "/sys/devices/pci0000:00/0000:00:14.0/usb2/2-41"))


class Settings(unittest.TestCase):
    def test_clean_rejects_junk(self):
        s = settings.clean({"upscaler": "rm -rf", "framegenTarget": 144, "pauseUnits": ["a.service", "../x", 3],
                            "consoles": {"card": "playstation-5", "other": "bogus"}})
        self.assertEqual(s["upscaler"], "fsr")
        self.assertEqual(s["framegenTarget"], 60)
        self.assertEqual(s["pauseUnits"], ["a.service"])
        self.assertEqual(s["consoles"], {"card": "playstation-5"})

    def test_set_value(self):
        s = dict(settings.DEFAULTS)
        self.assertTrue(settings.set_value(s, "framegenTarget", "120"))
        self.assertEqual(s["framegenTarget"], 120)
        self.assertFalse(settings.set_value(s, "framegenTarget", "144"))
        self.assertFalse(settings.set_value(s, "helper", "x"))


class Framegen(unittest.TestCase):
    def test_plans(self):
        plan = lambda fps, target: player.framegen_plan({"gameFps": fps, "framegenTarget": target})
        self.assertEqual(plan(30, 60), (2, 2))
        self.assertEqual(plan(30, 120), (2, 4))
        self.assertEqual(plan(60, 120), (1, 2))
        self.assertIsNone(plan(60, 60))

    def test_hdr_mode_choice(self):
        modes = [{"format": "YUYV", "width": 1920, "height": 1080, "fps": 59.94},
                 {"format": "P010", "width": 1920, "height": 1080, "fps": 59.94},
                 {"format": "P010", "width": 3840, "height": 2160, "fps": 30.0}]
        self.assertEqual(devices.pick_mode(modes)["format"], "YUYV")           # SDR unless asked
        self.assertEqual(devices.pick_mode(modes, hdr=True)["format"], "P010")
        self.assertEqual(devices.pick_mode(modes, hdr=True)["height"], 1080)   # 60 fps still first
        self.assertTrue(devices.is_hdr(devices.pick_mode(modes, hdr=True)))
        ids = [m["id"] for m in devices.mode_choices(modes, hdr=True)]
        self.assertIn("1920x1080@59.94:P010", ids)

    def test_hdr_player_options(self):
        card = {"node": "/dev/video0", "name": "x"}
        sdr = {"format": "YUYV", "width": 1920, "height": 1080, "fps": 59.94}
        hdr = dict(sdr, format="P010")
        s = dict(settings.DEFAULTS, hdr=True, framegen=True)
        cmd, on = player.mpv_command(card, hdr, s, "/tmp/s.json", True)
        self.assertFalse(on)                                   # frame generation pauses for HDR10
        self.assertIn("--target-colorspace-hint=yes", cmd)
        self.assertFalse(any(c.startswith("--target-trc") or c.startswith("--target-peak") for c in cmd))
        self.assertNotIn("--inverse-tone-mapping=yes", cmd)
        self.assertNotIn("--vulkan-sdr-8bit", cmd)
        self.assertTrue(any(c.startswith("--vf-pre=format=") and "gamma=pq" in c for c in cmd))
        self.assertTrue(any("input_format=p010le" in c for c in cmd))
        cmd, _ = player.mpv_command(card, sdr, dict(s, framegen=False), "/tmp/s.json", False)
        self.assertIn("--inverse-tone-mapping=yes", cmd)       # Auto HDR for an SDR card
        self.assertFalse(any(c.startswith("--vf-pre=") for c in cmd))
        cmd, _ = player.mpv_command(card, sdr, dict(settings.DEFAULTS), "/tmp/s.json", False)
        self.assertNotIn("--target-colorspace-hint=yes", cmd)  # off by default

    def test_screen_hdr_rules(self):
        from consolecap import screenhdr
        m = {"name": "DP-3", "description": "LG Electronics LG ULTRAFINE 411NTEP7C060", "width": 3840,
             "height": 2160, "refreshRate": 60.0, "x": 6000, "y": 0, "scale": 1, "transform": 0,
             "vrr": False, "sdrMinLuminance": 0.2, "sdrMaxLuminance": 80,
             "colorManagementPreset": "srgb", "currentFormat": "XRGB8888"}
        lua = screenhdr.lua_rule(m, "hdr", 10)
        self.assertIn('output = "desc:LG Electronics LG ULTRAFINE 411NTEP7C060"', lua)
        self.assertIn('mode = "3840x2160@60.00"', lua)
        self.assertIn('position = "6000x0"', lua)
        self.assertIn('cm = "hdr"', lua)
        self.assertIn("bitdepth = 10", lua)
        self.assertIn("sdr_max_luminance = 80", lua)
        legacy = screenhdr.legacy_rule(m, "srgb", 8)
        self.assertEqual(legacy, "desc:LG Electronics LG ULTRAFINE 411NTEP7C060,3840x2160@60.00,6000x0,1,"
                                 "transform,0,vrr,0,bitdepth,8,cm,srgb")

    def test_antialias_choice(self):
        self.assertEqual(settings.DEFAULTS["antialias"], "smaa")
        import tempfile, json as _json
        for old, new in ((True, "smaa"), (False, "off"), ("fxaa", "fxaa"), ("bogus", "smaa")):
            with tempfile.TemporaryDirectory() as d:
                os.environ["XDG_CONFIG_HOME"] = d
                os.makedirs(os.path.join(d, "console-capture"))
                with open(os.path.join(d, "console-capture", "settings.json"), "w") as f:
                    _json.dump({"antialias": old}, f)
                self.assertEqual(settings.load()["antialias"], new, old)
        os.environ.pop("XDG_CONFIG_HOME", None)
        s = dict(settings.DEFAULTS)
        self.assertTrue(settings.set_value(s, "antialias", "on")) and None
        self.assertEqual(s["antialias"], "smaa")
        self.assertFalse(settings.set_value(s, "antialias", "msaa"))
        card = {"node": "/dev/video0", "name": "x"}
        mode = {"format": "YUYV", "width": 1920, "height": 1080, "fps": 59.94}
        cmd, _ = player.mpv_command(card, mode, dict(settings.DEFAULTS), "/tmp/s.json", False)
        self.assertTrue(any(c.endswith("SMAA.glsl") for c in cmd))
        cmd, _ = player.mpv_command(card, mode, dict(settings.DEFAULTS, antialias="off"), "/tmp/s.json", False)
        self.assertFalse(any("SMAA" in c or "FXAA" in c for c in cmd))

    def test_remote_play(self):
        from consolecap import remote
        import tempfile
        for kind in ("ps", "xbox"):
            app = remote.APPS[kind]
            self.assertRegex(app["sha256"], r"^[0-9a-f]{64}$")       # pinned, checked after download
            self.assertTrue(app["url"].startswith("https://github.com/"))
            self.assertIn(app["version"], app["url"])
        with tempfile.TemporaryDirectory() as home:
            conf = os.path.join(home, ".config", "Chiaki")
            os.makedirs(conf)
            with open(os.path.join(conf, "Chiaki.conf"), "w") as f:
                f.write("[General]\nversion=2\n\n[registered_hosts]\n1\\server_nickname=PS5-680\n"
                        "1\\server_mac=@ByteArray(abc)\n1\\target=1000100\nsize=1\n")
            old = os.environ.get("HOME")
            os.environ["HOME"] = home
            try:
                linked = remote.ps_linked()
            finally:
                os.environ["HOME"] = old
        self.assertEqual([h["nickname"] for h in linked], ["PS5-680"])

    def test_framegen_without_the_build_plays_plain(self):
        saved = player.framegen_mpv
        player.framegen_mpv = lambda: None
        try:
            s = dict(settings.DEFAULTS, framegen=True)
            cmd, on = player.mpv_command({"node": "/dev/video0", "name": "x"},
                                         {"format": "YUYV", "width": 1920, "height": 1080, "fps": 59.94},
                                         s, "/tmp/s.json", True)
        finally:
            player.framegen_mpv = saved
        self.assertFalse(on)
        self.assertIn("mpv", cmd)
        self.assertIn("--untimed", cmd)
        self.assertFalse(any("vapoursynth" in c for c in cmd))

    def test_mpv_command(self):
        s = dict(settings.DEFAULTS, framegen=True, framegenTarget=120)
        card = {"node": "/dev/video0", "name": "x"}
        mode = {"format": "YUYV", "width": 1920, "height": 1080, "fps": 59.94}
        cmd, on = player.mpv_command(card, mode, s, "/tmp/s.json", True)
        joined = " ".join(cmd)
        self.assertIn("input_format=yuyv422", joined)
        if on:
            self.assertIn("user-data=[cadence=2;factor=4;", joined)
            self.assertNotIn("--untimed", cmd)
        else:
            self.assertIn("--untimed", cmd)


if __name__ == "__main__":
    unittest.main()
