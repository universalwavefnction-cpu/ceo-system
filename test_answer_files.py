"""A file a model wrote, REVIEW.json or NIGHT.json, is read by read_answer: one nested past the parser's depth, a
link out of the model's copy or a FIFO is refused as unreadable, never raising, read through or waiting."""
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

import ceo_base
import ceo_review

GOOD = {"summary": "checked the work", "findings": []}
OUTSIDE = {"summary": "read outside the copy", "findings": []}


class AnswerFiles(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        self.outside = self.work / "outside.json"
        self.outside.write_text(json.dumps(OUTSIDE))
        self.log = open(self.work / "log", "wb+")
        self.addCleanup(self.log.close)
        self.lock = os.open(self.work / "lock", os.O_CREAT | os.O_RDWR)
        self.addCleanup(os.close, self.lock)

    def answer(self, name, kind):
        (copy := self.work / name / "copy").mkdir(parents=True)
        path = copy / "REVIEW.json"
        if kind == "deep":
            path.write_text('{"summary": ' + "[" * 100000 + "]" * 100000 + "}")
        elif kind == "link":
            path.symlink_to(self.outside)
        elif kind == "fifo":
            os.mkfifo(path)
        else:
            path.write_text(json.dumps(GOOD))
        return copy, path

    def timed(self, call, path):
        """call's return in a thread given 10 s; a reader hung on a FIFO is let go before the test fails."""
        got = []
        (thread := threading.Thread(target=lambda: got.append(call()), daemon=True)).start()
        thread.join(10)
        if thread.is_alive():
            os.close(os.open(path, os.O_WRONLY | os.O_NONBLOCK))
            thread.join(10)
            self.fail(f"reading {path} waited past 10 s")
        self.assertTrue(got, f"reading {path} raised")
        return got[0]

    def judged(self, kind):
        copy, path = self.answer(f"judge-{kind}", kind)
        review = {"commit": "0" * 40, "findings": [], "survivors": []}
        why = self.timed(lambda: ceo_review.judge(review, self.work, copy, self.log, self.lock, 60), path)
        self.assertFalse(copy.exists(), "the reviewer's copy is discarded")
        _, path = self.answer(f"reader-{kind}", kind)
        return why, review, self.timed(lambda: ceo_base.read_answer(path), path)

    def assert_unreadable(self, kind):
        why, review, read = self.judged(kind)
        self.assertEqual(why, ceo_review.UNREADABLE_REVIEW)
        self.assertNotIn("summary", review)
        self.assertEqual(read, {})

    def test_an_answer_nested_past_the_parsers_depth_is_unreadable(self):
        self.assert_unreadable("deep")

    def test_an_answer_linked_out_of_the_copy_is_unreadable_and_not_read_through(self):
        self.assert_unreadable("link")

    def test_a_fifo_answer_is_unreadable_at_once(self):
        self.assert_unreadable("fifo")

    def test_a_well_formed_answer_is_read_as_before(self):
        why, review, read = self.judged("good")
        self.assertEqual((why, review["summary"], review["verdict"]), ("", GOOD["summary"], "survives"))
        self.assertEqual(read, GOOD)

    def test_a_folder_a_missing_file_bad_bytes_and_no_object_read_as_nothing(self):
        (folder := self.work / "folder").mkdir()
        (bad := self.work / "bad").write_bytes(b'{"summary": "\xff"}')
        (listed := self.work / "list").write_text("[1, 2]")
        (dangling := self.work / "dangling").symlink_to(self.work / "nowhere")
        for path in (folder, self.work / "missing", bad, listed, dangling):
            self.assertEqual(ceo_base.read_answer(path), {}, path.name)

    def test_each_refused_answer_closes_its_descriptor(self):
        (folder := self.work / "folder").mkdir()
        os.mkfifo(fifo := self.work / "fifo")
        (good := self.work / "good").write_text(json.dumps(GOOD))
        for path in (folder, fifo, good):
            free = os.open(os.devnull, os.O_RDONLY)  # the lowest free number: the next open takes it
            os.close(free)
            ceo_base.read_answer(path)
            with self.assertRaises(OSError, msg=f"read_answer left {path.name}'s descriptor open"):
                os.close(free)


if __name__ == "__main__":
    unittest.main()
