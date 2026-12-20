"""The scribe (ceo_scribe.py), read without a model: its due time (rule 3), which lines changed and which the CEO's
sentence protects (rule 4), which answered sentences are kept (rule 7), the write that leaves a `ceo.py say` landed
meanwhile standing (rule 8), a merge's order found by its subject, and the book's rows that carry a line (rule 1)."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import book
import ceo_scribe

ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Stub",
       "GIT_AUTHOR_EMAIL": "stub@example.invalid", "GIT_COMMITTER_NAME": "Stub", "GIT_COMMITTER_EMAIL": "stub@example.invalid"}
A, B = "intents/alpha.md", "intents/beta.md"

class Repo(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.git("init", "-q", "-b", "main")
        self.base = self.commit({A: "# Alpha\n", B: "# Beta\n", "README.md": "a shop\n"}, "a shop", 1_000_000_000)

    def git(self, *args, when=None):
        env = {**ENV, **({"GIT_COMMITTER_DATE": f"{when} +0000", "GIT_AUTHOR_DATE": f"{when} +0000"} if when else {})}
        done = subprocess.run(["git", *args], cwd=self.repo, env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, files, message, when=None):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message, when=when)
        return self.git("rev-parse", "HEAD")

    def merge(self, slug, title, serves, when=None, number=7):
        """An order merged as the door merges one: a first-parent merge whose subject is `<title> (#<n>)`."""
        self.git("checkout", "-qb", f"order/{slug}")
        self.commit({f"orders/{slug}.md": f"# {title}\n\nServes: {serves}\n\n## Goal\nGoal of {slug}.\n\n## Done when\nx\n",
                     f"built-{slug}": "built\n"}, f"build {slug}", when)
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", f"{title} (#{number})", f"order/{slug}", when=when)
        return self.git("rev-parse", "HEAD")

def say(text, main, at=None, **more):
    return {"say": text, **more, "at": at or datetime.now(timezone.utc).isoformat(timespec="seconds"), "main": main}

class Due(Repo):
    """Rule 3: the cadence's times narrowed by the merges on main since the record's `read`."""
    def test_no_cadence_is_no_due_time(self):
        self.merge("001-a", "A", A)
        self.assertIsNone(ceo_scribe.due(self.repo, {}, None))

    def test_a_merge_since_read_is_due_at_the_later_of_the_cadence_and_the_oldest_such_merge(self):
        read = self.git("rev-parse", "HEAD")
        self.merge("001-a", "A", A, when=2_000_000_000)
        self.merge("002-b", "B", B, when=2_000_000_500)
        self.assertEqual(ceo_scribe.due(self.repo, {"read": read}, (1_500_000_000, 60)), (2_000_000_000, 60))
        self.assertEqual(ceo_scribe.due(self.repo, {"read": read}, (2_100_000_000, 60)), (2_100_000_000, 60))

    def test_with_no_read_or_one_that_is_no_ancestor_every_merge_counts(self):
        old = self.merge("001-a", "A", A, when=1_700_000_000)
        self.git("checkout", "-qb", "aside")
        stray = self.commit({"aside.md": "x\n"}, "aside")
        self.git("checkout", "-q", "main")
        self.merge("002-b", "B", B, when=1_800_000_000)
        for record in ({}, {"read": stray}, {"read": "not a commit"}, {"read": 7}):
            self.assertEqual(ceo_scribe.due(self.repo, record, (1, 60)), (1_700_000_000, 60), record)
        self.assertEqual(ceo_scribe.due(self.repo, {"read": old}, (1, 60)), (1_800_000_000, 60))

    def test_no_merge_since_read_is_due_only_after_one_or_two_failures(self):
        self.merge("001-a", "A", A)
        read = self.git("rev-parse", "HEAD")
        self.commit({"notes.md": "a plain commit is no merge\n"}, "notes")
        for failures, due in ((1, (5, 60)), (2, (5, 60)), (0, None), (3, None), (True, None), ("1", None)):
            self.assertEqual(ceo_scribe.due(self.repo, {"read": read, "failures": failures}, (5, 60)), due, failures)
        self.assertIsNone(ceo_scribe.due(self.repo, {"read": read}, (5, 60)))

class Lines(Repo):
    """Rule 4: a line changes at the first row of its table that holds; the CEO's fresh sentence protects it."""
    def lines(self, rows, at=None):
        main = self.git("rev-parse", "HEAD")
        shown, read = ceo_scribe.lines(self.repo, main, rows, [A, B], ceo_scribe.orders(self.repo, main), at or time.time())
        return shown

    def test_row_1_a_line_with_no_sentence_changed(self):
        shown = self.lines([])
        self.assertEqual({line: one["changed"] for line, one in shown.items()}, {"project": True, A: True, B: True})
        self.assertEqual(shown["project"], {"text": None, "by": None, "at": None, "changed": True, "protected": False})

    def test_row_2_a_sentence_on_a_main_that_is_no_ancestor_changed(self):
        self.git("checkout", "-qb", "aside")
        stray = self.commit({"aside.md": "x\n"}, "aside")
        self.git("checkout", "-q", "main")
        shown = self.lines([say("The project stands still.", stray, by="scribe"), say("Alpha stands.", stray, line=A, by="scribe")])
        self.assertTrue(shown["project"]["changed"] and shown[A]["changed"])

    def test_row_3_the_project_changed_by_any_merge_and_by_no_plain_commit(self):
        rows = [say("The project stands.", self.base, by="scribe")]
        self.commit({"notes.md": "x\n"}, "notes")
        self.assertFalse(self.lines(rows)["project"]["changed"])
        self.merge("001-a", "A piece", A)
        self.assertTrue(self.lines(rows)["project"]["changed"])

    def test_row_4_an_intent_changed_by_a_merged_order_serving_it(self):
        rows = [say("Alpha stands.", self.base, line=A, by="scribe"), say("Beta stands.", self.base, line=B, by="scribe")]
        self.merge("001-a", "Beta piece", f"{B} #b1 part")
        shown = self.lines(rows)
        self.assertEqual((shown[A]["changed"], shown[B]["changed"]), (False, True))
        for serves, hit in ((f"{A}", True), (f"{A}\t#a1", True), (f"{A}.bak #a1", False), (f"see {A}", False)):
            with self.subTest(serves=serves):
                self.setUp()
                rows = [say("Alpha stands.", self.base, line=A, by="scribe")]
                self.merge("001-a", "Alpha piece", serves)
                self.assertEqual(self.lines(rows)[A]["changed"], hit)

    def test_row_4_reads_an_order_by_its_subject_and_no_other(self):
        rows = [say("Alpha stands.", self.base, line=A, by="scribe")]
        self.merge("001-a", "Other title", f"{A} #a1 part")
        self.git("commit", "-q", "--amend", "-m", "A subject naming no order (#3)")
        self.assertFalse(self.lines(rows)[A]["changed"])

    def test_row_5_an_intent_changed_by_a_first_parent_commit_to_its_file(self):
        rows = [say("Alpha stands.", self.base, line=A, by="scribe"), say("Beta stands.", self.base, line=B, by="scribe")]
        self.commit({A: "# Alpha\n\nmore\n"}, "alpha grows")
        shown = self.lines(rows)
        self.assertEqual((shown[A]["changed"], shown[B]["changed"]), (True, False))

    def test_row_6_otherwise_unchanged(self):
        rows = [say("The project stands.", self.base), say("Alpha stands.", self.base, line=A, by="scribe")]
        self.commit({"notes.md": "x\n"}, "notes")
        shown = self.lines(rows)
        self.assertEqual((shown["project"]["changed"], shown[A]["changed"]), (False, False))

    def test_the_ceos_sentence_is_protected_under_an_hour_or_with_an_unreadable_time(self):
        self.merge("001-a", "A piece", A)
        ago = lambda seconds: (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="seconds")
        for at, by, protected in ((ago(60), {}, True), (ago(3500), {}, True), ("not a time", {}, True), (ago(-600), {}, True),
                                  (ago(3700), {}, False), (ago(60), {"by": "scribe"}, False)):
            with self.subTest(at=at, by=by):
                shown = self.lines([say("The project stands.", self.base, at=at, **by)])["project"]
                self.assertEqual((shown["protected"], shown["changed"], shown["by"]), (protected, True, by.get("by", "ceo")))

class Orders(Repo):
    """A merge's order: its subject less ` (#<n>)` is the title the first line of an order on main holds."""
    def test_a_merge_finds_its_order_title_and_goal_by_its_subject(self):
        self.merge("001-alpha", "Build alpha intake", f"{A} #a1 part", number=12)
        self.commit({"orders/000-twin.md": "# Build alpha intake\n\n## Goal\nThe twin listed first.\n",
                     "orders/nested/002-x.md": "# Build beta\n", "orders/003-plain.md": "No title line\n"}, "more orders")
        main = self.git("rev-parse", "HEAD")
        titled = ceo_scribe.orders(self.repo, main)
        self.assertEqual(ceo_scribe.ordered("Build alpha intake (#12)", titled)[0], "orders/000-twin.md")
        self.assertIsNone(ceo_scribe.ordered("Build beta (#2)", titled))
        self.assertIsNone(ceo_scribe.ordered("Build alpha intake (#x)", titled))
        self.assertEqual(ceo_scribe.goal("# T\n\n## Goal\n\n  The goal.\nMore.\n\n## Worker\nx\n"), "The goal.\nMore.")
        self.assertEqual(ceo_scribe.goal("# T\n\n## Goal\n" + "y" * 2000), "y" * 1200)
        self.assertEqual(ceo_scribe.goal("# T\n"), "")

    def test_the_evidence_holds_the_merges_since_read_with_their_orders(self):
        read = self.merge("001-alpha", "Build alpha intake", f"{A} #a1 part", number=1)
        second = self.merge("002-beta", "Build beta export", f"{B} #b1 part", number=2)
        main = self.git("rev-parse", "HEAD")
        status = {"main": main, "book": {"intents": [{"intent": A, "title": "Alpha", "state": "building", "steps": [
            {"key": "a1", "text": "First", "state": "building", "orders": []}]}], "needs": [
            {"id": 4, "kind": "taste", "what": "Pick a look", "intent": A, "at": "x"}]}}
        found, read_rows, ids = ceo_scribe.evidence(self.repo, status, {"read": read}, "a word", time.time())
        self.assertEqual(set(found), {"why", "merges", "events", "intents", "needs", "lines", "write"})
        self.assertEqual([one["id"] for one in found["merges"]], [f"merge:{second}"])
        self.assertEqual(found["merges"][0]["order"], {"id": "order:orders/002-beta.md", "path": "orders/002-beta.md",
                                                       "title": "Build beta export", "goal": "Goal of 002-beta."})
        self.assertEqual(found["intents"], [{"id": f"intent:{A}", "intent": A, "title": "Alpha", "state": "building", "merged": None,
                                             "planned": None, "steps": [{"key": "a1", "text": "First", "state": "building"}]}])
        self.assertEqual(found["needs"], [{"id": "need:4", "kind": "taste", "what": "Pick a look", "intent": A}])
        self.assertEqual(ids, {f"merge:{second}", "order:orders/002-beta.md", f"intent:{A}", "need:4"})
        self.assertEqual((found["write"], read_rows), (["project", A], {"project": None, A: None}))

class Kept(unittest.TestCase):
    """Rule 7: an answered entry is dropped at the first row of its table that holds."""
    WRITE, IDS = ["project", A], {"merge:abc", "intent:intents/alpha.md"}

    def kept(self, *entries):
        return ceo_scribe.kept(list(entries), self.WRITE, self.IDS)

    def test_a_good_entry_is_kept_stripped_with_its_records_once_each(self):
        self.assertEqual(self.kept({"line": A, "text": "  Alpha has landed on main.  ", "records": ["merge:abc", "merge:abc", "intent:intents/alpha.md"]}),
                         [{"line": A, "text": "Alpha has landed on main.", "records": ["merge:abc", "intent:intents/alpha.md"]}])

    def test_each_row_drops(self):
        good = {"line": "project", "text": "The project has its intake.", "records": ["merge:abc"]}
        cases = {
            "1 not a dict": "a sentence", "1 line not a string": {**good, "line": 7}, "1 text not a string": {**good, "text": None},
            "1 records not a list": {**good, "records": "merge:abc"},
            "2 a line not to write": {**good, "line": B}, "2 a line the book lacks": {**good, "line": "intents/zeta.md"},
            "3 short": {**good, "text": "  Too short "}, "3 long": {**good, "text": "a" * 301},
            "3 two lines": {**good, "text": "The project has\nits intake."}, "3 a line separator": {**good, "text": "The project has its intake."},
            "3 a dash": {**good, "text": "- The project has its intake."}, "3 a surrogate": {**good, "text": "The project \ud800 has its intake."},
            "4 a digit": {**good, "text": "The project has 2 intakes."}, "4 a unicode digit": {**good, "text": "The project has ² intakes."},
            "5 a percent sign": {**good, "text": "The project is half built, as % goes."},
            "5 the word percent": {**good, "text": "The project is fifty PERCENT built."},
            "6 no records": {**good, "records": []}, "6 a record not a string": {**good, "records": ["merge:abc", 7]},
            "6 an unknown record": {**good, "records": ["merge:abc", "order:orders/999-ghost.md"]},
        }
        for why, entry in cases.items():
            with self.subTest(why):
                self.assertEqual(self.kept(entry), [])
        self.assertEqual(len(self.kept({**good, "text": "a" * 300})), 1)
        self.assertEqual(len(self.kept({**good, "text": "Percentages aside, it stands."})), 1)

    def test_a_second_entry_for_a_line_kept_before_is_dropped_and_one_dropped_before_does_not_count(self):
        first, second = ({"line": "project", "text": text, "records": ["merge:abc"]} for text in ("Has 1 digit, dropped.", "The project has its intake."))
        third = {**second, "text": "A third sentence for the project."}
        self.assertEqual([one["text"] for one in self.kept(first, second, third)], ["The project has its intake."])

class Write(Repo):
    """Rule 8: one commit `The book: scribe`; a line whose newest sentence moved since the evidence read it is skipped."""
    def test_a_say_landed_meanwhile_stands_and_the_other_line_is_written(self):
        old = say("The CEO said this first.", self.base)
        self.commit({"book.jsonl": json.dumps(old) + "\n"}, "The book: say")
        read = self.git("rev-parse", "HEAD")
        rows = book.book_rows(self.repo, read)
        read_rows = {"project": ceo_scribe.newest(rows, "project"), A: ceo_scribe.newest(rows, A)}
        self.assertEqual(read_rows["project"], old)
        meanwhile = say("The CEO spoke again meanwhile.", read)
        self.commit({"book.jsonl": json.dumps(old) + "\n" + json.dumps(meanwhile) + "\n"}, "The book: say")
        entries = [{"line": "project", "text": "The scribe's project line.", "records": ["merge:abc"]},
                   {"line": A, "text": "The scribe's alpha line.", "records": ["merge:abc", f"intent:{A}"]}]
        self.assertEqual(ceo_scribe.write(self.repo, read, entries, read_rows, ()), 1)
        self.assertEqual(self.git("log", "-1", "--format=%s"), "The book: scribe")
        written = json.loads((self.repo / "book.jsonl").read_text().splitlines()[-1])
        self.assertEqual(list(written), ["say", "line", "by", "records", "at", "main"])
        self.assertEqual({k: written[k] for k in ("say", "line", "by", "records", "main")},
                         {"say": "The scribe's alpha line.", "line": A, "by": "scribe", "records": ["merge:abc", f"intent:{A}"], "main": read})
        self.assertEqual(ceo_scribe.newest(book.book_rows(self.repo, "HEAD"), "project")["say"], "The CEO spoke again meanwhile.")
        head = self.git("rev-parse", "HEAD")
        self.assertEqual(ceo_scribe.write(self.repo, read, entries[:1], read_rows, ()), 0)
        self.assertEqual(self.git("rev-parse", "HEAD"), head, "a write with nothing left recorded a commit")

class Rows(Repo):
    """Rule 1: a say row keeps its intent `line` and the scribe's `by`; a say with any other `line` is no row."""
    def test_a_say_row_keeps_its_line_and_the_scribes_by_alone(self):
        rows = [say("The CEO speaks plainly.", self.base), say("The scribe speaks.", self.base, line=A, by="scribe"),
                say("Another hand.", self.base, by="someone"), say("A bad line.", self.base, line="notes.md", by="scribe"),
                say("No line.", self.base, line=None), say("A number line.", self.base, line=7)]
        self.commit({"book.jsonl": "".join(json.dumps(row) + "\n" for row in rows)}, "The book")
        self.assertEqual([list(row) for row in book.book_rows(self.repo, "HEAD")],
                         [["say", "at", "main"], ["say", "line", "by", "at", "main"], ["say", "at", "main"]])

if __name__ == "__main__":
    unittest.main()
