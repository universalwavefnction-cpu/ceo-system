"""A CEO's question to the owner: the order held on it, the CEO's pick, why the signed intent does not settle it."""
from ceo_base import Path, Refused, re, read_json, rev, slugify
from ceo_orders import order_families, order_snapshot, round_reason, source_orders
KINDS, DETAIL = ("taste", "blocker", "try"), {"taste": "shows", "try": "shows", "blocker": "act"}  # each kind's one detail
FIELDS, OLD = ("pick", "why_yours", "kind", "shows", "act"), "asked in the old form: no pick and no reason the signed intent does not settle it"
RULE = ('An ask reaches the owner only as one of three kinds on an order held on it, this stopped one: '
        '"kind": "taste|blocker|try" ("shows": "path or URL to the rendered picture or running build", 1 to 500 characters, for taste or try; '
        '"act": "the one act only the owner can take", 1 to 200 characters, for blocker), '
        '"pick": "your own pick", "why_yours": "why the signed intent does not already settle it", one line of 1 to 200 characters each. '
        'An ask without them is refused so you take your own pick.\n')
def refuse(answer, records, stall, refused):  # raise refused naming each field of a CEO's ask at fault
    said = {key: answer[key].strip() if isinstance(answer.get(key), str) else "" for key in FIELDS[:2]}
    wrong = [f"`{key}` " + ("must be one line of at most 200 characters" if one else "is missing")
             for key, one in said.items() if len(one.splitlines()) != 1 or len(one) > 200]
    kind = answer["kind"].strip() if isinstance(answer.get("kind"), str) else ""
    if kind not in KINDS:
        wrong.append("`kind` " + ("must be taste, blocker or try" if kind else "is missing (must be taste, blocker or try)"))
    else:  # what the owner is shown for taste and try, the act only he can take for a blocker
        key, cap = ("shows", 500) if kind in ("taste", "try") else ("act", 200)
        one = answer[key].strip() if isinstance(answer.get(key), str) else ""
        if len(one.splitlines()) != 1 or len(one) > cap:
            wrong.append(f"`{key}` " + (f"must be one line of at most {cap} characters" if one else "is missing"))
    if wrong: raise refused("ask refused: " + "; ".join(wrong) + "; take your own pick now (`round`, `revise`, `cut`, `merge`, or `wait` as the records allow)")
def kept(answer, records=None):  # an ask's own fields, every one the journal keeps
    return {key: val for key in FIELDS if isinstance(answer.get(key), str) and (val := answer[key].strip())}
own = lambda fields: {key: val for key, val in fields.items() if key not in ("shows", "act") or key == DETAIL.get(str(fields.get("kind")))}  # the owner sees its kind's detail only
def held(repo, slug, entry, choices):  # the waiting row of entry, an ask
    return {"order": entry["order"], "title": slug, "question": entry["question"], "detail": entry["reason"], "decision": entry["id"],
            "choices": choices, **own(kept(entry))}
board = lambda row, rows, slug: {"pick": row.get("pick"), "why_yours": row.get("why_yours"), "kind": row.get("kind"), **{k: row.get(k) if k == DETAIL.get(str(row.get("kind"))) else None for k in ("shows", "act")}, "held": row.get("order")}
def said(slug, rows, owner):  # what a STATUS.md line adds to the owner's question slug: its kind, pick and why
    if not owner: return ""
    row = rows.get(slug, {})
    kind = [f"kind: {row['kind']}", *(f"{k}: {row[k]}" for k in [DETAIL.get(str(row["kind"]))] if k and row.get(k))] if row.get("kind") else []
    told = [*kind, f"pick: {row['pick']}; why yours: {row.get('why_yours')}" if "pick" in row else OLD * bool(row.get("decision"))]
    return f" ({'; '.join(filter(None, told))})" * any(told)
def capped(repo, text, path=None, orders=None, families=None):  # why the round or join cannot start, "" when unreadable: start says so
    try: return round_reason(repo, text, path, orders, families)
    except Refused: return ""
def same_cap(decision, slug, row, why):  # whether row is already the kernel's refusal, or a CEO decision's ask, for a join_cap stop
    return "join_cap" in why and (isinstance(decision, str) and bool(re.fullmatch(r"[0-9a-f]{64}", decision)) or decision == f"join-cap-{slug}" and row.get("detail") == why and row.get("question") == f"How should this stop proceed: {why}?")
def holds(ceo, slug):  # whether slug's waiting row holds stalls: kernel cap notices hand the stop to the configured CEO
    return (p := ceo / "waiting" / f"{slug}.json").exists() and read_json(p).get("decision") not in (f"join-cap-{slug}", f"round-cap-{slug}")
def join_capped(orders, families):  # {slug: ""} for open families whose latest valid order hit join_cap, so its readiness clock ticks
    return {slugify(Path(p).stem): "" for f in families.values() if not f["finished"] for p in [f["latest"]] if orders[p]["valid"] and "join_cap" in orders[p]["capped"]}
def stale_cap(repo, line, orders, families, older):  # whether a Held `not started:` refusal no longer holds under round_reason()
    if not (orders and (m := re.match(r"- `(orders/[^`]+\.md)` not started: ", line)) and (p := m[1]) in orders) or any(orders[k].get("unread") for k in families.get(p, {}).get("members", (p,)) if k in orders): return False
    try: why = round_reason(repo, orders[p]["text"], p, orders, families) if families.get(p, {}).get("latest") == p else ""
    except Refused: return False
    return not why or line not in (now_ := f"- `{p}` not started: {why}.", older(now_))
def views(repo, orders, families, source, cache):  # (orders cut, orders, families) of each tree a run is read from: source's, the folder's, origin's main as last fetched
    for ref in dict.fromkeys((source, None, rev(repo, "refs/remotes/origin/main") or None)):
        got = orders if ref == source else order_snapshot(repo, ref, cache)
        files = source_orders(repo, ref, cache) if ref else [str(p.relative_to(repo)) for p in (repo / "orders").glob("*.cut")]
        yield {f"{p[:-4]}.md" for p in files if p.endswith(".cut")}, got, families if ref == source else order_families(got)
def ended_row(repo, slug, row, seen):  # whether row's stop has ended or its cap notice no longer matches under seen views
    path, decision = str(row.get("order") or f"orders/{slug}.md"), row.get("decision")  # a namesake's cut is not this order's
    if not decision: return False
    stale = decision in (f"round-cap-{slug}", f"join-cap-{slug}") and any(path in got for _, got, _ in seen) and not any(
        path in got and capped(repo, got[path]["text"], path, got, kin) for _, got, kin in seen)
    return stale or any(path in cut or path in got and (kin[path]["finished"] or (why := capped(repo, got[path]["text"], path, got, kin)) and not same_cap(decision, slug, row, why))
                        for cut, got, kin in seen)
def ended(repo, orders, families, source=None, cache=None):  # drop each stop's question on an ended order, but a capped order's current refusal, as any tree a run is read
    # from tells: the order its row names cut, filed still or not; its family merged or its latest round cut; its round or join past cap, filed again or not
    folder = repo / ".ceo" / "waiting"
    if not (files := sorted(folder.glob("*.json"))): return
    seen = list(views(repo, orders, families, source, cache))
    for waiting in files:
        if ended_row(repo, slug := waiting.stem, read_json(waiting), seen):
            waiting.unlink(missing_ok=True)
            for one in [one for one in orders if slugify(Path(one).stem) == slug]: orders[one]["waiting"] = False  # this pass may start what it held, or refuse it once
