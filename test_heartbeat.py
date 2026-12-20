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

    def book_rows(self):
        shown = subprocess.run(["git", "show", "main:book.jsonl"], cwd=self.repo, env=self.env,
                               capture_output=True, text=True)
        return [json.loads(line) for line in shown.stdout.splitlines() if line.strip()] if shown.returncode == 0 else []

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
        self.assertEqual(ceo_heartbeat.GB, ceo_base.GB)
        self.assertEqual(ceo_heartbeat.HOST, ceo_base.HOST)
        self.assertEqual(ceo_heartbeat.DISK_FLOOR_DEFAULT, 20)
        # Disk floor parsing matches ceo_workspace.low_disk across top-level, defaulted, commented, and tabled configs.
        conf = self.repo / "ceo.toml"
        cases = [
            (None, 20),
            ("", 20),
            ("disk_floor_gb = 35 # comment\n", 35.0),
            ("disk_floor_gb = 0\n", 0.0),
            ("disk_floor_gb = -5\n", -5.0),
            ('disk_floor_gb = "bad"\n', 0),
            ("[workers]\ndisk_floor_gb = 999\n", 20),
            ("disk_floor_gb = 12.5\n[workers]\ndisk_floor_gb = 999\n", 12.5),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                if text is None:
                    conf.unlink(missing_ok=True)
                else:
                    conf.write_text(text, encoding="utf-8")
                self.assertEqual(ceo_heartbeat.disk_floor(self.repo), expected)
                if text is None or text != 'disk_floor_gb = "bad"\n':
                    parsed = ceo_base.settings(self.repo).get("disk_floor_gb", 20)
                    self.assertEqual(ceo_heartbeat.disk_floor(self.repo), parsed)
        # Event row round-trips through ceo_base.events() cleanly.
        t0 = 1_760_000_000.25
        ceo_heartbeat._event(self.repo, "the tick was silent   test", t0)
        found, bad = ceo_base.events(self.repo)
        self.assertEqual((bad, len(found)), (0, 1))
        self.assertEqual(found[0], {
            "time": datetime.fromtimestamp(t0, timezone.utc).isoformat(timespec="microseconds"),
            "event": "heartbeat", "slug": "", "sentence": "the tick was silent test", "host": ceo_base.HOST,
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
        # Release heartbeat.lock and verify a failing check does not prevent subsequent checks.
        holder = self._holders.pop()
        os.kill(holder.pid, signal.SIGKILL)
        holder.wait(timeout=10)
        self.wait_for(lambda: not _held(lock), "heartbeat.lock released")
        (self.repo / "ceo.toml").write_text(
            (self.repo / "ceo.toml").read_text().replace("disk_floor_gb = 0", "disk_floor_gb = 1000000000"))
        with patch.object(ceo_heartbeat, "_check_tick", side_effect=RuntimeError("boom")):
            ceo_heartbeat.beat(self.repo, at=1000.0)
            recorded = ceo_heartbeat.beat(self.repo, at=2000.0)
        self.assertTrue(any(line.startswith("free disk is ") for line in recorded), recorded)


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

    def test_held_locks_probes_all_families_honors_timeout_and_skips_tick_and_heartbeat(self):
        t0 = 1_760_000_000.0
        (self.repo / ".ceo" / "tick.json").write_text(json.dumps({"every": 60, "timeout": 10000}))  # hold = 30000
        os.utime(self.repo / ".ceo" / "tick.json", (t0, t0))
        paths = [
            self.repo / ".ceo" / "shared.lock",
            self.repo / ".ceo" / "locks" / "005-a.run",
            self.repo / ".ceo" / "decisions" / "d1" / "launch",
            self.repo / ".ceo" / "decisions" / "d1" / "lock",
            self.repo / ".ceo" / "plan-starts" / "005-a",
        ]
        ignored = self.repo / ".ceo" / "tick.lock"
        for p in [*paths, ignored]:
            self.hold_lock(p)
        ceo_heartbeat.beat(self.repo, at=t0)
        os.utime(self.repo / ".ceo" / "tick.json", (t0 + 25000, t0 + 25000))
        self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 25000), [])  # < 30000
        os.utime(self.repo / ".ceo" / "tick.json", (t0 + 30000, t0 + 30000))
        reported = ceo_heartbeat.beat(self.repo, at=t0 + 30000)
        self.assertEqual(len(reported), len(paths), reported)
        for p in paths:
            rel = p.relative_to(self.repo).as_posix()
            self.assertTrue(any(line.startswith(f"`{rel}` has been held by a live process since ")
                                and line.endswith(": reported, never stopped") for line in reported), reported)
        self.assertFalse(any("tick.lock" in line for line in reported), reported)
        os.utime(self.repo / ".ceo" / "tick.json", (t0 + 31000, t0 + 31000))
        self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 31000), [])

    def test_disk_check_sweeps_only_when_tick_lock_is_free_and_sweep_is_tight_under_floor(self):
        t0 = 1_760_000_000.0
        conf = self.repo / "ceo.toml"
        conf.write_text(conf.read_text().replace("disk_floor_gb = 0", "disk_floor_gb = 1000000000"))
        tick_lock = self.repo / ".ceo" / "tick.lock"
        holder = self.hold_lock(tick_lock)
        with patch.dict(os.environ, self.env):
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0), [])
            seen = ceo_heartbeat.beat(self.repo, at=t0 + 960)
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0].startswith("free disk is "))
        self.assertNotIn("the sweep ran:", seen[0])
        # Clear spell, drop tick.lock, and confirm sweep runs when tick is gone.
        os.kill(holder.pid, signal.SIGKILL)
        holder.wait(timeout=10)
        self._holders.pop()
        self.wait_for(lambda: not _held(tick_lock), "tick.lock freed")
        conf.write_text(conf.read_text().replace("disk_floor_gb = 1000000000", "disk_floor_gb = 0"))
        ceo_heartbeat.beat(self.repo, at=t0 + 1000)
        conf.write_text(conf.read_text().replace("disk_floor_gb = 0", "disk_floor_gb = 1000000000"))
        with patch.dict(os.environ, self.env):
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 1100), [])
            seen = ceo_heartbeat.beat(self.repo, at=t0 + 2100)
        self.assertEqual(len(seen), 1)
        self.assertIn("the sweep ran: Job: the clean-up at ", seen[0])

    def test_origin_check_reports_once_past_limit_and_clears_when_origin_answers(self):
        t0 = 1_760_000_000.0
        remote = self.tmp / "origin.git"
        self.git("remote", "add", "origin", str(remote))
        with patch.dict(os.environ, self.env):
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0), [])
            got = ceo_heartbeat.beat(self.repo, at=t0 + 960)
            self.assertEqual(len(got), 1)
            self.assertTrue(got[0].startswith(f"origin {remote} has not answered since "))
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 1020), [])
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], env=self.env, check=True)
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 1080), [])
            self.assertNotIn("origin", json.loads((self.repo / ".ceo" / "heartbeat.json").read_text()))

    def test_login_blocker_opens_after_30_minutes_retries_on_refusal_and_closes_when_answered(self):
        t0 = 1_760_000_000.0
        outage = self.repo / ".ceo" / "outage.json"
        # Under 30 minutes or stale (last >= 3600 s old): no blocker.
        outage.write_text(json.dumps({
            "young": {"since": int(t0 - 1700), "last": int(t0 - 60), "why": "still young"},
            "stale": {"since": int(t0 - 5000), "last": int(t0 - 3700), "why": "not probed recently"},
        }))
        with patch.dict(os.environ, self.env):
            ceo_heartbeat.beat(self.repo, at=t0)
        self.assertEqual(self.book_rows(), [])
        # Dry >= 30 min with long multiline why: clipped to <= 300 chars, one line; refused need is retried.
        outage.write_text(json.dumps({
            "claude-auto": {"since": int(t0 - 2000), "last": int(t0 - 60), "why": "Not logged in.\n" + "x" * 400},
        }))
        orig_run = ceo_heartbeat.subprocess.run
        fail_once = [True]
        def flaky(cmd, *a, **kw):
            if "need" in cmd and fail_once[0]:
                fail_once[0] = False
                return subprocess.CompletedProcess(cmd, 2, "", "ceo: refused: busy.\n")
            return orig_run(cmd, *a, **kw)
        with patch.dict(os.environ, self.env), patch.object(ceo_heartbeat.subprocess, "run", side_effect=flaky):
            ceo_heartbeat.beat(self.repo, at=t0)
            self.assertEqual(self.book_rows(), [], "refused need should not record")
            ceo_heartbeat.beat(self.repo, at=t0 + 60)
            ceo_heartbeat.beat(self.repo, at=t0 + 120)
        needs = [row for row in self.book_rows() if "need" in row]
        self.assertEqual(len(needs), 1)
        self.assertEqual(needs[0]["need"], "blocker")
        self.assertTrue(needs[0]["what"].startswith(f"Log in to claude-auto on {ceo_base.HOST}: "))
        self.assertLessEqual(len(needs[0]["what"]), 300)
        self.assertNotIn("\n", needs[0]["what"])
        # Program answers: outage clears, blocker is closed via need done.
        outage.write_text("{}\n")
        with patch.dict(os.environ, self.env):
            ceo_heartbeat.beat(self.repo, at=t0 + 180)
        self.assertTrue(any(row.get("done") == needs[0]["id"] for row in self.book_rows()))
        self.assertNotIn("logins", json.loads((self.repo / ".ceo" / "heartbeat.json").read_text()))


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
