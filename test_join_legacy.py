"""Legacy join fix-round advancement, Held refusal cleanup, and detached-worker teardown waits."""
import io
import json
import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo
import test_join
from test_ceo import order_text
from test_door import DoorCase


class LegacyJoinRounds(DoorCase):
    def setUp(self):
        super().setUp()
        self.started_agents = []
        self.addCleanup(self.wait_agents)

    def tick(self, *args):
        out = super().tick(*args)
        for kind, order in ceo.re.findall(r"ceo: started the (run|review) of (orders/[^\s]+\.md)", out):
            self.started_agents.append((kind, ceo.slugify(ceo.Path(order).stem)))
        return out

    def wait_agents(self):
        ceo_dir = self.repo / ".ceo"
        for kind, slug in self.started_agents:
            rec, lock = self.run_dir(slug) / ceo.RECORD[kind], ceo_dir / "locks" / f"{slug}.{kind}"
            self.wait_for(lambda r=rec, l=lock: r.exists() and not ceo.held(l), f"{kind} {slug}")
        self.wait_for(lambda: not any(ceo.held(p) for p in [
            *(ceo_dir / "locks").glob("*"), *(ceo_dir / "plan-starts").glob("*"),
            *(ceo_dir / "decisions").glob("*/launch"), *(ceo_dir / "decisions").glob("*/lock")])
            and not any(ceo.groups_alive(ceo.read_json(p)) for p in (ceo_dir / "locks").glob("*.json")), "agents")

    def test_legacy_joins_advance_from_last_non_join_round_and_stop_after_round_three(self):
        base = order_text("test -f built")
        # Round 1 -> three legacy joins (ROUND 2..4) -> review fails: next fix round is round 2, then round 3.
        previous = "920-work"
        self.commit_order(f"{previous}.md", base)
        for join, header in ((1, 2), (2, 3), (3, 4)):
            slug = f"920-join-{join:07x}"
            self.commit_order(f"{slug}.md", f"ROUND: {header}\nREPLACES: orders/{previous}.md\n" + base)
            previous = slug
        worker = shlex.join([sys.executable, "-c",
            "import re, subprocess, sys\n"
            "text = sys.stdin.read()\n"
            "if m := re.search(r'git merge --no-edit ([0-9a-f]{40})', text):\n"
            "    subprocess.run(['git', 'merge', '-q', '--no-edit', m[1]], check=True)\n"
            "names = ['built', *re.findall(r'test -f (proof\\d*)', text)]\n"
            "for name in names:\n"
            "    open(name, 'w').write(name + '\\n')\n"
            "subprocess.run(['git', 'add', *names], check=True)\n"
            "subprocess.run(['git', 'commit', '-qm', 'fix'], check=True)\n"])
        reviewer = lambda name: shlex.join([sys.executable, "-c",
            f"import json, sys; sys.stdin.read(); json.dump({{'summary': 'x', 'findings': [{{'claim': '{name} missing', 'command': 'test -f {name}'}}]}}, open('REVIEW.json', 'w'))"])
        for current, expected, next_num, missing in ((f"orders/{slug}.md", "orders/920-round-2.md", 2, "proof1"),
                                                     ("orders/920-round-2.md", "orders/920-round-3.md", 3, "proof2")):
            ran = self.ceo("run", current, "--worker", worker)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            self.assertEqual(self.ceo("review", current, "--reviewer", reviewer(missing)).returncode, 1)
            with patch.dict(os.environ, self.env, clear=True):
                ceo.fix_moves(self.repo)
            self.git("pull", "-q", "--ff-only", "origin", "main")
            self.assertTrue((self.repo / expected).is_file(), f"missing {expected} after {current}")
            head = (self.repo / expected).read_text().split("\n## ", 1)[0]
            self.assertIn(f"\nROUND: {next_num}\nREPLACES: {current}\n", head)
        ran = self.ceo("run", "orders/920-round-3.md", "--worker", worker)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        # Round 3 -> legacy join (ROUND 4) -> review fails: round 3 already ran, so no round 4 is filed.
        self.commit_order("921-round-3.md", "ROUND: 3\n" + base)
        self.commit_order("921-join-0000001.md", "ROUND: 4\nREPLACES: orders/921-round-3.md\n" + base)
        self.assertEqual(self.ceo("run", "orders/921-join-0000001.md", "--worker", self.model("build")).returncode, 0)
        self.assertEqual(self.ceo("review", "orders/921-join-0000001.md", "--reviewer", self.model("doubt")).returncode, 1)
        with patch.dict(os.environ, self.env, clear=True):
            ceo.fix_moves(self.repo)
        self.assertEqual(self.git("ls-tree", "--name-only", "origin/main", "--", "orders/921-round-4.md"), "")
        # CEO round decision and follow-up joining also read the last non-join round, not the legacy header.
        round_ans = json.dumps(dict(decision="round", reason="Fix the finding.", order=base))
        files_r3 = {"orders/921-round-3.md": "ROUND: 3\n" + base,
                    "orders/921-join-0000001.md": "ROUND: 4\nREPLACES: orders/921-round-3.md\n" + base}
        refused, writes = ceo.ceo_decisions.transform(round_ans, files_r3, dict(slug="921-join-0000001", last_progress=0), 3, ceo.now())
        self.assertEqual((refused["decision"], set(writes)), ("ask", {"decisions.md"}))
        self.assertIn("`ROUND: 4` exceeds `round_cap` 3", refused["reason"])
        self.commit_order("922-round-2.md", "ROUND: 2\n" + base)
        self.commit_order("922-join-0000001.md", "ROUND: 3\nREPLACES: orders/922-round-2.md\n" + base)
        self.commit_order("922-join-0000002.md", "ROUND: 4\nREPLACES: orders/922-join-0000001.md\n" + base)
        files_r2 = {p: (self.repo / p).read_text() for p in ("orders/922-round-2.md", "orders/922-join-0000001.md", "orders/922-join-0000002.md")}
        admitted, writes = ceo.ceo_decisions.transform(round_ans, files_r2, dict(slug="922-join-0000002", last_progress=0), 3, ceo.now())
        self.assertEqual(admitted["decision"], "round")
        self.assertIn("orders/922-round-3.md", writes)
        self.assertIn("\nROUND: 3\nREPLACES: orders/922-join-0000002.md\n", writes["orders/922-round-3.md"])
        row = ceo.order_snapshot(self.repo)["orders/922-join-0000002.md"]
        found = dict(order="orders/922-join-0000002.md", head=self.git("rev-parse", "HEAD"), conflicts=["shared.txt"])
        joined_files, _, joined = ceo.joining(self.repo, found, row)("HEAD")
        self.assertIn("\nROUND: 2\nREPLACES: orders/922-join-0000002.md\n", joined_files[joined].split("\n## ", 1)[0])

    def test_held_clears_obsolete_round_cap_for_queued_legacy_join_and_keeps_active_refusals_and_notes(self):
        base = order_text("test -f built")
        self.commit_order("923-first.md", base)
        self.commit_order("924-round-3.md", "ROUND: 3\n" + base)
        join_path = "orders/924-join-0000001.md"
        self.commit_order("924-join-0000001.md", "ROUND: 4\nREPLACES: orders/924-round-3.md\n" + base)
        real_cap = "orders/925-round-4.md"
        self.commit_order("925-round-4.md", "ROUND: 4\n" + base)
        (self.repo / "plans").mkdir()
        (self.repo / "plans/queue.md").write_text(
            "# Queue\nat once 1\n- orders/923-first.md — takes slot\n- orders/924-round-3.md — legacy join waits for slot\n")
        self.commit_all("Plan holding legacy join behind active slot")
        reason = "`ROUND: 4` exceeds `round_cap` 3"
        obsolete = f"- `{join_path}` not started: {reason}."
        older_obsolete = ceo.older(obsolete)
        still_capped = f"- `{real_cap}` not started: {reason}."
        status = self.repo / "STATUS.md"
        notes = f"## Notes\n{obsolete}\n"
        status.write_text(f"# Status\n\n## Needs attention\n{obsolete}\n{older_obsolete}\n{still_capped}\n\n{notes}")
        self.tick("--worker", self.model("build"))
        # 924-join-0000001 waited for its plan slot, yet its obsolete round-cap lines leave Held immediately.
        self.assertFalse(self.run_dir("924-join-0000001").exists())
        text = status.read_text()
        held_lines = [line for line, inside in zip(text.splitlines(), ceo.in_held(text.splitlines())) if inside]
        self.assertNotIn(obsolete, held_lines)
        self.assertNotIn(older_obsolete, held_lines)
        self.assertIn(still_capped, held_lines)
        self.assertIn(notes, text)
        self.wait_agents()  # finish 923-first before breaking ceo.toml for the unreadable-cap control
        # An unreadable round_cap must not cause settled_holds() to discard an existing refusal.
        status.write_text(f"# Status\n\n## Held\n{obsolete}\n")
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write("round_cap = 0\n")
        orders = ceo.order_snapshot(self.repo)
        self.assertEqual(ceo.settled_holds(self.repo, ceo.order_families(orders), orders), [])

    def test_other_join_round_tests_wait_for_detached_workers_before_removing_fixtures(self):
        cases = (
            ("test_after_fourth_join_refusal_same_order_rounds_are_refused_and_second_chance_revises",
             "916-revised-after-join-cap", False),
            ("test_old_rule_pending_joins_through_the_third_run_regardless_of_round_header",
             "908-join-0000001", True),
        )
        for test_name, slug, fail_mid_test in cases:
            with self.subTest(test=test_name, slug=slug, fail_mid_test=fail_mid_test):
                class SlowPublish(test_join.JoinRounds):
                    def setUp(self):
                        super().setUp()
                        self.started_target = False
                        self.publishing = self.tmp / f"pub-{slug}"
                        gh = self.tmp / "fakebin" / "gh"
                        shebang, code = gh.read_text().split("\n", 1)
                        pause = ("import sys, time\n"
                                 f"if sys.argv[1:3] == ['pr', 'create'] and 'order/{slug}' in sys.argv:\n"
                                 f"    open({str(self.publishing)!r}, 'w').close()\n"
                                 "    time.sleep(2)\n")
                        gh.write_text(f"{shebang}\n{pause}{code}")

                    def tick(self, *args):
                        out = super().tick(*args)
                        if f"started the run of orders/{slug}.md" in out:
                            self.started_target = True
                            if fail_mid_test:
                                raise RuntimeError("mid-test abort after detached worker start")
                        return out

                case = SlowPublish(test_name)
                cleanup, observed = tempfile.TemporaryDirectory.cleanup, []

                def observe_cleanup(folder):
                    try:
                        if Path(folder.name).resolve() == case.tmp and case.started_target:
                            result = case.run_dir(slug) / "result.json"
                            lock = case.repo / ".ceo" / "locks" / f"{slug}.run"
                            observed.append((result.exists(), ceo.held(lock), case.publishing.exists()))
                            if not result.exists() or ceo.held(lock):
                                case.wait_for(lambda: result.exists() and not ceo.held(lock), "detached finished")
                    finally:
                        cleanup(folder)

                with patch.object(tempfile.TemporaryDirectory, "cleanup", observe_cleanup):
                    outcome = unittest.TextTestRunner(stream=io.StringIO()).run(case)
                if fail_mid_test:
                    self.assertEqual(len(outcome.errors), 1)
                    self.assertIn("mid-test abort after detached worker start", outcome.errors[0][1])
                else:
                    self.assertTrue(outcome.wasSuccessful(), outcome.errors + outcome.failures)
                self.assertEqual(observed, [(True, False, True)],
                                 f"cleanup ran before detached worker {slug} finished publishing: {observed}")


if __name__ == "__main__":
    unittest.main()
