"""A failed try nothing more can come of, its order's family finished, leaves the desk: the real tick's daily sweep takes
it whole two days after its order settled, as it takes finished work, and leaves a tombstone that says it failed; the
night still counts such a night order's findings as open. Real git with a local bare origin, the real board;
no model answers (a recorded login outage)."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_orders
import ceo_tick

KERNEL = Path(__file__).resolve().parent
FENCE = chr(96) * 3


def age(path, days=3):
    """Make path and everything in it look untouched for days."""
    when = time.time() - days * 86400
    for here, dirs, files in os.walk(path):
        for name in dirs + files:
            os.utime(os.path.join(here, name), (when, when), follow_symlinks=False)
    os.utime(path, (when, when), follow_symlinks=False)


class Settled(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.tmp)])
        self.repo, self.origin, agent = self.tmp / "repo", self.tmp / "origin.git", self.tmp / "agent"
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        env.update(CEO_HOME=str(self.tmp / "home"), CLAUDE_CONFIG_DIR=str(self.tmp / "claude"), GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
                   GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid", PYTHONDONTWRITEBYTECODE="1")
        agent.mkdir()
        for name, body in (("claude", "import sys\nsys.stdin.read()\nprint('{\"type\": \"result\", \"result\": \"ok\"}')\n"),
                           ("claude-auto", "import os, sys\nos.execv(os.path.join(os.path.dirname(sys.argv[0]), 'claude'), sys.argv)\n")):
            (agent / name).write_text(f"#!{sys.executable}\n{body}")  # no real model answers any probe here
            (agent / name).chmod(0o755)
        env["PATH"] = f"{agent}{os.pathsep}{env['PATH']}"
        self.env = env
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], env=env, check=True)
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", str(self.origin))
        self.write(self.repo / ".gitignore", ".ceo/\n")
        self.write(self.repo / "ceo.toml", 'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nrecheck_wait = 0\nnight = ""\ncleaner = ""\n')
        self.commit("start")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data))

    def ceo(self, *args):
        done = subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), *args], cwd=self.repo, env=self.env,
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, f"ceo.py {args[0]}: {done.stderr[-2000:]}")
        return done.stdout

    def tick(self):
        """The real tick, in a login outage it records itself so no model work starts, its daily sweep due."""
        self.write(self.repo / ".ceo" / "login.json", {"*": [time.time(), "a scratch login outage"]})
        (self.repo / ".ceo" / "last-sweep").unlink(missing_ok=True)
        return self.ceo("tick")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        self.git("push", "-q", "origin", "main")

    def order(self, name, head=""):
        self.write(self.repo / "orders" / f"{name}.md", f"# Order {name}{head}\n\n## Goal\nBuild it.\n\n## Done when\n"
                   f"{FENCE}bash\ntest -f {name}.txt\n{FENCE}\n\n## Not asked\nMore.\n")
        self.commit(f"file {name}")

    def tried(self, name, head="", pushed=True, verdict="fails"):
        """A built run, as the kernel records it, and a review of its head: two findings that count, or none."""
        self.order(name, head)
        wt = self.repo / ".ceo" / "wt" / name
        self.git("worktree", "add", "-q", "--no-track", "-b", f"order/{name}", str(wt), "main")
        self.write(wt / f"{name}.txt", name + "\n")
        self.git("add", f"{name}.txt", cwd=wt)
        self.git("commit", "-qm", f"build {name}", cwd=wt)
        built = self.git("rev-parse", "HEAD", cwd=wt)
        if pushed:
            self.git("push", "-q", "origin", f"order/{name}")
        runs = self.repo / ".ceo" / "runs" / name
        self.write(runs / "result.json", dict(
            order=f"orders/{name}.md", title=f"Order {name}", state="done", reason="", head=built, worktree=f".ceo/wt/{name}",
            started="2026-10-20T12:00:00+00:00", ended="2026-10-20T12:01:00+00:00", done_when_exit=0, source=None))
        found = [dict(claim=f"{name} is missing", command=f"test -f {name}.txt", counts=True)] * 2
        self.write(runs / "review.json", dict(verdict=verdict, commit=built, ended="2026-10-20T12:02:00+00:00",
                                              findings=[] if verdict == "survives" else found))

    def round_two(self, first, name, cut=False):
        """Its next round: cut before it ran, or built, merged into main, pushed and cleared, as the door leaves it."""
        head = f"\n\nROUND: 2\nREPLACES: orders/{first}.md"
        if cut:
            self.order(name, head)
            self.write(self.repo / "orders" / f"{name}.cut", "cut\n")
            return self.commit(f"cut {name}")
        self.tried(name, head, verdict="survives")
        self.git("merge", "-q", "--no-ff", "-m", f"merge {name}", f"order/{name}")
        self.git("push", "-q", "origin", "main")
        self.git("worktree", "remove", str(self.repo / ".ceo" / "wt" / name))
        record = self.repo / ".ceo" / "runs" / name / "result.json"
        self.write(record, {**json.loads(record.read_text()), "merged": self.git("rev-parse", "HEAD"),
                            "cleared": "2026-10-20T12:03:00+00:00"})

    def counts(self):
        """Every number the board shows, and the desk's rows by state."""
        board = json.loads(self.ceo("board", "--name", "scratch", "--host", "here"))
        rows = board["status"]["rows"]
        return dict(plans=[{key: one[key] for key in ("plan", "orders", "landed", "cut", "building")}
                           for one in board["wave"]["every"]],
                    on_top=board["on_top"],
                    maps=[[(row["number"], row["state"]) for row in stage["orders"]]
                          for one in board["maps"] for stage in one["stages"]],
                    **{key: sorted(row["slug"] for row in rows if row["state"] == state) for key, state in (
                        ("running", "in progress"), ("waiting", "waiting"), ("held", "needs attention"))})

    def kept_whole(self, name):
        runs, wt = self.repo / ".ceo" / "runs" / name, self.repo / ".ceo" / "wt" / name
        self.assertTrue((runs / "review.json").is_file() and (wt / ".git").is_file(), f"{name} was cut into")
        self.assertTrue(self.git("branch", "--list", f"order/{name}"), f"{name} lost its branch")
        self.assertFalse((self.repo / ".ceo" / "swept" / name).exists(), f"{name} was closed")

    def test_a_failed_try_nothing_more_can_come_of_goes_whole_two_days_on_and_no_count_moves(self):
        self.tried("001-landed")  # its order landed in its next round
        self.round_two("001-landed", "001-landed-round-2")
        self.tried("002-open")  # the latest word on an order that has not landed and was not cut
        self.tried("003-later-cut")  # its next round was cut
        self.round_two("003-later-cut", "003-later-cut-round-2", cut=True)
        self.tried("004-cut")  # its own order was cut
        self.write(self.repo / "orders" / "004-cut.cut", "cut\n")
        self.commit("cut 004")
        self.tried("005-unsaved", pushed=False)  # its commit is on neither main nor origin
        self.round_two("005-unsaved", "005-unsaved-round-2")
        names = ("001-landed", "002-open", "003-later-cut", "004-cut", "005-unsaved")
        self.write(self.repo / "plans" / "tries.md", "# Tries\n\n" + "".join(f"- orders/{name}.md\n" for name in names))
        self.write(self.repo / "intents" / "live.md", "# Live\n\n## Map\n### Tries\n- plans/tries.md\n")
        self.commit("plan and intent")
        before = self.counts()
        self.assertEqual(before["held"], ["001-landed", "002-open", "003-later-cut", "005-unsaved"])
        self.assertEqual(before["plans"][0]["landed"], 2)
        runs, gone = self.repo / ".ceo" / "runs", ("001-landed", "003-later-cut", "004-cut")
        self.tick()
        for name in gone:
            self.assertTrue((runs / name / "review.json").is_file(), f"{name}'s records went before two days")
        age(self.repo / ".ceo")
        for cut in (self.repo / "orders").glob("*.cut"):
            age(cut)
        said = self.tick()
        after = self.counts()
        for name in gone:
            self.assertFalse((runs / name).exists(), f"{name}: {said}")
            self.assertFalse((self.repo / ".ceo" / "wt" / name).exists() or self.git("branch", "--list", f"order/{name}"), said)
            self.assertIsNone(json.loads((self.repo / ".ceo" / "swept" / name).read_text()).get("merged"))
            self.assertTrue(self.git("rev-parse", "-q", "--verify", f"refs/heads/order/{name}", cwd=self.origin))
        self.assertEqual({name: ceo.read_json(self.repo / ".ceo" / "swept" / name) for name in ("001-landed", "003-later-cut")},
                         dict.fromkeys(("001-landed", "003-later-cut"), {"merged": None, "failed": True}))
        for name in ("002-open", "005-unsaved"):
            self.kept_whole(name)
        self.assertEqual(after["held"], ["002-open", "005-unsaved"])
        self.assertEqual({k: v for k, v in after.items() if k != "held"}, {k: v for k, v in before.items() if k != "held"})

    def test_a_failed_try_goes_two_days_after_its_order_settled_not_after_its_own_records(self):
        self.tried("001-late")
        age(self.repo / ".ceo")  # its own records are old; its order lands in a later round only now
        self.round_two("001-late", "001-late-round-2")
        self.tick()
        self.kept_whole("001-late")
        age(self.repo / ".ceo")
        self.tick()
        self.assertFalse((self.repo / ".ceo" / "runs" / "001-late").exists())

    def test_settled_tries_go_with_stale_reviews_missing_results_or_no_checkout(self):
        cases = (("010-review", "review", True), ("011-run", "run", True),
                 ("012-reviewed", "reviewed", True), ("013-no-checkout", "review", False),
                 ("014-no-result-or-checkout", "run", False))
        for name, state, checkout in cases:
            with self.subTest(state=state, checkout=checkout):
                self.tried(name, verdict="survives")
                run = self.repo / ".ceo" / "runs" / name
                result = ceo.read_json(run / "result.json")
                self.write(self.repo / ".ceo" / "locks" / f"{name}.json", dict(
                    order=result["order"], title=result["title"], boot=ceo.boot(), groups=[]))
                if state != "reviewed":
                    (run / "review.json").unlink()
                if state == "run":
                    (run / "result.json").unlink()
                    self.write(run / "worker.log", "stopped before recording a result\n")
                self.round_two(name, f"{name}-round-2", cut=state != "reviewed")
                wt = self.repo / ".ceo" / "wt" / name
                if not checkout:
                    self.git("worktree", "remove", str(wt))
                age(self.repo / ".ceo", days=4)
                for cut in (self.repo / "orders").glob("*.cut"):
                    age(cut, days=4)
                dry = self.ceo("sweep", "--dry-run")
                self.assertTrue(run.is_dir())
                self.assertEqual(wt.exists(), checkout)
                self.assertIn(f"would remove .ceo/runs/{name},", dry)
                said = self.ceo("sweep")
                self.assertFalse(run.exists() or wt.exists(), said)
                self.assertFalse(self.git("branch", "--list", f"order/{name}"))
                self.assertEqual(ceo.read_json(self.repo / ".ceo" / "swept" / name), {"merged": None, "failed": True})
                self.assertEqual(self.git("rev-parse", f"refs/heads/order/{name}", cwd=self.origin), result["head"])
                rows = json.loads(self.ceo("status", "--json"))["rows"]
                self.assertNotIn(name, [row["slug"] for row in rows])

    def test_a_legacy_zero_spin_lock_sweeps_a_settled_interrupted_try(self):
        self.legacy_spins(0)

    def test_a_legacy_spin_count_keeps_dirty_checkouts_then_sweeps(self):
        self.legacy_spins(2)

    def test_a_legacy_spin_list_keeps_dirty_checkouts_then_sweeps(self):
        self.legacy_spins([{}, {}])

    def test_a_settled_legacy_spin_pick_goes_with_its_published_spins(self):
        name = "016-legacy-pick"
        order, preview = f"orders/{name}.md", "preview.html"
        self.order(name, "\n\n## Spins\n- First\n- Second\n\n## Preview\n" + preview)
        state, spins = self.repo / ".ceo", []
        base = self.git("rev-parse", "HEAD")
        for number, line in enumerate(("First", "Second"), 1):
            branch, worktree = f"order/{name}-spin-{number}", f".ceo/wt/{name}-spin-{number}"
            tree = self.repo / worktree
            self.git("worktree", "add", "-q", "-b", branch, str(tree), base)
            self.write(tree / preview, f"<p>{line} preview</p>\n")
            self.git("add", preview, cwd=tree)
            self.git("commit", "-qm", f"build spin {number}", cwd=tree)
            self.git("push", "-q", "origin", branch)
            head = self.git("rev-parse", "HEAD", cwd=tree)
            self.assertEqual(self.git("rev-parse", f"refs/heads/{branch}", cwd=self.origin), head)
            self.assertFalse(self.git("status", "--porcelain", "--ignored", "-uall", cwd=tree))
            spins.append(dict(spin=number, line=line, branch=branch, worktree=worktree, head=head,
                              preview=f"{worktree}/{preview}", done_when_exit=0, finished=True))
        stamp = "2026-10-20T12:00:00+00:00"
        run, waiting = state / "runs" / name, state / "waiting" / f"{name}.json"
        self.write(run / "result.json", dict(order=order, title=name, state="waiting", reason="",
                   head=None, worktree=None, started=stamp, ended=stamp, spins=spins))
        self.write(state / "locks" / f"{name}.json", dict(order=order, title=name, started=stamp,
                   boot=ceo.boot(), groups=[], base=base, spins=len(spins)))
        self.write(waiting, dict(order=order, title=name, time=stamp,
                   spins=[{key: spin[key] for key in ("spin", "line", "branch", "head", "preview")} for spin in spins]))
        self.round_two(name, f"{name}-round-2", cut=True)
        age(state, days=35)
        age(self.repo / "orders" / f"{name}-round-2.cut", days=35)
        self.assertTrue(ceo.order_families(ceo.order_snapshot(self.repo))[order]["finished"])
        self.assertFalse(ceo.asks_owner(ceo.read_json(waiting)))
        rows = json.loads(self.ceo("status", "--json"))["rows"]
        self.assertEqual(next(row["detail"] for row in rows if row["slug"] == name),
                         "spins left the kernel, so its pick is taken no more: cut it")
        dry = self.ceo("sweep", "--dry-run")
        self.assertEqual(json.loads(self.ceo("status", "--json"))["rows"], rows)
        self.assertTrue(run.is_dir() and waiting.is_file())
        self.assertTrue(all((self.repo / spin["worktree"]).is_dir() for spin in spins))
        self.assertIn(f"would remove .ceo/runs/{name},", dry)
        said = self.ceo("sweep")
        self.assertFalse(run.exists() or waiting.exists(), said)
        self.assertFalse((state / "locks" / f"{name}.json").exists())
        self.assertEqual(ceo.read_json(state / "swept" / name), {"merged": None, "failed": True})
        self.assertFalse(self.git("branch", "--list", f"order/{name}*"))
        self.assertNotIn(name, [row["slug"] for row in json.loads(self.ceo("status", "--json"))["rows"]])
        for spin in spins:
            self.assertFalse((self.repo / spin["worktree"]).exists())
            self.assertEqual(self.git("rev-parse", f"refs/heads/{spin['branch']}", cwd=self.origin), spin["head"])

    def test_an_interrupted_try_retries_removal_after_a_run_directory_error(self):
        name = "017-removal-retry"
        self.tried(name, verdict="survives")
        state = self.repo / ".ceo"
        run, wt = state / "runs" / name, state / "wt" / name
        lock = state / "locks" / f"{name}.json"
        head = self.git("rev-parse", "HEAD", cwd=wt)
        self.write(lock, dict(order=f"orders/{name}.md", title=name, groups=[], spins=0))
        self.write(state / "locks" / f"{name}.run", "")
        self.write(run / "worker.log", "stopped before recording a result\n")
        for record in ("result.json", "review.json"):
            (run / record).unlink()
        self.round_two(name, f"{name}-round-2", cut=True)
        age(state, days=35)
        age(self.repo / "orders" / f"{name}-round-2.cut", days=35)
        self.assertIn(f"would remove .ceo/runs/{name},", self.ceo("sweep", "--dry-run"))
        remove = ceo_tick.shutil.rmtree

        def unavailable(path, *args, **kwargs):
            if path != run:
                return remove(path, *args, **kwargs)
            if not kwargs.get("ignore_errors"):
                raise OSError("temporary run-directory removal failure")

        with patch.dict(os.environ, self.env, clear=True), patch.object(ceo_tick.shutil, "rmtree", unavailable), \
                contextlib.redirect_stdout(io.StringIO()) as log:
            ceo_tick.sweep(self.repo)
        self.assertIn("temporary run-directory removal failure", log.getvalue())
        self.assertTrue(run.is_dir())
        self.assertFalse(wt.exists())
        self.assertEqual(ceo.read_json(state / "swept" / name), {"merged": None, "failed": True})
        self.assertTrue(lock.is_file(), "a failed removal lost the interrupted run's recovery metadata")
        self.assertEqual(self.git("rev-parse", f"refs/heads/order/{name}", cwd=self.origin), head)
        self.assertIn(f"would remove .ceo/runs/{name},", self.ceo("sweep", "--dry-run"))
        self.assertTrue(run.is_dir() and lock.is_file())
        said = self.ceo("sweep")
        self.assertFalse(run.exists() or lock.exists() or (state / "locks" / f"{name}.run").exists(), said)
        self.assertNotIn(name, [row["slug"] for row in json.loads(self.ceo("status", "--json"))["rows"]])
        self.assertNotIn(f"removed .ceo/runs/{name},", self.ceo("sweep"))

    def legacy_spins(self, spins):
        name = "015-legacy"
        self.tried(name, verdict="survives")
        state = self.repo / ".ceo"
        run, wt = state / "runs" / name, state / "wt" / name
        result = ceo.read_json(run / "result.json")
        lock = state / "locks" / f"{name}.json"
        self.write(lock, dict(order=result["order"], title=result["title"], groups=[],
                              spins=spins if isinstance(spins, int) else len(spins)))
        (run / "review.json").unlink()
        if isinstance(spins, int):
            (run / "result.json").unlink()
            self.write(run / "worker.log", "stopped before recording a result\n")
        else:
            self.write(run / "result.json", {**result, "spins": spins})
        self.round_two(name, f"{name}-round-2", cut=True)
        trees = [wt]
        for number in range(1, 3) if spins else ():
            spin = f"{name}-spin-{number}"
            tree = state / "wt" / spin
            self.git("worktree", "add", "-q", "-b", f"order/{spin}", str(tree), result["head"])
            trees.append(tree)
        note = trees[-1] / "uncommitted.txt"
        if spins:
            self.write(note, "the worker's unsaved work\n")
        age(state, days=35)
        age(self.repo / "orders" / f"{name}-round-2.cut", days=35)
        if spins:
            for args in (("--dry-run",), ()):
                self.ceo("sweep", *args)
                self.assertTrue(run.is_dir() and lock.is_file())
                self.assertTrue(all((tree / ".git").is_file() for tree in trees))
                self.assertEqual(note.read_text(), "the worker's unsaved work\n")
                self.assertFalse((state / "swept" / name).exists())
            note.unlink()
            age(trees[-1], days=35)
        dry = self.ceo("sweep", "--dry-run")
        self.assertIn(f"would remove .ceo/runs/{name},", dry)
        self.assertTrue(run.is_dir() and lock.is_file())
        self.assertTrue(all(tree.is_dir() for tree in trees))
        self.assertFalse((state / "swept" / name).exists())
        said = self.ceo("sweep")
        self.assertFalse(run.exists() or lock.exists() or any(tree.exists() for tree in trees), said)
        self.assertFalse(self.git("branch", "--list", f"order/{name}*"))
        self.assertEqual(ceo.read_json(state / "swept" / name), {"merged": None, "failed": True})
        self.assertEqual(self.git("rev-parse", f"refs/heads/order/{name}", cwd=self.origin), result["head"])
        self.assertNotIn(name, [row["slug"] for row in json.loads(self.ceo("status", "--json"))["rows"]])

    def test_a_failed_try_goes_two_days_after_a_later_round_landed_by_hand(self):
        self.tried("001-hand")
        self.order("001-hand-round-2", "\n\nROUND: 2\nREPLACES: orders/001-hand.md")
        age(self.repo / ".ceo")
        self.write(self.repo / "001-hand-round-2.txt", "landed\n")
        self.commit("land round two by hand")
        self.write(self.repo / ".ceo" / "landed-by-hand" / "001-hand-round-2", "")
        said = self.tick()  # the marker settles its order now: the two days start here
        self.assertTrue((self.repo / ".ceo" / "runs" / "001-hand" / "result.json").is_file(), said)
        age(self.repo / ".ceo")
        self.tick()
        self.assertFalse((self.repo / ".ceo" / "runs" / "001-hand").exists())

    def test_a_failed_try_keeps_its_checkout_below_the_disk_floor_until_two_days_after_its_order_settled(self):
        self.tried("001-tight")
        age(self.repo / ".ceo")
        self.round_two("001-tight", "001-tight-round-2")
        config = self.repo / "ceo.toml"
        floor = int(shutil.disk_usage(self.repo).free / 10**9) + 1000
        config.write_text(config.read_text().replace("disk_floor_gb = 0", f"disk_floor_gb = {floor}"))
        self.commit("set a scratch disk floor")
        said = self.tick()
        self.assertTrue((self.repo / ".ceo" / "wt" / "001-tight" / ".git").is_file(), said)

    def test_below_the_disk_floor_a_cut_try_s_checkout_goes_and_its_records_wait_two_days_after_a_later_round_landed(self):
        self.tried("001-cut")
        self.write(self.repo / "orders" / "001-cut.cut", "cut\n")
        self.commit("cut 001-cut")
        age(self.repo / ".ceo")
        age(self.repo / "orders" / "001-cut.cut")
        self.round_two("001-cut", "001-cut-round-2")  # its order lands only now: the two days start here
        config = self.repo / "ceo.toml"
        floor = int(shutil.disk_usage(self.repo).free / 10**9) + 1000
        config.write_text(config.read_text().replace("disk_floor_gb = 0", f"disk_floor_gb = {floor}"))
        self.commit("set a scratch disk floor")
        runs = self.repo / ".ceo" / "runs" / "001-cut"
        said = self.tick()
        self.assertFalse((self.repo / ".ceo" / "wt" / "001-cut").exists(), said)
        self.assertTrue((runs / "result.json").is_file() and (runs / "review.json").is_file(), said)
        self.assertTrue(self.git("branch", "--list", "order/001-cut"), said)
        self.assertFalse((self.repo / ".ceo" / "swept" / "001-cut").exists(), said)
        age(self.repo / ".ceo")
        said = self.tick()
        self.assertFalse(runs.exists(), said)
        self.assertEqual(ceo.read_json(self.repo / ".ceo" / "swept" / "001-cut"), {"merged": None, "failed": True})

    def test_a_failed_try_goes_two_days_after_a_later_round_s_readiness_changed(self):
        self.tried("001-ready")
        self.round_two("001-ready", "001-ready-round-2")
        age(self.repo / ".ceo")
        self.write(self.repo / ".ceo" / "ready" / "001-ready-round-2.json", {"since": ceo.now(), "reason": ""})
        said = self.tick()
        self.assertTrue((self.repo / ".ceo" / "runs" / "001-ready" / "result.json").is_file(), said)

    def test_a_failed_try_keeps_its_checkout_below_the_disk_floor_two_days_after_its_own_readiness_changed(self):
        self.tried("001-ready")
        self.round_two("001-ready", "001-ready-round-2")
        age(self.repo / ".ceo")
        config = self.repo / "ceo.toml"
        floor = int(shutil.disk_usage(self.repo).free / 10**9) + 1000
        config.write_text(config.read_text().replace("disk_floor_gb = 0", f"disk_floor_gb = {floor}"))
        self.commit("set a scratch disk floor")
        ready = self.repo / ".ceo" / "ready" / "001-ready.json"
        self.write(ready, {"since": ceo.now(), "reason": ""})
        said = self.tick()
        self.assertTrue(ceo.read_json(ready), "its readiness record went")
        self.assertTrue((self.repo / ".ceo" / "wt" / "001-ready" / ".git").is_file(), said)

    def test_one_sweep_reads_the_orders_and_their_families_once_for_every_failed_try(self):
        self.tried("001-open")
        self.tried("002-open")
        calls, watched = Counter(), {fn.__code__: fn.__name__ for fn in (ceo_orders.order_snapshot, ceo_orders.order_families)}
        def count(frame, event, arg):
            if event == "call" and frame.f_code in watched:
                calls[watched[frame.f_code]] += 1
        with patch.dict(os.environ, self.env):
            sys.setprofile(count)
            try:
                ceo_tick.sweep(self.repo, dry=True)
            finally:
                sys.setprofile(None)
        self.assertEqual(calls, {"order_snapshot": 1, "order_families": 1})

    def test_a_failed_try_the_owner_was_asked_about_keeps_its_records_and_branch(self):
        self.tried("001-asked")
        self.round_two("001-asked", "001-asked-round-2")
        self.write(self.repo / ".ceo" / "waiting" / "001-asked.json", {
            "slug": "001-asked", "order": "orders/001-asked.md", "title": "Order 001-asked", "time": "2026-10-20T12:04:00+00:00",
            "question": "Keep its branch?", "choices": [{"pick": 1, "text": "keep"}, {"pick": 2, "text": "drop"}],
            "kind": "taste", "shows": "mocks/a.png"})  # the owner's own kind of ask: it waits past its deadline
        age(self.repo / ".ceo")
        self.tick()  # as any retired run of an inactive order, it may lose its clean, saved checkout: no more
        self.assertTrue((self.repo / ".ceo" / "runs" / "001-asked" / "review.json").is_file(), "its records went")
        self.assertTrue(self.git("branch", "--list", "order/001-asked"), "its branch went")
        self.assertFalse((self.repo / ".ceo" / "swept" / "001-asked").exists(), "it was closed")
        self.assertTrue((self.repo / ".ceo" / "waiting" / "001-asked.json").is_file())

    def test_a_night_order_whose_failed_try_was_swept_stays_open_and_a_merge_swept_away_does_not(self):
        names = ("101-night-failed", "102-night-merged", "103-night-empty", "104-night-kept")
        for name in names:
            self.write(self.repo / "orders" / f"{name}.md", f'# {name}\n\n## Findings\nClaim: "{name} breaks"\n'
                       f'Command: "test -f {name}"\n')
        self.commit("night orders")
        swept = self.repo / ".ceo" / "swept"
        self.write(swept / "101-night-failed", {"merged": None, "failed": True})
        self.write(swept / "102-night-merged", {"merged": self.git("rev-parse", "HEAD")})
        self.write(swept / "103-night-empty", "")
        _, open_, _ = ceo.night_known(self.repo, "HEAD")
        self.assertEqual(sorted(Path(one["order"]).stem for one in open_), ["101-night-failed", "104-night-kept"])


if __name__ == "__main__":
    unittest.main()
