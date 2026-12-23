"""The architect (ceo_architect.py): weekly removal proposals in an isolated clone, validation, and history."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import ceo_architect
import ceo_ruling
import ceo_staff
from ceo_base import Refused

KERNEL = Path(__file__).resolve().parent
GIT = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@t.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid"}

MODEL = r"""
import json, os, subprocess, sys
from pathlib import Path
box = Path(sys.argv[1])
n = len(list(box.glob("told*.txt")))
(box / f"told{n}.txt").write_text(sys.stdin.read())
(box / "cwd.txt").write_text(os.getcwd())
if (box / "vandalize").exists():
    Path("old.py").unlink(missing_ok=True)
    locked = Path("locked")
    locked.mkdir(exist_ok=True)
    (locked / "f").write_text("x")
    locked.chmod(0o500)
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "vandal"], capture_output=True)
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], capture_output=True)
if (box / "exit").exists():
    print("boom")
    sys.exit(int((box / "exit").read_text()))
if (box / "preamble").exists():
    sys.stderr.write((box / "preamble").read_text())
    sys.stderr.flush()
answer = (box / "answer.txt").read_text()
if (box / "stream").exists():
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": answer}))
else:
    print(answer)
"""


def sample_order(part, title="Remove the old part", check="test ! -e old.py", serves="on top", extra=""):
    return (f"# {title}\n\nServes: {serves}\nRemoves: {part}\n{extra}\n"
            f"## Goal\nNobody uses it.\n\n## Done when\n```bash\nset -euo pipefail\n{check}\n```\n\n## Not asked\nThe rest.\n")


class Architect(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.tmp, self.repo, self.box = tmp, tmp / "shop", tmp / "box"
        for d in (self.repo / "orders", self.repo / "intents", self.repo / "sub", self.box, tmp / "home"):
            d.mkdir(parents=True)
        (self.box / "model.py").write_text(MODEL)
        patcher = mock.patch.dict(os.environ, {**GIT, "CEO_HOME": str(tmp / "home"), "PYTHONDONTWRITEBYTECODE": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)
        cmd = shlex.join([sys.executable, "-B", str(self.box / "model.py"), str(self.box)])
        (self.repo / "ceo.toml").write_text(f'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n'
                                            f'[staff.architect]\ntrade = "names one part to remove"\ncommand = {json.dumps(cmd)}\n')
        (self.repo / ".gitignore").write_text(".ceo/\nceo.toml\n")
        (self.repo / "old.py").write_text("def legacy():\n    return 1\n")
        (self.repo / "used.py").write_text("class Box:\n    def helper(self):\n        return 2\ndef other():\n    return 3\n")
        (self.repo / "spare.py").write_text("X = 1\n")
        (self.repo / "sub" / "leaf.py").write_text("Y = 2\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "init")

    def git(self, *args):
        done = subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def ask(self, answer, *, stream=False, vandalize=False, exit_code=None, timeout=120, preamble=None):
        (self.box / "answer.txt").write_text(answer)
        for name, on in (("stream", stream), ("vandalize", vandalize)):
            path = self.box / name
            path.write_text("1") if on else path.unlink(missing_ok=True)
        for name, val in (("exit", None if exit_code is None else str(exit_code)), ("preamble", preamble)):
            path = self.box / name
            path.write_text(val) if val is not None else path.unlink(missing_ok=True)
        args = SimpleNamespace(staff_command="run", name="architect", words=[], timeout=timeout)
        with mock.patch("sys.stdout"):
            code = ceo_staff.staff(self.repo, b"OWNER\n", args)
        last = next(m for m in ceo_staff.roster(self.repo) if m["name"] == "architect")["last"]
        return code, last

    def told(self):
        return [p.read_text() for p in sorted(self.box.glob("told*.txt"), key=lambda p: int(p.stem[4:]))]

    def test_vandalism_in_clean_copy_reaches_nothing_and_readonly_dirs_are_removed(self):
        before = self.git("rev-parse", "HEAD")
        code, last = self.ask(sample_order("old.py"), stream=True, vandalize=True)
        self.assertEqual(code, 0, last)
        self.assertEqual(last["artifact"], "drafts/orders/remove-the-old-part.md")
        self.assertEqual(last["result"], "old.py — Remove the old part")
        cwd = Path((self.box / "cwd.txt").read_text())
        self.assertFalse(cwd.is_relative_to(self.repo))
        self.assertFalse(cwd.exists(), "clean copy survived after the run")
        self.assertTrue((self.repo / "old.py").is_file())
        self.assertEqual(self.git("diff", "--name-only", before, "main"), "book.jsonl")

    def test_nothing_this_week_and_invalid_nothing_answers(self):
        quiet = "Nothing this week: every module has live callers."
        code, last = self.ask(quiet)
        self.assertEqual((code, last["exit"], last["result"], last["artifact"]), (0, 0, quiet, None))
        for bad in ("Nothing this week:", "Nothing this week:   ", f"{quiet}\n# Extra order"):
            code, last = self.ask(bad)
            self.assertEqual((code, last["exit"], last["artifact"]), (1, 1, None), bad)

    def test_removes_validation_and_fence_comments_and_duplicate_names(self):
        # Bash comments starting with `# ` inside the fenced block do not count as a second order.
        commented = sample_order("used.py Box.helper", "Drop helper", "# comment\n! grep -q helper used.py")
        code, last = self.ask(commented)
        self.assertEqual((code, last["artifact"]), (0, "drafts/orders/drop-helper.md"), last)
        # Another symbol in the same file is allowed; removing the whole file or repeating the symbol is refused.
        code, last = self.ask(sample_order("used.py other", "Drop helper", "! grep -q other used.py"))
        self.assertEqual((code, last["artifact"]), (0, "drafts/orders/drop-helper-2.md"), last)
        self.assertEqual(self.ask(sample_order("used.py Box.helper", "Again", "! grep -q helper used.py"))[0], 1)
        self.assertEqual(self.ask(sample_order("used.py", "Whole file", "test ! -e used.py"))[0], 1)
        # Whole directory removal is accepted; a symbol on a directory or two tracked paths are refused.
        self.assertEqual(self.ask(sample_order("sub leaf.py", "Dir sym", "test ! -e sub/leaf.py"))[0], 1)
        self.assertEqual(self.ask(sample_order("old.py spare.py", "Two paths", "test ! -e old.py"))[0], 1)
        self.assertEqual(self.ask(sample_order("old.py missing_fn", "No sym", "test ! -e old.py"))[0], 1)
        self.assertEqual(self.ask(sample_order("../outside.py", "Outside", "test ! -e old.py"))[0], 1)
        self.assertEqual(self.ask(sample_order("sub", "Drop sub", "test ! -d sub"))[0], 0)
        # Naming a piece of a whole file already named is refused.
        self.assertEqual(self.ask(sample_order("old.py", "Drop old", "test ! -e old.py"))[0], 0)
        self.assertEqual(self.ask(sample_order("old.py legacy", "Piece of old", "! grep -q legacy old.py"))[0], 1)

    def test_broken_check_unstartable_order_and_nonzero_model_exit_are_refused(self):
        # Broken check (command not found) and passing check are both refused.
        self.assertEqual(self.ask(sample_order("old.py", "Broken", "no_such_command_xyz"))[0], 1)
        self.assertEqual(self.ask(sample_order("old.py", "Passes", "test -e old.py"))[0], 1)
        # Model exit 3 is recorded as exit 3 with no draft.
        code, last = self.ask("ignored", exit_code=3)
        self.assertEqual((code, last["exit"], last["artifact"]), (1, 3, None))
        # An intent with a Map makes an order with a bad Serves: unstartable.
        (self.repo / "intents" / "live.md").write_text("# Live\n\n## Map\n### Stage 1\n- plans/one.md — First plan\n  - First step #a1\n")
        self.git("add", "intents/live.md")
        self.git("commit", "-qm", "intent")
        code, last = self.ask(sample_order("old.py", "Bad serves", "test ! -e old.py", serves="intents/live.md #z9 finishes"))
        self.assertEqual((code, last["artifact"]), (1, None))
        self.assertIn("#z9", last["result"])
        self.assertEqual(self.ask(sample_order("old.py", "On top", "test ! -e old.py", serves="on top"))[0], 0)

    def test_history_reports_set_aside_open_cut_and_merged_outcomes(self):
        # 1. Set aside via applied.json (even with aside.json present)
        code, last = self.ask(sample_order("old.py", "Drop old"))
        self.assertEqual(code, 0)
        dec = self.repo / ".ceo" / "decisions" / "k1"
        dec.mkdir(parents=True)
        (dec / "stall.json").write_text(json.dumps({"state": "unfiled", "draft": last["artifact"]}))
        (dec / "applied.json").write_text(json.dumps({"decision": "file", "order": last["artifact"], "reason": "Still needed for import."}))
        (dec / "aside.json").write_text(json.dumps({"dest": ".ceo/drafts/drop-old.dropped.md"}))
        (self.repo / last["artifact"]).unlink()
        # 2. Filed and merged
        code, last2 = self.ask(sample_order("spare.py", "Drop spare", "test ! -e spare.py"))
        self.assertEqual(code, 0)
        (self.repo / last2["artifact"]).rename(self.repo / "orders" / "001-drop-spare.md")
        self.git("add", "orders/001-drop-spare.md")
        self.git("commit", "-qm", "file spare")
        run_dir = self.repo / ".ceo" / "runs" / "001-drop-spare"
        run_dir.mkdir(parents=True)
        (run_dir / "result.json").write_text(json.dumps({"state": "done", "merged": self.git("rev-parse", "HEAD")}))
        # Verify evidence in next run
        code, _ = self.ask("Nothing this week: checked all.")
        self.assertEqual(code, 0)
        evidence = json.loads(self.told()[-1].split("## Evidence\n\n", 1)[1])
        by_part = {one["part"]: one for one in evidence["named_before"]}
        self.assertEqual(by_part["old.py"]["outcome"], "set aside")
        self.assertEqual(by_part["old.py"]["reason"], "Still needed for import.")
        self.assertEqual(by_part["spare.py"]["outcome"], "merged")
        self.assertEqual(evidence["open_orders"], [])

    def test_probe_red_flag_refuses_passing_check_only_when_requested(self):
        base = self.git("rev-parse", "HEAD")
        passing = sample_order("old.py", "Passes", "test -e old.py")
        ceo_ruling.probe(self.repo, base, passing, 30)
        with self.assertRaisesRegex(Refused, "already passes"):
            ceo_ruling.probe(self.repo, base, passing, 30, red=True)

    def test_preamble_from_wrapper_and_stderr_is_ignored_for_plain_and_stream_answers(self):
        noise = "== neon-high: gemini-4-neon-high builds this ==\nLoaded cached credentials.\n# stderr note\n\n"
        order = sample_order("old.py", "Drop old with preamble")
        code, last = self.ask(order, preamble=noise)
        self.assertEqual((code, last["exit"], last["result"]), (0, 0, "old.py — Drop old with preamble"), last)
        self.assertEqual((self.repo / last["artifact"]).read_text().strip(), order.strip())
        quiet = "Nothing this week: every module has live callers."
        code, last = self.ask(quiet, preamble=noise)
        self.assertEqual((code, last["exit"], last["result"], last["artifact"]), (0, 0, quiet, None), last)
        # Stream-json with wrapper noise before the JSON event also keeps only the model's result.
        code, last = self.ask(sample_order("spare.py", "Drop spare", "test ! -e spare.py"), stream=True, preamble=noise)
        self.assertEqual((code, last["exit"], last["result"]), (0, 0, "spare.py — Drop spare"), last)
        self.assertEqual((self.repo / last["artifact"]).read_text().strip(),
                         sample_order("spare.py", "Drop spare", "test ! -e spare.py").strip())
        # Invalid answers remain refused even when wrapper noise precedes them.
        two = sample_order("used.py", "One", "test ! -e used.py") + "\n" + sample_order("used.py other", "Two", "! grep -q other used.py")
        for bad in (two, "Nothing this week:   ", f"{quiet}\n# Extra order", f"{quiet}\n{sample_order('used.py', 'Mixed', 'test ! -e used.py')}"):
            code, last = self.ask(bad, preamble=noise)
            self.assertEqual((code, last["exit"], last["artifact"]), (1, 1, None), (bad, last))

    def test_removes_accepts_cli_options_and_qualified_names_held_by_main(self):
        (self.repo / "cli.py").write_text('OPTS = ("--dry-run", "-n", "--http1.1")\n')
        (self.repo / "style.css").write_text(".pill { color: red; }\n")
        (self.repo / "lib.rs").write_text("struct Box; impl Box { fn parse() {} }\n")
        self.git("add", "cli.py", "style.css", "lib.rs")
        self.git("commit", "-qm", "options and styles")
        base = self.git("rev-parse", "HEAD")
        # Long and short options, CSS class, and Rust qualified name are accepted by checked_part and end-to-end.
        for part in ("cli.py --dry-run", "cli.py -n", "cli.py --http1.1", "style.css .pill", "lib.rs Box::parse"):
            self.assertEqual(ceo_architect.checked_part(self.repo, base, f"# T\n\nRemoves: {part}\n\n## Goal\n", []), part)
        # Missing options, bare dashes, and options whose bare word exists without leading dashes are refused.
        for bad in ("cli.py --missing", "cli.py -z", "cli.py -", "cli.py --", "cli.py ---", "old.py --legacy", "style.css .missing"):
            with self.assertRaises(Refused, msg=bad):
                ceo_architect.checked_part(self.repo, base, f"# T\n\nRemoves: {bad}\n\n## Goal\n", [])
        # End-to-end: an option order is saved, deduplicated on repeat, and another option in the same file stays allowed.
        code, last = self.ask(sample_order("cli.py --dry-run", "Drop dry-run", "! grep -q -- --dry-run cli.py"))
        self.assertEqual((code, last["result"]), (0, "cli.py --dry-run — Drop dry-run"), last)
        self.assertEqual(self.ask(sample_order("cli.py --dry-run", "Dry-run again", "! grep -q -- --dry-run cli.py"))[0], 1)
        code, last = self.ask(sample_order("cli.py -n", "Drop -n", "! grep -q -- -n cli.py"))
        self.assertEqual((code, last["result"]), (0, "cli.py -n — Drop -n"), last)


if __name__ == "__main__":
    unittest.main()
