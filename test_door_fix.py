"""Gate failures get fix rounds unless unchanged tests also fail on main, where each is set aside with a bug and
the piece merges. Real Git and the kernel's gate run in scratch projects; only the models and GitHub are stand-ins."""
import json
import os
import shlex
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
    def prepare(self, healthy=False, worker="own", *args, twin=False):
        self.stub.write_text(STUB)
        shutil.copy(KERNEL / "gate.sh", self.repo)
        for n in "12" if twin else "":  # two more files red on main, named alike but for a digit
            (self.repo / f"test_clock{n}.py").write_text("import unittest\n\nclass Clock(unittest.TestCase):\n"
                                                        "    def test_tick(self):\n        self.fail('twin fault')\n")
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

    def checked(self):
        """Both door tries failed the order on its own failure: its review fails and its round is filed."""
        for _ in range(2):
            door = self.door()
            self.assertIn(door.returncode, (1, 2), door.stdout + door.stderr)
        with mock.patch.dict(os.environ, self.env):
            ceo.fix_moves(self.repo)
        result, review = self.read(self.slug), self.read(self.slug, "review.json")
        self.assertTrue(self.on_origin("main:orders/074-round-2.md"))
        self.assertFalse(result.get("merged"))
        self.assertEqual(self.server()[0]["state"], "OPEN")
        self.assertEqual(review["verdict"], "fails")
        self.assertEqual(len(result["door_failures"]), 2)

    def test_a_test_red_on_main_too_is_set_aside_with_a_bug_and_each_piece_merges(self):
        self.prepare()  # main's test_clock fails, and the order leaves it unchanged
        show = lambda path: self.git("--git-dir", str(self.origin), "show", f"main:{path}")
        listed = lambda folder: self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main", f"{folder}/").split()
        bugs = lambda: [one for one in listed("bugs") if one.endswith(".md")]
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        result = self.read(self.slug)
        self.assertTrue(result.get("merged") and result.get("cleared"), result)
        self.assertEqual(("door_failures" in result, "attention" in result), (False, False), result)
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertFalse(self.on_origin("main:orders/074-round-2.md"))
        proof = (self.run_dir(self.slug) / "door-main.log").read_text()
        self.assertIn(self.base, proof)
        self.assertIn("FAIL: test_clock", proof)
        self.assertEqual(len(bugs()), 1, bugs())
        text, n = show(bugs()[0]), bugs()[0][len("bugs/"):-len(".md")]
        for named in ("test_clock", "Clock.test_clock", self.slug, self.base, "door-main.log"):
            self.assertIn(named, text)
        self.assertTrue([one for one in listed("orders") if one.endswith(f"-bug-{n}-reproduce.md")], listed("orders"))
        second = "090-also"
        self.commit_order(f"{second}.md", order_text(f"test -f {second}.txt"))
        self.assertEqual(self.ceo("run", f"orders/{second}.md", "--worker", self.model("own")).returncode, 0)
        self.assertEqual(self.ceo("review", f"orders/{second}.md", "--reviewer", self.model("clean")).returncode, 0)
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertTrue(self.read(second).get("merged"), self.read(second))
        self.assertEqual(bugs(), [f"bugs/{n}.md"], "a second bug was filed")
        self.assertEqual(show(f"bugs/{n}.md"), text, "the second piece's sighting was committed to main")
        self.assertEqual(ceo.read_json(self.repo / ".ceo" / "bug-sightings.json")[n]["count"], 2)
        self.assertNotIn(f"Bug {n}: reported again", self.git("--git-dir", str(self.origin), "log", "--format=%s", "main"))

    def test_a_piece_the_ceo_merges_is_not_blamed_for_a_test_red_on_main_too(self):
        self.prepare()  # main's test_clock fails, and the order leaves it unchanged
        head = self.read(self.slug)["head"]
        ceo.note(self.repo, self.slug, ceo_merge={"decision": "d1", "head": head, "time": ceo.now()})
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        result = self.read(self.slug)
        self.assertTrue(result.get("merged") and result.get("cleared"), result)
        self.assertEqual([key for key in ("attention", "door_refusal", "door_failures") if key in result], [], result)
        self.assertNotIn("tried", result["ceo_merge"])
        listed = self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main", "bugs/").split()
        self.assertEqual([one for one in listed if one.endswith(".md")], ["bugs/1.md"])

    def test_a_piece_cut_while_its_gate_fails_as_main_does_files_no_bug(self):
        self.prepare()  # main's test_clock fails, and the joined gate cuts the order as it starts: each bug would land on main
        cut, gate = self.repo / "orders" / f"{self.slug}.cut", self.repo / "gate.sh"
        gate.write_text(gate.read_text().replace("#!/bin/sh\n", f"#!/bin/sh\ntouch {shlex.quote(str(cut))} || exit 1\n", 1))
        self.commit_all("a gate that cuts the order it checks")
        before, branch = self.main(), f"refs/heads/order/{self.slug}"
        previous, door = self.on_origin(branch), self.door()
        said = door.stdout + door.stderr
        self.assertEqual(door.returncode, 2, said)
        self.assertIn(f"ceo: refused: orders/{self.slug}.md: merged is no move of the blueprint from cut/none.\n", door.stderr)
        self.assertEqual((self.moved(before), self.on_origin(branch), self.server()[0]["state"]), ([], previous, "OPEN"), said)
        self.assertIn("already fails the same unchanged tests", (self.run_dir(self.slug) / "door.log").read_text())
        again = self.door()
        self.assertEqual((again.returncode, self.main()), (0, before), again.stdout + again.stderr)

    def test_a_piece_cut_on_origin_while_its_gate_fails_as_main_does_files_no_bug(self):
        self.prepare()  # main's test_clock fails, and the joined gate pushes the order's cut from another checkout
        other, gate = self.tmp / "cutter", self.repo / "gate.sh"
        push = f"git -C {shlex.quote(str(other))} push -q origin main || exit 3\n"
        gate.write_text(gate.read_text().replace("#!/bin/sh\n", "#!/bin/sh\n" + push, 1))
        self.commit_all("a gate that cuts the order it checks, on origin")
        self.git("clone", "-q", "--branch", "main", str(self.origin), str(other))
        (other / "orders" / f"{self.slug}.cut").touch()
        self.git("-C", str(other), "add", f"orders/{self.slug}.cut")
        self.git("-C", str(other), "commit", "-qm", "the owner cuts the order")
        cut, branch = self.git("-C", str(other), "rev-parse", "HEAD"), f"refs/heads/order/{self.slug}"
        previous, door = self.on_origin(branch), self.door()
        said = door.stdout + door.stderr
        self.assertEqual(door.returncode, 2, said)  # the bug, built on origin's main, met the cut there
        self.assertIn(f"ceo: refused: orders/{self.slug}.md: merged is no move of the blueprint from cut/none.\n", door.stderr)
        self.assertEqual((self.main(), self.on_origin(branch), self.server()[0]["state"]), (cut, previous, "OPEN"), said)
        self.assertIn("already fails the same unchanged tests", (self.run_dir(self.slug) / "door.log").read_text())

    def test_two_files_red_on_main_named_alike_get_a_bug_each(self):
        self.prepare(twin=True)
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertTrue(self.read(self.slug).get("merged"), self.read(self.slug))
        listed = self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main", "bugs/").split()
        bugs = [self.git("--git-dir", str(self.origin), "show", f"main:{one}") for one in listed if one.endswith(".md")]
        names = ("test_clock ", "test_clock1 ", "test_clock2 ")
        self.assertEqual(sorted(name for text in bugs for name in names if f"{name}fails on main" in text), list(names), bugs)
        self.assertEqual(len(bugs), 3, bugs)

    def test_an_unchanged_test_failing_only_with_the_order_still_gets_its_round(self):
        self.prepare(True, "baseline", "healthy = False\nother = True\n")
        self.checked()

    def test_a_changed_test_is_not_excused_by_main_failing_it(self):
        self.prepare(False, "baseline", "test")
        self.checked()
        self.assertFalse((self.run_dir(self.slug) / "door-main.log").exists())

    def test_a_new_failure_beside_mains_failure_still_gets_its_round(self):
        self.prepare(False, "baseline", "healthy = False\nother = False\n")
        self.checked()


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
            config.write('round_cap = 1\nceo = ""\n')
        done = lambda: "attention" in self.ran(slug) or self.ran(slug, "review.json").get("verdict") == "fails"
        self.ordered(slug, order_text(f"test -f {slug}.txt"), "red", until=done)
        self.tick("--worker", self.model("red"), "--reviewer", self.model("clean"))  # a pass that could file a round
        self.failed_twice(slug, self.ran(slug))
        self.assertEqual((self.on_origin("main:orders/053-round-2.md"), list(self.repo.glob("orders/*round*"))),
                         ("", []))
        self.assertEqual((self.on_origin("main:test_red.py"), self.server()[0]["state"]), ("", "OPEN"))
        # The CEO's path: marked decidable at once without waiting 45 minutes, and its bell rings.
        self.assertTrue((self.repo / ".ceo" / "stalls" / f"{slug}.json").exists())
        snapshot = ceo.stall_snapshot(self.repo, ceo.ready_times(self.repo))
        ceo.ring(self.repo, snapshot, at=snapshot[slug]["state_time"] + 31 * 60)
        self.assertEqual(len(list((self.repo / ".ceo" / "bells").glob(f"attention-{slug}-*"))), 1)
