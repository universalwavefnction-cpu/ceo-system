"""Work the tick cannot start keeps a clock: a round past round_cap and a refused plan's line arm their readiness, so the
decider is woken (a capped round at once); a step stuck on its record keeps its intent open for the idle wake."""
import os
import time
import unittest
from unittest.mock import patch

import board
import ceo
import ceo_status
import test_exits_moved
from test_ceo import order_text
from test_tick import TickCase


class CannotStart(TickCase):
    def setUp(self):
        super().setUp()
        path = self.repo / "ceo.toml"
        path.write_text('stall_minutes = 0\nceo = ""\n' + path.read_text())  # no decider runs: its stop is what is looked at

    def file(self, files, message):
        for name, text in files.items():
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def test_a_round_past_round_cap_is_the_deciders_at_once(self):
        self.file({"orders/001-over-cap.md": "ROUND: 4\n" + order_text("test -f built")}, "a capped round")
        self.idle_tick()
        ready = ceo.read_json(self.repo / ".ceo" / "ready" / "001-over-cap.json")
        self.assertIn("exceeds `round_cap` 3", ready.get("reason", ""), ready)
        stall = ceo.read_json(self.repo / ".ceo" / "stalls" / "001-over-cap.json")
        self.assertEqual(stall.get("slug"), "001-over-cap", "the capped round was not handed to the decider")

    def test_a_refused_plans_line_gets_a_clock(self):
        self.file({"orders/002-first.md": order_text("test -f built"), "orders/003-second.md": order_text("test -f built"),
                   "plans/p.md": "# P\n- orders/002-first.md after 003 — first\n- orders/003-second.md after 002 — second\n"},
                  "a plan that cannot be read: its lines wait on each other")
        self.idle_tick()
        self.idle_tick()
        for slug in ("002-first", "003-second"):
            with self.subTest(slug=slug):
                ready = ceo.read_json(self.repo / ".ceo" / "ready" / f"{slug}.json")
                self.assertTrue(str(ready.get("reason")).startswith("`plans/p.md`: "), ready)
                self.assertTrue((self.repo / ".ceo" / "stalls" / f"{slug}.json").exists(), f"{slug} has no stop")
        self.assertFalse((self.repo / ".ceo" / "runs").exists(), "an order of a refused plan started")


class IdleRecord(TickCase):  # Moved's helpers borrowed, its module imported: else its tests would run again here
    file, land, show, book, pass_trial, sample = (getattr(test_exits_moved.Moved, name) for name in
                                                  ("file", "land", "show", "book", "pass_trial", "sample"))

    def test_a_step_stuck_on_its_record_keeps_its_intent_for_the_idle_wake(self):
        self.sample(days=2)
        marker = self.repo / ".ceo" / "landed-by-hand" / "001-work"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("landed by hand\n")
        with patch.dict(os.environ, self.env):
            step = self.book()["book"]["intents"][0]["steps"][0]
            self.assertEqual((step["state"], step.get("why")), ("stuck", "record"))
            main, _, intents, home = ceo_status.open_intents(self.repo)
            self.assertEqual(board.unfinished(self.repo, main, home, intents), [test_exits_moved.INTENT])
            spell = ceo_status.idle_spell(self.repo, {}, time.time() + 86400)
        self.assertEqual((spell or {}).get("intents"), [test_exits_moved.INTENT], "no idle wake reaches the decider")


if __name__ == "__main__":
    unittest.main()
