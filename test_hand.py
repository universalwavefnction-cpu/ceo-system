"""Handing a CEO chat its book via tools/hand.py."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HAND = ROOT / "tools/hand.py"
BOOK = {  # the new shape: no percent, built or total
    "says": {"text": "The door is built; the front page is in review.", "at": "2026-12-10T12:00:00+00:00", "main": "a" * 40},
    "age": {"commits_since": 3, "merged_since": 1},
    "needs": [{"id": 2, "kind": "eye", "what": "Look at the new card on the Mac", "at": "2026-12-10T12:01:00+00:00"}],
    "intents": [
        {
            "intent": "intents/the-book.md",
            "title": "The CEO keeps the book",
            "merged": 1,
            "planned": 2,
            "state": "building",
            "steps": [
                {
                    "key": "#p1",
                    "text": "One file a project",
                    "state": "built",
                    "orders": [
                        {
                            "number": "692",
                            "title": "One file",
                            "state": "landed",
                            "ends": "finishes",
                            "commit": "b" * 40,
                            "merged_at": "2026-12-10T10:00:00+00:00",
                        }
                    ],
                },
                {
                    "key": "#p2",
                    "text": "The door refuses",
                    "state": "stuck",
                    "why": "stopped",
                    "mover": "ceo",
                    "orders": [
                        {
                            "number": "694",
                            "title": "The door",
                            "state": "cannot start",
                            "ends": "part",
                            "commit": None,
                            "merged_at": None,
                            "why": "it serves `#p2` of `intents/the-book.md` and says neither `finishes` nor `part`",
                        }
                    ],
                },
            ],
        },
        {"intent": "intents/the-door.md", "title": "The door", "merged": 3, "planned": 4, "state": "building", "steps": []},
        {"intent": "intents/later.md", "title": "Later", "merged": None, "planned": 0, "state": "next in line", "steps": []},
    ],
    "fixes": {"built": 4, "building": 1, "stuck": 0},
}


class Hand(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.env = {
            **os.environ,
            "CEO_HOME": str(self.tmp / "ceo"),
            "HOME": str(self.tmp / "home"),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "S",
            "GIT_AUTHOR_EMAIL": "s@example.invalid",
            "GIT_COMMITTER_NAME": "S",
            "GIT_COMMITTER_EMAIL": "s@example.invalid",
        }
        self.project = self.tmp / "home" / "dev" / "shop"
        (self.project / "src").mkdir(parents=True)
        for args in (
            ("init", "-q", "-b", "main"),
            ("commit", "-q", "--allow-empty", "-m", "start"),
            ("worktree", "add", "-q", str(self.tmp / "wt")),
        ):
            subprocess.run(["git", *args], cwd=self.project, env=self.env, check=True, capture_output=True)
        (self.tmp / "ceo" / "board").mkdir(parents=True)
        (self.tmp / "ceo" / "fleet.json").write_text(
            json.dumps(
                {
                    "ceos": [
                        {
                            "name": "shop",
                            "host": "server",
                            "folder": "~/dev/shop",
                            "ssh": "shop.example",
                            "kernel": "~/ceo-kernel/ceo.py",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )

    def hand(self, cwd, source="startup", stdin=None, run_cwd=None, env=None):
        done = subprocess.run(
            [sys.executable, str(HAND)],
            input=stdin if stdin is not None else json.dumps({"cwd": str(cwd), "source": source}),
            cwd=run_cwd or self.tmp,
            env=env or self.env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_a_session_in_a_fleet_folder_is_handed_the_book_and_no_other_is(self):
        board = self.tmp / "ceo" / "board" / "shop.json"
        self.assertIn(f"# The book of shop: no status file has been pulled to {board.parent} yet.", self.hand(self.project))
        stamp = (datetime.now(timezone.utc) - timedelta(minutes=7)).isoformat(timespec="seconds")
        board.write_text(json.dumps({"ceo": "shop", "host": "server", "time": stamp, "book": BOOK}), encoding="utf-8")
        for where, source in ((self.project, "startup"), (self.project / "src", "compact")):
            said = self.hand(where, source)
            for words in (
                f"# The book of shop, as the owner's app prints it (written by server at {stamp}, 7 minutes ago)",
                "from this book alone",
                '"The door is built; the front page is in review." (said at 2026-12-10T12:00:00+00:00, 3 commits and 1 merges since).',
                "Merged: 4 of 6 orders.",
                "- eye #2: Look at the new card on the Mac",
                "- The CEO keeps the book (intents/the-book.md): building, 1 of 2 orders merged",
                "- The door (intents/the-door.md): building, 3 of 4 orders merged",
                "- Later (intents/later.md): next in line, not counted yet",
                "  - #p1 One file a project: built; 692 landed finishes",
                "  - #p2 The door refuses: its work cannot start or is held: the CEO moves it on; 694 cannot start part (it serves `#p2` of `intents/the-book.md` and says neither `finishes` nor `part`)",
                "Bug fixes: 4 merged this week, 1 building, 0 stuck.",
            ):
                self.assertIn(words, said, f"the hand-off at {where} ({source}) does not say {words!r}")
        for bad_stdin in ("", "{not json"):
            self.assertIn("# The book of shop", self.hand(self.project, stdin=bad_stdin, run_cwd=self.project))
        for where in (self.tmp / "wt", self.tmp):
            self.assertEqual(self.hand(where), "", f"a session at {where}, which no CEO's folder is, was handed a book")
        board.write_text(json.dumps({"ceo": "shop", "host": "server", "time": stamp}), encoding="utf-8")
        said = self.hand(self.project)
        self.assertIn("# The book of shop", said)
        self.assertIn("Its status file holds no book: its kernel copy is older than the book.", said)
        (self.tmp / "ceo" / "fleet.json").unlink()
        self.assertEqual(self.hand(self.project), "", "with no fleet.json a session was told something")

    def test_edges_multiple_entries_symlinks_and_unreadable_files_stay_quiet(self):
        board_dir = self.tmp / "ceo" / "board"
        stamp = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat(timespec="seconds").replace("+00:00", "Z")
        empty_book = {"percent": None, "built": 0, "total": 0, "says": None, "age": None, "needs": [], "intents": [], "fixes": {"built": 0, "building": 0, "stuck": 0}}
        (board_dir / "shop.json").write_text(json.dumps({"ceo": "shop", "host": "h1", "time": stamp, "book": empty_book}), encoding="utf-8")
        said = self.hand(self.project, env={**self.env, "GIT_DIR": str(self.tmp / "wt" / ".git")})
        self.assertIn("2 minutes ago", said)
        self.assertIn("The sentence: none yet.", said)
        self.assertIn("Merged: not counted yet.\n", said)
        self.assertNotIn("Open needs:", said)
        self.assertIn("Bug fixes: 0 merged this week, 0 building, 0 stuck.", said)
        link = self.tmp / "shop-link"
        link.symlink_to(self.project)
        (self.tmp / "ceo" / "fleet.json").write_text(
            json.dumps({"ceos": [
                {"name": "shop", "host": "h1", "folder": "~/dev/shop"},
                {"name": "mirror", "host": "h2", "folder": str(link)},
            ]}),
            encoding="utf-8",
        )
        both = self.hand(link)
        self.assertIn("# The book of shop", both)
        self.assertIn("# The book of mirror: no status file has been pulled", both)
        (board_dir / "shop.json").write_text("{not json", encoding="utf-8")
        self.assertNotIn("# The book of shop", self.hand(self.project))
        (board_dir / "shop.json").unlink()
        os.mkfifo(board_dir / "shop.json")
        self.assertNotIn("# The book of shop", self.hand(self.project))
        (self.tmp / "ceo" / "fleet.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(self.hand(self.project), "")

    def test_install_merges_one_hook_through_a_link_and_refuses_a_broken_file_whole(self):
        real, link, broken = self.tmp / "real-settings.json", self.tmp / "settings.json", self.tmp / "broken.json"
        theirs = {
            "model": "x",
            "hooks": {
                "SessionStart": [{"matcher": "*", "hooks": [{"type": "command", "command": "echo theirs"}]}],
                "Stop": [{"hooks": [{"type": "command", "command": "echo stop"}]}],
            },
        }
        real.write_text(json.dumps(theirs), encoding="utf-8")
        link.symlink_to(real)
        broken.write_text("{not json", encoding="utf-8")
        before = real.read_text(encoding="utf-8")
        done = subprocess.run([sys.executable, str(HAND), "install", str(link), str(broken)], env=self.env, capture_output=True, text=True)
        self.assertNotEqual(done.returncode, 0, "a broken settings file was not refused")
        self.assertEqual(real.read_text(encoding="utf-8"), before, "a refused install wrote a file")
        for again in (False, True):
            done = subprocess.run([sys.executable, str(HAND), "install", str(link)], env=self.env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(link.is_symlink(), "the install replaced a link with a file")
        got = json.loads(real.read_text(encoding="utf-8"))
        ours = [one for one in got["hooks"]["SessionStart"] if one.get("matcher") == "startup|resume|clear|compact"]
        self.assertEqual(len(ours), 1, "the hook is not there exactly once after two installs")
        self.assertEqual(ours[0]["hooks"][0]["command"].split()[-1], str(HAND.resolve()))
        self.assertEqual({**got, "hooks": {**got["hooks"], "SessionStart": got["hooks"]["SessionStart"][:1]}}, theirs, "the install changed what was there")

    def test_install_edges_creates_missing_preserves_mode_deduplicates_links_and_rejects_bad_shapes(self):
        # Missing file and parent dir are created with mode 0600 and the hook; second run leaves file untouched.
        fresh = self.tmp / "new-claude" / "settings.json"
        first = subprocess.run([sys.executable, str(HAND), "install", str(fresh)], env=self.env, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(len(first.stdout.splitlines()), 1)
        self.assertEqual(stat.S_IMODE(fresh.stat().st_mode), 0o600)
        got = json.loads(fresh.read_text(encoding="utf-8"))
        self.assertEqual(len(got["hooks"]["SessionStart"]), 1)
        compact = json.dumps(got, separators=(",", ":"))
        fresh.write_text(compact, encoding="utf-8")
        second = subprocess.run([sys.executable, str(HAND), "install", str(fresh)], env=self.env, capture_output=True, text=True)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("hands the book already", second.stdout)
        self.assertEqual(fresh.read_text(encoding="utf-8"), compact)

        # Preserves mode through a symlink and handles passing both real file and symlink in one call.
        shared = self.tmp / "shared.json"
        shared.write_text(json.dumps({"model": "y"}), encoding="utf-8")
        os.chmod(shared, 0o640)
        alias = self.tmp / "alias.json"
        alias.symlink_to(shared)
        both = subprocess.run([sys.executable, str(HAND), "install", str(shared), str(alias)], env=self.env, capture_output=True, text=True)
        self.assertEqual(both.returncode, 0, both.stderr)
        lines = both.stdout.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("hands the book already", lines[1])
        self.assertTrue(alias.is_symlink())
        self.assertEqual(stat.S_IMODE(shared.stat().st_mode), 0o640)
        self.assertEqual(len(json.loads(shared.read_text(encoding="utf-8"))["hooks"]["SessionStart"]), 1)

        # Dangling symlink creates target while keeping symlink intact.
        dangling_target = self.tmp / "dangling-dir" / "target.json"
        dangling = self.tmp / "dangling.json"
        dangling.symlink_to(dangling_target)
        made = subprocess.run([sys.executable, str(HAND), "install", str(dangling)], env=self.env, capture_output=True, text=True)
        self.assertEqual(made.returncode, 0, made.stderr)
        self.assertTrue(dangling.is_symlink())
        self.assertTrue(dangling_target.is_file())
        self.assertEqual(len(json.loads(dangling_target.read_text(encoding="utf-8"))["hooks"]["SessionStart"]), 1)

        # Bad shapes, non-regular files, and symlink loops refuse the whole call without writing untouched siblings.
        untouched = self.tmp / "untouched.json"
        untouched.write_text('{"hooks":{"Stop":[]}}', encoding="utf-8")
        for idx, body in enumerate(("[]", '{"hooks": null}', '{"hooks": []}', '{"hooks": {"SessionStart": {}}}', '{"hooks": {"SessionStart": null}}', '{"x": NaN}')):
            bad = self.tmp / f"bad-{idx}.json"
            bad.write_text(body, encoding="utf-8")
            refused = subprocess.run([sys.executable, str(HAND), "install", str(untouched), str(bad)], env=self.env, capture_output=True, text=True)
            self.assertNotEqual(refused.returncode, 0, f"bad shape {body} was accepted")
            self.assertEqual(untouched.read_text(encoding="utf-8"), '{"hooks":{"Stop":[]}}')
        fifo = self.tmp / "pipe.json"
        os.mkfifo(fifo)
        loop_a, loop_b = self.tmp / "loop-a.json", self.tmp / "loop-b.json"
        loop_a.symlink_to(loop_b)
        loop_b.symlink_to(loop_a)
        for bad_path in (self.tmp, fifo, loop_a):
            refused = subprocess.run([sys.executable, str(HAND), "install", str(untouched), str(bad_path)], env=self.env, capture_output=True, text=True)
            self.assertNotEqual(refused.returncode, 0, f"bad target {bad_path} was accepted")
            self.assertEqual(untouched.read_text(encoding="utf-8"), '{"hooks":{"Stop":[]}}')

        # Missing file arguments or unknown subcommand exit non-zero.
        for bad_args in (["install"], ["unknown"]):
            refused = subprocess.run([sys.executable, str(HAND), *bad_args], env=self.env, capture_output=True, text=True)
            self.assertNotEqual(refused.returncode, 0)


if __name__ == "__main__":
    unittest.main()
