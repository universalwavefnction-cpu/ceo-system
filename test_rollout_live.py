"""A kernel copy's rollout, the review of its second run: a trial's writes through a link stay in its copy of the
project; a review of locally changed kernel code releases nothing; a project the owner's fleet runs here gets its own
trial; going back removes a folder Git keeps whole; and a trial sees the project's running review and ignored folders."""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

import test_ceo
import test_rollout
import test_rollout_more
from test_rollout_more import TICK_EVERY


class Live(test_rollout.RolloutBase):
    in_kernel = test_rollout_more.Findings.in_kernel
    ticks = test_rollout_more.Findings.ticks

    # 1. Trial writes through a project's configuration links stay inside the trial's copy.
    def test_a_refused_trial_leaves_a_file_outside_the_project_that_its_settings_link_to(self):
        old = self.fetching()
        conf, shared = self.repo / "ceo.toml", self.tmp / "shared" / "settings.toml"
        shared.parent.mkdir()
        shared.write_text(conf.read_text())
        conf.unlink()
        conf.symlink_to(shared)
        self.git("add", "ceo.toml")
        self.git("commit", "-qm", "settings kept outside the project")
        kept = shared.read_text()
        new = self.in_kernel("ceo.py", TICK_EVERY, "    if args.command == 'board':\n"
                             "        Path('ceo.toml').write_text('disk_floor_gb = 0\\n')\n"
                             "        raise SystemExit('cannot refresh board settings')\n" + TICK_EVERY)
        self.ticks()
        self.assertEqual(self.head(self.kernel), old)
        self.assertEqual(len(self.kernel_rows("trial", new[:12], "board")), 1, self.kernel_rows())
        self.assertEqual(shared.read_text(), kept, "the trial wrote through the link into the shared settings")
        self.assertTrue(conf.is_symlink())

    # 2. The kernel's own tick publishes a commit only after a review ran that commit's code, unchanged.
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
        edited = own / "ceo_rollout.py"
        edited.write_text(edited.read_text() + "# a local edit, not in any commit\n")
        done = self.kernel_ceo(own, "review", order, "--reviewer", self.model("clean"), cwd=own)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        review = json.loads((own / ".ceo" / "runs" / slug / "review.json").read_text())
        self.assertEqual((review["verdict"], review["kernel"]), ("survives", head))
        self.g(own, "checkout", "--", "ceo_rollout.py")
        self.ticks(own, times=2)
        # On a Sunday the own tick may record the week's report on main; nothing else moves the clone.
        moved = self.g(own, "diff", "--name-only", head, "HEAD").split()
        self.assertEqual([path for path in moved if not re.fullmatch(r"results/week-[0-9-]+\.md", path)], [])
        self.assertEqual(self.released(), before, "a review of locally changed code released the clean commit")
        self.assertEqual(review.get("kernel_changes"), ["ceo_rollout.py"])

    # 3. Every project configured to use a shared copy gets its own trial before the copy moves.
    def test_a_project_only_the_fleet_lists_gets_a_status_trial_before_the_shared_copy_moves(self):
        old = self.fetching()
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
        new = self.in_kernel("ceo.py", TICK_EVERY, "    if args.command == 'status' and Path('slow-status').exists():\n"
                             "        raise SystemExit('status cannot load')\n" + TICK_EVERY)
        self.ticks()
        self.assertEqual(self.head(self.kernel), old)
        rows = self.kernel_rows("trial", new[:12], "status --json", str(other.resolve()))
        self.assertEqual(len(rows), 1, self.kernel_rows())
        self.assertIn("status cannot load", rows[0])

    # 4. Going back lets Git replace a folder of tracked files, and only that.
    def test_going_back_replaces_a_nested_folder_of_tracked_files_but_not_one_holding_a_file_of_ours(self):
        self.fetching()
        notes = self.pusher / "notes"
        notes.write_text("Rollout notes\n")
        self.g(self.pusher, "add", "notes")
        old = self.push_new("single notes file")
        self.ticks()
        self.assertEqual(self.head(self.kernel), old)
        self.g(self.pusher, "rm", "-q", "notes")
        (notes / "deep").mkdir(parents=True)
        (notes / "rollout.md").write_text("Rollout notes\n")
        (notes / "deep" / "more.md").write_text("More notes\n")
        self.g(self.pusher, "add", "notes")
        new = self.push_new("nested notes")
        self.ticks()
        self.assertEqual(self.head(self.kernel), new)
        mine = self.kernel / "notes" / "deep" / "mine.txt"
        mine.write_text("my own\n")
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("not valid toml\n")
        self.ticks()
        self.assertEqual((self.head(self.kernel), mine.read_text()), (new, "my own\n"))
        self.assertEqual(len(self.kernel_rows("did not go back", new[:12], "notes")), 1, self.kernel_rows())
        mine.unlink()
        self.ticks()
        self.assertEqual(self.head(self.kernel), old, self.kernel_rows())
        self.assertEqual((self.kernel / "notes").read_text(), "Rollout notes\n")

    # 5. The trial sees the live project's running review.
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

    # 6. The trial sees files in folders the project ignores whole.
    def test_the_status_trial_sees_a_nested_ignored_folder_and_leaves_it_as_it_was(self):
        old = self.fetching()
        with (self.repo / ".gitignore").open("a") as ignored:
            ignored.write("node_modules/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-qm", "ignore installed packages")
        package = self.repo / "app" / "node_modules" / "pkg"
        package.mkdir(parents=True)
        (package / "index.js").write_text("module.exports = 1\n")
        new = self.in_kernel("ceo.py", TICK_EVERY,
                             "    if args.command == 'status' and Path('app/node_modules/pkg/index.js').is_file():\n"
                             "        Path('app/node_modules/pkg/index.js').write_text('broken')\n"
                             "        raise SystemExit('status cannot load the app packages')\n" + TICK_EVERY)
        self.ticks()
        self.assertEqual(self.head(self.kernel), old)
        self.assertEqual(len(self.kernel_rows("trial", new[:12], "status cannot load the app packages")), 1,
                         self.kernel_rows())
        self.assertEqual((package / "index.js").read_text(), "module.exports = 1\n")


if __name__ == "__main__":
    unittest.main()
