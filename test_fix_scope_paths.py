"""Rule-family tests for shell-expanded inferred-path diffs and same-repo git options/dirs."""
import subprocess
import unittest

from ceo_base import Refused
import ceo_orders
import ceo_scope
import ceo_train
import test_fix_scope
from test_fix_scope import commit, git, run_check, run_door


class FixScopePaths(unittest.TestCase):
    setUp = test_fix_scope.FixScope.setUp
    worktree = test_fix_scope.FixScope.worktree

    def _fills(self):
        return {"title": "Scope", "number": "001", "round": "2", "order": "orders/001-work.md",
                "first": "orders/001-work.md", "head": self.head1, "door": ""}

    def test_previously_filed_shell_expanded_inferred_path_diffs_survive_deleted_paths(self):
        # Exact round-2 (a183ecfb) scoped body stored in orders before shell-expanded tail disambiguation existed.
        r2_body = (
            'b=${CEO_ORDER_BASE:-}; [ -n "$b" ] && git merge-base --is-ancestor "$b" HEAD 2>/dev/null || '
            '{ b=$(git merge-base refs/remotes/origin/main HEAD 2>/dev/null || :); '
            'm=$(git merge-base refs/heads/main HEAD 2>/dev/null || :); '
            'if [ -n "$m" ] && { [ -z "$b" ] || git merge-base --is-ancestor "$b" "$m" 2>/dev/null; }; then b="$m"; fi; '
            f'[ -n "$b" ] && [ "$b" != "$(git rev-parse HEAD 2>/dev/null || :)" ] && git merge-base --is-ancestor "{self.main0}" "$b" 2>/dev/null || b="{self.main0}"; }}; '
            'printf %s "$b"'
        )
        r2 = f'"$({r2_body})"'
        before_delete = self.worktree("exp-before-del", self.head2)
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "rm", "-q", "--", "keep.py")
        git(self.repo, "commit", "-qm", "Delete unrelated keep.py on main")
        main_del = git(self.repo, "rev-parse", "HEAD")
        joined = self.worktree("exp-del-joined", self.head2, main_del)
        self.assertFalse((joined / "keep.py").exists())
        bad_joined = self.worktree("exp-del-bad-joined", git(joined, "rev-parse", "HEAD"))
        commit(bad_joined, {"keep.py": "def one(): assert 21\n"}, "Family recreates deleted keep.py")
        round_two = self.worktree("exp-del-worker", main_del, self.head2)
        bad_round_two = self.worktree("exp-del-bad-worker", git(round_two, "rev-parse", "HEAD"))
        commit(bad_round_two, {"keep.py": "def one(): assert 22\n"}, "Worker recreates deleted keep.py")

        filed_variants = (
            ("array-deleted-first", f'paths=(keep.py ceo.toml)\ngit diff --exit-code {r2} HEAD "${{paths[@]}}"'),
            ("array-present-first", f'paths=(ceo.toml keep.py)\ngit diff --exit-code {r2} HEAD "${{paths[@]}}"'),
            ("array-head-first", f'paths=(keep.py ceo.toml)\ngit diff --exit-code HEAD {r2} "${{paths[@]}}"'),
            ("array-two-dot-range", f'paths=(keep.py ceo.toml)\ngit diff --exit-code {r2}..HEAD "${{paths[@]}}"'),
            ("positional-params", f'set -- keep.py ceo.toml\ngit diff --exit-code {r2} HEAD "$@"'),
            ("unquoted-word-split", f'files="keep.py ceo.toml"\ngit diff --exit-code {r2} HEAD $files'),
            ("array-with-opt", f'paths=(--stat keep.py ceo.toml)\ngit diff --exit-code {r2} HEAD "${{paths[@]}}"'),
            ("array-with-dashdash", f'paths=(-- keep.py ceo.toml)\ngit diff --exit-code {r2} HEAD "${{paths[@]}}"'),
            ("dyn-opt-before-deleted", f'opt=--stat\ngit diff --exit-code {r2} HEAD "$opt" keep.py'),
            ("self-assigned-single-rev-array",
             f'CEO_ORDER_BASE={r2}\npaths=(keep.py ceo.toml)\ngit diff --exit-code "$CEO_ORDER_BASE" "${{paths[@]}}"'),
            ("fn-positional-params",
             f'check() {{ git diff --exit-code {r2} HEAD "$@"; }}\ncheck keep.py ceo.toml'),
        )
        for name, cmd in filed_variants:
            with self.subTest(variant=name):
                block = (
                    f"git merge-base --is-ancestor {self.head1} HEAD || {{ echo \"the run's head {self.head1} is not merged into this head\"; exit 1; }}\n"
                    f"bash -c {ceo_scope.bash_quote(cmd)} || {{ echo \"finding 1 of the review still holds\"; exit 1; }}\n"
                    "test -f work.txt\n"
                )
                upgraded = ceo_scope.scope_block(block)
                self.assertEqual(ceo_scope.scope_block(upgraded), upgraded)
                self.assertEqual(run_check(self.repo, before_delete, block)[0], 0)
                self.assertEqual(run_check(self.repo, round_two, block)[0], 0)
                code, said = run_check(self.repo, bad_round_two, block)
                self.assertEqual(code, 1, said)
                self.assertIn("finding 1 of the review still holds", said)
                code, said = run_door(self.repo, joined, main_del, git(joined, "rev-parse", "HEAD"), block)
                self.assertEqual(code, 0, said)
                code, said = run_door(self.repo, bad_joined, main_del, git(bad_joined, "rev-parse", "HEAD"), block)
                self.assertEqual(code, 1, said)
                self.assertIn("finding 1 of the review still holds", said)

        # Command substitution in the path tail must be evaluated exactly once (not re-run to probe tree-ish).
        once_mark = self.root / "cmdsub-runs"
        once_cmd = (
            f'emit() {{ printf x >> {once_mark}; printf "keep.py\\nceo.toml\\n"; }}\n'
            f'git diff --exit-code {r2} HEAD $(emit)'
        )
        once_block = (
            f"git merge-base --is-ancestor {self.head1} HEAD || {{ echo \"the run's head {self.head1} is not merged into this head\"; exit 1; }}\n"
            f"bash -c {ceo_scope.bash_quote(once_cmd)} || {{ echo \"finding 1 of the review still holds\"; exit 1; }}\n"
            "test -f work.txt\n"
        )
        code, said = run_door(self.repo, joined, main_del, git(joined, "rev-parse", "HEAD"), once_block)
        self.assertEqual(code, 0, said)
        self.assertEqual(once_mark.read_text(encoding="utf-8"), "x")

        # Newly filed array-expanded diffs are also accepted, scoped, idempotent, and survive path deletion.
        fresh_cmd = f'paths=(keep.py ceo.toml)\ngit diff --exit-code {self.main0} HEAD "${{paths[@]}}"'
        finding = {"claim": "Round 1 changed keep.py.", "command": fresh_cmd, "rule": "Leave keep.py alone.", "counts": True}
        fresh_block = ceo_orders.parse_order(
            ceo_train.fix_text(self.repo, main_del, "routines/fix.md", self._fills(), [finding], "", "test -f work.txt\n")
        )[1]
        self.assertEqual(ceo_scope.scope_block(fresh_block), fresh_block)
        self.assertEqual(run_check(self.repo, round_two, fresh_block)[0], 0)
        self.assertEqual(run_check(self.repo, bad_round_two, fresh_block)[0], 1)
        self.assertEqual(run_door(self.repo, joined, main_del, git(joined, "rev-parse", "HEAD"), fresh_block)[0], 0)
        self.assertEqual(run_door(self.repo, bad_joined, main_del, git(bad_joined, "rev-parse", "HEAD"), fresh_block)[0], 1)

    def test_same_repo_git_options_and_dirs_refuse_unfollowable_bases_and_scope_followable_ones(self):
        bad = self.worktree("repoopt-bad", self.head1)
        pin_head = f'old_base={self.main0}\nbase="${{CEO_ORDER_BASE:="$old_base"}}"\n'
        probe2 = pin_head + 'git -C . diff --exit-code "$base" HEAD -- keep.py'
        env = {k: v for k, v in self.env.items() if k != "CEO_ORDER_BASE"}
        raw = subprocess.run(["bash", "-c", probe2], cwd=bad, env=env, capture_output=True, text=True)
        self.assertEqual(raw.returncode, 1)
        self.assertIn("+def one(): assert 1", raw.stdout)

        unfollowable = (
            ("git-C-dot", probe2),
            ("git-C-dot-slash", pin_head + 'git -C ./ diff --exit-code "$base" HEAD -- keep.py'),
            ("git-C-empty", pin_head + 'git -C "" diff --exit-code "$base" HEAD -- keep.py'),
            ("git-C-PWD", pin_head + 'git -C "$PWD" diff --exit-code "$base" HEAD -- keep.py'),
            ("git-C-pwd-sub", pin_head + 'git -C "$(pwd)" diff --exit-code "$base" HEAD -- keep.py'),
            ("git-C-toplevel", pin_head + 'git -C "$(git rev-parse --show-toplevel)" diff --exit-code "$base" HEAD -- keep.py'),
            ("git-C-relative-subdir", pin_head + 'git -C sub diff --exit-code "$base" HEAD -- ../keep.py'),
            ("git-C-unknown-dyn", pin_head + 'd=$(printf .)\ngit -C "$d" diff --exit-code "$base" HEAD -- keep.py'),
            ("git-work-tree-dot", pin_head + 'git --work-tree=. diff --exit-code "$base" HEAD -- keep.py'),
            ("git-git-dir-dotgit", pin_head + 'git --git-dir=.git diff --exit-code "$base" HEAD -- keep.py'),
            ("env-GIT_DIR-dotgit", pin_head + 'GIT_DIR=.git git diff --exit-code "$base" HEAD -- keep.py'),
            ("env-GIT_WORK_TREE-dot", pin_head + 'GIT_WORK_TREE=. git diff --exit-code "$base" HEAD -- keep.py'),
            ("env-unset-GIT_DIR-override", pin_head + 'GIT_DIR=/tmp/.git env -u GIT_DIR git diff --exit-code "$base" HEAD -- keep.py'),
            ("git-work-tree-overrides-env", pin_head + 'GIT_WORK_TREE=/tmp git --work-tree=. diff --exit-code "$base" HEAD -- keep.py'),
            ("cd-dot", pin_head + 'cd . && git diff --exit-code "$base" HEAD -- keep.py'),
            ("env-C-dot", pin_head + 'env -C . git diff --exit-code "$base" HEAD -- keep.py'),
            ("command-p-git-C-dot", pin_head + 'command -p git -C . diff --exit-code "$base" HEAD -- keep.py'),
            ("abs-usr-bin-git", pin_head + '/usr/bin/git -C . diff --exit-code "$base" HEAD -- keep.py'),
            ("cond-cd-then-diff", pin_head + 'if false; then cd /tmp; fi\ngit diff --exit-code "$base" HEAD -- keep.py'),
            ("pushd-popd-diff", pin_head + 'pushd /tmp >/dev/null && popd >/dev/null && git diff --exit-code "$base" HEAD -- keep.py'),
            ("saved-PWD-after-cd", pin_head + 'orig="$PWD"; cd /tmp; git -C "$orig" diff --exit-code "$base" HEAD -- keep.py'),
            ("array-assigned-base", f'base=({self.main0})\ngit diff --exit-code "$base" HEAD -- keep.py'),
            ("plus-assign-base", f'base={self.main0[:4]}\nbase+={self.main0[4:]}\ngit diff --exit-code "$base" HEAD -- keep.py'),
            ("dyn-git-opt-var", pin_head + 'opt=-C\ngit "$opt" . diff --exit-code "$base" HEAD -- keep.py'),
            ("function-kw-diff", pin_head + 'function chk { git -C . diff --exit-code "$base" HEAD -- keep.py; }\nchk'),
        )
        for routine in ("routines/fix.md", "routines/revise.md"):
            for name, cmd in unfollowable:
                with self.subTest(routine=routine, refuse=name):
                    finding = {"claim": "Round 1 changed keep.py.", "command": cmd, "rule": "Leave keep.py alone.", "counts": True}
                    with self.assertRaises(Refused):
                        ceo_train.fix_text(self.repo, self.main1, routine, self._fills(), [finding], "", "test -f work.txt\n")

        # Followable bases with same-repo git options/dirs are scoped cleanly and judge only the family's change.
        alone = self.worktree("repoopt-alone", self.head2)
        bad_alone = self.worktree("repoopt-bad-alone", self.bad2)
        joined = self.worktree("repoopt-joined", self.head2, self.main1)
        bad_joined = self.worktree("repoopt-bad-joined", self.bad2, self.main1)
        round_two = self.worktree("repoopt-on-main1", self.main1, self.head2)
        bad_round_two = self.worktree("repoopt-bad-on-main1", git(round_two, "rev-parse", "HEAD"))
        commit(bad_round_two, {"keep.py": self.keep1.replace("def one(): pass", "def one(): assert 23")}, "dirty keep.py")

        followable = (
            ("git-C-dot", f"git -C . diff --exit-code {self.main0} HEAD -- keep.py"),
            ("git-C-PWD", f'git -C "$PWD" diff --exit-code {self.main0} HEAD -- keep.py'),
            ("git-C-toplevel", f'git -C "$(git rev-parse --show-toplevel)" diff --exit-code {self.main0} HEAD -- keep.py'),
            ("git-C-dot-unquoted-var-fb",
             f'old_base={self.main0}\nbase="${{CEO_ORDER_BASE:-$old_base}}"\n'
             'git -C . diff --exit-code "$base" HEAD -- keep.py'),
            ("cd-dot-pin", f"cd . && git diff --exit-code {self.main0} HEAD -- keep.py"),
            ("git-work-tree-dot", f"git --work-tree=. diff --exit-code {self.main0} HEAD -- keep.py"),
        )
        for name, cmd in followable:
            with self.subTest(scope=name):
                once = ceo_scope.scope_command(cmd)
                self.assertIn("CEO_ORDER_BASE", once)
                self.assertEqual(ceo_scope.scope_command(once), once)
                finding = {"claim": "Round 1 changed keep.py.", "command": cmd, "rule": "Leave keep.py alone.", "counts": True}
                block = ceo_orders.parse_order(
                    ceo_train.fix_text(self.repo, self.main1, "routines/fix.md", self._fills(), [finding], "", "test -f work.txt\n")
                )[1]
                for label, tree, want in (("alone", alone, 0), ("bad_alone", bad_alone, 1),
                                          ("round_two", round_two, 0), ("bad_round_two", bad_round_two, 1)):
                    code, said = run_check(self.repo, tree, block)
                    self.assertEqual(code, want, f"{label}: {said}")
                for label, tree, want in (("joined", joined, 0), ("bad_joined", bad_joined, 1)):
                    code, said = run_door(self.repo, tree, self.main1, git(tree, "rev-parse", "HEAD"), block)
                    self.assertEqual(code, want, f"{label}: {said}")

        # Controls: scratch repositories created via mktemp/git init or explicit external paths stay untouched and accepted.
        scratch_cases = (
            f"git -C /tmp/other diff --exit-code {self.main0} HEAD -- keep.py",
            f"git -C ../other diff --exit-code {self.main0} HEAD -- keep.py",
            'd=$(mktemp -d)\ngit init -q -b main "$d"\ngit -C "$d" diff --exit-code HEAD^ HEAD -- f',
            'git init -q -b main sub\ngit -C sub diff --exit-code HEAD^ HEAD -- f',
            'd=$(python3 -c "import tempfile; print(tempfile.mkdtemp())")\ncd "$d"\ngit init -q -b main\ngit diff --exit-code HEAD^ HEAD -- f',
        )
        for cmd in scratch_cases:
            with self.subTest(scratch=cmd):
                self.assertEqual(ceo_scope.scope_command(cmd), cmd)
                finding = {"claim": "Scratch diff.", "command": cmd, "counts": True}
                order = ceo_train.fix_text(self.repo, self.main1, "routines/fix.md", self._fills(), [finding], "", "test -f work.txt\n")
                self.assertIn("git", ceo_orders.parse_order(order)[1])


if __name__ == "__main__":
    unittest.main()
