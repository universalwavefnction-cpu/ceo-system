"""Stages chain: an order may wait for an order of another filed plan, and starts once it is accepted or merges."""
import json
import os
import re
import time
import unittest
from unittest import mock
import ceo
import ceo_decisions
from test_ceo import order_text
from test_door import DoorCase
from test_tick import TickCase
ONE, TWO, THREE = "orders/001-first.md", "orders/002-next.md", "orders/003-more.md"
MID_TICK_REVIEW_HOOK = r'''
import json, os, pathlib, sys, time
sys.dont_write_bytecode = True
ceo = [a for a in sys.orig_argv if a.endswith("/ceo.py")]
if ceo and sys.orig_argv[sys.orig_argv.index(ceo[0]) + 1 : sys.orig_argv.index(ceo[0]) + 2] == ["tick"]:
    sys.path.insert(0, os.path.dirname(ceo[0]))
    import ceo_tick
    when = os.environ["CEO_TEST_WHEN"]
    release, fired = pathlib.Path(os.environ["CEO_TEST_RELEASE"]), pathlib.Path(os.environ["CEO_TEST_FIRED"])
    started_here, done = [False], [False]
    real_start, real_snapshot = ceo_tick.start, ceo_tick.plan_snapshot
    real_decide, real_pass = ceo_tick.decide_plans, ceo_tick.tick_pass

    def finish_review():
        if not started_here[0] or done[0]:
            return
        done[0] = True
        release.touch()
        end = time.time() + 60
        while time.time() < end:
            try:
                if json.loads(pathlib.Path(".ceo/runs/001-first/review.json").read_text()).get("verdict") == "survives":
                    fired.touch()
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.05)

    def start(repo, kind, order, args, children, busy, slug, *rest, **kwargs):
        why = real_start(repo, kind, order, args, children, busy, slug, *rest, **kwargs)
        if why == "" and kind == "review" and slug == "001-first":
            started_here[0] = True
        return why

    def plan_snapshot(*args, **kwargs):
        if when == "before_snapshot":
            finish_review()
        return real_snapshot(*args, **kwargs)

    def decide_plans(snapshot):
        out = real_decide(snapshot)
        if when == "after_decide":
            finish_review()
        return out

    def tick_pass(*args, **kwargs):
        out = real_pass(*args, **kwargs)
        if when == "after_tick_pass":
            finish_review()
        return out

    ceo_tick.start, ceo_tick.plan_snapshot = start, plan_snapshot
    ceo_tick.decide_plans, ceo_tick.tick_pass = decide_plans, tick_pass
'''
def plan(title, *lines):
    return f"# {title}\n" + "".join(f"- {line}\n" for line in lines)
class Quiet:
    """No agent a test's ticks started outlives the test: it would write into the folder removed after it."""
    def setUp(self):
        super().setUp()
        self.addCleanup(self.quiet)  # runs before the folder's own cleanup, registered earlier
    def quiet(self):
        held = lambda *globs: any(ceo.held(path) for root, glob in globs for path in root.glob(glob) if path.is_file())
        home, ours = self.tmp / "ceo", self.repo / ".ceo"
        # A tick claims these before it spawns the child and hands them down: held from its start to its end.
        self.wait_for(lambda: not held((home, "memory/*"), (ours, "plan-starts/*"), (ours, "decisions/*/launch")),
                      "every agent a tick started ended", 120)
        # Then nothing is left to claim its own lock: a door, or a worker group outliving its run.
        self.wait_for(lambda: not held((ours, "locks/*"), (ours, "decisions/*/lock")), "every lock was let go", 120)
class Chain(Quiet, DoorCase):
    def run_chain(self, reviewer=None):
        for path, text in ((ONE, order_text("test -f 001-first.txt")), (TWO, order_text("test -f 002-next.txt")),
                           ("plans/one.md", plan("Stage one", f"{ONE} — The first stage.")),
                           ("plans/also.md", plan("Also", f"{ONE} — The same order, listed by a second plan.")),
                           ("plans/two.md", plan("Stage two", f"{TWO} after 001 — The next stage."))):
            (self.repo / path).parent.mkdir(exist_ok=True)
            (self.repo / path).write_text(text)
        self.commit_all("two stages filed at once, the second ahead of time")
        work = ("--worker", self.model("own"), "--reviewer", reviewer or self.model("clean"))
        door, deadline = self.repo / ".ceo/locks/door.lock", time.monotonic() + 600
        starts, saw_waiting, observed, same_pass = [], False, [], False
        while True:  # passes and nothing else: the kernel's own run, review, door, pull and start
            merged = bool(ceo.read_json(self.run_dir("001-first") / "result.json").get("merged")) and not ceo.held(door)
            started_two = f"ceo: started the run of {TWO}" in starts
            said = self.tick(*work)
            starts += [line for line in said.splitlines() if "started the run" in line]
            if not started_two:
                status = (self.repo / "STATUS.md").read_text()
                first_result = ceo.read_json(self.run_dir("001-first") / "result.json")
                first_review = ceo.read_json(self.run_dir("001-first") / "review.json")
                accepted = (first_review.get("verdict") == "survives"
                            and first_review.get("commit") == first_result.get("head")
                            and bool(first_result.get("head")) and bool(first_result.get("pr")))
                if f"started the run of {TWO}" in said:
                    self.assertTrue(accepted, "002 started before 001 survived its review")
                    same_pass = f"started the review of {ONE}" in said
                else:
                    self.assertFalse(merged, "001 was merged before this pass, and this pass did not start 002")
                    waiting = f"  - `{TWO}` — The next stage. — waiting for 001"
                    if accepted:
                        # 001's review can finish after this pass chose starts (so STATUS.md reads eligible) or after STATUS.md.
                        self.assertRegex(
                            status,
                            rf"(?m)^  - `{re.escape(TWO)}` — The next stage\. — "
                            r"(?:waiting for 001|eligible)(?:, not started: .*)?$",
                            status,
                        )
                    else:
                        self.assertIn(waiting, status.splitlines())
                        saw_waiting = True
                    observed.append((accepted, status))
                    self.assertFalse(self.run_dir("002-next").exists(), "002 ran before 001 was accepted")
            if (ceo.read_json(self.run_dir("001-first") / "result.json").get("merged") and not ceo.held(door)
                    and ceo.read_json(self.run_dir("002-next") / "result.json").get("state") == "done"):
                break
            self.assertLess(time.monotonic(), deadline, "001 and 002 never finished")
            time.sleep(0.2)
        self.assertTrue(saw_waiting, "002 was never shown waiting for 001 before 001 survived its review")
        self.git("fetch", "-q", "origin", "main")
        first = self.read("001-first")
        self.assertEqual(self.git("merge-base", "--is-ancestor", first["merged"], "refs/remotes/origin/main"), "")
        self.assertEqual(starts[0], f"ceo: started the run of {ONE}")
        self.assertEqual(starts.count(f"ceo: started the run of {ONE}"), 1)
        self.assertIn(f"ceo: started the run of {TWO}", starts[1:])
        self.assertEqual(self.git("merge-base", "--is-ancestor", first["head"], self.read("002-next")["head"]), "")
        return observed, same_pass

    def arm_review_timing(self, when):
        hook, started, release, fired = (self.tmp / name for name in ("hook", "review-started", "review-release", "fired"))
        hook.mkdir()
        (hook / "sitecustomize.py").write_text(MID_TICK_REVIEW_HOOK)
        self.addCleanup(release.touch)
        prev = self.env.get("PYTHONPATH", "")
        self.env.update(PYTHONPATH=f"{hook}{os.pathsep}{prev}" if prev else str(hook), PYTHONDONTWRITEBYTECODE="1",
                        CEO_TEST_WHEN=when, CEO_TEST_RELEASE=str(release), CEO_TEST_FIRED=str(fired))
        return self.model("review-wait", str(started), str(release)), fired

    def test_the_next_stages_order_starts_on_the_first_pass_after_the_order_it_names_merges(self):
        self.run_chain()

    def test_chain_holds_when_parents_review_finishes_between_start_choice_and_status(self):
        reviewer, fired = self.arm_review_timing("after_decide")
        observed, _ = self.run_chain(reviewer)
        self.assertTrue(fired.exists(), "the hook did not finish 001's review between decide_plans and STATUS.md")
        self.assertTrue(any(accepted and f"  - `{TWO}` — The next stage. — eligible" in status.splitlines()
                            for accepted, status in observed), "STATUS.md never showed 002 eligible after mid-tick acceptance")

    def test_chain_holds_when_parents_review_finishes_before_plan_snapshot(self):
        reviewer, fired = self.arm_review_timing("before_snapshot")
        _, same_pass = self.run_chain(reviewer)
        self.assertTrue(fired.exists(), "the hook did not finish 001's review before plan_snapshot")
        self.assertTrue(same_pass, "002 did not start on the same pass after 001's review finished before plan_snapshot")

    def test_chain_holds_when_parents_review_finishes_after_status_is_written(self):
        reviewer, fired = self.arm_review_timing("after_tick_pass")
        observed, _ = self.run_chain(reviewer)
        self.assertTrue(fired.exists(), "the hook did not finish 001's review after STATUS.md was written")
        self.assertTrue(any(accepted and f"  - `{TWO}` — The next stage. — waiting for 001" in status.splitlines()
                            for accepted, status in observed),
                        "STATUS.md never showed waiting for 001 on the pass whose review finished after STATUS.md")
class Across(Quiet, TickCase):
    def file(self, **files):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "filed")
    def started(self):
        said = self.tick("--worker", self.model("build"), "--reviewer", self.model("clean"))
        return sorted(line.rsplit(" ", 1)[1] for line in said.splitlines() if "started the run" in line)
    def status(self):
        return (self.repo / "STATUS.md").read_text()
    def test_an_after_naming_a_number_no_filed_plan_lists_is_refused_and_says_the_number(self):
        self.file(**{ONE: order_text("test -f built"), TWO: order_text("test -f built"),
                     "plans/one.md": plan("Stage one", f"{ONE} — The first stage."),
                     "plans/two.md": plan("Stage two", f"{TWO} after 009 — The next stage.")})
        self.assertEqual(self.started(), [ONE])
        self.assertIn("- `plans/two.md` two: after 009 names an order no filed plan lists", self.status())
        self.assertEqual(self.started(), [], "an order of a refused plan started")
        self.assertIn(TWO, ceo.decide_plans(ceo.plan_snapshot(self.repo))["members"])
    def test_a_plan_filed_before_the_plan_it_names_waits_from_the_pass_that_files_that_plan(self):
        self.file(**{TWO: order_text("test -f built"), "plans/two.md": plan("Stage two", f"{TWO} after 001 — Next.")})
        self.assertEqual(self.started(), [])
        self.assertIn("- `plans/two.md` two: after 001 names an order no filed plan lists", self.status())
        self.file(**{ONE: order_text("test -f built"), "plans/one.md": plan("Stage one", f"{ONE} — The first.")})
        self.assertEqual(self.started(), [ONE])
        self.assertIn("- `plans/two.md` Stage two\n", self.status())
        self.assertIn(f"`{TWO}` — Next. — waiting for 001", self.status())
    def test_a_cycle_across_two_plans_refuses_both_and_no_other_plan(self):
        four, five = "orders/004-after.md", "orders/005-free.md"
        self.file(**{path: order_text("test -f built") for path in (ONE, TWO, THREE, four, five)},
                  **{"plans/one.md": plan("Stage one", f"{ONE} after 002 — First.", f"{THREE} — Unrelated."),
                     "plans/two.md": plan("Stage two", f"{TWO} after 001 — Second."),
                     "plans/three.md": plan("Stage three", f"{four} after 001 — After it.", f"{five} — Free.")})
        self.assertEqual(self.started(), [five])
        for name in ("one", "two"):
            self.assertIn(f"- `plans/{name}.md` {name}: the plan's after lines make a cycle", self.status())
        self.assertIn("- `plans/three.md` Stage three\n", self.status())
        self.assertIn(f"`{four}` — After it. — waiting for 001", self.status())
        self.assertEqual(self.started(), [])
    def test_a_cycle_through_an_order_two_plans_share_refuses_each_plan_on_it(self):
        self.file(**{path: order_text("test -f built") for path in (ONE, TWO, THREE)},
                  **{"plans/one.md": plan("Stage one", f"{ONE} after 002 — Shared.", f"{THREE} after 001 — Last."),
                     "plans/two.md": plan("Stage two", ONE, f"{TWO} after 003 — Middle.")})
        self.assertEqual(self.started(), [])  # 001 waits for 002 in one plan, though the other lists it free
        for name in ("one", "two"):
            self.assertIn(f"- `plans/{name}.md` {name}: the plan's after lines make a cycle", self.status())
    def test_a_cycle_between_two_plans_sharing_all_orders_refuses_both(self):
        self.file(**{path: order_text("test -f built") for path in (ONE, TWO)},
                  **{"plans/one.md": plan("Stage one", ONE, f"{TWO} after 001"),
                     "plans/two.md": plan("Stage two", TWO, f"{ONE} after 002")})
        self.assertEqual(self.started(), [])
        for name in ("one", "two"):
            self.assertIn(f"- `plans/{name}.md` {name}: the plan's after lines make a cycle", self.status())
    def test_a_third_plan_listing_an_order_on_a_cycle_free_is_refused_and_never_starts_it(self):
        four = "orders/004-free.md"
        self.file(**{path: order_text("test -f built") for path in (ONE, TWO, THREE, four)},
                  **{"plans/one.md": plan("Stage one", f"{ONE} after 002 — On the cycle.", f"{four} — Free."),
                     "plans/two.md": plan("Stage two", f"{TWO} after 001 — On the cycle."),
                     "plans/three.md": plan("Stage three", ONE, f"{THREE} after 004 — Later.")})
        self.assertEqual(self.started(), [])  # 001 waits, through the first plan, for itself
        for name in ("one", "two", "three"):
            self.assertIn(f"- `plans/{name}.md` {name}: the plan's after lines make a cycle", self.status())
    def test_a_cut_order_another_plan_names_blocks_it_as_inside_one_plan(self):
        self.file(**{ONE: order_text("test -f built"), "orders/001-first.cut": "Cut on the owner's word.\n",
                     TWO: order_text("test -f built"), "plans/one.md": plan("Stage one", f"{ONE} — The first stage."),
                     "plans/two.md": plan("Stage two", f"{TWO} after 001 — The next stage.")})
        self.assertEqual(self.started(), [])
        self.assertIn(f"`{TWO}` — The next stage. — blocked by cut 001", self.status())
    def test_a_revision_keeps_reading_a_plan_that_names_another_plans_order(self):
        self.file(**{ONE: order_text("test -f built"), TWO: order_text("test -f built"),
                     "plans/one.md": plan("Stage one", f"{ONE} — The first stage."),
                     "plans/two.md": plan("Stage two", f"{TWO} after 001 — The next stage.")})
        stall = dict(slug="002-next", since="once", last_progress=1, state="failed", last_log="Its proof is wrong.")
        raw = json.dumps(dict(decision="revise", reason="Repair the proof.",
                              order=order_text("test -f built", title="Next, repaired")))
        with mock.patch.dict(os.environ, self.env):  # the CEO's answer, recorded on main by the kernel's own path
            entry = ceo_decisions.apply(self.repo, stall, raw, timeout=60)
        self.assertEqual(entry["decision"], "revise", entry)
        self.assertEqual(self.git("show", "main:plans/two.md"),
                         "# Stage two\n- orders/003-next-repaired.md after 001 — The next stage.")
if __name__ == "__main__":
    unittest.main()
