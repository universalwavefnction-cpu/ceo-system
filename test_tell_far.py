"""The app's line to the CEO of a far project, or of one that another CEO leads (`led_by`), whose chat lives in this machine's herdr
(bug 256, orders 1126 and 1248): `tools/reach.py tell` and `thread` with a scratch fleet, a stand-in ssh, a stand-in python for the far ceo.py, a stand-in herdr that lists the chat, and
the real hand (ceo_hand.py), a process of its own that types the line once the window is free."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import ceo_hand
import ceo_pen
from test_tell_line import REACH, ran, stand_in

HERDR = """#!{python}
import json, sys
from pathlib import Path
here = Path({here!r})
args = sys.argv[1:]
if args == ["session", "list"]:
    print("name status directory\\nceo-far running /x")
elif args[2:] == ["agent", "list"]:
    print(json.dumps({{"result": {{"agents": json.loads((here / "agents").read_text())}}}}))
elif args[2:4] == ["pane", "read"]:
    print("─" * 9 + "\\n❯\u00a0" + (here / "half").read_text() + "\\n" + "─" * 9)
elif args[2:4] == ["pane", "run"]:
    with open(here / "typed", "a") as typed:
        typed.write(json.dumps(args) + "\\n")
else:
    sys.exit(2)
"""


class FarChat(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.work, ignore_errors=True)
        self.repo, bins, self.record = self.work / "far", self.work / "bin", self.work / "argv.jsonl"
        self.repo.mkdir()
        bins.mkdir()
        self.ssh_log = self.work / "ssh.log"
        (bins / "ssh").write_text(f'#!/bin/sh\nfor last; do target=$here; here=$last; done\nprintf "%s\\n" "$target" >> '
                                  f'{shlex.quote(str(self.ssh_log))}\nexec sh -c "$last"\n')
        (bins / "herdr").write_text(HERDR.format(python=sys.executable, here=str(self.work)))
        for name in ("ssh", "herdr"):
            (bins / name).chmod(0o755)
        self.python = stand_in(self.work / "python", self.record, out="7\n")
        self.env = {**os.environ, "HOME": str(self.work / "home"), "CEO_HOME": str(self.work / "home"), "PATH": f"{bins}{os.pathsep}{os.environ['PATH']}"}
        (self.work / "home").mkdir()
        self.fleet()
        self.agents()
        self.half("")
        self.assertTrue(ceo_pen.beat(self.repo))

    def fleet(self, **fields):
        entry = dict(name="far", host="far.test", ssh="far.test", folder=str(self.repo), kernel="/k/ceo.py",
                     python=str(self.python))
        (self.work / "home" / "fleet.json").write_text(json.dumps({"ceos": [{**entry, **fields}]}))

    def agents(self, **fields):
        row = dict(agent="claude", agent_status="idle", cwd=str(self.repo), pane_id="w1:p2")
        (self.work / "agents").write_text(json.dumps([{**row, **fields}]))

    def half(self, words):
        """What stands in the chat's input line."""
        (self.work / "half.new").write_text(words)
        (self.work / "half.new").replace(self.work / "half")

    def age(self, seconds):
        os.utime(self.repo / ceo_pen.PEN, (time.time() - seconds,) * 2)

    def reach(self, *args):
        done = subprocess.run([sys.executable, str(REACH), *args], env=self.env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def handed(self):
        """Wait until no line waits here: what the chat was typed, each time."""
        until = time.monotonic() + 30
        while ceo_hand.lines(self.repo):
            self.assertLess(time.monotonic(), until, "a line still waits")
            time.sleep(0.05)
        typed = self.work / "typed"
        rows = [json.loads(row) for row in typed.read_text().splitlines()] if typed.exists() else []
        self.assertTrue(all(row[:5] == ["--session", "ceo-far", "pane", "run", "w1:p2"] and len(row) == 6 for row in rows), rows)
        return [row[5] for row in rows]

    def tell(self):
        """What the chat was typed, None when nothing was."""
        self.assertEqual(self.reach("tell", "far", "--", "Check the blue notebook"), "7\n")
        asked, typed = [row["argv"][1:] for row in ran(self.record)], self.handed()
        self.assertEqual(asked, [["tell", "--detach", *(["--chat"] if typed else []), "--", "Check the blue notebook"]])
        self.assertLess(len(typed), 2)
        return typed[0] if typed else None

    def stands(self):
        """How the line stands, as `thread` tells the app."""
        told = {"id": 7, "awake": True, "lines": [{"who": "owner", "text": "Check the blue notebook", "at": None, "id": 7, "stands": "handed over"},
                                                  {"who": "owner", "text": "older", "at": None, "id": 5}]}
        stand_in(self.python, self.record, out=json.dumps(told) + "\n")
        said = json.loads(self.reach("thread", "far", "7"))
        self.assertEqual(said["lines"][1], told["lines"][1])
        return said["lines"][0]["stands"]

    def test_a_chat_idle_for_days_is_still_handed_the_line(self):
        self.age(3 * 86400)
        self.assertIn("Check the blue notebook", self.tell() or "")

    def test_an_idle_chat_is_handed_the_line_while_a_headless_holder_has_the_pen(self):
        self.age(ceo_pen.STALE + 5)
        with ceo_pen.taken(self.repo, "the decider") as held:
            self.assertIsNotNone(held)
            self.assertIn("Check the blue notebook", self.tell() or "")

    def test_a_chat_that_exited_to_its_shell_is_handed_nothing(self):
        self.agents(agent="", agent_status="unknown")
        self.assertIsNone(self.tell())

    def test_another_agent_in_the_folder_is_handed_nothing_once_the_chat_ended(self):
        ceo_pen.drop(self.repo)
        self.assertIsNone(self.tell())

    def test_the_reply_goes_to_the_ssh_target_with_its_user_never_the_label(self):
        self.fleet(host="The build server", ssh="ceo@far.invalid")
        text = self.tell() or ""
        self.assertTrue(text.endswith(f" into ceo@far.invalid:{self.repo}/.ceo/tell/7.reply.json"), text)
        self.assertEqual(self.ssh_log.read_text(), "ceo@far.invalid\n")

    def led(self, **fields):
        """far's folder is lead's now, whose chat is open and keeps no pen; ferry, with fields, is led by a project lead leads."""
        self.ferry = self.work / "ferry"
        self.ferry.mkdir()
        shutil.rmtree(self.repo / ".ceo")
        one = lambda name, folder, **more: dict(name=name, host=name, folder=str(folder), python=str(self.python), **more)
        (self.work / "home" / "fleet.json").write_text(json.dumps({"ceos": [
            one("lead", self.repo), one("deck", self.work / "deck", led_by="lead"), one("ferry", self.ferry, led_by="deck", **fields)]}))

    def test_a_led_projects_line_goes_to_its_leaders_window_and_names_it_while_record_reply_and_run_stay_with_the_project(self):
        for ssh, at in (({}, ""), (dict(ssh="far.test", kernel="/k/ceo.py"), "far.test:")):
            with self.subTest(ssh=ssh):
                for path in (self.record, self.work / "typed", self.ssh_log):
                    path.unlink(missing_ok=True)
                shutil.rmtree(self.work / "ferry", ignore_errors=True)
                (self.repo / ".ceo").mkdir(exist_ok=True)
                self.agents()
                self.led(**ssh)
                stand_in(self.python, self.record, out="7\n")
                self.half("his words")
                self.assertEqual(self.reach("tell", "ferry", "--", "Paint the deck"), "7\n")
                told = {"id": 7, "lines": [{"who": "owner", "text": "Paint the deck", "id": 7, "stands": "handed over"}]}
                stand_in(self.python, self.record, out=json.dumps(told) + "\n")
                stands = lambda project: json.loads(self.reach("thread", project, "7"))["lines"][0]["stands"]
                self.assertRegex(stands("ferry"), "^waiting: ")
                self.assertEqual(stands("lead"), "handed over", "line 7 of the leader's own is another one")
                self.half("")
                text, = self.handed()
                self.assertTrue(text.startswith("The owner tells you (tell 7): Paint the deck | Decide and act as the CEO, then write "), text)
                self.assertTrue(text.endswith(f" for ferry, the project it is about, into {at}{self.ferry}/.ceo/tell/7.reply.json"), text)
                self.half("his words")
                stand_in(self.python, self.record, out="8\n")
                self.reach("tell", "ferry", "--", "And the mast")
                self.agents(agent="")  # the leader's chat ends while the line waits
                self.assertEqual(len(self.handed()), 1)
                asked = [(row["argv"][1:], row["cwd"]) for row in ran(self.record) if "--show" not in row["argv"]]
                self.assertEqual(asked, [(["tell", "--detach", "--chat", "--", "Paint the deck"], str(self.ferry)),
                                         (["tell", "--detach", "--chat", "--", "And the mast"], str(self.ferry)),
                                         (["tell", "--detach", "--requeue", "8"], str(self.ferry))])

    def test_a_led_projects_line_goes_to_a_run_of_its_own_once_its_leaders_chat_is_closed(self):
        self.led()
        self.agents(agent="")
        self.reach("tell", "ferry", "--", "Paint the deck")
        self.assertEqual([(row["argv"][1:], row["cwd"]) for row in ran(self.record)], [(["tell", "--detach", "--", "Paint the deck"], str(self.ferry))])
        self.assertEqual(self.handed(), [])

    def test_a_line_that_waits_in_a_led_projects_own_folder_says_why_and_its_hand_goes_on(self):
        self.led()
        (self.ferry / ceo_hand.HAND).mkdir(parents=True)
        ceo_hand.keep(self.ferry / ceo_hand.HAND / "1.json", dict(id=7, ssh=None, text="x", back=["true"], since=1), state="to type", why="his words")
        told = {"id": 7, "lines": [{"who": "owner", "text": "x", "id": 7, "stands": "handed over"}]}
        stand_in(self.python, self.record, out=json.dumps(told) + "\n")
        self.assertEqual(json.loads(self.reach("thread", "lead", "7"))["lines"][0]["stands"], "handed over", "it is not the leader's")
        self.assertEqual(json.loads(self.reach("thread", "ferry", "7"))["lines"][0]["stands"], "waiting: his words")
        until = time.monotonic() + 30
        while ceo_hand.lines(self.ferry):
            self.assertLess(time.monotonic(), until, "no hand was started for it")
            time.sleep(0.05)

    def kill(self):
        """End the hand as kill -9 does, and free the window: its line is still here."""
        self.assertEqual(subprocess.run(["pkill", "-9", "-f", f"ceo_hand.py type {self.repo}"], timeout=30).returncode, 0, "no hand was at it")
        self.half("")
        time.sleep(2.5)
        self.assertEqual(len(ceo_hand.lines(self.repo)), 1, "the hand outlived kill -9")

    def test_a_line_behind_his_half_sentence_waits_with_why_and_a_killed_hand_is_started_again_by_the_app(self):
        self.half("PRIVATEWORDS and hal")
        self.assertEqual(self.reach("tell", "far", "--", "Check the blue notebook"), "7\n")
        until = time.monotonic() + 30
        while "not free" not in (said := self.stands()):
            self.assertLess(time.monotonic(), until, said)
            time.sleep(0.1)
        self.assertEqual(said, "waiting: the line to write in is not free in the CEO's window")
        self.kill()
        self.stands()
        self.assertEqual(len(self.handed()), 1)
        self.assertEqual(self.stands(), "handed over")
        self.assertNotIn("PRIVATE", "".join(path.read_text() for path in (self.repo / ceo_hand.HAND).iterdir()))

    def test_a_killed_hand_is_started_again_by_the_next_pull_with_the_app_closed(self):
        self.half("half a sentence")
        self.reach("tell", "far", "--", "Check the blue notebook")
        self.kill()
        subprocess.run([sys.executable, str(REACH.with_name("fleet.py")), "pull"], env=self.env, capture_output=True, timeout=120)
        self.assertEqual(len(self.handed()), 1)

    def test_a_line_whose_chat_ends_while_it_waits_goes_to_one_fresh_run_on_its_server(self):
        self.half("half a sentence")
        self.reach("tell", "far", "--", "Check the blue notebook")
        ceo_pen.drop(self.repo)
        self.assertEqual(self.handed(), [])
        self.assertEqual([row["argv"][1:] for row in ran(self.record)],
                         [["tell", "--detach", "--chat", "--", "Check the blue notebook"], ["tell", "--detach", "--requeue", "7"]])


if __name__ == "__main__":
    unittest.main()
