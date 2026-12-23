"""Orders filed on origin's main, with a dirty owner checkout: real git and local clones, no network or model."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest

import ceo
from ceo import ENDING
from test_ceo import order_text
from test_door import FAKE_GH
from test_tick import CEO, STUB, TickCase


class Origin(TickCase):
    def setUp(self):
        super().setUp()
        self.slug = "041-origin"
        self.order = f"orders/{self.slug}.md"
        (self.repo / "code.txt").write_text("owner base\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "initial code")
        self.initial = self.git("rev-parse", "HEAD")
        self.origin = self.tmp / "origin.git"
        self.other = self.tmp / "other"
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git("remote", "add", "origin", str(self.origin))
        self.git("push", "-q", "-u", "origin", "main")
        self.git("clone", "-q", str(self.origin), str(self.other))
        agent = self.tmp / "agent"
        (agent / "gh").write_text(f"#!{sys.executable}\n{FAKE_GH}")
        (agent / "gh").chmod(0o755)
        self.env.update(FAKE_ORIGIN=str(self.origin), FAKE_GITHUB=str(self.tmp / "github.json"))
        self.stub.write_text(STUB + '\nelif mode == "record":\n    open("received.md", "wb").write(brief)\n'
                             '    subprocess.run(["git", "add", "received.md"], check=True)\n    build()\n')

    def publish(self, *slugs):
        (self.other / "orders").mkdir(exist_ok=True)
        (self.other / "code.txt").write_text("origin code\n")
        for slug in slugs or (self.slug,):
            (self.other / "orders" / f"{slug}.md").write_text(order_text(
                f'test -f built && head -c "$(wc -c < orders/{slug}.md)" received.md | '
                f"cmp -s - orders/{slug}.md && grep -qx 'origin code' code.txt",
                title="Order from origin"))
        self.git("-C", str(self.other), "add", "-A")
        self.git("-C", str(self.other), "commit", "-qm", "filed from another clone")
        self.git("-C", str(self.other), "push", "-q", "origin", "main")
        return self.git("-C", str(self.other), "rev-parse", "HEAD")

    def finished(self, slug=None):
        slug = slug or self.slug
        self.wait_for((self.run_dir(slug) / "result.json").exists, f"{slug} finished")
        result = self.read(slug)
        self.assertEqual(result["state"], "done", result)
        return result

    def status(self):
        return (self.repo / "STATUS.md").read_text()

    def test_an_order_filed_on_origin_alone_starts_with_dirty_files_untouched_and_origin_code(self):
        (self.repo / "code.txt").write_bytes(b"owner's changed code\r\n\x00")
        loose = self.repo / "loose.txt"
        loose.write_bytes(b"untracked\x00\xff\r\n")
        before = [(self.repo / "code.txt").read_bytes(), loose.read_bytes()]
        index = (self.repo / ".git" / "index").read_bytes()
        source = self.publish()
        self.assertFalse((self.repo / self.order).exists())
        self.assertEqual(self.git("rev-parse", "origin/main"), self.initial)
        self.assertIn(f"started the run of {self.order}", self.tick("--worker", self.model("record")))
        result = self.finished()
        wt = self.repo / result["worktree"]
        self.assertEqual(self.git("-C", str(wt), "rev-parse", "HEAD^"), source)
        self.assertEqual(result["source"], source)
        self.assertEqual((wt / "received.md").read_bytes(), (self.other / self.order).read_bytes() + ENDING)
        self.assertEqual([(self.repo / "code.txt").read_bytes(), loose.read_bytes()], before)
        self.assertEqual((self.repo / ".git" / "index").read_bytes(), index)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)
        self.assertFalse((self.repo / self.order).exists())
        self.assertIn("your folder has local changes; orders run from origin", self.status().splitlines())
        # The review must still have the order when it exists only in the fetched tree.
        self.tick("--reviewer", self.model("clean"))
        self.wait_for((self.run_dir(self.slug) / "review.json").exists, "the origin order was reviewed")
        self.assertEqual(self.read(self.slug, "review.json")["verdict"], "survives")

    def test_local_order_text_and_an_order_in_the_folder_alone_do_not_override_origin(self):
        self.publish()
        (self.repo / self.order).write_text("not an order\n")
        (self.repo / "orders" / "042-local.md").write_text(order_text("test -f built"))  # filed here, not on origin
        self.tick("--worker", self.model("record"))
        self.finished()
        self.assertEqual((self.repo / self.order).read_text(), "not an order\n")
        self.assertFalse(self.run_dir("042-local").exists())

    def test_fetch_failure_reads_folder_even_with_a_stale_origin_main(self):
        self.publish()
        self.git("fetch", "-q", "origin", "main")
        self.git("remote", "set-url", "origin", str(self.tmp / "missing-origin.git"))
        (self.repo / "orders" / "042-local.md").write_text(order_text("test -f built"))
        self.tick("--worker", self.model("build"))
        self.finished("042-local")
        self.assertFalse(self.run_dir(self.slug).exists())
        self.assertIn("Orders: orders run from your folder; origin fetch failed", self.status())

    def test_without_origin_an_order_in_the_folder_starts_as_before(self):
        self.git("remote", "remove", "origin")
        self.commit_order(f"{self.slug}.md")
        base = self.git("rev-parse", "HEAD")
        self.tick("--worker", self.model("build"))
        result = self.finished()
        self.assertEqual(self.git("-C", str(self.repo / result["worktree"]), "rev-parse", "HEAD^"), base)
        self.assertIn("Orders: orders run from your folder; no origin", self.status())

    def survive_unmerged(self):
        """File the order, tick through its run and review and twice more: (what the ticks said, Needs attention lines)."""
        self.commit_order(f"{self.slug}.md")
        if self.git("remote"):
            self.git("push", "-q", "origin", "main")
        work, locks = ("--worker", self.model("build"), "--reviewer", self.model("clean")), self.repo / ".ceo" / "locks"
        said = self.tick(*work)
        self.finished()
        self.wait_for(lambda: not ceo.held(locks / f"{self.slug}.run"), "the run ended")
        said += self.tick(*work)
        self.wait_for(lambda: self.read(self.slug).get("attention") and not ceo.held(locks / f"{self.slug}.review"),
                      "the review ended, and its attention was noted")
        said += self.tick(*work) + self.tick(*work)  # a review that restarts every pass shows in these
        self.assertEqual(self.read(self.slug, "review.json")["verdict"], "survives")
        section = self.status().split("## Held\n", 1)[1].split("\n\n", 1)[0]
        return said, [line for line in section.splitlines() if line.startswith("- ")]

    def test_an_origin_gh_cannot_name_is_told_once_and_its_review_starts_once(self):
        (self.tmp / "agent" / "gh").write_text(f"#!{sys.executable}\nimport sys\nsys.exit('expected the \"[HOST/]OWNER/REPO\" "
                                               "format, got \"%s\"' % sys.argv[sys.argv.index('-R') + 1])\n")
        said, needs = self.survive_unmerged()
        self.assertEqual(said.count("started the review"), 1, said)
        self.assertEqual(len(needs), 1, needs)
        self.assertIn(f"it survived its review, but origin {self.origin} is not on GitHub: ", needs[0])
        self.assertIn("never merge", needs[0])
        self.assertFalse(self.read(self.slug).get("pr"))

    def test_without_origin_a_surviving_review_is_told_once_that_it_can_never_merge(self):
        self.git("remote", "remove", "origin")
        said, needs = self.survive_unmerged()
        self.assertEqual(said.count("started the review"), 1, said)
        self.assertEqual(len(needs), 1, needs)
        self.assertIn("it survived its review, but this project has no origin: ", needs[0])
        self.assertIn("never merge", needs[0])

    def test_remote_and_local_cuts_still_prevent_runs(self):
        self.publish(self.slug, "042-local-cut")
        (self.other / "orders" / f"{self.slug}.cut").touch()
        self.git("-C", str(self.other), "add", "orders")
        self.git("-C", str(self.other), "commit", "-qm", "cut order")
        self.git("-C", str(self.other), "push", "-q", "origin", "main")
        (self.repo / "orders" / "042-local-cut.cut").touch()
        self.assertNotIn("started the run", self.tick("--worker", self.model("record")))
        self.assertFalse(self.run_dir(self.slug).exists())
        self.assertFalse(self.run_dir("042-local-cut").exists())

    def test_one_fetch_per_pass_even_after_merge_and_status_source_is_replaced(self):
        source = self.publish()
        record = self.run_dir("040-merged")
        record.mkdir(parents=True)
        (record / "result.json").write_text(json.dumps({"merged": source}))
        (self.repo / "loose.txt").touch()
        real = shlex.quote(shutil.which("git"))
        log = self.tmp / "fetches"
        shim = self.tmp / "agent" / "git"
        shim.write_text(f'#!/bin/sh\nif [ "$1" = fetch ]; then echo fetch >> {shlex.quote(str(log))}; fi\n'
                        f'exec {real} "$@"\n')
        shim.chmod(0o755)
        self.idle_tick()
        self.assertEqual(log.read_text().splitlines(), ["fetch"])
        self.idle_tick()
        self.assertEqual(log.read_text().splitlines(), ["fetch", "fetch"])
        self.git("remote", "remove", "origin")
        self.idle_tick()
        self.assertEqual([line for line in self.status().splitlines() if line.startswith("Orders:")],
                         ["Orders: orders run from your folder; no origin"])
        self.assertNotIn("orders run from origin", self.status())

    def test_selected_commit_stays_pinned_when_origin_tracking_ref_moves(self):
        source = self.publish()
        real = shlex.quote(shutil.which("git"))
        shim = self.tmp / "agent" / "git"
        shim.write_text(f'#!/bin/sh\nif [ "$1" = ls-tree ]; then\n'
                        f'  {real} update-ref refs/remotes/origin/main {self.initial}\nfi\n'
                        f'exec {real} "$@"\n')
        shim.chmod(0o755)
        self.tick("--worker", self.model("record"))
        result = self.finished()
        self.assertEqual(self.git("rev-parse", "origin/main"), self.initial)
        self.assertEqual(self.git("-C", str(self.repo / result["worktree"]), "rev-parse", "HEAD^"), source)

    def test_a_plan_filed_from_another_checkout_starts_in_one_pass_while_the_folder_lags_origin(self):
        first, second, drafted = "orders/301-first.md", "orders/302-second.md", "drafts/orders/303-drafted.md"
        for path in (first, second, drafted):
            (self.other / path).parent.mkdir(parents=True, exist_ok=True)
            (self.other / path).write_text(order_text("test -f built", title=f"Order {path.rsplit('/', 1)[1][:-3]}"))
        (self.other / "plans").mkdir()
        (self.other / "drafts" / "plans").mkdir()
        (self.other / "plans/sent.md").write_text(
            f"# Sent from another checkout\nat once 2\n- {first} — Build the first.\n"
            f"- {second} after 301 — Build the second.\n")
        (self.other / "drafts/plans/drafted.md").write_text(f"# A draft, never read\n- {drafted} — Build the draft.\n")
        self.git("-C", str(self.other), "add", "-A")
        self.git("-C", str(self.other), "commit", "-qm", "a plan, its orders and a draft, filed from another checkout")
        self.git("-C", str(self.other), "push", "-q", "origin", "main")
        pushed = self.git("-C", str(self.other), "rev-parse", "HEAD")
        self.assertFalse((self.repo / "plans").exists())  # nothing has merged, so the folder lags origin
        review_started, review_release = self.tmp / "review-started", self.tmp / "review-release"
        ceo_dir = self.repo / ".ceo"
        self.addCleanup(self.wait_for, lambda: not any(
            ceo.held(p) for folder in ("plan-starts", "locks") for p in (ceo_dir / folder).glob("*")),
            "children ended", 120)
        self.addCleanup(review_release.touch)
        work = ("--worker", self.model("build"),
                "--reviewer", self.model("review-wait", str(review_started), str(review_release)))
        started = [line for line in self.tick(*work).splitlines() if "started the run" in line]
        self.assertEqual(started, [f"ceo: started the run of {first}"])
        self.wait_for((self.run_dir("301-first") / "result.json").exists, "the plan's first order ended", 120)
        result = self.finished("301-first")
        self.wait_for(lambda: not ceo.held(ceo_dir / "locks" / "301-first.run"), "the first run exited", 120)
        self.assertEqual(result["source"], pushed)
        self.assertEqual(self.git("-C", str(self.repo / result["worktree"]), "rev-parse", "HEAD^"), pushed)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.initial)
        self.assertFalse((self.repo / "plans").exists())
        status = self.status().splitlines()
        self.assertIn(f"  - `{second}` — Build the second. — waiting for 301", status)
        self.assertNotIn("303-drafted", self.status())
        # Keep 301's review open across this pass so 302 waits regardless of how quickly the review runs.
        said = self.tick(*work)
        self.assertIn(f"started the review of {first}", said)
        self.assertNotIn("started the run", said)
        self.assertIn(f"  - `{second}` — Build the second. — waiting for 301", self.status().splitlines())
        self.wait_for(review_started.exists, "the plan's order review started", 120)
        review_release.touch()
        self.wait_for((self.run_dir("301-first") / "review.json").exists, "the plan's order was reviewed", 120)
        self.assertEqual(self.read("301-first", "review.json")["verdict"], "survives")
        self.assertFalse(self.run_dir("302-second").exists())
        self.assertFalse(self.run_dir("303-drafted").exists())
        self.assertEqual(self.git("rev-parse", "origin/main"), pushed)

    def test_a_plan_from_origin_still_waits_when_tick_pauses_before_snapshot_while_parent_is_in_review(self):
        first, second, drafted = "orders/301-first.md", "orders/302-second.md", "drafts/orders/303-drafted.md"
        for path in (first, second, drafted):
            slug = path.rsplit("/", 1)[1][:-3]
            (self.other / path).parent.mkdir(parents=True, exist_ok=True)
            (self.other / path).write_text(order_text(f"grep -q 'Order {slug}' received.md", title=f"Order {slug}"))
        (self.other / "plans").mkdir()
        (self.other / "drafts" / "plans").mkdir()
        (self.other / "plans/sent.md").write_text(
            f"# Sent from another checkout\nat once 2\n- {first} — Build the first.\n"
            f"- {second} after 301 — Build the second.\n")
        (self.other / "drafts/plans/drafted.md").write_text(f"# A draft, never read\n- {drafted} — Build the draft.\n")
        self.git("-C", str(self.other), "add", "-A")
        self.git("-C", str(self.other), "commit", "-qm", "plan from origin")
        self.git("-C", str(self.other), "push", "-q", "origin", "main")
        pushed = self.git("-C", str(self.other), "rev-parse", "HEAD")
        review_started, review_release, fired = (self.tmp / name for name in ("review-started", "review-release", "fired"))
        ceo_dir = self.repo / ".ceo"
        self.addCleanup(self.wait_for, lambda: not any(
            ceo.held(p) for folder in ("plan-starts", "locks") for p in (ceo_dir / folder).glob("*")),
            "children ended", 120)
        self.addCleanup(review_release.touch)
        hook = self.tmp / "hook"
        hook.mkdir()
        (hook / "sitecustomize.py").write_text(r'''
import os, pathlib, sys, time
sys.dont_write_bytecode = True
ceo = [a for a in sys.orig_argv if a.endswith("/ceo.py")]
if ceo and sys.orig_argv[sys.orig_argv.index(ceo[0]) + 1 : sys.orig_argv.index(ceo[0]) + 2] == ["tick"]:
    sys.path.insert(0, os.path.dirname(ceo[0]))
    import ceo_tick
    review_started, fired = pathlib.Path(os.environ["CEO_TEST_STARTED"]), pathlib.Path(os.environ["CEO_TEST_FIRED"])
    started_here, done = [False], [False]
    real_start, real_snapshot = ceo_tick.start, ceo_tick.plan_snapshot
    def start(repo, kind, order, args, children, busy, slug, *rest, **kwargs):
        why = real_start(repo, kind, order, args, children, busy, slug, *rest, **kwargs)
        if why == "" and kind == "review" and slug == "301-first":
            started_here[0] = True
        return why
    def plan_snapshot(*args, **kwargs):
        if started_here[0] and not done[0]:
            done[0] = True
            end = time.time() + 60
            while not review_started.exists() and time.time() < end:
                time.sleep(0.05)
            if review_started.exists():
                fired.touch()
        return real_snapshot(*args, **kwargs)
    ceo_tick.start, ceo_tick.plan_snapshot = start, plan_snapshot
''')
        prev = self.env.get("PYTHONPATH", "")
        self.env.update(PYTHONPATH=f"{hook}{os.pathsep}{prev}" if prev else str(hook), PYTHONDONTWRITEBYTECODE="1",
                        CEO_TEST_STARTED=str(review_started), CEO_TEST_FIRED=str(fired))
        work = ("--worker", self.model("record"),
                "--reviewer", self.model("review-wait", str(review_started), str(review_release)))
        self.assertIn(f"started the run of {first}", self.tick(*work))
        self.wait_for((self.run_dir("301-first") / "result.json").exists, "first order finished", 120)
        first_result = self.finished("301-first")
        self.wait_for(lambda: not ceo.held(ceo_dir / "locks" / "301-first.run"), "first run exited", 120)
        said = self.tick(*work)
        self.assertTrue(fired.exists(), "plan_snapshot did not wait for the live review")
        self.assertIn(f"started the review of {first}", said)
        self.assertNotIn("started the run", said)
        self.assertIn(f"  - `{second}` — Build the second. — waiting for 301", self.status().splitlines())
        review_release.touch()
        self.wait_for(lambda: (self.run_dir("301-first") / "review.json").exists()
                      and not ceo.held(ceo_dir / "locks" / "301-first.review"), "first order reviewed", 120)
        self.assertEqual(self.read("301-first", "review.json")["verdict"], "survives")
        door = ceo.claim(ceo_dir / "locks" / "door.lock")
        self.assertIsNotNone(door)
        try:
            said = self.tick(*work)
        finally:
            os.close(door)
        self.assertIn(f"started the run of {second}", said)
        second_result = self.finished("302-second")
        self.assertEqual(second_result.get("carries"),
                         {"order": first, "slug": "301-first", "head": first_result["head"]})
        self.assertFalse(self.run_dir("303-drafted").exists())
        self.assertEqual(self.git("rev-parse", "origin/main"), pushed)
    def test_an_order_only_origin_holds_has_its_readiness_clock_and_stalls_like_one_here(self):
        (self.repo / "code.txt").write_text("owner changes\n")  # the folder lags origin: the order is not here
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("stall_minutes = 0\n")
        self.publish()
        self.idle_tick()  # a failed login holds every start
        self.assertFalse((self.repo / self.order).exists())
        path = self.repo / ".ceo" / "ready" / f"{self.slug}.json"
        record = json.loads(path.read_text())
        record["since"] = ceo.datetime.fromtimestamp(ceo.time.time() - 120, ceo.timezone.utc).isoformat()
        path.write_text(json.dumps(record))
        decisions = self.repo / ".ceo" / "decisions"  # the stall's CEO the tick sends ends before the test's folder goes
        self.addCleanup(self.wait_for, lambda: not any(ceo.held(lock) for name in ("launch", "lock")
                                                       for lock in decisions.glob(f"*/{name}")), "the stall's CEO ended", 120)
        self.idle_tick()
        self.assertEqual(json.loads((self.repo / ".ceo" / "stalls" / f"{self.slug}.json").read_text())["state"], "ready")
        self.assertIn(f"- `{self.slug}` held since ", self.status())

    def test_origin_cut_prevents_review_after_fetch_in_direct_cli_and_when_fetch_fails(self):
        base = self.publish("041-cut", "042-mv-cut", "043-active")
        self.git("fetch", "-q", "origin", "main")
        self.git("merge", "--ff-only", "origin/main")
        locks = self.repo / ".ceo" / "locks"
        self.addCleanup(self.wait_for, lambda: not any(ceo.held(p) for p in locks.glob("*")), "children ended")
        for slug in ("041-cut", "042-mv-cut", "043-active"):
            built = self.ceo("run", f"orders/{slug}.md", "--source", base, "--worker", self.model("record"))
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        # Cut one order beside its .md and another via git mv, only on origin: the folder stays at base.
        (self.other / "orders" / "041-cut.cut").write_text("Cut on origin.\n")
        self.git("-C", str(self.other), "mv", "orders/042-mv-cut.md", "orders/042-mv-cut.cut")
        self.git("-C", str(self.other), "add", "-A")
        self.git("-C", str(self.other), "commit", "-qm", "cut two orders on origin")
        self.git("-C", str(self.other), "push", "-q", "origin", "main")
        cut = self.git("-C", str(self.other), "rev-parse", "HEAD")
        self.assertEqual((self.git("rev-parse", "origin/main"), self.git("rev-parse", "HEAD")), (base, base))
        self.assertFalse(any((self.repo / "orders" / f"{s}.cut").exists() for s in ("041-cut", "042-mv-cut")))
        said = self.tick("--reviewer", self.model("clean"))
        self.assertEqual(self.git("rev-parse", "origin/main"), cut)
        self.assertIn("started the review of orders/043-active.md", said)
        self.assertNotIn("started the run", said)
        for slug in ("041-cut", "042-mv-cut"):
            self.assertNotIn(f"started the review of orders/{slug}.md", said)
        self.wait_for(lambda: (self.run_dir("043-active") / "review.json").exists()
                      and not ceo.held(locks / "043-active.review"), "active order reviewed")
        self.assertEqual(self.read("043-active", "review.json")["verdict"], "survives")
        for slug in ("041-cut", "042-mv-cut"):
            self.assertFalse((self.run_dir(slug) / "review.json").exists(), slug)
            for extra in (("--source", base), ()):
                refused = self.ceo("review", f"orders/{slug}.md", *extra, "--reviewer", self.model("clean"))
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertFalse((self.run_dir(slug) / "review.json").exists(), (slug, extra))
        # Even when a later fetch fails, cuts on origin/main as last fetched still block reviews.
        ceo.note(self.repo, "043-active", cleared=ceo.now())
        self.commit_order("044-offline.md")
        built = self.ceo("run", "orders/044-offline.md", "--worker", self.model("build"))
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        self.git("remote", "set-url", "origin", str(self.tmp / "missing-origin.git"))
        said = self.tick("--reviewer", self.model("clean"))
        self.assertIn("origin fetch failed", self.status())
        self.assertIn("started the review of orders/044-offline.md", said)
        self.assertNotIn("started the run", said)
        for slug in ("041-cut", "042-mv-cut"):
            self.assertNotIn(f"started the review of orders/{slug}.md", said)
        self.wait_for(lambda: (self.run_dir("044-offline") / "review.json").exists()
                      and not ceo.held(locks / "044-offline.review"), "offline active order reviewed")
        self.assertEqual(self.read("044-offline", "review.json")["verdict"], "survives")
        for slug in ("041-cut", "042-mv-cut"):
            self.assertFalse((self.run_dir(slug) / "review.json").exists(), slug)

if __name__ == "__main__":
    unittest.main()
