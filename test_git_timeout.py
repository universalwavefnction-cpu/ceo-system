"""Real Git transports release inherited locks before a timeout returns; no network is used."""
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import ceo


class GitTimeout(unittest.TestCase):
    def transport(self, expires, ignore_term=False):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
            env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                       GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="ssh")
            subprocess.run(["git", "init", "-q", "--bare", str(root / "remote.git")],
                           env=env, check=True, capture_output=True, timeout=30)
            helper = root / "transport.py"
            helper.write_text('import os, signal, sys, time\nfrom pathlib import Path\n'
                              'root = Path(__file__).parent\n'
                              + ('signal.signal(signal.SIGTERM, signal.SIG_IGN)\n' if ignore_term else '')
                              + '(root / "pid").write_text(str(os.getpid()))\n'
                              'deadline = time.monotonic() + 45\n'
                              'while not (root / "release").exists() and time.monotonic() < deadline:\n'
                              '    time.sleep(.02)\n'
                              'if not (root / "release").exists(): raise SystemExit(2)\n'
                              '(root / "continued").touch()\n'
                              'os.execv(sys.argv[1], ["git", "upload-pack", str(root / "remote.git")])\n')
            env.update(GIT_SSH_COMMAND=shlex.join([sys.executable, "-I", "-B", str(helper), shutil.which("git")]),
                       GIT_SSH_VARIANT="ssh")
            release, pid_file, lock_path = (root / name for name in ("release", "pid", "door.lock"))
            if not expires:
                release.touch()
            lock = ceo.claim(lock_path)
            self.assertIsNotNone(lock)
            try:
                result = ceo.git("ls-remote", "ssh://git@transport.invalid/repository", cwd=root,
                                 env=env, timeout=5, pass_fds=(lock,))
                os.close(lock)
                lock = None
                self.assertTrue(pid_file.exists(), "Git did not start its transport: " + result.stderr)
                self.assertEqual(result.returncode, 1 if expires else 0, result.stderr)
                self.assertEqual(result.stderr, "git ran past its 5s clock" if expires else "")
                self.assertFalse(any(pid == int(pid_file.read_text()) for pid, _, _ in ceo.process_table()),
                                 "Git returned while its foreground transport was alive")
                replacement = ceo.claim(lock_path)
                self.assertIsNotNone(replacement, "the transport still holds the inherited lock")
                os.close(replacement)
            finally:
                release.touch()
                if lock is not None:
                    os.close(lock)
                if pid_file.exists():
                    pid = int(pid_file.read_text())
                    deadline = time.monotonic() + 30
                    while any(one == pid for one, _, _ in ceo.process_table()) and time.monotonic() < deadline:
                        time.sleep(.02)
                    self.assertFalse(any(one == pid for one, _, _ in ceo.process_table()),
                                     "scratch transport did not exit after release")
                self.assertFalse(ceo.held(lock_path), "cleanup left the scratch lock held")
            self.assertEqual((root / "continued").exists(), not expires)

    def test_timeout_stops_the_transport_and_releases_its_lock(self):
        self.transport(expires=True)

    def test_timeout_stops_a_transport_ignoring_sigterm(self):
        self.transport(expires=True, ignore_term=True)

    def test_completed_git_collects_its_transport_and_releases_its_lock(self):
        self.transport(expires=False)


if __name__ == "__main__":
    unittest.main()
