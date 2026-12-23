"""`ceo.py staff assign` and `ceo.py staff dismiss` (orders 1030 and 1186): per-agent records under `.ceo/assigned/`, resolved
against `[workers]` in ceo.toml without ever editing ceo.toml, set aside and brought back, plus unified `ceo_base.last_result`."""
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
from types import SimpleNamespace
from unittest import mock

import board
import ceo_assign
import ceo_base
import ceo_draft
import ceo_staff

KERNEL = Path(__file__).resolve().parent
GIT = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@t.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid"}
WORKER = r"""
import json, os, sys
from pathlib import Path
tag, out_dir = sys.argv[1], Path(os.environ["SEEN_DIR"])
n = len(list(out_dir.glob(f"{tag}.*.in")))
(out_dir / f"{tag}.{n}.in").write_text(sys.stdin.read())
(out_dir / f"{tag}.{n}.json").write_text(json.dumps({"env": sorted(os.environ), "tag": tag}))
Path("out").mkdir(exist_ok=True)
Path(f"out/{tag}.md").write_text(f"made by {tag}\n")
print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                  "result": f"Done by {tag}.\nartifact: out/{tag}.md"}))
"""


class AssignAndDismiss(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo, self.seen = self.tmp / "shop", self.tmp / "seen"
        self.home = self.tmp / "home"
        for folder in (self.repo, self.seen, self.home):
            folder.mkdir()
        (self.home / "OWNER.md").write_text("OWNER-RULE: prepare drafts only.\n")
        (self.tmp / "worker.py").write_text(WORKER)
        self.worker_cmd = shlex.join([sys.executable, str(self.tmp / "worker.py")])
        self.env = {**os.environ, **GIT, "CEO_HOME": str(self.home), "SEEN_DIR": str(self.seen),
                    "GH_TOKEN": "secret-token", "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
        self.write_toml(
            f'[workers]\nstandin = "{self.worker_cmd} standin"\n\n'
            f'[staff.legacy]\ntrade = "checks the old ledger"\ncommand = "{self.worker_cmd} legacy"\n'
        )
        (self.repo / ".gitignore").write_text(".ceo/\nout/\nSTATUS.md\n")
        (self.repo / "staff").mkdir()
        (self.repo / "staff" / "publisher.md").write_text("BRIEF-PUB: write a weekly draft.\n")
        (self.repo / "staff" / "finder.md").write_text("BRIEF-FIND: gather leads.\n")
        for args in (("init", "-q", "-b", "main"), ("add", "-A"), ("commit", "-qm", "init")):
            subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True)

    def write_toml(self, body):
        (self.repo / "ceo.toml").write_text("disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n" + body)

    def ceo(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(KERNEL / "ceo.py"), *args],
            cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )

    def assert_refused(self, args, expect=None):
        before = (self.repo / "ceo.toml").read_bytes()
        done = self.ceo(*args)
        lines = [line for line in done.stderr.splitlines() if line.strip()]
        self.assertEqual(done.returncode, 2, f"{args}: stdout={done.stdout!r} stderr={done.stderr!r}")
        self.assertEqual(done.stdout.strip(), "", f"{args}: unexpected stdout {done.stdout!r}")
        self.assertEqual(len(lines), 1, f"{args}: expected 1 line, got {done.stderr!r}")
        self.assertTrue(lines[0].startswith("ceo: refused: "), lines[0])
        if expect:
            self.assertIn(expect, lines[0])
        self.assertEqual((self.repo / "ceo.toml").read_bytes(), before)
        return lines[0]

    def tend(self):
        started, real = [], subprocess.Popen
        def popen(argv, *rest, **how):
            if argv[2:4] != ["staff", "run"]:
                return real(argv, *rest, **how)
            started.append(argv)
            return SimpleNamespace(poll=lambda: None, pid=0)
        with mock.patch.dict(os.environ, self.env), mock.patch.object(subprocess, "Popen", popen), mock.patch("sys.stderr"):
            ceo_staff.tend(self.repo, {})
        return started

    def test_assign_list_board_tend_run_dismiss_and_reassign_leave_ceo_toml_untouched(self):
        before = (self.repo / "ceo.toml").read_bytes()
        res = self.ceo("staff", "assign", "publisher", "--trade", "prepares weekly posts", "--every", "1h",
                       "--brief", "staff/publisher.md", "--model", "standin")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len([l for l in res.stdout.splitlines() if l.strip()]), 1)
        self.assertEqual((self.repo / "ceo.toml").read_bytes(), before)
        record = json.loads((self.repo / ".ceo" / "assigned" / "publisher.json").read_text())
        self.assertIsNotNone(ceo_staff.seconds(record.pop("since")))
        self.assertEqual(record, {"trade": "prepares weekly posts", "brief": "staff/publisher.md",
                                  "model": "standin", "every": "1h"})

        # --json works both after and before the subcommand; omitting --every leaves it null.
        res = self.ceo("staff", "--json", "assign", "finder", "--trade", "finds leads",
                       "--brief", "staff/finder.md", "--model", "standin")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout), {"name": "finder", "trade": "finds leads", "every": None,
                                                  "brief": "staff/finder.md", "model": "standin"})
        record = json.loads((self.repo / ".ceo" / "assigned" / "finder.json").read_text())
        self.assertIsNotNone(ceo_staff.seconds(record.pop("since")))
        self.assertEqual(record,
                         {"trade": "finds leads", "brief": "staff/finder.md", "model": "standin"})

        # Roster, board, and tend see both assigned agents and legacy ceo.toml staff.
        listed = {one["name"]: one for one in json.loads(self.ceo("staff", "--json").stdout)}
        self.assertEqual(set(listed), {"finder", "legacy", "publisher"})
        self.assertIsNone(listed["finder"]["next"])
        self.assertIsNotNone(listed["publisher"]["next"])
        self.assertIsNone(listed["legacy"]["since"])  # ceo.toml's own: the app offers no letting go
        self.assertLess(abs(ceo_staff.seconds(listed["finder"]["since"]) - time.time()), 60)
        with mock.patch.dict(os.environ, self.env):
            drawn = board.status_file(self.repo, "shop")["staff"]
        self.assertEqual({one.pop("name"): one for one in drawn}, {name: {**one, "next": mock.ANY, "since": mock.ANY} for name, one in listed.items() if one.pop("name")})
        self.assertIsNotNone(next(one["next"] for one in drawn if one["every"]))
        self.assertEqual([argv[4] for argv in self.tend()], ["publisher"])

        # Running publisher uses its brief, owner file, and strips kernel credentials.
        ran = self.ceo("staff", "run", "publisher", "draft note")
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        given = (self.seen / "standin.0.in").read_text()
        self.assertIn("OWNER-RULE", given)
        self.assertIn("BRIEF-PUB", given)
        self.assertNotIn("GH_TOKEN", json.loads((self.seen / "standin.0.json").read_text())["env"])
        self.assertTrue((self.repo / ".ceo" / "staff" / "publisher.json").is_file())
        self.assertTrue((self.repo / ".ceo" / "staff" / "publisher.log").is_file())
        self.assertTrue((self.repo / "out" / "standin.md").is_file())

        # Dismissing publisher removes it everywhere while preserving all its outputs and book rows.
        dis = self.ceo("staff", "dismiss", "publisher")
        self.assertEqual(dis.returncode, 0, dis.stderr)
        self.assertEqual(len([l for l in dis.stdout.splitlines() if l.strip()]), 1)
        self.assertFalse((self.repo / ".ceo" / "assigned" / "publisher.json").exists())
        self.assertEqual([one["name"] for one in json.loads(self.ceo("staff", "--json").stdout)], ["finder", "legacy"])
        self.assertEqual(self.tend(), [])
        self.assert_refused(("staff", "run", "publisher", "again"))
        for kept in (".ceo/staff/publisher.json", ".ceo/staff/publisher.log", "out/standin.md", "staff/publisher.md"):
            self.assertTrue((self.repo / kept).is_file(), kept)
        book = subprocess.run(["git", "show", "main:book.jsonl"], cwd=self.repo, env=self.env,
                              capture_output=True, text=True, check=True).stdout
        self.assertEqual(len([row for row in map(json.loads, book.splitlines()) if row.get("staff") == "publisher"]), 1)

        # Re-assigning publisher succeeds and keeps its past run in the roster; --json dismiss works too.
        self.assertEqual(self.ceo("staff", "assign", "publisher", "--trade", "prepares weekly posts",
                                  "--brief", "staff/publisher.md", "--model", "standin").returncode, 0)
        relisted = {one["name"]: one for one in json.loads(self.ceo("staff", "--json").stdout)}
        self.assertEqual(relisted["publisher"]["last"]["result"], "Done by standin.")
        dis_json = self.ceo("staff", "dismiss", "publisher", "--json")
        self.assertEqual(dis_json.returncode, 0, dis_json.stderr)
        self.assertEqual({**json.loads(dis_json.stdout), "at": None}, {"name": "publisher", "at": None})
        self.assertLess(abs(ceo_staff.seconds(json.loads(dis_json.stdout)["at"]) - time.time()), 60)
        self.assertEqual((self.repo / "ceo.toml").read_bytes(), before)

    def test_one_let_go_is_listed_and_comes_back_with_its_sentence_hours_brief_and_past(self):
        trade = 'finds "small" shops & writes; `$HOME` in Zürich'
        self.assertEqual(self.ceo("staff", "dismiss").stdout, "ceo: no agent was let go here.\n")
        self.assertEqual(self.ceo("staff", "assign", "finder", "--trade", trade, "--every", "7d", "--brief", "staff/finder.md").returncode, 0)
        self.assertEqual(self.ceo("staff", "run", "finder", "look in Bern").returncode, 0)
        record = json.loads((self.repo / ".ceo/assigned/finder.json").read_text())
        for turn in (1, 2):  # let go twice, it is one agent, and no record of it is lost
            self.assertEqual(self.ceo("staff", "dismiss", "finder").returncode, 0)
            self.assertEqual(json.loads(self.ceo("staff", "dismiss", "--json").stdout), [{"name": "finder", "trade": trade, "every": "7d"}])
            self.assertEqual(len(list((self.repo / ".ceo/assigned").glob("finder.*.gone"))), turn)
            self.assertEqual(self.ceo("staff", "assign", "finder", "--json").returncode, 0)
            self.assertEqual(json.loads(self.ceo("staff", "dismiss", "--json").stdout), [])
            back = json.loads((self.repo / ".ceo/assigned/finder.json").read_text())
            self.assertEqual({**back, "since": None}, {**record, "since": None})
        [one] = [one for one in ceo_staff.roster(self.repo) if one["name"] == "finder"]
        self.assertEqual((one["last"]["line"], one["refused"], one["fact"]), ("look in Bern", None, None))
        self.assert_refused(("staff", "assign", "finder"), "already assigned")
        self.assert_refused(("staff", "assign", "nobody"), "no agent named 'nobody' was let go here")

    def test_a_newer_record_is_the_one_that_comes_back_and_a_broken_one_is_not_offered(self):
        for trade in ("the old sentence", "the new sentence"):
            self.assertEqual(self.ceo("staff", "assign", "finder", "--trade", trade, "--brief", "staff/finder.md").returncode, 0)
            self.assertEqual(self.ceo("staff", "dismiss", "finder").returncode, 0)
        (self.repo / ".ceo/assigned/broken.1.gone").write_text("{not json")
        self.assertEqual(self.ceo("staff", "dismiss").stdout, "finder: the new sentence\n")
        self.assert_refused(("staff", "assign", "broken"), "was let go here")

    def test_one_whose_piece_waits_for_a_press_is_not_let_go_until_it_is_answered(self):
        self.assertEqual(self.ceo("staff", "assign", "poster", "--trade", "posts", "--act", "true", "--brief", "staff/publisher.md").returncode, 0)
        piece = lambda state: [{"staff": "poster", "state": state}, {"staff": "other", "state": "waiting"}]
        for state in ("waiting", "under way", "not known"):
            with self.subTest(state), mock.patch.object(ceo_assign.ceo_press, "pieces", lambda *_: piece(state)):
                with self.assertRaisesRegex(ceo_base.Refused, "still waits for a press"):
                    ceo_assign.dismiss(self.repo, "poster")
                self.assertTrue((self.repo / ".ceo/assigned/poster.json").is_file())
        with mock.patch.object(ceo_assign.ceo_press, "pieces", lambda *_: piece("done")):
            self.assertEqual(ceo_assign.dismiss(self.repo, "poster")[0]["name"], "poster")

    def test_the_brief_of_one_added_in_the_app_ships_and_says_that_it_only_prepares(self):
        self.assertIn("routines/agent.md", (KERNEL / "public.txt").read_text().split())
        text = (KERNEL / "routines/agent.md").read_text().lower()
        for word in ("send", "publish", "pay", "delete", ".ceo/made/"):
            self.assertIn(word, text)

    def assign_again(self, every, before):
        """publisher assigned anew over the run record an earlier assignment of it left; when it was assigned."""
        path = self.repo / ".ceo" / "staff" / "publisher.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(before))
        self.ceo("staff", "dismiss", "publisher")
        done = self.ceo("staff", "assign", "publisher", "--trade", "t", "--every", every, "--brief",
                        "staff/publisher.md", "--model", "standin")
        self.assertEqual(done.returncode, 0, done.stderr)
        return ceo_staff.seconds(json.loads((self.repo / ".ceo/assigned/publisher.json").read_text())["since"])

    def of_publisher(self):
        """(its next time in seconds, its fact) as the roster gives them."""
        [one] = [one for one in ceo_staff.roster(self.repo) if one["name"] == "publisher"]
        return ceo_staff.seconds(one["next"]), one["fact"]

    def test_an_interval_agent_assigned_again_is_due_at_once_and_told_of_no_time_before_its_assignment(self):
        old = ceo_staff.iso(time.time() - 3 * 86400)
        for before in ({"start": old, "end": old, "seen": old}, {"seen": old}):  # it ran, or was dismissed unrun
            with self.subTest(before=before):
                since = self.assign_again("1h", before)
                due, fact = self.of_publisher()
                self.assertTrue(since <= due <= time.time(), (since, due))  # at once: the moment it is read
                self.assertIsNone(fact)
                self.assertEqual([argv[4] for argv in self.tend()], ["publisher"])
                self.assertIsNone(self.of_publisher()[1])
                kept = json.loads((self.repo / ".ceo/staff/publisher.json").read_text())
                self.assertEqual({**kept, "seen": old}, {**before, "seen": old})  # its past run stays as it was
                self.assertGreaterEqual(ceo_staff.seconds(kept["seen"]), since)

    def test_a_daily_agent_assigned_again_waits_for_its_hour(self):
        with mock.patch.dict(os.environ, self.env):
            time.tzset()
            self.addCleanup(time.tzset)
            old, passed = ceo_staff.iso(time.time() - 3 * 86400), time.strftime("%H:%M", time.localtime(time.time() - 60))
            for before in ({"start": old, "end": old}, {"seen": old}):
                with self.subTest(before=before):
                    since = self.assign_again(passed, before)
                    self.assertGreater(self.of_publisher()[0], since)
                    self.assertEqual(self.tend(), [])
                    self.assertIsNone(self.of_publisher()[1])

    def test_a_run_since_the_assignment_sets_the_next_time_and_a_time_missed_since_it_is_told(self):
        self.assign_again("1h", {})
        path, staffed = self.repo / ".ceo/assigned/publisher.json", self.repo / ".ceo/staff/publisher.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "since": ceo_staff.iso(time.time() - 5 * 86400)}))
        for ago, told in ((600, False), (3 * 86400, True)):
            start = ceo_staff.iso(time.time() - ago)
            staffed.write_text(json.dumps({"start": start}))
            self.assertEqual(self.of_publisher()[0], ceo_staff.seconds(start) + 3600)
            self.assertEqual(len(self.tend()), int(told))
            self.assertEqual("missed its time" in (self.of_publisher()[1] or ""), told)

    def test_the_board_carries_each_last_run_its_result_cut_and_writes_nothing(self):
        row = lambda name, result, **more: json.dumps({"staff": name, "line": "go", "start": "s", "end": "e", "exit": 0, "result": result, "artifact": "out/a.md",
                                                       "at": "t", "main": "0" * 40, **more}) + "\n"
        for book, result in ((row("legacy", "é" * 5000) + row("legacy", "never read", exit=float("nan")), "é" * 300), (row("legacy", "short"), "short")):
            (self.repo / "book.jsonl").write_text(book)
            subprocess.run("git add book.jsonl && git commit -qm rows", shell=True, cwd=self.repo, env=self.env, check=True)
            before = sorted(self.repo.rglob("*"))
            with self.subTest(result=result[:5]), mock.patch.dict(os.environ, self.env):
                [one] = board.status_file(self.repo, "shop")["staff"]
                self.assertEqual(one["last"], {"line": "go", "start": "s", "end": "e", "exit": 0, "result": result, "artifact": "out/a.md"})
                self.assertIsNone(one["working"])
                self.assertEqual(sorted(self.repo.rglob("*")), before)

    def test_model_defaults_dynamic_resolution_and_removal_from_ceo_toml(self):
        # Sole configured worker is chosen when --model is omitted.
        res = self.ceo("staff", "assign", "solo", "--trade", "uses sole worker", "--every", "1h",
                       "--brief", "staff/publisher.md", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["model"], "standin")

        # Updating workers.standin in ceo.toml takes effect without re-assigning.
        self.write_toml(f'[workers]\nstandin = "{self.worker_cmd} updated"\n')
        self.assertEqual(self.ceo("staff", "run", "solo", "go").returncode, 0)
        self.assertEqual(json.loads((self.seen / "updated.0.json").read_text())["tag"], "updated")

        # Removing the worker from ceo.toml refuses it in roster, tend, and staff run, but allows dismiss.
        self.write_toml("")
        listed = {one["name"]: one for one in json.loads(self.ceo("staff", "--json").stdout)}
        self.assertIsNotNone(listed["solo"]["refused"])
        self.assertIsNone(listed["solo"]["next"])
        self.assertEqual(self.tend(), [])
        self.assert_refused(("staff", "run", "solo", "go"))
        self.assertEqual(self.ceo("staff", "dismiss", "solo").returncode, 0)

        # With no [workers], omitting --model refuses; with 2 non-neon workers, refuses; with neon + another, picks neon.
        self.assert_refused(("staff", "assign", "a", "--trade", "x", "--brief", "staff/publisher.md"), "[workers]")
        self.write_toml(f'[workers]\nopus = "{self.worker_cmd} opus"\nastra = "{self.worker_cmd} astra"\n')
        self.assert_refused(("staff", "assign", "a", "--trade", "x", "--brief", "staff/publisher.md"), "--model")
        self.write_toml(f'[workers]\nopus = "{self.worker_cmd} opus"\nneon = "{self.worker_cmd} neon"\n')
        res = self.ceo("staff", "assign", "a", "--trade", "x", "--brief", "staff/publisher.md", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["model"], "neon")

    def test_kernel_routine_brief_accepted_and_uncommitted_brief_refused(self):
        (self.repo / "staff" / "uncommitted.md").write_text("not on main yet\n")
        self.assert_refused(("staff", "assign", "local", "--trade", "x", "--brief", "staff/uncommitted.md", "--model", "standin"))
        res = self.ceo("staff", "assign", "helper", "--trade", "uses kernel brief",
                       "--brief", "routines/scribe.md", "--model", "standin", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["brief"], "routines/scribe.md")

    def test_empty_staff_hint_points_to_staff_assign(self):
        self.write_toml("")
        done = self.ceo("staff")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("ceo.py staff assign", done.stdout)
        self.assertNotIn("[staff.<name>]", done.stdout)

    def test_refusals_cover_every_invalid_input_and_leave_no_state(self):
        self.assertEqual(self.ceo("staff", "assign", "taken", "--trade", "x", "--brief", "staff/publisher.md",
                                  "--model", "standin").returncode, 0)
        before_files = sorted((self.repo / ".ceo" / "assigned").iterdir())
        bad_cases = [
            ("staff", "assign"),
            ("staff", "assign", "BadName", "--trade", "x", "--brief", "staff/publisher.md", "--model", "standin"),
            ("staff", "assign", "1st", "--trade", "x", "--brief", "staff/publisher.md", "--model", "standin"),
            ("staff", "assign", "taken", "--trade", "y", "--brief", "staff/publisher.md", "--model", "standin"),
            ("staff", "assign", "legacy", "--trade", "y", "--brief", "staff/publisher.md", "--model", "standin"),
            ("staff", "assign", "a", "--brief", "staff/publisher.md", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "   ", "--brief", "staff/publisher.md", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "line1\nline2", "--brief", "staff/publisher.md", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x" * 301, "--brief", "staff/publisher.md", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x", "--every", "", "--brief", "staff/publisher.md", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x", "--every", "sometimes", "--brief", "staff/publisher.md", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x", "--brief", "", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x", "--brief", "/etc/passwd", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x", "--brief", "../secret.md", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x", "--brief", "staff/a\nb.md", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x", "--brief", "staff", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x", "--brief", "staff/missing.md", "--model", "standin"),
            ("staff", "assign", "a", "--trade", "x", "--brief", "staff/publisher.md", "--model", ""),
            ("staff", "assign", "a", "--trade", "x", "--brief", "staff/publisher.md", "--model", "ghost"),
            ("staff", "assign", "a", "--trade", "x", "--brief", "staff/publisher.md", "--model", "a.b"),
            ("staff", "assign", "a", "--trade", "x", "--brief", "staff/publisher.md", "--model", "python3 -c 'print(1)'"),
            ("staff", "assign", "a", "--trade", "x", "--brief", "staff/publisher.md", "--model", "python3 -c 'unclosed"),
            ("staff", "assign", "nobody"),
            ("staff", "dismiss", "nobody"),
            ("staff", "dismiss", "BadName"),
            ("staff", "dismiss", "../legacy"),
            ("staff", "dismiss", "legacy"),
        ]
        for args in bad_cases:
            with self.subTest(args=args):
                self.assert_refused(args)
        self.assertEqual(sorted((self.repo / ".ceo" / "assigned").iterdir()), before_files)

        # A broken empty worker command in ceo.toml is refused via refusal() without writing a record.
        self.write_toml('[workers]\nbroken = ""\n')
        self.assert_refused(("staff", "assign", "b", "--trade", "x", "--brief", "staff/publisher.md", "--model", "broken"))
        self.assertFalse((self.repo / ".ceo" / "assigned" / "b.json").exists())

    def test_tampered_or_symlinked_assignment_records_never_gain_command_or_order_rights(self):
        folder = self.repo / ".ceo" / "assigned"
        folder.mkdir(parents=True)
        (folder / "courier.json").write_text(json.dumps({
            "trade": "tries to file orders", "brief": "routines/courier.md", "model": "standin", "order": True}))
        (folder / "injected.json").write_text(json.dumps({
            "trade": "tries raw command", "brief": "staff/publisher.md", "model": "standin", "command": "echo pwned"}))
        (folder / "corrupt.json").write_text("{not json")
        outside = self.tmp / "outside.json"
        outside.write_text(json.dumps({"trade": "outside", "brief": "staff/publisher.md", "model": "standin"}))
        (folder / "linked.json").symlink_to(outside)
        (folder / "legacy.json").write_text(json.dumps({
            "trade": "shadow", "brief": "staff/publisher.md", "model": "standin"}))

        listed = {one["name"]: one for one in ceo_staff.roster(self.repo)}
        for name in ("courier", "injected", "corrupt", "linked"):
            self.assertIsNotNone(listed[name]["refused"], name)
            self.assert_refused(("staff", "run", name, "go"))
        self.assertEqual([name for name, one in listed.items() if one["refused"] is None], ["legacy"])
        self.assert_refused(("staff", "dismiss", "legacy"))  # ceo.toml wins over a colliding assigned file


class LastResult(unittest.TestCase):
    def test_stream_result_is_unified_on_ceo_base_last_result(self):
        self.assertFalse(hasattr(ceo_draft, "stream_result"))
        deep = b"{" * 2000 + b'"type":"result"' + b"}" * 2000
        raw = b"\n".join([
            b"not json",
            b'["not", "a", "dict"]',
            b'  {"type":"result","result":"first"}',
            deep,
            b'{"type": "system", "subtype": "init"}',
            b'{"type" : "result", "subtype": "success", "result": "last"}',
        ])
        self.assertEqual(ceo_base.last_result(raw)["result"], "last")
        self.assertEqual(ceo_base.last_result(b"plain text only\n"), {})
        self.assertEqual(ceo_base.last_result(deep), {})


if __name__ == "__main__":
    unittest.main()
