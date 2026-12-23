from ceo_init import *  # Orders and plans as the kernel reads them: parsed, snapshotted, in families; which may start.
from ceo_stage import ceo_merge_pending  # the CEO's yes, where a dependent's work may start
from ceo_serves import BUG_ORDER, JOIN_CAP, MAP_WORD, PIECE_KEY, REPLACES, ROUND, base_order, bug_of, fence_next, order_title, worker_entry, ended_on_origin, family_joins, intent_texts, is_join, join_count, map_entry, family_of, own_family, own_latest, own_members, plan_states, proof_cli, proof_command, proof_line, serves_cli, serves_of, start_refusal
SECTIONS = ("Goal", "Done when", "Not asked")
UNREAD = "its blob cannot be read"
FILED = re.compile(r"orders/[0-9]+-[a-z0-9-]+\.md")  # an order; any other file in orders/ never starts
PICKS_LEFT = "mocks and spins left the kernel: the owner's picks run on a pick-sheet page outside it"
PLAN_LINE = re.compile(r"- (orders/([0-9]+)-[a-z0-9-]+\.md)(?!\S)(?: after ([0-9]{3,}(?:, *[0-9]{3,})*))?")
def plan_afters(texts):
    lines = [(m[1], m[2], m[3] or "") for text in texts.values() for line in text.splitlines() if (m := PLAN_LINE.match(line))]
    return sorted({path for path, _, _ in lines}), {n: set(re.findall("[0-9]+", " ".join(a for _, m, a in lines if m == n))) for _, n, _ in lines}
def parse_order(text):
    """Return title, test and worker; refuse bad orders."""
    sections, current, fence, title = {}, None, "", order_title(text)
    for line in re.split(r"\r\n?|\n", text):  # \v, U+2028 &c. stay (bug 246)
        fence = fence_next(fence, line)
        if not fence and line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        elif current:
            sections[current].append(line)
    if not title: raise Refused("the order has no '# Title' line")
    if "Mocks" in sections or "Spins" in sections: raise Refused(PICKS_LEFT)
    if (proof := proof_line(text)) is None: raise Refused("the header's `Proof:` must be one shell command on one line, given once")
    if proof: proof_command(proof)
    for name in SECTIONS:
        if not "\n".join(sections.get(name, [])).strip(): raise Refused(f"the order's '## {name}' section is missing or empty")
    done_when = "\n".join(sections["Done when"]) + "\n"
    blocks = re.findall(r"^```bash[ \t]*\n(.*?)^```[ \t]*$", done_when, re.M | re.S)
    if len(blocks) != 1: raise Refused("the '## Done when' section must hold exactly one fenced bash block")
    if not blocks[0].strip(): raise Refused("the '## Done when' block is empty")
    # One line, in backticks or not: a name under [workers] in ceo.toml, or a command; a command's quotes may span lines.
    if (worker := worker_entry(sections.get("Worker", []))) is None or "Worker" in sections and not worker: raise Refused("the '## Worker' section must hold one line, a name under [workers] or a command")
    return title, blocks[0], worker
def with_worker(text, name):
    """The order text naming name on the Worker line parse_order() reads, found as it finds it: the last '## Worker'
    heading outside a fence, however spaced; a text without one gains the section at its end, or before its last
    heading outside a fence when parse_order() reads its end as fenced (a closing fence it does not count, indented)."""
    lines, current, fence, at, last = text.splitlines(keepends=True), None, "", [], None
    for i, line in enumerate(lines):
        fence = fence_next(fence, line)
        if not fence and line.startswith("## "):
            current, last = line[3:].strip(), i
            at = [] if current == "Worker" else at
        elif current == "Worker" and line.strip().strip("`"):
            at.append(i)
    if not at and fence and last is not None: return "".join(lines[:last] + [f"## Worker\n{name}\n\n"] + lines[last:])
    if not at: return text + "\n" * (not text.endswith("\n")) + f"\n## Worker\n{name}\n"
    end = lines[at[-1]]  # one entry in a valid order, one line now even when its quotes spanned lines
    lines[at[0]:at[-1] + 1] = [name + end[len(end.splitlines()[0]):]]
    return "".join(lines)
def plan_at_once(repo):
    """Default plan concurrency from ceo.toml's at_once (whole number >= 1), 4 when absent."""
    conf = settings(Path(repo))
    bad = any(k == "at_once" or k.startswith("at_once.") for k in getattr(conf, "tables", ())) or any(k.startswith("at_once.") for k in conf)
    limit = conf.get("at_once", 4)
    if bad or type(limit) is not int or limit < 1:
        raise Refused("at_once in ceo.toml must be a whole number of at least 1")
    return limit
def parse_plan(text, afters=None, default=4):
    """Read landing order and dependencies; omitted concurrency takes default (4). Given afters, each filed
    plan's numbers and what they wait for, an after may name another plan's order, and no cycle may cross plans."""
    if type(default) is not int or default < 1: raise Refused("at_once in ceo.toml must be a whole number of at least 1")
    title, limit, orders = "", None, []
    for line in text.splitlines():
        if line.startswith("# ") and not title: title = line[2:].strip()
        if line.startswith("at once"):
            if limit is not None or not re.fullmatch(r"at once [0-9]+", line) or int(line[8:]) < 1: raise Refused("at once must be one whole number above 0")
            limit = int(line[8:])
        if not line.startswith("- "): continue
        found = re.fullmatch(r"- (orders/([0-9]{3,})-[a-z0-9][a-z0-9-]*\.md)"
                            r"(?: after ([0-9]{3,}(?:, *[0-9]{3,})*))?(?: — (\S.*))?", line)
        if not found: raise Refused("every '- ' line must name an order, optional after numbers and a sentence")
        path, number, after, sentence = found.groups()
        if any(one["number"] == number for one in orders): raise Refused(f"order number {number} occurs twice in the plan")
        orders.append(dict(path=path, number=number, after=(after or "").replace(" ", "").split(",")
                           if after else [], sentence=sentence or ""))
    if not title or not orders: raise Refused("a plan needs a '# Title' line and at least one order")
    pending = {one["number"]: set(one["after"]) for one in orders}
    outside = set().union(*pending.values()) - pending.keys()
    graph = {**pending, **{n: afters[n] | pending.get(n, set()) for n in afters}} if afters else pending
    if afters is not None and (missing := outside - graph.keys()): raise Refused(f"after {min(missing)} names an order no filed plan lists")
    reach = {number: graph[number] for number in pending}  # an own order, on through what any plan says it waits for
    for _ in graph:
        reach = {number: after.union(*(graph.get(n, ()) for n in after)) for number, after in reach.items()}
    if any(number in after for number, after in reach.items()): raise Refused("the plan's after lines make a cycle")
    earlier = set()
    for one in orders:
        if not set(one["after"]) & pending.keys() <= earlier: raise Refused("after must name earlier lines of the plan")
        earlier.add(one["number"])
    return dict(title=title, limit=limit or default, orders=orders)
def source_orders(repo, source, cache=None, folder="orders"):
    """Read a folder's top-level blobs in two git processes, whatever their count; reuse immutable bytes within one pass.
    When that read fails, each blob is read alone, and one that cannot be is None."""
    key = (repo, source, folder)
    if cache is not None and key in cache:
        return cache[key]
    tree = os.fsdecode(git("ls-tree", "-z", source, "--", f"{folder}/", cwd=repo, text=False).stdout)
    files, blobs = {}, []
    for entry in filter(None, tree.split("\0")):
        meta, path = entry.split("\t", 1)
        mode, kind, oid = meta.split()
        # A plan's symlink or submodule stays filed, as `git cat-file blob` reads it: the link's text, or none.
        if (kind == "blob" and mode in ("100644", "100755") or folder == "plans" and mode in ("120000", "160000")) and Path(path).parent == Path(folder):
            files[path] = b""
            if path.endswith(".md") and kind == "blob":
                blobs.append((path, oid))
    if blobs:
        found = subprocess.run(["git", "cat-file", "--batch"], cwd=repo, capture_output=True,
                               input="".join(oid + "\n" for _, oid in blobs).encode())
        data = io.BytesIO(b"" if found.returncode else found.stdout)
        for path, oid in blobs:
            if len(head := data.readline().split()) == 3:
                files[path] = data.read(int(head[2]))
                data.read(1)  # batch framing is byte-sized, even for Unicode or embedded newlines
            else:  # the batch failed, or says this one is missing
                alone = git("cat-file", "blob", oid, cwd=repo, text=False)
                files[path] = None if alone.returncode else alone.stdout
    if cache is not None:
        cache[key] = files
    return files
def order_snapshot(repo, source=None, cache=None, disk=True, read=None):
    """Round facts from the selected order tree and retained local execution records."""
    ceo, orders, read = repo / ".ceo", {}, read or read_json
    files = (source_orders(repo, source, cache) if source else
             {str(p.relative_to(repo)) for p in (repo / "orders").glob("*") if p.is_file()})
    for path in sorted(filter(FILED.fullmatch, files)):
        file, slug = repo / path, slugify(Path(path).stem)
        raw = files[path] if source else file.read_bytes()
        text = (raw or b"").decode("utf-8", errors="replace")
        header = text.split("\n## ", 1)[0]
        replaces = REPLACES.search(header)
        revises = re.search(r"^Revises: (orders/[^\s]+\.md)\s*$", header, re.M)
        # The result first, then the tombstone, read even beside a result: a sweep saves it before removing the result.
        result = next(filter(None, [read(ceo / "runs" / slug / "result.json"), read(ceo / "swept" / slug)]), {})
        review = read(ceo / "runs" / slug / "review.json")
        picked = bool(result.get("mocks") and result.get("picked"))  # a mock the owner picked, from before mocks left
        hand_ok, hand = getattr(read, "hand", read_hand)(ceo / "landed-by-hand" / slug)
        reviewed = bool(result.get("head") and not any(result.get(k) for k in ("merged", "attention", "cleared"))
                        and review.get("verdict") == "survives" and review.get("commit") == result["head"])
        orders[path] = dict(replaces=replaces[1] if replaces else "", round=int(m[1]) if (m := ROUND.search(header)) else 1,
                            revises=revises[1] if revises else "", text=text, unread=raw is None,
                            cut=str(Path(path).with_suffix(".cut")) in files or disk and file.with_suffix(".cut").exists(),
                            merged=result.get("merged") or hand, hand=hand, merge_commit=result.get("merge_commit"),
                            state=result.get("state", ""), picked=picked, reviewed=reviewed,
                            complete=hand_ok or picked,  # the CEO's yes or a surviving review the door takes:
                            yes=(ceo_merge_pending(result) or reviewed and bool(result.get("pr")) and not result.get("door_failures")) and result.get("head") or None,
                            rides=(result.get("carries") or {}).get("order"),
                            held=ceo_merge_pending(result) and not any(result.get(k) for k in ("attention", "cleared")))  # a yes the door may try
    for p, row in orders.items(): row["round"] = orders[base_order(orders, p)]["round"]
    return orders
def order_reading(repo, source=None, cache=None, disk=True, read=None):
    """order_snapshot() and its families, read once a cache."""
    kept, key = {} if cache is None else cache.setdefault("readings", {}), (source, disk)
    if key not in kept: kept[key] = (orders := order_snapshot(repo, source, cache, disk, read)), order_families(orders)
    return kept[key]
def order_groups(orders, keys=("replaces",)):
    """Each order's connected component: joined by number and by every link of keys its row names."""
    groups, numbers = {}, {}
    for path, row in orders.items():
        groups.setdefault(path, set()).add(path)
        number = re.match(r"([0-9]+)-", Path(path).name)
        links = [row.get(key, "") for key in keys]
        if number:
            links.append(numbers.setdefault(int(number[1]), path))
        for link in filter(None, links):
            joined = groups[path] | groups.get(link, {link})
            for member in joined:
                groups[member] = joined
    return groups
def order_families(orders):
    """Connected components by number or REPLACES, with one latest round per component."""
    groups = order_groups(orders)
    families = {}
    for path in orders:
        if path in families:
            continue
        members = groups[path] & orders.keys()
        families.update(dict.fromkeys(members, family_of(orders, members)))
    return families
def own_families(orders):
    """order_families, each path's family narrowed to its own work (own_family): a namesake's merge or run ends none of it."""
    return {path: own_family(orders, family, path) for path, family in order_families(orders).items()}
def parent_state(orders, families, path):
    """A dependent's parent, path's order family, counted once however many plans list its rounds: ("merged"|"cut", None)
    once finished, ("yes", what a dependent starting carries) while its latest round, not cut, holds the CEO's yes or a
    surviving review the door takes and the order that round's run carries, if any, merged, else ("open", None)."""
    family = families.get(path) or dict(finished=False, latest="")
    latest, row = family["latest"], orders.get(family["latest"], {})
    if family["finished"]: return "merged" if family["complete"] else "cut", None
    rides = families.get(row.get("rides")) or {"complete": not row.get("rides")}
    return ("yes", dict(order=latest, slug=slugify(Path(latest).stem), head=row["yes"])) if row.get("yes") and not row["cut"] and rides["complete"] else ("open", None)
def received(repo):
    """The slugs whose stop has a saved receipt for a decision that files a round, cuts or merges, or of {}: a stop a cut
    or later start superseded. A wait grants one more interval and an ask waits on the owner; one unread, or naming no
    decision, is none."""
    receipts = (repo / ".ceo" / "decisions").glob("*/applied.json")
    return {read_json(path.with_name("stall.json")).get("slug") for path in receipts
            if (found := read_json(path, None)) == {}
            or found and found.get("decision") in ("round", "revise", "cut", "merge")}
def shared_numbers(orders):
    """STATUS.md lines: each first round a namesake holds back in one family, never run, cut or merged itself;
    a family has one first round of its own, so a second, however its later rounds link, is another order."""
    families = order_families(orders)
    for path, row in orders.items():
        family = families[path]
        firsts = sorted(p for p in family["members"] if orders[p]["round"] == 1 and not orders[p]["replaces"])
        if (path not in firsts or len(firsts) < 2 or path == family["latest"] and not family["finished"]
                or any(row.get(key) for key in ("merged", "complete", "cut", "state", "started", "phase"))):
            continue
        yield (f"- `{path}` is filed and cannot start: it shares number {Path(path).name.split('-', 1)[0]} with "
               + ", ".join(f"`{p}`" for p in firsts if p != path) + ", so they are read as one order"
               + ("" if family["finished"] else f" whose latest is `{family['latest']}`") + ": renumber it")
def round_active(orders, families, path, for_merge=False):
    """order_active's verdict from one snapshot and its families, for a caller asking of many orders at once."""
    family = families.get(path)
    if family is None:
        return True
    if family["finished"] or orders[path]["cut"] or any(orders[p]["unread"] for p in family["members"]):
        return False  # a round whose blob cannot be read may say anything of its family
    if for_merge and orders[family["latest"]]["cut"] and (orders[path].get("reviewed") or orders[path].get("held")):
        return True
    return family["latest"] == path
def added(repo, ref, folder, cache=None):
    """{path: committer time of ref's newest first-parent commit adding it} under folder, a move too; a merge adds what its first parent lacks."""
    cache, key, at = {} if cache is None else cache, ("added", ref, folder), 0
    if key not in cache:
        cache[key] = {}
        for line in git("log", "-z", "--no-show-signature", "--first-parent", "--diff-merges=first-parent", "--root", "--no-follow", "--no-renames", "--ignore-submodules=none", "--diff-filter=A",
                        "--format=time %ct", "--name-only", ref, "--", f"{folder}/", cwd=repo, text=False).stdout.decode(errors="surrogateescape").replace("\0\n", "\0").split("\0"):
            if line.startswith("time "):
                at = int(line[5:])
            elif line:
                cache[key].setdefault(line, at)
    return cache[key]
def plan_snapshot(repo, source=None, cache=None, disk=True, home=None, read=None):
    """Read once at the boundary; the decision below does no I/O and owns no process state. Given source,
    origin's main as the tick fetched it, the plans and their orders are as they stand in its tree, else in the
    folder. An order is filed when the commit that last added it was made, else as its file was written. home: the folder's main, if read; read: once()."""
    ceo, read = repo / ".ceo", read or once()
    files = source_orders(repo, source, cache, "plans") if source else {f"plans/{p.name}": None for p in (repo / "plans").glob("*.md") if p.is_file()}
    unread = {path for path in files if source and files[path] is None}  # a plan stays filed, its orders unknown
    texts = {path: io.StringIO((files[path] or b"").decode("utf-8", errors="surrogateescape"), newline=None).read() if source else (repo / path).read_text(encoding="utf-8", errors="replace")
             for path in sorted(files) if re.fullmatch(r"plans/[^/]+\.md", path)}
    rounds = order_snapshot(repo, source, cache, disk, read)
    families, filed = order_families(rounds), added(repo, source or "HEAD", "orders", cache)
    active, orders = {(kind, slug) for kind, slug, _ in at_work(repo, read)}, {}
    mains = [rev(repo, "refs/heads/main"), source or rev(repo, "refs/remotes/origin/main")] if home is None else [home, source]
    mains = list(filter(None, mains))  # rev-list refuses to be asked of none
    reachable = set(git("rev-list", *mains, "--", cwd=repo).stdout.split()) if mains else set()
    # Short or uppercase receipts, resolved in one git call.
    short = sorted({s for r in rounds.values() for s in (r["merged"], r["hand"], r["merge_commit"]) if isinstance(s, str)
                    and re.fullmatch("[0-9a-fA-F]{4,64}", s) and s not in reachable})
    if short and reachable:
        found = git("cat-file", "--batch-check=%(objectname)", cwd=repo, input="".join(f"{said}^{{commit}}\n" for said in short))
        reachable |= {said for said, full in zip(short, found.stdout.splitlines()) if full in reachable}
    for path, row in rounds.items():
        text, slug = row["text"], slugify(Path(path).stem)
        folder, invalid, capped = ceo / "runs" / slug, "", ""
        try:
            parse_order(text)
        except Refused as why:
            invalid = str(why)
        if lost := [p for p in sorted(families[path]["members"]) if rounds[p]["unread"]]:  # its rounds cannot be told
            invalid = UNREAD if path in lost else f"its order family's `{lost[0]}`: {UNREAD}"
        with contextlib.suppress(Refused):  # an unreadable round_cap refuses at start
            capped = round_reason(repo, text, path, rounds, families) if families[path]["latest"] == path else ""
        phase = ("in review" if ("review", slug) in active or row["state"] == "done"
                 and not read.there(folder / "review.json") and round_active(rounds, families, path) else
                 "running" if ("run", slug) in active or held(ceo / "plan-starts" / slug) else "")
        # The door merges into origin's main, not the local branch.
        on_main = isinstance(row["merged"], str) and row["merged"] in reachable
        if not on_main and row["hand"] in reachable: row["merged"], on_main = row["hand"], True
        if not on_main and isinstance(row["merge_commit"], str) and row["merge_commit"] in reachable:
            row["merged"], on_main = row["merge_commit"], True
        orders[path] = dict(row, valid=not invalid, invalid=invalid, capped=capped, phase=phase, merged=on_main,
                            started=run_recorded(repo, slug, read), waiting=read.there(ceo / "waiting" / f"{slug}.json"),
                            filed=filed.get(path) or (0 if source else (repo / path).stat().st_mtime))
    # A plan that cannot be read still holds the orders it lists, and what they wait for: none of them starts alone.
    (members, afters), plans, default = plan_afters(texts), {}, plan_at_once(repo)
    for path, text in texts.items():
        try:
            plans[path] = parse_plan(text, afters, default)
        except Refused as why:
            plans[path] = dict(title=Path(path).stem, orders=[], limit=1, error=UNREAD if path in unread else str(why),
                               listed=[m[1] for line in text.splitlines() if (m := PLAN_LINE.match(line))],
                               sentences=[m[1] for line in text.splitlines() if (m := re.match(r"- orders/[0-9]+-[a-z0-9-]+\.md(?!\S)(?: after [0-9, ]*[0-9])? — (\S.*)", line))])
    served, ended = serves_of(rounds, intent_texts(repo, source_orders(repo, source, cache, "intents") if source else None)), order_families(orders)
    for path in orders if served["in_force"] else ():
        if not (ended[path]["finished"] or orders[path]["invalid"]) and (why := start_refusal(served, path, orders)):
            orders[path].update(valid=False, invalid=why)
    for path in orders if unread else ():
        if not families[path]["members"] & set(members):
            orders[path].update(valid=False, invalid=orders[path]["invalid"] or f"`{min(unread)}` may list it, and {UNREAD}")
    cuts = ({f"{p[:-4]}.md" for p in source_orders(repo, source, cache) if p.endswith(".cut")} if source else set()) | ({f"orders/{p.stem}.md" for p in (repo / "orders").glob("*.cut") if p.is_file()} if disk or not source else set())
    return dict(plans=plans, orders=orders, members=members, rounds=rounds, served=served, cuts=cuts, read=read, source=source)
def decide_plans(snapshot):
    """Select starts in landing order and show states from snapshot."""
    orders, plans = snapshot["orders"], snapshot["plans"]
    families = order_families(orders)
    merged, cut, phases, started, latests, clash = plan_states(orders, families)
    cut = {**dict.fromkeys(snapshot.get("cuts", ()), True), **cut}
    states, candidates, unreadable, owners, used, targets, carries, graph, waits = {}, [], [], {}, {}, {}, {}, {}, {}
    for one in (one for plan in plans.values() for one in plan["orders"]): graph.setdefault(one["number"], set()).update(one["after"])
    ancestry = functools.cache(lambda n: graph.get(n, set()).union(*map(ancestry, graph.get(n, ()))))  # by every plan listing it; parse_plan bars cycles
    for name, plan in plans.items():
        rows = plan["orders"]
        for path in plan.get("listed", ()):  # an unreadable plan owns what it lists, and offers none
            owners.setdefault(latests.get(path, path), []).append(name)
        used[name] = sum(bool(phases.get(one["path"])) for one in rows)
        for one in rows:
            path, ancestors = one["path"], ancestry(one["number"])
            # An order of another plan: every path a filed plan lists under its number, read or not.
            before = [row for row in rows if row["number"] in ancestors] + [dict(number=n, path=p) for p in snapshot["members"]
                      if (n := p[7:].split("-", 1)[0]) in ancestors and all(n != r["number"] for r in rows)]
            blocked = next((row["number"] for row in before if cut.get(row["path"])), "")
            # The unmerged families before it, by latest round: on one alone, holding the CEO's yes, it starts (StartsAtYes).
            waits[name, path] = unmerged = {latests.get(row["path"], row["path"]) for row in before if not merged.get(row["path"])}
            carry = parent_state(orders, families, *unmerged)[1] if len(unmerged) == 1 and next(iter(unmerged)) not in clash else None
            waiting = "" if carry else next((row["number"] for row in before if not merged.get(row["path"])), "")
            own = orders.get(path, {})
            target = targets[name, path] = latests.get(path, path)
            if carry and not blocked: carries[target] = carry
            # Where its family stands comes before what its own round recorded: a merged or cut family ended it.
            states[name, path] = ("cut" if own.get("cut") else "merged" if merged.get(path) else "cut" if cut.get(path) else
                                  own.get("phase") or own.get("state") or ("blocked by cut " + blocked if blocked else
                                  "not in orders/" if path not in orders else "waiting for " + waiting if waiting else ""))
            owners.setdefault(target, []).append(name)
            if (not (cut.get(path) or started.get(path) or phases.get(path)) and target in orders and target not in clash  # says why, due or not
                    and not orders[target].get("waiting") and not (orders[target]["valid"] and (blocked or waiting))):
                (candidates if orders[target]["valid"] else unreadable).append((name, target))
    starts = []
    for name, path in candidates:
        belonging = owners[path]
        if (path not in starts and not orders[path].get("capped") and all((owner, path) in candidates for owner in belonging)
                and all(used[owner] < plans[owner]["limit"] for owner in belonging)):
            starts.append(path)
            for owner in belonging:
                used[owner] += 1
    for key, state in states.items():  # what an order no state above names waits for
        target = orders[targets[key]] if not state else {}
        states[key] = state or ("eligible" if targets[key] in starts else "started" if started[key[1]] else
                                "waiting for your word" if target.get("waiting") else
                                f"invalid: {target['invalid']}" if target.get("invalid") else
                                f"invalid: {clash[targets[key]]}" if targets[key] in clash else
                                ("over join_cap" if "join_cap" in target["capped"] else "over round_cap") if target.get("capped") else "waiting for its plan's slot")
    members = set(snapshot["members"])
    for path in snapshot["members"]:
        members.update(families.get(path, {}).get("members", ()))
    alone = sorted((path for path, family in families.items() if path == family["latest"] and path not in members and path not in clash
                    and not (started[path] or phases[path] or orders[path]["cut"] or orders[path].get("waiting"))),
                   key=lambda path: (orders[path].get("filed", 0), path))
    invalid = list(dict.fromkeys([*(path for _, path in unreadable),  # never eligible, due in a plan or alone: it says why
                                  *(path for path in alone if not orders[path].get("valid"))]))
    capped = [path for path in dict.fromkeys([*(path for _, path in candidates), *alone])
              if orders[path].get("capped") and path not in invalid]
    return dict(start=starts, alone=[path for path in alone if path not in capped + invalid], capped=capped,
                invalid=invalid, states=states, targets=targets, members=sorted(members), carries=carries, waits=waits)
def plan_lines(snapshot, decision, tried=None):
    """STATUS.md's ## Plans: each plan, each of its orders with its state, and why one eligible did not start (tried)."""
    for name, plan in snapshot["plans"].items():
        yield f"- `{name}` {plan['title']}" + (f": {plan['error']}" if plan.get("error") else "")
        for one in plan["orders"]:
            state, why = decision["states"][name, one["path"]], (tried or {}).get(decision["targets"][name, one["path"]])
            yield f"  - `{one['path']}` — {one['sentence']} — {state}" + (f", not started: {why}" if why else "")
def order_bytes(repo, order, source=None, cache=None):
    if not source:
        return order.read_bytes()
    if cache is not None:
        files = source_orders(repo, source, cache)
        if (raw := files.get(path := order.relative_to(repo).as_posix())) is None:
            raise Refused(f"there is no order file to read at {source}:{path}")
        return raw
    found = subprocess.run(["git", "show", f"{source}:{order.relative_to(repo).as_posix()}"],
                           cwd=repo, capture_output=True)
    if found.returncode:
        raise Refused(f"there is no order file at {source}:{order.relative_to(repo)}")
    return found.stdout
def prepare(order_arg, source=None):
    """Check everything that can be checked before anything exists on disk."""
    order = Path(order_arg).absolute() if source else Path(order_arg).resolve()
    if not source and not order.is_file():
        raise Refused(f"there is no order file at {order_arg}")
    repo = toplevel() if source else None
    raw = order_bytes(repo, order, source)
    try:
        title, done_when = parse_order(raw.decode("utf-8"))[:2]
    except UnicodeDecodeError:
        raise Refused("the order file is not UTF-8 text") from None
    top = git("rev-parse", "--show-toplevel", cwd=repo or order.parent)
    if top.returncode:
        raise Refused("the order file is not inside a git repository")
    repo = Path(top.stdout.strip()).resolve()
    slug = slugify(order.stem)
    if not slug:
        raise Refused("no slug can be made from the order file name")
    return (order, raw, title, done_when, repo, slug, repo / ".ceo" / "wt" / slug,
            repo / ".ceo" / "runs" / slug)
def round_reason(repo, text, path=None, orders=None, families=None, source=None, cache=None):
    """Why the round or conflict join cannot start, or an empty string."""
    cap = settings(repo).get("round_cap", 3)
    if type(cap) is not int or cap < 1:
        raise Refused("round_cap in ceo.toml must be a positive integer")
    if path:
        if orders is None: orders, families = order_reading(repo, source, cache)
        members = families.get(path, {}).get("members", {path})
        if (joins := sum(is_join(p, text if p == path else orders[p]["text"]) for p in members)) > JOIN_CAP or is_join(path, text):
            return f"join {joins} exceeds `join_cap` {JOIN_CAP}" if joins > JOIN_CAP else ""
    found = ROUND.search(text.split("\n## ", 1)[0])
    return f"`ROUND: {found[1]}` exceeds `round_cap` {cap}" if found and int(found[1]) > cap else ""
def at_work(repo, read=read_json):
    """(kind, slug, lock) of each run and review at work: its record is still to make, and
    a process holds its lock or, of a run, a process group it started lives."""
    ceo = repo / ".ceo"
    for kind, record in RECORD.items():
        for lock in sorted((ceo / "locks").glob(f"*.{kind}")):
            if to_make(ceo / "runs" / lock.stem / record, read) and (
                    held(lock) or kind == "run" and groups_alive(read(lock.with_suffix(".json")))):
                yield kind, lock.stem, lock
def handed(repo):
    """Slugs of each run the tick handed to its child: the child holds plan-starts/<slug> before it claims its own lock."""
    return {path.name for path in (repo / ".ceo" / "plan-starts").glob("*") if held(path)}
