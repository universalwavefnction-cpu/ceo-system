"""Kernel credentials stay with the kernel; worker evidence is safe to publish."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_review as review
import ceo_workspace as workspace
from test_door import DoorCase
from test_tick import TickCase, order_text


NAMES = ("GH_TOKEN", "GITHUB_TOKEN", "TELEGRAM_BOT_TOKEN")
TOKENS = dict(zip(NAMES, ("ghp_" + "a" * 36, "github_pat_" + "b" * 82, "123456789:" + "c" * 35)))


class Credentials(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name).resolve()
        self.env = {"PATH": os.defpath, "ORDINARY": "kept", **TOKENS}
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, self.env, clear=True).start()

    def test_worker_and_base_check_cannot_keep_kernel_credentials(self):
        kept = " ".join((*NAMES, "ORDINARY", "ANTHROPIC_AUTH_TOKEN"))
        (self.repo / "ceo.toml").write_text(f'keep_env = "{kept}"\n')
        os.environ["ANTHROPIC_AUTH_TOKEN"] = "worker-login"
        for env in (workspace.clean(self.repo, "claude")[1], workspace.dry_environment(self.repo)):
            self.assertFalse(set(NAMES) & env.keys(), "kernel credentials reached a child environment")
            self.assertEqual(env["ORDINARY"], "kept")
            self.assertEqual(env["ANTHROPIC_AUTH_TOKEN"], "worker-login")
        self.assertTrue(all(os.environ[name] == value for name, value in TOKENS.items()))
        (self.repo / "ceo.toml").write_text("")
        self.assertNotIn("ANTHROPIC_AUTH_TOKEN", workspace.clean(self.repo, "claude")[1])

    def test_completion_filters_inherited_and_explicit_environments_on_every_attempt(self):
        (self.repo / "ceo.toml").write_text("recheck_wait = 0\n")
        probe = (f"import json, os; print(json.dumps({{'keys': [k for k in {NAMES!r} if k in os.environ], "
                 "'ordinary': os.environ.get('ORDINARY')}))")
        script = shlex.join([sys.executable, "-I", "-B", "-c", probe]) + "\nexit 1"
        clean_git = subprocess.CompletedProcess([], 0, "", "")
        for bounded in ({}, {"env": {**self.env, "ORDINARY": "custom"}}, {"env": {}}):
            with self.subTest(explicit="env" in bounded), tempfile.TemporaryFile() as log, \
                    patch.object(workspace, "git", return_value=clean_git):
                record, survivors = {}, []
                workspace.completion_checks(self.repo, script, [(self.repo, log, record)], 10, survivors,
                                            **bounded)
                self.assertEqual(survivors, [])
                self.assertEqual([run["exit_code"] for run in record["done_when_runs"]], [1, 1])
                for run in record["done_when_runs"]:
                    seen = json.loads(run["output"])
                    self.assertEqual(seen, {"keys": [], "ordinary": bounded.get("env", self.env).get("ORDINARY")})

    def test_pr_redacts_current_and_literal_credentials_without_changing_evidence(self):
        literal = ["gh" + kind + "_" + "d" * 36 for kind in "pousr"]
        literal += ["github_pat_" + "e" * 82, "9876543210:" + "_-f" * 11 + "fg"]
        literal += [digits + ":" + "x" * length for digits in ("123456", "1234567", "12345678901")
                    for length in (34, 35, 36)]
        os.environ["GH_TOKEN"] = "private-canary-value"
        secrets = [*TOKENS.values(), *literal, os.environ["GH_TOKEN"]]
        output = "ordinary evidence " + " ".join(secrets)
        result = {"order": "orders/001-keys.md", "head": "fixture-head", "title": output,
                  "done_when_runs": [{"exit_code": 0, "output": output}]}
        pushed = subprocess.CompletedProcess([], 0, "", "")

        def published(_repo, *args):
            self.assertEqual(os.environ["GH_TOKEN"], "private-canary-value")
            body, title = (args[args.index(flag) + 1] for flag in ("--body", "--title"))
            self.assertFalse(any(value in body or value in title for value in secrets),
                             "a credential reached published PR text")
            self.assertIn("ordinary evidence", body)
            self.assertIn("orders/001-keys.md", body)
            record = json.loads(body.split("```json\n", 1)[1].split("\n```", 1)[0])
            self.assertEqual(record["done_when_runs"][0]["exit_code"], 0)
            return subprocess.CompletedProcess([], 0, "/pull/1", "")

        with patch.object(review, "origin", return_value=("local", "local")), \
                patch.object(review, "order_active", return_value=True), \
                patch.object(review, "git", return_value=pushed), \
                patch.object(review, "gh", side_effect=published):
            self.assertEqual(review.ensure_pr(self.repo, "001-keys", result), 1)
        self.assertEqual(result["done_when_runs"][0]["output"], output)

    def test_review_redacts_credentials_and_keeps_ordinary_text_with_empty_credentials(self):
        for value in (TOKENS["GH_TOKEN"], ""):
            with self.subTest(empty=not value):
                os.environ.update(dict.fromkeys(NAMES, ""))
                record = {"verdict": "survives", "summary": "ordinary evidence " + value, "findings": []}
                with patch.object(review, "origin", return_value=("local", "local")), \
                        patch.object(review, "gh", return_value=subprocess.CompletedProcess([], 0, "", "")) as gh:
                    self.assertEqual(review.post(self.repo, {"pr": 1}, record), "")
                args = gh.call_args.args
                body = args[args.index("--body") + 1]
                self.assertIn("ordinary evidence ", body)
                self.assertFalse(value and value in body, "a credential reached a published review")


def check_probe(path):
    probe = ("import json, os; "
             f"out = open({str(path)!r}, 'a'); "
             f"out.write(json.dumps({{'keys': [k for k in {NAMES!r} if k in os.environ], "
             "'ordinary': os.environ.get('ORDINARY'), 'routing': os.environ.get('ANTHROPIC_AUTH_TOKEN')}) "
             "+ '\\n'); out.close()")
    return shlex.join([sys.executable, "-I", "-B", "-c", probe])


class ReplacementCredentials(TickCase):
    def test_replacement_precheck_and_completion_keep_ordinary_environment_without_credentials(self):
        self.commit_order("001-original.md")
        (self.repo / "orders/001-original.cut").touch()
        seen = self.tmp / "checks.jsonl"
        script = check_probe(seen) + "\ntest -f built"
        self.commit_order("002-replacement.md", "# Replacement\nROUND: 2\nREPLACES: orders/001-original.md\n"
                          + order_text(script))
        self.env.update(TOKENS, ORDINARY="kept", ANTHROPIC_AUTH_TOKEN="route-kept")
        done = self.ceo("run", "orders/002-replacement.md", "--worker", self.model("build"))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.read("002-replacement")["state"], "done")
        self.assertEqual([json.loads(line) for line in seen.read_text().splitlines()],
                         [{"keys": [], "ordinary": "kept", "routing": "route-kept"}] * 2)


class DoorCredentials(DoorCase):
    def test_joined_done_when_and_retry_filter_credentials_without_changing_gate_environment(self):
        seen = self.tmp / "checks.jsonl"
        gate_seen = self.tmp / "gate.jsonl"
        self.gate(check_probe(gate_seen))
        slug = "003-credentials"
        script = (f'test -f {slug}.txt || exit 1\ncase "$PWD" in */.ceo/door)\n'
                  + check_probe(seen) + f'\ntest "$(wc -l < {shlex.quote(str(seen))})" -gt 1;;\nesac')
        self.reviewed(slug, done_when=script)
        self.assertEqual(self.read(slug, "review.json")["verdict"], "survives")
        self.env.update(TOKENS, ORDINARY="kept", ANTHROPIC_AUTH_TOKEN="route-kept")
        first = self.door()
        self.assertEqual(first.returncode, 2, first.stdout + first.stderr)
        failure, = self.read(slug)["door_failures"]
        self.assertEqual((failure["what"], failure["exit"]), ("its done-when block", 1))
        self.assertFalse(gate_seen.exists())
        second = self.door()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertTrue(self.read(slug).get("cleared"))
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertEqual([json.loads(line) for line in seen.read_text().splitlines()],
                         [{"keys": [], "ordinary": "kept", "routing": "route-kept"}] * 2)
        self.assertEqual([json.loads(line) for line in gate_seen.read_text().splitlines()],
                         [{"keys": list(NAMES), "ordinary": "kept", "routing": "route-kept"}])


if __name__ == "__main__":
    unittest.main()
