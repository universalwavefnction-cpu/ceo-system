import ceo_guard, errno, itertools

from ceo_release import *  # Movers for stuck plan lines and stopped drafts: readiness, unfiled stops, retries, aside.

DRAFT_NAME = re.compile(r"[0-9a-z][0-9a-z-]{0,119}")
STUCK = ("blocked by cut ", "invalid: ")  # how the state of a plan line begins when only a decision moves it
# Each kind of piece handed to the decider: the ceo.toml minutes it rests first (None: none), and what is said of it.
# stop() walks the first three, found by _unfiled(); broken() tells the last, once for each episode of a plan's refusal.
MOVERS = {
    "line": ("stall_minutes", "`{plan}` lists `{path}`, which is not in orders/"),
    "draft": ("draft_minutes", "`{draft}` is unfiled"),
    "request": (None, "drafting `{name}` ended three times today without a draft"),
    "plan": (None, "`{plan}` cannot be read: {error}, so no order it lists can start"),
}

def _ts(value):
    """Unix seconds from an ISO timestamp string, or None."""
    with contextlib.suppress(ValueError, TypeError, OverflowError, OSError):
        return datetime.fromisoformat(value).timestamp()
    return None

def _settled(entry):
    """Whether a decision's receipt is a `file` answer that was applied, not one refused or that could not be."""
    return entry.get("decision") == "file" and not str(entry.get("reason")).startswith((REFUSED + ":", UNAPPLIED + ":"))

def _counts(one):
    """Whether a draft try counts toward the three-a-day cap: limit, failed, or a refusal outside floors and lock."""
    ended, why = one.get("ended"), str(one.get("why") or "")
    held_off = FLOOR.match(why) or "another drafter is already running" in why
    return ended in ("limit", "failed") or ended == "refused" and not held_off

def _file_sha256(path):
    """SHA-256 hex digest of path's bytes when it is a readable file, else None."""
    with contextlib.suppress(OSError):
        if path.is_file():
            return hashlib.sha256(path.read_bytes()).hexdigest()
    return None

def _applied_index(repo):
    """(by_key, by_name, by_draft) of the applied decisions in .ceo/decisions/, each (key, entry, stall, Unix time)."""
    by_key, by_name, by_draft = {}, {}, {}
    for path in sorted((repo / ".ceo" / "decisions").glob("*/applied.json")):
        if (entry := read_json(path, None)) is None:
            continue
        stall = read_json(path.with_name("stall.json")) or entry.get("stop") or {}
        # a stop superseded before it was decided keeps an empty receipt, as old as its file
        name, ts = stall.get("name"), _ts(entry.get("time")) or path.stat().st_mtime
        by_key[path.parent.name] = row = (path.parent.name, entry, stall, ts)
        if name:
            by_name.setdefault(name, []).append(row)
        draft = stall.get("draft") or name and f"drafts/orders/{name}.md"
        if draft and not path.with_name("aside.json").exists():
            by_draft.setdefault(draft, []).append(row)
    return by_key, by_name, by_draft

def _requests(repo, by_name):
    """(name, request, its last try, today's tries that count) for each kept draft request whose last try left no draft
    and that no `file` answer applied since then settled; an answer about a draft on disk settles no request."""
    def settles(key, entry, stall, ts, last_ts):
        folder = repo / ".ceo" / "decisions" / key
        return (stall.get("state") == "unfiled" and _settled(entry) and last_ts is not None and ts >= last_ts
                and not str(stall.get("said") or "").endswith(" is unfiled") and not (folder / "aside.json").exists()
                and not read_json(folder / "draft.json").get("sha256"))
    for path in sorted((repo / ".ceo" / "drafts").glob("*.json")):
        request = read_json(path)
        tries = [one for one in request.get("tries") or () if isinstance(one, dict)]
        if (DRAFT_NAME.fullmatch(path.stem) and tries and tries[-1].get("ended") in ("refused", "limit", "failed")
                and not any(settles(*row, _ts(tries[-1].get("at"))) for row in by_name.get(path.stem, ()))):
            today = [one for one in tries if str(one.get("at"))[:10] == now()[:10] and _counts(one)]
            yield path.stem, request, tries[-1], today

def stuck(repo, snapshot, decision):
    """{slug: reason} for open, unstarted orders that cannot start, while tracking missing plan lines."""
    import book  # at call time: the book reads the plans as the tick does, through modules that import this one
    orders, states = snapshot["orders"], sorted(decision["states"].items())
    families = order_families(orders)
    started = plan_states(orders, families)[3]  # by its own rounds: a namesake's merge ends none of them
    refused = book.cannot_start(snapshot)  # {number: why} of every other start refusal: its clock too
    open_ = [path for path, family in families.items() if path == family["latest"] and not family["finished"]]
    reasons = [*((path, refused[n]) for path in open_ if (n := Path(path).name.split("-")[0]) in refused),
               *((path, f"invalid: {orders[path]['invalid']}") for path in decision["invalid"]),
               *((decision["targets"][key], state) for key, state in reversed(states) if state.startswith(STUCK))]
    found = {slugify(Path(path).stem): why for path, why in reasons  # the last said of an order stands: its plan line's
             if path in orders and not (started[path] or orders[path]["phase"] or orders[path]["cut"])}
    missing = {Path(path).stem: (path, plan) for (plan, path), state in reversed(states)
               if state == "not in orders/" or path not in orders and state.startswith("blocked by cut ")}

    folder = repo / ".ceo" / "unfiled"
    for slug, (path, plan) in sorted(missing.items()):
        old = read_json(folder / f"{slug}.json")
        if old != (row := {"since": old.get("since") or now(), "path": path, "plan": plan}):
            folder.mkdir(parents=True, exist_ok=True)
            write_json(folder / f"{slug}.json", row)
    for record in folder.glob("*.json"):
        if record.stem not in missing:
            record.unlink(missing_ok=True)
    return found

def _write_new(path, data):
    """Write data to a path nothing holds yet, on disk before this returns; a write that fails leaves nothing there."""
    with open(path, "xb") as out:
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            path.unlink(missing_ok=True)
            raise

def _publish_aside(staged, folder, stem, tag):
    """Publish staged into folder as the first free <stem>.<tag>[-<n>].md without overwriting any existing entry."""
    for n in itertools.count(1):
        dest = folder / (f"{stem}.{tag}.md" if n == 1 else f"{stem}.{tag}-{n}.md")
        with contextlib.suppress(FileExistsError):  # the name is taken, be it by a dangling link: the next one
            try:
                os.link(staged, dest)
            except OSError as err:
                if err.errno not in (errno.EXDEV, errno.EPERM, errno.EOPNOTSUPP, errno.EMLINK):
                    raise
                _write_new(dest, staged.read_bytes())
            return dest

def _move_aside(src, folder, stem, tag):
    """Move src into folder as <stem>.<tag>.md (or -2, -3, ...) without overwriting or sharing an inode with src."""
    folder.mkdir(parents=True, exist_ok=True)
    st = os.lstat(src)
    away = Path(tempfile.mkdtemp(prefix=f".{stem}.{tag}.", dir=folder))
    staged, dest, data = away / src.name, None, None  # data: the bytes when src was copied; None while it was moved
    try:
        if not stat.S_ISLNK(st.st_mode) and st.st_nlink == 1:
            with contextlib.suppress(OSError):  # a draft that cannot be moved, on another filesystem say, is copied
                os.replace(src, staged)
        if not os.path.lexists(staged):
            data = src.read_bytes()
            _write_new(staged, data)
        dest = _publish_aside(staged, folder, stem, tag)
        if data is not None and _file_sha256(src) == hashlib.sha256(data).hexdigest():  # else a newer draft stays
            try:
                src.unlink(missing_ok=True)
            except OSError:
                dest.unlink(missing_ok=True)
                raise
        return dest
    except BaseException:
        if data is None and dest is None:
            with contextlib.suppress(OSError):  # its name taken by a newer draft: staged keeps the bytes
                os.link(staged, src)
                staged.unlink()
            if not os.path.lexists(src):  # no link can be made here
                with contextlib.suppress(OSError):
                    os.replace(staged, src)
        raise
    finally:
        with contextlib.suppress(OSError):
            if data is not None or dest is not None:  # else staged may hold the only copy: its folder stays
                staged.unlink(missing_ok=True)
            away.rmdir()

def _aside_matches(repo, key, ts, mtime, raw_sha, stem):
    """Whether the draft on disk (mtime, raw_sha) is still the version judged by decision key at ts: no drafter that
    began strictly after ts finished it, and its bytes are those quoted, or no newer than ts when none were."""
    tries = read_json(repo / ".ceo" / "drafts" / f"{stem}.json").get("tries")
    if any(isinstance(one, dict) and one.get("ended") == "finished"
           and (_ts(one.get("started")) or _ts(one.get("at")) or 0) > ts for one in tries or ()):
        return False
    quoted = read_json(repo / ".ceo" / "decisions" / key / "draft.json")
    return quoted["sha256"] == raw_sha if "sha256" in quoted else ts >= mtime

def _tag(repo, entry):
    filed = entry.get("filed") or FILED.fullmatch(str(entry.get("order") or "")) and (repo / entry["order"]).is_file()
    return "filed" if filed else "dropped"

def _keep_quoted(repo, key, entry, stem):
    """Archive the exact draft bytes decision key quoted, as <stem>.<tag>-quoted.md, once the draft on disk moved on."""
    folder = repo / ".ceo" / "decisions" / key
    sha, copy = read_json(folder / "draft.json").get("sha256"), folder / "draft.md"
    if isinstance(sha, str) and _file_sha256(copy) == sha:
        dest = _publish_aside(copy, repo / ".ceo" / "drafts", stem, _tag(repo, entry) + "-quoted")
        write_json(folder / "aside.json", {"dest": str(dest.relative_to(repo)), "at": now("microseconds")})

def aside_locked(repo, only=None, quiet=True):
    """Archive pending decided untracked drafts while draft.lock is held (all, or one stem when only is given)."""
    drafts_dir = repo / "drafts" / "orders"
    files = [p for p in ([drafts_dir / f"{only}.md"] if only else sorted(drafts_dir.glob("*.md"))) if p.is_file()]
    by_draft = _applied_index(repo)[2] if files else {}
    for draft_path in files:
        rel = f"drafts/orders/{draft_path.name}"
        filing = [(ts, key, entry) for key, entry, stall, ts in by_draft.get(rel, ())
                  if stall.get("state") == "unfiled" and _settled(entry)]
        if not filing or git("ls-files", "--error-unmatch", "--", rel, cwd=repo).returncode == 0:
            continue
        try:
            with open(draft_path, "rb") as src:
                mtime = os.fstat(src.fileno()).st_mtime
                raw_sha = hashlib.sha256(src.read()).hexdigest()
            valid = [one for one in filing if _aside_matches(repo, one[1], one[0], mtime, raw_sha, draft_path.stem)]
            for _, key, entry in (one for one in filing if one not in valid):
                _keep_quoted(repo, key, entry, draft_path.stem)
            if valid:
                entry = max(valid, key=lambda item: item[0])[2]
                dest = _move_aside(draft_path, repo / ".ceo" / "drafts", draft_path.stem, _tag(repo, entry))
                receipt = {"dest": str(dest.relative_to(repo)), "at": now("microseconds")}
                for _, vkey, _ in valid:
                    write_json(repo / ".ceo" / "decisions" / vkey / "aside.json", receipt)
        except OSError:
            if not quiet:
                raise

def _draft_busy(repo):
    """Whether a drafter or mover currently holds draft.lock or a redraft child is launching."""
    return held(repo / ".ceo" / "draft.lock") or held(repo / ".ceo" / "drafts" / "launch.lock")

def aside(repo):
    """Move each untracked draft whose stop was applied as `file` to a free .ceo/drafts/<name>.filed|dropped[-<n>].md."""
    drafts = any((repo / "drafts" / "orders").glob("*.md"))
    if drafts and not _draft_busy(repo) and (lock := claim(repo / ".ceo" / "draft.lock")) is not None:
        try:
            aside_locked(repo)
        finally:
            os.close(lock)

def broken(repo, snapshot=None):
    """A wake for each plan that cannot be read, which holds every order it lists: each episode of its refusal is told
    once as an event, and the decider is woken from that event, once, to repair it (bug 235: it sat in STATUS.md alone).
    A plan that reads again, or is gone, ends its episode with an event, so the same refusal later is a new one. Beside
    them, a wake for each step or proof line whose proof failed on main (ceo_trial.FAILED), one for each run that failed.
    snapshot: what the tick's pass read (origin's main as fetched, else the folder); unpassed, origin's is read."""
    import ceo_trial
    snapshot = snapshot or plan_snapshot(repo, rev(repo, "refs/remotes/origin/main") or None)
    plans, source = snapshot["plans"], snapshot["source"]
    head = source or rev(repo, "HEAD")  # the main this pass read: origin's, else the folder's own
    folder = repo / ".ceo" / "plan-refusals"  # one record per refused plan: the main last read
    words = MOVERS["plan"][1]
    told = {one["slug"]: one for one in events(repo)[0]  # each plan's latest event: its open refusal, or its end
            if one.get("event") in ("plan", "plan refused") and isinstance(one.get("slug"), str)}
    refused = {slugify(Path(name).stem): (name, " ".join(words.format(plan=name, error=plan["error"]).split()))
               for name, plan in sorted(plans.items()) if plan.get("error")}
    found = []
    for slug in sorted({*told, *refused, *(record.stem for record in folder.glob("*.json"))}):
        last, record = told.get(slug, {}), folder / f"{slug}.json"
        if slug not in refused:
            record.unlink(missing_ok=True)
            if str(last.get("sentence")).endswith(words.rpartition("}")[2]):
                event(repo, "plan", slug, f"The plan {slug} reads again or is gone: its orders are no longer held by it")
            continue
        (name, said), since = refused[slug], read_json(record).get("read")
        if last.get("sentence") == said and mended(repo, name, since, head, source):
            event(repo, "plan", slug, f"The plan {slug} read again on main between two passes: its orders were freed")
            last = {}  # repaired and refused again before this pass saw it: a new episode
        if last.get("sentence") != said or _ts(last.get("time")) is None:
            last = {"time": now("microseconds")}
            event(repo, "plan refused", slug, said, at=last["time"])
        if since != head:
            folder.mkdir(parents=True, exist_ok=True)
            write_json(record, {"plan": name, "read": head})
        found.append({"slug": f"plan-{slug}", "state": "idle", "since": last["time"],
                      "last_progress": _ts(last["time"]), "plan": name, "said": said})
    return found + ceo_trial.FAILED.pop(str(repo), [])

def mended(repo, name, since, head, source):
    """Whether main read the plan `name` (or lost it) at a commit after since, before head: an episode that ended and
    began again between two passes (bug 235, rounds 3-6). A commit main's own ref stood at (its reflog) is a reading;
    a branch's commits merged or fast-forwarded in never were. Unknown or rewritten history ends nothing."""
    if not (isinstance(since, str) and re.fullmatch("[0-9a-f]{40,64}", since) and head) or since == head or git(
            "merge-base", "--is-ancestor", since, head, cwd=repo).returncode:
        return False
    refs = {"refs/remotes/origin/main", "refs/heads/main"}  # origin's last fetched main read it too
    if not source:  # origin unread: the folder's own branch is this pass's main too
        refs.add(git("symbolic-ref", "-q", "HEAD", cwd=repo).stdout.strip() or "refs/heads/main")
    stood = {sha for ref in refs for sha in git("log", "-g", "--format=%H", ref, "--", cwd=repo).stdout.split()}
    for sha in git("rev-list", "--ancestry-path", f"{since}..{head}", cwd=repo).stdout.split():
        if sha == head or sha not in stood or (files := source_orders(repo, sha, None, "plans")).get(name, b"") is None:
            continue  # head is this pass's own reading; a blob unread there tells nothing
        texts = {path: io.StringIO(blob.decode("utf-8", "surrogateescape"), newline=None).read()
                 for path, blob in files.items() if blob is not None}
        if name not in files or name in _plan_rows(texts):
            return True
    return False

def _unfiled(repo, by_name, busy):
    """(kind, stem, since, its Unix seconds, what its words name) for each piece stop() may hand over: a plan line with
    no order, a valid draft on disk unless one is being written, an unanswered request that failed three times today."""
    drafts_dir = repo / "drafts" / "orders"
    for record in sorted((repo / ".ceo" / "unfiled").glob("*.json")):
        line = read_json(record)
        path, plan, since_ts = line.get("path"), line.get("plan"), _ts(line.get("since"))
        if (isinstance(path, str) and plan and since_ts is not None
                and not ((repo / path).is_file() or (repo / path).with_suffix(".cut").is_file())):
            yield "line", record.stem, line["since"], since_ts, {"path": path, "plan": plan}
    for draft_path in () if busy else sorted(drafts_dir.glob("*.md")):
        with contextlib.suppress(OSError, UnicodeError, Refused):
            if draft_path.is_file():
                parse_order(draft_path.read_text(encoding="utf-8"))
                mtime = draft_path.stat().st_mtime
                since = datetime.fromtimestamp(mtime, timezone.utc).isoformat()
                yield "draft", draft_path.stem, since, mtime, {"draft": f"drafts/orders/{draft_path.name}"}
    for name, _, _, counted in _requests(repo, by_name):
        last_ts = _ts(counted[-1]["at"]) if len(counted) >= 3 else None
        if last_ts is not None and not (drafts_dir / f"{name}.md").exists():
            yield "request", name, counted[-1]["at"], last_ts, {"name": name}

def stop(repo, snap=None):
    """The oldest due unfiled stop (missing plan line, valid draft, or thrice-failed draft request), else the guard's
    oldest stop past its row's deadline, which wakes dispatch (the tick calls it while a stop is pending), else None.
    The pieces of one stem are one stop, on the clock of the first due; an answer that moved nothing restarts it."""
    conf = settings(repo)
    minutes = {None: 0, "stall_minutes": conf.get("stall_minutes", 45), "draft_minutes": conf.get("draft_minutes", 60)}
    for key, val in minutes.items():
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not 0 <= val < float("inf"):
            raise Refused(f"{key} in ceo.toml must be a nonnegative number")
    busy, (by_key, by_name, _) = _draft_busy(repo), _applied_index(repo)
    stems, due = {}, []
    for kind, stem, since, ts, facts in _unfiled(repo, by_name, busy):
        key, words = MOVERS[kind]
        stems.setdefault(stem, {})[kind] = (ts + minutes[key] * 60, since, ts, words.format(**facts), facts)
    for stem, kinds in sorted(stems.items()):
        line, draft = kinds.get("line"), f"drafts/orders/{stem}.md"
        one = {"slug": stem if line else f"draft-{stem}", "state": "unfiled",
               "said": ", and ".join(words for _, _, _, words, _ in kinds.values())}
        if line:
            one["path"] = line[-1]["path"]
        if (kinds.keys() != {"line"} or not busy and (repo / draft).is_file()
                or (repo / ".ceo" / "drafts" / f"{stem}.json").is_file()):
            one.update(draft=draft, name=stem)
        at, since, ts = min(kinds.values(), key=lambda row: row[0])[:3]
        again = minutes["draft_minutes" if "draft" in kinds and not line else "stall_minutes"] * 60
        while done := by_key.pop(identity(one := {**one, "since": since, "last_progress": ts}), None):
            if kinds.keys() == {"request"} and _settled(done[1]):
                at = float("inf")  # answered: a failed request is not asked about twice
                break
            since, ts = datetime.fromtimestamp(done[3], timezone.utc).isoformat(), done[3]
            at = ts + again
        if time.time() > at:
            due.append((ts, one["slug"], one))
    return min(due, key=lambda item: item[:2])[2] if due else ceo_guard.wake(repo, snap)

def redraft(repo, children):
    """Retry the first eligible refused/failed/limit draft request once draft.lock is free and under three tries today."""
    if _draft_busy(repo) or any(kind == "draft" and proc.poll() is None for (kind, _), proc in children.items()):
        return
    req_dir, by_name = repo / ".ceo" / "drafts", _applied_index(repo)[1]
    for name, req, last, counted in _requests(repo, by_name):
        kind, timeout, brief_path = req.get("kind"), req.get("timeout"), (repo / str(req.get("brief"))).resolve()
        if (len(counted) >= 3 or kind not in ("foundation", "frontend", "hard", "clear") or type(timeout) is not int
                or timeout <= 0 or not (brief_path.is_file() and brief_path.is_relative_to(req_dir.resolve()))):
            continue
        draft_path = repo / "drafts" / "orders" / f"{name}.md"
        if os.path.lexists(draft_path) and not (last.get("before") and _file_sha256(draft_path) == last["before"]):
            continue  # edited since that try: a retry would write over it
        if (fd := claim(req_dir / "launch.lock")) is None:
            return
        try:
            cmd = [sys.executable, str(KERNEL), "draft", kind, str(brief_path), name, "--timeout", str(timeout)]
            with open(repo / ".ceo" / "tick.log", "ab") as log:
                children["draft", name] = subprocess.Popen(
                    cmd, cwd=repo, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                    start_new_session=True, pass_fds=(fd,))
        finally:
            os.close(fd)
        return

def _plan_rows(files):
    """{plan: its order rows} for each plan in files that can be read."""
    texts = {n: p for n, p in files.items() if re.fullmatch(r"plans/[^/]+\.md", n) and isinstance(p, str)}
    afters, plans = plan_afters(texts)[1], {}
    for name, text in texts.items():
        with contextlib.suppress(Refused):
            plans[name] = parse_plan(text, afters)["orders"]
    return plans

def repointed(files, family, after):
    """Whether `after` differs from what a plan line of family waits on; a malformed one does: revise_plans refuses it."""
    wanted = set(map(str, after if isinstance(after, list) else [after]))
    own = {m[1] for p in family if (m := re.match(r"orders/([0-9]{3,})-", p))}
    lines = [[row for row in rows if row["path"] in family] for rows in _plan_rows(files).values()]
    return after is not None and any(rows and wanted != {n for row in rows for n in row["after"]} - own for rows in lines)

def stops(spell):
    """Normalize dispatch's optional stop argument (None, one stop dict, or a list/tuple of stops) to a list."""
    return list(spell) if isinstance(spell, (list, tuple)) else [spell] if spell else []

def plan_stop(records):
    """Whether records belong to a plan-line readiness stop (`blocked by cut <n>` or `invalid: <why>`)."""
    return str((records or {}).get("ready.json", {}).get("reason") or "").startswith(STUCK)

def _plan_blocked_or_invalid(files, path):
    """Whether an unstarted order in files is invalid or blocked by a cut prerequisite in a filed plan."""
    if not (files and path in files):
        return False
    try:
        parse_order(files[path])
    except Refused:
        return True
    rows = [row for plan in _plan_rows(files).values() for row in plan]
    uncut = {n[7:].split("-", 1)[0] for n in files if FILED.fullmatch(n) and f"{n[:-3]}.cut" not in files}
    cut = {row["number"] for row in rows if f"{row['path'][:-3]}.cut" in files} - uncut
    before = {n for row in rows if row["path"] == path for n in row["after"]}
    for _ in rows:  # on through what those wait for
        before |= {n for row in rows if row["number"] in before for n in row["after"]}
    return bool(before & cut)

def refuse_ask(records, refused, files=None, path="", stall=None):
    """Refuse an owner ask on a plan-line stop so the decider resolves it itself."""
    if plan_stop(records) or ((stall or {}).get("state") == "ready" and not (records or {}).get("result.json")
                              and _plan_blocked_or_invalid(files, path)):
        raise refused("ask refused: a plan-line stop (`blocked by cut` or `invalid`) stays with the decider; decide with `revise`, `cut`, or `wait`")

def rearm_plan(repo, slug, stall, entry):
    """If slug is a plan-line readiness stop, advance its readiness clock from entry without writing a waiting row."""
    path = repo / ".ceo" / "ready" / f"{slug}.json"
    with open(path.parent.with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = read_json(path)
        if not plan_stop({"ready.json": old}):
            return False
        at_str = entry.get("time") or now("microseconds")
        if (_ts(at_str) or time.time()) > (_ts(old.get("since")) or 0):
            write_json(path, {"since": at_str, "reason": old["reason"]})
    return True
