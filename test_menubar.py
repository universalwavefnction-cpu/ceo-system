"""The menu bar's plugin (app/menubar/build.30s.py) decides nothing: it gives the board folder, as feed.rs gives it, to the
desk's rulebook (app/ui/model.js) run by Node, and draws the model it returns. On one board folder holding every case of
the rules, its title and what its panel says (the head, the tiles, the pills and the foot) are what the model says; a
rulebook and a drawing beside it, `.model.mjs` and `.panel.py` as tools/menubar.sh installs them, are the ones it runs; a
rulebook that fails still prints a plain title. Each test reads the clock when it builds its folder, never at import. The
chips and the panel's drawing are stood in for, so Pillow need not be here."""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from test_app import MODEL, NODE, RUN, feed

PLUGIN = Path(__file__).resolve().parent / "app" / "menubar" / "build.30s.py"
INSTALLER = Path(__file__).resolve().parent / "tools" / "menubar.sh"
HOUR = 3600


def load(path):
    spec = importlib.util.spec_from_file_location("menubar", path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    return plugin


menubar = load(PLUGIN)


def status(name, *maps, said=60, ticked=60, rows=(), **more):
    """A status file stamped `said` seconds before now and ticked `ticked` before; None leaves the stamp out."""
    return dict(ceo=name, status=dict(rows=[dict(slug=f"{at}", state=state) for at, state in enumerate(rows)]),
                wave={}, maps=list(maps), said=said, ticked=ticked, **more)


def intent(*rows, open=True, proven="none", **stage):
    """One stage of rows: a word is a row in that state, anything else is a row as it stands."""
    return dict(open=open, stages=[dict(proven=proven, **stage, orders=[dict(state=row) if isinstance(row, str) else row
                                                               for row in rows])])


def board(folder):
    """Every case of the rules, stamped from the clock read now; returns that clock, in whole seconds."""
    now = int(time.time())
    stamp = lambda seconds: datetime.fromtimestamp(now - seconds, timezone.utc).isoformat()
    files = {
        "kernel": status("kernel", intent(*["landed"] * 2, *["queued"] * 17, state="running"), intent("landed", proven="passed"),
                         rows=["waiting", "waiting", "running"]),  # the running intent's 2 of 19, 10%, where rounding says 11
        "apart": status("Named apart", intent("landed", "cut", "weird", [1]), said=3 * HOUR, ticked=3 * HOUR,
                        rows=["waiting"]),  # not reached: a cut row, an unknown state, no object
        "closed": status("closed", intent("landed", "landed", proven="passed"), intent("queued", open=False),
                         intent("queued", open="true"), ticked=25 * HOUR),  # stopped a day, its plan owed
        "halted": status("halted", intent("landed", "queued", proven="passed"), ticked=2 * HOUR, rows=["waiting"]),
        "cut": status("only cut", intent("cut")),  # a map that needs nothing
        "bare": dict(status("bare", ticked=3 * 24 * HOUR, rows=["waiting"]), maps=None),  # resting: no maps
        "empty": status("empty", dict(open=True, stages=[]), ticked=2 * HOUR),  # stopped, no stage
        "spent": status("spent", intent("landed", "queued"), spent=dict(back="5pm")),  # its login spent
        "zz-kernel": status("kernel", intent("landed")),  # a second file of one CEO
        "all": status(" ALL ", intent("landed")),
        "notes": [1, 2],
        ".hidden": status("hidden", intent("landed")),
    }
    for name, one in files.items():
        if isinstance(one, dict):
            said, ticked = one.pop("said"), one.pop("ticked")
            one.update({key: stamp(seconds) for key, seconds in (("time", said), ("last_tick", ticked)) if seconds})
        (folder / f"{name}.json").write_text(json.dumps(one))
    (folder / "binary.json").write_bytes(b"\xff\xfe{}")  # not UTF-8
    (folder / "dir.json").mkdir()
    return now


def said(plugin, home, now=None):
    """What plugin's main prints with home as the CEO home, each chip stood in for by its look, and what its panel says."""
    out, panels = io.StringIO(), []
    with mock.patch.dict(os.environ, CEO_HOME=str(home), OS_APPEARANCE="Light"), \
            mock.patch.object(plugin, "chip", lambda look, tok: f"chip:{look}"), \
            mock.patch.object(plugin, "picture", lambda panel, tok: panels.append(panel) or ("panel", 100)), \
            mock.patch.object(plugin.time, "time", return_value=time.time() if now is None else now), \
            contextlib.redirect_stdout(out):
        plugin.main()
    return out.getvalue().splitlines(), (panels or [None])[0]


def words(panel):
    """The panel a line a part, as the owner reads it: the head, each tile, each pill, the foot."""
    head, ask = panel["head"], lambda owed: [f"{owed} ask"] if owed else []
    yield " · ".join([f"{head['share']} {head['said'][0]}", *head["said"][1:], *ask(head["asks"])])
    for one in panel["tiles"]:
        yield " · ".join([f"{one['share']} {one['name']} {one['age']} +{one['top']}", *ask(one["asks"]), *[one["tail"]] * bool(one["tail"])])
    yield from (one["text"] for one in panel["pills"])
    yield panel["foot"]["text"]


def drawn(plugin, home, now=None):
    """The menu's title and divider, then what its panel says a line a part; or the menu as printed, with no panel."""
    lines, panel = said(plugin, home, now)
    return lines if panel is None else [*lines[:2], *words(panel)]


@unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
class MenuBar(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name).resolve()  # as the plugin finds itself: /var is /private/var
        (self.home / "board").mkdir()
        self.now = board(self.home / "board")

    def model(self):
        done = subprocess.run([NODE, "--input-type=module", "-e", RUN % (json.dumps(MODEL.as_uri()), self.now * 1000)],
                              input=json.dumps(feed(self.home / "board")), capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_feed_is_feed_rs_and_the_menu_is_what_the_rulebook_says(self):
        self.assertEqual(menubar.feed(self.home / "board"), feed(self.home / "board"))
        (printed, panel), m = said(menubar, self.home), self.model()
        lines, fleet = drawn(menubar, self.home), m["fleet"]
        self.assertEqual((fleet["percent"], fleet["proven"], fleet["asks"]),
                         (24, dict(passed=3, stages=6, percent=50), 4))  # kernel's live intent, closed, halted, only cut and spent
        self.assertEqual(printed, ["24% · 4 need you | image=chip:stopped", "---", " | image=panel width=468 height=100 " + menubar.OPEN])
        self.assertEqual(lines[2], "24% of the plan has landed · +0 on top · 5 plans · 4 ask")
        apart, day = (next(one["standing"]["why"] for one in m["ceos"] if one["name"] == name) for name in ("Named apart", "closed"))
        halted = next(one["standing"]["why"] for one in m["ceos"] if one["name"] == "halted")
        self.assertEqual(lines[3:9], [
            "– only cut 1m +0 · not checked", "10% kernel 1m +0 · 2 ask · not checked", "50% spent 1m +0 · login spent · back 5pm",
            f"50% Named apart 3h +0 · 1 ask · no answer · {apart}", f"100% closed 1m +0 · stopped · {day}",
            f"50% halted 1m +0 · 1 ask · stopped · {halted}"])  # the desk's order and the desk's words
        tiles = {one["name"]: one for one in panel["tiles"]}
        self.assertEqual(tiles["Named apart"]["look"], "lost")  # not reached: its number hollow
        self.assertEqual([name for name, one in tiles.items() if one["stopped"]], ["closed", "halted"])  # their words in coral
        self.assertEqual(lines[9:-1], ["empty · stopped", "resting: bare"])
        self.assertEqual(panel["pills"][0]["red"], True)
        self.assertRegex(lines[-1], r"^Read \d\d:\d\d · not checked · ")
        self.assertTrue(lines[-1].endswith(" · 6 of 7 reached · unreadable: all, binary, notes, zz-kernel"), lines[-1])
        self.assertFalse(panel["foot"]["live"])  # not all reached: the foot's dot is late
        self.assertEqual([one["name"] for one in m["unreadable"]], ["all", "binary", "notes", "zz-kernel"])

    def test_the_pills_put_a_standing_first_and_say_the_orders_on_top(self):
        board = self.home / "board"
        for old in board.iterdir():
            shutil.rmtree(old) if old.is_dir() else old.unlink()
        now = int(time.time())
        stamp = lambda seconds: datetime.fromtimestamp(now - seconds, timezone.utc).isoformat()
        for name, ticked, top in (("quiet", 60, 2), ("lonely", 2 * 86400, 1), ("one", 60, 1)):
            (board / f"{name}.json").write_text(json.dumps(dict(ceo=name, time=stamp(ticked), last_tick=stamp(ticked), wave={},
                maps=[], status=dict(rows=[]), on_top=[dict(number=f"9{at}", title="x", state="queued") for at in range(top)])))
        lines = drawn(menubar, self.home)
        self.assertEqual(lines[2], "– No signed plan, so no number.")
        self.assertEqual(lines[3:-1], ["lonely · no answer 2d · 1 order", "one · no plan · 1 order", "quiet · no plan · 2 orders"])

    def test_a_rulebook_beside_the_plugin_is_the_one_it_runs(self):
        beside = self.home / "swiftbar"
        beside.mkdir()
        shutil.copy(PLUGIN, beside / "build.30s.py")
        line = "export const RESTING = 24 * 60 * 60 * 1000;"
        rules = MODEL.read_text(encoding="utf-8")
        self.assertIn(line, rules)
        (beside / ".model.mjs").write_text(rules.replace(line, "export const RESTING = 100 * 24 * 60 * 60 * 1000;"))
        copy = load(beside / "build.30s.py")
        self.assertEqual(copy.rulebook(), beside / ".model.mjs")
        self.assertEqual(menubar.rulebook(), MODEL)
        said = drawn(copy, self.home)
        self.assertTrue([line for line in said if line.startswith("bare · ")], said)  # under the changed rule nothing rests
        self.assertFalse([line for line in said if line.startswith("resting:")], said)

    def test_a_drawing_beside_the_plugin_is_the_one_it_runs_and_no_bytecode_is_left(self):
        beside = self.home / "swiftbar"
        beside.mkdir()
        shutil.copy(PLUGIN, beside / "build.30s.py")
        shutil.copy(MODEL, beside / ".model.mjs")
        (beside / ".panel.py").write_text("def draw(said, tok):\n    return 'drawn' + said['head']['share'], 7\n")
        done = subprocess.run([sys.executable, str(beside / "build.30s.py")], capture_output=True, text=True, timeout=60,
                              env={**os.environ, "CEO_HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": ""})
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout.splitlines()[2], " | image=drawn24% width=468 height=7 " + menubar.OPEN)
        self.assertEqual(sorted(path.name for path in beside.iterdir()), [".model.mjs", ".panel.py", "build.30s.py"])

    def test_a_rulebook_that_fails_prints_a_plain_title(self):
        beside = self.home / "swiftbar"
        beside.mkdir()
        shutil.copy(PLUGIN, beside / "build.30s.py")
        (beside / ".model.mjs").write_text("throw new Error('no rules here');\n")
        done = subprocess.run([sys.executable, "-I", str(beside / "build.30s.py")], capture_output=True, text=True,
                              timeout=60, env=dict(os.environ, CEO_HOME=str(self.home)))
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout.splitlines()[0], "Build ! | color=#8a8a8a")
        self.assertIn("no rules here", done.stdout)


class Installer(unittest.TestCase):
    def test_swiftbar_is_told_what_not_to_run_and_the_owners_lines_stay(self):
        patterns = ["__pycache__", "__pycache__/*", "*.pyc", "*.bak", "*.bak-*", "*.orig", "*.tmp", "*~"]
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / "swiftbar"
            ignore, cache = folder / ".swiftbarignore", folder / "__pycache__"
            install = lambda: subprocess.run(["bash", str(INSTALLER)], check=True, capture_output=True, timeout=60,
                                             env=dict(os.environ, CEO_HOME=home))
            install()
            self.assertEqual(ignore.read_text().splitlines(), patterns)
            self.assertEqual((folder / ".panel.py").read_bytes(), (PLUGIN.parent / "panel.py").read_bytes())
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
