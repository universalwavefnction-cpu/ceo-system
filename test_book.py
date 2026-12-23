"""The CEO's book in the status file: each step's state from its orders' declared word and merges, `say`, `need` and
`serves --declare` recorded on main, and the word moving no old key of the status file."""
import json
import os
import shutil
import subprocess
import unittest

import book
import ceo_base
import ceo_orders
from test_ceo import hand, order_text
from test_tick import TickCase

LIVE = ("# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - Built by its finishing order #a\n  - A part landed, its finish queued #b\n"
        "  - Its only order failed #c\n  - Only an order of before #d\n  - Nothing filed but a cut one #e\n  - ~~Given up~~ #f\n"
        "  - Finished by hand alone #g\n### Later\n- plans/later.md — later\n  - Not filed at all #h\n")
DONE = "# Done\n\n## Map\n### All\n- plans/done.md — done\n  - The one step #a\n"
MOVING = "# Moving\n\n## Map\n### All\n- plans/moving.md — moving\n  - A step in work #a\n  - A step after it #b\n"


def order(title, serves):
    return order_text("test -f built", title=title).replace("\n## Goal", f"\nServes: {serves}\n\n## Goal", 1)


class Book(TickCase):
    def file(self, files, message="filed"):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def result(self, slug, **said):
        (self.run_dir(slug)).mkdir(parents=True, exist_ok=True)
        (self.run_dir(slug) / "result.json").write_text(json.dumps(said))

    def book(self):
        done = self.ceo("board", "--name", "repo", "--host", "vps")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def said(self, *args, code=0):
        done = self.ceo(*args)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stderr

    def test_each_step_takes_its_state_from_its_orders_declared_word_and_merges(self):
        self.file({"intents/live.md": LIVE, "intents/done.md": DONE, "intents/moving.md": MOVING,
                   "plans/live.md": "# Live\n- orders/001-a.md\n", "plans/done.md": "# Done\n- orders/010-done.md\n",
                   "plans/moving.md": "# Moving\n- orders/020-moving.md\n",
                   "orders/001-a.md": order("A", "intents/live.md #a finishes"),
                   "orders/002-b-part.md": order("B part", "intents/live.md #b part"),
                   "orders/003-b-finish.md": order("B finish", "intents/live.md #b finishes"),
                   "orders/004-c.md": order("C", "intents/live.md #c finishes"),
                   "orders/005-d.md": order("D", "intents/live.md #d"),
                   "orders/006-e.md": order("E", "intents/live.md #e finishes"), "orders/006-e.cut": "Spent.\n",
                   "orders/007-f.md": order("F", "intents/live.md #f part"),
                   "orders/008-g.md": order("G", "intents/live.md #g finishes"),
                   "orders/010-done.md": order("Done", "intents/done.md #a finishes"),
                   "orders/020-moving.md": order("Moving", "intents/moving.md #a part")})
        base = self.git("rev-parse", "HEAD")
        for slug in ("001-a", "002-b-part", "005-d", "010-done"):
            self.result(slug, state="done", merged=base)
        self.result("004-c", state="failed")
        (self.repo / ".ceo" / "landed-by-hand").mkdir(parents=True)
        (self.repo / ".ceo" / "landed-by-hand" / "008-g").write_text("")
        status = self.book()
        self.assertEqual(list(status)[-1], "book", "the book is not the last key")
        book = status["book"]
        self.assertEqual([i["intent"] for i in book["intents"]], ["intents/live.md", "intents/moving.md", "intents/done.md"],
                         "not in work first (by path), then next in line, then built")
        live = book["intents"][0]
        self.assertEqual({s["key"]: s["state"] for s in live["steps"]},
                         {"#a": "built", "#b": "building", "#c": "stuck", "#d": "stuck", "#e": "not started", "#f": "dropped",
                          "#g": "stuck", "#h": "not started"}, "a step's state is not the rule's")
        self.assertEqual([s["key"] for s in live["steps"]], ["#a", "#b", "#c", "#d", "#e", "#f", "#g", "#h"], "not in Map order")
        self.assertEqual((live["percent"], live["built"], live["total"], live["state"]), (14, 1, 7, "building"))
        self.assertEqual(next(s for s in live["steps"] if s["key"] == "#f")["text"], "Given up")
        a = next(s for s in live["steps"] if s["key"] == "#a")["orders"]
        self.assertEqual(a, [dict(number="001", title="A", state="landed", ends="finishes", commit=base,
                                  merged_at=a[0]["merged_at"])], "a built step's order is not as the app prints it")
        self.assertEqual(list(a[0]), ["number", "title", "state", "ends", "commit", "merged_at"])
        self.assertEqual([(o["number"], o["ends"]) for o in next(s for s in live["steps"] if s["key"] == "#d")["orders"]], [("005", "part")],
                         "an order with no word is not a part")
        self.assertEqual([(i["state"], i["percent"]) for i in book["intents"][1:]], [("building", 0), ("built", 100)])
        self.assertEqual((book["percent"], book["built"], book["total"]), (20, 2, 10), "the project's arithmetic is wrong")
        self.assertEqual((book["says"], book["needs"]), (None, []))
        self.assertEqual(book["fixes"], {"built": 0, "building": 0, "stuck": 0})

    def test_say_and_need_are_recorded_on_main_and_refused_when_malformed(self):
        self.file({"intents/live.md": LIVE})
        base = self.git("rev-parse", "HEAD")
        for args, why in ((("need", "coffee", "a cup"), "a need is taste, blocker or try, never `coffee`"),
                          (("need", "say", "words"), "a need is taste, blocker or try, never `say`"),
                          (("say", "two\nlines"), "the words must be one line of 1 to 300 characters"),
                          (("say", "x" * 301), "the words must be one line of 1 to 300 characters"),
                          (("need", "try", " "), "the words must be one line of 1 to 300 characters"),
                          (("need", "done", "1"), "`1` is no open need")):
            self.assertIn(why, self.said(*args, code=2), f"{args} was not refused with its rule")
        self.assertEqual(self.git("rev-parse", "main"), base, "a refusal wrote something")
        self.said("say", "The book is filed; its door is next.")
        said_at = self.git("rev-parse", "main~1")
        self.said(*hand(self, "Try the card on the Mac"))
        self.said("need", "blocker", "Sign the server in")
        self.said("need", "taste", "Pick the shop's layout")
        self.said("need", "done", "2")
        self.assertIn("`2` is no open need", self.said("need", "done", "2", code=2))
        self.assertEqual(self.git("rev-list", "--count", f"{base}..main"), "5", "each record is not one commit on main")
        self.assertEqual(self.git("status", "--porcelain"), "")
        book = self.book()["book"]
        self.assertEqual({k: book["says"][k] for k in ("text", "main")}, {"text": "The book is filed; its door is next.", "main": said_at})
        self.assertEqual([(n["id"], n["kind"], n["what"]) for n in book["needs"]], [(1, "try", "Try the card on the Mac"),
                                                                                  (3, "taste", "Pick the shop's layout")])

    def test_declare_gives_an_order_its_word_once_at_its_root(self):
        round2 = ("# A: round 2, its review's findings fixed\n\nORDER: 001\nROUND: 2\nREPLACES: orders/001-a.md\n\n"
                  + order_text("test -f built", title="")[1:])
        self.file({"intents/live.md": LIVE, "orders/001-a.md": order("A", "intents/live.md #a"), "orders/001-round-2.md": round2,
                   "orders/002-top.md": order("Top", "on top"), "orders/003-b.md": order("B", "intents/live.md #b part")})
        base = self.git("rev-parse", "HEAD")
        for pair, why in (("orders/001-a.md=done", "--declare `orders/001-a.md=done` is not <order>=finishes or <order>=part"),
                          ("orders/002-top.md=part", "`orders/002-top.md` serves no intent line"),
                          ("orders/003-b.md=finishes", "`orders/003-b.md` already says `part`")):
            done = self.ceo("serves", "--declare", pair)
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            self.assertIn(why, done.stderr)
        self.assertEqual(self.git("rev-parse", "main"), base, "a refused declaration wrote something")
        done = self.ceo("serves", "--declare", "orders/001-round-2.md=finishes")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "orders/001-a.md\n", "the path changed is not printed")
        self.assertEqual(self.git("rev-list", "--count", f"{base}..main"), "1")
        self.assertEqual(self.git("diff", "--name-only", base, "main"), "orders/001-a.md", "not the root alone was declared")
        self.assertIn("\nServes: intents/live.md #a finishes\n", (self.repo / "orders/001-a.md").read_text())
        answers = json.loads(self.ceo("serves").stdout)["orders"]
        self.assertEqual(answers["orders/001-round-2.md"], {"serves": "line", "intent": "intents/live.md", "line": "#a", "ends": "finishes"})
        self.assertEqual(answers["orders/003-b.md"]["ends"], "part")

    def test_the_word_moves_no_old_key(self):
        def counts():
            board = self.book()
            return {k: board[k] for k in ("wave", "maps", "on_top", "number", "bugs") if k in board}
        said = {"orders/001-a.md": "intents/live.md #a finishes", "orders/002-b.md": "intents/live.md #b part",
                "orders/003-c.md": "intents/live.md #c finishes"}
        self.file({"intents/live.md": LIVE, "plans/live.md": "# Live\n- orders/001-a.md\n- orders/002-b.md\n",
                   **{p: order(p[11:12].upper(), s) for p, s in said.items()}})
        self.result("001-a", state="done", merged=self.git("rev-parse", "HEAD"))
        worded = counts()
        self.file({p: order(p[11:12].upper(), s.rsplit(" ", 1)[0]) for p, s in said.items()}, "the words taken off")
        self.assertEqual(counts(), worded, "an order's word moved an old key of the status file")

    def test_a_declaration_of_many_writes_all_or_nothing_and_a_root_once(self):
        crlf = order("C", "intents/live.md #c").replace("Serves: intents/live.md #c\n", "Serves: intents/live.md #c \r\n")
        self.file({"intents/live.md": LIVE, "orders/001-a.md": order("A", "intents/live.md #a"), "orders/003-c.md": crlf,
                   "orders/004-bug-9-fix.md": order("Bug", "intents/live.md #d")})
        base = self.git("rev-parse", "HEAD")
        for pairs, why in ((("orders/001-a.md=part", "orders/001-a.md=finishes"), "`orders/001-a.md` already says `part`"),
                           (("orders/001-a.md=part", "orders/004-bug-9-fix.md=part"), "`orders/004-bug-9-fix.md` serves no intent line"),
                           (("orders/009-none.md=part",), "--declare `orders/009-none.md=part` is not")):
            self.assertIn(why, self.said("serves", *(a for p in pairs for a in ("--declare", p)), code=2))
        self.assertEqual(self.git("rev-parse", "main"), base, "a refused declaration wrote something")
        self.said("serves", "--declare", "orders/001-a.md=part", "--declare", "orders/003-c.md=finishes")
        self.assertEqual(self.git("rev-list", "--count", f"{base}..main"), "1", "not one commit for every declaration")
        self.assertEqual((self.repo / "orders/003-c.md").read_bytes(), crlf.replace("#c \r\n", "#c finishes \r\n").encode(),
                         "more than the word changed on the root's line")

    def test_a_malformed_row_of_the_book_is_skipped(self):
        self.file({"intents/live.md": LIVE})
        self.said("say", "The first sentence")
        self.said("need", "taste", "Answer the shop")
        main, rows = self.git("rev-parse", "main"), (self.repo / "book.jsonl").read_text()
        junk = ['{"say": "Spoken by no main", "at": "x", "main": "abc"}', "[1, 2]", "not json",
                json.dumps({"say": "Capitals", "at": "x", "main": main.upper()}), json.dumps({"need": "coffee", "id": 9, "what": "x", "at": "x", "main": main}),
                json.dumps({"done": True, "at": "x", "main": main}), json.dumps({"say": "Last words", "at": "x", "main": main})]
        self.file({"book.jsonl": rows + "\n".join(junk) + "\n"}, "rows by hand")
        book = self.book()["book"]
        self.assertEqual(book["says"]["text"], "Last words", "a line was split inside its words or a good row was skipped")
        self.assertEqual([(n["id"], n["kind"]) for n in book["needs"]], [(1, "taste")])
        self.said(*hand(self, "Try"))
        self.assertEqual([(n["id"], n["kind"]) for n in self.book()["book"]["needs"]], [(1, "taste"), (2, "try")], "a bad row gave an id")

    def test_hand_landed_marker_naming_a_commit_on_main_counts_as_built(self):
        intent = "# Done\n\n## Map\n### All\n- plans/done.md — done\n  - The one step #a\n"
        self.file({"intents/done.md": intent, "plans/done.md": "# Done\n- orders/010-done.md\n",
                   "orders/010-done.md": order("Done", "intents/done.md #a finishes")})
        base = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "order/010-done")
        self.file({"built": "ok\n"}, "worker branch commit")
        off_main = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        self.git("merge", "--squash", "order/010-done")
        self.git("commit", "-qm", "squash by hand")
        squash = self.git("rev-parse", "HEAD")
        self.file({"earlier": "ok\n"}, "second commit on main")
        later = self.git("rev-parse", "HEAD")
        marker = self.repo / ".ceo" / "landed-by-hand" / "010-done"
        marker.parent.mkdir(parents=True)
        outside = self.tmp / "sha.txt"
        outside.write_text(squash + "\n")

        def step_and_how():
            status = self.book()
            row = status["maps"][0]["stages"][0]["orders"][0]
            step = status["book"]["intents"][0]["steps"][0]
            return step["state"], row["state"], row.get("how"), step["orders"][0]["commit"], step["orders"][0]["merged_at"] is not None

        def reset():
            if marker.is_dir() and not marker.is_symlink():
                shutil.rmtree(marker)
            elif os.path.lexists(marker):
                marker.unlink()

        long_utf8 = f"{squash}\n" + "a" * 215 + "Готово. " + "The reviewed work is on main. " * 12 + "\n"
        for text in (squash, squash + "\n", squash[:8].upper() + "\r\n", f"  {squash[:7]} \n",
                     f"{squash} Landed by hand after review.\n", f"{squash[:8]}: landed by hand.\n",
                     f"{squash[:8]}, landed by hand.\n", f"{squash[:8]}. Landed by hand.\n",
                     f"{squash[:8]}\nLanded by hand after review.\n", f"{squash}\n{later}\n", long_utf8):
            marker.write_text(text, encoding="utf-8")
            self.assertEqual(step_and_how(), ("built", "landed", "merged", squash, True), repr(text[:48]))

        # Reachable on origin/main alone while local main sits behind.
        self.git("update-ref", "refs/remotes/origin/main", later)
        self.git("update-ref", "refs/heads/main", base)
        marker.write_text(squash[:8] + "\n")
        self.assertEqual(step_and_how(), ("built", "landed", "merged", squash, True))
        # A plain callable read without .hand (including a patched read_json) still reads the marker.
        plain = ceo_orders.order_snapshot(self.repo, read=lambda path, *none: ceo_orders.read_json(path, *none))["orders/010-done.md"]
        self.assertEqual((plain["complete"], plain["hand"], plain["merged"]), (True, squash[:8], squash[:8]))
        self.git("update-ref", "refs/heads/main", later)

        # A stale off-main result.json merge yields to a verified hand marker; an on-main one wins.
        self.result("010-done", state="done", merged=off_main)
        self.assertEqual(step_and_how(), ("built", "landed", "merged", squash, True))
        self.result("010-done", state="done", merged=later)
        self.assertEqual(step_and_how(), ("built", "landed", "merged", later, True))
        (self.run_dir("010-done") / "result.json").unlink()

        # Declaring a second finishing order is refused once the hand marker names a commit; open, it holds the step meanwhile.
        self.file({"orders/011-extra.md": order("Extra", "intents/done.md #a")}, "a second order of the step")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.assertEqual(step_and_how(), ("stuck", "landed", "merged", squash, True), "a step was ticked while an order of it is open")
        self.assertIn("`orders/010-done.md` built already", self.said("serves", "--declare", "orders/011-extra.md=finishes", code=2))

        for bad in ("", "   \n", off_main + "\n", f"{off_main} landed as {squash}\n", f"{off_main}\n{squash}\n",
                    f"squash {squash}\n", "HEAD\n", f"{squash}z landed\n", f"{squash[:8]}-fix landed\n",
                    f"{squash}..{later}\n", f"{squash}:built\n", f"{squash}^1 landed\n", f"{squash[:3]} landed\n",
                    f"{squash}{'a' * 25} landed\n", " " * 253 + squash, " " * 252 + squash + " landed\n"):
            marker.write_text(bad, encoding="utf-8")
            self.assertEqual(step_and_how(), ("stuck", "landed", "by hand", None, False), repr(bad[:32]))
        for raw in (b"\x00" + squash.encode() + b"\n", squash.encode() + b"\x00landed\n"):
            marker.write_bytes(raw)
            self.assertEqual(step_and_how(), ("stuck", "landed", "by hand", None, False), repr(raw[:20]))
        for raw, want in ((b" " * 252 + b"dead", "dead"), (b" " * 252 + b"dead\n", "dead"),
                          (b" " * 251 + b"dead: ", "dead"), (b"a" * 64 + b" landed\n", "a" * 64),
                          (b" " * 253 + b"dead", None), (b" " * 252 + b"deadbeef", None),
                          (b" " * 252 + b"dead:built", None), (b"a" * 65 + b" landed\n", None)):
            marker.write_bytes(raw)
            self.assertEqual(ceo_base.read_hand(marker), (True, want), repr(raw[-20:]))
        for kind, make in (("dir", marker.mkdir), ("symlink", lambda: marker.symlink_to(outside)), ("fifo", lambda: os.mkfifo(marker))):
            reset()
            make()
            self.assertEqual(step_and_how(), ("stuck", "landed", "by hand", None, False), kind)
        reset()
        marker.symlink_to(self.tmp / "missing")
        self.assertEqual(self.book()["book"]["intents"][0]["steps"][0]["state"], "building")

    def test_blank_say_rows_are_no_sentence_to_the_status_file_and_the_roll_call(self):
        from datetime import datetime, timezone
        from tools import rollcall
        self.file({"intents/done.md": DONE})
        def keep(*says):  # rows written by hand, blank as str.strip reads them: the roll call's own reading
            at, main = datetime.now(timezone.utc).isoformat(), self.git("rev-parse", "HEAD")
            with (self.repo / "book.jsonl").open("a") as book:
                book.write("".join(json.dumps(dict(say=say, at=at, main=main)) + "\n" for say in says))
            self.file({}, "book rows written by hand")
        def roll():  # the status file's book, and the roll call's lacks read from that very status file
            (board := self.tmp / "board").mkdir(exist_ok=True)
            (board / "repo.json").write_text(json.dumps(status := self.book()))
            fd = os.open(board, os.O_RDONLY)
            try:
                return status["book"], rollcall.check_one({"name": "repo"}, fd, datetime.now(timezone.utc))
            finally:
                os.close(fd)
        keep("", "\t\u3000 \n")
        book, lacks = roll()
        self.assertIsNone(book["says"], "a blank row stands as the sentence in the status file")
        self.assertIn(rollcall.NO_SENTENCE, book["missing"], "the status file's lacks do not name the sentence")
        self.assertIn(rollcall.NO_SENTENCE, lacks)
        self.said("say", "The one step waits for its order.")
        keep(" ")  # a blank row after a sentence hides it from none of the three
        book, lacks = roll()
        self.assertEqual(book["says"]["text"], "The one step waits for its order.", "a blank row replaced the standing sentence")
        self.assertNotIn(rollcall.NO_SENTENCE, book["missing"] + lacks)

    def test_say_and_need_refuse_an_unreadable_book_and_preserve_existing_bytes(self):
        self.file({"intents/live.md": LIVE})
        self.said(*hand(self, "Check the signed build on the phone"))
        self.said("say", "The first build is ready for inspection.")
        before = self.git("rev-parse", "main")
        old = subprocess.check_output(["git", "show", "main:book.jsonl"], cwd=self.repo, env=self.env)
        oid = self.git("rev-parse", "main:book.jsonl")
        blob_path = self.repo / ".git" / "objects" / oid[:2] / oid[2:]
        saved = blob_path.read_bytes()
        for fault in ("missing", "corrupt"):
            with self.subTest(fault=fault):
                try:
                    if fault == "missing":
                        blob_path.unlink()
                    else:
                        blob_path.chmod(0o644)
                        blob_path.write_bytes(b"not a valid zlib git object")
                    for args in (("say", "The next build is ready for inspection."),
                                 hand(self, "Check the second build"),
                                 ("need", "done", "1")):
                        self.assertIn("book.jsonl cannot be read", self.said(*args, code=2))
                    self.assertEqual(self.git("rev-parse", "main"), before)
                finally:
                    if blob_path.exists():
                        blob_path.chmod(0o644)
                    blob_path.write_bytes(saved)
                self.assertEqual(subprocess.check_output(["git", "show", "main:book.jsonl"], cwd=self.repo, env=self.env), old)
        # After restoration, appending succeeds and keeps all prior entries.
        self.said("say", "The next build is ready for inspection.")
        after = subprocess.check_output(["git", "show", "main:book.jsonl"], cwd=self.repo, env=self.env)
        self.assertTrue(after.startswith(old))
        self.assertEqual(len(after.splitlines()), 3)

        # Non-regular book.jsonl entries (symlink, directory) are also refused without overwriting.
        for kind in ("symlink", "tree"):
            with self.subTest(kind=kind):
                self.git("rm", "-qf", "book.jsonl")
                if kind == "symlink":
                    os.symlink("other.jsonl", self.repo / "book.jsonl")
                else:
                    (self.repo / "book.jsonl").mkdir()
                    (self.repo / "book.jsonl" / "nested").write_text("x\n")
                self.git("add", "book.jsonl")
                self.git("commit", "-qm", f"{kind} book")
                tip = self.git("rev-parse", "main")
                for args in (("say", "A sentence should not overwrite a non-blob."), hand(self, "Try")):
                    self.assertIn("book.jsonl cannot be read", self.said(*args, code=2))
                self.assertEqual(self.git("rev-parse", "main"), tip)
                if kind == "tree":
                    shutil.rmtree(self.repo / "book.jsonl")

        # Existing bytes (CRLF, bare CR, invalid UTF-8, no trailing LF) stay untouched when appending.
        self.git("rm", "-qrf", "book.jsonl")
        self.git("commit", "-qm", "drop book")
        tip = self.git("rev-parse", "main")
        need_row = json.dumps({"need": "try", "id": 1, "what": "Check CRLF", "at": "2026-12-01T10:00:00+00:00", "main": tip}).encode()
        raw_book = need_row + b"\r\n" + b'{"say":"bare-cr"}\r' + b'{"raw":"\xff"}\r\n' + json.dumps(
            {"say": "No trailing LF.", "at": "2026-12-01T10:01:00+00:00", "main": tip}).encode()
        (self.repo / "book.jsonl").write_bytes(raw_book)
        self.git("add", "book.jsonl")
        self.git("commit", "-qm", "raw bytes book")
        self.said("say", "The third build is ready for inspection.")
        self.said(*hand(self, "Check the third build"))
        self.said("need", "done", "1")
        final = subprocess.check_output(["git", "show", "main:book.jsonl"], cwd=self.repo, env=self.env)
        self.assertTrue(final.startswith(raw_book + b"\n"))
        added = [json.loads(line) for line in final[len(raw_book) + 1:].decode("utf-8").splitlines()]
        self.assertEqual([(r.get("say"), r.get("id"), r.get("done")) for r in added],
                         [("The third build is ready for inspection.", None, None), (None, 2, None), (None, None, 1)])


class IntentState(unittest.TestCase):
    def test_building_step_beats_stuck_step_while_unmoving_stuck_intent_stays_stuck(self):
        def tally_of(*rows):
            pieces = [dict(key=k, line=line) for k, line, _ in rows]
            orders = [dict(number=n, title=f"Order {n}", piece=k, **row) for k, _, group in rows for n, row in group]
            ends = {n: "finishes" for _, _, group in rows for n, _ in group}
            intent = dict(intent="intents/x.md", title="X", open=True, stages=[dict(pieces=pieces, orders=orders)])
            return book.tally(intent, ends)

        held = ("254", dict(state="held"))
        for active in ("building", "in review", "queued"):
            for pair in ((("#a", "Stuck", [held]), ("#b", "Moving", [("260", dict(state=active))])),
                         (("#a", "Moving", [("260", dict(state=active))]), ("#b", "Stuck", [held]))):
                got = tally_of(*pair)
                self.assertEqual(got["state"], "building", (active, pair))
                by_text = {s["text"]: (s["state"], s.get("why"), s.get("mover")) for s in got["steps"]}
                self.assertEqual(by_text, {"Stuck": ("stuck", "stopped", "ceo"), "Moving": ("building", None, None)})

        self.assertEqual(tally_of(("#a", "Stuck", [held]))["state"], "stuck")
        self.assertEqual(tally_of(
            ("#a", "Built", [("001", dict(state="landed", how="merged", commit="a" * 40))]),
            ("#b", "Stuck", [held]),
            ("#c", "Waiting", []),
            ("#d", "~~Dropped~~", []),
        )["state"], "stuck")
        self.assertEqual(tally_of(
            ("#a", "Built", [("001", dict(state="landed", how="merged", commit="a" * 40))]),
            ("#b", "Waiting", []),
        )["state"], "next in line")
        self.assertEqual(tally_of(
            ("#a", "Built", [("001", dict(state="landed", how="merged", commit="a" * 40))]),
            ("#b", "~~Dropped~~", []),
        )["state"], "built")


if __name__ == "__main__":
    unittest.main()
