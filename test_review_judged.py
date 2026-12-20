"""Who judged: each review says who judged it (command, wrapper hash, model), every review that ended with a verdict
stays in .ceo/reviews.jsonl, and the score counts the first-review pass by the reviewer of each family's first review."""
import hashlib
import json
import sys
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import ceo_judged
import test_tick
from ceo_base import events
from test_pass_rate import order
from test_score import ScoreCase
from tools import score

H1, H2, H3 = "1" * 64, "2" * 64, "3" * 64


def row(order_, verdict="survives", sha=H1, commit="c"):
    return {"order": order_, "commit": commit, "verdict": verdict, "reviewer": {"command": "sol", "sha256": sha, "model": "m"}}


class Decisions(unittest.TestCase):
    def test_the_command_of_a_record_and_of_an_older_kernels_bare_string(self):
        self.assertEqual(ceo_judged.command_of({"command": "sol --max", "sha256": H1, "model": "m"}), "sol --max")
        self.assertEqual(ceo_judged.command_of("sol --max"), "sol --max")
        self.assertIsNone(ceo_judged.command_of(None))

    def test_the_model_is_one_line_from_a_zero_exit_else_unknown(self):
        self.assertEqual(ceo_judged.model_of(0, "\n gpt-6.2 max \n\n"), "gpt-6.2 max")
        for code, out in ((0, ""), (0, "a\nb\n"), (2, "gpt-6.2\n"), (None, "gpt-6.2\n")):
            self.assertEqual(ceo_judged.model_of(code, out), "unknown", (code, out))


class Edges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        (self.repo / ".ceo").mkdir()

    def wrapper(self, body):
        path = self.repo / "sol"
        path.write_text(f"#!{sys.executable}\nimport sys, time\n{body}\n")
        path.chmod(0o755)
        return path

    def rows(self):
        return events(self.repo, ceo_judged.LEDGER)[0]

    def test_who_judged_names_the_wrappers_hash_and_what_it_says(self):
        path = self.wrapper('print("gpt-6.2 max") if sys.argv[1:] == ["--print-model"] else sys.exit(3)')
        who = ceo_judged.identity(self.repo, f"{path} --flag")
        self.assertEqual(who, {"command": f"{path} --flag", "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                               "model": "gpt-6.2 max"})
        self.assertEqual(ceo_judged.identity(self.repo, "no-such-program-here"),
                         {"command": "no-such-program-here", "sha256": None, "model": "unknown"})
        self.assertEqual(ceo_judged.identity(self.repo, None)["sha256"], None)

    def test_a_wrapper_that_hangs_is_stopped_and_says_unknown(self):
        path = self.wrapper("time.sleep(60)")
        with mock.patch.object(ceo_judged, "PROBE", 1):
            began = time.monotonic()
            self.assertEqual(ceo_judged.said_model(path, {}), "unknown")
        self.assertLess(time.monotonic() - began, 20)

    def test_an_agent_cli_is_never_asked_for_its_model(self):
        folder = self.repo / "bin"
        folder.mkdir()
        claude = folder / "claude"
        marker = self.repo / "asked"
        claude.write_text(f"#!/bin/sh\ntouch {marker}\necho opus\n")
        claude.chmod(0o755)
        who = ceo_judged.identity(self.repo, f"{claude} -p")
        self.assertEqual((who["model"], marker.exists()), ("unknown", False))
        self.assertEqual(who["sha256"], hashlib.sha256(claude.read_bytes()).hexdigest())

    def test_only_a_finished_review_enters_the_ledger_and_the_ledger_reads_back(self):
        who = {"command": "sol", "sha256": H1, "model": "m"}
        for verdict in ("survives", "blocked", "retry", "fails"):
            ceo_judged.ledger(self.repo, {"order": "orders/001-a.md", "commit": "c", "verdict": verdict,
                                          "reviewer": who, "ended": "t"}, "001-a")
        self.assertEqual([(one["verdict"], one["slug"], one["reviewer"]) for one in self.rows()],
                         [("survives", "001-a", who), ("fails", "001-a", who)])

    def test_each_review_appended_after_a_line_cut_short_reads_back_and_a_whole_ledger_gains_no_blank(self):
        ledger = self.repo / ".ceo" / ceo_judged.LEDGER
        ledger.write_bytes('{"order": "orders/001-é'.encode()[:-1])  # cut inside a character
        who = {"command": "sol", "sha256": H1, "model": "m"}
        for slug in ("002-a", "003-a"):
            ceo_judged.ledger(self.repo, {"order": f"orders/{slug}.md", "commit": "c", "verdict": "survives",
                                          "reviewer": who, "ended": "t"}, slug)
        self.assertEqual([one["slug"] for one in self.rows()], ["002-a", "003-a"])
        self.assertNotIn(b"\n\n", ledger.read_bytes())
        self.assertEqual(len(ledger.read_bytes().splitlines()), 3)


class Probe(test_tick.TickCase):
    def test_the_probe_runs_in_the_reviews_own_environment_without_any_kernel_credential_or_routing(self):
        folder = self.tmp / "bin"
        folder.mkdir()
        sol = folder / "sol"  # a bare name, found on PATH as the review finds it
        sol.write_text(f"#!{sys.executable}\n" + """
import json, os, sys
seen = sorted(name for name in ("GH_TOKEN", "GITHUB_TOKEN", "TELEGRAM_BOT_TOKEN", "ANTHROPIC_BASE_URL")
              if name in os.environ)
if sys.argv[1:] == ["--print-model"]:
    print("Sol max" if not seen else "saw " + " ".join(seen))
    sys.exit(0)
sys.stdin.read()
json.dump({"summary": "saw " + " ".join(seen), "findings": []}, open("REVIEW.json", "w"))
""")
        sol.chmod(0o755)
        order = "orders/001-review.md"
        self.commit_order("001-review.md")
        run = self.ceo("run", order, "--worker", self.model("build"))
        self.assertEqual(run.returncode, 0, run.stderr)
        env = dict(self.env, GITHUB_TOKEN="synthetic-a", TELEGRAM_BOT_TOKEN="1:synthetic-b",
                   ANTHROPIC_BASE_URL="http://127.0.0.1:9", PATH=f"{folder}:{self.env.get('PATH', '')}")
        checked = self.ceo("review", order, "--reviewer", "sol", env=env)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        review = self.read("001-review", "review.json")
        self.assertEqual((review["summary"], review["reviewer"]["model"]), ("saw ", "Sol max"))
        self.assertEqual(review["reviewer"]["sha256"], hashlib.sha256(sol.read_bytes()).hexdigest())

    def test_a_credential_handed_in_with_the_environment_never_reaches_the_probe(self):
        sol = self.tmp / "sol"
        sol.write_text(f"#!{sys.executable}\nimport os\nprint('saw' if 'GH_TOKEN' in os.environ else 'clean')\n")
        sol.chmod(0o755)
        self.assertEqual(ceo_judged.identity(self.repo, str(sol), {"GH_TOKEN": "synthetic"})["model"], "clean")


class Score(ScoreCase):
    def test_the_pass_rate_by_the_wrapper_and_model_of_each_familys_first_review(self):
        repo, at = self.repo(), "2026-11-02T10:00:00Z"
        for n, title in ((1, "One"), (2, "Two"), (3, "Three")):
            self.commit(repo, at, f"order {n}", {f"orders/00{n}-x.md": order(title)})
        self.commit(repo, at, "Two: round 2", {"orders/002-round-2.md": order(
            "Two: round 2, fixed", head="\nORDER: 002\nROUND: 2\nREPLACES: orders/002-x.md\n")})
        for n, title in ((1, "One"), (2, "Two: round 2, fixed"), (3, "Three")):
            self.commit(repo, at, f"{title} (#{n})")
        (repo / ".ceo").mkdir()
        rows = [row("orders/001-x.md"), row("orders/002-x.md", "fails"), row("orders/002-x.md", sha=H2),
                row("orders/003-x.md", sha=H3)]
        rows[3]["reviewer"]["model"] = "a|b"
        (repo / ".ceo" / "reviews.jsonl").write_text("".join(json.dumps(one) + "\n" for one in rows) + "{cut")
        out = score.passes(repo, "HEAD", date(2026, 11, 2), date(2026, 11, 2))
        table = out.split("| reviewer | first-review pass | cut |\n|---|---|---|\n", 1)[1].splitlines()
        self.assertEqual(table, [f"| {H1[:12]} m | 50 % (1 of 2) | 0 |", f"| {H3[:12]} a\\|b | 100 % (1 of 1) | 0 |"])

    def test_a_first_review_that_failed_counts_no_pass_though_a_later_review_passed_and_no_round_was_filed(self):
        repo, at = self.repo(), "2026-11-02T10:00:00Z"
        self.commit(repo, at, "orders", {"orders/001-x.md": order("One"), "orders/002-x.md": order("Two")})
        for n, title in ((1, "One"), (2, "Two")):
            self.commit(repo, at, f"{title} (#{n})")
        (repo / ".ceo").mkdir()
        rows = [row("orders/001-x.md", "fails"), row("orders/001-x.md"), row("orders/002-x.md", sha=H2)]
        (repo / ".ceo" / "reviews.jsonl").write_text("".join(json.dumps(one) + "\n" for one in rows))
        out = score.passes(repo, "HEAD", date(2026, 11, 2), date(2026, 11, 2))
        self.assertIn("2 of 2 merged families had no round file", out)
        table = out.split("| reviewer | first-review pass | cut |\n|---|---|---|\n", 1)[1].splitlines()
        self.assertEqual(table, [f"| {H1[:12]} m | 0 % (0 of 1) | 0 |", f"| {H2[:12]} m | 100 % (1 of 1) | 0 |"])

    def test_a_cut_familys_failed_first_review_is_one_attempt_and_no_pass_though_its_round_passed(self):
        repo, at = self.repo(), "2026-11-02T10:00:00Z"
        self.commit(repo, at, "orders", {"orders/001-x.md": order("One"), "orders/002-x.md": order("Two")})
        self.commit(repo, at, "Two: round 2", {"orders/002-round-2.md": order(
            "Two: round 2, fixed", head="\nORDER: 002\nROUND: 2\nREPLACES: orders/002-x.md\n")})
        self.commit(repo, at, "One (#1)")
        self.commit(repo, at, "Two cut", {"orders/002-round-2.cut": "Cut.\n"})
        (repo / ".ceo").mkdir()
        rows = [row("orders/001-x.md", sha=H2), row("orders/002-x.md", "fails"), row("orders/002-round-2.md")]
        (repo / ".ceo" / "reviews.jsonl").write_text("".join(json.dumps(one) + "\n" for one in rows))
        out = score.passes(repo, "HEAD", date(2026, 11, 2), date(2026, 11, 2))
        self.assertIn("1 of 1 merged families had no round file (100 %); 1 cut.", out)
        table = out.split("| reviewer | first-review pass | cut |\n|---|---|---|\n", 1)[1].splitlines()
        self.assertEqual(table, [f"| {H1[:12]} m | 0 % (0 of 1) | 1 |", f"| {H2[:12]} m | 100 % (1 of 1) | 0 |"])

    def test_a_family_whose_first_order_never_reached_review_counts_its_first_completed_review(self):
        repo, at = self.repo(), "2026-11-02T10:00:00Z"
        self.commit(repo, at, "orders", {"orders/001-x.md": order("One"), "orders/002-x.md": order("Two")})
        self.commit(repo, at, "One: round 2", {"orders/001-round-2.md": order(
            "One: round 2, fixed", head="\nORDER: 001\nROUND: 2\nREPLACES: orders/001-x.md\n")})
        self.commit(repo, at, "One: round 2, fixed (#1)")
        self.commit(repo, at, "Two (#2)")
        (repo / ".ceo").mkdir()  # 001-x's build failed before any review: its round's review is the family's first
        rows = [row("orders/002-x.md", "fails", sha=H2), row("orders/001-round-2.md"),
                row("orders/001-round-2.md", "fails")]
        (repo / ".ceo" / "reviews.jsonl").write_text("".join(json.dumps(one) + "\n" for one in rows))
        out = score.passes(repo, "HEAD", date(2026, 11, 2), date(2026, 11, 2))
        self.assertIn("1 of 2 merged families had no round file (50 %); 0 cut.", out)
        table = out.split("| reviewer | first-review pass | cut |\n|---|---|---|\n", 1)[1].splitlines()
        self.assertEqual(table, [f"| {H1[:12]} m | 100 % (1 of 1) | 0 |", f"| {H2[:12]} m | 0 % (0 of 1) | 0 |"])

    def test_a_revision_named_to_sort_first_is_not_charged_with_the_familys_first_review(self):
        repo, at = self.repo(), "2026-11-02T10:00:00Z"
        self.commit(repo, at, "order", {"orders/001-x.md": order("One")})
        self.commit(repo, at, "One, revised", {"orders/001-a-revised.md": order(
            "One, revised", head="\nORDER: 001\nREPLACES: orders/001-x.md\n")})
        self.commit(repo, at, "One, revised (#1)")
        (repo / ".ceo").mkdir()
        rows = [row("orders/001-x.md", "fails"), row("orders/001-a-revised.md", sha=H2)]
        (repo / ".ceo" / "reviews.jsonl").write_text("".join(json.dumps(one) + "\n" for one in rows))
        out = score.passes(repo, "HEAD", date(2026, 11, 2), date(2026, 11, 2))
        table = out.split("| reviewer | first-review pass | cut |\n|---|---|---|\n", 1)[1].splitlines()
        self.assertEqual(table, [f"| {H1[:12]} m | 0 % (0 of 1) | 0 |"])


if __name__ == "__main__":
    unittest.main()
