"""`ceo.py drop` across empty newly available origins, failed fetches with pending nights, and temporary Git ref locks."""
import json
import shlex
import shutil
import subprocess
import unittest
from pathlib import Path

import test_book
import test_cut_stop
import test_night
import test_tick


def git_shim(directory, script):
    directory.mkdir(parents=True, exist_ok=True)
    shim = directory / "git"
    shim.write_text(script)
    shim.chmod(0o755)
    return shim


class DropNightSync(test_night.NightCase):
    def test_drop_on_empty_origin_via_set_url_cuts_orders_and_refused_drop_leaves_origin_empty(self):
        (self.repo / "intents").mkdir()
        (self.repo / "intents/open.md").write_text("# Open\n")
        (self.repo / "intents/done.md").write_text("# Done\n")
        (self.repo / "intents/done.closed").write_text("Closed earlier.\n")
        (self.repo / "orders").mkdir(exist_ok=True)
        (self.repo / "orders/001-a.md").write_text(test_book.order("A", "intents/open.md on top"))
        self.commit_all("file open and closed intents")
        self.git("checkout", "-qb", "order/001-a")
        (self.repo / "wip.txt").write_text("unmerged work\n")
        self.git("add", "wip.txt")
        self.git("commit", "-qm", "wip on 001-a")
        tip = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")

        self.gate("true")
        self.answering(ideas=[test_night.IDEA])
        day = self.night_at(-12)
        empty_origin = self.tmp / "empty-origin.git"
        # set-url leaves stale refs/remotes/origin/main behind while the new origin has no main branch yet.
        self.git("remote", "set-url", "origin", str(empty_origin))
        night = self.night_now(day, 30)
        self.assertTrue(night["filed"])
        self.assertFalse(night["pushed"])
        self.git("init", "-q", "--bare", "-b", "main", str(empty_origin))
        pending = self.repo / ".ceo" / "night" / day / "result.json"

        # A refused drop against the empty origin must not push the pending night or create origin/main.
        refused = self.ceo("drop", "intents/done.md", "--word", "delete")
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("already closed", refused.stderr)
        self.assertEqual(self.git("--git-dir", str(empty_origin), "for-each-ref", "refs/heads/"), "")
        self.assertFalse(json.loads(pending.read_text())["pushed"])

        # A valid drop lets the pending night establish main on the empty origin, then closes and tags.
        drop = self.ceo("drop", "intents/open.md", "--word", "delete")
        self.assertEqual(drop.returncode, 0, drop.stdout + drop.stderr)
        closed = self.git("--git-dir", str(empty_origin), "show", "main:intents/open.closed")
        self.assertIn("Dropped by the owner", closed)
        self.assertIn("1 orders cut, 0 merged before", closed)
        self.assertEqual(self.git("--git-dir", str(empty_origin), "show", "main:orders/001-a.cut"),
                         "dropped by the owner")
        self.git("--git-dir", str(empty_origin), "merge-base", "--is-ancestor", night["recorded"], "main")
        self.assertTrue(json.loads(pending.read_text())["pushed"])
        drop_day = closed.split(" on ", 1)[1].split(":", 1)[0]
        self.assertEqual(self.git("rev-parse", f"refs/tags/dropped/{drop_day}/001-a^{{commit}}"), tip)

    def test_refused_missing_intent_after_failed_fetch_and_persistent_fetch_failure_leave_history_unchanged(self):
        (self.repo / "intents").mkdir()
        (self.repo / "intents/gone.md").write_text("# Gone\n")
        (self.repo / "intents/stale.md").write_text("# Stale\n")
        self.commit_all("file intents")
        self.gate("true")
        self.answering(ideas=[test_night.IDEA])
        day = self.night_at(-12)
        self.git("remote", "set-url", "origin", str(self.tmp / "away.git"))
        self.assertFalse(self.night_now(day, 30)["pushed"])
        self.git("remote", "set-url", "origin", str(self.origin))

        # Remove intents/gone.md on origin while cached origin/main still shows it present.
        other = self.clone_main()
        subprocess.run(["git", "rm", "-q", "intents/gone.md"], cwd=other, env=self.env, check=True)
        for args in (("commit", "-qm", "remove gone intent"), ("push", "-q", "origin", "main")):
            subprocess.run(["git", *args], cwd=other, env=self.env, check=True)
        before = self.main()
        local = self.git("rev-parse", "main")
        self.assertNotEqual(self.git("rev-parse", "origin/main"), before)
        pending = self.repo / ".ceo" / "night" / day / "result.json"
        old_record = pending.read_bytes()

        real_git = shlex.quote(shutil.which("git", path=self.env["PATH"]))
        marker = shlex.quote(str(self.tmp / "first-fetch-failed"))
        once_dir = self.tmp / "fail-once"
        git_shim(once_dir, f"""#!/bin/sh
if [ "$1" = fetch ] && [ ! -e {marker} ]; then
    touch {marker}
    echo 'temporary fetch failure' >&2
    exit 1
fi
exec {real_git} "$@"
""")
        missing = self.ceo("drop", "intents/gone.md", "--word", "delete",
                           env={**self.env, "PATH": f"{once_dir}:{self.env['PATH']}"})
        self.assertEqual(missing.returncode, 2, missing.stdout + missing.stderr)
        self.assertIn("not on main", missing.stderr)
        self.assertEqual(self.main(), before)
        self.assertEqual(self.git("rev-parse", "main"), local)
        self.assertEqual(pending.read_bytes(), old_record)

        # Now close intents/stale.md on origin and fail every fetch: drop must still refuse without pushing the night.
        (other / "intents/stale.closed").write_text("Closed remotely.\n")
        for args in (("add", "intents/stale.closed"), ("commit", "-qm", "close stale intent"),
                     ("push", "-q", "origin", "main")):
            subprocess.run(["git", *args], cwd=other, env=self.env, check=True)
        before_all = self.main()
        always_dir = self.tmp / "fail-always"
        git_shim(always_dir, f"""#!/bin/sh
if [ "$1" = fetch ]; then
    echo 'persistent fetch failure' >&2
    exit 1
fi
exec {real_git} "$@"
""")
        failed = self.ceo("drop", "intents/stale.md", "--word", "delete",
                          env={**self.env, "PATH": f"{always_dir}:{self.env['PATH']}"})
        self.assertEqual(failed.returncode, 2, failed.stdout + failed.stderr)
        self.assertIn("is not saved", failed.stderr)
        self.assertEqual(self.main(), before_all)
        self.assertEqual(self.git("rev-parse", "main"), local)
        self.assertEqual(pending.read_bytes(), old_record)


class DropTagLockRetry(test_tick.TickCase):
    def setUp(self):
        super().setUp()
        self.home = Path(self.env["CEO_HOME"])
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / "machine.toml").write_text("memory_budget_gb = 1\n")

    def start_waiting(self, slug, *, order_path):
        return test_cut_stop.CutStop.start_waiting(self, slug, order_path=order_path)

    def hold_ref_lock(self, ref, target):
        batch = subprocess.Popen(["git", "update-ref", "--stdin"], cwd=self.repo, env=self.env,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        batch.stdin.write(f"start\ncreate {ref} {target}\nprepare\n")
        batch.stdin.flush()
        self.assertEqual(batch.stdout.readline(), "start: ok\n")
        self.assertEqual(batch.stdout.readline(), "prepare: ok\n")
        return batch

    def test_parent_ref_lock_and_second_saved_branch_lock_retry_tags_without_duplicate_cuts(self):
        # Part 1: a temporary lock on the parent ref refs/tags/dropped/<day> blocks the cut tag until released.
        slug1, path1 = "001-a", "orders/001-a.md"
        test_book.Book.file(self, {"intents/old.md": "# Old\n", path1: test_book.order("A", "intents/old.md on top")})
        run1, _ = self.start_waiting(slug1, order_path=path1)
        (self.repo / ".ceo" / "wt" / slug1 / "partial.txt").write_text("first work\n")
        drop1 = self.ceo("drop", "intents/old.md", "--word", "delete")
        self.assertEqual(drop1.returncode, 0, drop1.stdout + drop1.stderr)
        day = self.git("show", "main:intents/old.closed").split(" on ", 1)[1].split(":", 1)[0]
        main = self.git("rev-parse", "main")

        batch = self.hold_ref_lock(f"refs/tags/dropped/{day}", main)
        try:
            self.idle_tick()
            self.assertEqual(run1.wait(timeout=30), 2)
            self.idle_tick()
        finally:
            _, err = batch.communicate("abort\n", timeout=10)
            self.assertEqual(batch.returncode, 0, err)
        self.idle_tick()

        tip1 = self.git("rev-parse", f"order/{slug1}-cut-1")
        self.assertEqual(self.git("show", f"order/{slug1}-cut-1:partial.txt"), "first work")
        self.assertEqual(self.git("for-each-ref", "--format=%(refname:short)", f"refs/heads/order/{slug1}-cut-*").splitlines(),
                         [f"order/{slug1}-cut-1"])
        self.assertIn(f"dropped/{day}/{slug1}-cut-1", self.git("tag", "--points-at", tip1).splitlines())

        # Part 2: two saved lines (detached HEAD + branch tip); a lock on the second tag leaves it pending until released.
        slug2, path2 = "002-b", "orders/002-b.md"
        test_book.Book.file(self, {"intents/second.md": "# Second\n", path2: test_book.order("B", "intents/second.md on top")})
        run2, _ = self.start_waiting(slug2, order_path=path2)
        wt2 = self.repo / ".ceo" / "wt" / slug2
        (wt2 / "branch.txt").write_text("branch work\n")
        for args in (("add", "branch.txt"), ("commit", "-qm", "branch commit"), ("checkout", "-q", "--detach", "HEAD~1")):
            subprocess.run(["git", *args], cwd=wt2, env=self.env, check=True)
        branch_tip = self.git("rev-parse", f"order/{slug2}")
        (wt2 / "detached.txt").write_text("detached work\n")

        drop2 = self.ceo("drop", "intents/second.md", "--word", "delete")
        self.assertEqual(drop2.returncode, 0, drop2.stdout + drop2.stderr)
        day2 = self.git("show", "main:intents/second.closed").split(" on ", 1)[1].split(":", 1)[0]
        self.assertEqual(self.git("rev-parse", f"refs/tags/dropped/{day2}/{slug2}^{{commit}}"), branch_tip)

        batch2 = self.hold_ref_lock(f"refs/tags/dropped/{day2}/{slug2}-cut-2", main)
        try:
            self.idle_tick()
            self.assertEqual(run2.wait(timeout=30), 2)
            self.idle_tick()
        finally:
            _, err = batch2.communicate("abort\n", timeout=10)
            self.assertEqual(batch2.returncode, 0, err)
        self.idle_tick()

        cuts2 = sorted(self.git("for-each-ref", "--format=%(refname:short)", f"refs/heads/order/{slug2}-cut-*").splitlines())
        self.assertEqual(cuts2, [f"order/{slug2}-cut-1", f"order/{slug2}-cut-2"])
        for name in cuts2:
            tip = self.git("rev-parse", name)
            self.assertIn(f"dropped/{day2}/{name[6:]}", self.git("tag", "--points-at", tip).splitlines())
        self.assertEqual(self.git("rev-parse", f"refs/tags/dropped/{day2}/{slug2}^{{commit}}"), branch_tip)


if __name__ == "__main__":
    unittest.main()
