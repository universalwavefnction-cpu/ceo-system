"""A checkout that is behind asks origin again when a fetch hangs, so a bug closed since opens again there: its report is
never counted as one more sighting of a bug still open."""
import os
import subprocess
import time
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import ceo_bugs
import ceo_findings
import ceo_records
from ceo_base import DAY, git

import test_door
import test_bug_refile
from test_bug_refile import REPORT


class Sightings(test_door.DoorCase):
    bug, files, shown = test_bug_refile.Refile.bug, test_bug_refile.Refile.files, test_bug_refile.Refile.shown  # borrowed alone: Refile here, as a name or a base, would run its tests again
    cut_newest, dated_commit = test_bug_refile.Refile.cut_newest, test_bug_refile.Refile.dated_commit

    def env_at(self, days):
        when = f"@{int(time.time() - days * DAY)} +0000"
        return {**self.env, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}

    def merge_change(self, branch, message, branch_days, merge_days, edit):
        self.git("pull", "-q", "--ff-only", "origin", "main")
        self.git("checkout", "-qb", branch)
        edit()
        for args in (["add", "-A"], ["commit", "-qm", f"{message} on {branch}"]):
            subprocess.run(["git", *args], cwd=self.repo, env=self.env_at(branch_days), check=True, capture_output=True)
        self.git("checkout", "-q", "main")
        subprocess.run(["git", "merge", "--no-ff", "-qm", message, branch], cwd=self.repo,
                       env=self.env_at(merge_days), check=True, capture_output=True)
        self.git("push", "-q", "origin", "main")
        head = self.main()
        ts = int(self.git("show", "-s", "--format=%ct", head))
        return head, ts

    def test_a_stale_checkout_whose_first_fetch_hangs_opens_a_bug_cut_since_when_origin_answers(self):
        self.assertIn("bug 1 is filed", self.bug())
        stale = self.tmp / "stale"
        self.git("clone", "-q", str(self.origin), str(stale))
        self.cut_newest(1, days=1)
        hung = []

        def first_fetch_hangs(*args, **options):  # origin answers every call but the first fetch of its main
            if args[0] == "fetch" and not hung:
                hung.append(args)
                return subprocess.CompletedProcess(args, 124, "", f"git fetch ran past its {options['timeout']} seconds")
            return git(*args, **options)

        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, self.env))
            for module in (ceo_records, ceo_findings, ceo_bugs):
                stack.enter_context(patch.object(module, "git", first_fetch_hangs))
            said = ceo_records.bug(stale, REPORT, "server", ())
        self.assertEqual(len(hung), 1)
        self.assertIn("bug 1 is opened again", said)
        self.assertIn("orders/002-bug-1-reproduce.md", self.files())
        self.assertFalse((stale / ".ceo" / "bug-sightings.json").exists(), "a reopening was counted as a sighting")

    def test_cut_in_merged_branch_dates_by_merge_reopens_with_pinned_script_and_keeps_quiet_cap(self):
        self.assertIn("bug 1 is filed", self.bug())
        self.git("pull", "-q", "--ff-only", "origin", "main")
        repro = self.repo / "bugs/1/repro.sh"
        repro.parent.mkdir(parents=True)
        repro.write_text("#!/usr/bin/env bash\nexit 1\n")
        repro.chmod(0o755)
        blob_sha = self.git("hash-object", "--", "bugs/1/repro.sh")
        self.dated_commit("Bug 1: repro", days=21)
        merge1, ts1 = self.merge_change("cut-1", "Merge cut 1", 20, 1,
                                        lambda: (self.repo / "orders/001-bug-1-reproduce.cut").write_text("Cut in PR.\n"))
        self.assertEqual(ceo_bugs.added_commit(self.repo, merge1, "orders/001-bug-1-reproduce.cut"), (merge1, ts1))
        self.assertIn("bug 1 is opened again", self.bug())
        self.assertNotIn("bugs/2.md", self.files())
        self.assertIn("orders/002-bug-1-reproduce.md", self.files())
        self.assertIn(blob_sha, self.shown("orders/002-bug-1-reproduce.md"))
        # Cutting the reopened order in another merged branch still hits the 7-day quiet cap instead of filing bug 2.
        merge2, ts2 = self.merge_change("cut-2", "Merge cut 2", 20, 0,
                                        lambda: (self.repo / "orders/002-bug-1-reproduce.cut").write_text("Cut again.\n"))
        self.assertEqual(ceo_bugs.added_commit(self.repo, merge2, "orders/002-bug-1-reproduce.cut"), (merge2, ts2))
        head = self.main()
        quiet = self.bug()
        self.assertEqual(self.main(), head)
        self.assertNotIn("bugs/2.md", self.files())
        self.assertIn("closed after opening again this week", quiet)

    def test_added_commit_dates_merged_headings_root_files_and_skips_unchanged_merges(self):
        self.assertIn("bug 1 is filed", self.bug())
        root = self.git("rev-list", "--max-parents=0", "HEAD")
        root_ts = int(self.git("show", "-s", "--format=%ct", root))
        self.assertEqual(ceo_bugs.added_commit(self.repo, self.main(), "ceo.toml"), (root, root_ts))
        close_merge, close_ts = self.merge_change(
            "close-1", "Merge close 1", 20, 1,
            lambda: (self.repo / "bugs/1.md").write_text(
                (self.repo / "bugs/1.md").read_text() + "\n## Closed\n\n2026-12-01 10:00: fixed.\n"))
        self.assertEqual(ceo_bugs.added_commit(self.repo, close_merge, "bugs/1.md", ceo_bugs.CLOSED_LINE.pattern),
                         (close_merge, close_ts))
        reopen_merge, reopen_ts = self.merge_change(
            "reopen-1", "Merge reopen 1", 10, 1,
            lambda: (self.repo / "bugs/1.md").write_text(
                ceo_bugs.reopen_text((self.repo / "bugs/1.md").read_text(), ceo_records.report("from the owner", REPORT))))
        edit_merge, _ = self.merge_change(
            "note-1", "Merge extra note", 1, 0,
            lambda: (self.repo / "bugs/1.md").write_text((self.repo / "bugs/1.md").read_text() + "\nExtra note.\n"))
        self.assertEqual(ceo_bugs.added_commit(self.repo, edit_merge, "bugs/1.md", ceo_bugs.OPENED_LINE),
                         (reopen_merge, reopen_ts))
        self.assertFalse(ceo_bugs.current_cycle(self.repo, edit_merge, 1, "fix", 2, merge=close_merge))
        self.assertTrue(ceo_bugs.current_cycle(self.repo, edit_merge, 1, "fix", 2, merge=edit_merge))


if __name__ == "__main__":
    unittest.main()
