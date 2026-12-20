"""A project's headless staff. `ceo.py staff [--json]` and `ceo.py staff run <name> [<words>...]`: the members each
`[staff.<name>]` of ceo.toml declares, listed with what each did last, and one run at a time on a word or, when it is
due, from the tick (`tend`), each run one row of book.jsonl on main; a courier member (`order = true`) files an order
from its brief instead, for the tick to build and the door to merge. The visible agent is `ceo_visible.py`."""
import contextlib, json, os, re, shlex, shutil, signal, stat, subprocess, sys, time, unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from ceo_base import (KERNEL, Refused, Stopped, blob, claim, git, held, now, on_sigterm, parse_settings, read_json, rev,
                      run_bounded, settings, sign, slugify, write_whole)

# The headless staff: each member a table `[staff.<name>]` of ceo.toml, run by hand one at a time.
FIELDS = ("trade", "command", "every", "brief", "order")
MEMBER = re.compile(r"[a-z][a-z0-9-]{0,39}")
EVERY = re.compile(r"[1-9][0-9]{0,3}[mhd]|([01][0-9]|2[0-3]):[0-5][0-9]")
ARTIFACT = re.compile(r"artifact: (\S.*)")
ROW = ("staff", "line", "start", "end", "exit", "result", "artifact", "at", "main")
SHOWN = ROW[1:7]  # what the list shows of a member's last run
LINE_CAP = RESULT_CAP = 300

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

def refusal(name, fields, worker=True):
    """Why a member cannot run, one line naming the first row of the order's table that holds, or None; without worker,
    a courier's command is not checked as its order's Worker, which its filing checks, refusing with exit 1."""
    if not MEMBER.fullmatch(name):
        return f"its name {name!r} is not 1 to 40 lowercase letters, digits and hyphens, a letter first"
    if odd := sorted(field for field in fields if field not in FIELDS):
        return (f"it names the field {odd[0]!r}, and a member has only {', '.join(FIELDS)}" if odd[0] else
                f"staff.{name} is a key, where a member is a table [staff.{name}]")
    trade, command, every, brief, order = (fields.get(field) for field in FIELDS)
    if not (isinstance(trade, str) and 1 <= len(trade) <= 120 and trade.splitlines() == [trade] and trade.strip()):
        return "its trade is not one line of 1 to 120 characters"
    try:
        if not (isinstance(command, str) and shlex.split(command)):
            return "it has no command"
    except ValueError as err:
        return f"its command cannot be split into words: {err}"
    if "every" in fields and not (isinstance(every, str) and EVERY.fullmatch(every)):
        return "its every is neither an interval like 30m, 2h or 1d nor a daily time like 09:30"
    if "brief" in fields and not (isinstance(brief, str) and brief and not brief.startswith("/")
                                  and ".." not in brief.split("/")):
        return "its brief is not a path inside the project"
    if "order" in fields and type(order) is not bool:
        return "its order is neither true nor false"
    if order is True and "brief" not in fields:
        return "it files orders and has no brief to file them from"
    if worker and order is True and (why := misfiled(SAMPLE.format(command), command)):
        return f"it files orders, and {why}"
    return None

SAMPLE = "# A change\n\n## Goal\nA change.\n\n## Worker\n{}\n\n## Done when\n```bash\ntrue\n```\n\n## Not asked\nMore.\n"

def misfiled(text, command):
    """Why the order text is no order the kernel reads with command, character for character, its one Worker entry, in
    one line; else None. An entry that names a builder under [workers], or the command rewritten, may run another
    program on the host that builds it, so neither is the courier's command."""
    from ceo_orders import parse_order
    try:
        worker = parse_order(text)[2]
    except (Refused, ValueError) as err:
        return f"its order would not parse: {' '.join(str(err).split())}"
    return None if worker == command else f"its order's Worker would read {worker!r}, not its command {command!r}"

def builders(repo, base):
    """(where, settings) of each ceo.toml a build of an order filed on base reads its builders from: this checkout's,
    which the tick reads now, and base's when main holds one, which this checkout reads once it takes main."""
    tracked = git("cat-file", "-e", f"{base}:ceo.toml", cwd=repo).returncode == 0
    return ((" in this checkout's ceo.toml", settings(repo)),
            *(((" in main's ceo.toml", parse_settings(blob(repo, base, "ceo.toml"))),) if tracked else ()))

def runnable(repo):
    """The members that can run, by name and trade, as the status file lists them for the app's chooser."""
    return [{"name": n, "trade": f["trade"]} for n, f in sorted(members(settings(repo)).items()) if refusal(n, f) is None]

def main_ref(repo):
    """Main as the kernel's readers take it: origin's, as last fetched, else this folder's."""
    return rev(repo, "refs/remotes/origin/main") or "main"

def runs(repo, ref):
    """The staff's run rows of book.jsonl in ref, in order, each with its nine keys alone."""
    rows = []
    for line in blob(repo, ref, "book.jsonl").split("\n"):
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict) and all(key in row for key in ROW) and isinstance(row["staff"], str):
            rows.append({key: row[key] for key in ROW})
    return rows

def roster(repo):
    """`ceo.py staff --json`'s list: each member by name, with its trade, every, last run on main, refusal, next time
    and the fact its record holds."""
    rows, listed, at = runs(repo, main_ref(repo)), [], time.time()
    for name, fields in sorted(members(settings(repo)).items()):
        last = next((row for row in reversed(rows) if row["staff"] == name), None)
        record, refused = read_json(repo / ".ceo" / "staff" / f"{name}.json"), refusal(name, fields)
        due = due_of(repo, name, fields, refused, record, at)
        listed.append({"name": name, **{field: fields[field] if isinstance(fields.get(field), str) else None
                                        for field in ("trade", "every")},
                       "last": last and {key: last[key] for key in SHOWN}, "refused": refused,
                       "next": due and iso(due[0]), "fact": record["fact"] if isinstance(record.get("fact"), str) else None})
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

def said_safe(text):
    """text with each lone surrogate written as its escape, so it can be printed or written as UTF-8."""
    return text.encode("utf-8", "backslashreplace").decode("utf-8")

def artifact_at(path, repo):
    """path when it names a regular file inside the project once resolved, else None: a link that loops, a name too
    long or holding a NUL, or any other path that fails to resolve, is no artifact and never stops the run's record.
    The system resolves it (a `..` after a missing folder or a file fails there, though realpath alone would fold it
    away), and the strict realpath of what resolved must lie inside the project."""
    try:
        if not path or path.startswith("/"):
            return None
        top = os.path.realpath(repo, strict=True)
        named = os.path.join(top, path)
        if not stat.S_ISREG(os.stat(named).st_mode):
            return None
        return path if Path(os.path.realpath(named, strict=True)).is_relative_to(top) else None
    except (OSError, ValueError, RuntimeError):
        return None

def result_of(raw, repo):
    """(result, artifact) of a run's log: its last plain line, made one clean line, and its last artifact line's path
    when that names a regular file inside the project, else None."""
    from ceo_draft import stream_result
    end = stream_result(raw)
    text = end["result"] if isinstance(end.get("result"), str) else raw.decode("utf-8", "replace")
    lines = [line.strip() for line in text.splitlines()]
    plain = [line for line in lines if line and not ARTIFACT.fullmatch(line)]
    result = "".join(" " if unicodedata.category(c) == "Cc" else c for c in (plain or [""])[-1]).strip()[:RESULT_CAP]
    named = [found[1] for line in lines if (found := ARTIFACT.fullmatch(line))]
    return result, artifact_at(named[-1] if named else None, repo)

def told_text(name, fields, brief, last, line):
    """What a member is told after the owner's file: the rule, its brief, its last run and the line."""
    import book
    asks = ", ".join(f"`ceo.py need {kind} <words>`" for kind in book.NEEDS)
    rule = (f"You are {name}, a headless member of this project's staff; your trade: {fields['trade']}. You work alone in "
            f"this project's folder and nobody reads a question in your answer: a question for the owner goes only "
            f"through one of {asks}, and only for what he alone can do. End your answer with one line saying what you "
            "did: that line is your result. For each file you made in the project, print a line "
            "`artifact: <its path, relative to the project folder>`.")
    return "".join((f"# You are {name}, of this project's staff\n\n{rule}\n\n",
                    f"# Your brief, {fields['brief']} on main\n\n{brief}\n\n" if "brief" in fields else "",
                    f"# Your last run, as main holds it\n\n{dumps(last) if last else 'none'}\n\n",
                    f"# The line\n\n{line or '(none: work at your trade)'}\n")).encode("utf-8", "surrogateescape")

def append(repo, row, message, keep=(), caught=(Exception,)):
    """Append row, with its time and the base it is written on, to book.jsonl on main while keep, a caller's locks, is
    held; whether it is saved: a failure (one of caught) is said once on stderr."""
    from book import book_text
    from ceo_records import record_on_main
    def change(base):
        whole, old = dumps({**row, "at": now(), "main": base}), book_text(repo, base)
        return {"book.jsonl": old + "\n" * (old[-1:] not in ("", "\n")) + whole + "\n"}, message, whole
    try:
        record_on_main(repo, f"the row of {row['staff']}", change, keep=keep)
        return True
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

def file_order(repo, name, fields, path, line, lock):
    """(exit, result, artifact) of a courier's run: one order filed on main from its brief, numbered past every order,
    draft and plan there, the member's command its worker, for the tick to build and the door to merge."""
    import ceo_decisions
    from ceo_findings import routine_text
    from ceo_records import record_on_main
    from ceo_train import next_number
    def change(base):
        number, slug = f"{next_number(ceo_decisions.snapshot(repo, base)):03d}", slugify(line)[:40].rstrip("-")
        order = f"orders/{number}-{name}{'-' * bool(slug)}{slug}.md"
        try:
            text = routine_text(repo, base, path, {"title": line, "line": line, "number": number,
                                                    "worker": fields["command"]})
        except OSError as err:
            raise Refused(f"the brief {path} cannot be read: {err}") from None
        if why := misfiled(text, fields["command"]) or next((
                f"its order's Worker would read {fields['command']!r}, a builder under [workers]{where}"
                for where, conf in builders(repo, base) if f"workers.{fields['command']}" in conf), None):
            raise Refused(f"the brief {path} files no order of {name}: {why}")
        return {order: text}, f"Courier {number}: {line}", order
    try:
        filed = record_on_main(repo, f"the order of {name}", change, keep=(lock,))
    except Refused as why:
        return 1, " ".join(str(why).split())[:RESULT_CAP], None
    return 0, f"filed {filed}", filed

def work(repo, told, name, fields, stdin, timeout, keep):
    """(exit, result, artifact) of a member's command, run once on stdin and its log kept; exit None past its clock."""
    from ceo_workspace import clean
    folder = repo / ".ceo" / "staff"
    cmd, env = clean(repo, fields["command"])
    old = signal.signal(signal.SIGTERM, on_sigterm)
    try:
        with open(folder / f"{name}.log", "w+b", buffering=0) as log:
            try:
                code = run_bounded(cmd, repo, log, timeout, [], stdin=told + stdin, env=env, keep=keep)
                stopped = ""
            except (Stopped, KeyboardInterrupt) as why:
                code, stopped = None, str(why) or "SIGINT"
            except OSError as err:
                raise Refused(f"the member {name} could not start: {err}") from None
            log.seek(0)
            raw = log.read()
    finally:
        signal.signal(signal.SIGTERM, old)
    result, artifact = result_of(raw, repo)
    if stopped or code is None:
        result = f"stopped by {stopped}" if stopped else f"ran past its {timeout} s"
    return code, result, artifact

def run(repo, told, name, words, timeout):
    """`ceo.py staff run <name> [<words>...]`: refuse, or run the member once (a courier files its order) and record it;
    the exit."""
    from ceo_workspace import admit, draw
    declared, line = members(settings(repo)), " ".join(words)
    if name not in declared:
        raise Refused(f"{name!r} is no member of this project's staff: `ceo.py staff` lists them")
    fields, folder = declared[name], repo / ".ceo" / "staff"
    if why := refusal(name, fields, worker=False):
        raise Refused(f"the member {name} is refused: {why}")
    if line.splitlines() not in ([], [line]) or len(line) > LINE_CAP:
        raise Refused(f"the line must be one line of at most {LINE_CAP} characters")
    if courier := fields.get("order") is True:
        line = line.strip()  # its order's title, which the order's reading strips
    if courier and not line:
        raise Refused(f"{name} files an order: give it the line of the change, ceo.py staff run {name} <words>")
    if (lock := claim(folder / "run.lock")) is None:
        raise Refused("another member is at work: one member of the staff runs at a time")
    share = None
    try:
        if not courier:
            admit(repo, fields["command"])
            if (share := draw(repo, "staff", name)) is None:
                raise Refused(f"another process already holds {name}'s share of the machine")
        ref = main_ref(repo)
        path, brief = brief_of(repo, ref, name, fields["brief"]) if "brief" in fields else ("", "")
        last = next((row for row in reversed(runs(repo, ref)) if row["staff"] == name), None)
        sign(lock)
        record = folder / f"{name}.json"
        start = now()
        write_whole(record, dumps({**read_json(record), "start": start}, indent=2) + "\n")
        if name == "scribe" and not courier:  # its own steps c to e (ceo_scribe.py): failed also on a bad answer
            import ceo_scribe
            code, result, artifact, failed = ceo_scribe.run(repo, told, fields, brief if "brief" in fields else None,
                                                            line, timeout, (lock, share))
        else:
            code, result, artifact = (file_order(repo, name, fields, path, line, lock) if courier else
                                      work(repo, told, name, fields, told_text(name, fields, brief, last, line), timeout,
                                           (lock, share)))
            failed = code != 0
        row = {"staff": name, "line": line, "start": start, "end": now(), "exit": code, "result": result,
               "artifact": artifact}
        append(repo, row, f"The book: staff {name}", (lock,), (Exception, KeyboardInterrupt))
        prior = read_json(record)
        failures = prior.get("failures") if type(prior.get("failures")) is int and prior["failures"] > 0 else 0
        failures = failures + 1 if failed else 0
        kept = {key: value for key, value in prior.items() if failed or key != "fact"}  # only a run that worked ends a spell
        write_whole(record, dumps({**kept, **{key: row[key] for key in ("start", "end", "exit", "result", "artifact")},
                                   "failures": failures}, indent=2) + "\n")
        if failures == 2:
            ended = f"exit {code}" if code is not None else "no exit"
            tell(repo, name, f"The staff member {name} failed twice in a row, its last run ending with {ended}: "
                             f"{result or '(no result)'}", (lock,))
        print(said_safe(f"ceo: {name}: {'exit ' + str(code) if code is not None else 'no exit'}: {result or '(no result)'}"))
        return 1 if failed else 0
    finally:
        for fd in (lock, share):
            if fd is not None:
                with contextlib.suppress(OSError):
                    os.close(fd)

def staff(repo, told, args):
    """`ceo.py staff`: the list, plain or as JSON, or with `run` one member run; the exit."""
    if getattr(args, "staff_command", None) == "run":
        return run(repo, told, args.name, args.words, args.timeout)
    listed = roster(repo)
    if args.json:
        print(dumps(listed))
    else:
        print(said_safe("\n".join(map(said, listed))) if listed else "ceo: this project has no staff: declare one as "
              "[staff.<name>] in ceo.toml, with its trade and command")
    return 0

# The schedule: a member with an `every` is due by its record, started from the tick one at a time, and told of once a
# spell, as a fact row of the book for the CEO, when it misses its time or fails twice in a row.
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

def cadence(fields, refused, record, at):
    """(due time, grace) in seconds since the epoch, or None: an interval counts from the record's start, else its
    `seen`, else at; a daily time is the first local one strictly after the start, else the seen, else at."""
    every = fields.get("every")
    if refused or not isinstance(every, str):
        return None
    start, seen = seconds(record.get("start")), seconds(record.get("seen"))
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
    record, row = repo / ".ceo" / "staff" / f"{name}.json", {"staff": name, "fact": sentence}
    if "fact" not in read_json(record) and append(repo, row, f"The book: staff {name} fact", keep):
        write_whole(record, dumps({**read_json(record), "fact": sentence}, indent=2) + "\n")

def tend(repo, children):
    """Once a tick pass: date each scheduled member's first sighting, tell of each that missed its time, then start the
    due member with the oldest due time (a tie to the first name), unless a member is at work or starting."""
    declared, folder, at, seen, due = members(settings(repo)), repo / ".ceo" / "staff", time.time(), now(), []
    for name, fields in sorted(declared.items()):
        if refusal(name, fields) or "every" not in fields:
            continue
        if "start" not in (record := read_json(path := folder / f"{name}.json")) and "seen" not in record:
            folder.mkdir(parents=True, exist_ok=True)
            write_whole(path, dumps(record := {**record, "seen": seen}, indent=2) + "\n")
        if not (times := due_of(repo, name, fields, None, record, at)):
            continue
        if at > sum(times):  # past its due time and its grace
            tell(repo, name, f"The staff member {name} missed its time: due {iso(times[0])} on its schedule, every "
                             f"{fields['every']}, it has not started since.")
        if times[0] <= at:
            due.append((times[0], name))
    if (not due or held(folder / "launch") or held(folder / "run.lock") or any(
            isinstance(key, tuple) and key[:1] == ("staff",) and proc.poll() is None for key, proc in children.items())):
        return
    name = min(due)[1]
    if (launch := claim(folder / "launch")) is None:
        return
    try:
        with open(repo / ".ceo" / "tick.log", "ab") as log:
            children["staff", name] = subprocess.Popen(
                [sys.executable, str(KERNEL), "staff", "run", name, f"on its schedule, every {declared[name]['every']}"],
                cwd=repo, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, pass_fds=(launch,))
    finally:
        os.close(launch)
