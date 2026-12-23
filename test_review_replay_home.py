"""A runtime installed in the caller's home brings itself into the replay box, never the home around it (bug 282)."""
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import replay_box


class HomeRuntime(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.home, self.copy = self.root / "home", self.root / "copy"
        (self.copy / ".git").mkdir(parents=True)
        self.home.mkdir()
        changed = patch.dict(os.environ, {"HOME": str(self.home)})
        changed.start()
        self.addCleanup(changed.stop)

    def install(self, prefix):
        """A node in prefix/bin with npm as a link into its library folder, and a credential beside them."""
        npm = prefix / "lib" / "node_modules" / "npm" / "npm-cli"
        npm.parent.mkdir(parents=True)
        (prefix / "bin").mkdir()
        for path, says in ((prefix / "bin" / "node", "v22.0.0"), (npm, "10.0.0")):
            path.write_text(f"#!/bin/sh\necho {says}\n")
            path.chmod(0o755)
        (prefix / "bin" / "npm").symlink_to("../lib/node_modules/npm/npm-cli")
        (prefix / "token").write_text("secret\n")
        return prefix / "bin" / "node"

    def test_a_node_in_a_home_bin_folder_runs_with_npm_and_shows_nothing_else(self):
        for name in (".", ".local"):
            with self.subTest(prefix=name):
                prefix = self.home / name
                command, env = replay_box.prepare(self.copy, conf={"node": str(self.install(prefix))})

                def run(script):
                    return subprocess.run([*command, script], cwd=self.copy, env=env, stdin=subprocess.DEVNULL,
                                          capture_output=True, text=True, timeout=30)
                ran = run("node --version && npm --version")
                self.assertEqual((ran.returncode, ran.stdout), (0, "v22.0.0\n10.0.0\n"), ran.stderr)
                leaked = run("cat " + shlex.quote(str(prefix / "token")))
                self.assertNotEqual(leaked.returncode, 0)
                self.assertEqual(leaked.stdout, "")

    def test_a_python_whose_prefix_is_a_shared_home_folder_brings_only_itself_and_its_library(self):
        prefix = self.home / ".local"
        real, lib = prefix / "bin" / "python3.99", prefix / "lib" / "python3.99"
        lib.mkdir(parents=True)
        real.parent.mkdir()
        real.write_text("")
        (link := real.with_name("python3")).symlink_to(real.name)
        with patch.object(sys, "base_prefix", str(prefix)), patch.object(sys, "executable", str(link)), \
                patch.object(os, "__file__", str(lib / "os.py")):
            self.assertEqual(replay_box.interpreter(("/usr", "/bin")),
                             ["--ro-bind", str(real), str(real), "--ro-bind", str(lib), str(lib),
                              "--symlink", str(real), str(link)])


if __name__ == "__main__":
    unittest.main()
