"""A review a capacity floor holds waits as a queued run does: no CEO is sent, nothing is asked (order 504)."""
import json, os, shlex, shutil, sys, unittest
from pathlib import Path
import ceo
from test_filed import stall_clock
from test_tick import TickCase


class QueuedReview(TickCase):
    def test_a_review_the_memory_budget_holds_sends_no_ceo_keeps_its_alarm_and_starts_once_room_returns(self):
        conf, mark, script = self.repo / "ceo.toml", self.tmp / "ceo-started", self.tmp / "decider.py"
        script.write_text("import json, sys\nopen(sys.argv[1], 'a').write('+')\nsys.stdin.read()\n"
                          "print(json.dumps({'decision': 'ask', 'reason': 'a test', 'question': 'Go on?'}))\n")
        conf.write_text(conf.read_text() + "ceo = " + json.dumps(shlex.join([sys.executable, str(script), str(mark)])) + "\n")
        self.addCleanup(lambda: [self.wait_for(lambda: not ceo.held(one / "lock") and not ceo.held(one / "launch"),
                                               "a CEO ended") for one in (self.repo / ".ceo/decisions").glob("*")])
        self.commit_order("001-queued.md")
        built = self.ceo("run", "orders/001-queued.md", "--worker", self.model("build"))
        self.assertEqual(built.returncode, 0, built.stderr)
        home = Path(self.env["CEO_HOME"])
        home.mkdir(exist_ok=True)
        (home / "machine.toml").write_text("memory_budget_gb = 0\n")  # every agent's share is refused
        stall_clock(self, 0)
        reviewer = ("--reviewer", self.model("clean"))
        said = [self.tick(*reviewer) for _ in range(3)]
        self.assertIn("ceo: not started: the review of orders/001-queued.md: the machine's memory budget is spent", said[0])
        self.assertEqual(list((self.repo / ".ceo/decisions").glob("*/stall.json")), [], "a CEO was sent for a queued review")
        self.assertFalse(mark.exists(), "the CEO command started for a queued review")
        self.assertEqual(list((self.repo / ".ceo/waiting").glob("*.json")), [], "a queued review asked a question")
        self.assertTrue((self.repo / ".ceo/stalls/001-queued.json").exists(), "the queued review is not held")
        reason = ceo.read_json(self.repo / ".ceo/ready/001-queued.json").get("reason", "")
        self.assertTrue(reason.startswith("the machine's memory budget is spent: "), reason)
        line = f"- `001-queued` is eligible and not started: {reason.rstrip('.')}."  # the queue's alarm, said once
        self.assertEqual((self.repo / "STATUS.md").read_text().split("## Held\n", 1)[1].count(line), 1)
        bells = [one for one in map(ceo.read_json, (self.repo / ".ceo/bells").glob("*.json")) if one.get("kind") == "unstarted"]
        self.assertEqual([one["line"] for one in bells], [f"`001-queued` is eligible and not started: {reason}"])
        (home / "machine.toml").write_text("memory_budget_gb = 64\n")  # room returns
        # The review it starts is slow to take its lock, as on a busy machine: its git in prepare() waits 10 s, so
        # this pass's stall watch and dispatcher run while it is at work without its lock.
        slow = self.tmp / "slow"
        slow.mkdir()
        (slow / "git").write_text('#!/bin/sh\ncase "$1 $2 $(pwd -P)" in "rev-parse --show-toplevel "*/orders) sleep 10;; esac\n'
                                  f'exec "{shutil.which("git")}" "$@"\n')
        (slow / "git").chmod(0o755)
        started = self.ceo("tick", *reviewer, env={**self.env, "PATH": f"{slow}{os.pathsep}{self.env['PATH']}"})
        self.assertEqual(started.returncode, 0, started.stderr)
        self.assertIn("ceo: started the review of orders/001-queued.md", started.stdout)
        self.assertEqual(list((self.repo / ".ceo/decisions").glob("*/stall.json")), [], "a CEO was sent as the review started")
        # review.json is written only when the review ends, so a missing record is a review not yet ended.
        self.wait_for(lambda: ceo.read_json(self.run_dir("001-queued") / "review.json").get("verdict") == "survives"
                      and not ceo.held(self.repo / ".ceo/locks/001-queued.review"), "the queued review ended", timeout=180)
        self.tick(*reviewer)
        self.assertEqual(ceo.read_json(self.repo / ".ceo/ready/001-queued.json").get("reason"), "")
        self.assertNotIn(line, (self.repo / "STATUS.md").read_text())
        # Once the review ran the piece holds on a new stop, its attention (this project has no origin), which the guard
        # hands the decider past its row's deadline (stall_minutes is 0 here); no CEO is ever sent for the queue.
        sent = [ceo.read_json(one).get("row", {}).get("state") for one in (self.repo / ".ceo/decisions").glob("*/stall.json")]
        self.assertIn("this project has no origin", ceo.read_json(self.run_dir("001-queued") / "result.json")["attention"])
        self.assertEqual(set(sent) - {"result.json: attention"}, set(), "a CEO was sent for the queue once the review ran")
        self.assertTrue(sent or not mark.exists(), "the CEO command started once the review ran")



if __name__ == "__main__":
    unittest.main()
