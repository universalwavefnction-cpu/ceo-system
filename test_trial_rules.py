"""The trial's rules at every way in: a try needs a passing trial on its main (legacy settlement, `ceo.py need`, a close),
a pass needs what it saw, a failure files one repair (whatever the trial's exit, after a refused record) and never runs
again before a merge under its intent, its done-when keeps the proof's own exit and root, and every verdict is kept."""
import json
import sys
import time
import unittest
from pathlib import Path

import ceo
import ceo_trial
from ceo_base import Refused
from test_ceo import hand
from test_trial import SHOP, TrialCase, order

PROBE = ("import json, subprocess, sys\nfor line in sys.stdin.read().splitlines():\n"
         "    if line.startswith('Probe: '): subprocess.run(['bash', '-c', line[7:]], check=True)\n")


class TrialRules(TrialCase):
    def scene(self, mode, *extra, files=None):
        self.set_trial_cmd(mode, *extra)
        config = self.repo / "ceo.toml"
        config.write_text('ceo = ""\n' + config.read_text())  # no decider restating the book in these passes
        self.shop(files)

    def tick(self):
        done = self.ceo("tick", "--worker", self.model("clean"))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def verdict_on(self, main, **fields):
        folder = self.repo / ".ceo" / "trials"
        folder.mkdir(parents=True, exist_ok=True)
        record = {"intent": "intents/shop.md", "main": main, "at": "2026-12-16T00:00:00+00:00", "runs": True, "valid": True,
                  "how_to_open": "open http://127.0.0.1:8000/shop", "saw": "Paid at the till.", "broken": [],
                  "proof_cmd": "", "error": "", "fix_order": "", **fields}
        (folder / "shop.json").write_text(json.dumps(record))

    def orders(self, ref="main"):
        return self.git("ls-tree", "--name-only", ref, "orders/").splitlines()

    def gate_of(self, verdict, proof_failed):
        main = self.git("rev-parse", "main")
        _, text = ceo_trial._build_fix_order(self.repo, main, "intents/shop.md", main, verdict, proof_failed)
        return main, ceo.parse_order(text)[1]

    def fallback(self, files, proof):
        """The fallback gate of a trial that failed with no proof on main holding files, and its proof script written."""
        self.file({"intents/shop.md": SHOP, **files})
        gate = self.gate_of({"saw": "fails", "broken": ["fails at start"], "proof_cmd": ""}, False)[1]
        return gate, self.script(gate, proof)

    def test_2_need_try_waits_for_a_trial_that_passed_on_main_even_while_a_step_is_still_unbuilt(self):
        two = SHOP.replace("  - The cart #p1\n", "  - The cart #p1\n  - The till #p2\n")
        self.scene("fail_nocmd", files={"intents/shop.md": two})
        refused = self.ceo(*hand(self, "Shop is ready for a first look", "--intent", "intents/shop.md"))
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("no trial passed", refused.stderr)
        self.assertEqual([r for r in self.rows() if r.get("need") == "try"], [])
        self.verdict_on(self.git("rev-parse", "main"))
        took = self.ceo(*hand(self, "Shop is ready for a first look", "--intent", "intents/shop.md"))
        self.assertEqual(took.returncode, 0, took.stderr)
        self.assertEqual([r["what"] for r in self.rows() if r.get("need") == "try"], ["Shop is ready for a first look"])

    def test_3_a_pass_that_saw_only_blanks_is_no_verdict_and_closes_nothing(self):
        for saw in ("   ", "\n\t", None):
            line = json.dumps({"runs": True, "how_to_open": "bash shop.sh", **({} if saw is None else {"saw": saw})})
            with self.assertRaises(Refused, msg=line):
                ceo_trial.parse_verdict(line)
        self.scene("pass")
        self.trial_stub.write_text("print('{\"runs\": true, \"how_to_open\": \"bash shop.sh\", \"saw\": \" \\\\n \"}')\n")
        self.tick()
        verdict = self.wait_verdict("shop")
        self.assertEqual((verdict["valid"], verdict["runs"]), (False, False), verdict)
        self.assertIsNone(ceo_trial.passed(self.repo, "intents/shop.md", verdict["main"], (), {}))
        self.tick()
        self.assertIsNone(self.show("intents/shop.closed"))
        self.assertEqual([r for r in self.rows() if r.get("need") == "try"], [])

    def test_4_two_earlier_tries_with_no_use_hold_it_open_and_both_shut_when_its_ceo_hands_it_over(self):
        self.scene("pass")
        main = self.git("rev-parse", "main")
        rows = [{"need": "try", "id": n, "what": f"Preview {n}", "intent": "intents/shop.md",
                 "at": "2026-12-10T12:00:00+00:00", "main": main} for n in (1, 2)]
        self.file({"book.jsonl": "".join(json.dumps(r) + "\n" for r in rows)}, "two earlier previews")
        self.tick()
        self.wait_verdict("shop")
        self.tick()
        self.assertIsNone(self.show("intents/shop.closed"), "a try that says no use closed it")
        done = self.ceo(*hand(self, "Shop — ready for you to try", "--intent", "intents/shop.md"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git("rev-list", "--count", f"{main}..main"), "2", "the earlier tries were not shut in the try's own commit")
        self.tick()
        self.assertIsNotNone(self.show("intents/shop.closed"))
        shut = {r["done"] for r in self.rows() if "done" in r}
        self.assertTrue({1, 2} <= shut, self.rows())
        open_tries = [r["what"] for r in self.rows() if r.get("need") == "try" and r["id"] not in shut]
        self.assertEqual(open_tries, ["Shop — ready for you to try"])

    def test_5_an_invalid_trial_runs_again_by_hand_only_after_a_merge_under_its_intent(self):
        self.scene("bad_json")
        self.assertEqual(self.ceo("trial", "intents/shop.md").returncode, 0)
        self.assertFalse(self.wait_verdict("shop")["valid"])
        self.file({"README.md": "unrelated\n"}, "unrelated work moves main")
        self.assertEqual(self.ceo("trial", "intents/shop.md").returncode, 0)
        self.assertEqual(len(self.trials()), 1, "a trial ran again by hand with no merge under its intent")
        self.file({"orders/002-fix.md": order("Fix", "intents/shop.md on top")}, "a fix under the intent")
        self.land("002-fix")
        self.assertEqual(self.ceo("trial", "intents/shop.md").returncode, 0)
        self.assertEqual(len(self.trials()), 2, "a merge under the intent did not let the trial run again")

    def test_6_a_negative_verdict_with_no_proof_and_a_failing_exit_files_one_script_repair(self):
        self.scene("pass")
        self.trial_stub.write_text(PROBE + "print(json.dumps(dict(runs=False, saw='Blank screen.', "
                                   "broken=['the root view is empty'])))\nsys.exit(3)\n")
        self.tick()
        verdict = self.wait_verdict("shop")
        self.assertEqual((verdict["valid"], verdict["runs"], verdict.get("exit")), (True, False, 3), verdict)
        self.assertEqual(len(self.orders()), 2, self.orders())
        self.assertIn("-repro.sh", ceo.parse_order(self.show(verdict["fix_order"]))[1])

    def test_7_a_negative_verdict_recorded_without_its_repair_files_it_on_the_next_pass_once(self):
        self.scene("fail_cmd")
        main = self.git("rev-parse", "main")
        self.verdict_on(main, runs=False, how_to_open="", saw="Till returned 500.", broken=["500 on /till"],
                        proof_cmd="test -f till-fixed.txt", proof_failed=True, error="the trial fix order is not saved")
        self.tick()
        filed = [p for p in self.orders() if p != "orders/001-cart.md"]
        self.assertEqual(len(filed), 1, filed)
        self.assertIn(f"`{main}`", self.show(filed[0]))
        kept = json.loads((self.repo / ".ceo" / "trials" / "shop.json").read_text())
        self.assertEqual((kept["fix_order"], kept["error"]), (filed[0], ""))
        self.tick()
        self.assertEqual([p for p in self.orders() if p != "orders/001-cart.md"], filed, "the repair was filed twice")
        self.assertEqual(self.trials(), [], "refiling the repair ran the trial again")

    def test_7b_a_repair_that_cannot_be_built_is_kept_as_its_error_and_never_breaks_the_pass(self):
        self.scene("fail_cmd")
        self.verdict_on(self.git("rev-parse", "main"), runs=False, how_to_open="", saw="Till returned 500.",
                        broken=None, proof_cmd="test -f till-fixed.txt", proof_failed=True)
        self.tick()
        kept = json.loads((self.repo / ".ceo" / "trials" / "shop.json").read_text())
        self.assertEqual(kept["fix_order"], "")
        self.assertTrue(kept["error"], kept)
        self.assertEqual(self.orders(), ["orders/001-cart.md"])

    def test_8_a_proof_whose_first_command_fails_gates_by_its_own_exit_before_and_after_the_fix(self):
        self.file({"intents/shop.md": SHOP})
        for cmd in ("false; test -f till-fixed.txt", "test -f gone.log && exit 0\ntest -f till-fixed.txt"):
            with self.subTest(cmd=cmd):
                (self.repo / "till-fixed.txt").unlink(missing_ok=True)
                _, gate = self.gate_of({"saw": "500", "broken": ["till"], "proof_cmd": cmd}, True)
                self.assertFalse(self.passes(gate), gate)
                (self.repo / "till-fixed.txt").write_text("ok\n")
                self.assertTrue(self.passes(gate), gate)

    def test_9_a_proof_script_finding_its_root_through_an_absolute_path_tests_each_build_from_its_own_root(self):
        gate, _ = self.fallback({"shop.sh": "exit 1\n"}, 'root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)\nbash "$root/shop.sh"\n')
        self.assertFalse(self.passes(gate), "the gate passed while the product still fails")
        (self.repo / "shop.sh").write_text("exit 0\n")
        self.assertTrue(self.passes(gate), "the tested build's own copy of the script did not fail there")

    def test_10_a_try_opens_by_its_trials_own_words_tabs_spaces_and_lines_kept(self):
        self.file({"intents/shop.md": SHOP})
        main = self.git("rev-parse", "main")
        for how in ("bash 'Shop  Demo.sh'", "open 'a\tb  c'", "cd shop\n  ./run"):
            self.verdict_on(main, how_to_open=how)
            self.assertEqual(ceo_trial.opens_of(self.repo, {"main": main}, "intents/shop.md", ()), how)

    def test_11_every_stage_proof_line_holds_the_trial_back_and_none_is_quoted_in_its_brief(self):
        text = (SHOP + "### Ship\n- plans/ship.md — the ship\n"
                "- Refunds land the same day — measured on the bank's statement, not the shop's #q2\n"
                "- Receipts reach the inbox #q3\n")
        prompt = ceo_trial.brief("intents/shop.md", "main", text).decode()
        data = json.loads(prompt.rsplit("Quoted records:\n", 1)[1])
        self.assertEqual((sorted(data), data["proof_lines"]), (["intent", "main", "proof_lines", "title"], [
            "Proof: a shopper pays for one item", "Proof: receipt totals match the cart"]))
        self.scene("pass", files={"intents/shop.md": text})
        for key, left in (("#q3", ["#q2"]), ("#q2", [])):
            self.assertEqual(self.ceo("trial", "intents/shop.md").returncode, 0)
            self.assertEqual(self.trials(), [], f"tried while {key} had not passed")
            self.assertEqual(self.ceo("proof", "intents/shop.md", key, "true").returncode, 0)
            _, _, info = ceo_trial._counted(self.repo, self.git("rev-parse", "main"), "intents/shop.md")
            self.assertEqual([p["key"] for p in ceo_trial.owes(info)], left)
        self.assertEqual(self.ceo("trial", "intents/shop.md").returncode, 0)
        self.assertEqual(len(self.trials()), 1, "the proven intent was not tried")

    def test_12_two_failed_trials_on_two_mains_are_both_kept_with_what_each_saw(self):
        answers = self.tmp / "answers.json"
        answers.write_text(json.dumps([{"runs": False, "saw": f"Failure {n}", "broken": [f"fault {n}"]} for n in (1, 2)]))
        self.scene("scripted", answers)
        self.tick()
        first = self.wait_verdict("shop")
        self.land(Path(first["fix_order"]).stem)  # its own repair merges
        self.tick()
        self.wait_for(lambda: len(self.trials()) == 2 and not ceo_trial.running(self.repo), "the second trial ran")
        second = self.wait_verdict("shop")
        self.assertNotEqual(first["main"], second["main"])
        kept = self.repo / ".ceo" / "trials" / "shop.verdicts"
        for verdict in (first, second):
            words = (kept / f"{verdict['main']}.txt").read_text()
            self.assertIn(f"main: {verdict['main']}", words)
            self.assertIn(verdict["saw"], words)

    def test_13_a_model_that_fails_its_login_probe_never_holds_the_tick_and_tests_nothing(self):
        self.trial_stub.write_text("import sys\nif sys.stdin.read().startswith('Reply with the single word ok.'):\n"
                                   "    import time; time.sleep(8); print('Please log in'); sys.exit(1)\n"
                                   "print('{\"runs\": true, \"how_to_open\": \"open ./shop\", \"saw\": \"Shop opened\"}')\n")
        model = self.tmp / "trial-model"
        model.symlink_to(sys.executable)
        config = self.repo / "ceo.toml"
        config.write_text('ceo = ""\n' + config.read_text() + f'trial = "{model} {self.trial_stub}"\n[isolation]\ntrial-model = ""\n')
        self.shop()
        began = time.monotonic()
        self.tick()
        self.assertLess(time.monotonic() - began, 6, "the tick waited on the trial model's login probe")
        self.wait_for(lambda: (self.repo / ".ceo" / "login.json").exists() and not ceo_trial.running(self.repo),
                      "the trial's own process probed the login", timeout=30)
        self.assertIsNone(ceo_trial.read_verdict(self.repo, "intents/shop.md"), "a model that cannot log in left a verdict")
        self.assertIsNone(self.show("intents/shop.closed"))

    def test_14_a_proof_that_reads_git_passes_on_both_builds_and_so_never_gates_the_repair(self):
        gate, _ = self.fallback({"shop.sh": "exit 1\n"}, "git ls-files --error-unmatch shop.sh >/dev/null\n")  # true in either build
        self.assertFalse(self.passes(gate), "a tested build without its Git checkout counted as the failure reproduced")

    def test_15_a_repaired_helper_in_a_trials_subfolder_is_tested_as_it_was_and_a_new_one_is_carried_in(self):
        gate, _ = self.fallback({"trials/lib/env.sh": "READY=no\n"}, ". trials/lib/env.sh && . trials/lib/check.sh\n")
        self.file({"trials/lib/env.sh": "READY=yes\n", "trials/lib/check.sh": 'test "$READY" = yes\n'}, "repair the helper")
        self.assertTrue(self.passes(gate), "the tested build's own helper was replaced by the repaired one")

    def test_16_a_legacy_passing_verdict_on_an_older_main_is_kept_when_a_failure_replaces_it(self):
        self.scene("fail_cmd")
        older = self.git("rev-parse", "main")
        self.verdict_on(older, saw="Paid at the till on the older build.")
        (self.repo / ".ceo" / "trials" / "shop.verdicts").mkdir(exist_ok=True)  # written before this main was archived
        self.file({"README.md": "newer main\n"}, "main moves on")
        self.assertEqual((self.ceo("trial", "intents/shop.md").returncode, self.trials()), (0, []), "unrelated work ran a passing trial again")
        self.file({"orders/002-more.md": order("More", "intents/shop.md on top")}, "more under the intent")
        self.land("002-more")
        tested = self.git("rev-parse", "main")
        self.assertEqual(self.ceo("trial", "intents/shop.md").returncode, 0)
        newer = self.wait_verdict("shop")
        self.assertEqual((newer["main"], newer["runs"]), (tested, False), newer)
        kept = self.repo / ".ceo" / "trials" / "shop.verdicts"
        for main, saw in ((older, "Paid at the till on the older build."), (newer["main"], newer["saw"])):
            words = (kept / f"{main}.txt").read_text()
            self.assertIn(f"main: {main}", words)
            self.assertIn(saw, words)

    def test_17_a_helper_the_tested_build_names_from_its_own_folder_stays_absent_in_its_checkout(self):
        gate, _ = self.fallback({"trials/run.sh": 'bash "$(dirname "$0")/till.sh"\n'}, "bash trials/run.sh\n")
        self.file({"trials/till.sh": "echo 'Till is ready'\n"}, "restore the till helper")
        self.assertTrue(self.passes(gate), "the restored helper was carried into the tested build, which then passed")

    def test_18_a_new_fixture_folder_linked_to_the_build_is_carried_in_as_a_link(self):
        start = 'READY=yes\nif [ -f "$1" ]; then . "$1"; fi\ntest "$READY" = yes\n'
        gate, _ = self.fallback({"shop.sh": start, "config/shop.env": "READY=no\n"}, "bash shop.sh trials/customer/shop.env\n")
        (self.repo / "trials" / "customer").symlink_to("../config")
        self.file({"config/shop.env": "READY=yes\n"}, "fix the customer configuration")
        self.assertTrue(self.passes(gate), "the linked fixture folder was dropped and the tested build ran with defaults")

    def test_19_a_proof_reading_origin_main_sees_the_tested_commit_after_origin_moves_on(self):
        reads = 'git show origin/main:config/till.conf | grep -Exq '
        gate, _ = self.fallback({"shop.sh": reads + "'ready=yes'\n", "config/till.conf": "ready=1\n"}, "bash shop.sh\n")
        origin = self.tmp / "origin.git"
        self.git("init", "-q", "--bare", str(origin))
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "origin", "main:main")
        self.git("fetch", "-q", "origin")
        self.git("switch", "-qc", "order/002-shop-trial-fix")
        self.file({"shop.sh": reads + "'ready=(yes|1)'\n"}, "accept the legacy till setting")
        self.assertTrue(self.passes(gate), "the repair failed its gate before origin moved")
        self.git("switch", "-q", "main")
        self.file({"config/till.conf": "ready=yes\n"}, "the default till setting changes")
        self.git("push", "-q", "origin", "main:main")
        self.git("fetch", "-q", "origin")
        self.git("switch", "-q", "order/002-shop-trial-fix")
        self.assertTrue(self.passes(gate), "the tested build read origin's newer main and passed its own proof")

    def test_20_a_missing_config_the_tested_build_reads_from_a_trials_folder_by_a_relative_path_stays_missing(self):
        gate, _ = self.fallback({"shop.sh": 'cd trials/conf && . ./till.env && test "$TILL" = on\n', "trials/conf/.keep": ""}, "bash shop.sh\n")
        self.file({"trials/conf/till.env": "TILL=on\n"}, "restore the till configuration")
        self.assertTrue(self.passes(gate), "the restored configuration was carried into the tested build, which then passed")

    def test_21_a_fixture_named_only_by_a_carried_fixture_is_carried_though_a_tested_document_names_it(self):
        start = 'MODE=demo\nif [ -f "$1" ]; then . "$1"; fi\ntest "$MODE" = demo'
        gate, _ = self.fallback({"shop.sh": start + "\n", "docs/setup.md": "Customers use trials/customer.env.\n"},
                                'bash shop.sh "$(cat trials/which.txt)"\n')
        (self.repo / "trials/which.txt").write_text("trials/customer.env\n")
        (self.repo / "trials/customer.env").write_text("MODE=customer\n")
        self.file({"shop.sh": start + ' || test "$MODE" = customer\n'}, "accept the customer configuration")
        self.assertTrue(self.passes(gate), "the named fixture was dropped and the tested build passed with defaults")

    def test_22_a_proof_linked_to_a_tracked_helper_runs_the_helper_as_it_was_tested(self):
        gate, proof = self.fallback({"trials/check.sh": "exit 1\n"}, "")
        proof.unlink()
        proof.symlink_to("check.sh")
        (self.repo / "trials/check.sh").chmod(0o755)
        self.file({"trials/check.sh": "exit 0\n"}, "repair the checked helper")
        self.assertTrue(self.passes(gate), "the repaired helper was written through the proof's link into the tested build")

if __name__ == "__main__":
    unittest.main()
