"""The door in a sparse checkout."""
import os
from unittest import mock

from ceo import held, wip, worktree
from test_ceo import order_text
from test_door import DoorCase


class Sparse(DoorCase):
    """ceo.toml's [checkout] exclude keeps an evidence folder off every disk the kernel checks a commit
    out on, while git carries it to main."""
    def setUp(self):
        super().setUp()
        (self.repo / "orders" / "proof").mkdir()
        (self.repo / "orders" / "proof" / "shot.png").write_text("evidence no test reads\n")
        self.commit_all("evidence")
        self.seen = self.tmp / "seen"  # what orders/ held on the disk of the reviewer and of the door
        self.seen.mkdir()

    def carry(self, name):
        """Run, review and merge the order name; return what orders/ held on the disk of each checkout
        of it, and what git in its worktree tracks there and finds changed."""
        self.gate(f'ls orders | tr "\\n" " " > "{self.seen}/door"')
        self.commit_order(f"{name}.md", order_text(f"test -f {name}.txt"))
        run = self.ceo("run", f"orders/{name}.md", "--worker", self.model("own"))
        self.assertEqual(run.returncode, 0, run.stderr)
        wt = self.repo / ".ceo" / "wt" / name
        held = {"worktree": " ".join(sorted(path.name for path in (wt / "orders").iterdir())),
                "tracked": self.git("-C", str(wt), "ls-files", "orders/proof"),
                "status": self.git("-C", str(wt), "status", "--porcelain")}
        self.ceo("review", f"orders/{name}.md", "--reviewer",
                 self.model("looks", str(self.seen / "review")))
        self.assertEqual(self.read(name, "review.json")["verdict"], "survives")
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertTrue(self.settled(name))
        return {**held, "review": (self.seen / "review").read_text(),
                "door": (self.seen / "door").read_text().strip()}

    def test_an_excluded_folder_is_on_no_disk_of_the_run_review_or_door_and_main_keeps_it(self):
        with open(self.repo / "ceo.toml", "a") as conf:  # a folder the repository lacks is no error
            conf.write('[checkout]\nexclude = ["orders/proof", "no/such/folder"]\n')
        seen = self.carry("050-sparse")
        self.assertEqual({who: seen[who] for who in ("worktree", "review", "door")},
                         dict.fromkeys(("worktree", "review", "door"), "050-sparse.md"))
        # Kept out of the disk only: git in the worktree still tracks it and misses nothing,
        self.assertEqual((seen["tracked"], seen["status"]), ("orders/proof/shot.png", ""))
        # and main after the merge holds it as it was.
        self.assertEqual(self.on_origin("refs/heads/main:orders/proof/shot.png"),
                         self.git("rev-parse", "HEAD:orders/proof/shot.png"))

    def test_a_folder_is_kept_out_by_its_literal_name_and_no_other(self):
        # Read as a pattern, orders/proof[1] would keep out orders/proof1 and leave itself on disk.
        (self.repo / "orders" / "proof").rename(self.repo / "orders" / "proof[1]")
        (self.repo / "orders" / "proof1").mkdir()
        (self.repo / "orders" / "proof1" / "kept.txt").write_text("not excluded\n")
        with open(self.repo / "ceo.toml", "a") as conf:
            conf.write('[checkout]\nexclude = ["orders/proof[1]"]\n')
        seen = self.carry("050-literal")
        self.assertEqual({who: seen[who] for who in ("worktree", "review", "door")},
                         dict.fromkeys(("worktree", "review", "door"), "050-literal.md proof1"))

    def test_a_single_quoted_exclusion_keeps_its_backslash(self):
        # TOML keeps a single-quoted string as written; read as Python's, \1 would be chr(1).
        (self.repo / "orders" / "proof").rename(self.repo / "orders" / "proof\\1")
        (self.repo / "orders" / "proof1").mkdir()
        (self.repo / "orders" / "proof1" / "kept.txt").write_text("not excluded\n")
        with open(self.repo / "ceo.toml", "a") as conf:
            conf.write("[checkout]\nexclude = ['orders/proof\\1']\n")
        seen = self.carry("050-literal-backslash")
        self.assertEqual({who: seen[who] for who in ("worktree", "review", "door")},
                         dict.fromkeys(("worktree", "review", "door"), "050-literal-backslash.md proof1"))

    def test_without_the_table_every_checkout_holds_the_folder(self):
        seen = self.carry("051-whole")
        self.assertEqual({who: seen[who] for who in ("worktree", "review", "door")},
                         dict.fromkeys(("worktree", "review", "door"), "051-whole.md proof"))

    def test_a_run_cut_off_keeps_what_its_worker_wrote_into_an_excluded_folder(self):
        # git adds a file in a folder a sparse worktree keeps out only when told --sparse.
        with open(self.repo / "ceo.toml", "a") as conf:
            conf.write('[checkout]\nexclude = ["orders/proof"]\n')
        wt, lock = self.tmp / "wt", os.open(self.tmp / "lock", os.O_CREAT | os.O_RDWR)
        self.addCleanup(os.close, lock)
        with mock.patch.dict(os.environ, self.env):  # the scratch git config, not the owner's
            self.assertEqual(worktree(self.repo, wt, "HEAD", "--detach", lock=lock).returncode, 0)
            self.assertFalse((wt / "orders" / "proof").exists())
            (wt / "orders" / "proof").mkdir(parents=True)
            (wt / "orders" / "proof" / "new.png").write_text("the cut-off worker's evidence\n")
            self.assertEqual(wip(wt, lock), "")
        self.assertEqual(self.git("-C", str(wt), "show", "HEAD:orders/proof/new.png"),
                         "the cut-off worker's evidence")
