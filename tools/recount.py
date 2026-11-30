#!/usr/bin/env python3
"""The second counter of a signed plan's share (standard library only). It shares no code with the kernel on purpose: a
fault in one counter must not be able to make both agree.

    tools/recount.py [--at <sha>]

Run in a project's folder, it reads origin/main, else main, or the commit --at names, which must be on that main, and
prints one JSON line: `main` the commit read, `at` the time, `stages` the stages the open intents' `## Map` draws, and
`landed` of `all` the orders their plans need. It reads the folder's .ceo records and writes nothing. On any failure
it says `recount: <why>` on stderr, prints nothing on stdout and exits 1. tools/fleet.py pull runs it beside the board.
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
LISTED = re.compile(r"^- (orders/[0-9]+-[a-z0-9-]+\.md)(?!\S)", re.M)
ORDER = re.compile(r"orders/([0-9]+)-[a-z0-9-]+\.md")
HEADING = re.compile(r"^### ", re.M)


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


def standing(own, files, reachable, ceo):
    """"landed", "cut" or, still to land, "" for a family of orders; no family, as of an order not filed, is to land."""
    landed, left, open_ = False, dict(own), []
    for path in own:
        slug = re.sub(r"[^a-z0-9]+", "-", Path(path).stem).strip("-")
        said = [record(ceo / "runs" / slug / "result.json"), record(ceo / "swept" / slug, marker=True)]
        for kept in said:
            landed |= lands(kept.get("merged"), reachable) or bool(kept.get("mocks") and kept.get("picked"))
        landed |= there(ceo / "landed-by-hand" / slug)
        if path[:-3] + ".cut" not in files:
            open_.append((said[0] or said[1], ceo / "runs" / slug / "review.json"))
    newest = ""
    while left:  # no round comes before the one it replaces, whatever number each says
        newest = min([one for one in left if left[one][1] not in left] or left, key=lambda one: (left[one][0], one))
        del left[newest]
    if landed or not newest or newest[:-3] + ".cut" not in files:
        return "landed" if landed else ""
    # A list, not a generator: every open round's review is read, so one that holds no record always refuses.
    return "" if any([reviewed(said, record(review)) for said, review in open_]) else "cut"


def needs(text):
    """The stages an intent draws and, plan line by plan line, (the plan, its `  - ` lines counted)."""
    drawn, plans = re.search(r"^## Map[^\S\n]*$(.*?)(?=^## |\Z)", text, re.M | re.S), []
    stages = HEADING.split(drawn[1])[1:] if drawn else []
    for stage in stages:
        under = None  # the plan line the next `  - ` lines belong to
        for line in stage.split("\n")[1:]:
            if line.startswith("- "):
                name = line[2:].partition(" — ")[0].strip()
                under = [name, 0] if PLAN.fullmatch(name) else None
                plans += [under] if under else []
            elif under and re.fullmatch(r"  - \S.*", line):
                under[1] += 1
    return len(stages), plans


def count(main, ceo):
    files = tree(main)
    filed, reachable, stages, landed, every = families(files), set(git("rev-list", main).decode().split()), 0, 0, 0
    for path, text in files.items():
        if not re.fullmatch(r"intents/[^/]+\.md", path) or path[:-3] + ".closed" in files:
            continue
        drawn, plans = needs(text)
        stages += drawn
        for plan, unfiled in plans:
            if plan not in files:
                every += unfiled
                continue
            said = [standing(filed.get(path, {}), files, reachable, ceo) for path in LISTED.findall(files[plan])]
            landed += said.count("landed")
            every += len(said) - said.count("cut")
    return dict(stages=stages, landed=landed, all=every)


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
