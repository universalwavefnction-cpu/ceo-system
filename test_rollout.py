"""A new kernel reaches one project first: released moves from the kernel's own tick only, a copy follows it after
a trial on its own project, and goes back by itself when its project then blocks or fails on it."""
import json
import time
import unittest
from datetime import datetime, timedelta, timezone

import ceo
import ceo_rollout
import test_ceo
import test_kernel_copy


def stamp(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds")


class RolloutBase(test_kernel_copy.KernelCopyBase):
    """What the tests of a kernel copy's rollout share: no test of its own."""
    def kernel_rows(self, *words):
        return [row["sentence"] for row in ceo.events(self.repo)[0]
                if row["event"] == "kernel" and all(word in row["sentence"] for word in words)]

    def released(self):
        return self.g(self.origin, "for-each-ref", "--format=%(objectname)", "refs/heads/released")

    def review(self, repo, slug, verdict, started, reason="", **more):
        folder = repo / ".ceo" / "runs" / slug
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "review.json").write_text(json.dumps({"verdict": verdict, "reason": reason, "started": started,
                                                        "ended": stamp(2), **more}))

    def own(self):
        """The kernel's own project: its tick runs from the kernel clone itself, as on kernel-build."""
        (self.kernel / "ceo.toml").write_text((self.repo / "ceo.toml").read_text())
        (self.kernel / ".gitignore").write_text(".ceo/\nSTATUS.md\n")
        (self.kernel / "orders").mkdir()
        self.g(self.kernel, "add", "ceo.toml", ".gitignore")
        self.g(self.kernel, "commit", "-qm", "project config")
        self.g(self.kernel, "push", "-q", "origin", "main")  # main only: released stays where it was
        return self.head(self.kernel)

    def fetching(self):
        with (self.repo / "ceo.toml").open("a") as toml:
            toml.write("kernel_fetch_minutes = 0\n")
        self.g(self.kernel, "checkout", "-q", "--detach")  # as on a build server
        return self.head(self.kernel)

    def status(self):
        return set(self.g(self.repo, "status", "--porcelain", "--ignored", "-uall", "--", ".", ":!.ceo").splitlines())

    def moved_on(self):
        """The copy, detached at its old commit, moved to a new released commit by one tick: (old, new)."""
        old, new = self.fetching(), self.push_new()
        self.assertEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        self.assertEqual(self.head(self.kernel), new)
        time.sleep(1.1)  # what starts from now on starts after the move
        return old, new

    def tick_stays(self, at, times=2):
        for _ in range(times):
            self.assertEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        self.assertEqual(self.head(self.kernel), at)


class Rollout(RolloutBase):
    def test_a_copy_without_released_on_origin_stays_and_says_so_once(self):
        self.g(self.origin, "update-ref", "-d", "refs/heads/released")
        before = self.head(self.kernel)
        path = self.pusher / "ceo.py"
        path.write_text(path.read_text() + "# only on main\n")
        self.g(self.pusher, "commit", "-qam", "main only")
        self.g(self.pusher, "push", "-q", "origin", "main")
        for _ in range(3):
            self.assertEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        self.assertEqual(self.head(self.kernel), before, "the copy followed main")
        self.assertEqual(len(self.kernel_rows("released")), 1, self.kernel_rows())

    def test_a_copy_follows_released_not_main(self):
        with (self.repo / "ceo.toml").open("a") as toml:
            toml.write("kernel_fetch_minutes = 0\n")
        released = self.released()
        path = self.pusher / "ceo.py"
        path.write_text(path.read_text() + "# only on main\n")
        self.g(self.pusher, "commit", "-qam", "main only")
        self.g(self.pusher, "push", "-q", "origin", "main")
        for _ in range(2):
            self.assertEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        self.assertEqual(self.head(self.kernel), released)
        self.assertEqual(self.kernel_rows(), [])

    def test_the_kernels_own_tick_releases_the_code_it_runs_after_a_review_there_that_did_not_block(self):
        before, runs = self.released(), self.own()
        tick = lambda: self.assertEqual(self.kernel_ceo(self.kernel, "tick", cwd=self.kernel).returncode, 0)
        tick()  # its first pass on this commit: what started before it ran other code
        self.review(self.kernel, "001-old", "survives", stamp(-3600))
        self.review(self.kernel, "002-blocked", "blocked", stamp(5), "the finding replay could not start: no box")
        tick()
        self.assertEqual(self.released(), before, "released moved on a review of older code or a blocked one")
        time.sleep(1.1)
        self.review(self.kernel, "003-new", "fails", stamp(0))
        tick()
        self.assertEqual(self.released(), runs)

    def test_the_kernels_own_tick_never_releases_local_changes_or_a_board_call(self):
        before, _ = self.released(), self.own()
        self.assertEqual(self.kernel_ceo(self.kernel, "tick", cwd=self.kernel).returncode, 0)
        time.sleep(1.1)
        self.review(self.kernel, "001-new", "survives", stamp(0))
        self.assertEqual(self.kernel_ceo(self.kernel, "board", "--name", "k", cwd=self.kernel).returncode, 0)
        (self.kernel / "NOTES.txt").write_text("a local edit\n")
        self.assertEqual(self.kernel_ceo(self.kernel, "tick", cwd=self.kernel).returncode, 0)
        self.assertEqual(self.released(), before)

    def test_a_released_commit_that_fails_a_step_its_old_code_passes_is_refused_once_and_never_tried_again(self):
        old = self.fetching()
        self.assertEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        before = self.status()
        env, log = self.fetch_counter()
        path = self.pusher / "ceo.py"
        path.write_text(path.read_text().replace("\nimport ", "\nimport sys as _s\n_s.exit(7) if _s.argv[1:2] == "
                                                 "['status'] else None\nimport ", 1))
        self.g(self.pusher, "commit", "-qam", "a kernel whose status fails")
        self.g(self.pusher, "push", "-q", "origin", "main", "main:released")
        bad = self.head(self.pusher)
        for _ in range(3):
            self.assertEqual(self.kernel_ceo(self.kernel, "tick", env=env).returncode, 0)
        self.assertEqual(self.head(self.kernel), old)
        rows = self.kernel_rows("trial", bad[:12])
        self.assertEqual(len(rows), 1, self.kernel_rows())
        self.assertIn("status --json` exits 7", rows[0])
        self.assertEqual(ceo_rollout.refused(self.kernel / ".git"), {bad})
        self.assertFalse((self.kernel / ".git" / "ceo-trial").exists(), "the trial's scratch stayed")
        self.assertEqual(self.status(), before, "the trial left something in the project")
        # The trial's own commands fetched nothing: three ticks, three fetches, all by the copy's own tick.
        self.assertEqual(len(log.read_text().splitlines()), 3, log.read_text())

    def test_a_step_that_fails_under_both_kernels_does_not_hold_the_move(self):
        old = self.fetching()
        (self.repo / "gate.sh").write_text("#!/bin/sh\nexit 1\n")
        (self.repo / "gate.sh").chmod(0o755)
        self.git("add", "gate.sh")
        self.git("commit", "-qm", "a gate")
        new = self.push_new()
        self.assertEqual(self.kernel_ceo(self.kernel, "tick").returncode, 0)
        self.assertEqual(self.head(self.kernel), new)
        self.assertNotEqual(old, new)
        self.assertEqual(self.kernel_rows(), [])
        self.assertFalse((self.kernel / ".git" / "ceo-trial").exists())

    def test_a_trial_names_the_project_gate_else_its_newest_merged_orders_done_when(self):
        folder = self.tmp / "checkout"
        folder.mkdir()
        self.assertIsNone(ceo_rollout.project_command(self.repo, folder))
        for name, check in (("001-one.md", "test -f one"), ("002-two.md", "test -f two"), ("003-three.md", "true")):
            (self.repo / "orders" / name).write_text(test_ceo.order_text(check))
        for slug in ("001-one", "002-two"):
            (self.repo / ".ceo" / "runs" / slug).mkdir(parents=True)
            (self.repo / ".ceo" / "runs" / slug / "result.json").write_text(json.dumps({"merged": "abc"}))
        self.assertEqual(ceo_rollout.project_command(self.repo, folder).strip(), "test -f two")
        (folder / "gate.sh").write_text("#!/bin/sh\n")
        self.assertEqual(ceo_rollout.project_command(self.repo, folder), "./gate.sh")

    def test_a_trials_own_commands_never_fetch_try_or_move_a_kernel_copy(self):
        self.fetching()
        new = self.push_new()
        env, log = self.fetch_counter()
        for cmd in (("tick",), ("board", "--name", "trial")):
            done = self.kernel_ceo(self.kernel, *cmd, env={**env, ceo_rollout.TRIAL: "1"})
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotEqual(self.head(self.kernel), new)
        self.assertFalse(log.exists() and log.read_text(), "a trial's command fetched")

    def test_a_review_blocked_because_its_replay_could_not_start_sends_the_copy_back_for_good(self):
        old, new = self.moved_on()
        self.review(self.repo, "001-earlier", "blocked", stamp(-60), "the finding replay could not start: before")
        self.tick_stays(new)  # a review that started before the move ran the old code
        # heal() turns the block into a retry before a pass ends: it still says the replay could not start.
        self.review(self.repo, "002-small", "retry", stamp(0), "the replay sandbox starts again, so the next pass "
                    "runs the review again: the finding replay could not start: the box cannot see the project")
        self.tick_stays(old, times=3)
        rows = self.kernel_rows("went back", new[:12], old[:12])
        self.assertEqual(len(rows), 1, self.kernel_rows())
        self.assertIn("the box cannot see the project", rows[0])
        self.assertIn(new, ceo_rollout.refused(self.kernel / ".git"))
        self.assertFalse((self.kernel / ".git" / "ceo-kernel-watch").exists())

    def test_a_copy_stays_once_its_projects_first_review_there_ends_unblocked(self):
        old, new = self.moved_on()
        self.review(self.repo, "001-api", "blocked", stamp(0), "the reviewer met an api error")  # not an end
        self.tick_stays(new, times=1)
        self.assertTrue((self.kernel / ".git" / "ceo-kernel-watch").exists())
        self.review(self.repo, "002-small", "fails", stamp(0))
        self.tick_stays(new, times=1)
        self.assertFalse((self.kernel / ".git" / "ceo-kernel-watch").exists(), "the watch outlived the first review")
        self.review(self.repo, "003-later", "blocked", stamp(1), "the finding replay could not start: later")
        self.tick_stays(new)
        self.assertEqual(self.kernel_rows(), [])

    def test_a_tick_pass_that_fails_on_the_new_kernel_sends_the_copy_back_and_a_dirty_copy_is_left_alone(self):
        old, new = self.moved_on()
        good = (self.repo / "ceo.toml").read_text()
        (self.repo / "ceo.toml").write_text(good + "this is not toml\n")
        (self.kernel / "NOTES.txt").write_text("a local edit\n")
        self.tick_stays(new, times=1)  # local changes: left alone, as on every move
        self.g(self.kernel, "checkout", "-q", "--", "NOTES.txt")
        self.tick_stays(old, times=1)
        rows = self.kernel_rows("went back", new[:12], old[:12], "a tick pass failed")
        self.assertEqual(len(rows), 1, self.kernel_rows())
        (self.repo / "ceo.toml").write_text(good)
        self.tick_stays(old)
        self.assertEqual(len(self.kernel_rows("went back")), 1)


if __name__ == "__main__":
    unittest.main()
