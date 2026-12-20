import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_decisions as decisions
import ceo_status
from test_app import MODEL, NODE, RUN, feed
from test_ceo import order_text
from test_tick import TickCase

spec = importlib.util.spec_from_file_location("phone_line", Path(ceo.__file__).resolve().parent / "ears" / "telegram-line.py")
spec.loader.exec_module(phone := importlib.util.module_from_spec(spec))
OWNER = ["001-asked", "003-echo"]  # what a CEO put to the owner itself, one in the kernel's own opening words
THEIRS = ["002-timed-out", "004-branch", "005-refused", "006-bug-1-reproduce", "007-bug-2-reproduce"]


class NeedYou(TickCase):
    def decide(self, slug, body, timeout=60):
        """slug's stop, decided by this tree's `ceo.py decide` with a CEO command of body."""
        (script := self.tmp / f"{slug}.py").write_text(f"import json, sys, time\nsys.stdin.read()\n{body}\n")
        conf = self.repo / "ceo.toml"
        conf.write_text("".join(line for line in conf.read_text().splitlines(True) if not line.startswith("ceo ="))
                        + "ceo = " + json.dumps(shlex.join([sys.executable, str(script)])) + "\n")
        stall = dict(slug=slug, since=ceo.now(), last_progress=time.time() - 600, state="failed", last_log="")
        (folder := self.repo / ".ceo" / "decisions" / decisions.identity(stall)).mkdir(parents=True)
        ceo.write_json(folder / "stall.json", stall)
        done = self.ceo("decide", decisions.identity(stall), "--timeout", str(timeout))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((self.repo / ".ceo" / "waiting" / f"{slug}.json").exists(), ceo.read_json(folder / "applied.json"))

    def setUp(self):
        super().setUp()
        for slug in sorted(OWNER + THEIRS[:3]):
            self.commit_order(f"{slug}.md", order_text("test -f built", title=f"The {slug} order"))
        for words in ("The total is wrong for two items.", "The badge is blue."):  # bugs 1 and 2, orders 006 and 007
            filed = self.ceo("bug", words)
            self.assertEqual(filed.returncode, 0, filed.stderr)
        (bug := self.repo / "bugs" / "2.md").write_text(bug.read_text() + "\n## Closed\n\nFixed by hand.\n")
        for folder in ("intents", "plans"):  # one open intent, whose map names one plan; two plans it does not name
            (self.repo / folder).mkdir(exist_ok=True)
        (self.repo / "intents" / "live.md").write_text("# Live\n\nOutcome: x.\n\n## Map\n### One\n- plans/named.md — on it\n")
        for name, slug in (("named", "003-echo"), ("owners", "001-asked"), ("theirs", "006-bug-1-reproduce")):
            (self.repo / "plans" / f"{name}.md").write_text(f"# The {name} plan\n- orders/{slug}.md — The {slug} order.\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "bug 2 is closed; an intent and three plans")
        for n, slug in enumerate(THEIRS[3:], 1):  # the bug door's day path on a failed run: a bug whose report is closed too
            (run := self.repo / ".ceo" / "runs" / slug).mkdir(parents=True)
            ceo.write_json(run / "result.json", result := {"order": f"orders/{slug}.md", "title": f"Bug {n}: a script",
                                                          "state": "failed", "ended": ceo.now()})
            ceo.cannot(self.repo, slug, n, result)
        ask = lambda question: (f"print(json.dumps({{'decision': 'ask', 'reason': 'Two customers want opposite totals.', 'question': {question!r}, "
                                f"'pick': 'The short total.', 'why_yours': 'The signed intent names no total.', "
                                f"'kind': 'taste', 'shows': 'drafts/mocks/totals.png'}}))")
        self.decide("001-asked", ask("Which total do the customers see?"))
        self.decide("002-timed-out", "time.sleep(60)", timeout=3)  # the kernel's: it could not apply a CEO's answer
        self.decide("003-echo", ask("How should this stop proceed: ship the short total or the long one?"))
        self.decide("005-refused", "print(json.dumps({'decision': 'explode', 'reason': 'x'}))")  # refused twice
        ceo.wait_on(self.repo, "004-branch", {  # as ensure_pr writes it: a branch to reconcile
            "order": "orders/004-branch.md", "title": "004-branch", "question": "Remote order/004-branch is at 1; the finished "
            "run is 2. Reconcile these heads and answer to retry the PR, or cut this order?", "detail": "no pull request",
            "pr_handoff": True, "decision": "pr-2", "choices": ceo.DECIDE_CHOICES})

    def test_only_a_question_a_ceo_put_to_the_owner_needs_him_and_the_kernels_own_go_to_its_ceo(self):
        self.idle_tick()  # a spent login: bookkeeping only, no order starts
        rows = {one["slug"]: one for one in json.loads(self.ceo("status", "--json").stdout)["rows"]}
        self.assertEqual(sorted(slug for slug, one in rows.items() if one["state"] == "waiting"), OWNER, rows)
        self.assertIn(" · 2 waiting for you", self.ceo("status").stdout)
        def asked(text, heading):
            found = text.split(f"\n{heading}\n", 1)[1].split("\n\n", 1)[0] if f"\n{heading}\n" in text else ""
            return sorted(re.findall(r"`python3 ceo\.py answer (\S+) ", found))
        status, back = (self.repo / "STATUS.md").read_text(), (self.repo / "RETURN.md").read_text()
        self.assertEqual((asked(status, "## Waiting for your word"), asked(back, "## Waiting for your word")), (OWNER, OWNER))
        self.assertEqual(asked(status, "## For the CEO to answer"), THEIRS, status)
        self.assertNotIn("For the CEO", back, "the owner's screen holds the CEO's questions")
        # The card, the menu bar and the phone line read the status file `ceo.py board` writes.
        board = self.ceo("board", "--name", "scratch")
        self.assertEqual(board.returncode, 0, board.stderr)
        (folder := self.tmp / "home" / "board").mkdir(parents=True)
        (folder / "scratch.json").write_text(board.stdout)
        done = subprocess.run([NODE, "--input-type=module", "-e", RUN % (json.dumps(MODEL.as_uri()), time.time() * 1000)],
                              input=json.dumps(feed(folder)), capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        model = json.loads(done.stdout)
        self.assertEqual(sorted(one["slug"] for one in model["ceos"][0]["desk"]["asked"]), OWNER)
        self.assertEqual(sorted(one["slug"] for one in phone.Project("scratch", json.loads(board.stdout)).asking), OWNER)
        # An order whose question its CEO answers stays on top of the plan, and its plan off the map is said to the CEO;
        # an order whose question asks the owner leaves both, as before.
        found = json.loads(board.stdout)
        self.assertEqual(sorted(one["number"] for one in found["on_top"]), ["002", "004", "005", "006", "007"], found["on_top"])
        self.assertEqual([one["path"] for one in found["unmapped"]], ["plans/theirs.md"], status)
        # No bell names the CEO's questions, now or two days on; the old questions' bell counts the owner's alone.
        ceo.ring(self.repo, ceo.stall_snapshot(self.repo, ceo.ready_times(self.repo)), time.time() + 2 * 86400)
        bells = [json.loads(path.read_text()) for path in (self.repo / ".ceo" / "bells").glob("*.json")]
        self.assertEqual([one for one in bells if any(slug in one["key"] + one["line"] for slug in THEIRS)], [], bells)
        self.assertEqual([one["line"].split(";")[0] for one in bells if one["kind"] == "asked"],
                         ["questions waiting a day or more for your word: 2"])
        # The CEO answers its own with the one command, and the tick takes it.
        for slug, choice in (("006-bug-1-reproduce", "1"), ("002-timed-out", "cut")):
            sent = self.ceo("answer", slug, choice)
            self.assertEqual(sent.returncode, 0, sent.stderr)
        self.idle_tick()
        self.assertIn("dropped on its CEO's word", (self.repo / "bugs" / "1.md").read_text())
        self.assertTrue((self.repo / "orders" / "002-timed-out.cut").exists(), "the CEO's cut was not taken")
        self.assertEqual(sorted(path.stem for path in (self.repo / ".ceo" / "waiting").glob("*.json")),
                         sorted(OWNER + ["004-branch", "005-refused", "007-bug-2-reproduce"]))


class SecondRevision(TickCase):
    """Revisions 2 and 3 proceed without the owner; a 4th revision is refused to the CEO even after an owner answer."""
    def setUp(self):
        super().setUp()
        body = order_text("test -f built").split("\n", 1)[1]
        self.commit_order("001-original.md", order_text("test -f built"))
        self.commit_order("002-revised.md", "# Revised\n\nORDER: 002\nROUND: 1\nRevises: orders/001-original.md\n" + body)
        self.commit_order("002-round-3.md", "# Last\n\nORDER: 002\nROUND: 3\nREPLACES: orders/002-revised.md\n" + body)
        self.revise = json.dumps(dict(decision="revise", reason="Repair the proof.", order=order_text("test -f built", title="Repaired")))

    def apply(self, since, raw, slug="002-round-3"):
        stall = dict(slug=slug, since=since, last_progress=1, state="failed", last_log="The proof needs repair.")
        with patch.dict(os.environ, self.env):
            return decisions.apply(self.repo, stall, raw, timeout=10)

    def answered(self, owner, slug="004-round-2"):
        row = ceo.read_json(self.repo / ".ceo" / "waiting" / f"{slug}.json")
        self.assertEqual(ceo.asks_owner(row), owner, row)
        decisions.decision_answer(self.repo, slug, dict(pick="answer", comment="Revise it once more."))

    def test_revisions_up_to_cap_proceed_and_fourth_revision_stays_with_the_ceo(self):
        self.assertEqual(self.apply("second", self.revise)["decision"], "revise")
        third = json.dumps(dict(decision="revise", reason="Third try.", order=order_text("test -f built", title="Third")))
        self.assertEqual(self.apply("third", third, slug="003-repaired")["decision"], "revise")
        body = order_text("test -f built").split("\n", 1)[1]
        self.commit_order("004-round-2.md", "# Round 2\n\nORDER: 004\nROUND: 2\nREPLACES: orders/004-third.md\n" + body)
        refused = self.apply("fourth", self.revise, slug="004-round-2")
        self.assertEqual(refused["decision"], "ask")
        self.assertNotIn("owner", refused["reason"].lower())
        self.answered(owner=False)
        asked = json.dumps(dict(decision="ask", reason="Blocked on credentials.", question="Please rotate the key?",
                                pick="Wait for the rotated key.", why_yours="Only the owner holds the key.",
                                kind="blocker", act="Rotate the deploy key"))
        self.assertEqual(self.apply("asked", asked, slug="004-round-2")["decision"], "ask")
        self.answered(owner=True)
        still = self.apply("after-owner", self.revise, slug="004-round-2")
        self.assertEqual(still["decision"], "ask")
        self.assertTrue(still["reason"].startswith(decisions.REFUSED))


ASKED = {"pick": "Keep the first.", "why_yours": "The signed intent names neither.",
         "kind": "taste", "shows": "drafts/mocks/choice.png"}
TERMS = "The signed plan covers " + ", ".join(f"deliverable {n:03d}" for n in range(300))  # clipped, all that is left


class Edges(TickCase):
    def decided(self, since, **answer):
        """The entry and the waiting row of the stop since of order 001, decided by answer."""
        stall = dict(slug="001-stop", since=since, last_progress=1, state="failed", last_log="")
        with patch.dict(os.environ, self.env):
            entry = decisions.apply(self.repo, stall, json.dumps({**ASKED, **answer}))  # a whole ask, if it is one
        return entry, ceo.read_json(self.repo / ".ceo" / "waiting" / "001-stop.json")

    def test_a_failed_draft_gate_of_many_lines_or_a_clipped_length_goes_to_the_ceo(self):
        self.commit_order("001-stop.md")
        for label, diagnostic in (("lines", "first\nsecond"), ("long", "x" * 4000), ("many", "\n".join(map(str, range(99)))),
                                  ("both", "\n".join(f"line {n} {'y' * 90}" for n in range(99)))):
            with self.subTest(label):
                (gate := self.repo / "gate.sh").write_text(f"#!/bin/sh\nprintf '%s\\n' {shlex.quote(diagnostic)}\nexit 1\n")
                gate.chmod(0o755)
                self.git("add", "gate.sh")
                self.git("commit", "-qm", label)
                for found in self.decided(label, decision="round", reason="Repair it.", order=order_text("test -f repaired")):
                    self.assertIn("the drafted order's ./gate.sh exited 1", found["question"])
                    self.assertFalse(ceo.asks_owner(found), found)

    def test_a_ceos_own_question_in_the_kernels_words_with_its_own_reason_stays_the_owners(self):
        self.commit_order("001-stop.md")
        for reason, question in (("The customers want different outcomes: cut or keep", "How should this stop proceed: cut or keep?"),
                                 ("Two customers want opposite totals.", "How should this stop proceed?"),
                                 (f"{TERMS} for the current contract.", f"How should this stop proceed: {TERMS} for both customers?"),
                                 ("Both lists hold.", "How should this stop proceed: a or b?" + "\nrow" * 99)):
            with self.subTest(question[:40]):
                for found in self.decided(reason, decision="ask", reason=reason, question=question):
                    self.assertTrue(ceo.asks_owner(found), found)
        for mark in ("", "CEO answer refused: ", "CEO decision could not be applied: "):  # the kernel's own reasons
            self.assertFalse(ceo.asks_owner({"decision": "ask", "reason": mark + "CEO exited 1",
                                             "question": "How should this stop proceed: CEO exited 1?"}), mark)
        self.assertFalse(ceo.asks_owner({"decision": "ask", "reason": "CEO process interrupted",
                                         "question": "How should this stop proceed?"}))

    def states(self):
        return {one["slug"]: one["state"] for one in json.loads(self.ceo("status", "--json").stdout)["rows"]}

    def test_a_reason_that_ends_in_a_clipping_notice_asks_the_owner_and_its_row_says_so(self):
        self.commit_order("001-stop.md")
        opening = "The quoted history only covers the pilot"
        for notice in ("[8 more lines left out]", "[0 more lines left out; the whole text: `notes.md`]"):
            for reason, question in ((f"{opening} {notice}", f"{opening}, so which contract holds?"),
                                     (f"{opening} for now", f"{opening} {notice}"),
                                     (f"{opening} {notice}", f"{opening} {notice} or not?")):
                with self.subTest(reason=reason, question=question):
                    entry, row = self.decided(reason + question, decision="ask", reason=reason,
                                              question=f"How should this stop proceed: {question}")
                    self.assertTrue(ceo.asks_owner(entry), entry)
                    self.assertIs(row["asks_owner"], True)
                    self.assertEqual(self.states()["001-stop"], "waiting")
        row = {"order": "orders/001-stop.md", "title": "x", "decision": "d", "detail": f"{opening} {notice}",
               "question": f"How should this stop proceed: {opening} {notice}?"}  # the kernel's own reason holds one
        ceo.wait_on(self.repo, "001-stop", row)
        self.assertIs(ceo.read_json(self.repo / ".ceo" / "waiting" / "001-stop.json")["asks_owner"], False)
        self.assertNotEqual(self.states()["001-stop"], "waiting")

    def test_an_older_row_cut_short_is_judged_from_its_receipt_and_with_none_asks_the_owner(self):
        self.commit_order("001-stop.md")
        for path, text in (("plans/loose.md", "# Loose\n- orders/001-stop.md\n"),
                           ("intents/live.md", "# Live\n\n## Map\n### Active\n- plans/mapped.md — on it\n")):
            (self.repo / path).parent.mkdir(exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "a plan no intent names")
        path, theirs = self.repo / ".ceo" / "waiting" / "001-stop.json", f"CEO answer refused: {TERMS}"
        for label, reason, question, flags, owner in (
                ("a CEO's", f"{TERMS} for the pilot.", f"{TERMS} for both customers", {}, True),
                ("the kernel's", theirs, TERMS, {}, False),
                ("no receipt", theirs, TERMS, None, True),
                ("a branch", f"{TERMS} now.", f"{TERMS} again", {"pr_handoff": True}, False)):
            with self.subTest(label):
                entry, row = self.decided(label, decision="ask", reason=reason, question=f"How should this stop proceed: {question}?")
                receipt = self.repo / ".ceo" / "decisions" / entry["id"] / "applied.json"
                receipt.parent.mkdir(parents=True, exist_ok=True)
                if flags is not None:
                    ceo.write_json(receipt, entry)
                del row["asks_owner"]  # as the kernel wrote it before every row said whom it asks
                self.assertTrue(all(row[key].endswith(f"; the whole text: `{receipt.relative_to(self.repo)}`]")
                                    for key in ("question", "detail")), row)
                ceo.write_json(path, {**row, **(flags or {})})
                before = path.read_bytes()
                self.assertEqual(self.states()["001-stop"] == "waiting", owner)
                self.assertEqual([[one.stem for one in ceo.waiting_rows(self.repo, its)] for its in (False, True)],
                                 [["001-stop"], []] if owner else [[], ["001-stop"]])
                self.assertEqual([one for one, _ in ceo.unmapped(self.repo, ceo.plan_snapshot(self.repo))],
                                 [] if owner else ["plans/loose.md"])
                found = json.loads(self.ceo("board", "--name", "scratch").stdout)
                self.assertEqual([one["number"] for one in found["on_top"]], [] if owner else ["001"])
                self.assertEqual(path.read_bytes(), before, "a reader rewrote the row")

    def test_an_older_row_whose_receipt_lacks_its_reason_or_question_asks_the_owner(self):
        self.commit_order("001-stop.md")
        path = self.repo / ".ceo" / "waiting" / "001-stop.json"
        for words in ("None", "", "0", "[]", "x"):  # what a missing or odd reason reads as, when it is made text
            question = f"How should this stop proceed: {words}?"
            entry, row = self.decided(words, decision="ask", reason=f"{TERMS} {TERMS}", question=question)
            receipt = self.repo / ".ceo" / "decisions" / entry["id"] / "applied.json"
            receipt.parent.mkdir(parents=True, exist_ok=True)
            del row["asks_owner"]
            self.assertRegex(row["detail"], ceo_status.CUT)
            ceo.write_json(path, row)
            lacking = {key: value for key, value in entry.items() if key != "reason"}
            for whole in (lacking, *({**entry, "reason": odd} for odd in (None, "", 0, [])),
                          {key: value for key, value in entry.items() if key != "question"}, {**entry, "question": None}):
                with self.subTest(words=words, whole=whole):
                    ceo.write_json(receipt, whole)
                    self.assertTrue(ceo.asks_owner(ceo.waiting_row(path)))
            ceo.write_json(receipt, lacking)
            self.assertEqual(self.states()["001-stop"], "waiting")
        ceo.write_json(receipt, {**entry, "reason": "CEO answer refused: x"})  # the kernel's own, whole: its CEO's
        self.assertNotEqual(self.states()["001-stop"], "waiting")

    def test_the_weeks_bell_on_disk_says_the_owners_questions_alone_and_keeps_its_time(self):
        (self.repo / ".ceo").mkdir()
        at = time.time()
        for slug, days, row in (("001-bug", 3, {"bug": 1, "question": ceo.CANNOT, "choices": [{"pick": 1, "text": "drop"}]}),
                                ("002-owner", 2, {"decision": "d", "question": "Which date?"})):
            with patch.object(ceo_status, "now", return_value=datetime.fromtimestamp(at - days * 86400, timezone.utc).isoformat()):
                ceo.wait_on(self.repo, slug, {"order": f"orders/{slug}.md", "title": slug, **row})
        with patch.object(ceo_status, "asks_owner", side_effect=lambda row: True):  # as a kernel before this rule rang it
            ceo.ring(self.repo, {}, at)
        (bell,) = (self.repo / ".ceo" / "bells").glob("asked-*.json")
        before = ceo.read_json(bell)
        self.assertIn("`001-bug`", before["line"])
        ceo.ring(self.repo, {}, at)
        after = ceo.read_json(bell)
        self.assertIn("for your word: 1; the oldest, `002-owner`", after["line"])
        self.assertEqual({**after, "line": ""}, {**before, "line": ""}, "the week's bell rang again")

    def test_a_reviewed_earlier_round_that_cannot_land_keeps_no_plan_said_while_the_owner_is_asked(self):
        self.commit_order("001-original.md")
        head, latest = self.git("rev-parse", "HEAD"), "001-round-2"
        self.commit_order(f"{latest}.md", "ROUND: 2\nREPLACES: orders/001-original.md\n" + order_text("test -f built"))
        for path, text in (("plans/loose.md", "# Loose\n- orders/001-original.md\n"),
                           ("intents/live.md", "# Live\n\n## Map\n### Active\n- plans/mapped.md — on it\n")):
            (self.repo / path).parent.mkdir(exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "a plan no intent names")
        (folder := self.run_dir("001-original")).mkdir(parents=True)
        ceo.write_json(folder / "result.json", {"order": "orders/001-original.md", "head": head, "state": "done", "pr": 1})
        ceo.write_json(folder / "review.json", {"commit": head, "verdict": "survives"})
        row = {"order": f"orders/{latest}.md", "title": latest, "decision": "d", "question": "Which contract?"}
        for extra, said in (({}, []), ({"pr_handoff": True}, ["plans/loose.md"])):  # the owner's question, then its CEO's
            ceo.wait_on(self.repo, latest, {**row, **extra})
            self.assertEqual([path for path, _ in ceo.unmapped(self.repo, ceo.plan_snapshot(self.repo))], said)


if __name__ == "__main__":
    unittest.main()
