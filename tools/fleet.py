#!/usr/bin/env python3
"""The board pull: every CEO's status file, from the owner's own list, into $CEO_HOME/board, where the desk and the menu
bar read them (standard library only; it imports tools/bounded.py alone, so a fault elsewhere in the kernel cannot stop it).

    tools/fleet.py pull [--scheduled] [--now <ISO time with an offset>]
    tools/fleet.py install <folder>

pull reads $CEO_HOME/fleet.json (CEO_HOME defaults to ~/.ceo), outside every repository; tools/fleet.example.json
shows one. Its `ceos` each have a `name`, the `host` its status file names and the `folder` of its
project. A local entry runs this kernel's ceo.py there, with its optional `python` (the python running this tool by
default). An entry with `ssh`, a target as ssh takes it, so an alias of ~/.ssh/config works, runs
`cd <folder> && <python> <kernel> board ...` on that host: `kernel`, the path of ceo.py there, is required, `python`
is python3 by default, and all three pass as written, so a leading ~ expands there. `timeout` is the seconds any one
command may take, 120 by default; each of `copies`, {"ssh": ..., "folder": ...}, gets the status files by scp, for a
board kept on another host. For tools/reach.py talk, an entry's `led_by` names the listed CEO that leads it too, and
`owner`, beside `ceos`, his name as programs type it, if not tools/owner-name.txt's. A second pull of a CEO into a board is refused while one runs.
A CEO's file is replaced, whole, only by output that is a status file of that CEO and that counts no older commit
than the file holds: the same one, or one the CEO's folder, knowing both, finds no ancestor of it, else
its last good file stays and one line says why, naming the entry that is behind. A file there that
fails the same test, as an older pull could leave one, is said, kept and never copied. The pull exits 0 whatever
CEO or copy failed; it fails when fleet.json cannot be pulled from (then nothing is pulled), and when no CEO has a
status file. An empty `ceos` is pulled from only beside `deleted`, the list `ceo.py drop --project` keeps of the CEOs
it deleted. A CEO that leaves fleet.json while it is pulled has no file written: delete takes the pull's lock too.

It also writes the drawer $CEO_HOME/modules/tokens/ (contract v1: manifest.json, data.json), whole, every pull: what
each CEO whose status file was pulled spent this week, at list price, from its project's .ceo/ledger*.jsonl, read by
tools/ledger.py here and over ssh by this kernel's own text of it, so a far kernel that is behind still reads. The week
is the ISO week by UTC days; the drawer is true for 30 minutes, or until the next Monday 00:00 UTC. --now pins the
pull's clock, as `2026-12-02T10:00:00+03:00`; else the host's.

Each pull also takes the roll call's reading once, by tools/rollcall.py's reading(), and leaves it, whole, as
rollcall.json in the CEO home of every host an ssh entry names (CEO_HOME there, ~/.ceo by default): one more ssh a host.
There, with no list of projects, the roll call prints it. A host that gets none is one line and changes nothing else.
That ssh also asks what projects live there: tools/projects.py gives one that fleet.json lacks its row, and it is pulled at once.

pull --scheduled is the job's pass, every 30 s: one command a CEO, of 25 s at most, fetches origin's main (over ssh alone)
and says the mark of both mains, STATUS.md, the staff and the UTC day. At the mark its file was built at, kept in the pull's lock
file, no board is built: the file's `time` alone is renewed, by that host's clock. What follows the files, from the drawer
to the line that counts them, waits until it is five minutes old, and leaves out a host that did not answer.

install <folder> writes <folder>/ceo-kernel.fleet.plist, the LaunchAgent that runs pull --scheduled every 30 s with this
CEO_HOME and logs to $CEO_HOME/board/fleet.log, and prints the launchctl line that loads it (when a job of that
label is loaded already, unload it first: launchctl bootout gui/$(id -u)/ceo-kernel.fleet); it never runs launchctl.
On Linux, cron runs it each minute: `mkdir -p ~/.ceo/board` for its log, `crontab -e`, one line, with this kernel's path and a python3 of cron's PATH:

    * * * * * CEO_HOME=$HOME/.ceo python3 $HOME/ceo-kernel/tools/fleet.py pull --scheduled >> $HOME/.ceo/board/fleet.log 2>&1
"""
import argparse
import contextlib
import fcntl
import json
import os
import plistlib
import re
import secrets
import shlex
import stat
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from itertools import chain
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)] * (str(HERE) not in sys.path)  # it is not, as tools.fleet or under -I
from bounded import attempt, signal, signal_group  # noqa: E402,F401  for its callers too
KERNEL = HERE.parent / "ceo.py"  # this kernel's own: every local entry runs it
EXAMPLE = HERE / "fleet.example.json"
LABEL = "ceo-kernel.fleet"
SSH = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=10")  # never a prompt; a host that does not answer fails in 10 s
TIMEOUT = 120  # seconds any one command may take, unless fleet.json says otherwise
LEFT = "it left fleet.json while it was pulled"  # deleted: its file is not written, and nothing more is said
SCHEDULED = 25  # seconds any one command of a scheduled pass may take at most
EVERY = 30  # seconds between the job's scheduled passes
TRAVELS = 300  # seconds between the drawers, readings and copies of scheduled passes
PULLS = 8  # CEOs of this host pulled at once, beside every one over ssh, so a hung host holds up only its own
TOO_BIG = 10 ** 400  # no float holds a price past 1.8e308, so a week past this is an int no ledger booked
# What a scheduled pass asks: the clock; origin's main, given up after 10 s, so a silent origin costs no answer;
# the mark, read before the board is built, so a change meanwhile builds again.
FETCH = ("git fetch -q --no-write-fetch-head origin +refs/heads/main:refs/remotes/origin/main </dev/null >/dev/null 2>&1 & "
         "f=$!; (sleep 10; kill $f) >/dev/null 2>&1 & s=$!; wait $f; kill $s 2>/dev/null; wait $s 2>/dev/null; ")
MARK = ("m=$({ git for-each-ref '--format=%(objectname) %(refname)' refs/heads/main refs/remotes/origin/main; "
        "git hash-object STATUS.md; cat .ceo/assigned/*.json .ceo/staff/*.json; date -u +%F; } 2>/dev/null | git hash-object --stdin); echo \"$m\"; ")


class Wrong(Exception):
    """fleet.json cannot be pulled from; nothing has been pulled or made."""


def home():
    """$CEO_HOME, ~/.ceo by default, as ceo_base.home() has it, made absolute: the copies run from inside the board
    folder, where a relative one would name another."""
    return Path(os.path.abspath(Path(os.environ.get("CEO_HOME") or "~/.ceo").expanduser()))


def text(one, key, where):
    """one[key], a string that is not blank and holds no NUL, which no command can take; else what where lacks."""
    if not (isinstance(one.get(key), str) and one[key].strip() and "\0" not in one[key]):
        raise Wrong(f"{where} has no {key}, a string")
    return one[key]


def config(path):
    """The CEOs, the copies and the time limit of the fleet file at path, checked whole before anything runs."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except OSError as why:
        raise Wrong(f"it cannot be read: {why.strerror}") from None
    except ValueError as why:
        raise Wrong(f"it is not JSON: {why}") from None
    if not (isinstance(found, dict) and isinstance(found.get("ceos"), list)
            and (found["ceos"] or isinstance(found.get("deleted"), list) and found["deleted"])):
        raise Wrong("it lists no CEO: it is an object whose `ceos` is a list of entries")
    limit = found.get("timeout", TIMEOUT)
    if isinstance(limit, bool) or not isinstance(limit, (int, float)) or limit <= 0:
        raise Wrong("its timeout is no positive number of seconds")
    ceos = []
    for at, one in enumerate(found["ceos"], 1):
        if not isinstance(one, dict):
            raise Wrong(f"its CEO {at} is no object")
        name, host, folder = (text(one, key, f"its CEO {at}") for key in ("name", "host", "folder"))
        if Path(name).name != name or name.startswith("."):
            raise Wrong(f"its CEO {at} is named {name!r}, which cannot name a file in the board folder")
        if name in (other["name"] for other in ceos):
            raise Wrong(f"it lists {name} twice, and a CEO has one file")
        entry = dict(name=name, host=host, folder=folder)
        if "ssh" in one:
            entry.update(ssh=text(one, "ssh", name), kernel=text(one, "kernel", name))
            if entry["ssh"].startswith("-"):
                raise Wrong(f"{name}'s ssh target is an option, {entry['ssh']}")
        default = "python3" if "ssh" in one else sys.executable
        entry["python"] = text(one, "python", name) if "python" in one else default
        entry.update({"led_by": text(one, "led_by", name)} if "led_by" in one else {})
        ceos.append(entry)
    copies = found.get("copies", [])
    if not isinstance(copies, list):
        raise Wrong("its copies are no list")
    for at, one in enumerate(copies, 1):
        if not isinstance(one, dict):
            raise Wrong(f"its copy {at} is no object")
        for key in ("ssh", "folder"):
            text(one, key, f"its copy {at}")
        if one["ssh"].startswith("-"):
            raise Wrong(f"its copy {at}'s ssh target is an option, {one['ssh']}")
    return ceos, copies, limit


def fault(data, name):
    """Why data is not a status file of the CEO name, by the test the desk's rulebook makes; None when it is one."""
    try:
        found = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):  # not UTF-8, cut off, or nested past what json reads
        return "not JSON"
    if not (isinstance(found, dict) and isinstance(found.get("ceo"), str) and found["ceo"]
            and isinstance(found.get("status"), dict) and isinstance(found.get("wave"), dict)):
        return f"not a status file of {name}"
    if found["ceo"] != name:  # the desk reads a second file of one CEO as unreadable
        return f"not a status file of {name}: it is {found['ceo']}'s"
    return None


def uncounted(data):
    """Whether a status file's book holds an intent without a whole merged and planned: its kernel predates the count."""
    book = json.loads(data.decode("utf-8")).get("book")
    return isinstance(book, dict) and isinstance(book.get("intents"), list) and any(isinstance(i, dict) and not all(
        type(i.get(key)) is int and i[key] >= 0 for key in ("merged", "planned")) for i in book["intents"])  # a bool is no count

def write_whole(path, data):
    """Atomically write a Path or (directory descriptor, filename), without reopening a pinned directory."""
    directory = None
    if isinstance(path, tuple):
        directory, path = path
        tmp = f".{path}.{secrets.token_hex(8)}.tmp"
        handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
    else:
        handle, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with open(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path, src_dir_fd=directory, dst_dir_fd=directory)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp, dir_fd=directory)
        raise


def held(directory, name):
    """The bytes of the board's file of name, else none: a regular file, opened without waiting on a pipe."""
    try:
        handle = os.open(f"{name}.json", os.O_RDONLY | os.O_NONBLOCK, dir_fd=directory)
    except OSError:
        return b""
    try:
        with open(handle, "rb", closefd=False) as file:
            return file.read() if stat.S_ISREG(os.fstat(handle).st_mode) else b""
    except OSError:
        return b""
    finally:
        os.close(handle)


def behind(entry, counted, last, limit):
    """Why counted, the commit entry's board counted, may be older than last, the one its file holds; None when entry's
    folder knows both and finds counted no ancestor of last. A folder that does not know last, as a clone that has not
    fetched it, cannot show counted is newer: no commit descends from one its folder lacks, so the file stays."""
    if counted == last or not all(isinstance(one, str) and re.fullmatch("[0-9a-f]{40,64}", one)
                                  for one in (counted, last)):
        return None
    ask = ["merge-base", "--is-ancestor", counted, last]  # exits 0 for an ancestor, 1 for none, else it cannot tell
    if "ssh" in entry:
        _, why = attempt(["ssh", *SSH, entry["ssh"], " ".join(["git", "-C", entry["folder"], *ask])], None, limit)
    else:
        _, why = attempt(["git", "-C", os.path.expanduser(entry["folder"]), *ask], None, limit)
    if why is not None and why.partition(":")[0] == "exited 1":
        return None
    where = f"{entry['ssh'] if 'ssh' in entry else entry['host']}:{entry['folder']} counted {counted[:12]}"
    return f"{where}, older than the {last[:12]} that file holds" if why is None else (
        f"{where}, not shown newer than the {last[:12]} that file holds: git {why}")


def gone(name):
    """Why name's file is not written, as fleet.json, read now, lists no CEO of name; None while it does or cannot
    be read: a delete rewrites the list whole, so only a list read whole can say a CEO left it."""
    try:
        found = json.loads((home() / "fleet.json").read_text(encoding="utf-8"))
        listed = [one.get("name") for one in found["ceos"] if isinstance(one, dict)]
    except (OSError, ValueError, RecursionError, KeyError, TypeError):
        return None
    return None if name in listed else LEFT


def pull_one(entry, board, limit, heard=None):
    """Keep the destination directory open through collection and publication, even if its path is replaced."""
    destination = board.resolve()
    locks = destination.parent / f".{destination.name}-pulls"
    try:
        locks.mkdir(exist_ok=True)
        with contextlib.ExitStack() as opened:
            directory = os.open(destination, os.O_RDONLY | os.O_DIRECTORY)
            opened.callback(os.close, directory)
            lock = opened.enter_context((locks / entry["name"]).open("a+", encoding="ascii", errors="replace"))
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return "pull already running"
            return pull_locked(entry, directory, limit, lock, heard)
    except OSError as err:
        return f"could not lock pull: {err.strerror}"


def marked(entry, old, lock):
    """The mark lock keeps for old, entry's file on the board, and old's own stamp; "-" with none for this entry as it is."""
    lock.seek(0)
    mark, _, whose = lock.read().partition("\n")
    stamp = b"" if fault(old, entry["name"]) else b'"time": ' + json.dumps(json.loads(old).get("time")).encode()
    return (mark, stamp) if stamp and stamp in old and whose == ascii(entry) else ("-", b"")


def pull_locked(entry, directory, limit, lock, heard):
    """None once entry's status file is replaced by the one its command printed, else why the last file stays."""
    name, far, mark, last = entry["name"], "ssh" in entry, None, None
    board, enter = ["board", "--name", name, "--host", entry["host"]], f"cd {entry['folder']} && "
    args, cwd = [os.path.expanduser(entry["python"]), str(KERNEL), *board], os.path.expanduser(entry["folder"])
    there = f"{entry['python']} {entry['kernel']} {shlex.join(board)}" if far else shlex.join(args)
    if heard is not None:
        last, stamp = marked(entry, old := held(directory, name), lock)
        there = f'date -u +%Y-%m-%dT%H:%M:%S+00:00; {enter * far}{{ {FETCH * far}{MARK}[ "$m" = {shlex.quote(last)} ] || {there}; }}'
        enter, there = "", shlex.join(args := ["sh", "-c", there])
    if far:
        args, cwd = ["ssh", *SSH, entry["ssh"], enter + there], None
    out, why = attempt(args, cwd, limit)
    if heard is not None:
        heard |= {entry["ssh"]} if far and out else set()
        at, mark, out = [*out.split(b"\n", 2), b"", b""][:3]
        if not why and (mark := mark.decode("ascii", "replace")) == last:
            out = old.replace(stamp, b'"time": "' + at + b'"', 1)
    why = why or fault(out, name)
    counted = None if why else json.loads(out).get("main")
    was = None if fault(kept := held(directory, name), name) else json.loads(kept).get("main")
    why = why or behind(entry, counted, was, limit)  # an older checkout never rolls the board back
    why = why or gone(name)  # under the CEO's lock, which delete holds as it moves the file away
    if not why:
        try:
            write_whole((directory, f"{name}.json"), out)
        except OSError as err:
            why = f"could not be written: {err.strerror}"
    if not why and mark != last:
        lock.truncate(0)
        lock.write(f"{mark}\n{ascii(entry)}")
    return why


def is_day(text):
    """Whether text is a calendar day written YYYY-MM-DD: 2026-02-30 is none."""
    if not (isinstance(text, str) and re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", text)):
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def plain_number(text):
    """json's reading of a number with a point: exactly, and only as tools/ledger.py writes it, never with an exponent."""
    if not re.fullmatch("-?[0-9]+[.][0-9]+", text):
        raise ValueError(text)
    return Fraction(text)


def no_constant(name):
    """json's reading of NaN and Infinity: none is a number a ledger writes."""
    raise ValueError(name)


def week_of(entry, since, until, limit):
    """What entry's ledgers say of the days since..until, (first, usd as a Fraction, tokens) as tools/ledger.py prints
    it, and None; else None and why it was not read. Over ssh the far host runs this kernel's text of ledger.py."""
    days = ["--since", since, "--until", until]
    if "ssh" in entry:
        try:
            source = (HERE / "ledger.py").read_text(encoding="utf-8")
        except OSError as err:
            return None, f"this kernel's ledger.py cannot be read: {err.strerror}"
        there = f"cd {entry['folder']} && {entry['python']} -c {shlex.quote(source)} {' '.join(days)}"
        out, why = attempt(["ssh", *SSH, entry["ssh"], there], None, limit)
    else:
        out, why = attempt([os.path.expanduser(entry["python"]), str(HERE / "ledger.py"), *days],
                           os.path.expanduser(entry["folder"]), limit)
    if why:
        return None, f"the ledger read {why}"
    try:
        found = json.loads(out.decode("utf-8"), parse_float=plain_number, parse_constant=no_constant)
        first, usd, tokens = (found[key] for key in ("first", "usd", "tokens"))
    except (ValueError, RecursionError, KeyError, TypeError):
        return None, "the ledger read printed no week"
    # A bool is no count and a negative is no spend; the dollars arrive exact, so none is too small or large to be read.
    if not (set(found) == {"first", "usd", "tokens"} and (first is None or is_day(first))
            and type(usd) in (int, Fraction) and 0 <= usd < TOO_BIG and type(tokens) is int and 0 <= tokens < TOO_BIG):
        return None, "the ledger read printed no week"
    return (first, Fraction(usd), tokens), None


def dollars(usd):
    """usd, an exact Fraction, as $1,234.56: its cents rounded half to even, as a float's are."""
    cents = round(usd * 100)
    return f"${cents // 100:,}.{cents % 100:02d}"


def drawer(ceos, whys, limit, now):
    """Write $CEO_HOME/modules/tokens/: the week of each CEO whose status file was pulled this time is read, PULLS at
    once, and one drawer holds them all. A CEO whose ledger could not be read says why; one not pulled was said already."""
    now = now or datetime.now().astimezone()
    utc = now.astimezone(timezone.utc)
    monday = utc.date() - timedelta(days=utc.weekday())
    pulled = [entry for entry, why in zip(ceos, whys) if why is None]
    with ThreadPoolExecutor(max_workers=PULLS) as pool:
        reads = dict(zip((entry["name"] for entry in pulled), pool.map(
            lambda entry: week_of(entry, monday.isoformat(), utc.date().isoformat(), limit), pulled)))
    read, unread = [], []  # (name, first, usd, tokens) of each CEO read, and the names of those not read
    for entry in ceos:
        found, why = reads.get(entry["name"], (None, "its status file was not pulled this time"))
        if why:
            print(f"{entry['name']}: its tokens were not read: {why}")
        if found:
            read.append((entry["name"], *found))
        else:
            unread.append(entry["name"])
    spent = sorted(((name, usd, tokens) for name, _, usd, tokens in read if usd > 0 or tokens > 0),
                   key=lambda one: (-one[1], -one[2]))  # stable: ties keep fleet.json's order
    rows = [dict(label=name, value=" and ".join(filter(None, (usd > 0 and dollars(usd),
                                                              tokens > 0 and f"{tokens:,} tokens with no price"))),
                 state="ok") for name, usd, tokens in spent]
    rows += [dict(label=name, value="not read", state="grey") for name in unread]
    since = f"Mon {monday.day} {'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[monday.month - 1]}"
    usd, tokens = sum(one[1] for one in spent), sum(one[2] for one in spent)
    if not any(first for _, first, _, _ in read):
        summary = "No ledger in any project"
    elif not spent:
        summary = f"Nothing spent since {since}"
    else:
        summary = f"{dollars(usd)} at list price since {since}" + (f" and {tokens:,} tokens with no price" if tokens else "")
    if unread:
        summary += f"; {len(unread)} CEO{'s' * (len(unread) > 1)} not read"
    next_monday = datetime.combine(monday + timedelta(days=7), datetime.min.time(), timezone.utc)
    data = dict(made_at=now.astimezone().isoformat(timespec="seconds"),
                true_until=min(now + timedelta(minutes=30), next_monday).astimezone().isoformat(timespec="seconds"),
                summary=summary, rows=rows)
    folder = home() / "modules" / "tokens"
    try:
        locks = home() / ".board-pulls"  # beside the pulls' own locks; the drawer folder holds the two files and no lock
        locks.mkdir(exist_ok=True)
        with (locks / ".tokens-drawer").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # one pull writes at a time, so a temp file seen below is a dead pull's
            folder.mkdir(parents=True, exist_ok=True)
            for name, body in (("manifest.json", dict(name="tokens", title="AI tokens", version=1)), ("data.json", data)):
                text = json.dumps(body, indent=2, ensure_ascii=False) + "\n"
                write_whole(folder / name, text.encode("utf-8", "backslashreplace"))  # a lone surrogate stays escaped
            for name in ("manifest.json", "data.json"):  # a pull killed mid-write left its temp file: the drawer is two files
                for stray in folder.glob(f".{name}.*.tmp"):
                    stray.unlink(missing_ok=True)
    except OSError as err:
        print(f"tokens: the drawer could not be written: {err.strerror or err}")


def leave(ceos, whys, limit, now, silent):
    """Leave the roll call's reading, taken here once at now, on every host an ssh entry names, by one ssh a host: in
    the entry's folder, by its python, as its status file is read, so a python named from that folder runs there too.
    A folder gone leaves the shell in the login's home, where only a python named from that folder fails.
    Returns what tools/projects.py says there and here: {ssh target or ".": (the entry's name, its output)}."""
    import projects
    now = now or datetime.now(timezone.utc)
    told = {".": (None, attempt([sys.executable, *projects.question(home(), ".", now)], None, limit)[0])}
    hosts, rollcall = {}, None  # each ssh target's entry, one whose status file was pulled this time if there is one
    for entry, why in zip(ceos, whys):
        if entry.get("ssh") not in (None, *silent) and (entry["ssh"] not in hosts or why is None and hosts[entry["ssh"]][1] is not None):
            hosts[entry["ssh"]] = entry, why
    if not hosts:
        return told
    try:
        import rollcall  # here, where a fault in the roll call costs the pull one line
        data = rollcall.reading(home(), now).encode("utf-8")
    except Exception as why:
        said = str(why) if rollcall and isinstance(why, rollcall.Unread) else f"{type(why).__name__}: {why}"
        print(f"the roll call's reading was not taken: {' '.join(said.split())}")
        return told
    with ThreadPoolExecutor(max_workers=min(PULLS, len(hosts))) as pool:
        answers = list(pool.map(lambda pair: attempt(["ssh", *SSH, pair[0]["ssh"], f"cd {pair[0]['folder']}; {pair[0]['python']} "
                       + shlex.join(projects.question(home(), pair[0]["ssh"], now))], None, limit, data), hosts.values()))
    for target, (out, why) in zip(hosts, answers):
        told[target] = hosts[target][0]["name"], out
        if why:
            print(f"the roll call's reading was not left on {target}: {why}")
    return told


def appeared(board, heard, ceos, whys, limit, *asked):
    """Pull each project that now gets a row in fleet.json, by what leave() heard, and add it to ceos and whys."""
    try:
        import projects
        names = projects.add(home(), leave(ceos, whys, limit, *asked))
        new = [entry for entry in config(home() / "fleet.json")[0] if entry["name"] in names]
    except Exception as why:
        return print(f"new projects were not looked for: {type(why).__name__}: {' '.join(str(why).split())}")
    with ThreadPoolExecutor(max_workers=PULLS) as pool:
        for pair in zip(new, pool.map(lambda entry: pull_one(entry, board, limit, heard), new)):
            ceos.append(pair[0]), whys.append(pair[1])
            yield pair


def travel():
    """Whether what follows the files is TRAVELS old, or of a clock ahead; it is then new from now."""
    stamp = home() / ".board-pulls" / ".travelled"  # a CEO's lock starts with no dot
    with contextlib.suppress(OSError):
        if 0 <= time.time() - stamp.stat().st_mtime < TRAVELS: return False
    with contextlib.suppress(OSError):
        stamp.parent.mkdir(exist_ok=True); stamp.touch()
    return True


def pull(now=None, scheduled=False):
    path = home() / "fleet.json"
    try:
        ceos, copies, limit = config(path)
    except Wrong as why:
        sys.exit(f"fleet: {path}: {why}; write it as {EXAMPLE} shows")
    board, heard = home() / "board", set() if scheduled else None  # a scheduled pass's: the ssh targets that answered
    board.mkdir(parents=True, exist_ok=True)
    limit, far = min(limit, SCHEDULED) if scheduled else limit, sum("ssh" in entry for entry in ceos)
    if why := attempt([sys.executable, "-B", str(KERNEL.with_name("ceo_hand.py")), "start", *(os.path.expanduser(one["folder"]) for one in ceos)], None, limit)[1]:  # first: these lines go on though the hand that typed died
        print(f"the lines that wait for a chat's window here were not looked at: {why}")
    with ThreadPoolExecutor(max_workers=max(1, far + min(PULLS, len(ceos) - far))) as pool:
        whys = list(pool.map(lambda entry: pull_one(entry, board, limit, heard), ceos))
    for entry in [entry for entry, why in zip(ceos, whys) if why == LEFT]:
        print(f"{entry['name']}: {LEFT}, so it has no file")
    kept = [pair for pair in zip(ceos, whys) if pair[1] != LEFT]
    ceos, whys = [entry for entry, _ in kept], [why for _, why in kept]
    files, whole = [], not scheduled or travel()
    silent = {entry["ssh"] for entry in ceos if "ssh" in entry} - heard if scheduled else ()
    for entry, why in chain(zip(ceos, whys), appeared(board, heard, ceos, whys, limit, now, silent) if whole else ()):
        file = board / f"{entry['name']}.json"
        if why:
            print(f"{entry['name']}: " + ("kept the last file" if file.exists() else "has no file yet") + f": {why}")
        if whole and file.exists():
            data = b""
            try:
                bad = fault(data := file.read_bytes(), entry["name"])
            except OSError as err:
                bad = f"unreadable: {err.strerror}"
            if bad:  # a file written before this pull, by hand or by an older one
                print(f"{entry['name']}: its file is kept and not copied: {bad}")
            else:
                files.append(str(file))
                if uncounted(data):
                    print(f"{entry['name']}: its kernel copy is older than the count")
    if not whole:
        return 0
    drawer(ceos, whys, limit, now)
    if not files and ceos:
        sys.exit(f"fleet: no CEO of {path} has a status file in {board}")
    for copy in [one for one in copies if files and one["ssh"] not in silent]:
        target = f"{copy['ssh']}:{copy['folder']}"
        for args in (["ssh", *SSH, copy["ssh"], f"mkdir -p {copy['folder']}"],
                     ["scp", "-q", *SSH, *files, f"{target}/"]):
            if why := attempt(args, board, limit)[1]:
                print(f"copy to {target} failed: {why}")
                break
    print(f"fleet: {datetime.now().astimezone().isoformat(timespec='seconds')}: {whys.count(None)} of {len(ceos)} "
          f"CEOs pulled, {len(files)} status files")
    return 0


def install(folder):
    folder, at = Path(os.path.abspath(Path(folder).expanduser())), home()
    folder.mkdir(parents=True, exist_ok=True)
    (at / "board").mkdir(parents=True, exist_ok=True)  # launchd opens the log there before pull runs
    log = str(at / "board" / "fleet.log")
    job = dict(Label=LABEL, ProgramArguments=[os.path.abspath(sys.executable), str(Path(__file__).resolve()), "pull", "--scheduled"],
               StartInterval=EVERY, EnvironmentVariables={"CEO_HOME": str(at)}, StandardOutPath=log,
               StandardErrorPath=log)
    path = folder / f"{LABEL}.plist"
    write_whole(path, plistlib.dumps(job))
    print(f"fleet: wrote {path}, which pulls every {EVERY} s once loaded; this loads it:")
    print(f"launchctl bootstrap gui/$(id -u) {shlex.quote(str(path))}")
    return 0


def parse_now(text):
    """The --now time: ISO, and with an offset, since a time without one is the clock of no host."""
    try:
        found = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is no ISO time") from None
    if found.utcoffset() is None:
        raise argparse.ArgumentTypeError(f"{text!r} has no offset")
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(prog="tools/fleet.py", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("pull", help="every CEO's status file of $CEO_HOME/fleet.json").add_argument(
        "--now", type=parse_now, help="the pull's time, ISO with an offset; the host's clock without it")
    sub.choices["pull"].add_argument("--scheduled", action="store_true", help="the job's pass: only what changed is built")
    sub.add_parser("install", help=f"write the LaunchAgent that pulls every {EVERY} s").add_argument(
        "folder", help="where it goes; ~/Library/LaunchAgents is where launchd finds it at login")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)  # each line reaches the job's log as it is said
    return pull(args.now, args.scheduled) if args.command == "pull" else install(args.folder)


if __name__ == "__main__":
    sys.exit(main())
