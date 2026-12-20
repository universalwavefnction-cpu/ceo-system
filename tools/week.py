"""`ceo.py week --day <Sunday>`: the kernel's report of the week before that Sunday, by the host's local days,
measured against the bars of the signed intent intents/read-the-desk-instead-of-asking.md. The kernel's tick makes it
once a Sunday on its own: weekly() starts the build, a later pass records results/week-<Sunday>.md on main and writes
the bell whose message the phone line sends. The numbers come from the kernel's own records, $CEO_HOME/thumbs.jsonl
and the status files in $CEO_HOME/board/; one model pass, by routines/week.md, groups the thumbs-down notes and
proposes three changes, and code counts everything."""
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, time as clock, timedelta, timezone
from pathlib import Path

from ceo_agents import (KERNEL, NO_WORKER, Refused, call_held, claim, clean, default_worker, events, git, healthy, held, home,
                        login_of, now, read_json, record_on_main, run_bounded, toplevel, write_json, write_whole)

HOURS, CHANGE, MESSAGE, HOUR = range(9, 21), 300, 3500, 3600  # local hours a build starts in; sizes; its wait
UNMEASURED = "not measured this week: "
ASKS = ("no record keeps the owner's prompts: the thumbs gate reads each one typed in a CEO's tab and keeps none")
CARDS = ("a card is drawn from its plan by code, so a count by code proves nothing, and no hand count is recorded")
STOPPED = (("a fresh reviewer found", "a reviewer found problems"), (": at the door, ", "it failed at the merge"),
           (": at the merge, ", "it failed at the merge"), ("the door cannot merge it", "it could not be merged"),
           ("it cannot be merged", "it could not be merged"), ("its review is blocked", "its review was blocked"))
HELD = (("disk", "disk"), ("RAM", "memory"), ("memory", "memory"), ("swap", "memory"), ("quota", "quota"),
        ("login", "login"))  # a word of the reason an order waited unstarted, and what it is counted as
NOTES = "## The thumbs-down notes"
MACHINERY = re.compile(r"\b(waves?|maps?|rounds?|revisions?|stall(s|ed)?|stuck|parked|needs? attention|bells?|departments?"
                       r"|routines?|nights?|dreams?|cleaners?|sweeps?|board|rooms?|ears|doors?)\b", re.I)  # order 354's

def sunday(day):
    """The last Sunday on or before day."""
    return day - timedelta(days=(day.weekday() + 1) % 7)

def midnight(day):
    return datetime.combine(day, clock()).astimezone()  # the host's local midnight

def moment(stamp):
    """The time an ISO stamp names, one without a zone read as UTC; None when it names none."""
    with contextlib.suppress(ValueError, TypeError, OverflowError):
        when = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        return when if when.tzinfo else when.replace(tzinfo=timezone.utc)

def within(stamp, start, end):
    return (when := moment(stamp)) is not None and start <= when < end  # the first instant in, the last out

def lines_of(path):
    """The JSON objects of a file of one a line; a line that is none is skipped."""
    found = []
    for line in (path.read_bytes().splitlines() if path.exists() else []):
        with contextlib.suppress(ValueError, RecursionError):
            if isinstance(one := json.loads(line.decode("utf-8")), dict):
                found.append(one)
    return found

def parts(label, counted, total=None):
    """`- label: total: part n, ...` the largest part first, ties in the order met; `- label: 0.` with none."""
    total = sum(counted.values()) if total is None else total
    said = ", ".join(f"{part} {n}" for part, n in counted.most_common())
    return f"- {label}: {total}" + (f": {said}" if said else "") + "."

def slugs(label, found):
    return f"- {label}: {len(found)}" + (f" ({', '.join(f'`{one}`' for one in found)})" if found else "") + "."

def statuses():
    """{CEO: its status file} of $CEO_HOME/board/*.json, each the first file naming that CEO, as the phone reads them."""
    found = {}
    for path in sorted((home() / "board").glob("*.json")):
        one = read_json(path)
        if isinstance(one.get("ceo"), str) and one["ceo"] and isinstance(one.get("status"), dict):
            found.setdefault(one["ceo"], one)
    return found

def thumbs(start, end):
    """The week's thumbs, (time, CEO, up, note) in the order of their times."""
    found = [(moment(one["time"]), str(one.get("ceo") or "?"), one["thumb"] == "up", one.get("note"))
             for one in lines_of(home() / "thumbs.jsonl") if one.get("thumb") in ("up", "down")
             and within(one.get("time"), start, end)]
    return sorted(found, key=lambda one: one[0])

def measure(repo, day):
    """(the numbers as the report prints them, the thumbs-down notes as numbered lines, the headline, CEOs read)."""
    start, end = midnight(day - timedelta(days=7)), midnight(day)
    pressed, seen = thumbs(start, end), statuses()
    ups, share = sum(one[2] for one in pressed), {}
    for _, ceo, up, _ in pressed:
        tally = share.setdefault(ceo, [0, 0])
        tally[:] = tally[0] + up, tally[1] + 1
    percent = f"{int(100 * ups / len(pressed) + 0.5)} %" if pressed else ""
    thumbed = (f"{percent} ({ups} of {len(pressed)} thumbs up; "
               + ", ".join(f"{ceo} {u} of {n}" for ceo, (u, n) in sorted(share.items())) + ")" if pressed
               else UNMEASURED + "no thumb was pressed")
    table = ["| The bar | This week |", "|---|---|", f"| Thumbs-up share, the desk's score | {thumbed} |",
             f"| Status asks: roll-calls, under 3 a week | {UNMEASURED}{ASKS} |",
             f"| Each card equals a hand count | {UNMEASURED}{CARDS} |"]
    week = [one for one in events(repo)[0] if within(one.get("time"), start, end)]
    cut = list(dict.fromkeys(str(one.get("slug")) for one in week if one.get("event") == "cut"))
    stops = Counter(next((kind for words, kind in STOPPED if words in sentence), "its run or its test failed")
                    for (_, sentence) in dict.fromkeys((str(one.get("slug")), str(one.get("sentence")))
                                                       for one in week if one.get("event") in ("failed", "blocked")))
    hours = {}
    for one in week:
        if one.get("event") == "login":
            why = str(one.get("sentence")).partition("it did not answer: ")
            why = (why[2] or why[0]).partition(" · resets ")[0].strip().rstrip(".")
            hours.setdefault(why, set()).add(moment(one["time"]).astimezone().strftime("%Y-%m-%d %H"))
    bells = sorted((one for one in map(read_json, (repo / ".ceo" / "bells").glob("*.json"))
                    if one.get("kind") == "unstarted" and within(one.get("time"), start, end)),
                   key=lambda one: (moment(one["time"]), str(one.get("line"))))
    held_by = Counter(next((kind for word, kind in HELD if word in str(one.get("line")).partition(
        "is eligible and not started: ")[2]), "another reason") for one in bells)
    starts = Counter(str(one.get("slug")) for one in week if one.get("event") == "started")
    twice = [slug for slug, n in starts.items() if n > 1]
    old = midnight(day - timedelta(days=1))  # waiting since then or before: a day or more at the week's end
    asked = Counter({ceo: n for ceo, one in seen.items() if (n := sum(
        1 for row in one["status"].get("rows") or [] if isinstance(row, dict) and row.get("state") == "waiting"
        and row.get("answered") is None and (since := moment(row.get("since"))) and since <= old))})
    login = len(set().union(*hours.values()))
    waste = [slugs("Orders cut", cut), parts("Orders stopped by a failure", stops),
             parts("Hours in which a spent login stopped every start", Counter(
                 {why: len(spent) for why, spent in hours.items()}), login),
             parts("Orders that waited unstarted until they were held", held_by),
             f"- Hours below the disk or memory floor: {UNMEASURED}the tick says a floor's refusal without a time.",
             slugs("Orders built twice", twice), parts("Questions waiting a day or more for the owner at the week's end",
                                                       asked)]
    downs = [(at, ceo, note) for at, ceo, up, note in pressed if not up and isinstance(note, str) and note.strip()]
    notes = [f"{n}. {ceo}, {at.astimezone():%Y-%m-%d %H:%M}: {json.dumps(note, ensure_ascii=False)}"
             for n, (at, ceo, note) in enumerate(downs, 1)]
    headline = (f"thumbs up {percent} ({ups} of {len(pressed)}); " if pressed else "") + (
        f"{3 - bool(pressed)} bars not measured; orders cut {len(cut)}, stopped by a failure {sum(stops.values())}, "
        f"built twice {len(twice)}; hours of a spent login {login}; questions waiting a day or more "
        f"{sum(asked.values())}.")
    return "\n".join(table + [""] + waste) + "\n", notes, headline, len(seen)

def ask(repo, day, model, timeout, numbers, notes):
    """(groups [(name, [note numbers])], three changes) from one model pass, or a string: why there are none."""
    if not model:
        return NO_WORKER
    if why := call_held(repo, model):
        return f"{why}, so no model was asked"
    if not healthy(repo, model):
        return f"the login of {login_of(model)} is spent, so no model was asked"
    folder = repo / ".ceo" / "week" / day.isoformat()
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    page = (KERNEL.parent / "routines" / "week.md").read_text(encoding="utf-8")
    brief = f"{page}\n## The bars and what was wasted\n\n{numbers}\n{NOTES}\n\n" + "".join(f"{one}\n" for one in notes)
    cmd, env = clean(repo, model)
    with open(folder.with_suffix(".log"), "ab") as log:
        try:
            ran = run_bounded(cmd, folder, log, timeout, [], stdin=brief.encode("utf-8", "replace"), env=env)
        except OSError as why:
            return f"the model could not start: {why}"
    if ran != 0:
        return f"the model ran past its {timeout} s" if ran is None else f"the model failed ({ran})"
    answer = read_json(folder / "WEEK.json")
    changes = answer.get("changes")
    if not (isinstance(changes, list) and len(changes) == 3
            and all(isinstance(one, str) and one.strip() for one in changes)):
        return "the model's answer did not hold exactly three changes"
    short = lambda text: text if len(text) <= CHANGE else text[:CHANGE - 1].rstrip() + "…"
    changes = [short(" ".join(one.split())) for one in changes]  # words are checked as they will be published
    if any(MACHINERY.search(one) for one in changes):
        return "the model's changes used the machinery's words, not the owner's"
    placed, groups = set(), []
    for group in answer.get("groups") if isinstance(answer.get("groups"), list) else []:
        name = " ".join(group["name"].split()) if isinstance(group, dict) and isinstance(group.get("name"), str) else ""
        if name and not MACHINERY.search(name):  # a group named in the machinery's words leaves its notes out
            given = group.get("notes") if isinstance(group.get("notes"), list) else []
            mine = [n for n in dict.fromkeys(one for one in given if type(one) is int)
                    if 1 <= n <= len(notes) and n not in placed]  # the first group naming a note keeps it
            placed.update(mine)
            groups += [(name, mine)] if mine else []
    return groups, changes

def build(repo, day, model, timeout):
    """Write .ceo/week/<day>.md, the report, then .ceo/week/<day>.txt, its message, last."""
    numbers, notes, headline, ceos = measure(repo, day)
    answer = ask(repo, day, model, timeout, numbers, notes)
    groups, changes = ([], None) if isinstance(answer, str) else answer
    left = [n for n in range(1, len(notes) + 1) if all(n not in mine for _, mine in groups)]
    first, last = day - timedelta(days=7), day - timedelta(days=1)
    span = f"{first.day} {first:%B}" + (f" {first.year}" if first.year != last.year else "") + f" to {last.day} {last:%B}"
    path = f"results/week-{day.isoformat()}.md"
    sections = [f"### {name} ({len(mine)})\n\n" + "".join(f"{notes[n - 1]}\n" for n in mine)
                for name, mine in groups + ([("Not grouped", left)] if left else [])]
    listed = "".join(f"{n}. {one}\n" for n, one in enumerate(changes or [], 1)) or (
        f"The three changes are missing: {answer}.\n")
    report = (f"# The week of {span} {last.year}\n\nMade on {datetime.now().astimezone():%Y-%m-%d at %H:%M} by this "
              f"machine's clock, for the local days {first.isoformat()} to {last.isoformat()}, from the kernel's own "
              f"records, the thumbs pressed on the desk and the status files of {ceos} CEO{'s' * (ceos != 1)}. Nothing in it is "
              f"estimated: what no record counts is said not measured.\n\n## The bars and what was wasted\n\n{numbers}\n"
              f"{NOTES}\n\n" + ("\n".join(sections) if notes else "No thumbs-down note this week.\n")
              + f"\n## Three changes\n\n{listed}")
    folder = repo / ".ceo" / "week"
    folder.mkdir(parents=True, exist_ok=True)
    write_whole(folder / f"{day.isoformat()}.md", report)
    write_whole(folder / f"{day.isoformat()}.txt", (f"The week of {span}: {headline}\n{listed}"
                                                    f"The whole report: {path}")[:MESSAGE])

def weekly(repo, main, children, model, at=None, own=KERNEL.parent):
    """In a tick pass of the kernel's own folder: record a built report on main and ring its bell, else start the
    build of the report owed, D being the last Sunday by the local clock. Owed while main, a ref or None, lacks
    results/week-<D>.md and today is D or main holds the report of the Sunday before; started in the local hours 9 to
    20 alone, at most once an hour, and never while a build holds .ceo/week.lock."""
    if not main or Path(repo).resolve() != Path(own).resolve():
        return
    at = (at or datetime.now()).astimezone()
    day = sunday(at.date())
    folder, name, path = repo / ".ceo" / "week", day.isoformat(), f"results/week-{day.isoformat()}.md"
    on = lambda base, which=path: git("cat-file", "-e", f"{base}:{which}", cwd=repo).returncode == 0
    if (message := folder / f"{name}.txt").exists():
        if not (bell := repo / ".ceo" / "bells" / f"week-{name}.json").exists():
            text = (folder / f"{name}.md").read_text(encoding="utf-8")
            try:
                record_on_main(repo, "the week's report", lambda base: None if on(base) else (
                    {path: text}, f"{path}: the week's report", True))
            except Refused as why:
                print(f"ceo: refused: {why}.", flush=True)
                return
            bell.parent.mkdir(parents=True, exist_ok=True)
            write_json(bell, {"key": f"week {name}", "kind": "week", "line": f"The week's report of Sunday {name} is on "
                              f"main: {path}", "message": message.read_text(encoding="utf-8"), "time": now()})
            print(f"ceo: {path}, the week's report, is on main.", flush=True)
        return
    started = folder / f"{name}.started"
    with contextlib.suppress(OSError, ValueError):
        if at.timestamp() - float(started.read_text()) < HOUR:
            return
    if (at.hour not in HOURS or on(main) or not (at.date() == day or on(main, f"results/week-{day - timedelta(days=7)}.md"))
            or held(repo / ".ceo" / "week.lock") or (one := children.get(("week", name))) and one.poll() is None):
        return
    folder.mkdir(parents=True, exist_ok=True)
    write_whole(started, f"{at.timestamp()}\n")
    with open(repo / ".ceo" / "tick.log", "ab") as log:
        children[("week", name)] = subprocess.Popen(
            [sys.executable, str(KERNEL), "week", "--day", name, *(["--model", model] if model else [])], cwd=repo,
            stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    print(f"ceo: started the week's report of Sunday {name}", flush=True)

def main(args):
    try:
        day = date.fromisoformat(args.day)
    except ValueError:
        raise Refused("--day takes a Sunday as YYYY-MM-DD") from None
    if day.weekday() != 6:
        raise Refused(f"{day} is no Sunday")
    repo = toplevel()
    if (lock := claim(repo / ".ceo" / "week.lock")) is None:
        raise Refused("a report of the week is being made")
    try:
        build(repo, day, args.model or default_worker(repo), args.timeout)
    finally:
        os.close(lock)
    print(f"ceo: week: .ceo/week/{day}.md and its message are made.", flush=True)
    return 0
