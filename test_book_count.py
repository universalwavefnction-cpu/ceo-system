"""Per-intent order counting (merged out of planned, and signed 7-day growth): pure core and end-to-end board reading."""
import json
import os
import shutil
import subprocess
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import book_count
import test_tick
from test_book import order

MAP = (
    "# Count\n\n## Map\n### Now\n"
    "- plans/count.md — the work\n"
    "  - Step A #a\n"
    "  - Step B #b\n"
    "  - Step C #c\n"
    "  - Step D #d\n"
    "  - ~~Step E~~ #e\n"
)


def round_order(number, round_n, replaces, title="Again", extra=""):
    return (
        f"# {title}: round {round_n}\n\nORDER: {number}\nROUND: {round_n}\nREPLACES: {replaces}\n"
        f"{extra}\n## Goal\nFix it.\n\n## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nAnything else.\n"
    )


def revise_order(title, revises, serves=None):
    base = order(title, serves) if serves is not None else order(title, "on top").replace("\nServes: on top\n", "\n", 1)
    return base.replace("\n## Goal", f"\nRevises: {revises}\n\n## Goal", 1)


class PureCount(unittest.TestCase):
    def test_rounds_joins_and_revisions_count_once_and_cut_families_leave_total(self):
        files = {
            "orders/001-a.md": order("A", "intents/count.md #a finishes"),
            "orders/001-round-2.md": round_order("001", 2, "orders/001-a.md", "A"),
            "orders/001-join-1234567.md": round_order("001", 2, "orders/001-round-2.md", "A join"),
            # Same-number round 2 without REPLACES still joins its number family and inherits its first's Serves.
            "orders/002-b.md": order("B", "intents/count.md #b part"),
            "orders/002-round-2.md": "# B r2\n\nROUND: 2\n\n## Goal\nFix.\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nMore.\n",
            # Cut order -> cut round 2 of revision -> live second revision: whole chain is ONE live family.
            "orders/003-c.md": order("C", "intents/count.md #c finishes"),
            "orders/003-c.cut": "Spent.\n",
            "orders/004-c-rev1.md": revise_order("C rev 1", "orders/003-c.md"),
            "orders/004-round-2.md": round_order("004", 2, "orders/004-c-rev1.md", "C rev 1"),
            "orders/004-round-2.cut": "Spent.\n",
            "orders/005-c-rev2.md": revise_order("C rev 2", "orders/004-round-2.md"),
            # Cut family whose round 2 (not round 1) carries the .cut file leaves planned.
            "orders/006-c-extra.md": order("C extra", "intents/count.md #c part"),
            "orders/006-round-2.md": round_order("006", 2, "orders/006-c-extra.md", "C extra"),
            "orders/006-round-2.cut": "Cut.\n",
            # Intent on-top order counts in planned without covering any keyed step; bare on-top and bug fix do not.
            "orders/007-top.md": order("Intent top", "intents/count.md on top"),
            "orders/008-bare.md": order("Bare top", "on top"),
            "orders/009-bug-4-fix.md": order("Bug 4", "intents/count.md #d finishes"),
        }
        orders = book_count.orders_from_files({p: t.encode() for p, t in files.items()})
        orders["orders/001-join-1234567.md"]["merged"] = True
        orders["orders/002-round-2.md"]["merged"] = True
        got = book_count.count_intents(orders, {"intents/count.md": MAP})["intents/count.md"]
        # Live families: {001..join} (merged, #a), {002, r2} (merged, #b), {003..005} (#c), {007} (on top) = 4.
        # Unserved non-dropped keyed steps: #d = 1 (#e is dropped). Total planned = 5, merged = 2.
        self.assertEqual(got, {"merged": 2, "planned": 5})

        # Cutting the final live revision drops the whole {003..005} family, leaving #c unserved (+1 step).
        orders["orders/005-c-rev2.md"]["cut"] = True
        after_cut = book_count.count_intents(orders, {"intents/count.md": MAP})["intents/count.md"]
        self.assertEqual(after_cut, {"merged": 2, "planned": 5})

        # Adding another live order on #c then cutting the extra one reduces planned by 1.
        orders["orders/010-c-new.md"] = book_count.orders_from_files(
            {"orders/010-c-new.md": order("C new", "intents/count.md #c finishes").encode()}
        )["orders/010-c-new.md"]
        orders["orders/011-c-extra.md"] = book_count.orders_from_files(
            {"orders/011-c-extra.md": order("C extra 2", "intents/count.md #c part").encode()}
        )["orders/011-c-extra.md"]
        self.assertEqual(book_count.count_intents(orders, {"intents/count.md": MAP})["intents/count.md"],
                         {"merged": 2, "planned": 6})
        orders["orders/011-c-extra.md"]["cut"] = True
        self.assertEqual(book_count.count_intents(orders, {"intents/count.md": MAP})["intents/count.md"],
                         {"merged": 2, "planned": 5})

    def test_a_step_built_by_a_landed_order_counts_merged_and_refuses_before_it_lands(self):
        text = MAP.replace("Step D #d", "Step D built by 001 #d").replace("Step C #c", "Step C built by orders/009-x.md #c")
        orders = book_count.orders_from_files({"orders/001-a.md": order("A", "intents/count.md #a finishes").encode()})
        with self.assertRaisesRegex(book_count.Refused, "#c says it is built by `orders/009-x.md`, which names no"):
            book_count.count_intents(orders, {"intents/count.md": text})
        text = text.replace("Step C built by orders/009-x.md #c", "Step C #c")
        with self.assertRaisesRegex(book_count.Refused, "#d says it is built by `001`, which has not landed"):
            book_count.count_intents(orders, {"intents/count.md": text})
        self.assertEqual(book_count.count_intents(orders, {"intents/count.md": text}, strict=False)["intents/count.md"],
                         {"merged": 0, "planned": 4})
        orders["orders/001-a.md"]["merged"] = True
        self.assertEqual(book_count.count_intents(orders, {"intents/count.md": text})["intents/count.md"],
                         {"merged": 2, "planned": 4})

    def test_unkeyed_and_dropped_steps_and_cycles(self):
        text = "# Odd\n\n## Map\n### Now\n- plans/odd.md — work\n  - Plain unkeyed step\n  - Real step #a\n  - ~~Dropped~~ #b\n"
        files = {
            "orders/001-cyc-a.md": "# A\n\nREPLACES: orders/001-cyc-b.md\n\n## Goal\nX\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nY\n",
            "orders/001-cyc-b.md": "# B\n\nREPLACES: orders/001-cyc-a.md\nServes: intents/odd.md #a finishes\n\n## Goal\nX\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nY\n",
        }
        orders = book_count.orders_from_files({p: t.encode() for p, t in files.items()})
        self.assertEqual(book_count.count_intents(orders, {"intents/odd.md": text})["intents/odd.md"],
                         {"merged": 0, "planned": 1})

    def test_step_size_reads_the_grammar(self):
        for words, n in {"The kernel weighs under its limit (29 orders)": 29, "One thing (1 order)": 1,
                         "Two things (2 order)": 2, "Step (0 orders)": None, "Step (1000 orders)": None,
                         "Step (3 Orders)": None, "Step(3 orders)": None, "Step (3 orders) later": None,
                         "Step built by 001 (3 orders)": 3, "~~Step (3 orders)~~": None, "Step (٣ orders)": None}.items():
            self.assertEqual(book_count.step_size(words), n, words)

    def test_a_sized_step_plans_its_size_against_its_families(self):
        text = MAP.replace("Step A #a", "Step A built by 001 (3 orders) #a")  # a sized step credits no built by
        for serving, merged, cut, want in (((), (), (), (0, 3)), ((1,), (), (), (0, 3)), ((1,), (1,), (), (1, 3)),
                                           ((1, 2, 3), (1, 2), (), (2, 3)), ((1, 2, 3, 4), (1, 2), (), (2, 4)),
                                           ((1,), (), (1,), (0, 3))):
            orders = book_count.orders_from_files(
                {f"orders/{n:03d}-a{n}.md": order(f"A{n}", "intents/count.md #a part").encode() for n in serving})
            for n in merged:
                orders[f"orders/{n:03d}-a{n}.md"]["merged"] = True
            for n in cut:
                orders[f"orders/{n:03d}-a{n}.md"]["cut"] = True
            got = book_count.count_intents(orders, {"intents/count.md": text})["intents/count.md"]
            self.assertEqual((got["merged"], got["planned"] - 3), want, (serving, merged, cut))  # less #b, #c, #d


class Fallback(unittest.TestCase):
    def test_an_intent_the_count_does_not_reach_gets_no_growth_and_no_date(self):
        item = dict(intent="intents/gone.md", state="building", steps=[dict(state="building"), dict(state="dropped")])
        with patch.object(book_count, "counts", return_value={}):
            book_count.attach(None, {"time": "2026-12-17T09:00:00+00:00", "main": ""}, [item], {})
        self.assertEqual({k: item[k] for k in ("merged", "planned", "grew", "grew_at")},
                         {"merged": 0, "planned": 1, "grew": 0, "grew_at": None})


class BoardCount(test_tick.TickCase):
    def result(self, slug, **said):
        self.run_dir(slug).mkdir(parents=True, exist_ok=True)
        (self.run_dir(slug) / "result.json").write_text(json.dumps(said))

    def book(self):
        done = self.ceo("board", "--name", "repo", "--host", "vps")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def commit_at(self, files, message, ts):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        stamp = f"@{int(ts)} +0000"
        subprocess.run(["git", "commit", "-qm", message], cwd=self.repo, check=True,
                       env=dict(self.env, GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp))
        return self.git("rev-parse", "HEAD")

    def intent(self, path="intents/count.md"):
        status = self.book()
        return status, next(i for i in status["book"]["intents"] if i["intent"] == path)

    def test_growth_shrinkage_joins_revisions_and_book_keys_unchanged(self):
        now = int(time.time())
        self.commit_at({
            "intents/count.md": MAP,
            "plans/count.md": "# Count\n- orders/001-a.md\n- orders/002-b.md\n",
            "orders/001-a.md": order("A", "intents/count.md #a finishes"),
            "orders/002-b.md": order("B", "intents/count.md #b part"),
        }, "8 days ago", now - 8 * 86400)
        # 6 days ago is AFTER the 7-day cutoff, so it must not become the baseline.
        self.commit_at({
            "orders/003-c.md": order("C", "intents/count.md #c finishes"),
            "orders/004-b-mid.md": order("B mid", "intents/count.md #b part"),
        }, "6 days ago", now - 6 * 86400)
        # Today: 001 merges via join, 002 merges via round 2, 003 cut+revised as 005, 004 cut (no revision), 006 added on #b.
        head = self.commit_at({
            "plans/count.md": "# Count\n- orders/001-a.md\n- orders/002-b.md\n- orders/003-c.md\n- orders/004-b-mid.md\n- orders/005-c-rev.md\n- orders/006-b-end.md\n",
            "orders/001-join-abcdef0.md": round_order("001", 1, "orders/001-a.md", "A join"),
            "orders/002-round-2.md": round_order("002", 2, "orders/002-b.md", "B"),
            "orders/003-c.cut": "Cut.\n",
            "orders/004-b-mid.cut": "Cut.\n",
            "orders/005-c-rev.md": revise_order("C revised", "orders/003-c.md"),
            "orders/006-b-end.md": order("B end", "intents/count.md #b finishes"),
        }, "today", now)
        self.result("001-join-abcdef0", state="done", merged=head)
        self.result("002-round-2", state="done", merged=head)

        status, one = self.intent()
        self.assertEqual(list(status["book"]),
                         ["percent", "built", "total", "says", "age", "needs", "intents", "fixes", "missing", "checked_at", "verdict", "pins", "unbooked"])
        self.assertEqual({k: one[k] for k in ("merged", "planned", "grew")}, {"merged": 2, "planned": 5, "grew": 1})
        self.assertEqual(self.git("status", "--porcelain"), "", "ceo.py board wrote to the working tree")

        # Shrinkage: drop #d and cut 006-b-end -> planned drops from 5 to 3, so grew becomes 3 - 4 = -1.
        self.commit_at({
            "intents/count.md": MAP.replace("  - Step D #d\n", "  - ~~Step D~~ #d\n"),
            "orders/006-b-end.cut": "Cut.\n",
        }, "shrink", now)
        _, shrunk = self.intent()
        self.assertEqual({k: shrunk[k] for k in ("merged", "planned", "grew")}, {"merged": 2, "planned": 3, "grew": -1})

    def test_younger_intent_uses_its_first_commit_even_across_merges_and_adverse_git_config(self):
        now = int(time.time())
        self.commit_at({"README.md": "Old repo.\n"}, "10 days ago", now - 10 * 86400)
        # Intent arrives on a side branch and merges into main 2 days ago with 3 planned steps.
        self.git("checkout", "-qb", "side")
        young_map = "# Young\n\n## Map\n### Now\n- plans/young.md — work\n  - First #a\n  - Second #b\n  - Third #c\n"
        self.commit_at({"intents/young.md": young_map}, "side intent", now - 3 * 86400)
        self.git("checkout", "-q", "main")
        stamp = f"@{now - 2 * 86400} +0000"
        subprocess.run(["git", "merge", "-q", "--no-ff", "-m", "merge young", "side"], cwd=self.repo, check=True,
                       env=dict(self.env, GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp))
        # Today: two orders filed for #a -> planned becomes 4 (2 on #a + unfiled #b + unfiled #c), grew = +1.
        self.commit_at({
            "plans/young.md": "# Young\n- orders/001-a1.md\n- orders/002-a2.md\n",
            "orders/001-a1.md": order("A1", "intents/young.md #a part"),
            "orders/002-a2.md": order("A2", "intents/young.md #a finishes"),
        }, "add two orders", now)
        for key, value in (("log.diffMerges", "off"), ("log.follow", "true"), ("log.showRoot", "false")):
            self.git("config", key, value)
        _, one = self.intent("intents/young.md")
        self.assertEqual({k: one[k] for k in ("merged", "planned", "grew")}, {"merged": 0, "planned": 4, "grew": 1})

    def test_repo_younger_than_seven_days_and_all_merged_reads_built_never_done(self):
        now = int(time.time())
        small = "# Small\n\n## Map\n### All\n- plans/small.md — work\n  - First #a\n  - Second #b\n"
        self.commit_at({"intents/small.md": small}, "first commit 1 day ago", now - 86400)
        head = self.commit_at({
            "plans/small.md": "# Small\n- orders/001-a.md\n- orders/002-b.md\n",
            "orders/001-a.md": order("A", "intents/small.md #a finishes"),
            "orders/002-b.md": order("B", "intents/small.md #b finishes"),
        }, "file both", now)
        self.result("001-a", state="done", merged=head)
        # Hand-landed without a commit SHA does NOT count as merged; with a commit SHA on main it DOES.
        hand = self.repo / ".ceo" / "landed-by-hand" / "002-b"
        hand.parent.mkdir(parents=True)
        hand.write_text("")
        _, half = self.intent("intents/small.md")
        self.assertEqual({k: half[k] for k in ("merged", "planned", "grew")}, {"merged": 1, "planned": 2, "grew": 0})
        hand.write_text(head + "\n")
        _, all_in = self.intent("intents/small.md")
        self.assertEqual({k: all_in[k] for k in ("merged", "planned", "grew", "state")},
                         {"merged": 2, "planned": 2, "grew": 0, "state": "built"})
        self.assertNotEqual(all_in["state"], "done")

    def test_one_reading_when_main_moves_mid_board(self):
        now = int(time.time())
        small = "# One\n\n## Map\n### All\n- plans/one.md — work\n  - First #a\n  - Second #b\n"
        self.commit_at({"intents/one.md": small}, "8 days ago", now - 8 * 86400)
        first = self.commit_at({
            "plans/one.md": "# One\n- orders/001-a.md\n",
            "orders/001-a.md": order("A", "intents/one.md #a finishes"),
        }, "first", now - 3600)
        later = self.commit_at({
            "plans/one.md": "# One\n- orders/001-a.md\n- orders/002-a2.md\n",
            "orders/002-a2.md": order("A2", "intents/one.md #a part"),
        }, "later", now)
        self.result("001-a", state="done", merged=first)
        self.git("update-ref", "refs/heads/main", first)
        before = self.intent("intents/one.md")[1]
        self.assertEqual({k: before[k] for k in ("merged", "planned", "grew")}, {"merged": 1, "planned": 2, "grew": 0})
        folder, fired = self.tmp / "standin", self.tmp / "fired"
        folder.mkdir()
        (folder / "git").write_text(
            f'#!/bin/sh\nfor last; do :; done\n'
            f'if [ ! -e "{fired}" ] && [ "$1" = ls-tree ] && [ "$last" = plans/ ]; then\n'
            f'    : > "{fired}"\n    git update-ref refs/heads/main {later}\nfi\n'
            f'exec "{shutil.which("git")}" "$@"\n'
        )
        (folder / "git").chmod(0o755)
        saved_path = self.env["PATH"]
        self.env["PATH"] = os.pathsep.join([str(folder), saved_path])
        try:
            during = self.intent("intents/one.md")[1]
        finally:
            self.env["PATH"] = saved_path
        self.assertTrue(fired.exists(), "stand-in git did not run")
        self.assertEqual({k: during[k] for k in ("merged", "planned", "grew")}, {"merged": 1, "planned": 2, "grew": 0})
        after = self.intent("intents/one.md")[1]
        self.assertEqual({k: after[k] for k in ("merged", "planned", "grew")}, {"merged": 1, "planned": 3, "grew": 1})

    def test_exact_seven_day_boundary_picks_newest_commit_at_or_before_cutoff(self):
        now = int(time.time())
        small = "# Edge\n\n## Map\n### All\n- plans/edge.md — work\n  - First #a\n  - Second #b\n"
        # 9 days ago: 2 planned (2 unfiled steps).
        self.commit_at({"intents/edge.md": small}, "9 days ago", now - 9 * 86400)
        # 7 days and 10 seconds ago (at/before cutoff): 3 planned (2 orders on #a + unfiled #b).
        self.commit_at({
            "orders/001-a1.md": order("A1", "intents/edge.md #a part"),
            "orders/002-a2.md": order("A2", "intents/edge.md #a finishes"),
        }, "7 days ago", now - 7 * 86400 - 10)
        # 7 days minus 600 seconds ago (after cutoff): 4 planned.
        self.commit_at({
            "orders/003-b1.md": order("B1", "intents/edge.md #b part"),
            "orders/004-b2.md": order("B2", "intents/edge.md #b finishes"),
        }, "under 7 days ago", now - 7 * 86400 + 600)
        # Today: 5 planned -> grew vs 7 days ago (3) = +2 (NOT +3 vs 9 days ago, NOT +1 vs <7 days ago).
        self.commit_at({
            "orders/005-top.md": order("Top", "intents/edge.md on top"),
        }, "today", now)
        _, one = self.intent("intents/edge.md")
        self.assertEqual({k: one[k] for k in ("merged", "planned", "grew")}, {"merged": 0, "planned": 5, "grew": 2})


    def grown_at(self, name, ago):
        """grew_at of an intent committed ago seconds back with two steps, which gains two orders on #a today; the board's
        time; and when the intent was committed."""
        now = int(time.time())
        born = now - ago
        self.commit_at({f"intents/{name}.md": f"# {name}\n\n## Map\n### Now\n- plans/{name}.md — work\n  - First #a\n  - Second #b\n"},
                       "the intent", born)
        self.commit_at({f"plans/{name}.md": f"# {name}\n- orders/001-a1.md\n- orders/002-a2.md\n",
                        "orders/001-a1.md": order("A1", f"intents/{name}.md #a part"),
                        "orders/002-a2.md": order("A2", f"intents/{name}.md #a finishes")}, "two orders", now)
        status, one = self.intent(f"intents/{name}.md")
        self.assertEqual((one["planned"], one["grew"]), (3, 1))
        return one["grew_at"], int(datetime.fromisoformat(status["time"]).timestamp()), born

    def test_grew_at_of_an_older_intent_is_the_weeks_cutoff(self):
        grew_at, at, _ = self.grown_at("older", 9 * 86400)
        self.assertEqual(grew_at, datetime.fromtimestamp(at - 7 * 86400, timezone.utc).isoformat())

    def test_grew_at_of_a_younger_intent_is_its_first_commit(self):
        grew_at, _, born = self.grown_at("younger", 2 * 86400)
        self.assertEqual(grew_at, datetime.fromtimestamp(born, timezone.utc).isoformat())
        self.assertRegex(grew_at, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$")

    def test_younger_intent_keeps_a_family_merged_by_its_round_when_a_later_round_was_cut_before_it(self):
        now = int(time.time())
        young = "# Young\n\n## Map\n### Now\n- plans/young.md — work\n  - First #a\n"
        self.commit_at({
            "orders/001-a.md": order("A", "intents/young.md #a part"),
            "orders/001-round-2.md": round_order("001", 2, "orders/001-a.md", "A"),
            "orders/001-round-3.md": round_order("001", 3, "orders/001-round-2.md", "A"),
            "orders/002-a-end.md": order("A end", "intents/young.md #a finishes"),
        }, "orders ten days ago", now - 10 * 86400)
        merged = self.git("rev-parse", "HEAD")
        self.result("001-round-2", state="done", merged=merged)
        self.commit_at({"orders/001-round-3.cut": "Unused.\n"}, "cut nine days ago", now - 9 * 86400)
        # The intent arrives 3 days ago: its own first commit is the baseline, read with the same receipts as today.
        self.commit_at({"intents/young.md": young, "plans/young.md": "# Young\n- orders/001-a.md\n- orders/002-a-end.md\n"},
                       "intent three days ago", now - 3 * 86400)
        self.commit_at({"README.md": "Docs only.\n"}, "today", now)
        _, one = self.intent("intents/young.md")
        self.assertEqual({k: one[k] for k in ("merged", "planned", "grew")}, {"merged": 1, "planned": 2, "grew": 0})

    def test_every_planned_family_merged_reads_built_and_each_line_keeps_its_state(self):
        now = int(time.time())
        two = "# Two\n\n## Map\n### Now\n- plans/two.md — work\n  - First #a\n  - Second #b\n"
        head = self.commit_at({
            "intents/two.md": two,
            "plans/two.md": "# Two\n- orders/001-a.md\n- orders/002-b.md\n- orders/003-top.md\n",
            "orders/001-a.md": order("A", "intents/two.md #a part"),
            "orders/002-b.md": order("B", "intents/two.md #b finishes"),
            "orders/003-top.md": order("Top", "intents/two.md on top"),
        }, "file all", now)
        self.result("001-a", state="done", merged=head)
        self.result("002-b", state="done", merged=head)
        _, half = self.intent("intents/two.md")
        self.assertEqual({k: half[k] for k in ("merged", "planned")}, {"merged": 2, "planned": 3})
        self.assertNotEqual(half["state"], "built")
        self.result("003-top", state="done", merged=head)
        status, whole = self.intent("intents/two.md")
        self.assertEqual({k: whole[k] for k in ("merged", "planned", "state")}, {"merged": 3, "planned": 3, "state": "built"})
        self.assertEqual({s["key"]: s["state"] for s in whole["steps"]}, {"#a": "stuck", "#b": "built"})
        self.assertEqual(status["book"]["intents"][-1]["intent"], "intents/two.md")
    def test_baseline_takes_a_landing_only_when_its_receipt_names_a_commit_the_baseline_holds(self):
        now = int(time.time())
        self.commit_at({
            "intents/two.md": "# Two\n\n## Map\n### Now\n- plans/two.md — work\n  - First #a\n",
            "plans/two.md": "# Two\n- orders/001-a.md\n- orders/002-b.md\n- orders/003-end.md\n",
            "orders/001-a.md": order("A", "intents/two.md #a part"),
            "orders/001-round-2.md": round_order("001", 2, "orders/001-a.md", "A"),
            "orders/002-b.md": order("B", "intents/two.md #a part"),
            "orders/002-round-2.md": round_order("002", 2, "orders/002-b.md", "B"),
            "orders/003-end.md": order("End", "intents/two.md #a finishes"),
        }, "file ten days ago", now - 10 * 86400)
        early = self.commit_at({"a.md": "A, landed by hand.\n"}, "land A nine days ago", now - 9 * 86400)
        self.commit_at({"orders/001-round-2.cut": "Unused.\n", "orders/002-round-2.cut": "Unused.\n"},
                       "cut both later rounds eight days ago", now - 8 * 86400)
        late = self.commit_at({"b.md": "B, merged by its run.\n"}, "merge B five days ago", now - 5 * 86400)
        # A's receipt is written today in short capitals, yet names a commit the baseline holds: A counts at both dates.
        hand = self.repo / ".ceo" / "landed-by-hand" / "001-a"
        hand.parent.mkdir(parents=True, exist_ok=True)
        hand.write_text(early[:10].upper() + "\n")
        # B's run record names a commit after the baseline: B was a cut family then, a merged one now.
        self.result("002-b", state="done", merged=late)
        _, one = self.intent("intents/two.md")
        self.assertEqual({k: one[k] for k in ("merged", "planned", "grew")}, {"merged": 2, "planned": 3, "grew": 1})

    def legacy_hand(self, landed_days, marked_days):
        """A family filed eleven days ago whose first attempt is landed by hand (a marker naming no commit, dated
        marked_days ago) and whose later round was cut eight days ago; then a documentation-only commit today."""
        now = int(time.time())
        self.commit_at({
            "intents/count.md": "# Count\n\n## Map\n### Now\n- plans/count.md — work\n  - Step A #a\n",
            "plans/count.md": "# Count\n- orders/001-preview.md\n- orders/002-finish.md\n",
            "orders/001-preview.md": order("Preview", "intents/count.md #a part"),
            "orders/001-round-2.md": round_order("001", 2, "orders/001-preview.md"),
            "orders/002-finish.md": order("Finish", "intents/count.md #a finishes"),
        }, "file the work", now - 11 * 86400)
        self.commit_at({"preview.md": "Built by hand.\n"}, "land the preview by hand", now - landed_days * 86400)
        marker = self.repo / ".ceo" / "landed-by-hand" / "001-preview"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
        os.utime(marker, (now - marked_days * 86400,) * 2)
        self.commit_at({"orders/001-round-2.cut": "Unused.\n"}, "retire the later round", now - 8 * 86400)
        self.commit_at({"README.md": "Only documentation.\n"}, "document the work", now)
        _, one = self.intent()
        return {k: one[k] for k in ("merged", "planned", "grew")}

    def test_a_legacy_hand_marker_before_the_baseline_counts_the_same_at_both_dates_and_earns_no_merge(self):
        self.assertEqual(self.legacy_hand(10, 10), {"merged": 0, "planned": 2, "grew": 0})

    def test_a_legacy_hand_marker_after_the_baseline_revives_its_family_as_growth_and_earns_no_merge(self):
        # The marker is dated two days ago: seven days ago the family was cut, today a hand landing settles it.
        self.assertEqual(self.legacy_hand(2, 2), {"merged": 0, "planned": 2, "grew": 1})

    def test_a_legacy_hand_marker_after_the_baseline_commit_but_before_the_cutoff_counts_the_same_at_both_dates(self):
        # Baseline is the cut eight days ago; the marker, seven and a half days old, came after it yet before the cutoff.
        self.assertEqual(self.legacy_hand(9, 7.5), {"merged": 0, "planned": 2, "grew": 0})

    def test_one_main_commit_at_both_dates_counts_only_the_hand_markers_the_cutoff_saw(self):
        now = int(time.time())
        head = self.commit_at({
            "intents/count.md": "# Count\n\n## Map\n### Now\n- plans/count.md — work\n  - Step A #a\n",
            "plans/count.md": "# Count\n- orders/001-preview.md\n- orders/002-finish.md\n- orders/003-sketch.md\n",
            "orders/001-preview.md": order("Preview", "intents/count.md #a part"),
            "orders/001-round-2.md": round_order("001", 2, "orders/001-preview.md"), "orders/001-round-2.cut": "Unused.\n",
            "orders/002-finish.md": order("Finish", "intents/count.md #a finishes"),
            "orders/003-sketch.md": order("Sketch", "intents/count.md #a part"),
            "orders/003-round-2.md": round_order("003", 2, "orders/003-sketch.md"), "orders/003-round-2.cut": "Unused.\n",
        }, "file the work, both later rounds cut", now - 10 * 86400)
        for slug, days in (("001-preview", 9), ("003-sketch", 2)):  # one marker the cutoff saw, one written since
            marker = self.repo / ".ceo" / "landed-by-hand" / slug
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
            os.utime(marker, (now - days * 86400,) * 2)
        status, one = self.intent()
        self.assertEqual(status["main"], head)
        self.assertEqual({k: one[k] for k in ("merged", "planned", "grew")}, {"merged": 0, "planned": 3, "grew": 1})

    def test_phone_and_wall_draw_a_built_intent_by_its_waiting_step_and_hide_a_finished_one(self):
        from datetime import datetime
        from test_phone_glance import Parts
        from tools import glance
        now = int(time.time())
        part = "# Part\n\n## Map\n### Now\n- plans/part.md — work\n  - Begin it #a\n"
        whole = "# Whole\n\n## Map\n### Now\n- plans/whole.md — work\n  - End it #a\n"
        head = self.commit_at({
            "intents/part.md": part, "plans/part.md": "# Part\n- orders/001-a.md\n",
            "orders/001-a.md": order("A", "intents/part.md #a part"),
            "intents/whole.md": whole, "plans/whole.md": "# Whole\n- orders/002-b.md\n",
            "orders/002-b.md": order("B", "intents/whole.md #a finishes"),
        }, "file both", now)
        self.result("001-a", state="done", merged=head)
        self.result("002-b", state="done", merged=head)
        status, one = self.intent("intents/part.md")
        self.assertEqual((one["state"], [s["state"] for s in one["steps"]]), ("built", ["stuck"]))
        self.assertEqual(self.intent("intents/whole.md")[1]["state"], "built")
        live, shown = glance.bar(status["book"])
        self.assertEqual((live["intent"], shown), ("intents/part.md", True), "the waiting step does not keep its intent the bar")
        alone = {**status, "book": {**status["book"], "intents": [i for i in status["book"]["intents"] if i["intent"] != "intents/part.md"]}}
        for one, row, folded in ((status, ["100%"], []), (alone, [], ["nothing open"])):
            parts = Parts(glance.page([("repo.json", json.dumps(one))], datetime.fromisoformat(status["time"]), ""))
            self.assertEqual((parts.said("pc"), parts.said("pq")), (row, folded))


if __name__ == "__main__":
    unittest.main()
