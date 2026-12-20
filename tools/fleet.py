#!/usr/bin/env python3
"""The board pull: every CEO's status file, from the owner's own list, into $CEO_HOME/board, where the desk and the menu
bar read them (standard library only; it imports no kernel module, so a fault elsewhere in the kernel cannot stop it).

    tools/fleet.py pull [--now <ISO time with an offset>]
    tools/fleet.py install <folder>

pull reads $CEO_HOME/fleet.json (CEO_HOME defaults to ~/.ceo), outside every repository; tools/fleet.example.json
shows one. Its `ceos` each have a `name`, the `host` its status file names and the `folder` of its
project. A local entry runs this kernel's ceo.py there, with its optional `python` (the python running this tool by
default). An entry with `ssh`, a target as ssh takes it, so an alias of ~/.ssh/config works, runs
`cd <folder> && <python> <kernel> board ...` on that host: `kernel`, the path of ceo.py there, is required, `python`
is python3 by default, and all three pass as written, so a leading ~ expands there. `timeout` is the seconds any one
command may take, 120 by default; each of `copies`, {"ssh": ..., "folder": ...}, gets the status files by scp, for a
board kept on another host. Overlapping pulls of the same CEO into the same board are refused while one runs.
A CEO's file is replaced, whole, only by output that is a status file of that CEO and that counts no older commit
than the file holds: the same one, or one the CEO's folder, knowing both, finds no ancestor of it (a clone that has
not fetched the commit the file holds shows nothing); else its last good file stays and one line says why, naming the
entry that is behind. It writes each file exactly as its kernel printed it. A file there that
fails the same test, as an older pull could leave one, is said, kept and never copied. The pull exits 0 whatever
CEO or copy failed; it fails when fleet.json cannot be pulled from (then nothing is pulled), and when no CEO has a
status file. An empty `ceos` is pulled from only beside `deleted`, the list `ceo.py drop --project` keeps of the CEOs
it deleted: the fleet whose last CEO was deleted pulls nothing and exits 0. A CEO that leaves fleet.json while it is
pulled has no file written: the pull checks the list again under the CEO's lock, the one that delete takes too.

It also writes the drawer $CEO_HOME/modules/tokens/ (contract v1: manifest.json, data.json), whole, every pull: what
each CEO whose status file was pulled spent this week, at list price, from its project's .ceo/ledger*.jsonl, read by
tools/ledger.py here and over ssh by this kernel's own text of it, so a far kernel that is behind still reads. The week
is the ISO week by UTC days; the drawer is true for 30 minutes, or until the next Monday 00:00 UTC. --now pins the
pull's clock, as `2026-12-02T10:00:00+03:00`; without it the host's clock is read. The drawer folder holds those two
files and no more: one pull at a time writes them, and a temp file a killed pull left is removed. Dollars are summed,
ranked and written exactly, never as floats, which overflow and round two different sums into one.

Each pull also takes the roll call's reading once, by tools/rollcall.py's reading(), and leaves it, whole, as
rollcall.json in the CEO home of every host an ssh entry names (CEO_HOME there, ~/.ceo by default): one more ssh a host,
by the entry whose status file was pulled when one was, in its folder by its python as that file is read, its text on
stdin; a folder gone or not entered leaves it in the login's home, where a python not named from that folder still
keeps it. There, with no list of projects, the roll call prints it. A reading not taken, or a host that cannot be reached or refuses it, is one line and changes nothing else.

install <folder> writes <folder>/ceo-kernel.fleet.plist, the LaunchAgent that runs pull every 300 s with this
CEO_HOME and logs to $CEO_HOME/board/fleet.log, and prints the launchctl line that loads it (when a job of that
label is loaded already, unload it first: launchctl bootout gui/$(id -u)/ceo-kernel.fleet); it never runs launchctl.
On Linux, cron runs pull instead: `crontab -e`, then one line, with this kernel's path and a python3 of cron's PATH:

    */5 * * * * CEO_HOME=$HOME/.ceo python3 $HOME/ceo-kernel/tools/fleet.py pull >> $HOME/.ceo/board/fleet.log 2>&1

The shell opens that log before pull runs, so make the board folder first: mkdir -p ~/.ceo/board.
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
import signal
import stat
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
KERNEL = HERE.parent / "ceo.py"  # this kernel's own: every local entry runs it
EXAMPLE = HERE / "fleet.example.json"
LABEL = "ceo-kernel.fleet"
SSH = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=10")  # never a prompt; a host that does not answer fails in 10 s
TIMEOUT = 120  # seconds any one command may take, unless fleet.json says otherwise
GRACE = 5  # seconds a stopped command's process group gets to exit before it is killed
LEFT = "it left fleet.json while it was pulled"  # deleted: its file is not written, and nothing more is said
PULLS = 8  # CEOs pulled at once, so a hung host holds up only its own
TOO_BIG = 10 ** 400  # no float holds a price past 1.8e308, so a week past this is an int no ledger booked
# What each remote host runs, in a project's folder, to keep the roll call's reading, which arrives on stdin: written
# beside, then put in place. A relative CEO_HOME names a folder of the login's home, never of the project's.
LEAVE = """import os, sys, tempfile
data = sys.stdin.buffer.read(65537)
if len(data) > 65536 or data.count(b"\\n") != 1 or not data.endswith(b"\\n"):
    sys.exit("the reading did not arrive whole")
home = os.path.expanduser(os.environ.get("CEO_HOME") or "~/.ceo")
home, tmp = os.path.abspath(os.path.join(os.path.expanduser("~"), home)), None
try:
    os.makedirs(home, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=".rollcall.json.", suffix=".tmp", dir=home)
    with os.fdopen(handle, "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, os.path.join(home, "rollcall.json"))
except OSError as why:
    try:
        tmp and os.unlink(tmp)
    except OSError:
        pass
    sys.exit("rollcall.json could not be written in " + home + ": " + (why.strerror or str(why)))
"""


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


def signal_group(group, sig):
    """Whether the group exists; macOS can briefly deny a signal while its last members exit."""
    deadline = time.monotonic() + GRACE
    while True:
        try:
            os.killpg(group, sig)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(.02)


def attempt(args, cwd, limit, given=None):
    """What args prints, given on its stdin, and None when it exited 0 within limit seconds, else why it failed. Past
    the limit its whole process group is asked to stop, then killed; a process that left the group on purpose may keep
    running."""
    try:
        with subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL if given is None else subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True) as proc:
            try:
                out, err = proc.communicate(given, timeout=limit)
            except subprocess.TimeoutExpired:
                for sig in (signal.SIGTERM, signal.SIGKILL):
                    signal_group(proc.pid, sig)
                    deadline = time.monotonic() + GRACE
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        proc.communicate(timeout=GRACE)
                    # Reaping the leader does not mean its descendants have stopped.
                    while time.monotonic() < deadline and signal_group(proc.pid, 0):
                        time.sleep(.02)
                return b"", f"timed out after {limit:g} s"
    except OSError as why:
        return b"", f"could not start: {why.strerror}" + (f": {why.filename}" if why.filename else "")
    if proc.returncode:
        said = err.decode("utf-8", "replace").strip().splitlines()
        return out, (f"exited {proc.returncode}" if proc.returncode > 0 else f"ended by signal {-proc.returncode}") + (
            f": {' '.join(said[-1].split())[:300]}" if said else "")
    return out, None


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
    """The commit the board's file of name names, else None: a regular file, opened without waiting on a pipe."""
    try:
        handle = os.open(f"{name}.json", os.O_RDONLY | os.O_NONBLOCK, dir_fd=directory)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return None
        with open(handle, "rb", closefd=False) as file:
            found = json.loads(file.read().decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    finally:
        os.close(handle)
    return found.get("main") if isinstance(found, dict) else None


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


def pull_one(entry, board, limit):
    """Keep the destination directory open through collection and publication, even if its path is replaced."""
    destination = board.resolve()
    locks = destination.parent / f".{destination.name}-pulls"
    try:
        locks.mkdir(exist_ok=True)
        with contextlib.ExitStack() as opened:
            directory = os.open(destination, os.O_RDONLY | os.O_DIRECTORY)
            opened.callback(os.close, directory)
            lock = opened.enter_context((locks / entry["name"]).open("a"))
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return "pull already running"
            return pull_locked(entry, directory, limit)
    except OSError as err:
        return f"could not lock pull: {err.strerror}"


def pull_locked(entry, directory, limit):
    """None once entry's status file is replaced by the one its command printed, else why the last file stays."""
    name, host = entry["name"], entry["host"]
    if "ssh" in entry:
        there = (f"cd {entry['folder']} && {entry['python']} {entry['kernel']} board --name {shlex.quote(name)} "
                 f"--host {shlex.quote(host)}")
        out, why = attempt(["ssh", *SSH, entry["ssh"], there], None, limit)
    else:
        out, why = attempt([os.path.expanduser(entry["python"]), str(KERNEL), "board", "--name", name, "--host", host],
                           os.path.expanduser(entry["folder"]), limit)
    why = why or fault(out, name)
    counted = None if why else json.loads(out).get("main")
    why = why or behind(entry, counted, held(directory, name), limit)  # an older checkout never rolls the board back
    why = why or gone(name)  # under the CEO's lock, which delete holds as it moves the file away
    if not why:
        try:
            write_whole((directory, f"{name}.json"), out)
        except OSError as err:
            why = f"could not be written: {err.strerror}"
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


def leave(ceos, whys, limit, now):
    """Leave the roll call's reading, taken here once at now, on every host an ssh entry names, by one ssh a host: in
    the entry's folder, by its python, as its status file is read, so a python named from that folder runs there too.
    A cd that fails is no special builtin, so the shell goes on in the login's home: a folder gone costs the host no
    reading when its python is named from anywhere else, and one named from that folder fails there in one line."""
    hosts, rollcall = {}, None  # each ssh target's entry, one whose status file was pulled this time if there is one
    for entry, why in zip(ceos, whys):
        if "ssh" in entry and (entry["ssh"] not in hosts or why is None and hosts[entry["ssh"]][1] is not None):
            hosts[entry["ssh"]] = entry, why
    if not hosts:
        return
    try:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import rollcall  # here, where a fault in the roll call costs the pull one line
        data = rollcall.reading(home(), now or datetime.now(timezone.utc)).encode("utf-8")
    except Exception as why:
        said = str(why) if rollcall and isinstance(why, rollcall.Unread) else f"{type(why).__name__}: {why}"
        print(f"the roll call's reading was not taken: {' '.join(said.split())}")
        return
    with ThreadPoolExecutor(max_workers=min(PULLS, len(hosts))) as pool:
        whys = list(pool.map(lambda pair: attempt(["ssh", *SSH, pair[0]["ssh"], f"cd {pair[0]['folder']}; "
                                                   f"{pair[0]['python']} -c {shlex.quote(LEAVE)}"], None, limit, data)[1],
                             hosts.values()))
    for target, why in zip(hosts, whys):
        if why:
            print(f"the roll call's reading was not left on {target}: {why}")


def pull(now=None):
    path = home() / "fleet.json"
    try:
        ceos, copies, limit = config(path)
    except Wrong as why:
        sys.exit(f"fleet: {path}: {why}; write it as {EXAMPLE} shows")
    board = home() / "board"
    board.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=max(1, min(PULLS, len(ceos)))) as pool:
        whys = list(pool.map(lambda entry: pull_one(entry, board, limit), ceos))
    for entry in [entry for entry, why in zip(ceos, whys) if why == LEFT]:
        print(f"{entry['name']}: {LEFT}, so it has no file")
    kept = [pair for pair in zip(ceos, whys) if pair[1] != LEFT]
    ceos, whys = [entry for entry, _ in kept], [why for _, why in kept]
    files = []
    for entry, why in zip(ceos, whys):
        file = board / f"{entry['name']}.json"
        if why:
            print(f"{entry['name']}: " + ("kept the last file" if file.exists() else "has no file yet") + f": {why}")
        if file.exists():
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
    drawer(ceos, whys, limit, now)
    leave(ceos, whys, limit, now)
    if not files and ceos:
        sys.exit(f"fleet: no CEO of {path} has a status file in {board}")
    for copy in copies if files else ():  # every other host's board folder keeps each status file too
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
    job = dict(Label=LABEL, ProgramArguments=[os.path.abspath(sys.executable), str(Path(__file__).resolve()), "pull"],
               StartInterval=300, EnvironmentVariables={"CEO_HOME": str(at)}, StandardOutPath=log,
               StandardErrorPath=log)
    path = folder / f"{LABEL}.plist"
    write_whole(path, plistlib.dumps(job))
    print(f"fleet: wrote {path}, which pulls every 300 s once loaded; this loads it:")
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
    sub.add_parser("install", help="write the LaunchAgent that pulls every 300 s").add_argument(
        "folder", help="where it goes; ~/Library/LaunchAgents is where launchd finds it at login")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)  # each line reaches the job's log as it is said
    return pull(args.now) if args.command == "pull" else install(args.folder)


if __name__ == "__main__":
    sys.exit(main())
