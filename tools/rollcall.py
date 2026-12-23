#!/usr/bin/env python3
"""Roll-call of every project in $CEO_HOME/fleet.json: who keeps the book, and why the rest do not.

Reads $CEO_HOME/fleet.json and $CEO_HOME/board through tools/fleet.py (standard library only; no pull, no ssh, no
write). Prints one line per project in the list's order, then the count. Exits 0 only when every listed project keeps
the book, 1 when at least one does not, and 2 with one line saying why when the list or folder cannot be read.

reading() is the roll call as tools/fleet.py's pull leaves it on every remote host of the list, $CEO_HOME/rollcall.json
there: one JSON line of when it was taken (`at`, UTC), how many projects the list holds (`projects`) and keep the book
(`keep`), and how many lack each thing (`lack`, at most 20, each one line of at most 120 characters with no control
character), naming no project, host or path. On a host with no list of projects this prints that reading with its age
and exits 0; a reading that cannot be true is named with why, exit 2; with neither, the list is named as missing.
"""
import argparse
import json
import os
import re
import stat
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import fleet  # noqa: E402

QUIET = 15 * 60  # seconds a board file stays fresh, as app/ui/model.js's QUIET
NO_SENTENCE = "No sentence stands for the book yet: ceo.py say"
NEVER, UNREAD, OLDER = "not reached (last reading: never)", "unreadable", "its kernel copy is older than the book"
NO_BOOK, NO_MISSING = "its book is unreadable", "its kernel copy does not report what is missing yet"
BAD_MISSING, STALE = "its missing list is unreadable", f"not reached in the last {QUIET // 60} min"
OWN = frozenset((NO_SENTENCE, NEVER, UNREAD, OLDER, NO_BOOK, NO_MISSING, BAD_MISSING, STALE))  # name nothing private
TRAVELLED = "rollcall.json"  # the reading the pull leaves in the CEO home of a host with no list of projects
WIDE, MOST, BIGGEST, AHEAD = 120, 20, 64 * 1024, 5 * 60  # characters a reason, reasons, bytes, seconds ahead at most
LEFT_OUT = "\u2026"  # what stands where a name, host or path is left out
OPEN, CLOSE = "([{'\"", ".,:;!?)]}'\""  # the punctuation kept around a name, host or path left out


class Unread(Exception):
    """(where, why) of what cannot be read; str() is the line fail() prints after `rollcall: `."""

    def __str__(self):
        where, why = self.args
        detail = "nested too deep" if isinstance(why, RecursionError) else getattr(why, "strerror", None) or why
        return " ".join(f"{where}: {detail}".split())


def parse_time(raw):
    """UTC datetime an ISO stamp names (naive read as UTC), else None."""
    if not isinstance(raw, str) or not raw or raw != raw.strip() or "\n" in raw or "\r" in raw:
        return None
    text = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    text = re.sub(r"\.[0-9]+", lambda match: (match.group(0) + "000000")[:7], text, count=1)
    try:
        at = datetime.fromisoformat(text)
        return at.astimezone(timezone.utc) if at.tzinfo else at.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError):
        return None


def read_status(dir_fd, filename):
    """(dict, None) for a readable JSON object status file; (None, 'missing') if absent; else (None, 'unreadable')."""
    try:
        fd = os.open(filename, os.O_RDONLY | os.O_NONBLOCK, dir_fd=dir_fd)
    except FileNotFoundError:
        try:
            os.lstat(filename, dir_fd=dir_fd)
            return None, "unreadable"
        except OSError:
            return None, "missing"
    except OSError:
        return None, "unreadable"
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None, "unreadable"
        with open(fd, "rb", closefd=False) as file:
            raw = file.read()
    except OSError:
        return None, "unreadable"
    finally:
        os.close(fd)
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=fleet.no_constant)
    except (ValueError, RecursionError):
        return None, "unreadable"
    return (data, None) if isinstance(data, dict) else (None, "unreadable")


def check_one(entry, dir_fd, now):
    """Plain-word reasons entry does not keep the book at now; empty when it keeps the book."""
    name = entry["name"]
    data, err = read_status(dir_fd, f"{name}.json")
    if err == "missing":
        return [NEVER]
    if err is not None or ("ceo" in data and data["ceo"] != name
                           or "status" in data and not isinstance(data["status"], dict)
                           or "wave" in data and not isinstance(data["wave"], dict)):
        return [UNREAD]
    reasons = []
    at = parse_time(data.get("time"))
    if at is None:
        reasons.append(NEVER)
    elif abs((now - at).total_seconds()) > QUIET:
        reasons.append(f"not reached (last reading: {data['time']})")
    if "book" not in data or data["book"] is None:
        return [*reasons, OLDER]
    book = data["book"]
    if not isinstance(book, dict):
        return [*reasons, NO_BOOK]
    missing_lines = []
    if "missing" not in book:
        reasons.append(NO_MISSING)
    elif not isinstance(book["missing"], list) or not all(isinstance(x, str) and x.strip() for x in book["missing"]):
        reasons.append(BAD_MISSING)
    else:
        missing_lines = [" ".join(x.splitlines()) if "\n" in x or "\r" in x else x for x in book["missing"]]
        reasons.extend(missing_lines)
    says = book.get("says")
    has_say = isinstance(says, dict) and isinstance(says.get("text"), str) and bool(says["text"].strip())
    if not has_say and not any(x == NO_SENTENCE or x.lower().startswith("no sentence") for x in missing_lines):
        reasons.append(NO_SENTENCE)
    return reasons


def fail(where, why):
    print(f"rollcall: {Unread(where, why)}", file=sys.stderr)
    return 2


def roll(base, now):
    """(entries, copies, the reasons of each entry) of the list of projects in base, each read at now from its folder of
    status files; raises Unread naming what cannot be read and why."""
    list_path, folder = base / "fleet.json", base / "board"
    try:
        if not stat.S_ISREG(os.stat(list_path).st_mode):
            raise Unread(list_path, "not a regular file")
        ceos, copies, _ = fleet.config(list_path)
    except (fleet.Wrong, RecursionError, OSError, ValueError) as why:
        raise Unread(list_path, why) from None
    if not ceos:
        raise Unread(list_path, "it lists no project")
    try:
        dir_fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    except (OSError, ValueError) as why:
        raise Unread(folder, why) from None
    try:
        try:
            os.listdir(dir_fd)
            os.stat(".", dir_fd=dir_fd)
        except OSError as why:
            raise Unread(folder, why) from None
        return ceos, copies, [check_one(entry, dir_fd, now) for entry in ceos]
    finally:
        os.close(dir_fd)


def private(ceos, copies):
    """A pattern of every name, host and path the list holds, case aside, longest first, never inside a longer word."""
    found = set()
    for one in [*ceos, *copies]:
        for key in ("name", "host", "folder", "ssh", "kernel"):
            if isinstance(one.get(key), str):
                found.update((one[key], *one[key].split("@")))
        if isinstance(one.get("folder"), str):
            found.add(Path(one["folder"]).name)
    words = sorted((word for word in found if word.strip()), key=len, reverse=True)
    return re.compile("|".join(rf"(?<![^\W_]){re.escape(word)}(?![^\W_])" for word in words), re.I) if words else None


def one_line(text):
    """text with every control character gone (a line-breaking one as a space) and every run of spaces one space."""
    kept = (" " if unicodedata.category(ch) == "Cc" else "" if unicodedata.category(ch)[0] == "C" else ch for ch in text)
    return " ".join("".join(kept).split())


def parts(word):
    """(what opens word, its core, what closes it): the punctuation kept around a core left out."""
    core = word.lstrip(OPEN)
    lead = word[:len(word) - len(core)]
    core = core.rstrip(CLOSE)
    return lead, core, word[len(lead) + len(core):]


def path_like(core):
    """Whether core is shaped like a path, a separator in it or a leading ~: a path that may run on past a space."""
    return bool(re.search(r"[/\\]", core)) or core.startswith("~")


def shaped(word):
    """word with what is shaped like a path, user@host or an IPv4 address left out, and the punctuation around it kept."""
    lead, core, tail = parts(word)
    if path_like(core) or "@" in core or re.fullmatch(r"[0-9]{1,3}(?:[.][0-9]{1,3}){3}", core):
        return lead + LEFT_OUT + tail
    return word


def quoted(piece):
    """piece, inside backticks: one quoted thing, so left out whole, its spaces and all, when any word of it is shaped
    like a path, user@host or an IPv4 address."""
    return LEFT_OUT if any(shaped(word) != word for word in piece.split()) else piece


def unquoted(piece):
    """piece, outside backticks: each word shaped like user@host or an IPv4 address left out, and all from the first word
    shaped like a path to the piece's end, since a path may hold spaces and nothing unquoted says where it ends."""
    first = next((word for word in re.finditer(r"\S+", piece) if path_like(parts(word[0])[1])), None)
    if first is None:
        return re.sub(r"\S+", lambda word: shaped(word[0]), piece)
    rest = piece[first.start():].rstrip()
    return (re.sub(r"\S+", lambda word: shaped(word[0]), piece[:first.start()]) + parts(first[0])[0] + LEFT_OUT
            + parts(rest)[2] + piece[len(rest) + first.start():])


def bare(reason, names):
    """reason as a reading carries it: the roll call's own as it is (a stale reading's time folded); any other on one
    line of at most WIDE characters, every name, host or path in names or shaped like one left out, whole even where it
    holds a space; '' when empty."""
    if reason in OWN:
        return reason
    if reason.startswith("not reached (last reading: "):
        return STALE
    text = one_line(reason)
    text = names.sub(LEFT_OUT, text) if names else text
    pieces = text.split("`")  # outside, inside, outside, ...: after a backtick never closed, the rest is inside
    text = " ".join("`".join(quoted(piece) if at % 2 else unquoted(piece) for at, piece in enumerate(pieces)).split())
    return text if len(text) <= WIDE else text[:WIDE - 1].rstrip() + LEFT_OUT


def reading(base, now):
    """The roll call of the list in base at now, as tools/fleet.py leaves it on every remote host: one JSON line that
    names no project, host or path. Raises Unread as main() fails."""
    ceos, copies, rows = roll(base, now)
    names, lack = private(ceos, copies), Counter()
    for reasons in rows:
        lack.update(list(dict.fromkeys(filter(None, (bare(reason, names) for reason in reasons)))))
    return json.dumps(dict(at=now.astimezone(timezone.utc).isoformat(timespec="seconds"), projects=len(rows),
                           keep=rows.count([]), lack=dict(lack.most_common(MOST))), ensure_ascii=False) + "\n"


def once(pairs):
    """json's object of pairs, refusing a key named twice, which json would read as its last."""
    found = dict(pairs)
    if len(found) < len(pairs):
        twice = next(key for at, (key, _) in enumerate(pairs) if key in (other for other, _ in pairs[:at]))
        raise ValueError(f"it names {twice!r} twice")
    return found


def travelled(path, now):
    """The lines of the reading the pull left at path, read at now; FileNotFoundError when there is none, and Unread
    saying why when it cannot be true."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        raise
    except (OSError, ValueError) as why:
        raise Unread(path, why) from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Unread(path, "not a regular file")
        with open(fd, "rb", closefd=False) as file:
            raw = file.read(BIGGEST + 1)
    except OSError as why:
        raise Unread(path, why) from None
    finally:
        os.close(fd)
    if len(raw) > BIGGEST:
        raise Unread(path, f"it is larger than {BIGGEST} bytes")
    try:
        found = json.loads(raw.decode("utf-8"), parse_constant=fleet.no_constant, object_pairs_hook=once)
    except (ValueError, RecursionError) as why:
        raise Unread(path, why if isinstance(why, RecursionError) else f"it is not a JSON reading: {why}") from None
    if not isinstance(found, dict):
        raise Unread(path, "it is no JSON object")
    for key, kind, called in (("at", str, "text"), ("projects", int, "whole number"), ("keep", int, "whole number"),
                              ("lack", dict, "JSON object")):
        if key not in found:
            raise Unread(path, f"it has no `{key}`")
        if not isinstance(found[key], kind) or isinstance(found[key], bool):
            raise Unread(path, f"its `{key}` is no {called}")
    at, projects, keep, lack = parse_time(found["at"]), found["projects"], found["keep"], found["lack"]
    if at is None:
        raise Unread(path, "its `at` is no ISO time")
    if (at - now).total_seconds() > AHEAD:
        raise Unread(path, f"its `at`, {found['at']}, is more than {AHEAD // 60} minutes ahead of this host's clock")
    if projects < 1 or not 0 <= keep <= projects:
        raise Unread(path, f"it counts {keep} keeping of {projects} projects")
    if len(lack) > MOST:
        raise Unread(path, f"it names {len(lack)} things lacking, more than {MOST}")
    for what, count in lack.items():
        if not (0 < len(what) <= WIDE and what == one_line(what)):
            raise Unread(path, f"a thing it names lacking is not one line of at most {WIDE} characters")
        if isinstance(count, bool) or not isinstance(count, int) or not 0 < count <= projects - keep:
            raise Unread(path, f"it counts a thing lacking in other than 1 to {projects - keep} projects")
    age = max(0, int((now - at).total_seconds()) // 60)
    return [f"The roll call, read {f'{age} min' if age < 60 else f'{age // 60} h'} ago where the list of projects lives: "
            f"{keep} of {projects} projects keep the book.", *(f"{count} lack: {what}" for what, count in lack.items())]


def main(argv=None):
    argparse.ArgumentParser(prog="tools/rollcall.py", description=__doc__.split("\n\n")[0]).parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    try:
        base = fleet.home()
    except (OSError, RuntimeError, ValueError) as why:
        return fail("CEO_HOME", why)
    now, list_path = datetime.now(timezone.utc), base / "fleet.json"
    try:
        os.stat(list_path)
    except FileNotFoundError as missing:  # no list of projects here: the reading the pull left, if it left one
        try:
            print("\n".join(travelled(base / TRAVELLED, now)))
        except FileNotFoundError:
            return fail(list_path, missing)
        except Unread as why:
            return fail(*why.args)
        return 0
    except (OSError, ValueError):
        pass  # roll() reads it again and says why
    try:
        ceos, _, rows = roll(base, now)
    except Unread as why:
        return fail(*why.args)
    for entry, reasons in zip(ceos, rows):
        print(f"{entry['name']}: {'; '.join(reasons)}" if reasons else f"{entry['name']}: keeps the book")
    kept = rows.count([])
    print(f"{kept} of {len(ceos)} projects keep the book")
    return 0 if kept == len(ceos) else 1


if __name__ == "__main__":
    sys.exit(main())
