"""Each CEO's recurring jobs in its status file: the real `ceo.py board` and the real `tools/beat.py` on a scratch project
and CEO_HOME, in a time zone far from UTC so a slot read as UTC would fail."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
KEYS = {"job", "owner", "host", "schedule", "grace", "state", "due", "start", "end", "exit", "proof", "why"}


def at(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


class Jobs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.tmp)])
        self.home, self.project = self.tmp / "home", self.tmp / "project"
        self.home.mkdir()
        self.env = dict(os.environ, CEO_HOME=str(self.home), TZ="Pacific/Chatham", PYTHONDONTWRITEBYTECODE="1")
        subprocess.run(["git", "init", "-qb", "main", str(self.project)], check=True)
        subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@example.com", "commit",
                        "-q", "--allow-empty", "-m", "Start"], check=True)

    def board(self, name="kernel", host="mac"):
        done = subprocess.run([sys.executable, "-B", str(ROOT / "ceo.py"), "board", "--name", name, "--host", host],
                              cwd=self.project, env=self.env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def beat(self, *args):
        return subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "beat.py"), *args], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def listed(self, *rows):
        (self.home / "jobs.json").write_text(json.dumps({"jobs": [dict(dict(owner="kernel", host="mac", grace=10), **one)
                                                                  for one in rows]}))

    def heartbeat(self, job, start, end=None, code=None, proof=""):
        (self.home / "heartbeats").mkdir(exist_ok=True)
        (self.home / "heartbeats" / f"{job}.json").write_text(json.dumps(dict(
            job=job, start=start.isoformat(), end=end and end.isoformat(), exit=code, proof=proof)))

    def rows(self, **where):
        return {one["job"]: one for one in self.board(**where)["jobs"]["rows"]}

    def test_no_list_reads_as_none_and_an_unreadable_one_holds_back_nothing_else(self):
        self.assertEqual(self.board()["jobs"], {"rows": [], "error": None})
        for text in ("[", "[]", '{"jobs": 3}'):
            (self.home / "jobs.json").write_text(text)
            found = self.board()
            self.assertEqual(found["jobs"]["rows"], [], text)
            self.assertIn("jobs.json", found["jobs"]["error"])
            self.assertLessEqual({"wave", "maps", "status", "proof", "bells", "time"}, set(found))

    def test_each_state_and_its_why_at_the_files_own_time(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        self.listed(dict(job="fine", schedule="every 5 min"), dict(job="late", schedule="every 5 min"),
                    dict(job="missed", schedule="every 5 min"), dict(job="failed", schedule="every 30 min"),
                    dict(job="failed-late", schedule="every 1 min", grace=0), dict(job="silent", schedule="every 5 min"),
                    dict(job="garbled", schedule="every 5 min"), dict(job="ahead", schedule="every 5 min"),
                    dict(job="other-name", schedule="every 5 min"), dict(job="running", schedule="every 5 min"))
        self.heartbeat("fine", now - timedelta(minutes=2), now - timedelta(minutes=1), 0, "  pulled\t10 of 10 ")
        self.heartbeat("late", now - timedelta(minutes=8), now - timedelta(minutes=7), 0)
        self.heartbeat("missed", now - timedelta(minutes=30), now - timedelta(minutes=29), 0)
        self.heartbeat("failed", now - timedelta(minutes=1), now, 4, "x" * 400)
        self.heartbeat("failed-late", now - timedelta(minutes=5), now - timedelta(minutes=4), 1)  # missed outranks failed
        (self.home / "heartbeats" / "garbled.json").write_text("{not json")
        self.heartbeat("ahead", now + timedelta(hours=1))
        self.heartbeat("running", now - timedelta(minutes=1))
        (self.home / "heartbeats" / "other-name.json").write_text(json.dumps(dict(job="fine", start=now.isoformat())))
        before = sorted((p, p.read_bytes()) for p in self.home.rglob("*") if p.is_file() and p.name != "OWNER.md")
        found = self.board()
        rows = {one["job"]: one for one in found["jobs"]["rows"]}
        self.assertIsNone(found["jobs"]["error"])
        self.assertEqual({job: one["state"] for job, one in rows.items()}, dict(
            fine="on time", late="late", missed="missed", failed="failed", **{"failed-late": "missed"},
            silent="not reported", garbled="not reported", ahead="not reported", **{"other-name": "not reported"},
            running="on time"))
        self.assertTrue(all(set(one) == KEYS for one in rows.values()))
        self.assertEqual(at(rows["fine"]["due"]), now + timedelta(minutes=3))
        self.assertEqual((rows["fine"]["proof"], rows["fine"]["why"]), ("pulled 10 of 10", ""))
        self.assertEqual((rows["failed"]["exit"], rows["failed"]["proof"]), (4, "x" * 300))
        self.assertEqual((rows["running"]["end"], rows["running"]["exit"]), (None, None))
        whys = {job: rows[job]["why"] for job in ("silent", "garbled", "ahead", "other-name")}
        self.assertEqual(len(set(whys.values())), 3, whys)  # none, unreadable, starting later; a stray name is unreadable
        self.assertEqual(whys["garbled"], whys["other-name"])
        for job in whys:
            self.assertIsNone(rows[job]["due"])
        self.assertIsNone(rows["silent"]["start"])
        after = sorted((p, p.read_bytes()) for p in self.home.rglob("*") if p.is_file() and p.name != "OWNER.md")
        self.assertEqual(before, after, "a reading wrote a file")

    def test_slots_are_the_hosts_local_clock(self):
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        slot, hm = (now - timedelta(minutes=20)).astimezone(ZoneInfo("Pacific/Chatham")), lambda one: one.strftime("%H:%M")
        day = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[slot.weekday()]
        other = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[(slot.weekday() + 3) % 7]
        self.listed(dict(job="daily", schedule=f"at {hm(slot)}", grace=60),
                    dict(job="done-today", schedule=f"at {hm(slot)}"),
                    dict(job="twice", schedule=f"at {hm(slot - timedelta(hours=3))}, {hm(slot)}", grace=60),
                    dict(job="weekly", schedule=f"at {day} {hm(slot)}", grace=60),
                    dict(job="mid-week", schedule=f"at {other} {hm(slot)}", grace=60))
        self.heartbeat("daily", slot - timedelta(days=1, seconds=-5))
        self.heartbeat("done-today", slot + timedelta(seconds=5), slot + timedelta(seconds=9), 0)
        self.heartbeat("twice", slot - timedelta(hours=3, seconds=-5))
        self.heartbeat("weekly", slot - timedelta(days=7, seconds=-5))
        self.heartbeat("mid-week", slot - timedelta(days=5, seconds=-5))
        rows = self.rows()
        self.assertEqual({job: one["state"] for job, one in rows.items()}, dict(
            daily="late", twice="late", weekly="late", **{"done-today": "on time", "mid-week": "missed"}))
        for job in ("daily", "twice", "weekly"):
            self.assertEqual(at(rows[job]["due"]), slot, job)
        self.assertEqual(at(rows["done-today"]["due"]), slot + timedelta(days=1))
        self.assertEqual(at(rows["mid-week"]["due"]), slot - timedelta(days=4))

    def test_only_this_hosts_rows_of_this_ceo_or_the_machine_in_the_lists_order(self):
        self.listed(dict(job="b", schedule="every 5 min"), dict(job="house", schedule="every 5 min", owner="machine"),
                    dict(job="theirs", schedule="every 5 min", owner="beta"),
                    dict(job="elsewhere", schedule="every 5 min", host="lab"), dict(job="a", schedule="every 5 min"))
        self.assertEqual(list(self.rows()), ["b", "house", "a"])
        self.assertEqual(list(self.rows(name="beta")), ["house", "theirs"])
        self.assertEqual(list(self.rows(host="lab")), ["elsewhere"])
        self.assertEqual(self.rows(host="lab")["elsewhere"]["host"], "lab")

    def test_a_refused_row_is_named_and_the_rest_still_show(self):
        good = dict(job="kept", schedule="every 5 min")
        for bad in (dict(job="daemon", schedule="always on"), dict(job="asked", schedule="on demand"),
                    dict(job="clock", schedule="timer"), dict(job="zero", schedule="every 0 min"),
                    dict(job="hour", schedule="at 24:00"), dict(job="day", schedule="at Monday 10:00"),
                    dict(job="list", schedule="at 10:00,11:00"), dict(job="../out", schedule="every 5 min"),
                    dict(job="kept", schedule="every 9 min"), dict(job="flag", schedule="every 5 min", grace=True),
                    dict(job="less", schedule="every 5 min", grace=-1), dict(job="part", schedule="every 5 min", grace=1.5)):
            with self.subTest(bad=bad):
                self.listed(good, bad)
                found = self.board()["jobs"]
                self.assertEqual([one["job"] for one in found["rows"]], ["kept"])
                self.assertIn(bad["job"], found["error"])
                self.assertNotIn("\n", found["error"])
        (self.home / "jobs.json").write_text(json.dumps({"jobs": [dict(good, owner="kernel", host="mac", grace=10), "row", {}]}))
        found = self.board()["jobs"]
        self.assertEqual(([one["job"] for one in found["rows"]], "row 2" in found["error"], "row 3" in found["error"]),
                         (["kept"], True, True))

    def test_the_writer_passes_output_through_and_leaves_a_heartbeat_the_board_reads(self):
        self.listed(dict(job="broken", schedule="every 30 min"), dict(job="ok", schedule="every 30 min"),
                    dict(job="gone", schedule="every 30 min"))
        done = self.beat("broken", "--", "sh", "-c", "echo first; echo the disk is full; echo; echo oops >&2; exit 3")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (3, "first\nthe disk is full\n\n", "oops\n"))
        self.assertEqual(self.beat("ok", "--", "sh", "-c", "printf 'y%.0s' $(seq 400)").returncode, 0)
        gone = self.beat("gone", "--", str(self.tmp / "no-such-command"))
        self.assertEqual(gone.returncode, 127, gone.stderr)
        rows = self.rows()
        self.assertEqual((rows["broken"]["state"], rows["broken"]["exit"], rows["broken"]["proof"]), ("failed", 3, "the disk is full"))
        self.assertEqual((rows["ok"]["state"], rows["ok"]["exit"], rows["ok"]["proof"]), ("on time", 0, "y" * 300))
        self.assertEqual((rows["gone"]["state"], rows["gone"]["exit"]), ("failed", 127))
        self.assertIn("cannot start", rows["gone"]["proof"])
        self.assertLessEqual(at(rows["broken"]["start"]), at(rows["broken"]["end"]))
        self.assertEqual(sorted(p.name for p in (self.home / "heartbeats").iterdir()), ["broken.json", "gone.json", "ok.json"])

    def test_the_writer_writes_its_start_first_and_refuses_a_name_the_list_would(self):
        slow = subprocess.Popen([sys.executable, "-I", str(ROOT / "tools" / "beat.py"), "slow", "--", "sleep", "2"], env=self.env)
        self.addCleanup(slow.kill)
        path, deadline = self.home / "heartbeats" / "slow.json", datetime.now() + timedelta(seconds=1.5)
        while not path.exists() and datetime.now() < deadline:
            pass
        mid = json.loads(path.read_text())
        self.assertEqual((mid["job"], mid["end"], mid["exit"]), ("slow", None, None))
        self.assertEqual(slow.wait(10), 0)
        self.assertEqual(json.loads(path.read_text())["exit"], 0)
        for args in (["../out", "--", "true"], [".hidden", "--", "true"], ["x" * 65, "--", "true"], ["ok", "true"], ["ok", "--"]):
            with self.subTest(args=args):
                self.assertEqual(self.beat(*args).returncode, 2)
        self.assertEqual(sorted(p.name for p in self.home.rglob("*")), ["heartbeats", "slow.json"])


    def test_bad_end_or_exit_dst_slots_fleet_names_and_long_spans(self):
        now = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=1)
        (self.home / "fleet.json").write_text(json.dumps({"ceos": [{"name": "kernel", "host": "mac", "folder": "/p"}]}))
        self.listed(dict(job="bad-end", schedule="every 5 min"), dict(job="bad-exit", schedule="every 5 min"),
                    dict(job="overlap", schedule="at 01:30"), dict(job="gap", schedule="at 02:30"),
                    dict(job="long", schedule="every 1000000 min"), dict(job="lenient", schedule="every 1 min", grace=10 ** 12),
                    dict(job="typo", owner="kernell", schedule="every 5 min"), dict(job="nowhere", host="macc", schedule="every 5 min"))
        self.heartbeat("bad-exit", now, end=now, code="3")  # the folder first, then a hand-written file
        (self.home / "heartbeats" / "bad-end.json").write_text(json.dumps(dict(job="bad-end", start=now.isoformat(), end="x", exit=0)))
        self.heartbeat("overlap", datetime.fromisoformat("2026-11-01T06:10:30+00:00"))
        self.heartbeat("gap", datetime.fromisoformat("2026-03-08T06:55:00+00:00"))
        self.heartbeat("long", now)
        self.heartbeat("lenient", now - timedelta(minutes=4), end=now, code=3)
        self.env["TZ"] = "America/New_York"
        found = self.board()["jobs"]
        rows = {one["job"]: one for one in found["rows"]}
        self.assertEqual(list(rows), ["bad-end", "bad-exit", "overlap", "gap", "long", "lenient"])
        self.assertTrue("typo" in found["error"] and "nowhere" in found["error"], found["error"])
        for job in ("bad-end", "bad-exit"):
            self.assertEqual((rows[job]["state"], rows[job]["due"], rows[job]["exit"]), ("not reported", None, None), job)
            self.assertTrue(rows[job]["why"])
        self.assertEqual(at(rows["overlap"]["due"]), datetime.fromisoformat("2026-11-01T06:30:00+00:00"))  # 01:30 the second time
        self.assertEqual(at(rows["gap"]["due"]), datetime.fromisoformat("2026-03-08T07:30:00+00:00"))  # 02:30 never comes: 03:30
        self.assertEqual(at(rows["long"]["due"]), now + timedelta(minutes=1000000))
        self.assertEqual((rows["lenient"]["state"], rows["lenient"]["exit"]), ("failed", 3))

    def test_the_writer_keeps_a_lines_spacing_passes_a_prompt_at_once_and_outlives_a_closed_reader(self):
        said = "first\nreported  3\tfiles\n \t\n"
        done = self.beat("columns", "--", sys.executable, "-c", f"import sys; sys.stdout.write({said!r})")
        self.assertEqual(done.stdout, said)
        self.assertEqual(json.loads((self.home / "heartbeats" / "columns.json").read_text())["proof"], "reported  3\tfiles")
        child = "import sys; print('ready? ', end='', flush=True); print(input())"
        with subprocess.Popen([sys.executable, "-I", str(ROOT / "tools" / "beat.py"), "prompt", "--", sys.executable, "-c", child],
                              env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as run:
            self.assertEqual(os.read(run.stdout.fileno(), 100), b"ready? ")  # before any reply is sent
            run.stdin.write(b"yes\n")
            run.stdin.close()
            self.assertEqual(run.stdout.read(), b"yes\n")
        self.assertEqual(run.returncode, 0)
        end, sink = os.pipe()
        os.close(end)
        with os.fdopen(sink, "wb") as closed:
            code = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "beat.py"), "closed", "--", sys.executable, "-c",
                                   "import os, sys\ntry: os.write(1, b'out\\n')\nexcept OSError: pass\nsys.exit(7)"],
                                  env=self.env, stdout=closed, timeout=60).returncode
        self.assertEqual((code, json.loads((self.home / "heartbeats" / "closed.json").read_text())["exit"]), (7, 7))

    def test_a_skipped_slot_never_comes_early_a_partial_heartbeat_is_no_run_and_padded_minutes_count(self):
        self.env["TZ"] = "America/New_York"
        start = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=1)
        self.listed(dict(job="morning", schedule="at 01:50, 02:20", grace=0), dict(job="partial", schedule="every 5 min"),
                    dict(job="wrong-proof", schedule="every 5 min"), dict(job="padded", schedule="every 00000000000001 min"))
        self.heartbeat("morning", datetime.fromisoformat("2026-03-08T06:00:00+00:00"))  # 01:00, before the 02:00 jump
        self.heartbeat("padded", start)
        for job, extra in (("partial", dict(proof="")), ("wrong-proof", dict(end=start.isoformat(), exit=0, proof=42))):
            (self.home / "heartbeats" / f"{job}.json").write_text(json.dumps(dict(job=job, start=start.isoformat(), **extra)))
        found = self.board()["jobs"]
        rows = {one["job"]: one for one in found["rows"]}
        self.assertIsNone(found["error"])
        self.assertEqual(at(rows["morning"]["due"]), datetime.fromisoformat("2026-03-08T06:50:00+00:00"))  # 01:50, not 02:20 EDT
        for job in ("partial", "wrong-proof"):
            self.assertEqual((rows[job]["state"], rows[job]["due"]), ("not reported", None), job)
            self.assertTrue(rows[job]["why"])
        self.assertEqual(at(rows["padded"]["due"]), start + timedelta(minutes=1))

    def test_the_proof_keeps_leading_spaces_and_skips_a_line_of_unicode_space(self):
        last = "    " + "x" * 296 + "past the cutoff"
        for job, said, proof in (("indent", f"previous\n{last}\n \t\n", last[:300]),
                                 ("nbsp", "report complete\n\u00a0\n", "report complete")):
            done = self.beat(job, "--", sys.executable, "-c", f"import sys; sys.stdout.buffer.write({said.encode()!r})")
            self.assertEqual(done.stdout, said)
            self.assertEqual(json.loads((self.home / "heartbeats" / f"{job}.json").read_text())["proof"], proof)

    def test_an_older_run_that_ends_last_leaves_the_newer_runs_heartbeat(self):
        self.listed(dict(job="overlap", schedule="every 5 min", grace=0))
        path = self.home / "heartbeats" / "overlap.json"
        older = subprocess.Popen([sys.executable, "-I", str(ROOT / "tools" / "beat.py"), "overlap", "--", sys.executable, "-c",
                                  "import sys; print('older running', flush=True); sys.stdin.readline(); print('older failed'); sys.exit(3)"],
                                 env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(older.kill)
        self.assertEqual(older.stdout.readline(), b"older running\n")
        first = json.loads(path.read_text())["start"]
        time.sleep(1.1)
        self.assertEqual(self.beat("overlap", "--", sys.executable, "-c", "print('newer succeeded')").returncode, 0)
        kept = json.loads(path.read_text())
        self.assertEqual((kept["start"] > first, kept["exit"], kept["proof"]), (True, 0, "newer succeeded"))
        self.assertEqual(older.communicate(b"go\n", timeout=60), (b"older failed\n", None))
        self.assertEqual((older.returncode, json.loads(path.read_text())), (3, kept))
        row = self.rows()["overlap"]
        self.assertEqual((row["start"], row["exit"], row["state"]), (kept["start"], 0, "on time"))
        path.write_text("{not json")  # no readable heartbeat of another start: the end writes its own
        self.assertEqual(self.beat("overlap", "--", "true").returncode, 0)
        self.assertEqual(json.loads(path.read_text())["exit"], 0)

    def test_the_end_is_written_when_the_command_exits_though_a_child_still_holds_stdout(self):
        child = ("import os, sys, time\nif os.fork() == 0:\n    time.sleep(3); os.write(1, b'late line\\n'); os._exit(0)\n"
                 "print('job finished', flush=True); os._exit(7)")
        path = self.home / "heartbeats" / "background.json"
        with subprocess.Popen([sys.executable, "-I", str(ROOT / "tools" / "beat.py"), "background", "--", sys.executable, "-c", child],
                              env=self.env, stdout=subprocess.PIPE) as run:
            self.assertEqual(run.stdout.readline(), b"job finished\n")
            deadline = time.monotonic() + 2.5
            while json.loads(path.read_text())["exit"] is None and time.monotonic() < deadline:
                time.sleep(.05)
            ended = json.loads(path.read_text())
            self.assertEqual((ended["exit"], ended["proof"], run.poll()), (7, "job finished", None))  # the child still prints
            self.assertEqual(run.stdout.read(), b"late line\n")
        self.assertEqual((run.returncode, json.loads(path.read_text())), (7, ended))

    def test_the_proof_is_the_last_marked_line_as_printed_cut_to_300_from_the_stream(self):
        wide = "b' ' * 131072 + b'ok' + b' ' * 131072"
        for job, said, proof in (("trailing", r"b'previous\nreports generated  \t\n \t\n'", "reports generated  \t"),
                                 ("wide", f"b'previous\\n' + {wide} + b'\\n'", " " * 300),
                                 ("open", r"b'done\n  still going \xc3'", "  still going \ufffd"), ("blank", r"b' \n\t\n'", ""),
                                 ("split", r"'caf\u00e9 \u00a0\n\u2003'.encode()", "caf\u00e9 \u00a0")):
            child = f"import os, time\nsaid = {said}\nfor at in range(0, len(said), 7): os.write(1, said[at:at + 7]); time.sleep(.001 * (len(said) < 999))"
            with self.subTest(job=job):
                done = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "beat.py"), job, "--", sys.executable, "-c", child],
                                      env=self.env, capture_output=True, timeout=60)
                self.assertEqual((done.returncode, done.stdout), (0, eval(said)))
                self.assertEqual(json.loads((self.home / "heartbeats" / f"{job}.json").read_text())["proof"], proof)

    def test_output_a_descendant_prints_after_the_command_exits_is_never_the_proof(self):
        child = ("import os, subprocess, sys, time\nparent = os.getpid()\nif os.fork() == 0:\n"
                 "    while os.getppid() == parent: time.sleep(.001)\n"
                 "    subprocess.run(['true']); os.write(1, b'descendant only\\n'); os._exit(0)\n"
                 "print('command only', flush=True); sys.stdin.readline(); os._exit(7)")
        for attempt in range(5):  # the descendant writes a few milliseconds after the exit: the wait wakes before that
            with subprocess.Popen([sys.executable, "-I", str(ROOT / "tools" / "beat.py"), "after", "--", sys.executable, "-c", child],
                                  env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as run:
                self.assertEqual(run.stdout.readline(), b"command only\n")
                self.assertEqual(run.communicate(b"go\n", timeout=30), (b"descendant only\n", None))
            beat = json.loads((self.home / "heartbeats" / "after.json").read_text())
            self.assertEqual((run.returncode, beat["exit"], beat["proof"]), (7, 7, "command only"), attempt)

    def test_a_reader_that_stops_reading_holds_back_no_end(self):
        path = self.home / "heartbeats" / "blocked.json"
        reader, sink = os.pipe()
        self.addCleanup(os.close, reader)
        os.set_blocking(sink, False)
        for filler in (b"x" * 4096, b"x"):  # fill the reader's pipe to its last byte
            try:
                while True:
                    os.write(sink, filler)
            except BlockingIOError:
                pass
        os.set_blocking(sink, True)
        run = subprocess.Popen([sys.executable, "-I", str(ROOT / "tools" / "beat.py"), "blocked", "--", sys.executable, "-c",
                                "import os; os.write(1, b'command finished\\n'); os._exit(7)"], env=self.env, stdout=sink)
        os.close(sink)
        self.addCleanup(run.kill)
        deadline = time.monotonic() + 10
        while not (path.exists() and json.loads(path.read_text())["exit"] is not None) and time.monotonic() < deadline:
            time.sleep(.05)
        self.assertEqual((json.loads(path.read_text())["exit"], json.loads(path.read_text())["proof"], run.poll()),
                         (7, "command finished", None))  # still blocked writing, its end already written
        os.read(reader, 1 << 20)
        self.assertEqual(run.wait(timeout=30), 7)

    def test_a_heartbeat_whose_start_is_no_time_is_no_later_run(self):
        self.listed(dict(job="single", schedule="every 5 min", grace=0))
        path = self.home / "heartbeats" / "single.json"
        with subprocess.Popen([sys.executable, "-I", str(ROOT / "tools" / "beat.py"), "single", "--", sys.executable, "-c",
                               "import sys; print('ready', flush=True); sys.stdin.readline(); print('complete')"],
                              env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as run:
            self.assertEqual(run.stdout.readline(), b"ready\n")
            started = json.loads(path.read_text())
            path.write_text(json.dumps(dict(started, start="not-a-timestamp")))
            self.assertEqual(run.communicate(b"go\n", timeout=30), (b"complete\n", None))
        row = self.rows()["single"]
        self.assertEqual((row["start"], row["exit"], row["proof"], row["state"]), (started["start"], 0, "complete", "on time"))

    def test_a_stopped_wrapper_a_later_unreadable_file_and_a_clock_set_back_leave_the_newest_launchs_heartbeat(self):
        import signal
        beat = [sys.executable, "-I", str(ROOT / "tools" / "beat.py")]
        child = ("import os, sys, time\nif os.fork() == 0:\n    while not os.path.exists(sys.argv[1]): time.sleep(.01)\n"
                 "    os.write(1, b'descendant only\\n'); open(sys.argv[1] + '.done', 'w'); os._exit(0)\nprint('command only', flush=True); sys.stdin.readline(); os._exit(7)")
        release = self.tmp / "release"
        with subprocess.Popen(beat + ["stopped", "--", sys.executable, "-c", child, str(release)], env=self.env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as run:
            self.assertEqual(run.stdout.readline(), b"command only\n")
            run.send_signal(signal.SIGSTOP)  # the started process, stopped: the command exits, then its child prints
            run.stdin.write(b"go\n"), run.stdin.flush()
            path, deadline = self.home / "heartbeats" / "stopped.json", time.monotonic() + 10
            while json.loads(path.read_text())["exit"] is None and time.monotonic() < deadline:
                time.sleep(.02)
            release.touch()
            while not Path(f"{release}.done").exists() and time.monotonic() < deadline + 10:
                time.sleep(.02)
            run.send_signal(signal.SIGCONT)
            self.assertEqual(run.communicate(timeout=30)[0], b"descendant only\n")
        self.assertEqual((run.returncode, json.loads(path.read_text())["proof"]), (7, "command only"))
        self.listed(dict(job="single", schedule="every 5 min", grace=0))
        path = self.home / "heartbeats" / "single.json"
        with subprocess.Popen(beat + ["single", "--", sys.executable, "-c", "import sys; print('ready', flush=True); sys.stdin.readline()"],
                              env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as run:
            self.assertEqual(run.stdout.readline(), b"ready\n")
            started = json.loads(path.read_text())
            (self.home / "staged").write_text(json.dumps(dict(started, start=(at(started["start"]) + timedelta(seconds=1)).isoformat(), proof=42)))
            (self.home / "staged").replace(path)  # a later start, but no heartbeat the board reads: no later run
            run.communicate(b"go\n", timeout=30)
        self.assertEqual((json.loads(path.read_text())["start"], json.loads(path.read_text())["exit"]), (started["start"], 0))
        clock = ("import os, runpy, sys\nfrom datetime import datetime\nclass Clock(datetime):\n    @classmethod\n"
                 "    def now(cls, tz=None): return cls.fromisoformat(os.environ['NOW']).astimezone(tz)\n"
                 f"main = runpy.run_path({str(ROOT / 'tools' / 'beat.py')!r})['main']\nmain.__globals__['datetime'] = Clock\n"
                 "raise SystemExit(main(sys.argv[1:]))")
        run = [sys.executable, "-I", "-c", clock, "single", "--", sys.executable, "-c"]
        with subprocess.Popen(run + ["import sys; print('older', flush=True); sys.stdin.readline(); sys.exit(3)"],
                              env=dict(self.env, NOW="2026-06-01T12:00:10+00:00"), stdin=subprocess.PIPE, stdout=subprocess.PIPE) as older:
            self.assertEqual(older.stdout.readline(), b"older\n")
            subprocess.run(run + ["print('newer')"], env=dict(self.env, NOW="2026-06-01T12:00:00+00:00"), check=True, timeout=60)
            newer = json.loads(path.read_text())
            older.communicate(b"go\n", timeout=30)
        self.assertEqual((older.returncode, json.loads(path.read_text())), (3, newer))  # launched later, stamped earlier: kept
        self.assertEqual((newer["start"], newer["exit"], newer["proof"]), ("2026-06-01T12:00:00+00:00", 0, "newer"))

if __name__ == "__main__":
    unittest.main()
