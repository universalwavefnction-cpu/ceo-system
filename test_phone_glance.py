"""tools/glance.py's page, pure, over made-up boards: the three kinds pooled into lanes, one bar a project, one stamp."""
import html.parser, json, re, unittest
from datetime import datetime, timezone

from pathlib import Path

from tools import glance

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def at(minutes):
    return datetime.fromtimestamp(NOW.timestamp() - minutes * 60, timezone.utc).isoformat()


class Parts(html.parser.HTMLParser):
    """Each element's class, attributes and folded text, in document order."""
    def __init__(self, text):
        super().__init__()
        self.open, self.all = [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        one = {"tag": tag, "attrs": dict(attrs), "text": ""}
        self.all.append(one)
        if tag not in ("meta", "br"):
            self.open.append(one)

    def handle_endtag(self, tag):
        while self.open and self.open.pop()["tag"] != tag:
            pass

    def handle_data(self, data):
        for one in self.open:
            one["text"] += data

    def of(self, cls):
        return [one for one in self.all if cls in (one["attrs"].get("class") or "").split()]

    def said(self, cls):
        return [" ".join(one["text"].split()) for one in self.of(cls)]


def intent(name, merged=None, planned=None, merged_at=None, state="building", **more):
    orders = [{"number": "001", "merged_at": merged_at}] if merged_at else []
    counts = {} if merged is None else {"merged": merged, "planned": planned}
    return {"intent": f"intents/{name}.md", "title": name, "state": state,
            "steps": [{"key": "#a", "text": name, "orders": orders}], **counts, **more}


def book(needs=(), intents=(), checked=None, verdict="honest"):
    b = {"says": None, "needs": list(needs), "intents": list(intents), "fixes": None}
    return {**b, "checked_at": checked, "verdict": verdict} if checked else b


def status(name, b=None, asks=()):
    rows = [{"state": "waiting", "since": since, "question": q, **more} for q, since, more in asks]
    return {"ceo": name, "status": {"rows": rows}, "wave": {}, **({"book": b} if b is not None else {})}


def need(kind, what, when, **more):
    return {"kind": kind, "what": what, "at": when, **more}


def drawn(*ones):
    files = [(f"{one['ceo'] if isinstance(one, dict) else one[0]}.json", json.dumps(one) if isinstance(one, dict) else one[1]) for one in ones]
    text = glance.page(files, NOW, "")
    return text, Parts(text)


class Glance(unittest.TestCase):
    def test_a_book_without_the_old_step_count_is_read_whole(self):
        new = book(intents=[intent("a", 1, 3, at(5)), intent("b")])
        old = {**new, "percent": 10, "built": 1, "total": 9, "intents": [{**i, "built": 1, "total": 9} for i in new["intents"]]}
        self.assertEqual((glance.readable(new), glance.readable(old)), (True, True))
        self.assertEqual(drawn(status("p", new))[1].said("pc"), drawn(status("p", old))[1].said("pc"))
        self.assertEqual(drawn(status("p", new))[1].said("pc"), ["33%"])

    def test_each_stamp_case(self):
        live = [intent("a", 1, 3, at(5))]
        honest = status("one", book(intents=live, checked=at(30))), status("two", book(intents=live, checked=at(200)))
        self.assertEqual(drawn(*honest)[1].said("hs1"), ["checked 3 h ago · honest"], "not the oldest check among the counted")
        off = status("three", book(intents=live, checked=at(1), verdict="1 line corrected"))
        self.assertEqual(drawn(*honest, off)[1].said("hs1"), ["checked 3 h ago · three: 1 line corrected"])
        self.assertEqual(drawn(*honest, status("four", book(intents=live)))[1].said("hs1"), ["not checked yet"])
        self.assertEqual(drawn(status("five", book(intents=live, checked="yesterday")))[1].said("hs1"), ["not checked yet"])
        uncounted = status("six", book(intents=[intent("b")]))
        self.assertEqual(drawn(uncounted)[1].said("hs1"), [], "a stamp over no counted row")
        self.assertEqual(drawn(uncounted)[1].said("pc"), ["–"])
        for minutes, words in ((0, "under 1 min ago"), (59, "59 min ago"), (60 * 47, "47 h ago"), (60 * 48, "2 days ago")):
            self.assertEqual(drawn(status("x", book(intents=live, checked=at(minutes))))[1].said("hs1"), [f"checked {words} · honest"])

    def test_the_live_intent_is_the_open_one_merged_into_last(self):
        b = book(intents=[intent("old", 1, 4, at(600)), intent("done", 5, 5, at(1)), intent("new", 2, 9, at(60), grew=3,
                                                                                           grew_at="2026-12-12T09:00:00+00:00"),
                          intent("tied", 7, 9, at(60)), intent("bare", 0, 2)])
        _, parts = drawn(status("p", b))
        self.assertEqual((parts.said("pc"), parts.of("pr")[0]["attrs"]["title"]), (["22%"], "new\n2 of 9 orders · 3 added to the plan since 12 Dec"),
                         "not the newest merge, ties to the book's order")
        self.assertEqual(parts.of("pf") + parts.of("pg"), [], "the count and growth left the row for its title")
        self.assertEqual(([one["attrs"]["style"] for one in parts.of("m")], parts.of("g")), (["width:22.222%"], []), "the bar draws no growth hatch")
        cut = book(intents=[intent("c", 1, 2, at(3), cut=2)])
        self.assertEqual(drawn(status("q", cut))[1].of("pr")[0]["attrs"]["title"], "c\n1 of 2 orders · 2 cut from the plan")
        one = book(intents=[intent("o", 0, 1, at(3))])
        self.assertEqual((drawn(status("o", one))[1].said("pc"), drawn(status("o", one))[1].of("pr")[0]["attrs"]["title"]), (["0%"], "o\n0 of 1 order"))
        _, parts = drawn(status("r", book(intents=[intent("done", 5, 5, at(1))])), status("s"), ("t", "{"))
        self.assertEqual((parts.said("pr"), list(zip(parts.said("pn"), parts.said("pq"))), parts.said("oldt")),
                         ([], [("r", "nothing open"), ("s", "no book"), ("t", "unreadable")], ["old CEOs · 3 ▾"]))

    def test_old_kinds_and_kindless_asks_make_a_ring_and_no_line(self):
        live = [intent("a", 1, 3, at(5))]
        _, parts = drawn(status("eye", book([need("eye", "Look", at(9))], live)), status("bare", book(intents=live), [("What now", at(9), {})]),
                         status("gold", book([need("try", "Try it", at(9)), need("taste", "Pick it", at(8))], live),
                                [("Unblock it", at(7), {"kind": "blocker"})]), status("none", book(intents=live)))
        self.assertEqual([one["attrs"].get("data-k") for one in parts.of("pd")], ["other", "other", "blocker", None])
        self.assertEqual(parts.said("lt"), ["Try it", "Pick it", "Unblock it"], "an old kind or a kind-less ask made a line")

    def test_each_line_ends_in_one_button_named_for_its_effect(self):
        long = "https://x.example/" + "a" * 2000
        needs = [need("blocker", "No act", at(9)), need("blocker", "Two lines", at(8), act="Sign\nin"), need("try", "Try", at(7)),
                 need("taste", "Taste", at(6), shows="https://x.example/pick")]
        asks = [(f"Link {n}", at(5 - n), {"kind": "blocker", "act": "Go", "shows": shows})
                for n, shows in enumerate(("javascript:alert(1)", "file:///etc/passwd", "https://x.example/a b", long, "https://x.example/\x07"))]
        text, parts = drawn(status("p", book(needs), asks))
        lines = parts.of("ln")
        self.assertEqual([sum(one["tag"] in ("a", "button") for one in self.inside(parts, line)) for line in lines], [1] * 9)
        pills = [(one["tag"], " ".join(one["text"].split()), one["attrs"].get("href"), "disabled" in one["attrs"]) for one in parts.of("pill")]
        self.assertEqual(pills, [("button", "Open and try", None, True), ("a", "Pick", "https://x.example/pick", False),
                                 ("button", "Unblock", None, True), ("button", "Unblock", None, True)] + [("button", "Go", None, True)] * 5)
        self.assertIn('title="Unblock · its link comes with the-needs-list-holds-only-taste-a-blocker-or-a-try"', text)
        self.assertIn('title="Go · its link comes with the-kernel-refuses-an-ask-that-is-not-taste-a-blocker-or-a-try"', text)

    def test_a_disabled_blocker_keeps_its_question_and_its_whole_act_in_the_tooltip(self):
        act = "Open the bank's console, rotate the <payout> key for every region & paste it into the vault" + " again" * 40
        needs = [need("blocker", "Can payouts resume?", at(9), act=act)]
        asks = [("Can the release ship?", at(8), {"kind": "blocker", "act": act, "shows": "javascript:alert(1)"})]
        _, parts = drawn(status("p", book(needs), asks))
        self.assertEqual(parts.said("lt"), ["Can payouts resume?", "Can the release ship?"])
        for pill in parts.of("pill"):
            self.assertIn("disabled", pill["attrs"])
            self.assertEqual(pill["attrs"]["title"].split(" · ")[0], act, "the disabled button hides its full instruction")

    def test_a_long_act_beside_a_long_question_keeps_both_readable_on_the_desk(self):
        act = "Sign in to the Google Play Console as the account owner and accept the new Developer Distribution Agreement"
        question = "Can you unblock the Android release for the closed testing track this week?"
        _, parts = drawn(status("rhythm", book([need("blocker", question, at(9), act=act, shows="https://play.example/terms")])))
        self.assertEqual([one["attrs"].get("title") for one in parts.of("lt")], [question], "a cut question has no tooltip")
        lane, line = parts.of("lane")[2], next(one for one in parts.of("ln") if one["attrs"]["data-k"] == "blocker")
        self.assertEqual((lane["tag"], line["tag"]), ("details", "summary"), "no press opens the long line")
        self.assertEqual((parts.said("lq"), parts.said("la")), ([question], [act]), "the fold does not hold both whole")
        self.assertEqual(parts.said("lk"), ["Try", "Taste", "Blocker ▾"])

    def test_a_phone_reads_a_folded_blockers_whole_disabled_act_by_a_press(self):
        act = "Open the Stripe dashboard and verify the business owner's identity documents"
        needs = [need("blocker", "Sign in on build-2", at(9), act="Sign in")]
        asks = [("Can payouts resume?", at(8), {"kind": "blocker", "act": act, "shows": "javascript:alert(1)"})]
        _, parts = drawn(status("p", book(needs), asks))
        pills = parts.of("pill")
        self.assertEqual([("disabled" in one["attrs"], " ".join(one["text"].split())) for one in pills], [(True, "Sign in"), (True, act)])
        self.assertEqual((parts.said("lq"), parts.said("la")), (["Can payouts resume?"], [act]), "the sub line's act is not folded whole")
        order = [one["attrs"]["class"] for one in parts.all if one["attrs"].get("class") in ("ln", "ln sub", "lx")
                 and one["attrs"].get("data-k", "blocker") == "blocker"]
        self.assertEqual(order, ["ln", "ln sub", "lx"], "the whole act is not under its own line")
        _, lone = drawn(status("q", book([need("blocker", "Sign in on build-2", at(9), act="Sign in")])))
        self.assertEqual((lone.of("lane")[2]["tag"], lone.said("lk")[2], lone.of("lx")), ("div", "Blocker", []), "a short act folded")
        for viewport in (320, 375, 390):
            r, space = Fits().room(viewport, ".lx")
            self.assertEqual((r[".lx"]["white-space"], r[".lx"]["overflow-wrap"]), ("normal", "anywhere"), viewport)
            self.assertGreater(space, 250, f"{viewport}px leaves the whole act too narrow a column")
        self.assertIn(".lane:not([open])>.lx", "".join(rules(390)), "the fold shows before a press")

    def inside(self, parts, node):
        start = next(i for i, one in enumerate(parts.all) if one is node)
        end = next((i for i, one in enumerate(parts.all[start + 1:], start + 1) if "ln" in (one["attrs"].get("class") or "").split()), len(parts.all))
        return parts.all[start:end]

    def test_names_and_words_are_escaped_and_no_script_comes(self):
        mark = "<script>alert(1)</script>&"
        text, parts = drawn(status(mark, book([need("try", mark, at(1), shows='https://x.example/"><script>')], [intent("a", 1, 2, at(1))]),
                                   [(mark, at(2), {"kind": "taste"})]))
        self.assertNotIn("<script", text.lower())
        self.assertEqual(parts.said("lt"), [mark, mark])
        self.assertEqual(parts.said("pn"), [mark])
        self.assertEqual([one["attrs"]["href"] for one in parts.all if one["tag"] == "a"], ['https://x.example/"><script>'])

    def test_a_time_that_does_not_read_goes_last_in_file_order(self):
        _, parts = drawn(status("a", book([need("try", "Unread one", "soon"), need("try", "New", at(1))])),
                         status("b", book([need("try", "Unread two", None), need("try", "Old", at(90))])))
        self.assertEqual(parts.said("lt"), ["Old", "New", "Unread one", "Unread two"])
        self.assertEqual(parts.said("lk"), ["Try ▾", "Try", "Try", "Try", "Taste", "Blocker"], "an empty lane lost its word")
        self.assertEqual(len(parts.of("lane")), 3)

    def test_stamps_of_any_precision_sort_by_their_instant(self):
        _, parts = drawn(status("a", book([need("taste", "Late in the second", "2026-12-12T10:00:00.900000+00:00"),
                                           need("taste", "A minute stamp", "2026-12-12T09:59+00:00")])),
                         status("b", book([need("taste", "Early in the second", "2026-12-12T10:00:00.100Z"),
                                           need("taste", "Not a day", "2026-02-30T10:00:00.5+00:00")])))
        self.assertEqual(parts.said("lt"), ["A minute stamp", "Early in the second", "Late in the second", "Not a day"])

    def test_each_row_says_how_fresh_its_board_is(self):
        live = book(intents=[intent("a", 1, 3, at(5))])
        cases = ((at(0.5), "under 1 min ago", "fresh"), (at(-1), "under 1 min ago", "fresh"), (at(59.99), "59 min ago", "fresh"),
                 (at(60), "1 h ago", "warm"), (at(24 * 60 - 0.1), "23 h ago", "warm"), (at(24 * 60), "1 day ago", "warm"),
                 (at(48 * 60), "2 days ago", "warm"), (at(-1.02), "clock ahead", "warm"), (None, "no time", "warm"),
                 ("2026-02-30T10:00:00+00:00", "no time", "warm"))
        for stamp, words, tone in cases:
            one = {**status("p", live), **({"time": stamp} if stamp else {})}
            parts = drawn(one)[1]
            self.assertEqual((parts.said("pu"), parts.of("pu")[0]["attrs"]["class"]), ([words], f"pu {tone}"), stamp)
            self.assertEqual(parts.said("pn") + parts.said("pc") + parts.said("pu"), ["p", "33%", words], stamp)

    def test_an_uncounted_built_intent_is_a_row_with_a_dash(self):
        b = book(intents=[intent("done", 5, 5, at(1)), intent("shipped", state="built")])
        _, parts = drawn(status("p", b))
        self.assertEqual((parts.said("pn"), parts.said("pc"), parts.said("pq")), (["p"], ["–"], []))
        self.assertNotIn("title", parts.of("pr")[0]["attrs"], "a row with no live intent gained a title")

    def test_a_built_intent_keeps_its_row_and_says_each_proof_line_it_waits_for_and_for_whom(self):
        lines = [dict(key="#q1", line="Bills <add> up", state="failed", mover="ceo", said="3 of 4 & no more"),
                 dict(key="#q2", line="It is fast", state="not yet run", mover="kernel", said=""),
                 dict(key="", line="It reads calmly", state="not yet run", mover="owner", said="")]
        said = ["till built, not proven: Bills <add> up · waits for the CEO3 of 4 & no more",
                "till built, not proven: It is fast · waits for the kernel", "till built, not proven: It reads calmly · waits for the owner"]
        built, moving = intent("till", 5, 5, at(1), state="built", unproven=lines), intent("later", 1, 4, at(90))
        text, parts = drawn(status("p", book(intents=[built])))
        self.assertEqual((parts.said("pn"), parts.said("pc"), parts.said("np"), parts.said("pq")), (["p"], ["100%"], said, []))
        self.assertNotIn("<add>", text)
        parts = drawn(status("p", book(intents=[moving, built])), status("q", book(intents=[intent("done", 2, 2, at(1), state="built")])))[1]
        self.assertEqual((parts.said("pc"), parts.said("np"), parts.said("pq")), (["25%"], said, ["nothing open"]), "the bar left the work under way, or the lines left it")
        for odd in (None, "x", {}, [], [None, 3, {}, {"line": 4}]):  # a book of another kernel is still read whole
            parts = drawn(status("p", book(intents=[{**built, "unproven": odd}])))[1]
            self.assertEqual((parts.said("np"), parts.said("pq")), ([], ["nothing open"]), odd)
        parts = drawn(status("p", book(intents=[{**built, "unproven": [dict(line="It holds", mover=["new"], said=7)]}])))[1]
        self.assertEqual(parts.said("np"), ["till built, not proven: It holds · waits for the CEO"])

    def test_a_try_with_wishes_folds_under_try_whole_escaped_and_scoped_to_its_intent(self):
        wishes = [dict(said='Show <b>"Total"</b> & cents', answered=True, answer="built: Receipt <sum> (its proof passed)"),
                  dict(said="Add hats", answered=True, answer='left out: calm look, "no hats"')]
        other = [dict(said="Other wish", answered=True, answer="built: Other step (no proof of it ran)")]
        b = book(needs=[need("try", "Till — ready for you to try: open ./till", at(5), intent="intents/till.md")],
                 intents=[intent("till", 1, 1, at(5), state="built", wishes=wishes),
                          intent("other", 1, 1, at(5), state="built", wishes=other)])
        text, parts = drawn(status("p", b))
        self.assertEqual((parts.of("lane")[0]["tag"], parts.of("ln")[0]["tag"], parts.said("lk")[0]), ("details", "summary", "Try ▾"))
        self.assertEqual(parts.said("wi"), ['Show <b>"Total"</b> & cents — built: Receipt <sum> (its proof passed)',
                                            'Add hats — left out: calm look, "no hats"'])
        self.assertNotIn("<b>\"Total", text)
        self.assertNotIn("<sum>", text)
        self.assertNotIn("Other wish", text)
        for odd in (None, "bad", {}, [None, {"said": 1, "answer": "x"}]):
            _, p = drawn(status("p", book(needs=[need("try", "Till", at(5), intent="intents/till.md")],
                                          intents=[intent("till", 1, 1, at(5), state="built", wishes=odd)])))
            self.assertEqual(p.said("wi"), [], odd)


SHEET = Path(__file__).with_name("tools").joinpath("phone.css").read_text()


def rules(viewport):
    """Each selector's properties at a viewport width, the narrow @media block's over the plain ones."""
    out, narrow = {}, re.search(r"@media \(max-width:(\d+)px\)\{(.*)\}\s*$", SHEET, re.S)
    plain = SHEET[:narrow.start()] if narrow else SHEET
    for source in [plain] + ([narrow[2]] if narrow and viewport <= int(narrow[1]) else []):
        for selector, body in re.findall(r"(?m)^\s*([^{}@/]+?)\s*\{([^{}]+)\}", source.replace("}", "}\n")):
            for entry in body.split(";"):
                if ":" in entry:
                    out.setdefault(selector.strip(), {})[entry.split(":", 1)[0].strip()] = entry.split(":", 1)[1].strip()
    return out


def px(value):
    return [float(v.removesuffix("px")) for v in value.split()]


def across(padding):
    v = px(padding)
    return 2 * v[0] if len(v) == 1 else 2 * v[1] if len(v) < 4 else v[1] + v[3]


class Fits(unittest.TestCase):
    """The sheet's own sizes, added up: every row keeps room for its bar, note, question and button on a phone and the desk."""
    def room(self, viewport, *selectors):
        r = rules(viewport)
        col = min(viewport - across(r["body"]["padding"]), px(r[".col"]["width"])[0])
        return r, col - sum(across(r[s]["padding"]) for s in selectors)

    def test_project_rows_and_the_foot_fit_an_upright_iphone(self):
        for viewport in (320, 375, 390, 430):
            r, space = self.room(viewport, ".list")
            space -= 2 * px(r[".list"]["border"].split()[0])[0]
            for selector in (".pr", ".po"):
                columns = r[selector]["grid-template-columns"].replace("minmax(0,1fr)", "").replace("1fr", "").split()
                fixed = sum(px(" ".join(columns))) + (len(columns)) * px(r[selector]["column-gap"])[0]
                self.assertGreater(space - across(r[selector]["padding"]) - fixed, 30, (viewport, selector))
            self.assertGreater(space - across(r[".pfoot"]["padding"]), 200, viewport)

    def test_a_long_button_leaves_its_question_room(self):
        for viewport in (320, 390, 1440):
            r, space = self.room(viewport, ".ln")
            pill = r[".pill"]
            self.assertEqual((pill["overflow"], pill["text-overflow"], pill["white-space"]), ("hidden", "ellipsis", "nowrap"))
            cap = min(float(n) * (viewport / 100 if unit == "vw" else 1) for n, unit in re.findall(r"([0-9.]+)(px|vw)", pill["max-width"]))
            label = px(r[".ln"]["grid-template-columns"].split()[0])[0]
            self.assertGreater(space - label - 2 * px(r[".ln"]["column-gap"])[0] - cap, 40, viewport)
            self.assertEqual((r[".pj"]["overflow"], r[".pj"]["max-width"]), ("hidden", "40%"), "a long project name eats the question")

    def test_a_one_line_portal_instruction_fits_the_desk_button(self):
        r = rules(1440)
        pill = r[".pill"]
        cap = min(float(n) * (14.4 if unit == "vw" else 1) for n, unit in re.findall(r"([0-9.]+)(px|vw)", pill["max-width"]))
        # Chromium measured 432px for "Sign in to the Apple Developer portal and grant access to App Groups" at 650 13px.
        self.assertGreaterEqual(cap - across(pill["padding"]), 432, "the desk clips a blocker's act that fits its lane")


if __name__ == "__main__":
    unittest.main()
