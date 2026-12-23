"""A turn's commands on the page of a CEO's conversation (order 1158): folded among its notes in the order they happened, each with how the machine saw it end.
app/ui/conversation.js alone in Node, then the page in headless Chromium, on test_talk_page's stand-ins."""
import unittest

import test_calm_column as column
import test_talk_page as talk


@unittest.skipUnless(column.NODE, "node is not installed, and the app's page runs in it")
class Drawn(unittest.TestCase):
    node = talk.Drawn.node

    def test_a_turns_commands_fold_with_its_notes_and_the_last_note_stands_in_its_place_until_it_is_answered(self):
        got = self.node(r"""const run = (id, text, ran, turn = "t") => ({...ceo(id, text, now - 80, turn, true), ran}), q = he("q", "now?", now - 100, "t"), n1 = ceo("n1", "one", now - 90, "t", true), n2 = ceo("n2", "two", now - 70, "t", true);
const a = run("a", "Run <b>&\"x", "badly"), b = run("b", "", "well"), d = run("d", "Watch", "background"), e = run("e", "Wait", "stopped"), done = ceo("z", "It works.", now - 60, "t");
const show = said => all(said).slice(1).map(({key, html}) => `${key}${words(html)}`.replace(/\d\d:\d\d/, "T"));
return [show([q, a]), show([q, n1]), show([q, n1, a]), show([q, n1, a, b, n2]), show([q, n1, a, b, n2, d, e]), show([q, n1, a, b, n2, d, e, done]), show([q, done]), show([q, a, run("w", "Woken", "well", "u")]),
  all([q, a, done])[2].html, /title/.test(all([q, n1, done])[2].html)];""")
        q, a, z = "q|now?|T|", "|Run &lt;b&gt;&amp;&quot;x|badly|", "z|It works.|T|"
        rest = "|Watch|went on in the background|Wait|stopped|"
        self.assertEqual(got[:8], [
            [q, f"notes a|1 command while working, |1 ended badly{a}"], [q, "n1|one|"], [q, "n1|one|", f"notes a|1 command while working, |1 ended badly{a}"],
            [q, f"notes n1|1 note, 2 commands while working, |1 ended badly|one{a}a command without words|well|", "n2|two|"],
            [q, f"notes n1|1 note, 2 commands while working, |1 ended badly|one{a}a command without words|well|", "n2|two|", f"notes d|2 commands while working{rest}"],
            [q, f"notes n1|2 notes, 4 commands while working, |1 ended badly|one{a}a command without words|well|two{rest}", z],
            [q, z], [q, f"notes a|1 command while working, |1 ended badly{a}", "notes w|1 command while working|Woken|well|"]])
        self.assertRegex(got[8], r'^<details class="notes"><summary title="[^"]*CEO wrote before it ran[^"]*machine saw[^"]*">')
        self.assertFalse(got[9], "notes alone need no word on commands")

    def test_a_live_turn_reads_top_to_bottom_as_it_happened_after_every_step(self):
        got = self.node(r"""const step = (id, ran) => ({...ceo(id, `step ${id}.`, now - 60 + Number(id), "t", true), ...(ran && {ran})}), q = he("q", "go", now - 99, "t"), old = [he("p", "before", now - 300, "s"), {...ceo("w", "step w.", now - 290, "s", true), ran: "well"}, ceo("x", "Yes.", now - 280, "s")];
const turn = [step("10", "well"), step("11"), step("12", "badly"), step("13", "well"), step("14"), step("15"), step("16", "stopped"), step("17"), step("18", "background")];
return turn.map((_, n) => { const page = all([...old, q, ...turn.slice(0, n + 1)]); return [page.map(one => one.html).join("").match(/step \d+/g).map(one => Number(one.slice(5))), page.filter(one => /^\d+$/.test(one.key)).map(one => one.key), new Set(page.map(one => one.key)).size === page.length]; });""")
        self.assertEqual(got, [[list(range(10, 11 + n)), stands, True] for n, stands in enumerate([[], ["11"], ["11"], ["11"], ["14"], ["15"], ["15"], ["17"], ["17"]])])


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install chromium-headless-shell)")
class Page(unittest.TestCase):
    drive = talk.Page.drive

    def test_a_fold_he_opened_stays_open_while_the_turn_goes_on_and_its_line_is_whole_beside_the_dashboard(self):
        got = self.drive("""const ran = (text, how, more = {ran: how}) => js(`void talks.alpha.push({id: "c" + talks.alpha.length, turn: "work", who: "ceo", note: true, at: Date.now() / 1000, text: ${JSON.stringify(text)}, ...${JSON.stringify(more)}})`);
const fold = () => js('(() => { const one = document.querySelector("#side .newest .notes"), end = one.querySelector("summary").getBoundingClientRect().right; return [one.open, one.querySelector("summary").innerText.trim(), one.querySelectorAll(".ran").length, end <= document.querySelector("#side .flow").getBoundingClientRect().right]; })()');
await js('he("alpha", "Fix it."), void (talks.alpha.at(-1).turn = "work")'); await ran("Run the tests", "badly"); await row("alpha"); await meet(); await holds("1 command while"); seen.first = await fold(); await js('document.querySelector("#side .newest .notes summary").click()');
await ran("Run them again", "well"); await holds("2 commands"); seen.more = await fold(); await ran("Read the page", "badly"); await ran("The key was old.", "", {}); await holds("The key was old."); seen.note = await fold();
await ran("Look once more", "well"); await js('says("alpha", "Fixed.", undefined, "work")'); await holds("Fixed."); await press("#side .size"); seen.beside = await fold();""")
        self.assertEqual(got, dict(first=[False, "1 command while working, 1 ended badly", 1, True], more=[True, "2 commands while working, 1 ended badly", 2, True],
                                   note=[True, "3 commands while working, 2 ended badly", 3, True], beside=[True, "1 note, 4 commands while working, 2 ended badly", 4, True]))

    def test_the_folds_a_standing_note_parts_keep_what_he_opened_when_they_part_and_become_one_again(self):
        got = self.drive("""const put = (text, more) => js(`void talks.alpha.push({id: "c" + talks.alpha.length, turn: "work", who: "ceo", note: true, at: Date.now() / 1000, text: ${JSON.stringify(text)}, ...${JSON.stringify(more)}})`), ran = {ran: "well"};
const folds = () => js('[...document.querySelectorAll("#side .newest > *")].filter(one => one.matches(".notes, .aside")).map(one => one.matches(".aside") ? one.innerText.trim() : [one.open, one.querySelectorAll(".ran").length])'), fold = n => js(`document.querySelectorAll("#side .newest .notes summary")[${n}].click()`);
await js('he("alpha", "Fix it."), void (talks.alpha.at(-1).turn = "work")'); await put("Look", ran); await put("Now the key.", {}); await put("Turn it", ran); await row("alpha"); await meet(); await until('document.querySelectorAll("#side .newest .notes").length === 2');
seen.shut = await folds(); await fold(1); seen.second = await folds(); await put("Now the door.", {}); await holds("Now the door."); seen.one = await folds();
await put("Push it", ran); await until('document.querySelectorAll("#side .newest .notes").length === 2'); seen.parted = await folds(); await fold(0); await fold(1); seen.closed = await folds();
await put("Push again", ran); await until('document.querySelectorAll("#side .newest .notes")[1].querySelectorAll(".ran").length === 2'); seen.stay = await folds(); await js('says("alpha", "Fixed.", undefined, "work")'); await holds("Fixed."); seen.told = await folds();""")
        self.assertEqual(got, dict(shut=[[False, 1], "Now the key.", [False, 1]], second=[[False, 1], "Now the key.", [True, 1]], one=[[True, 2], "Now the door."],
                                   parted=[[True, 2], "Now the door.", [True, 1]], closed=[[False, 2], "Now the door.", [False, 1]],
                                   stay=[[False, 2], "Now the door.", [False, 2]], told=[[False, 4]]))
