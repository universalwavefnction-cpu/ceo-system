"""The board ties each order to the line of a keyed Map it serves by its stamp alone. Scratch projects only: the real board
in subprocesses."""
import json, os, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

import board
import ceo
import ceo_base
import ceo_heartbeat
from test_board_on_top import order

BOOK = "### Book\n- plans/money.md — the book\n"
UNKEYED = ("# Money\n\n## Map\n" + BOOK + "  - Bills are tracked\n  - Reminders reach the owner\n  - Burn is shown\n"
           "### Next\n- plans/next.md — what comes next\n  - Next piece\n")
KEYED = (UNKEYED.replace("tracked\n", "tracked #p1\n").replace("owner\n", "owner #p2\n")
         .replace("shown\n", "shown #p3\n").replace("Next piece\n", "Next piece #p4\n"))
KERNEL = Path(__file__).resolve().parent
TITLES = {"001-bills-are-tracked": "Bills are tracked", "002-send-reminders": "Send reminders", "003-burn-chart": "Burn chart"}


class Scene(unittest.TestCase):  # a scratch project and the real board; no test of its own
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_NOSYSTEM": "1", "CEO_HOME": str(self.tmp / "home"), "GIT_AUTHOR_NAME": "t",
                    "GIT_AUTHOR_EMAIL": "t@t.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid",
                    "PYTHONDONTWRITEBYTECODE": "1"}
        self.repo = self.tmp / "shop"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.write(".gitignore", ".ceo/\n")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def write(self, path, text):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text, newline="")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def board(self):
        done = subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "board", "--name", "shop", "--host", "here"],
                              cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)


class Stamp(Scene):
    def merged(self, *slugs, sha=None):
        for slug in slugs:
            self.write(f".ceo/runs/{slug}/result.json", json.dumps(
                dict(order=f"orders/{slug}.md", state="done", merged=sha or self.git("rev-parse", "HEAD"))))

    def rows(self, found, intent, stage):
        one = next(one for one in found["maps"] if one["intent"] == intent)
        return [(row["number"], row["title"], row["state"])
                for row in next(s for s in one["stages"] if s["title"] == stage)["orders"]]

    def money(self):
        """Signed unkeyed, then keyed and stamped once, as the one-time record did: 002 and 003 landed under other words."""
        self.write("intents/money.md", UNKEYED)
        self.write("plans/money.md", "# Money\n" + "".join(f"- orders/{slug}.md\n" for slug in TITLES))
        for slug, title in TITLES.items():
            self.write(f"orders/{slug}.md", order(title))
        signed = self.commit("signed")
        self.merged(*TITLES, sha=signed)
        self.write("intents/money.md", KEYED)
        for n, (slug, title) in enumerate(TITLES.items(), 1):
            self.write(f"orders/{slug}.md", order(title, f"\nServes: intents/money.md #p{n}\n"))
        self.commit("keyed and stamped once")

    def test_money_reads_three_of_three(self):
        self.money()
        found = self.board()
        self.assertEqual(self.rows(found, "intents/money.md", "Book"), [
            ("001", "Bills are tracked", "landed"),
            ("002", "Send reminders", "landed"),
            ("003", "Burn chart", "landed")], "a piece is tied by its words")
        self.assertEqual(self.rows(found, "intents/money.md", "Next"), [(None, "Next piece", "not filed")])

    def test_a_reworded_or_moved_line_and_a_renamed_order_keep_their_rows(self):
        self.money()
        moved = KEYED.replace(
            "  - Bills are tracked #p1\n  - Reminders reach the owner #p2\n  - Burn is shown #p3\n",
            "  - Burn, shown weekly #p3\n  - Bills are tracked #p1\n  - Reminders reach the owner by mail #p2\n")
        self.write("intents/money.md", moved)
        self.write("orders/001-bills-are-tracked.md", order("The ledger tracks bills", "\nServes: intents/money.md #p1\n"))
        self.commit("reworded, moved and renamed")
        found = self.board()
        self.assertEqual(self.rows(found, "intents/money.md", "Book"), [
            ("003", "Burn chart", "landed"),
            ("001", "The ledger tracks bills", "landed"),
            ("002", "Send reminders", "landed")])

    def test_joined_work_counts_under_its_intent_and_swept_on_top_work_stays_off_the_page(self):
        self.write("intents/money.md", KEYED.replace("shown #p3\n", "shown #p3\n  - A line without key\n"))
        self.write("intents/other.md", "# Other\n\n## Map\n### O\n- plans/other.md — other work\n  - Q #q1\n")
        self.write("plans/money.md", "# Money\n" + "".join(
            f"- orders/{slug}.md\n" for slug in (*TITLES, "004-support-work", "008-others-piece")))
        for n, (slug, title) in enumerate(TITLES.items(), 1):
            self.write(f"orders/{slug}.md", order(title, f"\nServes: intents/money.md #p{n}\n"))
        heads = {"004-support-work": ("Support work", "intents/money.md on top"),
                 "005-unlisted-support": ("Unlisted support", "intents/money.md on top"),
                 "006-alone-work": ("Alone work", "on top"),
                 "007-old-alone": ("Old alone", "on top"),
                 "008-others-piece": ("Others piece", "intents/other.md #q1")}
        for slug, (title, said) in heads.items():
            self.write(f"orders/{slug}.md", order(title, f"\nServes: {said}\n"))
        self.commit("keyed from signing")
        self.merged(*TITLES, "004-support-work")
        self.write(".ceo/swept/007-old-alone", "")
        found = self.board()
        self.assertEqual(self.rows(found, "intents/money.md", "Book"), [
            ("001", "Bills are tracked", "landed"),
            ("002", "Send reminders", "landed"),
            ("003", "Burn chart", "landed"),
            (None, "A line without key", "not filed"),
            ("004", "Support work", "landed")])
        self.assertEqual(self.rows(found, "intents/money.md", "Next"), [
            (None, "Next piece", "not filed"),
            ("005", "Unlisted support", "queued")])
        self.assertEqual(self.rows(found, "intents/other.md", "O"), [("008", "Others piece", "queued")])
        self.assertEqual(sorted(one["number"] for one in found["on_top"]), ["006"], "on top: only the unswept order alone")

    def test_lineage_cuts_bug_fixes_and_unkeyed_intents_beside_keyed_ones(self):
        self.assertEqual(ceo.stages(KEYED)[0][1][0][2:], [
            ["Bills are tracked", "Reminders reach the owner", "Burn is shown"], ["p1", "p2", "p3"], ""])
        self.write("intents/legacy.md", "# Legacy\n\n## Map\n### Plain\n- plans/legacy.md\n  - Old words\n  - Still due\n")
        self.write("plans/legacy.md", "# Legacy\n- orders/001-old.md — Old words.\n")
        self.write("orders/001-old.md", order("Another legacy title"))
        self.commit("legacy signed")
        self.write("intents/keyed.md", "# Keyed\n\n## Map\n### S\n- plans/k.md\n  - First #p1\n  - Second #p2\n")
        self.write("plans/k.md", "# K\n- orders/010-cut-listed.md\n- orders/012-revised.md\n- orders/060-bug-9-fix.md\n")
        self.write("orders/009-cut-unlisted.md", order("Unlisted try", "\nServes: intents/keyed.md #p1\n"))
        self.write("orders/009-cut-unlisted.cut", "Cut and removed from plan.\n")
        self.write("orders/011-first.md", order("Revised unlisted root", "\nRevises: orders/009-cut-unlisted.md\n"))
        self.write("orders/011-round-2.md", order("Latest round", "\nROUND: 2\nREPLACES: orders/011-first.md\n"))
        self.write("orders/010-cut-listed.md", order("Listed try", "\nServes: intents/keyed.md #p2\n"))
        self.write("orders/010-cut-listed.cut", "Cut and kept in plan.\n")
        self.write("orders/012-revised.md", order("Revised listed", "\nRevises: orders/010-cut-listed.md\n"))
        self.write("orders/060-bug-9-fix.md", order("Bug 9 fix", "\nServes: intents/keyed.md #p1\n"))
        self.write("orders/020-extra.md", order("Unlisted on top", "\nServes: intents/keyed.md on top\n"))
        tip = self.commit("keyed added")
        self.merged("001-old", "011-round-2", "012-revised", "060-bug-9-fix", sha=tip)
        snap = ceo.plan_snapshot(self.repo, tip)
        self.assertIn("served", snap)
        waved = board.wave(self.repo, main=tip)
        self.assertIn("serving", waved)
        self.assertIn("tied", waved)
        found = self.board()
        self.assertNotIn("serving", found["wave"])
        self.assertNotIn("tied", found["wave"])
        self.assertEqual(self.rows(found, "intents/legacy.md", "Plain"), [
            ("001", "Another legacy title", "landed"), (None, "Still due", "not filed")])
        self.assertEqual(self.rows(found, "intents/keyed.md", "S"), [
            ("011", "Latest round", "landed"),
            ("012", "Revised listed", "landed"),
            ("010", "Listed try", "cut"),
            ("020", "Unlisted on top", "queued")])
        stage = next(one for one in found["maps"] if one["intent"] == "intents/keyed.md")["stages"][0]
        self.assertEqual(stage["state"], "running", "an open unlisted on-top order keeps the last stage from done")
        self.merged("020-extra", sha=tip)
        found = self.board()
        proven = next(one for one in found["maps"] if one["intent"] == "intents/keyed.md")
        self.assertEqual((proven["open"], proven.get("closed")), (True, None))

    def test_wave_every_counts_orders_landed_cut_building_and_merged_at_across_filed_plans(self):
        self.write("intents/live.md", (
            "# Live\n\n## Map\n### First\n- plans/first.md — first\n  - First piece #a1\n"
            "### Second\n- plans/second.md — second\n  - Moved piece #b1\n  - Active piece #b2\n  - Due piece #b3\n"))
        self.write("plans/first.md", (
            "# First\n- orders/001-first.md\n- orders/002-cut.md\n"
            "- orders/003-moved.md\n- orders/004-building.md\n"))
        self.write("plans/second.md", "# Second\n- orders/005-joined.md\n")
        self.write("orders/001-first.md", order("First", "\nServes: intents/live.md #a1\n"))
        self.write("orders/002-cut.md", order("Cut listed", "\nServes: intents/live.md #a1\n"))
        self.write("orders/002-cut.cut", "Cut.\n")
        self.write("orders/003-moved.md", order("Moved", "\nServes: intents/live.md #b1\n"))
        self.write("orders/004-building.md", order("Active", "\nServes: intents/live.md #b2\n"))
        self.write("orders/005-joined.md", order("Joined", "\nServes: intents/live.md on top\n"))
        self.env.update(GIT_AUTHOR_DATE="2026-01-01T00:00:00+00:00", GIT_COMMITTER_DATE="2026-01-01T00:00:00+00:00")
        jan1 = self.commit("jan 1")
        self.merged("001-first", sha=jan1)
        self.env.update(GIT_AUTHOR_DATE="2026-01-03T00:00:00+00:00", GIT_COMMITTER_DATE="2026-01-03T00:00:00+00:00")
        jan3 = self.commit("jan 3")
        self.merged("005-joined", sha=jan3)
        self.env.update(GIT_AUTHOR_DATE="2026-01-05T00:00:00+00:00", GIT_COMMITTER_DATE="2026-01-05T00:00:00+00:00")
        jan5 = self.commit("jan 5")
        self.merged("003-moved", sha=jan5)
        fd = ceo.claim(self.repo / ".ceo" / "plan-starts" / "004-building")
        self.addCleanup(os.close, fd)
        found = self.board()
        stages = next(i for i in found["maps"] if i["intent"] == "intents/live.md")["stages"]
        mapped = {p["plan"]: p for s in stages for p in s["plans"]}
        waved = {p["plan"]: p for p in found["wave"]["every"]}
        fields = ("orders", "landed", "cut", "building", "merged_at")
        self.assertEqual({k: waved["plans/first.md"][k] for k in fields},
                         dict(orders=2, landed=1, cut=1, building=0, merged_at="2026-01-01T00:00:00+00:00"))
        self.assertEqual({k: waved["plans/second.md"][k] for k in fields},
                         dict(orders=4, landed=2, cut=0, building=1, merged_at="2026-01-05T00:00:00+00:00"))
        for name in ("plans/first.md", "plans/second.md"):
            self.assertEqual({k: waved[name][k] for k in fields}, {k: mapped[name][k] for k in fields})

    def test_events_no_longer_stamp_host(self):
        (self.repo / ".ceo").mkdir(exist_ok=True)
        ceo_base.event(self.repo, "merged", "099-check", "Checked.")
        ceo_heartbeat._event(self.repo, "alive", time.time())
        rows, bad = ceo_base.events(self.repo)
        self.assertEqual((bad, len(rows)), (0, 2))
        for row in rows:
            self.assertNotIn("host", row)
            self.assertEqual(set(row), {"time", "event", "slug", "sentence"})

    def test_the_last_stage_is_done_with_the_latest_unlisted_on_top_round(self):
        self.write("intents/two.md", (
            "# Two\n\n## Map\n### First\n- plans/first.md\n  - P1 #p1\n"
            "### Last\n- plans/last.md\n  - P2 #p2\n  - P3 #p3\n"))
        self.write("plans/first.md", "# First\n- orders/001-first.md\n")
        self.write("plans/last.md", "# Last\n- orders/002-second.md\n- orders/003-hand.md\n")
        self.write("orders/001-first.md", order("First", "\nServes: intents/two.md #p1\n"))
        self.write("orders/002-second.md", order("Second", "\nServes: intents/two.md #p2\n"))
        self.write("orders/003-hand.md", order("Hand", "\nServes: intents/two.md #p3\n"))
        self.write("orders/004-extra.md", order("Extra", "\nServes: intents/two.md on top\n"))
        self.write("orders/004-round-2.md", order("Extra round 2", "\nROUND: 2\nREPLACES: orders/004-extra.md\n"))
        self.write("orders/005-mid-extra.md", order("Mid extra", "\nServes: intents/two.md on top\n"))
        self.env.update(GIT_AUTHOR_DATE="2026-02-01T00:00:00+00:00", GIT_COMMITTER_DATE="2026-02-01T00:00:00+00:00")
        feb1 = self.commit("feb 1")
        self.merged("001-first", sha=feb1)
        self.env.update(GIT_AUTHOR_DATE="2026-02-02T00:00:00+00:00", GIT_COMMITTER_DATE="2026-02-02T00:00:00+00:00")
        feb2 = self.commit("feb 2")
        self.merged("002-second", sha=feb2)
        self.write(".ceo/landed-by-hand/003-hand", "")
        self.env.update(GIT_AUTHOR_DATE="2026-02-05T00:00:00+00:00", GIT_COMMITTER_DATE="2026-02-05T00:00:00+00:00")
        feb5 = self.commit("feb 5")
        self.merged("005-mid-extra", sha=feb5)
        before = self.board()["maps"][0]["stages"]
        self.assertEqual(before[0]["state"], "done")
        self.assertEqual(before[1]["state"], "running")
        self.env.update(GIT_AUTHOR_DATE="2026-02-10T00:00:00+00:00", GIT_COMMITTER_DATE="2026-02-10T00:00:00+00:00")
        feb10 = self.commit("feb 10")
        self.merged("004-round-2", sha=feb10)
        after = self.board()["maps"][0]
        self.assertEqual((after["open"], after.get("closed")), (True, None))
        self.assertEqual(after["stages"][0]["state"], "done")
        self.assertEqual(after["stages"][1]["state"], "done")

    def test_replaces_continuations_under_new_numbers_follow_stamp_assigned_families_across_plans(self):
        original = (
            "# Live\n\n## Map\n### Build\n- plans/former.md — former\n"
            "  - Alpha #a1\n  - Beta #a2\n  - Gamma #a3\n")
        self.write("intents/live.md", original)
        self.write("plans/former.md", (
            "# Former\n- orders/001-alpha.md\n- orders/002-beta.md\n"
            "- orders/003-cut-first.md\n- orders/004-cut-second.md\n"
            "- orders/005-support.md\n- orders/006-stay.md\n"))
        self.write("orders/001-alpha.md", order("Alpha", "\nServes: intents/live.md #a1\n"))
        self.write("orders/002-beta.md", order("Beta", "\nServes: intents/live.md #a2\n"))
        self.write("orders/003-cut-first.md", order("Cut try 1", "\nServes: intents/live.md #a3\n"))
        self.write("orders/004-cut-second.md", order("Cut try 2", "\nROUND: 2\nREPLACES: orders/003-cut-first.md\n"))
        self.write("orders/004-cut-second.cut", "Cut.\n")
        self.write("orders/005-support.md", order("Support", "\nServes: intents/live.md on top\n"))
        self.write("orders/006-stay.md", order("Stay", "\nServes: on top\n"))
        self.env.update(GIT_AUTHOR_DATE="2026-01-01T00:00:00+00:00", GIT_COMMITTER_DATE="2026-01-01T00:00:00+00:00")
        jan1 = self.commit("sign former plan")
        self.merged("006-stay", sha=jan1)
        self.write("orders/007-alpha-r2.md", order("Alpha r2", "\nROUND: 2\nREPLACES: orders/001-alpha.md\n"))
        self.write("orders/008-alpha-r3.md", order("Alpha r3", "\nROUND: 3\nREPLACES: orders/007-alpha-r2.md\n"))
        self.write("orders/009-beta-r2.md", order("Beta r2", "\nROUND: 2\nREPLACES: orders/002-beta.md\n"))
        self.write("orders/010-support-r2.md", order("Support r2", "\nROUND: 2\nREPLACES: orders/005-support.md\n"))
        self.write("plans/current.md", (
            "# Current\n- orders/008-alpha-r3.md\n- orders/009-beta-r2.md\n- orders/010-support-r2.md\n"))
        self.write("plans/side.md", "# Side\n- orders/009-unfiled-side.md — Planned side work\n")
        self.write("intents/live.md", original.replace("plans/former.md — former", "plans/current.md — current"))
        self.env.update(GIT_AUTHOR_DATE="2026-01-04T00:00:00+00:00", GIT_COMMITTER_DATE="2026-01-04T00:00:00+00:00")
        jan4 = self.commit("move keyed pieces and continue under new numbers")
        self.merged("008-alpha-r3", sha=jan4)
        self.env.update(GIT_AUTHOR_DATE="2026-01-06T00:00:00+00:00", GIT_COMMITTER_DATE="2026-01-06T00:00:00+00:00")
        jan6 = self.commit("merge support continuation")
        self.merged("010-support-r2", sha=jan6)
        fd = ceo.claim(self.repo / ".ceo" / "plan-starts" / "009-beta-r2")
        self.addCleanup(os.close, fd)
        found = self.board()
        mapped = found["maps"][0]["stages"][0]["plans"][0]
        waved = {p["plan"]: p for p in found["wave"]["every"]}
        fields = ("orders", "landed", "cut", "building", "merged_at")
        self.assertEqual({k: mapped[k] for k in fields},
                         dict(orders=4, landed=2, cut=0, building=1, merged_at="2026-01-06T00:00:00+00:00"))
        self.assertEqual({k: waved["plans/current.md"][k] for k in fields}, {k: mapped[k] for k in fields})
        self.assertEqual({k: waved["plans/former.md"][k] for k in fields},
                         dict(orders=2, landed=1, cut=1, building=0, merged_at="2026-01-01T00:00:00+00:00"))
        self.assertEqual({k: waved["plans/side.md"][k] for k in fields},
                         dict(orders=1, landed=0, cut=0, building=0, merged_at=None))

if __name__ == "__main__":
    unittest.main()
