"""Facts with no entry in the book: merges outside the book and steps reading built with no merge behind them are listed
as `unbooked`, shown on the CEO's hand-off, and put under STATUS.md's Held section once a UTC day."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import board
import book
from test_ceo import order_text
from test_tick import TickCase

KERNEL = Path(__file__).resolve().parent
LIVE = "# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - The first step #a\n  - The second step #b\n"
PLAIN = "# Plain\n\n## Map\n### Now\n- plans/plain.md — unkeyed work\n  - A step without a key\n"
SHUT = "# Shut\n\n## Map\n### Past\n- plans/shut.md — past work\n  - Past step #a\n"


def order(title, head):
    return order_text("test -f built", title=title).replace("\n## Goal", f"\n{head}\n\n## Goal" if head else "\n## Goal", 1)


class Unbooked(TickCase):
    def file(self, files, message="filed"):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def merge(self, branch, slug=None, days_ago=0):
        self.git("checkout", "-qb", branch)
        self.file({f"{branch.replace('/', '-')}.txt": "built\n"}, f"build {branch}")
        self.git("checkout", "-q", "main")
        stamp = {} if not days_ago else {"GIT_COMMITTER_DATE": f"@{int(self.git('log', '-1', '--format=%ct')) - days_ago * 86400} +0000"}
        subprocess.run(["git", "merge", "-q", "--no-ff", "-m", f"Merge {branch}", branch], cwd=self.repo, env={**self.env, **stamp}, check=True)
        sha = self.git("rev-parse", "HEAD")
        if slug:
            self.run_dir(slug).mkdir(parents=True, exist_ok=True)
            (self.run_dir(slug) / "result.json").write_text(json.dumps({"state": "done", "merged": sha}))
        return sha

    def book(self):
        done = self.ceo("board", "--name", "repo", "--host", "vps")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def hand_text(self, got_book):
        home = self.tmp / "hand-home"
        (home / "board").mkdir(parents=True, exist_ok=True)
        (home / "fleet.json").write_text(json.dumps({"ceos": [{"name": "repo", "host": "vps", "folder": str(self.repo)}]}))
        (home / "board" / "repo.json").write_text(json.dumps({"ceo": "repo", "host": "vps", "time": "2026-12-10T12:00:00+00:00", "book": got_book}))
        hand = subprocess.run([sys.executable, str(KERNEL / "tools" / "hand.py")], input=json.dumps({"cwd": str(self.repo)}),
                              capture_output=True, text=True, env={**self.env, "CEO_HOME": str(home)}, timeout=30)
        self.assertEqual(hand.returncode, 0, hand.stderr)
        return hand.stdout

    def tick_part(self):
        code = (f"import sys; sys.path.insert(0, {str(KERNEL)!r}); from pathlib import Path; import book; "
                f"book.put_unbooked(Path({str(self.repo)!r}))")
        done = subprocess.run([sys.executable, "-c", code], cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=200)
        self.assertEqual(done.returncode, 0, done.stderr)
        return (self.repo / "STATUS.md").read_text() if (self.repo / "STATUS.md").exists() else ""

    def test_a_merge_no_step_holds_is_listed_and_one_the_book_holds_is_not(self):
        self.file({"intents/live.md": LIVE, "intents/shut.md": SHUT, "intents/shut.closed": "Closed.\n",
                   "orders/001-a.md": order("A", "Serves: intents/live.md #a part"),
                   "orders/002-top.md": order("Top", "Serves: on top"),
                   "orders/003-bug-5-fix.md": order("Bug five", ""),
                   "orders/004-loose.md": order("Loose", ""),
                   "orders/005-old.md": order("Old", ""),
                   "orders/006-shut.md": order("Shut", "Serves: intents/shut.md #a part"),
                   "orders/007-top-intent.md": order("Top intent", "Serves: intents/live.md on top")})
        old = self.merge("order/005-old", "005-old", days_ago=9)
        booked = [self.merge(f"order/{s}", s) for s in ("001-a", "002-top", "003-bug-5-fix", "007-top-intent")]
        loose = self.merge("order/004-loose", "004-loose")
        shut = self.merge("order/006-shut", "006-shut")
        hand = self.merge("hotfix")
        status = self.book()
        self.assertEqual(list(status["book"])[-1], "unbooked", "unbooked is not the last key of book")
        facts = status["book"]["unbooked"]
        self.assertEqual([(f["kind"], f["commit"], f["order"], f["subject"]) for f in facts],
                         [("merge", hand, None, "Merge hotfix"), ("merge", loose, "004", "Merge order/004-loose")],
                         "a merge no step holds is not listed, or one the book holds (a step, a shut intent, a bug, on top) or older than 7 days is")
        self.assertNotIn(old, [f["commit"] for f in facts])
        self.assertNotIn(shut, [f["commit"] for f in facts])
        self.assertTrue(all(b not in [f["commit"] for f in facts] for b in booked))
        told = self.hand_text(status["book"])
        merge_line = f"Not in the book: the merge {hand[:8]} (Merge hotfix)"
        self.assertIn(merge_line, told)
        self.assertLess(told.index(merge_line), told.index("Bug fixes:"), "unbooked facts must print before bug fixes")

    def test_a_step_built_with_no_merge_reads_stuck_and_is_listed_and_the_file_is_written(self):
        row = dict(number="001", title="A", state="landed", how="merged", piece="#a", merged_at="2026-12-01T00:00:00+00:00", commit=None)
        make = lambda commit: {"main": "", "bugs": None, "maps": [{"intent": "intents/x.md", "title": "X", "open": True, "stages": [
            {"pieces": [{"key": "#a", "line": "A"}, {"key": "#b", "line": "B"}], "orders": [dict(row, commit=commit)]}]}]}
        served = {"orders/001-a.md": {"serves": "line", "intent": "intents/x.md", "line": "#a", "ends": "finishes"}}
        got = book.page(self.repo, make(None), served)["book"]
        self.assertEqual([(s["key"], s["state"]) for s in got["intents"][0]["steps"]], [("#a", "stuck"), ("#b", "not started")])
        self.assertEqual(got["unbooked"], [{"kind": "built without merge", "intent": "intents/x.md", "key": "#a", "orders": ["001"]}])
        self.assertEqual((got["built"], got["intents"][0]["state"]), (0, "stuck"))
        fine = book.page(self.repo, make("a" * 40), served)["book"]
        self.assertEqual((fine["intents"][0]["steps"][0]["state"], fine["unbooked"]), ("built", []))
        told = self.hand_text(got)
        missing_line = "Not in the book: #a of intents/x.md reads built with no merge behind it"
        self.assertIn(missing_line, told, "the hand-off does not tell the CEO")
        self.assertLess(told.index(missing_line), told.index("Bug fixes:"))

    def test_once_a_day_each_new_fact_goes_to_the_ceo_and_a_gone_one_leaves(self):
        self.assertEqual(self.tick_part(), "")
        self.assertFalse((self.repo / ".ceo" / "unbooked.json").exists(), "ran daily pass with no open keyed intent")
        self.file({"intents/live.md": LIVE, "orders/004-loose.md": order("Loose", "")})
        loose = self.merge("order/004-loose", "004-loose")
        said = self.tick_part()
        line = f"- {loose[:8]} (Merge order/004-loose) merged on main as order 004, and no step of the book holds it"
        self.assertIn(line, said, "a fact not in the book was not put to the CEO")
        hand = self.merge("hotfix")
        self.assertNotIn("Merge hotfix", self.tick_part(), "the facts were put to the CEO twice in one day")
        kept = json.loads((self.repo / ".ceo" / "unbooked.json").read_text())
        (self.repo / ".ceo" / "unbooked.json").write_text(json.dumps({**kept, "day": "2000-01-01"}))
        self.file({"orders/004-loose.md": order("Loose", "Serves: on top")}, "say what 004 is")
        said = self.tick_part()
        hand_line = f"- {hand[:8]} (Merge hotfix) merged on main, and no step of the book holds it"
        self.assertIn(hand_line, said, "a new fact the next day was not put")
        self.assertNotIn(line, said, "a fact that left the book stayed before the CEO")
        # Built-without-merge facts are formatted under Held and removed once cleared.
        kept = json.loads((self.repo / ".ceo" / "unbooked.json").read_text())
        (self.repo / ".ceo" / "unbooked.json").write_text(json.dumps({**kept, "day": "2000-01-01"}))
        fake = {"book": {"unbooked": [{"kind": "built without merge", "intent": "intents/live.md", "key": "#a", "orders": ["001"]}]}}
        with mock.patch.object(board, "status_file", return_value=fake):
            book.put_unbooked(self.repo)
        said = (self.repo / "STATUS.md").read_text()
        self.assertIn("- `#a` of `intents/live.md` reads built by order 001, whose merge main does not hold", said)
        self.assertNotIn(hand_line, said)

    def join_merge(self, first, second):
        for slug in (first, second):
            self.git("checkout", "-qb", f"order/{slug}", "main")
            self.file({f"{slug}.txt": "built\n"}, f"build {slug}")
        self.git("merge", "-q", "--no-ff", "-m", f"Join {first} into {second}", f"order/{first}")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", f"Merge joined {first} and {second}", f"order/{second}")
        sha = self.git("rev-parse", "HEAD")
        for slug in (first, second):
            self.run_dir(slug).mkdir(parents=True, exist_ok=True)
            (self.run_dir(slug) / "result.json").write_text(json.dumps({"state": "done", "merged": sha}))
        return sha

    def test_joined_merge_is_excluded_whenever_any_owner_is_booked(self):
        self.file({"intents/live.md": LIVE, "intents/shut.md": SHUT, "intents/shut.closed": "Closed.\n",
                   "orders/001-a.md": order("A", "Serves: intents/live.md #a part"),
                   "orders/002-bug-5-fix.md": order("Bug five", ""),
                   "orders/003-top.md": order("Top", "Serves: on top"),
                   "orders/004-loose.md": order("Loose four", ""),
                   "orders/005-loose.md": order("Loose five", ""),
                   "orders/006-shut.md": order("Shut six", "Serves: intents/shut.md #a part"),
                   "orders/007-loose.md": order("Loose seven", ""),
                   "orders/008-shut.md": order("Shut eight", "Serves: intents/shut.md #a part"),
                   "orders/009-loose.md": order("Loose nine", ""),
                   "orders/010-loose.md": order("Loose ten", "")})
        step_join = self.join_merge("001-a", "004-loose")
        bug_join = self.join_merge("002-bug-5-fix", "005-loose")
        top_join = self.join_merge("003-top", "006-shut")
        shut_join = self.join_merge("007-loose", "008-shut")
        unbooked_join = self.join_merge("009-loose", "010-loose")
        got = self.book()["book"]
        self.assertEqual(got["intents"][0]["steps"][0]["orders"][0]["commit"], step_join)
        commits = [f["commit"] for f in got["unbooked"] if f["kind"] == "merge"]
        for held in (step_join, bug_join, top_join, shut_join):
            self.assertNotIn(held, commits, "a joined merge with a booked owner was listed as unbooked")
        self.assertEqual(commits, [unbooked_join], "a joined merge with only unbooked owners must still be listed")

    def test_merges_before_first_book_entry_and_for_shut_intents_are_excluded(self):
        self.file({"intents/live.md": LIVE, "intents/shut.md": SHUT,
                   "orders/001-before.md": order("Before", ""),
                   "orders/002-shut.md": order("Shut", "Serves: intents/shut.md #a part"),
                   "book.jsonl": "{not json\n"})
        base = self.git("rev-parse", "HEAD")
        before = self.merge("order/001-before", "001-before")
        entry = {"need": "eye", "id": 1, "what": "Check first row", "at": "2026-12-10T10:00:00+00:00", "main": base}
        self.file({"book.jsonl": "{not json\n" + json.dumps(entry) + "\n"}, "first book entry")
        shut = self.merge("order/002-shut", "002-shut")
        self.file({"intents/shut.closed": "Shut after landing.\n"}, "shut intent")
        after = self.merge("post-book-hotfix")
        later = {"say": "Second entry must not hide the post-book merge.", "at": "2026-12-10T11:00:00+00:00", "main": after}
        self.file({"book.jsonl": (self.repo / "book.jsonl").read_text() + json.dumps(later) + "\n"}, "second book entry")
        commits = [f["commit"] for f in self.book()["book"]["unbooked"]]
        self.assertEqual(commits, [after])
        self.assertNotIn(before, commits)
        self.assertNotIn(shut, commits)

    def test_first_book_commit_still_cuts_off_history_when_row_main_is_missing(self):
        self.file({"intents/live.md": LIVE, "orders/001-before.md": order("Before", "")})
        before = self.merge("order/001-before", "001-before")
        entry = {"say": "First entry referencing an absent commit.", "at": "2026-12-10T10:00:00+00:00", "main": "0" * 40}
        self.file({"book.jsonl": json.dumps(entry) + "\n"}, "first book entry")
        after = self.merge("post-book-hotfix")
        commits = [f["commit"] for f in self.book()["book"]["unbooked"]]
        self.assertEqual(commits, [after])
        self.assertNotIn(before, commits)

    def test_put_unbooked_does_nothing_without_an_open_keyed_intent_even_with_cache(self):
        self.file({"intents/live.md": LIVE, "orders/004-loose.md": order("Loose", "")})
        self.merge("order/004-loose", "004-loose")
        self.tick_part()
        cache, status = self.repo / ".ceo" / "unbooked.json", self.repo / "STATUS.md"
        cache.write_text(json.dumps({**json.loads(cache.read_text()), "day": "2000-01-01"}))
        self.file({"intents/live.closed": "Closed.\n"}, "close last keyed intent")
        before = cache.read_bytes(), status.read_bytes()
        with mock.patch.dict(os.environ, self.env), mock.patch.object(board, "status_file", side_effect=AssertionError("rebuilt status")):
            book.put_unbooked(self.repo)
        self.assertEqual((cache.read_bytes(), status.read_bytes()), before, "mutated cache or Held after closing last keyed intent")
        self.file({"intents/plain.md": PLAIN}, "open an unkeyed intent")
        with mock.patch.dict(os.environ, self.env), mock.patch.object(board, "status_file", side_effect=AssertionError("rebuilt status")):
            book.put_unbooked(self.repo)
        self.assertEqual((cache.read_bytes(), status.read_bytes()), before, "mutated cache or Held with only an unkeyed open intent")


if __name__ == "__main__":
    unittest.main()
