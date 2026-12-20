"""A ruling is never lost at save: the decider's checked answer is kept beside its stop and applied again on a later
main without asking the decider, and the check's verdict, kept with the base it ran on, is reused while main moved
only by records or drafts (as the drafters' and the book's record commits move it every few minutes)."""
from ceo_release import *
PROBE_ERROR = re.compile(
    r"(?m)^(?:(?:ModuleNotFoundError|ImportError|SyntaxError|IndentationError|TabError|FileNotFoundError):"
    r"|(?!== ceo |AssertionError:)[^\n]*: [^\n]*(?:No such file or directory|command not found|syntax error))[^\n]*$")
RECORD_FOLDERS = ("orders/", "plans/", "intents/", "drafts/", "bugs/", "results/")  # and top-level *.md, book.jsonl
ANSWER, VERDICT = "ruling.json", "checked.json"  # beside the stop, in .ceo/decisions/<its id>/


def probe(repo, base, writes, order, timeout):
    """The drafted writes' ./gate.sh on base, when base has one, then the drafted order's done-when on base; refused
    with why when either fails."""
    with tempfile.TemporaryDirectory() as away, tempfile.TemporaryFile(buffering=0) as log:
        if "gate.sh" in listed(repo, base, "gate.sh").splitlines():
            candidate = commit_files(repo, base, writes, "Check drafted order", "draft gate")
            survivors = []
            code = replayed(repo, candidate, "./gate.sh", Path(away) / "gate", log,
                            timeout, {"survivors": survivors}, log.fileno(), "draft gate")
            if code != 0 or survivors:
                log.seek(0)
                detail = log.read().decode("utf-8", errors="replace")[-4000:].strip()
                outcome = f"exited {code}" if code is not None else f"timed out after {timeout} seconds"
                raise Refused(f"the drafted order's ./gate.sh {outcome}; survivors {survivors}: {detail}")
            log.seek(0)
            log.truncate()
        survivors = []
        code = replayed(repo, base, parse_order(order)[1], Path(away) / "probe", log,
                        timeout, {"survivors": survivors}, log.fileno(), "draft done-when")
        log.seek(0)
        diagnostic = PROBE_ERROR.search(log.read().decode("utf-8", errors="replace"))
    if code is None:
        raise Refused(f"the drafted done-when timed out after {timeout} seconds on {base}")
    if survivors:
        raise Refused(f"the drafted done-when left processes alive: {survivors}")
    if code != 0 and diagnostic:
        raise Refused(f"the drafted done-when is broken on {base}: {diagnostic[0]}")


def is_record(path):
    """Whether a path main changed is a record or a draft, which no check of a drafted order reads as code."""
    return path.startswith(RECORD_FOLDERS) or "/" not in path and (path.endswith(".md") or path == "book.jsonl")


def records_only(repo, old, new, stall, writes):
    """Whether main at new holds old, and every path changed since is a record or a draft, none of the stopped order's
    own family and none the ruling writes."""
    if old == new:
        return True
    if git("merge-base", "--is-ancestor", old, new, cwd=repo).returncode:
        return False
    changed = git("diff", "--name-only", "-z", "--no-renames", old, new, cwd=repo, text=False)
    if changed.returncode:
        return False
    number, own = stall["slug"].split("-", 1)[0], f"orders/{stall['slug']}.md"
    family = {own}
    with contextlib.suppress(Refused, OSError, ValueError, KeyError):
        family |= set(own_families(order_snapshot(repo, new)).get(own, {}).get("members", ()))
    for path in os.fsdecode(changed.stdout).split("\0")[:-1]:
        stem = path[:-4] + ".md" if path.endswith(".cut") else path
        if not is_record(path) or path in writes or stem in family or path.startswith(f"orders/{number}-"):
            return False
    return True


def verdict(repo, stall, raw, base, writes, check):
    """check() run, or its kept verdict reused: one kept for the same answer on an earlier base that main moved from only
    by records or drafts (records_only). A refusal is kept too and raised again; no verdict is kept where the stop has
    no folder yet."""
    path = repo / ".ceo" / "decisions" / identity(stall) / VERDICT
    key, old = hashlib.sha256(raw.encode("utf-8", "surrogatepass")).hexdigest(), read_json(path)
    if old.get("answer") == key and isinstance(old.get("base"), str) and records_only(repo, old["base"], base, stall, writes):
        if old.get("refused"):
            raise Refused(old["refused"])
        return
    def keep(refused):
        if path.parent.is_dir():
            write_json(path, {"answer": key, "base": base, "refused": refused, "time": now("microseconds")})
    try:
        check()
    except Refused as why:
        keep(str(why))
        raise
    keep(None)


def kept_answer(folder):
    """The decider's answer kept beside its stop, which the next pass applies again without asking; None for none."""
    found = read_json(folder / ANSWER).get("answer")
    return found if isinstance(found, str) else None


def given(folder):
    """The answer a decider printed (DECISION.json) that no run kept, as one cut off before its save leaves it: taken as
    its first answer, checked and refused back once like any, and never asked for again; None for none."""
    with contextlib.suppress(OSError, ValueError):
        if isinstance(json.loads(text := (folder / "DECISION.json").read_text(encoding="utf-8")), dict):
            return text.strip()
    return None


def keep_answer(folder, raw):
    """Keep the answer that stands, before it is applied: a save main refuses loses no ruling."""
    write_json(folder / ANSWER, {"answer": raw, "time": now("microseconds")})
