"""How old a reading is, from a status file `ceo.py board --name` writes to the wall: every tile says when its file
was read, a reading past RULES.freshMinutes greys its number, and the head says the oldest reading of the CEOs reached.
Scratch projects only: the real board in a subprocess, the app's rules and wall in Node."""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest
from datetime import datetime, timezone
from pathlib import Path

from test_board_on_top import order

KERNEL = Path(__file__).resolve().parent
UI = KERNEL / "app" / "ui"
SHOW = """import {model, howOld, RULES} from %s; import {desk} from %s;
const [feed, now, rules, spans] = JSON.parse(process.argv[1]);
const m = model(feed, now, rules ? {...RULES, ...rules} : RULES), page = desk(m, "", "");
process.stdout.write(JSON.stringify({rules: RULES, fleet: m.fleet, page, head: page.split("</header>")[0], says: spans.map(howOld),
  ceos: Object.fromEntries(m.ceos.map(one => [one.name, {age: one.age, fresh: one.fresh, resting: one.resting,
    card: (page.split(`data-ceo="${one.name}"`)[1] || "").split("</button>")[0]}]))}));"""
SECOND, MINUTE, HOUR, DAY = 1000, 60_000, 3_600_000, 86_400_000


class ReadingAge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """One project's status file, a signed plan of one order still to land, as the real board writes it."""
        if not shutil.which("node"):
            raise AssertionError("the app's rules run in Node")
        tmp = Path(tempfile.mkdtemp()).resolve()
        cls.addClassCleanup(shutil.rmtree, tmp, True)
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_CONFIG_NOSYSTEM": "1", "CEO_HOME": str(tmp / "home"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.invalid",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid", "PYTHONDONTWRITEBYTECODE": "1"}
        repo = tmp / "shop"
        for path, text in {".gitignore": ".ceo/\n", "orders/001-one.md": order("One"),
                           "plans/one.md": "# One\n- orders/001-one.md — It.\n",
                           "intents/live.md": "# Live\n\nOutcome: x.\n\n## Map\n### First\n- plans/one.md — the first\n"}.items():
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text(text)
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "one plan"]):
            subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)
        done = subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "board", "--name", "shop", "--host", "here"],
                              cwd=repo, env=env, capture_output=True, text=True, timeout=600)
        if done.returncode:
            raise AssertionError(done.stderr)
        cls.found = json.loads(done.stdout)
        cls.checked = dict(main=cls.found["main"], live="intents/live.md", stages=1, landed=0, all=1)  # a second count that agrees

    def show(self, ages, rules=None, spans=(), **more):
        """What the rules and the wall make of one file per name, read ages[name] seconds before now (None: no stamp);
        more[name] changes that file's fields, or is its whole text. Each last passed when read, so none is stopped."""
        now, files = int(time.time()), []
        stamp = lambda ago: datetime.fromtimestamp(now - ago, timezone.utc).isoformat()
        for name, ago in ages.items():
            if isinstance(more.get(name), str):
                files.append(dict(name=f"{name}.json", modified=now, text=more[name]))
                continue
            one = {**self.found, "ceo": name, "time": None if ago is None else stamp(ago),
                   "last_tick": stamp(ago or 0), "check": {**self.checked, "at": stamp(ago or 0)},
                   **{key: value(stamp) if callable(value) else value for key, value in more.get(name, {}).items()}}
            files.append(dict(name=f"{name}.json", modified=now, text=json.dumps(one)))
        code = SHOW % tuple(json.dumps((UI / name).as_uri()) for name in ("model.js", "wall.js"))
        done = subprocess.run(["node", "--input-type=module", "-e", code, "--",
                               json.dumps([dict(dir="", files=files), now * 1000, rules, list(spans)])],
                              capture_output=True, text=True, timeout=60, env={**os.environ, "TZ": "UTC"})
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def share(self, card):
        return re.search(r'<span class="n" data-share data-look="(\w+)">', card)[1]

    def said(self, card):
        fresh, says = re.search(r'data-age="(\w+)">.*?<span>(.*?)</span>', card).groups()
        return fresh, says

    def test_a_card_says_how_old_its_reading_is_and_only_one_past_the_line_greys_its_number(self):
        seen = self.show(dict(fresh=240, edge=600, past=601, ageing=720, last=900, lost=901, ahead=-120))
        self.assertEqual(seen["rules"]["freshMinutes"], 10)
        wanted = dict(fresh=("fresh", "<b>Fresh</b> · read 4 min ago", 240), edge=("fresh", "<b>Fresh</b> · read 10 min ago", 600),
                      past=("ageing", "<b>Ageing</b> · read 10 min ago", 601), ageing=("ageing", "<b>Ageing</b> · read 12 min ago", 720),
                      last=("ageing", "<b>Ageing</b> · read 15 min ago", 900), ahead=("fresh", "<b>Fresh</b> · read 0 s ago", 0))
        for name, (fresh, says, age) in wanted.items():
            with self.subTest(name):
                one = seen["ceos"][name]
                self.assertEqual((one["fresh"], one["age"]), (fresh, age * SECOND))
                self.assertEqual(self.share(one["card"]), fresh)
                self.assertEqual(self.said(one["card"]), (fresh, says))
        lost = seen["ceos"]["lost"]
        self.assertEqual((lost["fresh"], lost["age"], self.share(lost["card"])), ("lost", 901 * SECOND, "lost"))
        self.assertRegex(self.said(lost["card"])[1], r"^<b>Not reached</b> · since \d+ \w+, \d\d:\d\d$")

    def test_a_ceo_that_never_answered_says_so_and_a_tile_with_no_plan_says_its_age(self):
        seen = self.show(dict(never=None, bare=720), bare=dict(maps=[]))
        never, bare = seen["ceos"]["never"], seen["ceos"]["bare"]
        self.assertEqual((never["age"], never["fresh"], self.said(never["card"])), (None, "lost", ("lost", "<b>Not reached</b> · never answered")))
        self.assertIn("data-no-plan", bare["card"])
        self.assertIn("No signed plan, so no number", bare["card"])
        self.assertNotIn("data-share", bare["card"])
        self.assertEqual(self.said(bare["card"]), ("ageing", "<b>Ageing</b> · read 12 min ago"))

    def test_a_tile_of_an_unreadable_file_says_how_old_its_reading_is(self):
        # A file that cannot be parsed says no time, not even that its CEO never answered; a second file of one CEO has its own.
        seen = self.show(dict(one=240, torn=0, twin=720, late=1200, never=None), torn="{", twin=dict(ceo="one"),
                         late=dict(ceo="one"), never=dict(ceo="one"))
        chips = dict(re.findall(r'data-ceo="(\w+)" data-unreadable>(.*?)</article>', re.sub(r"\s+", " ", seen["page"])))
        self.assertEqual(sorted(chips), ["late", "never", "torn", "twin"])
        for name, want in dict(torn=("lost", "<b>Not reached</b> · last answer unknown"), twin=("ageing", "<b>Ageing</b> · read 12 min ago"),
                               never=("lost", "<b>Not reached</b> · never answered")).items():
            self.assertEqual(self.said(chips[name]), want, name)
        self.assertRegex(chips["late"], r'>Unreadable · .* data-age="lost">.*<b>Not reached</b> · since \d+ \w+, \d\d:\d\d<')
        self.assertEqual((seen["fleet"]["oldest"], list(seen["ceos"])), (4 * MINUTE, ["one"]))

    def test_the_head_says_the_oldest_reading_of_the_ceos_reached_and_not_resting(self):
        rests = dict(maps=[], last_tick=lambda stamp: stamp(25 * 3600))
        seen = self.show(dict(fresh=240, ageing=720, lost=1200, rests=840), rests=rests)
        self.assertTrue(seen["ceos"]["rests"]["resting"])
        self.assertEqual(seen["fleet"]["oldest"], 12 * MINUTE)
        self.assertIn("<span data-oldest>oldest reading 12 min</span> · 2 of 3 reached</span>", seen["head"])
        seen = self.show(dict(now=0))  # an age of nothing is still an age
        self.assertEqual(seen["fleet"]["oldest"], 0)
        self.assertIn("oldest reading 0 s", seen["head"])
        for ages in (dict(lost=1200), dict(never=None), {}):
            seen = self.show(ages)
            self.assertIsNone(seen["fleet"]["oldest"])
            self.assertNotIn("data-oldest", seen["head"])

    def test_an_ageing_reading_changes_no_count(self):
        counts = [self.show(dict(one=ago))["fleet"] for ago in (240, 720)]
        self.assertEqual([one.pop("oldest") for one in counts], [4 * MINUTE, 12 * MINUTE])
        self.assertEqual([one.pop("look") for one in counts], ["fresh", "ageing"])
        self.assertEqual(counts[0], counts[1])

    def test_the_line_is_the_rulebooks(self):
        for line, fresh in ((15, "fresh"), (12, "fresh"), (11, "ageing")):
            one = self.show(dict(one=720), rules=dict(freshMinutes=line))["ceos"]["one"]
            self.assertEqual((one["fresh"], self.share(one["card"])), (fresh, fresh), line)

    def test_an_age_is_said_in_seconds_minutes_hours_then_days(self):
        wanted = {0: "0 s", 89_999: "89 s", 90 * SECOND: "1 min", HOUR - 1: "59 min", HOUR: "1 h", 2 * DAY - 1: "47 h",
                  2 * DAY: "2 days", 5 * DAY: "5 days"}
        self.assertEqual(self.show({}, spans=wanted)["says"], list(wanted.values()))

    def test_an_ageing_number_is_grey_over_an_amber_line(self):
        [rule] = re.findall(r'\.n\[data-look="ageing"\]\s*\{([^}]*)\}', (UI / "wall.css").read_text())
        self.assertIn("color: var(--ink-3)", rule)
        self.assertIn("border-bottom: 3px solid var(--late)", rule)


if __name__ == "__main__":
    unittest.main()
