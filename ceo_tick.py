from ceo_release import *  # The tick: one pass over orders, answers, stalls and the night; the loop; the daily sweep.
import book, ceo_decisions, ceo_drop, ceo_movers, ceo_staff  # loaded with the tick's own image: its dispatcher stays if its source changes later
from tools import score, week  # `ceo.py score` and `week`, and the tick's weekly records: the pass rate, the report
# The macOS hold: no idle sleep (-i) or sleep on mains power (-s), until this pid ends (-w).
HOLD = ("caffeinate", "-i", "-s", "-w")
WAITING, THEIRS = "## Waiting for your word", "## For the CEO to answer"  # the CEO answers the kernel's own questions
RUNNING = "## Running now"
NO_CEO = "- `ceo.toml` names no `ceo` command: no held order is decided until it names one"
IDLE = re.compile(r"- an intent is open \(`intents/.*`\) and nothing has run since \S+$")  # each pass's own: an idle intent
UNMAPPED = re.compile(r"- `((?:intents|plans)/.*)` (?:is open and draws no (?:map|plan)|is filed and no open intent names it): .*$")
@contextlib.contextmanager
def pinned(tree, head):
    """Hold git's lock on a checkout's HEAD while it goes; OSError once HEAD has left the commit judged retained."""
    admin = Path(git("rev-parse", "--absolute-git-dir", cwd=tree, check=True).stdout.strip())
    (admin / "HEAD.lock").touch(exist_ok=False)  # while held, no commit or checkout moves HEAD
    try:
        if rev(tree, "HEAD") != head: raise OSError("its HEAD moved during the clean-up")
        yield
        (admin / "HEAD").unlink()  # still locked: a commit begun earlier finds no HEAD to move before the prune takes the reflog
    finally:
        (admin / "HEAD.lock").unlink(missing_ok=True)
def sweep(repo, dry=False, tight=False):
    """Print and remove unused kernel scratch and sweep.txt paths, idle for two days; return the STATUS.md line.
    tight (the disk is below its floor): a finished run's clean checkouts, kept on main or origin, go at once."""
    ceo, old = repo / ".ceo", time.time() - 2 * DAY
    locks, doomed, branches, swept, kept = ceo / "locks", [], [], {}, []
    origin_tips = None  # A cached origin ref may outlive its remote branch: live tips, no ref moved.
    unshown = {path.parent for path, _ in attention_lines(repo)}
    orders, failed, judged, stays = order_snapshot(repo), set(), {}, set()  # judged: checkout: (HEAD, its run's paths)
    families = order_families(orders)  # read once a sweep
    for record in sorted(path / "result.json" for path in (ceo / "runs").glob("*") if path.is_dir()):
        slug, result = record.parent.name, read_json(record)
        result = result or read_json(locks / f"{slug}.json")  # an interrupted run may never have written its result
        wt, cut = ceo / "wt" / slug, (repo / result.get("order", "-")).with_suffix(".cut")
        merged, family, is_cut = result.get("merged"), families.get(result.get("order"), {}), cut.is_file()
        # Once its family is finished, even a try with stale run or review records can go as finished work.
        settled = bool(family.get("finished") and not merged and not asked_choices(read_json(ceo / "waiting" / f"{slug}.json")))
        retired = not (merged and result.get("cleared") or is_cut or settled)
        if retired and (round_active(orders, families, f"orders/{slug}.md") or not (wt / ".git").is_file()): continue
        if (merged and git("merge-base", "--is-ancestor", merged, "refs/heads/main", cwd=repo).returncode or record.parent in unshown):
            continue  # keep a merge pull() still needs and a line STATUS.md has not shown yet
        # Legacy locks store a spin count; results store a list. Each spin has its own worktree.
        spins = result.get("spins", ())
        spins = spins if isinstance(spins, int) else len(spins)
        trees = [wt, *(ceo / "wt" / f"{slug}-spin-{n}" for n in range(1, spins + 1))]
        mine = [*trees, record.parent, ceo / "review" / slug, ceo / "review" / f"{slug}.replay", ceo / "waiting" / f"{slug}.json"]
        mine.append(ceo / "ready" / f"{slug}.json")  # its readiness record too
        rounds = [path for member in family.get("members", ()) if settled for name in [slugify(Path(member).stem)] for path in (
                  ceo / "runs" / name, ceo / "landed-by-hand" / name, ceo / "ready" / f"{name}.json", (repo / member).with_suffix(".cut"))]
        young = any(footprint(path, old)[0] >= old for path in [*mine, cut])
        settling = any(footprint(path, old)[0] >= old for path in rounds)  # a try's two days run from its order's settling; tight, a cut try's checkout may go
        if (young and not tight or settling and not (tight and is_cut) or any(held(locks / f"{slug}.{kind}") for kind in ("run", "review"))
                or groups_alive(read_json(locks / f"{slug}.json")) or held(locks / "door.lock") and not result.get("cleared")): continue
        dirty = [str(tree.relative_to(repo)) for tree in trees if (tree / ".git").is_file() and (
            (status := git(*CHANGES, cwd=tree)).returncode or status.stdout.strip())]
        if dirty:  # nothing of the run goes while one of its worktrees holds a change
            kept += dirty
            continue
        if origin_tips is None:
            live = git("ls-remote", "--heads", "origin", cwd=repo, timeout=NET)
            origin_tips = [line.split()[0] for line in live.stdout.splitlines()] if live.returncode == 0 else []
        judged.update({tree: (rev(tree, "HEAD"), mine) for tree in trees if (tree / ".git").is_file()})
        unsaved = wt in judged and not on(repo, judged[wt][0], *origin_tips)
        if retired or unsaved:  # A head origin lacks may be the only copy: the run stays. A retired run keeps records and branches for a later round.
            doomed += [] if unsaved else [wt]
            continue
        tips = [line.split() for line in git("for-each-ref", "--format=%(objectname) %(refname:short)", *(
            f"refs/heads/order/{slug}{tail}" for tail in ("", "-cut-*", "-spin-*")), cwd=repo).stdout.splitlines()]
        heads = {*(judged[tree][0] for tree in trees if tree in judged), *(tip for tip, _ in tips)}
        if not all(on(repo, head, "refs/heads/main", *origin_tips) for head in heads): continue  # none goes while a head or tip is on neither
        if young or settling:  # tight: only its checkouts, now; its records and branches keep their two days
            doomed += [tree for tree in trees if (tree / ".git").is_file()]
            continue
        doomed += [path for path in mine if os.path.lexists(path)]
        branches += tips
        swept[slug] = result  # retain what allowed cleanup before another sweep removes its source
        failed |= {slug} if settled else set()
    doomed += [path for path in sorted((ceo / "interrupted").glob("*")) if footprint(path, old)[0] < old]
    pushing = {path.parent for path, _ in unpushed(repo)}  # a record the tick still pushes from
    doomed += [path for path in sorted((ceo / "night").glob("*")) if path not in pushing and footprint(path, old)[0] < old]
    for root, dirs, _ in os.walk(repo):  # links are not followed
        doomed += [Path(root, name) for name in dirs if name == "__pycache__"]
        dirs[:] = [name for name in dirs if name != "__pycache__" and not (root == str(repo) and name in (".git", ".ceo"))]
    lines = text_of(repo / "sweep.txt").splitlines()  # one path or glob a line, ~ allowed, relative to the repository
    shut = {repo, Path.home().resolve(), *repo.parents}  # nor .git or .ceo, as links resolve
    for number, entry in enumerate(map(str.strip, lines), 1):
        if entry[:1] in ("", "#"): continue
        # The repository's own path and home's are places, never patterns: in p[1], build is not p1/build.
        pattern = os.path.join(glob.escape(str(repo)), re.sub(r"^~[^/]*", lambda home: glob.escape(os.path.expanduser(home[0])), entry))
        try:  # a line that fails is one line, and the sweep goes on with the rest
            found = [Path(os.path.abspath(hit)) for hit in sorted(glob.glob(pattern, recursive=True))]
            doomed += [path for path in found if (real := path.resolve()) not in shut and not {repo / ".git", repo / ".ceo"} & {real, *real.parents} and footprint(path, old)[0] < old]
        except (OSError, RuntimeError, ValueError) as err:  # RuntimeError: a link loop, before 3.13
            print(f"ceo: not swept: line {number} of sweep.txt, {entry}: {err}", flush=True)
    for slug, result in [] if dry else swept.items():  # first the tombstone: the tick never starts a swept order again
        (ceo / "swept").mkdir(exist_ok=True)  # an unmerged try's state never goes in it: it would read as in review
        write_json(ceo / "swept" / slug, {"merged": None, "failed": True} if slug in failed else {"merged": result.get("merged")})
    freed, verb = 0, "would remove" if dry else "removed"
    for path in dict.fromkeys(doomed):
        if path in stays: continue
        shown, size = path.relative_to(repo) if repo in path.parents else path, footprint(path)[1]
        try:
            if not dry:
                if ceo / "night" in path.parents: unlock(path)  # its read-only copy, which a night killed at once left
                with pinned(path, judged[path][0]) if path in judged else contextlib.nullcontext():
                    shutil.rmtree(path, ignore_errors=True)  # all that can go, never through a link
                    if os.path.isdir(path) and not os.path.islink(path): shutil.rmtree(path)  # what refused, again, to say why
                    elif os.path.lexists(path): path.unlink()  # a file, or a link as itself
            print(f"ceo: {verb} {shown}, {size / GB:.2f} GB", flush=True)
        except (OSError, subprocess.CalledProcessError) as err:  # one line, and the sweep goes on with the rest
            if path in judged: stays.update(judged[path][1])  # a checkout that stays keeps its run, for a later sweep
            print(f"ceo: not removed: {shown}: {err}", flush=True)
        freed += size - (0 if dry else footprint(path)[1])
    for slug in [] if dry else swept:
        if (ceo / "runs" / slug).exists(): continue  # a failed removal still needs its interrupted-run metadata on retry
        for kind in ("run", "json", "review", "cut"): (locks / f"{slug}.{kind}").unlink(missing_ok=True)
    git("worktree", "prune", *(["--dry-run"] if dry else []), cwd=repo)
    attached = git("worktree", "list", "--porcelain", cwd=repo)  # keep branches held by surviving worktrees
    for tip, name in branches:
        if not dry and (attached.returncode or f"branch refs/heads/{name}" in attached.stdout.splitlines()): continue
        # A commit saved after retention checking must keep its branch, even at the instant of deletion.
        if dry or git("update-ref", "-d", f"refs/heads/{name}", tip, cwd=repo).returncode == 0: print(f"ceo: {verb} the branch {name}", flush=True)
    line = (("the sweep would free" if dry else f"Job: the clean-up at {now()}, freed") + f" {freed / GB:.2f} GB"
            + (f"; kept, with uncommitted changes: {', '.join(kept)}" if kept else ""))
    if not dry: stamp(repo, sweep=line)
    return line
HOLD_OF = re.compile(r"- `(orders/[^`]+\.md)` (?:is held: |needs attention: |the review |not started: )")  # a run's or review's stop, or a round-cap refusal, in any kernel's words, kept until its family ends
def settled(line, families):
    """Whether a Held line is a stop of an order whose family has finished, merged or cut: it holds nothing now."""
    return bool((found := HOLD_OF.match(line)) and families.get(found[1], {}).get("finished"))
def settled_holds(repo, families, orders=None):  # Held lines of STATUS.md that settled(), or cap refusals that no longer hold
    lines = (repo / "STATUS.md").read_text(encoding="utf-8").split("\n") if (repo / "STATUS.md").is_file() else []
    return [line for line, held_ in zip(lines, in_held(lines)) if held_ and (settled(line, families) or ceo_asks.stale_cap(repo, line, orders, families, older))]
def write_return(repo, snapshot, running):
    """Rewrite the 40-line return screen each pass; exclude it and its temp file in this checkout only."""
    exclude = repo / git("rev-parse", "--git-path", "info/exclude", cwd=repo).stdout.strip()
    if b"/RETURN.md" not in (exclude.read_bytes().splitlines() if exclude.is_file() else []):
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with open(exclude, "ab") as out:  # the owner's lines kept byte for byte; write_whole's own name, too
            out.write(b"\n/RETURN.md\n/.RETURN.md.tmp\n")
    families, plans = own_families(snapshot["orders"]), []  # a line counts by its own rounds, never a namesake's
    for name, plan in snapshot["plans"].items():
        found = [families.get(one["path"], {}) for one in plan["orders"]]
        if plan.get("error"):
            plans.append(f"- `{name}` {plan['title']}: {plan['error']}")
        elif not all(family.get("finished") for family in found):
            plans.append(f"- `{name}` {plan['title']}: {sum(bool(family.get('complete')) for family in found)} of {len(found)} orders merged")
    asks = [lines[0] + (" (" + "; ".join(line.strip()[2:] for line in lines[1:]) + ")") * bool(lines[1:]) for lines in map(choices, waiting_rows(repo))]
    stuck = [f"- `{slug}` is eligible and not started since {str(found.get('since'))[:16]}: {found.get('reason')}" for slug, found, _ in unstarted(repo)]
    bugs = [f"- `{path.relative_to(repo)}`" for path in sorted((repo / "bugs").glob("*.md")) if not re.search(r"^## Closed$", path.read_text(encoding="utf-8", errors="replace"), re.M)]
    happened = [f"- {str(one.get('time'))[:16]} {'held' if one.get('event') == 'stalled' else one.get('event')} {one.get('slug') or '-'}: {one.get('sentence')}"
                for one in events(repo)[0][::-1][:7]]
    dev = settings(repo).get("dev_url")
    links = [f"- dev: {dev}"] * bool(dev)
    word = ("needs you" if asks else "working" if running else "held" if stuck else "done" if snapshot["plans"] and not plans else "idle")
    text = [f"# {repo.name}: {word}", f"Written {now()}; STATUS.md holds every line."]
    for heading, found, most in (("## Plans", plans, 6), ("## Waiting for your word", asks, 8), (NEEDS, stuck, 2),
                                 ("## Open bugs", bugs, 3), ("## What happened, newest first", happened, 7),
                                 ("## Links", links, 2)):
        text += [heading, *found[:most]] + [f"- and {len(found) - most} more"] * (len(found) > most) if found else []
    write_whole(repo / "RETURN.md", "\n".join(text) + "\n")
def tick_pass(repo, args, children):
    """Sweep daily, and at once below the disk floor, recover, take cuts and answers, push, review, merge, pull,
    start eligible orders and write status."""
    started = now()  # read once: the retry day and both status times come from this instant
    ceo, remote = repo / ".ceo", origin(repo)
    cache = {}
    heal(repo)
    spell_cuts(repo)  # before any reader of records: what older kernels spelled otherwise, a .cut on main
    due, tight = time.time() - footprint(ceo / "last-sweep")[0] >= DAY, low_disk(repo)  # tight: before any start is refused
    if due or tight:
        if due:
            (ceo / "last-sweep").touch()  # first: a sweep that fails is tried again a day later
        sweep(repo, tight=tight)
    for slug, outcome in recover(repo, args.timeout):
        print(f"ceo: recovered {slug}: {outcome}", flush=True)
        if (found := read_json(ceo / "runs" / slug / "result.json")).get("recovered"):
            event(repo, "done", slug, f"{found.get('title')}: built, and its test passes.")
    cut_seen = {row.get("slug") for row in events(repo)[0] if row.get("event") == "cut"}
    for cut in sorted((repo / "orders").glob("*.cut")):  # an order cut on the owner's word, told once
        slug = slugify(cut.stem)
        if stop_cut(repo, cut.stem, children, cut_seen): continue  # its live run was told to stop; recover() settles it next
        # Reclaim cut checkouts now, except parked conflicts; records and branches wait for the sweep.
        wt, locks = ceo / "wt" / slug, ceo / "locks"
        if (not (wt / ".git").is_file() or read_json(ceo / "runs" / slug / "result.json").get("conflicts")
                or held(locks / "door.lock") or any(held(locks / f"{slug}.{kind}") for kind in ("run", "review"))
                or groups_alive(read_json(locks / f"{slug}.json"))):
            continue
        if (changes := git(*CHANGES, cwd=wt)).returncode or changes.stdout.strip():
            continue
        if (head := rev(wt, "HEAD")) and on(repo, head, "refs/heads/main", f"refs/remotes/origin/order/{slug}"):
            git("worktree", "remove", "--force", str(wt), cwd=repo)
    for said in ceo_drop.retag_drops(repo): print(f"ceo: {said}.", flush=True)  # a ref lock held
    if unpushed(repo) and not held(ceo / "locks" / "night.lock"):  # a night at work pushes its own
        with recording(repo):  # what a night recorded here and could not push, before any other record
            for said in push_nights(repo):
                print(f"ceo: {said}.", flush=True)
    for answer in sorted((ceo / "answers").glob("*.json")):  # the owner's word, as ceo.py answer writes it
        try:  # the word on a bug that cannot be reproduced or on a CEO's stop; no other row takes one
            asked = read_json(ceo / "waiting" / answer.name)
            if not (asked.get("bug") or asked.get("decision")):
                raise Refused(f"no row {answer.stem} waits for your word in {repo.name}")
            said = (bug_answer if asked.get("bug") else decision_answer)(repo, answer.stem, read_json(answer))
            print(f"ceo: {said}.", flush=True)
        except Refused as why:
            print(f"ceo: refused: {why}.", flush=True)
            if asked.get("bug"):
                continue  # keep the owner's word until recording succeeds
        answer.unlink()  # recorded, or refused
    ended = None
    for waiting in sorted((ceo / "waiting").glob("*.json")):
        found = read_json(waiting)
        if found.get("decision"):  # a question about an earlier stop cannot hold up the new state
            if ended is None:
                ended = {}
                for seen in events(repo)[0]:
                    if seen.get("event") in ("done", "failed", "merged"):  # a cut, by its marker's path: ceo_asks.ended
                        with contextlib.suppress(ValueError, TypeError, KeyError):
                            slug, at = seen["slug"], datetime.fromisoformat(seen["time"]).timestamp()
                            ended[slug] = max(ended.get(slug, 0), at)
            with contextlib.suppress(ValueError, TypeError, KeyError):
                stop = read_json(ceo / "decisions" / found["decision"] / "stall.json")
                # The run may finish while the CEO is answering, before the waiting row is written.
                progress = stop.get("last_progress")
                if progress is None:
                    progress = datetime.fromisoformat(found["time"]).timestamp()
                if ended.get(waiting.stem, 0) > progress:
                    waiting.unlink(missing_ok=True)
        if found.get("night"):  # the night asks nothing: its old row goes (ring() takes the bell), its draft stays
            waiting.unlink(missing_ok=True)
    reap_children(children)
    busy = {key for key in children if key[0] != "door"} | {(kind, slug) for kind, slug, _ in at_work(repo)}
    busy |= {("night", "")} if held(ceo / "locks" / "night.lock") else set()  # a night another tick started
    working = set(busy)  # before this pass starts any agent
    results = sorted((ceo / "runs").glob("*/result.json"), key=lambda path: path.stat().st_mtime)
    settings(repo); healthy(repo, worker := args.worker or default_worker(repo))
    fetched = remote and git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main", cwd=repo, timeout=NET).returncode == 0
    behind = pull(repo) if remote else 0
    queued = {}  # each review a capacity floor holds: why it did not start
    for result in results:  # reviews, the oldest result first
        slug, found = result.parent.name, read_json(result)
        if (found.get("state") == "done" and found.get("order")
                and not (row := waiting_row(ceo / "waiting" / f"{slug}.json")).get("pr_handoff") and not asks_owner(row)
                and ("review", slug) not in busy and to_make(result.parent / RECORD["review"])):
            why = start(repo, "review", repo / found["order"], args, children, busy, slug, source=found.get("source"), cache=cache)
            queued.update({slug: why} if why and FLOOR.match(why) else {})  # a floor's queue, said as a run's, kept off ## Plans
    if (remote and ("door", "") not in children and not held(ceo / "locks" / "door.lock") and door_runs(repo, busy)):
        start(repo, "door", None, args, children, busy, "")
    # After the pull and before filed orders start, so a run started next has the page; an origin unread waits.
    seed_lessons(repo, main_ref := "refs/remotes/origin/main" if fetched else None if remote else "refs/heads/main")
    score.weekly(repo, main_ref)  # last week's first-review pass rate, once, on a main that keeps results/
    week.weekly(repo, main_ref, children, args.worker)  # the kernel's own Sunday report, built by a child, then recorded
    bug_moves(repo)  # after the pull, so an order it files is in the folder, and before filed orders start
    chute(repo)  # and each finished run's lessons on the kernel, to the owner's inbox and the bug door
    join_moves(repo, cache)  # and the join round of each conflict the door met
    fix_moves(repo, cache)  # and the fix round of each fresh failed review below round_cap
    rebuild_moves(repo, cache)  # and the next round of each dependent whose parent's work will not land
    recheck_moves(repo, args.timeout)  # and the done-when, once more, of each dependent whose parent's work landed
    scale_moves(repo, main_ref, cache)
    if source := rev(repo, "refs/remotes/origin/main") if fetched else None:
        cache["origin", repo] = source
        for path in sorted(p for p in source_orders(repo, source, cache) if p.endswith(".cut")): stop_cut(repo, Path(path).stem, children, cut_seen, tell=False)
        local = git("status", "--porcelain", "--", ":!STATUS.md", ":!.ceo", cwd=repo).stdout.strip()
        local = local or git("symbolic-ref", "-q", "HEAD", cwd=repo).stdout.strip() != "refs/heads/main"
        source_line = ("your folder has local changes; orders run from origin" if local else "Orders: orders run from origin")
    else:
        cache.pop(("origin", repo), None)
        source_line = "Orders: orders run from your folder; " + ("origin fetch failed" if remote else "no origin")
    snapshot = plan_snapshot(repo, source, cache)
    ceo_asks.ended(repo, snapshot["orders"], order_families(snapshot["orders"]), source, cache)  # no question waits on an ended stop
    decision, tried = decide_plans(snapshot), {}  # each eligible order: why it did not start, "" once it did
    after = next((f"{why}; that review goes before a new build" for why in queued.values()), "")  # a share freed since is its own
    for path in [*decision["start"], *decision["alone"], *decision["capped"]]:
        slug, carry = slugify(Path(path).stem), decision["carries"].get(path)  # its parent's reading, taken again before it starts
        why = "" if ("run", slug) in busy else "its parent holds no CEO's yes now, or origin's main cannot be read" if carry and not (
            (reading := parent_reading(repo)) and reading(carry["order"])[1] == carry) else start(
            repo, "run", repo / path, args, children, busy, slug, source=source, planned=path in decision["start"], cache=cache, carries=carry and carry["slug"], after=after)
        if why is not None: tried[path] = why
    ceo_movers.redraft(repo, children)
    if main_ref: book.close_built(repo); book.put_unbooked(repo); book.put_missing(repo)  # after the starts: a done record never delays a start nor moves its commit
    book.wake(repo, main_ref, children)  # after the starts too: the checker's count when due, and the pins a merge fixed
    if not after: night_due(repo, args, children, busy)  # last: the owner's orders go first
    if busy <= working: healthy(repo, worker, answers=False)  # no agent started to meet a dead login: no answer stands in, so it shows at once
    shown = list(attention_lines(repo))
    retries = sum(when[:10] == started[:10] for name in RECORD.values() for path in (ceo / "runs").glob(f"*/{name}") for when in read_json(path).get("retries", ()))
    login = login_health(repo)
    asks, theirs = ([line for path in waiting_rows(repo, its) for line in choices(path)] for its in (False, True))
    running = [f"- {row['sentence']}" for row in agents(repo)]
    if low_disk(repo):
        running += [f"- Below the disk floor: `{path.relative_to(repo)}`, {footprint(path)[1] / GB:.2f} GB."
                    for kind, slug, _ in at_work(repo) for path in [ceo / ("review" if kind == "review" else "wt") / slug]]
    snapshot = plan_snapshot(repo, source, cache)
    plans, ended = list(plan_lines(snapshot, decision := decide_plans(snapshot), tried)), order_families(snapshot["orders"])
    live = {slugify(Path(path).stem) for path in [*decision["start"], *decision["alone"]]} | {  # a capped round is not eligible
        slugify(Path(one["latest"]).stem) for one in ended.values() if not one["finished"]
        and any(snapshot["orders"][one["latest"]][key] for key in ("started", "phase"))}
    unfiled = [f"- `{name}` lists `{one['path']}`, which is not in orders/: file it there, or mend the line"
               for name, plan in snapshot["plans"].items() for one in plan["orders"] if one["path"] not in snapshot["orders"]]
    unfiled += [f"- `{path}` is filed and cannot start: {snapshot['orders'][path]['invalid'].rstrip('.')}: mend it" for path in decision["invalid"]]
    unfiled += shared_numbers(snapshot["orders"])
    readiness(repo, {**ceo_movers.stuck(repo, snapshot, decision), **ceo_asks.join_capped(snapshot["orders"], ended), **queued, **{slugify(Path(path).stem): why for path, why in tried.items()}}, live)
    missing = unlisted(repo)  # off the fleet: no card, no bell reaches the owner
    stamp(repo, [line for _, line in shown if not settled(line, ended)] + unfiled + [UNLISTED] * missing,
          {"## Plans": plans, RUNNING: running, WAITING: asks, THEIRS: theirs}, remove=settled_holds(repo, ended, snapshot["orders"]) + [UNLISTED] * (not missing), anew=ANEW,
          tick=f"Last tick: {started}", health=f"Health: {started}, {login}, {retries} retries today",
          free=f"Free: disk {shutil.disk_usage(repo).free / GB:.1f} GB, RAM {free_ram() / GB:.1f} GB",
          behind=f"main is {behind} behind origin" if behind else "", night=night_line(repo), orders=source_line)
    said = unmapped(repo, (seen := open_intents(repo), read := once())[0][2] and plan_snapshot(repo, seen[0], cache, False, seen[3], read), seen, read)
    stamp(repo, ["- " + line for _, line in said], anew=UNMAPPED)  # from the board's commit and cut markers, not the starts'
    write_return(repo, snapshot, running)  # from what this pass wrote: the owner's screen on his return
    for path, line in shown:  # after the line is written: a pass cut off between writes it once more
        edit_record(path, lambda record: {**record, "shown": line})
    return source
def hold_awake():
    """On macOS, start caffeinate for this process's lifetime; report its absence and keep working."""
    if sys.platform != "darwin": return
    try:
        # Never waited for, as the tick's lock is never closed; ended first, subprocess collects it.
        subprocess.Popen([*HOLD, str(os.getpid())], stdin=subprocess.DEVNULL)
    except OSError as err:  # not found, or not runnable
        print(f"ceo: caffeinate cannot start ({err.strerror}), so this tick does not hold the machine awake", file=sys.stderr, flush=True)
def awake(repo):
    """Whether repo's macOS tick holds the machine awake with a live hold_awake() child."""
    lock = repo / ".ceo" / "tick.lock"
    if sys.platform != "darwin" or not held(lock):
        return False
    tick = lock.read_text().strip()
    out = subprocess.run(["ps", "-A", "-o", "ppid=,stat=,command="], capture_output=True, errors="replace").stdout
    # Its parent, then its command; a zombie has already exited.
    return any(row[:1] + row[2:] == [tick, *HOLD, tick] and not row[1].startswith("Z") for row in map(str.split, out.splitlines()))
def tick(args):
    import board  # loaded with the tick's image for idle_spell; at the top it would import a half-made ceo_tick
    repo = toplevel()
    started = started_code() if args.every is not None else None
    rejected, seen = set(), []
    lock = claim(repo / ".ceo" / "tick.lock")  # held until this process exits
    if lock is None: raise Refused("another tick is running on this repository")
    sign(lock)  # its pid, by which awake() finds its hold
    if not awake(repo): hold_awake()
    # Saved by every start: the tick ceo.py keep writes for the owner to load is this one.
    write_json(repo / ".ceo" / "tick.json", {flag: getattr(args, flag) for flag in TICK_FLAGS})
    register(repo)
    children = {}  # (kind, slug) -> running children
    try:
        while True:
            stopped = ""
            read = []  # the main this pass held orders from: plan refusals read it
            try: read = [tick_pass(repo, args, children)]
            except (OSError, Refused) as err:  # a ceo.toml that cannot be read stops one pass
                stopped = str(err)
                print(f"ceo: this pass stopped early: {err}", file=sys.stderr, flush=True)
            try:
                spell = idle_spell(repo, snapshot := watch_stalls(repo), time.time())
                stamp(repo, ["- " + spell["said"]] if spell else [], anew=IDLE)  # once while it lasts, gone after
                ceo_movers.aside(repo)
                stop = [one for one in (spell, ceo_movers.stop(repo), *ceo_movers.broken(repo, *read)) if one]
                pending = (any((repo / ".ceo/stalls").glob("*.json")) or any(not path.with_name("applied.json").exists()
                           for path in (repo / ".ceo/decisions").glob("*/stall.json"))) or bool(stop)
                # An empty ceo command decides nothing: said once, in the log and STATUS.md, until ceo.toml names one.
                status, empty = repo / "STATUS.md", ceo_decisions.unnamed(repo)
                lines = status.read_text(encoding="utf-8").splitlines() if status.is_file() else []
                said = NO_CEO in lines
                if empty and not said:
                    with open(repo / ".ceo" / "tick.log", "ab") as log:
                        mark(log, "ceo.toml names no ceo command: no stalled order is decided until it names one")
                    stamp(repo, [NO_CEO])
                elif (said or older(NO_CEO) in lines) and not empty:
                    stamp(repo, remove=[NO_CEO])
                if pending and not empty:
                    ceo_decisions.dispatch(repo, args.timeout, children, stop)
                ring(repo, snapshot)  # last: an idle intent's bell counts from its wake
                ceo_staff.tend(repo, children)
            except (OSError, Refused) as err:
                if str(err) != stopped: print(f"ceo: stalls could not be read: {err}", file=sys.stderr, flush=True)
            update_kernel(repo, failed=stopped)
            if args.every is None: return 0
            if started is not None:
                restart_kernel(repo, children, started, rejected, seen)
            time.sleep(args.every)
    except KeyboardInterrupt:
        return 130
    except Exception as err:  # any pass that fails: a kernel copy on trial goes back before this tick dies
        update_kernel(repo, failed=repr(err)); raise
