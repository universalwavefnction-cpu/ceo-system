"""The whole suite once per order, at the door: real ticks, workers, reviewers and doors in scratch projects whose
gate.sh is this kernel's own. Only the models are stand-ins, test_door's stub, and its fake gh."""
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
from pathlib import Path

from ceo import bug_order, claim, held, read_json
from test_ceo import order_text
from test_door import KERNEL, DoorCase

# The scratch project's one test: it writes down the folder of each full run, and never sees the door's record.
SEEN = ('import os, unittest\n\nclass Seen(unittest.TestCase):\n    def test_seen(self):\n'
        '        self.assertNotIn("CEO_GATE_RECORD", os.environ)\n'
        '        open({seen!r}, "a").write(os.getcwd() + "\\n")\n')


class Project(DoorCase):
    def setUp(self):
        super().setUp()
        self.env.pop("CEO_GATE_RECORD", None)  # a door running these tests names a record of its own
        self.seen, self.green = self.tmp / "seen", self.repo / ".ceo" / "gate-green"
        shutil.copy(KERNEL / "gate.sh", self.repo)
        (self.repo / "test_seen.py").write_text(SEEN.format(seen=str(self.seen)))
        self.commit_all("gate")

    def lines(self, path):
        return path.read_text().splitlines() if path.exists() else []

    def ordered(self, slug, text, worker="own", until=None):
        """File the order, committed in orders/, and tick until its door merged or parked it, or until() holds."""
        (self.repo / "orders" / f"{slug}.md").write_text(text)
        self.commit_all(f"order {slug} filed")
        result = lambda: read_json(self.run_dir(slug) / "result.json")
        self.tick_while(until or (lambda: {"cleared", "attention"} & set(result())), f"{slug} merged or parked",
                        "--worker", self.model(worker), "--reviewer", self.model("clean"), timeout=300)
        self.wait_for(lambda: not held(self.repo / ".ceo" / "locks" / "door.lock"), "the door ended", 300)
        return result()


class SuiteOnce(Project):
    def test_the_authenticated_gate_runs_after_done_when_skipped_a_test(self):
        ran = self.tmp / "authenticated-test-ran"
        (self.repo / "test_auth.py").write_text(
            "import os, unittest\nfrom pathlib import Path\n"
            "class Auth(unittest.TestCase):\n"
            "    @unittest.skipUnless(os.environ.get('GH_TOKEN'), 'missing synthetic auth marker')\n"
            "    def test_authenticated(self):\n"
            f"        Path({str(ran)!r}).touch()\n")
        slug = "052-authenticated"
        self.reviewed(slug, done_when=f"test -f {slug}.txt && ./gate.sh")
        self.env["GH_TOKEN"] = "synthetic-auth-marker"
        done = self.door()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(self.read(slug).get("cleared"))
        self.assertTrue(ran.exists(), "the authenticated gate reused a run that skipped its test")
        log = (self.run_dir(slug) / "door.log").read_text()
        self.assertIn("OK (skipped=1)", log)
        self.assertNotIn("not run again", log)
        self.assertEqual(len(self.lines(self.green)), 1)

    def test_a_bug_fix_order_runs_the_suite_once_at_the_door(self):
        slug = "050-a-fix"  # not the bug door's name for it: no report of a bug moves with it
        reviewer = self.tmp / "codex"
        reviewer.write_text(f"#!{sys.executable}\n{self.stub.read_text()}")
        reviewer.chmod(0o755)
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write(f'[workers]\nsonnet = {json.dumps(self.model("own"))}\n'
                       f'[reviewers]\nclaude = {json.dumps(shlex.join([str(reviewer), "clean"]))}\n')
        (self.repo / "bugs" / "1").mkdir(parents=True)
        (self.repo / "bugs" / "1" / "repro.sh").write_text(f"test -f {slug}.txt\n")
        self.commit_all("bug 1: a script that fails on main")
        merge = self.main()
        result = self.ordered(slug, bug_order(self.repo, merge, 1, "fix", merge)[1])
        self.assertIn("cleared", result, result)
        self.assertEqual((self.lines(self.seen), len(self.lines(self.green))), ([str(self.repo / ".ceo" / "door")], 1))

    def test_a_done_when_that_calls_the_gate_shares_the_doors_one_run(self):
        slug = "051-gated"
        result = self.ordered(slug, order_text(f"set -e; test -f {slug}.txt; ./gate.sh"))
        self.assertIn("cleared", result, result)
        self.assertEqual(self.lines(self.seen), [str(self.repo / result["worktree"]), str(self.repo / ".ceo" / "door")])
        log = (self.run_dir(slug) / "door.log").read_text()
        self.assertEqual((log.count("door: ./gate.sh on the joined commit"), log.count("not run again")), (1, 1))
        self.assertEqual(len(self.lines(self.green)), 1)


class Record(Project):
    def gate_run(self, record=True):
        env = {**self.env, "CEO_GATE_RECORD": str(self.green)} if record else self.env
        done = subprocess.run(["./gate.sh"], cwd=self.repo, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return "not run again" in done.stdout

    def test_only_a_clean_tree_the_door_saw_pass_passes_at_once(self):
        self.green = self.tmp / "gate-green"
        python = subprocess.run(["python3", "--version"], env=self.env, capture_output=True, text=True).stdout
        key = f"{self.git('rev-parse', 'HEAD^{tree}')} {self.git('hash-object', 'gate.sh')} {python.strip()}"
        skipped = [self.gate_run(), self.gate_run(), self.gate_run(record=False)]
        self.assertEqual((skipped, len(self.lines(self.seen))), ([False, True, False], 2))
        (self.repo / "dirty.txt").write_text("not committed\n")
        self.assertEqual([self.gate_run(), self.gate_run()], [False, False])
        self.assertEqual(self.lines(self.seen), [str(self.repo)] * 4)
        self.assertEqual(self.lines(self.green), [key])

    def test_a_skipped_test_is_not_recorded_until_it_runs(self):
        self.green = self.tmp / "gate-green"
        self.env.pop("GH_TOKEN", None)
        (self.repo / "test_auth.py").write_text(
            "import os, unittest\nclass Auth(unittest.TestCase):\n"
            "    @unittest.skipUnless(os.environ.get('GH_TOKEN'), 'missing synthetic auth marker')\n"
            "    def test_authenticated(self): pass\n")
        self.commit_all("credential-dependent test")
        self.assertEqual([self.gate_run(), self.gate_run()], [False, False])
        self.assertEqual(self.lines(self.green), [])
        self.env["GH_TOKEN"] = "synthetic-auth-marker"
        self.assertEqual([self.gate_run(), self.gate_run()], [False, True])
        self.assertEqual(len(self.lines(self.seen)), 3)
        self.assertEqual(len(self.lines(self.green)), 1)

    def test_a_github_retry_does_not_hide_another_skip_in_its_file(self):
        self.green = self.tmp / "gate-green"
        ran = self.tmp / "github-ran"
        (self.repo / "test_door.py").write_text(
            "import unittest\nfrom pathlib import Path\n"
            "class Other(unittest.TestCase):\n"
            "    @unittest.skip('unavailable fixture')\n"
            "    def test_skipped(self): pass\n"
            "class RealGitHub(unittest.TestCase):\n"
            "    def test_retry(self):\n"
            f"        ran = Path({str(ran)!r})\n"
            "        if not ran.exists():\n"
            "            ran.touch()\n"
            "            self.fail('transient fixture failure')\n")
        fake = self.tmp / "sleep-bin"
        fake.mkdir()
        (fake / "sleep").write_text("#!/bin/sh\nexit 0\n")
        (fake / "sleep").chmod(0o755)
        self.env["PATH"] = str(fake) + ":" + self.env["PATH"]
        self.commit_all("retry with another skipped test")
        self.assertFalse(self.gate_run())
        self.assertTrue(ran.exists())
        self.assertEqual(self.lines(self.green), [])


class HostSuiteLock(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "ceo"
        self.spans = self.tmp / "spans"
        self.ready = self.tmp / "ready"
        self.release = self.tmp / "release"

    def project(self, cls=DoorCase):
        case = cls("setUp")
        case.setUp()
        self.addCleanup(lambda: self.assertTrue(case.doCleanups(), "scratch cleanup failed"))
        self.addCleanup(self.release.touch)
        case.env["CEO_HOME"] = str(self.home)
        return case

    def gate_holding(self, name):
        q = shlex.quote
        return (f"echo {q(name + ' start')} >> {q(str(self.spans))}\n"
                f"touch {q(str(self.ready))}\n"
                f"while [ ! -e {q(str(self.release))} ]; do sleep 0.05; done\n"
                f"echo {q(name + ' end')} >> {q(str(self.spans))}")

    def gate_logging(self, name):
        q = shlex.quote
        return (f"echo {q(name + ' start')} >> {q(str(self.spans))}\n"
                f"echo {q(name + ' end')} >> {q(str(self.spans))}")

    def wait_door_waiting(self, case, proc, before):
        lock = case.repo / ".ceo" / "locks" / "door.lock"
        case.wait_for(
            lambda: proc.poll() is not None or (
                lock.exists() and lock.stat().st_size > 0
                and any(call["args"][:2] == ["pr", "view"] for call in case.calls()[before:])),
            "door reached couple()", 60)

    def test_two_projects_sharing_ceo_home_serialize_their_doors_without_overlapping_gates(self):
        first, second = self.project(), self.project()
        first.gate(self.gate_holding("first"))
        second.gate(self.gate_logging("second"))
        first.reviewed("060-first")
        second.reviewed("061-second")
        one = first.ceo_bg("door")
        first.wait_for(lambda: self.ready.exists() or one.poll() is not None, "first gate held", 60)
        self.assertTrue(self.ready.exists() and one.poll() is None)
        self.assertTrue(held(self.home / "suite.lock"))
        before = len(second.calls())
        two = second.ceo_bg("door")
        self.wait_door_waiting(second, two, before)
        time.sleep(0.4)
        self.assertIsNone(two.poll(), "second door exited while host suite lock was held")
        self.assertEqual(self.spans.read_text().splitlines(), ["first start"])
        self.release.touch()
        out1, err1 = one.communicate(timeout=120)
        out2, err2 = two.communicate(timeout=120)
        self.assertEqual(one.returncode, 0, out1 + err1)
        self.assertEqual(two.returncode, 0, out2 + err2)
        self.assertTrue(first.settled("060-first"))
        self.assertTrue(second.settled("061-second"))
        self.assertEqual(self.spans.read_text().splitlines(),
                         ["first start", "first end", "second start", "second end"])
        self.assertFalse((first.repo / ".ceo" / "suite.lock").exists())
        self.assertFalse((second.repo / ".ceo" / "suite.lock").exists())

    def test_another_projects_night_and_door_sharing_ceo_home_do_not_overlap(self):
        import test_night

        night_case, door_case = self.project(test_night.NightCase), self.project()
        night_case.gate(self.gate_holding("night"))
        night_case.answering()
        date = night_case.night_at(-12)
        door_case.gate(self.gate_logging("door"))
        door_case.reviewed("062-door")
        night = night_case.ceo_bg("night", "--model", night_case.model_for(night_case.tmp / "brief"))
        night_case.wait_for(lambda: self.ready.exists() or night.poll() is not None, "night gate held", 60)
        self.assertTrue(self.ready.exists() and night.poll() is None)
        self.assertTrue(held(self.home / "suite.lock"))
        before = len(door_case.calls())
        door = door_case.ceo_bg("door")
        self.wait_door_waiting(door_case, door, before)
        time.sleep(0.4)
        self.assertIsNone(door.poll(), "door exited while another project's night held the suite lock")
        self.assertEqual(self.spans.read_text().splitlines(), ["night start"])
        self.release.touch()
        out1, err1 = night.communicate(timeout=120)
        out2, err2 = door.communicate(timeout=120)
        self.assertEqual(night.returncode, 0, out1 + err1)
        self.assertEqual(door.returncode, 0, out2 + err2)
        self.assertTrue(door_case.settled("062-door"))
        self.assertEqual(read_json(night_case.repo / ".ceo" / "night" / date / "result.json").get("tests"),
                         {"command": "./gate.sh", "exit": 0})
        self.assertEqual(self.spans.read_text().splitlines(),
                         ["night start", "night end", "door start", "door end"])

    def test_a_door_waiting_on_the_host_suite_lock_stops_cleanly_on_sigterm(self):
        case = self.project()
        case.gate("")
        case.reviewed("063-sigterm")
        lock = claim(self.home / "suite.lock")
        self.assertIsNotNone(lock)
        closed = False

        def unlock():
            nonlocal closed
            if not closed:
                closed = True
                os.close(lock)

        self.addCleanup(unlock)
        before = len(case.calls())
        door = case.ceo_bg("door")
        self.wait_door_waiting(case, door, before)
        time.sleep(0.3)
        self.assertIsNone(door.poll())
        self.assertFalse(case.marks.exists())
        door.send_signal(signal.SIGTERM)
        out, err = door.communicate(timeout=30)
        self.assertEqual(door.returncode, 2, out + err)
        self.assertIn("interrupted by SIGTERM", err)
        self.assertFalse(case.marks.exists())
        self.assertEqual(case.read("063-sigterm").get("door_failures", []), [])
        unlock()
        again = case.door()
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertTrue(case.settled("063-sigterm"))
