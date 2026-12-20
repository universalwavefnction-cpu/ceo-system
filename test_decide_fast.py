"""Stops the kernel cannot advance are marked decidable at once and wake the CEO without waiting for stall_minutes."""
import json
import os
import shlex
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_activity
import ceo_decisions
import ceo_train
from test_ceo import order_text
from test_door import DoorCase
from test_tick import TickCase

COUNTING = [{"claim": "Broken.", "command": "test -f fixed", "exit": 1, "counts": True}]


class DecideFast(TickCase):
    def setUp(self):
        super().setUp()
        self.gates = []
        self.addCleanup(self._cleanup_children)

    def _cleanup_children(self):
        for gate in self.gates:
            gate.touch()
        self.wait_for(lambda: not any(ceo.held(p) for p in (self.repo / ".ceo" / "decisions").glob("*/launch")),
                      "deciders exited")
        self.wait_for(lambda: not any(ceo.held(p) for kind in ("run", "review")
                                      for p in (self.repo / ".ceo" / "locks").glob(f"*.{kind}")),
                      "runs and reviews exited")

    def make_order(self, slug, head=""):
        text = order_text("test -f built", title=f"Order {slug}")
        if head:
            text = text.replace("\n## Goal", f"\n{head}\n## Goal", 1)
        self.commit_order(f"{slug}.md", text)

    def mark_ready(self, slug, at):
        (self.repo / ".ceo" / "ready").mkdir(parents=True, exist_ok=True)
        ceo.write_json(self.repo / ".ceo" / "ready" / f"{slug}.json",
                       {"since": datetime.fromtimestamp(at, timezone.utc).isoformat(), "reason": ""})

    def write_run(self, slug, result, review=None, at=None):
        folder = self.run_dir(slug)
        folder.mkdir(parents=True, exist_ok=True)
        ceo.write_json(folder / "result.json", {"order": f"orders/{slug}.md", "title": slug, **result})
        if review is not None:
            ceo.write_json(folder / "review.json", review)
        if at is not None:
            for path in folder.glob("*.json"):
                os.utime(path, (at, at))
        self.mark_ready(slug, at or time.time())

    def snapshot(self):
        with patch.dict(os.environ, self.env):
            return ceo.stall_snapshot(self.repo, ceo.ready_times(self.repo))

    def install_decider(self, extra_toml="", gate_file=None):
        seen_log = self.tmp / f"decided-{len(self.gates)}.jsonl"
        started_prefix = self.tmp / f"started-{len(self.gates)}"
        decider = self.tmp / f"decider-{len(self.gates)}.py"
        if gate_file is not None:
            self.gates.append(gate_file)
        wait_block = (
            f"while not Path({str(gate_file)!r}).exists():\n    time.sleep(0.02)\n"
            if gate_file is not None else ""
        )
        decider.write_text(
            "import json, os, sys, time\n"
            "from pathlib import Path\n"
            "brief = sys.stdin.read()\n"
            'records = json.loads(brief.split("Quoted records:\\n", 1)[1])\n'
            'slug = records["stall"]["slug"]\n'
            f"with open({str(seen_log)!r}, 'a') as out:\n"
            '    out.write(json.dumps({"slug": slug, "pid": os.getpid()}) + "\\n")\n'
            f"Path({str(started_prefix)!r} + '-' + slug).write_text(str(os.getpid()))\n"
            + wait_block
            + 'print(json.dumps({"decision": "cut", "reason": f"Cut {slug} at once."}))\n'
        )
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write(f"stall_minutes = 45\n{extra_toml}")
            conf.write(f"ceo = {json.dumps(shlex.join([sys.executable, '-B', str(decider)]))}\n")
        self.git("add", "ceo.toml")
        self.git("commit", "-qm", "configure decider")
        return seen_log, started_prefix

    def test_round_cap_default_and_configured_stay_intact(self):
        self.assertEqual(ceo_decisions.round_cap(self.repo), 3)
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("round_cap = 2\n")
        self.assertEqual(ceo_decisions.round_cap(self.repo), 2)
        # Invalid or unreadable round_cap in decidable falls back to default 3.
        self.make_order("001-orig")
        self.make_order("002-rev", "ORDER: 002\nROUND: 1\nRevises: orders/001-orig.md")
        self.make_order("002-round-2", "ORDER: 002\nROUND: 2\nREPLACES: orders/002-rev.md")
        head, now_ts = self.git("rev-parse", "main"), int(time.time())
        ended = datetime.fromtimestamp(now_ts, timezone.utc).isoformat()
        self.write_run("002-round-2", {"state": "done", "head": head},
                       {"verdict": "fails", "commit": head, "ended": ended, "findings": COUNTING}, at=now_ts)
        self.assertTrue(ceo.stalled(self.snapshot()["002-round-2"], now_ts, 45))
        for bad in ("round_cap = 0\n", "round_cap = true\n", "not = valid = toml\n"):
            (self.repo / "ceo.toml").write_text(f"disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n{bad}")
            self.assertFalse(ceo.stalled(self.snapshot()["002-round-2"], now_ts, 45), bad)

    def test_failed_review_at_default_cap_configured_cap_and_cannot_revise_wake_decider(self):
        # Default cap = 3: revised family at round 3 wakes the decider at once.
        self.make_order("001-orig")
        self.make_order("002-rev", "ORDER: 002\nROUND: 1\nRevises: orders/001-orig.md")
        self.make_order("002-round-2", "ORDER: 002\nROUND: 2\nREPLACES: orders/002-rev.md")
        self.make_order("002-round-3", "ORDER: 002\nROUND: 3\nREPLACES: orders/002-round-2.md")
        # Default cap = 3: unrevised family with a broken plan fails revising() -> cannot revise -> decidable same pass.
        self.make_order("003-broken")
        self.make_order("003-round-2", "ORDER: 003\nROUND: 2\nREPLACES: orders/003-broken.md")
        self.make_order("003-round-3", "ORDER: 003\nROUND: 3\nREPLACES: orders/003-round-2.md")
        (self.repo / "plans").mkdir(exist_ok=True)
        (self.repo / "plans" / "bad.md").write_text("- orders/003-broken.md — missing heading\n")
        self.git("add", "plans/bad.md")
        self.git("commit", "-qm", "broken plan")
        # Over JOIN_CAP on round 1 (below round_cap = 3): a fresh review it could revise waits like any capped one.
        self.make_order("004-join")
        prev = "orders/004-join.md"
        for i in range(1, ceo.JOIN_CAP + 2):
            slug = f"004-join-000000{i}"
            self.make_order(slug, f"ORDER: 004\nROUND: 1\nREPLACES: {prev}")
            prev = f"orders/{slug}.md"
        join_slug = prev[len("orders/"):-3]

        self.install_decider()
        head, now_ts = self.git("rev-parse", "main"), int(time.time())
        ended = datetime.fromtimestamp(now_ts, timezone.utc).isoformat()
        for slug in ("002-round-3", "003-round-3", join_slug):
            self.write_run(slug, {"state": "done", "head": head},
                           {"verdict": "fails", "commit": head, "ended": ended, "findings": COUNTING}, at=now_ts)

        snap = self.snapshot()
        self.assertTrue(ceo.stalled(snap["002-round-3"], now_ts, 45))
        self.assertFalse(ceo.stalled(snap[join_slug], now_ts, 45))
        # Before fix_moves runs, 003-round-3 is unrevised and waits for fix_moves's revision attempt.
        self.assertFalse(ceo.stalled(snap["003-round-3"], now_ts, 45))

        # Cut the join-cap order so the tick focuses on 002-round-3 and 003-round-3.
        (self.repo / "orders" / f"{join_slug}.cut").write_text("checked in snapshot\n")
        self.git("add", "orders")
        self.git("commit", "-qm", "cut join control")

        # Pass 1: fix_moves tries and logs `cannot revise 003-round-3:`, so BOTH 002-round-3 and 003-round-3 are
        # marked decidable in this same pass, and 002-round-3 is decided first.
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        stalls = sorted(p.stem for p in (self.repo / ".ceo" / "stalls").glob("*.json"))
        self.assertEqual(stalls, ["002-round-3", "003-round-3"])
        self.assertIn(": cannot revise 003-round-3:", (self.repo / ".ceo" / "tick.log").read_text())
        self.wait_for(lambda: (self.repo / "orders" / "002-round-3.cut").exists(), "002-round-3 cut")
        self.wait_for(lambda: not any(ceo.held(p) for p in (self.repo / ".ceo" / "decisions").glob("*/launch")),
                      "first decider finished")

        # Pass 2: 003-round-3 is decided and cut immediately.
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.wait_for(lambda: (self.repo / "orders" / "003-round-3.cut").exists(), "003-round-3 cut")
        self.wait_for(lambda: not any(ceo.held(p) for p in (self.repo / ".ceo" / "decisions").glob("*/launch")),
                      "second decider finished")

        # Configured round_cap = 2: revised family at round 2 is also decided at once by tick.
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("round_cap = 2\n")
        self.make_order("005-orig")
        self.make_order("006-rev", "ORDER: 006\nROUND: 1\nRevises: orders/005-orig.md")
        self.make_order("006-round-2", "ORDER: 006\nROUND: 2\nREPLACES: orders/006-rev.md")
        head, now_ts = self.git("rev-parse", "main"), int(time.time())
        ended = datetime.fromtimestamp(now_ts, timezone.utc).isoformat()
        self.write_run("006-round-2", {"state": "done", "head": head},
                       {"verdict": "fails", "commit": head, "ended": ended, "findings": COUNTING}, at=now_ts)
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.wait_for(lambda: (self.repo / "orders" / "006-round-2.cut").exists(), "006-round-2 cut at round_cap=2")

    def test_door_refused_twice_and_written_wrong_wake_decider_while_one_door_or_below_cap_do_not(self):
        self.make_order("010-door")
        self.make_order("010-round-2", "ORDER: 010\nROUND: 2\nREPLACES: orders/010-door.md")
        self.make_order("011-once")
        self.make_order("011-round-2", "ORDER: 011\nROUND: 2\nREPLACES: orders/011-once.md")
        self.make_order("012-door-r1")
        self.make_order("013-wrong")
        self.install_decider(extra_toml="round_cap = 2\n")

        head, now_ts = self.git("rev-parse", "main"), int(time.time())
        ended = datetime.fromtimestamp(now_ts, timezone.utc).isoformat()
        twice = [{"what": "./gate.sh", "exit": 1}, {"what": "./gate.sh", "exit": 1}]
        door_review = {"verdict": "fails", "commit": head, "ended": ended, "door": "./gate.sh exited 1 twice", "findings": []}
        self.write_run("010-round-2", {"state": "done", "head": head, "door_failures": twice}, door_review, at=now_ts)
        self.write_run("011-round-2", {"state": "done", "head": head, "door_failures": twice[:1]},
                       {"verdict": "survives", "commit": head, "ended": ended, "findings": []}, at=now_ts)
        self.write_run("012-door-r1", {"state": "done", "head": head, "door_failures": twice}, door_review, at=now_ts)
        self.write_run("013-wrong", {"state": "failed", "head": head,
                                     "reason": f"{ceo.WRITTEN_WRONG} done-when cannot pass"}, at=now_ts)

        snap = self.snapshot()
        self.assertTrue(ceo.stalled(snap["010-round-2"], now_ts, 45))
        self.assertTrue(ceo.stalled(snap["013-wrong"], now_ts, 45))
        self.assertFalse(ceo.stalled(snap["011-round-2"], now_ts, 45))
        self.assertFalse(ceo.stalled(snap["012-door-r1"], now_ts, 45))

        # Cut the single-door-failure control so tick runs cleanly on the live stops + round-1 door fix.
        (self.repo / "orders" / "011-round-2.cut").write_text("checked\n")
        self.git("add", "orders")
        self.git("commit", "-qm", "cut single door control")

        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.assertTrue((self.repo / "orders" / "012-round-2.md").exists(), "round 1 twice-red door did not get round 2")
        self.assertFalse((self.repo / ".ceo" / "stalls" / "012-door-r1.json").exists())
        self.assertTrue((self.repo / ".ceo" / "stalls" / "010-round-2.json").exists())
        self.assertTrue((self.repo / ".ceo" / "stalls" / "013-wrong.json").exists())
        self.wait_for(lambda: (self.repo / "orders" / "010-round-2.cut").exists(), "010-round-2 cut")
        self.wait_for(lambda: not any(ceo.held(p) for p in (self.repo / ".ceo" / "decisions").glob("*/launch")),
                      "first decider finished")

        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.wait_for(lambda: (self.repo / "orders" / "013-wrong.cut").exists(), "013-wrong cut")

    def test_negative_controls_silent_clock_and_wait_interval(self):
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write('stall_minutes = 45\nround_cap = 2\nceo = ""\n')
        self.make_order("020-below")
        self.make_order("021-auto")
        self.make_order("021-round-2", "ORDER: 021\nROUND: 2\nREPLACES: orders/021-auto.md")
        self.make_order("022-silent")
        self.make_order("023-plain-fail")
        self.make_order("024-wait")
        self.make_order("025-old-review")
        self.make_order("025-round-2", "ORDER: 025\nROUND: 2\nREPLACES: orders/025-old-review.md")

        head, now_ts = self.git("rev-parse", "main"), int(time.time())
        ended = datetime.fromtimestamp(now_ts, timezone.utc).isoformat()
        pre_fix = datetime(2026, 10, 24, tzinfo=timezone.utc).isoformat()
        self.write_run("020-below", {"state": "done", "head": head},
                       {"verdict": "fails", "commit": head, "ended": ended, "findings": COUNTING}, at=now_ts)
        self.write_run("021-round-2", {"state": "done", "head": head},
                       {"verdict": "fails", "commit": head, "ended": ended, "findings": COUNTING}, at=now_ts)
        self.mark_ready("022-silent", now_ts)
        self.write_run("023-plain-fail", {"state": "failed", "head": head, "reason": ""}, at=now_ts)
        self.write_run("024-wait", {"state": "failed", "head": head,
                                    "reason": f"{ceo.WRITTEN_WRONG} impossible"}, at=now_ts)
        self.write_run("025-round-2", {"state": "done", "head": head},
                       {"verdict": "fails", "commit": head, "ended": pre_fix, "findings": COUNTING}, at=now_ts)

        snap = self.snapshot()
        for slug in ("020-below", "021-round-2", "022-silent", "023-plain-fail"):
            self.assertFalse(ceo.stalled(snap[slug], now_ts, 45), f"{slug} stalled prematurely")
        # Review predating FIX_SINCE is not auto-revised by fix_moves, so it IS decidable at once.
        self.assertTrue(ceo.stalled(snap["025-round-2"], now_ts, 45))
        # Silent run keeps the 45-minute stall clock (+2700 False, +2701 True).
        self.assertFalse(ceo.stalled(snap["022-silent"], now_ts + 2700, 45))
        self.assertTrue(ceo.stalled(snap["022-silent"], now_ts + 2701, 45))
        self.assertFalse(ceo.stalled(snap["023-plain-fail"], now_ts + 2700, 45))
        self.assertTrue(ceo.stalled(snap["023-plain-fail"], now_ts + 2701, 45))

        # A CEO "wait" decision clears immediate decidability and grants one full stall_minutes interval.
        self.assertTrue(ceo.stalled(snap["024-wait"], now_ts, 45))
        wait_at = now_ts + 10
        ceo.event(self.repo, "wait", "024-wait", "024-wait: waiting one more interval.",
                  at=datetime.fromtimestamp(wait_at, timezone.utc).isoformat())
        snap_wait = self.snapshot()
        self.assertFalse(snap_wait["024-wait"].get("decidable"))
        self.assertFalse(ceo.stalled(snap_wait["024-wait"], wait_at + 2700, 45))
        self.assertTrue(ceo.stalled(snap_wait["024-wait"], wait_at + 2701, 45))

        # Running tick lets fix_moves file round 2 for 020-below and auto-revise 021-round-2 without stalling either.
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.assertTrue((self.repo / "orders" / "020-round-2.md").exists())
        self.assertTrue((self.repo / "orders" / "021-round-2.cut").exists())
        self.assertTrue(any((self.repo / "orders").glob("*-revised.md")))
        self.assertFalse((self.repo / ".ceo" / "stalls" / "020-below.json").exists())
        self.assertFalse((self.repo / ".ceo" / "stalls" / "021-round-2.json").exists())

    def test_two_decidable_stops_in_one_pass_mark_both_and_run_deciders_one_at_a_time(self):
        self.make_order("030-door")
        self.make_order("030-round-2", "ORDER: 030\nROUND: 2\nREPLACES: orders/030-door.md")
        self.make_order("031-wrong")
        gate = self.tmp / "release-decider"
        seen_log, started_prefix = self.install_decider(extra_toml="round_cap = 2\n", gate_file=gate)

        head, now_ts = self.git("rev-parse", "main"), int(time.time())
        ended = datetime.fromtimestamp(now_ts, timezone.utc).isoformat()
        twice = [{"what": "./gate.sh", "exit": 1}, {"what": "./gate.sh", "exit": 1}]
        self.write_run("030-round-2", {"state": "done", "head": head, "door_failures": twice},
                       {"verdict": "fails", "commit": head, "ended": ended, "door": "./gate.sh exited 1 twice", "findings": []},
                       at=now_ts)
        self.write_run("031-wrong", {"state": "failed", "head": head,
                                     "reason": f"{ceo.WRITTEN_WRONG} contradictory"}, at=now_ts)

        # Pass 1 marks both stalls in the same pass, but only runs the first decider.
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        stalls = sorted(p.stem for p in (self.repo / ".ceo" / "stalls").glob("*.json"))
        self.assertEqual(stalls, ["030-round-2", "031-wrong"])
        self.wait_for(lambda: Path(f"{started_prefix}-030-round-2").exists(), "first decider started")
        time.sleep(0.2)
        self.assertFalse(Path(f"{started_prefix}-031-wrong").exists(), "second decider overlapped first")

        # Releasing the gate finishes decider 1; Pass 2 starts and finishes decider 2.
        gate.touch()
        self.wait_for(lambda: (self.repo / "orders" / "030-round-2.cut").exists(), "030-round-2 cut")
        self.wait_for(lambda: not any(ceo.held(p) for p in (self.repo / ".ceo" / "decisions").glob("*/launch")),
                      "first decider exited")
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.wait_for(lambda: (self.repo / "orders" / "031-wrong.cut").exists(), "031-wrong cut")
        self.wait_for(lambda: not any(ceo.held(p) for p in (self.repo / ".ceo" / "decisions").glob("*/launch")),
                      "second decider exited")
        seen = [json.loads(line)["slug"] for line in seen_log.read_text().splitlines()]
        self.assertEqual(seen, ["030-round-2", "031-wrong"])

    def test_a_decidable_stop_replaces_an_older_silent_stall_in_the_pass_that_sees_it(self):
        self.make_order("040-door")
        self.make_order("040-round-2", "ORDER: 040\nROUND: 2\nREPLACES: orders/040-door.md")
        self.make_order("041-plain")
        gate = self.tmp / "release-decider"
        seen_log, started_prefix = self.install_decider(extra_toml="round_cap = 2\n", gate_file=gate)
        at = int(time.time())
        for slug in ("040-round-2", "041-plain"):
            self.mark_ready(slug, at - 3000)
        ceo.record_stalls(self.repo, self.snapshot(), at - 200)
        folder = self.repo / ".ceo" / "stalls"
        old = {slug: ceo.read_json(folder / f"{slug}.json") for slug in ("040-round-2", "041-plain")}
        self.assertTrue(all(old.values()), old)

        head, now_ts = self.git("rev-parse", "main"), int(time.time())
        ended = datetime.fromtimestamp(now_ts, timezone.utc).isoformat()
        twice = [{"what": "./gate.sh", "exit": 1}, {"what": "./gate.sh", "exit": 1}]
        self.write_run("040-round-2", {"state": "done", "head": head, "door_failures": twice},
                       {"verdict": "fails", "commit": head, "ended": ended, "door": "./gate.sh exited 1 twice",
                        "findings": []}, at=now_ts)
        # A plain failure is no decidable stop: its new progress releases its silent stall, as before.
        self.write_run("041-plain", {"state": "failed", "head": head, "reason": ""}, at=now_ts)

        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        new = ceo.read_json(folder / "040-round-2.json")
        self.assertGreater(new.get("last_progress", 0), old["040-round-2"]["last_progress"])
        self.assertFalse((folder / "041-plain.json").exists())
        status = (self.repo / "STATUS.md").read_text()
        self.assertIn(ceo.stall_line(new), status)
        self.assertNotIn(ceo.stall_line(old["040-round-2"]), status)
        self.wait_for(lambda: Path(f"{started_prefix}-040-round-2").exists(), "a decider started on that pass")
        gate.touch()
        self.wait_for(lambda: (self.repo / "orders" / "040-round-2.cut").exists(), "040-round-2 decided")

    def test_over_the_join_cap_a_fresh_revisable_review_waits_for_the_revision_refusal(self):
        previous = "050-work"
        self.make_order(previous)
        for count in range(1, ceo.JOIN_CAP + 2):
            slug = f"050-join-{count:07x}"
            self.make_order(slug, f"ROUND: 1\nREPLACES: orders/{previous}.md")
            previous = slug
        head, now_ts = self.git("rev-parse", "main"), int(time.time())
        ended = datetime.fromtimestamp(now_ts, timezone.utc).isoformat()
        review = {"verdict": "fails", "commit": head, "ended": ended, "findings": COUNTING}
        self.write_run(slug, {"state": "done", "head": head}, review, at=now_ts)
        self.assertFalse(self.snapshot()[slug].get("decidable"))
        # Once a revision is refused in tick.log, the same review is decided at once.
        with open(self.repo / ".ceo" / "tick.log", "a") as log:
            log.write(f"2026-12-16T00:00:00+00:00: cannot revise {slug}: refused\n")
        self.assertTrue(ceo.stalled(self.snapshot()[slug], now_ts, 45))
        (self.repo / ".ceo" / "tick.log").unlink()
        # A review before FIX_SINCE, and a door refused twice, need no refusal first.
        old_review = {**review, "ended": datetime(2026, 10, 24, tzinfo=timezone.utc).isoformat()}
        self.write_run(slug, {"state": "done", "head": head}, old_review, at=now_ts)
        self.assertTrue(self.snapshot()[slug].get("decidable"))
        twice = [{"what": "./gate.sh", "exit": 1}, {"what": "./gate.sh", "exit": 1}]
        self.write_run(slug, {"state": "done", "head": head, "door_failures": twice},
                       {**review, "door": "./gate.sh exited 1 twice", "findings": []}, at=now_ts)
        self.assertTrue(self.snapshot()[slug].get("decidable"))

    def test_without_a_decider_a_stop_held_at_once_leaves_main_alone(self):
        # A ceo of "" starts no decider: the immediate hold alone never writes main.
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write('round_cap = 1\nceo = ""\n')
        self.make_order("060-door")
        head, now_ts = self.git("rev-parse", "main"), int(time.time())
        twice = [{"what": "./gate.sh", "exit": 1}, {"what": "./gate.sh", "exit": 1}]
        self.write_run("060-door", {"state": "done", "head": head, "door_failures": twice},
                       {"verdict": "fails", "commit": head, "ended": datetime.fromtimestamp(now_ts, timezone.utc).isoformat(),
                        "door": "./gate.sh exited 1 twice", "findings": []}, at=now_ts)
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.assertTrue((self.repo / ".ceo" / "stalls" / "060-door.json").exists())
        self.assertEqual(self.git("rev-parse", "main"), head)
        self.assertEqual(list((self.repo / ".ceo" / "decisions").glob("*/launch")), [])

    def test_first_tick_over_join_cap_below_round_cap_logs_refusal_and_wakes_decider(self):
        # Round 1 (below default round_cap = 3) over JOIN_CAP: the first tick logs the refusal and wakes the decider.
        previous = "070-work"
        self.make_order(previous)
        for count in range(1, ceo.JOIN_CAP + 2):
            slug = f"070-join-{count:07x}"
            self.make_order(slug, f"ROUND: 1\nREPLACES: orders/{previous}.md")
            previous = slug
        gate = self.tmp / "release-decider"
        _, started_prefix = self.install_decider(gate_file=gate)
        head, now_ts = self.git("rev-parse", "main"), int(time.time())
        review = {"verdict": "fails", "commit": head,
                  "ended": datetime.fromtimestamp(now_ts, timezone.utc).isoformat(), "findings": COUNTING}
        self.write_run(slug, {"state": "done", "head": head}, review, at=now_ts)
        path = f"orders/{slug}.md"
        orders = ceo.order_snapshot(self.repo)
        family = ceo.order_families(orders)[path]
        self.assertTrue(ceo_train.can_revise(orders, family, path, review))
        self.assertFalse(self.snapshot()[slug].get("decidable"))
        with self.assertRaisesRegex(ceo.Refused, f"join {ceo.JOIN_CAP + 1} exceeds `join_cap` {ceo.JOIN_CAP}"):
            ceo_train.revising(self.repo, self.read(slug), review)("main")

        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.assertFalse((self.repo / "orders" / "070-round-2.md").exists())
        self.assertFalse(any(row["revises"] == path for row in ceo.order_snapshot(self.repo).values()))
        self.assertIn(f": cannot revise {slug}: join {ceo.JOIN_CAP + 1} exceeds `join_cap` {ceo.JOIN_CAP}",
                      (self.repo / ".ceo" / "tick.log").read_text())
        self.assertTrue((self.repo / ".ceo" / "stalls" / f"{slug}.json").exists())
        self.wait_for(lambda: Path(f"{started_prefix}-{slug}").exists(), "decider started on the first pass")
        gate.touch()
        self.wait_for(lambda: (self.repo / "orders" / f"{slug}.cut").exists(), "over-join-cap order decided")

    def test_older_silent_stall_and_join_cap_notice_do_not_defer_over_join_cap_failed_review(self):
        prev = "080-work"
        self.make_order(prev)
        for n in range(1, ceo.JOIN_CAP + 2):
            slug = f"080-join-{n:07x}"
            self.make_order(slug, f"ROUND: 1\nREPLACES: orders/{prev}.md")
            prev = slug
        path, gate, cdir = f"orders/{slug}.md", self.tmp / "g", self.repo / ".ceo"
        _, started = self.install_decider(gate_file=gate)
        now, why = int(time.time()), f"join {ceo.JOIN_CAP + 1} exceeds `join_cap` {ceo.JOIN_CAP}"
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
        self.mark_ready(slug, now - 3000)
        ceo.record_stalls(self.repo, self.snapshot(), now - 200)
        stall = cdir / f"stalls/{slug}.json"
        old = ceo.read_json(stall)
        self.assertTrue(old)
        (cdir / "waiting").mkdir(parents=True, exist_ok=True)
        ceo.write_json(cdir / f"waiting/{slug}.json",
                       {"order": path, "title": slug, "decision": f"join-cap-{slug}", "detail": why,
                        "question": f"How should this stop proceed: {why}?", "time": iso(now + 10)})
        head = self.git("rev-parse", "main")
        self.write_run(slug, {"state": "done", "head": head},
                       {"verdict": "fails", "commit": head, "ended": iso(now), "findings": COUNTING}, at=now)
        snap = self.snapshot()[slug]
        self.assertTrue(snap["last_progress"] > old["last_progress"] and not snap.get("decidable"))
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.assertFalse(any(r["revises"] == path for r in ceo.order_snapshot(self.repo).values()))
        self.assertIn(f": cannot revise {slug}: {why}", (cdir / "tick.log").read_text())
        new, status = ceo.read_json(stall), (self.repo / "STATUS.md").read_text()
        self.assertGreater(new.get("last_progress", 0), old["last_progress"])
        self.assertTrue(ceo.stall_line(new) in status and ceo.stall_line(old) not in status)
        self.wait_for(lambda: Path(f"{started}-{slug}").exists(), "decider")
        gate.touch()
        self.wait_for(lambda: (self.repo / f"orders/{slug}.cut").exists(), "cut")

    def test_older_silent_stall_unblocks_refused_revision_while_current_stall_holds_fix_moves(self):
        self.make_order("085-broken")
        self.make_order("085-round-2", "ORDER: 085\nROUND: 2\nREPLACES: orders/085-broken.md")
        self.make_order("086-held")
        (self.repo / "plans").mkdir(exist_ok=True)
        (self.repo / "plans/bad.md").write_text("- orders/085-broken.md — missing heading\n")
        self.git("add", "plans/bad.md")
        self.git("commit", "-qm", "broken plan")
        gate, cdir = self.tmp / "g", self.repo / ".ceo"
        _, started = self.install_decider(extra_toml="round_cap = 2\n", gate_file=gate)
        now, head = int(time.time()), self.git("rev-parse", "main")
        rev = {"verdict": "fails", "commit": head,
               "ended": datetime.fromtimestamp(now, timezone.utc).isoformat(), "findings": COUNTING}
        self.mark_ready("085-round-2", now - 3000)
        self.write_run("086-held", {"state": "done", "head": head}, rev, at=now - 3000)
        ceo.record_stalls(self.repo, self.snapshot(), now - 200)
        old = ceo.read_json(cdir / "stalls/085-round-2.json")
        self.assertTrue(old and ceo.read_json(cdir / "stalls/086-held.json"))
        self.write_run("085-round-2", {"state": "done", "head": head}, rev, at=now)
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.assertFalse((self.repo / "orders/086-round-2.md").exists())
        self.assertIn(": cannot revise 085-round-2:", (cdir / "tick.log").read_text())
        self.assertGreater(ceo.read_json(cdir / "stalls/085-round-2.json").get("last_progress", 0), old["last_progress"])
        self.wait_for(lambda: Path(f"{started}-085-round-2").exists(), "decider")
        gate.touch()
        self.wait_for(lambda: (self.repo / "orders/085-round-2.cut").exists(), "cut")


class DoorOneRound(DoorCase):
    def test_one_round_door_checks_hold_twice_failed_done_when_without_default_decider_moving_main(self):
        # DoorCase.one_round() sets ceo = "" beside round_cap = 1 so door checks keep main clean across ticks.
        slug = "074-bad-check"
        self.one_round()
        self.gate()
        done_when = f'test -f {slug}.txt || exit 1\ncase "$PWD" in */.ceo/door) exit 1;; esac'
        result = self.reviewed(slug, done_when=done_when)
        main, head = self.main(), result["head"]
        work = ("--worker", self.model("own"), "--reviewer", self.model("clean"))
        self.tick_while(lambda: self.read(slug, "review.json").get("verdict") == "fails",
                        "the second done-when failure failed it", *work, timeout=300)
        for _ in range(3):
            self.wait_for(lambda: not ceo.held(self.repo / ".ceo" / "locks" / "door.lock"), "the door ended", 300)
            self.assertNotIn("started the door", self.tick(*work))
        self.wait_for(lambda: not ceo.held(self.repo / ".ceo" / "locks" / "door.lock"), "the door ended", 300)
        self.assertEqual([(one["what"], one["exit"], one["joined"]) for one in self.read(slug)["door_failures"]],
                         [("its done-when block", 1, head)] * 2)
        self.assertTrue((self.repo / ".ceo" / "stalls" / f"{slug}.json").exists())
        self.assertEqual((self.main(), self.on_origin(f"refs/heads/order/{slug}")), (main, head))
        self.assertEqual(self.server()[0]["state"], "OPEN")
        self.assertEqual(list((self.repo / ".ceo" / "decisions").glob("*/launch")), [])


if __name__ == "__main__":
    unittest.main()
