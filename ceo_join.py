"""The join round of a conflict the door met: filed once on main, keeping its family's round. ceo_door.py keeps it
by name; the tick runs join_moves() on each pass."""
from ceo_run import *
import ceo_scope  # the done-when block a join keeps
def join_moves(repo, cache=None):
    """Each conflict the door met in a run of an active filed family, filed once on main as its join round."""
    source = rev(repo, "refs/remotes/origin/main") or rev(repo, "refs/heads/main")
    for path in sorted((repo / ".ceo" / "runs").glob("*/result.json")):
        slug, found = path.parent.name, read_json(path)
        orders = found.get("conflicts") and order_snapshot(repo, source, cache)
        family = orders and order_families(orders).get(found["order"])
        if family and order_active(repo, slug, source, cache=cache):
            with contextlib.suppress(Refused):  # the next pass tries again; a stall, after stall_minutes
                record_on_main(repo, f"the join of {slug}", joining(repo, found, orders[found["order"]]))
def joining(repo, found, row):
    """A change for record_on_main(): the join keeping its explicit ROUND, or ROUND 1 for an unnumbered order."""
    def change(base):
        order, number = found["order"], Path(found["order"]).name.split("-", 1)[0]
        new = f"orders/{number}-join-{found['head'][:7]}.md"  # one join of each head that met a conflict
        if blob(repo, base, new): return None  # filed before
        title, block, worker = parse_order(row["text"])
        fills = {"title": title, "number": number, "round": str(row.get("round", 1)), "order": order, "head": found["head"],
                 "files": ", ".join(found["conflicts"]), "worker": f"\n## Worker\n{worker}\n" if worker else "", "block": ceo_scope.scope_block(block).rstrip("\n")}
        made = routine_text(repo, base, "routines/join.md", fills)
        return {new: made}, f"{order}: its join round {new}", parse_order(made) and new
    return change
