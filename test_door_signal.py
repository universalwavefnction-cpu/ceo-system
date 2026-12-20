"""A merge check cut off from outside the door, by a real SIGTERM sent while it runs, gave no verdict: the real door,
as the tick starts it, keeps a `signal` row, merges nothing, files nothing, and takes the piece again on its next pass;
the third cut off in a row holds it and wakes the decider once. Real Git and a bare origin; GitHub and the models are
stand-ins (test_door)."""
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from unittest import mock

import ceo
import ceo_recheck
from test_ceo import order_text
from test_door import DoorCase
from test_tick import CEO


class Signal(DoorCase):
    def setUp(self):
        super().setUp()
        self.hold = self.tmp / "hold"
        self.hold.mkdir()

    def waits(self, which):
        """Shell lines that, while `<which>.armed` stands, write their shell's PID and wait to be cut off."""
        pid, armed = (shlex.quote(str(self.hold / f"{which}.{end}")) for end in ("pid", "armed"))
        return (f"if [ -e {armed} ]; then echo \"{which}: the long part starts\"; echo $$ > {pid}.new && mv {pid}.new {pid}\n"
                "  i=0; while [ $i -lt 600 ]; do sleep 0.2; i=$((i + 1)); done; fi")

    def block(self, slug):
        """A done-when that may be cut off, or fail with a verdict while `<slug>.fail` stands, at the door alone."""
        fail = shlex.quote(str(self.hold / f"{slug}.fail"))
        return f"{self.waits('done')}\nif [ -e {fail} ]; then echo 'not built as asked'; exit 1; fi\ntest -f {slug}.txt"

    def build(self, *slugs):
        fail = shlex.quote(str(self.hold / "gate.fail"))  # it names the file a joined tree fails the gate by
        self.gate(f"{self.waits('gate')}\nif [ -e {fail} ] && [ -e \"$(cat {fail})\" ]; then "
                  "echo 'FAIL: test_x (test_red.Red.test_x)'; exit 1; fi")
        for slug in slugs:
            result = self.reviewed(slug, done_when=self.block(slug))
            self.assertEqual((result["state"], self.read(slug, "review.json")["verdict"]), ("done", "survives"), result)

    def work(self):
        return ("--worker", self.model("own"), "--reviewer", self.model("clean"))

    def door_cut_off(self, which, kind=signal.SIGTERM):
        """The real door, its done-when or gate sent kind from outside it in mid-run: its exit and what it said."""
        pid, armed = self.hold / f"{which}.pid", self.hold / f"{which}.armed"
        pid.unlink(missing_ok=True)
        armed.touch()
        door = subprocess.Popen([sys.executable, str(CEO), "door"], cwd=self.repo, env=self.env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(lambda: door.poll() is None and (door.kill(), door.wait()))
        try:
            self.wait_for(lambda: pid.exists() or door.poll() is not None, f"the {which} started", timeout=120)
            self.assertTrue(pid.exists(), door.stdout.read() if door.poll() is not None else "")
            os.kill(int(pid.read_text()), kind)
        finally:
            armed.unlink(missing_ok=True)  # a check started again by the same door runs whole: halving would show
        said, _ = door.communicate(timeout=300)
        return door.returncode, said

    def gated(self):
        """How many times gate.sh ran, one commit a line."""
        return len(self.marks.read_text().split()) if self.marks.exists() else 0

    def signals(self, slug):
        return [row for row in self.read(slug).get("door_signals", ()) if row.get("cause") == "signal"]

    def events(self, kind):
        return [one for one in ceo.events(self.repo)[0] if one["event"] == kind]

    def orders_on_origin(self):
        return self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main", "orders/").split()

    def taken_again_by_door(self, slug):
        with mock.patch.dict(os.environ, self.env):
            return slug in [one for one, _ in ceo.door_runs(self.repo)]

    def assert_cut_off_and_kept(self, slug, rows, code, said, before, orders):
        self.assertEqual(code, 2, said)
        self.assertIn(f"ceo: the door takes orders/{slug}.md again later: ", said)
        result, found = self.read(slug), self.signals(slug)
        self.assertEqual(len(found), rows, result)
        self.assertEqual(found[-1]["evidence"]["signal"], "SIGTERM", found[-1])
        self.assertIn(found[-1]["exit"], (-15, 143), found[-1])
        self.assertEqual({"what", "exit", "joined", "time", "cause", "evidence"} - set(found[-1]), set())
        self.assertNotIn("door_failures", result)  # no verdict: nothing counts toward a fix round
        self.assertNotIn("attention", result)
        self.assertNotIn("merged", result)
        self.assertEqual((self.main(), self.orders_on_origin()), (before, orders), "a cut-off check moved main")
        self.assertEqual(self.server()[0]["state"] if len(self.server()) == 1 else "OPEN", "OPEN")
        self.assertTrue(self.taken_again_by_door(slug), result)

    def assert_merged(self, slug):
        result = self.read(slug)
        self.assertTrue(result.get("merged") and result.get("cleared"), result)
        return result

    def install_decider(self):
        """A decider that logs each wake, with the signal rows its records hold, and cuts the piece."""
        seen, decider = self.tmp / "decided.jsonl", self.tmp / "decider.py"
        decider.write_text(
            "import json, sys\n"
            "records = json.loads(sys.stdin.read().split('Quoted records:\\n', 1)[1])\n"
            "rows = [one.get('cause') for one in records.get('result.json', {}).get('door_signals', [])]\n"
            f"open({str(seen)!r}, 'a').write(json.dumps({{'slug': records['stall']['slug'], 'rows': rows}}) + '\\n')\n"
            "print(json.dumps({'decision': 'cut', 'reason': 'Cut after three cut-off checks.'}))\n")
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write(f"stall_minutes = 45\nceo = {json.dumps(shlex.join([sys.executable, '-B', str(decider)]))}\n")
        self.commit_all("a decider that logs each wake")
        return seen

    def woken(self, seen):
        return [json.loads(line) for line in seen.read_text().splitlines()] if seen.exists() else []

    def idle(self):
        self.wait_for(lambda: not ceo.held(self.repo / ".ceo" / "locks" / "door.lock"), "the door ended", timeout=120)
        self.wait_for(lambda: not any(ceo.held(p) for p in (self.repo / ".ceo" / "decisions").glob("*/launch")),
                      "deciders ended", timeout=120)

    def test_a_gate_ended_by_sigterm_is_taken_again_and_then_merges(self):
        slug = "101-gate"
        self.build(slug)
        before, orders = self.main(), self.orders_on_origin()
        for rows in (1, 2):  # killed twice in mid-run, then left alone
            self.assert_cut_off_and_kept(slug, rows, *self.door_cut_off("gate"), before, orders)
        self.assertEqual([row["what"] for row in self.signals(slug)], ["./gate.sh", "./gate.sh"])
        self.assertEqual(len(self.events("cut-off")), 2)
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        result = self.assert_merged(slug)
        self.assertEqual(len(self.signals(slug)), 2, result)
        self.assertEqual(self.orders_on_origin(), orders, "a round, join or order was filed")
        self.assertFalse((self.repo / ".ceo" / "decisions").exists(), "a decider was started")

    def test_a_done_when_ended_by_sigterm_is_taken_again_and_then_merges(self):
        slug = "102-done"
        self.build(slug)
        before, orders, gated = self.main(), self.orders_on_origin(), self.gated()
        self.assert_cut_off_and_kept(slug, 1, *self.door_cut_off("done"), before, orders)
        self.assertEqual(self.signals(slug)[0]["what"], "its done-when block")
        self.assertEqual(self.gated(), gated, "the gate ran after the done-when was cut off")
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assert_merged(slug)
        self.assertEqual((len(self.signals(slug)), self.gated()), (1, gated + 1))

    def test_a_cut_off_check_merges_nothing_spends_no_round_and_wakes_no_decider(self):
        slug = "103-nothing"
        self.build(slug)
        seen = self.install_decider()
        before, orders = self.main(), self.orders_on_origin()
        self.assert_cut_off_and_kept(slug, 1, *self.door_cut_off("gate"), before, orders)
        with mock.patch.dict(os.environ, self.env):
            snapshot = ceo.stall_snapshot(self.repo, ceo.ready_times(self.repo))
            ceo.fix_moves(self.repo)
            ceo.join_moves(self.repo)
        self.assertFalse(snapshot.get(slug, {}).get("decidable"), snapshot.get(slug))
        self.assertEqual(self.read(slug, "review.json")["verdict"], "survives")
        self.assertEqual((self.main(), self.orders_on_origin()), (before, orders), "a round or join was filed")
        self.tick(*self.work())  # one pass: the tick starts the door, which takes the piece again and merges it
        self.wait_for(lambda: "cleared" in self.read(slug), "the door the tick started merged it", timeout=120)
        self.idle()
        self.assert_merged(slug)
        self.assertEqual(self.orders_on_origin(), orders, "a round, join or order was filed")
        self.assertEqual(self.woken(seen), [], "a decider was woken")

    def test_three_cut_off_checks_in_a_row_hold_the_piece_and_wake_the_decider_once(self):
        slug = "104-held"
        self.build(slug)
        seen = self.install_decider()
        before, orders = self.main(), self.orders_on_origin()
        for rows in (1, 2):
            self.assert_cut_off_and_kept(slug, rows, *self.door_cut_off("gate"), before, orders)
        code, said = self.door_cut_off("gate")
        self.assertEqual(code, 1, said)
        self.assertIn(f"ceo: needs attention: orders/{slug}.md: ", said)
        result = self.read(slug)
        self.assertEqual([row["cause"] for row in self.signals(slug)], ["signal"] * 3, result)
        self.assertEqual(result["door_refusal"]["cause"], "signal", result)
        self.assertIn("3 checks in a row were cut off", result["attention"])
        self.assertTrue(ceo_recheck.held(result), result)
        self.assertNotIn("door_failures", result)
        self.assertEqual((self.main(), self.orders_on_origin()), (before, orders))
        self.assertFalse(self.taken_again_by_door(slug), "a held piece is taken again by the door")
        for _ in range(2):  # the decidable stop wakes the decider at once, and only once
            self.tick(*self.work())
            self.idle()
        self.assertEqual(self.woken(seen), [{"slug": slug, "rows": ["signal"] * 3}])
        self.assertEqual(len(self.events("cut-off")), 2)

    def test_a_done_when_cut_off_twice_after_its_own_verdict_is_taken_again_while_another_build_runs(self):
        slug, other = "110-verdict-then-cut", "111-busy"
        self.build(slug)
        self.commit_order(other + ".md")
        fail = self.hold / f"{slug}.fail"
        fail.touch()
        red = self.door()  # a verdict: its done-when exits 1, a retry that waits for the builders, as on main
        self.assertEqual(red.returncode, 2, red.stdout + red.stderr)
        self.assertEqual([row["cause"] for row in self.read(slug)["door_failures"]], ["done-when"])
        fail.unlink()
        for rows in (1, 2):  # below the limit: the verdict on record is no longer its present one
            code, said = self.door_cut_off("done")
            self.assertEqual(code, 2, said)
            self.assertEqual(len(self.signals(slug)), rows, self.read(slug))
        self.assertTrue(ceo_recheck.due(self.read(slug)), self.read(slug))
        worker = self.ceo_bg("run", "orders/" + other + ".md", "--worker",
                             self.model("wait", str(self.tmp / "started"), str(self.release)))
        try:
            self.wait_for(lambda: (self.tmp / ("started-" + other)).exists(), "the other builder started")
            tick = self.tick(*self.work())
            self.assertIn("ceo: started the door", tick, "a cut-off retry waited for an unrelated build")
            self.wait_for(lambda: "cleared" in self.read(slug), "the retry the tick started merged it", timeout=120)
            self.assertIsNone(worker.poll(), "the other builder was stopped")
            self.assertEqual(len(self.signals(slug)), 2)
        finally:
            self.release.touch()
            worker.communicate(timeout=120)
        self.idle()

    def test_a_cut_off_shared_check_is_taken_again_whole_and_blames_no_piece(self):
        pieces = ("105-one", "106-two")
        self.build(*pieces)
        before, orders = self.main(), self.orders_on_origin()
        gated = self.gated()
        code, said = self.door_cut_off("gate")
        self.assertIn("door: riders 106-two", (self.run_dir("105-one") / "door.log").read_text())  # one shared check
        for slug in pieces:
            self.assert_cut_off_and_kept(slug, 1, code, said, before, orders)
            self.assertNotIn("red_main", self.read(slug))
        self.assertEqual(self.gated() - gated, 1, "the shared check was halved")
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        merged = {self.assert_merged(slug)["merged"] for slug in pieces}
        self.assertEqual(len(merged), 1, "the pieces were not taken again whole, in one check")
        self.assertEqual(self.gated() - gated, 2)

    def test_a_check_that_exits_one_keeps_its_own_cause_and_is_never_a_signal(self):
        cases = {"107-red-done": "done-when", "108-red-gate": "gate-test"}
        self.build(*cases)
        (self.hold / "107-red-done.fail").touch()
        (self.hold / "gate.fail").write_text("108-red-gate.txt")
        door = self.door()  # their shared check red, then each alone: a retry each, as on main
        said = door.stdout + door.stderr
        self.assertEqual(door.returncode, 2, said)
        for slug, cause in cases.items():
            result = self.read(slug)
            self.assertEqual([(row["cause"], row["exit"]) for row in result["door_failures"]], [(cause, 1)], result)
            self.assertNotIn("door_signals", result)
            self.assertNotIn("attention", result)
            self.assertIn(f"ceo: the door takes orders/{slug}.md again later: ", said)
            self.assertIn("a retry of a failed merge", [one["sentence"] for one in self.events("retry") if one["slug"] == slug][-1])
        self.assertEqual(self.read("108-red-gate")["door_failures"][0]["evidence"]["tests"], ["test_red.Red.test_x"])
        self.assertEqual(self.events("cut-off"), [])

    def test_a_check_the_door_stopped_at_its_own_clock_is_never_a_signal(self):
        slug = "109-clock"
        self.build(slug)
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("door_timeout = 3\n")
        self.commit_all("a short door clock")
        (self.hold / "gate.armed").touch()
        door = self.door()
        (self.hold / "gate.armed").unlink()
        said = door.stdout + door.stderr
        self.assertEqual(door.returncode, 2, said)
        result = self.read(slug)
        self.assertNotIn("door_signals", result)
        failure = result["door_failures"][0]
        self.assertEqual((failure["exit"], failure["limit_seconds"], "cause" in failure), (None, 3, False), failure)
        self.assertIn("ran past the 3s wall clock", said)
        self.assertEqual(self.events("cut-off"), [])
