"""Every filer numbers its order by one rule: above all ever filed, and past the numbers filed plans hold (bug 260)."""
import unittest

import ceo_trial
from ceo_records import bug_order
from ceo_train import free_number
from test_ceo import order_text
from test_trial import TrialCase

VERDICT = {"broken": ["500 on /till"], "saw": "Till returned 500.", "proof_cmd": "test -f till-fixed.txt"}


class OrderNumbers(TrialCase):
    def numbers(self):
        """The number each filer takes on main as it is now, each asked alone."""
        base = self.git("rev-parse", "main")
        paths = {"trial": ceo_trial._build_fix_order(self.repo, base, "intents/shop.md", base, VERDICT, True)[0],
                 "bug door": bug_order(self.repo, base, 260, "reproduce")[0]}
        return {filer: int(path.split("/")[1].split("-")[0]) for filer, path in paths.items()}

    def every(self, number):
        self.assertEqual(self.numbers(), {"trial": number, "bug door": number})

    def test_a_retired_drafts_number_is_never_taken_again(self):
        self.shop({"orders/1004-kept.md": order_text("true"), "drafts/orders/1007-idea.md": order_text("true")})
        self.git("rm", "-q", "--", "drafts/orders/1007-idea.md")
        self.git("commit", "-qm", "Drop the draft")
        self.every(1008)

    def test_a_number_only_merge_commits_held_is_never_taken_again(self):
        self.shop({"orders/1004-kept.md": order_text("true")})

        def joined(change):
            self.git("checkout", "-qb", "side")
            self.git("commit", "-q", "--allow-empty", "-m", "side work")
            self.git("checkout", "-q", "main")
            self.git("merge", "-q", "--no-ff", "--no-commit", "side")
            change()
            self.git("commit", "-qm", "Join side")
            self.git("branch", "-qD", "side")

        path = self.repo / "orders/1006-joined.md"

        def add():
            path.write_text(order_text("true"))
            self.git("add", "--", "orders/1006-joined.md")

        joined(add)
        joined(lambda: self.git("rm", "-q", "--", "orders/1006-joined.md"))
        self.assertFalse(path.exists())
        self.every(1007)

    def test_a_plans_unfiled_numbers_wait_for_their_own_orders(self):
        # The plan's lines run past the last order, with a gap: neither line's number nor one below the last is taken.
        self.shop({"orders/1004-kept.md": order_text("true"),
                   "plans/wave.md": "# Wave\n- orders/1005-first.md\n- orders/1008-second.md after 1005\n"})
        self.every(1009)

    def test_an_order_on_disk_alone_holds_its_number(self):
        self.shop({"orders/1004-kept.md": order_text("true")})
        (self.repo / "orders/1010-mine.md").write_text(order_text("true"))
        self.every(1011)
        self.assertEqual(free_number(self.repo, "main"), 1011)


if __name__ == "__main__":
    unittest.main()
