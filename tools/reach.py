#!/usr/bin/env python3
"""How the app reaches a project: to remove something of it on the owner's typed word (app/src-tauri/src/remove.rs runs
it), to tell its CEO one line and read that line's thread back (app/src-tauri/src/tell.rs), and to list its staff and run
one member on the owner's line (app/src-tauri/src/main.rs):

    tools/reach.py drop <project> [intents/<name>.md] --word <word>
    tools/reach.py tell <ceo> [--thread <id>] -- <line>
    tools/reach.py thread <ceo> <id>
    tools/reach.py pin <ceo> --where <part> -- <words>
    tools/reach.py staff <ceo>
    tools/reach.py staff-run <ceo> <name> -- <line>
    tools/reach.py made <ceo> <name>|<key>
    tools/reach.py piece <ceo> <key>
    tools/reach.py assign <ceo> <name> [<how often> <what it is for>]
    tools/reach.py dismiss <ceo> [<name>]
    tools/reach.py press <ceo> <key> yes|no|back [-- <line>]
    tools/reach.py talk <project> [--before <cursor>] [--after <cursor>]

With an intent it runs `ceo.py drop <intent> --word <word>` in that project's folder of $CEO_HOME/fleet.json, here or
over ssh as the pull does, then pulls the project's status file again so the board drops the intent at once (a failed
pull is said on stderr: the drop was done). Without one it first pulls the project's status file again and refuses
while that file (the last one when the pull fails) shows open work, as the app's model.js reads it: an open intent's
map, keyed in the book or not, an order of the wave neither merged, landed nor cut, an order on top of the maps or a
bug fix not yet landed, an order waiting for the owner's word, or a live agent; `ceo.py drop --project` would drop
those intents and cut their orders. Only then does it run `ceo.py drop --project <project> --word <word> --idle` here,
which refuses in turn, before any change, while the project's main fetched now holds open work the status file could
not show yet, and else moves the CEO's fleet entry and status file into a backup folder itself. On exit 0 it prints
the kernel's one sentence on stdout, else passes on its stderr; it exits as the kernel did, and refuses anything else
with exit 2. `tell` runs `ceo.py tell --detach` (the line for a far project, or for one that another CEO leads, `led_by`, when
that CEO's chat has its window on this machine, is recorded in the project with `--chat` and left for ceo_hand.py here), `thread` `ceo.py tell --show <id>` (with why a line still waits) and `pin` `ceo.py pin --detach
--where <part>` (the owner's pin on a part of the app, whose id names the part), as the pull runs it, and print what it
printed, or exit 1 with why it failed. `staff` prints what `ceo.py staff --json` printed, or exits 1 with why; `staff-run`
runs `ceo.py staff run <name> -- <line>` with no time limit but the kernel's own, prints its last line and exits 0 when
the member ran (exit 0, or 1 with a line said: a failed run is a run); exit 1 with nothing said is a run that died, passed on
with the last line of its stderr; else it exits as the kernel did with its stderr. Both refuse with exit 2
a CEO not in fleet.json; `staff-run` also a member name that is not ceo_staff.MEMBER's, and a line that is blank, over
300 characters or holds a control or line-separator character. `made` prints the absolute path of the file the
member's last run made, when it ended at exit 0 naming one in the project's folder (a far project's copied, at most
20,000,000 bytes, into $CEO_HOME/made/<ceo>/<name>/), else exits 2 saying it made nothing to open; `assign` runs `ceo.py
staff assign` where the project lives, with the kernel's own brief routines/agent.md, or, given a name alone, brings back one
let go; `dismiss` runs `ceo.py staff dismiss`; both print its JSON, or exit 1 with the last line of its stderr. `talk` prints the
CEO's real conversation on this Mac (tools/talk.py), or that of the CEO its entry's `led_by` names, as one JSON object:
a page, the page before a cursor `older`, or what is new since a cursor `end`; `"found": false` when there is none here.
`piece` prints a prepared piece as it is now, one JSON object: its row of `press --show` (or `staff --json` on an older kernel), or `state` "gone",
the `text` a yes acts on (null when it is none to read), its `size`, `why` it can get no yes, and why this Mac can sign none (`locked`).
`press` signs his answer to a prepared piece with $CEO_HOME/press.key for `ceo.py press` where the project lives, and exits as that did."""
import argparse, hashlib, json, os, re, shlex, subprocess, sys  # noqa: E401
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fleet  # noqa: E402
import talk as real  # noqa: E402
sys.path.append(str(fleet.KERNEL.parent))
import ceo_hand  # noqa: E402

INTENT = re.compile(r"intents/[A-Za-z0-9][A-Za-z0-9._-]{0,100}\.md")
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")  # a thread's id
PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}")  # a part of the app's screen, as its data-pin names it
MEMBER = re.compile(r"[a-z][a-z0-9-]{0,39}")  # a staff member's name, as ceo_staff.MEMBER
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
KEY = re.compile("[0-9a-f]{64}")  # a prepared piece's key
UNREADABLE = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")  # what no text for reading holds
LARGEST, LONGEST = 20_000_000, 2_000_000  # bytes of a file copied home, and of a text the app shows
PROGRAMS = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")  # where an agent's program stands: an app opened from the Dock hands down the system's folders alone


def argv(entry, project, intent, word):
    """(the drop's argv, the folder it runs in, None over ssh): an intent's in its project's folder, a project's here."""
    if not intent:
        return [sys.executable, str(fleet.KERNEL), "drop", "--project", project, "--word", word, "--idle"], str(fleet.home())
    return kernel(entry, ["drop", intent, "--word", word])


def kernel(entry, args):
    """(the argv of `ceo.py <args>` in entry's folder, that folder or None over ssh): here this kernel's ceo.py, as the
    pull runs it; over ssh the entry's, every argument quoted and the folder as written (fleet.py's pull)."""
    if "ssh" in entry:
        there = f"cd {entry['folder']} && {entry['python']} {entry['kernel']} {' '.join(map(shlex.quote, args))}"
        return ["ssh", *fleet.SSH, entry["ssh"], there], None
    return [os.path.expanduser(entry["python"]), str(fleet.KERNEL), *args], os.path.expanduser(entry["folder"])


def told(args):
    """`tell`, `thread` and `pin`: (0, what ceo.py printed), (1, why its run failed) or (2, why it is refused before any run)."""
    if args.command == "pin" and not (args.where and PART.fullmatch(args.where)):
        return 2, f"{args.where!r} is no part of the app: a pin's --where is its data-pin id"
    if bad := [one for one in (args.thread, args.id) if one is not None and not WORD.fullmatch(one)]:
        return 2, f"{bad[0]!r} is no thread id"
    if args.line is not None and (not args.line.strip() or len(args.line) > 2000 or CONTROL.search(args.line)):
        return 2, "a line holds 1 to 2,000 characters and no control character"
    entry, limit = found(args.ceo)
    if entry is None:
        return 2, limit
    flags = ["--thread", args.thread] if args.thread else []
    asked = ["tell", "--detach", *flags, "--", args.line] if args.line is not None else ["tell", "--show", args.id]
    asked = ["pin", "--detach", "--where", args.where, "--", args.line] if args.command == "pin" else asked
    lead = leader(args.ceo)[1] or entry
    if args.command == "tell" and args.line is not None and ("ssh" in entry or lead != entry) and (chat := open_chat(entry, lead, asked, limit)):
        return chat
    out, why = fleet.attempt(*kernel(entry, asked), limit)
    said = out.decode("utf-8", "replace")
    return (1, why) if why else (0, standing(entry, lead, said) if args.command == "thread" else said)


def leader(project):
    """(name, entry) of the CEO whose chat is project's too, `led_by` followed to its end; (name, None) for a circle or one not listed."""
    ceos, name = {one["name"]: one for one in fleet.config(fleet.home() / "fleet.json")[0]}, project
    while "led_by" in ceos.get(name, {}):
        name = ceos.pop(name)["led_by"]  # taken out, so a circle of leaders ends at nobody
    return name, ceos.get(name)


def home(entry, lead):
    """What tells entry's lines from its leader's own in the folder where they wait: its folder, None when it leads itself."""
    return None if lead == entry else os.path.expanduser(entry["folder"])


def standing(entry, lead, said):
    """The thread ceo.py printed, with why each line that waits for a window here still does; a hand that died is started again.
    A led project's line waits in its leader's folder, or in its own when it was typed there."""
    thread = json.loads(said)
    for folder, whose in {(os.path.expanduser(lead["folder"]), home(entry, lead)), (os.path.expanduser(entry["folder"]), None)}:
        left = [line for _, line in ceo_hand.lines(folder)]
        for line in thread["lines"]:
            if any((one["id"], one["ssh"], one.get("home")) == (line.get("id"), entry.get("ssh"), whose) for one in left):
                line["stands"] = "waiting: " + (left[0].get("why") or "the CEO's window is looked at now")
        ceo_hand.start(folder)
    return json.dumps(thread) + "\n"


def open_chat(entry, lead, asked, limit):
    """The line of a far project, or of one that lead leads, for lead's living chat, whose window is on this machine: recorded where
    the project lives (record, idea, thread) as `chat`, then left for the hand here (ceo_hand.py), which gives it to a run there once
    the chat ends. None when no chat lives here."""
    local, folder = os.path.expanduser(lead["folder"]), entry["folder"] if "ssh" in entry else os.path.expanduser(entry["folder"])
    if ceo_hand.chat(local) == (None, ""):
        return None
    out, why = fleet.attempt(*kernel(entry, [*asked[:2], "--chat", *asked[2:]]), limit)
    number = last(out.decode("utf-8", "replace"))
    if why or not number.isdecimal():
        return 1, why or f"{entry['host']} named no line: {number!r}"
    # the chat writes its reply there over ssh: `host` is only a label, `ssh` the target every road of the fleet takes
    path = (f"{entry['ssh']}:" if "ssh" in entry else "") + str(PurePosixPath(folder, ".ceo/tell", f"{number}.reply.json"))
    ceo_hand.give(local, int(number), ceo_hand.chat_text(asked[-1], number, path, "" if lead == entry else entry["name"]),
                  kernel(entry, ["tell", "--detach", "--requeue", number])[0], entry.get("ssh"), home(entry, lead))
    return 0, f"{number}\n"


def found(ceo, absent=None):
    """(ceo's entry of fleet.json, the fleet's time limit), or (None, why it cannot be reached: absent when it is not listed)."""
    path = fleet.home() / "fleet.json"
    try:
        ceos, _, limit = fleet.config(path)
    except fleet.Wrong as why:
        return None, f"{path} cannot be read: {why}"
    entry = next((one for one in ceos if one["name"] == ceo), None)
    return (entry, limit) if entry else (None, absent or f"{ceo} is not in {path}")


def staff(rest):
    """`staff <ceo>` and `staff-run <ceo> <name> -- <line>`: (exit, stdout, stderr), refused with 2 before any run."""
    run = rest[:1] == ["staff-run"]
    if len(rest) != (5 if run else 2) or run and rest[3] != "--":
        return 2, "", "reach: refused: reach.py staff <ceo>, or reach.py staff-run <ceo> <name> -- <line>"
    entry, limit = found(rest[1])
    if entry is None:
        return 2, "", f"reach: refused: {limit}"
    if not run:
        out, why = fleet.attempt(*kernel(entry, ["staff", "--json"]), limit)
        return (1, "", f"reach: {why}") if why else (0, out.decode("utf-8", "replace"), "")
    name, line = rest[2], rest[4]
    if not MEMBER.fullmatch(name):
        return 2, "", f"reach: refused: {name!r} is no member's name"
    if not line.strip() or len(line) > 300 or CONTROL.search(line):
        return 2, "", "reach: refused: a member's line holds 1 to 300 characters, not all blank, and no control character"
    command, folder = kernel(entry, ["staff", "run", name, "--", line])
    try:  # no limit here: `ceo.py staff run --timeout` bounds the member's run
        done = subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
    except OSError as why:
        return 127, "", f"reach: the member could not start: {why}"
    said = last(done.stdout)
    if done.returncode == 0 or done.returncode == 1 and said:  # exit 1: the member ran and failed, a recorded run
        return 0, f"{said}\n", ""
    if done.returncode == 1:  # nothing said: the kernel itself died, and no run may be recorded
        return 1, "", last(done.stderr) or "reach: the run died and did not say why"
    return (done.returncode if done.returncode > 0 else 1), "", (done.stderr or said).rstrip("\n")


def made(rest):
    """`made <ceo> <name>`: (exit, the path here of the file the member's last run made, why not)."""
    if len(rest) != 3 or not (KEY.fullmatch(rest[2]) or rest[0] == "made" and MEMBER.fullmatch(rest[2])):
        return 2, "", "reach: refused: reach.py made <ceo> <name>, a member's name or a piece's key, or reach.py piece <ceo> <key>"
    entry, limit = found(rest[1])
    if entry is None:
        return 2, "", f"reach: refused: {limit}"
    if KEY.fullmatch(rest[2]):
        out, why = fleet.attempt(*kernel(entry, ["press", "--show", rest[2]]), limit)
        if why and (why == "exited 2" or why.startswith("exited 2:")):  # an older kernel has no `press --show`
            out, why = fleet.attempt(*kernel(entry, ["staff", "--json"]), limit)
    else:
        out, why = fleet.attempt(*kernel(entry, ["staff", "--json"]), limit)
    if why:
        return 1, "", f"reach: {why}"
    nothing = (2, "", f"reach: refused: {rest[2]} made nothing to open")
    try:
        listed = json.loads(out.decode("utf-8", "replace"))
    except (ValueError, RecursionError):
        listed = None
    if KEY.fullmatch(rest[2]):
        return piece(entry, limit, rest, listed or [])
    one = next((one for one in listed if isinstance(one, dict) and one.get("name") == rest[2]), {}) if isinstance(listed, list) else {}
    last = one.get("last") if isinstance(one.get("last"), dict) else {}
    path = last.get("artifact") if type(last.get("exit")) is int and last["exit"] == 0 else None
    if not isinstance(path, str) or not path or path.startswith("/") or ".." in PurePosixPath(path).parts or "\0" in path:
        return nothing
    if "ssh" not in entry:
        folder = Path(os.path.expanduser(entry["folder"])).resolve()
        file = (folder / path).resolve()
        return (0, f"{file}\n", "") if file.is_relative_to(folder) and file.is_file() else nothing
    out, why = content(entry, path, limit)
    return nothing if why or len(out) > LARGEST or not PurePosixPath(path).name else kept(rest, path, out)


def content(entry, path, limit):
    """(the bytes of the file at path in the project's folder, at most one more than LARGEST, why not)."""
    head = ["head", "-c", str(LARGEST + 1), "--", path]
    if "ssh" in entry:
        return fleet.attempt(["ssh", *fleet.SSH, entry["ssh"], f"cd {entry['folder']} && {shlex.join(head)}"], None, limit)
    return fleet.attempt(head, os.path.expanduser(entry["folder"]), limit)


def kept(rest, path, data):
    """`made`'s answer: the path of a copy here of the project's file at path, which holds data whole."""
    (copy := fleet.home() / "made" / rest[1] / rest[2] / PurePosixPath(path).name).parent.mkdir(parents=True, exist_ok=True)
    (part := copy.with_name(f".{copy.name}.part")).write_bytes(data)
    part.replace(copy)
    return 0, f"{copy}\n", ""


def piece(entry, limit, rest, listed):
    """`piece <ceo> <key>`: (0, what was prepared, as it is now, as one JSON object, ""); `made <ceo> <key>`: a copy of its very bytes."""
    one = listed if isinstance(listed, dict) and "state" in listed else next(
        ({**one, "name": who["name"]} for who in (listed if isinstance(listed, list) else ()) for one in who.get("pieces") or [] if one["key"] == rest[2]), {"state": "gone"})
    data, why = content(entry, one["file"], limit) if "file" in one else (b"", None)
    if why and why.startswith(("exited 255", "timed out")):  # ssh's own failure says nothing of the file
        return 1, "", f"reach: {why}"
    same = not why and hashlib.sha256(data).hexdigest() == one.get("bytes")
    why = None if same or "file" not in one else f"{one['file']} " + ("is too large to bring here" if len(data) > LARGEST else
        "changed after it was prepared" if "bytes" in one else "cannot be checked: the kernel of its project is older than this one")
    if rest[0] == "made":
        return kept(rest, one["file"], data) if same else (2, "", f"reach: refused: {why or 'this piece is listed no more'}")
    text = data.decode("utf-8", "replace") if same and len(data) <= LONGEST else "\0"
    locked = None if (fleet.home() / "press.key").is_file() else "This Mac has no key for your press: the CEO makes it when it installs the app"
    readable = not UNREADABLE.search(text) and text.encode() == data
    return 0, json.dumps({**one, "text": text if readable else None, "size": len(data), "why": why, "locked": locked}) + "\n", ""


def assign(rest):
    """`assign <ceo> <name> [<how often, or ""> <what it is for>]` and `dismiss <ceo> [<name>]`: (exit, the kernel's JSON, why not)."""
    if len(rest) not in ((3, 5) if rest[0] == "assign" else (2, 3)):
        return 2, "", "reach: refused: reach.py assign <ceo> <name> [<how often> <what it is for>], or reach.py dismiss <ceo> [<name>]"
    entry, limit = found(rest[1])
    if entry is None:
        return 2, "", f"reach: refused: {limit}"
    new = [f"--trade={rest[4]}", "--brief=routines/agent.md", *([f"--every={rest[3]}"] if rest[3] else [])] if len(rest) == 5 else []
    out, why = fleet.attempt(*kernel(entry, ["staff", rest[0], *new, "--json", *(["--", rest[2]] if rest[2:] else [])]), limit)
    return (1, "", re.sub(r"^exited \d+: ", "", why)) if why else (0, out.decode("utf-8", "replace"), "")


def press(rest):
    """`press <ceo> <key> yes|no|back [-- <line>]`: (exit, what came of it, why not)."""
    if len(rest) not in (4, 6) or rest[4:5] not in ([], ["--"]):
        return 2, "", "reach: refused: reach.py press <ceo> <key> yes|no|back [-- <line>]"
    entry, limit = found(rest[1])
    if entry is None:
        return 2, "", f"reach: refused: {limit}"
    text = f"{rest[2]}\n{rest[3]}\n{''.join(rest[5:])}\n".encode("utf-8", "surrogateescape")  # as ceo_press.verify reads it
    command, folder = kernel(entry, ["press", *rest[2:]])
    try:  # no limit here: `ceo.py press --timeout` bounds the act
        signed = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(fleet.home() / "press.key"), "-n", "ceo-press"], input=text, capture_output=True)
        if signed.returncode:
            raise OSError(f"press.key cannot sign: {last(signed.stderr.decode('utf-8', 'replace'))}")
        done = subprocess.run(command, cwd=folder, input=signed.stdout, capture_output=True)
    except OSError as why:
        return 2, "", f"reach: refused: {why}"
    out, err = (last(said.decode("utf-8", "replace")) for said in (done.stdout, done.stderr))
    return (0, f"{out}\n", err) if not done.returncode else (
        max(done.returncode, 1), "", err or out or "reach: how it ended is not known here: the board says where the piece stands")


def talk(rest):
    """`talk <project> [--before <cursor>] [--after <cursor>]`: (exit, the conversation as one JSON object, why not)."""
    flags = dict(zip(rest[2::2], rest[3::2]))
    if len(rest) < 2 or len(rest) != 2 + 2 * len(flags) or not set(flags) <= {"--before", "--after"}:
        return 2, "", "reach: refused: reach.py talk <project> [--before <cursor>] [--after <cursor>]"
    project = name = rest[1]
    if not name.strip() or name.startswith(".") or "/" in name or CONTROL.search(name):
        return 2, "", f"reach: refused: {name!r} is no project's name"
    path = fleet.home() / "fleet.json"
    try:
        name, lead = leader(project)
        owner = json.loads(path.read_text(encoding="utf-8")).get("owner")
        said = real.talk(lead["folder"], owner if isinstance(owner, str) else "", flags.get("--before"), flags.get("--after")) if lead else None
    except (real.Wrong, fleet.Wrong, OSError) as why:
        return 2 if isinstance(why, real.Wrong) else 1, "", f"reach: the conversation cannot be read: {why}"
    said = {"shared": name if name != project else None, **said} if said else {}
    return 0, json.dumps({"project": project, "found": bool(said), **said}) + "\n", ""


def open_work(status):
    """What open work a status file shows, as the app's model.js `busy` reads it, one phrase each: [] for none."""
    of = lambda value, key: value.get(key) if isinstance(value, dict) else None
    listed = lambda value: value if isinstance(value, list) else []
    work = [f"{of(one, 'intent')} is open" for one in listed(of(status, "maps")) if of(one, "open") is True]
    work += [f"{of(one, 'order')} is {of(one, 'stage')}" for one in listed(of(of(status, "wave"), "orders"))
             if isinstance(of(one, "stage"), str) and of(one, "stage")]
    work += [f"order {of(one, 'number')} is {of(one, 'state')}" for one in listed(of(status, "on_top"))
             + [row for lane in ("building", "stuck") for row in listed(of(of(status, "bugs"), lane))] if isinstance(one, dict)]
    work += [f"{of(one, 'slug')} waits for the owner's word" for one in listed(of(of(status, "status"), "rows"))
             if of(one, "state") == "waiting"]
    agents = len(listed(of(of(status, "status"), "agents")))
    return work + [f"live agents: {agents}"] * bool(agents)


def idle(entry, limit):
    """Why the project of entry may not be deleted now, or None: its status file, pulled again, shows open work."""
    board = fleet.home() / "board"
    board.mkdir(parents=True, exist_ok=True)
    fleet.pull_one(entry, board, limit)  # a failed pull leaves the last file, the one the app drew
    try:
        status = json.loads((board / f"{entry['name']}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as why:
        return f"its status file cannot be read, so its open work is unknown: {why}"
    if work := open_work(status):
        return f"it has open work, which a delete would drop: {'; '.join(work)}"
    return None


def last(text):
    """The last line of text that is not blank, stripped, or ""."""
    return next((line.strip() for line in reversed(text.splitlines()) if line.strip()), "")


def main(args=None):
    args = sys.argv[1:] if args is None else list(args)
    had = os.environ.get("PATH") or os.defpath
    os.environ["PATH"] = os.pathsep.join([had, *(one for one in map(os.path.expanduser, PROGRAMS) if one not in had.split(os.pathsep))])
    if args[:1] in (["staff"], ["staff-run"], ["made"], ["assign"], ["dismiss"], ["talk"], ["press"], ["piece"]):  # by hand: a member's line may start with a dash
        code, out, err = {"made": made, "assign": assign, "dismiss": assign, "talk": talk, "press": press, "piece": made}.get(args[0], staff)(args)
        sys.stdout.write(out)
        sys.stderr.write(f"{err}\n" if err else "")
        return code
    parser = argparse.ArgumentParser(prog="reach.py", description="Reach a project of the fleet.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, words, unset in (("tell", "line", dict(id=None, where=None)), ("thread", "id", dict(thread=None, line=None, where=None)),
                               ("pin", "line", dict(id=None, thread=None))):
        one = commands.add_parser(name)
        for arg in ("ceo", words, *{"tell": ["--thread"], "pin": ["--where"]}.get(name, [])):
            one.add_argument(arg)
        one.set_defaults(**unset)
    drop = commands.add_parser("drop")
    drop.add_argument("project")
    drop.add_argument("intent", nargs="?", default="")
    drop.add_argument("--word", required=True)
    args = parser.parse_args(args)
    if args.command != "drop":
        code, said = told(args)
        sys.stdout.write(said) if code == 0 else print(f"reach: {said}" if code == 1 else said, file=sys.stderr)
        return code
    if args.intent and not INTENT.fullmatch(args.intent):
        parser.error(f"{args.intent} is not an intent path intents/<name>.md")
    entry, limit = found(args.project, f"{args.project} is not a project of fleet.json")
    if entry is None:
        print(f"reach: refused: {limit}", file=sys.stderr)
        return 2
    if not args.intent and (why := idle(entry, limit)):
        print(f"reach: refused: {args.project} stays: {why}", file=sys.stderr)
        return 2
    limit = limit if args.intent else None  # a project's delete may wait on its builds: no limit cuts it halfway
    command, folder = argv(entry, args.project, args.intent, args.word)
    try:
        done = subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              errors="replace", timeout=limit)
    except subprocess.TimeoutExpired:
        print(f"reach: the drop was stopped after {limit:g} s", file=sys.stderr)
        return 124
    except OSError as why:
        print(f"reach: the drop could not start: {why}", file=sys.stderr)
        return 127
    if done.returncode:
        sys.stderr.write(done.stderr or f"{last(done.stdout)}\n")
        return done.returncode
    if args.intent and (why := fleet.pull_one(entry, fleet.home() / "board", limit)):
        print(f"reach: {args.project}'s status file was not pulled again: {why}", file=sys.stderr)
    print(last(done.stdout) or last(done.stderr))
    return 0


if __name__ == "__main__":
    sys.exit(main())
