"""Why the door refused: a failed done-when, test or gate rule and its evidence, read from a check's own output (ceo_refusal.py)."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import ceo_door
from ceo_refusal import refusal, tracing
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

    def test_a_done_when_names_its_failing_line_its_step_and_its_last_twenty_lines(self):
        block = "set -e\ntest -f a\n  test -f b  \n"
        out = "".join(f"o{n}\n\n" for n in range(25))
        self.assertEqual(refusal("its done-when block", out, block=block, traced="0 3 hBEc test -f a\0" "0 4 ehBEc test -f b\0"),
                         ("done-when", {"line": 3, "step": "test -f b", "output": [f"o{n}" for n in range(5, 25)]}))
        for traced in ("", "0 1 e x\0", "0 99 e x\0", "x\0", "3\n4\n"):  # bash named none, or none of the block's own
            with self.subTest(traced=traced):
                self.assertEqual(refusal("its done-when block", "", block=block, traced=traced), ("done-when", {"output": []}))


    def test_an_unexpected_success_under_python_3_10_names_its_test(self):
        said = ("FAIL: test_a (test_m.M)\nUNEXPECTED SUCCESS: test_b (test_m.M)\n"
                "gate: 1 test files ran, at most 8 at once; these failed: test_m\n")
        self.assertEqual(refusal("./gate.sh", said), ("gate-test", {"tests": ["test_m.M.test_a", "test_m.M.test_b"]}))


class Traced(unittest.TestCase):
    """A done-when block run by bash as door_check runs it, its ERR trap first: the line and step it failed on."""
    def failed(self, block):
        with tempfile.TemporaryDirectory() as tmp:
            traced = Path(tmp, "door-line")
            ran = subprocess.run(["bash", "-c", tracing(traced) + block], cwd=tmp, capture_output=True, text=True, stdin=subprocess.DEVNULL)
            self.assertNotEqual(ran.returncode, 0, ran)
            evidence = refusal("its done-when block", ran.stdout + ran.stderr, block, traced.read_text() if traced.exists() else "")[1]
            return evidence.get("line"), evidence.get("step")

    def test_a_command_failing_in_a_subshell_names_its_own_line_at_any_depth(self):
        for block in ("set -e\ntrue\n(\n  test -f nothing\n)\n",
                      "set -e\nif true; then\n  ( (\n    test -f nothing\n  ) )\nfi\n",
                      "set -e\ntrue\nx=$(\n  test -f nothing\n)\n",
                      "set -eo pipefail\ntrue\n{\n  test -f nothing\n} | cat\n",
                      "(\n  true\n  test -f nothing\n)\n"):
            with self.subTest(block):
                line, step = self.failed(block)
                self.assertEqual(step, "test -f nothing", line)
                self.assertEqual(block.split("\n")[line - 1].strip(), step)

    def test_an_earlier_subshell_that_survived_its_failure_is_not_the_failing_line(self):
        self.assertEqual(self.failed("(\n  false\n  true\n)\nx=$(false; true)\ntest -f nothing\n"), (6, "test -f nothing"))

    def test_a_fatal_expansion_error_names_the_line_bash_named(self):
        for block, step in (("set -u\ntrue\ntest \"$GONE\" = ready\necho never\n", 'test "$GONE" = ready'),
                            ('true\n: "${GONE:?no mode set}"\necho never\n', ': "${GONE:?no mode set}"'),
                            ('set -u\nf() {\n  echo "${GONE[1]}"\n}\nf\necho never\n', 'echo "${GONE[1]}"'),
                            ('set -eu\n(\n  echo "$GONE"\n)\necho never\n', 'echo "$GONE"'),
                            ("set -u\nfalse\ntrue\nn=$((GONE + 1))\n", "n=$((GONE + 1))")):
            with self.subTest(block):
                line, said = self.failed(block)
                self.assertEqual((said, block.split("\n")[line - 1].strip()), (step, step))

    def test_an_expansion_error_a_later_failure_outlived_is_not_the_failing_line(self):
        block = 'set -eu\nx=$(echo "$GONE") || true\nbash -c \'set -u; echo "$GONE"\' || true\nfalse\n'
        self.assertEqual(self.failed(block), (4, "false"))

    def test_a_pipeline_under_pipefail_names_its_last_failing_stage(self):
        for block, line in (("set -eo pipefail\nprintf 'a|b\\n' |\n  grep -F 'c|d' |\n  sort -u\n", 3),
                            ("set -eo pipefail\n(\n  false | true |\n    cat\n)\n", 3),
                            ("set -eo pipefail\ntrue\ngrep -q x /dev/null \\\n  -F | (\n  cat | true\n) | sort\n", 3),
                            ("set -eo pipefail\nfalse |\n  # a note | not a stage\n  false |\n  sort\n", 4),
                            ("set -e\ntrue | false\n", 2)):
            with self.subTest(block):
                self.assertEqual(self.failed(block)[0], line)

    def test_a_handled_background_job_is_not_the_failing_line(self):
        for block, line in (("set -e\n( false ) &\np=$!\n{ false; } &\nwait $p || :\nwait $! || :\ntest -f nothing\n", 7),
                            ("set -e\n(\n  ( false ) &\n  wait $! || :\n  test -f nothing\n)\n", 5),
                            ("set -e\ncat <(false) >/dev/null\nsleep 0.2\ntest -f nothing\n", 4)):
            with self.subTest(block):
                self.assertEqual(self.failed(block), (line, "test -f nothing"))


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
    def test_a_failed_done_when_records_its_line_step_and_tail_and_its_retry_reads_them(self):
        slug = "101-dw"
        self.gate()
        script = (f"set -e\ntest -f {slug}.txt\ncase \"$PWD\" in */.ceo/door)\n  echo dw-out\n  false\n  ;;\nesac\n")
        self.reviewed(slug, done_when=script)
        self.assertEqual([self.door().returncode for _ in range(2)], [2, 1])  # a retry, then the door's own failed review
        failures = self.read(slug)["door_failures"]
        self.assertEqual([(one["cause"], one["evidence"]) for one in failures],
                         [("done-when", {"line": 5, "step": "false", "output": ["dw-out"]})] * 2)
        self.assertEqual(self.read(slug, "review.json")["verdict"], "fails")
        self.assertIn("done-when: line 5 `false`; its last output: dw-out; on its retry", self.read(slug, "review.json")["door"])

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

    def test_a_failure_in_a_multiline_command_substitution_records_the_command_not_its_closing_line(self):
        slug = "103-comsub"
        self.gate()
        (self.repo / "ready.txt").write_text("verified\n")
        self.commit_all("a marker")
        self.reviewed(slug, done_when=f"set -e\ntest -f {slug}.txt\nmode=$(\n  cat ready.txt\n)\necho \"$mode\"\n")
        (self.repo / "ready.txt").unlink()
        self.commit_all("main removes the marker")
        self.assertEqual(self.door().returncode, 2)
        failure, = self.read(slug)["door_failures"]
        self.assertEqual((failure["cause"], failure["evidence"]["line"], failure["evidence"]["step"]), ("done-when", 4, "cat ready.txt"))

    def test_a_done_when_stopped_by_a_required_setting_records_its_line(self):
        slug = "104-required"
        self.gate()
        (self.repo / "settings.sh").write_text("DOOR_PROOF_MODE=ready\n")
        self.commit_all("settings")
        step = ': "${DOOR_PROOF_MODE:?the proof mode is not set}"'
        self.reviewed(slug, done_when=f"set -e\ntest -f {slug}.txt\n. ./settings.sh\n{step}\n")
        (self.repo / "settings.sh").write_text("unset DOOR_PROOF_MODE\n")
        self.commit_all("main removes the setting")
        self.assertEqual(self.door().returncode, 2)
        failure, = self.read(slug)["door_failures"]
        self.assertEqual((failure["cause"], failure["evidence"]["line"], failure["evidence"]["step"]), ("done-when", 4, step))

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

    def failed_done_when(self, slug, files, script, change):
        """The evidence of a done-when, script, that passes with files and fails once main changes them as change says."""
        self.gate()
        for name, text in files.items(): (self.repo / name).write_text(text)
        self.commit_all("the proof's files")
        self.reviewed(slug, done_when=script)
        for name, text in change.items():
            if text is None: (self.repo / name).unlink()
            else: (self.repo / name).write_text(text)
        self.commit_all("main changes them")
        self.assertEqual(self.door().returncode, 2)
        failure, = self.read(slug)["door_failures"]
        self.assertEqual(failure["cause"], "done-when", failure)
        return failure["evidence"]

    def test_two_handled_background_probes_leave_the_failing_line_its_own(self):
        slug = "106-probes"
        script = (f"set -eu\ntest -f {slug}.txt\n( test -f optional-a.sh ) &\nfirst=$!\n{{ test -f optional-b.sh; }} &\n"
                  'wait "$first" || echo "no a"\nwait $! || echo "no b"\ntest -f required.txt\n')
        evidence = self.failed_done_when(slug, {"required.txt": "ready\n"}, script, {"required.txt": None})
        self.assertEqual((evidence.get("line"), evidence.get("step")), (8, "test -f required.txt"), evidence)

    def test_a_failing_middle_stage_of_a_pipeline_is_its_failing_line(self):
        slug = "107-stages"
        script = f"set -euo pipefail\ntest -f {slug}.txt\ncat status.txt |\n  grep -E 'ready|done' |\n  sort -u\n"
        evidence = self.failed_done_when(slug, {"status.txt": "ready\n"}, script, {"status.txt": "paused\n"})
        self.assertEqual((evidence.get("line"), evidence.get("step")), (4, "grep -E 'ready|done' |"), evidence)

    def test_a_required_setting_after_a_progress_message_records_its_line(self):
        slug = "108-progress"
        step = "mode=${DOOR_PROOF_MODE:?the proof mode is not set}"
        script = f"set -e\ntest -f {slug}.txt\n. ./settings.sh\necho -n 'Reading the proof mode: '\n{step}\n"
        evidence = self.failed_done_when(slug, {"settings.sh": "DOOR_PROOF_MODE=ready\n"}, script, {"settings.sh": "unset DOOR_PROOF_MODE\n"})
        self.assertEqual((evidence.get("line"), evidence.get("step")), (5, step), evidence)
        self.assertTrue(evidence["output"][-1].startswith("Reading the proof mode: bash: line 6:"), evidence)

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
