"""ceo.py draft: starts one headless drafter per project by order kind, through the workers' own path."""
import fcntl
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

KERNEL = Path(__file__).resolve().with_name("ceo.py")
OWNER = "Every worker reads this first."
BRIEF = b"Draft the order that does X.\n"
DEFAULT = {"foundation": ("xhigh", "150"), "frontend": ("medium", "120"), "hard": ("high", "120"), "clear": ("high", "100")}
FAKE = r"""#!/bin/bash
# A stand-in drafter: keeps its arguments, stdin, folder and environment, then acts as FAKE_MODE says.
n=$(ls "$FAKE_DIR" | grep -c '^argv\.' || true)
printf '%s\0' "$@" > "$FAKE_DIR/argv.$n"
cat > "$FAKE_DIR/stdin.$n"
pwd -P > "$FAKE_DIR/cwd.$n"
env > "$FAKE_DIR/env.$n"
draft="drafts/orders/$FAKE_NAME.md"
case "$FAKE_MODE" in
  ok) printf '# Drafted\n' > "$draft"; echo '{"type":"result","subtype":"success","is_error":false}' ;;
  slow) sleep 4; printf '# Drafted slowly\n' > "$draft"; echo '{"type":"result","subtype":"success","is_error":false}' ;;
  fail) printf 'half a draft' > "$draft"; exit 1 ;;
  turns) printf 'half a draft' > "$draft"; echo '{"type":"result","subtype":"error_max_turns","is_error":false}' ;;
  err) printf 'half a draft' > "$draft"; echo '{"type":"result","subtype":"success","is_error":true}' ;;
  hang) printf 'half a draft' > "$draft"; sleep 60 ;;
  nothing) echo '{"type":"result","subtype":"success","is_error":false}' ;;
  plain) printf '# Drafted plainly\n' > "$draft" ;;
esac
"""


class Draft(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo, self.bin, self.calls = self.tmp / "project", self.tmp / "bin", self.tmp / "calls"
        for path in (self.repo, self.bin, self.calls, self.tmp / "ceo-home"):
            path.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        (self.tmp / "ceo-home" / "OWNER.md").write_text(OWNER + "\n")
        (self.bin / "claude").write_text(FAKE)
        (self.bin / "claude").chmod(0o755)
        self.brief = self.tmp / "brief.md"
        self.brief.write_bytes(BRIEF)
        self.toml("")
        self.env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.tmp), "CEO_HOME": str(self.tmp / "ceo-home"),
                    "FAKE_DIR": str(self.calls), "FAKE_MODE": "ok", "GH_TOKEN": "a-kernel-credential", "TZ": "UTC",
                    "TMPDIR": os.environ.get("TMPDIR", "/tmp")}

    def toml(self, text):  # floors at 0: a busy machine never refuses a test that is not about a floor
        (self.repo / "ceo.toml").write_text("disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n" + text)

    def draft(self, kind, name, *more, mode="ok", wait=True, env=None, preexec_fn=None):
        cmd = [sys.executable, "-B", str(KERNEL), "draft", kind, str(self.brief), name, *more]
        run_env = {**self.env, **(env or {}), "FAKE_MODE": mode, "FAKE_NAME": name}
        if not wait:
            proc = subprocess.Popen(cmd, cwd=self.repo, env=run_env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, preexec_fn=preexec_fn)
            self.addCleanup(lambda: (proc.kill() if proc.poll() is None else None, proc.wait(),
                                     proc.stdout.close(), proc.stderr.close()))
            return proc
        return subprocess.run(cmd, cwd=self.repo, env=run_env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=120)

    def started(self):
        return sorted(p.name for p in self.calls.glob("argv.*"))

    def argv(self, n):
        return (self.calls / f"argv.{n}").read_bytes().decode().split("\0")[:-1]

    def pair(self, argv, flag, value):
        self.assertTrue(any(argv[i:i + 2] == [flag, value] for i in range(len(argv))), f"no `{flag} {value}` in {argv}")

    def test_each_kind_starts_one_headless_drafter_with_its_model_effort_and_turn_limit(self):
        for n, (kind, (effort, turns)) in enumerate(DEFAULT.items()):
            done = self.draft(kind, f"77{n}-a-{kind}-order")
            self.assertEqual(done.returncode, 0, done.stderr)
            argv = self.argv(n)
            self.assertIn("-p", argv)
            for flag, value in (("--model", "opus"), ("--effort", effort), ("--max-turns", turns),
                                ("--setting-sources", "project")):  # the last, the isolation every claude worker gets
                self.pair(argv, flag, value)
            stdin = (self.calls / f"stdin.{n}").read_bytes()
            self.assertEqual(stdin, f"# From the owner, for every project\n\n{OWNER}\n\n".encode() + BRIEF,
                             "the drafter's stdin is not the owner's file, as every worker is told it, then the brief")
            self.assertEqual((self.calls / f"cwd.{n}").read_text().strip(), str(self.repo))
            self.assertNotIn("GH_TOKEN=", (self.calls / f"env.{n}").read_text(), "a kernel credential reached the drafter")
            self.assertEqual((self.repo / "drafts" / "orders" / f"77{n}-a-{kind}-order.md").read_text(), "# Drafted\n")
            self.assertTrue((self.repo / ".ceo" / "drafts" / f"77{n}-a-{kind}-order.log").is_file())
            self.assertIn(f"drafts/orders/77{n}-a-{kind}-order.md", done.stdout)
        self.assertEqual(len(self.started()), 4)

    def test_ceo_toml_drafters_table_gives_a_kind_its_command(self):
        self.toml(f'[drafters]\nhard = "{self.bin}/claude --model opus --effort low --max-turns 7"\n')
        self.assertEqual(self.draft("hard", "one").returncode, 0)
        self.assertEqual(self.argv(0)[:6], ["--model", "opus", "--effort", "low", "--max-turns", "7"])
        self.assertNotIn("high", self.argv(0))
        self.assertEqual(self.draft("clear", "two").returncode, 0)  # a kind the table does not name keeps its default
        self.pair(self.argv(1), "--effort", "high")
        self.pair(self.argv(1), "--max-turns", "100")
        done = self.draft("hard", "three", mode="plain")  # a drafter that prints no result line, as Neon does
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.repo / "drafts" / "orders" / "three.md").read_text(), "# Drafted plainly\n")

    def test_an_unknown_kind_a_bad_name_or_no_brief_starts_nothing(self):
        for kind, name in (("backend", "ok-name"), ("", "ok-name"), ("hard", "../up"), ("hard", "a/b"),
                           ("hard", "x.md"), ("hard", "Upper"), ("hard", "-flag"), ("hard", ""), ("hard", "a" * 121)):
            done = self.draft(kind, name)
            self.assertEqual(done.returncode, 2, f"{kind!r} {name!r}: {done.stderr}")
        for bad in ("0", "-5", "abc"):
            self.assertEqual(self.draft("hard", "ok-name", "--timeout", bad).returncode, 2)
        self.assertEqual(self.draft("hard", "ok-name", env={"PATH": "/usr/bin:/bin"}).returncode, 2)
        for bad_toml in ('[drafters]\nhard = ""\n', '[drafters]\nhard = 7\n'):
            self.toml(bad_toml)
            self.assertEqual(self.draft("hard", "ok-name").returncode, 2)
        self.toml("")
        self.brief.unlink()
        self.assertEqual(self.draft("hard", "ok-name").returncode, 2)
        self.assertEqual(self.started(), [], "a drafter started on a refused call")
        self.assertFalse((self.tmp / "up.md").exists())
        self.brief.write_bytes(BRIEF)  # the same call, given its brief, starts its drafter: the refusals above were the call's
        self.assertEqual(self.draft("hard", "ok-name").returncode, 0)
        self.assertEqual(self.started(), ["argv.0"])

    def test_one_drafter_at_a_time_per_project_by_a_lock_beside_tick_lock(self):
        first = self.draft("hard", "first", mode="slow", wait=False)
        end = time.monotonic() + 30
        while not self.started() and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(self.started(), ["argv.0"], "the first drafter did not start")
        second = self.draft("clear", "second")
        self.assertEqual(second.returncode, 2, second.stderr)
        self.assertIn("drafter", second.stderr)
        self.assertEqual(first.wait(timeout=60), 0, first.stderr.read())
        self.assertFalse((self.repo / "drafts" / "orders" / "second.md").exists())
        with open(self.repo / ".ceo" / "draft.lock", "a") as held:  # another holder of the lock, as a second kernel would be
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertEqual(self.draft("clear", "third").returncode, 2)
        self.assertEqual(self.draft("clear", "fourth").returncode, 0, "the lock outlived its drafter")
        self.assertEqual(self.started(), ["argv.0", "argv.1"])

    def test_the_quota_floor_that_holds_a_builder_holds_a_drafter(self):
        draft = self.repo / "drafts" / "orders" / "held.md"
        draft.parent.mkdir(parents=True)
        draft.write_bytes(b"the CEO's earlier draft\n")
        self.toml('quota_floor_pct = 5\n[quota_cmd]\nclaude = "echo 2"\n')
        done = self.draft("foundation", "held")
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("the claude quota is at 2 %, under its floor of 5 %", done.stderr)
        self.assertEqual(self.started(), [])
        self.assertEqual(draft.read_bytes(), b"the CEO's earlier draft\n")
        self.toml('quota_floor_pct = 5\n[quota_cmd]\nclaude = "echo 50"\n')
        self.assertEqual(self.draft("foundation", "held").returncode, 0)
        self.assertEqual(draft.read_text(), "# Drafted\n")

    def test_a_stopped_or_failed_drafter_leaves_the_draft_as_it_was_and_says_so(self):
        draft = self.repo / "drafts" / "orders" / "kept.md"
        draft.parent.mkdir(parents=True)
        for mode, more in (("fail", ()), ("turns", ()), ("err", ()), ("hang", ("--timeout", "3")), ("nothing", ())):
            for before in (b"the CEO's earlier draft\n", None):
                with self.subTest(mode=mode, before=before):
                    draft.unlink(missing_ok=True)
                    if before is not None:
                        draft.write_bytes(before)
                    began = time.monotonic()
                    done = self.draft("clear", "kept", *more, mode=mode)
                    self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                    self.assertIn("drafts/orders/kept.md", done.stderr)
                    self.assertIn("as it was", done.stderr)
                    self.assertEqual(draft.read_bytes() if draft.exists() else None, before)
                    self.assertLess(time.monotonic() - began, 40, "a stopped drafter outlived its --timeout")
        self.assertEqual(len(self.started()), 10)

    def test_nonzero_drafter_replacing_draft_with_directory_restores_previous_draft(self):
        rel = "drafts/orders/kept.md"
        draft = self.repo / rel
        draft.parent.mkdir(parents=True)
        original = b"Earlier draft\n"
        draft.write_bytes(original)
        (self.repo / "stub.py").write_text(
            f"from pathlib import Path\npath = Path({rel!r})\npath.unlink()\n"
            "sub = path / 'nested'\nsub.mkdir(parents=True)\n"
            "(sub / 'note.txt').write_text('x')\n(sub / 'note.txt').chmod(0o444)\nsub.chmod(0o500)\nraise SystemExit(9)\n"
        )
        self.toml('[drafters]\nclear = "python3 stub.py"\n')
        done = self.draft("clear", "kept")
        self.assertTrue(draft.is_file() and not draft.is_symlink(), done.stderr)
        self.assertEqual(draft.read_bytes(), original)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(rel, done.stderr)
        self.assertIn("as it was", done.stderr)

    def test_nonzero_drafter_leaving_directory_symlink_or_readonly_file_restores_as_it_was(self):
        rel = "drafts/orders/kept.md"
        draft = self.repo / rel
        target = self.repo / "outside.md"
        target.write_bytes(b"Keep untouched\n")
        self.toml('[drafters]\nclear = "python3 stub.py"\n')
        cases = [
            ("absent-dir", None,
             f"from pathlib import Path\np = Path({rel!r})\n(p / 'sub').mkdir(parents=True)\nraise SystemExit(7)\n"),
            ("symlink", b"Earlier draft\n",
             f"from pathlib import Path\np = Path({rel!r})\np.unlink()\np.symlink_to('outside.md')\nraise SystemExit(7)\n"),
            ("readonly", b"Earlier draft\n",
             f"from pathlib import Path\np = Path({rel!r})\np.write_bytes(b'partial')\np.chmod(0o444)\nraise SystemExit(7)\n"),
        ]
        for label, before, script in cases:
            with self.subTest(case=label):
                if os.path.lexists(draft):
                    if draft.is_dir() and not draft.is_symlink(): shutil.rmtree(draft)
                    else: draft.unlink()
                if before is not None:
                    draft.parent.mkdir(parents=True, exist_ok=True)
                    draft.write_bytes(before)
                (self.repo / "stub.py").write_text(script)
                done = self.draft("clear", "kept")
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(rel, done.stderr)
                self.assertIn("as it was", done.stderr)
                if before is None:
                    self.assertFalse(os.path.lexists(draft))
                else:
                    self.assertTrue(draft.is_file() and not draft.is_symlink())
                    self.assertEqual(draft.read_bytes(), before)
                self.assertEqual(target.read_bytes(), b"Keep untouched\n")

    def test_sigterm_stopping_running_drafter_restores_draft_and_exits_1(self):
        rel = "drafts/orders/kept.md"
        draft = self.repo / rel
        draft.parent.mkdir(parents=True)
        original = b"Earlier draft\n"
        draft.write_bytes(original)
        (self.repo / "stub.py").write_text(
            'import os, signal, sys\nfrom pathlib import Path\n'
            'calls = Path(os.environ["FAKE_DIR"])\n'
            'def stop(*args):\n    signal.signal(signal.SIGTERM, signal.SIG_IGN)\n'
            '    (calls / "stopped").touch()\n    sys.exit(9)\n'
            'signal.signal(signal.SIGTERM, stop)\n'
            f'Path({rel!r}).write_bytes(b"partial")\n(calls / "ready").touch()\nsignal.pause()\n'
        )
        self.toml('[drafters]\nclear = "python3 stub.py"\n')
        proc = self.draft("clear", "kept", "--timeout", "25", wait=False)
        deadline = time.monotonic() + 10
        while not (self.calls / "ready").exists() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue((self.calls / "ready").exists(), "the mock drafter did not start")
        proc.terminate()
        _, stderr = proc.communicate(timeout=15)
        self.assertTrue((self.calls / "stopped").exists(), "the mock drafter did not handle SIGTERM")
        self.assertEqual(draft.read_bytes(), original)
        self.assertEqual(proc.returncode, 1, stderr)
        self.assertIn(rel, stderr)
        self.assertIn("as it was", stderr)

    def test_sigint_cancellation_with_absent_or_replaced_draft_restores_as_it_was(self):
        rel = "drafts/orders/kept.md"
        draft = self.repo / rel
        self.toml('[drafters]\nclear = "python3 stub.py"\n')
        cases = [
            ("absent-partial", None,
             f'import os, signal\nfrom pathlib import Path\nPath({rel!r}).write_bytes(b"partial")\n'
             '(Path(os.environ["FAKE_DIR"]) / "ready-0").touch()\nsignal.pause()\n', "ready-0"),
            ("replaced-with-dir", b"Earlier draft\n",
             'import os, signal, sys\nfrom pathlib import Path\n'
             'def stop(*args): signal.signal(signal.SIGTERM, signal.SIG_IGN); sys.exit(9)\n'
             f'signal.signal(signal.SIGTERM, stop)\np = Path({rel!r})\np.unlink()\n(p / "sub").mkdir(parents=True)\n'
             '(Path(os.environ["FAKE_DIR"]) / "ready-1").touch()\nsignal.pause()\n', "ready-1"),
        ]
        for label, before, script, marker in cases:
            with self.subTest(case=label):
                draft.unlink(missing_ok=True)
                if before is not None:
                    draft.parent.mkdir(parents=True, exist_ok=True)
                    draft.write_bytes(before)
                (self.repo / "stub.py").write_text(script)
                proc = self.draft("clear", "kept", "--timeout", "25", wait=False,
                                  preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
                deadline = time.monotonic() + 10
                while not (self.calls / marker).exists() and proc.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue((self.calls / marker).exists(), "the mock drafter did not start")
                proc.send_signal(signal.SIGINT)
                _, stderr = proc.communicate(timeout=15)
                self.assertEqual(proc.returncode, 1, stderr)
                self.assertIn(rel, stderr)
                self.assertIn("as it was", stderr)
                self.assertIn("SIGINT", stderr)
                if before is None:
                    self.assertFalse(os.path.lexists(draft))
                else:
                    self.assertTrue(draft.is_file() and not draft.is_symlink())
                    self.assertEqual(draft.read_bytes(), before)

    def test_nonzero_drafter_changing_draft_in_non_unlinkable_dir_restores_as_it_was(self):
        rel = "drafts/orders/kept.md"
        draft = self.repo / rel
        draft.parent.mkdir(parents=True)
        before = b"Earlier draft\n"
        draft.write_bytes(before)
        draft.parent.chmod(0o555)
        self.addCleanup(draft.parent.chmod, 0o755)
        (self.repo / "stub.py").write_text(
            f"from pathlib import Path\nPath({rel!r}).write_bytes(b'partial')\nraise SystemExit(9)\n"
        )
        self.toml('[drafters]\nclear = "python3 stub.py"\n')
        done = self.draft("clear", "kept")
        self.assertEqual(draft.read_bytes(), before, (done.returncode, done.stderr))
        self.assertEqual(draft.parent.stat().st_mode & 0o777, 0o555)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(rel, done.stderr)
        self.assertIn("as it was", done.stderr)

    def test_non_unlinkable_dir_readonly_or_turns_and_hardlink_replacement_restore_as_it_was(self):
        rel = "drafts/orders/kept.md"
        draft = self.repo / rel
        draft.parent.mkdir(parents=True)
        before = b"Earlier draft\n"
        self.addCleanup(lambda: draft.parent.chmod(0o755))
        self.toml('[drafters]\nclear = "python3 stub.py"\n')
        locked_cases = [
            ("readonly-in-locked-dir",
             f"from pathlib import Path\np = Path({rel!r})\np.write_bytes(b'partial')\np.chmod(0o444)\nraise SystemExit(9)\n"),
            ("unreadable-in-locked-dir",
             f"from pathlib import Path\np = Path({rel!r})\np.write_bytes(b'partial')\np.chmod(0o000)\nraise SystemExit(9)\n"),
            ("max-turns-in-locked-dir",
             f"from pathlib import Path\nPath({rel!r}).write_bytes(b'partial')\n"
             'print(\'{"type":"result","subtype":"error_max_turns","is_error":false}\')\n'),
        ]
        for label, script in locked_cases:
            with self.subTest(case=label):
                draft.parent.chmod(0o755)
                draft.unlink(missing_ok=True)
                draft.write_bytes(before)
                draft.parent.chmod(0o555)
                (self.repo / "stub.py").write_text(script)
                done = self.draft("clear", "kept")
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(rel, done.stderr)
                self.assertIn("as it was", done.stderr)
                self.assertEqual(draft.read_bytes(), before)
        with self.subTest(case="hardlink-replacement"):
            draft.parent.chmod(0o755)
            draft.unlink(missing_ok=True)
            draft.write_bytes(before)
            outside = self.repo / "outside.md"
            outside.write_bytes(b"Keep untouched\n")
            (self.repo / "stub.py").write_text(
                f"import os\nfrom pathlib import Path\np = Path({rel!r})\np.unlink()\nos.link('outside.md', p)\nraise SystemExit(9)\n"
            )
            done = self.draft("clear", "kept")
            self.assertEqual(done.returncode, 1, done.stderr)
            self.assertIn(rel, done.stderr)
            self.assertIn("as it was", done.stderr)
            self.assertEqual(draft.read_bytes(), before)
            self.assertEqual(outside.read_bytes(), b"Keep untouched\n")

    def test_drafter_shares_the_machines_memory_budget_even_if_its_controller_dies(self):
        import ceo
        from test_ceo import alive

        home = self.tmp / "ceo-home"
        budget = home / "machine.toml"
        budget.write_text("memory_budget_gb = 1\n")
        other = self.tmp / "other"
        other.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(other)], check=True)
        (other / "ceo.toml").write_text("disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n")
        draft = self.repo / "drafts" / "orders" / "kept.md"
        draft.parent.mkdir(parents=True)
        draft.write_bytes(b"Earlier draft\n")
        # Another project holding the only share blocks drafting without starting a run or changing the draft.
        with mock.patch.dict(os.environ, {"CEO_HOME": str(home)}):
            held = ceo.draw(other, "run", "001-busy")
            try:
                refused = self.draft("hard", "kept")
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertIn("memory budget is spent", refused.stderr)
                self.assertEqual(self.started(), [])
                self.assertEqual(draft.read_bytes(), b"Earlier draft\n")
                self.assertFalse((self.repo / ".ceo" / "draft.lock").exists())
                self.assertFalse((self.repo / ".ceo" / "drafts" / "kept.log").exists())
                self.assertEqual([t["ended"] for t in ceo.read_json(self.repo / ".ceo" / "drafts" / "kept.json")["tries"]], ["refused"])
            finally:
                os.close(held)
        # A live drafter holds its share against other projects and keeps holding it if ceo.py is SIGKILLed.
        ready, release = self.calls / "ready", self.calls / "release"
        (self.repo / "wait_drafter.py").write_text(
            "import os, time\nfrom pathlib import Path\n"
            f"Path({str(ready)!r}).write_text(f'{{os.getpid()}}\\n')\n"
            f"while not Path({str(release)!r}).exists(): time.sleep(0.02)\n"
            "Path('drafts/orders/held.md').write_text('# Drafted\\n')\n"
        )
        self.toml('[drafters]\nhard = "python3 wait_drafter.py"\n')
        proc = self.draft("hard", "held", "--timeout", "30", wait=False)
        child_pid = None
        try:
            deadline = time.monotonic() + 10
            while not (ready.exists() and ready.read_text().endswith("\n")) and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(ready.exists() and ready.read_text().endswith("\n"), "the drafter did not start")
            child_pid = int(ready.read_text().strip())
            self.assertIsNone(proc.poll())
            other_cmd = [sys.executable, "-B", str(KERNEL), "draft", "hard", str(self.brief), "other-draft"]
            blocked = subprocess.run(other_cmd, cwd=other, env={**self.env, "FAKE_MODE": "ok", "FAKE_NAME": "other-draft"},
                                     stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
            self.assertEqual(blocked.returncode, 2, blocked.stdout + blocked.stderr)
            self.assertIn("memory budget is spent", blocked.stderr)
            self.assertFalse((other / ".ceo" / "draft.lock").exists())
            self.assertFalse((other / ".ceo" / "drafts" / "other-draft.log").exists())
            self.assertEqual([t["ended"] for t in ceo.read_json(other / ".ceo" / "drafts" / "other-draft.json")["tries"]], ["refused"])
            with mock.patch.dict(os.environ, {"CEO_HOME": str(home)}):
                with self.assertRaisesRegex(ceo.Refused, "memory budget is spent"):
                    ceo.draw(other, "run", "002-next")
            proc.send_signal(signal.SIGKILL)
            proc.communicate(timeout=10)
            self.assertEqual(proc.returncode, -signal.SIGKILL)
            self.assertTrue(alive(child_pid))
            still = subprocess.run(other_cmd, cwd=other, env={**self.env, "FAKE_MODE": "ok", "FAKE_NAME": "other-draft"},
                                   stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
            self.assertEqual(still.returncode, 2, still.stdout + still.stderr)
            self.assertIn("memory budget is spent", still.stderr)
            same = self.draft("hard", "second")
            self.assertEqual(same.returncode, 2, same.stdout + same.stderr)
            self.assertIn("another drafter is already running", same.stderr)
            with mock.patch.dict(os.environ, {"CEO_HOME": str(home)}):
                with self.assertRaisesRegex(ceo.Refused, "memory budget is spent"):
                    ceo.draw(other, "run", "002-next")
            release.touch()
            deadline = time.monotonic() + 10
            while (alive(child_pid) or any(ceo.held(p) for p in (home / "memory").iterdir())) and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertFalse(alive(child_pid))
            freed = subprocess.run(other_cmd, cwd=other, env={**self.env, "FAKE_MODE": "ok", "FAKE_NAME": "other-draft"},
                                   stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
            self.assertEqual(freed.returncode, 0, freed.stdout + freed.stderr)
            self.assertEqual((other / "drafts" / "orders" / "other-draft.md").read_text(), "# Drafted\n")
        finally:
            release.touch()
            if proc.poll() is None:
                proc.kill()
                proc.communicate(timeout=10)
            if child_pid is not None:
                deadline = time.monotonic() + 10
                while alive(child_pid) and time.monotonic() < deadline:
                    time.sleep(0.02)
                if alive(child_pid):
                    try:
                        os.kill(child_pid, signal.SIGKILL)
                    except OSError:
                        pass


if __name__ == "__main__":
    unittest.main()
