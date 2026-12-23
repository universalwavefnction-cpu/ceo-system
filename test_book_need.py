"""A need names its intent as a field, a try also what its CEO used, older ones take theirs only from the closing commit,
and a built closed intent stays in the book while an open need names it without counting in the project's figures."""
import json
import subprocess
import unittest

import book
from test_ceo import USED, hand, order_text
from test_tick import TickCase

MONEY = ("# Money\n\n## Map\n### Book\n- plans/money.md — the book\n  - Bills are tracked #p1\n  - Reminders are sent #p2\n"
         "  - ~~A ledger export~~ #p3\n- The owner pays a bill from his phone #q1\n- A week of bills reads right #q2\n")
NEXT = "# Next\n\n## Map\n### Now\n- plans/next.md — next work\n  - A next step #p1\n"
OLD = "# Old\n\n## Map\n### Then\n- plans/old.md — old work\n  - An old step #p1\n"
OTHER = "# Other\n\n## Map\n### Then\n- plans/other.md — other work\n  - Another old step #p1\n"
OWED = ["Proof owed: The owner pays a bill from his phone (intents/money.md)",
        "Proof owed: A week of bills reads right (intents/money.md)"]


def order(title, said):
    return order_text("test -f built", title=title).replace("\n## Goal", f"\n\nServes: {said}\n\n## Goal", 1)


class Need(TickCase):
    def file(self, files, message="filed"):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def land(self, *slugs):
        self.git("commit", "-q", "--allow-empty", "-m", "landed " + " ".join(slugs))
        for slug in slugs:
            self.run_dir(slug).mkdir(parents=True, exist_ok=True)
            (self.run_dir(slug) / "result.json").write_text(json.dumps(dict(
                order=f"orders/{slug}.md", state="done", merged=self.git("rev-parse", "HEAD"))))

    def rows(self):
        done = subprocess.run(["git", "show", "main:book.jsonl"], cwd=self.repo, env=self.env, capture_output=True, text=True)
        return [json.loads(line) for line in done.stdout.splitlines() if line.strip()] if done.returncode == 0 else []

    def book(self):
        done = self.ceo("board", "--name", "x", "--host", "here")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)["book"]

    def prove(self):  # both proof lines of money, each by the command that reads it
        for key in ("#q1", "#q2"):
            self.assertEqual(self.ceo("proof", "intents/money.md", key, "true").returncode, 0)

    def scene(self):  # money (open, keyed), next (open, keyed, nothing filed), old (keyed, built, closed by hand)
        self.file({"intents/money.md": MONEY, "plans/money.md": "# Money\n- orders/001-bills.md\n- orders/002-reminders.md\n",
                   "orders/001-bills.md": order("Bills are tracked", "intents/money.md #p1 finishes"),
                   "orders/002-reminders.md": order("Reminders are sent", "intents/money.md #p2 finishes"),
                   "intents/next.md": NEXT, "intents/old.md": OLD, "intents/old.closed": "Closed by hand.\n",
                   "plans/old.md": "# Old\n- orders/003-old.md\n",
                   "orders/003-old.md": order("An old step", "intents/old.md #p1 finishes")})
        self.land("003-old")

    def test_a_need_names_its_intent_and_the_door_refuses_one_it_cannot_name(self):
        self.scene()
        done = self.ceo(*hand(self, "Try the bills", "--intent", "intents/money.md"))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        row = self.rows()[-1]
        self.assertEqual(list(row), ["need", "id", "what", "intent", "used", "build", "at", "main"],
                         f"the need row does not carry its intent as a field: {row}")
        self.assertEqual((row["id"], row["what"], row["intent"]), (1, "Try the bills", "intents/money.md"))
        self.assertEqual(self.ceo("need", "taste", "Pick a bank").returncode, 0)
        self.assertEqual(list(self.rows()[-1]), ["need", "id", "what", "at", "main"], "a need naming no intent gained a field")
        kept = self.rows()
        for args, why in ((("try", "x", "--intent", "intents/none.md"), "is no intent on main"),
                          (("try", "x", "--intent", "intents/old.md"), "is closed"),
                          (("try", "x", "--intent", "plans/money.md"), "comes once, last"),
                          (("try", "x", "--intent", "intents/a/b.md"), "comes once, last"),
                          (("try", "x", "--intent"), "comes once, last"),
                          (("try", "--intent", "intents/money.md", "x"), "comes once, last"),
                          (("try", "x", "--intent", "intents/money.md", "--intent", "intents/money.md"), "comes once, last"),
                          (("try", "--intent", "intents/money.md"), "the words must be one line")):
            done = self.ceo("need", *args)
            self.assertEqual(done.returncode, 2, f"need {args} was not refused: {done.stdout}{done.stderr}")
            self.assertIn("ceo: refused:", done.stderr)
            self.assertIn(why, done.stderr, f"need {args} was refused for another reason")
        self.assertEqual(self.rows(), kept, "a refused need wrote a row")
        needs = self.book()["needs"]
        self.assertEqual([list(n) for n in needs], [["id", "kind", "what", "intent", "at", "used"], ["id", "kind", "what", "intent", "at"]],
                         f"the status file's needs are not in their shape: {needs}")
        self.assertEqual([(n["id"], n["kind"], n.get("intent", "no field")) for n in needs],
                         [(1, "try", "intents/money.md"), (2, "taste", None)])

    def test_a_built_intent_stays_in_the_book_while_a_need_names_it(self):
        self.scene()
        self.assertEqual(self.ceo("need", "taste", "Pick layout", "--intent", "intents/money.md").returncode, 0)
        self.land("001-bills", "002-reminders")
        self.prove()
        (self.repo / ".ceo" / "trials").mkdir(parents=True, exist_ok=True)
        (self.repo / ".ceo" / "trials" / "money.json").write_text(json.dumps({
            "intent": "intents/money.md", "main": self.git("rev-parse", "main"), "at": "2026-12-16T00:00:00+00:00",
            "runs": True, "valid": True, "how_to_open": "open intents/money.md", "saw": "Bills ran cleanly.",
            "broken": [], "proof_cmd": "", "error": "", "fix_order": "",
        }))
        self.assertEqual(self.ceo(*hand(self, "Money — ready for you to try", "--intent", "intents/money.md")).returncode, 0)
        self.idle_tick()
        self.assertEqual([(r["need"], r["what"], r.get("intent"), r.get("used")) for r in self.rows()],
                         [("taste", "Pick layout", "intents/money.md", None),
                          ("try", "Money — ready for you to try", "intents/money.md", USED)], "the close wrote a need of its own")
        got = self.book()
        self.assertEqual([i["intent"] for i in got["intents"]], ["intents/next.md", "intents/money.md"],
                         "a closed intent a need names is not listed as built after the open ones, or an unnamed closed one is listed")
        money = got["intents"][1]
        self.assertEqual((money["state"], money["percent"], money["built"], money["total"]), ("built", 100, 2, 2))
        self.assertEqual([(s["key"], s["state"]) for s in money["steps"]], [("#p1", "built"), ("#p2", "built"), ("#p3", "dropped")])
        self.assertEqual((got["percent"], got["built"], got["total"]), (0, 0, 1), "the project's figures counted a closed intent")
        self.assertEqual(self.ceo("need", "done", "1").returncode, 0)
        self.assertIn("intents/money.md", [i["intent"] for i in self.book()["intents"]], "the intent left while a need still names it")
        self.assertEqual(self.ceo("need", "done", "2").returncode, 0)
        self.assertEqual([i["intent"] for i in self.book()["intents"]], ["intents/next.md"],
                         "the intent stayed after its last need was done")

    def test_a_built_intent_closing_on_a_local_launch_keeps_its_row_plain_and_its_page_says_the_command_whole(self):
        """The try's row holds no command; the whole local one is read from the kept verdict."""
        self.scene()
        self.land("001-bills", "002-reminders")
        self.prove()
        how = 'cd ~/dev/money\nopen "./app/target/release/bundle/macos/Money Book.app"'
        (self.repo / ".ceo" / "trials").mkdir(parents=True, exist_ok=True)
        (self.repo / ".ceo" / "trials" / "money.json").write_text(json.dumps({
            "intent": "intents/money.md", "main": self.git("rev-parse", "main"), "at": "2026-12-16T00:00:00+00:00",
            "runs": True, "valid": True, "how_to_open": how, "saw": "The book opened.",
            "broken": [], "proof_cmd": "", "error": "", "fix_order": "",
        }))
        self.file({"note.txt": "other work\n"}, "the trial stands on an older main")
        self.assertEqual(self.ceo(*hand(self, "Money — ready for you to try", "--intent", "intents/money.md")).returncode, 0)
        self.idle_tick()
        self.assertEqual([list(r) for r in self.rows()], [["need", "id", "what", "intent", "used", "build", "at", "main"]], self.rows())
        self.assertEqual([(n["kind"], n.get("opens")) for n in self.book()["needs"]], [("try", how)],
                         "the page does not carry the local try's whole command from its kept verdict")

    def test_a_need_the_tick_wrote_before_names_its_intent_from_the_commit_that_closed_it(self):
        self.scene()
        self.file({"intents/other.md": OTHER}, "file other")
        self.land("001-bills", "002-reminders")
        base, at = self.git("rev-parse", "HEAD"), "2026-12-10T21:35:25+00:00"
        older = json.dumps({"need": "eye", "id": 1, "what": OWED[0], "at": at, "main": base}) + "\n"
        self.file({"intents/money.closed": "Built and closed by the tick.\n", "book.jsonl": older}, "Close intents/money.md: built")
        self.assertEqual(self.ceo(*hand(self, "Try the shop (intents/next.md)")).returncode, 0)
        both = json.dumps({"need": "eye", "id": 3, "what": "Proof owed: something (intents/other.md)", "at": at, "main": base})
        self.file({"intents/other.closed": "Closed.\n", "intents/next.closed": "Closed.\n",
                   "book.jsonl": "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in self.rows()) + both + "\n"}, "two closed at once")
        got = self.book()
        self.assertEqual([(n["id"], n.get("intent", "no field")) for n in got["needs"]], [(1, "intents/money.md"), (2, None), (3, None)],
                         "an older need's intent was guessed from its words, or not taken from the commit that closed it")
        self.assertEqual([i["intent"] for i in got["intents"]], ["intents/money.md"])
        self.assertEqual(got["intents"][0]["state"], "built")

    def test_refusal_order_untouched_commands_unkeyed_intents_and_row_sanitization(self):
        self.scene()
        self.file({"intents/plain.md": "# Plain\n\n## Map\n### Now\n- plans/plain.md — unkeyed\n  - Step without key\n",
                   "intents/ghost.closed": "Closed without md.\n", "intents/dir.md/child.txt": "not a file\n"}, "extra intents")
        for args, why in (
            (("need", "coffee", "--intent", "bad"), "never `coffee`"),
            (("need", "try", "--intent"), "comes once, last"),
            (("need", "try", "--intent", "intents/none.md"), "the words must be one line"),
            (("need", "try", "x", "--intent", "intents/ghost.md"), "is no intent on main"),
            (("need", "try", "x", "--intent", "intents/dir.md"), "is no intent on main"),
            (("need", "try", "x", "--intent", "intents/.md"), "comes once, last"),
            (("need", "done", "1", "--intent", "intents/money.md"), "`1 --intent intents/money.md` is no open need"),
        ):
            done = self.ceo(*args)
            self.assertEqual(done.returncode, 2, f"{args}: {done.stdout}{done.stderr}")
            self.assertIn(why, done.stderr, f"{args}: {done.stderr}")
        # `say`, quoted `--intent` inside words, `--intent=...`, 300-char words with `--intent`, and unkeyed open intents.
        self.assertEqual(self.ceo("say", "We keep", "--intent", "intents/money.md").returncode, 0)
        self.assertEqual(self.ceo(*hand(self, "Check --intent flag")).returncode, 0)
        self.assertEqual(self.ceo("need", "try", "Try", *hand(self, "--intent=intents/money.md")[2:]).returncode, 0)
        self.assertEqual(self.ceo("need", "blocker", "a" * 300, "--intent", "intents/plain.md").returncode, 0)
        rows = self.rows()
        self.assertEqual(rows[0]["say"], "We keep --intent intents/money.md")
        self.assertNotIn("intent", rows[0])
        self.assertEqual((rows[1]["what"], "intent" in rows[1]), ("Check --intent flag", False))
        self.assertEqual((rows[2]["what"], "intent" in rows[2]), ("Try --intent=intents/money.md", False))
        self.assertEqual((len(rows[3]["what"]), rows[3]["intent"]), (300, "intents/plain.md"))
        got = self.book()
        self.assertNotIn("intents/plain.md", [i["intent"] for i in got["intents"]])
        self.assertEqual(got["needs"][-1]["intent"], "intents/plain.md")
        # `book_rows` keeps only valid `intents/[^/]+\.md` string values on need rows and drops invalid ones without dropping the row.
        base, at = self.git("rev-parse", "HEAD"), "2026-12-10T21:35:25+00:00"
        extras = [
            {"say": "Extra intent on say.", "intent": "intents/money.md", "at": at, "main": base},
            {"done": 1, "intent": "intents/money.md", "at": at, "main": base},
            {"need": "word", "id": 10, "what": "Null intent", "intent": None, "at": at, "main": base},
            {"need": "word", "id": 11, "what": "Bad type", "intent": 99, "at": at, "main": base},
            {"need": "word", "id": 12, "what": "Bad path", "intent": "plans/money.md", "at": at, "main": base},
            {"need": "word", "id": 13, "what": "Nested path", "intent": "intents/a/b.md", "at": at, "main": base},
            {"need": "word", "id": 14, "what": "Good path", "intent": "intents/money.md", "at": at, "main": base},
        ]
        self.file({"book.jsonl": "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows + extras)}, "manual rows")
        parsed = book.book_rows(self.repo, self.git("rev-parse", "main"))
        tail = parsed[-len(extras):]
        self.assertEqual([list(r) for r in tail[:2]], [["say", "at", "main"], ["done", "at", "main"]])
        self.assertEqual([(r["id"], "intent" in r) for r in tail[2:]],
                         [(10, False), (11, False), (12, False), (13, False), (14, True)])

    def test_closed_non_built_intent_is_omitted_without_unbooked_and_built_intents_sort_by_path(self):
        self.scene()
        # Add open built `intents/z.md` (sorts after closed built `intents/old.md`) and closed unbuilt `intents/other.md`.
        self.file({"intents/z.md": "# Z\n\n## Map\n### All\n- plans/z.md — z\n  - Z step #p1\n",
                   "plans/z.md": "# Z\n- orders/004-z.md\n",
                   "orders/004-z.md": order("Z step", "intents/z.md #p1 finishes"),
                   "intents/other.md": OTHER, "intents/other.closed": "Closed unfinished.\n"}, "z and unfinished closed")
        self.land("004-z")
        base, at = self.git("rev-parse", "HEAD"), "2026-12-10T21:35:25+00:00"
        rows = [
            {"need": "eye", "id": 1, "what": "Check old", "intent": "intents/old.md", "at": at, "main": base},
            {"need": "eye", "id": 2, "what": "Check unfinished", "intent": "intents/other.md", "at": at, "main": base},
        ]
        self.file({"book.jsonl": "".join(json.dumps(r) + "\n" for r in rows)}, "needs for closed intents")
        got = self.book()
        self.assertEqual([(i["intent"], i["state"]) for i in got["intents"]],
                         [("intents/money.md", "building"), ("intents/next.md", "next in line"),
                          ("intents/old.md", "built"), ("intents/z.md", "built")],
                         "closed built intent did not sort by path beside open built intent, or closed unbuilt intent appeared")
        self.assertEqual((got["built"], got["total"]), (1, 4), "project totals counted closed built intent")
        # Direct book.page check: a closed map whose finishing step lacks a merge commit is not listed and adds no unbooked fact.
        row = dict(number="009", title="No merge", state="landed", how="merged", piece="#p1", merged_at=at, commit=None)
        status = {"main": self.git("rev-parse", "main"), "bugs": None, "maps": [
            {"intent": "intents/old.md", "title": "Old", "open": False, "stages": [
                {"pieces": [{"key": "#p1", "line": "An old step"}], "orders": [row]}]}]}
        served = {"orders/009-no-merge.md": {"serves": "line", "intent": "intents/old.md", "line": "#p1", "ends": "finishes"}}
        page = book.page(self.repo, status, served)["book"]
        self.assertEqual((page["intents"], page["unbooked"]), ([], []))

    def test_legacy_need_commit_history_edges_first_parent_merges_renames_and_readds(self):
        self.scene()
        base, at = self.git("rev-parse", "HEAD"), "2026-12-10T21:35:25+00:00"
        row = lambda nid, what: json.dumps({"need": "eye", "id": nid, "what": what, "at": at, "main": base}) + "\n"
        # 1. Modifying an existing .closed does not name that intent.
        self.file({"intents/old.closed": "Edited.\n", "book.jsonl": row(1, "Modified closed")}, "edit old closed")
        # 2. Replacing a deleted .closed with an identically worded new .closed still counts as adding the new one (--no-renames).
        (self.repo / "intents/old.closed").unlink()
        self.file({"intents/other.md": OTHER, "intents/other.closed": "Edited.\n", "intents/sub/nested.closed": "Nested.\n",
                   "book.jsonl": (self.repo / "book.jsonl").read_text() + row(2, "Replaced closed + nested")}, "replace closed")
        # 3. Merge commit where side branch adds only book.jsonl while main already had intents/next.closed (must be None).
        self.git("checkout", "-qb", "side-book-only")
        self.file({"book.jsonl": (self.repo / "book.jsonl").read_text() + row(3, "Side book only")}, "side adds 3")
        self.git("checkout", "-q", "main")
        self.file({"intents/next.closed": "Closed on main.\n"}, "main closes next")
        self.git("merge", "-q", "--no-ff", "-m", "merge side book only", "side-book-only")
        # 4. Merge commit where side branch adds intents/money.closed + need 4 (must name intents/money.md).
        self.git("checkout", "-qb", "side-close")
        self.file({"intents/money.closed": "Closed on side.\n",
                   "book.jsonl": (self.repo / "book.jsonl").read_text() + row(4, "Side close")}, "side closes money")
        self.git("checkout", "-q", "main")
        self.file({"note.txt": "main moved\n"}, "main moves")
        self.git("merge", "-q", "--no-ff", "-m", "merge side close", "side-close")
        # 5. Removing and re-adding need 4 in a commit without .closed clears its commit-inferred intent.
        self.assertEqual([(n["id"], n["intent"]) for n in self.book()["needs"]],
                         [(1, None), (2, "intents/other.md"), (3, None), (4, "intents/money.md")])
        kept_lines = [line for line in (self.repo / "book.jsonl").read_text().splitlines() if json.loads(line)["id"] != 4]
        self.file({"book.jsonl": "\n".join(kept_lines) + "\n"}, "drop 4")
        self.file({"book.jsonl": "\n".join(kept_lines) + "\n" + row(4, "Readded without close")}, "readd 4")
        self.assertEqual([(n["id"], n["intent"]) for n in self.book()["needs"]],
                         [(1, None), (2, "intents/other.md"), (3, None), (4, None)])

    def test_root_commit_close_and_origin_main_check(self):
        # A legacy need added in the initial (root) commit alongside one .closed file still names that intent.
        fresh = self.tmp / "root-repo"
        fresh.mkdir()
        at, sha = "2026-12-10T21:35:25+00:00", "a" * 40
        for rel, text in (
            ("intents/first.md", OLD),
            ("intents/first.closed", "Closed at root.\n"),
            ("book.jsonl", json.dumps({"need": "eye", "id": 1, "what": "Check first", "at": at, "main": sha}) + "\n"),
        ):
            (fresh / rel).parent.mkdir(parents=True, exist_ok=True)
            (fresh / rel).write_text(text)
        for args in (("init", "-q", "-b", "main"), ("add", "-A"), ("commit", "-qm", "root close")):
            subprocess.run(["git", *args], cwd=fresh, env=self.env, check=True, capture_output=True)
        head = subprocess.run(["git", "rev-parse", "main"], cwd=fresh, env=self.env, check=True, capture_output=True, text=True).stdout.strip()
        self.assertEqual(book.closed_by(fresh, head, {1}, book.book_rows(fresh, head)), {1: "intents/first.md"})
        # With an origin whose main closed an intent local main still shows open, `ceo.py need --intent` checks origin's main.
        self.scene()
        bare = self.tmp / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], env=self.env, check=True, capture_output=True)
        self.git("remote", "add", "origin", str(bare))
        self.git("push", "-q", "origin", "main")
        other = self.tmp / "other-clone"
        subprocess.run(["git", "clone", "-q", str(bare), str(other)], env=self.env, check=True, capture_output=True)
        (other / "intents/money.closed").write_text("Closed on origin.\n")
        for args in (("add", "-A"), ("commit", "-qm", "close on origin"), ("push", "-q", "origin", "main")):
            subprocess.run(["git", *args], cwd=other, env=self.env, check=True, capture_output=True)
        done = self.ceo("need", "try", "Try bills", "--intent", "intents/money.md")
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn("`intents/money.md` is closed: a need names an open intent", done.stderr)


if __name__ == "__main__":
    unittest.main()
