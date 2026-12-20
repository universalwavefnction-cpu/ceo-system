"""The two readings an idle wake hands its CEO beside the quoted records (standard library and tools/hand.py only;
imports no kernel module): this project's book, printed by tools/hand.py exactly as that hook prints it to a CEO
chat, and the roll call of tools/rollcall.py. Both run as their own processes under one clock of LIMIT seconds. A
reading that cannot be taken is one line naming that reading and why, and the wake still goes out; the hand-off
hands no book when no line it prints is a book's hand.ANSWER, and then its words on why become that one line.
Nothing here writes a file: the names of other projects travel only in the wake's input.
"""
import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tools import hand

HERE = Path(__file__).resolve().parent
LIMIT = 20  # seconds, for both readings at once
BOOK = "this project's book, as tools/hand.py hands it to a CEO chat"
ROLL = "the roll call, as tools/rollcall.py reads it"


def fleet_list():
    """$CEO_HOME/fleet.json, as tools/hand.py and tools/rollcall.py find it."""
    return Path(os.path.abspath(Path(os.environ.get("CEO_HOME") or "~/.ceo").expanduser())) / "fleet.json"


def one_line(text):
    """text on one line, every run of whitespace (line breaks of any kind among them) one space."""
    return " ".join(str(text).split())


def last_line(raw):
    """The last line a reader wrote to its stderr, if any."""
    lines = raw.decode("utf-8", errors="replace").strip().splitlines()
    return one_line(lines[-1]) if lines else ""


def stop(proc):
    """Kill proc's whole process group, then reap proc."""
    with contextlib.suppress(OSError):
        os.killpg(proc.pid, signal.SIGKILL)  # unreaped, its leader's number still names its group
    with contextlib.suppress(OSError):
        proc.kill()
    proc.wait()


def run(jobs, limit):
    """{name: (exit code or None when it outran the clock, stdout, stderr; or why it could not start)} of every
    (name, argv, stdin bytes) job, all started at once in their own process groups and stopped at the clock."""
    started, done = {}, {}
    try:
        for name, argv, given in jobs:
            # Unnamed files, never pipes: a reader's leftover child cannot hold the wake open, and no reading is
            # left anywhere on disk under a name.
            files = [tempfile.TemporaryFile() for _ in range(3)]
            files[0].write(given)
            files[0].seek(0)
            try:
                started[name] = (subprocess.Popen(argv, stdin=files[0], stdout=files[1], stderr=files[2],
                                                  start_new_session=True), files)
            except OSError as why:
                done[name] = (None, b"", f"tools/{Path(argv[-1]).name} could not start: {why.strerror or why}")
                for file in files:
                    file.close()
        deadline = time.monotonic() + limit
        for name, (proc, files) in started.items():
            try:
                code = proc.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                stop(proc)
                code = None
            for file in files[1:]:
                file.seek(0)
            done[name] = (code, files[1].read(), files[2].read())
    finally:
        for proc, files in started.values():
            if proc.poll() is None:  # only when something above raised: no reader outlives the wake
                stop(proc)
            for file in files:
                file.close()
    return done


def readings(repo, limit=LIMIT):
    """{name: text} of both readings for the project checked out at repo; each text is the reading, or one line."""
    tool = lambda name: [sys.executable, str(HERE / name)]
    try:
        done = run([(BOOK, tool("hand.py"), json.dumps({"cwd": str(repo)}).encode()),
                    (ROLL, tool("rollcall.py"), b"")], limit)
    except Exception as error:  # the wake goes out without its readings rather than not at all
        failed = f"the readings could not be taken: {type(error).__name__}: {error}"
        done = dict.fromkeys((BOOK, ROLL), (None, b"", failed))
    said = {}
    for name, script, fine, what in ((BOOK, "hand.py", (0,), "This project's book"),
                                     (ROLL, "rollcall.py", (0, 1), "The roll call")):
        code, out, err = done[name]
        text = out.decode("utf-8", errors="replace").rstrip()
        if code in fine and text.strip() and (name == ROLL or hand.ANSWER in text.splitlines()):
            said[name] = text
            continue
        if isinstance(err, str):
            why = err
        elif code is None:
            why = f"tools/{script} took longer than {limit} seconds"
        elif code == 2 and name == ROLL and last_line(err):
            why = last_line(err)  # the roll call's own one line on why it read nothing
        elif code not in fine:
            why = f"tools/{script} exited {code}: {last_line(err) or 'nothing on its stderr'}"
        elif text.strip():  # the hand-off said why it has no book (no status file, or one that holds no book)
            why = "tools/hand.py handed no book: " + "; ".join(
                one_line(line).lstrip("#").strip().rstrip(".") for line in text.splitlines() if line.strip())
        else:  # the hand-off prints nothing at all when it finds no book to hand
            try:
                os.stat(fleet_list())
                why = (f"tools/hand.py printed nothing for {repo}: either {fleet_list()} names no project in that "
                       "folder, or that list or the project's status file cannot be read")
            except FileNotFoundError:
                why = f"there is no list of projects at {fleet_list()}"
            except (OSError, ValueError) as error:
                why = f"{fleet_list()} cannot be read: {getattr(error, 'strerror', None) or error}"
        said[name] = one_line(f"{what} is not read: {why.rstrip('.')}.")
    return said
