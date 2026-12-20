"""Bug 206: cutting a running order stops its worker, frees its lock and memory slot, and settles without done-when."""
import hashlib
import json
import os
import shlex
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_activity
import ceo_decisions
import ceo_run
import test_door
from test_ceo import alive, order_text
from test_tick import TickCase

STUBBORN = r'''
import os, signal, subprocess, sys, time
sys.stdin.buffer.read()
signal.signal(signal.SIGTERM, signal.SIG_IGN)
child = subprocess.Popen([sys.executable, "-c", "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(120)"],
                         start_new_session=True)
open(sys.argv[1], "w").write(f"{os.getpid()} {child.pid}")
while True:
    time.sleep(0.05)
'''


class CutStop(TickCase):
    def setUp(self):
        super().setUp()
        self.home = Path(self.env["CEO_HOME"])
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / "machine.toml").write_text("memory_budget_gb = 1\n")

    def share_path(self, slug):
        digest = hashlib.sha256(str(self.repo).encode()).hexdigest()[:12]
        return self.home / "memory" / f"{digest}.run.{slug}"

    def start_waiting(self, slug, *, done_when="test -f built", order_path=None):
        marker = self.tmp / "worker"
        began = self.tmp / f"worker-{slug}"
        worker = self.model("wait", str(marker), str(self.release))
        if order_path is None:
            self.commit_order(f"{slug}.md", order_text(done_when))
            order_path = f"orders/{slug}.md"
        proc = self.ceo_bg("run", order_path, "--worker", worker, "--timeout", "180")
        self.addCleanup(lambda: proc.poll() is None and (proc.kill(), proc.communicate(timeout=30)))
        self.wait_for(lambda: began.exists() and began.read_text().strip(), f"{slug} worker started")
        pid = int(began.read_text())
        self.kill_later([pid])
        return proc, pid

    def test_cut_stops_live_run_frees_slot_for_next_order_and_skips_done_when_on_recovery(self):
        probe = self.tmp / "done-when-ran"
        slug, next_slug = "127-cut-run", "128-next"
        script = f'if test -f built; then echo ran >> "{probe}"; fi\necho check >> "{probe}"\ntest -f built'
        proc, worker = self.start_waiting(slug, done_when=script)
        lock, share = self.repo / ".ceo/locks" / f"{slug}.run", self.share_path(slug)
        self.assertTrue(alive(worker) and ceo.held(lock) and ceo.held(share))
        # Uncut control: tick preserves the live run and its occupied slot.
        self.tick()
        self.assertIsNone(proc.poll())
        self.assertTrue(alive(worker) and ceo.held(lock) and ceo.held(share))
        before_checks = len(probe.read_text().splitlines())
        # Leave uncommitted work in the worktree to verify cut recovery keeps it without running done-when.
        wt = self.repo / ".ceo/wt" / slug
        (wt / "draft.txt").write_text("partial work\n")
        # Cut via git mv (.md -> .cut) and file a queued order waiting on the single memory slot.
        self.git("mv", f"orders/{slug}.md", f"orders/{slug}.cut")
        self.git("commit", "-qm", "Cut running order")
        self.commit_order(f"{next_slug}.md")
        self.tick("--worker", self.model("build"))
        self.wait_for(lambda: not alive(worker) and not ceo.held(lock) and not ceo.held(share),
                      "cut worker stopped and released its lock and memory slot")
        self.assertEqual(proc.wait(timeout=30), 2)
        self.assertFalse((self.run_dir(slug) / "result.json").exists())
        # Second tick settles the cut run without running done-when and starts the queued order in the freed slot.
        out = self.tick("--worker", self.model("build"))
        self.assertIn(f"recovered {slug}: its work is kept on order/{slug}-cut-1", out)
        self.assertEqual(len(probe.read_text().splitlines()), before_checks, "cut recovery ran done-when")
        self.assertFalse(wt.exists())
        self.assertFalse((self.repo / ".ceo/locks" / f"{slug}.cut").exists())
        self.assertEqual(self.git("show", f"order/{slug}-cut-1:draft.txt"), "partial work")
        self.wait_for((self.run_dir(next_slug) / "result.json").exists, "queued order ran in the freed slot")
        self.assertEqual(self.read(next_slug)["state"], "done")
        # Even with an earlier --source commit, starting a run whose .cut exists locally is refused.
        old = self.git("rev-parse", "HEAD~2")
        refused = self.ceo("run", f"orders/{slug}.md", "--source", old, "--worker", self.model("build"))
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)

    def test_cut_stops_sigterm_ignoring_worker_and_detached_child(self):
        slug = "129-stubborn"
        self.commit_order(f"{slug}.md")
        script, pids = self.tmp / "stubborn.py", self.tmp / "pids"
        script.write_text(STUBBORN)
        worker = shlex.join([sys.executable, "-B", str(script), str(pids)])
        proc = self.ceo_bg("run", f"orders/{slug}.md", "--worker", worker, "--timeout", "180")
        self.addCleanup(lambda: proc.poll() is None and (proc.kill(), proc.communicate(timeout=30)))
        self.wait_for(lambda: pids.exists() and len(pids.read_text().split()) == 2, "stubborn worker started")
        worker_pid, child_pid = map(int, pids.read_text().split())
        self.kill_later([worker_pid, child_pid])
        (self.repo / "orders" / f"{slug}.cut").write_text("Cut mid-run.\n")
        self.git("add", f"orders/{slug}.cut")
        self.git("commit", "-qm", "Cut stubborn run")
        self.tick()
        self.wait_for(lambda: not alive(worker_pid) and not alive(child_pid)
                      and not ceo.held(self.repo / ".ceo/locks" / f"{slug}.run")
                      and not ceo.held(self.share_path(slug)),
                      "stubborn worker and child stopped after grace", timeout=30)
        self.assertEqual(proc.wait(timeout=30), 2)

    def test_cut_pushed_only_to_origin_stops_local_running_worker(self):
        slug, idle = "130-remote-cut", "134-remote-idle"
        origin = self.tmp / "origin.git"
        git_env = {**self.env, "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "gc.auto", "GIT_CONFIG_VALUE_0": "0",
                   "GIT_CONFIG_KEY_1": "maintenance.auto", "GIT_CONFIG_VALUE_1": "false"}
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True, env=git_env)
        self.git("remote", "add", "origin", str(origin))
        self.commit_order(f"{slug}.md")
        self.commit_order(f"{idle}.md")
        self.run_dir(idle).mkdir(parents=True)
        ceo.write_json(self.run_dir(idle) / "result.json", {"order": f"orders/{idle}.md", "state": "failed"})
        self.git("push", "-q", "origin", "main")
        proc, worker = self.start_waiting(slug, order_path=f"orders/{slug}.md")
        # Push cuts from a separate clone so the local checkout does not have orders/*.cut.
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(origin), str(other)], check=True, env=git_env)
        for name in (slug, idle):
            (other / "orders" / f"{name}.cut").write_text("Cut on origin.\n")
        subprocess.run(["git", "add", f"orders/{slug}.cut", f"orders/{idle}.cut"], cwd=other, env=git_env, check=True)
        subprocess.run(["git", "commit", "-qm", "Cut on origin"], cwd=other, env=git_env, check=True)
        subprocess.run(["git", "push", "-q", "origin", "main"], cwd=other, env=git_env, check=True)
        self.assertFalse((self.repo / "orders" / f"{slug}.cut").exists())
        self.assertFalse((self.repo / "orders" / f"{idle}.cut").exists())
        self.tick()
        self.wait_for(lambda: not alive(worker) and not ceo.held(self.repo / ".ceo/locks" / f"{slug}.run")
                      and not ceo.held(self.share_path(slug)),
                      "remote cut stopped local worker and freed its slot")
        self.assertEqual(proc.wait(timeout=30), 2)
        events = [json.loads(line) for line in (self.repo / ".ceo/events.jsonl").read_text().splitlines()]
        self.assertTrue(any(row.get("event") == "cut" and row.get("slug") == slug for row in events))
        self.assertFalse(any(row.get("event") == "cut" and row.get("slug") == idle for row in events),
                         "an origin-only cut with no live run should not record a local cut event")

    def test_cut_stops_orphaned_worker_after_controller_crash(self):
        slug = "131-orphan"
        proc, worker = self.start_waiting(slug)
        lock, share = self.repo / ".ceo/locks" / f"{slug}.run", self.share_path(slug)
        # Crash the controller so only the orphaned worker holds the lock, group and memory slot.
        proc.send_signal(signal.SIGKILL)
        proc.communicate(timeout=30)
        self.assertTrue(alive(worker) and ceo.held(lock) and ceo.held(share))
        (self.repo / "orders" / f"{slug}.cut").write_text("Cut after crash.\n")
        self.git("add", f"orders/{slug}.cut")
        self.git("commit", "-qm", "Cut crashed run")
        self.tick()
        self.wait_for(lambda: not alive(worker) and not ceo.held(lock) and not ceo.held(share),
                      "orphaned worker stopped and freed its slot")

    def test_recycled_signed_and_group_pids_are_never_signaled(self):
        slug = "132-recycled"
        locks = self.repo / ".ceo/locks"
        locks.mkdir(parents=True)
        lock, meta = locks / f"{slug}.run", locks / f"{slug}.json"
        lock.write_text("99999\n")
        ceo.write_json(meta, {"order": f"orders/{slug}.md", "boot": ceo.boot(), "groups": [88888]})
        old = time.time() - 600
        os.utime(lock, (old, old))
        os.utime(meta, (old, old))
        now_t = time.time()
        # Both PIDs were born well after the lock/meta timestamps and hold no descriptor.
        fake_table = {99999: (1, 99999, now_t, 0), 88888: (1, 88888, now_t, 0), os.getpid(): (os.getppid(), os.getpgrp(), old, 0)}
        with patch.object(ceo_run, "held", return_value=True), \
             patch.object(ceo_activity, "cpu_processes", return_value=fake_table), \
             patch.object(ceo_activity, "has_descriptor", return_value=False), \
             patch.object(ceo_run, "signal_all") as hit, \
             patch.object(ceo_run, "stop") as stopped:
            for proc_fd in (True, False):
                with self.subTest(proc_fd=proc_fd), patch.object(Path, "exists", lambda p: proc_fd if str(p) == "/proc/self/fd" else os.path.exists(p)):
                    self.assertFalse(ceo_run.stop_cut(self.repo, slug, seen=set()))
            hit.assert_not_called()
            stopped.assert_not_called()
        # macOS fallback (no /proc/self/fd): a controller born before the lock mtime IS signaled.
        fake_table[99999] = (1, 99999, old - 1, 0)
        with patch.object(ceo_run, "held", return_value=True), \
             patch.object(ceo_activity, "cpu_processes", return_value=fake_table), \
             patch.object(Path, "exists", lambda p: False if str(p) == "/proc/self/fd" else os.path.exists(p)), \
             patch.object(ceo_run, "signal_all") as hit:
            self.assertTrue(ceo_run.stop_cut(self.repo, slug, seen=set()))
            hit.assert_called_once_with((99999,), (), signal.SIGTERM)

    def test_cut_stops_a_running_review(self):  # bug 174: a review of a cut order judges nothing that will land
        slug = "133-review"
        self.commit_order(f"{slug}.md")
        self.assertEqual(self.ceo("run", f"orders/{slug}.md", "--worker", self.model("build")).returncode, 0)
        pid_file, go = self.tmp / "rev-pid", self.tmp / "rev-go"
        self.addCleanup(go.touch)
        review = self.ceo_bg("review", f"orders/{slug}.md", "--reviewer", self.model("review-wait", str(pid_file), str(go)))
        self.addCleanup(lambda: review.poll() is None and (go.touch(), review.communicate(timeout=30)))
        self.wait_for(lambda: pid_file.exists() and pid_file.read_text().strip(), "reviewer started")
        rev_pid = int(pid_file.read_text())
        (self.repo / "orders" / f"{slug}.cut").write_text("Cut while in review.\n")
        self.git("add", f"orders/{slug}.cut")
        self.git("commit", "-qm", "Cut reviewed order")
        self.tick()
        self.assertNotEqual(review.wait(timeout=30), 0)
        self.wait_for(lambda: not alive(rev_pid), "reviewer stopped")
        self.assertFalse((self.repo / ".ceo/runs" / slug / "review.json").exists())


class CutSlot(test_door.DoorCase):
    def assert_slot_released_while_door_checks(self, older, latest, queued, wait_stopped, tick_args=()):
        """Hold older at the door's merge checks, stop cut latest, and verify queued starts before the door finishes."""
        gate_started, gate_release = self.tmp / "gate-started", self.tmp / "gate-release"
        self.gate(f"touch {shlex.quote(str(gate_started))}\n"
                  f"while [ ! -f {shlex.quote(str(gate_release))} ]; do sleep 0.1; done")
        (self.repo / "orders" / f"{latest}.cut").write_text("Land the approved earlier round.\n")
        self.commit_all(f"Cut {latest}")
        started = f"started the run of orders/{queued}.md"
        door = self.ceo_bg("door")
        self.addCleanup(lambda: door.poll() is None and (gate_release.touch(), door.communicate(timeout=90)))
        try:
            self.wait_for(gate_started.exists, "the older round reached its merge checks")
            out = self.tick("--worker", self.model("build"), *tick_args)
            wait_stopped()
            for _ in range(3):
                if started in out:
                    break
                out += self.tick("--worker", self.model("build"), *tick_args)
            build_started = started in out
            if build_started:
                queued_lock = self.repo / ".ceo" / "locks" / f"{queued}.run"
                self.wait_for(lambda: (self.run_dir(queued) / "result.json").exists() and not ceo.held(queued_lock),
                              "the queued order finished building")
            self.assertIsNone(door.poll(), "control: the merge check is still running")
        finally:
            gate_release.touch()
            out, err = door.communicate(timeout=90)
        self.assertEqual(door.returncode, 0, out + err)
        self.assertTrue(self.read(older).get("merged"), out + err)
        self.assertTrue(build_started, "the queued order kept waiting for the plan slot after the cut round ended")

    def hold_review(self, slug):
        pid_file, release = self.tmp / f"rev-pid-{slug}", self.tmp / f"rev-release-{slug}"
        review_lock = self.repo / ".ceo" / "locks" / f"{slug}.review"
        self.addCleanup(lambda: (release.touch(), self.wait_for(lambda: not ceo.held(review_lock), "reviewer released its lock")))
        return pid_file, release, review_lock

    def file_plan(self, first, second):
        plans = self.repo / "plans"
        plans.mkdir(exist_ok=True)
        (plans / "fixture.md").write_text(
            f"# Fixture\n\nat once 1\n\n- orders/{first}.md — original work\n- orders/{second}.md — independent work\n")
        self.commit_all("File the plan")

    def test_cut_review_releases_plan_slot_while_ceo_merged_earlier_round_checks(self):
        older, latest, queued = "111-first", "111-round-2", "112-next"
        self.commit_order(f"{older}.md")
        self.assertEqual(self.ceo("run", f"orders/{older}.md", "--worker", self.model("build")).returncode, 0)
        problem = dict(claim="Refinement is missing.", command="test -f refined", exit=1, counts=True)
        ceo.write_json(self.run_dir(older) / "review.json", dict(
            order=f"orders/{older}.md", commit=self.read(older)["head"], verdict="fails",
            ended=ceo.now("microseconds"), summary="One refinement was requested.", findings=[problem]))
        with self.stub.open("a") as stub:
            stub.write(f"""
elif mode == "fix":
    subprocess.run(["git", "merge", "--no-edit", "order/{older}"], check=True)
    open("refined", "w").close()
    subprocess.run(["git", "add", "refined"], check=True)
    subprocess.run(["git", "commit", "-qm", "Refine the build"], check=True)
""")
        pid_file, release, review_lock = self.hold_review(latest)
        self.tick_while(lambda: pid_file.exists() and pid_file.read_text().strip(), "fix round reached review",
                        "--worker", self.model("fix"), "--reviewer", self.model("review-wait", str(pid_file), str(release)))
        self.commit_order(f"{queued}.md")
        self.file_plan(older, queued)
        self.assertNotIn(f"started the run of orders/{queued}.md", self.tick("--worker", self.model("build")))
        self.assertFalse(self.run_dir(queued).exists(), "control: the running review occupies the slot")
        pid = int(pid_file.read_text())
        with patch.dict(os.environ, self.env):
            stall = dict(slug=older, since=ceo.now(), last_progress=time.time(), state="failed", last_log="")
            decision = ceo_decisions.apply(self.repo, stall, json.dumps(dict(
                decision="merge", reason="The original change passed and can land.",
                accepts=[dict(claim=problem["claim"], why="The refinement is outside the original change.")])))
        self.assertEqual(decision.get("decision"), "merge", decision)
        self.assert_slot_released_while_door_checks(
            older, latest, queued,
            lambda: self.wait_for(lambda: not alive(pid) and not ceo.held(review_lock), "the cut review ended"))

    def slow_worker(self, slug, seconds):
        """Make the fake agent linger when it builds slug, so a queued order started too early is still running later."""
        linger = f"if os.path.basename(os.getcwd()) == {slug!r}:\n    time.sleep({seconds})\n"
        for script, head in ((self.tmp / "agent" / "claude", "import sys\n"), (self.stub, "import json, os, subprocess, sys, time\n")):
            text = script.read_text()
            self.assertIn(head, text)
            script.write_text(text.replace(head, "import json, os, subprocess, sys, time\n" + linger, 1))
        lock = self.repo / ".ceo" / "locks" / f"{slug}.run"
        self.addCleanup(self.wait_for, lambda: not ceo.held(lock), f"the slow {slug} worker finished")

    def test_cut_review_releases_plan_slot_while_surviving_earlier_round_checks(self):
        self.assert_review_cut_releases_slot("113-first", "113-round-2", "114-next")

    def test_cut_review_releases_plan_slot_to_slow_queued_worker(self):
        self.slow_worker("118-next", 3)
        self.assert_review_cut_releases_slot("117-first", "117-round-2", "118-next")

    def assert_review_cut_releases_slot(self, older, latest, queued):
        self.reviewed(older, worker="own", reviewer="clean")
        self.assertEqual(self.read(older, "review.json")["verdict"], "survives")
        self.commit_order(f"{latest}.md", f"# Round 2\nROUND: 2\nREPLACES: orders/{older}.md\n" + order_text("test -f built", title=""))
        self.assertEqual(self.ceo("run", f"orders/{latest}.md", "--worker", self.model("build")).returncode, 0)
        pid_file, release, review_lock = self.hold_review(latest)
        review = self.ceo_bg("review", f"orders/{latest}.md", "--reviewer", self.model("review-wait", str(pid_file), str(release)))
        self.addCleanup(lambda: review.poll() is None and (release.touch(), review.communicate(timeout=30)))
        self.wait_for(lambda: pid_file.exists() and pid_file.read_text().strip(), "round 2 reviewer started")
        self.commit_order(f"{queued}.md")
        self.file_plan(older, queued)
        self.assertNotIn(f"started the run of orders/{queued}.md", self.tick("--worker", self.model("build")))
        self.assertFalse(self.run_dir(queued).exists(), "control: the running review occupies the slot")
        pid = int(pid_file.read_text())
        self.assert_slot_released_while_door_checks(
            older, latest, queued,
            lambda: self.wait_for(lambda: not alive(pid) and not ceo.held(review_lock), "the cut review ended"))
        self.assertNotEqual(review.wait(timeout=30), 0)

    def test_cut_run_releases_plan_slot_while_surviving_earlier_round_checks(self):
        older, latest, queued = "115-first", "115-round-2", "116-next"
        gate_started, gate_release = self.tmp / "gate-started", self.tmp / "gate-release"
        self.reviewed(older, worker="own", reviewer="clean")
        self.assertEqual(self.read(older, "review.json")["verdict"], "survives")
        self.commit_order(f"{latest}.md", f"# Round 2\nROUND: 2\nREPLACES: orders/{older}.md\n" + order_text("test -f built", title=""))
        self.gate(f"touch {shlex.quote(str(gate_started))}\n"
                  f"while [ ! -f {shlex.quote(str(gate_release))} ]; do sleep 0.1; done")
        marker, began = self.tmp / "worker-mark", self.tmp / f"worker-mark-{latest}"
        run_lock = self.repo / ".ceo" / "locks" / f"{latest}.run"
        self.addCleanup(lambda: (self.release.touch(), self.wait_for(lambda: not ceo.held(run_lock), "worker released its lock")))
        proc = self.ceo_bg("run", f"orders/{latest}.md", "--worker", self.model("wait", str(marker), str(self.release)))
        self.addCleanup(lambda: proc.poll() is None and (self.release.touch(), proc.communicate(timeout=30)))
        self.wait_for(lambda: began.exists() and began.read_text().strip(), "round 2 worker started")
        pid = int(began.read_text())
        self.kill_later([pid])
        (self.repo / "orders" / f"{latest}.cut").write_text("Land the approved earlier round.\n")
        self.commit_all(f"Cut {latest}")
        door = self.ceo_bg("door")
        self.addCleanup(lambda: door.poll() is None and (gate_release.touch(), door.communicate(timeout=90)))
        try:
            self.wait_for(gate_started.exists, "the older round reached its merge checks")
            self.tick()
            self.wait_for(lambda: not alive(pid) and not ceo.held(run_lock), "the cut run ended")
            self.assertEqual(proc.wait(timeout=30), 2)
            out = self.tick()  # recovers the cut run, clearing .ceo/runs/<latest>
            self.assertIn(f"recovered {latest}:", out)
            self.assertFalse(self.run_dir(latest).exists())
            self.commit_order(f"{queued}.md")  # queued only now, so no earlier tick can start it before the slot check
            self.file_plan(older, queued)
            self.assertFalse(self.run_dir(queued).exists(), "control: the queued order waited for the slot check")
            out = self.tick("--worker", self.model("build"))
            started = f"started the run of orders/{queued}.md"
            build_started = started in out
            if build_started:
                queued_lock = self.repo / ".ceo" / "locks" / f"{queued}.run"
                self.wait_for(lambda: (self.run_dir(queued) / "result.json").exists() and not ceo.held(queued_lock),
                              "the queued order finished building")
            self.assertIsNone(door.poll(), "control: the merge check is still running")
        finally:
            gate_release.touch()
            out, err = door.communicate(timeout=90)
        self.assertEqual(door.returncode, 0, out + err)
        self.assertTrue(self.read(older).get("merged"), out + err)
        self.assertTrue(build_started, "the recovered cut round stole the plan slot from the queued order")


if __name__ == "__main__":
    unittest.main()
