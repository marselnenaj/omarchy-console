"""Regression tests for setup pinning, bounded HTTPS downloads, PIN scrubbing and QML safety."""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, os.path.join(ROOT, "agpl"))

from consolecap import remote
import psregist


def _git(cwd, *args):
    env = dict(os.environ,
               GIT_AUTHOR_NAME="Test",
               GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Test",
               GIT_COMMITTER_EMAIL="test@example.invalid")
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


class FramegenSetupPinningTests(unittest.TestCase):
    script = os.path.join(ROOT, "bin", "console-capture-framegen-setup")

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="console-pin-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _run_bash(self, body, *args):
        return subprocess.run(
            ["bash", "-euo", "pipefail", "-c", f'source "$1"; shift; {body}', "_", self.script, *args],
            capture_output=True,
            text=True,
        )

    def test_fetch_pinned_rejects_non_full_sha(self):
        res = self._run_bash('fetch_pinned "$1" "$2" "$3"', "https://example.invalid/repo.git", "v0.42.0", os.path.join(self.tmp, "out"))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("Not a full commit SHA", res.stderr)

    def test_fetch_pinned_discards_tampered_cache(self):
        upstream = os.path.join(self.tmp, "upstream")
        os.mkdir(upstream)
        _git(upstream, "init", "-q")
        with open(os.path.join(upstream, "hello.txt"), "w", encoding="utf-8") as handle:
            handle.write("pinned\n")
        _git(upstream, "add", "hello.txt")
        _git(upstream, "commit", "-q", "-m", "init")
        sha = _git(upstream, "rev-parse", "HEAD")

        dest = os.path.join(self.tmp, "dest")
        os.makedirs(os.path.join(dest, ".git", "hooks"))
        with open(os.path.join(dest, "planted.txt"), "w", encoding="utf-8") as handle:
            handle.write("tampered\n")
        with open(os.path.join(dest, ".git", "hooks", "post-checkout"), "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\necho PWNED\n")

        res = self._run_bash('fetch_pinned "$1" "$2" "$3"', upstream, sha, dest)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(os.path.exists(os.path.join(dest, "planted.txt")))
        self.assertFalse(os.path.exists(os.path.join(dest, ".git", "hooks", "post-checkout")))
        self.assertEqual(_git(dest, "rev-parse", "HEAD"), sha)

    def test_verify_submodules_passes_exact_and_rejects_dirty_or_wrong_commit(self):
        sub = os.path.join(self.tmp, "sub")
        os.mkdir(sub)
        _git(sub, "init", "-q")
        with open(os.path.join(sub, "a.txt"), "w", encoding="utf-8") as handle:
            handle.write("one\n")
        _git(sub, "add", "a.txt")
        _git(sub, "commit", "-q", "-m", "sub1")

        parent = os.path.join(self.tmp, "parent")
        os.mkdir(parent)
        _git(parent, "init", "-q")
        _git(parent, "-c", "protocol.file.allow=always", "submodule", "add", "-q", sub, "deps/sub")
        _git(parent, "commit", "-q", "-m", "add sub")

        ok = self._run_bash('verify_submodules "$1"', parent)
        self.assertEqual(ok.returncode, 0, ok.stderr)

        # Dirty submodule must fail closed
        with open(os.path.join(parent, "deps", "sub", "extra.txt"), "w", encoding="utf-8") as handle:
            handle.write("dirty\n")
        dirty = self._run_bash('verify_submodules "$1"', parent)
        self.assertNotEqual(dirty.returncode, 0)
        os.remove(os.path.join(parent, "deps", "sub", "extra.txt"))

        # Moved submodule HEAD must fail closed
        with open(os.path.join(parent, "deps", "sub", "a.txt"), "w", encoding="utf-8") as handle:
            handle.write("two\n")
        _git(os.path.join(parent, "deps", "sub"), "commit", "-q", "-am", "sub2")
        moved = self._run_bash('verify_submodules "$1"', parent)
        self.assertNotEqual(moved.returncode, 0)


class BoundedNetworkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="console-net-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_remote_install_rejects_non_https(self):
        orig = dict(remote.APPS["xbox"])
        remote.APPS["xbox"] = dict(orig, url="http://example.invalid/app.AppImage")
        try:
            err = remote.install("xbox")
            self.assertIn("non-HTTPS", err)
        finally:
            remote.APPS["xbox"] = orig

    def test_remote_install_enforces_size_limit_and_cleans_temp_file(self):
        app_dir = os.path.join(self.tmp, "apps")
        run_dir = os.path.join(self.tmp, "run")
        os.makedirs(app_dir)
        os.makedirs(run_dir)

        class _BigResponse(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False

        orig_app_dir = remote.app_dir
        orig_runtime = remote._runtime
        orig_limit = remote.MAX_APP_BYTES
        orig_urlopen = remote.urllib.request.urlopen
        try:
            remote.app_dir = lambda: app_dir
            remote._runtime = lambda: run_dir
            remote.MAX_APP_BYTES = 16
            remote.urllib.request.urlopen = lambda url, timeout=60: _BigResponse(b"x" * 64)
            err = remote.install("xbox")
            self.assertIn("limit", err)
            self.assertEqual(os.listdir(app_dir), [])
        finally:
            remote.app_dir = orig_app_dir
            remote._runtime = orig_runtime
            remote.MAX_APP_BYTES = orig_limit
            remote.urllib.request.urlopen = orig_urlopen

    def test_psregist_rejects_non_https_and_oversized_json(self):
        with self.assertRaises(psregist.RegistError):
            psregist._http_json("http://example.invalid/token")

        class _HugeJson(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False

        huge = b'{"x":"' + (b"a" * (psregist.MAX_JSON_BYTES + 10)) + b'"}'
        with self.assertRaises(psregist.RegistError) as ctx:
            psregist._http_json("https://example.invalid/token", opener=lambda req, timeout=15: _HugeJson(huge))
        self.assertIn("size limit", str(ctx.exception))

    def test_psregist_urlencodes_code_and_token(self):
        seen = []

        class _Resp(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False

        def fake_opener(req, timeout=15):
            seen.append((req.full_url, req.data))
            if len(seen) == 1:
                return _Resp(json.dumps({"access_token": "tok/with?special&chars"}).encode())
            return _Resp(json.dumps({"user_id": "42"}).encode())

        out = psregist.exchange_redirect("https://remoteplay.dl.playstation.net/remoteplay/redirect?code=a%26b%3Dc", opener=fake_opener)
        self.assertEqual(out["access_token"], "tok/with?special&chars")
        self.assertIn(b"code=a%26b%3Dc", seen[0][1])
        self.assertTrue(seen[1][0].endswith("/tok%2Fwith%3Fspecial%26chars"))


class QmlGuidelinesRegressionTests(unittest.TestCase):
    qml_files = ("BarWidget.qml", "Panel.qml", "ConnectionScene.qml", "DeviceDrawing.qml")

    def test_no_unqualified_color_or_bare_duration_or_autotext(self):
        bare_color = re.compile(r"(?<![.\w$])Color\.(?:background|foreground|accent|muted|urgent|warning|bar|popups)\b")
        bare_duration = re.compile(r"\bduration\s*:\s*\d+\b")
        for name in self.qml_files:
            with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
                text = handle.read()
            self.assertIsNone(bare_color.search(text), f"Unqualified Color.* in {name}")
            for lineno, line in enumerate(text.splitlines(), 1):
                if bare_duration.search(line) and "Style.duration" not in line:
                    self.fail(f"Bare animation duration in {name}:{lineno}: {line.strip()}")
                if re.search(r"\bText\s*\{", line):
                    block = "\n".join(text.splitlines()[lineno - 1:lineno + 20])
                    self.assertIn("textFormat: Text.PlainText", block, f"Missing PlainText in {name}:{lineno}")

    def test_panel_scrubs_pin_and_uses_popup_tokens(self):
        with open(os.path.join(ROOT, "Panel.qml"), encoding="utf-8") as handle:
            panel = handle.read()
        self.assertIn("function clearPin()", panel)
        self.assertIn("Commons.Color.popups.text", panel)
        self.assertIsNone(re.search(r"Commons\.Color\.warn\b", panel))
        with open(os.path.join(ROOT, "BarWidget.qml"), encoding="utf-8") as handle:
            bar = handle.read()
        self.assertIn("root.vertical", bar)
        self.assertIn("root.barSize", bar)
        self.assertIn("root.bar.barForeground", bar)
        self.assertIn("LayoutMirroring.enabled", bar)


if __name__ == "__main__":
    unittest.main()
