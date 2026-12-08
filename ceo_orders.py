from ceo_init import *  # Orders and plans as the kernel reads them: parsed, snapshotted, in families; which may start.
from ceo_stage import ceo_merge_pending  # the CEO's yes, where a dependent's work may start
SECTIONS = ("Goal", "Done when", "Not asked")
UNREAD = "its blob cannot be read"
FILED = re.compile(r"orders/[0-9]+-[a-z0-9-]+\.md")  # an order; any other file in orders/ never starts
PICKS_LEFT = "mocks and spins left the kernel: the owner's picks run on a pick-sheet page outside it"
def order_title(text):
    """The first '# ' line outside a code fence, else "": the one reading of an order's title."""
    fenced = False
    for line in text.splitlines():
        # A '#' line inside a code fence is example text or a shell comment, not a heading.
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and re.match(r"# \S", line):
            return line[2:].strip()
    return ""
def parse_order(text):
    """Return title, test and worker; refuse bad orders."""
    sections, current, fenced, title = {}, None, False, order_title(text)
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        elif current:
            sections[current].append(line)
    if not title:
        raise Refused("the order has no '# Title' line")
    if "Mocks" in sections or "Spins" in sections:
        raise Refused(PICKS_LEFT)
    for name in SECTIONS:
        if not "\n".join(sections.get(name, [])).strip():
            raise Refused(f"the order's '## {name}' section is missing or empty")
    done_when = "\n".join(sections["Done when"]) + "\n"
    blocks = re.findall(r"^```bash[ \t]*\n(.*?)^```[ \t]*$", done_when, re.M | re.S)
    if len(blocks) != 1:
        raise Refused("the '## Done when' section must hold exactly one fenced bash block")
    if not blocks[0].strip():
        raise Refused("the '## Done when' block is empty")
    # One line, in backticks or not: a name under [workers] in ceo.toml, or a command.
    worker = list(filter(None, (line.strip().strip("`") for line in sections.get("Worker", []))))
    if "Worker" in sections and len(worker) != 1:
        raise Refused("the '## Worker' section must hold one line, a name under [workers] or a command")
    worker = worker[0] if worker else ""
    return title, blocks[0], worker
def with_worker(text, name):
    """The order text naming name on the Worker line parse_order() reads, found as it finds it: the last '## Worker'
    heading outside a fence, however spaced; a text without one gains the section at its end, or before its last
    heading outside a fence when parse_order() reads its end as fenced (a closing fence it does not count, indented)."""
    lines, current, fenced, at, last = text.splitlines(keepends=True), None, False, [], None
    for i, line in enumerate(lines):
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            current, last = line[3:].strip(), i
            at = [] if current == "Worker" else at
        elif current == "Worker" and line.strip().strip("`"):
            at.append(i)
    if not at and fenced and last is not None:
        return "".join(lines[:last] + [f"## Worker\n{name}\n\n"] + lines[last:])
    if not at:
        return text + "\n" * (not text.endswith("\n")) + f"\n## Worker\n{name}\n"
    for i in at:  # one line in a valid order; the rest of a line is its line ending
        lines[i] = name + lines[i][len(lines[i].splitlines()[0]):]
    return "".join(lines)
def parse_plan(text, afters=None):
    """Read landing order and dependencies; omitted concurrency means one order at a time. Given afters, each filed
    plan's numbers and what they wait for, an after may name another plan's order, and no cycle may cross plans."""
    title, limit, orders = "", None, []
    for line in text.splitlines():
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        if line.startswith("at once"):
            if limit is not None or not re.fullmatch(r"at once [0-9]+", line) or int(line[8:]) < 1:
                raise Refused("at once must be one whole number above 0")
            limit = int(line[8:])
        if not line.startswith("- "):
            continue
        found = re.fullmatch(r"- (orders/([0-9]{3})-[a-z0-9][a-z0-9-]*\.md)"
                            r"(?: after ([0-9]{3}(?:, *[0-9]{3})*))?(?: — (\S.*))?", line)
        if not found:
            raise Refused("every '- ' line must name an order, optional after numbers and a sentence")
        path, number, after, sentence = found.groups()
        if any(one["number"] == number for one in orders):
            raise Refused(f"order number {number} occurs twice in the plan")
        orders.append(dict(path=path, number=number, after=(after or "").replace(" ", "").split(",")
                           if after else [], sentence=sentence or ""))
    if not title or not orders:
        raise Refused("a plan needs a '# Title' line and at least one order")
    pending = {one["number"]: set(one["after"]) for one in orders}
    outside = set().union(*pending.values()) - pending.keys()
    graph = {**pending, **{n: afters[n] | pending.get(n, set()) for n in afters}} if afters else pending
    if afters is not None and (missing := outside - graph.keys()):
        raise Refused(f"after {min(missing)} names an order no filed plan lists")
    reach = {number: graph[number] for number in pending}  # an own order, on through what any plan says it waits for
    for _ in graph:
        reach = {number: after.union(*(graph.get(n, ()) for n in after)) for number, after in reach.items()}
    if any(number in after for number, after in reach.items()):
        raise Refused("the plan's after lines make a cycle")
    earlier = set()
    for one in orders:
        if not set(one["after"]) & pending.keys() <= earlier:
            raise Refused("after must name earlier lines of the plan")
        earlier.add(one["number"])
    return dict(title=title, limit=limit or 1, orders=orders)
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
        replaces = re.search(r"^REPLACES: (orders/[^\s]+\.md)\s*$", header, re.M)
        revises = re.search(r"^Revises: (orders/[^\s]+\.md)\s*$", header, re.M)
        round_ = re.search(r"^ROUND: ([0-9]+)\s*$", header, re.M)
        # The result first, then the tombstone, read even beside a result: a sweep saves it before removing the result.
        result = next(filter(None, [read(ceo / "runs" / slug / "result.json"), read(ceo / "swept" / slug)]), {})
        review = read(ceo / "runs" / slug / "review.json")
        picked = bool(result.get("mocks") and result.get("picked"))  # a mock the owner picked, from before mocks left
        orders[path] = dict(replaces=replaces[1] if replaces else "", round=int(round_[1]) if round_ else 1,
                            revises=revises[1] if revises else "", text=text, unread=raw is None,
                            cut=str(Path(path).with_suffix(".cut")) in files or disk and file.with_suffix(".cut").exists(),
                            merged=result.get("merged"), state=result.get("state", ""), picked=picked,
                            reviewed=bool(result.get("head") and not any(result.get(k) for k in ("merged", "attention", "cleared"))
                                          and review.get("verdict") == "survives"
                                          and review.get("commit") == result["head"]),
                            complete=(ceo / "landed-by-hand" / slug).exists() or picked,  # the CEO's yes, on the order its run carries:
                            yes=ceo_merge_pending(result) and result.get("head") or None, rides=(result.get("carries") or {}).get("order"))
    return orders
def order_families(orders):
    """Connected components by number or REPLACES, with one latest round per component."""
    groups, numbers = {}, {}
    for path, row in orders.items():
        groups.setdefault(path, set()).add(path)
        number = re.match(r"([0-9]+)-", Path(path).name)
        links = [row.get("replaces", "")]
        if number:
            links.append(numbers.setdefault(int(number[1]), path))
        for link in filter(None, links):
            joined = groups[path] | groups.get(link, {link})
            for member in joined:
                groups[member] = joined
    families = {}
    for path in orders:
        if path in families:
            continue
        members = groups[path] & orders.keys()
        pending = set(members)
        while pending:
            ready = [p for p in pending if orders[p].get("replaces") not in pending]
            latest = min(ready or pending, key=lambda p: (orders[p]["round"], p))
            pending.remove(latest)
        complete = any(orders[p].get("merged") or orders[p].get("complete") for p in members)
        pending = any(orders[p].get("reviewed") and not orders[p]["cut"] for p in members)
        family = dict(members=members, latest=latest, complete=bool(complete),
                      finished=bool(complete or orders[latest]["cut"] and not pending))
        families.update(dict.fromkeys(members, family))
    return families
def parent_state(orders, families, path):
    """A dependent's parent, path's order family, counted once however many plans list its rounds: ("merged"|"cut", None)
    once finished, ("yes", what a dependent starting carries) while its latest round, not cut, holds the CEO's yes and the
    order that round's run carries, if any, merged, else ("open", None)."""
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
def ended_on_origin(repo, upstream, theirs):
    """The orders origin's main (upstream, in families theirs) ends whatever a folder with local changes shows: it runs
    orders from origin and lags it. A round merged there ends the family, a join or the kernel's fix round (titled as
    routines/fix.md titles it) filed there ends the runs before it, and a cut there ends a run the bug door moved here."""
    for path, family in theirs.items():
        latest, slug = family["latest"], slugify(Path(path).stem)
        ended = latest != path and (re.search(r"-join-[0-9a-f]{7}\.md$", latest) or re.match(
            r"# .*: round [0-9]+, its review's findings fixed$", upstream[latest]["text"], re.M))
        if family["complete"] or ended or upstream[path]["cut"] and read_json(repo / ".ceo" / "runs" / slug / "result.json").get("moved"):
            yield path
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
def order_active(repo, slug, source=None, for_merge=False, cache=None):
    # A run's record names its order file, whose name the slug may not spell; before any run, only the slug is known.
    path = read_json(repo / ".ceo" / "runs" / slug / "result.json").get("order") or f"orders/{slug}.md"
    if source and not order_active(repo, slug, for_merge=for_merge):
        return False  # a run's pinned source may predate a later round's landing or cut
    orders = order_snapshot(repo, source, cache)
    return round_active(orders, order_families(orders), path, for_merge)
def round_active(orders, families, path, for_merge=False):
    """order_active's verdict from one snapshot and its families, for a caller asking of many orders at once."""
    family = families.get(path)
    if family is None:
        return True
    if family["finished"] or orders[path]["cut"] or any(orders[p]["unread"] for p in family["members"]):
        return False  # a round whose blob cannot be read may say anything of its family
    if for_merge and orders[family["latest"]]["cut"] and orders[path].get("reviewed"):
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
    mains = [rev(repo, "refs/heads/main"), source or rev(repo, "refs/remotes/origin/main")] if home is None else [home, source]  # home: both read once
    # One walk and one batch answer every receipt: a git per order grows each reading with every order ever filed.
    mains = list(filter(None, mains))  # rev-list refuses to be asked of none
    reachable = set(git("rev-list", *mains, "--", cwd=repo).stdout.split()) if mains else set()
    # A receipt may give only its commit's first digits, or capitals: git reads those, all in one process.
    short = sorted({said for row in rounds.values() if isinstance(said := row["merged"], str)
                    and re.fullmatch("[0-9a-fA-F]{4,64}", said) and said not in reachable})
    if short:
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
        with contextlib.suppress(Refused):  # a round_cap that cannot be read refuses at the start, which says so
            capped = round_reason(repo, text) if families[path]["latest"] == path else ""
        phase = ("in review" if ("review", slug) in active or row["state"] == "done"
                 and not read.there(folder / "review.json") and not families[path]["finished"] else
                 "running" if ("run", slug) in active or held(ceo / "plan-starts" / slug) else "")
        # The door merges into origin's main, the source read; nobody pulls the folder's main at night.
        orders[path] = dict(row, valid=not invalid, invalid=invalid, capped=capped, phase=phase,
                            merged=isinstance(row["merged"], str) and row["merged"] in reachable,
                            started=run_recorded(repo, slug, read), waiting=read.there(ceo / "waiting" / f"{slug}.json"),
                            filed=filed.get(path) or (0 if source else (repo / path).stat().st_mtime))
    # A plan that cannot be read still holds the orders it lists, and what they wait for: none of them starts alone.
    listing = re.compile(r"^- (orders/([0-9]+)-[a-z0-9-]+\.md)(?!\S)(?: after ([0-9]{3}(?:, *[0-9]{3})*))?", re.M)
    lines = listing.findall("\n".join(texts.values()))
    members, plans = sorted({path for path, _, _ in lines}), {}
    afters = {n: set(re.findall("[0-9]{3}", " ".join(a for _, m, a in lines if m == n))) for _, n, _ in lines}
    for path, text in texts.items():
        try:
            plans[path] = parse_plan(text, afters)
        except Refused as why:
            plans[path] = dict(title=Path(path).stem, orders=[], limit=1, error=UNREAD if path in unread else str(why),
                               listed=[one[0] for one in listing.findall(text)], sentences=re.findall(
                                   r"^- orders/[0-9]+-[a-z0-9-]+\.md(?!\S)(?: after [0-9, ]*[0-9])? — (\S.*)", text, re.M))
    for path in orders if unread else ():
        if not families[path]["members"] & set(members):
            orders[path].update(valid=False, invalid=orders[path]["invalid"] or f"`{min(unread)}` may list it, and {UNREAD}")
    return dict(plans=plans, orders=orders, members=members, rounds=rounds)
def decide_plans(snapshot):
    """Select starts in landing order and show states from a restartable, file-derived snapshot; alone, the latest
    round of each filed family no plan lists, oldest filed first; capped, rounds over round_cap, which hold no slot
    and start() says why once; invalid, orders alone or in a plan, due or not, that cannot be read."""
    orders, plans = snapshot["orders"], snapshot["plans"]
    families = order_families(orders)
    merged, cut, phases, started = {}, {}, {}, {}
    for path, family in families.items():
        latest = family["latest"]
        merged[path] = family["complete"]
        cut[path] = orders[latest]["cut"] and family["finished"] and not any(
            orders[p].get("merged") or orders[p].get("complete") for p in family["members"] if p != latest)
        phases[path] = "" if family["complete"] else next((orders[p]["phase"] for p in sorted(
            family["members"]) if orders[p]["phase"]), "")
        started[path] = family["finished"] or orders[latest]["started"]
    states, candidates, unreadable, owners, used, targets, carries, graph = {}, [], [], {}, {}, {}, {}, {}
    for one in (one for plan in plans.values() for one in plan["orders"]): graph.setdefault(one["number"], set()).update(one["after"])
    ancestry = functools.cache(lambda n: graph.get(n, set()).union(*map(ancestry, graph.get(n, ()))))  # by every plan listing it; parse_plan bars cycles
    for name, plan in plans.items():
        rows = plan["orders"]
        for path in plan.get("listed", ()):  # an unreadable plan owns what it lists, and offers none
            owners.setdefault(families[path]["latest"] if path in families else path, []).append(name)
        used[name] = sum(bool(phases.get(one["path"])) for one in rows)
        for one in rows:
            number, path, ancestors = one["number"], one["path"], ancestry(one["number"])
            # An order of another plan: every path a filed plan lists under its number, read or not.
            before = [row for row in rows if row["number"] in ancestors] + [dict(number=p[7:10], path=p) for p in
                      snapshot["members"] if p[7:10] in ancestors and all(p[7:10] != r["number"] for r in rows)]
            blocked = next((row["number"] for row in before if cut.get(row["path"])), "")
            # One unmerged order family before it, once by its latest round, holding the CEO's yes: it starts on that work (StartsAtYes).
            unmerged = {families.get(row["path"], {}).get("latest", row["path"]) for row in before if not merged.get(row["path"])}
            carry = parent_state(orders, families, *unmerged)[1] if len(unmerged) == 1 else None
            waiting = "" if carry else next((row["number"] for row in before if not merged.get(row["path"])), "")
            own = orders.get(path, {})
            target = targets[name, path] = families[path]["latest"] if path in families else path
            if carry and not blocked: carries[target] = carry
            # Where its family stands comes before what its own round recorded: a merged or cut family ended it.
            states[name, path] = ("cut" if own.get("cut") else "merged" if merged.get(path) else "cut" if cut.get(path) else
                                  own.get("phase") or own.get("state") or ("blocked by cut " + blocked if blocked else
                                  "not in orders/" if path not in orders else "waiting for " + waiting if waiting else ""))
            owners.setdefault(target, []).append(name)
            if (not (cut.get(path) or started.get(path) or phases.get(path)) and target in orders  # says why, due or not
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
                                "over round_cap" if target.get("capped") else "waiting for its plan's slot")
    members = set(snapshot["members"])
    for path in snapshot["members"]:
        members.update(families.get(path, {}).get("members", ()))
    alone = sorted((path for path, family in families.items() if path == family["latest"] and path not in members
                    and not (started[path] or phases[path] or orders[path]["cut"] or orders[path].get("waiting"))),
                   key=lambda path: (orders[path].get("filed", 0), path))
    invalid = list(dict.fromkeys([*(path for _, path in unreadable),  # never eligible, due in a plan or alone: it says why
                                  *(path for path in alone if not orders[path].get("valid"))]))
    capped = [path for path in dict.fromkeys([*(path for _, path in candidates), *alone])
              if orders[path].get("capped") and path not in invalid]
    return dict(start=starts, alone=[path for path in alone if path not in capped + invalid], capped=capped,
                invalid=invalid, states=states, targets=targets, members=sorted(members), carries=carries)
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
def round_reason(repo, text):
    """Why the round named in the order's header cannot start, or an empty string."""
    found = re.search(r"^ROUND:[ \t]*(\d+)[ \t]*\r?$", text.split("\n## ", 1)[0], re.M)
    cap = settings(repo).get("round_cap", 3)
    if type(cap) is not int or cap < 1:
        raise Refused("round_cap in ceo.toml must be a positive integer")
    return f"`ROUND: {found[1]}` exceeds `round_cap` {cap}" if found and int(found[1]) > cap else ""
def ran_before(repo, slug):
    """Why a run of slug cannot begin, a worktree, record or branch of a run before it being there, or an empty
    string: none is, or its worker met an api error and it runs again in its worktree."""
    ceo = repo / ".ceo"
    if read_json(ceo / "runs" / slug / "result.json").get("state") == "retry":
        return ""
    for path in (ceo / "wt" / slug, ceo / "runs" / slug):
        if path.exists() and (path != ceo / "runs" / slug or run_recorded(repo, slug)):
            return f"this order has run before: {path.relative_to(repo)} exists"
    return f"this order has run before: its branch order/{slug} exists" if rev(repo, f"refs/heads/order/{slug}") else ""
def at_work(repo, read=read_json):
    """(kind, slug, lock) of each run and review at work: its record is still to make, and
    a process holds its lock or, of a run, a process group it started lives."""
    ceo = repo / ".ceo"
    for kind, record in RECORD.items():
        for lock in sorted((ceo / "locks").glob(f"*.{kind}")):
            if to_make(ceo / "runs" / lock.stem / record, read) and (
                    held(lock) or kind == "run" and groups_alive(read(lock.with_suffix(".json")))):
                yield kind, lock.stem, lock
