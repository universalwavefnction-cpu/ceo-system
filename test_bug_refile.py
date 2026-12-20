"""A known bug is counted under .ceo/ with no commit to main, a lately closed bug opens again once instead of
filing a new number (and not a third time within a week), and a reopened bug can file a second fix order."""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_bugs
import ceo_records
import test_bug_door
import test_chute
import test_door
import test_tick

KERNEL = Path(__file__).resolve().parent
REPORT = "The cart's total leaves out the first item: 2 and 3 cost 3."


class Refile(test_door.DoorCase):
    def bug(self, words=REPORT, *extra):
        done = subprocess.run([sys.executable, str(test_tick.CEO), "bug", words, *extra], cwd=self.repo,
                              env=self.env, capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def shown(self, path):
        return subprocess.run(["git", "--git-dir", str(self.origin), "show", f"main:{path}"], capture_output=True,
                              encoding="utf-8", env=self.env).stdout

    def files(self):
        return subprocess.run(["git", "--git-dir", str(self.origin), "ls-tree", "-r", "--name-only", "main"],
                              capture_output=True, encoding="utf-8", env=self.env).stdout.split()

    def dated_commit(self, message, days):
        when = f"@{int(time.time() - days * 86400)} +0000"
        env = {**self.env, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
        for args in (["add", "-A"], ["commit", "-qm", message], ["push", "-q", "origin", "main"]):
            subprocess.run(["git", *args], cwd=self.repo, env=env, check=True, capture_output=True)

    def close(self, n, days, why=None):
        """Close bug n on main by adding ## Closed, its commit dated days back."""
        self.git("pull", "-q", "--ff-only", "origin", "main")
        path = self.repo / "bugs" / f"{n}.md"
        reason = why or f"fixed by orders/099-bug-{n}-fix.md"
        path.write_text(path.read_text() + f"\n## Closed\n\n2026-12-01 10:00: {reason}.\n")
        self.dated_commit(f"Bug {n}: closed", days)

    def cut_newest(self, n, days, words="Cut on the owner's word.\n"):
        """Close bug n on main by cutting its newest order, dated days back."""
        self.git("pull", "-q", "--ff-only", "origin", "main")
        orders = [p for p in self.files() if re.fullmatch(rf"orders/\d+-bug-{n}-[\w-]+\.md", p)]
        newest = max(orders, key=lambda p: int(re.match(r"orders/(\d+)-", p)[1]))
        (self.repo / f"{newest[:-3]}.cut").write_text(words)
        self.dated_commit(f"Bug {n}: cut {newest}", days)

    def sightings(self):
        return ceo.read_json(self.repo / ".ceo" / "bug-sightings.json")

    def test_sightings_of_an_open_bug_commit_nothing_and_record_count_and_time(self):
        self.assertIn("bug 1 is filed", self.bug())
        head = self.main()
        second = self.bug()
        third = self.bug()
        self.assertEqual(self.main(), head, "a sighting of an open bug was committed to main")
        self.assertIn("bug 1 is open, seen 2 times", second)
        self.assertIn("bug 1 is open, seen 3 times", third)
        entry = self.sightings().get("1", {})
        self.assertEqual(entry.get("count"), 3)
        self.assertRegex(str(entry.get("last") or ""), r"^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d")
        self.assertEqual(self.shown("bugs/1.md").count("\n### "), 1)

    def test_two_reports_arriving_at_once_are_both_counted_with_no_commit(self):
        self.assertIn("bug 1 is filed", self.bug())
        head = self.main()
        procs = [subprocess.Popen([sys.executable, str(test_tick.CEO), "bug", REPORT], cwd=self.repo, env=self.env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") for _ in range(4)]
        outputs = [proc.communicate(timeout=120) for proc in procs]
        for proc, (out, err) in zip(procs, outputs):
            self.assertEqual(proc.returncode, 0, out + err)
            self.assertIn("bug 1 is open, seen ", out)
        self.assertEqual(self.main(), head, "concurrent sightings committed to main")
        self.assertEqual(self.sightings()["1"]["count"], 5)
        self.assertEqual(sorted(int(re.search(r"seen (\d+) times", out)[1]) for out, _ in outputs), [2, 3, 4, 5])
        # Direct concurrent record_sighting calls without record.lock also lose no count.
        barrier, seen, errs = threading.Barrier(4), [], []
        text = self.shown("bugs/1.md")

        def bump():
            try:
                barrier.wait(timeout=10)
                seen.append(ceo_bugs.record_sighting(self.repo, 1, text))
            except BaseException as err:
                errs.append(err)

        threads = [threading.Thread(target=bump) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(errs, [])
        self.assertEqual(sorted(seen), [6, 7, 8, 9])
        self.assertEqual(self.sightings()["1"]["count"], 9)

    def test_lately_closed_bug_opens_once_more_and_not_a_third_time_within_a_week(self):
        self.bug()
        self.close(1, days=1)
        reopened = self.bug()
        self.assertIn("bug 1 is opened again", reopened)
        self.assertNotIn("bugs/2.md", self.files())
        report = self.shown("bugs/1.md")
        self.assertIsNone(re.search(r"^## Closed$", report, re.M))
        self.assertIn("## Earlier close", report)
        self.assertIn("fixed by orders/099-bug-1-fix.md", report)
        self.assertIn("## Opened again", report)
        self.assertEqual(sorted(p for p in self.files() if re.fullmatch(r"orders/\d+-bug-1-reproduce\.md", p)),
                         ["orders/001-bug-1-reproduce.md", "orders/002-bug-1-reproduce.md"])
        # Sighting while reopened commits nothing and counts both committed reports plus itself.
        head = self.main()
        said = self.bug()
        self.assertEqual(self.main(), head)
        self.assertIn("bug 1 is open, seen 3 times", said)
        # Closed again within a week of reopening: counted, no commit, no bug 2.
        self.close(1, days=0)
        head = self.main()
        third = self.bug()
        self.assertEqual(self.main(), head, "a bug reopened this week was opened a third time")
        self.assertNotIn("bugs/2.md", self.files())
        self.assertIn("bug 1", third)
        self.assertIn("seen 4 times", third)
        self.assertEqual(self.sightings()["1"]["count"], 4)

    def test_bug_closed_by_cut_opens_again_within_14_days_and_files_new_after_14_days(self):
        self.bug()
        self.cut_newest(1, days=3)
        said = self.bug()
        self.assertIn("bug 1 is opened again", said)
        self.assertNotIn("bugs/2.md", self.files())
        self.assertEqual(len([p for p in self.files() if re.fullmatch(r"orders/\d+-bug-1-reproduce\.md", p)]), 2)
        # Cut more than 14 days ago -> new bug.
        self.cut_newest(1, days=20)
        self.assertIn("bug 2 is filed", self.bug())
        self.assertIn("bugs/2.md", self.files())

    def test_reopening_after_a_cut_keeps_a_checked_script_and_its_order_still_fails_on_main(self):
        self.bug()
        # The earlier reproduction, which a tracked check of the project runs, as the kernel's test_private does.
        script = "#!/usr/bin/env bash\nexit 1\n"
        (self.repo / "bugs/1").mkdir()
        (self.repo / "bugs/1/repro.sh").write_text(script)
        (self.repo / "bugs/1/repro.sh").chmod(0o755)
        (self.repo / "check_repro.sh").write_text("test \"$(bash bugs/1/repro.sh; echo $?)\" = 1\n")
        self.dated_commit("Bug 1: its reproduction and the check that runs it", days=5)
        self.cut_newest(1, days=2)
        self.assertIn("bug 1 is opened again", self.bug())
        self.git("pull", "-q", "--ff-only", "origin", "main")
        self.assertEqual((self.repo / "bugs/1/repro.sh").read_text(), script, "the earlier script changed")
        self.assertTrue(os.access(self.repo / "bugs/1/repro.sh", os.X_OK))
        check = lambda: subprocess.run(["bash", "check_repro.sh"], cwd=self.repo, env=self.env).returncode
        self.assertEqual(check(), 0, "the check reading the earlier script broke when the bug opened again")
        order = self.shown("orders/002-bug-1-reproduce.md")
        self.assertIn("the earlier script", order)
        done_when = ceo_records.parse_order(order)[1]
        run = lambda: subprocess.run(["bash", "-c", done_when], cwd=self.repo, env=self.env,
                                     capture_output=True).returncode
        self.assertNotEqual(run(), 0, "the reopened reproduce order's done-when passes on main: it would never run")
        (self.repo / "bugs/1/repro.sh").write_text("#!/usr/bin/env bash\n# the cart, again\nexit 1\n")
        self.assertEqual(run(), 0, "a fresh failing script does not pass the reopened order")
        (self.repo / "bugs/1/repro.sh").write_text("#!/usr/bin/env bash\n# the cart, fixed\nexit 0\n")
        self.assertNotEqual(run(), 0, "a fresh script that passes on main passes the reopened order")

    def test_fresh_script_pins_every_valid_reproduce_template_shape(self):
        self.bug()
        script, repro = "#!/usr/bin/env bash\nexit 1\n", self.repo / "bugs/1/repro.sh"
        repro.parent.mkdir()
        repro.write_text(script)
        repro.chmod(0o755)
        self.dated_commit("Bug 1: earlier script", days=2)
        base, f, chk = self.main(), "`" * 3, "test -x bugs/1/repro.sh && ! bash bugs/1/repro.sh"
        go = lambda s: subprocess.run(["bash", "-c", s], cwd=self.repo, env=self.env, capture_output=True).returncode
        variants = {
            "blank-line": f"# Bug 1\n\n## Goal\nRepro.\n\n## Done when\n\n{f}bash\n{chk}\n{f}\n\n## Not asked\nMore.\n",
            "prose-nonbash-spaces": (f"# Bug 1\n\n##  Goal  \nRepro.\n\n##  Done when  \n\nRun:\n{f}text\nbugs/1/repro.sh\n{f}\n\n"
                                     f"{f}bash  \n{chk}\n{f}  \n\n## Not asked\nMore.\n"),
            "goal-last-decoy-crlf": (f"# Bug 1\r\n\r\n## Done when\r\n\r\n{f}bash\r\n{chk}\r\n{f}\r\n"
                                     f"\r\n## Not asked\r\nMore.\r\n\r\n## Goal\r\n~~~\r\n## Done when\r\n{f}bash\r\ntrue\r\n{f}\r\n~~~\r\nRepro."),
            "goal-last-unclosed": f"# Bug 1\n\n## Done when\n{f}bash\n{chk}\n{f}\n\n## Not asked\nMore.\n\n## Goal\n{f}text\nunclosed",
        }
        for name, tpl in variants.items():
            with self.subTest(variant=name):
                order = ceo_bugs.fresh_script(self.repo, base, 1, tpl)
                self.assertIn("the earlier script", order)
                dw = ceo_records.parse_order(order)[1]
                repro.write_text(script)
                self.assertNotEqual(go(dw), 0)
                repro.write_text("#!/usr/bin/env bash\n# fresh\nexit 1\n")
                self.assertEqual(go(dw), 0)
        shared = self.repo / "shared.sh"
        shared.write_text(script)
        shared.chmod(0o755)
        repro.unlink()
        repro.symlink_to("../../shared.sh")
        self.dated_commit("Bug 1: symlinked script", days=1)
        sym_dw = ceo_records.parse_order(ceo_bugs.fresh_script(self.repo, self.main(), 1, variants["blank-line"]))[1]
        self.assertNotEqual(go(sym_dw), 0)
        repro.unlink()
        repro.write_text("#!/usr/bin/env bash\n# fresh\nexit 1\n")
        repro.chmod(0o755)
        self.assertEqual(go(sym_dw), 0)

    def test_bug_closed_long_ago_or_dropped_by_ceo_files_a_new_bug(self):
        self.bug()
        self.close(1, days=20)
        self.assertIn("bug 2 is filed", self.bug())
        # Dropped on its CEO's word even 0 days ago keeps today's behaviour (files bug 3, does not reopen bug 2).
        self.close(2, days=0, why=ceo.DROPPED)
        self.assertIn("bug 3 is filed", self.bug())

    def test_bug_reopened_more_than_a_week_ago_can_open_again_after_closing(self):
        self.bug()
        self.close(1, days=12)
        # Simulate a reopening committed 9 days ago, then closed 1 day ago.
        self.git("pull", "-q", "--ff-only", "origin", "main")
        path = self.repo / "bugs" / "1.md"
        path.write_text(ceo_bugs.reopen_text(path.read_text(), ceo_records.report("from the owner", REPORT)))
        self.dated_commit("Bug 1: opened again", days=9)
        self.close(1, days=1)
        said = self.bug()
        self.assertIn("bug 1 is opened again", said)
        self.assertNotIn("bugs/2.md", self.files())
        self.assertIsNone(re.search(r"^## Closed$", self.shown("bugs/1.md"), re.M))

    def test_a_second_fix_order_is_filed_after_a_bug_opened_again(self):
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write('\n[workers]\nsonnet = "claude -p --model sonnet"\n[reviewers]\nclaude = "codex exec -"\n')
        self.dated_commit("configure workers", days=0)
        self.assertIn("bug 1 is filed", self.bug())
        # First reproduce merges -> first fix order filed.
        first_repro_merge = self.main()
        run1 = self.run_dir("001-bug-1-reproduce")
        run1.mkdir(parents=True)
        ceo.write_json(run1 / "result.json", {"order": "orders/001-bug-1-reproduce.md", "state": "done",
                                              "merged": first_repro_merge})
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()) as out:
            ceo_records.bug_moves(self.repo)
        self.assertIn("orders/002-bug-1-fix.md is filed and runs", out.getvalue())
        self.assertIn("orders/002-bug-1-fix.md", self.files())
        # First fix merges -> bug 1 closes.
        run2 = self.run_dir("002-bug-1-fix")
        run2.mkdir(parents=True)
        ceo.write_json(run2 / "result.json", {"order": "orders/002-bug-1-fix.md", "state": "done",
                                              "merged": self.main()})
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()):
            ceo_records.bug_moves(self.repo)
        self.assertIsNotNone(re.search(r"^## Closed$", self.shown("bugs/1.md"), re.M))
        # Reported again -> bug 1 opens again with orders/003-bug-1-reproduce.md.
        self.assertIn("bug 1 is opened again, and orders/003-bug-1-reproduce.md is filed and runs", self.bug())
        self.assertIn("orders/003-bug-1-reproduce.md", self.files())
        # Stale filing for the old reproduce merge SHA must not prematurely file a second fix.
        with patch.dict(os.environ, self.env):
            self.assertIsNone(ceo_records.record_on_main(
                self.repo, "bug 1", ceo_records.filing(self.repo, 1, "fix", "", first_repro_merge)))
        # Newer reproduce merges -> second fix order orders/004-bug-1-fix.md is filed!
        second_repro_merge = self.main()
        self.assertNotEqual(second_repro_merge, first_repro_merge)
        run3 = self.run_dir("003-bug-1-reproduce")
        run3.mkdir(parents=True)
        ceo.write_json(run3 / "result.json", {"order": "orders/003-bug-1-reproduce.md", "state": "done",
                                              "merged": second_repro_merge})
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()) as out:
            ceo_records.bug_moves(self.repo)
        self.assertIn("orders/004-bug-1-fix.md is filed and runs", out.getvalue())
        self.assertIn("orders/004-bug-1-fix.md", self.files())
        self.assertIn(second_repro_merge, self.shown("orders/004-bug-1-fix.md"))
        # A repeat filing call for the same cycle files no third fix order.
        with patch.dict(os.environ, self.env):
            self.assertIsNone(ceo_records.record_on_main(
                self.repo, "bug 1", ceo_records.filing(self.repo, 1, "fix", "", second_repro_merge)))
        # Second fix merges -> bug 1 closes cleanly again.
        run4 = self.run_dir("004-bug-1-fix")
        run4.mkdir(parents=True)
        ceo.write_json(run4 / "result.json", {"order": "orders/004-bug-1-fix.md", "state": "done",
                                              "merged": self.main()})
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()):
            ceo_records.bug_moves(self.repo)
        self.assertIsNotNone(re.search(r"^## Closed$", self.shown("bugs/1.md"), re.M))

    def test_retrying_old_fix_round_or_failed_night_reproduce_does_not_close_reopened_bug(self):
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write('\n[workers]\nsonnet = "claude -p --model sonnet"\n[reviewers]\nclaude = "codex exec -"\n')
        self.dated_commit("configure workers", days=0)
        self.assertIn("bug 1 is filed", self.bug())
        self.commit_order("002-bug-1-fix.md", "# Bug 1: fix\n")
        self.commit_order("002-round-2.md", "# Bug 1: fix round 2\n\nORDER: 002\nROUND: 2\nREPLACES: orders/002-bug-1-fix.md\n")
        old_fix_merge = self.main()
        run_r2 = self.run_dir("002-round-2")
        run_r2.mkdir(parents=True)
        ceo.write_json(run_r2 / "result.json", {"order": "orders/002-round-2.md", "state": "done", "merged": old_fix_merge})
        self.close(1, days=0, why=f"fixed by orders/002-round-2.md, merged as {old_fix_merge}")
        self.assertIn("bug 1 is opened again", self.bug())
        self.assertIsNone(re.search(r"^## Closed$", self.shown("bugs/1.md"), re.M))
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()):
            ceo_records.bug_moves(self.repo)
        self.assertIsNone(re.search(r"^## Closed$", self.shown("bugs/1.md"), re.M),
                          "retrying an earlier cycle's fix round reclosed reopened bug 1")
        self.assertTrue(ceo.read_json(run_r2 / "result.json").get("moved"))
        # A current-cycle fix round (filed after orders/003-bug-1-reproduce.md) still closes bug 1.
        self.commit_order("004-bug-1-fix.md", "# Bug 1: second fix\n")
        self.commit_order("004-round-2.md", "# Bug 1: second fix round 2\n\nORDER: 004\nROUND: 2\nREPLACES: orders/004-bug-1-fix.md\n")
        run_new = self.run_dir("004-round-2")
        run_new.mkdir(parents=True)
        ceo.write_json(run_new / "result.json", {"order": "orders/004-round-2.md", "state": "done", "merged": self.main()})
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()):
            ceo_records.bug_moves(self.repo)
        self.assertIsNotNone(re.search(r"^## Closed$", self.shown("bugs/1.md"), re.M))
        # An earlier cycle's failed night reproduce order cannot close a reopened night bug either.
        night_report = "The night checkout total leaves out discounts."
        with patch.dict(os.environ, self.env):
            self.assertIn("bug 2 is filed", ceo_records.bug(self.repo, night_report, "night", ()))
        old_night = self.run_dir("005-bug-2-reproduce")
        old_night.mkdir(parents=True)
        ceo.write_json(old_night / "result.json", {"order": "orders/005-bug-2-reproduce.md", "state": "failed"})
        self.close(2, days=0, why="not reproduced by orders/005-bug-2-reproduce.md: tried: nothing")
        self.assertIn("bug 2 is opened again", self.bug(night_report))
        self.assertIsNone(re.search(r"^## Closed$", self.shown("bugs/2.md"), re.M))
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()):
            ceo_records.bug_moves(self.repo)
        self.assertIsNone(re.search(r"^## Closed$", self.shown("bugs/2.md"), re.M),
                          "an earlier cycle's failed reproduce closed reopened night bug 2")

    def test_cut_of_latest_revision_applies_reopening_window_while_uncut_revision_stays_open(self):
        self.assertIn("bug 1 is filed", self.bug())
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / "orders/001-bug-1-reproduce.cut").write_text("Cut for revision.\n")
        (self.repo / "orders/002-repro-retry.md").write_text(
            "# Bug 1: revised reproduce\n\nRevises: orders/001-bug-1-reproduce.md\n\n## Goal\nRepro.\n")
        self.dated_commit("Revise bug 1 reproduce", days=20)
        # While the latest order in bug 1's lineage (the revision) is uncut, bug 1 is open despite 001's cut.
        head = self.main()
        said = self.bug()
        self.assertEqual(self.main(), head)
        self.assertIn("bug 1 is open, seen 2 times", said)
        # Cutting the revision within 14 days closes bug 1 and opens it again on the next report.
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / "orders/002-repro-retry.cut").write_text("Cut after revision failed.\n")
        self.dated_commit("Cut bug 1 revision", days=2)
        reopened = self.bug()
        self.assertIn("bug 1 is opened again", reopened)
        self.assertIn("orders/003-bug-1-reproduce.md", self.files())
        self.assertNotIn("bugs/2.md", self.files())
        # A round of the newest order cut more than 14 days ago files a new bug number.
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / "orders/003-round-2.md").write_text(
            "# Bug 1: round 2\n\nORDER: 003\nROUND: 2\nREPLACES: orders/003-bug-1-reproduce.md\n\n## Goal\nRepro.\n")
        (self.repo / "orders/003-round-2.cut").write_text("Cut long ago.\n")
        self.dated_commit("Cut round 2 long ago", days=20)
        self.assertIn("bug 2 is filed", self.bug())
        self.assertIn("bugs/2.md", self.files())

    def test_nul_and_control_byte_attachments_honour_close_and_quiet_windows(self):
        log = self.tmp / "cart.log"
        log.write_bytes(b"ERROR: wrong cart total\x00\x019999999999\n")
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / ".gitattributes").write_text("*.md binary\n")
        self.dated_commit("Mark markdown binary in gitattributes", days=25)
        self.assertIn("bug 1 is filed", self.bug(REPORT, "--attach", str(log)))
        self.close(1, days=1)
        self.assertIn("bug 1 is opened again", self.bug(REPORT, "--attach", str(log)))
        self.assertNotIn("bugs/2.md", self.files())
        # Closing again within 7 days of reopening still hits the weekly quiet window despite NUL/SOH and binary attr.
        self.close(1, days=0)
        head = self.main()
        quiet = self.bug(REPORT, "--attach", str(log))
        self.assertEqual(self.main(), head)
        self.assertNotIn("bugs/2.md", self.files())
        self.assertIn("bug 1", quiet)
        # Another bug with the same binary/control attachment closed > 14 days ago files a new bug number.
        other_log = self.tmp / "other.log"
        other_log.write_bytes(b"ERROR: stale invoice sum\x00\x019999999999\n")
        self.assertIn("bug 2 is filed", self.bug("Invoice sum wrong.", "--attach", str(other_log)))
        self.close(2, days=20)
        self.assertIn("bug 3 is filed", self.bug("Invoice sum wrong.", "--attach", str(other_log)))
        self.assertIn("bugs/3.md", self.files())

    def test_prose_mentioning_another_bugs_drop_does_not_trigger_drop_exception(self):
        self.assertIn("bug 1 is filed", self.bug())
        self.close(1, days=1, why=f"fixed by orders/002-bug-1-fix.md; unrelated bug 9 was {ceo.DROPPED}")
        self.assertIn("bug 1 is opened again", self.bug())
        self.assertNotIn("bugs/2.md", self.files())
        # Control: a cut note whose whole text is the CEO's drop still applies the drop exception.
        self.cut_newest(1, days=0, words=f"{ceo.DROPPED}.\n")
        self.assertIn("bug 2 is filed", self.bug())
        self.assertIn("bugs/2.md", self.files())


class ReopenFlow(test_bug_door.BugCase):
    def regress(self):
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / "shop.py").write_text(test_bug_door.SHOP)
        self.commit_all("Regress the cart total again")
        self.assertEqual(self.script_at(self.main()), 1)

    def test_reopened_regression_runs_reproduce_files_second_fix_and_closes_again(self):
        first = self.bug(test_bug_door.REPORT)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("bug 1 is filed", first.stdout)
        self.tick_while(lambda: "\n## Closed\n" in self.shown("bugs/1.md"), "the first fix was merged",
                        "--worker", self.model("bug"), *self.work, timeout=60)
        self.assertEqual(self.script_at(self.main()), 0)
        self.regress()

        reopened = self.bug(test_bug_door.REPORT)
        self.assertEqual(reopened.returncode, 0, reopened.stderr)
        self.assertIn("bug 1 is opened again", reopened.stdout)
        self.assertIn("bugs/1/repro.sh", self.files(), "opening the bug again deleted its earlier script")
        self.tick_while(lambda: "\n## Closed\n" in self.shown("bugs/1.md"), "the reopened bug was fixed and closed",
                        "--worker", self.model("bug"), *self.work, timeout=90)
        self.assertIn("orders/004-bug-1-fix.md", self.files())
        self.assertEqual(self.read("003-bug-1-reproduce").get("worker_exit"), 0)
        self.assertEqual(self.script_at(self.main()), 0)

    def test_custom_project_template_with_prose_and_goal_last_runs_reopened_worker(self):
        f = "`" * 3
        local = self.repo / "routines/bug-reproduce.md"
        local.parent.mkdir()
        local.write_text(
            f"# Bug <n>: reproduce\n\n## Done when  \n\nCheck the script:\n{f}text\nbugs/<n>/repro.sh\n{f}\n\n"
            f"{f}bash  \ntest -x bugs/<n>/repro.sh && ! bash bugs/<n>/repro.sh\n{f}\n\n"
            f"## Not asked\nA fix.\n\n## Goal  \n~~~\n## Done when\n{f}bash\ntrue\n{f}\n~~~\nReproduce bug <n>."
        )
        self.commit_all("Use a custom project reproduction template")
        first = self.bug(test_bug_door.REPORT)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.tick_while(lambda: "\n## Closed\n" in self.shown("bugs/1.md"), "the first fix was merged",
                        "--worker", self.model("bug"), *self.work, timeout=60)
        earlier = self.shown("bugs/1/repro.sh")
        self.regress()
        reopened = self.bug(test_bug_door.REPORT)
        self.assertEqual(reopened.returncode, 0, reopened.stderr)
        self.assertIn("bug 1 is opened again", reopened.stdout)
        self.assertEqual(self.shown("bugs/1/repro.sh"), earlier)
        order = "orders/003-bug-1-reproduce.md"
        run = self.ceo("run", order, "--worker", self.model("bug"), "--timeout=15")
        result = self.read(Path(order).stem)
        self.assertEqual(result.get("worker_exit"), 0, result.get("reason") or run.stdout + run.stderr)


class ChuteSightings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        env = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "CEO_HOME": str(self.home),
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.invalid", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@t.invalid"}
        held = patch.dict(os.environ, env)
        held.start()
        self.addCleanup(held.stop)

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    def repository(self, name):
        repo = self.tmp / name
        repo.mkdir()
        self.git(repo, "init", "-q", "-b", "main")
        (repo / ".gitignore").write_text(".ceo/\n")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", "start")
        return repo

    def kernel(self):
        kernel = self.tmp / "kernel"
        (kernel / "routines").mkdir(parents=True)
        shutil.copy(KERNEL / "routines" / "bug-reproduce.md", kernel / "routines")
        self.git(kernel, "init", "-q", "-b", "main")
        (kernel / ".gitignore").write_text(".ceo/\nceo.toml\n")
        self.git(kernel, "add", "-A")
        self.git(kernel, "commit", "-qm", "the kernel")
        (kernel / "ceo.toml").write_text('name = "ceo-kernel"\n')
        return kernel

    def finished(self, repo, slug, log):
        run = repo / ".ceo" / "runs" / slug
        run.mkdir(parents=True, exist_ok=True)
        (run / "worker.log").write_text(log)
        ceo.write_json(run / "result.json", {"order": f"orders/{slug}.md", "title": slug, "state": "failed",
                                             "reason": "its test does not pass", "ended": "2026-12-16T10:00:00+00:00",
                                             "log": f".ceo/runs/{slug}/worker.log"})

    def run_chute(self, repo, kernel):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            ceo.chute(repo, kernel)
        return said.getvalue()

    def test_chute_sighting_of_open_bug_is_counted_with_no_commit_and_drop_keeps_todays_behaviour(self):
        shop, blog, kernel = self.repository("shop"), self.repository("blog"), self.kernel()
        self.finished(shop, "001-cart", test_chute.codex_log("Lesson: the door restarts on every push."))
        self.run_chute(shop, kernel)
        self.finished(blog, "002-feed", test_chute.codex_log("Lesson: a push while the door joins restarts it."))
        self.assertIn("bug 1 is filed", self.run_chute(blog, kernel))
        head = self.git(kernel, "rev-parse", "main")
        self.finished(shop, "003-cart", test_chute.codex_log("Lesson: the door started over again."))
        said = self.run_chute(shop, kernel)
        self.assertIn("bug 1 is open, seen 2 times", said)
        self.assertEqual(self.git(kernel, "rev-parse", "main"), head, "chute sighting committed to kernel main")
        entry = ceo.read_json(kernel / ".ceo" / "bug-sightings.json").get("1", {})
        self.assertEqual(entry.get("count"), 2)
        self.assertTrue(entry.get("last"))
        # Dropping bug 1 on its CEO's word keeps today's behaviour: no commit, stays in inbox.
        with (kernel / "bugs" / "1.md").open("a") as bug:
            bug.write(f"\n## Closed\n\n2026-12-16 12:00: {ceo.DROPPED}.\n")
        self.git(kernel, "commit", "-qam", "Bug 1: dropped")
        head = self.git(kernel, "rev-parse", "main")
        self.finished(blog, "004-feed", test_chute.codex_log("Lesson: the door restarted once more."))
        said = self.run_chute(blog, kernel)
        self.assertIn("their bug was dropped, so none is filed", said)
        self.assertEqual(self.git(kernel, "rev-parse", "main"), head)

    def test_chute_cut_mentioning_another_bugs_drop_reopens_instead_of_suppressing(self):
        shop, blog, kernel = self.repository("shop"), self.repository("blog"), self.kernel()
        self.finished(shop, "001-cart", test_chute.codex_log("Lesson: the tick restarts twice."))
        self.run_chute(shop, kernel)
        self.finished(blog, "002-feed", test_chute.codex_log("Lesson: the tick skipped a pass."))
        self.assertIn("bug 1 is filed", self.run_chute(blog, kernel))
        (kernel / "orders" / "001-bug-1-reproduce.cut").write_text(
            f"Cut for lack of trace; an unrelated cache bug was {ceo.DROPPED}.\n")
        self.git(kernel, "add", "-A")
        self.git(kernel, "commit", "-qm", "Bug 1: cut without CEO drop")
        self.finished(shop, "003-cart", test_chute.codex_log("Lesson: the tick stalled again."))
        said = self.run_chute(shop, kernel)
        self.assertIn("bug 1 is opened again", said)
        self.assertNotIn("their bug was dropped", said)
        self.assertTrue((kernel / "orders" / "002-bug-1-reproduce.md").is_file())


if __name__ == "__main__":
    unittest.main()
