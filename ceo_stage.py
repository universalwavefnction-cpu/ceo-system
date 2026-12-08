"""Where one round of a piece of work stands, in the names of its checked blueprint (blueprint/Work.tla): records alone."""
from ceo_base import THREE_TODAY, Refused

KEYS = ("result", "review", "swept", "cut", "by_hand", "on_main", "begun", "at_work")  # each read by where()'s caller
def ceo_merge_pending(result):
    override = result.get("ceo_merge") or {}
    return bool(override and override.get("head") == result.get("head")
                and not override.get("tried") and not result.get("merged"))
def where(records):
    """{"stage", "review", "yes"}: a name of Work.tla's Stages, one of its Reviews, and whether the CEO's yes is held,
    which only approved and checking hold (YesHeld). records holds KEYS, a missing one raising KeyError; a sweep's
    tombstone stands for a missing result, as order_snapshot reads it."""
    result = records["result"] or records["swept"]
    stage, review = standing(result, *(records[key] for key in KEYS[1:]))
    return {"stage": stage, "review": review, "yes": stage in ("approved", "checking") and ceo_merge_pending(result)}
def standing(result, review, swept, cut, by_hand, on_main, begun, work):
    """(stage, review) by the first rule that matches; only a piece in review has a review but none."""
    ours = review.get("commit") == result.get("head")
    verdict = review.get("verdict") if ours else None
    if by_hand or result.get("merged") and on_main:  # a merged piece is never cut (Work.tla's cut)
        return "merged", "none"
    if cut:
        return "cut", "none"
    if work == "door" or result.get("merged"):  # merged on the server, not yet on a main tip read
        return "checking", "none"
    if work == "run" or result.get("state") == "retry" or begun and not result:  # a run cut off: settle() judges it
        return "building", "none"
    if result.get("state") != "done":  # a build that does not pass is filed again (BuildFails)
        return "filed", "none"
    if result.get("pr") and ours and (ceo_merge_pending(result) or verdict == "survives" and not result.get("attention")):
        return "approved", "none"  # the door's own rule: a first red at the door, or a yes after two, stays approved
    if verdict == "fails" and review.get("door"):  # red twice at the door: sent back, as a check red alone (RedAlone)
        return "building", "none"
    if work == "review":
        return "reviewing", "running"
    if verdict == "blocked" and str(review.get("reason")).startswith(f"the reviewer {THREE_TODAY}"):
        return "reviewing", "silent"  # the blueprint leaves the three-a-day cap out
    return "reviewing", verdict if verdict in ("survives", "fails", "blocked") else "due"  # retry() makes it due

# blueprint/main.cfg's moves as TLC finds them in its state graph (order 613, step 2): each name maps a standing before the
# move, (stage, review, yes), to those it may leave the piece in. A step changing no piece's standing is no move here.
# A change to Work.tla or main.cfg derives them again, with the hashes test_stage.py pins.
FILED, BUILDING, APPROVED, CHECKING, MERGED, CUT = ((stage, "none", False) for stage in
                                                    ("filed", "building", "approved", "checking", "merged", "cut"))
DUE, RUNNING, ANSWERED, SILENT, SURVIVES, FAILS, BLOCKED = (("reviewing", review, False) for review in
                                                           ("due", "running", "answered", "silent", "survives", "fails", "blocked"))
APPROVED_YES, CHECKING_YES = ("approved", "none", True), ("checking", "none", True)
SETTLED = {ANSWERED: {SURVIVES, FAILS, BLOCKED}, SILENT: {BLOCKED}}  # Removed and SetAside alike
MOVES = {"started": {FILED: {BUILDING}}, "done": {BUILDING: {DUE}}, "BuildFails": {BUILDING: {FILED}},
         "CopyMade": {DUE: {RUNNING}}, "ReviewerEnds": {RUNNING: {ANSWERED, SILENT}}, "Removed": SETTLED,
         "SetAside": SETTLED, "retry": {SILENT: {DUE}}, "heal": {BLOCKED: {DUE}}, "Admitted": {SURVIVES: {APPROVED}},
         "merge": {SURVIVES: {APPROVED_YES}, FAILS: {APPROVED_YES}}, "FailedReview": {FAILS: {BUILDING}},
         "Couple": {APPROVED: {CHECKING}, APPROVED_YES: {CHECKING_YES}},
         "RedAlone": {CHECKING: {BUILDING}, CHECKING_YES: {BUILDING}},
         "merged": {CHECKING: {MERGED}, CHECKING_YES: {MERGED}},
         "CutAboard": {CHECKING: {APPROVED}, CHECKING_YES: {APPROVED_YES}},  # a cut in its check: it lands nothing
         "cut": dict.fromkeys((FILED, BUILDING, DUE, SURVIVES, FAILS, APPROVED, APPROVED_YES, CHECKING, CHECKING_YES), {CUT})}
def move(standing, name):
    """The standings, each where()'s three keys, that the move name may leave a piece in from standing, where()'s
    answer; Refused for a name, or a standing, MOVES does not hold."""
    before = standing["stage"], standing["review"], standing["yes"]
    if before not in MOVES.get(name, {}):
        raise Refused(f"{name} is no move of the blueprint from {before[0]}/{before[1]}" + ("/yes" if before[2] else ""))
    return [dict(zip(("stage", "review", "yes"), after)) for after in sorted(MOVES[name][before])]
