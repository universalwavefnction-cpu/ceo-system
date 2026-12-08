#!/usr/bin/env python3
"""The second counter of a signed plan's share (standard library only). It shares no code with the kernel on purpose: a
fault in one counter must not be able to make both agree.

    tools/recount.py [--at <sha>]

Run in a project's folder, it reads origin/main, else main, or the commit --at names, which must be on that main, and
prints one JSON line: `main` the commit read, `at` the time, `live` the live intent (the open intent holding the first
running stage, else the first ahead, else the last; "" with none), `stages` the stages its `## Map` draws, and `landed`
of `all` the orders its plans need, a mapped line no listed order goes by counted too (0 with none); `how` the open
intents' orders landed: by a merge the commit read or the folder's own main holds, else by hand, else as a picked mock;
and `scopes`, each open intent's {signed, added, cut}: the orders it needed at the commit on main that last added it, by
this count on that commit's tree, and those added and cut since, or null when git cannot name that commit (none, or a
shallow boundary). It reads the folder's .ceo records and writes nothing. On any failure it says `recount: <why>` on
stderr, prints nothing on stdout and exits 1. tools/fleet.py pull runs it beside the board.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

PLAN = re.compile(r"plans/[^/\s]+\.md")
LISTED = re.compile(r"^- (orders/[0-9]+-[a-z0-9-]+\.md)(?!\S)(?: after [0-9, ]*[0-9])?(?: — (\S.*))?", re.M)
ORDER = re.compile(r"orders/([0-9]+)-[a-z0-9-]+\.md")
HEADING = re.compile(r"^### ", re.M)
HOW = ("merged", "by hand", "mock")  # the ways an order lands, the first that holds said


class Wrong(Exception):
    """Why nothing can be counted."""


def git(*args, feed=None):
    done = subprocess.run(["git", *args], input=feed, capture_output=True)
    if done.returncode:
        said = done.stderr.decode("utf-8", "replace").split("\n")[0].strip()
        raise Wrong(f"git {args[0]} exited {done.returncode}" + (f": {said}" if said else ""))
    return done.stdout


def commit(name):
    """The full sha of the commit name is, or ""."""
    try:
        return git("rev-parse", "-q", "--verify", f"{name}^{{commit}}").decode().strip()
    except Wrong:
        return ""


def source(at):
    """The commit to count: at, when it is on the project's main, else that main."""
    for ref in ("refs/remotes/origin/main", "refs/heads/main"):
        if main := commit(ref):
            break
    else:
        raise Wrong("the project has no main")
    if at is None:
        return main
    found = commit(at) if re.fullmatch("[0-9a-f]{4,64}", at) else ""
    if not found:
        raise Wrong(f"{at} is no commit of the project")
    try:
        git("merge-base", "--is-ancestor", found, main)
    except Wrong:
        raise Wrong(f"{at} is not on {ref}") from None
    return found


def tree(main):
    """{path: text} of main's files in the three folders; a file that is no `.md` blob has no text."""
    files, blobs = {}, []
    for entry in git("ls-tree", "-z", main, "--", "intents/", "plans/", "orders/").split(b"\0")[:-1]:
        meta, path = entry.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        path = os.fsdecode(path)
        if kind == "tree" or path.startswith("orders/") and not mode.startswith("100"):
            continue  # an order is a plain file; a plan or an intent may be a link
        files[path] = ""
        if kind == "blob" and path.endswith(".md"):
            blobs.append((path, oid))
    data, at = git("cat-file", "--batch", feed="".join(f"{oid}\n" for _, oid in blobs).encode()) if blobs else b"", 0
    for path, _ in blobs:
        start = data.index(b"\n", at) + 1
        at = start + int(data[at:start].split()[2])
        files[path] = data[start:at].decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
        at += 1  # the line feed after each blob
    return files


@lru_cache(maxsize=None)  # read once a run: every plan line naming one order stands by the same reading
def record(path, marker=False):
    """The object a run's record holds, {} with no record. One that is there and holds no object is a failure: what it
    would have said is unknown. An empty marker is the bare mark of an old sweep, which says nothing more."""
    try:
        text = path.read_text(encoding="utf-8")
        found = {} if marker and not text else json.loads(text)
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except (ValueError, RecursionError):
        found = None
    if not isinstance(found, dict):
        raise Wrong(f"{path.relative_to(Path.cwd())} holds no record")
    return found


@lru_cache(maxsize=None)  # as record(); a record only an old tree asks for, and which holds none, is none, as the board reads it
def loose(path, marker=False):
    try:
        return record(path, marker)
    except Wrong:
        return {}


@lru_cache(maxsize=None)  # as record()
def there(path):
    """Whether path exists; Path.exists answers False for one it may not look at, from Python 3.14 on."""
    try:
        path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    return True


def lands(merged, reachable):
    """Whether a record's merge is one of the reachable commits, named in full or, as git reads it, by its first digits."""
    if not isinstance(merged, str) or not re.fullmatch("[0-9a-fA-F]{4,64}", merged):
        return False
    return merged in reachable or commit(merged) in reachable


def families(files):
    """{order path: its family}: the filed orders tied by a number or a REPLACES, {path: (round, the path it replaces)}."""
    orders, tied = {}, {}
    for path, text in files.items():
        if named := ORDER.fullmatch(path):
            head = text.split("\n## ", 1)[0]
            replaces = re.search(r"^REPLACES: (orders/\S+\.md)\s*$", head, re.M)
            no = re.search(r"^ROUND: ([0-9]+)\s*$", head, re.M)
            orders[path] = (int(no[1]) if no else 1, replaces[1] if replaces else "")
            for knot in {int(named[1]), orders[path][1]} - {""}:  # two rounds of one order that is not filed are tied too
                tied.setdefault(path, set()).add(knot)
                tied.setdefault(knot, set()).add(path)
    found = {}
    for path in orders:
        if path not in found:
            near, reach = [path], {path}
            while near:
                near = list(set().union(*(tied[one] for one in near)) - reach)
                reach.update(near)
            own = {one: orders[one] for one in orders if one in reach}
            found.update(dict.fromkeys(own, own))
    return found


def reviewed(said, review):
    """Whether a round's result and its review say the door may still merge it: built, not settled, and that head survived."""
    return bool(said.get("head") and not (said.get("merged") or said.get("attention") or said.get("cleared"))
                and review.get("verdict") == "survives" and review.get("commit") == said["head"])


def standing(own, files, reachable, ceo, read):
    """How a family of orders landed ("merged", else "by hand", else "mock"), "cut" or, still to land, ""; no family, as of
    an order not filed, is to land. read reads its records."""
    landed, left, open_ = set(), dict(own), []
    for path in own:
        slug = re.sub(r"[^a-z0-9]+", "-", Path(path).stem).strip("-")
        said = [read(ceo / "runs" / slug / "result.json"), read(ceo / "swept" / slug, marker=True)]
        for kept in said:
            landed |= {"merged"} if lands(kept.get("merged"), reachable) else set()
            landed |= {"mock"} if kept.get("mocks") and kept.get("picked") else set()
        landed |= {"by hand"} if there(ceo / "landed-by-hand" / slug) else set()
        if path[:-3] + ".cut" not in files:
            open_.append((said[0] or said[1], ceo / "runs" / slug / "review.json"))
    newest = ""
    while left:  # no round comes before the one it replaces, whatever number each says
        newest = min([one for one in left if left[one][1] not in left] or left, key=lambda one: (left[one][0], one))
        del left[newest]
    if landed or not newest or newest[:-3] + ".cut" not in files:
        return next((way for way in HOW if way in landed), "")
    # A list, not a generator: every open round's review is read, so one that holds no record always refuses.
    return "" if any([reviewed(said, read(review)) for said, review in open_]) else "cut"


def plain(words):
    """words as a piece's name is compared: one space between them, no full stop at the end, no capitals."""
    return " ".join(words.split()).rstrip(".").casefold()


def titled(text):
    """The first `# ` line outside a ``` fence, else "": a `#` line inside one is example text or a shell comment."""
    fenced = False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and re.match(r"# \S", line):
            return line[2:]
    return ""


def names(listed, files, filed):
    """What a map may call the pieces of a plan's listed (order, sentence) lines: each sentence, and the title of every
    order tied to one, its family's and those of each family one of them revises."""
    found, ahead, seen = {plain(sentence) for _, sentence in listed}, [path for path, _ in listed], set()
    while ahead:
        for one in filed.get(ahead.pop(), {}):
            if one in seen:
                continue
            seen.add(one)
            older = re.search(r"^Revises: (orders/\S+\.md)\s*$", files[one].split("\n## ", 1)[0], re.M)
            found.add(plain(titled(files[one])))
            ahead += [older[1]] if older else []
    return found


def needs(text):
    """The stages an intent's `## Map` draws, each its plan lines in order, (the plan, its `  - ` lines)."""
    drawn, found = re.search(r"^## Map[^\S\n]*$(.*?)(?=^## |\Z)", text, re.M | re.S), []
    for stage in HEADING.split(drawn[1])[1:] if drawn else []:
        under, plans = None, []  # the plan line the next `  - ` lines belong to
        for line in stage.split("\n")[1:]:
            if line.startswith("- "):
                name = line[2:].partition(" — ")[0].strip()
                under = (name, []) if PLAN.fullmatch(name) else None
                plans += [under] if under else []
            elif under and re.fullmatch(r"  - \S.*", line):
                under[1].append(line[4:])
        found.append(plans)
    return found


def intent(text, files, reachable, ceo, read):
    """An intent as files stand: each stage's state and how each order and mapped line it needs stands (a line no listed
    order goes by is still to land, ""), on the board's rule written again. A plan not on main needs each of its pieces and
    is unsettled; one on main is settled when it needs an order and each is landed or cut. A stage is running while a plan
    on main in it is unsettled, ahead while any plan is or when it names none, else done."""
    filed, kinds, states = families(files), [], []
    for plans in needs(text):
        unsettled = set()
        for plan, pieces in plans:
            if plan not in files:
                kinds += [""] * len(pieces)
                unsettled.add("ahead")
                continue
            listed = LISTED.findall(files[plan])
            said = [standing(filed.get(path, {}), files, reachable, ceo, read) for path, _ in listed]
            known = names(listed, files, filed)
            owed = sum(plain(piece) not in known for piece in pieces)
            if not (said and not owed and all(one in (*HOW, "cut") for one in said)):
                unsettled.add("running")
            kinds += said + [""] * owed
        states.append("running" if "running" in unsettled else "ahead" if unsettled or not plans else "done")
    return states, kinds


def signing(path, main):
    """The commit on main that last added path, else "": none did, or the one found bounds a shallow history, where git
    shows every file as added."""
    found = git("log", main, "--no-renames", "--diff-filter=A", "--format=%H", "--", path).decode().split()[:1]
    shallow = Path(os.fsdecode(git("rev-parse", "--git-path", "shallow")).rstrip("\n"))
    bounds = shallow.read_text(encoding="utf-8").split() if shallow.is_file() else []
    return found[0] if found and found[0] not in bounds else ""


def scope(path, kinds, main, reachable, ceo, trees):
    """What an open intent needed when signed, by this count on the tree of the commit that signed it, and what was added
    and cut since, so that signed + added - cut is what it needs now; None when that commit cannot be named. A record
    that tree's count reads and which holds none is none: the count of now has refused one that it reads itself."""
    sha = signing(path, main)
    if not sha:
        return None
    files = trees[sha] if sha in trees else trees.setdefault(sha, tree(sha))
    then = intent(files.get(path, ""), files, reachable, ceo, loose)[1]
    signed, cut = len(then) - then.count("cut"), max(kinds.count("cut") - then.count("cut"), 0)
    moved = len(kinds) - kinds.count("cut") - signed + cut
    return dict(signed=signed, added=max(moved, 0), cut=cut + max(-moved, 0))


def count(main, ceo):
    files = tree(main)
    # A merge lands when the commit counted or the folder's own main holds it: the tick pushes the folder's main later.
    tips = [main, *filter(None, [commit("refs/heads/main")])]
    reachable, opened, scopes, trees = set(git("rev-list", *tips).decode().split()), [], {}, {}
    ways = dict.fromkeys(HOW, 0)
    for path in sorted(files):
        if not re.fullmatch(r"intents/[^/]+\.md", path) or path[:-3] + ".closed" in files:
            continue
        states, kinds = intent(files[path], files, reachable, ceo, record)
        if states and all(one == "done" for one in states):
            continue  # finished: each stage's plans settled, so it counts as closed
        opened.append((path, states, kinds))
        ways.update({way: ways[way] + kinds.count(way) for way in HOW})
        scopes[path] = scope(path, kinds, main, reachable, ceo, trees)
    # The live intent holds the current stage, over the open intents' stages in order: the first running, else the first
    # ahead, else the last.
    flat = [(one, state) for one in opened for state in one[1]]
    held = next((one for one, state in flat if state == "running"), None) or next(
        (one for one, state in flat if state == "ahead"), None) or (flat[-1][0] if flat else None)
    path, states, kinds = held or ("", [], [])
    return dict(live=path, stages=len(states), landed=sum(one in HOW for one in kinds), all=len(kinds) - kinds.count("cut"),
                how=ways, scopes=scopes)


def main(args):
    try:
        if args and (len(args) != 2 or args[0] != "--at"):
            raise Wrong("usage: tools/recount.py [--at <sha>]")
        top = Path(os.fsdecode(git("rev-parse", "--show-toplevel")).rstrip("\n"))
        os.chdir(top)  # git's paths, and the records, are the project's, wherever in it this runs
        read = source(args[1] if args else None)
        counts = count(read, top / ".ceo")
    except Exception as why:  # whatever went wrong, the caller hears one line and never a number
        sys.stderr.write(f"recount: {' '.join(str(why).split()) or type(why).__name__}\n")
        return 1
    print(json.dumps(dict(main=read, at=datetime.now(timezone.utc).isoformat(timespec="seconds"), **counts)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
