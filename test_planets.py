"""Each agent as a small planet (order 1039: app/ui/planet.js): what a name gives in Node, any name; and the page itself in headless
Chromium: what is painted, and when, while its agents rest, work and end, through a read of the board, in a hidden window, with
motion off and without a graphics chip. How the planets look is held against the approved ones by the order's own check."""
import json
import re
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import test_agent_recipient as recipient
import test_calm_column as column
import test_open_project as opened
from test_calm_column import MIN, feed

APPROVED = column.ROOT / "design/2026-12-22-see-talk-assign/the-chat/planet.js"  # the public copy has none
KINDS = {"architect", "tester", "finder", "publisher", "researcher", "scribe"}  # what an agent may be; a piece's are its own


@unittest.skipUnless(column.NODE, "node is not installed, and the app's page runs in it")
class Named(unittest.TestCase):
    def node(self, script, given=None):
        done = subprocess.run([column.NODE, "--input-type=module", "-e", f"import * as p from {json.dumps((column.UI / 'planet.js').as_uri())};\n"
                               f"const given = JSON.parse(process.argv[1]); process.stdout.write(JSON.stringify({script}));", json.dumps(given)],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_any_name_has_a_kind_and_a_colour_and_the_ceo_alone_the_one_with_a_ring(self):
        names = ["ceo", "constructor", "to-string", "valueof", "zebra", "a", "x" * 40, "client-finder", "poster", "watch", "courier", "scribe"]
        kinds, hues, ceo = self.node("[given.map(p.kind), [...given, '__proto__', 'Ж', ''].map(p.hue), p.kind(null)]", names)
        self.assertEqual(ceo, "ceo")
        self.assertLessEqual(set(kinds), KINDS, "an agent has the CEO's planet, a piece's or none")
        self.assertEqual(kinds[7:], ["finder", "publisher", "tester", "architect", "scribe"])
        self.assertTrue(all(isinstance(hue, int) and 0 <= hue < 360 for hue in hues), hues)
        self.assertEqual(self.node("given.map(p.kind)", ["worker", "reviewer"]), ["builder", "reviewer"])

    @unittest.skipUnless(APPROVED.exists(), "the approved picture's own code is not in the public copy")
    def test_each_project_of_the_approved_picture_has_its_colour_from_its_name_alone(self):
        table = {name: int(hue) for name, hue in re.findall(r"'?([\w-]+)'?:(\d+)", re.search(r"const HUE=\{(.*?)\}", APPROVED.read_text())[1])}
        self.assertGreater(len(table), 3)
        off = [abs((got - want + 180) % 360 - 180) for got, want in zip(self.node("given.map(p.hue)", list(table)), table.values())]
        self.assertLessEqual(max(off), 4, off)

    def test_a_place_is_silent_or_says_the_role_and_keeps_any_name_whole(self):
        name = "it's <b>\"&"
        silent, said = [column.Tree(html).root["kids"][0]["attrs"] for html in self.node("[p.orb(given, null, 42), p.orb(given, 'worker', 22, true, 'builder')]", name)]
        self.assertEqual((silent["aria-hidden"], silent.get("role"), json.loads(silent["data-orb"])), ("true", None, [name, None, 42, False]))
        self.assertEqual((said.get("aria-hidden"), said["role"], said["aria-label"], json.loads(said["data-orb"])), (None, "img", "builder", [name, "worker", 22, True]))


# Every painting is counted, and the page reads the board only when a step asks it to.
COUNT = """window.setInterval = () => 0; window.painted = 0; for (const [on, names] of [[CanvasRenderingContext2D, ["drawImage", "fill"]], [WebGLRenderingContext, ["drawArrays"]]])
  for (const name of names) { const was = on.prototype[name]; on.prototype[name] = function (...all) { window.painted++; return was.apply(this, all); }; }"""
NO_CHIP = """{ const was = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function (kind, ...all) {
  return kind === "webgl" ? null : was.call(this, kind, ...all); }; }"""
STEPS = """const wait = ms => new Promise(done => setTimeout(done, ms)), calls = async ms => { await js("window.painted = 0"); await wait(ms); return js("window.painted"); };
const media = value => cdp("Emulation.setEmulatedMedia", {features: [{name: "prefers-reduced-motion", value}]});
const hide = on => js(`(Object.defineProperty(document, "hidden", {get: () => ${on}, configurable: true}), document.dispatchEvent(new Event("visibilitychange")), 0)`);
// Each agent's picture as one text, the middle of its canvas opaque; and the canvases themselves, kept to be found again.
const looks = () => js(`[...document.querySelectorAll(".mate .orb")].map(orb => { const c = orb.firstChild; if (!c) return null; const x = c.getContext("2d");
  return x.getImageData(c.width / 2, c.height / 2, 1, 1).data[3] === 255 ? c.toDataURL() : ""; })`);
const keep = () => js('(window.kept = [...document.querySelectorAll(".orb canvas")]).length'), same = () => js('[...document.querySelectorAll(".orb canvas")].map((c, n) => c === window.kept[n])');
const turns = (a, b) => a.map((one, n) => one !== b[n]);
"""


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install "
                                                    "chromium-headless-shell), and the page is driven in it")
class Painted(unittest.TestCase):
    FILES = [opened.project("harbor", [opened.goal("G", 1, 2)], ["watch", "constructor"]),
             opened.project("north", [opened.goal("G", 1, 2)], ["watch"], [("worker", "Paint.", MIN), ("worker", "Sweep.", MIN), ("reviewer", "Light.", MIN)])]

    def drive(self, steps, stand_in=""):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            args = ["--no-sandbox", "--disable-gpu", "--enable-unsafe-swiftshader", "--no-first-run", "--disable-extensions", f"--user-data-dir={profile}",
                    "--allow-file-access-from-files", "--window-size=1280,800", "--remote-debugging-pipe", "about:blank"]
            told = dict(chrome=column.CHROME, args=args, page=(column.UI / "index.html").as_uri(),
                        standIn=opened.STAND_IN.replace("__BOARD__", json.dumps(feed(*self.FILES))) + COUNT + stand_in)
            script = recipient.DRIVER.replace("__STEPS__", opened.STEPS + STEPS + steps + 'return {seen, errors: await js("window.errors")};')
            done = subprocess.run([column.NODE, "--input-type=module", "-", json.dumps(told)], input=script, capture_output=True, text=True,
                                  timeout=300, env=column.CHROME_ENV)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        got = json.loads(done.stdout)
        self.assertEqual(got["errors"], [], "the page raised an error")
        return got["seen"]

    def test_an_agent_is_painted_once_turns_only_while_it_works_and_never_starts_again_at_a_read(self):
        got = self.drive("""await media("reduce"); await tap(row("harbor")); await until('document.querySelectorAll(".mate small").length === 3'); const stood = await looks();
seen.whole = stood.map(one => !!one); seen.apart = new Set(stood).size; await keep(); await js("window.painted = 0"); await read(); seen.read = [await js("window.painted"), await same()];
await tap('.mate[data-mate="constructor"]'); await tap(".give input"); await write("Go"); await enter(); await until("window.runs?.length === 1"); await read();
seen.off = [await calls(400), turns(stood, await looks())]; await media("no-preference"); await until("window.painted > 0"); seen.on = turns(stood, await looks());
await keep(); await read(); seen.kept = await same(); await hide(true); await wait(300); await js('crew("harbor", "watch", "constructor", "zebra")'); const held = await looks();
await js("window.painted = 0"); await read(); await until('document.querySelectorAll(".mate").length === 4'); await wait(400); seen.hidden = [await js("window.painted"), (await looks()).length];
await hide(false); await until('!document.querySelector(".orb:empty")'); await until("window.painted > 0"); seen.shown = (await looks()).map(one => !!one);
await js('(window.runs[0].yes("done"), 0)'); await until('!document.querySelector(".mate.busy")'); await wait(100); seen.ended = [await calls(400), turns(stood, (await looks()).slice(0, 3))];""")
        self.assertEqual(got, dict(whole=[True] * 3, apart=3, read=[0, [True] * 5], off=[0, [False] * 3], on=[False, False, True], kept=[True] * 5,  # the open project's three and the other row's two
                                   hidden=[0, 4], shown=[True] * 4, ended=[0, [False] * 3]))

    def test_the_pieces_that_move_turn_at_little_cost_and_two_of_one_kind_as_one(self):
        got = self.drive("""await tap(row("north")); await until('document.querySelectorAll(".goal .orb canvas").length === 3'); await wait(300); seen.calls = await calls(2000) / 2;
seen.one = await js(`(([a, b, c]) => [a === b, b === c])([...document.querySelectorAll(".goal .orb canvas")].map(c => c.toDataURL()))`);
seen.says = await js('[...document.querySelectorAll(".goal .orb")].map(orb => orb.getAttribute("aria-label"))'); await tap(row("north")); await wait(300); seen.shut = await calls(400);""")
        self.assertGreater(got["calls"], 0, "no piece that moves turns")
        self.assertLessEqual(got["calls"], 60, "the turning planets are painted too often")
        self.assertEqual((got["one"], got["says"], got["shut"]), ([True, False], ["builder", "builder", "reviewer"], 0))

    def test_without_a_graphics_chip_each_is_a_plain_disc_painted_once(self):
        got = self.drive("""await tap(row("north")); await until('document.querySelectorAll(".place .orb canvas").length === 5'); seen.whole = (await looks()).map(one => !!one); seen.calls = await calls(500);""", NO_CHIP)
        self.assertEqual(got, dict(whole=[True, True], calls=0))

    def test_a_closed_row_turns_only_its_agent_at_work_by_the_board_or_by_his_line_and_a_reader_hears_which(self):
        got = self.drive("""const ends = () => js(`[...document.querySelectorAll('${row("harbor")} .orb')].map(orb => orb.firstChild?.toDataURL() ?? "")`), H = row("harbor");
const heard = async () => { await cdp("Accessibility.enable"); return (await cdp("Accessibility.getFullAXTree")).nodes.filter(n => n.role?.value === "button").map(n => n.name.value).find(name => name.startsWith("harbor")); };
const board = at => js(`((file, s) => { s = JSON.parse(file.text); s.staff[0].working = ${at}; file.text = JSON.stringify(s); })(its("harbor")), 0`);
await until('!document.querySelector(".orb:empty")'); const stood = await ends(); seen.whole = stood.map(one => !!one); seen.rest = [await calls(400), /working/.test(await heard())];
await js("window.painted = 0"); await read(); seen.read = await js("window.painted"); await board("new Date().toISOString()"); await read(); await wait(500);
seen.on = [turns(stood, await ends()), (await heard()).split(" ago ")[1]]; const pace = await calls(2000) / 2; seen.pace = pace > 0 && pace <= 24;
await media("reduce"); await wait(100); const held = await ends(); seen.off = [await calls(400), turns(held, await ends())]; await media("no-preference"); await until("window.painted > 0");
await hide(true); await wait(200); seen.hidden = await calls(400); await hide(false); await board("null"); await read(); seen.ended = [await calls(400), turns(stood, await ends())];
await tap(H); await tap('.mate[data-mate="constructor"]'); await tap(".give input"); await write("Go"); await enter(); await until("window.runs?.length === 1"); await js(`document.querySelector('${H}').click()`); await rest();
await until(`document.querySelectorAll('${H} .orb canvas').length === 3`); await wait(500); seen.line = [turns(stood, await ends()), (await heard()).split(" ago ")[1]];""")
        self.assertEqual(got, dict(whole=[True] * 3, rest=[0, False], read=0, on=[[False, True, False], "Watch working"], pace=True, off=[0, [False] * 3], hidden=0,
                                   ended=[0, [False] * 3], line=[[False, False, True], "Constructor working"]))

    CREW = [opened.project("harbor", [opened.goal("G", 1, 2)], ["watch", *(f"scribe {n}" for n in range(6))]), opened.project("north", [opened.goal("G", 1, 2)]),
            opened.project("quay", [opened.goal("G", 1, 2)], ["watch", "poster"], [("worker", "Paint.", MIN)] * 12)]
    ENDS = """seen.%s = []; for (const [w, h] of [[1280, 800], [960, 700], [400, 800]]) { await size(w, h); await rest(); seen.%s.push(await js(`[...document.querySelectorAll(".pr")].map(pr => {
  const box = q => [...pr.querySelectorAll(q)].map(el => el.getBoundingClientRect()).filter(b => b.width > 1), [bar] = box(".lb"), [age] = box(".pu"), [end] = box(".mv"), orbs = box(".orb"), edge = pr.getBoundingClientRect().right - 14;
  const last = orbs.at(-1) ?? end, first = orbs[0] ?? end; return [orbs.length, !first || age.right + 4 <= first.left && bar.right < age.left && Math.abs(last.right - edge) < 1, orbs.every((b, n) => b.width === 15 && b.height === 15 && (!n || b.left - orbs[n - 1].left === 12))]; })`)); }"""

    def test_five_agents_stand_clear_of_the_longest_age_at_every_width_and_leave_a_narrow_page(self):
        now = (datetime.now(timezone.utc) + timedelta(seconds=40)).isoformat()  # drawn on a slow machine too, it is still under a minute old
        self.FILES = [{**json.loads(json.dumps(file)), "time": now} for file in self.CREW]
        got = self.drive(self.ENDS % ("shut", "shut") + """await size(1280, 800); await tap(row("quay")); seen.age = await js('document.querySelector(".pu").innerText');""" + self.ENDS % ("open", "open"))
        self.assertEqual(got["age"], "under 1 min ago")
        self.assertEqual(got["shut"], [[[5, True, True], [1, True, True], [3, True, True]]] * 2 + [[[0, True, True]] * 3])
        self.assertEqual(got["open"], [[[5, True, True], [1, True, True], [0, True, True]]] * 2 + [[[0, True, True]] * 3], "twelve moving, beside the longest age")


if __name__ == "__main__":
    unittest.main()
