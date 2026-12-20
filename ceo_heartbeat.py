"""Independent heartbeat outside the tick: stdlib only, no kernel imports, never stops a process or deletes a file."""
import argparse, contextlib, fcntl, json, math, os, re, shutil, socket, stat, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

HOST, CEO = socket.gethostname().split(".")[0], Path(__file__).resolve().with_name("ceo.py")
NET, MIN_HOLD, GB, DISK_FLOOR_DEFAULT, LOGIN_HOLD, LOGIN_FRESH = 300, 21600, 10**9, 20, 1800, 3600
MIN_LIMIT = 3 * NET  # 900 s: never shorter than three network clocks (ceo_base.NET)
DISK_FLOOR_RE = re.compile(r"^\s*disk_floor_gb\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(?:#.*)?$")

def _num(value): return type(value) in (int, float) and math.isfinite(value)
def _iso(ts): return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")
def _first_line(text): return next((line.strip() for line in (text or "").splitlines() if line.strip()), "")

def _read_json(path):
    with contextlib.suppress(OSError, ValueError, RecursionError):
        if isinstance(data := json.loads(path.read_text(encoding="utf-8")), dict): return data
    return {}

def _write_json(path, data):
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    with tempfile.TemporaryDirectory(prefix=f".{path.name}.", dir=path.parent) as folder:
        tmp = Path(folder) / path.name
        with open(tmp, "w", encoding="utf-8") as out:
            out.write(text); out.flush(); os.fsync(out.fileno())
        os.replace(tmp, path)

def _claim(path):
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); return fd
    except BlockingIOError: os.close(fd); return None

def _held(path):
    """Read-only non-blocking flock probe; never creates a file, never follows links or blocks on FIFOs."""
    try: fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError: return False
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode): return False
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); return False
    except BlockingIOError: return True
    except OSError: return False
    finally: os.close(fd)

def _event(repo, sentence, ts):
    """Append one heartbeat row to .ceo/events.jsonl in ceo_base.event's form under flock."""
    clean = " ".join(sentence.split())
    at = datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="microseconds")
    line = json.dumps({"time": at, "event": "heartbeat", "slug": "", "sentence": clean, "host": HOST}, ensure_ascii=False)
    try:
        with open(repo / ".ceo" / "events.jsonl", "a+b", buffering=0) as log:
            fcntl.flock(log, fcntl.LOCK_EX)
            fd, written = log.fileno(), 0
            size = st.st_size if stat.S_ISREG((st := os.fstat(fd)).st_mode) else None
            view = memoryview((b"\n" if size and os.pread(fd, 1, size - 1) != b"\n" else b"") + f"{line}\n".encode())
            try:
                while written < len(view):
                    if not (step := os.write(fd, view[written:])): raise OSError("short write")
                    written += step
            except BaseException:
                if size is not None and written:
                    with contextlib.suppress(OSError): os.ftruncate(fd, size)
                raise
    except OSError as err: print(f"ceo: the event was not written: {line}: {err}", file=sys.stderr, flush=True)
    return clean

def disk_floor(repo):
    """Top-level disk_floor_gb from ceo.toml, 20 when absent, 0 or below disables the check."""
    path, floor = repo / "ceo.toml", DISK_FLOOR_DEFAULT
    if not path.is_file(): return floor
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if re.match(r"^\s*\[", line): break
        if re.match(r"^\s*disk_floor_gb\s*=", line):
            val = float(found.group(1)) if (found := DISK_FLOOR_RE.match(line)) else 0
            floor = val if math.isfinite(val) else 0
    return floor

def _tick_times(repo):
    last_tick, tick_mtime = None, None
    with contextlib.suppress(OSError):
        if (status := repo / "STATUS.md").is_file() and (
                found := re.search(r"(?m)^Last tick:\s*(\S+)\s*$", status.read_text(encoding="utf-8", errors="replace"))):
            raw = found.group(1)[:-1] + "+00:00" if found.group(1).endswith("Z") else found.group(1)
            with contextlib.suppress(ValueError, OverflowError, OSError):
                dt = datetime.fromisoformat(raw)
                last_tick = (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    with contextlib.suppress(OSError):
        if (saved := repo / ".ceo" / "tick.json").is_file(): tick_mtime = saved.stat().st_mtime
    return last_tick, tick_mtime

def _load_tick_spell(state, last_tick, ts):
    """The tick's silence spell, kept until a pass the heartbeat can tell apart completes. Passes run one at a time and
    stamp their start, so on a clock that never went back a Last tick older than the spell's is a stale rewrite of an
    earlier pass's line (a concurrent STATUS.md update), not a new pass; it counts only once the clock was seen to go
    back during the spell. A legacy spell recorded no Last tick, only the latest time seen: just a newer one is a pass."""
    spell = state.get("tick")
    if not isinstance(spell, dict): state.pop("tick", None); return None
    if "last_tick" in spell and (spell["last_tick"] is None or _num(spell["last_tick"])):
        seen, beat = spell["last_tick"], spell.get("beat")
        back = bool(spell.get("back")) or (_num(beat) and ts < beat - 1e-6) or (seen is not None and ts < seen - 1e-6)
        if last_tick is not None and (seen is None or last_tick > seen + 1e-6 or (last_tick < seen - 1e-6 and back)):
            state.pop("tick", None); return None
        spell.update(beat=ts, back=back)
        return spell
    if _num(spell.get("last_seen")):
        seen = spell["last_seen"]
        if last_tick is not None and last_tick > seen + 1e-6: state.pop("tick", None); return None
        restarts = spell["restarts"] if type(spell.get("restarts")) is int and spell["restarts"] >= 0 else 0
        last_restart = spell["last_restart"] if _num(spell.get("last_restart")) else None
        spell = state["tick"] = {
            "last_tick": last_tick, "since": spell["since"] if _num(spell.get("since")) else seen,
            "restarts": restarts, "last_restart": last_restart, "reported": bool(spell.get("reported")),
            "beat": ts, "back": False,
        }
        return spell
    state.pop("tick", None); return None

def _check_tick(repo, state, service, ts, limit, record):
    last_tick, tick_mtime = _tick_times(repo)
    times = [t for t in (last_tick, tick_mtime) if t is not None]
    latest = max(times) if times else None
    spell = _load_tick_spell(state, last_tick, ts)
    if latest is None: state.pop("tick", None); return
    if ts - latest <= limit: return
    if spell is None:
        spell = state["tick"] = {"last_tick": last_tick, "since": latest, "restarts": 0, "last_restart": None, "reported": False,
                                 "beat": ts, "back": last_tick is not None and ts < last_tick - 1e-6}
    since = spell["since"] if _num(spell.get("since")) else latest
    if not service:
        if not spell.get("reported"):
            record(f"the tick was silent since {_iso(since)}; no --service was given, so it was not restarted")
            spell["reported"] = True
        return
    restarts = spell["restarts"] if type(spell.get("restarts")) is int and spell["restarts"] >= 0 else 0
    last_restart, attempted = spell.get("last_restart"), state.get("tick_restart")
    if _num(last_restart) and ts - last_restart < limit: return
    if _num(attempted) and 0 <= ts - attempted < limit: return  # a lifted spell keeps the interval between attempts too
    if restarts < 3:
        cmd = (["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{service}"]
               if sys.platform == "darwin" else ["systemctl", "--user", "restart", service])
        try:
            done = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=60)
            err = "" if done.returncode == 0 else (_first_line(done.stderr or done.stdout) or f"exit {done.returncode}")
        except (OSError, subprocess.TimeoutExpired) as exc: err = str(exc)
        restarts += 1
        spell.update(restarts=restarts, last_restart=ts, reported=False)
        state["tick_restart"] = ts
        record(f"the tick was silent since {_iso(since)}; restart of {service} failed ({restarts} of 3): {err}"
               if err else f"the tick was silent since {_iso(since)}; restarted {service} ({restarts} of 3)")
    elif not spell.get("reported"):
        record(f"the tick was silent since {_iso(since)}; already restarted {service} 3 times, not restarting again")
        spell["reported"] = True

def _check_locks(repo, state, ts, hold, record):
    ceo = repo / ".ceo"
    paths = ([p for p in sorted(ceo.glob("*.lock")) if p.name not in ("tick.lock", "heartbeat.lock")]
             + sorted((ceo / "locks").glob("*")) + sorted((ceo / "decisions").glob("*/launch"))
             + sorted((ceo / "decisions").glob("*/lock")) + sorted((ceo / "plan-starts").glob("*")))
    prev, kept = state.get("locks") if isinstance(state.get("locks"), dict) else {}, {}
    for rel in sorted({p.relative_to(repo).as_posix() for p in paths if _held(p)}):
        entry = prev.get(rel)
        if not isinstance(entry, dict) or not _num(entry.get("since")): kept[rel] = {"since": ts, "reported": False}
        else:
            entry = {"since": entry["since"], "reported": bool(entry.get("reported"))}
            if not entry["reported"] and ts - entry["since"] >= hold:
                record(f"`{rel}` has been held by a live process since {_iso(entry['since'])}: reported, never stopped")
                entry["reported"] = True
            kept[rel] = entry
    if kept: state["locks"] = kept
    else: state.pop("locks", None)

def _check_disk(repo, state, ts, limit, record):
    floor, free_gb = disk_floor(repo), shutil.disk_usage(repo).free / GB
    if floor <= 0 or free_gb >= floor: state.pop("disk", None); return
    spell = state.get("disk")
    if not isinstance(spell, dict) or not _num(spell.get("since")):
        state["disk"] = {"since": ts, "reported": False, "swept": False}; return
    if ts - spell["since"] < limit or spell.get("swept"): return
    held = _held(repo / ".ceo" / "tick.lock")
    if held and spell.get("reported"): return
    base = f"free disk is {free_gb:.1f} GB (floor {floor:g} GB) since {_iso(spell['since'])}"
    if not held:
        try:
            done = subprocess.run([sys.executable, "-B", str(CEO), "sweep"], cwd=repo, capture_output=True, text=True, timeout=NET)
        except OSError as exc:
            if not spell.get("reported"):
                record(f"{base}; the clean-up did not start: {exc}")
                spell["reported"] = True
            return
        except subprocess.TimeoutExpired as exc: said = str(exc)
        else:
            lines = [line.strip() for line in done.stdout.splitlines() if line.strip()]
            said = ((lines[-1][5:] if lines[-1].startswith("ceo: ") else lines[-1])
                    if done.returncode == 0 and lines else (_first_line(done.stderr or done.stdout) or f"exit {done.returncode}"))
        record(f"{base}; the sweep ran: {said}")
        spell["swept"] = True
    else: record(base)
    spell["reported"] = True

def _check_origin(repo, state, ts, limit, record):
    got = subprocess.run(["git", "remote", "get-url", "origin"], cwd=repo, capture_output=True, text=True, timeout=30)
    url = got.stdout.strip() if got.returncode == 0 else ""
    if not url: state.pop("origin", None); return
    try:
        probe = subprocess.run(["git", "ls-remote", "--heads", "origin", "main"], cwd=repo,
                               env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, capture_output=True, text=True, timeout=NET)
        err = "" if probe.returncode == 0 else (_first_line(probe.stderr or probe.stdout) or f"git exited {probe.returncode}")
    except (OSError, subprocess.TimeoutExpired) as exc: err = str(exc)
    if not err: state.pop("origin", None); return
    spell = state.get("origin")
    if not isinstance(spell, dict) or spell.get("url") != url or not _num(spell.get("since")):
        state["origin"] = {"url": url, "since": ts, "reported": False}; return
    if not spell.get("reported") and ts - spell["since"] >= limit:
        record(f"origin {url} has not answered since {_iso(spell['since'])}: {err}"); spell["reported"] = True

def _need_id(stdout):
    for line in reversed(stdout.splitlines()):
        if (text := line.strip()).startswith("ceo: recorded ") and text.endswith("."):
            with contextlib.suppress(ValueError, RecursionError):
                if isinstance(row := json.loads(text[14:-1]), dict) and type(row.get("id")) is int: return row["id"]
    return None

def _check_logins(repo, state, ts):
    outage, logins = _read_json(repo / ".ceo" / "outage.json"), state.get("logins") if isinstance(state.get("logins"), dict) else {}
    for program in sorted(list(logins)):
        if program in outage: continue
        nid = logins[program].get("id") if isinstance(logins[program], dict) else None
        if type(nid) is not int: logins.pop(program, None); continue
        try: done = subprocess.run([sys.executable, "-B", str(CEO), "need", "done", str(nid)], cwd=repo, capture_output=True, text=True, timeout=NET)
        except (OSError, subprocess.TimeoutExpired): continue
        if done.returncode == 0 or "is no open need" in done.stderr: logins.pop(program, None)
    for program, info in sorted(outage.items()):
        if not isinstance(info, dict): continue
        since, last = info.get("since"), info.get("last")
        if not (_num(since) and _num(last)) or ts - since < LOGIN_HOLD or ts - last >= LOGIN_FRESH: continue
        if isinstance(existing := logins.get(program), dict) and type(existing.get("id")) is int: continue
        why = " ".join(str(info.get("why") or "not answering").split())
        msg = re.sub(r"[\ud800-\udfff]", "?", " ".join(f"Log in to {program} on {HOST}: {why} (dry since {_iso(since)})".split()))
        if len(msg) > 300: msg = msg[:299].rstrip() + "…"
        try: done = subprocess.run([sys.executable, "-B", str(CEO), "need", "blocker", msg], cwd=repo, capture_output=True, text=True, timeout=NET)
        except (OSError, subprocess.TimeoutExpired): continue
        if done.returncode == 0 and type(nid := _need_id(done.stdout)) is int: logins[program] = {"id": nid, "since": since}
    if logins: state["logins"] = logins
    else: state.pop("logins", None)

def beat(repo, service=None, at=None):
    """Run one independent heartbeat pass over repo, recording spells in heartbeat.json and events.jsonl."""
    repo, ceo = Path(repo).resolve(), Path(repo).resolve() / ".ceo"
    if not ceo.is_dir() or (lock := _claim(ceo / "heartbeat.lock")) is None: return []
    try:
        ts, tick = (time.time() if at is None else float(at)), _read_json(ceo / "tick.json")
        every, timeout = tick.get("every"), tick.get("timeout")
        limit = max(3.0 * every, float(MIN_LIMIT)) if _num(every) and every > 0 else float(MIN_LIMIT)
        hold = max(float(MIN_HOLD), 3.0 * timeout) if _num(timeout) and timeout > 0 else float(MIN_HOLD)
        state, recorded = _read_json(state_path := ceo / "heartbeat.json"), []
        record = lambda sentence: recorded.append(_event(repo, sentence, ts))
        for check in (lambda: _check_tick(repo, state, service or None, ts, limit, record),
                      lambda: _check_locks(repo, state, ts, hold, record),
                      lambda: _check_disk(repo, state, ts, limit, record),
                      lambda: _check_origin(repo, state, ts, limit, record),
                      lambda: _check_logins(repo, state, ts)):
            try: check()
            except Exception as err: print(f"ceo: heartbeat check failed: {err}", file=sys.stderr, flush=True)
        _write_json(state_path, state)
        return recorded
    finally: os.close(lock)

def main(argv=None):
    parser = argparse.ArgumentParser(prog="ceo.py heartbeat", description="Check the tick and the machine outside the tick.")
    parser.add_argument("--service", default=None, help="the tick's service name to restart when silent")
    args, cwd = parser.parse_args(argv), Path.cwd()
    repo = cwd.resolve() if (cwd / ".ceo").is_dir() else None
    if repo is None:
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, timeout=30)
            if top.returncode == 0 and top.stdout.strip() and (root := Path(top.stdout.strip()).resolve() / ".ceo").is_dir(): repo = root.parent
    if repo is None: print("ceo: refused: no .ceo/ folder here.", file=sys.stderr); return 2
    for line in beat(repo, service=args.service): print(f"ceo: {line}")
    return 0

if __name__ == "__main__": sys.exit(main())
