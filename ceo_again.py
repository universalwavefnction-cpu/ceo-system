"""A review blocked for good is made again: once more in a fresh copy, then by each stand-in reviewer, then decided."""
from ceo_records import *
from ceo_judged import command_of  # a review record names its reviewer as a dict, an older one as a bare string
# How the reason of a review whose block nothing else retries begins: no copy, no start, a wall clock, ceo.py stopped.
FINAL = ("no copy of commit ", "the reviewer could not start: ", "the reviewer ran past the ",
         "a replayed command ran past the ", "ceo.py itself stopped: ", "the stand-in reviewer gave no verdict, ")
STAND_INS = ["astra", "neon"]  # ceo.toml's standin_reviewers, when it names none: Astra, then Neon (OWNER.md, 2026-12-07)


def gave_none(record, why):
    """A stand-in runs once: its answer unreadable or an api error, its review is blocked for good, with no retry, so
    again() hands it to the next stand-in. The reason; None for a reviewer that is no stand-in, retried as before."""
    if record.get("stand_in"):
        record["verdict"] = "blocked"
        return f"the stand-in reviewer gave no verdict, {record['stand_in']}: {why}"
    return None


def stand_in(repo, record):
    """The command of the stand-in a review's record names, when ceo.toml has it under [workers]; else None."""
    name = record.get("stand_in")
    command = settings(repo).get(f"workers.{name}") if isinstance(name, str) and name else None
    return str(command) if command else None


def next_stand_in(repo, slug, record):
    """The first of standin_reviewers that may review this build: under [workers], not its builder (by the order's
    ## Worker or the run's recorded worker), not of its builder's vendor unless same_vendor_review, never a Claude
    reviewer for a Claude build, and not one the record's `again` already names; None when none is left."""
    conf = settings(repo)
    result = read_json(repo / ".ceo" / "runs" / slug / "result.json")
    built = str(result.get("worker") or "")
    try:
        named = parse_order((repo / str(result.get("order"))).read_text(encoding="utf-8"))[2]
    except (OSError, UnicodeDecodeError, Refused):
        named = None
    names = conf.get("standin_reviewers", STAND_INS)
    tried = {str(one.get("reviewer")) for one in record.get("again", ()) if isinstance(one, dict)}
    try:
        theirs = vendor_of(conf, built) if built else None
    except Refused:
        theirs = None
    for name in names if isinstance(names, list) else [names]:
        command = conf.get(f"workers.{name}")
        if not isinstance(name, str) or not command or name in tried or str(command) in tried:
            continue
        if name == named or str(command) in (built, str(command_of(record.get("reviewer")))):
            continue  # nobody reviews its own build
        try:
            vendor = vendor_of(conf, str(command))
        except Refused:
            continue
        if theirs == vendor and (vendor == "claude" or conf.get("same_vendor_review") is not True):
            continue
        return name
    return None


def again(repo, path, found):
    """In heal(): a review blocked for one of FINAL's reasons, its order active and its review lock free, is made once
    more (no `again` yet), then by the next stand-in; with none left it stays blocked for the stall clock. True when
    the record is this mover's to judge, moved or not."""
    reason, slug = str(found.get("reason")), path.parent.name
    if found.get("verdict") != "blocked" or not reason.startswith(FINAL):
        return False
    if not order_active(repo, slug) or held(repo / ".ceo" / "locks" / f"{slug}.review"):
        return True
    history = [one for one in found.get("again", ()) if isinstance(one, dict)] if isinstance(found.get("again"), list) else []
    if history:
        name = next_stand_in(repo, slug, {**found, "again": history})
        if name is None:
            return True  # the chain is spent: blocked, its whole history kept, for the stall clock and the decider
        fields, why = {"stand_in": name}, f"the next pass reviews it by the stand-in {name}: {reason}"
    else:
        name, fields, why = str(command_of(found.get("reviewer"))), {}, f"the next pass reviews it once more in a fresh copy: {reason}"
    entry = {"at": now(), "reviewer": name, "why": reason}
    edit_record(path, lambda record: {**record, **fields, "verdict": "retry", "reason": why, "again": [*history, entry]}
                if (record.get("verdict"), record.get("reason"), record.get("again")) == ("blocked", found.get("reason"), found.get("again"))
                else None)
    return True
