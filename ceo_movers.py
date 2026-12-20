import ceo_cannot, ceo_guard, ceo_plan_alarm, errno

from ceo_release import *  # Movers for stuck plan lines and stopped drafts: readiness, unfiled stops, retries, aside.

DRAFT_NAME = re.compile(r"[0-9a-z][0-9a-z-]{0,119}")
SINCE = re.compile(r" since commit [^:]+(?=:)")  # a refusal's commit, set aside to compare episodes


def _ts(value):
    """Unix seconds from an ISO timestamp string, or None."""
    if not isinstance(value, str) or not value:
        return None
    with contextlib.suppress(ValueError, TypeError, OverflowError, OSError):
        return datetime.fromisoformat(value).timestamp()
    return None


def _is_refused(entry):
    why = str(entry.get("reason") or "")
    return why.startswith((REFUSED + ":", UNAPPLIED + ":"))


def _counted_try(entry):
    """Whether a draft try counts toward the three-a-day cap: limit, failed, or a refusal outside floors and lock."""
    if not isinstance(entry, dict):
        return False
    ended, why = entry.get("ended"), str(entry.get("why") or "")
    if ended in ("limit", "failed"):
        return True
    if ended == "refused":
        return not (FLOOR.match(why) or "another drafter is already running" in why)
    return False


def _file_sha256(path):
    """SHA-256 hex digest of path's bytes when it is a readable file, else None."""
    with contextlib.suppress(OSError):
        if path.is_file():
            return hashlib.sha256(path.read_bytes()).hexdigest()
    return None


def _applied_index(repo):
    """(by_key, by_name, by_draft) for every applied decision under .ceo/decisions/."""
    by_key, by_name, by_draft = {}, {}, {}
    folder = repo / ".ceo" / "decisions"
    if not folder.is_dir():
        return by_key, by_name, by_draft
    for path in sorted(folder.glob("*/applied.json")):
        entry = read_json(path, None)
        if entry is None:
            continue
        stall = read_json(path.with_name("stall.json"))
        if not stall and isinstance(entry.get("stop"), dict):
            stall = entry["stop"]
        ts = _ts(entry.get("time"))
        if ts is None:
            with contextlib.suppress(OSError):
                ts = path.stat().st_mtime
        if ts is None:
            continue
        iso = entry["time"] if _ts(entry.get("time")) is not None else datetime.fromtimestamp(ts, timezone.utc).isoformat()
        by_key[path.parent.name] = (entry, stall, iso, ts)
        name = stall.get("name")
        if isinstance(name, str) and name:
            by_name.setdefault(name, []).append((path.parent.name, entry, stall, ts))
        draft = stall.get("draft")
        if not (isinstance(draft, str) and draft) and isinstance(name, str) and name:
            draft = f"drafts/orders/{name}.md"
        if isinstance(draft, str) and draft and not path.with_name("aside.json").exists():
            by_draft.setdefault(draft, []).append((path.parent.name, entry, stall, ts))
    return by_key, by_name, by_draft


def _is_disk_draft_decision(repo, key, stall):
    """Whether decision key judged an existing disk draft rather than a missing/failed draft request."""
    if str(stall.get("said") or "").endswith(" is unfiled"):
        return True
    folder = repo / ".ceo" / "decisions" / key
    if (folder / "aside.json").exists():
        return True
    quoted = read_json(folder / "draft.json", None)
    return isinstance(quoted, dict) and isinstance(quoted.get("sha256"), str) and bool(quoted["sha256"])


def _resolved_after(repo, records, after_ts):
    """Whether records holds a non-refused `file` decision for a missing/failed draft applied at or after after_ts."""
    return any(entry.get("decision") == "file" and not _is_refused(entry) and ts >= after_ts
               and not _is_disk_draft_decision(repo, key, stall)
               for key, entry, stall, ts in records if stall.get("state") == "unfiled")


def stuck(repo, snapshot, decision):
    """{slug: reason} for open, unstarted orders that cannot start, while tracking missing plan lines."""
    orders = snapshot["orders"]
    started = plan_states(orders, order_families(orders))[3]  # by its own rounds: a namesake's merge ends none of them
    found, missing = {}, {}

    def open_unstarted(path):
        return path in orders and not started[path] and not orders[path]["phase"] and not orders[path]["cut"]

    for key, state in sorted(decision["states"].items()):
        plan_name, path = key
        target = decision["targets"][key]
        if state.startswith(("blocked by cut ", "invalid: ")) and open_unstarted(target):
            found.setdefault(slugify(Path(target).stem), state)
        if state == "not in orders/" or (path not in orders and state.startswith("blocked by cut ")):
            missing.setdefault(Path(path).stem, (path, plan_name))
    for path in decision["invalid"]:
        if open_unstarted(path):
            found.setdefault(slugify(Path(path).stem), f"invalid: {orders[path]['invalid']}")

    found = {**ceo_cannot.held(snapshot, open_unstarted), **found}  # every other start refusal: its clock too
    folder = repo / ".ceo" / "unfiled"
    if missing:
        folder.mkdir(parents=True, exist_ok=True)
        for slug, (path, plan_name) in sorted(missing.items()):
            record_path = folder / f"{slug}.json"
            old = read_json(record_path)
            if not (old.get("since") and old.get("path") == path and old.get("plan") == plan_name):
                write_json(record_path, {"since": old.get("since") or now(), "path": path, "plan": plan_name})
    if folder.is_dir():
        for record_path in folder.glob("*.json"):
            if record_path.stem not in missing:
                record_path.unlink(missing_ok=True)
    return found


def _publish_aside(staged, folder, stem, tag, data=None):
    """Publish staged into folder as the first free <stem>.<tag>[-<n>].md without overwriting any existing entry."""
    n = 1
    while True:
        dest = folder / (f"{stem}.{tag}.md" if n == 1 else f"{stem}.{tag}-{n}.md")
        n += 1
        if os.path.lexists(dest):
            continue
        try:
            os.link(staged, dest)
            return dest
        except FileExistsError:
            continue
        except OSError as err:
            if err.errno not in (errno.EXDEV, errno.EPERM, errno.EOPNOTSUPP, errno.EMLINK):
                raise
        if data is None:
            data = staged.read_bytes()
        try:
            fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        return dest


def _move_aside(src, folder, stem, tag):
    """Move src into folder as <stem>.<tag>.md (or -2, -3, ...) without overwriting or sharing an inode with src."""
    folder.mkdir(parents=True, exist_ok=True)
    st = os.lstat(src)
    copy_only = stat.S_ISLNK(st.st_mode) or st.st_nlink > 1
    away = Path(tempfile.mkdtemp(prefix=f".{stem}.{tag}.", dir=folder))
    staged = away / src.name
    moved, published, keep_away, data = False, False, False, None
    try:
        if not copy_only:
            try:
                os.replace(src, staged)
                moved = True
            except OSError as err:
                if err.errno != errno.EXDEV:
                    raise
        if not moved:
            data = src.read_bytes()
            with open(staged, "wb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
        dest = _publish_aside(staged, folder, stem, tag, data)
        published = True
        if not moved:
            try:
                cur = os.lstat(src)
            except FileNotFoundError:
                cur = None
            same = (cur is not None and os.path.samestat(cur, st)
                    and cur.st_mtime_ns == st.st_mtime_ns and cur.st_size == st.st_size)
            if same and not stat.S_ISLNK(st.st_mode):
                try:
                    same = src.read_bytes() == data
                except OSError:
                    same = False
            if same:
                try:
                    src.unlink()
                except FileNotFoundError:
                    pass
                except BaseException:
                    dest.unlink(missing_ok=True)
                    raise
        return dest
    except BaseException:
        if moved and not published and os.path.lexists(staged):
            restored = False
            try:
                os.link(staged, src)
                restored = True
            except OSError:
                if not os.path.lexists(src):
                    with contextlib.suppress(OSError):
                        os.replace(staged, src)
                        restored = True
            if not restored:
                keep_away = True
        raise
    finally:
        if not keep_away:
            with contextlib.suppress(OSError):
                staged.unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                away.rmdir()


def _try_began(entry):
    """Unix seconds when a draft try began (its `started` timestamp when recorded, else its `at` timestamp)."""
    started = _ts(entry.get("started"))
    return started if started is not None else (_ts(entry.get("at")) or 0)


def _finished_after(repo, stem, after_ts):
    """Whether .ceo/drafts/<stem>.json recorded a finished draft that began strictly after after_ts."""
    tries = read_json(repo / ".ceo" / "drafts" / f"{stem}.json").get("tries")
    return isinstance(tries, list) and any(
        isinstance(t, dict) and t.get("ended") == "finished" and _try_began(t) > after_ts
        for t in tries)


def _aside_matches(repo, key, ts, mtime, raw_sha, stem):
    """Whether the draft on disk (mtime, raw_sha) is still the version judged by decision key at ts."""
    if _finished_after(repo, stem, ts):
        return False
    quoted = read_json(repo / ".ceo" / "decisions" / key / "draft.json", None)
    if isinstance(quoted, dict) and "sha256" in quoted:
        return isinstance(quoted["sha256"], str) and quoted["sha256"] == raw_sha
    return ts >= mtime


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
    if not drafts_dir.is_dir():
        return
    targets = [drafts_dir / f"{only}.md"] if only else sorted(drafts_dir.glob("*.md"))
    files = [p for p in targets if p.is_file()]
    if not files:
        return
    _, _, by_draft = _applied_index(repo)
    for draft_path in files:
        rel = f"drafts/orders/{draft_path.name}"
        applied = by_draft.get(rel)
        if not applied:
            continue
        try:
            with open(draft_path, "rb") as src:
                mtime = os.fstat(src.fileno()).st_mtime
                raw_sha = hashlib.sha256(src.read()).hexdigest()
            filing = [(ts, key, entry) for key, entry, stall, ts in applied if stall.get("state") == "unfiled"
                      and entry.get("decision") == "file" and not _is_refused(entry)]
            valid = [one for one in filing if _aside_matches(repo, one[1], one[0], mtime, raw_sha, draft_path.stem)]
            if not filing or git("ls-files", "--error-unmatch", "--", rel, cwd=repo).returncode == 0:
                continue
            for one in filing:
                if one not in valid:
                    _keep_quoted(repo, *one[1:], draft_path.stem)
            if not valid:
                continue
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
    drafts_dir = repo / "drafts" / "orders"
    if not drafts_dir.is_dir() or not (repo / ".ceo" / "decisions").is_dir() or _draft_busy(repo):
        return
    if not any(p.is_file() for p in drafts_dir.glob("*.md")):
        return
    lock = claim(repo / ".ceo" / "draft.lock")
    if lock is None:
        return
    try:
        aside_locked(repo)
    finally:
        os.close(lock)


def broken(repo, *read):
    """A wake for each plan that cannot be read, which holds every order it lists: each episode of its refusal is told
    once as an event, and the decider is woken from that event, once, to repair it (bug 235: it sat in STATUS.md alone).
    A plan that reads again, or is gone, ends its episode with an event, so the same refusal later is a new one.
    read: the main the tick's pass held orders from (origin's fetched, else None: the folder); unpassed, origin's."""
    plans = plan_snapshot(repo, source := (*read, rev(repo, "refs/remotes/origin/main") or None)[0])["plans"]
    head = source or rev(repo, "HEAD")  # the main this pass read: origin's, else the folder's own
    folder = ceo_plan_alarm.upgrade(repo)  # one record per refused plan: its refusal, its commit, main last read
    told = {}  # each plan's latest event, in the order written: its open refusal (its commit set aside), or its end
    for one in events(repo)[0]:
        if one.get("event") in ("plan", "plan refused") and isinstance(one.get("slug"), str):
            said = str(one.get("sentence"))
            told[one["slug"]] = {**one, "said": said, "sentence": SINCE.sub("", said, count=1)}
    found, refused = [], {}
    for name, plan in sorted(plans.items()):
        if plan.get("error"):
            refused[slugify(Path(name).stem)] = (name, plan["error"], " ".join(
                f"`{name}` cannot be read: {plan['error']}, so no order it lists can start".split()))
    for slug, one in told.items():
        if slug not in refused and str(one.get("sentence")).endswith(", so no order it lists can start"):
            event(repo, "plan", slug, f"The plan {slug} reads again or is gone: its orders are no longer held by it")
    for old in folder.glob("*.json") if folder.is_dir() else ():
        if old.stem not in refused:
            old.unlink(missing_ok=True)
    for slug, (name, error, said) in sorted(refused.items()):
        record = read_json(seen := folder / f"{slug}.json")
        if (last := told.get(slug, {})).get("sentence") == said and mended(repo, name, record.get("read"), head, source):
            event(repo, "plan", slug, f"The plan {slug} read again on main between two passes: its orders were freed")
            last = {}  # repaired and refused again before this pass saw it: a new episode
        if last.get("sentence") != said or not isinstance(last.get("time"), str):  # bug 236: since which commit
            sha = head and ceo_plan_alarm.culprit(repo, head, name, plan_at_once(repo), None if source else error)
            said = said.replace(" cannot be read:", f" cannot be read since commit {sha or '(not committed)'}:", 1)
            event(repo, "plan refused", slug, said, at=(last := {"time": now("microseconds")})["time"])
            record = {"plan": name, "error": error, "commit": sha}
        else:
            said = last["said"]
        if record.get("read") != head:
            folder.mkdir(parents=True, exist_ok=True)
            write_json(seen, {**record, "read": head})
        with contextlib.suppress(ValueError, TypeError, OverflowError):
            at = datetime.fromisoformat(last["time"]).timestamp()
            found.append({"slug": f"plan-{slug}", "state": "idle", "since": last["time"],
                          "last_progress": at, "plan": name, "said": said})
    return found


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
        if name not in files:
            return True
        texts = {path: io.StringIO(blob.decode("utf-8", "surrogateescape"), newline=None).read()
                 for path, blob in files.items() if blob is not None and re.fullmatch(r"plans/[^/]+\.md", path)}
        with contextlib.suppress(Refused):
            parse_plan(texts[name], plan_afters(texts)[1], plan_at_once(repo))
            return True
    return False


def stop(repo):
    """The oldest due unfiled stop (missing plan line, valid draft, or thrice-failed draft request), else the guard's
    oldest stop past its row's deadline, which wakes dispatch (the tick calls it while a stop is pending), else None."""
    conf = settings(repo)
    stall_mins, draft_mins = conf.get("stall_minutes", 45), conf.get("draft_minutes", 60)
    for key, val in (("stall_minutes", stall_mins), ("draft_minutes", draft_mins)):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not 0 <= val < float("inf"):
            raise Refused(f"{key} in ceo.toml must be a nonnegative number")
    at, today = time.time(), now()[:10]
    draft_busy = _draft_busy(repo)
    by_key, by_name, _ = _applied_index(repo)

    lines, disk_drafts, failed_reqs = {}, {}, {}
    unfiled_dir = repo / ".ceo" / "unfiled"
    for rec_path in sorted(unfiled_dir.glob("*.json")) if unfiled_dir.is_dir() else ():
        rec = read_json(rec_path)
        path, plan_name, since_str = rec.get("path"), rec.get("plan"), rec.get("since")
        since_ts = _ts(since_str)
        if not (isinstance(path, str) and path and isinstance(plan_name, str) and since_ts is not None):
            continue
        if (repo / path).is_file() or (repo / path).with_suffix(".cut").is_file():
            continue
        lines[rec_path.stem] = (since_str, since_ts, path, plan_name)

    drafts_dir = repo / "drafts" / "orders"
    if not draft_busy and drafts_dir.is_dir():
        for draft_path in sorted(drafts_dir.glob("*.md")):
            if not draft_path.is_file():
                continue
            with contextlib.suppress(OSError, UnicodeError, Refused):
                text = draft_path.read_text(encoding="utf-8")
                parse_order(text)
                mtime = draft_path.stat().st_mtime
                iso = datetime.fromtimestamp(mtime, timezone.utc).isoformat()
                disk_drafts[draft_path.stem] = (iso, mtime, f"drafts/orders/{draft_path.name}")

    req_dir = repo / ".ceo" / "drafts"
    if req_dir.is_dir():
        for req_path in sorted(req_dir.glob("*.json")):
            stem = req_path.stem
            if not DRAFT_NAME.fullmatch(stem) or (repo / "drafts" / "orders" / f"{stem}.md").exists():
                continue
            tries = read_json(req_path).get("tries")
            if not (isinstance(tries, list) and tries and isinstance(tries[-1], dict)):
                continue
            if tries[-1].get("ended") == "finished":
                continue
            counted = [t for t in tries if isinstance(t, dict) and str(t.get("at", ""))[:10] == today and _counted_try(t)]
            if len(counted) < 3:
                continue
            last_str = counted[-1].get("at")
            last_ts = _ts(last_str)
            if last_ts is None:
                continue
            if _resolved_after(repo, by_name.get(stem, ()), last_ts):
                continue
            failed_reqs[stem] = (last_str, last_ts)

    due = []
    for stem in sorted(set(lines) | set(disk_drafts) | set(failed_reqs)):
        line, disk_draft, failed_req = lines.get(stem), disk_drafts.get(stem), failed_reqs.get(stem)
        slug = stem if line else f"draft-{stem}"
        extra = {}
        if line:
            extra["path"] = line[2]
        has_draft_file = not draft_busy and (repo / "drafts" / "orders" / f"{stem}.md").is_file()
        has_req = (repo / ".ceo" / "drafts" / f"{stem}.json").is_file()
        if disk_draft or failed_req or (line and (has_draft_file or has_req)):
            extra["draft"] = f"drafts/orders/{stem}.md"
            extra["name"] = stem

        if line and disk_draft:
            said = f"`{line[3]}` lists `{line[2]}`, which is not in orders/, and `{disk_draft[2]}` is unfiled"
        elif line and failed_req:
            said = f"`{line[3]}` lists `{line[2]}`, which is not in orders/, and drafting `{stem}` ended three times today without a draft"
        elif line:
            said = f"`{line[3]}` lists `{line[2]}`, which is not in orders/"
        elif disk_draft:
            said = f"`{disk_draft[2]}` is unfiled"
        else:
            said = f"drafting `{stem}` ended three times today without a draft"

        options = []
        if line:
            options.append((line[1] + stall_mins * 60, line[0], line[1], stall_mins * 60, False))
        if disk_draft:
            options.append((disk_draft[1] + draft_mins * 60, disk_draft[0], disk_draft[1], draft_mins * 60, False))
        if failed_req:
            options.append((failed_req[1], failed_req[0], failed_req[1], 0, True))
        _, cur_since, cur_ts, cur_wait, immediate = min(options, key=lambda item: item[0])

        seen_keys, candidate = set(), None
        while True:
            candidate = {"slug": slug, "state": "unfiled", "since": cur_since, "last_progress": cur_ts,
                         "said": said, **extra}
            key = identity(candidate)
            if key in seen_keys or key not in by_key:
                break
            seen_keys.add(key)
            entry, _, app_iso, app_ts = by_key[key]
            if not line and not disk_draft and entry.get("decision") == "file" and not _is_refused(entry):
                candidate = None
                break
            cur_since, cur_ts, immediate = app_iso, app_ts, False
            cur_wait = stall_mins * 60 if line else draft_mins * 60 if disk_draft else stall_mins * 60

        if candidate is None:
            continue
        if (at >= cur_ts) if immediate else (at - cur_ts > cur_wait):
            due.append((cur_ts, slug, candidate))

    return min(due, key=lambda item: (item[0], item[1]))[2] if due else ceo_guard.wake(repo)


def redraft(repo, children):
    """Retry the first eligible refused/failed/limit draft request once draft.lock is free and under three tries today."""
    if _draft_busy(repo):
        return
    if any(kind == "draft" and proc.poll() is None for (kind, _), proc in children.items()):
        return
    req_dir = repo / ".ceo" / "drafts"
    if not req_dir.is_dir():
        return
    today = now()[:10]
    _, by_name, _ = _applied_index(repo)
    drafts_root = req_dir.resolve()
    for req_path in sorted(req_dir.glob("*.json")):
        name = req_path.stem
        if not DRAFT_NAME.fullmatch(name):
            continue
        if (proc := children.get(("draft", name))) and proc.poll() is None:
            continue
        req = read_json(req_path)
        kind, brief_rel, timeout, tries = req.get("kind"), req.get("brief"), req.get("timeout"), req.get("tries")
        if (kind not in ("foundation", "frontend", "hard", "clear") or not isinstance(brief_rel, str)
                or type(timeout) is not int or timeout <= 0
                or not (isinstance(tries, list) and tries and isinstance(tries[-1], dict))):
            continue
        if tries[-1].get("ended") not in ("refused", "limit", "failed"):
            continue
        draft_path = repo / "drafts" / "orders" / f"{name}.md"
        if os.path.lexists(draft_path):
            before = tries[-1].get("before")
            if not (isinstance(before, str) and before and _file_sha256(draft_path) == before):
                continue
        last_ts = _ts(tries[-1].get("at"))
        if last_ts is not None and _resolved_after(repo, by_name.get(name, ()), last_ts):
            continue
        counted = sum(1 for t in tries if isinstance(t, dict) and str(t.get("at", ""))[:10] == today and _counted_try(t))
        if counted >= 3:
            continue
        brief_path = (repo / brief_rel).resolve()
        if not (brief_path.is_file() and brief_path.is_relative_to(drafts_root)):
            continue
        fd = claim(req_dir / "launch.lock")
        if fd is None:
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


def check_after(after):
    """Validate optional revise `after` list of three-digit order numbers; return deduplicated list or None."""
    if after is None:
        return None
    if not isinstance(after, list) or any(not isinstance(n, str) or not re.fullmatch(r"[0-9]{3}", n) for n in after):
        raise Refused("`after` must be a list of three-digit order numbers")
    return list(dict.fromkeys(after))


def repointed(files, family, after):
    """Whether `after` differs from at least one plan line's inherited outside afters for family."""
    checked = check_after(after)
    if checked is None:
        return False
    raw = {n: p for n, p in files.items() if re.fullmatch(r"plans/[^/]+\.md", n)}
    before = plan_afters(raw)[1]
    plans = {}
    for name, plan in raw.items():
        with contextlib.suppress(Refused):
            plans[name] = parse_plan(plan, before)["orders"]
    replaced = {row["number"] for rows in plans.values() for row in rows if row["path"] in family}
    if replaced:
        replaced |= {m[1] for p in family if (m := re.match(r"orders/([0-9]{3})-", p))}
    want = set(checked)
    for rows in plans.values():
        if fam := [r for r in rows if r["path"] in family]:
            ext = {a for r in fam for a in r["after"] if a not in replaced}
            if want != ext:
                return True
    return False


def stops(spell):
    """Normalize dispatch's optional stop argument (None, one stop dict, or a list/tuple of stops) to a list."""
    if not spell:
        return []
    return list(spell) if isinstance(spell, (list, tuple)) else [spell]


def plan_stop(records):
    """Whether records belong to a plan-line readiness stop (`blocked by cut <n>` or `invalid: <why>`)."""
    return str((records or {}).get("ready.json", {}).get("reason") or "").startswith(("blocked by cut ", "invalid: "))


def _plan_blocked_or_invalid(files, path):
    """Whether an unstarted order in files is invalid or blocked by a cut prerequisite in a filed plan."""
    if not (files and path in files):
        return False
    try:
        parse_order(files[path])
    except Refused:
        return True
    raw = {n: p for n, p in files.items() if re.fullmatch(r"plans/[^/]+\.md", n) and isinstance(p, str)}
    if not raw:
        return False
    cuts = {f"{n[:-4]}.md" for n in files if re.fullmatch(r"orders/[^/]+\.cut", n)}
    if not cuts:
        return False
    uncut_nums = {n[7:].split("-", 1)[0] for n in files if FILED.fullmatch(n) and f"{n[:-3]}.cut" not in files}
    cuts = {p for p in cuts if p[7:].split("-", 1)[0] not in uncut_nums}
    if not cuts:
        return False
    before = plan_afters(raw)[1]
    graph, rows_by_num = {}, {}
    for plan in raw.values():
        with contextlib.suppress(Refused):
            for one in parse_plan(plan, before)["orders"]:
                graph.setdefault(one["number"], set()).update(one["after"])
                rows_by_num.setdefault(one["number"], set()).add(one["path"])
    for plan in raw.values():
        with contextlib.suppress(Refused):
            for one in parse_plan(plan, before)["orders"]:
                if one["path"] != path:
                    continue
                seen, stack = set(), list(one["after"])
                while stack:
                    if (num := stack.pop()) in seen:
                        continue
                    seen.add(num)
                    if rows_by_num.get(num, set()) & cuts:
                        return True
                    stack.extend(graph.get(num, ()))
    return False


def refuse_ask(records, refused, files=None, path="", stall=None):
    """Refuse an owner ask on a plan-line stop so the decider resolves it itself."""
    if plan_stop(records) or ((stall or {}).get("state") == "ready" and not (records or {}).get("result.json")
                              and _plan_blocked_or_invalid(files, path)):
        raise refused("ask refused: a plan-line stop (`blocked by cut` or `invalid`) stays with the decider; decide with `revise`, `cut`, or `wait`")


def rearm_plan(repo, slug, stall, entry):
    """If slug is a plan-line readiness stop, advance its readiness clock from entry without writing a waiting row."""
    folder = repo / ".ceo" / "ready"
    path = folder / f"{slug}.json"
    if not path.is_file():
        return False
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder.with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = read_json(path)
        if not str(old.get("reason") or "").startswith(("blocked by cut ", "invalid: ")):
            return False
        at_str = entry.get("time") or now("microseconds")
        at_ts = _ts(at_str) or time.time()
        old_ts = _ts(old.get("since")) or 0
        if at_ts > old_ts:
            write_json(path, {"since": at_str, "reason": old["reason"]})
    return True
