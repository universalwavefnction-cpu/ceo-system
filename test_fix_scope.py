"""Carried review findings that pin git diff to a fixed commit or HEAD^ are scoped to this family's own change."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import ceo_door
import ceo_orders
import ceo_scope
import ceo_train
import ceo_workspace
from ceo_base import Refused


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, files, message):
    for name, text in files.items():
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "--", *files)
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


def run_check(repo, tree, block):
    record = {}
    with open(tree.parent / f"{tree.name}.log", "w+b", buffering=0) as log:
        ceo_workspace.completion_checks(repo, block, [(tree, log, record)], 60, [])
        log.seek(0)
        return record.get("done_when_exit"), log.read().decode("utf-8", errors="replace")


def run_door(repo, tree, prev, after, block):
    joined = git(tree, "rev-parse", "HEAD")
    seen = ceo_door.node_env(repo, tree, {k: v for k, v in os.environ.items() if k != "CEO_ORDER_BASE"})
    lock = os.open(tree.parent / "door.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        with open(tree.parent / f"{tree.name}-door.log", "w+b", buffering=0) as log:
            code = ceo_door.door_check(block, tree, log, 60, seen, prev, after, joined, lock)
            log.seek(0)
            return code, log.read().decode("utf-8", errors="replace")
    finally:
        os.close(lock)


class FixScope(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="test-fix-scope-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "templates").mkdir()
        self.env = {**os.environ, "HOME": str(self.root), "TMPDIR": str(self.root), "PYTHONDONTWRITEBYTECODE": "1",
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_TEMPLATE_DIR": str(self.root / "templates"),
                    "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "gc.auto", "GIT_CONFIG_VALUE_0": "0",
                    "GIT_CONFIG_KEY_1": "maintenance.auto", "GIT_CONFIG_VALUE_1": "false",
                    "GIT_AUTHOR_NAME": "Scope", "GIT_AUTHOR_EMAIL": "scope@example.invalid",
                    "GIT_COMMITTER_NAME": "Scope", "GIT_COMMITTER_EMAIL": "scope@example.invalid"}
        self.old_env = os.environ.copy()
        os.environ.clear()
        os.environ.update(self.env)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.old_env)))
        self.repo = self.root / "project"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.keep0 = "def one(): pass\n\n\n\n\ndef ten(): pass\n"
        self.main0 = commit(self.repo, {"ceo.toml": "recheck_wait = 0\n", "keep.py": self.keep0,
                                        "work.txt": "before\n"}, "main0")
        git(self.repo, "switch", "-qc", "order/001", self.main0)
        self.head1 = commit(self.repo, {"work.txt": "after\n", "keep.py": self.keep0.replace("def one(): pass", "def one(): assert 1")}, "round 1")
        git(self.repo, "switch", "-qc", "order/001-round-2", self.head1)
        self.head2 = commit(self.repo, {"keep.py": self.keep0}, "round 2 clean")
        git(self.repo, "switch", "-qc", "order/001-bad-2", self.head1)
        self.bad2 = commit(self.repo, {"keep.py": self.keep0.replace("def one(): pass", "def one(): assert 2")}, "round 2 still edits keep.py")
        git(self.repo, "switch", "-qc", "order/002", self.main0)
        self.keep1 = self.keep0 + "def eleven(): pass\n"
        commit(self.repo, {"keep.py": self.keep1}, "other order updates keep.py")
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "merge", "-q", "--no-ff", "--no-edit", "order/002")
        self.main1 = git(self.repo, "rev-parse", "HEAD")

    def worktree(self, name, ref, merge=None):
        wt = self.root / name
        git(self.repo, "worktree", "add", "-q", "--detach", str(wt), ref)
        if merge:
            git(wt, "merge", "-q", "--no-edit", "-m", f"Join {merge}", merge)
        return wt

    def test_pinned_git_diff_variants_pass_on_head_main1_and_join_and_fail_when_family_edits_path(self):
        alone = self.worktree("alone", self.head2)
        bad_alone = self.worktree("bad-alone", self.bad2)
        joined = self.worktree("joined", self.head2, self.main1)
        bad_joined = self.worktree("bad-joined", self.bad2, self.main1)
        # Round 2 started on main1 (after order 002 landed), merging head1 and restoring main1's keep.py.
        on_main1 = self.worktree("on-main1", self.main1)
        git(on_main1, "merge", "-q", "--no-commit", "--no-ff", self.head1)
        (on_main1 / "keep.py").write_text(self.keep1, encoding="utf-8")
        git(on_main1, "add", "work.txt", "keep.py")
        git(on_main1, "commit", "-qm", "round 2 on main1 clean")
        bad_on_main1 = self.worktree("bad-on-main1", git(on_main1, "rev-parse", "HEAD"))
        commit(bad_on_main1, {"keep.py": self.keep1.replace("def one(): pass", "def one(): assert 3")}, "round 2 on main1 edits keep.py")

        variants = (
            ("full-sha", f"git diff --exit-code {self.main0} HEAD -- keep.py"),
            ("short-sha", f"git diff --exit-code {self.main0[:8]} HEAD -- keep.py"),
            ("parent-sha", f"git diff --quiet {self.head1}^ HEAD -- keep.py"),
            ("two-dot", f"git diff --exit-code {self.main0}..HEAD -- keep.py"),
            ("three-dot", f"git diff --exit-code {self.main0}...HEAD -- keep.py"),
            ("omitted-head", f"git diff --exit-code {self.main0} -- keep.py"),
            ("head-first", f"git diff --exit-code HEAD {self.main0} -- keep.py"),
            ("quoted-sha", f"git diff --exit-code '{self.main0}' HEAD -- keep.py"),
            ("head-caret-pipe", "git diff --numstat HEAD^ HEAD -- keep.py | awk '{ n += $1 + $2 } END { exit (n > 0) }'"),
            ("symbolic-main", "git diff --exit-code main HEAD -- keep.py"),
            ("strict-cmdsub", f'set -euo pipefail\ntest -z "$(git diff --name-only {self.main0} HEAD -- keep.py)"'),
            ("compound-and", f"test -f work.txt && git diff --exit-code {self.main0} HEAD -- keep.py"),
            ("if-negated", f"if ! git diff --quiet {self.main0} HEAD -- keep.py; then exit 1; fi"),
            ("git-c-and-diff-arg", f"git --no-pager -c core.quotepath=false diff --diff-filter AM --exit-code {self.main0} HEAD -- keep.py"),
        )
        fills = {"title": "Scope", "number": "001", "round": "2", "order": "orders/001-work.md",
                 "first": "orders/001-work.md", "head": self.head1, "door": ""}
        for routine in ("routines/fix.md", "routines/revise.md"):
            for name, cmd in variants:
                with self.subTest(routine=routine, variant=name):
                    finding = {"claim": "keep.py changed.", "command": cmd, "rule": "Leave keep.py alone.", "counts": True}
                    text = ceo_train.fix_text(self.repo, self.main0, routine, fills, [finding], "neon-high", "test -f work.txt\n")
                    block = ceo_orders.parse_order(text)[1]
                    for label, tree, want in (("alone", alone, 0), ("bad_alone", bad_alone, 1),
                                              ("on_main1", on_main1, 0), ("bad_on_main1", bad_on_main1, 1)):
                        code, said = run_check(self.repo, tree, block)
                        self.assertEqual(code, want, f"{label}: {said}")
                        if want:
                            self.assertIn("finding 1 of the review still holds", said)
                    for label, tree, want in (("joined", joined, 0), ("bad_joined", bad_joined, 1)):
                        code, said = run_door(self.repo, tree, self.main1, git(tree, "rev-parse", "HEAD"), block)
                        self.assertEqual(code, want, f"{label}: {said}")
                        if want:
                            self.assertIn("finding 1 of the review still holds", said)

    def test_door_check_scopes_legacy_blocks_directly_including_ansi_c_fenced_checks(self):
        joined = self.worktree("joined-legacy", self.head2, self.main1)
        bad_joined = self.worktree("bad-legacy", self.head2, self.main1)
        commit(bad_joined, {"keep.py": self.keep1.replace("def one(): pass", "def one(): assert 9")}, "bad edit after join")
        fenced_cmd = f"cat <<'E' >/dev/null\n```bash\nhi\n```\nE\ngit diff --exit-code {self.main0} HEAD -- keep.py"
        legacy = (
            f"git merge-base --is-ancestor {self.head2} HEAD || {{ echo \"the run's head {self.head2} is not merged into this head\"; exit 1; }}\n"
            f"bash -c {ceo_scope.bash_quote(fenced_cmd)} || {{ echo \"finding 1 of the review still holds\"; exit 1; }}\n"
            f"git merge-base --is-ancestor {self.head1} HEAD || {{ echo \"the run's head {self.head1} is not merged into this head\"; exit 1; }}\n"
            f"bash -c 'git diff --exit-code {self.main0} HEAD -- keep.py' || {{ echo \"finding 2 of the review still holds\"; exit 1; }}\n"
            "test -f work.txt\n"
        )
        self.assertIn("$'cat", legacy)
        code, said = run_door(self.repo, joined, self.main1, git(joined, "rev-parse", "HEAD"), legacy)
        self.assertEqual(code, 0, said)
        code, said = run_door(self.repo, bad_joined, self.main1, git(bad_joined, "rev-parse", "HEAD"), legacy)
        self.assertEqual(code, 1, said)
        self.assertIn("finding 1 of the review still holds", said)
        deeper = legacy.replace(f"bash -c {ceo_scope.bash_quote(fenced_cmd)}", "bash -c 'test -f work.txt'")
        self.assertEqual(run_door(self.repo, joined, self.main1, git(joined, "rev-parse", "HEAD"), deeper)[0], 0)
        code, said = run_door(self.repo, bad_joined, self.main1, git(bad_joined, "rev-parse", "HEAD"), deeper)
        self.assertEqual(code, 1, said)
        self.assertIn("finding 2 of the review still holds", said)

    def test_joining_and_rebuilding_scope_inherited_legacy_pins(self):
        (self.repo / ".ceo").mkdir(exist_ok=True)
        (self.repo / "orders").mkdir()
        legacy_block = (
            f"git merge-base --is-ancestor {self.head1} HEAD || {{ echo \"the run's head {self.head1} is not merged into this head\"; exit 1; }}\n"
            f"bash -c 'git diff --exit-code {self.main0} HEAD -- keep.py' || {{ echo \"finding 1 of the review still holds\"; exit 1; }}\n"
            "test -f work.txt\n"
        )
        order_md = f"# Work\n\n## Goal\nDo work.\n\n## Done when\n```bash\n{legacy_block}```\n\n## Not asked\nMore.\n"
        base = commit(self.repo, {"orders/001-work.md": order_md}, "file legacy order")
        row = {"round": 1, "text": order_md}
        join_writes = ceo_door.joining(self.repo, {"order": "orders/001-work.md", "head": self.head2, "conflicts": ["work.txt"]}, row)(base)[0]
        join_block = ceo_orders.parse_order(next(iter(join_writes.values())))[1]
        self.assertIn("CEO_ORDER_BASE", join_block)
        # Rebuilding (when a carried parent ended cut): check the carried pin is scoped in the rebuilt order too.
        (self.repo / "orders/009-parent.md").write_text("# Parent\n\n## Goal\nP.\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nN.\n")
        (self.repo / "orders/009-parent.cut").write_text("cut.\n")
        base2 = commit(self.repo, {"orders/009-parent.md": (self.repo / "orders/009-parent.md").read_text(),
                                   "orders/009-parent.cut": "cut.\n"}, "cut parent")
        rebuild_writes = ceo_train.rebuilding(self.repo, {"order": "orders/001-work.md", "head": self.head2,
                                                          "carries": {"order": "orders/009-parent.md", "head": self.head1}}, row)(base2)[0]
        rebuild_block = ceo_orders.parse_order(next(iter(rebuild_writes.values())))[1]
        self.assertIn("CEO_ORDER_BASE", rebuild_block)

    def test_unmerged_carried_parent_hash_pin_is_not_rewound_to_older_main(self):
        git(self.repo, "switch", "-qc", "order/parent", self.main0)
        parent_head = commit(self.repo, {"keep.py": "def one(): return 'parent'\n"}, "parent edits keep.py")
        git(self.repo, "switch", "-qc", "order/child-1", parent_head)
        child1 = commit(self.repo, {"work.txt": "child\n", "keep.py": "def one(): return 'wrong'\n"}, "child breaks keep.py")
        git(self.repo, "switch", "-qc", "order/child-2", child1)
        child2 = commit(self.repo, {"keep.py": "def one(): return 'parent'\n"}, "child restores parent keep.py")
        git(self.repo, "switch", "-q", "main")
        fills = {"title": "Child", "number": "010", "round": "2", "order": "orders/010-child.md",
                 "first": "orders/010-child.md", "head": child1, "door": ""}
        finding = {"claim": "keep.py differs from parent.", "command": f"git diff --exit-code {parent_head} HEAD -- keep.py", "counts": True}
        block = ceo_orders.parse_order(ceo_train.fix_text(self.repo, self.main0, "routines/fix.md", fills, [finding], "", "test -f work.txt\n"))[1]
        clean = self.worktree("child-clean", child2)
        dirty = self.worktree("child-dirty", child1)
        self.assertEqual(run_check(self.repo, clean, block)[0], 0)
        self.assertEqual(run_check(self.repo, dirty, block)[0], 1)

    def test_multi_rider_train_scopes_pinned_finding_to_rider_base(self):
        # Rider A edits keep.py; Rider B (head2) does not edit keep.py, and carries a pinned finding on keep.py.
        git(self.repo, "switch", "-qc", "order/rider-a", self.main1)
        rider_a = commit(self.repo, {"keep.py": self.keep1 + "def twelve(): pass\n"}, "rider A edits keep.py")
        git(self.repo, "switch", "-q", "main")
        train = self.worktree("train", self.head2, self.main1)
        after_b = git(train, "rev-parse", "HEAD")
        git(train, "merge", "-q", "--no-edit", "-m", "Join rider A", rider_a)
        bad_train = self.worktree("bad-train", self.bad2, self.main1)
        bad_after = git(bad_train, "rev-parse", "HEAD")
        # Rider A edits another line so rider B's bad edit merges cleanly.
        git(self.repo, "switch", "-qc", "order/rider-a2", self.main1)
        rider_a2 = commit(self.repo, {"other.txt": "rider a\n"}, "rider A2")
        git(self.repo, "switch", "-q", "main")
        git(bad_train, "merge", "-q", "--no-edit", "-m", "Join rider A2", rider_a2)
        fills = {"title": "Rider B", "number": "001", "round": "2", "order": "orders/001-work.md",
                 "first": "orders/001-work.md", "head": self.head1, "door": ""}
        finding = {"claim": "keep.py changed.", "command": f"git diff --exit-code {self.main0} HEAD -- keep.py", "counts": True}
        block = ceo_orders.parse_order(ceo_train.fix_text(self.repo, self.main0, "routines/fix.md", fills, [finding], "", "test -f work.txt\n"))[1]
        # Rider B was joined between prev=main1 and after=after_b, before rider A joined on top.
        code, said = run_door(self.repo, train, self.main1, after_b, block)
        self.assertEqual(code, 0, said)
        code, said = run_door(self.repo, bad_train, self.main1, bad_after, block)
        self.assertEqual(code, 1, said)
        self.assertIn("finding 1 of the review still holds", said)

    def test_non_target_diffs_and_own_done_when_stay_untouched_and_scoping_is_idempotent(self):
        sha1, sha2 = self.main0, self.head1
        untouched = (
            f"git diff --exit-code {sha1} {sha2} -- keep.py",
            f"git diff --exit-code {sha1} {sha2} keep.py",
            f"git diff --exit-code {sha1} {sha2}",
            f"git diff --exit-code {sha1}..{sha2} -- keep.py",
            f"git diff --no-index {sha1} keep.py",
            f"git -C /tmp/other diff --exit-code {sha1} HEAD -- keep.py",
            f"GIT_DIR=/tmp/.git git diff --exit-code {sha1} HEAD -- keep.py",
            f"env GIT_WORK_TREE=/tmp git diff --exit-code {sha1} HEAD -- keep.py",
            "cd /tmp && git diff --exit-code HEAD^ HEAD -- keep.py",
            'cd /tmp; out="$(git diff --exit-code HEAD^ HEAD -- keep.py)"',
            f"grep -q 'git diff --exit-code {sha1} HEAD -- keep.py' file.txt",
            f"cat <<'PY'\ngit diff --exit-code {sha1} HEAD -- keep.py\nPY",
            'git diff --exit-code "${CEO_ORDER_BASE:-}" HEAD -- keep.py',
            'pin=abc; git diff --exit-code "$pin" HEAD -- keep.py',
            f'if true; then base={sha1}; else base={sha2}; fi; git diff --exit-code "$base" HEAD -- keep.py',
            f"git diff -S {sha1} --exit-code HEAD -- keep.py",
            f"git diff --exit-code -- {sha1}",
            "'unterminated",
            '"unterminated $(git diff',
        )
        for cmd in untouched:
            with self.subTest(untouched=cmd):
                self.assertEqual(ceo_scope.scope_command(cmd), cmd)

        # Subshell cd does not suppress scoping of a following git diff, including inside a case branch.
        for cmd in (
            f"(cd /tmp && true) && git diff --exit-code {sha1} HEAD -- keep.py",
            f'case x in a) (cd /tmp && true) && git diff --exit-code {sha1} HEAD -- keep.py ;; esac',
        ):
            with self.subTest(scoped=cmd):
                once = ceo_scope.scope_command(cmd)
                self.assertIn("CEO_ORDER_BASE", once)
                self.assertEqual(ceo_scope.scope_command(once), once)

        # Original order's own done-when (e.g. bug-fix repro pin) is never modified by scope_block.
        own = f"set -e\nbash bugs/229/repro.sh\ngit diff --quiet {sha1} -- bugs/229/repro.sh\n"
        block = (
            f"git merge-base --is-ancestor {self.head1} HEAD || {{ echo \"the run's head {self.head1} is not merged into this head\"; exit 1; }}\n"
            f"bash -c 'git diff --exit-code {sha1} HEAD -- keep.py' || {{ echo \"finding 1 of the review still holds\"; exit 1; }}\n"
            + own
        )
        scoped = ceo_scope.scope_block(block)
        self.assertTrue(scoped.endswith(own), scoped)
        self.assertEqual(ceo_scope.scope_block(scoped), scoped)

        # A finding that creates a scratch git repo and runs git diff HEAD^ HEAD still works with CEO_ORDER_BASE exported.
        scratch_cmd = (
            "set -e\nd=$(mktemp -d)\ntrap 'rm -rf \"$d\"' EXIT\n"
            "git init -q -b main \"$d\"\ncd \"$d\"\n"
            "printf 'a\\n' > f && git add f && git commit -qm c1\n"
            "printf 'b\\n' > f && git add f && git commit -qm c2\n"
            "! git diff --exit-code HEAD^ HEAD -- f\n"
        )
        self.assertEqual(ceo_scope.scope_command(scratch_cmd), scratch_cmd)
        joined = self.worktree("scratch-door", self.head2, self.main1)
        code, said = run_door(self.repo, joined, self.main1, git(joined, "rev-parse", "HEAD"),
                              f"bash -c {ceo_scope.bash_quote(scratch_cmd)} || {{ echo \"finding 1 of the review still holds\"; exit 1; }}\n")
        self.assertEqual(code, 0, said)

    def test_carried_commands_from_the_records_are_scoped_accepted_or_refused(self):
        sha = self.main0
        diff = f"git diff --exit-code {sha} HEAD -- keep.py"
        scoped = (  # the first five as orders 475, 503, 781 and the book carried them, then the site project's
            diff,
            f"git diff --numstat {sha}^ HEAD -- keep.py work.txt | awk '{{ lines += $1 - $2 }} END {{ print lines \" net\"; exit (lines > 24) }}'",
            "git diff --numstat HEAD^ HEAD | awk '{ lines += $1 - $2 } END { exit (lines >= 300) }'",
            f"git diff --exit-code {sha[:8]} HEAD -- keep.py",
            "git diff --numstat HEAD^ HEAD -- keep.py | awk '$1 > 10 { print $1 \" added lines in \" $3; exit 1 }'",
            f"git diff --no-ext-diff --no-color --unified=0 {sha} HEAD -- keep.py | awk '/^\\+.*x/ {{ c = 1 }} END {{ exit c }}'",
            f'base={sha}; git diff --exit-code "$base" HEAD -- keep.py',
            f'base={sha}; git diff --exit-code "${{base}}"...HEAD -- keep.py',
            f"cat <<'A B'\nit's\nA B\n{diff}", f"echo $((1<<2))\n{diff}", f"cd app && {diff}",
        )
        for cmd in scoped:
            with self.subTest(scoped=cmd):
                once = ceo_scope.scope_command(cmd)
                self.assertEqual(once.count("b=${CEO_ORDER_BASE:-}; "), 1)
                self.assertEqual(ceo_scope.scope_command(once), once)
                ceo_scope.check_carried(once)
                self.assertRaises(Refused, ceo_scope.check_carried, cmd)
        refused = (  # the first two as orders 810 and 813 carried them
            "pin=$(awk '$1 == \"git\" && $2 == \"diff\" {print $4}' orders/799-fix.md) && test -n \"$pin\" && "
            'git diff --exit-code "$pin" HEAD -- keep.py',
            'ref=origin/main; git rev-parse -q --verify "$ref^{commit}" >/dev/null || ref=main; '
            'base=$(git merge-base "$ref" HEAD) || exit 1; git diff --exit-code "$base" HEAD -- keep.py',
            f"unset CEO_ORDER_BASE\n{diff}", f"env -u CEO_ORDER_BASE {diff}", f"CEO_ORDER_BASE= {diff}", f"env -i {diff}",
            f"bash -c '{diff}'", f'eval "{diff}"', f"bash <<'E'\n{diff}\nE", f"x=`{diff}`", f"timeout 9 {diff}",
            f'"$tool" diff {sha} HEAD', f"git diff {sha} keep.py", f"git diff {sha}:keep.py HEAD:keep.py", f"git diff {sha}^!",
            f'if true; then base={sha}; fi; git diff "$base" HEAD', f'base={sha}; read base; git diff "$base" HEAD',
            f'base={sha}; base=main; git diff "$base" HEAD', f'a=({sha} HEAD); git diff "${{a[@]}}"',
            f'cd "$where"; {diff}', f"cd ..; {diff}", f"true && cd /tmp; {diff}", f"git init -q new; cd new; {diff}",
            "(" * 3000 + diff,
        )
        for cmd in refused:
            with self.subTest(refused=cmd[:200]):
                self.assertRaises(Refused, ceo_scope.check_carried, ceo_scope.scope_command(cmd))
        accepted = (
            "test -f work.txt", "git diff --check", 'git diff --exit-code HEAD -- "$f"', f"git diff {sha} {self.head1} -- keep.py",
            f'git diff --exit-code "${{CEO_ORDER_BASE:-{sha}}}" HEAD -- keep.py', f"grep -q 'git diff {sha} HEAD' work.txt",
            'd=$(mktemp -d) && git init -q "$d" && cd "$d" && git diff --exit-code HEAD^ HEAD',
            f"bash -s <<'E'\ngrep -q 'git diff {sha} HEAD' work.txt\nE",
        )
        for cmd in accepted:
            with self.subTest(accepted=cmd):
                self.assertEqual(ceo_scope.scope_command(cmd), cmd)
                ceo_scope.check_carried(cmd)


if __name__ == "__main__":
    unittest.main()
