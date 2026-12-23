"""The kernel's code lines, held at the smallest count a merge left: the number in NUMBER on main, which the door alone writes."""
from ceo_orders import *
from ceo_serves import bug_of, lineage
NUMBER, ROOM = "code-lines.txt", 40  # ROOM: what all bug fixes together may stand over the number, so one lands at night
RAISES = re.compile(r"^Raises: ([1-9][0-9]{0,3}) lines?, \S", re.M)  # in the header of the filed order, or of one it continues
CODE = ("--", ":(top,glob)*.py", ":(top,exclude,glob)test_*.py", ":(top,exclude,glob)private_*.py")
def count(repo, at="--untracked", **kw):  # the code lines of the commit at, or those on disk
    done = git("grep", "--no-recurse-submodules", "-hac", "-e", "", at, *CODE, cwd=repo, **kw)
    if done.returncode not in (0, 1): raise Refused(f"the code lines could not be counted: {done.stderr.strip()}")
    return sum(map(int, done.stdout.split()))
def number(text, lines): return int(text) if re.fullmatch(r"[0-9]{1,9}\s*", text) else lines  # unreadable: held at what is there
def reading(repo):  # for the status and the board: None where no number is kept
    if not (path := Path(repo) / NUMBER).is_file(): return None
    return {"lines": (lines := count(repo)), "limit": number(path.read_text(errors="replace"), lines)}
def held(copy, base, **kw):
    """The number main holds at base, or None. The piece in copy takes main's file over its own, so the two never conflict."""
    if not listed(copy, base, NUMBER): return None
    git("checkout", base, "--", NUMBER, cwd=copy, check=True, **kw)
    git("commit", "-qm", "The number of code lines is main's", cwd=copy, **kw)  # none when it was
    return number(blob(copy, base, NUMBER), count(copy, base, **kw))
def weigh(copy, base, limit, paths, **kw):
    """Why the orders at paths, joined in copy, may not land on base, or "", the number set. Room and raise: for one alone."""
    main, now = count(copy, base, **kw), count(copy, "HEAD", **kw)
    orders = order_snapshot(copy, base, disk=False) if now > limit and len(paths) == 1 else {}
    headers = "\n".join(orders[one]["text"].split("\n## ", 1)[0] for one in lineage(orders, paths[0]) if one in orders)
    raised = int(said[1]) if (said := RAISES.search(headers)) else 0  # its own first, then that of the order it continues
    room = ROOM if orders and (bug := bug_of(orders, paths[0])) and bug[2] == "fix" else 0
    if (over := now - max(main, limit + room) - raised) > 0:
        return (f"gate: this merge would leave the kernel at {now:,} lines of code, and {NUMBER} holds it at {limit:,}: "
                f"take out at least {over:,} more; only the order as filed on main can raise the number")
    if (text := f"{min(now, limit + raised)}\n") != blob(copy, "HEAD", NUMBER):
        made = commit_files(copy, "HEAD", {NUMBER: text}, "The number of code lines follows this merge", NUMBER)
        git("reset", "-q", "--hard", made, cwd=copy, check=True, **kw)
    return ""
