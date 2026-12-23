"""The conversation with a project's CEO as one page over the dashboard (order 1038): app/ui/conversation.js alone in Node, then app/ui/index.html
in headless Chromium, driven by real keys and clicks. Only what the page asks of Tauri is stood in for."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import test_calm_column as column
from test_agent_recipient import DRIVER

UI = Path(__file__).resolve().parent / "app" / "ui"
NODE = """
const c = await import(%s), {thread} = await import(%s), now = 1800017100;
const he = (id, text, at, turn = id) => ({key: id, id, turn, chat: "c", who: "he", at, parts: [{say: text}]});
const ceo = (id, text, at, turn, note) => ({key: id, id, turn, chat: "c", who: "ceo", at, text, ...(note && {note})});
const tell = ({mine = [], ...more}) => ({queue: [], busy: false, file: null, failed: null, ...more, mine: mine.map((one, n) => ({key: `m${n}`, ...one}))});
const file = (lines, more) => thread(JSON.stringify({awake: false, lines: lines.map(([who, text, at, id, stands]) => ({who, text, at: at && new Date(at * 1000).toISOString(), id, stands})), ...more}));
const words = html => html.replace(/<[^>]+>/g, "|").replace(/\\|+/g, "|"), all = (said, th = {}) => c.pieces(said, tell(th), now);
const out = await (async () => { %s })();
process.stdout.write(JSON.stringify(out));"""


@unittest.skipUnless(column.NODE, "node is not installed, and the app's page runs in it")
class Drawn(unittest.TestCase):
    def node(self, script):
        told = NODE % (json.dumps((UI / "conversation.js").as_uri()), json.dumps((UI / "tell.js").as_uri()), script)
        done = subprocess.run([column.NODE, "--input-type=module", "-"], input=told, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_ceos_markdown_is_drawn_and_nothing_else_becomes_markup(self):
        got = self.node(r"""return ["It is **done**. See a_name_so and _this_.\nNext line.", "- one\n  - two `x<y`\n1. three\n   goes on", "| a | b |\n| --- | --- |\n| 1 | <i>2</i> |",
  "```\n<b> --> |\n```\nafter", "# Head\n> said\n---", '<img src=x onerror=a()> **<script>x</script>**',
  "**Now · Writing hour**\nDay 4 of 54: go.\n\nIt works, all of it."].map(c.drawn);""")
        self.assertEqual(got, [
            '<p><span class="lead">It is <b>done</b>.</span> <span>See a_name_so and <i>this</i>.<br>Next line.</span></p>',
            '<ul><li><i>•</i><span><span class="lead">one</span></span></li><li class="in1"><i>•</i><span>two <code>x&lt;y</code></span></li>'
            '<li><i>3.</i><span>three<br>goes on</span></li></ul>'.replace("3.", "1."),
            '<div class="grid"><table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>&lt;i&gt;2&lt;/i&gt;</td></tr></table></div>',
            '<div class="scene"><pre tabindex="0">&lt;b&gt; --&gt; |</pre><button type="button" class="wider" tabindex="0">Show whole</button></div><p><span class="lead">after</span></p>',
            '<p><b>Head</b></p><blockquote>said</blockquote><hr>',
            '<p><span class="lead">&lt;img src=x onerror=a()&gt; <b>&lt;script&gt;x&lt;/script&gt;</b></span></p>',
            '<p class="pre"><span><b>Now · Writing hour</b></span> <span>Day 4 of 54: go.</span></p><p><span class="lead">It works, all of it.</span></p>'])

    def test_only_an_http_address_is_a_link_and_it_leads_nowhere_by_itself(self):
        got = self.node(r"""return ['[plan](https://a.test/x_(y)?a=1&b="2")', "at https://a.test/p.", "[t](javascript:a) data:text/html,x file:///etc", "<a href='https://a.test'>"].map(c.drawn);""")
        self.assertIn('data-url="https://a.test/x_(y)?a=1&amp;b=&quot;2&quot;"', got[0])
        self.assertIn('title="https://a.test/p">a.test/p</a>.', got[1])
        self.assertNotIn("<a", got[2])
        self.assertIn("&lt;a href=&#39;", got[3])
        self.assertNotIn(" href=", "".join(got[:3]))

    def test_names_and_texts_sent_from_here_are_escaped_and_a_malformed_thread_is_none(self):
        got = self.node("""const evil = '<b>&"x</b>', bad = ['nope', '[]', 'null', '{"lines": [{"who": "owner"}]}',
  '{"lines": [{"who": "", "text": "x"}]}', '{"lines": [null]}', '{}'].map(thread), bare = thread('{"lines": [{"who": "owner", "text": "hi"}]}');
return [bad, !("awake" in bare) && bare.lines.length === 1, all([he(evil, evil, 1), ceo("a", evil, 2, evil)], {file: file([["owner", evil, 3], [evil, evil, 4]], {waiting: evil}), failed: {text: evil, why: evil, at: 5}}).map(one => one.html).join(""), c.page(evil) + c.mates(evil, [{name: evil}])];""")
        self.assertEqual(got[:2], [[None] * 7, True])
        for html in got[2:]:
            self.assertNotIn('<b>&"x', html)
            self.assertGreater(html.count("&lt;b&gt;&amp;&quot;x&lt;/b&gt;"), 3)

    def test_a_line_sent_from_here_is_received_once_the_thread_holds_it_waits_for_a_reason_and_fails_with_one(self):
        got = self.node("""const one = th => all([], th).slice(1).map(({html}) => words(html).replace(/\\d\\d:\\d\\d/, "T"));
const a = {text: "a", at: now - 9}, b = {text: "b", at: now - 5}, said = file([["owner", "a", now - 9], ["ceo", "Yes.", now - 7]]);
return [one({mine: [a], busy: true}), one({mine: [a]}), one({mine: [a, b], queue: ["b"], busy: true}), one({mine: [a], file: said}), one({mine: [a, b], file: said}),
  one({mine: [a], file: file([["owner", "a", now - 9]], {waiting: "the machine is full"})}), one({mine: [a], file: file([["owner", "a", now - 9], ["watch", "Fine.", now - 7]])}),
  one({failed: {text: "a", why: "no ssh", at: now}})];""")
        time, lone = "|T|", "|T · no session log on this Mac|"
        self.assertEqual(got, [["|a" + time], ["|a" + time], ["|a" + time, "|b" + time], ["|a" + time, "|Yes." + lone], ["|a" + time, "|Yes." + lone, "|b" + time],
                               ["|a|waiting: the machine is full|"], ["|a" + time, "|Fine.|watch · T · no session log on this Mac|"], ["|a|Not sent: no ssh|"]])

    def test_a_line_to_a_living_chat_shows_how_it_stands_until_the_conversation_holds_it_and_then_when_it_was_read(self):
        got = self.node("""const line = (text, id, stands, ago = 60) => ["owner", text, now - ago, id, stands], row = (key, text, tell, more) => ({...he(key, text, now - 5), tell, ...more});
const seen = (said, lines, more) => all(said, {file: file(lines, more)}).map(({html}) => words(html).replace(/\\d\\d:\\d\\d/, "T")).filter(one => one.length > 1 && !/^.[A-Z]\\w+ \\d/.test(one));
const waits = line("go", 7, "waiting: his window"), handed = line("go", 7, "handed over");
return [seen([], [waits]), seen([], [handed]), seen([], [waits, line("go", 8, "waiting: his window", 50)]), seen([], [handed, line("and", 9)], {waiting: "the machine is full"}),
  seen([row("r1", "go", 7)], [handed]), seen([row("r1", "go", 7, {at: now - 55})], [handed, line("go", 8, "handed over", 50)]), seen([row("r2", "go", 8)], [handed, line("go", 8, "waiting: his window", 50)]),
  seen([row("r1", "stop", 7)], [handed]), seen([row("r1", "check the bl", 7, {cut: true})], [line("check the blue notebook", 7, "handed over")]),
  seen([], [handed, ["ceo", "Done.", now - 40]]), seen([he("r0", "his own", now - 5)], [])];""")
        self.assertEqual(got, [["|go|waiting: his window|"], ["|go|handed over|"], ["|go|waiting: his window|"] * 2, ["|go|handed over|", "|and|waiting: the machine is full|"],
                               ["|go|read T|"], ["|go|read T|", "|go|handed over|"], ["|go|handed over|", "|go|read T|"],
                               ["|go|handed over|", "|stop|read T|"], ["|check the bl|read T|"], ["|go|T|", "|Done.|T · no session log on this Mac|"], ["|his own|T|"]])

    def test_a_line_the_conversation_holds_stands_once_and_an_answer_it_lacks_is_kept(self):
        got = self.node("""const mine = [{text: "the key is sk-123,  go", at: now - 60}], th = {mine, file: file([["owner", mine[0].text, now - 60], ["ceo", "From tell.", now - 40]])};
const line = he("r1", "the key is ••••••, go", now - 58, "t1"), texts = said => all(said, th).map(({html}) => /From tell|From the chat|key is|An older/.exec(html)?.[0]).filter(Boolean);
return [texts([]), texts([line]), texts([line, ceo("n", "note", now - 50, "t1", true)]), texts([line, ceo("r2", "From the chat", now - 30, "t1")]),
  texts([{...line, at: now - 600}, ceo("r0", "An older", now - 590, "t1")])];""")
        self.assertEqual(got, [["key is", "From tell"], ["key is", "From tell"], ["key is", "From tell"], ["key is", "From the chat"], ["key is", "An older", "key is", "From tell"]])

    def test_the_answer_of_his_newest_lines_turn_is_large_later_ones_stand_below_and_notes_fold(self):
        got = self.node("""const kind = one => `${one.newest ? "*" : ""}${/class="([^"]+)"/.exec(one.html)[1]}`, q = he("q", "now?", now - 100, "t2");
const old = [he("o", "then?", now - 9e4, "t1"), ceo("o1", "Old.", now - 89990, "t1")], n1 = ceo("n1", "one", now - 90, "t2", true), n2 = ceo("n2", "two", now - 80, "t2", true);
const answer = ceo("a", "Now.", now - 70, "t2"), late = ceo("l", "Later.", now - 60, "t3"), show = said => all(said).map(kind).join(" ");
return [show([...old, q, n1, n2]), show([...old, q, n1, n2, answer, late]), show([...old, q, late]), show([...old, q, answer, late, he("z", "and?", now - 10, "t4")]),
  show([q, he("q2", "quick", now - 70, "t5"), ceo("b", "Both.", now - 50, "t2")]), show([{...q, chat: "b"}, answer]), all([]),
  words(all([...old, q, n1, n2, answer]).find(one => one.html.startsWith("<details")).html), words(all([{...q, html: undefined, parts: [{paste: "a b c"}, {pictures: 2}, {say: "z".repeat(900)}]}])[1].html).replace(/z+/, "z")];""")
        self.assertEqual(got[:7], [
            "when mine says when *mine *notes *says aside", "when mine says when *mine *notes *says big says", "when mine says when *mine says",
            "when mine says when mine says says *mine", "when *mine *mine *says big", "when *mine *seam *says big", []])
        self.assertEqual(got[7:], ["|2 notes while working|one|two|", "|Pasted text, 3 words|a b c|2 pictures|z|Show all|" + got[8].rsplit("|", 2)[1] + "|"])

    def test_a_mark_with_nothing_after_it_stands_under_the_item_before_it_and_the_list_goes_on(self):
        got = self.node(r"""const items = text => [...c.drawn("Go.\n\n" + text).matchAll(/<li( class="in\d")?><i>(.*?)<\/i><span>(.*?)<\/span><\/li>/g)].map(([, deep, mark, rest]) => `${deep ? ">" : ""}${mark} ${rest}`);
return ["- Plan:\n  1.\n  - Step A\n  - Step B", "* Plan:\r\n\t-\r\n\t*\r\n  2. Step A\r\n- Step B", "1. Plan:\n  *\n  *   Step A\n     goes on\n2.\n3. Step B", "- \n  text\n- \n- Step B"].map(items);""")
        self.assertEqual(got, [["• Plan:<br>1.", ">• Step A", ">• Step B"], ["• Plan:<br>-<br>*", ">2. Step A", "• Step B"],
                               ["1. Plan:<br>*", ">• Step A<br>goes on<br>2.", "3. Step B"], ["• text", "• ", "• Step B"]])

    def test_an_answer_without_a_time_stands_right_under_its_question_and_shows_none(self):
        got = self.node("""const at = [now - 60, now - 30], mine = [{text: "one", at: at[0]}, {text: "two", at: at[1]}], seen = (said, lines) => all(said, {mine, file: file(lines)}).map(({html}) => words(html).replace(/\\d\\d:\\d\\d/, "T"));
const untold = [["owner", "one", at[0]], ["ceo", "First.", null], ["owner", "two", at[1]]], next = {...he("r2", "two", at[1] + 2, "t2"), chat: "d"}, late = he("r1", "one", at[0] + 4, "t1");
return [seen([], untold), seen([late, next], untold), seen([], [untold[0], ["watch", "First.", null], ["ceo", "More.", null], untold[2]]), seen([], [untold[0], ["ceo", "First.", now - 900], untold[2]])].map(all => all.slice(1));""")
        log = "no session log on this Mac|"
        self.assertEqual(got, [["|one|T|", f"|First.|{log}", "|two|received|"], ["|one|T|", "|First.|", "|A fresh chat begins, T|", "|two|T|"],
                               ["|one|T|", f"|First.|watch · {log}", f"|More.|{log}", "|two|received|"], ["|one|T|", f"|First.|T · {log}", "|two|received|"]])

    def test_a_line_that_failed_yet_came_through_hides_no_other_and_stands_once(self):
        got = self.node("""const at = [now - 60, now - 40, now - 5], line = (text, n) => ({text, at: at[n]}), real = ["A", "B", "C"].map((text, n) => he(`r${n}`, text, at[n] + 1)), told = (...texts) => file(texts.map((text, n) => ["owner", text, at[n]]));
const seen = (said, th) => all(said, th).slice(1).map(({key, html}) => [key, words(html).split("|")[1]].join(" "));
return [seen([], {busy: true, mine: [line("A", 0), line("C", 2)], file: told("A", "B")}), seen(real, {mine: [line("A", 0), line("C", 2)], file: told("A", "B", "C")}),
  seen([...real.slice(0, 2), he("r2", "B", at[2])], {mine: [line("A", 0), line("B", 2)], file: told("A", "B", "B")})];""")
        self.assertEqual(got, [["m0 A", "told 1 B", "m1 C"], ["m0 A", "told 1 B", "m1 C"], ["m0 A", "told 1 B", "m1 B"]])

    def test_a_message_that_cannot_be_drawn_is_its_plain_text_in_its_place_with_its_lines_and_its_hour(self):
        got = self.node("""const was = String.prototype.matchAll; String.prototype.matchAll = function (...a) { if (this.includes("Broken")) throw new Error("no"); return was.apply(this, a); };
const bad = "Broken <b>&\\n  **on**", parts = [{say: bad}, {paste: bad}, {say: bad + "z".repeat(900)}, {say: "whole"}], said = [he("a", "before", now - 90), {...he("b", "", now - 80), parts}, ceo("n", bad, now - 75, "b", true), ceo("c", bad, now - 70, "b"), ceo("d", "**after**", now - 60, "b")];
return all(said, {mine: [{text: "x", at: now - 9}], file: file([["owner", "x", now - 9], ["ceo", bad, now - 8]]), failed: {text: bad, why: "no", at: now}}).slice(1).map(({html}) => html.replace(/\\d\\d:\\d\\d/, "T").replace(/z+/, "z"));""")
        plain, says = "<p>Broken &lt;b&gt;&amp;<br>  **on**</p>", '<div class="says">%s<time>T</time></div>'
        self.assertEqual(got, ['<div class="mine"><div class="me"><div>before</div></div><time>T</time></div>',
            f'<div class="mine"><div class="me"><div>{plain}</div><details><summary>Pasted text, 3 words</summary><div>{plain}</div></details>'
            f'<div class="long">{plain[:-4]}z</p></div><button type="button" class="all" tabindex="0">Show all</button><div>whole</div></div><time>T</time></div>',
            f'<details class="notes"><summary>1 note while working</summary><div class="says aside">{plain}</div></details>', says % plain, says % '<p><span class="lead"><b>after</b></span></p>',
            '<div class="mine"><div class="me"><div>x</div></div><time>T</time></div>', (says % plain).replace("T<", "T · no session log on this Mac<"),
            f'<div class="mine"><div class="me"><div>{plain}</div></div><div class="terr">Not sent: no</div></div>'])

    def test_a_line_is_known_in_the_conversation_by_its_words_at_any_length_and_with_any_number_of_masks(self):
        got = self.node("""const M = "••••••", held = (text, said) => all([he("r", said, now)], {mine: [{text, at: now}]}).length === 2, long = "word ".repeat(10000);
return [[["a.b (c)", " a.b  (c)"], ["go k1 to k2 now", `go ${M} to ${M} now`], ["k1k2", M + M], ["abab", `a${M}b`], [long, long], [`${long}k1 ${long}`, `${long}${M} ${long}`]].map(one => held(...one)),
  [["a.b", "axb"], ["go", "go on"], ["go on", "go"], ["go now", `go ${M}now`], ["ab", `a${M}b`], ["to k1 go", `go ${M} to`], ["one two", `${M}two${M}`], ["k", M + M], [long, `${long}!`],
    ["k".repeat(60) + "!", `k${M}`.repeat(12) + "?"], ["k".repeat(20000) + "!", `k${M}`.repeat(5000) + "?"]].map(one => held(...one))];""")
        self.assertEqual(got, [[True] * 6, [False] * 11])

    def test_the_head_says_what_the_ceo_does_in_one_true_line(self):
        got = self.node("""const at = c.doing({is: "free", since: now}, now).slice(-5);
return [{is: "working", since: now}, {is: "working", since: now, for: "Run tests"},
  {is: "waiting", why: "question", since: now, for: "Ship now?"}, {is: "waiting", why: "plan", since: now},
  {is: "waiting", why: "permission", since: now, for: "Push tag"}, {is: "stuck", since: now - 7200, moved: now - 7200, for: "Run migration"},
  {is: "agents", since: now, n: 1, for: "scout"}, {is: "agents", since: now, n: 3, for: "a, b, c"},
  {is: "tasks", since: now, n: 1, for: "The render"}, {is: "tasks", since: now, n: 2, for: "The render"},
  {is: "tasks", since: now, n: 1}, {is: "error", since: now}, {is: "free", since: now}, {is: "closed", since: now},
  {is: "none"}, {is: "unreadable"}, {is: "stale", since: now}, {is: "else", since: now}].map(st => c.doing(st, now).replace(at, "T"));""")
        self.assertEqual(got, ["Working since T", "Working since T: Run tests", "Waiting for you since T: Ship now?",
                               "Waiting for your approval on the plan since T", "Waiting for your permission since T: Push tag",
                               "Stuck — nothing moved for 2 h: Run migration", "Waiting for agent scout since T · you can write",
                               "Waiting for 3 agents (a, b, c) since T · you can write", "Waiting on a background job since T: The render · you can write",
                               "Waiting on 2 background jobs since T: The render · you can write", "Waiting on a background job since T · you can write",
                               "Stopped by an error, T", "Free since T", "Not open now. Last word T", "No chat found on this Mac",
                               "The chat cannot be read right now", "Out of date — last read T", ""])


# `talks`: each CEO's conversation; four exchanges a page. `tell` is answered when the test says so, all else at once. The page's 2 s pass as 0.3 s.
STAND_IN = r"""const every = window.setInterval; window.setInterval = (fn, ms) => every(fn, ms === 2000 ? 300 : ms);
window.calls = []; window.waits = []; window.asks = 0; window.answers = {}; window.broken = false; window.down = false; window.reads = 0; window.talks = {}; window.age = 0;
const now = Date.now() / 1000, at = new Date().toISOString(); let made = 0;
window.file = (ceo, merged, planned) => ({name: ceo + ".json", text: JSON.stringify({ceo, time: at, last_tick: at, status: {rows: [], agents: []}, wave: {},
  staff: [{name: "watch", trade: "checker", last: null, refused: null}], book: {percent: 50, needs: [], says: null,
  intents: [{intent: "intents/a.md", title: "A", state: merged === planned ? "built" : "building", built: 1, total: 2, merged, planned}]}})});
window.board = {files: [file("alpha", 1, 3), file("beta", 2, 3)]};
window.he = (ceo, text, at = Date.now() / 1000) => (talks[ceo] ??= []).push({id: `r${++made}`, turn: `t${made}`, who: "he", at, parts: [{say: text}]});
window.says = (ceo, text, at = Date.now() / 1000, turn = `t${made}`) => talks[ceo].push({id: `r${++made}`, turn, who: "ceo", at, text});
for (let n = 1; n <= 30; n++) { he("alpha", `Question ${n}.`, now - 9000 + n * 100); says("alpha", `Answer ${n}. It was measured twice, and it held.\n\n- a [plan](https://a.test/${n})\n- more`, now - 8990 + n * 100); }
const talk = ({project, before, after}) => {
  window.asks++;
  const all = talks[project], base = {project, found: !!all, now: Date.now() / 1000 - age, shared: null, state: {is: "working", since: now, n: 0, for: ""}, end: `end-${all?.length}`};
  if (broken) throw new Error("reach: it cannot be read");
  if (after) return {...base, new: all.slice(+after.slice(4))};
  const to = before ? +before.slice(4) : all?.length, from = Math.max(0, to - 8);
  return all ? {...base, parts: [{chat: "c", live: true, from, items: all.slice(from, to)}], older: from ? `old-${from}` : null} : base;
};
window.__TAURI__ = {core: {invoke: async (name, args) => {
  if (name === "feed") { reads++; if (down) throw new Error("the board is busy"); return JSON.stringify(board); }
  if (name === "tell_thread") return JSON.stringify({id: 7, to: null, awake: false, lines: [], ...answers[args.ceo]});
  if (name === "talk") return JSON.stringify(talk(args));
  calls.push([name, args.ceo ?? args.url, args.thread ?? args.name ?? null, args.line ?? null]);
  if (name === "tell") return new Promise((yes, no) => waits.push({yes, no}));
}}};"""
STEPS = r"""const S = "#side", seen = {}, line = `document.querySelector("${S} .give textarea")`, open = () => js(`!document.querySelector("${S}").hidden`);
const text = () => js(`document.querySelector("${S}").innerText`), holds = words => until(`document.querySelector("${S}").innerText.includes(${JSON.stringify(words)})`);
const top = words => js(`Math.round([...document.querySelectorAll("${S} .flow :is(.me, .says)")].find(one => one.innerText.includes(${JSON.stringify(words)})).getBoundingClientRect().top)`);
const answer = async (said, how = "yes") => { await until("window.waits.length > 0"); await js(`void window.waits.shift().${how}(${JSON.stringify(said)})`); };
const row = async ceo => { await js(`document.querySelector('.pr[data-proj="${ceo}"]').click()`); }, hear = (ceo, ...lines) => js(`void (answers.${ceo} = {lines: ${JSON.stringify(lines)}.map(([who, text]) => ({who, text, at: new Date().toISOString()}))})`);
const meet = async () => { await until('!!document.querySelector(".place [data-mate]")'); await js('document.querySelector(".place .mate:not([data-mate])").click()'); };
const aimed = () => js('document.querySelector("#main .give input").focus()'), send = async words => { await write(words); await enter(); }, told = () => js('window.calls.filter(([name]) => name === "tell").map(one => one.slice(1))'), field = () => js(`${line}.value`);
const reads = async n => { const from = await js("window.asks"); await until(`window.asks >= ${from + n}`); await new Promise(done => setTimeout(done, 100)); };
await cdp("Emulation.setEmulatedMedia", {features: [{name: "prefers-reduced-motion", value: "reduce"}]}); await until('document.querySelectorAll(".pr").length > 1');
"""


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install chromium-headless-shell)")
class Page(unittest.TestCase):
    def drive(self, steps):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            args = ["--no-sandbox", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={profile}",
                    "--allow-file-access-from-files", "--window-size=1280,800", "--remote-debugging-pipe", "about:blank"]
            told = {"chrome": column.CHROME, "args": args, "page": (UI / "index.html").as_uri(), "standIn": STAND_IN}
            done = subprocess.run([column.NODE, "--input-type=module", "-", json.dumps(told)], input=DRIVER.replace("__STEPS__", STEPS + steps + "\nreturn seen;"),
                                  capture_output=True, text=True, timeout=300, env=column.CHROME_ENV)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        return json.loads(done.stdout)

    def test_a_press_opens_it_at_his_newest_line_older_pages_and_news_leave_what_he_reads_where_it_is(self):
        got = self.drive("""await row("alpha"); await meet(); await holds("Question 30."); seen.home = [await top("Question 30.") < 220, await js(`document.activeElement === ${line}`)];
seen.planets = await js('[...document.querySelectorAll("#side .hd .orb")].map(orb => !!orb.querySelector("canvas"))');
await js('says("alpha", "Later: the lamp is lit.", undefined, "x")'); await holds("1 later answer"); seen.stays = await top("Question 30.") < 220;
await press("#side .newer"); await until('document.querySelector("#side .newer").hidden'); await js('document.querySelector("#side .thread").scrollTop -= 700'); await reads(1); const mark = await js('[...document.querySelectorAll("#side .me")].find(one => one.getBoundingClientRect().top > 100).innerText'), at = await top(mark);
await js('says("alpha", "The rope is here.", undefined, "y")'); await holds("New below"); seen.news = await top(mark) - at;
const [first, was] = await js('(() => { document.querySelector("#side .thread").scrollTop = 1; const one = document.querySelector("#side .me"); return [one.innerText, one.getBoundingClientRect().top]; })()'); await until(`document.querySelector("#side .me").innerText !== ${JSON.stringify(first)}`);
seen.older = Math.abs(await top(first) - was) < 3; await press("#side .newer"); seen.back = await top("Question 30.") < 220;
await js('void (window.broken = true)'); await holds("cannot be read right now"); seen.kept = (await text()).includes("Question 30."); await js('void (window.broken = false)'); await holds("Working since");
await js('void (window.age = 180)'); await holds("Out of date"); seen.stale = !(await text()).includes("Working since"); await js('void (window.age = 0)'); await holds("Working since");
await js('document.querySelector("#side .says a").click()'); seen.link = [(await calls()).filter(([name]) => name === "open_link").length, await open()];
await js('he("alpha", "And the bell?")'); await holds("And the bell?"); await reads(1); seen.his = await top("And the bell?") < 220;
await js('document.querySelector("#side .thread").scrollTop -= 700'); await reads(1); const place = await js('[...document.querySelectorAll("#side .me")].find(one => one.getBoundingClientRect().top > 100).innerText'), stood = await top(place);
await js('he("alpha", "From the terminal.")'); await holds("New below"); seen.elsewhere = await top(place) - stood; await press("#side .newer"); seen.led = await top("From the terminal.") < 220;
await escape(); seen.shut = [await open(), await js('document.activeElement.innerText.includes("CEO")'), await js('!!document.querySelector(".place")')]; const quiet = await js("window.asks"); await new Promise(done => setTimeout(done, 900)); seen.quiet = await js("window.asks") - quiet;""")
        self.assertEqual(got, dict(home=[True, True], planets=[True, True], stays=True, news=0, older=True, back=True, kept=True, stale=True, link=[1, True], his=True, elsewhere=0, led=True, shut=[False, True, True], quiet=0))

    def test_a_board_read_that_reorders_the_column_keeps_the_line_on_its_ceo_until_he_opens_another_row(self):
        got = self.drive("""seen.chip = [await chip()]; await aimed(); await send("Is it ready?"); await holds("Is it ready?"); await answer("9\\n");
await js('void (window.board = {files: [file("beta", 2, 3), file("alpha", 3, 3), file("gamma", 0, 4)]}, dispatchEvent(new Event("focus")))'); await until('document.querySelectorAll(".pr").length === 3');
await send("And its captions?"); await answer("9\\n"); await escape(); seen.chip.push(await chip(), await js('document.querySelector(".pr").dataset.proj'));
await row("gamma"); seen.chip.push(await chip()); await aimed(); await send("Hello"); await holds("No chat found"); await escape(); await row("gamma"); seen.chip.push(await chip()); seen.told = await told();""")
        self.assertEqual(got, dict(chip=["to alpha's CEO", "to alpha's CEO", "beta", "to gamma's CEO", "to beta's CEO"], told=[["alpha", None, "Is it ready?"], ["alpha", "9", "And its captions?"], ["gamma", None, "Hello"]]))

    def test_lines_left_on_their_way_are_sent_or_given_back_with_every_line_behind_them_when_he_returns(self):
        got = self.drive("""await row("beta"); await aimed(); await send("first"); await holds("first"); await send("second"); await send("third"); await write("half a line"); await escape();
await answer("4\\n"); await answer("exited 1: ssh: Connection timed out", "no"); await said("Connection timed out"); seen.main = [await value(), await chip()];
await meet(); await holds("Connection timed out"); seen.half = await field(); await clear(); await until(`${line}.value !== ""`); seen.field = await field(); await enter(); await until("window.waits.length > 0"); seen.told = await told();
await answer("5\\n"); await escape(); seen.gone = (await js('document.querySelector("#main").innerText')).includes("timed out");""")
        self.assertEqual(got, dict(main=["", "to beta's CEO"], half="half a line", field="second third", gone=False,
                                   told=[["beta", None, "first"], ["beta", "4", "second"], ["beta", "4", "second third"]]))

    def test_a_complete_thread_he_leaves_is_closed_and_one_with_a_line_unanswered_is_kept(self):
        got = self.drive("""await row("beta"); await aimed(); await hear("beta", ["owner", "one"], ["ceo", "Noted."]); await send("one"); await answer("4\\n"); await holds("Noted."); await escape();
await meet(); await holds("No chat found"); seen.closed = !(await text()).includes("Noted."); await hear("beta", ["owner", "two"], ["owner", "three"], ["ceo", "At noon."]); await send("two"); await answer("8\\n"); await send("three"); await answer("8\\n");
await holds("At noon."); await escape(); await meet(); await holds("At noon."); await send("four"); await answer("8\\n"); seen.told = await told();
await press("#side .others [data-mate]"); seen.mate = [await open(), await chip(), await js('!!document.querySelector(".mchat")')];""")
        self.assertEqual(got, dict(closed=True, mate=[False, "to the watch", True],
                                   told=[["beta", None, "one"], ["beta", None, "two"], ["beta", "8", "three"], ["beta", "8", "four"]]))

    def test_a_read_of_the_projects_that_fails_leaves_his_line_here_and_the_next_one_draws_them_again(self):
        got = self.drive("""const board = async down => { const n = await js("window.reads"); await js(`void (window.down = ${down}, dispatchEvent(new Event("focus")))`); await until(`window.reads > ${n}`); await new Promise(done => setTimeout(done, 100));
  return js(`[document.querySelectorAll("#main .pr").length, document.querySelector("#main").textContent.includes("the board is busy"), ${line}.value, ${line}.selectionStart, document.activeElement === ${line}]`); };
await row("alpha"); await meet(); await holds("Question 30."); seen.empty = [await board(true), await board(false)];
await write("half a line"); await js(`${line}.setSelectionRange(4, 4)`); seen.half = [await board(true), await board(true), await board(false)]; await escape(); seen.main = [await value(), await chip()];""")
        self.assertEqual(got, dict(empty=[[0, True, "", 0, True], [2, False, "", 0, True]], main=["", "to alpha's CEO"],
                                   half=[[0, True, "half a line", 4, True], [0, True, "half a line", 4, True], [2, False, "half a line", 4, True]]))

    def test_a_line_the_conversation_holds_stays_when_its_sending_fails_and_he_writes_again(self):
        got = self.drive("""const mine = () => js('[...document.querySelectorAll("#side .me")].slice(-3).map(one => one.innerText)'); await row("alpha"); await meet(); await holds("Question 30."); await send("Ship it"); await until("window.waits.length > 0");
await js('he("alpha", "Ship it"), says("alpha", "Shipped.")'); await holds("Shipped."); seen.held = await mine(); await answer("ssh: Connection timed out", "no"); await holds("Not sent"); seen.failed = await mine();
await clear(); await send("What next?"); await until("window.waits.length > 0"); await reads(2); seen.next = await mine(); await answer("4\\n"); await reads(2); seen.sent = await mine();""")
        self.assertEqual(got, dict(held=["Question 29.", "Question 30.", "Ship it"], failed=["Question 30.", "Ship it", "Ship it"],
                                   next=["Question 30.", "Ship it", "What next?"], sent=["Question 30.", "Ship it", "What next?"]))


if __name__ == "__main__":
    unittest.main()
