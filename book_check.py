"""The checker that counts the book again (book.py): every check_book_every minutes the tick's wake starts `ceo.py check-book --due`,
one headless call counts again each open intent's merged and planned from the records alone, and the kernel compares its numbers
with the book's; the tries are kept in .ceo/check-book.jsonl, never on main, and the newest verdict is the board's stamp."""
import math, re
from ceo_base import KERNEL, Path, Refused, blob, claim, datetime, events, git, held, json, listed, now, run_bounded, subprocess, sys, timezone
from tools.score import utc
moment = lambda row: utc(row["at"]) or datetime.min.replace(tzinfo=timezone.utc)  # a row's time; one that names none is the oldest
TRIES, LOCK, KEY = "check-book.jsonl", "check-book.lock", ("check-book", "")
def every(repo):
    """ceo.toml's `check_book_every`: a positive number of minutes, 30 when it names none."""
    from ceo_decisions import settings
    given = settings(repo).get("check_book_every", 30)
    if isinstance(given, bool) or not isinstance(given, (int, float)) or not math.isfinite(given) or given <= 0:
        raise Refused(f"ceo.toml's `check_book_every` is {given!r}, not a positive number of minutes")
    return given
def checker(repo):
    """The checker's command: ceo.toml's `checker`, else its [workers] `neon-high`."""
    from ceo_decisions import settings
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
    from ceo_serves import map_keys
    tree = listed(repo, main, "intents").split("\n")
    if not any(map_keys(blob(repo, main, p)) for p in tree if re.fullmatch(r"intents/[^/]+\.md", p) and p[:-3] + ".closed" not in tree): return False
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
    """What the checker counts from: each open intent's text, and every member of each order family serving one of them."""
    from book_count import families_of, family_serves
    named, orders = {i["intent"] for i in intents}, {}
    for family in families_of(rounds):
        ans = family_serves(rounds, family["members"], served)
        if ans.get("serves") in ("line", "on top") and ans.get("intent") in named:
            orders.update({p: member(rounds[p]) for p in sorted(family["members"])})
    return dict(intents={p: blob(repo, main, p) for p in sorted(named)}, orders=dict(sorted(orders.items())))
def whole(n):
    return n if isinstance(n, int) and not isinstance(n, bool) else None
def judged(book, answer):
    """The intents the checker counts otherwise than the book, each with both counts and the checker's why: numbers compared, no words."""
    given = {one["intent"]: one for one in answer if isinstance(one, dict) and isinstance(one.get("intent"), str)}
    off = []
    for item in book:
        said = given.get(item["intent"], {})
        mine, theirs = {k: item[k] for k in ("merged", "planned")}, {k: whole(said.get(k)) for k in ("merged", "planned")}
        if mine != theirs:
            why = said.get("why") if isinstance(said.get("why"), str) else ""
            off.append(dict(intent=item["intent"], book=mine, checker=theirs, why=why if said else "the checker gave no count"))
    return off
def check(repo, due=False):
    """`ceo.py check-book`: one try of the checker at the book's count, kept in .ceo/check-book.jsonl; with due (the tick's start),
    none unless check_due still holds under the lock. The checker inherits the lock, so no second check starts beside it."""
    import board
    from ceo_decisions import last_object
    from ceo_tick import open_intents
    from ceo_workspace import clean
    if (lock := claim(repo / ".ceo" / LOCK)) is None: raise Refused("a book check is running")
    if due and not ((fresh := open_intents(repo)[0]) and check_due(repo, fresh)): return "no book check: none is due now"
    found, main = (status := board.status_file(repo, "check-book", records=(kept := {})))["book"], status["main"]
    tree = set(listed(repo, main, "intents").split("\n")) if main else set()  # open as check_due reads it: no .closed beside it
    intents = [i for i in found["intents"] if f"{i['intent'][:-3]}.closed" not in tree]  # a closed one an open need shows is not counted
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
            if isinstance(answer := json.loads(last_object(out)), dict) and answer.get("type") == "result" and isinstance(answer.get("result"), str):
                answer = json.loads(last_object(answer["result"]))  # a Claude stand-in's stream-json: the object inside its result text
            if not isinstance(answer, dict) or not isinstance(answer.get("intents"), list):
                raise Refused("the checker's answer holds no `intents` list")
            off = judged(book, answer["intents"])
        except (Refused, OSError, ValueError) as no: why = str(no) if isinstance(no, Refused) else f"the checker could not start or be read: {no}"
    with open(repo / ".ceo" / TRIES, "a", encoding="utf-8") as kept_rows:
        kept_rows.write(json.dumps(row := dict(at=now(), main=main, checker=model, verdict=None if off is None else f"{len(off)} of {len(intents)} off" if off else "honest",
                                     off=off or [], why=why), ensure_ascii=False) + "\n")
    return f"checked {len(intents)} intents: {row['verdict']}" if row["verdict"] else f"no book check: {why}"
