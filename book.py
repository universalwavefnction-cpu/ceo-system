"""The CEO's book, the status file's `book` (board.py): each step of each open keyed intent in one of five states, read from
the board's rows and `Serves:` answers, the share built, and book.jsonl's records on main (design/the-book/contract.md)."""
import re
from ceo_base import Path, Refused, blob, datetime, git, json, now, os, read_json, rev, timezone, write_json
from ceo_records import record_on_main
from ceo_serves import his_words, intent_texts, map_keys, map_plans, stamp_wishes, unanswered, unanswered_line, wishes_of
from tools.score import utc
from book_count import _ended, attach, built_by, families_of
from ceo_trial import opens_of, rows_of, try_link, use_told
import book_check, book_pin, ceo_press, ceo_trial
NEEDS, OLD_NEEDS, INTENT = ("taste", "blocker", "try"), ("login", "eye", "word"), re.compile(r"intents/[^/]+\.md")  # what only the owner can do; an intent path
FLAGS = ("--intent", "--used", "--build")  # what may end `ceo.py need`'s words, each with its value
USE = " --used <what you used and saw> --build <commit>"  # what a prompt adds to a try's words
def need_row(kind, nid, what, at, base, intent=None, shows="", used=None, build=None):
    """The one gate for writing a need row to book.jsonl: only taste, blocker or try, never any other kind; only a try shows a link,
    and each try says what its CEO used, where, for how long and what was seen, and on which commit of main."""
    if kind not in NEEDS:
        raise Refused(f"a need is taste, blocker or try, never `{kind}`: only what the owner alone can do reaches him")
    if kind != "try" and shows: raise Refused(f"only a try carries a link, never a `{kind}`")
    if kind != "try" and (used, build) != (None, None): raise Refused(f"only a try says what was used, never a `{kind}`")
    if kind == "try" and not use_told(used, build):
        raise Refused("a try says what you used, where, for how long and what you saw: `--used` and one line of 10 to 1,000 characters, then `--build` and the commit of main you used")
    return {"need": kind, "id": nid, "what": what, **({"intent": intent} if intent else {}), **({"shows": shows} if shows else {}),
            **({"used": used, "build": build} if kind == "try" else {}), "at": at, "main": base}
def book_text(repo, base):
    """book.jsonl's exact bytes in base, or "" when absent; refuses when unreadable or not a regular blob."""
    seen = git("ls-tree", "-z", base, "--", "book.jsonl", cwd=repo, text=False)
    if seen.returncode or seen.stdout and (seen.stdout.split(b" ", 2)[:2] not in ([b"100644", b"blob"], [b"100755", b"blob"])
            or (raw := git("cat-file", "blob", f"{base}:book.jsonl", cwd=repo, text=False)).returncode):
        raise Refused("book.jsonl cannot be read")
    return raw.stdout.decode("utf-8", "surrogateescape") if seen.stdout else ""
def with_rows(old, rows):
    """book.jsonl's text old with rows after it, every byte of old kept: a last line cut short is ended first."""
    return old + "\n" * (old[-1:] not in ("", "\n")) + "".join(json.dumps(row, ensure_ascii=False).encode("utf-8", "backslashreplace").decode() + "\n" for row in rows)  # a lone surrogate stays an escape
def add_rows(repo, what, rows_for, keep=()):
    """Append to book.jsonl on main the rows rows_for(base, its text there) gives, as (rows, message, result): the result; nothing when none."""
    def change(base):
        rows, message, result = rows_for(base, old := book_text(repo, base))
        return ({"book.jsonl": with_rows(old, rows)}, message, result) if rows else None
    return record_on_main(repo, what, change, keep)
def told(write, *args):
    """write(*args), a write of the tick's own to main: what it saved is said, and so is its refusal, never raised into the pass."""
    try:
        if saved := write(*args): print(f"ceo: {saved} recorded on main.", flush=True)
    except Refused as why: print(f"ceo: refused: {why}.", flush=True)
def json_rows(text):
    """Each row of book.jsonl's text that is an object with a string `at` and a hex `main`, in order; any other line is dropped."""
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):  # never splitlines(): U+2028 may be in words
        try: row = json.loads(line, parse_constant=int)  # int() refuses NaN and Infinity, which are no JSON
        except (ValueError, RecursionError): continue
        if (isinstance(row, dict) and isinstance(row.get("at"), str) and isinstance(row.get("main"), str)
                and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", row["main"])): yield row
def book_rows(repo, main, text=None):
    """book.jsonl's rows in main, in order, each with a string `at`, a hex `main` and one record: a say (its intent `line`, the
    scribe's `by`), a need or a done; a blank say is none, as the roll call reads it (str.strip)."""
    rows = []
    for row in json_rows((blob(repo, main, "book.jsonl") if main else "") if text is None else text):
        said = (() if "line" in row and not INTENT.fullmatch(str(row["line"])) else ("say", *("line",) * ("line" in row), *("by",) * (
            row.get("by") == "scribe"))) if isinstance(row.get("say"), str) and row["say"].strip() else ("done",) if type(row.get("done")) is int else ("need", "id", "what", *("intent",) * (
            isinstance(row.get("intent"), str) and bool(INTENT.fullmatch(row["intent"]))), *("shows",) * (row.get("need") == "try" and isinstance(
            row.get("shows"), str) and bool(row["shows"]) and try_link(row["shows"]) == row["shows"]), *("used", "build") * (
            row.get("need") == "try" and use_told(row.get("used"), row.get("build")))) if row.get("need") in (*NEEDS, *OLD_NEEDS) and type(row.get("id")) is int and isinstance(row.get("what"), str) else ()
        rows += [{key: row[key] for key in (*said, "at", "main")}] if said else []
    return rows
def open_needs(rows):
    """The needs in rows still open, and the next need's id: one above every id ever given, so a closed one is never used again."""
    needs, shut = [r for r in rows if "need" in r], {r["done"] for r in rows if "done" in r}
    return [r for r in needs if r["id"] not in shut], max((r["id"] for r in needs), default=0) + 1
def draft_rows(repo, ref):
    """book.jsonl's draft rows in ref, in order, each with only its nine keys, every other row dropped."""
    keys = ("draft", "kind", "model", "effort", "limit", "turns", "ended", "at", "main")
    return [{k: row[k] for k in keys} for row in json_rows(blob(repo, ref, "book.jsonl") if ref else "")
            if all(k in row for k in keys) and isinstance(row["draft"], str) and isinstance(row["model"], str)
            and row["kind"] in ("foundation", "frontend", "hard", "clear") and row["ended"] in ("finished", "limit", "failed")
            and (row["effort"] is None or isinstance(row["effort"], str)) and all(row[k] is None or type(row[k]) is int for k in ("limit", "turns"))]
def write(repo, kind, words, read=None):
    """`ceo.py say` (kind None) and `ceo.py need <kind>|done`: the row appended to book.jsonl on main; its `main` the commit it is
    written on, or the merge base of it and read, the main the writer's words were read at. A try shuts its intent's earlier ones."""
    parts, flags = list(words), {}
    while kind in NEEDS and len(parts) > 1 and parts[-2] in FLAGS and parts[-2] not in flags: flags[parts[-2]], parts = parts[-1], parts[:-2]
    if kind in NEEDS and any(p in FLAGS for p in parts): raise Refused("each of `--intent`, `--used` and `--build` comes once, last, followed by its one value")
    if (intent := flags.get("--intent")) is not None and not INTENT.fullmatch(intent): raise Refused("`--intent` comes once, last, followed by one path `intents/<name>.md`")
    what = " ".join(parts)
    if not what.strip() or len(what) > 300 or what.splitlines() != [what] or re.search("[\ud800-\udfff]", what):
        raise Refused("the words must be one line of 1 to 300 characters")
    if kind is None and re.search(r"\d\s*%|\bpercent\b", what, re.I): raise Refused("a sentence never holds a percentage: the book counts")
    if kind is None and (len(what.strip()) < 10 or what.lstrip().startswith("-")): raise Refused("a sentence is at least 10 characters and never starts with a dash")
    def rows_for(base, old):
        if intent:
            tree, opened = book_check.intents_at(repo, base)
            if intent not in tree: raise Refused(f"`{intent}` is no intent on main")
            if intent not in opened: raise Refused(f"`{intent}` is closed: a need names an open intent")
        waiting, nid = open_needs(book_rows(repo, base, old))
        if kind == "done" and what not in {str(r["id"]) for r in waiting}: raise Refused(f"`{what}` is no open need")
        if (seen := read and git("merge-base", read, base, cwd=repo).stdout.strip()) == "": raise Refused("the main the writer read shares no commit with the main it is written on")
        at, mark, build, trial = now(), seen or base, flags.get("--build"), None
        if kind == "try": build, trial = ceo_trial.handed(repo, base, build, intent)
        shows = (try_link(what) or trial and try_link(trial["how_to_open"]) or "") if kind == "try" else ""
        entry = {"say": what, "at": at, "main": mark} if kind is None else {"done": int(what), "at": at, "main": mark} if kind == "done" else need_row(
            kind, nid, what, at, mark, intent, shows, flags.get("--used"), build)
        stale = [r["id"] for r in waiting if intent and kind == r["need"] == "try" and r.get("intent") == intent]
        return [*({"done": n, "at": at, "main": mark} for n in stale), entry], f"The book: {kind or 'say'}", json.dumps(entry, ensure_ascii=False)
    return add_rows(repo, "the book's row", rows_for)
def cannot_start(snapshot):
    """{number: why} of the work the tick will not start: a family's latest round refused at the door, past round_cap, in a refused plan or after a cut one."""
    from ceo_orders import decide_plans, order_families
    orders, families, num = snapshot["orders"], order_families(snapshot["orders"]), lambda path: Path(path).name.split("-")[0]
    bad = {num(f["latest"]): f"`{name}`: {plan['error']}" for name, plan in sorted(snapshot["plans"].items(), reverse=True) if plan.get("error")
           for p in plan.get("listed", ()) if (f := families.get(p)) and not f["finished"]}
    why = {num(p): o["invalid"] or o["capped"] for p, f in families.items() if p == f["latest"] and not f["finished"]
           and ((o := orders[p])["invalid"] or o["capped"])}
    return {**bad, **why, **{num(p): f"it waits on cut order {s[15:]}" for (_, p), s in decide_plans(snapshot)["states"].items() if s.startswith("blocked by cut ")}}
def tally(one, ends, stopped=None, unbooked=None, needs=(), rounds=None, owed=None, moved=None):
    """An open map, its keyed steps each in the first state that holds of its key's rows, ends their words. A finishing merge
    builds its step once none of its orders is open and, where it holds a `Proof:`, the step's last run passed (`proven`); one waiting
    on that alone goes to owed: (intent, key, command, its failed row or None, whether it is a step). A step no live order serves,
    `<words> built by <order>`, is built once that order landed in rounds (book_count.built_by). A key on two steps ticks neither.
    An open map carries `unproven`: when _ended() with a step built, its proof lines not passed (ceo_trial.unproven, which adds to owed
    and asks moved); when it reads built, each line of his words with no answer (ceo_serves.unanswered); and when built and `unused`,
    that no standing try says its CEO used the build."""
    steps, families = [], families_of(rounds) if rounds else []
    held = [piece["key"] for stage in one["stages"] for piece in stage.get("pieces", ())]
    for stage in one["stages"]:
        for key, text, runs in ((piece["key"], piece["line"], piece.get("ran", ())) for piece in stage.get("pieces", ()) if piece["key"]):
            rows = [dict(r, ends=ends.get(r["number"], "part"), **({"state": "cannot start", "why": (stopped or {})[r["number"]]} if r["state"] == "queued"
                         and r["number"] in (stopped or {}) else {})) for r in {r["number"]: r for r in stage["orders"] if r["number"] and r.get("piece") == key}.values()]
            live, dropped = [r for r in rows if r["state"] != "cut"], len(text) > 4 and text[:2] == text[-2:] == "~~"
            done = [r for r in live if r["ends"] == "finishes" and r["state"] == "landed" and r.get("how") == "merged"]
            if bad := done and not dropped and not any(r.get("commit") for r in done):
                if unbooked is not None: unbooked.append(dict(kind="built without merge", intent=one["intent"], key=key, orders=[r["number"] for r in done]))
            twin = done and held.count(key) > 1  # which of its steps the merge built, no record tells
            command = next((r["proof"] for r in sorted(done, key=lambda r: r.get("merged_at") or "", reverse=True) if r.get("proof")), "")
            ran = next((one for one in runs if command in ("", one["proof"])), None)  # another command proves nothing of a step with its own
            settled, proven = all(r["state"] == "landed" for r in live), bool(ran and ran["result"] == "passed")
            waits = bool(command and settled and not proven and not bad and not dropped)  # on its proof alone
            if waits and owed is not None: owed.append((one["intent"], key, command, ran, True))
            done = done and settled and not waits and not twin or not dropped and not live and bool(rounds) and built_by(rounds, families, text, key[1:], False)
            state = "dropped" if dropped else "stuck" if bad else "built" if done else (
                "building" if waits and not ran or any(r["state"] in ("building", "in review", "queued") for r in live) else "stuck" if live else "not started")
            why = (None if state != "stuck" else
                   "record" if bad or twin or waits and ran.get("shared") or any(r["ends"] == "finishes" and r["state"] == "landed" and r.get("how") == "by hand" for r in live) else
                   "stopped" if any(r["state"] in ("held", "cannot start") for r in live) else "unfinished" if waits else
                   ("answer" if one["intent"] in (needs or ()) else "unfinished") if all(r["state"] == "landed" and r["ends"] != "finishes" for r in live) else "unnamed")
            steps.append({"key": key, "text": text[2:-2] if dropped else text, "state": state, **({"why": why, "mover": "owner" if why == "answer" else "ceo"} if why else {}), **({"proven": proven} if state == "built" else {}),
                          "orders": [{k: r.get(k) for k in ("number", "title", "state", "ends", "commit", "merged_at", *(k for k in ("why", "behind") if k in r))} for r in rows]})
    total, said = sum(s["state"] != "dropped" for s in steps), {s["state"] for s in steps}
    built = sum(s["state"] == "built" for s in steps)
    unkeyed = sum(not r.get("piece") and r["state"] not in ("landed", "cut") and not (len(r["title"]) > 4 and r["title"][:2] == r["title"][-2:] == "~~")
                  for stage in one["stages"] for r in stage["orders"]) if one.get("open") else 0  # unkeyed Map rows, unfinished: the phone keeps an open intent
    wishes = wishes_of(one.get("wishes"), steps)
    unproven = ceo_trial.unproven(one, owed, needs or (), moved) if built and one.get("open") and _ended(one, steps) else []
    unproven += unanswered(wishes) if one.get("open") and built == total else []
    if one.get("open") and one.get("unused") and built and _ended(one, steps) and not unproven:  # its CEO's turn: nothing else is owed
        unproven.append(dict(key="", line="its CEO has not used this build yet", state="not used", mover="ceo", said=""))
    return dict(intent=one["intent"], title=one["title"], percent=100 * built // total if total else None, built=built, total=total,
                state=next((w for w in ("building", "stuck") if w in said), "built" if built == total else "next in line"), steps=steps,
                **({"unkeyed": unkeyed} if unkeyed else {}), **({"unproven": unproven} if unproven else {}), **({"wishes": wishes} if wishes else {}))
QUIET = "- `{}` has had nothing filed, cut or merged for 14 days: close it, or file what comes next"
def map_at(repo, commit, path):
    """The Map of path, an open intent of commit (None when it is not one), drawn there, with its wave and each order's word."""
    import board  # it imports this file
    tree, opened = book_check.intents_at(repo, commit)
    if path not in opened: return None, {}, {}
    drawn, waved, _, ends = board.drawing(repo, commit, tree, opened, rev(repo, "refs/heads/main"))
    return next((one for one in drawn if one["intent"] == path), None), waved, ends
def close_built(repo, timeout=1800, cache=None):
    """Each tick: start the proofs due, a process of their own; name unanswered lines of `## His words` in STATUS.md; close each
    keyed intent all built or dropped (if built, once each wish is answered, each proof line of its Map, then its trial, passed, and
    its CEO used the build; a `Try: none` one with neither trial nor use); put one quiet for 14 days to its CEO once."""
    import board
    from ceo_tick import open_intents, record_on_main, stamp
    (main, tree, intents, home), idle = open_intents(repo), read_json(kept := repo / ".ceo" / "idle.json")
    if not main or not idle and not any(map_keys(t) or his_words(t) for p in intents for t in (blob(repo, main, p),)):
        if main: stamp_wishes(repo, ())
        return  # no Map is keyed and no words wait: read no more
    (drawn, waved, keyed, ends), was = (read := board.drawing(repo, main, tree, intents, home, cache)), dict(idle)
    if ceo_trial.due_proofs(repo, (main, *read)): ceo_trial.detached(repo, "proofs", "proof", "--due", "--timeout", str(timeout))
    ready = lambda m, i: _ended(m, i["steps"]) and not ceo_trial.owes(i)  # for its trial, then its CEO's use
    unsaid = []
    for one, path in ((m, m["intent"]) for m in drawn if m["open"]):
        info = tally(one, ends, waved["stopped"], rounds=waved["rounds"])
        unsaid += [unanswered_line(path, w) for w in info.get("wishes", ()) if not w["answered"]]
        if path not in keyed: continue
        rows, built = rows_of(one), info["built"]
        got = git("log", "-1", "--format=%ct", main, "--", path, *(f"orders/{n}-*" for n in {r["number"] for r in rows if r["number"]}), cwd=repo).stdout.strip()
        last = max(([int(got)] if got.isdecimal() else []) + [int(u.timestamp()) for r in rows if (u := r.get("merged_at") and utc(r["merged_at"]))], default=None)
        if path in idle and idle[path] != last: stamp(repo, remove=[QUIET.format(path)]); del idle[path]  # it moved: a later quiet is said again
        if ready(one, info) and not ceo_trial.tried(repo, one, built, main, waved):
            if not ceo_trial.running(repo) and ceo_trial.due(repo, path, main, rows, waved): ceo_trial.start(repo, path)
            else: told(ceo_trial.refile, repo, path, main, rows, waved)
            continue
        if ready(one, info) and "unproven" not in info:
            def change(base, path=path, text=blob(repo, main, path)):
                done = path[:-3] + ".closed"
                if any(n.startswith(done + "/") for n in book_check.intents_at(repo, base)[0]) or blob(repo, base, path) != text: return None
                fresh, now_waved, now_ends = map_at(repo, base, path)
                count = tally(fresh, now_ends, now_waved["stopped"], rounds=now_waved["rounds"]) if fresh else {}
                if not fresh or not ready(fresh, count) or "unproven" in count or not ceo_trial.tried(repo, fresh, count["built"], base, now_waved): return None
                proved = " and every proof line passed" * bool(count["built"] and any(s["proof"] for s in fresh["stages"]))
                quiet = "; closed without a try: nothing in it for the owner to open" * bool(fresh.get("no_try"))
                return {done: f"Built and closed by the tick at {now()} on {base}: every step is built or dropped{proved}{quiet}.\n"}, f"Close {path}: built on {base}", done
            told(record_on_main, repo, f"the done record of {path}", change)
            continue
        if last is not None and datetime.now(timezone.utc).timestamp() - last > 14 * 86400 and path not in idle:
            stamp(repo, [QUIET.format(path)]); idle[path] = last
    for path in [p for p in idle if p not in keyed or not any(m["open"] for m in drawn if m["intent"] == p)]:  # closed: never quiet
        stamp(repo, remove=[QUIET.format(path)]); del idle[path]
    stamp_wishes(repo, unsaid)
    if idle != was: write_json(kept, idle)
def since(repo, old, main):
    """Commits changing anything but book.jsonl, and merges, on main's first-parent line after old; None if git refuses."""
    def count(*more):
        got = git("rev-list", "--count", "--first-parent", *more, cwd=repo) if old and main else None
        return int(got.stdout) if got and got.returncode == 0 and re.fullmatch("[0-9]+", got.stdout.strip()) else None
    span = f"{old}..{main}"
    return dict(commits_since=count(span, "--", ".", ":(exclude)book.jsonl"), merged_since=count("--merges", span, "--"))
def merged_outside(repo, main, owned, served, opened, rows=None):
    """First-parent merges on main since the first book entry (at most 7 days) not held by a keyed intent, bug fix or on top."""
    top = main and opened and git("log", "-1", "--no-show-signature", "--format=%ct", main, cwd=repo).stdout.strip() or ""
    if not top.isdecimal(): return []
    rows, stops = book_rows(repo, main) if rows is None else rows, []
    if rows:
        if git("merge-base", "--is-ancestor", first := rows[0]["main"], main, cwd=repo).returncode == 0: stops.append(f"^{first}")
        log = git("log", "--first-parent", "--no-show-signature", "--format=%H", main, "--", "book.jsonl", cwd=repo)
        if log.returncode == 0 and (added := next((c for c in reversed(log.stdout.split()) if book_rows(repo, c)), "")): stops.append(f"^{added}")
    tree, shown = book_check.intents_at(repo, main)
    allowed = {*opened, *(p for p in tree if INTENT.fullmatch(p) and p not in shown)}  # the keyed open, and every closed
    answers, kept = {}, lambda a: a.get("serves") in ("bug fix", "on top") or a.get("serves") == "line" and a.get("intent") in allowed
    for p, a in served.items(): answers.setdefault(Path(p).name.split("-")[0], []).append(a)
    owners = lambda sha: [v] if isinstance(v := (owned or {}).get(sha), str) else list(v or ())
    return [dict(kind="merge", commit=sha, at=datetime.fromtimestamp(int(ct), timezone.utc).isoformat(), subject=subj, order=nums[0] if nums else None)
            for rec in filter(None, git("log", "--first-parent", "--merges", "--no-show-signature", "-z", "--format=%H%n%ct%n%s", main, *dict.fromkeys(stops), "--", cwd=repo, encoding="utf-8", errors="replace").stdout.split("\0"))
            for sha, ct, subj in [rec.split("\n", 2)] if ct.isdecimal() and int(top) - int(ct) <= 604800
            for nums in [owners(sha)] if not any(kept(a) for n in nums for a in answers.get(n, ()))]
def put_daily(repo, name, wanted, again, lines_of):
    """Once a UTC day, while wanted(the open intents, the lines put last): put lines_of(the board's book) under Held, those
    put last too when again, and remove those no longer there; .ceo/<name>.json keeps the day and the lines."""
    import board; from ceo_tick import open_intents, stamp
    today, kept = now()[:10], read_json(path := repo / ".ceo" / f"{name}.json")
    flat = lambda lines: list(lines.values()) if isinstance(lines, dict) else lines or []  # by key, or in a list
    old = flat(kept.get("lines"))
    if kept.get("day") == today or not (seen := open_intents(repo))[0] or not wanted([blob(repo, seen[0], p) for p in seen[2]], old): return
    cur = flat(lines := lines_of(board.status_file(repo, repo.name)["book"]))
    new, gone = [line for line in cur if again or line not in old], [line for line in old if line not in cur]
    if new or gone: stamp(repo, new, remove=gone)
    path.parent.mkdir(exist_ok=True); write_json(path, dict(day=today, lines=lines))
def put_unbooked(repo):
    """Put each new fact outside the book to the CEO, while an open intent's Map is keyed."""
    say = lambda f: (f["commit"], f"- {f['commit'][:8]} ({f['subject']}) merged on main" + (f" as order {f['order']}" if f.get("order") else "") + ", and no step of the book holds it") if f["kind"] == "merge" else (f"{f['intent']} {f['key']}", f"- `{f['key']}` of `{f['intent']}` reads built by order {', '.join(f['orders'])}, whose merge main does not hold")
    put_daily(repo, "unbooked", lambda texts, _: any(map(map_keys, texts)), False, lambda book: dict(map(say, book["unbooked"])))
def missing(repo, status, served, listed, active, texts, says):
    """Plain sentences naming what keeps open intents out of the book: unkeyed Map lines, unannotated open orders, no sentence."""
    open_paths = {one["intent"] for one in status["maps"] if one["open"]}
    if not open_paths: return []
    shut_paths, blobs = {one["intent"] for one in status["maps"] if not one["open"]}, intent_texts(repo, texts or {})
    found = [f"`{p}` has {n} step line{'s' * (n != 1)} with no `#<key>` under `## Map`" for p in sorted(open_paths)
             if (n := sum(not k for _, pieces in map_plans(blobs.get(p, "")) for _, k in pieces))]
    kin_of = lambda want: {m for one in status["maps"] if one["open"] is want for st in one["stages"]
                           for pl in st.get("plans", ()) for ms in (listed or {}).get(pl["plan"], {}).values() for m in ms}
    open_kin, shut_kin = kin_of(True), kin_of(False)
    for path, kin in active:
        ans = served.get(path, {})
        named = ans.get("intent") or ((hit := re.search(r"`(intents/[^`]+\.md)`", ans.get("why", ""))) and hit[1])
        if ans.get("serves") in ("bug fix", "on top") or named in shut_paths: continue
        if not (kin & open_kin or named in open_paths or not (kin & shut_kin)): continue
        if ans.get("serves") != "line" or ans.get("why"): found.append(f"`{path}`: {ans.get('why') or 'it names no step'}")
        elif not ans.get("ends"): found.append(f"`{path}` serves `{ans['line']}` of `{ans['intent']}` and says neither `finishes` nor `part`: ceo.py serves --declare {path}=finishes|part")
    return found + (["No sentence stands for the book yet: ceo.py say"] if not says else [])
def put_missing(repo):
    """Put every line of the book's `missing` to the CEO, whether a Map is keyed or not."""
    put_daily(repo, "missing", lambda texts, old: texts or old, True, lambda book: [f"- {line}" for line in reversed(book["missing"])])
def closed_by(repo, main, want, rows):
    """For open need ids in want with no `intent`, the one `intents/<name>.closed` the first-parent commit adding the id added."""
    log = git("log", "--first-parent", "--no-show-signature", "--format=%H %P", main, "--", "book.jsonl", cwd=repo) if main and want else None
    found, left, cur = {}, set(want), {r["id"] for r in rows if "need" in r}
    commits = [line.split()[:2] for line in log.stdout.splitlines() if line.strip()] if log and not log.returncode else []
    for at, pair in enumerate(commits):
        if not left: break
        nxt = {r["id"] for r in book_rows(repo, commits[at + 1][0]) if "need" in r} if at + 1 < len(commits) else set()
        if hit := left & (cur - nxt):
            got = git("diff-tree", "--no-commit-id", "--name-only", "--diff-filter=A", "--no-renames", "-r", "-z", *([pair[1], pair[0]] if len(pair) > 1 else ["--root", pair[0]]), "--", "intents", cwd=repo, text=False)
            shut = [n for n in os.fsdecode(got.stdout).split("\0") if re.fullmatch(r"intents/[^/]+\.closed", n)] if not got.returncode else []
            found.update({nid: shut[0][:-7] + ".md" for nid in hit} if len(shut) == 1 else ()); left -= hit
        cur = nxt
    return found
def wake(repo, main, children):
    """Once a tick pass, from its one call: the checker's count when due; the pins a merge fixed."""
    book_check.wake(repo, main, children); book_pin.settle(repo, main)
def page(repo, status, served, stopped=None, owned=None, opened=None, listed=None, active=(), texts=None, rounds=None, cache=None):
    """The status file with `book` after every other key: the open keyed intents (plus built ones an open need names), the say, the open needs."""
    ends, unmerged = {Path(path).name.split("-")[0]: answer.get("ends", "part") for path, answer in served.items()}, []  # each root's word
    rows, bugs = book_rows(repo, status["main"]), status.get("bugs") or {}
    waiting, _ = open_needs(rows)
    by_close = closed_by(repo, status["main"], {r["id"] for r in waiting if "intent" not in r}, rows)
    orders = {m["intent"]: rows_of(m) for m in status["maps"]}
    needs = [dict(id=r["id"], kind=r["need"], what=r["what"], intent=by, at=r["at"], **({"used": r["used"]} if "used" in r else {}),
                  **({"shows": r["shows"]} if isinstance(r.get("shows"), str) and r["shows"] else {}),
                  **({"opens": how} if r["need"] == "try" and not r.get("shows") and (how := opens_of(repo, r, by, orders.get(by, ()))) else {})) for r in waiting for by in [r.get("intent") or by_close.get(r["id"])]]
    named, asked = {n["intent"] for n in needs if n["intent"]}, {n["intent"] for n in needs if n["kind"] == "taste" and n["intent"]}
    moved = lambda failed_on: ceo_trial.moved(repo, failed_on, status["main"])
    live = [i for i in (tally(one, ends, stopped, unmerged, asked, rounds, moved=moved) for one in status["maps"] if one["open"]) if i["steps"]]
    built, total, says = sum(i["built"] for i in live), sum(i["total"] for i in live), [r for r in rows if "say" in r and "line" not in r][-1:]
    intents = live + [i for one in status["maps"] if not one["open"] and one["intent"] in named for i in (tally(one, ends, stopped, rounds=rounds),) if i["steps"] and i["state"] == "built"]
    attach(repo, status, intents, served, texts, rounds, cache)  # may read one built: sort after
    intents.sort(key=lambda i: ({"next in line": 1, "built": 2}.get(i["state"], 0), i["intent"]))
    shape = lambda r: r and dict(text=r["say"], by=r.get("by", "ceo"), at=r["at"], main=r["main"])
    for i in intents: i["says"] = shape(next((r for r in reversed(rows) if "say" in r and r.get("line") == i["intent"]), None))
    status["book"] = dict(percent=100 * built // total if total else None, built=built, total=total,
                          says=shape(says[0]) if says else None,
                          age=since(repo, says[0]["main"], status["main"]) if says else None,
                          needs=needs + ceo_press.needs(repo, status["main"]), intents=intents, fixes={word: len(bugs.get(lane, ())) for word, lane in (("built", "merged"), ("building", "building"), ("stuck", "stuck"))},
                          missing=missing(repo, status, served, listed, active, texts, says),
                          **dict(zip(("checked_at", "verdict"), book_check.stamp(repo))),  # the newest check's, beside the count
                          pins=book_pin.pins(repo, status["main"]), unbooked=merged_outside(repo, status["main"], owned or {}, served, opened or (), rows) + unmerged)
    return status
