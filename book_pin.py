"""`ceo.py pin`: the owner's remark on a place of a screen, kept word for word in book.jsonl on main and handed to the project's CEO
through `ceo.py tell`'s queue; the CEO settles it alone (`--take`: an order, or nothing with why), and the tick marks it fixed once
that order's line of work merges, with the merge and its minutes. A pin is never a need and never asks the owner anything.
Its rows, each `"pin": true` with its `id`, `at` and `main`: `open` (`where`, `words`), `taken` (`did`, `order`), `fixed` (`merge`,
`minutes`). The rows, the fold and the forms are pure; git, the book's commit and the hand-over are at the edges."""
import re
from ceo_base import Refused, blob, git, json, now
from tools.score import utc
SHA, NUMBER = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}"), re.compile(r"[0-9]{1,9}")
DID = re.compile(r"(?:order (?P<n>[0-9]{1,9})|(?P<path>orders/(?P<m>[0-9]{1,9})-[^\s/]+\.md))(?::\s*\S.*)?|nothing:\s*\S.*", re.S)
FIELDS = {"open": ("where", "words"), "taken": ("did", "order"), "fixed": ("merge", "minutes")}
SHOWN = ("id", "where", "words", "at", "state", "did", "order", "merge", "minutes")
USAGE = "a pin is `ceo.py pin --where <place> <words>` or `ceo.py pin --take <id> \"<did>\"`"


# The pure part.
def one_line(text):
    return text.splitlines() == [text]


def checked(where, words):
    """The place and the words of a new pin as given, or Refused: the place one line of 1 to 300 characters, the words 1 to
    2,000, neither blank nor holding a lone surrogate (it cannot be written as UTF-8)."""
    if not where.strip() or len(where) > 300 or not one_line(where) or re.search("[\ud800-\udfff]", where):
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
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):  # never splitlines(): U+2028 may be in words
        try: row = json.loads(line)
        except (ValueError, RecursionError): continue
        if not (isinstance(row, dict) and row.get("pin") is True and type(row.get("id")) is int and row.get("state") in FIELDS
                and isinstance(row.get("at"), str) and isinstance(row.get("main"), str) and SHA.fullmatch(row["main"])):
            continue
        own = FIELDS[row["state"]]
        if row["state"] == "open" and not all(isinstance(row.get(k), str) for k in own): continue
        if row["state"] == "taken" and not (isinstance(row.get("did"), str) and (row.get("order") is None or type(row.get("order")) is int)): continue
        if row["state"] == "fixed" and not (isinstance(row.get("merge"), str) and type(row.get("minutes")) is int): continue
        rows.append({"id": row["id"], "state": row["state"], "at": row["at"], **{k: row[k] for k in own if k in row}})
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


def append(repo, what, rows_for):
    """Append to book.jsonl on main the rows rows_for(base, its pins) gives: (rows, result); nothing when none."""
    from book import book_text
    from ceo_records import record_on_main
    def change(base):
        old = book_text(repo, base)
        rows, result = rows_for(base, fold(rows_of(old)))
        if not rows: return None
        added = "".join(json.dumps({"pin": True, **row, "main": base}, ensure_ascii=False) + "\n" for row in rows)
        return {"book.jsonl": old + "\n" * (old[-1:] not in ("", "\n")) + added}, what(result), result
    return record_on_main(repo, "the pin", change)


def pin(repo, where, words):
    """Record a new open pin; its id, one above the highest."""
    checked(where, words)
    def rows_for(base, kept):
        number = max(kept, default=0) + 1
        return [{"id": number, "where": where, "words": words, "at": now(), "state": "open"}], number
    return append(repo, lambda n: f"The book: pin {n}", rows_for)


def take(repo, number, did):
    """Settle an open pin: the CEO's `taken` row."""
    did, order = did_of(did)
    def rows_for(base, kept):
        if kept.get(number, {}).get("state") != "open":
            raise Refused(f"pin {number} is not open" if number in kept else f"no pin {number} is in the book")
        return [{"id": number, "state": "taken", "did": did, **({"order": order} if order is not None else {}), "at": now()}], number
    return append(repo, lambda n: f"The book: pin {n} taken", rows_for)


def owed_by(pin):
    """What a taken pin waits on: the exact order path its `did` names, else the order number."""
    found = DID.fullmatch(pin.get("did", ""))
    return found["path"] if found and found["path"] else pin["order"]


def carries_on(first, later):
    """Whether a legacy round's title `<title>, round <n>…` or `<title>: round <n>…` carries on first's title: equal to
    <title>, or <title> then `:` or `,` and more."""
    stem = re.match(r"(.*?\S)[,:]? round [0-9]+(?!\w)", later)
    return bool(stem and re.fullmatch(rf"{re.escape(stem[1])}(?:[:,]\s.*)?", first, re.S))


def legacy_firsts(orders, kin):
    """{legacy round: the first round it carries on}: each round after the first without REPLACES whose line holds no
    first, joined to the only first of its number whose title its own title carries on; none when two or none do."""
    from ceo_serves import order_title
    number = lambda p: re.match(r"orders/([0-9]+)-", p)[1]
    firsts = [p for p, row in orders.items() if row["round"] == 1 and not row["replaces"]]
    found = {}
    for path, row in orders.items():
        if row["round"] < 2 or row["replaces"] or any(p in firsts for p in kin[path]): continue
        title = order_title(row["text"])
        mine = [p for p in firsts if number(p) == number(path) and carries_on(order_title(orders[p]["text"]), title)]
        if len(mine) == 1: found[path] = mine[0]
    return found


def merges(repo, base, wanted):
    """{order path or number in wanted: [(full merge sha, its time)]}: each merge into base of the order's line of work, its own or
    a later round's or revision's (`Revises:` followed), from the orders filed in base and this folder's run records. A path is
    owed by its own line only, never by a namesake sharing its number."""
    from ceo_base import read_json, slugify
    from ceo_orders import order_snapshot, own_families
    orders = order_snapshot(repo, source=base)
    for path, row in orders.items():  # a round whose unmerged run was swept ran, failed or cut: its tombstone tells its legacy rounds whose they are
        if not (row["state"] or row["merged"]) and read_json(repo / ".ceo" / "swept" / slugify(path.rsplit("/", 1)[1][:-3]), None) is not None:
            orders[path] = dict(row, state="failed")
    kin, number, found = {p: set() for p in orders}, lambda p: int(re.match(r"orders/([0-9]+)-", p)[1]), {}
    for family in own_families(orders).values():  # each round with every own line it is read in: a legacy round without
        for one in family["members"]: kin[one] |= family["members"]  # REPLACES sits alone, yet in the line of the first that ran
    for path, first in legacy_firsts(orders, kin).items():  # several firsts ran: a legacy round left alone is the line of the
        for one in (joined := kin[path] | kin[first]): kin[one] |= joined  # one first whose title it carries on, if one only
    def line_of(start):  # start's own line, and back through the rounds and revisions it carries on, theirs too
        line, todo = set(), [start]
        while todo:
            if (one := todo.pop()) in line or one not in kin: continue
            line.add(one)
            todo += [*kin[one], *(r for p in kin[one] if (r := orders[p].get("revises")) in orders)]
        return line
    for path, row in orders.items():
        if not (isinstance(row.get("merged"), str) and re.fullmatch(r"[0-9a-fA-F]{4,64}", row["merged"])): continue
        line = line_of(path)
        numbers = {number(one) for one in line}
        if not (owed := {k for k in wanted if (k in line if isinstance(k, str) else k in numbers)}): continue
        got = git("log", "-1", "--format=%H %ct", f"{row['merged']}^{{commit}}", "--", cwd=repo)
        if got.returncode or len(parts := got.stdout.split()) != 2 or not SHA.fullmatch(parts[0]) or not parts[1].isdecimal() \
                or git("merge-base", "--is-ancestor", parts[0], base, cwd=repo).returncode:
            continue
        for n in owed: found.setdefault(n, []).append((parts[0], int(parts[1])))
    return found


def settle(repo, main):
    """Once a tick pass: one commit of a `fixed` row for every taken pin whose order's line of work merged; none when nothing is owed."""
    def owed(base, kept):
        taken = {n: p for n, p in kept.items() if p["state"] == "taken" and "order" in p}
        found = merges(repo, base, {owed_by(p) for p in taken.values()}) if taken else {}
        return [(n, max(found[owed_by(p)], key=lambda m: m[1])) for n, p in taken.items() if owed_by(p) in found]
    if not main or not owed(main, fold(rows_of(blob(repo, main, "book.jsonl")))): return  # read here first: no fetch while none is owed
    def rows_for(base, kept):
        due = owed(base, kept)
        return [{"id": n, "state": "fixed", "merge": sha, "minutes": minutes(kept[n]["at"], when), "at": now()} for n, (sha, when) in due], len(due)
    try:
        if saved := append(repo, lambda n: f"The book: {n} pin(s) fixed", rows_for): print(f"ceo: {saved} pin(s) fixed, recorded on main.", flush=True)
    except Refused as why: print(f"ceo: refused: {why}.", flush=True)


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
        if detach and ceo_tell.detached(repo, record["id"], number): return 0
        ceo_tell.drain(repo, told())
        return 0
    if words[:1] == ["--take"] and len(words) >= 3 and NUMBER.fullmatch(words[1]):
        print(f"ceo: pin {take(repo, int(words[1]), ' '.join(words[2:]))} taken.")
        return 0
    raise Refused(USAGE)
