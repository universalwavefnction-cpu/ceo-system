"""The kernel's size: what is counted, the number the merge door holds it at, and that a repository without one is held to nothing."""
import json
import os
import shlex
import sys
import unittest

import ceo_scale
from test_ceo import order_text
from test_door import DoorCase

# The scenes' worker: does to its worktree what its argument, a JSON object, says, and commits it.
WORK = r'''
import json, os, shutil, subprocess, sys
sys.stdin.read()
do, slug = json.loads(sys.argv[1]), os.path.basename(os.getcwd())
open(slug + ".txt", "w").write(slug)
if "undo" in do:
    subprocess.run(["git", "revert", "--no-edit", "-X", "theirs", "-m", "1", do["undo"]], check=True, stdout=sys.stderr)
for kind, name in (("add", "new_"), ("tests", "test_")):
    if kind in do:
        open(name + slug.replace("-", "_") + ".py", "w").write("x = 1\n" * do[kind])
if "cut" in do:
    kept = open(do["from"]).read().splitlines(True)[do["cut"]:]
    open(do["from"], "w").write("".join(kept))
if "number" in do:
    os.unlink("code-lines.txt")
    if do["number"] == "a folder":
        os.mkdir("code-lines.txt")
        open("code-lines.txt/note", "w").write("mine\n")
    elif do["number"] != "gone":
        open("code-lines.txt", "w").write(do["number"])
if "own" in do:
    path = f"orders/{slug}.md"
    text = open(path).read()
    open(path, "w").write(text.replace("\n## Goal", do["own"] + "\n## Goal", 1))
subprocess.run(["git", "add", "-A"], check=True)
subprocess.run(["git", "commit", "-qm", slug], check=True)
'''


class Scale(DoorCase):
    def test_only_the_top_folders_own_code_counts_on_disk_and_in_a_commit(self):
        for name in ("app.py", "test_big.py", "private_words.py", "ears/e.py", "tools/t.py"):
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text("x = 1\n\n" * 15)
        os.symlink(self.repo / "test_big.py", self.repo / "linked.py")
        self.assertEqual(ceo_scale.count(self.repo), 30)
        self.commit_all("code")
        self.assertEqual(ceo_scale.count(self.repo, "HEAD"), 30)

    def test_a_count_git_could_not_finish_is_refused_and_never_taken_for_a_small_kernel(self):
        with self.assertRaisesRegex(ceo_scale.Refused, "could not be counted"):
            ceo_scale.count(self.repo, "no-such-commit")

    def test_status_and_board_hold_the_count_against_the_number_and_say_nothing_without_one(self):
        (self.repo / "app.py").write_text("x = 1\n" * 25)
        with (self.repo / "ceo.toml").open("a") as config:  # a host's old option holds nothing any more, and stops nothing
            config.write('code_limit = 0\ncode_limit_serves = "intents/keep.md #k1 part"\n')
        self.commit_all("no number")
        self.assertNotIn("code", json.loads(self.ceo("status", "--json").stdout))
        for text, limit in (("20\n", 20), ("1,200\n", 25), ("", 25)):
            with self.subTest(text=text):
                (self.repo / ceo_scale.NUMBER).write_text(text)
                self.assertIn(f"code 25 / {limit} lines", self.ceo("status").stdout)
                status = json.loads(self.ceo("status", "--json").stdout)
                self.assertEqual(status["code"], {"lines": 25, "limit": limit})
                self.assertEqual(json.loads(self.ceo("board", "--name", "repo").stdout)["status"], status)

    def test_a_tick_over_the_number_files_nothing(self):
        (self.repo / "app.py").write_text("x = 1\n" * 25)
        (self.repo / ceo_scale.NUMBER).write_text("20\n")
        self.commit_all("over the number by hand")
        before, worker = self.main(), shlex.join([sys.executable, "-B", "-c", "import sys; sys.exit(1)"])
        tick = self.ceo("tick", "--worker", worker, "--reviewer", self.model("clean"))
        self.assertEqual((tick.returncode, self.main()), (0, before), tick.stdout + tick.stderr)


class Held(DoorCase):
    """Orders built, reviewed and merged by the real door, in a repository of 400 code lines that keeps their number."""
    def setUp(self):
        super().setUp()
        self.work = self.tmp / "work.py"
        self.work.write_text(WORK)
        with (self.repo / "ceo.toml").open("a") as config:
            config.write('round_cap = 2\nceo = ""\n')
        for name in "abcd":
            (self.repo / f"pad_{name}.py").write_text("".join(f"{name}{i} = 1\n" for i in range(100)))
        (self.repo / ceo_scale.NUMBER).write_text("400\n")
        self.commit_all("400 lines")

    def show(self, path):
        return self.git("--git-dir", str(self.origin), "show", f"main:{path}")

    def on_main(self, name):
        return name in self.git("--git-dir", str(self.origin), "ls-tree", "--name-only", "main").split()

    def piece(self, slug, header="", check="", **do):
        """An order filed on main, built and approved: it waits for the door."""
        text = order_text(f"test -f {slug}.txt{check}")
        self.commit_order(f"{slug}.md", text.replace("\n\n## Goal", f"\n{header}\n\n## Goal", 1))
        run = self.ceo("run", f"orders/{slug}.md", "--worker", shlex.join([sys.executable, str(self.work), json.dumps(do)]))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean"))
        self.assertEqual(self.read(slug, "review.json").get("verdict"), "survives")

    def lands(self, *slugs, number, lines=None):
        """One pass of the door lands them all, and leaves main with this number, and with as many code lines."""
        done = self.door()
        for slug in slugs:
            self.assertTrue(self.on_main(f"{slug}.txt"), f"{slug} did not land: {done.stdout}{done.stderr}")
        self.assertEqual(self.show(ceo_scale.NUMBER).strip(), str(number))
        self.git("fetch", "-q", "origin", "main")
        self.assertEqual(ceo_scale.count(self.repo, "refs/remotes/origin/main"), number if lines is None else lines)

    def refused(self, slug, count, number, more, door=True):
        """The door's pass (made already, not door) refuses it as a rule of the gate, in one sentence with the figures, and its
        one retry too: from there it takes today's road, a failed review's fix round."""
        done = self.door() if door else None
        self.assertFalse(self.on_main(f"{slug}.txt"), f"{slug} landed")
        failures = self.read(slug).get("door_failures") or [{}]
        self.assertEqual(failures[0].get("cause"), "gate-rule", (failures, done and done.stdout + done.stderr))
        rule = failures[0]["evidence"]["rule"]
        self.assertEqual(len(rule.splitlines()), 1)
        self.assertIn(f"leave the kernel at {count:,} lines of code, and code-lines.txt holds it at {number:,}: "
                      f"take out at least {more:,} more", rule)
        self.door()
        self.assertFalse(self.on_main(f"{slug}.txt"), f"{slug} landed on its retry")
        self.assertEqual(self.read(slug, "review.json").get("verdict"), "fails")

    def test_as_much_out_as_in_lands_more_is_refused_and_less_lowers_the_number_in_the_same_merge(self):
        self.piece("101-swap", add=30, cut=30, tests=80, **{"from": "pad_a.py"})
        self.lands("101-swap", number=400)
        self.piece("102-more", add=12)
        self.refused("102-more", 412, 400, 12)
        own = ' && test -z "$(git diff --name-only "${CEO_ORDER_BASE:-HEAD}" HEAD -- code-lines.txt)"'
        self.piece("103-less", check=own, cut=25, **{"from": "pad_b.py"})
        self.lands("103-less", number=375)

    def test_a_revert_brings_neither_the_old_number_nor_a_conflict_over_it(self):
        self.piece("101-less", cut=25, **{"from": "pad_b.py"})
        self.lands("101-less", number=375)
        less = self.main()
        self.piece("102-undo", header="Raises: 25 lines, what 101 took out was needed", undo=less)
        (self.repo / "pad_c.py").write_text("c = 1\n" * 95)  # main's number moves again before the revert's turn
        (self.repo / ceo_scale.NUMBER).write_text("370\n")
        self.commit_all("five lines less by hand")
        self.lands("102-undo", number=395)

    def test_pieces_in_one_check_are_weighed_together_and_only_the_one_too_big_is_refused(self):
        self.piece("201-more", add=20)
        self.piece("202-less", cut=20, **{"from": "pad_a.py"})
        self.lands("201-more", "202-less", number=400)
        self.piece("203-swap", add=5, cut=5, **{"from": "pad_b.py"})
        self.piece("204-more", add=9)
        self.lands("203-swap", number=400)
        self.refused("204-more", 409, 400, 9, door=False)

    def test_small_fixes_share_one_room_that_no_other_piece_uses_and_that_ends(self):
        self.piece("301-bug-7-fix", add=6)
        self.lands("301-bug-7-fix", number=400, lines=406)
        self.piece("302-bug-8-fix", add=30)
        self.piece("303-more", add=3)  # a rider beside it
        self.lands("302-bug-8-fix", number=400, lines=436)
        self.refused("303-more", 439, 400, 3, door=False)
        self.piece("304-bug-9-reproduce", add=2)
        self.refused("304-bug-9-reproduce", 438, 400, 2)
        self.piece("305-bug-9-fix", add=6)
        self.refused("305-bug-9-fix", 442, 400, 2)
        self.commit_order("306-bug-10-fix.md", order_text("true"))
        self.piece("306-round-2", header="ROUND: 2\nREPLACES: orders/306-bug-10-fix.md", add=3)
        self.lands("306-round-2", number=400, lines=439)
        self.piece("307-swap", add=4, cut=4, **{"from": "pad_a.py"})
        self.lands("307-swap", number=400, lines=439)

    def test_the_filed_orders_raise_and_its_reason_let_it_and_its_rounds_bring_that_much(self):
        self.piece("401-worth", header="Raises: 50 lines, he can undo a press", add=45)
        self.lands("401-worth", number=445)
        self.piece("402-after", add=5)  # what the raise left over is nobody's
        self.refused("402-after", 450, 445, 5)
        text = order_text("true").replace("\n\n## Goal", "\nRaises: 10 lines, a name on each line he reads\n\n## Goal", 1)
        self.commit_order("403-round.md", text)
        self.piece("403-round-2", header="ROUND: 2\nREPLACES: orders/403-round.md", add=10)
        self.lands("403-round-2", number=455)
        self.piece("404-over", header="Raises: 1 line, one more", add=3)
        self.refused("404-over", 458, 455, 2)
        self.piece("405-mute", header="Raises: 50 lines", add=7)
        self.refused("405-mute", 462, 455, 7)

    def test_what_a_branch_writes_in_the_number_or_in_its_own_order_counts_for_nothing(self):
        self.piece("501-sly", number="900\n", add=8)
        self.refused("501-sly", 408, 400, 8)
        self.piece("502-own-word", own="Raises: 50 lines, its builder wants it\n", add=9)
        self.refused("502-own-word", 409, 400, 9)
        swap = {"add": 2, "cut": 2, "from": "pad_a.py"}
        for slug, wrote in (("503-idle", "900\n"), ("504-gone", "gone"), ("505-folder", "a folder")):
            with self.subTest(wrote=wrote):
                self.piece(slug, number=wrote, **swap)
                self.lands(slug, number=400)

    def test_a_main_pushed_by_hand_over_its_number_still_takes_what_adds_nothing(self):
        (self.repo / "by_hand.py").write_text("x = 1\n" * 60)
        self.commit_all("60 lines by hand")
        self.piece("601-swap", add=4, cut=4, **{"from": "pad_a.py"})
        self.lands("601-swap", number=400, lines=460)
        self.piece("602-more", add=3)
        self.refused("602-more", 463, 400, 3)

    def test_a_number_nobody_can_read_holds_the_code_at_what_main_has_and_is_written_anew(self):
        for n, slip in enumerate(("4oo\n", "", "400 lines\n")):
            with self.subTest(slip=slip):
                self.piece(f"70{n}-swap", number="7\n", add=2, cut=2, **{"from": "pad_a.py"})  # built before the slip
                (self.repo / ceo_scale.NUMBER).write_text(slip)
                self.commit_all("a slip of the hand")
                self.lands(f"70{n}-swap", number=400)
        self.git("pull", "-q", "--ff-only", "origin", "main")
        (self.repo / ceo_scale.NUMBER).write_text("")
        self.commit_all("one more slip")
        self.piece("709-more", add=5)
        self.refused("709-more", 405, 400, 5)

    def test_a_repository_without_a_number_is_held_to_nothing_and_gets_none(self):
        (self.repo / ceo_scale.NUMBER).unlink()
        self.commit_all("another project")
        self.piece("801-page", add=250)
        self.assertEqual(self.door().returncode, 0)
        self.assertTrue(self.on_main("801-page.txt"))
        self.assertFalse(self.on_main(ceo_scale.NUMBER))


if __name__ == "__main__":
    unittest.main()
