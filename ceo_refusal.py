"""Why the merge door refused a piece and what comes next: its cause and evidence, read from the check's own output (a
failed done-when, a failed test, a gate rule, or a signal's cut-off before any verdict); a cut-off check taken again; a red
main, which parks a piece and blames none; the join round of a conflict. ceo_door.py runs the checks and keeps what this returns."""
from ceo_run import *
from ceo_scope import scope_block  # the done-when block a join keeps

CAUSES = ("done-when", "gate-test", "gate-rule", "signal")
SIGNALS = ("SIGHUP", "SIGINT", "SIGKILL", "SIGTERM")  # what ends a check from outside: a stop, never a verdict (taken_again)
TAIL = 20  # the non-empty output lines a refusal naming no test or rule keeps
HEADER = re.compile(r"^(?:FAIL|ERROR|UNEXPECTED SUCCESS): (\S+) \(([\w.]+)\)")  # unittest's line naming a test that fails a run
SUMMARY = re.compile(r"^gate: (\d+) test files ran, at most \d+ at once; these failed:((?: \w+)+)\s*$")
RAN, END = re.compile(r"^Ran \d+ tests? in \S+$"), re.compile(r"^(?:OK|FAILED|NO TESTS RAN)(?: \(.*\))?$")  # a file's run ends
OWN = re.compile(r"^gate: (?!\d+ test files ran|\S+ failed beside the others|this tree passed in full)"
                 r"(?!.* could not be written: (?:nothing is recorded|its times are not kept))")  # a gate rule, not its report


def lines(output):
    return [line.rstrip() for line in output.replace("\r\n", "\n").replace("\r", "\n").split("\n") if line.strip()]


def tests_of(said):
    """Each failing test id, module.Class.method, of a file the gate's last summary names failed, or in unittest's own
    report (after its line of = or another unexpected success) past the passing files' runs (as many runs ended as
    files passed), whatever module holds the test. A failing file with no test named stands as itself (killed, or not
    imported); with one run ended per failing file, a test named in its run is its. A passing file's line is none."""
    at = next((i for i in reversed(range(len(said))) if SUMMARY.match(said[i])), None)
    total, failed = (int(SUMMARY.match(said[at])[1]), SUMMARY.match(said[at])[2].split()) if at is not None else (0, [])
    ends = [i for i in range(1, at or 0) if END.match(said[i]) and RAN.match(said[i - 1])]
    passing = total - len(failed)
    start = None if at is None or not 0 <= passing <= len(ends) else ends[passing - 1] + 1 if passing else 0
    apart = start is not None and sum(end >= start for end in ends) == len(failed)
    ids, owners, last = [], set(), None
    for i, found in enumerate(map(HEADER.match, said)):
        if not found or i < (start or 0): continue
        method, dotted, module = found[1], found[2], found[2].split(".", 1)[0]  # 3.10 names the class alone, 3.11 the method too
        reported = start is not None and i and (said[i - 1] == "=" * 70 or last == i - 1 and said[i].startswith("UNEXPECTED SUCCESS: "))
        if at is None or module in failed or reported:
            ids.append(dotted if dotted.endswith(f".{method}") else f"{dotted}.{method}")
            owners.add(failed[sum(start <= end < i for end in ends)] if apart and i < at else module)
            last = i
    return list(dict.fromkeys(ids + [name for name in failed if name not in owners]))


def refusal(what, output):
    """(cause, evidence) of a check that exited non-zero: what ran ("./gate.sh" or a done-when block) and its own output."""
    said = lines(output)
    if what == "./gate.sh":
        if tests := tests_of(said): return "gate-test", {"tests": tests}
        if rules := [line for line in said if OWN.match(line)]: return "gate-rule", {"rule": "\n".join(rules)}
        return "gate-test", {"tests": [], "output": said[-TAIL:]}  # a gate naming neither: its tail says what
    return "done-when", {"output": said[-TAIL:]}


def cut_off(code, output):
    """("signal", evidence) of a check one of SIGNALS ended, or None: its exit is minus the signal's number (the check
    itself was ended) or 128 plus it (the shell's word for a command ended). The door's own clock leaves no exit (None),
    and a check that exited 1, or any other code, gave a verdict: neither is a signal."""
    if type(code) is not int: return None
    number = -code if code < 0 else code - 128
    name = next((one for one in SIGNALS if getattr(signal, one) == number), None)
    return ("signal", {"signal": name, "output": lines(output)[-TAIL:]}) if name else None


def said(cause, evidence):
    """The evidence of a refusal in one line, for STATUS.md, the events and the decider: output kept by its end, the
    whole at most about 4000 characters."""
    output = " | ".join(evidence.get("output") or ())[-3000:]
    if cause == "done-when":
        step = f"line {evidence['line']} `{evidence.get('step', '')[:500]}`" if "line" in evidence else "no failing line named"
        text = f"{step}; its last output: {output or '(none)'}"
    elif cause == "gate-test": text = " ".join(evidence.get("tests") or ())[:4000] or output or "(no output)"
    elif cause == "signal": text = f"{evidence.get('signal')} cut it off with no verdict; its last output: {output or '(none)'}"
    else: text = " | ".join(evidence.get("rule", "").split("\n"))[:4000]
    return f"{cause}: {text}"


def door_failure(failure):
    """A door failure in one line; a record without a cause (a check the clock ended, an older door's) names none."""
    clock = f"{failure['limit_seconds']}s " if "limit_seconds" in failure else ""  # an older door's record names none
    ran = f"ran past the {clock}wall clock" if failure["exit"] is None else f"exited {failure['exit']}"
    why = f": {said(failure['cause'], failure.get('evidence') or {})}" if failure.get("cause") in CAUSES else ""
    return f"{failure['what']} {ran} on the joined commit {failure['joined']}{why}"


# A merge check cut off from outside the door: a signal ended its done-when or its gate before any verdict (cut_off()). It
# merges nothing, spends no round and no join, files nothing and blames no piece of a shared check, which is never halved:
# each piece it held keeps one `signal` row in result.json's door_signals, and the door takes it again on its next pass,
# unasked. The LIMIT-th check cut off in a row on one head holds the piece as needing attention, decidable at once
# (ceo_activity.decidable): one wake of the decider, the rows in its records. ceo_door.merge calls taken_again() on each
# check that did not pass, before any other reading of it.
LIMIT = 3  # checks cut off in a row on one head: the last holds the piece for the decider


def streak(record):
    """The signal rows of the piece's present run of cut-off checks: on its head, with no verdict at the door
    (door_failures) since, and after the last row that held it, which a decision ends."""
    rows, verdicts, kept = [], len(record.get("door_failures") or ()), record.get("door_signals")
    for row in kept if isinstance(kept, list) else ():
        ours = isinstance(row, dict) and row.get("head") == record.get("head") and row.get("verdicts") == verdicts
        rows = [*rows, row] if ours and not row.get("held") else []
    return rows


def due(record):
    """Whether the piece's last check was cut off with no verdict and the run of such checks has not held it: the door
    takes it again on its next pass even while other builds run, as no earlier verdict it holds is its present one."""
    return bool(streak(record))


def held(record):
    """Whether the piece stands held by LIMIT checks cut off in a row: its last signal row, on its head, held it, and
    the attention that hold left stands."""
    rows = record.get("door_signals")
    last = rows[-1] if isinstance(rows, list) and rows and isinstance(rows[-1], dict) else {}
    return bool(last.get("held") and last.get("head") == record.get("head") and record.get("attention"))


def taken_again(repo, pieces, what, code, joined, output):
    """None unless a signal cut the check off; else each piece's row is kept, and the door's answer: 2, each taken
    again on the door's next pass, or 1 once any piece's LIMIT-th check in a row was cut off, which holds that piece."""
    found = cut_off(code, output)
    if not found: return None
    import ceo_door  # its caller: attention() and later() are the door's own words
    answer = 2
    for slug, result in pieces:
        row, kept = {"what": what, "exit": code, "joined": joined, "time": now(), "cause": found[0], "evidence": found[1]}, []
        def add(record):
            row.update(head=record.get("head"), verdicts=len(record.get("door_failures") or ()))
            kept[:] = [*streak(record), row]
            if len(kept) >= LIMIT: row["held"] = True
            return {**record, "door_signals": [*(record.get("door_signals") if isinstance(record.get("door_signals"), list) else ()), row]}
        edit_record(repo / ".ceo" / "runs" / slug / "result.json", add)
        record, why = {**result, **read_json(repo / ".ceo" / "runs" / slug / "result.json")}, door_failure(row)
        if row.get("held"):
            answer = 1
            ceo_door.attention(repo, slug, record, f"{why}; {len(kept)} checks in a row were cut off, none gave a verdict: "
                               + "; ".join(f"{one['time']} {one['what']} exited {one['exit']}" for one in kept), stop=row)
            continue
        event(repo, "cut-off", slug, f"{record.get('title') or record['order']}: its merge check was cut off "
                                     f"({len(kept)} of {LIMIT} in a row), and it is checked again unasked: {why}.")
        ceo_door.later(record, f"{why}: no verdict, {len(kept)} of {LIMIT} cut off in a row")
    return answer


# A red main parks the piece: a done-when red only because main's tip fails the same tests itself counts no door failure,
# files one repair per failing command (its bug, whose orders start first), and the door takes the piece again, once, when
# main's tip passes every module of that command or its bug is closed; it never retries into a red main. Each move of main
# is probed once, records too (a test may read them), but the kernel's own commit filing the repair.
HEADERS = r"(?m)^(FAIL|ERROR): (\w+) \((test_\w+)\.([\w.]+)\)(.*)$"  # a unittest failure: test, module, its class path
COMMAND = "python3 -B -m unittest "  # how each failing module runs alone, as gate.sh runs it


def fails_alone(source, repo, base, modules, failed, evidence, timeout, lock, every=True):
    """Whether each module (any one, not every), run alone in a fresh copy of base made from source, exits 1 with a
    failure, the same headers as failed names for it when failed is given; None when no copy or environment could be made.
    Its proof is appended to the file evidence."""
    with tempfile.TemporaryDirectory(prefix="ceo-red-main-") as folder, open(evidence, "ab", buffering=0) as proof:
        baseline = Path(folder).resolve() / "main"
        if trouble := clone(source, base, baseline, lock):
            return mark(proof, f"door: cannot check main {base}: {trouble}")
        try:
            env = node_env(repo, baseline, {k: v for k, v in os.environ.items() if k not in ("CEO_GATE_RECORD", "CEO_ORDER_BASE")})
        except Refused as why:
            return mark(proof, f"door: cannot check main {base}: {why}")
        for name in modules:  # each alone, as gate.sh does; no module would run discovery
            mark(proof, f"door: {COMMAND}{name} on main {base}")
            offset = proof.tell()
            code = run_bounded(["python3", "-B", "-m", "unittest", name], baseline, proof, timeout, [], env=env)
            text = evidence.read_bytes()[offset:].decode("utf-8", "replace")
            red = code == 1 and "UNEXPECTED SUCCESS:" not in text and re.search(r"(?m)^FAILED \(.+\)$", text) and (
                failed is None or sorted(re.findall(HEADERS, text)) == sorted(one for one in failed if one[2] == name))
            if bool(red) != every:
                return not every
    return every


def filed(repo, base):
    """main's tip, when the repair just filed on base moved it by that commit alone: the probe on base holds there too."""
    tip = rev(repo, "refs/remotes/origin/main")
    return {"filed": tip} if tip and tip != base and rev(repo, f"{tip}^") == base else {}


def repair(repo, slug, result, command, base, joined, check=None):
    """The number of the bug that repairs command on main: filed as the gate's are (source `merge check`), keyed by the
    command, so a second piece red on it joins that bug and files none; None when it cannot be saved now."""
    stamp = hashlib.sha256(f"merge check: {command} fails on main".encode()).hexdigest()[:16]
    try:
        said = bug(repo, f"`{command}` fails on main {base} as on the joined commit {joined} of {result['order']}, its "
                         f"tests unchanged by it. Its proof: .ceo/runs/{slug}/door-main.log.", "merge check", (), stamp,
                   check=check)
    except Refused as why:
        print(f"ceo: the repair of `{command}` on main is not saved: {why}", flush=True)
        return None
    found = re.search(r"\bbug (\d+)\b", str(said or ""))
    return int(found[1]) if found else None


def park(repo, slug, result, copy, base, joined, log, output, timeout, lock, check=None):
    """Why the piece is parked, its done-when red (output says how) only where main's tip fails the same unchanged tests alone, recorded
    as red_main on its result with no door failure; "" when the red is the piece's own (or its red_main is spent)."""
    if isinstance(result.get("red_main"), dict) and result["red_main"].get("spent"):
        return ""  # taken once after main passed: a red now counts as any
    failed = re.findall(HEADERS, output)
    modules = sorted({one[2] for one in failed})
    if not modules or "UNEXPECTED SUCCESS:" in output or git(
            "diff", "--quiet", base, joined, "--", *(f"{name}.py" for name in modules), cwd=copy).returncode:
        return ""
    command, evidence = COMMAND + " ".join(modules), Path(log.name).with_name("door-main.log")
    mark(log, f"door: check `{command}` alone on main {base} (see {evidence.name})")
    if not fails_alone(copy, repo, base, modules, failed, evidence, timeout, lock):
        return ""
    number = repair(repo, slug, result, command, base, joined, check)
    result["red_main"] = {"command": command, "base": base, "joined": joined, "bug": number, "time": now(), **filed(repo, base)}
    note(repo, slug, red_main=result["red_main"])
    mark(log, f"door: main {base} is red itself on `{command}`: no door failure is counted against the piece")
    return f"main {base} is red itself on `{command}`: the piece waits until main passes it" + f" or bug {number} is closed" * bool(number)


def parked(repo, result):
    """For door_runs(): whether the piece waits on its red main: it has an unspent red_main and main's tip, as last
    fetched, is the one it was probed on or that tip with only its repair filed (no probe here). Any other move, of
    records too, lets recheck() probe it once: a test may read a record."""
    red = result.get("red_main")
    if not isinstance(red, dict) or red.get("spent"):
        return False
    tip = rev(repo, "refs/remotes/origin/main")
    return not tip or tip in (red.get("base"), red.get("filed"))


def any_parked(repo):
    """Whether a piece waits on its red main as main was last fetched: the door fetches main before it passes it by."""
    return any(parked(repo, read_json(path)) for path in (repo / ".ceo" / "runs").glob("*/result.json"))


def recheck(repo, slug, result, lock, timeout):
    """In merge(), before a parked piece is joined: its command's modules alone on main's fresh tip. Any one still red,
    its base moves there (its repair filed again if none was saved) and why it waits is returned; every one green, or
    its bug closed, red_main is spent and "" lets the door take it once."""
    red = result.get("red_main")
    if not isinstance(red, dict) or red.get("spent"):
        return ""
    tip, modules = rev(repo, "refs/remotes/origin/main"), red.get("command", "")[len(COMMAND):].split()
    closed = red.get("bug") and ceo_bugs.CLOSED_LINE.search(blob(repo, tip, f"bugs/{red['bug']}.md"))  # on main's tip
    still = False
    if tip and modules and not closed:
        evidence = repo / ".ceo" / "runs" / slug / "door-main.log"
        still = fails_alone(repo, repo, tip, modules, None, evidence, timeout, lock, every=False)
    if still is None:
        return f"main {tip} could not be checked for `{red['command']}`: the piece waits for the next pass to check again"
    if still:
        number = red.get("bug") or repair(repo, slug, result, red["command"], tip, red.get("joined"))
        result["red_main"] = {**{k: v for k, v in red.items() if k != "filed"}, "base": tip, "bug": number, "probed": now(),
                              **(filed(repo, tip) if number and not red.get("bug") else {})}
        note(repo, slug, red_main=result["red_main"])
        return f"main {tip} still fails `{red['command']}`: the piece waits"
    result["red_main"] = {**red, "spent": now()}
    note(repo, slug, red_main=result["red_main"])
    return ""


def repairs(repo):
    """The slugs of the filed reproduce and fix orders of each bug an unspent red_main names, not cut."""
    bugs = {int(red["bug"]) for path in (repo / ".ceo" / "runs").glob("*/result.json")
            for red in [read_json(path).get("red_main")] if isinstance(red, dict) and not red.get("spent")
            and isinstance(red.get("bug"), int) and not isinstance(red.get("bug"), bool)}
    return sorted(path.stem for path in (repo / "orders").glob("*-bug-*-*.md") if (found := BUG_ORDER.fullmatch(path.stem))
                  and int(found[1]) in bugs and not path.with_suffix(".cut").exists())


def ahead(repo, slug):
    """Why a run of slug waits: a red main's repair order is filed and not started yet, and slug is none; else ""."""
    mine, ceo = repairs(repo), repo / ".ceo"  # one held by its own refusal, or a wait, holds no other start
    waiting = [one for one in mine if not run_recorded(repo, one) and not (ceo / "waiting" / f"{one}.json").exists()
               and (not (why := str(read_json(ceo / "ready" / f"{one}.json").get("reason") or "")) or FLOOR.match(why))]
    return f"main is red, and its repair {waiting[0]} starts first" if waiting and slug not in mine else ""


def join_moves(repo, cache=None):
    """Each conflict the door met in a run of an active filed family, filed once on main as its join round."""
    source = rev(repo, "refs/remotes/origin/main") or rev(repo, "refs/heads/main")
    for path in sorted((repo / ".ceo" / "runs").glob("*/result.json")):
        slug, found = path.parent.name, read_json(path)
        orders, families = order_reading(repo, source, cache) if found.get("conflicts") else ({}, {})
        if families.get(found.get("order")) and order_active(repo, slug, source, cache=cache):
            with contextlib.suppress(Refused):  # the next pass tries again; a stall, after stall_minutes
                record_on_main(repo, f"the join of {slug}", joining(repo, found, orders[found["order"]]))


def joining(repo, found, row):
    """A change for record_on_main(): the join keeping its explicit ROUND, or ROUND 1 for an unnumbered order."""
    def change(base):
        order, number = found["order"], Path(found["order"]).name.split("-", 1)[0]
        new = f"orders/{number}-join-{found['head'][:7]}.md"  # one join of each head that met a conflict
        if blob(repo, base, new): return None  # filed before
        title, block, worker = parse_order(row["text"])
        fills = {"title": title, "number": number, "round": str(row.get("round", 1)), "order": order, "head": found["head"],
                 "files": ", ".join(found["conflicts"]), "worker": f"\n## Worker\n{worker}\n" if worker else "", "block": scope_block(block).rstrip("\n")}
        made = routine_text(repo, base, "routines/join.md", fills)
        return {new: made}, f"{order}: its join round {new}", parse_order(made) and new
    return change
