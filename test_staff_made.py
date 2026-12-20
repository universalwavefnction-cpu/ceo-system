"""What a member made, and a real agent, in the app (order 938): app/ui/staff.js's button, control and chooser entry in
Node; tools/reach.py's `made` and `agent` against a scratch fleet, with a stand-in python for ceo.py here and a stand-in
ssh on PATH; and app/src-tauri/src/open.rs's `open_file` built by rustc alone. The page itself, and the real `ceo.py
staff` and `ceo.py agent` behind reach.py, are proven by the order's own check."""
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
NODE, RUSTC = shutil.which("node"), test_app_delete.RUSTC
STAND_IN = """#!{python}
import json, os, sys
with open({record!r}, "a") as f:
    f.write(json.dumps([sys.argv[1:], os.getcwd()]) + "\\n")
listing = any(a == "--json" or a.endswith("staff --json") for a in sys.argv[1:])
sys.stdout.write(os.environ.get("LISTED", "") if listing else os.environ.get("SAY", "x" * int(os.environ.get("SIZE", "0"))))
sys.stderr.write("" if listing else os.environ.get("SAY_ERR", "")); sys.exit(0 if listing else int(os.environ.get("CODE", "0")))
"""


def listed(artifact="reports/apps.md", code=0, name="researcher", end="2026-12-19T10:01:00+00:00"):
    last = dict(line="l", start="2026-12-19T10:00:00+00:00", end=end, exit=code, result="r", artifact=artifact)
    return json.dumps([dict(name=name, trade="finds things", every=None, last=last, refused=None)]) + "\n"


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class Page(unittest.TestCase):
    def node(self, script):
        done = subprocess.run([NODE, "--input-type=module", "-e", f'import * as s from {json.dumps((ROOT / "app/ui/staff.js").as_uri())};\n'
                               f"process.stdout.write(JSON.stringify((() => {{ {script} }})()));"], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_chat_offers_what_it_made_only_after_a_clean_run_naming_a_file_and_a_real_agent_only_to_a_member_that_may_run(self):
        got = self.node("""const last = (exit, artifact, end = "2026-12-19T10:01:00Z") => ({line: "l", start: "x", end, exit, result: "r", artifact});
const one = (last, refused = null, trade = "finds things") => ({name: "researcher", trade, refused, last}), run = {pending: null, failed: null};
const has = html => [html.includes(">Open what it made</button>"), html.includes('<button type="button" class="real">open a real agent…</button>')];
return [has(s.chat(one(last(0, "reports/apps.md")), run)), has(s.chat(one(last(1, "reports/apps.md")), run)), has(s.chat(one(last(0, "")), run)),
  has(s.chat(one(last(0, null)), run)), has(s.chat(one(last(0, "a.md", null)), run)), has(s.chat(one(last("0", "a.md")), run)),
  has(s.chat(one(null), run)), has(s.chat(one(null, "has no command"), run)), has(s.chat({name: "researcher", trade: "finds things", last: null}, run)), has(s.chat(one(null, null, ""), run)),
  s.chat(one(last(0, "a.md")), {...run, note: 'Not opened: <"x">'})];""")
        self.assertEqual(got[:10], [[True, True], [False, True], [False, True], [False, True], [False, True], [False, True],
                                    [False, True], [False, False], [False, False], [False, False]])
        self.assertIn('<div class="rr"><span>r</span><button type="button" class="pill ink" title="Not opened: &lt;&quot;x&quot;&gt;">Open what it made</button></div>'
                      '<button type="button" class="real">open a real agent…</button>', got[10])

    def test_the_aim_at_a_real_agent_names_it_and_the_chooser_entry_says_what_it_opens(self):
        got = self.node("""return [s.aimed({name: "researcher"}), s.aimed({name: null}), s.PLACE, s.entry(true), s.entry(false)];""")
        self.assertEqual(got[:3], ["to a real researcher", "to a real agent", "The job, e.g. cut Tuesday's video; it opens in a pane beside the CEO"])
        self.assertIn('aria-checked="true" data-agent title="A visible agent in a pane beside the CEO"', got[3])
        self.assertIn('<span class="cl">＋ open a real agent…</span>', got[4])


class Reach(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.work, True)
        (bins := self.work / "bin").mkdir()
        self.harbor = self.work / "harbor"
        self.harbor.mkdir()
        (self.harbor / "reports").mkdir()
        (self.harbor / "reports" / "apps.md").write_text("three apps\n")
        (self.harbor / "reports" / "deep").mkdir()
        (self.work / "secret.md").write_text("not the project's\n")
        (self.harbor / "reports" / "out.md").symlink_to(self.work / "secret.md")
        self.record = self.work / "ran.jsonl"
        for name in ("python", "ssh"):
            (bins / name).write_text(STAND_IN.format(python=sys.executable, record=str(self.record)))
            (bins / name).chmod(0o755)
        (self.work / "fleet.json").write_text(json.dumps({"ceos": [
            dict(name="harbor", host="here", folder=str(self.harbor), python=str(bins / "python")),
            dict(name="far", host="far", folder="~/far", python="python3", ssh="far-host", kernel="~/k/ceo.py")]}))
        self.env = {**os.environ, "CEO_HOME": str(self.work), "PATH": f"{bins}{os.pathsep}{os.environ['PATH']}", "LISTED": listed()}

    def reach(self, *args, **env):
        self.record.unlink(missing_ok=True)
        done = subprocess.run([sys.executable, "-B", str(REACH), *args], env={**self.env, **env}, capture_output=True, text=True,
                              timeout=60, stdin=subprocess.DEVNULL)
        return done, [json.loads(line) for line in self.record.read_text().splitlines()] if self.record.exists() else []

    def test_made_prints_the_file_of_a_clean_run_in_the_projects_folder_and_refuses_anything_else(self):
        done, ran = self.reach("made", "harbor", "researcher")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, f"{self.harbor / 'reports' / 'apps.md'}\n", ""))
        self.assertEqual(ran, [[[str(ROOT / "ceo.py"), "staff", "--json"], str(self.harbor)]])
        for listing in (listed("../secret.md"), listed(str(self.work / "secret.md")), listed("reports/gone.md"), listed("reports/deep"),
                        listed("reports/out.md"), listed("reports/apps.md", 1), listed(None), listed(""), listed(7), listed(name="poster"),
                        listed("reports/apps.md", True), '{"name": "researcher"}', "not json", '[{"name": "researcher", "last": []}]'):
            with self.subTest(listing=listing):
                done, _ = self.reach("made", "harbor", "researcher", LISTED=listing)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "reach: refused: researcher made nothing to open\n"))

    def test_made_copies_a_far_members_file_home_and_refuses_a_failed_or_oversized_copy(self):
        done, ran = self.reach("made", "far", "researcher", SAY="three apps, far away\n")
        copy = self.work / "made" / "far" / "researcher" / "apps.md"
        self.assertEqual((done.returncode, done.stdout), (0, f"{copy}\n"), done.stderr)
        self.assertEqual(copy.read_text(), "three apps, far away\n")
        self.assertEqual([one[0] for one in ran], [["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "far-host", "cd ~/far && python3 ~/k/ceo.py staff --json"],
                                                   ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "far-host", "cd ~/far && head -c 20000001 -- reports/apps.md"]])
        done, ran = self.reach("made", "far", "researcher", LISTED=listed("it's $(x).md"))
        self.assertEqual(ran[1][0][-1], f"cd ~/far && head -c 20000001 -- {shlex.quote("it's $(x).md")}")
        done, _ = self.reach("made", "far", "researcher", CODE="1", SAY_ERR="head: reports/apps.md: No such file\n")
        self.assertEqual((done.returncode, done.stderr), (2, "reach: refused: researcher made nothing to open\n"))
        done, _ = self.reach("made", "far", "researcher", SIZE="20000000")
        self.assertEqual((done.returncode, (self.work / "made" / "far" / "researcher" / "apps.md").stat().st_size), (0, 20_000_000), done.stderr)
        done, _ = self.reach("made", "far", "researcher", SIZE="20000001")
        self.assertEqual((done.returncode, done.stderr), (2, "reach: refused: researcher made nothing to open\n"))

    def test_an_agent_opens_here_and_over_ssh_with_its_line_whole_and_quoted_and_its_refusal_is_passed_on_in_one_line(self):
        line = "it's; $(touch pwned) `x` -and"
        done, ran = self.reach("agent", "harbor", "--trade", "finds things", "--", line, SAY="ceo: agent harbor-finds-things opened.\n")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "ceo: agent harbor-finds-things opened.\n", ""))
        self.assertEqual(ran, [[[str(ROOT / "ceo.py"), "agent", "--trade", "finds things", "--", line], str(self.harbor)]])
        done, ran = self.reach("agent", "far", "--trade", "video editor", "--", line)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(ran[0][0][-1], f"cd ~/far && python3 ~/k/ceo.py agent --trade 'video editor' -- {shlex.quote(line)}")
        self.assertEqual(list(self.work.rglob("pwned")), [])
        done, _ = self.reach("agent", "harbor", "--trade", "agent", "--", "edit", CODE="2",
                             SAY_ERR="ceo: refused: herdr is not on PATH, so no visible pane can open; a headless run can take the work instead:\nceo.py tell edit\n")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertEqual(done.stderr, "ceo: refused: herdr is not on PATH, so no visible pane can open; a headless run can take the work instead: ceo.py tell edit\n")

    def test_each_refusal_exits_2_with_one_line_and_runs_nothing(self):
        for args in (("made", "nowhere", "researcher"), ("made", "harbor", "../x"), ("made", "harbor", "-x"), ("made", "harbor"),
                     ("made", "harbor", "researcher", "more"), ("agent", "nowhere", "--trade", "agent", "--", "hi"),
                     ("agent", "harbor", "--trade", "", "--", "hi"), ("agent", "harbor", "--trade", " \t", "--", "hi"),
                     ("agent", "harbor", "--trade", "a\nb", "--", "hi"), ("agent", "harbor", "--trade", "a\u2028b", "--", "hi"),
                     ("agent", "harbor", "--trade", "x" * 121, "--", "hi"), ("agent", "harbor", "--trade", "agent", "--", "a\nb"),
                     ("agent", "harbor", "--trade", "agent", "--", "x" * 301), ("agent", "harbor", "--trade", "agent", "--", " "),
                     ("agent", "harbor", "--trade", "agent", "hi"), ("agent", "harbor", "agent", "--", "hi")):
            with self.subTest(args=args):
                done, ran = self.reach(*args)
                self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines()), ran), (2, "", 1, []), done.stderr)
        done, ran = self.reach("agent", "harbor", "--trade", "x" * 120, "--", "x" * 300)
        self.assertEqual((done.returncode, len(ran)), (0, 1), done.stderr)


VIEW = """import {readFileSync} from "node:fs";
const ui = new URL(%s), code = readFileSync(new URL("view.js", ui), "utf8")
  .replace(/from "(\\.\\/[^"\\n]+)"/g, (_, file) => `from ${JSON.stringify(new URL(file, ui).href)}`);
const handlers = {}, calls = [], replies = [];
globalThis.document = {addEventListener(type, handler) { (handlers[type] ??= []).push(handler); }};
globalThis.setInterval = () => {};
globalThis.window = {addEventListener() {}, __TAURI__: {core: {invoke(name, args) {
  if (name === "feed") return new Promise(() => {});
  calls.push([name, args]);
  return new Promise((yes, no) => replies.push({yes, no}));
}}}};
const {say, project} = await import(`data:text/javascript,${encodeURIComponent(`${code}\\nexport {say}; export const project = name => { crewOf = name; drawn = {ceos: [{name}, {name: "harbor"}]}; };`)}`);
const fire = (type, event) => handlers[type].forEach(handler => handler(event)), tick = () => new Promise(setImmediate);
const field = {matches: selector => selector === ".give input", value: ""};
const type = value => { field.value = value; fire("input", {target: field}); }, send = () => fire("keydown", {key: "Enter", target: field});
project("kernel");
fire("click", {target: {closest: selector => selector.includes(".chooser .ch") ? {matches: s => s === ".real, [data-agent]", dataset: {agent: ""}} : null}});
"""


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class Refused(unittest.TestCase):
    def view(self, script):
        done = subprocess.run([NODE, "--input-type=module", "-"], input=VIEW % json.dumps((ROOT / "app/ui/").as_uri() + "/") + script,
                              capture_output=True, text=True, timeout=120, cwd=ROOT)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_refused_agent_line_waits_whole_beside_his_draft_and_comes_back_once_the_field_is_free(self):
        got = self.view("""const seen = [], other = {matches: s => s === ".ch", dataset: {ceo: "harbor"}};
type("  edit this video "); send(); await tick();
type("try a shorter cut"); replies[0].no("ceo: refused: herdr is not on PATH"); await tick();
seen.push([say.typed, say.agent?.failed]);
send(); await tick(); seen.push(say.typed);
type("and keep the music"); replies[1].no(new Error("refused again")); await tick(); seen.push(say.typed);
type(""); fire("click", {target: {closest: selector => selector.includes(".chooser .ch") ? other : null}}); seen.push([say.typed, say.agent]);
fire("click", {target: {closest: selector => selector.includes(".chooser .ch") ? {matches: s => s === ".real, [data-agent]", dataset: {agent: ""}} : null}});
seen.push(say.typed);
process.stdout.write(JSON.stringify([seen, calls.map(c => c[1].line)]));""")
        self.assertEqual(got[0], [["try a shorter cut", "ceo: refused: herdr is not on PATH"], "edit this video", "and keep the music",
                                  ["", None], "try a shorter cut"])
        self.assertEqual(got[1], ["edit this video", "try a shorter cut"])

    def test_a_refusal_into_an_empty_field_gives_the_line_back_alone(self):
        got = self.view("""type("edit this video"); send(); await tick();
replies[0].no("ceo: refused: herdr is not on PATH"); await tick();
process.stdout.write(JSON.stringify([say.typed, say.agent?.failed]));""")
        self.assertEqual(got, ["edit this video", "ceo: refused: herdr is not on PATH"])

    def test_three_lines_refused_while_he_drafts_come_back_one_by_one_each_whole_and_in_order(self):
        got = self.view("""const seen = [];
for (const line of ["trim the interview", "export the audio", "cut a trailer"]) { type(line); send(); await tick(); }
type("a fourth job"); for (const i of [0, 1, 2]) replies[i].no("ceo: refused: herdr is not on PATH"); await tick();
seen.push(say.typed); for (const i of [0, 1, 2, 3]) { send(); await tick(); seen.push(say.typed); }
process.stdout.write(JSON.stringify([seen, calls.map(c => c[1].line)]));""")
        self.assertEqual(got[0], ["a fourth job", "trim the interview", "export the audio", "cut a trailer", ""])
        self.assertEqual(got[1], ["trim the interview", "export the audio", "cut a trailer", "a fourth job", "trim the interview",
                                  "export the audio", "cut a trailer"])

    def test_a_refusal_after_he_aimed_at_another_ceo_waits_for_its_own_agent_and_never_enters_that_ceos_field(self):
        got = self.view("""const seen = [], other = {matches: s => s === ".ch", dataset: {ceo: "harbor"}};
type("edit the kernel demo"); send(); await tick();
fire("click", {target: {closest: selector => selector.includes(".chooser .ch") ? other : null}});
replies[0].no("ceo: refused: herdr is not on PATH"); await tick(); seen.push([say.typed, say.agent]);
type("which orders landed?"); send(); await tick(); seen.push(say.typed);
fire("click", {target: {closest: selector => selector.includes(".chooser .ch") ? {matches: s => s === ".real, [data-agent]", dataset: {agent: ""}} : null}});
seen.push([say.typed, say.agent?.ceo]);
process.stdout.write(JSON.stringify([seen, calls]));""")
        self.assertEqual(got[0], [["", None], "", ["edit the kernel demo", "kernel"]])
        self.assertEqual(got[1], [["staff_agent", {"ceo": "kernel", "trade": "agent", "line": "edit the kernel demo"}],
                                  ["tell", {"ceo": "harbor", "thread": None, "line": "which orders landed?"}]])

    def test_a_refused_agent_line_stays_its_agents_while_he_opens_and_closes_a_member_and_aims_at_a_ceo(self):
        got = self.view("""const seen = [], member = {matches: s => s.split(/,\\s*/).includes(".ci"), dataset: {member: "researcher"}};
const escape = () => fire("keydown", {key: "Escape", target: field, stopImmediatePropagation() {}});
type("edit the launch video"); send(); await tick();
fire("click", {target: {closest: selector => selector.includes(".crew .ci") ? member : null}});
replies[0].no("ceo: refused: herdr is not on PATH"); await tick(); seen.push([say.typed, say.member?.name]);
escape(); seen.push([say.typed, say.member]); send(); await tick();
fire("click", {target: {closest: selector => selector.includes(".crew .ci") ? member : null}}); escape(); seen.push(say.typed);
fire("click", {target: {closest: selector => selector.includes(".chooser .ch") ? {matches: s => s === ".ch", dataset: {ceo: "harbor"}} : null}});
seen.push(say.typed); send(); await tick();
fire("click", {target: {closest: selector => selector.includes(".chooser .ch") ? {matches: s => s === ".real, [data-agent]", dataset: {agent: ""}} : null}});
seen.push([say.typed, say.agent?.ceo]);
process.stdout.write(JSON.stringify([seen, calls]));""")
        self.assertEqual(got[0], [["", "researcher"], ["", None], "", "", ["edit the launch video", "kernel"]])
        self.assertEqual(got[1], [["staff_agent", {"ceo": "kernel", "trade": "agent", "line": "edit the launch video"}]])

    def test_an_agent_opening_for_another_line_keeps_the_aim_of_his_refused_line_given_back_until_he_empties_the_field(self):
        got = self.view("""const seen = [];
for (const line of ["trim the interview", "export the audio", "cut a trailer"]) { type(line); send(); await tick(); }
replies[1].no("ceo: refused: herdr is not on PATH"); await tick(); type("export the audio, louder");
replies[0].yes("ceo: agent kernel-agent opened in herdr pane pane-3"); await tick();
seen.push([say.typed, say.agent?.ceo, say.opened?.title]); send(); await tick(); seen.push([say.typed, say.agent?.ceo]);
replies[3].no("ceo: refused again"); await tick(); type(""); replies[2].yes("ceo: opened"); await tick();
seen.push([say.typed, say.agent]); send(); await tick();
process.stdout.write(JSON.stringify([seen, calls.map(([name, args]) => [name, args.line])]));""")
        self.assertEqual(got[0], [["export the audio, louder", "kernel", "opened beside the CEO: ceo: agent kernel-agent opened in herdr pane pane-3"],
                                  ["", "kernel"], ["", None]])
        self.assertEqual(got[1], [["staff_agent", line] for line in ["trim the interview", "export the audio", "cut a trailer",
                                                                     "export the audio, louder"]])


@unittest.skipUnless(RUSTC, "rustc is not installed, and open.rs is built by it alone")
class OpenFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp()).resolve()
        main = cls.work / "try.rs"
        main.write_text(f"#[path = {json.dumps(str(ROOT / 'app/src-tauri/src/open.rs'))}] mod open;\nuse std::path::Path;\n"
                        "fn main() { let a: Vec<String> = std::env::args().skip(1).collect();\n"
                        "  match open::open_file(Path::new(&a[0]), &a[1]) { Ok(()) => println!(\"ok\"), Err(w) => println!(\"err {w}\") } }\n")
        built = subprocess.run([RUSTC[0], "--edition", "2021", "-o", str(cls.work / "try"), str(main)], env=RUSTC[1],
                               capture_output=True, text=True, timeout=900)
        assert built.returncode == 0, built.stderr[-1500:]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, True)

    def test_an_existing_absolute_file_is_opened_as_one_argument_and_anything_else_is_refused_before_a_program_runs(self):
        record, program = self.work / "argv.jsonl", self.work / "open"
        program.write_text(f"#!{sys.executable}\nimport json, sys\nwith open({str(record)!r}, 'a') as f: f.write(json.dumps(sys.argv[1:]) + '\\n')\n")
        program.chmod(0o755)
        (made := self.work / "a note; $(x).md").write_text("a note\n")
        run = lambda path: subprocess.run([str(self.work / "try"), str(program), path], capture_output=True, text=True, timeout=60).stdout
        self.assertEqual(run(str(made)), "ok\n")
        self.assertEqual(json.loads(record.read_text()), [str(made)])
        record.unlink()
        for path in ("a note; $(x).md", str(self.work / "gone.md"), str(self.work), ""):
            with self.subTest(path=path):
                self.assertTrue(run(path).startswith("err only an absolute path to an existing file opens"))
        self.assertFalse(record.exists())
        program.write_text("#!/bin/sh\necho 'no app for .md' >&2\nexit 1\n")
        self.assertTrue(run(str(made)).startswith(f"err {program} failed"), run(str(made)))
        self.assertIn("no app for .md", run(str(made)))


if __name__ == "__main__":
    unittest.main()
