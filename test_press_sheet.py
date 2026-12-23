"""The owner reads what an agent prepared and answers it once (order 1178). Road: main.rs's `piece`, `press` and `staff_made`, built by
rustc alone, over tools/reach.py, the real kernel and a stand-in ssh and `open`. Page: app/ui/index.html itself in headless Chromium,
driven by real keys and clicks; only what the page asks of Tauri is stood in for, in the words Road proves the commands to say."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_agent_recipient
import test_calm_column as column
import test_press
from test_app_delete import RUSTC

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import reach  # noqa: E402

HARD = 'Hello <b id="b">bold</b> & "both" \'quotes\' &amp; done\n<script>window.hacked = 1</script><img src=x onerror="window.hacked = 1">\n\n  two spaces, ü, «ы» ✓\n'
SAYS = "Send the long letter to all 41 people who asked for it in November, one message to each, from the studio's own address"
WHOLE = {"key", "file", "what", "act", "bytes", "state", "said", "name", "text", "size", "why", "locked"}  # what `piece` says of a listed one
# main.rs without Tauri: `app <command> <arguments>` runs one of its commands and prints what the page would get. The microphone's channel is a stand-in: nothing here listens.
TRY = """
mod tauri { pub mod ipc { pub struct Channel<T>(std::marker::PhantomData<T>); impl<T> Channel<T> { pub fn send(&self, _: T) -> Result<(), ()> { Ok(()) } } } }
fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect(); let s = |n: usize| a[n].clone();
    let got = match a[0].as_str() { "piece" => piece(s(1), s(2)), "press" => press(s(1), s(2), s(3), a.get(4).cloned()),
        _ => staff_made(s(1), s(2)).map(|_| String::new()) };
    match got { Ok(said) => print!("{said}"), Err(why) => { print!("{why}"); std::process::exit(1) } }
}"""


@unittest.skipUnless(RUSTC and shutil.which("ssh-keygen"), "rustc or ssh-keygen is not here, and his press is built and signed by them")
class Road(test_press.Pressed):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.work = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.work, True)
        shutil.copytree(ROOT / "app" / "src-tauri" / "src", cls.work / "src")
        rust = (cls.work / "src" / "main.rs").read_text().replace("fn main()", "#[cfg(any())] fn app_main()").replace("#[tauri::command]", "")
        rust = rust.replace("async fn ", "fn ").replace('"/usr/bin/python3"', json.dumps(sys.executable))
        (cls.work / "src" / "try.rs").write_text(rust.replace('"/usr/bin/open"', json.dumps(str(cls.work / "open"))) + TRY)
        built = subprocess.run([RUSTC[0], "--edition", "2021", "-Awarnings", "-o", cls.work / "app", cls.work / "src" / "try.rs"], env=RUSTC[1],
                               capture_output=True, text=True, timeout=900)
        assert built.returncode == 0, built.stderr[-1500:]

    def setUp(self):
        super().setUp()
        self.mac, bins = self.tmp / "mac", self.tmp / "bin"
        for folder in (self.mac, bins):
            folder.mkdir()
        shutil.copy(self.keys / "press.key", self.mac / "press.key")
        (self.mac / "kernel-checkout").write_text(f"{ROOT}\n")
        here = dict(folder=str(self.repo), python=sys.executable)
        (self.mac / "fleet.json").write_text(json.dumps({"ceos": [
            dict(here, name="shop", host="here"), dict(here, name="far", host="far", ssh="far", kernel=str(ROOT / "ceo.py")),
            dict(here, name="silent", host="off", ssh="off", kernel=str(ROOT / "ceo.py"))]}))
        for path, body in ((bins / "ssh", f"import os, subprocess, sys\nif 'off' in sys.argv: sys.exit(255)\n"
                                          f"os.environ['CEO_HOME'] = {str(self.pub.parent)!r}\nsys.exit(subprocess.run(['sh', '-c', sys.argv[-1]]).returncode)\n"),
                           (self.work / "open", f"import shutil, sys\nshutil.copy(sys.argv[1], {str(self.work / 'opened')!r})\n")):
            path.write_text(f"#!{sys.executable}\n{body}")
            path.chmod(0o755)
        shutil.copy(self.keys / "press.key.pub", self.mac / "press.pub")  # `shop` lives on this Mac
        self.env = {**os.environ, "CEO_HOME": str(self.mac), "PATH": f"{bins}{os.pathsep}{os.environ['PATH']}"}

    def app(self, *args):
        done = subprocess.run([self.work / "app", *args], cwd=self.tmp, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        return done.returncode == 0, done.stdout

    def piece(self, key, ceo="shop"):
        went, said = self.app("piece", ceo, key)
        self.assertTrue(went, said)
        return json.loads(said)

    def test_he_reads_the_very_text_his_one_yes_acts_on_here_and_over_ssh(self):
        for ceo, text in (("shop", HARD), ("far", f"{HARD}\tand once more\r\n")):
            with self.subTest(ceo=ceo):
                key = self.prepare(text=text)
                one, [listed] = self.piece(key, ceo), [one for one in self.pieces() if one["key"] == key]
                self.assertEqual(set(one), WHOLE)
                self.assertEqual({name: one[name] for name in listed}, listed)
                with open(self.repo / "a.md", newline="") as file:
                    self.assertEqual((one["text"], one["size"]), (file.read(), len(text.encode())))
                self.assertEqual((one["name"], one["state"], one["why"], one["locked"]), ("poster", "waiting", None, None))
                went, said = self.app("press", ceo, key, "yes")
                self.assertTrue(went and "sent it" in said, said)
                self.assertEqual(self.sent()[-1][0], "a.md")
                self.assertEqual((self.piece(key, ceo)["state"], self.piece(key, ceo)["said"]), ("done", "sent it"))
                self.assertFalse(self.app("press", ceo, key, "yes")[0], "a second yes ran")
        self.assertEqual([text for _, text in self.sent()], [HARD, f"{HARD}\tand once more\n"])  # as the act read it, in text mode
        gone = self.piece("0" * 64)
        self.assertEqual((gone["state"], gone["text"], set(gone) - WHOLE), ("gone", None, set()))

    def test_a_line_sends_it_back_whole_and_no_puts_it_away(self):
        key, line = self.prepare(), "--shorter; it's \"$(too)\" long"
        self.plan(text="two")
        self.assertTrue(self.app("press", "far", key, "back", line)[0])
        self.assertIn(line, (self.tmp / "told").read_text())
        [new] = self.pieces()
        self.assertEqual((self.piece(key)["state"], self.piece(new["key"])["text"]), ("gone", "two"))
        self.assertTrue(self.app("press", "far", new["key"], "no")[0])
        self.assertEqual((self.piece(new["key"])["state"], self.sent()), ("no", []))

    def test_what_can_get_no_yes_says_why_and_still_waits(self):
        key = self.prepare()
        (self.mac / "press.key").chmod(0)  # the app looks whether it is there, and never into it
        self.assertEqual((self.piece(key)["locked"], self.piece(key)["text"]), (None, "one"))
        (self.mac / "press.key").rename(self.mac / "away")
        locked = self.piece(key)
        self.assertEqual((locked["text"], locked["why"]), ("one", None))
        self.assertTrue("key" in locked["locked"] and "the CEO" in locked["locked"], locked)
        (self.mac / "away").rename(self.mac / "press.key")
        (self.mac / "press.key").chmod(0o600)
        for change in (lambda file: file.write_text("something else"), Path.unlink):
            change(self.repo / "a.md")
            one = self.piece(key)
            self.assertEqual((one["state"], one["text"], one["why"]), ("waiting", None, "a.md changed after it was prepared"))
            for args in (("press", "shop", key, "yes"), ("made", "shop", key)):
                went, said = self.app(*args)
                self.assertTrue(not went and "a.md changed after it was prepared" in said, said)
        self.assertEqual((self.piece(key)["state"], self.sent()), ("waiting", []))

    def test_a_file_that_is_no_text_opens_from_a_copy_of_the_bytes_that_were_prepared(self):
        for file, ceo, text in (("card.bin", "shop", "\0\1 a picture"), ("--it's $(x).bin", "far", "\0 another")):
            key = self.prepare(file=file, text=text)
            one = self.piece(key, ceo)
            self.assertEqual((one["text"], one["size"], one["why"]), (None, len(text), None))
            self.assertEqual(self.app("made", ceo, key), (True, ""))
            self.assertEqual((self.mac / "made" / ceo / key / file).read_text(), text)
            self.assertEqual((self.work / "opened").read_text(), text)

    def test_a_host_that_is_not_reached_is_a_failed_read_and_never_a_piece_that_is_gone(self):
        went, said = self.app("piece", "silent", self.prepare())
        self.assertTrue(not went and "exited 255" in said, said)
        with mock.patch.dict(os.environ, self.env):  # silent only once its staff is read
            code, out, why = reach.piece(dict(folder=str(self.repo), ssh="off"), 30, ["piece", "silent", self.pieces()[0]["key"]],
                                         [{"name": "poster", "pieces": self.pieces()}])
        self.assertEqual((code, out), (1, ""), why)

    def test_what_a_kernel_or_a_file_of_another_kind_gives_is_said_as_it_is(self):
        key, [listed] = self.prepare(), self.pieces()
        read = lambda one: json.loads(reach.piece(dict(folder=str(self.repo)), 30, ["piece", "shop", key], [{"name": "poster", "pieces": [one]}])[1])
        self.assertIn("older than this one", read({name: listed[name] for name in listed if name != "bytes"})["why"])
        for data, text in ((b"\xffnot utf-8", None), (b"", ""), (b"\xef\xbb\xbfa mark\n", "\ufeffa mark\n"), (b"a" * (reach.LONGEST + 1), None)):
            (self.repo / "a.md").write_bytes(data)
            one = read({**listed, "bytes": reach.hashlib.sha256(data).hexdigest()})
            self.assertEqual((one["text"], one["why"], one["size"]), (text, None, len(data)))
        (self.repo / "a.md").write_bytes(b"a" * (reach.LARGEST + 1))
        self.assertEqual(read(listed)["why"], "a.md is too large to bring here")
        for args in (["piece", "shop"], ["piece", "shop", "poster"], ["made", "shop", key.upper()], ["piece", "shop", key, "more"], ["piece", "north", key]):
            code, out, why = reach.made(args)
            self.assertEqual((code, out), (2, ""), args)
            self.assertTrue(why.startswith("reach: refused: "), why)

    def test_a_dismissed_members_waiting_piece_is_read_and_put_away_here_and_over_ssh(self):
        key, binary = self.prepare(), self.prepare(file="card.bin", text="\0pic")
        head, _, rest = (self.repo / "ceo.toml").read_text().partition("[staff.poster]")
        (self.repo / "ceo.toml").write_text(f"{head}[staff.plain]{rest.partition('[staff.plain]')[2]}")
        for ceo in ("shop", "far"):
            one = self.piece(key, ceo)
            self.assertEqual((one["name"], one["state"], one.get("away"), one["text"], one["why"]), ("poster", "waiting", True, "one", None))
        self.assertEqual(self.app("made", "far", binary), (True, ""))
        self.assertEqual((self.work / "opened").read_text(), "\0pic")
        self.assertFalse(self.app("press", "shop", key, "yes")[0])
        self.assertFalse(self.app("press", "shop", key, "back", "shorter")[0])
        self.assertTrue(self.app("press", "far", key, "no")[0])
        done = self.piece(key, "shop")
        self.assertEqual((done["state"], "away" in done), ("no", False))
        for bad in (["press", "--show", "bad"], ["press", "--show", key, "yes"], ["press", key], ["press"]):
            res = subprocess.run([sys.executable, "-B", str(ROOT / "ceo.py"), *bad], cwd=self.repo, capture_output=True, text=True)
            self.assertEqual(res.returncode, 2, bad)
        # An older remote kernel without `press --show` falls back to `staff --json`.
        with mock.patch.dict(os.environ, self.env), mock.patch.object(
                reach.fleet, "attempt", side_effect=[(b"", "exited 2: unrecognized arguments: --show"),
                                                     (json.dumps([{"name": "poster", "pieces": [{**done, "state": "waiting"}]}]).encode(), None),
                                                     (b"one", None)]):
            code, out, why = reach.made(["piece", "shop", key])
        self.assertEqual((code, json.loads(out)["state"]), (0, "waiting"), why)


# What the page asks of Tauri: three pieces that wait, each state and refusal set by the test, a press that ends when it says so.
STAND_IN = f"const HARD = {json.dumps(HARD)}, SAYS = {json.dumps(SAYS)};" + """
window.calls = []; window.errors = []; window.dark = false; window.locked = null; window.others = []; window.slow = null; const waits = [];
addEventListener("error", event => errors.push(event.message)); addEventListener("unhandledrejection", event => errors.push(String(event.reason)));
const make = (key, file, what, text) => ({key: key.repeat(64), file, what, act: "python3 acts/send.py --list", bytes: key.repeat(64), state: "waiting", said: "",
  text, size: text?.length ?? 10240, why: null});
window.LONG = "One line of a long letter, as it goes on and on.\\n".repeat(1100) + "the very last words";
window.pieces = [make("a", "a.md", "Send to 3 people", HARD), make("b", "long.md", SAYS, LONG), make("c", "card.bin", "Post the card", null)];
window.set = (key, more) => { Object.assign(pieces.find(one => one.key[0] === key), more); dispatchEvent(new Event("focus")); };
window.newer = () => { pieces.splice(0, 1, make("d", "a.md", "Send to 4 people", "The newer words.")); dispatchEvent(new Event("focus")); };
const staff = ceo => ceo !== "p" ? [{name: "eye", trade: "looks", last: null, refused: null, pieces: []}] : [{name: "poster", trade: "posts", last: null, refused: null, pieces: pieces.map(({text, size, why, ...one}) => one)}];
const needs = ceo => ceo !== "p" ? [] : pieces.filter(one => /waiting|not known/.test(one.state)).map(one => ({kind: "press", what: one.what, at: "2026-12-23T00:00:00+00:00", id: one.key}));
window.settle = (how, said) => waits.at(-1)[how](said);
window.__TAURI__ = {core: {invoke: async (name, args) => {
  if (name === "feed") return JSON.stringify({files: [...others, "p"].map(ceo => ({name: ceo + ".json", text: JSON.stringify({ceo, status: {}, wave: {}, staff: staff(ceo),
    book: {percent: null, says: null, intents: [], needs: needs(ceo)}})}))});
  if (name === "staff") return JSON.stringify(staff(args.ceo));
  if (name === "talk") return JSON.stringify({project: args.project, found: false});
  if (name === "piece") { await slow; if (dark) throw "reach: exited 255: ssh: no route to far"; const one = pieces.find(one => one.key === args.key);
    return JSON.stringify({text: null, size: 0, why: null, locked, state: "gone", ...one && {...one, name: "poster"}}); }
  calls.push([name, args]); return name === "press" ? new Promise((yes, no) => waits.push({yes, no})) : null;
}}};"""
HELP = r"""const ok = (fine, what) => { if (!fine) throw new Error(what); }, wait = ms => new Promise(done => setTimeout(done, ms));
const line = key => `.team [data-piece="${key.repeat(64)}"]`, at = q => js(`(() => { const b = document.querySelector('${q}').getBoundingClientRect(); return {x: b.x + b.width / 2, y: b.y + b.height / 2}; })()`);
const mouse = (type, p, more) => cdp("Input.dispatchMouseEvent", {type, ...p, button: "left", clickCount: 1, ...more});
const click = async (p, clickCount = 1) => { for (const type of ["mousePressed", "mouseReleased"]) await mouse(type, p, {clickCount}); };
const rest = () => until('!document.querySelector("#main").getAnimations({subtree: true}).some(one => one.playState === "running")');
const show = async () => { await until('!!document.querySelector(\'.pr[data-proj="p"]\')'); await press('.pr[data-proj="p"]'); await until('!!document.querySelector(".team .prep")'); await rest(); };
const open = async key => { if (!await js('!!document.querySelector(".place")')) await show(); await until(`!!document.querySelector('${line(key)}')`);
  await js(`document.querySelector('${line(key)}').scrollIntoView({block: "nearest"})`); await rest(); await press(line(key)); await until('!document.querySelector("#sheet").hidden && !document.querySelector("#sheet .is").textContent.includes("Reading")'); };
const has = q => js(`!!document.querySelector('#sheet ${q}')`), can = q => js(`document.querySelector('#sheet ${q}')?.disabled === false`), text = () => js('document.querySelector("#sheet .text").textContent');
const says = words => until(`document.querySelector("#sheet .is").textContent.includes(${JSON.stringify(words)})`), set = (key, more) => js(`(set("${key}", ${JSON.stringify(more)}), 0)`);
const answers = async (...wanted) => { const got = (await js("calls")).filter(([name]) => name === "press").map(([, one]) => [one.ceo, one.key[0], one.answer, one.line]);
  ok(JSON.stringify(got) === JSON.stringify(wanted.map(([key, answer, line = null]) => ["p", key, answer, line])), `he answered ${JSON.stringify(got)}`); };
const inReach = q => js(`(() => { const el = document.querySelector('#sheet ${q}'), b = el.getBoundingClientRect(); return b.top >= 0 && b.bottom <= innerHeight && el.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2)); })()`);
const focus = q => js(`(document.querySelector('${q}').focus(), 0)`), space = () => key(" ", 32, {text: " "}), closed = () => js('document.querySelector("#sheet").hidden');
"""


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here (npx playwright install "
                                                    "chromium-headless-shell), and the page is driven in it")
class Page(unittest.TestCase):
    def drive(self, steps, size="1280,800"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            args = ["--no-sandbox", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={profile}",
                    "--allow-file-access-from-files", f"--window-size={size}", "--remote-debugging-pipe", "about:blank"]
            told = {"chrome": column.CHROME, "args": args, "page": (column.UI / "index.html").as_uri(), "standIn": STAND_IN}
            script = test_agent_recipient.DRIVER.replace("__STEPS__", f"{HELP}{steps}\nreturn js('errors');")
            done = subprocess.run([column.NODE, "--input-type=module", "-", json.dumps(told)], input=script, capture_output=True, text=True,
                                  timeout=300, env=column.CHROME_ENV)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        self.assertEqual(json.loads(done.stdout), [], "the page threw")

    def test_he_reads_it_whole_as_text_with_the_answers_in_reach_and_escape_closes_it(self):
        for size in ("1280,800", "960,560"):
            with self.subTest(size=size):
                self.drive("""await open("a"); ok(await text() === await js("HARD"), "the text is not the prepared one"); ok(!await js('window.hacked || document.querySelector("#sheet .text *")'), "it is taken as a page");
const all = await js('document.querySelector("#sheet").innerText'); for (const part of ["Poster", "a.md", "Send to 3 people", "python3 acts/send.py --list"]) ok(all.includes(part), `${part} is not shown`);
await press("#sheet .shut"); ok(await closed(), "it does not close"); await open("b"); ok(await text() === await js("LONG"), "a long text is cut"); ok(await js('document.querySelector("#sheet .does p").textContent === SAYS'), "a long sentence is cut");
for (const q of [".yes", ".no", "input", ".shut"]) ok(await inReach(q), `${q} is out of reach under a long text`);
await escape(); ok(await closed(), "Escape does not close it"); ok(await js(`document.activeElement.matches('${line("b")}')`), "his keyboard is lost"); await answers();""", size)

    def test_the_lanes_button_opens_the_sheet_and_its_project(self):
        self.drive("""await until('!!document.querySelector(".lanes .pill.press")'); ok(await js('!document.querySelector(".place")'), "the project is open already"); await press(".lanes .pill.press");
await until('!!document.querySelector("#sheet .yes")'); ok(await js('!!document.querySelector(".place .team .prep")'), "its project is not opened"); ok(await text() === await js("HARD"), "another piece is shown"); await answers();""")

    def test_enter_never_says_yes_space_does_and_a_double_press_is_one_yes(self):
        self.drive("""await open("a"); await enter(); await focus("#sheet .yes"); await enter(); await press("#sheet input"); await enter(); await answers();
await write("wait"); ok(!await can(".yes"), "yes stands beside a line that would be lost"); await clear(); const p = await at("#sheet .yes"); await click(p); await click(p, 2); await click(p); await enter(); await space(); await answers(["a", "yes"]);
await says("Under way"); ok(!await has(".yes") && !await has(".no") && !await has("input"), "a second answer is offered"); await escape(); await open("c"); await press("#sheet .see"); await until('document.querySelector("#sheet .yes").disabled === false');
await focus("#sheet .yes"); await space(); await answers(["a", "yes"], ["c", "yes"]);""")

    def test_the_second_half_of_a_double_press_on_the_line_answers_nothing(self):
        self.drive("""await show(); await click(await at(line("a"))); await until('!!document.querySelector("#sheet .yes")'); await click(await at("#sheet .yes"), 2); await click(await at("#sheet .no"), 2); await wait(100); await answers();""")

    def test_a_call_that_never_returns_leaves_it_under_way_until_the_record_says_more(self):
        self.drive("""await open("a"); await press("#sheet .yes"); await says("Under way"); await escape(); ok(await js(`document.querySelector('${line("a")}').textContent.startsWith("Under way")`), "its line still asks for a press");
ok(!(await js('document.querySelector(".lanes").textContent')).includes("Send to 3 people"), "the lane still offers it"); await js('(dispatchEvent(new Event("focus")), 0)'); await open("a"); await says("Under way"); ok(!await has(".yes"), "a second yes is offered");
await set("a", {state: "under way"}); await wait(200); await says("Under way"); await set("a", {state: "done", said: "sent it to 3"}); await says("Done: sent it to 3"); ok(!await has(".yes"), "a done act can be pressed again"); await answers(["a", "yes"]);""")

    def test_no_read_of_the_board_moves_the_sheet_or_takes_his_line_his_keyboard_or_his_place(self):
        self.drive("""await open("b"); const p = await at("#sheet .yes"); await press("#sheet input"); await write("keep this"); await js('(document.querySelector("#sheet .text").scrollTop = 700, 0)');
await js('(others = ["x", "y", "z"], pieces.reverse(), dispatchEvent(new Event("focus")), 0)'); await until('document.querySelectorAll(".pr").length === 4'); await wait(300);
ok(await js('document.querySelector("#sheet input").value === "keep this" && document.activeElement === document.querySelector("#sheet input") && document.querySelector("#sheet .text").scrollTop === 700'), "a read took his line, his keyboard or his place");
ok(JSON.stringify(await at("#sheet .yes")) === JSON.stringify(p), "yes moved under his hand"); await clear(); await click(p); await answers(["b", "yes"]);""")

    def test_a_newer_version_is_said_and_pressed_only_once_he_opened_that_one(self):
        self.drive("""await open("a"); await js("(newer(), 0)"); await says("A newer version is there"); ok(await text() === await js("HARD"), "the text changed under his eyes"); ok(!await has(".yes") && !await has(".no"), "the old one can be answered");
await escape(); await open("d"); ok(await text() === "The newer words.", "the newer one cannot be read"); await answers(); await press("#sheet .yes"); await answers(["d", "yes"]);""")

    def test_what_can_get_no_yes_says_why_and_a_refused_press_leaves_the_piece(self):
        self.drive("""await set("b", {text: null, why: "long.md changed after it was prepared"}); await open("b"); await says("long.md changed after it was prepared"); ok(!await has(".yes") && await can(".no") && await has("input"), "a changed file has other answers than no and a line"); await escape();
await js('(locked = "This Mac has no key for your press: the CEO makes it when it installs the app", 0)'); await open("a"); await says("no key"); await says("the CEO"); ok(await text() === await js("HARD"), "without a key the text is not shown");
for (const q of [".yes", ".no", ".back", "input"]) ok(!await has(q), `${q} is offered without a key`); await escape(); await js("(locked = null, 0)");
await open("a"); await press("#sheet .yes"); await js('(settle("no", "ceo: refused: a.md changed after it was prepared"), 0)'); await says("a.md changed after it was prepared"); ok(await can(".yes") && await can(".no"), "a refused press took the piece away"); await answers(["a", "yes"]);""")

    def test_his_line_goes_back_whole_and_once_and_no_is_one_answer(self):
        self.drive("""await open("a"); await press("#sheet input"); await write("   "); ok(!await can(".back"), "a blank line can be sent"); await enter(); await answers(); await clear(); await write("shorter; it's \\"$(too)\\" long"); await enter(); await enter();
await answers(["a", "back", "shorter; it's \\"$(too)\\" long"]); await says("Sent back"); await js("(newer(), settle('yes', ''), 0)"); await says("A newer version is there"); await escape(); await open("d"); ok(await js('document.querySelector("#sheet input").value === ""'), "his line stands under the new one");
await press("#sheet .no"); await set("d", {state: "no"}); await js("(settle('yes', ''), 0)"); await says("Put away"); await answers(["a", "back", "shorter; it's \\"$(too)\\" long"], ["d", "no"]);""")

    def test_a_failed_act_says_its_reason_and_one_not_known_is_only_put_away(self):
        self.drive("""await open("b"); await press("#sheet .yes"); await set("b", {state: "failed", said: "the list refused it"}); await js("(settle('no', 'ceo: poster: failed: the list refused it'), 0)"); await says("Failed: the list refused it");
ok(!await has(".yes") && !await has(".no"), "a failed act can be answered again"); await escape(); await set("c", {state: "not known"}); await open("c"); await says("Not known whether it was done"); ok(await js('document.querySelectorAll("#sheet .acts > *").length === 1'), "more than one button");
await press("#sheet .no"); await answers(["b", "yes"], ["c", "no"]);""")

    def test_a_host_that_falls_silent_after_his_yes_offers_no_second_one_before_the_record_is_read(self):
        self.drive("""await open("a"); await press("#sheet .yes"); await js("(dark = true, settle('no', 'reach: exited 255: ssh: connection lost'), 0)"); await says("Not known whether your answer arrived"); ok(!await has(".yes") && !await has(".no"), "a second answer is offered");
await escape(); await open("a"); await says("Not known whether your answer arrived"); ok(!await has(".yes"), "closing it brought yes back"); await js("(dark = false, 0)"); await until('!!document.querySelector("#sheet .yes")'); await answers(["a", "yes"]);""")

    def test_a_read_that_takes_long_says_so_and_one_that_fails_says_why_and_is_asked_again(self):
        self.drive("""await show(); await js("(slow = new Promise(done => { window.go = done; }), dark = true, 0)"); await press(line("a")); await says("Reading it"); ok((await js('document.querySelector("#sheet .does").textContent')).includes("Send to 3 people"), "it stands empty while it is read");
ok(!await has(".yes") && !await has(".no"), "an answer to what he has not read"); await js("(go(), 0)"); await says("Not known how it stands: exited 255: ssh: no route to far"); ok(!await has(".yes"), "yes to what was never read"); await js("(dark = false, 0)"); await until('!!document.querySelector("#sheet .yes")'); ok(await text() === await js("HARD"), "it was not read"); await answers();""")

    def test_a_file_that_is_no_text_rests_yes_until_he_opened_it(self):
        self.drive("""await open("c"); await says("No text to read here"); ok(!await can(".yes") && await can(".no"), "yes to a file he has not seen"); await press("#sheet .see"); await until('document.querySelector("#sheet .yes").disabled === false');
ok(JSON.stringify(await js("calls")) === JSON.stringify([["staff_made", {ceo: "p", name: "c".repeat(64)}]]), "another file is opened"); await press("#sheet .yes"); await answers(["c", "yes"]);""")

    def test_it_stands_beside_the_chat_never_over_it_and_a_selection_dragged_off_it_closes_nothing(self):
        for size in ("1280,800", "960,560"):
            with self.subTest(size=size):
                self.drive("""await show(); await press(".team .mate"); await until('document.body.matches(".paged")'); await press("#side .size"); await until('document.body.matches(".beside")'); await wait(400); await open("a"); ok(await inReach(".yes"), "the chat covers yes");
ok(await js('document.querySelector("#sheet").getBoundingClientRect().right <= document.querySelector("#side").getBoundingClientRect().left'), "it lies over the chat"); await press("#side .size"); await until('document.body.matches(".paged")');
ok(await js('getComputedStyle(document.querySelector("#sheet")).display === "none"'), "it lies over the chat that fills the window"); await press("#side .size"); await until('document.body.matches(".beside")'); await wait(400);
const from = await js('(() => { const b = document.querySelector("#sheet .text").getBoundingClientRect(); return {x: b.x + 200, y: b.y + 20}; })()'), off = {x: 4, y: from.y};
await mouse("mousePressed", from, {buttons: 1}); await mouse("mouseMoved", {x: from.x - 60, y: from.y}, {buttons: 1}); await mouse("mouseMoved", off, {buttons: 1}); await mouse("mouseReleased", off);
ok(await js("getSelection().toString().length > 0"), "nothing was selected"); ok(!await closed(), "a selection closed it"); await click(off); ok(await closed(), "a press beside it leaves it open"); await answers();""", size)

    def test_a_long_outcome_stays_inside_the_card(self):
        self.drive("""await open("a"); await press("#sheet .yes"); await set("a", {state: "done", said: "posted at /" + "x".repeat(300)}); await says("Done: posted at");
ok(await js('[...document.querySelectorAll("#sheet, #sheet .is")].every(one => one.scrollWidth <= one.clientWidth + 1)'), "it runs out of it");""")

    def test_an_act_that_only_marks_is_said_in_words_and_its_output_is_not_shown(self):
        self.drive("""await set("a", {act: "echo approved:"}); await open("a"); const does = () => js('document.querySelector("#sheet .does").innerText'); ok(/Your yes marks it approved. Nothing is sent.$/.test(await does()), await does());
await press("#sheet .yes"); await set("a", {state: "done", said: "approved: /x/a.md"}); await says("Approved. Nothing was sent."); ok(!/echo|a\\.md/.test(await does() + await js('document.querySelector("#sheet .is").textContent')), "the command or output shows");""")

    def test_a_busy_computer_is_said_without_its_numbers(self):
        self.drive("""await open("a"); await press("#sheet input"); await write("shorter");
for (const why of ["'s load is high", "'s memory budget is spent", " is swapping"]) { await press("#sheet .back"); await says("Sent back"); await js(`(settle("no", ${JSON.stringify(`ceo: refused: the machine${why}: 40.40`)}), 0)`);
  await until('document.querySelector("#sheet .is").textContent === "The computer it runs on is busy right now. Try again in a few minutes."'); ok(await js('document.querySelector("#sheet input").value === "shorter"'), "his line is lost"); }""")


def load_tests(loader, tests, pattern):  # Road borrows Pressed's project, not its tests
    suite = unittest.TestSuite(Road(name) for name in loader.getTestCaseNames(Road) if name in vars(Road))
    suite.addTests(loader.loadTestsFromTestCase(Page))
    return suite


if __name__ == "__main__":
    unittest.main()
