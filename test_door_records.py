"""The records the door moves to main with a merge."""
import errno
import os
import shlex
import subprocess
import sys

from test_ceo import order_text
from test_door import DoorCase


class RecordsMoved(DoorCase):
    records = ["decisions.md", "IDEAS.md", "LESSONS.md", "STATUS.md", "orders/980-other.md", "orders/980-other.cut",
               "plans/980-wave.md", "bugs/980.md", "results/980-other.md", "intents/980-wave.md", "HANDOFF.md",
               "routines/night-2026-11-30.md"]

    def scene(self, knocked, *, conflict=False, at_push=False, worker=None):
        """A reviewed run, a code change requiring a join, and records arriving during its gate."""
        self.slug = "970-records"
        self.knock, self.knocks = self.tmp / "knock.sh", self.tmp / "knocks"
        paths = shlex.join(knocked)
        self.knock.write_text("set -e\ncd " + shlex.quote(str(self.repo)) + "\n"
                              f'for p in {paths}; do mkdir -p "$(dirname "$p")"; '
                              'echo knocked >> "$p"; done\n'
                              f"git add -- {paths}\ngit commit -qm 'CEO 980-other: wait'\n"
                              "git push -q origin main\n"
                              "git rev-parse HEAD >> " + shlex.quote(str(self.knocks)) + "\n",
                              errors="surrogateescape")
        knock = shlex.join(["sh", str(self.knock)])
        once = shlex.quote(str(self.tmp / "knocked"))
        self.gate("" if at_push else f"if [ ! -e {once} ]; then touch {once}; {knock} || exit 1; fi")
        self.done_marks = self.tmp / "done-when"
        self.commit_order(self.slug + ".md", order_text(
            f"test -f {self.slug}.txt && git rev-parse HEAD >> {shlex.quote(str(self.done_marks))}"))
        worker = worker or self.model("own")
        if conflict:
            worker = shlex.join(["sh", "-c", "cat >/dev/null; mkdir -p results; "
                                 "echo branch > results/980-other.md; "
                                 f"touch {self.slug}.txt; git add results/980-other.md {self.slug}.txt; "
                                 "git commit -qm build"])
        run = self.ceo("run", f"orders/{self.slug}.md", "--worker", worker)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        review = self.ceo("review", f"orders/{self.slug}.md", "--reviewer", self.model("clean"))
        self.assertEqual(review.returncode, 0, review.stdout + review.stderr)
        (self.repo / "palette").write_text("blue\n")
        self.commit_all("code moves main after the review")
        self.done_marks.write_text("")  # count just the door's done-when executions
        return self.main()

    def log(self):
        return (self.run_dir(self.slug) / "door.log").read_text()

    def refused(self, door, repushes=0):
        self.assertEqual(door.returncode, 2, door.stdout + door.stderr)
        self.assertIn("the tested merge was not pushed", door.stdout)
        self.assertEqual(self.server()[0]["state"], "OPEN")
        self.assertNotIn("attention", self.read(self.slug))
        self.assertNotIn("cleared", self.read(self.slug))
        self.assertEqual(self.log().count(": door: push again"), repushes)
        self.assertEqual(self.main(), self.knocks.read_text().split()[-1])

    def test_records_landing_on_main_during_the_gate_merge_once_without_a_second_test(self):
        base = self.scene(self.records)
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertTrue(self.settled(self.slug))
        tested, knocked = self.marks.read_text().split(), self.knocks.read_text().strip()
        self.assertEqual(len(tested), 1)
        self.assertEqual(self.done_marks.read_text().split(), tested)
        self.assertEqual(self.log().count(": door: its done-when block"), 1)
        self.assertEqual(self.on_origin(f"{tested[0]}^2"), base)
        self.assertEqual(self.on_origin(f"{knocked}^"), base)
        self.assertEqual(self.on_origin(f"{self.main()}^1"), knocked)
        self.assertEqual(self.on_origin(f"{self.main()}^2"), tested[0])
        marks = [line for line in self.log().splitlines() if ": door: push again" in line]
        self.assertEqual(len(marks), 1)
        self.assertIn(f"door: push again onto main {knocked}", marks[0])
        for path in self.records:
            self.assertIn(path, marks[0])

    def test_code_or_any_other_path_landing_during_the_gate_defers_the_door_as_today(self):
        for path in ("palette", "README.md", "board/pick.png", "test_other.py", "orders/README.md", "bugs/2/repro.sh",
                     "routines/night.md"):
            with self.subTest(path=path):
                c = RecordsMoved()
                c.setUp()
                self.addCleanup(c.doCleanups)
                base = c.scene(["decisions.md", path])
                c.refused(c.door())
                knocked = c.main()
                self.assertEqual(c.on_origin(f"{knocked}^"), base)
                self.assertEqual(c.on_origin(f"refs/heads/order/{c.slug}"), c.marks.read_text().strip())
                again = c.door()
                self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
                tested = c.marks.read_text().split()
                self.assertEqual(len(tested), 2)
                self.assertEqual(c.done_marks.read_text().split(), tested)
                self.assertEqual(c.on_origin(f"{tested[1]}^2"), knocked)
                self.assertEqual(c.server()[0]["state"], "MERGED")
                self.assertTrue(c.settled(c.slug))

    def test_the_merged_tree_outside_the_record_paths_is_the_tested_joined_tree(self):
        self.scene(self.records)
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        joined, knocked = self.marks.read_text().strip(), self.knocks.read_text().strip()

        def blobs(commit):
            entries = self.git("--git-dir", str(self.origin), "ls-tree", "-rz", commit).split("\0")
            return {path: blob for entry in entries if entry for blob, path in [entry.split("\t", 1)]}

        tested, merged, records = blobs(joined), blobs(self.main()), blobs(knocked)
        self.assertEqual({p: b for p, b in tested.items() if p not in self.records},
                         {p: b for p, b in merged.items() if p not in self.records})
        for path in self.records:
            self.assertEqual(merged[path], records[path])
        changed = self.git("--git-dir", str(self.origin), "diff-tree", "-r", "--name-only",
                           "--no-renames", joined, self.main()).splitlines()
        self.assertEqual(sorted(changed), sorted(self.records))

    def test_a_record_of_this_very_order_or_one_its_branch_also_wrote_defers_the_door(self):
        # A cut of this very order meets the move function before the push: test_door_moves.py.
        base = self.scene(["decisions.md", "results/980-other.md"], conflict=True)
        door = self.door()
        self.refused(door)
        self.assertIn("conflict", door.stdout)
        self.assertEqual(self.on_origin(f"{self.main()}^"), base)
        self.assertEqual(self.on_origin(f"refs/heads/order/{self.slug}"), self.marks.read_text().strip())
        self.assertEqual(len(self.marks.read_text().split()), 1)
        self.assertEqual(self.done_marks.read_text(), self.marks.read_text())

    def test_records_landing_before_every_push_defer_the_door_after_three_repushes(self):
        base = self.scene(["decisions.md"], at_push=True)
        env = {**self.env, "FAKE_GH_BEFORE_MERGE": shlex.join(["sh", str(self.knock)])}
        door = self.door(env=env)
        self.refused(door, repushes=3)
        knocks = self.knocks.read_text().split()
        self.assertEqual(len(knocks), 4)
        self.assertEqual(self.on_origin(f"{knocks[-1]}~4"), base)
        self.assertEqual(self.git("--git-dir", str(self.origin), "show", "main:decisions.md").splitlines(),
                         ["knocked"] * 4)
        self.assertEqual(len(self.marks.read_text().split()), 1)
        self.assertEqual(self.done_marks.read_text(), self.marks.read_text())
        self.assertEqual(self.on_origin(f"refs/heads/order/{self.slug}"), self.marks.read_text().strip())
        again = self.door()
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(len(self.marks.read_text().split()), 2)
        self.assertEqual(self.server()[0]["state"], "MERGED")
        self.assertTrue(self.settled(self.slug))

    def test_a_record_path_with_non_utf8_bytes_merges_and_is_logged_safely(self):
        try:
            with open(os.path.join(os.fsencode(self.tmp), b"\xff"), "wb"):
                pass
        except OSError as why:
            if why.errno != errno.EILSEQ:
                raise
            self.skipTest("the file system refuses non-UTF-8 filenames with EILSEQ")
        path = os.fsdecode(b"results/980-\xff.md")
        self.scene([path])
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertTrue(self.settled(self.slug))
        self.assertIn(ascii(path), self.log())
        changed = subprocess.check_output(["git", "--git-dir", str(self.origin), "diff-tree", "-r",
                                           "--name-only", "--no-renames", "-z",
                                           self.marks.read_text().strip(), self.main()])
        self.assertEqual(changed, os.fsencode(path) + b"\0")

    def test_cr_and_lf_in_record_paths_do_not_alias_in_the_tree_guard(self):
        source, destination = "results/980-x\r.md", "results/980-x\n.md"
        (self.repo / "results").mkdir()
        (self.repo / source).write_text("".join(f"line {i}\n" for i in range(50)))
        self.commit_all("a record whose path contains CR")
        worker = shlex.join(["sh", "-c", "cat >/dev/null; " + shlex.join(["mv", source, destination]) +
                             "; touch 970-records.txt; git add -- results 970-records.txt; "
                             "git commit -qm rename"])
        self.scene([source], worker=worker)
        door = self.door()
        self.refused(door)
        self.assertIn("the merged tree is not the tested tree outside main's moved records", door.stdout)
        self.assertEqual(self.done_marks.read_text(), self.marks.read_text())

    def test_a_conflicting_record_with_non_utf8_bytes_defers_the_door(self):
        try:
            with open(os.path.join(os.fsencode(self.tmp), b"\xff"), "wb"):
                pass
        except OSError as why:
            if why.errno != errno.EILSEQ:
                raise
            self.skipTest("the file system refuses non-UTF-8 filenames with EILSEQ")
        path = b"results/980-\xff.md"
        worker = shlex.join([sys.executable, "-c",
                             "import os, subprocess, sys; sys.stdin.read(); os.mkdir('results'); "
                             f"open({path!r}, 'wb').write(b'branch\\n'); "
                             "open('970-records.txt', 'w').write('built\\n'); "
                             "subprocess.run(['git', 'add', 'results', '970-records.txt'], check=True); "
                             "subprocess.run(['git', 'commit', '-qm', 'build'], check=True)"])
        self.scene([os.fsdecode(path)], worker=worker)
        door = self.door()
        self.refused(door)
        self.assertIn("the records conflict", door.stdout)
