"""The CEO's real conversation read by tools/reach.py talk (order 1037): what counts as the owner's line, the state, the
pages and the cursors, against made-up session files in a scratch home. The bridge of the app's main.rs and the 200 MB
timing are proven by the order's own check."""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
START = int(time.time()) - 100


def stamp(at, form="%Y-%m-%dT%H:%M:%S.000Z"):
    return time.strftime(form, time.gmtime(START + at))


def he(uid, at, content, **more):
    return {"type": "user", "uuid": uid, "timestamp": stamp(at), "entrypoint": "cli", "origin": {"kind": "human"},
            "message": {"role": "user", "content": content}, **more}


def ceo(uid, at, *blocks, stop="end_turn", **more):
    blocks = [{"type": "text", "text": one} if isinstance(one, str) else one for one in blocks]
    return {"type": "assistant", "uuid": uid, "timestamp": stamp(at), "entrypoint": "cli",
            "message": {"role": "assistant", "model": "claude", "stop_reason": stop, "content": blocks}, **more}


def use(uid, tool, **given):
    return {"type": "tool_use", "id": uid, "name": tool, "input": given}


def result(uid, at, call, out):
    return {"type": "user", "uuid": uid, "timestamp": stamp(at), "entrypoint": "cli", "toolUseResult": out,
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": call, "content": "ok"}]}}


class Talk(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.work, True)
        self.home, self.shop = self.work / "home", self.work / "shop"
        (self.home / ".claude" / "sessions").mkdir(parents=True)
        self.shop.mkdir()
        self.fleet([dict(name="shop", host="h", folder=str(self.shop))])
        self.env = {key: value for key, value in os.environ.items() if key != "CLAUDE_CONFIG_DIR"}
        self.env.update(HOME=str(self.home), CEO_HOME=str(self.work), PYTHONDONTWRITEBYTECODE="1")

    def fleet(self, ceos, **more):
        (self.work / "fleet.json").write_text(json.dumps({"ceos": ceos, **more}))

    def file(self, name="one", folder=None, root=None):
        named = re.sub(r"[^A-Za-z0-9]", "-", str(folder or self.shop))
        path = (root or self.home / ".claude") / "projects" / named / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def put(self, *rows, name="one", mtime=None, mode="a"):
        path = self.file(name)
        with open(path, mode) as file:
            file.writelines(json.dumps(row, separators=(",", ":")) + "\n" for row in rows)
        if mtime:
            os.utime(path, (mtime, mtime))

    def live(self, name="one", born=-1, file="s", prompted=1, **more):
        (self.home / ".claude" / "sessions" / f"{file}.json").write_text(json.dumps({
            "pid": os.getpid(), "cwd": str(self.shop), "sessionId": name, "kind": "interactive",
            "startedAt": (START + born) * 1000, "promptedAt": prompted, **more}))

    def run_it(self, *args, **env):
        return subprocess.run([sys.executable, str(ROOT / "tools" / "reach.py"), "talk", *args], env={**self.env, **env},
                              cwd=self.work, capture_output=True, text=True, timeout=60)

    def talk(self, *args, **env):
        done = self.run_it(*args, **env)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return json.loads(done.stdout)

    def items(self, said):
        return [one for part in said["parts"] for one in part["items"]]

    def test_only_what_the_owner_typed_is_his_and_the_fleets_owner_name_betrays_a_program(self):
        self.fleet([dict(name="shop", host="h", folder=str(self.shop))], owner="Robin")
        self.put(he("a", 0, "Robin wants the week's list"), he("b", 10, "reply to Robin: yes"), he("c", 20, "the shop is slow"),
                 he("d", 30, "look at this Note from the ferry CEO: moved"), he("e", 40, "Relayed by the tab: go on"),
                 he("f", 42, "second half"), he("g", 43, "mine again"), he("h", 50, "ship", origin={"kind": "peer", "from": "x"}),
                 he("i", 60, "<system-reminder>x</system-reminder>"), ceo("z", 70, "Done."))
        self.assertEqual([(one["id"], one.get("parts", one.get("text"))) for one in self.items(self.talk("shop"))],
                         [("b", [{"say": "reply to Robin: yes"}]), ("c", [{"say": "the shop is slow"}]), ("d", [{"say": "look at this"}]),
                          ("g", [{"say": "mine again"}]), ("z", "Done.")])
        self.fleet([dict(name="shop", host="h", folder=str(self.shop))])
        self.assertEqual(self.items(self.talk("shop"))[0]["id"], "a")

    def test_said_pasted_and_pictures_come_in_their_order(self):
        self.put(he("a", 0, "see <pasted_content id=1> p1 </pasted_content id=1> and [Image #1][Image #2] <pasted_content>p2</pasted_content>"))
        self.assertEqual(self.items(self.talk("shop"))[0]["parts"],
                         [{"say": "see"}, {"paste": "p1"}, {"say": "and"}, {"paste": "p2"}, {"pictures": 2}])

    def test_a_line_of_the_apps_is_known_by_its_number_whole_cut_or_in_two_rows_however_close_another_stands(self):
        line = lambda number, words: f"The owner tells you (tell {number}): {words} | Decide and act as the CEO, then write `reply` and `who` (`ceo`) into /x/{number}.reply.json"
        third, fifth, seventh = line(3, "check the blue notebook"), line(5, "tell the owner the date"), line(7, "the last word")
        self.put(he("a", 0, line(1, "one")), he("b", 1, line(2, "two")), he("c", 10, third[:45]), he("d", 11, third[45:]), he("e", 12, line(4, "four")),
                 he("f", 30, fifth[:fifth.index("Decide") + 9]), he("g", 31, fifth[fifth.index("Decide") + 9:]), he("h", 40, "yes, go"),
                 he("i", 50, line(6, "typed by a program"), origin={"kind": "coordinator"}), ceo("j", 55, line(1, "one")), he("k", 60, seventh[:seventh.index(" word")]))
        items = self.items(self.talk("shop"))
        self.assertEqual([(one["parts"][0]["say"], one.get("tell"), one.get("cut")) for one in items if one["who"] == "he"],
                         [("one", 1, False), ("two", 2, False), ("check the blue notebook", 3, False), ("four", 4, False), ("tell the owner the date", 5, False),
                          ("yes, go", None, None), ("the last", 7, True)])
        self.assertEqual([one["id"] for one in items][:3], ["a", "b", "c"], "a line in two rows is read when its first came")

    def test_a_time_of_any_fraction_is_read(self):
        for n, end in enumerate(("Z", ".5Z", ".1234567Z", "+00:00")):
            self.put({**he(str(n), 0, "x"), "timestamp": stamp(n, "%Y-%m-%dT%H:%M:%S") + end})
        self.assertEqual([round(one["at"] - START, 3) for one in self.items(self.talk("shop"))], [0, 1.5, 2.123, 3])

    def test_a_task_and_an_agent_wait_across_follow_ups_until_each_is_answered(self):
        self.live()
        self.put(he("a", 0, "go"), ceo("b", 1, use("t1", "Bash", run_in_background=True, description="tests, token=abcdefgh"), stop="tool_use"))
        said = self.talk("shop")
        self.assertEqual(said["state"]["is"], "working")
        self.put(result("c", 2, "t1", {"backgroundTaskId": "bg1"}), ceo("d", 3, use("t2", "Agent", name="scout"), "Waiting."))
        said = self.talk("shop", "--after", said["end"])
        self.assertEqual(([one["id"] for one in said["new"]], said["state"]["is"], said["state"]["n"], said["state"]["for"]), (["c:t1", "d"], "agents", 1, "scout"))
        self.assertEqual([(one["turn"], one.get("ran")) for one in said["new"]], [("one-1", "background"), ("one-1", None)])
        self.put(he("e", 4, "report", origin={"kind": "peer", "from": "scout"}), ceo("f", 5, "Heard."))
        said = self.talk("shop", "--after", said["end"])
        self.assertEqual((said["state"]["is"], said["state"]["for"]), ("tasks", "tests, token=••••••"))
        self.live(born=3)  # a new process: what the earlier one left waiting died with it
        self.assertEqual(self.talk("shop", "--after", said["end"])["state"]["is"], "free")
        self.live()
        self.put(he("g", 6, "<task-notification><task-id>bg1</task-id><status>completed</status>", origin={"kind": "task-notification"}), ceo("h", 7, "Green."))
        said = self.talk("shop", "--after", said["end"])
        self.assertEqual((said["state"]["is"], said["state"]["since"]), ("free", START + 7))

    def ran(self, items):
        return [(one["text"], one["ran"]) if "ran" in one else one.get("text", "his") for one in items]

    def back(self, uid, at, *results, out=None):
        """One row of results, each (call, content, whether it failed)."""
        return {**result(uid, at, "", out), "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call, "content": said, "is_error": failed} for call, said, failed in results]}}

    def test_every_command_of_a_turn_stands_among_its_notes_as_the_machine_saw_it_end(self):
        no = "The user doesn't want to proceed with this tool use."
        ends = [("well", ("Exit code 1 is in its text", False), {"interrupted": False, "returnCodeInterpretation": "No matches found"}),
                ("badly", ("Exit code 2", True), "Error: Exit code 2"), ("badly", ("out", False), {"exitCode": 3}),
                ("stopped", ("cut", False), {"interrupted": True}), ("stopped", (no, True), "User rejected tool use"),
                ("stopped", ("<tool_use_error>Cancelled: parallel tool call Bash errored</tool_use_error>", True), None),
                ("background", ("Command did not complete within its 120s timeout and was moved to the background (ID: b9).", False), None),
                ("background", ("It goes on", False), {"backgroundTaskId": "b8"})]
        self.put(he("a", 0, "go"), ceo("n", 1, "A note.", use("r", "Read", file_path="/x"), stop="tool_use"), result("m", 1, "r", None))
        for n, (_, given, out) in enumerate(ends):
            self.put(ceo(f"b{n}", 2, use(f"c{n}", "Bash", command="ssh root@h /secret", description=f"Step {n}"), stop="tool_use"), self.back(f"r{n}", 3, (f"c{n}", *given), out=out))
        self.put(ceo("z", 9, "Done."), he("y", 10, "And now?"), ceo("x", 11, "It works."))
        said = self.talk("shop")
        self.assertEqual(self.ran(self.items(said)), ["his", "A note.", *[(f"Step {n}", end) for n, (end, *_) in enumerate(ends)], "Done.", "his", "It works."])
        self.assertNotIn("/secret", json.dumps(said))
        self.assertEqual(len({one["id"] for one in self.items(said)}), len(ends) + 5)

    def test_a_failed_run_behind_a_status_of_0_ended_badly_and_a_command_that_was_refused_never_ran(self):
        """hiddenRunFailure and toolDenialKind as Claude Code writes them; without them the row tells no refusal from a failed run, and words alone tell nothing."""
        plain, hidden = {"stdout": "FAILED (failures=1)", "interrupted": False}, "FAILED (failures=1)"
        ends = [("badly", (hidden, False), {**plain, "hiddenRunFailure": "tests"}, {}), ("badly", ("OK", False), {**plain, "hiddenRunFailure": "other"}, {}),
                ("badly", ("on", False), {**plain, "hiddenRunFailure": "tests", "backgroundTaskId": "b1"}, {}), ("well", (hidden, False), plain, {}),
                ("stopped", ("This command requires approval", True), "Error: This command requires approval", {"toolDenialKind": "user-rejected"}),
                ("badly", ("This command requires approval", True), None, {})]
        self.put(he("a", 0, "go"))
        for n, (_, given, out, more) in enumerate(ends):
            self.put(ceo(f"b{n}", 1, use(f"c{n}", "Bash", description=f"Step {n}"), stop="tool_use"))
            end = self.talk("shop")["end"]
            self.put({**self.back(f"r{n}", 2, (f"c{n}", *given), out=out), **more})
            self.assertEqual(self.ran(self.talk("shop", "--after", end)["new"]), [(f"Step {n}", ends[n][0])])
        self.assertEqual(self.ran(self.items(self.talk("shop")))[1:], [(f"Step {n}", end) for n, (end, *_) in enumerate(ends)])

    def test_commands_that_end_after_a_cursor_in_one_row_are_each_judged_by_their_own_result(self):
        self.put(he("a", 0, "go"), ceo("b", 1, use("r", "Read"), use("c1", "Bash", description="Build"), use("c2", "Bash", description="  \n "),
                                       use("c3", "Bash", command="cat /secret"), use("c4", "Bash", description="Watch", run_in_background=True), stop="tool_use"))
        said = self.talk("shop")
        self.assertEqual(self.ran(self.items(said)), ["his"], "a command that has not ended has no end to show")
        self.put(self.back("c", 2, ("r", "x", False), ("c1", "ok", False), ("c2", "Exit code 1", True), ("c3", "ok", False), ("c4", "on", False),
                           out={"interrupted": True, "exitCode": 1, "backgroundTaskId": "b1"}))
        said = self.talk("shop", "--after", said["end"])
        self.assertEqual(self.ran(said["new"]), [("Build", "well"), ("", "badly"), ("", "well"), ("Watch", "background")])
        self.assertEqual(self.talk("shop", "--after", said["end"])["new"], [])

    def test_a_command_that_never_came_back_was_stopped_in_its_own_turn(self):
        call = lambda uid, at: ceo(uid, at, use(f"use-{uid}", "Bash", description=f"Wait {uid}"), stop="tool_use")
        self.put(he("a", 0, "go"), call("b", 1))
        end = self.talk("shop")["end"]
        self.put(he("c", 2, "[Request interrupted by user for tool use]", origin=None), he("d", 3, "again"), call("e", 4), he("f", 5, "leave it"), ceo("g", 6, "Left."))
        for said in (self.items(self.talk("shop"))[1:], self.talk("shop", "--after", end)["new"]):
            self.assertEqual([(self.ran([one])[0], one["turn"]) for one in said], [(("Wait b", "stopped"), "one-1"), ("his", "one-2"), (("Wait e", "stopped"), "one-2"),
                                                                                  ("his", "one-2"), ("Left.", "one-2")])

    def test_a_login_in_any_form_is_masked_in_a_commands_words_and_plain_words_are_not(self):
        hide = ["Authorization: Bearer hunter.two", "Authorization: Basic aHVudGVyMg==", "token: Bearer hunter22", "Bearer hunter22", "-u bob:hunter2", "--user=bob:hunter2",
                "https://bob:hunter2@h.invalid/x", "MY_TOKEN=hunter2", "AWS_SECRET_ACCESS_KEY=hunter2", "--token hunter2", "--api-key 'hunter2'", "password: hunter2"]
        keep = ["Check the bearer tokens", "Read what the --token flag does", "Open http://localhost:3000/a@b", "Run python -u run.py", "Rotate the token at 10:30"]
        self.put(he("a", 0, "go"))
        for n, words in enumerate(hide + keep):
            self.put(ceo(f"b{n}", 1, use(f"c{n}", "Bash", description=f"Try {words} now"), stop="tool_use"), result(f"r{n}", 2, f"c{n}", None))
        said = [one["text"] for one in self.items(self.talk("shop"))[1:]]
        for words, text in zip(hide, said):
            self.assertIn("••••••", text, words)
            self.assertNotRegex(text, "hunter|aHVu", words)
            self.assertTrue(text.endswith("now"), text)
        self.assertEqual(said[len(hide):], [f"Try {words} now" for words in keep])

    def test_a_login_is_masked_whatever_name_or_header_stands_before_it(self):
        """What one rule takes for a login, a key's name too, keeps no other from its own; in his lines and in the answers, as in a command's words."""
        for n, words in enumerate(("auth: bearer\npassword: hunter2222", "Bearer api_key=hunter2222", "Authorization: Basic\nsecret: hunter2222", "--token password: hunter2222",
                                   "token: password: hunter2222", "-u bob:password: hunter2222", "SECRET_KEY=Bearer hunter2222", "password: hunter2222")):
            self.put(he(f"a{n}", n * 9, words), ceo(f"b{n}", n * 9 + 1, words, use(f"c{n}", "Bash", description=words), stop="tool_use"), result(f"r{n}", n * 9 + 2, f"c{n}", None), name=f"m{n}")
            said = json.dumps(self.items(self.talk("shop")), ensure_ascii=False)
            self.assertNotIn("hunter", said, words)
            self.assertGreaterEqual(said.count("••••••"), 3, words)

    def herdr(self, says):
        """A window tool that finds the shop's CEO in the state its file says: (the environment with it, its calls, that file)."""
        bins, log, status = self.work / "bin", self.work / "herdr.log", self.work / "herdr.status"
        bins.mkdir()
        status.write_text(says)
        (bins / "herdr").write_text(f"#!{sys.executable}\nimport json, sys\nfrom pathlib import Path\n"
                                    f"open({str(log)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
                                    f"if sys.argv[1:] == ['session', 'list']: print('name status\\nceo-shop running')\n"
                                    f"else: print(json.dumps({{'result': {{'agents': [{{'agent': 'claude', 'agent_status': Path({str(status)!r}).read_text().strip(), 'cwd': {str(self.shop)!r}, 'pane_id': 'w1:p2'}}]}}}}))\n")
        (bins / "herdr").chmod(0o755)
        return {"PATH": f"{bins}{os.pathsep}{self.env['PATH']}"}, log, status

    def test_honest_states_across_cursors_herdr_progress_and_shell(self):
        env, log, status = self.herdr("blocked")
        calls = lambda: len(log.read_text().splitlines()) if log.exists() else 0
        self.live(status="busy")
        self.put(he("a", 0, "go"), ceo("b", 1, use("q1", "AskUserQuestion", questions=[{"question": "Ship token=secret123456 now?"}]), use("t1", "Read"), stop="tool_use"))
        said = self.talk("shop", **env)
        self.assertEqual((said["state"]["is"], said["state"]["why"], said["state"]["for"], calls()), ("waiting", "question", "Ship token=•••••• now?", 0))
        self.put({"type": "user", "uuid": "c", "timestamp": stamp(2), "entrypoint": "cli",
                  "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}, {"type": "tool_result", "tool_use_id": "q1", "content": "yes"}]}},
                 ceo("d", 3, "Inspecting token=abcdefgh.", use("b1", "Bash", description="Push v2, api_key=xyz9876543"), stop="tool_use"))
        said = self.talk("shop", "--after", said["end"], **env)
        self.assertEqual((said["state"]["is"], said["state"]["why"], said["state"]["for"]), ("waiting", "permission", "Push v2, api_key=••••••"))
        self.assertGreaterEqual(calls(), 1)
        status.write_text("working")
        self.assertEqual(self.talk("shop", "--after", said["end"], **env)["state"]["is"], "working")
        self.put(he("s1", -7220, "long"), ceo("s2", -7200, use("m1", "Bash", description="Run migration"), stop="tool_use"), name="stuck", mode="w")
        self.live("stuck", born=-7300, status="busy")
        st = self.talk("shop", **env)
        self.assertEqual((st["state"]["is"], st["state"]["for"]), ("stuck", "Run migration"))
        self.assertEqual(self.talk("shop", "--after", st["end"], **env)["state"]["is"], "stuck")
        self.put({"type": "progress", "uuid": "p1", "timestamp": stamp(50), "data": {"type": "bash_progress"}}, name="stuck")
        self.assertEqual(self.talk("shop", "--after", st["end"], **env)["state"]["is"], "working")
        log.unlink(missing_ok=True)
        self.put(ceo("s3", 60, "Running in background."), name="stuck")
        self.live("stuck", born=-7300, status="shell")
        self.assertEqual((self.talk("shop", **env)["state"]["is"], calls()), ("tasks", 0))
        self.live("stuck", born=-7300, status="mysterious_v9")
        self.assertEqual((self.talk("shop", **env)["state"]["is"], calls()), ("free", 0))

    def test_a_waiting_state_is_as_old_as_the_call_that_asks(self):
        env, _, status = self.herdr("blocked")
        self.live(born=-20000, status="busy")
        self.put(he("a", -10800, "go"), ceo("b", -10790, use("t1", "Bash", description="Build"), stop="tool_use"), result("c", -100, "t1", None))
        said = self.talk("shop", **env)  # blocked, and no call tells on what: no older than the last thing the CEO did
        self.assertEqual((said["state"]["why"], said["state"]["since"]), ("permission", START - 100))
        self.put(ceo("d", -60, use("t2", "Edit"), stop="tool_use"))
        state = self.talk("shop", "--after", said["end"], **env)["state"]
        self.assertEqual((state["why"], state["since"]), ("permission", START - 60))
        status.write_text("working")
        self.assertEqual(self.talk("shop", **env)["state"], {"is": "working", "since": START - 10800, "for": ""})
        self.put(result("e", -50, "t2", None), ceo("f", -40, use("p", "ExitPlanMode"), stop="tool_use"), ceo("g", -39, use("t3", "Read"), stop="tool_use"))
        for args in ((), ("--after", said["end"])):
            self.assertEqual(self.talk("shop", *args, **env)["state"], {"is": "waiting", "why": "plan", "since": START - 40, "for": ""})

    def test_only_the_ceos_own_rows_are_movement(self):
        env, _, _ = self.herdr("working")
        self.live(born=-20000, status="busy")
        self.put(he("a", -7220, "go"), ceo("b", -7200, use("m", "Bash", description="Run migration"), stop="tool_use"))
        end, stuck = self.talk("shop", **env)["end"], {"is": "stuck", "since": START - 7220, "moved": START - 7200, "for": "Run migration"}
        queued = lambda uid, at, kind: {"type": "attachment", "uuid": uid, "timestamp": stamp(at),
                                        "attachment": {"type": "queued_command", "prompt": "are you there?", "origin": {"kind": kind}}}
        for row in ({"type": "queue-operation", "operation": "enqueue", "timestamp": stamp(1), "content": "are you there?"},
                    {"type": "queue-operation", "operation": "remove", "timestamp": stamp(2)}, queued("c", 3, "human"), queued("d", 4, "peer"),
                    {"type": "system", "subtype": "local_command", "uuid": "e", "timestamp": stamp(5), "content": "<command-name>/cost</command-name>"},
                    {**he("f", 6, "<bash-input>ls</bash-input>"), "origin": None}, he("g", 7, "news", origin={"kind": "peer", "from": "x"})):
            self.put(row)
            for args in ((), ("--after", end)):
                self.assertEqual(self.talk("shop", *args, **env)["state"], stuck, (row, args))
        self.put({"type": "call-started", "toolUseId": "m", "timestamp": stamp(8)})
        self.assertEqual(self.talk("shop", "--after", end, **env)["state"]["is"], "working")
        self.put(he("h", 9, "stop that, do this"))  # taken up, not queued: the turn begins with it, and nothing is pending
        self.assertEqual(self.talk("shop", "--after", end, **env)["state"], {"is": "working", "since": START + 9, "for": ""})

    def test_a_row_that_tells_no_time_hides_no_movement_before_it(self):
        env, _, _ = self.herdr("working")
        back = result("r", 51, "m", None)
        for name, last in (("blob", json.dumps({"type": "api-request-blob", "sessionId": "x", "hash": "h", "message": back["message"]}, separators=(",", ":"))),
                           ("cut", json.dumps(back, separators=(",", ":"))[:-9]),
                           ("number", json.dumps({"type": "progress", "uuid": "n", "timestamp": START + 51}, separators=(",", ":")))):
            with self.subTest(name):
                self.live(name, born=-20000, status="busy")
                self.put(he("a", -7220, "go"), ceo("b", -7200, use("m", "Bash", description="Run migration"), stop="tool_use"), name=name)
                end = self.talk("shop", **env)["end"]
                for moves, state in (((), {"is": "stuck", "since": START - 7220, "moved": START - 7200, "for": "Run migration"}),
                                     (({"type": "progress", "uuid": "p", "timestamp": stamp(50)},), {"is": "working", "since": START - 7220, "for": "Run migration"})):
                    self.put(*moves, name=name)
                    with open(self.file(name), "a") as file:
                        file.write(last + "\n")
                    for args in ((), ("--after", end)):
                        self.assertEqual(self.talk("shop", *args, **env)["state"], state, args)

    def test_nothing_an_earlier_process_left_is_the_state_of_the_present_one(self):
        env, log, _ = self.herdr("blocked")
        go = he("a", -7300, "go")
        for name, *rows in (("question", go, ceo("b", -7200, use("q", "AskUserQuestion", question="Ship?"), stop="tool_use")),
                            ("plan", go, ceo("b", -7200, use("q", "ExitPlanMode"), stop="tool_use")),
                            ("call", go, ceo("b", -7200, "On it.", use("q", "Bash", description="Push"), stop="tool_use")),
                            ("error", go, ceo("b", -7200, "API error", isApiErrorMessage=True))):
            with self.subTest(name):
                log.unlink(missing_ok=True)
                self.put(*rows, name=name)
                self.live(name, born=-9000)
                before = self.talk("shop", **env)
                self.assertIn(before["state"]["is"], ("waiting", "error"))
                self.live(name, born=-60, status="idle")
                log.unlink(missing_ok=True)
                self.put({"type": "attachment", "uuid": "c", "timestamp": stamp(-59), "attachment": {"type": "environment"}}, name=name)
                for args in ((), ("--after", before["end"])):
                    self.assertEqual((self.talk("shop", *args, **env)["state"], log.exists()), ({"is": "free", "since": START - 60}, False))
                self.put(he("d", -30, "<task-notification>", origin={"kind": "task-notification"}), name=name)  # wakes the new one: a turn of its own
                for args in ((), ("--after", before["end"])):
                    self.assertEqual(self.talk("shop", *args)["state"], {"is": "working", "since": START - 30, "for": ""})

    def test_a_split_tail_is_dropped_and_a_closed_chat_dated_across_a_follow_up(self):
        self.put(he("a", 0, "hello"), he("b", 10, "Account switch: on account b"))
        said = self.talk("shop")
        self.put(he("c", 11, "its second half"))
        said = self.talk("shop", "--after", said["end"])
        self.assertEqual((said["new"], said["state"]), ([], {"is": "closed", "since": START}))

    def test_a_cut_file_or_a_new_chat_answers_a_whole_page(self):
        self.put(he("a", 0, "one"), he("b", 5, "two"), mtime=START)
        end = self.talk("shop")["end"]
        self.put(he("headless", 9, "x", entrypoint="sdk-cli"), name="run")
        self.assertEqual(self.talk("shop", "--after", end)["new"], [])
        self.put(he("c", 9, "x"), mode="w", mtime=START)
        self.assertEqual([one["id"] for one in self.items(self.talk("shop", "--after", end))], ["c"])
        end = self.talk("shop")["end"]
        self.put(he("d", 9, "fresh"), name="two", mtime=START - 99)
        self.live("two")
        said = self.talk("shop", "--after", end)
        self.assertEqual([(part["chat"], part["live"]) for part in said["parts"]], [("one", False), ("two", True)])
        self.put(mode="w")
        self.put(mode="w", name="two")
        self.assertEqual(self.talk("shop", "--after", end), {"project": "shop", "found": False})

    def test_the_session_spoken_to_last_is_the_live_one_and_a_dead_one_or_a_headless_one_is_none(self):
        self.put(he("a", 0, "one"), name="one", mtime=START)
        self.put(he("b", 0, "two"), name="two", mtime=START - 9)
        self.live("two", file="b", prompted=5)
        self.live("one", file="c", prompted=4)
        self.live("one", file="d", prompted=9, kind="print")
        self.live("one", file="e", prompted=9, pid=-1)
        self.live("one", file="f", prompted=9, cwd="/elsewhere")
        (self.home / ".claude" / "sessions" / "g.json").write_text("[")
        self.assertEqual(self.talk("shop")["parts"][-1]["chat"], "two")

    def test_claude_config_dir_and_a_linked_folder_are_followed(self):
        linked, root = self.work / "link", self.work / "config"
        linked.symlink_to(self.shop)
        self.fleet([dict(name="shop", host="h", folder=str(linked))])
        self.put(he("a", 0, "at home"))
        self.assertEqual(self.items(self.talk("shop"))[0]["id"], "a")
        self.assertFalse(self.talk("shop", CLAUDE_CONFIG_DIR=str(root))["found"])
        shutil.copytree(self.home / ".claude", root)
        self.assertTrue(self.talk("shop", CLAUDE_CONFIG_DIR=str(root))["found"])

    def test_a_led_project_shows_its_leaders_talk_and_a_circle_or_a_missing_leader_shows_none(self):
        self.put(he("a", 0, "hi"))
        one = lambda name, **more: dict(name=name, host="h", folder=str(self.work / name), **more)
        self.fleet([one("shop"), one("annex", led_by="shop"), one("shed", led_by="annex"), one("a", led_by="b"), one("b", led_by="a"),
                    one("self", led_by="self"), one("lost", led_by="nobody"), one("far", ssh="far.invalid", kernel="/k/ceo.py")])
        self.assertEqual([self.talk(name)["shared"] for name in ("shop", "annex", "shed")], [None, "shop", "shop"])
        for name in ("a", "self", "lost", "far", "unknown"):
            self.assertEqual(self.talk(name), {"project": name, "found": False})

    def test_wrong_usage_exits_2_with_one_line_and_an_unread_fleet_1(self):
        self.put(he("a", 0, "hi"))
        forged = base64.urlsafe_b64encode(b'{"chat":"one","at":-1}').decode()
        for args in ((), ("",), ("../shop",), (".shop",), ("a\nb",), ("shop", "--before"), ("shop", "--other", "x"), ("shop", "x"),
                     ("shop", "--before", "one"), ("shop", "--after", "é"), ("shop", "--after", "one:5"), ("shop", "--after", forged)):
            done = self.run_it(*args)
            self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (2, "", 1), (args, done.stderr))
        (self.work / "fleet.json").unlink()
        done = self.run_it("shop")
        self.assertEqual((done.returncode, done.stdout, len(done.stderr.splitlines())), (1, "", 1), done.stderr)


if __name__ == "__main__":
    unittest.main()
