"""An idle wake hands its CEO this project's book and the roll call, beside the quoted records: each a reading, or one
line saying which reading is missing and why; the wake goes out either way, and neither reading reaches git.

Each test runs the real tick's idle wake in a scratch project, with a stand-in CEO command that saves its brief, as
test_idle_intent does, against a scratch $CEO_HOME whose list of projects and status files the test writes."""
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from test_ceo import order_text
from test_tick import TickCase
from tools import wake

ROOT = Path(__file__).resolve().parent
SAID = "The book is short of a roll-call reading."
SENTENCE = "Stage 1 is half built; the roll call decides the rest."
SECRETS = ("orchard-secret", "harbor-secret")  # other projects: private, handed only in the wake's input


def book(sentence):
    return {"percent": 50, "built": 1, "total": 2, "says": {"text": sentence, "at": "2026-12-13T02:00:00+00:00"},
            "age": {"commits_since": 2, "merged_since": 1}, "needs": [], "missing": [],
            "intents": [{"intent": "intents/stage-1.md", "title": "Stage 1", "state": "building", "built": 1, "total": 2,
                         "merged": 1, "planned": 2, "steps": [{"key": "#p1", "text": "The first step", "state": "built"},
                                               {"key": "#p2", "text": "The second step", "state": "stuck",
                                                "why": "unfinished"}]}],
            "fixes": {"built": 0, "building": 0, "stuck": 0}}


class WakeReadsTheBook(TickCase):
    def setUp(self):
        super().setUp()
        self.home = Path(self.env["CEO_HOME"])
        ago = time.time() - 40 * 60  # the intent and its spent plan were filed 40 minutes ago
        for path, text in (("intents/stage-1.md", "# Stage 1\n\nOutcome: the bell rings less.\n"),
                           ("plans/stage-1.md", "# Stage 1\n- orders/001-first.md — The first step.\n"),
                           ("orders/001-first.md", order_text("test -f built", title="The first step")),
                           ("orders/001-first.cut", "Spent.\n")):
            (self.repo / path).parent.mkdir(exist_ok=True)
            (self.repo / path).write_text(text)
        self.mark, self.brief = self.tmp / "ceo-started", self.tmp / "ceo-brief"
        (script := self.tmp / "ceo-stub.py").write_text(
            f"import sys\nbrief = sys.stdin.read()\nopen({str(self.mark)!r}, 'a').write('+')\n"
            f"open({str(self.brief)!r}, 'w').write(brief)\n"
            f"print({json.dumps(json.dumps({'decision': 'file', 'reason': SAID}))})\n")
        with open(self.repo / "ceo.toml", "a") as conf:
            conf.write(f"ceo = {json.dumps(shlex.join([sys.executable, str(script)]))}\n")
        when = datetime.fromtimestamp(ago, timezone.utc).isoformat()
        for args in (["add", "-A"], ["commit", "-qm", "an open intent, its one order spent"]):
            subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True,
                           env={**self.env, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when})

    def fleet(self, *names, board=True):
        """The host's list of projects, this one as shop when named, and a fresh status file for each named but the
        last, which no reading has reached."""
        folders = {"shop": str(self.repo)}
        self.home.mkdir(exist_ok=True)
        (self.home / "fleet.json").write_text(json.dumps({"ceos": [
            {"name": name, "host": "here", "folder": folders.get(name, str(self.tmp / name))} for name in names]}))
        if board:
            (self.home / "board").mkdir(exist_ok=True)
            at = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
            for name in names[:-1]:
                (self.home / "board" / f"{name}.json").write_text(json.dumps(
                    {"ceo": name, "host": "here", "time": at, "book": book(SENTENCE if name == "shop" else
                                                                            f"{name} keeps its book.")}))

    def woken(self):
        """The quoted records of the one wake one tick hands the CEO, once it has answered."""
        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        for folder in (self.repo / ".ceo" / "decisions").glob("*"):
            self.wait_for((folder / "applied.json").exists, "the woken CEO answered", timeout=120)
        self.assertEqual(self.mark.read_text(), "+", "the CEO was not woken exactly once")
        self.assertIn(SAID, self.git("show", "main:decisions.md"), "the woken CEO's answer was not saved")
        brief = self.brief.read_text(encoding="utf-8")
        self.assertIn("File the next order under the intent", brief)
        return json.loads(brief.split("\nQuoted records:\n", 1)[1])

    def run_tool(self, name, given=""):
        done = subprocess.run([sys.executable, str(ROOT / "tools" / name)], input=given, env=self.env,
                              capture_output=True, text=True, timeout=60, cwd=self.repo)
        return done.stdout.rstrip()

    def one_line(self, records, name, start, *says):
        text = records[name]
        self.assertEqual(len(text.splitlines()), 1, text)
        self.assertTrue(text.startswith(start), text)
        for said in says:
            self.assertIn(said, text)

    def test_an_idle_wake_is_handed_the_book(self):
        self.fleet("shop", *SECRETS)
        records = self.woken()
        self.assertIn("intents/stage-1.md", records, "the wake lost its other records")
        handed = records[wake.BOOK]
        printed = self.run_tool("hand.py", json.dumps({"cwd": str(self.repo)}))
        ages = re.compile(r", [0-9]+ minutes ago\)")  # the one part that moves between the wake and this reading
        self.assertEqual(ages.sub(")", handed), ages.sub(")", printed), "not the book the hand-off prints a CEO chat")
        for said in ("# The book of shop, as the owner's app prints it", "from this book alone, never from memory",
                     f'The sentence: "{SENTENCE}"', "Merged: 1 of 2 orders.",
                     "#p2 The second step: no order that finishes it is at work"):
            self.assertIn(said, handed)

    def test_an_idle_wake_is_handed_the_roll_call(self):
        self.fleet("shop", *SECRETS)
        records = self.woken()
        handed = records[wake.ROLL]
        self.assertEqual(handed, self.run_tool("rollcall.py"), "not the roll call tools/rollcall.py reads")
        self.assertEqual(handed.splitlines(), ["shop: keeps the book", "orchard-secret: keeps the book",
                                               "harbor-secret: not reached (last reading: never)",
                                               "2 of 3 projects keep the book"])

    def test_a_reading_that_cannot_be_taken_is_said_in_one_line(self):
        book_line, roll = "This project's book is not read: ", "The roll call is not read: "
        fleet = lambda: self.home / "fleet.json"  # in the scratch project of each case
        with self.subTest("a project with no book"):
            self.fleet(*SECRETS)
            records = self.woken()
            self.one_line(records, wake.BOOK, book_line, f"tools/hand.py printed nothing for {self.repo}",
                          f"{fleet()} names no project in that folder")
            self.assertIn("1 of 2 projects keep the book", records[wake.ROLL])
        with self.subTest("a roll call that fails"):
            self.setUp()  # a fresh scratch project: an idle spell wakes its CEO once
            self.fleet("shop", *SECRETS, board=False)
            records = self.woken()
            board = self.home / "board"
            self.one_line(records, wake.ROLL, roll, f"rollcall: {board}: No such file or directory")
            self.one_line(records, wake.BOOK, book_line + "tools/hand.py handed no book: ",
                          f"The book of shop: no status file has been pulled to {board} yet.")
        with self.subTest("a host with no list of projects"):
            self.setUp()
            records = self.woken()
            self.one_line(records, wake.BOOK, book_line, f"there is no list of projects at {fleet()}")
            self.one_line(records, wake.ROLL, roll, f"rollcall: {fleet()}: No such file or directory")
        with self.subTest("a reading that takes longer than 20 seconds"):
            self.setUp()
            self.fleet("shop", *SECRETS)
            slow, pid = self.tmp / "slow", self.tmp / "roll-call-pid"
            slow.mkdir()
            (slow / "sitecustomize.py").write_text(  # only the roll call, of every Python the tick starts, hangs
                f"import os, sys, time\nif os.path.basename(sys.argv[0]) == 'rollcall.py':\n"
                f"    open({str(pid)!r}, 'w').write(str(os.getpid()))\n    time.sleep(600)\n")
            self.env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(slow), self.env.get("PYTHONPATH"))))
            self.addCleanup(lambda: pid.exists() and self.alive(int(pid.read_text())) and os.kill(
                int(pid.read_text()), signal.SIGKILL))
            began = time.monotonic()
            records = self.woken()
            self.assertGreaterEqual(time.monotonic() - began, 20, "the roll call was not given its 20 seconds")
            self.one_line(records, wake.ROLL, roll, "tools/rollcall.py took longer than 20 seconds")
            self.assertIn(f'The sentence: "{SENTENCE}"', records[wake.BOOK], "the book waited on the roll call")
            self.assertFalse(self.alive(int(pid.read_text())), "the roll call outlived the wake")

    def unbooked(self, name, *book):
        """name's pulled status file without its book, or with book[0], which is no book, in its place."""
        path = self.home / "board" / f"{name}.json"
        status = json.loads(path.read_text())
        del status["book"]
        path.write_text(json.dumps({**status, **({"book": book[0]} if book else {})}))

    def test_a_status_file_that_holds_no_book_is_said_in_one_line(self):
        # A pulled status file that holds no book (its kernel copy older than the book) once handed the wake the
        # hand-off's two-line placeholder: every project with no book is one line saying which reading and why.
        start, older = ("This project's book is not read: tools/hand.py handed no book: ",
                        "Its status file holds no book: its kernel copy is older than the book")
        header = "The book of shop, as the owner's app prints it (written by here at "
        with self.subTest("a status file with no book field"):
            self.fleet("shop", *SECRETS)
            self.unbooked("shop")
            records = self.woken()
            self.one_line(records, wake.BOOK, start + header, older)
            self.assertIn("1 of 3 projects keep the book", records[wake.ROLL], "the roll call was lost")
        for value in (None, [], "a sentence, not a book"):
            with self.subTest("a status file whose book is no book", book=value):
                self.setUp()
                self.fleet("shop", *SECRETS)
                self.unbooked("shop", value)
                self.one_line(self.woken(), wake.BOOK, start + header, older)
        with self.subTest("two names for this folder, neither with a book"):
            self.setUp()
            self.fleet("shop", *SECRETS)
            self.unbooked("shop")
            fleet = json.loads((self.home / "fleet.json").read_text())
            fleet["ceos"].insert(1, {"name": "shop-mirror", "host": "here", "folder": str(self.repo)})
            (self.home / "fleet.json").write_text(json.dumps(fleet))
            self.one_line(self.woken(), wake.BOOK, start + header, older,
                          f"The book of shop-mirror: no status file has been pulled to {self.home / 'board'} yet.")
        with self.subTest("a status file that cannot be read"):
            self.setUp()
            self.fleet("shop", *SECRETS)
            (self.home / "board" / "shop.json").write_text("{not json")
            self.one_line(self.woken(), wake.BOOK, "This project's book is not read: ", "tools/hand.py printed "
                          f"nothing for {self.repo}", "the project's status file cannot be read")

    @staticmethod
    def alive(pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True

    def test_neither_reading_is_written_into_git(self):
        self.fleet("shop", *SECRETS)
        records = self.woken()
        handed = [SENTENCE, *SECRETS, "2 of 3 projects keep the book"]
        for said in handed:
            self.assertIn(said, records[wake.BOOK] + records[wake.ROLL], "the wake was not handed both readings")
        refs = self.git("for-each-ref", "--format=%(refname)").split()
        self.assertTrue(refs)
        commits = self.git("rev-list", "--all").split()
        self.assertTrue(commits)
        messages = self.git("log", "--all", "--format=%B")
        for said in handed:
            self.assertNotIn(said, messages)
            found = subprocess.run(["git", "grep", "-I", "-l", "-F", "-e", said, *commits], cwd=self.repo,
                                   env=self.env, capture_output=True, text=True)
            self.assertEqual((found.returncode, found.stdout), (1, ""), f"{said!r} reached git")
        # Nor any file in the checkout: the kernel's own records under .ceo, STATUS.md and git's plain files
        # (its objects are compressed, and searched above).
        for path in self.repo.rglob("*"):
            if path.is_file() and ".git/objects" not in path.as_posix():
                text = path.read_bytes().decode("utf-8", errors="replace")
                for said in handed:
                    self.assertNotIn(said, text, f"{said!r} was written into {path}")


if __name__ == "__main__":
    unittest.main()
