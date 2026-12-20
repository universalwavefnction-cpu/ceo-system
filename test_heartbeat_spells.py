"""Tick and disk spell persistence, upgrade, clock-correction, and retry tests for ceo_heartbeat.py."""
import errno
import fcntl
import json
import os
import shutil
import signal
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

    def test_tick_legacy_spell_retains_cap_and_remaining_budget_across_upgrade(self):
        passed, hb_path = 1_760_000_000.0, self.repo / ".ceo" / "heartbeat.json"
        self._stamp_tick(passed, passed, every=60)
        calls, real_run = [], ceo_heartbeat.subprocess.run
        def manager(cmd, *a, **kw):
            if cmd and cmd[0] in ("systemctl", "launchctl"):
                calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return real_run(cmd, *a, **kw)
        # Capped legacy spell stays capped across upgrade and startup tick.json touches until a new pass.
        hb_path.write_text(json.dumps({"tick": {
            "last_seen": passed, "restarts": 3, "last_restart": passed + 3120, "reported": True,
        }}))
        with patch.object(ceo_heartbeat.subprocess, "run", side_effect=manager):
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=passed + 4200), [])
            os.utime(self.repo / ".ceo" / "tick.json", (passed + 4300, passed + 4300))
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=passed + 4360), [])
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=passed + 5300), [])
        self.assertEqual(calls, [])
        # Partial legacy spell (2 of 3 used) allows only its 3rd restart, then caps until a pass completes.
        self._stamp_tick(passed, passed + 300, every=60)
        hb_path.write_text(json.dumps({"tick": {
            "last_seen": passed + 300, "restarts": 2, "last_restart": passed + 2100, "reported": False,
        }}))
        with patch.object(ceo_heartbeat.subprocess, "run", side_effect=manager):
            third = ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=passed + 3100)
            capped = ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=passed + 4100)
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=passed + 5100), [])
        self.assertEqual(len(calls), 1)
        self.assertIn("(3 of 3)", third[0])
        self.assertIn("already restarted ceo-demo.service 3 times", capped[0])

    def test_tick_backward_clock_pass_restores_restart_eligibility(self):
        t0 = 1_760_000_000.0
        self._stamp_tick(t0 - 1200, t0 - 1200, every=60)
        calls, real_run = [], ceo_heartbeat.subprocess.run
        def manager(cmd, *a, **kw):
            if cmd and cmd[0] in ("systemctl", "launchctl"):
                calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 1, "", "the service was unavailable")
            return real_run(cmd, *a, **kw)
        with patch.object(ceo_heartbeat.subprocess, "run", side_effect=manager):
            for at in (t0, t0 + 960, t0 + 1920):
                ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=at)
            self.assertEqual(len(calls), 3)
            # Backward clock correction with a completed pass seen on a healthy beat clears the cap.
            corrected = t0 + 1920 - 3600
            self._stamp_tick(corrected, corrected, every=60)
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=corrected + 60), [])
            restarted = ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=corrected + 960)
            self.assertEqual(len(calls), 4)
            self.assertIn("(1 of 3)", restarted[0])
            # Exhaust cap again, then jump backward with no healthy beat before the next silence.
            for at in (corrected + 1920, corrected + 2880):
                ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=at)
            self.assertEqual(len(calls), 6)
            earlier = corrected - 7200
            self._stamp_tick(earlier, earlier, every=60)
            again = ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=earlier + 960)
            self.assertEqual(len(calls), 7)
            self.assertIn("(1 of 3)", again[0])


    def _manager(self, calls, code=0):
        real_run = ceo_heartbeat.subprocess.run
        def manager(cmd, *a, **kw):
            if cmd and cmd[0] in ("systemctl", "launchctl"):
                calls.append(cmd)
                return subprocess.CompletedProcess(cmd, code, "", "" if code == 0 else "the service was unavailable")
            return real_run(cmd, *a, **kw)
        return manager

    def test_tick_legacy_cap_holds_through_clock_correction_and_restart_until_a_new_pass(self):
        passed, hb_path, calls = 1_760_000_000.0, self.repo / ".ceo" / "heartbeat.json", []
        # The legacy spell was written on a clock running ahead; the host clock was then set back, and the service
        # manager started the tick again on the corrected clock, which made no pass.
        self._stamp_tick(passed, passed + 650, every=60)
        hb_path.write_text(json.dumps({"tick": {
            "last_seen": passed + 600, "restarts": 3, "last_restart": passed + 5000, "reported": True,
        }}))
        os.utime(hb_path, (passed + 5400, passed + 5400))
        with patch.object(ceo_heartbeat.subprocess, "run", side_effect=self._manager(calls)):
            for at in (passed + 700, passed + 1700, passed + 2700, passed + 3700):
                self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=at), [])
            self.assertEqual(calls, [])
            # A pass the heartbeat can tell apart (a Last tick it has not seen) clears the spell and its cap.
            self._stamp_tick(passed + 3800, passed + 650, every=60)
            self.assertEqual(ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=passed + 3900), [])
            self.assertNotIn("tick", json.loads(hb_path.read_text()))
            fresh = ceo_heartbeat.beat(self.repo, service="ceo-demo.service", at=passed + 4800)
        self.assertEqual(len(calls), 1)
        self.assertIn("(1 of 3)", fresh[0])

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


class DiskSpells(test_heartbeat.HeartbeatCase):
    def test_disk_fallback_sweep_runs_once_after_tick_exits_in_reported_spell(self):
        t0 = 1_760_000_000.0
        (self.repo / "ceo.toml").write_text("disk_floor_gb = 20\n", encoding="utf-8")
        tick_lock = self.repo / ".ceo" / "tick.lock"
        holder = self.hold_lock(tick_lock)
        calls, real_run = [], ceo_heartbeat.subprocess.run
        def run(cmd, *a, **kw):
            if cmd and cmd[-1] == "sweep":
                calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, "ceo: Job: the clean-up at test\n", "")
            return real_run(cmd, *a, **kw)
        low = shutil._ntuple_diskusage(100 * ceo_heartbeat.GB, 90 * ceo_heartbeat.GB, 10 * ceo_heartbeat.GB)
        with patch.object(ceo_heartbeat.shutil, "disk_usage", return_value=low), \
                patch.object(ceo_heartbeat.subprocess, "run", side_effect=run):
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0), [])
            first = ceo_heartbeat.beat(self.repo, at=t0 + 960)
            self.assertEqual(len(first), 1)
            self.assertTrue(first[0].startswith("free disk is "))
            self.assertNotIn("the sweep ran:", first[0])
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 1020), [])
            self.assertEqual(calls, [])
            os.kill(holder.pid, signal.SIGKILL)
            holder.wait(timeout=10)
            self._holders.pop()
            self.wait_for(lambda: not test_heartbeat._held(tick_lock), "tick.lock freed")
            swept = ceo_heartbeat.beat(self.repo, at=t0 + 1080)
            self.assertEqual(len(swept), 1)
            self.assertIn("the sweep ran: Job: the clean-up at test", swept[0])
            self.assertEqual(len(calls), 1)
            # Subsequent beats in the same low-disk spell do not re-sweep or re-report, free or re-held.
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 2040), [])
            self.hold_lock(tick_lock)
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 3000), [])
        self.assertEqual(len(calls), 1)

    def test_disk_spell_recovery_and_failed_fallback_sweep_after_tick_exits(self):
        t0 = 1_760_000_000.0
        (self.repo / "ceo.toml").write_text("disk_floor_gb = 20\n", encoding="utf-8")
        tick_lock = self.repo / ".ceo" / "tick.lock"
        low = shutil._ntuple_diskusage(100 * ceo_heartbeat.GB, 90 * ceo_heartbeat.GB, 10 * ceo_heartbeat.GB)
        ok = shutil._ntuple_diskusage(100 * ceo_heartbeat.GB, 50 * ceo_heartbeat.GB, 50 * ceo_heartbeat.GB)
        calls, real_run = [], ceo_heartbeat.subprocess.run
        def run(cmd, *a, **kw):
            if cmd and cmd[-1] == "sweep":
                calls.append(cmd)
                if len(calls) == 1:
                    return subprocess.CompletedProcess(cmd, 1, "", "sweep failed: busy\n")
                return subprocess.CompletedProcess(cmd, 0, "ceo: Job: the clean-up at second\n", "")
            return real_run(cmd, *a, **kw)
        with patch.object(ceo_heartbeat.subprocess, "run", side_effect=run):
            # Spell 1: reported while tick.lock held, then tick exits -> fallback sweep runs once even on failure.
            holder = self.hold_lock(tick_lock)
            with patch.object(ceo_heartbeat.shutil, "disk_usage", return_value=low):
                self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0), [])
                self.assertEqual(len(ceo_heartbeat.beat(self.repo, at=t0 + 960)), 1)
                os.kill(holder.pid, signal.SIGKILL)
                holder.wait(timeout=10)
                self._holders.pop()
                self.wait_for(lambda: not test_heartbeat._held(tick_lock), "tick.lock freed")
                failed = ceo_heartbeat.beat(self.repo, at=t0 + 1080)
                self.assertEqual(len(failed), 1)
                self.assertIn("the sweep ran: sweep failed: busy", failed[0])
                self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 2040), [])
            self.assertEqual(len(calls), 1)
            # Disk recovers -> spell clears; a second low-disk spell gets its own report and fallback sweep.
            with patch.object(ceo_heartbeat.shutil, "disk_usage", return_value=ok):
                self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 2200), [])
            self.assertNotIn("disk", json.loads((self.repo / ".ceo" / "heartbeat.json").read_text()))
            holder2 = self.hold_lock(tick_lock)
            with patch.object(ceo_heartbeat.shutil, "disk_usage", return_value=low):
                self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 2300), [])
                again = ceo_heartbeat.beat(self.repo, at=t0 + 3260)
                self.assertEqual(len(again), 1)
                self.assertNotIn("the sweep ran:", again[0])
                os.kill(holder2.pid, signal.SIGKILL)
                holder2.wait(timeout=10)
                self._holders.pop()
                self.wait_for(lambda: not test_heartbeat._held(tick_lock), "tick.lock freed again")
                second = ceo_heartbeat.beat(self.repo, at=t0 + 3380)
                self.assertEqual(len(second), 1)
                self.assertIn("the sweep ran: Job: the clean-up at second", second[0])
                self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 4400), [])
        self.assertEqual(len(calls), 2)

    def test_disk_fallback_sweep_retries_after_process_start_oserror(self):
        t0 = 1_760_000_000.0
        (self.repo / "ceo.toml").write_text("disk_floor_gb = 20\n", encoding="utf-8")
        low = shutil._ntuple_diskusage(100 * ceo_heartbeat.GB, 90 * ceo_heartbeat.GB, 10 * ceo_heartbeat.GB)
        ok = shutil._ntuple_diskusage(100 * ceo_heartbeat.GB, 50 * ceo_heartbeat.GB, 50 * ceo_heartbeat.GB)
        calls, errors, real_run = [], [errno.EAGAIN], ceo_heartbeat.subprocess.run
        def run(cmd, *a, **kw):
            if cmd and cmd[-1] == "sweep":
                calls.append(cmd[-1])
                if errors:
                    raise OSError(errors.pop(0), "cannot start sweep")
                return subprocess.CompletedProcess(cmd, 0, "ceo: Job: the clean-up at retry\n", "")
            return real_run(cmd, *a, **kw)
        with patch.object(ceo_heartbeat.shutil, "disk_usage", return_value=low), \
                patch.object(ceo_heartbeat.subprocess, "run", side_effect=run):
            # Reported while tick.lock held, then freed: EAGAIN leaves the spell unswept for the next beat.
            with (self.repo / ".ceo" / "tick.lock").open("w") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                ceo_heartbeat.beat(self.repo, at=t0)
                self.assertEqual(len(ceo_heartbeat.beat(self.repo, at=t0 + 960)), 1)
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 1080), [])
            swept = ceo_heartbeat.beat(self.repo, at=t0 + 1200)
            self.assertEqual(len(swept), 1)
            self.assertIn("the sweep ran: Job: the clean-up at retry", swept[0])
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 2160), [])
        self.assertEqual(len(calls), 2)
        # Spell 2 with tick.lock free from the start: repeated OSError reports once, then runs once on recovery.
        with patch.object(ceo_heartbeat.shutil, "disk_usage", return_value=ok):
            ceo_heartbeat.beat(self.repo, at=t0 + 2200)
        errors[:] = [errno.EAGAIN, errno.ENOMEM]
        with patch.object(ceo_heartbeat.shutil, "disk_usage", return_value=low), \
                patch.object(ceo_heartbeat.subprocess, "run", side_effect=run):
            ceo_heartbeat.beat(self.repo, at=t0 + 2300)
            first_err = ceo_heartbeat.beat(self.repo, at=t0 + 3260)
            self.assertEqual(len(first_err), 1)
            self.assertIn("the clean-up did not start:", first_err[0])
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 3380), [])
            ran = ceo_heartbeat.beat(self.repo, at=t0 + 3500)
            self.assertEqual(len(ran), 1)
            self.assertIn("the sweep ran: Job: the clean-up at retry", ran[0])
            self.assertEqual(ceo_heartbeat.beat(self.repo, at=t0 + 4500), [])
        self.assertEqual(len(calls), 5)


if __name__ == "__main__":
    unittest.main()
