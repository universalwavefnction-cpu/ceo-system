"""`ceo.py tell`: one line of the owner's, handed to the project's living CEO chat when one holds the pen in the herdr
pane this folder's fleet entry names, else to one fresh headless CEO run at a time, which decides alone. A run writes
its reply and acts into its record, `.ceo/tell/<id>.json`; a chat into its own file, `.ceo/tell/<id>.reply.json`, which
the kernel only reads: one writer a file.
The brief, the record and the outcome are pure functions; files, git, herdr and the run are at the edges."""
import unicodedata
from ceo_records import *  # idea, record_on_main, open_intents and the workspace's admit, draw, clean, claim
from ceo_draft import stream_result
import book, ceo_base, ceo_decisions, ceo_pen
FLAGS = "--permission-mode bypassPermissions --output-format stream-json --verbose --max-turns 80"
HISTORY, HANDOFF_LINES, TIMEOUT = 10, 3, 7200
HERDR = ("HERDR_SESSION", "HERDR_PANE_ID", "HERDR_SOCKET_PATH", "HERDR_TAB_ID", "HERDR_WORKSPACE_ID")  # the teller's own
HAND, LEFT, BREW = 30, 60, "/opt/homebrew/bin/herdr"  # herdr's bound; a `handing` record this old lost its teller
NAMED = re.compile(r"(?!-)[!-~]+")  # a herdr session or pane: printable ASCII, no space, never read as a flag
EXIT = {"finished": 0, "queued": 0, "chat": 0, "failed": 1, "limit": 1, "held": 2}


# The pure part.
def rel(number):
    return f".ceo/tell/{number}.json"


def plain(text):
    """text on one line: every control character, line or paragraph separator made a space."""
    return "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in text)


def chat_text(line, number, path):
    """The one line a living chat is handed: the owner's line, its id, where its reply and acts go; never a flag."""
    return (f"The owner tells you (tell {number}): {plain(line).strip()} | Decide and act as the CEO, then write "
            f"`reply` (one short paragraph) and `acts` (one sentence per act, added as done) into {path}")


def pane_of(entry):
    """(session, pane) a fleet entry names for its chat, each one word no flag reads; None without both."""
    named = isinstance(entry, dict) and all(isinstance(entry.get(k), str) and NAMED.fullmatch(entry[k])
                                            for k in ("session", "pane"))
    return (entry["session"], entry["pane"]) if named else None


def next_id(given):
    return max(given, default=0) + 1


def thread_of(records, number):
    """The thread a follow-up to `number` joins: the thread of the record it names, or one a record carries; None when
    no line told here carries it."""
    named = [r.get("thread") for r in records if r["id"] == number]
    named += [number] if any(r.get("thread") == number for r in records) else []
    return next((one for one in named if type(one) is int and one > 0), None)


def own_timeout(record):
    return record["timeout"] if type(record.get("timeout")) is int else TIMEOUT


def history(records, thread, number):
    """The thread's last HISTORY earlier exchanges, (line, reply), oldest first: that thread only, each one answered."""
    earlier = [r for r in records if r.get("thread") == thread and r["id"] < number
               and isinstance(r.get("line"), str) and isinstance(r.get("reply"), str) and r["reply"].strip()]
    return [(r["line"], r["reply"]) for r in sorted(earlier, key=lambda r: r["id"])[-HISTORY:]]


def brief(line, number, idea_number, path, earlier, intents, needs):
    """What a fresh headless CEO is told after OWNER.md: the line, its thread, what to read, how it acts and answers."""
    told = "\n".join(f"- The owner: {one!r}\n  You replied: {reply!r}" for one, reply in earlier)
    asks = "\n".join(f"- `ceo.py need {kind} <words>`" for kind in needs)
    return f"""# The owner's line, tell {number}

You are this project's CEO, started for one line of the owner's, told without a terminal. Your memory is the project's
files; no chat came before you. The line, verbatim ({f"kept as idea {idea_number} in `IDEAS.md`" if idea_number else "its pin kept in `book.jsonl`"}):

{line}

## The thread so far
{told or "This line opens its thread."}

## Read first
`HANDOFF.md`, `CEO.md`, `STATUS.md`, each open intent ({", ".join(f"`{i}`" for i in intents) or "none is open"}), and
`book.jsonl`. Answers live in `orders/`, `.ceo/runs/`, `results/`, `decisions.md`, `.ceo/events.jsonl` and `IDEAS.md`.

## How you act
A question ("where is order 802", "why was 793 cut") is answered from those records and changes nothing. Otherwise you
decide alone: take your own best pick at once, do it, and say what you decided and why. Only three things reach the
owner, each with one command: a taste pick, a blocker only he can remove, or his try of a finished build you ran yourself:
{asks}
You act only through the kernel's own commands: `ceo.py idea`, `ceo.py draft`, `ceo.py answer`, `ceo.py say`,
`ceo.py need`, and filing drafts on main (`git mv` from `drafts/` into `orders/` or `plans/`, committed and pushed). Never
edit the product's code yourself. When the owner asks for a real or visible agent, one he can see and talk to, run
`ceo.py agent --trade "<trade>" "<line>"`: it opens in a herdr pane beside you, in a folder of its own.

## Your answer
Your record is `{path}`, a JSON object; keep its other fields. Write `reply` there: one short paragraph to the owner,
plain words. Write `acts` there: a list with one sentence per act, each added as soon as it is done. Write both before
you end; a run that ends with no `reply` failed.
"""


def outcome(code, end, reply, timeout, stopped=""):
    """(state, why): finished, limit (its clock or its turns) or failed (a signal, an exit, an error, no reply)."""
    if stopped:
        return "failed", f"it was stopped by {stopped}"
    if code is None:
        return "limit", f"it ran past its {timeout}s timeout"
    if end.get("subtype") == "error_max_turns":
        return "limit", "it used all of its 80 turns"
    if code:
        return "failed", f"it exited {code}" if code > 0 else f"it was killed by signal {-code}"
    if end.get("is_error") or end and end.get("subtype") != "success":
        return "failed", f"it ended with {end.get('subtype') or 'an error'}"
    return ("finished", "") if reply else ("failed", "it wrote no reply")


def settled(kept, written, state, why, at):
    """The record as the kernel settles it: its own fields kept, reply and acts taken from what the run wrote; the
    kernel's own reply when the run did not finish, holding the owner's line as undone."""
    acts = [" ".join(a.split()) for a in written.get("acts") or [] if isinstance(a, str) and a.strip()] \
        if isinstance(written.get("acts"), list) else []
    reply = written.get("reply").strip() if isinstance(written.get("reply"), str) else ""
    if state != "finished":
        did = f"It did: {'; '.join(acts)}." if acts else "It did nothing."
        reply = f"The run did not finish: {why}. {did} Undone, your line: {kept['line']}"
    record = {k: kept[k] for k in ("id", "thread", "line", "idea", "asked", "timeout", "herdr") if k in kept}
    return {**record, "reply": reply, "acts": acts, "time": at, "state": state}


def handoff_lines(number, acts, day):
    """At most HANDOFF_LINES lines for the top of HANDOFF.md, one per act; the third on joined into the last."""
    lines = [" ".join(a.split()) for a in acts]
    lines = lines[:HANDOFF_LINES - 1] + (["; ".join(lines[HANDOFF_LINES - 1:])] if lines[HANDOFF_LINES - 1:] else [])
    return [f"- {day}, tell {number}: {one}" for one in lines]


# The edges.
def folder(repo):
    return repo / ".ceo" / "tell"


@contextlib.contextmanager
def records_lock(repo):
    folder(repo).mkdir(parents=True, exist_ok=True)
    with open(folder(repo) / "records.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def given(repo):
    """Every ID given here, whatever a run left in or removed from its own files: each file named for one, and the mark
    the kernel keeps of the last one it gave."""
    mark = folder(repo) / "last"
    ids = [p.name.split(".")[0] for p in folder(repo).iterdir()] + [mark.read_text().strip() if mark.exists() else ""]
    return [int(one) for one in ids if one.isascii() and one.isdecimal()]


def records(repo):
    """Every record here by ID, as read; a `chat` record with the reply and acts its chat wrote into its own file."""
    found = []
    for path in folder(repo).glob("*.json"):
        if path.stem.isdecimal() and path.stem.isascii() and (r := read_json(path)) and r.get("id") == int(path.stem):
            found.append(r if r.get("state") != "chat" else
                         {**{k: v for k, v in r.items() if k not in ("reply", "acts")}, **answer(repo, r["id"])})
    return sorted(found, key=lambda r: r["id"])


def answer_path(repo, number):
    """The chat's own file for line `number`: the chat alone writes it; the kernel only reads it."""
    return folder(repo) / f"{number}.reply.json"


def answer(repo, number):
    """What the chat wrote into its own file: `reply` when it is a str, `acts` when they are a list of str; nothing else,
    and nothing from a file that is missing, is no regular file or holds no JSON object. Read without waiting."""
    data = {}
    with contextlib.suppress(OSError, ValueError, RecursionError):
        fd = os.open(answer_path(repo, number), os.O_RDONLY | os.O_NONBLOCK)
        try:
            if stat.S_ISREG(os.fstat(fd).st_mode):
                with open(fd, "rb", closefd=False) as file:
                    data = json.loads(file.read())
        finally:
            os.close(fd)
    reply, acts = (data.get("reply"), data.get("acts")) if isinstance(data, dict) else (None, None)
    return {**({"reply": reply} if isinstance(reply, str) else {}),
            **({"acts": acts} if isinstance(acts, list) and all(isinstance(a, str) for a in acts) else {})}


def save(repo, record):
    write_json(folder(repo) / f"{record['id']}.json", record)


def edit(repo, number, change):
    with records_lock(repo):
        if (record := change(old := read_json(folder(repo) / f"{number}.json"))) != old:
            save(repo, record)  # a change that keeps the record as read writes nothing
    return record


def run_one(repo, told, record, lock):
    """Start one fresh headless CEO for a queued record, under the timeout its own tell gave, and settle it: (its state,
    or "held" while a floor waits; whether draining stops)."""
    number, timeout = record["id"], own_timeout(record)
    path, log_path = folder(repo) / f"{number}.json", folder(repo) / f"{number}.log"
    share, code, end, stopped, why = None, 0, {}, "", ""
    try:
        try:
            command = ceo_decisions.command(repo)
            cmd, env = clean(repo, f"{command} {FLAGS}" if shlex.split(command) else "")
            if not cmd:
                raise Refused("ceo.toml names no CEO command")
            admit(repo, command)
            if (share := draw(repo, "tell", str(number))) is None:
                raise Refused("the machine's memory budget is spent: another tell holds this line's share")
        except (Refused, ValueError) as err:
            if isinstance(err, Refused) and FLOOR.match(str(err)):
                edit(repo, number, lambda r: {**r, "held": str(err)})
                print(f"ceo: tell {number}: held: {err}.", file=sys.stderr)
                return "held", True
            why = f"it could not start: {err}"
        if not why:
            records_now = records(repo)
            text = brief(record["line"], number, record.get("idea"), rel(number),
                         history(records_now, record.get("thread"), number), intents(repo), book.NEEDS)
            edit(repo, number, lambda r: {**r, "started": now()})
            try:
                with open(log_path, "w+b", buffering=0) as log:
                    code = run_bounded(cmd, repo, log, timeout, [], stdin=told + text.encode("utf-8", "surrogateescape"),
                                       env=env, keep=(lock, share))
                    log.seek(0)
                    end = stream_result(log.read())
            except (Stopped, KeyboardInterrupt) as err:
                stopped = str(err) if isinstance(err, Stopped) else "SIGINT"
                for sig in HELD:
                    signal.signal(sig, signal.SIG_IGN)
                with contextlib.suppress(OSError):
                    end = stream_result(log_path.read_bytes())
            except OSError as err:
                why = f"it could not start: {err}"
    finally:
        if share is not None:
            os.close(share)
    written = read_json(path)
    reply = written.get("reply").strip() if isinstance(written.get("reply"), str) else ""
    state, why = ("failed", why) if why else outcome(code, end, reply, timeout, stopped)
    with records_lock(repo):
        save(repo, done := settled(record, written, state, why, now()))
    print(f"ceo: tell {number}: {done['reply']}")
    if done["acts"]:
        handoff(repo, number, done["acts"], lock)
    return state, bool(stopped)


def intents(repo):
    with contextlib.suppress(Exception):
        return open_intents(repo)[2]
    return []


def handoff(repo, number, acts, lock):
    """Put the acts at the top of HANDOFF.md on main, at most three lines; a refusal is said and the line still settles."""
    lines = handoff_lines(number, acts, now()[:10])
    def change(base):
        return {"HANDOFF.md": "\n".join(lines) + "\n" + blob(repo, base, "HANDOFF.md")}, f"Handoff: tell {number}", True
    try:
        record_on_main(repo, "the handoff", change, keep=(lock,))
    except Refused as why:
        print(f"ceo: tell {number}: its acts are not in HANDOFF.md: {why}.", file=sys.stderr)


def queued(repo):
    """Every line a run owes, by ID: each one `queued`, and each one a teller left `handing` over LEFT seconds ago (it
    died before it wrote herdr's answer); one written more recently is its living teller's. Nothing else is read."""
    def left(number):
        with contextlib.suppress(OSError):
            return time.time() - (folder(repo) / f"{number}.json").stat().st_mtime > LEFT
        return False
    return [r for r in records(repo) if r.get("state") == "queued" or r.get("state") == "handing" and left(r["id"])]


def drain(repo, told):
    """Run every queued line, oldest first, while this process holds .ceo/tell.lock; look once more after giving it
    back. Returns each line's state it settled, or None when another holder is running."""
    states, old = {}, []
    try:
        old = [(sig, signal.signal(sig, on_sigterm)) for sig in HELD
               if sig == signal.SIGTERM or signal.getsignal(sig) != signal.SIG_IGN]
        while True:
            if (lock := claim(repo / ".ceo" / "tell.lock")) is None:
                return states if states else None
            try:
                sign(lock)
                while waiting := queued(repo):
                    states[waiting[0]["id"]], halt = run_one(repo, told, waiting[0], lock)
                    if halt:  # a floor holds the rest, or the owner stopped this holder: the rest stays queued
                        return states
            finally:
                os.close(lock)
            if not queued(repo):
                return states
    finally:
        for sig, prev in old:
            signal.signal(sig, prev)


def chat_pane(repo):
    """(session, pane) of the living chat a line goes to: a chat holds the pen, and this folder's own fleet entry names
    its herdr pane; None otherwise. The fleet is read only when a chat holds the pen."""
    return pane_of(ceo_base.own_entry(repo)) if ceo_pen.holder(repo) == "chat" else None


def hand_to_chat(repo, session, pane, text):
    """Run `herdr --session <session> pane run <pane> <text>` outside the teller's own herdr session, bounded at HAND
    seconds: "" when herdr exits 0, else why the chat was not handed the line."""
    herdr = shutil.which("herdr") or (BREW if os.access(BREW, os.X_OK) else "")
    if not herdr:
        return "no herdr is on PATH"
    env = {k: v for k, v in os.environ.items() if k not in HERDR}
    try:
        done = subprocess.run([herdr, "--session", session, "pane", "run", pane, text], cwd=repo, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=HAND)
    except subprocess.TimeoutExpired:
        return f"herdr could not run: it was still running at {HAND} s, so it was killed"
    except (OSError, ValueError) as err:
        return f"herdr could not run: {err}"
    return "" if done.returncode == 0 else f"herdr exited {done.returncode}: {' '.join(done.stderr.split())[:300]}"


def hand(repo, record, session, pane):
    """Hand the line its teller recorded `handing` to the living chat, which writes its reply and acts into its own file.
    Herdr's answer then goes onto the record, `chat` with the session and pane or `queued` with why under `herdr`, only
    while the record is still `handing` and no run started it; else a run took the line, and the record is left as
    read. Whether the line now waits for a run."""
    number = record["id"]
    why = hand_to_chat(repo, session, pane, chat_text(record["line"], number, answer_path(repo, number).absolute()))
    new = {"state": "queued", "herdr": why} if why else {"state": "chat", "session": session, "pane": pane}
    mine = lambda r: {**r, **new} if r.get("state") == "handing" and "started" not in r else r  # else a run's
    if edit(repo, number, mine).get("state") != new["state"]:
        print(f"ceo: tell {number}: a run already took the line; {rel(number)} is left as that run wrote it.")
        return False
    if why:
        print(f"ceo: tell {number}: the chat in {session} {pane} was not handed the line ({why}); a fresh run takes it.",
              file=sys.stderr)
        return True
    print(f"ceo: tell {number}: handed to the living chat in herdr session {session}, pane {pane}; its record is "
          f"{rel(number)}, and it writes its reply into .ceo/tell/{number}.reply.json.")
    return False


def queue(repo, line, idea_number, thread=None, timeout=TIMEOUT, state="queued"):
    """Record one line under a new ID, `queued` for a run unless a living chat is to be handed it (`handing`), its own
    thread unless one is given; a pin's line keeps no idea. Its record."""
    with records_lock(repo):
        number = next_id(given(repo))
        write_whole(folder(repo) / "last", f"{number}\n")
        save(repo, record := {"id": number, "thread": thread or number, "line": line,
                              **({"idea": idea_number} if idea_number else {}), "asked": now(), "timeout": timeout,
                              "state": state})
    return record


def tell(repo, told, words, thread=None, timeout=TIMEOUT, detach=False):
    """The command: keep the line, record it, hand it to the living chat or run it or queue it; the exit of the caller's
    own line. Detached, the caller prints the line's ID alone and ends, and a forked child does the rest (detached)."""
    line = " ".join(words)
    if not line.strip():
        raise Refused("a line to tell needs words")
    if thread is not None:  # any line's ID names its thread, a follow-up's too
        with records_lock(repo):
            found = thread.isascii() and thread.isdecimal() and len(thread) < 20 and thread_of(records(repo), int(thread))
        if not found:
            raise Refused(f"no line told here carries the thread {thread}")
        thread = found
    number_of_idea = idea(repo, line)
    chat = chat_pane(repo)
    record = queue(repo, line, number_of_idea, thread, timeout, state="handing" if chat else "queued")
    number = record["id"]
    if detach and detached(repo, number):
        return 0
    if chat and not hand(repo, record, *chat):
        return 0  # the chat or a run took only this line: lines already queued run at the next tell a run takes
    states = drain(repo, told)
    if states is None or number not in states:
        mine = read_json(folder(repo) / f"{number}.json")
        if mine.get("state") == "queued":
            print(f"ceo: tell {number}: queued behind the run now going; it runs next.")
            return 0
        return EXIT.get(mine.get("state"), 0)
    return EXIT[states[number]]


def detached(repo, number, shown=None):
    """Print the line's ID (or shown: a pin's) alone as the last line, then fork: True in the caller, which ends at once;
    False in the child, which goes on in a session of its own, stdin null, its output appended to the line's .log."""
    print(number if shown is None else shown, flush=True)
    sys.stderr.flush()
    if os.fork(): return True
    os.setsid()
    log = os.open(folder(repo) / f"{number}.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    for fd, to in ((os.open(os.devnull, os.O_RDONLY), 0), (log, 1), (log, 2)):
        os.dup2(fd, to)
    return False


def show(repo, number):
    """`ceo.py tell --show <id>`: the thread of the line `id` names, one JSON object: each record's line as the owner's
    and its reply, once settled, as the CEO's; awake while its newest line is with a living chat."""
    found = records(repo)
    thread = number.isascii() and number.isdecimal() and len(number) < 20 and thread_of(found, int(number))
    if not thread: raise Refused(f"no line told here carries the thread {number}")
    mine, lines = [r for r in found if r.get("thread") == thread], []
    for r in mine:
        lines.append({"who": "owner", "text": r.get("line"), "at": r.get("asked")})
        reply = r.get("reply") if r.get("state") in ("finished", "limit", "failed", "chat") else None
        if isinstance(reply, str) and reply.strip():
            lines.append({"who": "ceo", "text": reply, "at": r.get("time")})
    print(json.dumps({"id": thread, "to": None, "awake": mine[-1].get("state") == "chat", "lines": lines}))
    return 0
