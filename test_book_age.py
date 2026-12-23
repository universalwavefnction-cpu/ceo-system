"""The book arrives whole through `tools/fleet.py pull`, carrying its sentence's age on main."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

from test_ceo import hand
from test_tick import TickCase

FLEET = Path(__file__).resolve().parent / "tools/fleet.py"
LIVE = "# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - One step #a\n"


class Travels(TickCase):
    def pull(self):
        home = self.tmp / "ceo"
        home.mkdir(exist_ok=True)
        (home / "fleet.json").write_text(json.dumps({"ceos": [{"name": "repo", "host": "vps", "folder": str(self.repo)}]}))
        done = subprocess.run([sys.executable, "-B", str(FLEET), "pull", "--now", "2026-12-10T12:00:00+00:00"],
                              cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return json.loads((home / "board" / "repo.json").read_text())

    def printed(self):
        done = self.ceo("board", "--name", "repo", "--host", "vps")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def commit(self, path, text, message):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def test_the_book_reaches_the_board_folder_whole_with_the_age_of_its_sentence(self):
        self.commit("intents/live.md", LIVE, "the intent")
        empty = self.pull()["book"]
        self.assertIsNone(empty["age"], "a book with no sentence has an age")
        self.assertEqual(list(empty).index("age"), list(empty).index("says") + 1, "age is not right after says")
        self.assertEqual(self.ceo("say", "The book is filed.").returncode, 0)
        said = json.loads((self.repo / "book.jsonl").read_text().splitlines()[-1])["main"]
        self.assertEqual(self.pull()["book"]["age"], {"commits_since": 0, "merged_since": 0},
                         "the sentence's own record aged it")
        self.commit("notes.md", "one\n", "a plain commit")
        self.git("checkout", "-qb", "order/x")
        self.commit("built.md", "built\n", "the order's work")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Merge order/x", "order/x")
        self.assertEqual(self.ceo(*hand(self, "Try the card")).returncode, 0)  # a book record alone ages nothing
        pulled, printed = self.pull(), self.printed()
        self.assertEqual(pulled["book"], printed["book"], "the book did not arrive as the kernel printed it")
        self.assertEqual(list(pulled["book"]).index("age"), list(pulled["book"]).index("says") + 1)
        self.assertEqual(pulled["book"]["says"]["main"], said)
        self.assertEqual(pulled["book"]["age"], {"commits_since": 2, "merged_since": 1},
                         "the age is not main's commits and merges since the sentence")
        for key in ("ceo", "status", "wave", "maps"):
            self.assertIn(key, pulled, f"the pulled file lost `{key}`")

    def test_a_sentence_whose_commit_git_cannot_find_has_no_age(self):
        self.commit("intents/live.md", LIVE, "the intent")
        self.commit("book.jsonl", json.dumps({"say": "Written by hand.", "at": "2026-12-10T09:00:00+00:00",
                                              "main": "f" * 40}) + "\n", "by hand")
        self.assertEqual(self.printed()["book"]["age"], {"commits_since": None, "merged_since": None})
        self.assertEqual(self.pull()["book"]["age"], {"commits_since": None, "merged_since": None})


if __name__ == "__main__":
    unittest.main()
