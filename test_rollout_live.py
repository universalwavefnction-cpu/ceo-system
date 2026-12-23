"""A kernel copy's rollout, the review of its second run: a review of locally changed kernel code releases nothing; a
project the owner's fleet runs here gets its own trial; and a trial runs in the live project, beside its agents, and
leaves it as it is."""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

import ceo
import test_ceo
import test_rollout
import test_rollout_more
from test_kernel_copy import snapshot_files
from test_rollout_more import TICK_EVERY


class Live(test_rollout.RolloutBase):
    in_kernel = test_rollout_more.Findings.in_kernel
    ticks = test_rollout_more.Findings.ticks

    # 1. The kernel's own tick publishes a commit only after a review ran that commit's code, unchanged.
    def test_the_own_tick_does_not_release_after_a_review_that_ran_with_a_harmless_local_edit(self):
        before = self.released()
        self.own()
        own, slug = self.kernel, "001-small"
        gh = self.tmp / "agent" / "gh"
        gh.write_text("#!/bin/sh\necho 'local origin has no OWNER/REPO' >&2\nexit 1\n")
        gh.chmod(0o755)
        (own / "orders" / (slug + ".md")).write_text(test_ceo.order_text("test -f built"))
        self.g(own, "add", "orders")
        self.g(own, "commit", "-qm", "an order for the kernel itself")
        self.g(own, "push", "-q", "origin", "main")
        head = self.head(own)
        order = f"orders/{slug}.md"
        built = self.kernel_ceo(own, "run", order, "--worker", self.model("build"), cwd=own)
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        edited = own / "ceo_release.py"
        edited.write_text(edited.read_text() + "# a local edit, not in any commit\n")
        done = self.kernel_ceo(own, "review", order, "--reviewer", self.model("clean"), cwd=own)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        review = json.loads((own / ".ceo" / "runs" / slug / "review.json").read_text())
        self.assertEqual((review["verdict"], review["kernel"]), ("survives", head))
        self.g(own, "checkout", "--", "ceo_release.py")
        self.ticks(own, times=2)
        # On a Sunday the own tick may record the week's report on main; nothing else moves the clone.
        moved = self.g(own, "diff", "--name-only", head, "HEAD").split()
        self.assertEqual([path for path in moved if not re.fullmatch(r"results/week-[0-9-]+\.md", path)], [])
        self.assertEqual(self.released(), before, "a review of locally changed code released the clean commit")
        self.assertEqual(review.get("kernel_changes"), ["ceo_release.py"])

    # 2. Every project configured to use a shared copy gets its own trial before the copy moves.
    def fleet_project(self):
        """A second project that only the owner's fleet.json says this copy runs."""
        other = self.tmp / "fleet-project"
        self.g(self.tmp, "clone", "-q", str(self.repo), str(other))
        (other / "slow-status").touch()
        self.g(other, "add", "slow-status")
        self.g(other, "commit", "-qm", "a project of its own")
        home = Path(self.env["CEO_HOME"])
        home.mkdir(exist_ok=True)
        (home / "fleet.json").write_text(json.dumps({"ceos": [
            {"name": "here", "host": "local", "folder": str(self.repo)},
            {"name": "there", "host": "local", "folder": str(other)},
            {"name": "far", "host": "far", "ssh": "far", "kernel": "ceo.py", "folder": str(self.tmp / "absent")}]}))
        return other

    def test_a_project_only_the_fleet_lists_gets_a_status_trial_before_the_shared_copy_moves(self):
        old, other = self.fetching(), self.fleet_project()
        new = self.in_kernel("ceo.py", TICK_EVERY, "    if args.command == 'status' and Path('slow-status').exists():\n"
                             "        raise SystemExit('status cannot load')\n" + TICK_EVERY)
        self.ticks()
        self.assertEqual(self.head(self.kernel), old)
        rows = self.kernel_rows("trial", new[:12], "status --json", str(other.resolve()))
        self.assertEqual(len(rows), 1, self.kernel_rows())
        self.assertIn("status cannot load", rows[0])

    # 3. The trial runs in the live project, whose agents keep their locks, and writes nothing there.
    def test_the_trial_runs_in_the_live_project_beside_its_agents_and_leaves_every_byte_of_it(self):
        self.fetching()
        other, trace = self.fleet_project(), self.tmp / "trace"
        for name in ("tick.lock", "locks/001-work.run", "locks/door.lock", "decisions/k1/lock"):
            self.addCleanup(os.close, ceo.claim(other / ".ceo" / name))
        os.utime(other / "ceo.toml", (1, 1))  # a plain `git status` would now write the project's index anew
        before = snapshot_files(other)
        new = self.in_kernel("ceo.py", TICK_EVERY, "    if os.environ.get('CEO_KERNEL_TRIAL'):\n"
                             f"        with open({str(trace)!r}, 'a') as said:\n"
                             "            print(args.command, Path.cwd(), file=said)\n" + TICK_EVERY)
        done = self.kernel_ceo(self.kernel, "board", "--name", "here")
        self.assertEqual((done.returncode, self.head(self.kernel)), (0, new), done.stderr)
        self.assertEqual(trace.read_text().splitlines(), [f"{step} {project.resolve()}" for project in (self.repo, other)
                                                          for step in ("status", "board")])
        self.assertEqual(snapshot_files(other), before, "the trial wrote in the live project")

    # 4. The trial sees the live project's running review.
    def test_the_status_trial_sees_a_running_review(self):
        old = self.fetching()
        slug = "001-busy"
        self.commit_order(slug + ".md")
        order = f"orders/{slug}.md"
        done = self.kernel_ceo(self.kernel, "run", order, "--worker", self.model("build"))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        started, release = self.tmp / "reviewing", self.tmp / "finish-review"
        reviewer = subprocess.Popen(
            [sys.executable, str(self.kernel / "ceo.py"), "review", order, "--reviewer",
             self.model("review-wait", str(started), str(release))],
            cwd=self.repo, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        def finish():
            release.touch()
            reviewer.wait(timeout=30)
        self.addCleanup(finish)
        self.wait_for(started.exists, "the running review")
        new = self.in_kernel("ceo.py", TICK_EVERY, "    if args.command == 'status' and any("
                             "row['role'] == 'reviewer' for row in agents(toplevel())):\n"
                             "        raise SystemExit('status cannot show a running review')\n" + TICK_EVERY)
        self.ticks()
        self.assertEqual(self.head(self.kernel), old)
        rows = self.kernel_rows("trial", new[:12], "status --json")
        self.assertEqual(len(rows), 1, self.kernel_rows())
        self.assertIn("status cannot show a running review", rows[0])


if __name__ == "__main__":
    unittest.main()
