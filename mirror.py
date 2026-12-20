"""The bug lane and the receipts behind built steps: `ceo.py board` writes the status file's `bugs`, the bug fixes beside
the book, and gives each row of a keyed Map and of the bug lane the commit that built it."""
import re
from datetime import datetime

from ceo_tick import git

def bugged(bugs):  # every round of the bug families wave() found, while a Map is keyed
    return set().union(*(one["kin"] for one in bugs or ()))
def lane(bugs, at):
    """The status file's `bugs`, the bug fixes beside the book, each list by number: `merged` those with a merge on main
    at most 7 days before at (main's committer time, in seconds); of the others neither landed, cut nor swept, `stuck`
    those asking the owner ("waiting") or held, `building` the rest in their state."""
    found = dict(merged=[], building=[], stuck=[])
    for one in bugs:
        row = {k: one[k] for k in ("bug", "number", "title", "state", "merged_at")}
        if one["merged_at"]:
            if at - datetime.fromisoformat(one["merged_at"]).timestamp() <= 604800: found["merged"].append(row)
        elif one["state"] not in ("landed", "cut") and not one["swept"]:
            stuck = one["asks"] or one["state"] == "held"
            found["stuck" if stuck else "building"].append(dict(row, state="waiting") if one["asks"] else row)
    return found
def receipts_of(status, merges, receipts, keyed, repo):
    """status with `commit` on each row of a keyed Map and of the bug lane: the full name of its family's newest
    merge on main, the one whose time is its merged_at and, of merges in the same second, the one history puts last, by wave()'s
    merges and receipts, {said: (time, full name)}; else None."""
    for row in [r for m in status["maps"] if m["intent"] in keyed for s in m["stages"] for r in s["orders"]] + [
            r for rows in (status.get("bugs") or {}).values() for r in rows]:
        tied = sorted({f for s in (merges.get(int(row["number"]), ()) if row["merged_at"] else ()) for at, f in [receipts.get(s, ("", ""))]
                       if at == row["merged_at"] and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", f)})  # children before parents: newest first
        row["commit"] = tied[0] if len(tied) == 1 else git("rev-list", "-n1", "--topo-order", *tied, "--", cwd=repo).stdout.strip() or None if tied else None
    return status
