"""One spelling of cut: the .cut beside its order. The kernel's code reads and writes no other, the bug door writes
its cuts so, and spell_cuts, the conversion each host's tick runs, makes the older spellings left in its records
.cut files on main in one commit, then takes their notes out."""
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
    """Each old spelling of a cut in a file's code, outside spell_cuts and the board's maps (whose `closed` says how an
    intent closed, never a cut): a closed note written or read, its copy in a tombstone, a bare tombstone {"merged": None}."""
    found, todo = [], [ast.parse(path.read_text(encoding="utf-8"))]
    while todo:
        parent = todo.pop()
        for node in ast.iter_child_nodes(parent):
            if isinstance(node, ast.FunctionDef) and (node.name == "spell_cuts" or (path.name, node.name) == ("board.py", "maps")):
                continue
            todo.append(node)
            if (isinstance(node, ast.Constant) and node.value == "closed" or isinstance(node, ast.keyword) and node.arg == "closed"
                    or isinstance(node, ast.Dict) and [getattr(key, "value", key) for key in node.keys] == ["merged"]
                    and isinstance(node.values[0], ast.Constant) and node.values[0].value is None):
                found.append(f"{path.name}:{getattr(node, 'lineno', None) or parent.lineno}")
    return found


class Code(unittest.TestCase):
    def test_the_kernels_code_spells_a_cut_one_way_and_converts_the_old_ones_in_one_place(self):
        code = [path for folder in (HERE, HERE / "ears", HERE / "tools") for path in sorted(folder.glob("*.py"))
                if not path.name.startswith("test_")]
        self.assertEqual([where for path in code for where in old_forms(path)], [])
        self.assertEqual([path.name for path in code if "def spell_cuts(" in path.read_text(encoding="utf-8")], ["ceo_records.py"])
        tick = (HERE / "ceo_tick.py").read_text(encoding="utf-8").split("\ndef tick_pass(", 1)[1]
        self.assertLess(tick.index("spell_cuts(repo)"), min(tick.index(name) for name in ("sweep(", "recover(", "bug_moves(")))


class Scene(test_tick.TickCase):
    """A scratch repository with no origin unless one is given; the kernel's records written into it as files."""
    def record(self, path, record):
        path = self.repo / ".ceo" / path
        path.parent.mkdir(parents=True, exist_ok=True)
        ceo.write_json(path, record)
        return path

    def head(self):
        return self.git("rev-parse", "main")

    def added(self, before):
        """{path: text} of what main's commits after before added."""
        names = self.git("diff", "--name-only", "--diff-filter=A", before, "main").split()
        return {name: self.git("show", f"main:{name}") + "\n" for name in names}

    def call(self, function, *args):
        """function(*args) in this process, as the tick calls it, with the scratch environment."""
        with patch.dict(os.environ, self.env), contextlib.redirect_stdout(io.StringIO()) as said:
            return function(*args), said.getvalue()


class Conversion(Scene):
    def test_each_old_spelling_becomes_its_orders_cut_in_one_commit_then_its_note_goes_and_a_second_pass_does_nothing(self):
        for name in ("001-result-note", "002-tombstone-note", "003-bare", "004-cut-before", "005-bare-cut", "006-merged"):
            self.commit_order(f"{name}.md")
        self.commit_order("004-cut-before.cut", "cut on the owner's word.\n")
        self.commit_order("005-bare-cut.cut", "cut on the owner's word.\n")
        merged = self.head()
        records = {
            "001": self.record("runs/001-result-note/result.json",
                               {"order": "orders/001-result-note.md", "state": "failed", "closed": "dropped on its CEO's word"}),
            "002": self.record("swept/002-tombstone-note", {"merged": None, "failed": True, "closed": "detail added"}),
            "003": self.record("swept/003-bare", {"merged": None}),
            "004": self.record("swept/004-cut-before", {"merged": None, "closed": "dropped on its CEO's word"}),
            "005": self.record("swept/005-bare-cut", {"merged": None}),
            "006": self.record("swept/006-merged", {"merged": merged}),
            "007": self.record("swept/007-never-filed", {"merged": None, "closed": "dropped on its CEO's word"}),
            "008": self.record("runs/008-gone/result.json", {"order": "orders/008-gone.md", "state": "failed", "closed": "x"}),
        }
        untouched = {key: records[key].read_bytes() for key in ("003", "005", "006")}
        self.call(ceo_records.spell_cuts, self.repo)
        self.assertEqual(self.git("rev-list", "--count", f"{merged}..main"), "1", "the conversion is one commit")
        self.assertEqual(self.added(merged), {"orders/001-result-note.cut": "dropped on its CEO's word.\n",
                                              "orders/002-tombstone-note.cut": "detail added.\n",
                                              "orders/003-bare.cut": "swept unmerged.\n"})
        self.assertTrue((self.repo / "orders/003-bare.cut").is_file(), "the folder, on main, follows it")
        read = {key: ceo.read_json(path) for key, path in records.items()}
        self.assertEqual(read["001"], {"order": "orders/001-result-note.md", "state": "failed", "moved": "dropped on its CEO's word"})
        self.assertEqual((read["002"], read["004"], read["007"]), ({"merged": None, "failed": True}, {"merged": None}, {"merged": None}))
        self.assertEqual(read["008"], {"order": "orders/008-gone.md", "state": "failed", "moved": "x"})
        self.assertEqual({key: records[key].read_bytes() for key in untouched}, untouched)
        cuts = {path: row["cut"] for path, row in ceo.order_snapshot(self.repo, "main").items()}
        self.assertEqual([path for path, cut in sorted(cuts.items()) if cut], [f"orders/00{n}-{name}.md" for n, name in (
            (1, "result-note"), (2, "tombstone-note"), (3, "bare"), (4, "cut-before"), (5, "bare-cut"))])
        landed, kept = self.head(), {path: path.read_bytes() for path in records.values()}
        with patch.object(ceo_records, "record_on_main", side_effect=AssertionError("a pass with nothing to convert recorded")):
            self.call(ceo_records.spell_cuts, self.repo)
        self.assertEqual((self.head(), {path: path.read_bytes() for path in records.values()}), (landed, kept))

    def test_a_results_note_outweighs_the_bare_tombstone_of_the_same_order(self):
        slug, why = "001-result-and-swept", "dropped on its CEO's word"
        self.commit_order(f"{slug}.md")
        before = self.head()
        result = self.record(f"runs/{slug}/result.json", {"order": f"orders/{slug}.md", "state": "failed", "closed": why})
        swept = self.record(f"swept/{slug}", {"merged": None})
        self.call(ceo_records.spell_cuts, self.repo)
        self.assertEqual(self.added(before), {f"orders/{slug}.cut": why + ".\n"}, "the note's words, not 'swept unmerged'")
        self.assertEqual((ceo.read_json(result), ceo.read_json(swept)),
                         ({"order": f"orders/{slug}.md", "state": "failed", "moved": why}, {"merged": None}))

    def test_a_refused_commit_keeps_every_note_for_a_later_pass_and_the_bug_door_asks_nothing_again_meanwhile(self):
        slug, said = "001-bug-1-reproduce", "detail added, and orders/002-bug-1-reproduce.md tries again"
        (self.repo / "bugs").mkdir()
        (self.repo / "bugs/1.md").write_text(REPORT.replace("Bug 7", "Bug 1"))
        self.commit_order(f"{slug}.md", "# Bug 1: reproduce\n")
        self.commit_order("002-bug-1-reproduce.md", "# Bug 1: reproduce\n")
        origin = self.tmp / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True, env=self.env)
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "origin", "main")
        hook = origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho main is held >&2\nexit 1\n")
        hook.chmod(0o755)
        result = self.record(f"runs/{slug}/result.json", {"order": f"orders/{slug}.md", "state": "failed", "closed": said})
        before = self.head()
        _, told = self.call(ceo_records.spell_cuts, self.repo)
        self.assertIn("ceo: old cuts stay in their records for a later pass: the conversion of old cuts is not saved:", told)
        self.assertEqual((self.head(), self.git("rev-parse", "origin/main")), (before, before))
        # The note stays for the later pass, and the run is marked moved at once: the bug door, which reads no note,
        # passes it by meanwhile instead of putting its open bug to the CEO again.
        self.assertEqual(ceo.read_json(result), {"order": f"orders/{slug}.md", "state": "failed", "closed": said, "moved": said})
        self.call(ceo_records.bug_moves, self.repo)
        self.assertFalse((self.repo / ".ceo/waiting" / f"{slug}.json").exists(), "the bug door asked about it again")
        hook.unlink()
        self.call(ceo_records.spell_cuts, self.repo)
        self.assertEqual(self.git("--git-dir", str(origin), "show", f"main:orders/{slug}.cut"), said + ".")
        self.assertEqual(ceo.read_json(result), {"order": f"orders/{slug}.md", "state": "failed", "moved": said})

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
        state = self.repo / ".ceo"
        (state / "swept").mkdir(parents=True)
        # Before closure reasons were retained, these were the complete sweep records.
        ceo.write_json(state / "swept" / dropped, {"merged": None})
        ceo.write_json(state / "swept" / merged, {"merged": self.git("rev-parse", "HEAD")})
        result = self.run_dir(failed) / "result.json"
        result.parent.mkdir(parents=True)
        ceo.write_json(result, dict(order=f"orders/{failed}.md", state="failed", reason="Could not reproduce"))
        self.assertNotIn("started the run", self.tick("--worker", self.model("build")))
        self.assertEqual((self.repo / "orders" / f"{dropped}.cut").read_text(), "swept unmerged.\n")  # the tick converted it
        self.assertIn(f"orders/{dropped}.cut", self.git("show", "--name-only", "--format=", "main").split())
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
