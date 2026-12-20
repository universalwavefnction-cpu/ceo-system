"""Work the tick cannot start keeps a clock: each start refusal book.cannot_start() names (a round past round_cap, a
refused plan's line, an invalid order, one after a cut) arms its order's readiness, so the stall watch wakes the decider."""
from pathlib import Path

from ceo_base import slugify
from ceo_orders import order_families


def held(snapshot, open_unstarted):
    """{slug: why} of each family's latest order, open and unstarted, that book.cannot_start(snapshot) names."""
    import book  # at call time: the book reads the plans as the tick does, through modules that import this one
    why, number = book.cannot_start(snapshot), lambda path: Path(path).name.split("-")[0]
    return {slugify(Path(path).stem): why[number(path)] for path, family in order_families(snapshot["orders"]).items()
            if not family["finished"] and path == family["latest"] and number(path) in why and open_unstarted(path)}
