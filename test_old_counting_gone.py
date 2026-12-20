"""The book is the only count: no file or name of the old counting (the kernel's number, the Map's scope and changes, the
app's old wall and sheet, the second counter) comes back to the code, and no figure of it to a status file the board
prints or the pull writes. A scratch project; the real board and pull in subprocesses."""
import json, re, subprocess, sys, unittest
from pathlib import Path

from test_ceo import order_text
from test_tick import TickCase

ROOT = Path(__file__).resolve().parent
GONE = ["tools/recount.py", "tools/recount_mirror.py", "app/ui/wall.js", "app/ui/plan.js", "app/ui/jobs.js", "app/menubar/panel.py"]
NAMES = ["number_of", "live_intent", "map_changes", "map_lines", "signed_at", "makers", "scopes", "recount", "recount_mirror",
         "numberOf", "sheetOf", "checkOf", "mapOf", "estimateOf", "lookOf", "jobsTab", "pageJobs"]
LIVE = "# Live\n\n## Map\n### Now\n- plans/live.md — the work\n  - The first step #a\n  - The second step #b\n"


def code():
    """Every file of the kernel's code: top-level modules but tests, tools/, app/ui and app/menubar."""
    tops = [p for p in ROOT.glob("*.py") if not p.name.startswith("test_")]
    return tops + [p for folder in ("tools", "app/ui", "app/menubar") for p in sorted((ROOT / folder).glob("*"))
                   if p.is_file() and p.suffix in (".py", ".js", ".mjs", ".sh", ".css", ".html")]


class Gone(TickCase):
    def test_no_name_of_the_old_counting_returns_in_the_code(self):
        self.assertEqual([p for p in GONE if (ROOT / p).exists()], [], "a file of the old counting is back")
        found = sorted(f"{p.relative_to(ROOT)}: {name}" for p in code() for name in NAMES
                       if re.search(rf"(?<![\w.]){re.escape(name)}(?!\w)", p.read_text(encoding="utf-8", errors="replace")))
        self.assertEqual(found, [], "a name of the old counting is back in the code")

    def test_a_status_file_printed_and_pulled_carries_the_book_and_no_old_figure(self):
        for folder in ("intents", "plans"):
            (self.repo / folder).mkdir()
        (self.repo / "intents/live.md").write_text(LIVE)
        (self.repo / "plans/live.md").write_text("# Live\n- orders/001-a.md\n")
        (self.repo / "orders/001-a.md").write_text(order_text("test -f built", title="A").replace(
            "\n## Goal", "\nServes: intents/live.md #a finishes\n\n## Goal", 1))
        self.git("add", "-A")
        self.git("commit", "-qm", "filed")
        home = Path(self.env["CEO_HOME"])
        home.mkdir(parents=True, exist_ok=True)
        (home / "fleet.json").write_text(json.dumps({"ceos": [{"name": "shop", "host": "lab", "folder": str(self.repo),
                                                                "python": sys.executable}]}))
        printed = self.ceo("board", "--name", "shop", "--host", "lab")
        self.assertEqual(printed.returncode, 0, printed.stderr)
        pulled = subprocess.run([sys.executable, str(ROOT / "tools" / "fleet.py"), "pull"], env=self.env, capture_output=True,
                                text=True, timeout=300)
        self.assertEqual(pulled.returncode, 0, pulled.stdout + pulled.stderr)
        files = {"printed": json.loads(printed.stdout), "pulled": json.loads((home / "board" / "shop.json").read_text())}
        for how, one in files.items():
            self.assertEqual([k for k in ("number", "check") if k in one], [], f"the {how} file carries an old figure")
            self.assertEqual([k for m in one["maps"] for k in ("scope", "changes") if k in m], [], f"a map of the {how} file does")
            self.assertEqual([s["key"] for s in one["book"]["intents"][0]["steps"]], ["#a", "#b"], f"the {how} file has no book")
        self.assertEqual(list(files["pulled"]), list(files["printed"]), "the pull added or dropped a key")


def load_tests(loader, tests, pattern):  # only this file's own two, never what Gone inherits
    return unittest.TestSuite(map(Gone, sorted(n for n in vars(Gone) if n.startswith("test_"))))


if __name__ == "__main__":
    unittest.main()
