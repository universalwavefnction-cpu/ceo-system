"""Bug fixes stand in their own lane beside the number, merged in the week, building and stuck, and never inside it."""
import json
import unittest

import test_board_stamp  # by module: importing TestCase by name runs its tests twice
from test_board_on_top import order

LIVE = "# Live\n\n## Map\n### Build\n- plans/live.md — the live work\n  - First thing #a\n  - Second thing #b\n"
ASK = {"question": "Cut it or fix it?", "choices": [{"pick": "cut", "text": "Cut it"}, {"pick": "fix", "text": "Fix it"}],
       "asks_owner": True}


class BugLane(test_board_stamp.Stamp):
    def at(self, days, message):  # a commit whose committer time is days before the last one
        self.env["GIT_COMMITTER_DATE"] = f"{1765000000 - days * 86400} +0000"
        try:
            return self.commit(message)
        finally:
            del self.env["GIT_COMMITTER_DATE"]

    def scene(self):
        """A keyed live intent whose plan lists a bug fix, and bug fixes merged, building, held, asking, swept and cut."""
        self.write("orders/051-bug-8-fix.md", order("Bug 8: the old fix"))
        old = self.at(10, "a bug fixed ten days before main")
        self.write("orders/050-bug-7-reproduce.md", order("Bug 7: a script"))
        mid = self.at(3, "a bug reproduced three days before main")
        self.write("intents/live.md", LIVE)
        self.write("plans/live.md", "# Live\n- orders/001-first.md\n- orders/060-bug-9-fix.md\n")
        self.write("orders/001-first.md", order("First", "\nServes: intents/live.md #a\n"))
        self.write("orders/060-bug-9-fix.md", order("Bug 9: its fix", "\nServes: intents/live.md #b\n"))
        self.write("orders/020-on-top.md", order("On top", "\nServes: on top\n"))
        for slug, title in (("052-bug-10-fix", "Bug 10: building"), ("053-bug-11-fix", "Bug 11: held"), ("054-bug-12-fix", "Bug 12: asks"),
                            ("055-bug-13-fix", "Bug 13: swept"), ("056-bug-14-fix", "Bug 14: cut")):
            self.write(f"orders/{slug}.md", order(title))
        self.write("orders/056-bug-14-fix.cut", "Cut.\n")
        main = self.at(0, "the live intent signed, and more bugs filed")
        self.merged("051-bug-8-fix", sha=old)
        self.merged("050-bug-7-reproduce", sha=mid)
        self.merged("001-first", "060-bug-9-fix", sha=main)
        self.write(".ceo/stalls/053-bug-11-fix.json", json.dumps({"slug": "053-bug-11-fix"}))
        self.write(".ceo/waiting/054-bug-12-fix.json", json.dumps(ASK))
        self.write(".ceo/swept/055-bug-13-fix", json.dumps({"merged": None, "failed": True}))
        return main

    def test_bug_fixes_stand_in_their_lane_merged_building_and_stuck_and_never_in_the_number(self):
        self.scene()
        found = self.board()
        lane = found.get("bugs")
        self.assertIsNotNone(lane, "the status file carries no bug lane")
        self.assertEqual({k: [(r["bug"], r["number"], r["state"]) for r in v] for k, v in lane.items()}, {
            "merged": [(7, "050", "landed"), (9, "060", "landed")],
            "building": [(10, "052", "queued")],
            "stuck": [(11, "053", "held"), (12, "054", "waiting")]},
            "a bug fix is in the wrong lane, or one merged before the week, swept or cut is in one")
        self.assertTrue(all(r["merged_at"] for r in lane["merged"]) and not any(r["merged_at"] for k in ("building", "stuck") for r in lane[k]))
        self.assertEqual(self.rows(found, "intents/live.md", "Build"), [("001", "First", "landed"), (None, "Second thing", "not filed")],
                         "a bug fix a keyed plan lists is drawn as the intent's row")
        self.assertEqual([one["number"] for one in found["on_top"]], ["020"], "a bug fix is still on top beside its lane")

    def test_a_project_whose_maps_hold_no_key_has_no_lane(self):
        self.write("intents/plain.md", "# Plain\n\n## Map\n### One\n- plans/plain.md — plain work\n  - A piece\n")
        self.write("plans/plain.md", "# Plain\n- orders/001-a-piece.md\n- orders/060-bug-9-fix.md\n")
        self.write("orders/001-a-piece.md", order("A piece"))
        self.write("orders/060-bug-9-fix.md", order("Bug 9: its fix"))
        self.write("orders/061-bug-10-fix.md", order("Bug 10: open"))
        self.commit("an unkeyed project with bug fixes")
        found = self.board()
        self.assertNotIn("bugs", found, "an unkeyed project's status file gained a key")
        self.assertEqual(self.rows(found, "intents/plain.md", "One"), [("001", "A piece", "queued"), ("060", "Bug 9: its fix", "queued")])
        self.assertEqual(sorted(one["number"] for one in found["on_top"]), ["061"])

    def test_a_revised_bug_fix_keeps_its_lane_and_one_merged_in_the_week_with_a_later_round_is_merged_only(self):
        self.write("intents/live.md", LIVE)
        self.write("plans/live.md", "# Live\n- orders/001-first.md\n- orders/070-again.md\n")
        self.write("orders/001-first.md", order("First", "\nServes: intents/live.md #a\n"))
        self.write("orders/060-bug-9-fix.md", order("Bug 9: its fix"))
        self.write("orders/060-bug-9-fix.cut", "Cut, revised as 070.\n")
        self.write("orders/070-again.md", order("Bug 9 again", "\nRevises: orders/060-bug-9-fix.md\nServes: intents/live.md #b\n"))
        self.write("orders/061-bug-10-fix.md", order("Bug 10: first round"))
        self.write("orders/061-round-2.md", order("Bug 10: round 2", "\nROUND: 2\nREPLACES: orders/061-bug-10-fix.md\n"))
        main = self.at(0, "signed, with a revised and a rounded bug fix")
        self.merged("061-bug-10-fix", sha=main)
        found = self.board()
        self.assertEqual({k: [(r["bug"], r["number"], r["state"]) for r in v] for k, v in found["bugs"].items()}, {
            "merged": [(10, "061", "landed")], "building": [(9, "070", "queued")], "stuck": []})
        self.assertEqual(self.rows(found, "intents/live.md", "Build"), [("001", "First", "queued"), (None, "Second thing", "not filed")],
                         "a revised bug fix is drawn as the intent's row by its own Serves line")
        self.assertEqual([one["number"] for one in found["on_top"]], [])

    def test_a_receipt_spelled_short_or_in_capitals_keeps_its_merge_time_and_the_week_still_decides(self):
        self.write("intents/live.md", LIVE)
        self.write("orders/051-bug-8-fix.md", order("Bug 8: the old fix"))
        old = self.at(10, "a bug fixed ten days before main")
        self.write("orders/050-bug-7-fix.md", order("Bug 7: fixed"))
        mid = self.at(3, "a bug fixed three days before main")
        self.at(0, "main")
        self.merged("051-bug-8-fix", sha=old[:8].upper())
        self.merged("050-bug-7-fix", sha=mid[:7].upper()[:4] + mid[4:9])  # short, its first digits in capitals
        lane = self.board()["bugs"]
        self.assertEqual([(r["number"], r["merged_at"]) for r in lane["merged"]], [("050", "2025-12-03T05:46:40+00:00")],
                         "a short or capital receipt lost its merge time, or one merged before the week came back")
        self.assertEqual(lane["building"] + lane["stuck"], [], "a merged bug fix is still building or stuck")


def load_tests(loader, tests, pattern):  # only this file's own tests, not those BugLane inherits
    return unittest.TestSuite(map(BugLane, sorted(n for n in vars(BugLane) if n.startswith("test_"))))


if __name__ == "__main__":
    unittest.main()
