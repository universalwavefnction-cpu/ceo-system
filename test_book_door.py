"""The door refuses an entry that cannot be true: a step's order with neither word, a finish of a dropped step or of a step
already built, and a declaration saying so."""
import json
import unittest

from ceo import decide_plans, plan_snapshot
from test_ceo import order_text
from test_tick import TickCase

LIVE = ("# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - Built once #a\n  - Open to both words #b\n  - Landed before the word #c\n"
        "  - ~~Given up~~ #f\n")


def order(title, head):
    return order_text("test -f built", title=title).replace("\n## Goal", f"\n{head}\n\n## Goal", 1)


class Door(TickCase):
    def file(self, files, message="filed"):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def merged(self, *slugs):
        base = self.git("rev-parse", "HEAD")
        for slug in slugs:
            self.run_dir(slug).mkdir(parents=True, exist_ok=True)
            (self.run_dir(slug) / "result.json").write_text(json.dumps({"state": "done", "merged": base}))

    def test_the_door_refuses_an_order_whose_word_cannot_be_true_and_starts_the_rest(self):
        refused = {"orders/001-no-word.md": ("Serves: intents/live.md #b", "it serves `#b` of `intents/live.md` and says neither `finishes` "
                                             "nor `part`: give the word with `ceo.py serves --declare orders/001-no-word.md=finishes|part`"),
                   "orders/003-second.md": ("Serves: intents/live.md #a finishes", "it finishes `#a`, which `orders/002-first.md` built already: "
                                            "file it as `part`, or cut it"),
                   "orders/005-dropped.md": ("Serves: intents/live.md #f finishes", "it finishes `#f`, which `intents/live.md`'s Map marks dropped")}
        starts = {"orders/006-part-of-dropped.md": "Serves: intents/live.md #f part", "orders/007-part.md": "Serves: intents/live.md #b part",
                  "orders/008-finish.md": "Serves: intents/live.md #b finishes", "orders/009-top.md": "Serves: intents/live.md on top",
                  "orders/011-part-of-built.md": "Serves: intents/live.md #a part", "orders/012-bug-4-fix.md": "",
                  "orders/013-revised.md": "ORDER: 013\nROUND: 1\nRevises: orders/002-first.md"}
        self.file({"intents/live.md": LIVE, "orders/002-first.md": order("First", "Serves: intents/live.md #a finishes"),
                   "orders/004-old.md": order("Old", "Serves: intents/live.md #c"),
                   **{p: order(p[7:-3], h) for p, (h, _) in refused.items()}, **{p: order(p[7:-3], h) for p, h in starts.items()}})
        self.merged("002-first", "004-old")
        snap = plan_snapshot(self.repo)
        self.assertEqual({p: snap["orders"][p]["invalid"] for p in refused}, {p: why for p, (_, why) in refused.items()},
                         "an order whose word cannot be true was not refused in its sentence")
        self.assertEqual(sorted(decide_plans(snap)["alone"]), sorted(starts), "an order whose word can be true does not start")
        self.assertEqual(snap["orders"]["orders/004-old.md"]["invalid"], "", "an order landed before the word is refused")
        steps = {s["key"]: s["state"] for s in json.loads(self.ceo("board", "--name", "repo", "--host", "vps").stdout)["book"]["intents"][0]["steps"]}
        self.assertEqual(steps, {"#a": "building", "#b": "building", "#c": "stuck", "#f": "dropped"})
        served = json.loads(self.ceo("serves").stdout)["orders"]  # the refusals are the door's, never the answers'
        self.assertEqual(served["orders/003-second.md"], {"serves": "line", "intent": "intents/live.md", "line": "#a", "ends": "finishes"})
        self.assertEqual(served["orders/005-dropped.md"]["dropped"], True)
        self.assertNotIn("dropped", served["orders/007-part.md"])

    def test_a_revision_gives_the_word_its_unstarted_root_never_said(self):
        root, revised, again = "orders/001-root.md", "orders/002-revised.md", "orders/003-again.md"
        head = "{}Serves: intents/live.md #{}{}".format
        def invalid(first="b", key="b", last=" part"):
            self.file({"intents/live.md": LIVE, root: order("Root", head("", first, "")), root[:-3] + ".cut": "Revised.\n",
                       revised: order("Revised", head(f"Revises: {root}\n", key, " finishes")), revised[:-3] + ".cut": "Revised.\n",
                       again: order("Again", head(f"Revises: {revised}\n", key, last))}, f"{first} {key} {last}")
            snap = plan_snapshot(self.repo)
            return snap["served"]["orders"][again].get("ends"), snap["orders"][again]["invalid"]
        declare = f"`ceo.py serves --declare {root}=finishes|part`"
        self.assertEqual(invalid(last=""), ("finishes", ""), "a later order does not inherit the word")
        ends, why = invalid()
        self.assertEqual(ends, "finishes", "the first word given does not stand")
        self.assertIn(f"it says `part` where `{revised}`, an order it continues, says `finishes`", why)
        ends, why = invalid(key="a", last=" finishes")
        self.assertIsNone(ends, "a word about another step counted for the root's")
        self.assertIn(declare, why)
        self.assertEqual(invalid(last=" finishes"), ("finishes", ""))
        self.file({"orders/004-second.md": order("Second", head("", "b", " finishes"))}, "second")
        self.merged("003-again")
        self.assertIn("built already", plan_snapshot(self.repo)["orders"]["orders/004-second.md"]["invalid"])
        (self.run_dir("003-again") / "result.json").unlink()
        self.merged("001-root")
        self.assertNotIn("ends", plan_snapshot(self.repo)["served"]["orders"][again], "a revision gave its word for a root that ran without one")

    def test_a_declaration_the_door_refuses_writes_nothing(self):
        self.file({"intents/live.md": LIVE, "orders/002-first.md": order("First", "Serves: intents/live.md #a finishes"),
                   "orders/003-later.md": order("Later", "Serves: intents/live.md #a"), "orders/005-gone.md": order("Gone", "Serves: intents/live.md #f"),
                   "orders/006-fine.md": order("Fine", "Serves: intents/live.md #b")})
        self.merged("002-first")
        base = self.git("rev-parse", "HEAD")
        for pair, why in (("orders/003-later.md=finishes", "`orders/003-later.md` cannot say so: it finishes `#a`, which `orders/002-first.md` built already"),
                          ("orders/005-gone.md=finishes", "`orders/005-gone.md` cannot say so: it finishes `#f`, which `intents/live.md`'s Map marks dropped")):
            done = self.ceo("serves", "--declare", pair)
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            self.assertIn(why, done.stderr)
        self.assertEqual(self.git("rev-parse", "main"), base, "a refused declaration wrote something")
        for pair in ("orders/003-later.md=part", "orders/006-fine.md=finishes"):
            self.assertEqual(self.ceo("serves", "--declare", pair).returncode, 0, pair)
        self.assertEqual(self.git("rev-list", "--count", f"{base}..main"), "2")


if __name__ == "__main__":
    unittest.main()
