"""The app's Delete (order 854): tools/reach.py's argv and its run against a stand-in kernel, app/src-tauri/src/remove.rs
built by rustc alone against a stand-in python, and app/ui/remove.js in Node. The page itself is proven by the order's
own check in Chromium; these hold the pieces it rests on."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import fleet  # noqa: E402
import test_calm_column as column  # noqa: E402
import reach  # noqa: E402

NODE = shutil.which("node")


def rustc():
    """(rustc, its env) that answers --version: on PATH, in ~/.cargo/bin, or the proofs' ~/.cache/ceo-rust; else None."""
    cache = Path.home() / ".cache" / "ceo-rust"
    tries = [(shutil.which("rustc"), {}), (str(Path.home() / ".cargo" / "bin" / "rustc"), {}),
             (str(cache / "cargo" / "bin" / "rustc"), {}),
             (str(Path.home() / ".cargo" / "bin" / "rustc"), {"RUSTUP_HOME": str(cache / "rustup"), "CARGO_HOME": str(cache / "cargo")})]
    for path, more in tries:
        env = {**os.environ, **more}
        try:
            if path and subprocess.run([path, "--version"], env=env, capture_output=True, timeout=120).returncode == 0:
                return path, env
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None


RUSTC = rustc()


def stand_in(folder, record, out="", err="", code=0):
    """An executable standing in for python: it records its argv after itself, says out and err, and exits code."""
    path = folder / "python"
    path.write_text(f"#!{sys.executable}\nimport json, sys\nwith open({str(record)!r}, 'a') as f: f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
                    f"sys.stdout.write({out!r}); sys.stderr.write({err!r}); sys.exit({code})\n")
    path.chmod(0o755)
    return path


class Argv(unittest.TestCase):
    def test_an_intent_runs_here_in_its_folder(self):
        entry = dict(name="harbor", host="here", folder="~/harbor", python="~/py/bin/python3")
        self.assertEqual(reach.argv(entry, "harbor", "intents/week.md", "delete"), (
            [os.path.expanduser("~/py/bin/python3"), str(fleet.KERNEL), "drop", "intents/week.md", "--word", "delete"],
            os.path.expanduser("~/harbor")))

    def test_an_intent_over_ssh_quotes_the_intent_and_the_word_as_the_pull_builds_its_line(self):
        entry = dict(name="far", host="far", folder="~/far", python="python3", ssh="far-host", kernel="~/k/ceo.py")
        self.assertEqual(reach.argv(entry, "far", "intents/a.md", "it's"), (
            ["ssh", *fleet.SSH, "far-host", "cd ~/far && python3 ~/k/ceo.py drop intents/a.md --word 'it'\"'\"'s'"], None))

    def test_a_project_is_deleted_by_this_kernel_in_the_ceo_home(self):
        with tempfile.TemporaryDirectory() as home, unittest.mock.patch.dict(os.environ, CEO_HOME=home):
            self.assertEqual(reach.argv({}, "summit", "", "delete"), (
                [sys.executable, str(fleet.KERNEL), "drop", "--project", "summit", "--word", "delete", "--idle"], os.path.abspath(home)))


class Reach(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        (self.work / "board").mkdir()
        (self.work / "harbor").mkdir()
        self.record = self.work / "argv.jsonl"

    def reach(self, *args, **said):
        python = stand_in(self.work, self.record, **said)
        (self.work / "fleet.json").write_text(json.dumps({"ceos": [dict(name="harbor", host="here", folder=str(self.work / "harbor"),
                                                                        python=str(python))]}))
        env = {**os.environ, "CEO_HOME": str(self.work), "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run([sys.executable, str(ROOT / "tools" / "reach.py"), *args], capture_output=True, text=True,
                              timeout=120, env=env, stdin=subprocess.DEVNULL)

    def runs(self):
        return [json.loads(line) for line in self.record.read_text().splitlines()] if self.record.exists() else []

    def test_a_drop_prints_the_kernels_last_line_from_stdout_and_pulls_the_board_again(self):
        done = self.reach("drop", "harbor", "intents/week.md", "--word", "delete", out="ceo: one\n\nceo: dropped it.\n\n")
        self.assertEqual((done.returncode, done.stdout), (0, "ceo: dropped it.\n"), done.stderr)
        self.assertEqual(self.runs()[0], [str(fleet.KERNEL), "drop", "intents/week.md", "--word", "delete"])
        self.assertEqual(self.runs()[1][:2], [str(fleet.KERNEL), "board"], "the board is not pulled again")
        self.assertIn("not pulled again", done.stderr, "a stand-in's board is no status file, and that is said")

    def test_a_sentence_said_only_on_stderr_is_the_one_printed(self):
        done = self.reach("drop", "harbor", "intents/week.md", "--word", "delete", err="ceo: dropped on stderr.\n")
        self.assertEqual((done.returncode, done.stdout), (0, "ceo: dropped on stderr.\n"))

    def test_a_refusal_passes_the_kernels_code_and_stderr_and_pulls_nothing(self):
        done = self.reach("drop", "harbor", "intents/week.md", "--word", "DELETE", err="ceo: refused: no.\n", code=2)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "ceo: refused: no.\n"))
        self.assertEqual(len(self.runs()), 1)

    def test_anything_else_is_refused_with_exit_2_and_runs_nothing(self):
        for args in (["drop", "north", "intents/week.md", "--word", "delete"], ["drop", "harbor", "../x.md", "--word", "delete"],
                     ["drop", "harbor", "intents/week.md"], ["cut", "harbor"], []):
            done = self.reach(*args, out="ran\n")
            self.assertEqual((done.returncode, done.stdout), (2, ""), args)
            self.assertTrue(done.stderr.strip(), args)
        self.assertIn("north is not a project of fleet.json", self.reach("drop", "north", "intents/a.md", "--word", "delete").stderr)
        self.assertEqual(self.runs(), [])


class OpenWork(unittest.TestCase):
    """A project's Delete leaves a project with open work alone, keyed in its book or not: the app offers none on it,
    and tools/reach.py, called as the app calls it, refuses before the kernel's drop runs."""
    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        self.ceo, self.bare, self.repo = self.work / "ceo", self.work / "origin.git", self.work / "summit"
        (self.ceo / "board").mkdir(parents=True)
        self.env = {**os.environ, "HOME": str(self.work / "home"), "CEO_HOME": str(self.ceo), "PYTHONDONTWRITEBYTECODE": "1",
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "T", "GIT_COMMITTER_NAME": "T",
                    "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        self.env.pop("CEO_KERNEL", None)

    def run_(self, *args, cwd=None, check=True, **more):
        return subprocess.run(args, cwd=cwd or self.repo, env=self.env, text=True, capture_output=True, check=check, timeout=300, **more)

    def project(self, files):
        from test_ceo import order_text
        self.run_("git", "init", "-q", "--bare", "-b", "main", str(self.bare), cwd=self.work)
        self.repo.mkdir()
        self.run_("git", "init", "-q", "-b", "main")
        for name, body in {".gitignore": ".ceo/\n", "README.md": "summit\n", **files}.items():
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text(body.replace("ORDER", order_text("test -f built", title="First piece")))
        self.run_("git", "add", "-A")
        self.run_("git", "commit", "-qm", "filed")
        self.run_("git", "remote", "add", "origin", str(self.bare))
        self.run_("git", "push", "-q", "-u", "origin", "main")
        self.fleet = self.ceo / "fleet.json"
        self.fleet.write_text(json.dumps({"ceos": [dict(name="summit", host="here", folder=str(self.repo), python=sys.executable)]}))
        status = self.run_(sys.executable, str(ROOT / "ceo.py"), "board", "--name", "summit", "--host", "here").stdout
        (self.ceo / "board" / "summit.json").write_text(status)
        return status

    def olds(self, status):
        feed = json.dumps({"dir": str(self.ceo / "board"), "files": [{"name": "summit.json", "text": status}]})
        page = self.run_(NODE, "--input-type=module", "-e", 'import {model} from "./app/ui/model.js"; import {calm} from "./app/ui/calm.js";\n'
                         'import {readFileSync} from "node:fs"; const now = Date.now();\n'
                         'console.log(calm(model(JSON.parse(readFileSync(0, "utf8")), now), now, {open: new Set(), lanes: new Set(), olds: true}));',
                         cwd=ROOT, input=feed).stdout
        return page.split('<div class="olds">', 1)[-1]

    def delete(self):
        return self.run_(sys.executable, str(ROOT / "tools" / "reach.py"), "drop", "summit", "--word", "delete", cwd=self.ceo, check=False)

    def origin_main(self):
        return self.run_("git", "--git-dir", str(self.bare), "ls-tree", "-r", "--name-only", "main", cwd=self.work).stdout.split()

    @unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
    def test_an_open_legacy_intent_or_an_order_no_intent_serves_keeps_the_project(self):
        legacy = {"intents/old.md": "# Old work\n\n## Map\n### Build\n- plans/old.md — the work\n  - First piece\n",
                  "plans/old.md": "# Old plan\n- orders/001-first.md\n", "orders/001-first.md": "ORDER"}
        bare = {"plans/old.md": "# Old plan\n- orders/001-first.md\n", "orders/001-first.md": "ORDER"}
        for name, files in (("an open intent with no key in the book", legacy), ("an order no intent serves", bare)):
            with self.subTest(name):
                self.setUp()
                status = self.project(files)
                self.assertEqual(json.loads(status)["book"]["intents"], [], "the book counts it: the case is not the one meant")
                drawn = self.olds(status)
                self.assertIn('<span class="pn">summit</span><span class="pq">open, not in the book</span>', drawn)
                self.assertNotIn('data-kind="project"', drawn, "the app offers Delete on a project with open work")
                before, fleet_before = self.origin_main(), self.fleet.read_text()
                done = self.delete()
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("reach: refused: summit stays: it has open work, which a delete would drop:", done.stderr)
                self.assertIn("orders/001-first.md is queued", done.stderr)
                self.assertEqual((self.origin_main(), self.fleet.read_text()), (before, fleet_before), "something moved")
                self.assertFalse(list(self.ceo.glob("backups/*")), "the kernel's drop ran")

    @unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
    def test_a_project_with_nothing_open_is_offered_and_deleted(self):
        status = self.project({})
        self.assertIn('data-kind="project" data-proj="summit"', self.olds(status))
        done = self.delete()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(self.fleet.read_text())["ceos"], [])

    def refused_unchanged(self, *said):
        """Delete, as the app calls it, is refused with each of said and moves nothing, here or on origin."""
        before, fleet_before = self.origin_main(), self.fleet.read_text()
        done = self.delete()
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        for one in said:
            self.assertIn(one, done.stderr)
        self.assertEqual((self.origin_main(), self.fleet.read_text()), (before, fleet_before), "something moved")
        self.assertFalse(list(self.ceo.glob("backups/*")), "the kernel's drop moved the project")

    @unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
    def test_an_order_filed_on_origin_after_the_clone_last_fetched_keeps_the_project(self):
        status = self.project({})
        clone = self.work / "elsewhere"
        self.run_("git", "clone", "-q", str(self.bare), str(clone), cwd=self.work)
        (clone / "orders").mkdir()
        from test_ceo import order_text
        (clone / "orders" / "002-later.md").write_text(order_text("test -f built", title="Later"))
        self.run_("git", "add", "-A", cwd=clone)
        self.run_("git", "commit", "-qm", "a standalone order, filed elsewhere", cwd=clone)
        self.run_("git", "push", "-q", "origin", "main", cwd=clone)
        self.assertNotIn("orders/002-later.md", self.run_("git", "ls-tree", "-r", "--name-only", "origin/main").stdout)
        self.assertIn('data-kind="project" data-proj="summit"', self.olds(status), "the clone's board shows work: not the case meant")
        self.refused_unchanged("ceo: refused: summit has open work, which a delete would drop: orders/002-later.md is not finished")

    @unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
    def test_an_order_on_top_that_waits_for_the_owners_word_keeps_the_project(self):
        self.project({"orders/002-followup.md": "ORDER"})
        (self.repo / ".ceo" / "waiting").mkdir(parents=True)
        (self.repo / ".ceo" / "waiting" / "002-followup.json").write_text(json.dumps({
            "order": "orders/002-followup.md", "title": "Follow-up", "time": "2026-12-17T00:00:00+00:00", "question": "Which way?",
            "choices": [{"pick": "a", "text": "This way"}, {"pick": "b", "text": "That way"}]}))
        status = self.run_(sys.executable, str(ROOT / "ceo.py"), "board", "--name", "summit", "--host", "here").stdout
        (self.ceo / "board" / "summit.json").write_text(status)
        board = json.loads(status)
        self.assertEqual((board["on_top"], [row["state"] for row in board["status"]["rows"]]), ([], ["waiting"]), "not the case meant")
        self.assertNotIn('data-kind="project"', self.olds(status), "the app offers Delete while an order waits for the owner")
        self.refused_unchanged("reach: refused: summit stays:", "002-followup waits for the owner's word")
        self.assertEqual(self.run_(sys.executable, str(ROOT / "ceo.py"), "drop", "--project", "summit", "--word", "delete", "--idle",
                                   cwd=self.ceo, check=False).returncode, 2, "the kernel itself drops a waiting order")
        self.assertIn("orders/002-followup.md", self.origin_main())

    @unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
    def test_a_family_whose_last_round_landed_by_hand_is_settled_and_deleted(self):
        files = {"intents/old.md": "# Old work\n\n## Map\n### Build\n- plans/old.md — the work\n  - First piece\n",
                 "intents/old.closed": "Shipped by hand.\n", "plans/old.md": "# Old plan\n- orders/001-first.md\n",
                 "orders/001-first.md": "ORDER", "orders/001-first-round-2.md": "ROUND: 2\nREPLACES: orders/001-first.md\n\nORDER"}
        self.project(files)
        (mark := self.repo / ".ceo" / "landed-by-hand" / "001-first-round-2").parent.mkdir(parents=True)
        mark.touch()
        status = self.run_(sys.executable, str(ROOT / "ceo.py"), "board", "--name", "summit", "--host", "here").stdout
        (self.ceo / "board" / "summit.json").write_text(status)
        self.assertEqual([(one["latest"], one["stage"]) for one in json.loads(status)["wave"]["orders"]], [("001-first-round-2", "")])
        self.assertIn('<span class="pq">nothing open</span><button', self.olds(status), "a landed family keeps the project open")
        self.assertEqual(reach.open_work(json.loads(status)), [])
        done = self.delete()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(json.loads(self.fleet.read_text())["ceos"], [])
        self.assertNotIn("orders/001-first-round-2.cut", self.origin_main(), "a delete cut the landed order")

    def test_a_status_file_that_cannot_be_read_or_shows_work_refuses(self):
        self.repo.mkdir()
        self.fleet = self.ceo / "fleet.json"
        self.fleet.write_text(json.dumps({"ceos": [dict(name="summit", host="here", folder=str(self.repo), python="/nonexistent/python")]}))
        for text, said in (("{", "its status file cannot be read"), (json.dumps({"status": {"agents": [{}]}}), "live agents: 1"),
                           (json.dumps({"maps": [{"intent": "intents/a.md", "open": True}]}), "intents/a.md is open"),
                           (json.dumps({"on_top": [{"number": "002", "state": "queued"}]}), "order 002 is queued"),
                           (json.dumps({"bugs": {"stuck": [{"number": "003", "state": "held"}]}}), "order 003 is held")):
            (self.ceo / "board" / "summit.json").write_text(text)
            done = self.delete()
            self.assertEqual(done.returncode, 2, done.stdout)
            self.assertIn(said, done.stderr)
        self.assertEqual(reach.open_work({"maps": [{"open": False}, "x"], "wave": {"orders": [{"stage": ""}, {"order": "o", "stage": 3}]},
                                          "status": {"agents": []}}), [])


@unittest.skipUnless(RUSTC, "rustc is not installed, and remove.rs is built by it alone")
class Remove(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp())
        main = cls.work / "try.rs"
        main.write_text(f"#[path = {json.dumps(str(ROOT / 'app/src-tauri/src/remove.rs'))}] mod remove;\nuse std::path::Path;\n"
                        "fn main() { let a: Vec<String> = std::env::args().skip(1).collect();\n"
                        "  if a[0] == \"kernel\" { match remove::kernel(std::env::var_os(\"SET\"), Path::new(&a[1])) { Ok(p) => println!(\"ok {}\", "
                        "p.display()), Err(w) => println!(\"err {w}\") } return; }\n  match remove::remove(Path::new(&a[0]), "
                        "Path::new(&a[1]), &a[2], &a[3], &a[4]) { Ok(s) => println!(\"ok {s}\"), Err(w) => println!(\"err {w}\") } }\n")
        built = subprocess.run([RUSTC[0], "--edition", "2021", "-o", str(cls.work / "try"), str(main)], env=RUSTC[1],
                               capture_output=True, text=True, timeout=900)
        assert built.returncode == 0, built.stderr[-1500:]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, True)

    def remove(self, *args, **said):
        record = self.work / "argv.jsonl"
        record.unlink(missing_ok=True)
        python = stand_in(self.work, record, **said)
        done = subprocess.run([str(self.work / "try"), str(python), "tool", *args], capture_output=True, text=True, timeout=60)
        return done.stdout.rstrip("\n"), [json.loads(line) for line in record.read_text().splitlines()] if record.exists() else []

    def test_a_name_path_or_word_of_the_wrong_shape_runs_nothing(self):
        for bad in (("", "", "delete"), ("-rf", "", "delete"), (".x", "", "delete"), ("a/b", "", "delete"), ("a b", "", "delete"),
                    ("x" * 65, "", "delete"), ("h", "../intents/x.md", "delete"), ("h", "intents/x.md; rm", "delete"),
                    ("h", "intents/.x.md", "delete"), ("h", "intents/a/b.md", "delete"), ("h", "intents/.md", "delete"),
                    ("h", "", ""), ("h", "", "a b"), ("h", "", "a\tb"), ("h", "", "a\x01"), ("h", "", "d" * 33)):
            said, ran = self.remove(*bad, out="done\n")
            self.assertTrue(said.startswith("err "), bad)
            self.assertEqual(ran, [], bad)

    def test_a_good_call_passes_each_argument_alone_and_returns_the_last_line(self):
        self.assertEqual(self.remove("harbor", "intents/week.md", "delete", out="first\nceo: dropped.\n\n"),
                         ("ok ceo: dropped.", [["tool", "drop", "harbor", "intents/week.md", "--word", "delete"]]))
        self.assertEqual(self.remove("_s.1-x", "", "$(rm)", out="gone\n"), ("ok gone", [["tool", "drop", "_s.1-x", "--word", "$(rm)"]]))

    def test_a_failure_returns_stderrs_last_line_else_stdouts_else_its_code(self):
        self.assertEqual(self.remove("h", "", "DELETE", out="o\n", err="ceo: refused: no.\n\n", code=2)[0], "err ceo: refused: no.")
        self.assertEqual(self.remove("h", "", "DELETE", out="said here\n", code=2)[0], "err said here")
        self.assertEqual(self.remove("h", "", "DELETE", code=3)[0], "err it ended with code 3")

    def test_the_kernel_is_found_when_the_app_runs_by_ceo_kernel_else_the_ceo_homes_kernel_checkout(self):
        ceo, kernel = self.work / "ceo", self.work / "kernel copy"
        (kernel / "tools").mkdir(parents=True, exist_ok=True)
        (kernel / "tools" / "reach.py").write_text("")
        ceo.mkdir(exist_ok=True)
        def found(text=None, **env):
            if text is not None:
                (ceo / "kernel-checkout").write_text(text)
            done = subprocess.run([str(self.work / "try"), "kernel", str(ceo)], capture_output=True, text=True, timeout=60,
                                  env={**{k: v for k, v in os.environ.items() if k != "SET"}, **env})
            return done.stdout.rstrip("\n")
        self.assertTrue(found().startswith(f"err {ceo / 'kernel-checkout'} names no kernel checkout"), found())
        self.assertEqual(found(f"{kernel}\n"), f"ok {kernel}")
        self.assertEqual(found(SET="/set/here"), "ok /set/here")
        self.assertEqual(found(SET=""), f"ok {kernel}")
        for bad in ("", "\n", "kernel copy\n", f"{self.work}\n", f"{kernel}\n\n"):
            self.assertTrue(found(bad).startswith("err "), bad)


@unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
class Page(unittest.TestCase):
    def node(self, script):
        done = subprocess.run([NODE, "--input-type=module", "-e", f'import * as r from {json.dumps((ROOT / "app/ui/remove.js").as_uri())};\n'
                               f"process.stdout.write(JSON.stringify(await (async () => {{ {script} }})()));"],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_word_is_exact_and_every_name_is_escaped(self):
        self.assertEqual(self.node('return ["delete", " delete ", "DELETE", "Delete", "delet", ""].map(r.ready);'),
                         [True, True, False, False, False, False])
        got = self.node('return [r.more("project", "<a&\\"b>", "<a&\\"b>"), r.ask("intent", "p", "<i>T</i>"), r.ask("project", "p", "a&b"), '
                        'r.menu(), r.going()];')
        self.assertIn('data-proj="&lt;a&amp;&quot;b&gt;"', got[0])
        self.assertIn('class="more"', got[0])
        self.assertNotIn("<a&", got[0])
        self.assertIn("Type <b>delete</b> to remove “&lt;i&gt;T&lt;/i&gt;”.", got[1])
        self.assertIn("Type <b>delete</b>: a&amp;b leaves the app; its records stay.", got[2])
        self.assertIn('placeholder="delete"', got[1])
        self.assertIn('<button type="button" class="kill" disabled>Delete</button><button type="button" class="cancel">Cancel</button>', got[1])
        self.assertEqual(got[3:], ['<div class="mmenu"><button type="button" class="mdel">Delete</button></div>', "a worker is removing it…"])

    def test_what_was_removed_is_hidden_until_the_board_no_longer_lists_it(self):
        got = self.node("""const m = {ceos: [{name: "h", book: {intents: [{intent: "intents/a.md"}, {intent: "intents/b.md"}]}}, {name: "s", book: null}],
          unreadable: [{name: "u"}]};
          const gone = new Set([r.key("intent", "h", "intents/a.md"), r.key("project", "s", "s")]), shown = r.hide(m, gone);
          return [[...r.keys(m)].length, shown.ceos.map(c => [c.name, (c.book?.intents || []).map(i => i.intent)]), shown.unreadable.length,
            m.ceos[0].book.intents.length, r.hide(m, new Set()) === m];""")
        self.assertEqual(got, [5, [["h", ["intents/b.md"]]], 1, 2, True])


OPEN = """<script>window.__TAURI__ = {core: {invoke: async cmd => (cmd === "feed" ? __FEED__ : "")}};</script>
<script type="module" src="__UI__/view.js"></script>
<script type="module">
const tick = () => new Promise(done => setTimeout(done, 50)), list = () => document.querySelector(".plist");
for (let i = 0; i < 100 && !list(); i++) await tick();
for (const step of __PRESS__) {  // a button pressed, or "end": the list scrolled to its end by the owner
  if (step === "end") list().scrollTop = list().scrollHeight;
  else document.querySelector(step).click();
  await tick();
}
const more = [...document.querySelectorAll("#main .more")].at(-1);  // the list's last row with a "…"
more.click();
await tick();
const shown = () => {  // the point at the middle of Delete is Delete itself: nothing clips or covers it
  const del = document.querySelector(".mmenu .mdel"), b = del?.getBoundingClientRect();
  return !!b && document.elementFromPoint((b.left + b.right) / 2, (b.top + b.bottom) / 2) === del;
};
const got = {row: more.dataset.what, opened: shown(), top: list().scrollTop};
window.dispatchEvent(new Event("focus"));  // the board is read again and the column redrawn, the menu still open
for (let i = 0; i < 4; i++) await tick();
Object.assign(got, {redrawn: shown(), kept: list().scrollTop});
document.body.insertAdjacentHTML("beforeend", `<pre id="measured">${JSON.stringify(got).replace(/&/g, "&amp;").replace(/</g, "&lt;")}</pre>`);
</script>"""


@unittest.skipUnless(column.CHROME and NODE, "Playwright's headless Chromium is not here (npx playwright install chromium-headless-shell), "
                                             "and the page's menu is pressed in it")
class Menu(unittest.TestCase):
    """The page itself, view.js with a stand-in for Tauri, in Chromium: "…" pressed on the list's last row shows its Delete
    where it can be clicked, and a redraw of the board keeps it there."""
    def press(self, board, steps):
        head = "".join(f'<link rel="stylesheet" href="{(column.UI / name).as_uri()}">' for name in ("app.css", "front.css", "calm.css", "place.css"))
        body = (column.UI / "index.html").read_text().split("<body>", 1)[1].split("</body>", 1)[0]
        script = OPEN.replace("__UI__", column.UI.as_uri()).replace("__FEED__", json.dumps(json.dumps(board))).replace("__PRESS__", json.dumps(steps))
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as profile:
            page = Path(work, "page.html")
            page.write_text(f'<!doctype html><html><head><meta charset="utf-8">{head}{script}</head><body>{body}</body></html>')
            dumped = subprocess.run([column.CHROME, "--no-sandbox", "--disable-gpu", "--no-first-run", "--disable-extensions",
                                     f"--user-data-dir={profile}", "--allow-file-access-from-files", "--hide-scrollbars", "--window-size=1440,900",
                                     "--virtual-time-budget=10000", "--dump-dom", page.as_uri()],
                                    capture_output=True, text=True, timeout=600, env=column.CHROME_ENV).stdout
        self.assertIn('<pre id="measured">{', dumped, "Chromium drew no page to press")
        got = json.loads(dumped.rsplit('<pre id="measured">', 1)[1].split("</pre>", 1)[0].replace("&lt;", "<").replace("&amp;", "&"))
        self.assertEqual(got.pop("kept"), got["top"], "the redraw lost the list's scroll")
        return got

    def test_the_last_old_projects_delete_shows_where_it_can_be_clicked(self):
        board = column.feed(column.status("harbor", column.book(intents=[column.intent("The week", 8, 11, column.HOUR)], checked=column.MIN)),
                            column.status("summit", column.book()))
        self.assertEqual(self.press(board, [".oldt"]) | {"top": 0}, {"row": "summit", "opened": True, "redrawn": True, "top": 0})

    def test_the_last_intent_of_an_opened_project_shows_its_delete_where_it_can_be_clicked(self):
        board = column.feed(column.status("harbor", column.book(intents=[column.intent("The week", 8, 11, column.HOUR),
                                                                         column.intent("Search", 2, 3, column.HOUR)], checked=column.MIN)))
        got = self.press(board, ['.pr[data-proj="harbor"]', ".place .allg"])
        self.assertEqual(got | {"top": 0}, {"row": "intents/search.md", "opened": True, "redrawn": True, "top": 0})

    def test_in_a_long_list_scrolled_to_its_end_the_last_old_projects_delete_scrolls_into_view(self):
        board = column.feed(column.status("harbor", column.book(intents=[column.intent("The week", 8, 11, column.HOUR)], checked=column.MIN)),
                            *(column.status(f"old-{n:02}", column.book()) for n in range(20)))
        got = self.press(board, [".oldt", "end"])
        self.assertGreater(got["top"], 0, "the list was not long enough to scroll")
        self.assertEqual(got | {"top": 0}, {"row": "old-19", "opened": True, "redrawn": True, "top": 0})


if __name__ == "__main__":
    unittest.main()
