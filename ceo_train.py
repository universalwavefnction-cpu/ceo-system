from ceo_door import *  # The merge lane: approved pieces travel together, up to TRAIN in one check; a red one splits in halves.
TRAIN = 10  # the most pieces one check holds
SUITE = ".ceo/suite.lock"  # held by a door's check, and by each run of the night's: never two full suites at once
# The check's own machinery, by file name: a piece changing one rides alone; changed only by order, which rides alone.
ALONE = ("gate.sh", "oversize.txt", "ceo_door.py", "ceo_train.py", "ceo_stage.py", "test_door.py", "test_tick.py", "test_ceo.py")
def door(args):
    """Settle each eligible run's merged pull request; check the open ones, oldest review first, in one train."""
    repo = toplevel()
    lock = claim(repo / ".ceo" / "locks" / "door.lock")  # also held by each git and gh it starts
    if lock is None: raise Refused("the door of this repository is at work already")
    sign(lock)
    if origin(repo) is None: raise Refused("the repository has no origin, where pull requests merge")
    signal.signal(signal.SIGTERM, on_sigterm)
    waiting = []
    for slug, result in door_runs(repo):
        pr = landed(repo, result, lock) or server(repo, result["pr"], lock)
        if pr.get("state") == "OPEN": waiting.append((slug, result))
        elif pr.get("state") == "MERGED": clear(repo, slug, result, pr, lock)
        elif pr.get("state"): attention(repo, slug, result, f"its pull request #{result['pr']} was closed unmerged")
    return couple(repo, waiting, lock, check_clock(repo, args.timeout)) if waiting else 0
def couple(repo, runs, lock, timeout):
    """One check (Couple, blueprint/Work.tla): the oldest piece alone if it rides alone, else it and the pieces after it that
    do not, at most TRAIN; red, its first half now and its second next (Split), so a bad piece is found alone at last."""
    if not main_fetched(repo, lock): return later(runs[0][1], "origin's main, where a cut may stand, could not be fetched")
    main, cache = "refs/remotes/origin/main", {}  # each check, a red one's halves too, read as order_active(repo, slug, main, for_merge=True) and
    reads = [(orders, order_families(orders)) for orders in (order_snapshot(repo), order_snapshot(repo, main, cache))]  # a cut file on main or in the folder, its order there or not
    runs = [(slug, result) for slug, result in runs for order in [result.get("order") or f"orders/{slug}.md"] for cut in [str(Path(order).with_suffix(".cut"))]  # the record's file: its slug may not spell it
            if cut not in source_orders(repo, main, cache) and not (repo / cut).exists() and all(round_active(*read, order, for_merge=True) for read in reads)]
    solo, waits = {slug: alone(repo, slug, result, lock) for slug, result in runs}, {slug for slug, result in runs if not carried_landed(repo, result, "refs/remotes/origin/main", (lock,))}
    def behind(slug, result):  # it, then right behind it each piece built on its head that may ride with others (Rides)
        return [(slug, result), *(piece for one, found in runs if one in waits and not solo[one] and (found["carries"].get("slug"),
                found["carries"].get("head")) == (slug, result["head"]) for piece in behind(one, found))]
    leaders = [run for run in runs if run[0] not in waits]  # a piece carrying a head not on main leads none
    if not leaders: return 0
    train = leaders[:1] if solo[leaders[0][0]] else [piece for run in [run for run in leaders if not solo[run[0]]][:TRAIN] for piece in behind(*run)]
    while len(train) > TRAIN:  # full: the youngest other piece waits, else the youngest dependent; never one without its parent
        riding = {found["carries"]["slug"] for one, found in train if one in waits}
        train.remove(next((run for run in reversed(train) if run[0] not in waits | riding), train[-1]))
    with recording(repo, SUITE):  # waited for before any check's clock starts; free again before a red one's halves
        code = merge(repo, *train[0], lock, timeout, riders=train[1:])
    if not isinstance(code, tuple): return code
    code, held = code  # RED and the pieces its check held: a rider that could not join waits for a later door
    half = len(held) // 2
    return max(couple(repo, held[:half], lock, timeout) or 0, couple(repo, held[half:], lock, timeout) or 0)
def alone(repo, slug, result, lock):
    """Whether a piece rides alone: it holds a red at the door (its retry a check of its own), or its changes touch ALONE or cannot be read."""
    changed = git("diff", "--name-only", "--no-renames", f"refs/remotes/origin/main...{result['head']}", cwd=repo, pass_fds=(lock,))
    return bool(result.get("door_failures")) or changed.returncode != 0 or not set(ALONE).isdisjoint(changed.stdout.splitlines())
def carried_landed(repo, result, main, keep=()):
    """Whether a piece is ordinary: it carries no head of another's work, or the head it carries is on main."""
    carried = result.get("carries") or {}
    return not carried or not git("merge-base", "--is-ancestor", str(carried.get("head")), main, cwd=repo, pass_fds=keep).returncode
def rebuild_moves(repo, cache=None):
    """Each unmerged run of an active filed family built on a head that will not land, as the order family of the run it
    carries ended without it (parent_reading(): cut, or merged without it), below round_cap: its next round, filed once
    on main (routines/rebuild.md). At the cap, the CEO's path; while that family is open, the CEO's next word decides."""
    runs = {path.parent.name: found for path in sorted((repo / ".ceo" / "runs").glob("*/result.json"))
            if (found := read_json(path)).get("carries") and found.get("order") and not found.get("merged")}
    if not (runs and (reading := parent_reading(repo))): return  # none carries, or origin's main is unread: the next pass
    source, cap = rev(repo, "refs/remotes/origin/main") or rev(repo, "refs/heads/main"), settings(repo).get("round_cap", 3)
    for slug, found in runs.items():
        orders, carried = order_snapshot(repo, source, cache), found["carries"]
        if reading(carried.get("order"), carried.get("head"))[0] not in ("merged", "cut") or found["order"] not in orders or type(cap) is not int or not order_active(repo, slug, source, cache=cache): continue
        if orders[found["order"]]["round"] >= cap:  # the CEO's path: a yes it holds is spent, so it stalls, never queues
            if ceo_merge_pending(found) or not found.get("attention"): attention(repo, slug, found, f"the work it carries, {carried.get('order')}'s, will not land, and it is at round_cap")
            continue
        with contextlib.suppress(Refused):  # the next pass tries again
            record_on_main(repo, f"the rebuild of {slug}", rebuilding(repo, found, orders[found["order"]]))
def rebuilding(repo, found, row):
    """A change for record_on_main(): the next round of found's order, built again on a base of its own, never on the
    head it carried (routines/rebuild.md), its done-when the order's own block, filed."""
    def change(base):
        order, number, next_ = found["order"], Path(found["order"]).name.split("-", 1)[0], row["round"] + 1
        new = f"orders/{number}-round-{next_}.md"
        if blob(repo, base, new) or parent_reading(repo, base=base)(*map(found["carries"].get, ("order", "head")))[0] not in ("merged", "cut"): return None  # filed before, or its parent, read again on the main it is filed on, has a live round or landed what it carries
        title, block, worker = parse_order(row["text"])
        fills = {"title": re.sub(r": round [0-9]+, built again$", "", title), "number": number, "round": str(next_),
                 "order": order, "head": found["head"], "carried": found["carries"].get("head"), "parent": found["carries"].get("order"),
                 "worker": f"\n## Worker\n{worker}\n" if worker else "", "block": block.rstrip("\n")}
        made = re.sub(r"<([a-z]+)>", lambda m: fills.get(m[1], m[0]), blob(repo, base, "routines/rebuild.md")
                      or (KERNEL.parent / "routines" / "rebuild.md").read_text(encoding="utf-8"))
        return {new: made}, f"{order}: built again as {new}", parse_order(made) and new
    return change
