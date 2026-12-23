"""Tick spell persistence, stale rewrite and restart spacing tests for ceo_heartbeat.py."""
import json
import os
import subprocess
import unittest
from unittest.mock import patch

import ceo_heartbeat
import test_heartbeat


class TickSpells(test_heartbeat.HeartbeatCase):
    def test_tick_startup_rewrite_retains_restart_budget_until_pass_advances(self):
        t0 = 1_760_000_000.0
        self._stamp_tick(t0 - 1200, t0 - 1200, every=60)
        saved = self.repo / ".ceo" / "tick.json"
        calls, real_run = [], ceo_heartbeat.subprocess.run
        now = [t0]
        def manager(cmd, *a, **kw):
            if cmd and cmd[0] in ("systemctl", "launchctl"):
                calls.append(now[0])
                saved.write_text(json.dumps({"every": 60, "timeout": 1800}))
                os.utime(saved, (now[0], now[0]))
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return real_run(cmd, *a, **kw)
        recorded = []
        with patch.object(ceo_heartbeat.subprocess, "run", side_effect=manager):
            for step in range(int(t0), int(t0) + 4 * 960 + 1, 120):
                now[0] = float(step)
                recorded.extend(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=now[0]))
            # Another startup touch without a new Last tick still stays capped and silent.
            os.utime(saved, (t0 + 4000, t0 + 4000))
            now[0] = t0 + 5000
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=now[0]), [])
        self.assertEqual(calls, [t0, t0 + 960, t0 + 1920])
        self.assertEqual(len(recorded), 4, recorded)
        self.assertIn("already restarted ceo-demo.service 3 times", recorded[-1])
        # Once a completed pass advances Last tick, the spell clears and a later silence gets a fresh budget.
        self._stamp_tick(t0 + 5100, t0 + 5100, every=60)
        self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 5160), [])
        self.assertNotIn("tick", json.loads((self.repo / ".ceo" / "heartbeat.json").read_text()))
        with patch.object(ceo_heartbeat.subprocess, "run", side_effect=manager):
            now[0] = t0 + 6200
            fresh = ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=now[0])
        self.assertEqual(len(fresh), 1)
        self.assertIn("(1 of 3)", fresh[0])

    def test_tick_startup_grace_without_last_tick_and_delayed_rewrite(self):
        t0 = 1_760_000_000.0
        (self.repo / "STATUS.md").unlink(missing_ok=True)
        saved = self.repo / ".ceo" / "tick.json"
        saved.write_text(json.dumps({"every": 60, "timeout": 1800}))
        os.utime(saved, (t0 - 1200, t0 - 1200))
        calls, real_run = [], ceo_heartbeat.subprocess.run
        def manager(cmd, *a, **kw):
            if cmd and cmd[0] in ("systemctl", "launchctl"):
                calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return real_run(cmd, *a, **kw)
        with patch.object(ceo_heartbeat.subprocess, "run", side_effect=manager):
            self.assertEqual(len(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0)), 1)
            # Tick starts 300 s later and writes tick.json: startup grace holds until t0 + 300 + 900.
            os.utime(saved, (t0 + 300, t0 + 300))
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 960), [])
            self.assertEqual(len(calls), 1)
            self.assertEqual(len(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 1260)), 1)
            os.utime(saved, (t0 + 1260, t0 + 1260))
            self.assertEqual(len(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 2220)), 1)
            os.utime(saved, (t0 + 2220, t0 + 2220))
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 2900), [])
            capped = ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 3180)
            self.assertEqual(len(capped), 1)
            self.assertIn("already restarted ceo-demo.service 3 times", capped[0])
            self.assertEqual(len(calls), 3)
        # First completed pass clears the spell even though it started with no Last tick.
        self._stamp_tick(t0 + 3300, t0 + 3300, every=60)
        self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 3360), [])
        self.assertNotIn("tick", json.loads((self.repo / ".ceo" / "heartbeat.json").read_text()))
        # Without --service, rewriting tick.json without a new Last tick does not re-report the same spell.
        self._stamp_tick(t0 + 3300, t0 + 3300, every=60)
        self.assertEqual(len(ceo_heartbeat.beat(self.repo, at=t0 + 4500)), 1)
        os.utime(saved, (t0 + 4500, t0 + 4500))
        self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 4700), [])
        self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 5500), [])

    def _manager(self, calls, code=0):
        real_run = ceo_heartbeat.subprocess.run
        def manager(cmd, *a, **kw):
            if cmd and cmd[0] in ("systemctl", "launchctl"):
                calls.append(cmd)
                return subprocess.CompletedProcess(cmd, code, "", "" if code == 0 else "the service was unavailable")
            return real_run(cmd, *a, **kw)
        return manager

    def test_tick_stale_status_rewrite_keeps_the_capped_spell(self):
        import ceo_status
        import ceo_tick
        t0, calls, queued = 1_760_000_000.0, [], []
        self._stamp_tick(t0 - 1500, t0 - 1500, every=60)
        # A sweep reads STATUS.md with the older Last tick; its write lands after a later pass and the cap.
        with patch.object(ceo_status, "write_whole", side_effect=lambda *args: queued.append(args)):
            ceo_tick.sweep(self.repo)
        self.assertEqual(len(queued), 1)
        self._stamp_tick(t0 - 1200, t0 - 1500, every=60)
        with patch.object(ceo_heartbeat.subprocess, "run", side_effect=self._manager(calls)):
            for at in (t0, t0 + 960, t0 + 1920):
                ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=at)
            capped = ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 2880)
            self.assertIn("already restarted ceo-demo.service 3 times", capped[0])
            ceo_status.write_whole(*queued[0])
            self.assertIn(f"Last tick: {ceo_heartbeat._iso(t0 - 1500)}", (self.repo / "STATUS.md").read_text())
            for at in (t0 + 3000, t0 + 4000, t0 + 5000):
                self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=at), [])
        self.assertEqual(len(calls), 3)
        # The tick's next pass still clears the spell.
        self._stamp_tick(t0 + 5100, t0 - 1500, every=60)
        self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 5160), [])
        self.assertNotIn("tick", json.loads((self.repo / ".ceo" / "heartbeat.json").read_text()))

    def test_tick_restart_attempts_stay_a_limit_apart_when_a_slow_pass_lifts_the_spell(self):
        t0, calls = 1_760_000_000.0, []
        self._stamp_tick(t0 - 1200, t0 - 1200, every=60)
        with patch.object(ceo_heartbeat.subprocess, "run", side_effect=self._manager(calls, code=1)):
            self.assertIn("(1 of 3)", ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0)[0])
            # A pass that began before the attempt completes now: a new silence spell, its Last tick already old.
            self._stamp_tick(t0 - 1000, t0 - 1200, every=60)
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 120), [])
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 840), [])
            self.assertEqual(len(calls), 1)
            later = ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=t0 + 960)
        self.assertEqual(len(calls), 2)
        self.assertIn("(1 of 3)", later[0])


if __name__ == "__main__":
    unittest.main()
