"""The sheet a tile opens says, in this order, where the build stands, what is left in this stage, when it finishes and
what is owed by the owner; then each open intent folds open to what is building now, next in line and planned. The app's
own model.js and plan.js in Node, on invented status files."""
import json, re, shutil, subprocess, time, unittest
from datetime import datetime, timezone
from pathlib import Path

UI = Path(__file__).resolve().parent / "app" / "ui"
DAY = 86400
SHOW = """const {model} = await import(%s), {plan} = await import(%s);
let text = ''; for await (const part of process.stdin) text += part;
const m = model(JSON.parse(text), %d), one = name => m.ceos.find(c => c.name === name);
const flip = new Map([['intent:intents/live.md', false], ['intent:intents/other.md', true], ['words@intent:intents/other.md', true]]);
process.stdout.write(JSON.stringify({sheet: plan(one('lab'), '<div data-blocks></div>', false), bare: plan(one('bare'), '', false),
  flipped: plan(one('lab'), '', false, flip), plain: plan(one('lab'), '', false, new Map([['words', true], ['landed', true]])), asked: one('lab').desk.asked,
  waits: one('lab').map.intents.flatMap(i => i.stages).map(s => s.waits)}));"""


def row(number, title, state, **more):
    return dict(number=number, title=title, state=state, **more)


def stage(title, state, *orders, **more):
    return dict(title=title, state=state, proven="none", proof=[], orders=list(orders), **more)


def part(html, attr):
    """The element carrying attr, to its own closing tag."""
    start = html.find(attr)
    if start < 0:
        return ""
    start = html.rfind("<", 0, start)
    name, depth = re.match(r"<([a-z0-9]+)", html[start:]).group(1), 0
    for tag in re.finditer(r"<(/?)%s\b[^>]*>" % name, html[start:]):
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            return html[start:start + tag.end()]
    return html[start:]


def tag(html, attr):
    found = re.search(r"<[a-z]+[^>]*\b%s[^>]*>" % re.escape(attr), html)
    return found.group(0) if found else ""


def opened(html, attr):
    return bool(re.search(r"\sopen(\s|>|=)", tag(html, attr)))


def numbers(html):
    return sorted(re.findall(r'data-map-order="(\d+)"', html))


class Sheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node"):
            raise unittest.SkipTest("rustc and node are needed: the app's rules run in Node")
        now = int(time.time())
        at = lambda days: datetime.fromtimestamp(now - days * DAY, timezone.utc).isoformat()
        landed = lambda n, title, days: row(n, title, "landed", merged_at=at(days))
        ask = lambda slug, days, question, pick, why, also: dict(slug=slug, state="waiting", since=at(days), question=question,
                                                                 pick=pick, why_yours=why, held=f"orders/{slug}.md", also=also)
        board = dict(ceo="lab", host="lab-host", time=at(0), last_tick=at(0), main="a" * 40, pace=dict(host="lab-host", merged_7d=14),
                     wave=dict(orders=[]), unreadable=[], on_top=[row("120", "An order on top", "queued")],
                     status=dict(agents=[], rows=[
                         ask("106-held", 1, "Split the long file in two, or raise the cap? " * 5, "Split it", "No size is signed",
                             ["orders/112-twin.md", 7]),
                         ask("113-asked", 2, "Which machine runs the copy?", "The build machine", "The intent's Limits name none", "x"),
                         ask("114-old", 3, "Asked before picks?", None, 3, [])]),
                     maps=[dict(intent="intents/live.md", title="The live intent", open=True, words="Outcome: the live outcome.\n",
                                scope=dict(signed=9, added=2, cut=1), stages=[
                                    stage("First", "done", landed("101", "One", 2), landed("102", "Two", 3)),
                                    stage("Second: the build", "running", row("103", "Building", "building"),
                                          row("104", "Review", "in review"), row("105", "Queued", "queued"), row("106", "Held", "held"),
                                          row("107", "Planned", "not filed"), landed("108", "Three", 1), row("109", "Cut", "cut"),
                                          row("115", "Odd", "lost")),
                                    stage("Third", "ahead", sized=False),
                                    stage("Wave 2: awaiting the owner's confirmation", "ahead", row("110", "W1", "not filed"),
                                          row("111", "W2", "not filed"))]),
                           dict(intent="intents/other.md", title="The other intent", open=True, words="Outcome: other.\n",
                                stages=[stage("Confirm later", "ahead", landed("201", "Other", 9), row("202", "Next", "not filed"))]),
                           dict(intent="intents/done.md", title="The finished intent", open=False, closed="finished",
                                stages=[stage("Done", "done", landed("301", "Done", 20))]),
                           dict(intent="intents/hand.md", title="The hand-closed intent", open=False, closed="by hand", stages=[])])
        bare = {key: value for key, value in board.items() if key != "pace"}
        bare["ceo"] = "bare"
        feed = dict(dir="", files=[dict(name=f"{one['ceo']}.json", modified=now, text=json.dumps(one)) for one in (board, bare)])
        code = SHOW % (json.dumps((UI / "model.js").as_uri()), json.dumps((UI / "plan.js").as_uri()), now * 1000)
        done = subprocess.run(["node", "--input-type=module", "-e", code], input=json.dumps(feed), capture_output=True, text=True,
                              timeout=60)
        if done.returncode:
            raise AssertionError(done.stderr)
        cls.seen = json.loads(done.stdout)

    def test_the_sheet_says_where_we_stand_what_is_left_when_it_finishes_and_what_is_owed_in_that_order(self):
        sheet, bare = self.seen["sheet"], self.seen["bare"]
        marks = ["<h2>lab</h2>", 'data-talk="ceo"', "data-standing=", "data-blocks", "data-live", 'data-cell="stand"', 'data-cell="left"',
                 'data-cell="finishes"', 'data-cell="you"', "data-stage-bar", "data-decisions", 'data-fold="intent:intents/live.md"',
                 'data-fold="intent:intents/other.md"', 'data-fold="on-top"', 'data-fold="finished"']
        where = [sheet.find(mark) for mark in marks]
        self.assertNotIn(-1, where, dict(zip(marks, where)))
        self.assertEqual(where, sorted(where))
        self.assertIn("on <b>lab-host</b>", part(sheet, "data-standing="))
        self.assertIn("The live intent", part(sheet, "data-live"))
        stand = part(sheet, 'data-cell="stand"')  # 101, 102, 108 landed of 11 that are not cut
        self.assertIn("27<small>%</small>", stand)
        self.assertIn("3 of 11 orders landed · 1 stage not sized", stand)
        self.assertRegex(part(sheet, 'data-cell="left"'), r"<b>6</b>.*1 of 7 landed · Second<")
        finish = part(sheet, 'data-cell="finishes"')  # 6 left at 2 a day: 3 to 5 days from now
        self.assertIn("2.0 a day on lab-host, last 7 days", finish)
        self.assertRegex(finish, r"<b>\d{1,2} [A-Z][a-z]{2} – \d{1,2} [A-Z][a-z]{2}</b>")
        nodate = part(bare, 'data-cell="finishes"')
        self.assertIn("<b>No date yet</b>", nodate)
        self.assertIn("the board does not say what this machine merged", nodate)
        self.assertIn("<b>4</b>", part(sheet, 'data-cell="you"'))
        self.assertEqual([one["also"] for one in self.seen["asked"]], [["orders/112-twin.md"], [], []])
        self.assertEqual([(one["pick"], one["why_yours"]) for one in self.seen["asked"]][2], (None, None))
        asks = part(sheet, "data-decisions")
        held = part(asks, 'data-ask="106-held"')
        self.assertIn("Split it", held)
        self.assertIn("No size is signed", held)
        self.assertIn("The intent's Limits name none", part(asks, 'data-ask="113-asked"'), "a card's words are not as written")
        self.assertIn("112-twin<", held)
        for kind in ("talk", "take", "mine"):
            self.assertIn('data-order="106-held"', tag(held, f'data-talk="{kind}"'))
        self.assertIn('data-pick="Split it"', tag(held, 'data-talk="take"'))
        old = part(asks, 'data-ask="114-old"')
        self.assertIn("Asked in the old form", old)
        self.assertNotIn('data-talk="take"', old)
        self.assertEqual(self.seen["waits"], [False, False, False, True, False], "only the stage awaiting a yes with nothing filed waits")
        title = 'data-stage="Wave 2: awaiting the owner&#39;s confirmation"'
        for kind in ("agree", "first"):
            self.assertIn(title, tag(part(asks, "data-waits"), f'data-talk="{kind}"'))
        self.assertNotRegex(sheet, r"<button[^>]*data-talk[^>]*data-(close|ceo|door)=")
        for gone in ("data-proof-line", "data-outside", "pl-rule", "pl-eta", "data-asks"):
            self.assertNotIn(gone, sheet)
        self.assertNotIn("The finished intent", sheet.split('data-fold="finished"')[0])
        finished = part(sheet, 'data-fold="finished"')
        self.assertFalse(opened(sheet, 'data-fold="finished"'))
        self.assertIn("The finished intent", finished)
        self.assertNotIn("hand-closed", finished)
        self.assertFalse(opened(sheet, 'data-fold="on-top"'))
        self.assertIn('data-top-order="120"', part(sheet, 'data-fold="on-top"'))

    def test_each_open_intent_folds_to_building_now_next_planned_not_sized_and_landed_with_its_scope(self):
        sheet = self.seen["sheet"]
        live, other = part(sheet, 'data-fold="intent:intents/live.md"'), part(sheet, 'data-fold="intent:intents/other.md"')
        self.assertTrue(opened(sheet, 'data-fold="intent:intents/live.md"'))
        self.assertFalse(opened(sheet, 'data-fold="intent:intents/other.md"'))
        self.assertFalse(opened(live, 'data-fold="words"'))
        self.assertIn("the live outcome", part(live, 'data-fold="words"'))
        for kind, want in (("now", ["103", "104"]), ("next", ["105", "106", "115"]), ("planned", ["107", "110", "111"]),
                           ("landed", ["101", "102", "108"])):
            self.assertEqual(numbers(part(live, f'data-rows="{kind}"')), want, kind)
        self.assertEqual(len(numbers(live)), len(set(numbers(live))), "a row is listed twice")
        self.assertNotIn("109", numbers(sheet), "a cut order is listed as work")
        self.assertEqual(numbers(sheet).count("110"), 1, "a waiting stage's order is listed again as work")
        self.assertIn("Third</span><span class=\"w\">not sized: no plan yet, so no date", part(live, 'data-rows="unsized"'))
        self.assertFalse(opened(live, 'data-rows="landed"'))
        self.assertIn("3 orders landed", part(live, 'data-rows="landed"'))
        self.assertIn("since signing: +2 added, −1 cut", re.sub(r"<[^>]+>", "", part(live, "data-scope")))
        self.assertNotIn("data-scope", other, "an intent whose board says no scope says none")
        self.assertIn('data-intent="The live intent"', tag(live, 'data-talk="intent"'))
        self.assertIn("1 of 2 landed", part(other, "<summary"))
        self.assertNotIn('data-rows="unsized"', other)

    def test_a_fold_the_owner_flipped_stays_so_on_a_redraw(self):
        flipped = self.seen["flipped"]
        self.assertFalse(opened(flipped, 'data-fold="intent:intents/live.md"'))
        self.assertTrue(opened(flipped, 'data-fold="intent:intents/other.md"'))
        self.assertTrue(opened(part(flipped, 'data-fold="intent:intents/other.md"'), 'data-fold="words"'))
        self.assertFalse(opened(part(flipped, 'data-fold="intent:intents/live.md"'), 'data-fold="words"'), "a fold's key is its intent's")
        self.assertIn('data-drawn="shut"', tag(flipped, 'data-fold="intent:intents/live.md"'))
        plain = part(self.seen["plain"], 'data-fold="intent:intents/live.md"')
        self.assertTrue(opened(plain, 'data-fold="words"') and opened(plain, 'data-fold="landed"'), "a key equal to data-fold is kept")


if __name__ == "__main__":
    unittest.main()
