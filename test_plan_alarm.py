"""Bug 236: the first tick that reads a refused plan raises an event naming the plan, the refusal and the commit that
made it refused, judged with every plan as it stood at each commit: a cycle made inside the plan, or one made by an
edit to another plan, is blamed on that edit and never on the valid commit before it."""
import json
import unittest

import ceo_plan_alarm
import test_stuck_lines
from ceo import Refused, event, events, parse_plan, write_json
from ceo_orders import plan_afters
import test_tick
from ceo_rollout import TRIAL
from test_ceo import order_text


class PlanAlarm(test_tick.TickCase):
    quiet = test_stuck_lines.StuckLines.quiet

    def setUp(self):
        super().setUp()
        self.addCleanup(self.quiet)  # a tick's detached build writes .ceo/locks after it returns
        with (self.repo / "ceo.toml").open("a") as config:
            config.write('ceo = ""\n')
        for name in ("211-base.md", "212-next.md", "213-last.md"):
            self.commit_order(name)
        (self.repo / "plans").mkdir()

    def commit(self, texts, message):
        for path, text in texts.items():
            (self.repo / path).write_text(text, encoding="utf-8")
        self.git("add", "plans")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def refusal(self, path, sha):
        texts = ceo_plan_alarm.plan_texts(self.repo, sha, {})
        with self.assertRaises(Refused) as caught:
            parse_plan(texts[path], plan_afters(texts)[1])
        return str(caught.exception)

    def first_tick(self, path, culprit):
        """The first tick's one event for path names culprit and the refusal, and no other commit of the plans."""
        reason = self.refusal(path, "HEAD")
        self.git("init", "-q", "--bare", "-b", "main", "../origin.git")
        self.git("remote", "add", "origin", "../origin.git")
        self.git("push", "-q", "origin", "main")
        tick = self.ceo("tick", "--worker", self.model("build"))
        self.assertEqual(tick.returncode, 0, tick.stderr)
        self.assertNotIn("Traceback", tick.stderr)
        rows, unreadable = events(self.repo)
        self.assertFalse(unreadable)
        told = [row for row in rows if row.get("event") == "plan refused" and path in row.get("sentence", "")]
        self.assertEqual(len(told), 1, rows)
        self.assertIn(culprit, told[0]["sentence"])
        self.assertIn(reason, told[0]["sentence"])
        for sha in self.git("log", "--format=%H", "--", "plans/").split():
            if sha != culprit:
                self.assertNotIn(sha, told[0]["sentence"])

    def test_a_cycle_made_inside_the_plan_and_kept_by_later_prose(self):
        good = self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md\n- orders/212-next.md after 211\n"
                            "- orders/213-last.md after 212\n"}, "File a valid plan")
        self.assertIsNone(ceo_plan_alarm.culprit(self.repo, good, "plans/sequence.md"))
        bad = self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md after 213\n- orders/212-next.md after 211\n"
                           "- orders/213-last.md after 212\n"}, "Close a three-order cycle")
        self.assertIn("cycle", self.refusal("plans/sequence.md", bad))
        self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md after 213\n- orders/212-next.md after 211\n"
                     "- orders/213-last.md after 212\n\nA note.\n"}, "Add prose")
        self.first_tick("plans/sequence.md", bad)

    def test_a_cycle_made_by_editing_another_plan(self):
        self.commit({"plans/dependent.md": "# Dependent\n- orders/211-base.md\n- orders/213-last.md after 211\n",
                     "plans/prerequisite.md": "# Prerequisite\n- orders/212-next.md\n"}, "File valid plans")
        self.commit({"plans/dependent.md": "# Dependent\n- orders/211-base.md after 212\n- orders/213-last.md after 211\n"},
                    "Wait for the other plan")  # still valid: nothing in the other plan waits back
        bad = self.commit({"plans/prerequisite.md": "# Prerequisite\n- orders/212-next.md after 213\n"},
                          "Close a cycle across plans")
        self.assertIn("cycle", self.refusal("plans/dependent.md", bad))
        self.commit({"plans/prerequisite.md": "# Prerequisite\n- orders/212-next.md after 213\n\nA note.\n"}, "Add prose")
        self.assertEqual(ceo_plan_alarm.culprit(self.repo, "HEAD", "plans/dependent.md"), bad)
        self.first_tick("plans/dependent.md", bad)


    def branch(self, name, texts, message):
        """Commit texts on a new branch name off HEAD, back on main after."""
        self.git("checkout", "-qb", name)
        sha = self.commit(texts, message)
        self.git("checkout", "-q", "main")
        return sha

    def test_a_refusal_on_main_kept_across_merges_of_independent_work(self):
        self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md\n- orders/212-next.md after 211\n"},
                    "File a valid plan")
        self.git("branch", "early")
        bad = self.commit({"plans/sequence.md": "# Sequence\n- orders/212-next.md after 211\n- orders/211-base.md\n"},
                          "Move an order ahead of its dependency")
        self.git("checkout", "-q", "early")
        self.branch("first", {"plans/first.md": "# First\n- orders/213-last.md\n"}, "File an independent plan")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-edit", "first")
        self.git("checkout", "-q", "early")
        self.branch("second", {"plans/second.md": "# Second\n"}, "File another independent plan")
        self.git("merge", "-q", "--no-edit", "second")
        self.assertEqual(ceo_plan_alarm.culprit(self.repo, "HEAD", "plans/sequence.md"), bad)
        self.first_tick("plans/sequence.md", bad)

    def test_a_refusal_merged_in_from_a_branch_names_the_branch_commit(self):
        self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md\n- orders/212-next.md after 211\n"},
                    "File a valid plan")
        bad = self.branch("broken", {"plans/sequence.md": "# Sequence\n- orders/211-base.md after 212\n"
                                     "- orders/212-next.md after 211\n"}, "Close a cycle on a branch")
        self.commit({"plans/other.md": "# Other\n- orders/213-last.md\n"}, "File an independent plan on main")
        self.git("merge", "-q", "--no-edit", "broken")
        self.assertEqual(ceo_plan_alarm.culprit(self.repo, "HEAD", "plans/sequence.md"), bad)
        self.first_tick("plans/sequence.md", bad)

    def test_a_merge_that_first_makes_a_cycle_is_blamed_over_a_branch_refused_otherwise(self):
        self.commit({"plans/release.md": "# Release\n- orders/213-last.md\n",
                     "plans/prepare.md": "# Prepare\n- orders/211-base.md\n"}, "File two valid plans")
        lacking = self.branch("release-plan", {"plans/release.md": "# Release\n- orders/213-last.md after 212\n"},
                              "Wait for an order not yet filed")
        self.assertIn("no filed plan lists", self.refusal("plans/release.md", lacking))
        self.commit({"plans/prepare.md": "# Prepare\n- orders/211-base.md\n- orders/212-next.md after 213\n"},
                    "File the order after release")
        self.git("merge", "-q", "--no-edit", "release-plan")
        merge = self.git("rev-parse", "HEAD")
        self.assertEqual(ceo_plan_alarm.culprit(self.repo, "HEAD", "plans/release.md"), merge)
        self.first_tick("plans/release.md", merge)

    def test_a_refusal_turned_into_a_cycle_by_a_later_commit_names_that_commit(self):
        self.commit({"plans/dependent.md": "# Dependent\n- orders/211-base.md\n",
                     "plans/prerequisite.md": "# Prerequisite\n- orders/213-last.md\n"}, "File valid plans")
        self.commit({"plans/dependent.md": "# Dependent\n- orders/211-base.md after 212\n"}, "Wait for an unfiled order")
        bad = self.commit({"plans/prerequisite.md": "# Prerequisite\n- orders/213-last.md\n- orders/212-next.md after 211\n"},
                          "File the awaited order after the waiting one")
        self.assertIn("cycle", self.refusal("plans/dependent.md", bad))
        self.assertEqual(ceo_plan_alarm.culprit(self.repo, "HEAD", "plans/dependent.md"), bad)
        self.first_tick("plans/dependent.md", bad)

    def test_a_merge_that_files_a_missing_order_names_the_branch_commit_that_closed_the_cycle(self):
        self.commit({"plans/release.md": "# Release\n- orders/211-base.md\n",
                     "plans/prepare.md": "# Prepare\n- orders/212-next.md after 211\n"}, "File two valid plans")
        bad = self.branch("release-plan", {"plans/release.md": "# Release\n- orders/211-base.md after 212, 213\n"},
                          "Wait for preparation and checks")
        self.assertIn("no filed plan lists", self.refusal("plans/release.md", bad))  # the cycle is there, unnamed
        self.commit({"plans/checks.md": "# Checks\n- orders/213-last.md\n"}, "File independent checks")
        self.git("merge", "-q", "--no-edit", "release-plan")
        self.assertIn("cycle", self.refusal("plans/release.md", "HEAD"))
        self.assertEqual(ceo_plan_alarm.culprit(self.repo, "HEAD", "plans/release.md"), bad)
        self.first_tick("plans/release.md", bad)

    def test_a_cycle_closed_while_an_order_was_missing_names_the_closing_commit(self):
        self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md\n- orders/212-next.md after 211\n"},
                    "File a valid plan")
        self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md after 213\n- orders/212-next.md after 211\n"},
                    "Wait for an unfiled order")
        bad = self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md after 212, 213\n"
                           "- orders/212-next.md after 211\n"}, "Close a cycle while the order is still unfiled")
        self.assertIn("no filed plan lists", self.refusal("plans/sequence.md", bad))
        self.commit({"plans/checks.md": "# Checks\n- orders/213-last.md\n"}, "File the awaited order")
        self.assertIn("cycle", self.refusal("plans/sequence.md", "HEAD"))
        self.assertEqual(ceo_plan_alarm.culprit(self.repo, "HEAD", "plans/sequence.md"), bad)
        self.first_tick("plans/sequence.md", bad)

    def test_a_missing_order_is_not_traced_as_the_cycle_beside_it(self):
        self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md\n- orders/212-next.md after 211\n"},
                    "File a valid plan")
        cycle = self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md after 212\n"
                             "- orders/212-next.md after 211\n"}, "Close a cycle")
        lacking = self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md after 212, 213\n"
                               "- orders/212-next.md after 211\n"}, "Wait for an unfiled order too")
        self.assertIn("cycle", self.refusal("plans/sequence.md", cycle))
        self.assertEqual(ceo_plan_alarm.culprit(self.repo, "HEAD", "plans/sequence.md"), lacking)

    def test_a_merge_that_swaps_a_hidden_cycle_for_another_names_the_merge(self):
        self.commit_order("214-check.md")
        self.commit({"plans/release.md": "# Release\n- orders/211-base.md\n",
                     "plans/prepare.md": "# Prepare\n- orders/212-next.md after 211\n- orders/213-last.md\n"},
                    "File valid release and preparation plans")
        self.branch("rework", {"plans/prepare.md": "# Prepare\n- orders/212-next.md\n"
                               "- orders/213-last.md after 211\n",
                               "plans/checks.md": "# Checks\n- orders/214-check.md\n"},
                    "Move the wait, file checks")
        hidden = self.commit({"plans/release.md": "# Release\n- orders/211-base.md after 212, 213, 214\n"},
                             "Close cycle 211-212 while 214 is unfiled")
        self.assertIn("no filed plan lists", self.refusal("plans/release.md", hidden))
        self.git("merge", "-q", "--no-edit", "rework")
        merge = self.git("rev-parse", "HEAD")
        self.assertIn("cycle", self.refusal("plans/release.md", merge))  # now 211-213, not 211-212
        self.assertEqual(ceo_plan_alarm.culprit(self.repo, "HEAD", "plans/release.md"), merge)
        self.first_tick("plans/release.md", merge)

    def test_a_commit_that_files_the_missing_order_and_swaps_the_cycle_names_itself(self):
        self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md\n- orders/212-next.md after 211\n"},
                    "File a valid plan")
        hidden = self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md after 212, 213\n"
                              "- orders/212-next.md after 211\n"}, "Close cycle 211-212 while 213 is unfiled")
        self.assertIn("no filed plan lists", self.refusal("plans/sequence.md", hidden))
        swap = self.commit({"plans/sequence.md": "# Sequence\n- orders/211-base.md after 212, 213\n"
                            "- orders/212-next.md\n",
                            "plans/checks.md": "# Checks\n- orders/213-last.md after 211\n"},
                           "Open 211-212, file 213 and close 211-213")
        self.assertIn("cycle", self.refusal("plans/sequence.md", swap))
        self.assertEqual(ceo_plan_alarm.culprit(self.repo, "HEAD", "plans/sequence.md"), swap)
        self.first_tick("plans/sequence.md", swap)


class Join(test_tick.TickCase):
    """Bug 235's episodes and bug 236's commit, joined: one event that names the commit, and one wake, per episode."""
    stuck = test_stuck_lines.StuckLines
    quiet, set_decider, origin = stuck.quiet, stuck.set_decider, stuck.origin
    del stuck

    def test_each_episode_is_one_event_naming_its_commit_and_one_wake(self):
        self.env[TRIAL] = "1"
        path, reason = "plans/rhythm.md", "after must name earlier lines of the plan"
        seen = self.set_decider("import json, sys\nopen(sys.argv[1], 'a').write(json.dumps(sys.stdin.read()) + '\\n')\n"
                                "print(json.dumps({'decision': 'file', 'reason': 'Received the plan refusal.'}))\n",
                                extra_toml="")
        self.addCleanup(self.quiet)
        (self.repo / "plans").mkdir()
        for slug in ("212-first", "213-next"):
            (self.repo / "orders" / f"{slug}.md").write_text(order_text("test -f built", title=slug))

        def commit(text, message):
            (self.repo / path).write_text(text)
            self.git("add", "plans", "orders", "ceo.toml", ".gitignore")
            self.git("commit", "-qm", message)
            return self.git("rev-parse", "HEAD")

        def tick(times):
            for _ in range(times):
                done = self.ceo("tick", "--worker", self.model("build"), "--reviewer", self.model("clean"),
                                "--timeout", "30")
                self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
                self.quiet()

        def told(sha):
            rows, bad = events(self.repo)
            self.assertFalse(bad)
            said = [row["sentence"] for row in rows if row.get("event") == "plan refused"]
            briefs = list(map(json.loads, seen.read_text().splitlines())) if seen.exists() else []
            self.assertTrue(all(path in one and reason in one for one in said), said)
            return len(said), sum(sha in one for one in said), len([b for b in briefs if path in b and reason in b]), \
                sum(sha in brief for brief in briefs)

        commit("# Rhythm\n- orders/212-first.md\n- orders/213-next.md after 212\n", "File a valid plan")
        first = commit("# Rhythm\n- orders/213-next.md after 212\n- orders/212-first.md\n", "Refuse it")
        commit("# Rhythm\n- orders/213-next.md after 212\n- orders/212-first.md\n\nA note.\n", "Add prose")
        self.origin()
        tick(1)
        self.assertEqual(told(first), (1, 1, 1, 1), "the first tick: one event naming the commit, one wake")
        tick(2)
        self.assertEqual(told(first), (1, 1, 1, 1), "the same episode is told and woken no more")
        commit("# Rhythm\n- orders/212-first.md\n- orders/213-next.md after 212\n", "Repair it")
        self.git("push", "-q")
        tick(1)
        again = commit("# Rhythm\n- orders/213-next.md after 212\n- orders/212-first.md\n", "Refuse it again")
        self.git("push", "-q")
        tick(2)
        self.assertEqual(told(again), (2, 1, 2, 1), "a new refusal: one more event naming its commit, one more wake")


class Reading(test_tick.TickCase):
    """Review of round 1: the refusals read the main the pass held orders from, and bug 235's record is carried over."""
    origin, commit, quiet = test_stuck_lines.StuckLines.origin, PlanAlarm.commit, PlanAlarm.quiet
    path, reason = "plans/rhythm.md", "after must name earlier lines of the plan"
    good, bad = "# Rhythm\n- orders/211-base.md\n- orders/212-next.md after 211\n", \
        "# Rhythm\n- orders/212-next.md after 211\n- orders/211-base.md\n"

    def setUp(self):
        super().setUp()
        self.addCleanup(self.quiet)
        with (self.repo / "ceo.toml").open("a") as config:
            config.write('ceo = ""\n')
        for name in ("211-base.md", "212-next.md"):
            self.commit_order(name)
        (self.repo / "plans").mkdir()

    def tick(self):
        done = self.ceo("tick", "--worker", self.model("build"))
        self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)
        rows, bad = events(self.repo)
        self.assertFalse(bad)
        return [row for row in rows if row.get("slug") == "rhythm"]

    def test_a_folder_read_when_origin_fetch_fails_frees_what_origin_last_refused(self):
        self.commit({self.path: self.bad}, "Refuse the plan")
        self.origin()
        self.assertEqual([row["event"] for row in self.tick()], ["plan refused"])
        self.commit({self.path: self.good}, "Repair it in the folder alone")
        self.git("remote", "set-url", "origin", "../unavailable.git")
        rows = self.tick()
        status = (self.repo / "STATUS.md").read_text()
        self.assertIn("origin fetch failed", status)
        self.assertNotIn(self.reason, status)
        self.assertEqual([row["event"] for row in rows], ["plan refused", "plan"], rows)
        self.assertIn("reads again or is gone", rows[-1]["sentence"])
        self.assertFalse((self.repo / ".ceo" / "plan-refusals" / "rhythm.json").exists())

    def test_bug_235s_record_ends_an_episode_whose_plan_main_removed_before_the_upgrade(self):
        first = self.commit({self.path: self.bad}, "Refuse the plan")
        self.origin()
        state = self.repo / ".ceo"
        state.mkdir(exist_ok=True)
        said = f"`{self.path}` cannot be read: {self.reason}, so no order it lists can start"
        event(self.repo, "plan", "rhythm", said)  # as bug 235's handler told it, with its one record beside
        write_json(state / "plan-refusals.json", {"rhythm": first, "../gone": first})
        self.git("rm", "-q", self.path)
        self.git("commit", "-qm", "Remove the plan")
        self.git("push", "-q")
        (self.repo / "plans").mkdir()
        again = self.commit({self.path: self.bad}, "File it again, refused")
        self.git("push", "-q")
        rows = self.tick()
        self.assertEqual([row["event"] for row in rows], ["plan", "plan", "plan refused"], rows)
        self.assertIn(f"since commit {again}:", rows[-1]["sentence"])
        self.assertFalse((state / "plan-refusals.json").exists())
        self.assertEqual(sorted(p.name for p in (state / "plan-refusals").iterdir()), ["rhythm.json"])
        self.assertEqual(json.loads((state / "plan-refusals" / "rhythm.json").read_text())["read"], again)
        self.assertEqual(len(self.tick()), 3, "the new episode is told once")

if __name__ == "__main__":
    unittest.main()
