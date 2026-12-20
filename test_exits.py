"""Every state the kernel writes has a row and a real exit in EXITS.md, kept closed by AST scan."""
import ast
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import ceo_stage
import test_stage

HERE = Path(__file__).resolve().parent
DERIVED_SOURCES = {"MOVES", "decision", "state", "verdict", "event", "plan", "ended"}
HAND_SOURCES = {"reason", "record", "condition", "view"}
SOURCES = DERIVED_SOURCES | HAND_SOURCES
KINDS = {"piece", "review", "door", "stall", "decision", "plan line", "draft", "machine"}
MOVERS = {"builder", "reviewer", "door", "decider", "tick", "heartbeat", "watch", "CEO chat", "owner"}
OWNERS = {"m1b", "m1c", "809", "813"}
CASE_RE = re.compile(r"OUT|(?:[1-9]|10)(?:/(?:[1-9]|10))*")
OWNER_ACT = ("taste:", "blocker:", "try:")
# Refused words match as stems, so every inflection counts (announcements, pre-announced, unsettled, expiry); `settl`
# counts in the act's words only, outside backticks, where `ceo_run.settle` is a function's name, not a claim.
ANNOUNCE_RE = re.compile(r"announc|settled", re.I)
SETTLE_RE = re.compile(r"settl", re.I)
AGE_RE = re.compile(r"(?:^|[^a-z])(?:minutes?|hours?|days?)\b", re.I)
DROP_RE = re.compile(r"drop|expir|forg[eo]t|skip|ignor", re.I)

# Non-constant event() kinds (ast.unparse text -> the event names that call can emit).
ECHOES = {
    "result['state']": ("done", "failed", "blocked"),
    "{'fails': 'failed'}.get(verdict, verdict)": ("failed", "blocked"),
}

# Rows whose built column is OWED <owner>, keyed by (source, state) as written in EXITS.md.
OWED = {
    ("state", "not yet run"): "m1b",
    ("record", ".ceo/ready/<slug>.json: floor"): "m1c",
    ("record", ".ceo/locks/<slug>.run: free, its result written"): "m1c",
    ("condition", "tick silent"): "m1c",
    ("condition", "lock held by a hung live process"): "m1c",
    ("condition", "disk under the floor"): "m1c",
    ("condition", "origin unreachable"): "m1c",
    ("condition", "login dry"): "m1c",
}


def norm(text):
    """Normalize a trailing <placeholder> to <> for comparison."""
    return re.sub(r"<[^<>]*>$", "<>", text.strip())


def row_source(row):
    """(source, where) split from a row's written by cell."""
    text = row["written by"]
    if ":" not in text:
        return "", ""
    source, where = text.split(":", 1)
    return source.strip(), where.strip()


def _const_str(node):
    """Exact string if node folds to a string constant, else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _const_str(node.left), _const_str(node.right)
        if left is not None and right is not None:
            return left + right
    if isinstance(node, ast.JoinedStr) and all(isinstance(p, ast.Constant) and isinstance(p.value, str) for p in node.values):
        return "".join(p.value for p in node.values)
    return None


def constants(node):
    """String constants (or P<> fixed prefixes) that expression node may evaluate to; empty string is no state."""
    if node is None:
        return set()
    if (exact := _const_str(node)) is not None:
        return {exact} if exact else set()
    if isinstance(node, ast.IfExp):
        return constants(node.body) | constants(node.orelse)
    if isinstance(node, ast.BoolOp):
        return set().union(*(constants(v) for v in node.values))
    if isinstance(node, ast.NamedExpr):
        return constants(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        prefix = _const_str(node.left)
        return {prefix + "<>"} if prefix else set()
    if isinstance(node, ast.JoinedStr):
        parts = []
        for part in node.values:
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                parts.append(part.value)
            else:
                break
        prefix = "".join(parts)
        return {prefix + "<>"} if prefix else set()
    return set()


def _assign_pairs(target, value):
    """Yield (target, value) pairs, unpacking matching tuple/list assignments."""
    if isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (ast.Tuple, ast.List)) and len(target.elts) == len(value.elts):
        for t, v in zip(target.elts, value.elts):
            yield from _assign_pairs(t, v)
    else:
        yield target, value


def _load_moves(root):
    """Read ceo_stage.MOVES and its line number from root/ceo_stage.py."""
    path = root / "ceo_stage.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    line = next((n.lineno for n in tree.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == "MOVES" for t in n.targets)), 1)
    if root.resolve() == HERE:
        return ceo_stage.MOVES, f"ceo_stage.py:{line}"
    spec = importlib.util.spec_from_file_location("_ceo_stage_scan", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.MOVES, f"ceo_stage.py:{line}"


def _retry_values(root):
    """Constants ceo_base.retry assigns to record[field], read from root/ceo_base.py."""
    path = root / "ceo_base.py"
    if not path.is_file():
        return set()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "retry" and len(node.args.args) >= 2:
            rec, field = node.args.args[0].arg, node.args.args[1].arg
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assign):
                    for t, v in (pair for target in sub.targets for pair in _assign_pairs(target, sub.value)):
                        if (isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id == rec
                                and isinstance(t.slice, ast.Name) and t.slice.id == field):
                            found |= constants(v)
    return found


def _record_draft_index(root):
    """Positional index of `ended` in ceo_draft.record_draft, read from root/ceo_draft.py."""
    path = root / "ceo_draft.py"
    if not path.is_file():
        return None
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "record_draft":
            names = [arg.arg for arg in node.args.args]
            return names.index("ended") if "ended" in names else None
    return None


def _check_work_tla(root, stages, reviews):
    """When root/blueprint/Work.tla exists, require every active Stages/Reviews name to appear in MOVES."""
    tla = root / "blueprint" / "Work.tla"
    if not tla.is_file():
        return
    text = test_stage.active(tla.read_text(encoding="utf-8"))
    missing = []
    for kind, seen in (("Stages", stages), ("Reviews", reviews)):
        lines = re.findall(rf"^{kind} == \{{(.*)\}}\s*$", text, re.M)
        if len(lines) != 1:
            missing.append(f"MOVES: Work.tla {kind} (found {len(lines)} active lines, expected 1)")
            continue
        if re.sub(r'"[^"]*"|[\s,]', "", lines[0]):
            missing.append(f"MOVES: Work.tla {kind} (holds unquoted name)")
        for name in re.findall(r'"([^"]*)"', lines[0]):
            if name not in seen:
                missing.append(f"MOVES: {name} (in blueprint/Work.tla {kind} but not in ceo_stage.MOVES)")
    if missing:
        raise AssertionError("blueprint/Work.tla names absent from ceo_stage.MOVES: "
                             + "; ".join(missing) + "; add them to ceo_stage.MOVES and EXITS.md")


def _decisions(root, tree):
    """{name: 'ceo_decisions.py:<line>'} for every member of ceo_decisions.DECISIONS as the code under root builds it,
    read by importing it in a child with root first on its path (so a tuple added to, rebuilt or extended counts), at
    the line of its string in a statement binding DECISIONS, else at the last such statement."""
    code = ("import json, sys; sys.path.insert(0, sys.argv[1]); import ceo_decisions; "
            "print(json.dumps([n for n in ceo_decisions.DECISIONS if isinstance(n, str)]))")
    done = subprocess.run([sys.executable, "-B", "-I", "-c", code, str(root)], cwd=root, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=300)
    if done.returncode or not done.stdout.strip():
        raise AssertionError(f"ceo_decisions.DECISIONS cannot be read under {root}: {done.stderr.strip()[-2000:]}")
    lines, binds = {}, [1]
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
            node, (ast.AugAssign, ast.AnnAssign)) else []
        for t, v in (pair for target in targets for pair in _assign_pairs(target, node.value)):
            if isinstance(t, ast.Name) and t.id == "DECISIONS":
                binds.append(node.lineno)
                for sub in ast.walk(v) if v is not None else ():
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                        lines.setdefault(sub.value, sub.lineno)
    names = json.loads(done.stdout.strip().splitlines()[-1])
    return {name: f"ceo_decisions.py:{lines.get(name, binds[-1])}" for name in names if name}


def derived(root=HERE):
    """{(source, name): sorted ['file:line', ...]} derived from top-level kernel modules under root via ast, and from
    ceo_decisions.DECISIONS and ceo_stage.MOVES as their modules build them."""
    root, found = Path(root).resolve(), {}  # once, so every reader and the child see one absolute checkout
    add = lambda src, name, where: found.setdefault((src, name), set()).add(where)
    moves, moves_loc = _load_moves(root)
    stages, reviews = set(), set()
    for table in moves.values():
        for before, afters in table.items():
            for stage, review, yes in (before, *afters):
                stages.add(stage)
                reviews.add(review)
                add("MOVES", f"{stage}/{review}" + ("/yes" if yes else ""), moves_loc)
    _check_work_tla(root, stages, reviews)
    retry_vals, ended_idx, unknown_events = _retry_values(root), _record_draft_index(root), []
    mods = sorted(p for p in root.glob("*.py") if not p.name.startswith("test_"))
    for path in mods:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if path.name == "ceo_decisions.py":
            for val, where in _decisions(root, tree).items():
                add("decision", val, where)
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and k.value in ("decision", "state", "verdict"):
                        for val in constants(v):
                            add(k.value, val, f"{path.name}:{getattr(v, 'lineno', node.lineno)}")
            elif isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg in ("decision", "state", "verdict"):
                        for val in constants(kw.value):
                            add(kw.arg, val, f"{path.name}:{kw.lineno}")
                fname = (node.func.id if isinstance(node.func, ast.Name)
                         else node.func.attr if isinstance(node.func, ast.Attribute) else None)
                if fname == "retry" and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and node.args[1].value in ("state", "verdict"):
                    for val in retry_vals:
                        add(node.args[1].value, val, f"{path.name}:{node.lineno}")
                elif fname == "event":
                    arg = node.args[1] if len(node.args) >= 2 else next((kw.value for kw in node.keywords if kw.arg == "kind"), None)
                    if arg is not None:
                        if vals := constants(arg):
                            for val in vals:
                                add("event", val, f"{path.name}:{node.lineno}")
                        elif (expr := ast.unparse(arg)) in ECHOES:
                            for val in ECHOES[expr]:
                                add("event", val, f"{path.name}:{node.lineno}")
                        else:
                            unknown_events.append(f"event: {expr} ({path.name}:{node.lineno})")
                elif fname == "record_draft":
                    arg = next((kw.value for kw in node.keywords if kw.arg == "ended"),
                               node.args[ended_idx] if ended_idx is not None and len(node.args) > ended_idx else None)
                    if arg is not None:
                        for val in constants(arg):
                            add("ended", val, f"{path.name}:{node.lineno}")
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if node.value is None:
                    continue
                for t, v in (pair for target in targets for pair in _assign_pairs(target, node.value)):
                    if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value in ("decision", "state", "verdict"):
                        for val in constants(v):
                            add(t.slice.value, val, f"{path.name}:{node.lineno}")
                    if path.name == "ceo_orders.py":
                        if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id == "states":
                            for val in constants(v):
                                add("plan", val, f"{path.name}:{node.lineno}")
                        elif isinstance(t, ast.Name) and t.id == "phase":
                            for val in constants(v):
                                add("plan", val, f"{path.name}:{node.lineno}")
    if unknown_events:
        raise AssertionError("unpinned event() kinds with no constants: " + "; ".join(sorted(unknown_events))
                             + "; pin each expression in test_exits.ECHOES and add a row to EXITS.md")
    return {pair: sorted(places) for pair, places in found.items()}


def unrowed(rows, found):
    """`<source>: <name> (<places>)` for each (source, name) of found, derived()'s answer, that no row of rows keys."""
    table = {(row_source(r)[0], norm(r["state"])) for r in rows}
    return [f"{src}: {name} ({', '.join(places)})" for (src, name), places in sorted(found.items())
            if (src, norm(name)) not in table]


def refused(rows):
    """`<source>: <state> (<why>)` for each row whose exit is an announcement or a settling, or a silent cutoff by age."""
    bad = []
    for row in rows:
        label, words = f"{row_source(row)[0]}: {row['state']}", re.sub(r"`[^`]*`", " ", row["act"])
        if ANNOUNCE_RE.search(row["act"]) or SETTLE_RE.search(words):
            bad.append(f"{label} (announcement/settled exit)")
        if AGE_RE.search(row["deadline"]) and DROP_RE.search(row["act"]):
            bad.append(f"{label} (silent cutoff by age)")
    return bad


def kernel_functions(root=HERE):
    """{module_stem: set_of_defined_function_names} for every top-level kernel module under root."""
    defs = {}
    for path in sorted(Path(root).glob("*.py")):
        if path.name.startswith("test_"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        names |= {t.id for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Lambda)
                  for t in n.targets if isinstance(t, ast.Name)}
        defs[path.stem] = names
    return defs


def emitters(root=HERE):
    """{event name: {'module.function', ...}} of each top-level function or lambda under root whose body emits it."""
    names = {}
    for (src, name), places in derived(root).items():
        for place in places if src == "event" else ():
            file, line = place.rsplit(":", 1)
            body = ast.parse((Path(root) / file).read_text(encoding="utf-8")).body
            names.setdefault(name, set()).update(f"{file[:-3]}.{n.name if hasattr(n, 'name') else n.targets[0].id}" for n in body
                                                 if isinstance(n, (ast.FunctionDef, ast.Assign)) and n.lineno <= int(line) <= n.end_lineno)
    return names


class Exits(unittest.TestCase):
    def setUp(self):
        self.rows = ceo_stage.exits(HERE)

    def test_a_every_derived_state_has_a_row(self):
        missing = unrowed(self.rows, derived(HERE))
        self.assertEqual(missing, [], "derived states missing from EXITS.md: " + "; ".join(missing)
                         + "; add a row to EXITS.md for each")

    def test_b_every_row_is_well_formed_and_unique(self):
        bad, seen = [], set()
        for row in self.rows:
            src, where = row_source(row)
            state, label = row["state"], f"{src or '?'}: {row['state'] or '(empty)'}"
            issues = []
            if not state:
                issues.append("empty state")
            if src not in SOURCES or not where:
                issues.append(f"bad written by {row['written by']!r}")
            if row["kind"] not in KINDS:
                issues.append(f"unknown kind {row['kind']!r}")
            if row["mover"] not in MOVERS:
                issues.append(f"unknown mover {row['mover']!r}")
            if not CASE_RE.fullmatch(row["case"]):
                issues.append(f"bad case {row['case']!r}")
            built = row["built"]
            if built != "yes" and not (built.startswith("OWED ") and built[5:] in OWNERS):
                issues.append(f"bad built {built!r}")
            for col in ("deadline", "mover", "act"):
                if not row[col]:
                    issues.append(f"empty {col}")
            key = (src, norm(state))
            if key in seen:
                issues.append("duplicate key")
            seen.add(key)
            if issues:
                bad.append(f"{label} ({', '.join(issues)})")
        self.assertEqual(bad, [], "malformed or duplicate EXITS.md rows: " + "; ".join(bad)
                         + "; fix each row's columns and keep every (source, state) unique")

    def test_c_owner_acts_are_only_taste_blocker_or_try(self):
        bad = [f"{row_source(r)[0]}: {r['state']}" for r in self.rows
               if r["mover"] == "owner" and not r["act"].startswith(OWNER_ACT)]
        self.assertEqual(bad, [], "owner rows whose act is not taste:, blocker: or try: " + "; ".join(bad)
                         + "; move the choice to a kernel mover or begin the act with taste:, blocker: or try:")

    def test_d_built_agrees_with_owed_both_ways(self):
        table_owed = {(src, norm(r["state"])): (r["state"], r["built"][5:])
                      for r in self.rows for src in [row_source(r)[0]] if r["built"].startswith("OWED ")}
        pinned, bad = {}, []
        for (src, st), owner in OWED.items():
            key = (src, norm(st))
            if key in pinned:
                bad.append(f"{src}: {st} (duplicate key in test_exits.OWED)")
            if owner not in OWNERS:
                bad.append(f"{src}: {st} (unknown owner {owner!r} in test_exits.OWED)")
            pinned[key] = (st, owner)
        for key in sorted(table_owed.keys() | pinned.keys()):
            t, p = table_owed.get(key), pinned.get(key)
            label = f"{key[0]}: {(t or p)[0]}"
            if t is None:
                bad.append(f"{label} (in OWED as {p[1]!r}, not OWED in EXITS.md)")
            elif p is None:
                bad.append(f"{label} (OWED {t[1]!r} in EXITS.md, missing from test_exits.OWED)")
            elif t[1] != p[1]:
                bad.append(f"{label} (EXITS.md OWED {t[1]!r} != test_exits.OWED {p[1]!r})")
        self.assertEqual(bad, [], "EXITS.md built column and test_exits.OWED disagree: " + "; ".join(bad)
                         + "; keep EXITS.md and test_exits.OWED in sync")

    def test_e_built_yes_rows_name_a_kernel_function(self):
        defs = kernel_functions(HERE)
        bad = []
        for row in self.rows:
            if row["built"] != "yes":
                continue
            refs = re.findall(r"`([A-Za-z_]\w*)\.([A-Za-z_]\w*)(?:\(\))?`", row["act"])
            if not any(mod in defs and fn in defs[mod] for mod, fn in refs):
                bad.append(f"{row_source(row)[0]}: {row['state']}")
        self.assertEqual(bad, [], "built: yes rows naming no kernel module.function in backticks: " + "; ".join(bad)
                         + "; name the running kernel `module.function` in act or mark the row OWED")

    def test_f_no_announce_settled_or_silent_age_cutoff(self):
        bad = refused(self.rows)
        self.assertEqual(bad, [], "refused exits in EXITS.md: " + "; ".join(bad)
                         + "; replace announcements and silent age drops with a mover that moves the piece")

    def test_g_exits_reader_reads_repo_and_refuses_bad_forms(self):
        self.assertGreater(len(self.rows), 100)
        self.assertTrue(all(tuple(r.keys()) == ceo_stage.EXIT_COLUMNS for r in self.rows))
        header = "| " + " | ".join(ceo_stage.EXIT_COLUMNS) + " |\n"
        sep = "| " + " | ".join(["---"] * len(ceo_stage.EXIT_COLUMNS)) + " |\n"
        row = "| a | b | c | d | e | f | g | h |\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ceo_stage.Refused):
                ceo_stage.exits(root)
            for why, content in [
                ("no table", "just prose\n"),
                ("two tables", header + sep + row + "\n" + header + sep + row),
                ("wrong header", header.replace("mover", "owner") + sep + row),
                ("no separator", header + row),
                ("bad separator", header + "| --- | --- | --- | --- | --- | --- | --- | bad |\n" + row),
                ("wrong cell count", header + sep + "| a | b | c |\n"),
                ("too many cells", header + sep + "| a | b | c | d | e | f | g | h | i |\n"),
            ]:
                with self.subTest(why=why):
                    (root / "EXITS.md").write_text(content, encoding="utf-8")
                    with self.assertRaises(ceo_stage.Refused):
                        ceo_stage.exits(root)
            (root / "EXITS.md").write_text("Intro.\n\n" + header + sep + " |  x  | b | c | d | e | f | g | h | \n"
                                           "| y | b | c | d | e | f | g | h\n", encoding="utf-8")  # Markdown's row too
            parsed = ceo_stage.exits(root)
            self.assertEqual(parsed, [dict(zip(ceo_stage.EXIT_COLUMNS, (first, "b", "c", "d", "e", "f", "g", "h")))
                                      for first in ("x", "y")])

    def test_h_a_yes_row_names_a_mover_with_a_clock_never_a_chat(self):
        bad = [f"{row_source(r)[0]}: {r['state']}" for r in self.rows if r["built"] == "yes" and r["mover"] == "CEO chat"]
        self.assertEqual(bad, [], "built: yes rows moved only by a CEO chat, which keeps no clock and moves nothing on "
                         "main by itself: " + "; ".join(bad) + "; name the kernel mover that moves it, or mark it OWED")

    def test_i_every_member_of_decisions_has_a_row_however_the_tuple_is_built(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in (p for pattern in ("*.py", "tools/*.py", "ears/*.py") for p in HERE.glob(pattern)):
                if not path.name.startswith("test_"):
                    (root / path.relative_to(HERE)).parent.mkdir(parents=True, exist_ok=True)
                    (root / path.relative_to(HERE)).write_bytes(path.read_bytes())
            source = (HERE / "ceo_decisions.py").read_text(encoding="utf-8")
            at = source.index("\n", source.index("\nDECISIONS, REVISION_CAP =") + 1)
            for extra in ('DECISIONS += ("handoff",)', 'DECISIONS = (*DECISIONS, "hand" + "off")',
                          'DECISIONS = tuple(sorted({*DECISIONS, "handoff"}))'):
                with self.subTest(extra=extra):
                    (root / "ceo_decisions.py").write_text(source[:at] + "\n" + extra + source[at:], encoding="utf-8")
                    found = derived(root)
                    self.assertIn(("decision", "handoff"), found, f"derived() missed the member {extra} adds")
                    self.assertTrue(any(m.startswith("decision: handoff (ceo_decisions.py:")
                                        for m in unrowed(self.rows, found)), "test_a would pass with no row for handoff")

    def test_j_refused_words_count_in_every_inflection(self):
        row = next(r for r in self.rows if r["state"] == "waiting for <n>" and r["written by"].startswith("plan:"))
        for deadline, act in [("the next tick pass", "the waiting order is Announced to the CEO chat"),
                              ("the next tick pass", "an unannounced end of the wait counts as its exit"),
                              ("the next tick pass", "the wait is left unsettled for the decider"),
                              ("the next tick pass", "the CEO chat settles the wait with a line under Held"),
                              ("the next tick pass", "a settlement is written for `ceo_decisions.dispatch`"),
                              ("stall_minutes after its last progress", "its expiry clears the order from the plan"),
                              ("3 days after it is written", "the tick treats the draft as ignorable"),
                              ("2 hours after its last progress", "`ceo_status.watch_stalls` lets it fall off as a dropout")]:
            with self.subTest(act=act):
                self.assertTrue(any(m.startswith("plan: waiting for <n> (") for m in refused([dict(row, deadline=deadline, act=act)])),
                                f"test_f accepts an exit that is {act!r} by {deadline!r}")
        named = "`ceo_run.settle` records the finished run and `ceo_agents.start` starts the next"  # a name is no claim
        self.assertEqual(refused([dict(row, deadline="the next tick pass", act=named)]), [])

    def test_k_the_reader_takes_every_row_markdown_draws_and_refuses_every_other_table(self):
        bare = lambda cells: " | ".join(cells)
        header, sep = bare(ceo_stage.EXIT_COLUMNS), bare(["---"] * len(ceo_stage.EXIT_COLUMNS))
        rows = [f"| a1 | {bare('bcdefg')} | h |", f"a2 | {bare('bcdefg')} | h", f"| a3 | {bare('bcdefg')} | h",
                f"a4 | {bare('bcdefg')} | h |"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for top in (f"| {header} |\n| {sep} |\n", f"{header}\n:{sep}:\n"):
                (root / "EXITS.md").write_text("Intro.\n\n" + top + "\n".join(rows) + "\n", encoding="utf-8")
                self.assertEqual([r["state"] for r in ceo_stage.exits(root)], ["a1", "a2", "a3", "a4"])
                self.assertTrue(all(r["built"] == "h" and r["act"] == "g" for r in ceo_stage.exits(root)))
            table = f"| {header} |\n| {sep} |\n{rows[0]}\n"
            for why, content in [("a line right under the table is a row of one cell", table + "a note under it\n"),
                                 ("a row after a blank line", table + "\n" + rows[0] + "\n"),
                                 ("a second table, pipes at the end only", table + "\nitem | owner |\n--- | --- |\nx | y |\n"),
                                 ("a second table under prose", "Prose.\nitem | owner\n:-- | --:\n\n" + table),
                                 ("an escaped pipe in a cell", table.replace("| a1 |", "| a1 \\| x |"))]:
                with self.subTest(why=why):
                    (root / "EXITS.md").write_text(content, encoding="utf-8")
                    with self.assertRaises(ceo_stage.Refused):
                        ceo_stage.exits(root)

    def test_l_a_checkout_given_relative_derives_as_given_absolute(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "checkout"
            for path in (p for pattern in ("*.py", "tools/*.py", "ears/*.py", "blueprint/*") for p in HERE.glob(pattern)):
                if not path.name.startswith("test_") and path.is_file():
                    (root / path.relative_to(HERE)).parent.mkdir(parents=True, exist_ok=True)
                    (root / path.relative_to(HERE)).write_bytes(path.read_bytes())
            expected = derived(root)
            self.assertIn(("decision", "round"), expected)
            here = os.getcwd()
            os.chdir(tmp)
            try:
                got = derived(Path("checkout"))
            finally:
                os.chdir(here)
            self.assertEqual(got, expected, "a relative path must scan the same checkout")

    def test_m_every_event_row_names_each_function_that_emits_it(self):
        writers = {norm(row["state"]): row["written by"] for row in self.rows if row_source(row)[0] == "event"}
        bad = sorted(f"{name}: {fn}" for name, fns in emitters(HERE).items() for fn in fns
                     if not re.search(rf"(?<![\w.]){re.escape(fn)}(?!\w)", writers.get(norm(name), "")))
        self.assertIn("ceo_decisions.apply", emitters(HERE).get("merge", ()), "the merge event's emitter is not found")
        self.assertEqual(bad, [], "events whose EXITS.md row does not name the function emitting them: " + "; ".join(bad))


if __name__ == "__main__":
    unittest.main()
