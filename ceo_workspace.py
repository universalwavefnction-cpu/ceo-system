from ceo_orders import *  # Where and whether a model runs: the floors, a clean environment, worktrees, clones, checks.
import ceo_scope as _scope  # kept out of the chain of import *
# An agent CLI's flags that keep it to its folder; claude-auto is claude, whichever account it picks.
ISOLATION = {"claude": "--setting-sources project", "claude-auto": "--setting-sources project"}
ROUTING = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY")  # the owner's own
ROUTING += ("OPENAI_BASE_URL", "GOOGLE_GEMINI_BASE_URL")  # Codex's and Gemini's; their API keys are their login
VENDORS = {"codex": "openai", "gemini": "google", "sol": "openai"}  # a program's vendor where vendor.<program> names none
KERNEL_CREDENTIALS = ("GH_TOKEN", "GITHUB_TOKEN", "TELEGRAM_BOT_TOKEN")
_STRIP = (*KERNEL_CREDENTIALS, "CEO_BUILT_BY", "CEO_ORDER_BASE")
def order_active(repo, slug, source=None, for_merge=False, cache=None):
    """Whether slug's order is active in the folder, its source and origin's main as last fetched."""
    path = read_json(repo / ".ceo" / "runs" / slug / "result.json").get("order") or f"orders/{slug}.md"
    cut, cache = str(Path(path).with_suffix(".cut")), {} if cache is None else cache
    if (repo / cut).exists(): return False
    if ("origin", repo) not in cache: cache["origin", repo] = rev(repo, "refs/remotes/origin/main")
    return all(not (ref and cut in source_orders(repo, ref, cache)) and round_active(*order_reading(repo, ref, cache), path, for_merge) for ref in dict.fromkeys((None, source, cache["origin", repo] or None)))
def check_environment(env=None):
    """Keep the check's environment, except credentials reserved for the kernel."""
    return {name: value for name, value in (os.environ if env is None else env).items() if name not in _STRIP}
def rider_base(checks, before, after, joined, lock):
    """In checks (at joined), return the ancestor commit whose diff to HEAD is this rider's own files."""
    if after == joined or (m := git("merge-tree", "--write-tree", f"--merge-base={after}", before, joined, cwd=checks, pass_fds=(lock,), errors="surrogateescape")).returncode or not (t := m.stdout.splitlines()[:1]): return before
    if (p2 := rev(checks, f"{joined}^2")) and git("rev-parse", "-q", "--verify", f"{p2}^{{tree}}", cwd=checks, pass_fds=(lock,)).stdout.strip() == t[0]: return p2
    return base if not (w := git("commit-tree", t[0], "-p", before, "-m", "Other riders", cwd=checks, pass_fds=(lock,))).returncode and not (h := git("commit-tree", f"{joined}^{{tree}}", "-p", base := w.stdout.strip(), "-p", after, "-m", "Rider check", cwd=checks, pass_fds=(lock,))).returncode and not git("reset", "-q", "--soft", h.stdout.strip(), cwd=checks, pass_fds=(lock,)).returncode else before
def kept_archives(copy, base, tips, **kw):
    """(main's drafts/dropped/ archives, {archive a piece's tip changed since it left base: its entry there, None if
    none}): a piece's own deletion, move or edit of one is its own change, joined and measured as any other (bug 242)."""
    names = lambda *a: set(os.fsdecode(git(*a, cwd=copy, text=False, **kw).stdout).split("\0")[:-1])
    entries = lambda at: dict(e.split("\t", 1)[::-1] for e in names("ls-tree", "-rz", "--full-tree", at, "--", "drafts/dropped/"))
    touched = {}
    for tip in tips:  # the first piece to change one keeps its fork's entry
        if fork := git("merge-base", tip, base, cwd=copy, **kw).stdout.strip():
            had = entries(fork)
            for p in names("diff", "-z", "--name-only", "--no-renames", fork, tip, "--", "drafts/dropped/"): touched.setdefault(p, had.get(p))
    return entries(base), touched
def retired(copy, base, riders=(), **kw):
    """base, or a commit on it without the old kernel's drafts/dropped/ archives no piece changed, and with those a piece
    changed as at its fork, as with a decision: the main an order joins, so the rest leave with the join, main's later
    edit of one a piece deleted or moved meets no conflict, and its done-when's diff from it shows its changes alone."""
    archives, touched = kept_archives(copy, base, ["HEAD", *(f"refs/remotes/origin/order/{one}" for one in riders)], **kw)
    gone = sorted(set(archives) - set(touched)) + sorted(p for p, e in touched.items() if e is None and p in archives)
    put = "".join(f"{e.split()[0]} {e.split()[2]}\t{p}\0" for p, e in touched.items() if e and e != archives.get(p))
    if not gone and not put: return base
    with tempfile.TemporaryDirectory(prefix="ceo-retire-") as folder:  # update-index, unlike rm, never weighs the worktree
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(folder) / "index")}
        listed = "".join(f"{p}\0" for p in gone).encode("utf-8", "surrogateescape")
        if (git("read-tree", base, cwd=copy, env=env, **kw).returncode or git("update-index", "--force-remove", "-z", "--stdin", cwd=copy, env=env, input=listed, text=False, **kw).returncode
                or git("update-index", "-z", "--index-info", cwd=copy, env=env, input=put.encode("utf-8", "surrogateescape"), text=False, **kw).returncode): return base
        tree = git("write-tree", cwd=copy, env=env, **kw).stdout.strip()
    made = tree and git("commit-tree", tree, "-p", base, "-m", "Retire the old kernel's draft archives", cwd=copy, **kw)
    return made.stdout.strip() if made and not made.returncode else base
def retire_own(copy, base, riders=(), **kw):
    """After the order's join, its own archives leave too, all but those a rider changed: its join must still see them."""
    left = set(os.fsdecode(git("ls-files", "-z", "--", "drafts/dropped/", cwd=copy, text=False, **kw).stdout).split("\0")[:-1])
    if gone := sorted(left - set(kept_archives(copy, base, [f"refs/remotes/origin/order/{one}" for one in riders], **kw)[1])):
        git("--literal-pathspecs", "rm", "-qf", "--pathspec-from-file=-", "--pathspec-file-nul", cwd=copy, input="".join(f"{p}\0" for p in gone), **kw)
        git("commit", "-qm", "Retire the old kernel's draft archives", cwd=copy, **kw)
def wait_recheck(repo):
    """Wait for the one-minute load to drop below the CPU count, bounded by recheck_wait seconds."""
    deadline = time.monotonic() + float(settings(repo).get("recheck_wait", 300))
    while (left := deadline - time.monotonic()) > 0 and os.getloadavg()[0] >= (os.cpu_count() or 1):
        time.sleep(min(1, left))
def node_env(repo, target, env=None):
    try: return runtime.node_env(repo, target, settings(repo), env)
    except ValueError as err: raise Refused(str(err)) from None
def completion_checks(repo, script, checks, timeout, survivors, *, carries=None, **bounded):
    """Judge each (worktree, log, record), retrying only failures once and keeping each output tail."""
    base_env = check_environment(bounded.get("env"))
    for tree, _, record in checks:
        # Check committable work before tests add their own files; ignored output needs no commit.
        left = git(*CHANGES, "--", ":(top,exclude).ceo", ":(glob,exclude)**/__pycache__/**", ":(glob,exclude)**/*.pyc", cwd=tree)
        record["uncommitted"] = bool(left.returncode or left.stdout.strip())
        record["done_when_runs"] = []
    if checks:
        tree, _, rec = checks[0]
        try: bounded["env"] = node_env(repo, tree, _scope.carried_env(tree, carries or rec.get("carries"), base_env))
        except Refused as err:
            for _, log, record in checks:
                mark(log, f"done-when: {err}"); record.update(done_when_exit=None, reason=record.get("reason") or str(err))
            return
    script = _scope.scope_block(script)
    for attempt in range(2):
        offsets = []
        for _, log, _ in checks:
            mark(log, f"done-when: attempt {attempt + 1}")
            offsets.append(log.tell())
        codes = run_all([(["bash", "-c", script], tree, log, b"") for tree, log, _ in checks], timeout, survivors, **bounded)
        for (_, log, record), since, code in zip(checks, offsets, codes):
            log.seek(since)
            output = "\n".join(log.read().decode("utf-8", errors="replace").splitlines()[-40:])
            record["done_when_runs"].append({"exit_code": code, "output": output})
            record["done_when_exit"] = code
            mark(log, f"done-when exited {code}")
        checks = [check for check in checks if check[2]["done_when_exit"] != 0]
        if not checks or attempt: break
        for _, log, _ in checks: mark(log, "done-when: waiting for load to fall before its one re-run")
        wait_recheck(repo)
def free_ram():
    """Bytes of RAM free or reclaimable at once: Linux's MemAvailable, else (macOS) vm_stat's free,
    inactive and speculative pages."""
    with contextlib.suppress(OSError):
        meminfo = Path("/proc/meminfo").read_text()
        return int(re.search(r"^MemAvailable:\s*(\d+) kB", meminfo, re.M)[1]) * 1024
    out = subprocess.run(["/usr/bin/vm_stat"], capture_output=True, text=True).stdout
    pages = re.findall(r"Pages (?:free|inactive|speculative):\s*(\d+)", out)
    return int(re.search(r"page size of (\d+)", out)[1]) * sum(map(int, pages))
def quota(command, repo, timeout=60):
    """What a `quota_cmd` of ceo.toml prints: {"left": share left, 0 to 100}, or {"trouble": why not}."""
    with contextlib.suppress(OSError, subprocess.SubprocessError, ValueError), tempfile.TemporaryFile(mode="w+") as output:
        code = run_bounded(["bash", "-c", str(command)], repo, output, timeout, [], errors=subprocess.DEVNULL)
        if code == 0:
            output.seek(0)
            left = float(output.read())
            if 0 <= left <= 100:
                return {"left": left}
    return {"trouble": f"`{command}` printed no number from 0 to 100"}
def vendor_of(conf, model, role="the model"):
    """The vendor of model's program, as `vendor.<program>` in ceo.toml (conf) names it, else VENDORS says
    by its name: codex is openai's, gemini google's, every other program claude's."""
    try:
        program = Path(shlex.split(model)[0]).name
        return conf.get(f"vendor.{program}", VENDORS.get(program, "claude"))
    except (ValueError, IndexError):  # a command from an order or ceo.toml, which no flag check saw
        raise Refused(f"{role} `{model}` is no command") from None
# The capacity refusals admit() and draw() raise, each from its start: such a start waits for room, never for a CEO.
FLOOR = re.compile(r"below the (?:disk|RAM) floor: |the \S+ quota is at \S+ %, under its floor of "
                   r"|the machine is swapping: |the machine's (?:load is high|memory budget is spent): ")
def footprint(path, fresh=float("inf")):
    """(newest change, bytes on disk) of path and all in it, links not followed, until one at fresh."""
    newest, size, todo = 0, 0, [path]
    while todo and newest < fresh:
        here = todo.pop()
        with contextlib.suppress(OSError):
            info = here.lstat()
            newest, size = max(newest, info.st_mtime), size + info.st_blocks * 512
            todo += here.iterdir() if stat.S_ISDIR(info.st_mode) else []
    return newest, size
def low_disk(repo):
    """Whether free disk is below ceo.toml's disk floor, as admit() reads it; False where admit() refuses the
    floor or ceo.toml itself, a pass of its own to stop there."""
    with contextlib.suppress(Refused):
        floor = settings(repo).get("disk_floor_gb", 20)
        return isinstance(floor, (int, float)) and shutil.disk_usage(repo).free / GB < floor
    return False
def machine_floors(repo, conf):
    """Check disk and RAM floors in ceo.toml and return quota_floor_pct."""
    floors = [conf.get(key, default) for key, default in (("disk_floor_gb", 20), ("ram_floor_gb", 4),
                                                           ("quota_floor_pct", 5))]
    if not all(isinstance(floor, (int, float)) for floor in floors):
        raise Refused("a floor in ceo.toml is not a number")
    disk, ram = shutil.disk_usage(repo).free / GB, free_ram() / GB
    if disk < floors[0] or ram < floors[1]:
        raise Refused(f"below the {'disk' if disk < floors[0] else 'RAM'} floor: disk {disk:.1f} GB free "
                      f"(floor {floors[0]:g} GB), RAM {ram:.1f} GB free (floor {floors[1]:g} GB)")
    return floors[2]
def vendor_under_floor(repo, conf, model, floor, seen=None, required=False):
    """Why model's vendor is under floor, or "" when admitted; unreadable quota raises Refused."""
    vendor = vendor_of(conf, model, "the order's worker") if required else vendor_of(conf, model) if model else ""
    command = conf.get(f"quota_cmd.{vendor}")
    if not command:
        return ""
    if seen is None or vendor not in seen:
        read = quota(command, repo)
        if seen is not None:
            seen[vendor] = read
    else:
        read = seen[vendor]
    if "trouble" in read:
        raise Refused(f"the {vendor} quota cannot be read: {read['trouble']}")
    if read["left"] < floor:
        return f"the {vendor} quota is at {read['left']:g} %, under its floor of {floor:g} %"
    return ""
def admit(repo, model):
    """Refuse before anything starts while free disk or RAM is below its floor in ceo.toml, or the quota
    of the model's vendor (vendor_of's), as `quota_cmd.<vendor>` prints it, is
    under its floor. A run already alive is never stopped by a floor."""
    conf = settings(repo)
    floor = machine_floors(repo, conf)
    if why := vendor_under_floor(repo, conf, model, floor):
        raise Refused(why)
def chain_prefix(conf, named, target):
    """Builders strictly before target in named's configured [else] chain, or None if target is not in it."""
    if target == named:
        return []
    cur, seen, prefix = named, set(), []
    while cur not in seen:
        seen.add(cur)
        prefix.append(cur)
        nxt = conf.get(f"else.{cur}")
        if not isinstance(nxt, str) or not (cur := nxt.strip()):
            return None
        if cur == target:
            return prefix
    return None
def admit_worker(repo, text, worker=None, start=None):
    """Admit the builder that will build: an order's named one, else the first along ceo.toml's [else] chain,
    starting from start (the builder a tick chose, when it is still in that chain) and wrapping back to earlier
    builders in the chain before holding the start. Return (its command, its name if not the named one else None);
    the caller checks its crew (crew_of) for that command, so a dry builder's own reviewer never refuses its fallback."""
    named = parse_order(text)[2]
    if not named:
        admit(repo, worker if worker is not None else default_worker(repo))
        return worker, None
    for attempt in range(2):
        conf = settings(repo)
        floor = machine_floors(repo, conf)
        before = chain_prefix(conf, named, start) if start and attempt == 0 else None
        current, tried, seen, first_why = (start if before is not None else named), set(), {}, ""
        chosen = None
        def walk(current):  # the [else] chain from current, then the builders before it, each tried once
            while current not in tried:
                yield current
                nxt = conf.get(f"else.{current}")
                if nxt is None:
                    break
                if not isinstance(nxt, str):
                    raise Refused(f"else.{current} in ceo.toml must be a builder name")
                if not (current := nxt.strip()):
                    break
            yield from before or ()
        for current in walk(current):
            if current in tried:
                continue
            tried.add(current)
            candidate = str(conf.get(f"workers.{current}", current))
            if not (why := vendor_under_floor(repo, conf, candidate, floor, seen, required=True)):
                chosen = (candidate, current)
                break
            first_why = first_why or why
        if chosen is None:
            raise Refused(first_why)
        candidate, picked = chosen
        if picked == named or chain_prefix(settings(repo), named, picked) is not None:
            return candidate, None if picked == named else picked
    raise Refused(f"`{picked}` is no longer in `{named}`'s [else] chain in ceo.toml")
def pressure():
    """Why the machine swaps, or "": macOS's own memory pressure level, else Linux's stall reading. Swap in
    use is no sign alone: macOS keeps gigabytes of it long after the pressure that wrote it has passed."""
    if sys.platform == "darwin":  # 1 normal, 2 warn, 4 critical
        level = subprocess.run(["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
                               capture_output=True, text=True).stdout.strip()
        return {"2": "macOS memory pressure is warn", "4": "macOS memory pressure is critical"}.get(level, "")
    with contextlib.suppress(OSError, TypeError, ValueError):  # a Linux without the reading never refuses
        some = float(re.search(r"^some avg10=([\d.]+)", Path("/proc/pressure/memory").read_text(), re.M)[1])
        return f"some task waited on memory {some:g} % of the last 10 s" if some >= 10 else ""
    return ""
def check_load(cap):
    """Whether the start rests on a sample of the processor: only at or above cap. Refused when under a quarter is idle."""
    try: load = os.getloadavg()[0]
    except (AttributeError, OSError): return False
    if load < cap: return False
    if (idle := idle_percent()) is not None and idle >= 25: return True
    raise Refused(f"the machine's load is high: one-minute load {load:.2f} (cap {cap:g})" + (f", processor {idle} % idle" if idle is not None else ""))
def memory_use():
    """(the machine's memory budget in GB, the GB its agents hold of it)."""
    budget = settings(home(), "machine.toml").get("memory_budget_gb", os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / GB)
    return budget, sum(int(share.read_text() or 0) for share in (home() / "memory").glob("*") if held(share))
def draw(repo, kind, slug, shares=1):
    """Draw shares GB for an agent from the machine's one memory budget, memory_budget_gb in $CEO_HOME/
    machine.toml (its RAM by default), one CEO at a time: the share's descriptor, newly drawn or inherited,
    or None if only another process holds it. Refused while swapping (unless ram_floor_gb is 0), while
    one-minute load is at or above load_cap (CPU count by default; 0 disables it) and under a quarter of the
    processor is idle (or that cannot be read), or while budget is spent."""
    mine = home() / "memory" / f"{hashlib.sha256(str(repo).encode()).hexdigest()[:12]}.{kind}.{slug}"
    if held(mine):  # handed down: tick and child decide once, so a refused start spawns nothing
        for path in Path("/dev/fd").glob("[0-9]*"):
            with contextlib.suppress(OSError):
                if os.path.samestat(mine.stat(), os.fstat(fd := int(path.name))):
                    return fd
        return None
    mine.parent.mkdir(parents=True, exist_ok=True)
    conf = settings(repo)
    cap = conf["load_cap"] if "load_cap" in conf else (os.cpu_count() or 1)
    if type(cap) not in (int, float) or not 0 <= cap < float("inf"): raise Refused("load_cap in ceo.toml must be a nonnegative number")
    drawn_at = lambda: {share.name: share.stat().st_mtime_ns for share in mine.parent.iterdir()}  # each draw writes its share
    while True:
        before = drawn_at()
        sampled = cap and check_load(cap)  # a second long, so never under the lock every CEO of this machine waits for
        with open(home() / "memory.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # every CEO of this machine reads and draws the budget in turn
            if sampled and drawn_at() != before: continue  # another start drew since: its work is not in this sample
            budget, drawn = memory_use()
            if not isinstance(budget, (int, float)): raise Refused("memory_budget_gb in $CEO_HOME/machine.toml is not a number")
            if conf.get("ram_floor_gb", 4) and (why := pressure()): raise Refused(f"the machine is swapping: {why}")
            if drawn + shares > budget:
                raise Refused(f"the machine's memory budget is spent: its agents hold {drawn} of {budget:g} GB "
                              f"(memory_budget_gb in $CEO_HOME/machine.toml), and this {kind} needs {shares}")
            share = claim(mine)
            mine.write_text(str(shares))
            return share
def call_held(repo, model):
    """Why a call of model the tick starts (a probe, the decider, a writer, a check, a trial, the week) is held now, or "":
    the machine's memory budget is spent, or model's vendor is under its quota floor. A drain holds them all (bug 243)."""
    if not model: return ""
    with contextlib.suppress(Refused, OSError, ValueError, TypeError):
        budget, drawn = memory_use()
        if isinstance(budget, (int, float)) and drawn + 1 > budget:
            return f"the machine's memory budget is spent: its agents hold {drawn} of {budget:g} GB"
    with contextlib.suppress(Refused, OSError, ValueError, TypeError):
        conf = settings(repo)
        if isinstance(floor := conf.get("quota_floor_pct", 5), (int, float)): return vendor_under_floor(repo, conf, model, floor)
    return ""
def isolation(repo, model):
    """The flags, last on its command line, that keep model's CLI to its folder: claude's, or
    isolation.<program> in ceo.toml; None for a program that is no agent CLI and has no login."""
    program = Path(shlex.split(model)[0]).name
    flags = settings(repo).get(f"isolation.{program}", ISOLATION.get(program))
    return None if flags is None else shlex.split(str(flags))
def keep_answer(repo, model):
    """Keep when model last gave a real answer, to stand in for its probe: never in login.json, where this write
    could lose a failure the tick wrote at that moment. Runs and reviews take turns by a lock beside tick.lock,
    so none drops another's time. A failed write only costs a probe: it never changes how a run or review ends."""
    path, answered = repo / ".ceo" / "answered.json", time.time()  # when it came, not when the lock let it through
    with contextlib.suppress(OSError), open(path.with_suffix(".lock"), "a") as turn:
        fcntl.flock(turn, fcntl.LOCK_EX)
        write_json(path, {**read_json(path), model: answered})
def clean(repo, model):
    """The command line (None without a model) and environment model starts with, to see only this
    repository: its CLI's isolation, no kernel credentials, routing only as ceo.toml's keep_env names it."""
    keep = str(settings(repo).get("keep_env", "")).split()
    env = {name: value for name, value in os.environ.items() if name not in _STRIP and (name in keep or name not in ROUTING)}
    return model and shlex.split(model) + (isolation(repo, model) or []), env
def dry_environment(repo):
    """A base proof borrows only the kept tick's named environment, never its Python installation."""
    named = ("PATH", "HOME", "CEO_HOME", *str(settings(repo).get("keep_env", "")).split())
    env = {key: os.environ[key] for key in named if key in os.environ and key not in (*_STRIP, "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")}
    if virtual := os.environ.get("VIRTUAL_ENV"):
        virtual = Path(os.path.abspath(virtual))
        root = virtual.resolve()
        env["PATH"] = os.pathsep.join(part for part in env.get("PATH", "").split(os.pathsep)
                                     if not (Path(os.path.abspath(part)).is_relative_to(virtual)
                                             or Path(part).resolve().is_relative_to(root)))
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="CEO kernel", GIT_COMMITTER_NAME="CEO kernel",
               GIT_AUTHOR_EMAIL="ceo@localhost", GIT_COMMITTER_EMAIL="ceo@localhost")
    return env
def dry_run(repo, slug, base, script, log, timeout, survivors, lock, *, carries=None, **bounded):
    """Run the first before-worker proof once in clone()'s clean copy, keeping its exit and tail."""
    copy = repo / ".ceo" / f"{slug}.dry-run"
    record = {"base": base, "exit_code": None, "output": ""}
    mark(log, f"done-when, on its base {base} in a clean clone: it must fail")
    try:
        try:
            trouble = clone(repo, base, copy, lock)
        except OSError as err:
            trouble = repr(err)
        if trouble:
            record["copy_failed"] = True
            record["output"] = f"no copy of commit {base} could be made: {trouble}"
        else:
            since = log.tell()
            env = runtime.node_env(repo, copy, settings(repo), _scope.carried_env(copy, carries, dry_environment(repo)))
            record["exit_code"] = run_bounded(["bash", "-c", script], copy, log, timeout, survivors, env=env, **bounded)
            log.seek(since)
            record["output"] = "\n".join(log.read().decode("utf-8", errors="replace").splitlines()[-40:])
    except (OSError, ValueError) as err:
        record["output"] = f"the clean copy's done-when could not run: {err}"
    finally:
        shutil.rmtree(copy, ignore_errors=True)
    return record
def crew_of(conf, named, worker=None):
    """Resolve one named builder (under [workers] or a command) and its cross-vendor reviewer."""
    worker = str(conf.get(f"workers.{named}", named)) if worker is None else worker
    vendor = vendor_of(conf, worker, "the order's worker")
    reviewer = conf.get(f"reviewers.{named}", conf.get(f"reviewers.{vendor}"))
    if reviewer is None:  # no line names one: Sol at max reviews every build, never the builder itself
        sol = home() / "bin" / "sol"
        if not os.access(sol, os.X_OK):
            raise Refused(f"no reviewer is named for `{named}` and Sol, the reviewer of every build, is missing: "
                          f"{sol} is no program")
        reviewer = shlex.quote(str(sol))
    reviewer = str(reviewer)
    if vendor_of(conf, reviewer, "its reviewer") == vendor and conf.get("same_vendor_review") is not True:
        raise Refused(f"the order's worker and its reviewer are both of the vendor {vendor}: name another "
                      f"vendor's reviewer for {vendor} under [reviewers] in ceo.toml, or set "
                      "same_vendor_review = true")
    return worker, reviewer
def crew(repo, text, worker=None, reviewer=None, result=None):
    """Resolve the named worker and its cross-vendor reviewer; for a routed result, use the builder that built."""
    named = parse_order(text)[2]
    if not named:
        return worker, reviewer
    conf = settings(repo)
    if result and isinstance(routed := result.get("routed"), str) and " -> " in routed:
        target, built = routed.rsplit(" -> ", 1)[1], result.get("worker")
        return crew_of(conf, target, built if isinstance(built, str) and built else None)
    return crew_of(conf, named)
def excluded(repo):
    """The sparse-checkout patterns that keep the folders ceo.toml's [checkout] exclude lists, evidence
    no test reads, out of a checkout; git still carries them. [] keeps a checkout whole."""
    folders = settings(repo).get("checkout.exclude", [])
    folders = folders if isinstance(folders, list) else [str(folders)]  # one may be named without brackets
    # Escaped, git reads *, ?, [ and \ in a name as themselves: orders/proof[1] keeps orders/proof1.
    literal = [re.sub(r"([*?[\\])", r"\\\1", folder.strip("/")) for folder in folders]
    patterns = [f"!/{folder}/" for folder in literal if folder]
    return ["/*", *patterns] if patterns else []
def checkout(path, patterns, *how):
    """The git steps that check out path, made with --no-checkout, as how says, without what patterns
    keep out: sparse is a matter of the checkout, so no commit or merge made in it changes."""
    sparse = [["-C", str(path), "sparse-checkout", "set", "--no-cone", *patterns]] if patterns else []
    return [*sparse, ["-C", str(path), "checkout", "-q", *how]]
def worktree(repo, path, ref, *options, lock):
    """git worktree add, with its options, of path at ref, checked out as excluded() says; the git that
    failed, else the last that ran."""
    patterns = excluded(repo)
    add = ["worktree", "add", "-q", *options, *(["--no-checkout"] if patterns else []), str(path), ref]
    for step in (add, *(checkout(path, patterns) if patterns else ())):
        done = git(*step, cwd=repo, pass_fds=(lock,))
        if done.returncode:
            break
    return done
def discard(path):
    """Remove path; what a leftover process keeps there is renamed aside in its folder, so the place is free.
    Never raises; set-aside folders a day old are removed. Nothing reads a hidden .<name>.aside-<ns>."""
    path = Path(path)
    shutil.rmtree(path, ignore_errors=True)
    with contextlib.suppress(OSError):
        if os.path.lexists(path):
            os.rename(path, path.with_name(f".{path.name}.aside-{time.time_ns()}"))
    with contextlib.suppress(OSError):  # an unreadable folder holds nothing to clear
        for old in path.parent.glob(".*.aside-*"):
            stamp = re.fullmatch(r"\..+\.aside-([0-9]+)", old.name)
            if stamp and int(stamp[1]) < time.time_ns() - DAY * 10**9:
                shutil.rmtree(old, ignore_errors=True)
def clone(repo, commit, path, lock, url=None, door=False, independent=False):
    """Make path a clean copy of commit, from url (origin) or the repository; return what went wrong,
    or "". A clone shares no branches with the repository; only the door's keeps origin, to push."""
    discard(path)
    common = str((repo / git("rev-parse", "--git-common-dir", cwd=repo).stdout.strip()).resolve())
    main = "" if door else rev(repo, "refs/remotes/origin/main")
    for step in (["clone", "-q", "--no-checkout", *(["--dissociate"] if independent else []), *(["--reference", common, url] if url
                                                     else ["--shared", common]), str(path)],
                 # Dissociation omits objects reachable only through the source's tracking refs.
                 *([["-C", str(path), "fetch", "-q", "--no-tags", common, main]] if independent and main else []),
                 *checkout(path, excluded(repo), "--detach", commit),
                 *([] if door else [["-C", str(path), "remote", "remove", "origin"]]),
                 # Removing origin deletes its tracking refs; restore the fetched comparison bases.
                 *([["-C", str(path), "update-ref", ref, main] for ref in
                    ("refs/heads/main", "refs/remotes/origin/main")] if main else [])):
        # git holds the caller's lock too: a git that outlives a killed caller keeps the next out.
        done = git(*step, cwd=repo, pass_fds=(lock,), timeout=NET)
        if done.returncode:
            return done.stderr.strip() or f"git {step[-2]} failed"
    return ""
def main_fetched(repo, *keep):
    """Whether origin's main reached the folder's refs/remotes/origin/main, where the door reads what landed and what is cut."""
    return git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main", timeout=NET, cwd=repo, pass_fds=keep).returncode == 0
def ran_before(repo, slug):
    """Why a run of slug cannot begin, a worktree, record or branch of a run before it being there, or an empty
    string: none is, or its worker met an api error and it runs again in its worktree."""
    ceo = repo / ".ceo"
    if read_json(ceo / "runs" / slug / "result.json").get("state") == "retry":
        return ""
    for path in (ceo / "wt" / slug, ceo / "runs" / slug):
        if path.exists() and (path != ceo / "runs" / slug or run_recorded(repo, slug)):
            return f"this order has run before: {path.relative_to(repo)} exists"
    return f"this order has run before: its branch order/{slug} exists" if rev(repo, f"refs/heads/order/{slug}") else ""
