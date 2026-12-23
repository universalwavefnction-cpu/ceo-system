"""A healthy login is not paid for twice, through real ceo.py tick passes: every probe runs in one private,
empty folder, and a fresh real answer of a run or a review stands in for its command's probe, while a dead
login is noticed as before. test_keep_alive's scratch project, with no origin, so no door starts; each tick
gets a TMPDIR and a TEMP of the test's own, so that no live probe folder is touched: a TMPDIR a probe must not
use makes it fall back on TEMP, never on the machine's own /tmp, whose probe folder another probe may be using."""
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from unittest.mock import patch

import ceo_workspace
from ceo import held
from ceo_agents import login_recovered
from test_keep_alive import API_ERROR, HEALTH, LIMIT, PROBE, KeepAliveCase
from test_tick import TickCase

# For a wait on an agent the tick started: only a guard against a hang, the 600 s TickCase.ceo() gives one ceo.py call.
HANG = 600

# A claude that keeps the folder of each call and what lay in it. A mark beside what it keeps, named for the
# part it plays (probe, wt, review), makes that part, its work done, wait while "hold" lies there or end
# with the api error while "down" does.
CLAUDE = r'''
import json, os, subprocess, sys, time
brief, kept = sys.stdin.buffer.read(), os.environ["FAKE_CLAUDE_KEPT"]
probe = brief == b"Reply with the single word ok.\n"
part = "probe" if probe else os.path.basename(os.path.dirname(os.getcwd()))
slug = os.path.basename(os.getcwd())
with open(kept, "a") as calls:
    calls.write(json.dumps({"cwd": os.getcwd(), "inside": sorted(os.listdir()), "stdin": brief.decode()}) + "\n")
if part == "wt" and os.path.exists(f"{kept}.wt-cannot"):
    print("Cannot pass: the required file is absent")
    sys.exit(0)
if part == "wt":
    with open(slug + ".txt", "a") as work:
        work.write(f"{time.time()}\n")
    subprocess.run(["git", "add", slug + ".txt"], check=True)
    subprocess.run(["git", "commit", "-qm", slug], check=True)
elif part == "review":
    json.dump({"summary": "checked the work", "findings": []}, open("REVIEW.json", "w"))
while os.path.exists(f"{kept}.{part}-hold"):
    time.sleep(0.1)
if os.path.exists(f"{kept}.{part}-down"):
    print(ERROR, flush=True)
    sys.exit(1)
print(json.dumps({"type": "result", "is_error": False, "result": "ok"}))
'''
WORKER, REVIEWER = "claude -p", "claude -p --model sonnet"
WORK = ("--worker", WORKER, "--reviewer", REVIEWER)


def scratch_parent():
    """Keep the entire fixture outside projects. Even an empty /tmp/.git would disqualify TEMP
    and make every forbidden TMPDIR look like a project for the same reason."""
    for candidate in (tempfile.gettempdir(), "/tmp", "/var/tmp"):
        base = Path(candidate).resolve()
        if not base.is_dir() or not os.access(base, os.W_OK | os.X_OK):
            continue
        if not any((at / name).exists() for at in (base, *base.parents) for name in (".git", "CLAUDE.md")):
            return str(base)
    raise RuntimeError("The login tests need a writable temporary directory outside any project")


class LoginAnswers(KeepAliveCase):
    commit_order = TickCase.commit_order  # nothing is pushed: this project has no origin

    def setUp(self):
        with patch.object(tempfile, "tempdir", scratch_parent()):  # only while TickCase makes its scratch project
            super().setUp()
        self.git("remote", "remove", "origin")
        (self.tmp / "agents" / "claude").write_text(f"#!{sys.executable}\nERROR = {API_ERROR!r}\n{CLAUDE}")
        self.env["HOME"] = str(self.tmp / "home")
        self.temp = self.tmp / "temp"
        self.temp.mkdir()
        self.env["TMPDIR"] = self.env["TEMP"] = str(self.temp)
        self.folder = self.temp / f"ceo-probe-{os.getuid()}"
        self.addCleanup(self.let_go)  # runs before the folder goes: no agent held here outlives its test

    def mark(self, part, mood, on=True):
        path = self.kept.with_name(f"{self.kept.name}.{part}-{mood}")
        path.touch() if on else path.unlink()

    def let_go(self):
        for path in self.tmp.glob(f"{self.kept.name}.*-hold"):
            path.unlink()
        self.wait_for(lambda: not any(held(lock) for kind in ("run", "review")
                                      for lock in (self.repo / ".ceo" / "locks").glob(f"*.{kind}")),
                      "every agent ended", timeout=HANG)

    def probes(self):
        return [call for call in self.given() if call["stdin"].encode() == PROBE]

    def kept_in(self, name):
        path = self.repo / ".ceo" / name
        return json.loads(path.read_text()) if path.exists() else {}

    def age(self, *names, by=600):
        """by seconds on for each time the named records keep: a probe's [when, why], or an answer's time."""
        for name in names:
            aged = {model: [last[0] - by, last[1]] if isinstance(last, list) else last - by
                    for model, last in self.kept_in(name).items()}
            if aged:
                (self.repo / ".ceo" / name).write_text(json.dumps(aged))

    def wait_run(self, slug, check):
        self.wait_for(lambda: self.ended(slug, "run", check), f"the run of {slug} ended", timeout=HANG)
        return self.read(slug)

    def wait_review(self, slug, check):
        self.wait_for(lambda: self.ended(slug, "review", check), f"the review of {slug} ended", timeout=HANG)
        return self.read(slug, "review.json")

    def built(self, slug, *work):
        self.file(slug, f"test -f {slug}.txt")
        self.assertIn(f"ceo: started the run of orders/{slug}.md\n", self.tick(*(work or WORK)))
        return self.wait_run(slug, lambda found: found["state"] == "done")

    def written_no_later(self, slug, record):
        answered = (self.repo / ".ceo" / "answered.json").stat().st_mtime_ns
        self.assertLessEqual(answered, (self.run_dir(slug) / record).stat().st_mtime_ns,
                             f"the answer was kept only after {record}")

    def test_every_probe_of_every_project_runs_in_one_private_folder_emptied_first(self):
        self.tick(*WORK)
        self.assertEqual(self.probes()[0]["cwd"], str(self.folder))
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "stays").write_text("not the probe's to remove\n")
        (self.folder / "left").write_text("left between two probes\n")
        (self.folder / ".hidden").mkdir()
        (self.folder / ".hidden" / "deeper").write_text("left too\n")
        (self.folder / "link").symlink_to(outside)
        self.folder.chmod(0o755)
        self.age("login.json")
        self.tick(*WORK)
        beta = self.tmp / "beta"  # a second project of the same user
        (beta / "orders").mkdir(parents=True)
        (beta / ".gitignore").write_text(".ceo/\n")
        (beta / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nnight = ""\ncleaner = ""\n')
        for step in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "a project"]):
            subprocess.run(["git", *step], cwd=beta, env=self.env, check=True, capture_output=True)
        self.repo = beta
        self.tick(*WORK)
        self.assertEqual([(call["cwd"], call["inside"]) for call in self.probes()], [(str(self.folder), [])] * 3)
        self.assertEqual(stat.S_IMODE(self.folder.lstat().st_mode), 0o700)
        self.assertEqual((outside / "stays").read_text(), "not the probe's to remove\n")

    def test_a_link_or_a_file_in_the_folders_place_is_left_alone_and_the_probe_gets_a_new_folder(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "stays").write_text("another's\n")
        for what, plant in (("a link", lambda: self.folder.symlink_to(outside)),
                            ("a file", lambda: self.folder.write_text("another's\n"))):
            with self.subTest(what):
                plant()
                self.tick(*WORK)
                call = self.probes()[-1]
                away = self.temp / os.path.basename(call["cwd"])
                self.assertEqual((call["cwd"], call["inside"]), (str(away), []))
                self.assertNotEqual(away, self.folder)
                self.assertFalse(away.exists(), "the new folder stayed")
                self.assertEqual((self.folder / "stays" if what == "a link" else self.folder).read_text(), "another's\n")
                self.assertEqual(self.folder.is_symlink(), what == "a link")
                self.assertRegex(self.health()[0], HEALTH + "login ok, 0 retries today$")
                self.folder.unlink()
                self.age("login.json")
        self.assertEqual(len(self.probes()), 2)
        self.assertEqual(os.listdir(outside), ["stays"])

    def test_a_fresh_real_answer_stands_in_for_the_probe_of_its_own_command_only(self):
        self.built("090-answers")
        self.assertEqual(list(self.kept_in("answered.json")), [WORKER])
        self.written_no_later("090-answers", "result.json")
        self.age("login.json")  # the worker's probe is ten minutes old, its real answer seconds
        said = self.tick(*WORK)
        self.assertEqual(said, "ceo: started the review of orders/090-answers.md\n")
        # No second probe of the worker; the reviewer is another command of its program, probed for itself.
        self.assertEqual(len(self.probes()), 2)
        self.assertEqual(sorted(self.kept_in("login.json")), [REVIEWER])
        self.wait_review("090-answers", lambda found: found["verdict"] == "survives")
        self.assertEqual(sorted(self.kept_in("answered.json")), [WORKER, REVIEWER])
        self.written_no_later("090-answers", "review.json")
        self.age("login.json", "answered.json")  # an answer ten minutes old stands in no more
        self.assertEqual(self.tick(*WORK), "")
        self.assertEqual(len(self.probes()), 3)
        self.assertEqual(list(self.kept_in("login.json")), [WORKER])

    def test_a_run_or_review_that_met_an_api_error_or_its_clock_records_no_answer(self):
        cut = (*WORK, "--timeout", "20")
        self.file("091-error", "test -f never")
        self.mark("wt", "down")  # its work is committed, then the api error
        self.tick(*WORK)
        self.assertEqual(self.wait_run("091-error", bool)["state"], "retry")
        self.assertEqual(self.kept_in("answered.json"), {})
        self.mark("wt", "down", False)
        self.mark("wt", "hold")  # made again: its work is committed, then it runs past its clock
        self.tick(*cut)
        result = self.wait_run("091-error", lambda found: found["state"] != "retry")
        self.assertEqual((result["worker_exit"], result["state"]), (None, "blocked"))
        self.assertNotEqual(result["head"], self.git("rev-parse", "HEAD"), "the cut worker had left no work")
        self.assertEqual(self.kept_in("answered.json"), {})
        self.mark("wt", "hold", False)
        self.built("092-built")
        self.mark("review", "down")  # REVIEW.json is written, then the api error
        self.tick(*WORK)
        self.wait_review("092-built", lambda found: found["verdict"] == "retry")
        self.mark("review", "down", False)
        self.mark("review", "hold")  # REVIEW.json is written, then it runs past its clock
        self.tick(*cut)
        review = self.wait_review("092-built", lambda found: found["verdict"] != "retry")
        self.assertEqual((review["reviewer_exit"], review["verdict"]), (None, "blocked"))
        self.assertEqual(list(self.kept_in("answered.json")), [WORKER])

    def test_a_fresh_failure_holds_whatever_answered_and_no_answer_touches_it(self):
        self.mark("wt", "hold")
        self.file("093-slow", "test -f 093-slow.txt")
        self.tick(*WORK)
        self.wait_for(lambda: len(self.given()) == 2, "its worker started", timeout=HANG)
        self.mark("probe", "down")  # the login dies while that worker still works
        self.age("login.json")
        self.assertIn(f"Login spent, so nothing new starts with {WORKER}: {LIMIT}.", self.tick(*WORK))
        failure = (self.repo / ".ceo" / "login.json").read_bytes()
        self.mark("wt", "hold", False)
        self.wait_run("093-slow", lambda found: found["state"] == "done")
        self.assertEqual(list(self.kept_in("answered.json")), [WORKER])
        self.assertEqual((self.repo / ".ceo" / "login.json").read_bytes(), failure)
        self.file("094-waits")
        calls = len(self.given())
        self.assertEqual(self.tick(*WORK), "")
        self.assertEqual(len(self.given()), calls, "something started, or was probed, under a fresh failure")
        self.assertFalse(self.run_dir("094-waits").exists())
        self.assertRegex(self.health()[0], HEALTH + re.escape(f"Login spent: {LIMIT}, 0 retries today") + "$")

    def test_a_queued_run_is_probed_whatever_answered_so_a_dead_login_holds_it(self):
        work = ("--worker", WORKER, "--reviewer", WORKER)
        self.built("090-seed", *work)
        self.tick(*work)
        self.wait_review("090-seed", lambda found: found["verdict"] == "survives")
        self.file("091-queued", "test -f never")
        self.age("login.json")  # its probe is due; both answers are seconds old
        self.mark("probe", "down")
        said = self.tick(*work)
        self.assertIn(f"Login spent, so nothing new starts with {WORKER}: {LIMIT}.", said)
        self.assertNotIn("started the run", said)
        self.assertFalse(self.run_dir("091-queued").exists())
        self.assertRegex(self.health()[0], HEALTH + re.escape(f"Login spent: {LIMIT}, 0 retries today") + "$")

    def test_a_dead_login_is_reported_at_once_and_when_its_last_answer_is_ten_minutes_old(self):
        said = f"ceo: Login spent, so nothing new starts with {WORKER}: {LIMIT}."
        self.mark("probe", "down")
        self.assertEqual(self.tick(*WORK).splitlines(), [said])
        self.mark("probe", "down", False)
        self.age("login.json")
        self.built("095-dies")
        self.age("login.json", "answered.json")
        self.mark("probe", "down")
        self.assertEqual(self.tick(*WORK).splitlines(), [said])
        self.assertEqual(len(self.probes()), 3)
        self.assertRegex(self.health()[0], HEALTH + re.escape(f"Login spent: {LIMIT}, 0 retries today") + "$")

    def test_a_pass_that_starts_no_agent_probes_whatever_answered(self):
        work = ("--worker", WORKER, "--reviewer", WORKER)
        self.built("098-idle", *work)
        self.tick(*work)
        self.wait_review("098-idle", lambda found: found["verdict"] == "survives")
        self.assertEqual(self.tick(*work), "")  # its probe is fresh: an idle pass makes no other
        self.assertEqual(len(self.probes()), 1)
        self.age("login.json")  # the probe is due, as on a kernel that keeps no answers; the review's is fresh
        self.mark("probe", "down")
        self.assertEqual(self.tick(*work).splitlines(),
                         [f"ceo: Login spent, so nothing new starts with {WORKER}: {LIMIT}."])
        self.assertEqual(len(self.probes()), 2)

    def test_a_tmpdir_in_the_project_home_or_ceo_home_never_holds_a_probes_folder(self):
        home, other, notes = Path(self.env["HOME"]), self.tmp / "other-project", self.tmp / "notes"
        for project in (other, notes):  # a different project: its repository, and a folder with only its CLAUDE.md
            project.mkdir()
            (project / "CLAUDE.md").write_text("Instructions of a different project\n")
        subprocess.run(["git", "init", "-q", str(other)], env=self.env, check=True)
        marked = self.tmp / "marked"
        (marked / ".git").mkdir(parents=True)  # an empty marker alone, as on the affected host
        for count, own in enumerate((self.repo, home, Path(self.env["CEO_HOME"]), other, notes, marked), 1):
            with self.subTest(own.name):
                inside = own / "its-temp"
                inside.mkdir(parents=True)
                self.env["TMPDIR"] = str(inside)
                self.tick(*WORK)
                probes = self.probes()
                self.assertEqual(len(probes), count)
                self.assertEqual(probes[-1]["cwd"], str(self.folder))  # in TEMP's, not the machine's /tmp
                self.assertEqual(os.listdir(inside), [])
                inside.rmdir()  # the project's own would be uncommitted work
                self.age("login.json")

    def test_a_worker_that_only_says_cannot_pass_records_no_answer(self):
        with (self.repo / "ceo.toml").open("a") as config:
            config.write('ceo = ""\n')
        self.mark("wt", "cannot")
        self.file("099-cannot", "test -f never")
        self.tick(*WORK)
        result = self.wait_run("099-cannot", bool)
        self.assertEqual((result["state"], result["worker_exit"]), ("failed", 0))
        self.assertIn("the required file is absent", result["reason"])
        self.assertEqual(self.kept_in("answered.json"), {})

    def test_a_blocked_review_is_made_again_once_its_command_answers_after_the_failure(self):
        work = ("--worker", WORKER, "--reviewer", WORKER)  # one command builds and judges
        self.built("096-blocked", *work)
        self.mark("review", "down")
        for attempt in range(1, 5):
            self.assertIn("ceo: started the review of orders/096-blocked.md\n", self.tick(*work))
            last = ("retry", attempt) if attempt < 4 else ("blocked", 3)
            self.wait_review("096-blocked", lambda found: (found["verdict"], len(found["retries"])) == last)
        self.mark("review", "down", False)
        self.age("login.json", "answered.json", by=60)  # both still fresh, and clearly before the failure
        self.assertEqual(self.tick(*work), "", "an answer kept before the failure released the review")
        blocked = self.read("096-blocked", "review.json")
        self.assertEqual(blocked["verdict"], "blocked")
        self.assertRegex(blocked["ended"], r"T\d\d:\d\d:\d\d\.\d{6}\+00:00$", "an answer in its last second cannot count")
        self.built("097-answers", *work)  # the same command answers after it
        said = self.tick(*work)
        self.assertIn("ceo: started the review of orders/096-blocked.md\n", said)
        for slug in ("096-blocked", "097-answers"):
            self.wait_review(slug, lambda found: found["verdict"] == "survives")
        self.assertEqual(len(self.probes()), 1, "the real answers did not keep the probe skipped")


class Records(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name)
        (self.repo / ".ceo").mkdir()

    def test_two_answers_kept_at_once_are_both_kept(self):
        reading, other_done, write = Event(), Event(), ceo_workspace.write_json

        def slow(path, data):  # the first writer has read; hold it while the second tries to pass it
            if list(data) == [WORKER]:
                reading.set()
                other_done.wait(1)
            write(path, data)

        def second():
            ceo_workspace.keep_answer(self.repo, REVIEWER)
            other_done.set()

        with patch.object(ceo_workspace, "write_json", side_effect=slow), ThreadPoolExecutor(2) as pool:
            first = pool.submit(ceo_workspace.keep_answer, self.repo, WORKER)
            self.assertTrue(reading.wait(10))
            for one in (first, pool.submit(second)):
                one.result(timeout=10)
        self.assertEqual(sorted(json.loads((self.repo / ".ceo" / "answered.json").read_text())), [WORKER, REVIEWER])

    def test_an_answer_is_kept_as_of_when_it_came_not_when_the_lock_let_it_write(self):
        second, waiting, passed = 1_800_000_000, Event(), Event()
        flock, at = ceo_workspace.fcntl.flock, [second + 0.1]

        def wait_for_the_lock(turn, flags):  # the lock is held by another writer; the clock moves on meanwhile
            waiting.set()
            self.assertTrue(passed.wait(10))
            return flock(turn, flags)

        (self.repo / ".ceo" / "login.json").write_text(json.dumps({WORKER: [second - 1, ""]}))
        with patch("time.time", side_effect=lambda: at[0]), ThreadPoolExecutor(1) as pool, \
                patch.object(ceo_workspace.fcntl, "flock", side_effect=wait_for_the_lock):
            kept = pool.submit(ceo_workspace.keep_answer, self.repo, WORKER)
            self.assertTrue(waiting.wait(10))
            at[0] = second + 2.0
            passed.set()
            kept.result(timeout=10)
            self.assertEqual(json.loads((self.repo / ".ceo" / "answered.json").read_text()), {WORKER: second + 0.1})
            failed = datetime.fromtimestamp(second + 0.9, timezone.utc).isoformat()
            self.assertFalse(login_recovered(self.repo, WORKER, failed), "an answer from before the failure counted")

    def test_an_answer_counts_only_when_surely_after_the_failure(self):
        second = 1_800_000_000
        to_the_second, to_the_microsecond = "2027-01-15T08:00:00+00:00", "2027-01-15T08:00:00.500000+00:00"
        for since, answered, recovered in ((to_the_second, second + 0.1, False), (to_the_second, second + 0.99, False),
                                           (to_the_second, second + 1.0, True), (to_the_microsecond, second + 0.4, False),
                                           (to_the_microsecond, second + 0.6, True)):
            with self.subTest(since=since, answered=answered):
                (self.repo / ".ceo" / "login.json").write_text(json.dumps({WORKER: [second - 1, ""]}))
                (self.repo / ".ceo" / "answered.json").write_text(json.dumps({WORKER: answered}))
                with patch("time.time", return_value=second + 2.0):  # both records are fresh
                    self.assertIs(login_recovered(self.repo, WORKER, since), recovered)


if __name__ == "__main__":
    unittest.main()
