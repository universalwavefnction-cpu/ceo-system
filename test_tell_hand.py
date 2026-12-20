"""`ceo.py tell`'s hand to a living chat, one writer a file. The chat alone writes its answer, into
`.ceo/tell/<id>.reply.json`, which the kernel only reads (rule 1); the kernel alone writes the record `<id>.json`, under
the records lock (rule 2); a teller writes herdr's answer onto its record after herdr, and only while the record is
still `handing` (rule 3); a line left `handing` runs at the next tell, whatever holds the pen, and no other line does
(rule 4); and a `chat` record's answer is read from the chat's own file alone (rule 5)."""
import contextlib
import fcntl
import inspect
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_base
import ceo_pen
import ceo_tell

HERE = Path(__file__).resolve().parent
WATCH = []  # the one watcher of the audit hook below while a test watches; a hook lasts the whole process


def audit(event, args):
    if WATCH:
        WATCH[-1](event, args)


sys.addaudithook(audit)
WRITES = os.O_WRONLY | os.O_RDWR | os.O_TRUNC | os.O_APPEND | os.O_CREAT
CHANGES = ("os.rename", "os.link", "os.symlink", "os.remove", "os.rmdir", "os.truncate", "os.utime", "os.chmod",
           "os.chown", "shutil.copyfile", "shutil.move", "shutil.rmtree")
RECORD = {"id": 1, "thread": 1, "line": "Check the invoice date", "idea": 1, "asked": "t0", "timeout": 300,
          "state": "handing"}


def written(event, args):
    """Each path an audit event opens for writing, renames, links, removes or changes; [] for any other event."""
    if event == "open":
        args = args[:1] if isinstance(args[1], str) and set(args[1]) & set("wax+") or (args[2] or 0) & WRITES else ()
    elif event not in CHANGES:
        args = ()
    return [os.fsdecode(one) for one in args if isinstance(one, (str, bytes, os.PathLike))]


@contextlib.contextmanager
def watching(watch):
    WATCH.append(watch)
    try:
        yield
    finally:
        WATCH.remove(watch)


def mark(path):
    """What a write, a replacement or a removal of path changes: its bytes, its inode and its clock."""
    st = path.stat()
    return path.read_bytes(), st.st_ino, st.st_mtime_ns


class Base(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.folder = ceo_tell.folder(self.repo)
        self.folder.mkdir(parents=True)
        self.path = self.folder / "1.json"

    def put(self, number, state, age=0, answer=None, **fields):
        """Record `number` in state, last written age seconds ago; its chat's own file holding answer, when given."""
        (self.folder / f"{number}.json").write_text(json.dumps({**RECORD, "id": number, "thread": number,
                                                                "line": f"line {number}", "state": state, **fields}))
        os.utime(self.folder / f"{number}.json", (time.time() - age,) * 2)
        if answer is not None:
            (self.folder / f"{number}.reply.json").write_text(answer if isinstance(answer, str) else json.dumps(answer))


# Rule 1, through real `ceo.py tell`s: a stand-in model answers into the record its brief names, and a stand-in herdr,
# as the chat, writes its answer into the file the line it types names. The teller runs under an audit hook that keeps
# each path ending `.reply.json` any of its own acts writes, renames, links or removes.
AUDITED = r"""
import os, runpy, sys
log, busy = sys.argv[1], []
sys.path.insert(0, sys.argv[2])
from test_tell_hand import written
def hook(event, args):
    if not busy and (hits := [one for one in written(event, args) if one.endswith(".reply.json")]):
        busy.append(1)
        with open(log, "a") as out:
            out.write(f"{event} {hits}\n")
        busy.pop()
sys.addaudithook(hook)
sys.argv = sys.argv[3:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
MODEL = r"""
import json, os, re, sys
from pathlib import Path
brief = sys.stdin.read()
path = Path(re.search(r"\.ceo/tell/\d+\.json", brief)[0])
with open(Path(os.environ["FAKE_DIR"]) / "runs", "a") as runs:
    runs.write(json.dumps([path.stem, brief]) + "\n")
path.write_text(json.dumps({**json.loads(path.read_text()), "reply": f"Run {path.stem}.", "acts": []}))
print(json.dumps({"type": "result", "subtype": "success", "is_error": False}))
"""
HERDR = r"""
import json, os, sys
from pathlib import Path
d = Path(os.environ["FAKE_DIR"])
code = int((d / "herdr-exit").read_text()) if (d / "herdr-exit").exists() else 0
with open(d / "typed", "a") as typed:
    typed.write(sys.argv[-1] + "\n")
if not code:  # the chat, handed the line, writes its answer into the file the line names
    Path(sys.argv[-1].rsplit(" into ", 1)[1]).write_text(json.dumps({"reply": "The chat checked it.",
                                                                    "acts": ["Checked the invoice date."]}))
sys.exit(code)
"""


class OneWriterForTheChatsFile(Base):
    """Rule 1: the kernel never opens a chat's own file for writing, never renames, replaces or removes it."""

    def setUp(self):
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        origin, home, fake, self.calls = (self.tmp / name for name in ("origin.git", "home", "bin", "calls"))
        for folder in (home, fake, self.calls):
            folder.mkdir()
        (fake / "herdr").write_text(f"#!{sys.executable}\n{HERDR}")
        (fake / "herdr").chmod(0o755)
        (home / "OWNER.md").write_text("Decide for the project.\n")
        (home / "machine.toml").write_text("memory_budget_gb = 4\n")
        (home / "fleet.json").write_text(json.dumps({"ceos": [{"folder": str(self.repo), "session": "ceo-shop",
                                                                "pane": "w1:p7"}]}))
        self.env = {"PATH": f"{fake}{os.pathsep}{os.environ['PATH']}", "HOME": str(home), "CEO_HOME": str(home),
                    "FAKE_DIR": str(self.calls), "TMPDIR": str(self.tmp), "TZ": "UTC", "PYTHONDONTWRITEBYTECODE": "1",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "Owner",
                    "GIT_AUTHOR_EMAIL": "owner@localhost", "GIT_COMMITTER_NAME": "Owner",
                    "GIT_COMMITTER_EMAIL": "owner@localhost"}
        self.run_("git", "init", "-q", "--bare", "-b", "main", str(origin))
        self.run_("git", "init", "-q", "-b", "main")
        (self.repo / ".gitignore").write_text(".ceo/\nceo.toml\n")
        (self.repo / "HANDOFF.md").write_text("# Handoff\n")
        self.run_("git", "add", ".gitignore", "HANDOFF.md")
        self.run_("git", "commit", "-qm", "start")
        self.run_("git", "remote", "add", "origin", str(origin))
        self.run_("git", "push", "-q", "-u", "origin", "main")
        (self.repo / ".ceo" / "model.py").write_text(MODEL)
        command = json.dumps(f"{sys.executable} -B .ceo/model.py")
        (self.repo / "ceo.toml").write_text(f"disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nceo = {command}\n")

    def run_(self, *args):
        done = subprocess.run(args, cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=120)
        self.assertEqual(done.returncode, 0, f"{args[:4]}: {done.stdout}{done.stderr}")
        return done

    def tell(self, *words, herdr=0):
        (self.calls / "herdr-exit").write_text(str(herdr))
        return self.run_(sys.executable, "-B", "-c", AUDITED, str(self.calls / "writes"), str(HERE),
                         str(HERE / "ceo.py"), "tell", *words)

    def runs(self):
        path = self.calls / "runs"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_the_kernel_never_writes_renames_or_removes_a_chats_own_file_through_a_hand_a_failed_hand_and_runs(self):
        self.run_(sys.executable, "-B", str(HERE / "ceo.py"), "pen")  # a living chat's beat
        self.tell("Check the invoice date")
        mine = self.folder / "1.reply.json"
        typed = (self.calls / "typed").read_text().splitlines()
        self.assertEqual(len(typed), 1)
        self.assertTrue(typed[0].endswith(f" into {mine}"), typed[0])
        self.assertNotIn("1.json", typed[0].replace("1.reply.json", ""), "the chat was told to write the kernel's record")
        self.assertEqual(json.loads(self.path.read_text())["state"], "chat")
        self.assertNotIn("reply", json.loads(self.path.read_text()))
        self.put(2, "handing", 120, {"reply": "The chat answered a line whose teller died.", "acts": ["Answered."]})
        (self.folder / "last").write_text("2\n")
        before = {n: mark(self.folder / f"{n}.reply.json") for n in (1, 2)}
        self.tell("Fix the footer", herdr=3)  # the chat is not handed it: line 3 runs, and line 2 left handing too
        self.assertFalse((self.folder / "3.reply.json").exists(), "the kernel made a file for a chat never handed a line")
        ceo_pen.drop(self.repo)  # the chat closes
        self.tell("--thread", "1", "and the header?")
        ran = self.runs()
        self.assertEqual([stem for stem, _ in ran], ["2", "3", "4"])
        self.assertIn("The chat checked it.", ran[-1][1], "the next run on the thread lost the chat's reply")
        self.assertEqual({n: mark(self.folder / f"{n}.reply.json") for n in (1, 2)}, before,
                         "the kernel wrote, replaced or removed a chat's own file")
        log = self.calls / "writes"
        self.assertEqual(log.read_text() if log.exists() else "", "", "the kernel wrote onto a chat's own file")
        settled = {n: json.loads((self.folder / f"{n}.json").read_text()) for n in (1, 2, 3, 4)}
        self.assertEqual({n: (r["state"], r.get("reply")) for n, r in settled.items()},
                         {1: ("chat", None), 2: ("finished", "Run 2."), 3: ("finished", "Run 3."),
                          4: ("finished", "Run 4.")})

    def test_the_watch_catches_a_kernel_write_of_a_chats_file(self):
        """The watch above is no blind one: the kernel's own whole-file write of a chat's file is caught."""
        hits = []
        with watching(lambda event, args: hits.extend(p for p in written(event, args) if p.endswith(".reply.json"))):
            ceo_base.write_json(ceo_tell.answer_path(self.repo, 9), {})
        self.assertEqual(hits[-1], str(ceo_tell.answer_path(self.repo, 9)), hits)


class OneWriterForTheRecord(Base):
    """Rule 2: each kernel write of a record is made while the kernel holds the records lock."""

    def unlocked_writes(self, act):
        """The record writes act makes while no one holds records.lock: each is probed from a second descriptor."""
        lock, found, busy = self.folder / "records.lock", [], []
        def watch(event, args):
            if busy or not any(Path(one).name.split(".")[0].isdecimal() and Path(one).name.endswith(".json")
                               and str(self.folder) in one and "reply" not in one for one in written(event, args)):
                return
            busy.append(1)
            try:
                with open(lock, "a") as probe:
                    try:
                        fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        found.append(event)  # it could be taken: nobody held it
                    except BlockingIOError:
                        pass
            finally:
                busy.pop()
        lock.touch()
        with watching(watch), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            act()
        return found

    def test_the_teller_writes_its_record_only_under_the_records_lock(self):
        for why, herdr in (("herdr took the line", ""), ("herdr failed", "herdr exited 3: no pane")):
            with self.subTest(why):
                ceo_tell.save(self.repo, RECORD)
                with patch.object(ceo_tell, "hand_to_chat", return_value=herdr):
                    self.assertEqual(self.unlocked_writes(lambda: ceo_tell.hand(self.repo, dict(RECORD), "s", "p")), [])
                self.assertEqual(json.loads(self.path.read_text())["state"], "queued" if herdr else "chat")
        with patch.object(ceo_tell, "hand_to_chat", return_value=""), \
                patch.object(ceo_tell, "idea", return_value=1), patch.object(ceo_tell, "chat_pane", return_value=("s", "p")):
            self.assertEqual(self.unlocked_writes(lambda: ceo_tell.tell(self.repo, b"", ["a", "line"])), [])

    def test_the_probe_catches_a_record_written_outside_the_lock(self):
        self.assertEqual(set(self.unlocked_writes(lambda: ceo_tell.save(self.repo, RECORD))), {"open", "os.rename"})


class TheTellersWritesAreCompareAndSet(Base):
    """Rule 3: herdr first; then `chat` or `queued` only onto a record still `handing` that no run started."""

    def hand(self, herdr, meanwhile):
        """ceo_tell.hand with herdr answering herdr after meanwhile(path) ran while it typed: whether the line waits
        for a run, the record before herdr answered, what the teller printed."""
        seen, out = [], io.StringIO()
        def typing(repo, session, pane, text):
            seen.append(json.loads(self.path.read_text()))
            with ceo_tell.records_lock(repo):
                meanwhile(self.path)
            return herdr
        with patch.object(ceo_tell, "hand_to_chat", typing), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            waits = ceo_tell.hand(self.repo, dict(RECORD), "ceo-shop", "w1:p7")
        return waits, seen[0], out.getvalue()

    def test_herdr_runs_before_the_record_is_the_chats_and_its_answer_goes_onto_a_record_still_handing(self):
        for why, herdr, after in (("herdr took the line", "", {"state": "chat", "session": "ceo-shop", "pane": "w1:p7"}),
                                  ("herdr failed", "herdr exited 3: no pane", {"state": "queued",
                                                                                "herdr": "herdr exited 3: no pane"}),
                                  ("a floor held a run", "", {"state": "chat", "session": "ceo-shop", "pane": "w1:p7"})):
            with self.subTest(why):
                held = {"held": "the disk floor"} if why.startswith("a floor") else {}
                ceo_tell.save(self.repo, {**RECORD, **held})
                waits, before, said = self.hand(herdr, lambda path: None)
                self.assertEqual(before["state"], "handing", "the record was the chat's before herdr took the line")
                self.assertEqual(json.loads(self.path.read_text()), {**RECORD, **held, **after})
                self.assertEqual(waits, bool(herdr))

    def test_a_teller_leaves_a_record_a_run_took_while_herdr_typed_exactly_as_the_run_left_it(self):
        took = {"a run settled it": {**RECORD, "state": "finished", "reply": "A run answered.", "acts": [], "time": "t1"},
                "a run started it": {**RECORD, "started": "t1"},
                "a run failed it": {**RECORD, "state": "failed", "reply": "The run did not finish.", "acts": []}}
        for why, record in took.items():
            for herdr in ("", "herdr exited 3: no pane"):
                with self.subTest(why, herdr=herdr):
                    ceo_tell.save(self.repo, RECORD)
                    left = []
                    def run(path):
                        ceo_tell.save(self.repo, record)
                        left.append(mark(path))
                    waits, _, said = self.hand(herdr, run)
                    self.assertEqual(mark(self.path), left[0], f"the teller wrote over a record the run left: {why}")
                    self.assertFalse(waits, "a line a run took was sent to another run")
                    self.assertEqual(len(said.splitlines()), 1, said)
                    self.assertIn("a run already took the line", said)

    def test_a_tell_whose_line_a_run_took_exits_0_with_one_line_and_no_drain(self):
        def typing(repo, *args):
            ceo_tell.edit(repo, 1, lambda r: {**r, "state": "finished", "reply": "A run answered.", "acts": []})
            return ""
        out = io.StringIO()
        with patch.object(ceo_tell, "idea", return_value=1), patch.object(ceo_tell, "chat_pane", return_value=("s", "p")), \
                patch.object(ceo_tell, "hand_to_chat", typing), \
                patch.object(ceo_tell, "drain", side_effect=AssertionError("drained")), contextlib.redirect_stdout(out):
            self.assertEqual(ceo_tell.tell(self.repo, b"", ["Check", "the", "date"]), 0)
        self.assertEqual(len(out.getvalue().splitlines()), 1, out.getvalue())
        self.assertIn("a run already took the line", out.getvalue())
        self.assertEqual(json.loads(self.path.read_text())["state"], "finished")


class RecoveryReadsTheRecordsAlone(Base):
    """Rule 4: `queued()` returns each `queued` record and each `handing` one over 60 s old; nothing else, whatever the
    pen, the fleet, a pane or a mark say."""

    def test_queued_returns_the_queued_and_the_left_handing_and_never_a_chat_record_whatever_holds_the_pen(self):
        self.put(1, "queued", 0)
        self.put(2, "handing", 61)
        self.put(3, "handing", 30)
        self.put(4, "chat", 3600, session="s", pane="p")  # its chat saved nothing yet, no chat lives, its teller died
        (self.folder / "4.hand").write_text("")
        self.put(5, "chat", 3600, {"reply": "Done."}, session="s", pane="p")
        self.put(6, "finished", 3600, reply="Ran.", acts=[])
        self.put(7, "handing", 3600, {"reply": "The chat answered too."})
        pen = self.repo / ceo_pen.PEN
        pen.parent.mkdir(parents=True)
        reads, banned = [], (str(pen), "fleet.json", ".hand")
        def watch(event, args):
            if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
                reads.extend(one for one in banned if one in os.fsdecode(args[0]))
        stand_ins = {name: AssertionError(f"queued() read the pen through ceo_pen.{name}")
                     for name, one in vars(ceo_pen).items() if inspect.isfunction(one) and one.__module__ == "ceo_pen"}
        for clock in (time.time(), time.time() - ceo_pen.STALE - 60, None):
            with self.subTest(pen="none" if clock is None else "fresh" if clock > time.time() - 60 else "stale"):
                pen.unlink(missing_ok=True) if clock is None else (pen.touch(), os.utime(pen, (clock, clock)))
                with contextlib.ExitStack() as stack:
                    for name, error in stand_ins.items():
                        stack.enter_context(patch.object(ceo_pen, name, side_effect=error))
                    stack.enter_context(patch.object(ceo_base, "own_entry", side_effect=AssertionError("fleet read")))
                    stack.enter_context(watching(watch))
                    self.assertEqual([r["id"] for r in ceo_tell.queued(self.repo)], [1, 2, 7])
                self.assertEqual(reads, [])

    def test_the_guards_one_writer_a_file_made_needless_are_gone(self):
        for name in ("hand_mark", "gone", "same", "held", "content", "parsed", "put", "left_in", "lost", "TRIES"):
            self.assertNotIn(name, ceo_tell.__dict__ if name == "TRIES" else
                             {k for k, v in vars(ceo_tell).items() if getattr(v, "__module__", "") == "ceo_tell"},
                             f"ceo_tell.{name} is still there")


class TheChatsAnswerIsReadFromItsOwnFile(Base):
    """Rule 5: a `chat` record's reply and acts are those of its own file, each only of its type; records() writes
    nothing, and any other record reads as it is."""
    ANSWER = {"reply": "The chat fixed the date.", "acts": ["Fixed the date."]}

    def seen(self, number):
        return next(r for r in ceo_tell.records(self.repo) if r["id"] == number)

    def test_a_chat_records_answer_is_its_own_files_and_never_the_records(self):
        cases = [("the chat's file", self.ANSWER, {}, self.ANSWER),
                 ("its file over what the record holds", self.ANSWER, {"reply": "Old.", "acts": ["Old."]}, self.ANSWER),
                 ("no file, the record holding an answer", None, {"reply": "Old.", "acts": ["Old."]}, {}),
                 ("a reply only", {"reply": "Done."}, {}, {"reply": "Done."}),
                 ("acts only", {"acts": ["One."]}, {}, {"acts": ["One."]}),
                 ("an empty answer", {"reply": "", "acts": []}, {}, {"reply": "", "acts": []}),
                 ("a reply that is no str", {"reply": 5, "acts": ["One."]}, {}, {"acts": ["One."]}),
                 ("acts with one that is no str", {"reply": "Done.", "acts": ["One.", 2]}, {}, {"reply": "Done."}),
                 ("acts that are no list", {"reply": "Done.", "acts": "One."}, {}, {"reply": "Done."}),
                 ("a list", "[]", {}, {}), ("a string", '"Done."', {}, {}), ("half a file", '{"reply": "Do', {}, {}),
                 ("bytes no UTF-8 reads", b'{"reply": "\xff"}', {}, {}), ("deep nesting", "[" * 100000, {}, {})]
        for why, answer, kept, after in cases:
            with self.subTest(why):
                (self.folder / "1.reply.json").unlink(missing_ok=True)
                self.put(1, "chat", 0, session="s", pane="p", **kept)
                if isinstance(answer, bytes):
                    (self.folder / "1.reply.json").write_bytes(answer)
                elif answer is not None:
                    (self.folder / "1.reply.json").write_text(answer if isinstance(answer, str) else json.dumps(answer))
                got = self.seen(1)
                self.assertEqual({k: got[k] for k in ("reply", "acts") if k in got}, after, got)
                self.assertEqual((got["state"], got["session"], got["line"]), ("chat", "s", "line 1"))

    def test_any_other_record_reads_as_it_is_and_records_writes_nothing(self):
        self.put(1, "finished", 0, {"reply": "Not the run's."}, reply="Ran.", acts=["A run's act."])
        self.put(2, "chat", 0, self.ANSWER, session="s", pane="p")
        self.put(3, "handing", 120, self.ANSWER)
        writes = []
        with watching(lambda event, args: writes.extend(written(event, args))):
            got = ceo_tell.records(self.repo)
        self.assertEqual(writes, [])
        self.assertEqual([(r["id"], r.get("reply"), r.get("acts")) for r in got],
                         [(1, "Ran.", ["A run's act."]), (2, *self.ANSWER.values()), (3, None, None)])
        self.assertEqual(ceo_tell.history(got, 2, 4), [("line 2", self.ANSWER["reply"])])

    def test_a_chats_file_that_is_no_regular_file_reads_as_nothing_without_waiting(self):
        self.put(1, "chat", 0, session="s", pane="p")
        mine = self.folder / "1.reply.json"
        for why, make in (("a folder", mine.mkdir), ("a pipe", lambda: os.mkfifo(mine)),
                          ("a link to nowhere", lambda: mine.symlink_to(self.folder / "gone.json"))):
            with self.subTest(why):
                shutil.rmtree(mine) if mine.is_dir() and not mine.is_symlink() else mine.unlink(missing_ok=True)
                make()
                got = []
                reader = threading.Thread(target=lambda: got.append(self.seen(1)), daemon=True)
                reader.start()
                reader.join(10)
                if reader.is_alive():
                    with contextlib.suppress(OSError):
                        os.close(os.open(mine, os.O_WRONLY | os.O_NONBLOCK))  # lets the blocked reader end
                    self.fail(f"records() waited on {why}")
                self.assertNotIn("reply", got[0])
                self.assertNotIn("acts", got[0])


if __name__ == "__main__":
    unittest.main()
