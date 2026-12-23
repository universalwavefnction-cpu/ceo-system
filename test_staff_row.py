"""A project's staff in the app (order 937): app/ui/staff.js in Node, each row of the order's two tables, and
tools/reach.py's `staff` and `staff-run` against a scratch fleet, with a stand-in python for ceo.py here and a stand-in
ssh on PATH. The page itself, and the real `ceo.py staff` behind reach.py, are proven by the order's own check."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REACH = ROOT / "tools" / "reach.py"
NODE = shutil.which("node")
STAND_IN = """#!{python}
import json, os, sys
with open({record!r}, "a") as f:
    f.write(json.dumps([sys.argv[1:], os.getcwd()]) + "\\n")
sys.stdout.write(os.environ.get("SAY", "")); sys.stderr.write(os.environ.get("SAY_ERR", "")); sys.exit(int(os.environ.get("CODE", "0")))
"""


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class Page(unittest.TestCase):
    NOW = "Date.parse('2026-12-19T12:00:00Z')"

    def node(self, script):
        done = subprocess.run([NODE, "--input-type=module", "-e", f'import * as s from {json.dumps((ROOT / "app/ui/staff.js").as_uri())};\n'
                               f"const now = {self.NOW}, at = m => new Date(now - m * 60000).toISOString();\n"
                               f"process.stdout.write(JSON.stringify(await (async () => {{ {script} }})()));"],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_members_keep_named_objects_the_watch_first_and_anything_else_is_dropped(self):
        got = self.node("""const printed = JSON.stringify([{name: "courier"}, null, [], "x", {name: ""}, {name: 7}, {trade: "t"}, {name: "watch"},
  {name: "Odd <one>", refused: "bad"}]);
return [s.members(printed).map(one => one.name), s.members("[]"), s.members("{}"), s.members("nope"), s.members('{"name": "watch"}')];""")
        self.assertEqual(got, [["watch", "courier", "Odd <one>"], [], None, None, None])

    def test_the_open_members_chat_follows_the_first_row_of_the_table_that_holds(self):
        got = self.node("""const one = last => ({name: "researcher", last}), run = (pending = null, failed = null) => ({pending, failed});
const done = {line: "find three", start: at(30), end: at(20), exit: 0, result: "done · 3 sources", artifact: null};
return [s.chat(one(done), run("find two more")), s.chat({...one(done), working: new Date(Date.now() - 125000).toISOString()}, run()), s.chat(one(done), run()), s.chat(one(null), run()),
  s.chat(one(done), run(null, "another member is at work."))];""")
        self.assertEqual(got[:4], ['<div class="mchat"><div class="me">find two more</div><div class="rr"><span>sent</span></div></div>',
                                   '<div class="mchat"><div class="rr"><span>working · 2 min</span></div></div>',
                                   '<div class="mchat"><div class="me">find three</div><div class="rr"><span>done · 3 sources</span></div></div>',
                                   '<div class="mchat"><div class="rr"><span>no run yet</span></div></div>'])
        self.assertTrue(got[4].endswith('</span></div><div class="terr">another member is at work.</div></div>'), got[4])


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class View(unittest.TestCase):
    """app/ui/view.js in Node, its page stood in for: the open member and its line across a read of the board, the
    chooser's pick, and every line sent to a member, refused or not (the second case of each finding of 962's review)."""
    PAGE = """const handlers = {}, calls = [], runs = [], input = {value: "", matches: q => q === ".give input"};
let markup = "", refresh, files;
const column = {insertAdjacentHTML(_, html) { markup = html; }, classList: {toggle() {}}};
globalThis.document = {addEventListener(name, fn) { (handlers[name] ??= []).push(fn); }, getElementById() { return {}; },
  querySelector(q) { return q === "#main .give input" ? input : q === "#main .col" ? column : null; }};
const at = new Date().toISOString(), file = (ceo, merged) => ({name: ceo + ".json", text: JSON.stringify({ceo, time: at, last_tick: at,
  status: {rows: [], agents: []}, wave: {}, staff: STAFF[ceo], book: {percent: merged * 50, needs: [], says: null, intents: [{intent: "intents/work.md",
  title: "Work", state: merged === 2 ? "built" : "building", built: merged, total: 2, merged, planned: 2}]}})}), bare = (ceo, more) => ({name: ceo + ".json", text: JSON.stringify({ceo, status: {}, wave: {}, staff: STAFF[ceo], ...more})});
globalThis.window = {addEventListener() {}, __TAURI__: {core: {invoke(command, args) {
  calls.push([command, args]);
  if (command === "feed") return Promise.resolve(JSON.stringify({files}));
  if (command === "staff") return Promise.resolve(JSON.stringify(STAFF[args.ceo] ?? []));
  if (command === "tell_thread") return new Promise(() => {});
  return new Promise((ok, no) => runs.push({ok, no}));
}}}};
globalThis.setInterval = fn => { refresh = fn; };
globalThis.setTimeout = () => 0;
const turn = () => new Promise(setImmediate);
const dispatch = (name, event) => { for (const fn of handlers[name]) fn(event); };
const click = (selector, dataset = {}) => { const button = {dataset, matches: q => q === selector};
  dispatch("click", {target: {closest: q => (q === "button" || q.includes(selector) ? button : null)}}); };
const type = value => { input.value = value; dispatch("input", {target: input}); };
const enter = () => dispatch("keydown", {key: "Enter", target: input}), escape = () => dispatch("keydown", {key: "Escape", target: input, stopImmediatePropagation() {}});
const sent = command => calls.filter(([c]) => c === command).map(([, args]) => args);
const mate = (ceo, name) => click(".mate", {ceo, mate: name});  // a member pressed in its project
const crew = () => {  // the staff of the line's project, as the chooser lists it
  click(".to"); const names = [...markup.matchAll(/data-member="([^"]+)"/g)].map(m => m[1]); click(".to"); return names; };
"""

    def page(self, staff, files, script):
        done = subprocess.run([NODE, "--input-type=module", "-e", f"const STAFF = {json.dumps(staff)};\n" + self.PAGE + f"files = {files};\n"
                               f"await import({json.dumps((ROOT / 'app/ui/view.js').as_uri())});\nawait turn();\n"
                               f"process.stdout.write(JSON.stringify(await (async () => {{ {script} }})()));"],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_read_that_reorders_the_board_keeps_the_open_member_its_line_under_way_and_his_next_line_to_it(self):
        got = self.page({"alpha": [{"name": "watch"}], "beta": [{"name": "reviewer"}]}, '[file("alpha", 1), file("beta", 1)]', """
mate("alpha", "watch"); type("Check the build"); enter(); await turn();
files = [file("beta", 1), file("alpha", 2)]; await refresh(); await turn();
const kept = [markup.includes('class="mchat"'), markup.includes("<span>sent</span>"), crew()];
type("Check the captions"); enter(); await turn();
return [kept, sent("staff_run"), sent("tell")];""")
        self.assertEqual(got, [[True, True, ["watch"]], [{"ceo": "alpha", "name": "watch", "line": "Check the build"},
                                                        {"ceo": "alpha", "name": "watch", "line": "Check the captions"}], []])

    def test_a_read_that_reorders_the_board_keeps_the_ceo_his_draft_is_for(self):
        got = self.page({}, '[file("alpha", 1), file("beta", 1)]', """
type("Is the release ready?"); files = [file("beta", 1), file("alpha", 2)]; await refresh(); await turn();
const chip = /to (\\w+)(?:&#39;|')s CEO/.exec(markup)?.[1]; enter(); await turn();
return [chip, sent("tell").map(args => args.ceo)];""")
        self.assertEqual(got, ["alpha", ["alpha"]])

    def test_the_ceo_he_picks_brings_its_own_staff_to_the_crew_the_chooser_and_a_members_line(self):
        got = self.page({"kernel": [{"name": "courier"}], "north": [{"name": "poster"}, {"name": "watch"}]}, '[bare("kernel"), bare("north")]', """
click(".to"); click(".ch", {ceo: "north"}); await turn(); const picked = crew();
click(".to"); const chooser = [...markup.matchAll(/class="ch"[^>]*data-ceo="([^"]+)"(?: data-member="([^"]+)")?/g)].map(m => [m[1], m[2] ?? null]);
click(".ch", {ceo: "north", member: "poster"}); type("Post the notes"); enter(); await turn();
mate("north", "poster"); click(".to"); click(".ch", {ceo: "kernel"}); await turn();
return [picked, chooser, sent("staff_run"), crew(), sent("staff")];""")
        self.assertEqual(got, [["watch", "poster"], [["north", None], ["north", "watch"], ["north", "poster"], ["kernel", None]],
                               [{"ceo": "north", "name": "poster", "line": "Post the notes"}], ["courier"], []])

    def test_a_line_refused_after_he_closed_the_member_comes_back_when_he_opens_it_and_keeps_what_he_typed_since(self):
        got = self.page({"kernel": [{"name": "watch"}]}, '[bare("kernel")]', """
mate("kernel", "watch"); type("Check the build"); enter(); await turn(); escape();
runs[0].no("ceo: refused: another member is at work."); await turn(); const shut = input.value;
mate("kernel", "watch"); const reopened = input.value;
type(reopened + " now"); enter(); await turn(); type("and the notes");
runs[1].no("ceo: refused: another member is at work."); await turn();
return [shut, reopened, input.value, markup.includes('<div class="me">Check the build now</div><div class="terr">another member is at work.</div>')];""")
        self.assertEqual(got, ["", "Check the build", "and the notes", True])

    def test_closing_a_member_after_its_project_folds_keeps_the_line_on_its_ceo_across_the_next_read(self):
        got = self.page({"alpha": [{"name": "watch"}]}, '[file("alpha", 1), file("beta", 1)]', """
mate("alpha", "watch"); files = [file("beta", 1), file("alpha", 2)]; await refresh(); await turn();
escape(); const chip = () => /to (\\w+)(?:&#39;|')s CEO/.exec(markup)?.[1], closed = chip();
await refresh(); await turn(); const later = chip(); type("Is the work ready?"); enter(); await turn();
return [closed, later, sent("tell").map(args => args.ceo), sent("staff_run")];""")
        self.assertEqual(got, ["alpha", "alpha", ["alpha"], []])

    def test_a_line_refused_while_the_member_was_shut_waits_in_its_chat_while_he_has_typed_and_comes_back_once_he_sends(self):
        got = self.page({"kernel": [{"name": "watch"}]}, '[bare("kernel")]', """
mate("kernel", "watch"); type("Check the build & the tests"); enter(); await turn(); escape();
runs[0].no("ceo: refused: another member is at work."); await turn(); type("Check the notes");
mate("kernel", "watch"); const waiting = [input.value, markup.includes('<div class="me">Check the build &amp; the tests</div><div class="terr">')];
enter(); await turn();
return [waiting, sent("staff_run").map(args => args.line), input.value];""")
        self.assertEqual(got, [["Check the notes", True], ["Check the build & the tests", "Check the notes"], "Check the build & the tests"])

    def test_each_line_to_a_member_runs_while_others_are_under_way_and_each_refusal_reaches_the_chat(self):
        got = self.page({"kernel": [{"name": "watch"}]}, '[bare("kernel")]', """
mate("kernel", "watch"); for (const line of ["one", "two", "three"]) { type(line); enter(); } await turn();
const lines = sent("staff_run").map(args => args.line), shown = /<div class="me">([^<]*)<\\/div>/.exec(markup)?.[1];
runs[2].ok(""); await turn(); await turn(); const still = /<div class="me">([^<]*)<\\/div>/.exec(markup)?.[1];
runs[0].no("ceo: refused: another member is at work."); await turn();
return [lines, shown, still, input.value, markup.includes('<div class="terr">another member is at work.</div>')];""")
        self.assertEqual(got, [["one", "two", "three"], "three", "two", "one", True])

    def test_the_staff_is_read_once_a_line_has_ended_and_shown_until_a_newer_board_holds_that_run(self):
        run = lambda at, said: {"line": "l", "start": f"2026-12-22T10:{at}:00Z", "end": f"2026-12-22T10:{at}:30Z", "exit": 0, "result": said, "artifact": None}
        got = self.page({"kernel": [{"name": "watch", "trade": "t", "refused": None, "last": run("00", "the first")}]}, '[bare("kernel", {time: "2026-12-22T10:01:00Z"})]', """
const said = () => /<div class="rr"><span>([^<]*)</.exec(markup)?.[1], seen = [], [was] = STAFF.kernel;
const board = async (time, last) => { files = [bare("kernel", {time: `2026-12-22T10:${time}:00Z`, staff: [last === undefined ? {name: "watch", trade: "t"} : {...was, last}]})]; await refresh(); await turn(); seen.push(said()); };
mate("kernel", "watch"); await refresh(); await turn(); seen.push(said(), sent("staff").length);
STAFF.kernel = [{...was, last: %s}]; type("Look"); enter(); await turn(); runs[0].ok("done"); await turn(); await turn(); seen.push(said(), sent("staff").length);
await board("01", was.last);  // the board it had
await board("03", was.last);  // one begun while the line was under way, come late
await board("04", null);
await board("05", %s); await board("06", undefined); return [...seen, sent("staff").length];""" % (json.dumps(run("02", "the second")), json.dumps(run("04", "the third"))))
        self.assertEqual(got, ["the first", 0, "the second", 1, "the second", "the second", "the second", "the third", "", 1])

    def test_a_read_after_a_line_that_fails_or_says_no_list_or_comes_after_a_later_one_changes_nothing(self):
        got = self.page({"kernel": [{"name": "watch", "trade": "t", "last": None}]}, '[bare("kernel")]', """
const ask = window.__TAURI__.core.invoke, reads = []; window.__TAURI__.core.invoke = (command, args) => command === "staff" ? (calls.push([command, args]), new Promise((ok, no) => reads.push({ok, no}))) : ask(command, args);
const list = result => JSON.stringify([{name: "watch", trade: "t", last: {line: "l", start: at, end: at, exit: 0, result}}]), said = () => /<div class="rr"><span>([^<]*)</.exec(markup)?.[1], seen = [];
mate("kernel", "watch"); for (let n = 0; n < 4; n++) { type(`line ${n}`); enter(); await turn(); runs[n].ok(""); await turn(); await turn(); }
reads[2].ok(list("the third")); await turn(); reads[0].ok(list("the first")); await turn(); reads[1].no("ssh: timed out"); reads[3].ok("nope"); await turn(); await turn();
return [said(), crew(), sent("staff").length];""")
        self.assertEqual(got, ["the third", ["watch"], 4])

    def test_the_chat_of_a_member_of_an_older_board_claims_no_run(self):
        got = self.page({"kernel": [{"name": "watch", "trade": "t"}]}, '[bare("kernel", {time: at})]', """
mate("kernel", "watch"); const seen = [markup.includes('class="mchat"'), /last run|no run yet/.test(markup), sent("staff")];
STAFF.kernel = [{name: "watch", trade: "t", refused: null, last: {line: "l", start: at, end: at, exit: 0, result: "all clear"}}];
type("Look"); enter(); await turn(); runs[0].ok(""); await turn(); await turn(); await refresh(); await turn(); return [...seen, markup.includes("all clear")];""")
        self.assertEqual(got, [True, False, [], True], "what the read after his line said is lost at the next look at the same board")


class Reach(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.work, True)
        (bins := self.work / "bin").mkdir()
        (self.work / "harbor").mkdir()
        self.record = self.work / "ran.jsonl"
        for name in ("python", "ssh"):
            (bins / name).write_text(STAND_IN.format(python=sys.executable, record=str(self.record)))
            (bins / name).chmod(0o755)
        (self.work / "fleet.json").write_text(json.dumps({"ceos": [
            dict(name="harbor", host="here", folder=str(self.work / "harbor"), python=str(bins / "python")),
            dict(name="far", host="far", folder="~/far", python="python3", ssh="far-host", kernel="~/k/ceo.py")]}))
        self.env = {**os.environ, "CEO_HOME": str(self.work), "PATH": f"{bins}{os.pathsep}{os.environ['PATH']}"}

    def reach(self, *args, **env):
        self.record.unlink(missing_ok=True)
        done = subprocess.run([sys.executable, "-B", str(REACH), *args], env={**self.env, **env}, capture_output=True, text=True,
                              timeout=60, stdin=subprocess.DEVNULL)
        return done, [json.loads(line) for line in self.record.read_text().splitlines()] if self.record.exists() else []

    def test_the_staff_is_listed_here_and_over_ssh_as_ceo_py_printed_it(self):
        listed = '[{"name": "watch"}]\n'
        done, ran = self.reach("staff", "harbor", SAY=listed)
        self.assertEqual((done.returncode, done.stdout, ran), (0, listed, [[[str(ROOT / "ceo.py"), "staff", "--json"], str(self.work / "harbor")]]))
        done, ran = self.reach("staff", "far", SAY=listed)
        self.assertEqual((done.returncode, done.stdout), (0, listed), done.stderr)
        self.assertEqual(ran[0][0], ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "far-host", "cd ~/far && python3 ~/k/ceo.py staff --json"])
        done, _ = self.reach("staff", "harbor", CODE="3", SAY_ERR="boom\n")
        self.assertEqual((done.returncode, done.stdout), (1, ""), done.stderr)

    def test_a_member_runs_here_and_over_ssh_with_its_line_whole_and_quoted(self):
        line = "it's; $(touch pwned) `x` -and"
        done, ran = self.reach("staff-run", "harbor", "watch", "--", line, SAY="working\nall quiet\n\n")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "all quiet\n", ""))
        self.assertEqual(ran, [[[str(ROOT / "ceo.py"), "staff", "run", "watch", "--", line], str(self.work / "harbor")]])
        done, ran = self.reach("staff-run", "far", "night-shift", "--", line)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(ran[0][0][-1], f"cd ~/far && python3 ~/k/ceo.py staff run night-shift -- {shlex.quote(line)}")
        self.assertEqual(list(self.work.rglob("pwned")), [])

    def test_a_failed_run_is_a_run_and_a_refused_one_is_passed_on(self):
        done, ran = self.reach("staff-run", "harbor", "watch", "--", "look", CODE="1", SAY="the page would not load\n")
        self.assertEqual((done.returncode, done.stdout, len(ran)), (0, "the page would not load\n", 1))
        done, _ = self.reach("staff-run", "harbor", "watch", "--", "look", CODE="2", SAY_ERR="ceo: refused: another member is at work.\n")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "ceo: refused: another member is at work.\n"))
        done, _ = self.reach("staff-run", "harbor", "watch", "--", "look", CODE="5", SAY="said on stdout\n")
        self.assertEqual((done.returncode, done.stderr), (5, "said on stdout\n"))

    def test_each_refusal_exits_2_with_one_line_and_runs_nothing(self):
        for args in (("staff", "nowhere"), ("staff",), ("staff", "harbor", "more"), ("staff-run", "nowhere", "watch", "--", "hi"),
                     ("staff-run", "harbor", "watch", "hi"), ("staff-run", "harbor", "-x", "--", "hi"), ("staff-run", "harbor", "../x", "--", "hi"),
                     ("staff-run", "harbor", "Watch", "--", "hi"), ("staff-run", "harbor", "w" * 41, "--", "hi"),
                     ("staff-run", "harbor", "watch", "--", ""), ("staff-run", "harbor", "watch", "--", " \t "),
                     ("staff-run", "harbor", "watch", "--", "a\nb"), ("staff-run", "harbor", "watch", "--", "a\x7fb"),
                     ("staff-run", "harbor", "watch", "--", "a b"), ("staff-run", "harbor", "watch", "--", "a b"),
                     ("staff-run", "harbor", "watch", "--", "x" * 301)):
            with self.subTest(args=args):
                done, ran = self.reach(*args)
                self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines()), ran), (2, "", 1, []), done.stderr)
        done, ran = self.reach("staff-run", "harbor", "w" * 40, "--", "x" * 300)
        self.assertEqual((done.returncode, len(ran)), (0, 1), done.stderr)

    def test_tell_no_longer_reaches_a_member(self):
        done, ran = self.reach("tell", "harbor", "--to", "watch", "--", "hi")
        self.assertEqual((done.returncode, ran), (2, []))


if __name__ == "__main__":
    unittest.main()
