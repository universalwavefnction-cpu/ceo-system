"""`ceo.py pin`: the rows, the fold and the forms (pure), then the book's commits on a scratch main: a pin kept word for word,
settled by the CEO alone, and marked fixed once by the tick's pass when its order's line of work merges."""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock
sys.dont_write_bytecode = True
import book_pin, ceo_tell
from ceo_base import Refused, read_json
from ceo_tick import sweep

MAIN = "a" * 40


def row(**kw):
    return json.dumps({"pin": True, "at": "2026-12-19T10:00:00+00:00", "main": MAIN, **kw}, ensure_ascii=False)


class Pure(unittest.TestCase):
    def test_a_place_and_words_are_checked_and_kept_as_given(self):
        self.assertEqual(book_pin.checked("front#card", "  odd — ünïcode!  "), ("front#card", "  odd — ünïcode!  "))
        for where, words in (("", "x"), ("   ", "x"), ("a\nb", "x"), ("a b", "x"), ("p" * 301, "x"), ("p", ""),
                             ("p", " \n "), ("p", "w" * 2001), ("p", "bad \udc80")):
            with self.assertRaises(Refused, msg=(where, words)):
                book_pin.checked(where, words)
        self.assertEqual(book_pin.checked("p" * 300, "w" * 2000)[0], "p" * 300)

    def test_a_pin_is_settled_by_an_order_or_by_nothing_with_why(self):
        for did, order in (("order 1", 1), ("order 12: fix the card", 12), ("orders/004-fix-nav.md", 4),
                           ("orders/004-fix-nav.md: the nav", 4), ("nothing: he says it works", None),
                           ("nothing: it works.\nChecked wide and narrow.", None), ("nothing:\n  seen in both themes", None),
                           ("order 3: the card\nand its button", 3)):
            self.assertEqual(book_pin.did_of(did), (did, order))
        for did in ("looked at it", "ask the owner", "order", "order x", "order 1 fix", "nothing", "nothing:  ",
                    "nothing: \n \n", "order 1\nmore", "\nnothing: why", "nothing\n: why", "order ١", "orders/4.md", "order 1234567890"):
            with self.assertRaises(Refused, msg=did):
                book_pin.did_of(did)

    def test_the_fold_keeps_each_pins_latest_state_in_order(self):
        text = "\n".join([
            row(id=1, where="w", words="one", state="open"), '{"say": "a sentence"}', "not json",
            row(id=1, state="fixed", merge="b" * 40, minutes=3),  # not taken yet: ignored
            row(id=1, state="taken", did="order 2", order=2, at="later"),
            row(id=1, state="taken", did="nothing: twice"),  # no longer open: ignored
            row(id=2, where="v", words="two", state="open"), row(id=2, where="v", words="again", state="open"),
            row(id=1, state="fixed", merge="b" * 40, minutes=3), row(id=3, state="taken", did="order 1", order=1),
            json.dumps({"pin": True, "id": 4, "where": "x", "words": "y", "state": "open", "at": "t", "main": "nope"})])
        pins = book_pin.fold(book_pin.rows_of(text))
        self.assertEqual(list(pins), [1, 2])
        self.assertEqual(pins[1], {"id": 1, "where": "w", "words": "one", "at": "2026-12-19T10:00:00+00:00", "state": "fixed",
                                   "did": "order 2", "order": 2, "merge": "b" * 40, "minutes": 3})
        self.assertEqual(list(pins[1]), list(book_pin.SHOWN))
        self.assertEqual(pins[2]["words"], "two")

    def test_a_legacy_rounds_title_carries_on_its_firsts_title_only(self):
        for first, later in (("Fix the card", "Fix the card, round 2"), ("The desk: one page", "The desk, round 2: findings"),
                             ("Talk and GO", "Talk and GO: round 3")):
            self.assertTrue(book_pin.carries_on(first, later), (first, later))
        for first, later in (("Remove the banner", "Fix the card, round 2"), ("Fix the cards", "Fix the card, round 2"),
                             ("Fix the card", "Fix the card again"), ("Fix the card", "Fix the card, round 2x")):
            self.assertFalse(book_pin.carries_on(first, later), (first, later))

    def test_minutes_are_whole_and_never_below_zero(self):
        at = "2026-12-19T10:00:30+00:00"
        start = 1797674430  # that time, in seconds since the epoch
        self.assertEqual(book_pin.minutes(at, start + 15 * 60 + 59), 15)
        self.assertEqual(book_pin.minutes(at, start - 600), 0)
        self.assertEqual(book_pin.minutes("never", start), 0)

    def test_the_line_names_the_place_the_words_and_both_ways_to_settle(self):
        line = book_pin.line_of(7, "front#card", "  it is off  ")
        self.assertTrue(line.startswith("pin 7 at front#card:   it is off  \n"))
        self.assertIn('ceo.py pin --take 7 "order <n>[: note]"', line)
        self.assertIn('ceo.py pin --take 7 "nothing: <why>"', line)


class Book(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.tmp)])
        self.repo, origin = self.tmp / "shop", self.tmp / "origin.git"
        self.repo.mkdir()
        env = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "o", "GIT_AUTHOR_EMAIL": "o@localhost",
               "GIT_COMMITTER_NAME": "o", "GIT_COMMITTER_EMAIL": "o@localhost"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.git("init", "-q", "--bare", "-b", "main", str(origin))
        self.git("init", "-q", "-b", "main")
        (self.repo / ".gitignore").write_text(".ceo/\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "start")
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "-u", "origin", "main")

    def git(self, *args, at=None):
        extra = {"GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at} if at else {}
        done = subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True, env={**os.environ, **extra})
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def head(self):
        self.git("fetch", "-q", "origin")
        return self.git("rev-parse", "origin/main")

    def pins(self):
        return {p["id"]: p for p in book_pin.pins(self.repo, self.head())}

    def test_a_pin_is_kept_taken_and_fixed_once(self):
        self.assertEqual(book_pin.pin(self.repo, "front#card", "  as said — ✓ "), 1)
        self.assertEqual(book_pin.pin(self.repo, "page#nav", "the nav"), 2)
        self.assertEqual(self.pins()[1]["words"], "  as said — ✓ ")
        self.assertEqual(book_pin.take(self.repo, 1, "orders/003-fix-card.md: the card"), 1)
        self.assertEqual(book_pin.take(self.repo, 2, "nothing: it works"), 2)
        before = self.head()
        for number, did in ((1, "order 3"), (9, "order 3"), (2, "looked")):
            with self.assertRaises(Refused):
                book_pin.take(self.repo, number, did)
        self.assertEqual(self.head(), before)
        self.assertEqual(self.pins()[1]["order"], 3)
        book_pin.settle(self.repo, "refs/remotes/origin/main")  # not merged yet: nothing is written
        self.assertEqual(self.head(), before)
        self.git("merge", "-q", "--ff-only", "origin/main")
        orders = self.repo / "orders"
        orders.mkdir()
        (orders / "003-fix-card.md").write_text("# Fix card\n\n## Goal\nFix.\n")
        (orders / "003-fix-card.cut").write_text("Revised.\n")
        (orders / "006-fix-card-again.md").write_text("# Again\n\nRevises: orders/003-fix-card.md\n\n## Goal\nFix.\n")
        self.git("add", "orders")
        self.git("commit", "-qm", "file")
        at = book_pin.utc(self.pins()[1]["at"]).timestamp() + 7 * 60 + 5
        self.git("commit", "-q", "--allow-empty", "-m", "Merge 006", at=f"@{int(at)} +0000")
        merge = self.git("rev-parse", "HEAD")
        runs = self.repo / ".ceo" / "runs" / "006-fix-card-again"
        runs.mkdir(parents=True)
        (runs / "result.json").write_text(json.dumps({"state": "done", "merged": merge[:12]}))
        self.git("push", "-q", "origin", "main")
        book_pin.settle(self.repo, "refs/remotes/origin/main")
        now = self.pins()
        self.assertEqual((now[1]["state"], now[1]["merge"], now[1]["minutes"]), ("fixed", merge, 7))
        self.assertEqual(now[2]["state"], "taken")
        settled = self.head()
        book_pin.settle(self.repo, "refs/remotes/origin/main")
        self.assertEqual(self.head(), settled)

    def test_a_pin_taken_by_its_path_waits_on_that_order_not_its_namesake(self):
        orders = self.repo / "orders"
        orders.mkdir()
        for name in ("007-alpha", "007-beta"):
            (orders / f"{name}.md").write_text(f"# {name}\n\n## Goal\nFix.\n")
        self.git("add", "orders")
        self.git("commit", "-qm", "file both")
        self.git("push", "-q", "origin", "main")
        for where in ("page#alpha", "page#beta", "page#either"):
            book_pin.pin(self.repo, where, "fix it")
        for number, did in ((1, "orders/007-alpha.md: alpha"), (2, "orders/007-beta.md"), (3, "order 7")):
            book_pin.take(self.repo, number, did)
        self.git("merge", "-q", "--ff-only", "origin/main")
        merged = {}
        def land(slug, text=None):
            if text:
                (orders / f"{slug}.md").write_text(text)
                self.git("add", "orders")
                self.git("commit", "-qm", f"file {slug}")
            self.git("commit", "-q", "--allow-empty", "-m", f"Merge {slug}")
            merged[slug] = self.git("rev-parse", "HEAD")
            (self.repo / ".ceo" / "runs" / slug).mkdir(parents=True)
            (self.repo / ".ceo" / "runs" / slug / "result.json").write_text(json.dumps({"state": "done", "merged": merged[slug]}))
            self.git("push", "-q", "origin", "main")
            book_pin.settle(self.repo, "refs/remotes/origin/main")
            self.git("merge", "-q", "--ff-only", "origin/main")
            return self.pins()
        now = land("007-alpha")
        self.assertEqual([now[n]["state"] for n in (1, 2, 3)], ["fixed", "taken", "fixed"])
        self.assertEqual(now[1]["merge"], merged["007-alpha"])
        now = land("007-round-2", "# Beta again\n\nORDER: 7\nROUND: 2\nREPLACES: orders/007-beta.md\n\n## Goal\nFix.\n")
        self.assertEqual((now[2]["state"], now[2]["merge"]), ("fixed", merged["007-round-2"]))
        self.assertEqual(now[1]["merge"], merged["007-alpha"])

    def test_a_legacy_round_and_its_own_later_round_settle_the_first_that_ran_not_its_namesake(self):
        orders = self.repo / "orders"
        orders.mkdir()
        def file(name, header=""):
            (orders / f"{name}.md").write_text(f"# {name}\n\n{header}## Goal\nFix.\n")
            self.git("add", "orders")
            self.git("commit", "-qm", f"file {name}")
        def ran(slug, **facts):
            (self.repo / ".ceo" / "runs" / slug).mkdir(parents=True)
            (self.repo / ".ceo" / "runs" / slug / "result.json").write_text(json.dumps({"order": f"orders/{slug}.md", **facts}))
        file("006-alpha")
        ran("006-alpha", state="failed")
        file("006-round-2", "ORDER: 6\nROUND: 2\n\n")  # legacy: no REPLACES
        ran("006-round-2", state="failed")
        file("006-beta")
        file("006-round-3", "ORDER: 6\nROUND: 3\nREPLACES: orders/006-round-2.md\n\n")
        self.git("commit", "-q", "--allow-empty", "-m", "Merge 006-round-3")
        merged = self.git("rev-parse", "HEAD")
        ran("006-round-3", state="done", merged=merged)
        self.git("push", "-q", "origin", "main")
        for where, path in (("page#alpha", "orders/006-alpha.md"), ("page#beta", "orders/006-beta.md")):
            book_pin.take(self.repo, book_pin.pin(self.repo, where, "fix it"), path)
        book_pin.settle(self.repo, "refs/remotes/origin/main")
        now = self.pins()
        self.assertEqual((now[1]["state"], now[1].get("merge")), ("fixed", merged), now)
        self.assertEqual(now[2]["state"], "taken", now)

    def legacy(self):
        """file(name, round, header) and ran(slug, **facts) on a scratch main with an orders folder."""
        (orders := self.repo / "orders").mkdir()
        def file(name, number, header="", title=None):
            (orders / f"{name}.md").write_text(f"# {title or name}\n\nROUND: {number}\n{header}\n## Goal\nFix.\n")
            self.git("add", "orders")
            self.git("commit", "-qm", f"file {name}")
        def ran(slug, **facts):
            (self.repo / ".ceo" / "runs" / slug).mkdir(parents=True)
            (self.repo / ".ceo" / "runs" / slug / "result.json").write_text(json.dumps({"order": f"orders/{slug}.md", **facts}))
        return file, ran

    def test_a_pin_on_a_legacy_round_is_fixed_by_a_later_revision_of_its_line_not_by_its_namesake(self):
        file, ran = self.legacy()
        file("008-alpha", 1)
        ran("008-alpha", state="failed")
        for name, number in (("008-round-2", 2), ("008-round-3", 3)):  # legacy rounds: no REPLACES, so alone they name no namesake
            file(name, number)
            ran(name, state="failed")
        file("008-beta", 1)
        self.git("push", "-q", "origin", "main")
        for where, path in (("page#alpha", "orders/008-round-2.md"), ("page#beta", "orders/008-beta.md")):
            book_pin.take(self.repo, book_pin.pin(self.repo, where, "fix it"), path)
        self.git("merge", "-q", "--ff-only", "origin/main")
        file("009-alpha-revised", 1, "Revises: orders/008-round-3.md\n")
        self.git("commit", "-q", "--allow-empty", "-m", "Merge 009")
        merged = self.git("rev-parse", "HEAD")
        ran("009-alpha-revised", state="done", merged=merged)
        self.git("push", "-q", "origin", "main")
        book_pin.settle(self.repo, "refs/remotes/origin/main")
        now = self.pins()
        self.assertEqual((now[1]["state"], now[1].get("merge")), ("fixed", merged), now)
        self.assertEqual(now[2]["state"], "taken", now)

    def test_a_swept_failed_first_round_still_owns_its_legacy_rounds_merge(self):
        file, ran = self.legacy()
        file("008-alpha", 1)
        ran("008-alpha", state="failed")
        file("008-round-2", 2)
        ran("008-round-2", state="failed")
        file("008-round-3", 3)
        self.git("commit", "-q", "--allow-empty", "-m", "Merge 008-round-3")
        merged = self.git("rev-parse", "HEAD")
        ran("008-round-3", state="done", merged=merged, cleared=book_pin.now())
        file("008-beta", 1)
        self.git("push", "-q", "origin", "main")
        old = time.time() - 3 * 86400
        for path in (self.repo / ".ceo").rglob("*"):
            os.utime(path, (old, old))
        with mock.patch("sys.stdout"):
            sweep(self.repo)  # every run goes, each leaving its tombstone: the failed ones say only that they failed
        self.assertEqual([read_json(self.repo / ".ceo" / "swept" / f"008-{n}") for n in ("alpha", "round-2", "round-3")],
                         [{"merged": None, "failed": True}] * 2 + [{"merged": merged}])
        for where, path in (("page#alpha", "orders/008-round-2.md"), ("page#beta", "orders/008-beta.md")):
            book_pin.take(self.repo, book_pin.pin(self.repo, where, "fix it"), path)
        book_pin.settle(self.repo, "refs/remotes/origin/main")
        now = self.pins()
        self.assertEqual((now[1]["state"], now[1].get("merge")), ("fixed", merged), now)
        self.assertEqual(now[2]["state"], "taken", now)

    def test_cut_first_rounds_swept_unmerged_still_own_their_legacy_rounds_merge(self):
        file, ran = self.legacy()
        for name, number in (("008-alpha", 1), ("008-round-2", 2)):  # both cut before any merged: no failed mark in either tombstone
            file(name, number)
            ran(name, state="failed" if number == 1 else "done", head="b" * 40)
            (self.repo / "orders" / f"{name}.cut").write_text("The next round takes over.\n")
        self.git("add", "orders")
        self.git("commit", "-qm", "cut the first two rounds")
        file("008-round-3", 3)
        old = time.time() - 3 * 86400
        for path in [*(self.repo / ".ceo").rglob("*"), *(self.repo / "orders").glob("*.cut")]:
            os.utime(path, (old, old))
        with mock.patch("sys.stdout"):
            sweep(self.repo)
        self.assertEqual([read_json(self.repo / ".ceo" / "swept" / f"008-{n}") for n in ("alpha", "round-2")], [{"merged": None}] * 2)
        self.git("commit", "-q", "--allow-empty", "-m", "Merge 008-round-3")
        merged = self.git("rev-parse", "HEAD")
        ran("008-round-3", state="done", merged=merged)
        file("008-beta", 1)
        self.git("push", "-q", "origin", "main")
        for where, path in (("page#alpha", "orders/008-round-2.md"), ("page#beta", "orders/008-beta.md")):
            book_pin.take(self.repo, book_pin.pin(self.repo, where, "fix it"), path)
        book_pin.settle(self.repo, "refs/remotes/origin/main")
        now = self.pins()
        self.assertEqual((now[1]["state"], now[1].get("merge")), ("fixed", merged), now)
        self.assertEqual(now[2]["state"], "taken", now)

    def test_a_legacy_round_owns_the_first_whose_title_it_carries_on_when_its_namesake_also_ran_and_was_swept(self):
        file, ran = self.legacy()
        for name, title, state in (("008-banner", "The banner goes", "done"), ("008-card", "The card: one tap", "failed")):
            file(name, 1, title=title)  # both firsts ran and were cut unmerged: each leaves a tombstone
            ran(name, state=state, head="b" * 40)
            (self.repo / "orders" / f"{name}.cut").write_text("Not this way.\n")
        file("008-round-2", 2, title="The card, round 2: the review's findings")
        old = time.time() - 3 * 86400
        for path in [*(self.repo / ".ceo").rglob("*"), *(self.repo / "orders").glob("*.cut")]:
            os.utime(path, (old, old))
        with mock.patch("sys.stdout"):
            sweep(self.repo)
        self.assertTrue(all((self.repo / ".ceo" / "swept" / f"008-{n}").is_file() for n in ("banner", "card")))
        self.git("commit", "-q", "--allow-empty", "-m", "Merge 008-round-2")
        merged = self.git("rev-parse", "HEAD")
        ran("008-round-2", state="done", merged=merged)
        self.git("push", "-q", "origin", "main")
        for where, path in (("page#card", "orders/008-card.md"), ("page#banner", "orders/008-banner.md")):
            book_pin.take(self.repo, book_pin.pin(self.repo, where, "fix it"), path)
        book_pin.settle(self.repo, "refs/remotes/origin/main")
        now = self.pins()
        self.assertEqual((now[1]["state"], now[1].get("merge")), ("fixed", merged), now)
        self.assertEqual(now[2]["state"], "taken", now)

    def test_a_refused_pin_writes_and_hands_nothing(self):
        before = self.head()
        with mock.patch.object(ceo_tell, "queue") as queue, mock.patch.object(ceo_tell, "drain") as drain:
            for words in ([], ["no where"], ["--where", "   ", "x"], ["--where", "a\nb", "x"], ["--where", "p", "  "],
                          ["--where", "p"], ["--take", "x", "order 1"], ["--take", "1"]):
                with self.assertRaises(Refused, msg=words):
                    book_pin.main(self.repo, lambda: b"", words)
            self.assertEqual(self.head(), before)
            self.assertEqual((queue.call_count, drain.call_count), (0, 0))
            self.assertEqual(book_pin.main(self.repo, lambda: b"owner", ["--where", "p#1", "-- odd", "words"]), 0)
        self.assertEqual(self.pins()[1]["words"], "-- odd words")
        line = queue.call_args.args[1]
        self.assertTrue(line.startswith("pin 1 at p#1: -- odd words"), line)
        drain.assert_called_once_with(self.repo, b"owner")


class Said(unittest.TestCase):
    """`ceo.py pin` itself: the words reach the book exactly as given, `--` and all."""
    def setUp(self):
        import test_tell
        self.case, self.kernel = test_tell.Told(), test_tell.KERNEL
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def pin(self, *args):
        done = subprocess.run([sys.executable, "-B", str(self.kernel), "pin", *args], cwd=self.case.repo, env=self.case.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.case.git("fetch", "-q", "origin")
        return {p["id"]: p for p in book_pin.pins(self.case.repo, self.case.git("rev-parse", "origin/main").strip())}

    def test_standalone_dashes_are_kept_in_the_words_and_the_settlement(self):
        words = ["--", "--", "the", "--", "button", "--"]
        self.assertEqual(self.pin("--where", "card#save", *words)[1]["words"], " ".join(words))
        self.assertEqual(self.pin("--where", "card#name", "Rename", "--", "it")[2]["words"], "Rename -- it")
        taken = self.pin("--take", "1", "nothing:", "--", "it", "works", "--", "as", "is")[1]
        self.assertEqual((taken["state"], taken["did"]), ("taken", "nothing: -- it works -- as is"))
        self.assertEqual(self.pin("--take", "2", "nothing: fine.\nSeen on the phone too.")[2]["did"], "nothing: fine.\nSeen on the phone too.")


if __name__ == "__main__":
    unittest.main()
