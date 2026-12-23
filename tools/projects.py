"""The projects fleet.json does not list yet: the board pull (tools/fleet.py) gives each that lives a row of its own.

Every machine runs this file, a far one as text, by the ssh that leaves the roll call's reading (on stdin) as its rollcall.json.
It prints one line of JSON: `rows`, what the project in each folder asked about is known by, null for one that cannot be read;
and `new`, the living projects of its projects.txt in none of those folders. A project is known by its folder and its `origin`,
so a copy of a folder is that folder's project. What was said of a row is kept in $CEO_HOME/.board-pulls/.projects.json for the
day its machine is silent; a row nothing is known of holds back every folder of its name. What the owner removed counts as one."""
import sys
sys.path = [path for path in sys.path if path or __name__ != "__main__"]  # as text it runs in a project's folder: none of its files
import fcntl, json, os, re, shlex, shutil, socket, subprocess, tempfile
from pathlib import Path
LIFE = 3 * 86400  # seconds since its newest commit after which nobody works on a project
def git(folder, *args):
    """What git prints in folder, None when it fails."""
    try:
        done = subprocess.run(["git", "-C", folder, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return None if done.returncode else os.fsdecode(done.stdout).strip()
def spelled(url):
    """One host/path for every way git spells a remote, `<machine>:<folder>` among them."""
    found = re.fullmatch(r"(?:[a-z][a-z0-9+.-]*://)?(?:[^@/]*@)?(?:(?:ssh|www)\.)?([^:/]+)(?::\d+(?=[:/]))?[:/]+(?:~/)?"
                         r"(.*?)(?:/?\.git)?/*", url, re.I | re.S)
    return ("/".join(found.groups()) if found else url).lower()
def at_home(path):
    """path as the login's home reads it: with its ~, and a relative one from there."""
    return os.path.abspath(os.path.join(os.path.expanduser("~"), os.path.expanduser(path)))
def known_by(folder, machine):
    """What the project in folder is known by: its place and its origin, through every folder it was copied from."""
    known = []
    for _ in range(9 if git(folder, "rev-parse", "--git-dir") is not None else 0):  # never round a loop of copies
        folder = os.path.realpath(folder)
        inside = os.path.relpath(folder, os.path.realpath(os.path.expanduser("~")))
        known += [spelled(f"{machine}:{folder}")] + [spelled(f"{machine}:{inside}")] * (machine != "." and inside[0] != ".")
        url = re.sub("^file://(localhost)?", "", git(folder, "remote", "get-url", "origin") or "")
        if not url or "://" in url or ":" in url.partition("/")[0]:
            return known + [spelled(url)] * bool(url)
        folder = os.path.join(folder, url)
    return known or None
def lives(folder, now):
    """When a living project's newest commit was made, else None: no linked worktree, nothing under a temporary folder (one that
    holds the whole home is none), a commit of the last three days on its branch, and more than `ceo.py init` leaves."""
    under = lambda path, root: (os.path.realpath(path) + "/").startswith(os.path.realpath(root).rstrip("/") + "/")
    roots = [*filter(None, map(os.environ.get, ("TMPDIR", "TEMP", "TMP"))), "/tmp", "/var/tmp", "/var/folders"]
    if not (os.path.isdir(f"{folder}/.git") and os.path.isfile(f"{folder}/ceo.toml")) or any(
            under(folder, root) and not under(os.path.expanduser("~"), root) for root in roots):
        return None
    at, _, *parents = (git(folder, "rev-list", "--timestamp", "--parents", "-1", "HEAD") or "0 -").split()
    more = any(git(folder, "cat-file", "-e", f"{one}:ceo.toml") is not None for one in parents)
    for kind, ended, one in (("intents", ".closed", r"(?!README\.md).+\.md"), ("orders", ".cut", r"\d+-.+\.md")):
        names = {path.name for path in Path(folder, kind).glob("*")}
        more = more or any(re.fullmatch(one, name) and name[:-3] + ended not in names for name in names)
    return int(at) if more and abs(now - int(at)) <= LIFE else None
def told(home, machine, now, folders):
    """What one machine says."""
    rows, seen, new = {}, set(), []
    spot = lambda path: (os.stat(path).st_dev, os.stat(path).st_ino)
    for one in folders:
        try:
            rows[one] = known_by(folder := at_home(os.path.expandvars(shlex.split(one)[0])), machine)
            seen.add(spot(folder))
        except (OSError, ValueError, IndexError):
            rows.setdefault(one)
    text = lambda path: path.read_text("utf-8", "replace") if os.access(path, os.R_OK) and path.is_file() else ""
    for folder in map(str.strip, text(Path(home, "projects.txt")).splitlines()):
        try:
            if not os.path.isabs(folder) or spot(folder) in seen or not (at := lives(folder, now)):
                continue
            seen.add(spot(folder))
        except (OSError, ValueError):  # gone, or not to be entered
            continue
        tick = re.search(r"^Last tick: (\d{4}-\d\d-\d\dT[\d:]+)", text(Path(folder, "STATUS.md")), re.M)  # in UTC, as kernels write it
        new.append(dict(folder=folder, known=known_by(folder, machine) or [], rank=[tick[1] if tick else "", at]))
    return dict(rows=rows, new=new)
def load(path):
    """The JSON at path, {} when there is none to read."""
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        return {}
def put(path, data, still=lambda: True):
    """Write path whole, unless still, asked last of all, says no; whether it was written."""
    handle, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with open(handle, "wb") as out:
            out.write(data); out.flush(); os.fsync(out.fileno())
        if path.exists(): shutil.copymode(path, tmp)
        return still() and not os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
def settled(home):
    """fleet.json as read, what it holds, and its rows with those removed: `ceo.py drop` saves a row before it takes it out."""
    raw = (home / "fleet.json").read_bytes()
    fleet = json.loads(raw)
    rows = [(one["name"], one) for one in fleet["ceos"]]
    for kept in (home / "backups").glob("deleted-*"):
        name, saved = re.sub(r"-(\d{4}-\d\d-\d\d|\d{8})(-\d+)?$", "", kept.name[len("deleted-"):]), load(kept / "fleet-entry.json")
        rows += [(name, one) for one in (saved if isinstance(saved, list) else [saved]) if isinstance(one, dict)]
    rows += [(one["name"], {}) for one in fleet.get("deleted") or () if one["name"] not in dict(rows)]  # its name alone is left
    return raw, fleet, [{"name": name, "folder": name, **{key: value for key, value in one.items() if isinstance(value, str)}}
                        for name, one in rows]
def place(row):
    """The machine of a row and its folder there, as a shell reads it."""
    return (row["ssh"], row["folder"]) if "ssh" in row else (".", shlex.quote(os.path.expanduser(row["folder"])))
def question(home, machine, now):
    """What python runs on machine: this file, a CEO home ("": its own), its name, the time and its rows' folders."""
    folders = dict.fromkeys(where for one, where in map(place, settled(home)[2]) if one == machine)
    this = ["-B", __file__, str(home)] if machine == "." else ["-c", Path(__file__).read_text("utf-8"), ""]
    return [*this, machine, str(int(now.timestamp())), *folders]
def entry(one, ceos, names, asked):
    """The row of a new project, on a far machine as the row it was asked by (asked) writes its own; None once none is left."""
    beside = sorted((row for row in ceos if row.get("ssh", ".") == one["machine"]), key=lambda row: row["name"] != asked)
    base, like = os.path.basename(one["folder"].rstrip("/")).lstrip(".-") or "project", beside[0] if beside else {}
    name = next(name for name in (base, *(f"{base}-{at}" for at in range(2, len(names) + 3))) if name.casefold() not in names)
    new = dict(name=name, host=like.get("host") or socket.gethostname().split(".")[0], folder=one["folder"])
    if one["machine"] == ".":
        return new
    rooted = lambda word, folder: word if re.match(r"[/~$\"'\\]", word) else f"{folder}/{word}"  # it runs from another folder
    paths = {key: rooted(like[key], rooted(like["folder"], "~")) if key == "kernel" or "/" in like[key] else like[key]
             for key in ("kernel", "python") if key in like}
    return dict(new, ssh=like["ssh"], folder=shlex.quote(one["folder"]), **paths) if like else None
def add(home, answers):
    """Write into fleet.json a row for each new project of answers, {machine: (the row it was asked by, what it printed)}, and
    return their names. Pulls take turns, and the list is replaced only while it is what was read, else read again."""
    said, new = {}, []
    for machine, (_, out) in answers.items():
        try:
            line = json.loads(out.splitlines()[-1])
            new += [dict(one, machine=machine) for one in line["new"]]
            said.update({f"{machine} {where}": known for where, known in line["rows"].items() if known})
        except (ValueError, LookupError, TypeError):  # it is silent, or another program answered
            continue
    memory, path = home / ".board-pulls" / ".projects.json", (home / "fleet.json").resolve()
    memory.parent.mkdir(exist_ok=True)
    base = lambda folder: os.path.basename(folder.rstrip("/ '\"")).casefold()
    with memory.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        before = load(memory)
        for _ in range(9):
            raw, fleet, rows = settled(home)
            keys, names, added = [" ".join(place(row)) for row in rows], {row["name"].casefold() for row in rows}, []
            after = {key: known for key, known in {**before, **said}.items() if key in keys}
            known = {one for them in after.values() for one in them}
            blind = {base(word) for key, row in zip(keys, rows) if key not in after for word in (row["name"], row["folder"])}
            for one in sorted(new, key=lambda one: one["rank"], reverse=True):  # of a project's folders, first the one that ticks
                if not known & {*one["known"]} and base(one["folder"]) not in blind and (
                        row := entry(one, fleet["ceos"], names, answers[one["machine"]][0])):
                    known.update(one["known"])
                    names.add(row["name"].casefold())
                    added.append(row)
                    after[" ".join(place(row))] = one["known"]
            if after != before:
                put(memory, json.dumps(after, indent=1).encode())
            fleet["ceos"] += added
            text = json.dumps(fleet, indent=2, ensure_ascii=False) + "\n"
            if not added or put(path, text.encode("utf-8", "backslashreplace"), lambda: path.read_bytes() == raw):
                return [row["name"] for row in added]
    return []
if __name__ == "__main__":
    HOME, FAILED = sys.argv[1] or at_home(os.environ.get("CEO_HOME") or "~/.ceo"), None
    if not sys.argv[1]:  # far: the roll call's reading comes with the question
        try:
            DATA = sys.stdin.buffer.read(65537)
            os.makedirs(HOME, exist_ok=True)
            FAILED = None if len(DATA) <= 65536 and DATA.count(b"\n") == 1 and DATA.endswith(b"\n") and put(
                Path(HOME, "rollcall.json"), DATA) else "the reading did not arrive whole"
        except OSError as why:
            FAILED = f"rollcall.json could not be written in {HOME}: {why.strerror or why}"
    print(json.dumps(told(HOME, sys.argv[2], int(sys.argv[3]), sys.argv[4:])), flush=True)
    sys.exit(FAILED)
