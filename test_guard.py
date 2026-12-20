"""The guard reads EXITS.md: each stopped piece placed in its row, one past its row's deadline handed to the decide path,
and only looked at while the pen has a holder; a wait holds a piece a whole stall interval, and a living chat's fresh pen
keeps a ruling off main. Real files and git, a scratch table or the kernel's own, a stub decider."""
import inspect
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import ceo
import ceo_decisions as decisions
import ceo_guard as guard
import ceo_init
import ceo_pen as pen
import ceo_records
import test_tick
from test_ceo import order_text
from test_tick import TickCase

HEAD = "| state | kind | written by | case | deadline | mover | act | built |\n|---|---|---|---|---|---|---|---|\n"
row = lambda state, source, deadline="at once", mover="decider": {
    "state": state, "kind": "piece", "written by": f"{source}: ceo_run.run", "case": "1", "deadline": deadline,
    "mover": mover, "act": "`ceo_decisions.dispatch`", "built": "yes"}
dated = lambda record, at=100: (record, at)


class Words(unittest.TestCase):
    def test_the_deadlines_the_guard_reads(self):
        for words, minutes, seconds in (("at once", 45, 0), ("the next tick pass", 45, 0), ("  at   once ", 45, 0),
                                        ("stall_minutes after its last progress", 45, 2700),
                                        ("stall_minutes after its last progress", 0, 0),
                                        ("stall_minutes after its last progress", None, None),
                                        ("30 minutes after the last activity", 45, 1800),
                                        ("1 minute after probe failure", 45, 60), ("60 minutes after it is written", 45, 3600)):
            with self.subTest(words=words, minutes=minutes):
                self.assertEqual(guard.deadline(words, minutes), seconds)
        for words in ("final", "its wall clock", "when the owner answers", "the next tick pass after main moves",
                      "stall_minutes or draft_minutes after its last progress", "2 days after the family finishes",
                      "the next UTC day or login recovery", "30 minutes", "minutes after the last activity",
                      "9" * 5000 + " minutes after a long time"):
            with self.subTest(words=words[:40]):
                self.assertIsNone(guard.deadline(words, 45), f"{words!r} is not the guard's to move")

    def test_each_record_kind_places_a_piece_in_its_row(self):
        rows = [row("done", "state"), row("failed", "state"), row("blocked", "verdict"), row("fails", "verdict", mover="tick"),
                row("written wrong", "reason"), row("result.json: attention", "record"), row("blocked by cut <n>", "plan"),
                row(".ceo/ready/<slug>.json: vendor clash", "record"), row("invalid: <why>", "plan")]
        named = lambda found: found and (found[0]["state"], found[1])
        for records, expected in (
                ({"result.json": dated({"state": "done"})}, ("done", 100)),
                ({"result.json": dated({"state": "retry"})}, None),  # no row of the table names it
                ({"result.json": dated({"state": "failed", "reason": "its order is written wrong: step 3"})}, ("written wrong", 100)),
                ({"result.json": dated({"state": "failed", "reason": "test failed"})}, ("failed", 100)),
                ({"result.json": dated({"state": "done", "attention": "the door"})}, ("result.json: attention", 100)),
                ({"result.json": dated({"state": "done", "head": "a"}), "review.json": dated({"verdict": "blocked", "commit": "a"}, 200)},
                 ("blocked", 200)),
                ({"result.json": dated({"state": "done", "head": "a"}), "review.json": dated({"verdict": "fails", "commit": "a"}, 200)},
                 ("fails", 200)),
                ({"result.json": dated({"state": "done", "head": "b"}), "review.json": dated({"verdict": "blocked", "commit": "a"}, 200)},
                 ("done", 100)),  # a review of an earlier head places nothing
                ({"ready.json": dated({"reason": "blocked by cut 812"}, 300)}, ("blocked by cut <n>", 300)),
                ({"ready.json": dated({"reason": "invalid: no done-when"}, 300)}, ("invalid: <why>", 300)),
                ({"ready.json": dated({"reason": "refused: a vendor clash with its reviewer"}, 300)},
                 (".ceo/ready/<slug>.json: vendor clash", 300)),
                ({"ready.json": dated({"reason": "waiting for its plan's slot"}, 300)}, None),
                ({}, None)):
            with self.subTest(records=records):
                self.assertEqual(named(guard.place(rows, records)) or None, expected)


class Pen(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.path = self.repo / ".ceo" / "locks" / "ceo-pen.lock"

    def age(self, seconds):
        os.utime(self.path, (time.time() - seconds, time.time() - seconds))

    def test_a_chats_clock_and_a_headless_hold(self):
        self.assertEqual(pen.holder(self.repo), "")
        self.assertFalse(self.path.exists(), "holder() made the pen")
        fd = pen.take(self.repo, "the decider")  # none there: made at mtime 0, never a chat's
        self.assertIsNotNone(fd)
        self.assertEqual((self.path.stat().st_mtime, self.holder_elsewhere()), (0, "the decider"))
        self.assertIsNone(pen.take(self.repo, "another decider"), "two headless holders at once")
        os.close(fd)
        self.assertEqual(pen.holder(self.repo), "")
        inode = self.path.stat().st_ino
        self.assertTrue(pen.beat(self.repo), "a beat that woke the clock did not let the chat go on")
        self.assertEqual((pen.holder(self.repo), json.loads(self.path.read_text())["holder"]), ("chat", "chat"))
        self.assertIsNone(pen.take(self.repo, "the decider"), "the decider took a living chat's pen")
        self.age(pen.STALE - 60)
        self.assertEqual(pen.holder(self.repo), "chat")
        self.age(pen.STALE + 60)
        self.assertEqual(pen.holder(self.repo), "", "a chat's clock past STALE still holds the pen")
        before = self.path.stat().st_mtime
        with pen.taken(self.repo, "the decider") as fd:
            self.assertIsNotNone(fd)
            self.assertEqual(self.path.stat().st_mtime, before, "a headless holder moved the chat's clock")
            self.assertEqual(self.holder_elsewhere(), "the decider")
            pen.beat(self.repo)  # a chat opens while the decider works: its clock moves, the holder's name stays
            self.assertLess(time.time() - self.path.stat().st_mtime, 60)
            self.assertEqual(json.loads(self.path.read_text())["holder"], "the decider")
        self.assertEqual(pen.holder(self.repo), "chat")
        pen.drop(self.repo)
        self.assertEqual((self.path.stat().st_mtime, pen.holder(self.repo)), (0, ""))
        self.assertEqual(self.path.stat().st_ino, inode, "the pen was replaced, not written in place")

    def test_a_waking_beat_waits_for_a_save_in_flight_and_a_take_never_writes_over_a_beat(self):
        # A ruling's save checks the clock under TURN, to the end of its push: a beat that wakes the clock moves it only
        # once no save holds TURN, so none that read the clock stale lands after the chat goes on.
        self.assertEqual(str(pen.SAVE), inspect.signature(ceo_records.recording).parameters["name"].default)
        save, seen = pen.Saving(self.repo), []
        save.check("a chat's pen")  # read stale (none there): its push to main is in flight
        threading.Timer(0.5, lambda: (seen.append(pen.fresh(self.repo)), save.__exit__())).start()
        began = time.monotonic()
        self.assertTrue(pen.beat(self.repo))  # no pen yet: this beat wakes it
        self.assertGreaterEqual(time.monotonic() - began, 0.45, "a waking beat moved the clock beside a save in flight")
        self.assertEqual(seen, [False], "a waking beat made a fresh pen while the save it waits on was in flight")
        self.assertTrue(pen.fresh(self.repo))
        save = pen.Saving(self.repo)
        self.addCleanup(save.__exit__)
        self.assertRaises(pen.Held, save.check, "a chat's pen")  # the woken clock keeps the next save off main
        began = time.monotonic()
        self.assertTrue(pen.beat(self.repo))
        self.assertLess(time.monotonic() - began, 0.4, "a beat on a fresh clock waited for a save")
        self.age(pen.STALE - pen.NEAR // 2)  # near enough to STALE that a save may read it stale before this beat lands
        began = time.monotonic()
        self.assertFalse(pen.beat(self.repo, wait=0.5), "a beat past its wait let the chat go on beside a save in flight")
        self.assertGreaterEqual(time.monotonic() - began, 0.45, "a beat on a clock near STALE did not wait for the save")
        self.assertGreater(time.time() - self.path.stat().st_mtime, pen.STALE - pen.NEAR,
                           "a beat past its wait moved the clock while the save it waited on could still land")
        self.age(pen.STALE + 60)
        began = time.monotonic()
        self.assertIsNone(pen.take(self.repo, "the decider", wait=0.3), "a take beside a save in flight")
        self.assertGreaterEqual(time.monotonic() - began, 0.25)
        self.assertFalse(pen.fresh(self.repo), "a take that gave up moved the clock")

    def test_a_beat_that_cannot_wait_out_a_save_makes_and_moves_no_clock(self):
        save = pen.Saving(self.repo)  # a ruling's save to main in flight that outlasts the beat's wait
        self.addCleanup(save.__exit__)
        save.check("a chat's pen")
        self.assertFalse(pen.beat(self.repo, wait=0.2), "a beat past its wait let the chat go on with no pen")
        self.assertFalse(self.path.exists(), "a beat past its wait made a fresh pen beside a save in flight")
        self.path.write_text("")
        self.age(pen.STALE + 60)
        self.assertFalse(pen.beat(self.repo, wait=0.2), "a beat past its wait let the chat go on with a stale pen")
        self.assertFalse(pen.fresh(self.repo), "a beat past its wait woke a stale pen beside a save in flight")

    def test_the_decider_holding_the_pen_still_reads_a_chats_clock(self):
        self.assertFalse(pen.fresh(self.repo), "a pen never made read as fresh")
        with pen.taken(self.repo, "the decider") as fd:
            self.assertIsNotNone(fd)
            self.assertFalse(pen.fresh(self.repo), "a headless holder read as a chat")
            pen.beat(self.repo)  # a chat wakes while the decider rules
            self.assertTrue(pen.fresh(self.repo), "the decider's own hold hid the chat's fresh clock from its save")
            self.assertEqual(self.holder_elsewhere(), "the decider")
        self.path.unlink()
        self.path.symlink_to(self.repo / "elsewhere")
        (self.repo / "elsewhere").write_text("")
        self.assertFalse(pen.fresh(self.repo), "a link read as a chat's clock")

    def holder_elsewhere(self):
        code = f"import ceo_pen, pathlib; print(ceo_pen.holder(pathlib.Path({str(self.repo)!r})))"
        return subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(__file__).parent, capture_output=True,
                              text=True, check=True).stdout.strip()


class Guard(TickCase):
    def setUp(self):
        super().setUp()
        kernel = self.tmp / "kernel"
        kernel.mkdir()
        self.table_path = kernel / "EXITS.md"
        patched = patch.object(guard, "KERNEL", kernel / "ceo.py")
        patched.start()
        self.addCleanup(patched.stop)
        (self.repo / "ceo.toml").write_text('disk_floor_gb = 0\nram_floor_gb = 0\nload_cap = 0\nrecheck_wait = 0\n'
                                            'night = ""\ncleaner = ""\nstall_minutes = 45\nceo = "unused"\n')
        self.old = int(time.time()) - 25 * 60

    def table(self, *rows):
        self.table_path.write_text("# Exits\n\n" + HEAD + "".join(f"| {' | '.join(one.values())} |\n" for one in rows))

    def piece(self, slug, **result):
        self.commit_order(f"{slug}.md", order_text("test -f built"))
        path = self.run_dir(slug) / "result.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        ceo.write_json(path, result or {"state": "done", "done_when_exit": 0})
        os.utime(path, (self.old, self.old))

    def guarded(self, children=None):
        with patch.dict(os.environ, self.env):
            return guard.guard(self.repo, children or {})

    def test_a_piece_past_its_deadline_is_handed_once_and_only_looked_at_while_a_chat_holds_the_pen(self):
        self.piece("007-left")
        self.table(row("done", "state", "stall_minutes after its last progress"))
        self.assertEqual(guard.due(self.repo), [], "moved 25 minutes into a 45-minute deadline")
        self.table(row("done", "state", "at once", "tick"))
        self.assertEqual(guard.due(self.repo), [], "a row the tick moves was handed to the decider")
        self.table(row("done", "state", "at once"))
        stop = guard.wake(self.repo)  # what wakes the tick's dispatch, which the same pass's guard reuses
        self.assertEqual(self.guarded(), [stop])
        self.assertEqual(stop, {"slug": "007-left", "since": datetime.fromtimestamp(self.old, timezone.utc).isoformat(),
                                "last_progress": self.old, "state": "done", "last_log": "",
                                "row": {"state": "done", "deadline": "at once", "mover": "decider"}})
        self.assertEqual(self.guarded(), [stop], "the same record made a second stop")
        told = [one for one in ceo.events(self.repo)[0] if one["event"] == "guard"]
        self.assertEqual([(one["slug"], "done" in one["sentence"], "at once" in one["sentence"]) for one in told],
                         [("007-left", True, True)], "one guard event names the piece, its state and its deadline")
        pen.beat(self.repo)
        children = {}
        with patch.dict(os.environ, self.env):
            decisions.dispatch(self.repo, 60, children)
        self.assertEqual(children, {}, "a decider started while a living chat held the pen")
        seen = ceo.read_json(self.repo / ".ceo" / "guard.json")
        self.assertEqual((seen["holder"], [(one["slug"], one["row"]["deadline"]) for one in seen["pieces"]]),
                         ("chat", [("007-left", "at once")]))
        self.assertGreaterEqual(seen["pieces"][0]["age_seconds"], 25 * 60)
        self.assertFalse((self.repo / ".ceo" / "decisions" / decisions.identity(stop)).exists())
        os.utime(self.repo / pen.PEN, (time.time() - pen.STALE - 60,) * 2)
        self.assertEqual(self.guarded(), [stop])
        self.assertFalse((self.repo / ".ceo" / "guard.json").exists(), "guard.json outlived the pen's holder")

    def test_a_stop_record_and_a_kept_ruling_are_placed_as_they_are(self):
        self.table(row(guard.STALLS, "record", "the next tick pass"), row(guard.LOST, "reason", "the next tick pass"))
        stall = {"slug": "001-stopped", "since": "2026-12-16T00:00:00+00:00", "last_progress": self.old, "state": "failed",
                 "last_log": ""}
        (self.repo / ".ceo" / "stalls").mkdir(parents=True)
        ceo.write_json(self.repo / ".ceo" / "stalls" / "001-stopped.json", stall)
        self.assertEqual([(one[0], one[1]["state"]) for one in guard.due(self.repo)], [(stall, guard.STALLS)])
        self.assertEqual(self.guarded(), [stall])
        self.assertFalse(any(one["event"] == "guard" for one in ceo.events(self.repo)[0]), "dispatch's own stop was told")
        self.assertIsNone(guard.wake(self.repo), "a stall record, which wakes dispatch already, was returned to the tick")
        kept = {**stall, "slug": "002-kept"}
        folder = self.repo / ".ceo" / "decisions" / decisions.identity(kept)
        folder.mkdir(parents=True)
        ceo.write_json(folder / "stall.json", kept)
        self.assertEqual(len(guard.due(self.repo)), 1, "a folder with no answer is no kept ruling")
        for name in ("DECISION.json", "ruling.json"):
            with self.subTest(kept=name):
                (folder / name).write_text('{"decision": "cut", "reason": "Kept."}\n')
                self.assertIn((kept, guard.LOST), [(one[0], one[1]["state"]) for one in guard.due(self.repo)])
                (folder / name).unlink()
        (folder / "DECISION.json").write_text('{"decision": "cut", "reason": "Kept."}\n')
        ceo.write_json(folder / "stall.json", {**kept, "state": "edited"})
        self.assertEqual(len(guard.due(self.repo)), 1, "a folder whose stop is not its own was handed")
        ceo.write_json(folder / "stall.json", kept)
        ceo.write_json(folder / "applied.json", {"decision": "cut"})
        self.assertEqual(len(guard.due(self.repo)), 1, "a receipt left the ruling handed again")

    def test_a_piece_something_moves_or_that_is_not_live_is_left(self):
        self.table(row("done", "state"))
        self.piece("007-left")
        stop = guard.due(self.repo)[0][0]
        folder = self.repo / ".ceo" / "decisions" / decisions.identity(stop)
        launch = ceo.claim(folder / "launch")
        self.assertEqual(self.guarded(), [], "a stop its decider is launching was handed again")
        os.close(launch)
        live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(lambda: (live.kill(), live.wait()))
        self.assertEqual(self.guarded({("review", "007-left"): live}), [], "a piece its live child moves was handed")
        self.assertEqual(self.guarded(), [stop])
        (self.repo / "orders" / "007-left.cut").write_text("cut\n")
        self.assertEqual(guard.due(self.repo), [], "a cut piece was handed")

    def test_a_wait_grants_one_interval_from_its_ruling_then_the_decider_rules_again(self):
        self.table(row("done", "state", "stall_minutes after its last progress"))
        (self.repo / "ceo.toml").write_text(
            (self.repo / "ceo.toml").read_text().replace("stall_minutes = 45", "stall_minutes = 20"))
        self.piece("007-left")
        first = guard.due(self.repo)[0][0]
        receipt = self.repo / ".ceo" / "decisions" / decisions.identity(first) / "applied.json"
        receipt.parent.mkdir(parents=True)
        waited = lambda minutes: ceo.write_json(receipt, {"decision": "wait", "time": datetime.fromtimestamp(
            time.time() - minutes * 60, timezone.utc).isoformat(timespec="microseconds")})
        waited(10)
        self.assertEqual(guard.due(self.repo), [], "handed again inside the interval its wait granted")
        waited(21)
        second = guard.due(self.repo)[0][0]
        self.assertEqual((second["since"], second["last_progress"]),
                         (first["since"], datetime.fromisoformat(ceo.read_json(receipt)["time"]).timestamp()))
        later = self.repo / ".ceo" / "decisions" / decisions.identity(second) / "applied.json"
        later.parent.mkdir(parents=True)
        ceo.write_json(later, {"decision": "cut"})
        self.assertEqual(guard.due(self.repo), [])

    def test_a_table_that_cannot_be_read_moves_nothing_and_stops_no_other_stop(self):
        self.piece("007-left")
        self.table_path.write_text("| a broken | table |\n")
        self.assertEqual(self.guarded(), [])


WAITER = """import json, sys
from pathlib import Path
sys.stdin.read()
count = Path(sys.argv[1])
calls = int(count.read_text()) + 1 if count.exists() else 1
count.write_text(str(calls))
print(json.dumps({"decision": "wait" if calls == 1 else "cut", "reason": "Ruled on the order the guard handed."}))
"""
SLOW = """import json, sys, time
from pathlib import Path
root = Path(sys.argv[1])
sys.stdin.read()
count = root / "calls"
count.write_text(str(int(count.read_text()) + 1 if count.exists() else 1))
(root / "started").touch()
while not (root / "finish").exists():
    time.sleep(.02)
print(json.dumps({"decision": "cut", "reason": "The stopped build needs to be cut."}))
"""


class Ticks(TickCase):
    """Real tick passes, with a stub decider."""

    def stopped(self, slug, model, result):
        with (self.repo / "ceo.toml").open("a") as f:
            f.write("stall_minutes = 45\nceo = " + json.dumps(model) + "\n")
        self.commit_order(slug + ".md")
        for path, data in ((self.run_dir(slug) / "result.json", result),
                           (self.repo / ".ceo" / "ready" / f"{slug}.json", {"since": ceo.now(), "reason": ""})):
            path.parent.mkdir(parents=True, exist_ok=True)
            ceo.write_json(path, data)

    def busy(self):
        return any(ceo.held(p) for n in ("launch", "lock") for p in (self.repo / ".ceo" / "decisions").glob(f"*/{n}"))

    def tick(self, *args):
        self.idle_tick("--timeout", "25", *args)
        self.wait_for(lambda: not self.busy(), "the decider exited")

    def ruled(self):
        listed = self.git("ls-tree", "--name-only", "main").splitlines()
        return decisions.entries(self.git("show", "main:decisions.md")) if "decisions.md" in listed else []

    def test_a_wait_holds_a_piece_only_the_guard_moves_a_whole_stall_interval_though_its_row_is_due_at_once(self):
        # A kernel copy whose EXITS.md holds one row, a done piece due at once: its stall clock (45 minutes) is far from
        # run out, so the guard alone hands it, and a wait on it must hold it as the stall clock would.
        kernel = self.tmp / "kernel"
        shutil.copytree(test_tick.CEO.parent, kernel, ignore=shutil.ignore_patterns(
            ".git", ".ceo", "__pycache__", "orders", "bugs", "design", "results", "decisions.md"))
        (kernel / "EXITS.md").write_text("# Exits\n\nOne row: a scratch table.\n\n" + HEAD + "| done | piece | state: ceo_run.run "
                                         "| OUT | at once | decider | rules on it: `ceo_decisions.dispatch` | yes |\n")
        for patched in (patch.object(test_tick, "CEO", kernel / "ceo.py"), patch.object(guard, "KERNEL", kernel / "ceo.py")):
            patched.start()
            self.addCleanup(patched.stop)
        slug = "007-done"
        self.stub.write_text(WAITER)
        self.stopped(slug, self.model(str(self.tmp / "count")), {"state": "done", "done_when_exit": 0})
        self.tick()
        self.assertEqual([(one["decision"], one["stop"].get("row", {}).get("state")) for one in self.ruled()],
                         [("wait", "done")], "the guard did not hand the piece its row says is due at once")
        self.tick()
        self.tick()
        self.assertEqual([one["decision"] for one in self.ruled()], ["wait"],
                         "the guard handed the waited piece again inside the interval its wait granted")
        at = datetime.fromisoformat(next(one for one in ceo.events(self.repo)[0] if one["event"] == "wait")["time"]).timestamp()
        with patch.dict(os.environ, self.env):
            self.assertEqual(guard.due(self.repo, at + 44 * 60), [], "the wait held the piece less than stall_minutes")
            later = guard.due(self.repo, at + 46 * 60)
        self.assertEqual([(stop["slug"], stop["last_progress"]) for stop, *_ in later], [(slug, at)],
                         "the piece was not handed again, as a new stop, once its wait's interval passed")

    def test_a_chat_waking_mid_ruling_keeps_the_ruling_off_main_until_its_pen_goes_stale(self):
        # A chat that went quiet past STALE wakes, by its hook's beat, while the decider rules: nothing lands on main
        # while its pen is fresh; once it goes stale the kept answer is applied, its decider not asked again.
        slug = "001-stopped"
        self.stub.write_text(SLOW)
        self.addCleanup((self.tmp / "finish").touch)
        self.stopped(slug, self.model(str(self.tmp)), {"state": "failed", "reason": ceo.WRITTEN_WRONG + " bad check"})
        stale = lambda: os.utime(self.repo / pen.PEN, (time.time() - pen.STALE - 60,) * 2)
        pen.beat(self.repo)
        stale()
        cut = lambda: f"orders/{slug}.cut" in self.git("ls-tree", "--name-only", "main", "orders/").splitlines()
        self.idle_tick("--timeout", "25")
        self.wait_for((self.tmp / "started").exists, "the tick started the decider")
        beat = subprocess.run([sys.executable, str(test_tick.CEO), "pen", str(self.repo)], cwd=self.tmp, env=self.env,
                              capture_output=True, text=True, timeout=60)  # the chat's hook, wherever its shell stands
        self.assertEqual((beat.returncode, beat.stdout), (0, ""), beat.stderr)
        (self.tmp / "finish").touch()
        self.wait_for(lambda: not self.busy(), "the decider exited")
        [folder] = (self.repo / ".ceo" / "decisions").glob("*/")
        self.assertFalse(cut(), "the decider saved a cut on main after the chat's beat made its pen fresh")
        self.assertFalse((folder / "applied.json").exists(), "a receipt for a ruling main never got")
        self.assertEqual(json.loads(ceo.read_json(folder / "ruling.json")["answer"])["decision"], "cut", "the answer was lost")
        self.tick()
        self.assertFalse(cut(), "a ruling landed on main while the chat's pen was fresh")
        stale()
        self.tick()
        self.wait_for(lambda: (folder / "applied.json").exists(), "the kept answer applied once the pen went stale")
        self.assertTrue(cut(), "the kept cut did not land once the chat's pen went stale")
        self.assertEqual((self.tmp / "calls").read_text(), "1", "the decider was asked again for the answer it kept")

    def test_a_tool_hook_in_a_worktree_never_wakes_the_pen_before_a_slow_cut_lands(self):
        # The hook Claude runs after each tool, where the chat's shell stands (a linked worktree), while the decider's cut
        # is pushed slower than a short wait: the pen is never fresh while the cut is off origin, a hook Claude stops at
        # its timeout leaves the pen as it was, and the first hook once the cut lands wakes it.
        slug, origin, slow = "001-stopped", self.tmp / "origin.git", self.tmp / "slow-bin"
        self.stub.write_text("import json, sys\nsys.stdin.read()\n"
                             "print(json.dumps({'decision': 'cut', 'reason': 'The stopped build needs to be cut.'}))\n")
        self.stopped(slug, self.model(), {"state": "failed", "reason": ceo.WRITTEN_WRONG + " bad check"})
        self.git("init", "--bare", "-q", str(origin))
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "-u", "origin", "main")
        slow.mkdir()
        real = shutil.which("git")
        (slow / "git").write_text(
            f"#!{sys.executable}\nimport os, sys, time\nfrom pathlib import Path\nroot, args = Path({str(self.tmp)!r}), sys.argv[1:]\n"
            "if args[:3] == ['push', '-q', 'origin'] and args[-1].endswith(':refs/heads/main'):\n"
            "    (root / 'push-started').touch()\n    end = time.monotonic() + 60\n"
            "    while not (root / 'release-push').exists() and time.monotonic() < end:\n        time.sleep(.02)\n"
            f"os.execv({real!r}, [{real!r}, *args])\n")
        (slow / "git").chmod(0o755)
        self.addCleanup((self.tmp / "release-push").touch)
        self.env["PATH"] = f"{slow}{os.pathsep}{self.env['PATH']}"
        pen.beat(self.repo)
        os.utime(self.repo / pen.PEN, (time.time() - pen.STALE - 60,) * 2)  # a chat gone quiet past STALE
        worktree = self.tmp / "worktree"
        self.git("worktree", "add", "-q", "--detach", str(worktree), "HEAD")
        hook = ceo_init.pen_hooks(self.repo)["PostToolUse"][0]["hooks"][0]["command"]
        said = json.dumps({"cwd": str(worktree), "hook_event_name": "PostToolUse", "tool_name": "Bash"})
        on_origin = lambda: f"orders/{slug}.cut" in self.git(
            "--git-dir", str(origin), "ls-tree", "--name-only", "main", "orders/").splitlines()
        self.idle_tick("--timeout", "25")
        self.wait_for((self.tmp / "push-started").exists, "the decider's push of its cut began")
        ran = subprocess.Popen(["bash", "-c", hook], cwd=worktree, env=self.env, stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        self.addCleanup(lambda: ran.poll() is None and (os.killpg(ran.pid, signal.SIGKILL), ran.wait()))
        ran.stdin.write(said)
        ran.stdin.close()
        end = time.monotonic() + 7  # past the five seconds a beat once waited before it beat all the same
        while time.monotonic() < end and ran.poll() is None:
            self.assertFalse(pen.fresh(self.repo) and not on_origin(), "the pen went fresh while the cut was being pushed")
            time.sleep(.1)
        self.assertFalse(pen.fresh(self.repo) and not on_origin(), "the pen went fresh while the cut was being pushed")
        self.assertIsNone(ran.poll(), "the hook let the chat go on while the cut was still being pushed")
        os.killpg(ran.pid, signal.SIGKILL)  # Claude stops a hook at its timeout
        ran.wait()
        self.assertFalse(pen.fresh(self.repo), "a hook stopped mid-wait left the pen fresh")
        (self.tmp / "release-push").touch()
        self.wait_for(lambda: not self.busy(), "the decider exited")
        self.assertTrue(on_origin(), "the cut did not land once its push went through")
        again = subprocess.run(["bash", "-c", hook], cwd=worktree, env=self.env, input=said, capture_output=True,
                               text=True, timeout=60)
        self.assertEqual((again.returncode, again.stdout), (0, ""), again.stderr)  # a hook's stdout reaches the chat
        self.assertTrue(pen.fresh(self.repo), "the first hook once the cut landed did not wake the pen")
        self.assertFalse((worktree / pen.PEN).exists(), "the hook made a pen where the chat's shell stood")


if __name__ == "__main__":
    unittest.main()
