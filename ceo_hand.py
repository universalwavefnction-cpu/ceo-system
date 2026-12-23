"""The hand that types the owner's line into a CEO's living chat, in its herdr window on this machine: whole, once and in order,
and only while nothing half-written stands there. The standard library alone, Python 3.9 on: the owner's Mac runs it for its own
projects (ceo_tell.tell) and for those on a server (tools/reach.py) alike. A line waits as a file of <folder>/.ceo/hand, <folder> being
where the chat works; its record stays where the project lives. One process a folder, `ceo_hand.py type <folder>`, looks every EVERY
seconds until no line waits. The next line, the app's `thread`, a tick (ceo_tell.retry) and a pull (`ceo_hand.py start <folder>...`) start
it again once it died. It writes `typing` before it types: from then on the conversation alone says whether the line arrived, never
herdr's failure. Of a window it only reads what stands there, and keeps none of it."""
import contextlib, json, os, re, subprocess, sys, time, unicodedata  # noqa: E401
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent / "tools"))
import ceo_pen, fleet, talk  # noqa: E401, E402
HAND, EVERY, CALM, BOUND = Path(".ceo") / "hand", 2, 10, 10  # seconds: between two looks; a try gets to show itself; herdr gets
BREW, WORD = talk.BREW, talk.WORD  # a session or a pane: one word that no flag reads
SILENT, DOUBT = "the CEO's window does not answer", "an earlier try may have arrived, and the CEO's conversation will tell"
# An input line that nobody has written in, as measured: its sign, then nothing, or words in grey that nobody typed; the rows
# right above and below it. OpenAI's shows such words whenever it is empty. A paste's mark is his in any colour.
CODE, GREY = r"\x1b\[[0-9;]*m", r"\x1b\[0?m\x1b\[(?:2|38;2;95;95;95)m[^\x1b]*"
BLANK, MARK = rf"(?:{CODE}|[ \u00a0])*", re.compile(r"\[[^\]]*#\d")
LINES = {"claude": ("❯", rf"(?:{CODE})*❯{BLANK}(?:{GREY}{BLANK})?", "─.*", "─+"), "codex": ("›", rf"(?:{CODE})*›{BLANK}{GREY}{BLANK}", "", "")}
def plain(text):
    """text on one line: every control character, line or paragraph separator made a space."""
    return "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in text)
def chat_text(line, number, path, about=""):
    """The one line a living chat is handed: the owner's, its id, where its reply goes, the project when not the chat's own; never a flag."""
    return (f"The owner tells you (tell {number}): {plain(line).strip()} | Decide and act as the CEO, then write "
            f"`reply` (one short paragraph), `acts` (one sentence per act, added as done) and `who` (`ceo`){about and f' for {plain(about)}, the project it is about,'} into {path}")
def unfinished(agent, screen):
    """Why nothing may be typed into a window that shows screen, "" when its input line is free for certain."""
    if screen is None: return SILENT
    sign, free, above, below = LINES[agent]
    rows = [row.rstrip("\r") for row in screen.split("\n")]
    bare = [re.sub(CODE, "", row).rstrip() for row in rows]
    at = max((n for n, row in enumerate(bare) if row.lstrip().startswith(sign)), default=0)
    return "" if (0 < at < len(rows) - 1 and re.fullmatch(free, rows[at]) and not MARK.search(bare[at]) and re.fullmatch(above, bare[at - 1])
                  and re.fullmatch(below, bare[at + 1])) else "the line to write in is not free in the CEO's window"
def program():
    return talk.herdr_bin(BREW)
def herdr(*args):
    """What herdr prints, run outside the caller's own herdr session; None when it failed or did not end in BOUND seconds."""
    return talk.herdr(*args, bound=BOUND, exe=program())
def read(window):
    return herdr("--session", window["session"], "pane", "read", window["pane"], "--source", "visible", "--format", "ansi")
def windows(folder):
    """(every window whose agent works in folder {session, pane, agent, id, status}, whether each running session answered)."""
    return talk.windows(folder, herdr, LINES)
def chat(folder):
    """(the window of the CEO's chat in folder, "") or (None, why nothing can be typed there now); (None, "") once no chat lives here.
    It is Claude's window with the session the app shows, else the only one, unless the last chat put its pen down and none runs."""
    if not program(): return None, ""
    (found, whole), live = windows(folder), talk.live_session(talk.roads(folder)).get("sessionId")
    mine = [one for one in found if one["agent"] == "claude"]
    if shown := [one for one in mine if live and one["id"] == live]: return shown[0], ""
    if not mine and not whole and (live or ceo_pen.fresh(Path(folder))): return None, SILENT
    mine = [] if not live and ceo_pen.put_down(Path(folder)) else mine or found
    return (mine[0], "") if len(mine) == 1 else (None, "two chats of this project are open, and nothing tells them apart" if mine else "")
def lines(folder):
    """The lines that wait here, oldest first: [(file, line)]; one that the hand takes away meanwhile is none."""
    found = []
    for path in sorted((Path(folder) / HAND).glob("*.json")):
        with contextlib.suppress(OSError, ValueError):
            found.append((path, json.loads(path.read_bytes())))
    return found
def keep(path, line, **more):
    line.update(more)
    fleet.write_whole(path, json.dumps(line).encode())
def give(folder, number, text, back, ssh=None, home=None):
    """Leave line number, typed as text, for the chat that works in folder, and start the hand. ssh: the server that holds its record,
    None for this machine; home: the folder of its project, None for the chat's own; back: the command that gives it to a fresh run there."""
    (Path(folder) / HAND).mkdir(parents=True, exist_ok=True)
    keep(Path(folder) / HAND / f"{time.time_ns()}.json", dict(id=number, ssh=ssh, home=home, text=text, back=back, since=time.time()), state="to type")
    start(folder)
def claim(folder):
    """The lock of folder's one hand, or None while another holds it."""
    fd = os.open(Path(folder) / HAND / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    return fd if ceo_pen.locked(fd) else os.close(fd)
def start(folder):
    """Start the hand of folder, a process of its own, when a line waits there and none is at it."""
    if lines(folder) and (fd := claim(folder)) is not None:  # a hand that meets this lock ends: the one started next goes on
        os.close(fd)
        with open(Path(folder) / HAND / "log", "ab") as log:
            subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "type", str(folder)], stdin=subprocess.DEVNULL,
                             stdout=log, stderr=log, start_new_session=True)
def enter(folder, window, path, line):
    """Type line into window, the look at it the last thing before; why it was not typed, or may not have been."""
    if window["status"] == "blocked": return "the CEO's window asks you something"
    if line["state"] == "typing" and (window["status"] not in ("idle", "done") or time.time() - line["typed"] < CALM
                                      or talk.live_session(talk.roads(folder)).get("status") == "busy"): return DOUBT  # it may stand in the queue of a CEO at work
    before = {key: line.get(key) for key in ("state", "typed")}
    if why := unfinished(window["agent"], read(window)): return why
    keep(path, line, state="typing", typed=time.time(), why=DOUBT)
    if why := unfinished(window["agent"], read(window)):
        keep(path, line, **before)
    elif herdr("--session", window["session"], "pane", "run", window["pane"], line["text"]) is None:
        keep(path, line, typed=time.time())
        why = DOUBT
    return why
def look(folder):
    """One look for the oldest line of folder; whether it is done with here."""
    (path, line), (window, why) = lines(folder)[0], chat(folder)  # the window before the conversation, which a CEO writes before it rests
    if line["state"] != "typing" or not (talk.heard(folder, line["id"], line["text"], line["since"]) or window and window["agent"] != "claude"
                                         and f"(tell {line['id']}): " in (read(window) or "")):  # OpenAI's conversation is not read: its window is
        if window:
            why = enter(folder, window, path, line)
        elif not why and fleet.attempt(line["back"], not line["ssh"] and line.get("home") or str(folder), fleet.TIMEOUT)[1]:  # the chat ended: a fresh run takes it where the project lives
            why = "the chat ended, and no fresh run could take it yet"
        if why:
            if line.get("why") != why: keep(path, line, why=why)
            return False
    path.unlink()  # in the conversation, handed over or given to a fresh run
    return True
def main(folder):
    while lines(folder) and (fd := claim(folder)) is not None:  # once more after the lock is given back: a line may have come meanwhile
        with os.fdopen(fd):
            while lines(folder):
                look(folder) or time.sleep(EVERY)
if __name__ == "__main__":
    for one in sys.argv[2:]:
        start(one) if sys.argv[1] == "start" else main(one)
