import json
import unittest

import ceo
from test_ceo import order_text
from test_tick import TickCase

PLANS = ("plans/named.md", "plans/loose.md", "plans/closed-only.md", "plans/spent.md", "plans/swept.md",
         "plans/asked.md")


class PlanOffTheMap(TickCase):
    def setUp(self):
        super().setUp()
        files = {"intents/live.md": "# Live\n\nOutcome: x.\n\n## Map\n### One\n- plans/named.md — the first\n",
                 "intents/old.md": "# Old\n\n## Map\n### Gone\n- plans/closed-only.md — named by a closed intent\n",
                 "intents/old.closed": "Its proof is met.\n", "orders/001-spent.cut": "Spent.\n"}
        for number, name in enumerate(("spent", "named", "loose", "closed", "swept", "asked", "alone"), 1):
            files[f"orders/{number:03d}-{name}.md"] = order_text("test -f built", title=f"The {name} order")
        for plan, number, name in (("named", 2, "named"), ("loose", 3, "loose"), ("closed-only", 4, "closed"),
                                   ("spent", 1, "spent"), ("swept", 5, "swept"), ("asked", 6, "asked")):
            files[f"plans/{plan}.md"] = f"# The {plan} plan\n- orders/{number:03d}-{name}.md — The {name} order.\n"
        for path, text in files.items():
            (self.repo / path).parent.mkdir(exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "two intents, six plans, seven orders")
        (self.repo / ".ceo" / "swept").mkdir(parents=True)
        (self.repo / ".ceo" / "swept" / "005-swept").write_text("")  # a swept round never runs again
        ceo.wait_on(self.repo, "006-asked", {"order": "orders/006-asked.md", "title": "006-asked",
                                             "question": "Which way?", "decision": "d" * 64})  # its question to the owner shows it

    def passes(self, times=1):
        for _ in range(times):
            self.idle_tick()  # a spent login: bookkeeping only, no order starts
        status = (self.repo / "STATUS.md").read_text()
        held = status.split("## Held\n", 1)[-1].split("\n\n", 1)[0].splitlines()
        said = {name: [line for line in held if line.startswith(f"- `{name}` ")] for name in PLANS}
        bells = [json.loads(path.read_text()) for path in (self.repo / ".ceo" / "bells").glob("*.json")]
        self.assertEqual([one for one in bells if "plans/" in one["key"] + one["line"]], [], "a bell named a plan")
        listed = self.off_map()
        self.assertEqual(sorted("- " + one["line"] for one in listed), sorted(line for name in PLANS for line in said[name]),
                         "the status file and STATUS.md say different plans")
        return said, {one["path"]: "- " + one["line"] for one in listed}

    def off_map(self):
        """The plans and intents STATUS.md says are off the map, as its lines stand."""
        lines = (self.repo / "STATUS.md").read_text().splitlines()
        return [dict(path=found[1], line=line[2:]) for line in lines if (found := ceo.UNMAPPED.fullmatch(line))]

    def test_a_plan_no_open_intent_names_is_said_each_pass_and_listed_until_it_is_named_and_never_rung(self):
        said, listed = self.passes()
        for name in ("plans/loose.md", "plans/closed-only.md"):
            self.assertEqual(len(said[name]), 1, f"{name}: {said}")
            for words in (f"`- {name}`", "`## Map`"):
                self.assertIn(words, said[name][0], "the line does not tell the CEO what to do")
        for name in ("plans/named.md", "plans/spent.md", "plans/swept.md", "plans/asked.md"):
            self.assertEqual(said[name], [], f"{name} is named, settled, swept or asked, and is said")
        self.assertEqual(listed, {name: said[name][0] for name in ("plans/closed-only.md", "plans/loose.md")})
        self.assertEqual(self.passes(2), (said, listed), "a later pass said it twice, or lost it")
        (self.repo / "intents" / "live.md").write_text(
            "# Live\n\nOutcome: x.\n\n## Map\n### One\n- plans/named.md — the first\n- plans/loose.md — the second\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "the CEO names its plan")
        later, listed = self.passes()
        self.assertEqual((later["plans/loose.md"], later["plans/closed-only.md"], list(listed)),
                         ([], said["plans/closed-only.md"], ["plans/closed-only.md"]), "a named plan is still said")
        (self.repo / "intents" / "live.closed").write_text("Done.\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "no intent is open")
        self.assertEqual(self.passes(), ({name: [] for name in PLANS}, {}), "a plan was said with no intent open")

    def test_an_intent_that_draws_no_stage_is_said_beside_each_plan_still_to_land_and_only_it_rings(self):
        (self.repo / "intents" / "live.md").write_text("# Live\n\nOutcome: x.\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "an open intent draws no stage")
        self.idle_tick()
        listed = self.off_map()
        self.assertEqual(sorted(one["path"] for one in listed),
                         ["intents/live.md", "plans/closed-only.md", "plans/loose.md", "plans/named.md"])
        status = (self.repo / "STATUS.md").read_text().splitlines()
        said = [line for line in status if " no open intent names it: " in line or " draws no plan: " in line]
        self.assertEqual(said, ["- " + one["line"] for one in listed], "the status file and STATUS.md differ")
        keys = [json.loads(path.read_text())["key"] for path in (self.repo / ".ceo" / "bells").glob("*.json")]
        self.assertIn("unmapped intents/live.md", keys)

    def test_a_reviewed_round_under_a_cut_one_a_backticked_name_and_a_bak_link_are_read_as_they_are(self):
        round_two = "orders/003-loose-round-2.md"
        (self.repo / round_two).write_text("ROUND: 2\nREPLACES: orders/003-loose.md\n" + order_text("test -f built"))
        (self.repo / "orders/003-loose-round-2.cut").write_text("Cut round two.\n")
        (self.repo / "plans/spent.md").write_text("# Spent\n- orders/001-spent.md\n- orders/007-alone.md.bak\n")
        self.git("mv", "plans/closed-only.md", "plans/release`notes.md")
        self.git("add", "-A")
        self.git("commit", "-qm", "cut round two, rename a plan, break a link")
        head = self.git("rev-parse", "HEAD")
        self.run_dir("003-loose").mkdir(parents=True)
        ceo.write_json(self.run_dir("003-loose") / "result.json",
                       {"order": "orders/003-loose.md", "head": head, "state": "done", "pr": 1})
        ceo.write_json(self.run_dir("003-loose") / "review.json", {"commit": head, "verdict": "survives"})
        self.idle_tick()
        listed = self.off_map()
        self.assertEqual(sorted(one["path"] for one in listed), ["plans/loose.md", "plans/release`notes.md"],
                         "a reviewed round was dropped, a backtick cut the path, or a .md.bak link was read as an order")


if __name__ == "__main__":
    unittest.main()
