"""A carrying order's size is only its own change (bug 216): lines held by its parent's approved head, by main or by
what those and the main commits it joined merge to count nothing, even when the parent lands on main apart from it, a
conflict is kept as main had it or it renames a module it inherited; lines both dropped count once it restores them,
dropping a kernel lesson it joined changes LESSONS.md, and a submodule's pin is one line however Git shows it.
Real Git in scratch repositories; no model starts."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ceo_review import SPLIT, oversized, wrote_lessons

ORDER = b"# Child\n"
LESSONS = "it changes LESSONS.md, which only the kernel writes; a lesson goes in the final answer"


def code(stem, count):
    return "".join(f"{stem}_{i} = {i}\n" for i in range(count))


class OwnChange(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(self.root), "TMPDIR": str(self.root),
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1",
               "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "gc.auto", "GIT_CONFIG_VALUE_0": "0",
               "GIT_CONFIG_KEY_1": "maintenance.auto", "GIT_CONFIG_VALUE_1": "false",
               "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
               "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}
        environ = patch.dict(os.environ, env, clear=True)
        environ.start()
        self.addCleanup(environ.stop)
        self.fresh("repo")

    def fresh(self, name):
        """A new empty repository on main, the one the next calls work in."""
        self.repo = self.root / name
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main", "--template=")

    def git(self, *args, check=True):
        return subprocess.run(["git", *args], cwd=self.repo, check=check, capture_output=True, text=True).stdout.strip()

    def commit(self, files, message, day=None):
        """Write each file's text, commit them, and return the commit; day sets the committer's date."""
        for name, text in files.items():
            (self.repo / name).write_text(text)
        self.git("add", *files)
        if day:
            os.environ["GIT_COMMITTER_DATE"] = f"2000-01-{day:02d}T00:00:00Z"
        self.git("commit", "-qm", message)
        os.environ.pop("GIT_COMMITTER_DATE", None)
        return self.git("rev-parse", "HEAD")

    def size(self, commit, parent):
        return oversized({"commit": commit}, ORDER, self.repo, parent)

    def test_a_parent_landing_apart_leaves_a_new_file_main_brought_out_of_the_count(self):
        self.commit({"start.txt": "start\n"}, "Start", day=1)
        self.git("branch", "parent")
        earlier = self.commit({"upstream.py": code("upstream", 374)}, "upstream", day=2)
        self.git("checkout", "-q", "parent")
        parent = self.commit({"parent.py": code("parent", 250)}, "parent", day=3)
        self.git("checkout", "-qb", "child")
        self.commit({"child.py": code("child", 268)}, "child", day=4)
        self.git("merge", "-q", "--no-edit", "main")
        child = self.git("rev-parse", "HEAD")
        self.assertEqual(self.size(child, parent), "")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-edit", "parent")
        self.assertEqual(set(self.git("merge-base", "--all", "main", child).split()), {earlier, parent})
        self.assertEqual(self.git("merge-base", "main", child), parent, "Git names the parent, the case that broke")
        self.assertEqual(self.size(child, parent), "")

    def test_a_parent_landing_apart_leaves_mains_lines_in_a_shared_file_out_whichever_base_git_names(self):
        named = set()
        for parent_day, main_day in ((3, 2), (2, 3)):  # the later commit date is the merge base Git names first
            with self.subTest(parent_day=parent_day, main_day=main_day):
                self.fresh(f"parent-on-day-{parent_day}")
                self.commit({"shared.py": code("shared", 10), "LESSONS.md": "A lesson.\n"}, "Start", day=1)
                self.git("checkout", "-qb", "parent")
                parent = self.commit({"shared.py": code("parent", 250) + code("shared", 10)}, "parent", day=parent_day)
                self.git("checkout", "-q", "main")
                earlier = self.commit({"shared.py": code("shared", 10) + code("upstream", 374),
                                       "LESSONS.md": "A lesson.\nThe kernel's next lesson.\n"}, "upstream", day=main_day)
                self.git("checkout", "-qb", "child", parent)
                self.commit({"child.py": code("child", 280)}, "child", day=4)
                self.git("merge", "-q", "--no-edit", "main")  # both edits of shared.py merge cleanly
                child = self.git("rev-parse", "HEAD")
                self.assertEqual((self.size(child, parent), wrote_lessons({"commit": child}, self.repo, parent)), ("", ""))
                self.git("checkout", "-q", "main")
                self.git("merge", "-q", "--no-edit", "parent")  # the parent lands apart from the child
                self.commit({"later.py": code("later", 120)}, "main moves on", day=6)
                self.assertEqual(set(self.git("merge-base", "--all", "main", child).split()), {earlier, parent})
                named.add(self.git("merge-base", "main", child))
                self.assertEqual((self.size(child, parent), wrote_lessons({"commit": child}, self.repo, parent)), ("", ""))
                self.git("checkout", "-q", "child")
                grown = self.commit({"child.py": code("child", SPLIT + 1)}, "child grows", day=7)
                self.assertEqual(self.size(grown, parent), f"adds {SPLIT + 1} lines: split it")
                edited = self.commit({"LESSONS.md": "A lesson.\nThe kernel's next lesson.\nA run's lesson.\n"}, "lesson")
                self.assertEqual(wrote_lessons({"commit": edited}, self.repo, parent), LESSONS)
        self.assertEqual(len(named), 2, "each merge base Git can name was the one it named once")

    def conflict(self, kept):
        """Parent and main each rewrite format.py, marked -merge, and the child keeps kept(main's text) at its join."""
        self.commit({".gitattributes": "format.py -merge\n", "format.py": "base = 1\n"}, "Start")
        self.git("checkout", "-qb", "parent")
        parent = self.commit({"format.py": code("parent", 250)}, "parent")
        self.git("checkout", "-qb", "child")
        self.commit({"child.py": code("child", 261)}, "child")
        self.git("checkout", "-q", "main")
        main = self.commit({"format.py": code("main", 374)}, "main")
        self.git("checkout", "-q", "child")
        self.assertNotEqual(subprocess.run(["git", "merge", "-q", "--no-edit", "main"], cwd=self.repo,
                                           capture_output=True).returncode, 0, "the join conflicts")
        joined = self.commit({"format.py": kept(code("main", 374))}, "Resolve the join")
        self.assertEqual(self.git("merge-base", "--all", "main", joined), main)
        return parent, joined

    def test_a_conflict_kept_as_mains_exact_text_counts_none_of_its_lines(self):
        parent, joined = self.conflict(lambda text: text)
        self.assertEqual(self.git("diff", "--numstat", "main", joined), "261\t0\tchild.py")
        self.assertEqual(self.size(joined, parent), "")

    def test_a_conflict_kept_as_main_had_it_with_lines_of_its_own_counts_only_those(self):
        for own, reason in ((SPLIT - 261, ""), (SPLIT - 260, f"adds {SPLIT + 1} lines: split it")):
            with self.subTest(own=own):
                self.fresh(f"own-{own}")
                parent, joined = self.conflict(lambda text: text + code("own", own))
                self.assertEqual(self.size(joined, parent), reason)

    def test_a_child_that_joined_two_main_commits_apart_from_its_carried_head_counts_only_its_own_lines(self):
        self.commit({"LESSONS.md": "A lesson.\n"}, "Start")
        self.git("checkout", "-qb", "parent")
        parent = self.commit({"parent.py": code("parent", 250)}, "parent")
        self.git("checkout", "-qb", "other", "main")
        other = self.commit({"other.py": code("other", 100)}, "another order")
        self.git("checkout", "-q", "main")
        upstream = self.commit({"upstream.py": code("upstream", 50)}, "upstream")
        self.git("checkout", "-qb", "child", parent)
        self.commit({"child.py": code("child", 200)}, "child")
        self.git("merge", "-q", "--no-edit", "main")
        self.git("merge", "-q", "--no-edit", "other")  # the other order's head, before it lands
        child = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-edit", "other")
        self.assertEqual(set(self.git("merge-base", "--all", "main", child).split()), {upstream, other})
        self.assertEqual((self.size(child, parent), wrote_lessons({"commit": child}, self.repo, parent)), ("", ""))
        self.git("checkout", "-q", "child")
        self.assertEqual(self.size(self.commit({"child.py": code("child", SPLIT + 1)}, "more"), parent),
                         f"adds {SPLIT + 1} lines: split it")

    def joined_shared(self, own):
        """Parent and main each extend shared.py apart; the child, built on the parent, writes own lines in child.py
        (none: no file) and joins main cleanly. Returns the parent's head and the join."""
        common = code("shared", 10)
        self.commit({"shared.py": common}, "Start")
        self.git("checkout", "-qb", "parent")
        parent = self.commit({"shared.py": code("parent", 200) + common}, "Parent extends the shared module")
        self.git("checkout", "-qb", "child")
        if own:
            self.commit({"child.py": code("newmod", own)}, "Child adds a module")
        self.git("checkout", "-q", "main")
        self.commit({"shared.py": common + code("origin", 374)}, "Main extends the shared module")
        self.git("checkout", "-q", "child")
        self.git("merge", "-q", "--no-edit", "main")
        return parent, self.git("rev-parse", "HEAD")

    def test_a_pure_rename_after_a_join_keeps_the_lines_it_inherited_out(self):
        parent, joined = self.joined_shared(268)
        self.git("mv", "shared.py", "shared_core.py")
        self.git("commit", "-qm", "Move the shared module")
        moved = self.git("rev-parse", "HEAD")
        self.assertEqual(self.git("diff", "--name-status", joined, moved), "R100\tshared.py\tshared_core.py")
        self.assertEqual((self.size(joined, parent), self.size(moved, parent)), ("", ""))
        self.git("config", "diff.renames", "false")  # this repository's own diffs show no rename
        self.assertEqual(self.size(moved, parent), "")

    def test_lines_written_in_a_module_after_its_pure_rename_count_and_the_lines_it_inherited_do_not(self):
        for own, reason in ((SPLIT, ""), (SPLIT + 1, f"adds {SPLIT + 1} lines: split it")):
            with self.subTest(own=own):
                self.fresh(f"moved-{own}")
                parent, _ = self.joined_shared(0)
                (self.repo / "pkg").mkdir()
                self.git("mv", "shared.py", "pkg/core.py")
                self.git("commit", "-qm", "Move the shared module into a package")
                text = (self.repo / "pkg" / "core.py").read_text()
                grown = self.commit({"pkg/core.py": text + code("own", own)}, "Write in the moved module")
                self.assertEqual(self.size(grown, parent), reason)  # 584 inherited lines, none of them its own

    def retired(self):
        """legacy.py at the start, which the parent removes; returns the legacy text and the parent's head, on main."""
        legacy = code("legacy_handler", SPLIT + 1)
        self.commit({"legacy.py": legacy}, "Start with legacy handlers")
        self.git("checkout", "-qb", "parent")
        self.git("rm", "-q", "legacy.py")
        parent = self.commit({"routing.py": "MODERN = True\n"}, "Parent retires legacy handlers")
        self.git("checkout", "-q", "main")
        return legacy, parent

    def test_lines_the_carried_head_and_main_both_dropped_count_when_the_child_restores_them(self):
        legacy, parent = self.retired()
        self.git("checkout", "-qb", "child", parent)
        child = self.commit({"legacy.py": legacy}, "Child restores backward compatibility")
        self.git("checkout", "-q", "main")
        self.git("rm", "-q", "legacy.py")
        self.commit({"README.md": "Modern routes\n"}, "Main drops the old handlers")
        self.assertEqual(self.size(child, parent), f"adds {SPLIT + 1} lines: split it")

    def test_a_main_commit_it_joined_that_still_held_the_restored_lines_excuses_none_of_them(self):
        legacy, parent = self.retired()
        self.commit({"notes.txt": "Main keeps the handlers a while\n"}, "Main moves on")
        self.git("checkout", "-qb", "child", parent)
        self.git("merge", "-q", "--no-edit", "main")  # the join keeps the parent's removal
        self.assertFalse((self.repo / "legacy.py").exists())
        child = self.commit({"legacy.py": legacy}, "Child restores backward compatibility")
        self.assertEqual(self.size(child, parent), "", "main still holds them, so none is the child's")
        self.git("checkout", "-q", "main")
        self.git("rm", "-q", "legacy.py")
        self.git("commit", "-qm", "Main drops the old handlers")
        self.assertEqual(self.size(child, parent), f"adds {SPLIT + 1} lines: split it")

    def test_lines_both_sides_replaced_count_when_its_join_restores_them_whatever_conflict_style_merges_here(self):
        self.git("config", "merge.conflictStyle", "diff3")  # this repository's conflicts would show the base's lines
        old = code("old", SPLIT + 1)
        self.commit({"handlers.py": old}, "Start")
        self.git("checkout", "-qb", "parent")
        parent = self.commit({"handlers.py": code("parent", SPLIT + 1)}, "parent")
        self.git("checkout", "-qb", "child")
        self.git("checkout", "-q", "main")
        self.commit({"handlers.py": code("main", SPLIT + 1)}, "main")
        self.git("checkout", "-q", "child")
        self.assertNotEqual(subprocess.run(["git", "merge", "-q", "--no-edit", "main"], cwd=self.repo,
                                           capture_output=True).returncode, 0, "the join conflicts")
        child = self.commit({"handlers.py": old}, "Resolve the join with the old handlers")
        self.assertEqual(self.size(child, parent), f"adds {SPLIT + 1} lines: split it")

    def kernel_lesson(self):
        """The child, built on the parent, is checked out once main adds the kernel's lesson; returns the first page and
        the parent's head."""
        first = "# Lessons\n\nKeep approvals with the recorded head.\n"
        self.commit({"LESSONS.md": first}, "Start")
        self.git("checkout", "-qb", "parent")
        parent = self.commit({"startup.py": "READY = True\n"}, "Parent adjusts startup")
        self.git("checkout", "-qb", "child")
        self.commit({"review.py": "REVIEW = True\n"}, "Child adjusts review")
        self.git("checkout", "-q", "main")
        self.commit({"LESSONS.md": first + "\nRead the latest review before joining.\n"}, "The kernel adds a lesson")
        self.git("checkout", "-q", "child")
        return first, parent

    def lessons(self, commit, parent):
        return wrote_lessons({"commit": commit}, self.repo, parent)

    def test_dropping_a_lesson_it_joined_from_main_is_refused(self):
        first, parent = self.kernel_lesson()
        self.git("merge", "-q", "--no-edit", "main")
        joined = self.git("rev-parse", "HEAD")
        restored = self.commit({"LESSONS.md": first}, "Restore the old notes")
        self.assertEqual((self.lessons(joined, parent), self.lessons(restored, parent)), ("", LESSONS))

    def test_a_join_that_keeps_the_carried_page_over_the_kernels_lesson_is_refused(self):
        first, parent = self.kernel_lesson()
        self.git("merge", "-q", "--no-commit", "--no-ff", "main")
        self.git("checkout", "HEAD", "--", "LESSONS.md")  # its own page over the kernel's, within the join itself
        self.git("commit", "-qm", "Join main")
        self.assertEqual((self.git("rev-parse", "HEAD^2"), (self.repo / "LESSONS.md").read_text()),
                         (self.git("rev-parse", "main"), first))
        self.assertEqual(self.lessons(self.git("rev-parse", "HEAD"), parent), LESSONS)

    def pinned(self, *code_lines):
        """main pins a library as dependency; branch worker moves the pin to the library's 374-line release, then writes
        each count of code lines in app.py, a commit each. Returns those commits, the pin's first, with main checked out."""
        library = self.root / "library"
        library.mkdir()
        lib = lambda *args: subprocess.run(["git", *args], cwd=library, check=True, capture_output=True)
        lib("init", "-q", "-b", "main", "--template=")
        lib("commit", "-qm", "Library seed", "--allow-empty")
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(library), "dependency")
        self.git("commit", "-qm", "Pin the library")
        (library / "routes.py").write_text(code("route", 374))
        lib("add", "routes.py")
        lib("commit", "-qm", "New library release")
        self.git("checkout", "-qb", "worker")
        self.git("-c", "protocol.file.allow=always", "submodule", "update", "-q", "--remote")
        self.git("add", "dependency")
        self.git("commit", "-qm", "Update the library pin")
        heads = [self.git("rev-parse", "HEAD")] + [self.commit({"app.py": code("app", count)}, "app") for count in code_lines]
        self.git("checkout", "-q", "main")
        self.git("-c", "protocol.file.allow=always", "submodule", "update", "-q")
        return heads

    def test_a_pin_update_counts_as_a_pin_where_git_shows_a_submodules_diff_inline(self):
        order, = self.pinned()
        self.git("config", "diff.submodule", "diff")
        self.assertEqual(self.git("diff", "--numstat", "main", order), "1\t1\tdependency")
        self.assertEqual(oversized({"commit": order}, ORDER, self.repo), "")

    def test_a_pin_update_is_one_line_beside_the_code_however_this_repository_shows_or_hides_submodules(self):
        _, under, over = self.pinned(SPLIT - 1, SPLIT)
        keys = ("diff.submodule", "diff.ignoreSubmodules", "submodule.dependency.ignore")
        for setting in ((), ("diff.submodule", "log"), ("diff.submodule", "diff"), ("diff.ignoreSubmodules", "all"),
                        ("submodule.dependency.ignore", "all")):
            with self.subTest(setting=setting):
                for key in keys:
                    self.git("config", "--unset", key, check=False)
                if setting:
                    self.git("config", *setting)
                self.assertEqual((oversized({"commit": under}, ORDER, self.repo), oversized({"commit": over}, ORDER, self.repo)),
                                 ("", f"adds {SPLIT + 1} lines: split it"))


if __name__ == "__main__":
    unittest.main()
