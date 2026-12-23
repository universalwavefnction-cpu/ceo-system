"""What a member made, in the app (order 938), and one added or let go (order 1186): app/ui/staff.js's buttons in Node;
tools/reach.py's `made`, `assign` and `dismiss` against a scratch fleet, with a stand-in python for ceo.py here and a
stand-in ssh on PATH; and app/src-tauri/src/open.rs's `open_file` built by rustc alone. The page itself, over the real
`ceo.py staff`, is test_assign_sheet.py's."""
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
listing = sys.argv[-1].endswith("staff --json") or sys.argv[-2:] == ["staff", "--json"]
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

    def test_the_chat_offers_what_it_made_only_after_a_clean_run_naming_a_file_and_letting_go_only_one_he_assigned(self):
        got = self.node("""const last = (exit, artifact, end = "2026-12-19T10:01:00Z") => ({line: "l", start: "x", end, exit, result: "r", artifact});
const one = (last, since = "2026-12-18T10:00:00Z") => ({name: "researcher", trade: "finds things", refused: null, last, since}), run = {pending: null, failed: null};
const has = html => [html.includes(">Open what it made</button>"), html.includes('class="bye"')];
return [has(s.chat(one(last(0, "reports/apps.md")), run)), has(s.chat(one(last(1, "reports/apps.md")), run)), has(s.chat(one(last(0, "")), run)),
  has(s.chat(one(last(0, null)), run)), has(s.chat(one(last(0, "a.md", null)), run)), has(s.chat(one(last("0", "a.md")), run)),
  has(s.chat(one(null), run)), has(s.chat(one(null, null), run)), has(s.chat(one(null, undefined), run)), has(s.chat({name: "researcher", trade: "finds things"}, run)),
  s.chat(one(last(0, "a.md")), {...run, note: 'Not opened: <"x">'}), s.chat(one(last(0, "a.md")), {...run, leaves: true})];""")
        self.assertEqual(got[:10], [[True, True], [False, True], [False, True], [False, True], [False, True], [False, True],
                                    [False, True], [False, False], [False, True], [False, False]])
        self.assertIn('<div class="rr"><span>r</span><button type="button" class="pill ink" title="Not opened: &lt;&quot;x&quot;&gt;">Open what it made</button></div>'
                      '<button type="button" class="bye" tabindex="0">Let go</button></div>', got[10])
        self.assertIn('class="bye" tabindex="0">Letting it go…</button>', got[11])

    def test_a_run_that_failed_is_told_as_one_and_says_why(self):
        got = self.node("""const last = (exit, result) => ({line: "l", start: "x", end: "y", exit, result, artifact: null}), run = {pending: null, failed: null};
return [[1, "the list is empty"], [null, "ran past its 1800 s"], [3, ""], [0, "found three"]].map(([exit, result]) => /<span>(.*?)<.span>/.exec(s.chat({name: "a", last: last(exit, result)}, run))[1]);""")
        self.assertEqual(got, ["It could not: the list is empty", "It could not: ran past its 1800 s", "It could not: it did not say why", "found three"])

    def test_a_board_from_before_he_added_or_let_go_one_is_not_newer_than_what_was_read_after(self):
        got = self.node("""const at = n => Date.parse(`2026-12-18T10:00:${n}Z`), who = (name, since) => ({name, last: null, since}), names = (board, read) => s.newest(board, read).map(one => one.name);
const watch = who("watch", null), added = who("finder", "2026-12-18T10:00:20Z");
return [names({answered: at(20), staff: [watch]}, {staff: [watch, added], at: at(10)}), names({answered: at(21), staff: [watch]}, {staff: [watch, added], at: at(10)}),
  names({answered: at(30), staff: [watch, added]}, {staff: [watch], at: at(30)}), names({answered: at(31), staff: [watch, added]}, {staff: [watch], at: at(30)})];""")
        self.assertEqual(got, [["watch", "finder"], ["watch"], ["watch"], ["watch", "finder"]])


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
        self.assertEqual(ran[1][0][-1], "cd ~/far && head -c 20000001 -- " + shlex.quote("it's $(x).md"))
        done, _ = self.reach("made", "far", "researcher", CODE="1", SAY_ERR="head: reports/apps.md: No such file\n")
        self.assertEqual((done.returncode, done.stderr), (2, "reach: refused: researcher made nothing to open\n"))
        done, _ = self.reach("made", "far", "researcher", SIZE="20000000")
        self.assertEqual((done.returncode, (self.work / "made" / "far" / "researcher" / "apps.md").stat().st_size), (0, 20_000_000), done.stderr)
        done, _ = self.reach("made", "far", "researcher", SIZE="20000001")
        self.assertEqual((done.returncode, done.stderr), (2, "reach: refused: researcher made nothing to open\n"))

    def test_one_is_added_let_go_and_brought_back_here_and_over_ssh_with_his_sentence_whole_and_quoted(self):
        trade, brief = "it's; $(touch pwned) `x` -and", "--brief=routines/agent.md"
        for args, asked in ((("assign", "NAME", "1d", trade), ["assign", f"--trade={trade}", brief, "--every=1d", "--json", "--", "NAME"]),
                            (("assign", "NAME", "", trade), ["assign", f"--trade={trade}", brief, "--json", "--", "NAME"]),
                            (("assign", "NAME"), ["assign", "--json", "--", "NAME"]), (("dismiss", "NAME"), ["dismiss", "--json", "--", "NAME"]),
                            (("dismiss",), ["dismiss", "--json"])):
            for name in ("finder", "-x; y"):
                (verb, *rest), words = [[name if one == "NAME" else one for one in said] for said in (args, asked)]
                with self.subTest(verb=verb, rest=rest):
                    done, ran = self.reach(verb, "harbor", *rest, SAY='{"name": "finder"}\n')
                    self.assertEqual((done.returncode, done.stdout, done.stderr), (0, '{"name": "finder"}\n', ""))
                    self.assertEqual(ran, [[[str(ROOT / "ceo.py"), "staff", *words], str(self.harbor)]])
                    done, ran = self.reach(verb, "far", *rest, SAY="[]\n")
                    self.assertEqual((done.returncode, done.stdout), (0, "[]\n"), done.stderr)
                    self.assertEqual(ran[0][0][-1], "cd ~/far && python3 ~/k/ceo.py staff " + shlex.join(words))
        self.assertEqual(list(self.work.rglob("pwned")), [])

    def test_why_one_was_not_added_is_the_kernels_last_line_and_a_host_not_reached_is_no_refusal(self):
        for code, said, why in (("2", "ceo: refused: 'finder' is already assigned\n", "ceo: refused: 'finder' is already assigned\n"),
                                ("255", "warning\nssh: connect to host far port 22: Connection refused\n", "ssh: connect to host far port 22: Connection refused\n")):
            for ceo in ("harbor", "far"):
                with self.subTest(code=code, ceo=ceo):
                    done, _ = self.reach("assign", ceo, "finder", "", "finds things", CODE=code, SAY_ERR=said)
                    self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", why))

    def test_a_run_that_died_is_a_failure_with_its_last_line_and_a_failed_run_is_still_a_run(self):
        trace = "Traceback (most recent call last):\n  File \"ceo.py\", line 1\nTypeError: it died here\n\n"
        for ceo in ("harbor", "far"):
            for said, err, want in (("", trace, (1, "", "TypeError: it died here\n")), (" \n", trace, (1, "", "TypeError: it died here\n")),
                                    ("", "", (1, "", "reach: the run died and did not say why\n")),
                                    ("ceo: finder: exit 3: no list\n", "a warning\n", (0, "ceo: finder: exit 3: no list\n", ""))):
                with self.subTest(ceo=ceo, said=said, err=err):
                    done, _ = self.reach("staff-run", ceo, "finder", "--", "Go", CODE="1", SAY=said, SAY_ERR=err)
                    self.assertEqual((done.returncode, done.stdout, done.stderr), want)

    def test_each_refusal_exits_2_with_one_line_and_runs_nothing(self):
        for args in (("made", "nowhere", "researcher"), ("made", "harbor", "../x"), ("made", "harbor", "-x"), ("made", "harbor"),
                     ("made", "harbor", "researcher", "more"), ("assign", "nowhere", "finder"), ("assign", "harbor"), ("assign", "harbor", "finder", "1d"),
                     ("assign", "harbor", "finder", "1d", "x", "more"), ("dismiss",), ("dismiss", "nowhere"), ("dismiss", "harbor", "finder", "more")):
            with self.subTest(args=args):
                done, ran = self.reach(*args)
                self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines()), ran), (2, "", 1, []), done.stderr)

    def test_an_agent_whose_program_stands_only_in_the_owners_own_folder_answers_an_app_opened_from_the_dock(self):
        program = self.work / "home" / ".local" / "bin" / "bell-agent"
        program.parent.mkdir(parents=True)
        program.write_text("#!/bin/sh\ncat >/dev/null\necho \"rung on Tuesday, $PATH\"\n")
        program.chmod(0o755)
        (self.work / "OWNER.md").write_text("")
        (self.work / "machine.toml").write_text("memory_budget_gb = 4\n")
        (self.work / "fleet.json").write_text(json.dumps({"ceos": [dict(name="harbor", host="mac", folder=str(self.harbor), python=sys.executable)]}))
        (self.harbor / "ceo.toml").write_text('name = "harbor"\nload_cap = 0\n\n[workers]\nopus = "bell-agent -p"\n')
        (self.harbor / ".gitignore").write_text(".ceo/\n")
        own, system = str(program.parent), "/usr/bin:/bin:/usr/sbin:/sbin"
        self.env = dict(HOME=str(self.work / "home"), CEO_HOME=str(self.work), TMPDIR=str(self.work), PATH=system, PYTHONDONTWRITEBYTECODE="1",
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        **{f"GIT_{who}_{what}": "o@localhost" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")})
        for args in (("init", "-q", "-b", "main"), ("add", "."), ("commit", "-qm", "start")):
            subprocess.run(["git", *args], cwd=self.harbor, env=self.env, check=True, capture_output=True, timeout=60)
        done, _ = self.reach("assign", "harbor", "bell-keeper", "", "Keep a list of the days the bell was rung.")
        self.assertEqual(done.returncode, 0, done.stderr)
        for given, after in ((system, f"{system}:{own}:/opt/homebrew/bin:/usr/local/bin"),
                             (f"/usr/local/bin:{system}", f"/usr/local/bin:{system}:{own}:/opt/homebrew/bin")):
            with self.subTest(given=given):
                done, _ = self.reach("staff-run", "harbor", "bell-keeper", "--", "Which days?", PATH=given)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, f"ceo: bell-keeper: exit 0: rung on Tuesday, {after}\n", ""))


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
