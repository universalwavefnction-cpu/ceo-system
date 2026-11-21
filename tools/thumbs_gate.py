#!/usr/bin/env python3
"""The thumbs gate: a prompt the owner types into a CEO's own tab, while that CEO runs a signed intent, waits for his
thumb on the desk (standard library only; of the kernel it reads only tools/fleet.py's config() and fault()).

Claude runs it as a UserPromptSubmit hook (tools/thumbs-gate.sh puts it there): the hook's JSON on stdin, Claude's
environment around it. It holds the prompt, `{"decision": "block", "reason": ...}` on stdout, only when all hold:
$CEO_HOME/thumbs-gate.off, the kill switch, is absent; CLAUDE_CODE_SESSION_ATTENDED is exactly 1, which Claude sets
itself to 1 in an interactive session and 0 under -p, so the kernel's headless calls pass; the prompt starts neither
with `break:` nor with a machine's notice; the project folder is the folder of a local CEO of fleet.json; that CEO's
board file is fresh and its map has an open intent that draws a stage. Then the CEO's newest thumb within OPEN_FOR
decides: down lets it through, up holds it, none holds it and sends him to the desk. Every other case, and any fault,
lets the prompt through silently with exit 0: a broken gate must never stand between him and his CEO.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

OPEN_FOR = 60 * 60  # seconds a thumbs down opens that CEO's tab; an older thumb, up or down, counts as none
QUIET = 15 * 60  # seconds a board file stays fresh, as app/ui/model.js's QUIET
PASSING = ("<", "Account switch:", "Another Claude session sent a message:")  # notices a machine types into a tab
LOOK, ONGOING = "Held. Work is ongoing. Go look at the desk.", "Held. Work is ongoing."


def stamp(text):
    """The UTC moment an ISO time names; a time without an offset is read as UTC. Raises on anything else."""
    at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def fleet():
    """tools/fleet.py, the kernel's reader of fleet.json and of status files."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fleet
    return fleet


def ceo_of(folder, home):
    """The name of the local CEO whose project folder is folder, else None."""
    ceos, _, _ = fleet().config(home / "fleet.json")
    for one in ceos:
        if "ssh" not in one and Path(one["folder"]).expanduser().resolve() == folder:
            return one["name"]
    return None


def running(home, name, now):
    """Whether name's board file is a status file of name, fresh, and shows an open intent that draws a stage, as the
    desk's card does."""
    data = (home / "board" / f"{name}.json").read_bytes()
    if fleet().fault(data, name) is not None:
        return False
    found = json.loads(data.decode("utf-8"))
    if abs((now - stamp(found["time"])).total_seconds()) > QUIET:
        return False
    return any(isinstance(one, dict) and one.get("open") is True and isinstance(one.get("stages"), list)
               and one["stages"] for one in found.get("maps") or [])


def thumb(home, name, now):
    """name's newest thumb within OPEN_FOR, "up" or "down", else None. Lines are added in time order, so the first
    line read from the end that is too old ends the search; a line that cannot be read is skipped alone."""
    try:
        lines = (home / "thumbs.jsonl").read_bytes().splitlines()
    except FileNotFoundError:
        return None
    for line in reversed(lines):
        try:
            one = json.loads(line.decode("utf-8"))
            age = (now - stamp(one["time"])).total_seconds()
        except Exception:
            continue
        if age > OPEN_FOR:
            return None
        if one.get("ceo") == name and one.get("thumb") in ("up", "down"):
            return one["thumb"]
    return None


def reason(given, env, now):
    """Why the prompt is held, else None for a prompt that goes through."""
    home = Path(os.path.abspath(Path(env.get("CEO_HOME") or "~/.ceo").expanduser()))
    if (home / "thumbs-gate.off").exists() or env.get("CLAUDE_CODE_SESSION_ATTENDED") != "1":
        return None
    prompt = given["prompt"].lstrip()
    if prompt.lower().startswith("break:") or prompt.startswith(PASSING):
        return None
    name = ceo_of(Path(env.get("CLAUDE_PROJECT_DIR") or given["cwd"]).resolve(), home)
    if name is None or not running(home, name, now):
        return None
    pressed = thumb(home, name, now)
    return None if pressed == "down" else ONGOING if pressed == "up" else LOOK


def main():
    try:
        held = reason(json.loads(sys.stdin.read()), os.environ, datetime.now(timezone.utc))
    except BaseException:  # any fault lets the prompt through, silently
        return 0
    if held:
        sys.stdout.write(json.dumps({"decision": "block", "reason": held}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
