#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
#
# psregist: link (register) this computer with a PlayStation for Remote Play, and store the
# result where chiaki-ng reads it.
#
# This file is a port to Python of parts of chiaki-ng (https://github.com/streetpea/chiaki-ng),
# commit 43728af2e639fecb8a7af1cd68c29820a40de973:
#   lib/src/regist.c, lib/src/rpcrypt.c (registration request, key tables, AES-CFB with HMAC IV)
#   gui/src/host.cpp, gui/src/settings.cpp (how a registered host is stored)
#   gui/include/psnaccountid.h, gui/src/psnaccountid.cpp (PSN account id through OAuth)
# chiaki-ng is Copyright (C) the Chiaki and chiaki-ng authors (Florian Maerkl, Street Pea and
# contributors) and licensed under the GNU Affero General Public License version 3 only, with
# an exception to link OpenSSL (LICENSES/LicenseRef-AGPL-3.0-only-OpenSSL.txt there). As a
# derived work this file carries the same licence: AGPL-3.0-only. It is kept separate from the
# MIT-licensed Console plugin, which runs it as its own program (see main() at the end).
#
# Needs python-cryptography and the standard library.
"""Link a PlayStation for Remote Play.

    register(host_ip, pin, account_id_b64, ps5=True, timeout=10) -> dict
    save_to_chiaki(result, conf_path)
    chiaki_account_id(conf_path) -> str or None
    login_url() -> str
    account_id_from_redirect(url) -> str

As a program (JSON on stdout, exit code 0 on success, 2 with {"error": code} otherwise):

    psregist.py register HOST PIN [--account-id B64 | --conf FILE] [--ps4] [--save FILE]
    psregist.py account-id --conf FILE
    psregist.py login-url
    psregist.py redirect URL [--save FILE]
"""
import base64
import errno
import hmac
import hashlib
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

REGIST_PORT = 9295
TARGET_PS4_10 = 1000       # PS4 with system software 8.0 or newer
TARGET_PS5_1 = 1000100
CLIENT_TYPE = "dabfa2ec873de5839bee8d3f4c0239c4282c07c25c6077a2931afcf0adc0d34f"
INNER_HEADER_OFFSET = 0x1E0

# What the console answers in RP-Application-Reason
REASON_REGIST_FAILED = 0x80108B09   # "probably invalid PIN"
REASON_INVALID_PSN_ID = 0x80108B02
REASON_IN_USE = 0x80108B10
REASON_CRASH = 0x80108B15
REASON_RP_VERSION = 0x80108B11

PSN_CLIENT_ID = "ba495a24-818c-472b-b12d-ff231c1b5745"
PSN_CLIENT_SECRET = "mvaiZkRsAsI1IBkY"
PSN_REDIRECT = "https://remoteplay.dl.playstation.net/remoteplay/redirect"
PSN_SCOPE = ("psn:clientapp referenceDataService:countryConfig.read "
             "pushNotification:webSocket.desktop.connect sessionManager:remotePlaySession.system.update")
PSN_TOKEN_URL = "https://auth.api.sonyentertainmentnetwork.com/2.0/oauth/token"
PSN_AUTHORIZE_URL = "https://auth.api.sonyentertainmentnetwork.com/2.0/oauth/authorize"


class RegistError(Exception):
    """Linking failed. `reason` is one of:

    wrong_pin         the console refused the registration: the code is wrong or has run out
    wrong_account     the console refused the PSN account id (not the account logged in there)
    not_in_link_mode  the console answers, but its "Link Device" screen with the code is not open
    timeout           no answer at all: console off or in rest mode, wrong address, other network
    network           a connection broke or the answer made no sense
    unsupported       this console or system software is not supported (or bad arguments)
    """

    def __init__(self, reason, detail=""):
        super().__init__("%s: %s" % (reason, detail) if detail else reason)
        self.reason = reason
        self.detail = detail


# ---------------------------------------------------------------------------------------------
# rpcrypt: the registration keys (lib/src/rpcrypt.c)

PS4_KEYS_0 = bytes.fromhex(
    "bece5df0c17db5d0cb30135daa5623fbc4bcf18f3857fbd4d43f2638b5ceed6a21bc38d01e68cc7b45d1be421a08aa16"
    "fdb0c0f4da35e912fd21074834c1fc9f8cb6cb5db29c84e01afaa0c7eb3a93b3b3f115af13bd21abea5b80506b311d7c"
    "1d40ba3c560ee7943a5ba14080740aad28cf47df42a669e95ebbc0c00eb2c58aee0803d284e591001d460655099d399f"
    "d8e7fdad9e9397c5eae7a310a7f2a2937f0704b4eebbbf88239c6ea762b14b671eb83b1f64935a99ecdafd0c6ab7fee4"
    "12763265b84123d117099c242d5c9d1279dea1ce69aca4bc392f573884612d2ae804f8d59d0bff7e560cec870a1eabdf"
    "938113eecf32025abfb017b7bab57ff0017be1cb397e606da4756e299245a64f7400867873befd3ee0d10c6c0b490983"
    "6c858a1dcb16ce817c49c92c6361dee23f98b273f09aec7b7cf1c9e17fa5198b4be838a4347df428fe0d4d11570c95f1"
    "afd73480f4eb9b50e66a5deace0c854ec55b9344c4249880fcf7729c310bee8967b3a2694fb3795a140270ed50137500"
    "6af3c6051a003334f5ac9e04dbc200b01bc4f3979d7fbeb8238d99e7cb74374c57ecd26949467574af5140a4117bb32f"
    "51dae2ef3373121825390309ca49dc8ef194d780179e8746c10478d1e53d2588ec723a284168146e10e4c9577590fe22"
    "1a638ef4b88d1a36fdb6cb72c297529f91721b7557903bfd5a938cdbfca303df"
)

PS5_KEYS_0 = bytes.fromhex(
    "24d8c2694c677871ee31bd2b83b21d61c9a78eed9ad36a6b5cc83579a724e21706602edff4db271055d9ea164e900cbf"
    "406f54a531702d5d1e27df3740ba9d5dffe1057080d4b7c2967f2f42eb5a08dec1b55215f6b5f2d969a5c7c47f4664a4"
    "fd4698a7e12a8e6faf654228b9c26f3ee3e44ee45b9d6010b85ab07d040c4c2478bdb8badb8fe3a0756d28c2335b3283"
    "dd51b0a58d0966e45cb8700be68214b6d2b0c2e055f384ad9d3af877f59d9aa97df1451b9b5525d8c1ff03a5480b1b19"
    "0cbde0cd48f32c9919d6b8bbd635436f71e3ef3e97b8e940a847e0e001169da7e5944b1dd280a27ff29810380db856c3"
    "7a4b4c85ec2f2389afd5ba9aadb0619c51b46d024926a43484203530230a4714321a960ee80f9696d4ba683a671574e0"
    "d6604c685073142f1159acc832d1db4c8a94753361d1d4fdaa6a6168d8ae314fb8077b270ff90bb0c264b372ea8b8740"
    "09b482b4ad76f936056089c820eba5f1510b27a7f0768496ebb12ec28528bc4834d4018d5b2554e0c44fa0fa998d6d7a"
    "64b1a95da4f9f522eb9af4a87a784b7fe28b0450437d262d1998386a4f2d30152e4fcdb9ce9e8d12c9fe338b84ce5b40"
    "e37f726d6c8a6a9e54f1e3645d6e7fac1ae7f7fa0022ed2b23fa58c5eb44925dccaa829f23fba6c9652ae07912652c34"
    "c52316c9cc0530f3960b90671aa7694c3e43249d4e68bd8b756e9d076f1a6aba"
)

PS4_KEYS_1 = bytes.fromhex(
    "c848c2b408eb88f75f4a092d591f09cd1c18f47a284a966db3597153757e825057e459b3f4496940eb17c99f179771ae"
    "c9607ff82e0894e843eada6be51959331f89ae47577b1c66feff95bf556bd59327eaa62467399fd30caa2642e7664dd8"
    "1875fe440346ee3ef83cb7859703070692ff5917270b21f7057f69900e3891c6672348ba088e57dd91d040471c5bbfc8"
    "063f96a0dc00e59af53b908066bb0f9330072b5645a09ab1b0720ce4dd70dd7c5abfd4e80dca37e50efd12ee799a5ea7"
    "1e31af1f4652caf342003df2897c1c7760b74a8076474b3fb6912f9cc2f1ad4429cb328c0a8d057546a1f8da1aa720de"
    "3259fe70b587f392fdb4dff4a6e37d983be1ba18db61d1c2a6ee0825fa868a7bfebc02bd225f2530515d28365a298e52"
    "eb4914287f0ac46925856bec333357ab5013cfe7737823064d1fbb3811b16e6c6fcd4b0e428580bba83968c95bbb4658"
    "868857885eea7c37dffd023945892ef2e4f008c0b6eb9c6e7a81a32646fee1703c3e117a32ce45027d32cd080706a3a8"
    "f734feee06b014d66b2d2e01af7711ec1f3138179cd0e0c54da4d6adb9e6e1e3e29e44919a5e26caccda4dd7786a75a6"
    "19adcc62c7b60d14b1beebcb10cfa9eee24208358a5cbcf149fe647803490c85f0e47726d25ef5c13b3d2dcccf2aaced"
    "8852746dbfb2b9f758511c50f63df2c4470a213047812de4750d8f2d22b06327"
)

PS5_KEYS_1 = bytes.fromhex(
    "794d7830fe10524ca8905b9a7e5fd3e113e0f10fa3e7bb457fdc8ed5f1045c7851eff8655903398437ae59df23b66034"
    "e64be2f54c13c6daf9fdb36584d645ec2c00f2eddccb936e6146e5d60194ee78850e685eb55bcdd36341fc81431c6f7c"
    "bae8bd8631d5707fb54a903e84e171e00299f471e702ed36afde56c290e0aec2f9af53c6d862163227fb6e9b48c6eaff"
    "6f780222982c1fbfb08ea939bcdf17ded70ee17a010ec387fcaae46b0f5b0af118198ae52c369b403099249448d747b2"
    "af6b8c409e4d6d3407c1262fbb14f7bc3652bd84fe4a9af48adb3489aaf10d940b92f41ce46c792d6ec0190ad5559414"
    "0513c26223b3d426c444567acd1cead474b936409f08fb4962059298ad1d9f8a768bd40f214076b61691459366cc12ea"
    "4df409e2ac33d06f4351073ed7952c1e1f0c24b30e3aef95f5eb77dd20f23598f2aea966e613ef5d3a2d66ede21ee932"
    "4a40bf37c67029d98ca1614a293dc7559c949ec911451028a727d1d3d08479c7a9b0f6af458c3cd4df3bf70da24f1397"
    "7827f048c0a5ab830105d012d71e123a4e9877aebab14eb53b59ca6da51180919c0769595a53707c9597116d668da3bd"
    "bb2db0bf9b10cbc70f5b7e67e2b04bba1012b9bc97fd48e48ac10fa1309d5620241a7d5ba0b4be9d384fb456a84d137c"
    "44e88497eb782c5285e4a2f6f3d9719eeeb81147fba91bc740c6e1196d50a12a"
)

HMAC_KEY_PS5 = bytes.fromhex("464687b349ca8ce859c5270f5d7a69d6")
HMAC_KEY_PS4 = bytes.fromhex("20d66f5904ea7c14e557ffc52e488ac8")
HMAC_KEY_PS4_PRE10 = bytes.fromhex("ac078883c83a1fe811463af39ee3e377")
REGIST_AES_KEY_PS4_PRE10 = bytes.fromhex("3f1cc4b6dcbb3ecc50baedef9734c7c9")
ECHO_B = bytes.fromhex("e1ec9c3addbd0885fc0e1d789032c004")


def _is_ps5(target):
    return target >= 1000000


class RPCrypt:
    """Key (`bright`) and IV seed (`ambassador`) of one registration."""

    def __init__(self, target, bright, ambassador):
        self.target, self.bright, self.ambassador = target, bytes(bright), bytes(ambassador)

    @classmethod
    def for_regist(cls, target, ambassador, key_0_off, pin):
        """chiaki_rpcrypt_init_regist: the key comes from a table column, mixed with the PIN."""
        if target < TARGET_PS4_10 or not 0 <= key_0_off < 0x20 or len(ambassador) != 16:
            raise RegistError("unsupported", "bad registration parameters")
        keys_0 = PS5_KEYS_0 if _is_ps5(target) else PS4_KEYS_0
        bright = bytearray(keys_0[i * 0x20 + key_0_off] for i in range(16))
        bright[0xC] ^= (pin >> 24) & 0xFF
        bright[0xD] ^= (pin >> 16) & 0xFF
        bright[0xE] ^= (pin >> 8) & 0xFF
        bright[0xF] ^= pin & 0xFF
        return cls(target, bright, ambassador)

    @classmethod
    def for_regist_ps4_pre10(cls, ambassador, pin):
        """chiaki_rpcrypt_init_regist_ps4_pre10 (PS4 below 8.0; only used by the tests here)."""
        bright = bytearray(REGIST_AES_KEY_PS4_PRE10)
        bright[0] ^= (pin >> 24) & 0xFF
        bright[1] ^= (pin >> 16) & 0xFF
        bright[2] ^= (pin >> 8) & 0xFF
        bright[3] ^= pin & 0xFF
        return cls(900, bright, ambassador)

    def _hmac_key(self):
        if self.target == TARGET_PS5_1:
            return HMAC_KEY_PS5
        if self.target in (800, 900):
            return HMAC_KEY_PS4_PRE10
        return HMAC_KEY_PS4

    def iv(self, counter=0):
        """chiaki_rpcrypt_generate_iv: HMAC-SHA256 over ambassador and the counter, first 16 bytes."""
        return hmac.new(self._hmac_key(), self.ambassador + counter.to_bytes(8, "big"), hashlib.sha256).digest()[:16]

    def _cipher(self, counter):
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
        try:  # newer python-cryptography keeps CFB with the old modes
            from cryptography.hazmat.decrepit.ciphers.modes import CFB
        except ImportError:
            from cryptography.hazmat.primitives.ciphers.modes import CFB
        return Cipher(algorithms.AES(self.bright), CFB(self.iv(counter)))

    def encrypt(self, data, counter=0):
        enc = self._cipher(counter).encryptor()
        return enc.update(bytes(data)) + enc.finalize()

    def decrypt(self, data, counter=0):
        dec = self._cipher(counter).decryptor()
        return dec.update(bytes(data)) + dec.finalize()


def aeropause(target, key_1_off, ambassador):
    """chiaki_rpcrypt_aeropause: the ambassador, scrambled with a second table column."""
    if target < TARGET_PS4_10:
        raise RegistError("unsupported", "PS4 system software below 8.0")
    keys_1 = PS5_KEYS_1 if _is_ps5(target) else PS4_KEYS_1
    wurzelbert = (-0x2D if _is_ps5(target) else 0x29) & 0xFF
    return bytes(((ambassador[i] ^ keys_1[i * 0x20 + key_1_off]) + wurzelbert + i) & 0xFF for i in range(16))


def aeropause_ps4_pre10(ambassador):
    return bytes((((ambassador[i] - i - 0x29) & 0xFF) ^ ECHO_B[i]) for i in range(16))


# ---------------------------------------------------------------------------------------------
# The registration request (lib/src/regist.c)

def request_payload(target, ambassador, pin, account_id=None, online_id=None, filler=None):
    """chiaki_regist_request_payload_format. Returns (payload bytes, RPCrypt).

    0x1e0 bytes of filler (chiaki-ng sends the letter A) with the scrambled ambassador at two
    places, followed by the encrypted inner header with the client type and the account id.
    """
    buf = bytearray(filler if filler is not None else b"A" * INNER_HEADER_OFFSET)
    if len(buf) != INNER_HEADER_OFFSET:
        raise ValueError("filler must be 0x1e0 bytes")
    if target < TARGET_PS4_10:
        crypt = RPCrypt.for_regist_ps4_pre10(ambassador, pin)
        buf[0x11C:0x12C] = aeropause_ps4_pre10(ambassador)
        if online_id is None:
            raise RegistError("unsupported", "PS4 system software below 8.0 needs the online id")
        inner = "Client-Type: Windows\r\nNp-Online-Id: %s\r\n" % online_id
    else:
        key_0_off = buf[0x18D] & 0x1F
        key_1_off = buf[0] >> 3
        crypt = RPCrypt.for_regist(target, ambassador, key_0_off, pin)
        aero = aeropause(target, key_1_off, ambassador)
        buf[0xC7:0xCF] = aero[8:16]
        buf[0x191:0x199] = aero[0:8]
        if account_id is None or len(account_id) != 8:
            raise RegistError("unsupported", "the PSN account id must be 8 bytes")
        inner = "Client-Type: %s\r\nNp-AccountId: %s\r\n" % (CLIENT_TYPE, base64.b64encode(account_id).decode())
    return bytes(buf) + crypt.encrypt(inner.encode()), crypt


def request_header(target, payload_size, local_addr="10.0.2.15"):
    """request_header_format. The doubled " HTTP/1.1" is what chiaki-ng sends."""
    path = "/sie/ps5/rp/sess/rgst" if _is_ps5(target) else "/sie/ps4/rp/sess/rgst" if target >= TARGET_PS4_10 else "/sce/rp/regist"
    head = ("POST %s HTTP/1.1\r\n HTTP/1.1\r\n"
            "HOST: %s\r\n"
            "User-Agent: remoteplay Windows\r\n"
            "Connection: close\r\n"
            "Content-Length: %d\r\n") % (path, local_addr, payload_size)
    version = {800: "8.0", 900: "9.0", TARGET_PS4_10: "10.0", TARGET_PS5_1: "1.0"}.get(target)
    if target >= 900 and version:
        head += "RP-Version: %s\r\n" % version
    return (head + "\r\n").encode()


def parse_response_payload(text, target):
    """regist_parse_response_payload: the decrypted answer is a list of "Key: value" lines."""
    ps5 = _is_ps5(target)
    name = "PS5" if ps5 else "PS4"
    host = {"target": target, "ap_ssid": "", "ap_bssid": "", "ap_key": "", "ap_name": "", "server_nickname": "",
            "server_mac": None, "rp_regist_key": None, "rp_key_type": 0, "rp_key": None, "console_pin": "0"}
    for line in text.split("\r\n"):
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key, value = key.strip(), value.strip().rstrip("\x00")
        try:
            if key == "AP-Ssid":
                host["ap_ssid"] = value
            elif key == "AP-Bssid":
                host["ap_bssid"] = value
            elif key == "AP-Key":
                host["ap_key"] = value
            elif key == "AP-Name":
                host["ap_name"] = value
            elif key == name + "-Nickname":
                host["server_nickname"] = value
            elif key == name + "-RegistKey":
                raw = bytes.fromhex(value)
                if len(raw) <= 16:
                    host["rp_regist_key"] = raw.ljust(16, b"\x00")  # chiaki-ng keeps it in a 16 byte field
            elif key == "RP-KeyType":
                host["rp_key_type"] = int(value, 0)
            elif key == "RP-Key":
                raw = bytes.fromhex(value)
                if len(raw) == 16:
                    host["rp_key"] = raw
            elif key == name + "-Mac":
                raw = bytes.fromhex(value)
                if len(raw) == 6:
                    host["server_mac"] = raw
        except ValueError:
            continue
    missing = [k for k in ("rp_regist_key", "rp_key", "server_mac") if host[k] is None]
    if missing:
        raise RegistError("network", "the console's answer lacks " + ", ".join(missing))
    return host


def _left(deadline):
    return max(0.05, deadline - time.monotonic())


def _search(host_ip, target, deadline, port):
    """regist_search: ask over UDP whether the console is waiting for a registration."""
    family = socket.AF_INET6 if ":" in host_ip else socket.AF_INET
    ask, answer = (b"SRC3\x00", b"RES3") if _is_ps5(target) else (b"SRC2\x00", b"RES2")
    try:
        sock = socket.socket(family, socket.SOCK_DGRAM)
    except OSError as exc:
        raise RegistError("network", str(exc))
    with sock:
        try:
            sock.connect((host_ip, port))
            sock.send(ask)
        except OSError as exc:
            raise RegistError("network", "cannot reach %s: %s" % (host_ip, exc))
        stop = min(deadline, time.monotonic() + 3.0)
        while True:
            left = stop - time.monotonic()
            if left <= 0:
                raise RegistError("timeout", "no answer from %s (off, in rest mode, or not this address)" % host_ip)
            sock.settimeout(left)
            try:
                data = sock.recv(0x100)
            except socket.timeout:
                continue
            except ConnectionRefusedError:
                # the console is up but nothing listens on the registration port
                raise RegistError("not_in_link_mode", "open Settings, System, Remote Play, Link Device on the console and keep the code on screen")
            except OSError as exc:
                if exc.errno in (errno.EHOSTUNREACH, errno.ENETUNREACH, errno.EHOSTDOWN):
                    raise RegistError("timeout", "cannot reach %s: %s" % (host_ip, exc))
                raise RegistError("network", str(exc))
            if data.startswith(answer):
                return


def _read_http(sock, deadline):
    """Status code, headers (dict) and body of the console's answer."""
    buf = b""
    while b"\r\n\r\n" not in buf:
        if len(buf) > 1500:
            raise RegistError("network", "answer header too long")
        sock.settimeout(_left(deadline))
        try:
            chunk = sock.recv(1500)
        except socket.timeout:
            raise RegistError("timeout", "the console did not answer the registration")
        except OSError as exc:
            raise RegistError("network", str(exc))
        if not chunk:
            raise RegistError("network", "the console closed the connection")
        buf += chunk
    head, _, body = buf.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    match = re.match(r"HTTP/\d\.\d\s+(\d+)", lines[0])
    if not match:
        raise RegistError("network", "not an HTTP answer")
    headers = {}
    for line in lines[1:]:
        key, sep, value = line.partition(":")
        if sep:
            headers[key.strip()] = value.strip()
    code = int(match.group(1))
    if code != 200:
        return code, headers, b""
    try:
        size = int(headers.get("Content-Length", "0"), 0)
    except ValueError:
        size = 0
    if not size:
        raise RegistError("network", "answer without Content-Length")
    if size > 1500:
        raise RegistError("network", "answer too big")
    while len(body) < size:
        sock.settimeout(_left(deadline))
        try:
            chunk = sock.recv(size - len(body))
        except socket.timeout:
            raise RegistError("timeout", "the console's answer stopped half way")
        except OSError as exc:
            raise RegistError("network", str(exc))
        if not chunk:
            raise RegistError("network", "the console closed the connection")
        body += chunk
    return code, headers, body[:size]


def register(host_ip, pin, account_id_b64, ps5=True, timeout=10, port=REGIST_PORT):
    """Register with the console at host_ip, which must show its "Link Device" code.

    pin: the 8 digits from the console (str or int). account_id_b64: the 8 byte PSN account id
    in base64, as chiaki-ng stores it. Returns what chiaki-ng stores for a registered host:
    target, ap_ssid, ap_bssid, ap_key, ap_name, server_nickname, server_mac (6 bytes),
    rp_regist_key (16 bytes), rp_key_type, rp_key (16 bytes), console_pin. Raises RegistError.
    """
    target = TARGET_PS5_1 if ps5 else TARGET_PS4_10
    digits = re.sub(r"\s", "", str(pin))
    if not digits.isdigit() or len(digits) > 9:
        raise RegistError("wrong_pin", "the code is 8 digits")
    try:
        account_id = base64.b64decode(account_id_b64 or "", validate=True)
    except (ValueError, TypeError):
        account_id = b""
    if len(account_id) != 8:
        raise RegistError("unsupported", "the PSN account id must be 8 bytes in base64")

    deadline = time.monotonic() + timeout
    ambassador = os.urandom(16)
    payload, crypt = request_payload(target, ambassador, int(digits), account_id=account_id)
    header = request_header(target, len(payload))

    _search(host_ip, target, deadline, port)
    time.sleep(0.1)  # "PS4 doesn't accept requests immediately"

    try:
        sock = socket.create_connection((host_ip, port), timeout=min(3.0, _left(deadline)))
    except socket.timeout:
        raise RegistError("timeout", "the console did not accept the connection")
    except ConnectionRefusedError:
        raise RegistError("not_in_link_mode", "the console no longer waits for a registration")
    except OSError as exc:
        raise RegistError("network", str(exc))
    with sock:
        try:
            sock.settimeout(_left(deadline))
            sock.sendall(header)
            sock.sendall(payload)
        except socket.timeout:
            raise RegistError("timeout", "could not send the registration")
        except OSError as exc:
            raise RegistError("network", str(exc))
        code, headers, body = _read_http(sock, deadline)

    if code != 200:
        try:
            reason = int(headers.get("RP-Application-Reason", "0"), 16)
        except ValueError:
            reason = 0
        detail = "HTTP %d, reason %#x" % (code, reason)
        if reason == REASON_REGIST_FAILED:
            raise RegistError("wrong_pin", detail)
        if reason == REASON_INVALID_PSN_ID:
            raise RegistError("wrong_account", detail)
        if reason == REASON_RP_VERSION:
            raise RegistError("unsupported", detail)
        raise RegistError("network", detail)
    text = crypt.decrypt(body).decode("utf-8", "replace")
    return parse_response_payload(text, target)


# ---------------------------------------------------------------------------------------------
# QSettings ini files, as far as chiaki-ng's Chiaki.conf needs them

def ini_escape(text, high=False):
    """A value as QSettings (Qt 6) writes it into an ini file. Control characters become escapes;
    text above ASCII stays as it is (the file is UTF-8), but in a byte array (high=True) every
    byte from 0x7f up is escaped too. Values with ; , = or outer spaces are quoted."""
    out, quotes, escape_hex = [], False, False
    for ch in text:
        code = ord(ch)
        if ch in ";,=":
            quotes = True
        if escape_hex and ch in "0123456789abcdefABCDEF":
            out.append("\\x%x" % code)   # or it would read as part of the \x number before it
            continue
        escape_hex = False
        if ch == "\0":
            out.append("\\0"); escape_hex = True
        elif ch == "\a":
            out.append("\\a")
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\f":
            out.append("\\f")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\v":
            out.append("\\v")
        elif ch in '"\\':
            out.append("\\" + ch)
        elif code <= 0x1F or (high and code >= 0x7F):
            out.append("\\x%x" % code); escape_hex = True
        else:
            out.append(ch)
    result = "".join(out)
    if quotes or (result and (result[0] == " " or result[-1] == " ")):
        result = '"' + result + '"'
    return result


def ini_value(value):
    """A Python value as the text right of the "=" (QSettingsPrivate::variantToString)."""
    if isinstance(value, (bytes, bytearray)):
        return ini_escape("@ByteArray(" + bytes(value).decode("latin-1") + ")", high=True)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    if "\0" in text:
        text = "@String(" + text + ")"
    elif text.startswith("@"):
        text = "@" + text
    return ini_escape(text)


def ini_unescape(raw):
    """The reverse of ini_escape for one value (iniUnescapedStringList, without lists)."""
    out, i, n, quoted = [], 0, len(raw), False
    simple = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v", '"': '"', "?": "?", "'": "'", "\\": "\\"}
    while i < n:
        ch = raw[i]
        if ch == '"':
            quoted = not quoted; i += 1
        elif ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt == "x":
                j = i + 2
                while j < n and raw[j] in "0123456789abcdefABCDEF":
                    j += 1
                out.append(chr(int(raw[i + 2:j] or "0", 16) & 0xFFFF)); i = j
            elif nxt in "01234567":
                j = i + 1
                while j < n and raw[j] in "01234567":
                    j += 1
                out.append(chr(int(raw[i + 1:j], 8) & 0xFFFF)); i = j
            elif nxt in simple:
                out.append(simple[nxt]); i += 2
            else:
                i += 1  # an unknown escape: QSettings drops the backslash
        else:
            out.append(ch); i += 1
    return "".join(out)


def ini_parse_value(raw):
    """bytes for @ByteArray(...), str otherwise (numbers and booleans stay text, as in QSettings)."""
    text = ini_unescape(raw.strip())
    if text.startswith("@ByteArray(") and text.endswith(")"):
        return text[len("@ByteArray("):-1].encode("latin-1")
    if text.startswith("@String(") and text.endswith(")"):
        return text[len("@String("):-1]
    if text.startswith("@@"):
        return text[1:]
    return text


def _sections(text):
    """[(name or None, [lines])] in file order; the lines keep their exact text."""
    sections, current = [], [None, []]
    for line in text.split("\n"):
        match = re.match(r"^\[(.*)\]\s*$", line)
        if match:
            sections.append(current)
            current = [match.group(1), []]
        else:
            current[1].append(line)
    sections.append(current)
    return sections


def read_ini(conf_path):
    """{section: {key: raw value text}} of a QSettings ini file ({} if it does not exist)."""
    try:
        with open(conf_path, encoding="utf-8", newline="") as handle:
            text = handle.read()
    except FileNotFoundError:
        return {}
    data = {}
    for name, lines in _sections(text.replace("\r\n", "\n")):
        if name is None:
            continue
        keys = data.setdefault(name, {})
        for line in lines:
            key, sep, value = line.partition("=")
            if sep and key.strip() and not key.lstrip().startswith(";"):
                keys[key.strip()] = value
    return data


HOST_KEYS = ("ap_bssid", "ap_key", "ap_name", "ap_ssid", "console_pin", "rp_key", "rp_key_type", "rp_regist_key",
             "server_mac", "server_nickname", "target")


def read_registered_hosts(conf_path):
    """The [registered_hosts] array of a Chiaki.conf as a list of dicts (bytes for the keys and the MAC)."""
    section = read_ini(conf_path).get("registered_hosts", {})
    try:
        size = int(ini_parse_value(section.get("size", "0")))
    except ValueError:
        size = 0
    hosts = []
    for index in range(1, size + 1):
        prefix = "%d\\" % index
        host = {key[len(prefix):]: ini_parse_value(value) for key, value in section.items() if key.startswith(prefix)}
        for key in ("target", "rp_key_type"):
            if key in host:
                try:
                    host[key] = int(host[key])
                except ValueError:
                    pass
        hosts.append(host)
    return hosts


def _check_host(result):
    host = {key: result.get(key) for key in HOST_KEYS}
    for key, size in (("server_mac", 6), ("rp_regist_key", 16), ("rp_key", 16)):
        if not isinstance(host[key], (bytes, bytearray)) or len(host[key]) != size:
            raise ValueError("%s must be %d bytes" % (key, size))
    for key in ("ap_bssid", "ap_key", "ap_name", "ap_ssid", "server_nickname"):
        host[key] = host[key] or ""
    host["console_pin"] = str(host["console_pin"] if host["console_pin"] is not None else "0")
    host["target"] = int(host["target"])
    host["rp_key_type"] = int(host["rp_key_type"] or 0)
    return host


def save_to_chiaki(result, conf_path, backup=True):
    """Add the registered host to chiaki-ng's Chiaki.conf, or replace the one with the same MAC.

    Only the [registered_hosts] section is rewritten (as QSettings writes an array: "N\\key"
    lines in key order, then "size"); every other line of the file stays byte for byte. The file
    is replaced in one step, and a copy of the old one is kept next to it (Chiaki.conf.bak-psregist).
    Do this while chiaki-ng is not running: it writes its own view of the file when it quits.
    """
    new = _check_host(result)
    try:
        with open(conf_path, encoding="utf-8", newline="") as handle:
            text = handle.read()
    except FileNotFoundError:
        text = ""
    newline = "\r\n" if "\r\n" in text else "\n"
    sections = _sections(text.replace("\r\n", "\n"))

    # the entries already there, with their exact text
    entries, size = {}, 0
    for name, lines in sections:
        if name != "registered_hosts":
            continue
        for line in lines:
            key, sep, value = line.partition("=")
            match = re.match(r"^(\d+)\\(.+)$", key.strip())
            if sep and match:
                entries.setdefault(int(match.group(1)), {})[match.group(2)] = value
            elif sep and key.strip() == "size":
                try:
                    size = int(value.strip())
                except ValueError:
                    size = 0
    kept = []
    for index in sorted(entries):
        if index > size:
            continue
        if ini_parse_value(entries[index].get("server_mac", "")) == bytes(new["server_mac"]):
            continue  # replaced
        kept.append(entries[index])
    kept.append({key: ini_value(new[key]) for key in HOST_KEYS})

    block = []
    for index, entry in enumerate(kept, 1):
        for key in sorted(entry):
            block.append("%d\\%s=%s" % (index, key, entry[key]))
    block.append("size=%d" % len(kept))

    out, placed = [], False
    for name, lines in sections:
        if name == "registered_hosts":
            if placed:
                continue  # a second section of that name: merged into the first
            trailing = []
            while lines and lines[-1] == "":
                trailing.append(lines.pop())
            out.append("[registered_hosts]")
            out.extend(block)
            out.extend(trailing if trailing else [])
            placed = True
        else:
            if name is not None:
                out.append("[%s]" % name)
            out.extend(lines)
    if not placed:
        # a new section: where QSettings would put it (General first, then by name)
        rebuilt, done = [], False
        for name, lines in sections:
            if not done and name is not None and name != "General" and name > "registered_hosts":
                rebuilt.append(("registered_hosts", block + [""]))
                done = True
            rebuilt.append((name, lines))
        if not done:
            last_name, last_lines = rebuilt[-1]
            while last_lines and last_lines[-1] == "":
                last_lines.pop()
            if last_name is not None or last_lines:
                last_lines.append("")
            rebuilt.append(("registered_hosts", block + [""]))
        out = []
        for name, lines in rebuilt:
            if name is not None:
                out.append("[%s]" % name)
            out.extend(lines)
    data = newline.join(out)
    if not data.endswith(newline):
        data += newline

    # The file holds Remote Play keys and the account id: the copy and the new file are for the
    # user only (0600), whatever mode chiaki-ng or the umask gave the old one.
    if backup and text:
        _write_private(conf_path + ".bak-psregist", text.encode("utf-8"))
    _write_private(conf_path, data.encode("utf-8"))
    return len(kept)


def set_chiaki_value(conf_path, section, key, value):
    """Set one key of one section (for psn_account_id), leaving every other line as it is."""
    try:
        with open(conf_path, encoding="utf-8", newline="") as handle:
            text = handle.read()
    except FileNotFoundError:
        text = ""
    newline = "\r\n" if "\r\n" in text else "\n"
    sections = _sections(text.replace("\r\n", "\n"))
    line_new = "%s=%s" % (key, ini_value(value))
    for name, lines in sections:
        if name != section:
            continue
        for i, line in enumerate(lines):
            if line.partition("=")[0].strip() == key and "=" in line:
                lines[i] = line_new
                break
        else:
            at = len(lines)
            while at and lines[at - 1] == "":
                at -= 1
            lines.insert(at, line_new)
        break
    else:
        last = sections[-1][1]
        while last and last[-1] == "":
            last.pop()
        if sections[-1][0] is not None or last:
            last.append("")
        sections.append([section, [line_new, ""]])
    out = []
    for name, lines in sections:
        if name is not None:
            out.append("[%s]" % name)
        out.extend(lines)
    data = newline.join(out)
    if not data.endswith(newline):
        data += newline
    _write_private(conf_path, data.encode("utf-8"))


def chiaki_account_id(conf_path):
    """The PSN account id chiaki-ng stored (settings/psn_account_id, base64 of 8 bytes), or None."""
    raw = read_ini(conf_path).get("settings", {}).get("psn_account_id")
    if raw is None:
        return None
    value = ini_parse_value(raw).strip()
    try:
        if len(base64.b64decode(value, validate=True)) != 8:
            return None
    except ValueError:
        return None
    return value


# ---------------------------------------------------------------------------------------------
# The PSN account id through Sony's login page (gui/src/psnaccountid.cpp)

def login_url():
    """Open this in a browser. After the login the browser lands on a page of
    remoteplay.dl.playstation.net/remoteplay/redirect with ?code=... in its address (the page
    itself only says "redirect"); pass that whole address to account_id_from_redirect()."""
    query = [("service_entity", "urn:service-entity:psn"), ("response_type", "code"), ("client_id", PSN_CLIENT_ID),
             ("redirect_uri", PSN_REDIRECT), ("scope", PSN_SCOPE), ("request_locale", "en_US"), ("ui", "pr"),
             ("service_logo", "ps"), ("layout_type", "popup"), ("smcid", "remoteplay"), ("prompt", "always"),
             ("PlatformPrivacyWs1", "minimal")]
    return PSN_AUTHORIZE_URL + "?" + urllib.parse.urlencode(query, quote_via=urllib.parse.quote, safe=":/")


MAX_JSON_BYTES = 1024 * 1024  # 1 MiB cap on OAuth/token JSON responses


def _http_json(url, data=None, timeout=15, opener=None):
    if not str(url).startswith("https://"):
        raise RegistError("network", "refusing non-HTTPS PSN endpoint")
    auth = base64.b64encode(("%s:%s" % (PSN_CLIENT_ID, PSN_CLIENT_SECRET)).encode()).decode()
    headers = {"Authorization": "Basic " + auth,
               "Content-Type": "application/x-www-form-urlencoded" if data is not None else "application/json"}
    request = urllib.request.Request(url, data=data, headers=headers)
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as response:
            raw = response.read(MAX_JSON_BYTES + 1)
            if len(raw) > MAX_JSON_BYTES:
                raise RegistError("network", "Sony's answer exceeded the size limit")
            return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RegistError("wrong_account", "Sony refused the login code (HTTP %d); codes are valid once and for a short time" % exc.code)
    except (urllib.error.URLError, OSError) as exc:
        raise RegistError("network", str(getattr(exc, "reason", exc)))
    except ValueError:
        raise RegistError("network", "Sony's answer was not JSON")


def redirect_code(url):
    """The code from the redirect address (or the bare code, if only that was pasted)."""
    url = url.strip()
    if "://" not in url and "=" not in url:
        return url or None
    query = urllib.parse.urlparse(url).query or url.partition("?")[2] or url
    return (urllib.parse.parse_qs(query).get("code") or [None])[0]


def exchange_redirect(url, timeout=15, opener=None):
    """{"account_id", "access_token", "refresh_token", "expires_in"} for the redirect address."""
    code = redirect_code(url)
    if not code:
        raise RegistError("unsupported", "no code in the address; paste the whole address of the redirect page")
    body = ("grant_type=authorization_code&code=%s&scope=%s&redirect_uri=%s&"
            % (urllib.parse.quote(str(code), safe=""), PSN_SCOPE, PSN_REDIRECT)).encode("utf-8")
    token = _http_json(PSN_TOKEN_URL, data=body, timeout=timeout, opener=opener)
    access = token.get("access_token")
    if not access:
        raise RegistError("wrong_account", "Sony sent no access token")
    info = _http_json("%s/%s" % (PSN_TOKEN_URL, urllib.parse.quote(str(access), safe="")), timeout=timeout, opener=opener)
    try:
        user_id = int(info["user_id"])
    except (KeyError, ValueError, TypeError):
        raise RegistError("network", "Sony's answer has no user id")
    account_id = base64.b64encode(user_id.to_bytes(8, "little")).decode()
    return {"account_id": account_id, "access_token": access, "refresh_token": token.get("refresh_token", ""),
            "expires_in": token.get("expires_in", 0)}


def account_id_from_redirect(url, timeout=15, opener=None):
    """The PSN account id (8 bytes, base64) for the address the browser landed on after the login."""
    return exchange_redirect(url, timeout=timeout, opener=opener)["account_id"]


# ---------------------------------------------------------------------------------------------

def _jsonable(host):
    return {key: (value.hex() if isinstance(value, (bytes, bytearray)) else value) for key, value in host.items()}


def _write_private(path, data):
    """Replace path in one step with a file only the user can read or write (0600).

    The new content goes to a fresh temporary file next to it, created 0600 with O_EXCL (never
    an existing file or a symlink), so neither the umask nor the old file's mode can make it
    readable by others, not even for a moment."""
    import tempfile
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix="." + os.path.basename(path) + ".", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_secret(label):
    """A secret (a code, an address with a sign-in code) from stdin, never from the command
    line: other accounts on the computer can read every process's arguments."""
    if sys.stdin is None:
        return ""
    if sys.stdin.isatty():
        import getpass
        return getpass.getpass(label + ": ").strip()
    return sys.stdin.readline().strip()


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Link a PlayStation for Remote Play (JSON on stdout).")
    sub = parser.add_subparsers(dest="command", required=True)
    reg = sub.add_parser("register")
    reg.add_argument("host")   # the code the console shows is read from stdin
    reg.add_argument("--account-id"); reg.add_argument("--conf", help="take the account id from this Chiaki.conf")
    reg.add_argument("--ps4", action="store_true"); reg.add_argument("--timeout", type=float, default=10)
    reg.add_argument("--save", help="Chiaki.conf to store the result in")
    acc = sub.add_parser("account-id"); acc.add_argument("--conf", required=True)
    sub.add_parser("login-url")
    red = sub.add_parser("redirect"); red.add_argument("--save", help="Chiaki.conf to store the account id in")
    args = parser.parse_args(argv)
    try:
        if args.command == "register":
            account = args.account_id or (chiaki_account_id(args.conf) if args.conf else None)
            if not account:
                raise RegistError("unsupported", "no PSN account id")
            pin = _read_secret("Code shown on the console")
            host = register(args.host, pin, account, ps5=not args.ps4, timeout=args.timeout)
            if args.save:
                save_to_chiaki(host, args.save)
            # the keys are secrets: only what a caller needs is printed
            print(json.dumps({"ok": True, "server_nickname": host["server_nickname"], "server_mac": host["server_mac"].hex(),
                              "target": host["target"], "saved": bool(args.save)}))
        elif args.command == "account-id":
            print(json.dumps({"ok": True, "account_id": chiaki_account_id(args.conf)}))
        elif args.command == "login-url":
            print(json.dumps({"ok": True, "url": login_url()}))
        elif args.command == "redirect":
            account = account_id_from_redirect(_read_secret("Address the sign-in ended on"))
            if args.save:
                set_chiaki_value(args.save, "settings", "psn_account_id", account)
            print(json.dumps({"ok": True, "account_id": account, "saved": bool(args.save)}))
    except RegistError as exc:
        print(json.dumps({"ok": False, "error": exc.reason, "detail": exc.detail}))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
