"""The client finder (order 1201), a trade that ships with the kernel: which lead may wait for the owner's press and which is refused with
its reason, that nobody comes twice from whatever page, where an approved lead lies, and that the publisher is judged as before. It runs
over test_press's project and keys; everybody named here is invented."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import ceo_press
import ceo_staff
import test_press

KERNEL, NAME, BRIEF = Path(__file__).resolve().parent, "client-finder", "routines/client-finder.md"
WISH = "- Small breweries within two hours that open or move soon."
FILES = {"wanted.md": f"# Wanted\n\n{WISH}\n- We want no private homes.\n- **Bakeries** by the sea.\n", "pages/moor.html": "<h1>Moor Brewery</h1>\n",
         "pages/fen.html": "<h1>Fen Brewery</h1>\n", "texts/oil.md": "Ready: yes, for Ferry\n\nOil stays. Wax goes.\n",
         "texts/rope.md": "Ready: yes, for Ferry\n\nRope holds.\n", ".gitignore": ".ceo/\n"}
MOOR, FEN, HILL = "pages/moor.html", "pages/fen.html", "https://hill.example/news?y=2026"


def lead(who="Moor Brewery", source=MOOR, asked=WISH, why="Why: It moves in May; its budget is not known.\n", first="You move in May. May we build the table?"):
    return f"For: {who}\nSource: {source}\nAsked: {asked}\n{why}\n{first}\n"


def say(who="Moor Brewery", source=MOOR):
    return f"Approve {who} as a lead, found at {source}."


class Words(unittest.TestCase):
    """What counts as a page's address and as the same name, with no project at all."""
    def test_an_address_names_one_page_of_the_web(self):
        for good in ("https://hill.example", "http://hill.example/", HILL, "HTTPS://Hill.Example:8080/a#b", "https://пекарня.example/о-нас", "https://a-b.example?x=1"):
            self.assertTrue(ceo_press.WEB.fullmatch(good), good)
        for bad in ("https://", "https://hill", "https:///hill.example", "hill.example", "a web search", "ftp://hill.example", "https://.example", "https://hill.",
                    "https://hill.example and more", "https://me:word" + "@hill.example", "see https://hill.example", "mailto:hill", ""):
            self.assertFalse(ceo_press.WEB.fullmatch(bad), bad)

    def test_a_name_is_known_again_in_other_letters_and_not_in_a_longer_name(self):
        for old, new in (("Moor Brewery", "MOOR  brewery"), ("Bäckerei Groß", "BÄCKEREI GROSS"), ("Caf\u00e9 Fen", "Cafe\u0301 fen"), ("Пекарня Йод", "ПЕКАРНЯ ЙОД"), ("Kadıköy", "KADIKÖY")):
            for one, other in ((old, new), (new, old)):
                self.assertTrue(ceo_press.names(say(one), other), (one, other))
        for old, new in (("Moorland Brewery", "Moor"), ("Moor-Fen", "Moor"), ("Moor", "Moor Brewery")):
            self.assertFalse(ceo_press.names(say(old), new), (old, new))


@unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen is not installed, and it checks every answer")
class Finder(unittest.TestCase):
    """A scratch project whose ceo.toml declares a client finder and a publisher, and no act for either."""
    setUpClass = classmethod(test_press.Pressed.setUpClass.__func__)
    git, state, press, refused, sent, book = (getattr(test_press.Pressed, name) for name in ("git", "state", "press", "refused", "sent", "book"))

    def setUp(self):
        test_press.Pressed.setUp(self)
        for name, text in FILES.items():
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text(text)
        self.commit("wanted")
        (self.repo / ".ceo" / "made").mkdir(parents=True)

    def commit(self, why):
        self.git("add", "-A")
        self.git("commit", "-qm", why)

    def declare(self, how, act=""):
        self.member = shlex.join([sys.executable, str(self.tmp / "member.py"), str(self.tmp)])
        conf = f"disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\n[workers]\nstand = {json.dumps(self.member)}\n"
        for name, brief in ((NAME, BRIEF), ("publisher", "routines/publisher.md")):
            conf += f'[staff.{name}]\ntrade = "looks"\ncommand = {json.dumps(self.member)}\nbrief = "{brief}"\n{act}'
        (self.repo / "ceo.toml").write_text(conf)

    def pieces(self, who=NAME):
        return next(one for one in ceo_staff.roster(self.repo) if one["name"] == who)["pieces"]

    def waits(self, who=NAME):
        return {one["file"]: one["key"] for one in self.pieces(who) if one["state"] == "waiting"}

    def plan(self, name, text, *says):
        file = f".ceo/made/{name}.md"
        says = [f"artifact: {file}", f"press: {says[0]}", "I found somebody."] if text else says
        (self.tmp / "plan.json").write_text(json.dumps(dict(file=file if text else "", text=text, says=says, exit=0)))
        return file

    def run_it(self, who=NAME):
        with mock.patch("sys.stdout"):
            code = ceo_staff.run(self.repo, b"OWNER\n", who, ["again"], 60)
        row = [one for one in self.book() if "exit" in one][-1]
        self.assertEqual(row["exit"], code)
        return row

    def takes(self, name, text, says, who=NAME):
        file = self.plan(name, text, says)
        row = self.run_it(who)
        self.assertIn(file, self.waits(who), row)
        return self.waits(who)[file]

    def fails(self, why, word, text, says, name="x", who=NAME):
        with self.subTest(why):
            was, _ = self.waits(who), self.plan(name, text, says)
            row = self.run_it(who)
            self.assertEqual((row["exit"], row["artifact"], self.waits(who)), (1, None, was), row)
            self.assertIn("not taken: ", row["result"])
            self.assertIn(word, row["result"])

    def test_an_approved_lead_is_found_from_its_record_and_nothing_is_sent(self):
        text = lead("Hill Brewery", HILL)
        key = self.takes("hill", text, say("Hill Brewery", HILL))
        [one] = self.pieces()
        self.assertEqual((one["act"], one["what"]), ("echo approved:", say("Hill Brewery", HILL)))
        self.assertEqual((self.press(key), self.state(key)), (0, "done"))
        copy = self.repo / ".ceo" / "press" / key / "hill.md"
        self.assertEqual((self.pieces()[0]["said"], copy.read_text()), (f"approved: {copy}", text))

    def test_nobody_comes_twice_whatever_he_said_and_from_whatever_page(self):
        key = self.takes("one", lead(), say())
        self.fails("while it waits", "Moor Brewery, or another piece", lead(source=FEN), say(source=FEN))
        self.assertEqual(self.press(key, "no"), 0)
        self.fails("after his no, on another page", "before", lead(source=HILL), say(source=HILL))
        self.fails("after his no, in other letters", "before", lead("MOOR brewery", FEN), say("MOOR brewery", FEN))
        self.fails("after his no, in Markdown", "before", lead("**Moor Brewery**", FEN), say("**Moor Brewery**", FEN))
        key = self.takes("two", lead("Fen Brewery", FEN), say("Fen Brewery", FEN))
        self.assertEqual(self.press(key), 0)
        self.fails("after his yes", "before", lead("Fen Brewery", HILL), say("Fen Brewery", HILL))
        self.fails("in a file that is taken", "before", lead("Hill Brewery", HILL), say("Hill Brewery", HILL), name="two")
        self.takes("three", lead("Hill Brewery", FEN), say("Hill Brewery", FEN))  # somebody else from a page used before

    def test_somebody_whose_sending_failed_may_come_again(self):
        self.declare("", 'act = "false"\n')
        key = self.takes("one", lead(), say())
        self.assertEqual((self.press(key), self.state(key)), (1, "failed"))
        self.takes("one", lead(), say())

    def test_one_he_sent_back_comes_again_and_a_bad_version_leaves_it_waiting(self):
        key = self.takes("one", lead(), say())
        self.plan("two", lead(first="Short. " * 50), say())
        self.assertEqual((self.press(key, "back", "shorter"), self.waits()), (1, {".ceo/made/one.md": key}))
        self.plan("two", lead(first="A table?"), say())
        self.assertEqual((self.press(key, "back", "shorter"), list(self.waits())), (0, [".ceo/made/two.md"]))
        self.assertIn("shorter", (self.tmp / "told").read_text())

    def test_what_may_not_wait_is_refused_with_one_reason(self):
        fen, says = dict(who="Fen Brewery", source=FEN), say("Fen Brewery", FEN)
        for why, word, text, says in (
                ("no source", "Source", lead(**fen).replace(f"Source: {FEN}\n", ""), says), ("no reason", "Why", lead(**fen, why=""), says),
                ("an empty reason", "Why", lead(**fen, why="Why: \n"), says), ("a reason of marks", "Why", lead(**fen, why="Why: ***\n"), says),
                ("nobody", "For:", lead("***", FEN), say("***", FEN)), ("no first line", "first line", lead(**fen, first=""), says),
                ("a file that is a post", "Why", lead(**fen).replace("Why: ", "Because: "), says),
                *((f"the source {one!r}", one, lead("Fen Brewery", one), say("Fen Brewery", one))
                  for one in ("a web search", "https://", "pages/none.html", "pages", "./pages/fen.html", ".ceo/made/x.md")),
                ("a wish nobody stated", "Big hotels", lead(**fen, asked="- Big hotels."), says),
                ("half a line that says the opposite", "private homes", lead(**fen, asked="private homes."), says),
                ("a wish of marks", "no whole line", lead(**fen, asked="**"), says),
                ("a letter", "300", lead(**fen, first="x" * 301), says), ("two paragraphs", "one line", lead(**fen, first="You open.\n\nA table?"), says),
                ("a press that hides who", "Fen Brewery", lead(**fen), f"Approve this lead, found at {FEN}."),
                ("a press that hides where", FEN, lead(**fen), "Approve Fen Brewery as a lead."),
                ("a press for a longer path", FEN, lead(**fen), say("Fen Brewery", "old/" + FEN))):
            self.fails(why, word, text, says)
        self.assertEqual(self.pieces(), [])
        self.takes("most", lead(**fen, first="x" * 300, asked="Bakeries by the sea."), say("Fen Brewery", FEN))  # a list's and bold marks are no words

    def test_a_whole_line_of_main_is_a_wish_wherever_its_marks_stand(self):
        lines = ("- We look for **small breweries**.", "> 1. Places to eat, *especially `restaurants`*, by the sea", "- **Micro**breweries!", "We like __bakeries__: _soon_.",
                 "- Halls (***refurbished***), or snake_case_names", "- Ищем «**пивоварни**».", "+ `a+b(c)[d]`.", "- **?!**.", "We want " + "x" * 200_000 + "**.")
        (self.repo / "more.md").write_text("# More\n\n" + "\n".join(lines) + "\n")
        self.commit("marks")
        main = self.git("rev-parse", "main").strip()
        for at, line in enumerate(lines):
            for asked in {line, ceo_press.bare(line)}:  # as it stands, and with its marks lost in the copy
                file = self.repo / ".ceo" / "made" / f"{at}.md"
                file.write_text(lead(asked=asked))
                made = [{"file": f".ceo/made/{at}.md", "what": say(), "bytes": ceo_press.digest(file.read_bytes())}]
                with self.subTest(asked[:60]):
                    self.assertIsNone(ceo_press.unfit(self.repo, {}, made, None, main, True))
        self.takes("one", lead(asked=lines[1]), say())
        self.fails("half of a marked line", "no whole line", lead("Fen Brewery", FEN, "**small breweries**."), say("Fen Brewery", FEN))

    def test_a_page_or_a_wish_the_run_put_on_main_itself_counts_for_nothing(self):
        real = ceo_staff.work

        def works(*args, **more):
            (self.repo / "pages/new.html").write_text("New Brewery\n")
            (self.repo / "more.md").write_text("- Big hotels.\n")
            self.commit("mine")
            return real(*args, **more)
        with mock.patch("ceo_staff.work", works):
            self.fails("its own page", "main holds no text pages/new.html", lead("New Brewery", "pages/new.html"), say("New Brewery", "pages/new.html"))
        self.git("reset", "-q", "--soft", "HEAD")
        self.git("rm", "-qf", "pages/new.html", "more.md")
        self.commit("gone")
        with mock.patch("ceo_staff.work", works):
            self.fails("its own wish", "Big hotels", lead(asked="- Big hotels."), say())

    def test_a_day_with_nobody_is_a_good_run_and_it_is_told_who_came_before(self):
        self.press(self.takes("one", lead(), say()), "no")
        self.plan("", "", "Nobody today: no other page fits.", "")
        row = self.run_it()
        self.assertEqual((row["exit"], row["result"], self.waits()), (0, "Nobody today: no other page fits.", {}))
        told = (self.tmp / "told").read_text()
        self.assertIn((KERNEL / BRIEF).read_text().strip(), told)
        before = json.loads(told.partition("# What you did before, as main holds it\n\n")[2].partition("\n\n# The line")[0])
        self.assertEqual([(one["what"], one["state"]) for one in before["prepared"]], [(say(), "no")])

    def test_the_publisher_is_held_to_its_own_rules_as_before(self):
        post = lambda place, body="Oil stays.", more="": f"For: {place}\nSource: texts/oil.md\nAsked: Ready: yes, for Ferry\n{more}\n{body}\n"
        says = lambda place: f"Approve the post for {place} from texts/oil.md."
        self.takes("ferry", post("Ferry"), says("Ferry"), "publisher")
        self.takes("letter", post("Letter"), says("Letter"), "publisher")  # one text for two places
        rope = lambda words: words.replace("oil.md", "rope.md").replace("Oil stays.", "Rope holds.")
        self.takes("rope", rope(post("Ferry")), rope(says("Ferry")), "publisher")  # and two texts for one place
        self.fails("the same place again", "a post for Ferry", post("Ferry", "Wax goes."), says("Ferry"), who="publisher")
        self.fails("words that are not his", "does not say: Come", post("Yard", "Come and see!"), says("Yard"), who="publisher")
        for more in ("Why: It fits.\n", "Why: ***\n"):
            self.fails("a lead's form", "and Asked:, then a blank line and the post", post("Yard", more=more), says("Yard"), who="publisher")
        web = post("Yard").replace("texts/oil.md", HILL)
        self.fails("a page of the web", f"main holds no text {HILL}", web, f"Approve the post for Yard from {HILL}.", who="publisher")

    def kernel(self, script, *args, cwd=None):
        done = subprocess.run([sys.executable, "-B", str(KERNEL / script), *args], cwd=cwd or self.repo, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=120, env={**os.environ, "HOME": str(self.tmp)})
        self.assertEqual(done.returncode, 0, done.stderr or done.stdout)
        return done.stdout

    def test_added_in_the_app_or_by_command_it_is_one_client_finder_and_the_tick_runs_it_once(self):
        conf = self.repo / "ceo.toml"
        conf.write_text('night = ""\ncleaner = ""\n' + conf.read_text().partition("[staff.")[0])
        (self.repo / ".gitignore").write_text(".ceo/\nceo.toml\nSTATUS.md\nRETURN.md\n")
        self.git("rm", "-q", "--cached", "--ignore-unmatch", "ceo.toml")
        self.commit("the project's own files")
        (self.tmp / "home" / "OWNER.md").write_text("Rules.\n")
        (self.tmp / "home" / "fleet.json").write_text(json.dumps({"ceos": [
            dict(name="shop", host="here", folder=str(self.repo), python=sys.executable, kernel=str(KERNEL / "ceo.py"))]}))
        self.kernel("ceo.py", "staff", "assign", "scout", "--trade", "finds breweries", "--brief", BRIEF, "--model", "stand")
        self.kernel("tools/reach.py", "assign", "shop", NAME, "1d", "finds places that need a long table", cwd=self.tmp)
        members = ceo_staff.project_members(self.repo)
        self.assertEqual([(members[name]["brief"], members[name]["act"]) for name in ("scout", NAME)], [(BRIEF, "echo approved:")] * 2)
        file = self.plan("one", lead(), say())
        member = lambda: next(one for one in json.loads(self.kernel("ceo.py", "staff", "--json")) if one["name"] == NAME)
        for _ in range(2):
            self.kernel("ceo.py", "tick")
            time.sleep(.2)  # a second run, were there one, has begun by now
            end = time.monotonic() + 60
            while (one := member())["working"] is not None or not one["last"]:
                self.assertLess(time.monotonic(), end, f"the tick's run never ended: {one}")
                time.sleep(.05)
        self.assertEqual([row["line"] for row in self.book() if "exit" in row], ["on its schedule, every 1d"])
        self.assertEqual([(one["file"], one["what"], one["act"], one["state"]) for one in one["pieces"]], [(file, say(), "echo approved:", "waiting")])
        self.fails("somebody another client finder of the project brought", "before", lead(source=FEN), say(source=FEN), who="scout")


if __name__ == "__main__":
    unittest.main()
