"""Edge tests for carried-diff scoping: base assignment preservation, deleted inferred paths, and fallback bases."""
import subprocess
import unittest

from ceo_base import Refused
import ceo_orders
import ceo_scope
import ceo_train
import test_fix_scope
from test_fix_scope import commit, git, run_check, run_door


class FixScopeEdges(unittest.TestCase):
    setUp = test_fix_scope.FixScope.setUp
    worktree = test_fix_scope.FixScope.worktree

    def _fills(self):
        return {"title": "Scope", "number": "001", "round": "2", "order": "orders/001-work.md",
                "first": "orders/001-work.md", "head": self.head1, "door": ""}

    def _check_all(self, cmd, trees, doors, routine="routines/fix.md", base=None):
        once = ceo_scope.scope_command(cmd)
        self.assertEqual(ceo_scope.scope_command(once), once)
        finding = {"claim": "Round 1 changed keep.py.", "command": cmd, "rule": "Leave keep.py alone.", "counts": True}
        text = ceo_train.fix_text(self.repo, base or self.main1, routine, self._fills(), [finding], "", "test -f work.txt\n")
        block = ceo_orders.parse_order(text)[1]
        self.assertEqual(ceo_scope.scope_block(block), block)
        for label, tree, want in trees:
            code, said = run_check(self.repo, tree, block)
            self.assertEqual(code, want, f"{label}: {said}")
            if want:
                self.assertIn("finding 1 of the review still holds", said)
        for label, tree, main, want in doors:
            code, said = run_door(self.repo, tree, main, git(tree, "rev-parse", "HEAD"), block)
            self.assertEqual(code, want, f"{label}: {said}")
            if want:
                self.assertIn("finding 1 of the review still holds", said)

    def test_assignment_fallback_preserves_ceo_order_base_for_following_commands(self):
        alone = self.worktree("assign-alone", self.head2)
        bad_alone = self.worktree("assign-bad-alone", self.bad2)
        joined = self.worktree("assign-joined", self.head2, self.main1)
        bad_joined = self.worktree("assign-bad-joined", self.bad2, self.main1)
        round_two = self.worktree("assign-on-main1", self.main1, self.head2)
        bad_round_two = self.worktree("assign-bad-on-main1", git(round_two, "rev-parse", "HEAD"))
        commit(bad_round_two, {"keep.py": self.keep1.replace("def one(): pass", "def one(): assert 6")}, "dirty keep.py")

        trees = (("alone", alone, 0), ("bad_alone", bad_alone, 1),
                 ("round_two", round_two, 0), ("bad_round_two", bad_round_two, 1))
        doors = (("joined", joined, self.main1, 0), ("bad_joined", bad_joined, self.main1, 1))
        variants = (
            ("colon-eq-cat-file",
             f'set -eu\ngit diff --quiet "${{CEO_ORDER_BASE:={self.main0}}}" HEAD -- keep.py\n'
             f'git cat-file -e "$CEO_ORDER_BASE:keep.py"'),
            ("eq-only-cat-file",
             f'set -eu\ngit diff --quiet "${{CEO_ORDER_BASE={self.main0}}}" HEAD -- keep.py\n'
             f'git cat-file -e "$CEO_ORDER_BASE:keep.py"'),
            ("unquoted-assign-cat-file",
             f'set -eu\ngit diff --quiet ${{CEO_ORDER_BASE:={self.main0}}} HEAD -- keep.py\n'
             f'git cat-file -e "$CEO_ORDER_BASE:keep.py"'),
            ("range-assign-cat-file",
             f'set -eu\ngit diff --quiet "${{CEO_ORDER_BASE:={self.main0}}}..HEAD" -- keep.py\n'
             f'git cat-file -e "$CEO_ORDER_BASE:keep.py"'),
            ("blob-assign-cat-file",
             f'set -eu\ngit diff --quiet "${{CEO_ORDER_BASE:={self.main0}}}:keep.py" HEAD:keep.py\n'
             f'git cat-file -e "$CEO_ORDER_BASE:keep.py"'),
            ("ref-assign-verify",
             'set -eu\ngit diff --quiet "${CEO_ORDER_BASE:=HEAD^}" HEAD -- keep.py\n'
             'git cat-file -e "$CEO_ORDER_BASE:keep.py"'),
            ("two-diffs-reusing-assigned-base",
             f'set -eu\ngit diff --quiet "${{CEO_ORDER_BASE:={self.main0}}}" HEAD -- keep.py\n'
             f'git diff --quiet "$CEO_ORDER_BASE" HEAD -- keep.py'),
            ("ceo-base-var-assign-cat-file",
             f'set -eu\nbase="${{CEO_ORDER_BASE:-}}"\n'
             f'git diff --quiet "${{base:={self.main0}}}" HEAD -- keep.py\n'
             f'git cat-file -e "$base:keep.py"'),
            ("head-first-assign-cat-file",
             f'set -eu\ngit diff --quiet HEAD "${{CEO_ORDER_BASE:={self.main0}}}" -- keep.py\n'
             f'git cat-file -e "$CEO_ORDER_BASE:keep.py"'),
            ("if-negated-assign-cat-file",
             f'set -eu\nif ! git diff --quiet "${{CEO_ORDER_BASE:={self.main0}}}" HEAD -- keep.py; then exit 1; fi\n'
             f'git cat-file -e "$CEO_ORDER_BASE:keep.py"'),
        )
        for name, cmd in variants:
            with self.subTest(variant=name):
                self._check_all(cmd, trees, doors)

        # Confirm CEO_ORDER_BASE receives main1 (not stale main0) on round_two when initialized with :=.
        exact = (f'set -eu\ngit diff --quiet "${{CEO_ORDER_BASE:={self.main0}}}" HEAD -- keep.py\n'
                 f'test "$(git rev-parse "$CEO_ORDER_BASE")" = "{self.main1}"')
        self._check_all(exact, (("round_two", round_two, 0), ("bad_round_two", bad_round_two, 1)),
                        (("joined", joined, self.main1, 0),))

    def test_inferred_path_diffs_pass_when_main_deletes_checked_path(self):
        # Add a second file before main deletes keep.py so multi-path inferred diffs cover mixed present/deleted paths.
        git(self.repo, "switch", "-q", "main")
        (self.repo / "extra.py").write_text("def extra(): pass\n", encoding="utf-8")
        git(self.repo, "add", "--", "extra.py")
        git(self.repo, "rm", "-q", "--", "keep.py")
        git(self.repo, "commit", "-qm", "Delete keep.py and add extra.py on main")
        main_del = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "tag", "v1", self.head1)

        alone = self.worktree("del-alone", self.head2)
        bad_alone = self.worktree("del-bad-alone", self.bad2)
        joined = self.worktree("del-joined", self.head2, main_del)
        self.assertFalse((joined / "keep.py").exists())
        bad_joined = self.worktree("del-bad-joined", git(joined, "rev-parse", "HEAD"))
        commit(bad_joined, {"keep.py": "def one(): assert 7\n"}, "family recreates deleted keep.py")
        round_two = self.worktree("del-on-main", main_del, self.head2)
        self.assertFalse((round_two / "keep.py").exists())
        bad_round_two = self.worktree("del-bad-on-main", git(round_two, "rev-parse", "HEAD"))
        commit(bad_round_two, {"keep.py": "def one(): assert 8\n"}, "worker recreates deleted keep.py")

        trees = (("alone", alone, 0), ("bad_alone", bad_alone, 1),
                 ("round_two", round_two, 0), ("bad_round_two", bad_round_two, 1))
        doors = (("joined", joined, main_del, 0), ("bad_joined", bad_joined, main_del, 1))
        variants = (
            ("one-rev-inferred", f"git diff --exit-code {self.main0} keep.py"),
            ("head-after-inferred", f"git diff --exit-code {self.main0} HEAD keep.py"),
            ("head-first-inferred", f"git diff --exit-code HEAD {self.main0} keep.py"),
            ("two-dot-inferred", f"git diff --exit-code {self.main0}..HEAD keep.py"),
            ("three-dot-inferred", f"git diff --exit-code {self.main0}...HEAD keep.py"),
            ("cached-inferred", f"git diff --cached --exit-code {self.main0} keep.py"),
            ("ref-head-caret-inferred", "git diff --exit-code HEAD^ keep.py"),
            ("ref-main-inferred", "git diff --exit-code main keep.py"),
            ("var-path-inferred", f'f=keep.py; git diff --exit-code {self.main0} "$f"'),
            ("var-head-and-path-inferred", f'r=HEAD; git diff --exit-code {self.main0} "$r" keep.py'),
            ("base-fallback-inferred", f'git diff --exit-code "${{CEO_ORDER_BASE:-{self.main0}}}" keep.py'),
            ("base-assign-inferred", f'set -eu\ngit diff --exit-code "${{CEO_ORDER_BASE:={self.main0}}}" keep.py\ntest -n "$CEO_ORDER_BASE"'),
            ("stored-base-inferred", f'base="${{CEO_ORDER_BASE:={self.main0}}}"\ngit diff --exit-code "$base" keep.py'),
            ("ceo-base-self-assign-deleted", f'base="${{CEO_ORDER_BASE:-}}"\nbase="${{base:={self.main0}}}"\ngit diff --exit-code "$base" keep.py'),
            ("nested-base-fallback-deleted", f': "${{base:=${{CEO_ORDER_BASE:-{self.main0}}}}}"\ngit diff --exit-code "$base" keep.py'),
            ("multi-path-present-and-deleted", f"git diff --exit-code {self.main0} extra.py keep.py"),
            ("multi-path-deleted-and-present", f"git diff --exit-code {self.main0} keep.py extra.py"),
        )
        for name, cmd in variants:
            with self.subTest(variant=name):
                # Multi-path checks involving extra.py (which didn't exist on main0) only run against main_del trees.
                t = trees[2:] if "extra.py" in cmd else trees
                self._check_all(cmd, t, doors, base=main_del)

        # Direct legacy un-rescoped block with inferred path passes on deleted-file join and worker.
        legacy = (
            f"git merge-base --is-ancestor {self.head1} HEAD || {{ echo \"the run's head {self.head1} is not merged into this head\"; exit 1; }}\n"
            f"bash -c 'git diff --exit-code {self.main0} keep.py' || {{ echo \"finding 1 of the review still holds\"; exit 1; }}\n"
            "test -f work.txt\n"
        )
        self.assertEqual(run_check(self.repo, round_two, legacy)[0], 0)
        self.assertEqual(run_check(self.repo, bad_round_two, legacy)[0], 1)
        self.assertEqual(run_door(self.repo, joined, main_del, git(joined, "rev-parse", "HEAD"), legacy)[0], 0)
        self.assertEqual(run_door(self.repo, bad_joined, main_del, git(bad_joined, "rev-parse", "HEAD"), legacy)[0], 1)

        # Control: two-revision diff against tag v1 without `--` still compares main0 vs v1 (exits 1).
        tag_finding = {"claim": "main0 differs from v1.", "command": f"git diff --exit-code {self.main0} v1", "counts": True}
        tag_block = ceo_orders.parse_order(ceo_train.fix_text(self.repo, main_del, "routines/fix.md", self._fills(), [tag_finding], "", "test -f work.txt\n"))[1]
        self.assertEqual(run_check(self.repo, round_two, tag_block)[0], 1)
        self.assertEqual(run_door(self.repo, joined, main_del, git(joined, "rev-parse", "HEAD"), tag_block)[0], 1)

    def test_shell_initialized_fallback_base_scopes_on_worker_and_door(self):
        alone = self.worktree("fb-alone", self.head2)
        bad_alone = self.worktree("fb-bad-alone", self.bad2)
        joined = self.worktree("fb-joined", self.head2, self.main1)
        bad_joined = self.worktree("fb-bad-joined", self.bad2, self.main1)
        round_two = self.worktree("fb-on-main1", self.main1, self.head2)
        bad_round_two = self.worktree("fb-bad-on-main1", git(round_two, "rev-parse", "HEAD"))
        commit(bad_round_two, {"keep.py": self.keep1.replace("def one(): pass", "def one(): assert 9")}, "dirty keep.py")

        trees = (("alone", alone, 0), ("bad_alone", bad_alone, 1),
                 ("round_two", round_two, 0), ("bad_round_two", bad_round_two, 1))
        doors = (("joined", joined, self.main1, 0), ("bad_joined", bad_joined, self.main1, 1))
        variants = (
            ("var-colon-eq", f'base="${{CEO_ORDER_BASE:={self.main0}}}"\ngit diff --exit-code "$base" HEAD -- keep.py'),
            ("var-eq-only", f'base="${{CEO_ORDER_BASE={self.main0}}}"\ngit diff --exit-code "$base" HEAD -- keep.py'),
            ("export-var-colon-eq", f'export base="${{CEO_ORDER_BASE:={self.main0}}}"\ngit diff --exit-code "$base" HEAD -- keep.py'),
            ("var-colon-eq-and-cat-file",
             f'set -eu\nbase="${{CEO_ORDER_BASE:={self.main0}}}"\n'
             f'git diff --exit-code "$base" HEAD -- keep.py\ngit cat-file -e "$CEO_ORDER_BASE:keep.py"'),
            ("or-init-ceo-order-base",
             f'[ -n "${{CEO_ORDER_BASE:-}}" ] || CEO_ORDER_BASE={self.main0}\n'
             f'git diff --exit-code "$CEO_ORDER_BASE" HEAD -- keep.py'),
            ("and-init-ceo-order-base",
             f'[ -z "${{CEO_ORDER_BASE:-}}" ] && CEO_ORDER_BASE={self.main0}\n'
             f'git diff --exit-code "$CEO_ORDER_BASE" HEAD -- keep.py'),
            ("if-z-init-ceo-order-base",
             f'if [ -z "${{CEO_ORDER_BASE:-}}" ]; then CEO_ORDER_BASE={self.main0}; fi\n'
             f'git diff --exit-code "$CEO_ORDER_BASE" HEAD -- keep.py'),
            ("if-z-else-base-reversed",
             f'if [ -z "${{CEO_ORDER_BASE:-}}" ]; then base={self.main0}; else base="$CEO_ORDER_BASE"; fi\n'
             f'git diff --exit-code "$base" HEAD -- keep.py'),
            ("and-or-base-reversed",
             f'[ -z "${{CEO_ORDER_BASE:-}}" ] && base={self.main0} || base="$CEO_ORDER_BASE"\n'
             f'git diff --exit-code "$base" HEAD -- keep.py'),
            ("default-then-if-override",
             f'base={self.main0}\nif [ -n "${{CEO_ORDER_BASE:-}}" ]; then base="$CEO_ORDER_BASE"; fi\n'
             f'git diff --exit-code "$base" HEAD -- keep.py'),
            ("ceo-base-var-colon-assign",
             f'base="${{CEO_ORDER_BASE:-}}"\n: "${{base:={self.main0}}}"\n'
             f'git diff --exit-code "$base" HEAD -- keep.py'),
            ("ceo-base-var-self-assign-inferred",
             f'base="${{CEO_ORDER_BASE:-}}"\nbase="${{base:={self.main0}}}"\n'
             f'git diff --exit-code "$base" keep.py'),
            ("nested-base-fallback",
             f': "${{base:=${{CEO_ORDER_BASE:-{self.main0}}}}}"\n'
             f'git diff --exit-code "$base" HEAD -- keep.py'),
            ("pin-var-in-colon-eq",
             f'pin={self.main0}\nbase="${{CEO_ORDER_BASE:=$pin}}"\n'
             f'git diff --exit-code "$base" HEAD -- keep.py'),
            ("prior-cmd-assigns-ceo-order-base",
             f'set -eu\ngit rev-parse --verify "${{CEO_ORDER_BASE:={self.main0}}}" >/dev/null\n'
             f'git diff --exit-code "$CEO_ORDER_BASE" HEAD -- keep.py'),
            ("range-var-colon-eq",
             f'spec="${{CEO_ORDER_BASE:={self.main0}}}..HEAD"\n'
             f'git diff --exit-code "$spec" -- keep.py'),
        )
        for name, cmd in variants:
            with self.subTest(variant=name):
                self._check_all(cmd, trees, doors)

        # Other-repo and post-cd fallback initializations remain untouched.
        for untouched in (
            f'GIT_DIR=/tmp/.git git diff --exit-code "${{CEO_ORDER_BASE:={self.main0}}}" HEAD -- keep.py',
            f'git -C /tmp/other diff --exit-code "${{CEO_ORDER_BASE:={self.main0}}}" HEAD -- keep.py',
            f'cd /tmp && base="${{CEO_ORDER_BASE:={self.main0}}}" && git diff --exit-code "$base" HEAD -- keep.py',
            f"echo '${{CEO_ORDER_BASE:={self.main0}}}'",
        ):
            with self.subTest(untouched=untouched):
                self.assertEqual(ceo_scope.scope_command(untouched), untouched)

        # Direct replay sanity: without CEO_ORDER_BASE, Finding 1's raw command still fails on bad head and passes on good head.
        pin = f'set -eu\ngit diff --quiet "${{CEO_ORDER_BASE:={self.main0}}}" HEAD -- keep.py\ngit cat-file -e "$CEO_ORDER_BASE:keep.py"'
        env = {k: v for k, v in self.env.items() if k != "CEO_ORDER_BASE"}
        self.assertEqual(subprocess.run(["bash", "-c", pin], cwd=self.worktree("raw-bad", self.head1), env=env, capture_output=True).returncode, 1)
        self.assertEqual(subprocess.run(["bash", "-c", pin], cwd=alone, env=env, capture_output=True).returncode, 0)

    def test_explicit_ceo_order_base_in_snapshot_checks_keeps_assigned_commit(self):
        bad = self.worktree("snap-bad", self.head2)
        head = commit(bad, {"snapshot.py": "def incorrect(): pass\n"}, "Add snapshot of wrong version")
        good = self.worktree("snap-good", self.main1, head)
        commit(good, {"snapshot.py": self.keep0}, "Restore snapshot from recorded commit")
        bad_door = self.worktree("snap-bad-door", head, self.main1)
        good_door = self.worktree("snap-good-door", git(good, "rev-parse", "HEAD"))
        fills = {"title": "Archive a fixture", "number": "001", "round": "2",
                 "order": "orders/001-work.md", "first": "orders/001-work.md", "head": head, "door": ""}
        variants = (
            ("export-git-show",
             f'set -euo pipefail\nexport CEO_ORDER_BASE={self.main0}\n'
             'git show "$CEO_ORDER_BASE:keep.py" | diff -u - snapshot.py'),
            ("plain-assign-cat-file",
             f'set -euo pipefail\nCEO_ORDER_BASE={self.main0}\n'
             'git cat-file -p "$CEO_ORDER_BASE:keep.py" | diff -u - snapshot.py'),
            ("indirect-export-no-index",
             f'set -euo pipefail\nsrc={self.main0}\nexport CEO_ORDER_BASE="$src"\n'
             'git diff --no-index <(git show "$CEO_ORDER_BASE:keep.py") snapshot.py'),
            ("unrelated-cond-export",
             f'set -euo pipefail\ntest -f snapshot.py && export CEO_ORDER_BASE={self.main0}\n'
             'git show "$CEO_ORDER_BASE:keep.py" | diff -u - snapshot.py'),
            ("explicit-blob-vs-snapshot-head",
             f'set -euo pipefail\nexport CEO_ORDER_BASE={self.main0}\n'
             'git diff --exit-code "$CEO_ORDER_BASE:keep.py" HEAD:snapshot.py'),
        )
        for name, pin in variants:
            with self.subTest(variant=name):
                self.assertEqual(ceo_scope.scope_command(pin), pin)
                finding = {"claim": "Saved fixture differs.", "command": pin, "rule": "Copy keep.py from recorded commit.", "counts": True}
                order = ceo_train.fix_text(self.repo, self.main1, "routines/fix.md", fills, [finding], "", "test -f snapshot.py\n")
                block = ceo_orders.parse_order(order)[1]
                self.assertEqual(ceo_scope.scope_block(block), block)
                self.assertEqual(run_check(self.repo, bad, block)[0], 1)
                self.assertEqual(run_check(self.repo, good, block)[0], 0)
                self.assertEqual(run_door(self.repo, bad_door, self.main1, git(bad_door, "rev-parse", "HEAD"), block)[0], 1)
                self.assertEqual(run_door(self.repo, good_door, self.main1, git(good_door, "rev-parse", "HEAD"), block)[0], 0)

        # Fallback assignment in a non-diff snapshot check is also left untouched (deferred edit never activates).
        no_diff_fb = (f'set -euo pipefail\n[ -z "${{CEO_ORDER_BASE:-}}" ] && CEO_ORDER_BASE={self.main0}\n'
                      'git show "$CEO_ORDER_BASE:keep.py" | diff -u - snapshot.py')
        self.assertEqual(ceo_scope.scope_command(no_diff_fb), no_diff_fb)
        fb_order = ceo_train.fix_text(self.repo, self.main1, "routines/fix.md", fills,
                                      [{"claim": "Saved fixture differs.", "command": no_diff_fb, "counts": True}], "", "test -f snapshot.py\n")
        fb_block = ceo_orders.parse_order(fb_order)[1]
        self.assertEqual(run_check(self.repo, bad, fb_block)[0], 1)
        self.assertEqual(run_check(self.repo, good, fb_block)[0], 0)

        # Explicit CEO_ORDER_BASE overwrite combined with a family git diff is refused at filing rather than guessed.
        for clobber in (
            f'export CEO_ORDER_BASE={self.main0}\ngit diff --exit-code "$CEO_ORDER_BASE" HEAD -- keep.py',
            f'export CEO_ORDER_BASE={self.main0}\ngit show "$CEO_ORDER_BASE:keep.py" | diff -u - snapshot.py\ngit diff --exit-code {self.main0} HEAD -- keep.py',
        ):
            with self.subTest(clobber=clobber):
                with self.assertRaises(Refused):
                    ceo_train.fix_text(self.repo, self.main1, "routines/fix.md", fills,
                                       [{"claim": "Clobbered.", "command": clobber, "counts": True}], "", "test -f work.txt\n")

    def test_previously_filed_inferred_path_diffs_keep_working_when_main_deletes_path(self):
        # Exact round-2 (a183ecfb) scoped forms stored in orders before `--` disambiguation existed.
        r2_body = (
            'b=${CEO_ORDER_BASE:-}; [ -n "$b" ] && git merge-base --is-ancestor "$b" HEAD 2>/dev/null || '
            '{ b=$(git merge-base refs/remotes/origin/main HEAD 2>/dev/null || :); '
            'm=$(git merge-base refs/heads/main HEAD 2>/dev/null || :); '
            'if [ -n "$m" ] && { [ -z "$b" ] || git merge-base --is-ancestor "$b" "$m" 2>/dev/null; }; then b="$m"; fi; '
            f'[ -n "$b" ] && [ "$b" != "$(git rev-parse HEAD 2>/dev/null || :)" ] && git merge-base --is-ancestor "{self.main0}" "$b" 2>/dev/null || b="{self.main0}"; }}; '
            'printf %s "$b"'
        )
        r2_lit = f'"$(if git rev-parse --verify --quiet \'keep.py^{{tree}}\' >/dev/null 2>&1; then printf %s "{self.main0}"; else {r2_body}; fi)"'
        r2_dyn = (f'"$(if _ceo_v="$f"; case "$_ceo_v" in HEAD|@|-*) false;; *) git rev-parse --verify --quiet '
                  f'"${{_ceo_v}}^{{tree}}" >/dev/null 2>&1;; esac; then printf %s "{self.main0}"; else {r2_body}; fi)"')
        r2_plain = f'"$({r2_body})"'
        filed_variants = (
            ("r2-single-inferred", f"git diff --exit-code {r2_lit} keep.py"),
            ("r2-head-after-inferred", f"git diff --exit-code {r2_plain} HEAD keep.py"),
            ("r2-head-first-inferred", f"git diff --exit-code HEAD {r2_plain} keep.py"),
            ("r2-two-dot-inferred", f"git diff --exit-code {r2_plain}..HEAD keep.py"),
            ("r2-dyn-var-inferred", f'f=$(printf keep.py); git diff --exit-code {r2_dyn} "$f"'),
            ("r2-self-assigned-inferred", f'CEO_ORDER_BASE={r2_plain}; git diff --exit-code "$CEO_ORDER_BASE" keep.py'),
            ("r2-cmdsub-inferred", f'test -z "$(git diff --name-only {r2_lit} keep.py)"'),
        )
        before_delete = self.worktree("r2-before-del", self.head2)
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "rm", "-q", "--", "keep.py")
        git(self.repo, "commit", "-qm", "Remove unrelated keep.py on main")
        main_del = git(self.repo, "rev-parse", "HEAD")
        joined = self.worktree("r2-del-joined", self.head2, main_del)
        bad_joined = self.worktree("r2-del-bad-joined", git(joined, "rev-parse", "HEAD"))
        commit(bad_joined, {"keep.py": "def one(): assert 11\n"}, "Family recreates deleted keep.py")
        round_two = self.worktree("r2-del-worker", main_del, self.head2)
        bad_round_two = self.worktree("r2-del-bad-worker", git(round_two, "rev-parse", "HEAD"))
        commit(bad_round_two, {"keep.py": "def one(): assert 12\n"}, "Worker recreates deleted keep.py")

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

    def test_unfollowable_shell_initialized_diff_bases_are_refused_at_filing(self):
        bad = self.worktree("refuse-bad", self.head1)
        probe3 = (f'old_base={self.main0}\nbase="${{CEO_ORDER_BASE:="$old_base"}}"\n'
                  'git diff --exit-code "$base" HEAD -- keep.py')
        env = {k: v for k, v in self.env.items() if k != "CEO_ORDER_BASE"}
        raw = subprocess.run(["bash", "-c", probe3], cwd=bad, env=env, capture_output=True)
        self.assertEqual(raw.returncode, 1)
        self.assertIn(b"+def one(): assert 1", raw.stdout)

        unfollowable = (
            ("quoted-var-colon-eq", probe3),
            ("quoted-var-colon-dash", f'old_base={self.main0}\nbase="${{CEO_ORDER_BASE:-"$old_base"}}"\ngit diff --exit-code "$base" HEAD -- keep.py'),
            ("direct-quoted-var", f'old_base={self.main0}\ngit diff --exit-code "${{CEO_ORDER_BASE:="$old_base"}}" HEAD -- keep.py'),
            ("quoted-var-range", f'old_base={self.main0}\nbase="${{CEO_ORDER_BASE:="$old_base"}}"\ngit diff --exit-code "$base..HEAD" -- keep.py'),
            ("quoted-var-inferred", f'old_base={self.main0}\nbase="${{CEO_ORDER_BASE:="$old_base"}}"\ngit diff --exit-code "$base" keep.py'),
            ("nested-fallback-var", f'base="${{CEO_ORDER_BASE:-${{fallback:-{self.main0}}}}}"\ngit diff --exit-code "$base" HEAD -- keep.py'),
            ("cmdsub-wrapped-base", f'base="$(printf %s "${{CEO_ORDER_BASE:-{self.main0}}}")"\ngit diff --exit-code "$base" HEAD -- keep.py'),
            ("case-initialized-base", f'case "${{CEO_ORDER_BASE:-}}" in "") base={self.main0};; *) base="$CEO_ORDER_BASE";; esac\ngit diff --exit-code "$base" HEAD -- keep.py'),
            ("function-param-diff", f'check() {{ git diff --exit-code "$1" HEAD -- keep.py; }}\ncheck "${{CEO_ORDER_BASE:-{self.main0}}}"'),
            ("nested-bash-c", f"bash -c 'old_base={self.main0}; base=\"${{CEO_ORDER_BASE:=\"$old_base\"}}\"; git diff --exit-code \"$base\" HEAD -- keep.py'"),
            ("unset-ceo-base", f'unset CEO_ORDER_BASE\ngit diff --exit-code {self.main0} HEAD -- keep.py'),
            ("env-unset-ceo-base", f'env -u CEO_ORDER_BASE git diff --exit-code {self.main0} HEAD -- keep.py'),
        )
        for routine in ("routines/fix.md", "routines/revise.md"):
            for name, cmd in unfollowable:
                with self.subTest(routine=routine, variant=name):
                    finding = {"claim": "Round 1 changed keep.py.", "command": cmd, "rule": "Leave keep.py alone.", "counts": True}
                    with self.assertRaises(Refused):
                        ceo_train.fix_text(self.repo, self.main1, routine, self._fills(), [finding], "", "test -f work.txt\n")

        # Controls: safe working-tree/index diffs with paths after `--` or static path vars are not refused.
        for safe in ('f=keep.py; git diff --exit-code "$f"', 'f=keep.py; git diff --exit-code HEAD -- "$f"', 'git diff --exit-code -- "$f"'):
            with self.subTest(safe=safe):
                finding = {"claim": "Working tree dirty.", "command": safe, "counts": True}
                order = ceo_train.fix_text(self.repo, self.main1, "routines/fix.md", self._fills(), [finding], "", "test -f work.txt\n")
                self.assertIn("git diff", ceo_orders.parse_order(order)[1])


if __name__ == "__main__":
    unittest.main()
