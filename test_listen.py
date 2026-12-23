"""He speaks into the chat's line (order 1228): app/ui/index.html in headless Chromium, driven by real keys and presses, with the helper's lines handed over by the
test; app/src-tauri/src/listen.rs built by rustc alone, with a script in the helper's place; and what the Mac asks of an app that hears."""
import json
import os
import plistlib
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import test_calm_column as column
import test_talk_page as talk
from test_app_delete import RUSTC

ROOT = Path(__file__).resolve().parent
TAURI = ROOT / "app" / "src-tauri"
# The app's one microphone: window.ears, each start as the app was asked for it, {language, heard: its Channel}; window.hushed, how often it was ended.
EAR = r"""
{ const was = window.__TAURI__.core.invoke; window.ears = []; window.hushed = 0; window.deny = "";
  Object.assign(window.__TAURI__.core, {Channel: class { onmessage = () => {}; }, invoke: async (name, args) => { if (name === "listen") { if (deny) throw deny; return void ears.push(args); } if (name === "hush") return void hushed++; return was(name, args); }}); }
window.hear = (line, n = -1) => ears.at(n).heard.onmessage(JSON.stringify(line));"""
STEPS = r"""const wait = ms => new Promise(done => setTimeout(done, ms)), mic = () => press("#side .speak"), comes = (line, n = -1) => js(`void window.hear(${JSON.stringify(line)}, ${n})`), half = (partial, final = "", n = -1) => comes({final, partial}, n);
const over = (why = "done") => comes({over: why}), on = () => js('document.querySelector("#side .speak").getAttribute("aria-pressed") === "true"'), ears = () => js("window.ears.map(one => one.language)"), hushed = () => js("window.hushed");
const says = () => js('document.querySelector("#side .told").innerText'), caret = at => js(`${line}.setSelectionRange(${at}, ${at})`), at = () => js(`${line}.selectionStart`), tongue = () => js('document.querySelector("#side .tongue [aria-pressed=true]").innerText');
const choose = word => press(`#side .tongue button:nth-child(${word === "EN" ? 1 : 2})`), back = () => key("Backspace", 8, {commands: ["deleteBackward"]}), sight = () => js(`${line}.scrollHeight - ${line}.clientHeight - ${line}.scrollTop < 3`);
const chat = async ceo => { if (await js('document.querySelector(".place")?.dataset.of') !== ceo) await row(ceo); await until(`document.querySelector(".place")?.dataset.of === "${ceo}"`); await meet(); await until('!!document.querySelector("#side .speak")'); };
const box = q => js(`(b => [b.left, b.top, b.right, b.bottom].map(Math.round))(document.querySelector("#side ${q}").getBoundingClientRect())`), look = () => js('(s => [s.backgroundColor, s.color])(getComputedStyle(document.querySelector("#side .speak")))');
const told_ = "Stopped, because you touched the line. Press the microphone to go on.", touched = async () => !await on() && await says() === told_, off = async () => { for (let n = 0; n < 500 && await on(); n++) await wait(10); };  // a moved caret is told a frame later
const click = async (x, clickCount = 1) => { const [left, top_, , bottom] = await box(".give textarea"); for (const type of ["mousePressed", "mouseReleased"]) await cdp("Input.dispatchMouseEvent", {type, x: left + x, y: (top_ + bottom) / 2, button: "left", clickCount}); };
await chat("alpha");
"""

# He speaks and touches the line at random, ROUNDS steps from one SEED. What must stand there is told from the steps alone: `own`, the line as he left it or as it stood at the press, then the settled words, then the
# half-heard ones. `listens`: the microphone is on; `late`: he pressed again, and its last words may still come. After a touch the helper talks on, and nothing of it may be written. bad: what went wrong, with the last steps before it.
RANDOM = r"""let seed = SEED; const chance = n => { seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) % n; };
const NAMES = "lamp door light window table cable garden river paper stone morning bridge letter candle engine basket winter silver harbor meadow".split(" "), join = (...all) => all.reduce((head, words) => words ? head + (/\S$/.test(head) ? " " : "") + words : head, "");
const steps = [], TOUCHES = {
  letter: () => write("x"), space: () => write(" "), inside: async n => { await caret(chance(n)); await write("yz"); }, back, forward: async n => { await caret(chance(n)); await key("Delete", 46, {commands: ["deleteForward"]}); },
  word, left: () => arrow("ArrowLeft", 37, "moveLeft"), select: n => { const from = chance(n); return js(`${line}.setSelectionRange(${from}, ${from + 1 + chance(n - from)})`); },
  click: () => click(20 + chance(30)), compose: async () => { await cdp("Input.imeSetComposition", {text: "ni", selectionStart: 2, selectionEnd: 2}); await cdp("Input.insertText", {text: "\u4f60"}); }};
let own = "", settled = "", phrase = [], listens = false, late = false; seen.bad = []; seen.did = {}; seen.stopped = 0;
for (let n = 0; n < ROUNDS && !seen.bad.length; n++) {
  const stands = join(own, settled, phrase.join(" ")), what = chance(9); let step = "hear";
  if (what < 2) {
    step = "press"; await mic(); [listens, late] = [!listens, listens]; if (listens) [own, settled, phrase] = [stands, "", []];
  } else if (what < 6 || stands.length < 9) {
    if (!listens && !late) { if (await js("window.ears.length")) await half("ghost", "A ghost."); }
    else {
      if (chance(4)) phrase = phrase.slice(0, Math.max(0, phrase.length - chance(3))).concat(Array.from({length: chance(4)}, () => NAMES[chance(NAMES.length)]));
      const final = chance(3) ? "" : phrase.join(" "); await half(final ? "" : phrase.join(" "), final); if (final) [settled, phrase] = [join(settled, final), []]; if (late && !chance(3)) { await over(); late = false; }
    }
  } else {
    step = Object.keys(TOUCHES)[chance(10)]; const was = await hand(); await TOUCHES[step](stands.length); await wait(20);
    if (await hand() !== was) { if (listens) { await off(); seen.stopped++; if (!await touched()) seen.bad.push("the page does not say that his touch ended it"); } [own, settled, phrase, listens, late] = [await field(), "", [], false, false]; seen.did[step] = (seen.did[step] ?? 0) + 1; }
  }
  const got = await field(), want = join(own, settled, phrase.join(" ")); steps.push([step, got]); if (got !== want) seen.bad.push(`not "${want}"`); if (await on() !== listens) seen.bad.push(`it ${listens ? "ended" : "goes on"}`);
  if (got.length > 110) { await clear(); [own, settled, phrase, listens, late] = ["", "", [], false, false]; }
}
if (seen.bad.length) seen.bad.push(...steps.slice(-9));"""


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install chromium-headless-shell)")
class Page(unittest.TestCase):
    def drive(self, steps):
        with unittest.mock.patch.object(talk, "STAND_IN", talk.STAND_IN + EAR):
            return talk.Page.drive(self, STEPS + steps)

    def test_the_words_stand_after_his_own_while_he_speaks_and_the_last_ones_still_come_once_he_ends_it(self):
        got = self.drive("""await write("Look,"); await mic(); seen.starts = [await ears(), await on(), await js(`document.activeElement === ${line}`)]; seen.line = [];
const line_ = async () => seen.line.push(await field()); for (const words of [["the lamb"], ["the lamp is"], ["", ""], ["the lamp is lit"], ["and the", "The lamp is lit."], ["", "And the door."]]) { await half(...words); await line_(); }
await half("so be"); await mic(); seen.ends = [await hushed(), await on(), await says()]; await half("", "So be it."); await line_(); await over(); await half("ghost"); await comes({state: "listening"}); await line_();
await mic(); await mic(); seen.quick = [await ears(), await hushed(), await on()]; seen.told = await told();""")
        self.assertEqual(got, dict(
            starts=[["en-US"], True, True], ends=[1, False, ""], quick=[["en-US", "en-US"], 2, False], told=[],
            line=["Look, the lamb", "Look, the lamp is", "Look,", "Look, the lamp is lit", "Look, The lamp is lit. and the", "Look, The lamp is lit. And the door.",
                  "Look, The lamp is lit. And the door. So be it.", "Look, The lamp is lit. And the door. So be it."]))

    # hand: the line, with | where his caret stands or [ ] around what he selected. lid: he typed `own`, and more is half heard. later: what is heard of it after that.
    HAND = """const hand = () => js(`(f => f.value.slice(0, f.selectionStart) + (f.selectionStart === f.selectionEnd ? "|" : "[" + f.value.slice(f.selectionStart, f.selectionEnd) + "]") + f.value.slice(f.selectionEnd))(${line})`);
const later = async () => { await half("the lamp is lit and"); await half("", "The lamp is lit, and the door."); await over(); await wait(20); }, lid = async (own = "Dear all") => { await clear(); await wait(20); await write(own); await mic(); await comes({state: "listening"}); await half("the lamp is lid"); };
const word = () => key("Backspace", 8, {commands: ["deleteWordBackward"]}), arrow = (name, code, move) => key(name, code, {commands: [move]}), select = (from, to, way = "none") => js(`${line}.setSelectionRange(${from}, ${to}, "${way}")`);
"""

    def test_whatever_he_touches_ends_it_and_what_stood_there_stays_with_his_caret(self):
        got = self.drive(self.HAND + """seen.stands = {}; seen.wrong = []; const touches = {
  letter: () => write("t"), inside: async () => { await caret(4); await write("s"); }, back, word, "all of it": clear, "select all": all, left: () => arrow("ArrowLeft", 37, "moveLeft"), home: () => arrow("Home", 36, "moveToBeginningOfLine"),
  "left and back": async () => { await arrow("ArrowLeft", 37, "moveLeft"); await off(); await arrow("ArrowRight", 39, "moveRight"); }, "a letter and back": async () => { await write("x"); await back(); }, selected: () => select(9, 12, "backward"), "over a selection": async () => { await select(18, 24); await write("is lit"); },
  "cut out": async () => { await select(8, 17); await key("x", 88, {commands: ["cut"]}); }, click: () => click(3), "double click": async () => { await click(12); await click(12, 2); },
  composed: () => cdp("Input.imeSetComposition", {text: "ni", selectionStart: 2, selectionEnd: 2})};
for (const [name, touch] of Object.entries(touches)) {
  await lid(); const before = [await field(), await on(), await hushed()]; await touch(); await off(); const stands = seen.stands[name] = await hand(), after = [await touched(), await hushed()]; await later();
  if (JSON.stringify([before, after, await hand(), await touched()]) !== JSON.stringify([["Dear all the lamp is lid", true, before[2]], [true, before[2] + 1], stands, true])) seen.wrong.push([name, before, after, await hand(), await says()]);
}
await cdp("Input.insertText", {text: "\\u4f60"}); seen.whole = await hand(); seen.told = await told(); await lid(); await select(9, 12, "backward"); await later(); seen.way = await js(`${line}.selectionDirection`);""")
        lid = "Dear all the lamp is lid"
        self.assertEqual(got, dict(wrong=[], whole=lid + "你|", told=[], way="backward", stands={
            "letter": lid + "t|", "inside": "Dears| all the lamp is lid", "back": lid[:-1] + "|", "word": "Dear all the lamp is |", "all of it": "|", "select all": f"[{lid}]", "left": lid[:-1] + "|d", "home": "|" + lid,
            "left and back": lid + "|", "a letter and back": lid + "|", "selected": "Dear all [the] lamp is lid", "over a selection": "Dear all the lamp is lit|", "cut out": "Dear all| is lid", "click": "|" + lid,
            "double click": "[Dear] all the lamp is lid", "composed": lid + "ni|"}))

    def test_a_touch_the_browser_has_not_told_of_yet_or_never_tells_of_is_one(self):
        got = self.drive(self.HAND + """await lid(); await js(`(f => { f.setSelectionRange(3, 3); hear({final: "", partial: "the lamp is lit"}); })(${line})`); seen.once = [await hand(), await touched()];
await lid(); seen.typed = await js(`(f => { document.execCommand("insertText", false, "t"); return document.querySelector("#side .speak").ariaPressed; })(${line})`); await lid(); seen.begun = await js(`(f => { f.dispatchEvent(new CompositionEvent("compositionstart")); return document.querySelector("#side .speak").ariaPressed; })(${line})`);
await clear(); await write("Dear all"); await js(`(f => { f.setSelectionRange(3, 3); document.querySelector("#side .speak").click(); })(${line})`); await wait(40); seen.before = [await hand(), await on()];
await js('window.addEventListener("selectionchange", event => event.stopImmediatePropagation(), true)');  // as WebKit does when a Tab into the line moves his caret
await lid(); await key("ArrowLeft", 37, {modifiers: 8, commands: ["moveLeftAndModifySelection"]}); await wait(40); seen.never = [await hand(), await touched()]; await lid(); await half("the lamp"); seen.none = [await hand(), await on()];""")
        self.assertEqual(got, dict(once=["Dea|r all the lamp is lid", True], typed="false", begun="false", before=["Dea|r all", True], never=["Dear all the lamp is li[d]", True], none=["Dear all the lamp|", True]))

    def test_what_leaves_his_caret_at_the_end_or_is_not_his_is_no_touch(self):
        got = self.drive(self.HAND + """const end = async () => click((await js(`${line}.clientWidth`)) - 3), goes = async act => { await lid(); const ended = await hushed(); await act(); await wait(40); await half("the lamp is lit"); return [await hand(), await on(), await hushed() - ended]; }; seen.no = {};
for (const [name, act] of Object.entries({click: end, End: () => arrow("End", 35, "moveToEndOfLine"), Shift: () => key("Shift", 16), "Tab and back": async () => { await key("Tab", 9); await key("Tab", 9, {modifiers: 8}); }, beside: () => press("#side .size"), "the dashboard": async () => { await aimed(); await half("the lamp"); await wait(40); seen.keyboard = await js('document.activeElement.closest("#side, #main").id'); await end(); }, over: () => press("#side .size"), language: () => choose("RU")})) seen.no[name] = await goes(act);
await mic(); await over(); await clear(); await send("Ship it"); await mic(); await comes({state: "listening"}); await answer("no ssh", "no"); await holds("Not sent"); await wait(40); seen.failed = [await hand(), await on(), await says()]; await half("now"); await half("", "Now."); seen.after = await hand();
await enter(); await mic(); await half("um"); await answer("no ssh", "no"); await holds("Not sent"); await half(""); await wait(40); seen.withdrawn = [await hand(), await on()]; await enter(); await mic(); await mic(); await answer("no ssh", "no"); await holds("Not sent"); await wait(40); await half("", "And the last."); seen.last = [await hand(), await says()];""")
        self.assertEqual(got.pop("no"), {name: ["Dear all the lamp is lit|", True, 0] for name in ("click", "End", "Shift", "Tab and back", "beside", "the dashboard", "over")} | {"language": ["Dear all the lamp is lid the lamp is lit|", True, 1]})
        # what could not be sent comes back into the line by itself: the app wrote it, not he
        self.assertEqual(got, dict(keyboard="main", failed=["Ship it|", True, "Listening. Press again to stop."], after="Ship it Now.|", withdrawn=["Ship it Now.|", True], last=["Ship it Now. And the last.|", ""]))

    def test_one_press_goes_on_behind_what_stands_there_and_the_start_before_it_writes_no_more(self):
        got = self.drive(self.HAND + """const goes = async (touch, own) => { await lid(own); await touch(); await off(); const said = await touched(); await mic(); await half("the lamp is lid and", "", -2); await half("and"); await half("", "And the door.", -2); await half("and the"); const stands = [said, await on(), await hand()]; await mic(); await over(); return stands; };
seen.on = {mended: await goes(async () => { await back(); await write("t"); }), room: await goes(word), inside: await goes(async () => { await select(18, 24); await write("glows"); }), caret: await goes(() => caret(2)), selected: await goes(() => select(0, 4)), emptied: await goes(clear), first: await goes(word, ""), comma: await goes(() => write(", "))};
await lid(); await back(); await write("t, "); await caret(3); await write("r"); seen.typing = [await touched(), await hand()]; await mic(); seen.pressed = [await says(), await on()];""")
        self.assertEqual(got, dict(typing=[True, "Dear|r all the lamp is lit, "], pressed=["Getting ready", True], on={name: [True, True, line + "|"] for name, line in dict(
            mended="Dear all the lamp is lit and the", room="Dear all the lamp is and the", inside="Dear all the lamp glows and the", caret="Dear all the lamp is lid and the", selected="Dear all the lamp is lid and the",
            emptied="and the", first="the lamp is and the", comma="Dear all the lamp is lid, and the").items()}))

    def test_after_his_second_press_the_last_words_settle_unless_he_touches_the_line_first(self):
        got = self.drive(self.HAND + """const last = async touch => { await lid(); await mic(); await touch?.(); await wait(40); await half("the lamp is lit"); await half("", "The lamp is lit."); await over(); return [await hand(), await says(), await hushed()]; };
seen.last = [await last(), await last(() => write("!")), await last(() => caret(4)), await last(() => mic())]; await mic(); await over("silence"); await write("x"); seen.silence = [await says(), await hand()];""")
        self.assertEqual(got, dict(last=[["Dear all The lamp is lit.|", "", 1], ["Dear all the lamp is lid!|", "", 2], ["Dear| all the lamp is lid", "", 3], ["Dear all the lamp is lid The lamp is lit.|", "The microphone stopped by itself. Press it to go on.", 4]],
                                   silence=["Stopped after a long silence. Press the microphone to go on.", "Dear all the lamp is lid The lamp is lit.x|"]))

    def test_at_random_each_heard_word_stands_once_after_his_own_and_after_a_touch_only_he_changes_the_line(self):
        got = self.drive(self.HAND + RANDOM.replace("SEED", "1242").replace("ROUNDS", "700"))
        self.assertEqual(got["bad"], [])
        self.assertGreater(min(len(got["did"]), got["stopped"] / 6, min(got["did"].values())), 9, got)

    def test_escape_ends_the_listening_before_it_leaves_and_enter_or_another_chat_lets_nothing_late_in(self):
        got = self.drive("""await mic(); await half("one two"); await escape(); seen.escape = [await hushed(), await on(), await open()]; await half("", "One two."); await over(); seen.late = await field(); await escape(); seen.left = await open();
await chat("alpha"); await mic(); await half("three"); await enter(); await until("window.waits.length > 0"); await half("", "Three."); seen.enter = [await told(), await hushed(), await on(), await field()]; await over();
await mic(); await half("for alpha"); await chat("beta"); await until(`${line}.value === ""`); await half("late for alpha"); seen.other = [await hushed(), await on(), await field()]; await chat("alpha"); seen.kept = await field();
await clear(); await mic(); await enter(); seen.nothing = [await hushed(), await on(), (await told()).length]; await mic(); await js("void (window.x = ears.at(-1))"); await press("#side .shut"); seen.shut = [await open(), await hushed()];""")
        self.assertEqual(got, dict(escape=[1, False, True], late="One two.", left=False, enter=[[["alpha", None, "One two. three"]], 2, False, ""], other=[3, False, ""], kept="for alpha",
                                   nothing=[4, False, 1], shut=[False, 5]))

    def test_the_other_language_goes_on_at_once_is_kept_and_a_fetch_that_failed_is_tried_again_by_its_word(self):
        got = self.drive("""await mic(); await half("privet"); await choose("RU"); seen.on = [await ears(), await hushed(), await on(), await tongue()]; await half("", "Privet.", 0); await half("\\u0434\\u0430"); await half("", "Late.", 0); seen.both = await field(); await mic(); await over();
await js("void (window.old = true)"); await cdp("Page.reload"); await until('!window.old && document.querySelectorAll(".pr").length > 1'); await chat("alpha"); seen.kept = await tongue();
await mic(); await comes({state: "fetching"}); seen.fetching = await says(); await comes({error: "fetch"}); await over(); seen.failed = [await says(), await on(), await tongue()]; await choose("RU"); seen.again = [(await ears()).length, await on()]; await choose("RU"); await mic(); await over();
await choose("RU"); seen.idle = [(await ears()).length, await on()]; await mic(); await comes({error: "fetch"}); await over(); await choose("EN"); seen.back = [await tongue(), await on(), await says(), (await ears()).length];""")
        self.assertEqual(got, dict(
            on=[["en-US", "ru-RU"], 1, True, "RU"], both="Privet. да", kept="RU", fetching="Fetching Russian for this Mac, only once. Nothing of yours goes out.",
            failed=["Russian could not be fetched. Press RU again, type on, or add it in System Settings, Keyboard, Dictation.", False, "RU"],
            again=[2, True], idle=[2, False], back=["EN", False, "", 3]))

    def test_when_it_cannot_listen_or_ends_by_itself_it_says_so_and_he_types_on(self):
        got = self.drive("""seen.said = []; for (const error of ["denied", "old", "language", "fetch", "microphone", "helper", "toString", "some reason"]) { await mic(); await comes({error}); await over(); seen.said.push(await says()); await write("x"); }
for (const why of ["silence", "limit", "done"]) { await mic(); await comes({state: "listening"}); await over(why); seen.said.push(await says(), await on()); } seen.field = await field();
await js('void (window.deny = "no command listen")'); await mic(); await until('document.querySelector("#side .told").innerText.includes("no command")'); seen.off = await on();""")
        said = got.pop("said")
        self.assertEqual(got, dict(field="x" * 8, off=False))
        self.assertEqual([word for word, one in zip(("System Settings", "macOS 26", "spoken English", "EN again", "Connect", "install the app again", "toString", "some reason"), said) if word not in one], [])
        self.assertEqual(said[8:], ["Stopped after a long silence. Press the microphone to go on.", False, "Stopped after ten minutes. Press the microphone to go on.", False,
                                    "The microphone stopped by itself. Press it to go on.", False])

    def test_a_word_he_begins_to_compose_ends_it_one_begun_before_is_done_first_and_a_mouse_that_moves_holds_nothing_up(self):
        got = self.drive("""const compose = () => cdp("Input.imeSetComposition", {text: "ni", selectionStart: 2, selectionEnd: 2}), chosen = () => cdp("Input.insertText", {text: "\\u4f60"}); await mic(); await half("so"); await compose(); seen.composing = [await field(), await touched()]; await half("so the door"); await half("", "So the door."); await chosen(); seen.composed = await field();
await clear(); await js(`void ${line}.addEventListener("compositionend", () => { window.composed = document.querySelector("#side .speak").ariaPressed; })`); await compose(); await mic(); seen.done = await js("window.composed"); await half("the door"); await half("", "The door."); seen.first = [await field(), await on()]; await mic(); await compose(); await half("", "Late."); await chosen(); seen.ended = [await field(), await on(), await says()];
await clear(); await mic(); seen.moving = []; const hand = (type, more) => js(`void document.body.dispatchEvent(new PointerEvent("${type}", {bubbles: true, ...${JSON.stringify(more)}}))`); await hand("pointerdown", {button: 0, buttons: 1}); await hand("pointerup", {button: 0, buttons: 0});
for (const word of ["a", "b", "c"]) { await hand("pointermove", {buttons: 0}); await half(word); await wait(30); seen.moving.push(await field()); }""")
        self.assertEqual(got, dict(composing=["soni", True], composed="so你", done="false", first=["ni The door.", True], ended=["ni The door.你", False, ""], moving=["a", "b", "c"]))

    def test_it_is_large_above_the_line_and_small_in_it_and_the_newest_words_stay_in_sight(self):
        got = self.drive("""await cdp("Emulation.setDeviceMetricsOverride", {width: 1280, height: 800, deviceScaleFactor: 1, mobile: false}); await wait(80); const long = "he goes on speaking for much longer than the line beside the dashboard is high".repeat(9);
seen.over = [await box(".speak"), await box(".line")]; const quiet = await look(); await mic(); const lit = await look(); seen.colours = [quiet, lit]; await half(long); await press("#side .size"); await wait(80); seen.turned = [await sight(), await on(), await field() === long];
await half(long + " indeed"); const [l, t, r, b] = await box(".speak"), [, from, , to] = await box(".line"), [kbd] = await box(".kbd"); seen.beside = [r - l, b - t, t > from && b < to, kbd - r]; seen.sight = await sight();
await key("Home", 36, {commands: ["moveToBeginningOfDocument"]}); await off(); await half(long + " he does"); seen.stays = [await at(), await sight(), await field() === long + " indeed"]; seen.still = (await look())[0];""")
        self.assertEqual(got, dict(over=[[608, 628, 672, 692], [210, 708, 1070, 760]], colours=[["rgb(16, 24, 40)", "rgb(255, 255, 255)"], ["rgb(164, 51, 107)", "rgb(255, 255, 255)"]],
                                   turned=[True, True, True], beside=[36, 36, True, 4], sight=True, stays=[0, False, True], still="rgba(0, 0, 0, 0)"))


HELPER = r"""#!%s
import os, sys, time
how = sys.argv[1]
say = lambda line: print(line, flush=True)
with open(os.environ["MARK"], "a") as mark: mark.write(f"{os.getpid()}\n")
if how == "dies": sys.exit(1)
say('{"state":"listening"}')
if how == "talk": say('{"state":"fetching"}'); time.sleep(1.5); say('{"final":"","partial":"\u0434\u0430 \\"it\'s\\", and"}'); say("no line"); sys.exit()
if how == "deaf": time.sleep(60)
import threading
closed = threading.Event(); threading.Thread(target=lambda: (sys.stdin.read(), closed.set()), daemon=True).start()
n = 0
while not closed.wait(.05): n += 1; say('{"final":"","partial":"um %%d"}' %% n if how == "new" else ['{"final":"","partial":"um"}', '{"partial":"um","final":""}'][n %% 2])
say('{"final":"Last.","partial":""}'); os._exit(0)
""" % sys.executable
TRY = """#[path = %s] mod listen;
use std::{path::Path, sync::mpsc::channel, time::Duration};
fn main() {
    let a: Vec<String> = std::env::args().collect();
    let times = [3, 4, 5].map(|n| Duration::from_millis(a[n].parse().unwrap()));
    let ((tell, first), me, helper, how) = (channel(), listen::next(), a[1].clone(), a[2].clone());
    if a[6] == "along" { listen::next(); }
    let one = std::thread::spawn(move || listen::listen(Path::new(&helper), &[&how], times, me, |line| { println!("{line}"); let _ = tell.send(()); }));
    first.recv().unwrap();
    match a[6].as_str() { "hush" => { listen::next(); } "again" => listen::listen(Path::new(&a[1]), &["same"], times, listen::next(), |line| println!("2 {line}")), _ => {} }
    one.join().unwrap();
}"""
LAST, SILENCE, LIMIT, DONE = ('{"final":"Last.","partial":""}', *('{"over":"%s"}' % why for why in ("silence", "limit", "done")))


def alive(pid):
    try:
        os.kill(pid, 0)
        return not Path(f"/proc/{pid}/stat").exists() or Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


@unittest.skipUnless(RUSTC, "rustc is not installed, and listen.rs is built by it")
class Helper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        (cls.work / "try.rs").write_text(TRY % json.dumps(str(TAURI / "src/listen.rs")))
        built = subprocess.run([RUSTC[0], "--edition", "2021", "-D", "warnings", "-o", str(cls.work / "try"), str(cls.work / "try.rs")], env=RUSTC[1], capture_output=True, text=True, timeout=300)
        if built.returncode:
            raise AssertionError(built.stderr)
        cls.helper = cls.work / "helper"
        cls.helper.write_text(HELPER)
        cls.helper.chmod(0o755)

    def start(self, name, how, quiet, limit, grace, then="", helper=None):
        mark = self.work / f"mark-{name}"
        mark.touch()
        return mark, subprocess.Popen([str(self.work / "try"), str(helper or self.helper), how, *map(str, (quiet, limit, grace)), then], env={**os.environ, "MARK": str(mark)}, stdout=subprocess.PIPE, text=True)

    def test_its_lines_go_on_as_they_are_and_each_end_is_told_last_with_no_helper_left(self):
        cases = {"talk": ("talk", 700, 30000, 9000), "same": ("same", 700, 15000, 9000), "limit": ("new", 700, 2500, 9000), "hush": ("new", 30000, 30000, 9000, "hush"), "deaf": ("deaf", 30000, 30000, 500, "hush"),
                 "again": ("new", 1500, 30000, 9000, "again"), "along": ("same", 30000, 30000, 9000, "along"), "dies": ("dies", 9000, 9000, 9000), "none": ("talk", 9000, 9000, 9000, "", self.work / "nobody")}

        def run(name):
            mark, one = self.start(name, *cases[name])
            out, _ = one.communicate(timeout=50)
            pids = [int(line) for line in mark.read_text().split()]
            return out.splitlines(), len(pids), [pid for pid in pids if alive(pid)]
        with ThreadPoolExecutor(len(cases)) as pool:
            got = dict(zip(cases, pool.map(run, cases)))
        self.assertEqual({name: left for name, (_, _, left) in got.items() if left}, {}, "a helper is left")
        lines = {name: out for name, (out, _, _) in got.items()}
        self.assertEqual(lines["talk"], ['{"state":"listening"}', '{"state":"fetching"}', '{"final":"","partial":"да \\"it\'s\\", and"}', "no line", DONE])
        self.assertEqual([lines[name][-2:] for name in ("same", "limit", "hush", "again")], [[LAST, SILENCE], [LAST, LIMIT], [LAST, DONE], ["2 " + LAST, "2 " + SILENCE]])
        self.assertEqual([line for line in lines["again"] if not line.startswith("2 ")][-2:], [LAST, DONE], "the first one ends with its last words")
        self.assertEqual((lines["deaf"], lines["along"], got["along"][1]), (['{"state":"listening"}', DONE], [DONE], 0))
        self.assertEqual([lines["dies"], lines["none"]], [['{"error":"helper"}', DONE]] * 2)

    def test_it_ends_with_an_app_that_was_killed(self):
        mark, app = self.start("killed", "same", 60000, 60000, 60000)
        with app:
            app.stdout.readline()
            pid = int(mark.read_text())
            self.addCleanup(lambda: alive(pid) and os.kill(pid, signal.SIGKILL))
            app.kill()
        for _ in range(400):
            if not alive(pid):
                return
            time.sleep(.05)
        self.fail("the helper outlives the app")


class Mac(unittest.TestCase):
    def test_the_app_says_why_it_hears_may_hear_and_carries_the_helper_which_sends_and_writes_nothing(self):
        why = plistlib.loads((TAURI / "Info.plist").read_bytes())
        self.assertEqual(sorted(key for key, words in why.items() if words.strip()), ["NSMicrophoneUsageDescription", "NSSpeechRecognitionUsageDescription"])
        self.assertEqual(plistlib.loads((TAURI / "entitlements.plist").read_bytes()), {"com.apple.security.device.audio-input": True})
        self.assertEqual(json.loads((TAURI / "tauri.conf.json").read_text())["bundle"]["macOS"]["files"], {"MacOS/listen": "listen/listen"})
        swift = (TAURI / "listen/listen.swift").read_text()
        self.assertEqual(re.findall(r"SFSpeech\w*|startDictation|URLSession\w*|NWConnection|https?:|FileManager|forWritingTo|\.write\(to", swift), [])


if __name__ == "__main__":
    unittest.main()
