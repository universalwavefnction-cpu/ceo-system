"""The head a reviewer already read whole: of the order a round REPLACES or a revision Revises (bug 238)."""
from ceo_base import *


def reviewed_head(repo, raw, commit):
    """The commit the review of the order this one REPLACES or Revises read whole, when that review failed or survived
    and commit holds it; else None. A round's brief names it; a revision's size count also leaves out what it holds."""
    named = re.search(r"^(?:REPLACES|Revises):[ \t]*(\S+)", raw.decode("utf-8").split("\n## ", 1)[0], re.M)
    review = named and read_json(repo / ".ceo" / "runs" / slugify(Path(named[1]).stem) / "review.json")
    head = review and review.get("verdict") in ("fails", "survives") and review.get("commit")
    if isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", head) and not git(
            "merge-base", "--is-ancestor", head, commit, cwd=repo).returncode:  # never on(): it keeps a missing commit
        return head
