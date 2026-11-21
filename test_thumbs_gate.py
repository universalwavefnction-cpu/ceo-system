"""The thumbs gate as Claude runs it: a subprocess with the hook's JSON on stdin and Claude's environment, under a
scratch CEO home; and its installer on a scratch Claude folder."""
import json, os, shlex, subprocess, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
GATE, INSTALL = HERE / "tools" / "thumbs_gate.py", HERE / "tools" / "thumbs-gate.sh"
LOOK, ONGOING = "Held. Work is ongoing. Go look at the desk.", "Held. Work is ongoing."
def ago(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
def status(name, minutes=0, maps=None):
    stage = {"title": "Build it", "state": "running", "orders": []}
    return {"ceo": name, "time": ago(minutes), "status": {}, "wave": {},
            "maps": [{"title": "Ship", "open": True, "stages": [stage]}] if maps is None else maps}
class Gate(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.work = Path(scratch.name).resolve()
        self.home, self.shop, self.other = (self.work / name for name in ("home", "shop", "other"))
        for folder in (self.home / "board", self.shop / "sub", self.other):
            folder.mkdir(parents=True)
        self.fleet([dict(name="shop", host="lab", folder=str(self.shop)),
                    dict(name="other", host="lab", folder=str(self.other))])
        self.board("shop", status("shop"))
        self.board("other", status("other"))
    def fleet(self, ceos):
        (self.home / "fleet.json").write_text(json.dumps({"ceos": ceos}))
    def board(self, name, found):
        (self.home / "board" / f"{name}.json").write_text(json.dumps(found))
    def thumbs(self, *rows):  # (ceo, thumb, minutes old), oldest first, or a raw line
        lines = [row if isinstance(row, str) else json.dumps(dict(time=ago(row[2]), ceo=row[0], thumb=row[1], note="",
                                                                  card={})) for row in rows]
        (self.home / "thumbs.jsonl").write_text("".join(line + "\n" for line in lines))
    def run_gate(self, prompt="where do we stand?", folder=None, attended="1", stdin=None, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CEO_"))}
        env.update(CEO_HOME=str(self.home), CLAUDE_CODE_SESSION_ATTENDED=attended, **extra)
        given = dict(session_id="s", transcript_path="/t", cwd=str(folder or self.shop), prompt_id="p",
                     permission_mode="default", hook_event_name="UserPromptSubmit", prompt=prompt)
        done = subprocess.run([str(GATE)], input=json.dumps(given) if stdin is None else stdin, env=env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        if not done.stdout:
            return None
        found = json.loads(done.stdout)
        self.assertEqual(found["decision"], "block")
        return found["reason"]
    def test_no_thumb_sends_him_to_the_desk(self):
        self.assertEqual(self.run_gate(), LOOK)
    def test_up_holds_and_down_lets_through(self):
        self.thumbs(("shop", "up", 1))
        self.assertEqual(self.run_gate(), ONGOING)
        self.thumbs(("shop", "up", 3), ("shop", "down", 1))
        self.assertIsNone(self.run_gate())
        self.thumbs(("shop", "down", 3), ("shop", "up", 1))
        self.assertEqual(self.run_gate(), ONGOING)
    def test_a_down_opens_for_sixty_minutes(self):
        self.thumbs(("shop", "down", 58))
        self.assertIsNone(self.run_gate())
        self.thumbs(("shop", "down", 61))
        self.assertEqual(self.run_gate(), LOOK)
        self.thumbs(("shop", "up", 61))
        self.assertEqual(self.run_gate(), LOOK)
    def test_an_old_line_ends_the_search(self):
        self.thumbs(("shop", "down", 30), ("other", "up", 61), ("other", "up", 1))  # out of order: the old one ends it
        self.assertEqual(self.run_gate(), LOOK)
    def test_another_ceos_thumb_is_not_this_ones(self):
        self.thumbs(("other", "down", 1))
        self.assertEqual(self.run_gate(), LOOK)
        self.assertIsNone(self.run_gate(folder=self.other))
    def test_a_broken_line_is_skipped_alone(self):
        self.thumbs(("shop", "down", 2), "{not json", json.dumps(dict(ceo="shop", thumb="up")))
        self.assertIsNone(self.run_gate())
    def test_break_and_notices_pass(self):
        for prompt in ("break: stop", "  BREAK: now", "Break:x", "<task-notification>done</task-notification>",
                       "<agent-message from='a'>hi</agent-message>", "Account switch: b", "\nAnother Claude session "
                       "sent a message: hi"):
            self.assertIsNone(self.run_gate(prompt), prompt)
        self.assertEqual(self.run_gate("break it down for me"), LOOK)
    def test_only_his_typing_is_held(self):
        self.assertIsNone(self.run_gate(attended="0"))
        self.assertIsNone(self.run_gate(attended=""))
        self.assertIsNone(self.run_gate(attended="true"))
    def test_kill_switch(self):
        (self.home / "thumbs-gate.off").write_text("")
        self.assertIsNone(self.run_gate())
    def test_the_project_folder_names_the_ceo(self):
        self.assertIsNone(self.run_gate(folder=self.shop / "sub"))  # a folder inside it, a worktree too, is another
        self.assertIsNone(self.run_gate(folder=self.work))
        self.assertEqual(self.run_gate(folder=self.work, CLAUDE_PROJECT_DIR=str(self.shop)), LOOK)
        self.assertIsNone(self.run_gate(CLAUDE_PROJECT_DIR=str(self.shop / "sub")))
        link = self.work / "link"
        link.symlink_to(self.shop)
        self.assertEqual(self.run_gate(folder=link), LOOK)  # resolved
    def test_an_ssh_entry_is_skipped(self):
        self.fleet([dict(name="shop", host="far", folder=str(self.shop), ssh="far", kernel="/k/ceo.py")])
        self.assertIsNone(self.run_gate())
    def test_a_stale_or_missing_desk_passes(self):
        self.board("shop", status("shop", minutes=16))
        self.assertIsNone(self.run_gate())
        self.board("shop", status("shop", minutes=-16))
        self.assertIsNone(self.run_gate())
        self.board("shop", status("shop", minutes=14))
        self.assertEqual(self.run_gate(), LOOK)
        self.board("shop", status("other"))
        self.assertIsNone(self.run_gate())
        for key in ("status", "wave"):  # not a status file, as tools/fleet.py's fault() reads one
            found = status("shop")
            del found[key]
            self.board("shop", found)
            self.assertIsNone(self.run_gate(), key)
        (self.home / "board" / "shop.json").unlink()
        self.assertIsNone(self.run_gate())
    def test_no_running_intent_passes(self):
        for maps in ([], [{"open": False, "stages": [{}]}], [{"open": 1, "stages": [{}]}], [{"open": True, "stages": []}],
                     [{"open": True, "stages": "a"}], [{"open": True}]):
            self.board("shop", status("shop", maps=maps))
            self.assertIsNone(self.run_gate(), maps)
        found = status("shop")
        del found["maps"]
        self.board("shop", found)
        self.assertIsNone(self.run_gate())
    def test_faults_pass_silently(self):
        self.assertIsNone(self.run_gate(stdin="{broken"))
        self.assertIsNone(self.run_gate(stdin=json.dumps({"cwd": str(self.shop)})))
        (self.home / "board" / "shop.json").write_text("[[[")
        self.assertIsNone(self.run_gate())
        self.board("shop", status("shop"))
        (self.home / "fleet.json").write_text("{broken")
        self.assertIsNone(self.run_gate())
class Installer(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.work = Path(scratch.name).resolve()
    def install(self, folder, *args, **env):
        done = subprocess.run([str(INSTALL), *args], env={**os.environ, "CLAUDE_CONFIG_DIR": str(folder), **env},
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return Path(done.stdout.strip())
    def mine(self, path):
        groups = json.loads(path.read_text()).get("hooks", {}).get("UserPromptSubmit", [])
        return [hook for group in groups for hook in group["hooks"]
                if shlex.split(hook["command"])[1:] == [str(GATE)]]
    def test_twice_through_a_link_and_undo(self):
        real, account = self.work / "real", self.work / "account"
        real.mkdir(), account.mkdir()
        old = {"theme": "dark", "hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "other"}]}],
                                          "Stop": [{"hooks": [{"type": "command", "command": "stop"}]}]}}
        (real / "settings.json").write_text(json.dumps(old))
        os.chmod(real / "settings.json", 0o640)
        (account / "settings.json").symlink_to(real / "settings.json")
        self.assertEqual(self.install(account), real / "settings.json")
        self.assertEqual(self.install(account), real / "settings.json")
        self.assertTrue((account / "settings.json").is_symlink())
        found = json.loads((real / "settings.json").read_text())
        (hook,) = self.mine(real / "settings.json")
        self.assertEqual((hook["type"], hook["timeout"]), ("command", 5))
        self.assertTrue(os.path.isabs(shlex.split(hook["command"])[0]))
        self.assertEqual(found["hooks"]["UserPromptSubmit"][0], old["hooks"]["UserPromptSubmit"][0])
        self.assertEqual((found["theme"], found["hooks"]["Stop"]), ("dark", old["hooks"]["Stop"]))
        self.assertEqual((real / "settings.json").stat().st_mode & 0o777, 0o640)
        copies = sorted(real.glob("settings.json.*.bak"))
        self.assertEqual(len(copies), 2)
        self.assertIn(old, [json.loads(one.read_text()) for one in copies])
        self.assertEqual(list(real.glob(".settings.json.*")), [])
        self.install(account, "--undo")
        self.assertEqual(json.loads((real / "settings.json").read_text()), old)
    def test_another_python3_is_the_same_hook(self):
        config, path = self.work / "claude", os.environ["PATH"]
        for name in ("first", "second"):
            (self.work / name).mkdir()
            (self.work / name / "python3").symlink_to(sys.executable)
            self.assertEqual(len(self.mine(self.install(config, PATH=f"{self.work / name}{os.pathsep}{path}"))), 1)
        self.install(config, "--undo")
        self.assertEqual(json.loads((config / "settings.json").read_text()), {})
    def test_a_hook_that_only_names_the_gate_stays(self):
        other = {"type": "command", "command": f"test -x {shlex.quote(str(GATE))}", "timeout": 5}
        for args in ((), ("--undo",)):
            config = self.work / f"claude{len(args)}"
            config.mkdir()
            (config / "settings.json").write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [other]}]}}))
            found = json.loads(self.install(config, *args).read_text())["hooks"]["UserPromptSubmit"]
            self.assertIn(other, [hook for group in found for hook in group["hooks"]])
    def test_missing_file_and_empty_config_dir(self):
        fresh = self.work / "fresh"
        path = self.install(fresh)
        self.assertEqual((path, len(self.mine(path))), (fresh / "settings.json", 1))
        self.install(fresh, "--undo")
        self.assertEqual(json.loads(path.read_text()), {})
        home = self.work / "home"
        (home / ".claude").mkdir(parents=True)
        path = self.install("", HOME=str(home))
        self.assertEqual(path, home / ".claude" / "settings.json")
if __name__ == "__main__":
    unittest.main()
