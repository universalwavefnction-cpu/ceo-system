"""Bug 234: the tick reads decisions.md on every pass, and a line it skips is logged once, not on every pass,
and a line that moved or changed is logged anew. Real files and git; no model is asked."""
import os
import unittest
from unittest.mock import patch

import ceo_decisions as decisions
import test_tick


class JournalOnce(test_tick.TickCase):
    def passes(self, text, count=2):
        (self.repo / ".ceo").mkdir(exist_ok=True)
        (self.repo / "decisions.md").write_text(text)
        self.git("add", "decisions.md")
        self.git("commit", "-qm", "journal")
        with patch.dict(os.environ, self.env):
            for _ in range(count):
                children = {}
                decisions.dispatch(self.repo, 20, children)
                for proc in children.values():
                    proc.wait(timeout=30)
        return (self.repo / ".ceo/tick.log").read_text()

    def test_prose_and_broken_records_are_logged_once_across_passes(self):
        log = self.passes("# Decisions\n- Visitors find the hours.\n- {broken\n- []\n", 3)
        for number in (2, 3, 4):
            self.assertEqual(log.count(f"decisions.md:{number}: skipped decision"), 1, log)

    def test_a_changed_line_is_logged_again(self):
        self.passes("# Decisions\n- Keep the address visible.\n")
        log = self.passes("# Decisions\n- Open on Sundays too.\n- Keep the address visible.\n")
        self.assertEqual(log.count("decisions.md:2: skipped decision"), 2, log)
        self.assertEqual(log.count("decisions.md:3: skipped decision"), 1, log)

if __name__ == "__main__":
    unittest.main()
