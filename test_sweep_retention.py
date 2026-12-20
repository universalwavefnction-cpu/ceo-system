"""Cut-run cleanup retains unpublished worktree heads and branch tips; below the disk floor only
finished, clean, saved and idle checkouts go early."""
import contextlib
import io
import json
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_orders
from ceo import claim, read_json
from test_sweep import SweepCase, age, du
from test_tick import TickCase


class ActiveDiskUsage(TickCase):
    def check_folder(self, kind, directory):
        slug = f"120-active-{kind}"
        self.commit_order(slug + ".md")
        run = self.run_dir(slug)
        run.mkdir(parents=True)
        record = dict(order=f"orders/{slug}.md", title="Active work", started=ceo.now())
        if kind == "review":
            ceo.write_json(run / "result.json", dict(record, state="done", head=self.git("rev-parse", "HEAD")))
        lock = claim(self.repo / ".ceo" / "locks" / f"{slug}.{kind}")
        self.assertIsNotNone(lock)
        self.addCleanup(os.close, lock)
        ceo.sign(lock)
        if kind == "run":
            ceo.write_json(self.repo / ".ceo" / "locks" / f"{slug}.json", record)
        folder = self.repo / ".ceo" / directory / slug
        folder.mkdir(parents=True)
        stale = folder.with_name("119-inactive")
        stale.mkdir()
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "payload").write_bytes(os.urandom(8 * 1024**2))
        (folder / "link").symlink_to(outside, target_is_directory=True)
        status, config = self.repo / "STATUS.md", self.repo / "ceo.toml"
        original = config.read_text()
        self.idle_tick()
        self.assertNotIn(str(folder.relative_to(self.repo)), status.read_text())
        floor = int(shutil.disk_usage(self.repo).free / 1e9) + 1000
        config.write_text(original.replace("disk_floor_gb = 0", f"disk_floor_gb = {floor}"))
        for size in (8, 24):
            (folder / "payload").write_bytes(os.urandom(size * 1024**2))
            expected = f"`{folder.relative_to(self.repo)}`, {du(folder) / 1e9:.2f} GB"
            self.idle_tick()
            page = status.read_text()
            self.assertIn(expected, page)
            self.assertNotIn(str(stale.relative_to(self.repo)), page)
            self.assertTrue(ceo.held(self.repo / ".ceo" / "locks" / f"{slug}.{kind}"))
        config.write_text(original)
        self.idle_tick()
        self.assertNotIn(str(folder.relative_to(self.repo)), status.read_text())
        self.assertTrue((folder / "payload").is_file())

    def test_low_disk_reports_the_active_review_size_and_refreshes_after_growth(self):
        self.check_folder("review", "review")

    def test_low_disk_reports_the_active_worker_checkout_and_clears_after_recovery(self):
        self.check_folder("run", "wt")


class ClosedRetention(TickCase):
    def test_stall_watch_keeps_finished_runs_when_swept_between_record_reads(self):
        cases = (("closed", "receipt"), ("closed", "result"), ("merged", "receipt"), ("merged", "result"))
        for number, (kind, read_at) in enumerate(cases, 1):
            with self.subTest(kind=kind, read_at=read_at):
                slug = f"{number:03}-{kind}-{read_at}"
                order = f"orders/{slug}.md"
                self.commit_order(slug + ".md")
                folder = self.run_dir(slug)
                folder.mkdir(parents=True)
                result = folder / "result.json"
                found = dict(order=order, state="failed", moved="dropped on its CEO's word")
                kept = {"merged": None, "failed": True}  # its .cut beside it: the sweep settles it as any cut run
                if kind == "merged":
                    found = dict(order=order, state="done", merged=self.git("rev-parse", "HEAD"), cleared="earlier")
                    kept = {"merged": found["merged"]}
                else:
                    self.commit_order(slug + ".cut", "dropped on its CEO's word.\n")
                    age(self.repo / f"{order[:-3]}.cut")
                ceo.write_json(result, found)
                ready = self.repo / ".ceo/ready" / f"{slug}.json"
                ready.parent.mkdir(exist_ok=True)
                since = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
                ceo.write_json(ready, dict(since=since, reason=""))
                age(folder)
                age(ready)
                receipt = self.repo / ".ceo/swept" / slug
                read, interleaved = ceo_orders.read_json, False

                def sweep_after_read(path, *args):
                    nonlocal interleaved
                    value = read(path, *args)
                    if path == (receipt if read_at == "receipt" else result) and not interleaved:
                        interleaved = True
                        self.assertTrue(result.is_file() and ready.is_file())
                        other = self.ceo("sweep")
                        self.assertEqual(other.returncode, 0, other.stderr)
                        self.assertFalse(result.exists() or ready.exists(), other.stdout)
                        self.assertEqual(read(receipt), kept)
                    return value

                with patch.dict(os.environ, self.env), patch.object(ceo_orders, "read_json", sweep_after_read):
                    rows = ceo.watch_stalls(self.repo)
                self.assertTrue(interleaved, "the sweep did not run between the snapshot's reads")
                self.assertIsNotNone(rows[slug]["ready"], "readiness was not captured before the sweep")
                self.assertFalse((self.repo / ".ceo/stalls" / f"{slug}.json").exists(), "cleanup caused a false stall")
                self.assertTrue(rows[slug]["inactive"])
                for source in (None, "main"):
                    family = ceo.order_families(ceo.order_snapshot(self.repo, source))[order]
                    self.assertTrue(family["finished"])
                    self.assertEqual(family["complete"], kind == "merged")

    def test_overlapping_sweeps_keep_the_closure_and_merge_that_allowed_cleanup(self):
        for number, kind in enumerate(("closed", "merged"), 1):
            with self.subTest(kind=kind):
                slug = f"{number:03}-{kind}"
                order = f"orders/{slug}.md"
                self.commit_order(slug + ".md")
                folder = self.run_dir(slug)
                folder.mkdir(parents=True)
                result = dict(order=order, state="failed", moved="dropped on its CEO's word")
                receipt = {"merged": None, "failed": True}  # its .cut beside it: the sweep settles it as any cut run
                if kind == "merged":
                    result = dict(order=order, state="done", merged=self.git("rev-parse", "HEAD"), cleared="earlier")
                    receipt = {"merged": result["merged"]}
                else:
                    self.commit_order(slug + ".cut", "dropped on its CEO's word.\n")
                    age(self.repo / f"{order[:-3]}.cut")
                ceo.write_json(folder / "result.json", result)
                age(folder)
                swept = self.repo / ".ceo/swept"
                mkdir, interleaved = Path.mkdir, False

                def finish_other_sweep(path, *args, **kwargs):
                    nonlocal interleaved
                    if path == swept and not interleaved:
                        interleaved = True
                        other = self.ceo("sweep")
                        self.assertEqual(other.returncode, 0, other.stderr)
                        self.assertFalse(folder.exists(), other.stdout)
                        self.assertEqual(read_json(swept / slug), receipt)
                    return mkdir(path, *args, **kwargs)

                with patch.dict(os.environ, self.env), patch.object(Path, "mkdir", finish_other_sweep):
                    with contextlib.redirect_stdout(io.StringIO()):
                        ceo.sweep(self.repo)
                self.assertTrue(interleaved, "the second sweep did not run")
                self.assertEqual(read_json(swept / slug), receipt)
                for source in (None, "main"):
                    family = ceo.order_families(ceo.order_snapshot(self.repo, source))[order]
                    self.assertTrue(family["finished"])
                    self.assertEqual(family["complete"], kind == "merged")

    def test_sweeping_keeps_closure_without_completing_dependencies_or_closing_a_new_round(self):
        slug = "001-bug-1-reproduce"
        order, dependent = f"orders/{slug}.md", "orders/002-dependent.md"
        self.commit_order(slug + ".md")
        self.commit_order("002-dependent.md")
        (self.repo / "plans").mkdir()
        (self.repo / "plans/steps.md").write_text(f"# Steps\n- {order}\n- {dependent} after 001\n")
        self.git("add", "plans")
        self.git("commit", "-qm", "dependent plan")
        folder = self.run_dir(slug)
        folder.mkdir(parents=True)
        closed = "dropped on its CEO's word"
        self.commit_order(slug + ".cut", closed + ".\n")  # as the bug door cuts it
        ceo.write_json(folder / "result.json", dict(order=order, state="failed", moved=closed))
        age(folder)
        age(self.repo / f"{order[:-3]}.cut")
        done = self.ceo("sweep")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(folder.exists())
        self.assertEqual(read_json(self.repo / ".ceo/swept" / slug), {"merged": None, "failed": True})
        for source in (None, "main"):
            with self.subTest(source=source):
                snapshot = ceo.plan_snapshot(self.repo, source)
                families = ceo.order_families(snapshot["orders"])
                self.assertTrue(families[order]["finished"])
                self.assertFalse(families[order]["complete"], "a dropped reproduction did not satisfy its dependency")
                self.assertEqual(ceo.decide_plans(snapshot)["start"], [])
                live = {Path(row["latest"]).stem for row in families.values() if not row["finished"]
                        and snapshot["orders"][row["latest"]]["started"]}
                ceo.readiness(self.repo, {}, live)
                self.assertFalse((self.repo / ".ceo/ready" / f"{slug}.json").exists())
                self.assertTrue(ceo.stall_snapshot(self.repo)[slug]["inactive"])
        latest = "orders/001-round-2.md"
        self.commit_order("001-round-2.md", f"ROUND: 2\nREPLACES: {order}\n" + (self.repo / order).read_text())
        snapshot = ceo.plan_snapshot(self.repo)
        self.assertFalse(ceo.order_families(snapshot["orders"])[order]["finished"])
        self.assertEqual(ceo.decide_plans(snapshot)["start"], [latest])


class CutRetention(SweepCase):
    def test_a_cut_order_keeps_a_commit_no_main_or_origin_ref_holds_until_it_is_pushed(self):
        wt = self.repo / ".ceo" / "wt"
        for name in ("088-later", "089-branch"):
            self.run_done(name)
            (self.repo / "orders" / f"{name}.cut").touch()
        self.commit_all("cut")
        self.git("-C", str(wt / "088-later"), "commit", "-qm", "later", "--allow-empty")  # a clean checkout, ahead of origin
        tip = self.git("commit-tree", "-m", "kept", "-p", "order/089-branch", "order/089-branch^{tree}")
        self.git("branch", "order/089-branch-cut-1", tip)  # a branch no checkout holds, ahead of origin
        mine = [self.run_dir(name) for name in ("088-later", "089-branch")]
        for path in [*mine, wt / "088-later", wt / "089-branch", *(self.repo / "orders").glob("*.cut")]:
            age(path)
        self.assertNotIn("removed", self.sweep())
        self.assertEqual([path for path in mine if not path.is_dir()], [])
        self.assertEqual(self.branches("order/08[89]-*"), ["order/088-later", "order/089-branch", "order/089-branch-cut-1"])
        self.assertTrue((wt / "088-later").is_dir() and (wt / "089-branch").is_dir())
        for branch in ("order/088-later", "order/089-branch-cut-1"):
            self.git("push", "-q", "origin", branch)
        out = self.sweep()
        self.assertIn("removed .ceo/wt/088-later", out)
        self.assertIn("removed the branch order/089-branch-cut-1", out)
        self.assertEqual([path for path in mine if path.exists()], [])
        self.assertEqual(self.branches("order/08[89]-*"), [])
        self.assertEqual(self.on_origin("refs/heads/order/089-branch-cut-1"), tip)


class DiskPressure(SweepCase):
    def merged(self, name):
        """A done run the owner merged into main and pushed with its branch, the door's record of it written,
        its clean checkout left; the checkout's path."""
        self.run_done(name)
        self.git("merge", "-q", "--no-ff", "-m", f"merge {name}", f"order/{name}")
        self.git("push", "-q", "origin", "main", f"order/{name}")
        path = self.run_dir(name) / "result.json"
        path.write_text(json.dumps({**read_json(path), "merged": self.git("rev-parse", "HEAD"),
                                    "cleared": "2026-11-12T00:00:00+00:00"}))
        return self.repo / ".ceo" / "wt" / name

    def squeeze(self):
        """A disk floor above all the disk there is."""
        floor = int(shutil.disk_usage(self.repo).free / 1e9) + 1000
        (self.repo / "ceo.toml").write_text(f'disk_floor_gb = {floor}\nram_floor_gb = 0\nrecheck_wait = 0\n'
                                            'night = ""\ncleaner = ""\n')

    def test_below_the_disk_floor_the_tick_frees_a_young_merged_checkout_and_nothing_else(self):
        wt, record = self.merged("120-young"), self.run_dir("120-young")
        scratch = self.repo / ".ceo" / "interrupted" / "121-x-20261112T000000000000Z"
        scratch.mkdir(parents=True)
        (scratch / "record.json").write_text("{}\n")
        self.assertNotIn("removed", self.idle_tick())  # above the floor a young checkout waits two days
        self.squeeze()
        self.assertIn("ceo: removed .ceo/wt/120-young, ", self.idle_tick())  # the daily sweep has run: still at once
        self.assertFalse(wt.exists())
        self.assertNotIn(str(wt), self.git("worktree", "list", "--porcelain"))
        self.assertTrue((record / "result.json").is_file() and scratch.is_dir(), "more than the checkout went")
        self.assertEqual(self.branches("order/120-*"), ["order/120-young"])
        self.assertFalse((self.repo / ".ceo" / "swept" / "120-young").exists(), "its slug was closed early")
        age(self.repo / ".ceo")
        out = self.sweep()  # the ordinary sweep still ends what the checkout's going left
        self.assertIn("ceo: removed .ceo/runs/120-young, ", out)
        self.assertIn("ceo: removed .ceo/interrupted/121-x-20261112T000000000000Z, ", out)
        self.assertEqual(self.branches("order/120-*"), [])

    def test_below_the_disk_floor_a_checkout_with_changes_unsaved_work_a_hold_or_an_unpulled_merge_stays(self):
        names = ("130-clean", "131-dirty", "132-unsaved", "133-live", "134-attention", "135-behind")
        trees = {name: self.merged(name) for name in names}
        (trees["131-dirty"] / "notes.txt").write_text("uncommitted\n")
        self.git("-C", str(trees["132-unsaved"]), "commit", "-qm", "later", "--allow-empty")  # on no main or origin ref
        record = self.run_dir("134-attention") / "result.json"
        record.write_text(json.dumps({**read_json(record), "attention": "the owner must look"}))  # no line shown yet
        self.git("reset", "-q", "--hard", "HEAD~1")  # 135's merge is on origin, not yet in the owner's main
        lock = claim(self.repo / ".ceo" / "locks" / "133-live.run")
        try:
            with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()) as out:
                ceo.sweep(self.repo, tight=True)
        finally:
            os.close(lock)
        self.assertIn("ceo: removed .ceo/wt/130-clean, ", out.getvalue())
        self.assertEqual([name for name, wt in trees.items() if not wt.exists()], ["130-clean"])

    def test_below_the_disk_floor_sweep_frees_a_freshly_cut_checkout_while_keeping_records_and_guards(self):
        names = ("140-cut-fresh", "141-cut-dirty", "142-cut-unsaved", "143-cut-live")
        for name in names:
            self.run_done(name)
            (self.repo / "orders" / f"{name}.cut").touch()
        self.commit_all("cut orders")
        trees = {name: self.repo / ".ceo" / "wt" / name for name in names}
        note = trees["141-cut-dirty"] / "notes.txt"
        note.write_text("uncommitted\n")
        self.git("-C", str(trees["142-cut-unsaved"]), "commit", "-qm", "later", "--allow-empty")
        record = self.run_dir("140-cut-fresh") / "result.json"
        before = record.read_bytes()
        self.assertNotIn("removed", self.sweep())  # above the floor every young cut checkout stays
        self.assertTrue(all((wt / ".git").is_file() for wt in trees.values()))
        self.squeeze()
        lock = claim(self.repo / ".ceo" / "locks" / "143-cut-live.run")
        self.assertIsNotNone(lock)
        try:
            dry = self.sweep("--dry-run")
            self.assertIn("ceo: would remove .ceo/wt/140-cut-fresh, ", dry)
            self.assertTrue((trees["140-cut-fresh"] / ".git").is_file(), "dry-run removed the checkout")
            out = self.sweep()
        finally:
            os.close(lock)
        self.assertIn("ceo: removed .ceo/wt/140-cut-fresh, ", out)
        self.assertEqual([name for name, wt in trees.items() if not wt.exists()], ["140-cut-fresh"])
        self.assertNotIn(str(trees["140-cut-fresh"]), self.git("worktree", "list", "--porcelain"))
        self.assertEqual(note.read_text(), "uncommitted\n")
        self.assertEqual(record.read_bytes(), before, "fresh cut records went early")
        self.assertEqual(self.branches("order/140-*"), ["order/140-cut-fresh"])
        self.assertFalse((self.repo / ".ceo" / "swept" / "140-cut-fresh").exists(), "fresh cut was closed early")
        age(self.run_dir("140-cut-fresh"))
        self.sweep()  # cut file is still fresh, so records and branch wait out their two days
        self.assertEqual(record.read_bytes(), before)
        self.assertEqual(self.branches("order/140-*"), ["order/140-cut-fresh"])
        self.assertFalse((self.repo / ".ceo" / "swept" / "140-cut-fresh").exists())
        age(self.repo / "orders" / "140-cut-fresh.cut")
        out = self.sweep()
        self.assertIn("ceo: removed .ceo/runs/140-cut-fresh, ", out)
        self.assertEqual(self.branches("order/140-*"), [])
        self.assertEqual(read_json(self.repo / ".ceo" / "swept" / "140-cut-fresh"), {"merged": None, "failed": True})

    def test_a_floor_that_is_no_number_or_a_ceo_toml_that_cannot_be_read_is_no_pressure(self):
        above = int(shutil.disk_usage(self.repo).free / 1e9) + 1000
        with patch.dict(os.environ, self.env):
            for text, tight in ((f"disk_floor_gb = {above}\n", True), ("disk_floor_gb = 0\n", False),
                                ('disk_floor_gb = "a lot"\n', False), ("not toml at all\n", False)):
                (self.repo / "ceo.toml").write_text(text)
                self.assertIs(ceo.low_disk(self.repo), tight, text)
