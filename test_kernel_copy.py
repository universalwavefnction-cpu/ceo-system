"""Every kernel clone keeps itself current via tick or board, and a busy tick restarts onto new code."""
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_release
from test_tick import CEO, TickCase


def snapshot_files(root):
    return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}


class KernelCopyBase(TickCase):
    def setUp(self):
        super().setUp()
        self.kernel = self.tmp / "kernel"
        self.kernel.mkdir()
        for path in CEO.parent.glob("*.py"):
            if not path.name.startswith("test_"):
                shutil.copyfile(path, self.kernel / path.name)
        for folder in ("routines", "tools"):
            shutil.copytree(CEO.parent / folder, self.kernel / folder,
                            ignore=shutil.ignore_patterns("__pycache__"))
        (self.kernel / "NOTES.txt").write_text("notes\n")
        self.env.pop("PYTHONPATH", None)
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        self.origin = self.tmp / "origin.git"
        self.g(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.g(self.kernel, "init", "-q", "-b", "main")
        self.g(self.kernel, "add", "-A")
        self.g(self.kernel, "commit", "-qm", "kernel v1")
        self.g(self.kernel, "remote", "add", "origin", str(self.origin))
        self.g(self.kernel, "push", "-q", "-u", "origin", "main", "main:released")
        self.pusher = self.tmp / "pusher"
        self.g(self.tmp, "clone", "-q", str(self.origin), str(self.pusher))
        self.git("add", "-A")
        self.git("commit", "-qm", "a project")

    def g(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def push_new(self, tag="v2", extra_file=None):
        path = self.pusher / "ceo.py"
        path.write_text(path.read_text() + f"# kernel {tag}\n")
        if extra_file is not None:
            name, text = extra_file
            (self.pusher / name).write_text(text)
            self.g(self.pusher, "add", name)
        self.g(self.pusher, "commit", "-qam", f"kernel {tag}")
        self.g(self.pusher, "push", "-q", "origin", "main", "main:released")
        return self.g(self.pusher, "rev-parse", "HEAD")

    def head(self, clone):
        return self.g(clone, "rev-parse", "HEAD")

    def restarted(self):
        return [row for row in ceo.events(self.repo)[0] if row["event"] == "restarted"]

    def kernel_events(self):
        return [row for row in ceo.events(self.repo)[0] if row["event"] == "kernel"]

    def kernel_ceo(self, clone, *args, env=None, cwd=None):
        return subprocess.run([sys.executable, str(clone / "ceo.py"), *args], cwd=cwd or self.repo,
                              env=env or self.env, capture_output=True, text=True, timeout=300)

    def fetch_counter(self):
        """A git shim that logs every `fetch` invocation's working directory, one line per call."""
        shim, log = self.tmp / "shim", self.tmp / "fetches.log"
        shim.mkdir(exist_ok=True)
        (shim / "git").write_text(
            f'#!/bin/sh\nfor arg in "$@"; do\n'
            f'  if [ "$arg" = "fetch" ]; then pwd >> {shlex.quote(str(log))}; break; fi\n'
            f'done\nexec {shlex.quote(shutil.which("git"))} "$@"\n')
        (shim / "git").chmod(0o755)
        return {**self.env, "PATH": f"{shim}{os.pathsep}{self.env['PATH']}"}, log


class KernelCopy(KernelCopyBase):
    def test_busy_tick_moves_to_new_code_restarts_and_collects_its_build_without_zombies(self):
        slug = "001-slow"
        with (self.repo / "ceo.toml").open("a") as toml:
            toml.write("kernel_fetch_minutes = 0.05\n")
        self.commit_order(f"{slug}.md")
        out = self.tmp / "tick.out"
        with out.open("w") as log:
            proc = subprocess.Popen([sys.executable, str(self.kernel / "ceo.py"), "tick", "--every", "1",
                                     "--worker", self.model("wait", str(self.tmp / "pid"), str(self.release)),
                                     "--reviewer", self.model("clean")],
                                    cwd=self.repo, env=self.env, stdout=log, stderr=log, start_new_session=True)
        self.addCleanup(lambda: (proc.poll() is None and os.killpg(proc.pid, signal.SIGTERM), proc.wait(timeout=30)))
        pid_file = self.tmp / f"pid-{slug}"
        self.wait_for(pid_file.exists, "the project's worker started", timeout=180)
        new = self.push_new()
        self.wait_for(lambda: self.head(self.kernel) == new, "the busy tick's kernel clone moved to origin/released",
                      timeout=240)
        self.wait_for(self.restarted, "the tick restarted on the new code while its build ran", timeout=180)
        os.kill(int(pid_file.read_text()), 0)
        self.assertFalse(self.release.exists())
        self.release.touch()
        self.wait_for(lambda: (self.run_dir(slug) / "result.json").exists() and self.read(slug)["state"] == "done",
                      "the new image recorded the build that ran across the restart", timeout=300)
        self.wait_for((self.run_dir(slug) / "review.json").exists, "its review was recorded", timeout=300)
        self.wait_for(lambda: not ceo.agents(self.repo), "no ended child stayed counted as live", timeout=120)
        # Wait one more pass so any finished child from the old image is reaped.
        status = self.repo / "STATUS.md"
        before = status.read_text()
        self.wait_for(lambda: status.read_text() != before, "the tick finished a pass after the review")
        rows = subprocess.run(["ps", "-A", "-o", "ppid=,stat="], capture_output=True, text=True, check=True).stdout.splitlines()
        zombies = [row for row in rows if len(parts := row.split()) == 2 and parts[0] == str(proc.pid) and parts[1].startswith("Z")]
        self.assertEqual(zombies, [], "the restarted tick left a zombie child from the old image")
        self.assertIsNone(proc.poll(), out.read_text())
        self.assertNotIn("Traceback", out.read_text())

    def test_board_copy_fast_forwards_detached_head_and_writes_nothing_in_project_or_ceo_home(self):
        book = self.tmp / "book"
        self.g(self.tmp, "clone", "-q", str(self.origin), str(book))
        self.g(book, "checkout", "-q", "--detach")
        (book / "local-untracked.txt").write_text("keep me\n")
        new = self.push_new()
        before_repo = snapshot_files(self.repo)
        done = self.kernel_ceo(book, "board", "--name", "p", "--host", "h")
        self.assertEqual(done.returncode, 0, done.stderr)
        json.loads(done.stdout)
        self.assertEqual(self.head(book), new)
        self.assertEqual((book / "local-untracked.txt").read_text(), "keep me\n")
        self.assertEqual(snapshot_files(self.repo), before_repo, "board wrote in the project")
        self.assertTrue((book / ".git" / "ceo-kernel-fetch").is_file())
        ceo_home = Path(self.env["CEO_HOME"])
        self.assertFalse(any("kernel-fetch" in p.name for p in ceo_home.rglob("*")))

    def test_neither_tick_nor_board_fetches_more_often_than_kernel_fetch_minutes(self):
        env, log = self.fetch_counter()
        # Default 60 minutes: two back-to-back ticks and a board call fetch only once.
        for cmd in (("tick",), ("tick",), ("board", "--name", "p", "--host", "h")):
            done = self.kernel_ceo(self.kernel, *cmd, env=env)
            self.assertEqual(done.returncode, 0, done.stderr)
        fetches = [line for line in log.read_text().splitlines() if Path(line).resolve() == self.kernel.resolve()]
        self.assertEqual(len(fetches), 1, fetches)
        # Even after a new commit is pushed, a call within the interval does not fetch.
        new = self.push_new()
        before = self.head(self.kernel)
        done = self.kernel_ceo(self.kernel, "board", "--name", "p", "--host", "h", env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head(self.kernel), before)
        fetches = [line for line in log.read_text().splitlines() if Path(line).resolve() == self.kernel.resolve()]
        self.assertEqual(len(fetches), 1, fetches)
        # Once the interval has elapsed, the next call fetches and moves the clone.
        (self.kernel / ".git" / "ceo-kernel-fetch").write_text(f"{time.time() - 3700:.6f}\n")
        done = self.kernel_ceo(self.kernel, "board", "--name", "p", "--host", "h", env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head(self.kernel), new)
        fetches = [line for line in log.read_text().splitlines() if Path(line).resolve() == self.kernel.resolve()]
        self.assertEqual(len(fetches), 2, fetches)

    def test_failed_fast_forward_keeps_untracked_file_and_retries_next_interval(self):
        (self.kernel / "added.txt").write_text("untracked local\n")
        before = self.head(self.kernel)
        new = self.push_new("v2", extra_file=("added.txt", "tracked upstream\n"))
        done = self.kernel_ceo(self.kernel, "tick")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head(self.kernel), before)
        self.assertEqual((self.kernel / "added.txt").read_text(), "untracked local\n")
        # Clearing the collision still waits for the next interval.
        (self.kernel / "added.txt").unlink()
        done = self.kernel_ceo(self.kernel, "tick")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head(self.kernel), before)
        # Once the next interval arrives, the fast-forward succeeds.
        (self.kernel / ".git" / "ceo-kernel-fetch").write_text(f"{time.time() - 3700:.6f}\n")
        done = self.kernel_ceo(self.kernel, "tick")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head(self.kernel), new)
        self.assertEqual((self.kernel / "added.txt").read_text(), "tracked upstream\n")

    def test_dirty_diverged_and_other_branch_clones_are_never_moved_and_reported_once_per_cause_and_commit(self):
        with (self.repo / "ceo.toml").open("a") as toml:
            toml.write("kernel_fetch_minutes = 0\n")
        # 1. Dirty tracked file: left alone, reported once even across repeated fetches for the same origin/released.
        (self.kernel / "NOTES.txt").write_text("a local edit\n")
        before = self.head(self.kernel)
        v2 = self.push_new("v2")
        for _ in range(3):
            done = self.kernel_ceo(self.kernel, "tick")
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head(self.kernel), before)
        self.assertEqual((self.kernel / "NOTES.txt").read_text(), "a local edit\n")
        rows = self.kernel_events()
        self.assertEqual(len(rows), 1, rows)
        self.assertIn(str(self.kernel), rows[0]["sentence"])
        self.assertIn(v2[:12], rows[0]["sentence"])
        # New origin/released commit reports once more for the new commit.
        v3 = self.push_new("v3")
        for _ in range(2):
            self.assertEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        rows = self.kernel_events()
        self.assertEqual(len(rows), 2, rows)
        self.assertIn(v3[:12], rows[1]["sentence"])
        # 2. Diverged (local commit not on origin/released): new cause on same v3 -> one new row, never moved.
        self.g(self.kernel, "commit", "-qam", "local kernel commit")
        diverged = self.head(self.kernel)
        for _ in range(2):
            self.assertEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        self.assertEqual(self.head(self.kernel), diverged)
        self.assertEqual(self.g(self.kernel, "rev-list", "--count", f"{before}..HEAD"), "1")
        rows = self.kernel_events()
        self.assertEqual(len(rows), 3, rows)
        self.assertIn("local commits", rows[2]["sentence"])
        # 3. Other branch (clean, ancestor of origin/released): new cause on same v3 -> one new row, never moved.
        self.g(self.kernel, "checkout", "-qb", "side", before)
        for _ in range(2):
            self.assertEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        self.assertEqual(self.head(self.kernel), before)
        self.assertEqual(self.g(self.kernel, "symbolic-ref", "--short", "HEAD"), "side")
        rows = self.kernel_events()
        self.assertEqual(len(rows), 4, rows)
        self.assertIn("side", rows[3]["sentence"])
        # 4. board on an unmovable clone writes nothing in the project and leaves the clone alone.
        before_repo = snapshot_files(self.repo)
        done = self.kernel_ceo(self.kernel, "board", "--name", "p", "--host", "h")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head(self.kernel), before)
        self.assertEqual(snapshot_files(self.repo), before_repo)

    def test_kernel_ticking_itself_does_not_self_fetch(self):
        (self.kernel / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n'
                                              'recheck_wait = 0\nnight = ""\ncleaner = ""\n')
        (self.kernel / ".gitignore").write_text(".ceo/\nSTATUS.md\n")
        (self.kernel / "orders").mkdir()
        self.g(self.kernel, "add", "ceo.toml", ".gitignore")
        self.g(self.kernel, "commit", "-qm", "project config")
        self.g(self.kernel, "push", "-q", "origin", "main", "main:released")
        self.g(self.pusher, "pull", "-q", "--ff-only", "origin", "main")
        self.push_new("v2")
        done = self.kernel_ceo(self.kernel, "board", "--name", "k", "--host", "h", cwd=self.kernel)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse((self.kernel / ".git" / "ceo-kernel-fetch").exists())
        done = self.kernel_ceo(self.kernel, "tick", cwd=self.kernel)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse((self.kernel / ".git" / "ceo-kernel-fetch").exists())
        self.assertEqual([r for r in ceo.events(self.kernel)[0] if r["event"] == "kernel"], [])

    def test_reap_children_collects_inherited_exited_children_and_tracked_ones(self):
        code = (
            "import os, subprocess, sys, time, ceo_release\n"
            "pid = os.fork()\n"
            "if pid == 0:\n"
            "    os._exit(0)\n"
            "tracked = subprocess.Popen([sys.executable, '-c', 'raise SystemExit(0)'])\n"
            "deadline = time.monotonic() + 10\n"
            "while time.monotonic() < deadline:\n"
            "    out = subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)], capture_output=True, text=True).stdout.strip()\n"
            "    if out.startswith('Z') and tracked.poll() is not None:\n"
            "        break\n"
            "    time.sleep(0.02)\n"
            "children = {('run', '001'): tracked}\n"
            "ceo_release.reap_children(children)\n"
            "assert children == {}, children\n"
            "try:\n"
            "    os.waitpid(pid, os.WNOHANG)\n"
            "    raise AssertionError('inherited child was not reaped')\n"
            "except ChildProcessError:\n"
            "    pass\n"
        )
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=CEO.parent, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_tick_restarts_when_submodule_changes_during_startup_pause(self):
        source = self.pusher / "ceo_release.py"
        source.write_text(source.read_text() +
                          "\nif sys.argv[1:2] == ['tick']:\n"
                          "    print('updated release module loaded', flush=True)\n")
        self.g(self.pusher, "commit", "-qam", "update ceo_release")
        self.g(self.pusher, "push", "-q", "origin", "main", "main:released")
        target = self.head(self.pusher)

        ready, resume = self.tmp / "startup-paused", self.tmp / "startup-resume"
        shim = self.tmp / "shim-startup"
        shim.mkdir()
        git = shim / "git"
        git.write_text(
            "#!/bin/sh\n"
            f'if [ "$1 $2" = "rev-parse --show-toplevel" ] && [ "$PWD" = {shlex.quote(str(self.repo))} ] '
            f'&& [ ! -e {shlex.quote(str(ready))} ]; then\n'
            f"  touch {shlex.quote(str(ready))}\n"
            f"  while [ ! -e {shlex.quote(str(resume))} ]; do sleep 0.05; done\n"
            "fi\n"
            f'exec {shlex.quote(shutil.which("git"))} "$@"\n'
        )
        git.chmod(0o755)
        out = self.tmp / "tick-startup.out"
        with out.open("w") as log:
            proc = subprocess.Popen([sys.executable, str(self.kernel / "ceo.py"), "tick", "--every", "0.2"],
                                    cwd=self.repo, stdout=log, stderr=log, start_new_session=True,
                                    env={**self.env, "PATH": f"{shim}{os.pathsep}{self.env['PATH']}"})
        self.addCleanup(lambda: (proc.poll() is None and os.killpg(proc.pid, signal.SIGTERM), proc.wait(timeout=20)))
        self.addCleanup(resume.touch)
        self.wait_for(ready.exists, "tick loaded its imports and paused before its first pass")
        board = self.kernel_ceo(self.kernel, "board", "--name", "p", "--host", "h")
        resume.touch()
        self.assertEqual(board.returncode, 0, board.stderr)
        self.wait_for(lambda: self.head(self.kernel) == target, "board advanced the shared kernel copy")
        status = self.repo / "STATUS.md"
        self.wait_for(status.exists, "tick finished its first pass")
        last_tick = lambda: next((line for line in status.read_text().splitlines() if line.startswith("Last tick:")), "")
        for _ in range(3):
            previous = last_tick()
            self.wait_for(lambda: last_tick() != previous, "tick finished a pass after startup update")
        self.assertIsNone(proc.poll(), out.read_text())
        self.assertIn("updated release module loaded", out.read_text())
        self.assertEqual(len(self.restarted()), 1)
        self.assertIn("ceo_release.py", self.restarted()[0]["sentence"])

    def test_tools_module_syntax_error_is_rejected_and_fixed_tools_module_restarts_tick(self):
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("kernel_fetch_minutes = 0.01\n")
        out = self.tmp / "tick-tools.out"
        with out.open("w") as log:
            proc = subprocess.Popen([sys.executable, str(self.kernel / "ceo.py"), "tick", "--every", "0.2"],
                                    cwd=self.repo, env=self.env, stdout=log, stderr=log, start_new_session=True)
        self.addCleanup(lambda: (proc.poll() is None and os.killpg(proc.pid, signal.SIGTERM), proc.wait(timeout=20)))
        status = self.repo / "STATUS.md"
        self.wait_for(status.exists, "tick started")
        # A module no trial step imports: one they import is refused on trial and never reaches the copy.
        tool = self.pusher / "tools" / "rollcall.py"
        original = tool.read_text()
        tool.write_text(original + "\ndef broken(:\n")
        self.g(self.pusher, "commit", "-qam", "break tools/rollcall.py")
        self.g(self.pusher, "push", "-q", "origin", "main", "main:released")
        broken_head = self.head(self.pusher)
        self.wait_for(lambda: self.head(self.kernel) == broken_head, "tick pulled broken tools/rollcall.py")
        warning = "ceo: the kernel's new code does not compile (tools/rollcall.py:"
        self.wait_for(lambda: warning in out.read_text(), "tick rejected broken tools/rollcall.py")
        last_tick = lambda: next((line for line in status.read_text().splitlines() if line.startswith("Last tick:")), "")
        for _ in range(2):
            previous = last_tick()
            self.wait_for(lambda: last_tick() != previous, "tick kept running old code past broken tools/rollcall.py")
        self.assertIsNone(proc.poll(), out.read_text())
        self.assertEqual(out.read_text().count(warning), 1, out.read_text())
        self.assertEqual(self.restarted(), [])

        tool.write_text(original + "\n# fixed\n")
        self.g(self.pusher, "commit", "-qam", "fix tools/rollcall.py")
        self.g(self.pusher, "push", "-q", "origin", "main", "main:released")
        fixed_head = self.head(self.pusher)
        self.wait_for(lambda: self.head(self.kernel) == fixed_head, "tick pulled fixed tools/rollcall.py")
        self.wait_for(lambda: self.restarted(), "tick restarted onto fixed tools/rollcall.py")
        self.assertIsNone(proc.poll(), out.read_text())
        self.assertEqual(len(self.restarted()), 1)
        self.assertIn("tools/rollcall.py", self.restarted()[0]["sentence"])

    def test_detached_clone_switched_to_branch_or_dirtied_after_preflight_is_not_moved(self):
        before = self.head(self.kernel)
        target = self.push_new()
        self.g(self.kernel, "checkout", "-q", "--detach")
        real_git = ceo_release.git
        switched = False

        def switch_after_preflight(*args, **kwargs):
            nonlocal switched
            result = real_git(*args, **kwargs)
            if args[:2] == ("merge-base", "--is-ancestor") and not switched:
                self.assertEqual(result.returncode, 0)
                self.g(self.kernel, "switch", "-q", "-c", "side")
                switched = True
            return result

        with patch.dict(os.environ, self.env), patch.object(ceo_release, "KERNEL", self.kernel / "ceo.py"), \
                patch.object(ceo_release, "git", side_effect=switch_after_preflight):
            ceo_release.update_kernel(self.repo)
        self.assertEqual(self.g(self.kernel, "rev-parse", "origin/released"), target)
        self.assertEqual(self.g(self.kernel, "branch", "--show-current"), "side")
        self.assertEqual(self.head(self.kernel), before)
        rows = self.kernel_events()
        self.assertEqual(len(rows), 1, rows)
        self.assertIn("branch side", rows[0]["sentence"])

        other = self.tmp / "other-kernel"
        self.g(self.tmp, "clone", "-q", str(self.origin), str(other))
        self.g(other, "reset", "-q", "--hard", before)
        dirtied = False

        def dirty_after_preflight(*args, **kwargs):
            nonlocal dirtied
            result = real_git(*args, **kwargs)
            if args[:2] == ("merge-base", "--is-ancestor") and not dirtied:
                self.assertEqual(result.returncode, 0)
                (other / "NOTES.txt").write_text("mid-flight edit\n")
                dirtied = True
            return result

        with patch.dict(os.environ, self.env), patch.object(ceo_release, "KERNEL", other / "ceo.py"), \
                patch.object(ceo_release, "git", side_effect=dirty_after_preflight):
            ceo_release.update_kernel(self.repo)
        self.assertEqual(self.head(other), before)
        self.assertEqual((other / "NOTES.txt").read_text(), "mid-flight edit\n")

    def test_tick_logs_other_branch_and_new_cause_after_board_fetch_within_interval(self):
        before = self.head(self.kernel)
        target = self.push_new()
        self.g(self.kernel, "switch", "-q", "-c", "side")
        env, fetches = self.fetch_counter()
        project = snapshot_files(self.repo)
        board = self.kernel_ceo(self.kernel, "board", "--name", "p", "--host", "h", env=env)
        self.assertEqual(board.returncode, 0, board.stderr)
        self.assertEqual(snapshot_files(self.repo), project)
        self.assertEqual(self.g(self.kernel, "rev-parse", "origin/released"), target)
        for _ in range(2):
            tick = self.kernel_ceo(self.kernel, "tick", env=env)
            self.assertEqual(tick.returncode, 0, tick.stderr)
        self.assertEqual(self.head(self.kernel), before)
        self.assertEqual(fetches.read_text().splitlines(), [str(self.kernel)])
        rows = self.kernel_events()
        self.assertEqual(len(rows), 1, rows)
        self.assertIn(target[:12], rows[0]["sentence"])
        self.assertIn("branch side", rows[0]["sentence"])

        self.g(self.kernel, "switch", "-q", "main")
        (self.kernel / "NOTES.txt").write_text("diverged commit\n")
        self.g(self.kernel, "commit", "-qam", "local commit")
        diverged = self.head(self.kernel)
        for _ in range(2):
            tick = self.kernel_ceo(self.kernel, "tick", env=env)
            self.assertEqual(tick.returncode, 0, tick.stderr)
        self.assertEqual(self.head(self.kernel), diverged)
        self.assertEqual(fetches.read_text().splitlines(), [str(self.kernel)])
        rows = self.kernel_events()
        self.assertEqual(len(rows), 2, rows)
        self.assertIn(target[:12], rows[1]["sentence"])
        self.assertIn("local commits", rows[1]["sentence"])

    def test_door_clone_under_dot_ceo_is_never_fetched_moved_or_reported(self):
        door = self.tmp / "proj" / ".ceo" / "door"
        door.parent.mkdir(parents=True)
        self.g(self.tmp, "clone", "-q", str(self.origin), str(door))
        self.g(door, "checkout", "-q", "--detach")
        self.g(door, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty",
               "-m", "a joined commit")
        joined = self.head(door)
        self.push_new()
        env, fetches = self.fetch_counter()
        for cmd in (("tick",), ("board", "--name", "p", "--host", "h")):
            done = self.kernel_ceo(door, *cmd, env=env)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse((door / ".git" / "ceo-kernel-fetch").exists(), "the door's clone was fetched")
        ran = fetches.read_text().splitlines() if fetches.exists() else []
        self.assertEqual([line for line in ran if Path(line).resolve() == door.resolve()], [],
                         "the door's clone ran git fetch")
        self.assertEqual(self.head(door), joined, "the door's clone was moved")
        self.assertEqual(self.kernel_events(), [])

    def test_backward_wall_clock_holds_tick_fetch_until_monotonic_interval_elapses(self):
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("kernel_fetch_minutes = 0.05\n")
        env, fetches = self.fetch_counter()
        site = self.tmp / "site-mono"
        site.mkdir()
        (site / "sitecustomize.py").write_text(
            "import os, time\n"
            "time.time = lambda: float(os.environ['TEST_WALL_CLOCK'])\n"
            "time.monotonic = lambda: float(os.environ['TEST_MONO_CLOCK'])\n"
        )
        run = lambda wall, mono: self.kernel_ceo(
            self.kernel, "tick",
            env={**env, "PYTHONPATH": str(site), "TEST_WALL_CLOCK": str(wall), "TEST_MONO_CLOCK": str(mono)})
        first = run(1800000000, 1000.0)
        self.assertEqual(first.returncode, 0, first.stderr)
        before = self.head(self.kernel)
        target = self.push_new()
        second = run(1799996400, 1001.0)  # wall stepped back 1 hour; only 1s of monotonic time passed
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(len(fetches.read_text().splitlines()), 1)
        self.assertEqual(self.head(self.kernel), before)
        third = run(1799996400, 1004.0)  # wall still behind first, but 4s >= 3s monotonic interval passed
        self.assertEqual(third.returncode, 0, third.stderr)
        self.assertEqual(len(fetches.read_text().splitlines()), 2)
        self.assertEqual(self.head(self.kernel), target)


if __name__ == "__main__":
    unittest.main()
