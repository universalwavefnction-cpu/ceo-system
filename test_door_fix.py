"""Gate failures get fix rounds unless unchanged tests also fail on main. Real Git and the kernel's gate run
in scratch projects; only the models and GitHub are stand-ins."""
import json
import os
import shutil
from unittest import mock

import ceo
from test_ceo import order_text
from test_door import KERNEL, STUB, DoorCase
from test_suite_once import Project

STUB += r'''
elif mode == "red":  # a worker that commits its order's file and a test of its own that fails; in its round, the fix
    head = brief.partition(b"git merge --no-edit ")[2][:40].decode()
    if head:  # its round: the run's head merged, then the failing test removed
        subprocess.run(["git", "merge", "-q", "--no-edit", head], check=True)
        subprocess.run(["git", "rm", "-q", "test_red.py"], check=True)
    else:
        open(os.path.basename(os.getcwd()) + ".txt", "w").write("red\n")
        open("test_red.py", "w").write("import unittest\n\nclass Red(unittest.TestCase):\n"
                                       "    def test_red(self):\n        self.fail('seeded')\n")
        subprocess.run(["git", "add", "-A"], check=True)
    subprocess.run(["git", "commit", "-qm", "red"], check=True)
elif mode == "baseline":
    name = os.path.basename(os.getcwd()) + ".txt"
    open(name, "w").write("built\n")
    if args == ["test"]:
        with open("test_clock.py", "a") as test:
            test.write("\n# Changed by this order.\n")
    else:
        open("clock_state.py", "w").write(args[0])
    subprocess.run(["git", "add", "-A"], check=True)
    subprocess.run(["git", "commit", "-qm", "baseline control"], check=True)
'''


class DoorBaseline(DoorCase):
    def prepare(self, healthy=False, worker="own", *args):
        self.stub.write_text(STUB)
        shutil.copy(KERNEL / "gate.sh", self.repo)
        (self.repo / "clock_state.py").write_text(f"healthy = {healthy}\nother = True\n")
        (self.repo / "test_clock.py").write_text(
            "import unittest\nfrom clock_state import healthy, other\n\n"
            "class Clock(unittest.TestCase):\n"
            "    def test_clock(self):\n        self.assertTrue(healthy, 'baseline clock fault')\n"
            "    def test_other(self):\n        self.assertTrue(other, 'order regression')\n")
        self.commit_all("baseline tests")
        self.slug = "074-baseline"
        self.commit_order(f"{self.slug}.md", order_text(f"test -f {self.slug}.txt"))
        self.base = self.main()
        self.assertEqual(self.ceo("run", f"orders/{self.slug}.md", "--worker", self.model(worker, *args)).returncode, 0)
        self.assertEqual(self.ceo("review", f"orders/{self.slug}.md", "--reviewer", self.model("clean")).returncode, 0)

    def checked(self, baseline):
        before = self.read(self.slug, "review.json")
        for _ in range(2):
            door = self.door()
            self.assertIn(door.returncode, (1, 2), door.stdout + door.stderr)
        with mock.patch.dict(os.environ, self.env):
            ceo.fix_moves(self.repo)
        result, review = self.read(self.slug), self.read(self.slug, "review.json")
        self.assertEqual(bool(self.on_origin("main:orders/074-round-2.md")), not baseline)
        self.assertFalse(result.get("merged"))
        self.assertEqual(self.server()[0]["state"], "OPEN")
        if baseline:
            self.assertIn(f"main {self.base} already fails", door.stdout)
            self.assertEqual(review, before)
            self.assertNotIn("door_failures", result)
            self.assertNotIn("attention", result)
            self.assertEqual(self.main(), self.base)
            proof = (self.run_dir(self.slug) / "door-main.log").read_text()
            self.assertIn(self.base, proof)
            self.assertIn("FAIL: test_clock", proof)
        else:
            self.assertEqual(review["verdict"], "fails")
            self.assertEqual(len(result["door_failures"]), 2)

    def test_main_failure_defers_without_a_round_and_retries_when_main_is_repaired(self):
        self.prepare()
        self.checked(baseline=True)
        (self.repo / "clock_state.py").write_text("healthy = True\nother = True\n")
        self.commit_all("repair main")
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertTrue(self.read(self.slug).get("cleared"))

    def test_an_unchanged_test_failing_only_with_the_order_still_gets_its_round(self):
        self.prepare(True, "baseline", "healthy = False\nother = True\n")
        self.checked(baseline=False)

    def test_a_changed_test_is_not_excused_by_main_failing_it(self):
        self.prepare(False, "baseline", "test")
        self.checked(baseline=False)
        self.assertFalse((self.run_dir(self.slug) / "door-main.log").exists())

    def test_a_new_failure_beside_mains_failure_still_gets_its_round(self):
        self.prepare(False, "baseline", "healthy = False\nother = False\n")
        self.checked(baseline=False)


class DoorFix(Project):
    def setUp(self):
        super().setUp()
        self.stub.write_text(STUB)

    def ran(self, slug, name="result.json"):
        return ceo.read_json(self.run_dir(slug) / name)

    def failed_twice(self, slug, result):
        """Both door tries ran the suite and failed; the review is the door's own and fails, with no attention."""
        self.assertEqual([(one["what"], one["exit"]) for one in result["door_failures"]], [("./gate.sh", 1)] * 2)
        self.assertEqual(self.git("ls-tree", "--name-only", result["head"], "test_red.py"), "test_red.py")
        self.assertEqual((self.ran(slug, "review.json")["verdict"], "attention" in result), ("fails", False))
        self.assertIn("FAIL: test_red", self.ran(slug, "review.json")["door"])
        told = [json.loads(line) for line in (self.repo / ".ceo" / "events.jsonl").read_text().splitlines()]
        kinds = [one["event"] for one in told if one["slug"] == slug]
        self.assertEqual((kinds.count("failed"), kinds.count("blocked")), (1, 0))

    def test_a_test_failing_on_the_joined_tree_gets_a_fix_round_that_lands_without_the_owner(self):
        slug, round_ = "052-red", "052-round-2"
        done = lambda: "cleared" in self.ran(round_) or "attention" in {**self.ran(slug), **self.ran(round_)}
        result = self.ordered(slug, order_text(f"test -f {slug}.txt"), "red", until=done)
        self.failed_twice(slug, result)
        self.assertEqual(("cleared" in self.ran(round_), "attention" in self.ran(round_)), (True, False))
        origin = lambda *args: self.git("-C", str(self.origin), *args)
        text = origin("show", f"main:orders/{round_}.md")
        filed, said = origin("log", "--diff-filter=A", "--format=%H %s", "main", "--", f"orders/{round_}.md").split(" ", 1)
        self.assertEqual((said, origin("show", "--format=", "--name-only", filed)),  # the round alone, filed in orders/
                         (f"orders/{slug}.md: its fix round orders/{round_}.md", f"orders/{round_}.md"))
        self.assertEqual(origin("show", f"main:{slug}.txt"), "red")
        self.assertIn("FAIL: test_red", text)
        self.assertTrue(ceo.parse_order(text)[1].startswith(f"git merge-base --is-ancestor {result['head']} HEAD"))
        self.assertNotIn("gate.sh", ceo.parse_order(text)[1])
        self.assertEqual(origin("log", "--first-parent", "main", "--", "test_red.py"), "")  # never main, only the round
        self.assertEqual(self.lines(self.seen), [str(self.repo / ".ceo" / "door")] * 3)
        self.assertEqual(len(self.lines(self.green)), 1)
        self.assertFalse(any((self.repo / ".ceo" / "waiting").glob("*")), "the owner was asked")

    def test_at_round_cap_no_round_is_filed_and_the_failure_goes_the_way_of_a_failed_review(self):
        slug = "053-red"
        with (self.repo / "ceo.toml").open("a") as config:
            config.write("round_cap = 1\n")
        done = lambda: "attention" in self.ran(slug) or self.ran(slug, "review.json").get("verdict") == "fails"
        self.ordered(slug, order_text(f"test -f {slug}.txt"), "red", until=done)
        self.tick("--worker", self.model("red"), "--reviewer", self.model("clean"))  # a pass that could file a round
        self.failed_twice(slug, self.ran(slug))
        self.assertEqual((self.on_origin("main:orders/053-round-2.md"), list(self.repo.glob("orders/*round*"))),
                         ("", []))
        self.assertEqual((self.on_origin("main:test_red.py"), self.server()[0]["state"]), ("", "OPEN"))
        # The CEO's path: 46 minutes on, it stalls by its readiness clock, and its bell rings.
        snapshot = ceo.stall_snapshot(self.repo, ceo.ready_times(self.repo))
        ceo.record_stalls(self.repo, snapshot, snapshot[slug]["last_progress"] + 46 * 60, 45)
        ceo.ring(self.repo, snapshot, at=snapshot[slug]["state_time"] + 31 * 60)
        self.assertTrue((self.repo / ".ceo" / "stalls" / f"{slug}.json").exists())
        self.assertEqual(len(list((self.repo / ".ceo" / "bells").glob(f"attention-{slug}-*"))), 1)
