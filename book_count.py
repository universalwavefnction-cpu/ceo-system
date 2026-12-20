"""Pure per-intent order counting (merged out of planned, and seven-day growth) with git reads kept at the edge."""
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from ceo_base import Refused, git, slugify
from ceo_orders import FILED, order_families, order_groups, source_orders
from ceo_serves import REPLACES, ROUND, base_order, intent_texts, lineage_root, map_plans, serves_of
from tools.score import utc

REVISES = re.compile(r"^Revises: (orders/\S+\.md)[ \t]*\r?$", re.M)
WEEK = 7 * 86400
BUILT_BY = re.compile(r"\S.*? built by (orders/\S+\.md|[0-9]+)")
SIZED = re.compile(r"(?P<words>\S.*?) \((?P<n>[1-9][0-9]{0,2}) orders?\)")


def step_size(words):
    """A Map step's planned size in orders from words ending ` (<n> orders)`, n 1 to 999 in ASCII digits; else None."""
    return int(hit["n"]) if (hit := SIZED.fullmatch(words)) else None


def orders_from_files(files):
    """Order headers and cut markers from one tree's orders/ blob mapping, with no local run records."""
    orders = {}
    for path in sorted(filter(FILED.fullmatch, files)):
        raw = files[path]
        text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else (raw or "")
        header = text.split("\n## ", 1)[0]
        replaces = REPLACES.search(header)
        revises = REVISES.search(header)
        orders[path] = dict(
            replaces=replaces[1] if replaces else "",
            revises=revises[1] if revises else "",
            round=int(m[1]) if (m := ROUND.search(header)) else 1,
            text=text,
            cut=str(Path(path).with_suffix(".cut")) in files,
            merged=False, complete=False, reviewed=False,
        )
    for path, row in orders.items():
        row["round"] = orders[base_order(orders, path)]["round"]
    return orders


def families_of(orders):
    """Connected components across same number, REPLACES and Revises, each with members, merged and live flags."""
    if not orders:
        return []
    attempts = order_families(orders)
    groups = order_groups(orders, ("replaces", "revises"))
    seen, found = set(), []
    for path in sorted(orders):
        if path in seen:
            continue
        members = frozenset(groups[path] & orders.keys())
        seen |= members
        merged = any(bool(orders[p].get("merged")) for p in members)
        subs = {id(attempts[p]): attempts[p] for p in members}.values()
        cut = not merged and all(sub["finished"] and not sub["complete"] for sub in subs)
        found.append(dict(members=members, merged=merged, live=not cut))
    return found


def family_serves(orders, members, served):
    """What intent and step a family serves, from its first order's Serves answer."""
    roots = sorted((p for p in members if lineage_root(orders, p) == p), key=lambda p: (orders[p]["round"], p))
    rest = sorted(members - set(roots), key=lambda p: (orders[p]["round"], p))
    return next((ans for p in (*roots, *rest) if (ans := served.get(p, {})).get("serves") is not None), {})


def built_by(orders, families, words, key, strict):
    """Whether a Map step `<words> built by <order path or number> #key` is credited to a merged order; refused when
    strict and that order is not filed or has not landed (an older tree is read leniently)."""
    if not (hit := BUILT_BY.fullmatch(words)):
        return False
    ref = hit[1]
    named = {p for p in orders if p == ref or Path(p).name.startswith(f"{ref}-")}
    landed = any(f["merged"] for f in families if f["members"] & named)
    if strict and not landed:
        raise Refused(f"#{key} says it is built by `{ref}`, which " + ("has not landed" if named else "names no filed order"))
    return landed


def count_intents(orders, intents, served=None, strict=True):
    """Pure count per intent: {path: {'merged': int, 'planned': int}} from orders and intent Map texts alone."""
    answers = serves_of(orders, intents)["orders"] if served is None else served
    merged = {path: 0 for path in intents}
    planned = {path: 0 for path in intents}
    covered = {path: set() for path in intents}
    serving = {}  # (intent, "#key") -> live families serving that line
    families = families_of(orders)
    for family in families:
        ans = family_serves(orders, family["members"], answers)
        intent = ans.get("intent") if ans.get("serves") in ("line", "on top") else None
        if intent not in intents:
            continue
        if family["merged"]:
            merged[intent] += 1
        if family["live"]:
            planned[intent] += 1
            if line := ans.get("line"):
                covered[intent].add(line)
                serving[intent, line] = serving.get((intent, line), 0) + 1
    for path, text in intents.items():
        for _, pieces in map_plans(text):
            for words, key in pieces:
                if not key or (len(words) > 4 and words[:2] == words[-2:] == "~~"):
                    continue
                if (size := step_size(words)) is not None:  # a sized step plans its size less the families serving it
                    planned[path] += max(0, size - serving.get((path, f"#{key}"), 0))
                elif f"#{key}" not in covered[path]:
                    planned[path] += 1
                    merged[path] += built_by(orders, families, words, key, strict)
    return {path: {"merged": merged[path], "planned": planned[path]} for path in intents}


def _first_commits(repo, main, paths):
    """{path: first-parent commit SHA adding path} on main, immune to git log config."""
    out = git("log", "-z", "--no-show-signature", "--first-parent", "--diff-merges=first-parent", "--root",
              "--no-follow", "--no-renames", "--ignore-submodules=none", "--diff-filter=A",
              "--format=commit %H", "--name-only", main, "--", *sorted(paths), cwd=repo, text=False)
    if out.returncode:
        return {}
    found, sha = {}, ""
    for item in out.stdout.decode(errors="surrogateescape").replace("\0\n", "\0").split("\0"):
        if item.startswith("commit "):
            sha = item[7:].strip()
        elif item and sha:
            found.setdefault(item, sha)
    return found


def within(repo, ref, said):
    """The receipts in said naming a commit ref already holds: one batch names them, one walk finds what ref lacks."""
    said = sorted({s for s in said if isinstance(s, str) and re.fullmatch("[0-9a-fA-F]{4,64}", s)})
    if not said or not ref:
        return set()
    found = git("cat-file", "--batch-check=%(objectname)", cwd=repo, input="".join(f"{s}^{{commit}}\n" for s in said))
    full = {s: f for s, f in zip(said, found.stdout.splitlines()) if re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", f)}
    if found.returncode or not full:
        return set()
    lacks = git("rev-list", "--stdin", cwd=repo, input="".join(f"{f}\n" for f in sorted(set(full.values()))) + f"^{ref}\n")
    return set() if lacks.returncode else {s for s, f in full.items() if f not in set(lacks.stdout.split())}


def legacy_hand(row):
    """Whether a round is settled by a hand marker naming no commit: complete, not picked, no receipt, no merge."""
    return bool(row.get("complete")) and not any(row.get(k) for k in ("picked", "hand", "merged", "landed"))


def held_at(repo, at, paths):
    """The paths whose receipt-less hand marker already existed at the moment at (a Unix time): a marker is dated by
    its mtime, and one that cannot be dated (or a moment unknown) is held at every date, so it moves no count."""
    held = set()
    for path in paths:
        try:
            when = os.lstat(repo / ".ceo" / "landed-by-hand" / slugify(Path(path).stem)).st_mtime
        except (OSError, ValueError):
            when = None
        if at is None or when is None or when <= at:
            held.add(path)
    return held


def commit_time(repo, ref):
    """ref's commit time (a Unix time), or None when git cannot read it."""
    got = git("log", "-1", "--no-show-signature", "--format=%ct", ref, cwd=repo)
    return int(got.stdout.strip()) if got.returncode == 0 and got.stdout.strip().isdigit() else None


def counts(repo, main, wanted, orders_now, served_now, intents_now, now_ts, cache=None):
    """{intent_path: {'merged': int, 'planned': int, 'grew': int, 'grew_at': ISO time or None}} for wanted intents at main
    and 7 days prior; grew_at is the moment grew is counted from (the week's cutoff, or the intent's first commit)."""
    if not wanted:
        return {}
    now_counts = count_intents(orders_now, intents_now, served_now)
    legacy = {p for p, row in orders_now.items() if legacy_hand(row)}
    at_ref = {}

    def planned_at(ref, at):
        """The planned count per intent as it stood at the moment at, main then at ref: ref's tree, the receipts naming
        a commit ref holds, and the receipt-less hand markers already written at that moment."""
        held = held_at(repo, at, legacy) if legacy else set()
        if ref == main and held == legacy:  # main's tree and every hand record already there: today's count
            return {p: c["planned"] for p, c in now_counts.items()}
        if (ref, frozenset(held)) not in at_ref:
            old_intents = intent_texts(repo, source_orders(repo, ref, cache, "intents"))
            old_orders = orders_from_files(source_orders(repo, ref, cache, "orders"))
            inside = within(repo, ref, [orders_now[p].get("landed") for p in old_orders if p in orders_now])
            for path, row in old_orders.items():  # receipts live outside the tree: one family rule at both dates
                if path in orders_now:  # a landing counts at ref only when its receipt names a commit ref holds
                    was, landed = orders_now[path], orders_now[path].get("landed") in inside
                    row.update(merged=bool(was.get("merged")) and landed, reviewed=bool(was.get("reviewed")),
                               complete=bool(was.get("picked")) or bool(was.get("complete")) and (landed or path in held))
            at_ref[ref, frozenset(held)] = {p: c["planned"] for p, c in count_intents(old_orders, old_intents, strict=False).items()}
        return at_ref[ref, frozenset(held)]

    ago, valid_main, cutoff = "", False, max(0, int(now_ts) - WEEK)
    if main:
        got = git("log", "-1", "--first-parent", "--no-show-signature", f"--before=@{cutoff}",
                  "--format=%H", main, cwd=repo)
        valid_main = got.returncode == 0
        ago = got.stdout.strip() if valid_main else ""

    ago_planned = planned_at(ago, cutoff) if ago else {}
    younger = [p for p in wanted if valid_main and p in now_counts and p not in ago_planned]
    added = _first_commits(repo, main, younger) if younger else {}

    out = {}
    for path in wanted:
        if path not in now_counts:
            continue
        cur, since = now_counts[path], None
        if not valid_main:
            before = cur["planned"]
        elif path in ago_planned:
            before, since = ago_planned[path], cutoff
        elif first := added.get(path):
            since = commit_time(repo, first)
            before = planned_at(first, since).get(path, cur["planned"])
            since = since if type(since) is int else None
        else:
            before = cur["planned"]
        out[path] = {"merged": cur["merged"], "planned": cur["planned"], "grew": cur["planned"] - before,
                     "grew_at": None if since is None else datetime.fromtimestamp(since, timezone.utc).isoformat()}
    return out


def attach(repo, status, intents, served, texts=None, rounds=None, cache=None):
    """Attach merged, planned and grew integers, and grew_at, to each intent dict in status['book']['intents']."""
    if not intents:
        return
    at = utc(status.get("time")) or datetime.now(timezone.utc)
    blobs = intent_texts(repo, texts) if texts else {}
    found = counts(repo, status.get("main") or "", [i["intent"] for i in intents],
                   rounds or {}, served or {}, blobs, int(at.timestamp()), cache)
    for item in intents:
        item.update(found.get(item["intent"]) or {
            "merged": 0, "planned": sum(s["state"] != "dropped" for s in item["steps"]), "grew": 0, "grew_at": None,
        })
        if item["planned"] and item["merged"] == item["planned"]:  # every planned family merged; its lines keep theirs
            item["state"] = "built"
