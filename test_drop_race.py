"""`ceo.py drop` against what another process does at the same time: a fetch of another branch, a closure pushed
from another checkout while a pending night goes first, an origin with no main, and a ref lock on a drop's tag."""
import json
import shlex
import shutil
import subprocess
import unittest

import test_drop
import test_night
import test_tick


def shim(test, script):
    """A git first on PATH that runs script, the real git as {real}: the env for a ceo call."""
    folder = test.tmp / "shim"
    folder.mkdir()
    (folder / "git").write_text(script.replace("{real}", shlex.quote(shutil.which("git", path=test.env["PATH"]))))
    (folder / "git").chmod(0o755)
    return {**test.env, "PATH": f"{folder}:{test.env['PATH']}"}


def pending_night(test, intent="intents/old.md"):
    """An intent filed, then a night recorded here while origin was away: (its day, its result.json)."""
    (test.repo / "intents").mkdir()
    (test.repo / intent).write_text("# Old\n")
    test.commit_all("file the intent")
    test.gate("true")
    test.answering(ideas=[test_night.IDEA])
    day = test.night_at(-12)
    test.git("remote", "set-url", "origin", str(test.tmp / "away.git"))
    test.assertFalse(test.night_now(day, 30)["pushed"])
    test.git("remote", "set-url", "origin", str(test.origin))
    return day, test.repo / ".ceo" / "night" / day / "result.json"


class Race(test_night.NightCase):
    def test_every_fetch_racing_an_order_branch_fetch_publishes_only_the_night_and_the_closure(self):
        day, pending = pending_night(self)
        self.git("checkout", "-qb", "order/009-other")
        (self.repo / "unreviewed.txt").write_text("not reviewed\n")
        self.git("add", "unreviewed.txt")
        self.git("commit", "-qm", "unreviewed work")
        self.git("push", "-q", "origin", "order/009-other")
        self.git("checkout", "-q", "main")
        before = self.main()
        # Every fetch, the night's own and the retry's too, is followed by another one of the order's branch.
        env = shim(self, """#!/bin/sh
if [ "$1" = fetch ]; then
    {real} "$@" || exit $?
    exec {real} fetch -q origin order/009-other
fi
exec {real} "$@"
""")
        drop = self.ceo("drop", "intents/old.md", "--word", "delete", env=env)
        self.assertEqual(drop.returncode, 0, drop.stdout + drop.stderr)
        changed = self.git("diff", "--name-only", before, self.main()).splitlines()
        self.assertNotIn("unreviewed.txt", changed, "drop published the unrelated order's file")
        self.assertIn("intents/old.closed", changed)
        self.assertTrue(json.loads(pending.read_text())["pushed"])

    def test_closure_pushed_between_the_nights_fetch_and_its_push_leaves_everything_as_it_was(self):
        self.closure_under_the_push(moved=False)

    def test_closure_pushed_under_the_push_of_a_night_built_anew_leaves_its_record_as_it_was(self):
        self.closure_under_the_push(moved=True)

    def closure_under_the_push(self, moved):
        day, pending = pending_night(self)
        old_record, local = pending.read_bytes(), self.git("rev-parse", "main")
        other = self.clone_main()
        if moved:  # origin's main moved since the night: its push is a night built anew there, named before the push
            (other / "elsewhere.txt").write_text("other work\n")
            self.git("-C", str(other), "add", "elsewhere.txt")
            self.git("-C", str(other), "commit", "-qm", "other work")
            self.git("-C", str(other), "push", "-q", "origin", "main")
        (other / "intents/old.closed").write_text("Closed by another checkout.\n")
        self.git("-C", str(other), "add", "intents/old.closed")
        self.git("-C", str(other), "commit", "-qm", "close the intent elsewhere")
        closed = self.git("-C", str(other), "rev-parse", "main")
        count = self.tmp / "fetches"
        # The second fetch is the night push's own: the closure lands after it, before its push.
        env = shim(self, f"""#!/bin/sh
if [ "$1" = fetch ]; then
    {{real}} "$@" || exit $?
    echo >> {shlex.quote(str(count))}
    if [ "$(wc -l < {shlex.quote(str(count))})" -eq 2 ]; then
        exec {{real}} -C {shlex.quote(str(other))} push -q origin main
    fi
    exit 0
fi
exec {{real}} "$@"
""")
        drop = self.ceo("drop", "intents/old.md", "--word", "delete", env=env)
        self.assertGreaterEqual(len(count.read_text().splitlines()), 2, drop.stdout + drop.stderr)
        self.assertNotEqual(drop.returncode, 0, drop.stdout + drop.stderr)
        self.assertIn("already closed", drop.stderr)
        self.assertEqual(self.main(), closed, "the refused drop advanced origin after the concurrent closure")
        self.assertEqual(self.git("rev-parse", "main"), local)
        self.assertEqual(pending.read_bytes(), old_record)

    def test_stale_origin_ref_and_empty_origin_refuse_an_intent_closed_here_after_the_night(self):
        (self.repo / "intents").mkdir()
        (self.repo / "intents/old.md").write_text("# Old\n")
        self.commit_all("file the intent")
        self.gate("true")
        self.answering(ideas=[test_night.IDEA])
        day = self.night_at(-12)
        empty = self.tmp / "empty.git"
        self.git("remote", "set-url", "origin", str(empty))  # refs/remotes/origin/main stays, stale
        self.assertFalse(self.night_now(day, 30)["pushed"])
        (self.repo / "intents/old.closed").write_text("Closed here.\n")
        self.git("add", "intents/old.closed")
        self.git("commit", "-qm", "close the intent here")
        local = self.git("rev-parse", "main")
        pending = self.repo / ".ceo" / "night" / day / "result.json"
        old_record = pending.read_bytes()
        self.git("init", "-q", "--bare", "-b", "main", str(empty))

        drop = self.ceo("drop", "intents/old.md", "--word", "delete")
        self.assertNotEqual(drop.returncode, 0, drop.stdout + drop.stderr)
        self.assertIn("already closed", drop.stderr)
        self.assertEqual(self.git("--git-dir", str(empty), "for-each-ref", "refs/heads/"), "")
        self.assertEqual(self.git("rev-parse", "main"), local)
        self.assertEqual(pending.read_bytes(), old_record)


class TagLock(test_tick.TickCase):  # Drop's helpers only: a subclass would run its tests again
    file, show, make_branch, today = (test_drop.Drop.file, test_drop.Drop.show, test_drop.Drop.make_branch,
                                      test_drop.Drop.today)

    def test_saved_cut_branch_tag_held_by_a_ref_lock_is_made_by_the_next_tick(self):
        slug = "001-a"
        self.file({"intents/old.md": "# Old\n", f"orders/{slug}.md": test_drop.order("A", "Serves: intents/old.md on top")})
        saved = self.make_branch(f"order/{slug}-cut-1", "saved.txt")
        merged = f"order/{slug}-cut-2"
        self.git("branch", merged, "main")
        tag = f"dropped/{self.today()}/{slug}-cut-1"
        with subprocess.Popen(["git", "update-ref", "--stdin"], cwd=self.repo, env=self.env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as batch:
            try:
                batch.stdin.write(f"start\ncreate refs/tags/{tag} {saved}\nprepare\n")
                batch.stdin.flush()
                self.assertEqual(batch.stdout.readline(), "start: ok\n")
                self.assertEqual(batch.stdout.readline(), "prepare: ok\n")
                drop = self.ceo("drop", "intents/old.md", "--word", "delete")
                self.assertEqual(drop.returncode, 0, drop.stdout + drop.stderr)
                self.assertIn(f"tag `{tag}` waits for the next tick", drop.stdout)
                self.assertEqual(self.show("intents/old.closed").decode().split(":")[0],
                                 f"Dropped by the owner on {self.today()}")
                self.idle_tick()  # still locked: nothing written, nothing broken
                self.assertEqual(self.git("tag", "-l", "dropped/*"), "")
            finally:
                _, err = batch.communicate("abort\n", timeout=10)
                self.assertEqual(batch.returncode, 0, err)
        said = self.idle_tick()
        self.assertIn(f"tagged {tag}", said)
        self.assertEqual(self.git("tag", "-l", "dropped/*").splitlines(), [tag], "a merged branch was tagged")
        self.assertEqual(self.git("rev-parse", f"refs/tags/{tag}^{{commit}}"), saved)
        self.assertNotIn("tagged", self.idle_tick(), "a later tick tagged again")

    def test_a_tick_leaves_branches_of_an_order_cut_by_hand_untagged(self):
        self.file({"orders/001-a.md": test_drop.order("A"), "orders/001-a.cut": "dropped by the owner\n"})
        self.make_branch("order/001-a", "saved.txt")
        self.idle_tick()
        self.assertEqual(self.git("tag", "-l", "dropped/*"), "", "a cut no drop made took a drop's tag")


if __name__ == "__main__":
    unittest.main()
