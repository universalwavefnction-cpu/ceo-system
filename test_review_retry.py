"""Unreadable reviewer answers recover within the daily retry cap, never hiding the stop or reopening other blocks."""
import json
import os
import shlex
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import ceo_agents
from ceo_base import held
from ceo_review import UNREADABLE_REVIEW
from ceo_status import DECIDE_CHOICES, wait_on
from test_ceo import order_text
from test_tick import TickCase

# A provider that refuses: its REVIEW.json holds no review, and its last result line says why.
SENTENCE = "Refused: unauthorized use."  # words that would heal an api block once the login answers
REFUSAL = ("import json, sys\nsys.stdin.buffer.read()\nopen('REVIEW.json', 'w').write('{}')\n"
           f"print(json.dumps(dict(type='result', terminal_reason='completed', result={SENTENCE!r})))\n")
# The same of a CLI that writes plain text, its trailer after the refusal; {answer} writes REVIEW.json, or nothing.
PLAIN = ("import sys\nsys.stdin.buffer.read()\n{answer}"
         f"print('ERROR: ' + {SENTENCE!r}, file=sys.stderr, flush=True)\nprint('tokens used\\n67\\nwrapper: done')\n")


class ReviewRetry(TickCase):
    def built_order(self, slug):
        self.commit_order(f"{slug}.md")
        built = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("build"))
        self.assertEqual(built.returncode, 0, built.stderr)

    def stopped_review(self, slug, mode="garbage", timeout=1800):
        self.built_order(slug)
        stopped = self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model(mode),
                           "--timeout", str(timeout))
        self.assertEqual(stopped.returncode, 2, stopped.stderr)
        return self.read(slug, "review.json")

    def ended(self, slug, kind, record):
        """Its record is written and its lock no longer held: no process of it still writes in this test's folder."""
        return (self.run_dir(slug) / record).exists() and not held(self.repo / ".ceo" / "locks" / f"{slug}.{kind}")

    def left_by_an_older_kernel(self, slug):
        """The record a kernel that did not cap unreadable answers left: blocked, with no retry counted."""
        path = self.run_dir(slug) / "review.json"
        review = {**json.loads(path.read_text()), "verdict": "blocked", "reason": UNREADABLE_REVIEW, "retries": []}
        path.write_text(json.dumps(review))
        return review

    def refusing(self, source=REFUSAL, name="refusing"):
        """The command of a reviewer whose provider refuses."""
        (script := self.tmp / f"{name}.py").write_text(source)
        return shlex.join([sys.executable, str(script)])

    def capped(self, slug, reviewer, why):
        """Four reviews of slug's built order, each ending in why: three retries, then held with the sentence, which
        a login that answers afterwards does not lift."""
        self.built_order(slug)
        for attempt, verdict in enumerate(("retry", "retry", "retry", "blocked"), 1):
            self.ceo("review", f"orders/{slug}.md", "--reviewer", reviewer)
            review = self.read(slug, "review.json")
            self.assertEqual((review["verdict"], len(review["retries"])), (verdict, min(attempt, 3)))
            self.assertTrue(review["reason"].endswith(why), review["reason"])
        # A login that answers after the block lifts an api block that says "unauthorized", never this one.
        (self.repo / ".ceo" / "login.json").write_text(json.dumps({reviewer: [time.time(), ""]}))
        self.assertNotIn(f"started the review of orders/{slug}.md", self.tick("--reviewer", reviewer))
        self.assertEqual(self.read(slug, "review.json")["verdict"], "blocked")
        line, = [one for one in (self.repo / "STATUS.md").read_text().splitlines()
                 if one.startswith(f"- `orders/{slug}.md` the review is blocked")]
        self.assertIn(SENTENCE, line)

    def test_unreadable_answers_stop_at_the_daily_cap_and_stay_held_with_the_providers_sentence(self):
        self.capped("006-refused", self.refusing(), f"{UNREADABLE_REVIEW}: {SENTENCE}")

    def test_a_refusal_in_plain_text_is_held_too_whether_the_answer_is_unreadable_or_missing(self):
        invalid, exited = "open('REVIEW.json', 'w').write('{}')\n", "it exited 0 in its first minute without an answer"
        # With no `ERROR:` mark, nothing names the refusal among the trailer's lines: the hold keeps them all.
        bare = PLAIN.replace("'ERROR: ' + ", ""), f"{SENTENCE} / tokens used / 67 / wrapper: done"
        for slug, source, answer, why, said in (
                ("008-invalid", PLAIN, invalid, UNREADABLE_REVIEW, f"ERROR: {SENTENCE}"),
                ("009-missing", PLAIN, "", exited, f"ERROR: {SENTENCE}"),
                ("010-bare-invalid", bare[0], invalid, UNREADABLE_REVIEW, bare[1]),
                ("011-bare-missing", bare[0], "", exited, bare[1])):
            with self.subTest(slug=slug):
                reviewer = self.refusing(source.replace("{answer}", answer), slug)
                self.capped(slug, reviewer, f"{why}: {said}")

    def test_an_owners_question_asked_while_the_copy_is_cloned_starts_no_reviewer(self):
        slug = "012-cloning"
        before = self.stopped_review(slug)
        wait_on(self.repo, slug, {"order": f"orders/{slug}.md", "title": slug, "question": "Drop it?", "detail": "refused",
                                  "decision": "fixture-stop", "choices": DECIDE_CHOICES, "asks_owner": True})
        row = self.repo / ".ceo" / "waiting" / f"{slug}.json"
        aside = row.rename(self.tmp / "row.json")  # asked only once the review's own git clone begins
        (shim := self.tmp / "shim").mkdir()
        (shim / "git").write_text(
            f'#!/bin/sh\n[ "$1" != clone ] || mv {shlex.quote(str(aside))} {shlex.quote(str(row))} || exit 1\n'
            f'exec {shlex.quote(shutil.which("git", path=self.env["PATH"]))} "$@"\n')
        (shim / "git").chmod(0o755)
        log = self.run_dir(slug) / "review.log"
        started = log.read_text().count("reviewer starts")
        late = self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean"),
                        env={**self.env, "PATH": f"{shim}{os.pathsep}{self.env['PATH']}"})
        self.assertTrue(row.exists(), late.stderr)
        self.assertIn("waits for the owner", late.stderr)
        self.assertEqual(log.read_text().count("reviewer starts"), started)
        self.assertEqual(self.read(slug, "review.json"), before)
        self.assertFalse((self.repo / ".ceo" / "review" / slug).exists())

    def test_a_piece_waiting_for_the_owner_starts_no_review_but_one_waiting_for_the_ceo_does(self):
        slug = "007-waits"
        self.assertEqual(self.stopped_review(slug)["verdict"], "retry")
        row = {"order": f"orders/{slug}.md", "title": slug, "question": "Drop it?", "detail": "refused",
               "decision": "fixture-stop", "choices": DECIDE_CHOICES}
        wait_on(self.repo, slug, {**row, "asks_owner": True})
        self.assertNotIn("started the review", self.tick("--reviewer", self.model("clean")))
        before = self.read(slug, "review.json")  # after the tick, which marks the record's line as shown
        # A row written after the tick chose the review: the review it started reads the row itself.
        late = self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean"))
        self.assertIn("waits for the owner", late.stderr)
        self.assertEqual(self.read(slug, "review.json"), before)
        wait_on(self.repo, slug, {**row, "asks_owner": False})
        self.assertIn(f"started the review of orders/{slug}.md", self.tick("--reviewer", self.model("clean")))
        self.wait_for(lambda: self.read(slug, "review.json")["verdict"] == "survives"
                      and self.ended(slug, "review", "review.json"), "the review ran")

    def test_unreadable_answer_is_visible_while_waiting_and_retried_on_the_same_day(self):
        for slug, mode in (("001-json", "garbage"), ("002-shape", "no-command")):
            with self.subTest(mode=mode):
                found = self.stopped_review(slug, mode)
                self.assertEqual((found["verdict"], len(found["retries"])), ("retry", 1))
                self.assertIn("REVIEW.json cannot be read", found["reason"])
                # The blocked record older kernels left behind: even while the login prevents a start,
                # healing keeps its cause visible and does not spend API retries.
                before = self.left_by_an_older_kernel(slug)
                self.idle_tick()
                waiting = self.read(slug, "review.json")
                self.assertEqual((waiting["verdict"], waiting["reason"], waiting["retries"]),
                                 ("retry", before["reason"], before["retries"]))
                line = f"- `orders/{slug}.md` the review waits for a retry: {before['reason']}"
                self.assertIn(line, (self.repo / "STATUS.md").read_text().splitlines())
                self.assertIn(f"started the review of orders/{slug}.md", self.tick("--reviewer", self.model("clean")))
                self.wait_for(lambda: self.read(slug, "review.json")["verdict"] == "survives"
                              and self.ended(slug, "review", "review.json"), "the unreadable review recovered")
                self.assertEqual(self.read(slug, "review.json")["retries"], before["retries"])

    def test_clock_block_is_made_once_more_in_a_fresh_copy(self):
        slug = "003-clock"
        before = self.stopped_review(slug, "endless", timeout=1)
        self.assertIn("wall clock", before["reason"])
        self.assertIn("started the review", self.tick("--reviewer", self.model("clean")))
        self.wait_for(lambda: self.read(slug, "review.json")["verdict"] == "survives"
                      and self.ended(slug, "review", "review.json"), "the review blocked by its clock was made again")
        self.assertEqual([one["why"] for one in self.read(slug, "review.json")["again"]], [before["reason"]])

    def test_cut_and_superseded_unreadable_reviews_stay_blocked(self):
        for slug, stop in (("004-cut", "cut"), ("005-older", "superseded")):
            with self.subTest(stop=stop):
                self.stopped_review(slug)
                before = self.left_by_an_older_kernel(slug)
                if stop == "cut":
                    (self.repo / "orders" / f"{slug}.cut").touch()
                else:
                    self.commit_order("005-round-2.md", "ROUND: 2\nREPLACES: orders/005-older.md\n" + order_text("test -f built"))
                said = self.tick("--reviewer", self.model("clean"))
                self.assertNotIn(f"started the review of orders/{slug}.md", said)
                if stop == "cut":
                    self.assertNotIn("ceo: started", said)
                else:  # its later round starts in its place, and runs to its end before the test's folder goes
                    self.assertIn("ceo: started the run of orders/005-round-2.md", said)
                    self.wait_for(lambda: self.ended("005-round-2", "run", "result.json"), "the run of round 2 ended")
                after = self.read(slug, "review.json")
                self.assertEqual((after["verdict"], after["reason"], after["retries"]),
                                 ("blocked", before["reason"], before["retries"]))


class OutageRecovery(unittest.TestCase):
    """A login outage's recovery reopens reviews API-blocked during that spell, never outside it."""
    MODEL = "reviewer-cli --model review"
    OTHER = "other-cli --model review"
    EXIT_ERR = "it exited 1 in its first minute without an answer: ERROR: workspace routing discovery failed"
    START = datetime(2026, 12, 8, 12, tzinfo=timezone.utc).timestamp()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.repo = Path(self.folder.name).resolve()
        (self.repo / ".ceo").mkdir()
        (self.repo / "orders").mkdir()

    def stamp(self, at):
        return datetime.fromtimestamp(at, timezone.utc).isoformat()

    def review_path(self, slug):
        return self.repo / ".ceo" / "runs" / slug / "review.json"

    def block(self, slug, ended_at, why=EXIT_ERR, model=MODEL, cut=False):
        order = f"orders/{slug}.md"
        (self.repo / order).write_text("# Fixture\n\n## Goal\nCheck.\n\n## Done when\n```bash\ntrue\n```\n", encoding="utf-8")
        if cut:
            (self.repo / order).with_suffix(".cut").touch()
        retries = [self.stamp(ended_at - n) for n in (180, 120, 60)]
        record = dict(order=order, verdict="blocked", reviewer=model, reviewer_exit=1,
                      ended=self.stamp(ended_at), reason="the reviewer " + ceo_agents.THREE_TODAY + why, retries=retries)
        path = self.review_path(slug)
        path.parent.mkdir(parents=True, exist_ok=True)
        ceo_agents.write_json(path, record)
        return record

    def verdict(self, slug):
        return ceo_agents.read_json(self.review_path(slug))["verdict"]

    def run_clock(self, replies):
        clock = [self.START]
        patches = (
            patch.object(ceo_agents.time, "time", side_effect=lambda: clock[0]),
            patch.object(ceo_agents, "now", side_effect=lambda timespec="seconds": self.stamp(clock[0])),
            patch.object(ceo_agents, "probe", side_effect=replies),
        )
        return clock, patches

    def test_heals_reviews_blocked_during_an_outage_and_leaves_others_blocked(self):
        clock, (p_time, p_now, p_probe) = self.run_clock([self.EXIT_ERR, self.EXIT_ERR, "", ""])
        with p_time, p_now, p_probe:
            clock[0] = self.START + 0.2
            self.block("001-same-second-before", clock[0])  # before probe failed at +0.5
            clock[0] = self.START + 0.5
            self.assertFalse(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            clock[0] = self.START + 601.5
            self.assertFalse(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            clock[0] = self.START + 700
            first = self.block("002-routing", clock[0])
            self.block("003-forbidden", clock[0], why="API Error: 403 Forbidden")
            self.block("004-other-program", clock[0], model=self.OTHER)
            self.block("005-cut", clock[0], cut=True)
            ceo_agents.heal(self.repo)
            for slug in ("001-same-second-before", "002-routing", "003-forbidden", "004-other-program", "005-cut"):
                self.assertEqual(self.verdict(slug), "blocked", slug)
            clock[0] = self.START + 1202.5
            self.assertTrue(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            self.assertTrue(ceo_agents.healthy(self.repo, self.OTHER, answers=False))
            # A manual '*' hold still keeps the block held until removed.
            login = self.repo / ".ceo" / "login.json"
            saved = ceo_agents.read_json(login)
            ceo_agents.write_json(login, {**saved, "*": [clock[0], "manual hold"]})
            ceo_agents.heal(self.repo)
            self.assertEqual(self.verdict("002-routing"), "blocked")
            ceo_agents.write_json(login, saved)
            clock[0] = self.START + 1210
            self.block("006-after-recovery", clock[0])
            ceo_agents.heal(self.repo)
            self.assertEqual(self.verdict("001-same-second-before"), "blocked")
            self.assertEqual(self.verdict("002-routing"), "retry")
            healed = ceo_agents.read_json(self.review_path("002-routing"))
            self.assertEqual((healed["retries"], healed["ended"]), (first["retries"], first["ended"]))
            self.assertEqual(self.verdict("003-forbidden"), "retry")
            self.assertEqual(self.verdict("004-other-program"), "blocked")
            self.assertEqual(self.verdict("005-cut"), "blocked")
            self.assertEqual(self.verdict("006-after-recovery"), "blocked")
            # Re-blocking after recovery does not loop on the closed outage spell.
            clock[0] = self.START + 1220
            self.block("002-routing", clock[0])
            ceo_agents.heal(self.repo)
            self.assertEqual(self.verdict("002-routing"), "blocked")

    def test_heal_probes_an_expired_outage_even_with_a_recent_answer_and_creates_no_file_when_healthy(self):
        clock, (p_time, p_now, p_probe) = self.run_clock(["", self.EXIT_ERR, ""])
        with p_time, p_now, p_probe as probe:
            self.assertTrue(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            self.assertFalse((self.repo / ".ceo" / "login-spells.json").exists())
            self.block("001-no-outage", self.START + 10)
            clock[0] = self.START + 20
            ceo_agents.heal(self.repo)
            self.assertEqual(self.verdict("001-no-outage"), "blocked")
            clock[0] = self.START + 601
            self.assertFalse(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            self.block("002-first", self.START + 700)
            self.block("003-second", self.START + 710)
            ceo_agents.write_json(self.repo / ".ceo" / "answered.json", {self.MODEL: self.START + 1150})
            clock[0] = self.START + 1202  # failure cache expired; heal() must probe instead of trusting answered.json
            ceo_agents.heal(self.repo)
            self.assertEqual(probe.call_count, 3)
            self.assertEqual((self.verdict("001-no-outage"), self.verdict("002-first"), self.verdict("003-second")),
                             ("blocked", "retry", "retry"))

    def test_hour_gap_multiple_spells_shared_program_upgrade_fallback_and_corrupt_state(self):
        clock, (p_time, p_now, p_probe) = self.run_clock([self.EXIT_ERR, self.EXIT_ERR, "", self.EXIT_ERR, "", ""])
        alt = "reviewer-cli --model other"
        with p_time, p_now, p_probe:
            self.assertFalse(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            self.block("001-first-spell", self.START + 100)
            self.block("002-unchecked-gap", self.START + 2000)
            clock[0] = self.START + 4000  # >= 3600s after previous failure: caps first spell at last + FRESH
            self.assertFalse(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            self.block("003-second-spell", self.START + 4100, model=alt)
            clock[0] = self.START + 4601
            self.assertTrue(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            self.block("004-between-outages", self.START + 4700)
            clock[0] = self.START + 5300
            self.assertFalse(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            self.block("005-third-spell", self.START + 5400)
            clock[0] = self.START + 5901
            self.assertTrue(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            ceo_agents.heal(self.repo)  # probes alt once because alt shares reviewer-cli's spell
            self.assertEqual([self.verdict(f"00{n}-{k}") for n, k in (
                (1, "first-spell"), (2, "unchecked-gap"), (3, "second-spell"), (4, "between-outages"), (5, "third-spell"))],
                ["retry", "blocked", "retry", "blocked", "retry"])
        # Pre-existing outage.json without login-spells.json recovers cleanly.
        (self.repo / ".ceo" / "login-spells.json").unlink()
        (self.repo / ".ceo" / "login.json").unlink()
        ceo_agents.write_json(self.repo / ".ceo" / "outage.json", {"reviewer-cli": dict(since=int(self.START), last=int(self.START), why="down")})
        self.block("006-upgrade", self.START + 50)
        clock, (p_time, p_now, p_probe) = self.run_clock([""])
        clock[0] = self.START + 700
        with p_time, p_now, p_probe:
            ceo_agents.heal(self.repo)
            self.assertEqual(self.verdict("006-upgrade"), "retry")
        # Corrupt state never crashes heal() or healthy().
        ceo_agents.write_json(self.repo / ".ceo" / "outage.json", {"reviewer-cli": "bad"})
        ceo_agents.write_json(self.repo / ".ceo" / "login-spells.json", {"reviewer-cli": ["bad", [True, None], [float("inf"), 1]]})
        bad = self.block("007-odd", self.START + 800)
        ceo_agents.write_json(self.review_path("007-odd"), {**bad, "reviewer": 5, "ended": "not-a-date"})
        clock, (p_time, p_now, p_probe) = self.run_clock([""])
        clock[0] = self.START + 1500
        with p_time, p_now, p_probe:
            ceo_agents.heal(self.repo)
            self.assertTrue(ceo_agents.healthy(self.repo, self.MODEL, answers=False))
            self.assertEqual(self.verdict("007-odd"), "blocked")


if __name__ == "__main__":
    unittest.main()
