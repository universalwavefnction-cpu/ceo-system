"""The CEO's book, the status file's `book` (board.py): each step of each open keyed intent in one of five states, read from
the board's rows and `Serves:` answers, the share built, and book.jsonl's records on main (design/the-book/contract.md)."""
import re
from ceo_base import Path, Refused, blob, datetime, git, json, now, origin, os, read_json, rev, timezone, write_json
from tools.score import utc
from book_count import attach, built_by, families_of
import book_check, book_pin
from book_try import try_link, try_opens, try_what  # book.try_what stays callable
NEEDS, OLD_NEEDS, INTENT = ("taste", "blocker", "try"), ("login", "eye", "word"), re.compile(r"intents/[^/]+\.md")  # what only the owner can do; an intent path
ALL_NEEDS = (*NEEDS, *OLD_NEEDS)
def need_row(kind, nid, what, at, base, intent=None, shows=""):
    """The one gate for writing a need row to book.jsonl: only taste, blocker or try, never any other kind; only a try shows a link."""
    if kind not in NEEDS:
        raise Refused(f"a need is taste, blocker or try, never `{kind}`: only what the owner alone can do reaches him")
    if shows and kind != "try": raise Refused(f"only a try carries a link, never a `{kind}`")
    return {"need": kind, "id": nid, "what": what, **({"intent": intent} if intent else {}), **({"shows": shows} if shows else {}), "at": at, "main": base}
def book_text(repo, base):
    """book.jsonl's exact bytes in base, or "" when absent; refuses when unreadable or not a regular blob."""
    seen = git("ls-tree", "-z", base, "--", "book.jsonl", cwd=repo, text=False)
    if seen.returncode or seen.stdout and (seen.stdout.split(b" ", 2)[:2] not in ([b"100644", b"blob"], [b"100755", b"blob"])
            or (raw := git("cat-file", "blob", f"{base}:book.jsonl", cwd=repo, text=False)).returncode):
        raise Refused("book.jsonl cannot be read")
    return raw.stdout.decode("utf-8", "surrogateescape") if seen.stdout else ""
def book_rows(repo, main, text=None):
    """book.jsonl's rows in main, in order, each with a string `at`, a hex `main` and one record: a say (its intent `line`, the
    scribe's `by`), a need or a done; a blank say is none, as the roll call reads it (str.strip)."""
    rows, raw = [], (blob(repo, main, "book.jsonl") if main else "") if text is None else text.replace("\r\n", "\n").replace("\r", "\n")
    for line in raw.split("\n"):  # never splitlines(): U+2028 may be in words
        try: row = json.loads(line)
        except (ValueError, RecursionError): continue
        if not (isinstance(row, dict) and isinstance(row.get("at"), str) and isinstance(row.get("main"), str)
                and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", row["main"])): continue
        said = (() if "line" in row and not INTENT.fullmatch(str(row["line"])) else ("say", *("line",) * ("line" in row), *("by",) * (
            row.get("by") == "scribe"))) if isinstance(row.get("say"), str) and row["say"].strip() else ("done",) if type(row.get("done")) is int else ("need", "id", "what", *("intent",) * (
            isinstance(row.get("intent"), str) and bool(INTENT.fullmatch(row["intent"]))), *("shows",) * (row.get("need") == "try" and isinstance(
            row.get("shows"), str) and bool(row["shows"]) and try_link(row["shows"]) == row["shows"])) if row.get("need") in ALL_NEEDS and type(row.get("id")) is int and isinstance(row.get("what"), str) else ()
        rows += [{key: row[key] for key in (*said, "at", "main")}] if said else []
    return rows
def draft_rows(repo, ref):
    """book.jsonl's draft rows in ref, in order, each with only its nine keys, every other row dropped."""
    keys, rows = ("draft", "kind", "model", "effort", "limit", "turns", "ended", "at", "main"), []
    for line in blob(repo, ref, "book.jsonl").split("\n") if ref else ():
        try: row = json.loads(line)
        except (ValueError, RecursionError): continue
        if (isinstance(row, dict) and all(k in row for k in keys) and isinstance(row["draft"], str) and isinstance(row["model"], str)
                and row["kind"] in ("foundation", "frontend", "hard", "clear") and row["ended"] in ("finished", "limit", "failed")
                and (row["effort"] is None or isinstance(row["effort"], str)) and all(row[k] is None or type(row[k]) is int for k in ("limit", "turns"))
                and isinstance(row["at"], str) and isinstance(row["main"], str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", row["main"])):
            rows.append({k: row[k] for k in keys})
    return rows
def write(repo, kind, words, read=None):
    """`ceo.py say` (kind None) and `ceo.py need <kind>|done`: the row appended to book.jsonl on main; its `main` the commit it is
    written on, or the merge base of it and read, the main the writer's words were read at."""
    import ceo_trial
    from ceo_tick import now, record_on_main
    if kind not in (None, "done", *NEEDS): raise Refused(f"a need is taste, blocker or try, never `{kind}`: only what the owner alone can do reaches him")
    parts, intent = list(words), None
    if kind in NEEDS and "--intent" in parts:
        if len(parts) < 2 or parts[-2] != "--intent" or parts.count("--intent") != 1 or not INTENT.fullmatch(parts[-1]): raise Refused("`--intent` comes once, last, followed by one path `intents/<name>.md`")
        parts, intent = parts[:-2], parts[-1]
    what = " ".join(parts)
    if not what.strip() or len(what) > 300 or what.splitlines() != [what] or re.search("[\ud800-\udfff]", what):
        raise Refused("the words must be one line of 1 to 300 characters")
    if kind is None and re.search(r"\d\s*%|\bpercent\b", what, re.I): raise Refused("a sentence never holds a percentage: the book counts")
    if kind is None and (len(what.strip()) < 10 or what.lstrip().startswith("-")): raise Refused("a sentence is at least 10 characters and never starts with a dash")
    def change(base):
        if intent:
            tree = set(os.fsdecode(ls.stdout).split("\0")) if not (ls := git("ls-tree", "-rz", "--name-only", base, "--", "intents", cwd=repo, text=False)).returncode else set()
            if intent not in tree: raise Refused(f"`{intent}` is no intent on main")
            if f"{intent[:-3]}.closed" in tree: raise Refused(f"`{intent}` is closed: a need names an open intent")
            if kind == "try" and ceo_trial.untried(repo, base, intent, tree): raise Refused(f"`{intent}` has a built step and no trial passed on main {base}: its try waits for one")
        rows = book_rows(repo, base, old := book_text(repo, base))
        ids, shut = [row["id"] for row in rows if "need" in row], {row["done"] for row in rows if "done" in row}
        if kind == "done" and what not in {str(n) for n in ids if n not in shut}: raise Refused(f"`{what}` is no open need")
        if (seen := read and git("merge-base", read, base, cwd=repo).stdout.strip()) == "": raise Refused("the main the writer read shares no commit with the main it is written on")
        at, mark = now(), seen or base
        entry = {"say": what, "at": at, "main": mark} if kind is None else {"done": int(what), "at": at, "main": mark} if kind == "done" else need_row(kind, max(ids, default=0) + 1, what, at, mark, intent)
        row = json.dumps(entry, ensure_ascii=False)
        return {"book.jsonl": old + "\n" * (old[-1:] not in ("", "\n")) + row + "\n"}, f"The book: {kind or 'say'}", row
    return record_on_main(repo, "the book's row", change)
def cannot_start(snapshot):
    """{number: why} of the work the tick will not start: a family's latest round refused at the door, past round_cap, in a refused plan or after a cut one."""
    from ceo_orders import decide_plans, order_families
    orders, families, num = snapshot["orders"], order_families(snapshot["orders"]), lambda path: Path(path).name.split("-")[0]
    bad = {num(f["latest"]): f"`{name}`: {plan['error']}" for name, plan in sorted(snapshot["plans"].items(), reverse=True) if plan.get("error")
           for p in plan.get("listed", ()) if (f := families.get(p)) and not f["finished"]}
    why = {num(p): o["invalid"] or o["capped"] for p, f in families.items() if p == f["latest"] and not f["finished"]
           and ((o := orders[p])["invalid"] or o["capped"])}
    return {**bad, **why, **{num(p): f"it waits on cut order {s[15:]}" for (_, p), s in decide_plans(snapshot)["states"].items() if s.startswith("blocked by cut ")}}
def tally(one, ends, stopped=None, unbooked=None, needs=(), rounds=None):
    """An open map, its keyed steps each in the first state that holds of the rows drawn for its key, ends their words; a step
    no live order serves, `<words> built by <order>`, is built once that order landed in rounds (book_count.built_by)."""
    steps, families = [], families_of(rounds) if rounds else []
    for stage in one["stages"]:
        for key, text in ((piece["key"], piece["line"]) for piece in stage.get("pieces", ()) if piece["key"]):
            rows = [dict(r, ends=ends.get(r["number"], "part"), **({"state": "cannot start", "why": (stopped or {})[r["number"]]} if r["state"] == "queued"
                         and r["number"] in (stopped or {}) else {})) for r in stage["orders"] if r["number"] and r.get("piece") == key]
            live, dropped = [r for r in rows if r["state"] != "cut"], len(text) > 4 and text[:2] == text[-2:] == "~~"
            done = [r for r in live if r["ends"] == "finishes" and r["state"] == "landed" and r.get("how") == "merged"]
            if bad := done and not dropped and not any(r.get("commit") for r in done):
                if unbooked is not None: unbooked.append(dict(kind="built without merge", intent=one["intent"], key=key, orders=[r["number"] for r in done]))
            done = done or not dropped and not live and bool(rounds) and built_by(rounds, families, text, key[1:], False)
            state = "dropped" if dropped else "stuck" if bad else "built" if done else (
                "building" if any(r["state"] in ("building", "in review", "queued") for r in live) else "stuck" if live else "not started")
            why = (None if state != "stuck" else
                   "record" if bad or any(r["ends"] == "finishes" and r["state"] == "landed" and r.get("how") == "by hand" for r in live) else
                   "stopped" if any(r["state"] in ("held", "cannot start") for r in live) else
                   ("answer" if one["intent"] in (needs or ()) else "unfinished") if all(r["state"] == "landed" and r["ends"] != "finishes" for r in live) else "unnamed")
            steps.append({"key": key, "text": text[2:-2] if dropped else text, "state": state, **({"why": why, "mover": "owner" if why == "answer" else "ceo"} if why else {}),
                          "orders": [{k: r.get(k) for k in ("number", "title", "state", "ends", "commit", "merged_at", *("why",) * ("why" in r))} for r in rows]})
    total, said = sum(s["state"] != "dropped" for s in steps), {s["state"] for s in steps}
    built = sum(s["state"] == "built" for s in steps)
    unkeyed = sum(not r.get("piece") and r["state"] not in ("landed", "cut") and not (len(r["title"]) > 4 and r["title"][:2] == r["title"][-2:] == "~~")
                  for stage in one["stages"] for r in stage["orders"]) if one.get("open") else 0  # unkeyed Map rows, unfinished: the phone keeps an open intent
    return dict(intent=one["intent"], title=one["title"], percent=100 * built // total if total else None, built=built, total=total,
                state=next((w for w in ("stuck", "building") if w in said), "built" if built == total else "next in line"), steps=steps, **({"unkeyed": unkeyed} if unkeyed else {}))
QUIET = "- `{}` has had nothing filed, cut or merged for 14 days: close it, or file what comes next"
def _maps_at(repo, commit, tree, intents, home):
    import board, mirror
    from ceo_tick import agents
    drawn = board.maps(repo, waved := board.wave(repo, agents(repo), commit, home), [], commit, tree, intents, keyed := set())
    mirror.receipts_of(dict(maps=drawn), waved["merges"], waved["receipts"], keyed, repo)
    return drawn, waved, keyed, {Path(p).name.split("-")[0]: answer.get("ends", "part") for p, answer in waved["served"].items()}
def _ready(one, ends, stopped, rounds=None):
    info = tally(one, ends, stopped, rounds=rounds)
    steps, rows = info["steps"], [r for s in one["stages"] for r in s["orders"]]
    ok = bool(steps and all(p["key"] for s in one["stages"] for p in s.get("pieces", ())) and all(s["state"] in ("built", "dropped") for s in steps) and not any(r["state"] in ("building", "in review", "queued") for r in rows))
    return ok, rows, info["built"]
def link_tries(repo, main):
    """Once for each open try need with no link whose kept trial verdict, on the main it names, holds a web address:
    a done row for it and the same need again with that link (the book only grows). An old local try is left as it is."""
    import ceo_trial
    from ceo_tick import record_on_main
    def owed(rows):
        shut = {r["done"] for r in rows if "done" in r}
        return [(r, link) for r in rows if r.get("need") == "try" and not r.get("shows") and r["id"] not in shut and isinstance(r.get("intent"), str)
                and (trial := ceo_trial.passed(repo, r["intent"], r["main"])) and (link := try_link(trial["how_to_open"]))]
    if not main or not owed(book_rows(repo, main)): return
    def change(base):
        old = book_text(repo, base)
        if not (todo := owed(cur := book_rows(repo, base, old))): return None
        at, nid = now(), max(r["id"] for r in cur if "need" in r) + 1
        added = "".join(json.dumps({"done": r["id"], "at": at, "main": base}) + "\n" + json.dumps(
            need_row("try", nid + i, r["what"], at, base, r["intent"], shows=link), ensure_ascii=False) + "\n" for i, (r, link) in enumerate(todo))
        return {"book.jsonl": old + "\n" * (old[-1:] not in ("", "\n")) + added}, f"Book: {len(todo)} try need(s) gain their trial's link", len(todo)
    try:
        if record_on_main(repo, "the try links", change): print("ceo: the try links recorded on main.", flush=True)
    except Refused as why: print(f"ceo: refused: {why}.", flush=True)
def close_built(repo):
    """Each tick: close each keyed intent all built or dropped (if built, once its trial passed:
    then one `try`); put one quiet for 14 days to its CEO once."""
    import ceo_trial
    from ceo_serves import map_keys
    from ceo_tick import open_intents, record_on_main, stamp
    (main, tree, intents, home), idle = open_intents(repo), read_json(kept := repo / ".ceo" / "idle.json")
    link_tries(repo, main)  # closed intents too: a try written before its link was kept
    if not main or not idle and not any(map_keys(blob(repo, main, p)) for p in intents): return  # no Map is keyed: read no more
    (drawn, waved, keyed, ends), was = _maps_at(repo, main, tree, intents, home), dict(idle)
    for one, path in ((m, m["intent"]) for m in drawn if m["open"] and m["intent"] in keyed):
        can_close, rows, built = _ready(one, ends, waved["stopped"], waved["rounds"])
        got = git("log", "-1", "--format=%ct", main, "--", path, *(f"orders/{n}-*" for n in {r["number"] for r in rows if r["number"]}), cwd=repo).stdout.strip()
        last = max(([int(got)] if got.isdecimal() else []) + [int(u.timestamp()) for r in rows if (u := r.get("merged_at") and utc(r["merged_at"]))], default=None)
        if path in idle and idle[path] != last: stamp(repo, remove=[QUIET.format(path)]); del idle[path]  # it moved: a later quiet is said again
        if can_close:
            if built > 0 and not ceo_trial.passed(repo, path, main):
                if not ceo_trial.running(repo) and ceo_trial.due(repo, path, main, rows, waved): ceo_trial.start(repo, path)
                elif filed := ceo_trial.refile(repo, path, main, rows, waved): print(f"ceo: {filed} recorded on main.", flush=True)
                continue
            def change(base, path=path, text=blob(repo, main, path)):
                ls, done = git("ls-tree", "-rz", "--name-only", base, "--", "intents", cwd=repo, text=False), path[:-3] + ".closed"
                if ls.returncode or blob(repo, base, path) != text: return None
                now_tree = set(os.fsdecode(ls.stdout).split("\0"))
                now_intents = sorted(n for n in now_tree if re.fullmatch(r"intents/[^/]+\.md", n) and n[:-3] + ".closed" not in now_tree)
                if path not in now_intents or any(n.startswith(done + "/") for n in now_tree): return None
                now_drawn, now_waved, now_keyed, now_ends = _maps_at(repo, base, now_tree, now_intents, rev(repo, "refs/heads/main") if origin(repo) else base)
                fresh = next((m for m in now_drawn if m["intent"] == path and m["open"] and path in now_keyed), None)
                if not fresh or not (res := _ready(fresh, now_ends, now_waved["stopped"], now_waved["rounds"]))[0]: return None
                if res[2] > 0 and not (verdict := ceo_trial.passed(repo, path, base)): return None
                owed, at, old, added = [p["line"] for s in fresh["stages"] for p in s["proof"] if p["state"] != "passed"], now(), "", ""
                if res[2] > 0:
                    old = book_text(repo, base)
                    cur = book_rows(repo, base, old)
                    shut, nid = {r["done"] for r in cur if "done" in r}, max((r["id"] for r in cur if "need" in r), default=0) + 1
                    new = need_row("try", nid, try_what(fresh, path, verdict), at, base, path, shows=try_link(verdict.get("how_to_open") or ""))
                    stale = [r["id"] for r in cur if r.get("need") == "try" and r.get("intent") == path and r["id"] not in shut]
                    same = lambda r: (r["what"], r.get("shows", "")) == (new["what"], new.get("shows", ""))
                    keep = [n for n in stale if same(next(r for r in cur if r.get("id") == n and "need" in r))][:1]
                    added = "".join(json.dumps({"done": n, "at": at, "main": base}) + "\n" for n in stale if n not in keep)
                    if not keep: added += json.dumps(new, ensure_ascii=False) + "\n"
                note = (f"Built and closed by the tick at {at} on {base}: every step is built or dropped; "
                        f"{len(owed)} proof line(s) owed (for the CEO to run).\n")
                return {done: note, **({"book.jsonl": old + "\n" * (old[-1:] not in ("", "\n")) + added} if added else {})}, f"Close {path}: built on {base}", done
            try:
                if saved := record_on_main(repo, f"the done record of {path}", change): print(f"ceo: {saved} recorded on main.", flush=True)
            except Refused as why: print(f"ceo: refused: {why}.", flush=True)
            continue
        if last is not None and datetime.now(timezone.utc).timestamp() - last > 14 * 86400 and path not in idle:
            stamp(repo, [QUIET.format(path)]); idle[path] = last
    for path in [p for p in idle if p not in keyed or not any(m["open"] for m in drawn if m["intent"] == p)]:  # closed: never quiet
        stamp(repo, remove=[QUIET.format(path)]); del idle[path]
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
    ls = git("ls-tree", "-rz", "--name-only", main, "--", "intents", cwd=repo, text=False)
    tree = set(os.fsdecode(ls.stdout).split("\0")) if ls.returncode == 0 else set()
    allowed = set(opened) | {p for p in tree if re.fullmatch(r"intents/[^/]+\.md", p) and f"{p[:-3]}.closed" in tree}
    answers, kept = {}, lambda a: a.get("serves") in ("bug fix", "on top") or a.get("serves") == "line" and a.get("intent") in allowed
    for p, a in served.items(): answers.setdefault(Path(p).name.split("-")[0], []).append(a)
    owners = lambda sha: [v] if isinstance(v := (owned or {}).get(sha), str) else list(v or ())
    return [dict(kind="merge", commit=sha, at=datetime.fromtimestamp(int(ct), timezone.utc).isoformat(), subject=subj, order=nums[0] if nums else None)
            for rec in filter(None, git("log", "--first-parent", "--merges", "--no-show-signature", "-z", "--format=%H%n%ct%n%s", main, *dict.fromkeys(stops), "--", cwd=repo, encoding="utf-8", errors="replace").stdout.split("\0"))
            for sha, ct, subj in [rec.split("\n", 2)] if ct.isdecimal() and int(top) - int(ct) <= 604800
            for nums in [owners(sha)] if not any(kept(a) for n in nums for a in answers.get(n, ()))]
def put_unbooked(repo):
    """Once a UTC day: put each new fact outside the book to the CEO under Held, and remove those no longer listed."""
    import board; from ceo_serves import map_keys; from ceo_tick import open_intents, stamp
    today, kept = now()[:10], read_json(path := repo / ".ceo" / "unbooked.json")
    old = kept["lines"] if isinstance(kept.get("lines"), dict) else {}
    if kept.get("day") == today or not (seen := open_intents(repo))[0] or not any(map_keys(blob(repo, seen[0], p)) for p in seen[2]): return
    say = lambda f: (f["commit"], f"- {f['commit'][:8]} ({f['subject']}) merged on main" + (f" as order {f['order']}" if f.get("order") else "") + ", and no step of the book holds it") if f["kind"] == "merge" else (f"{f['intent']} {f['key']}", f"- `{f['key']}` of `{f['intent']}` reads built by order {', '.join(f['orders'])}, whose merge main does not hold")
    cur = dict(say(f) for f in board.status_file(repo, repo.name)["book"]["unbooked"])
    if any(pair := ([l for k, l in cur.items() if old.get(k) != l], [l for k, l in old.items() if cur.get(k) != l])): stamp(repo, pair[0], remove=pair[1])
    path.parent.mkdir(exist_ok=True); write_json(path, dict(day=today, lines=cur))
def missing(repo, status, served, listed, active, texts, says):
    """Plain sentences naming what keeps open intents out of the book: unkeyed Map lines, unannotated open orders, no sentence."""
    from ceo_serves import intent_texts, map_plans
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
        if ans.get("serves") != "line": found.append(f"`{path}`: {ans.get('why') or 'it names no step'}")
        elif not ans.get("ends"): found.append(f"`{path}` serves `{ans['line']}` of `{ans['intent']}` and says neither `finishes` nor `part`: ceo.py serves --declare {path}=finishes|part")
    return found + (["No sentence stands for the book yet: ceo.py say"] if not says else [])
def put_missing(repo):
    """Once a UTC day (as put_unbooked, but keyed or not): put `book["missing"]` under Held and drop cleared lines."""
    import board; from ceo_tick import open_intents, stamp
    today, kept = now()[:10], read_json(path := repo / ".ceo" / "missing.json")
    old = [line for line in kept.get("lines", ()) if isinstance(line, str)] if isinstance(kept.get("lines"), list) else []
    if kept.get("day") == today or not (seen := open_intents(repo))[0] or not (seen[2] or old): return
    cur = [f"- {line}" for line in board.status_file(repo, repo.name)["book"]["missing"]]
    gone = [line for line in old if line not in cur]
    if cur or gone: stamp(repo, list(reversed(cur)), remove=gone)
    path.parent.mkdir(exist_ok=True); write_json(path, dict(day=today, lines=cur))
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
def opens_of(repo, row, by_close):
    """A local try's whole command or path, read when the page is drawn from its intent's kept trial verdict on the main
    its row names (the book keeps only the words, which fold lines and clip): "" when none is kept or it has a web link."""
    import ceo_trial
    intent = row.get("intent") or by_close.get(row["id"])
    try: trial = intent and ceo_trial.passed(repo, intent, row["main"])
    except (OSError, ValueError, TypeError): trial = None
    return try_opens(trial["how_to_open"]) if trial else ""
def wake(repo, main, children):
    """Once a tick pass, from its one call: the checker's count when due; the pins a merge fixed."""
    book_check.wake(repo, main, children); book_pin.settle(repo, main)
def page(repo, status, served, stopped=None, owned=None, opened=None, listed=None, active=(), texts=None, rounds=None, cache=None):
    """The status file with `book` after every other key: the open keyed intents (plus built ones an open need names), the say, the open needs."""
    ends, unmerged = {Path(path).name.split("-")[0]: answer.get("ends", "part") for path, answer in served.items()}, []  # each root's word
    rows, bugs = book_rows(repo, status["main"]), status.get("bugs") or {}
    shut = {r["done"] for r in rows if "done" in r}; open_needs = [r for r in rows if "need" in r and r["id"] not in shut]
    by_close = closed_by(repo, status["main"], {r["id"] for r in open_needs if "intent" not in r}, rows)
    needs = [dict(id=r["id"], kind=r["need"], what=r["what"], intent=r.get("intent") or by_close.get(r["id"]), at=r["at"],
                  **({"shows": r["shows"]} if isinstance(r.get("shows"), str) and r["shows"] else {}),
                  **({"opens": how} if r["need"] == "try" and not r.get("shows") and (how := opens_of(repo, r, by_close)) else {})) for r in open_needs]
    named, asked = {n["intent"] for n in needs if n["intent"]}, {n["intent"] for n in needs if n["kind"] == "taste" and n["intent"]}
    live = [i for i in (tally(one, ends, stopped, unmerged, needs=asked, rounds=rounds) for one in status["maps"] if one["open"]) if i["steps"]]
    built, total, says = sum(i["built"] for i in live), sum(i["total"] for i in live), [r for r in rows if "say" in r and "line" not in r][-1:]
    intents = live + [i for one in status["maps"] if not one["open"] and one["intent"] in named for i in (tally(one, ends, stopped, rounds=rounds),) if i["steps"] and i["state"] == "built"]
    attach(repo, status, intents, served, texts, rounds, cache)  # may read one built: sort after
    intents.sort(key=lambda i: ({"next in line": 1, "built": 2}.get(i["state"], 0), i["intent"]))
    shape = lambda r: r and dict(text=r["say"], by=r.get("by", "ceo"), at=r["at"], main=r["main"])
    for i in intents: i["says"] = shape(next((r for r in reversed(rows) if "say" in r and r.get("line") == i["intent"]), None))
    status["book"] = dict(percent=100 * built // total if total else None, built=built, total=total,
                          says=shape(says[0]) if says else None,
                          age=since(repo, says[0]["main"], status["main"]) if says else None,
                          needs=needs, intents=intents, fixes={word: len(bugs.get(lane, ())) for word, lane in (("built", "merged"), ("building", "building"), ("stuck", "stuck"))},
                          missing=missing(repo, status, served, listed, active, texts, says),
                          **dict(zip(("checked_at", "verdict"), book_check.stamp(repo))),  # the newest check's, beside the count
                          pins=book_pin.pins(repo, status["main"]), unbooked=merged_outside(repo, status["main"], owned or {}, served, opened or (), rows) + unmerged)
    return status
