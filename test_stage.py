"""Where work stands: ceo_stage.where answers in the names of the blueprint (blueprint/Work.tla), by the first of its
rules a to i that matches, from one round's records alone, and today's readers say the same of the same record files,
but where the desk parts from the blueprint."""
import ast
import hashlib
import itertools
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import ceo
import ceo_base
import ceo_door
import ceo_orders
import ceo_review
import ceo_stage
import ceo_status
import ceo_train
import desk
from ceo_stage import where

HERE = Path(__file__).resolve().parent
# The names this file was written against; where blueprint/ ships, they must be its own (the public copy has none).
STAGES = {"filed", "building", "reviewing", "approved", "checking", "merged", "cut"}
REVIEWS = {"none", "due", "running", "answered", "silent", "survives", "fails", "blocked"}
H, OTHER, T = "a" * 40, "c" * 40, "2026-12-02T00:00:00+00:00"
DONE = {"state": "done", "head": H, "pr": 7, "title": "a piece"}
SURVIVES = {"verdict": "survives", "commit": H, "findings": []}
FAILS = {"verdict": "fails", "commit": H, "findings": [{"counts": True}]}
YES = {"decision": "d1", "head": H, "time": T}
RED = {"what": "./gate.sh", "exit": 1, "joined": H, "time": T}
API = ceo_base.THREE_TODAY + "overloaded"
TOUCHED, WATCHING = [], [False]  # what where() or move() opened or started while a test watched it
# blueprint/main.cfg's moves, read by order 613's step 2 off the state graph TLC writes (-dump dot,actionlabels) of the
# files these hashes name: each step's name and each piece whose (stage, review, yes) it changed, one piece a step but
# Couple, merged and CutAboard, which move a whole check (a check of two changes two).
PINNED = {"Work.tla": "d6384c448c1ac7d55fac34830b243d82cb46c8f43f66215c8e03b2823a009c18",
          "main.cfg": "f75d4c247e7db8b679e11656727b32e64b462543cd4b0041fc8c74dbb2700f06"}
FOUND = """
started      filed/none           building/none
done         building/none        reviewing/due
BuildFails   building/none        filed/none
CopyMade     reviewing/due        reviewing/running
ReviewerEnds reviewing/running    reviewing/answered
ReviewerEnds reviewing/running    reviewing/silent
retry        reviewing/silent     reviewing/due
Removed      reviewing/answered   reviewing/survives
Removed      reviewing/answered   reviewing/fails
Removed      reviewing/answered   reviewing/blocked
Removed      reviewing/silent     reviewing/blocked
SetAside     reviewing/answered   reviewing/survives
SetAside     reviewing/answered   reviewing/fails
SetAside     reviewing/answered   reviewing/blocked
SetAside     reviewing/silent     reviewing/blocked
heal         reviewing/blocked    reviewing/due
Admitted     reviewing/survives   approved/none
merge        reviewing/survives   approved/none/yes
merge        reviewing/fails      approved/none/yes
FailedReview reviewing/fails      building/none
Couple       approved/none        checking/none
Couple       approved/none/yes    checking/none/yes
RedAlone     checking/none        building/none
RedAlone     checking/none/yes    building/none
merged       checking/none        merged/none
merged       checking/none/yes    merged/none
CutAboard    checking/none        approved/none
CutAboard    checking/none/yes    approved/none/yes
cut          filed/none           cut/none
cut          building/none        cut/none
cut          reviewing/due        cut/none
cut          reviewing/survives   cut/none
cut          reviewing/fails      cut/none
cut          approved/none        cut/none
cut          approved/none/yes    cut/none
cut          checking/none        cut/none
cut          checking/none/yes    cut/none
"""


def standing(text):
    """(stage, review, yes) of a standing written "reviewing/due" or "approved/none/yes"."""
    stage, review, *yes = text.split("/")
    return stage, review, yes == ["yes"]


TLC_MOVES = {(name, standing(before), standing(after)) for name, before, after in map(str.split, FOUND.strip().splitlines())}


def piece(**given):
    """One round's records as its caller reads them; at_work names the live process that holds it."""
    return {"result": {}, "review": {}, "swept": {}, "cut": False, "by_hand": False, "on_main": False,
            "begun": False, "at_work": "", **given}


def pieces(main, side):
    """(rule, piece, its records, (stage, review, yes)): main is a merge a main tip holds, side one none holds."""
    blocked = lambda reason, **more: {"verdict": "blocked", "commit": H, "reason": reason, **more}
    return [
        ("e", "nothing ran", piece(), ("filed", "none", False)),
        ("e", "a failed build", piece(result={"state": "failed", "head": H, "reason": "its test does not pass"},
                                      begun=True), ("filed", "none", False)),
        ("e", "a build blocked by api errors", piece(result={"state": "blocked", "reason": "the worker " + API},
                                                     begun=True), ("filed", "none", False)),
        ("e", "swept after failing", piece(swept={"merged": None, "failed": True}, begun=True), ("filed", "none", False)),
        ("d", "a worker at work", piece(at_work="run", begun=True), ("building", "none", False)),
        ("d", "a run cut off", piece(begun=True), ("building", "none", False)),
        ("d", "a run retry", piece(result={"state": "retry", "reason": "the worker ended with an api error"}, begun=True),
         ("building", "none", False)),
        ("g", "red twice at the door", piece(result={**DONE, "door_failures": [RED, RED]}, review={**FAILS, "door": "red"},
                                             begun=True), ("building", "none", False)),
        ("i", "a review due", piece(result=DONE, begun=True), ("reviewing", "due", False)),
        ("i", "a review to retry", piece(result=DONE, review={"verdict": "retry", "commit": H}, begun=True),
         ("reviewing", "due", False)),
        ("i", "a review of another commit", piece(result=DONE, review={**SURVIVES, "commit": OTHER}, begun=True),
         ("reviewing", "due", False)),
        ("h", "a reviewer at work", piece(result=DONE, at_work="review", begun=True), ("reviewing", "running", False)),
        ("i", "a surviving review held", piece(result={**DONE, "attention": "it conflicts with main in a.py"},
                                               review=SURVIVES, begun=True), ("reviewing", "survives", False)),
        ("i", "a failed review", piece(result=DONE, review=FAILS, begun=True), ("reviewing", "fails", False)),
        ("i", "an unreadable answer", piece(result=DONE, review=blocked(ceo_review.UNREADABLE_REVIEW), begun=True),
         ("reviewing", "blocked", False)),
        ("i", "a reviewer past its clock", piece(result=DONE, review=blocked("the reviewer ran past its wall clock"),
                                                 begun=True), ("reviewing", "blocked", False)),
        ("i", "three api errors today", piece(result=DONE, review=blocked("the reviewer " + API, retries=[T, T, T]),
                                              begun=True), ("reviewing", "silent", False)),
        ("i", "a yes the door tried", piece(result={**DONE, "attention": "its done-when failed",
                                                    "ceo_merge": {**YES, "tried": T, "outcome": "red"}},
                                            review=FAILS, begun=True), ("reviewing", "fails", False)),
        ("i", "a yes with no pull request", piece(result={**DONE, "pr": None, "ceo_merge": YES}, review=FAILS, begun=True),
         ("reviewing", "fails", False)),
        ("f", "taken by the door", piece(result=DONE, review=SURVIVES, begun=True), ("approved", "none", False)),
        ("f", "red once at the door", piece(result={**DONE, "door_failures": [RED]}, review=SURVIVES, begun=True),
         ("approved", "none", False)),
        ("f", "the CEO's yes on a failed review", piece(result={**DONE, "ceo_merge": YES}, review=FAILS, begun=True),
         ("approved", "none", True)),
        ("f", "the CEO's yes after red twice", piece(result={**DONE, "door_failures": [RED, RED], "ceo_merge": YES},
                                                     review={**FAILS, "door": "red"}, begun=True), ("approved", "none", True)),
        ("c", "a merge main does not hold", piece(result={**DONE, "merged": side}, review=SURVIVES, begun=True),
         ("checking", "none", False)),
        ("c", "a cleared merge main does not hold", piece(result={**DONE, "merged": side, "cleared": T}, review=SURVIVES,
                                                          begun=True), ("checking", "none", False)),
        ("c", "in the door's check", piece(result=DONE, review=SURVIVES, at_work="door", begun=True),
         ("checking", "none", False)),
        ("c", "in the check on the CEO's yes", piece(result={**DONE, "ceo_merge": YES}, review=FAILS, at_work="door",
                                                     begun=True), ("checking", "none", True)),
        ("a", "merged", piece(result={**DONE, "merged": main, "cleared": T}, review=SURVIVES, on_main=True, begun=True),
         ("merged", "none", False)),
        ("a", "merged, not yet cleared", piece(result={**DONE, "merged": main}, review=SURVIVES, on_main=True, begun=True),
         ("merged", "none", False)),
        ("a", "merged and swept", piece(swept={"merged": main}, on_main=True, begun=True), ("merged", "none", False)),
        ("a", "landed by hand", piece(result=DONE, review=SURVIVES, by_hand=True, begun=True), ("merged", "none", False)),
        ("a", "landed by hand on the CEO's yes", piece(result={**DONE, "ceo_merge": YES}, review=FAILS, by_hand=True,
                                                       begun=True), ("merged", "none", False)),
        ("a", "merged, then cut", piece(result={**DONE, "merged": main}, review=SURVIVES, cut=True, on_main=True,
                                        begun=True), ("merged", "none", False)),
        ("b", "cut", piece(result=DONE, review=SURVIVES, cut=True, begun=True), ("cut", "none", False)),
        ("b", "cut on the CEO's yes", piece(result={**DONE, "ceo_merge": YES}, review=FAILS, cut=True, begun=True),
         ("cut", "none", False)),
        ("b", "closed", piece(result={"state": "failed", "moved": "dropped on its CEO's word"}, cut=True, begun=True),
         ("cut", "none", False)),
        ("b", "cut and swept", piece(swept={"merged": None}, cut=True, begun=True), ("cut", "none", False)),
        ("b", "closed and swept", piece(swept={"merged": None, "failed": True}, cut=True, begun=True), ("cut", "none", False)),
        ("b", "cut while its worker runs", piece(cut=True, at_work="run", begun=True), ("cut", "none", False)),
    ]


FIXTURES = pieces("b" * 40, "d" * 40)


def answer(records):
    """where()'s answer as (stage, review, yes)."""
    said = where(json.loads(json.dumps(records)))
    return said["stage"], said["review"], said["yes"]


def active(tla):
    """Work.tla as TLA+ reads it, comments taken out: (* *) nests, and \\* outside one runs to its line's end; a
    commented-out declaration must not stand in for the one TLC checks."""
    kept, depth, line = [], 0, False
    for part in re.split(r"(\(\*|\*\)|\\\*|\n)", tla):
        line = line and part != "\n"
        if line:
            continue
        if part == "(*":
            depth += 1
        elif part == "*)" and depth:
            depth -= 1
        elif part == "\\*" and not depth:
            line = True
        elif not depth or part == "\n":
            kept.append(part)
    return "".join(kept)


def audit(event, args):
    if WATCHING[0] and (event == "open" or event.split(".")[0] in ("os", "subprocess", "fcntl", "shutil", "glob", "socket")):
        TOUCHED.append(event)


class Where(unittest.TestCase):
    def test_it_answers_only_the_blueprints_names_and_reaches_every_stage(self):
        tla = HERE / "blueprint" / "Work.tla"
        if tla.is_file():  # the public copy ships no blueprint/: there the names held here stand alone
            text = active(tla.read_text(encoding="utf-8"))
            for kind, held in (("Stages", STAGES), ("Reviews", REVIEWS)):
                lines = re.findall(rf"^{kind} == \{{(.*)\}}\s*$", text, re.M)
                self.assertEqual(len(lines), 1, f"blueprint/Work.tla has {len(lines)} active {kind} lines, not one")
                # Every name, whatever its letters ("awaiting-owner"), and nothing in the set but quoted names.
                self.assertEqual(re.sub(r'"[^"]*"|[\s,]', "", lines[0]), "", f"Work.tla's {kind} holds an unquoted name")
                self.assertEqual(set(re.findall(r'"([^"]*)"', lines[0])), held, f"Work.tla's {kind} moved")
        said = [answer(records) for _, _, records, _ in FIXTURES]
        self.assertEqual({stage for stage, _, _ in said}, STAGES)
        self.assertLessEqual({review for _, review, _ in said}, REVIEWS)
        self.assertNotIn("answered", {review for _, review, _ in said})  # the records cannot tell it from running

    def test_each_rule_a_to_i_decides_where_a_round_stands(self):
        self.assertEqual({rule for rule, _, _, _ in FIXTURES}, set("abcdefghi"))
        for rule, name, records, want in FIXTURES:
            with self.subTest(rule=rule, piece=name):
                self.assertEqual(answer(records), want)

    def test_the_yes_is_held_only_while_approved_or_checking(self):
        for _, name, records, (stage, _, yes) in FIXTURES:
            with self.subTest(piece=name):
                pending = ceo_stage.ceo_merge_pending(records["result"] or records["swept"])
                self.assertEqual(yes, stage in ("approved", "checking") and pending)
        # A yes the door has not tried is still pending under a merge, a cut and a hand landing, which end it.
        self.assertTrue(any(ceo_stage.ceo_merge_pending(records["result"]) and stage in ("merged", "cut")
                            for _, _, records, (stage, _, _) in FIXTURES))

    def test_a_missing_record_raises_key_error(self):
        for key in ceo_stage.KEYS:
            for given in (piece(), piece(by_hand=True)):  # a rule decided early still reads every key
                with self.subTest(key=key, by_hand=given["by_hand"]), self.assertRaises(KeyError):
                    where({name: value for name, value in given.items() if name != key})

    def test_it_reads_no_file_and_starts_no_process_while_it_answers(self):
        if not getattr(audit, "installed", False):
            sys.addaudithook(audit)  # a hook stays for the process, so it watches only inside this test
            audit.installed = True
        copies = [json.loads(json.dumps(records)) for _, _, records, _ in FIXTURES]
        del TOUCHED[:]
        WATCHING[0] = True
        try:
            said = [where(records) for records in copies]
        finally:
            WATCHING[0] = False
        self.assertEqual(TOUCHED, [])
        self.assertEqual(len(said), len(FIXTURES))
        WATCHING[0] = True  # the control: a reading of one record is seen
        try:
            ceo_base.read_json(HERE / "ceo_stage.py")
        finally:
            WATCHING[0] = False
        self.assertIn("open", TOUCHED)
        tree = ast.parse((HERE / "ceo_stage.py").read_text(encoding="utf-8"))
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        self.assertFalse(names & {"open", "Path", "os", "subprocess", "git", "read_json", "held", "groups_alive",
                                  "at_work", "run_recorded", "order_snapshot", "now", "time", "datetime"})

    def test_the_yes_has_one_reader_and_ceo_stage_imports_ceo_base_alone(self):
        tree = ast.parse((HERE / "ceo_stage.py").read_text(encoding="utf-8"))
        imported = {node.module if isinstance(node, ast.ImportFrom) else alias.name for node in ast.walk(tree)
                    if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
        self.assertEqual({name for name in imported if name.startswith("ceo") or name in ("desk", "board", "jobs")},
                         {"ceo_base"})  # so ceo_orders and every module above it may call it
        defined = sorted(path.name for path in HERE.glob("*.py") if not path.name.startswith("test_") and any(
            isinstance(node, ast.FunctionDef) and node.name == "ceo_merge_pending"
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))))
        self.assertEqual(defined, ["ceo_stage.py"])
        for module in (ceo_status, ceo_door, ceo):
            self.assertIs(module.ceo_merge_pending, ceo_stage.ceo_merge_pending)
        for name in ("where", "move", "MOVES"):
            self.assertFalse(hasattr(ceo, name), name)  # each stays out of the chain of import *


class Moves(unittest.TestCase):
    """ceo_stage.move holds blueprint/main.cfg's moves, as TLC finds them, and refuses every other."""
    def test_the_table_is_the_37_moves_under_17_names_tlc_finds(self):
        held = {(name, before, after) for name, table in ceo_stage.MOVES.items()
                for before, afters in table.items() for after in afters}
        self.assertEqual(held, TLC_MOVES)
        self.assertEqual((len(TLC_MOVES), len({name for name, _, _ in TLC_MOVES})), (37, 17))

    def test_the_table_was_derived_from_these_blueprint_files(self):
        if not (HERE / "blueprint").is_dir():  # the public copy ships no blueprint/: the table stands alone
            return
        for name, pinned in PINNED.items():
            self.assertEqual(hashlib.sha256((HERE / "blueprint" / name).read_bytes()).hexdigest(), pinned,
                             f"blueprint/{name} is not the file ceo_stage.MOVES was derived from: derive the moves "
                             "again as order 613's step 2 does (TLC's -dump dot,actionlabels of blueprint/main.cfg), "
                             "and change MOVES in ceo_stage.py, FOUND and PINNED here together")

    def test_the_blueprints_trains_are_the_doors(self):
        cfg = HERE / "blueprint" / "main.cfg"
        if not cfg.parent.is_dir():  # the public copy ships no blueprint/: ceo_train.TRAIN stands alone
            return
        said = re.findall(r"^\s*MaxTrain = (\S+)\s*$", cfg.read_text(encoding="utf-8"), re.M)
        self.assertEqual(said, [str(ceo_train.TRAIN)], "blueprint/main.cfg's MaxTrain is not ceo_train.TRAIN, the most "
                         "pieces one of today's checks holds: check the blueprint again with it, as order 613 did")

    def test_move_answers_each_move_and_refuses_every_other_name_and_standing(self):
        names = {name for name, _, _ in TLC_MOVES} | {"Split", "SendBack", "Check", "Outlives", "failed", ""}
        wrong, answered = [], 0
        for name, (stage, review, yes) in itertools.product(sorted(names), itertools.product(
                sorted(STAGES), sorted(REVIEWS), (False, True))):
            legal = {after for one, before, after in TLC_MOVES if (one, before) == (name, (stage, review, yes))}
            try:
                said = ceo_stage.move({"stage": stage, "review": review, "yes": yes}, name)
                answered += 1
                if not legal or {(one["stage"], one["review"], one["yes"]) for one in said} != legal or any(
                        set(one) != {"stage", "review", "yes"} for one in said):
                    wrong.append((name, stage, review, yes, said))
            except ceo_base.Refused as why:
                if legal or str(why) != f"{name} is no move of the blueprint from {stage}/{review}" + "/yes" * yes:
                    wrong.append((name, stage, review, yes, str(why)))
        self.assertEqual(wrong, [])
        self.assertEqual(answered, len({(name, before) for name, before, _ in TLC_MOVES}))

    def test_move_reads_no_file_and_starts_no_process_while_it_answers(self):
        if not getattr(audit, "installed", False):
            sys.addaudithook(audit)
            audit.installed = True
        del TOUCHED[:]
        WATCHING[0] = True
        try:
            said = [ceo_stage.move(dict(zip(("stage", "review", "yes"), before)), name) for name, before, _ in TLC_MOVES]
            with self.assertRaises(ceo_base.Refused):
                ceo_stage.move({"stage": "cut", "review": "none", "yes": False}, "merged")
        finally:
            WATCHING[0] = False
        self.assertEqual(TOUCHED, [])
        self.assertEqual(len(said), len(TLC_MOVES))
        WATCHING[0] = True  # the control: a reading of one record is seen
        try:
            ceo_base.read_json(HERE / "ceo_stage.py")
        finally:
            WATCHING[0] = False
        self.assertIn("open", TOUCHED)


class TodaysReaders(unittest.TestCase):
    """Real record files in a scratch repository, read by order_snapshot, door_runs and desk.situation."""
    # The desk's four partings from the blueprint: a run the tick reruns by itself and a piece the door sent back to
    # be built need attention, a failed review the CEO said to merge reads as its findings, a hand landing is unread.
    PARTINGS = {"a run retry": "needs attention", "red twice at the door": "needs attention",
                "the CEO's yes on a failed review": "needs attention", "the CEO's yes after red twice": "needs attention",
                "landed by hand": "queued", "landed by hand on the CEO's yes": "needs attention"}

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="stage-")
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name).resolve()
        (self.repo / "orders").mkdir()
        (self.repo / ".gitignore").write_text(".ceo/\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "a repository")
        self.main = self.git("rev-parse", "HEAD")
        self.side = self.git("commit-tree", "-p", "HEAD", "-m", "a merge main does not hold", "HEAD^{tree}")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=probe", "-c", "user.email=probe@example.invalid", "-c",
                               "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
                              cwd=self.repo, capture_output=True, text=True, check=True).stdout.strip()

    def write(self, number, records):
        """The round's record files as the kernel leaves them; its slug and order path."""
        slug, ceo_dir = f"{number}-piece", self.repo / ".ceo"
        order, run = f"orders/{slug}.md", ceo_dir / "runs" / slug
        (self.repo / order).write_text("# a piece\n")
        if records["result"] or records["review"] or records["begun"] and not records["swept"]:
            run.mkdir(parents=True)
            (run / "worker.log").write_text("building\n")
        for record in ("result", "review"):
            if records[record]:
                (run / f"{record}.json").write_text(json.dumps({"order": order, **records[record]}))
        for folder, there, text in (("swept", records["swept"], json.dumps(records["swept"])),
                                    ("landed-by-hand", records["by_hand"], "")):
            if there:
                (ceo_dir / folder).mkdir(exist_ok=True)
                (ceo_dir / folder / slug).write_text(text)
        if records["cut"]:
            (self.repo / order).with_suffix(".cut").write_text("cut\n")
        return slug, order

    def read(self, slug, order):
        """The round's records read back as a caller of where() reads them, no process at work."""
        ceo_dir, read = self.repo / ".ceo", ceo_base.read_json
        result, swept = read(ceo_dir / "runs" / slug / "result.json"), read(ceo_dir / "swept" / slug)
        merged = (result or swept).get("merged")
        on_main = bool(merged) and subprocess.run(["git", "merge-base", "--is-ancestor", merged, self.main],
                                                  cwd=self.repo, capture_output=True).returncode == 0
        return {"result": result, "review": read(ceo_dir / "runs" / slug / "review.json"), "swept": swept,
                "cut": (self.repo / order).with_suffix(".cut").exists(),
                "by_hand": (ceo_dir / "landed-by-hand" / slug).exists(), "on_main": on_main,
                "begun": ceo_base.run_recorded(self.repo, slug), "at_work": ""}

    @staticmethod
    def word(stage, review):
        """The owner's status word for a blueprint state."""
        return ("finished" if stage in ("cut", "merged") else "needs attention" if stage == "filed"
                or stage == "reviewing" and review in ("survives", "fails", "blocked", "silent")
                else "stopped" if stage == "building" else "queued")  # no process at work, so nothing runs

    def test_order_snapshot_door_runs_and_the_desk_agree_but_the_desks_four_partings(self):
        written = []
        for number, (_, name, records, want) in enumerate(pieces(self.main, self.side), 701):
            if not records["at_work"]:  # a live process holds it: its caller reads that from locks, not records
                written.append((name, *self.write(number, records), want))
        snapshot = ceo_orders.order_snapshot(self.repo)
        doors = {slug for slug, _ in ceo_door.door_runs(self.repo)}
        for name, slug, order, want in written:
            with self.subTest(piece=name):
                records = self.read(slug, order)
                said = where(records)
                self.assertEqual((said["stage"], said["review"], said["yes"]), want)
                stage, review, row, result = said["stage"], said["review"], snapshot[order], records["result"]
                merged = bool(row["merged"]) and records["on_main"] or row["complete"]
                self.assertEqual(stage == "merged", merged, row)
                self.assertEqual(stage == "cut", row["cut"] and not merged, row)
                if row["reviewed"] and stage not in ("cut", "merged"):
                    self.assertIn((stage, review), (("approved", "none"), ("reviewing", "survives")))
                cleaning = bool(result.get("merged")) and not result.get("cleared")  # a merge the door still clears
                self.assertEqual(slug in doors, stage == "approved" or cleaning)
                if (self.repo / ".ceo" / "runs" / slug).is_dir():
                    status = desk.situation(self.repo, slug, order, result, records["review"], {},
                                            ("origin", "owner/repo"), None, [self.main])[0]
                    self.assertEqual(status, self.PARTINGS.get(name, self.word(stage, review)))
        self.assertTrue({"a run retry", "red twice at the door", "landed by hand"} <= {one[0] for one in written})


if __name__ == "__main__":
    unittest.main()
