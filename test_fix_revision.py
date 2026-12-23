"""A failed review at round_cap gets its one revision from the kernel, cutting the last round and updating plans,
with no decider and no drafter; a family already revised keeps the CEO's path."""
import json, subprocess, sys, time, unittest
from datetime import datetime, timezone
import ceo, ceo_decisions, test_fix
class AtTheCap(test_fix.FixCase):
    order, commit, records, filed, stalls = test_fix.Cases.order, test_fix.Cases.commit, test_fix.Cases.records, test_fix.Cases.filed, test_fix.Cases.stalls
    def plan(self, name, text): (self.repo / "plans").mkdir(exist_ok=True); (self.repo / "plans" / name).write_text(text)
    def family(self, revised=False, worker="\n## Worker\nneon-high\n", cap=3, plan=True):
        if cap != 3: (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text() + f"round_cap = {cap}\n")
        self.order("003-three", "Three", head="\nRevises: orders/001-one-round-3.md\n" if revised else "", worker=worker)
        for n in range(2, cap + 1): self.order(f"003-round-{n}", f"Three: round {n}, its review's findings fixed", head=f"\nORDER: 003\nROUND: {n}\nREPLACES: orders/{'003-three' if n == 2 else f'003-round-{n - 1}'}.md\n", worker=worker)
        self.order("004-four", "Four")
        if plan: self.plan("p.md", "# P\n\n- orders/003-three.md — three\n- orders/004-four.md after 003 — four\n")
        return self.commit(), "003-three" if cap == 1 else f"003-round-{cap}"
    def test_at_the_cap_a_failed_review_cuts_the_last_round_files_its_revision_and_updates_plans(self):
        _, slug = self.family()
        self.plan("other.md", "# Other\n\n- orders/009-nine.md after 003 — after 003 stays prose\n"); self.plan("odd.md", "- orders/008-odd.md after 003\n")
        self.order("005-draft", "Draft", folder="drafts/orders"); self.order("1000-latest", "Latest"); head = self.commit()
        self.records(slug, head, review={"findings": [
            {"claim": "No file named a.", "command": "test -f a", "rule": "Every output file must exist.", "exit": 1, "counts": True},
            {"claim": "Fine.", "command": "ls >/dev/null", "exit": 0, "counts": False},
            {"claim": "No file\n  named b.", "command": "test -f b", "exit": 1, "counts": True}]})
        new = "orders/1001-three-revised.md"  # above every number, four digits too (bug 260)
        self.assertEqual(self.filed(head), [f"orders/{slug}.cut", new, "plans/other.md", "plans/p.md"])
        self.assertEqual(self.git("show", f"main:orders/{slug}.cut"), f"cut after round 3 failed its review, and the kernel filed its one revision `{new}`.")
        text = self.git("show", f"main:{new}") + "\n"; title, block, worker = ceo.parse_order(text); top = text.split("\n## ", 1)[0]
        self.assertEqual((title, worker), ("Three, revised: its last review's findings fixed", "neon-high"))
        for line in ("ORDER: 1001", "ROUND: 1", f"Revises: orders/{slug}.md"): self.assertIn(f"\n{line}\n", top + "\n")
        self.assertNotIn("REPLACES:", top); self.assertIn("`orders/003-three.md`", text)
        self.assertIn("- No file named a.: `test -f a`\n  The rule it breaks:\n  Every output file must exist.\n- No file named b.: `test -f b`\n", text)
        self.assertIn(f"1. Run `git merge --no-edit {head}`.", text); self.assertNotIn("Fine.", text); self.assertNotRegex(text, r"<[a-z]+>")
        self.assertTrue(block.startswith(f"git merge-base --is-ancestor {head} HEAD") and block.rstrip().endswith("test -f built"), block)
        for i, n in ((1, "a"), (2, "b")): self.assertIn(f"bash -c 'test -f {n}' || {{ echo \"finding {i} of the review still holds\"; exit 1; }}", block)
        self.assertEqual(self.git("show", "main:plans/p.md"), f"# P\n\n- {new} — three\n- orders/004-four.md after 1001 — four")
        self.assertEqual(self.git("show", "main:plans/other.md"), "# Other\n\n- orders/009-nine.md after 1001 — after 003 stays prose")
        self.assertEqual(self.git("rev-list", "--count", f"{head}..main"), "1")
        self.assertNotIn("ROUND: 4", "".join(self.git("show", f"main:{p}") for p in self.git("ls-tree", "-r", "--name-only", "main", "orders").split()))
        ceo.fix_moves(self.repo); self.assertEqual(self.git("rev-list", "--count", f"{head}..main"), "1")
    def test_family_with_a_join_round_keeps_the_first_order_and_omits_worker_when_absent(self):
        self.order("003-three", "Three")
        for n, slug, rep in ((1, "003-join-abcdef0", "003-three"), (2, "003-round-2", "003-join-abcdef0"), (3, "003-round-3", "003-round-2")): self.order(slug, f"Three: round {n}", head=f"\nORDER: 003\nROUND: {n}\nREPLACES: orders/{rep}.md\n")
        head = self.commit(); self.records("003-round-3", head); new = "orders/004-three-revised.md"
        self.assertEqual(self.filed(head), ["orders/003-round-3.cut", new]); text = self.git("show", f"main:{new}") + "\n"
        self.assertEqual(ceo.parse_order(text)[::2], ("Three, revised: its last review's findings fixed", ""))
        self.assertNotIn("## Worker", text); self.assertIn("`orders/003-three.md`", text)
    def test_one_revision_only_and_already_filed_revision_or_cut_file_nothing(self):
        self.order("003-three", "Three"); self.order("003-round-2", "Three: round 2", head="\nORDER: 003\nROUND: 2\nREPLACES: orders/003-three.md\nRevises: orders/001-one.md\n")
        self.order("003-round-3", "Three: round 3", head="\nORDER: 003\nROUND: 3\nREPLACES: orders/003-round-2.md\n")
        head = self.commit(); self.records("003-round-3", head); self.assertEqual((self.filed(head), self.stalls("003-round-3")), ([], ["003-round-3"]))
        self.project("second-gen", "round_cap = 1\n"); head, slug = self.family(cap=1, plan=False); self.records(slug, head)
        self.assertEqual(self.filed(head), [f"orders/{slug}.cut", "orders/005-three-revised.md"])
        rev = self.git("rev-parse", "main"); self.records("005-three-revised", rev); self.assertEqual((self.filed(rev), self.stalls("005-three-revised")), ([], ["005-three-revised"]))
        for tag, extra in (("already-revised", lambda: self.order("004-three-revised", "Three", head="\nORDER: 004\nROUND: 1\nRevises: orders/003-three.md\n")), ("already-cut", lambda: (self.repo / "orders/003-three.cut").write_text(""))):
            self.project(tag, "round_cap = 1\n"); self.order("003-three", "Three"); extra(); head = self.commit(); self.records("003-three", head); self.assertEqual(self.filed(head), [])
    def test_non_owned_failures_at_the_cap_and_broken_family_plan_keep_the_ceos_path(self):
        cases = {"door": ({}, {"door": "gate failed\n"}), "no-counts": ({}, {"findings": [{"claim": "Fine.", "command": "true", "exit": 0, "counts": False}]}),
                 "blocked": ({}, {"verdict": "blocked"}), "wrong": ({"state": "failed", "reason": "its order is written wrong: impossible"}, {}), "broken-plan": ({}, {})}
        for name, (result, review) in cases.items():
            with self.subTest(name):
                self.project(name, "round_cap = 1\n"); self.order("003-three", "Three")
                if name == "broken-plan": self.plan("bad.md", "- orders/003-three.md — missing title\n")
                head = self.commit(); self.records("003-three", head, result, review); self.assertEqual((self.filed(head), self.stalls("003-three")), ([], ["003-three"]))
    def test_on_origin_with_a_lagging_folder_the_revision_is_pushed_and_ends_the_stall(self):
        marker, decider = self.tmp / "ceo-was-asked", self.tmp / "decide.py"; decider.write_text(test_fix.DECIDER)
        self.project("orig", f"round_cap = 1\nceo = {json.dumps(f'{sys.executable} -B {decider} {marker}')}\n")
        self.order("003-three", "Three", worker="\n## Worker\nneon-high\n"); self.plan("p.md", "# P\n\n- orders/003-three.md — three\n")
        head = self.commit(); origin = self.tmp / "origin.git"
        for args in (("init", "-q", "--bare", "-b", "main", str(origin)), ("remote", "add", "origin", str(origin)), ("push", "-q", "origin", "main"), ("fetch", "-q", "origin")): self.git(*args)
        self.records("003-three", head); self.git("checkout", "-qb", "owner-work"); ceo.fix_moves(self.repo)
        self.assertEqual(sorted(self.git("diff", "--name-only", head, "main", repo=origin).split()), ["orders/003-three.cut", "orders/004-three-revised.md", "plans/p.md"])
        self.assertFalse((self.repo / "orders/003-three.cut").exists()); self.assertEqual(self.stalls("003-three"), [])
        children = {}; ceo_decisions.dispatch(self.repo, 15, children)
        for child in children.values(): child.wait(timeout=30)
        self.assertFalse(marker.exists())
    def test_revision_inherits_serves_line_and_two_families_in_one_pass_keep_both_plan_updates(self):
        self.project("serves", "round_cap = 1\n"); (self.repo / "intents").mkdir()
        (self.repo / "intents/work.md").write_text("# Work\n\n## Map\n\n### Stage 1\n- plans/p.md — first\n  - First #a\n  - Second #b\n  - Third #c\n")
        for s, t, k in (("001-one", "One", "a"), ("002-two", "Two", "b"), ("003-three", "Three", "c")): self.order(s, t, head=f"\nServes: intents/work.md #{k} finishes\n")
        self.plan("p.md", "# P\n\nat once 2\n\n- orders/001-one.md — one\n- orders/002-two.md — two\n- orders/003-three.md after 001, 002 — three\n")
        head = self.commit(); self.records("001-one", head); self.records("002-two", head)
        self.assertEqual(self.filed(head), ["orders/001-one.cut", "orders/002-two.cut", "orders/004-one-revised.md", "orders/005-two-revised.md", "plans/p.md"])
        plan = self.git("show", "main:plans/p.md")
        for line in ("- orders/004-one-revised.md — one", "- orders/005-two-revised.md — two", "- orders/003-three.md after 004, 005 — three"): self.assertIn(line, plan)
        decision = ceo.decide_plans(ceo.plan_snapshot(self.repo)); self.assertEqual((decision["start"], decision["invalid"]), (["orders/004-one-revised.md", "orders/005-two-revised.md"], []))
    def test_fenced_and_heading_counting_commands_stay_executable_and_keep_done_when(self):
        f = test_fix.FENCE
        for name, cmd in (("paired-fence", f": <<'EXAMPLE'\n{f}bash\nprintf hello\n{f}\nEXAMPLE\ntest -f fixed"),
                          ("single-fence-and-heading", f"cat <<'EOF' >/dev/null\n{f}\n## Worker\nbad\n'{test_fix.WORD}'\\n\nEOF\ntest -f fixed")):
            with self.subTest(name):
                self.project(name, "round_cap = 1\n"); self.order("001-one", "One", worker="\n## Worker\nneon-high\n"); head = self.commit()
                self.records("001-one", head, review={"findings": [{"claim": "Missing fixed.", "command": cmd, "exit": 1, "counts": True}]})
                self.assertEqual(self.filed(head), ["orders/001-one.cut", "orders/002-one-revised.md"])
                text = self.git("show", "main:orders/002-one-revised.md") + "\n"; _, block, worker = ceo.parse_order(text)
                self.assertEqual(text.split("\n\nDo this, in order:", 1)[0].split("- Missing fixed.: `", 1)[1].rsplit("`", 1)[0], cmd)
                self.assertEqual((worker, subprocess.run(["bash", "-n"], input=block, text=True).returncode), ("neon-high", 0)); self.assertTrue(block.endswith("test -f built\n"), block)
                fail = subprocess.run(["bash", "-c", block], cwd=self.repo, capture_output=True, text=True)
                self.assertEqual(fail.returncode, 1); self.assertIn("finding 1 of the review still holds", fail.stdout)
                (self.repo / "fixed").touch(); (self.repo / "built").touch(); self.assertEqual(subprocess.run(["bash", "-c", block], cwd=self.repo).returncode, 0)
    def test_revision_preserves_markdown_headings_and_fences_in_goal_verbatim(self):
        self.project("verbatim", "round_cap = 1\n"); self.order("001-one", "One"); doc = self.repo / "DOC.md"
        doc.write_text("# Doc\n"); exp = f"# Doc\n\n## Mocks\n## Worker\nbad\n{test_fix.FENCE}bash\n~~~\n"
        claim, cmd = "Doc markup is missing.", f"diff -u - DOC.md <<'EXPECTED'\n{exp}EXPECTED"; head = self.commit()
        self.assertEqual(subprocess.run(["bash", "-c", cmd], cwd=self.repo, capture_output=True).returncode, 1)
        self.records("001-one", head, review={"findings": [{"claim": claim, "command": cmd, "exit": 1, "counts": True}]})
        self.assertEqual(self.filed(head), ["orders/001-one.cut", "orders/002-one-revised.md"])
        text = self.git("show", "main:orders/002-one-revised.md") + "\n"; _, block, worker = ceo.parse_order(text)
        shown = text.split("\n\nDo this, in order:", 1)[0].split(f"- {claim}: `", 1)[1].rsplit("`", 1)[0]
        self.assertEqual((worker, shown), ("", cmd)); doc.write_text(exp); (self.repo / "built").touch()
        for script in (block, shown): self.assertEqual(subprocess.run(["bash", "-c", script], cwd=self.repo, capture_output=True).returncode, 0)
    def test_consolidating_family_preserves_dependent_and_prerequisite_chains_and_refuses_cycles(self):
        self.project("chains")
        for s in ("001-one", "003-dep1", "004-prep1", "006-dep2", "007-prep0", "008-dep3", "009-ext"): self.order(s, s)
        self.order("001-round-2", "R2", head="\nROUND: 2\nREPLACES: orders/001-one.md\n"); self.order("002-round-3", "R3", head="\nROUND: 3\nREPLACES: orders/001-round-2.md\n")
        self.plan("other.md", "# Other\n\n- orders/009-ext.md\n")
        self.plan("p.md", "# P\n\n- orders/001-one.md after 009 — first\n- orders/003-dep1.md after 001\n- orders/006-dep2.md after 003\n- orders/007-prep0.md\n- orders/004-prep1.md after 007\n- orders/002-round-3.md after 004\n- orders/008-dep3.md after 002\n")
        head = self.commit(); self.records("002-round-3", head); target = "orders/010-001-one-revised.md"
        self.assertEqual(self.filed(head), ["orders/002-round-3.cut", target, "plans/p.md"])
        rows = ceo.parse_plan(self.git("show", "main:plans/p.md"))["orders"]
        self.assertEqual([(r["path"], r["after"]) for r in rows], [("orders/007-prep0.md", []), ("orders/004-prep1.md", ["007"]), (target, ["009", "004"]), ("orders/003-dep1.md", ["010"]), ("orders/006-dep2.md", ["003"]), ("orders/008-dep3.md", ["010"])])
        self.assertEqual(ceo.decide_plans(ceo.plan_snapshot(self.repo))["invalid"], [])
        self.project("cycle"); self.order("001-one", "One"); self.order("003-mid", "Mid"); self.order("002-round-3", "R3", head="\nROUND: 3\nREPLACES: orders/001-one.md\n")
        self.plan("p.md", "# P\n\n- orders/001-one.md\n- orders/003-mid.md after 001\n- orders/002-round-3.md after 003\n")
        head = self.commit(); self.records("002-round-3", head); self.assertEqual((self.filed(head), self.stalls("002-round-3")), ([], ["002-round-3"]))
    def test_multi_member_family_plans_keep_valid_and_transfer_all_dependencies(self):
        self.project("multi-ext"); self.order("001-one", "One"); self.order("005-prep", "Prep")
        self.order("002-round-3", "Round three", head="\nROUND: 3\nREPLACES: orders/001-one.md\n"); self.order("003-dep", "Dependent"); self.order("006-other", "Other")
        self.plan("p.md", "# P\n\n- orders/001-one.md — first\n- orders/005-prep.md — prep\n- orders/002-round-3.md after 001, 005 — round three\n- orders/003-dep.md after 001, 002 — dep\n")
        self.plan("q.md", "# Q\n\n- orders/006-other.md after 001, 002 — after 001, 002 stays\n")
        head = self.commit(); self.records("002-round-3", head); target = "orders/007-one-revised.md"
        self.assertEqual(self.filed(head), ["orders/002-round-3.cut", target, "plans/p.md", "plans/q.md"])
        rows = ceo.parse_plan(self.git("show", "main:plans/p.md"))["orders"]
        self.assertEqual(([r["path"] for r in rows], rows[1]["after"], rows[2]["after"]), (["orders/005-prep.md", target, "orders/003-dep.md"], ["005"], ["007"]))
        self.assertEqual(self.git("show", "main:plans/q.md"), "# Q\n\n- orders/006-other.md after 007 — after 001, 002 stays"); self.assertEqual(ceo.decide_plans(ceo.plan_snapshot(self.repo))["invalid"], [])
        self.project("multi-mid"); self.order("001-one", "One"); self.order("005-mid", "Mid"); self.order("002-round-3", "Round three", head="\nROUND: 3\nREPLACES: orders/001-one.md\n"); self.order("003-dep", "Dep")
        self.plan("p.md", "# P\n\n- orders/001-one.md\n- orders/005-mid.md after 001\n- orders/002-round-3.md after 001\n- orders/003-dep.md after 002\n")
        head = self.commit(); self.records("002-round-3", head); target = "orders/006-one-revised.md"
        self.assertEqual(self.filed(head), ["orders/002-round-3.cut", target, "plans/p.md"])
        rows = ceo.parse_plan(self.git("show", "main:plans/p.md"))["orders"]
        self.assertEqual(([r["path"] for r in rows], rows[1]["after"], rows[2]["after"]), ([target, "orders/005-mid.md", "orders/003-dep.md"], ["006"], ["006"]))
    def test_every_accepted_round_header_matches_admission_at_the_cap(self):
        for tag, hdr in (("spaces", "ROUND:  3"), ("tab", "ROUND:\t3"), ("tight", "ROUND:3"), ("crlf", "ROUND: 3  \r")):
            with self.subTest(tag):
                self.project(f"hdr-{tag}"); self.order("001-one", "One"); self.order("001-round-2", "Round two", head="\nROUND: 2\nREPLACES: orders/001-one.md\n")
                self.order("001-round-3", "Round three", head=f"\n{hdr}\nREPLACES: orders/001-round-2.md\n")
                self.assertEqual(ceo.round_reason(self.repo, (self.repo / "orders/001-round-3.md").read_text()), "")
                head = self.commit(); self.records("001-round-3", head); self.assertEqual(self.filed(head), ["orders/001-round-3.cut", "orders/002-one-revised.md"])
    def test_command_shapes_round_trip_verbatim_below_and_at_the_cap(self):
        bt3, bt4, bt5 = "`" * 3, "`" * 4, "`" * 5
        cases = (
            ("backtick-3-unpaired", f"grep -Fqx -f - F.md <<'E'\n{bt3}bash\nE"),
            ("backtick-4-paired", f": <<'E'\n{bt4}python\nprint(1)\n{bt4}\nE\ntest -f ok"),
            ("backtick-5-unpaired", f"grep -Fqx -f - F.md <<'E'\n{bt5}sh\nE"),
            ("tilde-3-unpaired", "grep -Fqx -f - GUIDE.md <<'E'\n~~~bash\nE"),
            ("tilde-4-paired", ": <<'E'\n~~~~\nhi\n~~~~\nE\ntest -f ok"),
            ("tilde-6-trailing", ": <<'E'\n~~~~~~  \nhi\n~~~~~~\nE\ntest -f ok"),
            ("headings", "diff -u - D.md <<'E'\n# Top\n## Goal\n## Done when\n## Worker\nbad\n## Mocks\n## Not asked\n### Sub\nE"),
            ("list-marks", "diff -u - L.md <<'E'\n- dash\n* star\n+ plus\n1. one\nE"),
            ("quote-marks", "grep -Fqx -f - Q.md <<'E'\n> 'single' \"double\" `tick`\nE"),
            ("table-rows", "diff -u - T.md <<'E'\n| a | b |\n| --- | --- |\n| 1 | 2 |\nE"),
            ("trailing-spaces", "printf '%s\\n' 'a   ' 'b  ' | grep -Fqx 'a   '   "),
            ("combined", f": <<'E'\n{bt4}bash\n~~~~~\n# H1\n## Worker\nbad\n- item\n> `q` 's' \"d\"\n| a | b |\ntrail   \nE\ntest -f ok  "),
        )
        for name, cmd in cases:
            for at_cap in (False, True):
                with self.subTest(case=name, at_cap=at_cap):
                    self.project(f"cmd-{name}-{int(at_cap)}", "round_cap = 1\n" if at_cap else "")
                    self.order("001-one", "One", worker="\n## Worker\nneon-high\n"); head = self.commit()
                    claim = f"Case {name} fails."
                    self.records("001-one", head, review={"findings": [{"claim": claim, "command": cmd, "exit": 1, "counts": True}]})
                    target = "orders/002-one-revised.md" if at_cap else "orders/001-round-2.md"
                    self.assertEqual(self.filed(head), (["orders/001-one.cut", target] if at_cap else [target]))
                    raw = subprocess.run(["git", "show", f"main:{target}"], cwd=self.repo, env=self.env, check=True, capture_output=True).stdout
                    text = raw.decode("utf-8")
                    _, block, worker = ceo.parse_order(text)
                    self.assertEqual(worker, "neon-high")
                    shown = text.split("\n\nDo this, in order:", 1)[0].split(f"- {claim}: `", 1)[1].rsplit("`", 1)[0]
                    self.assertEqual(shown.encode("utf-8"), cmd.encode("utf-8"))
                    self.assertEqual(subprocess.run(["bash", "-n"], input=block, text=True, capture_output=True).returncode, 0, block)
                    quoted = block.split("\nbash -c ", 1)[1].split(' || { echo "finding 1 of the review still holds"; exit 1; }', 1)[0]
                    out = subprocess.run(["bash", "-c", f"printf '%s' {quoted}"], cwd=self.repo, env=self.env, check=True, capture_output=True).stdout
                    self.assertEqual(out, cmd.encode("utf-8"))
                    self.assertTrue(block.endswith("test -f built\n"), block)
    def test_plan_lines_table_keeps_valid_plans_acyclic_and_refuses_cycles_with_blockers(self):
        one, r2, r3 = "orders/001-one.md", "orders/001-round-2.md", "orders/002-round-3.md"
        dep, prep, ext, tail = "orders/003-dep.md", "orders/004-prep.md", "orders/006-ext.md", "orders/007-tail.md"
        rev = "orders/008-one-revised.md"
        cases = (
            ("one-line-same-prereq-dep-after", {"p.md": f"# P\n\n- {prep}\n- {one} after 004\n- {dep} after 001\n"},
             {"p.md": [(prep, []), (rev, ["004"]), (dep, ["008"])]}, ()),
            ("one-line-other-prereq-dep-after", {"p.md": f"# P\n\n- {one} after 006\n- {dep} after 001\n", "q.md": f"# Q\n\n- {ext}\n"},
             {"p.md": [(rev, ["006"]), (dep, ["008"])], "q.md": [(ext, [])]}, ()),
            ("one-line-chain-away", {"p.md": f"# P\n\n- {one}\n- {tail} after 006\n", "q.md": f"# Q\n\n- {ext} after 001\n"},
             {"p.md": [(rev, []), (tail, ["006"])], "q.md": [(ext, ["008"])]}, ()),
            ("two-lines-dep-after-same-prereq", {"p.md": f"# P\n\n- {prep}\n- {one}\n- {r3} after 004\n- {dep} after 001, 002\n"},
             {"p.md": [(prep, []), (rev, ["004"]), (dep, ["008"])]}, ()),
            ("two-lines-dep-between-same-prereq", {"p.md": f"# P\n\n- {one}\n- {dep} after 001\n- {prep}\n- {r3} after 004\n"},
             {"p.md": [(prep, []), (rev, ["004"]), (dep, ["008"])]}, ()),
            ("two-lines-dep-between-other-prereq", {"p.md": f"# P\n\n- {one}\n- {dep} after 001\n- {r3} after 006\n", "q.md": f"# Q\n\n- {ext}\n"},
             {"p.md": [(rev, ["006"]), (dep, ["008"])], "q.md": [(ext, [])]}, ()),
            ("two-lines-dep-before-cross-plan", {"p.md": f"# P\n\n- {dep} after 001\n- {prep}\n- {r3} after 004\n", "q.md": f"# Q\n\n- {one}\n"},
             {"p.md": [(prep, []), (rev, ["004"]), (dep, ["008"])], "q.md": [(rev, [])]}, ()),
            ("two-lines-chain-through-other-no-cycle", {"p.md": f"# P\n\n- {one}\n- {dep} after 001\n- {prep}\n- {r3} after 004, 006\n", "q.md": f"# Q\n\n- {ext} after 004\n"},
             {"p.md": [(prep, []), (rev, ["004", "006"]), (dep, ["008"])], "q.md": [(ext, ["004"])]}, ()),
            ("two-lines-same-plan-cycle", {"p.md": f"# P\n\n- {one}\n- {dep} after 001\n- {r3} after 003\n"},
             None, (f"plans/p.md: - {one}", f"plans/p.md: - {dep} after 001", f"plans/p.md: - {r3} after 003")),
            ("two-lines-chain-back-cycle", {"p.md": f"# P\n\n- {one}\n- {dep} after 001\n- {prep}\n- {r3} after 004, 006\n", "q.md": f"# Q\n\n- {ext} after 003\n"},
             None, (f"plans/p.md: - {one}", f"plans/p.md: - {dep} after 001", f"plans/p.md: - {r3} after 004, 006", f"plans/q.md: - {ext} after 003")),
            ("two-plans-chain-back-cycle", {"p.md": f"# P\n\n- {one}\n- {dep} after 001\n", "q.md": f"# Q\n\n- {ext} after 003\n- {r3} after 006\n"},
             None, (f"plans/p.md: - {one}", f"plans/p.md: - {dep} after 001", f"plans/q.md: - {ext} after 003", f"plans/q.md: - {r3} after 006")),
        )
        for name, plans, want, blockers in cases:
            with self.subTest(case=name):
                self.project(f"pl-{name}")
                self.order("001-one", "One")
                for s in ("003-dep", "004-prep", "006-ext", "007-tail"): self.order(s, s)
                self.order("001-round-2", "R2", head=f"\nROUND: 2\nREPLACES: {one}\n")
                self.order("002-round-3", "R3", head=f"\nROUND: 3\nREPLACES: {r2}\n")
                for pname, ptext in plans.items(): self.plan(pname, ptext)
                head = self.commit()
                before = ceo.plan_snapshot(self.repo, head)
                self.assertEqual({k: v["error"] for k, v in before["plans"].items() if v.get("error")}, {})
                self.records("002-round-3", head)
                changed = self.filed(head)
                after = ceo.plan_snapshot(self.repo, self.git("rev-parse", "main"))
                self.assertEqual({k: v["error"] for k, v in after["plans"].items() if v.get("error")}, {}, changed)
                if want is not None:
                    self.assertIn(rev, changed); self.assertIn("orders/002-round-3.cut", changed)
                    self.assertEqual(ceo.decide_plans(after)["invalid"], [])
                    for pname, rows in want.items():
                        got = [(r["path"], r["after"]) for r in after["plans"][f"plans/{pname}"]["orders"]]
                        self.assertEqual(got, rows, pname)
                else:
                    self.assertEqual((changed, self.stalls("002-round-3")), ([], ["002-round-3"]))
                    log = (self.repo / ".ceo/tick.log").read_text()
                    stall = json.loads((self.repo / ".ceo/stalls/002-round-3.json").read_text())
                    for line in blockers: self.assertIn(line, log); self.assertIn(line, stall["last_log"])
                    if prep in plans.get("p.md", ""): self.assertNotIn(prep, stall["last_log"])
                    self.assertEqual(self.filed(head), [])
                    self.assertEqual((self.repo / ".ceo/tick.log").read_text(), log)
class Scene(test_fix.FixCase):
    """Real one-shot ticks at round_cap = 1: a failed review gets its revision on main within one tick, no CEO asked."""
    def test_a_failed_review_at_the_cap_runs_its_revision_in_one_tick_without_the_ceo(self):
        marker, ticking = self.tmp / "ceo-was-asked", self.tmp / "tick.py"
        for name, text in (("tick.py", test_fix.TICK), ("worker.py", test_fix.WORKER), ("reviewer.py", test_fix.REVIEWER), ("decide.py", test_fix.DECIDER)): (self.tmp / name).write_text(text)
        model = lambda name, *args: " ".join([sys.executable, "-B", str(self.tmp / name), *args])
        self.project("scene", f"round_cap = 1\nceo = {json.dumps(model('decide.py', str(marker)))}\n")
        (self.repo / "orders/001-one.md").write_text(test_fix.order_text("One")); (self.repo / "plans").mkdir(); (self.repo / "plans/p.md").write_text("# P\n\n- orders/001-one.md — one\n")
        self.git("add", "-A"); self.git("commit", "-qm", "an order filed"); since, said = datetime.now(timezone.utc).isoformat(), []
        def tick():
            done = subprocess.run([sys.executable, "-B", str(ticking), str(test_fix.KERNEL), since, "tick", "--worker", model("worker.py"), "--reviewer", model("reviewer.py")], cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=300)
            said.append(done.stdout + done.stderr); self.assertEqual(done.returncode, 0, "".join(said))
        record = lambda slug, name: json.loads(p.read_text()) if (p := self.repo / ".ceo/runs" / slug / name).exists() else {}
        def wait(check, what):
            deadline = time.monotonic() + 180
            while not check(): self.assertLess(time.monotonic(), deadline, f"no {what}:\n" + "".join(said)); time.sleep(0.2)
        verdict = lambda slug: record(slug, "review.json").get("verdict") in ("fails", "survives", "blocked")
        tick(); wait(lambda: record("001-one", "result.json").get("state") in ("done", "failed"), "first run")
        tick(); wait(lambda: verdict("001-one"), "first review"); self.assertEqual(record("001-one", "review.json")["verdict"], "fails")
        tick(); head = record("001-one", "result.json")["head"]
        self.assertTrue(self.on_main("orders/001-one.cut") and self.on_main("orders/002-one-revised.md"), "".join(said))
        self.assertIn("- orders/002-one-revised.md — one", self.git("show", "main:plans/p.md")); self.assertRegex(said[-1], r"ceo: started the run of \S*orders/002-one-revised\.md")
        wait(lambda: record("002-one-revised", "result.json").get("state") in ("done", "failed"), "revision run")
        self.assertEqual(record("002-one-revised", "result.json")["state"], "done")
        self.assertEqual(subprocess.run(["git", "merge-base", "--is-ancestor", head, "order/002-one-revised"], cwd=self.repo, env=self.env).returncode, 0)
        tick(); wait(lambda: verdict("002-one-revised"), "revision review"); self.assertEqual(record("002-one-revised", "review.json")["verdict"], "survives")
        self.assertFalse(marker.exists() or (self.repo / ".ceo/decisions").exists()); self.assertNotIn("CEO ", self.git("log", "--format=%s", "main"))
if __name__ == "__main__": unittest.main()
