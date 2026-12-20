"""Why the merge door refused a piece: a failed done-when, a failed test or a gate rule, and its evidence, read from
the check's own output, or a check a signal cut off before any verdict. Text in, records out; ceo_door.py runs the
checks and keeps what this returns."""
import re, shlex, signal
from ceo_scope import scope_block

CAUSES = ("done-when", "gate-test", "gate-rule", "signal")
SIGNALS = ("SIGHUP", "SIGINT", "SIGKILL", "SIGTERM")  # what ends a check from outside: a stop, never a verdict (ceo_recheck)
TAIL = 20  # the non-empty output lines a refusal naming no test or rule keeps
HEADER = re.compile(r"^(?:FAIL|ERROR|UNEXPECTED SUCCESS): (\S+) \(([\w.]+)\)")  # unittest's line naming a test that fails a run
SUMMARY = re.compile(r"^gate: (\d+) test files ran, at most \d+ at once; these failed:((?: \w+)+)\s*$")
RAN, END = re.compile(r"^Ran \d+ tests? in \S+$"), re.compile(r"^(?:OK|FAILED|NO TESTS RAN)(?: \(.*\))?$")  # a file's run ends
OWN = re.compile(r"^gate: (?!\d+ test files ran|\S+ failed beside the others|this tree passed in full)"
                 r"(?!.* could not be written: (?:nothing is recorded|its times are not kept))")  # a gate rule, not its report
EXPANSION = re.compile(r"^.*(?:bash|environment): line (\d+): (\w+)(?:\[[^\]]*\])?: (.+)$")  # bash -c's own fatal expansion error, after any text it ends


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


def tracing(traced):
    """The ERR trap door_check puts on a line of its own before a done-when block: for each failing command, its
    pipeline's stage statuses (read first, before a command resets them), its shell's PID and the last background
    job's, its subshell depth, line, shell options and text, NUL-ended, appended to the file traced."""
    record = ("{ builtin printf '%s,' \"${PIPESTATUS[@]}\"; builtin printf '/%s/%s %s %s %s %s\\0' \"$BASHPID\" \"${!-}\" "
              "\"$BASH_SUBSHELL\" \"$LINENO\" \"$-\" \"$BASH_COMMAND\"; } >> " + shlex.quote(str(traced)))
    return f"trap {shlex.quote(record)} ERR; set -E\n"


RECORD = re.compile(r"(?:([0-9,]+)/([0-9]+)/([0-9]*) )?([0-9]+) ([0-9]+) (\S*) (.*)", re.S)  # an older one: no statuses, no PIDs


def operators(steps):
    """The block's shell operators outside quotes and comments, each (operator, line, offset): `|` (`|&` too), `||`,
    `&&`, `;` (`;;` too), `&`, `(`, `)`, and a newline that ends a command (none after an operator or a blank line)."""
    text, found, at, line, word = "\n".join(steps), [], 0, 1, False
    while at < len(text):
        c = text[at]
        if c == "\\":  # an escaped newline continues the line
            line, word, at = line + (text[at + 1:at + 2] == "\n"), word or text[at + 1:at + 2] != "\n", at + 2
        elif c in "'\"":
            end = at + 1
            while end < len(text) and text[end] != c: end += 1 + (c == '"' and text[end] == "\\")
            line, word, at = line + text.count("\n", at, end), True, end + 1
        elif c == "#" and not word and (at == 0 or text[at - 1] in " \t\n;|&()"):
            at = len(text) if (end := text.find("\n", at)) < 0 else end
        elif c == "\n":
            found += [("\n", line, at)] * word
            line, word, at = line + 1, False, at + 1
        elif (op := next((one for one in ("||", "&&", "|&", ";;", *"|;&()") if text.startswith(one, at)), None)):
            found.append(({"|&": "|", ";;": ";"}.get(op, op), line, at))
            word, at = op == ")", at + len(op)
        else:
            word, at = word or not c.isspace(), at + 1
    return found


def stage(steps, line, command, back):
    """The line of the pipeline stage back stages before its last, command on line: the line of the pipe that ends
    that stage, or the first of the escaped newlines it continues; line itself when the block cannot say."""
    if not 1 <= line <= len(steps) or (col := steps[line - 1].rfind(command)) < 0: return line
    at, depth = sum(len(one) + 1 for one in steps[:line - 1]) + col, 0
    for op, where, offset in reversed(operators(steps)):
        if offset >= at: continue
        if op == ")": depth += 1
        elif op == "(" and depth: depth -= 1
        elif depth: continue
        elif op != "|": return line  # the pipeline's start, before back stages were passed
        elif (back := back - 1) == 0:
            while where > 1 and steps[where - 2].endswith("\\"): where -= 1
            return where
    return line


def failed_at(steps, traced, said):
    """The block line (1-based) of the command that failed, or None: the trap's last record, or the command inside it
    that failed first in a subshell, a command substitution or a pipeline it ran (the deeper record just before it,
    part of its text, or one that died of -e when that command runs a shell of its own); in a pipeline, its last stage
    whose status failed it. A background job's records are none of it: a later $! names its PID. A fatal expansion
    error bash names on a line of the block instead, when that ended the block or the command it failed in. Each line
    one past the block's own: the trap's line comes first."""
    found = [m for m in map(RECORD.fullmatch, traced.split("\0")) if m]
    background = {m[3] for m in found if m[3]}
    records = [(m[1] and [int(s) for s in m[1].split(",") if s], int(m[4]), int(m[5]) - 1, "e" in m[6], m[7])
               for m in found if not m[2] or m[2] not in background]
    line = None
    if records:
        statuses, depth, line, _, command = records[-1]
        for status, deeper, at, fatal, text in reversed(records[:-1]):
            spawns = not statuses or len(statuses) > 1 or re.search(r"[(`]", command)  # a stage, ( ), $( ) or ` `
            if deeper <= depth or not (text in command or fatal and spawns): break
            statuses, depth, line, command = status, deeper, at, text
        if 1 <= line <= len(steps) and command not in steps[line - 1] and "\n" not in command:  # bash's line of a command
            line = next((at for at in range(line - 1, 0, -1) if command in steps[at - 1]), line)  # in $( ) is its closing one
        if statuses and (last := max((i for i, s in enumerate(statuses) if s), default=len(statuses) - 1)) < len(statuses) - 1:
            line = stage(steps, line, command, len(statuses) - 1 - last)
    for found in reversed([m for m in map(EXPANSION.match, said) if m]):
        at, name, why = int(found[1]) - 1, found[2], found[3]
        step = steps[at - 1] if 1 <= at <= len(steps) else ""
        named = re.search(rf"(?<!\w){name}(?!\w)" if why == "unbound variable" else rf"\${{{name}(?:\[[^\]]*\])?:?\?", step)
        if named and (not records or step.strip() in records[-1][4] or not records[-1][3] and records[-1][2] <= at): return at
        if named: break  # the last one bash named, ended by a later failure
    return line


def refusal(what, output, block=None, traced=""):
    """(cause, evidence) of a check that exited non-zero: what ran ("./gate.sh" or a done-when block) and its own
    output; for a done-when block, that block as the order wrote it and what tracing() wrote while it ran scoped."""
    said = lines(output)
    if what == "./gate.sh":
        if tests := tests_of(said): return "gate-test", {"tests": tests}
        if rules := [line for line in said if OWN.match(line)]: return "gate-rule", {"rule": "\n".join(rules)}
        return "gate-test", {"tests": [], "output": said[-TAIL:]}  # a gate naming neither: its tail says what
    evidence = {"output": said[-TAIL:]}
    ran, steps = scope_block(block or "").split("\n"), (block or "").split("\n")  # carried findings it ran scoped, each
    line = failed_at(ran, traced, said)  # on its line unless quoted across lines: then the lines it ran
    if line is not None and 1 <= line <= len(ran):
        evidence = {"line": line, "step": (steps if len(steps) == len(ran) else ran)[line - 1].strip(), **evidence}
    return "done-when", evidence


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
