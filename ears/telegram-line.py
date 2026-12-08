#!/usr/bin/env python3
"""One plain line to the owner's phone when a question waits, a plan closes, a bell rings or a login stays down
(standard library only).

Run: python3 ears/telegram-line.py (--once | --every <seconds>) [--morning HH:MM] [--evening HH:MM] [--now <ISO time>]
Reads $CEO_HOME/board/*.json (CEO_HOME defaults to ~/.ceo), the status files `ceo.py board` writes, and skips any
file that is not one. Sends with the Bot API's sendMessage to TELEGRAM_OWNER_ID at TELEGRAM_API (default
https://api.telegram.org); both TELEGRAM_BOT_TOKEN and TELEGRAM_OWNER_ID come from the environment only, and a
missing one sends nothing and exits 2. --once is one pass, for a timer; --every a pass, a sleep, a pass, until stopped.
An event is a waiting row not answered and not seen waiting before; then a plan of `every` seen open that has every
order landed or cut; then a bell whose key it has not seen. A project's first sight is silent. A local day
holds at most 4 event lines and 2 digests (--morning, default 09:00; --evening, 21:00); an event past the 4 is
counted into the next digest. A bell of kind `week` is sent as its `message`, whole, before any other line of its
pass, outside the 4 and in no digest. A program of a board's `outage` whose failed login checks span 30 minutes is
told once, with its answer's first sentence, and once more when `outage` no longer holds it: after the week's report
and before the other lines, at first sight too, outside the 4 and in no digest. --now fixes the time of every pass
(local when it names no offset), for tests.
A drawer is a folder of $CEO_HOME/modules/ not named with a dot; it asks for one ring by appending a line
{"key": ..., "line": ...} (at most 160 characters) to its rings.jsonl. A ring is sent once per drawer and key, after the
pass's other lines, as `<title> · <line>`, only from 09:00 up to 20:00, and counts toward the 4. A drawer's first sight
is silent at any hour; a line that does not parse alone as a ring is skipped and tried again on the next pass. Only
the drawer's own rings.jsonl and manifest.json are read, each as a regular file and never through a symlink: a link, a
folder or a pipe in their place cannot be read, so rings.jsonl waits for a pass that can and the title is the folder's name.
The bare words NaN and Infinity are no JSON there.
Memory is $CEO_HOME/telegram-line.json, replaced whole after each send, held event and project; each local date
keeps its own lines and digests, so a clock stepped back across midnight reopens nothing; of the dates it has
let go, the newest is kept, and that date and every one before it is spent. A failed send stops the pass: one line
on stderr, exit 1 for --once, and what was not recorded is tried on the next pass.
"""
import argparse
import json
import math
import os
import re
import signal
import stat
import sys
import time
import urllib.request
from datetime import datetime, time as clock
from pathlib import Path

EVENTS, LINE, KEPT, WEEK = 4, 300, 500, 3500  # event lines a local day, the most characters of one, bell keys
# remembered, and the most characters of the week's report
DOWN = 1800  # the seconds a login's failed checks span before it is told
NEWS = ("asked", "open", "bells")  # what a project's memory keeps: waiting slugs, open plans, bell keys
RING, HOURS = 160, (clock(9), clock(20))  # the most characters of a ring's line; rings go from the first up to the second

def report(error, token):
    text = str(error).replace(token, "<token>") if token else str(error)
    print("telegram-line: " + " ".join(text.split()), file=sys.stderr, flush=True)

def cut(text, size):
    """text on one line, cut at a word to at most size characters and `…`."""
    text = " ".join(str(text or "").split())
    if len(text) <= size:
        return text
    head = text[:size - 1]
    if text[size - 1] != " " and " " in head:
        head = head.rsplit(" ", 1)[0]
    return head.rstrip() + "…"

def count(number, noun):
    return f"{number} {noun}{'s' * (number != 1)}"

def whole(value):
    """Whether value is a non-empty string UTF-8 can hold: a lone surrogate would break the memory file."""
    try:
        return isinstance(value, str) and bool(value.encode("utf-8"))
    except UnicodeEncodeError:
        return False

def refuse(word):
    raise ValueError(f"{word} is no JSON")

def strict(text):
    """text as JSON, though not the bare words NaN and Infinity, which Python's loads takes and JSON does not have."""
    return json.loads(text, parse_constant=refuse)

def plain(path):
    """The bytes of the regular file at path. A symlink (dangling or not), a folder or a pipe is an OSError: a link
    left in a drawer could lead the ear to a file it must not read, and a pipe could hold it forever."""
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise OSError(f"{path} is not a regular file")
        return file.read()

def rings(data):
    """The rings of a rings.jsonl as {key: line}, a key's first line in file order. The file is split at newlines and
    each line decoded and parsed alone, so a bad byte or a half-written line spoils only itself and is skipped."""
    found = {}
    for raw in data.split(b"\n"):
        try:
            one = strict(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            continue
        if (isinstance(one, dict) and whole(one.get("key")) and whole(one.get("line")) and one["line"].strip()
                and len(one["line"]) <= RING):
            found.setdefault(one["key"], one["line"])
    return found

def title(folder):
    """A drawer's title: its manifest's when that is a JSON object whose `title` holds a letter or digit, cut at a
    word to 60 characters, else the folder's name."""
    try:
        said = strict(plain(folder / "manifest.json").decode("utf-8"))
        said = said.get("title") if isinstance(said, dict) else None
    except (OSError, ValueError, RecursionError):
        said = None
    return cut(said, 60) if whole(said) and any(one.isalpha() or one.isdecimal() for one in said) else folder.name

def listed(modules):
    """The drawers of a modules folder in name order: its folders not named with a dot. An entry is looked at only once
    its name is not a dot's, and one that cannot be looked at (a link into a folder nobody may search) is no drawer and
    spoils no other."""
    found = []
    for one in modules.iterdir():
        try:
            if not one.name.startswith(".") and whole(one.name) and one.is_dir():
                found.append(one)
        except OSError:
            continue
    return sorted(found)

def shape(found, key, kind):
    """The dicts of found[key] that hold a string under `kind`."""
    return [one for one in found.get(key) or [] if isinstance(one, dict) and isinstance(one.get(kind), str)]

def number(one, key):
    return one[key] if isinstance(one.get(key), int) else 0

def settled(plan):
    return number(plan, "landed") + number(plan, "cut")

class Project:
    """What one board says: its questions, plans, bells and titles, and the lines it makes."""
    def __init__(self, name, board):
        self.name, rows = name, shape(board["status"], "rows", "slug")
        self.asking = [row for row in rows if row.get("state") == "waiting" and row.get("answered") is None]
        self.plans, bells = shape(board["wave"], "every", "plan"), shape(board, "bells", "key")
        self.weeks = [one for one in bells if one.get("kind") == "week" and isinstance(one.get("message"), str)]
        self.bells = [one for one in bells if one not in self.weeks]  # the week's report is no bell of the digest
        down = board.get("outage")  # an older kernel writes none, which says nothing either way
        self.down = down if isinstance(down, dict) else None
        self.titles = {row["slug"]: str(row.get("sentence") or "").removesuffix(".") for row in rows}
        self.titles.update({one["latest"]: one["title"] for one in shape(board["wave"], "orders", "latest")
                            if one.get("title")})
        self.live = [plan for plan in self.plans if settled(plan) < number(plan, "orders")]
        k, newest = len(self.asking), (self.live or [None])[0]
        self.needs = "nothing needs you" if not k else f"{count(k, 'question')} {'waits' if k == 1 else 'wait'} for you"
        self.standing = " · ".join([f"{cut(newest.get('title') or newest['plan'], 60)} · {number(newest, 'landed')} of "
                                    f"{number(newest, 'orders')} in · {number(newest, 'building')} building"
                                    if newest else "no open plan", self.needs])

    def title(self, slug):
        return cut(self.titles.get(slug) or slug, 60)

    def fit(self, head, body, size):
        """One event line: head, body cut to size and to what the 300 characters leave, then the standing."""
        tail = f" · {self.standing}"
        return cut(head + cut(body, min(size, LINE - len(head) - len(tail))) + tail, LINE)

    def logins(self, state):
        """The events of the logins, as rank -1: a program down for 30 minutes, and a told one that answers again."""
        if self.down is None:
            return []
        told, found = state.setdefault("login", []), []
        for program, one in self.down.items():
            span = number(one, "last") - number(one, "since") if isinstance(one, dict) else 0
            if program not in told and span >= DOWN:
                found.append((-1, "login", program, cut(f"{self.name} · login of {program} has failed for "
                                                        f"{span // 60} minutes: {one.get('why')}", LINE)))
        return found + [(-1, "login", program, f"{self.name} · login of {program} answers again")
                        for program in told if program not in self.down]

    def news(self, state):
        """Prune what state has seen that no longer holds; return the events of the board it has not seen as
        (rank, field, value, text): a question, then a closed plan, then a bell."""
        plans = {plan["plan"]: plan for plan in self.plans}
        state["asked"] = [slug for slug in state["asked"] if slug in [row["slug"] for row in self.asking]]
        here = {bell["key"] for bell in self.bells + self.weeks}  # a key is of one bell: one seen once is never told again, so
        state["bells"] = [key for n, key in enumerate(state["bells"]) if key in here or n >= len(state["bells"]) - KEPT]
        state["open"] = [path for path in state["open"] if path in plans and number(plans[path], "orders")]
        state["open"] += [plan["plan"] for plan in self.live if plan["plan"] not in state["open"]]
        found = [(-2, "bells", one["key"], one["message"][:WEEK]) for one in self.weeks if one["key"] not in state["bells"]]
        found += self.logins(state)
        found += [(0, "asked", row["slug"], self.fit(f"{self.name} · “{self.title(row['slug'])}” asks you: ",
                                                    row.get("question"), 120))
                 for row in self.asking if row["slug"] not in state["asked"]]
        for path in state["open"]:
            plan = plans[path]
            cuts = f" · {number(plan, 'cut')} cut" if number(plan, "cut") else ""
            if settled(plan) >= number(plan, "orders"):
                found.append((1, "open", path, cut(
                    f"{self.name} · {cut(plan.get('title') or path, 60)} closed · {number(plan, 'landed')} of "
                    f"{number(plan, 'orders')} in{cuts} · {self.needs}", LINE)))
        for bell in self.bells:
            if bell["key"] not in state["bells"]:
                words = re.sub(r"`([^`]*)`", lambda one: f"“{self.title(one[1])}”" if self.titles.get(one[1]) else one[1],
                               str(bell.get("line") or bell["key"]))
                found.append((2, "bells", bell["key"], self.fit(f"{self.name} · ", words, 160)))
        return found

    def digest(self):
        if self.live or self.asking or self.bells:
            return f"{self.name} · {self.standing}" + (f" · {count(len(self.bells), 'question')} in the last day"
                                                       if self.bells else "")

class Ear:
    def __init__(self, token, owner, args):
        self.token, self.owner, self.args = token, owner, args
        self.api = os.environ.get("TELEGRAM_API") or "https://api.telegram.org"
        self.home = Path(os.environ.get("CEO_HOME") or "~/.ceo").expanduser()
        self.memory = self.home / "telegram-line.json"

    def send(self, text):
        request = urllib.request.Request(f"{self.api.rstrip('/')}/bot{self.token}/sendMessage",
                                         json.dumps(dict(chat_id=self.owner, text=text[:4096])).encode(),
                                         {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as answer:
            said = json.load(answer)
        if said.get("ok") is not True:
            raise ValueError(f"sendMessage failed: {said.get('description', 'Bot API refused the call')}")

    def save(self, memory):
        self.home.mkdir(parents=True, exist_ok=True)
        temporary = self.memory.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(memory, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temporary, self.memory)

    def boards(self):
        found = {}
        for path in sorted((self.home / "board").glob("*.json")):
            try:
                one = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, RecursionError):
                continue  # a partial copy, unrelated JSON, or an unreadable file
            if (isinstance(one, dict) and isinstance(one.get("ceo"), str) and one["ceo"]
                    and isinstance(one.get("status"), dict) and isinstance(one.get("wave"), dict)):
                found.setdefault(one["ceo"], Project(one["ceo"], one))
        return found

    def load(self, now):
        """The memory and today's record in it, each local date keeping its own lines and digests, so a clock that
        steps back across midnight finds that date's allowance spent; with no file, today's passed digests are sent."""
        try:
            memory, first = json.loads(self.memory.read_text(encoding="utf-8")), False
        except FileNotFoundError:
            memory, first = {}, True
        if not (isinstance(memory, dict) and all(isinstance(memory.get(key, {}), dict)
                                                 for key in ("projects", "drawers", "days"))
                and isinstance(memory.get("before", ""), str)):
            raise ValueError("memory is not a record of projects, drawers and days")
        memory = dict(dict(projects={}, drawers={}, held=0, days={}, before=""), **memory)
        today, days = now.strftime("%Y-%m-%d"), sorted(memory["days"].items())
        memory["before"] = max([memory["before"]] + [date for date, _ in days[:-6]])  # the newest date forgotten
        memory["days"] = dict(days[-6:])  # the last six dates and today's; a forgotten date is spent, not fresh
        spent = today <= memory["before"]
        # a digest of an earlier day is never sent late
        memory["days"].setdefault(today, dict(sent=EVENTS if spent else 0, digests=[
            name for name, at in self.args.digests if spent or first and at <= now.time()]))
        return memory, memory["days"][today]

    def drawers(self, memory, now):
        """The rings the drawers of $CEO_HOME/modules ask for and have not been told, as rank 3, after a bell. A
        drawer's first sight, at any hour, records the keys its file holds and tells none; every pass reads the file
        and prunes the seen keys to those it holds and the newest 500 others, yet tells rings from 09:00 to 20:00 only."""
        todo = []
        try:
            folders = listed(self.home / "modules")
        except OSError:
            return todo  # no modules folder, or one that cannot be listed: no drawer
        for folder in folders:
            state = memory["drawers"].get(folder.name)
            first = not (isinstance(state, dict) and isinstance(state.get("rings"), list))
            try:
                found = rings(plain(folder / "rings.jsonl"))
            except FileNotFoundError:
                found = None  # no file: no ring, and nothing read to prune by
            except OSError:
                continue  # a file that cannot be read (a link, a folder, no permission) waits for a pass that can
            if first:
                memory["drawers"][folder.name] = dict(rings=list(found or ()))
                continue
            if found is not None:
                absent = [key for key in state["rings"] if key not in found]  # oldest first
                gone = set(absent[:-KEPT])  # all but the newest 500 keys the file no longer holds
                state["rings"] = [key for key in state["rings"] if key not in gone]
            if not HOURS[0] <= now.time() < HOURS[1]:
                continue  # a ring found outside the hours is neither recorded nor counted: the first pass inside sends it
            seen = set(state["rings"])
            new = [(key, line) for key, line in (found or {}).items() if key not in seen]
            head = f"{title(folder)} · " if new else ""
            # the line is whole whatever the name: cut() here only folds, as the title and the line are each bounded
            todo += [(3, "rings", key, cut(head + line, len(head) + RING), state) for key, line in new]
        return todo

    def tell(self, now):
        (memory, day), todo, projects = self.load(now), [], self.boards()
        for name, project in projects.items():
            state = memory["projects"].get(name)
            if not (isinstance(state, dict) and all(isinstance(state.get(key), list) for key in NEWS)):
                # the first sight of a project: all of it is recorded, none told but the week's report and a login down
                memory["projects"][name] = state = dict(asked=[row["slug"] for row in project.asking],
                                                        bells=[bell["key"] for bell in project.bells],
                                                        open=[plan["plan"] for plan in project.live])
            todo += [(*one, state) for one in project.news(state)]
            self.save(memory)
        todo += self.drawers(memory, now)
        self.save(memory)
        for rank, field, value, text, state in sorted(todo, key=lambda one: one[0]):  # the rank, a stable sort
            if rank < 0 or day["sent"] < EVENTS:  # the week's report and the logins, then the day's lines
                self.send(text)
                day["sent"] += rank >= 0
            else:
                memory["held"] += 1
            gone = field == "open" or field == "login" and value in state[field]  # closed, or answering again
            state[field] = [one for one in state[field] if one != value] if gone else state[field] + [value]
            self.save(memory)
        due = [name for name, at in self.args.digests if name not in day["digests"] and at <= now.time()]
        if due:  # one digest, though both of today's times have passed
            lines = [one for one in (project.digest() for project in projects.values()) if one]
            if memory["held"]:
                lines.append(f"and {memory['held']} more event{'s' * (memory['held'] != 1)}")
            self.send("\n".join(lines or ["Nothing is open and nothing waits for you"]))
            day["digests"] += due
            memory["held"] = 0
        self.save(memory)

    def pass_once(self):
        try:
            self.tell(self.args.now or datetime.now())
        except Exception as why:
            report(why, self.token)
            return False
        return True

def moment(text):
    """The local time an ISO time names: one with an offset is moved to this machine's clock."""
    found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return found.astimezone().replace(tzinfo=None) if found.tzinfo else found

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--once", action="store_true")
    group.add_argument("--every", type=float)
    parser.add_argument("--morning", type=clock.fromisoformat, default=clock(9))
    parser.add_argument("--evening", type=clock.fromisoformat, default=clock(21))
    parser.add_argument("--now", type=moment)
    args = parser.parse_args()
    args.digests = (("morning", args.morning), ("evening", args.evening))
    token, owner = (os.environ.get(name, "").strip() for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_OWNER_ID"))
    for name, value in (("TELEGRAM_BOT_TOKEN", token), ("TELEGRAM_OWNER_ID", owner)):
        if not value or name.endswith("ID") and not value.isdigit():
            report(f"{name} is {'not set' if not value else 'not digits'}: nothing is sent", token)
            return 2
    if args.every is not None and not (math.isfinite(args.every) and args.every > 0):
        report("--every must be a positive number of seconds", token)
        return 2
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    ear = Ear(token, int(owner), args)
    if args.once:
        return 0 if ear.pass_once() else 1
    while True:
        ear.pass_once()
        time.sleep(args.every)

if __name__ == "__main__":
    sys.exit(main())
