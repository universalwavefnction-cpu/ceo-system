"""A merge check cut off from outside the door: a signal ended its done-when or its gate before any verdict
(ceo_refusal.cut_off). It merges nothing, spends no round and no join, files nothing and blames no piece of a shared
check, which is never halved: each piece it held keeps one `signal` row in result.json's door_signals, and the door
takes it again on its next pass, unasked. The LIMIT-th check cut off in a row on one head holds the piece as needing
attention, decidable at once (ceo_activity.decidable): one wake of the decider, the rows in its records. ceo_door.merge
calls taken_again() on each check that did not pass, before any other reading of it."""
from ceo_base import edit_record, event, now, read_json
from ceo_refusal import cut_off, door_failure

LIMIT = 3  # checks cut off in a row on one head: the last holds the piece for the decider


def streak(record):
    """The signal rows of the piece's present run of cut-off checks: on its head, with no verdict at the door
    (door_failures) since, and after the last row that held it, which a decision ends."""
    rows, verdicts, kept = [], len(record.get("door_failures") or ()), record.get("door_signals")
    for row in kept if isinstance(kept, list) else ():
        ours = isinstance(row, dict) and row.get("head") == record.get("head") and row.get("verdicts") == verdicts
        rows = [*rows, row] if ours and not row.get("held") else []
    return rows


def due(record):
    """Whether the piece's last check was cut off with no verdict and the run of such checks has not held it: the door
    takes it again on its next pass even while other builds run, as no earlier verdict it holds is its present one."""
    return bool(streak(record))


def held(record):
    """Whether the piece stands held by LIMIT checks cut off in a row: its last signal row, on its head, held it, and
    the attention that hold left stands."""
    rows = record.get("door_signals")
    last = rows[-1] if isinstance(rows, list) and rows and isinstance(rows[-1], dict) else {}
    return bool(last.get("held") and last.get("head") == record.get("head") and record.get("attention"))


def taken_again(repo, pieces, what, code, joined, output):
    """None unless a signal cut the check off; else each piece's row is kept, and the door's answer: 2, each taken
    again on the door's next pass, or 1 once any piece's LIMIT-th check in a row was cut off, which holds that piece."""
    found = cut_off(code, output)
    if not found: return None
    import ceo_door  # its caller: attention() and later() are the door's own words
    answer = 2
    for slug, result in pieces:
        row, kept = {"what": what, "exit": code, "joined": joined, "time": now(), "cause": found[0], "evidence": found[1]}, []
        def add(record):
            row.update(head=record.get("head"), verdicts=len(record.get("door_failures") or ()))
            kept[:] = [*streak(record), row]
            if len(kept) >= LIMIT: row["held"] = True
            return {**record, "door_signals": [*(record.get("door_signals") if isinstance(record.get("door_signals"), list) else ()), row]}
        edit_record(repo / ".ceo" / "runs" / slug / "result.json", add)
        record, why = {**result, **read_json(repo / ".ceo" / "runs" / slug / "result.json")}, door_failure(row)
        if row.get("held"):
            answer = 1
            ceo_door.attention(repo, slug, record, f"{why}; {len(kept)} checks in a row were cut off, none gave a verdict: "
                               + "; ".join(f"{one['time']} {one['what']} exited {one['exit']}" for one in kept), stop=row)
            continue
        event(repo, "cut-off", slug, f"{record.get('title') or record['order']}: its merge check was cut off "
                                     f"({len(kept)} of {LIMIT} in a row), and it is checked again unasked: {why}.")
        ceo_door.later(record, f"{why}: no verdict, {len(kept)} of {LIMIT} cut off in a row")
    return answer
