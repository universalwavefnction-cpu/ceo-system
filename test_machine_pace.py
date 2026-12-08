"""This machine's pace and the finish it dates (order 625): every event names the machine that wrote it; the board counts
the orders this machine merged in the 7 days up to its time, once each, and the model dates the live intent and its current
stage as a range from that pace alone."""
import json, socket, subprocess, sys, tempfile, time, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ceo_base
from test_app import NODE, feed
import test_recount

UI = Path("app/ui").resolve()
SHOW = """import {model} from %s; import {plan} from %s;
const m = model(JSON.parse(process.argv[1]), Number(process.argv[2]));
process.stdout.write(JSON.stringify({m, sheets: Object.fromEntries(m.ceos.map(one => [one.name, plan(one, "", false)]))}));"""
MACHINE, DAY = socket.gethostname().split(".")[0], 86_400_000


class Pace(test_recount.Recount):  # its harness; only its own test runs here (load_tests)
    def test_the_board_counts_what_this_machine_merged_in_the_last_7_days(self):
        self.write("orders/001-a.md", "# A\n\n## Goal\nIt.\n")
        self.write("plans/p.md", "# P\n- orders/001-a.md — A.\n")
        self.write("intents/i.md", "# I\n\n## Map\n### One\n- plans/p.md — the plan\n")
        self.commit("the project")
        (self.repo / ".ceo").mkdir()
        at = datetime.now(timezone.utc)
        ago = lambda days: (at - timedelta(days=days)).isoformat(timespec="microseconds")
        for slug, days, kind in (("101-here", 1, "merged"), ("102-here", 6.9, "merged"), ("102-here", 2, "merged"),
                                 ("103-old", 8, "merged"), ("106-done", 1, "done"), ("107-ahead", -0.05, "merged")):
            ceo_base.event(self.repo, kind, slug, f"{slug}: merged into main.", at=ago(days))
        with open(self.repo / ".ceo" / "events.jsonl", "a") as log:
            for one in (dict(time=ago(1), event="merged", slug="104-elsewhere", sentence="x", host="elsewhere"),
                        dict(time=ago(1), event="merged", slug="105-before-the-move", sentence="x")):
                log.write(json.dumps(one) + "\n")
            log.write('{"time": "cut short\n')
        lines = [json.loads(line) for line in (self.repo / ".ceo" / "events.jsonl").read_text().splitlines()[:6]]
        self.assertEqual({one.get("host") for one in lines}, {MACHINE}, "an event does not name the machine that wrote it")
        found = self.board()
        self.assertEqual(found.get("pace"), dict(host="here", merged_7d=2), found.get("pace"))


class Estimate(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home, self.now = Path(scratch.name).resolve(), int(time.time())
        (self.home / "board").mkdir()

    def seen(self, pace, *, left=True):
        at = datetime.fromtimestamp(self.now - 60, timezone.utc).isoformat()
        recent = datetime.fromtimestamp(self.now - 3600, timezone.utc).isoformat()
        row = lambda state: dict(number="", title="O", state=state, plan="plans/p.md",
                                 merged_at=recent if state == "landed" else None)
        stage = lambda title, state, *states: dict(title=title, state=state, proven="none", proof=[],
                                                   orders=[row(one) for one in states])
        todo = "queued" if left else "landed"
        maps = [dict(intent="intents/live.md", title="Live", open=True, words="", stages=[
                    stage("Built", "done", "landed", "landed"), stage("Now", "running", "landed", todo, todo, todo),
                    stage("Then", "ahead", *[todo if left else "landed"] * 4)]),
                dict(intent="intents/other.md", title="Other", open=True, words="",
                     stages=[stage("Far", "ahead", *["not filed"] * 5)])]
        one = dict(ceo="shop", host="kernel-build", time=at, last_tick=at, main="ab" * 20, wave={},
                   status=dict(rows=[], agents=[]), maps=maps, **({} if pace is None else {"pace": pace}))
        (self.home / "board" / "shop.json").write_text(json.dumps(one))
        code = SHOW % tuple(json.dumps((UI / name).as_uri()) for name in ("model.js", "plan.js"))
        done = subprocess.run([NODE, "--input-type=module", "-e", code, "--", json.dumps(feed(self.home / "board")),
                               str(self.now * 1000)], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        seen = json.loads(done.stdout)
        return seen["m"], seen["m"]["ceos"][0]["map"]["estimate"], seen["sheets"]["shop"]

    def test_the_finish_is_a_range_from_this_machines_week_and_the_live_intents_orders_left(self):
        now = self.now * 1000
        m, got, sheet = self.seen(dict(host="kernel-build", merged_7d=7))
        # 7 left in the live intent at 1 a day: from ⌈7·7/7⌉ = 7 days, to ⌈7·7/(0.65·7)⌉ = 11; its stage Now, 3 left: 3 to 5.
        self.assertEqual((got["state"], got["left"], got["from"], got["to"], got["host"], got["perDay"]),
                         ("dated", 7, now + 7 * DAY, now + 11 * DAY, "kernel-build", 1))
        self.assertEqual((got["stage"]["left"], got["stage"]["from"], got["stage"]["to"]), (3, now + 3 * DAY, now + 5 * DAY))
        self.assertFalse({"at", "slip", "slips", "finish", "pace"} & set(got), sorted(got))
        self.assertNotIn("finish", m["fleet"])
        self.assertNotIn("slip", sheet)
        self.assertIn("kernel-build", sheet.split("data-estimate", 1)[1])
        self.assertNotIn("data-due", sheet)

    def test_under_2_merged_or_no_pace_there_is_no_date_and_the_maps_own_merges_never_make_one(self):
        for pace, why in ((dict(host="kernel-build", merged_7d=1), "fewer than 2"), (dict(host="kernel-build", merged_7d=0), "fewer than 2"),
                          (None, ""), (dict(host="kernel-build", merged_7d="9"), "")):
            _, got, _ = self.seen(pace)
            self.assertEqual((got["state"], got["from"], got["to"]), ("none", None, None), pace)
            self.assertIn(why, got["why"])
        _, got, _ = self.seen(dict(host="kernel-build", merged_7d=7), left=False)
        self.assertEqual(got["state"], "landed")



def load_tests(loader, tests, pattern):
    """The three tests of this file, never the recount's tests Pace inherits."""
    return unittest.TestSuite([Pace("test_the_board_counts_what_this_machine_merged_in_the_last_7_days"),
                               *loader.loadTestsFromTestCase(Estimate)])


if __name__ == "__main__":
    unittest.main()
