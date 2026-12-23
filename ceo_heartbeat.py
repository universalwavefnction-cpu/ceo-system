"""Independent heartbeat outside the tick: stdlib only, no kernel imports, never stops a process or deletes a file."""
import argparse, contextlib, fcntl, json, math, os, re, stat, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

NET = 300
MIN_LIMIT = 3 * NET  # 900 s: never shorter than three network clocks (ceo_base.NET)

def _num(value): return type(value) in (int, float) and math.isfinite(value)
def _iso(ts): return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")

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

def _event(repo, sentence, ts):
    """Append one heartbeat row to .ceo/events.jsonl in ceo_base.event's form under flock."""
    clean = " ".join(sentence.split())
    at = datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="microseconds")
    line = json.dumps({"time": at, "event": "heartbeat", "slug": "", "sentence": clean}, ensure_ascii=False)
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

def _tick_times(repo):
    last_tick, tick_mtime = None, None
    with contextlib.suppress(OSError):
        if (status := repo / "STATUS.md").is_file() and (
                found := re.search(r"(?m)^Last tick:\s*(\S+)\s*$", status.read_text(encoding="utf-8", errors="replace"))):
            with contextlib.suppress(ValueError, OverflowError, OSError):
                dt = datetime.fromisoformat(re.sub("Z$", "+00:00", found[1]))  # Python 3.10 reads no Z
                last_tick = (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    with contextlib.suppress(OSError):
        if (saved := repo / ".ceo" / "tick.json").is_file(): tick_mtime = saved.stat().st_mtime
    return last_tick, tick_mtime

def _check_tick(repo, state, service, ts, limit, record):
    last_tick, tick_mtime = _tick_times(repo)
    latest = max((t for t in (last_tick, tick_mtime) if t is not None), default=None)
    # The silence spell is kept until a pass completes. Passes run one at a time and stamp their start, so a Last tick no
    # newer than the spell's is a stale rewrite of an earlier pass's line (a concurrent STATUS.md update), not a new pass.
    spell = state.get("tick") if isinstance(state.get("tick"), dict) else {}
    seen = spell.get("last_tick", "none kept")
    kept = last_tick is None if seen is None else _num(seen) and (last_tick is None or last_tick <= seen)
    if latest is None or not kept: state.pop("tick", None)
    if latest is None or ts - latest <= limit: return
    if not kept:
        spell = state["tick"] = {"last_tick": last_tick, "since": latest, "restarts": 0, "last_restart": None, "reported": False}
    silent = f"the tick was silent since {_iso(spell['since'] if _num(spell.get('since')) else latest)}"
    restarts = spell["restarts"] if type(spell.get("restarts")) is int and spell["restarts"] >= 0 else 0
    last_restart, attempted = spell.get("last_restart"), state.get("tick_restart")
    # attempted outlives the spell: one a slow pass lifted keeps the interval between attempts too
    if service and (_num(last_restart) and ts - last_restart < limit or _num(attempted) and 0 <= ts - attempted < limit): return
    if service and restarts < 3:
        cmd = (["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{service}"]
               if sys.platform == "darwin" else ["systemctl", "--user", "restart", service])
        try:
            done = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=60)
            said = (done.stderr.strip() or done.stdout.strip() or f"exit {done.returncode}").splitlines()[0]
            err = said if done.returncode else ""
        except (OSError, subprocess.TimeoutExpired) as exc: err = str(exc)
        restarts += 1
        spell.update(restarts=restarts, last_restart=ts, reported=False)
        state["tick_restart"] = ts
        record(f"{silent}; restart of {service} failed ({restarts} of 3): {err}" if err else
               f"{silent}; restarted {service} ({restarts} of 3)")
    elif not spell.get("reported"):
        record(f"{silent}; already restarted {service} 3 times, not restarting again" if service else
               f"{silent}; no --service was given, so it was not restarted")
        spell["reported"] = True

def beat(repo, service=None, at=None):
    """Run one independent heartbeat pass over repo, recording spells in heartbeat.json and events.jsonl."""
    repo, ceo = Path(repo).resolve(), Path(repo).resolve() / ".ceo"
    if not ceo.is_dir() or (lock := _claim(ceo / "heartbeat.lock")) is None: return []
    try:
        ts, every = (time.time() if at is None else float(at)), _read_json(ceo / "tick.json").get("every")
        limit = max(3.0 * every, float(MIN_LIMIT)) if _num(every) and every > 0 else float(MIN_LIMIT)
        saved, recorded = _read_json(state_path := ceo / "heartbeat.json"), []
        state = {key: saved[key] for key in ("tick", "tick_restart") if key in saved}  # rows of retired watches go
        try: _check_tick(repo, state, service or None, ts, limit, lambda sentence: recorded.append(_event(repo, sentence, ts)))
        except Exception as err: print(f"ceo: heartbeat check failed: {err}", file=sys.stderr, flush=True)
        _write_json(state_path, state)
        return recorded
    finally: os.close(lock)

def main(argv=None):
    parser = argparse.ArgumentParser(prog="ceo.py heartbeat", description="Check the tick outside the tick.")
    parser.add_argument("--service", default=None, help="the tick's service name to restart when silent")
    args, repo = parser.parse_args(argv), Path.cwd()
    if not (repo / ".ceo").is_dir():
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            repo = Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=30).stdout.strip())
    if not (repo / ".ceo").is_dir(): print("ceo: refused: no .ceo/ folder here.", file=sys.stderr); return 2
    for line in beat(repo, service=args.service): print(f"ceo: {line}")
    return 0

if __name__ == "__main__": sys.exit(main())
