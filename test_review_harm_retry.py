"""Order 811 round 2: redacted harmless findings stay distinct in book.jsonl; interrupted PR posts publish once."""
import json
import os
import signal
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_review
import test_door
import test_review_harm
import test_review_replay
from ceo_base import held, to_make
from test_ceo import order_text


class RedactedNotesAndPostRetry(unittest.TestCase):
    def _replay_args(self, order, reviewer):
        launch = (
            "from unittest.mock import patch\n"
            "from ceo import main\n"
            "from tools import replay_box\n"
            "with patch.object(replay_box, 'prepare', return_value=(['bash', '-c'], None)):\n"
            "    raise SystemExit(main())\n"
        )
        return [sys.executable, "-B", "-c", launch, "review", order, "--reviewer", reviewer]

    def _built_door(self, slug):
        case = test_door.DoorCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.commit_order(f"{slug}.md", order_text(f"test -f {slug}.txt"))
        built = case.ceo("run", f"orders/{slug}.md", "--worker", case.model("own"))
        self.assertEqual(built.returncode, 0, built.stderr)
        return case

    def test_distinct_harmless_findings_survive_redaction_collisions_and_retry_without_duplicates(self):
        case = test_review_replay.Replay()
        case.setUp()
        self.addCleanup(case.doCleanups)

        # Case 1: distinct tokens redact to identical claim/command while rules differ.
        tok_a, tok_b = "ghp_" + "a" * 36, "ghp_" + "b" * 36
        pair = [
            {"claim": f"The cosmetic marker {tok_a} is missing.", "command": f"test -f {tok_a}.txt",
             "exit": 1, "harm": False, "rule": "Keep the first marker."},
            {"claim": f"The cosmetic marker {tok_b} is missing.", "command": f"test -f {tok_b}.txt",
             "exit": 1, "harm": False, "rule": "Keep the second marker."},
        ]
        rec1 = {"order": "orders/001-fixture.md", "commit": case.head, "verdict": "survives", "findings": pair}
        ceo_review.note_harmless(case.repo, rec1)
        raw = case.git("show", "main:book.jsonl")
        self.assertNotIn(tok_a, raw)
        self.assertNotIn(tok_b, raw)
        rows = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual([r["rule"] for r in rows], ["Keep the first marker.", "Keep the second marker."])
        head_after_pair = case.git("rev-parse", "main")
        ceo_review.note_harmless(case.repo, rec1)
        self.assertEqual(case.git("rev-parse", "main"), head_after_pair)

        # Case 2: distinct secrets redact EVERY displayed field identically (no rule/harm_why).
        tok_c = "ghp_" + "c" * 36
        env_a, env_b = "canary-gh-secret-one", "canary-telegram-secret-two"
        same_display = [
            {"claim": f"Saw {env_a} in comment.", "command": f"test -f {env_a}.txt", "exit": 1, "harm": False},
            {"claim": f"Saw {env_b} in comment.", "command": f"test -f {env_b}.txt", "exit": 1, "harm": False},
        ]
        third = {"claim": f"Saw {tok_c} in comment.", "command": f"test -f {tok_c}.txt", "exit": 1, "harm": False}
        with patch.dict(os.environ, {"GH_TOKEN": env_a, "TELEGRAM_BOT_TOKEN": env_b}):
            rec2 = {"order": "orders/002-same.md", "commit": case.head, "verdict": "survives", "findings": same_display}
            ceo_review.note_harmless(case.repo, rec2)
            raw2 = case.git("show", "main:book.jsonl")
            for secret in (env_a, env_b, tok_c):
                self.assertNotIn(secret, raw2)
            rows2 = [json.loads(line) for line in raw2.splitlines() if json.loads(line)["order"] == "orders/002-same.md"]
            self.assertEqual(len(rows2), 2, rows2)
            self.assertEqual([r["finding"] for r in rows2], ["Saw [REDACTED] in comment."] * 2)
            self.assertEqual([r["command"] for r in rows2], ["test -f [REDACTED].txt"] * 2)
            # Retrying with the same two findings (even with an exact raw duplicate) makes no new commit.
            head_two = case.git("rev-parse", "main")
            ceo_review.note_harmless(case.repo, {**rec2, "findings": [same_display[0], same_display[0], same_display[1]]})
            self.assertEqual(case.git("rev-parse", "main"), head_two)
            # Retrying with a third distinct redacted finding adds only that one row.
            ceo_review.note_harmless(case.repo, {**rec2, "findings": [*same_display, third]})
            rows3 = [json.loads(line) for line in case.git("show", "main:book.jsonl").splitlines()
                     if json.loads(line)["order"] == "orders/002-same.md"]
            self.assertEqual(len(rows3), 3, rows3)

    def test_sigterm_after_pr_accepts_verdict_retries_once_even_with_new_summary_and_merges(self):
        slug = "006-pr-reply"
        order = f"orders/{slug}.md"
        case = self._built_door(slug)
        ready = case.tmp / "pr-review-accepted"
        with (case.tmp / "fakebin" / "gh").open("a") as gh:
            gh.write(
                '\nif command == ["pr", "review"] and not os.path.exists(os.environ["REVIEW_ACCEPTED"]):\n'
                '    import time\n'
                '    open(os.environ["REVIEW_ACCEPTED"], "w").close()\n'
                '    time.sleep(60)\n'
            )
        rev1 = test_review_harm.ReviewHarm._reviewer(self, case.tmp, "pr-reply-1", {
            "summary": "Only a cosmetic finding.",
            "findings": [{"claim": "A comment lacks punctuation.", "command": "false", "harm": False}],
        })
        rev2 = test_review_harm.ReviewHarm._reviewer(self, case.tmp, "pr-reply-2", {
            "summary": "Fresh retry wording for the same survives verdict.",
            "findings": [{"claim": "A comment lacks punctuation.", "command": "false", "harm": False}],
        })
        env = {**case.env, "PYTHONPATH": str(Path.cwd()), "REVIEW_ACCEPTED": str(ready)}
        opts = dict(cwd=case.repo, env=env, text=True)
        proc = subprocess.Popen(self._replay_args(order, rev1), stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opts)
        self.addCleanup(lambda: (proc.kill(), proc.communicate()))
        case.wait_for(lambda: ready.exists() or proc.poll() is not None, "the PR received its review")
        if not ready.exists():
            self.fail(f"PR review did not reach hook: {proc.communicate()}")
        self.assertEqual(len(case.server()[0]["reviews"]), 1)
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=30)
        self.assertTrue(to_make(case.run_dir(slug) / "review.json"))
        case.wait_for(lambda: not held(case.repo / ".ceo" / "locks" / f"{slug}.review"), "review lock released")
        retried = subprocess.run(self._replay_args(order, rev2), capture_output=True, timeout=60, **opts)
        self.assertEqual(retried.returncode, 0, retried.stdout + retried.stderr)
        rec = case.read(slug, "review.json")
        self.assertEqual((rec["verdict"], rec["posted"]), ("survives", "comment"))
        self.assertEqual(len(case.server()[0]["reviews"]), 1, case.server())
        doored = case.door()
        self.assertEqual(doored.returncode, 0, doored.stdout + doored.stderr)
        self.assertEqual(len(case.server()[0]["reviews"]), 1, case.server())

    def test_interrupted_or_lost_reply_pr_post_handles_failing_review_pre_accept_stop_and_door_retry(self):
        # Case A: SIGTERM after PR accepts a failing review retries without posting a second copy.
        slug_a = "007-pr-fail-reply"
        order_a = f"orders/{slug_a}.md"
        case_a = self._built_door(slug_a)
        ready_a = case_a.tmp / "pr-fail-accepted"
        with (case_a.tmp / "fakebin" / "gh").open("a") as gh:
            gh.write(
                '\nif command == ["pr", "review"] and not os.path.exists(os.environ["REVIEW_ACCEPTED"]):\n'
                '    import time\n'
                '    open(os.environ["REVIEW_ACCEPTED"], "w").close()\n'
                '    time.sleep(60)\n'
            )
        rev_fail = test_review_harm.ReviewHarm._reviewer(self, case_a.tmp, "pr-fail", {
            "summary": "Deletes user rows.",
            "findings": [{"claim": "Data loss bug.", "command": "false", "harm": True, "harm_why": "Wrong or lost data."}],
        })
        env_a = {**case_a.env, "PYTHONPATH": str(Path.cwd()), "REVIEW_ACCEPTED": str(ready_a)}
        opts_a = dict(cwd=case_a.repo, env=env_a, text=True)
        proc_a = subprocess.Popen(self._replay_args(order_a, rev_fail), stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opts_a)
        self.addCleanup(lambda: (proc_a.kill(), proc_a.communicate()))
        case_a.wait_for(lambda: ready_a.exists() or proc_a.poll() is not None, "failing review reached PR")
        if not ready_a.exists():
            self.fail(f"failing review did not reach hook: {proc_a.communicate()}")
        self.assertEqual(len(case_a.server()[0]["reviews"]), 1)
        proc_a.send_signal(signal.SIGTERM)
        proc_a.communicate(timeout=30)
        self.assertTrue(to_make(case_a.run_dir(slug_a) / "review.json"))
        case_a.wait_for(lambda: not held(case_a.repo / ".ceo" / "locks" / f"{slug_a}.review"), "review lock released")
        retried_a = subprocess.run(self._replay_args(order_a, rev_fail), capture_output=True, timeout=60, **opts_a)
        self.assertEqual(retried_a.returncode, 1, retried_a.stdout + retried_a.stderr)
        rec_a = case_a.read(slug_a, "review.json")
        self.assertEqual((rec_a["verdict"], rec_a["posted"]), ("fails", "comment"))
        self.assertEqual(len(case_a.server()[0]["reviews"]), 1, case_a.server())

        # Case B: SIGTERM BEFORE PR accepts the post still publishes once on retry.
        slug_b = "008-pr-before-accept"
        order_b = f"orders/{slug_b}.md"
        case_b = self._built_door(slug_b)
        ready_b = case_b.tmp / "pr-before-accept"
        shim = case_b.tmp / "shim-before"
        shim.mkdir()
        fake = case_b.env["PATH"].split(os.pathsep)[0]
        (shim / "gh").write_text(
            f'#!/bin/sh\nif [ "$1 $2" = "pr review" ] && [ ! -e "{ready_b}" ]; then\n'
            f'  touch "{ready_b}"\n  exec sleep 60\nfi\nexec "{fake}/gh" "$@"\n'
        )
        (shim / "gh").chmod(0o755)
        rev_b = test_review_harm.ReviewHarm._reviewer(self, case_b.tmp, "pr-before", {"summary": "Clean.", "findings": []})
        env_b = {**case_b.env, "PATH": f"{shim}{os.pathsep}{case_b.env['PATH']}", "PYTHONPATH": str(Path.cwd())}
        opts_b = dict(cwd=case_b.repo, env=env_b, text=True)
        proc_b = subprocess.Popen(self._replay_args(order_b, rev_b), stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opts_b)
        self.addCleanup(lambda: (proc_b.kill(), proc_b.communicate()))
        case_b.wait_for(lambda: ready_b.exists() or proc_b.poll() is not None, "gh pr review started")
        if not ready_b.exists():
            self.fail(f"gh pr review did not start: {proc_b.communicate()}")
        self.assertEqual(case_b.server()[0]["reviews"], [])
        proc_b.send_signal(signal.SIGTERM)
        proc_b.communicate(timeout=30)
        self.assertTrue(to_make(case_b.run_dir(slug_b) / "review.json"))
        case_b.wait_for(lambda: not held(case_b.repo / ".ceo" / "locks" / f"{slug_b}.review"), "review lock released")
        retried_b = subprocess.run(self._replay_args(order_b, rev_b), capture_output=True, timeout=60, **opts_b)
        self.assertEqual(retried_b.returncode, 0, retried_b.stdout + retried_b.stderr)
        self.assertEqual(len(case_b.server()[0]["reviews"]), 1, case_b.server())

        # Case C: gh accepts the PR review then drops the reply (exit 1); door sees it on PR without posting twice.
        slug_c = "009-pr-lost-reply"
        order_c = f"orders/{slug_c}.md"
        case_c = self._built_door(slug_c)
        dropped = case_c.tmp / "dropped-once"
        with (case_c.tmp / "fakebin" / "gh").open("a") as gh:
            gh.write(
                '\nif command == ["pr", "review"] and not os.path.exists(os.environ["DROP_ONCE"]):\n'
                '    open(os.environ["DROP_ONCE"], "w").close()\n'
                '    fail("connection reset after server accepted review")\n'
            )
        rev_c = test_review_harm.ReviewHarm._reviewer(self, case_c.tmp, "pr-drop", {"summary": "Clean.", "findings": []})
        env_c = {**case_c.env, "PYTHONPATH": str(Path.cwd()), "DROP_ONCE": str(dropped)}
        first_c = subprocess.run(self._replay_args(order_c, rev_c), cwd=case_c.repo, env=env_c,
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(first_c.returncode, 0, first_c.stdout + first_c.stderr)
        self.assertIsNone(case_c.read(slug_c, "review.json")["posted"])
        self.assertEqual(len(case_c.server()[0]["reviews"]), 1)
        doored_c = case_c.door(env=env_c)
        self.assertEqual(doored_c.returncode, 0, doored_c.stdout + doored_c.stderr)
        self.assertEqual(case_c.read(slug_c, "review.json")["posted"], "comment")
        self.assertEqual(len(case_c.server()[0]["reviews"]), 1, case_c.server())

    def test_reordered_retry_with_new_redacted_harmless_finding_ahead_of_saved_keeps_one_row_each(self):
        case = test_review_replay.Replay()
        case.setUp()
        self.addCleanup(case.doCleanups)

        def mk(letter, **extra):
            marker = "ghp_" + letter * 36
            return {"claim": f"The cosmetic marker {marker} is missing.",
                    "command": f"test -f {marker}.txt", "exit": 1, "harm": False, **extra}

        # Case 1: new finding ahead of saved finding with same redacted claim/command and different rule.
        old = mk("a", rule="Keep the heading marker.")
        new = mk("b", rule="Keep the footer marker.")
        rec = {"order": "orders/001-fixture.md", "commit": case.head, "verdict": "survives"}
        ceo_review.note_harmless(case.repo, {**rec, "findings": [old]})
        ceo_review.note_harmless(case.repo, {**rec, "findings": [new, old]})
        rows = [json.loads(line) for line in case.git("show", "main:book.jsonl").splitlines()]
        self.assertEqual([r["rule"] for r in rows], ["Keep the heading marker.", "Keep the footer marker."])
        head = case.git("rev-parse", "main")
        ceo_review.note_harmless(case.repo, {**rec, "findings": [new, old]})
        self.assertEqual(case.git("rev-parse", "main"), head)

        # Case 2: new finding ahead of saved differs only in harm_why, or omits rule; retry with only a new rule too.
        rec2 = {"order": "orders/002-why.md", "commit": case.head, "verdict": "survives"}
        old_why = mk("c", harm_why="Heading nit.")
        new_why = mk("d", harm_why="Footer nit.")
        ceo_review.note_harmless(case.repo, {**rec2, "findings": [old_why]})
        ceo_review.note_harmless(case.repo, {**rec2, "findings": [new_why, old_why]})
        rows2 = [json.loads(line) for line in case.git("show", "main:book.jsonl").splitlines()
                 if json.loads(line)["order"] == "orders/002-why.md"]
        self.assertEqual([r.get("harm_why") for r in rows2], ["Heading nit.", "Footer nit."])

        rec3 = {"order": "orders/003-omit.md", "commit": case.head, "verdict": "survives"}
        saved_rule = mk("e", rule="Keep header.")
        unruled = mk("f")
        other_rule = mk("g", rule="Keep sidebar.")
        ceo_review.note_harmless(case.repo, {**rec3, "findings": [saved_rule]})
        ceo_review.note_harmless(case.repo, {**rec3, "findings": [unruled, saved_rule]})
        ceo_review.note_harmless(case.repo, {**rec3, "findings": [other_rule]})
        rows3 = [json.loads(line) for line in case.git("show", "main:book.jsonl").splitlines()
                 if json.loads(line)["order"] == "orders/003-omit.md"]
        self.assertEqual([r.get("rule") for r in rows3], ["Keep header.", None, "Keep sidebar."])

    def _interrupt_after_pr_review(self, case, slug, first_payload, second_payload):
        order = f"orders/{slug}.md"
        ready = case.tmp / f"pr-accepted-{slug}"
        with (case.tmp / "fakebin" / "gh").open("a") as gh:
            gh.write(
                '\nif command == ["pr", "review"] and not os.path.exists(os.environ["REVIEW_ACCEPTED"]):\n'
                '    import time\n'
                '    open(os.environ["REVIEW_ACCEPTED"], "w").close()\n'
                '    time.sleep(60)\n'
            )
        first = test_review_harm.ReviewHarm._reviewer(self, case.tmp, f"{slug}-1", first_payload)
        second = test_review_harm.ReviewHarm._reviewer(self, case.tmp, f"{slug}-2", second_payload)
        env = {**case.env, "PYTHONPATH": str(Path.cwd()), "REVIEW_ACCEPTED": str(ready)}
        opts = dict(cwd=case.repo, env=env, text=True)
        proc = subprocess.Popen(self._replay_args(order, first), stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opts)
        self.addCleanup(lambda: (proc.kill(), proc.communicate()))
        case.wait_for(lambda: ready.exists() or proc.poll() is not None, "the PR received its review")
        if not ready.exists():
            self.fail(f"PR review did not reach hook: {proc.communicate()}")
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=30)
        self.assertTrue(to_make(case.run_dir(slug) / "review.json"))
        case.wait_for(lambda: not held(case.repo / ".ceo" / "locks" / f"{slug}.review"), "review lock released")
        retried = subprocess.run(self._replay_args(order, second), capture_output=True, timeout=60, **opts)
        return retried

    def test_retried_failing_review_posts_when_harmful_findings_change_and_dedupes_when_same(self):
        # Case 1: different harmful finding on retry publishes the saved review's finding on the PR.
        case1 = self._built_door("011-diff-harm")
        ret1 = self._interrupt_after_pr_review(
            case1, "011-diff-harm",
            {"summary": "Saving discards existing rows.",
             "findings": [{"claim": "Saving discards existing rows.", "command": "test -f preserves-rows", "harm": True}]},
            {"summary": "Export omits archived rows.",
             "findings": [{"claim": "Export omits archived rows.", "command": "test -f exports-archived", "harm": True}]},
        )
        self.assertEqual(ret1.returncode, 1, ret1.stdout + ret1.stderr)
        rec1 = case1.read("011-diff-harm", "review.json")
        self.assertEqual((rec1["verdict"], rec1["posted"]), ("fails", "comment"))
        latest1 = case1.server()[0]["reviews"][-1]
        self.assertIn("Export omits archived rows.", latest1)
        self.assertNotIn("Saving discards existing rows.", latest1)

        # Case 2: retry drops one of two harmful findings -> PR's latest review names only the saved finding.
        case2 = self._built_door("012-subset-harm")
        f_a = {"claim": "Drops saved rows.", "command": "test -f drop-a", "harm": True}
        f_b = {"claim": "Leaks token in log.", "command": "test -f leak-b", "harm": True}
        ret2 = self._interrupt_after_pr_review(
            case2, "012-subset-harm",
            {"summary": "Two harmful bugs.", "findings": [f_a, f_b]},
            {"summary": "Only the first bug.", "findings": [f_a]},
        )
        self.assertEqual(ret2.returncode, 1, ret2.stdout + ret2.stderr)
        latest2 = case2.server()[0]["reviews"][-1]
        self.assertIn("Drops saved rows.", latest2)
        self.assertNotIn("Leaks token in log.", latest2)

        # Case 3: retry reports the exact same harmful findings (reordered, different summary) -> no duplicate post.
        case3 = self._built_door("013-same-harm")
        ret3 = self._interrupt_after_pr_review(
            case3, "013-same-harm",
            {"summary": "First wording.", "findings": [f_a, f_b]},
            {"summary": "Second wording.", "findings": [f_b, f_a]},
        )
        self.assertEqual(ret3.returncode, 1, ret3.stdout + ret3.stderr)
        self.assertEqual(case3.read("013-same-harm", "review.json")["posted"], "comment")
        self.assertEqual(len(case3.server()[0]["reviews"]), 1, case3.server())


if __name__ == "__main__":
    unittest.main()
