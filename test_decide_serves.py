"""An answer whose order could never start by its `Serves:` line is refused before main holds it (bug 268)."""
import json
import unittest

import ceo_decisions as decisions
from test_serves import LIVE, order
from test_tick import TickCase

FIRST = "orders/001-first.md"


class ServesAnswer(TickCase):
    def setUp(self):
        super().setUp()
        for path, text in {"intents/live.md": LIVE, FIRST: order("First", "Serves: intents/live.md #one finishes")}.items():
            (self.repo / path).parent.mkdir(exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "filed")
        self.base = self.git("rev-parse", "main").strip()

    def judge(self, decision, head, **stall):
        stall = {**dict(slug="001-first", since="initial", last_progress=1, state="failed"), **stall}
        raw = json.dumps(dict(decision=decision, reason="Narrow it.", order=order("Second", head)))
        return decisions.checked(self.repo, self.base, decisions.snapshot(self.repo, self.base), stall, raw, 10)

    def test_a_round_or_revision_that_contradicts_its_first_word_is_refused(self):
        for decision in ("round", "revise"):
            with self.subTest(decision):
                entry, writes = self.judge(decision, "Serves: intents/live.md #one part")
                self.assertEqual((entry["decision"], list(writes)), ("ask", ["decisions.md"]))
                self.assertTrue(entry["reason"].startswith(f"{decisions.REFUSED}: it says `part` where `{FIRST}`"), entry)
                for head in ("Serves: intents/live.md #one finishes", ""):
                    self.assertEqual(self.judge(decision, head)[0]["decision"], decision, head)

    def test_a_filed_line_that_serves_no_step_is_refused(self):
        line = dict(slug="002-second", state="unfiled", path="orders/002-second.md", said="its plan line has no order")
        entry, writes = self.judge("file", "Serves: intents/live.md #gone part", **line)
        self.assertTrue(entry["reason"].startswith(f"{decisions.REFUSED}: it serves `#gone`"), entry)
        self.assertEqual(list(writes), ["decisions.md"])
        self.assertIn("orders/002-second.md", self.judge("file", "Serves: intents/live.md #two part", **line)[1])


if __name__ == "__main__":
    unittest.main()
