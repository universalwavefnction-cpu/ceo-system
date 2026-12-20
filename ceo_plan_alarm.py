"""Bug 236: the commit that made a plan refused, which `ceo_movers.broken` names in the one event that opens each
episode of its refusal (bug 235)."""
import io
import re

from ceo_base import Refused, git, read_json, write_json
from ceo_orders import parse_plan, plan_afters, source_orders

CYCLE = "the plan's after lines make a cycle"  # parse_plan's words
WALK = 200  # commits of the plans read back at most to find the one that broke it


def plan_texts(repo, sha, cache):
    """Every plan as it stood at sha, read and decoded as plan_snapshot reads origin's main."""
    files = source_orders(repo, sha, cache, "plans")
    return {path: io.StringIO((blob or b"").decode("utf-8", errors="surrogateescape"), newline=None).read()
            for path, blob in sorted(files.items()) if re.fullmatch(r"plans/[^/]+\.md", path)}


def edges(texts):
    """Every after of every plan as (order, the order it waits on)."""
    return {(number, after) for number, afters in plan_afters(texts)[1].items() for after in afters}


def cyclic(links, own):
    """Whether an order of own waits on itself through links, as parse_plan judges a cycle, though another of its
    checks refuses first (an after naming an order no plan lists yet, a line it cannot read)."""
    reach = {number: {a for n, a in links if n == number} for number in own}
    for _ in range(len(links)):
        reach = {number: after.union(*({a for n, a in links if n == m} for m in after))
                 for number, after in reach.items()}
    return any(number in after for number, after in reach.items())


def culprit(repo, ref, path, default=4, error=None):
    """The commit that made path refuse: from ref, step to a parent (as the history of plans/ rewrites it; one plan's
    afters can break another) whose plans also refuse it for the same reason, until none does; each judged with all plans as they stood
    then. A merge of independent work whose parent already refused is never blamed; a merge that first makes this
    refusal is, though a parent refused for another reason; a cycle is traced to the commit that closed it, though an
    order then missing kept parse_plan from naming it, and only while every after of the cycle refusing ref was there.
    None if ref's own does not refuse, or refuses for another reason than error (an edit not committed refused it)."""
    rows = git("rev-list", "--parents", f"-n{WALK}", ref, "--", "plans/", cwd=repo).stdout.split("\n")
    parents, cache, verdicts = {row.split()[0]: row.split()[1:] for row in rows if row.strip()}, {}, {}

    def refusal(sha):
        if sha not in verdicts:
            texts, verdicts[sha] = plan_texts(repo, sha, cache), None  # absent: whatever added it broke it
            try:
                if path in texts:
                    parse_plan(texts[path], plan_afters(texts)[1], default)
            except Refused as why:
                verdicts[sha] = str(why)
        return verdicts[sha]

    def same(sha, kept):  # the afters of the cycle refusing ref all still there, though a missing order refuses first
        if reason != CYCLE:
            return kept if refusal(sha) == reason else None
        texts = plan_texts(repo, sha, cache)
        both = kept & edges(texts) if path in texts else set()
        return both if cyclic(both, own & set(plan_afters({path: texts.get(path, "")})[1])) else None

    found = next(iter(parents), None)
    reason = found and refusal(found)
    if not reason or error is not None and reason != error:
        return None
    texts = plan_texts(repo, found, cache)
    kept, own = edges(texts), set(plan_afters({path: texts[path]})[1])
    for _ in range(WALK):
        step = next(((sha, links) for sha in parents.get(found, ()) if sha in parents
                     for links in [same(sha, kept)] if links is not None), None)
        if step is None:
            break
        found, kept = step
    return found



def upgrade(repo):
    """The folder of one record per refused plan, each with the main last read, after carrying into it bug 235's one
    record of every plan's main last read: an episode that ended and began again since then still ends (mended)."""
    folder, old = repo / ".ceo" / "plan-refusals", repo / ".ceo" / "plan-refusals.json"
    for slug, sha in read_json(old).items():
        if isinstance(sha, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug) and not (folder / f"{slug}.json").exists():
            folder.mkdir(parents=True, exist_ok=True)
            write_json(folder / f"{slug}.json", {"read": sha})
    old.unlink(missing_ok=True)
    return folder
