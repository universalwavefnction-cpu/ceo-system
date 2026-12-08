"""A CEO the desk could not reach is grey and says when it last answered; one it reached whose tick is not running is red
and says Stopped. The status file's own `time` decides, in the app's model (app/ui/model.js, run by Node): never the
age of the file, and never the tick alone. One online only because its tick holds the machine awake says Pass running,
since the last pass that finished began, and is never green: on the desk's model, its Number wall and its menu bar."""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from test_app import MODEL
from test_board import AT, order, row, status
from test_menubar import drawn, menubar

NODE = shutil.which("node")
RUN = ("import {model, clock, day} from %s; let text = ''; process.stdin.on('data', part => { text += part; })"
       ".on('end', () => process.stdout.write(JSON.stringify({model: model(JSON.parse(text), %d), clock: clock(%d), "
       "day: day(%d)})));")
# The Number wall wall.js draws of the model, from the same feed at the same time.
WALL = ("import {model} from %s; import {desk} from %s; let text = ''; process.stdin.on('data', part => { text += part; })"
        ".on('end', () => process.stdout.write(desk(model(JSON.parse(text), %d), '', '')));")
STOPPED_WORDS = {"stopped", "stop", "pass", "tick", "offline"}  # what no grey card may say
ANSWER_WORDS = {"answer", "answered", "reached"}  # what no red one may say
# (name, minutes since the board's time, minutes since the last tick, awake): the edges of a quarter hour either way.
EDGES = [("fresh", 1, 1, False), ("m14", 14, 14, False), ("m15", 15, 15, False), ("m16", 16, 1, False),
         ("nostamp", None, 1, False), ("ahead", -60, 1, False), ("ahead15", -15, 1, False), ("ahead16", -16, 1, False),
         ("stopped", 10, 16, False), ("neverticked", 1, None, False), ("longpass", 1, 20, True),
         ("longpass-old", 16, 20, True)]
REACHED = {"fresh", "m14", "m15", "stopped", "neverticked", "longpass", "ahead15"}
STOPPED = {"stopped", "neverticked"}


def ago(minutes):
    return (AT - timedelta(minutes=minutes)).isoformat()


def made(name, host, stamp=1, tick=1, awake=False, ask=True):
    """A status file whose board time and last tick are that many minutes before the page's time, None leaving the time
    out or the tick never stamped, with one order and, unless ask is false, one question waiting for the owner."""
    rows = [row("010-x", "waiting", question="Which way?")] if ask else []
    one = status(name, host, [order("010")], rows, tick=None if tick is None else ago(tick))
    one["status"]["awake"] = awake
    one.update(maps=[], bells=[], unreadable=[], proof=[])
    if stamp is None:
        del one["time"]
    else:
        one["time"] = ago(stamp)
    return one


def fed(files):
    """files as feed.rs gives the board folder, each just written."""
    return dict(dir="/board", files=[dict(name=f"{one['ceo']}.json", modified=int(AT.timestamp()), text=json.dumps(one))
                                     for one in files])


@unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
class Model(unittest.TestCase):
    def seen(self, files, answered):
        """What model.js makes of files at the page's time, and the day and clock it says of `answered` minutes ago."""
        ms = int((AT - timedelta(minutes=answered)).timestamp() * 1000)
        script = RUN % (json.dumps(MODEL.as_uri()), int(AT.timestamp() * 1000), ms, ms)
        done = subprocess.run([NODE, "--input-type=module", "-e", script], input=json.dumps(fed(files)),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_ceo_is_grey_when_not_reached_and_red_stopped_only_when_reached_and_not_ticking(self):
        out = self.seen([made(name, "Mac", stamp, tick, awake) for name, stamp, tick, awake in EDGES], 120)
        for one in out["model"]["ceos"]:
            name, stands = one["name"], one["standing"]
            self.assertEqual(one["reached"], name in REACHED, name)
            if name in REACHED:
                self.assertEqual((stands["colour"], stands["word"]) == ("red", "Stopped"), name in STOPPED, (name, stands))
            else:
                self.assertEqual((stands["colour"], stands["word"], one["online"]), ("grey", "No answer", False), name)
        cards = {one["name"]: one for one in out["model"]["ceos"]}
        self.assertEqual((cards["longpass"]["online"], cards["longpass-old"]["online"]), (True, False))  # awake needs it
        self.assertEqual((cards["nostamp"]["answered"], cards["nostamp"]["standing"]["why"]), (None, "it has never answered"))

    def test_a_grey_card_says_when_it_last_answered_and_never_the_words_of_a_red_one(self):
        out = self.seen([made("gone", "Mac", stamp=120), made("stopped", "Mac", tick=120)], 120)
        cards = {one["name"]: one for one in out["model"]["ceos"]}
        self.assertEqual(cards["gone"]["standing"], dict(colour="grey", word="No answer",
                                                         why=f"last answered {out['day']}, {out['clock']}"))
        self.assertEqual(cards["gone"]["answered"], int((AT - timedelta(minutes=120)).timestamp() * 1000))
        for one in cards.values():
            said = set(re.findall(r"[a-z]+", f"{one['standing']['word']} {one['standing']['why']}".lower()))
            if one["standing"]["colour"] == "grey":
                self.assertFalse(said & STOPPED_WORDS, said)
            else:
                self.assertEqual((one["standing"]["word"], said & ANSWER_WORDS), ("Stopped", set()), said)

    def test_pass_running_comes_after_stopped_and_before_every_other_standing_and_changes_nothing_else(self):
        # "busy" would be each later standing in turn: its login spent, an order held, a question owed, an agent at work.
        busy = made("busy", "Mac", tick=40, awake=True)
        busy["spent"] = dict(at="x", back="5pm")
        busy["wave"]["orders"] += [dict(order("011"), stalled=True)]
        busy["status"]["agents"] = [dict(role="worker", slug="010-x", started=ago(3))]
        busy["status"]["rows"][0]["state"] = "running"
        busy["status"]["rows"].append(row("012-y", "waiting", question="Which way?"))
        quiet = made("quiet", "Mac", tick=40, awake=True, ask=False)  # nothing moved: it would read "Slow"
        files = [busy, quiet, made("asks", "Mac", tick=40, awake=True),
                 made("first", "Mac", tick=None, awake=True, ask=False),
                 made("m15", "Mac", tick=15, awake=True), made("m16", "Mac", tick=16, awake=True),
                 made("ahead16", "Mac", tick=-16, awake=True), made("fresh", "Mac", tick=2, awake=True),
                 made("stopped", "Mac", tick=40), made("gone", "Mac", stamp=120, tick=130, awake=True)]
        out = self.seen(files, 40)
        cards = {one["name"]: one for one in out["model"]["ceos"]}
        since = dict(colour="yellow", word="Pass running", why=f"since {out['day']}, {out['clock']}")
        for name in ("busy", "quiet", "asks"):
            self.assertEqual(cards[name]["standing"], since, name)
        self.assertEqual(cards["first"]["standing"], dict(colour="yellow", word="Pass running",
                                                          why="no pass has finished yet"))
        words = {name: cards[name]["standing"]["word"] for name in ("m15", "m16", "ahead16", "fresh", "stopped", "gone")}
        self.assertEqual(words, dict(m15="Waiting on you", m16="Pass running", ahead16="Pass running",
                                     fresh="Waiting on you", stopped="Stopped", gone="No answer"))
        one = cards["busy"]
        self.assertEqual((one["online"], one["working"], one["look"], one["doing"], [each["status"] for each in one["orders"]]),
                         (True, True, "spent", ["building order 010 · 3 min"], ["Building", "Held"]))

    def test_pass_running_is_said_with_its_why_by_the_number_wall_and_the_menu_bar(self):
        planned = made("planned", "Mac", tick=40, awake=True)
        planned["maps"] = [dict(open=True, stages=[dict(proven="none", orders=[dict(state="queued")])])]
        files = [planned, made("bare", "Mac", tick=40, awake=True), made("fresh", "Mac", tick=2, awake=True)]
        out = self.seen(files, 40)
        since = f"since {out['day']}, {out['clock']}"
        script = WALL % (json.dumps(MODEL.as_uri()), json.dumps(MODEL.with_name("wall.js").as_uri()),
                         int(AT.timestamp() * 1000))
        done = subprocess.run([NODE, "--input-type=module", "-e", script], input=json.dumps(fed(files)),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        tiles = dict(re.findall(r'<button class="tile" data-ceo="([^"]+)".*?>(.*?)</button>', done.stdout, re.S))
        said = f'data-standing="Pass running"><i class="dot yellow"></i><span><b>Pass running</b> · {since}<'
        self.assertEqual({name: said in body for name, body in tiles.items()},
                         dict(planned=True, bare=True, fresh=False))
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "board").mkdir()
            for one in files:
                (home / "board" / f"{one['ceo']}.json").write_text(json.dumps(one))
            with mock.patch.object(menubar.time, "time", return_value=AT.timestamp()):
                lines = drawn(menubar, home)
        # A tile says the standing with its why; a pill, with no room for it, says the word alone.
        for name, said in (("planned", f"pass running · {since}"), ("bare", "bare · pass running"), ("fresh", None)):
            [line] = [line for line in lines if re.search(rf"\b{name}\b", line)]
            self.assertEqual(said in line if said else "pass running" not in line, True, line)


if __name__ == "__main__":
    unittest.main()
