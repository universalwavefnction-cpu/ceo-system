#!/usr/bin/env python3
# <xbar.title>Book</xbar.title>
# <xbar.desc>Each project's book from its board file, as the CEO app's front page prints it.</xbar.desc>
"""SwiftBar plugin: prints each project's book from the board folder, counting nothing of its own.

Reads every non-hidden *.json status file in the board folder directly (no external runtime or image drawing): the title
is Book with how many needs the readable books list; each readable book with intents prints its name, the share of
planned orders merged of its live intent as tools/glance.py picks it, its CEO sentence, intents and needs; empty readable
books share one line; status files without a readable book say so; the foot gives the newest file time, how many status
files were reached within 15 minutes, any unreadable files and any folder error. Any failure prints a plain title instead
of raising, because a plugin that errors shows nothing at all.
"""
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
sys.dont_write_bytecode = True  # SwiftBar would run a stray __pycache__ in its folder as a plugin

# An action keeps a row enabled: AppKit greys out items that do nothing. Every row opens the app by its bundle id.
OPEN = "bash=/usr/bin/open param1=-b param2=app.ceo.board terminal=false"
IN = "\u2003\u2003"
QUIET = 15 * 60  # a status file's own time within 15 minutes of now is reached
STATES = ("stuck", "building", "next in line", "built")
NEED = {"blocker": "Blocker", "taste": "Taste", "try": "Try"}


def board_dir():
    """$CEO_HOME, an empty one counting as unset, else ~/.ceo, then board/: as the kernel finds it (ceo_base.home())."""
    return Path(os.environ.get("CEO_HOME") or "~/.ceo").expanduser() / "board"


def entry(path):
    """One file of the feed, as feed.rs gives it, or None for what is no file (a folder named *.json)."""
    try:
        info = path.stat()
    except OSError as why:  # a dangling link keeps its own time, as feed.rs reads it through symlink_metadata
        try:
            at = int(path.lstat().st_mtime)
        except OSError:
            at = None
        return dict(name=path.name, modified=at, error=f"cannot be read: {why.strerror}")
    if not path.is_file():
        return None
    try:
        return dict(name=path.name, modified=int(info.st_mtime), text=path.read_bytes().decode("utf-8"))
    except OSError as why:
        return dict(name=path.name, modified=int(info.st_mtime), error=f"cannot be read: {why.strerror}")
    except UnicodeDecodeError:
        return dict(name=path.name, modified=int(info.st_mtime), error="not UTF-8")


def feed(folder):
    """The board folder as feed.rs gives it: each *.json not starting with a dot, by name, or why it cannot be read."""
    try:
        names = sorted(path.name for path in folder.iterdir() if path.name.endswith(".json") and not path.name.startswith("."))
    except OSError as why:
        return dict(dir=str(folder), files=[], error=f"{folder} cannot be read: {why.strerror}")
    return dict(dir=str(folder), files=[one for one in map(entry, (folder / name for name in names)) if one])


def plain(text):
    """text safe in a menu line: a pipe or a line break would start parameters or lines SwiftBar acts on."""
    return re.sub(r"[|\x00-\x1f\x7f-\x9f\u2028\u2029]", " ", text)


def whole(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        number = float(value)
    except OverflowError:
        return False
    return math.isfinite(number) and number >= 0 and number.is_integer()


def readable(book):
    """Whether book matches app/ui/calm.js's readable() shape whole; anything outside is never printed in part."""
    return (isinstance(book, dict)
            and isinstance(book.get("intents"), list) and all(
                isinstance(i, dict) and isinstance(i.get("intent"), str) and isinstance(i.get("title"), str)
                and isinstance(i.get("state"), str) and i["state"] in STATES
                for i in book["intents"])
            and isinstance(book.get("needs"), list) and all(
                isinstance(n, dict) and isinstance(n.get("kind"), str) and isinstance(n.get("what"), str)
                for n in book["needs"])
            and "says" in book and (book["says"] is None or (isinstance(book["says"], dict)
                and isinstance(book["says"].get("text"), str) and isinstance(book["says"].get("at"), str)))
            and (book.get("fixes") is None or (isinstance(book["fixes"], dict)
                and all(whole(book["fixes"].get(key)) for key in ("built", "building", "stuck")))))


# Mirrored from tools/glance.py (instant, newest, waits, bar), which the plugin cannot import: it is copied alone into SwiftBar's
# folder. The share is the whole percent merged of planned of the intent bar() picks, as the glance page prints it.
STAMP = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]{1,6}))?)?(?:\+00:00|Z)")
count = lambda value: isinstance(value, int) and not isinstance(value, bool) and value >= 0
counted = lambda i: count(i.get("merged")) and count(i.get("planned")) and i["planned"] > 0


def instant(at):
    try:
        *fields, second, part = STAMP.fullmatch(at).groups()
        return datetime(*map(int, fields), int(second or 0), int((part or "").ljust(6, "0")), tzinfo=timezone.utc)
    except (AttributeError, TypeError, ValueError):
        return None


def newest(intent):
    steps = intent.get("steps") if isinstance(intent.get("steps"), list) else []
    times = [instant(o.get("merged_at")) for s in steps if isinstance(s, dict) and isinstance(s.get("orders"), list)
             for o in s["orders"] if isinstance(o, dict)]
    return max((t.timestamp() for t in times if t), default=None)


def waits(i):
    steps = i.get("steps") if isinstance(i.get("steps"), list) else ()
    return any(isinstance(s, dict) and s.get("state") not in (None, "built", "dropped") for s in steps) or count(u := i.get("unkeyed")) and u > 0


def bar(b):
    live = [i for i in b["intents"] if counted(i) and (i["merged"] < i["planned"] or waits(i))]
    if live:
        return max(live, key=lambda i: (i["merged"] < i["planned"], newest(i) is not None, newest(i) or 0)), True
    return None, not all(map(counted, b["intents"]))


def stamped(text):
    if not isinstance(text, str):
        return None
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return (at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at).timestamp()
    except (ValueError, OverflowError):
        return None


def status(item):
    """A parsed status file from one feed entry, or None when it cannot be read or is no status file."""
    if not isinstance(item.get("text"), str):
        return None
    try:
        one = json.loads(item["text"], parse_constant=lambda bad: (_ for _ in ()).throw(ValueError(bad)))
    except (ValueError, RecursionError):
        return None
    if (isinstance(one, dict) and isinstance(one.get("ceo"), str) and one["ceo"]
            and isinstance(one.get("status"), dict) and isinstance(one.get("wave"), dict)):
        return one
    return None


def lines(folder, now):
    """The menu lines for folder at now (epoch seconds): title, divider, books, empty books, missing books, foot."""
    got = feed(folder)
    rows, empty, missing, unreadable = [], [], [], []
    reached, total, needs = 0, 0, 0
    for item in got["files"]:
        one = status(item)
        if one is None:
            unreadable.append(plain(item["name"]))
            continue
        total += 1
        at = stamped(one.get("time"))
        if at is not None and abs(now - at) <= QUIET:
            reached += 1
        name, book = plain(one["ceo"]), one.get("book")
        if not readable(book):
            missing.append(name)
            continue
        needs += len(book["needs"])
        if not book["intents"]:
            empty.append(name)
            continue
        live, _ = bar(book)
        share = f"{100 * min(live['merged'], live['planned']) // live['planned']}%" if live else "–"
        say = f"“{plain(book['says']['text'])}”" if book["says"] is not None else "no sentence yet"
        rows.append(f"{name} · {share} · {say}")
        for each in book["intents"]:
            share = f"{each['merged']}/{each['planned']}" if counted(each) else "–"
            rows.append(f"{IN}{plain(each['title'])} · {share} · {plain(each['state'])}")
        for each in book["needs"]:
            rows.append(f"{IN}{plain(NEED.get(each['kind'], each['kind']))}: {plain(each['what'])}")
    if empty:
        rows.append("Nothing in the book: " + " · ".join(empty))
    rows.extend(f"{name} · no book yet" for name in missing)
    times = [item["modified"] for item in got["files"] if item.get("modified") is not None]
    foot = [time.strftime("Read %H:%M", time.localtime(max(times))) if times else "Never read",
            f"{reached} of {total} reached"]
    if unreadable:
        foot.append("unreadable: " + ", ".join(unreadable))
    if got.get("error"):
        foot.append(plain(got["error"]))
    rows.append(" · ".join(foot))
    title = f"Book · {needs} need{'s' * (needs == 1)} you" if needs else "Book"
    return [title, "---", *(f"{row} | {OPEN}" for row in rows)]


def main():
    for line in lines(board_dir(), time.time()):
        print(line)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # a plugin that raises shows nothing; say what broke instead
        print("Book ! | color=#8a8a8a")
        print("---")
        print(f"{type(error).__name__}: {plain(str(error))} | size=11")
        sys.exit(0)
