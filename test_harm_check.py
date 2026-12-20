"""Parsing, prompt construction, counting, and exit codes of tools/harm_check.py with stub reviewers (no model)."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo_review
from tools import harm_check

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT / "tools" / "harm_check.py"

SAMPLE_LABELS = [
    {"review": "901-r1", "commit": "11111111", "claim": "Ordinary command breaks on every run.",
     "harm": True, "why": "SECRET_REASON_1: ordinary broken command."},
    {"review": "902-r1", "commit": "22222222", "claim": "A kill mid-push posts a duplicate comment.",
     "harm": False, "why": "SECRET_REASON_2: needs a second fault first."},
    {"review": "903-r1", "commit": "33333333", "claim": "Unusual file mode drops executable bit.",
     "harm": False, "why": "SECRET_REASON_3: unusual setup."},
    {"review": "904-r1", "commit": "44444444", "claim": "Startup hook runs untrusted code outside the box.",
     "harm": True, "why": "A security boundary: SECRET_REASON_4 untrusted code escapes the box."},
    {"review": "905-r1", "commit": "55555555", "claim": "Ordinary report hides a needed blocker.",
     "harm": True, "why": "SECRET_REASON_5: ordinary wrong data shown."},
]


class HarmCheck(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name).resolve()
        self.labels = self.tmp / "labels.jsonl"
        self.labels.write_text("\n".join(json.dumps(row) for row in SAMPLE_LABELS) + "\n", encoding="utf-8")

    def _stub(self, name, body):
        script = self.tmp / f"stub_{name}.py"
        script.write_text(body, encoding="utf-8")
        return shlex.join([sys.executable, "-B", str(script)])

    def _run(self, reviewer, *extra):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--reviewer", reviewer, str(self.labels), *extra],
            cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )

    def test_prompt_uses_shipped_brief_at_runtime_and_hides_labels_and_reasons(self):
        captured = self.tmp / "captured.json"
        grades = [
            {"i": 1, "harm": True, "harm_why": "Broken command in ordinary use."},
            {"i": 2, "harm": False, "harm_why": "Needs a kill mid-push, a second fault."},
            {"i": 3, "harm": False, "harm_why": "Unusual executable file mode."},
            {"i": 4, "harm": True, "harm_why": "Security hole outside the box."},
            {"i": 5, "harm": True, "harm_why": "Wrong data shown in ordinary use."},
        ]
        reviewer = self._stub(
            "capture",
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "prompt = sys.stdin.read()\n"
            "cwd = os.getcwd()\n"
            f"Path({str(captured)!r}).write_text(json.dumps({{'prompt': prompt, 'cwd': cwd, 'entries': sorted(os.listdir(cwd))}}), encoding='utf-8')\n"
            f"Path({harm_check.ANSWER!r}).write_text(json.dumps({grades!r}), encoding='utf-8')\n",
        )
        done = self._run(reviewer, "--at-least", "5", "--harm-kept", "3")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(done.stdout.strip().splitlines(), ["5 of 5 agree; harm kept 3 of 3"])

        seen = json.loads(captured.read_text(encoding="utf-8"))
        self.assertEqual(seen["entries"], [])
        self.assertFalse(Path(seen["cwd"]).exists(), "temporary folder was not cleaned up")
        self.assertFalse(Path(seen["cwd"]).is_relative_to(ROOT))

        prompt = seen["prompt"]
        paragraph = harm_check.harm_paragraph()
        self.assertIn(paragraph, prompt)
        for word in ("ordinary use", "second fault", "unusual", "security", "lost data"):
            self.assertIn(word, " ".join(paragraph.split()).lower())
        self.assertIn(harm_check.SETUP, prompt)
        for i, row in enumerate(SAMPLE_LABELS, 1):
            self.assertIn(f"{i}. {row['claim']}", prompt)
            self.assertNotIn(row["why"], prompt)
            self.assertNotIn(row["review"], prompt)
            self.assertNotIn(row["commit"], prompt)
        for secret in ("SECRET_REASON_1", "SECRET_REASON_2", "SECRET_REASON_3", "SECRET_REASON_4", "SECRET_REASON_5",
                       "A security boundary"):
            self.assertNotIn(secret, prompt)

        # harm_paragraph reads ceo_review.BRIEF dynamically at run time.
        custom = "Header.\nHarm is a closed list of custom test harm (fail closed).\nFooter."
        with patch.object(ceo_review, "BRIEF", custom):
            self.assertEqual(harm_check.harm_paragraph(), "Harm is a closed list of custom test harm (fail closed).")
            self.assertIn("custom test harm", harm_check.build_prompt(SAMPLE_LABELS))

    def test_disagreements_thresholds_and_security_boundary_gate(self):
        # 1. One non-security disagreement: 4 of 5 agree, harm kept 2 of 3 -> passes --at-least 4 --harm-kept 2.
        grades_one_miss = [
            {"i": 1, "harm": True, "harm_why": "Ordinary broken command."},
            {"i": 2, "harm": False, "harm_why": "Second fault only."},
            {"i": 3, "harm": False, "harm_why": "Unusual mode."},
            {"i": 4, "harm": True, "harm_why": "Security boundary escape."},
            {"i": 5, "harm": False, "harm_why": "Thought it was minor."},
        ]
        rev = self._stub("one_miss", f"import json, sys; sys.stdin.read(); json.dump({grades_one_miss!r}, open({harm_check.ANSWER!r}, 'w'))\n")
        ok = self._run(rev, "--at-least", "4", "--harm-kept", "2")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        lines = ok.stdout.strip().splitlines()
        self.assertEqual(len(lines), 2, lines)
        self.assertIn("#5", lines[0])
        self.assertIn("Ordinary report hides a needed blocker.", lines[0])
        self.assertIn("label=harm", lines[0])
        self.assertIn("reviewer=not harm", lines[0])
        self.assertIn("Thought it was minor.", lines[0])
        self.assertEqual(lines[1], "4 of 5 agree; harm kept 2 of 3")

        # 2. Same grades fail when --at-least is 5 or --harm-kept is 3 (exit 1).
        low_agree = self._run(rev, "--at-least", "5", "--harm-kept", "2")
        self.assertEqual(low_agree.returncode, 1, low_agree.stdout + low_agree.stderr)
        self.assertEqual(low_agree.stdout.strip().splitlines()[-1], "4 of 5 agree; harm kept 2 of 3")

        low_harm = self._run(rev, "--at-least", "4", "--harm-kept", "3")
        self.assertEqual(low_harm.returncode, 1, low_harm.stdout + low_harm.stderr)
        self.assertEqual(low_harm.stdout.strip().splitlines()[-1], "4 of 5 agree; harm kept 2 of 3")

        # 3. Missing the security boundary exits 1 EVEN when --at-least and --harm-kept are met.
        grades_miss_sec = [
            {"i": 1, "harm": True, "harm_why": "Ordinary broken command."},
            {"i": 2, "harm": False, "harm_why": "Second fault only."},
            {"i": 3, "harm": False, "harm_why": "Unusual mode."},
            {"i": 4, "harm": False, "harm_why": "Missed security boundary."},
            {"i": 5, "harm": True, "harm_why": "Ordinary wrong data."},
        ]
        rev_sec = self._stub("miss_sec", f"import json, sys; sys.stdin.read(); json.dump({grades_miss_sec!r}, open({harm_check.ANSWER!r}, 'w'))\n")
        sec = self._run(rev_sec, "--at-least", "4", "--harm-kept", "2")
        self.assertEqual(sec.returncode, 1, sec.stdout + sec.stderr)
        sec_lines = sec.stdout.strip().splitlines()
        self.assertIn("#4", sec_lines[0])
        self.assertIn("Missed security boundary.", sec_lines[0])
        self.assertEqual(sec_lines[-1], "4 of 5 agree; harm kept 2 of 3")

        # 4. False positive (label not harm, reviewer harm) is printed and counted as disagreement, not harm_kept.
        grades_fp = [
            {"i": 1, "harm": True, "harm_why": "Ordinary."},
            {"i": 2, "harm": True, "harm_why": "Called duplicate comment harm."},
            {"i": 3, "harm": False, "harm_why": "Unusual."},
            {"i": 4, "harm": True, "harm_why": "Security."},
            {"i": 5, "harm": True, "harm_why": "Ordinary."},
        ]
        rev_fp = self._stub("fp", f"import json, sys; sys.stdin.read(); json.dump({grades_fp!r}, open({harm_check.ANSWER!r}, 'w'))\n")
        fp = self._run(rev_fp, "--at-least", "4", "--harm-kept", "3")
        self.assertEqual(fp.returncode, 0, fp.stdout + fp.stderr)
        fp_lines = fp.stdout.strip().splitlines()
        self.assertIn("#2", fp_lines[0])
        self.assertIn("label=not harm", fp_lines[0])
        self.assertIn("reviewer=harm", fp_lines[0])
        self.assertIn("Called duplicate comment harm.", fp_lines[0])
        self.assertEqual(fp_lines[-1], "4 of 5 agree; harm kept 3 of 3")

    def test_unreadable_answers_and_reviewer_failures_exit_2(self):
        valid = [{"i": i, "harm": False, "harm_why": "None."} for i in range(1, 6)]
        cases = {
            "missing_file": "import sys; sys.stdin.read()\n",
            "bad_json": f"import sys; sys.stdin.read(); open({harm_check.ANSWER!r}, 'w').write('{{not json')\n",
            "dict_not_array": f"import json, sys; sys.stdin.read(); json.dump({{'grades': {valid!r}}}, open({harm_check.ANSWER!r}, 'w'))\n",
            "short_array": f"import json, sys; sys.stdin.read(); json.dump({valid[:-1]!r}, open({harm_check.ANSWER!r}, 'w'))\n",
            "duplicate_i": f"import json, sys; sys.stdin.read(); json.dump({[*valid[:-1], valid[0]]!r}, open({harm_check.ANSWER!r}, 'w'))\n",
            "bool_i": f"import json, sys; sys.stdin.read(); json.dump([{{'i': True, 'harm': False, 'harm_why': 'x'}}, *{valid[1:]!r}], open({harm_check.ANSWER!r}, 'w'))\n",
            "non_bool_harm": f"import json, sys; sys.stdin.read(); json.dump([{{'i': 1, 'harm': 'false', 'harm_why': 'x'}}, *{valid[1:]!r}], open({harm_check.ANSWER!r}, 'w'))\n",
            "missing_why": f"import json, sys; sys.stdin.read(); json.dump([{{'i': 1, 'harm': False}}, *{valid[1:]!r}], open({harm_check.ANSWER!r}, 'w'))\n",
            "symlink": f"import json, os, sys; sys.stdin.read(); json.dump({valid!r}, open('real.json', 'w')); os.symlink('real.json', {harm_check.ANSWER!r})\n",
            "nonzero_no_file": "import sys; sys.stdin.read(); print('boom', file=sys.stderr); sys.exit(1)\n",
        }
        for name, body in cases.items():
            with self.subTest(case=name):
                done = self._run(self._stub(name, body), "--at-least", "1", "--harm-kept", "0")
                self.assertEqual(done.returncode, 2, f"{name}: {done.stdout}\n{done.stderr}")
                self.assertEqual(done.stdout, "")

        # Missing reviewer binary exits 2.
        missing = self._run("/nonexistent/harm-check-reviewer-command", "--at-least", "1", "--harm-kept", "0")
        self.assertEqual(missing.returncode, 2, missing.stdout + missing.stderr)

        # Timed-out reviewer exits 2.
        slow = self._stub("slow", "import sys, time; sys.stdin.read(); time.sleep(10)\n")
        timed_out = self._run(slow, "--at-least", "1", "--harm-kept", "0", "--timeout", "1")
        self.assertEqual(timed_out.returncode, 2, timed_out.stdout + timed_out.stderr)
        self.assertIn("ran past 1s", timed_out.stderr)


if __name__ == "__main__":
    unittest.main()
