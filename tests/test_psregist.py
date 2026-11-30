#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only (tests for agpl/psregist.py, a port of chiaki-ng parts)
# SPDX-License-Identifier: AGPL-3.0-only
"""Tests for psregist.py. Run: python3 test_psregist.py

Three kinds of reference:
  - the vectors of chiaki-ng's own test suite (test/rpcrypt.c, test/regist.c; the latter is read
    from ref/chiaki-test-regist.c),
  - ref/cref.txt: values printed by chiaki-ng's own C code (ref/cref.c, built against its sources),
  - ref/qt-written.conf: a file written by Qt's QSettings exactly as chiaki-ng stores hosts
    (ref/qtref.cpp); with the ref/qtref program present, Qt also reads back what this module wrote.
No test talks to a real console or to Sony.
"""
import base64, contextlib, io, json, os, re, shutil, socket, subprocess, tempfile, threading, unittest, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
import sys
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "agpl"))
import psregist as P

REF = os.path.join(HERE, "fixtures", "psregist")
QTREF = os.path.join(REF, "qtref")
h = bytes.fromhex


def cref():
    with open(os.path.join(REF, "cref.txt")) as f:
        return dict(line.strip().split("=", 1) for line in f if "=" in line)


class Crypto(unittest.TestCase):
    def test_iv_regist(self):  # chiaki-ng test/rpcrypt.c: iv_regist_ps4, iv_regist_ps5
        amb = h("3e7e7a825973adab2f694346bd44dab5")
        self.assertEqual(P.RPCrypt.for_regist(P.TARGET_PS4_10, amb, 0, 0).iv(), h("ac489977f92ac55bb9093c33b6113c46"))
        self.assertEqual(P.RPCrypt.for_regist(P.TARGET_PS5_1, amb, 0, 0).iv(), h("9044408273f8044dca767b5a16394d64"))

    def test_bright_regist(self):  # test/rpcrypt.c: bright_regist_ps4, bright_regist_ps5
        amb = h("dca1c84dfe50d65722da09654231e7c2")
        self.assertEqual(P.RPCrypt.for_regist(P.TARGET_PS4_10, amb, 0x1E, 78703893).bright, h("edfc1dc5a2fe2d7f09198575336c1316"))
        self.assertEqual(P.RPCrypt.for_regist(P.TARGET_PS5_1, amb, 0x1E, 78703893).bright, h("e29d644c141b9d617431a56d34cfc17f"))

    def test_ps4_pre10_vectors(self):  # test/regist.c: aeropause, pin bright and the whole request payload
        amb = h("1337deadbeefc0ffee4263686961 6b69".replace(" ", ""))
        self.assertEqual(P.aeropause_ps4_pre10(amb), h("0be12fbb4c7c994a411e2d4ca419f435"))
        self.assertEqual(P.RPCrypt.for_regist_ps4_pre10(amb, 13374201).bright, h("3fd0d64fdcbb3ecc50baedef9734c7c9"))
        src = read(os.path.join(REF, "chiaki-test-regist.c"))
        body = src[src.index("uint8_t expected[] = {", src.index("test_request_payload_ps4_pre10")):]
        expected = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})", body[:body.index("};")]))
        payload, _ = P.request_payload(900, amb, 13374201, online_id="ChiakiNanami1337")
        self.assertEqual(len(expected), 0x1E0 + 54)
        self.assertEqual(payload, expected)

    def test_against_chiaki_c_code(self):  # ref/cref.c: PS5 and PS4 payload, key, aeropause, an answer
        ref, amb, account = cref(), h("1337deadbeefc0ffee42636869616b69"), h("0123456789abcdef")
        for name, target in (("ps5", P.TARGET_PS5_1), ("ps4", P.TARGET_PS4_10)):
            payload, crypt = P.request_payload(target, amb, 12345678, account_id=account)
            self.assertEqual(payload.hex(), ref[name + "_payload"])
            self.assertEqual(crypt.bright.hex(), ref[name + "_bright"])
            for off in (0, 7, 14, 21, 28):
                self.assertEqual(P.aeropause(target, off, amb).hex(), ref["%s_aeropause_%d" % (name, off)])
            answer = crypt.decrypt(h(ref[name + "_answer_encrypted"])).decode()
            self.assertEqual(answer, "PS5-Mac: 00d9d1123456\r\nPS5-RegistKey: 3961626364656630\r\nRP-Key: 000102030405060708090a0b0c0d0e0f\r\n")
            self.assertEqual(crypt.decrypt(crypt.encrypt(b"round trip")), b"round trip")

    def test_request_header(self):
        self.assertEqual(P.request_header(P.TARGET_PS5_1, 603),
                         b"POST /sie/ps5/rp/sess/rgst HTTP/1.1\r\n HTTP/1.1\r\nHOST: 10.0.2.15\r\nUser-Agent: remoteplay Windows\r\n"
                         b"Connection: close\r\nContent-Length: 603\r\nRP-Version: 1.0\r\n\r\n")
        self.assertIn(b"POST /sie/ps4/rp/sess/rgst ", P.request_header(P.TARGET_PS4_10, 1))
        self.assertIn(b"RP-Version: 10.0\r\n", P.request_header(P.TARGET_PS4_10, 1))

    def test_parse_response(self):
        text = ("AP-Ssid: PS5\r\nAP-Bssid: aabbccddeeff\r\nAP-Key: secret\r\nAP-Name: PS5\r\nPS5-Mac: 00d9d1123456\r\n"
                "PS5-RegistKey: 3961626364656630\r\nPS5-Nickname: PS5-680\r\nRP-KeyType: 2\r\nRP-Key: 000102030405060708090a0b0c0d0e0f\r\n")
        host = P.parse_response_payload(text, P.TARGET_PS5_1)
        self.assertEqual(host["server_mac"], h("00d9d1123456"))
        self.assertEqual(host["rp_regist_key"], b"9abcdef0" + b"\0" * 8)
        self.assertEqual(host["rp_key"], bytes(range(16)))
        self.assertEqual((host["server_nickname"], host["rp_key_type"], host["target"], host["console_pin"]), ("PS5-680", 2, 1000100, "0"))
        with self.assertRaises(P.RegistError) as ctx:
            P.parse_response_payload("PS5-Nickname: x\r\n", P.TARGET_PS5_1)
        self.assertEqual(ctx.exception.reason, "network")


HOST_A = {"target": 1000100, "ap_ssid": "", "ap_bssid": "", "ap_key": "", "ap_name": "", "server_nickname": "Wohnzimmer PS5",
          "server_mac": h("0a0d00ff7f80"), "rp_regist_key": b"1a2B3c4D" + b"\0" * 8, "rp_key_type": 2,
          "rp_key": bytes((0x9F + 7 * i) & 0xFF for i in range(16)), "console_pin": "0"}
HOST_B = {"target": 1000100, "ap_ssid": "Café; net=1, \"x\"", "ap_bssid": "aabbccddeeff", "ap_key": " pass word ", "ap_name": "PS5",
          "server_nickname": "PS5-680", "server_mac": h("00d9d1123456"), "rp_regist_key": b"9abcdef0" + b"\0" * 8, "rp_key_type": 2,
          "rp_key": bytes(range(16)), "console_pin": "0"}
# the shape of a real Chiaki.conf (values made up)
SAMPLE = ("[General]\nversion=2\n\n[controller_mappings]\nsize=0\n\n[manual_hosts]\n1\\host=192.168.1.20\n1\\id=0\n"
          "1\\registered_mac=@ByteArray()\nsize=1\n\n[settings]\nadd_steam_shortcut_ask=false\ngeometry=@Rect(1280 0 800 600)\n"
          "psn_account_id=\"ASNFZ4mrze8=\"\npsn_auth_token=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee\nremote_play_ask=false\n")


def read(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        return f.read()


def section_bytes(path, name):
    text = read(path)
    start = text.index("[%s]\n" % name)
    end = text.find("\n[", start)
    return text[start:end if end >= 0 else len(text)].rstrip("\n")


class Ini(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="psregist-test-")
        self.conf = os.path.join(self.dir, "Chiaki.conf")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_same_bytes_as_qsettings(self):
        """Two hosts written here give the [registered_hosts] section Qt's QSettings wrote."""
        P.save_to_chiaki(HOST_A, self.conf)
        P.save_to_chiaki(HOST_B, self.conf)
        self.assertEqual(section_bytes(self.conf, "registered_hosts"), section_bytes(os.path.join(REF, "qt-written.conf"), "registered_hosts"))

    def test_reads_what_qsettings_wrote(self):
        hosts = P.read_registered_hosts(os.path.join(REF, "qt-written.conf"))
        self.assertEqual(hosts, [HOST_A, HOST_B])
        self.assertEqual(P.chiaki_account_id(os.path.join(REF, "qt-written.conf")), "ASNFZ4mrze8=")

    def test_round_trip_every_byte(self):
        """Every byte value, in every position next to a hex digit, survives write and read."""
        tricky = [bytes(range(256))[i:i + 16] for i in range(0, 256, 16)] + [b"\x001\x01a\x7ff\xffF;=,\"\\ @", b"\0" * 16, b" " * 16]
        for i, key in enumerate(tricky):
            host = dict(HOST_B, rp_key=key.ljust(16, b"\x0b")[:16], server_mac=bytes([i, 0x30 + i, 0, 0xFF, 0x41, 0x0A]),
                        server_nickname="Näme %d; =, \"q\" \\ " % i, ap_key="\ttab€ ")
            P.save_to_chiaki(host, self.conf)
            back = P.read_registered_hosts(self.conf)[-1]
            self.assertEqual(back, host)
        self.assertEqual(len(P.read_registered_hosts(self.conf)), len(tricky))

    def test_other_sections_untouched_and_replace_by_mac(self):
        with open(self.conf, "w") as f:
            f.write(SAMPLE)
        self.assertEqual(P.save_to_chiaki(HOST_A, self.conf), 1)
        text = read(self.conf)
        for name in ("General", "controller_mappings", "manual_hosts", "settings"):
            self.assertEqual(section_bytes(self.conf, name), SAMPLE[SAMPLE.index("[%s]" % name):].split("\n\n")[0].rstrip("\n"), name)
        self.assertLess(text.index("[manual_hosts]"), text.index("[registered_hosts]"))
        self.assertLess(text.index("[registered_hosts]"), text.index("[settings]"))
        self.assertEqual(read(self.conf + ".bak-psregist"), SAMPLE)
        self.assertEqual(P.save_to_chiaki(HOST_B, self.conf), 2)
        changed = dict(HOST_A, server_nickname="Renamed", rp_key=b"K" * 16)
        self.assertEqual(P.save_to_chiaki(changed, self.conf), 2)      # same MAC: replaced, not added
        hosts = P.read_registered_hosts(self.conf)
        self.assertEqual(sorted(x["server_nickname"] for x in hosts), ["PS5-680", "Renamed"])
        without = re.sub(r"\[registered_hosts\]\n(.*\n)*?\n", "", read(self.conf))
        self.assertEqual(without, SAMPLE)                               # all else byte for byte
        self.assertEqual(P.chiaki_account_id(self.conf), "ASNFZ4mrze8=")

    def test_files_with_keys_are_private(self):
        """Chiaki.conf and its backup end up 0600 even when the old file was 0644 and the umask 022."""
        with open(self.conf, "w") as f:
            f.write(SAMPLE)
        os.chmod(self.conf, 0o644)
        old = os.umask(0o022)
        try:
            P.save_to_chiaki(HOST_B, self.conf)
            self.assertEqual(os.stat(self.conf).st_mode & 0o777, 0o600)
            self.assertEqual(os.stat(self.conf + ".bak-psregist").st_mode & 0o777, 0o600)
            os.chmod(self.conf, 0o644)
            P.set_chiaki_value(self.conf, "settings", "psn_account_id", "ASNFZ4mrze8=")
            self.assertEqual(os.stat(self.conf).st_mode & 0o777, 0o600)
        finally:
            os.umask(old)
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".tmp")], [])

    def test_secrets_never_on_the_command_line(self):
        """The console's code and the sign-in address are not arguments any more."""
        for argv in (["register", "127.0.0.1", "12345678"], ["redirect", "https://x/?code=abc"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                P.main(argv)

    def test_new_file_and_account_id(self):
        self.assertIsNone(P.chiaki_account_id(self.conf))
        P.save_to_chiaki(HOST_B, self.conf)
        self.assertEqual(read(self.conf).split("\n")[0], "[registered_hosts]")
        P.set_chiaki_value(self.conf, "settings", "psn_account_id", "ASNFZ4mrze8=")
        self.assertIn('[settings]\npsn_account_id="ASNFZ4mrze8="\n', read(self.conf))
        self.assertEqual(P.chiaki_account_id(self.conf), "ASNFZ4mrze8=")
        self.assertEqual(P.read_registered_hosts(self.conf), [HOST_B])
        with self.assertRaises(ValueError):
            P.save_to_chiaki(dict(HOST_B, rp_key=b"short"), self.conf)

    @unittest.skipUnless(os.access(QTREF, os.X_OK), "ref/qtref (Qt reference program) not built")
    def test_qt_reads_what_we_wrote(self):
        """Qt's QSettings, used as chiaki-ng uses it, reads back the same values; and after Qt
        loaded and saved the file (as chiaki-ng does on quit) this module still reads them."""
        with open(self.conf, "w") as f:
            f.write(SAMPLE)
        nasty = dict(HOST_B, rp_key=h("00013a41ff7f80220a0d5c3b3d2c2040"), server_mac=h("0030ff41000a"))
        P.save_to_chiaki(HOST_A, self.conf)
        P.save_to_chiaki(nasty, self.conf)
        dump = subprocess.run([QTREF, "dump", self.conf], capture_output=True, text=True, check=True).stdout
        self.assertIn("size=2\n", dump)
        for i, host in enumerate((HOST_A, nasty)):
            for key in ("server_mac", "rp_regist_key", "rp_key"):
                self.assertIn("%d %s=%s\n" % (i, key, host[key].hex()), dump)
            for key in ("ap_ssid", "ap_key", "server_nickname", "console_pin"):
                self.assertIn("%d %s=%s\n" % (i, key, host[key].encode().hex()), dump)
            self.assertIn("%d target=1000100 rp_key_type=2\n" % i, dump)
        self.assertIn("psn_account_id=ASNFZ4mrze8=\n", dump)
        before = section_bytes(self.conf, "registered_hosts")
        subprocess.run([QTREF, "touch", self.conf], check=True)
        self.assertEqual(section_bytes(self.conf, "registered_hosts"), before)   # Qt writes the same bytes
        self.assertEqual(P.read_registered_hosts(self.conf), [HOST_A, nasty])

    @unittest.skipUnless(os.environ.get("PSREGIST_REAL_CONF"), "set PSREGIST_REAL_CONF to a COPY of a real Chiaki.conf")
    def test_real_file_copy(self):
        """A copy of a real Chiaki.conf: everything outside [registered_hosts] stays byte for byte."""
        shutil.copy(os.environ["PSREGIST_REAL_CONF"], self.conf)
        original = read(self.conf, "rb")
        had = P.read_registered_hosts(self.conf)
        P.save_to_chiaki(HOST_B, self.conf)
        self.assertEqual(len(P.read_registered_hosts(self.conf)), len([x for x in had if x.get("server_mac") != HOST_B["server_mac"]]) + 1)
        now = read(self.conf, "rb").decode()
        strip = lambda t: re.sub(r"\[registered_hosts\]\n(.*\n)*?(\n|$)", "", t)
        self.assertEqual(strip(now), strip(original.decode()))
        self.assertEqual(P.chiaki_account_id(self.conf) is not None, b"psn_account_id" in original)


class FakeConsole:
    """A console on 127.0.0.1: answers the UDP search, checks the request like a console would
    (it recovers the key from the request and the PIN it shows) and answers encrypted."""

    def __init__(self, pin="12345678", account=h("0123456789abcdef"), udp=True, mode="ok"):
        self.pin, self.account, self.mode = int(pin), account, mode
        self.tcp = socket.socket(); self.tcp.bind(("127.0.0.1", 0)); self.tcp.listen(1)
        self.port = self.tcp.getsockname()[1]
        self.udp = None
        if udp:
            self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.udp.bind(("127.0.0.1", self.port))
        self.request = None
        self.threads = [threading.Thread(target=self._udp, daemon=True), threading.Thread(target=self._tcp, daemon=True)]
        for t in self.threads:
            t.start()

    def _udp(self):
        if not self.udp:
            return
        self.udp.settimeout(5)
        try:
            data, addr = self.udp.recvfrom(64)
            if data == b"SRC3\x00" and self.mode != "silent":
                self.udp.sendto(b"RES3", addr)
        except OSError:
            pass

    def _tcp(self):
        self.tcp.settimeout(5)
        try:
            conn, _ = self.tcp.accept()
        except OSError:
            return
        with conn:
            conn.settimeout(3)
            data = b""
            try:
                while b"\r\n\r\n" not in data:
                    data += conn.recv(4096)
                head, _, body = data.partition(b"\r\n\r\n")
                size = int(re.search(rb"Content-Length: (\d+)", head).group(1))
                while len(body) < size:
                    body += conn.recv(4096)
            except OSError:
                return
            self.request = (head, body)
            if self.mode == "hangup":
                return
            # what the console does: key column and ambassador from the request, key with ITS pin
            key_0_off, key_1_off = body[0x18D] & 0x1F, body[0] >> 3
            aero = body[0x191:0x199] + body[0xC7:0xCF]
            amb = bytes((((aero[i] + 0x2D - i) & 0xFF) ^ P.PS5_KEYS_1[i * 0x20 + key_1_off]) for i in range(16))
            crypt = P.RPCrypt.for_regist(P.TARGET_PS5_1, amb, key_0_off, self.pin)
            inner = crypt.decrypt(body[0x1E0:])
            want = ("Client-Type: %s\r\nNp-AccountId: %s\r\n" % (P.CLIENT_TYPE, base64.b64encode(self.account).decode())).encode()
            if not inner.startswith(b"Client-Type: "):
                conn.sendall(b"HTTP/1.1 403 Forbidden\r\nRP-Application-Reason: 80108b09\r\nContent-Length: 0\r\n\r\n")
                return
            if inner != want:
                conn.sendall(b"HTTP/1.1 403 Forbidden\r\nRP-Application-Reason: 80108b02\r\nContent-Length: 0\r\n\r\n")
                return
            answer = crypt.encrypt(b"AP-Ssid: PS5\r\nAP-Bssid: aabbccddeeff\r\nAP-Key: secret\r\nAP-Name: PS5\r\nPS5-Mac: 00d9d1123456\r\n"
                                   b"PS5-RegistKey: 3961626364656630\r\nPS5-Nickname: PS5-680\r\nRP-KeyType: 2\r\n"
                                   b"RP-Key: 000102030405060708090a0b0c0d0e0f\r\n")
            head = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(answer)
            conn.sendall(head + answer[:20]); conn.sendall(answer[20:])   # in two pieces

    def close(self):
        self.tcp.close()
        if self.udp:
            self.udp.close()


ACCOUNT = base64.b64encode(h("0123456789abcdef")).decode()


class Register(unittest.TestCase):
    def run_case(self, pin="12345678", account=ACCOUNT, timeout=4, **kw):
        console = FakeConsole(**kw)
        try:
            return console, P.register("127.0.0.1", pin, account, timeout=timeout, port=console.port)
        finally:
            console.close()

    def reason(self, **kw):
        with self.assertRaises(P.RegistError) as ctx:
            self.run_case(**kw)
        return ctx.exception.reason

    def test_success(self):
        console, host = self.run_case()
        self.assertEqual(host["server_nickname"], "PS5-680")
        self.assertEqual(host["server_mac"], h("00d9d1123456"))
        self.assertEqual(host["rp_regist_key"], b"9abcdef0" + b"\0" * 8)
        self.assertEqual(host["rp_key"], bytes(range(16)))
        self.assertEqual((host["target"], host["rp_key_type"], host["ap_ssid"], host["ap_key"]), (1000100, 2, "PS5", "secret"))
        head, body = console.request
        self.assertTrue(head.startswith(b"POST /sie/ps5/rp/sess/rgst HTTP/1.1\r\n HTTP/1.1\r\nHOST: 10.0.2.15\r\n"))
        self.assertIn(b"RP-Version: 1.0", head)
        self.assertEqual(len(body), 0x1E0 + len("Client-Type: %s\r\nNp-AccountId: %s\r\n" % (P.CLIENT_TYPE, ACCOUNT)))

    def test_pin_with_space(self):
        self.assertEqual(self.run_case(pin="1234 5678")[1]["server_nickname"], "PS5-680")

    def test_wrong_pin(self):
        self.assertEqual(self.reason(pin="87654321"), "wrong_pin")
        self.assertEqual(self.reason(pin="12ab"), "wrong_pin")

    def test_wrong_account(self):
        self.assertEqual(self.reason(account=base64.b64encode(b"\x01" * 8).decode()), "wrong_account")
        self.assertEqual(self.reason(account="AAAA"), "unsupported")

    def test_not_in_link_mode(self):
        self.assertEqual(self.reason(udp=False), "not_in_link_mode")     # nothing listens: refused

    def test_timeout(self):
        self.assertEqual(self.reason(mode="silent", timeout=1), "timeout")

    def test_network(self):
        self.assertEqual(self.reason(mode="hangup"), "network")


class Psn(unittest.TestCase):
    def test_login_url(self):
        # gui/include/psnaccountid.h LOGIN_URL, as a browser sees it
        want = ("https://auth.api.sonyentertainmentnetwork.com/2.0/oauth/authorize?service_entity=urn:service-entity:psn&response_type=code"
                "&client_id=ba495a24-818c-472b-b12d-ff231c1b5745&redirect_uri=https://remoteplay.dl.playstation.net/remoteplay/redirect"
                "&scope=psn:clientapp referenceDataService:countryConfig.read pushNotification:webSocket.desktop.connect "
                "sessionManager:remotePlaySession.system.update&request_locale=en_US&ui=pr&service_logo=ps&layout_type=popup&smcid=remoteplay"
                "&prompt=always&PlatformPrivacyWs1=minimal")
        self.assertEqual(urllib.parse.unquote(P.login_url()), want)
        self.assertNotIn(" ", P.login_url())

    def test_redirect_code(self):
        self.assertEqual(P.redirect_code("https://remoteplay.dl.playstation.net/remoteplay/redirect?code=AbC123&cid=x"), "AbC123")
        self.assertEqual(P.redirect_code(" AbC123 "), "AbC123")
        self.assertIsNone(P.redirect_code("https://remoteplay.dl.playstation.net/remoteplay/redirect?error=denied"))

    def test_exchange(self):
        calls = []

        def opener(request, timeout=None):
            calls.append(request)
            if request.data is not None:
                return io.BytesIO(json.dumps({"access_token": "TOKEN", "refresh_token": "REFRESH", "expires_in": 3600}).encode())
            return io.BytesIO(json.dumps({"user_id": "1234567890123456789", "scopes": "x"}).encode())
        out = P.exchange_redirect("https://remoteplay.dl.playstation.net/remoteplay/redirect?code=AbC123&cid=x", opener=opener)
        self.assertEqual(out["account_id"], base64.b64encode((1234567890123456789).to_bytes(8, "little")).decode())
        self.assertEqual((out["refresh_token"], out["expires_in"]), ("REFRESH", 3600))
        post, get = calls
        self.assertEqual(post.full_url, "https://auth.api.sonyentertainmentnetwork.com/2.0/oauth/token")
        self.assertEqual(post.data, b"grant_type=authorization_code&code=AbC123&scope=psn:clientapp referenceDataService:countryConfig.read "
                                    b"pushNotification:webSocket.desktop.connect sessionManager:remotePlaySession.system.update"
                                    b"&redirect_uri=https://remoteplay.dl.playstation.net/remoteplay/redirect&")
        self.assertEqual(post.get_header("Authorization"), "Basic " + base64.b64encode(b"ba495a24-818c-472b-b12d-ff231c1b5745:mvaiZkRsAsI1IBkY").decode())
        self.assertEqual(get.full_url, "https://auth.api.sonyentertainmentnetwork.com/2.0/oauth/token/TOKEN")
        with self.assertRaises(P.RegistError):
            P.exchange_redirect("https://remoteplay.dl.playstation.net/remoteplay/redirect?error=x", opener=opener)


if __name__ == "__main__":
    unittest.main(verbosity=2)
