"""Night budget tests use a controlled clock; process waits only guard against hangs.

NightTiming is a mixin collected as test_night.Edges, preserving the reproduction's test name.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ceo import held, read_json
from test_bug_door import gone


def run_night():
    """Run the real night in its own process, charging only the command durations the test supplies."""
    import ceo
    import ceo_night

    durations = json.loads(sys.argv.pop(1))
    elapsed = 0
    clock = SimpleNamespace(monotonic=lambda: elapsed, time=time.time, mktime=time.mktime)
    real_run = ceo_night.run_bounded

    def run(cmd, cwd, log, timeout, survivors, **kwargs):
        nonlocal elapsed
        duration = durations.get(cmd[2], 1) if cmd[:2] == ["bash", "-c"] else 1
        elapsed += min(duration, timeout)
        if duration > timeout:
            return None
        result = real_run(cmd, cwd, log, 600, survivors, **kwargs)
        if result is None:
            raise RuntimeError(f"test process hung: {cmd!r}")
        return result

    with patch.object(ceo_night, "time", clock), patch.object(ceo_night, "run_bounded", run):
        raise SystemExit(ceo.main())


class NightTiming:
    def clocked_night(self, date, timeout, durations):
        kernel = Path(__file__).resolve().parent
        runner = f"import sys; sys.path.insert(0, {str(kernel)!r}); from test_night_timing import run_night; run_night()"
        ran = subprocess.run([sys.executable, "-B", "-c", runner, json.dumps(durations), "night", "--model",
                              self.model_for(self.tmp / "brief"), "--timeout", str(timeout)],
                             cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=600)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return read_json(self.repo / ".ceo" / "night" / date / "result.json")

    def test_no_process_the_model_leaves_holds_the_night_and_the_sweep_takes_a_killed_nights_copy(self):
        from test_night import APP

        left = self.tmp / "left"
        def release_child():
            Path(str(left) + ".release").touch()
            self.wait_for(lambda: not left.exists() or gone(int(left.read_text())), "the model's child ended",
                          timeout=600)
        self.addCleanup(release_child)
        self.answering()
        date = self.night_at(-12)
        self.assertIn("ceo: started the night\n", self.tick("--worker", self.model_for(self.tmp / "brief", str(left))))
        lock = self.repo / ".ceo" / "locks" / "night.lock"
        record = self.repo / ".ceo" / "night" / date / "result.json"
        self.wait_for(lambda: left.exists() and read_json(record).get("ended") and not held(lock),
                      "the night ended, whatever its model left", timeout=600)
        if sys.platform == "linux":
            self.assertTrue(gone(int(left.read_text())))  # ended with the model that left it (bug 177)
        else:
            os.kill(int(left.read_text()), 0)  # alive, and holding nothing of the night's
        copy = self.repo / ".ceo" / "night" / "2026-01-01" / "repo"  # as a night killed at once leaves it
        copy.mkdir(parents=True)
        (copy / "app.py").write_text(APP)
        subprocess.run(["chmod", "-R", "a-w", str(copy)], check=True)
        subprocess.run(["touch", "-h", "-t", "202601010000", str(copy / "app.py"), str(copy), str(copy.parent)],
                       check=True)
        swept = self.ceo("sweep")
        self.assertEqual(swept.returncode, 0, swept.stderr)
        self.assertFalse(copy.parent.exists(), swept.stdout)

    def test_a_replay_that_hangs_is_unproven_and_each_finding_after_it_is_still_replayed(self):
        from test_night import CRASH

        self.gate("")
        endless = {"claim": "The server never stops.", "command": "sleep 600"}
        self.answering(endless, CRASH)
        date = self.night_at(-12)
        record = self.clocked_night(date, 30, {endless["command"]: 600})
        self.assertEqual([(one["claim"], one["exit"]) for one in record["findings"]], [(CRASH["claim"], 1)])
        self.assertEqual([{**one, "why": ""} for one in record["unproven"]], [{**endless, "exit": None, "why": ""}])
        share = int(re.fullmatch(r"its replay ran past its (\d+) s", record["unproven"][0]["why"])[1])
        self.assertEqual(share, 14)  # 30 minus one each for the gate and model, shared by two findings
        self.assertIn(f"\n\n- The server never stops. `sleep 600`: its replay ran past its {share} s\n",
                      self.shown(f"routines/night-{date}.md").split("\n## Unproven: ", 1)[1])

    def test_a_replays_share_counts_the_places_left_so_the_most_harmful_finding_gets_its_time(self):
        self.gate("")
        slow = {"claim": "The import takes four seconds, then fails.", "command": "sleep 4; false"}
        self.answering(slow, *({"claim": f"Small thing {n} is off.", "command": f"exit {n}"} for n in range(1, 10)))
        # Findings past the three asked for share none of the budget.
        record = self.clocked_night(self.night_at(-12), 40, {slow["command"]: 4})
        self.assertEqual(([one["claim"] for one in record["findings"]], record["unproven"]),
                         ([slow["claim"], "Small thing 1 is off.", "Small thing 2 is off."], []))


def load_tests(loader, tests, pattern):
    """Loaded alone, this file runs its tests as test_night collects them, in Edges: never an empty run."""
    from test_night import Edges
    return loader.suiteClass(Edges(name) for name in loader.getTestCaseNames(NightTiming))
