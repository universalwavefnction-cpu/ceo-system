"""The door retried after a failure, and a review that was lost."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import ceo
import ceo_decisions
import ceo_door
from ceo import held
from test_ceo import order_text
from test_door import DoorCase


class CheckClock(unittest.TestCase):
    def test_the_doors_checks_have_a_clock_of_their_own(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            self.assertEqual([ceo_door.check_clock(repo, phase) for phase in (1, 10800, 14400)], [1, 1800, 1800])
            (repo / "ceo.toml").write_text("door_timeout = 7200\n")  # a suite that runs longer says so
            self.assertEqual([ceo_door.check_clock(repo, phase) for phase in (3600, 14400)], [3600, 7200])
            for bad in ('"7200"', "0", "true", "1e999"):
                (repo / "ceo.toml").write_text(f"door_timeout = {bad}\n")
                with self.subTest(bad), self.assertRaisesRegex(ceo.Refused, "door_timeout"):
                    ceo_door.check_clock(repo, 10800)

    def test_the_deciders_brief_names_the_next_checks_clock(self):
        stall = {"slug": "617-clock", "state": "ready"}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(ceo_decisions, "owner", lambda: b""):
            repo = Path(folder)
            for config, phase, clock in (("", 600, 600), ("door_timeout = 9000\n", 3600, 3600),
                                         ("door_timeout = 900\n", 3600, 900), ("door_timeout = 0\n", 3600, None)):
                (repo / "ceo.toml").write_text(config)
                with self.subTest(config=config, phase=phase):
                    data = json.loads(ceo_decisions.brief(repo, {}, stall, phase=phase).decode().split("Quoted records:\n", 1)[1])
                    if clock is None:
                        self.assertRegex(data["door_clock"], "door_timeout")  # a broken setting is shown, not raised
                    else:
                        self.assertEqual(data["door_clock"], clock)

    def test_a_record_from_before_the_limit_was_named_still_reads(self):
        old = {"what": "./gate.sh", "exit": None, "joined": "abc"}
        self.assertEqual(ceo_door.door_failure(old), "./gate.sh ran past the wall clock on the joined commit abc")


class DoorRetry(DoorCase):
    def setUp(self):
        super().setUp()
        self.tested = self.tmp / "door-tested"
        self.work = ("--worker", self.model("own"), "--reviewer", self.model("clean"))

    def lines(self, path):
        return path.read_text().splitlines() if path.exists() else []

    def block(self, slug, script):
        # The run's own block passes; only the joined commit in the door meets this fault.
        return (f'test -f {slug}.txt || exit 1\ncase "$PWD" in */.ceo/door)\n'
                f'  git rev-parse HEAD >> "{self.tested}"\n  {script};;\nesac')

    def told(self, slug, kind):
        return [seen["sentence"] for seen in map(json.loads, self.lines(self.repo / ".ceo" / "events.jsonl"))
                if (seen["event"], seen["slug"]) == (kind, slug)]

    def door_marks(self, slug):
        return [line.split(": ", 2)[2] for line in self.lines(self.run_dir(slug) / "door.log")
                if line.startswith("== ceo ") and ": door: " in line]

    def until(self, check, what):
        self.tick_while(check, what, *self.work, timeout=300)

    def idle(self):
        self.wait_for(lambda: not held(self.repo / ".ceo" / "locks" / "door.lock"), "the door ended", 300)

    def first_failure(self, slug):
        self.assertIn("started the door", self.tick(*self.work))
        # Observe this door's failure without a pass that could already start its retry.
        self.wait_for(lambda: "door_failures" in self.read(slug) or "attention" in self.read(slug),
                      "the first door recorded its failure", 300)
        self.idle()

    def settle(self, *merged):
        self.until(lambda: all("cleared" in ceo.read_json(self.run_dir(slug) / "result.json") for slug in merged),
                   "the merges cleared")
        for _ in range(3):
            self.idle()
            self.assertNotIn("started the door", self.tick(*self.work), "a merged or parked run was taken again")
        self.idle()
        self.wait_for(lambda: not any(held(lock) for kind in ceo.RECORD
                                     for lock in (self.repo / ".ceo" / "locks").glob(f"*.{kind}")),
                      "all workers and reviews ended", 300)
        for slug in merged:
            self.assertFalse((self.run_dir(slug) / "vision.json").exists())

    def test_a_joined_done_when_that_fails_once_is_retried_by_a_later_door_and_merged(self):
        slug, once = "070-flaky", self.tmp / "failed-once"
        self.gate()
        result = self.reviewed(slug, done_when=self.block(
            slug, f'if test ! -e "{once}"; then touch "{once}"; exit 1; fi'))
        main, head = self.main(), result["head"]
        self.first_failure(slug)
        result = self.read(slug)
        self.assertNotIn("attention", result)
        first, = result["door_failures"]
        self.assertEqual(set(first), {"what", "exit", "joined", "time", "cause", "evidence"})
        self.assertEqual((first["cause"], first["evidence"]), ("done-when", {"output": []}))  # `exit 1` is no failed command
        self.assertEqual((first["what"], first["exit"], first["joined"]), ("its done-when block", 1, head))
        self.assertIsNotNone(ceo.datetime.fromisoformat(first["time"]).tzinfo)
        self.assertEqual(self.lines(self.tested), [head])
        self.assertEqual((self.main(), self.on_origin(f"refs/heads/order/{slug}")), (main, head))
        self.assertEqual(self.server()[0]["state"], "OPEN")
        self.assertNotIn("joins", result)
        self.assertNotIn("merge_commit", result)
        self.assertFalse(self.marks.exists(), "the gate ran after the failed done-when")
        why = f"its done-when block exited 1 on the joined commit {head}: done-when: no failing line named; its last output: (none)"
        retry, = self.told(slug, "retry")
        self.assertIn(f"a retry of a failed merge: {why}", retry)
        self.assertIn(f"again later: {why}", (self.repo / ".ceo" / "tick.log").read_text())
        self.until(lambda: self.settled(slug) or "attention" in self.read(slug), "the later door merged it")
        self.assertTrue(self.settled(slug), self.read(slug))
        self.settle(slug)
        self.assertEqual(self.read(slug)["door_failures"], [first])
        self.assertNotIn("attention", self.read(slug))
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertEqual(self.lines(self.tested), [head, head])
        self.assertEqual(self.lines(self.marks), [head])
        marks = self.door_marks(slug)
        clone = f"a clean clone of origin, to join main into {head}"
        self.assertEqual(marks, [clone, f"its done-when block on the joined commit {head}", clone,
                                f"its done-when block on the joined commit {head}, a retry after {why}",
                                f"./gate.sh on the joined commit {head}, a retry after {why}",
                                f"push and merge the joined commit {head}"])
        self.assertEqual((len(self.told(slug, "retry")), self.told(slug, "blocked")), (1, []))

    def test_the_retry_joins_the_main_that_moved_after_the_failure(self):
        slug, once = "071-moving", self.tmp / "failed-once"
        git = f'git --git-dir="{self.origin}"'
        move = (f'{git} update-ref refs/heads/main '
                f'"$({git} commit-tree "$({git} rev-parse "main^{{tree}}")" -p main -m moved)"')
        self.reviewed(slug, done_when=self.block(
            slug, f'if test ! -e "{once}"; then touch "{once}"; {move}; exit 1; fi'))
        began = self.main()
        self.first_failure(slug)
        moved = self.main()
        self.assertNotEqual(moved, began)
        self.assertEqual(self.on_origin(moved + "^"), began)
        self.assertNotIn("attention", self.read(slug))
        self.until(lambda: self.settled(slug) or "attention" in self.read(slug), "the new combination merged")
        self.assertTrue(self.settled(slug), self.read(slug))
        self.settle(slug)
        result = self.read(slug)
        first, = result["door_failures"]
        joined = self.on_origin(result["merged"] + "^2")
        self.assertEqual(self.on_origin(result["merged"] + "^1"), moved)
        self.assertEqual((self.on_origin(joined + "^1"), self.on_origin(joined + "^2")), (result["head"], moved))
        self.assertEqual(self.lines(self.tested), [first["joined"], joined])
        self.assertNotEqual(first["joined"], joined)
        self.assertEqual(sum(mark.startswith("a clean clone") for mark in self.door_marks(slug)), 2)
        self.assertEqual((len(self.told(slug, "retry")), self.told(slug, "blocked")), (1, []))

    def test_a_joined_gate_that_always_fails_fails_its_review_after_two_attempts_and_never_a_third(self):
        slug = "072-red-gate"
        self.one_round()  # the door's own failure is under test: test_door_fix files its round
        self.gate("exit 7")
        result = self.reviewed(slug, done_when=self.block(slug, ":"))
        main, head = self.main(), result["head"]
        self.until(lambda: self.read(slug, "review.json")["verdict"] == "fails", "the second gate failure failed it")
        self.settle()
        result = self.read(slug)
        first, second = result["door_failures"]
        self.assertEqual([(one["what"], one["exit"], one["joined"]) for one in (first, second)],
                         [("./gate.sh", 7, head)] * 2)
        why = f"./gate.sh exited 7 on the joined commit {head}: gate-test: (no output)"
        self.assertNotIn("attention", result)
        self.assertEqual(self.read(slug, "review.json")["door"].splitlines()[0], f"{why}; on its retry, {why}.")
        self.assertEqual((self.lines(self.tested), self.lines(self.marks)), ([head, head], [head, head]))
        self.assertEqual((self.main(), self.on_origin(f"refs/heads/order/{slug}")), (main, head))
        self.assertEqual(self.server()[0]["state"], "OPEN")
        self.assertTrue((self.repo / result["worktree"]).is_dir())
        self.assertEqual([len(self.told(slug, kind)) for kind in ("retry", "failed", "blocked")], [1, 1, 0])
        marks = self.door_marks(slug)
        self.assertEqual(sum(mark.startswith("a clean clone") for mark in marks), 2)
        self.assertEqual([mark for mark in marks if "a retry after" in mark],
                         [f"{what} on the joined commit {head}, a retry after {why}"
                          for what in ("its done-when block", "./gate.sh")])

    def test_a_joined_done_when_that_runs_past_the_clock_twice_fails_its_review(self):
        slug = "073-clock"
        self.one_round()
        self.gate()
        result = self.reviewed(slug, done_when=self.block(slug, "sleep 60"))
        main, head = self.main(), result["head"]
        self.work += ("--timeout", "1")
        self.until(lambda: self.read(slug, "review.json")["verdict"] == "fails", "the second timeout failed it")
        self.settle()
        result = self.read(slug)
        first, second = result["door_failures"]
        self.assertEqual([(one["what"], one["exit"], one["joined"]) for one in (first, second)],
                         [("its done-when block", None, head)] * 2)
        self.assertEqual([one["limit_seconds"] for one in (first, second)], [1, 1])
        why = f"its done-when block ran past the 1s wall clock on the joined commit {head}"
        self.assertNotIn("attention", result)
        self.assertEqual(self.read(slug, "review.json")["door"].splitlines()[0], f"{why}; on its retry, {why}.")
        self.assertEqual(self.lines(self.tested), [head, head])
        self.assertFalse(self.marks.exists(), "the gate ran after the timed out done-when")
        self.assertEqual((self.main(), self.on_origin(f"refs/heads/order/{slug}")), (main, head))
        self.assertEqual(self.server()[0]["state"], "OPEN")
        retry, = self.told(slug, "retry")
        self.assertIn(f"a retry of a failed merge: {why}", retry)
        failed, = self.told(slug, "failed")
        self.assertIn(f": at the merge, {why}; on its retry, {why}.", failed)
        self.assertEqual(self.told(slug, "blocked"), [])
        self.assertEqual(sum(mark.startswith("a clean clone") for mark in self.door_marks(slug)), 2)

    def test_a_conflict_is_parked_at_once_and_never_retried(self):
        for slug in ("074-x", "075-y"):
            self.reviewed(slug, worker="same", done_when="test -f shared.txt")
        self.until(lambda: "attention" in self.read("075-y"), "the conflict was parked")
        self.settle("074-x")
        result = self.read("075-y")
        self.assertEqual(result["conflicts"], ["shared.txt"])
        self.assertIn("conflicts with main in shared.txt", result["attention"])
        self.assertNotIn("door_failures", result)
        self.assertNotIn("merged", result)
        self.assertEqual(self.told("075-y", "retry"), [])
        self.assertEqual(len(self.told("075-y", "blocked")), 1)
        self.assertEqual([pr["state"] for pr in self.server()], ["MERGED", "OPEN"])
        # Main moved past the merge by the conflict's join round alone, filed once as for any filed order.
        self.assertEqual(self.moved(self.read("074-x")["merged"]), [f"orders/075-join-{result['head'][:7]}.md"])
        self.assertTrue((self.repo / result["worktree"]).is_dir())
        self.assertEqual(self.door_marks("075-y"), [f"a clean clone of origin, to join main into {result['head']}"])

    def test_the_retry_waits_while_a_worker_of_another_order_runs_then_follows_it(self):
        slug, once = "076-wait", self.tmp / "failed-once"
        self.reviewed(slug, done_when=self.block(
            slug, f'if test ! -e "{once}"; then touch "{once}"; exit 1; fi'))
        self.commit_order("077-busy.md")
        busy = self.ceo_bg("run", "orders/077-busy.md", "--worker",
                           self.model("wait", str(self.tmp / "started"), str(self.release)))
        self.wait_for(lambda: (self.tmp / "started-077-busy").exists(), "the other order's worker started")
        self.first_failure(slug)
        for _ in range(3):
            self.idle()
            self.assertIsNone(busy.poll(), "the other worker ended before its release")
            self.assertNotIn("started the door", self.tick(*self.work), "the retry started beside the worker")
        self.idle()
        self.assertNotIn("attention", self.read(slug))
        self.assertEqual(len(self.lines(self.tested)), 1)
        self.assertEqual(len(self.read(slug)["door_failures"]), 1)
        self.assertEqual(sum(mark.startswith("a clean clone") for mark in self.door_marks(slug)), 1)
        self.assertEqual(self.server()[0]["state"], "OPEN")
        self.release.touch()
        out, err = busy.communicate(timeout=120)
        self.assertEqual(busy.returncode, 0, out + err)
        self.until(lambda: self.settled(slug) or "attention" in self.read(slug), "the retry after the worker ended")
        self.assertTrue(self.settled(slug), self.read(slug))
        self.settle(slug, "077-busy")
        self.assertEqual(len(self.lines(self.tested)), 2)
        self.assertEqual(len(self.read(slug)["door_failures"]), 1)
        self.assertNotIn("attention", self.read(slug))
        self.assertEqual([pr["state"] for pr in self.server()], ["MERGED", "MERGED"])
        self.assertEqual((len(self.told(slug, "retry")), self.told(slug, "blocked")), (1, []))

    def test_a_pending_ceo_merge_retries_while_unrelated_work_runs(self):
        slug, once = "078-ceo-retry", self.tmp / "failed-once"
        result = self.reviewed(slug, done_when=self.block(
            slug, f'if test ! -e "{once}"; then touch "{once}"; exit 1; fi'))
        head = result["head"]
        self.commit_order("079-busy.md")
        busy = self.ceo_bg("run", "orders/079-busy.md", "--worker",
                           self.model("wait", str(self.tmp / "started"), str(self.release)))
        try:
            self.wait_for(lambda: (self.tmp / "started-079-busy").exists(), "the other order's worker started")
            self.first_failure(slug)
            self.assertNotIn("started the door", self.tick(*self.work), "retry started before CEO merge")
            # A tried or mismatched merge decision never lifts the busy-host hold.
            with mock.patch.dict(os.environ, self.env):
                for bad in ({"decision": "old", "head": head, "time": ceo.now(), "tried": ceo.now()},
                            {"decision": "wrong", "head": "0" * 40, "time": ceo.now()}):
                    ceo.note(self.repo, slug, ceo_merge=bad)
                    self.assertEqual(ceo_door.door_runs(self.repo, (("review", "079-busy"),)), [])
                ceo.note(self.repo, slug, ceo_merge={"decision": "d1", "head": head, "time": ceo.now()})
                self.assertEqual([name for name, _ in ceo_door.door_runs(self.repo, (("review", "079-busy"),))], [slug])
            self.until(lambda: self.settled(slug) or "attention" in self.read(slug), "the CEO merge retried beside the worker")
            self.assertIsNone(busy.poll(), "the other worker ended before its release")
            self.assertTrue(self.settled(slug), self.read(slug))
            self.assertEqual(len(self.lines(self.tested)), 2)
            self.assertEqual(len(self.read(slug)["door_failures"]), 1)
            self.assertNotIn("attention", self.read(slug))
            self.assertEqual(self.server()[0]["state"], "MERGED")
        finally:
            self.release.touch()
            out, err = busy.communicate(timeout=120)
        self.assertEqual(busy.returncode, 0, out + err)
        self.settle(slug, "079-busy")
        self.assertEqual([pr["state"] for pr in self.server()], ["MERGED", "MERGED"])
        self.assertEqual((len(self.told(slug, "retry")), self.told(slug, "blocked")), (1, []))


class LostReview(DoorCase):
    """Order 4's judged limit: GitHub refuses the kernel's review for a moment (a 502)."""

    def github_down_while(self, down):
        """A gh that answers 502 to every review while the file down exists."""
        shim = self.tmp / "shim"
        shim.mkdir()
        fake = self.env["PATH"].split(os.pathsep)[0]  # the fake gh of DoorCase
        (shim / "gh").write_text(f'#!/bin/sh\nif [ "$1 $2" = "pr review" ] && [ -e "{down}" ]; then\n'
                                 f'  echo "HTTP 502: Bad Gateway (https://api.github.com/graphql)" >&2; exit 1\n'
                                 f'fi\nexec "{fake}/gh" "$@"\n')
        (shim / "gh").chmod(0o755)
        self.env["PATH"] = f"{shim}{os.pathsep}{self.env['PATH']}"

    def test_a_review_github_refused_once_still_lands_on_its_pull_request(self):
        # The failing command of results/004/judge-round-3.json, finding 1, as it was written.
        down = self.tmp / "github-down"
        self.github_down_while(down)
        self.commit_order("095-post.md", order_text("test -f 095-post.txt"))
        self.assertEqual(self.ceo("run", "orders/095-post.md", "--worker", self.model("own")).returncode, 0)
        down.touch()  # GitHub is down for the moment the review is posted
        self.ceo("review", "orders/095-post.md", "--reviewer", self.model("clean"))
        down.unlink()  # and up again for every pass after
        for _ in range(3):
            self.tick("--reviewer", self.model("clean"))
            self.wait_for(lambda: not held(self.repo / ".ceo" / "locks" / "door.lock"), "the door ended")
            time.sleep(0.5)
        pr = self.server()[0]
        self.assertTrue(pr["reviews"], "the pull request has no review of the kernel's on it")

    def test_while_the_server_refuses_the_review_nothing_merges_and_one_line_says_so(self):
        down = self.tmp / "github-down"
        self.github_down_while(down)
        down.touch()  # GitHub is down when the review is posted, and stays down for two doors
        self.reviewed("096-later")
        path = self.run_dir("096-later") / "review.json"
        self.assertEqual((self.read("096-later", "review.json")["posted"], self.server()[0]["reviews"]),
                         (None, []))
        age = path.stat().st_mtime_ns
        for _ in range(2):
            door = self.door()
            self.assertEqual(door.returncode, 2, door.stdout)
            self.assertRegex(door.stdout, r"^ceo: the door takes orders/096-later\.md again later: its "
                                          r"review is not on pull request #1 yet: HTTP 502: Bad Gateway[^\n]*\n$")
            self.assertEqual((self.server()[0]["state"], self.server()[0]["reviews"]), ("OPEN", []))
        down.unlink()
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout)
        pr = self.server()[0]
        self.assertEqual(pr["state"], "MERGED")
        self.assertEqual(len(pr["reviews"]), 1, "posted more than once")
        self.assertTrue(pr["reviews"][0].startswith("The CEO kernel's review: survives."))
        self.assertEqual(self.read("096-later", "review.json")["posted"], "comment")
        self.assertEqual(path.stat().st_mtime_ns, age, "the review lost its place in the door's queue")

    def _door_stopped_after_post_ack(self):
        launch = (
            "import os, signal\n"
            "from unittest.mock import patch\n"
            "import ceo_door\n"
            "from ceo import main\n"
            "real_post = ceo_door.post\n"
            "def stop_after_ack(repo, result, review, **kwargs):\n"
            "    refusal = real_post(repo, result, review, **kwargs)\n"
            "    if review.get('posted') is not None:\n"
            "        os.kill(os.getpid(), signal.SIGTERM)\n"
            "    return refusal\n"
            "with patch.object(ceo_door, 'post', stop_after_ack):\n"
            "    raise SystemExit(main())\n"
        )
        return subprocess.run(
            [sys.executable, "-B", "-c", launch, "door"], cwd=self.repo,
            env={**self.env, "PYTHONPATH": str(Path.cwd())}, capture_output=True, text=True, timeout=60,
        )

    def test_sigterm_between_door_post_ack_and_saving_review_posts_only_once(self):
        slug, down = "097-door-ack-stop", self.tmp / "github-down"
        self.github_down_while(down)
        down.touch()
        self.reviewed(slug)
        path = self.run_dir(slug) / "review.json"
        age = path.stat().st_mtime_ns
        self.assertIsNone(self.read(slug, "review.json")["posted"])
        self.assertEqual(self.server()[0]["reviews"], [])
        down.unlink()
        stopped = self._door_stopped_after_post_ack()
        self.assertEqual(stopped.returncode, 2, stopped.stdout + stopped.stderr)
        self.assertIn("SIGTERM", stopped.stderr)
        self.assertIsNone(self.read(slug, "review.json")["posted"])
        self.assertEqual(len(self.server()[0]["reviews"]), 1, self.server())
        retried = self.door()
        self.assertEqual(retried.returncode, 0, retried.stdout + retried.stderr)
        self.assertTrue(self.settled(slug), self.read(slug))
        self.assertEqual(len(self.server()[0]["reviews"]), 1, self.server())
        self.assertEqual(self.read(slug, "review.json")["posted"], "comment")
        self.assertEqual(path.stat().st_mtime_ns, age)

    def test_sigterm_after_door_post_ack_on_ceo_merged_failing_review_posts_only_once(self):
        slug, down = "098-ceo-merge-ack-stop", self.tmp / "github-down-ceo"
        self.github_down_while(down)
        down.touch()
        self.commit_order(f"{slug}.md", order_text(f"test -f {slug}.txt"))
        self.assertEqual(self.ceo("run", f"orders/{slug}.md", "--worker", self.model("own")).returncode, 0)
        rev = self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("doubt"))
        self.assertEqual(rev.returncode, 1, rev.stdout + rev.stderr)
        self.assertEqual(self.read(slug, "review.json")["verdict"], "fails")
        self.assertIsNone(self.read(slug, "review.json")["posted"])
        self.assertEqual(self.server()[0]["reviews"], [])
        ceo.note(self.repo, slug, ceo_merge={"decision": "d-ack", "head": self.read(slug)["head"], "time": ceo.now()})
        down.unlink()
        stopped = self._door_stopped_after_post_ack()
        self.assertEqual(stopped.returncode, 2, stopped.stdout + stopped.stderr)
        self.assertIn("SIGTERM", stopped.stderr)
        self.assertEqual(len(self.server()[0]["reviews"]), 1, self.server())
        retried = self.door()
        self.assertEqual(retried.returncode, 0, retried.stdout + retried.stderr)
        self.assertTrue(self.settled(slug), self.read(slug))
        posts = self.server()[0]["reviews"]
        self.assertEqual(len(posts), 1, posts)
        self.assertTrue(posts[0].startswith("The CEO kernel's review: fails."), posts[0])
        self.assertEqual(self.read(slug, "review.json")["posted"], "comment")
