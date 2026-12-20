"""A review blocked for good is made again: once more in a fresh copy, then by each stand-in reviewer at most once (never
its builder, its builder's vendor, nor a Claude reviewer for a Claude build), then the stall clock wakes the decider."""
import json
import os
import time
import unittest
from unittest.mock import patch

import ceo
import ceo_again
import ceo_agents
import ceo_status
from test_ceo import order_text
from test_tick import TickCase

REASONS = ("no copy of commit abc could be made: fatal", "the reviewer could not start: [Errno 2] No such file",
           "the reviewer ran past the 5s wall clock: stopped", "a replayed command ran past the 60s wall clock and no finding counts",
           "ceo.py itself stopped: OSError(28, 'No space left on device')")


class ReviewStandIn(TickCase):
    def setUp(self):
        super().setUp()
        self.programs = {}
        for name in ("astra", "neon", "codex", "claude-x"):
            program = self.tmp / "bin" / name
            program.parent.mkdir(exist_ok=True)
            program.write_text("#!/bin/sh\nexit 0\n")
            program.chmod(0o755)
            self.programs[name] = str(program)

    def config(self, *lines):
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("\n".join(lines) + "\n")

    def top(self, *lines):  # keys of ceo.toml's own, before any [table]
        path = self.repo / "ceo.toml"
        path.write_text("\n".join(lines) + "\n" + path.read_text())

    def workers(self, astra="openai", neon="google"):
        self.config("[workers]", f"astra = {json.dumps(self.programs['astra'])}", f"neon = {json.dumps(self.programs['neon'])}",
                    "[vendor]", *([f'astra = "{astra}"'] if astra else []), *([f'neon = "{neon}"'] if neon else []))

    def blocked(self, slug, reason=REASONS[2], worker=None, named=None, **review):
        text = order_text("test -f built") + (f"\n## Worker\n{named}\n" if named else "")
        self.commit_order(f"{slug}.md", text)
        folder = self.run_dir(slug)
        folder.mkdir(parents=True)
        ceo.write_json(folder / "result.json", {"order": f"orders/{slug}.md", "state": "done", "head": self.git("rev-parse", "HEAD"),
                                                "worker": worker or self.model("build")})
        ceo.write_json(folder / "review.json", {"order": f"orders/{slug}.md", "verdict": "blocked", "reason": reason,
                                                "reviewer": self.model("late"), **review})
        return folder / "review.json"

    def heal(self):
        with patch.dict(os.environ, self.env):
            ceo_agents.heal(self.repo)

    def test_each_final_reason_is_made_once_more_in_a_fresh_copy(self):
        paths = [self.blocked(f"00{n}-blocked", reason) for n, reason in enumerate(REASONS, 1)]
        self.heal()
        for path, reason in zip(paths, REASONS):
            with self.subTest(reason=reason):
                found = ceo.read_json(path)
                self.assertEqual(found["verdict"], "retry")
                self.assertEqual(found["reason"], f"the next pass reviews it once more in a fresh copy: {reason}")
                self.assertEqual([(one["reviewer"], one["why"]) for one in found["again"]], [(self.model("late"), reason)])
                self.assertNotIn("stand_in", found)
        self.assertFalse(list((self.repo / ".ceo").glob("waiting/*.json")), "an ask was written")

    def test_a_block_of_its_own_kind_is_not_this_movers(self):
        path = self.blocked("001-own", "it touches LESSONS.md, which only the kernel writes")
        self.heal()
        self.assertEqual(ceo.read_json(path)["verdict"], "blocked")

    def test_then_each_stand_in_once_and_then_none(self):
        self.workers()
        once = {"at": "t", "reviewer": self.model("late"), "why": REASONS[2]}
        path = self.blocked("001-chain", again=[once])
        self.heal()
        found = ceo.read_json(path)
        self.assertEqual((found["verdict"], found["stand_in"]), ("retry", "astra"))
        self.assertEqual([one["reviewer"] for one in found["again"]], [self.model("late"), "astra"])
        self.assertTrue(found["reason"].startswith("the next pass reviews it by the stand-in astra: "), found["reason"])
        ceo.write_json(path, {**found, "verdict": "blocked", "reason": REASONS[2], "reviewer": self.programs["astra"]})
        self.heal()
        found = ceo.read_json(path)
        self.assertEqual((found["verdict"], found["stand_in"], len(found["again"])), ("retry", "neon", 3))
        spent = {**found, "verdict": "blocked", "reason": REASONS[2], "reviewer": self.programs["neon"]}
        ceo.write_json(path, spent)
        self.heal()
        self.assertEqual(ceo.read_json(path), spent, "a spent chain was made again")

    def test_a_stand_in_is_never_the_builder_its_vendor_nor_one_tried(self):
        once = [{"at": "t", "reviewer": self.model("late"), "why": REASONS[2]}]
        cases = {  # slug: (builder's program, its ## Worker, again so far, ceo.toml lines, the stand-in named)
            "001-builder": (None, "astra", once, (), "neon"),
            "002-vendor": (self.programs["codex"], None, once, (), "neon"),
            "003-tried": (None, None, [*once, {"at": "t", "reviewer": "astra", "why": REASONS[2]}], (), "neon"),
            "004-unlisted": (None, None, once, ('standin_reviewers = ["ghost", "neon"]',), "neon"),
        }
        self.workers()
        for slug, (worker, named, again, lines, want) in cases.items():
            with self.subTest(slug=slug):
                saved = (self.repo / "ceo.toml").read_text()
                self.top(*lines)
                path = self.blocked(slug, worker=worker, named=named, again=again)
                self.heal()
                self.assertEqual(ceo.read_json(path).get("stand_in"), want)
                (self.repo / "ceo.toml").write_text(saved)

    def test_never_a_claude_reviewer_for_a_claude_build(self):
        self.workers(astra=None, neon=None)  # both by their names Claude's, as the stub builder is
        self.top("same_vendor_review = true")
        once = [{"at": "t", "reviewer": self.model("late"), "why": REASONS[2]}]
        path = self.blocked("001-claude", again=once)
        self.heal()
        found = ceo.read_json(path)
        self.assertEqual((found["verdict"], found.get("stand_in")), ("blocked", None), "a Claude build got a Claude stand-in")
        self.assertEqual(ceo_again.next_stand_in(self.repo, "001-claude", found), None)

    def test_a_held_review_lock_or_a_cut_order_is_left_alone(self):
        held = self.blocked("001-held")
        cut = self.blocked("002-cut")
        (self.repo / "orders" / "002-cut.cut").touch()
        lock = ceo.claim(self.repo / ".ceo" / "locks" / "001-held.review")
        try:
            self.heal()
        finally:
            os.close(lock)
        for path in (held, cut):
            self.assertEqual(ceo.read_json(path)["verdict"], "blocked")
        self.heal()
        self.assertEqual(ceo.read_json(held)["verdict"], "retry", "a free lock did not let it move")

    def test_a_spent_chain_waits_for_the_stall_clock_and_the_decider(self):
        self.top("stall_minutes = 0")
        again = [{"at": "t", "reviewer": who, "why": REASONS[2]} for who in (self.model("late"), "astra", "neon")]
        path = self.blocked("001-spent", again=again)
        (self.repo / ".ceo" / "ready").mkdir(parents=True, exist_ok=True)
        ceo.write_json(self.repo / ".ceo" / "ready" / "001-spent.json", {"since": "2026-01-01T00:00:00+00:00", "reason": ""})
        old = time.time() - 600
        for one in path.parent.glob("*"):
            os.utime(one, (old, old + (one == path)))  # the review, its last record
        self.heal()
        self.assertEqual(ceo.read_json(path)["verdict"], "blocked")
        with patch.dict(os.environ, self.env):
            ceo_status.watch_stalls(self.repo)
        stall = ceo.read_json(self.repo / ".ceo" / "stalls" / "001-spent.json")
        self.assertEqual(stall.get("state"), "blocked", "the spent chain's stop was not handed to the decider")

    def test_the_stand_in_judges_a_review_whose_reviewer_ran_past_its_clock(self):
        astra = self.tmp / "astra"  # a stand-in of another vendor than the stub builder's
        astra.write_text(f"#!/bin/sh\nexec {self.model('clean')} \"$@\"\n")
        astra.chmod(0o755)
        self.config("[workers]", f"astra = {json.dumps(str(astra))}", "[vendor]", 'astra = "openai"')
        self.commit_order("001-judged.md")
        args = ("--worker", self.model("build"), "--reviewer", self.model("late"), "--timeout", "5")
        review = self.run_dir("001-judged") / "review.json"
        read = lambda: json.loads(review.read_text()) if review.exists() else {}
        self.wait_for(lambda: self.tick(*args) is not None and read().get("verdict") == "survives", "the stand-in judged it", 150)
        done = read()
        self.assertEqual((done["reviewer"]["command"], done["stand_in"]), (str(astra), "astra"))
        self.assertEqual([one["reviewer"] for one in done["again"]], [self.model("late"), "astra"])
        self.assertTrue(done["again"][0]["why"].startswith("the reviewer ran past the 5s wall clock"), done["again"])
        self.assertNotEqual(done["reviewer"]["command"], self.read("001-judged")["worker"], "the builder reviewed its own build")
        self.assertFalse(list((self.repo / ".ceo").glob("waiting/*.json")), "a question waits for the owner")

    def test_a_stand_in_that_gives_no_verdict_runs_once_and_yields_to_the_next(self):
        calls, limit = self.tmp / "calls", self.tmp / "limit"
        limit.touch()  # while it exists, the stub ends with an api error
        for name, mode in (("astra", ("limit", str(limit))), ("neon", ("garbage",))):
            program = self.tmp / name
            # A wrapper says its model for --print-model, which the kernel asks before each review: no review call.
            program.write_text(f"#!/bin/sh\n[ \"$1\" = --print-model ] && echo {name}-6 && exit 0\n"
                               f"echo {name} >> {calls}\nexec {self.model(*mode)} \"$@\"\n")
            program.chmod(0o755)
            self.programs[name] = str(program)
        self.workers()
        self.commit_order("001-none.md")
        args = ("--worker", self.model("build"), "--reviewer", self.model("late"), "--timeout", "2")
        review = self.run_dir("001-none") / "review.json"
        read = lambda: json.loads(review.read_text()) if review.exists() else {}
        spent = lambda: read().get("verdict") == "blocked" and len(read().get("again", ())) == 3
        self.wait_for(lambda: self.tick(*args) is not None and spent(), "both stand-ins were tried", 150)
        for _ in range(3):
            self.tick(*args)
            time.sleep(0.3)
        done = read()
        self.assertEqual(calls.read_text().split(), ["astra", "neon"], "a stand-in ran more than once")
        self.assertEqual([one["reviewer"] for one in done["again"]], [self.model("late"), "astra", "neon"])
        self.assertEqual((done["verdict"], done["stand_in"]), ("blocked", "neon"))
        self.assertTrue(done["reason"].startswith("the stand-in reviewer gave no verdict, neon: "), done["reason"])
        self.assertIn("weekly limit", done["again"][2]["why"], "Astra's api error is not why Neon took it")
        self.assertFalse(list((self.repo / ".ceo").glob("waiting/*.json")), "a question waits for the owner")


if __name__ == "__main__":
    unittest.main()
