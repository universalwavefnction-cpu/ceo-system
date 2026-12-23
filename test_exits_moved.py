"""A row of EXITS.md that says `yes` names an exit that moves its state on main: each case puts a piece in a row's state,
runs the exit the row names and looks; while that exit moves nothing there, the row may not say `yes` with it."""
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import board
import book
import ceo_stage
import ceo_trial
import test_book_close
import test_tick

HERE = Path(__file__).resolve().parent
INTENT = "intents/sample.md"
MAP = "# Sample\n\n## Map\n### Now\n- plans/sample.md — Sample\n  - Work #p1\n"


def row(source, state):
    return next(r for r in ceo_stage.exits(HERE) if r["state"] == state and r["written by"].startswith(source + ":"))


class Moved(test_tick.TickCase):  # Close's helpers borrowed, its module imported: else its tests would run again here
    file, land, show, book, pass_trial = (getattr(test_book_close.Close, name) for name in ("file", "land", "show", "book", "pass_trial"))

    def sample(self, proof="", days=0):
        self.file({INTENT: MAP + proof, "plans/sample.md": "# Sample\n- orders/001-work.md\n",
                   "orders/001-work.md": test_book_close.order("Work", INTENT + " #p1 finishes")}, days=days)

    def proof_exit_is_not_claimed(self):
        """#q1 of a closed intent stands `not yet run`; while `ceo.py proof` refuses it, its row names no built exit there."""
        drawn = next(m for m in self.book()["maps"] if m["intent"] == INTENT)
        self.assertEqual(drawn["stages"][0]["proof"][0]["state"], "not yet run", "the scene holds no proof line owed")
        got = self.ceo("proof", INTENT, "#q1", "true")
        if got.returncode:
            self.assertIn("already closed", got.stdout + got.stderr)
            said = row("state", "not yet run")
            self.assertFalse(said["built"] == "yes" and "ceo_serves.proof_cli" in said["act"],
                             "state: not yet run says yes with `ceo_serves.proof_cli` as its exit, which refuses a proof "
                             "line owed on a closed intent: build the mover or mark the row OWED")

    def record_mover_is_not_claimed(self, before, why, case):
        """A step stuck on its record that nothing moved on main: its row names no built mover in `book.put_unbooked`."""
        step = self.book()["book"]["intents"][0]["steps"][0]
        if (step["state"], step.get("why")) == ("stuck", why) and self.git("rev-parse", "main") == before:
            said = row("view", "stuck: record")
            self.assertFalse(said["built"] == "yes" and "book.put_unbooked" in said["act"],
                             f"view: stuck: record says yes with `book.put_unbooked` as its mover, which moves nothing on "
                             f"main for {case}: build the mover or mark the row OWED")

    def test_a_proof_line_of_a_built_intent_is_moved_by_the_exit_its_row_names(self):
        self.sample("- Confirm the work #q1\n")
        self.assertEqual(self.ceo("proof", INTENT, "#q1", "test -f plans/sample.md").returncode, 0)  # named while its step is open
        self.land("001-work")
        self.pass_trial(INTENT)
        with patch.dict(os.environ, self.env), patch.object(ceo_trial, "detached", return_value=True) as started:
            book.close_built(self.repo)
        self.assertIsNone(self.show("intents/sample.closed"), "the tick closed an intent over a proof line not yet run")
        self.assertEqual([call.args[1:4] for call in started.call_args_list], [("proofs", "proof", "--due")])
        said = row("state", "not yet run")
        self.assertEqual((said["built"], [name for name in ("book.close_built", "ceo_trial.prove", "ceo_status.idle_spell") if name not in said["act"]]), ("yes", []))
        with patch.dict(os.environ, self.env):
            self.assertEqual(ceo_trial.prove(self.repo, 60), 0)
        self.assertEqual(self.book()["maps"][0]["stages"][0]["proof"][0]["state"], "passed", "the exit the row names did not move the line")

    def test_b_proof_owed_on_an_intent_closed_by_hand_has_no_built_exit(self):
        self.sample("- Confirm the work #q1\n")
        self.file({"intents/sample.closed": "Closed by hand.\n"}, "close by hand")
        self.proof_exit_is_not_claimed()

    def test_c_a_finishing_order_landed_by_hand_is_moved_by_no_daily_pass(self):
        self.sample(days=2)
        marker = self.repo / ".ceo" / "landed-by-hand" / "001-work"
        marker.parent.mkdir(parents=True)
        marker.write_text("landed by hand\n")
        before = self.git("rev-parse", "main")
        with patch.dict(os.environ, self.env):
            book.put_unbooked(self.repo)
        self.assertEqual(json.loads((self.repo / ".ceo" / "unbooked.json").read_text())["lines"], {})
        self.record_mover_is_not_claimed(before, "record", "a hand landing")

    def test_d_a_step_built_without_its_merge_is_only_listed_under_held(self):
        self.sample(days=2)
        landed = dict(number="001", title="Work", state="landed", how="merged", piece="#p1", commit=None,
                      merged_at="2026-12-01T00:00:00+00:00")
        one = {"intent": INTENT, "title": "Sample", "stages": [{"pieces": [{"key": "#p1", "line": "Work"}], "orders": [landed]}]}
        facts = []
        step = book.tally(one, {"001": "finishes"}, unbooked=facts)["steps"][0]
        self.assertEqual((step["state"], step["why"]), ("stuck", "record"), "a merge main does not hold reads otherwise")
        before = self.git("rev-parse", "main")
        with patch.dict(os.environ, self.env), patch.object(board, "status_file", return_value={"book": {"unbooked": facts}}):
            book.put_unbooked(self.repo)
        self.assertIn("- `#p1` of `intents/sample.md` reads built by order 001, whose merge main does not hold",
                      (self.repo / "STATUS.md").read_text(), "the daily pass did not list the missing merge under Held")
        if self.git("rev-parse", "main") == before:  # a line under Held is a notice: the step stands where it stood
            said = row("view", "stuck: record")
            self.assertFalse(said["built"] == "yes" and "book.put_unbooked" in said["act"],
                             "view: stuck: record says yes with `book.put_unbooked` as its mover, which only lists a merge "
                             "main does not hold under Held and moves nothing on main: build the mover or mark it OWED")


if __name__ == "__main__":
    unittest.main()
