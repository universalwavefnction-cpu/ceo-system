"""The CEO app's rules (app/ui/model.js), run by Node on the status file `ceo.py board --name` writes from a project
carried by the real tick: each order's Status word is its file's, a wave order without `merged` is not
merged, and a file the desk cannot read is listed as unreadable, never dropped. No network, no orders/ folder."""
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

    def test_every_order_shows_its_status_word_and_the_model_holds_only_what_a_screen_draws(self):
        shop = self.shop()
        folder, found = shop.parent, read(shop)
        # A second CEO, the same project stopped 20 minutes before the page's time, its file reached just now.
        at = datetime.now(timezone.utc)
        quiet = dict(found, ceo="quiet", last_tick=(at - timedelta(minutes=20)).isoformat())
        (folder / "quiet.json").write_text(json.dumps(quiet, ensure_ascii=False))
        got = self.seen(folder, at)
        self.assertEqual([(one["name"], one["online"]) for one in got["ceos"]], [("shop", True), ("quiet", False)])
        self.assertEqual((got["unreadable"], got["feed"]["stale"]), ([], False))
        # Each order's Status word, by the file's own keys: the failed run's row needs attention, so held.
        mine = {order["number"]: order["status"] for order in got["ceos"][0]["orders"]}
        self.assertEqual(mine, {"001": "Merged", "002": "Picked", "003": "Needs you", "004": "Queued", "005": "Held",
                                "006": "Held", "007": "Cut", "008": "Queued"})
        self.assertEqual((got["ceos"][0]["bad"], got["ceos"][0]["desk"]["held"]), (len(found["unreadable"]), 2))
        self.assertEqual(found["unreadable"], [".ceo/runs/008-broken/result.json"])
        # The quiet CEO has no working lamp, whatever its file says.
        self.assertEqual((got["ceos"][1]["online"], got["ceos"][1]["working"]), (False, False))
        # Only what the desk, the plan sheet and the menu bar draw: the old room's rules are gone.
        self.assertEqual(set(got), {"dir", "error", "feed", "ceos", "unreadable", "drawers", "fleet", "jobs"})
        self.assertFalse({"counts", "plans"} & set(got["ceos"][0]), sorted(got["ceos"][0]))
        self.assertFalse({"dial", "last", "flight"} & set(got["ceos"][0]["desk"]), sorted(got["ceos"][0]["desk"]))
        self.assertEqual(set(got["ceos"][0]["orders"][0]),
                         {"number", "title", "latest", "status", "question", "since", "merged_at"})

    def test_an_order_without_merged_is_not_merged_and_a_bad_file_is_unreadable_and_counted(self):
        shop = self.shop()
        folder, found = shop.parent, read(shop)
        older = json.loads(json.dumps(found))  # a kernel's file before order 201: no stage, picked or unreadable
        older["ceo"] = "older"
        for key in ("bells", "unreadable"):
            older.pop(key, None)
        for order in older["wave"]["orders"]:
            order.pop("stage")
            order.pop("picked")
        merged = next(order for order in older["wave"]["orders"] if order["merged"])
        del merged["merged"]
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
        self.assertEqual((len(mine["orders"]), mine["bad"]), (len(found["wave"]["orders"]), 0))
        gone = next(order for order in mine["orders"] if order["number"] == merged["number"])
        self.assertNotEqual(gone["status"], "Merged")
        # With no stage, the word is unknown, never green; a picked order is no longer told apart.
        queued = next(order for order in mine["orders"] if order["number"] == "004")
        self.assertEqual(queued["status"], "Unknown")

    def test_each_ceos_map_is_the_percentage_of_its_live_intents_orders_landed_and_every_order_by_stage(self):
        shop = self.shop()
        found = read(shop)
        (shop.parent / "older.json").write_text(json.dumps({k: v for k, v in dict(found, ceo="older").items()
                                                            if k != "maps"}))
        got = {one["name"]: one["map"] for one in self.seen(shop.parent, datetime.now(timezone.utc))["ceos"]}
        self.assertIsNone(got["older"])  # an older kernel's file has no maps, so no number
        opened = [one for one in found["maps"] if one["open"]]
        self.assertEqual([one["intent"] for one in found["maps"]], ["intents/more.md", "intents/shop.md", "intents/old.md"])
        orders = [row for one in opened for stage in one["stages"] for row in stage["orders"]]
        need = [row for row in opened[1]["stages"][0]["orders"] + opened[1]["stages"][1]["orders"] if row["state"] != "cut"]
        landed = sum(row["state"] == "landed" for row in need)
        # 2 of 9, 22 and not 23: the merged order and the picked one (the kernel lands both), with the cut one out, the
        # stalled, failed and unmerged ones not landed, and the two needs of its plan not yet filed counted, of the live
        # intent alone, which holds the running stage; the next open intent's three and the closed intent, which names the
        # wave too, count none.
        self.assertEqual((len(orders), len(need), landed), (13, 9, 2))
        mine = got["shop"]
        self.assertEqual((mine["percent"], mine["landed"], mine["all"], mine["live"]), (22, 2, 9, "intents/shop.md"))
        self.assertEqual(([one["live"] for one in mine["intents"]], mine["finished"], mine["unsized"]), ([False, True], [], 0))
        self.assertEqual([(one["title"], [(stage["title"], stage["state"], len(stage["orders"]))
                                         for stage in one["stages"]]) for one in mine["intents"]],
                         [("More", [("Next", "ahead", 3)]),
                          ("Ship the shop", [("The wave", "running", 8), ("The window", "ahead", 2)])])
        shown = [order for one in mine["intents"] for stage in one["stages"] for order in stage["orders"]]
        merges = [order.pop("merged_at") for order in shown]  # the merge's time, only the merged order's
        self.assertEqual([at is not None for at in merges], [row["merged_at"] is not None for row in orders])
        self.assertEqual(sum(at is not None for at in merges), 1)
        self.assertEqual(shown, [dict(number=row["number"] or "", title=row["title"], state=row["state"],
                                      plan=row["plan"]) for row in orders])
        self.assertEqual(sorted({order["state"] for order in shown}),
                         ["cut", "held", "landed", "not filed", "queued"])
        self.assertEqual([(order["number"], order["title"], order["state"]) for order in shown[:1] + shown[-1:]],
                         [("", "One", "not filed"), ("", "A click opens the stages", "not filed")])
        # Built apart from proven: each stage's orders landed of those it needs; no stage draws a proof line, so none is
        # proven, however many landed; a file written before stages carried their proof says unknown.
        self.assertEqual([(stage["title"], stage["built"], stage["proven"], stage["proof"]) for one in mine["intents"]
                          for stage in one["stages"]], [("Next", dict(landed=0, all=3), "none", []),
                         ("The wave", dict(landed=2, all=7), "none", []), ("The window", dict(landed=0, all=2), "none", [])])
        for one in found["maps"]:
            for stage in one["stages"]:
                stage.pop("proof"), stage.pop("proven")
        (shop.parent / "older.json").write_text(json.dumps(dict(found, ceo="older")))
        older = {one["name"]: one["map"] for one in self.seen(shop.parent, datetime.now(timezone.utc))["ceos"]}["older"]
        self.assertEqual({stage["proven"] for one in older["intents"] for stage in one["stages"]}, {"unknown"})

    def test_an_intents_words_part_at_blank_lines_and_keyed_lines_and_a_wrapped_line_joins_its_own(self):
        shop = self.shop()
        found = read(shop)
        self.assertEqual([one["words"] for one in found["maps"]], ["", "", ""])  # its intents hold no words above their map
        found["maps"][1]["words"] = ("Signed today.\n\nProblem: sales are lost.\nReframing: maybe the shop\n  cannot be paid."
                                     "\nOutcome: the shop\n  takes payments.\r\nWhy: asked twice.\n"
                                     "Cut: nothing.\n\nHis picks: blue.")
        shop.write_text(json.dumps(found))
        [mine] = self.seen(shop.parent, datetime.now(timezone.utc))["ceos"]
        got = {one["path"]: one["words"] for one in mine["map"]["intents"]}
        self.assertEqual(got, {"intents/more.md": [], "intents/shop.md": [
            dict(key="", text="Signed today."), dict(key="Problem", text="sales are lost."),
            dict(key="Reframing", text="maybe the shop cannot be paid."), dict(key="Outcome", text="the shop takes payments."),
            dict(key="Why", text="asked twice."), dict(key="Cut", text="nothing."), dict(key="", text="His picks: blue.")]})

    def test_a_long_stop_with_no_map_rests_and_the_desks_head_pools_the_reached_plans_of_the_rest(self):
        shop = self.shop()
        found, at = read(shop), datetime.now(timezone.utc)
        ago = lambda hours: (at - timedelta(hours=hours)).isoformat()
        halted = json.loads(json.dumps(dict(found, ceo="halted", last_tick=ago(2))))
        for stage in halted["maps"][1]["stages"]:  # 2 of its 3 stages proven: 66, rounded down
            stage["proven"] = "passed"
        for name, one in dict(far=dict(found, ceo="far", time=ago(3), last_tick=ago(3)), halted=halted, bare=dict(found, ceo="bare", maps=[]),
                              closed=dict(found, ceo="closed", maps=[], last_tick=ago(25)), long=dict(found, ceo="long", last_tick=ago(25))).items():
            (shop.parent / f"{name}.json").write_text(json.dumps(one))
        got = self.seen(shop.parent, at)
        mine = {one["name"]: (one["resting"], one["standing"]["word"], one["map"] and one["map"]["proven"]) for one in got["ceos"]}
        none = dict(passed=0, stages=3, percent=0)
        self.assertEqual(mine, dict(shop=(False, "A check failed", none), far=(False, "No answer", none), bare=(False, "A check failed", None),
                                    halted=(False, "Stopped", dict(passed=2, stages=3, percent=66)), long=(False, "Stopped", none),
                                    closed=(True, "Stopped", None)))
        # Of the five not resting, the four reached; their three live intents pooled, 6 of 27 landed (22, rounded down), and
        # their three plans' 2 of 9 stages proven (22), and every question but the closed one's.
        self.assertEqual(got["fleet"].pop("oldest"), max(one["age"] for one in got["ceos"] if one["reached"] and not one["resting"]))
        self.assertEqual(got["fleet"], dict(plans=3, landed=6, all=27, percent=22, proven=dict(passed=2, stages=9, percent=22),
                                            work=0, asks=5, top=0, reached=4, of=5, look="stopped", left=["far"],
                                            unvouched=[dict(name=name, look=look) for name, look in (
                                                ("halted", "stopped"), ("long", "stopped"), ("shop", "unchecked"))]))

    def test_the_estimate_is_the_live_intents_orders_left_over_this_machines_week_and_none_under_2(self):
        shop = self.shop()
        found, at = read(shop), datetime.now(timezone.utc)
        now, day = int(at.timestamp() * 1000), 86_400_000
        ago = lambda days: (at - timedelta(days=days)).isoformat()
        landed = [row for one in found["maps"] if one["open"] for stage in one["stages"] for row in stage["orders"] if row["state"] == "landed"]
        self.assertEqual(len(landed), 2)  # of the live intent's 9 needed, so 7 left: 5 in The wave (current), 2 in The window

        def estimate(merged, *days):
            for row, one in zip(landed, days):
                row["merged_at"] = one if one is None else ago(one)
            found["pace"] = dict(host="kernel-build", merged_7d=merged)
            shop.write_text(json.dumps(found))
            [mine] = self.seen(shop.parent, at)["ceos"]
            return mine["map"]["estimate"], [stage.get("due") for one in mine["map"]["intents"] for stage in one["stages"]]
        got, dues = estimate(2, 1, 2)  # 2 merged here: from ⌈7·7/2⌉ = 25 days to ⌈7·7/(0.65·2)⌉ = 38; The wave, 5 left: 18 to 27
        self.assertEqual((got["state"], got["from"], got["to"], got["left"], got["perDay"]), ("dated", now + 25 * day, now + 38 * day, 7, 2 / 7))
        self.assertEqual((got["stage"]["title"], got["stage"]["left"], got["stage"]["from"], got["stage"]["to"]),
                         ("The wave", 5, now + 18 * day, now + 27 * day))
        self.assertEqual(got["how"], "An estimate: 7 orders left in this intent ÷ 0.3 merged a day on kernel-build over the last 7 days.")
        self.assertEqual(dues, [None, None, None])  # no stage carries a date of its own
        self.assertEqual(got["says"], f"done {got['days']}")
        self.assertFalse({"at", "slip", "slips", "finish", "pace"} & set(got), sorted(got))
        got, _ = estimate(2, None, None)  # landed by hand, no merge time: the board's pace alone dates it
        self.assertEqual(got["state"], "dated")
        for days in ((6.9, 6.9), (1, 8), (1, None), (1, -1)):  # the rows' own merge times never make a pace: 1 merged here
            got, dues = estimate(1, *days)
            self.assertEqual((got["state"], got["from"], got["to"], got["says"], got["why"], got["stage"]["from"], dues),
                             ("none", None, None, "No estimate yet", "fewer than 2 orders merged on kernel-build in the last 7 days",
                              None, [None, None, None]), days)
        for one in found["maps"]:  # every order landed: nothing left to date
            for stage in one["stages"]:
                for row in stage["orders"]:
                    row["state"] = "landed" if row["state"] != "cut" else "cut"
        landed = landed[:2]
        got, _ = estimate(2, 1, 2)
        self.assertEqual((got["state"], got["says"]), ("landed", "All landed"))
        self.assertNotIn("finish", self.seen(shop.parent, at)["fleet"])  # the head draws no finish

    def test_a_map_field_that_is_no_text_is_empty_and_never_aborts_the_whole_page(self):
        shop = self.shop()
        found = read(shop)
        order = found["maps"][1]["stages"][0]["orders"][0]
        # {"toString": null} makes JavaScript's String() throw; a number is still its digits, an array or object empty.
        order["title"], order["number"], order["plan"] = {"toString": None}, 7, ["a", {"toString": None}]
        order["merged_at"] = {"toString": None}  # no time, so no merge in the estimate's pace
        found["maps"][1]["title"] = {"toString": None}
        shop.write_text(json.dumps(found))
        mine = self.seen(shop.parent, datetime.now(timezone.utc))["ceos"][0]["map"]
        shown = mine["intents"][1]
        self.assertEqual(shown["title"], "intents/shop.md")  # the intent's own path stands in for a title that is no text
        self.assertEqual(shown["stages"][0]["orders"][0], dict(number="7", title="7", state=order["state"], plan="",
                                                                   merged_at=None))
        self.assertEqual((mine["percent"], mine["all"]), (22, 9))

    def test_a_tick_alive_in_a_long_pass_is_online_by_a_fresh_boolean_awake_and_never_by_a_files_age(self):
        found, gone = read(self.shop()), object()
        at = datetime.now(timezone.utc).replace(microsecond=0)
        ago = lambda minutes: (at - timedelta(minutes=minutes)).isoformat()
        worker = dict(role="worker", slug="004-queued", started=ago(12))
        # Each file is written just now, so its own age proves nothing. (last_tick, awake, the board's time, online):
        cases = [(ago(1), False, ago(0), True), (ago(1), gone, ago(0), True), (ago(15), False, ago(0), True),
                 (ago(0), False, ago(0), True), (ago(-1), False, ago(0), True), (ago(-15), False, ago(0), True),
                 (ago(-16), False, ago(0), False), (ago(-1440), False, ago(0), False),
                 (ago(-1440), gone, ago(0), False), (ago(-1440), True, ago(0), True),
                 (ago(-1440), True, ago(16), False),
                 (ago(16), False, ago(0), False), (ago(20), False, ago(0), False), (ago(20), True, ago(0), True),
                 (ago(28), True, ago(0), True), (gone, True, ago(0), True), ("soon", True, ago(0), True),
                 (ago(40), True, ago(15), True), (ago(40), True, ago(16), False), (ago(40), True, ago(20), False),
                 (ago(40), True, ago(-60), False), (ago(40), True, gone, False), (ago(40), True, "noon", False),
                 (ago(40), True, 0, False)] + [(ago(20), junk, ago(0), False)
                                              for junk in ("true", 1, "yes", [True], {"on": True}, None)]
        folder, wanted = self.tmp / "long", {}
        folder.mkdir()
        for case in cases:
            for agents in ([], [worker]):  # a long pass with no model agent, and one with an agent on order 004
                name = f"c{len(wanted)}"
                tick, awake, time, _ = case
                status = {key: value for key, value in dict(found["status"], awake=awake, agents=agents).items()
                          if value is not gone}
                one = {key: value for key, value in dict(found, ceo=name, last_tick=tick, time=time, status=status).items()
                       if value is not gone}
                (folder / f"{name}.json").write_text(json.dumps(one))
                wanted[name] = (case, bool(agents))
        seen = self.seen(folder, at)
        got = {one["name"]: one for one in seen["ceos"]}
        self.assertEqual(sorted(got), sorted(wanted))
        for name, (case, agent) in wanted.items():
            online, one, reached = case[3], got[name], case[2] in (ago(0), ago(15))  # the board's time within a quarter hour
            order = next(each for each in one["orders"] if each["number"] == "004")
            lit = online and agent  # only an online CEO's agent marks its order and lights the working lamp
            self.assertEqual((one["online"], one["working"], one["standing"]["word"] == "Stopped",
                              one["standing"]["word"] == "No answer", order["status"]),
                             (online, lit, reached and not online, not reached, "Building" if lit else "Queued"), (case, agent))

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

    def test_a_thumb_is_one_line_of_five_keys_its_time_to_the_second_and_its_card_the_models_row(self):
        at, note = datetime(2026, 11, 16, 9, 5, 7, 750000, tzinfo=timezone.utc), 'cut, "two"\n«three»'
        js = ("import {model, thumbLine} from %s; const [feed, now, cases] = JSON.parse(process.argv[1]);"
              " const one = model(feed, now).ceos[0];"
              " process.stdout.write(JSON.stringify([one, cases.map(([thumb, note]) => thumbLine(one, thumb, note, now))]));")
        cases = [["up", "dropped"], ["down", note], ["down", ""]]
        done = subprocess.run([NODE, "--input-type=module", "-e", js % json.dumps(MODEL.as_uri()), json.dumps(
            [feed(self.shop().parent), int(at.timestamp() * 1000), cases])], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        row, lines = json.loads(done.stdout)
        for line, (thumb, typed) in zip(lines, cases):
            self.assertNotIn("\n", line)
            self.assertEqual(json.loads(line), dict(time="2026-11-16T09:05:07+00:00", ceo="shop", thumb=thumb,
                                                    note=typed if thumb == "down" else "", card=row))


if __name__ == "__main__":
    unittest.main()
