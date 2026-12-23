"""An agent let go, and brought back. `ceo.py staff dismiss <name>` keeps its record beside, as `.ceo/assigned/<name>.<time>.gone`;
alone it lists those let go. `staff assign <name>` alone brings one back; with `--trade` it adds a new one (ceo_staff.assign)."""
import time
import ceo_press, ceo_staff
from ceo_base import Refused, now, read_answer

def aside(repo):
    """{name: its record, as it was the last time} of each agent ever let go that can be brought back."""
    folder = ceo_staff.assigned_folder(repo)
    kept = {path.name.partition(".")[0]: read_answer(path) for path in sorted(folder.glob("*.gone"))} if folder else {}
    return {name: one for name, one in kept.items() if all(isinstance(one.get(key), str) for key in ("trade", "brief", "model"))}

def dismiss(repo, name):
    """Let one go, unless something it prepared still takes an answer. A run of its at work ends by itself and is recorded."""
    with ceo_staff.assignment(repo, name, there=True) as target:
        if any(one["staff"] == name and one["state"] not in ceo_press.ENDED for one in ceo_press.pieces(repo, ceo_staff.main_ref(repo))):
            raise Refused(f"what {name} prepared still waits for a press: answer that first")
        target.rename(target.with_name(f"{name}.{time.time_ns()}.gone"))
    return {"name": name, "at": now()}, f"ceo: let {name} go; `ceo.py staff assign {name}` brings it back, and all it made stays."

def main(repo, command, args):
    """`ceo.py staff assign` and `ceo.py staff dismiss`; the exit."""
    if command == "assign":
        given = {key: getattr(args, key) for key in ("trade", "every", "brief", "model", "act")}
        if args.name is None:
            raise Refused("assign needs a member name")
        if not any(value is not None for value in given.values()) and not (given := aside(repo).get(args.name)):
            raise Refused(f"no agent named {args.name!r} was let go here: to add one, say what it is for with --trade")
        if args.brief == "routines/agent.md" and (own := f"routines/{args.name}.md") in ceo_press.TRADES:
            given["brief"] = own  # added in the app under the name of a trade of the kernel's own
        return ceo_staff.assign(repo, args.name, *map(given.get, ("trade", "every", "brief", "model")), args.json, given.get("act"))
    if args.name is None:
        here = ceo_staff.project_members(repo)
        made = [{"name": name, "trade": one["trade"], "every": one.get("every")} for name, one in aside(repo).items() if name not in here]
        plain = "\n".join(f"{one['name']}: {one['trade']}" for one in made) or "ceo: no agent was let go here."
    else:
        made, plain = dismiss(repo, args.name)
    print(ceo_staff.dumps(made) if args.json else ceo_staff.said_safe(plain))
    return 0
