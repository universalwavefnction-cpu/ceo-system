"""The light behind the glass (app/ui/light.js): at rest nothing runs; a piece merged or a new need or ask sends it on one
drift that ends where it rests; what a pull changes by itself, and a board that could not be read, send it nowhere."""
import json
import subprocess
import tempfile
import unittest

import test_agent_recipient as recipient
import test_calm_column as column

NEWS = """let text = ""; for await (const part of process.stdin) text += part;
const {model} = await import(process.argv[1] + "/model.js"), {news} = await import(process.argv[1] + "/light.js");
process.stdout.write(JSON.stringify(JSON.parse(text).map(feed => news(model(feed, Date.now())))));"""


def board(merged=1, needs=(), asks=(), fixes=0, ago=5, name="harbor", **more):
    book = column.book(needs=needs, intents=[column.intent("H", merged, 5, column.HOUR)], checked=ago, fixes=(fixes, 0))
    return {**column.status(name, book, asks), "time": column.stamp(ago), "last_tick": column.stamp(ago + 10), **more}


def need(number, what="Try"):
    return {**column.need("try", what, column.MIN), "id": number}


ASK = ("Which look?", column.MIN, {"kind": "taste"})


@unittest.skipUnless(column.NODE, "Node is not here, and the page's module runs in it")
class News(unittest.TestCase):
    def told(self, *reads):
        feeds = [column.feed(*read) if isinstance(read, tuple) else read for read in reads]
        done = subprocess.run([column.NODE, "--input-type=module", "-e", NEWS, column.UI.as_uri()], input=json.dumps(feeds),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_merged_piece_a_need_an_ask_and_a_fix_are_news_once(self):
        for changed in (dict(merged=2), dict(needs=[need(1)]), dict(asks=[ASK]), dict(fixes=1)):
            with self.subTest(changed=changed):
                self.assertEqual(self.told((board(),), (board(**changed),), (board(**changed, ago=1),)), [False, True, False])
        self.assertEqual(self.told((board(needs=[need(1)]),), (board(needs=[need(2)]),)), [False, True], "one need took another's place")

    def test_a_pulls_own_stamps_and_what_leaves_the_board_are_none(self):
        self.assertEqual(self.told((board(2, [need(1)], [ASK], ago=300),), (board(2, [need(1, "Reworded")], [ASK], ago=5),), (board(2),)),
                         [False] * 3)

    def test_a_board_or_a_book_that_could_not_be_read_brings_none_when_it_is_back(self):
        full, lost = (board(2, [need(1)], [ASK]),), dict(dir="", files=[], error="gone")
        for gap in (lost, (("harbor.json", "{"),), (board(asks=[ASK], book=None),)):
            with self.subTest(gap=gap):
                self.assertEqual(self.told(gap, full, gap, full), [False] * 4)
                self.assertEqual(self.told(full, gap, (board(3, [need(1)], [ASK]),)), [False, False, True], "a piece merged meanwhile")

    def test_a_project_seen_for_the_first_time_is_none(self):
        self.assertEqual(self.told((board(),), (board(), board(4, [need(1)], name="kernel"))), [False, False])


@unittest.skipUnless(column.CHROME and column.NODE, "Playwright's headless Chromium is not here, and the page is driven in it")
class Drift(unittest.TestCase):
    def drive(self, steps):
        boards = [column.feed(board(merged)) for merged in range(1, 5)]
        stand = f"""window.boards = {json.dumps(boards)}; window.at = 0; window.reads = 0;
window.__TAURI__ = {{core: {{invoke: async name => name === "feed" ? (window.reads++, JSON.stringify(boards[at])) : name === "staff" ? "[]" : ""}}}};
window.drifts = () => document.getAnimations().filter(a => a.effect.pseudoElement === "::before");
window.where = () => getComputedStyle(document.body, "::before").transform;
window.frames = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
window.hide = is => {{ Object.defineProperty(document, "hidden", {{configurable: true, get: () => is}}); document.dispatchEvent(new Event("visibilitychange")); }};"""
        before = """const read = async i => { const n = await js("reads"); await js(`at = ${i}; dispatchEvent(new Event("focus")); 0`);
  await until(`reads > ${n}`); await js("frames()"); };
const motion = value => cdp("Emulation.setEmulatedMedia", {features: [{name: "prefers-reduced-motion", value}]});
const count = () => js("drifts().length"), near = (a, b) => { const [x, y] = [a, b].map(t => (t === "none" ? "1 0 0 1 0 0" : t).match(/-?[\\d.]+(e-?\\d+)?/g).map(Number));
  return x.length === y.length && x.every((v, i) => Math.abs(v - y[i]) < (i < 4 ? .001 : .5)); };
await motion("no-preference"); await until('!!document.querySelector(".pr")');
"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            args = ["--no-sandbox", "--disable-gpu", f"--user-data-dir={profile}", "--allow-file-access-from-files", "--window-size=1280,800",
                    "--remote-debugging-pipe", "about:blank"]
            told = dict(chrome=column.CHROME, args=args, page=(column.UI / "index.html").as_uri(), standIn=stand)
            done = subprocess.run([column.NODE, "--input-type=module", "-", json.dumps(told)], input=recipient.DRIVER.replace("__STEPS__", before + steps),
                                  capture_output=True, text=True, timeout=300, env=column.CHROME_ENV)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        return json.loads(done.stdout)

    def test_each_drift_starts_where_the_light_rests_and_stays_where_it_ends(self):
        got = self.drive("""const seen = [];
for (const i of [1, 2, 3]) {
  const rest = await js("where()"); await read(i);
  const [n, from, to] = await js("(() => { const [a] = drifts(); a.pause(); a.currentTime = 0; const from = where(); a.currentTime = a.effect.getTiming().duration - .001; return [drifts().length, from, where()]; })()");
  await js("drifts()[0].finish(); frames()");
  seen.push([n, near(rest, from), near(to, await js("where()")), await count()]);
}
return seen;""")
        self.assertEqual(got, [[1, True, True, 0]] * 3)

    def test_hidden_or_with_motion_turned_off_a_drift_rests_where_it_stands_and_news_waits_for_his_return(self):
        got = self.drive("""const out = {}, halfway = "(() => { const [a] = drifts(); a.pause(); a.currentTime = 4000; return where(); })()";
await read(1); let mid = await js(halfway); await js("hide(true); frames()");
out.hidden = [await count(), near(mid, await js("where()"))];
await read(2); out.news = await count();
await js("hide(false); frames()"); await until("drifts().length === 1");
mid = await js(halfway); await motion("reduce"); await js("frames()");
out.reduced = [await count(), near(mid, await js("where()"))];
await read(3); await motion("no-preference"); await read(3); out.after = await count();
return out;""")
        self.assertEqual(got, dict(hidden=[0, True], news=0, reduced=[0, True], after=0))


if __name__ == "__main__":
    unittest.main()
