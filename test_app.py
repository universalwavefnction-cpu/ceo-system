"""The CEO app's model (app/ui/model.js), run by Node on the status file `ceo.py board --name` writes from a project
carried by the real tick: each book is held as written, unreadable files are listed rather than dropped, a long stop
with no intent in its book rests, a waiting ask carries its kind, link and act, and the feed's age follows the
model's rules. No network, no orders/ folder."""
import json
import os
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import board
from test_ceo import order_text
from test_tick import TickCase

MODEL = Path(__file__).resolve().parent / "app" / "ui" / "model.js"
NODE = shutil.which("node")
# Node imports model.js as the page does and runs it on the feed it reads from stdin, at the time it is given.
read = lambda path: json.loads(path.read_text(encoding="utf-8"))  # a status file, as the desk reads it
RUN = ("import {model} from %s; let text = ''; process.stdin.on('data', part => { text += part; })"
       ".on('end', () => process.stdout.write(JSON.stringify(model(JSON.parse(text), %d))));")
MOCKS = "\n## Mocks\n- blue\n- red\n\n## Preview\n`previews/card.html`\n"


def feed(folder):
    """folder as app/src-tauri/src/feed.rs gives it: each *.json not starting with a dot, by name, its whole
    seconds and its text, or an error for a file that is not UTF-8."""
    files = []
    for path in sorted(folder.glob("*.json")):
        if path.name.startswith(".") or not path.is_file():
            continue
        one = dict(name=path.name, modified=int(path.stat().st_mtime))
        try:
            one["text"] = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            one["error"] = "not UTF-8"
        files.append(one)
    return dict(dir=str(folder), files=files)


@unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
class Model(TickCase):
    def seen(self, folder, at):
        """What model.js makes of folder's feed at the aware time at."""
        done = subprocess.run([NODE, "--input-type=module", "-e", RUN % (json.dumps(MODEL.as_uri()),
                                                                         int(at.timestamp() * 1000))],
                              input=json.dumps(feed(folder)), capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def shop(self):
        """A project's status file, written by `ceo.py board --name` after a real tick: one order merged on
        main, one whose mock was picked, one waiting for the owner, one queued, one stalled, one failed, one cut,
        and a run record that is no JSON."""
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        titles = {"001-merged": "Merged", "002-picked-mocks": "Picked mocks", "003-waiting": "Waiting",
                  "004-queued": "Queued", "005-stalled": "Stalled", "006-failed": "Failed", "007-cut": "Cut",
                  "008-broken": "Broken"}
        for slug, title in titles.items():
            (self.repo / "orders" / f"{slug}.md").write_text(
                order_text("test -f built", title=title) + (MOCKS if "mocks" in slug else ""))
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "wave.md").write_text("# The wave\nat once 8\n" + "".join(
            f"- orders/{slug}.md — {title}.\n" for slug, title in titles.items()))
        (self.repo / "intents").mkdir()  # two open intents, one drawing the wave, and a closed one
        (self.repo / "intents" / "shop.md").write_text(
            "# Ship the shop\n\n## Map\n### The wave\n- plans/wave.md — The eight orders\n### The window\n"
            "- plans/window.md — The next plan\n  - The card shows a number\n  - A click opens the stages\n")
        (self.repo / "intents" / "more.md").write_text(
            "# More\n\n## Map\n### Next\n- plans/more.md — Not filed\n  - One\n  - Two\n  - Three\n")
        (self.repo / "intents" / "old.md").write_text("# Old\n\n## Map\n### Past\n- plans/wave.md — Counted once\n")
        (self.repo / "intents" / "old.closed").write_text("closed\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "orders and their plan")
        self.idle_tick()  # a real pass stamps STATUS.md; with no login, nothing starts
        (self.repo / "merged.txt").write_text("merged\n")
        self.git("add", "merged.txt")
        self.git("commit", "-qm", "the merge of order 001")
        merge, ceo = self.git("rev-parse", "HEAD"), self.repo / ".ceo"
        mocks = [dict(spin=n, line=line, preview=f"previews/card-{n}.html", finished=True, head=merge)
                 for n, line in ((1, "blue"), (2, "red"))]
        for path, record in {
                "runs/001-merged/result.json": dict(state="done", done_when_exit=0, head=merge, merged=merge),
                "runs/002-picked-mocks/result.json": dict(state="done", head=merge, mocks=mocks, picked=2,
                                                          branch="order/002-picked-mocks", done_when_exit=0),
                "runs/006-failed/result.json": dict(state="failed", done_when_exit=1, reason="its test fails"),
                "waiting/003-waiting.json": dict(title="Waiting", question="Which way?", time=board.now(),
                                                 choices=[{"pick": "cut", "text": "cut"}]),
                "stalls/005-stalled.json": {}}.items():
            (ceo / path).parent.mkdir(parents=True, exist_ok=True)
            slug = Path(path).parent.name if path.startswith("runs/") else Path(path).stem
            (ceo / path).write_text(json.dumps(dict(order=f"orders/{slug}.md", **record)))
        (ceo / "runs" / "008-broken").mkdir(parents=True)
        (ceo / "runs" / "008-broken" / "result.json").write_text('{"order": "orders/008-broken.md", "state": "do')
        (self.repo / "orders" / "007-cut.cut").write_text("cut\n")
        self.git("add", "orders/007-cut.cut")  # the card reads main: a cut counts once committed
        self.git("commit", "-qm", "cut order 007")
        out = self.tmp / "board" / "shop.json"
        out.parent.mkdir()
        done = self.ceo("board", "--name", "shop", "--host", "lab", "--out", str(out))
        self.assertEqual(done.returncode, 0, done.stderr)
        return out

    def test_the_model_holds_each_books_file_as_written_and_nothing_of_the_old_wall(self):
        shop = self.shop()
        folder, found = shop.parent, read(shop)
        # A second CEO, the same project stopped 150 minutes before the page's time, its file reached just now.
        at = datetime.now(timezone.utc)
        del found["staff"]  # as an older kernel writes it
        rows = [dict(row, kind="blocker", act="Add the key", shows=5) if row.get("state") == "waiting" else row for row in found["status"]["rows"]]
        quiet = dict(found, ceo="quiet", last_tick=(at - timedelta(minutes=150)).isoformat(), status=dict(found["status"], rows=rows))
        (folder / "quiet.json").write_text(json.dumps(quiet, ensure_ascii=False))
        got = self.seen(folder, at)
        self.assertEqual([(one["name"], one["online"]) for one in got["ceos"]], [("shop", True), ("quiet", False)])
        self.assertEqual((got["unreadable"], got["feed"]["stale"]), ([], False))
        mine = got["ceos"][0]
        self.assertIsNone(got["ceos"][1]["staff"], "a file that does not say is taken for a project without staff")
        self.assertEqual((mine["bad"], found["unreadable"]), (1, [".ceo/runs/008-broken/result.json"]))
        self.assertEqual(mine["book"], found["book"])
        self.assertEqual([row["slug"] for row in mine["desk"]["asked"]], ["003-waiting"])
        asked = got["ceos"][1]["desk"]["asked"]  # an ask's kind, link and act: each a string, else null
        self.assertEqual([(one["slug"], one["kind"], one["shows"], one["act"]) for one in asked], [("003-waiting", "blocker", None, "Add the key")])
        self.assertEqual(set(got), {"dir", "error", "feed", "ceos", "unreadable", "fleet"})
        self.assertEqual(set(mine), {"name", "file", "host", "tick", "reached", "answered", "age", "online",
                                     "resting", "bad", "book", "busy", "desk", "live", "landed", "staff"})
        self.assertEqual(mine["staff"], [], "a project without staff has none, which its file says")
        self.assertIs(mine["busy"], True, "two open intents are open work")
        self.assertEqual(set(mine["desk"]), {"asked"})
        self.assertEqual(got["fleet"], {"reached": 2, "of": 2})

    def test_a_file_that_is_no_status_file_is_unreadable_and_an_older_kernels_file_still_reads(self):
        shop = self.shop()
        folder, found = shop.parent, read(shop)
        older = json.loads(json.dumps(found))  # a kernel's file before the book: no bells, unreadable or book
        older["ceo"] = "older"
        for key in ("bells", "unreadable", "book"):
            older.pop(key, None)
        (folder / "older.json").write_text(json.dumps(older))
        (folder / "cutoff.json").write_bytes(shop.read_bytes()[:200])
        (folder / "latin.json").write_bytes(b'{"ceo": "latin \xff"}')
        (folder / "other.json").write_text('{"ceo": "other", "status": {}}')
        (folder / ".hidden.json").write_text("{")
        (folder / "notes.txt").write_text("{")
        at = datetime.now(timezone.utc)
        got = self.seen(folder, at)
        self.assertEqual(sorted((one["name"], one["file"]) for one in got["unreadable"]),
                         [("cutoff", "cutoff.json"), ("latin", "latin.json"), ("other", "other.json")])
        self.assertEqual((sum(one["online"] for one in got["ceos"]), len(got["ceos"])), (2, 2))
        mine = next(one for one in got["ceos"] if one["name"] == "older")
        self.assertEqual((mine["bad"], mine["book"]), (0, None))

    def test_a_long_stop_with_no_intent_in_its_book_rests_and_the_head_counts_the_reached_of_the_rest(self):
        shop = self.shop()
        found, at = read(shop), datetime.now(timezone.utc)
        ago = lambda hours: (at - timedelta(hours=hours)).isoformat()
        booked = {**found["book"], "intents": [dict(intent="intents/shop.md", title="Ship the shop", built=0, total=1, state="building")]}
        empty = {**found["book"], "intents": []}
        shop.write_text(json.dumps(dict(found, book=booked)))
        for name, one in dict(far=dict(found, ceo="far", book=booked, time=ago(3), last_tick=ago(3)),
                              halted=dict(found, ceo="halted", book=booked, last_tick=ago(2.5)),
                              bare=dict(found, ceo="bare", book=empty),
                              closed=dict(found, ceo="closed", book=empty, last_tick=ago(25)),
                              nobook=dict(found, ceo="nobook", book=None, last_tick=ago(25)),
                              long=dict(found, ceo="long", book=booked, last_tick=ago(25))).items():
            (shop.parent / f"{name}.json").write_text(json.dumps(one))
        got = self.seen(shop.parent, at)
        mine = {one["name"]: (one["resting"], one["reached"], one["online"]) for one in got["ceos"]}
        self.assertEqual(mine, dict(shop=(False, True, True), far=(False, False, False), bare=(False, True, True),
                                    halted=(False, True, False), long=(False, True, False),
                                    closed=(True, True, False), nobook=(True, True, False)))
        self.assertEqual(got["fleet"], dict(reached=4, of=5))

    def test_a_tick_alive_in_a_long_pass_is_online_by_a_fresh_boolean_awake_and_never_by_a_files_age(self):
        found, gone = read(self.shop()), object()
        at = datetime.now(timezone.utc).replace(microsecond=0)
        ago = lambda minutes: (at - timedelta(minutes=minutes)).isoformat()
        # Each file is written just now, so its own age proves nothing. (last_tick, awake, the board's time, online):
        cases = [(ago(1), False, ago(0), True), (ago(1), gone, ago(0), True), (ago(15), False, ago(0), True),
                 (ago(0), False, ago(0), True), (ago(-1), False, ago(0), True), (ago(-15), False, ago(0), True),
                 (ago(-16), False, ago(0), True), (ago(-1440), False, ago(0), False),
                 (ago(-1440), gone, ago(0), False), (ago(-1440), True, ago(0), True),
                 (ago(-1440), True, ago(16), False),
                 (ago(16), False, ago(0), True), (ago(20), False, ago(0), True), (ago(120), False, ago(0), True),
                 (ago(121), False, ago(0), False), (ago(-120), False, ago(0), True), (ago(-121), False, ago(0), False),
                 (ago(20), True, ago(0), True),
                 (ago(28), True, ago(0), True), (gone, True, ago(0), True), ("soon", True, ago(0), True),
                 (ago(40), True, ago(15), True), (ago(40), True, ago(16), False), (ago(40), True, ago(20), False),
                 (ago(40), True, ago(-60), False), (ago(40), True, gone, False), (ago(40), True, "noon", False),
                 (ago(40), True, 0, False)] + [(ago(minutes), junk, ago(0), minutes == 20) for minutes in (20, 121)
                                              for junk in ("true", 1, "yes", [True], {"on": True}, None)]
        folder, wanted = self.tmp / "long", {}
        folder.mkdir()
        for case in cases:
            name = f"c{len(wanted)}"
            tick, awake, time, _ = case
            status = {key: value for key, value in dict(found["status"], awake=awake).items() if value is not gone}
            one = {key: value for key, value in dict(found, ceo=name, last_tick=tick, time=time, status=status).items()
                   if value is not gone}
            (folder / f"{name}.json").write_text(json.dumps(one))
            wanted[name] = case
        seen = self.seen(folder, at)
        got = {one["name"]: one for one in seen["ceos"]}
        self.assertEqual(sorted(got), sorted(wanted))
        for name, case in wanted.items():
            online, one, reached = case[3], got[name], case[2] in (ago(0), ago(15))  # the board's time within a quarter hour
            self.assertEqual((one["online"], one["reached"]), (online, reached), case)

    def test_the_feed_is_stale_after_a_quarter_hour_without_a_pull_and_when_there_is_no_file(self):
        folder = self.tmp / "board"
        folder.mkdir()
        at = datetime(2026, 11, 4, 8, 31, tzinfo=timezone.utc)
        self.assertEqual(self.seen(folder, at)["feed"], dict(at=None, stale=True))
        path = folder / "lone.json"
        path.write_text("{")
        for minutes, stale in ((15, False), (16, True)):
            stamp = (at - timedelta(minutes=minutes)).timestamp()
            os.utime(path, (stamp, stamp))
            self.assertEqual(self.seen(folder, at)["feed"], dict(at=int(stamp) * 1000, stale=stale), minutes)


if __name__ == "__main__":
    unittest.main()
