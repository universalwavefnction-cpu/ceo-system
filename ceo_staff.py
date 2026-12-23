"""A project's headless staff. `ceo.py staff [--json]`, `assign`, `dismiss`, and `run <name> [<words>...]`: the members
each `[staff.<name>]` of ceo.toml declares and each `.ceo/assigned/<name>.json` record assigns, listed with what each
did last, several at work at once and each one run at a time, on a word or, when it is due, from the tick (`tend`), each
run one row of book.jsonl on main. Letting one go, and bringing it back: `ceo_assign.py`."""
import contextlib, fcntl, json, os, re, shlex, signal, stat, subprocess, sys, time, unicodedata
import book, ceo_press
from datetime import datetime, timedelta
from pathlib import Path
from ceo_base import (KERNEL, Refused, Stopped, blob, claim, git, last_result, now, on_sigterm,
                      read_answer, read_json, rev, run_bounded, settings, sign, write_whole)

FIELDS = ("trade", "command", "every", "brief", "act")
ASSIGNED_FIELDS = ("trade", "every", "brief", "model", "since", "act")
MEMBER = re.compile(r"[a-z][a-z0-9-]{0,39}")
WORKER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")
EVERY = re.compile(r"[1-9][0-9]{0,3}[mhd]|([01][0-9]|2[0-3]):[0-5][0-9]")
HOURLY = re.compile(rf"(?:on its schedule, every (?:{EVERY.pattern}))?")  # the line of a run nobody gave a line
ARTIFACT = re.compile(r"artifact: (\S.*)")
ROW = ("staff", "line", "start", "end", "exit", "result", "artifact", "at", "main")
SHOWN = ROW[1:7]  # what the list shows of a member's last run
LINE_CAP = RESULT_CAP = 300

class Assigned(dict):
    """An assigned agent's fields, as members gives them, and since, when its assignment was made (None: unknown)."""
    since = None

def members(conf):
    """{name: {field: value}} of each member conf declares: its name from a key or table header `staff.<name>[.<field>]`,
    its fields from its keys alone, a key `staff.<name>` itself under the field ""."""
    found = {}
    for key in (*conf, *conf.tables):
        if key.startswith("staff."):
            name, _, field = key[len("staff."):].partition(".")
            fields = found.setdefault(name, {})
            if key in conf and key not in conf.tables:
                fields[field] = conf[key]
    return found

def refusal(name, fields):
    """Why a member cannot run, one line naming the first row of the order's table that holds, or None."""
    if not MEMBER.fullmatch(name):
        return f"its name {name!r} is not 1 to 40 lowercase letters a to z, digits and hyphens, a letter first"
    if odd := sorted(field for field in fields if field not in FIELDS):
        return (f"it names the field {odd[0]!r}, and a member has only {', '.join(FIELDS)}" if odd[0] else
                f"staff.{name} is a key, where a member is a table [staff.{name}]")
    trade, command, every, brief, act = (fields.get(field) for field in FIELDS)
    if not (isinstance(trade, str) and 1 <= len(trade) <= LINE_CAP and trade.splitlines() == [trade] and trade.strip()):
        return f"its trade, what it is for, is not one line of 1 to {LINE_CAP} characters"
    try:
        if not (isinstance(command, str) and shlex.split(command)):
            return "it has no command"
    except ValueError as err:
        return f"its command cannot be split into words: {err}"
    if "every" in fields and not (isinstance(every, str) and EVERY.fullmatch(every)):
        return "its every is neither an interval like 30m, 2h or 1d nor a daily time like 09:30"
    if "brief" in fields and not (isinstance(brief, str) and brief and brief.splitlines() == [brief]
                                  and "\x00" not in brief and not brief.startswith("/")
                                  and ".." not in brief.split("/")):
        return "its brief is not a path inside the project"
    if "act" in fields and (name in ("scribe", "architect") or not ceo_press.words(act)):
        return "its act is no command, or it is a member that prepares no file"
    return None

def assigned_fields(data, conf):
    """Member fields built from an assigned agent's record and ceo.toml's [workers]; never honours command or order."""
    if not isinstance(data, dict):
        return {}
    fields = Assigned((k, data[k]) for k in ("trade", "every", "brief", "act") if k in data)
    fields.since = seconds(data.get("since"))
    if odd := sorted(k for k in data if k not in ASSIGNED_FIELDS):
        return {**fields, **{k: data[k] for k in odd if k not in FIELDS}}
    model = data.get("model")
    if "brief" in data and isinstance(model, str) and WORKER.fullmatch(model) and f"workers.{model}" in conf:
        fields["command"] = conf[f"workers.{model}"]
    return fields

def assigned_folder(repo):
    """.ceo/assigned when it is a folder, not a link to one, else None."""
    folder = repo / ".ceo" / "assigned"
    return folder if os.path.isdir(folder) and not os.path.islink(folder) else None

def project_members(repo):
    """{name: fields} of repo's staff: ceo.toml's [staff.<name>] tables plus .ceo/assigned/<name>.json (ceo.toml wins)."""
    conf = settings(repo)
    declared = members(conf)
    for path in sorted(folder.glob("*.json")) if (folder := assigned_folder(repo)) else ():
        with contextlib.suppress(OSError):
            if not stat.S_ISDIR(os.lstat(path).st_mode) and (name := path.stem) not in declared:
                declared[name] = assigned_fields(read_answer(path), conf)
    for fields in filter(ceo_press.trade, declared.values()): fields.setdefault("act", ceo_press.APPROVE)
    return declared

def main_ref(repo):
    """Main as the kernel's readers take it: origin's, as last fetched, else this folder's."""
    return rev(repo, "refs/remotes/origin/main") or "main"

def runs(repo, ref):
    """The staff's run rows of book.jsonl in ref, in order, each with its nine keys alone."""
    return [{key: row[key] for key in ROW} for row in book.json_rows(blob(repo, ref, "book.jsonl")) if {*ROW} <= {*row} and isinstance(row["staff"], str)]

def roster(repo):
    """`ceo.py staff --json`'s list, and the status file's `staff` (board.py): each member by name, with its trade,
    every, last run on main, refusal, next time, the fact its record holds, since when it is at work and assigned, its pieces."""
    rows, listed, at, found = runs(repo, ref := main_ref(repo)), [], time.time(), ceo_press.pieces(repo, ref)
    for name, fields in sorted(project_members(repo).items()):
        last = next((row for row in reversed(rows) if row["staff"] == name), None)
        record, refused = read_json(slot(repo, name)), refusal(name, fields)
        due = due_of(repo, name, fields, refused, record, at)
        listed.append({"name": name, **{field: fields[field] if isinstance(fields.get(field), str) else None
                                        for field in ("trade", "every")},
                       "last": last and {key: last[key] for key in SHOWN}, "refused": refused,
                       "next": due and iso(due[0]), "fact": record["fact"] if isinstance(record.get("fact"), str) else None,
                       "working": working(repo, name), "since": (since := getattr(fields, "since", None)) and iso(since), "pieces": ceo_press.shown(found, name)})
    return listed

def said(one):
    """A member's line of the plain list."""
    if one["refused"]:
        return f"{one['name']}: refused: {one['refused']}"
    when = f"every {one['every']}, next {one['next']}" if one["every"] else "runs on a word alone"
    last = one["last"]
    ran = (f"last ran {last['start']}, exit {'none (past its clock)' if last['exit'] is None else last['exit']}: "
           f"{last['result'] or '(no result)'}" if last else "has not run")
    return f"{one['name']}: {one['trade']}; {when}; {ran}"

def dumps(data, **how):
    """data as JSON in valid UTF-8: a lone surrogate a string holds (a legacy filename's byte, say) stays an escape
    such as \\udcff, so the string reads back whole."""
    return said_safe(json.dumps(data, ensure_ascii=False, **how))

def save(path, data):
    """data as the JSON file at path, all of it or none."""
    write_whole(path, dumps(data, indent=2) + "\n")

def said_safe(text):
    """text with each lone surrogate written as its escape, so it can be printed or written as UTF-8."""
    return text.encode("utf-8", "backslashreplace").decode("utf-8")

def artifact_at(path, repo):
    """path when it names a regular file inside the project once resolved, else None: a link that loops, a name too
    long or holding a NUL, or any other path that fails to resolve, is no artifact and never stops the run's record.
    The system resolves it (a `..` after a missing folder or a file fails there, though realpath alone would fold it
    away), and the realpath of what resolved must lie inside the project."""
    try:
        if not path or path.startswith("/"):
            return None
        top = os.path.realpath(repo)  # no strict: a Mac's own Python 3.9 has none, and stat refuses what is missing or loops
        named = os.path.join(top, path)
        if not stat.S_ISREG(os.stat(named).st_mode):
            return None
        return path if Path(os.path.realpath(named)).is_relative_to(top) else None
    except (OSError, ValueError, RuntimeError):
        return None

def one_line(text, cap=RESULT_CAP): return "".join(" " if unicodedata.category(c) == "Cc" else c for c in text).strip()[:cap]

def result_of(raw, repo, spoken=ARTIFACT, cap=RESULT_CAP):  # spoken: the lines not plain
    """(result, artifact) of a run's log: its last plain line, made one clean line, and its last artifact line's path
    when that names a regular file inside the project, else None."""
    end = last_result(raw)
    text = end["result"] if isinstance(end.get("result"), str) else raw.decode("utf-8", "replace")
    lines = [line.strip() for line in text.splitlines()]
    plain = [line for line in lines if line and not spoken.fullmatch(line)]
    named = [found[1] for line in lines if (found := ARTIFACT.fullmatch(line))]
    return one_line((plain or [""])[-1], cap), artifact_at(named[-1] if named else None, repo)

def told_text(name, fields, brief, before, line):
    """What a member is told after the owner's file: the rule, its brief, what it did before and the line."""
    asks = ", ".join(f"`ceo.py need {kind} <words>{book.USE * (kind == 'try')}`" for kind in book.NEEDS)
    rule = (f"You are {name}, a headless member of this project's staff; your trade: {fields['trade']}. You work alone in "
            f"this project's folder and nobody reads a question in your answer: a question for the owner goes only "
            f"through one of {asks}, and only for what he alone can do. End your answer with one line saying what you "
            "did: that line is your result. For each file you made in the project, print a line "
            "`artifact: <its path, relative to the project folder>`." + ceo_press.RULE.format(fields.get("act")) * ("act" in fields))
    return "".join((f"# You are {name}, of this project's staff\n\n{rule}\n\n",
                    f"# Your brief, {fields['brief']} on main\n\n{brief}\n\n" if "brief" in fields else "",
                    f"# What you did before, as main holds it\n\n{dumps(before)}\n\n",
                    f"# The line\n\n{line or '(none: work at your trade)'}\n")).encode("utf-8", "surrogateescape")

def append(repo, row, message, keep=(), caught=(Exception,), more=()):  # more: rows beside it
    """Append row, with its time and the base it is written on, to book.jsonl on main while keep, a caller's locks, is
    held; whether it is saved: a failure (one of caught) is said once on stderr."""
    try:
        return book.add_rows(repo, f"the row of {row['staff']}", lambda base, _: (
            [{**one, "at": now(), "main": base} for one in (row, *more)], message, True), keep)
    except caught as err:
        why = " ".join(str(err).split()).rstrip(".") or type(err).__name__
        with contextlib.suppress(OSError, UnicodeError):
            print(f"ceo: the {'fact' if 'fact' in row else 'run'} of {row['staff']} is not in the book: {why}.",
                  file=sys.stderr)
        return False

def brief_of(repo, ref, name, given):
    """(path, text) of a member's brief: its text on main, else, for a path under routines/, the kernel's own file."""
    from ceo_findings import routine_text
    path = "/".join(part for part in given.split("/") if part not in ("", "."))
    if git("cat-file", "-t", f"{ref}:{path}", cwd=repo).stdout.strip() == "blob":
        return path, blob(repo, ref, path)
    with contextlib.suppress(OSError):
        if path.startswith("routines/") and (KERNEL.parent / path).is_file():
            return path, routine_text(repo, ref, path, {})
    raise Refused(f"the brief {given} of {name} is no file on main nor among the kernel's own files")

def run_logged(cmd, repo, path, timeout, stdin, env, keep, deaf=()):
    """Run cmd once on stdin, its output kept at path: (exit, None past its clock; the log's bytes; the signal that stopped
    it, or ""; why it could not start, or None). A stop leaves the signals in deaf ignored, so the caller can settle."""
    try:
        with open(path, "w+b", buffering=0) as log:
            code = run_bounded(cmd, repo, log, timeout, [], stdin=stdin, env=env, keep=keep)
            log.seek(0)
            return code, log.read(), "", None
    except (Stopped, KeyboardInterrupt) as why:
        for sig in deaf:
            signal.signal(sig, signal.SIG_IGN)
        raw = b""
        with contextlib.suppress(OSError):
            raw = path.read_bytes()
        return None, raw, str(why) or "SIGINT", None
    except OSError as err:
        return None, b"", "", err

def slot(repo, name, ext="json"):
    return repo / ".ceo" / "staff" / f"{name}.{ext}"

def working(repo, name):
    """Since when name is at work, or None: its lock's date, while a run holds it whole; shared so readers never block each
    other and `reserved` waits them out."""
    with contextlib.suppress(OSError, ValueError), open(slot(repo, name, "lock"), "rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return iso(os.fstat(lock.fileno()).st_mtime)

@contextlib.contextmanager
def reserved(repo, name, fields):
    """(lock, share) of one run of name, held until the block ends and by each process given them. Refused while name is
    starting or at work, or the machine has no room: room is asked before `lock`, so waiting never looks at work."""
    from ceo_workspace import admit, draw
    lock, share = int(os.environ.pop("CEO_STAFF_LOCK", 0)) or None, None
    busy = Refused(f"{name} is already at work: a member has one run at a time")
    def won(take):  # a reader lets go in a moment; a run does not
        for _ in range(250):
            if (got := take()) is not None: return got
            if lock is None and working(repo, name): raise busy
            time.sleep(0.02)
        raise busy
    start = None
    try:
        if lock is None:
            if (start := claim(slot(repo, name, "start"))) is None or working(repo, name): raise busy
            admit(repo, fields["command"])
        share = won(lambda: draw(repo, "staff", name))
        lock = won(lambda: claim(slot(repo, name, "lock"))) if lock is None else lock
        sign(lock)
        if start is not None:
            fd, start = start, None
            os.close(fd)
        yield lock, share
    finally:
        for fd in (share, lock, start):
            if fd is not None: os.close(fd)

def work(repo, told, name, fields, stdin, timeout, keep, act=None, cwd=None):  # act: run in its place; cwd: another folder
    """(exit, result, artifact, its log's bytes) of a member's command, run once on stdin; exit None past its clock."""
    from ceo_workspace import clean
    cmd, env = clean(repo, None if act else fields["command"])
    old = signal.signal(signal.SIGTERM, on_sigterm)
    try:
        code, raw, stopped, failed = run_logged(act or cmd, cwd or repo, slot(repo, name, "log"), timeout,
                                                told + stdin, env, keep)
    finally:
        signal.signal(signal.SIGTERM, old)
    if failed:
        raise Refused(f"{'the act' if act else f'the member {name}'} could not start: {failed}")
    result, artifact = result_of(raw, repo, ceo_press.SPOKEN if "act" in fields else ARTIFACT)
    if code is None:
        result = f"stopped by {stopped}" if stopped else f"ran past its {timeout} s"
    return code, result, artifact, raw

def ask(repo, told, name, fields, base, brief, evidence, timeout, keep, cwd=None):
    """Run name once on its routine, optional brief, and JSON evidence (in cwd when given): (exit, answer or None, error)."""
    from ceo_findings import routine_text
    text = routine_text(repo, base, f"routines/{name}.md", {})
    if brief and brief != text: text += "\n" * (not text.endswith("\n")) + "\n" + brief
    prompt = text + "\n" * (not text.endswith("\n")) + "\n## Evidence\n\n" + dumps(evidence, indent=1)
    code, result, _, raw = work(repo, told, name, fields, prompt.encode("utf-8", "surrogateescape"), timeout, keep, cwd=cwd)
    if code != 0:
        return code, None, (result if code is None else f"its command exited {code}" + (f": {result}" if result else ""))[:RESULT_CAP]
    end = last_result(raw)
    return code, end["result"] if isinstance(end.get("result"), str) else raw.decode("utf-8", "replace"), ""

def run(repo, told, name, words, timeout, back=None):  # back: the piece sent back with them
    """`ceo.py staff run <name> [<words>...]`: refuse, or run the member once and record it; the exit."""
    declared, line = project_members(repo), " ".join(words)
    if name not in declared:
        raise Refused(f"{name!r} is no member of this project's staff: `ceo.py staff` lists them")
    fields, record = declared[name], slot(repo, name)
    if why := refusal(name, fields):
        raise Refused(f"the member {name} is refused: {why}")
    if line.splitlines() not in ([], [line]) or len(line) > LINE_CAP:
        raise Refused(f"the line must be one line of at most {LINE_CAP} characters")
    with reserved(repo, name, fields) as (lock, share):
        ref = rev(repo, main_ref(repo)) or "main"  # one commit: what the run does to main is not read
        path, brief = brief_of(repo, ref, name, fields["brief"]) if "brief" in fields else ("", "")
        mine, pieces, own = [row for row in runs(repo, ref) if row["staff"] == name], ceo_press.pieces(repo, ref), ceo_press.trade(fields)
        did = {"runs": [{key: row[key] for key in SHOWN} for row in [one for one in mine[:-1] if not HOURLY.fullmatch(str(one["line"]))] + mine[-1:]],
               "prepared": [{key: one.get(key) for key in ("staff", "file", "what", "state", "at")} for one in pieces]}
        held = [one for one in pieces if one["staff"] == name and one["state"] == "waiting"] if own else [back] if back else []
        start, act, was = now(), ceo_press.taken(repo, fields), ceo_press.before(repo, held)  # before the run, which may rewrite them
        save(record, {**read_json(record), "start": start})
        if name in ("scribe", "architect"):  # their own steps: failed also on a bad answer
            import ceo_architect, ceo_scribe
            code, result, artifact, failed = (ceo_scribe if name == "scribe" else ceo_architect).run(
                repo, told, fields, brief if "brief" in fields else None, line, timeout, (lock, share))
        else:
            code, result, artifact = work(repo, told, name, fields, told_text(name, fields, brief, did, line),
                                          timeout, (lock, share))[:3]
            failed = code != 0
        row = {"staff": name, "line": line, "start": start, "end": now(), "exit": code, "result": result,
               "artifact": artifact}
        made = ceo_press.checked(repo, row, act, back, ref, fields) if own else ceo_press.prepared(repo, row, act, back)
        code = row["exit"]  # 1 now when what it prepared may not wait
        if failed := failed or code != 0: ceo_press.put_back(repo, was)
        append(repo, row, f"The book: staff {name}", (lock,), (Exception, KeyboardInterrupt), made)
        prior = read_json(record)
        failures = prior.get("failures") if type(prior.get("failures")) is int and prior["failures"] > 0 else 0
        failures = failures + 1 if failed else 0
        kept = {key: value for key, value in prior.items() if failed or key != "fact"}  # only a run that worked ends a spell
        save(record, {**kept, **{key: row[key] for key in SHOWN[1:]}, "failures": failures})
        ended, shown = f"exit {code}" if code is not None else "no exit", row["result"] or "(no result)"
        if failures == 2:
            tell(repo, name, f"The staff member {name} failed twice in a row, its last run ending with {ended}: "
                             f"{shown}", (lock,))
        print(said_safe(f"ceo: {name}: {ended}: {shown}"))
        return 1 if failed else 0

def resolve_model(conf, model):
    """(worker word, command) from [workers] in ceo.toml, never accepting a free shell command."""
    workers = {k[8:]: v for k, v in conf.items() if k.startswith("workers.") and WORKER.fullmatch(k[8:])}
    if model is None:
        if "neon" in workers:
            model = "neon"
        elif len(workers) == 1:
            model = next(iter(workers))
        else:
            raise Refused("ceo.toml has no worker under [workers]: add one there first" if not workers else
                          f"pass --model <worker>: ceo.toml has no 'neon' worker and configures {', '.join(sorted(workers))}")
    if model not in workers:
        raise Refused(f"unknown worker {model!r}: name one under [workers] in ceo.toml, never a shell command")
    return model, workers[model]

@contextlib.contextmanager
def assignment(repo, name, there):
    """The path of name's record in .ceo/assigned, there already or not, its folder's lock held to change it."""
    if name in members(settings(repo)):
        raise Refused(f"{name!r} is declared as [staff.{name}] in ceo.toml, which stays hand-edited")
    if not MEMBER.fullmatch(name):
        raise Refused(refusal(name, {}))
    try:
        if not there:
            (repo / ".ceo" / "assigned").mkdir(parents=True, exist_ok=True)
        if not (folder := assigned_folder(repo)):
            raise Refused(f"{name!r} is not assigned: .ceo/assigned is no folder here")
        with open(folder / "assign.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if os.path.lexists(target := folder / f"{name}.json") != there:
                raise Refused(f"{name!r} is " + ("no assigned member of this project's staff" if there else "already assigned"))
            yield target
    except OSError as err:
        raise Refused(f"the assignment of {name} could not be changed: {err}") from None

def assign(repo, name, trade, every, brief, model, as_json=False, act=None):
    """`ceo.py staff assign`: validate and save one per-agent record under .ceo/assigned/, never editing ceo.toml."""
    chosen, command = resolve_model(settings(repo), model)
    timed = {key: value for key, value in (("every", every), ("act", act)) if value is not None}
    if why := refusal(name, {"trade": trade, "command": command, "brief": brief, **timed}):
        raise Refused(why)
    brief_path, _ = brief_of(repo, main_ref(repo), name, brief)
    with assignment(repo, name, there=False) as target:
        save(target, {"trade": trade, "brief": brief_path, "model": chosen, **timed, "since": now()})
    print(dumps({"name": name, "trade": trade, "every": every, "brief": brief_path, "model": chosen}) if as_json else said_safe(
        f"ceo: assigned {name} ({trade}; {'every ' + every if every else 'runs on a word alone'}; model {chosen})."))
    return 0

def staff(repo, told, args):
    """`ceo.py staff`: the list, plain or as JSON, or with `run`, `assign` or `dismiss`; the exit."""
    command = getattr(args, "staff_command", None)
    if command == "run":
        return run(repo, told, args.name, args.words, args.timeout)
    if command:
        import ceo_assign
        return ceo_assign.main(repo, command, args)
    listed = roster(repo)
    plain = "\n".join(map(said, listed)) or (
        'ceo: this project has no staff: assign one with `ceo.py staff assign <name> --trade "<what it is for>" --brief <path>`')
    print(dumps(listed) if args.json else said_safe(plain))
    return 0

UNIT = {"m": 60, "h": 3600, "d": 86400}

def seconds(text):
    """The moment an ISO 8601 time with its offset names, in seconds since the epoch, else None."""
    with contextlib.suppress(TypeError, ValueError, OverflowError):
        moment = datetime.fromisoformat(text)
        return moment.timestamp() if moment.tzinfo else None

def iso(moment):
    """moment as ISO 8601 local time with its offset, to the second, or None past the calendar."""
    with contextlib.suppress(OverflowError, ValueError, OSError):
        return datetime.fromtimestamp(int(moment)).astimezone().isoformat()

def counted(fields, record):
    """(start, seen) of a member's record in seconds since the epoch, each None when the record holds none or it is from
    before the member's current assignment: the record outlives a dismissal, and the schedule does not."""
    times, since = [seconds(record.get(key)) for key in ("start", "seen")], getattr(fields, "since", None)
    return tuple(None if one is None or since is not None and one < since else one for one in times)

def cadence(fields, refused, record, at):
    """(due time, grace) in seconds since the epoch, or None: an interval counts from the record's start, else its
    `seen`, else at; a daily time is the first local one strictly after the start, else the seen, else at (`counted`)."""
    every = fields.get("every")
    if refused or not isinstance(every, str):
        return None
    start, seen = counted(fields, record)
    if every[-1] in UNIT:
        step = int(every[:-1]) * UNIT[every[-1]]
        return (start + step if start is not None else seen if seen is not None else at), step
    since = next(moment for moment in (start, seen, at) if moment is not None)
    with contextlib.suppress(OverflowError, ValueError, OSError):
        day = datetime.fromtimestamp(since).replace(hour=int(every[:2]), minute=int(every[3:]), second=0, microsecond=0)
        times = ((day + timedelta(days=n)).timestamp() for n in range(3))  # naive: local wall-clock days
        return next(moment for moment in times if moment > since), 3600  # a daily time's grace

def due_of(repo, name, fields, refused, record, at):
    """cadence's (due time, grace), the scribe's narrowed to a merge on main it has not read (ceo_scribe.due)."""
    import ceo_scribe
    times = cadence(fields, refused, record, at)
    return ceo_scribe.due(repo, record, times) if name == ceo_scribe.NAME else times

def tell(repo, name, sentence, keep=()):
    """The fact: a row on main, then the record's `fact`; only while the record holds none, so once a spell."""
    record, row = slot(repo, name), {"staff": name, "fact": sentence}
    if "fact" not in read_json(record) and append(repo, row, f"The book: staff {name} fact", keep):
        save(record, {**read_json(record), "fact": sentence})

def tend(repo, children):
    """Once a tick pass: date each scheduled member's first sighting (an assigned one's, once an assignment), tell of each
    that missed its time, then start each due member not at work whose brief is on main, the oldest due time first (a tie
    to the first name). One the machine has no room for waits for a later pass and stops no other."""
    declared, at, seen, due = project_members(repo), time.time(), now(), []
    for name, fields in sorted(declared.items()):
        if refusal(name, fields) or "every" not in fields:
            continue
        record = read_json(path := slot(repo, name))
        if "start" not in record and "seen" not in record or (
                getattr(fields, "since", None) is not None and counted(fields, record) == (None, None)):
            path.parent.mkdir(parents=True, exist_ok=True)
            save(path, record := {**record, "seen": seen})
        if not (times := due_of(repo, name, fields, None, record, at)):
            continue
        if at > sum(times):  # past its due time and its grace
            tell(repo, name, f"The staff member {name} missed its time: due {iso(times[0])} on its schedule, every "
                             f"{fields['every']}, it has not started since.")
        if times[0] <= at and not working(repo, name):
            due.append((times[0], name))
    for _, name in sorted(due):
        try:
            if "brief" in declared[name]:
                brief_of(repo, main_ref(repo), name, declared[name]["brief"])
        except Refused as err:
            tell(repo, name, f"The staff member {name} cannot start on its schedule: {err}.")
            continue
        with open(repo / ".ceo" / "tick.log", "ab") as log:
            try:
                with reserved(repo, name, declared[name]) as (lock, share):
                    children["staff", name] = subprocess.Popen(
                        [sys.executable, str(KERNEL), "staff", "run", name,
                         f"on its schedule, every {declared[name]['every']}"],
                        cwd=repo, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                        env={**os.environ, "CEO_STAFF_LOCK": str(lock)}, pass_fds={lock, share} - {None})
            except Refused as err:
                log.write(said_safe(f"ceo: {name} is not started: {err}.\n").encode())
