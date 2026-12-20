"""A kernel copy's rollout, the review of its first run: the kernel's own tick releases a commit a review ran on,
whenever that review started; every project a shared copy runs gets its own trial, in copies of the project; a
project without a gate is tried with its latest merge; any failed pass goes back, until a first review there ended
unblocked; and going back never writes over a file Git does not keep."""
import json
import time
import unittest

import ceo
import ceo_rollout
import test_ceo
import test_rollout
from test_rollout import stamp

NO_REPLAY = "the replay sandbox starts again, so the next pass runs the review again: the finding replay could not start: "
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
        self.assertTrue(ceo_rollout._same_code(own, code, released), released)

    def test_a_review_during_which_main_gains_only_a_record_ran_its_code_unchanged(self):
        before, own = self.released(), self.kernel
        code = self.own()
        start = ceo_rollout.ran(own)
        (own / "book.jsonl").write_text('{"row": 1}\n')  # a book row lands on main while the review runs
        self.g(own, "add", "book.jsonl")
        self.g(own, "commit", "-qm", "a book row")
        row = self.head(own)
        self.assertEqual(ceo_rollout.ran(own, start), {"kernel": code, "kernel_changes": []})
        (own / "ceo.py").write_text((own / "ceo.py").read_text() + "\n# Code that lands mid-review\n")
        self.g(own, "commit", "-qam", "new kernel code")
        moved = self.head(own)
        self.assertEqual(ceo_rollout.ran(own, start), {"kernel": code, "kernel_changes": [f"HEAD {moved}"]})
        self.g(own, "reset", "-q", "--hard", row)
        self.g(own, "push", "-q", "origin", "main")
        self.review(own, "001-row", "survives", stamp(-60), **ceo_rollout.ran(own, start))
        self.ticks(own)
        self.assertNotEqual(self.released(), before, "a clean review that saw only a book row left released on the old")
        self.assertTrue(ceo_rollout._same_code(own, code, self.released()), self.released())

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

    # 3. A trial's commands leave the live project's files and local edits as they are.
    def test_a_refused_trial_leaves_the_live_projects_files_and_edits(self):
        old = self.fetching()
        board = self.repo / "board.json"
        board.write_text('{"screen": "project defaults"}\n')
        self.git("add", "board.json")
        self.git("commit", "-qm", "track the project board settings")
        local = '{"screen": "unsaved project settings"}\n'
        board.write_text(local)
        new = self.in_kernel("ceo.py", TICK_EVERY, "    if args.command == 'board':\n"
                             "        Path('board.json').write_text('{}\\n')\n"
                             "        Path('trial-output.json').write_text('{}\\n')\n"
                             "        raise SystemExit(7)\n" + TICK_EVERY)
        self.ticks()
        self.assertEqual(self.head(self.kernel), old)
        self.assertEqual(len(self.kernel_rows("trial", new[:12], "board")), 1, self.kernel_rows())
        self.assertEqual((board.read_text(), (self.repo / "trial-output.json").exists()), (local, False))

    def test_a_passing_trial_that_writes_and_deletes_leaves_the_live_project_as_it_was(self):
        self.fetching()
        kept = self.repo / "kept.txt"
        kept.write_text("committed\n")
        self.git("add", "kept.txt")
        self.git("commit", "-qm", "a tracked file")
        kept.write_text("a local edit\n")
        self.ticks()  # what any tick leaves
        before, ceo_dir = self.status(), sorted(p.name for p in (self.repo / ".ceo").iterdir())
        new = self.in_kernel("ceo.py", TICK_EVERY, "    if args.command == 'status':\n"
                             "        Path('kept.txt').unlink()\n"
                             "        Path('.ceo', 'trial-note').write_text('x')\n"
                             "        Path('trial-output.json').write_text('{}')\n" + TICK_EVERY)
        self.ticks()
        self.assertEqual(self.head(self.kernel), new, self.kernel_rows())
        self.assertEqual(kept.read_text(), "a local edit\n")
        self.assertFalse((self.repo / "trial-output.json").exists())
        self.assertFalse((self.repo / ".ceo" / "trial-note").exists())
        self.assertEqual(self.status(), before)
        self.assertLessEqual(set(p.name for p in (self.repo / ".ceo").iterdir()) - set(ceo_dir), {"pull.log"})

    # 4. A project without a gate is tried with the done-when of its most recently merged order.
    def merges(self, *slugs, said=None):
        """Merge the orders in turn, each with its own file; said: what a result.json gives instead of the commit."""
        for slug in slugs:
            self.commit_order(slug + ".md", test_ceo.order_text(f"test -f {slug}"))
        for slug in slugs:
            (self.repo / slug).touch()
            self.git("add", slug)
            self.git("commit", "-qm", f"merge {slug}")
            run = self.run_dir(slug)
            run.mkdir(parents=True, exist_ok=True)
            (run / "result.json").write_text(json.dumps({"merged": (said or {}).get(slug, self.head(self.repo))}))
        clone = self.tmp / "clean-project"
        self.g(self.tmp, "clone", "-q", "--branch", "main", str(self.repo), str(clone))
        return ceo_rollout.project_command(self.repo, clone).strip()

    def test_a_project_without_a_gate_is_tried_with_its_newest_merge_not_its_highest_number(self):
        self.fetching()
        self.assertEqual(self.merges("002-merged-first", "001-merged-last"), "test -f 001-merged-last")

    def test_an_unreadable_merge_record_does_not_hide_the_newest_readable_merge(self):
        self.fetching()
        said = {"003-unread": "abc"}
        self.assertEqual(self.merges("002-early", "001-late", "003-unread", said=said), "test -f 001-late")

    # 5. Any failed tick pass under a watched release sends the copy back.
    def failing_pass(self, line, raised):
        old = self.fetching()
        new = self.in_kernel("ceo_tick.py", line, f"                raise {raised}")
        self.ticks()
        self.assertEqual(self.head(self.kernel), new)
        done = self.kernel_ceo(self.kernel, "tick")
        self.assertNotEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.head(self.kernel), old, done.stderr)
        self.assertEqual(len(self.kernel_rows("went back", new[:12], old[:12], "a tick pass failed")), 1,
                         self.kernel_rows())

    def test_a_pass_that_dies_reading_its_stalls_sends_the_copy_back(self):
        self.failing_pass("                spell = idle_spell(repo, snapshot := watch_stalls(repo), time.time())",
                          "RuntimeError('cannot refresh stalls')")

    def test_a_pass_that_dies_ringing_its_bells_sends_the_copy_back(self):
        self.failing_pass("                ring(repo, snapshot)  # last: an idle intent's bell counts from its wake",
                          "KeyError('no bell')")

    # 6. The project's first completed unblocked review on the release ends the watch.
    def test_a_pass_that_fails_after_a_first_review_there_survived_keeps_the_copy(self):
        _, new = self.moved_on()
        self.commit_order("001-small.md")
        self.assertEqual(self.built_and_reviewed(self.kernel)["verdict"], "survives")
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("not valid toml\n")
        done = self.kernel_ceo(self.kernel, "tick")
        self.assertIn("this pass stopped early", done.stderr)
        self.assertEqual(self.head(self.kernel), new, self.kernel_rows("went back"))

    def test_a_first_review_there_that_failed_after_a_stray_block_keeps_the_copy_when_a_pass_then_fails(self):
        _, new = self.moved_on()
        self.review(self.repo, "001-api", "blocked", stamp(0), "the reviewer met an api error")  # not an end
        time.sleep(1.1)
        self.review(self.repo, "002-small", "fails", stamp(0))  # the first end there, though not a pass
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("not valid toml\n")
        for _ in range(2):
            done = self.kernel_ceo(self.kernel, "tick")
            self.assertIn("this pass stopped early", done.stderr)
        self.assertEqual(self.head(self.kernel), new, self.kernel_rows())
        self.assertEqual(self.kernel_rows("went back"), [])

    def test_once_a_first_review_there_ended_unblocked_a_later_block_and_failed_pass_keep_the_copy(self):
        _, new = self.moved_on()
        self.review(self.repo, "001-small", "fails", stamp(0))
        self.tick_stays(new, times=1)
        self.review(self.repo, "001-small", "retry", stamp(1), NO_REPLAY + "the box cannot see the project")
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("not valid toml\n")
        done = self.kernel_ceo(self.kernel, "tick")
        self.assertIn("this pass stopped early", done.stderr)
        self.assertEqual(self.head(self.kernel), new)
        self.assertEqual(self.kernel_rows("went back"), [])

    # 7. Going back keeps local files, and leaves the copy where it is when it would write over one.
    def gone_file(self, name, ignored):
        """The copy moved from a commit that tracks name to one that does not (and ignores it when asked): (old, new)."""
        self.fetching()
        (self.pusher / name).write_text('setting = "default"\n')
        self.g(self.pusher, "add", name)
        self.g(self.pusher, "commit", "-qm", f"ship a tracked {name}")
        self.g(self.pusher, "push", "-q", "origin", "main", "main:released")
        self.g(self.kernel, "fetch", "-q", "origin", "released")
        self.g(self.kernel, "checkout", "-q", "--detach", "FETCH_HEAD")
        old = self.head(self.kernel)
        self.g(self.pusher, "rm", "-q", name)
        if ignored:
            (self.pusher / ".gitignore").write_text(name + "\n")
            self.g(self.pusher, "add", ".gitignore")
        new = self.push_new()
        self.ticks()
        self.assertEqual(self.head(self.kernel), new)
        time.sleep(1.1)
        return old, new

    def test_going_back_after_a_failed_pass_keeps_an_ignored_file_the_old_commit_tracks(self):
        name = "local-settings.toml"
        old, new = self.gone_file(name, ignored=True)
        local = 'setting = "project-specific edit"\n'
        (self.kernel / name).write_text(local)
        self.g(self.kernel, "check-ignore", name)
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("not valid toml\n")
        self.ticks(times=2)
        self.assertEqual((self.kernel / name).read_text(), local, f"going back to {old[:12]} wrote over it")
        self.assertEqual(self.head(self.kernel), new)
        self.assertEqual(len(self.kernel_rows("did not go back", name)), 1, self.kernel_rows())

    def test_going_back_after_a_blocked_replay_keeps_an_untracked_file_the_old_commit_tracks(self):
        name = "notes.md"
        old, new = self.gone_file(name, ignored=False)
        (self.kernel / name).write_text("my notes\n")
        self.review(self.repo, "001-small", "retry", stamp(0), NO_REPLAY + "the box cannot see the project")
        self.tick_stays(new)
        self.assertEqual((self.kernel / name).read_text(), "my notes\n")
        self.assertEqual(len(self.kernel_rows("did not go back", new[:12], old[:12], name)), 1, self.kernel_rows())
        (self.kernel / name).unlink()  # out of the way: it goes back on the next pass
        self.tick_stays(old, times=1)
        self.assertEqual((self.kernel / name).read_text(), 'setting = "default"\n')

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
