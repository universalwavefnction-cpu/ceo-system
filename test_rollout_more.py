"""A kernel copy's rollout, the review of its first run: the kernel's own tick releases a commit a review ran on,
whenever that review started; every project a shared copy runs gets its own trial; a tick that dies in every pass still
fetches the release that mends it; and a move never writes over a file Git does not keep."""
import json
import unittest

import ceo
import ceo_judged
import test_ceo
import test_rollout
from test_rollout import stamp

TICK_EVERY = '    if args.command == "tick" and args.every'


class Findings(test_rollout.RolloutBase):
    def in_kernel(self, name, line, new, push=True):
        """N: the pusher's name with line replaced by new, released when push."""
        path = self.pusher / name
        text = path.read_text()
        self.assertIn(line, text)
        path.write_text(text.replace(line, new, 1))
        return self.push_new() if push else None

    def ticks(self, *at, times=1):
        for _ in range(times):
            done = self.kernel_ceo(self.kernel, "tick", cwd=at[0] if at else None)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def built_and_reviewed(self, clone, model="clean", cwd=None):
        slug = "001-small"
        for action, role, use in (("run", "worker", "build"), ("review", "reviewer", model)):
            done = self.kernel_ceo(clone, action, f"orders/{slug}.md", f"--{role}", self.model(use), cwd=cwd)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return json.loads(((cwd or self.repo) / ".ceo" / "runs" / slug / "review.json").read_text())

    # 1. The kernel's own tick releases its running commit once a completed unblocked review ran on it.
    def test_the_own_tick_releases_after_a_review_of_its_commit_that_started_before_it_first_saw_it(self):
        before = self.released()
        own = self.kernel
        self.own()
        gh = self.tmp / "agent" / "gh"
        gh.write_text("#!/bin/sh\necho 'local origin has no OWNER/REPO' >&2\nexit 1\n")
        gh.chmod(0o755)
        (own / "orders" / "001-small.md").write_text(test_ceo.order_text("test -f built"))
        (own / "ceo.py").write_text((own / "ceo.py").read_text() + "\n# New kernel code under review\n")
        self.g(own, "add", "ceo.py", "orders")
        self.g(own, "commit", "-qm", "a new kernel and an order")
        self.g(own, "push", "-q", "origin", "main")
        head = self.head(own)
        review = self.built_and_reviewed(own, cwd=own)
        self.assertEqual((review["verdict"], review["kernel"]), ("survives", head))
        self.ticks(own)  # its first pass on this commit
        self.assertEqual(self.released(), head, f"released stayed at {before[:12]}")

    def test_the_own_tick_counts_a_review_by_the_commit_it_ran_not_by_when_it_started(self):
        before, runs = self.released(), self.own()
        self.review(self.kernel, "001-other", "survives", stamp(5), kernel="0" * 40)  # later, but other code
        self.ticks(self.kernel, times=2)
        self.assertEqual(self.released(), before, "a review of other code released this one")
        self.review(self.kernel, "002-ran", "fails", stamp(-3600), kernel=runs)  # an hour old, on this code
        self.ticks(self.kernel)
        self.assertEqual(self.released(), runs)

    def test_the_own_tick_counts_a_review_of_the_code_before_a_report_it_first_saw_after(self):
        before, own = self.released(), self.kernel
        ran = self.own()
        (own / "ceo.py").write_text((own / "ceo.py").read_text() + "\n# New kernel code\n")
        self.g(own, "commit", "-qam", "new kernel code")
        code = self.head(own)
        (own / "results").mkdir()
        (own / "results" / "week-2026-12-20.md").write_text("# Weekly report\n")
        self.g(own, "add", "results")
        self.g(own, "commit", "-qm", "the weekly report")
        self.g(own, "push", "-q", "origin", "main")
        report = self.head(own)
        self.review(own, "001-older", "survives", stamp(-3600), kernel=ran)  # code changed since: other code
        self.ticks(own, times=2)
        self.assertEqual(self.released(), before, "a review of older code released this one")
        self.review(own, "002-code", "survives", stamp(-3600), kernel=code)  # the report's code, before the report
        self.ticks(own)
        released = self.released()  # the commit it runs, or one more report the tick itself committed on main
        self.assertNotEqual(released, before, "a clean review of the same code left released on the old")
        self.assertTrue(ceo_judged._same_code(own, code, released), released)

    def test_a_review_during_which_main_gains_only_a_record_ran_its_code_unchanged(self):
        before, own = self.released(), self.kernel
        code = self.own()
        start = ceo_judged.ran(own)
        (own / "book.jsonl").write_text('{"row": 1}\n')  # a book row lands on main while the review runs
        self.g(own, "add", "book.jsonl")
        self.g(own, "commit", "-qm", "a book row")
        row = self.head(own)
        self.assertEqual(ceo_judged.ran(own, start), {"kernel": code, "kernel_changes": []})
        (own / "ceo.py").write_text((own / "ceo.py").read_text() + "\n# Code that lands mid-review\n")
        self.g(own, "commit", "-qam", "new kernel code")
        moved = self.head(own)
        self.assertEqual(ceo_judged.ran(own, start), {"kernel": code, "kernel_changes": [f"HEAD {moved}"]})
        self.g(own, "reset", "-q", "--hard", row)
        self.g(own, "push", "-q", "origin", "main")
        self.review(own, "001-row", "survives", stamp(-60), **ceo_judged.ran(own, start))
        self.ticks(own)
        self.assertNotEqual(self.released(), before, "a clean review that saw only a book row left released on the old")
        self.assertTrue(ceo_judged._same_code(own, code, self.released()), self.released())

    # 2. Each project using a shared copy gets its own trial before it runs the incoming release.
    def shared(self, mark):
        """A second project, from the first, that runs the same copy and holds mark: its path."""
        self.fetching()
        self.git("add", "ceo.toml")
        self.git("commit", "-qm", "check for releases every pass")
        other = self.tmp / "second-project"
        self.g(self.tmp, "clone", "-q", str(self.repo), str(other))
        (other / mark).touch()
        self.g(other, "add", mark)
        self.g(other, "commit", "-qm", "a project of its own")
        return other

    def test_a_shared_copy_stays_when_another_projects_board_fails_on_the_release(self):
        old, other = self.head(self.kernel), self.shared("extended-board")
        before = self.kernel_ceo(self.kernel, "board", "--name", "second", cwd=other)
        self.assertEqual(before.returncode, 0, before.stdout + before.stderr)
        new = self.in_kernel("ceo.py", TICK_EVERY, "    if args.command == 'board' and Path('extended-board').exists():\n"
                             "        raise SystemExit('extended board cannot load')\n" + TICK_EVERY)
        for repo in (self.repo, other):
            self.ticks(repo)
        self.assertEqual(self.head(self.kernel), old)
        board = self.kernel_ceo(self.kernel, "board", "--name", "second", cwd=other)
        self.assertEqual(board.returncode, 0, board.stdout + board.stderr)
        rows = self.kernel_rows("trial", new[:12], str(other.resolve()))
        self.assertEqual(len(rows), 1, self.kernel_rows())
        self.assertIn("extended board cannot load", rows[0])

    def test_a_shared_copy_tries_the_status_of_a_project_whose_tick_ran_it_and_never_tries_it_again(self):
        old, other = self.head(self.kernel), self.shared("slow-status")
        self.ticks(other)  # its tick runs this copy: it gets a trial too
        new = self.in_kernel("ceo.py", TICK_EVERY, "    if args.command == 'status' and Path('slow-status').exists():\n"
                             "        raise SystemExit('status cannot load')\n" + TICK_EVERY)
        self.ticks(self.repo)
        self.assertEqual(self.head(self.kernel), old)
        self.assertEqual(len(self.kernel_rows("trial", new[:12], "status --json", str(other.resolve()))), 1,
                         self.kernel_rows())
        self.ticks(other, times=2)
        self.assertEqual(self.head(self.kernel), old)
        self.assertEqual([row for row in ceo.events(other)[0] if row["event"] == "kernel"], [], "tried again")

    # 3. A tick that dies in every pass still fetches and moves to the release that mends it.
    def test_a_tick_that_dies_in_every_pass_still_moves_its_copy_on_to_the_release_that_mends_it(self):
        self.fetching()
        line = "                ring(repo, snapshot, cache=cache)  # last: an idle intent's bell counts from its wake"
        broken = self.in_kernel("ceo_tick.py", line, "                raise KeyError('no bell')")
        self.ticks()
        self.assertEqual(self.head(self.kernel), broken)
        self.assertNotEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        self.assertEqual(self.head(self.kernel), broken, "the copy went back")
        mended = self.in_kernel("ceo_tick.py", "                raise KeyError('no bell')", line)
        self.assertNotEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        self.assertEqual(self.head(self.kernel), mended)
        self.ticks()

    # 4. A move leaves the copy where it is when it would write over a local file.
    def test_a_move_that_would_write_over_an_ignored_file_leaves_the_copy_and_says_so_once(self):
        self.fetching()
        (self.pusher / ".gitignore").write_text("mine.toml\n")
        self.g(self.pusher, "add", ".gitignore")
        self.g(self.pusher, "commit", "-qm", "ignore a local file")
        self.g(self.pusher, "push", "-q", "origin", "main", "main:released")
        self.ticks()
        old = self.head(self.kernel)
        (self.kernel / "mine.toml").write_text("mine\n")
        (self.pusher / "mine.toml").write_text("theirs\n")
        self.g(self.pusher, "add", "-f", "mine.toml")  # the release starts to track it
        new = self.push_new()
        self.ticks(times=2)
        self.assertEqual((self.head(self.kernel), (self.kernel / "mine.toml").read_text()), (old, "mine\n"))
        self.assertEqual(len(self.kernel_rows("not moved", new[:12], "mine.toml")), 1, self.kernel_rows())


if __name__ == "__main__":
    unittest.main()
