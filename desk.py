"""The owner's status and answer commands over what the kernel records: the one line and the rows."""
import json, re, sys
from collections import Counter
from pathlib import Path

import ceo_scale
from ceo_tick import (JOIN_CAP, WRITTEN_WRONG, Refused, agents, asked_choices, asks_owner, awake, bug_of, ceo_asks, ceo_decisions, claude_home, events, git,
                      groups_alive, held, join_count, now, once, order_reading, origin, own_family, read_json, round_active, toplevel, waiting_row, write_json)
def rows(repo, read=read_json, cut=None, mains=None, source=None, cache=None, live=None):
    """One row for each order the kernel keeps a record of in repo: first those waiting for the owner's word,
    the oldest first, as their waiting rows were written; then the others, the newest first. Each says its
    state, one sentence from its title, what happens to it now in plain words, and since when. Live: the agents
    at work now (else read here), so an order a live agent works on, as the door merging it, counts as running."""
    ceo, remote, cache = repo / ".ceo", origin(repo), {} if cache is None else cache  # one reading of the orders for every row
    slugs = {path.name for path in (ceo / "runs").glob("*") if path.is_dir()}
    slugs |= {path.stem for path in (ceo / "waiting").glob("*.json")}
    # By name first, so that rows of one time keep one order whatever the hash seed of this process.
    working = {one["slug"]: one["role"] for one in (agents(repo, read) if live is None else live) if one.get("slug")}
    found = sorted((row(repo, slug, remote, read, cut, mains, source, cache, working.get(slug)) for slug in sorted(slugs)), key=lambda one: one["since"] or "", reverse=True)
    for one in found:  # a round its own family went on from holds nothing: its later round says how the work stands, unless the door still merges it
        if one["state"] not in ("needs attention", "queued") or not one["order"]: continue
        orders, families = order_reading(repo, source, cache, source is None, read)
        if not round_active(orders, families, one["order"], for_merge=True) and (latest := own_family(orders, families[one["order"]], one["order"])["latest"]) != one["order"]:
            one.update(state="finished", detail=f"its work went on as {latest}")
    waiting = sorted((one for one in found if one["state"] == "waiting"), key=lambda one: str(one["since"] or ""))
    return waiting + [one for one in found if one["state"] != "waiting"]
def row(repo, slug, remote, read, cut, mains, source=None, cache=None, role=None):
    ceo, run = repo / ".ceo", repo / ".ceo" / "runs" / slug
    result, review, meta = map(read, (run / "result.json", run / "review.json", ceo / "locks" / f"{slug}.json"))
    waiting = waiting_row(ceo / "waiting" / f"{slug}.json", read)
    title = str(result.get("title") or waiting.get("title") or meta.get("title") or slug)
    order = result.get("order") or waiting.get("order") or meta.get("order")
    times = [meta.get("started"), result.get("ended"), review.get("ended"), result.get("cleared")]
    one = {"slug": slug, "order": order, "sentence": title if title[-1:] in ".!?" else f"{title}.",
           "since": max(filter(None, times), default=None)}
    # A CEO's question waits for the owner's word; the kernel's own, its CEO's, show what the run's records say.
    if asks_owner(waiting):
        answer = read(ceo / "answers" / f"{slug}.json")
        return {**one, "since": waiting.get("time") or one["since"], "state": "waiting",  # since it was asked
                "question": waiting.get("question"), "detail": waiting.get("detail"),
                "answered": answer.get("choice") if answer else None, "choices": asked_choices(waiting),
                **ceo_asks.board(waiting, {one.stem: read(one) for one in (ceo / "waiting").glob("*.json")}, slug)}
    state, detail = situation(repo, slug, order, result, review, meta, remote, cut, mains, read, source, cache)
    if role and state not in ("finished", "waiting", "in progress"):  # its records lag the live agent at work on it, as a CEO's merge over a failed review
        state, detail = "in progress", {"door": "it is being merged", "worker": "a worker is building it"}.get(role, f"a {role} works on it")
    return {**one, "state": state, "detail": " ".join(str(detail).split()).rstrip(".")}
def kernel_round(repo, slug, order, result, meta, read=read_json, source=None, cache=None):
    """Whether the kernel will file the next round for a written-wrong failure, so its CEO drafts none."""
    if (result.get("state") != "failed" or not str(result.get("reason")).startswith(WRITTEN_WRONG) or not order or ceo_decisions.unnamed(repo)
            or getattr(read, "there", Path.exists)(repo / ".ceo" / "waiting" / f"{slug}.json") or any(read(p).get("decision") in ("round", "revise", "cut")
            and read(p.with_name("stall.json")).get("slug") == slug for p in (repo / ".ceo" / "decisions").glob("*/applied.json"))): return False
    (orders, families), cap = order_reading(repo, source, cache, source is None, read), ceo_decisions.round_cap(repo)
    return (order in orders and round_active(orders, families, order) and not ((named := bug_of(orders, order)) and named[2] == "reproduce")
            and join_count(orders, families[order]["members"]) <= JOIN_CAP and type(cap) is int and 1 <= orders[order]["round"] + (not ceo_decisions.unbuilt({"result.json": result, "lock.json": meta})) <= cap)
def situation(repo, slug, order, result, review, meta, remote, cut=None, mains=None, read=read_json, source=None, cache=None):
    """(state, what happens now) of an order, as its records say; cut: the cut markers of the commit read, else the folder's; mains: its tips, one of which must hold a merge."""
    if order and (str(Path(order).with_suffix(".cut")) in cut if cut is not None else (repo / order).with_suffix(".cut").exists()):
        return "finished", "cut; no more work goes into it"
    if not result:
        alive = held(repo / ".ceo" / "locks" / f"{slug}.run") or groups_alive(meta)
        return ("in progress", "a worker is building it") if alive else ("stopped", "cut off; the next tick settles it")
    if result.get("state") == "waiting":  # its owner's pick, of mocks or spins, from before they left the kernel
        return "needs attention", f"{'mocks' if result.get('mocks') else 'spins'} left the kernel, so its pick is taken no more: cut it"
    if result.get("state") != "done":
        if kernel_round(repo, slug, order, result, meta, read, source, cache):
            return "queued", f"the kernel will file the next round; {result['reason']}"  # by a tick: no process works on it now
        return "needs attention", result.get("reason") or "its test does not pass"
    if result.get("mocks"):
        return "finished", f"mock {result['picked']} picked; branch {result['branch']} kept for a new order"
    if result.get("attention"):
        return "needs attention", f"it cannot be merged: {result['attention']}"
    if result.get("merged") and (mains is None or any(git("merge-base", "--is-ancestor", result["merged"], tip, cwd=repo).returncode == 0 for tip in mains)):
        return "finished", "merged into main"
    verdict, found = review.get("verdict"), sum(bool(finding.get("counts")) for finding in review.get("findings", []))
    if verdict == "fails": return "needs attention", f"a fresh reviewer found {found} problem{'s' * (found != 1)}"
    if verdict == "blocked": return "needs attention", f"its review is blocked: {review.get('reason')}"
    if verdict == "survives": return ("queued", "reviewed; it is merged next") if remote else ("finished", "reviewed; with no origin, it is merged by hand")
    # Running only while a reviewer holds its lock; else it waits for the next tick to start one.
    if held(repo / ".ceo" / "locks" / f"{slug}.review"): return "in progress", "a fresh reviewer checks it"
    return "queued", "a fresh reviewer is started next"
def line(repo, found, unread=0, holding=False, scale=None):
    """The repository's one line: what runs, waits for the owner, needs attention, whether its tick holds
    the machine awake, code size against its limit, or what cannot be read."""
    count = Counter(one["state"] for one in found)
    said = [f"{count[state]} {words}" for state, words in (("in progress", "running"), ("queued", "queued"), ("stopped", "stopped"), ("waiting", "waiting for you"), ("needs attention", "held")) if count[state]]
    lost = [f"{unread} unreadable line{'s' * (unread != 1)} in .ceo/events.jsonl"] if unread else []
    hold = ["holding the machine awake"] if holding else []
    code = [f"code {scale['lines']:,} / {scale['limit']:,} lines"] if scale is not None else []
    return " · ".join([repo.name, *(said or ["nothing running"]), *hold, *code, *lost])
def memory(repo):
    """repo's LESSONS.md, then the index of the Claude Code notebook its main folder and worktrees share, each
    over what a session loads, 200 lines or 25,000 bytes; read, never written. A missing file is not over."""
    common = (repo / git("rev-parse", "--git-common-dir", cwd=repo).stdout.strip()).resolve()
    main = common.parent if common.name == ".git" else repo  # its metadata kept apart (--separate-git-dir)
    notebook = claude_home() / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(main)) / "memory" / "MEMORY.md"
    sizes = [{"file": str(path), "lines": len(data.splitlines()), "bytes": len(data)}
             for path in (repo / "LESSONS.md", notebook) for data in [path.read_bytes() if path.is_file() else b""]]
    return [one for one in sizes if one["lines"] > 200 or one["bytes"] > 25000]
def too_long(one):
    """What status and the board say of a file memory() lists."""
    return (f"{Path(one['file']).name} is {one['lines']:,} line{'s' * (one['lines'] != 1)} and {one['bytes']:,} bytes, "
            f"over the 200 lines or 25,000 bytes a session loads: only its top loads ({one['file']})")
def answer(repo, slug, choice, comment=None):
    """Write the owner's, or its CEO's, choice for a waiting row that holds choices where the tick reads it,
    .ceo/answers/<slug>.json in its repository, from `ceo.py answer`; refuse any other row or choice. Return what was sent."""
    asked = asked_choices(next((read_json(path) for path in (repo / ".ceo" / "waiting").glob("*.json") if path.stem == slug), {}))
    if not asked:
        raise Refused(f"no row {slug} waits for your word in {repo.name}")
    if (chosen := next((one for one in asked if str(one["pick"]) == str(choice)), None)) is None:
        raise Refused(f"{choice} is not a choice of {slug}, whose choices are " + ", ".join(str(one["pick"]) for one in asked))
    if chosen.get("ask") and not (comment or "").strip():  # an answer to a CEO is its words
        raise Refused(f"{chosen['text']} needs your words: --comment \"<text>\"")
    (answers := repo / ".ceo" / "answers").mkdir(exist_ok=True)
    write_json(answers / f"{slug}.json", {"pick": chosen["pick"], "choice": chosen["text"], "time": now(),
                                          **({"comment": comment} if comment else {})})
    return f"sent {chosen['pick']} ({chosen['text']}) for {slug}; the next tick takes it"
def main(args):
    """`status` and `answer`, as ceo.py dispatches them."""
    repo = toplevel()
    if args.command == "answer":
        print(f"ceo: {answer(repo, args.slug, args.choice, args.comment)}.")
        return 0
    # --json: the rows, the agents at work now, the hold, the memory over what a session loads
    live = agents(repo, read := once())
    found, holding, over, scale = rows(repo, read, live=live), awake(repo), memory(repo), ceo_scale.reading(repo)
    red = ("\033[31m{}\033[0m" if sys.stdout.isatty() else "{}").format  # red only on a terminal
    print(json.dumps({"rows": found, "agents": live, "awake": holding, "memory": over,
                      **({"code": scale} if scale is not None else {})}, indent=2, ensure_ascii=False) if args.json
          else "\n".join([line(repo, found, events(repo)[1], holding, scale), *(red(too_long(one)) for one in over)]))
    return 0
