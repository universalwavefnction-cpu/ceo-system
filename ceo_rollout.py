"""A new kernel reaches one project first: released moves only from the kernel's own tick, after a review on the
code it runs; a separate copy tries a new released commit on its own project before it moves to it, and goes back by
itself when its project then blocks or fails on it."""
import contextlib, json, os, re, shutil, signal, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
from ceo_base import NET, claim, event, events, git, held, home, now, read_json, rev, settings, write_whole

RELEASED = "refs/remotes/origin/released"
FETCH = "+refs/heads/released*:refs/remotes/origin/released*"  # a glob: no released on origin is no failure
NO_RELEASED = "origin has no released branch, which only the kernel's own tick moves"
TRIAL = "CEO_KERNEL_TRIAL"  # set for a trial's own commands: they fetch, try and move no kernel copy
WAIT = 3600  # seconds one step of a trial gets
BOX = """import json, subprocess, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from tools import replay_box
try:
    box, env = replay_box.prepare(Path(sys.argv[2]), json.loads(sys.argv[4]), repo=Path(sys.argv[3]))
except Exception as err:
    sys.exit(f"the replay box could not start: {err!r}")
sys.exit(subprocess.run([*box, sys.argv[5]], cwd=sys.argv[2], env=env, stdin=subprocess.DEVNULL).returncode)
"""


def say_once(repo, sentence):
    """One kernel row with this sentence in the project's events, written only when none holds it yet."""
    shown = " ".join(sentence.split())
    if not any(row.get("event") == "kernel" and row.get("sentence") == shown for row in events(repo)[0]):
        with contextlib.suppress(OSError):
            (repo / ".ceo").mkdir(exist_ok=True)
        event(repo, "kernel", "", sentence)


def _when(text):
    with contextlib.suppress(TypeError, ValueError):
        at = datetime.fromisoformat(text)
        return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).replace(microsecond=0)
    return None


def _since(path):
    """The words a file in the git dir holds, its last a moment, or () when it holds none."""
    with contextlib.suppress(OSError):
        words = path.read_text(encoding="ascii", errors="replace").split()
        if len(words) >= 2 and (at := _when(words[-1])):
            return (*words[:-1], at)
    return ()


def ran(kernel, before=None):
    """What a review records of the kernel code it runs: the commit its checkout has, and the files changed there from
    it (Git's own status, untracked files aside, as on every move); with before, the record at its start, what it
    ran start to end, a commit that moved meanwhile among the changes unless it only added records (a report, a book
    row) to the one it started on: that runs the same code."""
    head, changed = rev(kernel, "HEAD"), git("status", "--porcelain", "-z", "-uno", cwd=kernel, text=False)
    found = {os.fsdecode(one[3:]) for one in changed.stdout.split(b"\0") if one[3:]} if not changed.returncode else {"?"}
    if before is not None:
        start = before.get("kernel")
        moved = head != start and not (isinstance(start, str) and head and _same_code(kernel, start, head))
        found |= set(before.get("kernel_changes") or ()) | ({f"HEAD {head}"} if moved else set())
        head = before.get("kernel")
    return {"kernel": head, "kernel_changes": sorted(found)}


def reviews_on(repo, commit, since, same=lambda ran: False):
    """(verdict, reason) of each ended review that ran kernel commit, or a commit same says runs its code, as its
    record says (ceo_review keeps it), or, in a record that does not say, that started after the second of since: the
    first ended first. A review that ran the commit with local changes ran other code: it is none of them."""
    found = []
    for path in (repo / ".ceo" / "runs").glob("*/review.json"):
        record = read_json(path)
        started, ended, ran = _when(record.get("started")), _when(record.get("ended")), record.get("kernel")
        mine = ran == commit or same(ran) if isinstance(ran, str) and ran else started and started > since
        if ended and not record.get("kernel_changes") and mine:
            found.append((ended, str(record.get("verdict")), str(record.get("reason"))))
    return [(verdict, reason) for _, verdict, reason in sorted(found)]


def _clean(kernel):
    changed = git("status", "--porcelain", "-uno", cwd=kernel)
    return not changed.returncode and not changed.stdout.strip()


def _same_code(kernel, old, new):
    """Whether commit new only adds records to old, as main's report and book rows do: old is its ancestor and every
    file changed since is Markdown or JSONL, which the kernel reads and never runs."""
    if not re.fullmatch("[0-9a-f]{40,64}", old) or git("merge-base", "--is-ancestor", old, new, cwd=kernel).returncode:
        return False
    diff = git("diff", "--name-only", "-z", "--no-renames", old, new, "--", cwd=kernel, text=False)
    return not diff.returncode and all(one.endswith((b".md", b".jsonl")) for one in diff.stdout.split(b"\0") if one)


def _either_way(kernel, one, other):
    """Whether two commits run the same code, the later only adding records to the earlier, in either order."""
    return _same_code(kernel, one, other) or _same_code(kernel, other, one)


def release(kernel, git_dir, repo):
    """The kernel's own tick: move origin's released by a fast-forward push to the commit its clean checkout runs,
    once a review started on that commit ended with a verdict other than blocked. A record committed on main since
    (a report, a book row) changes no code it runs: the commit before it stays the one to release, and a review of
    either commit counts for it."""
    head, runs, pushed = rev(kernel, "HEAD"), git_dir / "ceo-kernel-runs", git_dir / "ceo-kernel-released"
    if not head:
        return
    if (seen := _since(runs))[:1] != (head,) and not (len(seen) == 2 and _same_code(kernel, seen[0], head)):
        seen = (head, _when(stamp := now()))  # a record that names no kernel runs this commit's code from now on
        with contextlib.suppress(OSError):
            write_whole(runs, f"{head} {stamp}\n")
    head = seen[0]
    with contextlib.suppress(OSError):
        if pushed.read_text(encoding="ascii").strip() == head:
            return
    if not _clean(kernel) or all(verdict in ("blocked", "retry") for verdict, _ in reviews_on(
            repo, head, seen[-1], lambda ran: _either_way(kernel, head, ran))):
        return
    if git("push", "-q", "origin", f"{head}:refs/heads/released", cwd=kernel, timeout=NET,
           env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}).returncode == 0:  # never forced: a fast-forward or nothing
        with contextlib.suppress(OSError):
            write_whole(pushed, f"{head}\n")


def fleet():
    """The folders of the local CEOs of the owner's fleet.json: the board pull runs a kernel copy in each."""
    found = []
    with contextlib.suppress(Exception):  # no fleet, or one that cannot be read: no project named there
        for one in json.loads((home() / "fleet.json").read_text(encoding="utf-8"))["ceos"]:
            if isinstance(one, dict) and "ssh" not in one and isinstance(folder := one.get("folder"), str):
                with contextlib.suppress(OSError, RuntimeError, ValueError):
                    if os.path.isabs(folder := os.path.expanduser(folder)):
                        found.append(str(Path(folder).resolve()))
    return found


def projects(git_dir, repo):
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
    keep += [one for one in fleet() if one not in keep and os.path.lexists(Path(one, ".git"))]
    return [repo, *(Path(one) for one in dict.fromkeys(keep) if one != here)]


def refused(git_dir):
    """The commits this copy refused on trial or went back from: never tried again."""
    with contextlib.suppress(OSError):
        return set((git_dir / "ceo-kernel-refused").read_text(encoding="ascii", errors="replace").split())
    return set()


def refuse(git_dir, commit):
    with contextlib.suppress(OSError):
        write_whole(git_dir / "ceo-kernel-refused", "".join(f"{one}\n" for one in sorted(refused(git_dir) | {commit})))


def _run(argv, cwd, log):
    """The exit of argv in its own session, None past WAIT seconds; its output goes to log."""
    with open(log, "wb") as out:
        try:
            proc = subprocess.Popen(argv, cwd=cwd, env={**os.environ, TRIAL: "1"}, stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=out, start_new_session=True)
        except OSError as err:
            out.write(str(err).encode())
            return 127
        try:
            return proc.wait(timeout=WAIT)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            return None


def project_command(repo, folder):
    """What the project itself checks: its ./gate.sh when its main has one, else its newest merged order's done-when."""
    if (folder / "gate.sh").is_file():
        return "./gate.sh"
    with contextlib.suppress(Exception):  # a project whose orders cannot be read has no command to try
        from ceo_orders import order_snapshot, parse_order
        orders = order_snapshot(repo)
        if merged := {path: one["merged"] for path, one in orders.items() if one.get("merged") and not one.get("unread")}:
            return parse_order(orders[_newest(repo, merged)]["text"])[1]
    return None


def _newest(repo, merged):
    """Of {order path: the commit it merged as}, the order merged last: its commit comes first on the history of
    them all (a descendant before its ancestors, then the later date); the highest name when none can be read."""
    asked = {path: sha for path, sha in merged.items() if isinstance(sha, str) and re.fullmatch("[0-9a-fA-F]{4,64}", sha)}
    found = git("cat-file", "--batch-check=%(objectname)", cwd=repo, input="".join(f"{sha}^{{commit}}\n" for sha in asked.values()))
    full = {path: sha for path, sha in zip(asked, found.stdout.splitlines()) if re.fullmatch("[0-9a-f]{40,64}", sha)}
    last = git("rev-list", "-n1", "--topo-order", *sorted(set(full.values())), "--", cwd=repo).stdout.strip() if full else ""
    return max([path for path, sha in full.items() if sha == last] or merged)


def _copy(repo, folder):
    """A copy of project repo in folder, for a trial's own commands to read and write instead of the live project: its
    git dir without its objects (borrowed through alternates), worktrees or locks, the files Git shows or ignores, the
    folders it ignores whole (as a .venv), and its .ceo without build checkouts. A link is copied as a link, but one
    that leads into the project leads into the copy, and one to a file outside it that is no program is copied as
    that file: what a trial writes through a link stays in the copy. False when repo has no git dir of its own."""
    source = repo / ".git"
    if source.is_symlink() or not source.is_dir():
        return False
    def plain(at, name):  # a file, a link or a folder that is no checkout of its own: no socket, pipe or worktree
        return (os.path.islink(one := os.path.join(at, name)) or os.path.isfile(one)
                or os.path.isdir(one) and not os.path.lexists(os.path.join(one, ".git")))
    def leave(top, skip):
        return lambda at, names: {name for name in names if not plain(at, name) or at == os.fspath(top) and name in skip
                                  or top == source and name.endswith(".lock")}
    for top, skip in ((source, ("objects", "worktrees", "modules", "lfs")), (repo / ".ceo", ("wt", "review", "door"))):
        with contextlib.suppress(shutil.Error):  # a file that went while it was copied stays out
            if top.is_dir():
                shutil.copytree(top, folder / top.name, symlinks=True, ignore=leave(top, skip))
    (folder / ".git" / "objects" / "info").mkdir(parents=True)
    (folder / ".git" / "objects" / "info" / "alternates").write_text(f"{(source / 'objects').resolve()}\n")
    for args in (("--cached", "--others"), ("--others", "--ignored", "--directory")):
        listed = git("ls-files", "-z", *args, "--exclude-standard", cwd=repo, text=False)
        for name in {os.fsdecode(one) for one in listed.stdout.split(b"\0") if one}:
            if name.split("/")[0] in (".git", ".ceo"):
                continue
            with contextlib.suppress(OSError, shutil.Error):
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                if not name.endswith("/") and ((at := repo / name).is_symlink() or at.is_file()):
                    shutil.copy2(at, folder / name, follow_symlinks=False)
                elif name.endswith("/") and plain(*os.path.split(os.path.join(repo, name.rstrip("/")))):
                    shutil.copytree(repo / name, folder / name, symlinks=True, ignore=leave(repo / name, ()))
    _relink(repo, folder)
    return True


def _relink(repo, folder):
    """Each link of the copy in folder that leads into project repo leads to the same place in the copy; one that leads
    to a file outside it which is no program becomes a copy of that file."""
    top = os.path.realpath(repo)
    for at, dirs, files in os.walk(folder):
        for name in [*dirs, *files]:
            if not os.path.islink(link := os.path.join(at, name)):
                continue
            target = os.path.realpath(os.path.join(repo, os.path.relpath(link, folder)))
            with contextlib.suppress(OSError, shutil.Error):
                if target == top or target.startswith(top + os.sep):
                    os.unlink(link)
                    os.symlink(os.path.join(folder, os.path.relpath(target, top)), link)
                elif os.path.isfile(target) and not os.access(target, os.X_OK):
                    os.unlink(link)
                    shutil.copy2(target, link)


@contextlib.contextmanager
def _held(repo, copy):
    """The locks of the copy's .ceo held for as long as their live ones are: the trial's commands see the agents
    at work in the project, as a running review, as they are."""
    fds = []
    try:
        for at, _, files in os.walk(copy / ".ceo"):
            for name in files:
                mine = Path(at, name)
                live = repo / mine.relative_to(copy)
                if (name.endswith(".lock") or mine.parent.name == "locks" and mine.suffix != ".json") and held(live):
                    with contextlib.suppress(OSError):
                        fds.append(claim(mine))
        yield
    finally:
        for fd in fds:
            if fd is not None:
                os.close(fd)


def _step(code, repo, work, name, conf):
    """(passed, what it said) of one step of a trial under the kernel code in folder code; work holds its scratch."""
    work.mkdir(exist_ok=True)
    log, folder, copy = work / f"{name}.log", work / "project", work / "copy"
    if name != "gate":  # in a copy of the project, made once for the steps under this code: the project stays as it is
        try:
            if not copy.is_dir() and not _copy(repo, copy):
                return True, ""
        except OSError:  # no copy to try it in: nothing to try
            return True, ""
        args = ["status", "--json"] if name == "status" else ["board", "--name", "trial"]
        with _held(repo, copy):
            said, ended = f"`ceo.py {' '.join(args)}`", _run([sys.executable, "-B", str(code / "ceo.py"), *args], copy, log)
    elif git("clone", "-q", "--no-hardlinks", "--branch", "main", str(repo), str(folder), cwd=work).returncode or (
            command := project_command(repo, folder)) is None:
        return True, ""  # no clean checkout of main, or no command of its own: nothing to try
    else:  # a clone with its own .git, where prepare() puts the box's private home
        said = f"`{command.strip().splitlines()[0][:80]}` through its replay box in a clean checkout of main"
        ended = _run([sys.executable, "-B", "-c", BOX, str(code), str(folder), str(repo), conf, command], work, log)
    shutil.rmtree(folder, ignore_errors=True)
    with contextlib.suppress(OSError):
        lines = [line.strip() for line in log.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
        said += f" exits {'past its clock' if ended is None else ended}" + (f": {lines[-1][:300]}" if lines else "")
    return ended == 0, said


def trial(kernel, git_dir, repo, new):
    """"" when kernel commit new may run this project and every other one this copy runs, else the step that fails
    under new and passes under the code the copy runs now: `ceo.py status --json` and `ceo.py board --name trial` in
    a copy of the project, then the project's own command through the replay box in a clean checkout of its main.
    A step that passes under new cannot refuse it, so the old code runs a step only after it failed, in a fresh copy.
    All of it happens in a scratch folder in the copy's git dir, removed after: copy and projects stay as they are."""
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
        for project in projects(git_dir, repo):
            conf = "{}"
            with contextlib.suppress(Exception):
                conf = json.dumps(settings(project), default=str)
            for name in ("status", "board", "gate"):
                passed, said = _step(code, project, scratch / "new", name, conf)
                shutil.rmtree(scratch / "old", ignore_errors=True)
                if not passed and _step(kernel, project, scratch / "old", name, conf)[0]:
                    return said + ("" if project == repo else f", in the project {project}, which this copy runs too")
            shutil.rmtree(scratch / "new", ignore_errors=True)
        return ""
    except OSError:
        return ""
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def moved(git_dir, new, old):
    """Watch the copy on new until its project's first review there ends with a verdict other than blocked."""
    with contextlib.suppress(OSError):
        write_whole(git_dir / "ceo-kernel-watch", f"{new} {old} {now()}\n")


def watch(kernel, git_dir, repo, failed=""):
    """Send a copy on watch back to the commit it came from when its project's review there was blocked because its
    replay could not start, or a tick pass failed on it; True once it went back. new is then refused for good."""
    from ceo_review import NO_REPLAY
    path = git_dir / "ceo-kernel-watch"
    if len(seen := _since(path)) != 3:
        return False
    new, old, since = seen
    if rev(kernel, "HEAD") != new:
        path.unlink(missing_ok=True)  # moved on by other hands: nothing left to watch
        return False
    cause = ""
    for verdict, reason in reviews_on(repo, new, since):  # first: a review that ended there ends the watch
        if verdict in ("blocked", "retry") and NO_REPLAY in reason:  # heal() turns such a block into a retry
            cause = f"its project's review was blocked: {reason}"
            break
        if verdict not in ("blocked", "retry"):
            path.unlink(missing_ok=True)  # its project's first review there ended: the copy stays, whatever fails later
            return False
    if not (cause := cause or failed and f"a tick pass failed on it: {failed}") or not _clean(kernel) or not rev(kernel, old):
        return False  # a copy with local changes is left alone, as on every move
    if over := overwrites(kernel, old):
        say_once(repo, f"the kernel clone {kernel} did not go back from {new[:12]} to {old[:12]}: {over}")
        return False
    if git("checkout", "-q", "--detach", old, cwd=kernel).returncode:
        return False
    refuse(git_dir, new)
    path.unlink(missing_ok=True)
    say_once(repo, f"the kernel clone {kernel} went back from {new[:12]} to {old[:12]}: {cause}")
    return True


def overwrites(kernel, target):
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
