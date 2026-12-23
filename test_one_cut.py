"""One spelling of cut: the .cut beside its order. The kernel's code reads and writes no other, the bug door writes
its cuts so, and what an older kernel spelled otherwise is passed over: it starts nothing and is never rewritten."""
import ast
import contextlib
import io
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import board
import ceo
import ceo_decisions
import ceo_records
import ceo_status
import test_tick

HERE = Path(__file__).resolve().parent
REPORT = "# Bug 7\n\nFingerprint: f\n\n## Reported\n\n### 2026-12-01 10:00, from the owner\n\n    words\n"


def old_forms(path):
    """Each old spelling of a cut in a file's code, outside the board's maps (whose `closed` says how an
    intent closed, never a cut) and the talk's state (a CEO's chat not open now): a closed note written or read, its copy in a tombstone, a bare tombstone {"merged": None}."""
    found, todo = [], [ast.parse(path.read_text(encoding="utf-8"))]
    while todo:
        parent = todo.pop()
        for node in ast.iter_child_nodes(parent):
            if isinstance(node, ast.FunctionDef) and (path.name, node.name) in (("board.py", "maps"), ("talk.py", "state")):
                continue
            todo.append(node)
            if (isinstance(node, ast.Constant) and node.value == "closed" or isinstance(node, ast.keyword) and node.arg == "closed"
                    or isinstance(node, ast.Dict) and [getattr(key, "value", key) for key in node.keys] == ["merged"]
                    and isinstance(node.values[0], ast.Constant) and node.values[0].value is None):
                found.append(f"{path.name}:{getattr(node, 'lineno', None) or parent.lineno}")
    return found


class Code(unittest.TestCase):
    def test_the_kernels_code_spells_a_cut_one_way(self):
        code = [path for folder in (HERE, HERE / "ears", HERE / "tools") for path in sorted(folder.glob("*.py"))
                if not path.name.startswith("test_")]
        self.assertEqual([where for path in code for where in old_forms(path)], [])


class Scene(test_tick.TickCase):
    """A scratch repository with no origin unless one is given; the kernel's records written into it as files."""
    def record(self, path, record):
        path = self.repo / ".ceo" / path
        path.parent.mkdir(parents=True, exist_ok=True)
        ceo.write_json(path, record)
        return path

    def head(self):
        return self.git("rev-parse", "main")

    def call(self, function, *args):
        """function(*args) in this process, as the tick calls it, with the scratch environment."""
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()) as said:
            return function(*args), said.getvalue()


class Old(Scene):
    def test_a_cut_an_older_kernel_noted_starts_nothing_moves_no_bug_and_stays_as_it_lies(self):
        (self.repo / "bugs").mkdir()
        for n, tail in ((1, "\n## Closed\n\n2026-12-01 11:00: dropped on its CEO's word.\n"), (2, "")):
            (self.repo / f"bugs/{n}.md").write_text(REPORT.replace("Bug 7", f"Bug {n}") + tail)
        # Bug 1 was dropped; bug 2's detail filed its next order, since swept unmerged.
        slugs = ("001-bug-1-reproduce", "002-bug-2-reproduce", "003-bug-2-reproduce", "004-noted", "005-bare")
        for slug in slugs:
            self.commit_order(f"{slug}.md")
        runs = {"001-bug-1-reproduce": "dropped on its CEO's word", "004-noted": "dropped on its CEO's word",
                "002-bug-2-reproduce": "detail added, and orders/003-bug-2-reproduce.md tries again"}
        paths = [self.record(f"runs/{slug}/result.json", {"order": f"orders/{slug}.md", "state": "failed", "closed": why})
                 for slug, why in runs.items()]
        paths += [self.record("swept/003-bug-2-reproduce", {"merged": None}), self.record("swept/005-bare", {"merged": None})]
        before, kept = self.head(), {path: ceo.read_json(path) for path in paths}
        for _ in range(2):
            self.assertNotIn("ceo: started", self.tick("--worker", self.model("build")))
        self.assertEqual(self.head(), before, "a tick committed on main")
        self.assertEqual({path: {key: value for key, value in ceo.read_json(path).items() if key != "shown"} for path in paths}, kept)
        self.assertEqual(list((self.repo / ".ceo").glob("waiting/*.json")), [], "a bug was put to its CEO again")


class Answers(Scene):
    """Its CEO's word on a bug that cannot be reproduced cuts the failed order by its .cut, in the commit that moves
    its bug, and notes the run moved, no closed note."""
    ORDER, SLUG = "orders/010-bug-7-reproduce.md", "010-bug-7-reproduce"

    def failed(self, report):
        (self.repo / "bugs").mkdir(exist_ok=True)
        (self.repo / "bugs/7.md").write_text(report)
        self.commit_order("010-bug-7-reproduce.md", "# Bug 7: reproduce\n")
        self.record(f"runs/{self.SLUG}/result.json", {"order": self.ORDER, "title": "Bug 7", "state": "failed"})
        self.record(f"waiting/{self.SLUG}.json", {"order": self.ORDER, "bug": 7, "question": ceo.CANNOT})
        return self.head()

    def answer(self, pick, comment=""):
        said, _ = self.call(ceo_records.bug_answer, self.repo, self.SLUG, {"pick": pick, "comment": comment})
        self.assertFalse((self.repo / ".ceo/waiting" / f"{self.SLUG}.json").exists())
        self.assertNotIn("closed", ceo.read_json(self.run_dir(self.SLUG) / "result.json"))
        return said, ceo.read_json(self.run_dir(self.SLUG) / "result.json")["moved"]

    def moved(self, before):
        self.assertEqual(self.git("rev-list", "--count", f"{before}..main"), "1")
        return self.git("show", "--name-only", "--format=", "main").split()

    def test_a_drop_closes_the_report_and_cuts_the_order_in_one_commit(self):
        before = self.failed(REPORT)
        self.assertEqual(self.answer(1), ("bug 7: dropped on its CEO's word", ceo.DROPPED))
        self.assertEqual(sorted(self.moved(before)), ["bugs/7.md", "orders/010-bug-7-reproduce.cut"])
        self.assertIn("\n## Closed\n", self.git("show", "main:bugs/7.md"))
        self.assertEqual(self.git("show", "main:orders/010-bug-7-reproduce.cut"), "dropped on its CEO's word.")

    def test_a_drop_of_a_report_closed_before_cuts_the_order_alone(self):
        before = self.failed(REPORT + "\n## Closed\n\n2026-12-01 11:00: fixed by orders/009-bug-7-fix.md.\n")
        self.answer(1)
        self.assertEqual(self.moved(before), ["orders/010-bug-7-reproduce.cut"])

    def test_added_detail_files_a_new_reproduce_order_cutting_the_failed_one_and_the_bug_stays_open(self):
        before = self.failed(REPORT)
        said, moved = self.answer(2, "only with two items")
        self.assertEqual(moved, "detail added, and orders/011-bug-7-reproduce.md tries again")
        self.assertEqual(sorted(self.moved(before)), ["bugs/7.md", "orders/010-bug-7-reproduce.cut", "orders/011-bug-7-reproduce.md"])
        self.assertEqual(self.git("show", "main:orders/010-bug-7-reproduce.cut"), moved + ".")
        before_sighting = self.head()
        told, _ = self.call(ceo_records.bug, self.repo, "the total is wrong again", "owner", (), "f")
        self.assertEqual(told, "bug 7 is open, seen 2 times")  # its newest order is not cut
        self.assertEqual(self.head(), before_sighting)
        (self.repo / "orders/011-bug-7-reproduce.cut").write_text("cut on the owner's word.\n")
        self.git("add", "orders")
        self.git("commit", "-qm", "cut")
        told, _ = self.call(ceo_records.bug, self.repo, "the total is wrong once more", "owner", (), "f")
        self.assertEqual(told, "bug 7 is opened again, and orders/012-bug-7-reproduce.md is filed and runs")


class Closed(test_tick.TickCase):
    """A bug order cut as its CEO dropped it reads as finished, before and after the sweep: stalls, the CEO, the board."""
    def test_legacy_swept_reproductions_do_not_stall_or_dispatch(self):
        dropped, failed, merged = "001-bug-1-reproduce", "002-control", "003-merged"
        for slug in (dropped, failed, merged):
            self.commit_order(f"{slug}.md")
        self.commit_order(f"{dropped}.cut", "swept unmerged.\n")  # as an earlier kernel's tick left it on main
        state = self.repo / ".ceo"
        (state / "swept").mkdir(parents=True)
        # Before closure reasons were retained, these were the complete sweep records.
        ceo.write_json(state / "swept" / dropped, {"merged": None})
        ceo.write_json(state / "swept" / merged, {"merged": self.git("rev-parse", "HEAD")})
        result = self.run_dir(failed) / "result.json"
        result.parent.mkdir(parents=True)
        ceo.write_json(result, dict(order=f"orders/{failed}.md", state="failed", reason="Could not reproduce"))
        self.assertNotIn("started the run", self.tick("--worker", self.model("build")))
        (state / "ready").mkdir(exist_ok=True)
        for slug in (dropped, failed, merged):
            ceo.write_json(state / "ready" / f"{slug}.json", {"since": ceo.now(), "reason": ""})
        with patch.object(ceo_status.time, "time", return_value=time.time() + 46 * 60):
            ceo.watch_stalls(self.repo)
        with (self.repo / "ceo.toml").open("a") as conf:
            conf.write('ceo = "true"\n')
        started, popen = [], subprocess.Popen

        def observe(command, *args, **kwargs):
            if command[:3] == [sys.executable, str(ceo.KERNEL), "decide"]:
                started.append(ceo.read_json(state / "decisions" / command[3] / "stall.json")["slug"])
                return SimpleNamespace(poll=lambda: 0)
            return popen(command, *args, **kwargs)

        with patch.object(ceo_decisions.subprocess, "Popen", side_effect=observe):
            ceo_decisions.dispatch(self.repo, 30, {})
        self.assertEqual(started, [failed], "a swept order dispatched its CEO again")
        self.assertEqual([p.stem for p in (state / "stalls").glob("*.json")], [failed])
        self.assertNotIn(f"`{dropped}` held since ", (self.repo / "STATUS.md").read_text())
        self.assertEqual([row["number"] for row in board.status_file(self.repo, "scratch")["on_top"]], ["002"])
        for source in (None, "HEAD"):
            orders = ceo.order_snapshot(self.repo, source)
            families = ceo.order_families(orders)
            self.assertTrue(families[f"orders/{dropped}.md"]["finished"])
            self.assertFalse(families[f"orders/{dropped}.md"]["complete"])
            self.assertTrue(families[f"orders/{merged}.md"]["complete"])
            self.assertFalse(orders[f"orders/{merged}.md"]["cut"])
            self.assertFalse(families[f"orders/{failed}.md"]["finished"])

    def test_a_closed_reproduction_stays_finished_before_and_after_cleanup(self):
        slug = "001-bug-1-reproduce"
        self.commit_order(f"{slug}.md")
        result = self.run_dir(slug) / "result.json"
        result.parent.mkdir(parents=True)
        ceo.write_json(result, dict(order=f"orders/{slug}.md", state="failed", reason="Could not reproduce"))
        at = time.time() + 46 * 60
        ready = {slug: at - 46 * 60}
        ceo.record_stalls(self.repo, ceo.stall_snapshot(self.repo, ready), at)
        stall = self.repo / ".ceo/stalls" / f"{slug}.json"
        self.assertTrue(stall.exists(), "an ordinary failure must still stall")
        self.assertEqual([row["number"] for row in board.status_file(self.repo, "scratch")["on_top"]], ["001"])
        closed = "dropped on its CEO's word"
        self.commit_order(f"{slug}.cut", closed + ".\n")  # as the bug door now drops it: its .cut, and the run noted moved
        ceo.note(self.repo, slug, moved=closed)
        for cleaned in (False, True):
            with self.subTest(cleaned=cleaned):
                if cleaned:
                    old = time.time() - 3 * 86400
                    for path in (result, result.parent, self.repo / "orders" / f"{slug}.cut"):
                        os.utime(path, (old, old))
                    done = self.ceo("sweep")
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertFalse(result.exists(), done.stdout)
                snapshot = ceo.stall_snapshot(self.repo, ready)
                self.assertFalse(ceo.stalled(snapshot[slug], at), "a closed reproduction became held again")
                ceo.record_stalls(self.repo, snapshot, at)
                self.assertFalse(stall.exists())
                self.assertNotIn(f"`{slug}` held since ", (self.repo / "STATUS.md").read_text())
                self.assertEqual(board.status_file(self.repo, "scratch")["on_top"], [])
                self.assertFalse(ceo.order_active(self.repo, slug))
                self.assertTrue((self.repo / "orders" / f"{slug}.cut").is_file())
                self.assertEqual(ceo.read_json(self.repo / ".ceo/swept" / slug if cleaned else result), {"merged": None, "failed": True}
                                 if cleaned else {"order": f"orders/{slug}.md", "state": "failed", "reason": "Could not reproduce", "moved": closed})


if __name__ == "__main__":
    unittest.main()
