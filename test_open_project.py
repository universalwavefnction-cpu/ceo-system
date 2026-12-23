"""The open project of the Mac app (order 1061: app/ui/place.js, place.css): what a pressed row opens to, drawn by Node from
status files, whose `staff` is what `ceo.py staff --json` prints; and the page itself, app/ui/index.html in headless Chromium by real
clicks and keys: a project low in a long list, whose agents a press reaches, and what is read while the line goes to another;
the keyboard, the scroll, his line and the one slide, through an opening, a closing and a read of the board (order 1050: hold.js)."""
import json
import subprocess
import tempfile
import unittest

import test_agent_recipient as recipient
import test_calm_column as column
from test_calm_column import DAY, HOUR, MIN, NOW, book, every, feed, intent, need, one, stamp, status, words

DRAW = """let text = ""; for await (const part of process.stdin) text += part;
const [feed, now, ui] = JSON.parse(text), at = process.argv[1];
const {model} = await import(at + "/model.js"), {calm} = await import(at + "/calm.js");
process.stdout.write(calm(model(feed, now), now, {...ui, open: new Set(ui.open), lanes: new Set(), olds: false}));"""
EVIL = '<b>&"x</b>'


def order(title, state):
    return dict(number="001", title=title, state=state, ends="part", commit=None, merged_at=stamp(DAY) if state == "landed" else None)


def goal(title, merged, planned, *orders, then=()):
    steps = [dict(key="#a", text="The quay stands", state="building", orders=list(orders))]
    return {**intent(title), "merged": merged, "planned": planned,
            "steps": steps + [dict(key=f"#{n}", text=text, state="not started", orders=[]) for n, text in enumerate(then)]}


def project(name, goals=(), staff=(), agents=(), **more):
    """One status file; staff: names, each a member at rest, or members as member() makes them; agents: each one's role, its order's sentence and how long ago it began."""
    file = status(name, book(intents=goals, checked=3 * MIN, **more))
    file["staff"] = [member(who, "2h") if isinstance(who, str) else who for who in staff]
    file["status"] = dict(rows=[dict(slug=f"s{n}", sentence=what, state="in progress") for n, (_, what, _) in enumerate(agents)],
                          agents=[dict(role=role, slug=f"s{n}", started=stamp(ago)) for n, (role, _, ago) in enumerate(agents)])
    return file


def member(name, hours=None, ago=None, refused=None, working=None):
    last = None if ago is None else dict(line="go", start=stamp(ago), end=stamp(ago), exit=0, result="done", artifact=None)
    return dict(name=name, trade="t", every=hours, last=last, refused=refused, next=None, fact=None, working=working and stamp(working))


@unittest.skipUnless(column.NODE, "node is not installed, and the app's column is drawn in it")
class Drawn(unittest.TestCase):
    def draw(self, *files, **ui):
        done = subprocess.run([column.NODE, "--input-type=module", "-e", DRAW, column.UI.as_uri()],
                              input=json.dumps([feed(*files), NOW * 1000, ui]), capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.html = done.stdout
        return column.Tree(done.stdout).root

    def test_the_goal_its_pieces_and_what_moves_are_said_from_the_board_alone(self):
        orders = [order("Stone", "landed"), order("Paint", "building"), order("Light", "in review"), order("Hang the bell, round 2, after review.", "queued")]
        agents = [("worker", "Paint the quay.", 12 * MIN), ("reviewer", "Bug 266: the light fails when the tide is out and nobody is near, revised.", 5 * MIN),
                  ("door", "Not his to see.", MIN), ("worker", "Sweep.", 2 * HOUR), ("worker", "Four.", MIN)]
        root = self.draw(project("harbor", [goal("intent: the harbour opens", 3, 9, *orders)], agents=agents), open=["harbor"])
        place = one(root, "place")
        self.assertEqual([words(head["kids"][0]) for head in every(place, "gh")], ["The harbour opens", "Agents"])
        self.assertEqual([k["attrs"]["class"] for k in one(place, "pcs")["kids"] if k["tag"] == "rect"], list("mmmrbnnnn"))
        self.assertEqual([words(span) for span in one(place, "key")["kids"]], ["3 landed", "1 in review", "1 building", "4 to come"])
        self.assertEqual([words(li) for li in one(place, "moves")["kids"]],
                         ["Paint the quaybuilding · 12 min", "Bug 266: the light fails when the tide is out and nobody is nearin review · 5 min",
                          "Sweepbuilding · 2 h", "and 1 more", "Next: Hang the bell"])
        self.assertEqual(words(one(root, "mv")), "4 moving")

    def test_a_goal_of_any_size_draws_at_most_two_hundred_pieces_and_counts_them_all(self):
        for planned, drawn in ((2, 2), (40, 40), (5000, 200)):
            with self.subTest(planned=planned):
                place = one(self.draw(project("harbor", [goal("G", planned // 2, planned)]), open=["harbor"]), "place")
                self.assertEqual(self.html.count("<rect "), drawn)
                self.assertEqual(self.html.count('<rect class="m"'), drawn // 2)
                self.assertEqual([words(span) for span in one(place, "key")["kids"]], [f"{planned // 2} landed", f"{planned // 2} to come"])

    def test_what_comes_next_is_the_first_order_in_line_else_the_first_step_nobody_started_else_nothing(self):
        for orders, then, want in (([order("A", "landed"), order("B", "queued")], ["The bell rings"], ["Next: B"]),
                                   ([order("A", "landed")], ["The bell rings (2 orders)", "Later"], ["Next: The bell rings"]), ([order("A", "landed")], [], [])):
            with self.subTest(want=want):
                root = self.draw(project("harbor", [goal("G", 1, 4, *orders, then=then)]), open=["harbor"])
                self.assertEqual([words(li) for moves in every(root, "moves") for li in moves["kids"]], want)

    def test_what_comes_next_waits_for_the_fewest_the_first_of_equals_and_a_board_without_the_count_reads_as_it_did(self):
        for behind, want in (((2, 1, 0, 0), "C"), ((2, 1, 3, 1), "B"), ((None,) * 4, "A"), ((None, 2, 1, None), "C"), ((0, 0, 0, 0), "A")):
            with self.subTest(behind=behind):
                line = [{**order(title, "queued"), **({} if n is None else {"behind": n})} for title, n in zip("ABCD", behind)]
                root = self.draw(project("harbor", [goal("G", 1, 6, {**order("Z", "building"), "behind": 0}, *line, then=["Later"])]), open=["harbor"])
                self.assertEqual([words(li) for li in one(root, "moves")["kids"]], [f"Next: {want}"])

    def test_a_goal_nobody_counted_shows_no_number_and_says_why(self):
        for shown, why in ((intent("The north road"), "not counted: its kernel copy is older than the count"), (goal("The north road", 0, 0), "nothing planned")):
            with self.subTest(why=why):
                place = one(self.draw(project("north", [shown]), open=["north"]), "place")
                self.assertEqual((every(place, "pcs"), words(one(place, "key"))), ([], why))

    def test_each_agent_says_its_hours_and_its_last_run_the_ceo_first_then_the_watch_and_only_one_the_board_holds_at_work_is_said_to_work(self):
        staff = [member("poster", "1d"), member("researcher", None, 3 * HOUR), member("courier", "09:30", 5 * MIN), member("watch", "30m", 4 * MIN),
                 member("scribe", "2h", refused="no command"), member("night", "1d", HOUR, working=MIN)]
        files = project("harbor", [goal("G", 1, 2)], staff)
        mates = every(self.draw(files, open=["harbor"], member=dict(ceo="harbor", name="poster")), "mate")
        self.assertEqual([[words(line) for line in mate["kids"][1]["kids"]] for mate in mates],
                         [["CEO", "plans and decides"], ["Watch", "every 30 min · 4 min ago"], ["Poster", "daily · no run yet"],
                          ["Researcher", "when you call · 3 h ago"], ["Courier", "daily at 09:30 · 5 min ago"], ["Scribe", "cannot run: no command"], ["Night", "working"]])
        self.assertEqual([mate["attrs"].get("aria-expanded") for mate in mates], [None, "false", "true", "false", "false", "false", "false"])
        self.assertEqual([json.loads(one(mate, "orb")["attrs"]["data-orb"]) for mate in mates],
                         [["harbor", who, 42, who == "night"] for who in (None, "watch", "poster", "researcher", "courier", "scribe", "night")], "each its own planet, only the one at work turning")

    def test_a_board_that_says_less_of_its_staff_is_drawn_as_it_is(self):
        older = [dict(name=who, trade="t") for who in ("poster", "watch")]
        for told, want in ((older, ["Watch", "Poster"]), ([], []), (None, []), ("poster", []), ([None, "x", {}, {"name": ""}, {"name": 7}], [])):
            with self.subTest(told=told):
                root = self.draw({**project("harbor", [goal("G", 1, 2)]), "staff": told}, project("north", [goal("G", 1, 2)]), open=["harbor"])
                self.assertEqual([words(mate["kids"][1]) for mate in every(root, "mate")], ["CEOplans and decides", *want], "more is said than the board holds")
        bare = project("harbor", [goal("G", 1, 2)])
        del bare["staff"]  # a kernel older still
        self.assertEqual(len(every(self.draw(bare, open=["harbor"]), "mate")), 1)

    def test_a_project_with_agents_and_no_open_goal_is_a_row_with_its_delete_only_while_nothing_is_open_there(self):
        quiet, busy = project("quarry", staff=["poster"]), project("quarry", staff=["poster"], agents=[("worker", "Dig.", MIN)])
        self.assertEqual([pr["attrs"]["data-proj"] for pr in every(self.draw(quiet, project("idle")), "pr")], ["quarry"])
        for file, moving, delete in ((quiet, [], [("project", "quarry")]), (busy, ["Dig"], [])):
            with self.subTest(moving=moving):
                root = self.draw(file, open=["quarry"], more=True)
                self.assertEqual((words(one(one(root, "place"), "gh")["kids"][0]), every(root, "pcs")), ("No open goal", []))
                self.assertEqual([words(what) for what in every(root, "what")], moving)
                self.assertEqual([(b["attrs"]["data-kind"], b["attrs"]["data-proj"]) for b in every(root, "more")], delete)

    def test_the_button_to_the_rest_says_what_waits_on_him_then_how_many_goals_else_the_fixes(self):
        waits = [need("try", "The gate", HOUR, shows="https://h.test/try"), need("blocker", "The key", HOUR, act="Turn it")]
        for goals, more, want in ((2, dict(needs=waits), "1 to try · 1 blocked · 2 goals"), (1, dict(fixes=(1, 0)), "1 fix"), (1, {}, "more")):
            with self.subTest(want=want):
                root = self.draw(project("harbor", [goal(name, 1, 2) for name in "GH"[:goals]], **more), open=["harbor"])
                self.assertEqual(words(one(root, "allg")["kids"][0]), want)

    def test_a_closed_row_ends_with_its_ceo_and_the_first_four_of_its_staff_and_says_each_one_at_work(self):
        crew = [member("poster", "1d"), member("scout"), member("watch", "30m", working=MIN), member("finder"), member("arch"), member(EVIL, working=MIN)]
        bare = project("bare", [goal("G", 1, 2)])
        del bare["staff"]  # a kernel older still
        files = [project("harbor", [goal("G", 1, 2)], crew, [("worker", "Paint.", MIN)]), project("alone", [goal("G", 1, 2)]), bare, project("quarry", staff=["poster"])]
        ends = {pr["attrs"]["data-proj"]: [[json.loads(orb["attrs"]["data-orb"])[1:] for orb in every(pr, "orb")], [words(who) for who in every(pr, "who")],
                                           {orb["attrs"].get("aria-hidden") for orb in every(pr, "orb")}, len(every(pr, "mv"))] for pr in every(self.draw(*files), "pr")}
        self.assertEqual(ends, dict(harbor=[[[None, 15, False], ["watch", 15, True], ["poster", 15, False], ["scout", 15, False], ["finder", 15, False]], [f"Watch, {EVIL} working"], {"true"}, 0],
                                    alone=[[[None, 15, False]], [], {"true"}, 0], bare=[[[None, 15, False]], [], {"true"}, 0],
                                    quarry=[[[None, 15, False], ["poster", 15, False]], [], {"true"}, 0]), "the CEO first, the watch next, five at most, and one past the fifth still said")
        self.assertNotIn(EVIL[:5], self.html)
        row = every(self.draw(*files, open=["harbor"]), "pr")[0]
        self.assertEqual([len(every(row, cls)) for cls in ("orb", "who", "mv")], [0, 0, 1], "open, its agents stand under it, and its end says how much moves")

    def test_every_text_of_the_board_and_of_the_staff_is_escaped(self):
        self.draw(project(EVIL, [goal(EVIL, 1, 3, order(EVIL, "queued"))], [member(EVIL, EVIL, refused=EVIL), member("b", EVIL)], [("worker", EVIL, MIN)]), open=[EVIL], more=True)
        self.assertNotIn(EVIL[:5], self.html)
        self.assertNotIn(EVIL[3:6], self.html)

    def test_only_the_open_row_changes_and_the_empty_lanes_share_one_line_while_it_is_open(self):
        files = [project(name, [goal("G", 1, 2)], ["watch"], [("worker", "Paint.", MIN)]) for name in ("harbor", "north")]
        closed, opened = self.draw(*files), self.draw(*files, open=["north"])
        self.assertEqual([len(every(root, cls)) for root in (closed, opened) for cls in ("place", "mv", "mate", "ln", "thin")], [0, 0, 0, 3, 0, 1, 1, 2, 0, 1])
        self.assertEqual(every(closed, "pr")[0], every(opened, "pr")[0])


STAND_IN = """window.calls = []; window.errors = []; const board = __BOARD__;
addEventListener("error", event => errors.push(event.message)); addEventListener("unhandledrejection", event => errors.push(String(event.reason)));
const its = ceo => board.files.find(file => file.name === `${ceo}.json`), staffed = ceo => JSON.parse(its(ceo).text).staff;
window.crew = (ceo, ...names) => { const at = staffed(ceo)[0]; its(ceo).text = JSON.stringify({...JSON.parse(its(ceo).text), staff: names.map(name => ({...at, name}))}); };
window.__TAURI__ = {core: {invoke: async (name, args) => {
  if (name === "feed") return JSON.stringify(board);
  window.calls.push([name, args.ceo, args.name ?? null]);
  if (name === "staff") { await window.gate; return JSON.stringify(staffed(args.ceo)); }
  return name === "staff_run" ? new Promise((yes, no) => (window.runs ??= []).push({yes, no})) : "";
}}};"""
STEPS = """const row = name => `.pr[data-proj="${name}"]`, mate = '.mate[data-mate="watch"]', open = () => js('[...document.querySelectorAll(".place")].map(el => el.dataset.of)');
const asked = () => js('window.calls.filter(([name]) => name === "staff").map(([, ceo]) => ceo)'), chat = () => js('!!document.querySelector(".mchat")');
const size = (width, height) => cdp("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor: 1, mobile: false});
const whole = () => js(`(() => { const box = q => document.querySelector(q).getBoundingClientRect(), list = box(".plist"), at = box('.pr[aria-expanded="true"]').top;
  return [at >= list.top - 1 && box(".place").bottom <= list.bottom + 1, box(".give .line").bottom <= innerHeight]; })()`);
// Any slide over, a press on a part at rest, a read of the board drawn, and the part the keyboard is on and whether it is marked.
const rest = () => until('document.getAnimations().every(a => a.playState !== "running" || a.effect.getComputedTiming().iterations === Infinity)');
const tap = async selector => { await rest(); await press(selector); await rest(); }, tab = () => key("Tab", 9), shown = q => js(`!!document.querySelector('${q}')`);
const read = async () => { await js('(document.querySelector(".plist").old = true, dispatchEvent(new Event("focus")), 0)'); await until('!document.querySelector(".plist").old'); await js("new Promise(done => setTimeout(done, 60))"); };
const on = () => js(`(() => { const el = document.activeElement; return [el.dataset.mate ?? el.dataset.proj ?? el.dataset.ceo ?? el.className, getComputedStyle(el).outlineStyle !== "none"]; })()`);
const focus = q => js(`document.querySelector('${q}').focus()`), track = act => js(`new Promise(done => { const tops = [], look = () => {
  tops.push(Math.round(document.querySelector('.pr[data-proj="north"]').getBoundingClientRect().top)); tops.length > 40 ? done(tops) : requestAnimationFrame(look); }; ${act}; look(); })`);
await size(1280, 800); await until('document.querySelectorAll(".pr").length > 1'); await rest(); const seen = {};"""


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install "
                                                    "chromium-headless-shell), and the page is driven in it")
class Pressed(unittest.TestCase):
    def drive(self, steps, *files):
        stand_in = STAND_IN.replace("__BOARD__", json.dumps(feed(*files)))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            args = ["--no-sandbox", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={profile}",
                    "--allow-file-access-from-files", "--window-size=1280,800", "--remote-debugging-pipe", "about:blank"]
            told = dict(chrome=column.CHROME, args=args, page=(column.UI / "index.html").as_uri(), standIn=stand_in)
            script = recipient.DRIVER.replace("__STEPS__", STEPS + steps + 'return {seen, errors: await js("window.errors")};')
            done = subprocess.run([column.NODE, "--input-type=module", "-", json.dumps(told)], input=script, capture_output=True, text=True,
                                  timeout=300, env=column.CHROME_ENV)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        got = json.loads(done.stdout)
        self.assertEqual(got["errors"], [], "the page raised an error")
        return got["seen"]

    def test_a_project_low_in_a_long_list_stands_whole_over_the_line_and_its_rest_comes_into_sight(self):
        waits = [need(kind, "It waits", HOUR, shows="https://h.test/a") for kind in ("try", "taste", "blocker")]
        files = [project(f"p{n:02}", [goal("One", 2, 9), goal("Two", 1, 3)], ["watch", *(f"scribe {k}" for k in range(5))], needs=waits if not n else ()) for n in range(18)]
        got = self.drive("""for (const [w, h] of [[1280, 800], [960, 560]]) { await size(w, h);
  await js(`(() => { const list = document.querySelector(".plist"), row = document.querySelector('${row("p15")}');  // its row the last one shown
    list.scrollTop += row.getBoundingClientRect().bottom - list.getBoundingClientRect().bottom; row.click(); })()`); await rest(); seen[h] = await whole();
  await js('document.querySelector(".allg").click()');
  seen[h].push(await js('document.querySelector(".pdet").getBoundingClientRect().top < document.querySelector(".plist").getBoundingClientRect().bottom - 20'));
  await escape(); }""", *files)
        self.assertEqual(got["800"], [True, True, True], "the project whole, the line in the window, the rest in sight")
        self.assertEqual(got["560"][2], True, "a press on the button to the rest shows nothing")

    def test_an_agents_press_reaches_the_one_of_the_open_project_wherever_the_line_went_before(self):
        files = [project(name, [goal("G", 1, 2), goal("H", 1, 2)], ["watch"]) for name in ("harbor", "north", "quay")]
        got = self.drive("""await pick("quay"); await tap(row("harbor")); await tap(row("north")); await until(`!!document.querySelector('${mate} small')`);
seen.open = [await open(), await chip()]; await read();
await tap(mate); seen.member = [await chip(), await chat()]; await tap(".give input"); await write("Look again"); await enter(); await until('window.calls.some(([name]) => name === "staff_run")');
seen.sent = await js('window.calls.filter(([name]) => name === "staff_run")'); await tap(mate); seen.shut = [await chip(), await chat(), await js('document.querySelectorAll("[data-mate], [data-member]").length')]; seen.asked = [await asked()];
await js('(window.runs[0].yes("done"), 0)'); await until('window.calls.some(([name]) => name === "staff")'); await tap(row("harbor")); await read(); await tap(row("north")); seen.asked.push(await asked());
await tap(mate); await tap(".mate:not([data-mate])"); seen.ceo = [await js('document.querySelector("#side .hd b").innerText'), await escape(), await chip(), await chat()]; await tap(row("harbor")); seen.next = [await open(), await chip()];
await tap(".allg"); await tap(row("harbor")); await tap(row("harbor")); seen.again = await js('[document.querySelectorAll(".place").length, document.querySelectorAll(".pdet").length]');""", *files)
        self.assertEqual(got, dict(open=[["north"], "to quay's CEO"], asked=[[], ["north"]], member=["to the watch", True],
                                   sent=[["staff_run", "north", "watch"]], shut=["to north's CEO", False, 1], ceo=["North's CEO", None, "to the watch", True],
                                   next=[["harbor"], "to harbor's CEO"], again=[1, 0]))

    THREE = [project(name, [goal("G", 1, 2), goal("H", 1, 2)], ["watch"], [("worker", "Paint.", MIN)]) for name in ("harbor", "north", "quay")]

    # a need in each lane: none folds at the opening, so the rows under the project travel a long way
    asked = project("quay", [goal("G", 1, 2)], needs=[need(kind, "It waits", HOUR, shows="https://h.test/a") for kind in ("try", "taste", "blocker")])

    def test_the_keyboard_stays_on_what_it_was_on_and_goes_to_the_nearest_before_what_is_gone(self):
        got = self.drive("""await js('crew("harbor", "watch", "poster", "scribe")'); await read();
await focus(row("harbor")); await enter(); await rest(); await until('document.querySelectorAll(".mate").length === 4'); seen.opened = await on(); await read(); seen.read = await on();
seen.walk = []; for (let n = 0; n < 6; n++) { await tab(); await read(); seen.walk.push(...await on()); }
await js('crew("harbor", "watch", "poster")'); await read(); seen.gone = await on(); await enter(); await rest(); seen.chat = [...await on(), await chat()];
await escape(); await rest(); seen.shut = [...await on(), await chat()]; await escape(); await rest(); seen.closed = [...await on(), await open()];
for (let n = 0; n < 6; n++) await cdp("Input.dispatchKeyEvent", {type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\\r", autoRepeat: n > 0});
await rest(); seen.held = [...await on(), await open()]; await focus(".give input"); await tap(row("north")); await read(); seen.mouse = await on();""", *self.THREE)
        self.assertEqual(got, dict(opened=["harbor", True], read=["harbor", True], walk=["allg", True, "harbor", True, "harbor", True, "watch", True, "poster", True, "scribe", True],
                                   gone=["poster", True], chat=["poster", True, True], shut=["poster", True, False], closed=["harbor", True, []],
                                   held=["harbor", True, ["harbor"]], mouse=["north", False]))

    def test_the_word_he_types_to_delete_and_the_button_beside_it_keep_the_keyboard_through_a_read(self):
        got = self.drive("""const field = () => js('(() => { const f = document.querySelector(".confirm input"); return [document.activeElement === f, f.value, f.selectionStart]; })()');
await tap(row("harbor")); await tap(".allg"); await focus('.more[data-proj="harbor"]'); await enter(); await until('!!document.querySelector(".mdel")'); await tab(); await enter();
await until('!!document.querySelector(".confirm")'); await write("deete"); await js('document.querySelector(".confirm input").setSelectionRange(2, 2)'); await read(); await write("l"); await read(); seen.typed = await field();
await tab(); await read(); seen.kill = await on(); await tab(); await read(); seen.cancel = await on(); await enter(); await until('!document.querySelector(".confirm")'); seen.back = await on();""", *self.THREE)
        self.assertEqual(got, dict(typed=[True, "delete", 3], kill=["kill", True], cancel=["cancel", True], back=["harbor", True]))

    def test_his_line_its_caret_and_the_scroll_stay_through_a_read_though_a_project_comes_in_above(self):
        files = [project(f"p{n:02}", [goal("One", 2, 9)], ["watch"]) for n in range(1, 19)]
        got = self.drive("""const field = () => js('(() => { const f = document.querySelector(".give input"); return [document.activeElement === f, f.value, f.selectionStart, f.selectionEnd]; })()');
const at = () => js(`Math.round(document.querySelector('${row("p09")}').getBoundingClientRect().top - document.querySelector(".plist").getBoundingClientRect().top)`), top = () => js('document.querySelector(".plist").scrollTop');
await tap(".give input"); await write("half a line"); await js('document.querySelector(".give input").setSelectionRange(2, 5)'); await tap(row("p02")); await focus(".give input");
await js('document.querySelector(".give input").setSelectionRange(2, 5)'); await js('document.querySelector(".plist").scrollTop = 333'); const was = [await at(), await top()];
await read(); seen.read = [await at() === was[0], await top() === was[1], ...await field()];
await js('board.files.unshift({...board.files[0], name: "p00.json", text: board.files[0].text.replaceAll("p01", "p00")}), 0'); await read(); seen.above = [await at() === was[0], await top() - was[1], ...await field()];
await escape(); await rest(); await js('document.querySelector(".plist").scrollTop = 60'); await js(`document.querySelector('${row("p05")}').click()`); await rest(); seen.opened = [await top(), ...await field()];
await js(`document.querySelector('${row("p05")}').click()`); await rest(); seen.closed = [await top(), ...await field()];""", *files)
        line = [True, "half a line", 2, 5]
        self.assertEqual(got, dict(read=[True, True, *line], above=[True, 46, *line], opened=[60, *line], closed=[60, *line]))

    def test_the_opening_and_the_closing_slide_once_a_read_stands_still_and_with_motion_off_nothing_moves(self):
        got = self.drive("""const click = `document.querySelector('${row("harbor")}').click()`, moving = () => js('document.getAnimations().filter(a => document.querySelector("#main").contains(a.effect.target)).length');
const media = value => cdp("Emulation.setEmulatedMedia", {features: [{name: "prefers-reduced-motion", value}]});
seen.open = await track(click); await rest(); seen.read = await track('dispatchEvent(new Event("focus"))'); seen.close = await track(click); await rest();
seen.through = await track(`${click}; setTimeout(() => dispatchEvent(new Event("focus")), 60)`); await rest(); await js(click); await rest();
await media("reduce"); seen.off = await track(click); await js(click); seen.moving = await moving();""", *self.THREE[:2], self.asked)
        for way, up in (("open", 1), ("through", 1), ("close", -1)):
            with self.subTest(way=way):
                self.assertGreater(len(set(got[way])), 3, "it does not slide")
                self.assertGreaterEqual(min((b - a) * up for a, b in zip(got[way], got[way][1:])), 0, f"it goes back on its way: {got[way]}")
        self.assertEqual((got["through"][-1], len(set(got["read"]))), (got["open"][-1], 1), f"a read of the board moves the list: {got['read']}")
        self.assertEqual((len(set(got["off"])), got["moving"]), (1, 0), "motion is off, and something moves")

    def test_a_pins_drop_sits_on_its_row_once_the_opening_has_come_to_rest(self):
        files = [*self.THREE[:1], json.loads(json.dumps(self.THREE[1]))]
        files[1]["book"]["pins"] = [dict(id=1, where="row/north", words="too thin", at=stamp(HOUR), state="open")]
        got = self.drive("""const off = () => js(`Math.round(document.querySelector(".drops .pin").getBoundingClientRect().bottom - document.querySelector('${row("north")}').getBoundingClientRect().top)`);
seen.before = await off(); await js(`(document.querySelector('${row("harbor")}').click(), setTimeout(() => dispatchEvent(new Event("resize")), 80), 0)`); await rest();
await js("new Promise(done => setTimeout(done, 60))"); seen.after = await off();""", *files)
        self.assertEqual(got["after"], got["before"], "the drop stayed where the row was")

    def test_an_agent_is_said_to_be_called_only_until_every_line_sent_to_it_has_ended_or_failed(self):
        got = self.drive("""const works = () => js('[...document.querySelectorAll(".mate")].map(el => /called$/.test(el.innerText))'), say = async line => { await tap(".give input"); await write(line); await enter(); };
await tap(row("harbor")); await until(`!!document.querySelector('${mate} small')`); await tap(mate); await say("One"); await say("Two"); await until("window.runs?.length === 2"); seen.two = await works(); await read(); seen.read = await works();
await js('(window.gate = new Promise(() => {}), window.runs[0].yes("done"), 0)'); await js("new Promise(done => setTimeout(done, 60))"); seen.one = await works();
await js('(window.runs[1].no("ceo: refused: busy"), 0)'); await js("new Promise(done => setTimeout(done, 60))"); seen.none = await works(); seen.said = await js('document.querySelector(".mchat .terr").textContent');""", *self.THREE)
        self.assertEqual(got, dict(two=[False, True], read=[False, True], one=[False, True], none=[False, False], said="busy"))

    def test_nothing_is_cut_off_or_scrolls_sideways_at_960_and_400_with_long_names_and_the_rest_shown(self):
        name, long = "a-project-with-a-very-long-name-indeed", "Give every manager one frame and a phone menu they can leave without losing their place"
        waits = [need("try", long, HOUR, shows="https://h.test/a"), need("taste", long, HOUR, shows="https://h.test/a"), need("blocker", long, HOUR, act=long)]
        full = project(name, [goal(long, 7, 24, order("Paint", "building"), order(long, "queued")), intent("Uncounted"), goal("Zero", 0, 0)], [long.lower().replace(" ", "-")[:40], "watch"],
                       [("worker", long, MIN), ("reviewer", "Light.", DAY)], needs=waits, fixes=(5, 2))
        got = self.drive("""const check = () => js(`(() => { const out = [], name = el => el.className?.baseVal ?? (el.className || el.tagName), list = document.querySelector(".plist").getBoundingClientRect();
  for (const el of [document.documentElement, document.body, ...document.querySelectorAll("#main, .plist, .ln")]) if (el.scrollWidth > el.clientWidth + 1) out.push(name(el) + " scrolls sideways");
  for (const el of document.querySelectorAll("#main button, .pr *, .plist *")) { const b = el.getBoundingClientRect(); if (b.width && !el.closest(".allg > span") && (b.left < -1 || b.right > innerWidth + 1 || el.closest(".plist") && (b.left < list.left - 1 || b.right > list.right + 1))) out.push(name(el) + " is cut off"); }
  for (const el of document.querySelectorAll(".goal, .team, .mate b, .di .t")) if (el.getBoundingClientRect().width < 40) out.push(name(el) + " has no room");
  return [...new Set(out)]; })()`);
for (const [w, h] of [[960, 700], [400, 800]]) { await size(w, h); seen[w] = await check(); for (const q of [".pr", ".mate[data-mate]", ".allg", ".oldt"]) { await js(`document.querySelector('${q}').click()`); await rest(); seen[w].push(...await check()); }
  await escape(); await escape(); await js('document.querySelector(".oldt").click()'); }""", full, project("quarry", staff=["poster"]), project("an-old-ceo-with-a-long-name-too"))
        self.assertEqual(got, {"960": [], "400": []})


if __name__ == "__main__":
    unittest.main()
