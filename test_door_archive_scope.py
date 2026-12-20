"""A done-when's diff from CEO_ORDER_BASE shows only its order's changes when the door retires main's legacy
drafts/dropped/ archives with the join (bug 242): solo or as riders, and wherever under drafts/dropped/ they lie.
A piece's own deletion or move of an archive stays its own change, and main's later edit of one still leaves."""
import shlex
import unittest

import test_door_rider_base
import test_door_train

ARCHIVE_MODES = '''
elif mode in ("drop-archive", "move-archive"):  # its own file, and the nested archive deleted or the first moved to drafts
    name = os.path.basename(os.getcwd()) + ".txt"
    open(name, "w").write(name + "\\n")
    subprocess.run(["git", "add", name], check=True)
    if mode == "drop-archive":
        subprocess.run(["git", "rm", "-q", "--", "drafts/dropped/2026-12-17/nested brief.md"], check=True)
    else:
        os.makedirs("drafts/orders", exist_ok=True)
        subprocess.run(["git", "mv", "--", "%s", "drafts/orders/%s"], check=True)
    subprocess.run(["git", "commit", "-qm", mode], check=True)
'''
ARCHIVES = ("drafts/dropped/the-board-takes-one-reading-and-says-only-the-owners-words.md",
            "drafts/dropped/2026-12-17/nested brief.md")


ARCHIVE_MODES %= (ARCHIVES[0], ARCHIVES[0].rsplit("/", 1)[1])
MOVED = "drafts/orders/" + ARCHIVES[0].rsplit("/", 1)[1]


class ArchiveScope(test_door_train.Train):
    def setUp(self):
        super().setUp()
        self.stub.write_text(test_door_rider_base.test_door.STUB + test_door_train.MODES + test_door_rider_base.EXTRA_MODES
                             + ARCHIVE_MODES)
        self.probe, self.rows = self.tmp / "probe.py", self.tmp / "rows.jsonl"
        self.probe.write_text(test_door_rider_base.PROBE, encoding="utf-8")

    check = test_door_rider_base.RiderBase.check
    observed = test_door_rider_base.RiderBase.observed

    def drafts_on_origin(self):
        return self.git("--git-dir", str(self.origin), "ls-tree", "-r", "--name-only", "main", "--", "drafts").splitlines()

    def archive_on_main(self):
        for one in ARCHIVES:
            (self.repo / one).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / one).write_text("Supporting detail.\n" * 575)
        (self.repo / "drafts/kept.md").write_text("not an archive\n")
        self.commit_all("Legacy draft archives on main")

    def landed(self, names):
        self.rows.write_text("")  # the door's checks alone
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.states(), dict.fromkeys(names, "MERGED"))
        rows = self.observed()
        self.assertEqual([row["slug"] for row in rows], names)
        for row, name in zip(rows, names):
            self.assertEqual((row["anc"], row["two"], row["three"], row["status"]), (0, [f"{name}.txt"], [f"{name}.txt"], ""), row)
            self.assertTrue(row["env"], row)
        listed = self.git("--git-dir", str(self.origin), "ls-tree", "-r", "--name-only", "main", "--", "drafts")
        self.assertEqual(listed, "drafts/kept.md")

    def test_archives_reaching_main_after_the_review_leave_outside_a_solo_orders_scope(self):
        self.approve([])
        slug = "971-late"
        self.approved(slug, done_when=self.check(slug))
        self.archive_on_main()
        self.landed([slug])

    def test_each_rider_measures_only_its_own_files_while_main_s_archives_leave(self):
        self.approve([])
        self.archive_on_main()
        names = ["981-a", "982-b"]
        for name in names:
            self.approved(name, done_when=self.check(name))
        self.landed(names)

    def test_a_solo_order_s_own_deletion_of_an_archive_stays_in_its_scope_while_main_s_other_archive_leaves(self):
        self.approve([])
        self.archive_on_main()
        slug, want = "971-drop", "971-drop.txt|" + ARCHIVES[1] + "|"
        scope = 'git diff --name-only --no-renames "${CEO_ORDER_BASE:-origin/main}" HEAD -- . ":(exclude)orders/**"'
        self.approved(slug, worker="drop-archive", done_when=f'test "$({scope} | tr "\\n" "|")" = {shlex.quote(want)}')
        door = self.door()
        self.assertEqual((door.returncode, self.states()), (0, {slug: "MERGED"}), door.stdout + door.stderr)
        self.assertEqual(self.drafts_on_origin(), ["drafts/kept.md"])

    def test_a_rider_moves_an_archive_main_still_holds_back_into_drafts_without_a_conflict(self):
        self.approve([])
        self.archive_on_main()
        self.approved("981-a", done_when=self.check("981-a"))
        self.approved("982-move", worker="move-archive", done_when=f"test -f {MOVED} && test ! -e {shlex.quote(ARCHIVES[0])}")
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.states(), {"981-a": "MERGED", "982-move": "MERGED"})
        self.assertEqual(sorted(self.drafts_on_origin()), ["drafts/kept.md", MOVED])

    def test_archives_main_edits_after_the_riders_branched_still_leave_outside_each_rider_s_scope(self):
        self.approve([])
        self.archive_on_main()
        names = ["981-a", "982-b"]
        for name in names:
            self.approved(name, done_when=self.check(name))
        for one in ARCHIVES:
            (self.repo / one).write_text("Shortened.\n" * 12)
        self.commit_all("Main shortens its archives")
        self.landed(names)


    def main_shortens(self):
        for one in ARCHIVES:
            (self.repo / one).write_text("Shortened.\n" * 12)
        self.commit_all("Main shortens its archives after the order branched")

    def test_a_solo_order_s_own_deletion_still_joins_after_main_shortens_that_archive(self):
        self.approve([])
        self.archive_on_main()
        slug, want = "971-drop", "971-drop.txt|" + ARCHIVES[1] + "|"
        scope = 'git diff --name-only --diff-filter=AD --no-renames "${CEO_ORDER_BASE:-origin/main}" HEAD -- . ":(exclude)orders/**"'
        self.approved(slug, worker="drop-archive", done_when=f'test "$({scope} | tr "\\n" "|")" = {shlex.quote(want)}')
        self.main_shortens()
        door = self.door()
        self.assertEqual((door.returncode, self.states()), (0, {slug: "MERGED"}), door.stdout + door.stderr)
        self.assertEqual(self.drafts_on_origin(), ["drafts/kept.md"])

    def test_a_solo_order_s_own_edit_of_an_archive_main_also_shortened_joins_inside_its_scope(self):
        self.approve([])
        self.archive_on_main()
        self.stub.write_text(self.stub.read_text() + f'''
elif mode == "edit-archive":
    open({ARCHIVES[1]!r}, "w").write("Trimmed by the order.\\n")
    subprocess.run(["git", "commit", "-qam", mode], check=True)
''')
        slug, name = "971-edit", shlex.quote(ARCHIVES[1])
        scope = f'git diff --name-only "${{CEO_ORDER_BASE:-origin/main}}" HEAD -- {name}'
        self.approved(slug, worker="edit-archive", done_when=f'test "$({scope})" = {name}')
        self.main_shortens()
        door = self.door()
        self.assertEqual((door.returncode, self.states()), (0, {slug: "MERGED"}), door.stdout + door.stderr)
        self.assertEqual(self.drafts_on_origin(), ["drafts/kept.md"])


if __name__ == "__main__":
    unittest.main()
