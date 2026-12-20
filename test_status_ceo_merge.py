"""The status's running count while the door checks a merge the CEO approved over a failed review: the order
counts as running, whatever check the door holds it in, as `needs attention` it is not while the door works on it."""
import json
import shlex
import unittest

import test_door_ceo_merge
from ceo import held
from test_door import DoorCase


class CeoMergeRunning(DoorCase):
    scene, decided = test_door_ceo_merge.CeoMerge.scene, test_door_ceo_merge.CeoMerge.decided

    def test_the_ceos_merge_held_in_its_done_when_on_the_joined_commit_counts_running(self):
        slug, gating = "902-merged", self.tmp / "gating"
        # moved.txt lands on main after the run and its review: only the door's joined commit has it, and waits there.
        wait = f"touch {shlex.quote(str(gating))}; while test ! -e {shlex.quote(str(self.release))}; do sleep .05; done"
        self.scene(slug, f"test -f {slug}.txt && {{ test ! -e moved.txt || {{ {wait}; }}; }}")
        self.assertEqual(self.read(slug, "review.json")["verdict"], "fails")
        try:
            self.tick_while(gating.exists, "the door checks the CEO-approved order's done-when")
            self.assertEqual([entry["decision"] for entry in self.decided()], ["merge"])
            status = json.loads(self.ceo("status", "--json").stdout)
            plain = self.ceo("status")
        finally:
            self.release.touch()
            lock = self.repo / ".ceo" / "locks" / "door.lock"
            self.wait_for(lambda: self.settled(slug) and not held(lock), "the CEO-approved order landed and the door exited", timeout=60)
        self.assertEqual([(a["slug"], a["role"], a["phase"]) for a in status["agents"]], [(slug, "door", "done-when")])
        row = next(row for row in status["rows"] if row["slug"] == slug)
        self.assertEqual((row["state"], row["detail"]), ("in progress", "it is being merged"))
        self.assertEqual(plain.stdout.splitlines()[0], "repo · 1 running")
        self.assertTrue(self.read(slug).get("merged"), self.read(slug))


if __name__ == "__main__":
    unittest.main()
