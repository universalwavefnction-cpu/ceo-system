"""A step whose only work cannot start reads stuck: an order refused at the door, past round_cap or after a cut order says
`cannot start` and the tick's own why, while a step with an order free to start reads building and the wave keeps no trace."""
import json
import os
import unittest
from unittest.mock import patch

import ceo
from test_ceo import order_text
from test_tick import TickCase

LIVE = ("# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - Its only order says no word #a\n  - Its only order is past the round cap #b\n"
        "  - Its only order waits on a cut one #c\n  - A refused order beside one that can start #d\n  - Filed and free to start #e\n")
NO_WORD = "it serves `#{}` of `intents/live.md` and says neither `finishes` nor `part`: give the word with `ceo.py serves --declare {}=finishes|part`"


def order(title, head):
    return order_text("test -f built", title=title).replace("\n## Goal", f"\n{head}\n\n## Goal", 1)


class CannotStart(TickCase):
    def test_a_step_whose_only_work_cannot_start_reads_stuck_and_says_why(self):
        files = {"intents/live.md": LIVE, "plans/live.md": "# Live\n- orders/003-cut.md\n- orders/004-after.md after 003\n",
                 "orders/001-a.md": order("A", "Serves: intents/live.md #a"),
                 "orders/002-b.md": order("B", "Serves: intents/live.md #b part"),
                 "orders/002-round-4.md": "# B: round 4, its review's findings fixed\n\nORDER: 002\nROUND: 4\nREPLACES: orders/002-b.md\n\n"
                                          + order_text("test -f built", title="")[1:],
                 "orders/003-cut.md": order("Cut", "Serves: intents/live.md on top"), "orders/003-cut.cut": "Spent.\n",
                 "orders/004-after.md": order("After", "Serves: intents/live.md #c part"),
                 "orders/005-d-refused.md": order("D refused", "Serves: intents/live.md #d"),
                 "orders/006-d-free.md": order("D free", "Serves: intents/live.md #d part"),
                 "orders/007-e.md": order("E", "Serves: intents/live.md #e finishes")}
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "filed")
        self.run_dir("002-b").mkdir(parents=True, exist_ok=True)
        (self.run_dir("002-b") / "result.json").write_text(json.dumps({"state": "failed"}))
        done = self.ceo("board", "--name", "repo", "--host", "vps")
        self.assertEqual(done.returncode, 0, done.stderr)
        status = json.loads(done.stdout)
        steps = {s["key"]: s for s in status["book"]["intents"][0]["steps"]}
        self.assertEqual({k: s["state"] for k, s in steps.items()},
                         {"#a": "stuck", "#b": "stuck", "#c": "stuck", "#d": "building", "#e": "building"},
                         "a step whose only work cannot start does not read stuck, or one with free work does not read building")
        said = {o["number"]: (o["state"], o.get("why")) for s in steps.values() for o in s["orders"]}
        self.assertEqual(said, {"001": ("cannot start", NO_WORD.format("a", "orders/001-a.md")), "002": ("cannot start", "`ROUND: 4` exceeds `round_cap` 3"),
                                "004": ("cannot start", "it waits on cut order 003"), "005": ("cannot start", NO_WORD.format("d", "orders/005-d-refused.md")),
                                "006": ("queued", None), "007": ("queued", None)}, "an order that cannot start does not say so and why, or one that can does")
        self.assertEqual(set(steps["#e"]["orders"][0]), {"number", "title", "state", "ends", "commit", "merged_at", "behind"}, "an order that can start gained a key")
        self.assertEqual({o["number"]: o["behind"] for s in steps.values() for o in s["orders"]}, {"001": 0, "002": 0, "004": 1, "005": 0, "006": 0, "007": 0})
        self.assertNotIn("stopped", status["wave"], "the book's reading leaked into the wave")
        self.assertEqual((status["book"]["intents"][0]["state"], status["book"]["percent"]), ("building", 0))

    def test_a_refused_plan_marks_only_its_queued_families_cannot_start_until_repaired(self):
        intent = ("# Bad\n\n## Map\n### Now\n- plans/bad.md — refused\n  - Queued in bad plan #a\n  - Round 2 of bad plan #b\n"
                  "  - In bad and valid plans #c\n  - Bad beside free #d\n  - Already merged #e\n  - Already running #f\n"
                  "  - Unlisted namesake #g\n")
        bad_plan = ("# Bad\nat once 0\n- orders/001-a.md\n- orders/002-b.md\n- orders/003-c.md\n"
                    "- orders/004-d-bad.md\n- orders/006-merged.md\n- orders/007-running.md\n- orders/008-typo.md\n")
        files = {"intents/bad.md": intent, "plans/bad.md": bad_plan, "plans/good.md": "# Good\nat once 1\n- orders/003-c.md\n",
                 "orders/001-a.md": order("A", "Serves: intents/bad.md #a finishes"),
                 "orders/002-b.md": order("B", "Serves: intents/bad.md #b finishes"),
                 "orders/002-round-2.md": "# B: round 2, its review's findings fixed\n\nORDER: 002\nROUND: 2\nREPLACES: orders/002-b.md\n\n"
                                          + order_text("test -f built", title="")[1:],
                 "orders/003-c.md": order("C", "Serves: intents/bad.md #c finishes"),
                 "orders/004-d-bad.md": order("D bad", "Serves: intents/bad.md #d part"),
                 "orders/005-d-free.md": order("D free", "Serves: intents/bad.md #d finishes"),
                 "orders/006-merged.md": order("Merged", "Serves: intents/bad.md #e finishes"),
                 "orders/007-running.md": order("Running", "Serves: intents/bad.md #f finishes"),
                 "orders/008-real.md": order("Real", "Serves: intents/bad.md #g finishes")}
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "refused plan")
        tip = self.git("rev-parse", "main")
        for slug, data in (("002-b", {"state": "failed"}), ("006-merged", {"state": "done", "merged": tip})):
            self.run_dir(slug).mkdir(parents=True, exist_ok=True)
            (self.run_dir(slug) / "result.json").write_text(json.dumps(data))
        lock = ceo.claim(self.repo / ".ceo" / "plan-starts" / "007-running")
        self.assertIsNotNone(lock)
        self.addCleanup(os.close, lock)
        with patch.dict(os.environ, self.env):
            decision = ceo.decide_plans(ceo.plan_snapshot(self.repo, source=tip))
        self.assertEqual((decision["start"], decision["alone"]), ([], ["orders/005-d-free.md", "orders/008-real.md"]))
        done = self.ceo("board", "--name", "repo", "--host", "vps")
        self.assertEqual(done.returncode, 0, done.stderr)
        status = json.loads(done.stdout)
        why = "`plans/bad.md`: at once must be one whole number above 0"
        book_intent = status["book"]["intents"][0]
        steps = {s["key"]: s for s in book_intent["steps"]}
        self.assertEqual(book_intent["state"], "building")
        self.assertEqual({k: s["state"] for k, s in steps.items()},
                         {"#a": "stuck", "#b": "stuck", "#c": "stuck", "#d": "building", "#e": "built", "#f": "building", "#g": "building"})
        said = {o["number"]: (o["state"], o.get("why")) for s in steps.values() for o in s["orders"]}
        self.assertEqual(said, {"001": ("cannot start", why), "002": ("cannot start", why), "003": ("cannot start", why),
                                "004": ("cannot start", why), "005": ("queued", None), "006": ("landed", None),
                                "007": ("building", None), "008": ("queued", None)})
        self.assertTrue(all("why" not in o for k in ("#e", "#f", "#g") for o in steps[k]["orders"]))
        self.assertEqual(next(r["state"] for r in status["maps"][0]["stages"][0]["orders"] if r["number"] == "001"), "queued")
        self.assertNotIn("stopped", status["wave"])
        (self.repo / "plans/bad.md").write_text(bad_plan.replace("at once 0", "at once 1").replace("- orders/008-typo.md\n", ""))
        self.git("add", "plans/bad.md")
        self.git("commit", "-qm", "repaired plan")
        repaired = json.loads(self.ceo("board", "--name", "repo", "--host", "vps").stdout)["book"]["intents"][0]
        self.assertEqual(repaired["state"], "building")
        self.assertEqual({s["key"]: s["state"] for s in repaired["steps"]},
                         {"#a": "building", "#b": "building", "#c": "building", "#d": "building", "#e": "built", "#f": "building", "#g": "building"})
        self.assertTrue(all("why" not in o for s in repaired["steps"] for o in s["orders"]))


if __name__ == "__main__":
    unittest.main()
