"""The real conversation of a project's CEO, read from Claude's own session files on this Mac, for `tools/reach.py talk`
(standard library only, Python 3.9 on). Files are opened for reading; nothing is written, sent or kept between two runs:
the cursor `end` carries where the newest file was read to and the state there, so a follow-up reads only what was added.
What a row means is decided in Chat.take; which files are the CEO's chats, in `chats`."""
import base64, contextlib, json, os, re, shutil, subprocess, time  # noqa: E401
from collections import deque
from datetime import datetime
from pathlib import Path

EXCHANGES = 60  # the owner's lines on one page
NAMED = Path(__file__).with_name("owner-name.txt")  # the owner's name as programs call him; private, so public.txt never lists it
TAIL = 3  # seconds: the terminal cuts a long typed text in two, and the second half comes as a row of its own
MOST = 300  # agents, tasks and calls a cursor carries of each, the newest: it travels as one argument
# A row can say "human" though a program typed it into the tab: launchers, account moves and other sessions do so. They
# give themselves away in their opening: by words only programs use, or by speaking of the owner as someone else.
OPENING = re.compile(r"""\s*(?:break:\s*)?(?:<(?:teammate-message|task-notification|command-|local-command)|\[Request\ interrupted|This\ session\ is\ being\ continued
    |Another\ Claude\ session\ sent|(?:Account\ switch|Reopened|Relaunch(?:ed)?)\b[^.]{0,40}(?::|on\ (?:account|the\ owner))|/\S+/claude(?:-\w)?\ --
    |You\ are\ (?:the|this\ project's|now\ the)\b[^.]{0,40}\bCEO\b|(?:Last\ n|N)ight\ (?:push|watch)\b|Scheduled\ check-in,|New\ standing\ rule\ from
    |Continue\ the\ \S+\ build\ through|Learning\ CEO\b|⏺\ API\ Error.{0,120}Reopened:|(?:Second\ )?(?:Addendum|Reply)\ from\ the\b|from\ (?:the\ (?:CEO\ tab|meta\ chat|owner,)|\S+-advisor,))""", re.X)
THIRD = (r"\b[Tt]he owner\b|\b(?:from|by|through) the (?:kernel )?(?:CEO )?tab\b|\bby the kernel tab\b|\b[Rr]elay(?:ed by|ing) "
         r"|\bherdr resumed you\b|\b[Yy]ou were (?:resumed|restarted|relaunched|moved)\b")
# Another session's note names its sender. Typed while the owner was writing, it stands spliced behind his own words.
SENDER = re.compile(r"(?:^|\s)(?:(?:Brief|Notice|Note|Correction|Message|A note) from|From) (?:the )?(?:[\w-]+(?:'s)? ){0,2}CEO(?:'s session)?\b")
# ceo_hand.chat_text's line: its number, its words, and its end, which a row the terminal cut holds in part or not at all.
APP = re.compile(r"The owner tells you \(tell (\d+)\): (.*?)(?:(?P<end> \| Decide and act as the CEO, then write )|(?: \|(?: D[\w, ]{0,40})?)?$)", re.S)
PASTE = re.compile(r"<pasted_content\b[^>]*>(.*?)</pasted_content\b[^>]*>", re.S)
PICTURE = re.compile(r"\[Image #\d+\]")
HIDDEN = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
# The logins, one rule a form: (what stands before it and stays)(the login), or the whole. By its name (`token: x`) or its own form; `SECRET_KEY=x`, `token: Bearer x`; `--token x`;
# a header; a Bearer's; behind a user's name, `-u a:x` and `://a:x@`. All but the first only look at the login, so a name taken for one is still read as a name.
VALUE = r"""[^\s"',;]{6,}"""
SECRETS = (re.compile(r"""((?:password|passwd|пароль|api[ _-]?key|secret|token)\b["']?\s*[:=]\s*["']?)([^\s"',;]{6,})|\b(?:sk|gh[pousr]|github_pat|xox[abp]|AIza|AKIA|glpat|ntn|figd)[-_A-Za-z0-9]{16,}|\b\d{8,10}:[A-Za-z0-9_-]{30,}|\beyJ[\w-]{20,}\.[\w.-]{20,}""", re.I),
           *(re.compile(f"({before})(?=({login}))", re.I) for before, login in (
               (r"""(?:password|passwd|пароль|api[ _-]?key|secret|token)(?:_\w{0,20}key)?\b["']?\s*[:=]\s*["']?(?:(?:bearer|basic)\s+)?""", VALUE),
               (r"""--[\w-]{0,30}(?:password|passwd|api[_-]?key|secret|token)\s+["']?""", VALUE), (r"""\bauthorization["']?\s*[:=]\s*["']?(?:basic|bearer|token)\s+""", VALUE),
               (r"\bbearer\s+", r"(?=\S*\d|\S{8})" + VALUE), (r"""(?<!\S)(?:-u|--user)[\s=]*["']?[^\s:"']+:""", r"""[^\s"']+"""), (r"://[^/\s:@]*:", r"[^/\s]+(?=@)"))))
STOPPED = re.compile(r"\[Request interrupted|<tool_use_error>Cancelled|The user doesn't want to ")  # how the result of a call that was cut off, or never let run, opens
ROWS = (b'"type":"user"', b'"type":"assistant"', b'"queued_command"')
# Rows only the CEO's own work writes: these alone are movement. A line typed or queued for it, by the owner or a program, is none.
MOVES = (b'"type":"assistant"', b'"type":"tool_result"', b'"type":"progress"', b'"type":"attachment"', b'"type":"call-started"',
         b'"subtype":"compact_boundary"', b'"subtype":"api_error"')
STILL = (b'"queued_command"', b'"isSidechain":true', b'"isSidechain": true')
STUCK, ASKING = 20 * 60, ("AskUserQuestion", "ExitPlanMode")  # quiet seconds before stuck (above ~13 min max call); tools that ask the owner
BREW, WORD = "/opt/homebrew/bin/herdr", re.compile(r"(?!-)[!-~]+")  # a session or a pane: one word that no flag reads
CARRIED = dict(at=int, open=bool, since=(int, float), failed=bool, turns=int, typed=(int, float), last=(int, float),
               moved=(int, float), note=str, calls=dict, agents=dict, tasks=dict)  # what a cursor holds of a Chat
class Wrong(Exception):
    """A cursor this reader never gave."""
def masked(text):
    """text without its logins. Each rule reads the whole text as it came, so nothing one of them hides keeps another from its own."""
    out, at = [], 0
    for start, end in sorted(m.span(2 if m[1] else 0) for rule in SECRETS for m in rule.finditer(text)):
        if start > at or not out: out += text[at:start], "••••••"
        at = max(at, end)
    return "".join(out) + text[at:]
def brief(text, limit=90):
    clean = " ".join(masked(text).split())
    return clean if len(clean) <= limit else clean[:limit - 1].rstrip() + "…"
def herdr_bin(brew=BREW):
    return shutil.which("herdr") or (brew if os.access(brew, os.X_OK) else "")
def herdr(*args, bound=2, exe=None):
    """What herdr prints, outside the caller's own session; None when missing, failed, or past bound seconds."""
    prog, env = herdr_bin() if exe is None else exe, {k: v for k, v in os.environ.items() if not k.startswith("HERDR_")}
    with contextlib.suppress(OSError, ValueError, subprocess.SubprocessError):
        done = prog and subprocess.run([prog, *args], env=env, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace", timeout=bound)
        return done.stdout if done and done.returncode == 0 else None
def windows(folder, ask=herdr, agents=("claude",)):
    """(every window whose agent works in folder {session, pane, agent, id, status}, whether each running session answered); id: the
    agent's own session, None where herdr does not know it."""
    said, home, found = ask("session", "list"), Path(os.path.expanduser(folder)).resolve(), []
    whole = said is not None
    for row in (said or "").splitlines()[1:]:
        session, status = (row.split() + ["", ""])[:2]
        if status == "stopped" or not WORD.fullmatch(session): continue
        try:
            for one in json.loads(ask("--session", session, "agent", "list") or "")["result"]["agents"]:
                if one.get("agent") in agents and one.get("cwd") and Path(one["cwd"]).resolve() == home and isinstance(one.get("pane_id"), str) and WORD.fullmatch(one["pane_id"]):
                    found.append({"session": session, "pane": one["pane_id"], "agent": one["agent"], "status": one.get("agent_status"),
                                  "id": one["agent_session"].get("value") if isinstance(one.get("agent_session"), dict) else None})
        except (ValueError, TypeError, KeyError, AttributeError, OSError, RuntimeError):
            whole = False
    return found, whole
def seconds(stamp):
    """Epoch seconds of a row's time; Python 3.9 reads no `Z` and only 3 or 6 digits of a fraction."""
    return datetime.fromisoformat(re.sub(r"\.(\d+)", lambda m: "." + m.group(1)[:6].ljust(6, "0"), stamp.replace("Z", "+00:00"))).timestamp()
def words_of(content):
    """(text, pictures) of a prompt: a string, or blocks of text and pictures."""
    if isinstance(content, str):
        return content, 0
    blocks = [b for b in content or [] if isinstance(b, dict)]
    return "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text"), sum(b.get("type") == "image" for b in blocks)
def his(content, third):
    """What the owner said, as parts [{say}|{paste}|{pictures}], or None when a program typed it."""
    text, pictures = words_of(content)
    text = HIDDEN.sub("", text)
    inner = PASTE.sub(lambda m: m.group(1), text)
    head = inner.lstrip()[:170]
    if OPENING.match(inner) or (head[:1].isalpha() and third.search(head)):
        return None
    if sender := SENDER.search(inner):
        if not (text := inner[:sender.start()].strip()):
            return None
    pictures, parts = max(pictures, len(PICTURE.findall(PASTE.sub("", text)))), []
    for n, piece in enumerate(PASTE.split(text)):  # said, pasted, said, ...
        if piece := (piece if n % 2 else PICTURE.sub("", piece)).strip():
            parts.append({"paste" if n % 2 else "say": masked(piece)})
    return parts + ([{"pictures": pictures}] if pictures else [])
def told(content):
    """The match of a prompt that is a line sent from the app, else None."""
    return APP.match(PASTE.sub(lambda m: m.group(1), HIDDEN.sub("", words_of(content)[0])).strip())
class Chat:
    """One session file, read from its start or from a cursor on. `items` is the talk read, oldest first; the rest is its state."""
    def __init__(self, path, third, born=0):
        self.path, self.id, self.third, self.items, self.entry = path, path.stem, third, [], None
        self.born = born  # when the process running now began: what an earlier one left open or waiting died with it
        self.at, self.last = 0, None  # read up to this byte, always a row's end; when its last item was said
        self.open, self.since, self.failed = False, None, False  # a turn under way, and since when it is, or is not
        self.moved, self.note, self.calls = 0, "", {}  # newest of MOVES; turn's working note; pending tool_use id -> [tool, what, called at, True when sent to the background]
        # turns: each from the message that wakes the CEO to its answer; typed: when a program last typed here; agents: name ->
        # [given work at, last heard at]; tasks: id -> [started at, what it is]
        self.turns, self.typed, self.agents, self.tasks = 0, 0, {}, {}
        self.half = None  # the app's line whose row the terminal cut: its item, the row's text
    def cursor(self):
        """Where this chat was read to, and its state, for a later resume; what an earlier process left waiting is dropped."""
        self.tasks = {key: one for key, one in self.tasks.items() if one[0] > self.born}
        kept = {key: dict(list(getattr(self, key).items())[-MOST:]) if of is dict else getattr(self, key) for key, of in CARRIED.items()}
        return base64.urlsafe_b64encode(json.dumps({"chat": self.id, **kept}, separators=(",", ":")).encode()).decode()
    def resume(self, kept):
        """Whether a row still ends where the cursor stands, as in no file cut short or written anew; then a read goes on there."""
        vars(self).update({key: kept[key] for key in CARRIED})
        with open(self.path, "rb") as file:
            file.seek(self.at - 1)
            return file.read(1) == b"\n"
    def read(self, peek=False, kinds=ROWS):
        """Read on to the file's last whole row; with peek, only until it is known whether this is a CEO's chat."""
        seen = deque(maxlen=40)  # the newest rows that may be movement
        with open(self.path, "rb") as file:
            file.seek(self.at)
            for line in file:
                if not line.endswith(b"\n"):  # half a row: left until the rest of it is written
                    break
                self.at += len(line)
                if kinds is ROWS and any(kind in line for kind in MOVES) and not any(kind in line for kind in STILL):
                    seen.append(line)
                if any(kind in line for kind in kinds):
                    try:
                        self.take(json.loads(line))
                    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                        continue
                if peek and self.entry and (self.items or self.entry != "cli"):
                    break
        for line in reversed(seen):  # a row with no time of its own, or one that cannot be read, hides none before it
            with contextlib.suppress(ValueError, KeyError, TypeError, AttributeError, RecursionError):
                self.moved = max(self.moved, seconds(json.loads(line)["timestamp"]))
                break
        return self
    def drop(self, at):
        """Nothing is pending any more: a command that never came back was stopped."""
        for use in [use for use, call in self.calls.items() if call[0] == "Bash"]: self.ran(use, self.calls[use][1], "stopped", at)
        self.calls, self.note = {}, ""
    def turn(self, on, at, failed=False):
        if not on: self.drop(at)
        if self.since is None or self.since < self.born <= at or on != self.open or (not on and failed != self.failed):
            self.open, self.since, self.failed = on, at, failed
    def take(self, row):
        self.entry = self.entry or row.get("entrypoint")
        if row.get("isSidechain") or not row.get("timestamp"):
            return
        kind, at, self.row = row["type"], seconds(row["timestamp"]), row["uuid"]
        if (self.since or 0) < self.born <= at: self.drop(at)  # the first turn of the process running now
        if kind == "assistant":
            self.answer(row, at)
        elif kind == "attachment" and row["attachment"].get("type") == "queued_command":
            self.prompt(row["attachment"].get("prompt"), row["attachment"].get("origin"), at)
        elif kind == "user" and not row.get("isCompactSummary"):
            content = row["message"]["content"]
            text, given = words_of(content)[0], [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]
            if given:
                self.turn(True, at)
                for one in given:
                    self.result(row, one, at, len(given) == 1)
            elif text.lstrip().startswith("[Request interrupted"):
                self.turn(False, at)
            elif row.get("origin") or text.startswith("Another Claude session sent"):
                self.prompt(content, row.get("origin"), at, begins=True)
    def prompt(self, content, origin, at, begins=False):
        """A message into the chat: the owner's when its origin is human and no program typed it; else only a sign of work. A
        human one begins a turn, unless it was queued into one under way: that answers no call and moves nothing."""
        origin, text = origin or {}, words_of(content)[0]
        human, item = origin.get("kind") == "human", None
        if human and begins: self.drop(at); self.since = at  # noqa: E702
        self.turns += not self.open
        if human and not (app := told(text)) and self.half and 0 <= at - self.typed < TAIL:  # the second half of the app's line
            item, text = self.half[0], self.half[1] + text
            app = told(text)
        if human and app:  # his, however close behind another row it came
            if not item:
                self.add(who="he", at=at, parts=[], tell=int(app[1]))
                item = self.items[-1]
            item.update(parts=[{"say": masked(app[2])}], cut=not app["end"])
            self.typed, self.half = (0, None) if app["end"] else (at, (item, text))
        elif human:
            parts = his(content, self.third)
            self.typed = at if parts is None else self.typed
            if parts and not 0 <= at - self.typed < TAIL:
                self.add(who="he", at=at, parts=parts)
        for name in self.agents.keys() & {origin.get("from"), *re.findall(r'teammate_id="([^"]+)"', text)}:
            self.agents[name][1] = at
        for one in re.findall(r"<(?:task-id|tool-use-id)>([^<]+)<", text) if "<status>" in text else []:
            self.tasks.pop(one, None)
        self.turn(True, at)
    def add(self, **item):
        self.items.append({"id": self.row, "turn": f"{self.id[:8]}-{self.turns}", **item})
        self.last = item["at"]
    def ran(self, use, does, end, at):
        """A command of the turn, among the notes: does, the CEO's own words for it, never its shell; end, how the machine saw it end."""
        self.items.append({"id": f"{self.row}:{use}", "turn": f"{self.id[:8]}-{self.turns}", "who": "ceo", "note": True, "at": at, "text": does, "ran": end})
    def answer(self, row, at):
        message = row["message"]
        failed, done = bool(row.get("isApiErrorMessage")), message.get("stop_reason") in ("end_turn", "stop_sequence")
        for block in message["content"]:
            if block.get("type") == "text" and block["text"].strip() and message.get("model") != "<synthetic>":
                self.add(who="ceo", at=at, text=masked(block["text"].strip()), **({} if done else {"note": True}))
                if not done: self.note = brief(block["text"])
            elif block.get("type") == "tool_use":
                name, given = block["name"], block.get("input") if isinstance(block.get("input"), dict) else {}
                qs = given.get("questions") if name == "AskUserQuestion" else None
                raw = (qs[0].get("question") if isinstance(qs, list) and qs and isinstance(qs[0], dict) else None) or (given.get("question") if name == "AskUserQuestion" else given.get("description"))
                if block.get("id"): self.calls[block["id"]] = [name, brief(str(raw), 200) if raw else "", at, *[True] * bool(given.get("run_in_background"))]
                if name == "Agent" and given.get("name"):
                    self.agents[given["name"]] = [at, 0]
                elif name == "SendMessage" and given.get("to") in self.agents:
                    self.agents[given["to"]][0] = at
                elif name in ("TaskStop", "KillShell"):
                    self.tasks.pop(given.get("task_id") or given.get("shell_id"), None)
                    self.agents.pop(given.get("task_id"), None)
        self.turn(not (done or failed), at, failed)
    def result(self, row, block, at, alone):
        """A call came back. What the row itself records tells, in a row of several results, of no one command how that ended."""
        use, said, out = block.get("tool_use_id"), words_of(block.get("content"))[0].lstrip(), row.get("toolUseResult")
        name, does, _, *behind = self.calls.pop(use, None) or ("", "", at)
        out = out if isinstance(out, dict) and (alone or behind or name != "Bash") else {}
        if out.get("backgroundTaskId"):
            self.tasks[out["backgroundTaskId"]] = [at, does]
        elif out.get("status") == "async_launched":
            self.tasks[use] = [at, masked(out.get("description") or does)[:200]]
        if name == "Bash":
            out, barred = (out, row.get("toolDenialKind")) if alone else ({}, None)  # barred: refused by him, a permission or a safety check, so it never ran
            failed, away = block.get("is_error"), behind or out.get("backgroundTaskId") or "moved to the background (ID" in said[:200]
            self.ran(use, does, "badly" if out.get("hiddenRunFailure")  # a failed run behind a pipe or in a chain, whose exit status says 0
                     else "stopped" if out.get("interrupted") or barred or failed and STOPPED.match(said) else "badly" if failed or out.get("exitCode") or out.get("returnCode")
                     else "background" if away else "well", at)
    def state(self, live, now, folder):
        """What the CEO does now: from the rows of the process running now, its live status (`shell`), and herdr only when an open
        turn leaves a doubt. Waiting for the owner is as old as the call that asks."""
        if live.get("sessionId") != self.id:
            return {"is": "closed", "since": self.last}
        own, since, calls = (self.since or 0) >= self.born, max(self.since or 0, self.born) or None, [*self.calls.values()][::-1]
        if self.open and own:
            if ask := next((call for call in calls if call[0] in ASKING), None):
                return {"is": "waiting", "why": "plan" if ask[0] == "ExitPlanMode" else "question", "since": ask[2], "for": brief(ask[1])}
            moved = max(self.moved, since)
            _, what, called, *_ = next((call for call in calls if call[1]), calls[0] if calls else ("", "", moved))
            what = brief(what) or self.note
            if any(one["status"] == "blocked" for one in windows(folder)[0]):
                return {"is": "waiting", "why": "permission", "since": called, "for": what}
            return {"is": "stuck", "since": since, "moved": moved, "for": what} if now - moved >= STUCK else {"is": "working", "since": since, "for": what}
        agents = [name for name, (out, heard) in self.agents.items() if out > heard and out > self.born]
        tasks = [does for at, does in self.tasks.values() if at > self.born]
        if self.failed and own: return {"is": "error", "since": since}
        if agents: return {"is": "agents", "since": since, "n": len(agents), "for": brief(", ".join(agents))}
        if tasks or live.get("status") == "shell": return {"is": "tasks", "since": since, "n": len(tasks) or 1, "for": tasks[-1] if tasks else ""}
        return {"is": "free", "since": since}
def live_session(folders):
    """Claude's own record of the interactive session running now in one of folders, the last one spoken to; {} for none."""
    own, found = os.environ.get("CLAUDE_CONFIG_DIR"), {}
    for path in Path(own).expanduser().glob("sessions/*.json") if own else Path.home().glob(".claude*/sessions/*.json"):
        try:
            one = json.loads(path.read_bytes())
            if one["kind"] == "interactive" and one["cwd"] in folders and one["pid"] > 0:
                os.kill(one["pid"], 0)
                found = max(found, one, key=lambda one: (one.get("promptedAt") or 0, one.get("startedAt") or 0))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return found
def files(folders, root):
    """The conversations of folders that a login's folder, root, holds."""
    names = {re.sub(r"[^A-Za-z0-9]", "-", folder) for folder in folders}
    return [path for name in names for path in (root / "projects" / name).glob("*.jsonl") if os.access(path, os.R_OK)]
def roads(folder):
    """A project's folder as given and as its links lead, whichever a session names."""
    return {road(os.path.expanduser(folder)) for road in (os.path.abspath, os.path.realpath)}
def heard(folder, number, text, since):
    """Whether a conversation of folder's, under any login, holds line number, typed as text, in a row written since then: whole, or cut
    by the terminal. Another line under that number is none, nor is anybody else's row that quotes it."""
    even, roots = lambda words: " ".join(words.split()), {Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser(), *Path.home().glob(".claude*")}
    held = [Chat(path, None) for root in roots for path in files(roads(folder), root) if path.stat().st_mtime >= since]
    return any(one["tell"] == number and one["at"] >= since and even(told(text)[2]).startswith(even(one["parts"][0]["say"]).split("••••••")[0])
               for chat in held for one in chat.read(kinds=(b"(tell %d): " % number,)).items if "tell" in one)
def chats(folders, live, third, known):
    """The folders' chats, the live one, then the latest first, each read only until it is told from a headless run; known is one."""
    paths = files(folders, Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser())
    for path in sorted(paths, key=lambda path: (path.stem == live.get("sessionId"), path.stat().st_mtime), reverse=True):
        chat = Chat(path, third, (live.get("startedAt") or 0) / 1000)
        if path.stem == known or (chat.read(peek=True).entry == "cli" and chat.items):
            yield chat
def cursor_of(after):
    """What an `end` holds, or Wrong."""
    try:
        kept = json.loads(base64.urlsafe_b64decode(after))
        assert isinstance(kept["chat"], str) and kept["at"] > 0 and all(isinstance(kept[key], of) for key, of in CARRIED.items())
        return kept
    except (ValueError, KeyError, TypeError, RecursionError, AssertionError):
        raise Wrong("--after is no `end` of an earlier answer") from None
def talk(folder, owner="", before=None, after=None):
    """The conversation of the CEO in folder, as the app draws it; None when this Mac holds none. `before` is the `older` of
    an earlier answer, `after` its `end`; owner is the name programs call him by, when the fleet file says another than NAMED."""
    owner = owner or (NAMED.read_text(encoding="utf-8").strip() if NAMED.is_file() else "")
    stop, kept = re.fullmatch(r"(.+):([0-9]{1,15})", before or ""), cursor_of(after) if after else {}
    if before and not stop:
        raise Wrong("--before is no `older` of an earlier answer")
    third = re.compile(THIRD + (rf"|(?<!reply to )\b{re.escape(owner)}\b(?!:)" if owner else ""))
    folders = roads(folder)
    live = live_session(folders)
    found = chats(folders, live, third, kept.get("chat"))
    newest = next(found, None)
    if newest is None:
        return None
    resumed = newest.id == kept.get("chat")
    if resumed and not newest.resume(kept):
        return talk(folder, owner, before)
    newest.read()
    said = {"now": (now := time.time()), "state": newest.state(live, now, folder), "end": newest.cursor()}
    if resumed:
        return {**said, "new": newest.items}
    parts, left, known, chat = [], EXCHANGES, set(), newest
    while chat and left > 0:
        chat.read()
        if not stop or chat.id == stop[1]:
            start, items = min(int(stop[2]), len(chat.items)) if stop else len(chat.items), []
            stop = None
            while start > 0 and left > 0:
                start -= 1
                if chat.items[start]["id"] not in known:  # a branched chat opens with a copy of the talk before it
                    items.append(chat.items[start])
                    left -= items[-1]["who"] == "he"
            parts[:0] = [{"chat": chat.id, "live": chat is newest, "from": start, "items": items[::-1]}] if items else []
        known |= {one["id"] for one in chat.items}
        chat = next(found, None) if left > 0 else None
    return {**said, "parts": parts, "older": f"{parts[0]['chat']}:{parts[0]['from']}" if parts and left <= 0 else None}
