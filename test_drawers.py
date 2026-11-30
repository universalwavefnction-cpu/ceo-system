"""The drawers other programs leave in the CEO home's modules folder, read by the app's own Rust reader (drawers.rs with
feed.rs, built by rustc alone), judged by model.js and drawn by wall.js in Node: a fresh drawer with its rows, one past its
true_until grey, a broken one unreadable while the desk still draws, and no modules folder giving no drawer at all.
Invented drawers only, on a scratch CEO home."""
import json, os, re, shutil, subprocess, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from test_app import NODE, feed

KERNEL = Path(__file__).resolve().parent
SRC, UI = KERNEL / "app" / "src-tauri" / "src", KERNEL / "app" / "ui"
CARGO = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo") / "bin"
RUSTC = shutil.which("rustc") or shutil.which("rustc", path=str(CARGO))
SHOW = ("import {model} from %s; import {desk} from %s; const m = model(JSON.parse(process.argv[1]), Number(process.argv[2]));"
        " process.stdout.write(JSON.stringify({drawers: m.drawers, html: desk(m, '', '')}));")


@unittest.skipUnless(RUSTC and NODE, "rustc and node are needed: the reader is Rust, the rules and drawing run in Node")
class Drawers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory()
        cls.desk = Path(cls.scratch.name) / "desk"
        root = cls.desk.with_suffix(".rs")
        root.write_text(f"#[path = {json.dumps(str(SRC / 'feed.rs'))}] mod feed;\n"
                        f"#[path = {json.dumps(str(SRC / 'drawers.rs'))}] mod drawers;\n"
                        'fn main() { print!("{}", drawers::desk()); }\n')
        built = subprocess.run([RUSTC, "--edition", "2021", "-A", "warnings", "-o", str(cls.desk), str(root)],
                               capture_output=True, text=True, timeout=600)
        assert built.returncode == 0, built.stderr[-1500:]

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.now = datetime.now(timezone(timedelta(hours=3))).replace(microsecond=0)
        board = self.home / "board"
        board.mkdir()
        (board / "north.json").write_text(json.dumps(dict(ceo="north", time=self.stamp(-1), last_tick=self.stamp(-1),
                                                          maps=[], status=dict(rows=[], agents=[]), wave=dict(orders=[]))))

    def stamp(self, minutes):
        return (self.now + timedelta(minutes=minutes)).isoformat()

    def leave(self, name, manifest, data):
        """A drawer named name, its two files as given: text as it is, anything else as JSON, None left out."""
        folder = self.home / "modules" / name
        folder.mkdir(parents=True)
        for file, body in (("manifest.json", manifest), ("data.json", data)):
            if body is not None:
                (folder / file).write_text(body if isinstance(body, str) else json.dumps(body))

    def read(self):
        out = subprocess.run([str(self.desk)], env=dict(os.environ, CEO_HOME=str(self.home)), capture_output=True,
                             text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def seen(self, given=None):
        """What model.js and wall.js make of the desk feed (drawers.rs's, unless given) at self.now."""
        given = self.read() if given is None else given
        js = SHOW % tuple(json.dumps((UI / one).as_uri()) for one in ("model.js", "wall.js"))
        shown = subprocess.run([NODE, "--input-type=module", "-e", js, "--", json.dumps(given),
                                str(int(self.now.timestamp() * 1000))], capture_output=True, text=True, timeout=60)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        return json.loads(shown.stdout)

    def drawn(self, html, name):
        tags = re.findall(r'<article\b[^>]*\bdata-drawer="%s"[^>]*>' % re.escape(name), html)
        self.assertEqual(len(tags), 1, html)
        return re.search(r'data-state="([^"]*)"', tags[0]).group(1), html.split(tags[0], 1)[1].split("</article>", 1)[0]

    def test_the_reader_keeps_the_board_feed_and_lists_only_drawer_folders_by_name(self):
        self.leave("b", dict(title="B", version=1), "{")
        self.leave("a", None, None)
        (self.home / "modules" / "a" / "data.json").mkdir()
        (self.home / "modules" / ".hidden").mkdir()
        (self.home / "modules" / "loose.json").write_text("{}")
        got = self.read()
        self.assertEqual({key: value for key, value in got.items() if key != "drawers"}, feed(self.home / "board"))
        self.assertEqual(list(got)[-1], "drawers")
        listed = got["drawers"]["drawers"]
        self.assertEqual([one["name"] for one in listed], ["a", "b"])
        self.assertIn("cannot be read", listed[0]["manifest"]["error"])
        self.assertIsNone(listed[0]["data"])  # a folder named data.json is no file
        self.assertEqual((listed[1]["manifest"]["name"], listed[1]["data"]["text"]), ("manifest.json", "{"))

    def test_a_fresh_drawer_is_drawn_with_its_rows_escaped_and_an_unknown_row_state_grey(self):
        rows = [dict(label="paid", value="3 of 4", state="ok"), dict(label="due", value="Tue", state="late"),
                dict(label="owed", value="1", state="bad"), dict(label="later", value="?", state="grey"),
                dict(label="<i>odd</i>", value="x & y", state="great")]
        self.leave("fresh", dict(name="other", title="Fresh things", version=1),
                   dict(made_at=self.stamp(-5), true_until=self.stamp(60), summary="All counted at noon", rows=rows))
        shown = self.seen()
        self.assertEqual([(one["name"], one["state"]) for one in shown["drawers"]], [("fresh", "fresh")])
        self.assertEqual(set(shown["drawers"][0]), {"name", "title", "state", "why", "summary", "made_at", "true_until", "rows"})
        html = shown["html"]
        self.assertLess(html.index("data-tiles"), html.index("data-drawers"))
        self.assertIn('data-ceo="north"', html)
        state, body = self.drawn(html, "fresh")
        self.assertEqual(state, "fresh")
        for word in ("Fresh things", "All counted at noon", "made 5 min ago", "3 of 4", "&lt;i&gt;odd&lt;/i&gt;", "x &amp; y"):
            self.assertIn(word, body)
        self.assertNotIn("<i>odd", body)
        self.assertEqual(re.findall(r'data-row-state="([^"]*)"', body), ["ok", "late", "bad", "grey", "grey"])

    def test_the_example_drawer_past_its_true_until_is_grey(self):
        shutil.copytree(KERNEL / "app" / "drawers" / "example", self.home / "modules" / "example")
        state, body = self.drawn(self.seen()["html"], "example")
        self.assertEqual(state, "grey")
        self.assertIn("now past", body)
        self.assertEqual(re.findall(r'data-row-state="([^"]*)"', body), ["ok", "late", "bad", "grey"])

    def test_a_drawer_breaking_the_contract_is_unreadable_and_says_which_file(self):
        good = dict(made_at=self.stamp(-5), true_until=self.stamp(60), summary="s", rows=[])
        cases = {"json": ("{", good, "manifest.json is no JSON"),
                 "list": (dict(title="T", version=1), "[]", "data.json is no JSON object"),
                 "missing": (dict(title="T", version=1), None, "data.json cannot be read"),
                 "version": (dict(title="T", version=2), good, "version is not 1"),
                 "title": (dict(title=3, version=1), good, "title is no text"),
                 "naive": (dict(title="T", version=1), {**good, "true_until": self.stamp(60)[:19]}, "true_until is no time"),
                 "fraction": (dict(title="T", version=1), {**good, "true_until": self.stamp(60)[:19] + ".5+03:00"},
                              "true_until is no time"),
                 "summary": (dict(title="T", version=1), {**good, "summary": None}, "summary is no text"),
                 "rows": (dict(title="T", version=1), {**good, "rows": {}}, "rows are no list"),
                 "row": (dict(title="T", version=1), {**good, "rows": [dict(label="a", value=1)]}, "row 1 has no text")}
        for name, (manifest, data, why) in cases.items():
            self.leave(name, manifest, data)
        shown = self.seen()
        self.assertIn('data-ceo="north"', shown["html"])
        got = {one["name"]: one for one in shown["drawers"]}
        for name, (_, _, why) in cases.items():
            self.assertEqual(got[name]["state"], "unreadable", name)
            self.assertIn(why, got[name]["why"], name)
            state, body = self.drawn(shown["html"], name)
            self.assertIn("Unreadable", body)
        self.assertEqual(set(got["json"]), {"name", "title", "state", "why", "summary", "made_at", "true_until", "rows"})

    def test_an_empty_title_is_kept_as_given(self):
        self.leave("untitled", dict(title="", version=1), dict(made_at=self.stamp(-5), true_until=self.stamp(60), summary="s",
                                                             rows=[]))
        [one] = self.seen()["drawers"]
        self.assertEqual((one["state"], one["title"]), ("fresh", ""))

    def test_a_modules_folder_listed_but_not_searchable_shows_its_drawers_unreadable(self):
        self.leave("sample", dict(title="Sample", version=1), dict(made_at=self.stamp(-5), true_until=self.stamp(60),
                                                                   summary="s", rows=[]))
        modules = self.home / "modules"
        modules.chmod(0o400)
        self.addCleanup(modules.chmod, 0o700)
        try:  # tried, not asked: root searches any folder, and then the drawer is read whole
            (modules / "sample" / "manifest.json").stat()
            searchable = True
        except PermissionError:
            searchable = False
        shown = self.seen()
        self.assertEqual([(one["name"], one["state"]) for one in shown["drawers"]],
                         [("sample", "fresh" if searchable else "unreadable")])
        if not searchable:
            self.assertIn("manifest.json cannot be read", shown["drawers"][0]["why"])

    def test_a_link_in_a_loop_or_to_nothing_is_no_drawer(self):
        self.leave("sample", None, None)
        (self.home / "modules" / "loop").symlink_to("loop")
        (self.home / "modules" / "gone").symlink_to("nowhere")
        (self.home / "modules" / "linked").symlink_to("sample")
        self.assertEqual([one["name"] for one in self.read()["drawers"]["drawers"]], ["linked", "sample"])

    def test_an_unreadable_drawer_with_an_empty_or_blank_title_is_headed_by_its_folder(self):
        self.leave("untitled", dict(title="", version=1), None)
        self.leave("blank", dict(title=" \t\n ", version=1), None)
        self.leave("next-line", dict(title="\u0085\x01", version=1), None)  # spaces and controls JS's trim() keeps
        shown = self.seen()
        self.assertEqual([(one["state"], one["title"]) for one in shown["drawers"]],
                         [("unreadable", " \t\n "), ("unreadable", "\u0085\x01"), ("unreadable", "")])
        for name in ("blank", "next-line", "untitled"):
            self.assertIn(f"<h2>{name}</h2>", self.drawn(shown["html"], name)[1])

    def test_a_drawer_whose_title_shows_nothing_is_headed_by_its_folder_or_unnamed_in_any_state(self):
        good = dict(made_at=self.stamp(-5), true_until=self.stamp(60), summary="s", rows=[])
        titles = {"bom": "\ufeff", "zero-width": "\u200b", "hangul-filler": "\u3164", "tag": "\U000e0041", "mark": "\u0301"}
        for name, title in titles.items():
            self.leave(f"{name}-broken", dict(title=title, version=1), None)
            self.leave(f"{name}-fresh", dict(title=title, version=1), good)
        self.leave("\u200b", dict(title="\u200b", version=1), good)  # no visible name anywhere
        self.leave("shown", dict(title="\u200bA", version=1), good)  # a visible character: the title, drawn whole
        shown = self.seen()
        want = {f"{name}-{state}": (word, f"{name}-{state}") for name in titles
                for state, word in (("broken", "unreadable"), ("fresh", "fresh"))}
        want.update({"\u200b": ("fresh", "Unnamed drawer"), "shown": ("fresh", "\u200bA")})
        for name, (state, head) in want.items():
            got, body = self.drawn(shown["html"], name)
            self.assertEqual((got, re.search(r"<h2>(.*?)</h2>", body).group(1)), (state, head), ascii(name))

    def test_a_modules_folder_that_cannot_be_read_is_one_unreadable_entry(self):
        (self.home / "modules").write_text("a file, not a folder")
        got = self.read()["drawers"]
        self.assertEqual((got["drawers"], "cannot be read" in got["error"]), ([], True))
        shown = self.seen()
        self.assertEqual([(one["name"], one["state"]) for one in shown["drawers"]],
                         [(str(self.home / "modules"), "unreadable")])

    def test_no_modules_folder_gives_no_drawer_and_the_desk_as_it_was(self):
        got = self.read()
        self.assertEqual(got["drawers"], dict(dir=str(self.home / "modules"), drawers=[]))
        shown, older = self.seen(got), self.seen({key: value for key, value in got.items() if key != "drawers"})
        self.assertEqual((shown["drawers"], older["drawers"]), ([], []))
        self.assertNotIn("data-drawer", shown["html"])
        self.assertEqual(shown["html"], older["html"])


if __name__ == "__main__":
    unittest.main()
