"""A filed plan that cannot be read wakes the decider once per episode: a plan gone and filed again with the same
refusal is a new episode, while ticks inside one episode tell it once (bug 235, round 2)."""
import json
import subprocess
import unittest

import ceo
import test_stuck_lines
from ceo_release import TRIAL
from test_ceo import order_text
from test_tick import TickCase


class PlanRefusal(TickCase):
    stuck = test_stuck_lines.StuckLines
    quiet, set_decider, origin = stuck.quiet, stuck.set_decider, stuck.origin
    del stuck

    def setUp(self):
        super().setUp()
        self.addCleanup(self.quiet)

    def test_a_refused_plan_gone_and_filed_again_wakes_again_and_one_episode_wakes_once(self):
        self.env[TRIAL] = "1"
        plan, reason = "plans/rhythm.md", "after must name earlier lines of the plan"
        seen = self.set_decider("""
import json, sys
with open(sys.argv[1], 'a') as log:
    log.write(json.dumps(sys.stdin.read()) + '\\n')
print(json.dumps({'decision': 'file', 'reason': 'Received the plan refusal.'}))
""", extra_toml="")
        (self.repo / "plans").mkdir()
        refused = "# Rhythm\n- orders/213-next.md after 212\n- orders/212-first.md\n"

        def tick(times=1):
            for _ in range(times):
                done = self.ceo("tick", "--worker", self.model("build"), "--reviewer", self.model("clean"),
                                "--timeout", "30")
                self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
                self.quiet()

        def observed():
            rows, bad = ceo.events(self.repo)
            self.assertFalse(bad)
            briefs = list(map(json.loads, seen.read_text().splitlines())) if seen.exists() else []
            return (sum(plan in " ".join(map(str, row.values())) and reason in str(row.get("sentence"))
                        for row in rows), sum(plan in brief and reason in brief for brief in briefs))

        (self.repo / plan).write_text(refused)
        for slug in ("212-first", "213-next"):
            (self.repo / "orders" / f"{slug}.md").write_text(order_text("test -f built", title=slug))
        self.git("add", "plans", "orders", "ceo.toml", ".gitignore")
        self.git("commit", "-qm", "File the dependent before its prerequisite")
        self.origin()
        tick(3)
        self.assertEqual(observed(), (1, 1), "one episode is told once and wakes once")

        self.git("rm", "-q", plan)
        self.git("commit", "-qm", "Withdraw the plan")
        self.git("push", "-q")
        tick()
        self.assertEqual(observed(), (1, 1))

        (self.repo / "plans").mkdir(exist_ok=True)
        (self.repo / plan).write_text(refused)
        self.git("add", plan)
        self.git("commit", "-qm", "File the plan again, with the same fault")
        self.git("push", "-q")
        tick(3)
        self.assertEqual(observed(), (2, 2), "the plan filed again is a new episode: a new event and a new wake")

    def test_a_refusal_ended_and_begun_again_between_two_passes_is_a_new_episode(self):
        self.env[TRIAL] = "1"
        plan, reason = "plans/rhythm.md", "after must name earlier lines of the plan"
        seen = self.set_decider("""
import json, sys
with open(sys.argv[1], 'a') as log:
    log.write(json.dumps(sys.stdin.read()) + '\\n')
print(json.dumps({'decision': 'file', 'reason': 'Received the plan refusal.'}))
""", extra_toml="")
        (self.repo / "plans").mkdir()
        refused = "# Rhythm\n- orders/213-next.md after 212\n- orders/212-first.md\n"

        def commit(message, text=refused):
            (self.repo / "plans").mkdir(exist_ok=True)
            (self.repo / plan).write_text(text)
            self.git("add", "plans", "orders", "ceo.toml", ".gitignore")
            self.git("commit", "-qm", message)

        def tick(times=1):
            for _ in range(times):
                done = self.ceo("tick", "--worker", self.model("build"), "--reviewer", self.model("clean"),
                                "--timeout", "30")
                self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
                self.quiet()

        def observed():
            rows, bad = ceo.events(self.repo)
            self.assertFalse(bad)
            briefs = list(map(json.loads, seen.read_text().splitlines())) if seen.exists() else []
            return (sum(plan in str(row.get("sentence")) and reason in str(row.get("sentence")) for row in rows),
                    sum(plan in brief and reason in brief for brief in briefs))

        for slug in ("212-first", "213-next"):
            (self.repo / "orders" / f"{slug}.md").write_text(order_text("test -f built", title=slug))
        commit("File the dependent before its prerequisite")
        self.origin()
        tick()
        self.assertEqual(observed(), (1, 1))

        commit("Still refused, its heading changed", refused.replace("Rhythm", "Rhythm again"))
        self.git("push", "-q")
        tick(2)
        self.assertEqual(observed(), (1, 1), "a plan edited while still refused stays in its one episode")

        self.git("rm", "-q", plan)
        self.git("commit", "-qm", "Withdraw the plan")
        commit("File it again, with the same fault, before the next pass")
        self.git("commit", "-q", "--allow-empty", "-m", "Something else lands after it")
        self.git("push", "-q")
        tick(3)
        self.assertEqual(observed(), (2, 2), "gone and back between two passes is a new episode, told and woken once")

    # Round 4: the main the tick reads, without an origin, and the readings main itself made around a merge.
    PLAN, REASON = "plans/rhythm.md", "after must name earlier lines of the plan"
    REFUSED = "# Rhythm\n- orders/213-next.md after 212\n- orders/212-first.md\n"
    REPAIRED = "# Rhythm\n- orders/212-first.md\n- orders/213-next.md after 212\n"
    WAVE = "- orders/215-dependent.md after 214\n- orders/214-prerequisite.md\n"

    def begin(self, remote):
        """The first wave filed refused, its one episode told and woken; returns the counts of events and wakes."""
        self.env[TRIAL] = "1"
        seen = self.set_decider("""
import json, sys
stall = json.loads(sys.stdin.read().split("Quoted records:\\n", 1)[1])["stall"]
with open(sys.argv[1], "a") as log:
    log.write(json.dumps(stall) + "\\n")
print(json.dumps({"decision": "file", "reason": "Received the refusal."}))
""", extra_toml="")

        def observed():
            rows, bad = ceo.events(self.repo)
            self.assertFalse(bad)
            stops = list(map(json.loads, seen.read_text().splitlines())) if seen.exists() else []
            return (sum(self.PLAN in str(row.get("sentence")) and self.REASON in str(row.get("sentence")) for row in rows),
                    sum(stop.get("plan") == self.PLAN and self.REASON in str(stop.get("said")) for stop in stops))
        self.file(self.REFUSED, ("212-first", "213-next"), "File the first wave")
        if remote:
            self.origin()
        self.tick()
        self.assertEqual(observed(), (1, 1))
        return observed

    def file(self, text, slugs=(), message="File"):
        (self.repo / "plans").mkdir(exist_ok=True)
        (self.repo / self.PLAN).write_text(text)
        for slug in slugs:
            (self.repo / "orders" / f"{slug}.md").write_text(order_text("test -f built", title=slug))
        self.git("add", "plans", "orders", "ceo.toml", ".gitignore")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def tick(self, times=1):
        for _ in range(times):
            done = self.ceo("tick", "--worker", self.model("build"), "--reviewer", self.model("clean"), "--timeout", "30")
            self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
            self.quiet()

    def test_without_origin_a_plan_gone_and_back_on_local_main_between_passes_is_a_new_episode(self):
        observed = self.begin(remote=False)
        self.assertEqual(self.git("remote"), "")
        self.git("rm", "-q", self.PLAN)
        self.git("commit", "-qm", "Withdraw the plan on local main")
        self.file(self.REFUSED, (), "File it again, with the same fault, before the next pass")
        self.tick(3)
        self.assertEqual(observed(), (2, 2), "local main is the main a project without an origin reads")

    def test_a_merge_taking_the_branchs_plan_keeps_mains_own_withdrawal_between_passes(self):
        observed = self.begin(remote=True)
        self.git("switch", "-qc", "next-wave")
        branch = self.file(self.REFUSED + self.WAVE, ("214-prerequisite", "215-dependent"), "The next wave, refused")
        self.git("switch", "-q", "main")
        self.git("rm", "-q", self.PLAN)
        self.git("commit", "-qm", "Withdraw the plan on main")
        gone = self.git("rev-parse", "HEAD")
        merged = subprocess.run(["git", "merge", "-q", "--no-ff", "--no-edit", "next-wave"], cwd=self.repo, env=self.env,
                                capture_output=True, text=True)
        self.assertNotEqual(merged.returncode, 0, "the withdrawal and the branch's edit conflict")
        self.git("checkout", "next-wave", "--", self.PLAN)
        self.git("add", self.PLAN)
        self.git("commit", "-q", "--no-edit")
        self.assertEqual(self.git("rev-parse", "HEAD^1", "HEAD^2").splitlines(), [gone, branch])
        self.assertEqual(self.git("diff", "HEAD^2", "HEAD", "--", "plans"), "", "the merge took the branch's plan whole")
        self.git("push", "-q")
        self.tick(3)
        self.assertFalse(any(self.run_dir(slug).exists() for slug in ("214-prerequisite", "215-dependent")))
        self.assertEqual(observed(), (2, 2), "main read no plan between two passes: the merged refusal is anew")

    # Round 5: main fast-forwarded to a branch's merge of main, so main's own reading sits on the merge's second parent.
    def fast_forward(self, branch, mains, text):
        """Merge main (whose commit mains is pushed) into the branch next-wave, its plan resolved to text, then
        fast-forward main to that merge and push it."""
        self.git("switch", "-q", "next-wave")
        subprocess.run(["git", "merge", "-q", "--no-edit", "main"], cwd=self.repo, env=self.env, capture_output=True)
        (self.repo / self.PLAN).write_text(text)  # the conflict resolved: the branch's next wave kept
        self.git("add", "plans")
        if self.git("status", "--porcelain"):
            self.git("commit", "-q", "--no-edit")
        self.assertEqual(self.git("rev-parse", "HEAD^1", "HEAD^2").splitlines(), [branch, mains])
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--ff-only", "next-wave")
        self.git("push", "-q")

    def test_main_fast_forwarded_to_a_merge_whose_second_parent_is_mains_repair_ends_the_episode(self):
        observed = self.begin(remote=True)
        self.git("switch", "-qc", "next-wave")
        branch = self.file(self.REFUSED + self.WAVE, ("214-prerequisite", "215-dependent"), "The next wave")
        self.git("switch", "-q", "main")
        good = self.file(self.REPAIRED, (), "Repair the first dependency on main")
        self.git("push", "-q")
        self.fast_forward(branch, good, self.REPAIRED + self.WAVE)
        self.tick(3)
        self.assertFalse(any(self.run_dir(slug).exists() for slug in ("214-prerequisite", "215-dependent")))
        self.assertEqual(observed(), (2, 2), "main read the repair before the fast-forward: the next wave is anew")

    def test_main_fast_forwarded_to_a_merge_whose_second_parent_is_mains_withdrawal_ends_the_episode(self):
        observed = self.begin(remote=True)
        self.git("switch", "-qc", "next-wave")
        branch = self.file(self.REFUSED + self.WAVE, ("214-prerequisite", "215-dependent"), "The next wave")
        self.git("switch", "-q", "main")
        self.git("rm", "-q", self.PLAN)
        self.git("commit", "-qm", "Withdraw the plan on main")
        gone = self.git("rev-parse", "HEAD")
        self.git("push", "-q")
        self.fast_forward(branch, gone, self.REFUSED + self.WAVE)
        self.tick(3)
        self.assertFalse(any(self.run_dir(slug).exists() for slug in ("214-prerequisite", "215-dependent")))
        self.assertEqual(observed(), (2, 2), "main read no plan before the fast-forward: the merged refusal is anew")

    def test_a_branch_forked_before_the_refusal_merged_in_still_refused_is_the_same_episode(self):
        observed = self.begin(remote=True)
        self.git("switch", "-qc", "old", "HEAD~1")  # before the plan was filed: its plans read nothing of rhythm
        (self.repo / "plans").mkdir(exist_ok=True)
        (self.repo / "plans" / "other.md").write_text("# Other\n")
        self.git("add", "plans")
        self.git("commit", "-qm", "Another plan, on a branch older than the refusal")
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-edit", "old")
        self.git("push", "-q")
        self.tick(3)
        self.assertEqual(observed(), (1, 1), "no reading after the refusal mended it: one episode, told once")


    # Round 6: a branch's repair that main never stood at is no reading of main's, merged or fast-forwarded in.
    def repaired_and_reverted(self, branch):
        """On a new branch, a repair of the plan and its revert, then an unrelated commit; returns that branch's tip."""
        self.git("switch", "-qc", branch)
        self.git("revert", "--no-edit", self.file(self.REPAIRED, (), "Try a dependency repair"))
        (self.repo / "README.md").write_text("# Rhythm\n\nRelease notes are prepared here.\n")
        self.git("add", "README.md")
        self.git("commit", "-qm", "Update the release notes")
        return self.git("rev-parse", "HEAD")

    def still_one_episode(self, observed, refused):
        self.assertEqual(self.git("diff", refused, "origin/main", "--", self.PLAN), "")
        self.tick(3)
        self.assertFalse(any(self.run_dir(slug).exists() for slug in ("212-first", "213-next")))
        rows, bad = ceo.events(self.repo)
        self.assertFalse(bad)
        self.assertEqual([row for row in rows if str(row.get("sentence")).endswith("its orders were freed")], [])
        self.assertEqual(observed(), (1, 1), "main never read the branch's repair: one episode, told once")

    def test_a_branch_merged_into_main_with_a_repair_it_reverted_is_the_same_episode(self):
        observed = self.begin(remote=True)
        refused = self.git("rev-parse", "origin/main")
        self.repaired_and_reverted("update-notes")
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-edit", "update-notes")
        self.git("push", "-q")
        self.still_one_episode(observed, refused)

    def test_main_fast_forwarded_to_a_branch_with_a_repair_it_reverted_is_the_same_episode(self):
        observed = self.begin(remote=True)
        refused = self.git("rev-parse", "origin/main")
        tip = self.repaired_and_reverted("update-notes")
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--ff-only", "update-notes")
        self.git("push", "-q")
        self.assertEqual(self.git("rev-parse", "origin/main"), tip)
        self.still_one_episode(observed, refused)


    # Round 7 (order 954): an unreached origin keeps its last fetched readings, and an edit not committed blames no commit.
    def test_a_withdrawal_known_only_to_origins_reflog_ends_the_episode_while_origin_is_unreached(self):
        observed = self.begin(remote=True)
        self.git("switch", "-qc", "editor")
        self.git("rm", "-q", self.PLAN)
        self.git("commit", "-qm", "Withdraw the plan on main")
        self.git("push", "-q", "origin", "editor:main")
        self.git("fetch", "-q", "origin")
        again = self.file(self.REFUSED, (), "File it again, with the same fault")
        self.git("push", "-q", "origin", "editor:main")
        self.git("switch", "-q", "main")
        self.git("pull", "-q", "--ff-only")
        self.assertEqual(self.git("rev-parse", "HEAD"), again)
        self.git("remote", "set-url", "origin", "../unavailable.git")
        self.tick()
        self.assertIn("origin fetch failed", (self.repo / "STATUS.md").read_text())
        self.assertEqual(observed(), (2, 2), "origin's main read no plan before local main took the refusal again")

    def test_without_origin_a_refusal_only_an_edit_not_committed_makes_names_no_commit(self):
        self.begin(remote=False)
        reason = "order number 212 occurs twice in the plan"
        (self.repo / self.PLAN).write_text(self.REPAIRED + "- orders/212-first.md\n")
        self.tick()
        rows, bad = ceo.events(self.repo)
        self.assertFalse(bad)
        notices = [str(row.get("sentence")) for row in rows if row.get("event") == "plan refused"]
        self.assertEqual(len(notices), 2, notices)
        self.assertIn(reason, notices[1])

    def test_a_folder_read_when_origin_fetch_fails_frees_what_origin_last_refused(self):
        self.begin(remote=True)
        self.file(self.REPAIRED, (), "Repair it in the folder alone")
        self.git("remote", "set-url", "origin", "../unavailable.git")
        self.tick()
        status = (self.repo / "STATUS.md").read_text()
        self.assertIn("origin fetch failed", status)
        self.assertNotIn(self.REASON, status)
        rows = [row for row in ceo.events(self.repo)[0] if row.get("slug") == "rhythm"]
        self.assertEqual([row["event"] for row in rows], ["plan refused", "plan"], rows)
        self.assertIn("reads again or is gone", rows[-1]["sentence"])
        self.assertFalse((self.repo / ".ceo" / "plan-refusals" / "rhythm.json").exists())


if __name__ == "__main__":
    unittest.main()
