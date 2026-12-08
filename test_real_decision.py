"""Only a real decision reaches the owner (orders/626): a CEO's ask names its pick and why the signed intent does not
settle it, or stays with its CEO; the same question asked for several orders reaches him once, answered once for all."""
import contextlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_decisions as decisions
import ceo_records as records
from test_ceo import order_text
from test_decide_records import AT, STALL, files
from test_tick import TickCase

PICK = "Ship the short total; the long one waits for a later order."
WHY = "The signed intent names no total, so either one keeps inside its limits."

def ask(**more):
    return json.dumps(dict(decision="ask", reason="Two customers want opposite totals.", question="Which total do the customers see?", **more))


class Written(unittest.TestCase):
    def test_an_ask_without_its_pick_and_why_yours_is_refused_where_it_is_written(self):
        for given, named in (({}, ("pick", "why_yours")), ({"pick": PICK}, ("why_yours",)), ({"why_yours": WHY}, ("pick",)),
                             ({"pick": PICK + "\nand more", "why_yours": WHY}, ("pick", "one line")),
                             ({"pick": PICK, "why_yours": WHY + "\nand more"}, ("why_yours", "one line"))):
            entry, writes = decisions.transform(ask(**given), files(), STALL, 3, AT)
            self.assertTrue(entry["reason"].startswith(decisions.REFUSED), f"{given} was not refused: {entry}")
            for word in named:
                self.assertIn(word, entry["reason"], f"the refusal of {given} does not say what is missing")
            self.assertFalse(ceo.asks_owner(entry), f"a refused ask still reaches the owner: {entry}")
        entry, writes = decisions.transform(ask(pick=PICK, why_yours=WHY), files(), STALL, 3, AT)
        self.assertFalse(entry["reason"].startswith(decisions.REFUSED), entry)
        self.assertEqual((entry["decision"], entry.get("pick"), entry.get("why_yours")), ("ask", PICK, WHY), entry)
        self.assertTrue(ceo.asks_owner(entry), entry)


class Reaches(TickCase):
    def decide(self, slug, answer):
        """slug's stop decided by this tree's `ceo.py decide`, with a CEO that prints answer each time it is asked."""
        (script := self.tmp / f"{slug}.py").write_text(f"import sys\nsys.stdin.read()\nprint({answer!r})\n")
        conf = self.repo / "ceo.toml"
        conf.write_text("".join(line for line in conf.read_text().splitlines(True) if not line.startswith("ceo ="))
                        + "ceo = " + json.dumps(shlex.join([sys.executable, str(script)])) + "\n")
        stall = dict(slug=slug, since=ceo.now(), last_progress=time.time() - 600, state="failed", last_log="")
        (folder := self.repo / ".ceo" / "decisions" / decisions.identity(stall)).mkdir(parents=True)
        ceo.write_json(folder / "stall.json", stall)
        done = self.ceo("decide", decisions.identity(stall), "--timeout", "60")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((self.repo / ".ceo" / "waiting" / f"{slug}.json").exists(), ceo.read_json(folder / "applied.json"))

    def test_only_a_real_decision_reaches_the_owner_once(self):
        for slug in ("001-first", "002-same", "003-bare", "004-old", "005-bad-join"):
            self.commit_order(f"{slug}.md", order_text("test -f built", title=f"The {slug} order"))
        self.decide("001-first", ask(pick=PICK, why_yours=WHY))
        self.decide("002-same", ask(pick=PICK, why_yours=WHY, joins="001-first"))
        self.decide("003-bare", ask())
        self.decide("005-bad-join", ask(pick=PICK, why_yours=WHY, joins="003-bare"))
        ceo.wait_on(self.repo, "004-old", {"order": "orders/004-old.md", "title": "004-old", "question": "Which badge colour?",
                                           "detail": "Asked before the rule.", "decision": "old-1", "choices": ceo.DECIDE_CHOICES})
        self.idle_tick()  # a spent login: bookkeeping only, no order starts
        rows = {one["slug"]: one for one in json.loads(self.ceo("status", "--json").stdout)["rows"]}
        self.assertEqual(sorted(slug for slug, one in rows.items() if one["state"] == "waiting"), ["001-first", "004-old"],
                         "what waits for the owner is not the whole ask and the old one alone")
        self.assertEqual({key: rows["001-first"].get(key) for key in ("pick", "why_yours", "held", "also")},
                         {"pick": PICK, "why_yours": WHY, "held": "orders/001-first.md", "also": ["orders/002-same.md"]})
        self.assertEqual({key: rows["004-old"].get(key, "absent") for key in ("pick", "why_yours", "held", "also")},
                         {"pick": None, "why_yours": None, "held": "orders/004-old.md", "also": []})
        status = (self.repo / "STATUS.md").read_text()
        def section(heading):
            return status.split(f"\n{heading}\n", 1)[1].split("\n\n", 1)[0] if f"\n{heading}\n" in status else ""
        def line(heading, slug):
            return next((one for one in section(heading).splitlines() if f"ceo.py answer {slug} " in one), "")
        mine, theirs = section("## Waiting for your word"), section("## For the CEO to answer")
        self.assertEqual(sorted(re.findall(r"`python3 ceo\.py answer (\S+) ", mine)), ["001-first", "004-old"], status)
        first = line("## Waiting for your word", "001-first")
        for said in (PICK, WHY, "orders/002-same.md"):
            self.assertIn(said, first, f"the owner's line does not say {said!r}")
        self.assertIn("old form", line("## Waiting for your word", "004-old"), "an old-form question is not marked so")
        self.assertEqual(sorted(re.findall(r"`python3 ceo\.py answer (\S+) ", theirs)), ["002-same", "003-bare", "005-bad-join"], status)
        bare = line("## For the CEO to answer", "003-bare")
        self.assertTrue("pick" in bare and "why_yours" in bare, f"the CEO is not told what the ask lacks: {bare}")
        self.assertIn("joins", line("## For the CEO to answer", "005-bad-join"), "a join on a question not the owner's is not refused as such")
        self.assertIn("001-first", line("## For the CEO to answer", "002-same"), "the joined question is not named")
        board = self.ceo("board", "--name", "scratch")
        self.assertEqual(board.returncode, 0, board.stderr)
        owed = [one for one in json.loads(board.stdout)["status"]["rows"] if one["state"] == "waiting"]
        self.assertEqual([sorted(set(one) & {"pick", "why_yours", "held", "also"}) for one in owed],
                         [["also", "held", "pick", "why_yours"]] * 2, owed)
        sent = self.ceo("answer", "001-first", "answer", "--comment", "Ship the short total.")
        self.assertEqual(sent.returncode, 0, sent.stderr)
        self.idle_tick()
        for slug in ("001-first", "002-same"):
            words = ceo.read_json(self.repo / ".ceo" / "runs" / slug / "owner.json").get("words", [])
            self.assertEqual([one.get("answer") for one in words], ["Ship the short total."], f"{slug} did not get the one answer")
            self.assertFalse((self.repo / ".ceo" / "waiting" / f"{slug}.json").exists(), f"{slug} still waits")
        for slug in ("003-bare", "004-old", "005-bad-join"):
            self.assertTrue((self.repo / ".ceo" / "waiting" / f"{slug}.json").exists(), f"{slug}'s row was deleted")

    def test_a_join_checked_while_the_owner_answers_its_question_waits_for_his_answer_to_land(self):
        """A join checked while the owner's answer is being saved would miss it and stay held on a removed row:
        it takes its turn after the answer, and so is refused, the question it names no longer waiting for him."""
        for slug in ("001-first", "002-same"):
            self.commit_order(f"{slug}.md", order_text("test -f built"))
        def asked(slug, **more):
            stall = dict(slug=slug, since="stopped", last_progress=1, state="failed", last_log="")
            return decisions.apply(self.repo, stall, ask(pick=PICK, why_yours=WHY, **more))
        with patch.dict(os.environ, self.env), ThreadPoolExecutor(max_workers=1) as pool:
            asked("001-first")
            write, joining = records.write_json, []
            def during_the_answer(path, data):  # the join starts, and is given a second, while his words are saved
                if path == self.repo / ".ceo/runs/001-first/owner.json":
                    joining.append(pool.submit(asked, "002-same", joins="001-first"))
                    with contextlib.suppress(TimeoutError):
                        joining[0].result(timeout=1)
                return write(path, data)
            with patch.object(records, "write_json", during_the_answer):
                records.decision_answer(self.repo, "001-first", dict(pick="answer", comment="Ship the short total."))
            joined = joining[0].result(timeout=60)
        self.assertNotIn("joins", joined, joined)
        self.assertTrue(joined["reason"].startswith(decisions.REFUSED) and "`joins`" in joined["reason"], joined)
        self.assertFalse(ceo.asks_owner(ceo.read_json(self.repo / ".ceo/waiting/002-same.json")), "the refused join asks the owner")
        self.assertFalse((self.repo / ".ceo/waiting/001-first.json").exists())
        self.assertEqual([one["answer"] for one in ceo.read_json(self.repo / ".ceo/runs/001-first/owner.json")["words"]],
                         ["Ship the short total."])

    def test_a_join_replayed_after_the_owner_answered_its_question_gets_his_answer(self):
        """A decider that dies after publishing a join, before its waiting row, is replayed by a later tick: when the owner
        answered the joined question in between, the join takes his words, once, and waits on no removed row."""
        for slug in ("001-first", "002-same"):
            self.commit_order(f"{slug}.md", order_text("test -f built"))
        stopped = dict(slug="002-same", since="stopped", last_progress=1, state="failed", last_log="")
        (folder := self.repo / ".ceo/decisions" / decisions.identity(stopped)).mkdir(parents=True)
        ceo.write_json(folder / "stall.json", stopped)
        child = ("import json, os, sys\nfrom pathlib import Path\nfrom unittest.mock import patch\nimport ceo_decisions as decisions\n"
                 "with patch.object(decisions, 'wait_on', side_effect=lambda *a, **k: os._exit(7)):\n"
                 "    decisions.apply(Path(sys.argv[1]), json.loads(sys.argv[2]), sys.argv[3])\n")
        with patch.dict(os.environ, self.env):
            decisions.apply(self.repo, dict(stopped, slug="001-first"), ask(pick=PICK, why_yours=WHY))
            died = subprocess.run([sys.executable, "-B", "-c", child, str(self.repo), json.dumps(stopped),
                                   ask(pick=PICK, why_yours=WHY, joins="001-first")], env=self.env, capture_output=True, text=True, timeout=60)
            self.assertEqual(died.returncode, 7, died.stderr)
            self.assertEqual(decisions.entries(self.git("show", "main:decisions.md"))[-1].get("joins"), "001-first")
            self.assertEqual(self.ceo("answer", "001-first", "answer", "--comment", "Ship the short total.").returncode, 0)
            self.idle_tick()
            self.idle_tick()  # a second replay keeps his words once
        self.assertEqual(ceo.read_json(folder / "applied.json").get("joins"), "001-first")
        for slug in ("001-first", "002-same"):
            words = ceo.read_json(self.repo / ".ceo/runs" / slug / "owner.json").get("words", [])
            self.assertEqual([one["answer"] for one in words], ["Ship the short total."], slug)
            self.assertFalse((self.repo / ".ceo/waiting" / f"{slug}.json").exists(), f"{slug} still waits")


WORDS = ("held", "pick", "why_yours", "joins")


def in_order(text):  # each word found after the one before it
    at = 0
    for word in WORDS:
        if (at := text.find(word, at)) < 0:
            return False
    return True


class Pages(TickCase):
    def test_every_page_that_tells_a_ceo_how_to_ask_says_the_rule_in_one_order(self):
        for page in ("CEO.md", "SESSION.md"):
            lines = Path(__file__).resolve().with_name(page).read_text().splitlines()
            self.assertTrue(any(in_order(one) for one in lines), f"no line of {page} says {WORDS} in that order")
        self.commit_order("001-stopped.md", order_text("test -f built", title="Stopped"))
        told = decisions.brief(self.repo, decisions.snapshot(self.repo, "main"), dict(STALL, slug="001-stopped")).decode()
        self.assertTrue(in_order(told.split("Quoted records:", 1)[0]), "the deciding CEO's brief does not say the rule in that order")


if __name__ == "__main__":
    unittest.main()
