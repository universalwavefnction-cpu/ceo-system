"""An accepted piece the merge door would take or carries is no stall while the door is at work or has just moved (bug 270)."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_activity
import ceo_door
import ceo_status as status
from test_stalls import put


class AtTheDoor(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo, self.old = Path(scratch.name), time.time() - 7200
        put(self.repo / "ceo.toml", "stall_minutes = 10\n", self.old)
        for slug in ("001-listed", "002-held"):
            put(self.repo / "orders" / f"{slug}.md", "# Accepted work\n", self.old)
            put(self.repo / ".ceo/runs" / slug / "review.json", '{"verdict": "survives"}', self.old)
        runs = patch.object(ceo_door, "door_runs", return_value=[("001-listed", {}), ("009-unfiled", {})])
        runs.start()
        self.addCleanup(runs.stop)

    def stalls(self):
        rows = status.stall_snapshot(self.repo, {"001-listed": self.old, "002-held": self.old})
        return [slug for slug, row in sorted(rows.items()) if status.stalled(row, time.time(), 10)]

    def moved(self, minutes):
        put(self.repo / ".ceo/runs/000-lead/door.log", "door: riders\n", time.time() - minutes * 60)

    def test_no_door_at_work_or_moved_leaves_the_alarm(self):
        self.assertEqual(self.stalls(), ["001-listed", "002-held"])
        self.moved(11)
        self.assertEqual(self.stalls(), ["001-listed", "002-held"])

    def test_a_door_at_work_holds_the_alarm_of_the_pieces_it_lists_alone(self):
        self.moved(11)  # a long silent check
        lock = status.claim(self.repo / ".ceo/locks/door.lock")
        self.addCleanup(os.close, lock)
        self.assertEqual(self.stalls(), ["002-held"])

    def test_a_door_that_moved_within_stall_minutes_holds_it_too(self):
        self.moved(9)
        self.assertEqual(self.stalls(), ["002-held"])

    def test_a_stop_decidable_now_stays_one(self):
        self.moved(1)
        rows = {"001-listed": {"alive": False, "decidable": True}}
        self.assertFalse(ceo_activity.at_door(self.repo, rows)["001-listed"]["alive"])


if __name__ == "__main__":
    unittest.main()
