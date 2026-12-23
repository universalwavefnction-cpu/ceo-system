"""A host whose runs were swept still reads "built by" strictly: a sweep's receipt is a run record (bug 259, round 2)."""
import json
import time
import unittest

import test_book_count
import test_tick
from test_book_count import MAP, order
from test_sweep import age

REFUSAL = "ceo: refused: #b says it is built by `002`, which has not landed."


class SweptBuiltBy(test_tick.TickCase):
    result, commit_at = test_book_count.BoardCount.result, test_book_count.BoardCount.commit_at  # borrowed, so BoardCount's tests do not run again

    def file_and_build_a(self):
        fresh = int(time.time()) - 3 * 86400
        self.commit_at({
            "intents/count.md": MAP.replace("Step B #b", "Step B built by 002 #b"),
            "orders/001-a.md": order("A", "intents/count.md #a finishes"),
            "orders/002-b.md": order("B", "on top"),
        }, "File the map and its orders", fresh)
        self.git("switch", "-qc", "order/001-a")
        self.commit_at({"built": "A"}, "Build A", fresh)
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Build A (#1)", "order/001-a")
        return self.git("rev-parse", "main")

    def board(self):
        done = self.ceo("board", "--name", "Kernel")
        return done.returncode, done.stderr.strip()

    def test_a_merged_run_swept_to_its_receipt_still_refuses_a_mark_on_an_order_yet_to_land(self):
        main = self.file_and_build_a()
        self.git("remote", "add", "origin", ".")
        self.git("fetch", "-q", "origin")
        self.result("001-a", order="orders/001-a.md", state="done", merged=main, cleared=True)
        age(self.run_dir("001-a"))
        self.assertEqual(self.board(), (2, REFUSAL))
        swept = self.ceo("sweep")
        self.assertEqual(swept.returncode, 0, swept.stderr)
        self.assertFalse(self.run_dir("001-a").exists())
        self.assertEqual(json.loads((self.repo / ".ceo/swept/001-a").read_text())["merged"], main)
        self.assertEqual(self.board(), (2, REFUSAL))

    def test_only_a_failed_try_s_tombstone_still_refuses_and_no_record_at_all_reads_leniently(self):
        self.file_and_build_a()
        self.assertEqual(self.board()[0], 0)  # a clone with no run record cannot tell a landing
        (self.repo / ".ceo/swept").mkdir(parents=True, exist_ok=True)
        (self.repo / ".ceo/swept/002-b").write_text(json.dumps({"merged": None, "failed": True}))
        self.assertEqual(self.board(), (2, REFUSAL))


if __name__ == "__main__":
    unittest.main()
