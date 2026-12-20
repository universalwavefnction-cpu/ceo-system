"""The book records each started `ceo.py draft` run on main, `book.draft_rows` reads them apart from `book.book_rows`,
and `ceo.py score --drafters` prints each drafter model's drafts, turns and first-review pass rate."""
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

KERNEL = Path(__file__).resolve().parent
SAY = {"say": "The book is kept and the drafts are counted.", "at": "2026-12-01T10:00:00+00:00", "main": "a" * 40}
FAKE = r"""#!/bin/bash
# A stand-in drafter that speaks claude's stream-json: an init line, then a result line as FAKE_MODE says.
cat > /dev/null
draft="drafts/orders/$FAKE_NAME.md"
echo '{"type":"system","subtype":"init","model":"claude-stand-in"}'
case "$FAKE_MODE" in
  ok) printf '# Drafted\n' > "$draft"; echo '{"type":"result","subtype":"success","is_error":false,"num_turns":7}' ;;
  turns) printf 'half a draft' > "$draft"; echo '{"type":"result","subtype":"error_max_turns","is_error":false,"num_turns":101}' ;;
  errored) printf 'half a draft' > "$draft"; echo '{"type":"result","subtype":"error_during_execution","is_error":true,"num_turns":3}' ;;
  hang) printf 'half a draft' > "$draft"; sleep 60 ;;
  fail) printf 'half a draft' > "$draft"; exit 1 ;;
esac
"""
GIT = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@t.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid"}


def row(name, kind, model, effort, limit, turns, ended, at, main="b" * 40):
    return {"draft": name, "kind": kind, "model": model, "effort": effort, "limit": limit, "turns": turns,
            "ended": ended, "at": at, "main": main}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        (self.tmp / "ceo-home").mkdir()
        (self.tmp / "ceo-home" / "OWNER.md").write_text("Every worker reads this first.\n")
        (self.bin / "claude").write_text(FAKE)
        (self.bin / "claude").chmod(0o755)
        self.brief = self.tmp / "brief.md"
        self.brief.write_bytes(b"Draft the order that does X.\n")
        self.env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.tmp),
                    "CEO_HOME": str(self.tmp / "ceo-home"), "TZ": "Pacific/Kiritimati",
                    "TMPDIR": os.environ.get("TMPDIR", "/tmp"), **GIT}

    def git(self, repo, *args, at=None):
        dated = {"GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at} if at else {}
        return subprocess.run(["git", *args], cwd=repo, env={**self.env, **dated}, check=True, capture_output=True,
                              text=True).stdout

    def project(self, book=None, toml=""):
        """A project on main; with book, its first commit holds book.jsonl as those lines; without, main is unborn."""
        repo = self.tmp / f"project-{len(list(self.tmp.glob('project-*')))}"
        repo.mkdir()
        self.git(repo, "init", "-q", "-b", "main")
        (repo / "ceo.toml").write_text("disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n" + toml)
        if book is not None:
            (repo / "book.jsonl").write_text(book)
            self.git(repo, "add", "book.jsonl", "ceo.toml")
            self.git(repo, "commit", "-q", "-m", "start")
        return repo

    def draft(self, repo, kind, name, *more, mode="ok"):
        return subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "draft", kind, str(self.brief), name, *more],
                              cwd=repo, env={**self.env, "FAKE_MODE": mode, "FAKE_NAME": name},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)

    def book(self, repo):
        return self.git(repo, "show", "main:book.jsonl")


class DraftRecord(Case):
    def test_each_drafter_run_leaves_one_draft_row_in_the_book_on_main(self):
        first = json.dumps(SAY) + "\n"
        repo = self.project(first)
        runs = (("ok", "hard", "771-a-hard-order", (), 0, ("opus", "high", 120, 7, "finished")),
                ("turns", "clear", "772-a-clear-order", (), 1, ("opus", "high", 100, 101, "limit")),
                ("hang", "foundation", "773-a-foundation", ("--timeout", "3"), 1, ("opus", "xhigh", 150, None, "limit")),
                ("fail", "frontend", "774-a-frontend", (), 1, ("opus", "medium", 120, None, "failed")),
                ("errored", "hard", "775-another-hard", (), 1, ("opus", "high", 120, 3, "failed")))
        want = []
        for mode, kind, name, more, code, (model, effort, limit, turns, ended) in runs:
            with self.subTest(mode=mode):
                before, began = self.git(repo, "rev-parse", "main").strip(), datetime.now(timezone.utc).replace(microsecond=0)
                done = self.draft(repo, kind, name, *more, mode=mode)
                self.assertEqual(done.returncode, code, done.stdout + done.stderr)
                lines = self.book(repo).splitlines()
                self.assertEqual(lines[0], first.strip(), "the book's earlier row was not kept as it was")
                self.assertEqual(len(lines), len(want) + 2, f"not one new row for {name}: {lines}")
                got = json.loads(lines[-1])
                when = datetime.fromisoformat(got.pop("at").replace("Z", "+00:00"))
                self.assertTrue(began <= when <= datetime.now(timezone.utc), f"{when} is not the time of the run")
                self.assertEqual(got.pop("main"), before, "the row's main is not the commit it was written on")
                expected = {"draft": name, "kind": kind, "model": model, "effort": effort, "limit": limit, "turns": turns,
                            "ended": ended}
                self.assertEqual(got, expected)
                want.append(expected)
        refused = (self.draft(repo, "backend", "776-no-kind"), self.draft(repo, "hard", "../777-no-name"))
        self.assertEqual([r.returncode for r in refused], [2, 2])
        (repo / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nquota_floor_pct = 5\n[quota_cmd]\nclaude = "echo 2"\n')
        self.assertEqual(self.draft(repo, "hard", "778-held").returncode, 2)
        self.assertEqual(len(self.book(repo).splitlines()), 6, "a drafter that never started left a row")
        import book
        rows = book.draft_rows(repo, self.git(repo, "rev-parse", "main").strip())
        self.assertEqual([{k: v for k, v in r.items() if k not in ("at", "main")} for r in rows], want)
        self.assertEqual(book.book_rows(repo, "main"), [SAY], "a draft row reached the say, need and done reader")

    def test_a_drafters_table_command_records_the_flags_it_names(self):
        repo = self.project(json.dumps(SAY) + "\n", f'[drafters]\nhard = "{self.bin}/claude --model=sonnet --max-turns 9"\n'
                                                    f'clear = "{self.bin}/claude -p"\n')
        for kind, name in (("hard", "781-sonnet"), ("clear", "782-unnamed")):
            done = self.draft(repo, kind, name)
            self.assertEqual(done.returncode, 0, done.stderr)
        rows = [json.loads(line) for line in self.book(repo).splitlines()[1:]]
        self.assertEqual([(r["draft"], r["model"], r["effort"], r["limit"], r["turns"], r["ended"]) for r in rows],
                         [("781-sonnet", "sonnet", None, 9, 7, "finished"), ("782-unnamed", "unknown", None, None, 7, "finished")])

    def test_a_book_that_cannot_be_written_keeps_the_draft_and_says_so(self):
        repo = self.project()  # main is unborn: there is no main to record on
        done = self.draft(repo, "hard", "791-unbooked")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((repo / "drafts" / "orders" / "791-unbooked.md").read_text(), "# Drafted\n")
        self.assertIn("drafts/orders/791-unbooked.md", done.stderr)
        self.assertIn("not in the book", done.stderr)

    def test_draft_rows_and_lock_discipline_and_flag_edge_cases(self):
        import book, ceo_draft, ceo_records
        good64 = row("001-a", "hard", "opus", None, 0, 0, "finished", "2026-11-02T10:00:00+00:00", main="c" * 64)
        extra = {**row("002-b", "clear", "sonnet", "high", None, None, "failed", "2026-11-02T11:00:00+00:00"), "extra": 1}
        bad = [
            {**good64, "limit": True}, {**good64, "turns": False}, {**good64, "kind": "backend"},
            {**good64, "ended": "other"}, {**good64, "effort": 3}, {**good64, "main": "C" * 40},
            {k: v for k, v in good64.items() if k != "effort"},
        ]
        repo = self.project("".join(json.dumps(r) + "\n" for r in [good64, *bad, extra]))
        got = book.draft_rows(repo, "main")
        self.assertEqual(got, [good64, {k: v for k, v in extra.items() if k != "extra"}])
        self.assertEqual(ceo_draft.draft_flags(["claude", "--max-turns=abc", "--effort=low", "--", "--model", "x"]),
                         ("unknown", "low", None))
        # The draft lock stays held while record_on_main writes the row.
        held_while_recording = []
        real_record = ceo_records.record_on_main
        def spy(r, what, change, keep=()):
            with open(r / ".ceo" / "draft.lock", "a") as probe:
                try:
                    fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    held_while_recording.append(False)
                except BlockingIOError:
                    held_while_recording.append(True)
            return real_record(r, what, change, keep=keep)
        args = type("A", (), {"kind": "hard", "brief": str(self.brief), "name": "799-lock-check", "timeout": 30})()
        with mock.patch.dict(os.environ, {**self.env, "FAKE_MODE": "ok", "FAKE_NAME": "799-lock-check"}, clear=True):
            with mock.patch.object(ceo_draft, "toplevel", return_value=repo), mock.patch.object(ceo_records, "record_on_main", spy):
                self.assertEqual(ceo_draft.draft(args, b"Owner\n\n"), 0)
        self.assertEqual(held_while_recording, [True])

    def test_unexpected_book_write_errors_preserve_draft_and_exit_code(self):
        # Non-UTF-8 local origin fails under PYTHONUTF8=1 on both passing and failing drafts without changing exit code.
        old = (json.dumps(SAY) + "\r\n").encode()
        repo = self.project()
        (repo / "book.jsonl").write_bytes(old)
        self.git(repo, "add", "book.jsonl", "ceo.toml")
        self.git(repo, "commit", "-q", "-m", "start")
        subprocess.run(["git", "remote", "add", "origin", os.fsdecode(b"./missing-origin-\xff")],
                       cwd=repo, env=self.env, check=True)
        env = {**self.env, "PYTHONUTF8": "1", "GIT_ALLOW_PROTOCOL": "file"}
        for name, mode, code, kept in (("792-bad-origin", "ok", 0, True), ("793-bad-origin-fail", "fail", 1, False)):
            done = subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "draft", "hard", str(self.brief), name],
                                  cwd=repo, env={**env, "FAKE_MODE": mode, "FAKE_NAME": name},
                                  stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=120)
            self.assertEqual(done.returncode, code, done.stderr)
            self.assertEqual((repo / "drafts" / "orders" / f"{name}.md").exists(), kept)
            note = [line for line in done.stderr.splitlines() if "not in the book" in line]
            self.assertEqual(len(note), 1, done.stderr)
            self.assertIn(f"drafts/orders/{name}.md", note[0])
            self.assertNotIn("Traceback", done.stderr)
        raw = subprocess.check_output(["git", "show", "main:book.jsonl"], cwd=repo, env=self.env)
        self.assertEqual(raw, old)
        # A book.jsonl tree (unreadable as a blob) also preserves the draft and exit code with one stderr notice.
        tree_repo = self.project()
        (tree_repo / "book.jsonl").mkdir()
        (tree_repo / "book.jsonl" / "nested").write_text("x\n")
        self.git(tree_repo, "add", "book.jsonl", "ceo.toml")
        self.git(tree_repo, "commit", "-q", "-m", "tree book")
        done = self.draft(tree_repo, "hard", "794-tree-book")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((tree_repo / "drafts" / "orders" / "794-tree-book.md").read_text(), "# Drafted\n")
        note = [line for line in done.stderr.splitlines() if "not in the book" in line]
        self.assertEqual(len(note), 1, done.stderr)
        self.assertIn("drafts/orders/794-tree-book.md", note[0])

    def test_appending_draft_preserves_existing_book_bytes(self):
        cases = (
            ("795-crlf-and-bytes",
             json.dumps(SAY).encode() + b"\r\n" + b'{"say":"bare-cr"}\r' + b'{"raw":"\xff"}\r\n', b""),
            ("796-no-trailing-lf",
             json.dumps(SAY).encode() + b"\r\n" + json.dumps({**SAY, "say": "Second row."}).encode(), b"\n"),
        )
        for name, old, sep in cases:
            with self.subTest(name=name):
                repo = self.project()
                (repo / "book.jsonl").write_bytes(old)
                self.git(repo, "add", "book.jsonl", "ceo.toml")
                self.git(repo, "commit", "-q", "-m", "start")
                done = self.draft(repo, "hard", name)
                self.assertEqual(done.returncode, 0, done.stderr)
                after = subprocess.check_output(["git", "show", "main:book.jsonl"], cwd=repo, env=self.env)
                self.assertTrue(after.startswith(old + sep), repr(after))
                tail = after[len(old + sep):]
                self.assertTrue(tail.endswith(b"\n"), repr(tail))
                self.assertEqual(tail.count(b"\n"), 1, repr(tail))
                self.assertEqual(json.loads(tail)["draft"], name)

    def test_unreadable_existing_book_preserves_bytes_and_reports_unrecorded(self):
        old = (json.dumps(SAY) + "\n").encode()
        for kind, name in (("missing", "797-missing-blob"), ("corrupt", "798-corrupt-blob")):
            with self.subTest(kind=kind):
                repo = self.project()
                (repo / "book.jsonl").write_bytes(old)
                self.git(repo, "add", "book.jsonl", "ceo.toml")
                self.git(repo, "commit", "-q", "-m", "start")
                before = self.git(repo, "rev-parse", "main").strip()
                oid = self.git(repo, "rev-parse", "main:book.jsonl").strip()
                blob_path = repo / ".git" / "objects" / oid[:2] / oid[2:]
                saved = blob_path.read_bytes()
                try:
                    if kind == "missing":
                        blob_path.unlink()
                    else:
                        blob_path.chmod(0o644)
                        blob_path.write_bytes(b"not a valid zlib git object")
                    done = self.draft(repo, "hard", name)
                finally:
                    if blob_path.exists():
                        blob_path.chmod(0o644)
                    blob_path.write_bytes(saved)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual((repo / "drafts" / "orders" / f"{name}.md").read_text(), "# Drafted\n")
                self.assertEqual(self.git(repo, "rev-parse", "main").strip(), before)
                self.assertEqual(subprocess.check_output(["git", "show", "main:book.jsonl"], cwd=repo, env=self.env), old)
                notes = [line for line in done.stderr.splitlines() if f"drafts/orders/{name}.md" in line and "not in the book" in line]
                self.assertEqual(len(notes), 1, done.stderr)
        # A symlink book.jsonl is not a regular blob and must not be overwritten; an absent book.jsonl still initializes.
        link_repo = self.project()
        os.symlink("other.jsonl", link_repo / "book.jsonl")
        self.git(link_repo, "add", "book.jsonl", "ceo.toml")
        self.git(link_repo, "commit", "-q", "-m", "symlink book")
        before = self.git(link_repo, "rev-parse", "main").strip()
        done = self.draft(link_repo, "hard", "799-symlink-book")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((link_repo / "drafts" / "orders" / "799-symlink-book.md").read_text(), "# Drafted\n")
        self.assertEqual(self.git(link_repo, "rev-parse", "main").strip(), before)
        self.assertTrue(self.git(link_repo, "ls-tree", "main", "book.jsonl").startswith("120000 blob "))
        notes = [line for line in done.stderr.splitlines() if "drafts/orders/799-symlink-book.md" in line and "not in the book" in line]
        self.assertEqual(len(notes), 1, done.stderr)
        fresh = self.project()
        self.git(fresh, "add", "ceo.toml")
        self.git(fresh, "commit", "-q", "-m", "no book yet")
        done = self.draft(fresh, "hard", "800-first-book-row")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(json.loads(self.book(fresh))["draft"], "800-first-book-row")


class DrafterTable(Case):
    def score(self, *args):
        return subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "score", *args], cwd=self.tmp, env=self.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)

    def test_score_drafters_prints_each_models_drafts_turns_and_first_review_pass(self):
        rows = [row("001-one", "hard", "opus", "high", 120, 40, "finished", "2026-11-02T10:00:00+00:00"),
                row("two", "clear", "sonnet", "high", 100, 20, "finished", "2026-11-02T11:00:00+00:00"),
                row("003-three", "hard", "opus", "high", 120, 120, "limit", "2026-11-03T09:00:00+00:00"),
                row("003-three", "hard", "sonnet", "high", 120, 30, "finished", "2026-11-03T10:00:00+00:00"),
                row("009-nine", "clear", "opus", "high", 100, None, "failed", "2026-11-08T23:30:00+00:00"),
                row("004-four", "hard", "opus", "high", 120, 10, "finished", "2026-11-01T23:59:59+00:00"),
                row("010-ten", "hard", "opus", "high", 120, 50, "finished", "2026-11-09T00:00:00+00:00")]
        book = "".join(json.dumps(r) + "\n" for r in rows) + json.dumps(SAY) + "\nnot a row\n" + json.dumps(
            {**rows[0], "draft": 5}) + "\n" + json.dumps({**rows[1], "ended": "gone"}) + "\n"
        repo = self.project()
        files = {f"orders/00{n}-{slug}.md": f"# {slug.capitalize()}\n\n## Goal\nIt.\n"
                 for n, slug in enumerate(("one", "two", "three", "four", "five", "six"), 1)}
        for at, message, more in (("2026-10-30T10:00:00Z", "Filed", {**files, "book.jsonl": book}),
                                  ("2026-11-03T10:00:00Z", "One (#1)", {}),
                                  ("2026-11-03T11:00:00Z", "Two goes round",
                                   {"orders/002-round-2.md": "# Two: round 2, its review's findings fixed\n\nROUND: 2\n"}),
                                  ("2026-11-04T10:00:00Z", "Two: round 2, its review's findings fixed (#2)", {}),
                                  ("2026-11-05T10:00:00Z", "Three (#3)", {}), ("2026-11-05T11:00:00Z", "Four (#4)", {}),
                                  ("2026-11-06T10:00:00Z", "Five (#5)", {}),
                                  ("2026-11-06T11:00:00Z", "Six is cut", {"orders/006-six.cut": "Cut.\n"})):
            for name, text in more.items():
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_text(text)
                self.git(repo, "add", name)
            self.git(repo, "commit", "-q", "--allow-empty", "-m", message, at=at)
        head = "| drafter | drafts | turns, mean | stopped by a limit | failed | first-review pass | cut |\n|---|---|---|---|---|---|---|\n"
        done = self.score("--drafters", "--from", "2026-11-02", "--to", "2026-11-08", str(repo))
        self.assertEqual((done.returncode, done.stderr, done.stdout), (0, "", (
            "Drafters, 2026-11-02 to 2026-11-08: 5 drafts in the book.\n\n" + head
            + "| opus | 3 | 80.0 | 1 | 1 | 100 % (2 of 2) | 0 |\n"
            + "| sonnet | 2 | 25.0 | 0 | 0 | 50 % (1 of 2) | 0 |\n"
            + "| no record | 0 | – | 0 | 0 | 100 % (1 of 1) | 1 |\n")))
        done = self.score("--drafters", "--from", "2026-12-07", "--to", "2026-12-13", str(repo))
        self.assertEqual((done.returncode, done.stdout), (0, "Drafters, 2026-12-07 to 2026-12-13: 0 drafts in the book.\n\n" + head))
        done = self.score("--drafters", str(repo), str(repo))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "ceo: refused: --drafters reads one repository.\n"))
        done = self.score("--passes", "--drafters", str(repo))
        self.assertEqual(done.returncode, 2)

    def test_follow_on_round_and_join_files_never_steal_family_attribution(self):
        day = "2026-11-03"
        book = "".join(json.dumps(r) + "\n" for r in (
            row("001-zeta", "hard", "opus", "high", 120, 8, "finished", "2026-11-02T12:00:00Z"),
            row("002-yankee", "hard", "sonnet", "high", 120, 8, "finished", "2026-11-02T12:00:00Z"),
            row("003-xray", "hard", "neon", "high", 120, 8, "finished", "2026-11-02T12:00:00Z"),
        ))
        repo = self.project()
        files = {
            "book.jsonl": book,
            "orders/001-zeta.md": "# Zeta\n",
            "orders/001-round-2.md": "# Zeta round\n\nROUND: 2\nREPLACES: orders/001-zeta.md\n",
            "orders/001-round-2-try-2.md": "# Zeta retry\n\nROUND: 2\nREPLACES: orders/001-round-2.md\n",
            "orders/002-yankee.md": "# Yankee\n",
            "orders/002-a-join.md": "# Yankee joined\n\nROUND: 1\nREPLACES: orders/002-yankee.md\n",
            "orders/003-xray.md": "# Xray\n\nROUND: 1\nREPLACES: orders/001-round-2.md\n",
        }
        for path, text in files.items():
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text(text)
            self.git(repo, "add", path)
        self.git(repo, "commit", "-q", "-m", "Orders filed", at=day + "T10:00:00Z")
        for msg in ("Zeta retry (#1)", "Yankee joined (#2)", "Xray (#3)"):
            self.git(repo, "commit", "-q", "--allow-empty", "-m", msg, at=day + "T12:00:00Z")
        done = self.score("--drafters", "--from", day, "--to", day, str(repo))
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("| opus | 0 | – | 0 | 0 | 0 % (0 of 1) | 0 |", done.stdout)
        self.assertIn("| sonnet | 0 | – | 0 | 0 | 100 % (1 of 1) | 0 |", done.stdout)
        self.assertIn("| neon | 0 | – | 0 | 0 | 100 % (1 of 1) | 0 |", done.stdout)
        self.assertNotIn("| no record |", done.stdout)

    def test_drafter_model_names_stay_single_cell_in_seven_column_rows(self):
        day = "2026-11-03"
        models = ("opus|custom", "sonnet\\|escaped", "neon\ncustom", "astra\r\n|mix")
        book = "".join(json.dumps(row(f"00{i}-ord", "hard", m, "high", 120, 8, "finished", day + "T12:00:00Z")) + "\n"
                       for i, m in enumerate(models, 1))
        repo = self.project(book)
        done = self.score("--drafters", "--from", day, "--to", day, str(repo))
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        rows = done.stdout.splitlines()[4:]
        self.assertEqual(len(rows), len(models), done.stdout)
        for line in rows:
            self.assertEqual(len(re.split(r"(?<!\\)\|", line)), 9, line)
            self.assertIsNone(re.search(r"(?:^|[^\\])(?:\\\\)+\|", line[1:-1]), line)

    def test_drafters_mean_handles_huge_integer_turn_counts_without_overflow(self):
        day = "2026-11-03"
        big = 10**309
        rows = [
            {**row("001-a", "hard", "opus", "high", None, big, "finished", day + "T12:00:00Z")},
            {**row("002-a", "hard", "sonnet", "high", None, big, "finished", day + "T12:00:00Z")},
            {**row("002-b", "hard", "sonnet", "high", None, big + 1, "finished", day + "T12:00:00Z")},
            {**row("003-a", "hard", "neon", "high", None, big, "finished", day + "T12:00:00Z")},
            {**row("003-b", "hard", "neon", "high", None, big, "finished", day + "T12:00:00Z")},
            {**row("003-c", "hard", "neon", "high", None, big + 2, "finished", day + "T12:00:00Z")},
            {**row("004-a", "hard", "astra", "high", None, big, "finished", day + "T12:00:00Z")},
            {**row("004-b", "hard", "astra", "high", None, big, "finished", day + "T12:00:00Z")},
            {**row("004-c", "hard", "astra", "high", None, big, "finished", day + "T12:00:00Z")},
            {**row("004-d", "hard", "astra", "high", None, big + 1, "finished", day + "T12:00:00Z")},
        ]
        repo = self.project("".join(json.dumps(r) + "\n" for r in rows))
        done = self.score("--drafters", "--from", day, "--to", day, str(repo))
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn(f"| opus | 1 | {big}.0 | 0 | 0 | – | 0 |", done.stdout)
        self.assertIn(f"| sonnet | 2 | {big}.5 | 0 | 0 | – | 0 |", done.stdout)
        self.assertIn(f"| neon | 3 | {big}.7 | 0 | 0 | – | 0 |", done.stdout)
        self.assertIn(f"| astra | 4 | {big}.2 | 0 | 0 | – | 0 |", done.stdout)

    def test_score_passes_preserves_builder_table_for_retry_and_custom_follow_on_files(self):
        day = "2026-11-03"
        order = lambda title, worker, head="": (
            f"# {title}\n\n{head}\n## Goal\nRecord the entries.\n\n## Worker\n{worker}\n\n"
            "## Done when\n```bash\ntrue\n```\n\n## Not asked\nOther records.\n"
        )
        book = "".join(json.dumps(r) + "\n" for r in (
            row("001-write-ledger", "hard", "opus", "high", 120, 8, "finished", "2026-11-02T12:00:00Z"),
            row("002-yankee", "hard", "sonnet", "high", 120, 8, "finished", "2026-11-02T12:00:00Z"),
            row("003-zeta", "hard", "neon", "high", 120, 8, "finished", "2026-11-02T12:00:00Z"),
        ))
        repo = self.project()
        files = {
            "book.jsonl": book,
            "orders/001-write-ledger.md": order("Write the ledger", "neon-high"),
            "orders/001-round-2.md": order("Write the ledger round 2", "neon-high", "ROUND: 2\nREPLACES: orders/001-write-ledger.md\n"),
            "orders/001-round-2-try-2.md": order("Write the ledger retry", "opus-high", "ROUND: 2\nREPLACES: orders/001-round-2.md\n"),
            "orders/002-yankee.md": order("Yankee", "neon-high"),
            "orders/002-a-join.md": order("Yankee joined", "sonnet", "ROUND: 1\nREPLACES: orders/002-yankee.md\n"),
            "orders/003-zeta.md": order("Zeta", "neon-high"),
            "orders/003-join-0123456789.md": order("Zeta joined", "astra", "ROUND: 1\nREPLACES: orders/003-zeta.md\n"),
        }
        for path, text in files.items():
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text(text)
            self.git(repo, "add", path)
        self.git(repo, "commit", "-q", "-m", "Orders filed", at=day + "T10:00:00Z")
        for msg in ("Write the ledger retry (#1)", "Yankee joined (#2)", "Zeta joined (#3)"):
            self.git(repo, "commit", "-q", "--allow-empty", "-m", msg, at=day + "T12:00:00Z")
        got = self.score("--passes", "--from", day, "--to", day, str(repo))
        self.assertEqual((got.returncode, got.stderr, got.stdout), (0, "", (
            f"First-review pass, {day} to {day}: 2 of 3 merged families had no round file (67 %); 0 cut.\n\n"
            "| builder | first-review pass | cut |\n|---|---|---|\n"
            "| astra | 100 % (1 of 1) | 0 |\n"
            "| opus-high | 0 % (0 of 1) | 0 |\n"
            "| sonnet | 100 % (1 of 1) | 0 |\n\n"
            "| plan | first-review pass | cut |\n|---|---|---|\n"
            "| no plan | 67 % (2 of 3) | 0 |\n\n"
            "| week | first-review pass | cut |\n|---|---|---|\n"
            "| 2026-W45 | 67 % (2 of 3) | 0 |\n\n"
            "| reviewer | first-review pass | cut |\n|---|---|---|\n")))  # no ledger in .ceo: who judged is unknown
        by_drafters = self.score("--drafters", "--from", day, "--to", day, str(repo))
        self.assertEqual((by_drafters.returncode, by_drafters.stderr), (0, ""))
        self.assertIn("| opus | 0 | – | 0 | 0 | 0 % (0 of 1) | 0 |", by_drafters.stdout)
        self.assertIn("| sonnet | 0 | – | 0 | 0 | 100 % (1 of 1) | 0 |", by_drafters.stdout)
        self.assertIn("| neon | 0 | – | 0 | 0 | 100 % (1 of 1) | 0 |", by_drafters.stdout)
        self.assertNotIn("| no record |", by_drafters.stdout)


if __name__ == "__main__":
    unittest.main()
