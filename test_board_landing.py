"""A signed map counts verified merges and explicit completion across an order's rounds."""
import json
import unittest

from test_board_map import Board
from test_ceo import order_text
from test_tick import TickCase


class Landing(TickCase, Board):
    def commit(self, message, **written):
        for path, text in written.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def setUp(self):
        super().setUp()
        self.commit("an order family and its signed map", **{
            "orders/001-delivery.md": order_text("test -f delivered"),
            "orders/001-delivery-round-2.md": "ROUND: 2\nREPLACES: orders/001-delivery.md\n"
                                           + order_text("test -f delivered"),
            "plans/delivery.md": "# Delivery\n- orders/001-delivery.md\n",
            "intents/delivery.md": "# Deliver\n\n## Map\n### Delivery\n- plans/delivery.md\n"})
        self.base = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "retained-delivery")
        self.commit("deliver on a retained branch", delivered="Delivered.\n")
        self.merged = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        self.folder = self.run_dir("001-delivery")
        self.folder.mkdir(parents=True)
        (self.folder / "result.json").write_text(json.dumps(dict(
            order="orders/001-delivery.md", state="done", head=self.merged, merged=self.merged)))

    def check_landing(self, merged, landed):
        found = self.board()
        [wave] = found["wave"]["orders"]
        [stage] = found["maps"][0]["stages"]
        [row], [plan] = stage["orders"], stage["plans"]
        self.assertEqual((wave["latest"], wave["merged"]), ("001-delivery-round-2", merged))
        self.assertEqual((row["state"], plan["landed"], stage["state"]),
                         ("landed", 1, "done") if landed else ("queued", 0, "running"))
        self.assertEqual((plan["orders"], plan["cut"]), (1, 0))
        self.assertEqual(stage["done_at"] is not None, merged)

    def test_a_recorded_merge_lands_only_while_either_main_ref_contains_it(self):
        self.check_landing(False, False)
        for ref in ("refs/remotes/origin/main", "refs/heads/main"):
            with self.subTest(ref=ref):
                self.git("update-ref", ref, self.merged)
                self.check_landing(True, True)
                self.git("update-ref", ref, self.base)
                self.check_landing(False, False)

    def test_manual_landing_and_a_picked_mock_still_complete_the_family(self):
        marker = self.repo / ".ceo" / "landed-by-hand" / "001-delivery"
        marker.parent.mkdir()
        marker.touch()
        self.check_landing(False, True)
        marker.unlink()
        (self.folder / "result.json").write_text(json.dumps(dict(
            order="orders/001-delivery.md", state="done", mocks=True, picked="chosen", branch="retained-delivery")))
        self.check_landing(False, True)


if __name__ == "__main__":
    unittest.main()
