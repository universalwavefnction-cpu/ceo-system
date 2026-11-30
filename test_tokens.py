"""The tokens drawer, written by the board pull (tools/fleet.py): the real pull as a process over scratch CEO homes and
projects, one project over a stand-in ssh whose kernel copy is old and one host that is down, made-up ledgers, and the
clock pinned on every pull by --now and TZ, so no hour of any weekday changes what is read. Nothing here times a pull."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:[0-5]\d")  # the Burn drawer's test of a time
# ssh: a host named down.* refuses; any other runs the command in $THERE, as its home, as a login there would.
SSH = '''import os, subprocess, sys
args = sys.argv[1:]
while args[0] == "-o":
    args = args[2:]
if args[0].startswith("down."):
    sys.stderr.write("ssh: connect to host " + args[0] + " port 22: Connection refused\\n")
    sys.exit(255)
sys.exit(subprocess.run(["sh", "-c", " ".join(args[1:])], cwd=os.environ["THERE"],
                        env=dict(os.environ, HOME=os.environ["THERE"])).returncode)
'''
MOSCOW, UTC = "Etc/GMT-3", "UTC"
WED, WED_UTC = "2026-12-02T10:00:00+03:00", "2026-12-02T07:00:00+00:00"


def booked(*lines):
    """Ledger text: each (time, usd, tokens) as the ledger books it, or a raw line."""
    return "".join(line if isinstance(line, str) else json.dumps(dict(
        time=line[0], log=".ceo/runs/007-acme-client/worker.log", usd=line[1], tokens=line[2])) + "\n" for line in lines)


class Tokens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.work = Path(scratch.name).resolve()
        cls.bin, cls.there, cls.old = cls.work / "bin", cls.work / "there", cls.work / "old"
        for folder in (cls.bin, cls.there, cls.old / "tools"):
            folder.mkdir(parents=True)
        cls.env = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "CEO_"))}
        cls.env.update(PATH=f"{cls.bin}{os.pathsep}{os.environ['PATH']}", THERE=str(cls.there),
                       CLAUDE_CONFIG_DIR=str(cls.work / "claude"), PYTHONDONTWRITEBYTECODE="1")
        (cls.bin / "ssh").write_text(f"#!{sys.executable}\n{SSH}")
        (cls.bin / "ssh").chmod(0o755)
        (cls.old / "ceo.py").symlink_to(ROOT / "ceo.py")  # the far host's board runs, but its tools/ledger.py is old
        (cls.old / "tools" / "ledger.py").write_text('raise SystemExit("an old copy of the kernel")\n')
        alpha = dict(name="alpha", host="lab", folder=cls.project(cls.work / "alpha", **{"ledger": booked(
            ("2026-11-30T00:00:00+00:00", 1.25, None),   # the week's first second
            ("2026-11-29T23:40:00+00:00", 100.0, None),  # last week
            ("2026-11-30T02:30:00+03:00", 50.0, None),   # Monday in Moscow, Sunday by UTC: last week
            ("2026-12-01T10:00:00+00:00", 2.5, 999),     # a price was booked: its tokens are not shown
            "[]\n",                                      # no booking
            '{"time": "2026-12-01T11:00:00+00:00", "log": "x", "usd": 4'),  # torn, as a killed writer leaves it
            "ledger-north": booked(("2026-12-01T09:00:00+00:00", 0.5, None))}))
        beta = dict(name="beta", host="lab", folder=cls.project(cls.work / "beta", ledger=booked(
            ("2026-12-02T06:00:00+00:00", None, 120000), ("2026-12-01T00:00:00+00:00", None, 3456),
            ("2026-12-01T01:00:00+00:00", None, None))))
        cls.project(cls.there / "gamma", ledger=booked(("2026-12-02T05:00:00+00:00", 10.0, None),
                                                      ("2026-12-01T05:00:00+00:00", None, 1000)))
        gamma = dict(name="gamma", host="far", ssh="far.example.com", folder="~/gamma", python=sys.executable,
                     kernel=str(cls.old / "ceo.py"))
        quiet = dict(name="quiet", host="lab", folder=cls.project(cls.work / "quiet", ledger=booked(
            ("2026-11-20T12:00:00+00:00", 7.0, None))))
        cls.bare = dict(name="none", host="lab", folder=cls.project(cls.work / "none"))
        far = dict(name="far", host="down", ssh="down.example.com", folder="~/far", kernel="~/k/ceo.py")
        cls.ceos, cls.quiet = [alpha, beta, gamma, quiet, cls.bare, far], quiet
        cls.week = ("$14.25 at list price since Mon 30 Nov and 124,456 tokens with no price; 1 CEO not read", [
            dict(label="gamma", value="$10.00 and 1,000 tokens with no price", state="ok"),
            dict(label="alpha", value="$4.25", state="ok"),
            dict(label="beta", value="123,456 tokens with no price", state="ok"),
            dict(label="far", value="not read", state="grey")])

    @classmethod
    def project(cls, path, **ledgers):
        path.mkdir(parents=True)
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "base"]):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=path,
                           env=cls.env, check=True, capture_output=True)
        for name, text in ledgers.items():
            (path / ".ceo").mkdir(exist_ok=True)
            (path / ".ceo" / f"{name}.jsonl").write_text(text)
        return str(path)

    def fake(self, ledger):
        """A python for a local CEO: the kernel's board runs as itself, tools/ledger.py runs the shell text ledger."""
        path = self.work / f"fake-{len(list(self.work.glob('fake-*')))}.sh"
        path.write_text(f'#!/bin/sh\ncase "$1" in\n*ledger.py) {ledger};;\n*) exec {sys.executable} "$@";;\nesac\n')
        path.chmod(0o755)
        return str(path)

    def pulled(self, ceos, now=WED, tz=MOSCOW, home=None):
        """The real pull at a pinned time: (its exit status, its lines, its home)."""
        home = home or Path(tempfile.mkdtemp(dir=self.work, prefix="home-"))
        home.mkdir(exist_ok=True)
        (home / "fleet.json").write_text(json.dumps(dict(timeout=600, ceos=ceos)))
        done = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "fleet.py"), "pull", "--now", now],
                              cwd=self.work, env=dict(self.env, CEO_HOME=str(home), TZ=tz), capture_output=True,
                              text=True, timeout=3600)
        return done.returncode, (done.stdout + done.stderr).splitlines(), home

    def drawer(self, ceos, now=WED, tz=MOSCOW, home=None):
        """The pull's drawer, held to contract v1: (data, data.json's bytes, its inode, the pull's lines, its home)."""
        code, lines, home = self.pulled(ceos, now, tz, home)
        folder = home / "modules" / "tokens"
        self.assertTrue((folder / "data.json").is_file(), f"the pull at {now} wrote no drawer (exit {code}): {lines}")
        self.assertEqual(code, 0, lines)
        self.assertTrue(lines[-1].startswith("fleet: "), f"the pull's last line is no longer its own: {lines}")
        self.assertEqual(sorted(os.listdir(folder)), ["data.json", "manifest.json"])
        for name in ("manifest.json", "data.json"):
            self.assertEqual((folder / name).stat().st_mode & 0o777, 0o600, name)
        self.assertEqual(json.loads((folder / "manifest.json").read_text(encoding="utf-8")),
                         dict(name="tokens", title="AI tokens", version=1))
        raw = (folder / "data.json").read_bytes()
        self.assertTrue(raw.endswith(b"}\n") and raw.startswith(b'{\n  "made_at"'), raw)
        data = json.loads(raw)
        self.assertEqual(list(data), ["made_at", "true_until", "summary", "rows"])
        for row in data["rows"]:
            self.assertEqual(list(row), ["label", "value", "state"])
            self.assertIn(row["state"], ("ok", "late", "bad", "grey"))
        for key in ("made_at", "true_until"):
            self.assertRegex(data[key], STAMP, f"{key} is no time to the second with a numeric offset")
        self.assertNotIn(b'Z"', raw)
        for word in (b"acme", b".ceo", b"down.", b"example.com", b"exited"):
            self.assertNotIn(word, raw.lower(), "the drawer shows what is no part of it")
        return data, raw, (folder / "data.json").stat().st_ino, lines, home

    def test_the_week_in_dollars_and_tokens_one_row_for_each_ceo_that_spent_and_one_each_not_read(self):
        data, _, _, lines, _ = self.drawer(self.ceos)
        self.assertEqual((data["made_at"], data["true_until"]), ("2026-12-02T10:00:00+03:00", "2026-12-02T10:30:00+03:00"))
        self.assertEqual((data["summary"], data["rows"]), self.week)
        # `far` is down: its status file was not pulled, which the pull says on its own line, and its tokens are not read.
        self.assertEqual([line for line in lines if line.startswith("far: ")], [
            "far: has no file yet: exited 255: ssh: connect to host down.example.com port 22: Connection refused",
            "far: its tokens were not read: its status file was not pulled this time"])
        self.assertLess(lines.index("far: its tokens were not read: its status file was not pulled this time"), len(lines) - 1)

    def test_the_same_time_again_is_the_same_bytes_in_a_new_file_and_an_hour_later_only_the_times_change(self):
        _, raw, inode, _, home = self.drawer(self.ceos)
        _, again, second, _, _ = self.drawer(self.ceos, home=home)
        self.assertEqual(again, raw, "a second pull with nothing new changed data.json")
        self.assertNotEqual(second, inode, "data.json was rewritten in place, not replaced whole by a rename")
        later, after, _, _, _ = self.drawer(self.ceos, "2026-12-02T11:00:00+03:00", home=home)
        self.assertEqual((later["made_at"], later["true_until"]), ("2026-12-02T11:00:00+03:00", "2026-12-02T11:30:00+03:00"))
        self.assertEqual(after.replace(b"T11:00:00+03:00", b"T10:00:00+03:00").replace(b"T11:30:00+03:00", b"T10:30:00+03:00"),
                         raw, "an hour later with nothing new, more than the two times changed")

    def test_monday_morning_in_moscow_is_last_weeks_by_utc_and_true_only_till_the_week_turns(self):
        data, _, _, _, _ = self.drawer(self.ceos, "2026-11-30T02:50:00+03:00")
        self.assertEqual((data["made_at"], data["true_until"]), ("2026-11-30T02:50:00+03:00", "2026-11-30T03:00:00+03:00"))
        self.assertEqual((data["summary"], data["rows"]), ("$150.00 at list price since Mon 23 Nov; 1 CEO not read", [
            dict(label="alpha", value="$150.00", state="ok"), dict(label="far", value="not read", state="grey")]))

    def test_a_host_on_utc_writes_a_zero_offset_never_z_and_counts_the_same_week(self):
        data, _, _, _, _ = self.drawer(self.ceos, WED_UTC, UTC)
        self.assertEqual((data["made_at"], data["true_until"]), ("2026-12-02T07:00:00+00:00", "2026-12-02T07:30:00+00:00"))
        self.assertEqual((data["summary"], data["rows"]), self.week)
        self.assertEqual(self.drawer(self.ceos, WED, UTC)[0]["made_at"], "2026-12-02T07:00:00+00:00")  # --now is converted

    def test_the_week_turns_at_midnight_utc_sunday_into_monday(self):
        data, _, _, _, _ = self.drawer([self.ceos[0]], "2026-11-29T23:59:59+00:00", UTC)  # still last week
        self.assertEqual((data["summary"], data["true_until"]), ("$150.00 at list price since Mon 23 Nov", "2026-11-30T00:00:00+00:00"))
        data, _, _, _, _ = self.drawer([self.ceos[0]], "2026-11-30T00:00:00+00:00", UTC)  # the new week's first second
        self.assertEqual((data["summary"], data["true_until"]), ("$1.25 at list price since Mon 30 Nov", "2026-11-30T00:30:00+00:00"))

    def test_no_ledger_anywhere_and_ledgers_with_nothing_this_week_each_say_so(self):
        for ceos, summary in (([self.bare], "No ledger in any project"),
                              ([self.quiet], "Nothing spent since Mon 30 Nov"),
                              ([self.quiet, self.bare], "Nothing spent since Mon 30 Nov")):
            with self.subTest(summary):
                data, _, _, _, _ = self.drawer(ceos)
                self.assertEqual((data["summary"], data["rows"]), (summary, []))

    def test_the_monday_is_written_without_a_leading_zero(self):
        data, _, _, _, _ = self.drawer([self.quiet], "2026-12-09T10:00:00+03:00")
        self.assertEqual(data["summary"], "Nothing spent since Mon 7 Dec")

    def test_a_read_that_prints_no_week_is_said_once_and_left_out_as_not_read(self):
        cases = {"junk": ("echo nope", "printed no week"), "list": ("echo '[]'", "printed no week"),
                 "no keys": ("""echo '{"first": null}'""", "printed no week"),
                 "a key more": ("""echo '{"first": null, "usd": 0, "tokens": 0, "more": 1}'""", "printed no week"),
                 "a bool": ("""echo '{"first": null, "usd": true, "tokens": 0}'""", "printed no week"),
                 "a bool count": ("""echo '{"first": null, "usd": 0, "tokens": false}'""", "printed no week"),
                 "a negative": ("""echo '{"first": null, "usd": -1, "tokens": 0}'""", "printed no week"),
                 "a negative count": ("""echo '{"first": null, "usd": 0, "tokens": -1}'""", "printed no week"),
                 "a fraction of tokens": ("""echo '{"first": null, "usd": 0, "tokens": 1.5}'""", "printed no week"),
                 "NaN": ("""echo '{"first": null, "usd": NaN, "tokens": 0}'""", "printed no week"),
                 "infinity": ("""echo '{"first": null, "usd": 1e999, "tokens": 0}'""", "printed no week"),
                 "a number for the day": ("""echo '{"first": 5, "usd": 0, "tokens": 0}'""", "printed no week"),
                 "a day no calendar has": ("""echo '{"first": "2026-02-30", "usd": 3.25, "tokens": 10}'""", "printed no week"),
                 "no day": ("""echo '{"first": "soon", "usd": 3.25, "tokens": 10}'""", "printed no week"),
                 "a blank day": ("""echo '{"first": "", "usd": 3.25, "tokens": 10}'""", "printed no week"),
                 "a day with a time": ("""echo '{"first": "2026-02-27T01:00", "usd": 3.25, "tokens": 10}'""", "printed no week"),
                 "dollars no float holds": (f"""echo '{{"first": null, "usd": 1{"0" * 400}, "tokens": 0}}'""", "printed no week"),
                 "deep": ("printf '%*s' 100000 '' | tr ' ' '['", "printed no week"),
                 "loud": ("echo first >&2; echo '  last   words' >&2; exit 3", "exited 3: last words")}
        # One pull, a CEO for each case, all on one project: ceo-1 is read, the rest are not.
        ceos = [self.ceos[2]] + [dict(self.ceos[1], name=f"case-{at}", python=self.fake(ledger))
                                 for at, (ledger, _) in enumerate(cases.values())]
        data, _, _, lines, _ = self.drawer(ceos)
        for at, (case, (_, why)) in enumerate(cases.items()):
            line = f"case-{at}: its tokens were not read: the ledger read {why}"
            self.assertEqual([one for one in lines if one.startswith(f"case-{at}: ")], [line], case)
            self.assertLess(lines.index(line), len(lines) - 1, "the pull's last line is its own")
        self.assertEqual(data["summary"], "$10.00 at list price since Mon 30 Nov and 1,000 tokens with no price; "
                         f"{len(cases)} CEOs not read")
        self.assertEqual(data["rows"], [dict(label="gamma", value="$10.00 and 1,000 tokens with no price", state="ok")] + [
            dict(label=f"case-{at}", value="not read", state="grey") for at in range(len(cases))])

    def test_a_ceo_with_no_status_file_this_time_is_not_read_and_costs_no_second_wait(self):
        asked = self.work / "asked"
        broken = self.work / "broken.sh"  # fails the board command, and would hang on a ledger: it is never asked
        broken.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$1\" >> {asked}\ncase \"$1\" in *ledger.py) sleep 600;; esac\nexit 1\n")
        broken.chmod(0o755)
        code, lines, home = self.pulled([self.ceos[1], dict(self.bare, name="new", python=str(broken))])
        self.assertEqual(code, 0, lines)
        self.assertEqual([line for line in lines if line.startswith("new: ")], [
            "new: has no file yet: exited 1", "new: its tokens were not read: its status file was not pulled this time"])
        self.assertEqual(asked.read_text().splitlines(), [str(ROOT / "ceo.py")], "something but its board was run")
        data = json.loads((home / "modules" / "tokens" / "data.json").read_text(encoding="utf-8"))
        self.assertEqual(data["rows"], [dict(label="beta", value="123,456 tokens with no price", state="ok"),
                                        dict(label="new", value="not read", state="grey")])
        self.assertTrue(data["summary"].endswith("; 1 CEO not read"), data)

    def test_a_week_of_any_size_is_a_week_there_is_no_upper_bound(self):
        big = 10 ** 15  # what an earlier bound refused
        ceos = [dict(self.ceos[1], name=name, folder=self.project(self.work / f"big-{name}", ledger=booked(
            ("2026-12-02T05:00:00+00:00", usd, tokens)))) for name, usd, tokens in (
                ("dollars", big, None), ("tokens", None, big), ("more", 10 ** 20, None), ("most", None, 10 ** 30))]
        data, _, _, lines, _ = self.drawer(ceos)
        self.assertEqual([line for line in lines if "tokens were not read" in line], [])
        self.assertEqual(data["rows"], [
            dict(label="more", value=f"${10 ** 20:,.2f}", state="ok"), dict(label="dollars", value=f"${big:,.2f}", state="ok"),
            dict(label="most", value=f"{10 ** 30:,} tokens with no price", state="ok"),
            dict(label="tokens", value=f"{big:,} tokens with no price", state="ok")])

    def test_dollars_are_summed_ranked_and_written_exactly_where_a_float_would_overflow_or_round_alike(self):
        ceos = [dict(self.ceos[1], name=name, folder=self.project(self.work / f"exact-{name}", ledger=booked(
            *[("2026-12-02T05:00:00+00:00", usd, None)] * times))) for name, usd, times in (
                ("lower", 10 ** 16, 1), ("higher", 10 ** 16 + 1, 1), ("huge", 10 ** 308, 2))]  # two sum past any float
        data, _, _, lines, _ = self.drawer(ceos)
        self.assertEqual([line for line in lines if "tokens were not read" in line], [])
        self.assertEqual(data["rows"], [dict(label="huge", value=f"${2 * 10 ** 308:,}.00", state="ok"),
                                        dict(label="higher", value=f"${10 ** 16 + 1:,}.00", state="ok"),
                                        dict(label="lower", value=f"${10 ** 16:,}.00", state="ok")])
        self.assertEqual(data["summary"], f"${2 * 10 ** 308 + 2 * 10 ** 16 + 1:,}.00 at list price since Mon 30 Nov")

    def test_a_pull_that_waits_to_publish_loses_no_temp_file_to_another_pull_sweeping_the_drawer(self):
        import contextlib
        import io
        import threading
        from concurrent.futures import ThreadPoolExecutor, wait
        from datetime import datetime, timezone
        from unittest.mock import patch

        from tools import fleet
        home = Path(tempfile.mkdtemp(dir=self.work, prefix="home-"))
        (home / "fleet.json").write_text(json.dumps(dict(ceos=[dict(name="shop", host="test", folder=str(home))])))
        paused, resume, replace = threading.Event(), threading.Event(), os.replace

        def attempt(args, cwd, limit):
            return (b'{"ceo":"shop","status":{},"wave":{}}' if "board" in args else
                    b'{"first": "2026-12-02", "usd": 1.0, "tokens": 0}'), None

        def hold_the_first_data_rename(src, dst, *args, **kwargs):
            if Path(dst).name == "data.json" and not paused.is_set():
                paused.set()
                self.assertTrue(resume.wait(60), "the first pull was never resumed")
            return replace(src, dst, *args, **kwargs)

        said, now = io.StringIO(), datetime(2026, 12, 2, 7, tzinfo=timezone.utc)
        with patch.dict(os.environ, CEO_HOME=str(home)), patch.object(fleet, "attempt", attempt), \
             patch.object(os, "replace", hold_the_first_data_rename), contextlib.redirect_stdout(said), \
             ThreadPoolExecutor(2) as workers:
            first = workers.submit(fleet.pull, now)
            self.assertTrue(paused.wait(60), "the first pull never reached its rename")
            second = workers.submit(fleet.pull, now)
            wait([second], timeout=3)  # a second pull that writes at once sweeps the first's temp file; one that waits does not
            resume.set()
            self.assertEqual((first.result(timeout=60), second.result(timeout=60)), (0, 0))
        self.assertNotIn("the drawer could not be written", said.getvalue())
        self.assertEqual(sorted(os.listdir(home / "modules" / "tokens")), ["data.json", "manifest.json"])

    def test_a_booking_of_nan_makes_its_ceos_ledger_read_fail_and_the_ceo_not_read(self):
        folder = self.project(self.work / "nan", ledger=booked(("2026-12-02T05:00:00+00:00", float("nan"), None)))
        done = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "ledger.py"), "--since", "2026-11-30", "--until",
                               "2026-12-02"], cwd=folder, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("a booking states a price no sum holds", done.stderr)
        data, _, _, lines, _ = self.drawer([dict(self.ceos[1], name="nan", folder=folder)])
        self.assertEqual(data["rows"], [dict(label="nan", value="not read", state="grey")])
        self.assertEqual([line for line in lines if line.startswith("nan: its tokens")], [
            "nan: its tokens were not read: the ledger read exited 1: a booking states a price no sum holds: "
            "cannot convert NaN to integer ratio"])

    def test_the_ledger_prints_the_exact_sum_not_the_nearest_float(self):
        from fractions import Fraction
        folder = self.project(self.work / "tenths", ledger=booked(("2026-12-02T05:00:00+00:00", 0.1, None),
                                                                  ("2026-12-02T06:00:00+00:00", 0.2, None)))
        done = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "ledger.py"), "--since", "2026-12-02", "--until",
                               "2026-12-02"], cwd=folder, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout, parse_float=Fraction)["usd"], Fraction(0.1) + Fraction(0.2))
        self.assertNotEqual(json.loads(done.stdout, parse_float=Fraction)["usd"], Fraction(0.1 + 0.2))  # a float sum

    def test_a_temp_file_a_killed_pull_left_is_swept_and_the_drawer_holds_two_files(self):
        home = Path(tempfile.mkdtemp(dir=self.work, prefix="home-"))
        folder = home / "modules" / "tokens"
        folder.mkdir(parents=True)
        for name in (".data.json.abcd1234.tmp", ".manifest.json.0f0f0f0f.tmp"):
            (folder / name).write_text("{")
        self.drawer(self.ceos[:2], home=home)  # which holds the folder to exactly the two contract files

    def test_a_drawer_that_cannot_be_written_is_said_and_the_pull_ends_as_it_would_have(self):
        home = Path(tempfile.mkdtemp(dir=self.work, prefix="home-"))
        (home / "modules").write_text("a file where the folder of drawers belongs")
        code, lines, _ = self.pulled(self.ceos[:2], home=home)
        self.assertEqual(code, 0, lines)
        self.assertEqual([line for line in lines if line.startswith("tokens: ")], [lines[-2]])
        self.assertRegex(lines[-2], r"^tokens: the drawer could not be written: \S")
        self.assertTrue(lines[-1].startswith("fleet: ") and "2 of 2 CEOs pulled, 2 status files" in lines[-1], lines)
        self.assertEqual((home / "modules").read_text(), "a file where the folder of drawers belongs")

    def test_a_pull_with_no_status_file_still_leaves_its_drawer_and_still_fails(self):
        code, lines, home = self.pulled([dict(self.ceos[1], python="/bin/false")])
        self.assertNotEqual(code, 0, lines)
        self.assertIn("has a status file", lines[-1])
        data = json.loads((home / "modules" / "tokens" / "data.json").read_text(encoding="utf-8"))
        self.assertEqual((data["summary"], data["rows"]), ("No ledger in any project; 1 CEO not read", [
            dict(label="beta", value="not read", state="grey")]))

    def test_now_without_an_offset_is_refused_before_anything_is_pulled(self):
        for now in ("2026-12-02T10:00:00", "2026-12-02", "noon", ""):
            with self.subTest(now):
                code, lines, home = self.pulled(self.ceos[:1], now)
                self.assertEqual(code, 2, lines)
                self.assertIn("--now", "\n".join(lines))
                self.assertEqual(sorted(path.name for path in home.iterdir()), ["fleet.json"])

    def test_a_z_stands_for_a_zero_offset_in_now(self):
        data, _, _, _, _ = self.drawer(self.ceos[:1], "2026-12-02T07:00:00Z", UTC)
        self.assertEqual(data["made_at"], "2026-12-02T07:00:00+00:00")

    def test_the_ledger_prints_one_line_for_the_repository_it_runs_in(self):
        def week(folder, since, until):
            done = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "ledger.py"), "--since", since, "--until",
                                   until], cwd=folder, env=self.env, capture_output=True, text=True, timeout=60)
            return done.returncode, done.stdout, done.stderr
        alpha = self.ceos[0]["folder"]
        self.assertEqual(week(alpha, "2026-11-30", "2026-12-02"),
                         (0, '{"first": "2026-11-29", "usd": 4.25, "tokens": 0}\n', ""))
        self.assertEqual(week(alpha, "2026-11-29", "2026-11-29"), (0, '{"first": "2026-11-29", "usd": 150.0, "tokens": 0}\n', ""))
        self.assertEqual(week(self.ceos[1]["folder"], "2026-12-02", "2026-12-02"),
                         (0, '{"first": "2026-12-01", "usd": 0.0, "tokens": 120000}\n', ""))
        self.assertEqual(week(self.bare["folder"], "2026-11-30", "2026-12-02"), (0, '{"first": null, "usd": 0.0, "tokens": 0}\n', ""))
        for args in (("2026-11-30", "soon"), ("", "2026-12-02")):
            code, out, err = week(alpha, *args)
            self.assertEqual((code, out), (2, ""), err)

    def test_spend_still_returns_what_it_returned(self):
        from datetime import date

        from tools import ledger
        day = date(2026, 11, 29)
        self.assertEqual(ledger.spend(self.ceos[0]["folder"], date(2026, 11, 30), date(2026, 12, 2)), (day, 4.25, 999, 0))
        self.assertEqual(ledger.spend(self.ceos[1]["folder"], date(2026, 12, 1), date(2026, 12, 1)),
                         (date(2026, 12, 1), 0.0, 3456, 1))
        self.assertIsNone(ledger.spend(self.bare["folder"], date(2026, 11, 30), date(2026, 12, 2)))
        self.assertEqual(list(ledger.bookings(self.ceos[1]["folder"])),
                         [(date(2026, 12, 2), None, 120000), (date(2026, 12, 1), None, 3456), (date(2026, 12, 1), None, None)])


if __name__ == "__main__":
    unittest.main()
