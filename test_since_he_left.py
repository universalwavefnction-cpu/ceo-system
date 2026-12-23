"""A thin ring marks what waits for him, and what landed while he was away is said once (order 1176: app/ui/since.js, place.css, staff.js): the
page itself in headless Chromium, with the form of test_planets.py. Its board, its clock, whether its window is in front and when the board is read
again are the test's; his hand is real keys, presses and the wheel. How thin and how even the ring is drawn is held by the order's own check."""
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import test_agent_recipient as recipient
import test_calm_column as column
import test_open_project as opened
import test_planets as planets

NOON = datetime(2026, 12, 22, 12, tzinfo=timezone(timedelta(hours=5, minutes=30)))


def at(minute):
    return minute if minute is None or isinstance(minute, str) else (NOON + timedelta(minutes=minute)).isoformat()


def port(name, read, *landed, staff=(), shut=()):
    """A project's status file, read `read` minutes after noon; landed: its open goal's pieces (number, title, minute), shut: those of one closed since."""
    file = opened.project(name, [opened.goal("Quay", 1, 9)], staff)
    goals = [("intents/quay.md", landed), ("intents/shut.md", shut)]
    return {**file, "time": at(read), "maps": [dict(intent=goal, open=goal == "intents/quay.md", stages=[dict(orders=[
        dict(number=number, title=title, state="landed", merged_at=at(minute)) for number, title, minute in all_])]) for goal, all_ in goals]}


def agent(name, *states):
    return {**opened.member(name, "1d"), "pieces": [dict(key=f"{name}{n}", file="a.md", what="Send it", act="send", state=state, said="") for n, state in enumerate(states)]}


# The board outlives a closing of the page, in window.name; it is noon for his Mac; the page's own timer runs only when a step says so.
SCENE = """for (const kind of ["pagehide", "visibilitychange", "blur"]) addEventListener(kind, event => window.old && event.stopImmediatePropagation(), true);  // it ends without a word
if (window.name) board.files = JSON.parse(window.name);
window.put = files => { for (const file of files) { const n = board.files.findIndex(one => one.name === file.name); n < 0 ? board.files.push(file) : board.files[n] = file; }
  window.name = JSON.stringify(board.files); return 0; };
window.front = true; window.covered = false; document.hasFocus = () => window.front; Object.defineProperty(document, "hidden", {get: () => window.covered});
window.polls = []; window.setInterval = go => polls.push(go); window.feeds = 0;
{ const ask = __TAURI__.core.invoke; __TAURI__.core.invoke = async (name, args) => { const said = await ask(name, args); if (name === "feed") { await window.slow; feeds++; }
  return {talk: '{"found": false}', piece: '{"state": "waiting", "text": "Hello.", "said": "", "why": null, "locked": null, "size": 6}'}[name] ?? said; }; }
{ const Real = Date, now = () => __NOON__ + performance.now(); window.Date = class extends Real { constructor(...all) { all.length ? super(...all) : super(now()); } static now() { return now(); } }; }
"""
STEPS = """const given = __GIVEN__, put = name => js(`put(${JSON.stringify(given[name])})`), wait = ms => new Promise(done => setTimeout(done, ms));
const drawn = async act => { const n = await js("feeds"); await js(`(${act}, 0)`); await until(`feeds > ${n}`); await wait(80); };
const poll = () => drawn("polls.forEach(go => go())"), leave = () => js('(front = false, dispatchEvent(new Event("blur")), 0)'), back = () => drawn('front = true, dispatchEvent(new Event("focus"))');
const away = async name => { await leave(); if (name) await put(name); await back(); };
const says = () => js('Object.fromEntries([...document.querySelectorAll(".pr")].filter(el => el.querySelector(".new")).map(el => [el.dataset.proj, el.querySelector(".new").textContent]))');
const again = async () => { await js("(window.old = 1, 0)"); await cdp("Page.navigate", {url: page}); await until('!window.old && document.querySelectorAll(".pr").length > 1'); await wait(150); };
const named = () => js('[...document.querySelectorAll(".place .came, .place .then")].map(el => el.textContent)');
const wheel = async deltaY => { const [x, y] = await js('(b => [b.x + 60, b.y + 60])(document.querySelector(".plist").getBoundingClientRect())'); await cdp("Input.dispatchMouseEvent", {type: "mouseWheel", x, y, deltaX: 0, deltaY}); };
"""


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install "
                                                    "chromium-headless-shell), and the page is driven in it")
class SinceHeLeft(unittest.TestCase):
    def drive(self, steps, first, **given):
        files = lambda ports: column.feed(*ports)["files"]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            args = ["--no-sandbox", "--disable-gpu", "--enable-unsafe-swiftshader", "--no-first-run", "--disable-extensions", f"--user-data-dir={profile}",
                    "--allow-file-access-from-files", "--window-size=1280,800", "--remote-debugging-pipe", "about:blank"]
            stand_in = opened.STAND_IN.replace("__BOARD__", json.dumps(column.feed(*first))) + planets.COUNT + SCENE.replace("__NOON__", str(int(NOON.timestamp() * 1000)))
            told = dict(chrome=column.CHROME, args=args, page=(column.UI / "index.html").as_uri(), standIn=stand_in)
            script = opened.STEPS + STEPS.replace("__GIVEN__", json.dumps({name: files(ports) for name, ports in given.items()})) + steps
            done = subprocess.run([column.NODE, "--input-type=module", "-", json.dumps(told)], capture_output=True, text=True, timeout=300,
                                  input=recipient.DRIVER.replace("__STEPS__", script + 'return {seen, errors: await js("window.errors")};'),
                                  env={**column.CHROME_ENV, "TZ": "Asia/Kolkata"})
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        got = json.loads(done.stdout)
        self.assertEqual(got["errors"], [], "the page raised an error")
        return got["seen"]

    OLD = ("001", "Lay the stone", -300)
    TWO = (OLD, ("002", "Light the lamp", -9), ("003", "Hang the bell, round 2, after review.", -5))
    NORTH = port("north", -60, OLD)

    def test_what_landed_is_said_once_for_as_long_as_he_stays_and_never_again_after_the_app_closed(self):
        more = [(f"0{n}", f"Piece {n}", n - 40) for n in range(10, 15)]
        got = self.drive("""seen.first = await says(); await away("two"); seen.two = await says(); await tap(row("harbor")); seen.named = await named(); await tap(row("harbor"));
await poll(); await wait(600); seen.stays = await says(); await leave(); await put("third"); await poll(); seen.behind = await says(); await back(); seen.third = await says(); await away(); seen.seen = await says();
await again(); seen.closed = await says(); await put("late"); await again(); seen.late = await says(); await again(); seen.told = await says();
await away("many"); await tap(row("harbor")); seen.many = [await says(), await named()]; await leave(); await js('(localStorage.setItem("seen", "[7"), 0)'); await again(); seen.lost = await says();""",
                         [port("harbor", -60, self.OLD), self.NORTH], two=[port("harbor", -2, *self.TWO)], third=[port("harbor", -1, *self.TWO, ("021", "Ring it", -1.5))],
                         # the third's round has another title now; two reach the board late: one of the lamp's very second, one older than all he saw
                         late=[port("harbor", 1, self.OLD, self.TWO[1], ("003", "The bell hangs", -5), ("004", "Oil the hinge", -9), ("005", "Sweep", -30))],
                         many=[port("harbor", 2, *more, shut=[("020", "The last stone", 1.5)])])
        two = {"harbor": "2 landed since 11:00"}
        self.assertEqual((got["first"], got["two"], got["stays"]), ({}, two, two), "not said, or gone while he stays")
        self.assertEqual((got["behind"], got["third"]), ({"harbor": "3 landed since 11:00"}, {"harbor": "1 landed since 11:58"}), "they go at his return, not as he leaves")
        self.assertEqual(got["named"], ["Landed: Hang the bell", "Landed: Light the lamp"], "the open project does not name them, the newest first")
        self.assertEqual((got["seen"], got["closed"]), ({}, {}), "said a second time")
        self.assertEqual((got["late"], got["told"]), ({"harbor": "2 landed since 11:30"}, {}), "a piece that reached the board late is lost, or an old one is said again")
        self.assertEqual(got["many"], [{"harbor": "6 landed since 11:30"}, ["Landed: The last stone", "Landed: Piece 14", "Landed: Piece 13", "and 3 more landed"]])
        self.assertEqual(got["lost"], {}, "what is kept cannot be read, and each project is new again")

    def test_what_comes_while_he_is_out_of_the_room_or_out_of_his_sight_waits_for_him(self):
        low = [port(f"p{n}", -60, self.OLD) for n in range(10, 28)]
        got = self.drive("""const twice = async () => { await away(); const one = await says(); await away(); return [one, await says()]; };
await put("one"); await poll(); await cdp("Input.dispatchMouseEvent", {type: "mouseMoved", x: 400, y: 300}); await wait(500); seen.came = await says(); seen.room = await twice();
await away("low"); seen.low = await twice(); await wheel(2000); await wait(600); seen.wheel = [await says(), ...await twice()]; await wheel(-2000); await wait(600);
await tap(row("harbor")); await tap(".mate:not([data-mate])"); await away("chat"); await away(); await escape(); await wait(600); seen.chat = await says(); await away(); seen.after = await says();
await leave(); await put("held"); await js('(window.slow = new Promise(done => { window.come = done; }), front = true, dispatchEvent(new Event("focus")), 0)'); const [x, y] = await js(`(b => [b.x + 9, b.y + 9])(document.querySelector('${row("north")} .pc').getBoundingClientRect())`);
await cdp("Input.dispatchMouseEvent", {type: "mousePressed", x, y, button: "left", clickCount: 1}); await wait(700); await js("(come(), 0)"); await cdp("Input.dispatchMouseEvent", {type: "mouseReleased", x, y, button: "left", clickCount: 1});
await wait(150); seen.held = [await says(), ...await twice()]; const cross = () => drawn('front = true, dispatchEvent(new Event("focus")), polls.forEach(go => go())');
await leave(); await put("cross"); await cross(); seen.cross = [await says()]; await leave(); await cross(); seen.cross.push(await says());
const cover = () => js('(front = false, covered = true, document.dispatchEvent(new Event("visibilitychange")), 0)'), show = () => drawn('covered = false, document.dispatchEvent(new Event("visibilitychange"))');
await cover(); await put("shown"); await show(); seen.shown = [await says()]; await cover(); await js("(front = true, 0)"); await show(); seen.shown.push(await says()); await cover(); await js("(front = true, 0)"); await show(); seen.shown.push(await says());""",
                         [port("harbor", -60, self.OLD), self.NORTH, *low], one=[port("harbor", -2, *self.TWO[:2])], low=[port("p27", -1, self.OLD, ("002", "Far", -5))],
                         chat=[port("harbor", 1, *self.TWO)], held=[port("harbor", 2, *self.TWO, ("004", "Oil", 1.5))],
                         cross=[port("harbor", 3, *self.TWO, ("004", "Oil", 1.5), ("005", "Sweep", 2.5))], shown=[port("north", 4, self.OLD, ("006", "Dig", 3.5))])
        one, far = {"harbor": "1 landed since 11:00"}, {"p27": "1 landed since 11:00"}
        self.assertEqual((got["came"], got["room"]), (one, [one, {}]), "nobody touched the window while it stood in front, or he came back to the words")
        self.assertEqual(got["low"], [far, far], "words under the list's end count as seen")
        self.assertEqual(got["wheel"], [far, {}, {}], "his wheel brought them into sight")
        self.assertEqual((got["chat"], got["after"]), ({"harbor": "1 landed since 11:55"}, {}), "words under the chat count as seen, or those he then saw do not")
        self.assertEqual(got["held"], [{"harbor": "1 landed since 12:01"}, {}, {}], "he came back by a long press, and what he then saw is not known")
        self.assertEqual(got["cross"], [{"harbor": "1 landed since 12:02"}, {}], "a read by the clock overtook the one of his return")
        self.assertEqual(got["shown"], [{"north": "1 landed since 11:00"}] * 2 + [{}], "a window that shows behind others is not one he came back to")

    def test_a_board_that_cannot_say_when_says_nothing_and_hides_no_later_piece(self):
        odd = [("007", "Next year", 500000), ("008", "By hand", None), ("009", "Odd", "soon")]
        got = self.drive("""const turn = async name => { await away(name); return says(); }; seen.odd = await turn("odd"); seen.timeless = await turn("timeless"); seen.next = await turn("next"); seen.gone = await turn("next");
seen.fresh = await turn("fresh"); await put("grown"); await poll(); seen.grown = await says();""",
                         [port("harbor", -60, self.OLD), self.NORTH], odd=[port("harbor", -50, self.OLD, *odd)], timeless=[port("harbor", None, *self.TWO)],
                         next=[port("harbor", -2, *self.TWO, *odd)], fresh=[port("quay", -2, *self.TWO)], grown=[port("quay", 1, *self.TWO, ("004", "Oil", 0))])
        self.assertEqual(got, dict(odd={}, timeless={}, next={"harbor": "2 landed since 11:10"}, gone={}, fresh={}, grown={"quay": "1 landed since 11:58"}))

    # Which planets of a part wear the ring: in how many of 24 directions, out of the disc, a pixel of the ink of what waits for him is drawn.
    WORN = """const media = value => cdp("Emulation.setEmulatedMedia", {features: [{name: "prefers-reduced-motion", value}]});
const ink = async q => { await wait(80); const {data} = await cdp("Page.captureScreenshot", {format: "png"}); return js(`(async () => { const out = [], map = await createImageBitmap(await (await fetch("data:image/png;base64,${data}")).blob());
  const c = new OffscreenCanvas(map.width, map.height).getContext("2d"), k = map.width / innerWidth; c.drawImage(map, 0, 0);
  for (const orb of document.querySelectorAll('${q}')) { const b = orb.getBoundingClientRect(), r = b.width / 2, ways = new Set();
    for (let n = 0; n < 240; n++) for (let d = r + 1; d < r + 4; d += .25) { const [x, y] = [Math.cos(n / 120 * Math.PI) * d + b.x + r, Math.sin(n / 120 * Math.PI) * d + b.y + r];
      const p = c.getImageData(x * k | 0, y * k | 0, 1, 1).data; if ([166, 47, 29].every((v, i) => Math.abs(p[i] - v) < 45)) ways.add(n / 10 | 0); }
    if (ways.size > 7) out.push([JSON.parse(orb.dataset.orb)[1] ?? "CEO", ways.size]); } return out; })()`); };
"""

    def test_who_waits_wears_the_ring_wherever_its_planet_is_drawn_and_it_costs_no_painting(self):
        names = ["watch", "poster", "scribe", "finder", "courier"]
        crew = lambda **states: port("harbor", -60, self.OLD, staff=[agent(name, *states.get(name, ())) for name in names])
        got = self.drive(self.WORN + """const closed = `${row("harbor")} .orb`, say = () => js(`[...document.querySelectorAll('${closed}[role]')].map(el => el.ariaLabel)`);
await cdp("Emulation.setDeviceMetricsOverride", {width: 1280, height: 800, deviceScaleFactor: 2, mobile: false}); await media("reduce"); await away(); seen.none = [await ink(".orb"), await say()];
await js("(painted = 0, 0)"); await put("two"); await poll(); seen.two = [await ink(".orb"), await say(), await js("painted")]; await put("last"); await poll(); seen.last = [await ink(".orb"), await js(`document.querySelectorAll('${closed}').length`)];
await put("two"); await poll(); await tap(row("harbor")); seen.open = await ink(".team .orb"); await tap('.prep.open[data-piece="watch0"]'); seen.sheet = await ink("#sheet .orb"); await escape(); await tap(".mate:not([data-mate])");
await until('document.querySelectorAll("#side .others canvas").length === 5'); seen.chat = await ink("#side .orb"); await js("(painted = 0, 0)"); await put("done"); await poll(); await poll(); seen.done = [await ink("#side .orb"), await js("painted")];
await escape(); await wait(400); seen.over = await ink(".team .orb");""",
                         [crew(), port("north", -60, self.OLD, staff=[agent("poster", "under way", "failed", "no")])],
                         two=[crew(watch=["waiting"], poster=["done", "not known"])], last=[crew(courier=["waiting"])], done=[crew(watch=["under way"], poster=["done", "failed"])])
        both = [["watch", 24], ["poster", 24]]
        self.assertEqual(got["none"], [[], []], "a ring though nothing waits")
        self.assertEqual(got["two"], [both, ["Watch waits for you", "Poster waits for you"], 0], "of two neighbours one ring covers the other, or a ring is painted")
        self.assertEqual(got["last"], [[["courier", 24]], 5], "an agent past the last planet drawn waits unseen")
        self.assertEqual((got["open"], got["sheet"], got["chat"]), (both, both[:1], both))
        self.assertEqual((got["done"], got["over"]), ([[], 0], []), "the ring outlives his answer")


if __name__ == "__main__":
    unittest.main()
