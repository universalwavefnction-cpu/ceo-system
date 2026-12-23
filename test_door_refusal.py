"""Why the door refused: a failed done-when, test or gate rule and its evidence, read from a check's own output (ceo_refusal.py)."""
import shutil
import unittest

import ceo_door
from ceo_refusal import refusal
from test_ceo import order_text
from test_door import DoorCase, KERNEL

FAILED = """\
passing-file chatter: ERROR: test_fetch (test_calm.Calm.test_fetch)
.
----------------------------------------------------------------------
Ran 1 test in 0.001s

OK
======================================================================
FAIL: test_ok (test_flag.Flag.test_ok)
----------------------------------------------------------------------
AssertionError: False is not true
======================================================================
ERROR: setUpClass (test_other.Other)
----------------------------------------------------------------------
Ran 3 tests in 0.1s

FAILED (failures=1, errors=1)
gate: test_quiet failed beside the others and passed alone; its first run said:
    FAIL: test_x (test_quiet.Q.test_x)
gate: 4 test files ran, at most 8 at once; these failed: test_flag test_other test_killed
"""


class Causes(unittest.TestCase):
    def test_a_gate_with_failed_tests_names_each_id_of_a_failed_file_alone(self):
        self.assertEqual(refusal("./gate.sh", FAILED.replace("passing-file chatter: ", "")),
                         ("gate-test", {"tests": ["test_flag.Flag.test_ok", "test_other.Other.setUpClass", "test_killed"]}))

    def test_python_3_10_headers_name_the_class_alone(self):
        said = "FAIL: test_ok (test_flag.Flag)\ngate: 1 test files ran, at most 8 at once; these failed: test_flag\n"
        self.assertEqual(refusal("./gate.sh", said), ("gate-test", {"tests": ["test_flag.Flag.test_ok"]}))

    def test_a_gate_rule_keeps_the_gates_own_sentences_not_its_report(self):
        said = ("gate: big.py is 32500 bytes (~8125 tokens), over its cap of 32000 bytes: split it by concern\r\n"
                "gate: this tree passed in full at the door already (k): not run again\n"
                "gate: .ceo/gate-green could not be written: nothing is recorded\n"
                "gate: the kernel is 6581 lines, over its cap of 6,560\n")
        cause, evidence = refusal("./gate.sh", said)
        self.assertEqual(cause, "gate-rule")
        self.assertEqual(evidence["rule"].split("\n"), [said.split("\r\n")[0], said.splitlines()[-1]])

    def test_a_gate_naming_neither_keeps_its_tail(self):
        said = "".join(f"npm-{n}\n" for n in range(30))
        self.assertEqual(refusal("./gate.sh", said), ("gate-test", {"tests": [], "output": [f"npm-{n}" for n in range(10, 30)]}))
        self.assertEqual(refusal("./gate.sh", ""), ("gate-test", {"tests": [], "output": []}))

    def test_a_done_when_keeps_its_last_twenty_lines(self):
        out = "".join(f"o{n}\n\n" for n in range(25))
        self.assertEqual(refusal("its done-when block", out), ("done-when", {"output": [f"o{n}" for n in range(5, 25)]}))
        self.assertEqual(refusal("its done-when block", ""), ("done-when", {"output": []}))

    def test_an_unexpected_success_under_python_3_10_names_its_test(self):
        said = ("FAIL: test_a (test_m.M)\nUNEXPECTED SUCCESS: test_b (test_m.M)\n"
                "gate: 1 test files ran, at most 8 at once; these failed: test_m\n")
        self.assertEqual(refusal("./gate.sh", said), ("gate-test", {"tests": ["test_m.M.test_a", "test_m.M.test_b"]}))


class Said(unittest.TestCase):
    def failure(self, cause, evidence):
        return {"what": "./gate.sh", "exit": 1, "joined": "abc", "cause": cause, "evidence": evidence}

    def test_each_cause_reads_in_one_line(self):
        for cause, evidence, line in (
            ("gate-test", {"tests": ["t.A.b", "t.A.c"]}, "gate-test: t.A.b t.A.c"),
            ("gate-test", {"tests": [], "output": []}, "gate-test: (no output)"),
            ("gate-rule", {"rule": "gate: one\ngate: two"}, "gate-rule: gate: one | gate: two"),
            ("done-when", {"line": 2, "step": "false", "output": ["x", "y"]}, "done-when: line 2 `false`; its last output: x | y"),
            ("done-when", {"output": []}, "done-when: no failing line named; its last output: (none)"),
        ):
            with self.subTest(cause):
                self.assertEqual(ceo_door.door_failure(self.failure(cause, evidence)), f"./gate.sh exited 1 on the joined commit abc: {line}")

    def test_long_output_reads_by_its_end(self):
        text = ceo_door.door_failure(self.failure("gate-test", {"tests": [], "output": ["a" * 5000, "the end"]}))
        self.assertTrue(text.endswith("the end") and len(text) < 3100, len(text))

    def test_a_record_without_a_cause_reads_as_before(self):
        self.assertEqual(ceo_door.door_failure({"what": "./gate.sh", "exit": 7, "joined": "abc"}), "./gate.sh exited 7 on the joined commit abc")
        self.assertEqual(ceo_door.door_failure({"what": "./gate.sh", "exit": None, "joined": "abc", "limit_seconds": 9}),
                         "./gate.sh ran past the 9s wall clock on the joined commit abc")


class Door(DoorCase):
    """The door itself: real Git, gate and unittest in a scratch project; only the models and GitHub are stand-ins."""
    def test_a_failed_done_when_records_its_tail_and_its_retry_reads_it(self):
        slug = "101-dw"
        self.gate()
        script = (f"set -e\ntest -f {slug}.txt\ncase \"$PWD\" in */.ceo/door)\n  echo dw-out\n  false\n  ;;\nesac\n")
        self.reviewed(slug, done_when=script)
        self.assertEqual([self.door().returncode for _ in range(2)], [2, 1])  # a retry, then the door's own failed review
        failures = self.read(slug)["door_failures"]
        self.assertEqual([(one["cause"], one["evidence"]) for one in failures],
                         [("done-when", {"output": ["dw-out"]})] * 2)
        self.assertEqual(self.read(slug, "review.json")["verdict"], "fails")
        self.assertIn("done-when: no failing line named; its last output: dw-out; on its retry", self.read(slug, "review.json")["door"])

    def test_a_passing_files_line_that_reads_as_a_failed_report_names_no_test(self):
        slug = "102-chatty-pass"
        shutil.copy(KERNEL / "gate.sh", self.repo)
        (self.repo / "test_chatty.py").write_text(
            "import unittest\nclass Chatty(unittest.TestCase):\n    def test_logs(self):\n"
            "        print('ERROR: test_fetch (test_chatty.Chatty.test_fetch)')\n")
        (self.repo / "test_state.py").write_text(
            "import unittest\nfrom pathlib import Path\nclass State(unittest.TestCase):\n    def test_state_is_unchanged(self):\n"
            f"        self.assertFalse(Path('{slug}.txt').exists())\n")
        self.commit_all("a chatty passing test and a state test")
        self.commit_order(f"{slug}.md", order_text(f"test -f {slug}.txt"))
        self.assertEqual(self.ceo("run", f"orders/{slug}.md", "--worker", self.model("own")).returncode, 0)
        self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean"))
        self.door()
        failure, = self.read(slug)["door_failures"]
        self.assertEqual((failure["cause"], failure["evidence"]), ("gate-test", {"tests": ["test_state.State.test_state_is_unchanged"]}))

    def test_each_test_whose_result_fails_the_gate_keeps_its_whole_id(self):
        slug = "105-mixed"
        shutil.copy(KERNEL / "gate.sh", self.repo)
        (self.repo / "test_mixed.py").write_text(
            "import unittest\nfrom pathlib import Path\nclass Mixed(unittest.TestCase):\n"
            "    @unittest.expectedFailure\n    def test_known(self):\n"
            f"        self.assertTrue(Path('{slug}.txt').exists())\n"
            f"    def test_state(self):\n        self.assertFalse(Path('{slug}.txt').exists())\n"
            "    def test_fine(self):\n        pass\n")
        self.commit_all("a known failure and a state test")
        self.reviewed(slug)
        self.assertEqual(self.door().returncode, 2)
        failure, = self.read(slug)["door_failures"]
        self.assertEqual((failure["cause"], sorted(failure["evidence"]["tests"])),
                         ("gate-test", ["test_mixed.Mixed.test_known", "test_mixed.Mixed.test_state"]))

    def test_imported_tests_keep_their_ids_beside_other_failing_and_passing_files(self):
        slug = "109-imported"
        shutil.copy(KERNEL / "gate.sh", self.repo)
        (self.repo / "shared").mkdir()
        (self.repo / "shared" / "__init__.py").write_text("")
        (self.repo / "shared" / "checks.py").write_text(
            "import unittest\nfrom pathlib import Path\nclass Shared(unittest.TestCase):\n"
            f"    def test_untouched(self):\n        self.assertFalse(Path('{slug}.txt').exists())\n")
        (self.repo / "test_imports.py").write_text("from shared.checks import Shared\n")
        (self.repo / "test_state.py").write_text(
            "import unittest\nfrom pathlib import Path\nclass State(unittest.TestCase):\n"
            f"    def test_state(self):\n        self.assertFalse(Path('{slug}.txt').exists())\n")
        (self.repo / "test_fine.py").write_text("import unittest\nclass Fine(unittest.TestCase):\n    def test_fine(self):\n        pass\n")
        self.commit_all("an imported test, a state test and a passing one")
        self.reviewed(slug)
        self.assertEqual(self.door().returncode, 2)
        failure, = self.read(slug)["door_failures"]
        self.assertEqual((failure["cause"], sorted(failure["evidence"]["tests"])),
                         ("gate-test", ["shared.checks.Shared.test_untouched", "test_state.State.test_state"]))


if __name__ == "__main__":
    unittest.main()
