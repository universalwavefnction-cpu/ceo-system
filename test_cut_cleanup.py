"""Fresh cuts reclaim only clean, idle Git worktrees whose current commits remain retained."""
import contextlib
import io
import os
import shlex
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_tick
from ceo import boot, claim, read_json, write_json
from test_ceo import order_text
from test_door import DoorCase
from test_sweep import age


class CutCleanup(DoorCase):
    def finished(self, slug="036-cut", *, pushed=True, cut=True):
        self.commit_order(f"{slug}.md", order_text("test -f built.txt"))
        wt, branch = self.repo / ".ceo" / "wt" / slug, f"order/{slug}"
        self.git("worktree", "add", "-q", "--no-track", "-b", branch, str(wt), "main")
        (wt / "built.txt").write_text(f"Work for {slug}.\n")
        self.git("-C", str(wt), "add", "built.txt")
        self.git("-C", str(wt), "commit", "-qm", "Finish work")
        head = self.git("-C", str(wt), "rev-parse", "HEAD")
        if pushed:
            self.git("push", "-q", "origin", branch)
        self.run_dir(slug).mkdir(parents=True)
        write_json(self.run_dir(slug) / "result.json", dict(
            order=f"orders/{slug}.md", title=f"Finish {slug}", state="done", reason="",
            head=head, worktree=f".ceo/wt/{slug}", started="2026-11-07T12:00:00+00:00",
            ended="2026-11-07T12:01:00+00:00", done_when_exit=0, source=None))
        locks = self.repo / ".ceo" / "locks"
        locks.mkdir(exist_ok=True)
        write_json(locks / f"{slug}.json", dict(order=f"orders/{slug}.md", groups=[], boot=boot()))
        (locks / f"{slug}.run").touch()
        if cut:
            (self.repo / "orders" / f"{slug}.cut").touch()
            self.commit_all("Cut order")
        # The daily sweep must not run, and all scratch is fresh.
        last = self.repo / ".ceo" / "last-sweep"
        last.touch()
        return wt

    def retained(self, slug, wt):
        self.assertTrue((wt / ".git").is_file(), slug)
        self.assertIn(str(wt), self.git("worktree", "list", "--porcelain"))

    def removed(self, slug, wt):
        self.assertFalse(wt.exists(), slug)
        self.assertNotIn(str(wt), self.git("worktree", "list", "--porcelain"))

    def test_fresh_pushed_cut_checkout_goes_without_sweeping_records_or_branches(self):
        slug = "036-cut"
        wt = self.finished(slug)
        record = self.run_dir(slug) / "result.json"
        before = record.read_bytes()
        head = self.git("-C", str(wt), "rev-parse", "HEAD")
        review = self.repo / ".ceo" / "review" / slug
        review.mkdir(parents=True)
        (review / "evidence.txt").write_text("Review evidence\n")
        stamp = (self.repo / ".ceo" / "last-sweep").stat().st_mtime_ns
        self.assertNotIn("started the", self.tick())
        self.removed(slug, wt)
        self.assertEqual(record.read_bytes(), before)
        self.assertTrue((review / "evidence.txt").is_file())
        self.assertEqual(self.git("rev-parse", f"order/{slug}"), head)
        self.assertEqual(self.on_origin(f"refs/heads/order/{slug}"), head)
        self.assertEqual((self.repo / ".ceo" / "last-sweep").stat().st_mtime_ns, stamp)
        self.assertFalse((self.repo / ".ceo" / "swept" / slug).exists())
        events = (self.repo / ".ceo" / "events.jsonl").read_bytes()
        self.tick()  # no checkout left, and no duplicate cut event
        self.assertEqual((self.repo / ".ceo" / "events.jsonl").read_bytes(), events)

    def test_a_current_head_on_main_needs_no_pushed_order_branch(self):
        slug = "037-main"
        wt = self.finished(slug, pushed=False)
        self.git("merge", "-qm", "Keep finished work on main", f"order/{slug}")
        self.git("push", "-q", "origin", "main")
        self.assertFalse(self.on_origin(f"refs/heads/order/{slug}"))
        self.tick()
        self.removed(slug, wt)

    def test_dirty_and_new_unpushed_heads_stay_until_the_current_head_is_saved(self):
        slug = "038-local"
        wt = self.finished(slug)
        recorded = read_json(self.run_dir(slug) / "result.json")["head"]
        notes = wt / "notes.txt"
        notes.write_text("Uncommitted work\n")
        self.git("config", "status.showUntrackedFiles", "no")
        self.tick()
        self.retained(slug, wt)
        self.assertEqual(notes.read_text(), "Uncommitted work\n")
        self.git("-C", str(wt), "add", "notes.txt")
        self.git("-C", str(wt), "commit", "-qm", "Later local work")
        head = self.git("-C", str(wt), "rev-parse", "HEAD")
        self.assertNotEqual(head, recorded)
        self.tick()
        self.retained(slug, wt)
        self.git("push", "-q", "origin", f"order/{slug}:refs/heads/backup")
        self.tick()
        self.retained(slug, wt)  # another remote branch is not this order's saved head
        self.git("push", "-q", "origin", f"order/{slug}")
        self.tick()
        self.removed(slug, wt)

    def test_run_review_and_door_locks_keep_checkout_until_a_later_tick(self):
        for number, kind in enumerate(("run", "review", "door"), 39):
            with self.subTest(kind=kind):
                slug = f"{number:03}-held"
                wt = self.finished(slug)
                name = "door.lock" if kind == "door" else f"{slug}.{kind}"
                lock = claim(self.repo / ".ceo" / "locks" / name)
                self.assertIsNotNone(lock)
                try:
                    self.tick()
                    self.retained(slug, wt)
                finally:
                    os.close(lock)
                self.tick()  # the cut was already announced while its lock was held
                self.removed(slug, wt)

    def test_live_recorded_group_keeps_checkout_even_without_a_held_lock(self):
        slug = "042-group"
        wt = self.finished(slug)
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                                cwd=wt, env=self.env, start_new_session=True)
        meta = self.repo / ".ceo" / "locks" / f"{slug}.json"
        write_json(meta, {**read_json(meta), "groups": [proc.pid]})
        try:
            self.tick()
            self.retained(slug, wt)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
        self.tick()
        self.removed(slug, wt)

    def test_an_active_order_keeps_its_clean_pushed_checkout(self):
        slug = "043-active"
        wt = self.finished(slug, cut=False)
        record = self.run_dir(slug) / "result.json"
        write_json(record, {**read_json(record), "state": "failed", "done_when_exit": 1})
        self.tick()
        self.retained(slug, wt)

    def test_sweep_requires_live_origin_retention_for_checkouts_and_branch_only_work(self):
        for number, (change, checkout) in enumerate(
                ((change, checkout) for change in ("deleted", "rewound", "unreachable")
                 for checkout in (True, False)), 44):
            with self.subTest(change=change, checkout=checkout):
                slug = f"{number:03}-{change}"
                wt = self.finished(slug)
                branch = f"refs/heads/order/{slug}"
                tracking = f"refs/remotes/origin/order/{slug}"
                head, main = self.git("rev-parse", branch), self.git("rev-parse", "main")
                record = self.run_dir(slug) / "result.json"
                before = record.read_bytes()
                if not checkout:
                    self.git("worktree", "remove", str(wt))
                for path in (wt, record.parent, self.repo / "orders" / f"{slug}.cut"):
                    if path.exists():
                        age(path)
                if change == "unreachable":
                    self.git("remote", "set-url", "origin", str(self.tmp / "unavailable.git"))
                else:
                    args = ("-d", branch) if change == "deleted" else (branch, main)
                    self.git("--git-dir", str(self.origin), "update-ref", *args)
                try:
                    self.assertEqual(self.git("rev-parse", tracking), head)
                    refs = self.git("for-each-ref")
                    for args in (("--dry-run",), ()):
                        swept = self.ceo("sweep", *args)
                        self.assertEqual(swept.returncode, 0, swept.stdout + swept.stderr)
                        self.assertNotIn(slug, swept.stdout)
                        self.assertEqual(record.read_bytes(), before)
                        self.assertEqual(wt.exists(), checkout)
                        self.assertEqual(self.git("for-each-ref"), refs)
                        self.assertFalse((self.repo / ".ceo" / "swept" / slug).exists())
                finally:
                    self.git("remote", "set-url", "origin", str(self.origin))
                # A live alternative branch really retains the work, even with stale order refs.
                saved = f"refs/heads/saved/{slug}"
                self.git("push", "-q", "origin", f"{head}:{saved}")
                swept = self.ceo("sweep")
                self.assertEqual(swept.returncode, 0, swept.stdout + swept.stderr)
                self.assertFalse(wt.exists() or record.exists())
                self.assertEqual(self.git("for-each-ref", branch), "")
                self.assertEqual(self.git("rev-parse", "main"), main)
                self.git("fetch", "-q", "--prune", "origin")
                self.assertEqual(self.on_origin(saved), head)

    def test_sweep_keeps_commits_saved_after_retention_or_at_branch_deletion(self):
        for timing in ("tombstone", "delete"):
            with self.subTest(timing=timing):
                slug = f"050-{timing}"
                wt = self.finished(slug)
                ref = f"refs/heads/order/{slug}"
                original = self.git("rev-parse", ref)
                saved = []
                for path in (wt, self.run_dir(slug), self.repo / "orders" / f"{slug}.cut"):
                    age(path)
                real_write, real_git = ceo_tick.write_json, ceo_tick.git

                def save():
                    if timing == "tombstone":
                        (wt / "later.txt").write_text("Work saved during cleanup.\n")
                        self.git("-C", str(wt), "add", "later.txt")
                        self.git("-C", str(wt), "commit", "-qm", "Later work")
                        head = self.git("-C", str(wt), "rev-parse", "HEAD")
                    else:
                        head = self.git("commit-tree", "-m", "Later work", "-p", original, f"{original}^{{tree}}")
                        self.git("update-ref", ref, head, original)
                    self.assertNotEqual(head, original)
                    self.assertEqual(self.git("for-each-ref", "--format=%(refname)", f"--contains={head}"), ref)
                    self.assertNotIn(head, self.git("--git-dir", str(self.origin), "rev-list", "--all").splitlines())
                    saved.append(head)

                def after_write(path, data):
                    real_write(path, data)
                    if timing == "tombstone" and path == self.repo / ".ceo/swept" / slug:
                        save()

                def before_delete(*args, **kwargs):
                    if timing == "delete" and not saved and args[:2] in (("branch", "-D"), ("update-ref", "-d")):
                        if args[2] in (ref, f"order/{slug}"):
                            save()
                    return real_git(*args, **kwargs)

                with patch.dict(os.environ, self.env), patch.object(ceo_tick, "write_json", after_write), \
                        patch.object(ceo_tick, "git", before_delete), contextlib.redirect_stdout(io.StringIO()) as out:
                    ceo_tick.sweep(self.repo)
                self.assertEqual(len(saved), 1, "the concurrent commit was not created")
                self.assertEqual(self.git("for-each-ref", "--format=%(objectname)", ref), saved[0],
                                 "sweep deleted the branch holding concurrent work")
                self.assertNotIn(f"removed the branch order/{slug}", out.getvalue())

    def test_sweep_keeps_a_run_whose_detached_head_moved_and_holds_head_while_its_checkout_goes(self):
        for number, timing in ((52, "tombstone"), (53, "removal")):
            with self.subTest(timing=timing):
                slug = f"{number:03}-{timing}"
                wt = self.finished(slug)
                self.git("-C", str(wt), "checkout", "-q", "--detach")
                for path in (wt, self.run_dir(slug), self.repo / "orders" / f"{slug}.cut"):
                    age(path)
                real_write, real_rmtree = ceo_tick.write_json, shutil.rmtree
                tried = []

                def commit():
                    tried.append(subprocess.run(["git", "-C", str(wt), "commit", "-q", "--allow-empty", "-m", "Later"],
                                                env=self.env, capture_output=True, text=True))

                def after_write(path, data):
                    real_write(path, data)
                    if timing == "tombstone" and path == self.repo / ".ceo/swept" / slug:
                        commit()

                def before_removal(path, *args, **kwargs):
                    if timing == "removal" and not tried and path == wt:
                        commit()
                    return real_rmtree(path, *args, **kwargs)

                with patch.dict(os.environ, self.env), patch.object(ceo_tick, "write_json", after_write), \
                        patch.object(shutil, "rmtree", before_removal), contextlib.redirect_stdout(io.StringIO()) as out:
                    ceo_tick.sweep(self.repo)
                self.assertEqual(len(tried), 1, "the concurrent commit was not tried")
                if timing == "tombstone":
                    self.assertEqual(tried[0].returncode, 0, tried[0].stderr)
                    self.retained(slug, wt)
                    self.assertEqual(self.git("-C", str(wt), "log", "-1", "--format=%s"), "Later")
                    self.assertTrue((self.run_dir(slug) / "result.json").is_file(), "the kept checkout lost its run")
                    self.assertIn(f"not removed: .ceo/wt/{slug}: its HEAD moved", out.getvalue())
                    self.assertFalse(Path(self.git("-C", str(wt), "rev-parse", "--absolute-git-dir"), "HEAD.lock").exists())
                else:
                    self.assertIn("HEAD.lock", tried[0].stderr)  # refused, not saved into a checkout that is going
                    self.assertNotEqual(tried[0].returncode, 0)
                    self.removed(slug, wt)
                    self.assertFalse(self.run_dir(slug).exists())

    def test_sweep_refuses_a_detached_commit_begun_before_its_checkout_went(self):
        slug = "054-in-flight"
        wt = self.finished(slug)
        self.git("-C", str(wt), "checkout", "-q", "--detach")
        for path in (wt, self.run_dir(slug), self.repo / "orders" / f"{slug}.cut"):
            age(path)
        ready, release = self.tmp / "ready", self.tmp / "release"
        hook = self.tmp / "hooks" / "commit-msg"  # holds the commit before it moves HEAD, for 30 s at most
        hook.parent.mkdir()
        hook.write_text(f"#!/bin/sh\n: > {shlex.quote(str(ready))}\nn=0\n"
                        f"while [ ! -f {shlex.quote(str(release))} ] && [ $n -lt 3000 ]; do sleep 0.01; n=$((n+1)); done\n")
        hook.chmod(0o755)
        real_git, real_rmtree = ceo_tick.git, shutil.rmtree
        begun, said = [], []

        def before_removal(path, *args, **kwargs):
            if not begun and path == wt:
                begun.append(subprocess.Popen(
                    ["git", "-c", f"core.hooksPath={hook.parent}", "-C", str(wt), "commit", "-q", "--allow-empty",
                     "-m", "Later"], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
                self.addCleanup(begun[0].communicate, timeout=60)
                deadline = time.monotonic() + 30
                while not ready.exists() and begun[0].poll() is None and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(ready.exists() and begun[0].poll() is None, "the commit did not reach its hook")
            return real_rmtree(path, *args, **kwargs)

        def before_prune(*args, **kwargs):  # the checkout is gone and its lock released; its HEAD reflog is not yet
            if args[:2] == ("worktree", "prune") and begun and not said:
                release.touch()
                said.append(begun[0].communicate(timeout=60)[1])
            return real_git(*args, **kwargs)

        with patch.dict(os.environ, self.env), patch.object(ceo_tick, "git", before_prune), \
                patch.object(shutil, "rmtree", before_removal), contextlib.redirect_stdout(io.StringIO()):
            ceo_tick.sweep(self.repo)
        self.assertEqual(len(said), 1, "the commit was not let go before the prune")
        self.assertNotEqual(begun[0].returncode, 0, "saved into a HEAD reflog that the prune then deleted")
        self.assertIn("HEAD", said[0])
        self.removed(slug, wt)
        self.assertFalse(self.run_dir(slug).exists())

    def test_sweep_keeps_a_branch_checked_out_elsewhere(self):
        slug = "051-held-branch"
        wt = self.finished(slug)
        branch = f"order/{slug}-cut-1"
        other = self.tmp / "other-checkout"
        self.git("worktree", "add", "-q", "-b", branch, str(other), f"order/{slug}")
        head = self.git("-C", str(other), "rev-parse", "HEAD")
        for path in (wt, self.run_dir(slug), self.repo / "orders" / f"{slug}.cut"):
            age(path)
        done = self.ceo("sweep")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.removed(slug, wt)
        self.assertEqual(self.git("for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}"), head)
        self.assertEqual(self.git("-C", str(other), "rev-parse", "HEAD"), head)
        self.assertNotIn(f"removed the branch {branch}", done.stdout)


if __name__ == "__main__":
    unittest.main()
