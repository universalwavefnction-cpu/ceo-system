"""This machine's pace (order 625): every event names the machine that wrote it; the board counts the orders this machine
merged in the 7 days up to its time, once each."""
import json, socket, unittest
from datetime import datetime, timedelta, timezone

import ceo_base
import test_board_stamp

MACHINE = socket.gethostname().split(".")[0]


class Pace(test_board_stamp.Scene):  # its scratch project and board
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


if __name__ == "__main__":
    unittest.main()
