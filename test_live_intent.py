"""The number counts the live intent: the tile, the head, the plan sheet and the menu bar count the orders of the one open
intent holding the current stage alone, a finished intent counts nowhere, and tools/recount.py names that same intent and
its counts, which the board's map agrees with (order 630). Made-up board files read by the app's rules in Node, and a
scratch project the recount reads."""
import json, subprocess, tempfile, time, unittest
from datetime import datetime, timezone
from pathlib import Path

from test_app import NODE, feed
from test_menubar import load, said
import test_recount  # by module: a TestCase imported by name runs twice
from test_board_on_top import order

KERNEL = Path(__file__).resolve().parent
UI = KERNEL / "app" / "ui"
SHOW = """import {model} from %s; import {desk} from %s; import {plan} from %s;
const m = model(JSON.parse(process.argv[1]), Number(process.argv[2]));
process.stdout.write(JSON.stringify({m, desk: desk(m, "", ""),
  sheets: Object.fromEntries(m.ceos.map(one => [one.name, plan(one, "", false)]))}));"""
SHA = "ab" * 20


def row(number, state, **more):
    return dict(number=number, title=f"Order {number}", state=state, plan="plans/p.md", merged_at=None,
                **({"how": "merged"} if state == "landed" else {}), **more)


def stage(title, state, *rows, **more):
    return dict(title=title, state=state, proven="none", proof=[], orders=list(rows), **more)


def intent(path, title, *stages, open=True, **more):
    return dict(intent=path, title=title, open=open, words="", scope=dict(signed=0, added=0, cut=0),
                stages=list(stages), **more)


class Live(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home, self.now = Path(scratch.name).resolve(), int(time.time())
        (self.home / "board").mkdir()

    def file(self, name, maps, **more):
        at = datetime.fromtimestamp(self.now - 60, timezone.utc).isoformat()
        one = dict(ceo=name, time=at, last_tick=at, main=SHA, wave={}, status=dict(rows=[], agents=[]), maps=maps, **more)
        (self.home / "board" / f"{name}.json").write_text(json.dumps(one))

    def check(self, **counts):
        return dict(main=SHA, at=datetime.fromtimestamp(self.now - 60, timezone.utc).isoformat(), **counts)

    def seen(self):
        code = SHOW % tuple(json.dumps((UI / name).as_uri()) for name in ("model.js", "wall.js", "plan.js"))
        done = subprocess.run([NODE, "--input-type=module", "-e", code, "--", json.dumps(feed(self.home / "board")),
                               str(self.now * 1000)], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def shop(self, check):
        """A finished intent, the live one (a stage done, one running with a cut order, one not sized), the next one,
        and one closed by hand."""
        self.file("shop", [
            intent("intents/a-done.md", "Done one", stage("Old", "done", row("001", "landed"), row("002", "landed")),
                   open=False, closed="finished"),
            intent("intents/b-live.md", "Live one",
                   stage("First", "done", row("003", "landed"), row("004", "landed"), row("005", "landed")),
                   stage("Second", "running", row("006", "landed"), row("007", "building"), row("008", "queued"),
                         row("009", "cut")),
                   stage("Third", "ahead", sized=False)),
            intent("intents/c-next.md", "Next one", stage("Later", "ahead", *[row("", "not filed") for _ in range(4)])),
            intent("intents/d-hand.md", "By hand", stage("Gone", "ahead", row("010", "queued")), open=False,
                   closed="by hand")], check=check)

    def test_the_number_is_the_live_intents_and_a_finished_one_counts_nowhere(self):
        self.shop(self.check(live="intents/b-live.md", stages=3, landed=4, all=6))
        self.file("yard", [intent("intents/y.md", "Yard", stage("Only", "running", row("011", "landed"),
                                                                  *[row(f"01{n}", "queued") for n in (2, 3, 4)]))])
        seen = self.seen()
        shop = next(one for one in seen["m"]["ceos"] if one["name"] == "shop")
        mine = shop["map"]
        self.assertEqual((mine["live"], mine["percent"], mine["landed"], mine["all"]), ("intents/b-live.md", 66, 4, 6))
        self.assertEqual([one["path"] for one in mine["finished"]], ["intents/a-done.md"])
        self.assertEqual([one["path"] for one in mine["intents"]], ["intents/b-live.md", "intents/c-next.md"])
        self.assertEqual(mine["unsized"], 1)
        third = [s for one in mine["intents"] for s in one["stages"] if s["title"] == "Third"][0]
        self.assertIs(third["sized"], False)
        self.assertEqual((shop["check"]["state"], shop["check"]["board"]),
                         ("agree", dict(live="intents/b-live.md", stages=3, landed=4, all=6)))
        fleet = seen["m"]["fleet"]  # the head sums the live intents only: 4 + 1 of 6 + 4
        self.assertEqual((fleet["landed"], fleet["all"], fleet["percent"]), (5, 10, 50))
        self.assertIn('data-headline data-plans="2" data-landed="5" data-needed="10"', seen["desk"])
        tile = seen["desk"].split('data-ceo="shop"', 1)[1].split("</button>", 1)[0]
        self.assertIn("66<small>%</small>", tile)
        self.assertIn("4 <small>of 6 landed", tile)
        sheet = seen["sheets"]["shop"]
        self.assertIn('data-landed="4" data-needed="6"', sheet)
        self.assertIn("1 stage not sized", sheet.split('data-cell="stand"', 1)[1].split("</div>", 1)[0])
        self.assertIn("Third</span><span class=\"w\">not sized", sheet.split('data-rows="unsized"', 1)[1])
        self.assertNotIn("Done one", sheet.split('data-fold="finished"', 1)[0], "a finished intent is drawn among the open ones")
        # The menu bar's title is the head's number, and the shop's tile in it the live intent's.
        printed, panel = said(load(KERNEL / "app" / "menubar" / "build.30s.py"), self.home, self.now)
        self.assertTrue(printed[0].startswith("50%"), printed[0])
        self.assertEqual({one["name"]: one["share"] for one in panel["tiles"]}, {"shop": "66%", "yard": "25%"})

    def test_counts_of_every_open_intent_no_longer_agree(self):
        self.shop(self.check(live="intents/b-live.md", stages=4, landed=4, all=10))
        shop = next(one for one in self.seen()["m"]["ceos"] if one["name"] == "shop")
        self.assertEqual(shop["check"]["state"], "disagree")
        self.shop(self.check(live="intents/c-next.md", stages=3, landed=4, all=6))
        shop = next(one for one in self.seen()["m"]["ceos"] if one["name"] == "shop")
        self.assertEqual(shop["check"]["state"], "disagree", "a recount of another intent agrees")

    def test_with_no_stage_running_the_first_intent_with_work_ahead_is_live(self):
        self.file("calm", [
            intent("intents/a.md", "All done, still open", stage("Was", "done", row("001", "landed"))),
            intent("intents/b.md", "Ahead", stage("Built", "done", row("002", "landed")),
                   stage("Next", "ahead", row("", "not filed"), row("", "not filed"))),
            intent("intents/c.md", "Later", stage("After", "ahead", row("", "not filed")))])
        mine = next(one for one in self.seen()["m"]["ceos"] if one["name"] == "calm")["map"]
        self.assertEqual((mine["live"], mine["landed"], mine["all"], mine["percent"]), ("intents/b.md", 1, 3, 33))
        self.file("calm", [intent("intents/a.md", "Done", stage("Was", "done", row("001", "landed")), open=False,
                                  closed="finished")])
        self.assertIsNone(next(one for one in self.seen()["m"]["ceos"] if one["name"] == "calm")["map"])


class Agree(test_recount.Recount):

    def test_the_recount_counts_the_live_intent_as_the_board_does(self):
        for slug in ("001-old", "002-built", "003-queued"):
            self.write(f"orders/{slug}.md", order(slug))
        self.write("plans/old.md", "# Old\n- orders/001-old.md — Old.\n")
        self.write("plans/now.md", "# Now\n- orders/002-built.md — Built.\n- orders/003-queued.md — Queued.\n")
        self.write("intents/a-first.md", "# First\n\n## Map\n### Old\n- plans/old.md — the old plan\n")
        self.write("intents/b-live.md", "# Live\n\n## Map\n### Now\n- plans/now.md — the plan at work\n"
                   "### Then\n- plans/then.md — not filed\n  - One\n  - Two\n")
        self.write("intents/c-next.md", "# Next\n\n## Map\n### Later\n- plans/next.md — not filed\n  - A\n  - B\n  - C\n")
        merged = self.commit("the project")
        for slug in ("001-old", "002-built"):
            self.write(f".ceo/runs/{slug}/result.json", json.dumps(dict(state="done", merged=merged)))
        found, check = self.board(), self.counted()
        self.assertEqual({key: check.get(key) for key in ("live", "stages", "landed", "all")},
                         dict(live="intents/b-live.md", stages=2, landed=1, all=4))
        seen = self.show({"shop": {**found, "check": check}})["shop"]
        self.assertEqual((seen["map"]["live"], seen["map"]["landed"], seen["map"]["all"]), ("intents/b-live.md", 1, 4))
        self.assertEqual(seen["check"]["state"], "agree", seen["check"])


for name in unittest.defaultTestLoader.getTestCaseNames(test_recount.Recount):  # test_recount runs its own cases
    setattr(Agree, name, None)

if __name__ == "__main__":
    unittest.main()
