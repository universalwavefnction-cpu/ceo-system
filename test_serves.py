"""Every order names the intent line it serves: Map keys, header check, lineage answers and the declared word."""
import json
import unittest

from ceo import decide_plans, plan_snapshot, stages
from test_ceo import order_text
from test_tick import TickCase

LIVE = ("# Live\n\n## Map\n### One\n- plans/live.md — the work\n  - First thing #one\n  - Second thing #two\n"
        "  - Twin #dup\n  - Twin again #dup\n")


def order(title, head=""):
    text = order_text("test -f built", title=title)
    return text.replace("\n## Goal", f"\n{head}\n\n## Goal", 1) if head else text


def round_(title, n, parent, own=""):
    return (f"# {title}: round {n}, its review's findings fixed\n\nORDER: {parent[7:10]}\nROUND: {n}\nREPLACES: {parent}\n{own}\n"
            + order_text("test -f built", title="")[1:])


class Serves(TickCase):
    def file(self, files, message="filed"):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def serves(self, *args):
        done = self.ceo("serves", *args)
        self.assertEqual(done.returncode, 0, f"ceo.py serves {' '.join(args)} exited {done.returncode}: {done.stderr}")
        return done.stdout

    def started(self, said):
        return sorted(line.rsplit("/", 1)[1][:-3] for line in said.splitlines() if line.startswith("ceo: started the run of "))

    def test_in_force_an_order_naming_no_line_or_a_missing_one_cannot_start(self):
        good = {"001-stamped": "Serves: intents/live.md #one finishes", "007-bug-1-reproduce": "", "008-on-top": "Serves: on top",
                "009-joined": "Serves: intents/live.md on top"}
        bad = {"002-unstamped": ("", "it names no intent line: neither it nor the order it continues holds a `Serves:` line"),
               "003-no-key": ("Serves: intents/live.md #nope", "it serves `#nope`, which no line of `intents/live.md`'s Map holds"),
               "004-no-intent": ("Serves: intents/gone.md #one", "it serves `intents/gone.md`, which main does not hold"),
               "005-malformed": ("Serves: live #one", "its `Serves:` line is not `intents/<name>.md #<key>`, "
                                 "`intents/<name>.md on top` or `on top`"),
               "006-twice": ("Serves: intents/live.md #one\nServes: intents/live.md #two", "its header holds `Serves:` twice"),
               "010-doubled": ("Serves: intents/live.md #dup", "it serves `#dup`, which `intents/live.md`'s Map holds on 2 lines")}
        files = {"intents/live.md": LIVE, **{f"orders/{s}.md": order(s, h) for s, h in good.items()},
                 **{f"orders/{s}.md": order(s, h) for s, (h, _) in bad.items()},
                 "orders/011-root.md": order("Root", "Serves: intents/live.md #one part"),
                 "orders/011-round-2.md": round_("Root", 2, "orders/011-root.md"),
                 "orders/012-bug-2-fix.md": order("Bug 2: the fix"),
                 "orders/012-round-2.md": round_("Bug 2: the fix", 2, "orders/012-bug-2-fix.md")}
        self.file({**files, "intents/live.md": LIVE.replace(" #one", "").replace(" #two", "").replace(" #dup", "")}, "unkeyed")
        self.assertEqual(decide_plans(plan_snapshot(self.repo))["alone"],
                         sorted(p for p in files if p.startswith("orders/") and not p.endswith(("011-root.md", "012-bug-2-fix.md"))),
                         "an unkeyed project refused an order")
        self.file({"intents/live.md": LIVE}, "keyed")
        said = self.tick("--worker", self.model("build"))
        self.assertEqual(self.started(said), sorted([*good, "011-round-2", "012-round-2"]),
                         "a keyed project started an order whose stamp is wrong, or refused a right one")
        status = (self.repo / "STATUS.md").read_text()
        self.wait_for(lambda: all((self.run_dir(s) / "result.json").exists() for s in [*good, "011-round-2", "012-round-2"]),
                      "the stamped orders ran")
        for slug, (_, why) in bad.items():
            self.assertFalse(self.run_dir(slug).exists(), f"{slug} has a run record though its stamp is wrong")
            self.assertIn(f"- `orders/{slug}.md` is filed and cannot start: {why}: mend it", status)

    def test_rounds_and_revisions_answer_with_their_roots_line_whatever_the_wording(self):
        files = {"intents/live.md": LIVE,
                 "orders/011-first.md": order("First", "Serves: intents/live.md #one"),
                 "orders/011-round-2.md": round_("First", 2, "orders/011-first.md"),
                 "orders/011-round-3.md": round_("First", 3, "orders/011-round-2.md", "Serves: intents/live.md #two"),
                 "orders/012-old-name.md": order("Old name", "Serves: intents/live.md #two"),
                 "orders/013-a-new-title.md": order("A new title", "ORDER: 013\nROUND: 1\nRevises: orders/012-old-name.md"),
                 "orders/014-bug-3-reproduce.md": order("Bug 3: a script"),
                 "orders/014-round-2.md": round_("Bug 3: a script", 2, "orders/014-bug-3-reproduce.md", "Serves: on top"),
                 "orders/015-alone.md": order("Alone", "Serves: on top"),
                 "orders/016-joined.md": order("Joined", "Serves: intents/live.md on top"),
                 "orders/017-none.md": order("None")}
        self.file(files)
        line = lambda key: {"serves": "line", "intent": "intents/live.md", "line": key}
        want = {"in_force": True, "orders": {
            "orders/011-first.md": line("#one"), "orders/011-round-2.md": line("#one"), "orders/011-round-3.md": line("#one"),
            "orders/012-old-name.md": line("#two"), "orders/013-a-new-title.md": line("#two"),
            "orders/014-bug-3-reproduce.md": {"serves": "bug fix", "bug": 3},
            "orders/014-round-2.md": {"serves": "bug fix", "bug": 3},
            "orders/015-alone.md": {"serves": "on top", "intent": None},
            "orders/016-joined.md": {"serves": "on top", "intent": "intents/live.md"},
            "orders/017-none.md": {"serves": None, "why": "it names no intent line: neither it nor the order it continues "
                                                         "holds a `Serves:` line"}}}
        self.assertEqual(json.loads(self.serves()), want, "the kernel's answer is not each order's root's record")
        moved = ("# Live\n\n## Map\n### One\n- plans/live.md — the work\n  - Second thing, said otherwise #two\n"
                 "  - A line added later #zero\n  - Completely different words #one\n  - Twin #dup\n  - Twin again #dup\n")
        self.file({"intents/live.md": moved}, "the map reworded and reordered")
        self.assertEqual(json.loads(self.serves()), want, "an answer moved with the wording or the place of a Map line")

    def test_a_round_or_revision_whose_own_word_disagrees_with_its_firsts_is_refused_saying_which_stands(self):
        stands = ("it says `{}` where `{}`, the first order it continues, says `{}`: `{}` stands, "
                  "so end its `Serves:` line in `{}` or no word, or cut it and file a new order that says `{}`")
        self.file({"intents/live.md": LIVE,
                   "orders/021-first.md": order("First", "Serves: intents/live.md #one finishes"),
                   "orders/021-first.cut": "Continued in 022.\n",
                   "orders/022-revised.md": order("Revised", "ORDER: 022\nROUND: 1\nRevises: orders/021-first.md\n"
                                                             "Serves: intents/live.md #one part"),
                   "orders/023-part.md": order("Part", "Serves: intents/live.md #two part"),
                   "orders/023-round-2.md": round_("Part", 2, "orders/023-part.md", "Serves: intents/live.md #two finishes"),
                   "orders/024-same.md": order("Same", "Serves: intents/live.md #two part"),
                   "orders/024-round-2.md": round_("Same", 2, "orders/024-same.md", "Serves: intents/live.md #two part"),
                   "orders/025-silent.md": order("Silent", "Serves: intents/live.md #two part"),
                   "orders/025-round-2.md": round_("Silent", 2, "orders/025-silent.md")})
        snap = plan_snapshot(self.repo)
        why = {p: o["invalid"] for p, o in snap["orders"].items() if o["invalid"]}
        self.assertEqual(why, {"orders/022-revised.md": stands.format("part", "orders/021-first.md", *["finishes"] * 3, "part"),
                               "orders/023-round-2.md": stands.format("finishes", "orders/023-part.md", *["part"] * 3, "finishes")},
                         "a disagreeing word was taken silently, or an agreeing or absent one refused")
        self.assertEqual(snap["served"]["orders"]["orders/022-revised.md"]["ends"], "finishes", "the first's word no longer stands")
        self.assertEqual(decide_plans(snap)["alone"], ["orders/024-round-2.md", "orders/025-round-2.md"])

    def test_the_one_time_matching_is_gone_and_serves_and_declare_answer_as_before(self):
        live = "# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - First step #a\n  - Second step #b\n"
        self.file({"intents/live.md": live, "plans/live.md": "# Live\n- orders/001-a.md\n- orders/002-b.md\n",
                   "orders/001-a.md": order("First step", "Serves: intents/live.md #a"),
                   "orders/002-b.md": order("Second step", "Serves: intents/live.md #b part")})
        base = self.git("rev-parse", "HEAD")
        for args in (("serves", "--once"), ("serves", "--once", "--pair", "orders/001-a.md=#a")):
            done = self.ceo(*args)
            self.assertEqual(done.returncode, 2, f"{args} was not refused: {done.stdout}{done.stderr}")
            self.assertIn("unrecognized arguments: --once", done.stderr)
        self.assertEqual(self.git("rev-parse", "main"), base, "a refused one-time stamp wrote something")
        self.assertEqual(json.loads(self.serves()), {"in_force": True, "orders": {
            "orders/001-a.md": {"serves": "line", "intent": "intents/live.md", "line": "#a"},
            "orders/002-b.md": {"serves": "line", "intent": "intents/live.md", "line": "#b", "ends": "part"}}})
        self.serves("--declare", "orders/001-a.md=finishes")
        self.assertEqual(self.git("rev-list", "--count", f"{base}..main"), "1")
        self.assertIn("\nServes: intents/live.md #a finishes\n", (self.repo / "orders/001-a.md").read_text())

    def test_key_grammar_parse_order_precedence_and_cycles(self):
        max_key = "a" + "0" * 23
        too_long = max_key + "z"
        tricky = (f"# Tricky\n\n## Map\n### Stage\n- plans/p.md\n  - Number #5\n  - Upper #Foo\n  - Bare #\n"
                  f"  - #alone\n  - Too long #{too_long}\n- department\n  - Dept line #dept\n")
        self.file({"intents/tricky.md": tricky, "orders/001-a.md": order("A")})
        self.assertFalse(json.loads(self.serves())["in_force"], "non-keys or department lines turned the check on")
        self.assertEqual(stages(tricky)[0][1][0][2], ["Number #5", "Upper #Foo", "Bare #", "#alone", f"Too long #{too_long}"])
        keyed = tricky.replace("Number #5", f"Number #5   #{max_key}")
        self.file({"intents/tricky.md": keyed,
                   "orders/002-broken.md": "# Broken\n\n## Goal\nMissing sections.\n",
                   "orders/003-body-line.md": order("Body").replace("## Goal\n", "## Goal\nServes: on top\n"),
                   "orders/004-joined-gone.md": order("Joined gone", "Serves: intents/missing.md on top   \t"),
                   "orders/005-cycle-a.md": order("Cycle A", "REPLACES: orders/005-cycle-b.md"),
                   "orders/005-cycle-b.md": order("Cycle B", f"REPLACES: orders/005-cycle-a.md\nServes: intents/tricky.md #{max_key} part")})
        snap = plan_snapshot(self.repo)
        self.assertIn("## Done when", snap["orders"]["orders/002-broken.md"]["invalid"], "parse_order refusal must win")
        self.assertIn("neither it nor the order it continues", snap["orders"]["orders/003-body-line.md"]["invalid"])
        self.assertEqual(snap["orders"]["orders/004-joined-gone.md"]["invalid"],
                         "it serves `intents/missing.md`, which main does not hold")
        self.assertTrue(snap["orders"]["orders/005-cycle-a.md"]["valid"])


if __name__ == "__main__":
    unittest.main()
