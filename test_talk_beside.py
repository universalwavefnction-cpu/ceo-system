"""The chat beside the dashboard (order 1155): app/ui/index.html in headless Chromium, driven by real keys and presses. One button sets the conversation beside
the dashboard and gives it the window back; the words he reads, his half-written line and both halves stay whole through it."""
import unittest

import test_calm_column as column
import test_planets as planets
import test_talk_page as talk

STEPS = r"""const size = (width, height) => cdp("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor: 1, mobile: false}), wait = ms => new Promise(done => setTimeout(done, ms));
const turn = async () => { await press("#side .hd .size"); await wait(30); }, shut = () => js('document.querySelector("#side").hidden'), place = () => js('document.querySelector(".place")?.dataset.of ?? null');
// How the two stand: whether he sees and reaches the dashboard, and the air between them.
const stands = () => js(`(() => { const main = document.querySelector("#main"), box = q => document.querySelector(q).getBoundingClientRect(); return [!main.inert && getComputedStyle(main).opacity === "1", Math.round(box("#side").left - box("#main .col").right)]; })()`);
// The talk scrolled until the word's line is the first whole one; keep() then finds, letter by letter, the one that line begins with, and high() how high it stands now.
const box = 'document.querySelector("#side .thread")', high = () => js("window.mark.getBoundingClientRect().top"), end = () => js(`${box}.scrollTop = ${box}.scrollHeight`);
const keep = () => js(`(() => { const edge = ${box}.getBoundingClientRect().top + 18; let best = Infinity; for (const walk = document.createTreeWalker(${box}, 4); walk.nextNode();) { const text = walk.currentNode, all = document.createRange(); all.selectNodeContents(text);
  const b = all.getBoundingClientRect(); if (!b.height || b.bottom < edge || b.top > edge + 200) continue; for (let n = 0; n < text.length; n++) { const one = document.createRange(); one.setStart(text, n); one.setEnd(text, n + 1); const {top, height} = one.getBoundingClientRect();
    if (!height || !text.data[n].trim() || top < edge) continue; if (top < best) [best, window.mark] = [top, one]; break; } } return best; })()`);
const aim = async word => { for (let n = 0; n < 4; n++) { await js(`(() => { for (const walk = document.createTreeWalker(${box}, 4); walk.nextNode();) { const at = walk.currentNode.data.indexOf("${word} "), one = document.createRange(); if (at < 0) continue;
  one.setStart(walk.currentNode, at); one.setEnd(walk.currentNode, at + 3); return void (${box}.scrollTop += one.getBoundingClientRect().top - ${box}.getBoundingClientRect().top - 24); } })()`); await wait(40); } await reads(1); return keep(); };
const moved = async times => { const from = await high(); let most = 0; for (let n = 0; n < times; n++) { await turn(); most = Math.max(most, Math.abs(await high() - from)); } return most <= 12 || most; };
const home = () => js('Math.abs(document.querySelector("#side .newest").getBoundingClientRect().top - document.querySelector("#side .thread").getBoundingClientRect().top) < 3');
const chat = async ceo => { if (await place() !== ceo) await press(`.pr[data-proj="${ceo}"]`); await until(`document.querySelector(".place")?.dataset.of === "${ceo}"`); await press(".place .mate:not([data-mate])"); };
await size(1280, 800); await row("alpha"); await meet(); await holds("Question 30.");
"""
LONG = r"""const long = mark => Array.from({length: 45}, (_, n) => `${mark}${n} is one of the sentences he may be reading when he presses, and it is long enough to break elsewhere.`).join(" ");
await js(`he("alpha", "Tell me all."), says("alpha", ${JSON.stringify(long("Mark"))}), he("alpha", ${JSON.stringify("His own long line. " + long("Mine"))}), says("alpha", ${JSON.stringify(long("Last"))})`); await holds("Last44 "); """


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install chromium-headless-shell)")
class Beside(unittest.TestCase):
    page = talk.Page.drive

    def drive(self, steps):
        return self.page(STEPS + steps)

    def test_the_button_sets_it_beside_the_dashboard_and_gives_it_the_window_back(self):
        got = self.drive("""const says = () => js('document.querySelector("#side .size").ariaLabel'), mates = () => js('document.querySelector("#side .others").checkVisibility()');
seen.over = [(await stands())[0], await says(), await mates(), await home()]; await turn(); seen.beside = [...await stands(), await says(), await mates(), await home()]; await turn(); seen.back = [(await stands())[0], await home()];""")
        self.assertEqual(got, dict(over=[False, "Set beside the dashboard", True, True], beside=[True, 19, "Open over the window", False, True], back=[False, True]))

    def test_the_words_he_reads_and_his_half_written_line_stay_through_every_press(self):
        got = self.drive(LONG + """await press("#side .give textarea"); await write("half a line"); await js(`(window.field = ${line}).setSelectionRange(4, 4)`);
await aim("Mark20"); seen.middle = await moved(8); seen.line = await js(`[${line} === window.field, ${line}.value, ${line}.selectionStart, document.activeElement === ${line}]`);
await js('says("alpha", "Later: the lamp is lit.", undefined, "x")'); await holds("New below"); seen.news = await moved(2);
await turn(); await aim("Mark9"); seen.narrow = await moved(3); await aim("Mine3"); seen.folded = await moved(1); seen.shown = await js('document.querySelectorAll("#side .long").length');
await end(); await reads(1); await keep(); seen.end = await moved(3);""")
        self.assertEqual(got, dict(middle=True, line=[True, "half a line", 4, True], news=True, narrow=True, folded=True, shown=0, end=True))

    def test_his_line_stands_whole_to_six_rows_a_pasted_break_is_a_space_and_an_answer_it_covers_is_told(self):
        got = self.drive(r"""const words = "The lamp by the harbour is lit. ", rows = () => js(`(f => [Math.round(f.scrollHeight / 20), f.clientHeight / 20, f.scrollHeight - f.clientHeight - f.scrollTop < 3, Math.round(document.querySelector("#side .line").getBoundingClientRect().height)])(${line})`), typed = async n => { await clear(); await write(words.repeat(n).trim()); return rows(); };
const later = () => js('(b => b.hidden ? "" : b.innerText)(document.querySelector("#side .newer"))'), foot = () => js('document.querySelector("#side .line").getBoundingClientRect().bottom'); seen.first = [await rows(), await later()];
await turn(); await js(`says("alpha", "Later: " + "the lamp is lit, and the door is shut. ".repeat(60), undefined, "x")`); await holds("Later: "); const at = await foot(), still = async () => { await wait(60); return [await later(), Math.round(await high() - from), await foot() - at]; };
await js(`(b => { const says = [...document.querySelectorAll("#side .says")].at(-1); b.scrollTop += says.getBoundingClientRect().top - b.getBoundingClientRect().bottom + 100; window.mark = document.createRange(); window.mark.selectNodeContents(says); })(${box})`); await wait(60); const from = await high();
seen.sees = await still(); seen.rows = []; for (const n of [1, 3, 12]) seen.rows.push(await typed(n)); seen.covered = await still(); await clear(); seen.back = [await rows(), ...await still()];
await typed(12); await aim("Later:"); seen.turned = await moved(3); await turn(); await clear();
const paste = text => js(`(f => { const data = new DataTransfer(); data.setData("text/plain", ${JSON.stringify(text)}); if (f.dispatchEvent(new ClipboardEvent("paste", {clipboardData: data, bubbles: true, cancelable: true}))) document.execCommand("insertText", false, data.getData("text/plain")); })(${line})`), stays = async () => [await field(), await js(`${line}.selectionStart`)];
await write("See: end"); await js(`${line}.setSelectionRange(5, 5)`); await paste("the lamp\nthe rope\r\n\r\n  the  bell,\tand "); seen.pasted = await stays(); await undo(); seen.undone = await stays(); await js(`document.execCommand("insertText", false, ${JSON.stringify("one\u2028two\n")})`); seen.other = await stays();
await enter({modifiers: 8}); await enter({autoRepeat: true}); seen.kept = [await field(), await told()]; await enter(); await until("window.waits.length > 0"); seen.told = [await told(), await field()];""")
        one = [1, 1, True, 52]
        self.assertEqual(got.pop("rows")[-1][1:], [6, True, 152])
        self.assertEqual(got, dict(first=[one, ""], sees=["", 0, 0], covered=["1 later answer ↓", 0, 0], turned=True, back=[one, "", 0, 0], pasted=["See: the lamp the rope the  bell, and end", 38], undone=["See: end", 5],
                                   other=["See: one two end", 13], kept=["See: one two end", []], told=[[["alpha", None, "See: one two end"]], ""]))

    def test_words_put_in_at_the_end_of_a_full_line_stay_in_sight_whatever_way_they_came(self):
        got = self.drive(r"""const rows = "The lamp by the harbour is lit,\nand the door of the boat shed is shut.\n".repeat(9), low = text => js(`void document.execCommand("insertText", false, ${JSON.stringify(text)})`);
const sight = async () => { await wait(60); return js(`(f => [f.scrollHeight > f.clientHeight, f.scrollHeight - f.clientHeight - f.scrollTop < 3, f.selectionStart === f.value.length, f.value.includes("\\n")])(${line})`); };
await cdp("Browser.grantPermissions", {permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"]}); const paste = async text => { await js(`navigator.clipboard.writeText(${JSON.stringify(text)})`); await key("v", 86, {commands: ["paste"]}); return sight(); };
const ways = async () => { const all = [await paste(rows), await paste(rows)]; await clear(); await write("See: "); all.push(await paste(rows.replaceAll("\n", " "))); await clear(); await low(rows); all.push(await sight()); await clear(); return all; };
seen.over = await ways(); await turn(); seen.beside = await ways();""")
        whole = [[True, True, True, False]] * 4
        self.assertEqual(got, dict(over=whole, beside=whole))

    def test_a_tab_selects_nothing_in_his_line_and_a_press_after_one_puts_his_caret_there(self):
        got = self.drive(r"""const caret = async () => { await wait(60); return js(`(f => [f.selectionStart, f.selectionEnd, document.activeElement === f])(${line})`); }, CTRL = 2, SHIFT = 8, tab = modifiers => key("Tab", 9, {modifiers});
const click = async () => { const [x, y] = await js(`(b => [b.left + 20, b.top + b.height / 2])(${line}.getBoundingClientRect())`); for (const type of ["mousePressed", "mouseReleased"]) await cdp("Input.dispatchMouseEvent", {type, x, y, button: "left", clickCount: 1}); const [from, to, his] = await caret(); return [from === to && to > 0 && to < 9, his]; };
await write("Check the lamp"); await tab(CTRL); seen.held = await click(); await js('document.querySelector("#side .kbd").focus()'); await tab(CTRL); seen.away = await click();
await js(`${line}.setSelectionRange(5, 5)`); await tab(0); await tab(SHIFT); seen.back = await caret(); await tab(SHIFT); await tab(0); seen.into = await caret();""")
        self.assertEqual(got, dict(held=[True, True], away=[True, True], back=[5, 5, True], into=[5, 5, True]))

    def test_he_works_on_the_left_and_nothing_there_closes_the_chat_or_moves_it(self):
        got = self.drive(LONG + """await turn(); const at = await aim("Mark20"), still = async () => { await reads(1); return !await shut() && Math.abs(await high() - at) < 3; };
await chat("alpha"); seen.same = [await still(), await js(`document.activeElement === ${line}`)]; await press('.pr[data-proj="beta"]'); seen.row = [await place(), await still()]; await escape(); seen.escape = [await place(), await still()];
await press("#side .give textarea"); await write("for alpha"); await chat("beta"); await holds("No chat found"); seen.other = [await field(), await stands()]; await write("for beta"); await chat("alpha"); await holds("Mark20 "); seen.alpha = await field(); await chat("beta"); seen.beta = await field();
const ground = async (x, y) => { for (const type of ["mousePressed", "mouseReleased"]) await cdp("Input.dispatchMouseEvent", {type, x, y, button: "left", clickCount: 1}); };
await ground(400, 790); await key("p", 80, {text: "p"}); await press('.pr[data-proj="alpha"]'); await until('!!document.querySelector(".pinask input")'); await write("too thin"); await press("#side .give textarea"); await write("!"); const from = await js("window.reads");
await js('dispatchEvent(new Event("focus"))'); await until(`window.reads > ${from}`); await wait(100); await write("!"); seen.pin = [await field(), await js('document.querySelector(".pinask input").value')];
await press(".pinask input"); await escape(); await escape(); await ground(400, 790); await escape(); seen.ground = [await place(), await shut()]; await ground(1100, 25); await escape(); seen.head = await shut();""")
        self.assertEqual(got, dict(same=[True, True], row=["beta", True], escape=[None, True], other=["", [True, 19]], alpha="for alpha", beta="for beta", pin=["for beta!!", "too thin"], ground=[None, False], head=True))

    def test_the_app_opens_it_the_way_he_left_it_and_without_a_place_to_keep_that_it_still_works(self):
        got = self.drive("""const anew = async () => { await js("void (window.old = true)"); await cdp("Page.reload"); await until('!window.old && document.querySelectorAll(".pr").length > 1'); await chat("alpha"); await holds("Question 30."); return (await stands())[0]; };
await turn(); await escape(); await chat("beta"); seen.next = (await stands())[0]; seen.beside = await anew(); await turn(); seen.over = await anew(); await turn();
await cdp("Page.addScriptToEvaluateOnNewDocument", {source: 'Object.defineProperty(window, "localStorage", {get() { throw new DOMException("none"); }})'}); seen.none = await anew(); await turn(); seen.kept = [(await stands())[0]]; await escape(); await chat("alpha"); seen.kept.push((await stands())[0]);""")
        self.assertEqual(got, dict(next=True, beside=True, over=False, none=False, kept=[True, True]))

    def test_both_halves_fit_from_960_on_he_stays_at_home_and_a_window_too_narrow_for_two_keeps_his_choice(self):
        got = self.drive("""await js(`(() => { const one = JSON.parse(board.files[0].text); one.book.pins = [{id: 1, where: "row/alpha", words: "thin", at: new Date().toISOString(), state: "open"}]; one.book.intents[0].title = "The harbour opens to the public in spring"; board.files[0].text = JSON.stringify(one); dispatchEvent(new Event("focus")); })()`);
await until('!!document.querySelector(".drops .pin")'); await turn(); const drop = () => js(`(() => { const p = document.querySelector(".drops .pin").getBoundingClientRect(), r = document.querySelector('.pr[data-proj="alpha"]').getBoundingClientRect(); return Math.abs(p.left - r.left - r.width / 2) < 2; })()`);
const wrong = () => js(`(() => { const out = [], side = document.querySelector("#side").getBoundingClientRect(), list = document.querySelector(".plist").getBoundingClientRect(), name = el => el.className?.baseVal ?? (el.className || el.tagName);
  for (const el of document.querySelectorAll("#main, .plist, .ln, #side, #side .thread, body")) if (el.scrollWidth > el.clientWidth + 1) out.push(name(el) + " scrolls sideways");
  for (const el of document.querySelectorAll(".plist *, .ln *, #main .give *")) { const b = el.getBoundingClientRect(); if (b.width && !el.closest(".allg > span, svg, .pl") && (b.left < 0 || b.right > side.left)) out.push(name(el) + " is under the chat"); }
  for (const el of document.querySelectorAll("#side button, #side .line")) { const b = el.getBoundingClientRect(); if (b.width && (b.left < side.left || b.right > side.right)) out.push(name(el) + " is out of the chat"); }
  for (const el of document.querySelectorAll(".goal, .team, .goal .gh b, .mate b")) if (el.getBoundingClientRect().width < 60) out.push(name(el) + " has no room");
  return out; })()`);
seen.fits = []; for (const [w, h] of [[1280, 800], [1440, 900], [1100, 760], [960, 560]]) { await size(w, h); await wait(150); seen.fits.push([w, ...await stands(), await home(), await drop(), ...await wrong()]); }
seen.under = await js('document.querySelector(".place .team").getBoundingClientRect().top >= document.querySelector(".place .goal").getBoundingClientRect().bottom'); const button = () => js('document.querySelector("#side .size").checkVisibility()');
await size(700, 800); await wait(150); seen.small = [(await stands())[0], await button(), await home()]; await size(960, 700); await wait(150); seen.again = [...await stands(), await button(), await home()];""")
        self.assertEqual(got, dict(fits=[[w, True, air, True, True] for w, air in ((1280, 19), (1440, 53), (1100, 12), (960, 12))], under=True, small=[False, False, True], again=[True, 12, True, True]))

    def test_a_waiting_ask_names_its_project_whole_beside_the_chat_whatever_its_kind_its_words_and_its_place(self):
        got = self.drive(r"""const names = ["ferry", "personal-soft", "the-long-winter-boat-harbour"], kinds = ["try", "taste", "blocker"], iso = new Date().toISOString(), long = "The new landing page with the three prices is ready for you to try on your own phone, and it waits for your word";
const needs = name => kinds.map(kind => ({id: kind, kind, what: name === "ferry" ? "Look" : long, shows: "https://x.test/a", act: "Sign in to the page of the bank with the new card", at: iso}));
const files = names.map(ceo => ({name: `${ceo}.json`, text: JSON.stringify({ceo, time: iso, last_tick: iso, wave: {}, maps: [], status: {rows: [], agents: []}, book: {checked_at: iso, verdict: "honest", says: null, pins: [], needs: needs(ceo),
  intents: [{intent: "intents/a.md", title: "A", state: "building", built: 1, total: 2, merged: 1, planned: 3, steps: []}]}})}));
await js(`(window.board = {files: ${JSON.stringify(files)}}, dispatchEvent(new Event("focus")), 0)`); await until('!!document.querySelector(".ln .pj")'); await turn();
for (const kind of kinds) await press(`.lanes [data-k="${kind}"] button.lk`); await press('.pr[data-proj="the-long-winter-boat-harbour"]'); await press(".place .allg"); await until('!!document.querySelector(".dasks .pj")');
seen.cut = []; for (const [w, h] of [[1440, 900], [1100, 760], [1090, 760], [1000, 700], [960, 560]]) { await size(w, h); await wait(150); seen.cut.push(...await js(`[...document.querySelectorAll(".ln")].flatMap(ln => { const [name, words] = [".pj", ".lt"].map(q => ln.querySelector(q)), right = el => el.getBoundingClientRect().right;
  return name.clientWidth && name.scrollWidth <= name.clientWidth && words.clientWidth >= 30 && right(words) <= right(ln.querySelector(".lw")) + 1 ? [] : [[${w}, ln.dataset.k, name.textContent, name.clientWidth, name.scrollWidth, words.clientWidth]]; })`)); }
seen.asks = await js('[".lanes", ".dasks"].map(q => document.querySelectorAll(`${q} .ln .pj`).length)');""")
        self.assertEqual(got, dict(cut=[], asks=[9, 3]))

    def test_only_a_drawing_that_is_cut_has_the_button_that_shows_it_whole_and_escape_closes_it_alone(self):
        got = self.drive(r"""await js('says("alpha", "Look.\\n\\n```\\n" + "wide ".repeat(18) + "END\\n```\\n\\n```\\na -> b\\n```")'); await holds("END"); const more = () => js('[...document.querySelectorAll("#side .wider")].map(one => one.checkVisibility())');
seen.over = await more(); await turn(); seen.beside = await more(); const sheet = () => js('!!document.querySelector("dialog[open]")'), show = async () => { await press("#side .wide .wider"); await wait(50); };
await js('document.querySelector("#side .wide").scrollIntoView({block: "center"})'); await show(); seen.whole = await js('(b => b.left > 0 && b.right < innerWidth && b.width > 600)(document.querySelector("dialog pre").getBoundingClientRect()) && document.querySelector("dialog").scrollWidth <= document.querySelector("dialog").clientWidth');
await escape(); await wait(50); seen.escape = [await sheet(), await shut()]; await show(); await press("dialog pre"); await wait(50); seen.press = [await sheet(), await shut()]; await js('document.querySelector("#side .thread").focus()'); await escape(); seen.shut = await shut();""")
        self.assertEqual(got, dict(over=[False, False], beside=[True, False], whole=True, escape=[False, False], press=[False, False], shut=True))


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install chromium-headless-shell)")
class Planets(unittest.TestCase):
    drive, FILES = planets.Painted.drive, planets.Painted.FILES

    def test_the_planets_of_a_covered_dashboard_rest_and_go_on_once_he_sees_it(self):
        got = self.drive("""await tap(row("north")); await until("window.painted > 0"); const ceo = ".place .mate:not([data-mate])"; await tap(ceo); await wait(300); seen.under = await calls(600);
await js('crew("north", "watch", "zebra")'); await read(); await until('document.querySelectorAll(".mate").length === 3'); await wait(100); seen.read = [await js("window.painted"), await js('document.querySelectorAll("#main .orb:empty").length')];
await press("#side .size"); await wait(100); seen.empty = await js('document.querySelectorAll("#main .orb:empty").length');""")
        self.assertEqual(got, dict(under=0, read=[0, 1], empty=0))
        got = self.drive("""await tap(row("north")); await tap(".place .mate:not([data-mate])"); await wait(200); await press("#side .size"); await wait(100); seen.beside = await calls(600) > 0;
await press("#side .size"); await wait(200); seen.over = await calls(400); await escape(); await wait(100); seen.left = await calls(600) > 0;""")
        self.assertEqual(got, dict(beside=True, over=0, left=True))


if __name__ == "__main__":
    unittest.main()
