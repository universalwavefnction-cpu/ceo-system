"""A press sentence reaches the owner whole up to 1,000 characters, one file waits once under every spelling or link, and
only files named in the act's command freeze under a yes (order 1218). Borrows test_press.Pressed's scratch project without
running its cases again."""
import contextlib
import io
import shlex
import shutil
import sys
import unittest

import ceo_press
import ceo_staff
import test_press

LOG_SEND = r"""
import json, sys
from pathlib import Path
here, file = Path(sys.argv[1]), Path(sys.argv[-1])
with open("sent.log", "a") as log: log.write("sent\n")
with open(here / "sent", "a") as out: out.write(json.dumps([file.name, file.read_text()]) + "\n")
print("sent it")
"""


@unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen is not installed, and it checks every answer")
class Whole(test_press.Pressed):
    def test_a_sentence_of_1000_characters_reaches_him_whole_while_a_result_line_stays_at_300(self):
        sentence = "Sends " + "x" * 971 + " to all@example.invalid"
        self.assertEqual(len(sentence), ceo_press.WHOLE)
        key = self.prepare(says=["artifact: a.md", f"press: {sentence}", "r" * 400])
        self.assertIsNotNone(key)
        [one] = self.pieces()
        self.assertEqual(one["what"], sentence)
        self.assertEqual([need["what"] for need in ceo_press.needs(self.repo, "main")], [sentence])
        self.assertEqual(self.book()[-2]["result"], "r" * ceo_staff.RESULT_CAP)
        self.assertEqual((self.press(key), self.sent()), (0, [["a.md", "one"]]))

    def test_a_sentence_of_1001_characters_makes_no_piece_and_the_row_says_why_within_the_cap(self):
        sentence = "Sends " + "x" * 972 + " to all@example.invalid"
        self.assertEqual(len(sentence), ceo_press.WHOLE + 1)
        for plain in ("prepared it", "r" * 400):
            with self.subTest(plain_len=len(plain)):
                self.plan(says=["artifact: a.md", f"press: {sentence}", plain])
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    code = ceo_staff.run(self.repo, b"OWNER\n", "poster", ["make", "it"], 60)
                self.assertEqual((code, self.pieces(), ceo_press.needs(self.repo, "main")), (0, [], []))
                row = self.book()[-1]
                self.assertNotIn("piece", row)
                said = row["result"]
                self.assertLessEqual(len(said), ceo_staff.RESULT_CAP)
                for must in ("no piece waits", "1001", "1000"):
                    self.assertIn(must, said)
                if len(plain) < 50:
                    self.assertIn(plain, said)
                last = next(one for one in ceo_staff.roster(self.repo) if one["name"] == "poster")["last"]
                self.assertEqual(last["result"], said)
                self.assertIn(said, out.getvalue())

    def test_one_file_by_two_spellings_or_by_a_link_waits_once_with_its_newest_version(self):
        (self.repo / "sub").mkdir()
        first = self.prepare(file="./post.md", text="first", says=["artifact: ./post.md", "press: Sends first.", "one"])
        second = self.prepare(file="post.md", text="second", says=["artifact: post.md", "press: Sends second.", "two"])
        self.assertNotEqual(first, second)
        self.assertEqual([(one["key"], one["file"], one["what"]) for one in self.pieces()],
                         [(second, "post.md", "Sends second.")])
        self.refused("no piece waits", key=first)
        third = self.prepare(file="sub/../post.md", text="third",
                             says=["artifact: sub/../post.md", "press: Sends third.", "three"])
        self.assertEqual([(one["key"], one["file"], one["what"]) for one in self.pieces()],
                         [(third, "post.md", "Sends third.")])
        (self.repo / "latest.md").symlink_to("post.md")
        fourth = self.prepare(file="latest.md", text="fourth",
                              says=["artifact: latest.md", "press: Sends via link.", "four"])
        self.assertEqual([(one["key"], one["file"], one["what"]) for one in self.pieces()],
                         [(fourth, "post.md", "Sends via link.")])
        self.refused("no piece waits", key=third)
        (self.repo / "sub" / "alias.md").symlink_to("../post.md")
        fifth = self.prepare(file="sub/alias.md", text="fifth",
                             says=["artifact: sub/alias.md", "press: Sends via nested link.", "five"])
        self.assertEqual([(one["key"], one["file"], one["what"]) for one in self.pieces()],
                         [(fifth, "post.md", "Sends via nested link.")])
        self.assertEqual((self.press(fifth), self.sent()), (0, [["post.md", "fifth"]]))

    def test_a_log_the_act_writes_blocks_nothing_unless_its_command_names_it(self):
        (self.repo / "acts" / "logsend.py").write_text(LOG_SEND)
        (self.repo / "sent.log").write_text("")
        (self.repo / ".gitignore").write_text(".ceo/\n*.md\nsent.log\n")
        self.git("add", "acts/logsend.py", ".gitignore")
        self.git("commit", "-qm", "logging act")
        base = [sys.executable, "acts/logsend.py", str(self.tmp)]
        self.declare("ok", shlex.join(base))
        a, b = self.prepare(file="a.md", text="a"), self.prepare(file="b.md", text="b")
        self.assertEqual((self.press(a), self.press(b)), (0, 0))
        self.assertEqual((self.repo / "sent.log").read_text(), "sent\n" * 2)
        for extra, names, count in (("sent.log", ("c.md", "d.md"), 3), ("--log=sent.log", ("e.md", "f.md"), 4)):
            with self.subTest(extra=extra):
                self.declare("ok", shlex.join([*base, extra]))
                first, second = (self.prepare(file=name, text=name) for name in names)
                self.assertEqual(self.press(first), 0)
                with self.assertRaises(ceo_press.Refused) as caught:
                    self.press(second)
                why = str(caught.exception)
                self.assertIn("sent.log changed", why)
                self.assertIn("log", why.replace("sent.log", ""))
                self.assertIn("not named in its command", why)
                self.assertEqual(self.state(second), "waiting")
                self.assertEqual((self.repo / "sent.log").read_text(), "sent\n" * count)
        self.assertEqual(self.sent(), [["a.md", "a"], ["b.md", "b"], ["c.md", "c.md"], ["e.md", "e.md"]])


def load_tests(loader, tests, pattern):  # this file's own tests, never what Whole inherits from Pressed
    return unittest.TestSuite(map(Whole, sorted(n for n in vars(Whole) if n.startswith("test_"))))


if __name__ == "__main__":
    unittest.main()
