"""A red main parks the piece: a done-when red only because main's tip fails the same tests itself counts no door failure,
files one repair per failing command, and the door lands the piece once main passes it; a red of the piece's own counts
as before. Real Git, the door's clones and unittest in scratch projects; only the models and GitHub are stand-ins."""
import os
import sys
import unittest
from unittest.mock import patch

import ceo
import ceo_refusal
from test_ceo import order_text
from test_door import STUB, DoorCase

STUB += r'''
elif mode == "sick":  # a worker whose own new test fails once joined with what main adds later
    open(os.path.basename(os.getcwd()) + ".txt", "w").write("built\n")
    open("test_clock.py", "a").write("\n    def test_alone(self):\n        import os\n"
                                     "        self.assertFalse(os.path.exists('late.txt'), 'the piece breaks with main')\n")
    subprocess.run(["git", "add", "-A"], check=True)
    subprocess.run(["git", "commit", "-qm", "sick"], check=True)
'''
CLOCK = ("import unittest\nfrom clock_state import healthy\n\nclass Clock(unittest.TestCase):\n"
         "    def test_clock(self):\n        self.assertTrue(healthy, 'main is red here')\n")


class RedMain(DoorCase):
    def setUp(self):
        super().setUp()
        self.stub.write_text(STUB)
        (self.repo / "clock_state.py").write_text("healthy = True\n")
        (self.repo / "test_clock.py").write_text(CLOCK)
        self.commit_all("main's test_clock, green for now")

    def piece(self, slug, worker="own"):
        self.commit_order(f"{slug}.md", order_text(f"set -e\ntest -f {slug}.txt\npython3 -B -m unittest test_clock"))
        ran = self.ceo("run", f"orders/{slug}.md", "--worker", self.model(worker))
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertEqual(self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean")).returncode, 0)

    def clock(self, healthy, message, other=""):
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / "clock_state.py").write_text(f"healthy = {healthy}\n{other}")
        self.commit_all(message)

    def bugs(self):
        return sorted(p for p in self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main", "bugs/").split()
                      if p.endswith(".md"))

    def probes(self, slug):
        log = self.run_dir(slug) / "door-main.log"
        return log.read_text().count("door: python3 -B -m unittest test_clock on main") if log.exists() else 0

    def test_a_red_main_parks_the_piece_and_it_lands_once_main_is_green(self):
        slug = "074-parked"
        self.piece(slug)
        self.clock(False, "another merge turns main's own test_clock red")
        for _ in range(3):
            self.door()
        result, review = self.read(slug), self.read(slug, "review.json")
        self.assertFalse(result.get("door_failures"), "main's own red was counted against the piece")
        self.assertEqual(review["verdict"], "survives")
        self.assertFalse(result.get("merged"), "the piece merged onto a red main")
        self.assertFalse(self.on_origin("main:orders/074-round-2.md"), "a fix round was filed on main's fault")
        red = result["red_main"]
        self.assertEqual((red["command"], red["bug"]), ("python3 -B -m unittest test_clock", 1))
        self.assertEqual(self.bugs(), ["bugs/1.md"])
        self.assertIn("test_clock", self.git("--git-dir", str(self.origin), "show", "main:bugs/1.md"))
        self.assertEqual(self.probes(slug), 1, "the door probed or ran again into a main that did not move")
        self.clock(False, "a change elsewhere, main still red", "other = 1\n")
        self.door()
        self.assertEqual(self.probes(slug), 2, "a main moved by code was not probed once")
        self.assertFalse(self.read(slug).get("merged"))
        self.assertFalse(self.read(slug).get("door_failures"))
        self.assertEqual(self.read(slug)["red_main"]["base"], self.main(), "the probed tip was not kept")
        self.clock(True, "the repair: main is green again")
        self.door()
        result = self.read(slug)
        self.assertTrue(result.get("merged"), result)
        self.assertTrue(result["red_main"].get("spent"), "the parked piece was not taken once")

    def test_a_piece_the_ceo_merges_waits_on_a_red_main_with_its_yes_and_lands_once_main_is_green(self):
        slug = "074-cleared"
        self.piece(slug)
        yes = {"decision": "d1", "head": self.read(slug)["head"], "time": ceo.now()}
        ceo.note(self.repo, slug, ceo_merge=yes)
        self.clock(False, "main's own test_clock red")
        for _ in range(2):
            self.door()
        result = self.read(slug)
        self.assertEqual((result["red_main"]["bug"], result["ceo_merge"]), (1, yes), "main's red spent the CEO's yes")
        self.assertFalse(any(result.get(key) for key in ("attention", "door_refusal", "door_failures", "merged")), result)
        self.assertEqual((self.bugs(), self.probes(slug)), (["bugs/1.md"], 1))
        self.clock(True, "the repair: main is green again")
        self.door()
        self.assertTrue(self.read(slug).get("merged"), self.read(slug))

    def test_a_closed_bug_takes_the_piece_again(self):
        slug = "074-parked"
        self.piece(slug)
        self.clock(False, "main's own test_clock red")
        self.door()
        self.git("pull", "-q", "--ff-only", "origin", "main")
        bug = self.repo / "bugs" / "1.md"
        bug.write_text(bug.read_text() + "\n## Closed\nFixed elsewhere.\n")
        (self.repo / "clock_state.py").write_text("healthy = True\n")
        self.commit_all("the repair and its bug closed together")
        self.door()
        self.assertTrue(self.read(slug).get("merged"))

    def test_a_red_of_the_pieces_own_is_retried_and_fails_as_before(self):
        slug = "075-sick"
        self.piece(slug, "sick")
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / "late.txt").write_text("late\n")
        self.commit_all("main moves on, green alone")  # joined, the piece's own new test fails
        self.door()
        result = self.read(slug)
        self.assertEqual(len(result.get("door_failures", ())), 1, result)
        self.assertNotIn("red_main", result)
        self.door()
        review = self.read(slug, "review.json")
        self.assertEqual(review["verdict"], "fails")
        self.assertIn("its done-when block", review["door"])
        self.assertEqual(self.bugs(), [], "a bug was filed for a red of the piece's own")

    def test_a_second_piece_red_on_the_same_command_joins_its_bug(self):
        for slug in ("074-first", "076-second"):
            self.piece(slug)
        self.clock(False, "main's own test_clock red")
        for _ in range(3):
            self.door()
        first, second = self.read("074-first"), self.read("076-second")
        self.assertEqual((first["red_main"]["bug"], second["red_main"]["bug"]), (1, 1))
        self.assertEqual(self.bugs(), ["bugs/1.md"], "a second bug was filed for the same command")
        self.assertFalse(first.get("door_failures") or second.get("door_failures"))
        self.assertEqual(len([p for p in self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main", "orders/").split()
                              if "-bug-1-" in p]), 1, "a second repair order was filed")

    def test_a_red_mains_repair_starts_ahead_of_every_other_order(self):
        runs = self.repo / ".ceo" / "runs" / "074-parked"
        runs.mkdir(parents=True)
        ceo.write_json(runs / "result.json", {"order": "orders/074-parked.md", "red_main": {"command": "c", "bug": 3}})
        (self.repo / "orders" / "080-bug-3-reproduce.md").write_text(order_text("true"))
        (self.repo / "orders" / "081-other.md").write_text(order_text("true"))
        with patch.dict(os.environ, self.env):
            self.assertEqual(ceo_refusal.ahead(self.repo, "081-other"), "main is red, and its repair 080-bug-3-reproduce starts first")
            self.assertEqual(ceo_refusal.ahead(self.repo, "080-bug-3-reproduce"), "")
            ready = self.repo / ".ceo" / "ready"
            ready.mkdir()
            ceo.write_json(ready / "080-bug-3-reproduce.json", {"since": "x", "reason": "its order is written wrong: no test"})
            self.assertEqual(ceo_refusal.ahead(self.repo, "081-other"), "", "a repair held by its own refusal held every start")
            ceo.write_json(ready / "080-bug-3-reproduce.json", {"since": "x", "reason": "below the disk floor: 1 GB"})
            self.assertTrue(ceo_refusal.ahead(self.repo, "081-other"), "a repair waiting for room let another start first")
            ceo.write_json(runs / "result.json", {"order": "orders/074-parked.md", "red_main": {"command": "c", "bug": 3, "spent": "t"}})
            self.assertEqual(ceo_refusal.ahead(self.repo, "081-other"), "", "a spent red main still held starts")

    def two_modules(self, slug):
        """A piece whose done-when runs test_clock and test_second, both red on main: parked on both."""
        (self.repo / "second_state.py").write_text("healthy = True\n")
        (self.repo / "test_second.py").write_text(CLOCK.replace("clock_state", "second_state"))
        self.commit_all("Two green tests")
        self.reviewed(slug, done_when=f"set -e\ntest -f {slug}.txt\npython3 -B -m unittest -q test_clock test_second")
        (self.repo / "clock_state.py").write_text("healthy = False\n")
        (self.repo / "second_state.py").write_text("healthy = False\n")
        self.commit_all("Main breaks both tests")
        self.door()
        self.assertTrue(self.read(slug)["red_main"]["command"].endswith("test_clock test_second"))

    def test_the_last_module_still_red_keeps_the_piece_parked_until_every_one_passes(self):
        slug = "074-partial"
        self.two_modules(slug)
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / "second_state.py").write_text("healthy = True\n")
        self.commit_all("Repair test_second while test_clock still fails")  # the other module than the finding's
        for _ in range(2):
            self.door()
        result = self.read(slug)
        self.assertFalse(result.get("door_failures") or result.get("merged"), result)
        self.assertEqual(self.read(slug, "review.json")["verdict"], "survives")
        self.assertEqual(result["red_main"]["base"], self.main(), "the still-red tip was not kept as its base")
        self.clock(True, "Repair test_clock: main passes both")
        self.door()
        self.assertTrue(self.read(slug).get("merged"), self.read(slug))

    def test_a_record_only_move_is_probed_once_and_a_still_red_piece_stays_parked(self):
        slug = "074-records"
        self.piece(slug)
        self.clock(False, "Main is red")
        self.door()
        self.assertEqual(self.probes(slug), 1)
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "work.md").write_text("# Work\nat once 1\n")
        self.commit_all("A plan filed: records alone move main")
        for _ in range(2):
            self.door()
        result = self.read(slug)
        self.assertEqual(self.probes(slug), 2, "a move of records alone was not probed exactly once")
        self.assertEqual(result["red_main"]["base"], self.main())
        self.assertFalse(result.get("door_failures") or result.get("merged"), result)

    def test_a_standalone_door_fetches_main_moved_elsewhere_and_probes_it(self):
        slug = "074-elsewhere"
        self.piece(slug)
        self.clock(False, "Main is red")
        self.door()
        other = self.tmp / "other-checkout"
        self.git("clone", "-q", str(self.origin), str(other))
        (other / "notes.txt").write_text("still red\n")
        self.git("-C", str(other), "add", "notes.txt")
        self.git("-C", str(other), "commit", "-qm", "Main moves elsewhere, still red")
        self.git("-C", str(other), "push", "-q", "origin", "main")
        self.door()
        result = self.read(slug)
        self.assertEqual(self.git("rev-parse", "refs/remotes/origin/main"), self.main(), "the door did not fetch main")
        self.assertEqual((self.probes(slug), result["red_main"]["base"]), (2, self.main()), "main as moved elsewhere was not probed")
        self.assertFalse(result.get("door_failures") or result.get("merged"), result)

    def reproduced(self):
        """Bug 1's reproduce order, built and approved: its run commits bugs/1/repro.sh, red on main's test_clock."""
        self.git("pull", "-q", "--ff-only", "origin", "main")
        order, = (self.repo / "orders").glob("*-bug-1-reproduce.md")
        worker = self.tmp / "reproduce.py"
        worker.write_text("import pathlib, subprocess, sys\nsys.stdin.buffer.read()\nscript = pathlib.Path('bugs/1/repro.sh')\n"
                          "script.parent.mkdir(exist_ok=True)\n"
                          "script.write_text('#!/bin/sh\\nexec python3 -B -m unittest -q test_clock\\n')\nscript.chmod(0o755)\n"
                          "subprocess.run(['git', 'add', str(script)], check=True)\n"
                          "subprocess.run(['git', 'commit', '-qm', 'Reproduce the red clock'], check=True)\n")
        path = str(order.relative_to(self.repo))
        ran = self.ceo("run", path, "--worker", f"{sys.executable} {worker}")
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertEqual(self.ceo("review", path, "--reviewer", self.model("clean")).returncode, 0)
        self.assertEqual(self.read(order.stem, "review.json")["verdict"], "survives")
        return order.stem

    def test_a_rechecked_parked_piece_lets_its_repair_land_in_the_same_pass(self):
        slug = "074-parked"
        self.piece(slug)
        self.clock(False, "Main's own clock check fails")
        self.door()
        repro = self.reproduced()
        noted = self.ceo("idea", "Record the plan for the next wave.")  # a record commit: main moves, the piece is rechecked
        self.assertEqual(noted.returncode, 0, noted.stdout + noted.stderr)
        door = self.door()
        self.assertIn("still fails", door.stdout)
        self.assertTrue(self.read(repro).get("merged"), door.stdout + door.stderr)
        self.assertFalse(self.read(slug).get("merged") or self.read(slug).get("door_failures"), self.read(slug))

    def test_two_rechecked_parked_pieces_both_pass_by_for_the_repair(self):
        first, second = "074-first", "075-second"
        self.piece(first)
        self.piece(second)
        self.clock(False, "Main is red under both")
        self.door()
        self.door()
        self.assertEqual((self.read(first)["red_main"]["bug"], self.read(second)["red_main"]["bug"]), (1, 1))
        repro = self.reproduced()
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "work.md").write_text("# Work\nat once 1\n")
        self.commit_all("A plan filed: records alone move main")
        door = self.door()
        self.assertEqual(door.stdout.count("still fails"), 2, door.stdout)
        self.assertTrue(self.read(repro).get("merged"), door.stdout + door.stderr)
        for slug in (first, second):
            self.assertFalse(self.read(slug).get("merged") or self.read(slug).get("door_failures"), self.read(slug))


if __name__ == "__main__":
    unittest.main()
