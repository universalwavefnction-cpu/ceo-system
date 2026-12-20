"""A dependent reads its parent once, the same way, wherever its start is decided (orders/632): parent_reading(), the
parent's order family judged by its latest round on origin's main as just fetched, at the decision to start, at the
run's start and at the rebuild pass. The table of the parent's states against where it is read; the four findings of
order 579's third review, and the three of order 632's, as whole scenes through the real tick and door; the thirteen
commands of 579's earlier reviews; and its four outcome scenes, moved here from test_depot."""
import contextlib, json, os, re, shlex, sys, tempfile, time, unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_train
import test_depot
from test_ceo import order_text
from test_depot import yes
from test_tick import CEO

# The parent's states, each made by the Table method of its name, against where it is read: what its dependent does.
TABLE = {"whose_yes_is_held": ("carries", "carries", "none"), "whose_yes_a_red_check_used_up": ("waits", "refused", "none"),
         "cut_in_the_folder": ("waits", "refused", "filed"), "cut_on_origin_only": ("waits", "refused", "filed"),
         "with_a_new_round_filed": ("waits", "refused", "none"), "merged_and_swept": ("ordinary", "refused", "none")}
POINTS = ("the_decision_to_start", "the_runs_start", "the_rebuild_pass")


class Table(test_depot.Scene):
    def setUp(self):
        super().setUp()
        self.parent_and_dependent()

    def cell(self, state, point):
        if point == "the_rebuild_pass":  # built on the parent's yes before the parent's state changes, unreviewed
            run = self.ceo("run", "orders/982-b.md", "--worker", self.model("own"), "--carries", "981-a")
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        getattr(self, state)()
        getattr(self, point)(TABLE[state][POINTS.index(point)])

    def whose_yes_is_held(self):
        pass

    def whose_yes_a_red_check_used_up(self):
        (self.repo / "moved.txt").write_text("main moved: the parent's done-when fails on the joined commit\n")
        self.commit_all("main moves")
        said = self.doors(1)
        self.assertTrue(self.read("981-a")["ceo_merge"].get("tried"), said)

    def cut_in_the_folder(self):
        (self.repo / "orders" / "981-a.cut").write_text("cut by the CEO\n")

    def cut_on_origin_only(self):
        self.owner({"orders/981-a.cut": "cut by the CEO\n"})

    def with_a_new_round_filed(self):
        self.owner({"orders/981-round-2.md": self.first_round("981")})

    def merged_and_swept(self):
        said = self.doors(1)
        self.assertEqual(self.states().get("981-a"), "MERGED", said)
        self.swept("981-a")

    def the_decision_to_start(self, expected):
        said = self.decided()
        started = "ceo: started the run of orders/982-b.md" in said
        self.assertEqual(started, expected != "waits", said)
        if started:
            found, lock = self.read("982-b"), json.loads((self.repo / ".ceo" / "locks" / "982-b.json").read_text())
            self.assertEqual(found["state"], "done", found.get("reason"))
            self.assertEqual(found.get("carries"), self.carry if expected == "carries" else None, found)
            self.git("merge-base", "--is-ancestor", self.parent, lock["base"])  # on its parent's work, or a main holding it

    def the_runs_start(self, expected):
        run = self.ceo("run", "orders/982-b.md", "--worker", self.model("own"), "--source", self.source, "--carries", "981-a")
        made = (self.repo / ".ceo" / "wt" / "982-b").exists()
        if expected == "refused":
            self.assertNotEqual(run.returncode, 0, run.stdout)
            self.assertFalse(made, run.stdout + run.stderr)
        else:
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(self.read("982-b").get("carries"), self.carry)
            self.assertEqual(json.loads((self.repo / ".ceo" / "locks" / "982-b.json").read_text())["base"], self.parent)

    def the_rebuild_pass(self, expected):
        said = self.decided(idle=True)
        self.assertEqual(self.rounds(), ["orders/982-round-2.md"] if expected == "filed" else [], said)


for state in TABLE:
    for point in POINTS:
        setattr(Table, f"test_a_parent_{state}_read_at_{point}", lambda self, state=state, point=point: self.cell(state, point))


class Findings(test_depot.Scene):
    """Order 579's third review: each finding, failing on its round 3 head 5269ff8, as a whole scene."""
    def test_a_yes_used_up_by_a_red_check_during_the_refresh_stops_the_start(self):
        self.parent_and_dependent()
        (self.repo / "moved.txt").write_text("main moved: the parent's done-when fails on the joined commit\n")
        self.commit_all("main moves")
        self.armed("run", door=True)  # the run the tick starts refreshes origin's main: the door's red check meanwhile
        said = self.decided()
        door = self.door_log.read_text() if self.door_log.exists() else ""
        self.assertIn("ceo: started the run of orders/982-b.md", said, "the tick did not decide to start at the yes")
        self.assertTrue(self.fired() and self.read("981-a")["ceo_merge"].get("tried"), door)
        self.assertFalse((self.repo / ".ceo" / "wt" / "982-b").exists(), "the run made a worktree on a yes used up")
        self.assertFalse(self.run_dir("982-b").exists(), "the run recorded a start on a yes used up")
        self.assertEqual(self.states().get("981-a"), "OPEN", door)

    def test_two_plans_listing_two_rounds_of_one_parent_count_it_once(self):
        plans = self.repo / "plans"
        plans.mkdir()
        (plans / "first.md").write_text("# First\n- orders/001-a.md\n")
        (plans / "second.md").write_text("# Second\n- orders/001-round-2.md\n")
        (plans / "child.md").write_text("# Child\n- orders/003-c.md after 001\n")
        (self.repo / "orders" / "001-a.md").write_text(order_text("test -f 001-a.txt", title="Piece 001-a"))
        (self.repo / "orders" / "003-c.md").write_text(order_text("test -f 003-c.txt", title="Piece 003-c"))
        self.commit_order("001-round-2.md", order_text("test -f 001-round-2.txt", title="Piece 001").replace(
            "\n\n## Goal", test_depot.ROUND_2.format("001-a"), 1))
        run = self.ceo("run", "orders/001-round-2.md", "--worker", self.model("own"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.ceo("review", "orders/001-round-2.md", "--reviewer", self.model("clean"))
        head = yes(self, "001-round-2")
        said = self.decided()
        self.assertIn("ceo: started the run of orders/003-c.md", said, "one unmerged family was counted twice")
        self.assertEqual(self.read("003-c").get("carries"), {"order": "orders/001-round-2.md", "slug": "001-round-2", "head": head})
        self.ceo("review", "orders/003-c.md", "--reviewer", self.model("clean"))
        said = self.doors(1)
        self.assertEqual(self.checked(), [{"001-round-2", "003-c"}], said)
        self.assertEqual(self.states(), {"001-round-2": "MERGED", "003-c": "MERGED"}, said)

    def test_a_swept_parent_whose_slug_differs_from_its_file_still_reads_merged(self):
        files = {"orders/001-first--piece.md": "001-first-piece", "orders/002-b.md": "002-b", "orders/003-c.md": "003-c"}
        for path, slug in files.items():
            (self.repo / path).write_text(order_text(f"test -f {slug}.txt", title=f"Piece {slug}"))
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "depot.md").write_text("# Depot\nat once 3\n- orders/001-first--piece.md\n"
                                                      "- orders/002-b.md after 001\n- orders/003-c.md after 002\n")
        self.commit_all("the plan")
        run = self.ceo("run", "orders/001-first--piece.md", "--worker", self.model("own"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.ceo("review", "orders/001-first--piece.md", "--reviewer", self.model("clean"))
        first = yes(self, "001-first-piece")
        said = self.decided()  # the parent starts at its own parent's yes
        self.assertIn("ceo: started the run of orders/002-b.md", said)
        self.assertEqual(self.read("002-b")["carries"]["head"], first)
        said = self.doors(1)
        self.assertEqual(self.states().get("001-first-piece"), "MERGED", said)
        self.ceo("review", "orders/002-b.md", "--reviewer", self.model("clean"))
        head = yes(self, "002-b")
        self.swept("001-first-piece")
        said = self.decided()
        self.assertIn("ceo: started the run of orders/003-c.md", said, "the swept merged piece read as unmerged again")
        self.assertEqual(self.read("003-c").get("carries"), {"order": "orders/002-b.md", "slug": "002-b", "head": head})

    def test_a_stale_local_ref_does_not_hide_a_live_parent_round_on_origin(self):
        self.parent_and_dependent()
        self.assertIn("ceo: started the run of orders/982-b.md", self.decided())
        self.assertEqual(self.read("982-b")["carries"]["head"], self.parent)
        (self.repo / "orders" / "981-a.cut").write_text("cut by the CEO\n")
        self.commit_all("cut the parent's first round")
        push = self.owner({"orders/981-round-2.md": self.first_round("981")}, push=False)
        self.armed("tick", after=push)  # a new round of the parent reaches origin just after the tick fetched it
        said = self.decided(idle=True)
        self.assertTrue(self.fired() and self.on_origin("refs/heads/main:orders/981-round-2.md"), said)
        self.assertEqual(self.rounds(), [], f"982-b was filed again though its parent's family is open on origin{said}")


class Spent(test_depot.Scene):
    """Order 632's review of 4d7152d: each finding, failing there, as a whole scene."""
    def test_a_yes_the_door_uses_up_during_admission_stops_the_start(self):
        self.parent_and_dependent()
        (self.repo / "moved.txt").write_text("main moved: the parent's done-when fails on the joined commit\n")
        quota = self.tmp / "quota.py"  # admission asks it for the quota, and meanwhile the real door tries the parent's yes
        quota.write_text("import subprocess, sys\nwith open(sys.argv[2], 'w') as log:\n"
                         "    subprocess.run([sys.executable, sys.argv[1], 'door'], stdout=log, stderr=log)\nprint(100)\n")
        command = shlex.join([sys.executable, str(quota), str(CEO), str(self.door_log)])
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write(f"\n[quota_cmd]\nclaude = {json.dumps(command)}\n")
        self.commit_all("main moves")
        run = self.ceo("run", "orders/982-b.md", "--worker", self.model("own"), "--source", self.source, "--carries", "981-a")
        self.assertTrue(self.read("981-a")["ceo_merge"].get("tried"), self.door_log.read_text())
        self.assertIn("holds no CEO's yes now", run.stderr, run.stdout)
        self.assertFalse((self.repo / ".ceo" / "wt" / "982-b").exists(), "the run made a worktree on a yes used up")

    def test_a_parent_round_filed_as_the_rebuild_is_recorded_stops_the_rebuild(self):
        self.parent_and_dependent()
        run = self.ceo("run", "orders/982-b.md", "--worker", self.model("own"), "--carries", "981-a")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        (self.repo / "orders" / "981-a.cut").write_text("cut by the CEO\n")
        self.commit_all("cut the parent's first round")
        push, arm, fired, word = self.owner({"orders/981-round-2.md": self.first_round("981")}, push=False), *(
            str(self.tmp / name) for name in ("rebuild-arm", "rebuild-fired")), shlex.quote
        Path(arm).touch()  # the recording's own fetch of origin's main: a new round of the parent reaches origin first
        git = self.tmp / "hooks" / "git"
        git.write_text(f'#!/bin/sh\ncase " $* " in *" fetch -q origin main "*|*" fetch -q origin +refs/heads/main:refs/remotes/origin/main "*)\n  if test -f {word(arm)}; then\n    mv {word(arm)} '
                       f'{word(fired)}\n    {shlex.join(push)} >/dev/null 2>&1 || exit 78\n  fi;;\nesac\n' + git.read_text().split("\n", 1)[1])
        said = self.decided(idle=True)
        self.assertTrue(Path(fired).exists() and self.on_origin("refs/heads/main:orders/981-round-2.md"), said)
        self.assertEqual(self.rounds(), [], f"982-b was filed again though the main it is filed on holds a new round of its parent{said}")

    def test_a_cut_latest_parent_round_lends_no_yes_while_an_older_round_survives_its_review(self):
        self.parent_and_dependent()
        self.commit_order("981-round-2.md", self.first_round("981"))
        run = self.ceo("run", "orders/981-round-2.md", "--worker", self.model("own"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.ceo("review", "orders/981-round-2.md", "--reviewer", self.model("clean"))
        yes(self, "981-round-2")
        (self.repo / "orders" / "981-round-2.cut").write_text("cut by the CEO\n")
        self.commit_all("cut the parent's latest round")
        said = self.decided()
        self.assertEqual(self.read("981-a", "review.json")["verdict"], "survives", "no older round keeps the family open")
        self.assertFalse((self.repo / ".ceo" / "wt" / "982-b").exists(), f"982-b started on its parent's cut latest round{said}")


class StartsAtYes(test_depot.Scratch, test_depot.StartsAtYes):
    def test_a_dependent_starts_at_its_parents_yes_on_its_approved_work(self):
        self.assertEqual(self.started(), ["ceo: started the run of orders/001-a.md"])
        self.made("001-a")
        self.tick(*self.work)  # its review starts
        self.made("001-a", "review.json")
        self.assertEqual(self.read("001-a", "review.json")["verdict"], "survives")
        self.assertEqual(self.started(), [], "B started at its parent's surviving review, which is no yes")
        head = yes(self, "001-a")
        self.assertEqual(self.started(), ["ceo: started the run of orders/002-b.md"],
                         f"B waits for its parent's merge though its parent holds the CEO's yes: {self.plans()}")
        self.made("002-b")
        b = self.read("002-b")
        self.assertEqual(b["state"], "done", b.get("reason"))
        self.assertEqual(b.get("carries"), {"order": "orders/001-a.md", "slug": "001-a", "head": head}, "B's result does not name the work it carries")
        lock = json.loads((self.repo / ".ceo" / "locks" / "002-b.json").read_text())
        self.assertEqual(lock.get("base"), head, "B's worktree did not start at its parent's reviewed head")
        self.git("merge-base", "--is-ancestor", head, b["head"])
        self.tick(*self.work)  # its review starts
        self.made("002-b", "review.json")
        yes(self, "002-b")
        self.assertEqual(self.started(), [], f"C started with two unmerged pieces before it: {self.plans()}")

    # Round 2's fourth command.
    def test_a_dependent_waits_when_its_parent_rides_on_an_unmerged_piece_of_another_plan(self):
        depot = self.repo / "plans" / "depot.md"
        depot.write_text(depot.read_text().split("- orders/003-c.md")[0])
        (self.repo / "plans" / "next.md").write_text("# Next\n- orders/003-c.md after 002\n")
        self.git("add", "plans")
        self.git("commit", "-qm", "the third piece in a plan of its own")
        for slug, parent in (("001-a", ()), ("002-b", ("--carries", "001-a"))):
            run = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("own"), *parent)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean"))
            yes(self, slug)
        row = ceo.decide_plans(ceo.plan_snapshot(self.repo))
        self.assertNotIn("orders/003-c.md", row["start"], f"C starts at B's yes with A and B unmerged: {row['carries']}")

    # Round 3's second command.
    def test_a_dependent_listed_in_two_plans_waits_while_both_its_parents_are_unmerged(self):
        (self.repo / "plans" / "depot.md").write_text("# First\nat once 2\n- orders/001-a.md\n- orders/003-c.md after 001\n")
        (self.repo / "plans" / "second.md").write_text("# Second\nat once 2\n- orders/002-b.md\n- orders/003-c.md after 002\n")
        self.git("add", "plans")
        self.git("commit", "-qm", "the third piece in both plans")
        for slug in ("001-a", "002-b"):
            run = self.ceo("run", f"orders/{slug}.md", "--worker", self.model("own"))
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean"))
            yes(self, slug)
        row = ceo.decide_plans(ceo.plan_snapshot(self.repo))
        self.assertNotIn("orders/003-c.md", row["start"], f"C starts carrying one of its two unmerged parents: {row['carries']}")
        for plan in ("plans/depot.md", "plans/second.md"):
            self.assertRegex(row["states"][plan, "orders/003-c.md"], r"^waiting for 00[12]$", row["states"])


class KeepsItsParent(test_depot.Scratch, test_depot.KeepsItsParent):
    """Round 2's and round 3's commands on a parent, 981-a, holding the CEO's yes, and its dependent 982-b filed."""
    def planned(self):
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "depot.md").write_text("# Depot\nat once 2\n- orders/981-a.md\n- orders/982-b.md after 981\n")
        self.commit_all("file the plan")
        source = self.git("rev-parse", "origin/main")
        decision = ceo.decide_plans(ceo.plan_snapshot(self.repo, source))
        self.assertIn("orders/982-b.md", decision["start"], decision["states"])
        self.assertEqual(decision["carries"]["orders/982-b.md"], {"order": "orders/981-a.md", "slug": "981-a", "head": self.parent})
        return source

    # Round 2's second command.
    def test_recovery_keeps_what_a_dependent_carries_and_lands_no_cut_parents_work(self):
        run = self.ceo(*self.cmd, self.model("own"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.git("merge-base", "--is-ancestor", self.parent, self.read("982-b")["head"])
        (self.run_dir("982-b") / "result.json").unlink()  # cut off after its worker committed, before its result was saved
        self.idle_tick()
        recovered = self.read("982-b")
        self.assertTrue(recovered.get("recovered"), recovered)
        self.assertEqual(recovered.get("carries"), {"order": "orders/981-a.md", "slug": "981-a", "head": self.parent}, recovered)
        (self.repo / "orders" / "981-a.cut").write_text("cut by the CEO\n")
        self.commit_all("cut the parent")
        self.ceo("review", "orders/982-b.md", "--reviewer", self.model("clean"))
        said = self.doors(1)
        self.assertFalse(self.landed("981-a.txt"), f"the cut parent's work landed through its recovered dependent{said}")

    # Round 2's third command.
    def test_a_resumed_dependent_keeps_what_its_kept_branch_carries(self):
        self.assertEqual(self.ceo(*self.cmd, self.model("same")).returncode, 1)
        (self.run_dir("982-b") / "result.json").unlink()  # cut off after its worker's partial commit
        self.idle_tick()
        run = self.ceo(*self.cmd, self.model("own"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        result = self.read("982-b")
        self.assertTrue(result.get("resumed_from"), result)
        self.git("merge-base", "--is-ancestor", self.parent, result["head"])
        self.assertEqual(result.get("carries"), {"order": "orders/981-a.md", "slug": "981-a", "head": self.parent}, result)

    # Round 2's fifth command.
    def test_a_dependent_whose_parent_is_cut_after_the_decision_makes_nothing(self):
        source = self.planned()
        (self.repo / "orders" / "981-a.cut").write_text("cut by the CEO\n")
        self.commit_all("cut the parent before the child starts")
        run = self.ceo("run", "orders/982-b.md", "--worker", self.model("own"), "--source", source, "--carries", "981-a")
        self.assertFalse((self.repo / ".ceo" / "wt" / "982-b").exists(), run.stdout + run.stderr)

    # Round 3's first command.
    def test_a_dependent_whose_parent_is_cut_on_origin_after_the_decision_makes_nothing(self):
        source = self.planned()
        owner = self.tmp / "owner"
        self.git("clone", "-q", str(self.origin), str(owner))
        (owner / "orders" / "981-a.cut").write_text("cut by the CEO\n")
        self.git("-C", str(owner), "add", "orders/981-a.cut")
        self.git("-C", str(owner), "commit", "-qm", "cut the parent after the decision")
        self.git("-C", str(owner), "push", "-q", "origin", "main")
        self.assertEqual(self.git("rev-parse", "origin/main"), source)
        run = self.ceo(*self.cmd[:-1], "--source", source, "--worker", self.model("own"))
        self.assertNotEqual(run.returncode, 0, run.stdout)
        self.assertFalse((self.repo / ".ceo" / "wt" / "982-b").exists(), run.stdout + run.stderr)

    # Round 2's sixth command.
    def test_no_rebuild_once_the_carried_head_landed_after_the_ticks_fetch(self):
        run = self.ceo(*self.cmd, self.model("own"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        fetched = self.git("rev-parse", "origin/main")
        said = self.doors(1)
        self.assertEqual(self.states().get("981-a"), "MERGED", said)
        self.git("update-ref", "refs/remotes/origin/main", fetched)  # the tick's fetch, before the parent merged
        self.quietly(ceo_train.rebuild_moves, self.repo)
        self.assertFalse(self.landed("orders/982-round-2.md"), f"a rebuild was filed on a main holding the carried head{said}")

    # Round 3's third command.
    def test_at_round_cap_a_stale_fetch_spends_no_yes_on_a_carried_head_that_landed(self):
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("round_cap = 1\n")
        self.commit_all("set the round cap")
        run = self.ceo(*self.cmd, self.model("own"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        fetched = self.git("rev-parse", "origin/main")
        said = self.doors(1)
        self.assertEqual(self.states().get("981-a"), "MERGED", said)
        self.ceo("review", "orders/982-b.md", "--reviewer", self.model("clean"))
        yes(self, "982-b")
        self.git("update-ref", "refs/remotes/origin/main", fetched)  # the tick's fetch, before the parent merged
        self.quietly(ceo_train.rebuild_moves, self.repo)
        self.assertFalse(self.read("982-b")["ceo_merge"].get("tried"), self.read("982-b").get("attention"))
        said += self.doors(1)
        self.assertEqual(self.states().get("982-b"), "MERGED", said)

    # Round 3's fourth command.
    def test_a_dependent_starts_when_the_piece_its_parent_rides_on_merged_under_a_name_its_slug_does_not_spell(self):
        files = {"orders/971-first--piece.md": "971-first-piece", "orders/972-b.md": "972-b", "orders/973-c.md": "973-c"}
        for path, slug in files.items():
            (self.repo / path).write_text(order_text(f"test -f {slug}.txt"))
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "depot.md").write_text("# Depot\nat once 3\n- orders/971-first--piece.md\n"
                                                      "- orders/972-b.md after 971\n- orders/973-c.md after 972\n")
        self.commit_all("the plan")
        for path, carries in (("orders/971-first--piece.md", ()), ("orders/972-b.md", ("--carries", "971-first-piece"))):
            run = self.ceo("run", path, "--worker", self.model("own"), *carries)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            if not carries:
                self.ceo("review", path, "--reviewer", self.model("clean"))
                yes(self, files[path])
        said = self.doors(1)  # the piece the parent rides on merges; the parent, unreviewed, waits
        self.assertEqual(self.states().get("971-first-piece"), "MERGED", said)
        self.ceo("review", "orders/972-b.md", "--reviewer", self.model("clean"))
        yes(self, "972-b")
        self.git("fetch", "-q", "origin", "main")
        row = ceo.decide_plans(ceo.plan_snapshot(self.repo, self.git("rev-parse", "origin/main")))
        self.assertIn("orders/973-c.md", row["start"], row["states"])


class RidesBehind(test_depot.Scratch, test_depot.Depot):
    def test_a_dependent_rides_right_behind_its_parent_in_one_merge_check(self):
        a = self.built("981-a", ("own",))
        yes(self, "981-a")
        self.built("982-c", ("own",))
        self.built("983-b", ("lines", "1", a), carries="981-a")
        said = self.doors(1)
        self.assertEqual(self.checked(), [{"981-a", "982-c", "983-b"}], said)
        self.assertEqual(self.states(), dict.fromkeys(("981-a", "982-c", "983-b"), "MERGED"), said)
        numbers = {pr["number"]: pr["head"].removeprefix("order/") for pr in self.server()}
        message = self.git("--git-dir", str(self.origin), "log", "-1", "--format=%B", "main")
        joined = [numbers[int(n)] for n in re.findall(r"\(#(\d+)\)", message)]
        self.assertEqual(joined.index("983-b"), joined.index("981-a") + 1, f"983-b did not ride right behind its parent: {joined}")

    def test_a_dependent_never_lands_without_its_parent(self):
        a = self.built("981-a", ("own",), done_when="test -f 981-a.txt && test ! -f moved.txt")
        yes(self, "981-a")
        self.built("982-b", ("lines", "1", a), carries="981-a")
        (self.repo / "moved.txt").write_text("main moved after both were built\n")
        self.commit_all("main moves")
        said = self.doors(2)
        self.assertFalse(self.landed("981-a.txt"), f"the red parent's work landed through its dependent{said}")
        self.assertEqual(self.states(), {"981-a": "OPEN", "982-b": "OPEN"}, said)
        self.assertEqual([one for one in self.checked() if "982-b" in one and "981-a" not in one], [],
                         f"a check held 982-b without its parent: {self.checked()}{said}")
        ceo.write_json(self.repo / ".ceo" / "ready" / "982-b.json", {"since": "2026-01-01T00:00:00+00:00", "reason": ""})
        row = ceo.stall_snapshot(self.repo, ceo.ready_times(self.repo))["982-b"]
        self.assertFalse(ceo.stalled(row, time.time() + 3600, 0), f"982-b, waiting behind its parent, stalls: {row}")

    # Round 2's first command.
    def test_a_dependent_never_joins_a_check_its_moved_parent_was_left_out_of(self):
        self.built("980-other", ("own",))
        a = self.built("981-a", ("own",), done_when="test -f 981-a.txt && test ! -f moved.txt")
        yes(self, "981-a")
        self.built("982-b", ("lines", "1", a), carries="981-a")
        (self.repo / "moved.txt").write_text("the parent is red on the joined tree\n")
        self.commit_all("main moves")
        tree = self.repo / ".ceo" / "wt" / "981-a"
        self.git("-C", str(tree), "commit", "-qm", "the parent's branch moved after its review", "--allow-empty")
        self.git("-C", str(tree), "push", "-q", "origin", "HEAD:refs/heads/order/981-a")
        said = self.doors(1)
        self.assertFalse(self.landed("981-a.txt"), f"the moved parent's work landed through its dependent{said}")
        self.assertEqual(self.states().get("982-b"), "OPEN", said)


class SentBack(test_depot.Scratch, test_depot.SentBack):
    def test_a_dependent_is_built_again_when_its_parent_is_cut(self):
        self.scene()
        (self.repo / "orders" / "981-a.cut").write_text("cut by the CEO\n")
        self.commit_all("cut 981-a")
        said = self.idle_tick()
        self.assertEqual(self.rounds(), ["orders/982-round-2.md"], f"982-b, built on a cut parent's work, was not filed again{said}")
        text = self.git("--git-dir", str(self.origin), "show", "main:orders/982-round-2.md")
        self.assertRegex(text, r"(?m)^REPLACES: orders/982-b\.md$")
        self.assertIn("test -f 982-b.txt", ceo.parse_order(text)[1])
        said += self.idle_tick()
        self.assertEqual(self.rounds(), ["orders/982-round-2.md"], f"it was filed twice{said}")
        said += self.doors(1)
        self.assertEqual(self.states().get("982-b"), "OPEN", said)
        self.assertFalse(self.landed("981-a.txt"), f"the cut parent's work landed{said}")

    # Round 2's seventh command.
    def test_an_approved_dependent_at_round_cap_whose_parent_is_cut_goes_to_the_ceo(self):
        self.one_round()
        self.scene()
        yes(self, "982-b")
        (self.repo / "orders" / "981-a.cut").write_text("cut by the CEO\n")
        self.commit_all("cut 981-a")
        said = self.idle_tick() + self.doors(1)
        self.assertEqual(self.rounds(), [], said)
        self.assertEqual(self.states().get("982-b"), "OPEN", said)
        row = ceo.stall_snapshot(self.repo, {"982-b": time.time() - 7200})["982-b"]
        self.assertTrue(ceo.stalled(row, time.time() + 7200, 0), f"982-b, at round_cap behind a cut parent, waits with no CEO: {row}{said}")


class Train(unittest.TestCase):
    """couple()'s train: at most TRAIN pieces, a dependent right behind its parent, the youngest other piece waiting."""
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name).resolve()
        ceiling = patch.dict(os.environ, GIT_CEILING_DIRECTORIES=str(self.repo))
        ceiling.start()
        self.addCleanup(ceiling.stop)

    def chosen(self, runs):
        with ExitStack() as stack:
            for name, value in {"main_fetched": True, "order_snapshot": {}, "order_families": {}, "source_orders": {},
                                "round_active": True, "alone": False}.items():
                stack.enter_context(patch.object(ceo_train, name, return_value=value))
            stack.enter_context(patch.object(ceo_train, "carried_landed", side_effect=lambda repo, result, *_: not result.get("carries")))
            merge = stack.enter_context(patch.object(ceo_train, "merge", return_value=0))
            stack.enter_context(patch.object(ceo_train, "recording", return_value=contextlib.nullcontext()))
            ceo_train.couple(self.repo, runs, 0, 60)
        return [merge.call_args.args[1], *(slug for slug, _ in merge.call_args.kwargs["riders"])]

    parent = ("981-a", {"order": "orders/981-a.md", "head": "parent-head"})

    def child(self, n):
        return (f"{n}-b", {"order": f"orders/{n}-b.md", "head": f"child-{n}", "carries": {"order": "orders/981-a.md", "slug": "981-a", "head": "parent-head"}})

    # Round 2's eighth command.
    def test_a_parent_with_ten_ready_dependents_forms_a_train_of_at_most_ten(self):
        self.assertEqual(self.chosen([self.parent, *map(self.child, range(982, 992))]), ["981-a", *(f"{n}-b" for n in range(982, 991))])

    # Round 2's ninth command.
    def test_nine_older_pieces_leave_the_parent_and_its_dependent_a_check_with_the_eight_oldest(self):
        older = [(f"{n}-other", {"order": f"orders/{n}-other.md", "head": f"other-{n}"}) for n in range(970, 979)]
        self.assertEqual(self.chosen([*older, self.parent, self.child(982)]), [*(slug for slug, _ in older[:-1]), "981-a", "982-b"])


if __name__ == "__main__":
    unittest.main()
