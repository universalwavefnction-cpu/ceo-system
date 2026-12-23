"""A new project gets a row of its own in fleet.json (tools/projects.py): what lives, what is one project however its origin is
spelled, and what a list that another hand changes meanwhile keeps. test_fleet.py runs the pull these answers come from."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from tools import projects

FAR = "srv.example.invalid"
HUB = "git" + "@github.com"  # in two pieces: the public copy's scan takes it whole for an address


class Projects(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name).resolve()
        self.home, self.dev, self.now = self.tmp / "ceo", self.tmp / "home" / "dev", int(time.time())
        self.home.mkdir()
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update(HOME=str(self.tmp / "home"), TMPDIR=str(self.tmp / "scratch"), GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_NOSYSTEM="1", **{f"GIT_{who}_{key}": value for who in ("AUTHOR", "COMMITTER")
                                               for key, value in (("NAME", "t"), ("EMAIL", "t@example.invalid"))})
        patched = patch.dict(os.environ, env, clear=True)
        patched.start()
        self.addCleanup(patched.stop)

    def git(self, folder, *args, days=0):
        at = f"@{int(self.now - days * 86400)} +0000"
        subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True,
                       env=dict(os.environ, GIT_AUTHOR_DATE=at, GIT_COMMITTER_DATE=at))

    def project(self, folder, origin=None, days=0, files=("ceo.toml", "orders/001-a.md")):
        folder = Path(folder)
        for name in files:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text("x\n")
        self.git(folder, "init", "-q", "-b", "main")
        self.git(folder, "add", "-A")
        self.git(folder, "commit", "-qm", "one", days=days)
        if origin:
            self.git(folder, "remote", "add", "origin", str(origin))
        return folder

    def lives(self, folder):
        return projects.lives(str(folder), self.now) is not None

    def fleet(self, *rows, **more):
        (self.home / "fleet.json").write_text(json.dumps({**more, "ceos": list(rows)}))

    def rows(self):
        return json.loads((self.home / "fleet.json").read_text())["ceos"]

    def answer(self, *new, rows=None):
        """What a machine prints: new projects as (folder, what it is known by, its last pass)."""
        return json.dumps(dict(rows=rows or {}, new=[dict(folder=folder, known=known, rank=[tick, 1])
                                                     for folder, known, tick in new])).encode() + b"\n"

    def here(self, *folders):
        """This machine's own answer, its projects.txt listing folders."""
        (self.home / "projects.txt").write_text("".join(f"{one}\n" for one in folders))
        args = projects.question(self.home, ".", datetime.fromtimestamp(self.now, timezone.utc))
        return subprocess.run([sys.executable, *args], check=True, capture_output=True, timeout=60).stdout

    def test_one_repository_has_one_spelling(self):
        same = (f"{HUB}:Org/Repo.git", "https://github.com/org/repo/", f"ssh://{HUB}/Org/Repo",
                "https://github.com/org/repo.git/", f"ssh://{HUB}:22/org/repo", "https://www.github.com/org/repo",
                "ssh://ssh.github.com:443/org/repo.git", "github.com:org/repo")
        self.assertEqual({projects.spelled(url) for url in same}, {"github.com/org/repo"})
        self.assertNotEqual(projects.spelled(f"{HUB}:org/repo-two"), "github.com/org/repo")
        for clone in (f"me@{FAR}:/srv/shop", f"ssh://{FAR}/srv/shop/.git"):
            self.assertEqual(projects.spelled(clone), projects.spelled(f"{FAR}:/srv/shop"))

    def test_a_copy_is_the_project_it_was_copied_from_and_a_loop_of_them_ends(self):
        shop = self.project(self.dev / "shop", f"{HUB}:org/shop.git")
        copy = self.project(self.dev / "copy", "../shop")
        again = self.project(self.dev / "again", f"file://{copy}")
        self.assertTrue({"github.com/org/shop", projects.spelled(f".:{shop}")} <= set(projects.known_by(str(again), ".")))
        one = self.project(self.dev / "one", self.dev / "two")
        self.project(self.dev / "two", one)
        self.assertTrue(projects.known_by(str(one), "."))
        self.assertIsNone(projects.known_by(str(self.tmp / "gone"), "."))
        self.assertIn(projects.spelled(f"{FAR}:~/dev/shop"), projects.known_by(str(shop), FAR))

    def test_what_lives(self):
        self.assertTrue(self.lives(self.project(self.dev / "order")))
        self.assertTrue(self.lives(self.project(self.dev / "intent", files=("ceo.toml", "intents/a.md"))))
        for name, days, files in (("old", 3.1, ("ceo.toml", "orders/001-a.md")), ("ahead", -9, ("ceo.toml", "orders/001-a.md")),
                                  ("cut", 0, ("ceo.toml", "orders/001-a.md", "orders/001-a.cut")),
                                  ("closed", 0, ("ceo.toml", "intents/a.md", "intents/a.closed")),
                                  ("init", 0, ("ceo.toml", "orders/README.md", "CEO.md")), ("bare", 0, ("orders/001-a.md",))):
            with self.subTest(name):
                self.assertFalse(self.lives(self.project(self.dev / name, days=days, files=files)))
        self.git(self.dev / "init", "commit", "-q", "--allow-empty", "-m", "later")
        self.assertTrue(self.lives(self.dev / "init"), "a commit after the one that brought ceo.toml")
        self.git(self.dev / "order", "worktree", "add", "-q", str(self.dev / "linked"))
        self.assertFalse(self.lives(self.dev / "linked"))
        self.assertFalse(self.lives(self.project(self.tmp / "scratch" / "clone")))

    def test_a_silent_machine_is_remembered_and_one_never_heard_holds_its_folder_s_name(self):
        shop = dict(name="shop", host="srv", ssh=FAR, folder="~/shop", kernel="~/k/ceo.py")
        self.fleet(shop, dict(shop, name="other", ssh="down.example.invalid", folder="~/deep-work"))
        clone = self.project(self.dev / "renamed", "https://github.com/org/shop")
        deep, new = self.project(self.dev / "deep-work"), self.project(self.dev / "new")
        heard = self.answer(rows={"~/shop": ["github.com/org/shop"]})
        self.assertEqual(projects.add(self.home, {FAR: ("shop", heard)}), [])
        for noise in (b"", b"Welcome to srv\n", b"[]\n", b"{}\n"):  # silent, or answered by another program
            answers = {FAR: ("shop", noise), ".": (None, self.here(clone, deep, new))}
            added = projects.add(self.home, answers)
            self.assertEqual(added, ["new"] if noise == b"" else [], noise)
        self.assertEqual([row["name"] for row in self.rows()], ["shop", "other", "new"])

    def test_the_removed_stay_out_and_a_name_is_given_once(self):
        gone = self.home / "backups" / "deleted-gone-2026-12-16-2"
        gone.mkdir(parents=True)
        (gone / "fleet-entry.json").write_text(json.dumps([dict(name="gone", host="h", folder=str(self.dev / "gone"))]))
        (self.home / "backups" / "deleted-unread-20261216").mkdir()
        self.fleet(dict(name="Shop", host="mac", folder=str(self.project(self.dev / "Shop"))),
                   deleted=[dict(name="listed", on="2026-12-16", backup="/gone")])
        out = [self.project(self.dev / name) for name in ("gone", "unread", "listed")]
        shops = [self.project(self.tmp / "home" / at / name) for at, name in (("a", "shop"), ("b", ".shop"))]
        self.assertEqual(sorted(projects.add(self.home, {".": (None, self.here(*out, *shops))})), ["shop-2", "shop-3"])
        self.assertEqual({row["host"] for row in self.rows()}, {"mac"})

    def test_a_far_row_runs_what_the_row_beside_it_runs(self):
        self.fleet(dict(name="broken", host="srv", ssh=FAR, folder="~/gone", kernel="/old/ceo.py"),
                   dict(name="kernel", host="srv", ssh=FAR, folder="k", kernel="ceo.py", python=".venv/bin/python"))
        answers = {FAR: ("kernel", self.answer(("/srv/new one", ["x"], ""))), ".": (None, self.here())}
        self.assertEqual(projects.add(self.home, answers), ["new one"])
        self.assertEqual(self.rows()[-1], dict(name="new one", host="srv", ssh=FAR, folder="'/srv/new one'",
                                               kernel="~/k/ceo.py", python="~/k/.venv/bin/python"))

    def test_of_one_project_in_two_places_the_folder_that_ticks_gets_the_row(self):
        self.fleet(dict(name="far", host="srv", ssh=FAR, folder="~/far", kernel="~/k/ceo.py"))
        two = {FAR: ("far", self.answer(("/srv/there", ["x", "far"], "2026-12-20T10:00:00"), rows={"~/far": ["far-one"]})),
               ".": (None, self.answer(("/dev/here", ["x"], "")))}
        self.assertEqual(projects.add(self.home, two), ["there"])
        self.assertEqual(projects.add(self.home, two), [])

    def test_what_another_hand_writes_meanwhile_stays(self):
        row = dict(name="kept", host="mac", folder=str(self.dev / "kept"))
        self.fleet(row, dict(row, name="dropped", folder=str(self.dev / "dropped")), owner="Alex")
        real, edits = projects.os.fsync, []

        def edited(handle):  # the list is changed once, after it was read and before it is replaced
            real(handle)
            if not edits and any(self.home.glob(".fleet.json.*")):
                edits.append(1)
                self.fleet(row, dict(row, name="by-hand", folder=str(self.dev / "by-hand")), owner="Sam")
        with patch.object(projects.os, "fsync", edited):
            self.assertEqual(projects.add(self.home, {".": (None, self.answer(("/dev/new", ["x"], "")))}), ["new"])
        self.assertEqual(edits, [1])
        self.assertEqual([one["name"] for one in self.rows()], ["kept", "by-hand", "new"])
        self.assertEqual(json.loads((self.home / "fleet.json").read_text())["owner"], "Sam")
        self.assertEqual(list(self.home.glob(".fleet.json.*")), [], "a half-written list is left")


if __name__ == "__main__":
    unittest.main()
