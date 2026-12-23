"""What a member with an `act` prepares waits for the owner's press (order 1137): the piece's row on main beside its run's, how the
book's rows fold into its state, whose answer counts, a yes that runs the act once on the bytes he saw, a no, and back. The road from
the Mac, the board and the tick's passes are proven end to end by the order's own check."""
import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ceo_press
import ceo_staff
from ceo_base import Refused, claim

KERNEL = Path(__file__).resolve().parent
GIT = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@t.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid"}
# The member writes and says what plan.json holds; the act adds the bytes it is given to a file outside the project.
MEMBER = r"""
import json, os, sys, time
from pathlib import Path
here = Path(sys.argv[1]); (here / "told").write_text(sys.stdin.read(), errors="surrogateescape")
plan = json.loads((here / "plan.json").read_text())
if plan["file"]: Path(plan["file"]).write_text(plan["text"])
for line in plan["says"]: sys.stdout.buffer.write(os.fsencode(line) + b"\n")
sys.exit(plan["exit"])
"""
SEND = r"""
import json, sys, time
from pathlib import Path
here, how, file = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[-1])
with open(here / "sent", "a") as out: out.write(json.dumps([file.name, file.read_text()]) + "\n")
if how == "slow": time.sleep(60)
print("artifact: x\npress: y\nsent it"); sys.exit(3 if how == "fail" else 0)
"""


STAMP = {"at": "2026-12-23T00:00:00+00:00", "main": "0" * 40}  # what every row of the book holds


def signed(key, *parts):
    text = "".join(f"{part}\n" for part in parts).encode("utf-8", "surrogateescape")
    return subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", "ceo-press"], input=text, capture_output=True, check=True).stdout


def row(staff="poster", file="a.md", what="Sends it.", act="send", uses="", data="one", once="1", **more):
    one = {"staff": staff, "file": file, "what": what, "act": act, "uses": uses, "bytes": ceo_press.digest(data.encode()), "once": once}
    return {"piece": ceo_press.key_of(one), **one, **STAMP, **more}


def folded(*rows):
    return ceo_press.fold("".join((one if isinstance(one, str) else json.dumps(one)) + "\n" for one in rows))


class Rules(unittest.TestCase):
    """The declared field, and the rows of the book read into states, with no project at all."""
    def test_an_act_is_a_command_of_a_member_that_prepares_a_file(self):
        good = {"trade": "t", "command": "c"}
        self.assertIsNone(ceo_staff.refusal("poster", {**good, "act": "send --to 'the list'"}))
        for act in ("", "  ", "send 'it", "send\0it", 3, True, None, ["send"]):
            self.assertIn("act", ceo_staff.refusal("poster", {**good, "act": act}) or "", repr(act))
        self.assertIn("act", ceo_staff.refusal("scribe", {**good, "act": "send"}))
        self.assertIn("act", ceo_staff.refusal("architect", {**good, "act": "send"}))

    def test_a_piece_goes_from_waiting_to_one_end_and_a_row_out_of_turn_changes_nothing(self):
        one = row()
        key, said = one["piece"], lambda state, **more: {"pressed": one["piece"], "state": state, **STAMP, **more}
        ends = lambda *rows: tuple(folded(one, *rows)[key][name] for name in ("state", "said"))
        self.assertEqual(ends(), ("waiting", ""))
        self.assertEqual(ends(said("no")), ("no", ""))
        self.assertEqual(ends(said("yes"), said("done", said="sent it")), ("done", "sent it"))
        self.assertEqual(ends(said("yes"), said("failed", said="no road")), ("failed", "no road"))
        self.assertEqual(ends(said("yes"), said("no")), ("no", ceo_press.UNSURE), "a no after a yes says that the act may be done")
        for rows in ((said("done"),), (said("waiting"),), (said("back"),), (said(["yes"]),), ({"pressed": [key], "state": "yes", **STAMP},)):
            self.assertEqual(ends(*rows), ("waiting", ""), rows)
        for rows in ((said("no"), said("yes")), (said("no"), one), (said("no"), one, said("yes"))):
            self.assertEqual(ends(*rows)[0], "no", f"an ended piece is opened again by {rows}")
        self.assertEqual(ends(said("yes"), said("yes"), one, said("done", said="s"), said("no"))[0], "done")

    def test_a_key_stands_for_all_he_is_shown(self):
        one = row()
        for name, other in (("staff", "b"), ("file", "b.md"), ("what", "Nothing."), ("act", "rm"), ("uses", "0 x"), ("bytes", "0"), ("once", "2")):
            self.assertEqual(folded({**one, name: other}), {}, f"a row whose {name} is another one still stands under its key")
            self.assertEqual(folded({**one, name: 7}, {k: v for k, v in one.items() if k != name}), {}, name)
        self.assertEqual(list(folded("not json", "[]", "{}", '{"piece": NaN}', one)), [one["piece"]])

    def test_a_newer_piece_takes_the_place_of_the_one_that_waits_with_its_file_or_was_sent_back(self):
        a, b, other, theirs = row(), row(file="b.md"), row(data="two", once="2"), row(staff="writer")
        keys = lambda *rows: set(folded(*rows))
        self.assertEqual(keys(a, b, theirs, other), {b["piece"], theirs["piece"], other["piece"]})
        self.assertEqual(keys(a, b, row(file="c.md", back=a["piece"])), {b["piece"], row(file="c.md")["piece"]})
        self.assertIn(a["piece"], keys(a, row(staff="writer", file="c.md", back=a["piece"])), "a member takes another's piece away")
        pressed = {"pressed": a["piece"], "state": "yes", **STAMP}
        self.assertEqual(keys(a, pressed, other), {a["piece"], other["piece"]}, "a yes with no outcome is hidden by a newer piece")

    def test_only_the_command_line_presses(self):
        for path in KERNEL.glob("*.py"):
            if not path.name.startswith("test_") and path.name not in ("ceo.py", "ceo_press.py"):
                self.assertNotIn("ceo_press.press(", path.read_text(encoding="utf-8"), path.name)


@unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen is not installed, and it checks every answer")
class Pressed(unittest.TestCase):
    """A scratch project with no origin, a member with an act and one without, the owner's key and a stranger's."""
    @classmethod
    def setUpClass(cls):
        cls.keys = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, cls.keys, True)
        for name in ("press.key", "thief.key"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "k", "-f", cls.keys / name], check=True, stdin=subprocess.DEVNULL)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo, self.pub = self.tmp / "shop", self.tmp / "home" / "press.pub"
        for folder in (self.repo / "acts", self.pub.parent):
            folder.mkdir(parents=True)
        shutil.copy(self.keys / "press.key.pub", self.pub)
        patcher = mock.patch.dict(os.environ, {**GIT, "CEO_HOME": str(self.tmp / "home"), "PYTHONDONTWRITEBYTECODE": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)
        (self.tmp / "member.py").write_text(MEMBER)
        (self.repo / "acts" / "send.py").write_text(SEND)
        self.declare("ok")
        (self.repo / ".gitignore").write_text(".ceo/\n*.md\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "a shop")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, check=True, capture_output=True, text=True).stdout

    def declare(self, how, command=None):
        member = json.dumps(shlex.join([sys.executable, str(self.tmp / "member.py"), str(self.tmp)]))
        act = json.dumps(command or shlex.join([sys.executable, "acts/send.py", str(self.tmp), how]))
        (self.repo / "ceo.toml").write_text(f'disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n[staff.poster]\ntrade = "posts"\n'
                                            f'command = {member}\nact = {act}\n[staff.plain]\ntrade = "notes"\ncommand = {member}\n')

    def plan(self, file="a.md", text="one", says=None, code=0):
        says = [f"artifact: {file}", "press: Sends the post to the list.", "prepared it"] if says is None else says
        (self.tmp / "plan.json").write_text(json.dumps(dict(file=file, text=text, says=says, exit=code)))

    def prepare(self, who="poster", **plan):
        """The key of the piece this run of who left waiting last, else None."""
        self.plan(**plan)
        with mock.patch("sys.stdout"):
            ceo_staff.run(self.repo, b"OWNER\n", who, ["make", "it"], 60)
        return next((one["key"] for one in reversed(self.pieces(who)) if one["state"] == "waiting"), None)

    def pieces(self, who="poster", repo=None):
        return next(one for one in ceo_staff.roster(repo or self.repo) if one["name"] == who)["pieces"]

    def state(self, key):
        return next((one["state"] for one in self.pieces() if one["key"] == key), "gone")

    def press(self, key, answer="yes", line="", signature=None, repo=None, timeout=60):
        signature = signed(self.keys / "press.key", key, answer, line) if signature is None else signature
        with mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            return ceo_press.press(repo or self.repo, b"OWNER\n", key, answer, line, signature, timeout)

    def refused(self, *words, **how):
        with self.assertRaises(Refused) as caught:
            self.press(**how)
        for word in words:
            self.assertIn(word, str(caught.exception))

    def sent(self):
        path = self.tmp / "sent"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def book(self):
        return [json.loads(line) for line in self.git("show", "main:book.jsonl").splitlines()]

    def test_a_run_and_its_piece_reach_main_in_one_commit_and_the_member_is_told_the_rule(self):
        key = self.prepare()
        self.assertEqual(self.git("rev-list", "--count", "main").strip(), "2")
        run, piece = self.book()
        self.assertEqual((run["staff"], run["result"], run["artifact"], piece["piece"], piece["what"]),
                         ("poster", "prepared it", "a.md", key, "Sends the post to the list."))
        [one] = self.pieces()
        self.assertEqual(list(one), ["key", "file", "what", "act", "bytes", "state", "said"])
        self.assertEqual((one["file"], one["bytes"], one["state"], one["said"]), ("a.md", piece["bytes"], "waiting", ""))
        told = (self.tmp / "told").read_text()
        self.assertIn("never do the act yourself", told)
        self.assertIn(one["act"], told)
        self.assertIsNone(self.prepare("plain"))
        self.assertNotIn("press: <", (self.tmp / "told").read_text())
        self.assertEqual(len(self.book()), 3)

    def test_a_run_that_fails_or_names_no_file_or_no_press_leaves_no_piece(self):
        for plan in (dict(code=1), dict(says=["press: Sends it."]), dict(says=["artifact: a.md", "press: ", "press:"]),
                     dict(says=["artifact: a.md"]), dict(says=["artifact: gone.md", "press: Sends it."])):
            self.assertIsNone(self.prepare(**plan), plan)
        self.assertTrue(self.prepare(says=["press: First.", "press: Last.", "artifact: a.md"]))
        self.assertEqual(self.pieces()[0]["what"], "Last.")

    def test_no_answer_counts_but_the_owners_own_for_this_piece_and_this_word(self):
        key, other = self.prepare(), self.prepare(file="b.md")
        mine = lambda *parts: signed(self.keys / "press.key", *parts)
        for signature in (b"", b"no signature", signed(self.keys / "thief.key", key, "yes", ""), mine(other, "yes", ""), mine(key, "no", ""),
                          mine(key, "yes", "a line")):
            self.refused("not signed", key=key, signature=signature)
        self.refused("not signed", key=key, answer="back", line="shorter", signature=mine(key, "back", "longer"))
        whole = self.pub.read_text()
        for text in ("", "ssh-ed25519\n", (self.keys / "thief.key.pub").read_text()):
            self.pub.write_text(text)
            self.refused("press.pub", key=key)
        self.pub.unlink()
        self.refused("press.pub", key=key)
        self.pub.write_text(whole)
        signature = mine(key, "yes", "")
        with mock.patch.dict(os.environ, PATH=str(self.tmp)):
            self.refused("ssh-keygen", key=key, signature=signature)
        for how in (dict(key="A" * 64), dict(key="../x"), dict(key=key, line="two\nlines"), dict(key=key, line="x" * 301),
                    dict(key=key, answer="back"), dict(key=key, answer="back", line="  ")):
            self.refused("64 hex digits", **how)
        self.refused("no piece waits", key="0" * 64)
        self.assertEqual((self.sent(), self.state(key), self.state(other)), ([], "waiting", "waiting"))

    def test_a_yes_runs_the_act_once_however_many_press_at_the_same_moment(self):
        key = self.prepare()
        signature = signed(self.keys / "press.key", key, "yes", "")
        presses = [subprocess.Popen([sys.executable, "-B", str(KERNEL / "ceo.py"), "press", key, "yes"], cwd=self.repo, stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(4)]
        for one in presses:
            one.stdin.write(signature)
            one.stdin.close()
        ends = [(one.wait(120), one.stdout.read(), one.stderr.read()) for one in presses]
        for one in presses:
            one.stdout.close(), one.stderr.close()
        self.assertEqual(sorted(code for code, *_ in ends), [0, 2, 2, 2], ends)
        self.assertTrue(all(b"refused" in err for code, _, err in ends if code), ends)
        self.assertEqual((self.sent(), self.state(key), self.pieces()[0]["said"]), ([["a.md", "one"]], "done", "sent it"))
        self.refused("answered already: done", key=key)
        self.refused("answered already: done", key=key, answer="no")
        self.assertEqual([one["state"] for one in self.book() if "pressed" in one], ["yes", "done"])

    def test_a_file_or_an_act_that_is_not_what_he_saw_is_not_sent(self):
        key, act = self.prepare(), self.repo / "acts" / "send.py"
        (self.repo / "a.md").write_text("two")
        self.refused("a.md", "changed", key=key)
        (self.repo / "a.md").unlink()
        self.refused("a.md", "changed", key=key)
        (self.repo / "a.md").write_text("one")
        act.write_text(SEND + "# more\n")
        self.refused("the act", "acts/send.py changed", key=key)
        act.write_text(SEND)
        whole = (self.repo / "ceo.toml").read_text()
        self.declare("other")
        self.refused("the act", "its command changed", key=key)
        (self.repo / "ceo.toml").write_text("")
        self.refused("the act", key=key)
        (self.repo / "ceo.toml").write_text(whole)
        self.assertEqual((self.sent(), self.state(key), self.press(key)), ([], "waiting", 0))
        self.assertEqual(self.sent(), [["a.md", "one"]])

    def test_a_file_the_act_names_as_an_option_is_part_of_the_act(self):
        (self.repo / "list.txt").write_text("a@example.invalid\n")
        self.declare("ok", shlex.join([sys.executable, "acts/send.py", str(self.tmp), "ok", "--to=list.txt"]))
        key = self.prepare()
        (self.repo / "list.txt").write_text("b@example.invalid\n")
        self.refused("list.txt changed", key=key)
        self.assertEqual(self.sent(), [])

    def test_an_act_that_fails_or_cannot_start_is_failed_and_one_that_is_stopped_is_not_known(self):
        self.declare("fail")
        key = self.prepare()
        self.assertEqual((self.press(key), self.state(key), self.pieces()[0]["said"]), (1, "failed", "sent it"))
        self.refused("answered already: failed", key=key)
        self.declare("ok", "no-such-command")
        key = self.prepare(file="b.md")
        self.assertEqual((self.press(key), self.state(key)), (1, "failed"))
        self.assertIn("the act could not start", self.pieces()[0]["said"])
        self.declare("slow")
        key = self.prepare(file="c.md")
        self.assertEqual((self.press(key, timeout=3), self.state(key)), (1, "not known"))
        self.assertEqual([one["state"] for one in self.book() if "pressed" in one], ["yes", "failed", "yes", "failed", "yes"])
        self.refused("not known", key=key)
        self.refused("not known", key=key, answer="back", line="again")
        [need] = ceo_press.needs(self.repo, "main")
        self.assertEqual((need["id"], need["kind"]), (key, "press"))
        self.assertTrue(need["what"].startswith("Not known whether this was done: "), need)
        self.assertEqual((self.press(key, "no"), self.state(key), self.pieces()[-1]["said"]), (0, "no", ceo_press.UNSURE))
        self.assertEqual((ceo_press.needs(self.repo, "main"), len(self.sent())), ([], 2))

    def test_a_piece_under_way_is_said_so_and_takes_no_other_answer(self):
        key = self.prepare()
        with (self.repo / "book.jsonl").open("w") as book:
            book.write(self.git("show", "main:book.jsonl") + json.dumps({"pressed": key, "state": "yes", **STAMP}) + "\n")
        self.git("add", "book.jsonl")
        self.git("commit", "-qm", "his yes")
        self.assertEqual(self.state(key), "not known")
        lock = claim(self.repo / ".ceo" / "staff" / f"press-{key}.lock")
        self.addCleanup(os.close, lock)
        self.assertEqual((self.state(key), ceo_press.needs(self.repo, "main")), ("under way", []))
        for answer in ("yes", "no"):
            self.refused("under way", key=key, answer=answer)

    def test_a_no_puts_a_piece_away_and_the_last_that_ended_is_listed_after_those_that_wait(self):
        a, b, c = self.prepare(), self.prepare(file="b.md"), self.prepare(file="c.md")
        self.assertEqual((self.press(a, "no", "not today"), self.press(c, "no")), (0, 0))
        self.assertEqual([(one["key"], one["state"]) for one in self.pieces()], [(b, "waiting"), (c, "no")])
        self.assertEqual([one["line"] for one in self.book() if "pressed" in one], ["not today", ""])
        self.assertEqual((self.sent(), [one["id"] for one in ceo_press.needs(self.repo, "main")]), ([], [b]))

    def test_back_gives_the_member_his_line_and_only_a_new_version_takes_the_old_ones_place(self):
        key = self.prepare()
        self.plan(text="spoiled", code=1)
        self.assertEqual((self.press(key, "back", "-shorter; it's \"long\""), self.state(key)), (1, "waiting"))
        told = (self.tmp / "told").read_text()
        for must in ("-shorter; it's \"long\"", "a.md: Sends the post to the list.", "OWNER"):
            self.assertIn(must, told)
        self.assertEqual((self.repo / "a.md").read_text(), "one", "a run that failed leaves the piece he saw with other bytes")
        lock = claim(self.repo / ".ceo" / "staff" / "poster.lock")
        self.refused("poster", key=key, answer="back", line="shorter")
        os.close(lock)
        self.assertEqual(self.state(key), "waiting")
        self.plan(file="b.md", text="short")
        self.assertEqual((self.press(key, "back", "shorter"), self.state(key)), (0, "gone"))
        [new] = self.pieces()
        self.assertEqual((new["file"], new["state"]), ("b.md", "waiting"))
        self.refused("no piece waits", key=key)
        self.assertEqual((self.press(new["key"]), self.sent()), (0, [["b.md", "short"]]))

    def test_what_a_run_that_worked_wrote_stays_when_it_left_no_new_piece(self):
        import book
        said, whole = "press: Sends the post to the list.", book.record_on_main
        away = lambda *args, **more: (_ for _ in ()).throw(Refused("origin is away"))
        for n, (says, record) in enumerate(((["artifact: a.md", "made it shorter"], whole), ([f"artifact: {self.repo / 'a.md'}", said], whole),
                                            ([said], whole), ([], whole), (["artifact: a.md", said], away))):
            with self.subTest(says=says, away=record is away):
                key, text = self.prepare(), f"rewritten {n}"
                self.plan(text=text, says=says)
                with mock.patch("book.record_on_main", side_effect=record), mock.patch("sys.stdout"), \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    code = ceo_press.press(self.repo, b"", key, "back", "shorter", signed(self.keys / "press.key", key, "back", "shorter"), 60)
                self.assertEqual((code, (self.repo / "a.md").read_text(), self.state(key)), (0, text, "waiting"))
                self.assertIn("no new version came", err.getvalue(), "he is not told that what he sent back still waits as it was")
                self.refused("a.md", "changed", key=key)
        self.assertEqual(self.sent(), [])

    def test_a_run_that_fails_is_undone_and_never_what_a_run_that_worked_wrote_before_or_after_it(self):
        key, whole, file = self.prepare(), ceo_staff.run, self.repo / "a.md"
        self.plan(text="rewritten", says=["artifact: a.md", "made it shorter"])
        self.assertEqual((self.press(key, "back", "shorter"), file.read_text()), (0, "rewritten"))
        self.plan(text="spoiled", code=1)
        self.assertEqual((self.press(key, "back", "again"), file.read_text()), (1, "rewritten"), "a run that failed took an earlier one's work along")

        def another(*args):  # the tick starts the member again the moment its failed run lets go of its lock
            code = whole(*args)
            self.plan(text="written after", says=["artifact: a.md", "worked at its trade"])
            self.assertEqual(whole(self.repo, b"", "poster", [], 60), 0)
            return code
        file.write_text("one")
        with mock.patch("ceo_staff.run", side_effect=another):
            self.assertEqual(self.press(key, "back", "again"), 1)
        self.assertEqual((file.read_text(), self.state(key)), ("written after", "waiting"))
        file.unlink()
        self.plan(file="", code=1)
        self.assertEqual((self.press(key, "back", "again"), file.exists()), (1, False), "a file that was gone before the run is made up")

    def test_a_file_that_cannot_be_put_back_is_said_and_the_failed_run_is_still_in_the_book(self):
        key, file = self.prepare(), self.repo / "a.md"

        def spoil(*args, **more):
            file.unlink()
            file.mkdir()
            return 1, "it broke", None, b""
        with mock.patch("ceo_staff.work", side_effect=spoil), mock.patch("sys.stdout"), contextlib.redirect_stderr(io.StringIO()) as err:
            code = ceo_press.press(self.repo, b"", key, "back", "shorter", signed(self.keys / "press.key", key, "back", "shorter"), 60)
        self.assertEqual((code, self.state(key), self.book()[-1]["result"]), (1, "waiting", "it broke"))
        self.assertIn("a.md is not as it was before the run that failed", err.getvalue())

    @unittest.skipIf(sys.platform == "darwin", "APFS refuses a file name that is no UTF-8")
    def test_a_file_whose_name_is_no_utf_8_is_shown_and_sent(self):
        name = os.fsdecode(b"caf\xe9.md")
        said = [f"artifact: {name}", "press: Sends it.", "prepared it"]
        self.assertIsNone(self.prepare(file=name, says=said), "as bytes in plain output it names no file, as before")
        key = self.prepare(file=name, says=[json.dumps({"type": "result", "result": "\n".join(said)})])
        self.assertEqual((self.pieces()[0]["file"], self.pieces()[0]["what"]), (name, "Sends it."))
        self.git("show", "main:book.jsonl")  # valid UTF-8, or this raises
        self.assertEqual((self.press(key), self.sent()), (0, [[name, "one"]]))

    def test_an_assigned_member_takes_an_act_and_its_pieces_wait_too(self):
        (self.repo / "brief.md").write_text("Write the post.\n")
        self.git("add", "-f", "brief.md")
        self.git("commit", "-qm", "a brief")
        with (self.repo / "ceo.toml").open("a") as toml:
            toml.write("[workers]\nstandin = " + json.dumps(shlex.join([sys.executable, str(self.tmp / "member.py"), str(self.tmp)])) + "\n")
        act = shlex.join([sys.executable, "acts/send.py", str(self.tmp), "ok"])
        assign = lambda act: subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "staff", "assign", "helper", "--trade", "posts",
                                             "--brief", "brief.md", "--model", "standin", "--act", act], cwd=self.repo, capture_output=True, text=True)
        done = assign("send 'it")
        self.assertTrue(done.returncode == 2 and "act" in done.stderr, done)
        done = assign(act)
        self.assertEqual(done.returncode, 0, done.stderr)
        key = self.prepare("helper")
        self.assertEqual((self.pieces("helper")[0]["act"], self.press(key), self.sent()), (act, 0, [["a.md", "one"]]))

    def test_two_clones_that_take_the_same_yes_run_the_act_once(self):
        origin, twin = self.tmp / "origin.git", self.tmp / "twin"
        self.git("init", "-q", "--bare", "-b", "main", str(origin))
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin")
        key = self.prepare()
        self.git("clone", "-q", str(origin), str(twin))
        shutil.copy(self.repo / "a.md", twin / "a.md")
        self.assertEqual([one["key"] for one in self.pieces(repo=twin)], [key])
        self.assertEqual(self.press(key), 0)  # the twin has not fetched it: only main itself can refuse the second yes
        self.assertEqual(self.pieces(repo=twin)[0]["state"], "waiting")
        self.refused("answered already: done", key=key, repo=twin)
        self.assertEqual(self.sent(), [["a.md", "one"]])

    def test_what_changes_while_his_yes_is_recorded_is_never_sent(self):
        import book
        whole = book.record_on_main

        def press(key, change):
            def record(*args, **more):
                change()
                return whole(*args, **more)
            with mock.patch("book.record_on_main", side_effect=record):
                return self.press(key), self.state(key)
        key = self.prepare()
        self.assertEqual(press(key, lambda: (self.repo / "a.md").write_text("two")), (0, "done"))
        self.assertEqual(self.sent(), [["a.md", "one"]], "the act is given the file as it is now, not as he saw it")
        key = self.prepare()
        self.assertEqual(press(key, lambda: (self.repo / "acts" / "send.py").write_text(SEND + "# more\n")), (1, "failed"))
        self.assertIn("acts/send.py changed", self.pieces()[0]["said"])
        key = self.prepare()
        self.assertEqual(press(key, lambda: (self.repo / ".ceo" / "press" / key / "a.md").write_text("three")), (1, "failed"))
        self.assertEqual(len(self.sent()), 1)

    def test_a_yes_that_cannot_reach_main_starts_no_act_and_an_outcome_that_cannot_is_not_known(self):
        import book
        key, whole = self.prepare(), book.record_on_main
        with mock.patch("book.record_on_main", side_effect=Refused("origin is away")):
            self.refused("origin is away", key=key)
        self.assertEqual((self.sent(), self.state(key)), ([], "waiting"))
        asked = []

        def once(*args, **more):  # his yes reaches main, how it ended does not
            asked.append(args)
            if len(asked) > 1:
                raise Refused("origin is away")
            return whole(*args, **more)
        with mock.patch("book.record_on_main", side_effect=once):
            self.assertEqual(self.press(key), 0)
        self.assertEqual((len(self.sent()), self.state(key)), (1, "not known"))
        self.refused("not known", key=key)
        self.assertEqual(len(self.sent()), 1)


@unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen is not installed, and it signs every answer")
class Reached(Pressed):
    """tools/reach.py press against the real ceo.py, both as he runs them."""
    def reach(self, *args, home="mac"):
        done = subprocess.run([sys.executable, "-B", str(KERNEL / "tools" / "reach.py"), "press", *args], cwd=self.tmp, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL, timeout=120, env={**os.environ, "CEO_HOME": str(self.tmp / home)})
        return done.returncode, done.stdout.strip(), done.stderr.strip()

    def test_reach_signs_his_answer_and_ends_as_the_press_did(self):
        fleet = json.dumps({"ceos": [dict(name="shop", host="here", folder=str(self.repo), python=sys.executable)]})
        for home in ("home", "bare"):
            (self.tmp / home).mkdir(exist_ok=True)
            (self.tmp / home / "fleet.json").write_text(fleet)
        key = self.prepare()
        for args, home, why in ((("shop", key), "home", "yes|no|back"), (("shop", key, "yes", "line"), "home", "yes|no|back"),
                                (("north", key, "yes"), "home", "north"), (("shop", key, "yes"), "bare", "press.key")):
            code, out, err = self.reach(*args, home=home)
            self.assertEqual((code, out), (2, ""), err)
            self.assertTrue("refused" in err and why in err, err)
        shutil.copy(self.keys / "press.key", self.tmp / "home" / "press.key")
        code, _, err = self.reach("shop", "0" * 64, "yes", home="home")
        self.assertTrue(code == 2 and "no piece waits" in err, err)
        self.plan(text="two")
        code, out, err = self.reach("shop", key, "back", "--", "--shorter; it's 'long'", home="home")
        self.assertEqual(code, 0, err)
        self.assertIn("--shorter; it's 'long'", (self.tmp / "told").read_text())
        [new] = self.pieces()
        code, out, err = self.reach("shop", new["key"], "yes", home="home")
        self.assertEqual((code, self.sent()), (0, [["a.md", "two"]]), err)
        self.assertIn("sent it", out)
        self.declare("fail")
        code, out, err = self.reach("shop", self.prepare(), "yes", home="home")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("failed: sent it", err)


class Lane(unittest.TestCase):
    """The app's press lane, drawn by the column that test_calm_column.py runs in Node."""
    def test_it_is_there_only_while_something_waits_and_its_button_opens_it(self):
        import test_calm_column as calm
        if not calm.NODE:
            self.skipTest("node is not installed, and the app's column is drawn in it")
        draw = lambda needs, open_: calm.Column("draw").draw(calm.feed(calm.status("p", calm.book(
            needs=needs, intents=[calm.intent("Live", 1, 3, calm.HOUR)], checked=calm.MIN))), open_=open_, lanes=["press"])
        needs = [{**calm.need("press", f"Sends post {n}", n * calm.HOUR), "id": f"{n}" * 64} for n in (1, 2)]
        for open_ in ((), ("p",)):
            html, root = draw(needs, open_)
            self.assertEqual([(kind, words, buttons) for kind, _, words, buttons in calm.lines(calm.every(root, "lanes")[0])],
                             [("press", f"Sends post {n}", [("Read it", False, None, None)]) for n in (2, 1)])
            self.assertNotIn("old form", html)
            self.assertEqual(calm.rows(root)[0][1], "press", "the project's dot does not say what waits")
            self.assertEqual("2 to press" in html, bool(open_))
            self.assertNotIn('data-k="press"', draw([calm.need("try", "Try it", calm.HOUR)], open_)[0], "an empty press lane is drawn")


def load_tests(loader, tests, pattern):  # Reached borrows Pressed's project, not its tests
    suite = unittest.TestSuite(loader.loadTestsFromTestCase(case) for case in (Rules, Pressed, Lane))
    suite.addTest(Reached("test_reach_signs_his_answer_and_ends_as_the_press_did"))
    return suite


if __name__ == "__main__":
    unittest.main()
