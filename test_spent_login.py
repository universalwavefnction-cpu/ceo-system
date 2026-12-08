"""A spent login says so: board.spent reads the last half hour's login probes and the quota floor's refusals, the
status file carries only when and when back, and the card's standing reads "Login spent" after "No answer" and
"Stopped"."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import board
import ceo_agents
from test_app import MODEL
from test_board import AT
from test_no_answer import made

NODE = shutil.which("node")
WEEKLY = "You've hit your weekly limit · resets Nov 18 at 7pm (UTC)"


class Spent(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp()).resolve()
        (self.repo / ".ceo" / "ready").mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.repo)

    def probes(self, *found):
        (self.repo / ".ceo" / "login.json").write_text(json.dumps(
            {f"/people/x/bin/claude -p --n {at}": [time.time() - 60 * at, why] for at, why in found}))

    def test_a_limit_met_in_the_last_half_hour_says_when_it_is_back_and_nothing_else(self):
        self.probes((3, WEEKLY))
        self.assertEqual(board.spent(self.repo)["back"], "Nov 18 at 7pm (UTC)")
        self.assertEqual(set(board.spent(self.repo)), {"at", "back"})
        self.assertNotRegex(json.dumps(board.spent(self.repo)), r"claude|/|hit your")
        self.assertRegex(board.spent(self.repo)["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$")
        self.probes((3, "usage_limit_reached"), (5, "Session limit reached · resets 3am."))  # the newest is the sign
        self.assertIsNone(board.spent(self.repo)["back"])
        self.probes((3, "You've hit your usage limit · resets " + "x" * 41))  # too long to be a time
        self.assertIsNone(board.spent(self.repo)["back"])
        self.probes((3, "weekly limit resets ."))  # the final period leaves no time
        self.assertIsNone(board.spent(self.repo)["back"])
        self.probes((10, "Session limit reached · resets 3am."), (-60, WEEKLY))  # a future-dated probe hides none
        self.assertEqual(board.spent(self.repo)["back"], "3am")

    def test_an_answer_another_failure_an_old_limit_or_junk_is_no_sign(self):
        for found in [((1, ""),), ((1, "it gave no answer in 120 s"),), ((1, "API Error: 403 forbidden"),), ((31, WEEKLY),), ((-60, WEEKLY),)]:
            self.probes(*found)
            self.assertIsNone(board.spent(self.repo), found)
        (self.repo / ".ceo" / "login.json").write_text(json.dumps({"a": "weekly limit", "b": [None, WEEKLY], "c": [1]}))
        self.assertIsNone(board.spent(self.repo))

    def test_a_start_the_quota_floor_holds_is_spent_with_no_time_back_while_fresh(self):
        ready = self.repo / ".ceo" / "ready" / "001-x.json"
        ready.write_text(json.dumps({"since": "x", "reason": "the claude quota is at 0 %, under its floor of 5 %"}))
        self.assertEqual(board.spent(self.repo)["back"], None)
        os.utime(ready, (time.time() - 1900,) * 2)
        self.assertIsNone(board.spent(self.repo))
        ready.write_text(json.dumps({"since": "x", "reason": "below the disk floor: 3 GB"}))
        self.assertIsNone(board.spent(self.repo))

    def test_tick_health_keeps_reset_words_without_hiding_other_fresh_failures(self):
        for probes, expected in [(((1, WEEKLY), (2, WEEKLY)), "Login spent: " + WEEKLY),
                                 (((1, WEEKLY), (2, "authentication failed")), "LOGIN FAILED"),
                                 (((1, WEEKLY), (11, "authentication failed")), "Login spent: " + WEEKLY),
                                 (((11, WEEKLY),), "login ok"), (((1, ""),), "login ok")]:
            with self.subTest(probes=probes):
                self.probes(*probes)
                self.assertEqual(ceo_agents.login_health(self.repo), expected)

    def probe(self, output, code):
        def run(cmd, away, log, *args, **kwargs):
            log.write(output.encode("utf-8"))
            log.flush()
            return code
        with patch.object(ceo_agents, "isolation", return_value=""), \
                patch.object(ceo_agents, "clean", return_value=(["standin"], {})), \
                patch.object(ceo_agents, "run_bounded", side_effect=run):
            return ceo_agents.probe(self.repo, "standin")

    def test_failed_plain_probe_keeps_the_last_limit_sentence(self):
        self.assertEqual(self.probe("Starting\nusage limit resets yesterday\n" + WEEKLY + "\n", 1), WEEKLY)
        for limit in ("Session limit reached · resets 3am.", "usage_limit_reached", WEEKLY):
            with self.subTest(limit=limit):
                self.assertEqual(self.probe(limit + "\n", 1), limit)

    def test_probe_preserves_success_timeout_generic_failure_and_structured_errors(self):
        structured = json.dumps(dict(type="result", terminal_reason="api_error", result=WEEKLY))
        completed = json.dumps(dict(type="result", terminal_reason="completed", result=WEEKLY))
        for output, code, expected in [(WEEKLY, 0, ""), (WEEKLY, None, "it gave no answer in 120 s"),
                                       ("authentication failed", 1, "it exited 1"),
                                       ("", 1, "it exited 1 in its first minute without an answer"),
                                       (structured, 1, WEEKLY), (completed, 1, "it exited 1")]:
            with self.subTest(output=output, code=code):
                self.assertEqual(self.probe(output, code), expected)

    def test_probes_keep_each_programs_spell_without_an_answer_until_it_answers(self):
        def check(at, why):
            (self.repo / ".ceo" / "login.json").unlink(missing_ok=True)  # so that it probes anew
            with patch.object(ceo_agents, "probe", return_value=why), patch("time.time", return_value=at):
                ceo_agents.healthy(self.repo, "/people/x/bin/claude -p", answers=False)
            return ceo_agents.read_json(self.repo / ".ceo" / "outage.json")
        said = "Payment is past due. Update your billing details."
        spell = dict(since=10000, last=10000, why="Payment is past due.")
        self.assertEqual(check(10000.5, said), {"claude": spell})
        self.assertEqual(check(11800.5, said), {"claude": dict(spell, last=11800)})
        self.assertEqual(check(15400.5, said), {"claude": dict(spell, since=15400, last=15400)}, "an hour unchecked")
        self.assertEqual(check(16000.5, ""), {})


@unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
class Model(unittest.TestCase):
    def test_login_spent_is_yellow_after_no_answer_and_stopped_and_before_a_failed_check(self):
        files = {"back": made("back", "Mac", ask=False), "none": made("none", "Mac"), "gone": made("gone", "Mac", stamp=120),
                 "stopped": made("stopped", "Mac", tick=120), "fine": made("fine", "Mac")}
        for name in ("back", "gone", "stopped"):
            files[name]["spent"] = dict(at="x", back="Nov 18 at 7pm (UTC)")
        files["none"]["spent"] = dict(at="x", back=None)
        files["back"]["wave"]["orders"][0]["stalled"] = True  # a held order would be red: the spent login comes first
        feed = dict(dir="/board", files=[dict(name=f"{name}.json", modified=int(AT.timestamp()), text=json.dumps(one))
                                         for name, one in files.items()])
        script = ("import {model} from %s; let t = ''; process.stdin.on('data', p => { t += p; }).on('end', () => "
                  "process.stdout.write(JSON.stringify(model(JSON.parse(t), %d).ceos.map(one => [one.name, one.standing]))));")
        script %= (json.dumps(MODEL.as_uri()), int(AT.timestamp() * 1000))
        done = subprocess.run([NODE, "--input-type=module", "-e", script],
                              input=json.dumps(feed), capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        cards = {name: (one["colour"], one["word"], one["why"]) for name, one in json.loads(done.stdout)}
        self.assertEqual(cards["back"], ("yellow", "Login spent", "back Nov 18 at 7pm (UTC)"))
        self.assertEqual(cards["none"], ("yellow", "Login spent", "nothing new starts on it"))
        self.assertEqual((cards["gone"][1], cards["stopped"][1]), ("No answer", "Stopped"))
        self.assertNotEqual(cards["fine"][1], "Login spent")


if __name__ == "__main__":
    unittest.main()
