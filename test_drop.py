"""`ceo.py drop intents/<name>.md --word delete`: refusals, rounds and revisions, book needs, unmerged branch tags,
and another intent left untouched."""
import datetime
import json
import os
import subprocess
import unittest

from test_ceo import order_text
from test_tick import TickCase


def order(title, head=""):
    extra = f"\n{head.strip()}\n" if head.strip() else ""
    return order_text("test -f built", title=title).replace("\n## Goal", f"{extra}\n## Goal", 1)


def keyed_intent(name, *steps):
    lines = "".join(f"  - Step {key.upper()} #{key}\n" for key in steps)
    return f"# {name}\n\n## Map\n### Now\n- plans/{name.lower()}.md — the work\n{lines}"


class Drop(TickCase):
    def file(self, files, message="filed"):
        for path, text in files.items():
            full = self.repo / path
            full.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(text, bytes):
                full.write_bytes(text)
            else:
                full.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def result(self, slug, **said):
        self.run_dir(slug).mkdir(parents=True, exist_ok=True)
        (self.run_dir(slug) / "result.json").write_text(json.dumps(said))

    def show(self, path, ref="main"):
        done = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=self.repo, env=self.env, capture_output=True)
        return done.stdout if done.returncode == 0 else None

    def book(self):
        done = self.ceo("board", "--name", "repo", "--host", "vps")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)["book"]

    def make_branch(self, name, filename="wip.txt", text="unmerged\n"):
        self.git("checkout", "-q", "-b", name)
        (self.repo / filename).write_text(text)
        self.git("add", filename)
        self.git("commit", "-qm", f"work on {name}")
        tip = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        return tip

    def today(self):
        return datetime.datetime.now(datetime.timezone.utc).date().isoformat()

    def drop_ok(self, intent="intents/old.md"):
        done = self.ceo("drop", intent, "--word", "delete")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done

    def bare_git(self, bare, *args):
        return self.git("--git-dir", str(bare), *args)

    def init_origin(self):
        bare = self.tmp / "origin.git"
        git_env = {**self.env, "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "gc.auto", "GIT_CONFIG_VALUE_0": "0",
                   "GIT_CONFIG_KEY_1": "maintenance.auto", "GIT_CONFIG_VALUE_1": "false"}
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], env=git_env, check=True, capture_output=True)
        self.git("remote", "add", "origin", str(bare))
        self.git("push", "-q", "origin", "main")
        return bare, git_env

    def push_from_clone(self, bare, git_env, name, files, message="remote"):
        other = self.tmp / name
        subprocess.run(["git", "clone", "-q", str(bare), str(other)], env=git_env, check=True, capture_output=True)
        for path, text in files.items():
            full = other / path
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(text)
        for args in (("add", "-A"), ("commit", "-qm", message), ("push", "-q", "origin", "main")):
            subprocess.run(["git", *args], cwd=other, env=git_env, check=True, capture_output=True)
        return self.bare_git(bare, "rev-parse", "main")

    def test_refusals_change_nothing_and_owner_md_is_never_read(self):
        self.file({
            "intents/old.md": keyed_intent("Old", "a"),
            "intents/shut.md": keyed_intent("Shut", "a"),
            "intents/shut.closed": "Closed earlier.\n",
            "intents/dir.md/child.txt": "not an intent file\n",
            "plans/old.md": "# Old\n- orders/001-a.md\n",
            "orders/001-a.md": order("A", "Serves: intents/old.md #a finishes"),
        })
        os.symlink("old.md", self.repo / "intents/link.md")
        self.git("add", "intents/link.md")
        self.git("commit", "-qm", "symlink intent")
        (self.repo / "intents/uncommitted.md").write_text(keyed_intent("Uncommitted", "a"))
        self.make_branch("order/001-a")
        before = self.git("rev-parse", "main")

        cases = (
            ("drop", "intents/old.md"),
            ("drop", "intents/old.md", "--word", ""),
            ("drop", "intents/old.md", "--word", "yes"),
            ("drop", "intents/old.md", "--word", "DELETE"),
            ("drop", "intents/old.md", "--word", "delete "),
            ("drop", "plans/old.md", "--word", "delete"),
            ("drop", "intents/sub/old.md", "--word", "delete"),
            ("drop", "intents/.md", "--word", "delete"),
            ("drop", "intents/missing.md", "--word", "delete"),
            ("drop", "intents/uncommitted.md", "--word", "delete"),
            ("drop", "intents/dir.md", "--word", "delete"),
            ("drop", "intents/link.md", "--word", "delete"),
            ("drop", "intents/shut.md", "--word", "delete"),
        )
        for args in cases:
            with self.subTest(args=args):
                done = self.ceo(*args)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("ceo: refused:", done.stderr)
                self.assertEqual(self.git("rev-parse", "main"), before)
                self.assertEqual(self.git("tag", "-l", "dropped/*"), "")

        # Dropping must neither read nor create $CEO_HOME/OWNER.md.
        fresh_home = self.tmp / "no-owner-home"
        self.env["CEO_HOME"] = str(fresh_home)
        (self.repo / "intents/uncommitted.md").unlink()
        done = self.ceo("drop", "intents/old.md", "--word", "delete")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertFalse(fresh_home.exists(), "drop created CEO_HOME / OWNER.md")

        # Dropping again refuses, even when OWNER.md contains unreadable invalid UTF-8 bytes.
        fresh_home.mkdir()
        (fresh_home / "OWNER.md").write_bytes(b"\xff not utf-8\n")
        after = self.git("rev-parse", "main")
        again = self.ceo("drop", "intents/old.md", "--word", "delete")
        self.assertEqual(again.returncode, 2, again.stdout + again.stderr)
        self.assertIn("already closed", again.stderr)
        self.assertEqual(self.git("rev-parse", "main"), after)

    def test_rounds_revisions_serves_and_other_intent_left_untouched(self):
        self.file({
            "intents/old.md": keyed_intent("Old", "a", "b", "c", "d", "e"),
            "intents/other.md": keyed_intent("Other", "a"),
            "plans/old.md": "# Old\n- orders/001-a.md\n- orders/002-b.md\n- orders/003-c.md\n- orders/004-d.md\n- orders/008-e.md\n",
            "plans/other.md": "# Other\n- orders/010-o.md\n",
            # Family 001: earlier failed round + merged round -> finished/merged, neither cut.
            "orders/001-first.md": order("A first", "Serves: intents/old.md #a finishes"),
            "orders/001-a.md": order("A round 2", "ORDER: 001\nROUND: 2\nREPLACES: orders/001-first.md"),
            # Family 002: round 1, round 2, conflict join -> all 3 cut, counts as 1 order cut.
            "orders/002-b.md": order("B", "Serves: intents/old.md #b finishes"),
            "orders/002-round-2.md": order("B round 2", "ORDER: 002\nROUND: 2\nREPLACES: orders/002-b.md"),
            "orders/002-join-abcdef0.md": order("B join", "ORDER: 002\nREPLACES: orders/002-round-2.md"),
            # Family 003 already cut -> revision 005 (+ round 2) and revision 006 cut, 003.cut untouched.
            "orders/003-c.md": order("C", "Serves: intents/old.md #c finishes"),
            "orders/003-c.cut": "earlier cut reason\n",
            "orders/005-c-revised.md": order("C revised", "ORDER: 005\nROUND: 1\nRevises: orders/003-c.md"),
            "orders/005-round-2.md": order("C revised r2", "ORDER: 005\nROUND: 2\nREPLACES: orders/005-c-revised.md"),
            "orders/006-c-rev2.md": order("C rev 2", "ORDER: 006\nROUND: 1\nRevises: orders/005-round-2.md"),
            # Family 004: round 1 already cut, round 2 uncut -> only round 2 gets .cut, 004-d.cut untouched.
            "orders/004-d.md": order("D", "Serves: intents/old.md #d finishes"),
            "orders/004-d.cut": "prior cut\n",
            "orders/004-round-2.md": order("D r2", "ORDER: 004\nROUND: 2\nREPLACES: orders/004-d.md"),
            # Order 007: NOT in any plan, linked only by Serves: on top.
            "orders/007-extra.md": order("Extra", "Serves: intents/old.md on top"),
            # Family 008: round 2 already cut, round 1 reviewed & surviving -> family still unfinished, round 1 cut.
            "orders/008-e.md": order("E", "Serves: intents/old.md #e finishes"),
            "orders/008-round-2.md": order("E r2", "ORDER: 008\nROUND: 2\nREPLACES: orders/008-e.md"),
            "orders/008-round-2.cut": "round 2 cut\n",
            # Another intent's orders (plan + Serves: on top).
            "orders/010-o.md": order("O", "Serves: intents/other.md #a finishes"),
            "orders/011-o-extra.md": order("O extra", "Serves: intents/other.md on top"),
        })
        head = self.git("rev-parse", "HEAD")
        self.result("001-first", state="failed")
        self.result("001-a", state="done", merged=head)
        self.result("008-e", state="done", head=head)
        (self.run_dir("008-e") / "review.json").write_text(json.dumps({"verdict": "survives", "commit": head}))
        before = self.git("rev-parse", "main")

        done = self.drop_ok()
        lines = [line for line in done.stdout.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1, done.stdout)
        self.assertIn("intents/old.md", lines[0])
        self.assertEqual(self.git("rev-list", "--count", f"{before}..main"), "1")

        day = self.today()
        self.assertEqual(self.show("intents/old.closed").decode(),
                         f"Dropped by the owner on {day}: 6 orders cut, 1 merged before\n")

        expected_new_cuts = {
            "orders/002-b.cut", "orders/002-round-2.cut", "orders/002-join-abcdef0.cut",
            "orders/004-round-2.cut", "orders/005-c-revised.cut", "orders/005-round-2.cut",
            "orders/006-c-rev2.cut", "orders/007-extra.cut", "orders/008-e.cut",
        }
        changed = self.git("diff", "--name-status", "--no-renames", before, "main").splitlines()
        self.assertEqual(set(changed), {f"A\t{p}" for p in (*expected_new_cuts, "intents/old.closed")})
        for path in expected_new_cuts:
            self.assertEqual(self.show(path).decode(), "dropped by the owner\n", path)
        # Existing .cut files were preserved verbatim.
        self.assertEqual(self.show("orders/003-c.cut").decode(), "earlier cut reason\n")
        self.assertEqual(self.show("orders/004-d.cut").decode(), "prior cut\n")
        self.assertEqual(self.show("orders/008-round-2.cut").decode(), "round 2 cut\n")
        # Merged family and other intent were never cut.
        all_orders = set(self.git("ls-tree", "--name-only", "main", "orders/").splitlines())
        for absent in ("orders/001-first.cut", "orders/001-a.cut", "orders/010-o.cut", "orders/011-o-extra.cut"):
            self.assertNotIn(absent, all_orders)
        self.assertIsNone(self.show("intents/other.closed"))

        book = self.book()
        self.assertEqual([i["intent"] for i in book["intents"]], ["intents/other.md"])
        self.assertEqual(book["unbooked"], [])

    def test_tags_unmerged_branches_and_cut_branches_never_moving_existing_tags(self):
        self.file({
            "intents/old.md": keyed_intent("Old", "a", "b"),
            "intents/other.md": keyed_intent("Other", "a"),
            "plans/old.md": "# Old\n- orders/001-a.md\n- orders/002-b.md\n",
            "plans/other.md": "# Other\n- orders/010-o.md\n",
            "orders/001-a.md": order("A", "Serves: intents/old.md #a finishes"),
            "orders/002-b.md": order("B", "Serves: intents/old.md #b finishes"),
            "orders/010-o.md": order("O", "Serves: intents/other.md #a finishes"),
        })
        base = self.git("rev-parse", "main")
        tip_a = self.make_branch("order/001-a", "a.txt")
        tip_a_cut1 = self.make_branch("order/001-a-cut-1", "a1.txt")
        tip_a_cut2 = self.make_branch("order/001-a-cut-2", "a2.txt")
        self.git("branch", "order/001-a-cut-3", "main")  # merged (at main): must not be tagged
        self.make_branch("order/001-a-spin-1", "aspin.txt")  # spin branch: must not be tagged
        tip_b = self.make_branch("order/002-b", "b.txt")
        self.make_branch("order/010-o", "o.txt")  # other intent: must not be tagged

        day = self.today()
        # Pre-existing tag on 002-b must never be moved.
        self.git("tag", f"dropped/{day}/002-b", base)

        self.drop_ok()

        tags = set(self.git("tag", "-l", "dropped/*").splitlines())
        self.assertEqual(tags, {
            f"dropped/{day}/001-a",
            f"dropped/{day}/001-a-cut-1",
            f"dropped/{day}/001-a-cut-2",
            f"dropped/{day}/002-b",
        })
        self.assertEqual(self.git("rev-parse", f"refs/tags/dropped/{day}/001-a^{{commit}}"), tip_a)
        self.assertEqual(self.git("rev-parse", f"refs/tags/dropped/{day}/001-a-cut-1^{{commit}}"), tip_a_cut1)
        self.assertEqual(self.git("rev-parse", f"refs/tags/dropped/{day}/001-a-cut-2^{{commit}}"), tip_a_cut2)
        self.assertEqual(self.git("rev-parse", f"refs/tags/dropped/{day}/002-b^{{commit}}"), base,
                         "existing tag was moved")
        self.assertNotEqual(tip_b, base)
        # Branches themselves are kept (not deleted).
        for branch in ("order/001-a", "order/001-a-cut-1", "order/002-b", "order/010-o"):
            self.assertTrue(self.git("rev-parse", "-q", "--verify", f"refs/heads/{branch}"))

    def test_closes_only_the_intents_open_needs_preserving_every_earlier_byte(self):
        self.file({
            "intents/old.md": keyed_intent("Old", "a"),
            "intents/other.md": keyed_intent("Other", "a"),
            "plans/old.md": "# Old\n- orders/001-a.md\n",
            "plans/other.md": "# Other\n- orders/010-o.md\n",
            "orders/001-a.md": order("A", "Serves: intents/old.md #a finishes"),
            "orders/010-o.md": order("O", "Serves: intents/other.md #a finishes"),
        })
        tip = self.git("rev-parse", "main")
        at = "2026-12-01T10:00:00+00:00"
        raw_book = (
            json.dumps({"need": "eye", "id": 1, "what": "Check old", "intent": "intents/old.md", "at": at, "main": tip}).encode() + b"\r\n"
            + b'{"raw":"\xff"}\r'
            + json.dumps({"need": "word", "id": 2, "what": "Check other", "intent": "intents/other.md", "at": at, "main": tip}).encode() + b"\n"
            + json.dumps({"need": "login", "id": 3, "what": "Sign in", "at": at, "main": tip}).encode() + b"\n"
            + json.dumps({"need": "eye", "id": 4, "what": "Done old", "intent": "intents/old.md", "at": at, "main": tip}).encode() + b"\n"
            + json.dumps({"done": 4, "at": at, "main": tip}).encode() + b"\n"
            + json.dumps({"need": "word", "id": 5, "what": "Second old", "intent": "intents/old.md", "at": at, "main": tip}).encode()
        )
        self.file({"book.jsonl": raw_book}, "raw book")

        # Corrupt book.jsonl blob refuses without changing main or tagging branches.
        self.make_branch("order/001-a")
        before = self.git("rev-parse", "main")
        oid = self.git("rev-parse", "main:book.jsonl")
        blob_path = self.repo / ".git" / "objects" / oid[:2] / oid[2:]
        saved = blob_path.read_bytes()
        try:
            blob_path.unlink()
            bad = self.ceo("drop", "intents/old.md", "--word", "delete")
            self.assertEqual(bad.returncode, 2, bad.stdout + bad.stderr)
            self.assertIn("book.jsonl cannot be read", bad.stderr)
            self.assertEqual(self.git("rev-parse", "main"), before)
            self.assertEqual(self.git("tag", "-l", "dropped/*"), "")
        finally:
            blob_path.write_bytes(saved)

        done = self.ceo("drop", "intents/old.md", "--word", "delete")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        after_bytes = self.show("book.jsonl")
        self.assertTrue(after_bytes.startswith(raw_book + b"\n"), "earlier bytes of book.jsonl changed")
        appended = [json.loads(line) for line in after_bytes[len(raw_book) + 1:].decode("utf-8").splitlines()]
        self.assertEqual([row["done"] for row in appended], [1, 5])
        self.assertTrue(all(row["main"] == before for row in appended))
        book = self.book()
        self.assertEqual([(n["id"], n["intent"]) for n in book["needs"]], [(2, "intents/other.md"), (3, None)])
        self.assertEqual([i["intent"] for i in book["intents"]], ["intents/other.md"])

    def test_origin_push_refusal_on_closed_origin_and_empty_unkeyed_intents(self):
        self.file({
            "intents/empty.md": "# Empty\n\nNo map yet.\n",
            "intents/unkeyed.md": "# Unkeyed\n\n## Map\n### Now\n- plans/unkeyed.md — work\n  - First piece\n",
            "intents/remote.md": keyed_intent("Remote", "a"),
            "plans/unkeyed.md": "# Unkeyed\n- orders/001-u.md\n",
            "orders/001-u.md": order("U"),
            "orders/002-u-rev.md": order("U rev", "ORDER: 002\nROUND: 1\nRevises: orders/001-u.md"),
        })
        bare, git_env = self.init_origin()

        # Empty intent drops with 0 cut, 0 merged, pushed to origin.
        self.drop_ok("intents/empty.md")
        day = self.today()
        self.assertEqual(self.bare_git(bare, "show", "main:intents/empty.closed"),
                         f"Dropped by the owner on {day}: 0 orders cut, 0 merged before")

        # Unkeyed intent cuts its plan's order and its revision.
        self.drop_ok("intents/unkeyed.md")
        self.assertEqual(self.show("orders/001-u.cut").decode(), "dropped by the owner\n")
        self.assertEqual(self.show("orders/002-u-rev.cut").decode(), "dropped by the owner\n")
        self.assertEqual(self.show("intents/unkeyed.closed").decode(),
                         f"Dropped by the owner on {day}: 2 orders cut, 0 merged before\n")

        # Another clone closes intents/remote.md on origin/main while local main is behind -> drop refuses.
        origin_tip = self.push_from_clone(bare, git_env, "other-clone", {"intents/remote.closed": "Closed on origin.\n"})
        local_tip = self.git("rev-parse", "main")
        refused = self.ceo("drop", "intents/remote.md", "--word", "delete")
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("already closed", refused.stderr)
        self.assertEqual(self.bare_git(bare, "rev-parse", "main"), origin_tip)
        self.assertEqual(self.git("rev-parse", "main"), local_tip)

    def test_merge_commit_on_origin_leaves_multi_round_family_untouched_while_unpushed_cuts(self):
        self.file({
            "intents/old.md": keyed_intent("Old", "a", "b"),
            "plans/old.md": "# Old\n- orders/001-first.md\n- orders/002-b.md\n",
            "orders/001-first.md": order("A r1", "Serves: intents/old.md #a finishes"),
            "orders/001-round-2.md": order("A r2", "ORDER: 001\nROUND: 2\nREPLACES: orders/001-first.md"),
            "orders/002-b.md": order("B", "Serves: intents/old.md #b finishes"),
        })
        bare, git_env = self.init_origin()
        # Family 001: round 1 failed with unmerged branch; round 2's door merge landed on origin/main only (local behind).
        self.make_branch("order/001-first", "r1.txt")
        self.result("001-first", state="failed", order="orders/001-first.md")
        landed = self.push_from_clone(bare, git_env, "door-clone", {"built.txt": "landed on origin\n"}, "A (#1)")
        self.result("001-round-2", state="done", order="orders/001-round-2.md", head=landed, merge_commit=landed)
        # Family 002: merge_commit points to an unpushed local branch commit (not on main) -> must still be cut and tagged.
        unpushed = self.make_branch("order/002-b", "b.txt")
        self.result("002-b", state="done", order="orders/002-b.md", head=unpushed, merge_commit=unpushed)

        self.drop_ok()
        day = self.today()
        self.assertEqual(self.bare_git(bare, "show", "main:intents/old.closed"),
                         f"Dropped by the owner on {day}: 1 orders cut, 1 merged before")
        cuts = set(self.bare_git(bare, "ls-tree", "--name-only", "main", "orders/").splitlines())
        self.assertIn("orders/002-b.cut", cuts)
        self.assertNotIn("orders/001-first.cut", cuts)
        self.assertNotIn("orders/001-round-2.cut", cuts)
        self.assertEqual(set(self.git("tag", "-l", "dropped/*").splitlines()), {f"dropped/{day}/002-b"})
        self.assertEqual(self.git("rev-parse", f"refs/tags/dropped/{day}/002-b^{{commit}}"), unpushed)

    def test_refused_missing_or_origin_closed_intent_leaves_pending_night_unpushed(self):
        self.file({"intents/remote.md": "# Remote\n"})
        before = self.git("rev-parse", "main")
        bare, git_env = self.init_origin()
        day = "2026-12-16"
        self.file({f"routines/night-{day}.md": "# Night\n"}, "pending night")
        pending = self.repo / ".ceo" / "night" / day / "result.json"
        pending.parent.mkdir(parents=True)
        pending.write_text(json.dumps({"date": day, "base": before, "filed": True, "pushed": False,
                                       "recorded": self.git("rev-parse", "main")}))
        # Missing intent refuses without pushing the pending night.
        missing = self.ceo("drop", "intents/missing.md", "--word", "delete")
        self.assertEqual(missing.returncode, 2, missing.stdout + missing.stderr)
        self.assertIn("not on main", missing.stderr)
        self.assertEqual(self.bare_git(bare, "rev-parse", "main"), before)
        self.assertFalse(json.loads(pending.read_text())["pushed"])
        # An intent open locally but closed on origin/main also refuses without pushing the pending night.
        origin_tip = self.push_from_clone(bare, git_env, "other-clone", {"intents/remote.closed": "Closed on origin.\n"})
        closed = self.ceo("drop", "intents/remote.md", "--word", "delete")
        self.assertEqual(closed.returncode, 2, closed.stdout + closed.stderr)
        self.assertIn("already closed", closed.stderr)
        self.assertEqual(self.bare_git(bare, "rev-parse", "main"), origin_tip)
        self.assertFalse(json.loads(pending.read_text())["pushed"])

    def test_prefix_and_descendant_tags_block_drop_without_closing_or_moving_tags(self):
        self.file({
            "intents/old.md": "# Old\n",
            "orders/001-a.md": order("A", "Serves: intents/old.md on top"),
            "orders/002-b.md": order("B", "Serves: intents/old.md on top"),
        })
        base = self.git("rev-parse", "main")
        self.make_branch("order/001-a", "a.txt")
        tip_b = self.make_branch("order/002-b", "b.txt")
        day = self.today()
        for blocker in (f"dropped/{day}", f"dropped/{day}/001-a/sub"):
            with self.subTest(blocker=blocker):
                self.git("tag", blocker, base)
                try:
                    done = self.ceo("drop", "intents/old.md", "--word", "delete")
                    self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                    self.assertIn("blocks creating", done.stderr)
                    self.assertEqual(self.git("rev-parse", "main"), base)
                    self.assertIsNone(self.show("intents/old.closed"))
                    self.assertEqual(self.git("rev-parse", f"refs/tags/{blocker}"), base)
                    self.assertEqual(self.git("tag", "-l", "dropped/*"), blocker)
                finally:
                    self.git("tag", "-d", blocker)
        # An exact existing tag on 001-a does not block dropping: it stays at base while 002-b gets tagged.
        self.git("tag", f"dropped/{day}/001-a", base)
        self.drop_ok()
        self.assertEqual(self.git("rev-parse", f"refs/tags/dropped/{day}/001-a"), base)
        self.assertEqual(self.git("rev-parse", f"refs/tags/dropped/{day}/002-b^{{commit}}"), tip_b)

    def test_merged_before_counts_only_families_with_a_commit_on_main(self):
        self.file({
            "intents/old.md": "# Old\n",
            "orders/001-hand-off.md": order("Hand off", "Serves: intents/old.md on top"),
            "orders/002-hand-on.md": order("Hand on", "Serves: intents/old.md on top"),
            "orders/003-picked.md": order("Picked", "Serves: intents/old.md on top"),
            "orders/004-bad-sha.md": order("Bad sha", "Serves: intents/old.md on top"),
        })
        on_main = self.git("rev-parse", "main")
        off_main = self.make_branch("order/004-bad-sha", "off.txt")
        hand = self.repo / ".ceo" / "landed-by-hand"
        hand.mkdir(parents=True)
        (hand / "001-hand-off").write_text(f"{off_main}\n")
        (hand / "002-hand-on").write_text(f"{on_main[:12]} landed manually\n")
        self.result("003-picked", state="done", mocks=["a"], picked=1)
        self.result("004-bad-sha", state="done", merged=off_main)

        self.drop_ok()
        self.assertEqual(self.show("intents/old.closed").decode(),
                         f"Dropped by the owner on {self.today()}: 1 orders cut, 1 merged before\n")
        cuts = set(self.git("ls-tree", "--name-only", "main", "orders/").splitlines())
        self.assertIn("orders/004-bad-sha.cut", cuts)
        for untouched in ("orders/001-hand-off.cut", "orders/002-hand-on.cut", "orders/003-picked.cut"):
            self.assertNotIn(untouched, cuts)

    def test_bug_orders_serving_dropped_intent_off_map_are_cut_with_rounds_and_revisions(self):
        self.file({
            "intents/old.md": keyed_intent("Old", "a"),
            "intents/other.md": keyed_intent("Other", "a"),
            "orders/001-bug-7-reproduce.md": order("Repro 7", "Serves: intents/old.md on top"),
            "orders/001-round-2.md": order("Repro 7 r2", "ORDER: 001\nROUND: 2\nREPLACES: orders/001-bug-7-reproduce.md"),
            "orders/002-revised.md": order("Repro 7 rev", "ORDER: 002\nROUND: 1\nRevises: orders/001-bug-7-reproduce.md"),
            "orders/003-bug-8-fix.md": order("Unrelated bug"),
            "orders/004-bug-9-fix.md": order("Other intent bug", "Serves: intents/other.md #a finishes"),
        })
        self.drop_ok()
        self.assertEqual(self.show("intents/old.closed").decode(),
                         f"Dropped by the owner on {self.today()}: 2 orders cut, 0 merged before\n")
        cuts = set(self.git("ls-tree", "--name-only", "main", "orders/").splitlines())
        for expected in ("orders/001-bug-7-reproduce.cut", "orders/001-round-2.cut", "orders/002-revised.cut"):
            self.assertIn(expected, cuts)
        for untouched in ("orders/003-bug-8-fix.cut", "orders/004-bug-9-fix.cut"):
            self.assertNotIn(untouched, cuts)

    def test_executable_book_preserves_mode_and_bytes_across_needs_and_regular_stays_644(self):
        self.file({"intents/old.md": "# Old\n", "intents/other.md": "# Other\n"})
        tip, at = self.git("rev-parse", "main"), "2026-12-01T10:00:00+00:00"
        raw = (
            json.dumps({"need": "eye", "id": 1, "what": "First old", "intent": "intents/old.md", "at": at, "main": tip}).encode() + b"\r\n"
            + b'{"raw":"\xff"}\r'
            + json.dumps({"need": "word", "id": 2, "what": "Other need", "intent": "intents/other.md", "at": at, "main": tip}).encode() + b"\n"
            + json.dumps({"need": "login", "id": 3, "what": "Second old", "intent": "intents/old.md", "at": at, "main": tip}).encode()
        )
        (self.repo / "book.jsonl").write_bytes(raw)
        (self.repo / "book.jsonl").chmod(0o755)
        self.git("add", "--chmod=+x", "book.jsonl")
        self.git("commit", "-qm", "executable raw book")
        self.assertEqual(self.git("ls-tree", "main", "book.jsonl").split()[0], "100755")

        self.drop_ok()
        self.assertEqual(self.git("ls-tree", "main", "book.jsonl").split()[0], "100755")
        after = self.show("book.jsonl")
        self.assertTrue(after.startswith(raw + b"\n"))
        appended = [json.loads(line) for line in after[len(raw) + 1:].decode("utf-8").splitlines()]
        self.assertEqual([row["done"] for row in appended], [1, 3])
        # A regular 100644 book.jsonl stays 100644 when closing another intent's need.
        (self.repo / "book.jsonl").chmod(0o644)
        self.git("add", "--chmod=-x", "book.jsonl")
        self.git("commit", "-qm", "regular book")
        self.drop_ok("intents/other.md")
        self.assertEqual(self.git("ls-tree", "main", "book.jsonl").split()[0], "100644")


    def start_waiting(self, slug, order_path):
        marker, began = self.tmp / "worker", self.tmp / f"worker-{slug}"
        worker = self.model("wait", str(marker), str(self.release))
        proc = self.ceo_bg("run", order_path, "--worker", worker, "--timeout", "180")
        self.addCleanup(lambda: proc.poll() is None and (proc.kill(), proc.communicate(timeout=30)))
        self.wait_for(lambda: began.exists() and began.read_text().strip(), f"{slug} worker started")
        self.kill_later([int(began.read_text())])
        return proc

    def test_origin_drop_tags_recovered_live_build_with_drop_date_and_manual_cut_does_not(self):
        self.file({
            "intents/old.md": "# Old\n",
            "orders/001-a.md": order("A", "Serves: intents/old.md on top"),
            "orders/002-manual.md": order("Manual"),
        })
        bare, git_env = self.init_origin()
        run_drop = self.start_waiting("001-a", "orders/001-a.md")
        run_manual = self.start_waiting("002-manual", "orders/002-manual.md")
        (self.repo / ".ceo/wt/001-a/partial.txt").write_text("dropped work\n")
        (self.repo / ".ceo/wt/002-manual/manual.txt").write_text("manual work\n")
        # Drop 001-a on origin with an earlier date and cut 002-manual manually; local checkout stays behind.
        self.push_from_clone(bare, git_env, "remote-drop", {
            "orders/001-a.cut": "dropped by the owner\n",
            "intents/old.closed": "Dropped by the owner on 2026-12-01: 1 orders cut, 0 merged before\n",
            "orders/002-manual.cut": "Cut manually.\n",
        }, "drop and manual cut")
        self.idle_tick()
        self.assertEqual(run_drop.wait(timeout=30), 2)
        self.assertEqual(run_manual.wait(timeout=30), 2)
        self.idle_tick()
        self.assertEqual(self.git("show", "order/001-a-cut-1:partial.txt"), "dropped work")
        self.assertEqual(self.git("show", "order/002-manual-cut-1:manual.txt"), "manual work")
        tip = self.git("rev-parse", "order/001-a-cut-1")
        self.assertIn("dropped/2026-12-01/001-a-cut-1", self.git("tag", "--points-at", tip).splitlines())
        self.assertEqual(self.git("tag", "-l", "dropped/*"), "dropped/2026-12-01/001-a-cut-1")


if __name__ == "__main__":
    unittest.main()
