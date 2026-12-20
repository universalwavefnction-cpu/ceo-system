"""The calm column the Mac app opens on (app/ui/calm.js, calm.css, view.js): calm.js run by Node on status files, the real
`ceo.py board --name` one included; every text ink of calm.css measured in Playwright's headless Chromium on the ground
it is drawn on; and the old front screen, its page, drawers, chat and thumbs, gone for good. open.rs, the link opener,
is read in test_calm_column_open_link.py with RUSTC from here."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zlib
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

from test_ceo import order_text
from test_tick import TickCase

ROOT = Path(__file__).resolve().parent
UI = ROOT / "app" / "ui"
NODE = shutil.which("node")
CARGO = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo") / "bin"
RUSTC = shutil.which("rustc") or shutil.which("rustc", path=str(CARGO))
NOW = int(time.time())
MIN, HOUR, DAY = 60, 3600, 86400
NEED_LINK = "the-needs-list-holds-only-taste-a-blocker-or-a-try"
ASK_LINK = "the-kernel-refuses-an-ask-that-is-not-taste-a-blocker-or-a-try"
DRAW = """let text = ""; for await (const part of process.stdin) text += part;
const [feed, now, ui] = JSON.parse(text);
const {model} = await import(process.argv[1] + "/model.js"), {calm} = await import(process.argv[1] + "/calm.js");
process.stdout.write(calm(model(feed, now), now, {open: new Set(ui.open), lanes: new Set(ui.lanes), olds: ui.olds}));"""


def stamp(ago):
    return datetime.fromtimestamp(NOW - ago, timezone.utc).isoformat()


def intent(title, merged=None, planned=None, merged_ago=None, state="building", **more):
    orders = [dict(number="001", title=title, state="landed", ends="finishes", commit="a" * 40, merged_at=stamp(merged_ago))] if merged_ago else []
    counted = {} if merged is None else dict(merged=merged, planned=planned, **more)
    return dict(intent=f"intents/{title.lower().replace(' ', '-')}.md", title=title, state=state,
                steps=[dict(key="#a", text=title, state="building", orders=orders)], **counted)


def book(needs=(), intents=(), checked=None, verdict="honest", fixes=(0, 0)):
    b = dict(says=None, age=None, refused=None, needs=list(needs), intents=list(intents),
             fixes=dict(built=fixes[0], building=0, stuck=fixes[1]), missing=[], unbooked=[])
    return {**b, "checked_at": stamp(checked), "verdict": verdict} if checked is not None else b


def status(name, b, asks=()):
    rows = [dict(slug=f"0{n}-ask", order=f"orders/0{n}-ask.md", state="waiting", question=q, since=stamp(ago), **more)
            for n, (q, ago, more) in enumerate(asks, 10)]
    return dict(ceo=name, host="here", time=stamp(30), last_tick=stamp(60), main="0" * 40, wave={}, maps=[],
                status=dict(rows=rows, agents=[]), **({} if b is None else {"book": b}))


def need(kind, what, ago, **more):
    return dict(id=1, kind=kind, what=what, intent=None, at=stamp(ago), **more)


def feed(*files, modified=NOW):
    return dict(dir="/board", files=[dict(name=f"{one['ceo']}.json" if isinstance(one, dict) else one[0], modified=modified,
                                          text=json.dumps(one) if isinstance(one, dict) else one[1]) for one in files])


class Tree(HTMLParser):
    """The HTML calm() returns, as nested dicts: tag, attrs, kids (dicts and text)."""
    def __init__(self, text):
        super().__init__()
        self.root = dict(tag="", attrs={}, kids=[])
        self.at = [self.root]
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        node = dict(tag=tag, attrs=dict(attrs), kids=[])
        self.at[-1]["kids"].append(node)
        self.at.append(node)

    def handle_endtag(self, tag):
        self.at.pop()

    def handle_data(self, data):
        self.at[-1]["kids"].append(data)


def words(node):
    return " ".join("".join(k if isinstance(k, str) else words(k) for k in node["kids"]).split()) if node else ""


def every(node, cls):
    found = []
    for kid in node["kids"]:
        if isinstance(kid, dict):
            if cls in (kid["attrs"].get("class") or "").split():
                found.append(kid)
            found += every(kid, cls)
    return found


def one(node, cls):
    found = every(node, cls)
    return found[0] if found else None


def lines(node):
    """Each line's kind, project, words and its buttons (label, disabled, link, title) but the kind word."""
    return [(ln["attrs"]["data-k"], words(one(ln, "pj")), words(one(ln, "lt")),
             [(words(b), "disabled" in b["attrs"], b["attrs"].get("data-url"), b["attrs"].get("title"))
              for b in every(ln, "pill")]) for ln in every(node, "ln") if "hidden" not in ln["attrs"] and one(ln, "lt")]


def rows(node):
    """Each row's project, dot, percent and age (its words and tone class); the old count and growth have left it."""
    assert not [x for pr in every(node, "pr") for x in every(pr, "pf") + every(pr, "pg")], "a row still holds .pf/.pg"
    return [(pr["attrs"]["data-proj"], one(pr, "pd")["attrs"].get("data-k", ""), words(one(pr, "pc")), words(one(pr, "pu")),
             one(pr, "pu")["attrs"]["class"]) for pr in every(node, "pr")]


@unittest.skipUnless(NODE, "node is not installed, and the app's column is drawn in it")
class Column(unittest.TestCase):
    def draw(self, board, now=NOW, open_=(), lanes=(), olds=False):
        done = subprocess.run([NODE, "--input-type=module", "-e", DRAW, UI.as_uri()], capture_output=True, text=True, timeout=60,
                              input=json.dumps([board, now * 1000, dict(open=list(open_), lanes=list(lanes), olds=olds)]),
                              env={**os.environ, "TZ": "UTC"})
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout, Tree(done.stdout).root

    def stamp(self, *files):
        found = one(self.draw(feed(*files))[1], "hs1")
        return words(found) if found else None

    def test_one_stamp_says_the_oldest_check_and_the_first_verdict_that_is_not_honest(self):
        live = [intent("Live", 1, 3, HOUR)]
        a, b = status("a", book(intents=live, checked=3 * MIN)), status("b", book(intents=live, checked=9 * MIN))
        self.assertEqual(self.stamp(a, b), "checked 9 min ago · honest")
        odd = status("b", book(intents=live, checked=9 * MIN, verdict="2 lines corrected"))
        self.assertEqual(self.stamp(a, odd), "checked 9 min ago · b: 2 lines corrected")
        self.assertEqual(self.stamp(a, status("b", book(intents=live))), "not checked yet")
        self.assertEqual(self.stamp(a, status("b", book(intents=live, checked=9 * MIN, verdict=None))), "not checked yet")
        uncounted = status("c", book(intents=[intent("Not counted")]))  # its row shows no count, so the stamp does not cover it
        self.assertEqual(self.stamp(a, uncounted), "checked 3 min ago · honest")
        self.assertIsNone(self.stamp(uncounted), "a stamp claims a check over rows that show no count")
        html, root = self.draw(feed(a, odd))
        self.assertEqual(html.count("checked"), 1, "more than one stamp")

    def test_the_live_intent_is_the_open_one_merged_into_last_not_the_books_first(self):
        b = book(intents=[intent("First open", 1, 4, 3 * DAY), intent("Merged into last", 2, 5, HOUR, grew=2, grew_at="2026-12-12T09:00:00+00:00"),
                          intent("All merged", 3, 3, MIN), intent("Tied later", 1, 9, HOUR)], checked=MIN)
        root = self.draw(feed(status("p", b)))[1]
        self.assertEqual(rows(root), [("p", "", "40%", "under 1 min ago", "pu fresh")])
        pr = one(root, "pr")
        self.assertEqual(pr["attrs"]["title"], "Merged into last\n2 of 5 orders · 2 added to the plan since 12 Dec")
        self.assertEqual(([m["attrs"]["style"] for m in every(pr, "m")], every(pr, "g")), (["width:40%"], []), "the bar draws no growth hatch")
        opened = one(self.draw(feed(status("p", b)), open_=["p"])[1], "pdet")
        self.assertEqual([[words(one(di, c)) for c in ("t", "pf", "w")] for di in every(opened, "di")],
                         [["First open", "1/4 orders", "building"], ["Merged into last", "2/5 orders", "+2 · 12 Dec"],
                          ["All merged", "3/3 orders", "all merged"], ["Tied later", "1/9 orders", "building"]])

    def test_old_need_kinds_and_kindless_asks_ring_the_dot_and_draw_no_line_and_the_fold_says_why(self):
        live = [intent("Live", 1, 3, HOUR)]
        old = status("old", book(needs=[need("eye", "Look at it", DAY), need("login", "Log in", DAY)], intents=live, checked=MIN),
                     asks=[("Which way?", HOUR, {}), ("Odd kind", HOUR, dict(kind="word"))])
        both = status("both", book(needs=[need("eye", "Look", DAY), need("try", "Try it", DAY)], intents=live, checked=MIN))
        done = status("done", book(intents=[intent("Done", 4, 4, DAY)], checked=MIN))
        html, root = self.draw(feed(old, both, done, status("bare", None), ("broken.json", "{")), olds=True)
        self.assertEqual(lines(every(root, "lanes")[0]), [("try", "both", "Try it", [("Open as it says", False, None, "Not a web page: open it as the line says")])])
        self.assertEqual([(name, dot) for name, dot, *_ in rows(root)], [("old", "other"), ("both", "try")])
        for gone in ("Look at it", "Log in", "Which way?", "Odd kind"):
            self.assertNotIn(gone, html)
        self.assertEqual([[words(one(po, c)) for c in ("pn", "pq")] for po in every(root, "po")],
                         [["done", "nothing open"], ["bare", "no book"], ["broken", "unreadable"]])
        self.assertEqual(words(one(root, "oldt")).replace("▾", "").strip(), "old CEOs · 3")

    def test_each_need_ends_in_one_button_named_for_its_effect_and_only_a_web_link_enables_it(self):
        good = "https://x.example.test/a?b=1&c=2"
        asks = [("Pick the look", 5 * HOUR, dict(kind="taste", shows=good)), ("No act", 4 * HOUR, dict(kind="blocker")),
                ("Two lines", 3 * HOUR, dict(kind="blocker", act="Sign\nin")), ("Act", 2 * HOUR, dict(kind="blocker", act=" Add the key "))]
        needs = [need("try", label, ago, shows=link) for label, ago, link in (
            ("Web", 9 * HOUR, good), ("Script", 8 * HOUR, "javascript:alert(1)"), ("File", 7 * HOUR, "file:///etc/passwd"),
            ("Spaced", 6 * HOUR, "https://x.example.test/a b"), ("Broken", 5 * HOUR, "https://x.example.test/\nb"),
            ("Bare", 4 * HOUR, "https://"), ("Long", 3 * HOUR, "https://x.test/" + "a" * 1990))]
        board = feed(status("p", book(needs=needs, intents=[intent("Live", 1, 3, HOUR)], checked=MIN), asks=asks))
        root = self.draw(board, lanes=["try", "taste", "blocker"])[1]
        got = lines(every(root, "lanes")[0])
        self.assertEqual([(k, w, b[0][:3]) for k, _, w, b in got], [
            ("try", "Web", ("Open and try", False, good))] + [("try", w, ("Open as it says", False, None)) for w in (
                "Script", "File", "Spaced", "Broken", "Bare", "Long")] + [
            ("taste", "Pick the look", ("Pick", False, good)), ("blocker", "No act", ("Unblock", True, None)),
            ("blocker", "Two lines", ("Unblock", True, None)), ("blocker", "Act", ("Add the key", True, None))])
        self.assertTrue(all(len(b) == 1 for *_, b in got), "a line ends in more than one button")
        self.assertEqual({b[0][3].removeprefix(f"{b[0][0]}. ") for k, _, _, b in got if b[0][1]}, {f"Its link comes with {ASK_LINK}"})
        self.assertEqual([b[0][3] for _, _, _, b in got if not b[0][1] and b[0][2]], ["Open and try", "Pick"], "a label cut short is not said whole")
        self.assertEqual({b[0] for k, _, _, b in got if k == "try" and not b[0][2]}, {("Open as it says", False, None, "Not a web page: open it as the line says")}, "a try with no web address is a plain label")
        self.assertEqual(len(lines(every(self.draw(board)[1], "lanes")[0])), 3, "a lane shows more than its oldest until unfolded")

    def test_a_book_without_the_old_step_count_is_read_whole(self):
        new = book(intents=[intent("Live", 1, 3, HOUR)])
        self.assertFalse(any(k in new or k in new["intents"][0] for k in ("percent", "built", "total")))
        check = 'const {readable} = await import(process.argv[1] + "/calm.js"); process.stdout.write(String(readable(JSON.parse(process.argv[2]))));'
        done = subprocess.run([NODE, "--input-type=module", "-e", check, UI.as_uri(), json.dumps(new)], capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "true", ""))
        self.assertEqual(rows(self.draw(feed(status("p", new)))[1])[0][:3], ("p", "", "33%"))

    def test_names_and_words_are_escaped(self):
        name, what = 'a<b>&"c', '<script>alert("x")</script> & more'
        html, root = self.draw(feed(status(name, book(needs=[need("blocker", what, HOUR, act="<i>go</i>")], intents=[
            intent("<em>T</em>", 1, 2, HOUR)], checked=MIN), asks=[("<img src=x>", HOUR, dict(kind="taste"))])), open_=[name])
        for raw in ("<script>", "<img", "<em>", "<i>go"):
            self.assertNotIn(raw, html)
        self.assertEqual(one(root, "pr")["attrs"]["data-proj"], name)
        self.assertEqual([(w, b[0][0]) for _, _, w, b in lines(every(root, "lanes")[0])], [("<img src=x>", "Pick"), (what, "<i>go</i>")])
        self.assertEqual(words(one(one(root, "pdet"), "t")), "<em>T</em>")


class RealBoard(TickCase):
    def test_the_status_file_the_real_board_writes_draws_a_row_with_its_count_and_no_stamp_claim(self):
        if not NODE:
            self.skipTest("node is not installed, and the app's column is drawn in it")
        for folder in ("intents", "plans"):
            (self.repo / folder).mkdir()
        (self.repo / "intents/live.md").write_text("# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - The first step #a\n")
        (self.repo / "plans/live.md").write_text("# Live\n- orders/001-a.md\n")
        (self.repo / "orders/001-a.md").write_text(order_text("test -f built", title="A").replace(
            "\n## Goal", "\nServes: intents/live.md #a finishes\n\n## Goal", 1))
        self.git("add", "-A")
        self.git("commit", "-qm", "filed")
        printed = self.ceo("board", "--name", "shop", "--host", "lab")
        self.assertEqual(printed.returncode, 0, printed.stderr)
        drawn = time.time()  # not NOW: its clock is discovery's
        html, root = Column.draw(self, feed(json.loads(printed.stdout), modified=drawn), drawn)
        self.assertEqual(rows(root), [("shop", "", "0%", "under 1 min ago", "pu fresh")])
        self.assertEqual(one(root, "pr")["attrs"]["title"], "Live\n0 of 1 order")
        self.assertIn("not checked yet", html, "the stamp claims a check the board never made")
        self.assertNotIn("honest", html, "the stamp claims a check the board never made")

    def test_the_real_board_reads_its_age_whenever_found(self):
        run = ("import time,unittest as u,unittest.mock\nwith u.mock.patch('time.time',return_value=time.time()+%d):\n"
               " from test_calm_column import RealBoard as R\nraise SystemExit(not u.TextTestRunner().run(R(%r)).wasSuccessful())")
        for shift in (120, -3600):
            done = subprocess.run([sys.executable, "-B", "-c", run % (shift, max(n for n in vars(RealBoard) if "test" in n))],
                                  cwd=ROOT, capture_output=True, text=True, timeout=300)
            self.assertEqual(done.returncode, 0, done.stderr)


def load_tests(loader, tests, pattern):  # this file's own tests, never what RealBoard inherits from TickCase
    suite = unittest.TestSuite(loader.loadTestsFromTestCase(case) for case in (Column, Contrast, Narrowest, OldScreen))
    suite.addTests(map(RealBoard, sorted(n for n in vars(RealBoard) if n.startswith("test_"))))
    return suite


def chromium():
    """Playwright's headless Chromium, the newest found, and the environment it starts in (on Linux, its system libraries
    from ~/.cache/ceo-chromium-libs, as the order's proof fetches them); None when there is none that starts."""
    roots = [Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"])] if os.environ.get("PLAYWRIGHT_BROWSERS_PATH") else []
    roots += [Path.home() / ".cache" / "ms-playwright", Path.home() / "Library" / "Caches" / "ms-playwright"]
    found = sorted((p for r in roots for p in r.glob("chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell")),
                   key=lambda p: int(p.parts[-3].rsplit("-", 1)[1]))
    if not found:
        return None, None
    env = dict(os.environ)
    if sys.platform.startswith("linux"):
        libs = Path(os.environ.get("CEO_CHROMIUM_LIBS") or Path.home() / ".cache" / "ceo-chromium-libs")
        env["LD_LIBRARY_PATH"] = f"{libs / 'root' / 'usr' / 'lib' / 'x86_64-linux-gnu'}:{env.get('LD_LIBRARY_PATH', '')}"
        if "not found" in subprocess.run(["ldd", str(found[-1])], env=env, capture_output=True, text=True).stdout:
            return None, None
    return str(found[-1]), env


CHROME, CHROME_ENV = chromium()
MEASURE = """<script type="module">
import {model} from "__UI__/model.js";  // static, so the load Chromium waits for holds them
import {calm} from "__UI__/calm.js";
const m = model(__FEED__, __NOW__), main = document.getElementById("main");
main.innerHTML = calm(m, __NOW__, {open: new Set(["harbor"]), lanes: new Set(["try", "taste", "blocker"]), olds: true});
const out = [];
for (const el of main.querySelectorAll("*")) {
  const runs = [...el.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim());
  if (!runs.length || !el.getClientRects().length) continue;
  const range = document.createRange(), boxes = runs.flatMap(n => { range.selectNodeContents(n); return [...range.getClientRects()]; });
  let opacity = 1;
  for (let at = el; at; at = at.parentElement) opacity *= Number(getComputedStyle(at).opacity);
  out.push({what: el.className || el.tagName, text: runs.map(n => n.textContent.trim()).join(" "), color: getComputedStyle(el).color, opacity,
    exempt: !!el.closest(".hs1, button:disabled"), boxes: boxes.map(b => [b.left, b.top, b.right, b.bottom])});
}
document.body.insertAdjacentHTML("beforeend", `<pre id="measured">${JSON.stringify(out).replace(/&/g, "&amp;").replace(/</g, "&lt;")}</pre>`);
</script>"""


def pixels(png):
    """A PNG Chromium wrote (8 bits, RGB or RGBA, not interlaced) as its width, height and rows of RGB tuples."""
    at, chunks, head = 8, [], None
    while at < len(png):
        size, kind = int.from_bytes(png[at:at + 4], "big"), png[at + 4:at + 8]
        body, at = png[at + 8:at + 8 + size], at + 12 + size
        head = body if kind == b"IHDR" else head
        chunks += [body] if kind == b"IDAT" else []
    width, height, depth, colour, interlace = int.from_bytes(head[:4], "big"), int.from_bytes(head[4:8], "big"), head[8], head[9], head[12]
    assert depth == 8 and colour in (2, 6) and not interlace, head
    step, raw, out, prior = 4 if colour == 6 else 3, zlib.decompress(b"".join(chunks)), [], bytearray(width * (4 if colour == 6 else 3))
    stride = width * step
    for y in range(height):
        kind, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for x in range(stride):
            left, up, corner = line[x - step] if x >= step else 0, prior[x], prior[x - step] if x >= step else 0
            if kind == 4:
                p = left + up - corner
                guess = min((abs(p - left), 0, left), (abs(p - up), 1, up), (abs(p - corner), 2, corner))[2]
            line[x] = (line[x] + (0, left, up, (left + up) // 2, None)[kind] if kind != 4 else line[x] + guess) & 255
        out.append([tuple(line[x:x + 3]) for x in range(0, stride, step)])
        prior = line
    return width, height, out


def luminance(c):
    return sum(w * ((v / 255) / 12.92 if v / 255 <= .03928 else ((v / 255 + .055) / 1.055) ** 2.4) for w, v in zip((.2126, .7152, .0722), c))


def contrast(a, b):
    return (max(luminance(a), luminance(b)) + .05) / (min(luminance(a), luminance(b)) + .05)


@unittest.skipUnless(CHROME and NODE, "Playwright's headless Chromium is not here (npx playwright install chromium-headless-shell), "
                                      "and calm.css's inks are measured in it")
class Contrast(unittest.TestCase):
    def chrome(self, page, *args):
        with tempfile.TemporaryDirectory() as profile:
            return subprocess.run([CHROME, "--no-sandbox", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={profile}",
                                   "--allow-file-access-from-files", "--hide-scrollbars", "--window-size=1440,900", "--force-prefers-reduced-motion",
                                   "--virtual-time-budget=10000", *args, page.as_uri()], capture_output=True, text=True, timeout=600, env=CHROME_ENV)

    def test_every_text_ink_holds_four_and_a_half_to_one_on_the_ground_it_is_drawn_on(self):
        """Each text's colour (its opacity folded in) against the mean of what lies under its glyph boxes once every text is
        transparent: its kind's wash, a button, or the glass, over the aurora. The stamp and a disabled button are exempt."""
        index = (UI / "index.html").read_text()
        board = feed(status("harbor", book(needs=[need("try", "Blocks by the half hour", DAY, shows="https://h.test/a"),
                                                  need("try", "Feedback pins", HOUR), need("blocker", "Sign in", HOUR, act="Sign in")],
                                           intents=[intent("The week", 8, 11, HOUR, grew=3, grew_at=stamp(DAY)), intent("Done", 4, 4, DAY, cut=1)],
                                           checked=MIN, fixes=(3, 1)), asks=[("The budget room", HOUR, dict(kind="taste"))]),
                     # a book of an older kernel, no count, and an ask of an old kind: the list stays within its 500px
                     status("older", book(needs=[need("eye", "Look", HOUR)], intents=[intent("Uncounted")])), status("quarry", book()))
        head = "".join(f'<link rel="stylesheet" href="{(UI / name).as_uri()}">' for name in ("app.css", "front.css", "calm.css"))
        body = index.split("<body>", 1)[1].split("</body>", 1)[0]
        script = MEASURE.replace("__UI__", UI.as_uri()).replace("__FEED__", json.dumps(board)).replace("__NOW__", str(NOW * 1000))
        with tempfile.TemporaryDirectory() as work:
            shown, bare, shot = Path(work, "shown.html"), Path(work, "bare.html"), Path(work, "bare.png")
            shown.write_text(f'<!doctype html><html><head><meta charset="utf-8">{head}{script}</head><body>{body}</body></html>')
            bare.write_text(shown.read_text().replace("</head>", "<style>#main, #main * { color: transparent !important; }</style></head>"))
            dumped = self.chrome(shown, "--dump-dom").stdout
            self.assertIn('<pre id="measured">[', dumped, "Chromium drew no column to measure")
            texts = json.loads(dumped.rsplit('<pre id="measured">', 1)[1].split("</pre>", 1)[0].replace("&lt;", "<").replace("&amp;", "&"))
            self.chrome(bare, f"--screenshot={shot}")
            width, height, grid = pixels(shot.read_bytes())
        self.assertEqual((width, height), (1440, 900))
        kinds = {t["what"] for t in texts}
        self.assertTrue({"lk", "pj", "lt", "pill try", "pill taste", "pf", "pc", "pu fresh", "pn", "oldt", "t", "w", "pq", "hs1", "nc", "glass oldform"} <= kinds, kinds)
        weak = []
        for text in texts:
            under = [grid[y][x] for x0, y0, x1, y1 in text["boxes"] for y in range(max(0, int(y0)), min(height, int(y1)))
                     for x in range(max(0, int(x0)), min(width, int(x1)))]
            ground = tuple(sum(c[i] for c in under) / len(under) for i in range(3))
            parts = [float(n) for n in text["color"][text["color"].index("(") + 1:-1].split(",")]
            alpha = (parts[3] if len(parts) == 4 else 1) * text["opacity"]
            ink = tuple(parts[i] * alpha + ground[i] * (1 - alpha) for i in range(3))
            if contrast(ink, ground) < 4.5 and not text["exempt"]:
                weak.append(f"{text['what']} {text['text']!r}: {contrast(ink, ground):.2f}:1, {text['color']} on {tuple(round(v) for v in ground)}")
        self.assertEqual(weak, [], "a text ink holds less than 4.5:1 on its ground")


NARROW = """<script type="module">
import {model} from "__UI__/model.js";
import {calm} from "__UI__/calm.js";
const main = document.getElementById("main"), box = el => el.getBoundingClientRect();
main.innerHTML = calm(model(__FEED__, __NOW__), __NOW__, {open: new Set(["rhythm"]), lanes: new Set(["try", "taste", "blocker"]), olds: false});
const out = [...main.querySelectorAll(".ln")].filter(ln => ln.getClientRects().length && ln.querySelector(".pill")).map(ln => {
  const lane = box(ln), pill = ln.querySelector(".pill"), b = box(pill), words = box(ln.querySelector(".lw"));
  return {where: ln.closest(".dasks") ? "opened" : "lanes", what: ln.querySelector(".lt").textContent, title: pill.title, text: pill.textContent,
    lane: [lane.left, lane.right], pill: [b.left, b.right], words: words.width, cut: pill.scrollWidth > pill.clientWidth};
});
document.body.insertAdjacentHTML("beforeend", `<pre id="measured">${JSON.stringify({lines: out, wide: document.documentElement.scrollWidth})
  .replace(/&/g, "&amp;").replace(/</g, "&lt;")}</pre>`);
</script>"""


@unittest.skipUnless(CHROME and NODE, "Playwright's headless Chromium is not here (npx playwright install chromium-headless-shell), "
                                      "and the column's narrowest is measured in it")
class Narrowest(unittest.TestCase):
    def test_at_the_windows_narrowest_a_long_act_leaves_its_words_room_and_its_button_stays_in_its_line(self):
        """At tauri.conf.json's minWidth (960 px), in the lanes and in an opened project alike: every button ends inside
        its line, the words beside it keep 300 px or more, and a label cut short is still said whole in its title."""
        window = json.loads((ROOT / "app" / "src-tauri" / "tauri.conf.json").read_text())["app"]["windows"][0]["minWidth"]
        acts = ["Open the signing console on the build host, rotate the distribution certificate and upload the new profile",
                "Approve the payment provider's merchant agreement for the European storefront before Friday's launch"]
        board = feed(status("rhythm", book(needs=[need("blocker", "Renew the signing certificate", 2 * HOUR, act=acts[0], shows="https://r.test/sign"),
                                                  need("try", "The new player", 3 * HOUR, shows="https://r.test/try")],
                                           intents=[intent("App shipping", 1, 3, HOUR)], checked=MIN),
                            asks=[("Can the storefront open?", HOUR, dict(kind="blocker", act=acts[1]))]))
        head = "".join(f'<link rel="stylesheet" href="{(UI / name).as_uri()}">' for name in ("app.css", "front.css", "calm.css"))
        body = (UI / "index.html").read_text().split("<body>", 1)[1].split("</body>", 1)[0]
        script = NARROW.replace("__UI__", UI.as_uri()).replace("__FEED__", json.dumps(board)).replace("__NOW__", str(NOW * 1000))
        with tempfile.TemporaryDirectory() as work:
            page = Path(work, "page.html")
            page.write_text(f'<!doctype html><html><head><meta charset="utf-8">{head}{script}</head><body>{body}</body></html>')
            with tempfile.TemporaryDirectory() as profile:
                dumped = subprocess.run([CHROME, "--no-sandbox", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={profile}",
                                         "--allow-file-access-from-files", "--hide-scrollbars", f"--window-size={window},560", "--virtual-time-budget=10000",
                                         "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=600, env=CHROME_ENV).stdout
        self.assertIn('<pre id="measured">{', dumped, "Chromium drew no column to measure")
        got = json.loads(dumped.rsplit('<pre id="measured">', 1)[1].split("</pre>", 1)[0].replace("&lt;", "<").replace("&amp;", "&"))
        self.assertLessEqual(got["wide"], window, "the column spills at the window's narrowest")
        lines_ = got["lines"]
        self.assertEqual(sorted((one["where"], one["text"]) for one in lines_ if one["text"] in acts),
                         sorted((where, act) for where in ("lanes", "opened") for act in acts), lines_)
        for one in lines_:
            self.assertTrue(one["lane"][0] <= one["pill"][0] and one["pill"][1] <= one["lane"][1], f"a button leaves its line: {one}")
            self.assertGreaterEqual(one["words"], 300, f"the words beside a button lose their room: {one}")
            self.assertEqual((one["cut"], one["title"].startswith(one["text"])), (one["text"] in acts, True), one)


class OldScreen(unittest.TestCase):
    def test_the_old_front_screen_and_every_view_it_replaced_stay_gone(self):
        gone = ["app/ui/front.js", "app/ui/page.js", "app/ui/rows.js", "app/ui/need.js", "app/ui/talk.js", "app/ui/drawers.js",
                "app/ui/page.css", "app/ui/plan.css", "app/ui/rows.css", "app/ui/wall.css", "app/src-tauri/src/chat.rs",
                "app/src-tauri/src/thumbs.rs", "app/src-tauri/src/drawers.rs", "app/drawers", "test_front_page.py",
                "test_project_page.py", "test_chat.py", "test_drawers.py"]
        self.assertEqual([p for p in gone if (ROOT / p).exists()], [], "a part of the old screen is back")
        index = (UI / "index.html").read_text()
        self.assertEqual([line.split('"')[3] for line in index.splitlines() if 'rel="stylesheet"' in line],
                         ["app.css", "front.css", "calm.css", "tell.css", "pin.css", "staff.css"])
        self.assertIn("generate_handler![feed, open_link, remove, tell, tell_thread, pin, staff, staff_run, staff_made, staff_agent]", (ROOT / "app" / "src-tauri" / "src" / "main.rs").read_text())


if __name__ == "__main__":
    unittest.main()
