"""The calm column (app/ui/calm.js) says why a row shows no count: nothing planned, or a kernel copy older than the count;
it counts the asks of an old form on one line of their own; every count carries its unit; each row says how fresh its
board's numbers are; and a built intent says under its row each proof line it waits for. Drawn by Node on status files, with test_calm_column's helpers."""
import unittest

import test_calm_column as column
from test_calm_column import DAY, HOUR, MIN, book, every, feed, intent, need, one, rows, stamp, status, words

OLD, NONE = "not counted: its kernel copy is older than the count", "nothing planned"


def counted(title, **keys):
    """An intent whose merged and planned are exactly keys (a key absent stays absent)."""
    return {**intent(title), **keys}


@unittest.skipUnless(column.NODE, "node is not installed, and the app's column is drawn in it")
class SaysWhy(unittest.TestCase):
    draw = column.Column.draw

    def cells(self, node):
        """The track cell's words (its title too), whether a track is drawn, and the count: a row's percent, a detail's fraction."""
        nc = one(node, "nc")
        count = one(node, "pc") or one(node, "pf")
        return words(nc), nc["attrs"].get("title") if nc else None, bool(one(node, "lb")), words(count)

    def test_a_row_and_a_detail_line_say_why_they_show_no_count(self):
        cases = {"yes": dict(merged=True, planned=4), "text": dict(merged=1, planned="4"), "minus": dict(merged=-1, planned=4),
                 "gone": dict(planned=4), "nil": dict(merged=0, planned=None), "half": dict(merged=1.5, planned=4),
                 "zero": dict(merged=0, planned=0), "both": dict(merged=2, planned=0)}
        files = [status(name, book(intents=[counted(name.title(), **keys)], checked=MIN)) for name, keys in cases.items()]
        html, root = self.draw(feed(*files), open_=list(cases))
        self.assertNotIn("–", html, "a bare dash is drawn")
        want = {name: (NONE, NONE, False, "") if name in ("zero", "both") else (OLD, OLD, False, "") for name in cases}
        self.assertEqual({pr["attrs"]["data-proj"]: self.cells(pr) for pr in every(root, "pr")}, want)
        self.assertEqual([self.cells(di) for di in every(root, "di")], list(want.values()))
        self.assertEqual([words(one(di, "w")) for di in every(root, "di")], ["building"] * len(cases))
        self.assertIsNone(one(root, "hs1"), "the stamp covers rows that show no count")

    def test_a_counted_row_draws_its_track_and_no_why(self):
        root = self.draw(feed(status("p", book(intents=[intent("Live", 1, 3, HOUR)], checked=MIN))), open_=["p"])[1]
        self.assertEqual([self.cells(x) for x in every(root, "pr") + every(root, "di")],
                         [("", None, True, "33%"), ("", None, True, "1/3 orders")])

    def test_every_count_carries_its_unit(self):
        b = book(intents=[intent("Live", 2, 7, HOUR), intent("Done", 4, 4, DAY)], checked=MIN, fixes=(5, 2))
        root = self.draw(feed(status("p", b)), open_=["p"])[1]
        self.assertEqual([(words(one(pr, "pc")), pr["attrs"]["title"]) for pr in every(root, "pr")], [("28%", "Live\n2 of 7 orders")])
        self.assertEqual([(words(one(di, "t")), words(one(di, "pf"))) for di in every(root, "di")],
                         [("Live", "2/7 orders"), ("Done", "4/4 orders"), ("Bug fixes, apart", "5/7 fixes")])
        self.assertEqual([words(b) for b in every(one(root, "di"), "pf")[0]["kids"] if isinstance(b, dict)], ["2"])

    def test_each_row_says_how_fresh_its_board_is_green_then_warm_from_an_hour(self):
        live = book(intents=[intent("Live", 199, 200, HOUR)], checked=MIN)
        cases = ((stamp(30), "under 1 min ago", "fresh"), (stamp(-60), "under 1 min ago", "fresh"), (stamp(HOUR - 1), "59 min ago", "fresh"),
                 (stamp(HOUR), "1 h ago", "warm"), (stamp(DAY - 1), "23 h ago", "warm"), (stamp(DAY), "1 day ago", "warm"),
                 (stamp(2 * DAY + 5 * MIN), "2 days ago", "warm"), (stamp(-61), "clock ahead", "warm"), (None, "no time", "warm"),
                 ("2026-02-30T10:00:00+00:00", "no time", "warm"))
        for time_, said, tone in cases:
            one_ = {**status("p", live), "time": time_}
            self.assertEqual(rows(self.draw(feed(one_))[1]), [("p", "", "99%", said, f"pu {tone}")], time_)
        quarry = status("q", book(intents=[intent("Quarry", 0, 0)], checked=MIN))
        root = self.draw(feed({**quarry, "time": stamp(10 * MIN)}))[1]
        pr = one(root, "pr")
        self.assertEqual(([words(one(pr, c)) for c in ("pn", "nc", "pc", "pu")], pr["attrs"]["title"]),
                         (["q", "nothing planned", "", "10 min ago"], "Quarry"))

    def oldform(self, *files):
        root = self.draw(feed(*files))[1]
        lanes = every(root, "lanes")
        self.assertEqual(len(lanes), 1)
        found = every(root, "oldform")
        self.assertEqual(found, every(lanes[0], "oldform"), "an old-form line outside the lanes")
        if found:
            self.assertIs(lanes[0]["kids"][-1], found[0], "the old-form line is not the lanes' last")
            self.assertEqual((found[0]["tag"], found[0]["attrs"]["class"]), ("p", "glass oldform"))
        return [words(x) for x in found]

    def test_no_ask_of_an_old_form_draws_no_line(self):
        live = [intent("Live", 1, 3, HOUR)]
        self.assertEqual(self.oldform(status("p", book(needs=[need(k, k, DAY) for k in ("try", "taste", "blocker")], intents=live),
                                             asks=[("Q", HOUR, dict(kind="taste"))])), [])

    def test_one_ask_of_an_old_form_is_one_ask(self):
        self.assertEqual(self.oldform(status("p", book(intents=[intent("Live", 1, 3, HOUR)]), asks=[("Which way?", HOUR, {})])),
                         ["1 ask in the old form · p 1"])

    def test_several_asks_are_counted_a_project_at_a_time_in_the_boards_order_and_never_drawn(self):
        live = [intent("Live", 1, 3, HOUR)]
        files = [status("zeta", book(needs=[need("eye", "Look at it", DAY), need("Try", "Capital", DAY)], intents=live)),
                 status("alpha", book(needs=[need("try", "Try it", DAY)], intents=live)),
                 status("mid", book(intents=live), asks=[("Kindless", HOUR, {}), ("Null", HOUR, dict(kind=None)),
                                                         ("Number", HOUR, dict(kind=7))]),
                 status("<b>x</b>", book(needs=[need("toString", "Own", DAY)], intents=live))]
        html, root = self.draw(feed(*files))
        self.assertEqual(self.oldform(*files), ["6 asks in the old form · zeta 2 · mid 3 · <b>x</b> 1"])
        self.assertNotIn("<b>x</b>", html)
        for gone in ("Look at it", "Capital", "Kindless", "Null", "Number", "Own"):
            self.assertNotIn(gone, html)
        self.assertEqual([words(one(ln, "lt")) for ln in every(root, "ln") if one(ln, "lt")], ["Try it"])

    def test_a_built_intent_keeps_its_row_and_says_each_proof_line_it_waits_for_open_or_not(self):
        lines = [dict(key="#q1", line="Bills <add> up", state="failed", mover="ceo", said="3 of 4 & no more"),
                 dict(key="#q2", line="It is fast", state="not yet run", mover="kernel", said=""),
                 dict(key="", line="It reads calmly", state="not yet run", mover="owner", said="")]
        said = ["Till built, not proven: Bills <add> up · waits for the CEO3 of 4 & no more",
                "Till built, not proven: It is fast · waits for the kernel", "Till built, not proven: It reads calmly · waits for the owner"]
        built, moving = {**intent("Till", 5, 5, MIN, state="built"), "unproven": lines}, intent("Later", 1, 4, HOUR)
        for intents, percent, goal in (([built], "100%", "built, not proven"), ([moving, built], "25%", "building")):
            for open_ in ((), ("p",)):
                text, root = self.draw(feed(status("p", book(intents=intents))), open_=open_)
                self.assertEqual(([r[2] for r in rows(root)], [words(one_) for one_ in every(root, "np")]), ([percent], said), open_)
                self.assertNotIn("<add>", text)
            self.assertEqual([words(w) for di in every(root, "di") for w in every(di, "w")][:1], [goal])
        for odd in (None, "x", {}, [], [None, 3, {}, {"line": 4}]):  # a book of another kernel is still read whole
            root = self.draw(feed(status("p", book(intents=[{**built, "unproven": odd}]))), olds=True)[1]
            self.assertEqual((every(root, "np"), [words(q) for q in every(root, "pq")]), ([], ["nothing open"]), odd)
        root = self.draw(feed(status("p", book(intents=[{**built, "unproven": [dict(line="It holds", mover="constructor", said=7)]}]))))[1]
        self.assertEqual([words(one_) for one_ in every(root, "np")], ["Till built, not proven: It holds · waits for the CEO"])


if __name__ == "__main__":
    unittest.main()
