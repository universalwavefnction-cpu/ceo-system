"""Pure per-intent order counting (merged out of planned, and seven-day growth) with git reads kept at the edge."""
import functools, re
from collections import Counter

from ceo_base import Path, Refused, datetime, git, timezone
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


def _ended(one, steps):
    """Whether each step of one is keyed and built or dropped, and no order of it is under way."""
    return bool(steps and all(p["key"] for s in one["stages"] for p in s.get("pieces", ())) and all(s["state"] in ("built", "dropped") for s in steps)
                and not any(r["state"] in ("building", "in review", "queued") for s in one["stages"] for r in s["orders"]))


def orders_from_files(files):
    """Order headers and cut markers from one tree's orders/ blob mapping, with no local run records."""
    orders = {}
    for path in sorted(filter(FILED.fullmatch, files)):
        raw = files[path]
        text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else (raw or "")
        header = text.split("\n## ", 1)[0]
        named = lambda rule: found[1] if (found := rule.search(header)) else ""
        orders[path] = dict(
            replaces=named(REPLACES),
            revises=named(REVISES),
            round=int(named(ROUND) or 1),
            text=text,
            cut=str(Path(path).with_suffix(".cut")) in files,
            merged=False, complete=False, reviewed=False,
        )
    for path, row in orders.items():
        row["round"] = orders[base_order(orders, path)]["round"]
    return orders


def families_of(orders):
    """Connected components across same number, REPLACES and Revises, each with members, merged and live flags."""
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


def unticked(intents, served):
    """The orders that finish a step the book draws neither built nor dropped: the merge of such a family counts for nothing yet."""
    steps = {(i["intent"], s.get("key")) for i in intents for s in i.get("steps", ()) if s["state"] not in ("built", "dropped")}
    return {p for p, ans in served.items() if ans.get("ends") == "finishes" and (ans.get("intent"), ans.get("line")) in steps}


def count_intents(orders, intents, served=None, strict=True, waits=frozenset()):
    """Pure count per intent: {path: {'merged': int, 'planned': int}} from orders and intent Map texts alone; waits: unticked()'s."""
    answers = serves_of(orders, intents)["orders"] if served is None else served
    counted = {path: {"merged": 0, "planned": 0} for path in intents}
    serving = Counter()  # (intent, "#key") -> live families serving that line
    families = families_of(orders)
    for family in families:
        ans = family_serves(orders, family["members"], answers)
        intent = ans.get("intent") if ans.get("serves") in ("line", "on top") else None
        if intent not in intents:
            continue
        counted[intent]["merged"] += family["merged"] and not family["members"] & waits
        if family["live"]:
            counted[intent]["planned"] += 1
            serving[intent, ans.get("line")] += 1
    for path, text in intents.items():
        for _, pieces in map_plans(text):
            for words, key in pieces:
                if not key or (len(words) > 4 and words[:2] == words[-2:] == "~~"):
                    continue
                if (size := step_size(words)) is not None:  # a sized step plans its size less the families serving it
                    counted[path]["planned"] += max(0, size - serving[path, f"#{key}"])
                elif not serving[path, f"#{key}"]:
                    counted[path]["planned"] += 1
                    counted[path]["merged"] += built_by(orders, families, words, key, strict)
    return counted


def _first_commits(repo, main, paths):
    """{path: [SHA, Unix time as git writes it] of the first-parent commit adding path} on main, immune to git log config."""
    out = git("log", "-z", "--no-show-signature", "--first-parent", "--diff-merges=first-parent", "--root",
              "--no-follow", "--no-renames", "--ignore-submodules=none", "--diff-filter=A",
              "--format=commit %H %ct", "--name-only", main, "--", *sorted(paths), cwd=repo, text=False)
    if out.returncode:
        return {}
    found, added = {}, None
    for item in out.stdout.decode(errors="surrogateescape").replace("\0\n", "\0").split("\0"):
        if item.startswith("commit "):
            added = item.split()[1:]
        elif item and added:
            found.setdefault(item, added)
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


def has_runs(repo):
    """Whether repo holds any local run record, a run's result or the receipt a sweep keeps of it; a clone without them
    cannot tell a landing, so reads "built by" leniently."""
    ceo = Path(repo) / ".ceo"
    try:
        return any(ceo.glob("runs/*/result.json")) or any(path.is_file() for path in ceo.glob("swept/*"))
    except OSError:
        return False


def counts(repo, main, wanted, orders_now, served_now, intents_now, now_ts, cache=None, waits=frozenset()):
    """{intent_path: {'merged': int, 'planned': int, 'grew': int, 'grew_at': ISO time or None}} for wanted intents at main
    and 7 days prior; grew_at is the moment grew is counted from (the week's cutoff, or the intent's first commit)."""
    now_counts = count_intents(orders_now, intents_now, served_now, strict=has_runs(repo), waits=waits)

    @functools.cache
    def planned_at(ref):
        """The planned count per intent at ref, a commit of main: its tree, and the receipts naming a commit it holds; a
        hand marker that names none has no date, so it is held at every one and moves no count."""
        if ref == main:  # main's tree and every landing already there: today's count
            return {p: c["planned"] for p, c in now_counts.items()}
        old_intents = intent_texts(repo, source_orders(repo, ref, cache, "intents"))
        old_orders = orders_from_files(source_orders(repo, ref, cache, "orders"))
        inside = within(repo, ref, [orders_now[p].get("landed") for p in old_orders if p in orders_now])
        for path in old_orders.keys() & orders_now.keys():  # receipts live outside the tree: one family rule at both dates
            was, landed = orders_now[path], orders_now[path].get("landed") in inside
            old_orders[path].update(merged=bool(was.get("merged")) and landed, reviewed=bool(was.get("reviewed")),
                                    complete=bool(was.get("picked") or was.get("complete") and (landed or not was.get("merged"))))
        return {p: c["planned"] for p, c in count_intents(old_orders, old_intents, strict=False).items()}

    ago_planned, added, cutoff = {}, {}, max(0, int(now_ts) - WEEK)
    got = git("log", "-1", "--first-parent", "--no-show-signature", f"--before=@{cutoff}", "--format=%H", main, cwd=repo) if main else None
    if got and got.returncode == 0:
        ago_planned = planned_at(got.stdout.strip()) if got.stdout.strip() else {}
        younger = [p for p in wanted if p in now_counts and p not in ago_planned]
        added = _first_commits(repo, main, younger) if younger else {}

    out = {}
    for path in (p for p in wanted if p in now_counts):
        cur = now_counts[path]
        before, since = cur["planned"], None
        if path in ago_planned:
            before, since = ago_planned[path], cutoff
        elif path in added:
            first, since = added[path][0], int(added[path][1])
            before = planned_at(first).get(path, before)
        out[path] = {**cur, "grew": cur["planned"] - before,
                     "grew_at": None if since is None else datetime.fromtimestamp(since, timezone.utc).isoformat()}
    return out


def attach(repo, status, intents, served, texts=None, rounds=None, cache=None):
    """Attach merged, planned and grew integers, and grew_at, to each intent dict in status['book']['intents']."""
    if not intents:
        return
    at = utc(status.get("time")) or datetime.now(timezone.utc)
    found = counts(repo, status.get("main") or "", [i["intent"] for i in intents],
                   rounds or {}, served or {}, intent_texts(repo, texts or {}), int(at.timestamp()), cache, unticked(intents, served or {}))
    for item in intents:
        item.update(found.get(item["intent"]) or {
            "merged": 0, "planned": sum(s["state"] != "dropped" for s in item["steps"]), "grew": 0, "grew_at": None,
        })
        if item["planned"] and item["merged"] == item["planned"]:  # every planned family merged; its lines keep theirs
            item["state"] = "built"
