"""A failed proof and what overtakes it: a moved main runs it again and wakes nobody, and a late answer to it is dropped, except
where several Map lines hold its key, which no moved main mends. Read with test_proven's helpers."""
import json
import os
import unittest
from unittest.mock import patch

import ceo
import ceo_decisions
import ceo_movers
import ceo_ruling
import ceo_trial
import test_proven
import test_tick
from test_proven import STEPS, order


class Moved(test_tick.TickCase):
    file, land, rows = test_proven.Proven.file, test_proven.Proven.land, test_proven.Proven.rows
    steps, prove = test_proven.Proven.steps, test_proven.Proven.prove

    def test_a_moved_main_queues_no_old_proof_failure_and_overtaken_answers_drop(self):
        # Bug 276: a moved main runs the proof again without waking the decider on the old failure, and an answer to a
        # failure overtaken by a moved main, a passing run, a replaced stage command, or a shut intent is dropped.
        cmd = "test -f fixed.txt"
        self.file({"intents/steps.md": STEPS + "- Fast #q2\n", "plans/steps.md": "# Steps\n- orders/001-a.md\n- orders/002-b.md\n",
                   "orders/001-a.md": order("A", "intents/steps.md #a finishes"),
                   "orders/002-b.md": order("B", "intents/steps.md #b finishes", cmd)})
        self.land("001-a", "002-b")
        ran, stops = self.prove()
        self.assertEqual((ran, [s["slug"] for s in stops]), ([("#b", "failed")], ["proof-steps-b"]))
        stop = stops[0]
        self.assertEqual(set(stop), {"slug", "state", "since", "last_progress", "said"}, "a new field wakes the decider again on a stop already ruled")
        mend = json.dumps(dict(decision="file", reason="Mend #b.", order=order("Mend B", "intents/steps.md #b part")))
        with patch.dict(os.environ, self.env):
            # Record-only change and another command passing for the step's own leave the failure live.
            self.file({"intents/other.md": "# Other\n"}, "record only")
            self.assertEqual(self.ceo("proof", "intents/steps.md", "#b", "true").returncode, 0)
            head = self.git("rev-parse", "main")
            self.assertFalse(ceo_decisions.superseded(self.repo, stop, head))
            # Passing the step's own command on the same commit (even in the same second) supersedes the failure.
            same_pass = self.file({"intents/steps.proof": self.git("show", "main:intents/steps.proof") + "\n"
                                   + json.dumps({**self.rows()[0], "result": "passed"}) + "\n"}, "same-commit pass")
            self.assertTrue(ceo_decisions.superseded(self.repo, stop, same_pass))
            self.assertEqual(ceo_decisions.apply(self.repo, stop, mend, timeout=5), {})
            self.assertEqual(self.git("rev-parse", "main"), same_pass, "an overtaken proof answer committed on main")
            # A kept ruling retried via run() drops with an empty receipt and calls no decider.
            key = ceo_decisions.identity(stop)
            folder = self.repo / ".ceo/decisions" / key
            folder.mkdir(parents=True, exist_ok=True)
            ceo.write_json(folder / "stall.json", stop)
            ceo_ruling.keep_answer(folder, mend)
            with patch.object(ceo_decisions, "run_bounded", side_effect=AssertionError("overtaken proof called decider")):
                ceo_decisions.run(self.repo, key, 5)
            self.assertEqual(ceo.read_json(folder / "applied.json"), {})
            self.assertEqual(self.git("rev-parse", "main"), same_pass)
            # Rewind the synthetic pass; move main with code: due_proofs queues the run and wakes nobody, and stop is superseded.
            self.git("reset", "--hard", head)
            moved_head = self.file({"other-code.txt": "changed\n"}, "code change")
            self.assertEqual(ceo_trial.due_proofs(self.repo), [("intents/steps.md", "#b", cmd)])
            self.assertEqual(ceo_movers.broken(self.repo), [], "moved main still queued the old failure")
            self.assertTrue(ceo_decisions.superseded(self.repo, stop, moved_head))
            # A second failure on moved_head wakes the decider once more with a fresh stop.
            ran2, stops2 = self.prove()
            self.assertEqual((ran2, [s["slug"] for s in stops2]), ([("#b", "failed")], ["proof-steps-b"]))
            self.assertNotEqual(stops2[0], stop)
            self.assertFalse(ceo_decisions.superseded(self.repo, stops2[0], self.git("rev-parse", "main")))
            # Fixing main makes the re-run pass, ticks #b, and drops stops2's answer; a committed decision still replays.
            self.file({"fixed.txt": "ok\n"}, "fix #b")
            self.assertEqual(ceo_trial.due_proofs(self.repo), [("intents/steps.md", "#b", cmd)])
            self.assertEqual(ceo_movers.broken(self.repo), [])
            self.assertEqual(self.prove(), ([("#b", "passed")], []))
            self.assertEqual(self.steps()[1]["#b"], ("built", None, True))
            self.assertTrue(ceo_decisions.superseded(self.repo, stops2[0], self.git("rev-parse", "main")))
            # Stage proof line: moved main queues no old failure, and replacing its command or shutting the intent supersedes it.
            self.assertEqual(self.ceo("proof", "intents/steps.md", "#q2", "test -f stage.txt").returncode, 1)
            self.assertEqual(ceo_trial.due_proofs(self.repo), [])
            q_stops = [s for s in ceo_movers.broken(self.repo) if s["slug"] == "proof-steps-q2"]
            self.assertEqual(len(q_stops), 1)
            q_stop = q_stops[0]
            q_head = self.git("rev-parse", "main")
            self.assertFalse(ceo_decisions.superseded(self.repo, q_stop, q_head))
            self.file({"extra.txt": "moved\n"}, "move main for stage line")
            self.assertEqual(ceo_trial.due_proofs(self.repo), [("intents/steps.md", "#q2", "test -f stage.txt")])
            self.assertEqual(ceo_movers.broken(self.repo), [], "moved main queued old stage proof failure")
            self.git("reset", "--hard", q_head)
            self.assertEqual(self.ceo("proof", "intents/steps.md", "#q2", "true").returncode, 0)
            self.assertTrue(ceo_decisions.superseded(self.repo, q_stop, self.git("rev-parse", "main")))
            self.git("reset", "--hard", q_head)
            shut = self.file({"intents/steps.closed": "Closed.\n"}, "close intent")
            self.assertTrue(ceo_decisions.superseded(self.repo, q_stop, shut))
            # An already-committed decision for a proof stop still replays after the proof later passes.
            self.git("reset", "--hard", q_head)
            applied = ceo_decisions.apply(self.repo, q_stop, json.dumps(dict(decision="file", reason="Noted.")), timeout=5)
            self.assertEqual(applied["decision"], "file")
            self.assertEqual(self.ceo("proof", "intents/steps.md", "#q2", "true").returncode, 0)
            q_key = ceo_decisions.identity(q_stop)
            q_folder = self.repo / ".ceo/decisions" / q_key
            q_folder.mkdir(parents=True, exist_ok=True)
            ceo.write_json(q_folder / "stall.json", q_stop)
            with patch.object(ceo_decisions, "run_bounded", side_effect=AssertionError("committed proof decision called decider")):
                ceo_decisions.run(self.repo, q_key, 5)
            self.assertEqual(ceo.read_json(q_folder / "applied.json"), applied)

    def test_an_answer_to_a_shared_key_outlives_a_moved_main_and_drops_once_the_key_is_mended(self):
        self.file({"intents/steps.md": STEPS, "plans/steps.md": "# Steps\n- orders/001-a.md\n",
                   "orders/001-a.md": order("A", "intents/steps.md #a finishes", "test -f a.txt")})
        self.land("001-a")
        old = self.prove()[1][0]
        gone = lambda stop: ceo_decisions.superseded(self.repo, stop, self.git("rev-parse", "main"))
        with patch.dict(os.environ, self.env):
            self.assertFalse(gone(old))
            self.file({"intents/steps.md": STEPS + "- Seen #a\n", "code.txt": "one\n"}, "the key shared")
            self.assertTrue(gone(old), "the run's own failure still counts while its key is shared")
            ran, (stop,) = self.prove()
            self.assertEqual(ran, [("#a", "failed")])
            self.assertIn("Give each of those lines a key of its own", stop["said"])
            self.assertFalse(gone(stop))
            self.file({"code.txt": "two\n"}, "main moves")
            self.assertEqual(self.prove(), ([], [stop]), "a moved main ran a shared key's proof again")
            self.assertFalse(gone(stop), "the answer to a refusal that still stands was dropped")
            self.file({"intents/steps.md": STEPS}, "the key mended")
            self.assertTrue(gone(stop))
            self.assertEqual(self.prove()[0], [("#a", "failed")])


if __name__ == "__main__":
    unittest.main()
