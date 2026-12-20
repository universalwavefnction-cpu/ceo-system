"""The app's line to a CEO (order 855): app/ui/tell.js in Node, tools/reach.py's `tell` and `thread` against a scratch
fleet, a stand-in ssh and a stand-in python standing in for ceo.py, and app/src-tauri/src/tell.rs built by rustc alone
against a stand-in python. The page itself, and the real `ceo.py tell` behind it, are proven by the order's own check in
Chromium; `ceo.py tell --detach` and `--show` are tested in test_tell.py."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_app_delete

ROOT = Path(__file__).resolve().parent
REACH = ROOT / "tools" / "reach.py"
KERNEL = ROOT / "ceo.py"  # what tools/fleet.py runs for a local entry
NODE, RUSTC = shutil.which("node"), test_app_delete.RUSTC
PYTHON = """#!{python}
import json, os, sys
with open({record!r}, "a") as f:
    f.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd(), "home": os.environ.get("CEO_HOME")}}) + "\\n")
sys.stdout.write({out!r}); sys.stderr.write({err!r}); sys.exit({code})
"""


def stand_in(path, record, out="", err="", code=0):
    """An executable standing in for python: it records its argv, its folder and CEO_HOME, says out and err, exits code."""
    path.write_text(PYTHON.format(python=sys.executable, record=str(record), out=out, err=err, code=code))
    path.chmod(0o755)
    return path


def ran(record):
    return [json.loads(line) for line in record.read_text().splitlines()] if record.exists() else []


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class Page(unittest.TestCase):
    M = """const ceo = (name, staff = []) => ({name, staff});
const m = {ceos: [ceo("north"), ceo("kernel", ["watch", "-bad", "night.shift"]), ceo("orchard")], unreadable: []};"""

    def node(self, script):
        done = subprocess.run([NODE, "--input-type=module", "-e", f'import * as t from {json.dumps((ROOT / "app/ui/tell.js").as_uri())};\n'
                               f"{self.M}\nprocess.stdout.write(JSON.stringify(await (async () => {{ {script} }})()));"],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_line_goes_to_the_open_rows_ceo_else_kernels_else_the_first_rows_and_a_pick_wins(self):
        got = self.node("""const first = {ceos: [ceo("north"), ceo("orchard")], unreadable: []};
return [t.home(m, new Set()), t.home(m, new Set(["orchard"])), t.home(m, new Set(["orchard", "north"])), t.home(m, new Set(["gone"])),
  t.home(first, new Set()), t.home({ceos: [], unreadable: []}, new Set()), t.target(m, new Set(["orchard"]), {ceo: "north", to: "watch"}),
  t.chip(t.target(m, new Set(["orchard"]), null)), t.chip({ceo: "kernel", to: "watch"}), t.line({ceos: [], unreadable: []}, new Set(), {menu: false})];""")
        self.assertEqual(got, ["kernel", "orchard", "north", "kernel", "north", None, {"ceo": "north", "to": "watch"},
                               "to orchard's CEO", "to the watch", ""])

    def test_the_chooser_lists_this_ceo_its_staff_then_the_other_ceos_with_the_target_checked(self):
        got = self.node("""const list = (open, pick, staff) => t.choices(m, new Set(open), t.target(m, new Set(open), pick), staff)
  .map(c => typeof c === "string" ? c : [c.text, c.ceo, c.to, c.on]);
return [list([], null, ["watch", "night-shift"]), list(["north"], {ceo: "kernel", to: "watch"}, []),
  t.choices({ceos: [ceo("solo")], unreadable: []}, new Set(), {ceo: "solo", to: null})];""")
        self.assertEqual(got[0], [["kernel's CEO", "kernel", None, True], "Its staff", ["Watch", "kernel", "watch", False],
                                  ["Night-shift", "kernel", "night-shift", False], "Other CEOs",
                                  ["north's CEO", "north", None, False], ["orchard's CEO", "orchard", None, False]])
        self.assertEqual(got[1], [["north's CEO", "north", None, False], "Other CEOs", ["kernel's CEO", "kernel", None, False],
                                  ["orchard's CEO", "orchard", None, False]])
        self.assertEqual(got[2], [{"ceo": "solo", "to": None, "text": "solo's CEO", "on": True}])

    def test_the_line_draws_the_chip_the_field_and_one_send_button_and_the_chooser_only_while_open(self):
        shut, open_ = self.node("""return [false, true].map(menu => t.line(m, new Set(), {pick: {ceo: "kernel", to: "watch"}, menu, thread: null},
  {names: ["watch"], crew: "", members: ""}));""")
        self.assertIn('<button type="button" class="to" aria-expanded="false">to the watch <i>▾</i></button>', shut)
        self.assertIn('placeholder="One line"', shut)
        self.assertEqual(shut.count("<button"), 2)
        self.assertIn('<button type="button" class="kbd" aria-label="Send">⏎</button>', shut)
        self.assertNotIn("chooser", shut)
        self.assertNotIn('class="talk"', shut)
        self.assertIn('<div class="chooser" role="menu">', open_)
        self.assertIn('role="menuitemradio" aria-checked="true" data-ceo="kernel" data-member="watch"><span class="cic"></span><span class="cl">Watch</span><i>✓</i>',
                      open_)
        self.assertIn('<div class="cg">Its staff</div>', open_)

    def test_a_thread_awake_and_asleep_and_received_until_an_answer_follows_his_newest_line(self):
        got = self.node("""const file = (awake, ...lines) => t.thread(JSON.stringify({id: 1, to: null, awake, lines: lines.map(([who, text]) =>
  ({who, text, at: "2026-12-19T10:00:00+00:00"}))}));
const th = (more) => t.talk({id: "1", file: null, mine: [], busy: false, failed: null, ...more});
return [th({file: file(true, ["owner", "a"], ["ceo", "b"]), mine: ["a"]}), th({file: file(false, ["owner", "a"]), mine: ["a"]}),
  th({file: file(false, ["owner", "a"], ["ceo", "b"], ["owner", "c"])}), th({file: file(false, ["owner", "a"]), mine: ["a"], busy: true}),
  th({id: null, mine: ["a"], busy: true}), th({file: file(false, ["owner", "a"], ["ceo", "b"]), mine: ["a", "c"], busy: true}),
  th({id: null, failed: {text: "hello", why: "exited 2: orchard is not in fleet.json"}}),
  th({file: file(false, ["owner", "a"], ["watch", "Checked:\\nall fine"])})];""")
        awake, asleep, again, busy, sending, follow, failed, member = got
        self.assertIn('<span class="who"><i></i>CEO · awake in its chat</span>', awake)
        self.assertIn('<span class="who" data-asleep><i></i>CEO · asleep, the watch has the eye</span>', asleep)
        self.assertEqual([one.count('class="rcv"') for one in got], [0, 1, 1, 0, 0, 0, 0, 0])
        self.assertEqual(awake.count('class="me"'), 1)
        self.assertIn('<div class="it"><b>CEO</b><span>b</span></div>', awake)
        self.assertNotIn("who", sending)
        self.assertEqual((sending.count('class="me"'), follow.count('class="me"')), (1, 2))
        self.assertLess(follow.index("<span>b</span>"), follow.rindex('<div class="me">c</div>'))
        self.assertIn('<div class="me">hello</div><div class="terr">exited 2: orchard is not in fleet.json</div>', failed)
        self.assertIn('<div class="it"><b>watch</b><span>Checked:\nall fine</span></div>', member)

    def test_names_and_texts_are_escaped_and_a_malformed_thread_is_drawn_as_nothing(self):
        got = self.node("""const bad = ['nope', '[]', 'null', '{"awake": 1, "lines": []}', '{"awake": true, "lines": [{"who": "owner"}]}',
  '{"awake": true, "lines": [{"who": "", "text": "x"}]}', '{"awake": true, "lines": [null]}', '{"awake": true}'].map(t.thread);
const evil = '<b>&"x</b>', file = t.thread(JSON.stringify({awake: false, lines: [{who: "owner", text: evil}, {who: evil, text: evil}]}));
return [bad, t.talk({id: "1", file: null, mine: [], busy: false, failed: null}),
  t.talk({id: "1", file, mine: [], busy: false, failed: {text: evil, why: evil}}),
  t.line({ceos: [{name: evil, staff: []}], unreadable: []}, new Set(), {pick: null, menu: true, thread: null})];""")
        self.assertEqual(got[0], [None] * 8)
        self.assertEqual(got[1], '<div class="talk"><div class="thread"></div></div>')
        for html in got[2:]:
            self.assertNotIn('<b>&"x', html)
            self.assertIn("&lt;b&gt;&amp;&quot;x&lt;/b&gt;", html)

    def test_with_no_kernel_file_the_line_goes_to_the_columns_first_row_never_a_folded_ceo(self):
        got = self.node(f"""const {{model}} = await import({json.dumps((ROOT / "app/ui/model.js").as_uri())});
const {{calm}} = await import({json.dumps((ROOT / "app/ui/calm.js").as_uri())});
const now = Date.now(), at = new Date(now).toISOString(), i = (merged, planned) => ({{intent: "intents/a.md", title: "A",
  state: "building", built: 1, total: 2, merged, planned}});
const book = (...intents) => ({{percent: 50, intents, needs: [], says: null}});
const file = (name, b) => ({{name: name + ".json", text: JSON.stringify({{ceo: name, book: b, time: at, last_tick: at,
  status: {{rows: [], agents: []}}, wave: {{}}}})}});
const board = (...files) => model({{files}}, now), ui = {{open: new Set(), lanes: new Set(), olds: false}};
const first = b => calm(b, now, ui).match(/class="pr" data-proj="([^"]+)"/)?.[1] ?? null;
const four = board(file("alpha", null), file("beta", book(i(2, 2))), file("gamma", book(i(1, 3))), file("delta", book(i(0, 4))));
const folded = board(file("alpha", null), file("beta", book(i(2, 2))));
const kernel = board(file("gamma", book(i(1, 3))), file("kernel", null));
return [first(four), t.target(four, new Set(), null).ceo, t.home(four, new Set(["delta"])), t.home(four, new Set(["beta"])),
  first(folded), t.home(folded, new Set()), first(kernel), t.home(kernel, new Set()),
  t.choices(four, new Set(), t.target(four, new Set(), null))[0]];""")
        self.assertEqual(got, ["gamma", "gamma", "delta", "beta", None, "alpha", "gamma", "kernel",
                               {"ceo": "gamma", "to": None, "text": "gamma's CEO", "on": True}])


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class Board(unittest.TestCase):
    """The chooser read from the status file `ceo.py board` writes, as the app is fed it."""
    def test_the_chooser_lists_the_members_ceo_py_staff_lists_the_watch_first(self):
        import test_tell
        case = test_tell.Told()
        case.setUp()
        self.addCleanup(case.doCleanups)
        with (case.repo / "ceo.toml").open("a") as out:
            out.write('\n[staff.watch]\ntrade = "checker"\ncommand = "true"\n[staff.night-shift]\ntrade = "night reader"\n'
                      'command = "true"\nevery = "2h"\n[staff.mute]\ntrade = "silent"\n[staff.Loud]\ntrade = "x"\ncommand = "true"\n')
        ceo = lambda *args: subprocess.run([sys.executable, "-B", str(KERNEL), *args], cwd=case.repo, env=case.env, capture_output=True,
                                           text=True, timeout=300)
        listed = ceo("staff", "--json").stdout
        self.assertEqual({one["name"] for one in json.loads(listed) if one["refused"]}, {"mute", "Loud"})
        status = ceo("board", "--name", "shop")
        self.assertEqual(status.returncode, 0, status.stderr)
        done = subprocess.run([NODE, "--input-type=module", "-e", f"""import {{readFileSync}} from "node:fs";
import {{model}} from {json.dumps((ROOT / "app/ui/model.js").as_uri())};
import {{choices, target}} from {json.dumps((ROOT / "app/ui/tell.js").as_uri())};
import {{members}} from {json.dumps((ROOT / "app/ui/staff.js").as_uri())};
const m = model({{files: [{{name: "shop.json", text: readFileSync(0, "utf8")}}]}}, Date.now()), staff = members({json.dumps(listed)}).map(one => one.name);
console.log(JSON.stringify(choices(m, new Set(), target(m, new Set(), null), staff).map(one => typeof one === "string" ? one : one.text)));"""],
                              input=status.stdout, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), ["shop's CEO", "Its staff", "Watch", "Loud", "Mute", "Night-shift"])


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class Queue(unittest.TestCase):
    """app/ui/view.js in Node, its page stood in for: what Enter sends while a line before it is on its way."""
    PAGE = """const handlers = {}, sent = [], input = {value: "", matches: q => q === ".give input"}, waits = [];
globalThis.document = {addEventListener(name, fn) { (handlers[name] ??= []).push(fn); }, getElementById() { return {}; },
  querySelector(q) { return q === ".give input" ? input : q === "#main .col" ? {insertAdjacentHTML() {}, classList: {toggle() {}}} : null; }};
const board = {files: [{name: "kernel.json", text: JSON.stringify({ceo: "kernel", status: {}, wave: {}})}]};
globalThis.window = {addEventListener() {}, __TAURI__: {core: {invoke(name, args) {
  if (name === "feed") return Promise.resolve(JSON.stringify(board));
  if (name === "staff") return Promise.resolve("[]");
  if (name === "tell_thread") return new Promise(() => {});
  sent.push(args);
  return new Promise((ok, no) => waits.push({ok, no}));
}}}};
globalThis.setInterval = globalThis.setTimeout = () => 0;
await import(%s);
const turn = () => new Promise(setImmediate);
const submit = value => { input.value = value; for (const fn of handlers.input) fn({target: input});
  for (const fn of handlers.keydown) fn({key: "Enter", target: input}); };
await turn();
"""

    def page(self, script):
        done = subprocess.run([NODE, "--input-type=module", "-e", self.PAGE % json.dumps((ROOT / "app/ui/view.js").as_uri()) + script +
                               "\nprocess.stdout.write(JSON.stringify({sent: sent.map(a => [a.thread, a.line]), field: input.value}));"],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_lines_sent_while_one_is_on_its_way_follow_it_in_order_on_its_thread(self):
        got = self.page("""submit("first"); await turn(); submit("second"); submit("third"); await turn();
const before = sent.length; waits[0].ok("ceo: kept\\n12\\n"); await turn(); await turn();
submit("fourth"); await turn(); waits[1].ok("13\\n"); await turn(); waits[2].ok("14\\n"); await turn(); await turn();
if (before !== 1) throw new Error(`sent ${before} lines before the first was received`);""")
        self.assertEqual(got, {"sent": [[None, "first"], ["12", "second"], ["12", "third"], ["12", "fourth"]], "field": ""})

    def test_a_failed_line_brings_it_and_every_line_behind_it_back_to_the_field_and_sends_none_of_them(self):
        got = self.page("""submit("first"); await turn(); submit("second"); await turn();
waits[0].no("exited 2: orchard is not in fleet.json"); await turn(); await turn();""")
        self.assertEqual(got, {"sent": [[None, "first"]], "field": "first second"})


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class Kept(unittest.TestCase):
    """app/ui/view.js in Node: an open conversation outlives a read of the board, and what he sent outlives his switching away."""
    PAGE = """const handlers = {}, sent = [], waits = [], main = {}, input = {value: "", matches: q => q === ".give input"};
let markup = "", refresh;
globalThis.document = {addEventListener(name, fn) { (handlers[name] ??= []).push(fn); }, getElementById() { return main; },
  querySelector(q) { return q === ".give input" ? input : q === "#main .col" ? {insertAdjacentHTML(_, html) { markup = html; }, classList: {toggle() {}}} : null; }};
const at = new Date().toISOString(), file = (ceo, merged, planned) => ({name: ceo + ".json", text: JSON.stringify({ceo, time: at, last_tick: at,
  status: {rows: [], agents: []}, wave: {}, book: merged === null ? null : {percent: 50, needs: [], says: null, intents: [{intent: "intents/a.md",
  title: "A", state: merged === planned ? "built" : "building", built: 1, total: 2, merged, planned}]}})});
let board = {files: %s};
const answers = {};  // each CEO's thread as read back: none answered unless a test says so
globalThis.window = {addEventListener() {}, __TAURI__: {core: {invoke(name, args) {
  if (name === "feed") return Promise.resolve(JSON.stringify(board));
  if (name === "staff") return Promise.resolve("[]");
  if (name === "tell_thread") return Promise.resolve(JSON.stringify({id: 5, to: null, awake: false, lines: answers[args.ceo] ?? []}));
  sent.push(args);
  return new Promise((ok, no) => waits.push({ok, no}));
}}}};
globalThis.setInterval = fn => { refresh = fn; };
globalThis.setTimeout = () => 0;
await import(%s);
const turn = () => new Promise(setImmediate);
const submit = value => { input.value = value; for (const fn of handlers.input) fn({target: input});
  for (const fn of handlers.keydown) fn({key: "Enter", target: input}); };
const row = proj => { const button = {matches: q => q === ".pr", dataset: {proj}};
  for (const fn of handlers.click) fn({target: {closest: q => (q === "button" ? button : null)}}); };
const chip = () => markup.match(/class="to"[^>]*>([^<]*)/)[1].trim().replace(/&#39;/g, "'");
await turn();
"""

    def page(self, files, script):
        done = subprocess.run([NODE, "--input-type=module", "-e", self.PAGE % (files, json.dumps((ROOT / "app/ui/view.js").as_uri())) + script +
                               "\nprocess.stdout.write(JSON.stringify(out));"], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_board_read_that_reorders_the_column_keeps_the_open_thread_until_he_opens_another_row(self):
        got = self.page('[file("alpha", 1, 3), file("beta", 2, 3)]', """const out = [chip()];
submit("Is alpha ready?"); await turn(); waits[0].ok("9\\n"); await turn();
board = {files: [file("alpha", 3, 3), file("beta", 2, 3), file("gamma", 0, 4)]}; await refresh();
out.push(chip(), main.innerHTML.match(/class="pr" data-proj="([^"]+)"/)[1]);
submit("And its captions?"); await turn(); waits[1].ok("9\\n"); await turn();
row("gamma"); out.push(chip()); submit("Hello gamma"); await turn();
row("gamma"); out.push(chip(), sent.map(a => [a.ceo, a.thread, a.line]));""")
        self.assertEqual(got, ["to alpha's CEO", "to alpha's CEO", "beta", "to gamma's CEO", "to beta's CEO",
                               [["alpha", None, "Is alpha ready?"], ["alpha", "9", "And its captions?"], ["gamma", None, "Hello gamma"]]])

    def test_lines_left_on_their_way_when_he_opens_another_row_are_sent_or_given_back_when_he_returns(self):
        got = self.page('[file("kernel", null), file("north", 1, 3)]', """const out = [];
submit("first"); await turn(); submit("second"); submit("third"); row("north"); out.push(chip());
waits[0].ok("4\\n"); await turn(); submit("to north"); await turn(); waits[1].no("exited 1: ssh: Connection timed out"); await turn();
waits[2].ok("7\\n"); await turn(); out.push(input.value); row("north"); await turn();
out.push(chip(), input.value, markup.includes("second third"), markup.includes("exited 1: ssh: Connection timed out"),
  sent.map(a => [a.ceo, a.thread, a.line]));""")
        self.assertEqual(got, ["to north's CEO", "", "to kernel's CEO", "second third", True, True,
                               [["kernel", None, "first"], ["kernel", "4", "second"], ["north", None, "to north"]]])

    def test_a_complete_conversation_he_leaves_by_another_row_is_closed_and_an_unanswered_one_is_kept(self):
        got = self.page('[file("kernel", null), file("north", 1, 3)]', """const out = [];
answers.kernel = [{who: "owner", text: "Are the captions ready?"}, {who: "ceo", text: "They are ready."}];
submit("Are the captions ready?"); await turn(); waits[0].ok("4\\n"); await turn(); await turn();
out.push(markup.includes("They are ready."));
row("north"); submit("Is the search ready?"); await turn(); waits[1].ok("8\\n"); await turn(); await turn();
row("north"); out.push(chip(), markup.includes("They are ready.")); submit("When is the next release?"); await turn();
waits[2].ok("11\\n"); await turn(); row("north"); submit("And the new list?"); await turn();
out.push(sent.map(a => [a.ceo, a.thread, a.line]));""")
        self.assertEqual(got, [True, "to kernel's CEO", False, [["kernel", None, "Are the captions ready?"], ["north", None, "Is the search ready?"],
                                                                ["kernel", None, "When is the next release?"], ["north", "8", "And the new list?"]]])


    def test_a_conversation_with_an_earlier_line_unanswered_is_kept_though_its_newest_line_is_answered(self):
        got = self.page('[file("kernel", null), file("north", 1, 3)]', """const out = [], timers = [];
globalThis.setTimeout = fn => timers.push(fn);
const lines = (...said) => said.map(([who, text]) => ({who, text}));
answers.kernel = lines(["owner", "first"], ["ceo", "Noted."], ["owner", "second"], ["owner", "third"], ["ceo", "At noon."]);
submit("first"); await turn(); waits[0].ok("4\\n"); await turn(); submit("second"); await turn(); waits[1].ok("5\\n"); await turn();
submit("third"); await turn(); waits[2].ok("6\\n"); await turn(); await turn();
out.push(markup.includes("At noon."));
row("north"); out.push(chip(), markup.includes("At noon."));
for (const fn of timers.splice(0)) fn();  // the left thread's next read comes due while another is shown
answers.kernel = lines(["owner", "first"], ["ceo", "Noted."], ["owner", "second"], ["ceo", "It has finished."], ["owner", "third"], ["ceo", "At noon."]);
row("north"); await turn(); await turn();
out.push(chip(), markup.includes("It has finished."), markup.includes("At noon."));
submit("Thanks."); await turn();
out.push(sent.map(a => [a.ceo, a.thread, a.line]));""")
        self.assertEqual(got, [True, "to north's CEO", False, "to kernel's CEO", True, True,
                               [["kernel", None, "first"], ["kernel", "4", "second"], ["kernel", "4", "third"], ["kernel", "4", "Thanks."]]])

class Reach(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.work, True)
        bins, self.record, self.ssh_log = self.work / "bin", self.work / "argv.jsonl", self.work / "ssh.log"
        for one in ("harbor", "far", bins):
            (self.work / one).mkdir()
        (bins / "ssh").write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {shlex.quote(str(self.ssh_log))}\nfor last; do :; done\nexec sh -c "$last"\n')
        (bins / "ssh").chmod(0o755)
        self.env = {**os.environ, "CEO_HOME": str(self.work), "PATH": f"{bins}{os.pathsep}{os.environ['PATH']}"}
        self.stand_in()

    def stand_in(self, **said):
        python = stand_in(self.work / "python", self.record, **said)
        (self.work / "fleet.json").write_text(json.dumps({"timeout": 30, "ceos": [
            dict(name="harbor", host="here", folder=str(self.work / "harbor"), python=str(python)),
            dict(name="far", host="far", folder=str(self.work / "far"), ssh="far.test", kernel="/k/ceo.py", python=str(python))]}))

    def reach(self, *args):
        return subprocess.run([sys.executable, "-B", str(REACH), *args], env=self.env, capture_output=True, text=True, timeout=60,
                              stdin=subprocess.DEVNULL)

    def test_a_line_here_runs_this_kernels_ceo_py_tell_detached_in_the_projects_folder(self):
        self.stand_in(out="ceo: noted\n7\n")
        done = self.reach("tell", "harbor", "--", "why was 793 cut?")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "ceo: noted\n7\n", ""))
        done = self.reach("tell", "harbor", "--thread", "7", "--", "-and again")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(ran(self.record), [
            {"argv": [str(KERNEL), "tell", "--detach", "--", "why was 793 cut?"], "cwd": str(self.work / "harbor"), "home": str(self.work)},
            {"argv": [str(KERNEL), "tell", "--detach", "--thread", "7", "--", "-and again"],
             "cwd": str(self.work / "harbor"), "home": str(self.work)}])
        self.assertFalse(self.ssh_log.exists())

    def test_a_line_over_ssh_is_quoted_whole_and_reaches_ceo_py_as_written(self):
        line = "it's; $(touch pwned) `touch pwned` \"x\" \\ * ~"
        done = self.reach("tell", "far", "--thread", "3", "--", line)
        self.assertEqual(done.returncode, 0, done.stderr)
        there = f"cd {self.work / 'far'} && {self.work / 'python'} /k/ceo.py tell --detach --thread 3 -- {shlex.quote(line)}"
        self.assertEqual(self.ssh_log.read_text(), f"-o BatchMode=yes -o ConnectTimeout=10 far.test {there}\n")
        self.assertEqual([one["argv"] for one in ran(self.record)], [["/k/ceo.py", "tell", "--detach", "--thread", "3", "--", line]])
        self.assertEqual(list(self.work.rglob("pwned")), [])

    def test_a_thread_is_read_here_and_over_ssh_and_printed_as_it_was(self):
        self.stand_in(out='{"id": 3, "lines": []}\n')
        for name in ("harbor", "far"):
            done = self.reach("thread", name, "3")
            self.assertEqual((done.returncode, done.stdout), (0, '{"id": 3, "lines": []}\n'), done.stderr)
        self.assertEqual([one["argv"] for one in ran(self.record)], [[str(KERNEL), "tell", "--show", "3"], ["/k/ceo.py", "tell", "--show", "3"]])
        self.assertTrue(self.ssh_log.read_text().endswith(f"cd {self.work / 'far'} && {self.work / 'python'} /k/ceo.py tell --show 3\n"))

    def test_a_failed_run_exits_1_with_why(self):
        self.stand_in(out="", err="ceo: refused: no line told here carries the thread 9.\n", code=2)
        done = self.reach("tell", "harbor", "--thread", "9", "--", "x")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertEqual(done.stderr, "reach: exited 2: ceo: refused: no line told here carries the thread 9.\n")

    def test_each_refusal_exits_2_with_one_line_and_runs_nothing(self):
        for args, said in ((["tell", "orchard", "--", "hi"], f"orchard is not in {self.work / 'fleet.json'}"),
                           (["thread", "orchard", "1"], f"orchard is not in {self.work / 'fleet.json'}"),
                           (["tell", "harbor", "--", ""], "a line holds"), (["tell", "harbor", "--", "  "], "a line holds"),
                           (["tell", "harbor", "--", "one\ntwo"], "a line holds"), (["tell", "harbor", "--", "a\x7fb"], "a line holds"),
                           (["tell", "harbor", "--", "a b"], "a line holds"), (["tell", "harbor", "--", "x" * 2001], "a line holds"),
                           (["tell", "harbor", "--thread", "../x", "--", "hi"], "'../x' is no thread id"),
                           (["tell", "far", "--thread=-x", "--", "hi"], "'-x' is no thread id"), (["thread", "far", ".x"], "'.x' is no"),
                           (["thread", "harbor", "x" * 65], "is no thread id")):
            with self.subTest(args=args):
                done = self.reach(*args)
                self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1), done.stderr)
                self.assertIn(said, done.stderr)
                self.assertEqual((ran(self.record), self.ssh_log.exists()), ([], False))
        self.assertEqual(self.reach("tell", "harbor", "--", "x" * 2000).returncode, 0)


@unittest.skipUnless(RUSTC, "rustc is not installed, and tell.rs is built by it alone")
class Tell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp()).resolve()
        main = cls.work / "try.rs"
        main.write_text(f"#[path = {json.dumps(str(ROOT / 'app/src-tauri/src/tell.rs'))}] mod tell;\nuse std::path::Path;\n"
                        "fn main() { let a: Vec<String> = std::env::args().skip(1).collect();\n"
                        "  if a[0] == \"kernel\" { match tell::kernel(Path::new(&a[1])) { Ok(p) => println!(\"ok {}\", p.display()), "
                        "Err(w) => println!(\"err {w}\") } return; }\n"
                        "  let rest: Vec<&str> = a[2..].iter().map(String::as_str).collect();\n"
                        "  match tell::reach(Path::new(&a[0]), Path::new(&a[1]), &rest) { Ok(s) => print!(\"ok {s}\"), "
                        "Err(w) => println!(\"err {w}\") } }\n")
        built = subprocess.run([RUSTC[0], "--edition", "2021", "-o", str(cls.work / "try"), str(main)], env=RUSTC[1],
                               capture_output=True, text=True, timeout=900)
        assert built.returncode == 0, built.stderr[-1500:]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, True)

    def setUp(self):
        self.home, self.kernel = Path(tempfile.mkdtemp(dir=self.work)), Path(tempfile.mkdtemp(dir=self.work)) / "kernel copy"
        (self.kernel / "tools").mkdir(parents=True)
        (self.kernel / "tools" / "reach.py").write_text("")
        (self.home / "app-kernel").write_text(f"{self.kernel}\n")
        self.record = self.home / "argv.jsonl"

    def run_try(self, *args, **said):
        python = stand_in(self.home / "python", self.record, **said)
        env = {k: v for k, v in os.environ.items() if k != "CEO_HOME"}
        done = subprocess.run([str(self.work / "try"), str(python), str(self.home), *args], env=env, capture_output=True, text=True,
                              timeout=60)
        return done.stdout, ran(self.record)

    def test_a_call_passes_each_argument_alone_with_ceo_home_and_returns_what_it_printed(self):
        said, calls = self.run_try("tell", "kernel", "--thread", "3", "--", "it's $(x); y", out="ceo: kept\n4\n")
        self.assertEqual(said, "ok ceo: kept\n4\n")
        self.assertEqual(calls, [{"argv": [str(self.kernel / "tools" / "reach.py"), "tell", "kernel", "--thread", "3", "--", "it's $(x); y"],
                                  "cwd": os.getcwd(), "home": str(self.home)}])

    def test_a_failed_run_returns_its_last_stderr_line_with_its_exit(self):
        self.assertEqual(self.run_try("thread", "x", "1", out="o\n", err="first\nreach: exited 2: refused.\n\n", code=1)[0],
                         "err exited 1: reach: exited 2: refused.\n")
        self.assertEqual(self.run_try("thread", "x", "1", code=3)[0], "err exited 3\n")

    def test_the_kernel_is_the_absolute_path_in_app_kernel_whose_tools_reach_py_is_a_file(self):
        sentence = "err the app does not know its kernel: build it with tools/app.sh\n"
        found = lambda: subprocess.run([str(self.work / "try"), "kernel", str(self.home)], capture_output=True, text=True, timeout=60).stdout
        self.assertEqual(found(), f"ok {self.kernel}\n")
        for bad in ("", "kernel copy\n", f"{self.kernel.parent}\n", f"{self.kernel}\n\n/x\n"):
            (self.home / "app-kernel").write_text(bad)
            self.assertEqual(found(), sentence, bad)
        (self.home / "app-kernel").unlink()
        self.assertEqual(found(), sentence)
        self.assertEqual(self.run_try("tell", "k", "--", "x"), (sentence, []))


if __name__ == "__main__":
    unittest.main()
