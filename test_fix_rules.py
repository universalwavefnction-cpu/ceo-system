"""Tests for cross-plan revision line boundaries and unique Goal command delimiting."""
import subprocess
import unittest

import ceo
import test_fix


def decode_goal(raw):
    """Read back every (claim, command, rule) tuple strictly from a filed round or revision's Goal text."""
    rest = raw.split("replayed it on that head:\n", 1)[1]
    if not rest.startswith("~~~"):
        groups = []
        for line in rest.split("\n\nDo this, in order:", 1)[0].split("\n"):
            if line.startswith("- "):
                groups.append([line])
            else:
                groups[-1].append(line)
        out = []
        for group in groups:
            rule = group[-1][2:] if len(group) >= 2 and group[-2] == "  The rule it breaks:" else ""
            claim, cmd = "\n".join(group[:-2] if rule else group)[2:].split(": `", 1)
            out.append((claim, cmd[:-1], rule))
        return out
    fence, pos, out = "~" * (len(rest) - len(rest.lstrip("~"))), 0, []
    while pos < len(rest):
        if rest.startswith(f"{fence}\n", pos):
            end = rest.index(f"\n{fence}", pos + len(fence) + 1)
            claim, cmd = rest[pos + len(fence) + 3:end].split(": `", 1)
            cmd, pos = cmd[:-1], end + 1 + len(fence)
        elif rest.startswith(f"{fence}finding\n", pos):
            mid = rest.index(f"\n{fence}\n{fence}command\n", pos + len(fence) + 8)
            claim = rest[pos + len(fence) + 8:mid]
            start = mid + 2 * len(fence) + 10
            end = rest.index(f"\n{fence}", start)
            cmd, pos = rest[start:end], end + 1 + len(fence)
        else:
            break
        rule = ""
        if rest.startswith("\n  The rule it breaks:\n  ", pos):
            pos += 25
            nl = rest.index("\n", pos)
            rule, pos = rest[pos:nl], nl
        out.append((claim, cmd, rule))
        if rest.startswith("\n\nDo this, in order:", pos):
            break
        pos += 1
    return out


class FixRules(test_fix.FixCase):
    order = test_fix.Cases.order
    commit = test_fix.Cases.commit
    records = test_fix.Cases.records
    filed = test_fix.Cases.filed

    def test_non_lf_plan_boundaries_block_cycles_and_preserve_valid_revisions(self):
        first, last = "orders/001-one.md", "orders/002-round-2.md"
        for tag, sep in (("cr", b"\r"), ("ls", "\u2028".encode()), ("ff", b"\x0c")):
            with self.subTest(kind="cycle", sep=tag):
                self.project(f"nlf-cyc-{tag}", "round_cap = 2\n")
                self.order("001-one", "One")
                self.order("002-round-2", "Round two", head=f"\nROUND: 2\nREPLACES: {first}\n")
                for n, slug in ((3, "dep"), (5, "qi"), (6, "qo"), (7, "ro"), (8, "ri")):
                    self.order(f"{n:03d}-{slug}", slug)
                (self.repo / "plans").mkdir()
                (self.repo / "plans/p.md").write_bytes(
                    f"# P\n- {first}\n- orders/003-dep.md after 001\n- {last} after 006\n".encode())
                (self.repo / "plans/q.md").write_bytes(
                    b"# Q\nNote" + sep + b"- orders/005-qi.md after 007\n- orders/006-qo.md after 005\n")
                (self.repo / "plans/r.md").write_bytes(
                    b"# R\nNote" + sep + b"- orders/008-ri.md after 003\n- orders/007-ro.md after 008\n")
                head = self.commit()
                before = ceo.plan_snapshot(self.repo, head)["plans"]
                self.assertEqual({k: v["error"] for k, v in before.items() if v.get("error")}, {})
                self.records("002-round-2", head)
                changed = self.filed(head)
                after = ceo.plan_snapshot(self.repo, self.git("rev-parse", "main"))["plans"]
                self.assertEqual((changed, {k: v["error"] for k, v in after.items() if v.get("error")}), ([], {}))
                log = (self.repo / ".ceo/tick.log").read_text()
                for row in ("plans/q.md: - orders/005-qi.md after 007", "plans/r.md: - orders/008-ri.md after 003"):
                    self.assertIn(row, log)
            with self.subTest(kind="valid", sep=tag):
                self.project(f"nlf-ok-{tag}", "round_cap = 2\n")
                self.order("001-one", "One")
                self.order("002-round-2", "Round two", head=f"\nROUND: 2\nREPLACES: {first}\n")
                self.order("003-dep", "dep")
                (self.repo / "plans").mkdir()
                (self.repo / "plans/p.md").write_bytes(
                    b"# P" + sep + f"- {first}".encode() + sep + f"- {last}".encode() + sep
                    + b"- orders/003-dep.md after 001" + sep)
                head = self.commit()
                self.records("002-round-2", head)
                self.assertEqual(self.filed(head), ["orders/002-round-2.cut", "orders/004-one-revised.md", "plans/p.md"])
                after = ceo.plan_snapshot(self.repo, self.git("rev-parse", "main"))["plans"]["plans/p.md"]
                self.assertEqual([(r["path"], r["after"]) for r in after["orders"]],
                                 [("orders/004-one-revised.md", []), ("orders/003-dep.md", ["004"])])

    def test_goal_uniquely_delimits_counting_commands_and_round_trips_every_command(self):
        claim = "The guide differs."
        sep, tsep = f"`\n- {claim}: `", f"`\n~~~\n~~~\n- {claim}: `"
        pairs = (
            ("entry-sep",
             [{"claim": claim, "command": "echo A"}, {"claim": claim, "command": f"echo B{sep}echo C"}],
             [{"claim": claim, "command": f"echo A{sep}echo B"}, {"claim": claim, "command": "echo C"}]),
            ("tilde-sep",
             [{"claim": claim, "command": "echo A"}, {"claim": claim, "command": f"echo B{tsep}echo C"}],
             [{"claim": claim, "command": f"echo A{tsep}echo B"}, {"claim": claim, "command": "echo C"}]),
            ("rule-boundary",
             [{"claim": claim, "command": "echo A`\n  The rule it breaks:\n  R"}],
             [{"claim": claim, "command": "echo A", "rule": "R`"}]),
            ("claim-boundary",
             [{"claim": "A: `B", "command": "echo C"}],
             [{"claim": "A", "command": "B: `echo C"}]),
            ("cr-boundary",
             [{"claim": claim, "command": "echo A\r- The guide differs.: `echo B\r## Worker\nbad"}],
             [{"claim": claim, "command": "echo A"}, {"claim": claim, "command": "echo B\r## Worker\nbad"}]),
            ("plain-vs-embedded",
             [{"claim": claim, "command": "echo A"}, {"claim": claim, "command": "echo B"}],
             [{"claim": claim, "command": f"echo A{sep}echo B"}]),
        )
        date = "2026-01-01T00:00:00+00:00"
        self.env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
        for name, left, right in pairs:
            for at_cap in (False, True):
                with self.subTest(case=name, at_cap=at_cap):
                    goals = []
                    for i, group in enumerate((left, right)):
                        self.project(f"gd-{name}-{int(at_cap)}-{i}", "round_cap = 1\n" if at_cap else "")
                        self.order("001-one", "One", worker="\n## Worker\nneon-high\n")
                        head = self.commit()
                        self.records("001-one", head, review={"findings": [{**f, "exit": 1, "counts": True} for f in group]})
                        target = "orders/002-one-revised.md" if at_cap else "orders/001-round-2.md"
                        self.assertIn(target, self.filed(head))
                        raw = subprocess.run(["git", "show", f"main:{target}"], cwd=self.repo, env=self.env,
                                             check=True, capture_output=True).stdout.decode("utf-8")
                        _, block, worker = ceo.parse_order(raw)
                        self.assertEqual(worker, "neon-high")
                        self.assertEqual(subprocess.run(["bash", "-n"], input=block, text=True, capture_output=True).returncode, 0)
                        self.assertEqual(decode_goal(raw), [(f["claim"], f["command"], f.get("rule", "")) for f in group])
                        goals.append(raw.split("\n## Goal\n", 1)[1].split("\n## Worker\n", 1)[0])
                    self.assertNotEqual(goals[0], goals[1])

    def test_short_tilde_runs_keep_markdown_headings_and_fences_isolated_below_and_at_cap(self):
        bt3 = "`" * 3
        worker_doc = "# Guide\n\n## Worker\n\nRun ~/.ceo/bin/neon-high to start a build.\n"
        cases = (
            ("single-tilde-in-command",
             [{"claim": "The guide lacks the worker instructions.",
               "command": f"diff -u - GUIDE.md <<'EXPECTED'\n{worker_doc}EXPECTED"}],
             worker_doc),
            ("double-tilde-and-headings",
             [{"claim": "The guide lacks migration headings.",
               "command": "diff -u - GUIDE.md <<'EXPECTED'\n# Guide\n\n## Worker\n~~carbon~~\n## Done when\n## Mocks\nEXPECTED"}],
             "# Guide\n\n## Worker\n~~carbon~~\n## Done when\n## Mocks\n"),
            ("tilde-in-claim-and-rule-only",
             [{"claim": "The ~/.ceo/bin guide misses its Worker heading.",
               "command": "diff -u - GUIDE.md <<'EXPECTED'\n# Guide\n\n## Worker\n\nUse neon-high.\n## Spins\nEXPECTED",
               "rule": "Keep ~/config and headings exact."}],
             "# Guide\n\n## Worker\n\nUse neon-high.\n## Spins\n"),
            ("tilde-in-sibling-finding",
             [{"claim": "Helper path missing.", "command": "grep -Fq '~/.ceo/bin/neon-high' GUIDE.md"},
              {"claim": "Section headings missing.",
               "command": "diff -u - <(grep '^## ' GUIDE.md) <<'EXPECTED'\n## Worker\n## Not asked\nEXPECTED"}],
             "# Guide\n\n## Worker\n\n~/.ceo/bin/neon-high\n## Not asked\n"),
            ("tilde-with-unpaired-backticks-and-colon-claim",
             [{"claim": "Example: `GUIDE.md` lacks ~/bin block.",
               "command": f"diff -u - GUIDE.md <<'EXPECTED'\n# Guide\n\n{bt3}bash\n~/.ceo/bin/neon-high\n## Worker\nEXPECTED"}],
             f"# Guide\n\n{bt3}bash\n~/.ceo/bin/neon-high\n## Worker\n"),
        )
        for name, group, fixed_doc in cases:
            for worker_sec, want_worker in (("", ""), ("\n## Worker\nneon-high\n", "neon-high")):
                for cap, target in ((1, "orders/002-guide-revised.md"), (3, "orders/001-round-2.md")):
                    with self.subTest(case=name, worker=want_worker, cap=cap):
                        self.project(f"sh-{name}-{int(bool(want_worker))}-{cap}", f"round_cap = {cap}\n")
                        self.order("001-guide", "Guide", worker=worker_sec)
                        guide = self.repo / "GUIDE.md"
                        guide.write_text("# Guide\n\nStart a build.\n")
                        head = self.commit()
                        for f in group:
                            replay = subprocess.run(["bash", "-c", f["command"]], cwd=self.repo, capture_output=True)
                            self.assertEqual((replay.returncode, replay.stderr), (1, b""))
                        self.records("001-guide", head, review={"findings": [{**f, "exit": 1, "counts": True} for f in group]})
                        filed = self.filed(head)
                        self.assertEqual(filed, (["orders/001-guide.cut", target] if cap == 1 else [target]))
                        raw = subprocess.run(["git", "show", f"main:{target}"], cwd=self.repo, env=self.env,
                                             check=True, capture_output=True).stdout.decode("utf-8")
                        _, block, worker = ceo.parse_order(raw)
                        self.assertEqual(worker, want_worker)
                        want = [(f["claim"], f["command"], f.get("rule", "")) for f in group]
                        self.assertEqual(decode_goal(raw), want)
                        rewritten = ceo.with_worker(raw, "opus-high")
                        self.assertEqual(ceo.parse_order(rewritten)[2], "opus-high")
                        self.assertEqual(decode_goal(rewritten), want)
                        self.assertEqual(subprocess.run(["bash", "-n"], input=block, text=True, capture_output=True).returncode, 0)
                        guide.write_text(fixed_doc)
                        (self.repo / "built").touch()
                        self.assertEqual(subprocess.run(["bash", "-c", block], cwd=self.repo, capture_output=True).returncode, 0)
                        for _, cmd, _ in decode_goal(raw):
                            self.assertEqual(subprocess.run(["bash", "-c", cmd], cwd=self.repo, capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
