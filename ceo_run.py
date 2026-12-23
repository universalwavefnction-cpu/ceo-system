from ceo_review import *  # A worker's run: started and watched; settled after a cut.
from ceo_draft import init_model
import ceo_scope as _ceo_scope
# The owner's words, told to a worker after the order text when its run starts from kept work.
RESUMED = "Earlier work on this order was cut off; your branch starts from it. Read git log and git status first."
def built_by(path, text):
    """The model that really built: one clean line from path, else the first stream-json init's model in text, else None."""
    with contextlib.suppress(OSError, ValueError):
        if path and Path(path).is_file() and Path(path).stat().st_size <= 4096:
            line = re.sub(r"\r?\n\Z", "", Path(path).read_bytes().decode("utf-8"))
            if 1 <= len(line) <= 100 and (got := line.strip()) and all(ord(c) >= 32 and not 127 <= ord(c) < 160 and c not in "\u2028\u2029" for c in line): return got
    return init_model(text)
def parent_reading(repo, keep=(), base=None, hold=None):
    """The one reading of a dependent's parent, at the decision to start, the run's start and the rebuild pass: origin's main
    fetched now, or base, the main its caller just fetched, its orders and records read under .ceo/shared.lock, which the door
    holds as it marks a yes tried or a piece merged; hold, that lock as the caller opened it, stays held until the caller
    closes it. A cut in the folder counts. f(order, head carried): parent_state(), or ("landed", None); None: main unread."""
    ref = "refs/remotes/origin/main" if origin(repo) else "refs/heads/main"
    if not base and (origin(repo) and not main_fetched(repo, *keep) or not (base := rev(repo, ref))): return None
    with contextlib.nullcontext(hold) if hold else open(repo / ".ceo" / "shared.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        orders = order_snapshot(repo, base)
    families = order_families(orders)
    return lambda order, head=None: ("landed", None) if head and on(repo, head, base) else parent_state(orders, families, order)
def run(args, told):
    order, raw, title, done_when, repo, slug, wt, run_dir = prepare(args.order, args.source)
    if not FILED.fullmatch(order.relative_to(repo).as_posix()):  # where a file lives is its only authority
        raise Refused(f"{order.relative_to(repo)} is not filed: only an order in orders/ runs, never a draft")
    if not order_active(repo, slug, args.source) or (repo / order.relative_to(repo)).with_suffix(".cut").exists():
        raise Refused("this order family is finished or has a later order")
    if why := round_reason(repo, raw.decode("utf-8"), order.relative_to(repo).as_posix(), source=args.source):
        raise Refused(why)
    register(repo)
    text = raw.decode("utf-8")
    named, routed_from = parse_order(text)[2], (getattr(args, "routed", None) or "").strip()
    if routed_from and not named:
        raise Refused("an order without a Worker cannot be routed")
    # The tick's choice is where its [else] chain picks up: a vendor that ran dry since passes the start along.
    worker, chosen = admit_worker(repo, text, args.worker if args.worker is not None else default_worker(repo),
                                  start=routed_from or None)
    if named: crew_of(settings(repo), chosen or named, worker)  # its reviewer, of the builder that will build
    routed = f"{named} -> {chosen}" if chosen else None
    cmd, env = clean(repo, worker)  # a ceo.toml that cannot be read refuses before anything exists
    started = now()
    share = draw(repo, "run", slug)  # the worker keeps this share if its controller dies
    locks = repo / ".ceo" / "locks"
    # Held from before anything exists until the last process of the run is gone, even when ceo.py
    # itself is killed: while it is held, recovery leaves the run alone.
    lock = claim(locks / f"{slug}.run")
    if lock is None:
        raise Refused("a process of this order's run is still alive")
    (locks / f"{slug}.cut").unlink(missing_ok=True); sign(lock)
    # A run whose worker met an api error runs again in its worktree; any other has run before.
    again = (last := read_json(run_dir / "result.json")).get("state") == "retry"
    if why := ran_before(repo, slug):
        raise Refused(why)
    # From the newest branch that keeps the work of a run of this order cut off, else from origin's
    # main as last seen, so that its pull request holds no unpushed commit of the owner's.
    found = cuts(repo, slug)
    resumed = f"order/{slug}-cut-{found[-1]}" if found else None
    parent = getattr(args, "carries", None)  # the run whose yes it starts on: its parent read again once admitted, by the order that run's record holds,
    with open(repo / ".ceo" / "shared.lock", "a") if parent else contextlib.nullcontext() as hold:  # under the lock held until its worktree exists:
        state, carried = ((reading := parent_reading(repo, (lock,), hold=hold)) and reading(read_json(repo / ".ceo" / "runs" / parent / "result.json").get("order")) or ("unread", None)) if parent else ("yes", None)
        if state != "yes": raise Refused(f"the run it starts on, {parent}, holds no CEO's yes now: its order merged, was cut or waits, or origin's main cannot be read")  # a yes spent meanwhile stops it
        previous = read_json(locks / f"{slug}.json")  # a resumed run carries what its kept branch holds, a retried one what it carried
        carried = last.get("carries") if again else next((one for one in (carried, previous.get("carries")) if one and not git(
            "merge-base", "--is-ancestor", one["head"], f"refs/heads/{resumed}", cwd=repo).returncode), None) if resumed else carried
        base = (rev(repo, f"refs/heads/{resumed}") if resumed else carried["head"] if carried else rev(repo, args.source) if args.source else rev(repo, "refs/remotes/origin/main") or rev(repo, "HEAD"))
        first = not (again or resumed or re.search(r"^REPLACES:", raw.decode("utf-8").split("\n## ", 1)[0], re.M))
        if again: base = previous.get("base") or base  # retried in its worktree, which began at that base, not main
        # What recovery needs if this process dies: the test as it ran, where to look for the living,
        # and where the run began, to tell whether its worker left any work.
        meta = {"order": str(order.relative_to(repo)), "title": title, "started": started, "boot": boot(), "done_when": done_when, "groups": [], "base": base,
                "retries": last.get("retries") or previous.get("retries") or [], "resumed_from": resumed, "source": args.source, **({"carries": carried} if carried else {}), **({"routed": routed} if routed else {})}
        if previous.get("dry_run") and (again or first and previous.get("cleared") and previous.get("base") == base
                                        and previous["dry_run"].get("base") == base and previous.get("done_when") == done_when):
            meta["dry_run"] = previous["dry_run"]
        env = node_env(repo, wt if again and wt.is_dir() else base, env)
        if first and os.environ.get("VIRTUAL_ENV") and ("dry_run" not in meta or meta["dry_run"]["exit_code"] is None and not meta["dry_run"].get("copy_failed")):
            node_env(repo, base, dry_environment(repo))
        write_json(locks / f"{slug}.json", meta)
        def started_group(group):
            meta["groups"].append(group)
            write_json(locks / f"{slug}.json", meta)
        if not again or not wt.is_dir():  # a retry whose worktree is gone (records moved to a new host) makes it again, bug 188
            if again: git("worktree", "prune", cwd=repo)  # its stale entry would bar the branch
            # --no-track: no upstream, whose write to .git/config two runs starting at once race for.
            made = worktree(repo, wt, f"order/{slug}", lock=lock) if again and rev(repo, f"refs/heads/order/{slug}") else worktree(repo, wt, base, "--no-track", "-b", f"order/{slug}", lock=lock)
            if made.returncode: raise Refused(f"git could not create the worktree: {made.stderr.strip()}")
    run_dir.mkdir(parents=True, exist_ok=True)
    log_path, who = run_dir / "worker.log", run_dir / "built-by"
    # Paths are repo-relative so a recorded run compares across machines.
    result = {"order": str(order.relative_to(repo)), "title": title, "state": "blocked", "reason": "",
              "worker": worker, "worker_exit": None, "survivors": [], "done_when_exit": None, "done_when_runs": [],
              "head": None, "worktree": str(wt.relative_to(repo)), "started": started, "ended": None, "log": str(log_path.relative_to(repo)),
              "retries": [*meta["retries"]], "resumed_from": resumed, "source": args.source,
              **({"carries": carried} if carried else {}), **({"routed": routed} if routed else {})}
    if "dry_run" in meta:
        result["dry_run"] = meta["dry_run"]
    bounded, why, cannot = {"keep": tuple(fd for fd in (lock, share) if fd is not None), "started": started_group}, "", ""
    signal.signal(signal.SIGTERM, on_sigterm)
    try:
        with open(log_path, "a+b", buffering=0) as log:
            if first:
                # Old records did not distinguish a failed clone from an unfinished check; check again.
                if "dry_run" not in meta or (meta["dry_run"]["exit_code"] is None
                                            and not meta["dry_run"].get("copy_failed")):
                    meta["dry_run"] = dry_run(repo, slug, base, done_when, log, args.timeout, result["survivors"], lock, carries=carried, **bounded)
                    write_json(locks / f"{slug}.json", meta)
                else:
                    mark(log, f"done-when: reusing its recorded dry run on {base}")
                result["dry_run"] = meta["dry_run"]
                before = result["dry_run"]["exit_code"]
                if before is None and not result["dry_run"].get("copy_failed"):
                    result["reason"] = f"its done-when on {base} did not finish: no failing exit was observed"
                    return result
            else:
                mark(log, "done-when, before the worker: it must fail")
                before = run_bounded(["bash", "-c", _ceo_scope.scope_block(done_when)], wt, log, args.timeout, result["survivors"],
                                     env=_ceo_scope.carried_env(wt, carried, check_environment({**os.environ, **({"PATH": env["PATH"]} if "PATH" in env else {})})), **bounded)
            if before == 0 and not again:  # once it failed, work it holds is work done, not nothing
                result["done_when_exit"] = 0
                if first:
                    result["reason"] = result["attention"] = f"its done-when already passes on {base}: it proves nothing"
                else:
                    result["reason"] = "the done-when block already passes, so the order has nothing to prove"
                return result
            if worker is None:
                result["reason"] = f"the worker could not start: {NO_WORKER}"
            else:
                if routed:
                    mark(log, f"routed: {routed}")
                mark(log, f"worker starts: {worker}")
                # Recovery judges the worktree only once this is recorded: before it, no work was done.
                meta["worker"] = worker
                write_json(locks / f"{slug}.json", meta)
                refused(order, "")  # its worker begins: the reason its order did not start goes
                told += lessons_page(repo, base) + shelf()  # the page as its branch starts from it, then the shared shelf
                brief = raw + f"\n{RESUMED}\n".encode() * bool(resumed) + ENDING
                event(repo, "started", slug, f"{title}: a worker is building it: {worker}.")
                who.unlink(missing_ok=True)
                since, began, before = log.tell(), time.monotonic(), traces(wt)
                try:
                    result["worker_exit"] = run_bounded(cmd, wt, log, args.timeout, result["survivors"], stdin=told + brief,
                                                        env=_ceo_scope.carried_env(wt, carried, {**env, "CEO_BUILT_BY": str(who)}), **bounded)
                    if result["worker_exit"] is None:
                        result["reason"] = f"the worker ran past the {args.timeout}s wall clock: {LIMIT}"
                    log.seek(since)  # its answer: its last stream-json result's text, however spaced, else its plain lines
                    said = worker_said(out := log.read().decode("utf-8", "replace"), True, ends := [])
                    result["built_by"] = built_by(who, out)
                    end = ends[-1] if ends else {}
                    failed = end.get("terminal_reason") == "api_error"  # an api error's text is no answer
                    said = [] if failed else str(end.get("result") or "").splitlines() if ends else said
                    cannot = next((" ".join(hit[1].split()) for line in said if (hit := UNPASSABLE.match(line))), "")
                    changed = traces(wt) != before
                    why = api_error(log, since, began, result["worker_exit"], changed or bool(cannot))
                    why = why or (" ".join(str(end.get("result") or "api_error").split()) if failed else "")
                    if changed and not why and result["worker_exit"] is not None:  # Cannot pass alone stands in for none
                        keep_answer(repo, worker)
                except OSError as err:
                    result["reason"] = f"the worker could not start: {err}"
            completion_checks(repo, done_when, [(wt, log, result)], args.timeout, result["survivors"], carries=carried, **bounded)
        if not result["reason"]:
            result["state"] = ("done" if result["done_when_exit"] == 0 and not result["uncommitted"] else "failed")
            if result["uncommitted"]:
                result["reason"] = "the worker left uncommitted changes or its git status could not be read"
            if result["done_when_exit"] != 0 and why:  # failing after an api error is no verdict
                result["reason"] = retry(result, "state", "worker", why)
            elif result["state"] == "failed" and not result["reason"] and cannot:
                result["reason"] = result["attention"] = (f"{WRITTEN_WRONG} its worker says its done-when "
                                                          f"cannot pass: {cannot}")
        return result
    except Stopped:
        # An interruption, never a result: the next tick settles the run as it settles a kill.
        result = None
        raise
    except BaseException as err:
        result["reason"] = f"ceo.py itself stopped: {err!r}"
        raise
    finally:
        if result is not None:
            head = git("rev-parse", "HEAD", cwd=wt)
            result["head"] = head.stdout.strip() if head.returncode == 0 else None
            if result["state"] == "done":
                ensure_pr(repo, slug, result)
            result["ended"] = now()
            edit_record(run_dir / "result.json", lambda _: result)
            # An api error is no result, as a review's is no verdict.
            if result["state"] != "retry":
                if routed:
                    event(repo, "routed", slug, f"{title}: routed {routed}.")
                event(repo, result["state"], slug, f"{title}: " + {"done": "built, and its test passes.",
                    "failed": result["reason"] or "its test does not pass."}.get(result["state"], f"blocked: {result['reason'].rstrip('.')}."))
def recover(repo, timeout):
    """Settle every run that was cut off: no result.json, or only the retry its worker started from, and no
    process of it alive. Yield (slug, what was done). A run started without a lock, by an older kernel, is never touched."""
    ceo = repo / ".ceo"
    git("worktree", "prune", cwd=repo)
    for lock_path in sorted((ceo / "locks").glob("*.run")):
        slug = lock_path.stem
        if not to_make(path := ceo / "runs" / slug / "result.json"):
            continue
        lock = claim(lock_path)
        if lock is None:
            continue  # a process of the run holds it
        try:
            meta = read_json(lock_path.with_suffix(".json"))
            # Read again under the lock. A retry whose next worker has not started still waits, its worktree untouched.
            waits = path.exists() and not (meta.get("worker") and to_make(path) and meta.get("retries") == read_json(path).get("retries"))
            outcome = None if waits or groups_alive(meta) else settle(repo, slug, meta, lock, timeout)
            if outcome:
                yield slug, outcome
        except OSError as err:
            yield slug, f"could not be settled: {err}"
        finally:
            os.close(lock)
def settle(repo, slug, meta, lock, timeout):
    """Keep a cut-off run's finished work as done; else keep all its worker left on branches of their
    own, then a record of it, and clear it to run again. Passing but uncommitted work stays failed in its worktree."""
    ceo = repo / ".ceo"
    wt, run_dir, branch = ceo / "wt" / slug, ceo / "runs" / slug, f"order/{slug}"
    has_branch = not git("rev-parse", "-q", "--verify", f"refs/heads/{branch}", cwd=repo).returncode
    if not meta or not (wt.exists() or run_dir.exists() or has_branch):
        return None  # nothing was made yet, or it is cleared already; without meta, nothing is ours
    sign(lock)  # the run's agent is now this tick, which settles it
    if has_branch and not wt.exists():  # a clear cut short: bring the worktree back to judge it
        made = worktree(repo, wt, branch, lock=lock)
        if made.returncode: return f"left alone: its branch {branch} cannot be checked out: {made.stderr.strip()}"
    run_dir.mkdir(parents=True, exist_ok=True)
    passed, head, kept = None, None, []
    checked = {"done_when_runs": []}
    with open(run_dir / "worker.log", "a+b", buffering=0) as log:
        # Before its worker started a run did no work. Without its .git file the directory is no
        # worktree, and git in the block would read the repository around it.
        if not meta.get("worker"):
            mark(log, "recovery: the run was cut off before its worker started; nothing to judge")
        elif (wt / ".git").exists() and ((stopped := (ceo / "locks" / f"{slug}.cut").exists()) or meta.get("done_when")):
            mark(log, "recovery: the run was stopped because its order was cut; nothing to judge" if stopped else "recovery: the run was cut off; done-when in its worktree")
            if stopped:
                checked["uncommitted"] = bool((left := git(*CHANGES, "--", ":(top,exclude).ceo", ":(glob,exclude)**/__pycache__/**", ":(glob,exclude)**/*.pyc", cwd=wt)).returncode or left.stdout.strip())
            else:
                completion_checks(repo, meta["done_when"], [(wt, log, checked)], timeout, [], carries=meta.get("carries"), keep=(lock,))
                if checked.get("reason"): return f"left alone: {checked['reason']}"
                passed = checked["done_when_exit"]
            if passed != 0 and checked["uncommitted"] and (trouble := wip(wt, lock)):
                return mark(log, f"recovery: {trouble}") or f"left alone: {trouble}"
            head = git("rev-parse", "HEAD", cwd=wt).stdout.strip() or None
    if passed == 0:
        parts = re.split(r"^== ceo [^\n]*: worker starts: [^\n]*\n", (run_dir / "worker.log").read_text(encoding="utf-8", errors="replace"), flags=re.M)
        result = {"order": meta.get("order"), "title": meta.get("title"), "state": "done", "reason": "",
            "worker": meta.get("worker"), "built_by": built_by(run_dir / "built-by", re.split(r"^== ceo ", parts[-1], maxsplit=1, flags=re.M)[0] if len(parts) > 1 else ""), "worker_exit": None, "survivors": [], "done_when_exit": passed, **checked,
            "head": head, "worktree": str(wt.relative_to(repo)), "started": meta.get("started"),
            "ended": now(), "log": str((run_dir / "worker.log").relative_to(repo)), "recovered": True, "retries": meta.get("retries", []),
            "resumed_from": meta.get("resumed_from"), "source": meta.get("source"),
            **({"carries": meta["carries"]} if meta.get("carries") else {}),
            **({"routed": meta["routed"]} if meta.get("routed") else {})}
        if "dry_run" in meta:
            result["dry_run"] = meta["dry_run"]
        if checked.get("uncommitted"):
            result.update(state="failed", reason="the worker left uncommitted changes or its git status could not be read")
        edit_record(run_dir / "result.json", lambda _: result)
        if result.get("routed"):
            event(repo, "routed", slug, f"{result.get('title')}: routed {result['routed']}.")
        return f"{result['state']}: its worktree is kept"
    # Each line of work its worker left gets a branch of its own before anything is removed: its
    # worktree's HEAD, which holds every change by now, and its branch, which a detached HEAD leaves
    # behind. A line on main or where the run began is none of the worker's.
    tip, count = rev(repo, f"refs/heads/{branch}"), ceo / "locks" / f"{slug}.cuts"
    bases = [ref for ref in (meta.get("base"), "refs/heads/main", "refs/remotes/origin/main") if ref]
    lines = [line for line in dict.fromkeys((head, tip)) if line and not on(repo, line, *bases)]
    for line in lines:
        if any(on(repo, line, other) for other in lines if other != line):
            continue  # inside the other line, which keeps it
        made = cuts(repo, slug, "--points-at", line)  # by a recovery of this run cut off before its end
        cut = made[-1] if made else max([read_json(count).get("last", 0), *cuts(repo, slug)]) + 1
        kept, head = [*kept, f"order/{slug}-cut-{cut}"], line
        if not made:
            write_json(count, {"last": cut})  # the last n given, so that a deleted branch frees none
            if git("branch", kept[-1], line, cwd=repo).returncode:
                return f"left alone: {kept[-1]} could not be made, so nothing is removed"
    saved = list(dict.fromkeys([*kept, *(f"order/{slug}-cut-{n}" for n in cuts(repo, slug))]))
    if saved:
        from ceo_drop import tag_dropped_cuts
        if why := tag_dropped_cuts(repo, meta.get("order") or f"orders/{slug}.md", saved)[1]:
            return f"left alone: {why}, so nothing is removed"
    # The record is complete before anything is cleared, and the slug is free only at the end.
    record = ceo / "interrupted" / f"{slug}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}"
    record.parent.mkdir(parents=True, exist_ok=True)
    os.rename(run_dir, record)
    write_json(record / "record.json", {"order": meta.get("order"), "started": meta.get("started"), "recovered": now(),
        "done_when_exit": passed, "head": head, "branch": branch, "done_when_runs": checked["done_when_runs"],
        "kept": kept[-1] if kept else None, "log": "worker.log"})
    git("worktree", "remove", "--force", "--force", str(wt), cwd=repo)
    if wt.exists():
        shutil.rmtree(wt)  # a checkout cut off before git made it a worktree
    git("worktree", "prune", cwd=repo)
    (ceo / "waiting" / f"{slug}.json").unlink(missing_ok=True)  # what it asked is about a run no more
    if tip:  # its branch goes only once its tip is on a branch that keeps work, on main or its base
        if not on(repo, tip, *bases, *(f"refs/heads/order/{slug}-cut-{n}" for n in cuts(repo, slug))):
            return (f"its branch {branch} stays, as no branch that keeps work holds its tip: " f"its record is {record.relative_to(repo)}")
        git("update-ref", "-d", f"refs/heads/{branch}", tip, cwd=repo)
    shutil.rmtree(ceo / f"{slug}.dry-run", ignore_errors=True)
    if not (wt.exists() or run_dir.exists() or rev(repo, f"refs/heads/{branch}")):
        meta["cleared"] = now()
        write_json(ceo / "locks" / f"{slug}.json", meta); (ceo / "locks" / f"{slug}.cut").unlink(missing_ok=True)
    told = (f"its work is kept on {kept[-1]}, which its next run starts from" + "".join(f", and on {name}" for name in kept[:-1])
            if kept else "cleared, so it can run again")
    return f"{told}: its record is {record.relative_to(repo)}"
def wip(wt, lock):
    """Commit every change in the worktree, untracked files included, as one commit; return why that
    failed, or "" once nothing is left uncommitted. Hooks are skipped: they judge finished work."""
    # In a sparse worktree (excluded()) git adds a file written into a folder kept out only with --sparse.
    sparse = git("config", "--get", "core.sparseCheckout", cwd=wt).stdout.strip() == "true"
    added = git("add", "-A", *(["--sparse"] if sparse else []), cwd=wt, pass_fds=(lock,))
    made = git("commit", "-q", "--no-verify", "-m", f"wip: cut off {now()}", cwd=wt, pass_fds=(lock,))
    left = git(*CHANGES, cwd=wt)
    if left.returncode or left.stdout.strip():
        why = added.stderr or made.stderr or left.stderr
        return f"its changes could not be committed: {' '.join(why.split())}"
    return ""
def stop_review(ceo, slug, children=None):
    """SIGTERM a live review of slug, by this tick's child or by the PID its held lock is signed with; True when one was told."""
    if (proc := (children or {}).get(("review", slug))) and proc.poll() is None:
        signal_all((proc.pid,), (), signal.SIGTERM); return True
    lock = ceo / "locks" / f"{slug}.review"
    try: owner = held(lock) and lock.read_bytes().strip()
    except OSError: return False
    if not owner or not owner.isdigit() or int(owner) == os.getpid(): return False
    signal_all((int(owner),), (), signal.SIGTERM); return True
def stop_cut(repo, stem, children=None, seen=None, tell=True):
    """Stop any live run of a cut order so its worker ends and its lock and memory share go; tell once when asked or stopped."""
    ceo, slug = repo / ".ceo", slugify(stem)
    def announce():
        if slug not in (cut := {row.get("slug") for row in events(repo)[0] if row.get("event") == "cut"} if seen is None else seen):
            found = read_json(ceo / "runs" / slug / "result.json") or read_json(ceo / "locks" / f"{slug}.json")
            event(repo, "cut", slug, f"{found.get('title') or stem}: cut; no more work goes into it."); cut.add(slug)
        return True
    if tell: announce()
    if stop_review(ceo, slug, children): tell or announce()  # a review of a cut order judges nothing that will land
    lock, result_path, meta_path = ceo / "locks" / f"{slug}.run", ceo / "runs" / slug / "result.json", ceo / "locks" / f"{slug}.json"
    if not slug or not to_make(result_path): return False
    if (proc := (children or {}).get(("run", slug))) and proc.poll() is None and getattr(proc, "pid", None):
        lock.parent.mkdir(parents=True, exist_ok=True); lock.with_suffix(".cut").touch(); signal_all((proc.pid,), (), signal.SIGTERM); return tell or announce()
    try:
        stamp, locked, meta = lock.stat(), held(lock), read_json(meta_path)
        raw_groups = meta.get("groups") if isinstance(meta.get("groups"), list) else ()
        groups = {g for g in raw_groups if type(g) is int and g > 0} if meta.get("boot") == boot() else set()
        if not locked and (not groups or meta.get("cleared") or result_path.exists() and result_path.stat().st_mtime_ns >= stamp.st_mtime_ns): return False
        signed, recorded = lock.read_bytes().strip() if locked else b"", meta_path.stat().st_mtime if groups else stamp.st_mtime
    except OSError: return False
    import ceo_activity
    table, proc_fd, safe, here = ceo_activity.cpu_processes(), Path("/proc/self/fd").exists(), {os.getpid()}, os.getpid()
    while (parent := table.get(here, (0,))[0]) and parent not in safe: safe.add(here := parent)
    owner = int(signed) if signed.isdigit() else 0
    if owner and owner not in safe and owner in table and (ceo_activity.has_descriptor(owner, stamp) if proc_fd else table[owner][2] <= stamp.st_mtime + 1):
        lock.with_suffix(".cut").touch(); signal_all((owner,), (), signal.SIGTERM); return tell or announce()
    live = {g for g in groups if g not in {os.getpgrp(), *(table[p][1] for p in safe if p in table)} and not (g in table and table[g][2] > recorded + 1)}
    victims = {pid for pid, (_, pgid, _, _) in table.items() if pid not in safe and (pgid in live or locked and proc_fd and ceo_activity.has_descriptor(pid, stamp))}
    while kids := {pid for pid, (ppid, _, _, _) in table.items() if ppid in victims} - victims - safe: victims |= kids
    if not victims: return False
    lock.with_suffix(".cut").touch(); old = signal.pthread_sigmask(signal.SIG_BLOCK, HELD)
    try: return stop(None, known=victims, groups=live & {table[pid][1] for pid in victims}, skip=safe) is not None and (tell or announce())
    finally: signal.pthread_sigmask(signal.SIG_SETMASK, old)
