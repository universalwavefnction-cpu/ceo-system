"""Shared records are saved under a lock: two writer processes, released at once, each save 200 changes into one
result.json through note() or edit_record(), and the record keeps all 400 and what it held before. The lock lives
directly in .ceo/, never in the run's folder (run_recorded() counts it) nor in .ceo/locks/ (agents() lists it)."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_door
from ceo_base import edit_record, read_json, write_json

KERNEL = Path(__file__).resolve().parent
WRITER = """
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ceo_base
repo, who, how = Path(sys.argv[2]), sys.argv[3], sys.argv[4]
path = repo / ".ceo" / "runs" / "001-shared" / "result.json"
(repo / f"ready-{who}").touch()
while not (repo / "go").exists():
    time.sleep(0.001)
for i in range(200):
    key = f"{who}{i:03d}"
    if how == "note":
        ceo_base.note(repo, "001-shared", **{key: i})
    else:
        ceo_base.edit_record(path, lambda record, key=key, i=i: {**record, key: i})
"""

class SharedRecords(unittest.TestCase):
    def race(self, a, b):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        repo = Path(scratch.name)
        run = repo / ".ceo" / "runs" / "001-shared"
        run.mkdir(parents=True)
        (run / "result.json").write_text('{"state": "done", "head": "0123456"}\n', encoding="utf-8")
        writers = [subprocess.Popen([sys.executable, "-B", "-c", WRITER, str(KERNEL), str(repo), who, how])
                   for who, how in (("a", a), ("b", b))]
        for _ in range(600):
            if (repo / "ready-a").exists() and (repo / "ready-b").exists():
                break
            time.sleep(0.1)
        (repo / "go").touch()
        self.assertEqual([one.wait(120) for one in writers], [0, 0])
        found = json.loads((run / "result.json").read_text(encoding="utf-8"))
        lost = [f"{who}{i:03d}" for who in "ab" for i in range(200) if f"{who}{i:03d}" not in found]
        self.assertEqual(lost, [], f"{a} against {b}: {len(lost)} of 400 changes lost")
        self.assertEqual((found["state"], found["head"]), ("done", "0123456"))
        self.assertEqual(sorted(path.name for path in run.iterdir()), ["result.json"])
        self.assertFalse((repo / ".ceo" / "locks").exists())

    def test_note_against_note(self):
        self.race("note", "note")

    def test_note_against_a_whole_edit(self):
        self.race("note", "edit")
        self.race("edit", "note")

    def test_the_night_keeps_the_ticks_shown(self):
        """A night's record saved by night recovery keeps the shown the tick saved since the night read it, and
        drops or sets shown only when the night itself says so (filed, or a new notice)."""
        sys.path.insert(0, str(KERNEL))
        from ceo_base import edit_record, read_json, write_json
        from ceo_findings import save
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        at = Path(scratch.name) / ".ceo" / "night" / "2000-01-01" / "result.json"
        at.parent.mkdir(parents=True)
        write_json(at, {"date": "2000-01-01", "pushed": False})
        record = read_json(at)
        edit_record(at, lambda old: {**old, "shown": "the push failed"})  # the tick, meanwhile
        save(at, {**record, "pushed": True})
        self.assertEqual(read_json(at), {"date": "2000-01-01", "pushed": True, "shown": "the push failed"})
        save(at, {**record, "unfiled": "why", "shown": False}, shown=True)
        self.assertEqual(read_json(at)["shown"], False)
        save(at, {**record, "filed": True}, shown=True)
        self.assertNotIn("shown", read_json(at))

class MergeAttention(unittest.TestCase):
    def failed_attempt(self, initial=True, newer=False):
        with tempfile.TemporaryDirectory() as folder:
            repo, slug = Path(folder), "001-shared"
            path = repo / ".ceo" / "runs" / slug / "result.json"
            path.parent.mkdir(parents=True)
            attempt = dict(state="done", order=f"orders/{slug}.md", head="reviewed", pr=1)
            decision = dict(decision="old", head="reviewed", time="earlier")
            if initial:
                attempt["ceo_merge"] = decision
            current = {**attempt, "concurrent_note": "keep this later write"}
            if newer:
                current["ceo_merge"] = {**decision, "decision": "new", "time": "later"}
            write_json(path, current)
            why = "its join conflicted with main"
            self.assertEqual(ceo_door.attention(repo, slug, attempt, why, ["proof"]), 1)
            saved = read_json(path)
            self.assertEqual({key: value for key, value in saved.items() if key != "ceo_merge"},
                             {**{key: value for key, value in current.items() if key != "ceo_merge"},
                              "attention": why, "conflicts": ["proof"]})
            if newer:
                self.assertEqual(saved["ceo_merge"], current["ceo_merge"])
                self.assertTrue(ceo_door.ceo_merge_pending(saved))
            else:
                self.assertTrue(saved["ceo_merge"]["tried"])
                self.assertEqual(saved["ceo_merge"], {**decision, "tried": saved["ceo_merge"]["tried"], "outcome": why})
                self.assertFalse(ceo_door.ceo_merge_pending(saved))

    def test_a_failed_ordinary_attempt_keeps_a_new_merge_decision_pending(self):
        self.failed_attempt(initial=False, newer=True)

    def test_a_failed_ceo_attempt_keeps_a_new_merge_decision_pending(self):
        self.failed_attempt(newer=True)

    def test_the_attempted_decision_is_marked_tried_when_unchanged(self):
        self.failed_attempt()

class ReviewPost(unittest.TestCase):
    def finished_post(self, changes=None):
        with tempfile.TemporaryDirectory() as folder:
            repo, slug = Path(folder), "001-shared"
            path = repo / ".ceo" / "runs" / slug / "review.json"
            path.parent.mkdir(parents=True)
            locks = repo / ".ceo" / "locks"
            locks.mkdir()
            write_json(locks / f"{slug}.json", {"done_when": "true"})
            older = dict(commit="reviewed", verdict="blocked", posted=None, summary="Older review")
            write_json(path, older)
            age = path.stat().st_mtime_ns - 10_000_000_000
            os.utime(path, ns=(age, age))
            newer = {**older, **changes} if changes is not None else None
            expected_age = age if newer is None else age + 5_000_000_000

            def post(repo, result, review, **kwargs):
                if newer is not None:
                    edit_record(path, lambda _: newer)
                    os.utime(path, ns=(expected_age, expected_age))
                review["posted"] = "request-changes"
                return ""

            result = dict(head="reviewed", order=f"orders/{slug}.md", pr=1)
            lock = ceo_door.claim(locks / "door.lock")
            try:
                with patch.object(ceo_door, "order_active", return_value=True), \
                     patch.object(ceo_door, "origin", return_value=(str(repo), str(repo))), \
                     patch.object(ceo_door, "post", side_effect=post), \
                     patch.object(ceo_door, "clone", return_value="fixture stops before cloning") as clone:
                    self.assertEqual(ceo_door.merge(repo, slug, result, lock, 10), 2)
            finally:
                os.close(lock)
            self.assertEqual(read_json(path), newer if newer is not None else {**older, "posted": "request-changes"})
            self.assertEqual(path.stat().st_mtime_ns, expected_age)
            self.assertEqual(clone.call_count, int(newer is None))

    def test_a_finished_post_keeps_a_newer_review_and_its_age(self):
        for changes in (dict(verdict="survives", posted="approve"), dict(verdict="survives"),
                        dict(summary="Another blocked review")):
            with self.subTest(changes=changes):
                self.finished_post(changes)

    def test_an_uncontended_post_saves_its_result_and_keeps_its_age(self):
        self.finished_post()

if __name__ == "__main__":
    unittest.main()
