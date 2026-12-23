import os, shlex, shutil, signal, subprocess, sys, unittest
from unittest.mock import patch
import ceo
import ceo_release
from test_tick import CEO, TickCase
SAID = "the kernel's code changed (ceo.py), so this tick restarts"
# A git that, once armed, moves one kernel file aside at a pass's first call, as a pull caught between git's
# unlink and its write leaves it, and puts it back at the next pass's first call.
SHIM = """#!/bin/sh
if [ "$1 $2 $3" = "remote get-url origin" ]; then
  if [ -e {arm} ]; then mv {file} {file}.away && mv {arm} {arm}.done
  elif [ -e {arm}.done ] && [ -e {file}.away ]; then mv {file}.away {file} && touch {back}; fi
fi
exec {git} "$@"
"""
class ProjectTick(TickCase):
    def setUp(self):
        super().setUp()
        self.kernel = self.tmp / "kernel"  # a copy of the kernel's code, in a folder that is not the project's
        self.kernel.mkdir()
        for path in CEO.parent.glob("*.py"):
            if not path.name.startswith("test_"):
                shutil.copyfile(path, self.kernel / path.name)
        for folder in ("routines", "tools"):
            shutil.copytree(CEO.parent / folder, self.kernel / folder, ignore=shutil.ignore_patterns("__pycache__"))
        self.env.pop("PYTHONPATH", None)  # the copy's own modules only, never the checkout's
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        self.git("add", "-A")
        self.git("commit", "-qm", "a project")
    def start(self, *args, env=None):
        out = self.tmp / "tick.out"
        with out.open("w") as log:
            proc = subprocess.Popen([sys.executable, str(self.kernel / "ceo.py"), "tick", "--every", "1", *args],
                                    cwd=self.repo, env=env or self.env, stdout=log, stderr=log,
                                    start_new_session=True)
        self.addCleanup(self.stop, proc)
        return proc, out
    def stop(self, proc):
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=30)
    def passes(self, count=2):
        status = self.repo / "STATUS.md"
        last = lambda: next((line for line in status.read_text().splitlines() if line.startswith("Last tick:")), "") \
            if status.exists() else ""
        for _ in range(count):
            previous = last()
            self.wait_for(lambda: last() != previous, "the project's tick finished another pass")
    def restarted(self):
        return [row for row in ceo.events(self.repo)[0] if row["event"] == "restarted"]
    def change(self, line=b"# a harmless comment\n"):
        path = self.kernel / "ceo.py"
        path.write_bytes(path.read_bytes() + line)
    def test_a_projects_tick_restarts_on_the_kernels_new_code_and_keeps_ticking_on_it(self):
        proc, out = self.start()
        self.passes()
        self.change()
        self.wait_for(self.restarted, "the project's tick restarted on the kernel's new code")
        self.passes(3)
        self.assertEqual([row["sentence"] for row in self.restarted()], [SAID], "its new image ran old code")
        self.assertEqual((self.repo / ".ceo" / "tick.lock").read_text().strip(), str(proc.pid))
        self.change(b"# another harmless comment\n")
        self.wait_for(lambda: len(self.restarted()) == 2, "the new image watched the kernel's code too")
        self.passes(3)
        self.assertEqual(len(self.restarted()), 2)
        self.assertEqual(out.read_text().count(f"ceo: {SAID}\n"), 2)
        self.assertNotIn("Traceback", out.read_text())
        self.assertIsNone(proc.poll(), "the tick exited")
        second = subprocess.run([sys.executable, str(self.kernel / "ceo.py"), "tick"], cwd=self.repo, env=self.env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(second.returncode, 2, second.stderr)
        self.assertIn("another tick is running", second.stderr)
    def test_a_projects_tick_restarts_while_its_run_is_at_work_and_collects_it(self):
        slug = "001-slow"
        self.commit_order(f"{slug}.md")
        proc, out = self.start("--worker", self.model("wait", str(self.tmp / "pid"), str(self.release)),
                               "--reviewer", self.model("clean"))
        pid_file = self.tmp / f"pid-{slug}"
        self.wait_for(pid_file.exists, "the project's worker started")
        self.change()
        self.wait_for(self.restarted, "the tick restarted while its run was at work", timeout=120)
        os.kill(int(pid_file.read_text()), 0)
        self.assertFalse(self.release.exists())
        self.assertIsNone(proc.poll())
        self.release.touch()
        self.wait_for(lambda: (self.run_dir(slug) / "result.json").exists() and self.read(slug)["state"] == "done",
                      "the new image recorded the finished run", timeout=120)
        self.wait_for(lambda: (self.run_dir(slug) / "review.json").exists(), "the review ended", timeout=120)
        self.wait_for(lambda: not ceo.agents(self.repo), "no ended child stayed live", timeout=60)
        self.passes(3)
        rows = subprocess.run(["ps", "-A", "-o", "ppid=,stat="], capture_output=True, text=True, check=True).stdout.splitlines()
        zombies = [row for row in rows if len(parts := row.split()) == 2 and parts[0] == str(proc.pid) and parts[1].startswith("Z")]
        self.assertEqual(zombies, [], "the new image left a zombie from the old image")
        self.assertEqual(len(self.restarted()), 1)
        self.assertIsNone(proc.poll(), out.read_text())
    def test_new_kernel_code_that_does_not_compile_never_restarts_or_stops_a_projects_tick(self):
        proc, out = self.start()
        self.passes()
        original = (self.kernel / "ceo.py").read_bytes()
        self.change(b"def broken(:\n")
        told = lambda: out.read_text().count("ceo: the kernel's new code does not compile (ceo.py: ")
        self.wait_for(lambda: told() == 1, "the project's tick said the new code does not compile")
        self.passes(3)
        self.assertEqual((told(), self.restarted(), proc.poll()), (1, [], None), out.read_text())
        (self.kernel / "ceo.py").write_bytes(original + b"# fixed\n")
        self.wait_for(self.restarted, "the fix restarted the tick")
        self.passes()
        self.assertEqual((told(), len(self.restarted()), proc.poll()), (1, 1, None), out.read_text())
    def test_a_kernel_file_caught_mid_write_for_one_pass_never_restarts_or_stops_a_projects_tick(self):
        shim, arm, back = self.tmp / "shim", self.tmp / "arm", self.tmp / "back"
        shim.mkdir()
        (shim / "git").write_text(SHIM.format(arm=shlex.quote(str(arm)), back=shlex.quote(str(back)),
                                              file=shlex.quote(str(self.kernel / "ceo_base.py")),
                                              git=shlex.quote(shutil.which("git"))))
        (shim / "git").chmod(0o755)
        proc, out = self.start(env={**self.env, "PATH": f"{shim}{os.pathsep}{self.env['PATH']}"})
        self.passes()
        arm.touch()
        self.wait_for(lambda: back.exists() or proc.poll() is not None, "the next pass put the kernel file back")
        self.assertIsNone(proc.poll(), out.read_text())
        self.passes(3)
        self.assertEqual(self.restarted(), [], out.read_text())
        self.assertIsNone(proc.poll(), out.read_text())
        self.assertNotIn("Traceback", out.read_text())
    def test_a_routine_or_a_lazy_module_the_new_code_drops_stops_one_pass_at_most_and_never_the_tick(self):
        movers = self.kernel / "ceo_movers.py"
        new = movers.read_bytes()
        for name, old in (("routines/gone.md", b"    (KERNEL.parent / 'routines' / 'gone.md').read_text()\n"),
                          ("ceo_gone.py", b"    sys.modules.pop('ceo_gone', None)\n    import ceo_gone\n")):
            with self.subTest(name):
                (self.kernel / name).write_text("")
                movers.write_bytes(new + b"\nimport sys\nfrom ceo_base import KERNEL\n"
                                   b"def redraft(repo, children):\n" + old)
                before = len(self.restarted())
                proc, out = self.start()
                self.passes()
                (self.kernel / name).unlink()  # as a pull that brings a slimmer kernel does
                movers.write_bytes(new)
                self.wait_for(lambda: len(self.restarted()) > before or proc.poll() is not None, "the tick restarted")
                self.assertIsNone(proc.poll(), out.read_text())
                self.passes(3)
                text = out.read_text()
                self.assertLessEqual(text.count("this pass stopped early"), 1, text)
                self.assertNotIn("Traceback", text)
                self.assertEqual(len(self.restarted()), before + 1)
                self.stop(proc)
    def test_a_pass_a_missing_file_stopped_reads_the_code_twice_itself_and_never_runs_it_mid_write(self):
        (self.repo / ".ceo").mkdir(exist_ok=True)
        path, gone = self.kernel / "ceo_scale.py", FileNotFoundError(2, "No such file or directory", "gone.md")
        with patch.object(ceo_release, "KERNEL", self.kernel / "ceo.py"), patch.object(os, "execv") as execute, \
                patch.object(ceo_release.time, "sleep") as pause:
            started, seen = ceo_release.started_code(), []
            end = lambda *stops: ceo_release.restart_kernel(self.repo, {}, started, set(), seen, stops)
            end()
            end(gone)
            self.assertFalse(pause.called or execute.called, "unchanged code was read again or run")
            path.write_bytes(path.read_bytes() + b"# new\n")
            end(ceo.Refused("ceo.toml cannot be read"))
            self.assertFalse(pause.called or execute.called, "a stop no dropped file made was taken for one")
            path.write_bytes(path.read_bytes() + b"# newer\n")
            pause.side_effect = lambda _: path.write_bytes(path.read_bytes() + b"# still being written\n")
            end(gone)
            self.assertTrue(pause.called)
            execute.assert_not_called()
            path.write_bytes(path.read_bytes() + b"# written\n")
            pause.side_effect = None
            end(ceo.Refused("another stop"), ModuleNotFoundError("No module named 'ceo_gone'"))
            execute.assert_called_once()
    def test_a_one_shot_projects_tick_never_restarts(self):
        shim, mark = self.tmp / "shim", self.tmp / "changed"
        shim.mkdir()
        (shim / "git").write_text(
            f'#!/bin/sh\nif [ "$1 $2 $3" = "remote get-url origin" ] && [ ! -e {shlex.quote(str(mark))} ]; then\n'
            f"  printf '# changed during the pass\\n' >> {shlex.quote(str(self.kernel / 'ceo.py'))}\n"
            f"  touch {shlex.quote(str(mark))}\nfi\nexec {shlex.quote(shutil.which('git'))} \"$@\"\n")
        (shim / "git").chmod(0o755)
        once = subprocess.run([sys.executable, str(self.kernel / "ceo.py"), "tick"], cwd=self.repo,
                              env={**self.env, "PATH": f"{shim}{os.pathsep}{self.env['PATH']}"},
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(once.returncode, 0, once.stderr)
        self.assertTrue(mark.exists(), "the kernel's code never changed during the pass")
        self.assertNotIn("so this tick restarts", once.stdout)
        self.assertEqual(self.restarted(), [])
if __name__ == "__main__":
    unittest.main()
