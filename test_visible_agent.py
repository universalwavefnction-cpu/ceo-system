"""`ceo.py agent`: a visible agent opens in herdr beside the CEO's living pane, or in a tab of its own, in a scratch
folder outside the repository; what cannot open cleanly is refused with nothing made."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
import ceo_base, ceo_visible, ceo_tell, book

KERNEL = Path(__file__).resolve().parent / "ceo.py"
HERDR = r'''
import json, os, sys
from pathlib import Path
argv = sys.argv[1:]
with open(Path(os.environ["FAKE_DIR"]) / "herdr.jsonl", "a") as log:
    log.write(json.dumps({"argv": argv, "env": {k: v for k, v in os.environ.items() if k.startswith("HERDR_")}}) + "\n")
if argv[:1] == ["--session"]:
    argv = argv[2:]
alive = os.environ.get("FAKE_ALIVE") == "1"
say = lambda result: print(json.dumps({"result": result}))
if argv[:2] == ["pane", "get"]:
    if alive and argv[2:3] == ["w1:p7"]:
        say({"pane": {"pane_id": "w1:p7", "tab_id": "w1:t3", "workspace_id": "w1"}})
    else:
        print(json.dumps({"error": "not found"}))
        sys.exit(1)
elif argv[:2] == ["workspace", "list"]:
    say({"workspaces": [{"workspace_id": "w0"}, {"workspace_id": "w2", "focused": True}]})
elif argv[:2] == ["tab", "create"]:
    say({"tab": {"tab_id": "w2:t9", "workspace_id": "w2"}})
elif argv[:2] == ["agent", "start"]:
    if os.environ.get("FAKE_START") == "fail":
        print("no such tab", file=sys.stderr)
        sys.exit(3)
    say({} if os.environ.get("FAKE_START") == "silent" else {"agent": {"pane_id": "w1:p11", "tab_id": "w1:t3"}})
'''


class Pure(unittest.TestCase):
    def test_names_come_from_the_fleet_entry_else_the_folder_and_the_trade(self):
        self.assertEqual(ceo_visible.names("Video Editor!", {"name": "My Shop"}, Path("/x/repo")), ("my-shop", "video-editor"))
        self.assertEqual(ceo_visible.names("sound", {}, Path("/x/The_Repo")), ("the-repo", "sound"))
        long = ceo_visible.names("a" * 47 + " b" * 10, {}, Path("/x/r"))[1]
        self.assertLessEqual(len(long), 48)
        self.assertFalse(long.endswith("-"))
        self.assertEqual(ceo_visible.names("!!!", {}, Path("/x/r"))[1], "")

    def test_the_folder_and_the_repository_lie_apart(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            self.assertTrue(ceo_visible.apart(tmp / "home/staff/r/a", tmp / "repo"))
            self.assertFalse(ceo_visible.apart(tmp / "repo/.ceo/staff/r/a", tmp / "repo"))
            self.assertFalse(ceo_visible.apart(tmp, tmp / "repo"))
            (tmp / "repo").mkdir()
            (tmp / "link").symlink_to(tmp / "repo")
            self.assertFalse(ceo_visible.apart(tmp / "link/staff", tmp / "repo"))

    def test_the_start_passes_the_environment_twice_and_an_interactive_claude(self):
        argv = ceo_visible.start_argv("p-a", "t1", Path("/s"), "/h", "/c", "/bin/claude", "first")
        self.assertEqual(argv, ["agent", "start", "p-a", "--tab", "t1", "--cwd", "/s", "--env", "HOME=/h", "--env",
                                "CLAUDE_CONFIG_DIR=/c", "--", "env", "HOME=/h", "CLAUDE_CONFIG_DIR=/c", "/bin/claude",
                                "--permission-mode", "bypassPermissions", "first"])
        self.assertNotIn("CLAUDE_CONFIG_DIR=", " ".join(ceo_visible.start_argv("p-a", "t1", Path("/s"), "/h", "", "c", "f")))

    def test_the_prompt_holds_the_trade_its_folder_and_the_line_verbatim(self):
        text = ceo_visible.prompt("video editor", "cut  it\tto ten", Path("/s/x"))
        for must in ("video editor", "/s/x", "cut  it\tto ten", "worktree of your own", "never the project's CEO"):
            self.assertIn(must, text)

    def test_replies_are_read_wherever_herdr_puts_the_key(self):
        self.assertEqual(ceo_visible.found({"pane_id": "a"}, "pane_id"), "a")
        self.assertEqual(ceo_visible.found({"result": {"agent": {"pane_id": "b"}}}, "pane_id"), "b")
        self.assertIsNone(ceo_visible.found({"result": [{"pane_id": 3}], "x": ""}, "pane_id"))
        self.assertEqual(ceo_visible.focused({"result": {"workspaces": [{"workspace_id": "a"}, {"workspace_id": "b",
                                                                                              "focused": True}]}}), "b")
        self.assertEqual(ceo_visible.focused({"workspaces": [{"workspace_id": "a"}]}), "a")
        self.assertIsNone(ceo_visible.focused({}))

    def test_a_pane_back_at_its_shell_is_no_living_ceo(self):
        alive = {"result": {"agent": {"agent": "claude", "agent_status": "idle", "tab_id": "w1:t3"}}}
        self.assertEqual(ceo_visible.living_tab(alive), "w1:t3")
        self.assertEqual(ceo_visible.living_tab({"result": {"pane": {"pane_id": "w1:p7", "tab_id": "w1:t3"}}}), "w1:t3")
        for status in ("unknown", "", None, "working"):
            with self.subTest(status=status):
                named = {"agent": "claude", "agent_status": status, "tab_id": "w1:t3", "terminal_id": "term_7"}
                self.assertEqual(ceo_visible.living_tab({"result": {"pane": named}}), "w1:t3")
                self.assertEqual(ceo_visible.tab_of([named], "term_7"), "w1:t3")
        for shell in ({"agent_status": "unknown"}, {"agent": None}, {"agent": "", "agent_status": "idle"},
                      {"agent": " ", "agent_status": "unknown"}):
            with self.subTest(shell):
                self.assertIsNone(ceo_visible.living_tab({"result": {"pane": {"tab_id": "w1:t3", **shell}}}))
                self.assertIsNone(ceo_visible.tab_of([{"terminal_id": "term_7", "tab_id": "w1:t3", **shell}], "term_7"))

    def test_the_tell_brief_names_the_command(self):
        text = ceo_tell.brief("line", 1, 1, ".ceo/tell/1.json", [], [], book.NEEDS)
        self.assertIn('ceo.py agent --trade "<trade>" "<line>"', text)


class Command(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.tmp)])
        self.repo, self.home, self.bin, self.calls = (self.tmp / n for n in ("shop", "home", "bin", "calls"))
        for folder in (self.repo, self.home, self.bin, self.calls):
            folder.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        for name, body in (("herdr", HERDR), ("claude", "")):
            (self.bin / name).write_text(f"#!{sys.executable}\n{body}")
            (self.bin / name).chmod(0o755)
        self.fleet({"name": "shop", "folder": str(self.repo), "session": "ceo-shop", "pane": "w1:p7"})
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "CEO_HOME": str(self.home),
                    "FAKE_DIR": str(self.calls), "HOME": str(self.tmp), "HERDR_SESSION": "mine", "HERDR_PANE_ID": "p0",
                    "CLAUDE_CONFIG_DIR": str(self.tmp / "claude"), "PYTHONDONTWRITEBYTECODE": "1"}

    def fleet(self, *entries):
        (self.home / "fleet.json").write_text(json.dumps({"ceos": list(entries)}))

    def ceo(self, *args, **more):
        return subprocess.run([sys.executable, "-B", str(KERNEL), "agent", *args], cwd=self.repo,
                              env={**self.env, **more}, capture_output=True, text=True, timeout=120)

    def herdr(self):
        path = self.calls / "herdr.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def started(self):
        return [c["argv"] for c in self.herdr() if "start" in c["argv"]]

    def test_beside_a_living_ceo_it_opens_in_his_tab_in_his_session_and_is_recorded(self):
        done = self.ceo("--trade", "video editor", "cut the intro", FAKE_ALIVE="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([c["argv"][2:4] for c in self.herdr()], [["pane", "get"], ["agent", "start"]])
        self.assertTrue(all(c["argv"][:2] == ["--session", "ceo-shop"] and c["env"] == {} for c in self.herdr()))
        argv = self.started()[0]
        self.assertEqual(argv[argv.index("--tab") + 1], "w1:t3")
        self.assertIn(f"CLAUDE_CONFIG_DIR={self.tmp / 'claude'}", argv[argv.index("--"):])
        self.assertEqual(argv[argv.index("--cwd") + 1], str(self.home / "staff/shop/video-editor"))
        row = json.loads((self.repo / ".ceo/events.jsonl").read_text().splitlines()[-1])
        self.assertEqual((row["event"], row["slug"]), ("agent", "shop-video-editor"))
        self.assertIn("w1:p11", row["sentence"])
        self.assertIn("w1:p11", done.stdout)

    def test_with_no_living_ceo_it_opens_a_tab_of_its_own_in_the_focused_workspace(self):
        self.assertEqual(self.ceo("--trade", "video editor", "cut", FAKE_ALIVE="0").returncode, 0)
        made = next(c["argv"] for c in self.herdr() if "create" in c["argv"])
        self.assertEqual(made[made.index("--workspace") + 1], "w2")
        self.assertEqual(made[made.index("--label") + 1], "video-editor")
        self.assertIn("--no-focus", made)
        self.assertEqual(self.started()[0][self.started()[0].index("--tab") + 1], "w2:t9")

    def test_without_a_named_session_the_callers_own_herdr_is_kept(self):
        self.fleet()
        self.assertEqual(self.ceo("--trade", "editor", "cut").returncode, 0)
        self.assertTrue(all(c["argv"][0] != "--session" and c["env"]["HERDR_SESSION"] == "mine" for c in self.herdr()))
        self.assertIn("shop-editor", self.started()[0])

    def test_refusals_make_nothing(self):
        cases = [(("--trade", " ", "cut"), {}, "trade"), (("--trade", "editor"), {}, "line"),
                 (("--trade", "?!", "cut"), {}, "no name"),
                 (("--trade", "editor", "cut"), {"PATH": "/usr/bin:/bin"}, "herdr"),
                 (("--trade", "editor", "cut"), {"CEO_HOME": str(self.repo / ".ceo/home")}, "inside")]
        for args, more, said in cases:
            with self.subTest(said):
                done = self.ceo(*args, **more)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertRegex(done.stderr, r"^ceo: refused: ")
                self.assertIn(said, done.stderr)
        self.assertEqual(self.herdr(), [])
        self.assertFalse((self.home / "staff").exists() or (self.repo / ".ceo/home").exists())

    def test_a_start_herdr_refuses_or_leaves_unnamed_is_refused_unrecorded(self):
        for how in ("fail", "silent"):
            with self.subTest(how):
                done = self.ceo("--trade", "editor", "cut", FAKE_ALIVE="1", FAKE_START=how)
                self.assertEqual(done.returncode, 2)
                self.assertIn("did not start the agent shop-editor", done.stderr)
        self.assertFalse((self.repo / ".ceo/events.jsonl").exists())

    def stub(self, before, extra):
        """Put `extra` into the herdr stub just before the line `before`."""
        path = self.bin / "herdr"
        self.assertIn(before, path.read_text())
        path.write_text(path.read_text().replace(before, extra + before))

    def test_a_stopped_ceo_session_opens_a_tab_in_the_callers_focused_workspace(self):
        self.fleet({"name": "shop", "folder": str(self.repo), "session": "ceo-shop", "pane": "w1:p7", "workspace": "w1"})
        self.stub('if argv[:1] == ["--session"]:', 'if argv[:2] == ["--session", "ceo-shop"]:\n'
                  '    print("cannot connect to herdr session ceo-shop", file=sys.stderr)\n    sys.exit(1)\n')
        done = self.ceo("--trade", "video editor", "cut the intro", FAKE_ALIVE="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        mine = [c for c in self.herdr() if c["argv"][0] != "--session"]
        self.assertEqual([c["argv"][:2] for c in mine], [["workspace", "list"], ["tab", "create"], ["agent", "start"]])
        self.assertTrue(all(c["env"]["HERDR_SESSION"] == "mine" for c in mine))
        made = mine[1]["argv"]
        self.assertEqual((made[made.index("--workspace") + 1], made[made.index("--label") + 1]), ("w2", "video-editor"))
        self.assertEqual(self.started()[0][self.started()[0].index("--tab") + 1], "w2:t9")

    def test_a_ceo_named_by_its_agent_name_is_found_among_the_panes(self):
        self.fleet({"name": "shop", "folder": str(self.repo), "session": "ceo-shop", "pane": "shop-ceo"})
        self.stub('if argv[:2] == ["pane", "get"]:', 'if argv[:2] == ["pane", "list"]:\n'
                  '    say({"panes": [{"pane_id": "w1:p1", "tab_id": "w1:t1", "name": "other"},\n'
                  '                   {"pane_id": "w1:p7", "tab_id": "w1:t3", "terminal_id": "term_7", "name": "shop-ceo"}]})\n'
                  '    sys.exit(0)\n')
        done = self.ceo("--trade", "video editor", "cut the intro", FAKE_ALIVE="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([a[a.index("--tab") + 1] for a in self.started()], ["w1:t3"])
        self.assertFalse(any("create" in c["argv"] for c in self.herdr()))
        self.assertTrue(all(c["argv"][:2] == ["--session", "ceo-shop"] for c in self.herdr()))

    def test_a_ceo_exited_to_its_shell_gets_a_new_tab_in_the_entrys_workspace(self):
        self.fleet({"name": "shop", "folder": str(self.repo), "session": "ceo-shop", "pane": "w1:p7", "workspace": "w1"})
        self.stub('if argv[:2] == ["pane", "get"]:', 'if argv[:2] == ["pane", "get"] and argv[2:3] == ["w1:p7"]:\n'
                  '    say({"pane": {"pane_id": "w1:p7", "tab_id": "w1:t3", "workspace_id": "w1", "agent": None,\n'
                  '                  "agent_status": "unknown"}})\n    sys.exit(0)\n'
                  'if argv[:2] == ["pane", "list"]:\n'
                  '    say({"panes": [{"pane_id": "w1:p7", "tab_id": "w1:t3", "agent_status": "unknown"}]})\n'
                  '    sys.exit(0)\n')
        done = self.ceo("--trade", "video editor", "cut the intro", FAKE_ALIVE="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        made = [c["argv"] for c in self.herdr() if "create" in c["argv"]]
        self.assertEqual(len(made), 1, made)
        self.assertEqual((made[0][made[0].index("--workspace") + 1], made[0][made[0].index("--label") + 1]),
                         ("w1", "video-editor"))
        self.assertEqual([a[a.index("--tab") + 1] for a in self.started()], ["w2:t9"])
        self.assertTrue(all(c["argv"][:2] == ["--session", "ceo-shop"] for c in self.herdr()))

    def test_a_named_ceo_of_unknown_activity_found_only_among_the_agents_keeps_his_tab(self):
        self.fleet({"name": "shop", "folder": str(self.repo), "session": "ceo-shop", "pane": "term_7"})
        self.stub('if argv[:2] == ["pane", "get"]:', 'if argv[:2] == ["agent", "list"]:\n'
                  '    say({"agents": [{"agent": "claude", "agent_status": "unknown", "terminal_id": "term_7",\n'
                  '                     "pane_id": "w1:p7", "tab_id": "w1:t3", "name": "ceo-shop"}]})\n'
                  '    sys.exit(0)\n'
                  'if argv[:2] == ["pane", "list"]:\n'
                  '    say({"panes": [{"terminal_id": "term_7", "pane_id": "w1:p7", "tab_id": "w1:t3",\n'
                  '                    "agent_status": "unknown"}]})\n'
                  '    sys.exit(0)\n')
        done = self.ceo("--trade", "video editor", "cut the intro", FAKE_ALIVE="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([a[a.index("--tab") + 1] for a in self.started()], ["w1:t3"])
        self.assertFalse(any("create" in c["argv"] for c in self.herdr()), self.herdr())

    def test_the_headless_command_gives_the_shell_the_owners_line_whole(self):
        (self.bin / "herdr").unlink()
        os.symlink(shutil.which("git"), self.bin / "git")
        for line in ("cut the \"Director's intro\" to ten", "say $HOME and `date`\nthen stop\\", "-h: no options", "plain"):
            with self.subTest(line):
                done = self.ceo("--trade", "editor", "--", line, PATH=str(self.bin))
                self.assertEqual(done.returncode, 2, done.stderr)
                _, offered, arguments = done.stderr.strip().partition("ceo.py tell ")
                self.assertTrue(offered, done.stderr)
                said = subprocess.run(["bash", "-c", f"printf '%s\\0' {arguments}"], capture_output=True, text=True)
                words = said.stdout.split("\0")[:-1]
                self.assertEqual(words[words[:1] == ["--"]:], [line], done.stderr + said.stderr)

    def test_the_fleet_has_one_reader(self):
        os.environ["CEO_HOME"], old = str(self.home), os.environ.get("CEO_HOME")
        try:
            self.assertEqual(ceo_base.own_entry(self.repo.parent), {})
            self.assertTrue(ceo_base.unlisted(self.repo.parent))
            self.assertEqual(ceo_base.own_entry(self.repo)["pane"], "w1:p7")
            (self.home / "fleet.json").write_text("{")
            self.assertIsNone(ceo_base.own_entry(self.repo))
            self.assertFalse(ceo_base.unlisted(self.repo))
        finally:
            os.environ.pop("CEO_HOME") if old is None else os.environ.__setitem__("CEO_HOME", old)


if __name__ == "__main__":
    unittest.main()
