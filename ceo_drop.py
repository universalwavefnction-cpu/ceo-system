"""Drop an intent on the owner's literal word `delete`: cut every unfinished order family of it, close the intent and
its open book needs in one commit on main, and tag each unmerged local branch of those orders."""
import os
import re
from pathlib import Path

from book import INTENT, book_rows, book_text, closed_by, open_needs, with_rows
from ceo_base import Refused, blob, git, held, now, on, rev, slugify, text_of
from ceo_orders import UNREAD, order_families, order_groups, plan_snapshot, source_orders
from ceo_records import record_on_main
from ceo_serves import map_plans, serves_lines

DROP_DONE = re.compile(r"^Dropped by the owner on (\d{4}-\d{2}-\d{2}):")


def intent_orders(intent, text, snapshot):
    """Filed orders on base belonging to intent: listed in its Map's plans, naming it in Serves:, and their rounds and revisions."""
    orders, plans, served = snapshot["orders"], snapshot["plans"], snapshot["served"]["orders"]
    listed = set()
    for plan_name, _ in map_plans(text):
        if plan := plans.get(plan_name):
            if plan.get("error") == UNREAD:
                raise Refused(f"`{plan_name}` on main cannot be read")
            listed.update([one["path"] for one in plan["orders"]] or list(plan.get("listed", ())))
    serves_pat = re.compile(rf"^Serves:[ \t]+{re.escape(intent)}(?:[ \t]|$)")
    for path, row in orders.items():
        if (served.get(path, {}).get("intent") == intent
                or any(serves_pat.match(line) for line in serves_lines(row["text"]))):
            listed.add(path)
    # A listed order that is not filed still brings the orders that replace or revise it; two revisions of one that
    # is neither filed nor listed stay apart, so that a drop never cuts the other intent's.
    known = orders.keys() | listed
    linked = {path: {**row, "revises": row["revises"] if row["revises"] in known else ""} for path, row in orders.items()}
    groups = order_groups(linked, ("replaces", "revises"))
    return orders.keys() & set().union(*(groups.get(path, ()) for path in listed))


def tree_paths(repo, base, folder):
    """Every path under folder in base; refuses when Git cannot list them."""
    listed = git("ls-tree", "-rz", "--name-only", base, "--", folder, cwd=repo, text=False)
    if listed.returncode:
        raise Refused(f"{folder} on main cannot be read")
    return set(os.fsdecode(listed.stdout).split("\0"))


def refs_under(repo, prefix, what):
    """Each full refname under prefix in repo, sorted; refuses, naming what, when Git cannot list them."""
    listed = git("for-each-ref", "--format=%(refname)", prefix, cwd=repo)
    if listed.returncode:
        raise Refused(f"{what} cannot be read")
    return listed.stdout.splitlines()


def order_branches(repo, slugs):
    """{slug: its local branches, order/<slug> and each order/<slug>-cut-<n>} for each of slugs."""
    found = {slug: [] for slug in slugs}
    for ref in refs_under(repo, "refs/heads/order/", "local order branches"):
        rest = ref.removeprefix("refs/heads/order/")
        for slug in found.keys() & {rest, re.sub(r"-cut-[0-9]+$", "", rest)}:
            found[slug].append(f"order/{rest}")
    return found


def unmerged(repo, branches, *base):
    """[(branch, tip)] of the local branches whose tip is on no main: here, origin's as last fetched, or base."""
    mains = [ref for ref in (*base, "refs/heads/main", "refs/remotes/origin/main") if rev(repo, ref)]
    return [(branch, tip) for branch in branches
            if (tip := rev(repo, f"refs/heads/{branch}")) and not (mains and on(repo, tip, *mains))]


def unmerged_targets(repo, slugs, day, base):
    """[(tag, tip)] for each unmerged order/<slug> and order/<slug>-cut-<n> branch of slugs."""
    branches = sorted({branch for own in order_branches(repo, slugs).values() for branch in own})
    return [(f"dropped/{day}/{branch[6:]}", tip) for branch, tip in unmerged(repo, branches, base)]


def check_tag_targets(repo, targets, live_slugs, day):
    """Refuse before recording when an existing tag blocks creating any absent drop tag."""
    if not targets and not live_slugs:
        return
    tags = refs_under(repo, "refs/tags/", "existing tags")
    for tag, _ in targets:
        ref = f"refs/tags/{tag}"
        if ref in tags:
            continue
        if blocker := next((one for one in tags if ref.startswith(one + "/") or one.startswith(ref + "/")), ""):
            raise Refused(f"existing tag `{blocker[10:]}` blocks creating `{tag}`")
        if git("check-ref-format", ref, cwd=repo).returncode:
            raise Refused(f"cannot create tag `{tag}`: invalid ref name")
    if live_slugs:
        for blocker in ("refs/tags/dropped", f"refs/tags/dropped/{day}"):
            if blocker in tags:
                raise Refused(f"existing tag `{blocker[10:]}` blocks creating `dropped/{day}/{live_slugs[0]}-cut-1`")


def write_tags(repo, targets, failed):
    """Write each (tag, tip) of targets, never moving an existing tag. Return (created, why): the newly created tag
    names, and why a tag Git would not write now (a ref lock another git holds) is absent, told as failed, or ""."""
    created, why = [], ""
    for tag, tip in targets:
        ref = f"refs/tags/{tag}"
        done = git("update-ref", ref, tip, "", cwd=repo)
        if done.returncode == 0:
            created.append(tag)
        elif git("rev-parse", "-q", "--verify", ref, cwd=repo).returncode != 0 and not why:
            why = f"tag `{tag}` {failed}: {' '.join(done.stderr.split())}"
    return created, why


def drop_day(repo, order_path):
    """The YYYY-MM-DD date of the intent drop that cut order_path on origin/main or main, or None."""
    if not order_path or not order_path.endswith(".md"):
        return None
    cut_path = f"{order_path[:-3]}.cut"
    for ref in ("refs/remotes/origin/main", "refs/heads/main"):
        if not rev(repo, ref) or blob(repo, ref, cut_path).strip() != "dropped by the owner":
            continue
        found = git("log", "-1", "--diff-filter=A", "--format=%H", ref, "--", cut_path, cwd=repo)
        commit = found.stdout.strip() if found.returncode == 0 else ""
        if not commit:
            continue
        added = git("diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "-z", "--diff-filter=A",
                    commit, "--", "intents", cwd=repo, text=False)
        if added.returncode:
            continue
        for path in filter(None, os.fsdecode(added.stdout).split("\0")):
            if path.endswith(".closed") and (hit := DROP_DONE.match(blob(repo, commit, path))):
                return hit[1]
    return None


def tag_dropped_cuts(repo, order_path, branches):
    """When order_path was cut by an intent drop, tag each unmerged saved order/<rest> branch as
    dropped/<day>/<rest>, never moving an existing tag. Return (created, why) where why is "" when every
    absent tag is written. A branch that already has a dropped/<any day>/<rest> tag is left as it is."""
    tags = refs_under(repo, "refs/tags/dropped/", "existing tags") if branches else []
    tagged = {ref.split("/", 4)[-1] for ref in tags if ref.count("/") >= 4}
    todo = unmerged(repo, [name for name in branches if name.startswith("order/") and name[6:] not in tagged])
    if not todo or not (day := drop_day(repo, order_path)):  # the drop's day, read only when a branch waits for it
        return [], ""
    return write_tags(repo, [(f"dropped/{day}/{branch[6:]}", tip) for branch, tip in todo], "could not be made")


def retag_drops(repo):
    """In a tick pass, the dated tag of each unmerged branch of an order an intent drop cut that a drop, or the
    recovery of its run, could not write (another git held a ref lock): made now. Return a sentence on each made."""
    cuts = [cut for cut in sorted((repo / "orders").glob("*.cut")) if text_of(cut).strip() == "dropped by the owner"]
    listed = order_branches(repo, [slugify(cut.stem) for cut in cuts]) if cuts else {}
    said = []
    for cut in cuts:
        branches = listed[slugify(cut.stem)]
        created, why = tag_dropped_cuts(repo, f"orders/{cut.stem}.md", branches) if branches else ([], "")
        said += [f"tagged {tag}, the work of an order an intent drop cut" for tag in created]
        said += [f"not tagged yet: {why}"] if why else []
    return said


def drop(repo, intent, word, cut=None):
    """`ceo.py drop intents/<name>.md --word delete`: cut every unfinished order family of intent, close intent and
    its open book needs in one commit on main, tag unmerged branches, and return one sentence of what was done.
    cut, a list when given, gets the slug of every order the drop cut, its running builds' among them."""
    if word != "delete":
        raise Refused("dropping an intent requires --word delete")
    if not INTENT.fullmatch(intent):
        raise Refused(f"{intent} is not an intent path `intents/<name>.md`")
    at = now()
    day = at[:10]

    def change(base):
        cache = {}
        intent_entries = tree_paths(repo, base, "intents")
        intent_blob = source_orders(repo, base, cache, "intents").get(intent)
        if intent_blob is None:
            raise Refused(f"{intent} is not on main")
        done_path = f"{intent[:-3]}.closed"
        if done_path in intent_entries:
            raise Refused(f"{intent} is already closed")
        if any(entry.startswith(done_path + "/") for entry in intent_entries):
            raise Refused(f"{done_path} already exists on main as a folder")
        order_entries = tree_paths(repo, base, "orders")
        snapshot = plan_snapshot(repo, base, cache, disk=False, home=rev(repo, "refs/heads/main"))
        orders = snapshot["orders"]
        families = order_families(orders)
        owned = intent_orders(intent, intent_blob.decode("utf-8", errors="replace"), snapshot)
        by_latest = {families[path]["latest"]: families[path] for path in sorted(owned)}
        unfinished = [fam for fam in by_latest.values() if not fam["finished"]]
        n_cut = len(unfinished)
        n_merged = sum(1 for fam in by_latest.values() if any(orders[p]["merged"] for p in fam["members"]))
        files = {}
        slugs, live_slugs = set(), set()
        for fam in unfinished:
            for member in sorted(fam["members"]):
                slug = slugify(Path(member).stem)
                slugs.add(slug)
                if orders[member]["phase"] == "running" or held(repo / ".ceo" / "locks" / f"{slug}.run"):
                    live_slugs.add(slug)
                if not orders[member]["cut"]:
                    cut_path = f"{member[:-3]}.cut"
                    if cut_path in order_entries or any(entry.startswith(cut_path + "/") for entry in order_entries):
                        raise Refused(f"{cut_path} already exists on main as a non-file")
                    files[cut_path] = "dropped by the owner\n"
        check_tag_targets(repo, unmerged_targets(repo, slugs, day, base), sorted(live_slugs), day)
        files[done_path] = f"Dropped by the owner on {day}: {n_cut} orders cut, {n_merged} merged before\n"
        old_book = book_text(repo, base)
        rows = book_rows(repo, base, old_book)
        waiting, _ = open_needs(rows)
        by_close = closed_by(repo, base, {row["id"] for row in waiting if "intent" not in row}, rows)
        mine_needs = list(dict.fromkeys(
            row["id"] for row in waiting if (row.get("intent") or by_close.get(row["id"])) == intent
        ))
        if mine_needs:
            files["book.jsonl"] = with_rows(old_book, [{"done": nid, "at": at, "main": base} for nid in mine_needs])
        return files, f"Drop {intent}: {n_cut} orders cut, {n_merged} merged before", (
            base, sorted(slugs), n_cut, n_merged, len(mine_needs))

    base, slugs, n_cut, n_merged, n_needs = record_on_main(repo, f"the drop of {intent}", change)
    if cut is not None:
        cut.extend(slugs)
    tagged, waits = write_tags(repo, unmerged_targets(repo, slugs, day, base), "waits for the next tick")
    parts = [f"{n_cut} orders cut", f"{n_merged} merged before"]
    if n_needs:
        parts.append(f"{n_needs} need{'s' * (n_needs != 1)} done")
    if tagged:
        parts.append(f"{len(tagged)} branch{'es' * (len(tagged) != 1)} tagged")
    if waits:
        parts.append(waits)
    return f"dropped {intent}: {', '.join(parts)}"
