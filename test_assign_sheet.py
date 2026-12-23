"""The owner adds an agent to an opened project in the app, calls it, lets it go and brings it back (order 1186). Road: app/ui/index.html itself
in headless Chromium, by real keys and presses, over the app's own main.rs built by rustc alone, tools/reach.py, a stand-in ssh and the real
kernel in a project of its own. Page: the same page with Tauri stood in for, for what only happens between two answers."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_agent_recipient
import test_calm_column as column
from test_app_delete import RUSTC

ROOT = Path(__file__).resolve().parent
SENTENCE = ('Find people who asked for a "small" shop & couldn\'t get one — in Zürich, Köln; `$HOME` stays as it is, <b>and</b> write one '
            "short first line for each of them, which I read before anybody else does")
# main.rs without Tauri: `app <command> <arguments>` runs one of its commands; "\1" stands for null. The microphone's
# channel is a stand-in: nothing here listens.
TRY = """
mod tauri { pub mod ipc { pub struct Channel<T>(std::marker::PhantomData<T>); impl<T> Channel<T> { pub fn send(&self, _: T) -> Result<(), ()> { Ok(()) } } } }
fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    let s = |n: usize| a[n].clone(); let o = |n: usize| Some(s(n)).filter(|one| one != "\\u{1}");
    let got = match a[0].as_str() { "feed" => Ok(feed()), "staff" => staff(s(1)), "staff_run" => staff_run(s(1), s(2), s(3)),
        "staff_made" => staff_made(s(1), s(2)).map(|_| String::new()), "staff_assign" => staff_assign(s(1), s(2), o(3), o(4)),
        "staff_dismiss" => staff_dismiss(s(1), o(2)), _ => Err("no such command".into()) };
    match got { Ok(said) => print!("{said}"), Err(why) => { print!("{why}"); std::process::exit(1) } }
}"""
# ssh to the project's host: none while `dark` stands there, and the answer is lost on its way back while `lost` does.
SSH = """import os, subprocess, sys
world, line = os.environ["WORLD"], sys.argv[-1]
if os.path.exists(world + "/dark"):
    sys.exit("ssh: connect to host far port 22: Connection timed out")
with open(world + "/asked", "a") as log:
    log.write(line.replace("\\n", " ") + "\\n")
code = subprocess.run(["sh", "-c", line], env={**os.environ, "CEO_HOME": world + "/host"}).returncode
if os.path.exists(world + "/lost") and " assign " in line:
    sys.exit("client_loop: send disconnect: Broken pipe")
sys.exit(code)
"""
# The agents' worker: it works while `hold` stands there, fails while `fail` does, and prepares a piece for his press while `press` does.
WORKER = """import sys, time
from pathlib import Path
world, there = Path(sys.argv[1]), lambda name: (world / name).exists()
(world / "told").write_text(sys.stdin.read())
while there("hold"): time.sleep(.05)
if there("fail"): sys.exit(print("the list of shops is empty") or 3)
Path(".ceo/made").mkdir(parents=True, exist_ok=True)
Path(".ceo/made/list.md").write_text("Three names\\n")
print("artifact: .ceo/made/list.md" + "\\npress: Send to 3 people" * there("press"))
print("found three shops")
"""
HELP = r"""const ok = (fine, what) => { if (!fine) throw new Error(what); }, wait = ms => new Promise(done => setTimeout(done, ms));
const NAME = '#adds [name="name"]', FOR = '#adds [name="trade"]', OFTEN = '#adds [name="every"]', mate = name => `.place .mate[data-mate="${name}"]`;
const there = q => js(`!!document.querySelector('${q}')`), here = q => until(`!!document.querySelector('${q}')`), gone = q => until(`!document.querySelector('${q}')`);
const words = q => js(`document.querySelector('${q}')?.innerText ?? ""`), says = (q, text) => until(`(document.querySelector('${q}')?.innerText ?? "").includes(${JSON.stringify(text)})`);
const typed = async () => [await js(`document.querySelector('${NAME}').value`), await js(`document.querySelector('${FOR}').value`)];
const click = async (q, times = 1) => { await here(q); await js(`document.querySelector('${q}').scrollIntoView({block: "nearest"})`);
  await until('!document.querySelector("#main").getAnimations({subtree: true}).some(one => one.playState === "running")');
  const at = await js(`(() => { const b = document.querySelector('${q}').getBoundingClientRect(); return {x: b.x + b.width / 2, y: b.y + b.height / 2}; })()`);
  for (let n = 1; n <= times; n++) for (const type of ["mousePressed", "mouseReleased"]) await cdp("Input.dispatchMouseEvent", {type, ...at, button: "left", clickCount: n}); };
const start = async (ceo = "p") => { await click(`.pr[data-proj="${ceo}"]`); await here(".place .assign"); }, form = async () => { await click(".place .assign"); await here("#adds"); };
const fill = async (name, trade, every) => { for (const [q, text] of [[NAME, name], [FOR, trade]]) if (text !== undefined) { await click(q); await clear(); await write(text); }
  if (every !== undefined) await js(`(document.querySelector('${OFTEN}').value = "${every}", 0)`); };
const call = async line => { await click(".give input"); await write(line); await enter(); }, on = q => js(`document.activeElement === document.querySelector('${q}')`);
"""
# The page's calls, each run by the app's own command; the project's kernel by hand; and the board pulled as the Mac's job does it.
BRIDGE = r"""const {execFile} = await import("node:child_process"), fs = await import("node:fs"), {app, world, python, kernel, S} = JSON.parse(process.argv[2]);
const CALLS = {feed: [], staff: ["ceo"], staff_run: ["ceo", "name", "line"], staff_made: ["ceo", "name"], staff_assign: ["ceo", "name", "every", "trade"], staff_dismiss: ["ceo", "name"]};
const run = (file, all, env = {}) => new Promise(done => execFile(file, all, {cwd: world + "/p", env: {...process.env, ...env}, maxBuffer: 1e8}, (bad, out, err) => done({ok: !bad, out, err})));
const answer = async ([id, name, args]) => { const got = CALLS[name] ? await run(app, [name, ...CALLS[name].map(one => args[one] ?? "\u0001")]) : {ok: false, out: `no ${name} here`};
  await js(`window.answered(${id}, ${got.ok}, ${JSON.stringify(got.out)}), 0`); };
let over = false; (async () => { while (!over) { for (const one of await js("window.asked?.splice(0) ?? []").catch(() => [])) answer(one).catch(() => {}); await wait(15); } })();
const ceo = async (...all) => { const {ok: fine, out, err} = await run(python, ["-B", kernel, ...all], {CEO_HOME: world + "/host"}); ok(fine, `ceo.py ${all.join(" ")}: ${err}`); return out; };
const staff = async () => JSON.parse(await ceo("staff", "--json")), member = async name => (await staff()).find(one => one.name === name), add = name => ceo("staff", "assign", name, "--trade", S, "--every", "1d", "--brief", "routines/agent.md");
const pull = async (...more) => { const board = JSON.parse(await ceo("board", "--name", "p", "--host", "far")); for (const n of ["p", ...more]) fs.writeFileSync(`${world}/mac/board/${n}.json`, JSON.stringify({...board, ceo: n})); };
const look = async () => { await pull(); await js('(dispatchEvent(new Event("focus")), 0)'); await wait(500); }, asked = verb => (fs.existsSync(world + "/asked") ? fs.readFileSync(world + "/asked", "utf8") : "").split("\n").filter(line => line.includes(` ${verb} `) && line.includes(" -- ")).length;
const put = name => fs.writeFileSync(`${world}/${name}`, ""), drop = name => fs.rmSync(`${world}/${name}`), again = async () => { await pull(); await cdp("Page.navigate", {url: page}); await here(".pr"); await start(); };
"""
REAL = """window.asked = []; window.errors = []; const waits = new Map(); let n = 0;
addEventListener("error", event => errors.push(event.message)); addEventListener("unhandledrejection", event => errors.push(String(event.reason)));
window.answered = (id, ok, out) => waits.get(id)?.[ok ? 0 : 1](out);
window.__TAURI__ = {core: {invoke: (name, args = {}) => new Promise((yes, no) => { waits.set(++n, [yes, no]); asked.push([n, name, args]); })}};"""
# Two projects; the staff is `crew`, whose board is read at `clock`, and every other call is answered when the test says so.
STAND_IN = """window.calls = []; window.errors = []; window.clock = 10; window.dark = false; const waits = [], stamp = n => `2026-12-23T00:00:${String(n).padStart(2, "0")}+00:00`;
addEventListener("error", event => errors.push(event.message)); addEventListener("unhandledrejection", event => errors.push(String(event.reason)));
window.who = (name, since = null, more = {}) => ({name, trade: "looks", every: null, last: null, refused: null, working: null, pieces: [], since: since && stamp(since), ...more});
window.crew = {p: [who("watch")], q: []}; window.board = null;
window.look = () => { dispatchEvent(new Event("focus")); }; window.settle = (how, said) => waits.pop()[how](said);
window.__TAURI__ = {core: {invoke: async (name, args) => {
  if (name === "feed") return JSON.stringify({files: ["p", "q"].map(ceo => ({name: ceo + ".json", text: JSON.stringify({ceo, time: stamp(clock), status: {}, wave: {}, staff: (board ?? crew)[ceo],
    book: {percent: 50, says: null, needs: [], intents: [{intent: "intents/a.md", title: "A", state: "building", built: 1, total: 2, merged: 1, planned: 2}]}})}))});
  if (name === "staff_dismiss" && args.name === null) return "[]";
  if (name === "staff") { if (dark) throw "reach: exited 255: ssh: no route to far"; return JSON.stringify(crew[args.ceo]); }
  if (name === "talk") return JSON.stringify({project: args.project, found: false});
  calls.push([name, args]); return new Promise((yes, no) => waits.push({yes, no}));
}}};"""


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install "
                                                    "chromium-headless-shell), and the page is driven in it")
class Driven(unittest.TestCase):
    def drive(self, steps, stand_in, size="1280,800", env=None, **told):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            args = ["--no-sandbox", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={profile}",
                    "--allow-file-access-from-files", f"--window-size={size}", "--remote-debugging-pipe", "about:blank"]
            told |= {"chrome": column.CHROME, "args": args, "page": (column.UI / "index.html").as_uri(), "standIn": stand_in}
            script = test_agent_recipient.DRIVER.replace("await until(`!!${FIELD}`);\n", "").replace("__STEPS__", f"{steps}\nreturn js('errors');")  # the bridge runs first
            done = subprocess.run([column.NODE, "--input-type=module", "-", json.dumps(told)], input=script, capture_output=True, text=True, timeout=300,
                                  env={**column.CHROME_ENV, **(env or {})})
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        self.assertEqual(json.loads(done.stdout), [], "the page threw")


@unittest.skipUnless(RUSTC, "rustc is not here, and the app's own commands are built by it")
class Road(Driven):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.work, True)
        shutil.copytree(ROOT / "app" / "src-tauri" / "src", cls.work / "src")
        rust = (cls.work / "src" / "main.rs").read_text().replace("fn main()", "#[cfg(any())] fn app_main()").replace("#[tauri::command]", "")
        rust = rust.replace("async fn ", "fn ").replace('"/usr/bin/python3"', json.dumps(sys.executable))
        (cls.work / "src" / "try.rs").write_text(rust.replace('"/usr/bin/open"', json.dumps(str(cls.work / "open"))) + TRY)
        built = subprocess.run([RUSTC[0], "--edition", "2021", "-Awarnings", "-o", cls.work / "app", cls.work / "src" / "try.rs"], env=RUSTC[1],
                               capture_output=True, text=True, timeout=900)
        assert built.returncode == 0, built.stderr[-1500:]
        for name, text in (("ssh", SSH), ("open", 'import os, shutil, sys\nshutil.copy(sys.argv[1], os.environ["WORLD"] + "/opened")\n')):
            (cls.work / name).write_text(f"#!{sys.executable}\n{text}")
            (cls.work / name).chmod(0o755)
        (cls.work / "worker.py").write_text(WORKER)

    def road(self, steps, size="1280,800"):
        world = Path(tempfile.mkdtemp(dir=self.work))
        (project := world / "p").mkdir()
        (world / "mac" / "board").mkdir(parents=True)
        (world / "host").mkdir()
        (world / "mac" / "kernel-checkout").write_text(f"{ROOT}\n")
        for home in ("mac", "host"):
            (world / home / "fleet.json").write_text(json.dumps({"ceos": [dict(name="p", host="far", ssh="far", folder=str(project), python=sys.executable, kernel=str(ROOT / "ceo.py"))]}))
        toml = (f'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n[workers]\nneon = "{sys.executable} {self.work / "worker.py"} {world}"\n'
                '[staff.watch]\ntrade = "eyes"\ncommand = "true"\n')
        (project / "ceo.toml").write_text(toml)
        (project / ".gitignore").write_text(".ceo/\nceo.toml\n")
        env = {**os.environ, "WORLD": str(world), "CEO_HOME": str(world / "mac"), "PATH": f"{self.work}{os.pathsep}{os.environ['PATH']}", "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC",
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", **{f"GIT_{who}_{key}": f"t@t.invalid" for who in ("AUTHOR", "COMMITTER") for key in ("NAME", "EMAIL")}}
        for args in (("init", "-qb", "main"), ("add", "-A"), ("commit", "-qm", "init")):
            subprocess.run(["git", *args], cwd=project, env=env, check=True, capture_output=True)
        self.drive(HELP + BRIDGE + steps + "\nover = true;", REAL, size, env, app=str(self.work / "app"), world=str(world), python=sys.executable, kernel=str(ROOT / "ceo.py"), S=SENTENCE)
        self.assertEqual((project / "ceo.toml").read_text(), toml, "the project's ceo.toml was changed")
        return world

    def test_he_adds_one_in_one_act_and_it_stands_there_with_his_name_and_works_on_his_sentence(self):
        for size in ("1280,800", "960,560"):
            with self.subTest(size=size):
                world = self.road("""await again(); await form(); await fill("Place finder", S, "1d");
ok(await js('(() => { const b = document.querySelector("#adds").getBoundingClientRect(); return b.top >= 0 && b.left >= 0 && b.bottom <= innerHeight && b.right <= innerWidth; })()'), "the sheet does not stand whole");
ok(await js('document.querySelectorAll("#adds :is(input, textarea, select)").length') === 3, "it has other fields than three");
ok(!/brief|model|worker|path|trade/i.test(await words("#adds")), "it says a word he would have to learn");
await click("#adds .yes", 2); await here(mate("place-finder")); await gone("#adds"); await says(mate("place-finder"), "Place finder"); ok(asked("assign") === 1, "a double press made two calls");
const one = await member("place-finder"); ok(one.trade === S && one.every === "1d" && one.refused === null && !one.pieces.length, JSON.stringify(one));
await js('(dispatchEvent(new Event("focus")), 0)'); await wait(400); ok(await there(mate("place-finder")), "an older board took it away"); await again(); await here(mate("place-finder"));
await form(); ok((await typed()).join("") === "", "the sheet offers the words of the one he added"); await ceo("staff", "run", "place-finder", "go");""", size)
                told = (world / "told").read_text()
                for must in (SENTENCE, "send", "publish", "pay", "delete"):
                    self.assertIn(must, told)
                self.assertNotIn("act", json.loads((world / "p/.ceo/assigned/place-finder.json").read_text()))

    def test_a_refusal_says_the_kernels_own_reason_and_every_word_stays(self):
        self.road("""await add("taken"); await again(); await form(); await click("#adds .yes"); await says("#adds .is", "a name"); await fill("watch"); await enter(); await says("#adds .is", "what it is for");
ok(asked("assign") === 0, "a blank field was sent"); await fill("Watch", S);
for (const [name, why] of [["Watch", "ceo.toml"], ["Taken", "already assigned"], ["поиск", "a to z"], ["9 lives", "a letter first"]]) { await fill(name); await click("#adds .yes"); await says("#adds .is", why);
  ok(!/refused:|ceo:|reach:|exited/.test(await words("#adds")), await words("#adds")); ok((await typed()).join() === [name, S].join(), "a refusal took his words"); }
ok((await staff()).length === 2, "a refused one is there"); await fill("Finder!"); await click(FOR); await enter(); await here(mate("finder")); const one = await member("finder"); ok(one.trade === S && one.every === null, JSON.stringify(one));""")

    def test_one_at_work_is_said_to_work_from_its_record_and_what_became_of_a_line_is_told(self):
        world = self.road("""await add("finder"); put("hold"); await again(); await click(mate("finder")); await call("look in Zürich"); await says(mate("finder"), "called"); await says(".mchat", "look in Zürich");
await says(mate("finder"), "working"); await says(".mchat", "working"); await call("and in Bern"); await says(".mchat .terr", "already at work"); ok(await value() === "and in Bern", "his second line is lost");
await again(); await says(mate("finder"), "working"); await click(mate("finder")); await says(".mchat", "working"); drop("hold"); for (let n = 0; n < 9 && /working/.test(await words(mate("finder"))); n++) await look();
await says(".mchat", "found three shops"); await says(".mchat", "look in Zürich"); await click(".mchat .pill"); for (let n = 0; n < 200 && !fs.existsSync(world + "/opened"); n++) await wait(50);
put("fail"); await call("once more"); await says(".mchat", "It could not: the list of shops is empty"); ok(!await there(".mchat .pill"), "a failed run made something");""")
        self.assertEqual((world / "opened").read_text(), "Three names\n")

    def test_one_is_let_go_in_one_act_and_comes_back_as_it_was_and_not_late(self):
        self.road("""await add("finder"); await ceo("staff", "run", "finder", "look in Bern"); await again(); await click(mate("watch")); await here(".mchat"); ok(!await there(".mchat .bye"), "ceo.toml's own is offered to go");
await click(mate("finder")); await click(".mchat .bye", 2); await gone(mate("finder")); await gone(".mchat"); ok(asked("dismiss") === 1 && !await member("finder"), "it is not one letting go");
const file = world + "/p/.ceo/staff/finder.json", old = new Date(Date.now() - 5 * 864e5).toISOString().replace("Z", "+00:00"); fs.writeFileSync(file, JSON.stringify({...JSON.parse(fs.readFileSync(file)), start: old, end: old, seen: old}));
const at = Date.now(); await look(); ok(!await there(mate("finder")), "a board brought it back"); await form(); await says("#adds .gone", "Finder"); await fill("half a name", "half a sentence"); await click('#adds .again[data-name="finder"]');
await here(mate("finder")); await gone("#adds"); const one = await member("finder"); ok(one.trade === S && one.every === "1d" && one.last.line === "look in Bern", JSON.stringify(one));
ok(Date.parse(one.next) >= at - 2000 && !one.fact, "it is blamed for the time it was away"); await form(); ok((await typed()).join() === "half a name,half a sentence", "bringing one back took his words"); await gone("#adds .again");""")

    def test_one_whose_piece_waits_for_his_press_stays_and_he_reads_why(self):
        self.road("""put("press"); await ceo("staff", "assign", "poster", "--trade", "posts", "--act", "true", "--brief", "routines/agent.md"); await ceo("staff", "run", "poster", "go"); await again();
await click(mate("poster")); await click(".mchat .bye"); await says(".mchat .terr", "still waits for a press"); await look(); ok(await there(mate("poster")) && await member("poster"), "it went, and its piece with it");""")

    def test_a_host_not_reached_is_said_so_and_an_agent_whose_answer_was_lost_is_shown_and_not_sent_twice(self):
        self.road("""await again(); await form(); await fill("finder", S); put("dark"); await click("#adds .yes"); await says("#adds .is", "Not known whether it arrived: ssh: connect to host far port 22: Connection timed out");
ok((await typed()).join() === ["finder", S].join(), "his words are gone"); drop("dark"); await wait(300); ok(asked("assign") === 0, "it was sent by itself"); await click("#adds .yes"); await here(mate("finder")); await gone("#adds");
put("lost"); await form(); await fill("second", S); await click("#adds .yes"); await here(mate("second")); await gone("#adds"); ok(asked("assign") === 2, "a lost answer was sent again"); drop("lost");
await click(mate("second")); put("dark"); await click(".mchat .bye"); await says(".mchat .terr", "Not known whether it arrived"); await says(".mchat .bye", "Let go"); drop("dark"); ok(await member("second"), "it went after all");""")


class Page(Driven):
    HAND = r"""const has = (...names) => until(`[...document.querySelectorAll(".mate[data-mate]")].map(el => el.dataset.mate).join() === "${names}"`);
const set = code => js(`(() => { { ${code} } return 0; })()`), look = async (code = "") => { await set(`${code}; look()`); await wait(60); };
await here(".pr"); await start();
"""

    def page(self, steps):
        self.drive(HELP + self.HAND + steps, STAND_IN)

    def test_a_reading_moves_nothing_under_his_hand_and_escape_closes_the_sheet_alone(self):
        self.page("""await form(); ok(await on(NAME), "the name has no caret"); await fill("finder", "one two three"); await js(`document.querySelector('${FOR}').setSelectionRange(4, 4)`);
const place = () => js('JSON.stringify(document.querySelector("#adds").getBoundingClientRect())'), was = await place(); await look('clock = 20; crew.p.push(who("other"))'); await here(mate("other")); await write("and ");
ok((await typed())[1] === "one and two three" && await place() === was, "a reading moved his caret or the sheet"); await escape(); ok(!await there("#adds") && await there(".place") && await on(".assign"), "Escape closed more than the sheet, or lost his place");
await enter(); await here("#adds"); ok((await typed())[1] === "one and two three", "a closed sheet forgets his words"); await click(".goal .gh b"); await gone("#adds");""")

    def test_what_he_half_wrote_for_one_project_is_not_offered_in_another(self):
        self.page("""await form(); await fill("finder", "for p"); await click("#adds .shut"); await click('.pr[data-proj="q"]'); await until('document.querySelector(".place")?.dataset.of === "q"'); await form(); ok((await typed()).join("") === "", "p's words stand in q");
await fill("poster", "for q"); await click("#adds .yes"); await until("calls.length === 1"); ok(await js('calls[0][1].ceo') === "q", "it went to another project"); await set('crew.q = [who("poster", 12, {trade: "for q"})]; settle("yes", "{}")'); await gone("#adds");
await click('.pr[data-proj="p"]'); await until('document.querySelector(".place")?.dataset.of === "p"'); await form(); ok((await typed()).join() === "finder,for p", "p's words are gone");""")

    def test_a_sheet_he_closes_meanwhile_comes_back_with_the_reason_and_words_he_wrote_since_stay(self):
        self.page("""await form(); await fill("finder", "looks"); await click("#adds .yes"); await says("#adds .is", "Adding it"); await enter(); ok((await js("calls")).length === 1, "two calls are out");
await click(".goal .gh b"); ok(await there("#adds"), "a press beside hides a call under way"); await click("#adds .shut"); await gone("#adds"); await set('settle("no", "ceo: refused: no room for it")'); await says("#adds .is", "no room for it"); ok((await typed()).join() === "finder,looks", "his words are gone");
await click("#adds .yes"); await until("calls.length === 2"); await fill("poster", "posts"); await set('crew.p.push(who("finder", 12)); settle("yes", "{}")'); await here(mate("finder")); await says("#adds .is", "Finder is there"); ok((await typed()).join() === "poster,posts", "it took what he wrote since");
await click("#adds .yes"); await until("calls.length === 3"); await js('(document.querySelector(".give input").focus(), 0)'); await write("a line"); await set('crew.p.push(who("poster", 13, {trade: "posts"})); settle("yes", "{}")'); await gone("#adds"); await write(" more"); ok(await value() === "a line more", "the planet took his caret");""")

    def test_an_agent_is_there_or_gone_whatever_a_board_from_before_still_says(self):
        self.page("""await set('board = {p: [who("watch")], q: []}'); await form(); await fill("finder", "looks"); await click("#adds .yes"); await until("calls.length === 1"); await set('crew.p.push(who("finder", 12)); settle("yes", "{}")'); await has("watch", "finder");
await look("clock = 12"); await has("watch", "finder"); await look("clock = 13"); await has("watch"); await look("board = null"); await has("watch", "finder"); await click(mate("finder")); await click(".mchat .bye"); await says(".mchat .bye", "Letting it go"); await until("calls.length === 2");
await set(`board = {p: crew.p, q: []}; crew.p = [who("watch")]; dark = true; settle("yes", '{"name": "finder", "at": "2026-12-23T00:00:20+00:00"}')`); await gone(mate("finder")); await gone(".mchat"); await look("clock = 20"); await has("watch"); await look("board = null; clock = 21"); await has("watch");""")

    def test_an_answer_that_comes_while_the_project_cannot_be_read_is_told_and_a_later_board_closes_the_sheet(self):
        self.page("""await form(); await fill("finder", "looks", "7d"); await click("#adds .yes"); await until("calls.length === 1"); await set('dark = true; settle("yes", "{}")'); await says("#adds .is", "It is added"); await has("watch");
await look('clock = 30; crew.p.push(who("finder", 12))'); await wait(100); ok(await there("#adds"), "another one of that name closed it"); await look('clock = 40; crew.p[1].every = "7d"'); await gone("#adds"); await until(`document.activeElement?.dataset.mate === "finder"`);""")

    def test_everything_goes_by_the_keyboard(self):
        self.page("""const tab = () => key("Tab", 9); await js('(document.querySelector(".assign").focus(), 0)'); await enter(); await here("#adds"); await write("Client finder"); await tab(); await write("looks"); await enter(); await until("calls.length === 1");
ok(await js("JSON.stringify(calls[0])") === JSON.stringify(["staff_assign", {ceo: "p", name: "client-finder", every: null, trade: "looks"}]), await js("JSON.stringify(calls[0])")); await set('crew.p.push(who("client-finder", 12)); settle("yes", "{}")');
await until(`document.activeElement?.dataset.mate === "client-finder"`); await enter(); await here(".mchat"); await says(".give button.to", "to the client finder");""")


if __name__ == "__main__":
    unittest.main()
