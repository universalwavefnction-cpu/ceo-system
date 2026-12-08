"""The card's plans, their orders and its map are one commit's: origin's main as the tick fetched it, else the local
main. A pushed order counts at once though nobody merges the folder; a file only written in the folder counts once committed."""
import json, os, subprocess, sys, tempfile, unittest
from datetime import datetime, timezone
from pathlib import Path

KERNEL, FENCE = Path(__file__).resolve().parent, "`" * 3
MAP = "# Live\n\nOutcome: x.\n\n## Map\n### One\n- plans/one.md — the first\n"
ONE = "# One\n- orders/001-first.md — The first.\n"
TWO_ORDERS = ONE + "- orders/002-second.md — The second.\n"

def order(title):
    return f"# {title}\n\n## Goal\nDo it.\n\n## Done when\n{FENCE}bash\ntest -f built\n{FENCE}\n\n## Not asked\nMore.\n"

FIRST = {".gitignore": ".ceo/\n", "orders/001-first.md": order("The first order"), "intents/live.md": MAP,
         "plans/one.md": ONE}

class OneCommit(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name).resolve()
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "CEO_HOME": str(self.tmp / "home"), "PYTHONDONTWRITEBYTECODE": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t.invalid"}

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, repo, files, message):
        for path, text in files.items():
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text(text)
        if message:
            self.git(repo, "add", "-A")
            self.git(repo, "commit", "-qm", message)

    def board(self, repo):
        out = self.tmp / f"{repo.name}.json"
        done = subprocess.run([sys.executable, "-B", str(KERNEL / "ceo.py"), "board", "--name", "scratch", "--host",
                               "here", "--out", str(out)], cwd=repo, env=self.env, capture_output=True, text=True,
                              timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        found = json.loads(out.read_text())
        [intent] = [one for one in found["maps"] if one["open"]]
        return found, {stage["title"]: [(row["number"], row["state"]) for row in stage["orders"]]
                       for stage in intent["stages"]}

    def test_a_pushed_order_and_plan_count_at_once_while_the_folder_stays_behind(self):
        origin, repo, desk = self.tmp / "origin.git", self.tmp / "project", self.tmp / "elsewhere"
        self.git(self.tmp, "init", "-q", "--bare", "-b", "main", str(origin))
        self.git(self.tmp, "clone", "-q", str(origin), str(repo))
        self.commit(repo, FIRST, "one plan, one order, one map")
        self.git(repo, "push", "-q", "origin", "main")
        self.git(self.tmp, "clone", "-q", str(origin), str(desk))
        self.commit(desk, {"orders/002-second.md": order("The second order"), "plans/one.md": TWO_ORDERS,
                           "orders/003-other.md": order("The other plan's order"),
                           "plans/two.md": "# Two\n- orders/003-other.md — The other.\n",
                           "intents/live.md": MAP + "### Two\n- plans/two.md — the second\n"}, "a plan, an order, a map")
        self.git(desk, "push", "-q", "origin", "main")
        self.git(repo, "fetch", "-q", "origin")  # as the tick fetches: the folder's main and files stay behind
        self.assertFalse((repo / "plans" / "two.md").exists())
        found, stages = self.board(repo)
        self.assertEqual(stages, {"One": [("001", "queued"), ("002", "queued")], "Two": [("003", "queued")]})
        self.assertEqual({one["plan"]: one["orders"] for one in found["wave"]["every"]},
                         {"plans/one.md": 2, "plans/two.md": 1})
        pushed = datetime.fromtimestamp(int(self.git(desk, "log", "-1", "--format=%ct")), timezone.utc).isoformat()
        self.assertEqual({one["plan"]: one["filed"] for one in found["wave"]["plans"]}["plans/two.md"], pushed)

    def test_with_no_origin_the_local_main_counts_and_a_written_file_waits_for_its_commit(self):
        alone = self.tmp / "alone"
        alone.mkdir()
        self.git(alone, "init", "-q", "-b", "main")
        self.commit(alone, FIRST, "one plan, one order, one map")
        self.commit(alone, {"orders/002-second.md": order("The second order"), "plans/one.md": TWO_ORDERS}, None)
        self.assertEqual(self.board(alone)[1], {"One": [("001", "queued")]})
        self.git(alone, "add", "-A")
        self.git(alone, "commit", "-qm", "the second order")
        self.assertEqual(self.board(alone)[1], {"One": [("001", "queued"), ("002", "queued")]})

    def local(self):
        repo = self.tmp / "local"
        repo.mkdir()
        self.git(repo, "init", "-q", "-b", "main")
        return repo

    def test_a_cut_marker_only_on_disk_waits_for_its_commit(self):
        repo = self.local()
        self.commit(repo, FIRST, "one plan, one order, one map")
        self.commit(repo, {"orders/001-first.cut": "cut\n"}, None)
        found, stages = self.board(repo)
        self.assertEqual((found["wave"]["every"][0]["cut"], stages), (0, {"One": [("001", "queued")]}))
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", "cut the order")
        with self.assertRaises(ValueError):  # its one order cut, the intent is finished and no open one is left
            self.board(repo)
        [intent] = json.loads((self.tmp / f"{repo.name}.json").read_text())["maps"]
        self.assertEqual((intent["open"], intent["closed"], [(row["number"], row["state"]) for row in intent["stages"][0]["orders"]]),
                         (False, "finished", [("001", "cut")]))

    def test_a_plan_named_in_unicode_is_read_though_git_quotes_paths(self):
        repo = self.local()
        self.git(repo, "config", "core.quotePath", "true")
        self.commit(repo, {**{k: v for k, v in FIRST.items() if k != "plans/one.md"}, "plans/caf\u00e9.md": ONE,
                           "intents/live.md": MAP.replace("plans/one.md", "plans/caf\u00e9.md")}, "a unicode plan")
        self.assertEqual(self.board(repo)[1], {"One": [("001", "queued")]})

    def test_a_plan_a_merge_commit_adds_is_filed_when_merged(self):
        repo = self.local()
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "start")
        self.git(repo, "checkout", "-qb", "side")
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "side")
        self.git(repo, "checkout", "-q", "main")
        self.git(repo, "merge", "-q", "--no-ff", "--no-commit", "side")
        self.commit(repo, FIRST, "join side and file the plan")
        merged = datetime.fromtimestamp(int(self.git(repo, "log", "-1", "--format=%ct")), timezone.utc).isoformat()
        self.assertEqual({one["plan"]: one["filed"] for one in self.board(repo)[0]["wave"]["plans"]},
                         {"plans/one.md": merged})

    def test_a_carriage_return_plan_still_holds_the_orders_another_plan_waits_for(self):
        repo = self.local()
        self.commit(repo, {**FIRST, "orders/002-second.md": order("The second order"),
                           "plans/one.md": ONE.replace("\n", "\r"),
                           "plans/two.md": "# Two\n- orders/002-second.md after 001\n",
                           "intents/live.md": MAP + "- plans/two.md — the second\n"}, "a CR-only plan")
        found = self.board(repo)[0]
        [stage] = [one for one in found["maps"] if one["open"]][0]["stages"]
        self.assertEqual({row["plan"]: row["orders"] for row in stage["plans"]}, {"plans/one.md": 1, "plans/two.md": 1})

    def test_a_committed_plan_symlink_stays_filed_on_the_map_and_the_wave(self):
        repo = self.local()
        self.git(repo, "config", "core.symlinks", "true")
        self.commit(repo, {**FIRST, "plans/target.txt": "# Plan source\n"}, None)
        (repo / "plans" / "one.md").unlink()
        (repo / "plans" / "one.md").symlink_to("target.txt")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", "a plan symlink")
        found = self.board(repo)[0]
        [stage] = [one for one in found["maps"] if one["open"]][0]["stages"]
        self.assertEqual([row["stands"] for row in stage["plans"]], ["filed"])
        self.assertEqual([one["plan"] for one in found["wave"]["every"]], ["plans/one.md"])

    def test_a_committed_plan_submodule_stays_filed_on_the_map_and_the_wave(self):
        child = self.tmp / "child"
        child.mkdir()
        self.git(child, "init", "-q", "-b", "main")
        self.git(child, "commit", "-qm", "a submodule commit", "--allow-empty")
        repo = self.local()
        self.git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", "../child", "plans/module.md")
        self.commit(repo, {"intents/live.md": "# Live\n\n## Map\n### Stage\n- plans/module.md\n"}, "a plan submodule")
        found = self.board(repo)[0]
        [stage] = [one for one in found["maps"] if one["open"]][0]["stages"]
        self.assertEqual([row["stands"] for row in stage["plans"]], ["filed"])
        self.assertEqual([one["plan"] for one in found["wave"]["every"]], ["plans/module.md"])

if __name__ == "__main__":
    unittest.main()
