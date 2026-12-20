"""Real Git diffs distinguish JS/TS tests from production additions at the review limit, and find
a run that wrote LESSONS.md, the kernel's page, from where its branch left main; a project's ceo.toml
names the machine-made data that counts nothing."""
import os
import shlex
import sys
import unittest
from unittest.mock import patch

from ceo_review import SPLIT_IT, oversized, wrote_lessons
from test_tick import TickCase

NAMED = '[review]\nuncounted = ["data/lists/*.json", "data/*/sub/**"]\n'  # one flat glob, one with **
SENTENCE = "ceo: refused: review.uncounted in ceo.toml must be a list of globs."
LOCK = '[[package]]\nname = "crate"\nversion = "1.0.0"\n\n'  # four lines a package, as cargo writes them


class ReviewSize(TickCase):
    def test_root_and_nested_test_and_spec_files_do_not_count_toward_the_limit(self):
        self.commit_order("001-size.md")
        raw = (self.repo / "orders" / "001-size.md").read_bytes()
        self.git("checkout", "-qb", "work")
        (self.repo / "goals.mjs").write_text("export {};\n" * 166)
        for name in ("goals.test.js", "goals.spec.ts", "tools/desk/batch.test.tsx",
                     "tools/desk/batch.spec.mjs"):
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("// test case\n" * 177)
        self.git("add", "-A")
        self.git("commit", "-qm", "166 code lines and JS/TS tests")
        with patch.dict(os.environ, self.env):
            self.assertEqual(oversized({"commit": self.git("rev-parse", "HEAD")}, raw, self.repo), "")
            (self.repo / "tools" / "desk" / "batch_checks.mjs").write_text("export {};\n" * 135)
            self.git("add", "-A")
            self.git("commit", "-qm", "301 code lines and JS/TS tests")
            self.assertEqual(oversized({"commit": self.git("rev-parse", "HEAD")}, raw, self.repo),
                             "adds 301 lines: split it")

    def test_a_run_that_changes_lessons_md_is_refused_and_one_that_only_joined_the_kernels_page_is_not(self):
        (self.repo / "LESSONS.md").write_text("A lesson the kernel wrote.\n")
        self.commit_order("002-page.md")
        before = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "work")
        (self.repo / "built").write_text("built\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "build")
        head = lambda: {"commit": self.git("rev-parse", "HEAD")}
        with patch.dict(os.environ, self.env):
            self.assertEqual(wrote_lessons(head(), self.repo), "")
            self.git("checkout", "-q", "main")  # the kernel's lessons pass on main, which the branch joins
            (self.repo / "LESSONS.md").write_text("A lesson the kernel wrote.\nA second one.\n")
            self.git("commit", "-qam", "Lessons pass")
            self.git("checkout", "-q", "work")
            self.git("merge", "-q", "--no-edit", "main")
            self.assertEqual(wrote_lessons(head(), self.repo), "")
            # Origin's main, when there is one, is where the branch left: a stale local main does not count.
            self.git("update-ref", "refs/remotes/origin/main", "main")
            self.git("branch", "-f", "main", before)
            self.assertEqual(wrote_lessons(head(), self.repo), "")
            self.git("update-ref", "-d", "refs/remotes/origin/main")
            self.assertIn("LESSONS.md", wrote_lessons(head(), self.repo))
            self.git("branch", "-f", "main", "work")
            with (self.repo / "LESSONS.md").open("a") as page:
                page.write("A lesson the worker wrote itself.\n")
            self.git("commit", "-qam", "build more")
            self.assertEqual(wrote_lessons(head(), self.repo),
                             "it changes LESSONS.md, which only the kernel writes; a lesson goes in the final answer")

    def test_a_first_run_too_big_that_also_changes_lessons_md_is_refused_for_both_size_last(self):
        (self.repo / "LESSONS.md").write_text("A lesson the kernel wrote.\n")
        self.commit_order("003-both.md")
        worker = self.tmp / "worker.py"
        worker.write_text("import subprocess, sys\nsys.stdin.buffer.read()\n"
                          "open('LESSONS.md', 'a').write('A lesson the worker wrote.\\n')\n"
                          "open('built', 'w').write('built\\n')\nopen('code.py', 'w').write('x = 1\\n' * 301)\n"
                          "subprocess.run(['git', 'add', '-A'], check=True)\n"
                          "subprocess.run(['git', 'commit', '-qm', 'build'], check=True)\n")
        run = self.ceo("run", "orders/003-both.md", "--worker", shlex.join([sys.executable, str(worker)]))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.ceo("review", "orders/003-both.md", "--reviewer", self.model("clean"))
        review = self.read("003-both", "review.json")
        self.assertEqual((review["verdict"], review["reason"], review["reviewer_exit"]),
                         ("blocked", "it changes LESSONS.md, which only the kernel writes; a lesson goes in the "
                                     "final answer; adds 302 lines: split it", None))  # no reviewer started
        self.assertTrue(review["reason"].endswith(SPLIT_IT))  # so no round follows a size refusal

    def test_a_cargo_lock_at_the_top_or_nested_counts_nothing_and_its_manifest_still_counts(self):
        self.commit_order("001-crate.md")
        raw = (self.repo / "orders" / "001-crate.md").read_bytes()
        self.git("checkout", "-qb", "work")
        for name in ("Cargo.lock", "app/src-tauri/Cargo.lock"):
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(LOCK * 1100)
        (self.repo / "app" / "src-tauri" / "Cargo.toml").write_text("[package]\n" * 150)
        (self.repo / "app" / "src-tauri" / "main.rs").write_text("fn main() {}\n" * 150)
        self.git("add", "-A")
        self.git("commit", "-qm", "8,800 lines of two Cargo.lock files and 300 lines of code")
        head = lambda: {"commit": self.git("rev-parse", "HEAD")}
        with patch.dict(os.environ, self.env):
            self.assertEqual(oversized(head(), raw, self.repo), "")
            (self.repo / "app" / "src-tauri" / "Cargo.toml").write_text("[package]\n" * 151)
            self.git("commit", "-qam", "one more line of its manifest")
            self.assertEqual(oversized(head(), raw, self.repo), "adds 301 lines: split it")
            # Only a file named Cargo.lock is the lockfile: a name that merely holds it is code, and counts.
            self.git("checkout", "-q", "HEAD~1")
            (self.repo / "app" / "src-tauri" / "Cargo.lock.rs").write_text("fn lock() {}\n")
            self.git("add", "-A")
            self.git("commit", "-qm", "a file named after the lockfile")
            self.assertEqual(oversized(head(), raw, self.repo), "adds 301 lines: split it")

    def test_a_first_run_whose_cargo_lock_is_thousands_of_lines_is_reviewed_and_not_refused_for_its_size(self):
        self.commit_order("002-app.md")
        worker = self.tmp / "worker.py"
        worker.write_text("import subprocess, sys\nsys.stdin.buffer.read()\nopen('built', 'w').write('built\\n')\n"
                          f"open('Cargo.lock', 'w').write({LOCK!r} * 1100)\n"
                          "open('Cargo.toml', 'w').write('[package]\\n' * 299)\n"
                          "subprocess.run(['git', 'add', '-A'], check=True)\n"
                          "subprocess.run(['git', 'commit', '-qm', 'build'], check=True)\n")
        run = self.ceo("run", "orders/002-app.md", "--worker", shlex.join([sys.executable, str(worker)]))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.ceo("review", "orders/002-app.md", "--reviewer", self.model("clean"))
        review = self.read("002-app", "review.json")
        self.assertEqual((review["verdict"], review["reason"]), ("survives", ""), review)  # a reviewer read it

    def test_root_and_nested_tests_folder_helpers_do_not_count_and_similar_names_still_count(self):
        self.commit_order("004-tests-dir.md")
        raw = (self.repo / "orders" / "004-tests-dir.md").read_bytes()
        (self.repo / "tests").mkdir()
        (self.repo / "tests" / "seeded.mjs").write_text("export {};\n" * 152)
        self.git("add", "-A")
        self.git("commit", "-qm", "seed helper under tests/")
        self.git("checkout", "-qb", "work")
        (self.repo / "src").mkdir()
        (self.repo / "src" / "approval.mjs").write_text("export {};\n" * 149)
        for name in ("tests/helper.mjs", "tests/contract-approval/replace-meets-edit-world.mjs",
                     "packages/web/tests/world.mjs"):
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("export {};\n" * 187)
        self.git("add", "-A")
        self.git("commit", "-qm", "149 product lines and root plus nested tests/ helpers")
        base = self.git("rev-parse", "HEAD")
        head = lambda: {"commit": self.git("rev-parse", "HEAD")}
        with patch.dict(os.environ, self.env):
            self.assertEqual(oversized(head(), raw, self.repo), "")
            for name in ("tests.mjs", "src/tests.mjs", "lib/tests", "tests_extra/a.mjs", "contests/a.mjs"):
                with self.subTest(name=name):
                    self.git("checkout", "-q", base)
                    path = self.repo / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("export {};\n" * 152)
                    self.git("add", "-A")
                    self.git("commit", "-qm", f"add {name}")
                    self.assertEqual(oversized(head(), raw, self.repo), "adds 301 lines: split it")
            # Moving a file out of tests/ into product code counts its lines.
            self.git("checkout", "-q", base)
            self.git("mv", "tests/seeded.mjs", "src/seeded.mjs")
            self.git("commit", "-qm", "move seeded helper into src/")
            self.assertEqual(oversized(head(), raw, self.repo), "adds 301 lines: split it")

    def test_a_first_run_with_a_large_helper_under_tests_is_reviewed(self):
        self.commit_order("005-tests-review.md")
        worker = self.tmp / "worker.py"
        worker.write_text("import os, subprocess, sys\nsys.stdin.buffer.read()\nopen('built', 'w').write('built\\n')\n"
                          "os.makedirs('src', exist_ok=True)\n"
                          "open('src/approval.mjs', 'w').write('export {};\\n' * 149)\n"
                          "os.makedirs('tests/contract-approval', exist_ok=True)\n"
                          "open('tests/contract-approval/replace-meets-edit-world.mjs', 'w').write('export {};\\n' * 187)\n"
                          "subprocess.run(['git', 'add', '-A'], check=True)\n"
                          "subprocess.run(['git', 'commit', '-qm', 'build'], check=True)\n")
        run = self.ceo("run", "orders/005-tests-review.md", "--worker", shlex.join([sys.executable, str(worker)]))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.ceo("review", "orders/005-tests-review.md", "--reviewer", self.model("clean"))
        review = self.read("005-tests-review", "review.json")
        self.assertEqual((review["verdict"], review["reason"]), ("survives", ""), review)


class NamedData(TickCase):
    """The owner's folder stays on main, where the tick reads ceo.toml; each head is built in a worktree of its own."""

    def built(self, slug, files):
        """Order slug, run by ceo.py with a worker that writes each file (a number: that many lines) and commits it in its own
        worktree: the head is never checked out in the owner's folder."""
        self.commit_order(f"{slug}.md")
        worker = self.tmp / f"{slug}.py"
        worker.write_text(f"import os, subprocess, sys\nsys.stdin.buffer.read()\nopen('built', 'w').write('built\\n')\n"
                          f"for path, lines in {files!r}.items():\n    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)\n"
                          "    open(path, 'a').write(lines if isinstance(lines, str) else ('[1]\\n' if path.endswith('.json') else 'x = 1\\n') * lines)\n"
                          "subprocess.run(['git', 'add', '-A'], check=True)\n"
                          "subprocess.run(['git', 'commit', '-qm', 'build'], check=True)\n")
        run = self.ceo("run", f"orders/{slug}.md", "--worker", shlex.join([sys.executable, str(worker)]))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD"), "main")

    def reviewed(self, slug):
        done = self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean"))
        path = self.run_dir(slug) / "review.json"
        review = path.exists() and self.read(slug, "review.json")
        return done, review and (review["verdict"], review["reason"], review["reviewer_exit"])

    def name(self, text):
        (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text() + text)
        self.git("add", "-A")
        self.git("commit", "-qm", "ceo.toml")

    def test_named_data_counts_nothing_flat_or_under_two_stars_and_code_with_it_is_reviewed(self):
        self.name(NAMED)
        self.built("001-data", {"data/lists/a.json": 2000, "data/x/sub/deep/b.json": 1000, "app.py": 290})
        done, said = self.reviewed("001-data")
        self.assertEqual(said, ("survives", "", 0), done.stderr)  # 3,000 lines of data and 291 of code

    def test_an_unnamed_sibling_and_code_still_count_and_are_refused_in_the_same_words(self):
        self.name(NAMED)
        self.built("002-sibling", {"data/lists/b.json": 2000, "data/lists/deep/c.json": 150, "app.py": 150})
        done, said = self.reviewed("002-sibling")  # * stays in one folder: data/lists/deep/ is neither glob
        self.assertEqual(said, ("blocked", "adds 301 lines: split it", None), done.stderr)

    def test_with_nothing_named_data_counts_as_before_and_a_heads_own_ceo_toml_exempts_nothing(self):
        self.built("003-plain", {"data/lists/a.json": 20, "app.py": 289})
        self.assertEqual(self.reviewed("003-plain")[1], ("blocked", "adds 310 lines: split it", None))
        self.built("004-self", {"ceo.toml": '[review]\nuncounted = ["data/**"]\n', "data/lists/a.json": 399})
        self.assertNotIn("uncounted", (self.repo / "ceo.toml").read_text())  # only the head's own ceo.toml names its data
        self.assertEqual(self.reviewed("004-self")[1], ("blocked", "adds 402 lines: split it", None))

    def test_outside_globs_block_the_count_before_the_reviewer_starts(self):
        config = (self.repo / "ceo.toml").read_text()
        self.stub.write_text(self.stub.read_text() + '\nif mode == "clean":\n    open(args[0], "w").write("started\\n")\n')
        for index, glob in enumerate(("../x", "/x")):
            with self.subTest(glob=glob):
                slug = f"006-outside-{index}"
                (self.repo / "ceo.toml").write_text(config)
                self.built(slug, {"app.py": 3000})
                self.name(f'[review]\nuncounted = ["data/**", "{glob}"]\n')
                marker = self.tmp / f"{slug}-reviewer"
                done = self.ceo("review", f"orders/{slug}.md", "--reviewer", self.model("clean", str(marker)))
                review = self.read(slug, "review.json")
                self.assertEqual((done.returncode, review["verdict"], review["reviewer_exit"]),
                                 (2, "blocked", None), done.stdout + done.stderr)
                self.assertIn("cannot count added lines", review["reason"])
                self.assertIn("outside repository", review["reason"])
                self.assertFalse(marker.exists(), "the reviewer started without a line count")

    def test_a_value_that_is_no_list_of_globs_refuses_the_review_unrecorded_and_mended_it_is_reviewed(self):
        self.built("005-wrong", {"app.py": 5})
        for wrong in ('"data/lists/*.json"', "3", "true", '["data/lists/*.json", ""]'):
            (self.repo / "ceo.toml").write_text(f'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nrecheck_wait = 0\nnight = ""\n'
                                                f'cleaner = ""\n[review]\nuncounted = {wrong}\n')
            done, said = self.reviewed("005-wrong")
            self.assertEqual((done.returncode, SENTENCE in done.stderr, said), (2, True, False), f"{wrong}: {done.stderr}")
            self.assertFalse((self.run_dir("005-wrong") / "review.log").exists(), wrong)
        (self.repo / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nrecheck_wait = 0\nnight = ""\n'
                                            'cleaner = ""\n' + NAMED)
        self.assertEqual(self.reviewed("005-wrong")[1], ("survives", "", 0))


if __name__ == "__main__":
    unittest.main()
