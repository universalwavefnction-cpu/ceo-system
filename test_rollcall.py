"""Roll-call of every project in $CEO_HOME/fleet.json: who keeps the book, and why the rest do not.

Each test runs tools/rollcall.py as its own process against a scratch $CEO_HOME populated by real `ceo.py board`
outputs brought into the scratch board folder by `tools/fleet.py pull`. No real CEO home, network or other host.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import test_ceo
import test_words

ROOT = Path(__file__).resolve().parent
CEO = ROOT / "ceo.py"
FLEET = ROOT / "tools" / "fleet.py"
ROLLCALL = ROOT / "tools" / "rollcall.py"

LIVE = "# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - First step #a\n  - Second step #b\n"
PLAIN = "# Plain\n\n## Map\n### Now\n- plans/plain.md — unkeyed work\n  - First step\n  - Second step\n"
SHUT = "# Shut\n\n## Map\n### Past\n- plans/shut.md — closed work\n  - Old step #a\n"
NO_SENTENCE = "No sentence stands for the book yet: ceo.py say"


def order(title, head=""):
    return test_ceo.order_text("test -f built", title=title).replace(
        "\n## Goal", f"\n{head}\n\n## Goal" if head else "\n## Goal", 1
    )


class Rollcall(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name).resolve()
        self.home = self.tmp / "ceo"
        self.home.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="Stub",
            GIT_AUTHOR_EMAIL="stub@example.invalid",
            GIT_COMMITTER_NAME="Stub",
            GIT_COMMITTER_EMAIL="stub@example.invalid",
            PYTHONDONTWRITEBYTECODE="1",
            CEO_HOME=str(self.home),
            CLAUDE_CONFIG_DIR=str(self.tmp / "claude"),
        )

    def make_project(self, name, files, say=None):
        repo = self.tmp / f"proj-{name}"
        repo.mkdir()
        git = lambda *args: subprocess.run(
            ["git", *args], cwd=repo, env=self.env, check=True, capture_output=True, text=True
        )
        git("init", "-q", "-b", "main")
        git("config", "gc.auto", "0")
        git("config", "maintenance.auto", "false")
        (repo / ".gitignore").write_text(".ceo/\n", encoding="utf-8")
        (repo / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nnight = ""\ncleaner = ""\n', encoding="utf-8")
        for rel, text in files.items():
            path = repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", "init")
        if say is not None:
            said = subprocess.run(
                [sys.executable, "-B", str(CEO), "say", say],
                cwd=repo, env=self.env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(said.returncode, 0, said.stderr)
        return repo

    def write_fleet(self, entries, home=None):
        target = (home or self.home) / "fleet.json"
        target.write_text(json.dumps({"ceos": entries}, indent=2) + "\n", encoding="utf-8")

    def pull(self, entries):
        self.write_fleet(entries)
        done = subprocess.run(
            [sys.executable, "-B", str(FLEET), "pull"],
            cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=300,
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def run_rollcall(self, home=None):
        env = {**self.env, "CEO_HOME": str(home or self.home)}
        return subprocess.run(
            [sys.executable, "-B", str(ROLLCALL)],
            cwd=self.tmp, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )

    def entry(self, name, repo):
        return {"name": name, "host": "lab", "folder": str(repo), "python": sys.executable}

    def test_every_project_keeping_the_book_exits_0(self):
        # Listed in non-alphabetical order to check that output preserves fleet.json's order.
        zebra = self.make_project(
            "zebra",
            {
                "intents/live.md": LIVE,
                "plans/live.md": "# Live\n- orders/001-a.md\n",
                "orders/001-a.md": order("First", "Serves: intents/live.md #a finishes"),
            },
            say="The first step is queued.",
        )
        alpha = self.make_project(
            "alpha",
            {"intents/shut.md": SHUT, "intents/shut.closed": "Closed by hand.\n"},
            say="All previous intents are closed.",
        )
        self.pull([self.entry("zebra", zebra), self.entry("alpha", alpha)])
        # Mark alpha as a remote ssh entry in fleet.json: rollcall must only read the pulled file, never run ssh.
        self.write_fleet([
            self.entry("zebra", zebra),
            {"name": "alpha", "host": "far", "folder": "~/no-such-folder", "ssh": "no-such-host.invalid", "kernel": "~/k/ceo.py"},
        ])
        before = sorted((str(p.relative_to(self.home)), p.stat().st_mtime_ns) for p in self.home.rglob("*"))

        done = self.run_rollcall()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(done.stderr, "")
        self.assertEqual(
            done.stdout.splitlines(),
            [
                "zebra: keeps the book",
                "alpha: keeps the book",
                "2 of 2 projects keep the book",
            ],
        )
        after = sorted((str(p.relative_to(self.home)), p.stat().st_mtime_ns) for p in self.home.rglob("*"))
        self.assertEqual(after, before, "rollcall wrote to or modified $CEO_HOME")

        # Every sentence tools/rollcall.py can print must pass the kernel's word guard.
        retired = [
            f"{line}: {text!r}"
            for line, text in test_words.sentences(ROLLCALL)
            if test_words.RETIRED.search(re.sub(r"\S*/\S*", "", re.sub(r"`[^`\n]*`", "", text)))
        ]
        self.assertEqual(retired, [], f"retired words in tools/rollcall.py: {retired}")

    def test_a_copy_older_than_the_book_is_named_and_exits_1(self):
        alpha = self.make_project(
            "alpha",
            {
                "intents/live.md": LIVE,
                "plans/live.md": "# Live\n- orders/001-a.md\n",
                "orders/001-a.md": order("First", "Serves: intents/live.md #a finishes"),
            },
            say="First step is queued.",
        )
        legacy = self.make_project(
            "legacy",
            {"intents/live.md": LIVE},
            say="First step is queued.",
        )
        self.pull([self.entry("alpha", alpha), self.entry("legacy", legacy)])
        # A kernel copy older than order 692 writes a real `ceo.py board` status file with no `book` key.
        legacy_path = self.home / "board" / "legacy.json"
        legacy_status = json.loads(legacy_path.read_text(encoding="utf-8"))
        legacy_status.pop("book")
        legacy_path.write_text(json.dumps(legacy_status, indent=2) + "\n", encoding="utf-8")

        done = self.run_rollcall()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(done.stderr, "")
        self.assertEqual(
            done.stdout.splitlines(),
            [
                "alpha: keeps the book",
                "legacy: its kernel copy is older than the book",
                "1 of 2 projects keep the book",
            ],
        )

    def test_what_a_project_lacks_is_said_as_its_own_report_says_it(self):
        lacking = self.make_project(
            "lacking",
            {
                "intents/live.md": LIVE,
                "intents/plain.md": PLAIN,
                "plans/live.md": "# Live\n- orders/001-no-serves.md\n- orders/002-no-word.md\n",
                "orders/001-no-serves.md": order("First"),
                "orders/002-no-word.md": order("Second", "Serves: intents/live.md #a"),
            },
            say=None,
        )
        quiet = self.make_project(
            "quiet",
            {"intents/shut.md": SHUT, "intents/shut.closed": "Closed by hand.\n"},
            say=None,
        )
        ready = self.make_project(
            "ready",
            {
                "intents/live.md": LIVE,
                "plans/live.md": "# Live\n- orders/001-a.md\n",
                "orders/001-a.md": order("First", "Serves: intents/live.md #a finishes"),
            },
            say="First step is queued.",
        )
        self.pull([self.entry("lacking", lacking), self.entry("quiet", quiet), self.entry("ready", ready)])

        report = json.loads((self.home / "board" / "lacking.json").read_text(encoding="utf-8"))["book"]["missing"]
        self.assertGreaterEqual(len(report), 4, f"expected map, order and sentence items in {report!r}")
        self.assertIn(NO_SENTENCE, report)
        quiet_status = json.loads((self.home / "board" / "quiet.json").read_text(encoding="utf-8"))
        self.assertEqual(quiet_status["book"]["missing"], [])
        self.assertIsNone(quiet_status["book"]["says"])

        done = self.run_rollcall()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(done.stderr, "")
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), 4, lines)
        self.assertTrue(lines[0].startswith("lacking: "), lines[0])
        for item in report:
            self.assertIn(item, lines[0], f"missing verbatim report item {item!r} in {lines[0]!r}")
        self.assertEqual(lines[0].count(NO_SENTENCE), 1, f"no-sentence repeated: {lines[0]!r}")
        self.assertNotIn("keeps the book", lines[0])

        self.assertEqual(lines[1], f"quiet: {NO_SENTENCE}")
        self.assertEqual(lines[2], "ready: keeps the book")
        self.assertEqual(lines[3], "1 of 3 projects keep the book")

    def test_an_old_missing_or_unreadable_reading_never_keeps_the_book(self):
        stale = self.make_project(
            "stale",
            {
                "intents/live.md": LIVE,
                "plans/live.md": "# Live\n- orders/001-a.md\n",
                "orders/001-a.md": order("First", "Serves: intents/live.md #a finishes"),
            },
            say="First step is queued.",
        )
        stale_old = self.make_project("staleold", {"intents/live.md": LIVE}, say="First step is queued.")
        ready = self.make_project(
            "ready",
            {
                "intents/live.md": LIVE,
                "plans/live.md": "# Live\n- orders/001-a.md\n",
                "orders/001-a.md": order("First", "Serves: intents/live.md #a finishes"),
            },
            say="First step is queued.",
        )
        self.pull([self.entry("stale", stale), self.entry("staleold", stale_old), self.entry("ready", ready)])

        old_stamp = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat(timespec="seconds")
        board = self.home / "board"
        for name, drop_book in (("stale", False), ("staleold", True)):
            path = board / f"{name}.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["time"] = old_stamp
            if drop_book:
                # Copy older than order 692, also past the 15-minute reach window: both reasons must appear.
                data.pop("book")
            path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

        (board / "notobj.json").write_text("[]\n", encoding="utf-8")
        (board / "deep.json").write_text("[" * 5000 + "]" * 5000, encoding="utf-8")
        (board / "broken.json").write_text("{not json\n", encoding="utf-8")
        (board / "wrongceo.json").write_bytes((board / "ready.json").read_bytes())

        self.write_fleet([
            self.entry("stale", stale),
            self.entry("staleold", stale_old),
            self.entry("never", ready),
            self.entry("notobj", ready),
            self.entry("deep", ready),
            self.entry("broken", ready),
            self.entry("wrongceo", ready),
            self.entry("ready", ready),
        ])

        done = self.run_rollcall()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(done.stderr, "")
        lines = done.stdout.splitlines()
        self.assertEqual(len(lines), 9, lines)
        self.assertIn("not reached", lines[0])
        self.assertIn(old_stamp, lines[0])
        self.assertNotIn("keeps the book", lines[0])
        self.assertIn("not reached", lines[1])
        self.assertIn(old_stamp, lines[1])
        self.assertIn("older than the book", lines[1])
        self.assertIn("not reached", lines[2])
        self.assertIn("never", lines[2])
        self.assertEqual(lines[3], "notobj: unreadable")
        self.assertEqual(lines[4], "deep: unreadable")
        self.assertEqual(lines[5], "broken: unreadable")
        self.assertEqual(lines[6], "wrongceo: unreadable")
        self.assertEqual(lines[7], "ready: keeps the book")
        self.assertEqual(lines[8], "1 of 8 projects keep the book")

    def test_no_list_or_no_board_folder_exits_2(self):
        repo = self.make_project("alpha", {"intents/live.md": LIVE}, say="First step is queued.")
        valid = {"ceos": [self.entry("alpha", repo)]}

        cases = [
            ("empty home", None, None),
            ("missing list", None, "dir"),
            ("bad json list", "{not json", "dir"),
            ("deep json list", '{"a":' * 5000 + "1" + "}" * 5000, "dir"),
            ("empty ceos list", json.dumps({"ceos": []}), "dir"),
            ("missing board folder", json.dumps(valid), None),
            ("board is a file", json.dumps(valid), "file"),
            ("unreadable board folder", json.dumps(valid), "chmod0"),
        ]
        for label, fleet_text, board_kind in cases:
            with self.subTest(case=label):
                home = self.tmp / f"case-{label.replace(' ', '-')}"
                home.mkdir()
                if fleet_text is not None:
                    (home / "fleet.json").write_text(fleet_text, encoding="utf-8")
                board = home / "board"
                if board_kind == "dir":
                    board.mkdir()
                elif board_kind == "file":
                    board.write_text("not a folder\n", encoding="utf-8")
                elif board_kind == "chmod0":
                    board.mkdir()
                    board.chmod(0o000)
                try:
                    done = self.run_rollcall(home=home)
                finally:
                    if board_kind == "chmod0":
                        board.chmod(0o700)
                self.assertEqual(done.returncode, 2, f"{label}: {done.stdout!r} / {done.stderr!r}")
                self.assertEqual(done.stdout, "", f"{label}: unexpected stdout {done.stdout!r}")
                err_lines = done.stderr.splitlines()
                self.assertEqual(len(err_lines), 1, f"{label}: expected one error line, got {err_lines!r}")
                self.assertTrue(err_lines[0].strip(), f"{label}: blank error line")

    def test_uninspectable_list_path_exits_2(self):
        valid = json.dumps({"ceos": [{"name": "demo", "host": "lab", "folder": "."}]})

        def check_exit_2(label, home):
            done = self.run_rollcall(home=home)
            self.assertEqual(done.returncode, 2, f"{label}: {done.stdout!r} / {done.stderr!r}")
            self.assertEqual(done.stdout, "", f"{label}: unexpected stdout {done.stdout!r}")
            err_lines = done.stderr.splitlines()
            self.assertEqual(len(err_lines), 1, f"{label}: expected one error line, got {err_lines!r}")
            self.assertTrue(err_lines[0].strip(), f"{label}: blank error line")

        def make_home(name):
            home = self.tmp / name
            home.mkdir()
            (home / "board").mkdir()
            return home

        with self.subTest(case="overlong CEO_HOME"):
            check_exit_2("overlong CEO_HOME", self.tmp / ("x" * 256))

        with self.subTest(case="CEO_HOME is a regular file"):
            as_file = self.tmp / "home-file"
            as_file.write_text("not a folder\n", encoding="utf-8")
            check_exit_2("CEO_HOME is a regular file", as_file)

        with self.subTest(case="list symlink to overlong target"):
            home = make_home("symlink-overlong")
            (home / "fleet.json").symlink_to(self.tmp / ("y" * 256) / "fleet.json")
            check_exit_2("list symlink to overlong target", home)

        with self.subTest(case="list symlink loop"):
            home = make_home("symlink-loop")
            (home / "fleet.json").symlink_to("fleet.json")
            check_exit_2("list symlink loop", home)

        with self.subTest(case="list is a directory"):
            home = make_home("list-dir")
            (home / "fleet.json").mkdir()
            check_exit_2("list is a directory", home)

        with self.subTest(case="list is a FIFO"):
            home = make_home("list-fifo")
            os.mkfifo(home / "fleet.json")
            check_exit_2("list is a FIFO", home)

        if os.geteuid() != 0:
            with self.subTest(case="untraversable CEO_HOME"):
                locked = make_home("locked-home")
                (locked / "fleet.json").write_text(valid, encoding="utf-8")
                locked.chmod(0o000)
                try:
                    check_exit_2("untraversable CEO_HOME", locked)
                finally:
                    locked.chmod(0o700)

            with self.subTest(case="list symlink into untraversable folder"):
                vault = self.tmp / "locked-vault"
                vault.mkdir()
                (vault / "fleet.json").write_text(valid, encoding="utf-8")
                home = make_home("symlink-locked")
                (home / "fleet.json").symlink_to(vault / "fleet.json")
                vault.chmod(0o000)
                try:
                    check_exit_2("list symlink into untraversable folder", home)
                finally:
                    vault.chmod(0o700)

            with self.subTest(case="unreadable list file"):
                home = make_home("locked-list")
                list_path = home / "fleet.json"
                list_path.write_text(valid, encoding="utf-8")
                list_path.chmod(0o000)
                try:
                    check_exit_2("unreadable list file", home)
                finally:
                    list_path.chmod(0o600)

            with self.subTest(case="unsearchable board folder"):
                home = make_home("board-0400")
                (home / "fleet.json").write_text(valid, encoding="utf-8")
                board = home / "board"
                board.chmod(0o400)
                try:
                    check_exit_2("unsearchable board folder", home)
                finally:
                    board.chmod(0o700)


if __name__ == "__main__":
    unittest.main()
