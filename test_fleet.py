"""The board pull, tools/fleet.py, run as its job runs it: a subprocess over scratch projects, each a git repository
with one commit, under a scratch CEO_HOME, with stand-ins for ssh, scp and launchctl first on PATH, so no real host
and no launchd is ever reached."""
import fcntl
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import fleet

ROOT = Path(__file__).resolve().parent
TOOL = ROOT / "tools" / "fleet.py"
OPTIONS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
LOGGED = '''import json, os, shutil, subprocess, sys
from pathlib import Path
with open(os.environ["FLEET_LOG"], "a") as log:
    log.write(json.dumps([Path(sys.argv[0]).name, *sys.argv[1:]]) + "\\n")
'''
# A host named down.* refuses; any other runs the command in $FLEET_THERE, as its home, as a login there would.
SSH = LOGGED + '''args = sys.argv[1:]
while args[0] == "-o":
    args = args[2:]
if args[0].startswith("down."):
    sys.stderr.write(f"ssh: connect to host {args[0]} port 22: Connection refused\\n")
    sys.exit(255)
there = os.environ["FLEET_THERE"]
sys.exit(subprocess.run(["sh", "-c", " ".join(args[1:])], cwd=there, env=dict(os.environ, HOME=there)).returncode)
'''
SCP = LOGGED + '''args, files = sys.argv[1:], []
while len(args) > 1:
    if args[0] in ("-q", "-o"):
        args = args[1 + (args[0] == "-o"):]
    else:
        files.append(args.pop(0))
host, folder = args[0].split(":", 1)
if host.startswith("down."):
    sys.exit(f"ssh: connect to host {host} port 22: Connection refused")
for file in files:
    shutil.copy(file, Path(os.environ["FLEET_THERE"], folder))
'''


def told(data):
    """A status file's bytes as its kernel printed them: without the `check` the pull adds last."""
    head, sep, _ = data.rpartition(b',\n  "check": ')
    return (head if sep else data.rstrip()[:-1].rstrip()) + b"}"


class Fleet(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name).resolve()
        self.home, self.there, self.log = self.tmp / "home", self.tmp / "there", self.tmp / "commands.jsonl"
        self.board, stand_ins = self.home / "board", self.tmp / "bin"
        stand_ins.mkdir()
        self.there.mkdir()
        for name, body in (("ssh", SSH), ("scp", SCP), ("launchctl", LOGGED)):
            (stand_ins / name).write_text(f"#!{sys.executable}\n{body}")
            (stand_ins / name).chmod(0o755)
        (stand_ins / "python3").symlink_to(sys.executable)  # the python3 a host's PATH gives, this one
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.env.update(CEO_HOME=str(self.home), FLEET_LOG=str(self.log), FLEET_THERE=str(self.there),
                        CLAUDE_CONFIG_DIR=str(self.tmp / "claude"),  # no notebook of the owner's Claude Code
                        PATH=f"{stand_ins}{os.pathsep}{os.environ.get('PATH', '')}", PYTHONDONTWRITEBYTECODE="1")
        self.written = None
        # In-process pulls read fleet.json from os.environ's CEO_HOME, never an inherited one's (order 854's proof leaves one)
        patched = patch.dict(os.environ, CEO_HOME=str(self.home))
        patched.start()
        self.addCleanup(patched.stop)

    def git(self, path, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=path,
                              env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def project(self, path):
        path.mkdir(parents=True)
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "base"]):
            self.git(path, *args)
        return path

    def status_file(self, name, **more):
        """A status file of name, as the kernel's own board command writes one, with more's keys put in."""
        if self.written is None:
            self.written = json.loads(subprocess.run(
                [sys.executable, "-B", str(ROOT / "ceo.py"), "board", "--name", "kept", "--host", "old"],
                cwd=self.project(self.tmp / "kept"), env=self.env, check=True, capture_output=True, timeout=60).stdout)
        return (json.dumps({**self.written, "ceo": name, **more}, indent=2) + "\n").encode()

    def fake(self, name, body):
        """A python that is not one: whatever it is asked, it runs body."""
        path = self.tmp / f"{name}.sh"
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)
        return str(path)

    def run_tool(self, *args, env=None):
        done = subprocess.run([sys.executable, "-B", str(TOOL), *args], cwd=self.tmp, env=env or self.env,
                              capture_output=True, text=True, timeout=300)
        return done, (done.stdout + done.stderr).splitlines()

    def pull(self, fleet):
        self.home.mkdir(exist_ok=True)
        (self.home / "fleet.json").write_text(json.dumps(fleet))
        return self.run_tool("pull")

    def commands(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def said(self, lines, name):
        """What the pull said of name's status file: the line on the tokens drawer is test_tokens.py's to count."""
        return [line for line in lines if line.startswith(f"{name}: ")
                and not line.startswith(f"{name}: its tokens were not read: ")]

    def test_group_signal_retries_transient_denial_and_keeps_persistent_errors(self):
        denied = PermissionError(1, "denied")
        for eventual, exists in ((None, True), (ProcessLookupError(), False)):
            with self.subTest(exists=exists), \
                 patch.object(fleet.os, "killpg", side_effect=[denied, eventual]), \
                 patch.object(fleet.time, "sleep"):
                self.assertEqual(fleet.signal_group(123, fleet.signal.SIGKILL), exists)
        with patch.object(fleet.os, "killpg", side_effect=denied), \
             patch.object(fleet.time, "monotonic", side_effect=range(100)), \
             patch.object(fleet.time, "sleep"), self.assertRaises(PermissionError):
            fleet.signal_group(123, fleet.signal.SIGKILL)

    def test_timeout_stops_a_descendant_that_ignores_term_and_redirects_output(self):
        child = self.tmp / "child.py"
        child.write_text('''import fcntl, signal, time
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)
with open("child-lock", "w") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    Path("ready").touch()
    deadline = time.monotonic() + 60
    while not Path("release").exists() and time.monotonic() < deadline:
        time.sleep(.02)
    if Path("release").exists():
        Path("continued").touch()
''')
        parent = ("import subprocess, sys; subprocess.run(sys.argv[1:], "
                  "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)")
        with (self.tmp / "child-lock").open("a") as lock:
            def stopped():
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return False
                fcntl.flock(lock, fcntl.LOCK_UN)
                return True

            try:
                answer = fleet.attempt([sys.executable, "-B", "-c", parent,
                                        sys.executable, "-B", str(child)], self.tmp, 5)
                self.assertTrue((self.tmp / "ready").exists(), "the child never reached its wait loop")
                ended = stopped()
            finally:
                (self.tmp / "release").touch()
                deadline = time.monotonic() + 30
                while not stopped() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(stopped(), "the scratch child did not finish before cleanup")
        self.assertEqual(answer, (b"", "timed out after 5 s"))
        self.assertTrue(ended, "the descendant still held its lock after the timeout returned")
        self.assertFalse((self.tmp / "continued").exists(), "the descendant wrote after the timeout returned")

    def test_each_ceo_is_pulled_or_keeps_its_last_good_file_and_says_why(self):
        shop = self.project(self.tmp / "shop")
        self.project(self.there / "blog")
        shops = self.tmp / "shop-file.json"
        shops.write_bytes(self.status_file("shop"))
        failing = {  # each one's python, and what its line says
            "half": (self.fake("half", """printf '{"ceo": "half", "status": {'"""), "not JSON"),
            "deep": (self.fake("deep", "printf '%*s' 100000 '' | tr ' ' '['"), "not JSON"),  # past what json nests
            "bare": (self.fake("bare", """echo '{"ceo": "bare"}'"""), "not a status file of bare"),
            "other": (self.fake("other", f"cat '{shops}'"), "not a status file of other: it is shop's"),
            "loud": (self.fake("loud", "echo first >&2; echo '  last   words' >&2; exit 3"), "exited 3: last words"),
            # its child holds the output open: only stopping the whole group ends it
            "slow": (self.fake("slow", "sleep 300 & wait"), "timed out after 30 s"),
            "lost": (sys.executable, f"could not start: No such file or directory: {self.tmp / 'gone'}")}
        ceos = [dict(name=name, host="lab", folder=str(self.tmp / "gone" if name == "lost" else shop), python=python)
                for name, (python, _) in failing.items()]
        ceos += [dict(name="gone", host="far", ssh="down.example.com", folder="~/gone", kernel="~/k/ceo.py"),
                 dict(name="shop", host="lab", folder=str(shop)),
                 dict(name="blog", host="far", ssh="blog.example.com", folder="~/blog", python=sys.executable,
                      kernel=str(ROOT / "ceo.py"))]
        self.board.mkdir(parents=True)
        older = self.git(shop, "rev-parse", "main")  # an older one, of a commit before shop's main, to be replaced
        self.git(shop, "commit", "-q", "--allow-empty", "-m", "next")
        (self.board / "shop.json").write_bytes(self.status_file("shop", main=older))
        kept = {name: self.status_file(name) for name in [*failing, "gone"]}
        for name, data in kept.items():
            (self.board / f"{name}.json").write_bytes(data)
        started = time.monotonic()
        done, lines = self.pull(dict(timeout=30, ceos=ceos, copies=[
            dict(ssh="down.example.com", folder=".ceo/board"), dict(ssh="board.example.com", folder=".ceo/board")]))
        self.assertEqual(done.returncode, 0, lines)
        self.assertLess(time.monotonic() - started, 150, "a CEO past its time limit held up the pull")
        for name, host in (("shop", "lab"), ("blog", "far")):
            found = json.loads((self.board / f"{name}.json").read_text(encoding="utf-8"))
            self.assertEqual((found["ceo"], found["host"]), (name, host))
            self.assertEqual(self.said(lines, name), [])
        for name, data in kept.items():
            self.assertEqual((self.board / f"{name}.json").read_bytes(), data, f"{name}'s last good file was replaced")
            self.assertEqual(len(self.said(lines, name)), 1, lines)
            self.assertTrue(self.said(lines, name)[0].startswith(f"{name}: kept the last file: "), lines)
        for name, (_, why) in failing.items():
            self.assertEqual(self.said(lines, name), [f"{name}: kept the last file: {why}"])
        self.assertEqual(self.said(lines, "gone"), [
            "gone: kept the last file: exited 255: ssh: connect to host down.example.com port 22: Connection refused"])
        there = f"cd ~/blog && {sys.executable} {ROOT / 'ceo.py'} board --name blog --host far"
        self.assertIn(["ssh", *OPTIONS, "blog.example.com", there], self.commands())
        self.assertTrue(lines[-1].startswith("fleet: ") and lines[-1].endswith(": 2 of 10 CEOs pulled, 10 status files"))
        names = [ceo["name"] for ceo in ceos]
        self.assertEqual(sorted(path.name for path in self.board.iterdir()), sorted(f"{name}.json" for name in names),
                         "a half-written file is left, or a page is made")
        # A failed copy says so, and the next one still gets every status file.
        self.assertEqual([line for line in lines if line.startswith("copy")], [
            "copy to down.example.com:.ceo/board failed: exited 255: ssh: connect to host down.example.com port 22: "
            "Connection refused"])
        self.assertIn(["ssh", *OPTIONS, "board.example.com", "mkdir -p .ceo/board"], self.commands())
        copied = self.there / ".ceo" / "board"
        self.assertEqual(sorted(path.name for path in copied.iterdir()), sorted(f"{name}.json" for name in names))
        for name in names:
            self.assertEqual((copied / f"{name}.json").read_bytes(), (self.board / f"{name}.json").read_bytes())

    def test_a_clone_that_has_not_fetched_the_commit_the_file_holds_keeps_that_file_and_is_named(self):
        # Bug 193: a far clone made two commits before the one the board's file holds, with no remote to fetch it from.
        current, stale = self.project(self.tmp / "current"), self.there / "stale"
        self.git(self.tmp, "clone", "-q", "--no-hardlinks", str(current), str(stale))
        self.git(stale, "remote", "remove", "origin")
        older = self.git(stale, "rev-parse", "main")
        for message in ("one", "two"):
            self.git(current, "commit", "-q", "--allow-empty", "-m", message)
        newer = self.git(current, "rev-parse", "main")
        lacks = subprocess.run(["git", "cat-file", "-e", f"{newer}^{{commit}}"], cwd=stale, env=self.env,
                               capture_output=True)
        self.assertNotEqual(lacks.returncode, 0, "the stale clone holds the newer commit")
        here = dict(name="shop", host="lab", folder=str(current))
        far = dict(name="shop", host="lab", ssh="far.example.com", folder="~/stale", python=sys.executable,
                   kernel=str(ROOT / "ceo.py"))

        def pull(entry, why=""):
            done, lines = self.pull(dict(ceos=[entry]))
            said = self.said(lines, "shop")
            self.assertEqual(done.returncode, 0, lines)
            self.assertEqual(len(said), bool(why), lines)
            self.assertTrue(not why or said[0].startswith(f"shop: kept the last file: {why}"), lines)
            return json.loads((self.board / "shop.json").read_bytes())["main"]

        self.assertEqual(pull(here), newer)
        published = (self.board / "shop.json").read_bytes()
        unknown = "{} counted {}, not shown newer than the {} that file holds: git exited 128"
        self.assertEqual(pull(far, unknown.format("far.example.com:~/stale", older[:12], newer[:12])), newer)
        self.assertEqual((self.board / "shop.json").read_bytes(), published, "a stale clone rolled the board back")
        ask = f"git -C ~/stale merge-base --is-ancestor {older} {newer}"
        self.assertIn(["ssh", *OPTIONS, "far.example.com", ask], self.commands(), "not asked in the far folder")
        self.git(stale, "fetch", "-q", str(current), "main")  # it knows the newer commit now; its main stays behind
        behind = f"far.example.com:~/stale counted {older[:12]}, older than the {newer[:12]} that file holds"
        self.assertEqual(pull(far, behind), newer)
        self.git(stale, "merge", "-q", "--ff-only", "FETCH_HEAD")
        self.git(stale, "commit", "-q", "--allow-empty", "-m", "three")
        ahead = self.git(stale, "rev-parse", "main")
        self.assertEqual(pull(far), ahead)  # a descendant of the commit the file holds replaces it
        self.assertEqual(pull(here, unknown.format(f"lab:{current}", newer[:12], ahead[:12])), ahead)

    def test_only_a_folder_that_knows_both_commits_and_finds_no_ancestor_lets_the_file_be_replaced(self):
        entry, counted, last = dict(name="shop", host="lab", ssh="far", folder="~/shop"), "a" * 40, "b" * 40
        for said, why in (("exited 1", None), ("exited 1: Warning: Permanently added 'far' to known hosts.", None),
                          (None, "older than the bbbbbbbbbbbb that file holds"),
                          ("exited 128: fatal: Not a valid commit name " + last, "not shown newer than the bbbbbbbbbbbb"),
                          ("exited 10", "not shown newer"), ("exited 255: ssh: connect to host far", "not shown newer"),
                          ("timed out after 30 s", "not shown newer"), ("ended by signal 9", "not shown newer")):
            with self.subTest(said=said), patch.object(fleet, "attempt", return_value=(b"", said)) as attempt:
                found = fleet.behind(entry, counted, last, 30)
                self.assertEqual(found, why) if why is None else self.assertIn(why, found)
                self.assertTrue(why is None or found.startswith("far:~/shop counted aaaaaaaaaaaa, "), found)
                self.assertTrue(why is None or said is None or found.endswith(f"that file holds: git {said}"), found)
                attempt.assert_called_once()
        for one, other in ((counted, counted), (counted, None), (None, last), ("main", last), (counted, "b" * 12)):
            with patch.object(fleet, "attempt") as attempt:
                self.assertIsNone(fleet.behind(entry, one, other, 30))
                attempt.assert_not_called()

    def test_a_ceo_file_that_is_no_status_file_is_said_kept_and_never_copied(self):
        shop = self.project(self.tmp / "shop")
        broken = self.fake("broken", "exit 1")
        self.board.mkdir(parents=True)
        (self.board / "junk.json").write_text("{")  # as a pull that only checked for a non-empty file kept one
        done, lines = self.pull(dict(ceos=[dict(name="new", host="lab", folder=str(shop), python=broken),
                                           dict(name="junk", host="lab", folder=str(shop), python=broken),
                                           dict(name="shop", host="lab", folder=str(shop))],
                                     copies=[dict(ssh="board.example.com", folder=".ceo/board")]))
        self.assertEqual(done.returncode, 0, lines)
        self.assertEqual(self.said(lines, "new"), ["new: has no file yet: exited 1"])
        self.assertEqual(self.said(lines, "junk"), ["junk: kept the last file: exited 1",
                                                    "junk: its file is kept and not copied: not JSON"])
        self.assertTrue(lines[-1].endswith(": 1 of 3 CEOs pulled, 1 status files"), lines)
        self.assertEqual((self.board / "junk.json").read_text(), "{")
        self.assertFalse((self.board / "new.json").exists())
        self.assertEqual([path.name for path in (self.there / ".ceo" / "board").iterdir()], ["shop.json"])
        self.assertFalse((self.board / "index.html").exists())

    def test_overlapping_pull_is_refused_across_processes_but_other_destinations_run(self):
        self.board.mkdir(parents=True)
        captured, release, response = (self.tmp / name for name in ("captured", "release", "response.json"))
        response.write_bytes(self.status_file("shop"))
        entry = dict(name="shop", host="lab", folder=str(self.tmp), python=self.fake("held",
                     f"touch '{captured}'\nwhile [ ! -e '{release}' ]; do sleep .02; done\ncat '{response}'"))
        script = ("import json, sys; from pathlib import Path; from tools import fleet; "
                  "print(fleet.pull_one(json.loads(sys.argv[1]), Path(sys.argv[2]), 60))")
        with subprocess.Popen([sys.executable, "-B", "-c", script, json.dumps(entry), str(self.board)],
                              cwd=ROOT, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) as older:
            try:
                deadline = time.monotonic() + 30
                while not captured.exists() and older.poll() is None and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(captured.exists(), "the first pull never captured its response")
                with patch.object(fleet, "attempt", return_value=(response.read_bytes(), None)) as attempt:
                    self.assertEqual(fleet.pull_one(entry, self.board, 30), "pull already running")
                    attempt.assert_not_called()
                    attempt.return_value = (self.status_file("blog"), None)
                    self.assertIsNone(fleet.pull_one(dict(entry, name="blog"), self.board, 30))
                    self.assertEqual(told((self.board / "blog.json").read_bytes()), told(self.status_file("blog")))
                    elsewhere = self.tmp / "elsewhere"
                    elsewhere.mkdir()
                    attempt.return_value = (response.read_bytes(), None)
                    self.assertIsNone(fleet.pull_one(entry, elsewhere, 30))
                    self.assertEqual(told((elsewhere / "shop.json").read_bytes()), told(response.read_bytes()))
            finally:
                release.touch()
                out, err = older.communicate(timeout=90)
        self.assertEqual((older.returncode, out.strip(), err), (0, "None", ""))
        self.assertEqual(told((self.board / "shop.json").read_bytes()), told(response.read_bytes()))
        newer = json.dumps({**json.loads(response.read_bytes()), "host": "new"}).encode()
        with patch.object(fleet, "attempt", return_value=(newer, None)):
            self.assertIsNone(fleet.pull_one(entry, self.board, 30))
        self.assertEqual(told((self.board / "shop.json").read_bytes()), told(newer))

    def test_retargeted_board_keeps_the_newer_wave_and_signed_map(self):
        previous, current = self.tmp / "previous", self.tmp / "current"
        previous.mkdir()
        current.mkdir()
        self.home.mkdir()
        self.board.symlink_to(previous, target_is_directory=True)
        snapshots = []
        for numbers in (("901",), ("901", "902")):
            orders = [dict(number=number) for number in numbers]
            stage = dict(orders=orders, plans=[dict(plan="plans/wave.md", orders=len(orders))])
            snapshots.append(json.dumps(dict(ceo="shop", host="lab", status={}, wave=dict(orders=orders),
                                            maps=[dict(intent="intents/work.md", stages=[stage])])).encode())
        old, new = snapshots
        entry = dict(name="shop", host="lab", folder=str(self.tmp), python=sys.executable)

        def collect_old(*args):
            replacement = self.home / "next-board"
            replacement.symlink_to(current, target_is_directory=True)
            replacement.replace(self.board)
            with patch.object(fleet, "attempt", return_value=(new, None)):
                self.assertIsNone(fleet.pull_one(entry, self.board, 30))
            self.assertEqual(told((self.board / "shop.json").read_bytes()), told(new))
            return old, None

        with patch.object(fleet, "attempt", side_effect=collect_old):
            self.assertIsNone(fleet.pull_one(entry, self.board, 30))
        self.assertEqual(told((self.board / "shop.json").read_bytes()), told(new))
        self.assertEqual(told((previous / "shop.json").read_bytes()), told(old))

    def test_replaced_board_directory_keeps_the_newer_wave_and_signed_map(self):
        snapshots = []
        for numbers in (("901",), ("901", "902")):
            orders = [dict(number=number) for number in numbers]
            stage = dict(orders=orders, plans=[dict(plan="plans/wave.md", orders=len(orders))])
            snapshots.append(json.dumps(dict(ceo="shop", host="lab", status={}, wave=dict(orders=orders),
                                            maps=[dict(intent="intents/work.md", stages=[stage])])).encode())
        old, new = snapshots
        entry = dict(name="shop", host="lab", folder=str(self.tmp), python=sys.executable)
        replace = os.replace
        for boundary in ("collection", "publication"):
            with self.subTest(boundary=boundary):
                root = self.tmp / boundary
                board, previous, current = (root / name for name in ("board", "previous", "current"))
                board.mkdir(parents=True)
                current.mkdir()
                moved = False

                def move_board():
                    nonlocal moved
                    moved = True
                    board.rename(previous)
                    board.symlink_to(current, target_is_directory=True)
                    with patch.object(fleet, "attempt", return_value=(new, None)):
                        self.assertIsNone(fleet.pull_one(entry, board, 30))
                    self.assertEqual(told((current / "shop.json").read_bytes()), told(new))

                def collect_old(*args):
                    if boundary == "collection":
                        move_board()
                    return old, None

                def publish(*args, **kwargs):
                    if boundary == "publication" and not moved:
                        move_board()
                    return replace(*args, **kwargs)

                with patch.object(fleet, "attempt", side_effect=collect_old), \
                        patch.object(fleet.os, "replace", side_effect=publish):
                    self.assertIsNone(fleet.pull_one(entry, board, 30))
                self.assertTrue(moved, "the board replacement never ran")
                self.assertEqual(told((board / "shop.json").read_bytes()), told(new))
                self.assertEqual(told((previous / "shop.json").read_bytes()), told(old))
                for folder in (previous, current):
                    self.assertEqual([path.name for path in folder.iterdir()], ["shop.json"])

    def test_failed_pull_releases_its_destination_for_the_next_pull(self):
        self.board.mkdir(parents=True)
        entry = dict(name="shop", host="lab", folder=str(self.tmp), python=sys.executable)
        good = self.status_file("shop")
        for answer in ((b"", "exited 1"), (b"{", None)):
            with self.subTest(answer=answer), patch.object(fleet, "attempt", return_value=answer):
                self.assertIsNotNone(fleet.pull_one(entry, self.board, 30))
            with patch.object(fleet, "attempt", return_value=(good, None)):
                self.assertIsNone(fleet.pull_one(entry, self.board, 30))
        with patch.object(fleet, "attempt", return_value=(good, None)):
            with patch.object(fleet, "write_whole", side_effect=PermissionError(13, "denied")):
                self.assertEqual(fleet.pull_one(entry, self.board, 30), "could not be written: denied")
            self.assertIsNone(fleet.pull_one(entry, self.board, 30))

    def test_a_relative_ceo_home_is_taken_from_where_the_pull_runs(self):
        shop = self.project(self.tmp / "shop")
        self.home.mkdir()
        (self.home / "fleet.json").write_text(json.dumps(dict(
            ceos=[dict(name="shop", host="lab", folder=str(shop))],
            copies=[dict(ssh="board.example.com", folder=".ceo/board")])))
        done, lines = self.run_tool("pull", env=dict(self.env, CEO_HOME=self.home.name))  # it runs in self.tmp
        self.assertEqual(done.returncode, 0, lines)
        self.assertEqual(json.loads((self.board / "shop.json").read_text(encoding="utf-8"))["ceo"], "shop")
        self.assertEqual((self.there / ".ceo" / "board" / "shop.json").read_bytes(),
                         (self.board / "shop.json").read_bytes())

    def test_with_no_status_file_it_fails(self):
        done, lines = self.pull(dict(ceos=[dict(name="new", host="lab", folder=str(self.tmp),
                                                python=self.fake("broken", "exit 1"))]))
        self.assertNotEqual(done.returncode, 0, lines)
        self.assertEqual(lines[0], "new: has no file yet: exited 1")
        self.assertIn("has a status file", lines[-1])
        self.assertEqual(list(self.board.iterdir()), [])

    def test_a_fleet_file_it_cannot_pull_from_stops_it_before_anything(self):
        shop = dict(name="shop", host="lab", folder=str(self.tmp))
        cases = {"missing": None, "not JSON": "{", "no CEO": {"ceos": []},
                 "no folder": {"ceos": [{"name": "shop", "host": "lab"}]},
                 "ssh with no kernel": {"ceos": [{**shop, "ssh": "blog.example.com"}]},
                 "a name twice": {"ceos": [shop, shop]}, "a path for a name": {"ceos": [{**shop, "name": "../x"}]},
                 "a NUL in a folder": {"ceos": [{**shop, "folder": "a\0b"}]},
                 "no time limit": {"timeout": 0, "ceos": [shop]},
                 "a copy with no folder": {"ceos": [shop], "copies": [{"ssh": "board.example.com"}]}}
        for case, fleet in cases.items():
            with self.subTest(case):
                shutil.rmtree(self.home, ignore_errors=True)
                if fleet is not None:
                    self.home.mkdir()
                    (self.home / "fleet.json").write_text(fleet if isinstance(fleet, str) else json.dumps(fleet))
                done, lines = self.run_tool("pull")
                self.assertNotEqual(done.returncode, 0, lines)
                self.assertEqual(len(lines), 1, lines)
                self.assertIn(str(self.home / "fleet.json"), lines[0])
                self.assertIn("tools/fleet.example.json", lines[0])
                self.assertFalse(self.board.exists())
        self.assertEqual(self.commands(), [], "a command ran")

    def test_install_writes_the_thirty_second_job_and_never_loads_it(self):
        agents = self.tmp / "Library" / "LaunchAgents"
        done, lines = self.run_tool("install", str(agents))
        self.assertEqual(done.returncode, 0, lines)
        log = str(self.board / "fleet.log")
        self.assertEqual(plistlib.loads((agents / "ceo-kernel.fleet.plist").read_bytes()), dict(
            Label="ceo-kernel.fleet", ProgramArguments=[os.path.abspath(sys.executable), str(TOOL), "pull", "--scheduled"],
            StartInterval=30, EnvironmentVariables={"CEO_HOME": str(self.home)}, StandardOutPath=log,
            StandardErrorPath=log))
        self.assertEqual(lines[-1], f"launchctl bootstrap gui/$(id -u) {agents / 'ceo-kernel.fleet.plist'}")
        self.assertTrue(self.board.is_dir(), "launchd would have no folder to log in")
        self.assertEqual(self.commands(), [], "launchctl ran")

    def test_the_example_is_a_working_fleet(self):
        stranger = self.tmp / "stranger"  # the home of whoever cloned the kernel; FLEET_THERE is the server's
        self.project(stranger / "dev" / "shop")
        self.project(self.there / "dev" / "blog")
        (self.there / "ceo-kernel").symlink_to(ROOT)
        self.home.mkdir()
        shutil.copy(ROOT / "tools" / "fleet.example.json", self.home / "fleet.json")
        done, lines = self.run_tool("pull", env=dict(self.env, HOME=str(stranger)))
        self.assertEqual(done.returncode, 0, lines)
        self.assertEqual(len(lines), 1, lines)
        for name, host in (("shop", "laptop"), ("blog", "server")):
            found = json.loads((self.board / f"{name}.json").read_text(encoding="utf-8"))
            self.assertEqual((found["ceo"], found["host"]), (name, host))
            self.assertTrue((self.there / ".ceo" / "board" / f"{name}.json").is_file())


if __name__ == "__main__":
    unittest.main()
