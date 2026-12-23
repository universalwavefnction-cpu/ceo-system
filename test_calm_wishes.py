"""His words beside what was built, in the calm column (app/ui/calm.js): a try whose intent carries his wishes folds behind
Try, and opened it shows each wish whole and escaped with its answer, and never another intent's. Drawn by Node with
test_calm_column's helpers. And in the kernel: what answers each line of `## His words`, and what an open one holds back."""
import json
import unittest
from datetime import datetime, timezone

import test_book_close
import test_calm_column as column
from test_book_close import order
from test_calm_column import HOUR, book, every, feed, intent, need, one, status, words
from test_ceo import hand
from tools import glance


@unittest.skipUnless(column.NODE, "node is not installed, and the app's column is drawn in it")
class Wishes(unittest.TestCase):
    draw = column.Column.draw

    def test_a_try_with_wishes_folds_behind_try_and_shows_them_whole_and_escaped_when_opened(self):
        wishes = [dict(said='Show <b>"Total"</b> & cents', answered=True, answer="built: Receipt <sum> (its proof passed)"),
                  dict(said="Add balloons", answered=True, answer='left out: calm look, "no balloons"')]
        other = [dict(said="Other intent wish", answered=True, answer="built: Other step (no proof of it ran)")]
        b = book(needs=[need("try", "Till — ready for you to try: open ./till", HOUR, intent="intents/till.md")],
                 intents=[intent("Till", 1, 1, HOUR, state="built", wishes=wishes),
                          intent("Other", 1, 1, HOUR, state="built", wishes=other)])
        closed_html, closed_root = self.draw(feed(status("p", b)))
        lk = one(one(closed_root, "lanes"), "lk")
        self.assertEqual((lk["tag"], lk["attrs"].get("aria-expanded")), ("button", "false"), "single try with wishes did not fold")
        self.assertNotIn("Receipt", closed_html, "wishes showed before pressing Try")
        open_html, open_root = self.draw(feed(status("p", b)), lanes=["try"])
        self.assertEqual(one(one(open_root, "lanes"), "lk")["attrs"].get("aria-expanded"), "true")
        self.assertEqual([words(w) for w in every(open_root, "wi")],
                         ['Show <b>"Total"</b> & cents — built: Receipt <sum> (its proof passed)',
                          'Add balloons — left out: calm look, "no balloons"'])
        self.assertNotIn('<b>"Total', open_html)
        self.assertNotIn("<sum>", open_html)
        self.assertNotIn("Other intent wish", open_html)
        for odd in (None, "bad", {}, [None, 7, {"said": 1, "answer": "x"}]):
            bad_b = book(needs=[need("try", "Till — ready for you to try: open ./till", HOUR, intent="intents/till.md")],
                         intents=[intent("Till", 1, 1, HOUR, state="built", wishes=odd)])
            _, r = self.draw(feed(status("p", bad_b)), lanes=["try"])
            self.assertEqual(every(r, "wi"), [], odd)


class HisWords(test_book_close.TickCase):
    file, land, show, pass_trial, use, book = (vars(test_book_close.Close)[name] for name in ("file", "land", "show", "pass_trial", "use", "book"))

    def test_his_words_edge_cases_and_clearing_on_hand_close(self):
        doc = ("# Edge\n\n## His words\n- \"above map ignored\"\n\n## Map\n### Now\n- plans/edge.md — edge\n"
               "  - Step one #p1\n  - Dup a #dup\n  - Dup b #dup\n  - ~~Cut step~~ #d1\n- Stage proof #q1\n\n"
               "## His words\n"
               '- "press "Pay" now" #p1\n'
               '- "bad proof key" #q1\n'
               '- "dup key" #dup\n'
               '- "punct reason" — left out: ... ²\n'
               '- "   " #p1\n'
               "plain line\n\n"
               "## Notes\n- not a wish\n")
        self.file({"intents/edge.md": doc, "plans/edge.md": "# Edge\n- orders/001-one.md\n",
                   "orders/001-one.md": order("Step one", "intents/edge.md #p1 finishes")})
        self.idle_tick()
        wishes = self.book()["book"]["intents"][0]["wishes"]
        self.assertEqual([(w["said"], w["answered"]) for w in wishes], [
            ('press "Pay" now', True), ("bad proof key", False), ("dup key", False),
            ("punct reason", False), ('- "   " #p1', False), ("plain line", False),
        ])
        self.assertNotIn("above map ignored", json.dumps(wishes))
        self.assertNotIn("not a wish", json.dumps(wishes))
        self.assertIn("#q1", wishes[1]["answer"])
        self.assertIn("#dup", wishes[2]["answer"])
        status_text = (self.repo / "STATUS.md").read_text()
        for phrase in ("bad proof key", "dup key", "punct reason", "plain line"):
            self.assertIn(phrase, status_text)
        self.assertNotIn('press "Pay" now', status_text)
        # Closing the only open intent by hand clears its unanswered wish lines on the next tick.
        self.file({"intents/edge.closed": "Closed by hand.\n"}, "close edge by hand")
        self.idle_tick()
        self.assertNotIn("intents/edge.md", (self.repo / "STATUS.md").read_text())

    def test_a_built_intent_says_on_both_pages_each_line_of_his_words_it_waits_for_and_closes_after_the_last_answer(self):
        # shop: a dropped step, an empty reason and a step that does not exist, beside a proof line not yet run and an unkeyed
        # step; gone: every step dropped, so nothing of it is counted.
        shop = ("# Shop\n\n## Map\n### Now\n- plans/shop.md — shop\n  - The till #p1\n  - ~~A song~~ #d1\n- It adds up #q1\n\n## His words\n"
                '- "a till" #p1\n- "let it <b>sing</b>" #d1\n- "a door" — left out: \n- "make it purple" #p9\n')
        gone = '# Gone\n\n## Map\n### Now\n- plans/gone.md — gone\n  - ~~A kite~~ #k1\n\n## His words\n- "a kite for Sunday" #k1\n'
        files = {"intents/shop.md": shop, "plans/shop.md": "# Shop\n- orders/001-till.md\n", "intents/gone.md": gone,
                 "orders/001-till.md": order("The till", "intents/shop.md #p1 finishes")}
        self.file(files)
        self.land("001-till")
        proof = "Shop built, not proven: It adds up · waits for the CEO"
        kite = "Gone built, not proven: a kite for Sunday · waits for the CEO"
        rest = ["Shop built, not proven: let it <b>sing</b> · waits for the CEO",
                "Shop built, not proven: a door · waits for the CEO",
                "Shop built, not proven: make it purple · waits for the CEO"]

        def said():  # what each page says a built intent waits for: the phone's, and the app's where Node draws it
            board = self.book()
            html = glance.page([("x.json", json.dumps(board))], datetime.now(timezone.utc), "")
            self.assertNotIn("<b>sing", html)
            seen = [" ".join(column.words(p).split()) for p in column.every(column.Tree(html).root, "np")]
            if column.NODE:
                html, root = column.Column.draw(self, column.feed(board))
                self.assertNotIn("<b>sing", html)
                self.assertEqual([" ".join(column.words(p).split()) for p in column.every(root, "np")], seen, "the two pages differ")
            return seen

        self.idle_tick()
        self.assertEqual(said(), [kite, proof, *rest])
        self.assertEqual((self.show("intents/shop.closed"), self.show("intents/gone.closed")), (None, None))
        self.assertIn("has words of his with no answer", self.ceo(*hand(self, "Try it", "--intent", "intents/shop.md")).stderr)
        self.assertEqual(self.ceo("proof", "intents/shop.md", "#q1", "true").returncode, 0)
        self.assertEqual(said(), [kite, *rest], "a proof line that passed took his words with it")
        unkeyed = shop.replace("  - The till #p1\n", "  - The till #p1\n  - A step with no key\n")
        self.file({"intents/shop.md": unkeyed}, "an unkeyed step")
        self.assertEqual(said()[-3:], rest, "a step with no key silenced his words")
        shop = shop.replace("sing</b>\" #d1", "sing</b>\" — left out: he dropped it").replace("left out: \n", "left out: later\n")
        self.file({"intents/shop.md": shop, "intents/gone.md": gone.replace("Sunday\" #k1", "Sunday\" — left out: no wind")}, "all but one")
        self.pass_trial("intents/shop.md")
        self.idle_tick()
        self.assertEqual((said(), self.show("intents/shop.closed")), (rest[2:], None))
        self.assertIsNotNone(self.show("intents/gone.closed"), "an intent all dropped stayed open once his words were answered")
        self.file({"intents/shop.md": shop.replace("#p9", "#p1")}, "the last one answered")
        self.assertEqual(said(), ["Shop built, not proven: its CEO has not used this build yet · waits for the CEO"], "an answered line is still waited for")
        self.pass_trial("intents/shop.md")
        self.use("intents/shop.md")
        self.assertEqual(said(), [])
        self.idle_tick()
        self.assertIsNotNone(self.show("intents/shop.closed"), "it did not close after its last line was answered and its CEO used it")


if __name__ == "__main__":
    unittest.main()
