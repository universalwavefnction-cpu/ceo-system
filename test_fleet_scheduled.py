"""The job's own pass (`tools/fleet.py pull --scheduled`): a project where nothing moved builds no board and stays fresh, a
push or a tick shows on the next pass, and a host that does not answer is asked once. And the page's poll (app/ui/view.js),
in Node: nothing is drawn anew until a read says something else, or its ages are old. Run as test_fleet.py runs the pull."""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_fleet
from tools import fleet

ROOT, NODE = Path(__file__).resolve().parent, shutil.which("node")
UTC_DAY = "date -u +%F"


class Scheduled(test_fleet.Fleet):
    def setUp(self):
        super().setUp()
        self.boards, self.fetches, tools = self.tmp / "boards", self.tmp / "fetches", self.tmp / "bin"
        # The python every entry names writes down each board it builds; the git first on PATH, each fetch.
        self.python = self.fake("python", f'case " $* " in *"/ceo.py board "*) pwd >> "{self.boards}";; esac\nexec "{sys.executable}" "$@"')
        (tools / "git").write_text(f'#!/bin/sh\ncase " $* " in *" fetch "*) pwd >> "{self.fetches}";; esac\n'
                                   f'exec "{shutil.which("git")}" "$@"\n')
        (tools / "git").chmod(0o755)

    def far(self, name, ssh="blog.example.com", **more):
        return dict(name=name, host="server", ssh=ssh, folder=f"~/{name}", kernel=str(ROOT / "ceo.py"), python=self.python, **more)

    def clone(self, name):
        """A project on the server with an origin, and another clone of it to push from."""
        self.project(self.tmp / f"{name}-elsewhere")
        self.git(self.tmp, "clone", "-q", "--bare", str(self.tmp / f"{name}-elsewhere"), f"{name}.git")
        self.git(self.tmp, "clone", "-q", str(self.tmp / f"{name}.git"), str(self.there / name))
        self.git(self.tmp / f"{name}-elsewhere", "remote", "add", "origin", str(self.tmp / f"{name}.git"))
        return self.there / name, self.tmp / f"{name}-elsewhere"

    def job(self, ceos=None, code=0, **more):
        """One scheduled pass; the folders whose board it built, by name, and what it said."""
        self.home.mkdir(exist_ok=True)
        if ceos is not None:
            (self.home / "fleet.json").write_text(json.dumps(dict(ceos=ceos, **more)))
        for log in (self.boards, self.fetches, self.log):
            log.unlink(missing_ok=True)
        done, lines = self.run_tool("pull", "--scheduled")
        self.assertEqual(done.returncode, code, lines)
        return self.names(self.boards), lines

    def names(self, log):
        return sorted(Path(line).name for line in log.read_text().splitlines()) if log.exists() else []

    def aged(self, name, stamp="2026-01-02T03:04:05+00:00"):
        """name's file with its time put back, its bytes otherwise as they are."""
        path = self.board / f"{name}.json"
        was = path.read_bytes()
        old = was.replace(json.loads(was)["time"].encode(), stamp.encode(), 1)
        path.write_bytes(old)
        return old, stamp.encode()

    def test_nothing_moved_builds_no_board_and_renews_the_time_alone(self):
        self.clone("blog")
        shop = self.project(self.tmp / "shop")
        ceos = [self.far("blog"), dict(name="shop", host="lab", folder=str(shop), python=self.python)]
        self.assertEqual(self.job(ceos)[0], ["blog", "shop"])
        for name in ("blog", "shop"):
            old, stamp = self.aged(name)
            begun = time.time()
            self.assertEqual(self.job(), ([], []), "an unchanged project built its board, or a quiet pass spoke")
            new = (self.board / f"{name}.json").read_bytes()
            at = json.loads(new)["time"]
            self.assertEqual(new, old.replace(stamp, at.encode(), 1), "more than the time changed")
            self.assertLess(abs(fleet.datetime.fromisoformat(at).timestamp() - begun), 60)
            self.assertEqual(self.names(self.fetches), ["blog"], "a project on this host was asked over the network")
        self.assertEqual(len(self.commands()), 1, "a quiet pass asks a host once and writes no drawer, reading or copy")

    def test_a_push_and_a_tick_each_show_on_the_next_pass(self):
        blog, elsewhere = self.clone("blog")
        self.job([self.far("blog")])
        self.git(elsewhere, "commit", "-q", "--allow-empty", "-m", "news")
        self.git(elsewhere, "push", "-q", "origin", "main")
        self.assertEqual(self.job()[0], ["blog"])
        self.assertEqual(json.loads((self.board / "blog.json").read_text())["main"], self.git(elsewhere, "rev-parse", "HEAD"))
        (blog / "STATUS.md").write_text("# blog\nLast tick: 2026-12-22T12:34:56+00:00\n")
        self.assertEqual(self.job()[0], ["blog"])
        self.assertEqual(json.loads((self.board / "blog.json").read_text())["last_tick"], "2026-12-22T12:34:56+00:00")
        self.assertEqual(self.job()[0], [])

    def test_an_agent_added_at_work_or_let_go_shows_on_the_next_pass(self):
        blog, _ = self.clone("blog")
        assigned, record = blog / ".ceo/assigned/finder.json", blog / ".ceo/staff/finder.json"
        for path in (assigned, record):
            path.parent.mkdir(parents=True, exist_ok=True)
        self.job([self.far("blog")])
        self.assertEqual(self.job()[0], [])
        names = lambda: [one["name"] for one in json.loads((self.board / "blog.json").read_text())["staff"]]
        for why, change, there in (("added", lambda: assigned.write_text('{"trade": "finds clients"}'), ["finder"]),
                                   ("it ran", lambda: record.write_text('{"start": "2026-12-22T12:00:00+00:00"}'), ["finder"]),
                                   ("let go", lambda: assigned.rename(assigned.with_name("finder.1.gone")), [])):
            with self.subTest(why):
                change()
                self.assertEqual((self.job()[0], names()), (["blog"], there))
                self.assertEqual(self.job()[0], [])

    def test_a_mark_stands_only_for_the_file_and_the_entry_it_was_kept_for(self):
        self.clone("blog")
        path = self.board / "blog.json"
        self.job([self.far("blog")])
        for case, spoil in (("gone", path.unlink), ("cut off", lambda: path.write_bytes(path.read_bytes()[:99])),
                            ("another's", lambda: path.write_bytes(self.status_file("other")))):
            with self.subTest(case):
                spoil()
                self.assertEqual(self.job()[0], ["blog"])
                self.assertEqual(json.loads(path.read_text())["ceo"], "blog")
        self.assertEqual(self.job([{**self.far("blog"), "host": "moved"}])[0], ["blog"], "another host's file was kept")
        self.assertEqual(json.loads(path.read_text())["host"], "moved")

    def test_a_board_that_fails_keeps_no_mark(self):
        self.clone("blog")
        broken = self.fake("broken", "echo no board >&2; exit 3")
        for code in (1, 0):  # the second pass asks again, and says nothing of the files, which it need not count
            self.assertEqual(self.job([{**self.far("blog"), "python": broken}], code=code)[1][0],
                             "blog: has no file yet: exited 3: no board")
        self.assertEqual(self.job([self.far("blog")])[0], ["blog"])

    def test_a_silent_host_is_asked_once_and_an_answering_one_with_no_project_gets_the_reading(self):
        self.clone("blog")
        ceos = [self.far("blog"), self.far("lost", "bare.example.com"), self.far("dead", "down.example.com")]
        copies = [dict(ssh="down.example.com", folder="kept"), dict(ssh="desk.example.com", folder="kept")]
        (self.there / "kept").mkdir()
        self.job(ceos, copies=copies)
        asked = [command[5] for command in self.commands() if command[0] == "ssh"]
        self.assertEqual({host: asked.count(host) for host in asked},
                         {"blog.example.com": 3, "bare.example.com": 2, "down.example.com": 1, "desk.example.com": 1})
        self.assertTrue((self.there / "kept" / "blog.json").is_file())
        self.job()
        self.assertEqual(len(self.commands()), 3, "what follows the files ran again within its five minutes")
        stamp = self.home / ".board-pulls" / ".travelled"
        os.utime(stamp, (time.time() - 301,) * 2)
        self.assertTrue(self.job()[1][-1].endswith(": 1 of 3 CEOs pulled, 1 status files"))

    def test_an_origin_that_never_answers_costs_its_host_no_answer(self):
        blog, _ = self.clone("blog")
        self.git(blog, "config", "remote.origin.url", "ext::sleep 60")
        self.git(blog, "config", "protocol.ext.allow", "always")
        self.board.mkdir(parents=True)
        heard = set()
        with patch.dict(os.environ, self.env), patch.object(fleet, "FETCH", fleet.FETCH.replace("sleep 10", "sleep 1")):
            begun = time.monotonic()
            self.assertIsNone(fleet.pull_one(self.far("blog"), self.board, 45, heard))
        self.assertLess(time.monotonic() - begun, 40)
        self.assertEqual(heard, {"blog.example.com"})
        self.assertTrue((self.board / "blog.json").is_file())

    def test_a_new_utc_day_builds_each_board_again(self):
        self.assertIn(UTC_DAY, fleet.MARK)  # the bells of a day and the merges of a week leave the board by the clock alone
        self.clone("blog")
        self.job([self.far("blog")])
        with patch.dict(os.environ, self.env), patch.object(fleet, "MARK", fleet.MARK.replace(UTC_DAY, "echo tomorrow")):
            self.boards.unlink()
            self.assertIsNone(fleet.pull_one(self.far("blog"), self.board, 45, set()))
        self.assertEqual(self.names(self.boards), ["blog"])


@unittest.skipUnless(NODE, "node is not installed, and the app's page runs in it")
class Poll(unittest.TestCase):
    PAGE = """const none = () => {}, kept = {toggle: none, remove: none}, bare = {insertAdjacentHTML: none, classList: kept};
let html = "", draws = 0, clock = Date.parse("2026-12-22T12:00:00Z"), answer, poll, focus;
const main = {get innerHTML() { return html; }, set innerHTML(text) { html = text; draws += 1; }, classList: kept, querySelectorAll: () => []};
Date.now = () => clock;
globalThis.document = {hidden: false, hasFocus: () => true, addEventListener: none, getElementById: () => main, querySelectorAll: () => [],
  querySelector: q => (q === "#main .col" ? bare : null)};
globalThis.matchMedia = () => ({matches: false});
globalThis.window = {addEventListener(name, fn) { if (name === "focus") focus = fn; }, __TAURI__: {core: {invoke: async () => JSON.stringify(answer)}}};
globalThis.setInterval = fn => { poll ??= fn; };
const at = ago => new Date(clock - ago * 60000).toISOString();
const read = (time, tick, merged, modified = 0) => ({dir: "/b", files: [{name: "a.json", modified, text: JSON.stringify({ceo: "a", time, last_tick: tick,
  status: {rows: [], agents: []}, wave: {}, book: {percent: 50, needs: [], says: null, intents: [{intent: "intents/w.md", title: "W",
  state: "building", built: merged, total: 4, merged, planned: 4}]}})}]});
const settle = () => new Promise(setImmediate), said = [];
const step = async (seconds, next, how = () => poll()) => { clock += seconds * 1000; answer = next; const was = draws; await how(); await settle(); await settle(); said.push(draws - was); };
"""

    def test_the_page_is_drawn_anew_for_news_for_its_ages_and_on_his_return_alone(self):
        done = subprocess.run([NODE, "--input-type=module", "-e", self.PAGE + f"""answer = read(at(1), at(1), 1);
await import({json.dumps((ROOT / "app/ui/view.js").as_uri())}); await settle(); await settle();
await step(10, read(at(0), at(1), 1, 9));            // the pull renewed the time
await step(10, read(at(0), at(0), 1));               // and a tick that changed nothing but its own
await step(10, read(at(0), at(0), 1));               // half a minute: the ages
await step(1, read(at(0), at(0), 2));                // a piece merged
await step(1, read(at(0), at(0), 2), () => focus({{}}));  // his return
await step(1, read(at(0), at(200), 2));              // the CEO went offline: no age, so it shows at once
await step(1, {{dir: "/b", files: [], error: "gone"}});
await step(1, {{dir: "/b", files: [], error: "gone"}});
process.stdout.write(JSON.stringify(said));"""], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [0, 0, 1, 1, 1, 1, 1, 0])


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(kind(name) for kind in (Scheduled, Poll) for name in vars(kind) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
