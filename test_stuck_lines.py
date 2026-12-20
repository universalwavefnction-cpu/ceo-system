"""Stuck plan lines (blocked by cut, invalid, missing) move again via readiness, unfiled stops and revise after."""
import json
import os
import shlex
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

import ceo
import ceo_decisions
import ceo_movers
from test_ceo import order_text
from test_tick import TickCase


class StuckLines(TickCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.quiet)

    def quiet(self):
        held = lambda *globs: any(ceo.held(p) for root, glob in globs for p in root.glob(glob) if p.is_file())
        home, ours = self.tmp / "ceo", self.repo / ".ceo"
        self.wait_for(lambda: not held((home, "memory/*"), (ours, "plan-starts/*"), (ours, "decisions/*/launch")),
                      "every agent ended", 120)
        self.wait_for(lambda: not held((ours, "locks/*"), (ours, "decisions/*/lock")), "every lock freed", 120)

    def set_decider(self, script, extra_toml="stall_minutes = 0\n"):
        seen = self.tmp / f"seen-{len(list(self.tmp.glob('seen-*')))}.jsonl"
        path = self.tmp / f"decider-{len(list(self.tmp.glob('decider-*')))}.py"
        path.write_text(script)
        cmd = json.dumps(shlex.join([sys.executable, "-B", str(path), str(seen)]))
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write(f"ceo = {cmd}\n{extra_toml}")
        return seen

    def tick_until_done(self, check, what, limit=180):
        args = ("--worker", self.model("build"), "--reviewer", self.model("clean"))
        deadline = time.monotonic() + limit
        while not check():
            self.assertLess(time.monotonic(), deadline, f"timed out waiting for: {what}")
            self.tick(*args)
            time.sleep(0.25)

    def test_blocked_by_cut_and_missing_plan_line_move_again_and_repoint_only_own_line(self):
        seen = self.set_decider(r'''
import json, sys
quoted = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])
stall = quoted["stall"]
open(sys.argv[1], "a").write(json.dumps({"stall": stall, "ready": quoted.get("ready.json")}) + "\n")
def text(title):
    return f"# {title}\n\nServes: on top\n\n## Goal\nDo it.\n\n## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nAnything else.\n"
if stall.get("state") == "unfiled":
    print(json.dumps({"decision": "file", "reason": "Filed as planned.", "order": text("C as planned")}))
elif stall["slug"] == "002-b":
    print(json.dumps({"decision": "revise", "reason": "Blocker cut; waits for nothing.", "order": text("B again"), "after": []}))
else:
    print(json.dumps({"decision": "cut", "reason": "Not this stop."}))
''')
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "wave.md").write_text(
            "# Wave\n\nat once 3\n\n"
            "- orders/001-a.md — a\n"
            "- orders/002-b.md after 001 — b\n"
            "- orders/004-c.md — c\n"
            "- orders/005-d.md after 002 — d\n"
        )
        for name in ("001-a", "002-b", "005-d"):
            (self.repo / "orders" / f"{name}.md").write_text(order_text("test -f built", title=name))
        (self.repo / "orders" / "001-a.cut").write_text("cut by CEO\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "blocked line, dependent line, and missing line")

        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        ready = ceo.read_json(self.repo / ".ceo" / "ready" / "002-b.json")
        self.assertTrue(str(ready.get("reason", "")).startswith("blocked by cut 001"), ready)
        self.assertTrue((self.repo / ".ceo" / "unfiled" / "004-c.json").is_file())

        self.tick_until_done(lambda: bool(list((self.repo / "orders").glob("006-*.md"))), "revision of 002-b filed")
        rev_name = next((self.repo / "orders").glob("006-*.md")).name
        self.assertTrue((self.repo / "orders" / "002-b.cut").is_file())
        plan = (self.repo / "plans" / "wave.md").read_text()
        self.assertIn(f"- orders/{rev_name} — b", plan)
        self.assertNotIn(f"- orders/{rev_name} after", plan)
        self.assertIn("- orders/005-d.md after 006 — d", plan)

        self.tick_until_done(lambda: (self.repo / "orders" / "004-c.md").is_file(), "004-c filed at listed path")
        self.tick_until_done(lambda: all((self.run_dir(s) / "result.json").is_file()
                                         for s in (Path(rev_name).stem, "004-c")), "revised and filed orders ran")
        self.assertFalse((self.repo / ".ceo" / "unfiled" / "004-c.json").exists())
        rows = [json.loads(line) for line in seen.read_text().splitlines()]
        b_row = next(r for r in rows if r["stall"]["slug"] == "002-b")
        self.assertEqual(b_row["ready"]["reason"], "blocked by cut 001")
        self.assertEqual([r["stall"]["slug"] for r in rows if r["stall"]["slug"] in ("002-b", "004-c")],
                         ["002-b", "004-c"])
        self.assertFalse(any(r["stall"]["slug"].startswith("001") for r in rows))
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

    def test_a_start_handed_to_its_child_is_no_stall_until_the_child_lets_go(self):
        # Round 2's cause: the pass that spawned 004-c's run saw it ready, its run lock not yet claimed, and stopped it.
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("stall_minutes = 0\n")
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "wave.md").write_text("# Wave\n\n- orders/004-c.md — c\n")
        (self.repo / "orders" / "004-c.md").write_text(order_text("test -f built", title="C"))
        self.git("add", "-A")
        self.git("commit", "-qm", "one planned line")
        since = datetime.fromtimestamp(time.time() - 60, timezone.utc).isoformat()
        for folder in ("ready", "plan-starts"):
            (self.repo / ".ceo" / folder).mkdir(parents=True, exist_ok=True)
        ceo.write_json(self.repo / ".ceo" / "ready" / "004-c.json", {"since": since, "reason": ""})
        launch = ceo.claim(self.repo / ".ceo" / "plan-starts" / "004-c")  # as start() hands it to the run's child
        try:
            ceo.watch_stalls(self.repo)
            self.assertFalse((self.repo / ".ceo" / "stalls" / "004-c.json").exists(), "a handed start was stopped")
        finally:
            os.close(launch)
        ceo.watch_stalls(self.repo)  # its child gone with no run: the ready order is stopped as before
        self.assertEqual(ceo.read_json(self.repo / ".ceo" / "stalls" / "004-c.json").get("state"), "ready")

    def test_a_pass_that_archives_a_draft_and_stops_an_unfiled_line_stops_that_line_once(self):
        seen = self.set_decider(r'''
import json, sys
stall = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])["stall"]
open(sys.argv[1], "a").write(json.dumps(stall) + "\n")
text = "# C as planned\n\nServes: on top\n\n## Goal\nDo it.\n\n## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n"
answer = {"decision": "file", "reason": "Set the draft aside."}
if stall.get("path"):
    answer = {"decision": "file", "reason": "Filed as planned.", "order": text}
elif stall.get("state") != "unfiled":
    answer = {"decision": "cut", "reason": "Not this stop."}
print(json.dumps(answer))
''', extra_toml="stall_minutes = 0\ndraft_minutes = 0\n")
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "wave.md").write_text("# Wave\n\n- orders/004-c.md — c\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "a missing plan line")
        (self.repo / "drafts" / "orders").mkdir(parents=True, exist_ok=True)
        (self.repo / "drafts" / "orders" / "x.md").write_text(order_text("test -f built", title="X"))
        old = time.time() - 120  # older than the line's stop: the draft is decided first, then set aside beside it
        os.utime(self.repo / "drafts" / "orders" / "x.md", (old, old))
        archived = self.repo / ".ceo" / "drafts" / "x.dropped.md"
        self.tick_until_done(lambda: archived.is_file() and (self.run_dir("004-c") / "result.json").is_file(),
                             "x set aside and 004-c filed and run")
        self.quiet()
        stops = [json.loads(line) for line in seen.read_text().splitlines()]
        before_run = [(one["slug"], one["state"]) for one in stops if one["state"] in ("unfiled", "ready")]  # a done run may stop
        self.assertEqual(before_run, [("draft-x", "unfiled"), ("004-c", "unfiled")], stops)

    def test_invalid_order_alone_and_in_plan_decided_and_revised(self):
        seen = self.set_decider(r'''
import json, sys
quoted = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])
stall = quoted["stall"]
open(sys.argv[1], "a").write(json.dumps({"slug": stall["slug"], "ready": quoted.get("ready.json")}) + "\n")
order = f"# Fixed {stall['slug']}\n\nServes: on top\n\n## Goal\nFixed.\n\n## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n"
print(json.dumps({"decision": "revise", "reason": "Mended invalid order.", "order": order}))
''')
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "p.md").write_text(
            "# P\n\nat once 2\n\n- orders/002-bad-plan.md — bad in plan\n- orders/003-after.md after 002 — after bad\n"
        )
        (self.repo / "orders" / "001-bad-alone.md").write_text("# Broken alone\n\n## Goal\nMissing test.\n")
        (self.repo / "orders" / "002-bad-plan.md").write_text("# Broken plan\n\n## Goal\nMissing test.\n")
        (self.repo / "orders" / "003-after.md").write_text(order_text("test -f built", title="After"))
        self.git("add", "-A")
        self.git("commit", "-qm", "invalid alone and invalid in plan")

        self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        for slug in ("001-bad-alone", "002-bad-plan"):
            reason = ceo.read_json(self.repo / ".ceo" / "ready" / f"{slug}.json").get("reason", "")
            self.assertTrue(reason.startswith("invalid: "), (slug, reason))

        self.tick_until_done(lambda: (self.repo / "orders" / "001-bad-alone.cut").is_file()
                             and (self.repo / "orders" / "002-bad-plan.cut").is_file(),
                             "both invalid orders cut and revised")
        revs = sorted(p for p in (self.repo / "orders").glob("*.md")
                      if p.name not in ("001-bad-alone.md", "002-bad-plan.md", "003-after.md"))
        self.assertEqual(len(revs), 2, revs)
        plan = (self.repo / "plans" / "p.md").read_text()
        plan_rev = next(p for p in revs if "002-bad-plan" in p.read_text())
        self.assertIn(f"- orders/{plan_rev.name} — bad in plan", plan)
        self.assertIn(f"- orders/003-after.md after {plan_rev.name[:3]} — after bad", plan)
        self.tick_until_done(lambda: all((self.run_dir(p.stem) / "result.json").is_file() for p in revs),
                             "both revised orders ran")
        rows = [json.loads(line) for line in seen.read_text().splitlines()]
        mine = [r for r in rows if r["slug"] in ("001-bad-alone", "002-bad-plan")]
        self.assertEqual(sorted(r["slug"] for r in mine), ["001-bad-alone", "002-bad-plan"])
        self.assertTrue(all(str(r["ready"].get("reason", "")).startswith("invalid: ") for r in mine))
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

    def test_waiting_line_whose_blocker_is_cut_is_repointed_with_unchanged_text(self):
        waiter_text = order_text("test -f built", title="Waiter order")
        self.set_decider(r'''
import json, sys
quoted = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])
stall = quoted["stall"]
if stall["slug"] == "001-blocker":
    print(json.dumps({"decision": "cut", "reason": "Blocker failed permanently."}))
elif stall["slug"] == "002-waiter":
    print(json.dumps({"decision": "revise", "reason": "Re-point off cut blocker.", "order": quoted["orders/002-waiter.md"], "after": []}))
else:
    print(json.dumps({"decision": "cut", "reason": "Unexpected."}))
''')
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "p.md").write_text(
            "# P\n\nat once 2\n\n- orders/001-blocker.md — blocker\n- orders/002-waiter.md after 001 — waiter\n"
        )
        (self.repo / "orders" / "001-blocker.md").write_text(order_text("test -f built", title="Blocker"))
        (self.repo / "orders" / "002-waiter.md").write_text(waiter_text)
        self.git("add", "-A")
        self.git("commit", "-qm", "blocker and waiter")
        # Seed a failed run on 001-blocker so it stalls and the decider cuts it.
        self.run_dir("001-blocker").mkdir(parents=True)
        ceo.write_json(self.run_dir("001-blocker") / "result.json",
                       {"order": "orders/001-blocker.md", "state": "failed", "reason": "failed build"})
        (self.repo / ".ceo" / "ready").mkdir(parents=True, exist_ok=True)
        ceo.write_json(self.repo / ".ceo" / "ready" / "001-blocker.json",
                       {"since": "2020-01-01T00:00:00+00:00", "reason": ""})

        # Before 001-blocker is cut, 002-waiter is waiting for 001 and has no readiness record of its own.
        self.assertEqual(ceo.decide_plans(ceo.plan_snapshot(self.repo))["states"]["plans/p.md", "orders/002-waiter.md"],
                         "waiting for 001")
        self.tick_until_done(lambda: (self.repo / "orders" / "001-blocker.cut").is_file(), "001-blocker cut")
        self.tick_until_done(lambda: (self.repo / "orders" / "002-waiter.cut").is_file(), "002-waiter revised")
        rev = next((self.repo / "orders").glob("003-*.md"))
        plan = (self.repo / "plans" / "p.md").read_text()
        self.assertIn(f"- orders/{rev.name} — waiter", plan)
        self.assertNotIn(f"- orders/{rev.name} after", plan)
        self.tick_until_done(lambda: (self.run_dir(rev.stem) / "result.json").is_file(), "re-pointed revision ran")
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

        # Unit check on transform(): unchanged text with same after or no after is still refused; bad/cyclic after refused.
        files = {"plans/p.md": "# P\n- orders/001-a.md — a\n- orders/002-b.md after 001 — b\n- orders/003-c.md after 002 — c\n",
                 "orders/001-a.md": waiter_text, "orders/002-b.md": waiter_text, "orders/003-c.md": waiter_text}
        stall = {"slug": "002-b", "since": "now", "last_progress": 1, "state": "ready", "last_log": ""}
        for label, extra, want in (
            ("no after", {}, "must change the order"),
            ("same after", {"after": ["001"]}, "must change the order"),
            ("missing number", {"after": ["999"]}, "no filed plan lists"),
            ("cycle", {"after": ["003"]}, "cycle"),
            ("bad format", {"after": ["12"]}, "three-digit"),
        ):
            with self.subTest(label=label):
                raw = json.dumps({"decision": "revise", "reason": "Try.", "order": waiter_text, **extra})
                entry, _ = ceo_decisions.transform(raw, files, stall, 3, "2026-12-16T00:00:00+00:00")
                self.assertEqual(entry["decision"], "ask", entry)
                self.assertIn(want, entry["reason"])

    def test_cut_missing_plan_line_blocks_dependent_which_then_moves(self):
        self.set_decider(r'''
import json, sys
quoted = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])
stall = quoted["stall"]
if stall.get("state") == "unfiled":
    print(json.dumps({"decision": "file", "reason": "Cut the missing step."}))
elif stall["slug"] == "002-dep":
    print(json.dumps({"decision": "revise", "reason": "Unblock from cut missing line.", "order": quoted["orders/002-dep.md"], "after": []}))
else:
    print(json.dumps({"decision": "cut", "reason": "Other."}))
''')
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "p.md").write_text(
            "# P\n\nat once 2\n\n- orders/001-missing.md — missing\n- orders/002-dep.md after 001 — dep\n"
        )
        (self.repo / "orders" / "002-dep.md").write_text(order_text("test -f built", title="Dep"))
        self.git("add", "-A")
        self.git("commit", "-qm", "missing line with dependent")

        self.tick_until_done(lambda: (self.repo / "orders" / "001-missing.cut").is_file(), "missing line cut")
        self.assertIn("Cut the missing step.", (self.repo / "orders" / "001-missing.cut").read_text())
        self.assertEqual(ceo.decide_plans(ceo.plan_snapshot(self.repo))["states"]["plans/p.md", "orders/001-missing.md"], "cut")
        self.assertEqual(ceo.decide_plans(ceo.plan_snapshot(self.repo))["states"]["plans/p.md", "orders/002-dep.md"], "blocked by cut 001")
        self.tick_until_done(lambda: (self.repo / "orders" / "002-dep.cut").is_file(), "dependent revised")
        rev = next((self.repo / "orders").glob("003-*.md"))
        self.tick_until_done(lambda: (self.run_dir(rev.stem) / "result.json").is_file(), "dependent revision ran")
        self.assertFalse((self.repo / ".ceo" / "unfiled" / "001-missing.json").exists())
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

    def test_rearmed_unfiled_stop_decides_again_after_failed_decision(self):
        counter = self.tmp / "calls"
        seen = self.set_decider(f'''
import json, sys
from pathlib import Path
quoted = json.loads(sys.stdin.read().split("Quoted records:\\n", 1)[1])
stall = quoted["stall"]
open(sys.argv[1], "a").write(json.dumps(stall) + "\\n")
c = Path({str(counter)!r})
n = int(c.read_text()) if c.exists() else 0
c.write_text(str(n + 1))
if n < 2:  # refused on initial try and its one second chance, so applied.json records REFUSED and stop() re-arms
    print(json.dumps({{"decision": "file", "reason": "Bad order.", "order": "# Missing sections\\n"}}))
    sys.exit(0)
order = "# Rearmed\\n\\nServes: on top\\n\\n## Goal\\nFiled on retry.\\n\\n## Done when\\n```bash\\ntest -f built\\n```\\n\\n## Not asked\\nOther.\\n"
print(json.dumps({{"decision": "file", "reason": "Filed on re-armed stop.", "order": order}}))
''')
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "p.md").write_text("# P\n\n- orders/001-missing.md — missing\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "missing line for re-arm")

        self.tick_until_done(lambda: (self.repo / "orders" / "001-missing.md").is_file(), "re-armed line filed")
        stops = [s for s in (json.loads(line) for line in seen.read_text().splitlines()) if s.get("state") == "unfiled"]
        # First decision ran twice (initial + one second chance on same since), then re-armed stop ran with new since.
        self.assertEqual(len(stops), 3, stops)
        self.assertEqual([s["slug"] for s in stops], ["001-missing"] * 3)
        self.assertEqual(stops[0]["since"], stops[1]["since"])
        self.assertNotEqual(stops[0]["since"], stops[2]["since"], "re-armed stop did not restart since")
        self.assertGreater(stops[2]["last_progress"], stops[0]["last_progress"])
        self.assertFalse((self.repo / "orders" / "001-missing.cut").exists())
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])
        self.assertIsNone(ceo_movers.stop(self.repo))


    def origin(self):
        origin = self.tmp / "origin.git"
        self.git("init", "-q", "--bare", str(origin))
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "-u", "origin", "main")
        return origin

    def test_due_unfiled_lines_reach_the_decider_beside_the_idle_wake(self):
        # Finding 1's family: unfiled lines due on the first idle tick, two of them, each still reaches the decider.
        seen = self.set_decider(r"""
import json, sys
stop = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])["stall"]
open(sys.argv[1], "a").write(json.dumps(stop) + "\n")
reason = "The next orders are already listed in the plan." if stop["state"] == "idle" else "Cut this unfiled line."
print(json.dumps({"decision": "file", "reason": reason}))
""", extra_toml="")
        since = datetime.fromtimestamp(time.time() - 50 * 60, timezone.utc).isoformat()
        for path, text in {"intents/wave.md": "# Wave\n\n## Map\n### Work\n- plans/wave.md\n",
                           "plans/wave.md": "# Wave\n- orders/001-missing.md — One.\n- orders/002-later.md — Two.\n"}.items():
            (self.repo / path).parent.mkdir(exist_ok=True)
            (self.repo / path).write_text(text)
        self.env.update(GIT_AUTHOR_DATE=since, GIT_COMMITTER_DATE=since)
        self.git("add", "-A")
        self.git("commit", "-qm", "file an intent and its plan")
        del self.env["GIT_AUTHOR_DATE"], self.env["GIT_COMMITTER_DATE"]
        origin = self.origin()
        (self.repo / ".ceo" / "unfiled").mkdir(parents=True)
        for slug in ("001-missing", "002-later"):  # both lines were already missing 50 minutes ago
            ceo.write_json(self.repo / ".ceo" / "unfiled" / f"{slug}.json",
                           {"since": since, "path": f"orders/{slug}.md", "plan": "plans/wave.md"})
        cuts = lambda: self.git("--git-dir", str(origin), "ls-tree", "--name-only", "main", "--", "orders/").split()
        self.tick_until_done(lambda: {"orders/001-missing.cut", "orders/002-later.cut"} <= set(cuts()), "both unfiled lines cut")
        states = [one["state"] for one in map(json.loads, seen.read_text().splitlines())]
        self.assertIn("idle", states)
        self.assertEqual(states.count("unfiled"), 2, states)
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

    def test_invalid_order_whose_decider_asks_the_owner_stays_with_the_decider(self):
        # Finding 2's family: an invalid order, the decider asks the owner on its first try and its second chance.
        seen = self.set_decider(r"""
import json, sys
brief = sys.stdin.read()
open(sys.argv[1], "a").write(json.dumps("The kernel refused your last answer:" in brief) + "\n")
print(json.dumps({"decision": "ask", "kind": "blocker", "question": "Should this broken order be rewritten?",
                  "reason": "It has no done-when.", "pick": "Rewrite it.", "why_yours": "It is your order.",
                  "act": "Decide whether to rewrite it."}))
""")
        (self.repo / "orders" / "001-broken.md").write_text("# Broken\n\n## Goal\nNo done-when.\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "an invalid order")
        args = ("--worker", self.model("build"), "--reviewer", self.model("clean"))
        self.tick(*args)
        ready = self.repo / ".ceo" / "ready" / "001-broken.json"
        first = ceo.read_json(ready)
        self.assertTrue(str(first.get("reason")).startswith("invalid: "), first)
        self.wait_for(lambda: any((self.repo / ".ceo" / "decisions").glob("*/applied.json")), "a decision on 001-broken", 60)
        self.quiet()
        self.tick(*args)
        tries = [json.loads(line) for line in seen.read_text().splitlines()]
        self.assertEqual(tries[:2], [False, True], "the owner ask was not refused back to the decider")
        waiting = [ceo.read_json(p) for p in (self.repo / ".ceo" / "waiting").glob("*.json")]
        self.assertFalse(any(one.get("asks_owner") for one in waiting), waiting)
        self.assertGreater(ceo_movers._ts(ceo.read_json(ready)["since"]), ceo_movers._ts(first["since"]),
                           "the readiness clock was not re-armed after the refused ask")

    def test_merge_receipt_of_a_namesake_number_does_not_land_a_plan_line(self):
        # Finding 3's family: a plan lists 001-planned while an unrelated 001-other merged; the line is not landed.
        self.set_decider(r"""
import json, sys
stop = json.loads(sys.stdin.read().split("Quoted records:\n", 1)[1])["stall"]
order = "# Planned again\n\nServes: on top\n\n## Goal\nDo it.\n\n## Done when\n```bash\ntest -f built\n```\n\n## Not asked\nOther.\n"
print(json.dumps({"decision": "revise", "reason": "Renumber the namesake.", "order": order} if stop["slug"] == "001-planned"
                 else {"decision": "cut", "reason": "Not this stop."}))
""")
        plan, path = "plans/wave.md", "orders/001-planned.md"
        (self.repo / "plans").mkdir()
        (self.repo / plan).write_text(f"# Wave\n- {path} — Build the planned work.\n")
        self.commit_order("001-other.md", order_text("test -f other-output", title="Other work"))
        (self.repo / "other-output").touch()
        self.git("add", "-A")
        self.git("commit", "-qm", "land the unrelated work")
        self.run_dir("001-other").mkdir(parents=True)
        ceo.write_json(self.run_dir("001-other") / "result.json",
                       {"order": "orders/001-other.md", "state": "done", "merged": self.git("rev-parse", "HEAD")})
        self.commit_order("001-planned.md", order_text("test -f planned-output", title="Planned work"))
        state = lambda: ceo.decide_plans(ceo.plan_snapshot(self.repo))["states"][plan, path]
        self.assertTrue(state().startswith("invalid: it shares number 001 with `orders/001-other.md`"), state())
        self.tick_until_done(lambda: (self.repo / "orders" / "001-planned.cut").is_file(), "the namesake line revised")
        revision = next(p for p in (self.repo / "orders").glob("*.md") if p.name not in ("001-other.md", "001-planned.md"))
        self.assertNotEqual(revision.name[:3], "001")
        self.assertIn(f"- orders/{revision.name} — Build the planned work.", (self.repo / plan).read_text())
        self.assertEqual(ceo.decide_plans(ceo.plan_snapshot(self.repo))["states"][plan, f"orders/{revision.name}"] != "merged", True)
        self.assertFalse((self.repo / "planned-output").exists())
        self.assertEqual(list((self.repo / ".ceo" / "waiting").glob("*.json")), [])

    def test_a_namesakes_start_never_supersedes_a_decision_but_its_own_does(self):
        # Finding 1's family: a lock and a run record of 001-zeta, started after the stop, leave 001-alpha's decision standing.
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "fix.md").write_text("# Fix\n- orders/001-alpha.md\n")
        self.commit_order("001-alpha.md", "# Missing a proof\n\n## Goal\nDo the work.\n")
        self.commit_order("001-zeta.md", order_text("test -f built", title="Zeta"))
        stall, later = {"slug": "001-alpha", "state": "ready", "last_progress": time.time() - 60}, ceo.now("microseconds")
        (self.repo / ".ceo" / "locks").mkdir(parents=True, exist_ok=True)
        ceo.write_json(self.repo / ".ceo" / "locks" / "001-zeta.json", {"started": later})
        self.run_dir("001-zeta").mkdir(parents=True)
        ceo.write_json(self.run_dir("001-zeta") / "result.json", {"order": "orders/001-zeta.md", "state": "done", "started": later})
        head = self.git("rev-parse", "HEAD")
        self.assertFalse(ceo_decisions.superseded(self.repo, stall, head))
        self.run_dir("001-alpha").mkdir(parents=True)
        ceo.write_json(self.run_dir("001-alpha") / "result.json", {"order": "orders/001-alpha.md", "state": "failed", "started": later})
        self.assertTrue(ceo_decisions.superseded(self.repo, stall, head))

    def test_revising_a_namesake_keeps_each_plans_own_reading_of_the_old_number(self):
        # Finding 2's family: a local after 001 follows the revision; an after naming 001 across plans waits on both namesakes.
        files = {"plans/other.md": "# Other\n- orders/001-other.md\n",
                 "plans/planned.md": "# Planned\n- orders/001-planned.md\n- orders/002-next.md after 001\n",
                 "plans/cross.md": "# Cross\n- orders/005-cross.md after 001\n",
                 **{f"orders/{s}.md": order_text(f"test -f {s}", title=s) for s in ("001-other", "001-planned", "002-next", "005-cross")}}
        answer = {"decision": "revise", "reason": "Give it its own number.", "order": order_text("test -f p", title="Planned again")}
        entry, writes = ceo_decisions.transform(json.dumps(answer), files, {"slug": "001-planned", "state": "ready", "last_progress": 0},
                                                3, "2026-12-17T00:00:00+00:00", {"ready.json": {"reason": "invalid: it shares number 001"}})
        self.assertEqual(entry["decision"], "revise", entry)
        self.assertEqual(writes["plans/planned.md"], "# Planned\n- orders/006-planned-again.md\n- orders/002-next.md after 006\n")
        self.assertEqual(writes["plans/cross.md"], "# Cross\n- orders/005-cross.md after 001, 006\n")
        self.assertNotIn("plans/other.md", writes)

    def test_a_cut_namesake_outside_any_plan_keeps_a_legacy_rounds_merge(self):
        # Finding 3's family: 001-extra, listed nowhere, cut unrun; 001-original merged in its legacy round 3, its dependent may start.
        plan = "plans/original.md"
        (self.repo / "plans").mkdir()
        (self.repo / plan).write_text("# Original\n- orders/001-original.md\n- orders/002-dependent.md after 001\n")
        for name, title in (("001-original", "Original"), ("001-round-2", ""), ("001-round-3", ""), ("002-dependent", "Dependent")):
            head = f"# Round {name[-1]}\nROUND: {name[-1]}\n" if not title else ""
            self.commit_order(f"{name}.md", head + order_text("test -f out", title=title))
        for slug, state in (("001-original", "failed"), ("001-round-2", "failed"), ("001-round-3", "done")):
            self.run_dir(slug).mkdir(parents=True)
            merged = {"merged": self.git("rev-parse", "HEAD")} if state == "done" else {}
            ceo.write_json(self.run_dir(slug) / "result.json", {"order": f"orders/{slug}.md", "state": state, **merged})
        self.commit_order("001-extra.md", order_text("test -f extra", title="Extra"))
        states = lambda: ceo.decide_plans(ceo.plan_snapshot(self.repo))["states"]
        want = ("merged", "eligible")
        self.assertEqual((states()[plan, "orders/001-original.md"], states()[plan, "orders/002-dependent.md"]), want, states())
        self.commit_order("001-extra.cut", "Dropped unrun.\n")
        self.assertEqual((states()[plan, "orders/001-original.md"], states()[plan, "orders/002-dependent.md"]), want, states())

    def test_return_screen_counts_a_plans_merges_by_its_own_lines(self):
        # Finding 4's family: a plan of two lines, 002 merged and 001 unrun beside a merged namesake 001-other, is 1 of 2.
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "wave.md").write_text("# Wave\n- orders/001-planned.md\n- orders/002-second.md\n")
        for slug in ("001-other", "001-planned", "002-second"):
            self.commit_order(f"{slug}.md", order_text(f"test -f {slug}", title=slug))
        for slug in ("001-other", "002-second"):
            self.run_dir(slug).mkdir(parents=True)
            ceo.write_json(self.run_dir(slug) / "result.json", {"order": f"orders/{slug}.md", "state": "done", "merged": self.git("rev-parse", "HEAD")})
        ceo.write_return(self.repo, ceo.plan_snapshot(self.repo), [])
        screen = (self.repo / "RETURN.md").read_text()
        self.assertIn("- `plans/wave.md` Wave: 1 of 2 orders merged", screen)
        self.assertNotIn(": done", screen.splitlines()[0])


if __name__ == "__main__":
    unittest.main()
