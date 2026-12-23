"""A revision is sized by what it adds past the head the review of the order it Revises read (bug 238)."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_judged
import ceo_review

ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_COUNT": "2",
       "GIT_CONFIG_KEY_0": "gc.auto", "GIT_CONFIG_VALUE_0": "0",
       "GIT_CONFIG_KEY_1": "maintenance.auto", "GIT_CONFIG_VALUE_1": "false",
       "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
       "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}


def code(stem, count):
    return "".join(f"{stem}_{i} = {i}\n" for i in range(count))


def order(header):
    return f"# A revision\nORDER: 911\nROUND: 1\n{header}\n\n## Goal\nThe owner wants it.\n".encode()


class Revises(unittest.TestCase):
    def setUp(self):
        environ = patch.dict(os.environ, ENV)
        environ.start()
        self.addCleanup(environ.stop)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name)
        self.git("init", "-q", "-b", "main", "--template=")
        self.commit({"start.py": code("start", 5)})
        self.git("checkout", "-qb", "round-3")
        self.head = self.commit({"reviewed.py": code("reviewed", 400)})
        self.git("checkout", "-q", "main")
        self.commit({"upstream.py": code("upstream", 50)})
        self.git("checkout", "-qb", "revision")
        self.git("merge", "-q", "--no-edit", self.head)
        self.held = self.commit({"fix.py": code("fix", 20)})

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            (self.repo / name).write_text(text)
        self.git("add", *files)
        self.git("commit", "-qm", "work")
        return self.git("rev-parse", "HEAD")

    def reviewed(self, name, verdict, commit=None):
        (self.repo / ".ceo" / "runs" / name).mkdir(parents=True)
        (self.repo / ".ceo" / "runs" / name / "review.json").write_text(json.dumps(
            {"order": f"orders/{name}.md", "commit": commit or self.head, "verdict": verdict, "findings": []}))

    def size(self, commit, raw):
        return ceo_review.oversized({"commit": commit}, raw, self.repo, None)

    def test_a_revision_counts_only_what_it_adds_past_the_head_its_revised_order_was_reviewed_at(self):
        self.reviewed("877-round-3", "fails")
        raw = order("Revises: orders/877-round-3.md")
        self.assertEqual(ceo_judged.reviewed_head(self.repo, raw, self.held), self.head)
        self.assertEqual(ceo_review.earlier_head(self.repo, raw, self.held), self.head)
        self.assertEqual(self.size(self.held, raw), "")
        grown = self.commit({"fix.py": code("fix", 301)})
        self.assertEqual(self.size(grown, raw), "adds 301 lines: split it")

    def test_a_revision_whose_revised_review_read_nothing_or_whose_head_it_lacks_is_counted_as_before(self):
        self.reviewed("879-round-3", "blocked")
        for name in ("879-round-3", "880-round-3"):
            raw = order(f"Revises: orders/{name}.md")
            self.assertIsNone(ceo_judged.reviewed_head(self.repo, raw, self.held))
            self.assertEqual(self.size(self.held, raw), "adds 420 lines: split it")
        self.git("checkout", "-qb", "fresh", "main")
        fresh = self.commit({"reviewed.py": code("reviewed", 400), "fix.py": code("fix", 20)})
        self.reviewed("877-round-3", "survives")
        raw = order("Revises: orders/877-round-3.md")
        self.assertIsNone(ceo_judged.reviewed_head(self.repo, raw, fresh))
        self.assertEqual(self.size(fresh, raw), "adds 420 lines: split it")

    def test_a_revises_line_below_the_header_is_not_read(self):
        self.reviewed("877-round-3", "fails")
        raw = b"# A first run\n\n## Goal\nRevises: orders/877-round-3.md\n"
        self.assertIsNone(ceo_judged.reviewed_head(self.repo, raw, self.held))
        self.assertEqual(self.size(self.held, raw), "adds 420 lines: split it")


if __name__ == "__main__":
    unittest.main()
