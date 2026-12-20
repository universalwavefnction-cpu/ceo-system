"""A trial whose session ran no command, or had one refused for approval, tested nothing: the kernel's fault, reported once,
filing nothing; it runs again on the same main only once its command changed, and an older kernel's verdict from a trial
that ran nothing is set aside there once, its words kept beside the new verdict's."""
import json
import unittest

import ceo_trial
from test_trial import TrialCase, order

STUB = r'''import json, subprocess, sys
from pathlib import Path
mode, mark = sys.argv[1], Path(sys.argv[2])
probe = [line[7:] for line in sys.stdin.read().splitlines() if line.startswith("Probe: ")]
if not mode.startswith("silent"):
    subprocess.run(["bash", "-c", probe[0]], check=True)
with mark.open("a", encoding="utf-8") as out:
    out.write(json.dumps(mode) + "\n")
held = {"runs": False, "saw": "Every command was refused.", "broken": ["Not a product fault: nothing could run"]}
good = {"runs": True, "how_to_open": "open ./shop", "saw": "Cart paid cleanly.", "broken": []}
if mode == "denied":
    print(json.dumps({"type": "result", "result": json.dumps(held), "permission_denials": [{"tool_name": "Bash"}]}))
else:
    print(json.dumps({"silent_pass": good, "pass": good, "product": {**held, "saw": "Blank screen.", "broken": ["empty root"]},
                      "refused": {**held, "refused": ["python3 -m shop"]}}.get(mode, held)))
'''


class TrialFaults(TrialCase):
    def scene(self, mode):
        self.trial_stub.write_text(STUB)
        self.set_trial_cmd(mode)
        config = self.repo / "ceo.toml"
        config.write_text('ceo = ""\n' + config.read_text())
        self.shop()

    def trial(self):
        self.assertEqual(self.ceo("trial", "intents/shop.md").returncode, 0)
        return self.wait_verdict("shop")

    def kernel_rows(self):
        path = self.repo / ".ceo" / "events.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [r for r in rows if r.get("event") == "kernel" and "intents/shop.md" in r["sentence"]]

    def orders(self):
        return self.git("ls-tree", "--name-only", "main", "orders/").splitlines()

    def test_a_session_that_ran_nothing_or_had_a_command_refused_files_nothing_and_is_said_once(self):
        for mode, fault in (("silent_fail", "ran no command"), ("silent_pass", "ran no command"),
                            ("refused", "refused for approval"), ("denied", "refused for approval")):
            with self.subTest(mode=mode):
                self.setUp()
                self.scene(mode)
                verdict = self.trial()
                self.assertEqual((verdict["valid"], verdict["fix_order"]), (False, ""), verdict)
                self.assertIn(fault, verdict["kernel_fault"])
                self.assertIn(fault, verdict["error"])
                self.assertEqual(verdict["command"], ceo_trial.command(self.repo))
                self.assertEqual(self.orders(), ["orders/001-cart.md"])
                self.assertEqual([r["sentence"] for r in self.kernel_rows()],
                                 [f"The trial of intents/shop.md tested nothing, the kernel's fault: {verdict['kernel_fault']}."])

    def test_a_kernel_fault_runs_again_on_its_main_only_once_the_command_changed_and_keeps_both_verdicts(self):
        self.scene("silent_fail")
        first = self.trial()
        self.trial()
        self.assertEqual(len(self.trials()), 1, "an unchanged command ran again on the same main")
        config = self.repo / "ceo.toml"
        config.write_text(config.read_text().replace(" silent_fail ", " pass "))
        second = self.trial()
        self.assertEqual((second["main"], second["valid"], second["runs"]), (first["main"], True, True), second)
        self.assertEqual(len(self.kernel_rows()), 1)
        kept = self.repo / ".ceo" / "trials" / "shop.verdicts"
        self.assertIn("Cart paid cleanly.", (kept / f"{first['main']}.txt").read_text())
        self.assertIn("ran no command", (kept / f"{first['main']}.2.txt").read_text())

    def test_a_product_failure_seen_by_a_session_that_ran_the_probe_files_one_repair(self):
        self.scene("product")
        verdict = self.trial()
        self.assertEqual((verdict["valid"], verdict["runs"]), (True, False), verdict)
        self.assertNotIn("kernel_fault", verdict)
        self.assertEqual(self.orders(), ["orders/001-cart.md", verdict["fix_order"]])
        self.assertEqual(self.kernel_rows(), [])

    def test_an_older_kernels_verdict_is_set_aside_on_its_main_only_when_invalid_or_its_repair_is_cut(self):
        fix = "orders/002-shop-trial-fix.md"
        for case, cut, fields, ran in (("invalid", False, {"valid": False}, 1), ("cut", True, {"fix_order": fix}, 1),
                                       ("open", False, {"fix_order": fix}, 0), ("carries command", True, {"fix_order": fix, "command": None}, 0)):
            with self.subTest(case=case):
                self.setUp()
                self.scene("pass")
                self.file({fix: order("Fix", "intents/shop.md on top"), **({fix[:-3] + ".cut": "cut\n"} if cut else {})})
                main = self.git("rev-parse", "main")
                if "command" in fields:
                    fields["command"] = ceo_trial.command(self.repo)
                record = {"intent": "intents/shop.md", "main": main, "runs": False, "valid": True, "saw": "Old words.",
                          "broken": ["old"], "error": "", "fix_order": "", **fields}
                (self.repo / ".ceo" / "trials").mkdir(parents=True, exist_ok=True)
                (self.repo / ".ceo" / "trials" / "shop.json").write_text(json.dumps(record))
                self.trial()
                self.trial()
                self.assertEqual(len(self.trials()), ran, case)
                if ran:
                    self.assertIn("Old words.", (self.repo / ".ceo" / "trials" / "shop.verdicts" / f"{main}.2.txt").read_text())


if __name__ == "__main__":
    unittest.main()
