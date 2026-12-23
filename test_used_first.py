"""Nothing is handed to the owner as ready to try before its CEO has used it: a try names what was used and on which commit of
main, a use and a headless trial stand until a merge under their intent, and `Try: none` closes a repair with neither."""
import json
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import book
import ceo_serves
import ceo_staff
import ceo_tell
import ceo_trial
import test_book_close
import test_calm_column as column
from test_book_close import order
from test_ceo import USED, hand
from tools import glance

SHOP = "# Shop\n\n## Map\n### Now\n- plans/shop.md — shop\n  - The till #p1\n"
PATH = "intents/shop.md"


class Used(test_book_close.TickCase):
    file, land, show, pass_trial, use, book = (vars(test_book_close.Close)[name] for name in ("file", "land", "show", "pass_trial", "use", "book"))

    def shop(self, text=SHOP):
        self.file({PATH: text, "plans/shop.md": "# Shop\n- orders/001-till.md\n", "orders/001-till.md": order("The till", f"{PATH} #p1 finishes")})
        self.land("001-till")

    def states(self):
        one = next(i for i in self.book()["book"]["intents"] if i["intent"] == PATH)
        return [p["state"] for p in one.get("unproven", ())]

    def refused(self, args, why):
        main = self.git("rev-parse", "main")
        done = self.ceo(*args)
        self.assertEqual((done.returncode, done.stderr.startswith("ceo: refused: ")), (2, True), (args, done.stdout, done.stderr))
        self.assertIn(why, done.stderr, args)
        self.assertEqual(self.git("rev-parse", "main"), main, f"a refused try wrote something: {args}")

    def test_a_build_is_a_commit_of_main_named_by_its_hash_alone(self):
        self.shop()
        self.pass_trial(PATH)
        main, tree = self.git("rev-parse", "main"), self.git("rev-parse", "main^{tree}")
        self.git("tag", "-a", "-m", "a release", "v1", "main")
        self.git("checkout", "-qb", "side")
        self.file({"side.txt": "built, never merged\n"}, "a side branch")
        side = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        self.git("branch", "deadbee", "main")  # a branch may spell a hash
        never = "the commit of main its CEO used"
        for named in ("main", "HEAD", "side", "v1", "deadbee", main[:6], f"{main}~0", "0" * 40, main + "0", tree, self.git("rev-parse", "v1"), side, "--all"):
            self.refused(hand(self, "Shop", "--intent", PATH, build=named), never)
        self.refused(("need", "try", "Shop", "--used", USED, "--intent", PATH), never)
        for args in (("--build", main), ("--build", main, "--used"), ("--used", USED, "--build"), ("--used", USED, "--used", USED, "--build", main),
                     ("--used", USED, "more", "--build", main)):
            self.assertEqual(self.ceo("need", "try", "Shop", *args).returncode, 2, args)
        self.assertIsNone(self.show("book.jsonl"))
        mixed = self.ceo("need", "try", "Shop", "is", "ready", "--build", main[:9].upper(), "--intent", PATH, "--used", USED)  # any order, any case
        self.assertEqual(mixed.returncode, 0, mixed.stderr)
        row = json.loads(self.show("book.jsonl"))
        self.assertEqual((row["what"], row["used"], row["build"], row["intent"]), ("Shop is ready", USED, main, PATH))

    def test_a_use_and_a_trial_grow_old_by_a_merge_under_their_intent_and_by_nothing_else(self):
        self.shop()
        self.assertEqual(self.states(), ["not used"])
        self.pass_trial(PATH)
        build = self.git("rev-parse", "main")
        self.file({"other.py": "code\n"}, "code of no intent")
        self.file({"orders/002-other.md": order("Other", "on top")}, "other work")
        self.land("002-other")
        done = self.ceo(*hand(self, "Shop", "--intent", PATH, build=build))
        self.assertEqual((done.returncode, self.states()), (0, []), done.stderr)
        self.assertEqual(self.ceo("need", "done", "1").returncode, 0)
        self.assertEqual(self.states(), [], "his having tried it took the use away")
        self.file({"orders/003-more.md": order("More", f"{PATH} on top")}, "more")
        self.land("003-more")
        self.assertEqual(self.states(), ["not used"], "a merge under the intent left an older use standing")
        self.refused(hand(self, "Shop", "--intent", PATH, build=build), "is older than the last merge under")
        self.refused(hand(self, "Shop", "--intent", PATH), "no trial passed")
        self.pass_trial(PATH)
        self.use(PATH)
        self.idle_tick()
        self.assertTrue(self.show("intents/shop.closed").endswith(": every step is built or dropped.\n"))

    def test_the_trial_and_the_use_ask_one_rule(self):
        self.shop()
        build = self.git("rev-parse", "main")
        self.pass_trial(PATH)
        self.use(PATH)
        with patch.dict(os.environ, self.env):
            main = self.git("rev-parse", "main")
            one, waved, _ = book.map_at(self.repo, main, PATH)
            rows = ceo_trial.rows_of(one)
            read = lambda: (ceo_trial.used(self.repo, main, PATH, rows, waved), bool(ceo_trial.passed(self.repo, PATH, main, rows, waved)),
                            not ceo_trial.due(self.repo, PATH, main, rows, waved))
            self.assertEqual((ceo_trial.stands(self.repo, build, main, rows, waved), read()), (True, (True, True, True)))
            with patch.object(ceo_trial, "stands", return_value=False):
                self.assertEqual(read(), (False, False, False))
            self.assertFalse(ceo_trial.stands(self.repo, "0" * 40, main, rows, waved), "a commit main does not hold stands")

    def test_a_repair_says_try_none_under_its_map_on_a_line_of_its_own(self):
        for text, said in ((SHOP + "Try: none\n", True), (SHOP.replace("### Now", "try:NONE  \r\n### Now"), True), (SHOP.replace("## Map", "Try: none\n\n## Map"), False),
                           (SHOP + "\n## His words\nTry: none\n", False), (SHOP + "- Try: none\n", False), (SHOP + "Try: none of it\n", False), ("Try: none\n", False)):
            self.assertEqual(ceo_serves.no_try(text), said, text)
        self.shop(SHOP + "- It adds up #q1\nTry: none\n\n## His words\n- \"a till\"\n")
        self.idle_tick()
        self.assertEqual((self.states(), self.show("intents/shop.closed")), (["not yet run", "unanswered"], None))
        self.file({PATH: self.show(PATH).replace('"a till"', '"a till" #p1')}, "his words answered")
        self.assertEqual(self.ceo("proof", PATH, "#q1", "true").returncode, 0)
        self.assertEqual(self.states(), [])
        self.idle_tick()
        self.assertTrue(self.show("intents/shop.closed").endswith(
            ": every step is built or dropped and every proof line passed; closed without a try: nothing in it for the owner to open.\n"))
        self.assertEqual((self.show("book.jsonl"), (self.repo / ".ceo/trials/shop.json").exists()), (None, False))

    def test_every_prompt_that_offers_a_try_names_its_use_and_build(self):
        told = (ceo_tell.brief("Go", 1, 1, "x", [], [], book.NEEDS), ceo_staff.told_text("poster", {"trade": "posts"}, b"", None, "Go").decode())
        for text in told:
            self.assertIn("`ceo.py need try <words> --used <what you used and saw> --build <commit>`", text)
            self.assertIn("`ceo.py need taste <words>`", text)

    @unittest.skipUnless(column.NODE, "node is not installed, and the app's column is drawn in it")
    def test_both_pages_show_the_use_first_and_whole_and_skip_one_that_is_no_words(self):
        said = 'used <b>it</b> & "paid" ' + "again and again " * 60
        shop = column.intent("Shop", 1, 1, column.HOUR, state="built", wishes=[dict(said="a till", answered=True, answer="built: The till")])
        for used, want in ((said, [f"Used by its CEO — {said}", "a till — built: The till"]), ("  ", ["a till — built: The till"]), (["x"], ["a till — built: The till"])):
            need = {**column.need("try", "Shop", column.HOUR), "intent": shop["intent"], "used": used}
            status = column.status("p", column.book(needs=[need, {**column.need("taste", "Pick", column.HOUR), "used": said}], intents=[shop]))
            html, root = column.Column.draw(self, column.feed(status), lanes=["try", "taste"])
            page = glance.page([("p.json", json.dumps(status))], datetime.now(timezone.utc), "")
            for name, text, tree in (("app", html, root), ("phone", page, column.Tree(page).root)):
                self.assertEqual([" ".join(column.words(p).split()) for p in column.every(tree, "wi")], [" ".join(w.split()) for w in want], name)
                self.assertNotIn("<b>it", text, name)


if __name__ == "__main__":
    unittest.main()
