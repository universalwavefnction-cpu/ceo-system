"""The roll call's reading travels: the real board pull (tools/fleet.py) takes it where the list of projects lives and
leaves it as rollcall.json in the CEO home of each remote host, where the real tools/rollcall.py, with no list there,
prints it, and an idle wake is handed it. Only ssh is stood in: it runs each command in a scratch home of its own for
each host, with that HOME and none of this host's CEO_HOME, as a login there would, and logs what it was given."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import test_rollcall
import test_wake_reads_the_book
from tools import wake

ROOT = Path(__file__).resolve().parent
FLEET, ROLLCALL = ROOT / "tools" / "fleet.py", ROOT / "tools" / "rollcall.py"
NO_SENTENCE = "No sentence stands for the book yet: ceo.py say"
FAR, NEAR, DRY, DOWN = "far.example.invalid", "near.example.invalid", "dry.example.invalid", "down.example.invalid"
# ssh: a host named down.* cannot be reached; any other runs the command in $TRAVELS_THERE/<target>, its home there.
SSH = '''import json, os, subprocess, sys
args = sys.argv[1:]
while args[0] == "-o":
    args = args[2:]
given = sys.stdin.buffer.read()
with open(os.environ["TRAVELS_LOG"], "a") as log:
    log.write(json.dumps({"args": sys.argv[1:], "stdin": given.decode("utf-8", "replace")}) + "\\n")
if args[0].startswith("down."):
    sys.stderr.write("ssh: connect to host " + args[0] + " port 22: Connection refused\\n")
    sys.exit(255)
there = os.path.join(os.environ["TRAVELS_THERE"], args[0])
env = {key: value for key, value in os.environ.items() if key != "CEO_HOME"}
env["HOME"] = there
sys.exit(subprocess.run(["sh", "-c", " ".join(args[1:])], cwd=there, env=env, input=given).returncode)
'''


def taken(command):
    """Whether a logged ssh command is the one that leaves the roll call's reading."""
    return "rollcall.json" in command["args"][-1]


class Travels(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name).resolve()
        self.here, self.there, self.log = self.tmp / "here", self.tmp / "there", self.tmp / "ssh.jsonl"
        stand_ins = self.tmp / "bin"
        for folder in (self.here, self.there, stand_ins):
            folder.mkdir()
        (stand_ins / "ssh").write_text(f"#!{sys.executable}\n{SSH}")
        (stand_ins / "ssh").chmod(0o755)
        (stand_ins / "python3").symlink_to(sys.executable)  # the python3 every host's PATH gives
        self.env = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "CEO_"))}
        self.env.update(CEO_HOME=str(self.here), TRAVELS_LOG=str(self.log), TRAVELS_THERE=str(self.there),
                        PATH=f"{stand_ins}{os.pathsep}{os.environ.get('PATH', '')}", PYTHONDONTWRITEBYTECODE="1",
                        CLAUDE_CONFIG_DIR=str(self.tmp / "claude"), GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="Stub", GIT_AUTHOR_EMAIL="stub@example.invalid",
                        GIT_COMMITTER_NAME="Stub", GIT_COMMITTER_EMAIL="stub@example.invalid")
        self.made = 0

    def host(self, target):
        """The home of target there, made."""
        (home := self.there / target).mkdir(exist_ok=True)
        return home

    def project(self, path, files=None, say=None):
        """A git repository at path holding files, and the book's sentence when say is given."""
        path.mkdir(parents=True)
        for rel, text in (files or {}).items():
            (path / rel).parent.mkdir(parents=True, exist_ok=True)
            (path / rel).write_text(text)
        (path / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nnight = ""\ncleaner = ""\n')
        for args in (["init", "-q", "-b", "main"], ["config", "gc.auto", "0"], ["add", "-A"], ["commit", "-qm", "init"]):
            subprocess.run(["git", *args], cwd=path, env=self.env, check=True, capture_output=True)
        if say is not None:
            said = subprocess.run([sys.executable, "-B", str(ROOT / "ceo.py"), "say", say], cwd=path, env=self.env,
                                  capture_output=True, text=True, timeout=120)
            self.assertEqual(said.returncode, 0, said.stderr)
        return path

    def printing(self, name, host, book, local=False):
        """(python, kernel) whose board prints a status file of name: a stand-in python for a local entry, which runs
        this kernel's ceo.py, else a stand-in kernel copy for a remote one."""
        self.made += 1
        data = self.tmp / f"status-{self.made}.json"
        at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        data.write_text(json.dumps({"ceo": name, "host": host, "time": at, "status": {}, "wave": {}, "book": book},
                                   indent=2) + "\n")
        script = self.tmp / f"prints-{self.made}"
        script.write_text(f"#!/bin/sh\ncat '{data}'\n" if local else
                          f"import sys\nsys.stdout.buffer.write(open({str(data)!r}, 'rb').read())\n")
        script.chmod(0o755)
        return (str(script), None) if local else (sys.executable, str(script))

    def pull(self, ceos, *more):
        (self.here / "fleet.json").write_text(json.dumps({"timeout": 60, "ceos": ceos}))
        done = subprocess.run([sys.executable, "-B", str(FLEET), "pull", *more], cwd=self.tmp, env=self.env,
                              capture_output=True, text=True, timeout=300)
        return done.returncode, (done.stdout + done.stderr).splitlines()

    def rollcall(self, home):
        done = subprocess.run([sys.executable, "-B", str(ROLLCALL)], cwd=self.tmp, env=dict(self.env, CEO_HOME=str(home)),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        return done.returncode, done.stdout, done.stderr

    def commands(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_the_pull_leaves_the_reading_on_a_remote_host(self):
        far = self.host(FAR)
        orchard = self.project(self.tmp / "orchard", {"intents/shut.md": test_rollcall.SHUT,
                                                      "intents/shut.closed": "Closed by hand.\n"},
                               say="All previous intents are closed.")
        for name in ("harbor", "harbor-two"):
            self.project(far / name)
        ceos = [dict(name="orchard", host="lab", folder=str(orchard), python=sys.executable)]
        ceos += [dict(name=name, host="far", ssh=FAR, folder=f"~/{name}", kernel=str(ROOT / "ceo.py"),
                      python=sys.executable) for name in ("harbor", "harbor-two")]
        code, lines = self.pull(ceos)
        self.assertEqual(code, 0, lines)
        self.assertEqual([line for line in lines if "roll call" in line], [], lines)
        left = far / ".ceo" / "rollcall.json"
        raw = left.read_bytes()
        self.assertEqual(raw.count(b"\n"), 1, raw)
        self.assertTrue(raw.endswith(b"\n"), raw)
        found = json.loads(raw)
        self.assertEqual(list(found), ["at", "projects", "keep", "lack"])
        self.assertEqual((found["projects"], found["keep"], found["lack"]), (3, 1, {NO_SENTENCE: 2}))
        self.assertTrue(found["at"].endswith("+00:00"), found["at"])
        age = datetime.now(timezone.utc) - datetime.fromisoformat(found["at"])
        self.assertTrue(timedelta(0) <= age < timedelta(minutes=5), found["at"])
        self.assertEqual(list((far / ".ceo").glob(".rollcall.json.*")), [], "a half-written reading is left")
        self.assertFalse((self.here / "rollcall.json").exists(), "the reading was left where the list lives")
        # One more connection for the host, whatever it holds, with the reading on stdin and never in an argument.
        leaving = [command for command in self.commands() if taken(command)]
        self.assertEqual(len(leaving), 1, leaving)
        self.assertEqual(leaving[0]["args"][-2], FAR)
        self.assertEqual(leaving[0]["stdin"].encode(), raw)
        for command in self.commands():
            self.assertNotIn(found["at"], " ".join(command["args"]))
            self.assertNotIn(NO_SENTENCE, " ".join(command["args"]))
        # There, where no list of projects is, the roll call prints it.
        code, out, err = self.rollcall(far / ".ceo")
        self.assertEqual((code, err), (0, ""), out + err)
        self.assertRegex(out, r"\AThe roll call, read [01] min ago where the list of projects lives: 1 of 3 projects "
                              r"keep the book\.\n")
        self.assertEqual(out.splitlines()[1:], [f"2 lack: {NO_SENTENCE}"])
        # The next pass replaces it whole, by one more connection again.
        before = left.stat().st_ino
        code, lines = self.pull(ceos)
        self.assertEqual(code, 0, lines)
        self.assertNotEqual(left.stat().st_ino, before, "the reading was written over in place")
        self.assertEqual(len([command for command in self.commands() if taken(command)]), 2)

    def test_the_reading_names_no_project(self):
        secrets = ("orchard-secret", "harbor-secret", "orchard-grove", "harbor-bay", "lab-secret", "dock-secret",
                   "far-secret", "ops@", "127.0.0.1", "/", "~")
        target = "ops@far-secret.example.invalid"
        far = self.host(target)
        (far / "Harbor-Bay").mkdir()
        (self.tmp / "Orchard-Grove").mkdir()
        shared = "`orders/001-a.md`: it names no step"
        orchard = {"says": {"text": "A sentence."}, "missing": [
            shared, "`intents/orchard-secret.md` has 2 step lines with no `#<key>` under `## Map`",
            "Orchard-Secret waits on harbor-secret's plan at ~/Harbor-Bay/plans/x.md.",
            "the order sent by ops@far-secret.example.invalid from 127.0.0.1 names no step",
            "lab-secret and dock-secret hold it (see Orchard-Grove)",
            "a reason\x1b[31m with\u2028two lines\x85 and a hidden orchard\u200b-secret",
            "\ud800 a broken character", "a long reason " + "word " * 60,
            *(f"reason number {at}" for at in range(25))]}
        harbor = {"missing": [shared, "HARBOR-SECRET's folder ~/Harbor-Bay is dock-secret's"]}
        python, _ = self.printing("orchard-secret", "lab-secret", orchard, local=True)
        far_python, kernel = self.printing("harbor-secret", "dock-secret", harbor)
        code, lines = self.pull([
            dict(name="orchard-secret", host="lab-secret", folder=str(self.tmp / "Orchard-Grove"), python=python),
            dict(name="harbor-secret", host="dock-secret", ssh=target, folder="~/Harbor-Bay", kernel=kernel,
                 python=far_python)])
        self.assertEqual(code, 0, lines)
        raw = (far / ".ceo" / "rollcall.json").read_bytes()
        self.assertEqual(raw.count(b"\n"), 1, raw)
        for secret in secrets:
            self.assertNotIn(secret.encode(), raw.lower(), f"the reading names {secret}")
        found = json.loads(raw)
        self.assertEqual((found["projects"], found["keep"]), (2, 0))
        lack = found["lack"]
        self.assertEqual(len(lack), 20, lack)
        self.assertEqual(next(iter(lack.items())), ("`\u2026`: it names no step", 2), "the most lacked is not first")
        for what in lack:
            self.assertTrue(0 < len(what) <= 120, what)
            self.assertEqual(what, " ".join(what.split()), what)
            self.assertFalse([ch for ch in what if unicodedata.category(ch)[0] == "C"], repr(what))
        self.assertIn("a reason [31m with two lines and a hidden \u2026", lack)  # its controls gone, its name too
        self.assertIn("\u2026 waits on \u2026's plan at \u2026.", lack)
        self.assertIn("the order sent by \u2026 from \u2026 names no step", lack)
        code, out, err = self.rollcall(far / ".ceo")
        self.assertEqual((code, err), (0, ""), out + err)
        self.assertIn("0 of 2 projects keep the book.", out.splitlines()[0])
        self.assertEqual(len(out.splitlines()), 21, out)

    def test_a_python_named_from_its_folder_leaves_the_reading_where_its_status_file_is_read(self):
        far = self.host(FAR)
        two = self.project(far / "harbor-two")
        (two / "bin").mkdir()
        (two / "bin" / "python3").symlink_to(sys.executable)  # a python that only its project's folder names
        # The host's first entry reads no status file, its folder gone; the second does, by bin/python3 in its own.
        code, lines = self.pull([dict(name="harbor", host="far", ssh=FAR, folder="~/gone", kernel=str(ROOT / "ceo.py")),
                                 dict(name="harbor-two", host="far", ssh=FAR, folder=str(two), kernel=str(ROOT / "ceo.py"),
                                      python="bin/python3")])
        self.assertEqual(code, 0, lines)
        self.assertEqual(json.loads((self.here / "board" / "harbor-two.json").read_text())["ceo"], "harbor-two")
        self.assertFalse((self.here / "board" / "harbor.json").exists(), lines)
        self.assertEqual([line for line in lines if "roll call" in line], [], lines)
        found = json.loads((far / ".ceo" / "rollcall.json").read_text())
        self.assertEqual((found["projects"], found["keep"], found["lack"]),
                         (2, 0, {"not reached (last reading: never)": 1, NO_SENTENCE: 1}))
        leaving = [command for command in self.commands() if taken(command)]
        self.assertEqual(len(leaving), 1, leaving)
        self.assertTrue(leaving[0]["args"][-1].startswith(f"cd {two}; bin/python3 -c "), leaving[0]["args"][-1])
        self.assertEqual(list(two.rglob("rollcall.json")), [], "the reading was left in the project, not the CEO home")

    def test_a_host_whose_folder_is_gone_still_gets_the_reading(self):
        far, near, dry = self.host(FAR), self.host(NEAR), self.host(DRY)
        (near / "dock").write_text("a file where the project's folder was")  # cd there fails too: not a folder
        (self.tmp / "shop").mkdir()
        python, _ = self.printing("shop", "lab", {"says": {"text": "A sentence."}, "missing": []}, local=True)
        kernel = str(ROOT / "ceo.py")
        code, lines = self.pull([
            dict(name="shop", host="lab", folder=str(self.tmp / "shop"), python=python),
            dict(name="harbor", host="far", ssh=FAR, folder=str(far / "harbor"), kernel=kernel, python=sys.executable),
            dict(name="dock", host="near", ssh=NEAR, folder="~/dock", kernel=kernel),  # the python3 of the host's PATH
            dict(name="well", host="dry", ssh=DRY, folder="~/well", kernel=kernel, python=".venv/bin/python")])
        self.assertEqual(code, 0, lines)
        self.assertEqual(sorted(path.name for path in (self.here / "board").glob("*.json")), ["shop.json"], lines)
        # Neither folder can be entered, yet each python runs from the login's home and keeps the reading, whole.
        raws = [(home / ".ceo" / "rollcall.json").read_bytes() for home in (far, near)]
        self.assertEqual(raws[0], raws[1], "the reading was taken twice")
        found = json.loads(raws[0])
        self.assertEqual((found["projects"], found["keep"], found["lack"]), (4, 1, {"not reached (last reading: never)": 3}))
        code, out, err = self.rollcall(near / ".ceo")
        self.assertEqual((code, err), (0, ""), out + err)
        self.assertIn("1 of 4 projects keep the book.", out.splitlines()[0])
        self.assertFalse((far / "harbor").exists(), "the folder that is gone was made")
        self.assertEqual((near / "dock").read_text(), "a file where the project's folder was")
        # A python named from a folder that is gone runs nowhere else: one line, and the other hosts keep theirs.
        said = [line for line in lines if "roll call" in line]
        self.assertEqual(len(said), 1, lines)
        self.assertTrue(said[0].startswith(f"the roll call's reading was not left on {DRY}: exited 127: "), said)
        self.assertIn(".venv/bin/python", said[0])
        self.assertFalse((dry / ".ceo").exists())
        leaving = [command for command in self.commands() if taken(command)]
        self.assertEqual(sorted(command["args"][-2] for command in leaving), sorted([FAR, NEAR, DRY]))

    def test_a_path_holding_spaces_is_left_out_whole(self):
        far = self.host(FAR)
        (far / "harbor").mkdir()
        book = {"says": {"text": "A sentence."}, "missing": [
            "`orders/001 moonlit order.md` serves `step one` of `intents/moonlit plan.md` and says neither `finishes` "
            "nor `part`: ceo.py serves --declare orders/001 moonlit order.md=finishes|part",
            "`C:\\Users\\moonlit secret\\notes.md` is unreadable", "it waits on ~/Moonlit Bay/moonlit plans/x y.md.",
            "it waits on (see ~/moonlit a), then `#<key>`", "it names `intents/moonlit draft.md",
            "`deploy@moonlit host:~/moonlit` and dock moonlit@lab hold it"]}
        far_python, kernel = self.printing("harbor", "far", book)
        code, lines = self.pull([dict(name="harbor", host="far", ssh=FAR, folder="~/harbor", kernel=kernel,
                                      python=far_python)])
        self.assertEqual(code, 0, lines)
        raw = (far / ".ceo" / "rollcall.json").read_text()
        self.assertNotIn("moonlit", raw.lower(), "a piece of a path holding spaces is in the reading")
        self.assertEqual(json.loads(raw)["lack"], {
            "`\u2026` serves `step one` of `\u2026` and says neither `finishes` nor `part`: ceo.py serves --declare "
            "\u2026": 1, "`\u2026` is unreadable": 1, "it waits on \u2026.": 1, "it waits on (see \u2026 `#<key>`": 1,
            "it names `\u2026": 1, "`\u2026` and dock \u2026 hold it": 1})
        code, out, err = self.rollcall(far / ".ceo")
        self.assertEqual((code, err), (0, ""), out + err)
        self.assertIn("0 of 1 projects keep the book.", out.splitlines()[0])
        self.assertEqual(len(out.splitlines()), 7, out)

    def test_a_host_that_refuses_the_reading_costs_the_pull_nothing(self):
        far, _ = self.host(FAR), self.host(DOWN)
        (far / "blog").mkdir()
        (self.tmp / "shop").mkdir()
        book = {"says": {"text": "A sentence."}, "missing": []}
        python, _ = self.printing("shop", "lab", book, local=True)
        far_python, kernel = self.printing("blog", "far", book)
        ceos = [dict(name="shop", host="lab", folder=str(self.tmp / "shop"), python=python),
                dict(name="blog", host="far", ssh=FAR, folder="~/blog", kernel=kernel, python=far_python),
                dict(name="gone", host="down", ssh=DOWN, folder="~/gone", kernel="~/k/ceo.py")]
        refused = f"the roll call's reading was not left on {FAR}: "
        unreached = (f"the roll call's reading was not left on {DOWN}: exited 255: ssh: connect to host {DOWN} port 22: "
                     "Connection refused")
        clock = re.compile(r"^fleet: \S+: ")  # the pull's own last line tells the time of its host's clock

        def kept():
            files = sorted((self.here / "board").glob("*.json")) + [self.here / "modules" / "tokens" / "data.json"]
            return {path.relative_to(self.here).as_posix(): path.read_bytes() for path in files}

        (far / ".ceo").write_text("a file where the CEO home belongs")  # the host refuses: no folder for it there
        code, lines = self.pull(ceos, "--now", "2026-12-02T10:00:00+03:00")
        refusing = [line for line in lines if line.startswith(refused)]
        self.assertEqual(len(refusing), 1, lines)
        self.assertIn("rollcall.json could not be written", refusing[0])
        self.assertEqual(lines.count(unreached), 1, lines)
        first = (code, [clock.sub("fleet: ", line) for line in lines if line not in refusing], kept())
        self.assertEqual((far / ".ceo").read_text(), "a file where the CEO home belongs")
        (far / ".ceo").unlink()
        code, lines = self.pull(ceos, "--now", "2026-12-02T10:00:00+03:00")
        self.assertEqual([line for line in lines if line.startswith(refused)], [], lines)
        self.assertEqual(lines.count(unreached), 1, lines)
        self.assertEqual((code, [clock.sub("fleet: ", line) for line in lines], kept()), first,
                         "a host refusing the reading changed the exit, a line besides its own, or a file")
        self.assertEqual(first[0], 0, lines)
        self.assertTrue(lines[-1].startswith("fleet: ") and lines[-1].endswith(": 2 of 3 CEOs pulled, 2 status files"), lines)
        self.assertTrue((far / ".ceo" / "rollcall.json").is_file())

    def test_an_idle_wake_is_handed_the_travelled_reading(self):
        woken = test_wake_reads_the_book.WakeReadsTheBook("test_an_idle_wake_is_handed_the_roll_call")
        woken.setUp()  # a scratch project with an open intent and nothing running, whose host holds no list
        self.addCleanup(woken.doCleanups)
        far = self.host(FAR)
        (far / "harbor").mkdir()
        (self.tmp / "orchard").mkdir()
        python, _ = self.printing("orchard", "lab", {"missing": ["`intents/orchard.md` has 1 step line with no "
                                                                 "`#<key>` under `## Map`"]}, local=True)
        far_python, kernel = self.printing("harbor", "far", {"says": {"text": "A sentence."}, "missing": []})
        code, lines = self.pull([dict(name="orchard", host="lab", folder=str(self.tmp / "orchard"), python=python),
                                 dict(name="harbor", host="far", ssh=FAR, folder="~/harbor", kernel=kernel,
                                      python=far_python)])
        self.assertEqual(code, 0, lines)
        woken.home = far / ".ceo"
        woken.env["CEO_HOME"] = str(woken.home)
        self.assertFalse((woken.home / "fleet.json").exists())
        handed = woken.woken()[wake.ROLL]
        code, printed, err = self.rollcall(woken.home)
        self.assertEqual((code, err), (0, ""), printed + err)
        ages = re.compile(r"read [0-9]+ min ago")  # the one part that moves between the wake and this reading
        self.assertEqual(ages.sub("read ago", handed), ages.sub("read ago", printed.rstrip()))
        self.assertEqual(ages.sub("read ago", handed).splitlines(), [
            "The roll call, read ago where the list of projects lives: 1 of 2 projects keep the book.",
            "1 lack: `\u2026` has 1 step line with no `#<key>` under `## Map`", f"1 lack: {NO_SENTENCE}"])

    def test_where_a_list_exists_the_roll_call_prints_what_it_printed_and_reads_no_reading(self):
        (self.tmp / "shop").mkdir()
        python, _ = self.printing("shop", "lab", {"missing": ["`intents/shop.md` has a line"]}, local=True)
        code, lines = self.pull([dict(name="shop", host="lab", folder=str(self.tmp / "shop"), python=python)])
        self.assertEqual(code, 0, lines)
        before = self.rollcall(self.here)
        self.assertEqual(before, (1, f"shop: `intents/shop.md` has a line; {NO_SENTENCE}\n0 of 1 projects keep the book\n",
                                  ""))
        (self.here / "rollcall.json").write_text('{"at": ')
        watched = ("import runpy, sys\nsys.addaudithook(lambda event, args: event == 'open' and 'rollcall.json' in "
                   "str(args[0]) and sys.exit('rollcall.json was opened'))\nsys.argv = [sys.argv[1]]\n"
                   "runpy.run_path(sys.argv[0], run_name='__main__')\n")
        done = subprocess.run([sys.executable, "-B", "-c", watched, str(ROLLCALL)], cwd=self.tmp, env=self.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout, done.stderr), before)


if __name__ == "__main__":
    unittest.main()
