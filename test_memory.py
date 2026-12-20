"""One machine's memory shares and pressure: scratch homes, fake readings, real inherited flocks."""
import contextlib
import io
import os
import signal
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import ceo
from test_ceo import alive, kernel_patch, order_text
from test_tick import TickCase


class Memory(TickCase):
    def setUp(self):
        super().setUp()
        self.patch(mock.patch.dict(os.environ, self.env))
        self.ram = self.patch(kernel_patch("free_ram", return_value=64 * ceo.GB))
        self.pressure = self.patch(kernel_patch("pressure", return_value=""))
        self.loadavg = self.patch(mock.patch.object(os, "getloadavg", return_value=(0.0, 0.0, 0.0)))
        self.sysconf = self.patch(mock.patch.object(os, "sysconf", side_effect={
            "SC_PHYS_PAGES": 4_000_000, "SC_PAGE_SIZE": 4096}.__getitem__))
        self.patch(kernel_patch("healthy", return_value=True))
        self.home = Path(self.env["CEO_HOME"])
        self.home.mkdir()
        self.budget(3)
        (self.repo / ".ceo").mkdir()
        self.commit_order("001-one.md")
        self.args = SimpleNamespace(worker=f"{sys.executable} -c pass", reviewer=None, checker=None, timeout=60)
        self.spawned, self.fds = [], set()
        self.addCleanup(self.close_shares)
        self.real_popen = subprocess.Popen
        self.child = None
        self.patch(mock.patch.object(subprocess, "Popen", self.popen))

    def patch(self, patch):
        made = patch.start()
        self.addCleanup(patch.stop)
        return made

    def budget(self, value):
        (self.home / "machine.toml").write_text(f"memory_budget_gb = {value}\n")

    def floors(self, floor):
        (self.repo / "ceo.toml").write_text(
            f'disk_floor_gb = 0\nram_floor_gb = {floor}\nrecheck_wait = 0\nnight = ""\ncleaner = ""\n')

    def close_shares(self):
        for fd in self.fds:
            os.close(fd)
        self.fds.clear()

    def popen(self, cmd, *args, **kwargs):
        if list(cmd[:2]) != [sys.executable, str(ceo.KERNEL)]:
            return self.real_popen(cmd, *args, **kwargs)
        self.spawned.append((cmd, kwargs))
        if self.child:
            return self.child(cmd, **kwargs)
        # A child owns duplicates of the inherited descriptors after start() closes the tick's copies.
        self.fds.update(os.dup(fd) for fd in kwargs["pass_fds"])
        return SimpleNamespace(poll=lambda: None)

    def start(self, kind="run", slug="001-one", repo=None, planned=False):
        repo = repo or self.repo
        order = repo / "orders" / f"{slug}.md" if kind in ("run", "review") else None
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ceo.start(repo, kind, order, self.args, {}, set(), slug, planned=planned)
        return out.getvalue()

    def shares(self):
        return sorted(int(path.read_text()) for path in (self.home / "memory").iterdir() if ceo.held(path))

    def test_two_projects_draw_one_budget_and_returning_shares_allows_the_next_start(self):
        self.budget(2)
        other = self.tmp / "other"
        (other / "orders").mkdir(parents=True)
        (other / ".ceo").mkdir()
        (other / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nnight = ""\ncleaner = ""\n'
                                        'memory_budget_gb = 100\n')
        (other / "orders" / "001-one.md").write_text(order_text("test -f built"))
        ceo.git("init", "-q", "-b", "main", cwd=other)
        ceo.git("add", "orders", "ceo.toml", cwd=other)
        ceo.git("commit", "-qm", "an order", cwd=other)
        self.commit_order("002-two.md")
        for repo in (self.repo, other):
            ceo.admit(repo, self.args.worker)
            self.assertIn("ceo: started the run", self.start(repo=repo))
        self.assertEqual(self.shares(), [1, 1])
        before = (self.repo / ".ceo" / "tick.log").read_bytes()
        said = self.start(slug="002-two")
        self.assertEqual(said, "ceo: not started: the run of orders/002-two.md: the machine's memory "
                         "budget is spent: its agents hold 2 of 2 GB (memory_budget_gb in "
                         "$CEO_HOME/machine.toml), and this run needs 1.\n")
        self.assertEqual(len(self.spawned), 2)
        self.assertEqual((self.repo / ".ceo" / "tick.log").read_bytes(), before)
        self.assertEqual(ceo.agents(self.repo), [])
        self.assertFalse((self.repo / ".ceo" / "locks").exists())
        os.close(self.fds.pop())
        self.assertIn("ceo: started the run", self.start(slug="002-two"))
        self.assertEqual(len(self.spawned), 3)
        self.assertEqual(self.shares(), [1, 1])

    def test_every_agent_kind_draws_but_the_door_draws_nothing(self):
        self.budget(1)
        self.start()
        for kind in ("review", "night"):
            with self.subTest(kind=kind):
                self.assertIn("the machine's memory budget is spent", self.start(kind, slug="" if
                              kind == "night" else "001-one"))
        self.assertEqual(len(self.spawned), 1)
        with kernel_patch("draw", side_effect=AssertionError("the door must not draw")):
            self.assertEqual(self.start("door", slug=""), "ceo: started the door\n")
        self.assertEqual(self.spawned[-1][1]["pass_fds"], [])
        for kind in ("review", "night"):
            with self.subTest(kind=kind):
                self.close_shares()
                self.assertIn(f"ceo: started the {kind}", self.start(kind, slug="" if
                              kind == "night" else "001-one"))
                self.assertEqual(self.shares(), [1])

    def test_an_order_of_mocks_or_spins_draws_no_share_and_a_spent_budget_refuses_the_run(self):
        self.assertIn("ceo: started the run", self.start())
        self.assertEqual(self.shares(), [1])
        self.close_shares()
        for slug, kind in (("002-mocks", "Mocks"), ("003-spins", "Spins")):
            self.commit_order(f"{slug}.md", order_text("test -f built") + f"\n## {kind}\n- One\n- Two\n")
            self.assertIn("mocks and spins left the kernel", self.start(slug=slug))
        self.assertEqual((self.shares(), len(self.spawned)), ([], 1))
        self.budget(0)
        self.assertIn("and this run needs 1", self.start())
        self.assertEqual(len(self.spawned), 1)
        args = SimpleNamespace(order=str(self.repo / "orders" / "001-one.md"), source=None,
                               worker=self.args.worker)
        with self.assertRaisesRegex(ceo.Refused, "and this run needs 1"):
            ceo.run(args, b"")
        self.assertFalse((self.repo / ".ceo" / "runs").exists())

    def test_the_tick_child_uses_its_inherited_share_without_deciding_again(self):
        # Execute a real child through start()'s Popen call and pass_fds, replacing only its program.
        code = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ceo
from test_ceo import kernel_patch
from unittest import mock
with kernel_patch('settings', side_effect=AssertionError('read settings twice')), \
     kernel_patch('free_ram', side_effect=AssertionError('read RAM twice')), \
     kernel_patch('pressure', side_effect=AssertionError('read pressure twice')), \
     mock.patch.object(ceo.os, 'getloadavg', side_effect=AssertionError('read load twice')), \
     mock.patch.object(ceo.os, 'sysconf', side_effect=AssertionError('read capacity twice')):
    share = ceo.draw(Path.cwd(), 'run', '001-one')
    assert share is not None and os.path.samefile(share, next((ceo.home() / 'memory').iterdir()))
print('inherited', flush=True)
sys.stdin.read()
"""
        children = []
        def child(cmd, **kwargs):
            proc = self.real_popen([sys.executable, "-B", "-c", code, str(ceo.KERNEL.parent)],
                                   cwd=kwargs["cwd"], pass_fds=kwargs["pass_fds"], env=self.env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True)
            children.append(proc)
            return proc
        self.child = child
        self.budget(1)
        try:
            self.assertIn("ceo: started the run", self.start())
            proc = children[0]
            self.assertEqual(proc.stdout.readline(), "inherited\n")
            self.assertEqual(self.shares(), [1])
            with self.assertRaisesRegex(ceo.Refused, "the machine's memory budget is spent"):
                ceo.draw(self.repo, "run", "by-hand")
            proc.kill()  # even a crash returns the inherited share
            _, err = proc.communicate(timeout=10)
            self.assertEqual(err, "")
            self.assertEqual(self.shares(), [])
            share = ceo.draw(self.repo, "run", "by-hand")
            self.assertIsNotNone(share)
            os.close(share)
        finally:
            for proc in children:
                if proc.poll() is None:
                    proc.kill()
                proc.communicate(timeout=10)

    def test_pressure_refuses_what_free_ram_allows_and_zero_floor_skips_pressure(self):
        warn = "macOS memory pressure is warn"
        for floor, pressure, starts in ((4, warn, False), (4, "", True), (0, warn, True)):
            with self.subTest(floor=floor, pressure=pressure):
                self.close_shares()
                self.floors(floor)
                self.pressure.reset_mock()
                self.pressure.return_value = pressure
                self.spawned.clear()
                ceo.admit(self.repo, self.args.worker)
                said = self.start()
                if starts:
                    self.assertIn("ceo: started the run", said)
                    self.assertEqual(len(self.spawned), 1)
                    share = ceo.draw(self.repo, "run", "by-hand")
                    os.close(share)
                else:
                    self.assertEqual(said, "ceo: not started: the run of orders/001-one.md: "
                                     f"the machine is swapping: {warn}.\n")
                    self.assertEqual(self.spawned, [])
                    self.assertFalse((self.repo / ".ceo" / "tick.log").exists())
                    with self.assertRaisesRegex(ceo.Refused, f"the machine is swapping: {warn}"):
                        ceo.draw(self.repo, "run", "by-hand")
                if floor == 0:
                    self.pressure.assert_not_called()
                else:
                    self.assertEqual(self.pressure.call_count, 2)

    def test_default_budget_is_the_machines_ram(self):
        (self.home / "machine.toml").unlink()
        with self.assertRaisesRegex(ceo.Refused, "hold 0 of 16.384 GB"):
            ceo.draw(self.repo, "run", "too-many", 17)
        share = ceo.draw(self.repo, "run", "one")
        self.assertIsNotNone(share)
        os.close(share)
        self.sysconf.assert_has_calls([mock.call("SC_PHYS_PAGES"), mock.call("SC_PAGE_SIZE")] * 2)

    def test_a_nonnumeric_budget_is_refused_before_spawning(self):
        self.budget('"many"')
        message = "memory_budget_gb in $CEO_HOME/machine.toml is not a number"
        self.assertEqual(self.start(), f"ceo: not started: the run of orders/001-one.md: {message}.\n")
        self.assertEqual(self.spawned, [])
        with self.assertRaises(ceo.Refused) as caught:
            ceo.draw(self.repo, "run", "by-hand")
        self.assertEqual(str(caught.exception), message)

    def test_a_held_plan_start_lock_returns_the_unused_memory_share(self):
        launch = ceo.claim(self.repo / ".ceo" / "plan-starts" / "001-one")
        try:
            self.assertEqual(self.start(planned=True), "")
            self.assertEqual(self.spawned, [])
            self.assertEqual(self.shares(), [])
        finally:
            os.close(launch)
        self.assertIn("ceo: started the run", self.start(planned=True))
        self.assertEqual(len(self.spawned[-1][1]["pass_fds"]), 2)
        self.assertEqual(self.shares(), [1])

    def test_a_share_freed_after_a_review_was_refused_goes_to_that_review_not_a_new_build(self):
        self.commit_order("002-next.md")
        run_dir = self.repo / ".ceo" / "runs" / "001-one"
        run_dir.mkdir(parents=True)
        ceo.write_json(run_dir / "result.json", {"state": "done", "order": "orders/001-one.md"})
        self.budget(0)

        def tick():
            with contextlib.redirect_stdout(io.StringIO()):
                ceo.tick_pass(self.repo, self.args, {})
            return [(cmd[2], Path(cmd[3]).stem) for cmd, _ in self.spawned]

        with kernel_patch("night_due") as night:
            with kernel_patch("seed_lessons", side_effect=lambda *_: self.budget(1)):  # between reviews and builds
                self.assertEqual(tick(), [])
            night.assert_not_called()
            reason = ceo.read_json(self.repo / ".ceo" / "ready" / "002-next.json")["reason"]
            self.assertTrue(ceo.FLOOR.match(reason), reason)  # it waits for room: no CEO is sent
            self.assertTrue(reason.endswith("that review goes before a new build"), reason)
            self.assertEqual(tick(), [("review", "001-one")])
            night.assert_called_once()

    def test_one_minute_load_at_or_above_core_count_holds_runs_reviews_and_night_but_not_the_door(self):
        self.floors(0)  # ram_floor_gb = 0 disables memory pressure, never the CPU load cap
        with mock.patch.object(os, "cpu_count", return_value=8):
            self.loadavg.return_value = (7.99, 20.0, 20.0)
            for kind, slug in (("run", "001-one"), ("review", "001-one"), ("night", "")):
                self.close_shares()
                self.assertIn(f"ceo: started the {kind}", self.start(kind, slug=slug))
            self.spawned.clear()
            for loads, shown in (((8.0, 0.0, 0.0), "8.00"), ((16.7, 0.0, 0.0), "16.70")):
                self.loadavg.return_value = loads
                for kind, slug in (("run", "001-one"), ("review", "001-one"), ("night", "")):
                    with self.subTest(kind=kind, load=loads[0]):
                        self.close_shares()
                        said = self.start(kind, slug=slug)
                        self.assertIn(f"the machine's load is high: one-minute load {shown} (cap 8)", said)
                self.assertEqual(self.spawned, [])
                with self.assertRaisesRegex(ceo.Refused, rf"one-minute load {shown} \(cap 8\)"):
                    ceo.draw(self.repo, "run", "by-hand")
                args = SimpleNamespace(order=str(self.repo / "orders" / "001-one.md"), source=None,
                                       worker=self.args.worker)
                with self.assertRaisesRegex(ceo.Refused, rf"one-minute load {shown} \(cap 8\)"):
                    ceo.run(args, b"")
                self.assertFalse((self.repo / ".ceo" / "runs").exists())
                self.assertEqual(self.start("door", slug=""), "ceo: started the door\n")
                self.spawned.clear()
        with mock.patch.object(os, "cpu_count", return_value=None):
            self.loadavg.return_value = (1.0, 0.0, 0.0)
            self.assertIn("one-minute load 1.00 (cap 1)", self.start())
            self.loadavg.return_value = (0.99, 0.0, 0.0)
            self.assertIn("ceo: started the run", self.start())
        self.close_shares()
        self.loadavg.side_effect = OSError("no loadavg")
        self.assertIn("ceo: started the run", self.start())

    def test_load_cap_setting_overrides_core_count_zero_disables_and_invalid_is_refused(self):
        with mock.patch.object(os, "cpu_count", return_value=8):
            for cap, low, high in ((4, 3.99, 4.0), (12.5, 12.49, 12.5)):
                (self.repo / "ceo.toml").write_text(
                    f'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = {cap}\nnight = ""\ncleaner = ""\n')
                self.close_shares()
                self.loadavg.return_value = (low, 0.0, 0.0)
                self.assertIn("ceo: started the run", self.start())
                self.close_shares()
                self.loadavg.return_value = (high, 0.0, 0.0)
                self.assertIn(f"one-minute load {high:.2f} (cap {cap:g})", self.start())
            (self.repo / "ceo.toml").write_text(
                'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nnight = ""\ncleaner = ""\n')
            self.close_shares()
            self.loadavg.reset_mock()
            self.loadavg.return_value = (99.0, 99.0, 99.0)
            self.assertIn("ceo: started the run", self.start())
            self.loadavg.assert_not_called()
            for bad in ("-1", '"8"', "true", "false"):
                with self.subTest(bad=bad):
                    (self.repo / "ceo.toml").write_text(
                        f'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = {bad}\nnight = ""\ncleaner = ""\n')
                    self.close_shares()
                    self.spawned.clear()
                    said = self.start()
                    self.assertIn("load_cap in ceo.toml must be a nonnegative number", said)
                    self.assertFalse(ceo.FLOOR.match("load_cap in ceo.toml must be a nonnegative number"))
                    self.assertEqual(self.spawned, [])

    def test_load_hold_records_readiness_sends_no_ceo_and_starts_once_load_falls(self):
        self.floors(0)
        with open(self.repo / "ceo.toml", "a") as conf:
            conf.write('stall_minutes = 0\nceo = "false"\n')
        self.commit_order("002-next.md")
        run_dir = self.repo / ".ceo" / "runs" / "001-one"
        run_dir.mkdir(parents=True)
        ceo.write_json(run_dir / "result.json", {"state": "done", "order": "orders/001-one.md"})
        with mock.patch.object(os, "cpu_count", return_value=8):
            self.loadavg.return_value = (13.0, 0.0, 0.0)
            with contextlib.redirect_stdout(io.StringIO()):
                ceo.tick_pass(self.repo, self.args, {})
            self.assertEqual(self.spawned, [])
            for slug in ("001-one", "002-next"):
                reason = ceo.read_json(self.repo / ".ceo" / "ready" / f"{slug}.json").get("reason", "")
                self.assertTrue(ceo.FLOOR.match(reason), (slug, reason))
                self.assertIn("one-minute load 13.00 (cap 8)", reason)
            ceo.watch_stalls(self.repo)
            ceo.ceo_decisions.dispatch(self.repo, 60, {})
            self.assertEqual(list((self.repo / ".ceo" / "decisions").glob("*/stall.json")), [])
            self.assertIn("`001-one` is eligible and not started: the machine's load is high",
                          (self.repo / "STATUS.md").read_text())
            ceo.write_json(run_dir / "review.json", {"verdict": "survives"})  # no review waiting: run hits draw() itself
            self.loadavg.return_value = (8.0, 0.0, 0.0)
            with contextlib.redirect_stdout(io.StringIO()):
                ceo.tick_pass(self.repo, self.args, {})
            self.assertEqual(self.spawned, [])
            self.assertEqual(ceo.read_json(self.repo / ".ceo" / "ready" / "002-next.json")["reason"],
                             "the machine's load is high: one-minute load 8.00 (cap 8)")
            (run_dir / "review.json").unlink()
            self.loadavg.return_value = (7.99, 20.0, 20.0)
            with contextlib.redirect_stdout(io.StringIO()):
                ceo.tick_pass(self.repo, self.args, {})
            self.assertEqual({(cmd[2], Path(cmd[3]).stem) for cmd, _ in self.spawned},
                             {("review", "001-one"), ("run", "002-next")})


class WorkerReservation(TickCase):
    def check_controller_crash(self, ticked):
        home = Path(self.env["CEO_HOME"])
        home.mkdir()
        (home / "machine.toml").write_text("memory_budget_gb = 1\n")
        first, second = "001-held", "002-next"
        for slug in (first, second):
            self.commit_order(slug + ".md")
        marker = self.tmp / "worker"
        began = self.tmp / f"worker-{first}"
        model = self.model("wait", str(marker), str(self.release))
        lock = self.repo / ".ceo/locks" / f"{first}.run"
        if ticked:
            (self.repo / ".ceo").mkdir()
            args = SimpleNamespace(worker=model, reviewer=None, timeout=180)
            children = {}
            with mock.patch.dict(os.environ, self.env), kernel_patch("healthy", return_value=True):
                ceo.start(self.repo, "run", self.repo / "orders" / f"{first}.md", args,
                          children, set(), first)
            proc = children["run", first]
        else:
            proc = self.ceo_bg("run", f"orders/{first}.md", "--worker", model, "--timeout", "180")
        def shares():
            return sum(int(p.read_text()) for p in (home / "memory").iterdir() if ceo.held(p))
        def attempt():
            return self.ceo("run", f"orders/{second}.md", "--worker", self.model("build"))
        try:
            self.wait_for(lambda: began.exists() and began.read_text().strip(), "the worker starts")
            worker = int(began.read_text())
            self.assertTrue(alive(worker) and ceo.held(lock))
            self.assertEqual(shares(), 1)
            refused = attempt()
            self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
            self.assertIn("memory budget is spent", refused.stderr)
            command = subprocess.check_output(["ps", "-p", str(proc.pid), "-o", "command="], text=True)
            self.assertIn("ceo.py", command)
            self.assertIn(first, command)
            proc.send_signal(signal.SIGKILL)
            proc.communicate(timeout=30)
            self.assertEqual(proc.returncode, -signal.SIGKILL)
            self.assertTrue(alive(worker))
            self.assertEqual(shares(), 1, "the surviving worker lost its memory reservation")
            refused = attempt()
            self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
            self.assertIn("memory budget is spent", refused.stderr)
            self.assertFalse((self.repo / ".ceo/wt" / second).exists())
            self.release.touch()
            self.wait_for(lambda: not alive(worker) and not ceo.held(lock), "the worker finishes")
            self.assertEqual(shares(), 0)
            finished = attempt()
            self.assertEqual(finished.returncode, 0, finished.stdout + finished.stderr)
            self.assertEqual(self.read(second)["state"], "done")
        finally:
            self.release.touch()
            proc.communicate(timeout=120)
            self.wait_for(lambda: not ceo.held(lock), "the worker releases its lock before cleanup", 120)

    def test_direct_run_keeps_its_share_until_the_surviving_worker_exits(self):
        self.check_controller_crash(False)

    def test_tick_started_run_keeps_its_share_until_the_surviving_worker_exits(self):
        self.check_controller_crash(True)


class Pressure(unittest.TestCase):
    def test_macos_uses_the_system_pressure_level(self):
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(subprocess, "run") as run:
            for level, why in ((1, ""), (2, "macOS memory pressure is warn"),
                               (4, "macOS memory pressure is critical")):
                with self.subTest(level=level):
                    run.return_value = SimpleNamespace(stdout=f"{level}\n")
                    self.assertEqual(ceo.pressure(), why)
                    run.assert_called_with(["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
                                           capture_output=True, text=True)

    def test_linux_uses_some_avg10_and_tolerates_a_missing_reading(self):
        with mock.patch.object(sys, "platform", "linux"), mock.patch.object(Path, "read_text",
                                                                           autospec=True) as read:
            for value in (0, 9.99, 10, 12.5):
                with self.subTest(value=value):
                    read.return_value = f"some avg10={value:.2f} avg60=0.00 avg300=0.00 total=0\n"
                    why = f"some task waited on memory {value:g} % of the last 10 s" if value >= 10 else ""
                    self.assertEqual(ceo.pressure(), why)
                    read.assert_called_with(Path("/proc/pressure/memory"))
            read.side_effect = FileNotFoundError
            self.assertEqual(ceo.pressure(), "")


if __name__ == "__main__":
    unittest.main()
