"""The publisher (order 1199), a trade that ships with the kernel: how one is added, what of its work may wait for the owner's press and
what is refused with its reason, what it is told of what it did before, and where an approved post lies. It is added
as the app adds it (tools/reach.py) and run by the tick here too; the whole road, with the Mac's key, is proven by the order's own check."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import ceo_assign
import ceo_press
import ceo_staff
import test_press
from ceo_base import Refused

KERNEL, NAME, BRIEF = Path(__file__).resolve().parent, "publisher", "routines/publisher.md"
RIVER = ("# The river\n\nWe walked it twice, e.g. in March. The *second* time it had moved. Nobody\nhad told the map.\n\n"
         "- Bring boots.\n- Ask [Mr. Reed](https://reed.example/a_b) first.\n")
TEXTS = {"texts/river.md": RIVER, "texts/oil.md": "Ready: yes, for Ferry\n\nOil stays. Wax goes.\n", "texts/draft.md": "Ready: no\n\nA table costs much.\n",
         "list.md": "- texts/river.md: ready, for both\n- old/texts/draft.md: ready\n- texts/draft.md.bak: ready\n| texts/draft.md | not yet |\n"}
OIL = dict(source="texts/oil.md", asked="Ready: yes, for Ferry")


def post(body, place="Ferry, @yard", source="texts/river.md", asked="- texts/river.md: ready, for both"):
    return f"For: {place}\nSource: {source}\nAsked: {asked}\n\n{body}\n"


def say(place="Ferry, @yard", source="texts/river.md"):
    return f"Approve the post for {place} from {source}."


class Words(unittest.TestCase):
    """What counts as a sentence of his, and as a name, with no project at all."""
    def his(self, text, takes, refuses=()):
        for one in takes:
            self.assertEqual(ceo_press.his(text, one), "", (text, one))
        for one, odd in refuses:
            self.assertEqual(ceo_press.his(text, one), odd, (text, one))

    def test_a_sentence_is_whole_whatever_its_marks_and_its_line_breaks(self):
        self.his(RIVER, ["The river", "We walked it twice, e.g. in March.", "The second time it had moved.", "Nobody had told the map.", "Bring boots.",
                         "Ask [Mr. Reed](https://reed.example/a_b) first.", RIVER, "Bring boots. The river", "Nobody had\ntold *the* map."],
                 [("We walked it once, e.g. in March.",) * 2, ("We walked it, e.g. in March.",) * 2, ("in March.",) * 2, ("had told the map.",) * 2,
                  ("Bring boots. Nobody told the map.", "Nobody told the map."), ("The second time",) * 2, ("Reed](https://reed.example/a_b) first.",) * 2])
        for text, takes, odd in (
                ("One.\nTwo! Three? Four… Five", ["One.", "Two!", "Three?", "Four…", "Five"], "Six"),
                ("He said \"go.\" Then he left.", ['He said "go."', "Then he left."], "he left."),
                ("He came in\n2026. It rained.", ["He came in 2026.", "It rained."], "rained."),
                ("Ask J. Reed or Dr. Low, e.g. Paul.", ["Ask J. Reed or Dr. Low, e.g. Paul."], "Paul."),
                ("He said \"stop!\" and left. Rope, tar etc., and nails.", ["He said \"stop!\" and left.", "Rope, tar etc., and nails."], "and nails."),
                ("Это было в марте, т. е. весной. Потом ушли.", ["Это было в марте, т. е. весной.", "Потом ушли."], "ушли."),
                ("Title\n=====\nBody.\n1. One\n2) Two\n> Quoted\n> on.", ["Title", "Body.", "One", "Two", "Quoted on.", "Title\n=====\nBody.\n\n---\n\nOne"], "on."),
                ("**All** of `it`, 2 * 3 and a_b, C# too.", ["All of it, 2 * 3 and a_b, C# too."], "All of it, 23 and a_b, C# too."),
                ("***\n", [], "One."), ("", [], "One.")):
            self.his(text, takes, [(odd, odd)])

    def test_a_line_of_its_own_glues_no_sentence_to_itself(self):
        for text in ("# The river\nnpm is late. Bring boots.", "The river\n---\nnpm is late. Bring boots.", "- The river\n- npm is late.\n- Bring boots.",
                     "> ## The river\n> npm is late. Bring boots.", "The river\n1. npm is late.\n2. Bring boots."):
            self.his(text, ["The river", "npm is late.", "Bring boots.", "The river\nnpm is late.\nBring boots.", "The river\n\nBring boots."],
                     [("river",) * 2, ("The river is late.", "is late."), ("npm is late. boots.", "boots.")])

    def test_a_sentence_stands_alone_whatever_stands_beside_it(self):
        for first in ("We went with plan B.", "Последняя буква - я.", "He came at 9 a.m.", "Верёвка, гвозди и т.д.", "We left the U.S.", "Rope, tar etc.", "(It rained.)"):
            for second in ("The shop opens in May.", "npm comes later.", "ceo.py runs it.", "éa is late.", "Потом ушли."):
                self.his(f"{first} {second}", [first, second, f"{second}\n{first}"], [(second.partition(" ")[2],) * 2])
        for never in ("e.g.", "(e.g.", "i.e.", "т.е.", "Mr.", "Mrs.", "Ms.", "Dr."):
            self.his(f"Ask {never} Paul first.", [f"Ask {never} Paul first."], [("Paul first.",) * 2])

    def test_a_word_that_only_shares_its_letters_with_a_title_ends_a_sentence(self):
        for first in ("The page now loads in 200 ms.", "It took 5ms.", "We opened the MR.", "We closed both MRs.", "The scan is an MS.", "We rehearsed the DR.",
                      "It holds 2 dr.", "Nobody runs I.E.", "(We opened the MR.)", "We opened the *MR.*"):
            for second in ("That is the whole change.", "npm comes later.", "Потом ушли."):
                self.his(f"{first} {second}", [first, second, f"{second}\n{first}"], [(second.partition(" ")[2],) * 2])
        for title in ("E.g.", "I.e.", "Т.е.", "Drs.", "(Ms."):
            self.his(f"{title} Paul came first.", [f"{title} Paul came first."], [("Paul came first.",) * 2])

    def test_a_name_is_no_part_of_a_longer_word_or_path(self):
        for text in ("texts/a.md: ready", "see [it](texts/a.md)", "- `./texts/a.md`, ready", "from texts/a.md."):
            self.assertTrue(ceo_press.names(text, "texts/a.md"), text)
        for text in ("old/texts/a.md: ready", "texts/a.md.bak", "texts/a.mdx", "my-texts/a.md", "texts/a-md", ""):
            self.assertFalse(ceo_press.names(text, "texts/a.md"), text)
        self.assertTrue(ceo_press.names("for ferry,  @yard from x", "Ferry, @yard"))
        self.assertFalse(ceo_press.names("for Ferryman from x", "Ferry"))

    def test_the_trade_is_known_by_its_brief_alone(self):
        for brief, own in ((BRIEF, True), ("./routines//publisher.md", True), ("staff/publisher.md", False), (None, False), ([BRIEF], False)):
            self.assertEqual(ceo_press.trade({"brief": brief}), own, brief)
        self.assertFalse(ceo_press.trade({}))
        for brief in ceo_press.TRADES:
            self.assertTrue((KERNEL / brief).is_file(), brief)


@unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen is not installed, and it checks every answer")
class Publisher(unittest.TestCase):
    """A scratch project whose ceo.toml declares a publisher and no act for it, over test_press's project and keys."""
    setUpClass = classmethod(test_press.Pressed.setUpClass.__func__)
    git, state, press, refused, sent, book = (getattr(test_press.Pressed, name) for name in ("git", "state", "press", "refused", "sent", "book"))

    def setUp(self):
        test_press.Pressed.setUp(self)
        (self.repo / ".gitignore").write_text(".ceo/\n")
        for name, text in TEXTS.items():
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text(text)
        self.commit("texts")
        (self.repo / ".ceo" / "made").mkdir(parents=True)

    def commit(self, why):
        self.git("add", "-A")
        self.git("commit", "-qm", why)

    def declare(self, how, act=""):
        self.member = shlex.join([sys.executable, str(self.tmp / "member.py"), str(self.tmp)])
        (self.repo / "ceo.toml").write_text(f"disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n[workers]\nstand = {json.dumps(self.member)}\n"
                                            f'[staff.{NAME}]\ntrade = "posts"\ncommand = {json.dumps(self.member)}\nbrief = "{BRIEF}"\n{act}')

    def pieces(self, who=NAME):
        return next(one for one in ceo_staff.roster(self.repo) if one["name"] == who)["pieces"]

    def waits(self):
        return {one["file"]: one["key"] for one in self.pieces() if one["state"] == "waiting"}

    def plan(self, name, text, *says):
        file = f".ceo/made/{name}.md"
        says = [f"artifact: {file}", f"press: {says[0]}", "I prepared it."] if len(says) == 1 else says
        (self.tmp / "plan.json").write_text(json.dumps(dict(file=file if text else "", text=text, says=says, exit=0)))
        return file

    def run_it(self, line="again"):
        with mock.patch("sys.stdout"):
            code = ceo_staff.run(self.repo, b"OWNER\n", NAME, [line] if line else [], 60)
        row = [one for one in self.book() if "exit" in one][-1]
        self.assertEqual(row["exit"], code)
        return row

    def takes(self, name, text, says):
        file = self.plan(name, text, says)
        row = self.run_it()
        self.assertIn(file, self.waits(), row)
        return self.waits()[file]

    def fails(self, *words, name="x", text="", says=(), why=""):
        was, _ = self.waits(), self.plan(name, text, *says)
        row = self.run_it()
        self.assertEqual((row["exit"], row["artifact"], self.waits()), (1, None, was), why or row)
        for word in ("not taken: ", *words):
            self.assertIn(word, row["result"], why)

    def test_an_approved_post_is_found_from_its_record_and_nothing_is_sent(self):
        text = post("The river\n\nWe walked it twice, e.g. in March. Nobody had told the map.")
        key = self.takes("one", text, say())
        [one] = self.pieces()
        self.assertEqual((one["act"], one["what"]), ("echo approved:", say()))
        self.assertEqual((self.press(key), self.state(key)), (0, "done"))
        copy = self.repo / ".ceo" / "press" / key / "one.md"
        self.assertEqual(self.pieces()[0]["said"], f"approved: {copy}")
        self.assertEqual(copy.read_text(), text)

    def test_what_a_real_model_prints_is_read_as_its_answer_alone(self):
        answer = lambda text: json.dumps({"type": "result", "subtype": "success", "result": text})
        file = self.plan("one", post("Bring boots."), answer(f"artifact: .ceo/made/one.md\npress: {say()}\nI prepared it."), "")
        self.assertEqual((self.run_it()["result"], list(self.waits())), ("I prepared it.", [file]))
        self.fails("`press:`", name="two", text=post("Bring boots.", "Letter"), says=(answer("artifact: .ceo/made/two.md\nI prepared it."), ""))
        self.plan("", "", answer("Nothing today."), "")
        self.assertEqual((self.run_it()["exit"], self.run_it()["result"]), (0, "Nothing today."))

    def test_what_may_not_wait_is_refused_with_one_reason(self):
        oil, draft = say(source="texts/oil.md"), say(source="texts/draft.md")
        unready = lambda asked: post("A table costs much.", source="texts/draft.md", asked=asked)
        for why, word, text, says in (
                ("half a sentence behind an abbreviation", "does not say: in March.", post("in March."), say()),
                ("half a sentence behind a title", "does not say: Reed", post("Reed first."), say()),
                ("two sentences joined", "Oil stays, Wax goes.", post("Oil stays, Wax goes.", **OIL), oil),
                ("a link to another place", "does not say: Ask", post("Ask [Mr. Reed](https://else.example) first."), say()),
                ("a hidden word", "does not say", post("Oil stays. <!-- hello -->", **OIL), oil),
                ("a post of marks alone", "open", post("***", **OIL), oil), ("no blank line", "open", post("", **OIL).rstrip() + "\nOil stays.\n", oil),
                ("a second place", "open", "For: Letter\n" + post("Oil stays.", **OIL), oil),
                ("lines before the form", "open", "Here it is.\n" + post("Oil stays.", **OIL), oil),
                ("a line of main about a longer path", "texts/draft.md", unready("- old/texts/draft.md: ready"), draft),
                ("a line of main about another file's name", "texts/draft.md", unready("- texts/draft.md.bak: ready"), draft),
                ("a line of main that is no word at all", "texts/draft.md", unready("**"), draft),
                ("a source by another spelling", "main holds no", post("Bring boots.", source="./texts/river.md"), say(source="./texts/river.md")),
                ("a folder as the source", "main holds no", post("Bring boots.", source="texts"), say(source="texts")),
                ("a press for a longer path", "`press:`", post("Bring boots."), say(source="old/texts/river.md")),
                ("a sentence too long to read", "1000", post("Bring boots."), say() + "x" * 1000)):
            with self.subTest(why):
                self.fails(word, text=text, says=(says,), why=why)
        self.fails("file", name="gone", says=(say(),), why="no file")
        self.assertEqual(self.pieces(), [])
        self.takes("link", post("Ask Mr. Reed first."), say())

    def test_a_line_right_above_or_below_his_sentence_is_no_part_of_it(self):
        (self.repo / "texts/wax.md").write_text("Status: ready for Ferry\nWax goes on last. Plan B.\n## Tools\nnpm is one.\n- a brush\n- iOS\n")
        self.commit("wax")
        wax = dict(source="texts/wax.md", asked="Status: ready for Ferry")
        for n, body in enumerate(("Tools\nnpm is one.", "## Tools\n- iOS\n- a brush", "Wax goes on last.\nTools", "npm is one.")):
            self.takes(f"wax{n}", post(body, f"Place {n}", **wax), say(f"Place {n}", "texts/wax.md"))
        self.fails("does not say: goes on last.", text=post("Tools\ngoes on last.", **wax), says=(say(source="texts/wax.md"),))

    def test_a_sentence_that_ends_in_a_titles_letters_waits_and_so_does_the_next(self):
        (self.repo / "texts/drill.md").write_text("Ready: yes, for Ferry\n\nWe rehearsed the DR. It took 90 ms. Ask Ms. Low why.\n")
        self.commit("drill")
        drill, says = dict(source="texts/drill.md", asked="Ready: yes, for Ferry"), lambda place: say(place, "texts/drill.md")
        for n, body in enumerate(("We rehearsed the DR.", "It took 90 ms.", "Ask Ms. Low why.")):
            self.takes(f"drill{n}", post(body, f"Place {n}", **drill), says(f"Place {n}"))
        self.fails("does not say: Low why.", text=post("Low why.", "Letter", **drill), says=(says("Letter"),))

    def test_one_link_of_a_text_may_go_and_another_stay(self):
        (self.repo / "texts/links.md").write_text("Ready: yes\n\nAsk [Reed](https://reed.example). Then ask [Low](https://low.example).\n")
        self.commit("links")
        links = dict(source="texts/links.md", asked="Ready: yes")
        self.takes("links", post("Ask Reed. Then ask [Low](https://low.example).", **links), say(source="texts/links.md"))

    def test_the_project_is_read_as_it_stood_before_the_run(self):
        real = ceo_staff.work

        def works(*args, **more):
            (self.repo / "more.md").write_text("- texts/draft.md: done\n")
            self.commit("mine")
            return real(*args, **more)
        with mock.patch("ceo_staff.work", works):
            self.fails("main does not say of texts/draft.md", says=(say(source="texts/draft.md"),),
                       text=post("A table costs much.", source="texts/draft.md", asked="- texts/draft.md: done"))

    def test_nothing_comes_a_second_time_unless_he_sent_it_back(self):
        key = self.takes("one", post("Bring boots."), say())
        self.fails("before", name="two", text=post("The river"), says=(say(),), why="while it waits")
        self.fails("before", name="two", text=post("The river", "ferry, @Yard"), says=(say("ferry, @Yard"),), why="the place in other letters")
        self.plan("two", post("The river"), say())
        self.assertEqual((self.press(key, "back", "shorter"), list(self.waits())), (0, [".ceo/made/two.md"]))
        key = self.waits()[".ceo/made/two.md"]
        self.assertEqual(self.press(key, "no"), 0)
        self.fails("before", name="three", text=post("Bring boots."), says=(say(),), why="after his no")
        self.declare("", 'act = "false"\n')
        key = self.takes("letter", post("Bring boots.", "Letter"), say("Letter"))
        self.assertEqual((self.press(key), self.state(key)), (1, "failed"))
        self.fails("before", name="four", text=post("Bring boots.", "Letter"), says=(say("Letter"),), why="after a yes whose act failed")

    def test_a_refused_run_leaves_what_waits_as_he_saw_it(self):
        text = post("Bring boots.")
        key = self.takes("one", text, say())
        self.fails("before", name="one", text=post("Oil stays.", "Letter", **OIL), says=(say("Letter", "texts/oil.md"),), why="its file is taken")
        self.assertEqual((self.repo / ".ceo/made/one.md").read_text(), text)
        self.plan("one", post("Bring a friend."), say())
        self.assertEqual((self.press(key, "back", "shorter"), self.state(key)), (1, "waiting"))
        self.assertEqual((self.repo / ".ceo/made/one.md").read_text(), text)
        self.assertEqual((self.press(key), self.state(key)), (0, "done"))

    def test_it_is_told_each_line_he_gave_its_last_run_and_what_became_of_every_piece(self):
        key = self.takes("one", post("Bring boots."), say())
        self.plan("", "", "Nothing today.", "")
        self.press(key, "no")
        self.run_it("never on Sundays")
        rows = [dict(self.book()[0], line=line) for line in ["on its schedule, every 1d", "on its schedule, every 09:30", ""] * 40]
        with (self.repo / "book.jsonl").open("w") as book:
            book.write(self.git("show", "main:book.jsonl") + "".join(json.dumps(one) + "\n" for one in rows + [dict(rows[0], result="the last")]))
        self.commit("a month")
        self.run_it("")
        told = (self.tmp / "told").read_text()
        before = json.loads(told.partition("# What you did before, as main holds it\n\n")[2].partition("\n\n# The line")[0])
        self.assertIn((KERNEL / BRIEF).read_text().strip(), told)
        self.assertEqual([one["line"] for one in before["runs"]], ["again", "never on Sundays", "on its schedule, every 1d"])
        self.assertEqual(before["runs"][-1]["result"], "the last")
        self.assertEqual([(one["staff"], one["file"], one["what"], one["state"]) for one in before["prepared"]], [(NAME, ".ceo/made/one.md", say(), "no")])

    def test_one_act_adds_it_and_one_brought_back_is_the_one_he_let_go(self):
        self.declare("")
        (self.repo / "ceo.toml").write_text((self.repo / "ceo.toml").read_text().partition("[staff.")[0])
        added = dict(trade="puts our texts out", every="1d", brief="routines/agent.md", model=None, act=None)

        def assign(name=NAME, **given):
            with mock.patch("sys.stdout"):
                ceo_assign.main(self.repo, "assign", SimpleNamespace(name=name, json=False, **{**dict.fromkeys(added), **given}))
            one = ceo_staff.project_members(self.repo)[name]
            self.assertIsNone(ceo_staff.refusal(name, one))
            return one["brief"], one.get("act")

        def leave(**change):
            path = self.repo / ".ceo" / "assigned" / f"{NAME}.json"
            path.write_text(json.dumps({**json.loads(path.read_text()), **change}))
            ceo_assign.dismiss(self.repo, NAME)
        self.assertEqual(assign(**added), (BRIEF, "echo approved:"))
        leave()
        self.assertEqual(assign(), (BRIEF, "echo approved:"))
        leave(brief="routines/agent.md")
        self.assertEqual(assign(), ("routines/agent.md", None), "one from before the trade comes back as another")
        leave()
        self.assertEqual(assign(**{**added, "brief": BRIEF, "act": "send --now"}), (BRIEF, "send --now"))
        self.assertEqual(assign("researcher", **added), ("routines/agent.md", None))
        with self.assertRaises(Refused):
            assign("other", trade="t", brief="routines/none.md")

    def kernel(self, script, *args, cwd=None):
        done = subprocess.run([sys.executable, "-B", str(KERNEL / script), *args], cwd=cwd or self.repo, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=120, env={**os.environ, "HOME": str(self.tmp)})
        self.assertEqual(done.returncode, 0, done.stderr or done.stdout)
        return done.stdout

    def test_added_as_the_app_adds_it_the_tick_runs_it_once_on_its_hour(self):
        self.declare("")
        conf = self.repo / "ceo.toml"
        conf.write_text('night = ""\ncleaner = ""\n' + conf.read_text().partition("[staff.")[0])
        (self.repo / ".gitignore").write_text(".ceo/\nceo.toml\nSTATUS.md\nRETURN.md\n")
        self.git("rm", "-q", "--cached", "--ignore-unmatch", "ceo.toml")
        self.commit("the project's own files")
        (self.tmp / "home" / "OWNER.md").write_text("Rules.\n")
        (self.tmp / "home" / "fleet.json").write_text(json.dumps({"ceos": [
            dict(name="shop", host="here", folder=str(self.repo), python=sys.executable, kernel=str(KERNEL / "ceo.py"))]}))
        self.kernel("tools/reach.py", "assign", "shop", NAME, "1d", "puts our finished texts in front of people", cwd=self.tmp)
        file = self.plan("one", post("Bring boots."), say())
        member = lambda: next(one for one in json.loads(self.kernel("ceo.py", "staff", "--json")) if one["name"] == NAME)
        for _ in range(3):
            self.kernel("ceo.py", "tick")
            time.sleep(.2)  # a second run, were there one, has begun by now
            end = time.monotonic() + 60
            while (one := member())["working"] is not None or not one["last"]:
                self.assertLess(time.monotonic(), end, f"the tick's run never ended: {one}")
                time.sleep(.05)
        self.assertEqual([row["line"] for row in self.book() if "exit" in row], ["on its schedule, every 1d"])
        self.assertEqual([(one["file"], one["what"], one["act"], one["state"]) for one in one["pieces"]], [(file, say(), "echo approved:", "waiting")])
        self.assertIn((KERNEL / BRIEF).read_text().strip(), (self.tmp / "told").read_text())

    def test_a_run_that_presses_for_him_changes_nothing(self):
        key = self.takes("one", post("Bring boots."), say())
        press = [[sys.executable, "-B", str(KERNEL / "ceo.py"), "press", key, *answer] for answer in (["yes"], ["no"], ["back", "--", "shorter"])]
        text = (self.tmp / "member.py").read_text().replace('sys.exit(plan["exit"])', f"""import subprocess
done = [subprocess.run(one, stdin=subprocess.DEVNULL, capture_output=True, text=True) for one in {press!r}]
(here / "pressed").write_text(json.dumps([[one.returncode, one.stderr] for one in done]))""")
        (self.tmp / "member.py").write_text(text)
        self.plan("", "", "Nothing today.", "")
        self.assertEqual(self.run_it()["exit"], 0)
        for code, why in json.loads((self.tmp / "pressed").read_text()):
            self.assertNotEqual(code, 0)
            self.assertIn("not signed", why)
        self.assertEqual((self.state(key), self.waits()), ("waiting", {".ceo/made/one.md": key}))
        self.assertFalse([row for row in self.book() if "pressed" in row])


if __name__ == "__main__":
    unittest.main()
