"""The menu bar's plugin (app/menubar/build.30s.py) decides nothing: it gives the board folder, as feed.rs gives it, to the
desk's rulebook (app/ui/model.js) run by Node, and draws the model it returns. On one board folder holding every case of
the rules, its title, its rows, its quiet and resting lines and its foot are what the model says; a rulebook beside it,
`.model.mjs` as tools/menubar.sh installs it, is the one it runs; a rulebook that fails still prints a plain title. Each
test reads the clock when it builds its folder, never at import. The chips are stood in for, so Pillow need not be here."""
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


def intent(*rows, open=True, proven="none"):
    """One stage of rows: a word is a row in that state, anything else is a row as it stands."""
    return dict(open=open, stages=[dict(proven=proven, orders=[dict(state=row) if isinstance(row, str) else row
                                                               for row in rows])])


def board(folder):
    """Every case of the rules, stamped from the clock read now; returns that clock, in whole seconds."""
    now = int(time.time())
    stamp = lambda seconds: datetime.fromtimestamp(now - seconds, timezone.utc).isoformat()
    files = {
        "kernel": status("kernel", intent(*["landed"] * 2, *["queued"] * 17), intent("landed", proven="passed"),
                         rows=["waiting", "waiting", "running"]),  # 3 of 20, 15%, where rounding says 16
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


def drawn(plugin, home):
    """What plugin's main prints with home as the CEO home, each chip stood in for by its look."""
    out = io.StringIO()
    with mock.patch.dict(os.environ, CEO_HOME=str(home), OS_APPEARANCE="Light"), \
            mock.patch.object(plugin, "chip", lambda look, tok: f"chip:{look}"), \
            contextlib.redirect_stdout(out):
        plugin.main()
    return out.getvalue().splitlines()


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
        lines, m = drawn(menubar, self.home), self.model()
        fleet = m["fleet"]
        self.assertEqual((fleet["percent"], fleet["proven"], fleet["asks"]),
                         (26, dict(passed=3, stages=6, percent=50), 4))  # kernel, closed, halted, only cut and spent
        self.assertEqual(lines[0], "26% · 4 need you | image=chip:stopped")
        self.assertTrue(lines[2].startswith("26% of the plan · +0 on top | "), lines[2])
        rows = [re.sub(r"\033\[[0-9;]*m", "", line.partition(" | ")[0]) for line in lines if " | image=" in line][1:]
        apart, day = (next(one["standing"]["why"] for one in m["ceos"] if one["name"] == name) for name in ("Named apart", "closed"))
        halted = next(one["standing"]["why"] for one in m["ceos"] if one["name"] == "halted")
        self.assertEqual([" ".join(row.split()) for row in rows], [
            "– only cut 1m +0 not checked", "15% kernel 1m +0 2 need you · not checked", "50% spent 1m +0 login spent · back 5pm",
            f"50% Named apart 3h +0 1 needs you · no answer · {apart}", f"100% closed 1m +0 stopped · {day}",
            f"50% halted 1m +0 1 needs you · stopped · {halted}"])  # the desk's order and the desk's words
        self.assertEqual({row.index("+0") for row in rows}, {rows[0].index("+0")}, rows)  # the columns stand under each other
        self.assertEqual([lines.index(line) for line in lines if line.startswith("Not double-checked |")], [3])  # nothing above it, not even a line
        apart = next(line for line in lines if " Named apart " in line)  # not reached: its row greyed, in its hollow chip
        self.assertIn(" | image=chip:lost color=", apart)
        said = [re.sub(r"\033\[[0-9;]*m", "", line.partition(" | ")[0]) for line in lines]
        self.assertEqual(said[said.index("Open the desk…") - 3:said.index("Open the desk…") - 1],
                         [f"empty · no signed plan · 1m · 0 orders · stopped · {halted}", "Resting: bare"])
        self.assertRegex(said[-1], r"^Read \d\d:\d\d · not checked · ")
        self.assertTrue(said[-1].endswith(" · 6 of 7 reached · unreadable: all, binary, notes, zz-kernel"), said[-1])
        self.assertEqual([one["name"] for one in m["unreadable"]], ["all", "binary", "notes", "zz-kernel"])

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
        said = [line.partition(" | ")[0] for line in drawn(copy, self.home)]
        self.assertTrue([line for line in said if line.startswith("bare · no signed plan · ")], said)  # under the changed rule nothing rests
        self.assertFalse([line for line in said if line.startswith("Resting:")], said)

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
