"""`ceo.py tell`: one line of the owner's, left for the project's living CEO chat when its window is on this machine (ceo_hand.py
types it once that window is free), else given to one fresh headless CEO run at a time, which decides alone. A run writes
its reply and acts into its record, `.ceo/tell/<id>.json`; a chat into its own file, `.ceo/tell/<id>.reply.json`, which
the kernel only reads: one writer a file. Each reply carries `who` wrote it, in the same file.
The brief, the record and the outcome are pure functions; files, git and the run are at the edges."""
from ceo_records import *  # idea, record_on_main, open_intents and the workspace's admit, draw, clean, claim
import book, ceo_agents, ceo_decisions, ceo_hand
from ceo_draft import draft_flags, init_model
from ceo_hand import chat_text, plain
from ceo_staff import run_logged
FLAGS = "--permission-mode bypassPermissions --output-format stream-json --verbose --max-turns 80"
HISTORY, HANDOFF_LINES, TIMEOUT = 10, 3, 7200
STAND_IN = "stand-in"  # who a fresh headless run signs as, never the CEO of the living chat
EXIT = {"finished": 0, "queued": 0, "chat": 0, "failed": 1, "limit": 1, "held": 2}
GAPS = (120, 300, 900, 1800)  # seconds between login retries when no reset hour is named


# The pure part.
def rel(number):
    return f".ceo/tell/{number}.json"


def stand_in(cmd, raw):
    """Who a headless run signs as: a stand-in, with the model its stream-json init names, else its --model flag's."""
    flag = draft_flags(cmd)[0]
    model = one_line(init_model(raw.decode("utf-8", "replace"))) or ("" if flag == "unknown" else one_line(flag))
    return f"{STAND_IN} ({model})" if model else STAND_IN


def signer(record):
    """Who wrote a record's reply, as its writer signed it; "unknown" when it names nobody, or the owner, who writes none."""
    who = one_line(record.get("who"))
    return who if who not in ("", "owner") else "unknown"


def one_line(name):
    return " ".join(plain(name).split()) if isinstance(name, str) else ""


def next_id(given):
    return max(given, default=0) + 1


def thread_of(records, number):
    """The thread a follow-up to `number` joins: the thread of the record it names, or one a record carries; None when
    no line told here carries it."""
    named = [r.get("thread") for r in records if r["id"] == number]
    named += [number] if any(r.get("thread") == number for r in records) else []
    return next((one for one in named if type(one) is int and one > 0), None)


def history(records, thread, number):
    """The thread's last HISTORY earlier exchanges, (line, reply), oldest first: that thread only, each one answered."""
    earlier = [r for r in records if r.get("thread") == thread and r["id"] < number
               and isinstance(r.get("line"), str) and isinstance(r.get("reply"), str) and r["reply"].strip()]
    return [(r["line"], r["reply"]) for r in sorted(earlier, key=lambda r: r["id"])[-HISTORY:]]


def brief(line, number, idea_number, path, earlier, intents, needs):
    """What a fresh headless CEO is told after OWNER.md: the line, its thread, what to read, how it acts and answers."""
    told = "\n".join(f"- The owner: {one!r}\n  You replied: {reply!r}" for one, reply in earlier)
    asks = "\n".join(f"- `ceo.py need {kind} <words>{book.USE * (kind == 'try')}`" for kind in needs)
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
edit the product's code yourself. When the owner asks for an agent, assign it to the project:
`ceo.py staff assign <name> --trade "<what it is for>" --brief routines/agent.md`; `ceo.py staff run <name> "<line>"` calls it.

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


def clean_acts(record):
    acts = record.get("acts")
    return [" ".join(a.split()) for a in acts if isinstance(a, str) and a.strip()] if isinstance(acts, list) else []


def wait_until(record):
    """UTC timestamp a held record waits until, or 0 when ready now."""
    at = record.get("until")
    if type(at) in (int, float): return float(at)
    if isinstance(at, str):
        with contextlib.suppress(ValueError, TypeError): return datetime.fromisoformat(at).timestamp()
    return 0


def due(record, at=None):
    return bool(clean_acts(record)) or wait_until(record) <= (time.time() if at is None else at)


def login_hold(kind, reset, program):
    """Plain-English reason a spent or refused login holds or ends a run (never the CLI's raw notice)."""
    who = one_line(program)
    prefix = f"the {who} login" if who else "the login"
    if kind == "auth": return f"{prefix} was refused"
    return f"{prefix} is spent; resets {back}" if (back := one_line(reset)) else f"{prefix} is spent"


def settled(kept, written, state, why, at, who=STAND_IN):
    """The record as the kernel settles it: its own fields kept, reply and acts taken from what the run wrote; the
    kernel's own reply when the run did not finish, holding the owner's line as undone. Signed who, whatever the run wrote."""
    acts = clean_acts(written)
    reply = written.get("reply").strip() if isinstance(written.get("reply"), str) else ""
    if state != "finished":
        did = f"It did: {'; '.join(acts)}." if acts else "It did nothing."
        reply = f"The run did not finish: {why}. {did} Undone, your line: {kept['line']}"
    record = {k: kept[k] for k in ("id", "thread", "line", "idea", "asked", "timeout") if k in kept}
    return {**record, "who": who, "reply": reply, "acts": acts, "time": at, "state": state}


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
    """Every record here by ID, as read; a `chat` record with the reply, acts and who its chat wrote into its own file."""
    found = []
    for path in folder(repo).glob("*.json"):
        if path.stem.isdecimal() and path.stem.isascii() and (r := read_json(path)) and r.get("id") == int(path.stem):
            found.append(r if r.get("state") != "chat" else
                         {**{k: v for k, v in r.items() if k not in ("reply", "acts", "who")}, **answer(repo, r["id"])})
    return sorted(found, key=lambda r: r["id"])


def answer_path(repo, number):
    """The chat's own file for line `number`: the chat alone writes it; the kernel only reads it."""
    return folder(repo) / f"{number}.reply.json"


def answer(repo, number):
    """What the chat wrote into its own file: `reply` and `who` when each is a str, `acts` when they are a list of str;
    nothing else, and nothing from a file that is missing, is no regular file or holds no JSON object. Read without waiting."""
    data = read_answer(answer_path(repo, number))
    acts = data.get("acts")
    return {**{k: data[k] for k in ("reply", "who") if isinstance(data.get(k), str)},
            **({"acts": acts} if isinstance(acts, list) and all(isinstance(a, str) for a in acts) else {})}


def save(repo, record):
    write_json(folder(repo) / f"{record['id']}.json", record)


def edit(repo, number, change):
    with records_lock(repo):
        if (record := change(old := read_json(folder(repo) / f"{number}.json"))) != old:
            save(repo, record)  # a change that keeps the record as read writes nothing
    return record


def settle(repo, done, hold):
    """Save a settled record. The login's hold it was under or met passes first to the next line, which no other mark
    would bring back: the tick runs that line once the login answers, even when this drain is stopped or killed."""
    with records_lock(repo):
        rest = [r for r in queued(repo) if r["id"] != done["id"]] if hold else []
        if rest and ("waits" in hold or not rest[0].get("held")):
            save(repo, {**{k: v for k, v in rest[0].items() if k != "started"}, "state": "queued", **hold})
        save(repo, done)


def run_one(repo, told, record, lock):
    """Start one fresh headless CEO for a queued record, under the timeout its own tell gave, and settle it: (its state,
    or "held" while a floor or login waits; whether draining stops)."""
    number, timeout = record["id"], record["timeout"] if type(record.get("timeout")) is int else TIMEOUT
    path = folder(repo) / f"{number}.json"
    hold = {k: record[k] for k in ("held", "until") if k in record} if "until" in record else {}  # a login's, not a floor's
    if clean_acts(record):  # an earlier run was killed after acting: settle once, never run a second time
        settle(repo, done := settled(record, record, "failed", "an earlier run ended after it had already acted", now()), hold)
        print(f"ceo: tell {number}: {done['reply']}")
        handoff(repo, number, done["acts"], lock)
        return "failed", False
    if not due(record):
        return "held", True
    share, code, cmd, command, raw, stopped, why, started = None, 0, [], "", b"", "", "", False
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
                edit(repo, number, lambda r: {**{k: v for k, v in (r or record).items()
                                                 if k not in ("started", "until", "waits")}, "held": str(err)})
                print(f"ceo: tell {number}: held: {err}.", file=sys.stderr)
                return "held", True
            why = f"it could not start: {err}"
        if not why:
            opened = []
            with contextlib.suppress(Exception):
                opened = open_intents(repo)[2]
            text = brief(record["line"], number, record.get("idea"), rel(number),
                         history(records(repo), record.get("thread"), number), opened, book.NEEDS)
            edit(repo, number, lambda r: {**r, "started": now()})
            started = True
            code, raw, stopped, failed = run_logged(cmd, repo, folder(repo) / f"{number}.log", timeout,
                                                    told + text.encode("utf-8", "surrogateescape"), env,
                                                    (lock, share), HELD)
            why = f"it could not start: {failed}" if failed else ""
    finally:
        if share is not None:
            os.close(share)
    written = read_json(path)
    reply = written.get("reply").strip() if isinstance(written.get("reply"), str) else ""
    state, why = ("failed", why) if why else outcome(code, last_result(raw), reply, timeout, stopped)
    if started and state == "failed" and not stopped and code is not None and code >= 0 and (notice := ceo_agents.login_notice(raw)):
        said = login_hold(notice[0], notice[1], ceo_agents.login_of(command))
        now_ts = time.time()
        reset_ts = ceo_agents.parse_reset(notice[1], now_ts) if notice[0] == "limit" and notice[1] else None
        prev = record.get("waits") if type(record.get("waits")) is int and record.get("waits") >= 0 else 0
        at, waits = (reset_ts + 60, 0) if reset_ts is not None else (now_ts + GAPS[min(prev, len(GAPS) - 1)], prev + 1)
        hold = {"held": said, "until": datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds"), "waits": waits}
        if not clean_acts(written):
            edit(repo, number, lambda r: {**{k: v for k, v in (r or record).items() if k != "started"}, **hold})
            print(f"ceo: tell {number}: held: {said}.", file=sys.stderr)
            return "held", True
        why = said
    settle(repo, done := settled(record, written, state, why, now(), stand_in(cmd, raw)), hold)
    print(f"ceo: tell {number}: {done['reply']}")
    if done["acts"]:
        handoff(repo, number, done["acts"], lock)
    return state, bool(stopped)  # a login met is on the next line now, so drain waits there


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
    """Every line a run owes, by ID."""
    return [r for r in records(repo) if r.get("state") == "queued"]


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


def queue(repo, line, idea_number, thread=None, timeout=TIMEOUT, state="queued"):
    """Record one line under a new ID, `queued` for a run unless a living chat is to be handed it (`chat`), its own
    thread unless one is given; a pin's line keeps no idea. Its record."""
    with records_lock(repo):
        number = next_id(given(repo))
        write_whole(folder(repo) / "last", f"{number}\n")
        save(repo, record := {"id": number, "thread": thread or number, "line": line,
                              **({"idea": idea_number} if idea_number else {}), "asked": now(), "timeout": timeout,
                              "state": state})
    return record


def elsewhere(repo, told, number):
    """`ceo.py tell --requeue <id>`: a line recorded for a chat that ended before it was handed it is queued for a fresh run here:
    its ID is printed, and a forked child runs it at once. A line the chat answered, or asked for twice, stays as it is."""
    owed = lambda r: r.get("state") == "chat" and "reply" not in answer(repo, number)
    if not (record := edit(repo, number, lambda r: {**r, "state": "queued"} if owed(r) else r)):
        raise Refused(f"no line {number} was told here")
    if record["state"] != "queued" or detached(repo, number):
        return 0
    states = drain(repo, told)
    return EXIT.get((states or {}).get(number), 0)


def tell(repo, told, words, thread=None, timeout=TIMEOUT, detach=False, chat=False):
    """The command: keep the line, record it, leave it for the living chat here or run it or queue it; the exit of the caller's
    own line. Detached, the caller prints the line's ID alone and ends, and a forked child does the rest (detached).
    With chat, a living chat on another machine is handed the line there: it is only recorded, and its ID printed."""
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
    here = not chat and len(line) < 20000 and ceo_hand.chat(repo) != (None, "")  # longer than one argument surely holds: a run's
    record = queue(repo, line, number_of_idea, thread, timeout, state="chat" if chat or here else "queued")
    number = record["id"]
    if here:
        ceo_hand.give(repo, number, chat_text(line, number, answer_path(repo, number).absolute()), [
            sys.executable, "-B", str(Path(__file__).resolve().with_name("ceo.py")), "tell", "--detach", "--requeue", str(number)])
    if chat or here:
        print(number if chat or detach else f"ceo: tell {number}: the living chat gets it once its window is free; its record is {rel(number)}.")
        return 0
    if detach and detached(repo, number):
        return 0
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
    and its reply, once settled, as its writer's (signer); how a line given to a living chat stands (where it still waits for its
    window, tools/reach.py says why); awake while its newest line is with one; waiting, why a machine floor holds any of its lines."""
    found = records(repo)
    thread = number.isascii() and number.isdecimal() and len(number) < 20 and thread_of(found, int(number))
    if not thread: raise Refused(f"no line told here carries the thread {number}")
    mine, lines = [r for r in found if r.get("thread") == thread], []
    for r in mine:
        lines.append({"who": "owner", "text": r.get("line"), "at": r.get("asked"), "id": r["id"],
                      **({"stands": "handed over"} if r.get("state") == "chat" else {})})
        reply = r.get("reply") if r.get("state") in ("finished", "limit", "failed", "chat") else None
        if isinstance(reply, str) and reply.strip():
            lines.append({"who": signer(r), "text": reply, "at": r.get("time")})
    hold = holding(found, mine)
    print(json.dumps({"id": thread, "to": None, "awake": mine[-1].get("state") == "chat", "lines": lines,
                      **({"waiting": waiting(hold)} if hold else {})}))
    return 0


def holding(found, mine):
    """What holds the thread's lines (mine) while any waits unstarted, though the chat took or answered a later one: the
    floor that held the earliest queued line at or before the thread's last waiting one (drain runs lines by ID and
    stops at the first held, so a follow-up or a later line waits on that same hold)."""
    waits = lambda r: r.get("state") == "queued" and "started" not in r
    last = max((r["id"] for r in mine if waits(r)), default=0)
    return next((r["held"] for r in found if r["id"] <= last and waits(r) and r.get("held")), None)


def waiting(why):
    """A floor's hold in the owner's words: the load cap as "the server is busy (load 20 of 16)", any other as said."""
    load = re.search(r"one-minute load ([\d.]+) \(cap ([\d.]+)\)", str(why))
    return f"the server is busy (load {float(load[1]):.0f} of {load[2]})" if load else str(why)


def retry(repo):
    """Once a tick: while the oldest queued line is ready and no run holds .ceo/tell.lock, a detached child drains the
    lines, whatever left them behind, its output appended to .ceo/tell/retry.log; a floor or login still waiting holds them once more."""
    with contextlib.suppress(OSError, ValueError, TypeError):
        ceo_hand.start(repo)  # the lines that wait for the living chat's window go on too, whatever became of the hand
        waiting = queued(repo)
        if held(repo / ".ceo" / "tell.lock") or not waiting or not due(waiting[0]):
            return
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import ceo_base, ceo_tell, pathlib; "
                "ceo_tell.drain(pathlib.Path(sys.argv[2]), ceo_base.owner())")
        with open(folder(repo) / "retry.log", "ab") as log:
            subprocess.Popen([sys.executable, "-B", "-c", code, str(Path(__file__).resolve().parent), str(repo.resolve())],
                             cwd=repo, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
