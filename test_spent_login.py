"""A spent login says so on the health line, and a probe keeps the words that say when it is back."""
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_agents

WEEKLY = "You've hit your weekly limit · resets Nov 18 at 7pm (UTC)"


class Spent(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp()).resolve()
        (self.repo / ".ceo" / "ready").mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.repo)

    def probes(self, *found):
        (self.repo / ".ceo" / "login.json").write_text(json.dumps(
            {f"/people/x/bin/claude -p --n {at}": [time.time() - 60 * at, why] for at, why in found}))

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

    def test_shared_login_notice_and_reset_time_parser(self):
        from datetime import datetime, timezone
        err = lambda **kw: json.dumps(dict(type="result", subtype="success", is_error=True, **kw)).encode()
        done = json.dumps(dict(type="result", terminal_reason="completed", result=WEEKLY)).encode()
        self.assertEqual(ceo_agents.login_notice(WEEKLY), ("limit", "Nov 18 at 7pm (UTC)", WEEKLY))
        self.assertEqual(ceo_agents.login_notice(b"API Error: 401 unauthorized\n"), ("auth", None, "API Error: 401 unauthorized"))
        self.assertIsNone(ceo_agents.login_notice(b"API Error: 401 unauthorized\n", auth=False))
        self.assertEqual(ceo_agents.login_notice(f"{WEEKLY}\ntoken refresh failed\n".encode(), auth=False),
                         ("limit", "Nov 18 at 7pm (UTC)", WEEKLY))
        self.assertEqual(ceo_agents.login_notice(err(terminal_reason="api_error", api_error="usage_limit_reached", result="fail")),
                         ("limit", None, "usage_limit_reached"))
        self.assertEqual(ceo_agents.login_notice(err(result="You've hit your weekly limit\nresets 3am.")),
                         ("limit", "3am", "You've hit your weekly limit resets 3am."))
        self.assertIsNone(ceo_agents.login_notice(done))
        self.assertIsNone(ceo_agents.login_notice("Traceback: ValueError boom"))

    def test_every_answer_for_a_login_the_cli_cannot_use_is_a_notice_and_other_errors_are_none(self):
        def kind(text, **kw):
            end = dict(type="result", subtype="success", is_error=True, terminal_reason="api_error", result=text, **kw)
            return (ceo_agents.login_notice(json.dumps(end).encode()) or [None])[0]
        for text in ("Not logged in · Please run /login", "Invalid API key · Fix external API key",  # said by claude 2.1.354
                     "Login expired · Please run /login", "OAuth token revoked · Please run /login",
                     "Login reached its time limit · Please run /login", "Session expired. Please run /login to sign in again.",
                     "Failed to authenticate: your claude.ai login expired.", "This organization has been disabled.",
                     "Your organization has disabled API key authentication", "AWS credentials expired or invalid",
                     "Payment is past due. Update your billing details."):
            self.assertEqual((kind(text), (ceo_agents.login_notice(text) or [None])[0]), ("auth", "auth"), text)
        for text in ("You've hit your limit · resets 3am (UTC)", "You've hit your Opus limit", "You're out of extra usage",
                     "You've hit your org's monthly spend limit", "You're out of usage credits.", "Credit balance is too low",
                     "You've reached your Fable limit for this week."):
            self.assertEqual((kind(text), (ceo_agents.login_notice(text) or [None])[0]), ("limit", "limit"), text)
        for more in (dict(api_error="no_credential"), dict(api_error="authentication_failed"), dict(api_error_status=401),
                     dict(api_error_type="authentication_error"), dict(api_error="oauth_org_not_allowed")):
            self.assertEqual(kind("words of a later CLI", **more), "auth", more)
        self.assertEqual(kind("words of a later CLI", api_error="billing_error"), "limit")
        for text in ("API Error: 500 Internal server error", "Context limit reached", "prompt is too long",
                     "You are not logged into any GitHub hosts.", "GET /login 500"):
            self.assertIsNone(kind(text, api_error="server_error", api_error_status=500, api_error_type="api_error"), text)
            self.assertIsNone(ceo_agents.login_notice(text), text)

    def test_reset_time_parser(self):
        from datetime import datetime, timezone

        ref = datetime(2026, 12, 22, 22, 30, tzinfo=timezone.utc).timestamp()
        self.assertEqual(ceo_agents.parse_reset("Dec 23 at 1am (UTC)", ref),
                         datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc).timestamp())
        self.assertEqual(ceo_agents.parse_reset("Dec 23, 10:30am (Europe/Istanbul)", ref),
                         datetime(2026, 12, 23, 7, 30, tzinfo=timezone.utc).timestamp())
        self.assertEqual(ceo_agents.parse_reset("Jan 1 at 2am (UTC)", datetime(2026, 12, 31, 23, 0, tzinfo=timezone.utc).timestamp()),
                         datetime(2027, 1, 1, 2, 0, tzinfo=timezone.utc).timestamp())
        self.assertEqual(ceo_agents.parse_reset("3am (UTC)", ref),
                         datetime(2026, 12, 23, 3, 0, tzinfo=timezone.utc).timestamp())
        self.assertEqual(ceo_agents.parse_reset("23:15 (UTC)", ref),
                         datetime(2026, 12, 22, 23, 15, tzinfo=timezone.utc).timestamp())
        for bad in (None, "", "yesterday", "5", "13am", "25:00", "Feb 30 at 3am (UTC)",
                    "Dec 22 at 10pm (UTC)", "Dec 23 at 1am (Bad/Zone)"):
            self.assertIsNone(ceo_agents.parse_reset(bad, ref), bad)


if __name__ == "__main__":
    unittest.main()
