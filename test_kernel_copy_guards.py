"""Additional guard tests for kernel copy updates, startup entrypoint baselines, and crash recovery."""
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
from contextlib import suppress
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_release
import test_kernel_copy


class KernelCopyGuards(test_kernel_copy.KernelCopyBase):
    def test_broken_entrypoint_swapped_before_startup_hashes_is_rejected_until_valid_fix_lands(self):
        # Companion to Finding 1: entrypoint changed before startup hashes to broken syntax must be rejected
        # without crashing, and a subsequent valid entrypoint must trigger re-exec after the existing guards.
        site = self.tmp / "site-broken"
        site.mkdir()
        (site / "sitecustomize.py").write_text(
            "import os, sys, time\n"
            "from pathlib import Path\n"
            "def pause(frame, event, arg):\n"
            "    if event == 'call' and frame.f_code.co_filename == os.environ['ENTRYPOINT']:\n"
            "        sys.settrace(None)\n"
            "        ready = Path(os.environ['READY'])\n"
            "        if not ready.exists():\n"
            "            ready.touch()\n"
            "            deadline = time.monotonic() + 30\n"
            "            while not Path(os.environ['RESUME']).exists() and time.monotonic() < deadline:\n"
            "                time.sleep(0.02)\n"
            "sys.settrace(pause)\n"
        )
        entrypoint = self.kernel / "ceo.py"
        original = entrypoint.read_text()
        ready, resume = self.tmp / "loaded-broken", self.tmp / "resume-broken"
        env = {**self.env, "PYTHONPATH": str(site), "ENTRYPOINT": str(entrypoint),
               "READY": str(ready), "RESUME": str(resume)}
        out = self.tmp / "tick-broken-entry.out"
        with out.open("w") as log:
            proc = subprocess.Popen([sys.executable, str(entrypoint), "tick", "--every", "0.2"],
                                    cwd=self.repo, env=env, stdout=log, stderr=log, start_new_session=True)
        self.addCleanup(lambda: (proc.poll() is None and os.killpg(proc.pid, signal.SIGTERM), proc.wait(timeout=20)))
        self.addCleanup(resume.touch)
        self.wait_for(ready.exists, "Python loaded original entrypoint before module body", timeout=10)
        try:
            entrypoint.write_text(original + "\ndef broken(:\n")
        finally:
            resume.touch()
        warning = "ceo: the kernel's new code does not compile (ceo.py:"
        self.wait_for(lambda: warning in out.read_text(), "tick rejected broken entrypoint from startup", timeout=15)
        status = self.repo / "STATUS.md"
        last_tick = lambda: next((line for line in status.read_text().splitlines() if line.startswith("Last tick:")), "")
        for _ in range(2):
            previous = last_tick()
            self.wait_for(lambda: last_tick() != previous, "tick kept running old entrypoint past broken file", timeout=10)
        self.assertIsNone(proc.poll(), out.read_text())
        self.assertEqual(out.read_text().count(warning), 1, out.read_text())
        self.assertEqual(self.restarted(), [])

        fixed = original.replace("    sys.exit(main())",
                                 "    print('fixed entrypoint is running', flush=True)\n"
                                 "    sys.exit(main())")
        self.assertNotEqual(fixed, original)
        entrypoint.write_text(fixed)
        self.wait_for(lambda: "fixed entrypoint is running" in out.read_text(),
                      "tick re-execed onto valid entrypoint after broken startup swap", timeout=15)
        self.assertIsNone(proc.poll(), out.read_text())
        self.assertEqual(len(self.restarted()), 1)

    def test_untracked_top_level_and_nested_tools_scratch_files_never_block_tracked_tools_restart(self):
        # Companion to Finding 2: broken untracked files at top level and nested under tools/ must not block
        # or trigger false compile errors when a tracked tools/ module update arrives.
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("kernel_fetch_minutes = 0.01\n")
        (self.kernel / "scratch_probe.py").write_text("def broken_top(:\n")
        nested = self.kernel / "tools" / "local_notes" / "wip.py"
        nested.parent.mkdir(parents=True)
        nested.write_text("class Incomplete(\n")
        out = self.tmp / "tick-untracked.out"
        with out.open("w") as log:
            proc = subprocess.Popen([sys.executable, str(self.kernel / "ceo.py"), "tick", "--every", "0.2"],
                                    cwd=self.repo, env=self.env, stdout=log, stderr=log, start_new_session=True)
        self.addCleanup(lambda: (proc.poll() is None and os.killpg(proc.pid, signal.SIGTERM), proc.wait(timeout=20)))
        status = self.repo / "STATUS.md"
        self.wait_for(status.exists, "tick started", timeout=10)
        last_tick = lambda: next((line for line in status.read_text().splitlines() if line.startswith("Last tick:")), "")
        for _ in range(2):
            previous = last_tick()
            self.wait_for(lambda: last_tick() != previous, "tick completed passes with untracked scratch files", timeout=10)
        self.assertNotIn("does not compile", out.read_text())
        self.assertEqual(self.restarted(), [])

        tool = self.pusher / "tools" / "score.py"
        tool.write_text(tool.read_text() + "\nprint('tracked tools update loaded', flush=True)\n")
        self.g(self.pusher, "commit", "-qam", "tracked tools update")
        self.g(self.pusher, "push", "-q", "origin", "main", "main:released")
        target = self.head(self.pusher)
        self.wait_for(lambda: self.head(self.kernel) == target, "tick pulled tracked tools update", timeout=20)
        self.wait_for(lambda: "tracked tools update loaded" in out.read_text(),
                      "tick restarted onto tracked tools update despite broken untracked files", timeout=15)
        self.assertIsNone(proc.poll(), out.read_text())
        self.assertNotIn("does not compile", out.read_text())
        self.assertEqual(len(self.restarted()), 1)

    def test_failed_startup_listing_keeps_a_disk_baseline_that_ignores_scratch_and_sees_a_tools_update(self):
        # Companion to the round's finding: git ls-files failing once before imports must neither lose the
        # baseline (a tools/ update board lands after imports still restarts the tick) nor count untracked
        # scratch as code (no restart naming it, no compile refusal).
        (self.kernel / "scratch_probe.py").write_text("def broken_top(:\n")
        tool = self.pusher / "tools" / "score.py"
        tool.write_text(tool.read_text() + "\nprint('tools update after failed listing loaded', flush=True)\n")
        self.g(self.pusher, "commit", "-qam", "tracked tools update")
        self.g(self.pusher, "push", "-q", "origin", "main", "main:released")
        target = self.head(self.pusher)
        failed, ready, resume = (self.tmp / name for name in ("ls-failed", "ls-ready", "ls-resume"))
        shim = self.tmp / "shim-ls"
        shim.mkdir()
        (shim / "git").write_text(f"""#!/bin/sh
if [ "$1" = ls-files ] && [ ! -e '{failed}' ]; then touch '{failed}'; exit 1; fi
if [ "$1 $2" = "rev-parse --show-toplevel" ] && [ "$PWD" = '{self.repo}' ] && [ ! -e '{ready}' ]; then
  touch '{ready}'
  while [ ! -e '{resume}' ]; do sleep 0.05; done
fi
exec '{shutil.which("git")}' "$@"
""")
        (shim / "git").chmod(0o755)
        out = self.tmp / "tick-ls-failed.out"
        with out.open("w") as log:
            proc = subprocess.Popen([sys.executable, str(self.kernel / "ceo.py"), "tick", "--every", "0.2"],
                                    cwd=self.repo, env={**self.env, "PATH": f"{shim}{os.pathsep}{self.env['PATH']}"},
                                    stdout=log, stderr=log, start_new_session=True)
        self.addCleanup(lambda: (proc.poll() is None and os.killpg(proc.pid, signal.SIGTERM), proc.wait(timeout=20)))
        self.addCleanup(resume.touch)
        self.wait_for(ready.exists, "tick finished imports with a failed startup listing", timeout=10)
        try:
            self.assertTrue(failed.exists(), "the startup listing never failed")
            board = self.kernel_ceo(self.kernel, "board", "--name", "p", "--host", "h")
            self.assertEqual(board.returncode, 0, board.stderr)
            self.assertEqual(self.head(self.kernel), target)
        finally:
            resume.touch()
        self.wait_for(lambda: "tools update after failed listing loaded" in out.read_text(),
                      "tick restarted onto the tools update", timeout=15)
        status = self.repo / "STATUS.md"
        self.wait_for(status.exists, "tick passed", timeout=10)
        last_tick = lambda: next((line for line in status.read_text().splitlines() if line.startswith("Last tick:")), "")
        for _ in range(2):
            previous = last_tick()
            self.wait_for(lambda: last_tick() != previous, "tick passed on the new code", timeout=10)
        self.assertIsNone(proc.poll(), out.read_text())
        self.assertNotIn("does not compile", out.read_text())
        rows = self.restarted()
        self.assertEqual(len(rows), 1, rows)
        self.assertIn("(tools/score.py)", rows[0]["sentence"], "untracked scratch read as a code change")

    def test_fetch_stamp_stays_compatible_with_single_float_readers_and_writers_across_upgrade(self):
        # Companion to Finding 3: ceo-kernel-fetch stays a single float for legacy readers, and a legacy
        # single-float write (leaving an older .mono behind) is still honored by both tick and board.
        env, fetches = self.fetch_counter()
        target = self.push_new("v2")
        tick = self.kernel_ceo(self.kernel, "tick", env=env)
        self.assertEqual(tick.returncode, 0, tick.stderr)
        self.assertEqual(self.head(self.kernel), target)
        stamp_path = self.kernel / ".git" / "ceo-kernel-fetch"
        raw = stamp_path.read_text(encoding="ascii").strip()
        # A legacy reader does float(raw) on ceo-kernel-fetch.
        parsed = float(raw)
        self.assertGreater(parsed, 0)
        self.assertEqual(len(raw.split()), 1, f"expected legacy-compatible single float stamp, got {raw!r}")

        # Simulate a legacy writer refreshing ceo-kernel-fetch with a newer single-float timestamp while an
        # older .mono companion file (from a much earlier fetch) remains on disk.
        (self.kernel / ".git" / "ceo-kernel-fetch.mono").write_text("1000.000000 1.000000\n", encoding="ascii")
        stamp_path.write_text(f"{time.time():.6f}\n", encoding="ascii")
        self.push_new("v3")
        for cmd in (("board", "--name", "p", "--host", "h"), ("tick",)):
            done = self.kernel_ceo(self.kernel, *cmd, env=env)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(fetches.read_text().splitlines(), [str(self.kernel)],
                         "new tick or board ignored a fresh legacy single-float stamp")
        self.assertEqual(self.head(self.kernel), target)

    def test_unfinished_cherry_pick_and_concurrent_merge_leave_head_and_state_unchanged(self):
        # Companion to Finding 4: other in-progress Git operations (cherry-pick with clean tree, or a merge
        # started concurrently after preflight) must leave HEAD, index, and operation state untouched.
        before = self.head(self.kernel)
        self.g(self.kernel, "switch", "-q", "-c", "empty-change")
        self.g(self.kernel, "commit", "-q", "--allow-empty", "-m", "empty commit")
        picked = self.head(self.kernel)
        self.g(self.kernel, "switch", "-q", "main")
        cp = subprocess.run(["git", "cherry-pick", picked], cwd=self.kernel, env=self.env,
                            capture_output=True, text=True)
        self.assertEqual(cp.returncode, 1)
        self.assertEqual(self.g(self.kernel, "status", "--porcelain", "-uno"), "")
        self.assertEqual(self.g(self.kernel, "rev-parse", "CHERRY_PICK_HEAD"), picked)

        target = self.push_new("v2")
        for _ in range(2):
            tick = self.kernel_ceo(self.kernel, "tick")
            self.assertEqual(tick.returncode, 0, tick.stderr)
        self.assertEqual(self.g(self.kernel, "rev-parse", "origin/released"), target)
        self.assertEqual(self.g(self.kernel, "rev-parse", "CHERRY_PICK_HEAD"), picked)
        self.assertEqual(self.head(self.kernel), before)
        rows = self.kernel_events()
        self.assertEqual(len(rows), 1, rows)
        self.assertIn("unfinished cherry-pick", rows[0]["sentence"])

        # Concurrent merge started right after preflight must abort before touching HEAD or worktree.
        other = self.tmp / "other-merge"
        self.g(self.tmp, "clone", "-q", str(self.origin), str(other))
        self.g(other, "reset", "-q", "--hard", before)
        self.g(other, "switch", "-q", "-c", "rollback")
        (other / "NOTES.txt").write_text("temp\n")
        self.g(other, "commit", "-qam", "temp edit")
        self.g(other, "revert", "--no-edit", "HEAD")
        rollback = self.head(other)
        self.g(other, "switch", "-q", "main")
        real_git = ceo_release.git
        started_merge = False

        def merge_after_preflight(*args, **kwargs):
            nonlocal started_merge
            result = real_git(*args, **kwargs)
            if args[:2] == ("merge-base", "--is-ancestor") and not started_merge:
                self.assertEqual(result.returncode, 0)
                self.g(other, "merge", "--no-ff", "--no-commit", "rollback")
                started_merge = True
            return result

        with patch.dict(os.environ, self.env), patch.object(ceo_release, "KERNEL", other / "ceo.py"), \
                patch.object(ceo_release, "git", side_effect=merge_after_preflight):
            ceo_release.update_kernel(self.repo)
        self.assertEqual(self.head(other), before)
        self.assertEqual(self.g(other, "rev-parse", "MERGE_HEAD"), rollback)
        self.assertEqual(self.g(other, "status", "--porcelain", "-uno"), "")

    def test_interrupted_detached_ff_finishes_cleanly_and_local_edits_after_kill_are_preserved(self):
        # Companion to Finding 5: (a) an interrupted fast-forward on a detached clone finishes cleanly on the
        # next board call without touching the project; (b) if a local edit is made after the crash, the next
        # tick preserves the local edit and leaves HEAD unchanged.
        def run_killed_board(clone):
            shim = self.tmp / f"shims-{clone.name}"
            shim.mkdir()
            wrap = shim / "git"
            wrap.write_text(
                "#!/bin/sh\n"
                'if [ "$PWD" = "$KERNEL_COPY" ]; then\n'
                "  for word do\n"
                '    if [ "$word" = read-tree ] || [ "$word" = merge ]; then\n'
                '      "$REAL_GIT" "$@" || exit $?\n'
                '      touch "$WORKTREE_READY"\n'
                "      for attempt in 1 2 3 4 5 6 7 8 9 10; do\n"
                '        [ -f "$RELEASE" ] && break\n'
                "        sleep 1\n"
                "      done\n"
                '      touch "$GIT_FINISHED"\n'
                "      exit 0\n"
                "    fi\n"
                "  done\n"
                "fi\n"
                'exec "$REAL_GIT" "$@"\n'
            )
            wrap.chmod(0o755)
            ready, release, finished = (self.tmp / f"{clone.name}-{n}" for n in ("ready", "release", "done"))
            env = {**self.env, "PATH": f"{shim}{os.pathsep}{self.env['PATH']}", "REAL_GIT": shutil.which("git"),
                   "KERNEL_COPY": str(clone), "WORKTREE_READY": str(ready), "RELEASE": str(release),
                   "GIT_FINISHED": str(finished)}
            with subprocess.Popen([sys.executable, str(clone / "ceo.py"), "board", "--name", "p", "--host", "h"],
                                  cwd=self.repo, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
                try:
                    self.wait_for(ready.exists, "read-tree finished updating worktree", timeout=10)
                finally:
                    proc.kill()
                    proc.wait(timeout=5)
                    release.touch()
            self.wait_for(finished.exists, "worktree helper exited", timeout=12)
            self.wait_for(lambda: not (clone / ".git" / "HEAD.lock").exists(), "HEAD.lock released", timeout=5)

        # (a) Detached clone interrupted after read-tree finishes on next board even within default 60m interval.
        book = self.tmp / "book-detached"
        self.g(self.tmp, "clone", "-q", str(self.origin), str(book))
        self.g(book, "checkout", "-q", "--detach")
        target = self.push_new("v2")
        run_killed_board(book)
        before_repo = test_kernel_copy.snapshot_files(self.repo)
        retry_board = self.kernel_ceo(book, "board", "--name", "p", "--host", "h")
        self.assertEqual(retry_board.returncode, 0, retry_board.stderr)
        self.assertEqual(self.head(book), target)
        self.assertEqual(self.g(book, "status", "--porcelain", "-uno"), "")
        self.assertEqual(test_kernel_copy.snapshot_files(self.repo), before_repo)

        # (b) Main clone interrupted after read-tree, then locally edited: next tick must NOT alter local work.
        before = self.head(self.kernel)
        run_killed_board(self.kernel)
        (self.kernel / "NOTES.txt").write_text("precious local work\n")
        retry_tick = self.kernel_ceo(self.kernel, "tick")
        self.assertEqual(retry_tick.returncode, 0, retry_tick.stderr)
        self.assertEqual(self.head(self.kernel), before)
        self.assertEqual((self.kernel / "NOTES.txt").read_text(), "precious local work\n")

    def test_noisy_reference_transaction_hook_on_detached_tick_prepared_and_committed_does_not_hang(self):
        # Companion to Finding 6: a reference-transaction hook flooding stderr during both prepared and
        # committed phases on a detached clone during tick must not block or fail the fast-forward.
        hooks = self.tmp / "hooks-detached"
        hooks.mkdir()
        hook, marker = hooks / "reference-transaction", self.tmp / "hook-phases"
        hook.write_text(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            "from pathlib import Path\n"
            "updates = sys.stdin.read().splitlines()\n"
            "if any(line.endswith(' HEAD') for line in updates):\n"
            "    with Path(os.environ['HOOK_MARKER']).open('a') as out:\n"
            "        out.write(f'{sys.argv[1]} {os.getpgrp()}\\n')\n"
            "    for i in range(4096):\n"
            "        os.write(2, f'Detached ref hook {sys.argv[1]} {i}: verbose diagnostic output\\n'.encode())\n"
        )
        hook.chmod(0o755)
        self.g(self.kernel, "checkout", "-q", "--detach")
        target = self.push_new("v2")
        env = {**self.env, "HOOK_MARKER": str(marker), "GIT_CONFIG_COUNT": "1",
               "GIT_CONFIG_KEY_0": "core.hooksPath", "GIT_CONFIG_VALUE_0": str(hooks)}
        with subprocess.Popen([sys.executable, str(self.kernel / "ceo.py"), "tick"],
                              cwd=self.repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) as tick:
            try:
                _, stderr = tick.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                with suppress(OSError, ValueError):
                    for line in marker.read_text().splitlines():
                        os.killpg(int(line.split()[1]), signal.SIGKILL)
                tick.kill()
                tick.communicate(timeout=5)
                self.fail("tick hung while reference-transaction hook wrote diagnostics")
        self.assertEqual(tick.returncode, 0, stderr)
        phases = [line.split()[0] for line in marker.read_text().splitlines()]
        self.assertIn("prepared", phases)
        self.assertIn("committed", phases)
        self.assertEqual(self.head(self.kernel), target)

    def test_attached_clone_nested_deep_under_a_review_checkout_is_never_fetched_or_moved(self):
        # Companion to the round-3 finding: a .ceo component four levels up, on an attached main, still stops it.
        nested = self.tmp / "proj" / ".ceo" / "review" / "848-round-2" / "baseline" / "vendor" / "kernel"
        nested.parent.mkdir(parents=True)
        self.g(self.tmp, "clone", "-q", str(self.origin), str(nested))
        pinned = self.head(nested)
        self.push_new()
        env, fetches = self.fetch_counter()
        for cmd in (("tick",), ("board", "--name", "p", "--host", "h")):
            done = self.kernel_ceo(nested, *cmd, env=env)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.g(nested, "branch", "--show-current"), "main")
        self.assertEqual(self.head(nested), pinned, "the nested clone was moved toward origin/released")
        self.assertFalse((nested / ".git" / "ceo-kernel-fetch").exists(), "the nested clone took the fetch lock")
        ran = fetches.read_text().splitlines() if fetches.exists() else []
        self.assertEqual([line for line in ran if Path(line).resolve() == nested.resolve()], [])
        self.assertEqual(self.kernel_events(), [])

    def test_a_dot_ceo_above_both_project_and_kernel_does_not_stop_the_update(self):
        # The other side of the round-3 rule: a worker's checkout under .ceo holding both scratch fixtures.
        ambient = self.tmp / "host" / ".ceo" / "wt" / "848-round-3" / "scratch"
        ambient.mkdir(parents=True)
        self.g(self.tmp, "init", "-q", str(ambient.parent))  # the worker's checkout itself is a Git checkout
        project = ambient / "repo"
        shutil.copytree(self.repo, project, symlinks=True)
        kernel = ambient / "kernel"
        self.g(self.tmp, "clone", "-q", str(self.origin), str(kernel))
        target = self.push_new()
        done = self.kernel_ceo(kernel, "board", "--name", "p", "--host", "h", cwd=project)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head(kernel), target, "a .ceo shared with the project stopped the kernel's update")

    def test_a_review_clone_beside_the_project_under_one_review_folder_is_never_fetched_or_moved(self):
        # Companion to the round-1 finding of 859: siblings under one .ceo share no checkout, however deep the
        # folder they share (review/<slug>), on an attached main, from tick and board alike.
        review = self.tmp / "host" / ".ceo" / "review" / "859"
        review.mkdir(parents=True)
        baseline, project = review / "baseline", review / "head"
        self.g(self.tmp, "clone", "-q", str(self.origin), str(baseline))
        shutil.copytree(self.repo, project, symlinks=True)
        pinned = self.head(baseline)
        self.push_new()
        env, fetches = self.fetch_counter()
        for cmd in (("tick",), ("board", "--name", "p", "--host", "h")):
            done = self.kernel_ceo(baseline, *cmd, env=env, cwd=project)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.head(baseline), pinned, "the review's baseline was moved toward origin/released")
        self.assertFalse((baseline / ".git" / "ceo-kernel-fetch").exists(), "the baseline took the fetch lock")
        self.assertFalse(fetches.exists() and fetches.read_text(), "the baseline was fetched")
        self.assertEqual([row for row in ceo.events(project)[0] if row["event"] == "kernel"], [])


class JoinedWithMain(unittest.TestCase):
    def test_every_python_file_gate_caps_fits_its_cap_in_the_join_with_main(self):
        # Companion to round 2's finding (ceo_tick.py joined with main at c0adbedf was 32,030 bytes): every file
        # gate.sh caps, in the tree the door builds from this head and main, under its cap from that tree's oversize.txt.
        here = Path(__file__).resolve().parent

        def git(*args):
            return subprocess.run(["git", "-C", str(here), *args], capture_output=True)

        main = ""
        for ref in ("refs/remotes/origin/main", "refs/heads/main"):
            found = git("rev-parse", "-q", "--verify", ref + "^{commit}")
            if found.returncode == 0:
                main = found.stdout.decode().strip()
                break
        if not main:
            self.skipTest("no main here to join with")
        joined = git("merge-tree", "--write-tree", "HEAD", main)
        if joined.returncode:
            self.skipTest("this head and main do not join cleanly here")
        tree = joined.stdout.decode().split()[0]
        caps = {}
        listed = git("show", f"{tree}:oversize.txt")
        for line in listed.stdout.decode().splitlines() if listed.returncode == 0 else []:
            name, _, rest = line.partition(" ")
            if name.startswith("test_") and rest.strip().isdecimal():
                caps[name] = int(rest)
        entries = git("ls-tree", "-r", "-l", "-z", tree)
        self.assertEqual(entries.returncode, 0, entries.stderr)
        over, seen = [], 0
        for entry in entries.stdout.split(b"\0"):
            if not entry:
                continue
            meta, path = entry.split(b"\t", 1)
            mode, kind, _, size = meta.split()
            path = os.fsdecode(path)
            folder, _, name = path.rpartition("/")
            if kind != b"blob" or mode == b"120000" or folder not in ("", "ears", "tools"):
                continue
            if not name.endswith(".py") or name.startswith("."):
                continue
            seen += 1
            cap = caps.get(path, 32000) if not folder else 32000
            if int(size) > cap:
                over.append(f"{path}: {int(size)} bytes, over {cap}")
        self.assertGreater(seen, 0, "the joined tree lists no Python file gate.sh caps")
        self.assertEqual(over, [], f"joined with main {main[:12]} as tree {tree[:12]}")


if __name__ == "__main__":
    unittest.main()
