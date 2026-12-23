"""The hand that types the owner's line into a CEO's living chat (order 1126): when an input line is free for certain, which window
is the CEO's, what a look does with the line that waits, and what happens after a doubt. The window is a stand-in that holds what it
shows and writes what it is typed into a real session file; the hand as a process of its own is tested in test_tell_far.py."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import ceo_hand
import ceo_pen

E, LINE = "\x1b[", "─" * 40
CLAUDE = lambda *rows, above=f"{E}2m{LINE}{E}0m", below=LINE: "\r\n".join(["● Done.", "", above, *rows, below, "  ? for shortcuts"])
CODEX = lambda *rows, above="", below="": "\n".join(["• Done.", above, *rows, below, "  gpt · ~/shop"])
FREE, SHOWN = CLAUDE("❯\u00a0"), f"{E}0m{E}2mFind and fix a bug{E}0m"
BUSY = CLAUDE("❯\u00a0PRIVATEWORDS and hal")


class AnInputLine(unittest.TestCase):
    """Only the forms measured as free are free; everything else is his, and waits."""

    def test_an_empty_line_and_one_with_words_in_grey_that_nobody_typed_are_free(self):
        for why, agent, screen in (("empty", "claude", FREE), ("empty, in colour", "claude", CLAUDE(f"{E}38;2;1;2;3m❯{E}0m\u00a0{E}0m  ")),
                                   ("a dim suggestion", "claude", CLAUDE(f"❯\u00a0{SHOWN}")),
                                   ("a grey suggestion", "claude", CLAUDE(f"❯\u00a0{E}0m{E}38;2;95;95;95mfix the date{E}0m")),
                                   ("an older line of his above", "claude", "❯ yes, go\n" + FREE),
                                   ("a name in the row above", "claude", CLAUDE("❯\u00a0", above="──── shop ──")),
                                   ("OpenAI's words", "codex", CODEX(f"› {SHOWN}")), ("bold sign", "codex", CODEX(f"{E}1m›{E}0m {SHOWN}"))):
            with self.subTest(why):
                self.assertEqual(ceo_hand.unfinished(agent, screen), "")

    def test_whatever_else_stands_there_is_his_and_the_reason_never_quotes_it(self):
        paste = "[Pasted text #1 +4 lines]"
        for why, agent, screen in (("half a sentence", "claude", BUSY), ("one letter", "claude", CLAUDE("❯\u00a0y")),
                                   ("a space he typed and a word", "claude", CLAUDE(f"❯\u00a0{E}0m  a")),
                                   ("his words in another colour", "claude", CLAUDE(f"❯\u00a0{E}38;2;200;1;1m/clear{E}0m")),
                                   ("his words dim but not after a reset", "claude", CLAUDE(f"❯\u00a0{E}2mhis{E}0m")),
                                   ("a suggestion he went on with", "claude", CLAUDE(f"❯\u00a0{SHOWN} and more")),
                                   ("a paste", "claude", CLAUDE(f"❯\u00a0{paste}")), ("a dim paste", "claude", CLAUDE(f"❯\u00a0{E}0m{E}2m{paste}{E}0m")),
                                   ("a dim picture", "claude", CLAUDE(f"❯\u00a0{E}0m{E}2m[Image #2]{E}0m")),
                                   ("a second row", "claude", CLAUDE("❯\u00a0", "  the rest of it")), ("a menu", "claude", "Go on?\n❯ 1. Yes\n  2. No\n"),
                                   ("no box over it", "claude", CLAUDE("❯\u00a0", above="")), ("a name in the row below", "claude", CLAUDE("❯\u00a0", below="── x ──")),
                                   ("the last row", "claude", f"{LINE}\n❯\u00a0"), ("the first row", "claude", f"❯\u00a0\n{LINE}"),
                                   ("an older empty one above his", "claude", FREE + "\n" + BUSY), ("no line at all", "claude", "$ "), ("nothing", "claude", ""),
                                   ("OpenAI's own sign in Claude's window", "claude", CODEX(f"› {SHOWN}")),
                                   ("OpenAI with nothing", "codex", CODEX("› ")), ("OpenAI, his words", "codex", CODEX("› half a sente")),
                                   ("OpenAI, a dim paste", "codex", CODEX(f"› {E}0m{E}2m[Pasted Content #1 900 chars]{E}0m")),
                                   ("OpenAI, a second row", "codex", CODEX(f"› {SHOWN}", "  the rest")), ("OpenAI, a menu", "codex", CODEX("› 1. Yes", "  2. No"))):
            with self.subTest(why):
                said = ceo_hand.unfinished(agent, screen)
                self.assertEqual(said, "the line to write in is not free in the CEO's window")
        self.assertEqual(ceo_hand.unfinished("claude", None), ceo_hand.SILENT)


class Window:
    """A stand-in for ceo_hand.herdr: one session with agents; what the CEO's window shows, and what it does with a typed line."""

    def __init__(self, repo, chat):
        self.repo, self.chat, self.calls, self.typed = repo, chat, [], []
        self.show, self.screens, self.mute, self.fails, self.takes = FREE, [], False, False, True
        self.agents = [self.agent("w1:p2")]

    def agent(self, pane, agent="claude", status="idle", cwd=None):
        return {"pane_id": pane, "agent": agent, "agent_status": status, "cwd": str(cwd or self.repo), "focused": False}

    def status(self, said):
        self.agents[0]["agent_status"] = said

    def __call__(self, *args):
        self.calls.append(args[2:4] if args[0] == "--session" else args)
        if self.mute:
            return None
        if args == ("session", "list"):
            return "name status directory\nold stopped /x\n-flag running /x\nceo-shop running /x\n"
        assert args[:2] == ("--session", "ceo-shop"), args
        if args[2:] == ("agent", "list"):
            return json.dumps({"result": {"agents": self.agents}})
        if args[2:4] == ("pane", "read"):
            assert args[4:] == ("w1:p2", "--source", "visible", "--format", "ansi"), args
            return self.screens.pop(0) if self.screens else self.show
        assert args[2:5] == ("pane", "run", "w1:p2") and len(args) == 6, args
        self.typed.append(args[5])
        if self.takes:
            self.said(args[5])
        return None if self.fails else ""

    def said(self, text, at=None, **origin):
        """A row of the chat's session file: text typed by the owner's hand, or another origin."""
        stamp = datetime.fromtimestamp(at or time.time(), timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        row = {"type": "user", "uuid": f"r{time.time_ns()}", "timestamp": stamp, "entrypoint": "cli", "origin": origin or {"kind": "human"},
               "message": {"role": "user", "content": text}}
        with open(self.chat, "a") as file:
            file.write(json.dumps(row, separators=(",", ":")) + "\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo, self.home = self.tmp / "shop", self.tmp / "home"
        self.repo.mkdir()
        self.assertTrue(ceo_pen.beat(self.repo))
        self.chat = self.home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(self.repo)) / "one.jsonl"
        self.chat.parent.mkdir(parents=True)
        self.window = Window(self.repo, self.chat)
        env = {key: value for key, value in os.environ.items() if key != "CLAUDE_CONFIG_DIR"}
        for one in (patch.dict(os.environ, {**env, "HOME": str(self.home)}, clear=True), patch.object(ceo_hand, "herdr", self.window),
                    patch.object(ceo_hand, "program", return_value="herdr")):
            one.start()
            self.addCleanup(one.stop)

    def session(self, status="idle"):
        """Claude's own record of a session that runs in the folder now."""
        path = self.home / ".claude" / "sessions" / "s.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"pid": os.getpid(), "cwd": str(self.repo), "sessionId": "one", "kind": "interactive", "startedAt": 1, "status": status}))

    def give(self, number=7, words="check the blue notebook", back=("false",)):
        """Leave a line as `tell` does, no hand started: its text."""
        text = ceo_hand.chat_text(words, number, f"/x/{number}.reply.json")
        with patch.object(ceo_hand, "start"):
            ceo_hand.give(self.repo, number, text, list(back))
        return text

    def line(self):
        """The oldest line that waits, None for none."""
        return next((line for _, line in ceo_hand.lines(self.repo)), None)

    def died(self, ago=ceo_hand.CALM + 1, **more):
        """The oldest line as a hand leaves it that dies while it types."""
        (path, line), *_ = ceo_hand.lines(self.repo)
        ceo_hand.keep(path, line, state="typing", typed=time.time() - ago, why=ceo_hand.DOUBT, **more)

    def look(self):
        return ceo_hand.look(self.repo)


class WhichWindow(Base):
    def test_claudes_window_is_the_ceos_wherever_it_is_listed_and_openais_only_without_one(self):
        mine, other = self.window.agent("w1:p9"), self.window.agent("w1:p3", "codex")
        away = [self.window.agent("w1:p4", cwd=self.tmp), self.window.agent("w1:p5", agent=""), self.window.agent("-p6"), {"agent": "claude"}]
        for why, agents, pane in (("last", [other, *away[:3], mine], "w1:p9"), ("first", [mine, other], "w1:p9"), ("OpenAI's alone", [other], "w1:p3")):
            with self.subTest(why):
                self.window.agents = agents
                window, said = ceo_hand.chat(self.repo)
                self.assertEqual((window["session"], window["pane"], said), ("ceo-shop", pane, ""))
        self.window.agents = away[:3]
        self.assertEqual(ceo_hand.chat(self.repo), (None, ""))

    def test_a_pane_back_at_its_shell_is_no_living_ceo(self):
        for agent, status in ((None, "idle"), (None, "unknown"), ("", "idle"), (" ", "unknown")):
            with self.subTest(agent=agent, status=status):
                self.window.agents = [self.window.agent("w1:p2", agent=agent, status=status)]
                self.assertEqual(ceo_hand.chat(self.repo), (None, ""))
        for status in ("unknown", "", None, "working"):  # its agent is still there, whatever is known of what it does
            with self.subTest(status=status):
                self.window.agents = [self.window.agent("w1:p2", status=status)]
                self.assertEqual(ceo_hand.chat(self.repo)[0]["pane"], "w1:p2")

    def test_two_claude_windows_wait_and_say_so(self):
        self.window.agents = [self.window.agent("w1:p2"), self.window.agent("w1:p8")]
        self.give()
        self.assertFalse(self.look())
        self.assertEqual((self.line()["why"], self.window.typed), ("two chats of this project are open, and nothing tells them apart", []))

    def test_of_several_windows_the_one_whose_session_the_app_shows_is_the_ceos(self):
        named = lambda pane, **session: {**self.window.agent(pane), "agent_session": {"kind": "id", **session}}
        self.window.agents = [named("w1:p2", value="old"), named("w1:p8", value="one"), named("w1:p9"), {**self.window.agent("w1:p5"), "agent_session": None}]
        self.assertEqual(ceo_hand.chat(self.repo)[1], "two chats of this project are open, and nothing tells them apart", "no session runs")
        self.session()
        self.assertEqual(ceo_hand.chat(self.repo)[0]["pane"], "w1:p8")
        ceo_pen.drop(self.repo)
        self.assertEqual(ceo_hand.chat(self.repo)[0]["pane"], "w1:p8", "an earlier chat put the pen down, and this one keeps none")
        self.window.agents = self.window.agents[:1]
        self.assertEqual(ceo_hand.chat(self.repo)[0]["pane"], "w1:p2", "the only window there is")

    def test_an_open_window_is_the_ceos_though_no_chat_ever_kept_a_pen_and_the_folder_has_nothing_of_the_kernels(self):
        shutil.rmtree(self.repo / ".ceo")
        self.assertEqual(ceo_hand.chat(self.repo)[0]["pane"], "w1:p2")
        self.assertFalse((self.repo / ".ceo").exists(), "a look made something")
        text = self.give()
        self.assertTrue(self.look())
        self.assertEqual(self.window.typed, [text])

    def test_a_session_and_a_pane_are_each_one_printable_word_that_no_flag_reads(self):
        for good in ("w1:p7", "!", "~-x"):
            self.assertTrue(ceo_hand.WORD.fullmatch(good))
        for bad in ("-x", "-", " ", "a b", " a", "a\n", "\x7f", "é", "pané", ""):
            with self.subTest(bad):
                self.window.agents = [self.window.agent(bad)]
                self.assertEqual(ceo_hand.windows(self.repo), ([], True))

    def test_a_linked_folder_is_the_one_it_leads_to(self):
        (self.tmp / "link").symlink_to(self.repo)
        self.window.agents = [self.window.agent("w1:p2", cwd=self.tmp / "link")]
        for folder in (self.repo, self.tmp / "link"):
            self.assertEqual(ceo_hand.chat(folder)[0]["pane"], "w1:p2")

    def test_a_chat_that_put_its_pen_down_or_whose_window_is_gone_has_ended_and_a_silent_herdr_with_a_session_waits(self):
        ceo_pen.drop(self.repo)
        self.assertEqual(ceo_hand.chat(self.repo), (None, ""))  # another agent in the folder is no CEO's chat
        self.assertTrue(ceo_pen.beat(self.repo))
        old = (time.time() - ceo_pen.STALE - 60,) * 2
        os.utime(self.repo / ceo_pen.PEN, old)
        self.assertEqual(ceo_hand.chat(self.repo)[0]["pane"], "w1:p2", "a chat idle for long is still the CEO's")
        self.window.mute = True
        self.assertEqual(ceo_hand.chat(self.repo), (None, ""), "no session runs, and herdr says nothing")
        self.session()
        self.assertEqual(ceo_hand.chat(self.repo), (None, ceo_hand.SILENT))
        self.window.mute, self.window.agents = False, []
        self.assertEqual(ceo_hand.chat(self.repo), (None, ""), "herdr answered whole: no window of the CEO's is here")

    def test_an_ended_chat_stays_ended_whatever_a_headless_holder_writes_in_its_pen_until_a_chat_beats_it_again(self):
        old, ended = (time.time() - ceo_pen.STALE - 60,) * 2, (None, "")
        pen, here = self.repo / ceo_pen.PEN, lambda: ceo_hand.chat(self.repo)
        def hold():
            with ceo_pen.taken(self.repo, "the decider") as fd: self.assertIsNotNone(fd)
        with self.subTest("ended, then two holders in turn"):
            ceo_pen.drop(self.repo)
            for _ in range(2):
                hold()
                self.assertEqual(here(), ended)
        with self.subTest("a chat beats it again, idles, is held twice, and ends"):
            self.assertTrue(ceo_pen.beat(self.repo))
            os.utime(pen, old)
            for _ in range(2):
                hold()
                self.assertEqual(here()[0]["pane"], "w1:p2", "an idle chat is still open")
            ceo_pen.drop(self.repo)
            self.assertEqual(here(), ended)
        with self.subTest("the pen a holder made tells of no chat, one that opened and ended while it was held does"):
            pen.unlink()
            hold()
            hold()
            self.assertEqual(here()[0]["pane"], "w1:p2", "no chat ever kept this pen")
            with ceo_pen.taken(self.repo, "the decider") as fd:
                self.assertIsNotNone(fd)
                self.assertTrue(ceo_pen.beat(self.repo))
                self.assertEqual(ceo_pen.holder(self.repo), "the decider")
                ceo_pen.drop(self.repo)
                self.assertEqual(here(), ended)
            self.assertEqual(here(), ended)
            hold()
            self.assertEqual(here(), ended)
        with self.subTest("a chat that ends while a holder takes its pen"):
            self.assertTrue(ceo_pen.beat(self.repo))
            os.utime(pen, old)
            write, ending = ceo_pen.write, threading.Thread(target=ceo_pen.drop, args=(self.repo,))
            def slow(*args, **more):
                ending.start()
                ending.join(0.2)
                write(*args, **more)
            with patch.object(ceo_pen, "write", slow): hold()
            ending.join()
            self.assertEqual(here(), ended, "the take wrote the ended chat's clock back")


class ALook(Base):
    def test_a_line_waits_for_his_sentence_with_why_and_is_typed_once_whole_after_it(self):
        text = self.give()
        self.window.show = BUSY
        for _ in range(3):
            self.assertFalse(self.look())
        self.assertEqual((self.line()["state"], self.line()["why"], self.window.typed), ("to type", "the line to write in is not free in the CEO's window", []))
        kept = "".join(path.read_text() for path in (self.repo / ceo_hand.HAND).iterdir() if path.is_file())
        self.assertNotIn("PRIVATE", kept, "what stands in his window was kept")
        self.window.show = FREE
        self.assertTrue(self.look())
        self.assertEqual((self.window.typed, self.line()), ([text], None))
        self.assertEqual(self.window.calls[-2:], [("pane", "read"), ("pane", "run")], "the look is not the last thing before it types")
        self.assertEqual({call for call in self.window.calls}, {("session", "list"), ("agent", "list"), ("pane", "read"), ("pane", "run")})

    def test_a_letter_typed_between_two_looks_keeps_the_line_and_leaves_no_doubt(self):
        self.give()
        self.window.screens = [FREE, BUSY]
        self.assertFalse(self.look())
        self.assertEqual((self.line()["state"], self.line()["typed"], self.window.typed), ("to type", None, []))
        self.assertTrue(self.look())
        self.assertEqual(len(self.window.typed), 1)

    def test_the_line_is_marked_before_it_is_typed(self):
        self.give()
        seen, run = [], self.window.__call__
        def herdr(*args):
            seen.extend([self.line()["state"]] if args[2:4] == ("pane", "run") else [])
            return run(*args)
        with patch.object(ceo_hand, "herdr", herdr):
            self.assertTrue(self.look())
        self.assertEqual(seen, ["typing"])

    def test_a_ceo_at_work_is_handed_a_new_line_and_one_that_asks_him_something_is_not(self):
        self.give()
        self.window.status("blocked")
        self.assertFalse(self.look())
        self.assertEqual((self.line()["why"], self.window.typed), ("the CEO's window asks you something", []))
        self.window.status("working")
        self.assertTrue(self.look())
        self.assertEqual(len(self.window.typed), 1)

    def test_lines_go_in_their_order_and_none_overtakes_one_that_waits(self):
        first, second = self.give(7, "first"), self.give(8, "second")
        self.died(ago=0)
        self.assertFalse(self.look())
        self.assertEqual(self.window.typed, [], "the second line overtook the first")
        self.died()
        self.assertTrue(self.look() and self.look())
        self.assertEqual(self.window.typed, [first, second])


class AfterADoubt(Base):
    """The conversation decides, never herdr's exit; a line it does not hold goes again only to a CEO that rests."""

    def test_a_hand_that_died_right_after_typing_leaves_one_arrival(self):
        text = self.give()
        self.died(ago=0)
        self.window.said(text)
        self.window.status("working")
        self.assertTrue(self.look())
        self.assertEqual((self.window.typed, self.line()), ([], None))

    def test_a_hand_that_died_right_before_typing_types_again_once_the_ceo_rests_and_not_at_once(self):
        text = self.give()
        for why, ago, status, claudes, show in (("just now", 1, "idle", "idle", FREE), ("at work", 60, "working", "idle", FREE), ("unknown", 60, "unknown", "idle", FREE),
                                                ("at work by Claude's own record", 60, "idle", "busy", FREE), ("his sentence", 60, "idle", "idle", BUSY)):
            with self.subTest(why):
                self.died(ago)
                self.window.status(status)
                self.session(claudes)
                self.window.show = show
                self.assertFalse(self.look())
                self.assertEqual((self.window.typed, self.line()["state"]), ([], "typing"))
        self.window.show = FREE
        self.assertTrue(self.look())
        self.assertEqual((self.window.typed, self.line()), ([text], None))

    def test_a_herdr_that_failed_is_a_doubt_whether_the_line_arrived_or_not(self):
        for arrived in (True, False):
            with self.subTest(arrived=arrived):
                self.window.typed.clear()
                self.window.takes, self.window.fails = arrived, True
                self.give(7 + arrived)
                self.assertFalse(self.look())
                self.assertEqual((self.line()["state"], self.line()["why"]), ("typing", ceo_hand.DOUBT))
                self.window.takes, self.window.fails = True, False
                self.assertEqual(self.look(), arrived, "it was typed again at once")
                self.assertEqual(len(self.window.typed), 1)
                if not arrived:
                    self.died()
                    self.assertTrue(self.look())
                    self.assertEqual(len(self.window.typed), 2)
                self.assertIsNone(self.line())

    def test_only_the_line_itself_said_since_it_was_given_is_the_line(self):
        text = ceo_hand.chat_text("check the blue notebook", 7, "/x")
        self.window.said(text)  # an earlier project's line of the same number and words
        time.sleep(0.01)
        given = self.give()
        for why, row, origin in (("another line of that number", ceo_hand.chat_text("check the red one", 7, "/x"), {}),
                                 ("the same words under another number", ceo_hand.chat_text("check the blue notebook", 17, "/x"), {}),
                                 ("his words about it", f"I wrote: {given}", {}), ("a program that quotes it", given, {"kind": "coordinator"})):
            with self.subTest(why):
                self.window.said(row, **origin)
                self.died(ago=0)
                self.assertFalse(self.look())
        self.window.said(given[:60])  # the terminal cut the row
        self.assertTrue(self.look())
        self.assertEqual(self.window.typed, [])

    def test_a_line_in_the_chat_of_another_login_or_with_a_secret_that_is_never_shown_is_known(self):
        self.window.chat = self.home / ".claude-b" / self.chat.relative_to(self.home / ".claude")
        self.window.chat.parent.mkdir(parents=True)
        for number, words in ((7, "check it"), (8, "the password: hunter2hunter2 goes in")):
            text = self.give(number, words)
            self.died(ago=0)
            self.window.said(text)
            self.assertTrue(self.look(), words)
        self.assertEqual(self.window.typed, [])

    def test_openais_own_window_tells_whether_the_line_is_there(self):
        self.window.agents = [self.window.agent("w1:p2", "codex")]
        self.window.show, text = CODEX(f"› {SHOWN}"), self.give()
        self.died()
        self.assertTrue(self.look())
        self.assertEqual(self.window.typed, [text])
        self.give(8)
        self.died()
        self.window.show = f"› The owner tells you (tell 8): check the blue notebook | Decide\n{self.window.show}"
        self.assertTrue(self.look())
        self.assertEqual(self.window.typed, [text])


class AChatThatEnded(Base):
    def test_one_fresh_run_takes_the_line_and_only_once_the_chat_ended(self):
        asked = self.tmp / "asked"
        self.give(back=(sys.executable, "-c", f"open({str(asked)!r}, 'a').write('x')"))
        self.session()
        self.window.mute = True
        self.assertFalse(self.look())
        self.assertEqual((self.line()["why"], asked.exists()), (ceo_hand.SILENT, False), "a fresh run while the session still runs")
        ceo_pen.drop(self.repo)
        (self.home / ".claude" / "sessions" / "s.json").unlink()
        self.assertTrue(self.look())
        self.assertEqual((asked.read_text(), self.line(), self.window.typed), ("x", None, []))

    def test_a_line_the_ended_chat_had_read_goes_to_no_run_and_one_no_run_could_take_waits(self):
        text = self.give()
        ceo_pen.drop(self.repo)
        self.assertFalse(self.look())
        self.assertEqual(self.line()["why"], "the chat ended, and no fresh run could take it yet")
        self.died()
        self.window.said(text)
        self.assertTrue(self.look())


class Herdr(unittest.TestCase):
    """How herdr is called: outside the caller's own session, bounded, and any failure is no answer."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "empty").mkdir()

    def herdr(self, body, name="main"):
        path = self.tmp / f"bin-{name}" / "herdr"
        path.parent.mkdir()
        path.write_text(f"#!{sys.executable}\nimport json, os, sys\nprint(json.dumps([sys.argv[1:], sys.stdin.read(), "
                        f"sorted(k for k in os.environ if k.startswith('HERDR_'))]), flush=True)\n{body}\n")
        path.chmod(0o755)
        return path

    def ask(self, path=None, brew=None):
        mine = {name: "the-callers-own" for name in ("HERDR_SESSION", "HERDR_PANE_ID", "HERDR_SOCKET_PATH", "HERDR_TAB_ID", "HERDR_WORKSPACE_ID")}
        with patch.dict(os.environ, {"PATH": str(path or self.tmp / "empty"), **mine}), patch.object(ceo_hand, "BREW", str(brew or self.tmp / "none")):
            return ceo_hand.herdr("--session", "ceo-shop", "pane", "run", "w1:p7", "the line")

    def test_it_is_called_outside_the_callers_session_and_a_failure_is_no_answer(self):
        self.assertEqual(json.loads(self.ask(self.herdr("").parent)), [["--session", "ceo-shop", "pane", "run", "w1:p7", "the line"], "", []])
        self.assertIsNone(self.ask(self.herdr("sys.exit(3)", "a").parent))
        self.assertIsNone(self.ask(self.herdr("import signal; os.kill(os.getpid(), signal.SIGKILL)", "b").parent))
        self.assertIn("\ufffd", self.ask(self.herdr("sys.stdout.buffer.write(b'\\xff')", "c").parent))

    def test_it_is_bounded_and_one_that_is_missing_or_cannot_start_is_no_answer(self):
        self.assertLessEqual(ceo_hand.BOUND, 30)
        began = time.monotonic()
        with patch.object(ceo_hand, "BOUND", 0.5):
            self.assertIsNone(self.ask(self.herdr("import time; time.sleep(60)").parent))
        self.assertLess(time.monotonic() - began, 20)
        broken = self.herdr("", "broken")
        broken.write_text("#!/nonexistent/interpreter\n")
        self.assertIsNone(self.ask(broken.parent))
        self.assertIsNone(self.ask())
        unrunnable = self.tmp / "unrunnable"
        unrunnable.write_text("#!/bin/sh\n")
        self.assertIsNone(self.ask(brew=unrunnable))
        self.assertIsNotNone(self.ask(brew=self.herdr("", "brew")))  # the Homebrew herdr, off PATH

    def test_a_machine_without_herdr_has_no_living_chat_to_wait_for(self):
        repo = self.tmp / "shop"
        repo.mkdir()
        self.assertTrue(ceo_pen.beat(repo))
        with patch.dict(os.environ, {"PATH": str(self.tmp / "empty")}), patch.object(ceo_hand, "BREW", str(self.tmp / "none")):
            self.assertEqual(ceo_hand.chat(repo), (None, ""))


class OneHand(Base):
    def test_one_hand_a_folder_and_none_where_nothing_waits(self):
        with patch.object(subprocess, "Popen") as hands:
            ceo_hand.start(self.repo)
            ceo_hand.start(self.tmp / "nowhere")
            self.assertEqual((hands.call_count, (self.repo / ceo_hand.HAND).exists()), (0, False))
            self.give()
            fd = ceo_hand.claim(self.repo)
            ceo_hand.start(self.repo)
            self.assertEqual(hands.call_count, 0, "a second hand beside a living one")
            self.assertIsNone(ceo_hand.claim(self.repo))
            os.close(fd)  # it died
            ceo_hand.start(self.repo)
        self.assertEqual(hands.call_args.args[0][2:], [str(Path(ceo_hand.__file__).resolve()), "type", str(self.repo)])
        self.assertTrue(hands.call_args.kwargs["start_new_session"], "the hand dies with the app")

    def test_the_hand_goes_on_until_no_line_waits_and_takes_one_that_came_as_it_ended(self):
        texts, lines = [self.give(7, "first")], ceo_hand.lines
        def late(folder):  # the second line comes when the hand saw no other and still holds the lock
            found = lines(folder)
            if not found and len(texts) == 1:
                texts.append(self.give(8, "second"))
            return found
        self.window.screens = [BUSY, FREE, FREE]
        with patch.object(ceo_hand, "EVERY", 0.01), patch.object(ceo_hand, "lines", late):
            ceo_hand.main(self.repo)
        self.assertEqual((self.window.typed, self.line()), (texts, None))


if __name__ == "__main__":
    unittest.main()
