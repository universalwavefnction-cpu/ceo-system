"""A project's headless staff: each member a `[staff.<name>]` table of ceo.toml, refused by the first row of its table that
holds, listed with its last run on main and since when it is at work, and run by hand (`ceo.py staff run`) or by the tick, several
members at once and each one run at a time, each run one row of book.jsonl on main and its own record."""
import ast
import fcntl
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import ceo_staff
from ceo_base import Refused, claim, parse_settings, sign

KERNEL = Path(__file__).resolve().parent
GIT = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@t.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid"}
GOOD = 'trade = "posts the note"\ncommand = "post --now"\n'


def declared(text):
    return ceo_staff.members(parse_settings(text))


def why(text, name="poster"):
    return ceo_staff.refusal(name, declared(text)[name])


class Declaration(unittest.TestCase):
    def test_members_come_from_keys_and_tables_and_their_fields_from_keys_alone(self):
        found = declared(f'[staff.poster]\n{GOOD}every = "2h"\n[staff.empty]\n[staff]\nloose = "x"\n'
                         '[staff.nested.deeper]\n[other]\nstaff = 1\n')
        self.assertEqual(found, {"poster": {"trade": "posts the note", "command": "post --now", "every": "2h"},
                                 "empty": {}, "loose": {"": "x"}, "nested": {}})
        self.assertEqual(declared("[other]\nkey = 1\n"), {})

    def test_a_good_member_is_refused_by_no_row(self):
        for extra in ("", 'every = "1m"\n', 'every = "9999d"\n', 'every = "00:00"\n', 'every = "23:59"\n',
                      'brief = "staff/poster.md"\n', 'brief = "./a/b.md"\n'):
            self.assertIsNone(why(f"[staff.poster]\n{GOOD}{extra}"), extra)

    def test_row_1_the_name(self):
        for name in ("Upper", "1st", "-a", "a_b", "a" * 41, "é"):
            fields = {"trade": "t", "command": "c"}
            self.assertIn("its name", ceo_staff.refusal(name, fields), name)
        self.assertIsNone(ceo_staff.refusal("a" * 40, {"trade": "t", "command": "c"}))
        self.assertIn("its name", ceo_staff.refusal("Upper", {"colour": "red"}))  # the first row that holds

    def test_row_2_a_field_no_member_has(self):
        self.assertIn("'colour'", why(f'[staff.poster]\n{GOOD}colour = "red"\n'))
        self.assertIn("a key", ceo_staff.refusal("poster", {"": "x", "trade": "t", "command": "c"}))
        self.assertIn("'colour'", why('[staff.poster]\ncolour = "red"\n'))  # before its missing trade

    def test_row_3_the_trade(self):
        for trade in ("", "   ", "a\nb", "a b", "x" * 301):
            self.assertIn("trade", ceo_staff.refusal("poster", {"trade": trade, "command": "c"}), repr(trade))
        self.assertIn("trade", why('[staff.poster]\ncommand = "c"\n'))
        self.assertIn("trade", why('[staff.poster]\ntrade = 7\ncommand = "c"\n'))
        self.assertIsNone(ceo_staff.refusal("poster", {"trade": "x" * 300, "command": "c"}))

    def test_row_4_the_command(self):
        for command in (None, 7, "", "   ", "post 'unclosed"):
            fields = {"trade": "t", **({} if command is None else {"command": command})}
            self.assertIn("command", ceo_staff.refusal("poster", fields), repr(command))

    def test_row_5_every(self):
        for every in ("sometimes", "0h", "10000m", "2w", "24:00", "9:30", "09:60", 2, ""):
            fields = {"trade": "t", "command": "c", "every": every}
            self.assertIn("every", ceo_staff.refusal("poster", fields), repr(every))

    def test_row_6_the_brief(self):
        for brief in ("", "/etc/passwd", "../secret.md", "a/../../b", 3):
            fields = {"trade": "t", "command": "c", "brief": brief}
            self.assertIn("brief", ceo_staff.refusal("poster", fields), repr(brief))

    def test_row_7_the_retired_order_field_is_refused(self):
        for order in (True, False, "yes"):
            fields = {"trade": "t", "command": "c", "brief": "b.md", "order": order}
            self.assertIn("'order'", ceo_staff.refusal("courier", fields), repr(order))


MEMBER = r"""
import os, sys
from pathlib import Path
given = sys.stdin.read()
Path(os.environ["SEEN"]).write_text(given)
Path("made.md").write_text("made\n")
print("artifact: made.md")
print("did " + sys.argv[1])
sys.exit(int(sys.argv[2]))
"""


ODD = r"""
import json, sys
from pathlib import Path
if sys.argv[1] == "loop":
    Path("out").mkdir(exist_ok=True)
    Path("out/a.md").symlink_to("b.md")
    Path("out/b.md").symlink_to("a.md")
    print("Linked the notes.\nartifact: out/a.md")
elif sys.argv[1] == "gone":
    Path("out/staging").mkdir(parents=True)
    Path("out/note.md").write_text("a note")
    Path("out/staging").rmdir()
    print("Wrote the note.\nartifact: out/staging/../note.md")
else:
    print(json.dumps({"type": "result", "result": "Checked \ud800 and " + sys.argv[2]}))
"""


class Run(unittest.TestCase):
    """One run by hand, against a project with no origin: its row lands on this folder's main."""
    def setUp(self):
        tmp = Path(tempfile.mkdtemp()).resolve()  # TMPDIR, unless it names no folder (a worktree's .git)
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.tmp, self.repo, self.seen = tmp, tmp / "shop", tmp / "seen.txt"
        (tmp / "home").mkdir()
        (tmp / "member.py").write_text(MEMBER)
        patcher = mock.patch.dict(os.environ, {**GIT, "CEO_HOME": str(tmp / "home"), "SEEN": str(self.seen)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.repo.mkdir()
        member = shlex.join([sys.executable, str(tmp / "member.py")])
        (self.repo / "ceo.toml").write_text(f'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n[staff.poster]\n'
                                            f'trade = "posts the note"\ncommand = "{member} posting 0"\n'
                                            f'[staff.failer]\ntrade = "fails"\ncommand = "{member} failing 3"\n')
        (self.repo / ".gitignore").write_text(".ceo/\nmade.md\n")
        for args in (("init", "-q", "-b", "main"), ("add", "-A"), ("commit", "-qm", "a shop")):
            subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)

    def run_member(self, name, *words, timeout=120):
        args = SimpleNamespace(staff_command="run", name=name, words=list(words), timeout=timeout)
        with mock.patch("sys.stdout"):
            return ceo_staff.staff(self.repo, b"OWNER-FILE\n", args)

    def book(self):
        text = subprocess.run(["git", "show", "main:book.jsonl"], cwd=self.repo, capture_output=True, text=True).stdout
        return [json.loads(line) for line in text.splitlines()]

    def test_a_run_tells_its_member_and_leaves_one_row_and_its_record(self):
        self.assertEqual(self.run_member("poster", "post", "it"), 0)
        given = self.seen.read_text()
        self.assertTrue(given.startswith("OWNER-FILE\n"), given)
        for must in ("posts the note", "ceo.py need taste", "ceo.py need blocker", "ceo.py need try", "artifact: ",
                     "post it"):
            self.assertIn(must, given)
        [row] = self.book()
        self.assertEqual(list(row), list(ceo_staff.ROW))
        self.assertEqual((row["staff"], row["line"], row["exit"], row["result"], row["artifact"]),
                         ("poster", "post it", 0, "did posting", "made.md"))
        record = json.loads((self.repo / ".ceo" / "staff" / "poster.json").read_text())
        self.assertEqual(record["failures"], 0)
        self.assertEqual(ceo_staff.roster(self.repo)[1]["last"], {key: row[key] for key in ceo_staff.SHOWN})
        self.assertEqual(self.run_member("poster"), 0)
        self.assertIn('"line": "post it"', self.seen.read_text())  # told its last run

    def odd(self, name, *argv):
        (self.tmp / "odd.py").write_text(ODD)
        command = shlex.join([sys.executable, str(self.tmp / "odd.py"), *argv])
        with (self.repo / "ceo.toml").open("a") as toml:
            toml.write(f'[staff.{name}]\ntrade = "does an odd thing"\ncommand = {json.dumps(command)}\n')
        record = self.repo / ".ceo" / "staff" / f"{name}.json"
        return lambda: json.loads(record.read_bytes().decode("utf-8"))

    def test_a_run_whose_artifact_loops_is_recorded_with_no_artifact(self):
        record = self.odd("looper", "loop")
        (self.repo / ".gitignore").write_text(".ceo/\nmade.md\nout/\n")
        self.assertEqual(self.run_member("looper", "link them"), 0)
        [row] = self.book()
        self.assertEqual((row["staff"], row["exit"], row["result"], row["artifact"]),
                         ("looper", 0, "Linked the notes.", None))
        self.assertEqual((record()["exit"], record()["artifact"], record()["failures"]), (0, None, 0))

    def test_a_run_whose_artifact_passes_through_a_removed_folder_is_recorded_with_no_artifact(self):
        record = self.odd("noter", "gone")
        (self.repo / ".gitignore").write_text(".ceo/\nmade.md\nout/\n")
        self.assertEqual(self.run_member("noter", "write it"), 0)
        [row] = self.book()
        self.assertEqual((row["exit"], row["result"], row["artifact"]), (0, "Wrote the note.", None))
        self.assertEqual((record()["exit"], record()["artifact"], record()["failures"]), (0, None, 0))

    def test_an_artifact_is_judged_the_same_where_realpath_takes_no_strict(self):
        real, out = os.path.realpath, self.tmp / "out.md"
        out.write_text("not the project's\n")
        (self.repo / "note.md").write_text("Monday\n")
        for link, to in (("near.md", "note.md"), ("away.md", out), ("loop.md", "loop.md")):
            (self.repo / link).symlink_to(to)
        with mock.patch("os.path.realpath", lambda filename: real(filename)):  # as Python 3.9 has it
            for path, kept in (("note.md", True), ("near.md", True), ("away.md", False), ("loop.md", False), ("none.md", False),
                               (".git", False), (str(out), False), ("none/../note.md", False), ("a\0b", False), ("", False)):
                with self.subTest(path=path):
                    self.assertEqual(ceo_staff.artifact_at(path, self.repo), path if kept else None)

    def test_no_file_of_the_kernel_asks_realpath_for_strict_which_python_3_9_lacks(self):
        root, found = Path(ceo_staff.__file__).resolve().parent, []
        files = [one for one in (*root.glob("*.py"), *(root / "tools").rglob("*.py")) if not one.name.startswith("test_")]
        self.assertIn(root / "tools" / "runtime.py", files)
        for one in files:
            for node in ast.walk(ast.parse(one.read_bytes())):
                if (isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", None)) == "realpath"
                        and any(word.arg == "strict" for word in node.keywords)):
                    found.append(f"{one.relative_to(root)}:{node.lineno}")
        self.assertEqual(found, [])

    def test_a_lone_surrogate_in_a_result_or_line_is_kept_as_an_escape_in_valid_utf_8(self):
        record = self.odd("checker", "check", "invoice-\udcff.pdf")
        word = os.fsdecode(b"name-\xfe")
        self.assertEqual(self.run_member("checker", word), 0)
        raw = subprocess.run(["git", "show", "main:book.jsonl"], cwd=self.repo, capture_output=True).stdout
        [row] = [json.loads(line) for line in raw.decode("utf-8").splitlines()]
        result = "Checked \ud800 and invoice-\udcff.pdf"
        self.assertEqual((row["exit"], row["result"], row["line"]), (0, result, word))
        self.assertEqual((record()["result"], record()["exit"]), (result, 0))
        self.assertEqual(self.run_member("checker"), 0)  # told its last run, the surrogates in it
        self.assertEqual([one["result"] for one in self.book()], [result, result])
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
        for args in (["--json"], []):
            done = subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "staff", *args], cwd=self.repo,
                                  env=env, capture_output=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("\\ud800", done.stdout.decode("utf-8"))

    def test_failures_count_until_a_run_succeeds(self):
        for count in (1, 2):
            self.assertEqual(self.run_member("failer"), 1)
            self.assertEqual(json.loads((self.repo / ".ceo" / "staff" / "failer.json").read_text())["failures"], count)
        self.assertEqual([row.get("exit") for row in self.book()], [3, 3, None])  # the second failure: a fact

    def lock(self, name):
        """name's lock, held whole as its run holds it, until the test ends or closes it."""
        lock = os.fdopen(claim(self.repo / ".ceo" / "staff" / f"{name}.lock"), "rb")
        self.addCleanup(lock.close)
        sign(lock.fileno())
        return lock

    def test_a_member_at_work_is_refused_a_second_run_and_listed_while_another_runs_beside_it(self):
        lock = self.lock("poster")
        with self.assertRaisesRegex(Refused, "poster is already at work"):
            self.run_member("poster", "post")
        self.assertFalse(self.seen.exists())
        self.assertFalse((self.repo / ".ceo" / "staff" / "poster.json").exists())
        self.assertEqual(self.run_member("failer"), 1)
        [failer, poster] = ceo_staff.roster(self.repo)
        self.assertIsNone(failer["working"])
        self.assertLess(abs(datetime.fromisoformat(poster["working"]).timestamp() - time.time()), 60)
        lock.close()
        self.assertIsNone(ceo_staff.roster(self.repo)[1]["working"])

    def test_a_start_that_meets_a_question_waits_it_out_and_two_questions_see_no_run(self):
        self.assertEqual(self.run_member("poster"), 0)
        asked = open(self.repo / ".ceo" / "staff" / "poster.lock", "rb")
        fcntl.flock(asked, fcntl.LOCK_SH)
        self.assertIsNone(ceo_staff.working(self.repo, "poster"))
        threading.Timer(0.3, asked.close).start()
        self.assertEqual(self.run_member("poster"), 0)

    def test_an_overlapping_start_during_admit_or_a_short_run_is_refused(self):
        seen = []
        def hold(*_):
            if seen: return
            seen.append(ceo_staff.working(self.repo, "poster"))
            with self.assertRaisesRegex(Refused, "already at work"):
                self.run_member("poster", "second")
        with mock.patch("ceo_workspace.admit", hold):
            self.assertEqual(self.run_member("poster", "first"), 0)
        self.assertEqual((seen, [r["line"] for r in self.book()]), ([None], ["first"]))
        def arrive(*_):
            timer = threading.Timer(0.3, self.lock("poster").close)
            self.addCleanup(timer.cancel); timer.start()
        with mock.patch("ceo_workspace.admit", arrive), self.assertRaisesRegex(Refused, "already at work"):
            self.run_member("poster", "late")
        self.assertEqual([r["line"] for r in self.book()], ["first"])

    def test_the_lock_is_given_back_after_a_run_and_after_a_refusal(self):
        with self.assertRaisesRegex(Refused, "one line"):
            self.run_member("poster", "a\nb")
        with self.assertRaisesRegex(Refused, "no member"):
            self.run_member("nobody")
        self.assertEqual(self.run_member("poster"), 0)
        self.lock("poster")

    def test_the_command_line_lists_and_runs(self):
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        ceo = [sys.executable, "-B", str(KERNEL / "ceo.py"), "staff"]
        done = subprocess.run([*ceo, "--json"], cwd=self.repo, env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([one["name"] for one in json.loads(done.stdout)], ["failer", "poster"])
        done = subprocess.run([*ceo, "run", "poster", "x" * 301], cwd=self.repo, env=env, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr[:13]), (2, "ceo: refused:"))
        done = subprocess.run([*ceo, "run", "poster", "go", "--timeout", "60"], cwd=self.repo, env=env,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        done = subprocess.run(ceo, cwd=self.repo, env=env, capture_output=True, text=True)
        lines = done.stdout.splitlines()
        self.assertEqual([line.split(":")[0] for line in lines], ["failer", "poster"])
        self.assertIn("has not run", lines[0])
        self.assertIn("did posting", lines[1])


class Schedule(Run):
    """Rules 2 to 4: the list's next time and fact, the facts and their spells, and the tick's picks."""
    def toml(self, **every):
        member = shlex.join([sys.executable, str(self.tmp / "member.py")])
        (self.repo / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n' + "".join(
            f'[staff.{name}]\ntrade = "the {name} trade"\ncommand = "{member} {name} 0"\n'
            + (f'every = "{value}"\n' if value else "") for name, value in every.items()))

    def record(self, name, **fields):
        folder = self.repo / ".ceo" / "staff"
        folder.mkdir(parents=True, exist_ok=True)
        if fields:
            (folder / f"{name}.json").write_text(json.dumps(fields))
        return json.loads((folder / f"{name}.json").read_text()) if (folder / f"{name}.json").exists() else {}

    def tend(self, children=None):
        started, real = [], subprocess.Popen
        def popen(argv, *rest, **how):  # git runs; a member is only noted
            if argv[2:4] != ["staff", "run"]:
                return real(argv, *rest, **how)
            started.append((argv, how))
            return SimpleNamespace(poll=lambda: None, pid=0)
        children = {} if children is None else children
        with mock.patch.object(subprocess, "Popen", popen), mock.patch("sys.stderr"):
            ceo_staff.tend(self.repo, children)
        return started, children

    def ago(self, hours):
        return datetime.fromtimestamp(time.time() - hours * 3600, timezone.utc).isoformat(timespec="seconds")

    def facts(self):
        return [row for row in self.book() if "fact" in row]

    def test_the_list_names_each_members_next_time_and_fact(self):
        self.toml(fresh="2h", ran="1h", daily="09:30", word=None, odd="sometimes")
        start = self.ago(0.5)
        self.record("ran", start=start, fact="The staff member ran missed its time.")
        listed = {one["name"]: one for one in ceo_staff.roster(self.repo)}
        self.assertLessEqual(datetime.fromisoformat(listed["fresh"]["next"]).timestamp(), time.time() + 1)
        self.assertEqual(datetime.fromisoformat(listed["ran"]["next"]).timestamp(),
                         datetime.fromisoformat(start).timestamp() + 3600)
        self.assertEqual(datetime.fromtimestamp(datetime.fromisoformat(listed["daily"]["next"]).timestamp())
                         .strftime("%H:%M"), "09:30")
        self.assertEqual((listed["word"]["next"], listed["odd"]["next"]), (None, None))
        self.assertEqual({name: one["fact"] for name, one in listed.items()},
                         {"fresh": None, "ran": "The staff member ran missed its time.", "daily": None, "word": None,
                          "odd": None})
        lines = {line.split(":")[0]: line for line in map(ceo_staff.said, listed.values())}
        self.assertIn(f"next {listed['ran']['next']}", lines["ran"])
        self.assertNotIn("next", lines["word"])

    def test_with_no_member_the_tick_does_nothing(self):
        self.toml()
        self.assertEqual(self.tend(), ([], {}))
        self.assertFalse((self.repo / ".ceo").exists())

    def test_a_member_first_seen_is_dated_and_due_at_once_and_one_with_no_every_or_refused_never(self):
        self.toml(fresh="2h", word=None, odd="sometimes")
        started, children = self.tend()
        self.assertEqual(set(self.record("fresh")), {"seen"})
        self.assertEqual((self.record("word"), self.record("odd")), ({}, {}))
        [(argv, how)] = started
        self.assertEqual(argv, [sys.executable, str(KERNEL / "ceo.py"), "staff", "run", "fresh",
                                "on its schedule, every 2h"])
        self.assertEqual((how["cwd"], how["stdin"], how["start_new_session"], len(how["pass_fds"])),
                         (self.repo, subprocess.DEVNULL, True, 2))  # its lock and its share of the machine
        self.assertEqual(how["stdout"].name, str(self.repo / ".ceo" / "tick.log"))
        self.assertEqual(list(children), [("staff", "fresh")])
        seen = self.record("fresh")["seen"]
        self.tend()
        self.assertEqual(self.record("fresh")["seen"], seen)  # dated once

    def test_every_due_member_starts_the_oldest_first_and_a_tie_goes_to_the_first_name(self):
        self.toml(beta="1h", alpha="1h", gamma="1h", later="1h")
        for name, hours in (("beta", 1.5), ("alpha", 1.5), ("gamma", 1.7), ("later", 0.5)):
            self.record(name, start=self.ago(hours))
        self.assertEqual([argv[4] for argv, _ in self.tend()[0]], ["gamma", "alpha", "beta"])  # later is not yet due

    def test_a_member_at_work_or_with_no_room_stops_no_other(self):
        self.toml(busy="2h", dry="2h", fresh="2h")
        self.lock("busy")
        def admit(_repo, command):
            if " dry " in command:
                raise Refused("the quota is spent")
        with mock.patch("ceo_workspace.admit", admit):
            self.assertEqual([argv[4] for argv, _ in self.tend()[0]], ["fresh"])
        self.assertEqual((self.repo / ".ceo" / "tick.log").read_text(), "ceo: dry is not started: the quota is spent.\n")

    def test_a_run_the_tick_starts_is_handed_its_lock_and_gives_it_back(self):
        self.toml(fresh="2h")
        children = {}
        with mock.patch.dict(os.environ, PYTHONDONTWRITEBYTECODE="1"):
            ceo_staff.tend(self.repo, children)
        self.assertEqual(children["staff", "fresh"].wait(120), 0, (self.repo / ".ceo" / "tick.log").read_text())
        self.assertEqual([row["line"] for row in self.book()], ["on its schedule, every 2h"])
        self.lock("fresh")

    def test_a_missed_time_is_one_fact_on_main_once_a_spell(self):
        self.toml(late="1h", daily="09:30", fresh="2h")
        self.record("late", start=self.ago(2.5), failures=0)
        self.tend()
        self.tend()
        [fact] = self.facts()
        self.assertEqual(set(fact), {"staff", "fact", "at", "main"})
        self.assertEqual(fact["staff"], "late")
        self.assertIn("late", fact["fact"])
        self.assertEqual(self.record("late")["fact"], fact["fact"])
        self.assertEqual(self.record("late")["failures"], 0)  # its other keys kept
        log = subprocess.run(["git", "log", "-1", "--format=%s", "main"], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(log.stdout.strip(), "The book: staff late fact")
        import book
        self.assertEqual(book.book_rows(self.repo, "main"), [])  # no say, need or done

    def test_a_member_is_not_missed_within_its_grace(self):
        self.toml(late="1h")
        self.record("late", start=self.ago(1.9))
        self.tend()
        self.assertEqual(self.facts(), [])

    def test_a_fact_that_cannot_be_saved_is_said_and_the_pass_goes_on(self):
        self.toml(late="1h", other="1h")
        self.record("late", start=self.ago(3))
        self.record("other", start=self.ago(3))
        with mock.patch("book.record_on_main", side_effect=Refused("origin is away")):
            started, _ = self.tend()
        self.assertEqual([argv[4] for argv, _ in started], ["late", "other"])
        self.assertNotIn("fact", self.record("late"))  # told again on the next pass

    def test_two_failures_in_a_row_are_one_fact_and_a_success_ends_the_spell(self):
        for _ in range(3):
            self.assertEqual(self.run_member("failer"), 1)
        [told] = self.facts()
        self.assertEqual(set(told), {"staff", "fact", "at", "main"})
        self.assertIn("failer", told["fact"])
        self.assertIn("exit 3", told["fact"])
        self.assertEqual(self.record("failer")["fact"], told["fact"])
        text = (self.repo / "ceo.toml").read_text().replace("failing 3", "failing 0")  # the same member, mended
        (self.repo / "ceo.toml").write_text(text)
        self.assertEqual(self.run_member("failer"), 0)
        self.assertNotIn("fact", self.record("failer"))
        text = (self.repo / "ceo.toml").read_text().replace("failing 0", "failing 3")
        (self.repo / "ceo.toml").write_text(text)
        for _ in range(2):
            self.run_member("failer")
        self.assertEqual(len(self.facts()), 2)

    def test_a_run_past_its_timeout_keeps_the_missed_fact(self):
        self.toml(poster="1h")
        self.record("poster", start=self.ago(3), failures=0)
        self.tend()
        [missed] = self.facts()
        (self.tmp / "member.py").write_text("import time\ntime.sleep(3)\n")
        self.assertEqual(self.run_member("poster", timeout=1), 1)
        self.assertIsNone(self.book()[-1]["exit"])
        self.assertEqual(self.record("poster")["fact"], missed["fact"])
        self.assertEqual(ceo_staff.roster(self.repo)[0]["fact"], missed["fact"])

    def test_a_stopped_run_keeps_the_spell_of_failures_until_exit_0(self):
        for _ in range(2):
            self.run_member("failer")
        [told] = self.facts()
        with mock.patch.object(ceo_staff, "run_bounded", side_effect=ceo_staff.Stopped("SIGTERM")):
            self.assertEqual(self.run_member("failer"), 1)
        self.assertEqual((self.book()[-1]["exit"], self.record("failer")["fact"]), (None, told["fact"]))
        self.assertEqual(self.record("failer")["failures"], 3)
        with mock.patch.object(ceo_staff, "run_bounded", return_value=0):
            self.assertEqual(self.run_member("failer"), 0)
        self.assertNotIn("fact", self.record("failer"))
        self.assertEqual(len(self.facts()), 1)


if __name__ == "__main__":
    unittest.main()
