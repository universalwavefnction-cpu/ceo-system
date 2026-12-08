"""The second counter, tools/recount.py, beside the board: an order whose newest round is cut is needed while an earlier round
may still land, one recount reads each record once, and the pull keeps why a recount gave no count. Scratch projects only;
the real board and recount in subprocesses."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

from test_board_on_top import order
from tools import fleet

KERNEL = Path(__file__).resolve().parent
FIRST, SECOND, LAST = "001-first", "001-round-2", "001-round-3"
LATER = "### Later\n- A department\n"  # a stage naming no plan keeps each intent here open, its landed rows counted
RESULT, REVIEW = f".ceo/runs/{SECOND}/result.json", f".ceo/runs/{SECOND}/review.json"
# At the recount's first lookup of the old merge the stand-in replaces one file; every git answer is real git's.
SWAP = """import os, sys
from pathlib import Path
if sys.argv[1] == "rev-parse" and sys.argv[-1] == os.environ["SWAP_AT"] + "^{commit}":
    path = Path(os.environ["SWAP_FILE"])
    fresh = path.with_suffix(".new")
    fresh.write_text(os.environ["SWAP_TEXT"])
    fresh.replace(path)
os.execv(os.environ["SWAP_GIT"], ["git", *sys.argv[1:]])
"""


class Rounds(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_NOSYSTEM": "1", "CEO_HOME": str(self.tmp / "home"), "GIT_AUTHOR_NAME": "t",
                    "GIT_AUTHOR_EMAIL": "t@t.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid",
                    "PYTHONDONTWRITEBYTECODE": "1"}
        self.repo = self.tmp / "shop"
        self.repo.mkdir()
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
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def recount(self, **env):
        return subprocess.run([sys.executable, "-I", str(KERNEL / "tools" / "recount.py")], cwd=self.repo,
                              env={**self.env, **env}, capture_output=True, text=True, timeout=120)

    def counted(self, **env):
        done = self.recount(**env)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        found = json.loads(done.stdout)
        return found["landed"], found["all"]

    def board(self):
        done = subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "board", "--name", "shop", "--host", "here"],
                              cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        states = [row["state"] for one in json.loads(done.stdout)["maps"] if one["open"] for stage in one["stages"] for row in stage["orders"]]
        return states.count("landed"), len(states) - states.count("cut")

    def both(self, landed, every, why=None):
        self.assertEqual((self.board(), self.counted()), ((landed, every),) * 2, why)

    def refused(self, path):
        done = self.recount()
        self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", f"recount: {path} holds no record\n"))

    def result(self, path=RESULT, **more):
        self.write(path, json.dumps(dict(state="done", head=self.head, **more)))

    def review(self, **more):
        self.write(REVIEW, json.dumps(dict(dict(verdict="survives", commit=self.head), **more)))

    def cut_newest(self):
        """Three rounds of one order on the map, the newest cut; the second is built, with no record of its run yet."""
        self.write(f"orders/{FIRST}.md", order("One"))
        for slug, no, before in ((SECOND, 2, FIRST), (LAST, 3, SECOND)):
            self.write(f"orders/{slug}.md", order("One", f"\nROUND: {no}\nREPLACES: orders/{before}.md\n"))
        self.write(f"orders/{LAST}.cut", "Spent.\n")
        self.write("plans/a.md", f"# A\n- orders/{SECOND}.md — It.\n")
        self.write("intents/live.md", "# L\n\n## Map\n### One\n- plans/a.md\n" + LATER)
        main = self.commit("base")
        self.head = self.git("commit-tree", "HEAD^{tree}", "-p", main, "-m", "built")
        self.git("update-ref", f"refs/heads/order/{SECOND}", self.head)

    def test_an_earlier_round_that_can_land_keeps_an_order_whose_newest_round_is_cut(self):
        self.cut_newest()
        self.both(0, 0, "no run")
        self.review()
        self.both(0, 0, "a review and no result")
        self.result()
        self.both(0, 1, "reviewed")
        (self.repo / ".ceo/swept").mkdir()
        (self.repo / RESULT).replace(self.repo / f".ceo/swept/{SECOND}")
        self.both(0, 1, "reviewed by the result an old sweep kept")
        (self.repo / f".ceo/swept/{SECOND}").write_text("")
        self.both(0, 0, "a bare sweep mark names no head")
        self.result()
        self.both(0, 1, "its result is read before the sweep mark")

    def test_an_earlier_round_that_can_no_longer_land_keeps_nothing(self):
        self.cut_newest()
        self.result()
        for said in (dict(verdict="fails"), dict(commit=self.git("rev-parse", "main")), dict(commit=None)):
            self.review(**said)
            self.both(0, 0, said)
        (self.repo / REVIEW).unlink()
        self.both(0, 0, "its review is gone")
        self.review()
        for said in (dict(attention="look"), dict(cleared=True)):
            self.result(**said)
            self.both(0, 0, said)
        for head in (None, ""):
            self.write(RESULT, json.dumps(dict(state="done", head=head)))
            self.review(commit=head)
            self.both(0, 0, "it names no head")
        self.result()
        self.review()
        self.both(0, 1, "every mark taken back")
        self.write(f"orders/{SECOND}.cut", "Spent too.\n")
        self.commit("cut the second round")
        self.both(0, 0, "it is cut too")

    def test_an_earlier_round_that_merges_lands_the_order(self):
        self.cut_newest()
        self.result()
        self.review()
        self.both(0, 1)
        self.git("merge", "-q", "--no-ff", "-m", "land it", self.head)
        self.result(merged=self.git("rev-parse", "main"))
        self.both(1, 1)
        self.write(REVIEW, "{")
        self.both(1, 1, "a landed order's review is not asked for")

    def test_an_earlier_round_whose_review_holds_no_record_refuses(self):
        self.cut_newest()
        self.result()
        for said in ("", "{", "[]", "null"):
            self.write(REVIEW, said)
            self.refused(REVIEW)
        self.review()
        self.write(f".ceo/runs/{FIRST}/review.json", "{")  # another round that is not cut, beside one that can land
        self.refused(f".ceo/runs/{FIRST}/review.json")
        (self.repo / f".ceo/runs/{FIRST}/review.json").unlink()
        self.write(f".ceo/runs/{LAST}/review.json", "{")  # a cut round is never asked for its review
        self.both(0, 1)
        self.git("rm", "-q", f"orders/{LAST}.cut")
        self.commit("the newest round goes on")
        self.write(REVIEW, "{")
        self.both(0, 1, "nor is an order whose newest round is not cut")

    def test_a_recount_that_gives_no_count_leaves_its_why_on_the_file(self):
        main = "a" * 40
        good = dict(main=main, at="2026-11-25T00:00:00+00:00", stages=3, landed=5, all=11)
        out = json.dumps(dict(ceo="shop", status={}, wave={}, main=main, rows="\ud800"), indent=2).encode() + b"\n"
        entry, board = dict(name="shop", host="here", folder=str(self.repo), python=sys.executable), self.tmp / "board"
        board.mkdir()
        for said, why in (((b"", "timed out after 1 s"), "the recount timed out after 1 s"), ((b"{", None), "no counts"),
                          ((b"[" * 100000, None), "no counts"), ((b"[]", None), "no counts"),
                          ((dict(good, all=True), None), "no whole numbers"), ((dict(good, landed=1.0), None), "no whole"),
                          ((dict(good, stages=-1), None), "no whole"), ((dict(good, at=None), None), "no time"),
                          ((dict(good, main="b" * 40), None), "another commit"), ((dict(good, more=1), None), "")):
            told = json.dumps(said[0]).encode() if isinstance(said[0], dict) else said[0]
            with self.subTest(said=said), patch.object(fleet, "attempt", side_effect=[(out, None), (told, said[1])]):
                self.assertIsNone(fleet.pull_one(entry, board, 1))
                file = json.loads((board / "shop.json").read_bytes())
                check = file.pop("check")
                self.assertEqual(file, json.loads(out))
                self.assertIn(why, check["why"]) if why else self.assertEqual(check, good)

    def test_a_record_only_the_signing_tree_asks_for_and_which_holds_none_keeps_the_scope_both_counters_know(self):
        self.commit("before")
        self.write("orders/001-old.md", order("Old"))
        self.write("plans/p.md", "# P\n- orders/001-old.md\n")
        self.write("intents/live.md", "# Live\n\n## Map\n### One\n- plans/p.md\n")
        self.commit("signed")
        for slug in ("002-new", "003-extra"):
            self.write(f"orders/{slug}.md", order(slug))
        self.write("plans/p.md", "# P\n- orders/002-new.md\n- orders/003-extra.md\n")
        self.commit("scope grows")
        want = {"intents/live.md": dict(signed=1, added=1, cut=0)}
        for path, text in ((".ceo/runs/001-old/result.json", "{"), (".ceo/swept/001-old", "[]")):
            self.write(path, text)
            with self.subTest(path=path):
                done = subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "board", "--name", "shop", "--host", "here"],
                                      cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=600)
                self.assertEqual({one["intent"]: one["scope"] for one in json.loads(done.stdout)["maps"] if one["open"]}, want)
                self.assertEqual(json.loads(self.recount().stdout)["scopes"], want, "a stale record erased the signing scope")

    def two_stages(self):
        self.write("orders/001-one.md", order("One"))
        self.write("plans/a.md", "# A\n- orders/001-one.md — It.\n")
        self.write("intents/live.md", "# L\n\n## Map\n### One\n- plans/a.md\n### Two\n- plans/a.md\n" + LATER)
        main = self.commit("base")
        return main, self.git("commit-tree", "HEAD^{tree}", "-p", main, "-m", "never on main")

    def swapping(self, path, at, text):
        """The environment in which the file path becomes text while a recount runs."""
        shim = self.tmp / "bin" / "git"
        shim.parent.mkdir()
        shim.write_text(f"#!{sys.executable}\n{SWAP}")
        shim.chmod(0o755)
        return dict(SWAP_GIT=shutil.which("git"), SWAP_AT=at, SWAP_FILE=str(self.repo / path), SWAP_TEXT=text,
                    PATH=f"{shim.parent}{os.pathsep}{os.environ['PATH']}")

    def test_record_once_a_result_replaced_midway_counts_the_same_in_both_stages(self):
        self.record_once(".ceo/runs/001-one/result.json")

    def test_record_once_a_sweep_mark_replaced_midway_counts_the_same_in_both_stages(self):
        self.record_once(".ceo/swept/001-one")

    def record_once(self, path):
        main, side = self.two_stages()
        self.write(path, json.dumps(dict(state="done", merged=side[:12])))
        self.both(0, 2)
        env = self.swapping(path, side[:12], json.dumps(dict(state="done", merged=main)))
        self.assertEqual(self.counted(**env), (0, 2))
        self.assertIn(main, (self.repo / path).read_text(), "the record was replaced while the recount ran")
        self.both(2, 2, "the next recount")

    def test_record_once_a_review_replaced_midway_counts_the_same_in_both_stages(self):
        self.cut_newest()
        self.write("plans/b.md", f"# B\n- orders/{SECOND}.md — It.\n- orders/002-two.md — Between.\n- orders/{FIRST}.md — It.\n")
        self.write("orders/002-two.md", order("Two"))
        self.write("intents/live.md", "# L\n\n## Map\n### One\n- plans/b.md\n" + LATER)
        self.commit("two lines of one order, another between")
        side = self.git("commit-tree", "HEAD^{tree}", "-m", "never on main")
        self.write(".ceo/runs/002-two/result.json", json.dumps(dict(merged=side[:12])))
        self.result()
        self.review()
        self.both(0, 3)
        failed = json.dumps(dict(verdict="fails", commit=self.head))
        self.assertEqual(self.counted(**self.swapping(REVIEW, side[:12], failed)), (0, 3))
        self.both(0, 1, "the next recount")


if __name__ == "__main__":
    unittest.main()
