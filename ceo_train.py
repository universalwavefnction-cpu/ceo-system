from ceo_door import *  # The merge lane: approved pieces travel together, up to TRAIN in one check; a red one splits in halves.
from ceo_scope import NON_LF, bash_quote, check_carried, scope_block, scope_command
TRAIN = 10  # the most pieces one check holds
SUITE = "suite.lock"  # in $CEO_HOME: held by a door's check and by each run of a night's: never two full suites on one host
FIX_SINCE = datetime(2026, 10, 25, tzinfo=timezone.utc)  # older failed reviews keep the CEO's path: no first-pass burst
# The check's own machinery, by file name: a piece changing one rides alone; changed only by order, which rides alone.
ALONE = ("gate.sh", "oversize.txt", "ceo_door.py", "ceo_recheck.py", "ceo_refusal.py", "ceo_train.py", "ceo_stage.py", "test_door.py", "test_door_refusal.py", "test_tick.py", "test_ceo.py")
def door(args):
    """Settle each eligible run's merged pull request; check the open ones, oldest review first, in one train."""
    repo = toplevel()
    lock = claim(repo / ".ceo" / "locks" / "door.lock")  # also held by each git and gh it starts
    if lock is None: raise Refused("the door of this repository is at work already")
    sign(lock)
    if origin(repo) is None: raise Refused("the repository has no origin, where pull requests merge")
    signal.signal(signal.SIGTERM, on_sigterm)
    if ceo_red.any_parked(repo): main_fetched(repo, lock)  # a parked piece is passed by only on main as it is now
    waiting = []
    for slug, result in door_runs(repo):
        result = rearm(repo, slug, result) if again(repo, result) else result  # main moved since its red: taken again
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
    with recording(home(), SUITE):  # waited for before any check's clock starts; free again before a red one's halves
        code = merge(repo, *train[0], lock, timeout, riders=train[1:])
    if not isinstance(code, tuple):
        red = train[0][1].get("red_main")  # a piece waiting on its red main, rechecked or parked now, holds no other piece's pass
        if isinstance(red, dict) and not red.get("spent") and not train[0][1].get("merged") and (rest := [run for run in runs if run[0] != train[0][0]]):
            return max(code or 0, couple(repo, rest, lock, timeout) or 0)
        return code
    code, held = code  # RED and the pieces its check held: a rider that could not join waits for a later door
    half = len(held) // 2
    return max(couple(repo, held[:half], lock, timeout) or 0, couple(repo, held[half:], lock, timeout) or 0)
def alone(repo, slug, result, lock):
    """Whether a piece rides alone: it holds a red at the door (its retry a check of its own) or a red main's park, or its changes touch ALONE or cannot be read."""
    changed = git("diff", "--name-only", "--no-renames", f"refs/remotes/origin/main...{result['head']}", cwd=repo, pass_fds=(lock,))
    return bool(result.get("door_failures") or result.get("red_main")) or changed.returncode != 0 or not set(ALONE).isdisjoint(changed.stdout.splitlines())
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
        if orders[found["order"]]["round"] >= cap or join_count(orders, order_families(orders)[found["order"]]["members"]) > JOIN_CAP:  # the CEO's path: a yes it holds is spent, so it stalls, never queues
            if ceo_merge_pending(found) or not found.get("attention"): attention(repo, slug, found, f"the work it carries, {carried.get('order')}'s, will not land, and it is at round_cap")
            continue
        with contextlib.suppress(Refused):  # the next pass tries again
            record_on_main(repo, f"the rebuild of {slug}", rebuilding(repo, found, orders[found["order"]]))
def recheck_moves(repo, timeout):
    """Each run whose done-when failed on the approved head it carries, once that head is on origin's main: its done-when
    once more, on its head joined with that main (bug 191), before its failure counts (stall_snapshot holds it while its
    parent holds the yes); passing, it is done and its pull request opens. Once a run; a cut parent leaves rebuild_moves()."""
    main = "refs/remotes/origin/main"
    for path in sorted((repo / ".ceo" / "runs").glob("*/result.json")):
        slug, found = path.parent.name, read_json(path)
        wt, block = repo / ".ceo" / "wt" / slug, read_json(repo / ".ceo" / "locks" / f"{slug}.json").get("done_when")
        if (found.get("state") != "failed" or found.get("reason") or found.get("rechecked") or not found.get("carries") or not block
                or not carried_landed(repo, found, main) or not (wt / ".git").is_file() or rev(wt, "HEAD") != found.get("head")
                or not order_active(repo, slug, rev(repo, main))) or (lock := claim(repo / ".ceo" / "locks" / f"{slug}.run")) is None:
            continue  # a process of the run, or another recheck, holds its lock
        try:
            sign(lock)
            fields, checked, survivors = {"rechecked": now()}, {}, []
            with open(path.parent / "worker.log", "a+b", buffering=0) as log:
                mark(log, "recheck: the head it carries is on origin's main; its done-when on its head joined with that main")
                dirt = git(*CHANGES, "--", ":(glob,exclude)**/__pycache__/**", ":(glob,exclude)**/*.pyc", cwd=wt).stdout.strip()
                joined = None if dirt else git("merge", "-q", "--no-edit", "-m", f"Join main into order/{slug}", main, cwd=wt, pass_fds=(lock,))
                if joined is None or joined.returncode:
                    git("merge", "--abort", cwd=wt, pass_fds=(lock,)) if joined else None
                    mark(log, f"recheck: left failed: {'its worktree is not clean' if dirt else ' '.join(joined.stderr.split())}")
                else:
                    completion_checks(repo, block, [(wt, log, checked)], timeout, survivors, keep=(lock,))
                    fields.update(checked, head=rev(wt, "HEAD"), survivors=[*found.get("survivors", []), *survivors])
                    if checked["done_when_exit"] == 0 and not checked["uncommitted"]:
                        ensure_pr(repo, slug, done := {**found, **fields, "state": "done"})
                        fields.update(state="done", pr=done.get("pr"), reason=done.get("reason", ""))
            edit_record(path, lambda record: {**record, **fields})
            if fields.get("state") == "done": event(repo, "done", slug, f"{found.get('title')}: built, and its test passes.")
        finally:
            os.close(lock)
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
                 "worker": f"\n## Worker\n{worker}\n" if worker else "", "block": scope_block(block).rstrip("\n")}
        made = routine_text(repo, base, "routines/rebuild.md", fills)
        return {new: made}, f"{order}: built again as {new}", parse_order(made) and new
    return change
def header(text, name, default=""):
    found = re.search(rf"^{name}:[ \t]*(\S.*?)[ \t\r]*$", text.split("\n## ", 1)[0], re.M)
    return found[1] if found else default
def next_number(files):
    """The next free three-digit order number of files, drafts and filed plans too."""
    taken = {int(m[1]) for name in files if (m := re.match(r"(?:drafts/)?orders/(\d+)-", name))}
    planned = ({int(n) for name, text in files.items() if re.fullmatch(r"plans/[^/]+\.md", name) and isinstance(text, str)
                for n in plan_afters({name: text})[1]} if isinstance(files, dict) else set())
    used = taken | planned
    number = max((one for one in taken if one < 1000), default=0) + 1  # plans name three digits; 4-digit legacy stays out
    while number <= 999 and number in used: number += 1
    if number > 999: number = next((one for one in range(1, 1000) if one not in used), 0)
    if not number: raise Refused("no three-digit order number is free")
    return number
def revise_plans(files, family, target, number, after=None):
    """Plan updates for a revision: join family lines into target and renumber family afters, committing only when every
    plan stays valid and acyclic across all plans; broken plans naming none of family stay untouched."""
    if after is not None:
        if not isinstance(after, list) or any(not isinstance(n, str) or not re.fullmatch(r"[0-9]{3}", n) for n in after):
            raise Refused("`after` must be a list of three-digit order numbers")
        after = list(dict.fromkeys(after))
    raw = {n: p for n, p in files.items() if re.fullmatch(r"plans/[^/]+\.md", n)}
    before, plans, writes, new_num = plan_afters(raw)[1], {}, {}, f"{number:03d}"
    for name, plan in raw.items():
        try: plans[name] = parse_plan(plan, before)["orders"]
        except Refused as why:  # a plan that names none of the family is left as it is
            if hits := [f"{name}: {l.strip()}" for l in plan.splitlines() if any(re.search(rf"^- {re.escape(one)}(?:\s|$)", l) for one in family)]:
                raise Refused(f"{why}: {'; '.join(hits)}")
    replaced = {row["number"] for rows in plans.values() for row in rows if row["path"] in family}
    if replaced: replaced |= {m[1] for p in family if (m := re.match(r"orders/([0-9]{3})-", p))}
    elif after: raise Refused("`after` names dependencies for an order no plan lists")
    others = {r["number"] for rows in plans.values() for r in rows if r["path"] not in family}
    def moved(rows, n):  # what an after n waits on once family is target: a namesake it names stays named
        if n not in replaced: return [n]
        if local := [r for r in rows if r["number"] == n]: return [new_num] if any(r["path"] in family for r in local) else [n]
        return [n, new_num] if n in others and any(r["number"] == n and r["path"] in family for rs in plans.values() for r in rs) else [n] if n in others else [new_num]
    for name in plans if replaced else ():  # any plan's after lines may wait on a replaced number
        rows, fam = plans[name], [(i, r) for i, r in enumerate(plans[name]) if r["path"] in family]
        ext = list(after) if after is not None else list(dict.fromkeys(a for _, r in fam for a in r["after"] if a not in replaced))
        sent, out, items, idx = next((r["sentence"] for _, r in fam if r["sentence"]), ""), [], [], 0
        for line in raw[name].splitlines(keepends=True):
            if not line.startswith("- "): out.append((False, line)); continue
            row, idx, body = rows[idx], idx + 1, line.splitlines()[0]
            out.append((True, line[len(body):]))
            if row["path"] in family:
                if idx - 1 != fam[0][0]: out.pop(); continue
                items.append((new_num, ext, f"- {target}{' after ' + ', '.join(ext) if ext else ''}{' — ' + sent if sent else ''}"))
            else:
                afters = list(dict.fromkeys(m for n in row["after"] for m in moved(rows, n)))
                if afters != list(dict.fromkeys(row["after"])): body = re.sub(r"^(- \S+ after )([0-9]{3}(?:, *[0-9]{3})*)", lambda m: m[1] + ", ".join(afters), body)
                items.append((row["number"], afters, body))
        in_plan, pending, ordered, done = {n for n, _, _ in items}, list(items), [], set()
        while ready := next((item for item in pending if set(item[1]) & in_plan <= done), None):
            pending.remove(ready); ordered.append(ready[2]); done.add(ready[0])
        it = iter(ordered + [text for _, _, text in pending])
        if (updated := "".join(next(it) + end if slot else end for slot, end in out)) != raw[name]: writes[name] = updated
    after_plans = {**raw, **writes}; after_graph = plan_afters(after_plans)[1] if writes else {}
    for name in plans if writes else ():
        try: parse_plan(after_plans[name], after_graph)
        except Refused as why:
            reach = {n: set(a) for n, a in after_graph.items()}
            for _ in after_graph: reach = {n: a.union(*(after_graph.get(m, ()) for m in a)) for n, a in reach.items()}
            seen = {m[2] for l in after_plans[name].splitlines() if (m := PLAN_LINE.match(l))}
            cycled = {n for n in seen.union(*(reach.get(m, ()) for m in seen)) if n in reach.get(n, ())}
            lines = [f"{p}: {l.strip()}" for p in sorted(raw) for l in raw[p].splitlines()
                     if (m := PLAN_LINE.match(l)) and ((new_num if m[2] in replaced else m[2]) in cycled if cycled else p == name)]
            raise Refused(f"{why}: {'; '.join(lines)}")
    return writes
def can_revise(orders, family, order, review):
    return (not review.get("door") and any(one.get("counts") for one in review.get("findings", ()))
            and not any(orders[p]["revises"] or header(orders[p]["text"], "Revises") for p in family["members"])
            and not any(header(one["text"], "Revises") == order for one in orders.values()))
def stalled_current(stall_path, review_path):
    """Whether stall_path still holds review_path (present and not older than the review file)."""
    if not stall_path.exists(): return False
    progress = read_json(stall_path).get("last_progress")
    if isinstance(progress, bool) or not isinstance(progress, (int, float)) or not -float("inf") < progress < float("inf"):
        return True
    try: return review_path.stat().st_mtime <= progress
    except OSError: return True
def fix_moves(repo, cache=None):
    """Each fresh failed review of a done run of an active filed family: below round_cap (and within join_cap), its fix
    round filed once on main; at the cap (not a door failure, with counting findings, and not already revised), its one
    revision filed once on main (or its refusal logged when over join_cap). Otherwise, with the owner's word waiting,
    after a stall or for an older review, the CEO's path."""
    source, ceo = rev(repo, "refs/remotes/origin/main") or rev(repo, "refs/heads/main"), repo / ".ceo"
    for path in sorted((ceo / "runs").glob("*/review.json")):
        slug, review, found, fresh = path.parent.name, read_json(path), read_json(path.with_name("result.json")), False
        with contextlib.suppress(TypeError, ValueError): fresh = datetime.fromisoformat(review.get("ended")) >= FIX_SINCE
        if not (fresh and review.get("verdict") == "fails" and review.get("commit") == found.get("head")
                and found.get("state") == "done" and not any(found.get(key) for key in ("merged", "ceo_merge"))
                and not stalled_current(ceo / "stalls" / f"{slug}.json", path)): continue
        orders, order = order_snapshot(repo, source, cache), found.get("order")
        families, cap = order_families(orders), settings(repo).get("round_cap", 3)
        family = families.get(order)
        if not (family and type(cap) is int and cap >= 1 and order_active(repo, slug, source, cache=cache)): continue
        if ceo_asks.holds(ceo, slug) and not ceo_asks.ended_row(
                repo, slug, read_json(ceo / "waiting" / f"{slug}.json"), list(ceo_asks.views(repo, orders, families, source, cache))):
            continue
        joins = join_count(orders, family["members"])
        if joins <= JOIN_CAP and orders[order]["round"] < cap:
            with contextlib.suppress(Refused): record_on_main(repo, f"the fix round of {slug}", fixing(repo, found, review, orders[order]))
        elif can_revise(orders, family, order, review):
            try:
                if joins > JOIN_CAP: raise Refused(f"join {joins} exceeds `join_cap` {JOIN_CAP}")
                record_on_main(repo, f"the revised order of {slug}", revising(repo, found, review))
            except Refused as why:
                if f": {(line := f'cannot revise {slug}: {why}')}\n" not in text_of(ceo / "tick.log"):
                    with open(ceo / "tick.log", "ab") as log: mark(log, line)
def fix_findings(counting):
    items = [(" ".join(one.get("claim", "").split()), one["command"], " ".join(one.get("rule", "").split())) for one in counting]
    if all(": `" not in c and not NON_LF.search(m) and "\n\n" not in m and not any(l.startswith(("```", "~~~", "# ", "## ", "- ", "  The rule it breaks:")) for l in m.split("\n")[1:]) for c, m, _ in items): return "\n".join(map(fix_item, counting))
    fence = "~" * max(3, max((len(m[0]) + 1 for item in items for part in item for m in re.finditer(r"~+", part)), default=3))
    return "\n".join((f"{fence}finding\n{c}\n{fence}\n{fence}command\n{m}\n{fence}" if ": `" in c else f"{fence}\n- {c}: `{m}`\n{fence}") + f"\n  The rule it breaks:\n  {r}" * bool(r) for c, m, r in items)
def fix_text(repo, base, routine, fills, counting, worker, block):
    """Fill a fix or revision template from main or the kernel's copy and validate it with parse_order()."""
    checks = []
    for i, one in enumerate(counting, 1):
        scoped = scope_command(one["command"])
        check_carried(scoped)
        checks.append(f"bash -c {bash_quote(scoped)} || {{ echo \"finding {i} of the review still holds\"; exit 1; }}")
    fills = {**fills, "findings": fix_findings(counting), "worker": f"\n## Worker\n{worker}\n" if worker else "",
             "block": scope_block(block).rstrip("\n"), "checks": "\n".join(checks)}  # as replayed: set -e keeps its force
    made = routine_text(repo, base, routine, fills)
    parse_order(made); return made
def fixing(repo, found, review, row):
    """A change for record_on_main(): the next round of found's run, its done-when each counting finding of its review
    (routines/fix.md) or none for the door's own failure (routines/door-fix.md), then the order's own block, filed."""
    def change(base):
        order, number, next_ = found["order"], Path(found["order"]).name.split("-", 1)[0], row["round"] + 1
        new = f"orders/{number}-round-{next_}.md"
        if blob(repo, base, new) or not git("cat-file", "-e", f"{base}:{order[:-3]}.cut", cwd=repo).returncode: return None  # filed before, or cut since the fetch
        title, block, worker = parse_order(row["text"])
        counting = [one for one in review.get("findings", ()) if one.get("counts")]
        fills = {"title": re.sub(r": round [0-9]+, its review's findings fixed$", "", title), "number": number,
                 "round": str(next_), "order": order, "head": found["head"], "door": review.get("door", "")}
        made = fix_text(repo, base, "routines/door-fix.md" if review.get("door") else "routines/fix.md", fills, counting, worker, block)
        return {new: made}, f"{order}: its fix round {new}", new
    return change
def revising(repo, found, review):
    """A change for record_on_main(): at round_cap, cut the last round, file its one revision under the next free number
    (routines/revise.md) for the same builder, and point every plan line and after number of the family at it."""
    def change(base):
        order, cap, orders = found["order"], settings(repo).get("round_cap", 3), order_snapshot(repo, base)
        families = order_families(orders); family, counting = families.get(order), [one for one in review.get("findings", ()) if one.get("counts")]
        if (not family or type(cap) is not int or cap < 1
                or not round_active(orders, families, order) or not can_revise(orders, family, order, review)): return None
        if (joins := join_count(orders, family["members"])) > JOIN_CAP:
            raise Refused(f"join {joins} exceeds `join_cap` {JOIN_CAP}")
        if orders[order]["round"] < cap: return None
        row, first, seen = orders[order], order, {order}
        while (older := orders.get(first, {}).get("replaces", "")) in orders and older not in seen: seen.add(older); first = older
        if orders[first]["round"] > 1: first = min(family["members"], key=lambda p: (orders[p]["round"], bool(orders[p]["replaces"]), p))
        title, block, worker = parse_order(row["text"])
        first_title = re.sub(r": round [0-9]+, its review's findings fixed$", "", order_title(orders[first]["text"]) or title)
        plans = {p: (raw or b"").decode("utf-8", errors="surrogateescape") for p, raw in source_orders(repo, base, folder="plans").items() if p.endswith(".md") and raw is not None}
        number = next_number({**dict.fromkeys([*listed(repo, base, "orders", "drafts/orders").splitlines(),
                              *(str(p.relative_to(repo)) for folder in ("orders", "drafts/orders") for p in (repo / folder).glob("*"))], ""), **plans})
        new = f"orders/{number:03d}-{slugify(first_title)[:52].rstrip('-') or 'order'}-revised.md"
        made = fix_text(repo, base, "routines/revise.md", {"title": first_title, "number": f"{number:03d}", "order": order, "first": first, "head": found["head"]}, counting, worker, block)
        return ({f"{order[:-3]}.cut": f"cut after round {row['round']} failed its review, and the kernel filed its one revision `{new}`.\n",
                 new: made, **revise_plans(plans, family["members"], new, number)}, f"{order}: cut and revised as {new}", new)
    return change
