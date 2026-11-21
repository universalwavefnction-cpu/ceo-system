"""A CEO the desk could not reach is grey and says when it last answered; one it reached whose tick is not running is red
and says Stopped. The status file's own `time` decides, in the app's model (app/ui/model.js, run by Node): never the
age of the file, and never the tick alone."""
import json
import re
import shutil
import subprocess
import unittest
from datetime import timedelta

from test_app import MODEL
from test_board import AT, order, row, status

NODE = shutil.which("node")
RUN = ("import {model, clock, day} from %s; let text = ''; process.stdin.on('data', part => { text += part; })"
       ".on('end', () => process.stdout.write(JSON.stringify({model: model(JSON.parse(text), %d), clock: clock(%d), "
       "day: day(%d)})));")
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


@unittest.skipUnless(NODE, "node is not installed, and the app's rules run in it")
class Model(unittest.TestCase):
    def seen(self, files, answered):
        """What model.js makes of files at the page's time, and the day and clock it says of `answered` minutes ago."""
        feed = dict(dir="/board", files=[dict(name=f"{one['ceo']}.json", modified=int(AT.timestamp()), text=json.dumps(one))
                                         for one in files])
        ms = int((AT - timedelta(minutes=answered)).timestamp() * 1000)
        script = RUN % (json.dumps(MODEL.as_uri()), int(AT.timestamp() * 1000), ms, ms)
        done = subprocess.run([NODE, "--input-type=module", "-e", script], input=json.dumps(feed),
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


if __name__ == "__main__":
    unittest.main()
