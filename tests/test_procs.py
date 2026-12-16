"""Processes are found by their program and checked again before every signal (lib/consolecap/procs.py)."""
import os
import signal
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
from consolecap import procs, remote  # noqa: E402


class Procs(unittest.TestCase):
    def test_a_name_in_the_command_line_is_not_enough(self):
        """A shell whose arguments say 'chiaki-ng stream' or 'Greenlight' is not a client."""
        decoy = subprocess.Popen(["sh", "-c", "sleep 30", "chiaki-ng", "stream", "Greenlight"])
        try:
            time.sleep(0.2)
            pids = [p["pid"] for kind in ("ps", "xbox") for p in procs.find(remote.CLIENT_PROGRAMS[kind])]
            self.assertNotIn(decoy.pid, pids)
        finally:
            decoy.kill()
            decoy.wait()

    def test_signal_only_the_same_process(self):
        child = subprocess.Popen(["sleep", "30"])
        try:
            time.sleep(0.1)
            ident = procs.identity(child.pid)
            self.assertEqual(ident["exe"], "sleep")
            self.assertIn(child.pid, [p["pid"] for p in procs.find(["sleep"])])
            other = dict(ident, start=str(int(ident["start"]) + 1))   # as if the PID had been reused
            self.assertFalse(procs.send(other, signal.SIGTERM))
            self.assertIsNone(child.poll())
            self.assertTrue(procs.send(ident, signal.SIGTERM))
            child.wait(timeout=5)
            self.assertFalse(procs.send(ident, signal.SIGTERM))           # gone: nothing is signalled
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()

    def test_group_only_for_a_leader(self):
        child = subprocess.Popen(["sleep", "30"])   # in this test's process group, not its own
        try:
            time.sleep(0.1)
            self.assertFalse(procs.send(procs.identity(child.pid), signal.SIGTERM, group=True))
            self.assertIsNone(child.poll())
        finally:
            child.kill()
            child.wait()


class ChiakiFilePrivate(unittest.TestCase):
    def test_chiaki_conf_is_narrowed_to_the_user(self):
        import tempfile, shutil
        home = tempfile.mkdtemp(prefix="chiaki-test-")
        real = remote._chiaki_conf
        try:
            conf = os.path.join(home, "Chiaki.conf")
            for name in ("Chiaki.conf", "Chiaki.conf.bak-psregist", "other.conf"):
                with open(os.path.join(home, name), "w") as f:
                    f.write("x")
                os.chmod(os.path.join(home, name), 0o644)
            os.symlink(os.path.join(home, "other.conf"), os.path.join(home, "Chiaki.conf.link"))
            remote._chiaki_conf = lambda: conf
            remote.keep_chiaki_private()
            mode = lambda n: os.stat(os.path.join(home, n)).st_mode & 0o777
            self.assertEqual((mode("Chiaki.conf"), mode("Chiaki.conf.bak-psregist")), (0o600, 0o600))
            self.assertEqual(mode("other.conf"), 0o644)   # not through the symlink
        finally:
            remote._chiaki_conf = real
            shutil.rmtree(home, ignore_errors=True)


class LaunchedClient(unittest.TestCase):
    def test_stop_ends_a_client_that_execs_its_program(self):
        """An AppImage execs AppRun, which execs the client: same PID, other program. Stop still
        ends it, and a decoy with the client's name in its arguments survives."""
        import tempfile, shutil
        run = tempfile.mkdtemp(prefix="launch-test-")
        real = remote._runtime
        remote._runtime = lambda: run
        decoy = subprocess.Popen(["sh", "-c", "sleep 30", "chiaki-ng", "stream"])
        launched = None
        try:
            launched = remote._launch(["sh", "-c", "sleep 0.3; exec sleep 30"], "xbox")
            ident = remote._launched("xbox")
            self.assertIsNotNone(ident)
            time.sleep(0.8)                                   # now it runs sleep, not sh
            self.assertEqual(procs.identity(ident["pid"])["exe"], "sleep")
            self.assertIsNotNone(remote._launched("xbox"))
            remote.stop()
            for _ in range(50):
                now = procs.identity(ident["pid"])   # once: it can end between two reads
                if now is None or now["exe"] != "sleep":
                    break
                time.sleep(0.05)
            gone = procs.identity(ident["pid"])
            self.assertTrue(gone is None or not procs.same(dict(ident), program=False) or gone["exe"] != "sleep")
            self.assertIsNone(decoy.poll())
        finally:
            remote._runtime = real
            if launched is not None:
                if launched.poll() is None:
                    launched.kill()
                launched.wait(timeout=5)
            decoy.kill()
            decoy.wait()
            shutil.rmtree(run, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
