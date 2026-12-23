"""The first press after coming back (order 1096): the Mac window takes the press that brings it forward (tauri.conf.json), and
app/ui/index.html in headless Chromium, by real presses, keeps what is under the button until the press is over, though the
board or a reply comes meanwhile (hold.js: reach, still)."""
import json
import unittest

import test_calm_column as column
import test_open_project as project

# Real button moves; back(): the window comes to the front and a board with one more project is read, its answer surely in.
STEPS = """const at = q => js(`(() => { const b = document.querySelector('${q}').getBoundingClientRect(); return {x: b.x + b.width / 2, y: b.y + b.height / 2}; })()`);
const mouse = (type, p, more = {}) => cdp("Input.dispatchMouseEvent", {type, ...p, button: "left", clickCount: 1, ...more});
const wait = ms => js(`new Promise(done => setTimeout(done, ${ms}))`), fresh = () => shown(row("p0")), came = () => until(`!!document.querySelector('${row("p0")}')`);
const back = async () => { await js(`(board.files.unshift({...board.files[0], name: "p0.json", text: board.files[0].text.replaceAll("harbor", "p0")}), dispatchEvent(new Event("focus")), 0)`); await wait(80); };
const older = () => js('(board.files.splice(0, board.files.length - 2), dispatchEvent(new Event("focus")), 0)').then(() => until(`!document.querySelector('${row("p0")}')`));
// A press the window comes forward in: whether the new board waited for the release, and came with it.
const wake = async q => { await rest(); const p = await at(q); await js('dispatchEvent(new Event("blur"))'); await mouse("mousePressed", p); await back(); const early = await fresh();
  await mouse("mouseReleased", p); await came(); await rest(); return early; };
"""


class Window(unittest.TestCase):
    def test_the_press_that_brings_the_window_forward_reaches_the_page(self):
        config = json.loads((column.ROOT / "app" / "src-tauri" / "tauri.conf.json").read_text())
        self.assertEqual([one.get("acceptFirstMouse") for one in config["app"]["windows"]], [True])


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install "
                                                    "chromium-headless-shell), and the page is driven in it")
class FirstPress(unittest.TestCase):
    FILES = [project.project(name, [project.goal("G", 1, 2), project.goal("H", 1, 2)], ["watch"]) for name in ("harbor", "north")]

    def drive(self, steps):
        return project.Pressed.drive(self, STEPS + steps, *self.FILES)

    def test_a_press_acts_once_on_what_he_aimed_at_and_the_new_board_shows_on_release(self):
        got = self.drive("""seen.early = [await wake(row("north"))]; seen.row = await open(); await older();
seen.early.push(await wake(mate)); seen.mate = [await chip(), await chat()]; await older();
seen.early.push(await wake(mate)); seen.shut = await chat(); await older();
seen.early.push(await wake(".allg")); seen.rest = await shown(".pdet"); await older();
seen.early.push(await wake(".give button.to")); seen.chooser = await shown(".chooser"); await escape(); await older();
seen.early.push(await wake('.more[data-proj="north"]')); seen.menu = await shown(".mdel"); await escape(); await older();
await tap(".give input"); await write("hi"); seen.early.push(await wake(".give .kbd")); await wait(300);
seen.sent = [await js('window.calls.filter(([name]) => name === "tell")'), await value()];""")
        self.assertEqual(got, dict(early=[False] * 7, row=["north"], mate=["to the watch", True], shut=False, rest=True, chooser=True, menu=True,
                                   sent=[[["tell", "north", None]], ""]))

    def test_a_press_that_ends_without_a_click_lets_the_new_board_through(self):
        got = self.drive("""const ends = {
  cancelled: () => js('dispatchEvent(new PointerEvent("pointercancel"))'), menu: () => js('dispatchEvent(new Event("contextmenu"))'),
  outside: () => mouse("mouseReleased", {x: -40, y: -40}), elsewhere: () => mouse("mouseReleased", {x: 3, y: 790}),
  unheard: () => mouse("mouseMoved", {x: 500, y: 500}, {button: "none", buttons: 0}), left: () => js('dispatchEvent(new Event("blur"))')};
for (const [name, end] of Object.entries(ends)) { await mouse("mousePressed", await at(row("north"))); await back(); seen[name] = [await fresh()];
  await end(); await came(); seen[name].push(await open()); await mouse("mouseReleased", {x: 3, y: 790}); await older(); }
await mouse("mousePressed", await at(row("north")), {button: "right"}); await back(); seen.right = [await fresh()];""")
        self.assertEqual(got, dict.fromkeys(["cancelled", "menu", "outside", "elsewhere", "unheard", "left"], [False, []]) | {"right": [True]})

    def test_a_line_refused_during_a_press_on_send_comes_back_and_is_not_sent_by_it(self):
        got = self.drive("""const runs = () => js('window.calls.filter(([name]) => name === "staff_run").length');
await tap(row("north")); await until(`!!document.querySelector('${mate} small')`); await tap(mate); await tap(".give input"); await write("One"); await enter(); await until("window.runs?.length === 1");
const p = await at(".give .kbd"); await mouse("mousePressed", p); await js('(window.runs[0].no("ceo: refused: busy"), 0)'); await wait(80); seen.during = await value();
await mouse("mouseReleased", p); await until(`${FIELD}.value !== ""`); await wait(80); seen.after = [await value(), await runs()];""")
        self.assertEqual(got, dict(during="", after=["One", 1]))

    def test_pointer_movement_after_a_release_never_keeps_holding_the_board_back(self):
        got = self.drive("""const move = p => mouse("mouseMoved", p, {button: "none", buttons: 0});
const a = await at(row("north")), b = await at(row("harbor"));
await js('dispatchEvent(new Event("blur"))'); await mouse("mousePressed", a); await back(); seen.click = [await fresh()];
await Promise.all([mouse("mouseReleased", a), move({x: a.x + 2, y: a.y + 2})]);
for (let i = 1; i <= 15; i++) { await wait(40); await move({x: a.x + (b.x - a.x) * i / 15, y: a.y + (b.y - a.y) * i / 15}); if (i === 2) seen.click.push(await fresh()); }
seen.click.push(await fresh(), await open()); await tap(row("north")); await older();
await mouse("mousePressed", await at(row("north"))); await back(); seen.unheard = [await fresh()];
for (let i = 0; i < 15; i++) { await move({x: 200 + i * 8, y: 200}); await wait(40); }
seen.unheard.push(await fresh()); await older();
const c = await at(row("north")); await mouse("mousePressed", c); await back();
await Promise.all([move({x: 500, y: 500}), mouse("mouseReleased", c)]);
await wait(80); seen.shortened = [await fresh(), await open()]; await tap(row("north")); await older();
const d = await at(row("harbor")); await mouse("mousePressed", await at(row("north"))); await back();
await Promise.all([move({x: 500, y: 500}), mouse("mousePressed", d)]);
await wait(260); seen.reheld = [await fresh()];
await mouse("mouseReleased", d); await came(); seen.reheld.push(await fresh(), await open());""")
        self.assertEqual(got, dict(click=[False, True, True, ["north"]], unheard=[False, True],
                                   shortened=[True, ["north"]], reheld=[False, True, ["harbor"]]))


if __name__ == "__main__":
    unittest.main()
