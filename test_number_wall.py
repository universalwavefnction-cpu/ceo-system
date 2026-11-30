"""The Number wall: one number a project, wearing how far to trust it. On one board folder holding every look a number can
wear, through the app's model.js and wall.js in Node and the menu bar's plugin: each number's look, the weakest fact first;
a tile per project with its facts and its foot; a head pooling the reached plans in their weakest look, saying whom it does
not vouch for and whom it leaves out; the menu bar's rows in order of trust. Invented projects, read at one clock."""
import base64, contextlib, importlib.util, io, json, os, re, subprocess, tempfile, time, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from test_app import NODE, feed
from test_menubar import load

KERNEL = Path(__file__).resolve().parent
UI = KERNEL / "app" / "ui"
SHOW = """import {model} from %s; import {desk} from %s;
const m = model(JSON.parse(process.argv[1]), Number(process.argv[2]));
process.stdout.write(JSON.stringify({fleet: m.fleet, looks: Object.fromEntries(m.ceos.map(one => [one.name, one.look])), html: desk(m, "", "")}));"""
DAY = 86400
LOOKS = ("fresh", "ageing", "disagree", "unchecked", "stopped", "spent", "lost")
plugin = load(KERNEL / "app" / "menubar" / "build.30s.py")
bare = lambda text: re.sub(r"\033\[[0-9;]*m", "", text)


class NumberWall(unittest.TestCase):
    def setUp(self):
        self.assertTrue(NODE, "the app's rules run in Node")
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home, self.now = Path(scratch.name).resolve(), int(time.time())
        (self.home / "board").mkdir()

    def stamp(self, seconds):
        return datetime.fromtimestamp(self.now - seconds, timezone.utc).isoformat()

    def ceo(self, name, landed, needed, *, age=60, tick=60, check="agree", owed=0, top=0, work=0, **more):
        """A status file read age seconds ago, its CEO's last pass tick seconds ago, needed orders on its map (none: no plan)."""
        rows = [dict(state="landed")] * landed + [dict(state="queued")] * (needed - landed)
        counted, sha = dict(stages=1 if needed else 0, landed=landed, all=needed), f"{len(name):040x}"
        said = {"agree": {"check": dict(main=sha, at=self.stamp(age), **counted)}, "none": {},
                "disagree": {"check": dict(main=sha, at=self.stamp(age), **{**counted, "landed": landed + 1})}}[check]
        return dict(ceo=name, time=self.stamp(age), last_tick=self.stamp(tick), main=sha, wave={}, **said,
                    maps=[dict(open=True, stages=[dict(proven="none", orders=rows)])] if needed else [],
                    status=dict(rows=[dict(slug=f"{n:03d}-ask", state="waiting", question="Which way?") for n in range(owed)],
                                agents=[dict(slug="001-a", role="worker")] * work),
                    on_top=[dict(number=f"{900 + n}", title="On top", state="queued") for n in range(top)], **more)

    def board(self, *files):
        for old in (self.home / "board").iterdir():
            old.unlink()
        for one in files:
            (self.home / "board" / f"{one['ceo']}.json").write_text(json.dumps(one))

    def every(self, owed=1):
        self.board(self.ceo("north", 12, 12, age=75, owed=owed, top=5), self.ceo("harbor", 24, 25, age=116, top=8),
                   self.ceo("orchard", 9, 13, age=720, top=3), self.ceo("atlas", 46, 50, age=55, check="disagree", owed=owed, top=6),
                   self.ceo("beacon", 41, 50, age=3 * DAY, tick=3 * DAY, check="none", top=4),
                   self.ceo("lab", 5, 10, check="none", top=2), self.ceo("ridge", 7, 10, tick=7200, top=1),
                   self.ceo("summit", 3, 4, spent=dict(back="5pm")), self.ceo("meadow", 0, 0, top=3),
                   self.ceo("quarry", 0, 0, tick=3 * DAY))

    def wall(self):
        code = SHOW % tuple(json.dumps((UI / name).as_uri()) for name in ("model.js", "wall.js"))
        done = subprocess.run([NODE, "--input-type=module", "-e", code, "--", json.dumps(feed(self.home / "board")),
                               str(self.now * 1000)], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        seen = json.loads(done.stdout)
        seen["head"] = seen["html"].split('<section class="hero"', 1)[1].split("</section>", 1)[0]
        seen["tiles"] = {name: (look, body) for name, look, body in re.findall(
            r'<button class="tile" data-ceo="([^"]+)" data-look="(\w+)">(.*?)</button>', seen["html"], re.S)}
        return seen

    def menu(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, CEO_HOME=str(self.home), OS_APPEARANCE="Light"), contextlib.redirect_stdout(out), \
                mock.patch("time.time", return_value=self.now), mock.patch.object(plugin, "chip", lambda look, tok: f"chip:{look}"):
            plugin.main()
        return out.getvalue().splitlines()

    def test_a_number_wears_its_weakest_fact(self):
        old, stopped, spent = dict(age=720), dict(tick=7200), dict(spent=dict(back="5pm"))
        cases = dict(fresh=({}, "fresh"), ageing=(old, "ageing"), unchecked=(dict(check="none"), "unchecked"),
                     oldunchecked=(dict(old, check="none"), "unchecked"), spent=(spent, "spent"),
                     spentunchecked=(dict(spent, check="none", **old), "spent"), stopped=(stopped, "stopped"),
                     stoppedspent=(dict(stopped, **spent), "stopped"), stoppedoff=(dict(stopped, check="disagree"), "disagree"),
                     spentoff=(dict(spent, check="disagree"), "disagree"), lostoff=(dict(age=901, check="disagree"), "lost"),
                     lost=(dict(age=901, tick=901, **spent), "lost"))
        self.board(*(self.ceo(name, 1, 2, **how) for name, (how, _) in cases.items()))
        seen = self.wall()
        self.assertEqual(seen["looks"], {name: look for name, (_, look) in cases.items()})
        # A fact under another's look still shows: an unchecked number's age in amber, why a disagreeing one does not move.
        self.assertIn('data-age="ageing"><i class="dot ageing"></i><span><b>Ageing</b> · read 12 min ago', seen["tiles"]["oldunchecked"][1])
        self.assertIn('data-standing="Stopped"', seen["tiles"]["stoppedoff"][1])
        rows = [" ".join(bare(line.partition(" | ")[0]).split()) for line in self.menu()]
        self.assertTrue([row for row in rows if row.startswith("50% stoppedoff 1m +0 counts disagree · stopped · no pass since ")], rows)
        self.assertNotIn("data-check", seen["tiles"]["lostoff"][1])
        self.assertFalse([name for name in ("spent", "spentoff") if "Login spent</b> · back 5pm" not in seen["tiles"][name][1]])

    def test_the_fleet_wears_the_weakest_look_of_the_plans_reached(self):
        add = [self.ceo("a", 1, 2), self.ceo("gone", 1, 2, age=901), self.ceo("bare", 0, 0, check="none")]
        for name, look, more in (("a", "fresh", {}), ("b", "ageing", dict(age=720)), ("c", "unchecked", dict(check="none")),
                                 ("d", "spent", dict(spent={})), ("e", "stopped", dict(tick=7200)), ("f", "disagree", dict(check="disagree"))):
            add += [] if name == "a" else [self.ceo(name, 1, 2, **more)]
            self.board(*add)
            fleet = self.wall()["fleet"]
            self.assertEqual((fleet["look"], fleet["left"]), (look, ["gone"]))
        self.assertEqual(fleet["unvouched"], [dict(name=name, look=look) for name, look in (
            ("f", "disagree"), ("e", "stopped"), ("d", "spent"), ("c", "unchecked"))])  # weakest first

    def test_a_tile_a_project_its_number_its_facts_and_its_foot(self):
        self.every()
        seen = self.wall()
        tile = {name: body for name, (_, body) in seen["tiles"].items()}
        self.assertEqual(list(tile), ["atlas", "harbor", "lab", "north", "orchard", "summit", "beacon", "ridge", "meadow"])
        for name, look, percent in (("north", "fresh", 100), ("harbor", "fresh", 96), ("orchard", "ageing", 69), ("atlas", "disagree", 92),
                                    ("beacon", "lost", 82), ("lab", "unchecked", 50), ("summit", "spent", 75), ("ridge", "stopped", 70)):
            self.assertIn(f'<span class="n" data-share data-look="{look}">{percent}<small>%</small></span>', tile[name])
        self.assertIn("data-no-plan>No signed plan, so no number<", tile["meadow"])
        self.assertNotIn("data-share", tile["meadow"])
        self.assertEqual({name: re.findall(r"<em>(.*?)</em>", body) for name, body in tile.items() if "<em>" in body}, dict(
            atlas=["counts disagree"], beacon=["last known"], lab=["not checked"], summit=["login spent"], ridge=["stopped"]))
        self.assertIn("<b>Fresh</b> · read 75 s ago", tile["north"])
        self.assertRegex(tile["beacon"], r"<b>Not reached</b> · since \d+ \w+, \d\d:\d\d<")
        self.assertRegex(tile["north"], r'<span data-check="agree">checked \d\d:\d\d<')
        self.assertIn('title="the board counts 46 of 50, 1 stage; the recount 47 of 50, 1 stage" data-check="disagree">the counts disagree<',
                      tile["atlas"])
        self.assertIn('title="the file holds no recount" data-check="none">not checked<', tile["lab"])
        self.assertIn('data-standing="Login spent"><i class="dot yellow"></i><span><b>Login spent</b> · back 5pm<', tile["summit"])
        self.assertRegex(tile["ridge"], r'data-standing="Stopped"><i class="dot red"></i><span><b>Stopped</b> · no pass since \d+ \w+<')
        self.assertEqual([name for name, body in tile.items() if "data-standing" in body], ["summit", "ridge"])
        self.assertEqual([name for name, body in tile.items() if 'class="badge"' in body], ["atlas", "north"])
        self.assertIn("12 <small>of 12 landed</small>", tile["north"])
        self.assertIn('data-on-top="5">On top<b>+5 <small>more</small>', tile["north"])
        self.assertIn('data-on-top="3">Orders<b>3 <small>orders</small>', tile["meadow"])
        self.assertIn('data-resting><b>Resting</b><span data-rest="quarry">quarry, since ', seen["html"])

    def test_a_hostile_name_is_text_on_its_tile_and_in_the_head(self):
        name = '<b>"x"'
        self.board(dict(self.ceo("odd", 1, 2, check="none", owed=1), ceo=name), dict(self.ceo("far", 1, 2, age=901), ceo="<i>far"))
        seen = self.wall()
        self.assertNotIn(name, seen["html"])
        self.assertNotIn("<i>far", seen["html"])
        self.assertIn("&lt;b&gt;&quot;x&quot; (not checked). Left out: &lt;i&gt;far (not reached).", seen["head"])

    def test_the_head_pools_the_reached_plans_and_says_whom_it_does_not_vouch_for(self):
        self.every()
        seen = self.wall()
        head, fleet = seen["head"], seen["fleet"]
        self.assertEqual((fleet["plans"], fleet["landed"], fleet["all"], fleet["percent"], fleet["look"]), (7, 106, 124, 85, "disagree"))
        self.assertIn('<span class="n" data-share data-look="disagree">85<small>%</small></span>', head)
        self.assertIn("<b>of the plan:</b> 106 of 124 orders in 7 signed plans have landed.", head)
        self.assertIn("<small>Not double-checked: atlas (counts disagree), ridge (stopped), summit (login spent), lab (not checked). "
                      "Left out: beacon (not reached).</small>", head)
        self.assertIn('<p class="more" data-on-top="32"><b>+32</b>more on top</p>', head)
        self.assertIn('<button class="asks" data-asks="2" data-door="atlas"><b>2</b><span>need you<small>open atlas\'s questions<', head)
        self.assertRegex(seen["html"].split("</header>")[0], r"Read <b>\d\d:\d\d</b> · <span data-oldest>oldest reading 12 min</span> · 8 of 9 reached<")
        self.every(owed=0)
        calm = self.wall()
        self.assertNotIn('class="asks"', calm["html"])
        self.assertNotIn('class="badge"', calm["html"])
        self.board(self.ceo("a", 1, 2, work=2))
        head = self.wall()["head"]
        self.assertIn("1 of 2 orders in 1 signed plan has landed.<small>2 at work now.</small>", head)  # no list with no member
        self.board(self.ceo("a", 1, 2))
        self.assertNotIn("<small>2", self.wall()["head"].replace("<small>%</small>", ""))
        for files, says in (([self.ceo("a", 1, 2, age=901)], "No signed plan is reached, so no number."), ([], "No signed plan, so no number.")):
            self.board(*files)
            seen = self.wall()
            self.assertIn(says, seen["head"])
            self.assertEqual((seen["fleet"]["look"], seen["fleet"]["percent"]), (None, None))

    def test_the_menu_bars_number_leads_and_its_rows_fall_in_order_of_trust(self):
        self.every()
        lines = self.menu()
        said = [bare(line.partition(" | ")[0]) for line in lines]
        self.assertEqual((lines[0], said[2]), ("85%≠ · 2 need you | image=chip:disagree", "85%≠ of the plan · +32 on top"))
        rows = [(line.split(" | image=chip:")[1].split()[0], " ".join(bare(line.partition(" | ")[0]).split())) for line in lines
                if " | image=chip:" in line][1:]
        when = [re.sub(r"\d+ [A-Z][a-z]{2}(, \d\d:\d\d)?$", "then", text) for _, text in rows]
        self.assertEqual(list(zip((look for look, _ in rows), when)), [
            ("fresh", "96% harbor 2m +8"), ("fresh", "100% north 1m +5 1 needs you"), ("ageing", "69% orchard 12m +3 ageing"),
            ("disagree", "92% atlas 1m +6 1 needs you · counts disagree"), ("unchecked", "50% lab 1m +2 not checked"),
            ("spent", "75% summit 1m +0 login spent · back 5pm"), ("lost", "82% beacon 3d +4 no answer · last answered then"),
            ("stopped", "70% ridge 1m +1 stopped · no pass since then")])
        at = said.index("Not double-checked")
        self.assertEqual(said[at - 1], "---")
        self.assertIn("orchard", said[at - 2])
        self.assertIn("atlas", said[at + 1])
        self.assertTrue([line for line in lines if "\033[31mstopped · no pass since " in line], "a stopped row's word is not red")
        self.assertTrue([line for line in lines if "\033[33mageing\033[0m" in line], "an ageing row's word is not amber")
        self.assertEqual([line.count(" color=") for line in lines if " image=chip:" in line], [0, 0, 0, 0, 0, 0, 0, 1, 0])
        self.assertIn("meadow · no signed plan · 1m · 3 orders", said)
        self.assertIn("Resting: quarry", said)
        self.assertRegex(said[-1], r"^Read \d\d:\d\d · the counts disagree: atlas · 8 of 9 reached$")
        self.board(self.ceo("a", 1, 2, owed=1), self.ceo("b", 1, 2, age=600))
        said = [bare(line.partition(" | ")[0]) for line in self.menu()]
        self.assertEqual(said[0], "50% · 1 needs you")
        self.assertNotIn("Not double-checked", said)
        self.assertEqual(said[-1], time.strftime("Read %H:%M", time.localtime((self.home / "board" / "b.json").stat().st_mtime))
                         + time.strftime(" · checked %H:%M · 2 of 2 reached", time.localtime(self.now - 600)))  # the oldest recount

    def test_with_no_plan_vouched_for_no_line_comes_before_the_heading(self):
        self.board(self.ceo("orchard", 1, 2, check="none"))
        said = [bare(line.partition(" | ")[0]) for line in self.menu()]
        at = said.index("Not double-checked")
        self.assertEqual(said[at - 1], "50% of the plan · +0 on top")  # the heading follows the number row, no line between
        self.assertIn("orchard", said[at + 1])

    def test_no_word_the_owner_reads_says_vouch(self):
        self.every()
        said = [self.wall()["html"], *self.menu()]
        self.assertEqual([text for text in said if "vouch" in text.lower()], [])
        self.assertTrue([text for text in said if "Not double-checked" in text])

    def test_a_row_says_its_age_in_minutes_hours_then_days(self):
        wanted = {None: "–", 0: "1m", 116: "2m", 3560: "59m", 3599: "1h", 47 * 3600: "47h", 48 * 3600: "2d", 3 * DAY: "3d"}
        self.assertEqual({age: plugin.age(None if age is None else age * 1000) for age in wanted}, wanted)

    def test_each_look_is_drawn(self):
        css = (UI / "wall.css").read_text()
        for look, says in dict(fresh="linear-gradient(100deg", ageing="3px solid var(--late)", disagree="repeating-linear-gradient(135deg",
                               unchecked="var(--ink-3)", stopped="var(--coral)", spent="var(--late)",
                               lost="-webkit-text-stroke: 1.6px var(--stale)").items():
            [rule] = re.findall(rf'(?m)^\.n\[data-look="{look}"\][^{{]*\{{([^}}]*)\}}', css)
            self.assertIn(says, rule)
        if importlib.util.find_spec("PIL"):  # Pillow draws the chips on the Mac alone
            for tok in plugin.TOKENS.values():
                images = [base64.b64decode(plugin.chip(look, tok)) for look in LOOKS]
                self.assertEqual(len(set(images)), 7)
                self.assertEqual({one[16:24] for one in images}, {(32).to_bytes(4, "big") * 2})

    def test_a_long_name_in_the_heads_notes_wraps_inside_its_column(self):
        # A 53-letter name has no break to shrink at: unwrapped, it ran under "more on top" and "Need you" at 960 px.
        [rule] = re.findall(r'(?m)^\.home \.say \{([^}]*)\}', (UI / "wall.css").read_text())
        self.assertIn("min-width: 0", rule)
        self.assertIn("overflow-wrap: anywhere", rule)

    def test_a_long_name_in_the_need_you_button_wraps_and_the_button_shrinks_before_the_summary_does(self):
        # A 126-letter name in "open <name>'s questions" has no break: the button grew to 1,084 px at 960 and the summary shrank to 0.
        css = (UI / "wall.css").read_text()
        [button] = re.findall(r'(?m)^\.home \.asks \{([^}]*)\}', css)
        for says in ("flex: 0 1 auto", "min-width: 0", "max-width: 40%"):
            self.assertIn(says, button)
        [words] = re.findall(r'(?m)^\.home \.asks span \{([^}]*)\}', css)
        self.assertIn("min-width: 0", words)
        self.assertIn("overflow-wrap: anywhere", words)

    def test_the_ring_look_is_gone(self):
        for name in ("rings.js", "rings.css"):
            self.assertFalse((UI / name).exists(), name)
        self.assertFalse([path.name for path in UI.iterdir() if "rings" in path.read_text(encoding="utf-8")])


if __name__ == "__main__":
    unittest.main()
