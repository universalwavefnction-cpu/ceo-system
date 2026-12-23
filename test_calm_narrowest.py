"""The calm column at the app's narrowest window (tauri.conf.json's minWidth), measured in Playwright's headless
Chromium with test_calm_column's helpers: a long action label stays inside its line, leaves its words room, and is
still said whole in its title."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_calm_column import CHROME, CHROME_ENV, HOUR, MIN, NODE, NOW, ROOT, UI, book, feed, intent, need, status


NARROW = """<script type="module">
import {model} from "__UI__/model.js";
import {calm} from "__UI__/calm.js";
const main = document.getElementById("main"), box = el => el.getBoundingClientRect();
main.innerHTML = calm(model(__FEED__, __NOW__), __NOW__, {open: new Set(["rhythm"]), more: true, lanes: new Set(["try", "taste", "blocker"]), olds: false});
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
        head = "".join(f'<link rel="stylesheet" href="{(UI / name).as_uri()}">' for name in ("app.css", "front.css", "calm.css", "place.css"))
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


if __name__ == "__main__":
    unittest.main()
