"""A review copy that cannot be removed, since a writer its reviewer started still writes there, is set aside (order 506)."""
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

import ceo
from ceo_workspace import DAY, discard
from test_tick import TickCase

# Writes files into the folder it starts in, as a test worker a reviewer started does, while its leash file exists and
# for at most 150 s: it detaches from the reviewer on purpose, and never outlives its test.
WRITER = ("import os, sys, time\nleash, end, i = sys.argv[1], time.monotonic() + 150, 0\n"
          "while os.path.exists(leash) and time.monotonic() < end:\n    try:\n"
          "        open('written-%d' % (i % 500), 'w').close()\n    except OSError:\n        pass\n    i += 1\n")
# A reviewer that starts that writer in a session of its own, as an agent CLI starts each shell command, and ends with
# the writer still at work: having answered, on an api error, or silent past its first minute. "fresh" answers with no
# finding only in a copy no writer touched, else with one that counts.
REVIEWER = ("import json, os, subprocess, sys, time\nhow, leash, mark = sys.argv[1:4]\nsys.stdin.buffer.read()\n"
            "if how == 'fresh':\n"
            "    stale = [{'claim': 'the copy holds a leftover writer', 'command': 'false'}]\n"
            "    found = stale if any(name.startswith('written-') for name in os.listdir('.')) else []\n"
            "    json.dump({'summary': 'looked at its copy', 'findings': found}, open('REVIEW.json', 'w'))\n"
            "    sys.exit(0)\n"
            "writer = subprocess.Popen([sys.executable, '-c', " + repr(WRITER) + ", leash], start_new_session=True,\n"
            "                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
            "open(mark, 'w').write(str(writer.pid))\n"
            "while not os.path.exists('written-0'):\n    time.sleep(0.01)\n"
            "if how == 'answers':\n"
            "    json.dump({'summary': 'checked the work', 'findings': []}, open('REVIEW.json', 'w'))\n"
            "elif how == 'capacity':\n"
            "    print(json.dumps({'type': 'result', 'terminal_reason': 'api_error', 'result': 'model at capacity'}), flush=True)\n"
            "else:  # silent past its first minute\n"
            "    end = time.monotonic() + 61\n"
            "    while time.monotonic() < end and os.path.exists(leash):\n        time.sleep(0.1)\n"
            "sys.exit(1)\n")


def running(pid, leash):
    """Whether pid still runs as this test's writer: its command line names the test's own leash."""
    shown = subprocess.run(["ps", "-ww", "-o", "stat=,command=", "-p", str(pid)], capture_output=True, text=True).stdout
    return str(leash) in shown and not shown.strip().startswith("Z")


class Aside(TickCase):
    def reviewer(self, how):
        """The reviewer's command, its writer's leash and pid file. The test's cleanup lets the writer go, kills it if
        it still runs, waits, and fails unless it is gone."""
        script, leash, mark = self.tmp / "reviewer.py", self.tmp / f"leash-{how}", self.tmp / f"writer-{how}"
        script.write_text(REVIEWER)
        leash.touch()

        def let_go():
            leash.unlink(missing_ok=True)  # the writer stops at its next write
            pid = int(mark.read_text()) if mark.exists() else None
            for kill in (False, True):
                if pid and kill and running(pid, leash):
                    os.kill(pid, signal.SIGKILL)
                end = time.monotonic() + 10
                while pid and running(pid, leash) and time.monotonic() < end:
                    time.sleep(0.05)
            self.assertFalse(pid and running(pid, leash), f"the writer {pid} outlived its test")
        self.addCleanup(let_go)
        return shlex.join([sys.executable, str(script), how, str(leash), str(mark)]), leash, mark

    def built(self, slug):
        self.commit_order(f"{slug}.md")
        done = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("build"))
        self.assertEqual(done.returncode, 0, done.stderr)

    def again(self, slug):
        """The review a tick makes again, with a reviewer that fails a copy a writer touched, once it ended."""
        self.assertIn(f"ceo: started the review of orders/{slug}.md", self.tick("--reviewer", self.reviewer("fresh")[0]))
        self.wait_for(lambda: self.read(slug, "review.json")["verdict"] != "retry"
                      and not ceo.held(self.repo / ".ceo" / "locks" / f"{slug}.review"), "the review made again ended")
        return self.read(slug, "review.json")

    def set_aside(self, slug, leash, mark):
        """The copy is out of its place. On Linux its writer ended with the review, so it is gone (bug 177); elsewhere it
        is one set-aside folder that the writer, still at work, writes into."""
        folder = self.repo / ".ceo" / "review"
        self.assertFalse((folder / slug).exists(), "the reviewer's copy is still in its place")
        found = sorted(folder.glob(f".{slug}.aside-*"))
        if sys.platform == "linux":
            self.assertFalse(running(int(mark.read_text()), leash), "the writer outlived its review")
            self.assertEqual(found, [])
            return
        self.assertEqual(len(found), 1, sorted(one.name for one in folder.iterdir()))
        self.assertTrue(running(int(mark.read_text()), leash), "no writer outlived its reviewer")
        self.wait_for(lambda: any(found[0].glob("written-*")), "the writer writes into the set-aside copy")

    def test_a_reviewer_that_answered_with_a_writer_left_in_its_copy_gets_its_verdict(self):
        slug = "001-answered"
        self.built(slug)
        command, leash, mark = self.reviewer("answers")
        done = self.ceo("review", f"orders/{slug}.md", "--reviewer", command)
        review = self.read(slug, "review.json")
        self.assertEqual((review["verdict"], review["reason"], done.returncode), ("survives", "", 0), done.stderr[-3000:])
        self.set_aside(slug, leash, mark)

    def test_a_reviewer_stopped_by_an_api_error_with_a_writer_left_in_its_copy_is_retried_in_a_fresh_copy(self):
        slug = "002-capacity"
        self.built(slug)
        command, leash, mark = self.reviewer("capacity")
        self.ceo("review", f"orders/{slug}.md", "--reviewer", command)
        review = self.read(slug, "review.json")
        self.assertEqual((review["verdict"], len(review["retries"])), ("retry", 1), review["reason"])
        again = self.again(slug)
        self.assertEqual((again["verdict"], again["reason"], again["retries"]), ("survives", "", review["retries"]),
                         again["summary"])
        self.set_aside(slug, leash, mark)

    def test_a_reviewer_silent_past_its_first_minute_with_a_writer_left_in_its_copy_is_made_again(self):
        slug = "003-silent"
        self.built(slug)
        command, leash, mark = self.reviewer("silent")
        self.ceo("review", f"orders/{slug}.md", "--reviewer", command)
        review = self.read(slug, "review.json")
        self.assertEqual((review["verdict"], len(review["retries"])), ("retry", 1))  # capped as an api error is
        self.assertIn(ceo.UNREADABLE_REVIEW, review["reason"])
        again = self.again(slug)
        self.assertEqual((again["verdict"], again["reason"]), ("survives", ""), again["summary"])
        self.set_aside(slug, leash, mark)


class Discard(unittest.TestCase):
    """discard() never raises, and clears only hidden .<name>.aside-<ns> folders a day old (order 506 round 2)."""
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_an_unreadable_folder_raises_nothing(self):
        ancestor = self.root / ".ceo"
        (ancestor / "review" / "copy").mkdir(parents=True)
        ancestor.chmod(0)
        self.addCleanup(ancestor.chmod, 0o700)
        discard(ancestor / "review" / "copy")

    def test_what_cannot_be_removed_is_set_aside(self):
        held = self.root / "copy" / "held"
        held.mkdir(parents=True)
        (held / "kept").touch()
        held.chmod(0o500)  # nothing in it can be unlinked, as nothing stays gone while a writer writes
        self.addCleanup(lambda: [one.chmod(0o700) for one in self.root.glob("*/held")])
        discard(self.root / "copy")
        self.assertEqual([one.name.rsplit("-", 1)[0] for one in self.root.iterdir()], [".copy.aside"])

    def test_only_a_day_old_timestamp_after_aside_is_cleared(self):
        old = time.time_ns() - 2 * DAY * 10**9
        kept = [self.root / f".copy.aside-archive-{old}", self.root / f".copy.aside-{time.time_ns()}"]
        gone = self.root / f".copy.aside-{old}"
        for folder in (*kept, gone):
            folder.mkdir()
        discard(self.root / "copy")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), sorted(p.name for p in kept))

    def test_a_folder_one_nanosecond_short_of_a_day_is_kept(self):
        now = 1_800_000_000_000_000_180  # a float of now in seconds rounds this cutoff past the stamp (round 3)
        young = self.root / f".copy.aside-{now - DAY * 10**9 + 1}"
        young.mkdir()
        with unittest.mock.patch("ceo_workspace.time.time_ns", return_value=now), \
                unittest.mock.patch("ceo_workspace.time.time", return_value=now / 10**9):
            discard(self.root / "copy")
        self.assertTrue(young.is_dir())


if __name__ == "__main__":
    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Aside))
    sys.exit(not (result.wasSuccessful() and result.testsRun == 3 and not result.skipped))
