"""Each stuck step in the book names its reason (`why`) and who moves it (`mover`) from records alone, and the
session hand-off prints each stuck step as its reason's sentence and never the bare word."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

import book
from test_ceo import hand, order_text
from test_tick import TickCase

KERNEL = Path(book.__file__).resolve().parent
SAYS = {
    "record": ("ceo", "built, but its record does not count it: the CEO mends the record"),
    "stopped": ("ceo", "its work cannot start or is held: the CEO moves it on"),
    "unfinished": ("ceo", "no order that finishes it is at work: the CEO files or declares one"),
    "answer": ("owner", "no order that finishes it is at work: it waits on the owner's answer"),
    "unnamed": ("ceo", "it fits none of the book's reasons: the CEO looks into it"),
}
LIVE = (
    "# Live\n\n## Map\n### Now\n- plans/live.md — the work\n"
    "  - Finished by hand #a\n  - Its finishing order failed #b\n"
    "  - Its finishing order was cut #c\n  - Its finishing order is past its tries #d\n"
    "  - Only parts landed #e\n  - Finished by a picked mock #f\n"
    "  - Built by its finishing order #g\n  - Its finishing order is queued #h\n"
    "  - Nothing filed #i\n"
)
ASKS = "# Asks\n\n## Map\n### Now\n- plans/asks.md — asked\n  - Waits on the owner's pick #a\n"
LOOKS = "# Looks\n\n## Map\n### Now\n- plans/looks.md — looked at\n  - Waits on the CEO, though the owner owes a look #a\n"
STEP = ["key", "text", "state", "orders"]
ORDER = ["number", "title", "state", "ends", "commit", "merged_at"]


def order(title, said):
    return order_text("test -f built", title=title).replace("\n## Goal", f"\nServes: {said}\n\n## Goal", 1)


class Why(TickCase):
    def file(self, files):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "filed")

    def result(self, slug, **said):
        self.run_dir(slug).mkdir(parents=True, exist_ok=True)
        (self.run_dir(slug) / "result.json").write_text(json.dumps(said))

    def hand_lines(self, got_book):
        home = self.tmp / "hand-home"
        (home / "board").mkdir(parents=True, exist_ok=True)
        (home / "fleet.json").write_text(json.dumps({"ceos": [{"name": "repo", "host": "vps", "folder": str(self.repo)}]}))
        (home / "board" / "repo.json").write_text(json.dumps({"ceo": "repo", "host": "vps", "time": "2026-12-12T12:00:00+00:00", "book": got_book}))
        hand = subprocess.run([sys.executable, str(KERNEL / "tools" / "hand.py")], input=json.dumps({"cwd": str(self.repo)}),
                              capture_output=True, text=True, env={**self.env, "CEO_HOME": str(home)}, timeout=60)
        self.assertEqual(hand.returncode, 0, hand.stderr)
        return hand.stdout

    def test_each_stuck_step_names_its_reason_and_who_moves_it_from_records_alone(self):
        self.file({
            "intents/live.md": LIVE, "intents/asks.md": ASKS, "intents/looks.md": LOOKS,
            "plans/looks.md": "# Looks\n- orders/012-looks.md\n",
            "plans/live.md": "# Live\n- orders/001-a.md\n- orders/005-c-finish.md\n",
            "plans/asks.md": "# Asks\n- orders/011-asks.md\n",
            "orders/001-a.md": order("A", "intents/live.md #a finishes"),
            "orders/002-b-part.md": order("B part", "intents/live.md #b part"),
            "orders/003-b-finish.md": order("B finish", "intents/live.md #b finishes"),
            "orders/004-c-part.md": order("C part", "intents/live.md #c part"),
            "orders/005-c-finish.md": order("C finish", "intents/live.md #c finishes"),
            "orders/005-c-finish.cut": "Spent.\n",
            "orders/006-d.md": order("D", "intents/live.md #d finishes"),
            "orders/006-round-4.md": (
                "# D: round 4, its review's findings fixed\n\nORDER: 006\nROUND: 4\nREPLACES: orders/006-d.md\n\n"
                + order_text("test -f built", title="")[1:]
            ),
            "orders/007-e.md": order("Landed by hand, cut, held and waiting on the owner's answer", "intents/live.md #e part"),
            "orders/008-f.md": order("F", "intents/live.md #f finishes"),
            "orders/009-g.md": order("G", "intents/live.md #g finishes"),
            "orders/010-h.md": order("H", "intents/live.md #h finishes"),
            "orders/011-asks.md": order("Asks part", "intents/asks.md #a part"),
            "orders/012-looks.md": order("Looks part", "intents/looks.md #a part"),
        })
        base = self.git("rev-parse", "HEAD")
        for slug in ("002-b-part", "004-c-part", "007-e", "009-g", "011-asks", "012-looks"):
            self.result(slug, state="done", merged=base)
        self.result("003-b-finish", state="failed")
        self.result("006-d", state="failed")
        self.result("008-f", state="done", mocks=["a", "b"], picked="a", branch="order/008-f")
        (self.repo / ".ceo" / "landed-by-hand").mkdir(parents=True, exist_ok=True)
        (self.repo / ".ceo" / "landed-by-hand" / "001-a").write_text("")
        for args in (
            ("taste", "Pick a bank for `intents/live.md` #e, or `intents/asks.md`"),
            ("taste", "Pick a bank", "--intent", "intents/asks.md"),
            hand(self, "Try the shop", "--intent", "intents/looks.md")[1:],
            ("blocker", "Sign the shop in", "--intent", "intents/looks.md"),
        ):
            done = self.ceo("need", *args)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        done = self.ceo("board", "--name", "repo", "--host", "vps")
        self.assertEqual(done.returncode, 0, done.stderr)
        got = json.loads(done.stdout)["book"]
        by = {i["intent"]: i for i in got["intents"]}
        said = lambda one: {s["key"]: (s["state"], s.get("why"), s.get("mover")) for s in one["steps"]}
        self.assertEqual(
            said(by["intents/live.md"]),
            {
                "#a": ("stuck", "record", "ceo"),
                "#b": ("stuck", "stopped", "ceo"),
                "#c": ("stuck", "unfinished", "ceo"),
                "#d": ("stuck", "stopped", "ceo"),
                "#e": ("stuck", "unfinished", "ceo"),
                "#f": ("stuck", "unnamed", "ceo"),
                "#g": ("built", None, None),
                "#h": ("building", None, None),
                "#i": ("not started", None, None),
            },
            "a stuck step does not carry the reason its records give, a need's or an order's words chose one, or a step that is not stuck carries one",
        )
        self.assertEqual(
            said(by["intents/asks.md"]),
            {"#a": ("stuck", "answer", "owner")},
            "a step no order finishes, whose intent an open word need names by its field, does not wait on the owner",
        )
        self.assertEqual(
            said(by["intents/looks.md"]),
            {"#a": ("stuck", "unfinished", "ceo")},
            "an open eye or login need made a step no order finishes wait on the owner's answer",
        )
        for one in by.values():
            for s in one["steps"]:
                self.assertEqual(
                    list(s),
                    STEP[:3] + {"stuck": ["why", "mover"], "built": ["proven"]}.get(s["state"], []) + STEP[3:],
                    f"a step's keys are not as settled: {s}",
                )
                self.assertTrue(all(list(o) == ORDER + ["why"] * (o["state"] == "cannot start") + ["behind"] * (o["state"] not in ("landed", "cut")) for o in s["orders"]), f"an order row's keys changed: {s['orders']}")
        live = by["intents/live.md"]
        self.assertIs(next(s for s in live["steps"] if s["key"] == "#g")["proven"], False, "a step no command proved reads proven")
        self.assertEqual((live["state"], live["percent"], live["built"], live["total"]), ("building", 11, 1, 9), "the counting moved: what counts as built changed")
        self.assertEqual((got["percent"], got["built"], got["total"]), (9, 1, 11), "the project's figures moved")

    def test_a_merge_main_does_not_hold_reads_record_and_a_row_no_reason_names_reads_unnamed(self):
        rows = [
            dict(number="001", title="A", state="landed", how="merged", piece="#a", merged_at="2026-12-01T00:00:00+00:00", commit=None),
            dict(number="002", title="B", state="waiting for a new word", piece="#b", merged_at=None, commit=None),
            dict(number="003", title="C", state="landed", how="by hand", piece="#c", merged_at=None, commit=None),
        ]
        status = {
            "main": "", "bugs": None,
            "maps": [{"intent": "intents/x.md", "title": "X", "open": True, "stages": [
                {"pieces": [{"key": f"#{k}", "line": k.upper()} for k in "abc"], "orders": rows}
            ]}],
        }
        served = {
            "orders/001-a.md": {"serves": "line", "intent": "intents/x.md", "line": "#a", "ends": "finishes"},
            "orders/002-b.md": {"serves": "line", "intent": "intents/x.md", "line": "#b", "ends": "finishes"},
            "orders/003-c.md": {"serves": "line", "intent": "intents/x.md", "line": "#c", "ends": "part"},
        }
        got = book.page(self.repo, status, served)["book"]
        self.assertEqual(
            [(s["key"], s["state"], s.get("why"), s.get("mover")) for s in got["intents"][0]["steps"]],
            [("#a", "stuck", "record", "ceo"), ("#b", "stuck", "unnamed", "ceo"), ("#c", "stuck", "unfinished", "ceo")],
            "a finishing merge main does not hold is not a record to mend, a row no reason names fell back to a named reason, or a part landed by hand counted as finishing",
        )
        self.assertEqual([f["kind"] for f in got["unbooked"]], ["built without merge"], "the fact outside the book is gone")
        self.assertEqual((got["built"], got["intents"][0]["state"]), (0, "stuck"))

    def test_the_hand_off_prints_each_stuck_steps_sentence_and_never_the_bare_word(self):
        steps = [dict(key=f"#{k}", text=f"Step {k}", state="stuck", why=code, mover=SAYS[code][0], orders=[]) for k, code in zip("abcde", SAYS)]
        steps += [
            dict(key="#f", text="Step f", state="stuck", why="zzz", mover="ceo", orders=[]),
            dict(key="#g", text="Step g", state="stuck", orders=[dict(number="070", title="G", state="held", ends="finishes", commit=None, merged_at=None)]),
            dict(key="#h", text="Step h", state="built", orders=[]),
        ]
        got = dict(
            percent=0, built=1, total=8, says=None, age=None, needs=[], unbooked=[],
            fixes=dict(built=0, building=0, stuck=0),
            intents=[dict(intent="intents/x.md", title="X", percent=12, built=1, total=8, merged=1, planned=8, state="stuck", steps=steps)],
        )
        stdout = self.hand_lines(got)
        lines = [line for line in stdout.splitlines() if line.startswith("  - #")]
        self.assertEqual(
            lines,
            [f"  - #{k} Step {k}: {SAYS[code][1]}" for k, code in zip("abcde", SAYS)]
            + [f"  - #f Step f: {SAYS['unnamed'][1]}", f"  - #g Step g: {SAYS['unnamed'][1]}; 070 held finishes", "  - #h Step h: built"],
            "the hand-off does not print each stuck step's sentence, or prints a step outside the five as anything but the unnamed one",
        )
        self.assertNotIn(": stuck", "\n".join(lines))
        self.assertIn("- X (intents/x.md): stuck, 1 of 8 orders merged", stdout)

    def test_rule_order_whole_word_matching_need_closure_and_malformed_hand_off_why(self):
        rows = [
            # #a: record (by hand finish) beats stopped (held) and answer
            dict(number="001", title="A1", state="landed", how="by hand", piece="#a", merged_at=None, commit=None),
            dict(number="002", title="A2", state="held", piece="#a", merged_at=None, commit=None),
            # #b: record (bad merge) beats stopped (held)
            dict(number="003", title="B1", state="landed", how="merged", piece="#b", merged_at="2026-12-01T00:00:00+00:00", commit=None),
            dict(number="004", title="B2", state="held", piece="#b", merged_at=None, commit=None),
            # #c: stopped (cannot start) beats answer/unfinished and unnamed (mock finish)
            dict(number="005", title="C1", state="queued", piece="#c", merged_at=None, commit=None),
            dict(number="006", title="C2", state="landed", how="mock", piece="#c", merged_at=None, commit=None),
            # #d: whole-word check — substrings of held/cannot start/landed never match named reasons
            dict(number="007", title="D1", state="held later", piece="#d", merged_at=None, commit=None),
            dict(number="008", title="D2", state="cannot start yet", piece="#d", merged_at=None, commit=None),
            # #e: finishing row with unknown `how` reads unnamed, never record
            dict(number="009", title="E1", state="landed", how="other", piece="#e", merged_at=None, commit=None),
            # #f: part landed alongside an unknown-state part is not all-landed -> unnamed
            dict(number="010", title="F1", state="landed", how="merged", piece="#f", merged_at="2026-12-01T00:00:00+00:00", commit="a" * 40),
            dict(number="011", title="F2", state="landed ", piece="#f", merged_at=None, commit=None),
            # #g: part landed as a picked mock reads answer with word need, unfinished without
            dict(number="012", title="G1", state="landed", how="mock", piece="#g", merged_at=None, commit=None),
        ]
        one = {
            "intent": "intents/x.md", "title": "X", "open": True,
            "stages": [{"pieces": [{"key": f"#{k}", "line": k.upper()} for k in "abcdefg"], "orders": rows}],
        }
        ends = {"001": "finishes", "002": "part", "003": "finishes", "004": "part", "005": "part", "006": "finishes",
                "007": "part", "008": "part", "009": "finishes", "010": "part", "011": "part", "012": "part"}
        with_need = book.tally(one, ends, {"005": "refused"}, needs={"intents/x.md"})
        self.assertEqual(
            [(s["key"], s.get("why"), s.get("mover")) for s in with_need["steps"]],
            [("#a", "record", "ceo"), ("#b", "record", "ceo"), ("#c", "stopped", "ceo"), ("#d", "unnamed", "ceo"),
             ("#e", "unnamed", "ceo"), ("#f", "unnamed", "ceo"), ("#g", "answer", "owner")],
        )
        without_need = book.tally(one, ends, {"005": "refused"})
        self.assertEqual(without_need["steps"][-1]["why"], "unfinished")
        self.assertEqual(without_need["steps"][-1]["mover"], "ceo")
        self.assertEqual(book.tally(one, ends, {"005": "refused"}, needs=None)["steps"][-1]["why"], "unfinished")
        # Closing the open word need flips answer/owner back to unfinished/ceo.
        self.file({"intents/asks.md": ASKS, "plans/asks.md": "# Asks\n- orders/011-asks.md\n",
                   "orders/011-asks.md": order("Asks part", "intents/asks.md #a part")})
        self.result("011-asks", state="done", merged=self.git("rev-parse", "HEAD"))
        self.assertEqual(self.ceo("need", "taste", "Pick one", "--intent", "intents/asks.md").returncode, 0)
        self.assertEqual(self.ceo(*hand(self, "Try too", "--intent", "intents/asks.md")).returncode, 0)
        step = lambda: json.loads(self.ceo("board", "--name", "repo", "--host", "vps").stdout)["book"]["intents"][0]["steps"][0]
        self.assertEqual((step()["why"], step()["mover"]), ("answer", "owner"))
        self.assertEqual(self.ceo("need", "done", "1").returncode, 0)
        self.assertEqual((step()["why"], step()["mover"]), ("unfinished", "ceo"))
        # Non-string `why` in a status file never crashes tools/hand.py and prints unnamed; non-stuck ignores stray `why`.
        odd_steps = [
            dict(key="#a", text="None why", state="stuck", why=None, orders=[]),
            dict(key="#b", text="List why", state="stuck", why=["record"], orders=[]),
            dict(key="#c", text="Dict why", state="stuck", why={"a": 1}, orders=[]),
            dict(key="#d", text="Int why", state="stuck", why=42, orders=[]),
            dict(key="#e", text="Built stray", state="built", why="record", orders=[]),
        ]
        got = dict(
            percent=20, built=1, total=5, says=None, age=None, needs=[], unbooked=[],
            fixes=dict(built=0, building=0, stuck=0),
            intents=[dict(intent="intents/x.md", title="X", percent=20, built=1, total=5, state="stuck", steps=odd_steps)],
        )
        lines = [line for line in self.hand_lines(got).splitlines() if line.startswith("  - #")]
        self.assertEqual(
            lines,
            [f"  - #a None why: {SAYS['unnamed'][1]}", f"  - #b List why: {SAYS['unnamed'][1]}",
             f"  - #c Dict why: {SAYS['unnamed'][1]}", f"  - #d Int why: {SAYS['unnamed'][1]}", "  - #e Built stray: built"],
        )


if __name__ == "__main__":
    unittest.main()
