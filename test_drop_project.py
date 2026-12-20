"""`ceo.py drop --project <name> --word delete|restore`: a wrong word refuses with nothing changed; delete drops the
project's open intents, stops and moves its jobs (a live one named and left running), moves its fleet entry and board
file into a dated backup folder with a README, and leaves another project alone; an `ssh` entry loses only this
host's entry and board file; restore puts the entry and board file back. Delete drops the intents open on origin's
main, stops their builds before the jobs (an order cut before the delete among them), leaves no status file a running
pull could write again and a fleet with no CEO that a pull reads; the README's restore command runs as written;
restore takes the newest backup folder, of either date form and on one day by when its entry was saved."""
import datetime
import json
import os
import plistlib
import subprocess
import sys
import time
import unittest
from pathlib import Path

import test_book
import test_drop
from ceo_base import held
from test_book import order
from test_tick import CEO, TickCase

ROOT = Path(__file__).resolve().parent


class DropProject(TickCase):
    file = test_book.Book.file  # borrowed, so Book's own tests do not run again here
    bare_git = test_drop.Drop.bare_git

    def setUp(self):
        super().setUp()
        self.file({"intents/old.md": "# Old\n\n## Map\n### Now\n- plans/old.md — the work\n  - Step A #a\n",
                   "plans/old.md": "# Old\n- orders/001-a.md\n",
                   "orders/001-a.md": order("A", "intents/old.md #a finishes")})
        self.other = self.tmp / "other"
        self.other.mkdir()
        self.home, self.ceo_home = self.tmp / "home", Path(self.env["CEO_HOME"])
        self.calls = self.tmp / "calls.log"
        for tool in ("launchctl", "systemctl"):  # the service manager is the boundary: stubbed, its calls logged
            stub = self.tmp / "agent" / tool
            stub.write_text(f'#!/bin/sh\necho "{tool} $*" >> "{self.calls}"\n')
            stub.chmod(0o755)
        self.units = self.home / ("Library/LaunchAgents" if sys.platform == "darwin" else ".config/systemd/user")
        self.units.mkdir(parents=True)
        (self.ceo_home / "board").mkdir(parents=True)

    def job(self, name, cwd, prog):
        if sys.platform == "darwin":
            file, text = f"{name}.plist", plistlib.dumps(
                {"Label": name, "ProgramArguments": [str(prog)], "WorkingDirectory": str(cwd)}).decode()
        else:
            file, text = f"{name}.service", f"[Service]\nWorkingDirectory={cwd}\nExecStart={prog}\n"
        (self.units / file).write_text(text)
        return self.units / file

    def fleet(self, *entries):
        (self.ceo_home / "fleet.json").write_text(json.dumps({"timeout": 60, "ceos": list(entries)}, indent=2) + "\n")
        for one in entries:
            (self.ceo_home / "board" / f"{one['name']}.json").write_text(json.dumps({"name": one["name"]}) + "\n")

    def drop(self, word, name="repo"):
        return subprocess.run([sys.executable, str(CEO), "drop", "--project", name, "--word", word], cwd=self.ceo_home,
                              env=dict(self.env, HOME=str(self.home)), capture_output=True, encoding="utf-8", timeout=600)

    def kept(self):
        day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        return self.ceo_home / "backups" / f"deleted-repo-{day}"

    def names(self):
        return [one["name"] for one in json.loads((self.ceo_home / "fleet.json").read_text())["ceos"]]

    def test_a_wrong_word_or_an_unknown_project_changes_nothing(self):
        tick = self.job("ceo-repo-tick", self.repo, sys.executable)
        self.fleet({"name": "repo", "host": "mac", "folder": str(self.repo)})
        fleet, head = (self.ceo_home / "fleet.json").read_bytes(), self.git("rev-parse", "main")
        for word, name in (("yes", "repo"), ("", "repo"), ("Delete", "repo"), ("delete", "gone"), ("delete", "../repo")):
            done = self.drop(word, name)
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            self.assertIn("refused", done.stderr)
        self.assertEqual((self.ceo_home / "fleet.json").read_bytes(), fleet)
        self.assertEqual(self.git("rev-parse", "main"), head, "a refusal dropped an intent")
        self.assertTrue(tick.exists() and (self.ceo_home / "board" / "repo.json").exists())
        self.assertFalse(self.calls.exists(), "a refusal stopped a job")
        self.assertFalse((self.ceo_home / "backups").exists())
        done = self.drop("restore")
        self.assertEqual(done.returncode, 2, "restore with no backup folder did not refuse")

    def test_delete_leaves_a_live_job_and_another_project_then_restore_puts_it_back(self):
        (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text() + 'live_jobs = ["repo-shop"]\n')
        self.git("commit", "-qam", "a live job")
        tick = self.job("ceo-repo-tick", self.repo, sys.executable)
        shop = self.job("repo-shop", self.repo / "shop", self.repo / "shop" / "serve.sh")
        theirs = self.job("ceo-other-tick", self.other, sys.executable)
        named = self.job("ceo-repo2-tick", Path(f"{self.repo}2"), sys.executable)  # a sibling folder's name, not inside
        self.fleet({"name": "repo", "host": "mac", "folder": str(self.repo)},
                   {"name": "other", "host": "mac", "folder": str(self.other)})
        done = self.drop("delete")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        first = done.stdout.splitlines()[0]
        self.assertIn("intents/old.md", first, "what goes was not said first")
        self.assertIn(tick.name, first)
        self.assertIn("repo-shop", first)
        self.assertIn("live, left running: repo-shop", done.stdout.splitlines()[-1])
        self.assertTrue(self.git("show", "main:intents/old.closed").startswith("Dropped by the owner"))
        self.assertEqual(self.names(), ["other"])
        self.assertEqual(json.loads((self.ceo_home / "fleet.json").read_text())["timeout"], 60, "fleet.json lost a key")
        kept = self.kept()
        self.assertTrue((kept / "jobs" / tick.name).is_file())
        self.assertFalse(tick.exists())
        for left in (shop, theirs, named):
            self.assertTrue(left.exists(), f"{left.name} was moved")
        said = self.calls.read_text()
        self.assertIn("ceo-repo-tick", said)
        for left in ("repo-shop", "ceo-other-tick", "ceo-repo2-tick"):
            self.assertNotIn(left, said, f"{left} was stopped")
        self.assertTrue((self.ceo_home / "board" / "other.json").is_file())
        readme = (kept / "README.md").read_text()
        self.assertIn("--word restore", readme)
        self.assertIn(str(tick), readme, "the README does not say where the job came from")
        self.assertTrue((self.repo / "ceo.toml").is_file(), "the project's folder was touched")

        back = self.drop("restore")
        self.assertEqual(back.returncode, 0, back.stdout + back.stderr)
        self.assertEqual(self.names(), ["other", "repo"])
        self.assertTrue((self.ceo_home / "board" / "repo.json").is_file())
        self.assertTrue((kept / "jobs" / tick.name).is_file(), "restore loaded a job again")
        self.assertIn(tick.name, back.stdout)
        again = self.drop("restore")
        self.assertEqual(again.returncode, 2, "a second restore did not refuse")

        done = self.drop("delete")  # the same day again: a second folder, and restore takes the newest
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue((kept.parent / f"{kept.name}-2" / "fleet-entry.json").is_file())
        self.assertIn(f"{kept.name}-2", self.drop("restore").stdout)

    def test_an_ssh_entry_loses_only_this_hosts_entry_and_board_file(self):
        tick = self.job("ceo-repo-tick", self.repo, sys.executable)  # a host sharing the folder's path keeps its job
        self.fleet({"name": "repo", "host": "vps", "ssh": "vps", "folder": str(self.repo), "kernel": "ceo.py"},
                   {"name": "other", "host": "mac", "folder": str(self.other)})
        head = self.git("rev-parse", "main")
        done = self.drop("delete")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("its host vps was not touched", done.stdout.splitlines()[-1])
        self.assertEqual(self.names(), ["other"])
        self.assertEqual(json.loads((self.kept() / "fleet-entry.json").read_text())["ssh"], "vps")
        self.assertTrue((self.kept() / "repo.json").is_file())
        self.assertTrue(tick.exists())
        self.assertFalse(self.calls.exists(), "a job was stopped for a project on another host")
        self.assertEqual(self.git("rev-parse", "main"), head, "an intent was dropped for a project on another host")

    def pull(self):
        return subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "fleet.py"), "pull"], cwd=self.ceo_home,
                              env=dict(self.env, HOME=str(self.home)), capture_output=True, text=True, timeout=60)

    def test_every_build_of_the_dropped_intents_has_stopped_before_a_job_is_stopped(self):
        self.file({"intents/new.md": "# New\n\n## Map\n### Now\n- plans/new.md — the work\n  - Step B #b\n",
                   "plans/new.md": "# New\n- orders/002-b.md\n",
                   "orders/002-b.md": order("B", "intents/new.md #b finishes")})
        self.env["HOME"] = str(self.home)
        self.fleet({"name": "repo", "host": "local", "folder": str(self.repo)})
        tick = self.ceo_bg("tick", "--every", "600", "--worker", self.model("wait", str(self.tmp / "started"),
                                                                            str(self.release)), "--timeout", "120")
        locks = [self.repo / ".ceo" / "locks" / f"{slug}.run" for slug in ("001-a", "002-b")]
        try:
            self.wait_for(lambda: all((self.tmp / f"started-{slug}").is_file() for slug in ("001-a", "002-b"))
                          and (self.repo / "STATUS.md").is_file(), "the tick started both builds")
            keep = self.ceo("keep")
            self.assertEqual(keep.returncode, 0, keep.stdout + keep.stderr)
            for tool in ("systemctl", "launchctl"):  # a manager that says, at each call, which build lock is held
                (self.tmp / "agent" / tool).write_text(
                    f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(ROOT)!r})\nfrom ceo_base import held\n"
                    f"from pathlib import Path\nheld_now = [p for p in {[str(one) for one in locks]!r} if held(Path(p))]\n"
                    f"open({str(self.calls)!r}, 'a').write(' '.join(sys.argv[1:]) + ' held: ' + repr(held_now) + '\\n')\n")
            done = self.drop("delete")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            said = self.calls.read_text().splitlines()
            self.assertTrue([line for line in said if "ceo" in line and "stop" in line or "bootout" in line], said)
            self.assertEqual([line for line in said if not line.endswith("held: []")], [],
                             "a job was stopped while a build of a dropped intent still ran")
            for slug in ("001-a", "002-b"):
                self.assertIn("dropped by the owner", self.git("show", f"main:orders/{slug}.cut"))
        finally:
            self.release.touch()
            self.wait_for(lambda: not any(held(lock) for lock in locks), "the test workers exited")
            tick.kill()

    def test_an_intent_closed_on_origin_while_main_here_is_behind_is_not_dropped_again(self):
        origin, env = test_drop.Drop.init_origin(self)
        test_drop.Drop.push_from_clone(self, origin, env, "closing", {
            "intents/old.closed": "Closed by another hand.\n",
            "intents/new.md": "# New\n\n## Map\n### Now\n- plans/new.md — the work\n  - Step B #b\n",
            "plans/new.md": "# New\n- orders/002-b.md\n",
            "orders/002-b.md": order("B", "intents/new.md #b finishes")}, "close one intent, file another")
        self.assertNotIn("intents/old.closed", self.git("ls-tree", "-r", "--name-only", "main"))
        self.fleet({"name": "repo", "host": "local", "folder": str(self.repo)})
        done = self.drop("delete")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("intents/new.md", done.stdout.splitlines()[0])
        self.assertNotIn("intents/old.md", done.stdout.splitlines()[0], "an intent closed on origin was listed")
        shown = lambda path: self.bare_git(origin, "show", f"main:{path}")
        self.assertEqual(shown("intents/old.closed"), "Closed by another hand.")
        self.assertTrue(shown("intents/new.closed").startswith("Dropped by the owner"))
        self.assertEqual(shown("orders/002-b.cut"), "dropped by the owner")
        self.assertEqual(self.names(), [])

    def test_the_readmes_restore_command_runs_as_written_from_anywhere(self):
        self.fleet({"name": "repo", "host": "local", "folder": str(self.repo)},
                   {"name": "other", "host": "local", "folder": str(self.other)})
        done = self.drop("delete")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        restore = next(part for part in (self.kept() / "README.md").read_text().split("`") if "--word restore" in part)
        env = {key: value for key, value in self.env.items() if key != "CEO_HOME"}  # its shell knows no CEO home
        back = subprocess.run(["bash", "-c", restore], cwd=self.other, env=dict(env, HOME=str(self.tmp / "elsewhere")),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(back.returncode, 0, back.stdout + back.stderr)
        self.assertEqual(self.names(), ["other", "repo"])
        self.assertTrue((self.ceo_home / "board" / "repo.json").is_file())
        self.assertFalse((self.tmp / "elsewhere").exists(), "the command restored into another CEO home")

    def test_restore_takes_the_newest_folder_whichever_way_its_date_is_written(self):
        self.fleet({"name": "other", "host": "local", "folder": str(self.other)})
        backups = self.ceo_home / "backups"
        for folder, host in (("deleted-repo-20261216", "compact, older"), ("deleted-repo-2026-12-17", "dashed, newer"),
                             ("deleted-repo-20261217-2", "compact, newest"), ("deleted-repo-2026-1217", "no date")):
            (backups / folder).mkdir(parents=True)
            (backups / folder / "fleet-entry.json").write_text(
                json.dumps({"name": "repo", "host": host, "folder": str(self.repo)}))
        back = self.drop("restore")
        self.assertEqual(back.returncode, 0, back.stdout + back.stderr)
        self.assertIn("deleted-repo-20261217-2", back.stdout)
        self.assertEqual(json.loads((self.ceo_home / "fleet.json").read_text())["ceos"][-1]["host"], "compact, newest")
        (self.ceo_home / "fleet.json").write_text(json.dumps({"ceos": [{"name": "other", "host": "local",
                                                                        "folder": str(self.other)}]}))
        (backups / "deleted-repo-20261217-2" / "fleet-entry.json").unlink()
        os.rename(backups / "deleted-repo-20261217-2", backups / "kept-aside")
        back = self.drop("restore")
        self.assertEqual(back.returncode, 0, back.stdout + back.stderr)
        self.assertEqual(json.loads((self.ceo_home / "fleet.json").read_text())["ceos"][-1]["host"], "dashed, newer")

    def test_restore_takes_the_newest_of_one_days_folders_however_they_are_written_and_counted(self):
        self.fleet({"name": "repo", "host": "local", "folder": str(self.repo)})
        day = datetime.datetime.now(datetime.timezone.utc).date().isoformat().replace("-", "")
        backups = self.ceo_home / "backups"

        def by_hand(folder, host, seconds):  # a folder saved by hand, its entry `seconds` from now
            (backups / folder).mkdir(parents=True)
            entry = {"name": "repo", "host": host, "folder": str(self.repo)}
            (backups / folder / "fleet-entry.json").write_text(json.dumps(entry))
            (backups / folder / "repo.json").write_text(json.dumps({"ceo": "repo", "host": host}) + "\n")
            stamp = time.time_ns() + seconds * 10**9  # whole seconds apart, whatever the clock's grain
            os.utime(backups / folder / "fleet-entry.json", ns=(stamp, stamp))
            return entry

        for count, folder in enumerate((f"deleted-repo-{day}", f"deleted-repo-{day}-2")):
            by_hand(folder, f"saved by hand, earlier {count}", -100 + count)
        done = self.drop("delete")  # its folder written dashed and uncounted, yet the newest
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        back = self.drop("restore")
        self.assertEqual(back.returncode, 0, back.stdout + back.stderr)
        self.assertIn(f"{self.kept().name}:", back.stdout)
        self.assertEqual(json.loads((self.ceo_home / "fleet.json").read_text())["ceos"][0]["host"], "local")
        self.assertEqual(json.loads((self.ceo_home / "board" / "repo.json").read_text()), {"name": "repo"})

        done = self.drop("delete")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        later = by_hand(f"deleted-repo-{day}-3", "saved by hand, later", 100)
        back = self.drop("restore")
        self.assertEqual(back.returncode, 0, back.stdout + back.stderr)
        self.assertIn(f"deleted-repo-{day}-3", back.stdout)
        self.assertEqual(json.loads((self.ceo_home / "fleet.json").read_text())["ceos"], [later])
        self.assertEqual(json.loads((self.ceo_home / "board" / "repo.json").read_text())["host"], "saved by hand, later")

    def test_a_build_cut_on_origins_main_before_the_delete_is_stopped_before_its_tick(self):
        origin, env = test_drop.Drop.init_origin(self)
        self.env["HOME"] = str(self.home)
        self.fleet({"name": "repo", "host": "local", "folder": str(self.repo)})
        tick = self.ceo_bg("tick", "--every", "600", "--worker", self.model("wait", str(self.tmp / "started"),
                                                                            str(self.release)), "--timeout", "120")
        lock = self.repo / ".ceo" / "locks" / "001-a.run"
        try:
            self.wait_for(lambda: (self.tmp / "started-001-a").is_file() and (self.repo / "STATUS.md").is_file(),
                          "the tick started the build")
            keep = self.ceo("keep")
            self.assertEqual(keep.returncode, 0, keep.stdout + keep.stderr)
            test_drop.Drop.push_from_clone(self, origin, env, "cutting", {"orders/001-a.cut": "cut by the CEO\n"},
                                           "cut an order on origin while its intent stays open")
            self.assertFalse((self.repo / "orders" / "001-a.cut").exists())
            for tool in ("launchctl", "systemctl"):  # the service manager stops the tick, as its unit specifies
                (self.tmp / "agent" / tool).write_text(
                    '#!/bin/sh\nif [ "$1 $2" = "--user stop" ] || [ "$1" = bootout ]; then\n'
                    f'    kill -TERM {tick.pid}\nfi\n')
            done = self.drop("delete")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertTrue(self.bare_git(origin, "show", "main:intents/old.closed").startswith("Dropped by the owner"))
            tick.wait(timeout=10)
            self.assertFalse(held(lock), "the build cut on origin still runs after its tick was stopped")
        finally:
            self.release.touch()
            self.wait_for(lambda: not held(lock), "the test worker exited")
            tick.kill()

    def test_a_local_pull_running_when_its_project_is_deleted_writes_no_status_file(self):
        ready, slow = self.tmp / "ready", self.tmp / "slow-python"
        slow.write_text(f"#!/bin/sh\ntouch '{ready}'\nsleep 3\nprintf '%s\\n' '{{\"ceo\":\"repo\",\"status\":{{}},\"wave\":{{}}}}'\n")
        slow.chmod(0o755)
        self.fleet({"name": "repo", "host": "local", "folder": str(self.repo), "python": str(slow)})
        (self.ceo_home / "board" / "repo.json").unlink()  # the pull would write its first one
        pull = subprocess.Popen([sys.executable, "-B", str(ROOT / "tools" / "fleet.py"), "pull"], cwd=self.ceo_home,
                                env=dict(self.env, HOME=str(self.home)), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        try:
            self.wait_for(ready.is_file, "the pull started the project's status command")
            done = self.drop("delete")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        finally:
            out, err = pull.communicate(timeout=60)
        self.assertEqual(pull.returncode, 0, out + err)
        self.assertIn("repo: it left fleet.json while it was pulled", out)
        self.assertEqual(sorted(path.name for path in (self.ceo_home / "board").iterdir()), [])
        self.assertEqual(self.names(), [])

    def test_a_fleet_whose_every_ceo_was_deleted_is_pulled_and_takes_one_back(self):
        self.fleet({"name": "repo", "host": "local", "folder": str(self.repo)},
                   {"name": "other", "host": "local", "folder": str(self.other)})
        for name in ("other", "repo"):
            done = self.drop("delete", name)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        fleet = json.loads((self.ceo_home / "fleet.json").read_text())
        self.assertEqual((fleet["ceos"], [one["name"] for one in fleet["deleted"]]), ([], ["other", "repo"]))
        empty = self.pull()
        self.assertEqual(empty.returncode, 0, empty.stdout + empty.stderr)
        self.assertIn("0 of 0 CEOs pulled", empty.stdout)
        self.assertEqual(list((self.ceo_home / "board").iterdir()), [])
        back = self.drop("restore")
        self.assertEqual(back.returncode, 0, back.stdout + back.stderr)
        self.assertEqual([one["name"] for one in json.loads((self.ceo_home / "fleet.json").read_text())["deleted"]],
                         ["other"])
        again = self.pull()
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("1 of 1 CEOs pulled", again.stdout)
        self.assertEqual(json.loads((self.ceo_home / "board" / "repo.json").read_text())["ceo"], "repo")


if __name__ == "__main__":
    unittest.main()
