"""The wave board: a CEO's status file from a repository carried by the real tick and its filed plans, and the verb that
writes it, which takes --name alone."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ceo_base import claim, sign
from test_ceo import order_text
from test_tick import CEO, TickCase

AT = datetime(2026, 10, 18, 11, 0, tzinfo=timezone(timedelta(hours=2)))  # the desk's time, in its own zone
FRESH = (AT - timedelta(minutes=1)).isoformat()


def order(number, round_=1, merged=False, cut=False, stalled=False):
    """A wave order of a status file, as `board --name` writes one."""
    return dict(number=number, order=f"orders/{number}-x.md", latest=f"{number}-x", round=round_,
                title=f"Order {number}", merged=merged, cut=cut, stalled=stalled)


def row(slug, state, **said):
    """A row of `status --json`."""
    return dict(slug=slug, order=f"orders/{slug}.md", sentence=f"{slug}.", since="2026-10-18T07:00:00+00:00",
                state=state, **said)


def status(name, host, orders, rows, tick=FRESH, plans=("A wave",)):
    return dict(ceo=name, host=host, time=FRESH, last_tick=tick, status=dict(rows=rows, agents=[], awake=False),
                wave=dict(plans=[dict(plan=f"plans/{n}.md", title=title, filed=FRESH) for n, title in enumerate(plans)],
                          orders=orders))


class StatusFile(TickCase):
    def setUp(self):
        super().setUp()
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"

    def file_plans(self, plans):
        """Each plan filed in a commit of its own, at its day of October 2026."""
        (self.repo / "plans").mkdir(exist_ok=True)
        for day, name, text in plans:
            (self.repo / "plans" / f"{name}.md").write_text(text)
            self.git("add", "plans")
            subprocess.run(["git", "commit", "-qm", f"File plans/{name}.md"], cwd=self.repo, check=True,
                           env={**self.env, "GIT_COMMITTER_DATE": f"2026-10-{day}T08:00:00+00:00"})

    def test_the_status_file_holds_status_json_the_last_tick_and_the_wave_by_family(self):
        rounds = {"001-old": "", "002-new": "", "002-new-round-2": "ROUND: 2\nREPLACES: orders/002-new.md\n",
                  "003-next": ""}
        for slug, header in rounds.items():
            (self.repo / "orders" / f"{slug}.md").write_text(f"# The {slug} order\n{header}"
                                                             + order_text("test -f built", title=""))
        self.git("add", "-A")
        self.git("commit", "-qm", "orders")
        self.file_plans([(16, "old", "# The old wave\n- orders/001-old.md — Old.\n"),  # the newer plainly newer
                         (17, "new", "# The new wave\nat once 2\n- orders/002-new.md — New.\n"
                                     "- orders/003-next.md — Next.\n")])
        self.idle_tick()  # a real pass stamps STATUS.md; with no login, nothing starts
        ceo, main = self.repo / ".ceo", self.git("rev-parse", "HEAD")  # order 001's merge, a commit on main
        for path, record in {
                "runs/001-old/result.json": {"order": "orders/001-old.md", "title": "Old", "state": "done",
                                             "merged": main, "ended": FRESH},
                "runs/002-new/result.json": {"order": "orders/002-new.md", "title": "New", "state": "failed",
                                             "reason": "its test does not pass", "ended": FRESH},
                "waiting/002-new-round-2.json": {"order": "orders/002-new-round-2.md", "title": "New, round 2",
                                                 "question": "Round 3 against a cap of 3?", "time": FRESH,
                                                 "choices": [{"pick": "cut", "text": "cut"}]}}.items():
            (ceo / path).parent.mkdir(parents=True, exist_ok=True)
            (ceo / path).write_text(json.dumps(record))

        def files():
            return {path: path.read_bytes() for path in self.repo.rglob("*") if path.is_file()}
        before, out = files(), self.tmp / "repo.json"
        done = self.ceo("board", "--name", "repo", "--host", "vps", "--out", str(out))
        self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)
        self.assertEqual(files(), before, "the status file wrote in the project")
        found = json.loads(out.read_text())
        listed = self.ceo("status", "--json")
        self.assertEqual(found["status"], json.loads(listed.stdout), "status is not what status --json prints")
        stamp = re.search(r"(?m)^Last tick: (.*)$", (self.repo / "STATUS.md").read_text())[1].strip()
        self.assertEqual((found["ceo"], found["host"], found["last_tick"]), ("repo", "vps", stamp))
        self.assertLess(abs(datetime.fromisoformat(found["time"]) - datetime.now(timezone.utc)), timedelta(minutes=5))
        # The older plan merged through is no wave; the newer one's order 002 stands as its round 2 does.
        self.assertEqual([(plan["plan"], plan["title"], plan["filed"]) for plan in found["wave"]["plans"]],
                         [("plans/new.md", "The new wave", "2026-10-17T08:00:00+00:00")])
        self.assertEqual(found["wave"]["orders"], [
            dict(number="002", order="orders/002-new.md", latest="002-new-round-2", round=2,
                 title="The 002-new-round-2 order", merged=False, cut=False, stalled=False, picked=False,
                 stage="queued", plan="plans/new.md", merged_at=None),
            dict(number="003", order="orders/003-next.md", latest="003-next", round=1, title="The 003-next order",
                 merged=False, cut=False, stalled=False, picked=False, stage="queued", plan="plans/new.md",
                 merged_at=None)])
        self.assertEqual(found["unreadable"], [])
        rows = {one["slug"]: one["state"] for one in found["status"]["rows"]}
        self.assertEqual((rows["002-new-round-2"], rows["002-new"]), ("waiting", "finished"))  # its work went on as round 2
        # Its stall record makes order 003 stuck, and nothing else changes.
        (ceo / "stalls").mkdir(exist_ok=True)
        (ceo / "stalls" / "003-next.json").write_text("{}")
        self.assertEqual(self.ceo("board", "--name", "repo", "--out", str(out)).returncode, 0)
        self.assertEqual([one["stalled"] for one in json.loads(out.read_text())["wave"]["orders"]], [False, True])

    def test_one_order_family_listed_by_two_plans_counts_once(self):
        for slug, header in {"001-first": "", "001-round-2": "ROUND: 2\nREPLACES: orders/001-first.md\n"}.items():
            (self.repo / "orders" / f"{slug}.md").write_text(f"# The {slug} order\n{header}"
                                                             + order_text("test -f built", title=""))
        self.git("add", "-A")
        self.git("commit", "-qm", "one order family")
        self.file_plans([(16, "old", "# The old wave\n- orders/001-first.md — Its round 1.\n"),
                         (17, "new", "# The new wave\n- orders/001-round-2.md — Its round 2.\n")])
        self.idle_tick()  # a real pass stamps STATUS.md; with no login, nothing starts
        waiting = self.repo / ".ceo" / "waiting" / "001-round-2.json"
        waiting.parent.mkdir(parents=True, exist_ok=True)
        waiting.write_text(json.dumps({"order": "orders/001-round-2.md", "title": "First, round 2",
                                       "question": "Proceed?", "time": FRESH,
                                       "choices": [{"pick": "cut", "text": "cut"}]}))
        out = self.tmp / "repo.json"
        done = self.ceo("board", "--name", "repo", "--host", "Mac", "--out", str(out))
        self.assertEqual(done.returncode, 0, done.stderr)
        found = json.loads(out.read_text())
        # Both plans are the wave, as round 1 is not settled; the family is in it once, where the newer plan lists it.
        self.assertEqual([plan["plan"] for plan in found["wave"]["plans"]], ["plans/new.md", "plans/old.md"])
        self.assertEqual(found["wave"]["orders"], [
            dict(number="001", order="orders/001-round-2.md", latest="001-round-2", round=2,
                 title="The 001-round-2 order", merged=False, cut=False, stalled=False, picked=False,
                 stage="queued", plan="plans/new.md", merged_at=None)])
        rows = {one["slug"]: one["state"] for one in found["status"]["rows"]}
        self.assertEqual(rows["001-round-2"], "waiting")

    def test_a_cut_order_whose_record_names_a_merge_off_main_is_neither_merged_nor_cut_and_shows_its_stage(self):
        self.commit_order("001-built.md", "# The 001-built order\n" + order_text("test -f built", title=""))
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "wave.md").write_text("# The wave\n- orders/001-built.md — Built.\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "its plan")
        self.git("checkout", "-qb", "order/001-built")
        self.git("commit", "--allow-empty", "-qm", "off main")
        off_main = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        (self.repo / "orders" / "001-built.cut").write_text("cut\n")
        (self.repo / ".ceo" / "runs" / "001-built").mkdir(parents=True)
        (self.repo / ".ceo" / "runs" / "001-built" / "result.json").write_text(
            json.dumps({"order": "orders/001-built.md", "state": "done", "merged": off_main}))
        out = self.tmp / "repo.json"
        self.assertEqual(self.ceo("board", "--name", "repo", "--out", str(out)).returncode, 0)
        # Its record settles the family as before, so it is no cut; nor is a commit off main merged.
        [one] = json.loads(out.read_text())["wave"]["orders"]
        self.assertEqual((one["merged"], one["cut"], one["picked"], one["stage"]), (False, False, False, "done"))

    def test_each_order_names_its_stage_building_in_review_while_its_agent_lives_else_queued_or_its_record(self):
        slugs = ("001-built", "002-reviewed", "003-broken")
        for slug in slugs:
            (self.repo / "orders" / f"{slug}.md").write_text(f"# The {slug} order\n" + order_text("test -f built",
                                                                                                  title=""))
        (self.repo / "plans").mkdir()
        (self.repo / "plans" / "wave.md").write_text("# The wave\nat once 3\n" + "".join(
            f"- orders/{slug}.md — {slug}.\n" for slug in slugs))
        self.git("add", "-A")
        self.git("commit", "-qm", "three orders and their plan")
        ceo, out = self.repo / ".ceo", self.tmp / "repo.json"
        for slug, text in (("002-reviewed", json.dumps({"order": "orders/002-reviewed.md", "state": "done",
                                                         "head": self.git("rev-parse", "HEAD")})),
                           ("003-broken", '{"order": "orders/003-broken.md", "state": "do')):
            (ceo / "runs" / slug).mkdir(parents=True)
            (ceo / "runs" / slug / "result.json").write_text(text)

        def stages():
            done = self.ceo("board", "--name", "repo", "--out", str(out))
            self.assertEqual(done.returncode, 0, done.stderr)
            found = json.loads(out.read_text())
            self.assertEqual(found["unreadable"], [".ceo/runs/003-broken/result.json"])
            return {one["latest"]: (one["stage"], one["merged"], one["picked"]) for one in found["wave"]["orders"]}
        # A worker holds order 001's run lock, a reviewer order 002's review lock, each signed as an agent signs it.
        locks = [claim(ceo / "locks" / name) for name in ("001-built.run", "002-reviewed.review")]
        try:
            for lock in locks:
                sign(lock)
            self.assertEqual(stages(), {"001-built": ("building", False, False),
                                        "002-reviewed": ("in review", False, False),
                                        "003-broken": ("queued", False, False)})
        finally:
            for lock in locks:
                os.close(lock)
        # Both gone: order 001 has no run record yet, and order 002, built with no reviewer at work, is done.
        self.assertEqual(stages(), {"001-built": ("queued", False, False), "002-reviewed": ("done", False, False),
                                    "003-broken": ("queued", False, False)})

    def test_the_status_file_carries_the_memory_over_what_loads_as_status_json_lists_it(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "start")
        (self.repo / "LESSONS.md").write_text("- a lesson\n" * 201)
        out = self.tmp / "repo.json"
        self.assertEqual(self.ceo("board", "--name", "repo", "--out", str(out)).returncode, 0)
        memory = json.loads(out.read_text())["status"]["memory"]
        self.assertEqual(memory, json.loads(self.ceo("status", "--json").stdout)["memory"])
        self.assertEqual(memory, [dict(file=str(self.repo / "LESSONS.md"), lines=201, bytes=2211)])


class Verb(unittest.TestCase):
    def test_board_needs_a_name_and_refuses_a_ceo_named_all_and_makes_no_page(self):
        with tempfile.TemporaryDirectory() as away:  # outside every repository
            here = Path(away)
            env = {"PATH": "/usr/bin:/bin", "CEO_HOME": str(here / "home"), "PYTHONDONTWRITEBYTECODE": "1"}
            (here / "shop.json").write_text("{}")

            def board_(*args):
                return subprocess.run([sys.executable, "-B", str(CEO), "board", *args], cwd=here, env=env,
                                      capture_output=True, text=True, timeout=60)
            for args, said in (([], "the following arguments are required: --name"),
                               (["--name", " All "], "ceo: refused: no CEO can be named all")):
                done = board_(*args)
                self.assertEqual((done.returncode, done.stdout), (2, ""), (args, done.stderr))
                self.assertIn(said, done.stderr, args)
            self.assertFalse(any(path.suffix == ".html" for path in here.rglob("*")))


if __name__ == "__main__":
    unittest.main()
