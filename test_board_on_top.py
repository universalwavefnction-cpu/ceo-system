"""The orders on top of the plan: every order family still to land that no open intent's map lists is in the status file's
`on_top` once, by its latest round, in the map's words; the app's rules count it beside the share, never in it, the sheet
lists it after the plan's stages, and the CEO's tile says the count. The real `ceo.py board` and the app's rules in Node."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

KERNEL = Path(__file__).resolve().parent
FENCE = "`" * 3
SHOW = """import {model} from %s; import {plan} from %s; import {desk} from %s;
const feed = {dir: "", files: [{name: "scratch.json", modified: %d, text: process.argv[1]}]};
const m = model(feed, %d), one = m.ceos[0];
process.stdout.write(JSON.stringify({top: one.top, fleet: m.fleet.top, map: one.map && [one.map.landed, one.map.all],
  sheet: plan(one, "", false), desk: desk(m, "", "")}));"""


def order(title, head=""):
    return f"# {title}\n{head}\n## Goal\nDo it.\n\n## Done when\n{FENCE}bash\ntest -f built\n{FENCE}\n\n## Not asked\nMore.\n"


class OnTop(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo, self.out = self.tmp / "project", self.tmp / "status"
        self.repo.mkdir()
        self.out.mkdir()
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "CEO_HOME": str(self.tmp / "home"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid"}
        self.assertTrue(shutil.which("node"), "the app's rules run in Node")
        self.git("init", "-q", "-b", "main")
        self.write(".gitignore", ".ceo/\n")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def write(self, path, text):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def board(self):
        done = subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "board", "--name", "scratch", "--host",
                               "here", "--out", str(self.out / "scratch.json")], cwd=self.repo, env=self.env,
                              capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads((self.out / "scratch.json").read_text())

    def show(self):
        at = int((self.out / "scratch.json").stat().st_mtime)
        ui = [json.dumps((KERNEL / "app" / "ui" / name).as_uri()) for name in ("model.js", "plan.js", "wall.js")]
        done = subprocess.run(["node", "--input-type=module", "-e", SHOW % (*ui, at, at * 1000), "--",
                               (self.out / "scratch.json").read_text()], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        seen = json.loads(done.stdout)
        seen["card"] = seen["desk"].split('data-ceo="scratch"', 1)[1].split("</button>", 1)[0]
        return seen

    def test_each_order_still_to_land_off_the_open_maps_is_on_top_once_and_never_in_the_share(self):
        for slug in ("001-landed", "002-mapped", "003-loose", "004-alone", "005-cut", "006-swept", "007-asked",
                     "008-held", "009-first", "010-by-hand"):
            self.write(f"orders/{slug}.md", order(f"The {slug} order"))
        self.write("orders/009-round-2.md", order("The 009 order, its second round",
                                                  "\nORDER: 009\nROUND: 2\nREPLACES: orders/009-first.md\n"))
        self.write("orders/005-cut.cut", "Spent.\n")
        self.write("plans/mapped.md", "# Mapped\n- orders/001-landed.md — Landed.\n- orders/002-mapped.md — Mapped.\n")
        self.write("plans/loose.md", "# Loose\n- orders/003-loose.md — A plan no open intent names.\n")
        self.write("intents/live.md", "# Live\n\nOutcome: x.\n\n## Map\n### One\n- plans/mapped.md — the first\n")
        self.write("intents/old.md", "# Old\n\n## Map\n### Gone\n- plans/loose.md — a closed intent's alone\n")
        self.write("intents/old.closed", "Its proof is met.\n")
        self.commit("two intents, two plans, eleven orders")
        merged = self.git("rev-parse", "HEAD")
        self.write(".ceo/runs/001-landed/result.json", json.dumps(
            {"order": "orders/001-landed.md", "state": "done", "merged": merged}))
        self.write(".ceo/runs/008-held/result.json", json.dumps({"order": "orders/008-held.md", "state": "failed"}))
        self.write(".ceo/waiting/007-asked.json", json.dumps(
            {"order": "orders/007-asked.md", "title": "007-asked", "question": "Which way?",
             "choices": [{"pick": "cut", "text": "cut"}], "time": "2026-11-20T08:00:00+00:00"}))
        self.write(".ceo/swept/006-swept", "")  # a swept round never runs again
        self.write(".ceo/landed-by-hand/010-by-hand", "")
        found = self.board()
        self.assertEqual(found["on_top"], [
            dict(number="003", title="The 003-loose order", state="queued"),
            dict(number="004", title="The 004-alone order", state="queued"),
            dict(number="008", title="The 008-held order", state="held"),
            dict(number="009", title="The 009 order, its second round", state="queued")])
        self.assertNotIn("left", found["wave"])
        seen = self.show()
        self.assertEqual(([one["number"] for one in seen["top"]], seen["fleet"]), (["003", "004", "008", "009"], 4))
        self.assertEqual(seen["map"], [1, 2], "the orders on top moved the share")
        sheet = seen["sheet"]
        self.assertEqual((sheet.count("data-top-order="), sheet.count("data-map-order=")), (4, 2), sheet)
        self.assertLess(sheet.index("data-map-order="), sheet.index("data-top-order="))
        self.assertLess(sheet.rindex('data-fold="intent:'), sheet.index('data-fold="on-top" data-drawn="shut">'), sheet)
        self.assertTrue(all(sheet.index('data-fold="on-top"') < at < sheet.index("</details>", at) for at in [
            n for n in range(len(sheet)) if sheet.startswith("data-top-order=", n)]), "an order on top is outside its closed fold")
        self.assertIn("None of them count in the percentage", sheet)
        self.assertIn("data-share", seen["card"])
        self.assertEqual(seen["card"].count('data-on-top="4">On top<b>+4 <small>more<'), 1, seen["card"])
        # With no intent open every order still to land is on top, the mapped one too, and the tile says the count.
        self.write(".ceo/runs/008-held/result.json", json.dumps(
            {"order": "orders/008-held.md", "state": "done", "merged": merged}))
        self.write("intents/live.closed", "Done.\n")
        self.commit("no intent is open")
        self.assertEqual([one["number"] for one in self.board()["on_top"]], ["002", "003", "004", "009"])
        seen = self.show()
        self.assertIn("data-no-plan", seen["card"])
        self.assertEqual(seen["card"].count('data-on-top="4">Orders<b>4 <small>orders<'), 1, seen["card"])

    def test_nothing_on_top_draws_no_section_and_the_tile_says_none(self):
        self.write("orders/001-mapped.md", order("The mapped order"))
        self.write("plans/mapped.md", "# Mapped\n- orders/001-mapped.md — Mapped.\n")
        self.write("intents/live.md", "# Live\n\nOutcome: x.\n\n## Map\n### One\n- plans/mapped.md — the first\n")
        self.commit("one intent, its one order")
        self.assertEqual(self.board()["on_top"], [])
        seen = self.show()
        self.assertEqual((seen["top"], seen["fleet"]), ([], 0))
        self.assertNotIn("data-on-top", seen["sheet"])
        self.assertIn('data-on-top="0">On top<b>+0 <small>more<', seen["card"])

    def test_a_replacement_under_a_new_number_its_open_plan_shows_is_not_on_top(self):
        self.write("orders/001-original.md", order("Original"))
        self.write("orders/002-replacement.md", order("Replacement", "\nROUND: 2\nREPLACES: orders/001-original.md\n"))
        self.write("plans/main.md", "# Main\n- orders/001-original.md\n")
        self.write("intents/open.md", "# Open\n\n## Map\n### First\n- plans/main.md\n")
        self.commit("a plan lists the original; its replacement carries another number")
        found = self.board()
        mapped = [row["title"] for one in found["maps"] if one["open"] for stage in one["stages"] for row in stage["orders"]]
        self.assertEqual((mapped, found["on_top"]), (["Replacement"], []))

    def test_an_unfiled_plan_order_sharing_an_earlier_rounds_number_leaves_the_replacement_on_top(self):
        self.write("orders/001-first.md", order("First"))
        self.write("orders/002-replacement.md", order("Replacement", "\nROUND: 2\nREPLACES: orders/001-first.md\n"))
        self.write("drafts/orders/001-separate.md", order("Separate"))
        self.write("plans/main.md", "# Main\n- orders/001-separate.md — Separate planned work\n")
        self.write("intents/open.md", "# Open\n\n## Map\n### Work\n- plans/main.md\n")
        self.commit("the map's plan lists another order 001, still in drafts")
        self.assertEqual([(one["number"], one["title"]) for one in self.board()["on_top"]], [("002", "Replacement")])

    def test_a_recorded_merge_main_does_not_hold_stays_on_top(self):
        self.write("orders/001-delivery.md", order("Deliver"))
        self.write("plans/delivery.md", "# Delivery\n- orders/001-delivery.md\n")
        self.commit("a plan no intent names")
        branch = self.git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "kept on a branch")
        self.git("update-ref", "refs/heads/kept", branch)
        self.write(".ceo/runs/001-delivery/result.json", json.dumps(dict(order="orders/001-delivery.md", state="done",
                                                                         head=branch, merged=branch)))
        found = self.board()
        self.assertFalse(found["wave"]["orders"][0]["merged"])
        self.assertEqual([one["number"] for one in found["on_top"]], ["001"])


if __name__ == "__main__":
    unittest.main()
