"""A sheet's button types its message in that CEO's chat and never sends it. The app's own Rust (chat.rs with feed.rs,
built by rustc alone) against a recorded stand-in herdr and pbcopy, and its own talk.js, plan.js and view.js in Node with
a stand-in invoke: the press finds the chat, focuses it and types the line, or copies the line and says where the CEO is.
Invented sessions, folders and boards only, on a scratch CEO home."""
import json, os, shutil, subprocess, tempfile, time, unittest
from datetime import datetime, timezone
from pathlib import Path

KERNEL = Path(__file__).resolve().parent
SRC, UI = KERNEL / "app" / "src-tauri" / "src", KERNEL / "app" / "ui"
CARGO = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo") / "bin"
RUSTC = shutil.which("rustc") or shutil.which("rustc", path=str(CARGO))
NODE = shutil.which("node")
# Keeps every call (HERDR_SESSION as it saw it, then each argument after a unit separator) and answers as herdr 0.7.4.
HERDR = """#!/bin/sh
{ printf 'HERDR_SESSION=%s' "${HERDR_SESSION-unset}"; for a in "$@"; do printf '\\037%s' "$a"; done; printf '\\n'; } >> "$CALLS"
case "$1 $2 $3 $4" in
  "session list  ") cat "$FAKE/sessions.txt" ;;
  "--session "*" agent list") cat "$FAKE/$2.json" ;;
  "--session "*" agent focus"|"--session "*" agent send") exit "${SEND_EXIT:-0}" ;;
  *) echo "no such call" >&2; exit 7 ;;
esac
"""
TRY = """#[path = %s] mod feed;
#[path = %s] mod chat;
use std::path::Path;
fn main() {
    let a: Vec<String> = std::env::args().collect();
    let said = |r: Result<(), String>| match r { Ok(()) => "ok".to_string(), Err(why) => format!("refused: {why}") };
    match a[1].as_str() {
        "panes" => print!("{}", chat::panes(Path::new(&a[2]), Path::new(&a[3]))),
        "type" => print!("{}", said(chat::type_in(Path::new(&a[2]), &a[3], &a[4], &a[5]))),
        "copy" => print!("{}", said(chat::copy(Path::new(&a[2]), &a[3]))),
        _ => std::process::exit(2),
    }
}
"""
# view.js as the app loads it, over a stand-in page: the press opens lab's sheet, then presses its button of the kind
# asked; invoke answers from given, and every invoke is kept. What the sheet then says is read from its [data-talk-said].
PRESS = """const given = JSON.parse(process.argv[1]), calls = [], handlers = {}, main = {innerHTML: ''}, scroll = {scrollTop: 0};
const answer = async (command, args) => { calls.push([command, args ?? null]); const a = given.answers[command];
  if (a === undefined) throw new Error('no answer for ' + command); if (a.error) throw a.error; return a.value ?? null; };
globalThis.window = {matchMedia: () => ({matches: false, addEventListener() {}}), addEventListener() {}, __TAURI__: {core: {invoke: answer}}};
globalThis.document = {addEventListener: (type, fn) => { handlers[type] = fn; }, documentElement: {dataset: {}}, hidden: false,
  activeElement: null, getElementById: id => ({main, scroll})[id] ?? null,
  querySelector: sel => sel === 'aside[data-view]' && main.innerHTML.includes('data-view="lab"') ? {dataset: {view: 'lab'}, scrollTop: 0} : null};
globalThis.setInterval = () => 0;
const settle = () => new Promise(done => setTimeout(done, 50));
const click = found => handlers.click({target: {closest: sel => found[sel] ?? null}});
await import(%s);
await settle();
click({'[data-ceo]:not([data-unreadable]), [data-door]': {dataset: {ceo: 'lab'}}});
const tag = main.innerHTML.match(new RegExp(`<button\\\\b[^>]*\\\\bdata-talk="${given.kind}"[^>]*>`))[0];
const dataset = Object.fromEntries([...tag.matchAll(/\\bdata-([a-z-]+)="([^"]*)"/g)].map(([, k, v]) => [k, v.replace(/&quot;/g, '"')
  .replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')]));
const before = calls.length, shown = main.innerHTML;
click({'aside[data-view] [data-talk]': {dataset, closest: sel => sel === 'aside[data-view]' ? {dataset: {view: 'lab'}} : null}});
await settle();
const said = main.innerHTML.match(/<div class="note" data-talk-said>([^<]*)<\\/div>/);
process.stdout.write(JSON.stringify({calls: calls.slice(before), said: said && said[1], still: main.innerHTML.includes('data-view="lab"'),
  before: shown.includes('data-talk-said')}));"""
WORDS = """const {model} = await import(%s), {plan} = await import(%s), talk = await import(%s);
const given = JSON.parse(process.argv[1]), sheet = plan(model(given.feed, given.now).ceos[0], '', false);
const unesc = v => v.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
process.stdout.write(JSON.stringify([...sheet.matchAll(/<button\\b[^>]*\\bdata-talk=[^>]*>/g)].map(m => Object.fromEntries(
  [...m[0].matchAll(/\\bdata-([a-z-]+)="([^"]*)"/g)].map(([, k, v]) => [k, unesc(v)]))).map(b => [b.talk, talk.message(b.talk, b)])
  .concat([['unknown', talk.message('send', {order: 'x'})]])));"""


def board(pick='Split it "in two"', host="lab-host"):
    now = int(time.time())
    at = datetime.fromtimestamp(now, timezone.utc).isoformat()
    one = dict(ceo="lab", host=host, time=at, last_tick=at, main="a" * 40, pace=dict(host=host, merged_7d=7), unreadable=[], on_top=[],
               wave=dict(orders=[]), status=dict(agents=[], rows=[dict(slug="106-held", state="waiting", since=at, question="Split?",
                                                                     pick=pick, why_yours="The intent names no size", held="orders/106-held.md", also=[])]),
               maps=[dict(intent="intents/live.md", title="The <live> intent", open=True, words="Outcome: x.\n", scope=dict(signed=2, added=0, cut=0),
                          stages=[dict(title="Building", state="running", proven="none", proof=[], orders=[dict(number="106", title="Held", state="held")]),
                                  dict(title="Wave 2: awaiting the owner's yes", state="ahead", proven="none", proof=[],
                                       orders=[dict(number="108", title="Later", state="not filed")])])])
    return dict(dir="", files=[dict(name="lab.json", modified=now, text=json.dumps(one))]), now * 1000


@unittest.skipUnless(RUSTC and NODE, "rustc and node are needed: the app's commands are Rust, its pages run in Node")
class Chat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory()
        cls.work = Path(cls.scratch.name)
        root = cls.work / "try.rs"
        root.write_text(TRY % (json.dumps(str(SRC / "feed.rs")), json.dumps(str(SRC / "chat.rs"))))
        built = subprocess.run([RUSTC, "--edition", "2021", "-A", "warnings", "-o", str(cls.work / "try"), str(root)],
                               capture_output=True, text=True, timeout=600)
        assert built.returncode == 0, built.stderr[-1500:]

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name)
        self.fake, self.home = self.tmp / "fake", self.tmp / "ceo-home"
        self.fake.mkdir()
        self.home.mkdir()
        for name, body in (("herdr", HERDR), ("pbcopy", '#!/bin/sh\ncat > "$COPIED"\n')):
            (self.fake / name).write_text(body)
            (self.fake / name).chmod(0o755)
        row = lambda name, state: f"{name:<16} {state:<8} /srv/sessions/{name}\n"
        (self.fake / "sessions.txt").write_text("name             status   directory\n" + row("default", "running")
                                                + row("ceo-alpha", "running") + row("ceo-off", "stopped") + row("ceo-broken", "running"))
        agent = lambda kind, cwd, term: dict(agent=kind, agent_status="idle", cwd=cwd, pane_id="w1:p1", terminal_id=term)
        (self.fake / "ceo-alpha.json").write_text(json.dumps({"result": {"agents": [
            agent("codex", "/srv/owner/dev/lab-project", "term_a0"), agent("claude", "/srv/owner/dev/lab-project", "term_a1")]}}))
        (self.home / "fleet.json").write_text(json.dumps({"ceos": [dict(name="lab", host="lab-host", folder="~/dev/lab-project")]}))
        self.calls = self.tmp / "calls"
        self.env = dict(os.environ, CALLS=str(self.calls), FAKE=str(self.fake), COPIED=str(self.tmp / "copied"),
                        HERDR_SESSION="ceo-the-callers", HERDR_PANE_ID="w9:p9", HERDR_SOCKET_PATH="/nowhere")

    def rust(self, *args, **env):
        """What the app's command printed, and each herdr call it made, as herdr saw it."""
        self.calls.unlink(missing_ok=True)
        out = subprocess.run([str(self.work / "try"), *args], env={**self.env, **env}, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        made = [line.split("\x1f") for line in self.calls.read_text().splitlines()] if self.calls.exists() else []
        return out.stdout, made

    def press(self, kind, answers, feed=None):
        """view.js's own press of lab's kind button, invoke answering from answers: the invokes it made and what it said."""
        feed = feed or board()[0]
        js = PRESS % json.dumps((UI / "view.js").as_uri())
        done = subprocess.run([NODE, "--input-type=module", "-e", js, "--", json.dumps(dict(kind=kind, answers={
            "feed": dict(value=json.dumps(feed)), **answers}))], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        seen = json.loads(done.stdout)
        self.assertTrue(seen["still"], "the press closed the sheet")
        self.assertFalse(seen["before"], "the sheet says something before any press")
        return seen["calls"], seen["said"]

    def test_a_press_types_the_message_in_the_ceos_chat_and_never_sends_it(self):
        herdr = str(self.fake / "herdr")
        panes, made = self.rust("panes", herdr, str(self.home))
        self.assertEqual(made, [["HERDR_SESSION=unset", "session", "list"]] + [
            ["HERDR_SESSION=unset", "--session", name, "agent", "list"] for name in ("ceo-alpha", "ceo-broken")])
        read = json.loads(panes)
        self.assertEqual(read["fleet"], (self.home / "fleet.json").read_text())
        self.assertEqual(read["sessions"][0], {"session": "ceo-alpha", "agents": (self.fake / "ceo-alpha.json").read_text()})
        self.assertEqual((read["sessions"][1]["session"], read["sessions"][1]["error"][:25], read["error"]),
                         ("ceo-broken", "herdr agent list exited 1", ""))  # cat finds no ceo-broken.json
        text = 'About order 106-held: I take your pick, "Split it "in two"". Go ahead.'
        calls, said = self.press("take", {"chat_panes": dict(value=panes), "chat_type": {}})
        self.assertEqual(calls, [["chat_panes", None], ["chat_type", dict(session="ceo-alpha", target="term_a1", text=text)]])
        self.assertEqual(said, "Typed in the lab CEO&#39;s chat (ceo-alpha), not sent: go to it and press Enter.")
        line = 'About order 106-held: I take your pick, "Split $HOME `id` it". Go ahead.'
        self.assertEqual(self.rust("type", herdr, "ceo-alpha", "term_a1", line), ("ok", [
            ["HERDR_SESSION=unset", "--session", "ceo-alpha", "agent", "focus", "term_a1"],
            ["HERDR_SESSION=unset", "--session", "ceo-alpha", "agent", "send", "term_a1", line]]))
        for session, target, text in (("ceo-alpha", "term_a1", "two\nlines"), ("ceo-alpha", "term_a1", "ends\r"),
                                      ("ceo-alpha", "term_a1", "next\u0085line"), ("ceo-alpha", "term_a1", "an \x1b escape"),
                                      ("ceo-alpha", "term_a1", ""), ("ceo-alpha", "term_a1", "--help"), ("default", "term_a1", "hi"),
                                      ("ceo-", "term_a1", "hi"), ("ceo-../x", "term_a1", "hi"), ("ceo-a b", "term_a1", "hi"),
                                      ("ceo-alpha", "term a1; x", "hi"), ("ceo-alpha", "--all", "hi"), ("ceo-alpha", "", "hi")):
            said, made = self.rust("type", herdr, session, target, text)
            self.assertEqual((said[:8], made), ("refused:", []), (session, target, text))
        said, made = self.rust("type", herdr, "ceo-alpha", "term_a1", "hi", SEND_EXIT="3")
        self.assertEqual((said, len(made)), ("refused: herdr agent focus exited 3", 1))

    def test_a_chat_not_open_on_this_mac_gets_the_message_copied_and_says_where_the_ceo_is(self):
        gone, made = self.rust("panes", str(self.fake / "no-herdr"), str(self.tmp / "nowhere"))
        self.assertEqual((json.loads(gone)["fleet"], json.loads(gone)["sessions"], made), (None, [], []))
        self.assertIn("herdr is not at", json.loads(gone)["error"])
        (self.home / "fleet.json").write_text(json.dumps({"ceos": [dict(name="lab", host="lab-host", folder="~/dev/elsewhere")]}))
        panes, _ = self.rust("panes", str(self.fake / "herdr"), str(self.home))
        text = "About order 106-held: what do you need from me here, in one line, and what is your pick?"
        calls, said = self.press("talk", {"chat_panes": dict(value=panes), "chat_copy": {}})
        self.assertEqual(calls, [["chat_panes", None], ["chat_copy", dict(text=text)]])
        self.assertEqual(said, "The lab CEO&#39;s chat is not open on this Mac; lab runs on lab-host. The message is copied: "
                               "paste it in its chat and press Enter.")
        calls, said = self.press("talk", {"chat_panes": dict(value=panes), "chat_copy": dict(error="pbcopy exited 1.")}, board(host="mac")[0])
        self.assertEqual(said, "The lab CEO&#39;s chat is not open on this Mac. The message is copied: paste it in its chat and press "
                               "Enter. Could not copy it either: pbcopy exited 1.")
        calls, said = self.press("talk", {"chat_panes": dict(value=gone), "chat_copy": {}})
        self.assertEqual([call[0] for call in calls], ["chat_panes", "chat_copy"])
        self.assertRegex(said, r"^Could not type in the lab CEO&#39;s chat: herdr is not at .*herdr\. The message is copied: "
                               r"paste it there and press Enter\.$")
        (self.home / "fleet.json").write_text(json.dumps({"ceos": [dict(name="lab", host="lab-host", folder="~/dev/lab-project")]}))
        panes, _ = self.rust("panes", str(self.fake / "herdr"), str(self.home))
        calls, said = self.press("talk", {"chat_panes": dict(value=panes), "chat_type": dict(error="herdr agent send exited 1"),
                                          "chat_copy": {}})
        self.assertEqual([call[0] for call in calls], ["chat_panes", "chat_type", "chat_copy"])
        self.assertEqual(said, "Could not type in the lab CEO&#39;s chat: herdr agent send exited 1. The message is copied: paste it "
                               "there and press Enter.")
        said, _ = self.rust("copy", str(self.fake / "pbcopy"), "From the sheet: «x» $HOME")
        self.assertEqual((said, (self.tmp / "copied").read_text()), ("ok", "From the sheet: «x» $HOME"))
        self.assertTrue(self.rust("copy", str(self.fake / "no-pbcopy"), "x")[0].startswith("refused: "))

    def test_each_button_words_its_message_from_what_the_sheet_shows(self):
        feed, now = board(pick="Split\nit, \"twice\"\u2028now")
        js = WORDS % tuple(json.dumps((UI / name).as_uri()) for name in ("model.js", "plan.js", "talk.js"))
        done = subprocess.run([NODE, "--input-type=module", "-e", js, "--", json.dumps(dict(feed=feed, now=now))],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(map(tuple, json.loads(done.stdout))), sorted([
            ("ceo", "From the sheet: "),
            ("talk", "About order 106-held: what do you need from me here, in one line, and what is your pick?"),
            ("take", 'About order 106-held: I take your pick, "Split it, "twice" now". Go ahead.'),
            ("mine", "About order 106-held: why does the signed intent not settle this, so that you cannot decide it yourself?"),
            ("agree", "About the stage \"Wave 2: awaiting the owner's yes\": I agree, build it."),
            ("first", "About the stage \"Wave 2: awaiting the owner's yes\": before I agree, walk me through it."),
            ("intent", 'About the intent "The <live> intent": '), ("unknown", "")]))


if __name__ == "__main__":
    unittest.main()
