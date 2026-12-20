"""`ceo.py tell`: the pure brief, record and outcome, then real `ceo.py tell` runs with git, an origin and a stand-in
CEO: a thread, the timeout and turn limit, a stopped run and a held line; then the living chat's route: its one line,
the fleet's one reader, the names herdr is given, and herdr's call and failures (one writer a file: test_tell_hand)."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest
from pathlib import Path
from unittest.mock import patch

import book
import ceo_base
import ceo_tell

KERNEL = Path(__file__).resolve().parent / "ceo.py"
STUB = r'''
import json, os, re, sys, time
from pathlib import Path
d = Path(os.environ["FAKE_DIR"])
n = len(list(d.glob("stdin.*")))
given = sys.stdin.read()
(d / f"stdin.{n}").write_text(given)
path = Path(re.search(r"\.ceo/tell/(\d+)\.json", given)[0])
mode = os.environ.get("FAKE_MODE", "answer")
def keep(**fields):
    path.write_text(json.dumps({**json.loads(path.read_text()), **fields}))
if mode == "sleep":
    keep(acts=["began the work"])
    (d / f"started.{n}").write_text("")
    time.sleep(60)
if mode == "turns":
    keep(reply="half way")
    print(json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True}))
    sys.exit(0)
keep(reply=f"Reply {n}.", acts=[])
print(json.dumps({"type": "result", "subtype": "success", "is_error": False}))
'''


class Pure(unittest.TestCase):
    def test_history_is_the_threads_last_ten_answered_lines(self):
        rows = [{"id": i, "thread": 1 if i % 2 else 2, "line": f"l{i}", "reply": f"r{i}"} for i in range(1, 30)]
        rows.append({"id": 31, "thread": 1, "line": "unanswered"})
        got = ceo_tell.history(rows, 1, 27)
        self.assertEqual(got, [(f"l{i}", f"r{i}") for i in range(7, 27, 2)])
        self.assertEqual(ceo_tell.history(rows, 1, 1), [])

    def test_the_brief_holds_the_line_its_own_record_and_every_need(self):
        text = ceo_tell.brief("why was 793 cut?", 3, 12, ".ceo/tell/3.json", [("first", "it ran")], ["intents/a.md"], book.NEEDS)
        for must in ("why was 793 cut?", "idea 12", "HANDOFF.md", "CEO.md", "STATUS.md", "intents/a.md", "book.jsonl",
                     "decisions.md", ".ceo/events.jsonl", "IDEAS.md", "'first'", "'it ran'", "changes nothing",
                     *(f"ceo.py need {kind}" for kind in book.NEEDS)):
            self.assertIn(must, text)
        self.assertEqual(set(__import__("re").findall(r"\.ceo/tell/\d+\.json", text)), {".ceo/tell/3.json"})

    def test_the_outcome_ladder(self):
        cases = [((0, {"subtype": "success"}, "hi"), "finished"), ((0, {}, "hi"), "finished"), ((0, {}, ""), "failed"),
                 ((None, {}, "hi"), "limit"), ((0, {"subtype": "error_max_turns", "is_error": True}, "hi"), "limit"),
                 ((1, {}, "hi"), "failed"), ((-15, {}, "hi"), "failed"), ((0, {"is_error": True}, "hi"), "failed")]
        for (code, end, reply), state in cases:
            self.assertEqual(ceo_tell.outcome(code, end, reply, 60)[0], state, (code, end, reply))
        self.assertEqual(ceo_tell.outcome(0, {}, "hi", 60, "SIGTERM"), ("failed", "it was stopped by SIGTERM"))

    def test_a_settled_record_keeps_the_kernels_fields_and_an_unfinished_one_holds_the_line(self):
        kept = {"id": 2, "thread": 1, "line": "fix it", "idea": 9, "asked": "t0", "state": "queued"}
        written = {**kept, "id": 7, "line": "forged", "reply": " Done. ", "acts": ["filed\n12", 3, " "]}
        done = ceo_tell.settled(kept, written, "finished", "", "t1")
        self.assertEqual(done, {**kept, "reply": "Done.", "acts": ["filed 12"], "time": "t1", "state": "finished"})
        failed = ceo_tell.settled(kept, written, "limit", "it ran past its 5s timeout", "t1")
        self.assertIn("fix it", failed["reply"])
        self.assertIn("5s timeout", failed["reply"])
        self.assertEqual(failed["acts"], ["filed 12"])

    def test_no_id_is_given_twice_and_any_lines_id_names_its_thread(self):
        repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, repo)
        ceo_tell.folder(repo).mkdir(parents=True)
        for name, text in (("3.json", "{"), ("7.log", ""), (".9.json.x", ""), ("records.lock", ""), ("last", "12\n")):
            (ceo_tell.folder(repo) / name).write_text(text)
        self.assertEqual((sorted(ceo_tell.given(repo)), ceo_tell.next_id(ceo_tell.given(repo))), ([3, 7, 12], 13))
        rows = [{"id": 1, "thread": 1}, {"id": 2, "thread": 1}, {"id": 4, "thread": "1"}, {"id": 6, "thread": 5}]
        found = [ceo_tell.thread_of(rows, n) for n in (1, 2, 3, 4, 5, 6)]
        self.assertEqual(found, [1, 1, None, None, 5, 5])

    def test_the_handoff_is_at_most_three_lines(self):
        self.assertEqual(ceo_tell.handoff_lines(5, ["a"], "2026-12-17"), ["- 2026-12-17, tell 5: a"])
        lines = ceo_tell.handoff_lines(5, ["a", "b\nc", "d", "e"], "2026-12-17")
        self.assertEqual(lines[1:], ["- 2026-12-17, tell 5: b c", "- 2026-12-17, tell 5: d; e"])


class Told(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo, origin, home, fake, self.calls = (self.tmp / n for n in ("shop", "origin.git", "home", "bin", "calls"))
        for folder in (self.repo, home, fake, self.calls):
            folder.mkdir()
        (home / "OWNER.md").write_text("Owner's rule.\n")
        (fake / "claude").write_text(f"#!{sys.executable}\n{STUB}")
        (fake / "claude").chmod(0o755)
        self.env = {"PATH": f"{fake}:{Path(shutil.which('git')).parent}:/usr/bin:/bin", "HOME": str(self.tmp),
                    "CEO_HOME": str(home), "FAKE_DIR": str(self.calls), "TZ": "UTC", "LANG": "C.UTF-8",
                    "TMPDIR": os.environ.get("TMPDIR", "/tmp"), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_AUTHOR_NAME": "O", "GIT_AUTHOR_EMAIL": "o@localhost", "GIT_COMMITTER_NAME": "O",
                    "GIT_COMMITTER_EMAIL": "o@localhost", "PYTHONDONTWRITEBYTECODE": "1"}
        self.toml(0)
        self.git("init", "-q", "--bare", "-b", "main", str(origin))
        self.git("init", "-q", "-b", "main", str(self.repo))
        (self.repo / ".gitignore").write_text(".ceo/\nceo.toml\n")
        (self.repo / "HANDOFF.md").write_text("# Handoff\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "start")
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "-u", "origin", "main")

    def toml(self, floor):
        (self.repo / "ceo.toml").write_text(f"disk_floor_gb = {floor}\nram_floor_gb = 0\nload_cap = 0\n"
                                            f'ceo = "{self.tmp}/bin/claude -p"\n')

    def git(self, *args):
        done = subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def tell(self, *words, mode="answer", wait=True):
        cmd = [sys.executable, "-B", str(KERNEL), "tell", *words]
        kw = dict(cwd=self.repo, env={**self.env, "FAKE_MODE": mode}, stdin=subprocess.DEVNULL, text=True)
        if not wait:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
            self.addCleanup(lambda: proc.poll() is None and proc.kill())
            return proc
        return subprocess.run(cmd, capture_output=True, timeout=120, **kw)

    def record(self, number):
        return json.loads((self.repo / ".ceo" / "tell" / f"{number}.json").read_text())

    def model(self, code):
        """The stand-in, with code of its own run right after it reads its mode."""
        model, marker = self.tmp / "bin" / "claude", 'mode = os.environ.get("FAKE_MODE", "answer")'
        model.write_text(model.read_text().replace(marker, f"{marker}\n{code}", 1))

    def hold_first(self, line, before="", after=""):
        """Start a first line whose run waits for `release` between code of its own: (its process, a way to let it go)."""
        self.model(f"if n == 0:\n{before}    (d / 'waiting').touch()\n"
                   f"    while not (d / 'release').exists():\n        time.sleep(0.02)\n{after}")
        proc, deadline = self.tell(line, wait=False), time.monotonic() + 60
        while not (self.calls / "waiting").exists():
            self.assertIsNone(proc.poll(), proc.poll() is not None and proc.communicate())
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        release = lambda: (self.calls / "release").touch() or proc.communicate(timeout=120)
        self.addCleanup(lambda: (self.calls / "release").touch())
        return proc, release

    def test_a_thread_carries_its_earlier_exchanges_and_an_unknown_one_is_refused(self):
        self.assertEqual(self.tell("first line").returncode, 0)
        done = self.tell("--thread", "1", "--", "second line")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.record(2)["thread"], 1)
        brief = (self.calls / "stdin.1").read_text()
        self.assertIn("'first line'", brief)
        self.assertIn("'Reply 0.'", brief)
        self.assertNotIn(".ceo/tell/1.json", brief)
        head = self.git("rev-parse", "origin/main")
        for words in (("--thread", "9", "x"), ("--thread", "1"), ("  ",)):
            refused = self.tell(*words)
            self.assertEqual(refused.returncode, 2, refused.stderr)
            self.assertRegex(refused.stderr, "^ceo: refused: ")
        self.assertFalse((self.repo / ".ceo" / "tell" / "3.json").exists())
        self.assertEqual(self.git("rev-parse", "origin/main"), head)

    def test_a_follow_up_to_any_line_joins_that_lines_thread_with_all_its_earlier_exchanges(self):
        self.assertEqual(self.tell("first line").returncode, 0)
        for named, line in (("1", "second line"), ("2", "third line"), ("0003", "fourth line")):
            done = self.tell("--thread", named, line)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([self.record(n)["thread"] for n in (1, 2, 3, 4)], [1, 1, 1, 1])
        brief = (self.calls / "stdin.3").read_text()
        for n, line in enumerate(("first line", "second line", "third line")):
            self.assertIn(f"- The owner: {line!r}\n  You replied: 'Reply {n}.'", brief)
        self.assertNotIn("This line opens its thread.", brief)
        self.assertEqual(self.tell("another line").returncode, 0)
        self.assertEqual(self.tell("--thread", "5", "its follow-up").returncode, 0)
        self.assertEqual(self.record(6)["thread"], 5)
        brief = (self.calls / "stdin.5").read_text()
        self.assertIn("'another line'", brief)
        self.assertNotIn("first line", brief)

    def test_a_tell_while_a_run_has_taken_away_its_record_gets_its_own_id_and_runs_next(self):
        first, release = self.hold_first("first line", "    gone = path.read_text()\n    path.unlink()\n",
                                         "    path.write_text(gone)\n")
        done = self.tell("second line")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("tell 2: queued", done.stdout)
        self.assertEqual((self.record(2)["line"], self.record(2)["state"]), ("second line", "queued"))
        release()
        self.assertEqual(first.returncode, 0)
        self.assertEqual([(self.record(n)["line"], self.record(n)["state"]) for n in (1, 2)],
                         [("first line", "finished"), ("second line", "finished")])
        self.assertIn("second line", (self.calls / "stdin.1").read_text())
        self.assertEqual(self.tell("third line").returncode, 0)
        self.assertEqual(self.record(3)["line"], "third line")

    def test_a_queued_line_runs_under_its_own_timeout_not_its_holders(self):
        first, release = self.hold_first("first line")
        self.model("if n == 1:\n    mode = 'sleep'")
        done = self.tell("--timeout", "2", "short line")
        self.assertEqual(done.returncode, 0, done.stderr)
        started = time.monotonic()
        release()
        self.assertLess(time.monotonic() - started, 40, "the queued line ran under its holder's 7200s timeout")
        self.assertEqual(first.returncode, 0)
        self.assertEqual(self.record(1)["state"], "finished")
        record = self.record(2)
        self.assertEqual(record["state"], "limit")
        self.assertIn("2s timeout", record["reply"])

    def test_the_timeout_and_the_turn_limit_settle_limit(self):
        done = self.tell("--timeout", "2", "slow line", mode="sleep")
        self.assertEqual(done.returncode, 1, done.stderr)
        record = self.record(1)
        self.assertEqual(record["state"], "limit")
        self.assertIn("slow line", record["reply"])
        self.assertIn("began the work", self.git("show", "origin/main:HANDOFF.md"))
        done = self.tell("long line", mode="turns")
        self.assertEqual((done.returncode, self.record(2)["state"]), (1, "limit"))
        self.assertIn("long line", self.record(2)["reply"])

    def test_a_stopped_run_settles_failed(self):
        proc = self.tell("stop me", mode="sleep", wait=False)
        deadline = time.monotonic() + 60
        while not (self.calls / "started.0").exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.1)
        proc.send_signal(signal.SIGTERM)
        proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 1)
        record = self.record(1)
        self.assertEqual(record["state"], "failed")
        self.assertIn("stopped by SIGTERM", record["reply"])
        self.assertIn("stop me", record["reply"])

    def test_a_held_line_stays_queued_and_runs_first_next_time(self):
        self.toml(10 ** 9)
        done = self.tell("held line")
        self.assertEqual(done.returncode, 2, done.stderr)
        record = self.record(1)
        self.assertEqual(record["state"], "queued")
        self.assertRegex(record["held"], "below the disk floor")
        self.assertFalse(list(self.calls.glob("stdin.*")))
        self.toml(0)
        self.assertEqual(self.tell("next line").returncode, 0)
        self.assertEqual([self.record(n)["state"] for n in (1, 2)], ["finished", "finished"])
        self.assertIn("held line", (self.calls / "stdin.0").read_text())


    def settled(self, number):
        deadline = time.monotonic() + 60
        while self.record(number).get("state") in ("queued", "handing"):
            self.assertLess(time.monotonic(), deadline, self.record(number))
            time.sleep(0.05)
        return self.record(number)

    def test_a_detached_line_prints_its_id_at_once_and_a_child_of_its_own_session_runs_it(self):
        self.model("if n == 0:\n    (d / 'waiting').touch()\n    while not (d / 'release').exists():\n        time.sleep(0.02)")
        self.addCleanup(lambda: (self.calls / "release").touch())
        started = time.monotonic()
        done = self.tell("--detach", "--", "a line", "from the app")
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual((done.returncode, done.stdout.splitlines()[-1], done.stderr), (0, "1", ""))
        deadline = time.monotonic() + 60
        while not (self.calls / "waiting").exists():
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        self.assertEqual((self.record(1)["line"], self.record(1)["state"]), ("a line from the app", "queued"))
        (self.calls / "release").touch()
        self.assertEqual((self.settled(1)["state"], self.record(1)["reply"]), ("finished", "Reply 0."))
        self.assertIn("ceo: tell 1: Reply 0.", (self.repo / ".ceo" / "tell" / "1.log").read_text())
        follow = self.tell("--detach", "--thread", "1", "--", "a follow-up")
        self.assertEqual((follow.returncode, follow.stdout.splitlines()[-1]), (0, "2"))
        self.assertEqual((self.settled(2)["thread"], self.record(2)["reply"]), (1, "Reply 1."))
        refused = self.tell("--detach", "--thread", "9", "--", "x")
        self.assertEqual((refused.returncode, refused.stdout), (2, ""))

    def test_show_prints_the_thread_of_any_of_its_lines_and_awake_while_a_chat_has_its_newest(self):
        self.assertEqual(self.tell("first line").returncode, 0)
        self.assertEqual(self.tell("--thread", "1", "second line").returncode, 0)
        self.assertEqual(self.tell("another thread").returncode, 0)
        shown = [self.tell("--show", n) for n in ("1", "2")]
        self.assertEqual({one.stdout for one in shown}, {shown[0].stdout})
        got = json.loads(shown[0].stdout)
        self.assertEqual((got["id"], got["to"], got["awake"]), (1, None, False))
        self.assertEqual([(one["who"], one["text"]) for one in got["lines"]],
                         [("owner", "first line"), ("ceo", "Reply 0."), ("owner", "second line"), ("ceo", "Reply 1.")])
        self.assertEqual([one["at"] for one in got["lines"]], [self.record(1)["asked"], self.record(1)["time"],
                                                              self.record(2)["asked"], self.record(2)["time"]])
        tell = self.repo / ".ceo" / "tell"
        (tell / "4.json").write_text(json.dumps({"id": 4, "thread": 3, "line": "to the chat", "asked": "now", "state": "chat"}))
        got = json.loads(self.tell("--show", "3").stdout)
        self.assertEqual((got["awake"], [one["who"] for one in got["lines"]]), (True, ["owner", "ceo", "owner"]))
        (tell / "4.reply.json").write_text(json.dumps({"reply": "From the chat.", "acts": []}))
        self.assertEqual(json.loads(self.tell("--show", "4").stdout)["lines"][-1], {"who": "ceo", "text": "From the chat.", "at": None})
        for bad in ("9", "x", "-1", ""):
            done = self.tell("--show", bad)
            self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1), bad)

class Chat(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.empty = self.tmp / "empty"
        self.empty.mkdir()

    def herdr(self, body, name="main"):
        """A stand-in herdr in its own folder, which keeps its argv, folder, stdin and HERDR_ names in calls.json."""
        folder = self.tmp / f"bin-{name}"
        folder.mkdir()
        (folder / "herdr").write_text(f"#!{sys.executable}\nimport json, os, sys\nfrom pathlib import Path\n"
                                   f"Path({str(self.tmp / 'calls.json')!r}).write_text(json.dumps({{'argv': sys.argv[1:], "
                                   f"'cwd': os.getcwd(), 'stdin': sys.stdin.read(), "
                                   f"'env': sorted(k for k in os.environ if k.startswith('HERDR_'))}}))\n{body}\n")
        (folder / "herdr").chmod(0o755)
        return folder / "herdr"

    def hand(self, path=None, brew=None):
        """hand_to_chat with only `path` on PATH and the Homebrew herdr at `brew`, each of the teller's HERDR_ set."""
        mine = {name: "the-tellers-own" for name in ("HERDR_SESSION", "HERDR_PANE_ID", "HERDR_SOCKET_PATH", "HERDR_TAB_ID",
                                                     "HERDR_WORKSPACE_ID")}
        with patch.dict(os.environ, {"PATH": str(path or self.empty), **mine}), \
                patch.object(ceo_tell, "BREW", str(brew or self.tmp / "no-herdr")):
            return ceo_tell.hand_to_chat(self.tmp, "ceo-shop", "w1:p7", "the line")

    def test_the_chat_is_handed_one_line_that_no_flag_reads(self):
        path = self.tmp / ".ceo" / "tell" / "4.json"
        text = ceo_tell.chat_text(" -rm it\nnow\r\x00\x85\u2028\u2029\tplease\x7f ", 4, path)
        self.assertEqual([c for c in text if unicodedata.category(c) in ("Cc", "Zl", "Zp")], [], text)
        self.assertEqual(len(text.splitlines()), 1)
        self.assertFalse(text.startswith("-"), text)
        self.assertIn("(tell 4): -rm it now" + " " * 6 + "please | Decide", text)
        self.assertTrue(text.endswith(f" into {path}"), text)
        self.assertIn("`reply`", text)
        self.assertIn("`acts`", text)

    def test_the_fleet_has_one_reader_and_only_this_hosts_own_entry_counts(self):
        repo, home = self.tmp / "shop", self.tmp / "home"
        repo.mkdir()
        home.mkdir()
        own, fleet = {"folder": str(repo), "session": "s", "pane": "p"}, home / "fleet.json"
        cases = [("no fleet", None, None, False), ("an unreadable fleet", "{", None, False),
                 ("a folder for a fleet", "dir", None, False), ("a fleet with no list", "{}", None, False),
                 ("an empty list", {"ceos": []}, {}, True), ("only an ssh entry", {"ceos": [{**own, "ssh": "far"}]}, {}, True),
                 ("another folder", {"ceos": [{"folder": str(home)}]}, {}, True),
                 ("the own entry", {"ceos": [{**own, "ssh": "far", "pane": "q"}, own]}, own, False)]
        with patch.dict(os.environ, {"CEO_HOME": str(home)}):
            for why, body, entry, unlisted in cases:
                with self.subTest(why):
                    shutil.rmtree(fleet) if fleet.is_dir() else fleet.unlink(missing_ok=True)
                    if body == "dir":
                        fleet.mkdir()
                    elif body is not None:
                        fleet.write_text(body if isinstance(body, str) else json.dumps(body))
                    self.assertEqual((ceo_base.own_entry(repo), ceo_base.unlisted(repo)), (entry, unlisted))
        self.assertNotIn("fleet.json", Path(ceo_tell.__file__).read_text())

    def test_a_session_and_a_pane_are_each_one_printable_word_that_no_flag_reads(self):
        good = {"session": "ceo-shop", "pane": "w1:p7"}
        self.assertEqual(ceo_tell.pane_of(good), ("ceo-shop", "w1:p7"))
        self.assertEqual(ceo_tell.pane_of({"session": "!", "pane": "~-x"}), ("!", "~-x"))
        for bad in ("-x", "-", " ", "a b", " a", "a\n", "\x7f", "é", "pané", "", 7, None, ["p"]):
            for key in ("session", "pane"):
                with self.subTest(key=key, value=bad):
                    self.assertIsNone(ceo_tell.pane_of({**good, key: bad}))
        for entry in (None, {}, [], "s", {"session": "s"}, {"pane": "p"}):
            self.assertIsNone(ceo_tell.pane_of(entry))

    def test_herdr_is_called_outside_the_tellers_session_and_its_failure_is_kept_whole(self):
        self.assertEqual(self.hand(self.herdr("sys.exit(0)").parent), "")
        call = json.loads((self.tmp / "calls.json").read_text())
        self.assertEqual(call, {"argv": ["--session", "ceo-shop", "pane", "run", "w1:p7", "the line"],
                                "cwd": str(self.tmp), "stdin": "", "env": []})
        said = self.hand(self.herdr("print('no pane\\n  w1:p7\\there' + ' x' * 400, file=sys.stderr); sys.exit(3)", "a").parent)
        self.assertEqual(said, "herdr exited 3: " + ("no pane w1:p7 here" + " x" * 400)[:300])
        killed = self.hand(self.herdr("import signal; os.kill(os.getpid(), signal.SIGKILL)", "b").parent)
        self.assertEqual(killed, "herdr exited -9: ")

    def test_herdr_is_bounded_and_one_that_cannot_start_or_is_missing_is_said(self):
        self.assertEqual(ceo_tell.HAND, 30)
        with patch.object(ceo_tell, "HAND", 0.5):
            began = time.monotonic()
            said = self.hand(self.herdr("import time; time.sleep(60)").parent)
        self.assertLess(time.monotonic() - began, 20)
        self.assertEqual(said, "herdr could not run: it was still running at 0.5 s, so it was killed")
        broken = self.tmp / "bin-broken"
        broken.mkdir()
        (broken / "herdr").write_text("#!/nonexistent/interpreter\n")
        (broken / "herdr").chmod(0o755)
        self.assertRegex(self.hand(broken), r"^herdr could not run: \[Errno 2\] ")
        self.assertEqual(self.hand(), "no herdr is on PATH")
        unrunnable = self.tmp / "unrunnable"
        unrunnable.write_text("#!/bin/sh\n")
        self.assertEqual(self.hand(brew=unrunnable), "no herdr is on PATH")
        self.assertEqual(self.hand(brew=self.herdr("sys.exit(0)", "brew")), "")  # the Homebrew herdr, off PATH

    def test_a_handing_record_runs_once_its_teller_is_60_seconds_gone(self):
        folder = ceo_tell.folder(self.tmp)
        folder.mkdir(parents=True)
        for number, state, age in ((1, "chat", 600), (2, "handing", 61), (3, "handing", 50), (4, "queued", 0), (5, "handing", 900)):
            (folder / f"{number}.json").write_text(json.dumps({"id": number, "thread": number, "line": "l", "state": state}))
            os.utime(folder / f"{number}.json", (time.time() - age,) * 2)
        self.assertEqual([r["id"] for r in ceo_tell.queued(self.tmp)], [2, 4, 5])
        kept = {"id": 2, "thread": 2, "line": "l", "idea": 1, "asked": "t0", "timeout": 60, "herdr": "herdr exited 3: x"}
        self.assertEqual(ceo_tell.settled(kept, {"reply": "Done."}, "finished", "", "t1")["herdr"], "herdr exited 3: x")


if __name__ == "__main__":
    unittest.main()
