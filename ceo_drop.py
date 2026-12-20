"""Drop an intent on the owner's literal word `delete`: cut every unfinished order family of it, close the intent and
its open book needs in one commit on main, and tag each unmerged local branch of those orders."""
import json
import os
import re
from pathlib import Path

from book import book_rows, book_text, closed_by
from ceo_base import Refused, blob, git, held, now, on, rev, slugify, text_of
from ceo_orders import UNREAD, order_families, plan_snapshot, source_orders
from ceo_records import record_on_main
from ceo_serves import map_plans, serves_lines

INTENT = re.compile(r"intents/[^/]+\.md")
DROP_DONE = re.compile(r"^Dropped by the owner on (\d{4}-\d{2}-\d{2}):")


def intent_orders(intent, text, snapshot, families):
    """Filed orders on base belonging to intent: listed in its Map's plans, naming it in Serves:, and their rounds and revisions."""
    orders, plans, served = snapshot["orders"], snapshot["plans"], snapshot["served"]["orders"]
    listed = set()
    for plan_name, _ in map_plans(text):
        if plan := plans.get(plan_name):
            if plan.get("error") == UNREAD:
                raise Refused(f"`{plan_name}` on main cannot be read")
            listed.update([one["path"] for one in plan["orders"]] or list(plan.get("listed", ())))
    owned = {path for path in listed if path in orders}
    serves_pat = re.compile(rf"^Serves:[ \t]+{re.escape(intent)}(?:[ \t]|$)")
    for path, row in orders.items():
        if (row["replaces"] in listed or row["revises"] in listed
                or served.get(path, {}).get("intent") == intent
                or any(serves_pat.match(line) for line in serves_lines(row["text"]))):
            owned.add(path)
    changed = True
    while changed:
        changed = False
        for path in list(owned):
            for member in families[path]["members"]:
                if member not in owned:
                    owned.add(member)
                    changed = True
            if (older := orders[path]["revises"]) in orders and older not in owned:
                owned.add(older)
                changed = True
        for path, row in orders.items():
            if path not in owned and (row["revises"] in owned or row["replaces"] in owned):
                owned.add(path)
                changed = True
    return owned


def unmerged_targets(repo, slugs, day, base):
    """[(tag, tip)] for each unmerged order/<slug> and order/<slug>-cut-<n> branch of slugs."""
    if not slugs:
        return []
    listed = git("for-each-ref", "--format=%(objectname) %(refname:lstrip=2)", "refs/heads/order/", cwd=repo)
    if listed.returncode:
        raise Refused("local order branches cannot be read")
    slug_set = set(slugs)
    mains = list(dict.fromkeys(ref for ref in (base, "refs/heads/main", "refs/remotes/origin/main") if ref and rev(repo, ref)))
    targets = []
    for line in listed.stdout.splitlines():
        tip, _, name = line.partition(" ")
        if not tip or not name.startswith("order/"):
            continue
        rest = name[6:]
        if rest not in slug_set and not ((hit := re.fullmatch(r"(.+)-cut-[0-9]+", rest)) and hit[1] in slug_set):
            continue
        if mains and on(repo, tip, *mains):
            continue
        targets.append((f"dropped/{day}/{rest}", tip))
    return targets


def existing_tags(repo):
    """Set of refs/tags/... refnames currently held in repo."""
    listed = git("for-each-ref", "--format=%(refname)", "refs/tags/", cwd=repo)
    if listed.returncode:
        raise Refused("existing tags cannot be read")
    return set(listed.stdout.splitlines())


def check_tag_targets(repo, targets, live_slugs, day):
    """Refuse before recording when an existing tag blocks creating any absent drop tag."""
    if not targets and not live_slugs:
        return
    tags = existing_tags(repo)
    for tag, _ in targets:
        ref = f"refs/tags/{tag}"
        if ref in tags:
            continue
        if blocker := next((one for one in sorted(tags) if ref.startswith(one + "/") or one.startswith(ref + "/")), ""):
            raise Refused(f"existing tag `{blocker[10:]}` blocks creating `{tag}`")
        if git("check-ref-format", ref, cwd=repo).returncode:
            raise Refused(f"cannot create tag `{tag}`: invalid ref name")
    if live_slugs:
        for blocker in ("refs/tags/dropped", f"refs/tags/dropped/{day}"):
            if blocker in tags:
                raise Refused(f"existing tag `{blocker[10:]}` blocks creating `dropped/{day}/{live_slugs[0]}-cut-1`")


def tag_unmerged(repo, slugs, day, base):
    """Tag the tip of each unmerged order/<slug> and order/<slug>-cut-<n> branch as dropped/<day>/<suffix>,
    never moving an existing tag. Return (created, why): the newly created tag names, and why a tag Git would
    not write now (a ref lock another git holds) waits for the tick's retag_drops(), or ""."""
    targets = unmerged_targets(repo, slugs, day, base)
    if not targets:
        return [], ""
    tags = existing_tags(repo)
    created, why = [], ""
    for tag, tip in targets:
        ref = f"refs/tags/{tag}"
        if ref in tags:
            continue
        done = git("update-ref", ref, tip, "", cwd=repo)
        if done.returncode == 0:
            created.append(tag)
            tags.add(ref)
        elif git("rev-parse", "-q", "--verify", ref, cwd=repo).returncode != 0 and not why:
            why = f"tag `{tag}` waits for the next tick: {' '.join(done.stderr.split())}"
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
    mains = [ref for ref in ("refs/heads/main", "refs/remotes/origin/main") if rev(repo, ref)]
    tagged = {ref.split("/", 4)[-1] for ref in existing_tags(repo) if ref.count("/") >= 4 and ref.startswith("refs/tags/dropped/")} if branches else set()
    todo = [(branch, tip) for branch in branches if branch.startswith("order/") and branch[6:] not in tagged
            and (tip := rev(repo, f"refs/heads/{branch}")) and not (mains and on(repo, tip, *mains))]
    if not todo or not (day := drop_day(repo, order_path)):  # the drop's day, read only when a branch waits for it
        return [], ""
    created, why = [], ""
    for branch, tip in todo:
        tag = f"dropped/{day}/{branch[6:]}"
        ref = f"refs/tags/{tag}"
        done = git("update-ref", ref, tip, "", cwd=repo)
        if done.returncode == 0:
            created.append(tag)
        elif git("rev-parse", "-q", "--verify", ref, cwd=repo).returncode != 0 and not why:
            why = f"tag `{tag}` could not be made: {' '.join(done.stderr.split())}"
    return created, why


def retag_drops(repo):
    """In a tick pass, the dated tag of each unmerged branch of an order an intent drop cut that a drop, or the
    recovery of its run, could not write (another git held a ref lock): made now. Return a sentence on each made."""
    cuts = [cut for cut in sorted((repo / "orders").glob("*.cut")) if text_of(cut).strip() == "dropped by the owner"]
    listed = git("for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads/order/", cwd=repo).stdout.split() if cuts else []
    said = []
    for cut in cuts:
        slug = slugify(cut.stem)
        branches = [name for name in listed if name == f"order/{slug}" or re.fullmatch(rf"order/{re.escape(slug)}-cut-[0-9]+", name)]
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
        intents_ls = git("ls-tree", "-rz", "--name-only", base, "--", "intents", cwd=repo, text=False)
        if intents_ls.returncode:
            raise Refused("intents on main cannot be read")
        intent_entries = set(os.fsdecode(intents_ls.stdout).split("\0"))
        intent_blobs = source_orders(repo, base, cache, "intents")
        if intent not in intent_blobs or intent_blobs[intent] is None:
            raise Refused(f"{intent} is not on main")
        done_path = f"{intent[:-3]}.closed"
        if done_path in intent_entries:
            raise Refused(f"{intent} is already closed")
        if any(entry.startswith(done_path + "/") for entry in intent_entries):
            raise Refused(f"{done_path} already exists on main as a folder")
        orders_ls = git("ls-tree", "-rz", "--name-only", base, "--", "orders", cwd=repo, text=False)
        if orders_ls.returncode:
            raise Refused("orders on main cannot be read")
        order_entries = set(os.fsdecode(orders_ls.stdout).split("\0"))
        snapshot = plan_snapshot(repo, base, cache, disk=False, home=rev(repo, "refs/heads/main"))
        orders = snapshot["orders"]
        families = order_families(orders)
        intent_text = intent_blobs[intent].decode("utf-8", errors="replace")
        owned = intent_orders(intent, intent_text, snapshot, families)
        by_latest = {families[path]["latest"]: families[path] for path in sorted(owned)}
        unfinished = [fam for fam in by_latest.values() if not fam["finished"]]
        n_cut = len(unfinished)
        n_merged = sum(1 for fam in by_latest.values() if any(orders[p]["merged"] for p in fam["members"]))
        files = {}
        slugs = []
        live_slugs = []
        for fam in unfinished:
            for member in sorted(fam["members"]):
                slug = slugify(Path(member).stem)
                slugs.append(slug)
                if orders[member]["phase"] == "running" or held(repo / ".ceo" / "locks" / f"{slug}.run"):
                    live_slugs.append(slug)
                if not orders[member]["cut"]:
                    cut_path = f"{member[:-3]}.cut"
                    if cut_path in order_entries or any(entry.startswith(cut_path + "/") for entry in order_entries):
                        raise Refused(f"{cut_path} already exists on main as a non-file")
                    files[cut_path] = "dropped by the owner\n"
        unique_slugs = sorted(set(slugs))
        check_tag_targets(repo, unmerged_targets(repo, unique_slugs, day, base), sorted(set(live_slugs)), day)
        files[done_path] = f"Dropped by the owner on {day}: {n_cut} orders cut, {n_merged} merged before\n"
        old_book = book_text(repo, base)
        rows = book_rows(repo, base, old_book)
        shut = {row["done"] for row in rows if "done" in row}
        open_needs = [row for row in rows if "need" in row and row["id"] not in shut]
        by_close = closed_by(repo, base, {row["id"] for row in open_needs if "intent" not in row}, rows)
        mine_needs = list(dict.fromkeys(
            row["id"] for row in open_needs if (row.get("intent") or by_close.get(row["id"])) == intent
        ))
        if mine_needs:
            done_rows = "".join(json.dumps({"done": nid, "at": at, "main": base}, ensure_ascii=False) + "\n"
                                for nid in mine_needs)
            files["book.jsonl"] = old_book + "\n" * (old_book[-1:] not in ("", "\n")) + done_rows
        return files, f"Drop {intent}: {n_cut} orders cut, {n_merged} merged before", (
            base, unique_slugs, n_cut, n_merged, len(mine_needs))

    base, slugs, n_cut, n_merged, n_needs = record_on_main(repo, f"the drop of {intent}", change)
    if cut is not None:
        cut.extend(slugs)
    tagged, waits = tag_unmerged(repo, slugs, day, base)
    parts = [f"{n_cut} orders cut", f"{n_merged} merged before"]
    if n_needs:
        parts.append(f"{n_needs} need{'s' * (n_needs != 1)} done")
    if tagged:
        parts.append(f"{len(tagged)} branch{'es' * (len(tagged) != 1)} tagged")
    if waits:
        parts.append(waits)
    return f"dropped {intent}: {', '.join(parts)}"
