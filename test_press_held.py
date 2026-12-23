"""What the sheet of a prepared piece (order 1178) keeps while the board, the host and his key change under it: his half-written line and
his keyboard, the truth of the line under the agent, the text of a sheet opened again, a file to open, and Tab. Driven as in
test_press_sheet.py, whose page, stand-in and helpers it borrows."""
import unittest

import test_calm_column as column
import test_press_sheet as sheet

HELP = r"""const under = key => js(`document.querySelector('${line(key)}').textContent`), its = q => js(`document.activeElement === document.querySelector('#sheet ${q}')`), is = () => js('document.querySelector("#sheet .is").textContent');
const typing = async words => { await press("#sheet input"); await write(words); await js('(window.field = document.querySelector("#sheet input"), field.setSelectionRange(3, 3), 0)'); };
const kept = async (words, when) => { await wait(200); ok(await js(`field.isConnected && field.value === ${JSON.stringify(words)} && field.selectionStart === 3 && document.activeElement === field`), `${when} took his line, his caret or his keyboard`); };
const quick = async (done, what) => { const from = Date.now(); await done; ok(Date.now() - from < 5000, `${what} came only after ${Date.now() - from} ms`); };
"""


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install "
                                                    "chromium-headless-shell), and the page is driven in it")
class Held(unittest.TestCase):
    def drive(self, steps):
        sheet.Page.drive(self, HELP + steps)

    def test_his_line_outlives_the_version_it_was_typed_on_and_goes_with_him_to_the_newer_one(self):
        self.drive("""await open("a"); await typing("shorter please"); await js("(newer(), 0)"); await says("A newer version is there"); await kept("shorter please", "a newer version");
for (const q of [".yes", ".no", ".back"]) ok(!await has(q), `${q} of the version that is gone is offered`); await enter(); await answers(); await write("!");
ok(await js('field.value === "sho!rter please"'), "he cannot type on"); await escape(); await open("d"); await until('!!document.querySelector("#sheet .yes")'); ok(await js('document.querySelector("#sheet input").value === "sho!rter please"'), "his words did not come along");
ok(!await can(".yes") && await can(".back"), "yes stands beside his line"); await press("#sheet .back"); await answers(["d", "back", "sho!rter please"]);""")

    def test_no_other_word_of_the_board_takes_his_line_and_enter_answers_nothing_else(self):
        self.drive("""await open("a"); await typing("shorter"); for (const [state, words] of [["under way", "Under way"], ["not known", "Not known whether it was done"], ["failed", "Failed"]]) {
  await set("a", {state}); await says(words); await kept("shorter", state); ok(!await has(".yes") && !await has(".back"), `${state}: it can be answered`); await enter(); await answers(); }
await escape(); await open("b"); await press("#sheet input"); await set("b", {state: "not known"}); await says("Not known"); await wait(200); ok(await its("input"), "a read took his keyboard off the empty field");
await escape(); await open("c"); await focus("#sheet .no"); await set("c", {state: "not known"}); await until('!document.querySelector("#sheet .yes")'); ok(await its(".no"), "a read took his keyboard off No"); await answers();""")

    def test_a_line_the_kernel_refused_for_a_newer_version_goes_along_too(self):
        self.drive("""await open("a"); await typing("shorter"); await enter(); await says("Sent back"); await js("(newer(), 0)"); await says("A newer version is there");
await js('(settle("no", "ceo: refused: no piece waits under this key: a newer one took its place, or there was none"), 0)'); await escape(); await open("d"); await until('!!document.querySelector("#sheet .yes")');
ok(await js('document.querySelector("#sheet input").value === "shorter"'), "a line the kernel refused is lost"); await answers(["a", "back", "shorter"]);""")

    def test_the_line_under_the_agent_says_what_he_answered_until_the_record_says_more(self):
        self.drive("""await open("a"); await press("#sheet .no"); await wait(200); ok(await under("a") === "Put away: Send to 3 people", `after No the line reads: ${await under("a")}`); ok(!(await is()).startsWith("Under way"), "No is said as a yes at work");
await js('(settle("no", "ceo: refused: the answer is not signed"), 0)'); await says("not signed"); await until(`document.querySelector('${line("a")}').textContent.startsWith("To press: ")`); await escape();
await open("b"); await typing("shorter"); await enter(); await wait(200); ok((await under("b")).startsWith("Sent back, a new version is being made: "), `after a line back it reads: ${await under("b")}`); await escape();
await open("c"); await press("#sheet .see"); await until('document.querySelector("#sheet .yes").disabled === false'); await press("#sheet .yes"); await wait(200); ok((await under("c")).startsWith("Under way: "), `after Yes it reads: ${await under("c")}`);
await js("(dark = true, settle('no', 'reach: exited 255: ssh: connection lost'), 0)"); await says("Not known whether your answer arrived"); ok((await under("c")).startsWith("Not known if your answer arrived: "), `on a silent host it reads: ${await under("c")}`);
await js("(dark = false, 0)"); await set("c", {state: "done", said: "posted"}); await until(`document.querySelector('${line("c")}').textContent.startsWith("Done: ")`);""")

    def test_a_sheet_opened_again_reads_at_once_and_never_says_under_way_where_nobody_knows(self):
        self.drive("""await open("a"); await typing("shorter"); await enter(); await says("Sent back"); await escape(); await wait(3500); await open("a"); await says("Sent back"); await wait(300); ok(await text() === await js("HARD"), "it shows no text"); await escape();
await open("b"); await press("#sheet .yes"); await says("Under way"); await escape(); await wait(3500); await set("b", {state: "done", said: "sent to 41"}); await open("b"); await quick(says("Done: sent to 41"), "what the record says"); await escape();
await open("c"); await press("#sheet .no"); await js("(dark = true, settle('no', 'reach: exited 255: ssh: connection lost'), 0)"); await says("Not known whether your answer arrived"); await escape(); await js("(slow = new Promise(done => { window.go = done; }), 0)");
await open("c"); ok((await is()).includes("Not known whether your answer arrived"), `while it is read again it says: ${await is()}`); await js("(dark = false, go(), 0)"); await quick(until('!!document.querySelector("#sheet .yes")'), "the answers");""")

    def test_without_a_key_he_opens_the_file_and_reads_why_he_cannot(self):
        self.drive("""await js('(locked = "This Mac has no key for your press: the CEO makes it when it installs the app", 0)'); await set("c", {state: "not known"}); await open("c"); await says("no key"); await press("#sheet .see"); await wait(100);
ok(JSON.stringify(await js("calls")) === JSON.stringify([["staff_made", {ceo: "p", name: "c".repeat(64)}]]), "it does not open"); for (const q of [".yes", ".no", ".back", "input"]) ok(!await has(q), `${q} is offered without a key`); await escape(); await set("c", {state: "waiting"});
await js('(() => { const real = __TAURI__.core.invoke; __TAURI__.core.invoke = (name, args) => name === "staff_made" ? Promise.reject("reach: exited 1") : real(name, args); })()');
await open("c"); await press("#sheet .see"); await says("Not opened: exited 1"); await says("no key"); await escape(); await set("a", {text: null, why: "a.md changed after it was prepared"}); await open("a"); await says("a.md changed"); await says("no key"); ok(!await has(".see"), "a changed file is offered");""")

    def test_every_button_the_sheet_ever_offers_is_met_by_tab_and_space_on_yes_answers(self):
        self.drive("""const all = async wanted => { const got = await js('[...document.querySelectorAll("#sheet button")].map(b => [b.className, b.getAttribute("tabindex")])'); ok(JSON.stringify(got) === JSON.stringify(wanted.map(q => [q, "0"])), JSON.stringify(got)); };
await open("c"); await all(["shut", "see", "back", "no", "yes"]); await escape(); await set("c", {state: "not known"}); await open("c"); await all(["shut", "see", "no"]); await escape(); await set("b", {text: null, why: "long.md changed after it was prepared"}); await open("b"); await all(["shut", "back", "no"]); await escape();
await open("a"); for (let n = 0; n < 9 && !await its(".yes"); n++) await key("Tab", 9); ok(await its(".yes"), "Tab never comes to yes"); await space(); await answers(["a", "yes"]);""")

    def test_a_dismissed_members_piece_opens_from_the_lane_and_can_only_be_put_away(self):
        self.drive(r"""const lane = k => `.lanes .pill.press[data-piece="${k.repeat(64)}"]`, inLane = k => js(`!!document.querySelector('${lane(k)}')`);
await until('!!document.querySelector(".pr")'); await rest();
await js('(() => { const real = __TAURI__.core.invoke; window.fed = 0; __TAURI__.core.invoke = async (name, args) => { const got = await real(name, args);'
  + ' if (name === "feed") { fed++; const f = JSON.parse(got), p = JSON.parse(f.files[0].text); p.staff = [{name: "plain", trade: "t", last: null, refused: null, pieces: []}]; f.files[0].text = JSON.stringify(p); return JSON.stringify(f); }'
  + ' if (name === "staff") return JSON.stringify([{name: "plain", trade: "t", last: null, refused: null, pieces: []}]);'
  + ' if (name === "piece") { const one = JSON.parse(got); return JSON.stringify(one.state === "waiting" ? {...one, away: true} : one); } return got; }; dispatchEvent(new Event("focus")); })()');
await until('window.fed > 0'); await rest(); await press('.lanes [data-k="press"] .lk'); await until(`!document.querySelector('${lane("c")}').closest(".ln").hidden`); await rest();
await press(lane("c")); await until('!document.querySelector("#sheet").hidden'); await says("Poster was let go");
ok(await has(".see") && await can(".no") && !await has(".yes") && !await has(".back") && !await has("input"), "dismissed binary offers wrong controls");
await escape(); await rest(); await press(lane("a")); await until('!document.querySelector("#sheet").hidden'); await says("Poster was let go");
ok(await text() === await js("HARD") && await can(".no") && !await has(".yes") && !await has(".back") && !await has("input"), "dismissed piece offers wrong controls");
await press("#sheet .no"); await says("Your no is under way"); ok(!await inLane("a"), "lane still lists it while no is under way");
await js('(settle("no", "ceo: refused: bad sig"), 0)'); await says("bad sig"); await until(`!!document.querySelector('${lane("a")}')`);
await press("#sheet .no"); await set("a", {state: "no"}); await js('(settle("yes", ""), 0)'); await says("Put away");
ok(!await inLane("a"), "lane lists put-away piece"); await answers(["a", "no"], ["a", "no"]);""")

    def test_a_late_read_of_an_older_version_never_takes_his_words_out_of_the_newer_one(self):
        self.drive("""await open("a"); await typing("shorter please"); await escape();
await js('(() => { const real = __TAURI__.core.invoke; window.lands = []; __TAURI__.core.invoke = async (name, args) => { const got = await real(name, args);'
  + ' if (name === "piece" && args.key[0] === "a") await new Promise(go => lands.push(go)); return got; }; })()');
await press(line("a")); await until('lands.length === 1'); await press("#sheet .shut");
await js("(newer(), 0)"); await open("d"); await until('!!document.querySelector("#sheet .yes")');
ok(await js('document.querySelector("#sheet input").value === "shorter please"'), "words did not come to d");
await js("(lands.shift()(), 0)"); await wait(150); await js('(dispatchEvent(new Event("focus")), 0)'); await wait(200);
ok(await js('document.querySelector("#sheet input").value === "shorter please"'), "late read emptied open d");
await escape(); await open("d"); await until('!!document.querySelector("#sheet .yes")');
ok(await js('document.querySelector("#sheet input").value === "shorter please"'), "reopened d lost his words");""")


if __name__ == "__main__":
    unittest.main()
