"""Only a real decision reaches the owner (orders/626): a CEO's ask names its pick and why the signed intent does not
settle it, or stays with its CEO."""
import json
import re
import shlex
import sys
import time
import unittest
from pathlib import Path

import ceo
import ceo_decisions as decisions
from test_ceo import order_text
from test_decide_records import AT, STALL, files
from test_tick import TickCase

PICK = "Ship the short total; the long one waits for a later order."
WHY = "The signed intent names no total, so either one keeps inside its limits."
KIND = dict(kind="taste", shows="drafts/mocks/totals.png")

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
        entry, writes = decisions.transform(ask(pick=PICK, why_yours=WHY, **KIND), files(), STALL, 3, AT)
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
        for slug in ("001-first", "003-bare", "004-old"):
            self.commit_order(f"{slug}.md", order_text("test -f built", title=f"The {slug} order"))
        self.decide("001-first", ask(pick=PICK, why_yours=WHY, **KIND))
        self.decide("003-bare", ask())
        ceo.wait_on(self.repo, "004-old", {"order": "orders/004-old.md", "title": "004-old", "question": "Which badge colour?",
                                           "detail": "Asked before the rule.", "decision": "old-1", "choices": ceo.DECIDE_CHOICES})
        self.idle_tick()  # a spent login: bookkeeping only, no order starts
        rows = {one["slug"]: one for one in json.loads(self.ceo("status", "--json").stdout)["rows"]}
        self.assertEqual(sorted(slug for slug, one in rows.items() if one["state"] == "waiting"), ["001-first", "004-old"],
                         "what waits for the owner is not the whole ask and the old one alone")
        self.assertEqual({key: rows["001-first"].get(key) for key in ("pick", "why_yours", "held")},
                         {"pick": PICK, "why_yours": WHY, "held": "orders/001-first.md"})
        self.assertEqual({key: rows["004-old"].get(key, "absent") for key in ("pick", "why_yours", "held")},
                         {"pick": None, "why_yours": None, "held": "orders/004-old.md"})
        status = (self.repo / "STATUS.md").read_text()
        def section(heading):
            return status.split(f"\n{heading}\n", 1)[1].split("\n\n", 1)[0] if f"\n{heading}\n" in status else ""
        def line(heading, slug):
            return next((one for one in section(heading).splitlines() if f"ceo.py answer {slug} " in one), "")
        mine, theirs = section("## Waiting for your word"), section("## For the CEO to answer")
        self.assertEqual(sorted(re.findall(r"`python3 ceo\.py answer (\S+) ", mine)), ["001-first", "004-old"], status)
        first = line("## Waiting for your word", "001-first")
        for said in (PICK, WHY):
            self.assertIn(said, first, f"the owner's line does not say {said!r}")
        self.assertIn("old form", line("## Waiting for your word", "004-old"), "an old-form question is not marked so")
        self.assertEqual(sorted(re.findall(r"`python3 ceo\.py answer (\S+) ", theirs)), ["003-bare"], status)
        bare = line("## For the CEO to answer", "003-bare")
        self.assertTrue("pick" in bare and "why_yours" in bare, f"the CEO is not told what the ask lacks: {bare}")
        board = self.ceo("board", "--name", "scratch")
        self.assertEqual(board.returncode, 0, board.stderr)
        owed = [one for one in json.loads(board.stdout)["status"]["rows"] if one["state"] == "waiting"]
        self.assertEqual([sorted(set(one) & {"pick", "why_yours", "held"}) for one in owed],
                         [["held", "pick", "why_yours"]] * 2, owed)
        sent = self.ceo("answer", "001-first", "answer", "--comment", "Ship the short total.")
        self.assertEqual(sent.returncode, 0, sent.stderr)
        self.idle_tick()
        words = ceo.read_json(self.repo / ".ceo" / "runs" / "001-first" / "owner.json").get("words", [])
        self.assertEqual([one.get("answer") for one in words], ["Ship the short total."], "001-first did not get the one answer")
        self.assertFalse((self.repo / ".ceo" / "waiting" / "001-first.json").exists(), "001-first still waits")
        for slug in ("003-bare", "004-old"):
            self.assertTrue((self.repo / ".ceo" / "waiting" / f"{slug}.json").exists(), f"{slug}'s row was deleted")


WORDS = ("held", "pick", "why_yours")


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
