"""One pass reads the orders once for all its moves, however many reviews failed, and again after it filed a round; the maps
are drawn once a commit; a stop reads finished only when its own order family went on. Scratch projects only."""
import datetime
import unittest
from unittest.mock import patch

import board
import ceo
import ceo_orders
import desk
from test_ceo import order_text
from test_tick import TickCase


class PassReading(TickCase):
    def order(self, name, head=""):
        path = self.repo / "orders" / f"{name}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(order_text("test -f built", title=f"The {name} piece").replace("\n", f"\n{head}\n", 1))

    def failed(self, name, **result):
        """A done run of name whose fresh review failed, or the result given."""
        run = self.run_dir(name)
        run.mkdir(parents=True, exist_ok=True)
        ended = datetime.datetime.now(datetime.timezone.utc).isoformat()
        ceo.write_json(run / "result.json", {"order": f"orders/{name}.md", "title": name, "state": "done", "head": "a" * 40, "ended": ended, **result})
        ceo.write_json(run / "review.json", {"commit": "a" * 40, "verdict": "fails", "ended": ended, "findings": [
            {"counts": True, "claim": "It breaks", "command": "false", "rule": "None"}]})

    def commit_all(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def readings(self, move):
        """How often move, given the pass's cache, reads all orders of any one tree."""
        with patch.object(ceo_orders, "order_snapshot", wraps=ceo_orders.order_snapshot) as read:
            move(self.repo, {})
        trees = [call.args[1] if len(call.args) > 1 else None for call in read.call_args_list]
        return max((trees.count(tree) for tree in trees), default=0)

    def test_more_failed_reviews_add_no_reading_of_the_orders(self):
        def replaced(number):
            self.order(f"{number:03}-built")
            self.order(f"{number:03}-round-2", f"ROUND: 2\nREPLACES: orders/{number:03}-built.md")
            self.failed(f"{number:03}-built")
        replaced(1)
        self.commit_all("one replaced round")
        self.assertEqual(self.readings(ceo.fix_moves), 1)
        for number in range(2, 8):
            replaced(number)
        self.commit_all("six more")
        self.assertEqual(self.readings(ceo.fix_moves), 1, "each failed review read every order again")

    def test_the_move_after_a_filed_round_reads_it(self):
        self.order("001-built")
        self.commit_all("an order")
        self.failed("001-built")
        cache = {}
        self.assertTrue(ceo.order_active(self.repo, "001-built", self.git("rev-parse", "main"), cache=cache))
        ceo.fix_moves(self.repo, cache)
        self.assertTrue((self.repo / "orders" / "001-round-2.md").exists(), "no fix round was filed")
        tip = self.git("rev-parse", "main")
        self.assertFalse(ceo.order_active(self.repo, "001-built", tip, cache=cache), "a reading older than the round this pass filed")
        ceo.fix_moves(self.repo, cache)
        self.assertEqual(self.git("rev-parse", "main"), tip, "the round was filed twice")

    def test_the_maps_are_drawn_once_for_a_commit_and_again_for_the_next(self):
        self.order("001-one", "Serves: intents/shop.md on top")
        for name, text in {"plans/shop.md": "# Shop\n- orders/001-one.md\n", "intents/shop.md": "# Shop\n\n## Map\n### Open\n- plans/shop.md\n",
                           "intents/old.md": "# Old\n", "intents/old.closed": ""}.items():
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text(text)
        self.commit_all("a plan and its intents")
        cache, seen = {}, ceo.open_intents(self.repo)
        main, tree, intents, home = seen
        with patch.object(board, "wave", wraps=board.wave) as drawn:
            first = board.drawing(self.repo, *seen, cache)
            self.assertEqual(board.unfinished(self.repo, main, home, intents, cache, tree), ["intents/shop.md"])
            self.assertIs(board.drawing(self.repo, *seen, cache), first)
            self.assertEqual(drawn.call_count, 1)
            self.assertEqual(sorted(one["intent"] for one in first[0]), ["intents/old.md", "intents/shop.md"])
            self.order("002-two", "Serves: intents/shop.md on top")
            self.commit_all("another order")
            self.assertIn("orders/002-two.md", board.drawing(self.repo, *ceo.open_intents(self.repo), cache)[1]["snapshot"]["orders"])

    def test_a_stop_is_finished_once_its_own_family_went_on_and_never_for_a_namesake(self):
        self.order("001-a-piece")
        self.order("001-b-piece")  # another order that shares the number: no round of the first
        self.order("002-built")
        for name in ("001-a-piece", "001-b-piece", "002-built"):
            self.failed(name)
        self.commit_all("three orders")
        rows = lambda: {one["slug"]: (one["state"], one["detail"]) for one in desk.rows(self.repo)}
        stopped = ("needs attention", "a fresh reviewer found 1 problem")
        self.assertEqual(rows(), dict.fromkeys(("001-a-piece", "001-b-piece", "002-built"), stopped))
        self.order("002-round-2", "ROUND: 2\nREPLACES: orders/002-built.md")
        self.commit_all("a later round")
        self.assertEqual(rows(), {"001-a-piece": stopped, "001-b-piece": stopped,
                                  "002-built": ("finished", "its work went on as orders/002-round-2.md")})
        line = self.ceo("status").stdout
        self.assertIn(" · 2 held", line)


if __name__ == "__main__":
    unittest.main()
