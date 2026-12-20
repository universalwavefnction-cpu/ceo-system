"""The owner's pins in the app (order 856): app/ui/pin.js in Node, tools/reach.py's `pin` against a scratch fleet with a
stand-in python for ceo.py and a stand-in ssh, the real `ceo.py pin --detach`, and app/src-tauri/src/tell.rs carrying a
pin's arguments, built by rustc alone. The page itself, the drops on their parts and the path from the app to a status
file are proven by the order's own check in Chromium."""
import json
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import book_pin
import test_calm_column
import test_tell
import test_tell_line
from test_tell_line import KERNEL, NODE, ROOT, RUSTC, ran

PIN = (ROOT / "app" / "ui" / "pin.js").as_uri()


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class Said(unittest.TestCase):
    def node(self, script):
        done = subprocess.run([NODE, "--input-type=module", "-e", f"import * as p from {json.dumps(PIN)};\n"
                               f"const MIN = 60 * 1000, NOW = Date.UTC(2026, 11, 19, 12), at = ago => new Date(NOW - ago * MIN).toISOString();\n"
                               f"process.stdout.write(JSON.stringify(await (async () => {{ {script} }})()));"],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_what_became_of_a_pin_in_the_owners_words(self):
        got = self.node("""return [{state: "open"}, {state: "taken", order: 812}, {state: "taken", order: "orders/0813-the-x.md"},
  {state: "taken"}, {state: "taken", order: "not an order"}, {state: "fixed", minutes: 0}, {state: "fixed", minutes: 14},
  {state: "fixed", minutes: 59}, {state: "fixed", minutes: 60}, {state: "fixed", minutes: 2879}, {state: "fixed", minutes: 2880},
  {state: "fixed", minutes: 4400}, {state: "fixed"}, {state: "fixed", minutes: -3}, {state: "parked"}].map(p.said);""")
        self.assertEqual(got, ["sent", "taken · order 812", "taken · order 813", "taken", "taken", "fixed · 0 min", "fixed · 14 min",
                               "fixed · 59 min", "fixed · 1 h", "fixed · 47 h", "fixed · 2 d", "fixed · 3 d", "fixed", "fixed", "parked"])

    def test_a_fix_over_a_day_old_is_neither_dropped_nor_listed_and_every_other_pin_is(self):
        got = self.node("""const pin = (id, state, ago, minutes) => ({id, where: "row/x", words: `w${id}`, at: at(ago), state, minutes});
const pins = [pin(1, "fixed", 25 * 60 + 10, 10), pin(2, "fixed", 25 * 60, 70), pin(3, "open", 90 * 24 * 60), pin(4, "taken", 3 * 24 * 60),
  {...pin(5, "fixed", 0, 0), at: "no time"}, pin(6, "fixed", 30, 16)];
return [pins.filter(one => p.shown(one, NOW)).map(one => one.id), (p.listed(pins, NOW).match(/<q>w\\d<\\/q>/g) || []).join(""),
  p.listed([pin(1, "fixed", 3 * 24 * 60, 5)], NOW)];""")
        self.assertEqual(got, [[2, 3, 4, 5, 6], "<q>w2</q><q>w3</q><q>w4</q><q>w5</q><q>w6</q>", ""])

    def test_the_list_draws_each_drop_its_words_and_its_state_and_escapes_them(self):
        got = self.node("""return [p.listed([{id: 2, where: "row/x", words: "b", at: at(5), state: "fixed", minutes: 3},
  {id: 1, where: "row/x", words: "<i>it's</i>", at: at(9), state: "<b>odd</b> & more"}], NOW), p.listed([], NOW)];""")
        self.assertEqual(got, ['<p class="dh">Pins</p><p class="dp"><span class="pin done">2</span><span><q>b</q> · fixed · 3 min</span></p>'
                               '<p class="dp"><span class="pin open">1</span><span><q>&lt;i&gt;it&#39;s&lt;/i&gt;</q> · '
                               '&lt;b&gt;odd&lt;/b&gt; &amp; more</span></p>', ""])

    def test_whose_ceo_the_next_number_and_the_book_winning_over_a_pin_sent(self):
        got = self.node("""return [["need/harbor/1", "ask/north/041-x", "row/orchard", "intent/k/a", "fixes/k", "old/harbor", "old", "stamp", "line"].map(p.whose),
  p.next([]), p.next([{id: 3}, {id: 1}]),
  p.merged([{id: 2, state: "taken"}, {id: 1, state: "open"}], [{id: 2, state: "open"}, {id: 4, state: "open"}]).map(one => [one.id, one.state])];""")
        self.assertEqual(got, [["harbor", "north", "orchard", "k", "k", "harbor", "kernel", "kernel", "kernel"], 1, 4,
                               [[1, "open"], [2, "taken"], [4, "open"]]])

    def test_the_model_keeps_only_whole_pin_rows(self):
        got = self.node("""const {model} = await import(%s);
const rows = [{id: 1, where: "row/x", words: "w", at: "t", state: "open", extra: 1}, {id: 0, where: "a", words: "w", state: "open"},
  {id: 2.5, where: "a", words: "w", state: "open"}, {id: "3", where: "a", words: "w", state: "open"}, {id: 4, where: 1, words: "w", state: "open"},
  {id: 5, where: "a", words: "w"}, null, {id: 6, where: "a", words: "w", state: "fixed", minutes: 3, merge: "m"}];
const file = book => ({name: "x.json", text: JSON.stringify({ceo: "x", status: {}, wave: {}, book})});
return [model({files: [file({pins: rows})]}, NOW).ceos[0].book.pins, model({files: [file({pins: "no"})]}, NOW).ceos[0].book.pins];""" %
                        json.dumps((ROOT / "app" / "ui" / "model.js").as_uri()))
        self.assertEqual(got, [[{"id": 1, "where": "row/x", "words": "w", "at": "t", "state": "open"},
                                {"id": 6, "where": "a", "words": "w", "state": "fixed", "minutes": 3}], []])


class Reach(test_tell_line.Reach):
    """`tools/reach.py pin`: the fleet's ceo.py pin, detached, here or over ssh, or a refusal that runs nothing."""
    test_a_line_here_runs_this_kernels_ceo_py_tell_detached_in_the_projects_folder = None
    test_a_line_over_ssh_is_quoted_whole_and_reaches_ceo_py_as_written = None
    test_a_thread_is_read_here_and_over_ssh_and_printed_as_it_was = None
    test_a_failed_run_exits_1_with_why = None
    test_each_refusal_exits_2_with_one_line_and_runs_nothing = None

    def test_a_pin_here_runs_ceo_py_pin_detached_in_the_projects_folder_and_prints_what_it_printed(self):
        self.stand_in(out="ceo: recorded pin 3.\n3\n")
        done = self.reach("pin", "harbor", "--where", "need/harbor/041-a.b", "--", "-the bar; $(x)")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "ceo: recorded pin 3.\n3\n", ""))
        self.assertEqual(ran(self.record), [{"argv": [str(KERNEL), "pin", "--detach", "--where", "need/harbor/041-a.b", "--", "-the bar; $(x)"],
                                             "cwd": str(self.work / "harbor"), "home": str(self.work)}])
        self.assertFalse(self.ssh_log.exists())

    def test_a_pin_over_ssh_is_quoted_whole(self):
        words = "it's; $(touch pwned) `touch pwned` \"x\" \\ * ~"
        done = self.reach("pin", "far", "--where", "row/far", "--", words)
        self.assertEqual(done.returncode, 0, done.stderr)
        there = f"cd {self.work / 'far'} && {self.work / 'python'} /k/ceo.py pin --detach --where row/far -- {shlex.quote(words)}"
        self.assertEqual(self.ssh_log.read_text(), f"-o BatchMode=yes -o ConnectTimeout=10 far.test {there}\n")
        self.assertEqual([one["argv"] for one in ran(self.record)], [["/k/ceo.py", "pin", "--detach", "--where", "row/far", "--", words]])
        self.assertEqual(list(self.work.rglob("pwned")), [])

    def test_a_failed_pin_exits_1_with_why(self):
        self.stand_in(err="ceo: refused: a pin's place is one line of 1 to 300 characters.\n", code=2)
        done = self.reach("pin", "harbor", "--where", "old", "--", "x")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertEqual(done.stderr, "reach: exited 2: ceo: refused: a pin's place is one line of 1 to 300 characters.\n")

    def test_each_refusal_exits_2_with_one_line_and_runs_nothing(self):
        for args, said in ((["orchard", "--where", "old", "--", "hi"], f"orchard is not in {self.work / 'fleet.json'}"),
                           (["harbor", "--", "hi"], "None is no part of the app"), (["harbor", "--where", "", "--", "hi"], "'' is no part"),
                           (["harbor", "--where", "row/x; touch y", "--", "hi"], "is no part"), (["harbor", "--where", "/row", "--", "hi"], "is no part"),
                           (["harbor", "--where=-x", "--", "hi"], "'-x' is no part"), (["harbor", "--where", "x" * 201, "--", "hi"], "is no part"),
                           (["harbor", "--where", "row/é", "--", "hi"], "is no part"), (["harbor", "--where", "old", "--", ""], "a line holds"),
                           (["harbor", "--where", "old", "--", " "], "a line holds"), (["harbor", "--where", "old", "--", "a\nb"], "a line holds"),
                           (["harbor", "--where", "old", "--", "a b"], "a line holds"), (["harbor", "--where", "old", "--", "x" * 2001], "a line holds")):
            with self.subTest(args=args):
                done = self.reach("pin", *args)
                self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1), done.stderr)
                self.assertIn(said, done.stderr)
                self.assertEqual((ran(self.record), self.ssh_log.exists()), ([], False))
        self.assertEqual(self.reach("pin", "harbor", "--where", "x" * 200, "--", "x" * 2000).returncode, 0)


class Detached(test_tell.Told):
    """The real `ceo.py pin --detach`: the pin is in the book and its number printed last at once; a child hands it over."""
    for name in [n for n in dir(test_tell.Told) if n.startswith("test_")]:
        locals()[name] = None
    del name

    def test_a_detached_pin_prints_its_number_last_at_once_and_a_child_hands_it_to_the_ceo(self):
        started = time.monotonic()
        done = subprocess.run([sys.executable, "-B", str(KERNEL), "pin", "--detach", "--where", "row/shop", "--", "-say", "who"],
                              cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual((done.returncode, done.stdout.splitlines(), done.stderr), (0, ["ceo: recorded pin 1.", "1"], ""))
        self.git("fetch", "-q", "origin")
        pins = book_pin.pins(self.repo, self.git("rev-parse", "origin/main").strip())
        self.assertEqual([(p["id"], p["where"], p["words"], p["state"]) for p in pins], [(1, "row/shop", "-say who", "open")])
        self.assertEqual(self.settled(1)["state"], "finished")
        self.assertTrue(self.record(1)["line"].startswith("pin 1 at row/shop: -say who\n"), self.record(1)["line"])
        refused = subprocess.run([sys.executable, "-B", str(KERNEL), "pin", "--detach", "--where", "x"], cwd=self.repo, env=self.env,
                                 stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual((refused.returncode, refused.stdout), (2, ""))


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class Pinning(unittest.TestCase):
    """app/ui/pinning.js and view.js in Node, the page stood in for: what a pinning click does and where his words open."""
    PARTS = """const events = {}, style = {}, editor = {style}, layer = {}, focused = [];
const rect = (top, height) => ({left: 100, top, bottom: top + height, width: 800, height});
let shift = 0, parts = [], hasEditor = false, list = null;
const field = {focus(options) { focused.push([style.top ?? null, options?.preventScroll === true]); }};
const col = {getBoundingClientRect: () => rect(-shift, 2000), insertAdjacentHTML(_, html) { hasEditor = html.includes('class="pinask"'); },
  querySelector(q) { return q === ".plist" ? list : q === ":scope > .drops" ? layer : hasEditor && q.includes("pinask") ? (q.endsWith("input") ? field : editor) : null; }};
const make = (id, top, inList = false) => ({dataset: {pin: id}, getClientRects: () => [rect(top - shift, 46)], getBoundingClientRect: () => rect(top - shift, 46),
  closest: q => q === ".plist" && inList ? list : null});
globalThis.document = {addEventListener(name, fn) { events[name] = fn; }, documentElement: {toggleAttribute() {}},
  querySelector: () => col, querySelectorAll: () => parts};
globalThis.window = {addEventListener() {}};
globalThis.getComputedStyle = () => ({visibility: "visible"});
const {start, pinned} = await import(%s);
const draw = () => pinned({ceos: [{name: "shop", book: {pins: []}}]}, 0);
start(draw);
const click = part => events.click({target: {closest: q => q === "[data-pin]" ? part : null}, preventDefault() {}, stopImmediatePropagation() {}});
events.keydown({key: "p", target: {}});
"""

    def node(self, script, page=None):
        page = Pinning.PARTS % json.dumps((ROOT / "app" / "ui" / "pinning.js").as_uri()) if page is None else page
        done = subprocess.run([NODE, "--input-type=module", "-e", f"{page}process.stdout.write(JSON.stringify(await (async () => {{ {script} }})()));"],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_his_words_open_under_the_copy_he_clicked_and_under_the_first_once_that_copy_is_gone(self):
        got = self.node("""const lane = make("ask/shop/041-x", 50), detail = make("ask/shop/041-x", 240);
parts = [lane, detail];
click(lane); const first = style.top;
click(detail); const second = style.top;
parts = [lane]; draw();
return [first, second, style.top];""")
        self.assertEqual(got, ["104px", "294px", "104px"])

    def test_in_a_scrolled_window_his_words_are_placed_under_the_part_before_the_field_takes_focus(self):
        got = self.node("""shift = 300; parts = [make("need/shop/1", 700)];
click(parts[0]);
return [focused, col.getBoundingClientRect().top + parseFloat(style.top)];""")
        self.assertEqual(got, [[["754px", True]], 454])

    def test_his_words_open_under_a_list_row_whose_top_is_scrolled_away_and_hide_once_none_of_it_shows(self):
        got = self.node("""list = {getBoundingClientRect: () => rect(300, 500)};
const clipped = make("need/shop/1", 280, true), above = make("need/shop/2", 240, true);
parts = [clipped, above];
click(clipped); const first = [style.top, style.display];
click(above);
return [first, style.display];""")
        self.assertEqual(got, [["334px", ""], "none"])

    def test_a_read_that_shows_then_hides_another_copy_outside_the_list_keeps_his_words_under_the_list_copy_he_clicked(self):
        got = self.node("""list = {getBoundingClientRect: () => rect(200, 600)};
const lane = make("need/shop/1", 50), detail = make("need/shop/1", 400, true), tops = [];
parts = [detail]; click(detail); tops.push(style.top);
parts = [lane, detail]; draw(); tops.push(style.top);
parts = [detail]; draw(); tops.push(style.top);
return tops;""")
        self.assertEqual(got, ["454px"] * 3)

    def test_a_pinning_click_on_a_row_of_a_scrolled_project_list_opens_his_words_focused_under_it(self):
        page = """const listeners = [], body = {}, layer = {}, style = {};
const rect = (top, height) => ({left: 100, top, bottom: top + height, width: 800, height});
const list = {scrollTop: 0, getBoundingClientRect: () => rect(258, 500)};
const row = {dataset: {pin: "row/project12"}, getBoundingClientRect: () => rect(760 - list.scrollTop, 46),
  getClientRects() { return [this.getBoundingClientRect()]; }, closest: q => q === ".plist" ? list : null};
let hasEditor = false;
const field = {focus() { if (style.display !== "none") document.activeElement = this; }};
const col = {classList: {toggle() {}}, getBoundingClientRect: () => rect(52, 800),
  insertAdjacentHTML(_, html) { if (html.includes('class="drops"')) hasEditor = html.includes('class="pinask"'); },
  querySelector(q) { return q === ".plist" ? list : q === ":scope > .drops" ? layer : hasEditor ? (q.endsWith("input") ? field : {style}) : null; }};
const main = {set innerHTML(value) { list.scrollTop = 0; hasEditor = false; document.activeElement = body; }};
globalThis.document = {activeElement: body, documentElement: {toggleAttribute() {}}, getElementById: () => main,
  addEventListener(name, fn, capture = false) { listeners.push({name, fn, capture}); },
  querySelector: q => q === ".plist" ? list : q === "#main .col" ? col : null, querySelectorAll: () => [row]};
globalThis.getComputedStyle = () => ({visibility: "visible"});
const book = {percent: 50, needs: [], says: null, intents: [{intent: "intents/a.md", title: "A", state: "building", built: 1, total: 2, merged: 1, planned: 2}]};
const files = Array.from({length: 12}, (_, i) => ({name: `p${i}.json`, text: JSON.stringify({ceo: `project${i + 1}`, status: {}, wave: {}, book})}));
globalThis.window = {addEventListener() {}, __TAURI__: {core: {invoke: async () => JSON.stringify({files})}}};
globalThis.setInterval = () => 0;
await import(%s);
await new Promise(setImmediate);
const dispatch = (name, target, key) => { let stopped = false;
  for (const l of listeners.filter(l => l.name === name).sort((a, b) => Number(b.capture) - Number(a.capture))) {
    l.fn({target, key, preventDefault() {}, stopImmediatePropagation() { stopped = true; }}); if (stopped) break; } };
""" % json.dumps((ROOT / "app" / "ui" / "view.js").as_uri())
        got = self.node("""dispatch("keydown", body, "p"); list.scrollTop = 200;
dispatch("click", {closest: q => q === "[data-pin]" ? row : null});
return [list.scrollTop, style.top, style.display, document.activeElement === field];""", page)
        self.assertEqual(got, [200, "562px", "", True])

    def test_a_pinning_click_on_the_lines_chip_opens_no_chooser_and_sends_no_draft(self):
        page = """const listeners = [], calls = [], main = {}, field = {value: "", matches: q => q === ".give input"};
let markup = "";
const col = {classList: {toggle() {}}, insertAdjacentHTML(_, html) { markup += html; }};
globalThis.document = {documentElement: {toggleAttribute() {}}, getElementById: () => main,
  addEventListener(name, fn, capture = false) { listeners.push({name, fn, capture}); },
  querySelector: q => q === ".give input" ? field : q === "#main .col" ? col : null};
globalThis.window = {addEventListener() {}, __TAURI__: {core: {async invoke(name, args) {
  if (name === "feed") return JSON.stringify({files: [{name: "kernel.json", text: JSON.stringify({ceo: "kernel", status: {}, wave: {}})}]});
  calls.push(name); return "1"; }}}};
globalThis.setInterval = globalThis.setTimeout = () => 0;
await import(%s);
await new Promise(setImmediate);
const dispatch = (name, target, key) => { let stopped = false;
  for (const l of listeners.filter(l => l.name === name).sort((a, b) => Number(b.capture) - Number(a.capture))) {
    l.fn({target, key, preventDefault() {}, stopImmediatePropagation() { stopped = true; }}); if (stopped) break; } };
const pinOf = mark => { const open = [];  // the innermost part around the first tag that carries mark
  for (const [tag] of markup.matchAll(/<\\/?(?:div|button|input)\\b[^>]*>/g)) {
    if (tag.startsWith("</")) open.pop(); else if (tag.includes(mark)) return [...open, tag].reverse().map(t => t.match(/data-pin="([^"]+)"/)?.[1]).find(Boolean) ?? null;
    else if (!tag.startsWith("<input")) open.push(tag); } return null; };
""" % json.dumps((ROOT / "app" / "ui" / "view.js").as_uri())
        # the board read asks for the line's staff; only what a click sends counts here
        got = self.node("""field.value = "Draft message"; dispatch("input", field);
markup = ""; dispatch("keydown", {}, "p");
const ids = ['class="to"', 'placeholder="One line"', 'class="kbd"'].map(pinOf);
markup = "";
dispatch("click", {closest: q => q === "[data-pin]" ? {dataset: {pin: ids[0]}} : q.includes(".give button.to") ? {matches: s => s === ".to"} : null});
await new Promise(setImmediate);
return [ids, markup.includes('class="chooser"'), calls.filter(name => name !== "staff")];""", page)
        self.assertEqual(got, [["line", "line", "line"], False, []])


@unittest.skipUnless(NODE, "node is not installed, and the app's column is drawn in it")
class OldPins(unittest.TestCase):
    def test_an_old_ceos_pins_on_its_need_are_listed_under_its_folded_row_once_the_fold_opens(self):
        got = Pinning.node(self, """const {calm} = await import(%s), {model} = await import(%s);
const NOW = Date.UTC(2026, 11, 19, 12), at = min => new Date(NOW - min * 60000).toISOString();
const pins = [{id: 1, where: "need/orchard/1", words: "say <who>", at: at(40), state: "fixed", minutes: 14},
  {id: 2, where: "old/orchard", words: "gone by now", at: at(5000), state: "fixed", minutes: 3}];
const book = {percent: null, says: null, intents: [], needs: [{id: 1, kind: "try", what: "The cart", at: at(60)}], pins};
const m = model({files: [{name: "orchard.json", text: JSON.stringify({ceo: "orchard", status: {}, wave: {}, book})}]}, NOW);
const draw = olds => calm(m, NOW, {open: new Set(), lanes: new Set(), olds});
return [draw(true).match(/data-pin="old\\/orchard".*?<\\/div>(.*?)<\\/div><\\/div>/)?.[1] ?? null, draw(false).includes("Pins")];""" % (
            json.dumps((ROOT / "app" / "ui" / "calm.js").as_uri()), json.dumps((ROOT / "app" / "ui" / "model.js").as_uri())), page="")
        self.assertEqual(got, ['<div class="pdet"><p class="dh">Pins</p><p class="dp"><span class="pin done">1</span>'
                               '<span><q>say &lt;who&gt;</q> · fixed · 14 min</span></p>', False])


@unittest.skipUnless(test_calm_column.CHROME and NODE, "Playwright's headless Chromium is not here, and where a click lands is measured in it")
class DisabledPill(unittest.TestCase):
    def test_while_pinning_a_disabled_ask_button_in_the_lanes_and_in_the_detail_lets_the_click_through_to_its_part(self):
        c = test_calm_column
        board = c.feed(c.status("shop", c.book(intents=[c.intent("Cart", 1, 3, c.HOUR)]), asks=[("Which cart?", c.HOUR, dict(kind="taste"))]))
        index = (c.UI / "index.html").read_text()
        head = "".join(f'<link rel="stylesheet" href="{(c.UI / n).as_uri()}">' for n in re.findall(r'href="([^"]+\.css)"', index))
        script = """<script type="module">import {model} from "__UI__/model.js"; import {calm} from "__UI__/calm.js";
const main = document.getElementById("main"), out = [];
main.innerHTML = calm(model(__FEED__, __NOW__), __NOW__, {open: new Set(["shop"]), lanes: new Set(), olds: false});
for (const pinning of [true, false]) {
  document.documentElement.toggleAttribute("data-pinning", pinning);
  for (const b of main.querySelectorAll("[data-pin] .pill:disabled")) { const r = b.getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    out.push([pinning, hit?.closest("[data-pin]")?.dataset.pin ?? null, !!hit?.closest(":disabled")]); } }
document.body.insertAdjacentHTML("beforeend", `<pre id="measured">${JSON.stringify(out)}</pre>`);</script>""".replace(
            "__UI__", c.UI.as_uri()).replace("__FEED__", json.dumps(board)).replace("__NOW__", str(c.NOW * 1000))
        with tempfile.TemporaryDirectory() as work:
            page = Path(work, "page.html")
            page.write_text(f'<!doctype html><html><head><meta charset="utf-8">{head}{script}</head><body>{index.split("<body>", 1)[1].split("</body>", 1)[0]}</body></html>')
            dumped = subprocess.run([c.CHROME, "--no-sandbox", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={work}/profile",
                                     "--allow-file-access-from-files", "--window-size=1440,900", "--virtual-time-budget=10000", "--dump-dom", page.as_uri()],
                                    capture_output=True, text=True, timeout=600, env=c.CHROME_ENV).stdout
        self.assertIn('<pre id="measured">', dumped, "Chromium drew no column")
        got = json.loads(dumped.rsplit('<pre id="measured">', 1)[1].split("</pre>", 1)[0])
        self.assertEqual(got, [[True, "ask/shop/010-ask", False]] * 2 + [[False, "ask/shop/010-ask", True]] * 2)


@unittest.skipUnless(RUSTC, "rustc is not installed, and tell.rs is built by it alone")
class Tell(test_tell_line.Tell):
    """tell.rs carries a pin's arguments, as main.rs's `pin` hands them, each whole."""
    test_a_call_passes_each_argument_alone_with_ceo_home_and_returns_what_it_printed = None
    test_a_failed_run_returns_its_last_stderr_line_with_its_exit = None
    test_the_kernel_is_the_absolute_path_in_app_kernel_whose_tools_reach_py_is_a_file = None

    def test_a_pin_reaches_reach_py_whole_and_its_number_comes_back(self):
        said, calls = self.run_try("pin", "north", "--where", "need/north/1", "--", "-it's $(x); y", out="ceo: recorded pin 2.\n2\n")
        self.assertEqual(said, "ok ceo: recorded pin 2.\n2\n")
        self.assertEqual([one["argv"] for one in calls],
                         [[str(self.kernel / "tools" / "reach.py"), "pin", "north", "--where", "need/north/1", "--", "-it's $(x); y"]])
        main = (ROOT / "app" / "src-tauri" / "src" / "main.rs").read_text()
        self.assertIn('&["pin", &ceo, "--where", &part, "--", &text]', main)


if __name__ == "__main__":
    unittest.main()
