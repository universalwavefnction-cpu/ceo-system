"""The guard: each stopped piece its records show, placed in its row of EXITS.md, the kernel's table of exits; one past its
row's deadline whose mover is the decider, and that nothing moves now, is handed to the one decide path in the same pass
(ceo_decisions.dispatch, which calls guard() first). While the pen (ceo_pen) has a holder it acts on nothing: it writes
what it would move to .ceo/guard.json. It calls no model and writes no ruling; placing and deadlines read records alone."""
from ceo_release import *
import ceo_pen, ceo_ruling, ceo_stage
NOW, LOST, STALLS = ("at once", "the next tick pass"), "ruling lost at save", ".ceo/stalls/<slug>.json"
MINUTES = re.compile(r"([0-9]{1,6}) minutes? after \S.*")  # `<N> minutes after ...`
TIERS = (("result.json", ("reason", "record")), ("review.json", ("reason", "record", "verdict")),
         ("result.json", ("state",)), ("ready.json", ("reason", "plan", "record")))  # which record places a piece first
FOUND = {}  # repo: (monotonic time, what due() found for the tick's wake), which the same pass's guard() reuses


def deadline(words, stall_minutes):
    """Seconds after a record's own time its row's deadline falls: 0 for one due now; None for words not the guard's."""
    words = " ".join(words.split())
    if words in NOW: return 0
    if words == "stall_minutes after its last progress": return None if stall_minutes is None else stall_minutes * 60
    return int(found[1]) * 60 if (found := MINUTES.fullmatch(words)) else None


def names(state, words, whole=True):
    """Whether words name a row's state, whole or within them, each <placeholder> of it standing for any words."""
    pattern = ".+".join(map(re.escape, re.split(r"<[^<>]*>", state)))
    return bool(re.fullmatch(pattern, words) if whole else re.search(rf"(?<![a-z]){pattern}(?![a-z])", words, re.I))


def says(row, name, record):
    """Whether a piece's record (result.json, review.json or ready.json, by name) puts it in row: its state or verdict, a
    reason naming the row's, a field a record row names, or a readiness reason naming a plan line's state."""
    source, state, reason = row["written by"].split(":", 1)[0].strip(), row["state"], str(record.get("reason") or "")
    head, _, rest = state.partition(": ")
    if source in ("state", "verdict"): return record.get(source) == state
    if source in ("reason", "plan"): return bool(reason) and names(state, reason, source == "plan")
    return bool(rest) and (head == name and rest.split()[0] in record
                           or name == "ready.json" and head == ".ceo/ready/<slug>.json" and bool(reason) and names(rest, reason, False))


def place(rows, records):
    """(row, its record's own time) a piece's records ({name: (record, time)}) put it in, None for none: a reason or field
    of its run, then of its review of the run's head, then that verdict, then the run's state, then its readiness."""
    if records.get("review.json", ({},))[0].get("commit") != records.get("result.json", ({},))[0].get("head"):
        records = {**records, "review.json": ({}, 0)}  # a review of an earlier head
    for name, sources in TIERS:
        record, since = records.get(name, ({}, 0))
        for row in rows if record else ():
            if row["written by"].split(":", 1)[0].strip() in sources and says(row, name, record): return row, since
    return None


def dated(path):
    try: return read_json(path), path.stat().st_mtime
    except OSError: return {}, 0


def moved(repo, stop, children):
    """Whether something moves the piece now: a receipt for this stop, its decider's launch or lock, its run's lock, a child."""
    key, ceo = identity(stop), repo / ".ceo"
    return ((ceo / "decisions" / key / "applied.json").exists() or held(ceo / "locks" / f"{stop['slug']}.run")
            or any(held(ceo / "decisions" / key / name) for name in ("launch", "lock"))
            or any(name in (stop["slug"], key) and proc.poll() is None for (_, name), proc in (children or {}).items()))


def waited(repo):
    """{slug: each time a wait was ruled on it}, from the event apply writes for every wait, whichever stop the decider
    read (a stall record's, the guard's own): a wait on a record holds its piece however it was handed."""
    found = {}
    for one in events(repo)[0]:
        with contextlib.suppress(KeyError, TypeError, ValueError, OverflowError):
            if one["event"] == "wait":
                found.setdefault(one["slug"], []).append(datetime.fromisoformat(one["time"]).timestamp())
    return found


def due(repo, at=None, snap=None):
    """Each stopped piece past its row's deadline whose mover is the decider and that no receipt answers: (its stop, its
    row, its record's own time), oldest first. Its stop names the record's own time, so one record is one decision; a wait
    ruled on that record holds the piece a whole stall interval from the wait, even in a row due at once."""
    at, ceo, found, mine, waits = time.time() if at is None else at, repo / ".ceo", [], [], None
    try: rows, minutes = ceo_stage.exits(KERNEL.parent), settings(repo).get("stall_minutes", 45)
    except Refused: return []  # no table to read: dispatch moves its own list
    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or not 0 <= minutes < float("inf"): minutes = None
    def late(row, since, after_wait=False):  # a wait holds the piece a whole stall interval, at least, even one due at once
        if row["mover"] != "decider" or (wait := deadline(row["deadline"], minutes)) is None: return False
        if after_wait: return minutes is not None and at - since > max(wait, minutes * 60)
        return wait == 0 or at - since > wait
    row = lambda state: next((one for one in rows if one["state"] == state), None)
    kept = [folder / "stall.json" for folder in sorted((ceo / "decisions").glob("*")) if not (folder / "applied.json").exists()
            and any((folder / name).exists() for name in ("DECISION.json", ceo_ruling.ANSWER))]  # a ruling a save lost
    for paths, where in ((kept, row(LOST)), (sorted((ceo / "stalls").glob("*.json")), row(STALLS))):  # stops as they are
        for path in paths if where else ():
            stall, folder = read_json(path), path.parent.name
            if stall.get("slug") and (where is row(STALLS) or identity(stall) == folder) and late(where, since := float(
                    stall.get("last_progress") or 0)):
                found.append((stall, where, since))
    taken = {stall["slug"] for stall, *_ in found} | {path.stem for path in (ceo / "stalls").glob("*.json")}
    slugs = {path.parent.name for name in RECORD.values() for path in ceo.glob(f"runs/*/{name}")}
    for slug in sorted((slugs | {path.stem for path in (ceo / "ready").glob("*.json")}) - taken):
        records = {name: dated(path) for name, path in (("result.json", ceo / "runs" / slug / "result.json"), (
            "review.json", ceo / "runs" / slug / "review.json"), ("ready.json", ceo / "ready" / f"{slug}.json"))}
        if not (placed := place(rows, records)) or not late(*placed):
            continue
        (where, since), stop = placed, {}
        waits = waited(repo) if waits is None else waits  # read once a pass, and only for a piece past its row's deadline
        since = max([since, *(one for one in waits.get(slug, ()) if one >= since)])  # one on this record, unchanged since
        for _ in range(3):  # a wait grants one more interval from its ruling; then the decider rules again
            stop = {"slug": slug, "since": datetime.fromtimestamp(placed[1], timezone.utc).isoformat(), "last_progress": since,
                    "state": where["state"], "last_log": "", "row": {key: where[key] for key in ("state", "deadline", "mover")}}
            receipt = read_json(ceo / "decisions" / identity(stop) / "applied.json")
            with contextlib.suppress(KeyError, TypeError, ValueError):
                if receipt.get("decision") != "wait": break
                since = datetime.fromisoformat(receipt["time"]).timestamp()
        if late(where, since, since > placed[1]) and not (ceo / "decisions" / identity(stop) / "applied.json").exists():
            mine.append((stop, where, since))
    if mine:  # live pieces alone, as the stall watch reads them: not cut, merged, superseded, waiting or at work
        snap = stall_snapshot(repo, ready_times(repo)) if snap is None else snap
        found += [one for one in mine if (piece := snap.get(one[0]["slug"])) and not any(
            piece.get(key) for key in ("merged", "cut", "inactive", "waiting", "alive"))]
    return sorted(found, key=lambda one: one[2])


def wake(repo, snap=None):
    """The oldest stop the guard placed from a piece's records and found past its deadline, for the tick, which calls
    dispatch only while a stop is pending (a stall record or a ruling's folder is one already); what it found is kept
    for this pass's guard(). None for none."""
    FOUND[str(repo)] = (time.monotonic(), found := due(repo, snap=snap))
    return next((stop for stop, *_ in found if "row" in stop), None)


def guard(repo, children):
    """The guard's stops for dispatch's list, each past its row's deadline and moved by nothing; None while the pen has a
    holder, when it writes each piece it would move, its row and age, and the holder to .ceo/guard.json instead."""
    at, seen, path = time.time(), FOUND.pop(str(repo), None), repo / ".ceo" / "guard.json"
    found = [one for one in (seen[1] if seen and time.monotonic() - seen[0] < 10 else due(repo, at))
             if not moved(repo, one[0], children)]
    if who := ceo_pen.holder(repo):
        write_json(path, {"holder": who, "time": now(), "pieces": [
            {"slug": stop["slug"], "row": stop.get("row") or {key: row[key] for key in ("state", "deadline", "mover")},
             "age_seconds": int(at - since)} for stop, row, since in found]})
        return None
    path.unlink(missing_ok=True)
    told = {one.get("sentence") for one in events(repo)[0] if one.get("event") == "guard"} if found else ()
    for stop, row, _ in found:
        line = " ".join(f"{stop['slug']}: {stop['state']}, past its deadline ({row['deadline']}) in EXITS.md: handed to the "
                        f"decider ({identity(stop)[:12]}).".split())
        if row["state"] != STALLS and line not in told:
            event(repo, "guard", stop["slug"], line)
    return [stop for stop, *_ in found]
