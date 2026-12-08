"""A CEO's question to the owner: the order held on it, the CEO's pick, why the signed intent does not settle it, the one it joins."""
from ceo_base import now, read_json, write_json
FIELDS, OLD = ("pick", "why_yours", "joins"), "asked in the old form: no pick and no reason the signed intent does not settle it"
RULE = ('An ask reaches the owner only as a real decision: an order is held on it, this stopped one, and the ask adds "pick": "your own pick", '
        'then "why_yours": "why the signed intent does not already settle it", one line of 1 to 200 characters each, and "joins": "the slug in '
        'records\' waiting of the owner\'s same question", left out when none. An ask without them is refused and stays with you.\n')
def refuse(answer, records, stall, refused):  # raise refused naming each field of a CEO's ask at fault; joins names one in records' waiting
    said = {key: answer[key].strip() if isinstance(answer.get(key), str) else "" for key in FIELDS[:2]}
    wrong = [f"`{key}` " + ("must be one line of at most 200 characters" if one else "is missing")
             for key, one in said.items() if len(one.splitlines()) != 1 or len(one) > 200]
    if (joins := answer.get("joins")) is not None and (joins not in (records or {}).get("waiting", []) or joins == stall["slug"]):
        wrong.append(f"`joins` names {str(joins)[:80]!r}, no other question waiting for the owner")
    if wrong: raise refused("the ask cannot reach the owner: " + "; ".join(wrong))
def kept(answer, records=None):  # an ask's own fields; a join keeps the decision of the question it joins, from records' waiting
    fields = {key: answer[key].strip() for key in FIELDS if isinstance(answer.get(key), str)}
    return {**fields, **({"joined": records.get("waiting", {}).get(answer["joins"])} if records and "joins" in fields else {})}
def held(repo, slug, entry, choices):  # the waiting row of entry, an ask; None once the owner answered the question it joined: his words, slug's too
    row, joined = {"order": entry["order"], "title": slug, "question": entry["question"], "detail": entry["reason"], "decision": entry["id"],
                   "choices": choices, **kept(entry)}, entry.get("joined")  # a join replayed late waits on no removed row
    if "joins" not in row or read_json(repo / ".ceo" / "waiting" / f"{row['joins']}.json").get("decision") == joined: return row
    said = [one["answer"] for one in read_json(repo / ".ceo" / "runs" / row["joins"] / "owner.json").get("words", []) if one.get("decision") == joined and one.get("answer")]
    if not said: return {key: one for key, one in row.items() if key != "joins"}  # cut, or asked anew: the owner sees it himself
    words = (runs := repo / ".ceo" / "runs" / slug).mkdir(parents=True, exist_ok=True) or read_json(runs / "owner.json").get("words", [])
    if entry["id"] not in [one.get("decision") for one in words]:  # kept once, however often the join is replayed
        write_json(runs / "owner.json", {"words": [*words, {"decision": entry["id"], "question": entry["question"], "answer": said[-1], "time": now()}]})
also = lambda rows, slug: sorted(str(row.get("order")) for row in rows.values() if row.get("joins") == slug)  # orders of rows (slug: row) joining slug
board = lambda row, rows, slug: {"pick": row.get("pick"), "why_yours": row.get("why_yours"), "held": row.get("order"), "also": also(rows, slug)}
def said(slug, rows, owner):  # what a STATUS.md line adds to slug's question: the owner's, its pick, why and who joins; its CEO's, whom it joins
    row, joined = rows.get(slug, {}), str(rows.get(slug, {}).get("joins"))
    if not owner: return f" (it joins the owner's question on `{rows.get(joined, {}).get('order') or joined}`)" * ("joins" in row)
    told = [f"pick: {row['pick']}; why yours: {row.get('why_yours')}" if "pick" in row else OLD * bool(row.get("decision")),
            "also asked for " * bool(others := also(rows, slug)) + ", ".join(f"`{one}`" for one in others)]
    return f" ({'; '.join(filter(None, told))})" * any(told)
