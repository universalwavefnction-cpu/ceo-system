"""One pen per project. A living CEO chat keeps its clock, the file's mtime, fresh with `ceo.py pen`; a headless holder
(the decider) holds its flock instead and never moves that clock. While either holds it, the guard and the decider only
look. The file is written in place through its own descriptor: a flock lives on the inode, which os.replace swaps.
A headless ruling reads the clock again where it saves to main (`Saving.check`), under the pen's turn lock (TURN), held
to the end of that push, and saves nothing while it is fresh (`Held`). A beat that wakes a clock and a headless take
turn under that lock too: no save that read the clock stale lands after a chat's pen is fresh, and no take writes an old
clock back over a chat's beat. What a ruling checks before its save (a gate run may take half an hour) holds none of these
locks, and so no beat. A chat goes on only with a fresh pen: a beat that cannot make it fresh says so, and
the chat's hook then stops the chat (`main`)."""
import contextlib, fcntl, json, os, stat, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path
STALE, PEN = 20 * 60, Path(".ceo") / "locks" / "ceo-pen.lock"  # a chat's clock this old is no chat's
SAVE, NEAR = Path(".ceo") / "record.lock", 60  # the record lock; a beat on a clock this near STALE, or older, wakes it
TURN = Path(".ceo") / "locks" / "ceo-pen.turn"  # a ruling's clock read to its push's end; a waking beat; a take
WAIT = 300  # seconds a waking beat waits for a ruling's push in flight, as long as that push gets (ceo_base.NET)
STOPPED = ("ceo: a ruling's save to main has been in flight over {} s and may still land on main, so this chat's pen is not "
           "fresh: the chat stops here. Send your message again once that save lands.")


class Held(Exception):
    """A living chat's pen is fresh: a headless ruling saves nothing on main beside it."""


def locked(fd, how=fcntl.LOCK_EX):
    """Whether this descriptor got the flock, without waiting."""
    try: fcntl.flock(fd, how | fcntl.LOCK_NB)
    except BlockingIOError: return False
    return True


def write(fd, who, **more):
    keep(fd, dict(holder=who, pid=os.getpid(), since=datetime.now(timezone.utc).isoformat(timespec="seconds"), **more))


def keep(fd, record): os.ftruncate(fd, os.pwrite(fd, (json.dumps(record) + "\n").encode(), 0))


def written(fd):
    """The record in the pen, {} when none reads; its "chat": whether a chat ever kept this pen, whoever wrote it last."""
    with contextlib.suppress(OSError, ValueError, TypeError):
        return {**(found := json.loads(os.pread(fd, 4096, 0))), "chat": found.get("holder") == "chat" or found.get("chat") is True}
    return {}


def holder(repo):
    """The name a headless holder wrote while another process holds the flock, "chat" while the clock is under STALE
    old, else ""; it never creates the file."""
    try: fd = os.open(repo / PEN, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError: return ""
    try:
        if not locked(fd, fcntl.LOCK_SH):
            return str(written(fd).get("holder") or "a holder")
        return "chat" if time.time() - os.fstat(fd).st_mtime < STALE else ""
    finally: os.close(fd)


def clock(repo):
    """The pen's clock, whoever holds its flock: 0, as a dropped one's, for no pen; it never creates the file."""
    with contextlib.suppress(OSError):
        if stat.S_ISREG((found := os.stat(repo / PEN, follow_symlinks=False)).st_mode):
            return found.st_mtime
    return 0


def fresh(repo, margin=0):
    """Whether a chat's clock is under STALE (less margin) old, whoever holds the flock (the decider reads it so, holding
    it)."""
    return time.time() - clock(repo) < STALE - margin


def put_down(repo):
    """Whether the last chat that kept this pen ended (`drop`), whoever held it since. A pen no chat kept tells of none: many keep none."""
    try: fd = os.open(repo / PEN, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError: return False
    try: return not clock(repo) and written(fd).get("chat", False)
    finally: os.close(fd)


@contextlib.contextmanager
def turn(repo, wait, said=""):
    """TURN held, once no ruling's save holds it: yields True, or False when wait seconds pass first (said, given, goes to
    stderr once a wait begins). Its holders keep it for a moment (a beat, a take) or from a ruling's clock read to the end
    of that push (Saving), never through what a ruling checks before; .ceo is there: every caller made .ceo/locks."""
    fd, end = os.open(repo / TURN, os.O_RDWR | os.O_CREAT, 0o644), time.monotonic() + wait
    try:
        while not locked(fd):
            if time.monotonic() >= end:
                return (yield False)
            if said: said = print(said, file=sys.stderr, flush=True)  # once
            time.sleep(0.05)
        yield True
    finally: os.close(fd)


class Saving:
    """A headless ruling's save to main, opened around it (record_on_main, given keep=(fd,)). check(why), where the ruling
    has its writes and is about to save them, takes TURN, waiting out a beat or a take (each a moment), reads the clock and
    raises Held(why) while it is fresh; TURN stays held, here and in each git given fd, to the end of the push. free(),
    where the ruling starts building its save again (a push that did not land), gives TURN back: what it reads before its
    next clock read holds no beat."""
    def __init__(self, repo):
        self.repo = repo
        (repo / TURN).parent.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(repo / TURN, os.O_RDWR | os.O_CREAT, 0o644)

    def check(self, why):
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        if fresh(self.repo): raise Held(why)

    def free(self): fcntl.flock(self.fd, fcntl.LOCK_UN)
    def __enter__(self): return self
    def __exit__(self, *_): os.close(self.fd)


def take(repo, who, wait=60):
    """The pen's descriptor, its flock held and who written in place, the clock left as it was (one this creates at 0);
    None while another holds the flock or a chat's clock is fresh, or while a ruling's save holds TURN past wait seconds.
    Closing the descriptor gives it back."""
    path = repo / PEN
    path.parent.mkdir(parents=True, exist_ok=True)
    with turn(repo, wait) as came:  # a waking beat turns under it too: its clock is never written back over
        if not came: return None
        try: fd, made = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_NONBLOCK, 0o644), True
        except FileExistsError: fd, made = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK), False
        before = 0 if made else os.fstat(fd).st_mtime_ns
        if not locked(fd) or time.time_ns() - before < STALE * 10**9:
            return os.close(fd)
        write(fd, who, chat=before != 0 or written(fd).get("chat", False))  # only a chat moves the clock off 0
        os.utime(fd, ns=(before, before))  # a headless holder never reads as a chat
        return fd


@contextlib.contextmanager
def taken(repo, who):
    fd = take(repo, who)
    try: yield fd
    finally: fd is None or os.close(fd)


def beat(repo, wait=WAIT, said=""):
    """A living chat's beat: its clock to now and, unless a headless holder holds the flock, its name written in place.
    A beat that wakes the clock (none, stale, or within NEAR of it) makes or moves it only under TURN, once no ruling's
    save that read it stale is in flight, so that save has landed before the chat goes on; past wait seconds it moves
    nothing, since that save may still land. Whether the clock is fresh after it, by more than NEAR (no save reads it
    stale as the chat goes on): the chat goes on only then (main). It never raises: a chat's hook runs it after every
    prompt and tool, and the chat waits on it."""
    with contextlib.suppress(OSError):
        path = repo / PEN
        path.parent.mkdir(parents=True, exist_ok=True)
        waking = time.time() - clock(repo) > STALE - NEAR  # a pen this makes is fresh from its first byte: it wakes it
        with turn(repo, wait, said) if waking else contextlib.nullcontext(True) as came:
            if came:
                fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_CREAT if waking else 0), 0o644)
                try:
                    if locked(fd): write(fd, "chat")
                    elif waking: keep(fd, {**written(fd), "chat": True})  # under TURN: no take writes beside it
                    os.utime(fd)
                finally: os.close(fd)
    return fresh(repo, NEAR)


def drop(repo):
    """The chat ended: its clock to 0, so the guard and the decider act at once; a take under way (a moment) never writes it back."""
    with contextlib.suppress(OSError), turn(repo, 1): os.utime(repo / PEN, (0, 0), follow_symlinks=False)


def main(argv=()):
    """`ceo.py pen [<project> [<event>]]`, silent while the beat makes the pen fresh (a hook's stdout would reach the
    chat): the beat of the project a session names in its hooks, wherever the chat's shell stands (a worktree, another
    clone, no repository), with the hook's event. With none named, the project is the main worktree of the repository
    holding this folder, never a linked worktree's own folder; no variable a parent left (CLAUDE_PROJECT_DIR) moves it
    elsewhere. A folder with no .ceo is no project: nothing is made there. A beat that leaves the pen stale stops the chat,
    as Claude Code reads a hook: after a tool (PostToolUse) {"continue": false} on stdout; a prompt (UserPromptSubmit), or
    a beat by hand, exits 2 with why on stderr, so the prompt is not taken."""
    project = None
    with contextlib.suppress(OSError, subprocess.SubprocessError):  # no project found: no pen to make fresh
        found = argv[0] if argv else ""
        if not found:
            ask = lambda *what: subprocess.run(["git", "rev-parse", *what], capture_output=True, text=True,
                                               timeout=30).stdout.strip()
            common = Path(ask("--path-format=absolute", "--git-common-dir"))
            found = common.parent if common.name == ".git" else ask("--show-toplevel")
        if found and (Path(found) / ".ceo").is_dir():
            project = Path(found).resolve()
    if project is None or beat(project): return 0
    why = STOPPED.format(WAIT)
    if argv[1:2] == ["PostToolUse"]:
        print(json.dumps({"continue": False, "stopReason": why}), flush=True)
        return 0
    print(why, file=sys.stderr, flush=True)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
