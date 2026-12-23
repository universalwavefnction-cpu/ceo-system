"""`ceo.py say` refuses a flag, a leading dash, or a scrap under 10 characters and writes nothing, while recording a sentence and a need."""
import unittest
from test_ceo import hand
from test_tick import TickCase

LIVE = "# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - The first step #a\n"


class Say(TickCase):
    def test_say_refuses_a_flag_or_a_scrap_and_keeps_a_sentence(self):
        (self.repo / "intents").mkdir()
        (self.repo / "intents/live.md").write_text(LIVE)
        self.git("add", "-A")
        self.git("commit", "-qm", "filed")
        base = self.git("rev-parse", "HEAD")
        for words in (("--help",), ("-h",), ("- the first step is built",), ("  - the first step is built",), ("Built.",), ("  short  ",), ("123456789",)):
            done = self.ceo("say", *words)
            self.assertEqual(done.returncode, 2, f"{words} was recorded: {done.stdout}{done.stderr}")
            self.assertIn("a sentence is at least 10 characters and never starts with a dash", done.stderr)
        self.assertEqual(self.git("rev-parse", "main"), base, "a refused sentence wrote something")
        for args in (("say", "The first step is built; the door is next."), hand(self, "-try the card")):
            done = self.ceo(*args)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git("rev-list", "--count", f"{base}..main"), "2", "a sentence or a need was not recorded")


if __name__ == "__main__":
    unittest.main()
