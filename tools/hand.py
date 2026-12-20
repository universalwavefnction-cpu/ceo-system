#!/usr/bin/env python3
"""Hand a CEO chat its book from $CEO_HOME/board/<name>.json (standard library only; imports no kernel module).

Run with no argument as a Claude Code SessionStart hook, it reads the hook's JSON from stdin (`cwd`; this process's
folder when stdin is empty or unreadable), takes that folder's git top level (or the folder itself), and for every
entry of $CEO_HOME/fleet.json whose `folder` (with a leading `~` read as this machine's home) resolves to that folder,
prints that CEO's book directly from $CEO_HOME/board/<name>.json. It exits 0 always and prints nothing when fleet.json
is missing or unreadable or no entry names the folder (a linked worktree has its own top level, so it gets nothing).

Run as `tools/hand.py install <settings.json>...`, it validates every file first, then atomically merges this
SessionStart hook into each file (through symlinks, preserving permissions and existing hooks) once.
"""
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HOOK_MATCHER = "startup|resume|clear|compact"
ANSWER = "Answer the owner on where this project stands from this book alone, never from memory."  # every book
STUCK_WHY = {
    "record": "built, but its record does not count it: the CEO mends the record",
    "stopped": "its work cannot start or is held: the CEO moves it on",
    "answer": "no order that finishes it is at work: it waits on the owner's answer",
    "unfinished": "no order that finishes it is at work: the CEO files or declares one",
    "unnamed": "it fits none of the book's reasons: the CEO looks into it",
}


def ceo_home():
    """$CEO_HOME, ~/.ceo by default, made absolute."""
    return Path(os.path.abspath(Path(os.environ.get("CEO_HOME") or "~/.ceo").expanduser()))


def read_json(path):
    """Parse JSON from regular file path without blocking on pipes; raises FileNotFoundError if absent."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        with open(fd, "rb", closefd=False) as file:
            return json.loads(file.read().decode("utf-8"))
    finally:
        os.close(fd)


def read_cwd():
    """The session folder named in stdin's hook JSON, else this process's working directory."""
    try:
        raw = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()
    except (OSError, ValueError):
        raw = ""
    if raw.strip():
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            data = None
        cwd = data.get("cwd") if isinstance(data, dict) else None
        if isinstance(cwd, str) and cwd.strip() and "\0" not in cwd:
            return Path(cwd).expanduser()
    return Path.cwd()


def git_top(folder):
    """The git top-level directory containing folder, else folder itself, resolved."""
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    try:
        done = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-toplevel"],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, env=env)
        top = done.stdout.rstrip("\r\n")
        if done.returncode == 0 and top:
            return Path(top).resolve()
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        return Path(folder).resolve()
    except OSError:
        return Path(os.path.abspath(str(folder)))


def matching_ceos(home, top):
    """Entries of $CEO_HOME/fleet.json whose folder resolves to top."""
    try:
        found = read_json(home / "fleet.json")
    except (OSError, ValueError, RecursionError):
        return []
    if not isinstance(found, dict) or not isinstance(found.get("ceos"), list):
        return []
    matched = []
    for entry in found["ceos"]:
        if not isinstance(entry, dict):
            continue
        name, folder = entry.get("name"), entry.get("folder")
        if not (isinstance(name, str) and name and "\0" not in name and Path(name).name == name
                and not name.startswith(".") and isinstance(folder, str) and folder.strip() and "\0" not in folder):
            continue
        try:
            if Path(folder).expanduser().resolve() == top:
                matched.append(entry)
        except (OSError, RuntimeError):
            continue
    return matched


def minutes_ago(ts, now):
    """Whole minutes elapsed since ISO timestamp ts until now (a datetime or epoch seconds), or None when ts cannot be parsed."""
    now = datetime.fromtimestamp(now, timezone.utc) if isinstance(now, (int, float)) else now
    if not isinstance(ts, str) or not ts.strip():
        return None
    text = ts.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    text = re.sub(r"\.[0-9]+", lambda m: (m.group(0) + "000000")[:7], text, count=1)
    try:
        at = datetime.fromisoformat(text)
        at = at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at
        return max(0, round((now - at).total_seconds() / 60))
    except (ValueError, OverflowError):
        return None


def counts(intent):
    """Whether an intent's merged and planned are whole numbers, planned above 0: as tools/glance.py's bar() counts one."""
    whole = lambda value: isinstance(value, int) and not isinstance(value, bool) and value >= 0
    return whole(intent.get("merged")) and whole(intent.get("planned")) and intent["planned"] > 0


def format_book(entry, board_dir, now):
    """Render one CEO's book directly from its pulled board status file."""
    name = entry["name"]
    try:
        status = read_json(board_dir / f"{name}.json")
    except FileNotFoundError:
        return f"# The book of {name}: no status file has been pulled to {board_dir} yet.\n"
    except (OSError, ValueError, RecursionError):
        return ""
    if not isinstance(status, dict):
        return ""
    host, written = status.get("host") or entry.get("host") or "unknown", status.get("time") or "unknown"
    mins = minutes_ago(status.get("time"), now)
    age_note = f", {mins} minutes ago" if mins is not None else ""
    lines = [f"# The book of {name}, as the owner's app prints it (written by {host} at {written}{age_note})"]
    book = status.get("book")
    if not isinstance(book, dict):
        return "\n".join([*lines, "Its status file holds no book: its kernel copy is older than the book."]) + "\n"
    lines.append(ANSWER)
    says, age = book.get("says"), book.get("age")
    if isinstance(says, dict) and isinstance(says.get("text"), str) and says["text"]:
        since = (f", {age['commits_since']} commits and {age['merged_since']} merges since"
                 if isinstance(age, dict) and age.get("commits_since") is not None
                 and age.get("merged_since") is not None else "")
        said_at = f"said at {says['at']}" if says.get("at") else "said"
        lines.append(f'The sentence: "{says["text"]}" ({said_at}{since}).')
    else:
        lines.append("The sentence: none yet.")
    intents = [i for i in book.get("intents") if isinstance(i, dict)] if isinstance(book.get("intents"), list) else []
    counted = [(i["merged"], i["planned"]) for i in intents if counts(i)]
    lines.append(f"Merged: {sum(m for m, _ in counted)} of {sum(p for _, p in counted)} orders." if counted else "Merged: not counted yet.")
    needs = book.get("needs")
    if isinstance(needs, list) and needs:
        lines.append("Open needs:")
        lines.extend(f"- {n.get('kind')} #{n.get('id')}: {n.get('what')}" for n in needs if isinstance(n, dict))
    for intent in intents:
        merged = f"{intent['merged']} of {intent['planned']} orders merged" if counts(intent) else "not counted yet"
        lines.append(f"- {intent.get('title')} ({intent.get('intent')}): {intent.get('state')}, {merged}")
        for step in intent.get("steps") if isinstance(intent.get("steps"), list) else ():
            if not isinstance(step, dict):
                continue
            state = step.get("state")
            if state == "stuck":
                reason = step.get("why")
                state = STUCK_WHY.get(reason, STUCK_WHY["unnamed"]) if isinstance(reason, str) else STUCK_WHY["unnamed"]
            parts = [f"  - {step.get('key')} {step.get('text')}: {state}"]
            for order in step.get("orders") if isinstance(step.get("orders"), list) else ():
                if isinstance(order, dict):
                    why = f" ({order['why']})" if order.get("why") else ""
                    parts.append(f"{order.get('number')} {order.get('state')} {order.get('ends')}{why}")
            lines.append("; ".join(parts))
    for fact in book.get("unbooked") if isinstance(book.get("unbooked"), list) else ():
        if isinstance(fact, dict) and fact.get("kind") == "merge": lines.append(f"Not in the book: the merge {str(fact.get('commit') or '')[:8]} ({fact.get('subject')})")
        elif isinstance(fact, dict) and fact.get("kind") == "built without merge": lines.append(f"Not in the book: {fact.get('key')} of {fact.get('intent')} reads built with no merge behind it")
    fixes = book.get("fixes")
    if isinstance(fixes, dict):
        merged, building, stuck = (fixes.get(key) for key in ("built", "building", "stuck"))  # bug fixes, not the old count
        lines.append(f"Bug fixes: {merged} merged this week, {building} building, {stuck} stuck.")
    return "\n".join(lines) + "\n"


def hand_off():
    """Print the book for every fleet CEO matching stdin's cwd (or this folder); always exits 0."""
    try:
        home = ceo_home()
        entries = matching_ceos(home, git_top(read_cwd()))
        if not entries:
            return 0
        now, board_dir = datetime.now(timezone.utc), home / "board"
        for entry in entries:
            out = format_book(entry, board_dir, now)
            if out:
                sys.stdout.write(out)
        sys.stdout.flush()
    except BaseException:
        return 0
    return 0


def hook_command():
    """The absolute command that runs this file under this Python."""
    return f"{shlex.quote(os.path.abspath(sys.executable))} {shlex.quote(str(Path(__file__).resolve()))}"


def reject_constant(token):
    """Reject non-standard JSON constants (NaN, Infinity) when reading settings."""
    raise ValueError(f"not valid JSON: {token}")


def read_settings(target):
    """Read and validate one settings file, returning (data, mode) or ({}, 0o600) if absent."""
    try:
        fd = os.open(target, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}, 0o600
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("not a regular file")
        with open(fd, "rb", closefd=False) as file:
            data = json.loads(file.read().decode("utf-8"), parse_constant=reject_constant)
        mode = stat.S_IMODE(st.st_mode)
    finally:
        os.close(fd)
    if not isinstance(data, dict):
        raise ValueError("top-level value must be a JSON object")
    if "hooks" in data:
        if not isinstance(data["hooks"], dict):
            raise ValueError("hooks must be a JSON object")
        if "SessionStart" in data["hooks"] and not isinstance(data["hooks"]["SessionStart"], list):
            raise ValueError("hooks.SessionStart must be a JSON list")
    return data, mode


def already_installed(data, command):
    """Whether data's hooks.SessionStart already contains a hook running command."""
    entries = (data.get("hooks") or {}).get("SessionStart") or ()
    return any(
        isinstance(entry, dict) and isinstance(entry.get("hooks"), list)
        and any(isinstance(h, dict) and h.get("type") == "command" and h.get("command") == command
                for h in entry["hooks"])
        for entry in entries
    )


def write_settings(target, data, mode):
    """Write data to target atomically, preserving mode and leaving any symlink to target intact."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(data, out, indent=2)
            out.write("\n")
        os.chmod(tmp, mode)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def install(paths):
    """Validate every settings file, then merge the SessionStart hand-off hook into each."""
    command = hook_command()
    plan = []
    for raw in paths:
        if not raw or "\0" in raw or raw.endswith(os.sep):
            print(f"{raw!r}: invalid settings path", file=sys.stderr)
            return 1
        try:
            target = Path(raw).expanduser().resolve()
            data, mode = read_settings(target)
        except (OSError, RuntimeError, ValueError, RecursionError) as err:
            print(f"{raw}: {err}", file=sys.stderr)
            return 1
        plan.append((raw, target, data, mode))
    written = set()
    for raw, target, data, mode in plan:
        if target in written or already_installed(data, command):
            print(f"{raw}: hands the book already")
            continue
        hooks = data.setdefault("hooks", {})
        hooks.setdefault("SessionStart", []).append(
            {"matcher": HOOK_MATCHER, "hooks": [{"type": "command", "command": command}]}
        )
        try:
            write_settings(target, data, mode)
        except OSError as err:
            print(f"{raw}: {err}", file=sys.stderr)
            return 1
        written.add(target)
        print(f"{raw}: installed")
    return 0


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args:
        return hand_off()
    if args[0] == "install" and len(args) > 1:
        return install(args[1:])
    print("usage: tools/hand.py [install <settings.json>...]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
