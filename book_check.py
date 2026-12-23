"""The checker that counts the book again (book.py): every check_book_every minutes the tick's wake starts `ceo.py check-book --due`,
one headless call counts again each open intent's merged and planned from the records alone, and the kernel compares its numbers
with the book's; the tries are kept in .ceo/check-book.jsonl, never on main, and the newest verdict is the board's stamp."""
import math, re
from book_count import built_by, families_of, family_serves, unticked
from ceo_base import KERNEL, Path, Refused, blob, claim, datetime, events, git, held, json, now, os, run_bounded, settings, subprocess, sys, timezone
from ceo_serves import map_keys, map_plans
from tools.score import utc
moment = lambda row: utc(row["at"]) or datetime.min.replace(tzinfo=timezone.utc)  # a row's time; one that names none is the oldest
TRIES, LOCK, KEY = "check-book.jsonl", "check-book.lock", ("check-book", "")
def intents_at(repo, commit):
    """Every path under intents/ in commit, and the open intents among them, sorted; none when git cannot list it."""
    ls = git("ls-tree", "-rz", "--name-only", commit, "--", "intents", cwd=repo, text=False)
    tree = set(os.fsdecode(ls.stdout).split("\0")) if ls.returncode == 0 else set()
    return tree, sorted(p for p in tree if re.fullmatch(r"intents/[^/]+\.md", p) and f"{p[:-3]}.closed" not in tree)
def objects(text):
    """Each JSON object a run printed in text, in order, whatever words stand between them."""
    decoder, pos = json.JSONDecoder(), 0
    while (pos := text.find("{", pos)) >= 0:
        try: found, pos = decoder.raw_decode(text, pos)
        except (ValueError, RecursionError): pos += 1
        else: yield found
def answer_of(text, key):
    """The last JSON object in text, {} when there is none; a Claude run's `type: result` line, which holds no key itself, gives
    way to the last object inside its result text."""
    *_, last = {}, *objects(text)
    wraps = last.get("type") == "result" and isinstance(last.get("result"), str) and key not in last
    return answer_of(last["result"], key) if wraps else last
def every(repo):
    """ceo.toml's `check_book_every`: a positive number of minutes, 30 when it names none."""
    given = settings(repo).get("check_book_every", 30)
    if isinstance(given, bool) or not isinstance(given, (int, float)) or not math.isfinite(given) or given <= 0:
        raise Refused(f"ceo.toml's `check_book_every` is {given!r}, not a positive number of minutes")
    return given
def checker(repo):
    """The checker's command: ceo.toml's `checker`, else its [workers] `neon-high`."""
    conf = settings(repo)
    for named in (conf.get("checker"), conf.get("workers.neon-high")):
        if isinstance(named, str) and named.strip(): return named
    raise Refused("ceo.toml names no `checker` and no `neon-high` worker")
def tries(repo):
    """This host's tries, .ceo/check-book.jsonl, each with a time, oldest first."""
    return sorted((r for r in events(repo, TRIES)[0] if isinstance(r.get("at"), str)), key=moment)
def stamp(repo):
    """(at, verdict) of the newest try that reached a verdict, else (None, None)."""
    return next(((r["at"], r["verdict"]) for r in reversed(tries(repo)) if isinstance(r.get("verdict"), str)), (None, None))
def check_due(repo, main):
    """Whether an open intent on main has a keyed Map, and the newest try here is check_book_every minutes old, or there is none."""
    if not any(map_keys(blob(repo, main, p)) for p in intents_at(repo, main)[1]): return False
    rows = tries(repo)
    return not rows or (datetime.now(timezone.utc) - moment(rows[-1])).total_seconds() >= every(repo) * 60  # seconds: a huge every never overflows
def wake(repo, main, children):
    """Once a tick pass: start `ceo.py check-book --due` while a check is due and the checker's login is healthy; check asks
    check_due again under its lock."""
    from ceo_agents import may_call
    if (not main or git("rev-parse", "-q", "--verify", f"{main}^{{commit}}", cwd=repo).returncode or held(repo / ".ceo" / LOCK)
            or (one := children.get(KEY)) and one.poll() is None): return
    try:
        if not check_due(repo, main): return
        model = checker(repo)
    except (Refused, ValueError) as why: return print(f"ceo: no book check: {why}.", flush=True)
    if (repo / ".ceo").mkdir(exist_ok=True) or not may_call(repo, model): return  # its login, probed as every start probes, held by a drain or its floor, probed or not
    with open(repo / ".ceo" / "tick.log", "ab") as log:
        children[KEY] = subprocess.Popen([sys.executable, str(KERNEL), "check-book", "--due"], cwd=repo, stdin=subprocess.DEVNULL,
                                         stdout=log, stderr=log, start_new_session=True)
def member(row):
    """One order as the count reads it: its header, its round (a join's is the round it joins), and the facts that settle
    whether its family merged or was cut: merged, settled by the CEO without a merge (`complete`: landed by hand or a
    picked mock), cut, and `waiting` (a review that passed, or the CEO's yes the door may still try)."""
    return dict(header=row.get("text", "").split("\n## ", 1)[0], round=row.get("round", 1), merged=bool(row.get("merged")),
                complete=bool(row.get("complete")), cut=bool(row.get("cut")), waiting=bool(row.get("reviewed") or row.get("held")))
def records(repo, main, intents, rounds, served):
    """What the checker counts from: each open intent's text, and every member of each order family that serves one of them
    or that a step of one says it is built by, merged or not, whatever that family serves; one that finishes a step the
    book has not ticked is given as not merged, as the book counts it."""
    texts, orders = {p: blob(repo, main, p) for p in sorted({i["intent"] for i in intents})}, {}
    steps = [step for text in texts.values() for _, pieces in map_plans(text) for step in pieces if step[1]]
    waits = unticked(intents, served)
    for family in families_of(rounds):
        ans, as_merged = family_serves(rounds, family["members"], served), [dict(family, merged=True)]  # so built_by says whether it is named
        if (ans.get("serves") in ("line", "on top") and ans.get("intent") in texts
                or any(built_by(family["members"], as_merged, *step, strict=False) for step in steps)):
            orders.update({p: member(dict(rounds[p], merged=False) if family["members"] & waits else rounds[p]) for p in sorted(family["members"])})
    return dict(intents=texts, orders=dict(sorted(orders.items())))
def judged(book, answer):
    """The intents the checker counts otherwise than the book, each with both counts and the checker's why: numbers compared, no words."""
    given = {one["intent"]: one for one in answer if isinstance(one, dict) and isinstance(one.get("intent"), str)}
    off = []
    for item in book:
        said = given.get(item["intent"], {})
        mine, theirs = {k: item[k] for k in ("merged", "planned")}, {k: said[k] if type(said.get(k)) is int else None for k in ("merged", "planned")}
        if mine != theirs:
            why = said.get("why") if isinstance(said.get("why"), str) else ""
            off.append(dict(intent=item["intent"], book=mine, checker=theirs, why=why if said else "the checker gave no count"))
    return off
def check(repo, due=False):
    """`ceo.py check-book`: one try of the checker at the book's count, kept in .ceo/check-book.jsonl; with due (the tick's start),
    none unless check_due still holds under the lock. The checker inherits the lock, so no second check starts beside it."""
    import board
    from ceo_tick import open_intents
    from ceo_workspace import clean
    if (lock := claim(repo / ".ceo" / LOCK)) is None: raise Refused("a book check is running")
    if due and not ((fresh := open_intents(repo)[0]) and check_due(repo, fresh)): return "no book check: none is due now"
    found, main = (status := board.status_file(repo, "check-book", records=(kept := {})))["book"], status["main"]
    opened = intents_at(repo, main)[1]
    intents = [i for i in found["intents"] if i["intent"] in opened]  # a closed one an open need shows is not counted
    off, model, why = None, None, None if intents else "the book holds no open intent"
    if not why:
        try:  # every try is kept, a checker that cannot start or be read too
            model, folder = checker(repo), repo / ".ceo" / "check-book"
            folder.mkdir(parents=True, exist_ok=True)
            book = [{k: i.get(k) for k in ("intent", "title", "merged", "planned", "state")} for i in intents]
            told = (Path(__file__).with_name("routines") / "check-book.md").read_text(encoding="utf-8") + "\n## The book\n\n" + json.dumps(
                book, ensure_ascii=False, indent=1) + "\n\n## The records\n\n" + json.dumps(
                records(repo, main, intents, kept.get("rounds") or {}, kept.get("served") or {}), ensure_ascii=False, indent=1) + "\n"
            cmd, env = clean(repo, model)
            with open(folder / "checker.log", "wb+") as log:
                code, _, out = run_bounded(cmd, folder, log, 600, [], stdin=told.encode("utf-8", "replace"), env=env, keep=(lock,)), log.seek(0), log.read().decode("utf-8", "replace")
            if code != 0: raise Refused(f"the checker exited {code}" if code is not None else "the checker did not end within 600 s")
            if not isinstance((answer := answer_of(out, "intents")).get("intents"), list):
                raise Refused("the checker's answer holds no `intents` list")
            off = judged(book, answer["intents"])
        except (Refused, OSError, ValueError) as no: why = str(no) if isinstance(no, Refused) else f"the checker could not start or be read: {no}"
    with open(repo / ".ceo" / TRIES, "a", encoding="utf-8") as kept_rows:
        kept_rows.write(json.dumps(row := dict(at=now(), main=main, checker=model, verdict=None if off is None else f"{len(off)} of {len(intents)} off" if off else "honest",
                                     off=off or [], why=why), ensure_ascii=False) + "\n")
    return f"checked {len(intents)} intents: {row['verdict']}" if row["verdict"] else f"no book check: {why}"
