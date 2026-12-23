"""CPU progress between stall observations, kept apart from the files that clock a run."""
from ceo_base import *
from ceo_serves import JOIN_CAP, join_count

def cpu_processes():
    """pid -> (parent, group, birth identity, CPU consumed). Zombies have finished their work."""
    rows = {}
    if Path("/proc/self/stat").exists():
        epoch = int(re.search(r"^btime (\d+)$", Path("/proc/stat").read_text(), re.M)[1])
        ticks = os.sysconf("SC_CLK_TCK")
        for path in Path("/proc").glob("[0-9]*/stat"):
            with contextlib.suppress(OSError, ValueError, IndexError):
                fields = path.read_text().rsplit(")", 1)[1].split()
                if fields[0] not in ("Z", "X"):
                    rows[int(path.parent.name)] = (int(fields[1]), int(fields[2]), epoch + int(fields[19]) / ticks,
                                                   int(fields[11]) + int(fields[12]))
    else:  # macOS ps reports CPU time to hundredths and the birth date independently of elapsed time.
        with contextlib.suppress(OSError, subprocess.SubprocessError, ValueError):
            out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid=,stat=,lstart=,time="],
                                 capture_output=True, text=True, check=True).stdout
            for line in out.splitlines():
                fields = line.split()
                if len(fields) != 10 or fields[3].startswith("Z"):
                    continue
                cpu = 0
                for part in fields[9].split(":"):
                    cpu = cpu * 60 + float(part)
                born = time.mktime(time.strptime(" ".join(fields[4:9]), "%a %b %d %H:%M:%S %Y"))
                rows[int(fields[0])] = (int(fields[1]), int(fields[2]), born, cpu)
    return rows

def has_descriptor(pid, stamp):
    """An inherited descriptor can identify a lock holder even if its lock's mtime was restored."""
    for path in (Path("/dev/fd") if pid == os.getpid() else Path(f"/proc/{pid}/fd")).glob("*"):
        with contextlib.suppress(OSError):
            found = path.stat()
            if (found.st_dev, found.st_ino) == (stamp.st_dev, stamp.st_ino):
                return True
    return False

def run_activity(repo):
    """Live run slugs and their last observed CPU progress; merely holding a lock is no progress.
    The sample survives one-shot ticks. Its mtime never clocks stalls, and a new PID/birth is only a baseline."""
    ceo, live = repo / ".ceo", {}
    paths = list((ceo / "locks").glob("*.run"))
    if not paths:
        return live
    with open(ceo / "activity.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = ceo / "activity.json"
        previous, samples = read_json(path), {}
        table, machine, at = cpu_processes(), boot(), time.time()
        for run in paths:
            meta = read_json(run.with_suffix(".json"))
            result = read_json(result_path := ceo / "runs" / run.stem / "result.json")
            try:
                stamp = run.stat()
                if (meta.get("boot") != machine or meta.get("order") != f"orders/{run.stem}.md"
                        or result and (result.get("state") != "retry" or result_path.stat().st_mtime_ns >= stamp.st_mtime_ns)):
                    continue
                token = [machine, meta.get("started"), stamp.st_dev, stamp.st_ino, stamp.st_mtime_ns]
                locked = held(run)
                owner = int(run.read_text().strip() or 0)
                recorded = run.with_suffix(".json").stat().st_mtime
            except (OSError, ValueError):
                continue  # a concurrent sweep may remove the lock or result
            old = previous.get(run.stem, {})
            old = old if isinstance(old, dict) and old.get("token") == token else {}
            before = old.get("cpu", {})
            groups = set(meta.get("groups", []))
            # A recycled signed PID is not this run's parent. A recorded group must predate its record,
            # belong to that parent now, or have a process identity already observed in this run.
            owned = {owner} if locked and owner in table and (table[owner][2] <= stamp.st_mtime + 1
                                                            or has_descriptor(owner, stamp)) else set()
            while children := {pid for pid, (parent, _, _, _) in table.items() if parent in owned} - owned:
                owned |= children
            members = {pid for pid, (_, group, birth, _) in table.items()
                       if f"{pid}:{birth}" in before or group in groups and (pid in owned or birth <= recorded)}
            while children := {pid for pid, (parent, _, _, _) in table.items() if parent in members} - members:
                members |= children
            if not locked and not members:
                continue
            cpu = {f"{pid}:{table[pid][2]}": table[pid][3] for pid in members}
            progress = at if any(key in before and value > before[key] for key, value in cpu.items()) else old.get("progress", 0)
            samples[run.stem] = dict(token=token, cpu=cpu, progress=progress)
            live[run.stem] = progress
        write_json(path, samples)
    return live

def decidable(repo, orders, families, rows):
    """Mark stops the kernel cannot advance (written wrong, a round past round_cap, a merge check cut off three times in a
    row, or at cap with door red twice or failed review) decidable now."""
    import ceo_refusal  # a check cut off three times in a row
    try:
        cap = settings(repo).get("round_cap", 3)
    except Refused:
        cap = 3
    if type(cap) is not int or cap < 1:
        cap = 3
    try:
        from ceo_train import FIX_SINCE, can_revise
    except ImportError:
        FIX_SINCE = can_revise = None
    ceo = repo / ".ceo"
    log = text_of(ceo / "tick.log") if can_revise else ""
    for path, order_row in orders.items():
        slug = slugify(Path(path).stem)
        row = rows.get(slug)
        if not row or row.get("decidable") or row["state"] == "wait":
            continue
        family = families[path]
        if order_row["cut"] or family["finished"] or family["latest"] != path:
            continue
        result = read_json(ceo / "runs" / slug / "result.json")
        if "round_cap" in str(order_row.get("capped") or "") and not result:  # a round past the cap never starts
            row["decidable"] = True
            continue
        if result.get("state") == "failed" and str(result.get("reason")).startswith(WRITTEN_WRONG):
            row["decidable"] = True
            continue
        if ceo_refusal.held(result):  # its merge check cut off three times in a row: the decider's at once
            row["decidable"] = True
            continue
        if result.get("state") != "done" or not (head := result.get("head")):
            continue
        review = read_json(ceo / "runs" / slug / "review.json")
        at_cap = order_row["round"] >= cap or join_count(orders, family["members"]) > JOIN_CAP
        failures = result.get("door_failures")
        door_twice = isinstance(failures, (list, tuple)) and len(failures) >= 2
        review_failed = review.get("verdict") == "fails" and review.get("commit") == head
        if not (at_cap and (door_twice or review_failed)):
            continue
        if not door_twice and can_revise and can_revise(orders, family, path, review):
            fresh = False
            with contextlib.suppress(TypeError, ValueError):
                fresh = datetime.fromisoformat(review.get("ended")) >= FIX_SINCE
            if fresh and f": cannot revise {slug}:" not in log:
                continue
        row["decidable"] = True
    return rows

def at_door(repo, rows):
    """Mark alive each piece the merge door would take or carries, while a door is at work or its newest log moved
    within stall_minutes (bug 270); a stop that is decidable now stays one."""
    ceo, minutes = repo / ".ceo", 45
    with contextlib.suppress(Refused):
        minutes = settings(repo).get("stall_minutes", 45)
    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)):
        return rows  # watch_stalls() refuses it
    moved = 0
    for log in (ceo / "runs").glob("*/door.log"):
        with contextlib.suppress(OSError):  # a concurrent sweep may remove it
            moved = max(moved, log.stat().st_mtime)
    if held(ceo / "locks" / "door.lock") or time.time() - moved <= minutes * 60:
        from ceo_door import door_runs  # not at the top: ceo_door imports this chain
        for slug, _ in door_runs(repo):
            if slug in rows and not rows[slug].get("decidable"):
                rows[slug]["alive"] = True
    return rows
