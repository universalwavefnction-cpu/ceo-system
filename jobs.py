"""Each CEO's recurring jobs and whether they ran: the status file's `jobs`, computed when read, never stored.

`$CEO_HOME/jobs.json`, written by hand on each host, lists that host's jobs (tools/jobs.example.json):
{"jobs": [{"job", "owner", "host", "schedule", "grace"}]}. `job` is [A-Za-z0-9][A-Za-z0-9._-]{0,63}, unique; `owner` a
CEO as fleet.json names it, or `machine`; `host` as fleet.json and `--host` name it (checked when fleet.json is readable); `schedule` is `every <n> min` (n ≥ 1)
or `at ` and slots joined by `, `, each `HH:MM` or `<Mon..Sun> HH:MM`, in the board host's local time; `grace` whole
minutes, 0 or more. A row breaking any of these is no row, named in `error`. Each run of a job writes
`$CEO_HOME/heartbeats/<job>.json` (tools/beat.py): {"job", "start", "end", "exit", "proof"}, end and exit null while it runs,
else a time and a whole number. A row's `due` is the next start after the heartbeat's: start plus n minutes, or the first
slot after its start's minute (a slot a clock change repeats is its first reading after that minute, one it skips
is read in the offset before the change, so it falls as far past the change).
Its `state` at the reading's time is the first that holds: not reported (no heartbeat, an unreadable one, or one starting
later; `why` says which), missed (past due plus grace), failed (a nonzero exit), late (past due), else on time."""
import json
import re
from datetime import timedelta

from tools.beat import JOB, utc, why

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
EVERY, SLOT = re.compile(r"every 0*([0-9]{1,13}) min"), re.compile(rf"(?:({'|'.join(DAYS)}) )?([01][0-9]|2[0-3]):([0-5][0-9])")
KEYS = ("job", "owner", "host", "schedule", "grace")
LONGEST = timedelta.max // timedelta(minutes=1)  # the most minutes a timedelta holds


def slots(schedule):
    """The schedule's slots, (weekday or None, hour, minute), or the minutes of an `every`; None when it is no schedule."""
    if every := EVERY.fullmatch(schedule):
        return int(every[1]) if 0 < int(every[1]) <= LONGEST else None
    found = [SLOT.fullmatch(one) for one in schedule[3:].split(", ")] if schedule.startswith("at ") else [None]
    return [(day and DAYS.index(day), int(hour), int(minute)) for day, hour, minute in (one.groups() for one in found)] if all(found) else None


def refusal(row, seen, fleet):
    """Why row is no row of the list, else "": fleet is the (owners, hosts) fleet.json names, or None."""
    if not isinstance(row, dict) or not set(KEYS) <= set(row):
        return "lacks one of the keys job, owner, host, schedule, grace"
    if not all(isinstance(row[key], str) and row[key].strip() and "\n" not in row[key] for key in ("job", "owner", "host", "schedule")):
        return "job, owner, host and schedule are not each one line of text"
    if not JOB.fullmatch(row["job"]) or row["job"] in seen:
        return "the job's name is not [A-Za-z0-9][A-Za-z0-9._-]{0,63}, or is listed twice"
    if fleet and (row["owner"] not in fleet[0] or row["host"] not in fleet[1]):
        return f"fleet.json names no CEO {row['owner']!r} or no host {row['host']!r}"
    if slots(row["schedule"]) is None:
        return f"the schedule {row['schedule']!r} is neither every <n> min nor at [<day> ]HH:MM, ..."
    return "" if type(row["grace"]) is int and row["grace"] >= 0 else "grace is not whole minutes, 0 or more"


def due(schedule, start):
    """The next start the schedule expects after start (UTC): every n minutes on, or its first slot past start's minute."""
    if isinstance(every := slots(schedule), int):
        return start + timedelta(minutes=every)
    minute, first = start.astimezone().replace(second=0, microsecond=0, tzinfo=None), start.replace(second=0, microsecond=0)
    walls = [at for days in range(9) for day, hour, minute_of in every  # slots are the host's local clock
             if day in (None, (at := (minute + timedelta(days=days)).replace(hour=hour, minute=minute_of)).weekday())]
    return min(one for at in walls for one in readings(at) if one > first)


def readings(wall):
    """The instants a local wall time names: both of a repeated one, the later of a skipped one (no reading returns it)."""
    both = [wall.replace(fold=fold).astimezone() for fold in (0, 1)]
    return [one for one in both if one.astimezone().replace(tzinfo=None) == wall] or [max(both)]


def heartbeat(home, job):
    """The heartbeat of job, a dict whose start is a time, or the words why it is none (tools/beat.py's why)."""
    try:
        return why(beat := json.loads((home / "heartbeats" / f"{job}.json").read_text(encoding="utf-8")), job) or beat
    except FileNotFoundError:
        return "no heartbeat was written"
    except (OSError, ValueError, RecursionError):
        return why(None, job)


def row_of(one, home, at):
    """One listed job as the reading at `at` sees it."""
    beat, state, when = heartbeat(home, one["job"]), "not reported", None
    code = beat.get("exit") if isinstance(beat, dict) else None
    try:
        if isinstance(beat, str) or utc(beat["start"]) > at:
            why, beat = beat if isinstance(beat, str) else "its heartbeat starts after this reading", {}
        else:
            why, when = "", due(one["schedule"], utc(beat["start"]))
            state = "missed" if (at - when) / timedelta(minutes=1) > one["grace"] else "failed" if code not in (0, None) else (
                "late" if at > when else "on time")
    except OverflowError:  # a next start past the calendar's edge
        why, beat, when, state = "its heartbeat cannot be read", {}, None, "not reported"
    text = lambda key: beat[key] if isinstance(beat.get(key), str) else None
    return dict({key: one[key] for key in KEYS}, state=state, due=when and when.astimezone(at.tzinfo).isoformat(),
                start=text("start"), end=text("end"), exit=code if beat else None,
                proof=" ".join((text("proof") or "").split())[:300], why=why)


def named(home):
    """The CEOs and hosts fleet.json names, (owners with `machine`, hosts); None when it cannot say."""
    try:
        ceos = json.loads((home / "fleet.json").read_text(encoding="utf-8")).get("ceos")
    except (OSError, ValueError, RecursionError, AttributeError):
        return None
    pairs = [(one.get("name"), one.get("host")) for one in ceos if isinstance(one, dict)] if isinstance(ceos, list) else []
    return ({name for name, _ in pairs} | {"machine"}, {host for _, host in pairs}) if pairs else None


def read(home, host, ceo, time):
    """The status file's `jobs` at its own time: the list's rows of this host and of ceo or `machine`, in order."""
    try:
        listed = json.loads((home / "jobs.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return dict(rows=[], error=None)
    except (OSError, ValueError, RecursionError) as error:
        return dict(rows=[], error=f"jobs.json cannot be read: {' '.join(str(error).split())[:200]}")
    if not isinstance(listed, dict) or not isinstance(listed.get("jobs"), list):
        return dict(rows=[], error='jobs.json holds no {"jobs": [...]}')
    kept, refused, at, fleet = [], [], utc(time), named(home)
    for number, one in enumerate(listed["jobs"], 1):
        if why := refusal(one, {row["job"] for row in kept}, fleet):
            name = one.get("job") if isinstance(one, dict) and isinstance(one.get("job"), str) else "?"
            refused.append(f"row {number} ({' '.join(name.split())[:64]}): {why}")
        else:
            kept.append(one)
    rows = [row_of(one, home, at) for one in kept if one["host"] == host and one["owner"] in (ceo, "machine")]
    return dict(rows=rows, error="jobs.json refuses " + "; ".join(refused) if refused else None)
