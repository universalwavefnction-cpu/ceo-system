from ceo_workspace import *  # Start one headless order drafter by kind, through the workers' own path.
KINDS = {"foundation": ("xhigh", 150), "frontend": ("medium", 120), "hard": ("high", 120), "clear": ("high", 100)}
NAME = re.compile(r"[0-9a-z][0-9a-z-]{0,119}")
def draft_flags(cmd):
    """(model, effort, limit) read from cmd's --model, --effort and --max-turns flags (or --<flag>=<v>)."""
    got, i, names = {}, 1, ("model", "effort", "max-turns")
    while i < len(cmd) and cmd[i] != "--":
        if (arg := cmd[i]).startswith("--") and arg[2:] in names and i + 1 < len(cmd): got[arg[2:]], i = cmd[i + 1], i + 2
        else:
            if (head := arg.partition("="))[0].startswith("--") and head[1] and head[0][2:] in names: got[head[0][2:]] = head[2]
            i += 1
    raw = got.get("max-turns")
    return got.get("model") or "unknown", got.get("effort") or None, int(raw) if isinstance(raw, str) and len(raw) <= 4000 and re.fullmatch(r"[+-]?[0-9]+", raw) else None
def init_model(text):
    """The model the first stream-json init in text names, or None."""
    for line in (text or "").splitlines():
        if not line.startswith('{"type":"system"'): continue
        with contextlib.suppress(ValueError, RecursionError):
            if isinstance(obj := json.loads(line), dict) and obj.get("type") == "system" and obj.get("subtype") == "init" and isinstance(obj.get("model"), str): return obj["model"]
    return None
def record_draft(repo, rel, name, kind, cmd, end, ended, lock):
    """Append one draft row to book.jsonl on main while lock is held; on failure, report once on stderr and keep going."""
    from book import book_text
    from ceo_records import record_on_main
    model, effort, limit = draft_flags(cmd)
    turns = end["num_turns"] if type(end.get("num_turns")) is int else None
    def change(base):
        row, old = json.dumps(dict(draft=name, kind=kind, model=model, effort=effort, limit=limit, turns=turns, ended=ended, at=now(), main=base), ensure_ascii=False), book_text(repo, base)
        return {"book.jsonl": old + "\n" * (old[-1:] not in ("", "\n")) + row + "\n"}, f"The book: draft {name}", row
    try: record_on_main(repo, "the book's row", change, keep=(lock,))
    except (Exception, KeyboardInterrupt) as err:
        why = (" ".join(str(err).split()).rstrip(".") or type(err).__name__).encode(enc := getattr(sys.stderr, "encoding", None) or "utf-8", "replace").decode(enc, "replace")
        with contextlib.suppress(OSError): print(f"ceo: {rel} is not in the book: {why}.", file=sys.stderr)
def drafter_command(repo, kind):
    """The command for kind: drafters.<kind> from ceo.toml when present, else default_worker(None) with its flags."""
    conf, key = settings(repo), f"drafters.{kind}"
    if key in conf:
        if not isinstance(conf[key], str): raise Refused(f"{key} in ceo.toml must be a string")
        command = conf[key]
    elif not (base := default_worker(None)): raise Refused(f"no `{key}` is set in ceo.toml, and no claude program is on PATH")
    else: command = f"{base} --model opus --effort {KINDS[kind][0]} --max-turns {KINDS[kind][1]}"
    try:
        if not shlex.split(command): raise Refused(f"`{key}` in ceo.toml is empty")
    except ValueError as err: raise Refused(f"`{key}` in ceo.toml is not a valid command: {err}") from None
    return command
def read_regular(path):
    with contextlib.suppress(OSError): return path.read_bytes() if stat.S_ISREG(os.lstat(path).st_mode) else None
def write_inplace(path, mode, data, flags=os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW):
    try: fd = os.open(path, flags)
    except PermissionError: os.chmod(path, stat.S_IMODE(mode) | 0o600); fd = os.open(path, flags)
    with os.fdopen(fd, "wb") as out: out.write(data)
def restore(path, before, before_st=None):
    signal.pthread_sigmask(signal.SIG_BLOCK, HELD)
    try:
        try: st = os.lstat(path)
        except OSError: st = None
        mode = st.st_mode if st else 0
        if before is not None and stat.S_ISREG(mode) and (st.st_nlink == 1 or (before_st and os.path.samestat(st, before_st))):
            if read_regular(path) == before: return
            with contextlib.suppress(OSError): return write_inplace(path, mode, before)
        if stat.S_ISDIR(mode): unlock(path)
        elif mode: path.unlink(missing_ok=True)
        if before is not None: path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(before)
    finally: signal.pthread_sigmask(signal.SIG_UNBLOCK, HELD)
def keep_request(repo, name, kind, timeout, brief, entry=None):
    """Save the draft's brief bytes and request metadata under a lock, appending entry when given."""
    folder = repo / ".ceo" / "drafts"
    folder.mkdir(parents=True, exist_ok=True)
    brief_rel = f".ceo/drafts/{name}.brief"
    brief_path, req_path = repo / brief_rel, folder / f"{name}.json"
    with open(folder / "requests.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if brief is not None and not (brief_path.is_file() and read_regular(brief_path) == brief):
            with tempfile.TemporaryDirectory(prefix=f".{name}.", dir=folder) as away:
                tmp = Path(away) / f"{name}.brief"
                with open(tmp, "wb") as out:
                    out.write(brief); out.flush(); os.fsync(out.fileno())
                os.replace(tmp, brief_path)
        old = read_json(req_path)
        tries = list(old.get("tries")) if isinstance(old.get("tries"), list) else []
        if entry is not None:
            tries.append(entry)
        write_json(req_path, {"kind": kind, "brief": brief_rel, "timeout": timeout, "tries": tries})
def draft(args, told):
    """Start one headless drafter for args.kind in the project, leaving drafts/orders/<name>.md as it was on failure."""
    if not NAME.fullmatch(args.name): raise Refused(f"draft name `{args.name}` must match [0-9a-z][0-9a-z-]* and be at most 120 characters")
    try: brief = Path(args.brief).read_bytes()
    except OSError as err: raise Refused(f"the brief file {args.brief} cannot be read: {err}") from None
    repo = toplevel()
    keep_request(repo, args.name, args.kind, args.timeout, brief)
    rel = f"drafts/orders/{args.name}.md"
    path, log_path = repo / rel, repo / ".ceo" / "drafts" / f"{args.name}.log"
    old, share, lock, recorded, started = [], None, None, False, None
    def note_try(ended, why):
        nonlocal recorded
        if not recorded:
            entry = {"at": now("microseconds"), "ended": ended, "why": " ".join(str(why).split())}
            if started is not None: entry["started"] = started
            if ended != "finished":
                raw = read_regular(path)
                if raw is None:
                    with contextlib.suppress(OSError): raw = path.read_bytes() if path.is_file() else None
                if raw is not None: entry["before"] = hashlib.sha256(raw).hexdigest()
            keep_request(repo, args.name, args.kind, args.timeout, None, entry)
            recorded = True
    try:
        cmd, env = clean(repo, command := drafter_command(repo, args.kind))
        admit(repo, command)
        if (share := draw(repo, "draft", "")) is None: raise Refused("another drafter is already running for this project")
        if (lock := claim(repo / ".ceo" / "draft.lock")) is None: raise Refused("another drafter is already running for this project")
        if (repo / ".ceo" / "decisions").is_dir():
            try:
                if path.is_file():
                    import ceo_movers
                    ceo_movers.aside_locked(repo, args.name, quiet=False)
            except OSError as err: raise Refused(f"{rel} could not be archived: {err}") from None
        try: before_st = os.lstat(path) if os.path.lexists(path) else None; before = path.read_bytes() if before_st else None
        except OSError as err: raise Refused(f"{rel} cannot be read: {err}") from None
        started = now("microseconds")
        old[:] = [(sig, signal.signal(sig, on_sigterm)) for sig in HELD if sig == signal.SIGTERM or signal.getsignal(sig) != signal.SIG_IGN]
        code, end, ran = 0, {}, []
        try:
            for folder in (path.parent, log_path.parent): folder.mkdir(parents=True, exist_ok=True)
            with open(log_path, "w+b", buffering=0) as log:
                try: code = run_bounded(cmd, repo, log, args.timeout, [], stdin=told + brief, env=env, keep=(lock, share), started=ran.append)
                except OSError as err: raise Refused(f"the drafter could not start: {err}") from None
                log.seek(0); end = last_result(log.read())
            after = read_regular(path)
            why = (f"the drafter ran past its {args.timeout}s timeout" if code is None else
                   f"the drafter exited {code}" if code != 0 else
                   "the drafter ended with an error" if end and end.get("is_error") else
                   f"the drafter ended with {end.get('subtype') or 'no success'}" if end and end.get("subtype") != "success" else
                   "it left no draft" if after is None else
                   "it did not change the draft" if after == before else "")
        except (Stopped, KeyboardInterrupt) as err:
            why = f"stopped by {err if isinstance(err, Stopped) else 'SIGINT'}"
            with contextlib.suppress(OSError): end = end or (last_result(log_path.read_bytes()) if ran else {})
        except BaseException: restore(path, before, before_st); raise
        if why:
            for sig in HELD: signal.signal(sig, signal.SIG_IGN)
            restore(path, before, before_st)
        note_try("finished" if not why else "limit" if code is None or end.get("subtype") == "error_max_turns" else "failed", why)
        if ran: record_draft(repo, rel, args.name, args.kind, cmd, end, "finished" if not why else "limit" if code is None or end.get("subtype") == "error_max_turns" else "failed", lock)
        return (print(f"ceo: draft failed: {why}; {rel} is left as it was.", file=sys.stderr) or 1) if why else (print(f"ceo: drafted {rel}") or 0)
    except Refused as err:
        note_try("refused", err)
        raise
    finally:
        for sig, prev in old: signal.signal(sig, prev)
        if share is not None: os.close(share)
        if lock is not None: os.close(lock)
