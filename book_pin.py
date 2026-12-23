"""`ceo.py pin`: the owner's remark on a place of a screen, kept word for word in book.jsonl on main and handed to the project's CEO
through `ceo.py tell`'s queue; the CEO settles it alone (`--take`: an order, or nothing with why), and the tick marks it fixed once
that order's line of work merges, with the merge and its minutes. A pin is never a need and never asks the owner anything.
Its rows, each `"pin": true` with its `id`, `at` and `main`: `open` (`where`, `words`), `taken` (`did`, `order`), `fixed` (`merge`,
`minutes`). The rows, the fold and the forms are pure; git, the book's commit and the hand-over are at the edges."""
import re
import book
from book_count import within
from ceo_base import Refused, blob, git, now
from ceo_orders import order_snapshot, own_families
from ceo_serves import lineage
from tools.score import utc
NUMBER = re.compile(r"[0-9]{1,9}")
DID = re.compile(r"(?:order (?P<n>[0-9]{1,9})|(?P<path>orders/(?P<m>[0-9]{1,9})-[^\s/]+\.md))(?::\s*\S.*)?|nothing:\s*\S.*", re.S)
FIELDS = {"open": {"where": (str,), "words": (str,)}, "taken": {"did": (str,), "order": (int, type(None))}, "fixed": {"merge": (str,), "minutes": (int,)}}
SHOWN = ("id", "where", "words", "at", "state", "did", "order", "merge", "minutes")
USAGE = "a pin is `ceo.py pin --where <place> <words>` or `ceo.py pin --take <id> \"<did>\"`"


# The pure part.
def checked(where, words):
    """The place and the words of a new pin as given, or Refused: the place one line of 1 to 300 characters, the words 1 to
    2,000, neither blank nor holding a lone surrogate (it cannot be written as UTF-8)."""
    if not where.strip() or len(where) > 300 or where.splitlines() != [where] or re.search("[\ud800-\udfff]", where):
        raise Refused("a pin's place is one line of 1 to 300 characters")
    if not words.strip() or len(words) > 2000 or re.search("[\ud800-\udfff]", words):
        raise Refused("a pin's words are 1 to 2,000 characters, not blank")
    return where, words


def did_of(did):
    """(did, the order number it names or None), or Refused: `order <n>` or `orders/<n>-<slug>.md`, each with an optional
    `: <note>`, or `nothing: <why>`; the note or the why, not blank, may run over several lines."""
    found = not re.search("[\ud800-\udfff]", did) and len(did) <= 2000 and DID.fullmatch(did)
    if not found:
        raise Refused("a pin is settled by `order <n>[: note]`, `orders/<n>-<slug>.md[: note]` or `nothing: <why>`")
    number = found["n"] or found["m"]
    return did, int(number) if number else None


def rows_of(text):
    """book.jsonl's pin rows, in order, each with its state's own keys and nothing else; any other row is dropped."""
    rows = []
    for row in book.json_rows(text):
        own = FIELDS.get(row["state"], {}) if isinstance(row.get("state"), str) else {}
        if own and row.get("pin") is True and type(row.get("id")) is int and all(type(row.get(k)) in kinds for k, kinds in own.items()):
            rows.append({k: row[k] for k in ("id", "state", "at", *own) if k in row})
    return rows


def fold(rows):
    """{id: the pin at its latest state}: opened once (the first opening of an id counts), taken while open, fixed while
    taken; its `at` the opening's. Keys in SHOWN's order."""
    pins = {}
    for row in rows:
        pin, state = pins.get(row["id"]), row["state"]
        if state == "open" and pin is None:
            pins[row["id"]] = dict(row)
        elif pin is not None and (pin["state"], state) in (("open", "taken"), ("taken", "fixed")):
            pin.update({k: v for k, v in row.items() if k not in ("id", "at")})
    return {n: {k: pin[k] for k in SHOWN if k in pin} for n, pin in sorted(pins.items())}


def minutes(at, merged):
    """Whole minutes from the pin's `at` to the merge's time (seconds since the epoch), at least 0."""
    start = utc(at)
    return max(0, int(merged - start.timestamp()) // 60) if start else 0


def line_of(number, where, words):
    """The one line the CEO is handed, and how it settles the pin."""
    return (f"pin {number} at {where}: {words}\n\nSettle it alone, one of: `ceo.py pin --take {number} \"order <n>[: note]\"` "
            f"(the order you file or that already holds it) or `ceo.py pin --take {number} \"nothing: <why>\"`.")


# The edges.
def pins(repo, main):
    """The pins of book.jsonl in main, folded: the book's `pins`."""
    return list(fold(rows_of(blob(repo, main, "book.jsonl") if main else "")).values())


def append(repo, rows_for):
    """Append to book.jsonl on main the pin rows rows_for(base, its pins) gives, as (rows, message, result): the result; nothing when none."""
    def pin_rows(base, old):
        rows, message, result = rows_for(base, fold(rows_of(old)))
        return [{"pin": True, **row, "main": base} for row in rows], message, result
    return book.add_rows(repo, "the pin", pin_rows)


def pin(repo, where, words):
    """Record a new open pin; its id, one above the highest."""
    checked(where, words)
    def rows_for(base, kept):
        number = max(kept, default=0) + 1
        return [{"id": number, "where": where, "words": words, "at": now(), "state": "open"}], f"The book: pin {number}", number
    return append(repo, rows_for)


def take(repo, number, did):
    """Settle an open pin: the CEO's `taken` row."""
    did, order = did_of(did)
    def rows_for(base, kept):
        if kept.get(number, {}).get("state") != "open":
            raise Refused(f"pin {number} is not open" if number in kept else f"no pin {number} is in the book")
        return ([{"id": number, "state": "taken", "did": did, **({"order": order} if order is not None else {}), "at": now()}],
                f"The book: pin {number} taken", number)
    return append(repo, rows_for)


def owed_by(pin):
    """What a taken pin waits on: the exact order path its `did` names, else the order number."""
    found = DID.fullmatch(pin.get("did", ""))
    return found["path"] if found and found["path"] else pin["order"]


def merges(repo, base, wanted):
    """{order path or number in wanted: [(full merge sha, its time)]}: each merge into base of the order's line of work, its own or
    a later round's or revision's (`Revises:` followed), from the orders filed in base and this folder's run records. A path is
    owed by its own line only, never by a namesake sharing its number."""
    orders, found = order_snapshot(repo, source=base), {}
    families = own_families(orders)
    landed = within(repo, base, [row["merged"] for row in orders.values()])
    for path in (p for p, row in orders.items() if isinstance(row["merged"], str) and row["merged"] in landed):
        line = set().union(*(families[p]["members"] for p in lineage(orders, path)))  # back through what it replaces and revises
        numbers = {int(re.match(r"orders/([0-9]+)-", one)[1]) for one in line}
        if owed := {k for k in wanted if (k in line if isinstance(k, str) else k in numbers)}:
            sha, when = git("log", "-1", "--no-show-signature", "--format=%H %ct", f"{orders[path]['merged']}^{{commit}}", "--", cwd=repo).stdout.split()
            for n in owed: found.setdefault(n, []).append((sha, int(when)))
    return found


def settle(repo, main):
    """Once a tick pass: one commit of a `fixed` row for every taken pin whose order's line of work merged; none when nothing is owed."""
    def rows_for(base, kept):
        taken = {n: owed_by(p) for n, p in kept.items() if p["state"] == "taken" and "order" in p}
        found = merges(repo, base, set(taken.values())) if taken else {}
        last = {n: max(found[order], key=lambda merge: merge[1]) for n, order in taken.items() if order in found}
        rows = [{"id": n, "state": "fixed", "merge": sha, "minutes": minutes(kept[n]["at"], when), "at": now()} for n, (sha, when) in last.items()]
        return rows, f"The book: {len(rows)} pin(s) fixed", f"{len(rows)} pin(s) fixed,"
    if main and rows_for(main, fold(rows_of(blob(repo, main, "book.jsonl"))))[0]:  # read here first: no fetch while none is owed
        book.told(append, repo, rows_for)


def main(repo, told, words):
    """`ceo.py pin`: --where <place> <words>... records and hands over (exit 0 once both are done, whatever the CEO's run then
    does); --take <id> <did>... settles. Refused, it writes and hands nothing. `--detach --where <place> [--] <words>...` (the
    app's) records, prints the pin's id alone as its last line and ends, a child in its own session handing it over."""
    import ceo_tell
    detach = words[:1] == ["--detach"]
    words = words[1:] if detach else words
    if detach and words[:1] == ["--where"] and words[2:3] == ["--"]: words = words[:2] + words[3:]
    if words[:1] == ["--where"] and len(words) >= 3:
        where, said = words[1], " ".join(words[2:])
        number = pin(repo, *checked(where, said))
        print(f"ceo: recorded pin {number}.", flush=True)
        record = ceo_tell.queue(repo, line_of(number, where, said), None)
        if not (detach and ceo_tell.detached(repo, record["id"], number)): ceo_tell.drain(repo, told())
        return 0
    if words[:1] == ["--take"] and len(words) >= 3 and NUMBER.fullmatch(words[1]):
        print(f"ceo: pin {take(repo, int(words[1]), ' '.join(words[2:]))} taken.")
        return 0
    raise Refused(USAGE)
