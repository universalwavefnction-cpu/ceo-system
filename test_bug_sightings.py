"""Every sighting of an open bug counts in every checkout of its project: those one checkout made before the project
had an origin, or while origin was out of reach, reach origin with its next sighting there, none of them twice."""
import json
import os
import subprocess
import sys
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import ceo_bugs
import ceo_findings
import ceo_records
from ceo_base import git

import test_door
import test_tick
import test_bug_refile
from test_bug_refile import REPORT


class Sightings(test_door.DoorCase):
    bug, files = test_bug_refile.Refile.bug, test_bug_refile.Refile.files  # borrowed alone: Refile here, as a name or a base, would run its tests again
    close, cut_newest, dated_commit = test_bug_refile.Refile.close, test_bug_refile.Refile.cut_newest, test_bug_refile.Refile.dated_commit

    def elsewhere(self, folder, words=REPORT):
        """What `ceo.py bug --from server` says in a clone of origin at folder, made on first use; main untouched."""
        if not folder.exists():
            self.git("clone", "-q", str(self.origin), str(folder))
        head = self.main()
        done = subprocess.run([sys.executable, str(test_tick.CEO), "bug", "--from", "server", words], cwd=folder,
                              env=self.env, capture_output=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.main(), head, "a sighting of an open bug changed main")
        return done.stdout

    def refs(self):
        return subprocess.run(["git", "--git-dir", str(self.origin), "for-each-ref", "--format=%(refname)",
                               "refs/ceo/sightings/1/"], capture_output=True, encoding="utf-8", env=self.env).stdout.split()

    def test_sightings_made_before_the_project_had_an_origin_count_in_a_second_checkout(self):
        self.git("remote", "remove", "origin")
        self.assertIn("bug 1 is filed", self.bug())
        self.assertIn("bug 1 is open, seen 2 times", self.bug())
        self.git("remote", "add", "origin", str(self.origin))
        self.git("push", "-q", "-u", "origin", "main")
        self.assertIn("bug 1 is open, seen 3 times", self.bug())
        self.assertEqual(len(self.refs()), 2, "both sightings of this checkout are on origin, once each")
        self.assertIn("bug 1 is open, seen 4 times", self.elsewhere(self.tmp / "server"))
        self.assertIn("bug 1 is open, seen 5 times", self.bug())
        self.assertEqual(len(self.refs()), 4)

    def test_sightings_made_while_origin_was_out_of_reach_count_once_it_is_back(self):
        self.assertIn("bug 1 is filed", self.bug())
        away = self.tmp / "origin-away"
        self.origin.rename(away)
        try:
            self.assertIn("bug 1 is open, seen 2 times", self.bug())
            self.assertIn("bug 1 is open, seen 3 times", self.bug())
        finally:
            away.rename(self.origin)
        self.assertEqual(self.refs(), [], "nothing reached origin while it was away")
        self.assertIn("bug 1 is open, seen 4 times", self.bug())
        self.assertEqual(len(self.refs()), 3)
        self.assertIn("bug 1 is open, seen 5 times", self.elsewhere(self.tmp / "second"))
        self.assertIn("bug 1 is open, seen 6 times", self.elsewhere(self.tmp / "second"))
        kept = json.loads((self.repo / ".ceo" / "bug-sightings.json").read_text())["1"]
        self.assertEqual((kept["extra"], kept["pushed"]), (3, 3), kept)

    def test_a_sighting_in_another_checkout_is_kept_while_origin_is_away_and_a_new_report_there_is_refused(self):
        self.assertIn("bug 1 is filed", self.bug())
        second, away, head = self.tmp / "second", self.tmp / "origin-away", self.main()
        self.git("clone", "-q", str(self.origin), str(second))
        self.origin.rename(away)
        try:
            self.assertIn("bug 1 is open, seen 2 times", self.elsewhere(second))
            new = subprocess.run([sys.executable, str(test_tick.CEO), "bug", "--from", "server", "The login page is blank."],
                                 cwd=second, env=self.env, capture_output=True, encoding="utf-8", timeout=120)
        finally:
            away.rename(self.origin)
        self.assertNotEqual(new.returncode, 0, new.stdout)
        self.assertIn("the bug is not saved", new.stderr)
        self.assertEqual((self.main(), self.refs()), (head, []), "nothing reached origin while it was away")
        self.assertNotIn("bugs/2.md", self.files())
        self.assertIn("bug 1 is open, seen 3 times", self.elsewhere(second))
        self.assertIn("bug 1 is open, seen 4 times", self.bug())
        self.assertEqual(len(self.refs()), 3)
        kept = json.loads((second / ".ceo" / "bug-sightings.json").read_text())
        self.assertEqual((sorted(kept), kept["1"]["extra"], kept["1"]["pushed"]), (["1"], 2, 2), kept)

    def test_a_sighting_is_saved_before_origin_is_asked_to_keep_it(self):
        self.assertIn("bug 1 is filed", self.bug())
        counts, asked = self.repo / ".ceo" / "bug-sightings.json", []

        def hung_push(*args, **options):  # origin's main answers; the push of the sighting never does
            if args[0] == "push" and any(ceo_bugs.SIGHTINGS in one for one in args):
                asked.append(json.loads(counts.read_text())["1"] if counts.exists() else None)
                return subprocess.CompletedProcess(args, 124, "", f"git {args[0]} ran past its {options['timeout']} seconds")
            return git(*args, **options)

        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, self.env))
            for module in (ceo_records, ceo_findings, ceo_bugs):
                stack.enter_context(patch.object(module, "git", hung_push))
            said = ceo_records.bug(self.repo, REPORT, "owner", ())
        self.assertIn("bug 1 is open, seen 2 times", said)
        self.assertEqual(len(asked), 1, "origin was asked to keep the sighting once")
        self.assertEqual((asked[0] or {}).get("count"), 2, "the sighting was not saved before origin was asked")
        self.assertEqual(self.refs(), [])
        self.assertIn("bug 1 is open, seen 3 times", self.bug())
        self.assertEqual(len(self.refs()), 2, "the sighting origin never kept goes with the next one")

    def test_sightings_known_before_an_outage_stay_in_each_count_made_during_it(self):
        other, away = self.tmp / "second", self.tmp / "origin-away"
        self.assertIn("bug 1 is filed", self.bug())
        self.assertIn("seen 2 times", self.elsewhere(other))
        self.assertIn("seen 3 times", self.elsewhere(other))
        self.assertIn("seen 4 times", self.bug())
        self.origin.rename(away)
        try:
            self.assertIn("bug 1 is open, seen 5 times", self.bug())
            self.assertIn("bug 1 is open, seen 6 times", self.bug())
        finally:
            away.rename(self.origin)
        self.assertIn("bug 1 is open, seen 7 times", self.bug())
        self.assertEqual(len(self.refs()), 6, "each sighting is on origin once")
        self.assertIn("bug 1 is open, seen 8 times", self.elsewhere(other))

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

    def test_offline_sightings_after_a_reopening_keep_every_sighting_known_and_reach_origin_once(self):
        other, away = self.tmp / "second", self.tmp / "origin-away"
        self.assertIn("bug 1 is filed", self.bug())
        self.assertIn("seen 2 times", self.elsewhere(other))
        self.assertIn("seen 3 times", self.elsewhere(other))
        self.assertIn("seen 4 times", self.bug())
        self.close(1, days=1)
        self.assertIn("bug 1 is opened again", self.bug())
        self.origin.rename(away)
        try:
            self.assertIn("bug 1 is open, seen 6 times", self.bug())
            self.assertIn("bug 1 is open, seen 7 times", self.bug())
        finally:
            away.rename(self.origin)
        self.assertIn("bug 1 is open, seen 8 times", self.bug())
        self.assertEqual(len(self.refs()), 6, "each sighting is on origin once, the reopening report none")
        self.assertIn("bug 1 is open, seen 9 times", self.elsewhere(other))


if __name__ == "__main__":
    unittest.main()
