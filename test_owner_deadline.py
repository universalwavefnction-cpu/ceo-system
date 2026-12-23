"""No wait but the owner's taste, a blocker or his try outlives its deadline: past stall_minutes any other waiting row is
moved aside, kept whole, with a `moving` event, and the decider takes the stop; real ticks of the stub models."""
import json
import os
import shlex
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone

import ceo
import ceo_waits
import test_bug_door
from test_tick import TickCase

OLD = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()


class OwnerDeadline(TickCase):
    def rows(self, **rows):
        waiting = self.repo / ".ceo" / "waiting"
        waiting.mkdir(parents=True, exist_ok=True)
        for slug, row in rows.items():
            ceo.write_json(waiting / f"{slug}.json", {"order": f"orders/{slug}.md", "title": slug, **row,
                                                      "asks_owner": ceo.asks_owner(row)})
        return waiting

    def events(self):
        return [one for one in ceo.events(self.repo)[0] if one.get("event") == "moving"]

    def test_only_taste_blocker_and_try_wait_past_the_deadline(self):
        why = "CEO timed out after 1800 seconds"
        owner = dict(question="Which one?", detail="Its pick.", decision="b" * 64, pick="the first", why_yours="calmer", time=OLD)
        waiting = self.rows(**{
            "001-echo": dict(question=f"How should this stop proceed: {why}?", detail=why, decision="a" * 64, time=OLD),
            "002-interrupted": dict(question="How should this stop proceed?", detail="CEO process interrupted",
                                    decision="c" * 64, time=OLD),
            "003-legacy": dict(question="Should it ship?", detail="Asked before the three kinds.", decision="d" * 64, time=OLD),
            "004-bug": dict(question=ceo.CANNOT, detail="It could not be reproduced.", bug=4, time=OLD),
            "005-fresh": dict(question=f"How should this stop proceed: {why}?", detail=why, decision="e" * 64,
                              time=datetime.now(timezone.utc).isoformat()),
            "006-taste": dict(owner, kind="taste", shows="mocks/a.png"),
            "007-blocker": dict(owner, kind="blocker", act="sign in to the account"),
            "008-try": dict(owner, kind="try", shows="the build"),
            "009-capped": dict(question="How should this stop proceed: join 4 exceeds `join_cap` 3?",
                               detail="join 4 exceeds `join_cap` 3", decision="join-cap-009-capped", time=OLD),
        })
        (waiting / "010-unreadable.json").write_text("{not json")
        os.utime(waiting / "010-unreadable.json", (time.time() - 7200,) * 2)
        before = {path.name: path.read_bytes() for path in waiting.glob("*.json")}
        with open(self.repo / "ceo.toml", "a") as conf:
            conf.write("stall_minutes = 30\n")
        moved = ceo_waits.aside(self.repo)
        self.assertEqual(moved, ["001-echo", "002-interrupted", "003-legacy", "004-bug", "010-unreadable"])
        self.assertEqual(sorted(path.stem for path in waiting.glob("*.json")),
                         ["005-fresh", "006-taste", "007-blocker", "008-try", "009-capped"])
        aside = {path.name.rsplit("-", 1)[0]: path.read_bytes() for path in (waiting / "expired").glob("*.json")}
        self.assertEqual(aside, {f"{slug}": before[f"{slug}.json"] for slug in moved}, "a row was not kept whole")
        said = self.events()
        self.assertEqual(sorted(one["slug"] for one in said), moved)
        self.assertTrue(all("30 minutes" in one["sentence"] for one in said), said)
        self.assertEqual(ceo_waits.aside(self.repo), [], "a kept row moved on a second pass")

    def test_a_pass_never_waits_for_a_ruling_being_saved_and_the_next_one_moves_the_wait(self):
        waiting = self.rows(**{"001-echo": dict(question="How should this stop proceed?", detail="", decision="a" * 64, time=OLD)})
        lock = ceo.claim(self.repo / ".ceo" / "asks.lock")
        try:
            self.assertEqual(ceo_waits.aside(self.repo), [])  # a blocking take would hang here: flock is per open file
        finally:
            os.close(lock)
        self.assertTrue((waiting / "001-echo.json").exists(), "a row moved beside the holder of the turn")
        self.assertEqual(self.events(), [])
        self.assertEqual(ceo_waits.aside(self.repo), ["001-echo"])
        self.assertFalse(ceo.held(self.repo / ".ceo" / "asks.lock"), "the turn was not given back")

    def test_a_wait_the_decider_must_end_loses_its_hold_and_a_taste_ask_keeps_it(self):
        repo, seen = self.repo, self.tmp / "decided.jsonl"
        (self.tmp / "decider.py").write_text("import json, sys\nstall = json.loads(sys.stdin.read().split('Quoted records:\\n', 1)[1])['stall']\n"
                                             f"open({str(seen)!r}, 'a').write(stall['slug'] + '\\n')\n"
                                             "print(json.dumps({'decision': 'cut', 'reason': 'The CEO cuts it.'}))\n")
        with (repo / "ceo.toml").open("a") as conf:
            conf.write(f"stall_minutes = 0\nceo = {json.dumps(shlex.join([sys.executable, '-B', str(self.tmp / 'decider.py')]))}\n")
        for name in ("001-held", "002-review", "003-taste"):
            self.commit_order(f"{name}.md")
        head, then = self.git("rev-parse", "main"), time.time() - 7200
        folder = self.run_dir("001-held")
        folder.mkdir(parents=True)
        ceo.write_json(folder / "result.json", {"order": "orders/001-held.md", "title": "001-held", "state": "failed",
                                                "reason": "the worker exited 1", "head": head})
        os.utime(folder / "result.json", (then, then))
        (repo / ".ceo" / "ready").mkdir(parents=True, exist_ok=True)
        ceo.write_json(repo / ".ceo" / "ready" / "001-held.json", {"since": OLD, "reason": ""})
        run = self.ceo("run", "orders/002-review.md", "--worker", self.model("build"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        why, asked = "CEO timed out after 1800 seconds", datetime.now(timezone.utc).isoformat()
        waiting = self.rows(**{
            "001-held": dict(question=f"How should this stop proceed: {why}?", detail=why, decision="a" * 64, time=OLD),
            "002-review": dict(question="Should it ship?", detail="Asked before the three kinds.", decision="c" * 64, time=asked),
            "003-taste": dict(question="Which of the two mocks?", detail="A taste pick.", decision="b" * 64, kind="taste",
                              shows="mocks/a.png", pick="the first", why_yours="it is calmer", time=asked)})
        args = ("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.tick_until(lambda: (repo / "orders" / "001-held.cut").exists(), "the decider took the stop of 001-held", *args)
        review = self.run_dir("002-review") / "review.json"
        self.tick_until(lambda: review.exists() and self.read("002-review", "review.json").get("verdict") == "survives",
                        "the review of 002-review ran", *args)
        for slug in ("001-held", "002-review"):
            self.assertTrue(list((waiting / "expired").glob(f"{slug}-*.json")), f"{slug}'s row was not set aside")
        self.assertTrue((waiting / "003-taste.json").exists(), "the owner's taste ask lost its wait")
        self.assertFalse((repo / ".ceo" / "runs" / "003-taste").exists(), "the order held on a taste ask started")
        decided = seen.read_text().split()
        self.assertEqual(decided[:1], ["001-held"])
        self.assertNotIn("003-taste", decided)


class CannotReproduce(test_bug_door.BugCase):
    def test_an_expired_cannot_reproduce_wait_is_asked_once_and_its_failed_run_goes_to_the_decider(self):
        repo, seen, slug = self.repo, self.tmp / "decided.jsonl", "001-bug-1-reproduce"
        (self.tmp / "decider.py").write_text("import json, sys\nstall = json.loads(sys.stdin.read().split('Quoted records:\\n', 1)[1])['stall']\n"
                                             f"open({str(seen)!r}, 'a').write(stall['slug'] + '\\n')\n"
                                             "print(json.dumps({'decision': 'cut', 'reason': 'The CEO cuts it.'}))\n")
        self.assertEqual(self.bug(test_bug_door.REPORT).returncode, 0)
        self.asked()
        config = repo / "ceo.toml"
        config.write_text(f"stall_minutes = 0\nceo = {json.dumps(shlex.join([sys.executable, '-B', str(self.tmp / 'decider.py')]))}\n"
                          + config.read_text())
        self.tick_until(lambda: (repo / "orders" / f"{slug}.cut").exists(), "the decider cut the failed reproduction",
                        "--worker", self.model("bug", "cannot"), *self.work)
        self.assertEqual(seen.read_text().split()[:1], [slug])
        self.assertEqual(len(list((repo / ".ceo" / "waiting" / "expired").glob(f"{slug}-*.json"))), 1, "it was asked again")
        self.assertFalse((repo / ".ceo" / "waiting" / f"{slug}.json").exists())
        waits = [one for one in ceo.events(repo)[0] if one.get("event") == "waiting" and one.get("slug") == slug]
        self.assertEqual(len(waits), 1, "the cannot-reproduce question was put more than once")


if __name__ == "__main__":
    unittest.main()
