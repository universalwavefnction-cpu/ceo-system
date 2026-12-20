"""The menu bar's plugin (app/menubar/build.30s.py) prints each project's book from the board folder, counting nothing of
its own, with no external runtime or drawing. Its installer (tools/menubar.sh) places the plugin alone, keeps the
owner's .swiftbarignore lines, and removes the older rulebook and panel drawing."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLUGIN = ROOT / "app" / "menubar" / "build.30s.py"
INSTALLER = ROOT / "tools" / "menubar.sh"
IN = "\u2003\u2003"


def load(path):
    spec = importlib.util.spec_from_file_location("menubar", path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    return plugin


menubar = load(PLUGIN)
OPEN = f" | {menubar.OPEN}"


def book(intents, says=None, needs=(), fixes=None):
    """A book in the new shape: no percent, built or total (row 1 of order 967)."""
    return dict(says=says, age=None, needs=list(needs), intents=list(intents), fixes=fixes or dict(built=0, building=0, stuck=0))


def intent(title, merged, planned, state, **more):
    return dict(intent=f"intents/{title.lower().replace(' ', '-')}.md", title=title, merged=merged, planned=planned,
                state=state, **{"steps": [], **more})


class Book(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.folder = self.home / "board"
        self.folder.mkdir()
        self.now = time.time()

    def put(self, name, book=None, ago=60, **more):
        stamp = datetime.fromtimestamp(self.now - ago, timezone.utc).isoformat(timespec="seconds")
        one = dict(ceo=name, time=stamp, status=dict(rows=[]), wave={}, **({} if book is None else {"book": book}), **more)
        (self.folder / f"{name}.json").write_text(json.dumps(one))

    def printed(self):
        done = subprocess.run([sys.executable, "-I", str(PLUGIN)], env=dict(os.environ, CEO_HOME=str(self.home), PATH="/usr/bin:/bin"),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout.splitlines()

    def test_the_menu_prints_each_book_and_says_which_have_none(self):
        self.put("shop", book([intent("Checkout", 2, 5, "building"), intent("Refunds", 0, 0, "next in line")],
                              says=dict(text="Checkout is half built | pay=me", at="2026-12-10T10:00:00+00:00", main="a" * 40),
                              needs=[dict(id=1, kind="try", what="Try the new cart", at="x"), dict(id=2, kind="coffee", what="Odd", at="x")]))
        self.put("yard", book([intent("Fence", None, None, "stuck")]), ago=3 * 3600)
        self.put("blank", book([]))
        self.put("old")  # a kernel copy older than the book
        self.put("torn", dict(intents="lots", needs=[], says=None))  # not whole: never printed in part
        (self.folder / "bad.json").write_text("{not json")
        (self.folder / "dir.json").mkdir()
        lines = self.printed()
        self.assertEqual(lines[:2], ["Book · 2 need you", "---"])
        self.assertEqual(lines[2:-1], [
            "shop · 40% · “Checkout is half built   pay=me”" + OPEN,
            f"{IN}Checkout · 2/5 · building" + OPEN, f"{IN}Refunds · – · next in line" + OPEN,
            f"{IN}Try: Try the new cart" + OPEN, f"{IN}coffee: Odd" + OPEN,
            "yard · – · no sentence yet" + OPEN, f"{IN}Fence · – · stuck" + OPEN,
            "Nothing in the book: blank" + OPEN, "old · no book yet" + OPEN, "torn · no book yet" + OPEN])
        newest = max((self.folder / f"{n}.json").stat().st_mtime for n in ("shop", "yard", "blank", "old", "torn", "bad"))
        self.assertEqual(lines[-1], time.strftime("Read %H:%M", time.localtime(int(newest))) + " · 4 of 5 reached · unreadable: bad.json" + OPEN)

    def test_it_counts_nothing_and_one_need_is_said_alone(self):
        old = dict(percent=99, built=9, total=9)  # an older writer's figures, which the plugin never prints
        self.put("shop", dict(book([intent("Checkout", 1, 5, "building", **old)], needs=[dict(id=1, kind="blocker", what="Sign in", at="x")]), **old))
        lines = self.printed()
        self.assertEqual(lines[0], "Book · 1 needs you")
        self.assertEqual(lines[2:4], ["shop · 20% · no sentence yet" + OPEN, f"{IN}Checkout · 1/5 · building" + OPEN],
                         "the menu bar printed a figure of its own instead of the book's")
        source = PLUGIN.read_text()
        for gone in ("subprocess", "node", "model.js", ".model.mjs", ".panel.py", "PIL", "percent * ", "built /"):
            self.assertNotIn(gone, source, f"the plugin still holds {gone!r}")

    def test_a_board_folder_that_cannot_be_read_and_a_failure_print_plain_titles(self):
        lines = subprocess.run([sys.executable, "-I", str(PLUGIN)], env=dict(os.environ, CEO_HOME=str(self.home / "none")),
                               capture_output=True, text=True, timeout=60).stdout.splitlines()
        self.assertEqual(lines[:2], ["Book", "---"])
        self.assertIn("cannot be read", lines[2])
        broken = self.home / "broken.py"
        broken.write_text(PLUGIN.read_text().replace("def lines(folder, now):", "def lines(folder, now):\n    raise OSError('boom')"))
        done = subprocess.run([sys.executable, "-I", str(broken)], env=dict(os.environ, CEO_HOME=str(self.home)), capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.splitlines()[:3]), (0, ["Book ! | color=#8a8a8a", "---", "OSError: boom | size=11"]))

    def test_unhashable_and_malformed_books_become_no_book_yet_without_breaking_the_menu(self):
        good = book([intent("Cart", 1, 5, "built")])
        self.put("healthy", good)
        self.put("array-state", book([intent("Cart", 1, 5, [])]))
        self.put("object-state", book([intent("Cart", 1, 5, {"kind": "built"})]))
        self.put("object-title", book([dict(intent("Cart", 1, 5, "built"), title={"value": "Cart"})]))
        self.put("bad-fixes", dict(good, fixes=dict(built=[], building=0, stuck=0)))
        lines = self.printed()
        self.assertEqual(lines[:2], ["Book", "---"])
        self.assertEqual(lines[2:-1], [
            "healthy · 20% · no sentence yet" + OPEN,
            f"{IN}Cart · 1/5 · built" + OPEN,
            "array-state · no book yet" + OPEN,
            "bad-fixes · no book yet" + OPEN,
            "object-state · no book yet" + OPEN,
            "object-title · no book yet" + OPEN,
        ])
        self.assertIn("5 of 5 reached", lines[-1])

    def test_whole_fixes_with_decimals_are_readable_but_only_an_int_count_is_printed(self):
        raw = ('{"ceo":"shop","time":"2026-12-10T10:00:00+00:00","status":{},"wave":{},"book":{'
               '"intents":[{"intent":"intents/cart.md","title":"Cart","merged":1.0,"planned":5e0,"state":"building"}],'
               '"needs":[],"says":null,"fixes":{"built":0.0,"building":2e0,"stuck":-0.0}}}')
        self.assertTrue(menubar.readable(json.loads(raw)["book"]))
        (self.folder / "shop.json").write_text(raw)
        self.assertEqual(self.printed()[:4], ["Book", "---", "shop · – · no sentence yet" + OPEN, f"{IN}Cart · – · building" + OPEN])
        for merged, planned in ((True, 5), (1, 0), (-1, 5), (1, None), (1, "5")):
            self.assertEqual(menubar.counted(intent("Cart", merged, planned, "building")), False, (merged, planned))
        self.assertFalse(menubar.readable(json.loads(
            '{"intents":[{"intent":"intents/cart.md","title":"Cart","state":"built"}],"needs":[],"says":null,'
            '"fixes":{"built":0,"building":0.5,"stuck":0}}')))

    def test_the_share_is_the_one_tools_glance_prints_for_the_intent_it_picks(self):
        sys.path.insert(0, str(ROOT / "tools"))
        self.addCleanup(sys.path.remove, str(ROOT / "tools"))
        import glance
        at = lambda day: [dict(key="#a", state="built", orders=[dict(merged_at=f"2026-12-{day}T10:00:00+00:00")])]
        one = book([intent("Old", 1, 4, "building", steps=at(10)), intent("New", 2, 3, "building", steps=at(12)),
                    intent("Done", 3, 3, "built")])
        self.assertEqual(glance.bar(one)[0]["title"], "New")
        self.put("shop", one)
        self.assertEqual(self.printed()[2], "shop · 66% · no sentence yet" + OPEN)
        self.put("shop", book([intent("Done", 3, 3, "built"), intent("Later", None, None, "next in line")]))
        self.assertEqual(glance.bar(json.loads((self.folder / "shop.json").read_text())["book"]), (None, True))
        self.assertEqual(self.printed()[2], "shop · – · no sentence yet" + OPEN)

class Installer(unittest.TestCase):
    def test_it_installs_the_plugin_alone_removes_the_old_rulebook_and_drawing_and_keeps_the_owners_lines(self):
        patterns = ["__pycache__", "__pycache__/*", "*.pyc", "*.bak", "*.bak-*", "*.orig", "*.tmp", "*~"]
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / "swiftbar"
            ignore, cache = folder / ".swiftbarignore", folder / "__pycache__"
            install = lambda: subprocess.run(["bash", str(INSTALLER)], check=True, capture_output=True, timeout=60,
                                             env=dict(os.environ, CEO_HOME=home))
            folder.mkdir()
            for old in (".model.mjs", ".panel.py"):
                (folder / old).write_text("an older plugin's")
            install()
            self.assertEqual(ignore.read_text().splitlines(), patterns)
            self.assertEqual(sorted(p.name for p in folder.iterdir()), [".swiftbarignore", "build.30s.py"])
            self.assertEqual((folder / "build.30s.py").read_bytes(), PLUGIN.read_bytes())
            self.assertTrue(os.access(folder / "build.30s.py", os.X_OK))
            ignore.write_text("mine/*\n*.bak")  # the last line is not ended
            cache.mkdir()
            (cache / "meters.pyc").write_bytes(b"stale")
            for _ in range(2):  # the second adds nothing
                install()
                self.assertEqual(ignore.read_text().splitlines(),
                                 ["mine/*", "*.bak", *(one for one in patterns if one != "*.bak")])
                self.assertFalse(cache.exists())


class Plain(unittest.TestCase):
    def test_a_name_cannot_start_parameters_or_lines(self):
        self.assertNotIn("|", menubar.plain("a | bash=x"))
        self.assertEqual(len(menubar.plain("a\nb").splitlines()), 1)

    def test_a_board_folder_that_cannot_be_listed_is_said_as_feed_rs_says_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            found = menubar.feed(Path(tmp) / "board")
        self.assertEqual(found["files"], [])
        self.assertIn("cannot be read", found["error"])

    def test_a_dangling_link_keeps_its_own_time_as_feed_rs_keeps_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "gone.json"
            link.symlink_to("missing.json")
            os.utime(link, (1762244900, 1762244900), follow_symlinks=False)
            [found] = menubar.feed(Path(tmp))["files"]
        self.assertEqual((found["modified"], found["error"][:14]), (1762244900, "cannot be read"))


if __name__ == "__main__":
    unittest.main()
