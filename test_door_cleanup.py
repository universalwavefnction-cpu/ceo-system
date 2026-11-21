"""Merge cleanup removes a clean order worktree, and keeps one that holds work saved since the review.
It deletes the order's branch on origin only while that names a commit of the merge: later work stays."""
import os
import shlex
import shutil
import subprocess

from test_door import DoorCase

SLUG = "941-after-review"
REF = f"refs/heads/order/{SLUG}"
LATER = "The only saved copy of a change made after the reviewed commit.\n"


class MergeCleanup(DoorCase):
    def worktree(self):
        """A reviewed order, its worktree clean, as the owner finds it before the door merges."""
        self.reviewed(SLUG)
        wt = self.repo / self.read(SLUG)["worktree"]
        self.assertEqual(self.git("-C", str(wt), "status", "--porcelain", "--untracked-files=all"), "")
        return wt

    def listed(self, wt):
        return str(wt) in self.git("worktree", "list", "--porcelain")

    def branch(self):
        return self.git("for-each-ref", "--format=%(objectname)", f"refs/heads/order/{SLUG}")

    def kept(self, wt, door):
        """The door merged the pull request, took the cleanup again later, and touched nothing here."""
        self.assertEqual(door.returncode, 2, door.stdout + door.stderr)
        self.assertIn("worktree", door.stdout)
        self.assertTrue(self.read(SLUG).get("merged"))
        self.assertNotIn("cleared", self.read(SLUG))
        self.assertTrue(self.listed(wt))
        self.assertTrue(self.branch())

    def settled(self, wt, door):
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertIn("cleared", self.read(SLUG))
        self.assertFalse(wt.exists())
        self.assertFalse(self.listed(wt))

    def test_clean_worktree_is_removed_and_its_branch_with_it(self):
        wt = self.worktree()
        self.settled(wt, self.door())
        self.assertEqual(self.branch(), "")

    def test_tracked_edit_stays_until_the_owner_discards_it(self):
        wt = self.worktree()
        (wt / f"{SLUG}.txt").write_text(LATER)
        self.kept(wt, self.door())
        self.assertEqual((wt / f"{SLUG}.txt").read_text(), LATER)
        self.assertEqual(self.door().returncode, 0)  # the owner has not decided: the door waits, and changes nothing
        self.assertEqual((wt / f"{SLUG}.txt").read_text(), LATER)
        self.git("-C", str(wt), "checkout", "--", f"{SLUG}.txt")
        self.settled(wt, self.door())
        self.assertEqual(self.branch(), "")

    def test_staged_change_stays(self):
        wt = self.worktree()
        (wt / "staged.txt").write_text(LATER)
        self.git("-C", str(wt), "add", "staged.txt")
        self.kept(wt, self.door())
        self.assertEqual((wt / "staged.txt").read_text(), LATER)
        self.assertEqual(self.git("-C", str(wt), "diff", "--cached", "--name-only"), "staged.txt")

    def test_untracked_file_stays(self):
        wt = self.worktree()
        (wt / "next-change.txt").write_text(LATER)
        self.kept(wt, self.door())
        self.assertEqual((wt / "next-change.txt").read_text(), LATER)

    def test_untracked_file_stays_when_git_is_set_not_to_show_it(self):
        wt = self.worktree()
        self.git("config", "status.showUntrackedFiles", "no")
        (wt / "next-change.txt").write_text(LATER)
        self.assertEqual(self.git("-C", str(wt), "status", "--porcelain"), "")  # the setting hides it from a plain status
        self.kept(wt, self.door())
        self.assertEqual((wt / "next-change.txt").read_text(), LATER)

    def test_untracked_file_in_a_new_folder_stays(self):
        wt = self.worktree()
        (wt / "notes" / "deep").mkdir(parents=True)
        (wt / "notes" / "deep" / "next.txt").write_text(LATER)
        self.kept(wt, self.door())
        self.assertEqual((wt / "notes" / "deep" / "next.txt").read_text(), LATER)

    def test_commit_made_after_review_keeps_its_branch(self):
        wt = self.worktree()
        (wt / "next-change.txt").write_text(LATER)
        self.git("-C", str(wt), "add", "next-change.txt")
        self.git("-C", str(wt), "commit", "-qm", "Change after review")
        later = self.git("-C", str(wt), "rev-parse", "HEAD")
        self.assertNotEqual(later, self.read(SLUG)["head"])
        door = self.door()  # nothing is uncommitted: the worktree goes, and the branch, which holds the commit, stays
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertIn("cleared", self.read(SLUG))
        self.assertFalse(wt.exists())
        self.assertEqual(self.branch(), later)

    def test_detached_commit_stays_until_a_branch_retains_it(self):
        wt = self.worktree()
        self.git("-C", str(wt), "checkout", "-q", "--detach")
        (wt / "next-change.txt").write_text(LATER)
        self.git("-C", str(wt), "add", "next-change.txt")
        self.git("-C", str(wt), "commit", "-qm", "Detached change after review")
        later = self.git("-C", str(wt), "rev-parse", "HEAD")
        self.assertEqual(self.git("-C", str(wt), "status", "--porcelain", "--ignored", "-uall"), "")
        self.assertEqual(self.git("for-each-ref", f"--contains={later}"), "")
        self.kept(wt, self.door())
        self.assertEqual(self.door().returncode, 0)
        self.assertNotIn("cleared", self.read(SLUG))
        self.assertTrue(self.listed(wt))
        self.assertEqual(self.git("-C", str(wt), "rev-parse", "HEAD"), later)
        self.assertEqual((wt / "next-change.txt").read_text(), LATER)
        self.git("branch", "saved-later-work", later)
        self.settled(wt, self.door())
        self.assertEqual(self.branch(), "")
        self.assertEqual(self.git("rev-parse", "saved-later-work"), later)
        self.assertEqual(self.git("show", "saved-later-work:next-change.txt"), LATER.strip())

    def test_detached_reviewed_commit_is_removed(self):
        wt = self.worktree()
        self.git("-C", str(wt), "checkout", "-q", "--detach")
        self.settled(wt, self.door())
        self.assertEqual(self.branch(), "")

    def test_ignored_output_does_not_keep_a_worktree(self):
        wt = self.worktree()
        with (self.repo / ".git" / "info" / "exclude").open("a") as exclude:
            exclude.write("build/\n")  # what the project ignores is not work: tests and builds leave it
        (wt / "build").mkdir()
        (wt / "build" / "output.txt").write_text("regenerated by the next build\n")
        self.assertEqual(self.git("-C", str(wt), "status", "--porcelain", "--untracked-files=all"), "")
        self.settled(wt, self.door())

    def test_worktree_git_refuses_to_remove_is_not_deleted_by_hand(self):
        wt = self.worktree()
        self.git("worktree", "lock", str(wt))
        self.kept(wt, self.door())
        self.assertTrue((wt / ".git").is_file())
        self.assertEqual((wt / f"{SLUG}.txt").read_text(), f"{SLUG}.txt\n")
        self.git("worktree", "unlock", str(wt))
        self.assertEqual(self.door().returncode, 0)
        self.assertIn("cleared", self.read(SLUG))
        self.assertFalse(wt.exists())

    def test_directory_that_is_not_a_worktree_is_not_deleted_by_hand(self):
        wt = self.worktree()
        (wt / ".git").unlink()  # what a removal cut off halfway leaves: the files, and no link to the repository
        (wt / "next-change.txt").write_text(LATER)
        door = self.door()
        self.assertEqual(door.returncode, 2, door.stdout + door.stderr)
        self.assertNotIn("cleared", self.read(SLUG))
        self.assertEqual((wt / "next-change.txt").read_text(), LATER)

    def test_worktree_already_gone_is_settled(self):
        wt = self.worktree()
        shutil.rmtree(wt)  # a door cut off after git took the folder: git still lists it until pruned
        self.assertTrue(self.listed(wt))
        self.settled(wt, self.door())
        self.assertEqual(self.branch(), "")


class RemoteBranchCleanup(DoorCase):
    def published(self):
        """A reviewed order whose merge reached origin before its door was killed: what a restart finds."""
        self.reviewed(SLUG)
        killed = self.door(env={**self.env, "FAKE_GH_KILL": f"after:{self.tmp / 'crashed'}"})
        self.assertLess(killed.returncode, 0, killed.stdout + killed.stderr)
        merged = self.read(SLUG)["merge_commit"]
        self.assertEqual((self.main(), self.on_origin(REF)), (merged, merged))
        self.assertNotIn("cleared", self.read(SLUG))
        return merged

    def other_device(self):
        """A clone of origin with a commit on top of the merge, not pushed yet: (folder, commit)."""
        other = self.tmp / "other-device"
        self.git("clone", "-q", str(self.origin), str(other))
        (other / "later-work.txt").write_text(LATER)
        self.git("-C", str(other), "add", "--", "later-work.txt")
        self.git("-C", str(other), "commit", "-qm", "later work")
        return other, self.git("-C", str(other), "rev-parse", "HEAD")

    def holding(self, commit):
        return self.git("--git-dir", str(self.origin), "for-each-ref", f"--contains={commit}",
                        "--format=%(refname)").splitlines()

    def before_delete(self, command):
        """The door's environment, where the first push that deletes a branch runs command just before it."""
        shim, ran = self.tmp / "racebin", self.tmp / "raced"
        shim.mkdir()
        (shim / "git").write_text(
            f'#!/bin/sh\ncase " $* " in *" push "*" --delete "*) if [ ! -e {shlex.quote(str(ran))} ]; then '
            f': > {shlex.quote(str(ran))}; {command}; fi;; esac\nexec '
            f'{shlex.quote(shutil.which("git", path=self.env["PATH"]))} "$@"\n')
        (shim / "git").chmod(0o755)
        return {**self.env, "PATH": f"{shim}{os.pathsep}{self.env['PATH']}"}

    def test_ordinary_cleanup_deletes_the_branch_on_origin(self):
        self.reviewed(SLUG)
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.on_origin(REF), "")
        self.assertIn("cleared", self.read(SLUG))

    def test_restart_deletes_the_unchanged_branch_on_origin(self):
        merged = self.published()
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual((self.on_origin(REF), self.main()), ("", merged))
        self.assertIn("cleared", self.read(SLUG))

    def test_merge_by_the_owner_deletes_the_branch_at_the_reviewed_commit(self):
        result = self.reviewed(SLUG)
        merge = subprocess.run(["gh", "pr", "merge", str(result["pr"]), "--squash", "--match-head-commit",
                                result["head"], "-R", "owner/project"], env=self.env, capture_output=True, text=True)
        self.assertEqual(merge.returncode, 0, merge.stderr)
        self.assertEqual(self.on_origin(REF), result["head"])  # the merge is not the branch's tip: a squash
        self.assertNotEqual(self.main(), result["head"])
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.on_origin(REF), "")
        self.assertIn("cleared", self.read(SLUG))

    def test_work_pushed_after_the_merge_keeps_its_branch_on_origin(self):
        merged = self.published()
        other, later = self.other_device()
        self.git("-C", str(other), "push", "-q", "origin", f"HEAD:{REF}")
        prs = self.server()
        for restart in range(2):  # the second restart finds nothing to settle, and changes nothing
            door = self.door()
            self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
            self.assertEqual(self.on_origin(REF), later)
            self.assertEqual(self.holding(later), [REF])
            self.assertEqual((self.main(), self.server()), (merged, prs))
            self.assertEqual(later in door.stdout, restart == 0, door.stdout)  # told once, as it is kept
        record = self.read(SLUG)
        self.assertEqual(record["merged"], merged)
        self.assertIn("cleared", record)
        self.assertFalse((self.repo / record["worktree"]).exists())

    def test_branch_gone_from_origin_is_settled(self):
        merged = self.published()
        self.git("--git-dir", str(self.origin), "update-ref", "-d", REF)  # a door cut off after it deleted the branch
        for _ in range(2):
            door = self.door()
            self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
            self.assertEqual((self.on_origin(REF), self.main()), ("", merged))
            self.assertIn("cleared", self.read(SLUG))

    def test_work_pushed_while_the_branch_is_deleted_is_not_deleted_with_it(self):
        merged = self.published()
        other, later = self.other_device()
        env = self.before_delete(f"git -C {shlex.quote(str(other))} push -q origin HEAD:{REF}")
        door = self.door(env=env)  # the push lands after the door read the branch, and before it deletes it
        self.assertEqual((self.on_origin(REF), self.main()), (later, merged))
        self.assertEqual(self.holding(later), [REF])
        self.assertIn("not deleted yet", door.stdout)
        self.assertNotIn("cleared", self.read(SLUG))
        door = self.door(env=env)  # the next door reads the newer tip, and leaves it
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.on_origin(REF), later)
        self.assertIn("cleared", self.read(SLUG))
