"""Each rider's done-when at the door receives CEO_ORDER_BASE, the ancestor commit whose diff to HEAD is its own files."""
import hashlib
import json
import os
import shlex
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_workspace
import test_door
import test_door_train

EXTRA_MODES = '''
elif mode == "extra":  # its own file plus an unallowed extra.txt
    name = os.path.basename(os.getcwd()) + ".txt"
    open(name, "w").write(name + "\\n")
    open("extra.txt", "w").write("extra\\n")
    subprocess.run(["git", "add", name, "extra.txt"], check=True)
    subprocess.run(["git", "commit", "-qm", "extra"], check=True)
elif mode.startswith("line-"):  # line-<n>-<text>: replace 1-based line n of shared.txt with text
    _, lineno, text = mode.split("-", 2)
    lines = open("shared.txt").read().splitlines(keepends=True)
    lines[int(lineno) - 1] = text + "\\n"
    open("shared.txt", "w").writelines(lines)
    subprocess.run(["git", "add", "shared.txt"], check=True)
    subprocess.run(["git", "commit", "-qm", mode], check=True)
'''

PROBE = r'''
import json, os, subprocess, sys
from pathlib import Path

slug, out_path = sys.argv[1], sys.argv[2]
want = sys.argv[3:]
if not all(Path(p).is_file() for p in want):
    sys.exit(1)
def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout
base = os.environ.get("CEO_ORDER_BASE") or git("rev-parse", "origin/main").strip()
anc = subprocess.run(["git", "merge-base", "--is-ancestor", base, "HEAD"]).returncode
two = git("diff", "--name-only", "--no-renames", base, "HEAD", "--", ".", ":(exclude)orders/**").splitlines()
three = git("diff", "--name-only", "--no-renames", f"{base}...HEAD", "--", ".", ":(exclude)orders/**").splitlines()
status = git("status", "--porcelain").strip()
row = dict(slug=slug, env=os.environ.get("CEO_ORDER_BASE"), main=git("rev-parse", "origin/main").strip(),
           head=git("rev-parse", "HEAD").strip(), anc=anc, two=two, three=three, status=status,
           tree=sorted(p.name for p in Path(".").glob("9*.txt")),
           patch=git("diff", base, "HEAD", "--", ".", ":(exclude)orders/**"))
with open(out_path, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(row) + "\n")
if anc != 0 or two != want or three != want or status:
    print(f"{slug}: unexpected scope anc={anc} two={two} three={three} status={status!r}")
    sys.exit(1)
'''


class RiderBase(test_door_train.Train):
    def setUp(self):
        super().setUp()
        self.stub.write_text(test_door.STUB + test_door_train.MODES + EXTRA_MODES)
        self.probe = self.tmp / "probe.py"
        self.probe.write_text(PROBE, encoding="utf-8")
        self.rows = self.tmp / "rows.jsonl"

    def check(self, slug, *want):
        return shlex.join([sys.executable, "-I", "-B", str(self.probe), slug, str(self.rows), *(want or (f"{slug}.txt",))])

    def observed(self):
        return [json.loads(line) for line in self.rows.read_text().splitlines()] if self.rows.exists() else []

    def test_every_rider_in_a_three_piece_train_measures_only_its_own_files_in_one_gate(self):
        names = ["981-a", "982-b", "983-c"]
        gate_saw = self.tmp / "gate-env"
        self.approve([], gate=f'printf "%s\\n" "${{CEO_ORDER_BASE-UNSET}}" > {shlex.quote(str(gate_saw))}')
        for name in names:
            self.approved(name, done_when=self.check(name))
        self.rows.write_text("")
        door = self.door(env={**self.env, "CEO_ORDER_BASE": "0" * 40})
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.checked(), [set(names)])
        self.assertEqual(self.states(), dict.fromkeys(names, "MERGED"))
        self.assertEqual(gate_saw.read_text().strip(), "UNSET")
        rows = self.observed()
        self.assertEqual([r["slug"] for r in rows], names)
        for row, name in zip(rows, names):
            self.assertEqual(row["anc"], 0, row)
            self.assertNotEqual(row["env"], "0" * 40, row)
            self.assertNotEqual(row["env"], row["main"], row)
            self.assertEqual(row["two"], [f"{name}.txt"], row)
            self.assertEqual(row["three"], [f"{name}.txt"], row)
            self.assertEqual(row["status"], "", row)
            self.assertEqual(row["tree"], [f"{n}.txt" for n in names], row)

    def test_both_riders_measure_only_their_own_files_when_main_moved_since_they_branched(self):
        names = ["981-a", "982-b"]
        self.approve([])
        for name in names:
            self.approved(name, done_when=self.check(name))
        (self.repo / "unrelated.txt").write_text("main moved\n")
        self.commit_all("advance main")
        self.rows.write_text("")
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.checked(), [set(names)])
        self.assertEqual(self.states(), dict.fromkeys(names, "MERGED"))
        rows = self.observed()
        self.assertEqual([r["slug"] for r in rows], names)
        for row, name in zip(rows, names):
            self.assertEqual((row["anc"], row["two"], row["three"], row["status"]),
                             (0, [f"{name}.txt"], [f"{name}.txt"], ""), row)
            self.assertNotEqual(row["env"], row["main"], row)
        self.assertTrue(self.on_origin("refs/heads/main:unrelated.txt"))

    def test_a_rider_that_edits_an_extra_file_still_fails_its_scope_check_and_the_sound_rider_lands(self):
        self.approve([])
        self.approved("981-a", done_when=self.check("981-a"))
        bad_check = f'test -f 982-bad.txt && {{ test -z "${{CEO_ORDER_BASE:-}}" || {self.check("982-bad")}; }}'
        self.approved("982-bad", worker="extra", done_when=bad_check)
        self.rows.write_text("")
        said = self.doors(lambda: False, 1)
        self.assertEqual(self.states(), {"981-a": "MERGED", "982-bad": "OPEN"}, said)
        self.assertEqual(self.failures("982-bad"), ["its done-when block"], said)
        self.assertFalse(self.on_origin("refs/heads/main:982-bad.txt"))
        self.assertFalse(self.on_origin("refs/heads/main:extra.txt"))

    def test_dependent_riding_behind_its_parent_and_parent_both_measure_only_their_own_files(self):
        self.approve([])
        self.approved("981-a", done_when=self.check("981-a"))
        head = self.read("981-a")["head"]
        ceo.note(self.repo, "981-a", ceo_merge={"decision": hashlib.sha256(b"981-a").hexdigest(),
                                                "head": head, "time": ceo.now()})
        ps = self.tmp / "agent" / "ps"
        ps.write_text("#!/bin/sh\nexit 0\n")
        ps.chmod(0o755)
        dep_check = f'test -f 982-b.txt && {{ test -z "${{CEO_ORDER_BASE:-}}" || {self.check("982-b")}; }}'
        self.commit_order("982-b.md", test_door.order_text(dep_check))
        run = self.ceo("run", "orders/982-b.md", "--carries", "981-a", "--worker", self.model("own"))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.ceo("review", "orders/982-b.md", "--reviewer", self.model("clean"))
        self.assertEqual(self.read("982-b", "review.json").get("verdict"), "survives")
        self.rows.write_text("")
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.checked(), [{"981-a", "982-b"}])
        self.assertEqual(self.states(), {"981-a": "MERGED", "982-b": "MERGED"})
        rows = self.observed()
        self.assertEqual([(r["slug"], r["anc"], r["two"], r["three"]) for r in rows],
                         [("981-a", 0, ["981-a.txt"], ["981-a.txt"]),
                          ("982-b", 0, ["982-b.txt"], ["982-b.txt"])])

    def test_riders_editing_different_lines_of_the_same_file_each_see_only_their_own_change(self):
        (self.repo / "shared.txt").write_text("".join(f"line {i}\n" for i in range(1, 21)))
        self.commit_all("shared")
        self.approve([])
        first_check = f'grep -qx first shared.txt && {{ test -z "${{CEO_ORDER_BASE:-}}" || {self.check("981-a", "shared.txt")}; }}'
        second_check = f'grep -qx second shared.txt && {{ test -z "${{CEO_ORDER_BASE:-}}" || {self.check("982-b", "shared.txt")}; }}'
        self.approved("981-a", worker="line-1-first", done_when=first_check)
        self.approved("982-b", worker="line-20-second", done_when=second_check)
        self.rows.write_text("")
        door = self.door()
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.states(), {"981-a": "MERGED", "982-b": "MERGED"})
        gates = self.marks.read_text().splitlines()
        self.assertEqual(len(gates), 1)
        rows = self.observed()
        self.assertEqual([r["slug"] for r in rows], ["981-a", "982-b"])
        self.assertEqual([r["head"] for r in rows], [gates[0], gates[0]])
        self.assertIn("+first\n", rows[0]["patch"])
        self.assertNotIn("+second\n", rows[0]["patch"])
        self.assertIn("+second\n", rows[1]["patch"])
        self.assertNotIn("+first\n", rows[1]["patch"])

    def test_solo_door_sets_ceo_order_base_to_main_and_other_environments_strip_outer_value(self):
        gate_saw = self.tmp / "gate-env"
        self.approve([], gate=f'printf "%s\\n" "${{CEO_ORDER_BASE-UNSET}}" > {shlex.quote(str(gate_saw))}')
        self.approved("981-a", done_when=self.check("981-a"))
        self.rows.write_text("")
        door = self.door(env={**self.env, "CEO_ORDER_BASE": "0" * 40})
        self.assertEqual(door.returncode, 0, door.stdout + door.stderr)
        self.assertEqual(self.states(), {"981-a": "MERGED"})
        self.assertEqual(gate_saw.read_text().strip(), "UNSET")
        row, = self.observed()
        self.assertEqual((row["env"], row["anc"], row["two"], row["three"]),
                         (row["main"], 0, ["981-a.txt"], ["981-a.txt"]))
        (self.repo / "ceo.toml").write_text('keep_env = "CEO_ORDER_BASE ORDINARY"\n', encoding="utf-8")
        with patch.dict(os.environ, {"CEO_ORDER_BASE": "outer-commit", "ORDINARY": "kept"}):
            self.assertNotIn("CEO_ORDER_BASE", ceo_workspace.dry_environment(self.repo))
            self.assertNotIn("CEO_ORDER_BASE", ceo_workspace.check_environment())
            self.assertNotIn("CEO_ORDER_BASE", ceo_workspace.clean(self.repo, "claude")[1])
        self.assertEqual(ceo_workspace.check_environment({"CEO_ORDER_BASE": "x", "ORDINARY": "kept"}),
                         {"ORDINARY": "kept"})


if __name__ == "__main__":
    unittest.main()
