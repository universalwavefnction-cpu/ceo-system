"""A chat goes on only with a fresh pen while a headless ruling can still change main: real `ceo.py session`, `ceo.py
decide`, git and origin, a stand-in Claude that runs the session's own hooks, and a git whose push to main waits on a
file. Only the pen's wait clock runs fast (a hook's WAIT passes in a fraction of a second); the ruling's locks are real."""
import hashlib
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

import ceo
import ceo_decisions
import ceo_pen
import ceo_ruling
from test_ceo import order_text
from test_tick import TickCase

FAST = "ceo_pen.time = SimpleNamespace(time=time.time, sleep=time.sleep, monotonic=lambda: 1000 * time.monotonic())\n"
CHAT = """import contextlib, io, json, runpy, shlex, sys, time
from pathlib import Path
from types import SimpleNamespace
root = Path(__file__).resolve().parent
hooks = json.loads(sys.argv[sys.argv.index("--settings") + 1])["hooks"]
(root / "chat-open").touch()

def run(event):  # the session's own hook, run as Claude Code runs it; only the pen's wait clock is fast
    hook = shlex.split(hooks[event][0]["hooks"][0]["command"])
    sys.path.insert(0, str(Path(hook[1]).parent))
    import ceo_pen
    """ + FAST + """    sys.argv, out = hook[1:], io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            runpy.run_path(hook[1], run_name="__main__")
        code = 0
    except SystemExit as stopped:
        code = stopped.code
    return {"code": code, "stdout": out.getvalue(), "age": time.time() - (root / "repo" / ceo_pen.PEN).stat().st_mtime}

for n in (1, 2):
    while not (root / f"prompt-{n}").exists():
        time.sleep(.02)
    seen = {event: run(event) for event in ("UserPromptSubmit", "PostToolUse")}
    (root / f"seen-{n}.json").write_text(json.dumps(seen))
while not (root / "close-chat").exists():
    time.sleep(.02)
"""
GIT = """import os, sys, time
from pathlib import Path
args = sys.argv[1:]
if args[:3] == ["push", "-q", "origin"] and args[-1].endswith(":refs/heads/main"):
    root = Path(__file__).resolve().parents[1]
    (root / "push-started").touch()
    end = time.monotonic() + 30
    while not (root / "release-push").exists() and time.monotonic() < end:
        time.sleep(.02)
os.execv(REAL, [REAL, *args])
"""


class Pen(TickCase):
    def setUp(self):
        super().setUp()
        self.slug, self.origin = "001-stopped", self.tmp / "origin.git"
        self.commit_order(self.slug + ".md")
        self.git("init", "--bare", "-q", str(self.origin))
        self.git("remote", "add", "origin", str(self.origin))
        self.git("push", "-q", "-u", "origin", "main")
        slow = self.tmp / "slow-bin"
        slow.mkdir()
        (slow / "git").write_text(f"#!{sys.executable}\nREAL = {shutil.which('git', path=self.env['PATH'])!r}\n" + GIT)
        (slow / "git").chmod(0o755)
        self.env["PATH"] = f"{slow}{os.pathsep}{self.env['PATH']}"
        stall = dict(slug=self.slug, since=ceo.now(), last_progress=time.time() - 1500, state="failed", last_log="")
        self.key = ceo_decisions.identity(stall)
        folder = self.repo / ".ceo" / "decisions" / self.key
        folder.mkdir(parents=True)
        ceo.write_json(folder / "stall.json", stall)
        ceo_ruling.keep_answer(folder, json.dumps({"decision": "cut", "reason": "The stopped order cannot land."}))

    def ceo_bg(self, *args, env=None):
        proc = super().ceo_bg(*args, env=env)
        self.addCleanup(self.let_go)  # before its kill: no stand-in waits on a file a failed test never wrote
        return proc

    def let_go(self):
        for name in ("release-push", "finish-check", "prompt-1", "prompt-2", "close-chat"):
            (self.tmp / name).touch()

    def cut(self):
        return f"orders/{self.slug}.cut" in self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main",
                                                     "orders/").splitlines()

    def stale(self):
        pen = self.repo / ceo_pen.PEN
        pen.parent.mkdir(parents=True, exist_ok=True)
        pen.touch()
        os.utime(pen, (time.time() - ceo_pen.STALE - 60,) * 2)

    def ruling_in_flight(self):
        """`ceo.py decide` on the kept cut, its push to origin's main held until release-push."""
        ruling = self.ceo_bg("decide", self.key)
        self.wait_for((self.tmp / "push-started").exists, "the ruling's push to main began")
        self.assertFalse(self.cut(), "the push is still in flight")
        return ruling

    def chat(self):
        """`ceo.py session` on the stand-in Claude, open."""
        claude = self.tmp / "claude"
        claude.write_text(f"#!{sys.executable}\n" + CHAT)
        claude.chmod(0o755)
        with (self.repo / "ceo.toml").open("a") as config:
            config.write(f"session = {json.dumps(shlex.quote(str(claude)))}\n")
        return self.ceo_bg("session")

    def test_a_rulings_long_check_holds_no_prompt_and_the_woken_pen_keeps_it_off_main(self):
        # A kept round's draft gate, rechecked under the record lock for as long as it runs: the prompt is taken at once
        # with the pen made fresh, and the ruling, reading the clock once its check ends, saves nothing.
        checked_base = self.git("rev-parse", "HEAD")
        gate = self.repo / "gate.sh"
        gate.write_text(f"#!/bin/sh\ntouch {shlex.quote(str(self.tmp / 'checking'))}\n"
                        f"while [ ! -f {shlex.quote(str(self.tmp / 'finish-check'))} ]; do sleep .02; done\n")
        gate.chmod(0o755)
        self.git("add", "gate.sh")
        self.git("commit", "-qm", "main changes the draft gate after the earlier check")
        self.git("push", "-q", "origin", "main")
        folder = self.repo / ".ceo" / "decisions" / self.key
        answer = json.dumps({"decision": "round", "reason": "Correct the stopped order.",
                             "order": order_text("test -f built", goal="Build it after the correction.")})
        ceo_ruling.keep_answer(folder, answer)
        ceo.write_json(folder / "checked.json", {"answer": hashlib.sha256(answer.encode()).hexdigest(),
                                                 "base": checked_base, "refused": None})
        chat = self.chat()
        self.wait_for((self.tmp / "chat-open").exists, "the CEO chat opened")
        self.stale()
        ruling = self.ceo_bg("decide", self.key)
        self.wait_for((self.tmp / "checking").exists, "the kept round started its gate recheck")
        self.assertTrue(ceo.held(self.repo / ceo_pen.SAVE), "the recheck holds the record lock")
        (self.tmp / "prompt-1").touch()
        self.wait_for((self.tmp / "seen-1.json").exists, "the chat ran its hooks", timeout=10)
        seen = json.loads((self.tmp / "seen-1.json").read_text())
        self.assertEqual([(one["code"], one["stdout"]) for one in seen.values()], [(0, "")] * 2, seen)
        self.assertLess(seen["UserPromptSubmit"]["age"], 60, "the prompt was taken with the pen stale")
        (self.tmp / "finish-check").touch()
        _, errors = ruling.communicate(timeout=60)
        self.assertEqual(ruling.returncode, 0, errors)
        on_origin = self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main", "orders/").splitlines()
        self.assertNotIn("orders/001-round-2.md", on_origin, "the ruling landed beside a chat with a fresh pen")
        self.assertTrue((folder / ceo_ruling.ANSWER).exists(), "the held ruling was not kept for a later pass")
        self.assertIsNone(chat.poll(), "the chat is still open")

    def test_a_ruling_whose_push_outlasts_the_hooks_wait_stops_the_chat_until_it_lands(self):
        chat = self.chat()
        self.wait_for((self.tmp / "chat-open").exists, "the CEO chat opened")
        self.stale()  # the owner left the chat for a while: the decider takes the pen and rules
        ruling = self.ruling_in_flight()
        (self.tmp / "prompt-1").touch()  # the owner comes back while that push outlasts the hook's whole wait
        self.wait_for((self.tmp / "seen-1.json").exists, "the chat ran its hooks")
        seen = json.loads((self.tmp / "seen-1.json").read_text())
        prompt, tool = seen["UserPromptSubmit"], seen["PostToolUse"]
        self.assertEqual(prompt["code"], 2, f"the prompt was taken with a ruling's save in flight: {seen}")
        self.assertGreater(prompt["age"], ceo_pen.STALE, "the hook made the pen fresh beside a save that read it stale")
        self.assertEqual((tool["code"], json.loads(tool["stdout"] or "{}").get("continue")), (0, False),
                         f"the chat was not stopped after a tool: {seen}")
        self.assertIn(str(ceo_pen.WAIT), json.loads(tool["stdout"])["stopReason"])
        (self.tmp / "release-push").touch()
        _, errors = ruling.communicate(timeout=60)
        self.assertEqual(ruling.returncode, 0, errors)
        self.assertTrue(self.cut(), "the ruling did not land once its push went on")
        (self.tmp / "prompt-2").touch()  # the save has landed: the next prompt wakes the pen and the chat goes on
        self.wait_for((self.tmp / "seen-2.json").exists, "the chat ran its hooks again")
        seen = json.loads((self.tmp / "seen-2.json").read_text())
        self.assertEqual([(one["code"], one["stdout"]) for one in seen.values()], [(0, "")] * 2, seen)
        self.assertLess(seen["UserPromptSubmit"]["age"], 60, "the prompt went on with no fresh pen")
        self.assertIsNone(chat.poll(), "the chat is still open")
        (self.tmp / "close-chat").touch()
        chat.communicate(timeout=30)

    def test_a_session_opened_while_a_rulings_push_outlasts_its_wait_does_not_open(self):
        capture = self.tmp / "chat-started"
        with (self.repo / "ceo.toml").open("a") as config:
            config.write(f"session = {json.dumps(shlex.join([sys.executable, '-c', f'open({str(capture)!r}, \"w\")']))}\n")
        self.stale()
        ruling = self.ruling_in_flight()
        kernel = os.path.dirname(os.path.abspath(ceo.__file__))
        opened = subprocess.run(  # `ceo.py session`, the start's wait (ceo_base.NET) run 1000 times fast
            [sys.executable, "-B", "-c", "import sys, time\nfrom types import SimpleNamespace\n"
             f"sys.path.insert(0, {kernel!r})\nimport ceo, ceo_pen\n" + FAST + "sys.exit(ceo.main(['session']))"],
            cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(opened.returncode, 2, opened.stderr)
        self.assertIn("did not open", opened.stderr)
        self.assertFalse(capture.exists(), "the chat opened beside a ruling's save in flight")
        self.assertFalse(ceo_pen.fresh(self.repo), "a refused session left a fresh pen")
        (self.tmp / "release-push").touch()
        _, errors = ruling.communicate(timeout=60)
        self.assertEqual(ruling.returncode, 0, errors)
        self.assertTrue(self.cut())
        opened = self.ceo("session")  # once the save has landed, the chat opens
        self.assertEqual(opened.returncode, 0, opened.stderr)
        self.assertTrue(capture.exists(), "the chat did not open once the save landed")


class Turn(unittest.TestCase):
    def test_a_save_whose_push_did_not_land_holds_no_beat_while_it_checks_again(self):
        # record_on_main builds a save again after a push that did not land: from the ruling's free() at the start of that
        # build to its next clock read, a beat wakes the pen at once, and the read then keeps the ruling off main.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        with ceo_pen.Saving(repo) as save:
            save.check("a chat's pen")  # read stale (none there): its push is in flight
            self.assertFalse(ceo_pen.beat(repo, wait=0.2), "a beat woke the pen beside a push in flight")
            save.free()  # that push did not land: the ruling checks its answer again on the new main
            began = time.monotonic()
            self.assertTrue(ceo_pen.beat(repo, wait=5), "a beat could not wake the pen while the ruling checked again")
            self.assertLess(time.monotonic() - began, 1, "a beat waited on a ruling that had not read the clock")
            self.assertRaises(ceo_pen.Held, save.check, "a chat's pen")


if __name__ == "__main__":
    unittest.main()
