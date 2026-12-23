"""A line told to a headless CEO survives a spent or refused login: stays queued with plain wording and any named
reset hour, retries after that hour or at growing gaps, settles acted runs without retrying, and recovers from a
SIGKILL mid-retry."""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ceo_base
import ceo_tell

HERE = Path(__file__).resolve().parent
STANDIN = r"""
import json, os, re, sys, time
from pathlib import Path
given = sys.stdin.read()
calls = Path(os.environ["CALLS_FILE"])
n = len(calls.read_text().splitlines()) + 1 if calls.exists() else 1
with calls.open("a") as out:
    out.write(json.dumps({"n": n, "pid": os.getpid(), "stdin": given}) + "\n")
cfg = json.loads(Path(os.environ["MODE_FILE"]).read_text())
m = re.search(r"\.ceo/tell/\d+\.json", given)
path = Path(m[0]) if m else None
def keep(**kw):
    if path and path.exists():
        path.write_text(json.dumps({**json.loads(path.read_text()), **kw}))
kind = cfg["kind"]
if kind == "plain":
    print(cfg["text"], flush=True); sys.exit(cfg["exit"])
if kind == "stream_error":
    print(json.dumps({"type": "result", "subtype": "success", "is_error": True,
                      "terminal_reason": "api_error", "api_error": cfg.get("api_error", "api_error"),
                      "result": cfg["text"], **cfg.get("more", {})}), flush=True)
    sys.exit(cfg["exit"])
if kind == "acted_limit":
    if cfg.get("until_told"):  # the lines behind this one are told while it runs
        while not Path(cfg["until_told"]).exists(): time.sleep(0.02)
    keep(acts=cfg["acts"]); print(cfg["text"], flush=True); sys.exit(cfg["exit"])
if kind == "hang":
    if cfg.get("acts"): keep(acts=cfg["acts"])
    p = Path(os.environ["HANG_PID"])
    p.with_suffix(".tmp").write_text(str(os.getpid())); os.replace(p.with_suffix(".tmp"), p)
    time.sleep(60); sys.exit(1)
if kind == "answer":
    keep(reply=cfg.get("reply", f"Answer {n}."), acts=[])
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "ok"}), flush=True)
    sys.exit(0)
sys.exit(1)
"""


class Pure(unittest.TestCase):
    def test_helpers_cover_plain_wording_wait_times_and_acts(self):
        self.assertEqual(ceo_tell.login_hold("limit", "Nov 18 at 7pm (UTC)", "claude"),
                         "the claude login is spent; resets Nov 18 at 7pm (UTC)")
        self.assertEqual(ceo_tell.login_hold("limit", None, "claude"), "the claude login is spent")
        self.assertEqual(ceo_tell.login_hold("auth", None, "claude"), "the claude login was refused")
        self.assertEqual(ceo_tell.login_hold("limit", "", ""), "the login is spent")
        self.assertEqual(ceo_tell.clean_acts({"acts": [" a\nb ", "", 3]}), ["a b"])
        self.assertEqual(ceo_tell.clean_acts({}), [])
        future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds")
        past = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat(timespec="seconds")
        self.assertFalse(ceo_tell.due({"until": future}))
        self.assertTrue(ceo_tell.due({"until": future, "acts": ["did work"]}))
        self.assertTrue(ceo_tell.due({"until": past}))
        self.assertTrue(ceo_tell.due({}))


class SpentTell(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo, origin, home, bins = (self.tmp / n for n in ("shop", "origin.git", "home", "bin"))
        for d in (self.repo, home, bins):
            d.mkdir()
        (home / "OWNER.md").write_text("Decide alone.\n")
        (home / "machine.toml").write_text("memory_budget_gb = 4\n")
        self.mode_file = self.tmp / "mode.json"
        self.calls_file = self.tmp / "calls.jsonl"
        self.hang_pid = self.tmp / "hang.pid"
        cli = bins / "claude"
        cli.write_text(f"#!{sys.executable}\n{STANDIN}")
        cli.chmod(0o755)
        self.env = {**os.environ, "CEO_HOME": str(home), "HOME": str(home), "TMPDIR": str(self.tmp),
                    "PATH": f"{bins}{os.pathsep}{os.environ['PATH']}", "TZ": "UTC",
                    "PYTHONDONTWRITEBYTECODE": "1", "CEO_KERNEL_TRIAL": "1",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_ALLOW_PROTOCOL": "file", "GIT_TERMINAL_PROMPT": "0",
                    "GIT_AUTHOR_NAME": "O", "GIT_AUTHOR_EMAIL": "o@localhost",
                    "GIT_COMMITTER_NAME": "O", "GIT_COMMITTER_EMAIL": "o@localhost",
                    "MODE_FILE": str(self.mode_file), "CALLS_FILE": str(self.calls_file),
                    "HANG_PID": str(self.hang_pid)}
        self.run_("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=self.tmp)
        self.run_("git", "init", "-q", "-b", "main")
        (self.repo / ".gitignore").write_text(".ceo/\nceo.toml\n")
        (self.repo / "HANDOFF.md").write_text("# Handoff\n")
        (self.repo / "ceo.toml").write_text(
            f'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nworker = "true"\nnight = ""\ncleaner = ""\nceo = "{cli} -p"\n')
        self.run_("git", "add", ".gitignore", "HANDOFF.md")
        self.run_("git", "commit", "-qm", "start")
        self.run_("git", "remote", "add", "origin", str(origin))
        self.run_("git", "push", "-q", "-u", "origin", "main")

    def run_(self, *args, cwd=None, check=True):
        return subprocess.run(args, cwd=cwd or self.repo, env=self.env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=120, check=check)

    def ceo(self, *args, check=True):
        return self.run_(sys.executable, "-B", str(HERE / "ceo.py"), *args, check=check)

    def mode(self, **kw):
        self.mode_file.write_text(json.dumps(kw))

    def calls(self):
        return [json.loads(l) for l in self.calls_file.read_text().splitlines() if l.strip()] if self.calls_file.exists() else []

    def rec(self, n):
        return json.loads((self.repo / ".ceo/tell" / f"{n}.json").read_text())

    def shift_until(self, n, seconds):
        p = self.repo / ".ceo/tell" / f"{n}.json"
        data = json.loads(p.read_text())
        data["until"] = (datetime.fromisoformat(data["until"]) - timedelta(seconds=seconds)).isoformat()
        p.write_text(json.dumps(data, indent=2) + "\n")

    def wait_lock(self):
        end = time.monotonic() + 30
        while ceo_base.held(self.repo / ".ceo/tell.lock"):
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)

    def tick_wait(self, expected):
        self.ceo("tick")
        end = time.monotonic() + 30
        while len(self.calls()) < expected or ceo_base.held(self.repo / ".ceo/tell.lock"):
            self.assertLess(time.monotonic(), end, f"saw {len(self.calls())}, wanted {expected}")
            time.sleep(0.05)
        self.assertEqual(len(self.calls()), expected)

    def tick_idle(self, expected):
        self.ceo("tick")
        time.sleep(0.25)
        self.wait_lock()
        self.assertEqual(len(self.calls()), expected)

    def kill_retry(self, n):
        self.hang_pid.unlink(missing_ok=True)
        self.shift_until(n, 86400)
        self.ceo("tick")
        end = time.monotonic() + 30
        while not self.hang_pid.exists():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)
        lock_text = (self.repo / ".ceo/tell.lock").read_text().strip()
        for pid in ({int(self.hang_pid.read_text().strip())} | ({int(lock_text)} if lock_text.isdigit() else set())):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.wait_lock()

    def test_spent_reset_hour_backoff_and_order_preserved(self):
        target = (datetime.now(timezone.utc) + timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
        reset_str = f"{target.strftime('%b')} {target.day} at {target.hour % 12 or 12}{'pm' if target.hour >= 12 else 'am'} (UTC)"
        self.mode(kind="plain", text=f"You've hit your weekly limit (raw-secret) · resets {reset_str}", exit=0)
        r1 = self.ceo("tell", "first line", check=False)
        self.assertEqual(r1.returncode, 2)
        self.assertEqual(self.rec(1)["state"], "queued")
        self.assertNotIn("started", self.rec(1))
        self.assertEqual(len(self.calls()), 1)

        r2 = self.ceo("tell", "--thread", "1", "second line", check=False)
        self.assertEqual(r2.returncode, 0)
        self.assertEqual(len(self.calls()), 1)

        shown = json.loads(self.ceo("tell", "--show", "1").stdout)
        self.assertIn(reset_str, shown["waiting"])
        self.assertNotIn("raw-secret", shown["waiting"])
        self.tick_idle(1)
        self.shift_until(1, 3600)
        self.tick_idle(1)

        self.mode(kind="stream_error", api_error="usage_limit_reached", text="usage_limit_reached (raw-1)", exit=1)
        self.shift_until(1, 7800)
        self.tick_wait(2)
        gap1 = datetime.fromisoformat(self.rec(1)["until"]).timestamp() - time.time()
        self.assertGreaterEqual(gap1, 60)
        self.shift_until(1, gap1 + 10)
        self.tick_wait(3)
        gap2 = datetime.fromisoformat(self.rec(1)["until"]).timestamp() - time.time()
        self.assertGreater(gap2, gap1 + 30)

        self.mode(kind="answer")
        self.shift_until(1, gap2 + 60)
        self.tick_wait(5)
        self.assertEqual((self.rec(1)["state"], self.rec(1)["reply"]), ("finished", "Answer 4."))
        self.assertEqual((self.rec(2)["state"], self.rec(2)["reply"]), ("finished", "Answer 5."))
        self.assertNotIn("held", self.rec(1))
        self.assertNotIn("waiting", json.loads(self.ceo("tell", "--show", "1").stdout))

    def test_refused_login_acted_limit_true_failures_and_sigkill_recovery(self):
        self.mode(kind="plain", text="API Error: 401 authentication failed (secret-auth)", exit=1)
        self.assertEqual(self.ceo("tell", "auth line", check=False).returncode, 2)
        w = json.loads(self.ceo("tell", "--show", "1").stdout)["waiting"]
        self.assertRegex(w, r"(?i)login.*refus")
        self.assertNotIn("secret-auth", w)
        self.mode(kind="answer")
        self.shift_until(1, 86400)
        self.tick_wait(2)
        self.assertEqual(self.rec(1)["state"], "finished")

        self.mode(kind="acted_limit", acts=["filed draft 7"], text="You've hit your weekly limit (raw-acted)", exit=0)
        self.assertEqual(self.ceo("tell", "acted", check=False).returncode, 1)
        r2 = self.rec(2)
        self.assertEqual((r2["state"], r2["acts"]), ("failed", ["filed draft 7"]))
        self.assertIn("filed draft 7", r2["reply"])
        self.assertRegex(r2["reply"], r"(?i)login.*spent")
        self.assertNotIn("raw-acted", r2["reply"])
        self.assertIn("filed draft 7", self.run_("git", "show", "origin/main:HANDOFF.md").stdout)

        self.mode(kind="plain", text="Traceback: boom", exit=1)
        self.assertEqual(self.ceo("tell", "boom", check=False).returncode, 1)
        self.assertEqual(self.rec(3)["state"], "failed")
        self.mode(kind="answer", reply="You hit your weekly limit yesterday.")
        self.assertEqual(self.ceo("tell", "explain", check=False).returncode, 0)
        self.assertEqual(self.rec(4)["state"], "finished")

        self.mode(kind="plain", text="usage_limit_reached", exit=1)
        self.assertEqual(self.ceo("tell", "kill unacted", check=False).returncode, 2)
        self.mode(kind="hang")
        self.kill_retry(5)
        self.assertEqual(self.rec(5)["state"], "queued")
        self.mode(kind="answer")
        self.tick_wait(8)
        self.assertEqual(self.rec(5)["state"], "finished")

        self.mode(kind="plain", text="usage_limit_reached", exit=1)
        self.assertEqual(self.ceo("tell", "kill acted", check=False).returncode, 2)
        self.mode(kind="hang", acts=["filed draft 9"])
        self.kill_retry(6)
        self.mode(kind="answer")
        self.ceo("tick")
        end = time.monotonic() + 30
        while self.rec(6)["state"] == "queued":
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)
        r6 = self.rec(6)
        self.assertEqual((r6["state"], r6["acts"]), ("failed", ["filed draft 9"]))
        self.assertIn("filed draft 9", r6["reply"])
        self.tick_idle(10)

    def waits(self, n):
        return json.loads(self.ceo("tell", "--show", str(n)).stdout).get("waiting", "")

    def test_lines_behind_a_run_that_acted_and_met_the_login_say_why_they_wait_and_run_after_the_named_hour(self):
        target = (datetime.now(timezone.utc) + timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
        hour = f"{target.strftime('%b')} {target.day} at {target.hour % 12 or 12}{'pm' if target.hour >= 12 else 'am'} (UTC)"
        told = self.tmp / "told"
        self.mode(kind="acted_limit", acts=["filed draft 7"], until_told=str(told), exit=0,
                  text=f"You've hit your weekly limit (raw-acted) · resets {hour}")
        self.ceo("tell", "--detach", "first")
        end = time.monotonic() + 30
        while not self.calls():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)
        self.ceo("tell", "--thread", "1", "its follow-up")
        self.ceo("tell", "another thread")
        told.touch()
        while self.rec(1)["state"] == "queued":
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)
        self.wait_lock()
        self.assertEqual([self.rec(n)["state"] for n in (1, 2, 3)], ["failed", "queued", "queued"])
        for n in (1, 2, 3):
            self.assertIn(f"login is spent; resets {hour}", self.waits(n), n)
            self.assertNotIn("raw-acted", self.waits(n), n)
        self.assertEqual(datetime.fromisoformat(self.rec(2)["until"]), target + timedelta(seconds=60))
        self.tick_idle(1)  # no call before the named hour

        self.mode(kind="hang")  # the login answers; the drain is killed in line 2, so line 2 and then 3 must come back
        self.kill_retry(2)
        self.assertEqual([self.rec(n)["state"] for n in (2, 3)], ["queued", "queued"])
        self.mode(kind="answer")
        self.tick_wait(4)
        self.assertEqual([(self.rec(n)["state"], self.rec(n)["reply"]) for n in (2, 3)],
                         [("finished", "Answer 3."), ("finished", "Answer 4.")])
        self.assertEqual([self.waits(n) for n in (1, 2, 3)], [""] * 3)
        self.tick_idle(4)

    def test_a_retry_killed_in_a_later_line_leaves_that_line_and_the_next_to_the_tick(self):
        self.mode(kind="plain", text="usage_limit_reached", exit=1)
        for line in ("first", "second", "third"):
            self.ceo("tell", line, check=False)
        self.assertEqual(len(self.calls()), 1)
        data = {**self.rec(1), "acts": ["filed draft 9"]}  # line 1's run was killed after it acted: settled with no call
        (self.repo / ".ceo/tell/1.json").write_text(json.dumps(data))
        self.mode(kind="hang")
        self.kill_retry(1)
        self.assertEqual([self.rec(n)["state"] for n in (1, 2, 3)], ["failed", "queued", "queued"])
        self.mode(kind="answer")
        self.tick_wait(4)
        self.assertEqual([self.rec(n)["state"] for n in (2, 3)], ["finished", "finished"])

    def test_a_line_behind_a_stopped_run_starts_once_at_the_tick_and_never_beside_a_run_at_work(self):
        self.mode(kind="hang")
        self.ceo("tell", "--detach", "stopped")
        end = time.monotonic() + 30
        while not self.hang_pid.exists():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)
        self.ceo("tell", "left behind")
        self.ceo("tick")  # line 1 is still at work: nothing starts beside it
        time.sleep(1)
        self.assertEqual((len(self.calls()), self.rec(2)["state"]), (1, "queued"))
        os.kill(int((self.repo / ".ceo/tell.lock").read_text().split()[0]), signal.SIGTERM)
        self.wait_lock()
        self.assertEqual([self.rec(n)["state"] for n in (1, 2)], ["failed", "queued"])
        self.assertFalse({"held", "acts", "started"} & set(self.rec(2)))
        self.mode(kind="answer")
        self.tick_wait(2)
        self.assertEqual(self.rec(2)["state"], "finished")
        self.tick_idle(2)

    def test_the_real_clis_answer_to_a_bad_key_holds_the_line_and_a_server_error_fails_it(self):
        self.mode(kind="stream_error", api_error=None, text="Invalid API key · Fix external API key", exit=1,
                  more={"api_error_status": 401, "api_error_type": "authentication_error"})  # claude 2.1.354's own
        self.assertEqual(self.ceo("tell", "bad key", check=False).returncode, 2)
        self.assertEqual((self.rec(1)["state"], self.waits(1)), ("queued", "the claude login was refused"))
        self.mode(kind="answer")
        self.shift_until(1, 86400)
        self.tick_wait(2)
        self.assertEqual(self.rec(1)["state"], "finished")
        self.mode(kind="stream_error", api_error="server_error", text="API Error: 500 Internal server error", exit=1,
                  more={"api_error_status": 500, "api_error_type": "api_error"})
        self.assertEqual(self.ceo("tell", "server error", check=False).returncode, 1)
        self.assertEqual(self.rec(2)["state"], "failed")


if __name__ == "__main__":
    unittest.main()
