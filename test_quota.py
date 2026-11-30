"""Quota commands keep their output contract and stop foreground children before a timeout returns."""
import shlex
import sys
import tempfile
import time
import unittest
from pathlib import Path

from ceo import process_table, quota


class Quota(unittest.TestCase):
    def test_only_successful_commands_printing_a_percentage_are_accepted(self):
        with tempfile.TemporaryDirectory() as folder:
            for command, expected in (("echo 0", {"left": 0.0}), ("echo 100", {"left": 100.0}),
                                      ("echo 12.5; echo diagnostic >&2", {"left": 12.5})):
                with self.subTest(command):
                    self.assertEqual(quota(command, folder), expected)
            for command in ("echo 50; exit 1", "echo plenty", "echo -1", "echo 101", "echo nan", "echo inf"):
                with self.subTest(command):
                    self.assertIn("trouble", quota(command, folder))

    def foreground_child(self, ignore_term=False):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            child, pid_file, release = (root / name for name in ("child.py", "pid", "release"))
            child.write_text('import os, signal, time\nfrom pathlib import Path\n'
                             'root = Path(__file__).parent\n'
                             + ('signal.signal(signal.SIGTERM, signal.SIG_IGN)\n' if ignore_term else '')
                             + '(root / "pid").write_text(str(os.getpid()))\n'
                             'print(50, flush=True)\n'
                             'deadline = time.monotonic() + 45\n'
                             'while not (root / "release").exists() and time.monotonic() < deadline:\n'
                             '    time.sleep(.02)\n'
                             '(root / "continued").touch()\n')
            command = shlex.join([sys.executable, "-I", "-B", str(child)]) + "; :"
            try:
                result = quota(command, root, timeout=5)
                self.assertTrue(pid_file.exists(), "the foreground child did not start")
                self.assertIn("trouble", result)
                self.assertFalse(any(pid == int(pid_file.read_text()) for pid, _, _ in process_table()),
                                 "quota returned while its foreground child was alive")
            finally:
                release.touch()
                deadline = time.monotonic() + 60
                while not pid_file.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(pid_file.exists(), "the foreground child never started")
                pid = int(pid_file.read_text())
                while pid in {one for one, _, _ in process_table()} and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertFalse(any(one == pid for one, _, _ in process_table()), "scratch child did not exit")
            self.assertFalse((root / "continued").exists(), "the child wrote after quota refused")

    def test_a_timeout_stops_the_foreground_child_before_returning(self):
        self.foreground_child()

    def test_a_timeout_stops_a_foreground_child_that_ignores_sigterm(self):
        self.foreground_child(ignore_term=True)


if __name__ == "__main__":
    unittest.main()
