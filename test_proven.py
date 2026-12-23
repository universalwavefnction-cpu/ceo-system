"""A step is ticked by its proof: the kernel runs the finishing order's `Proof:` command on a clean copy of main and records what
it did; `ceo.py proof` runs one by hand and takes no word for it. Unkeyed intents stay as they were."""
import json
import os
import subprocess
import unittest
from unittest.mock import patch

import board
import book_check
import book_count
import ceo
import ceo_movers
import ceo_trial
import test_ceo
import test_tick

MONEY = ("# Money\n\n## Map\n### Book\n- plans/money.md — the book\n  - Bills are tracked #p1\n  - Reminders are sent #p2\n"
         "- The owner pays a bill from his phone #k1\n")
PLAIN = "# Plain\n\n## Map\n### Only\n- plans/plain.md — plain work\n  - Plain piece #p1\n"
OLD = "# Old\n\n## Map\n### Only\n- plans/old.md — old work\n  - Old piece\n"


STEPS = "# Steps\n\n## Map\n### Now\n- plans/steps.md — steps\n  - First #a\n  - Second #b\n"


def order(title, said="", proof=""):
    text = test_ceo.order_text("test -f built", title=title)
    return text.replace("\n## Goal", f"\n\nServes: {said}\n" + f"Proof: {proof}\n" * bool(proof) + "\n## Goal", 1) if said else text


def round_(title, parent, own=""):
    return (f"# {title}: round 2, its review's findings fixed\n\nORDER: {parent[7:10]}\nROUND: 2\nREPLACES: {parent}\n{own}\n"
            + test_ceo.order_text("test -f built", title="")[1:])


class Proven(test_tick.TickCase):
    def file(self, files, message="filed"):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def land(self, *slugs):  # each order merged by a commit on main made now
        self.git("commit", "-q", "--allow-empty", "-m", "landed " + " ".join(slugs))
        for slug in slugs:
            run = self.repo / ".ceo" / "runs" / slug
            run.mkdir(parents=True, exist_ok=True)
            (run / "result.json").write_text(json.dumps(dict(order=f"orders/{slug}.md", state="done",
                                                             merged=self.git("rev-parse", "HEAD"))))

    def entry(self, intent):
        done = self.ceo("board", "--name", "x", "--host", "here")
        self.assertEqual(done.returncode, 0, done.stderr)
        return next(one for one in json.loads(done.stdout)["maps"] if one["intent"] == intent)

    def rows(self, intent="intents/steps.md"):
        found = subprocess.run(["git", "show", f"main:{intent[:-3]}.proof"], cwd=self.repo, env=self.env, capture_output=True, text=True)
        return [json.loads(line) for line in found.stdout.splitlines()] if found.returncode == 0 else []

    def steps(self):  # what the book counts, each step's (state, why, proven), and that the checker's records recount the same
        done = self.ceo("board", "--name", "x", "--host", "here")
        self.assertEqual(done.returncode, 0, done.stderr)
        one = next(i for i in json.loads(done.stdout)["book"]["intents"] if i["intent"] == "intents/steps.md")
        with patch.dict(os.environ, self.env):
            snap, main = ceo.plan_snapshot(self.repo), self.git("rev-parse", "main")
            given = book_check.records(self.repo, main, [one], snap["orders"], snap["served"]["orders"])
        rows = {p: dict(row, text=row["header"], reviewed=False, **{k: (hit[1] if (hit := rule.search(row["header"])) else "") for k, rule in (
            ("replaces", book_count.REPLACES), ("revises", book_count.REVISES))}) for p, row in given["orders"].items()}
        again = book_count.count_intents(rows, given["intents"], strict=False)["intents/steps.md"]
        self.assertEqual(again, {k: one[k] for k in ("merged", "planned")}, "a recount from the checker's records disagrees with the book")
        return (one["built"], one["merged"], one["planned"]), {s["key"]: (s["state"], s.get("why"), s.get("proven")) for s in one["steps"]}

    def prove(self):  # what the tick starts, run to its end here: the (key, result) of each row it added, and the stops a pass hands on
        before = len(self.rows())
        done = self.ceo("proof", "--due", "--timeout", "60")
        self.assertEqual(done.returncode, 0, done.stderr)
        with patch.dict(os.environ, self.env):
            due = ceo_trial.due_proofs(self.repo)
            stops = [stop for stop in ceo_movers.broken(self.repo) if stop["slug"].startswith("proof-")]
            self.assertEqual(ceo_movers.broken(self.repo), [], "a stop outlives the pass that read it")
        self.assertEqual(due, [], "a proof just run is still due")
        return [(row["key"], row["result"]) for row in self.rows()[before:]], stops

    def closed(self, intent):
        found = subprocess.run(["git", "show", f"main:{intent[:-3]}.closed"], cwd=self.repo, env=self.env, capture_output=True, text=True)
        return found.stdout if found.returncode == 0 else None

    def money(self):
        self.file({"intents/money.md": MONEY, "plans/money.md": "# Money\n- orders/001-bills-are-tracked.md\n- orders/002-reminders-are-sent.md\n",
                   "orders/001-bills-are-tracked.md": order("Bills are tracked", "intents/money.md #p1"),
                   "orders/002-reminders-are-sent.md": order("Reminders are sent", "intents/money.md #p2")})
        self.land("001-bills-are-tracked", "002-reminders-are-sent")

    def test_an_unkeyed_intent_keeps_a_trailing_key_in_its_words_and_takes_no_proof(self):
        lines = "- Phone \u2014 pays from his phone #k1\n- Card payment #k2\n"
        self.assertEqual([[n[0], n[1], n[-1]] for _, named in ceo.stages(OLD + lines) for n in named][1:],
                         [["Phone", "pays from his phone #k1", ""], ["Card payment #k2", "", ""]])
        self.file({"intents/old.md": OLD + lines, "plans/old.md": "# Old\n- orders/001-old-piece.md\n",
                   "orders/001-old-piece.md": order("Old piece", "on top")})
        self.land("001-old-piece")
        seen = self.entry("intents/old.md")
        self.assertEqual((seen["open"], seen.get("closed"), "phase" in seen), (False, "finished", False))
        tip = self.git("rev-parse", "main")
        self.assertEqual(self.ceo("proof", "intents/old.md", "#k2", "true").returncode, 2, "ceo.py proof took an unkeyed intent")
        self.assertEqual(self.git("rev-parse", "main"), tip)

    def test_proof_refusals_duplicate_or_missing_keys_and_hand_and_mock_landings(self):
        tricky = ("# Tricky\n\n## Map\n### First\n- plans/t.md — work\n  - Hand piece #p1\n  - Mock piece #p2\n"
                  "- No key proof\n- Shared with piece #p1\n- Twin proof #dup\n- Twin again #dup\n"
                  "### Second\n- Valid proof — checked #k1\n")
        self.assertEqual([(n[0], n[-1]) for _, named in ceo.stages(tricky) for n in named],
                         [("plans/t.md", ""), ("No key proof", ""), ("Shared with piece", "p1"),
                          ("Twin proof", "dup"), ("Twin again", "dup"), ("Valid proof", "k1")])
        # Stage Second has no plan yet, so its state is ahead. Give Second a plan with a hand-landed piece.
        tricky += "- plans/t2.md — second\n  - Second hand #p3\n"
        self.file({"intents/tricky.md": tricky,
                   "intents/unkeyed.md": "# Unkeyed\n\n## Map\n### One\n- plans/u.md\n  - Plain\n- Only proof #k9\n",
                   "plans/t.md": "# T\n- orders/001-hand.md\n- orders/002-mock.md\n",
                   "plans/t2.md": "# T2\n- orders/003-hand2.md\n- orders/004-cut.md\n",
                   "orders/001-hand.md": order("Hand piece", "intents/tricky.md #p1"),
                   "orders/002-mock.md": order("Mock piece", "intents/tricky.md #p2"),
                   "orders/003-hand2.md": order("Second hand", "intents/tricky.md #p3"),
                   "orders/004-cut.md": order("Cut extra", "intents/tricky.md on top"),
                   "orders/004-cut.cut": "Cut.\n"})
        (self.repo / ".ceo" / "landed-by-hand").mkdir(parents=True)
        (self.repo / ".ceo" / "landed-by-hand" / "001-hand").write_text("")
        (self.repo / ".ceo" / "landed-by-hand" / "003-hand2").write_text("")
        (self.repo / ".ceo" / "runs" / "002-mock").mkdir(parents=True)
        (self.repo / ".ceo" / "runs" / "002-mock" / "result.json").write_text(
            json.dumps(dict(order="orders/002-mock.md", state="done", mocks=[{}], picked=1, branch="b")))
        tip = self.git("rev-parse", "main")
        good = ("intents/tricky.md", "#k1")
        for args in (("intents/missing.md", "#k1", "true"), ("intents/unkeyed.md", "#k9", "true"), ("intents/tricky.md", "k1", "true"),
                     ("intents/tricky.md", "#gone", "true"), ("intents/tricky.md", "#p1", "true"), ("intents/tricky.md", "#dup", "true"),
                     (), ("intents/tricky.md",), good, (*good, ""), (*good, "   "), (*good, "two\nlines"), (*good, "test", "-f", "x"),
                     (*good, "passed"), (*good, "passed", "by hand"), (*good, "passed by hand"), (*good, "failed", "by hand")):
            done = self.ceo("proof", *args)
            self.assertEqual(done.returncode, 2, (args, done.stdout, done.stderr))
        self.assertEqual(self.git("rev-parse", "main"), tip, "a refused proof command recorded on main")
        self.assertEqual(self.ceo("proof", *good, "true " + "é" * 300).returncode, 0)
        seen = self.entry("intents/tricky.md")
        self.assertEqual([(p["line"], p["state"]) for p in seen["stages"][0]["proof"]],
                         [("No key proof", "not yet run"), ("Shared with piece", "not yet run"),
                          ("Twin proof", "not yet run"), ("Twin again", "not yet run")])
        self.assertEqual(seen["stages"][1]["proof"][0]["state"], "passed")
        main, _, intents, home = ceo.open_intents(self.repo)
        self.assertIn("intents/tricky.md", board.unfinished(self.repo, main, home, intents))

    def test_a_step_ticks_once_its_command_passed_on_main_and_a_failure_is_told_and_run_once(self):
        a, b = "test -f ok.txt && test ! -e left && touch left", "echo looking; test -f fixed.txt || { echo no fix; echo; false; }"
        self.file({"intents/steps.md": STEPS, "plans/steps.md": "# Steps\n- orders/001-a.md\n- orders/002-b.md\n", "ok.txt": "ok\n",
                   "orders/001-a.md": order("A", "intents/steps.md #a finishes", a), "orders/002-b.md": order("B", "intents/steps.md #b finishes", b)})
        self.assertEqual(self.prove(), ([], []), "a proof ran before its order merged")
        self.land("001-a", "002-b")
        (self.repo / "fixed.txt").write_text("not on main\n")  # what the folder holds beside main proves nothing
        self.assertEqual(self.steps(), ((0, 0, 2), {"#a": ("building", None, None), "#b": ("building", None, None)}), "a merge alone ticked a step")
        tested = self.git("rev-parse", "main")
        ran, stops = self.prove()
        self.assertEqual(ran, [("#a", "passed"), ("#b", "failed")])
        (self.repo / "fixed.txt").unlink()
        self.assertEqual([{k: v for k, v in row.items() if k != "at"} for row in self.rows()][0], dict(key="#a", result="passed", proof=a, main=tested))
        self.assertEqual((self.rows()[1]["said"], self.rows()[1]["proof"]), ("no fix", b), "the failure does not keep its last line")
        self.assertEqual(self.steps(), ((1, 1, 2), {"#a": ("built", None, True), "#b": ("stuck", "unfinished", None)}))
        self.assertEqual([(stop["slug"], stop["state"]) for stop in stops], [("proof-steps-b", "idle")], "a failed proof does not wake the decider")
        self.assertIn("no fix", stops[0]["said"])
        self.file({"intents/other.md": "# Other\n"}, "a record moves main")
        self.assertEqual(self.prove(), ([], stops), "a failure ran again, or is told as another, where records alone moved main")
        done = self.ceo("proof", "intents/steps.md", "#b", b)
        self.assertEqual((done.returncode, len(self.rows())), (1, 2), "the same failure on the same work is recorded twice")
        self.assertEqual(self.ceo("proof", "intents/steps.md", "#b", "true").returncode, 0)
        self.assertEqual((self.steps()[1]["#b"], self.prove()), (("stuck", "unfinished", None), ([], stops)), "another command passed for the step's own")
        self.file({"intents/steps.proof": subprocess.run(["git", "show", "main:intents/steps.proof"], cwd=self.repo, env=self.env, capture_output=True, text=True).stdout
                   + json.dumps(dict(self.rows()[0], key=["#b"], proof=[b])) + "\n[]\nnot a row\n"}, "rows no reader can take")
        self.assertEqual(self.steps()[1]["#b"], ("stuck", "unfinished", None))
        self.git("revert", "--no-edit", "HEAD")
        self.file({"orders/003-mend.md": order("Mend", "intents/steps.md #b part")}, "file the mend")
        self.assertEqual((self.prove(), self.steps()[1]["#b"]), (([], []), ("building", None, None)), "a mend at work still wakes the decider")
        self.land("003-mend")
        ran, again = self.prove()
        self.assertEqual((ran, len(again), again == stops), ([("#b", "failed")], 1, False), "the mend's merge did not run the proof again and tell it")
        self.file({"fixed.txt": "ok\n"}, "the fix")
        self.assertEqual(self.prove(), ([("#b", "passed")], []))
        self.assertEqual(self.steps(), ((2, 3, 3), {"#a": ("built", None, True), "#b": ("built", None, True)}))
        self.file({"orders/004-more.md": order("More", "intents/steps.md #a part")}, "more of a")
        self.assertEqual(self.steps()[1]["#a"], ("building", None, None), "a step stays ticked while an order of it is open")
        self.land("004-more")
        self.assertEqual(self.steps()[1]["#a"], ("building", None, None), "a pass from before the step's last merge still ticks it")
        self.assertEqual(self.prove(), ([("#a", "passed")], []))
        self.assertEqual(self.steps()[1]["#a"], ("built", None, True))

    def test_a_built_intent_says_each_proof_line_it_waits_for_and_for_whom(self):
        lines = "- Seen — on his phone #q1\n- Twin #dup\n- Twin again #dup\n- No key\n-  \n- Fast #q2\n"
        self.file({"intents/steps.md": STEPS + lines, "ok.txt": "ok\n", "orders/001-a.md": order("A", "intents/steps.md #a finishes"),
                   "orders/002-b.md": order("B", "intents/steps.md #b finishes")})
        path = "intents/steps.md"

        def waits():  # the book's words for it, None once it carries none, as (key, line, state, mover, said)
            done = self.ceo("board", "--name", "x", "--host", "here")
            self.assertEqual(done.returncode, 0, done.stderr)
            one = next(i for i in json.loads(done.stdout)["book"]["intents"] if i["intent"] == path)
            for line in one.get("unproven", ()):
                self.assertEqual(list(line), ["key", "line", "state", "mover", "said"])
            return [tuple(line.values()) for line in one["unproven"]] if "unproven" in one else None
        self.land("001-a")
        self.assertEqual(self.ceo("proof", path, "#q2", "test -f gone.txt").returncode, 1)
        self.assertEqual(self.ceo("proof", path, "#q2", "echo slow; test -f ok.txt && false").returncode, 1)  # the last named counts
        self.assertEqual((waits(), self.prove()), (None, ([], [])), "an intent with a step still open says it waits for its proof, or runs it")
        self.land("002-b")
        rest = [("#dup", "Twin", "not yet run", "ceo", ""), ("#dup", "Twin again", "not yet run", "ceo", ""), ("", "No key", "not yet run", "ceo", "")]
        seen = ("#q1", "Seen", "not yet run", "ceo", "")
        self.assertEqual(waits(), [seen, *rest, ("#q2", "Fast", "not yet run", "kernel", "")], "the command did not outlive the run from before the merge")
        ran, stops = self.prove()
        self.assertEqual((ran, self.rows()[-1]["proof"], [stop["slug"] for stop in stops]), ([("#q2", "failed")], "echo slow; test -f ok.txt && false", ["proof-steps-q2"]))
        self.assertIn("An order that serves `intents/steps.md` on top mends it", stops[0]["said"])
        failed = ("#q2", "Fast", "failed", "ceo", "slow")
        self.assertEqual(waits(), [seen, *rest, failed])
        self.assertEqual(self.ceo("need", "taste", "Look at it once", "--intent", path).returncode, 0)
        owner = [(*line[:3], "owner", "") for line in (seen, *rest)]
        self.assertEqual(waits(), [*owner, failed], "a line with no command does not wait for the owner his taste need asks, or a failed one does")
        self.file({"faster.txt": "ok\n"}, "main changes")
        self.assertEqual(waits(), [*owner, (*failed[:3], "kernel", "slow")], "a failure main moved on from does not wait for its next run")
        self.file({"orders/003-mend.md": order("Mend", f"{path} on top")}, "file the mend")
        self.assertEqual((waits(), self.prove()), (None, ([], [])), "an intent with an order at work says it waits for its proof")
        self.land("003-mend")
        self.assertEqual(waits(), [*owner, ("#q2", "Fast", "not yet run", "kernel", "")])
        self.assertEqual(self.ceo("proof", path, "#q2", "test -f ok.txt").returncode, 0)
        self.assertEqual(waits(), owner)
        with patch.dict(os.environ, self.env):
            main, _, intents, home = ceo.open_intents(self.repo)
            self.assertIn(path, board.unfinished(self.repo, main, home, intents), "the idle wake does not see it")

    def test_a_proof_runs_bounded_without_the_kernels_credentials_and_one_at_a_time(self):
        self.file({"intents/steps.md": STEPS + "- Seen whole #k1\n"})
        env = {**self.env, "GH_TOKEN": "kept", "GITHUB_TOKEN": "kept"}
        self.assertEqual(self.ceo("proof", "intents/steps.md", "#k1", 'test -z "$GH_TOKEN$GITHUB_TOKEN"', env=env).returncode, 0, "a proof saw a credential")
        done = self.ceo("proof", "intents/steps.md", "#a", "echo at it; sleep 300", "--timeout", "1")
        self.assertEqual((done.returncode, self.rows()[-1]["result"], self.rows()[-1]["said"]), (1, "failed", "it ran past its 1 s: at it"))
        held = ceo.claim(self.repo / ".ceo" / "trials" / "proofs")
        self.addCleanup(os.close, held)
        self.assertFalse(ceo_trial.detached(self.repo, "proofs", "proof", "--due"), "a second run started beside the first")

    def test_the_header_line_is_one_command_that_only_a_finishing_order_gives_and_its_rounds_inherit(self):
        for said in ("Proof:", "Proof:   ", "Proof: true\nProof: false", "Proof: a\0b"):
            with self.subTest(said), self.assertRaisesRegex(ceo.Refused, "`Proof:` must be one shell command"):
                ceo.parse_order(order("A", f"on top\n{said}"))
        self.assertEqual(len(ceo.parse_order(order("A", "on top", "true") + "\nProof:\n")), 3, "a line below the header was read as its proof")
        self.file({"intents/steps.md": STEPS, "orders/001-a.md": order("A", "intents/steps.md #a finishes", "test -f a"),
                   "orders/001-round-2.md": round_("A", "orders/001-a.md"),
                   "orders/002-b.md": order("B", "intents/steps.md #b finishes", "test -f b"),
                   "orders/002-round-2.md": round_("B", "orders/002-b.md", "Proof: test -f b2\n"),
                   "orders/003-part.md": order("Part", "intents/steps.md #a part", "true"),
                   "orders/004-top.md": order("Top", "intents/steps.md on top", "true"),
                   "orders/005-none.md": order("None", "intents/steps.md #a finishes")})
        snap = ceo.plan_snapshot(self.repo)
        self.assertEqual({p[7:-3]: a["proof"] for p, a in snap["served"]["orders"].items() if "proof" in a},
                         {"001-a": "test -f a", "001-round-2": "test -f a", "002-b": "test -f b", "002-round-2": "test -f b2"})
        self.assertEqual({p[7:-3] for p, o in snap["orders"].items() if "which only an order that finishes a step may" in o["invalid"]}, {"003-part", "004-top"})

    def test_unrunnable_proof_and_shared_stage_keys_are_refused_and_due_refusal_leaves_a_row(self):
        for said in ("Proof: passed", "Proof: passed by test", "Proof: failed"):
            with self.subTest(said), self.assertRaisesRegex(ceo.Refused, "a result is never given by hand"):
                ceo.parse_order(order("A", f"intents/steps.md #a finishes\n{said}"))
        self.file({"intents/steps.md": STEPS + "- Shared with b #b\n- Stage only #k1\n",
                   "plans/steps.md": "# Steps\n- orders/001-a.md\n- orders/002-b.md\n",
                   "orders/001-a.md": order("A", "intents/steps.md #a finishes", "passed by test"),
                   "orders/001-round-2.md": round_("A", "orders/001-a.md"),
                   "orders/002-b.md": order("B", "intents/steps.md #b finishes", "true"),
                   "orders/003-stage.md": order("Stage", "intents/steps.md #k1 finishes", "true"),
                   "orders/004-override.md": order("Override", "intents/steps.md #a finishes", "failed"),
                   "orders/004-round-2.md": round_("Override", "orders/004-override.md", "Proof: true\n")})
        snap = ceo.plan_snapshot(self.repo)
        dec = ceo.decide_plans(snap)
        for path, snippet in (("orders/001-a.md", "a result is never given by hand"),
                              ("orders/001-round-2.md", "a result is never given by hand"),
                              ("orders/002-b.md", "holds on 2 lines"),
                              ("orders/003-stage.md", "no line of `intents/steps.md`'s Map holds")):
            self.assertFalse(snap["orders"][path]["valid"], path)
            self.assertIn(snippet, snap["orders"][path]["invalid"], path)
            self.assertNotIn(path, dec["start"], path)
        self.assertTrue(snap["orders"]["orders/004-round-2.md"]["valid"])
        self.file({"orders/004-round-2.cut": "Cut.\n"})
        self.land("001-round-2")
        ran, stops = self.prove()
        self.assertEqual(ran, [("#a", "failed")])
        self.assertIn("a result is never given by hand", self.rows()[-1]["said"])
        self.assertEqual(self.steps()[1]["#a"], ("stuck", "unfinished", None))
        self.assertEqual([stop["slug"] for stop in stops], ["proof-steps-a"])
        self.assertEqual(self.prove(), ([], stops))

    def test_a_step_keeps_its_merged_order_and_says_why_it_stands_while_other_map_lines_hold_its_key(self):
        book_says = lambda: {s["text"]: (s["state"], s.get("why"), [o["number"] for o in s["orders"]]) for i in json.loads(
            self.ceo("board", "--name", "x", "--host", "here").stdout)["book"]["intents"] for s in i["steps"]}
        self.file({"intents/steps.md": STEPS, "plans/steps.md": "# Steps\n- orders/001-a.md\n- orders/002-b.md\n", "ok.txt": "ok\n",
                   "orders/001-a.md": order("A", "intents/steps.md #a finishes", "test -f ok.txt"),
                   "orders/002-b.md": order("B", "intents/steps.md #b finishes")})
        self.land("001-a", "002-b")
        self.assertEqual(self.prove(), ([("#a", "passed")], []))
        built = {"First": ("built", None, ["001"]), "Second": ("built", None, ["002"])}
        self.assertEqual(book_says(), built)
        # A second step takes each key: nothing tells which one a merge built, so neither is ticked and none loses its order.
        self.file({"intents/steps.md": STEPS + "  - Third #a\n  - Fourth #b\n"}, "keys given twice")
        ran, stops = self.prove()
        self.assertEqual(ran, [("#a", "failed")], "one shared key is not refused once")
        self.assertIn("#a is not a key held once", self.rows()[-1]["said"])
        self.assertEqual([stop["slug"] for stop in stops], ["proof-steps-a"])
        self.assertIn("Give each of those lines a key of its own", stops[0]["said"])
        self.assertEqual(book_says(), {name: ("stuck", "record", [number]) for name, number in (
            ("First", "001"), ("Second", "002"), ("Third", "001"), ("Fourth", "002"))})
        self.steps()  # a recount agrees with the book
        self.file({"more.txt": "more\n"}, "main changes")
        self.assertEqual(self.prove(), ([], stops), "a key still shared is refused again")
        # A stage's proof line takes them instead: the merge still built the step, but its own proof cannot run.
        self.file({"intents/steps.md": STEPS + "- Seen #a\n- Tried #b\n"}, "keys shared with proof lines")
        self.assertEqual(self.prove(), ([], stops))
        self.assertEqual(book_says(), {"First": ("stuck", "record", ["001"]), "Second": ("built", None, ["002"])})
        # Keys held once again: the refusal no longer counts, and the pass from before it does.
        self.file({"intents/steps.md": STEPS + "- Seen #k1\n- Tried #k2\n"}, "the keys mended")
        self.assertEqual((self.prove(), book_says()), (([], []), built), "a mended key still stands refused")


if __name__ == "__main__":
    unittest.main()
