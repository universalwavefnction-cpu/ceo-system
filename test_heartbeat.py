"""Tests for the independent heartbeat outside the tick (ceo_heartbeat.py, ceo.py, ceo_release.py)."""
import ast
import contextlib
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import ceo_base
import ceo_heartbeat
import ceo_workspace
from test_door import DoorCase
from test_tick import CEO, TickCase

KERNEL = Path(__file__).resolve().parent


def _held(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


class HeartbeatCase(TickCase):
    def setUp(self):
        super().setUp()
        with open(self.repo / "ceo.toml", "a", encoding="utf-8") as conf:
            conf.write('ceo = ""\n')
        self.git("add", "-A")
        self.git("commit", "-qm", "heartbeat scene")
        (self.repo / ".ceo" / "locks").mkdir(parents=True, exist_ok=True)
        self._holders = []

    def tearDown(self):
        for proc in self._holders:
            with contextlib.suppress(Exception):
                os.kill(proc.pid, signal.SIGKILL)
                proc.wait(timeout=10)
        super().tearDown()

    def hold_lock(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.Popen(
            [sys.executable, "-c",
             "import fcntl, os, sys, time\n"
             "fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o644)\n"
             "fcntl.flock(fd, fcntl.LOCK_EX)\n"
             "os.write(fd, b'%d\\n' % os.getpid())\n"
             "time.sleep(900)", str(path)],
            start_new_session=True)
        self._holders.append(proc)
        self.wait_for(lambda: path.exists() and path.stat().st_size and _held(path), f"{path.name} is held")
        return proc

    def heartbeat_events(self):
        found, bad = ceo_base.events(self.repo)
        self.assertEqual(bad, 0)
        return [row for row in found if row.get("event") == "heartbeat"]

    def _stamp_tick(self, status_ts, json_ts, every=60, timeout=1800):
        saved = self.repo / ".ceo" / "tick.json"
        saved.write_text(json.dumps({"every": every, "timeout": timeout}))
        os.utime(saved, (json_ts, json_ts))
        if status_ts is not None:
            stamp = datetime.fromtimestamp(status_ts, timezone.utc).isoformat(timespec="seconds")
            (self.repo / "STATUS.md").write_text(f"Last tick: {stamp}\n")


class Contract(HeartbeatCase):
    def test_copied_facts_and_event_rows_match_the_kernel(self):
        self.assertEqual(ceo_heartbeat.NET, ceo_base.NET)
        self.assertEqual(ceo_heartbeat.MIN_LIMIT, 3 * ceo_base.NET)
        self.assertEqual(ceo_heartbeat.MIN_LIMIT, 900)
        # Event row round-trips through ceo_base.events() cleanly.
        t0 = 1_760_000_000.25
        ceo_heartbeat._event(self.repo, "the tick was silent   test", t0)
        found, bad = ceo_base.events(self.repo)
        self.assertEqual((bad, len(found)), (0, 1))
        self.assertEqual(found[0], {
            "time": datetime.fromtimestamp(t0, timezone.utc).isoformat(timespec="microseconds"),
            "event": "heartbeat", "slug": "", "sentence": "the tick was silent test",
        })

    def test_imports_no_kernel_module_calls_no_banned_ops_and_refuses_without_ceo_dir(self):
        calls = {node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
                 for node in ast.walk(ast.parse((KERNEL / "ceo_heartbeat.py").read_text(encoding="utf-8")))
                 if isinstance(node, ast.Call)}
        self.assertEqual(calls & {"kill", "killpg", "terminate", "send_signal", "unlink", "remove", "rmtree", "rmdir"},
                         set())
        ran = subprocess.run([sys.executable, "-B", "-X", "importtime", str(CEO), "heartbeat"],
                             cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        imported = {line.rsplit("|", 1)[-1].strip().split(".")[0] for line in ran.stderr.splitlines()
                    if line.startswith("import time:")}
        kernel = {path.stem for path in KERNEL.glob("*.py")} | {"tools", "ears"}
        self.assertEqual(imported & kernel, {"ceo_heartbeat"})
        empty = self.tmp / "no-ceo"
        empty.mkdir()
        refused = subprocess.run([sys.executable, "-B", str(CEO), "heartbeat"],
                                 cwd=empty, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(refused.returncode, 2)
        self.assertIn(".ceo/", refused.stderr)

    def test_second_heartbeat_returns_immediately_and_checks_are_isolated(self):
        lock = self.repo / ".ceo" / "heartbeat.lock"
        self.hold_lock(lock)
        (self.repo / ".ceo" / "tick.json").write_text(json.dumps({"every": 60, "timeout": 1800}))
        old = time.time() - 3600
        os.utime(self.repo / ".ceo" / "tick.json", (old, old))
        self.assertEqual(ceo_heartbeat.beat(self.repo, at=time.time()), [])
        self.assertEqual(self.heartbeat_events(), [])
        # Release heartbeat.lock and verify a failing check neither raises nor loses the spell already kept.
        holder = self._holders.pop()
        os.kill(holder.pid, signal.SIGKILL)
        holder.wait(timeout=10)
        self.wait_for(lambda: not _held(lock), "heartbeat.lock released")
        self.assertEqual(len(ceo_heartbeat.beat(self.repo, at=time.time())), 1)
        kept = (self.repo / ".ceo" / "heartbeat.json").read_text()
        with patch.object(ceo_heartbeat, "_check_tick", side_effect=RuntimeError("boom")):
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=time.time()), [])
        self.assertEqual((self.repo / ".ceo" / "heartbeat.json").read_text(), kept)

    def test_leftover_rows_of_retired_watches_are_read_without_a_report_and_dropped(self):
        t0, state = 1_760_000_000.0, self.repo / ".ceo" / "heartbeat.json"
        self._stamp_tick(t0, t0)
        rows = {"locks": {".ceo/locks/001-held.review": {"since": t0 - 90000, "reported": False}}, "origin": 5, "logins": [],
                "disk": {"since": t0 - 90000, "reported": False, "swept": False}, "tick_restart": t0 - 5000}
        state.write_text(json.dumps(rows))
        self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 60), [])
        self.assertEqual(json.loads(state.read_text()), {"tick_restart": t0 - 5000})
        self.assertEqual(self.heartbeat_events(), [])


class Checks(HeartbeatCase):
    def test_tick_silence_limits_restarts_spacing_and_recovery(self):
        t0 = 1_760_000_000.0
        # Later of Last tick and tick.json mtime governs; limit is max(3 * every, 900).
        self._stamp_tick(t0 - 2000, t0 - 100, every=60)
        self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0), [])
        self._stamp_tick(t0 - 1000, t0 - 1000, every=600)  # limit = 1800 > 1000
        self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0), [])
        # Without --service: reports once, clears on a fresh pass.
        self._stamp_tick(t0 - 2000, t0 - 2000, every=60)
        first = ceo_heartbeat.beat(self.repo, at=t0)
        self.assertEqual(len(first), 1)
        self.assertTrue(first[0].startswith("the tick was silent "), first)
        self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 120), [])
        self._stamp_tick(t0 + 200, t0 + 200, every=60)
        self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 240), [])
        # With --service: at most 3 restarts spaced >= limit apart, then one final report, then silent until pass.
        self._stamp_tick(t0 - 2000, t0 - 2000, every=60)
        calls, real_run = [], ceo_heartbeat.subprocess.run
        def fake_run(cmd, *a, **kw):
            if cmd and cmd[0] in ("systemctl", "launchctl"):
                calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return real_run(cmd, *a, **kw)
        for platform, service, want in (
            ("linux", "ceo-demo.service", ["systemctl", "--user", "restart", "ceo-demo.service"]),
            ("darwin", "ceo.demo", ["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/ceo.demo"]),
        ):
            with self.subTest(platform=platform):
                calls.clear()
                (self.repo / ".ceo" / "heartbeat.json").unlink(missing_ok=True)
                with patch.object(ceo_heartbeat.sys, "platform", platform), \
                        patch.object(ceo_heartbeat.subprocess, "run", side_effect=fake_run):
                    r1 = ceo_heartbeat.beat(self.repo, service=service, at=t0)
                    r_soon = ceo_heartbeat.beat(self.repo, service=service, at=t0 + 300)
                    r2 = ceo_heartbeat.beat(self.repo, service=service, at=t0 + 900)
                    r3 = ceo_heartbeat.beat(self.repo, service=service, at=t0 + 1800)
                    r_wait = ceo_heartbeat.beat(self.repo, service=service, at=t0 + 2000)
                    r_stop = ceo_heartbeat.beat(self.repo, service=service, at=t0 + 2700)
                    r_done = ceo_heartbeat.beat(self.repo, service=service, at=t0 + 3600)
                self.assertEqual(calls, [want, want, want])
                self.assertEqual((len(r1), len(r_soon), len(r2), len(r3), len(r_wait), len(r_stop), len(r_done)),
                                 (1, 0, 1, 1, 0, 1, 0))
                self.assertTrue(all(s.startswith("the tick was silent ") for s in r1 + r2 + r3 + r_stop))


class TightSweep(DoorCase):
    def test_cli_sweep_removes_young_finished_worktree_when_below_disk_floor(self):
        self.commit_order("091-tight.md")
        run = self.ceo("run", "orders/091-tight.md", "--worker", self.model("build"))
        self.assertEqual(run.returncode, 0, run.stderr)
        # Supersede with round 2 so round 1 is retired with its commit on origin, and still young (< 2 days).
        self.commit_order("091-tight-round-2.md",
                          (self.repo / "orders" / "091-tight.md").read_text().replace(
                              "\n## Goal", "\nROUND: 2\nREPLACES: orders/091-tight.md\n\n## Goal"))
        wt = self.repo / ".ceo" / "wt" / "091-tight"
        self.assertTrue(wt.is_dir())
        # Above disk floor (0): young retired worktree stays.
        self.assertEqual(self.ceo("sweep").returncode, 0)
        self.assertTrue(wt.is_dir())
        # Below disk floor: ceo.py sweep sweeps tight and removes the young clean saved worktree immediately.
        conf = self.repo / "ceo.toml"
        conf.write_text(conf.read_text().replace("disk_floor_gb = 0", "disk_floor_gb = 1000000000"))
        self.assertEqual(self.ceo("sweep").returncode, 0)
        self.assertFalse(wt.exists())


if __name__ == "__main__":
    unittest.main()
