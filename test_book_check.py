"""The checker that counts the book again: started by the tick's wake every check_book_every minutes, its numbers compared
with the book's by the kernel, each try kept in .ceo/check-book.jsonl, the newest verdict the board's stamp, main never written."""
import json, os, subprocess, sys, time, unittest, unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path
from test_ceo import hand, order_text
from test_tick import TickCase

KERNEL = Path(__file__).resolve().parent
LIVE = "# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - The first step #a\n  - The second step #b\n"
STUB = r'''#!PYTHON
import json, os, sys
from pathlib import Path
told = sys.stdin.read()
here = Path(os.environ["CHECKER_DIR"])
if "## The book" not in told:  # a login probe: an answer
    print('{"type": "result", "result": "ok"}')
    sys.exit(0)
calls = json.loads((here / "calls.json").read_text()) if (here / "calls.json").exists() else []
calls.append({"told": told, "cwd": os.getcwd()})
(here / "calls.json").write_text(json.dumps(calls))
if (here / "exit.txt").exists():
    sys.exit(int((here / "exit.txt").read_text()))
print("counting")
print(json.dumps(json.loads((here / "answer.json").read_text())))
'''


class Check(TickCase):
    def setUp(self):
        super().setUp()
        self.here = self.tmp / "checker"
        self.here.mkdir()
        stub = self.here / "checker"
        stub.write_text(STUB.replace("PYTHON", sys.executable))
        stub.chmod(0o755)
        self.env["CHECKER_DIR"] = str(self.here)
        with open(self.repo / "ceo.toml", "a") as conf:
            conf.write(f'check_book_every = 5\nchecker = "{stub}"\n')
        for path, text in {"intents/live.md": LIVE, "plans/live.md": "# Live\n- orders/001-a.md\n",
                           "orders/001-a.md": order_text("test -f built", title="A").replace(
                               "\n## Goal", "\nServes: intents/live.md #a finishes\n\n## Goal", 1)}.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "filed")

    def answer(self, merged, planned, why=""):
        (self.here / "answer.json").write_text(json.dumps(
            {"intents": [{"intent": "intents/live.md", "merged": merged, "planned": planned, "why": why}]}))

    def calls(self):
        return json.loads((self.here / "calls.json").read_text()) if (self.here / "calls.json").exists() else []

    def rows(self):
        path = self.repo / ".ceo" / "check-book.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []

    def check(self, *flags):
        done = self.ceo("check-book", *flags)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def book(self):
        done = self.ceo("board", "--name", "repo", "--host", "vps")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)["book"]

    def age(self, minutes):
        path = self.repo / ".ceo" / "check-book.jsonl"
        at = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        path.write_text("".join(json.dumps({**row, "at": at}) + "\n" for row in self.rows()))

    def test_the_checker_recounts_and_the_book_shows_its_stamp(self):
        before = self.book()
        self.assertEqual((before.get("checked_at", "no key"), before.get("verdict", "no key")), (None, None),
                         "the book carries no checked_at and verdict, or a book never checked claims a check")
        self.assertEqual(list(before)[-1], "unbooked", "unbooked is not the last key of book")
        live = next(i for i in before["intents"] if i["intent"] == "intents/live.md")
        self.assertEqual((live["merged"], live["planned"]), (0, 2), "the scene's count is not 0 of 2")
        main = self.git("rev-parse", "main")
        # 1. An honest count: the checker counts as the book does.
        self.answer(0, 2)
        said = self.check()
        self.assertIn("honest", said)
        self.assertEqual(len(self.calls()), 1, "check-book did not run the checker once")
        told = self.calls()[-1]["told"]
        for words in ("## The book", "## The records", "orders/001-a.md", "Serves: intents/live.md #a finishes", "#b"):
            self.assertIn(words, told, f"the checker was not given {words!r}")
        self.assertTrue(Path(self.calls()[-1]["cwd"]).resolve().is_relative_to((self.repo / ".ceo").resolve()),
                        "the checker ran in the repository, not in its own folder under .ceo")
        row = self.rows()[-1]
        self.assertEqual((row["verdict"], row["main"], row["off"]), ("honest", main, []))
        book = self.book()
        self.assertEqual((book["checked_at"], book["verdict"]), (row["at"], "honest"), "the board shows no stamp of the check")
        self.assertEqual(list(book)[-1], "unbooked", "unbooked is not the last key of book")
        self.assertEqual(self.git("rev-parse", "main"), main, "a check wrote on main")
        # 2. A count the checker makes otherwise: the verdict names how many intents are off, and the row keeps both.
        self.answer(0, 3, "the second step is filed twice")
        self.assertIn("1 of 1 off", self.check())
        row = self.rows()[-1]
        self.assertEqual(row["verdict"], "1 of 1 off")
        self.assertEqual(row["off"], [{"intent": "intents/live.md", "book": {"merged": 0, "planned": 2},
                                       "checker": {"merged": 0, "planned": 3}, "why": "the second step is filed twice"}])
        self.assertEqual(self.book()["verdict"], "1 of 1 off")
        off_at = row["at"]
        # 3. A checker that fails: the try is kept with its why, and the stamp stays the last verdict's.
        (self.here / "exit.txt").write_text("3")
        self.assertIn("no book check", self.check())
        row = self.rows()[-1]
        self.assertIsNone(row["verdict"])
        self.assertIn("exited 3", row["why"])
        book = self.book()
        self.assertEqual((book["checked_at"], book["verdict"]), (off_at, "1 of 1 off"), "a failed try moved the stamp")
        self.assertEqual(self.git("rev-parse", "main"), main, "a check wrote on main")
        (self.here / "exit.txt").unlink()
        # 4. --due: none within check_book_every (5) minutes of the newest try, one past it.
        self.answer(0, 2)
        count = len(self.calls())
        self.age(4)
        self.assertIn("none is due", self.check("--due"))
        self.assertEqual(len(self.calls()), count, "a check ran before check_book_every passed")
        self.age(6)
        self.assertIn("honest", self.check("--due"))
        self.assertEqual(len(self.calls()), count + 1, "a due check did not run")
        # 5. The tick's pass starts it when due, as it starts the writer.
        self.age(6)
        code = (f"import sys; sys.path.insert(0, {str(KERNEL)!r}); from pathlib import Path; import book; c = {{}}; "
                f"book.wake(Path({str(self.repo)!r}), 'refs/heads/main', c); [p.wait(120) for p in c.values()]; "
                f"print(sorted(k[0] for k in c))")
        done = subprocess.run([sys.executable, "-c", code], cwd=self.repo, env=self.env, capture_output=True, text=True,
                              timeout=200)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("check-book", done.stdout.strip().splitlines()[-1], "the tick's wake started no check")
        self.assertEqual(len(self.calls()), count + 2, "the check the tick started did not run the checker")
        self.assertEqual(self.rows()[-1]["verdict"], "honest")

    def test_check_book_every_reads_30_unless_named_and_refuses_a_bad_one(self):
        import book_check
        from ceo_base import Refused
        conf = self.repo / "ceo.toml"
        kept = conf.read_text()
        conf.write_text(kept.replace("check_book_every = 5\n", ""))
        self.assertEqual(book_check.every(self.repo), 30)
        for bad in ("0", "-5", '"often"', "true"):
            conf.write_text(kept.replace("check_book_every = 5", f"check_book_every = {bad}"))
            with self.assertRaises(Refused, msg=f"check_book_every = {bad} was taken"):
                book_check.every(self.repo)

    def test_no_checker_named_starts_nothing(self):
        conf = self.repo / "ceo.toml"
        conf.write_text("".join(line + "\n" for line in conf.read_text().splitlines() if not line.startswith("checker =")))
        code = (f"import sys; sys.path.insert(0, {str(KERNEL)!r}); from pathlib import Path; import book_check; c = {{}}; "
                f"book_check.wake(Path({str(self.repo)!r}), 'refs/heads/main', c); print(len(c))")
        done = subprocess.run([sys.executable, "-c", code], cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=200)
        self.assertEqual(done.returncode, 0, done.stderr)
        lines = done.stdout.strip().splitlines()
        self.assertIn("ceo: no book check:", done.stdout)
        self.assertEqual(lines[-1], "0", "a check started with no checker named")
        self.assertEqual(self.calls(), [], "a checker ran with none named")


    def test_an_unprobed_checker_waits_out_a_drain_and_its_floor(self):
        """Bug 243: the checker named as a script, with no login probe, is held by the memory drain and its vendor's floor."""
        conf, home = self.repo / "ceo.toml", Path(self.env["CEO_HOME"])
        conf.write_text(conf.read_text() + 'vendor.checker = "google"\nquota_floor_pct = 5\nquota_cmd.google = \'cat "$CEO_HOME/left"\'\n')
        home.mkdir(exist_ok=True)
        self.answer(0, 2)
        code = (f"import sys; sys.path.insert(0, {str(KERNEL)!r}); from pathlib import Path; import book_check; c = {{}}; "
                f"book_check.wake(Path({str(self.repo)!r}), 'refs/heads/main', c); [p.wait(120) for p in c.values()]; print(len(c))")
        for budget, left, started in ((0, 50, "0"), (8, 2, "0"), (8, 50, "1")):
            (home / "machine.toml").write_text(f"memory_budget_gb = {budget}\n")
            (home / "left").write_text(f"{left}\n")
            done = subprocess.run([sys.executable, "-c", code], cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=200)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip().splitlines()[-1], started, f"budget {budget} GB, Google {left}%")
        self.assertEqual(len(self.calls()), 1, "the checker was handed the records during a hold")


    def told(self):
        """The book and the records the newest checker call was given."""
        told = self.calls()[-1]["told"].split("\n## The book\n", 1)[1]
        book, records = told.split("\n## The records\n", 1)
        return json.loads(book), json.loads(records)

    def test_a_closed_intent_an_open_need_shows_is_neither_told_nor_counted(self):
        import book
        from test_book import order
        from test_book_close import Close
        path = "intents/finished.md"
        Close.file(self, {path: "# Finished\n\n## Map\n### Now\n- plans/finished.md — work\n  - Complete it #a\n",
                          "plans/finished.md": "# Finished\n- orders/002-finish.md\n",
                          "orders/002-finish.md": order("Finish", f"{path} #a finishes")})
        Close.land(self, "002-finish")
        Close.pass_trial(self, path)  # a built intent closes only once a trial passed and its CEO used the build
        used = self.ceo(*hand(self, "Finished — ready for you to try", "--intent", path))
        self.assertEqual(used.returncode, 0, used.stderr)
        with unittest.mock.patch.dict(os.environ, self.env):
            book.close_built(self.repo)
        self.assertIn(path, [i["intent"] for i in self.book()["intents"]], "the scene's closed intent left the book")
        self.answer(0, 3, "the live intent is counted otherwise")  # off on the open intent alone: 1 of 1, never of 2
        self.assertIn("1 of 1 off", self.check())
        given, records = self.told()
        self.assertEqual([i["intent"] for i in given], ["intents/live.md"], "the checker was told of a closed intent")
        self.assertEqual(list(records["intents"]), ["intents/live.md"], "the records hold a closed intent's text")
        self.assertNotIn("orders/002-finish.md", records["orders"], "the records hold an order of a closed intent")
        self.assertEqual([o["intent"] for o in self.rows()[-1]["off"]], ["intents/live.md"])

    def test_the_records_tell_a_waiting_round_from_a_cut_family(self):
        from test_book import order
        from test_book_close import Close
        from test_book_count import round_order
        root = "orders/002-preview.md"
        Close.file(self, {"plans/live.md": "# Live\n- orders/001-a.md\n- orders/002-preview.md\n",
                          root: order("Preview", "intents/live.md #a part"),
                          "orders/002-round-2.md": round_order("002", 2, root),
                          "orders/002-round-2.cut": "Retired the later round.\n"})
        self.answer(0, 2)
        self.check()
        self.assertEqual(self.rows()[-1]["verdict"], "honest", self.rows()[-1])
        before = self.told()[1]["orders"][root]
        self.assertEqual((before["cut"], before["waiting"], before["complete"]), (False, False, False))
        self.assertEqual(self.told()[1]["orders"]["orders/002-round-2.md"]["round"], 2)
        runs = self.run_dir("002-preview")  # its first round passed review: the family waits on the CEO, it is not cut
        runs.mkdir(parents=True, exist_ok=True)
        (runs / "result.json").write_text(json.dumps(dict(order=root, state="done", head="a" * 40)))
        (runs / "review.json").write_text(json.dumps(dict(verdict="survives", commit="a" * 40)))
        self.assertEqual(self.book()["intents"][0]["planned"], 3, "a reviewed round did not keep its family planned")
        self.answer(0, 3)
        self.assertIn("honest", self.check())
        after = self.told()[1]["orders"][root]
        self.assertEqual((after["cut"], after["waiting"], after["complete"]), (False, True, False),
                         "the records do not say the first round waits, so a checker cannot count the family alive")


class Ancestry(unittest.TestCase):
    """The routine names a family's first order by its ancestry, as book_count.family_serves does."""

    @staticmethod
    def by_routine(orders, members, keys):
        """Rule 2 of routines/check-book.md, word for word: roots first, then the rest, each by round then path; each
        tried member answers with its root's Serves line; the first answer naming something decides."""
        from ceo_serves import root_serves

        def root(p):
            seen = {p}
            while (named := orders[p]["replaces"] or orders[p]["revises"]) in orders and named not in seen:
                seen.add(named)
                p = named
            return p
        rank = lambda p: (orders[p]["round"], p)
        tried = sorted((p for p in members if root(p) == p), key=rank) + sorted((p for p in members if root(p) != p), key=rank)
        return next((ans for p in tried if (ans := root_serves(root(p), orders[root(p)]["text"], keys))["serves"] is not None), {})

    ATTRIBUTION = ("serves", "intent", "line", "bug", "ends")  # what names a family's step; `dropped` only marks the step

    def agree(self, orders, intents):
        from book_count import families_of, family_serves
        from ceo_serves import map_keys, serves_of
        served, keys = serves_of(orders, intents)["orders"], {p: map_keys(t) for p, t in intents.items()}
        fields = lambda ans: {k: ans[k] for k in self.ATTRIBUTION if k in ans}
        for family in families_of(orders):
            self.assertEqual(fields(self.by_routine(orders, family["members"], keys)),
                             fields(family_serves(orders, family["members"], served)),
                             f"the routine's rule and the count name different first orders for {sorted(family['members'])}")

    def test_the_routine_follows_ancestry_not_the_last_member(self):
        routine = (KERNEL / "routines" / "check-book.md").read_text()
        self.assertNotIn("the order no other member replaces or revises", routine)
        self.assertIn("Each order's root: follow its `REPLACES:` line, or its `Revises:` line", routine)

    def test_a_revision_serving_another_line_leaves_the_family_its_roots(self):
        from book_count import orders_from_files
        from test_book import order
        from test_book_count import revise_order
        intents = {"intents/live.md": LIVE}
        orders = orders_from_files({"orders/850-old.md": order("Old", "intents/live.md #a finishes"),
                                    "orders/900-new.md": revise_order("New", "orders/850-old.md", "intents/live.md #b part")})
        self.agree(orders, intents)
        self.assertEqual(self.by_routine(orders, frozenset(orders), {"intents/live.md": {"a": 1, "b": 1}})["line"], "#a",
                         "the routine takes the revision's line, not its root's")

    def test_a_family_serving_a_dropped_step_agrees(self):
        from book_count import families_of, family_serves, orders_from_files
        from ceo_serves import serves_of
        from test_book import order
        from test_book_count import round_order
        intents = {"intents/live.md": LIVE.replace("  - The second step #b", "  - ~~The second step~~ #b")}
        orders = orders_from_files({"orders/850-old.md": order("Old", "intents/live.md #b finishes"),
                                    "orders/850-round-2.md": round_order("850", 2, "orders/850-old.md")})
        family = next(iter(families_of(orders)))["members"]
        self.assertTrue(family_serves(orders, family, serves_of(orders, intents)["orders"]).get("dropped"),
                        "the count does not mark the struck step dropped, so this case tries nothing")
        self.agree(orders, intents)

    @staticmethod
    def cut_by_routine(orders, members):
        """Rule 3 of routines/check-book.md, from the records' fields alone: merged when any member merged; else cut when each
        chain (shared number or REPLACES) has no complete member, a cut latest round and no member waiting that is not cut."""
        import re
        if any(orders[p]["merged"] for p in members):
            return False
        chains = {p: {p} for p in members}
        for p in sorted(members):
            number = re.match(r"([0-9]+)-", Path(p).name)
            for q in [orders[p]["replaces"]] + [o for o in sorted(members) if number and Path(o).name.startswith(number[0])]:
                if q in chains and chains[q] is not chains[p]:
                    joined = chains[p] | chains[q]
                    for m in joined:
                        chains[m] = joined
        for chain in {id(c): c for c in chains.values()}.values():
            left, latest = set(chain), None
            while left:
                ready = [p for p in left if orders[p]["replaces"] not in left]
                left.remove(latest := min(ready or left, key=lambda p: (orders[p]["round"], p)))
            if any(orders[p]["complete"] for p in chain) or not orders[latest]["cut"] or any(
                    orders[p]["waiting"] and not orders[p]["cut"] for p in chain):
                return False
        return True

    def test_the_routine_cuts_a_family_as_the_count_does(self):
        import random
        from book_count import families_of, orders_from_files
        files = {str(p.relative_to(KERNEL)): p.read_bytes() for p in (KERNEL / "orders").glob("*") if p.is_file()}
        orders, pick = orders_from_files(files), random.Random(868)
        for trial in range(4):  # the tree's own cut markers, then flags drawn at random over the same families
            for row in orders.values():
                if trial:
                    row.update(cut=pick.random() < 0.6, merged=pick.random() < 0.05, complete=pick.random() < 0.05,
                               reviewed=pick.random() < 0.1)
                row["waiting"] = bool(row.get("reviewed") or row.get("held"))
            for family in families_of(orders):
                self.assertEqual(self.cut_by_routine(orders, family["members"]), not family["live"],
                                 f"the routine's rule 3 and the count disagree on {sorted(family['members'])} in trial {trial}")

    def test_every_family_of_the_kernel_agrees(self):
        from book_count import orders_from_files
        files = {str(p.relative_to(KERNEL)): p.read_bytes() for p in (KERNEL / "orders").glob("*") if p.is_file()}
        intents = {str(p.relative_to(KERNEL)): p.read_text(encoding="utf-8", errors="replace") for p in (KERNEL / "intents").glob("*.md")}
        self.agree(orders_from_files(files), intents)

    def test_the_rules_and_the_records_hold_sized_steps_and_steps_built_by_an_order(self):
        """Bug 266: rules 4 and 5 say what count_intents does with both, and the records hold every order it needs."""
        import book_check
        from book_count import count_intents, orders_from_files
        from ceo_serves import serves_of
        from test_book import order
        from test_book_count import round_order
        routine = (KERNEL / "routines" / "check-book.md").read_text(encoding="utf-8")
        four, five = routine.split("\n4. `merged`", 1)[1].split("\nDo not take the book", 1)[0].split("\n5. `planned`", 1)
        for words in ("built by <order>", "that no family serves but cut ones", "the family of the order named is merged"):
            self.assertIn(words, " ".join(four.split()), "rule 4 leaves out how a step built by an order counts")
        for words in ("`(<n> orders)` or `(1 order)`, n from 1 to 999", "less the number of such families serving it",
                      "never less than nothing", "It adds nothing to `merged`", "a step built by an order too"):
            self.assertIn(words, " ".join(five.split()), "rule 5 leaves out how a step's size counts")
        live, other = "intents/live.md", "intents/other.md"
        text = ("# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - A plain step #a\n"
                "  - Built by a number whose second round merged built by 050 #b\n  - Built by a path not merged built by orders/060-open.md #c\n"
                "  - Three planned, one filed (3 orders) #d\n  - One planned, two filed (1 order) #e\n"
                "  - ~~Given up built by 070~~ #f\n  - Unkeyed built by 071\n  - Served by a live order too built by 072 #g\n")
        orders = orders_from_files({
            "orders/040-a.md": order("A", f"{live} #a finishes"), "orders/045-d.md": order("D", f"{live} #d part"),
            "orders/046-e.md": order("E", f"{live} #e part"), "orders/047-e.md": order("E again", f"{live} #e part"),
            "orders/048-g.md": order("G", f"{live} #g finishes"), "orders/050-other.md": order("Other", f"{other} #z finishes"),
            "orders/050-round-2.md": round_order("050", 2, "orders/050-other.md"), "orders/060-open.md": order("Open", "on top"),
            **{f"orders/{n}-merged.md": order("Merged", "on top") for n in ("070", "071", "072", "0501")}})
        for path in ("orders/050-round-2.md", *(f"orders/{n}-merged.md" for n in ("070", "071", "072", "0501"))):
            orders[path]["merged"] = True
        intents = {live: text, other: LIVE.replace("#a", "#z")}
        count = lambda rows: count_intents(rows, intents, strict=False)[live]
        self.assertEqual(count(orders), {"merged": 1, "planned": 9}, "a, b, c, three of d, two of e, g")
        with unittest.mock.patch.object(book_check, "blob", lambda _repo, _main, path: intents[path]):
            given = book_check.records(KERNEL, "main", [{"intent": live}], orders, serves_of(orders, intents)["orders"])
        self.assertEqual(list(given["intents"]), [live])
        self.assertEqual(list(given["orders"]), [f"orders/{name}.md" for name in (
            "040-a", "045-d", "046-e", "047-e", "048-g", "050-other", "050-round-2", "060-open", "072-merged")],
            "the checker lacks an order a step names, or is given one no open intent is tied to")
        self.assertTrue(given["orders"]["orders/050-round-2.md"]["merged"], "the records do not say the named order merged")
        self.assertEqual(count({p: orders[p] for p in given["orders"]}), count(orders), "the records alone give another count")


if __name__ == "__main__":
    unittest.main()
