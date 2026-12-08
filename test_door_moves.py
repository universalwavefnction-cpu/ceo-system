"""The door's push is the blueprint's move merged (ceo_stage.move): a piece cut, or landed by hand, while its gate ran
no longer stands where that move starts, so the door refuses it before the push, pushes nothing to main and records
nothing, not even a join of main to its branch; its pull request stays open, and the next door leaves it without
testing it again."""
import shlex

from test_ceo import order_text
from test_door import DoorCase

SLUG = "970-cut-while-checked"


class PushIsTheMoveMerged(DoorCase):
    def scene(self, slug, during, code_moves=False):
        """A reviewed piece whose gate, on the joined commit, runs during in the owner's folder; origin's main then."""
        self.gate(f"(cd {shlex.quote(str(self.repo))} && {during}) || exit 1")
        self.reviewed(slug)
        if code_moves:  # main moves after the review, so the door joins it and pushes the join to the order's branch
            (self.repo / "palette").write_text("blue\n")
            self.commit_all("code moves main after the review")
        return self.main()

    def refused(self, slug, standing, move="merged"):
        """The door refuses the move from standing, its branch on origin and its result's joins as they were; a second
        door leaves the piece untested. The commits tested."""
        ref = f"refs/heads/order/{slug}"
        branch, joins = self.on_origin(ref), self.read(slug).get("joins")
        door = self.door()
        said = door.stdout + door.stderr
        self.assertEqual(door.returncode, 2, said)
        self.assertIn(f"ceo: refused: orders/{slug}.md: {move} is no move of the blueprint from {standing}.\n",
                      door.stderr)
        self.assertEqual(self.server()[0]["state"], "OPEN", said)
        self.assertEqual({"merged", "attention", "door_failures", "cleared"} & set(self.read(slug)), set())
        self.assertEqual((self.on_origin(ref), self.read(slug).get("joins")), (branch, joins), said)
        tested = self.marks.read_text().split()
        self.assertEqual(len(tested), 1, said)
        again = self.door()
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(self.marks.read_text().split(), tested)
        return tested

    def test_a_piece_cut_on_disk_while_its_gate_runs_is_not_merged(self):
        base = self.scene(SLUG, f"touch orders/{SLUG}.cut")
        self.refused(SLUG, "cut/none")
        self.assertEqual(self.main(), base)

    def test_a_piece_cut_on_disk_while_its_joined_gate_runs_keeps_its_branch(self):
        base = self.scene(SLUG, f"touch orders/{SLUG}.cut", code_moves=True)
        tested = self.refused(SLUG, "cut/none")
        self.assertEqual(self.main(), base)
        self.assertNotEqual(self.on_origin(f"refs/heads/order/{SLUG}"), tested[0])  # the join tested, never pushed

    def test_a_piece_cut_on_disk_while_its_joined_gate_fails_keeps_no_red(self):
        # Its red, the move RedAlone, is the cut's to supersede: no door failure kept, so no retry counts against it.
        base = self.scene(SLUG, f"touch orders/{SLUG}.cut && false", code_moves=True)
        self.refused(SLUG, "cut/none", "RedAlone")
        self.assertEqual(self.main(), base)

    def test_a_piece_landed_by_hand_while_its_gate_runs_is_not_merged(self):
        base = self.scene(SLUG, f"mkdir -p .ceo/landed-by-hand && touch .ceo/landed-by-hand/{SLUG}")
        self.refused(SLUG, "merged/none")
        self.assertEqual(self.main(), base)

    def test_a_cut_of_this_very_order_landing_on_main_during_the_gate_is_refused_before_the_push(self):
        # Once test_door.RecordsMoved's: the push's rule for records of the order's own number refused it, after a try.
        slug = "970-records"
        base = self.scene(slug, f"echo knocked >> decisions.md && touch orders/{slug}.cut && git add decisions.md "
                                f"orders/{slug}.cut && git commit -qm 'CEO {slug}: cut' && git push -q origin main",
                          code_moves=True)
        tested = self.refused(slug, "cut/none")
        self.assertEqual(self.on_origin(f"{self.main()}^"), base)  # main holds the cut, not a merge
        self.assertNotEqual(self.on_origin(f"refs/heads/order/{slug}"), tested[0])  # the join tested, never pushed
        self.assertNotIn(": door: push again", (self.run_dir(slug) / "door.log").read_text())

    def test_a_piece_cut_while_its_join_reaches_its_branch_is_not_merged(self):
        # The join's push to the order's branch is apart from the push to main: a cut made between them is read again.
        base, ref = self.scene(SLUG, "true", code_moves=True), f"refs/heads/order/{SLUG}"
        git, cut = self.tmp / "fakebin" / "git", shlex.quote(str(self.repo / "orders" / f"{SLUG}.cut"))
        fixture = shlex.quote(str(git.rename(git.with_name("fixture-git"))))
        git.write_text(f'#!/bin/sh\nmain=no order=no\nfor arg do\n    case "$arg" in *:refs/heads/main) main=yes ;; '
                       f'*:{ref}) order=yes ;; esac\ndone\nif [ "$1/$main/$order" = push/no/yes ]; then\n'
                       f'    {fixture} "$@" || exit\n    exec touch {cut}\nfi\nexec {fixture} "$@"\n')
        git.chmod(0o755)
        door = self.door()
        said = door.stdout + door.stderr
        self.assertEqual(door.returncode, 2, said)
        self.assertIn(f"ceo: refused: orders/{SLUG}.md: merged is no move of the blueprint from cut/none.\n", door.stderr)
        self.assertNotEqual(self.on_origin(ref), self.read(SLUG)["head"], said)  # the join reached its branch first
        self.assertEqual((self.main(), self.server()[0]["state"]), (base, "OPEN"), said)
        self.assertEqual({"merged", "attention", "door_failures", "cleared"} & set(self.read(SLUG)), set())
        again = self.door()
        self.assertEqual((again.returncode, len(self.marks.read_text().split())), (0, 1), again.stdout + again.stderr)

    def named_apart(self, gate=""):
        """A reviewed piece whose file name its slug does not spell (slugify folds the double hyphen); its .cut."""
        stem, slug = "971-two--words", "971-two-words"
        cut = self.repo / "orders" / f"{stem}.cut"
        self.gate(gate and f"{gate} {shlex.quote(str(cut))}")
        self.commit_order(f"{stem}.md", order_text(f"test -f {slug}.txt"))
        for action, option, model in (("run", "--worker", "own"), ("review", "--reviewer", "clean")):
            ran = self.ceo(action, f"orders/{stem}.md", option, self.model(model))
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        return cut

    def test_a_cut_made_before_the_door_is_found_by_the_order_file_the_records_name(self):
        self.named_apart().touch()
        base, door = self.main(), self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertFalse(self.marks.exists())  # not even tested, so it holds up no later piece
        self.assertEqual((self.main(), self.server()[0]["state"]), (base, "OPEN"))

    def test_a_cut_made_during_the_gate_is_found_by_the_order_file_the_records_name(self):
        self.named_apart("touch")
        base, door = self.main(), self.door()
        self.assertEqual(door.returncode, 2, door.stdout + door.stderr)
        self.assertIn("ceo: refused: orders/971-two--words.md: merged is no move of the blueprint from cut/none.\n",
                      door.stderr)
        self.assertEqual((self.main(), self.server()[0]["state"]), (base, "OPEN"))
