"""Only a harmful reproduced finding holds a merge; harmless reproduced findings are kept in book.jsonl on main."""
import io
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import book
import ceo
import ceo_decisions
import ceo_review
import desk
import test_door
import test_review_replay
from test_ceo import order_text


class ReviewHarm(unittest.TestCase):
    def _reviewer(self, folder, name, payload):
        script = folder / f"rev-{name}.py"
        script.write_text(
            "import json, sys\nsys.stdin.buffer.read()\n"
            f"json.dump({payload!r}, open('REVIEW.json', 'w'))\n"
        )
        return shlex.join([sys.executable, "-B", str(script)])

    def test_brief_states_closed_harm_list_far_fetched_rule_and_fail_closed_grading(self):
        prompt = ceo_review.review_brief("a" * 40).decode("utf-8")
        lower = prompt.lower()
        for phrase in (
            '"harm"',
            '"harm_why"',
            '"harm": true',
            '"harm": false',
            "wrong or lost data",
            "private row or client material",
            "broken screen or command",
            "send, post, payment or live act",
            "security hole",
            "far-fetched",
            "nan",
            "1e304",
            "tmpdir",
            "interrupted syscall",
            "fail closed",
        ):
            self.assertIn(phrase, lower, f"BRIEF omits {phrase!r}:\n{prompt}")

    def test_judge_fail_closed_grading_and_timeout_handling(self):
        replay = test_review_replay.Replay()
        replay.setUp()
        self.addCleanup(replay.doCleanups)

        for label, extra in (
            ("omitted", {}),
            ("none", {"harm": None}),
            ("string-false", {"harm": "false"}),
            ("zero", {"harm": 0}),
            ("true", {"harm": True, "harm_why": "Wrong or lost data."}),
        ):
            with self.subTest(label=label):
                why, rec, _ = replay.judge("exit 1", **extra)
                self.assertEqual((why, rec["verdict"]), ("", "fails"))
                row = rec["findings"][0]
                self.assertIs(row["counts"], True)
                if label == "true":
                    self.assertIs(row["harm"], True)
                    self.assertEqual(row["harm_why"], "Wrong or lost data.")
                else:
                    self.assertNotIn("harm", row)

        # Blank harm_why is omitted; harm: True exiting 0 does not block.
        why, rec, _ = replay.judge("exit 0", harm=True, harm_why="   ")
        self.assertEqual((why, rec["verdict"]), ("", "survives"))
        self.assertIs(rec["findings"][0]["counts"], False)
        self.assertIs(rec["findings"][0]["harm"], True)
        self.assertNotIn("harm_why", rec["findings"][0])

        # Explicitly harmless (bool False) exiting non-zero survives and records harm/harm_why/exit/counts.
        why, rec, _ = replay.judge("exit 2", harm=False, harm_why="Cosmetic nit only.", rule="Keep tidy.")
        self.assertEqual((why, rec["verdict"]), ("", "survives"))
        self.assertEqual(rec["findings"], [{
            "claim": "Check replay", "command": "exit 2", "exit": 2, "counts": False,
            "harm": False, "harm_why": "Cosmetic nit only.", "rule": "Keep tidy.",
        }])

        # Timed-out harmless finding does not block; timed-out ungraded or harmful finding blocks.
        why, rec, _ = replay.judge("sleep 3", timeout=1, harm=False, harm_why="Slow nit.")
        self.assertEqual((why, rec["verdict"], rec["findings"][0]["exit"]), ("", "survives", None))
        for extra in ({}, {"harm": True}):
            with self.subTest(timeout_extra=extra):
                why, rec, _ = replay.judge("sleep 3", timeout=1, **extra)
                self.assertIn("wall clock", why)
                self.assertEqual(rec["verdict"], "blocked")

    def test_all_harmless_review_survives_reaches_door_merges_and_keeps_notes_in_book(self):
        case = test_door.DoorCase()
        case.setUp()
        self.addCleanup(case.doCleanups)

        # Seed book.jsonl without a trailing newline to confirm existing bytes and rows are preserved.
        say = {"say": "Existing book entry.", "at": "2026-12-01T10:00:00+00:00", "main": "a" * 40}
        (case.repo / "book.jsonl").write_text(json.dumps(say))
        case.git("add", "book.jsonl")
        case.git("commit", "-qm", "Seed book")
        case.git("push", "-q", "origin", "main")

        case.commit_order("001-harmless.md", order_text("test -f 001-harmless.txt", title="Harmless piece"))
        ran = case.ceo("run", "orders/001-harmless.md", "--worker", case.model("own"))
        self.assertEqual(ran.returncode, 0, ran.stderr)

        payload = {
            "summary": "Checked; only harmless style nits.",
            "findings": [
                {"claim": "Missing trailing period in comment.", "command": "test -f nit1",
                 "rule": "End comments with a period.", "harm": False, "harm_why": "Cosmetic only."},
                {"claim": "Variable name could be clearer.", "command": "test -f nit2",
                 "harm": False, "harm_why": "Style preference only."},
                {"claim": "Unreproduced nit.", "command": "true", "harm": False, "harm_why": "Does not fail."},
            ],
        }
        rev = case.ceo("review", "orders/001-harmless.md",
                       "--reviewer", self._reviewer(case.tmp, "harmless", payload))
        self.assertEqual(rev.returncode, 0, rev.stdout + rev.stderr)
        rec = case.read("001-harmless", "review.json")
        self.assertEqual(rec["verdict"], "survives")
        self.assertEqual(len(rec["findings"]), 3)
        self.assertTrue(all(f["counts"] is False and f["harm"] is False for f in rec["findings"]))

        with patch.dict(os.environ, case.env):
            self.assertIn("001-harmless", [slug for slug, _ in ceo.door_runs(case.repo)])
            ceo.fix_moves(case.repo)
        self.assertFalse((case.repo / "orders" / "001-round-2.md").exists())
        self.assertEqual(list((case.repo / "bugs").glob("*.md")) if (case.repo / "bugs").exists() else [], [])
        self.assertFalse((Path(case.env["CEO_HOME"]) / "kernel-lessons.jsonl").exists())

        doored = case.door()
        self.assertEqual(doored.returncode, 0, doored.stdout + doored.stderr)
        self.assertTrue(case.settled("001-harmless"), case.read("001-harmless"))

        shutil.rmtree(case.repo / ".ceo" / "runs" / "001-harmless")
        case.git("pull", "-q", "--ff-only", "origin", "main")
        raw_book = case.git("show", "main:book.jsonl")
        rows = [json.loads(line) for line in raw_book.splitlines() if line.strip()]
        self.assertEqual(rows[0], say)
        saved = [r for r in rows if r.get("harm") is False and r.get("order") == "orders/001-harmless.md"]
        self.assertEqual(len(saved), 2, saved)
        self.assertEqual({r["command"] for r in saved}, {"test -f nit1", "test -f nit2"})
        self.assertEqual({r["finding"] for r in saved},
                         {"Missing trailing period in comment.", "Variable name could be clearer."})
        by_cmd = {r["command"]: r for r in saved}
        self.assertEqual(by_cmd["test -f nit1"]["rule"], "End comments with a period.")
        self.assertEqual(by_cmd["test -f nit1"]["harm_why"], "Cosmetic only.")
        self.assertNotIn("rule", by_cmd["test -f nit2"])
        self.assertTrue(all(r.get("commit") == rec["commit"] and r.get("at") and r.get("main") for r in saved))
        self.assertEqual(book.book_rows(case.repo, "main"), [say])
        self.assertEqual(book.draft_rows(case.repo, "main"), [])

    def test_mixed_review_fails_carries_only_harmful_in_fix_round_and_saves_only_harmless_in_book(self):
        case = test_door.DoorCase()
        case.setUp()
        self.addCleanup(case.doCleanups)

        case.commit_order("002-mixed.md", order_text("test -f 002-mixed.txt", title="Mixed piece"))
        ran = case.ceo("run", "orders/002-mixed.md", "--worker", case.model("own"))
        self.assertEqual(ran.returncode, 0, ran.stderr)

        payload = {
            "summary": "One harmful data-loss bug and one harmless nit.",
            "findings": [
                {"claim": "Truncates existing user rows on save.", "command": "test -f data-safe",
                 "rule": "Preserve existing rows on save.", "harm": True, "harm_why": "Wrong or lost data."},
                {"claim": "Helper docstring lacks a comma.", "command": "test -f comma-ok",
                 "rule": "Use standard punctuation.", "harm": False, "harm_why": "Cosmetic only."},
            ],
        }
        rev = case.ceo("review", "orders/002-mixed.md",
                       "--reviewer", self._reviewer(case.tmp, "mixed", payload))
        self.assertEqual(rev.returncode, 1, rev.stdout + rev.stderr)
        rec = case.read("002-mixed", "review.json")
        self.assertEqual(rec["verdict"], "fails")
        self.assertEqual([(f["counts"], f["harm"], f["exit"]) for f in rec["findings"]],
                         [(True, True, 1), (False, False, 1)])

        res = case.read("002-mixed", "result.json")
        with patch.dict(os.environ, case.env):
            self.assertEqual(
                desk.situation(case.repo, "002-mixed", "orders/002-mixed.md", res, rec, {}, True),
                ("needs attention", "a fresh reviewer found 1 problem"),
            )
            lock = ceo.read_json(case.repo / ".ceo" / "locks" / "002-mixed.json")
            recs = {"result.json": res, "review.json": rec, "lock.json": lock}
            self.assertEqual(
                ceo_decisions.merge_head(
                    {"accepts": [{"claim": "Truncates existing user rows on save.", "why": "Accepted."}]}, recs
                ),
                res["head"],
            )
            with self.assertRaises(ceo.Refused):
                ceo_decisions.merge_head(
                    {"accepts": [
                        {"claim": "Truncates existing user rows on save.", "why": "Accepted."},
                        {"claim": "Helper docstring lacks a comma.", "why": "Harmless."},
                    ]}, recs
                )
            ceo.fix_moves(case.repo)

        case.git("fetch", "-q", "origin", "main")
        round2 = case.git("show", "origin/main:orders/002-round-2.md")
        self.assertIn("Truncates existing user rows on save.", round2)
        self.assertIn("test -f data-safe", round2)
        self.assertNotIn("Helper docstring lacks a comma.", round2)
        self.assertNotIn("test -f comma-ok", round2)

        rows = [json.loads(line) for line in case.git("show", "origin/main:book.jsonl").splitlines() if line.strip()]
        saved = [r for r in rows if r.get("order") == "orders/002-mixed.md"]
        self.assertEqual(len(saved), 1, saved)
        self.assertEqual(saved[0]["command"], "test -f comma-ok")
        self.assertEqual(saved[0]["finding"], "Helper docstring lacks a comma.")
        self.assertIs(saved[0]["harm"], False)
        self.assertEqual(saved[0]["harm_why"], "Cosmetic only.")
        self.assertEqual(saved[0]["rule"], "Use standard punctuation.")

    def test_no_reproduced_harmless_findings_makes_zero_commits_and_redaction_and_fallbacks_never_block(self):
        # 1. Redaction in book.jsonl and zero commits when no reproduced harmless findings exist.
        replay = test_review_replay.Replay()
        replay.setUp()
        self.addCleanup(replay.doCleanups)

        head_before = replay.git("rev-parse", "main")
        ceo_review.note_harmless(replay.repo, {
            "order": "orders/010-none.md", "commit": replay.head, "ended": "2026-12-16T10:00:00+00:00",
            "findings": [
                {"claim": "Passed nit.", "command": "true", "exit": 0, "harm": False},
                {"claim": "Timed out nit.", "command": "sleep 9", "exit": None, "harm": False},
                {"claim": "Real bug.", "command": "false", "exit": 1, "harm": True},
            ],
        })
        self.assertEqual(replay.git("rev-parse", "main"), head_before)

        gh_tok = "ghp_" + "a" * 36
        bot_tok = "123456789:" + "b" * 35
        env_secret = "secret-env-canary-value"
        with patch.dict(os.environ, {"GH_TOKEN": env_secret}):
            ceo_review.note_harmless(replay.repo, {
                "order": "orders/011-redact.md", "commit": replay.head, "ended": "2026-12-16T10:01:00+00:00",
                "findings": [{
                    "claim": f"Leaks {gh_tok} and {env_secret}",
                    "command": f"echo {bot_tok}; exit 1",
                    "harm": False,
                    "harm_why": f"Nit mentioning {gh_tok}",
                    "rule": f"Rule mentioning {env_secret}",
                    "exit": 1,
                }],
            })
        raw = replay.git("show", "main:book.jsonl")
        for secret in (gh_tok, bot_tok, env_secret):
            self.assertNotIn(secret, raw)
        row = json.loads(raw.splitlines()[-1])
        self.assertEqual(row["finding"], "Leaks [REDACTED] and [REDACTED]")
        self.assertEqual(row["command"], "echo [REDACTED]; exit 1")
        self.assertEqual(row["harm_why"], "Nit mentioning [REDACTED]")
        self.assertEqual(row["rule"], "Rule mentioning [REDACTED]")
        self.assertEqual(row["main"], head_before)

        # 2. Blocked review with an earlier reproduced harmless finding writes no partial notes to book.jsonl.
        case = test_door.DoorCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.commit_order("004-blocked.md", order_text("test -f 004-blocked.txt", title="Blocked review"))
        self.assertEqual(case.ceo("run", "orders/004-blocked.md", "--worker", case.model("own")).returncode, 0)
        head_before_blocked = case.git("rev-parse", "origin/main")
        blocked_payload = {"summary": "Mixed timeout.", "findings": [
            {"claim": "Minor nit.", "command": "false", "harm": False, "harm_why": "Cosmetic."},
            {"claim": "Slow bug.", "command": "sleep 3", "harm": True, "harm_why": "Broken command."},
        ]}
        rev_blocked = case.ceo("review", "orders/004-blocked.md", "--timeout", "1",
                               "--reviewer", self._reviewer(case.tmp, "blocked", blocked_payload))
        self.assertEqual(rev_blocked.returncode, 2, rev_blocked.stdout + rev_blocked.stderr)
        self.assertNotIn("not in the book", rev_blocked.stderr)
        rec_blocked = case.read("004-blocked", "review.json")
        self.assertEqual(rec_blocked["verdict"], "blocked")
        self.assertIn("wall clock", rec_blocked["reason"])
        case.git("fetch", "-q", "origin", "main")
        self.assertEqual(case.git("rev-parse", "origin/main"), head_before_blocked)

        # 3. Corrupt book.jsonl (symlink in git): note_harmless warns on stderr and does not raise;
        #    full review still finishes and writes review.json with survives verdict.
        (case.repo / "book.jsonl").symlink_to("elsewhere")
        case.git("add", "book.jsonl")
        case.git("commit", "-qm", "Corrupt book symlink")
        case.git("push", "-q", "origin", "main")
        case.commit_order("003-corrupt.md", order_text("test -f 003-corrupt.txt", title="Corrupt book"))
        self.assertEqual(case.ceo("run", "orders/003-corrupt.md", "--worker", case.model("own")).returncode, 0)
        payload = {"summary": "Harmless nit.", "findings": [
            {"claim": "Minor nit.", "command": "false", "harm": False, "harm_why": "Cosmetic."}
        ]}
        rev = case.ceo("review", "orders/003-corrupt.md",
                       "--reviewer", self._reviewer(case.tmp, "corrupt", payload))
        self.assertEqual(rev.returncode, 0, rev.stdout + rev.stderr)
        self.assertIn("not in the book", rev.stderr)
        rec = case.read("003-corrupt", "review.json")
        self.assertEqual(rec["verdict"], "survives")
        self.assertEqual(rec["reason"], "")

        # 4. Unborn main: note_harmless catches Refused, prints one stderr notice, and never raises.
        unborn = Path(tempfile.mkdtemp(dir=replay.root)).resolve()
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=unborn, check=True)
        (unborn / ".ceo").mkdir()
        err = io.StringIO()
        with redirect_stderr(err):
            ceo_review.note_harmless(unborn, {
                "order": "orders/012-unborn.md", "commit": "b" * 40, "ended": "2026-12-16T10:02:00+00:00",
                "findings": [{"claim": "Nit.", "command": "false", "harm": False, "exit": 1}],
            })
        self.assertEqual(len(err.getvalue().strip().splitlines()), 1)
        self.assertIn("not in the book", err.getvalue())

        # 5. Line-separator Unicode and lone surrogates stay on one JSONL line and never crash.
        before = replay.git("rev-parse", "main")
        ceo_review.note_harmless(replay.repo, {
            "order": "orders/013-unicode.md", "commit": replay.head, "ended": "2026-12-16T10:03:00+00:00",
            "findings": [{"claim": "Line\u2028sep\u2029and\ud800surrogate", "command": "false",
                          "harm": False, "harm_why": "Cosmetic.", "exit": 1}],
        })
        self.assertNotEqual(replay.git("rev-parse", "main"), before)
        parsed = [json.loads(line) for line in replay.git("show", "main:book.jsonl").splitlines() if line.strip()]
        self.assertEqual(parsed[-1]["order"], "orders/013-unicode.md")
        self.assertEqual(parsed[-1]["finding"], "Line\u2028sep\u2029and\ud800surrogate")

    def test_post_uses_approve_for_all_harmless_and_lists_only_harmful_on_mixed(self):
        with patch.object(ceo_review, "origin", return_value=("local", "owner/repo")), \
                patch.object(ceo_review, "gh", return_value=subprocess.CompletedProcess([], 0, "", "")) as gh:
            all_harmless = {
                "verdict": "survives", "summary": "Harmless only.", "posted": None,
                "findings": [{"claim": "Nit.", "command": "false", "exit": 1, "counts": False, "harm": False}],
            }
            self.assertEqual(ceo_review.post(Path("."), {"pr": 7}, all_harmless), "")
            self.assertEqual(all_harmless["posted"], "approve")
            self.assertIn("--approve", gh.call_args.args)
            self.assertNotIn("Nit.", gh.call_args.args[gh.call_args.args.index("--body") + 1])

            mixed = {
                "verdict": "fails", "summary": "Mixed.", "posted": None,
                "findings": [
                    {"claim": "Data loss.", "command": "false", "exit": 1, "counts": True, "harm": True},
                    {"claim": "Nit.", "command": "false", "exit": 1, "counts": False, "harm": False},
                ],
            }
            self.assertEqual(ceo_review.post(Path("."), {"pr": 8}, mixed), "")
            self.assertEqual(mixed["posted"], "request-changes")
            self.assertIn("--request-changes", gh.call_args.args)
            body = gh.call_args.args[gh.call_args.args.index("--body") + 1]
            self.assertIn("Data loss.", body)
            self.assertNotIn("Nit.", body)


class NotesNeverBlock(unittest.TestCase):
    """Round 2 of 806: a failed write of the notes still saves the verdict with one notice; a stated rule is kept."""

    def _replay_with_origin(self, diagnostic):
        case = test_review_replay.Replay()
        case.setUp()
        self.addCleanup(case.doCleanups)
        origin = case.root / "origin.git"
        case.git("init", "-q", "--bare", "-b", "main", str(origin))
        case.git("remote", "add", "origin", str(origin))
        case.git("push", "-q", "origin", "main")
        hook = origin / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_bytes(b"#!/bin/sh\nprintf '" + diagnostic + b"' >&2\nexit 1\n")
        hook.chmod(0o755)
        return case, hook.parent

    def test_non_utf8_multiline_rejection_gives_one_notice_on_an_ascii_stderr(self):
        case, hooks = self._replay_with_origin(b"R\\351vision\\n\\302\\205refus\\351e\\r\\nencore\\n")
        record = {"order": "orders/001-fixture.md", "commit": case.head, "verdict": "survives",
                  "findings": [{"claim": "Cosmetic issue.", "command": "false", "exit": 1, "harm": False}]}
        raw = io.BytesIO()
        warning = io.TextIOWrapper(raw, encoding="ascii", newline="")
        with patch.dict(os.environ, {"GIT_CONFIG_VALUE_0": str(hooks)}), redirect_stderr(warning):
            ceo_review.note_harmless(case.repo, record)
        warning.flush()
        text = raw.getvalue().decode("ascii")
        self.assertEqual(len(text.splitlines()), 1, text)
        self.assertIn("not in the book", text)
        self.assertIn("vision", text)
        self.assertIn("encore", text)
        self.assertEqual(record["verdict"], "survives")
        self.assertNotIn("book.jsonl", case.git("ls-tree", "--name-only", "main"))

    def test_review_saves_its_verdict_when_origin_refuses_notes_in_another_encoding(self):
        case = test_door.DoorCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.commit_order("005-refused.md", order_text("test -f 005-refused.txt", title="Refused notes"))
        self.assertEqual(case.ceo("run", "orders/005-refused.md", "--worker", case.model("own")).returncode, 0)
        hook = case.origin / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_bytes(b"#!/bin/sh\nwhile read old new ref; do\n  [ \"$ref\" = refs/heads/main ] || continue\n"
                         b"  printf 'R\\351vision refus\\351e\\n' >&2; exit 1\ndone\n")
        hook.chmod(0o755)
        before = case.git("rev-parse", "origin/main")
        payload = {"summary": "Harmless nit.", "findings": [
            {"claim": "Minor nit.", "command": "false", "harm": False, "harm_why": "Cosmetic."}]}
        reviewer = ReviewHarm._reviewer(self, case.tmp, "refused", payload)
        rev = case.ceo("review", "orders/005-refused.md", "--reviewer", reviewer)
        self.assertEqual(rev.returncode, 0, rev.stdout + rev.stderr)
        notices = [line for line in rev.stderr.splitlines() if "not in the book" in line]
        self.assertEqual(len(notices), 1, rev.stderr)
        self.assertIn("vision refus", notices[0])
        rec = case.read("005-refused", "review.json")
        self.assertEqual((rec["verdict"], rec["reason"]), ("survives", ""), rec)
        case.git("fetch", "-q", "origin", "main")
        self.assertEqual(case.git("rev-parse", "origin/main"), before)

    def test_blank_rule_and_harm_why_are_kept_as_given(self):
        case = test_review_replay.Replay()
        case.setUp()
        self.addCleanup(case.doCleanups)
        findings = [
            {"claim": "Tabbed rule.", "command": "false", "exit": 1, "harm": False,
             "rule": "\t　\n", "harm_why": "  "},
            {"claim": "Separator rule.", "command": "exit 2", "exit": 2, "harm": False, "rule": " "},
            {"claim": "No rule.", "command": "exit 3", "exit": 3, "harm": False, "rule": ""},
        ]
        ceo_review.note_harmless(case.repo, {"order": "orders/001-fixture.md", "commit": case.head,
                                             "findings": findings})
        rows = [json.loads(line) for line in case.git("show", "main:book.jsonl").split("\n") if line]
        self.assertEqual(len(rows), 3, rows)
        self.assertEqual((rows[0]["rule"], rows[0]["harm_why"]), ("\t　\n", "  "))
        self.assertEqual(rows[1]["rule"], " ")
        self.assertNotIn("harm_why", rows[1])
        self.assertEqual(rows[2]["rule"], "")

    def test_an_empty_rule_a_replayed_review_records_reaches_the_book(self):
        case = test_review_replay.Replay()
        case.setUp()
        self.addCleanup(case.doCleanups)
        why, record, _ = case.judge("exit 4", harm=False, harm_why="", rule="")
        self.assertEqual((why, record["findings"][0]["rule"], record["findings"][0]["exit"]), ("", "", 4))
        record.update(order="orders/001-fixture.md", verdict="survives")
        ceo_review.note_harmless(case.repo, record)
        row = json.loads(case.git("show", "main:book.jsonl"))
        self.assertEqual((row["command"], row["rule"]), ("exit 4", ""), row)


class NotesStop(unittest.TestCase):
    """Round 3 & 811: SIGTERM during the notes push retries cleanly with one book row per finding and one PR post."""

    def _built(self, slug, title):
        case = test_door.DoorCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.commit_order(f"{slug}.md", order_text(f"test -f {slug}.txt", title=title))
        self.assertEqual(case.ceo("run", f"orders/{slug}.md", "--worker", case.model("own")).returncode, 0)
        return case

    def _book_rows(self, case):
        raw = case.git("--git-dir", str(case.origin), "show", "main:book.jsonl")
        return [json.loads(line) for line in raw.splitlines() if line]

    def _pause_notes(self, case, slug, hook_name, exit_code, reviewer):
        ready, release = case.tmp / f"{slug}-started", case.tmp / f"{slug}-released"
        self.addCleanup(release.touch)  # a held hook ends before the fixture goes
        hook = case.origin / "hooks" / hook_name
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nwhile read old new ref; do\n  [ \"$ref\" = refs/heads/main ] || continue\n"
                        f"  touch {shlex.quote(str(ready))}\n"
                        f"  while [ ! -e {shlex.quote(str(release))} ]; do sleep 0.1; done\n  exit {exit_code}\ndone\n")
        hook.chmod(0o755)
        proc = case.ceo_bg("review", f"orders/{slug}.md", "--reviewer", reviewer)
        deadline = time.monotonic() + 60
        while not ready.exists() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(ready.exists(), "the notes push did not start")
        proc.send_signal(signal.SIGTERM)
        try:
            stdout, stderr = proc.communicate(timeout=60)
        finally:
            release.touch()
        hook.unlink()
        return proc.returncode, stdout, stderr

    def _retry(self, case, slug, reviewer):
        deadline = time.monotonic() + 60  # the killed push's hook may hold the review lock a moment longer
        while "is running" in (rev := case.ceo("review", f"orders/{slug}.md", "--reviewer", reviewer)).stderr \
                and time.monotonic() < deadline:
            time.sleep(0.2)
        return rev

    def test_sigterm_while_origin_holds_the_notes_push_leaves_the_review_to_retry(self):
        case = self._built("006-stopped", "Stopped notes")
        before = case.main()
        payload = {"summary": "Harmless nit.", "findings": [
            {"claim": "Minor nit.", "command": "false", "rule": "", "harm": False, "harm_why": "Cosmetic."}]}
        reviewer = ReviewHarm._reviewer(self, case.tmp, "stopped", payload)
        code, stdout, stderr = self._pause_notes(case, "006-stopped", "pre-receive", 1, reviewer)
        self.assertEqual(code, 2, stdout + stderr)
        self.assertIn("interrupted by SIGTERM", stderr)
        self.assertNotIn("not in the book", stderr)
        self.assertFalse((case.run_dir("006-stopped") / "review.json").exists())
        self.assertEqual((case.server()[0]["reviews"], case.main()), ([], before))
        rev = self._retry(case, "006-stopped", reviewer)
        self.assertEqual(rev.returncode, 0, rev.stdout + rev.stderr)
        self.assertEqual(case.read("006-stopped", "review.json")["verdict"], "survives")
        self.assertEqual(len(case.server()[0]["reviews"]), 1)
        rows = self._book_rows(case)
        self.assertEqual([(r["order"], r["finding"], r["rule"]) for r in rows],
                         [("orders/006-stopped.md", "Minor nit.", "")], rows)

    def test_retry_after_accepted_notes_push_keeps_one_row_per_finding_and_adds_new_ones(self):
        case = self._built("007-accepted", "Accepted notes")
        before = case.main()
        first = {"claim": "Comment lacks comma.", "command": "false", "rule": "Use commas.", "harm": False}
        second = {"claim": "Extra blank line.", "command": "exit 2", "harm": False}
        rev1 = ReviewHarm._reviewer(self, case.tmp, "acc1", {"summary": "One nit.", "findings": [first]})
        code, stdout, stderr = self._pause_notes(case, "007-accepted", "post-receive", 0, rev1)
        self.assertEqual(code, 2, stdout + stderr)
        self.assertNotEqual(case.main(), before)
        self.assertFalse((case.run_dir("007-accepted") / "review.json").exists())
        self.assertEqual(case.server()[0]["reviews"], [])
        rev2 = ReviewHarm._reviewer(self, case.tmp, "acc2", {"summary": "Two nits.", "findings": [first, first, second]})
        retried = self._retry(case, "007-accepted", rev2)
        self.assertEqual(retried.returncode, 0, retried.stdout + retried.stderr)
        rec = case.read("007-accepted", "review.json")
        self.assertEqual((rec["verdict"], len(case.server()[0]["reviews"])), ("survives", 1))
        rows = self._book_rows(case)
        self.assertEqual([(r["order"], r["finding"], r["command"]) for r in rows], [
            ("orders/007-accepted.md", "Comment lacks comma.", "false"),
            ("orders/007-accepted.md", "Extra blank line.", "exit 2"),
        ], rows)
        # Same finding on the same commit makes no new commit; on another commit it still records a new row.
        head_after, finding = case.main(), {"claim": "Comment lacks comma.", "command": "false", "exit": 1, "harm": False}
        ceo_review.note_harmless(case.repo, {"order": "orders/007-accepted.md", "commit": rec["commit"], "findings": [finding]})
        self.assertEqual(case.main(), head_after)
        ceo_review.note_harmless(case.repo, {"order": "orders/007-accepted.md", "commit": "b" * 40, "findings": [finding]})
        self.assertNotEqual(case.main(), head_after)
        self.assertEqual(len(self._book_rows(case)), 3)

    def test_sigterm_during_notes_push_on_mixed_failing_review_posts_pr_once(self):
        case = self._built("008-mixed-stop", "Mixed stopped")
        before = case.main()
        payload = {"summary": "One harmful bug and one nit.", "findings": [
            {"claim": "Drops saved rows.", "command": "false", "harm": True, "harm_why": "Wrong or lost data."},
            {"claim": "Nit in comment.", "command": "exit 2", "harm": False, "harm_why": "Cosmetic."},
        ]}
        reviewer = ReviewHarm._reviewer(self, case.tmp, "mixed-stop", payload)
        code, stdout, stderr = self._pause_notes(case, "008-mixed-stop", "pre-receive", 1, reviewer)
        self.assertEqual(code, 2, stdout + stderr)
        self.assertEqual((case.main(), case.server()[0]["reviews"]), (before, []))
        self.assertFalse((case.run_dir("008-mixed-stop") / "review.json").exists())
        retried = self._retry(case, "008-mixed-stop", reviewer)
        self.assertEqual(retried.returncode, 1, retried.stdout + retried.stderr)
        self.assertEqual(case.read("008-mixed-stop", "review.json")["verdict"], "fails")
        posts = case.server()[0]["reviews"]
        self.assertEqual(len(posts), 1, posts)
        self.assertTrue(posts[0].startswith("The CEO kernel's review: fails."), posts[0])
        self.assertIn("Drops saved rows.", posts[0])
        self.assertNotIn("Nit in comment.", posts[0])
        rows = self._book_rows(case)
        self.assertEqual([(r["order"], r["finding"], r["command"]) for r in rows],
                         [("orders/008-mixed-stop.md", "Nit in comment.", "exit 2")], rows)


if __name__ == "__main__":
    unittest.main()
