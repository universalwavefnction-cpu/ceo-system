from ceo_night import *  # The kernel's own code, its tick restarting onto new code and the jobs that keep ticks alive.
import ceo_waits
from ceo_judged import _same_code, _when, reviews_on
TICK_FLAGS = ("worker", "reviewer", "checker", "every", "timeout")  # what ceo.py keep starts
SETTLE = 2  # seconds between two readings of new code when no pass comes between them
_STARTED_CODE = None  # ({name: sha256}, ceo.py as Python loaded it), from what ceo.py read before its imports
RELEASED = "refs/remotes/origin/released"
FETCH_RELEASED = "+refs/heads/released*:refs/remotes/origin/released*"  # a glob: no released on origin is no failure
TRIAL = "CEO_KERNEL_TRIAL"  # set for a trial's own commands: they fetch, try and move no kernel copy
STEP_WAIT = 3600  # seconds one step of a trial gets
_GIT_IN_PROGRESS = (("MERGE_HEAD", "merge"), ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert"),
                    ("REBASE_HEAD", "rebase"), ("rebase-merge", "rebase"), ("rebase-apply", "rebase"),
                    ("BISECT_LOG", "bisect"), ("BISECT_START", "bisect"), ("sequencer", "git sequence"))

def kernel_code():
    """The bytes of the kernel's own Python files, at its top and in tools/, tests aside: those Git tracks, or all on
    disk where Git does not keep the kernel. OSError when they cannot be listed, or one moves while it is read."""
    base, names = KERNEL.parent, []
    if (base / ".git").exists():
        listed = git("ls-files", "-z", "--full-name", cwd=base, text=False)
        if listed.returncode != 0:
            raise OSError("git ls-files failed")
        names = [os.fsdecode(name) for name in listed.stdout.split(b"\0")]
    if KERNEL.name not in names:
        names = [path.relative_to(base).as_posix() for path in (*base.glob("*.py"), *(base / "tools").rglob("*.py"))]
    return {name: (base / name).read_bytes() for name in names
            if name.endswith(".py") and ("/" not in name or name.startswith("tools/"))
            and not name.split("/")[-1].startswith("test_") and not (base / name).is_dir()}

def _hashes(code):
    return {name: hashlib.sha256(data).digest() for name, data in code.items()}

def _entry_matches_loaded(data):
    loaded = _STARTED_CODE[1]
    try:
        return compile(data, loaded.co_filename, "exec", dont_inherit=True, optimize=sys.flags.optimize) == loaded
    except (SyntaxError, ValueError):
        return False

def set_started_code(code, loaded):
    """Keep what ceo.py read before its imports as the code this tick runs: b"" for the entry when it is no longer
    the one Python loaded."""
    global _STARTED_CODE
    _STARTED_CODE = (_hashes(code), loaded)
    if not _entry_matches_loaded(code.get(KERNEL.name, b"")):
        _STARTED_CODE[0][KERNEL.name] = b""

def started_code():
    """{name: sha256} of the code this tick runs. Read fresh it would hide an update since the start, so only where
    ceo.py kept none (it was imported)."""
    if _STARTED_CODE is not None:
        return dict(_STARTED_CODE[0])
    try:
        return _hashes(kernel_code())
    except OSError:
        return {}

def reap_children(children):
    """Collect finished children, both those this image started and any inherited across exec."""
    for key in [key for key, proc in children.items() if proc.poll() is not None]:
        del children[key]
    by_pid = {getattr(proc, "pid", None): key for key, proc in children.items()}
    while True:
        try:
            pid, status = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            break
        if pid <= 0:
            break
        if (key := by_pid.pop(pid, None)) is not None:
            proc = children.pop(key)
            proc.returncode = os.waitstatus_to_exitcode(status)

def _fetch_due(git_dir, interval):
    """Whether interval seconds passed since the last fetch, on the wall clock or, where it was set back, on the
    monotonic one. ceo-kernel-fetch, the lock, holds the wall clock's stamp alone, as every older kernel reads and
    writes it; its .mono file holds that stamp and the monotonic one, and counts only while the two files agree."""
    def stamps(name):
        with contextlib.suppress(OSError, ValueError):  # none when one of them is no finite number
            found = [float(word) for word in (git_dir / name).read_bytes().split()]
            return found if all(abs(one) < float("inf") for one in found) else []
        return []
    last, both = stamps("ceo-kernel-fetch")[:1], stamps("ceo-kernel-fetch.mono")
    return (interval <= 0 or not last or time.time() - last[0] >= interval
            or both[:-1] == last and time.monotonic() - both[-1] >= interval)

def _stamp_fetch(lock, git_dir):
    wall = f"{time.time():.6f}"
    with contextlib.suppress(OSError):
        os.ftruncate(lock, 0)
        os.pwrite(lock, f"{wall}\n".encode("ascii"), 0)
        write_whole(git_dir / "ceo-kernel-fetch.mono", f"{wall} {time.monotonic():.6f}\n")

def _clean(kernel):
    changed = git("status", "--porcelain", "-uno", cwd=kernel)
    return not changed.returncode and not changed.stdout.strip()

def _in_progress_op(git_dir):
    return next((f"it has an unfinished {what}" for name, what in _GIT_IN_PROGRESS
                 if os.path.lexists(git_dir / name)), None)

def _kernel_block_reason(kernel, git_dir, head, remote_main):
    op, clean = _in_progress_op(git_dir), _clean(kernel)
    sym = git("symbolic-ref", "-q", "HEAD", cwd=kernel)
    if sym.returncode not in (0, 1):
        return False, None
    anc = git("merge-base", "--is-ancestor", head, remote_main, cwd=kernel)
    if op is not None:
        return op, sym.returncode
    if not clean:
        return "it has local changes", sym.returncode
    if sym.returncode == 0 and (ref := sym.stdout.strip()) != "refs/heads/main":
        return f"it is on branch {ref.removeprefix('refs/heads/')}, not main", sym.returncode
    if anc.returncode == 1:
        return "it has local commits not on origin/released", sym.returncode
    if anc.returncode != 0:
        return False, None
    return None, sym.returncode

def _head_matches_locked(kernel, git_dir, head, detached):
    sym = git("symbolic-ref", "-q", "HEAD", cwd=kernel)
    if detached:
        head_ok = sym.returncode == 1
    else:
        head_ok = (sym.returncode == 0 and sym.stdout.strip() == "refs/heads/main"
                   and (not (git_dir / "HEAD").is_file() or (git_dir / "HEAD.lock").exists()))
    return head_ok and rev(kernel, "HEAD") == head and _in_progress_op(git_dir) is None

def _run_ff_tx(kernel, git_dir, head, target_commit, detached, on_prepared):
    """Run an update-ref transaction from head to target_commit while discarding Git's stderr so
    reference hooks cannot block on a full pipe."""
    cmd = ["git", "update-ref", *(["--no-deref"] if detached else []), "--stdin"]
    target = "HEAD" if detached else "refs/heads/main"
    signal.pthread_sigmask(signal.SIG_BLOCK, HELD)
    proc = None
    try:
        try:
            proc = subprocess.Popen(cmd, cwd=kernel, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, start_new_session=True, text=True)
        except OSError:
            return False
        def send(line):
            proc.stdin.write(line + "\n")
            proc.stdin.flush()
            return proc.stdout.readline().strip()
        try:
            if send("start") != "start: ok":
                return False
            proc.stdin.write(f"update {target} {target_commit} {head}\n")
            if send("prepare") != "prepare: ok":
                return False
            if not _head_matches_locked(kernel, git_dir, head, detached) or not on_prepared():
                send("abort")
                return False
            return send("commit") == "commit: ok"
        except (OSError, BrokenPipeError):
            return False
    finally:
        if proc is not None:
            with contextlib.suppress(OSError):
                proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(OSError):
                    os.killpg(proc.pid, signal.SIGTERM)
                with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                    proc.wait(timeout=5)
            with contextlib.suppress(OSError):
                proc.stdout.close()
        signal.pthread_sigmask(signal.SIG_UNBLOCK, HELD)

def _fast_forward(kernel, git_dir, head, remote_main, detached):
    """Fast-forward a clean kernel clone from head to remote_main only while HEAD stays on main or
    detached at head. Holds a git update-ref transaction so concurrent branch switches cannot move
    another branch, and journals the update so a crash after read-tree can finish cleanly."""
    journal = git_dir / "ceo-kernel-ff"
    target = "HEAD" if detached else "refs/heads/main"
    moved_tree = False
    def apply_tree():
        nonlocal moved_tree
        if not _clean(kernel):
            return False
        try:
            write_whole(journal, f"{head} {remote_main} {target}\n")
        except OSError:
            return False
        moved = git("read-tree", "-m", "-u", head, remote_main, cwd=kernel)
        if moved.returncode:
            with contextlib.suppress(OSError):
                journal.unlink()
            return False
        moved_tree = True
        return True
    ok = _run_ff_tx(kernel, git_dir, head, remote_main, detached, apply_tree)
    if ok or moved_tree and git("read-tree", "-m", "-u", remote_main, head, cwd=kernel).returncode == 0:
        with contextlib.suppress(OSError):  # done, or its tree put back: nothing is left to finish
            journal.unlink()
    return ok

def _finish_pending_ff(kernel, git_dir):
    """Finish a fast-forward whose read-tree completed before a crash, only when HEAD, index and
    worktree still match that exact update with no local edits; a journal that no longer applies goes."""
    journal = git_dir / "ceo-kernel-ff"
    try:
        parts = journal.read_text(encoding="ascii", errors="replace").split()
    except OSError:
        return
    if len(parts) == 3 and parts[2] in ("refs/heads/main", "HEAD") and rev(kernel, "HEAD") == parts[0]:
        if _in_progress_op(git_dir):
            return
        ff_head, ff_target, target_ref = parts
        if rev(kernel, ff_target) and not git("merge-base", "--is-ancestor", ff_head, ff_target, cwd=kernel).returncode:
            target_tree = git("rev-parse", "-q", "--verify", f"{ff_target}^{{tree}}", cwd=kernel).stdout.strip()
            if not target_tree:
                return
            def matches_target():
                tree = git("write-tree", cwd=kernel)
                return (tree.returncode == 0 and tree.stdout.strip() == target_tree
                        and git("diff", "--quiet", cwd=kernel).returncode == 0)
            moved = _run_ff_tx(kernel, git_dir, ff_head, ff_target, target_ref == "HEAD", matches_target)
            if not moved and not _clean(kernel):
                return
    with contextlib.suppress(OSError):
        journal.unlink()

def say_once(repo, sentence):
    """One kernel row with this sentence in the project's events, written only when none holds it yet."""
    shown = " ".join(sentence.split())
    if not any(row.get("event") == "kernel" and row.get("sentence") == shown for row in events(repo)[0]):
        with contextlib.suppress(OSError):
            (repo / ".ceo").mkdir(exist_ok=True)
        event(repo, "kernel", "", sentence)

def _release(kernel, git_dir, repo):
    """The kernel's own tick: move origin's released by a fast-forward push to the commit its clean checkout runs,
    once a review started on that commit ended with a verdict other than blocked. A record committed on main since
    (a report, a book row) changes no code it runs: the commit before it stays the one to release, and a review of
    either commit counts for it."""
    head, runs, pushed = rev(kernel, "HEAD"), git_dir / "ceo-kernel-runs", git_dir / "ceo-kernel-released"
    if not head:
        return
    words = []
    with contextlib.suppress(OSError):
        words = runs.read_text(encoding="ascii", errors="replace").split()
    code, since = (words[0], _when(words[-1])) if words else ("", None)
    if not since or code != head and not _same_code(kernel, code, head):
        code, since = head, _when(stamp := now())  # a record that names no kernel runs this commit's code from now on
        with contextlib.suppress(OSError):
            write_whole(runs, f"{head} {stamp}\n")
    with contextlib.suppress(OSError):
        if pushed.read_text(encoding="ascii").strip() == code:
            return
    same = lambda ran: _same_code(kernel, code, ran) or _same_code(kernel, ran, code)
    if not _clean(kernel) or all(verdict in ("blocked", "retry") for verdict in reviews_on(repo, code, since, same)):
        return
    if git("push", "-q", "origin", f"{code}:refs/heads/released", cwd=kernel, timeout=NET,
           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}).returncode == 0:  # never forced: a fast-forward or nothing
        with contextlib.suppress(OSError):
            write_whole(pushed, f"{code}\n")

def _fleet():
    """The folders of the local CEOs of the owner's fleet.json: the board pull runs a kernel copy in each."""
    found = []
    with contextlib.suppress(Exception):  # no fleet, or one that cannot be read: no project named there
        for one in json.loads((home() / "fleet.json").read_text(encoding="utf-8"))["ceos"]:
            if isinstance(one, dict) and "ssh" not in one and isinstance(folder := one.get("folder"), str):
                with contextlib.suppress(OSError, RuntimeError, ValueError):
                    if os.path.isabs(folder := os.path.expanduser(folder)):
                        found.append(str(Path(folder).resolve()))
    return found

def _served(git_dir, repo):
    """repo, then every other project this kernel copy runs (its tick or board said so here) or the owner's fleet
    runs locally, still there: a new commit gets a trial on each before the copy moves to it. Records repo among the
    first."""
    path, here, known = git_dir / "ceo-kernel-projects", str(repo.resolve()), []
    with contextlib.suppress(OSError):
        known = path.read_text(encoding="utf-8", errors="replace").splitlines()
    keep = [one for one in dict.fromkeys(known) if one == here or os.path.isabs(one) and os.path.lexists(Path(one, ".git"))]
    keep += [here] * (here not in keep)
    if keep != known:
        with contextlib.suppress(OSError, UnicodeError):
            write_whole(path, "".join(f"{one}\n" for one in keep))
    keep += [one for one in _fleet() if one not in keep and os.path.lexists(Path(one, ".git"))]
    return [repo, *(Path(one) for one in dict.fromkeys(keep) if one != here)]

def refused_commits(git_dir):
    """The commits this copy refused on trial (or, under an older kernel, went back from): never tried again."""
    with contextlib.suppress(OSError):
        return set((git_dir / "ceo-kernel-refused").read_text(encoding="ascii", errors="replace").split())
    return set()

def _step(code, project, args, log):
    """(passed, what it said) of `ceo.py args` run by the kernel code in folder code, in the project itself."""
    with open(log, "w+b") as out:
        ended = run_bounded([sys.executable, "-B", str(code / "ceo.py"), *args], project, out, STEP_WAIT, [],
                            env={**os.environ, TRIAL: "1"})
        out.seek(0)
        lines = [line.strip() for line in out.read().decode("utf-8", "replace").splitlines() if line.strip()]
    said = f"`ceo.py {' '.join(args)}` exits {'past its clock' if ended is None else ended}"
    return ended == 0, said + (f": {lines[-1][:300]}" if lines else "")

def _trial(kernel, git_dir, served, new):
    """"" when kernel commit new may run every project in served, the first the one that asks, else the step that fails
    under new and passes under the code the copy runs now: `ceo.py status --json` and `ceo.py board --name trial`,
    in the live project, where both only read. A step that passes under new cannot refuse it, so the old code runs a
    step only after it failed. New's code and what a step says stay in a folder of the copy's git dir, removed after."""
    scratch = git_dir / "ceo-trial"
    shutil.rmtree(scratch, ignore_errors=True)
    try:
        (code := scratch / "kernel").mkdir(parents=True)
        tree = subprocess.Popen(["git", "archive", "--format=tar", new], cwd=kernel, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)
        unpacked = subprocess.run(["tar", "-xf", "-", "-C", str(code)], stdin=tree.stdout, capture_output=True)
        tree.stdout.close()
        if tree.wait() or unpacked.returncode:
            return ""  # new cannot be read out: it is not refused for that
        for project in served:
            for args in (["status", "--json"], ["board", "--name", "trial"]):
                with contextlib.suppress(OSError, subprocess.SubprocessError):  # a step that cannot run refuses nothing
                    passed, said = _step(code, project, args, scratch / "new.log")
                    if not passed and _step(kernel, project, args, scratch / "old.log")[0]:
                        return said + ("" if project == served[0]
                                       else f", in the project {project}, which this copy runs too")
        return ""
    except OSError:
        return ""
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

def _overwrites(kernel, target):
    """Why checking out target in the kernel copy would write over a file Git does not keep at its HEAD (an ignored
    or untracked one, which a checkout overwrites or refuses), or "" when it would not. A folder where target has a
    file is Git's to remove when it holds only files Git keeps at HEAD."""
    diff = git("diff", "--name-status", "-z", "--no-renames", "HEAD", target, "--", cwd=kernel, text=False)
    words = [os.fsdecode(word) for word in diff.stdout.split(b"\0")]
    pairs = list(zip(words[::2], words[1::2]))
    kept = {name for status, name in pairs if status != "A"}  # tracked at HEAD: Git's to replace
    for name in (name for status, name in pairs if status == "A"):
        parts = name.split("/")
        for end in range(1, len(parts) + 1):
            at = kernel / (seen := "/".join(parts[:end]))
            if seen not in kept and os.path.lexists(at) and (end == len(parts) or at.is_symlink() or not at.is_dir()) and (
                    at.is_symlink() or not at.is_dir() or not _only_kept(kernel, at, kept)):
                return f"{target[:12]} tracks {seen}, which is here and which Git does not keep"
    return ""

def _only_kept(kernel, folder, kept):
    """Whether every file and link under folder is one Git keeps at HEAD (in kept), and every folder there holds one."""
    for at, dirs, files in os.walk(folder):
        names = [*files, *(name for name in dirs if os.path.islink(os.path.join(at, name)))]
        if not names and not dirs or any(Path(at, name).relative_to(kernel).as_posix() not in kept for name in names):
            return False
    return True

def build_checkout(kernel, project):
    """True when a .ceo anywhere in the kernel's path makes it a build checkout (door, wt/<slug>, review/<slug>/...).
    A .ceo says nothing only for scratch fixtures: the kernel sits inside a checkout found below that .ceo, the
    first one on its way down, and the project sits in that same checkout. Two siblings under one .ceo share none."""
    parts = kernel.parts
    for at, part in enumerate(parts):
        if part != ".ceo":
            continue
        for end in range(at + 2, len(parts) + 1):
            try:
                os.lstat(Path(*parts[:end], ".git"))  # a .git entry; no Git is run
                break
            except FileNotFoundError:
                pass
            except OSError:
                return True  # cannot be told
        else:
            return True
        if end == len(parts) or project.parts[:end] != parts[:end]:
            return True
    return False

def update_kernel(repo, report=True):
    """Fetch origin's released for a separate kernel clone at most once per kernel_fetch_minutes and fast-forward
    when clean and on main or a detached ancestor of origin/released, never back; the kernel's own tick moves
    released (_release). Stamps live in the clone's git dir."""
    kernel = KERNEL.parent
    try:
        resolved, project = kernel.resolve(), repo.resolve()
    except OSError:
        return
    if os.environ.get(TRIAL) or build_checkout(resolved, project):  # a trial's own commands move nothing
        return  # under a .ceo (door, wt/<slug>, review/<slug>/baseline): a build checkout, never moved
    if resolved == project:
        git_dir = git("rev-parse", "--absolute-git-dir", cwd=kernel).stdout.strip()
        if report and git_dir and origin(kernel):
            _release(kernel, Path(git_dir), repo)
        return
    probe = git("rev-parse", "--show-toplevel", "--absolute-git-dir", cwd=kernel)
    parts = probe.stdout.splitlines() if probe.returncode == 0 else []
    if len(parts) < 2 or os.path.realpath(parts[0]) != str(resolved) or not origin(kernel):
        return
    git_dir = Path(parts[1])
    interval = ceo_waits.minutes(repo, "kernel_fetch_minutes", 60) * 60
    try:
        lock = claim(git_dir / "ceo-kernel-fetch")
    except OSError:
        return
    if lock is None:
        return
    try:
        _finish_pending_ff(kernel, git_dir)
        served = _served(git_dir, repo)  # each project this copy runs gets its own trial of a new commit
        if due := _fetch_due(git_dir, interval):
            _stamp_fetch(lock, git_dir)
            fetched = git("fetch", "-q", "--prune", "origin", FETCH_RELEASED,
                          cwd=kernel, timeout=NET, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
            _stamp_fetch(lock, git_dir)
            if fetched.returncode:
                return
        elif not report:
            return
        released, head = rev(kernel, RELEASED), rev(kernel, "HEAD")
        if not released and head and report:  # one row, the first time: the sentence names no commit
            say_once(repo, f"the kernel clone {kernel} was not moved: origin has no released branch, "
                           "which only the kernel's own tick moves")
        if not released or not head or head == released:
            return
        why, sym_rc = _kernel_block_reason(kernel, git_dir, head, released)
        if why is False:
            return
        if why is None:
            if not due or released in (refused := refused_commits(git_dir)):
                return  # a refused commit is never tried again; a newer released is
            if not (why := _overwrites(kernel, released)):  # an ignored file a move would write over
                if refusal := _trial(kernel, git_dir, served, released):
                    with contextlib.suppress(OSError):
                        write_whole(git_dir / "ceo-kernel-refused", "\n".join(sorted({*refused, released})) + "\n")
                    say_once(repo, f"the kernel clone {kernel} stays at {head[:12]}: {released[:12]} "
                                   f"failed a step of its trial that its old code passes: {refusal}")
                    return
                if _fast_forward(kernel, git_dir, head, released, detached=(sym_rc != 0)):
                    return
                head_now = rev(kernel, "HEAD")
                if not head_now or head_now == released:
                    return
                why, _ = _kernel_block_reason(kernel, git_dir, head_now, released)
                if not why:
                    return
        if report:
            say_once(repo, f"the kernel clone {kernel} was not moved to {released[:12]}: {why}")
    finally:
        os.close(lock)

def restart_kernel(repo, children, started, rejected, seen=None, stops=()):
    """At a pass's end, exec changed, compilable code even while work runs. stops: the errors that cut it short."""
    try:
        code = kernel_code()
    except OSError:
        return  # a file moving while read is checked again next pass
    current = _hashes(code)
    for name in [name for name in started if name not in code and os.path.lexists(KERNEL.parent / name)]:
        del started[name]  # read at the start with all on disk, but Git does not track it: none of the kernel's code
    changed = sorted(name for name in started.keys() | current.keys() if started.get(name) != current.get(name)
                     and not (started.get(name) == b"" and name in code and _entry_matches_loaded(code[name])))
    content = frozenset(current.items())
    if seen is not None:
        previous, seen[:] = seen[:], [content]
        if previous != [content]:  # new code runs only once read alike twice in a row, never a pull caught mid-write
            if changed and any(isinstance(err, (FileNotFoundError, ImportError)) for err in stops):
                time.sleep(SETTLE)  # the old code would only miss the dropped file again: read now, not next pass
                restart_kernel(repo, children, started, rejected, seen)
            return
    if not changed or content in rejected:
        return
    for name in changed:
        if name not in code:
            continue  # a removed file is a change too; nothing remains to compile
        try:
            compile(code[name], str(KERNEL.parent / name), "exec")
        except (SyntaxError, ValueError) as err:
            print(f"ceo: the kernel's new code does not compile ({name}: {err}), "
                  "so this tick keeps running its old code", flush=True)
            rejected.add(content)
            return
    line = f"the kernel's code changed ({', '.join(changed)}), so this tick restarts"
    print(f"ceo: {line}")
    event(repo, "restarted", "", line)
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, [sys.executable, *sys.argv])

def keep(args):
    """Write the agent that keeps this repository's tick alive, with the flags of its last start, and print
    the one command loading it; --remove deletes it. The kernel never loads one itself."""
    repo = toplevel()
    name, saved = slugify(repo.name), read_json(repo / ".ceo" / "tick.json")
    name = name[:200] + "-" + hashlib.sha256(os.fsencode(repo)).hexdigest()[:12]  # room for write_whole's temp name
    try:
        conf = settings(repo)
    except Refused:
        if not args.remove:
            raise
        conf = {}  # --remove still takes the tick's agent away when ceo.toml cannot be read
    # What keep_env names a hand start keeps for its models, and so does the agent; --remove needs none.
    named = [] if args.remove else str(conf.get("keep_env", "")).split()
    env = {key: os.environ[key] for key in ("PATH", "CEO_HOME", *named) if key in os.environ}
    if not (args.remove or saved.get("every")):
        raise Refused("no tick has started here with --every, so there is no tick to keep alive")
    cmd = [sys.executable, str(KERNEL), "tick", *(f"--{flag}={saved[flag]}" for flag in TICK_FLAGS
                                                  if saved.get(flag) is not None)]
    keep_one(args, repo, name, cmd, repo / ".ceo" / "tick.log", env)
    return keep_heartbeat(args, repo, name, repo / ".ceo" / "heartbeat.log", env)

def keep_one(args, repo, name, cmd, log, env):
    """The agent ceo.<name>, which keeps cmd alive in repo (_keep_job writes or removes it)."""
    # Interactive: otherwise launchd runs the tick, and every check it starts, below a terminal's priority.
    agent = {"KeepAlive": True, "RunAtLoad": True, "ProcessType": "Interactive"}
    # Only the tick goes when it stops: what it started lives in sessions of its own.
    return _keep_job(args, repo, ("ceo", name), cmd, log, env, agent,
                     after="Restart=always\nRestartSec=10\nKillMode=process\n")

def keep_heartbeat(args, repo, name, log, env):
    """The 2-minute heartbeat job beside the tick's (_keep_job writes or removes it)."""
    service = f"ceo.{name}" if sys.platform == "darwin" else f"ceo-{name}.service"
    cmd = [sys.executable, str(KERNEL), "heartbeat", f"--service={service}"]
    return _keep_job(args, repo, ("ceo", name, "heartbeat"), cmd, log, env, {"StartInterval": 120},
                     before="Type=oneshot\n",
                     timer="[Timer]\nOnActiveSec=2min\nOnUnitActiveSec=2min\n\n[Install]\nWantedBy=timers.target\n")

def _keep_job(args, repo, label, cmd, log, env, agent, before="", after="", timer=""):
    """Write the job that runs cmd in repo, logging to log, and print the one command loading it; --remove deletes
    it. On macOS a launchd agent with agent's keys, else a systemd unit with the lines before and after its command,
    and its timer when it has one."""
    if sys.platform == "darwin":
        name = ".".join(label)
        shown = Path.home() / "Library" / "LaunchAgents" / f"{name}.plist"
        files = {shown: plistlib.dumps({**agent, "Label": name, "ProgramArguments": cmd, "WorkingDirectory": str(repo),
                                        "EnvironmentVariables": env, "StandardOutPath": str(log),
                                        "StandardErrorPath": str(log)}).decode()}
        load = f"launchctl bootstrap gui/{os.getuid()} {shlex.quote(str(shown))}"
        unload = f"launchctl bootout gui/{os.getuid()}/{name}"
    else:  # systemd's quoting: C escapes in double quotes, % doubled, and $ where it expands
        spec = lambda text: str(text).replace("%", "%%")
        word = lambda text: '"' + re.sub(r'([\\"])', r"\\\1", spec(text)) + '"'
        unit = Path.home() / ".config" / "systemd" / "user" / f"{'-'.join(label)}.service"
        files = {unit: f"[Service]\n{before}WorkingDirectory={spec(repo)}\n"
                 + "".join(f"Environment={word(f'{key}={value}')}\n" for key, value in env.items())
                 + f"ExecStart={' '.join(word(part).replace('$', '$$') for part in cmd)}\n{after}"
                 f"StandardOutput=append:{spec(log)}\nStandardError=append:{spec(log)}\n"
                 + ("" if timer else "\n[Install]\nWantedBy=default.target\n")}
        if timer:
            files[unit.with_suffix(".timer")] = timer
        shown = [*files][-1]  # what is enabled: a timer starts its unit
        # Lingering keeps the user's services, and so the tick, running after the last login ends.
        load = f"systemctl --user daemon-reload && systemctl --user enable --now {shown.name} && loginctl enable-linger"
        unload = f"systemctl --user stop {shown.name}; systemctl --user disable {shown.name}"
    for path, text in files.items():
        if args.remove:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_whole(path, text)
    print(f"ceo: removed {shown}; while it is loaded, stop it with: {unload}" if args.remove
          else f"ceo: wrote {shown}; load it with: {load}")
    return 0
