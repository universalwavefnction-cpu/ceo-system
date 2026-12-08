from ceo_run import *  # The merge door: the joined work tested, main pushed, the PR merged, each try recorded.
import ceo_stage  # where a piece stands and the blueprint's moves, kept out of the chain of import *
RECORDS = ("orders/", "plans/", "bugs/", "results/", "intents/", "decisions.md", "IDEAS.md", "LESSONS.md", "STATUS.md",
           "HANDOFF.md", re.compile(r"routines/night-\d{4}-\d{2}-\d{2}\.md"))  # paths nothing under check reads
READ = ("orders/README.md", "bugs/2/repro.sh")  # under a record folder, yet a kernel test reads them
REPUSHES = 3  # tries after a refused merge push, only while main moved by records
CHECK_CLOCK = 1800  # seconds each of the door's checks may run, unless ceo.toml's door_timeout names another
RED = 3  # a red check of several pieces, answered with those it held: nothing recorded, checked again in halves (ceo_train.couple)
FIX_SINCE = datetime(2026, 10, 25, tzinfo=timezone.utc)  # older failed reviews keep the CEO's path: no first-pass burst
# Check unconditional exact pins without requiring pip or a dependency resolver in the fallback.
PYTHON_PINS = r"""import importlib.metadata as metadata, pathlib, re, sys
bad = False
for path in pathlib.Path(".").glob("requirements*.txt"):
    for name, pin in re.findall(r"(?m)^\s*([\w.-]+)(?:\[[^\]\n]+\])?==([^\s;#*]+)[ \t]*(?:#.*)?$", path.read_text()):
        try:
            got = metadata.version(name)
        except metadata.PackageNotFoundError:
            got = "not installed"
        if got != pin:
            print(f"door: fallback python3 ({sys.executable}): {name} {got}; {path} pins {pin}", flush=True)
            bad = True
sys.exit(1 if bad else 0)
"""
def door_runs(repo, busy=()):
    """Runs with a surviving review or a CEO merge, including unfinished cleanup, oldest first."""
    working = any(kind in RECORD for kind, _ in busy) or any(at_work(repo))
    runs = sorted((path.stat().st_mtime, path.parent.name, read_json(path), read_json(path.with_name("result.json"))) for path in (repo / ".ceo" / "runs").glob("*/review.json"))
    return [(slug, result) for _, slug, verdict, result in runs if verdict.get("commit") == result.get("head") and (ceo_merge_pending(result)
                or verdict.get("verdict") == "survives" and not result.get("attention") or result.get("merged") and result.get("ceo_merge"))
            and result.get("pr") and not result.get("cleared") and (result.get("merged") or not result.get("door_failures") or not working)
            and (result.get("merged") or order_active(repo, slug, for_merge=True))]
def landed(repo, result, lock):
    commit = result.get("merge_commit")
    reached = commit and main_fetched(repo, lock) and git("merge-base", "--is-ancestor", commit, "refs/remotes/origin/main", cwd=repo, pass_fds=(lock,)).returncode == 0
    return {"state": "MERGED", "mergeCommit": {"oid": commit}} if reached else {}
def server(repo, number, lock):
    """The pull request's state and merge commit as the server has them now, or {}."""
    view = gh(origin(repo)[1], "pr", "view", str(number), "--json", "state,mergeCommit", pass_fds=(lock,))
    with contextlib.suppress(ValueError): return json.loads(view.stdout) if view.returncode == 0 else {}
    return {}
def check_clock(repo, phase):
    """A check's own limit, never above the caller's --timeout: the tick's is a builder's hours, and a check that
    never exits would hold the merge lane for all of them."""
    own = settings(repo).get("door_timeout", CHECK_CLOCK)
    if isinstance(own, bool) or not isinstance(own, (int, float)) or not 0 < own < float("inf"):
        raise Refused("door_timeout in ceo.toml must be a positive number of seconds")
    return min(phase, own)
def door_failure(failure):
    clock = f"{failure['limit_seconds']}s " if "limit_seconds" in failure else ""  # an older door's record names none
    ran = f"ran past the {clock}wall clock" if failure["exit"] is None else f"exited {failure['exit']}"
    return f"{failure['what']} {ran} on the joined commit {failure['joined']}"
def main_failure(copy, base, joined, log, start, timeout, lock):
    """Confirm every gate failure in unchanged test files on a fresh copy of the pinned main: {file: its failing
    tests} when each fails the very same tests there, else {}."""
    output = Path(log.name).read_bytes()[start:].decode("utf-8", "replace")
    summary = re.search(r"gate: \d+ test files ran, at most \d+ at once; these failed:((?: test_\w+)+)\s*\Z", output)
    headers = r"(?m)^(FAIL|ERROR): (\w+) \((test_\w+)\.([\w.]+)\)(.*)$"
    failed = re.findall(headers, output)
    if not summary or not failed or "UNEXPECTED SUCCESS:" in output: return {}
    modules = sorted(set(summary[1].split()))
    if set(modules) != {one[2] for one in failed}: return {}
    same = git("diff", "--quiet", base, joined, "--", "gate.sh", *(f"{name}.py" for name in modules), cwd=copy)
    if same.returncode: return {}
    evidence = Path(log.name).with_name("door-main.log")
    mark(log, f"door: check unchanged failing tests on main {base} (see {evidence.name})")
    with tempfile.TemporaryDirectory(prefix="ceo-door-main-") as folder, open(evidence, "ab", buffering=0) as proof:
        baseline = Path(folder).resolve() / "main"
        if trouble := clone(copy, base, baseline, lock):
            mark(proof, f"door: cannot check main {base}: {trouble}")
            return {}
        env = {key: value for key, value in os.environ.items() if key != "CEO_GATE_RECORD"}
        for name in modules:  # gate.sh runs each file in its own process too; an empty list never runs discovery
            mark(proof, f"door: python3 -B -m unittest {name} on main {base}")
            offset = proof.tell()
            code = run_bounded(["python3", "-B", "-m", "unittest", name], baseline, proof, timeout, [], env=env)
            text = evidence.read_bytes()[offset:].decode("utf-8", "replace")
            if code != 1 or "UNEXPECTED SUCCESS:" in text or not re.search(r"(?m)^FAILED \(.+\)$", text): return {}
            if sorted(re.findall(headers, text)) != sorted(one for one in failed if one[2] == name):
                return {}
    mark(log, f"door: main {base} already fails the same unchanged tests; no fix round against this order")
    return {name: sorted(f"{one[2]}.{one[3]}.{one[1]}" for one in failed if one[2] == name) for name in modules}
def merge(repo, slug, result, lock, timeout, riders=()):
    """Test the reviewed commit joined with main, and with each rider's (slug, result) that joins on, then publish
    their merge only while every remote tip still matches. GitHub recognizes a pull request's head reaching main as a merge."""
    if not order_active(repo, slug, for_merge=True): return
    (url, _), reviewed, branch = origin(repo), result["head"], f"order/{slug}"
    copy, in_copy = repo / ".ceo" / "door", {"cwd": repo / ".ceo" / "door", "pass_fds": (lock,)}
    done_when, checks = read_json(repo / ".ceo" / "locks" / f"{slug}.json").get("done_when"), copy.with_name("door-check")
    if not done_when: return attention(repo, slug, result, "its run kept no done-when block to test it with")
    for one, found in [*riders, (slug, result)]:  # the first piece's last: its path is read below
        path = repo / ".ceo" / "runs" / one / "review.json"
        review, age = read_json(path), path.stat()
        if review.get("posted") is None:  # Nothing merges without the review on its pull request.
            before = review.copy()
            refused = post(repo, found, review, override=ceo_merge_pending(found), pass_fds=(lock,))
            if review["posted"] is None: return later(found, f"its review is not on pull request #{found['pr']} yet: {refused}")
            with open(repo / ".ceo" / "shared.lock", "a") as shared:
                fcntl.flock(shared, fcntl.LOCK_EX)
                if read_json(path) != before: return later(found, "its review changed while posting")
                write_json(path, review)
                os.utime(path, ns=(age.st_atime_ns, age.st_mtime_ns))  # its age: the oldest review goes first
    try:
        with open(repo / ".ceo" / "runs" / slug / "door.log", "ab", buffering=0) as log:
            # Written first: the door's newest log names the order it works on, for `agents`.
            mark(log, f"door: a clean clone of origin, to join main into {reviewed}")
            trouble = clone(repo, reviewed, copy, lock, url, door=True)
            if trouble: return later(result, f"no clone of origin could be made: {trouble}")
            base = rev(copy, "origin/main")
            if result.get("merge_commit") and git("merge-base", "--is-ancestor", result["merge_commit"], base, **in_copy).returncode == 0:
                return clear(repo, slug, result, {"mergeCommit": {"oid": result["merge_commit"]}}, lock)
            head = rev(copy, f"refs/remotes/origin/{branch}")
            # It replaces only the reviewed commit or a join of it a door before this one recorded.
            if head not in (reviewed, *result.get("joins", ())): return attention(repo, slug, result, "its branch on origin moved after its review")
            joined = git("merge", "-q", "--no-edit", "-m", f"Join main into {branch}", "origin/main", **in_copy)
            if joined.returncode:
                conflicts = git("diff", "--name-only", "--diff-filter=U", **in_copy).stdout.split()
                return attention(repo, slug, result, f"it conflicts with main in {', '.join(conflicts)}" if conflicts else f"git cannot join it with main: {joined.stderr}", conflicts)
            aboard, left = [], []  # (slug, result, its tip on origin, its done-when) of each rider joined on, in order; those not
            for one, found in riders:  # one whose tip moved, kept no done-when, cannot join or rides on one left waits
                tip, block = rev(copy, f"refs/remotes/origin/order/{one}"), read_json(repo / ".ceo" / "locks" / f"{one}.json").get("done_when")
                if tip in (found["head"], *found.get("joins", ())) and block and (found.get("carries") or {}).get("slug") not in left and git("merge", "-q", "--no-edit", "-m", f"Join order/{one} into {branch}", tip, **in_copy).returncode == 0:
                    aboard.append((one, found, tip, block))
                else: left.append(one); git("merge", "--abort", **in_copy)  # none begun if stopped before it: git refuses, changing nothing
            joined, pieces = rev(copy, "HEAD"), [(slug, result), *((one, found) for one, found, _, _ in aboard)]
            fresh = lambda: aboard and (unlock(checks) or clone(copy, joined, checks, lock))  # each check in a clone of its own: nothing one leaves, read-only or git's, reaches the next
            if any(copy.glob("requirements*.txt")) and not os.access(copy / ".venv/bin/python3", os.X_OK):
                if trouble := fresh(): return later(result, f"no checkout of the joined commit could be made: {trouble}")
                mark(log, "door: check fallback python3 against pinned requirements")
                code = run_bounded(["bash", "-c", "python3 -c " + shlex.quote(PYTHON_PINS)], checks if aboard else copy, log, timeout, [])
                if code != 0: return later(result, "its fallback Python dependencies could not be verified against " "the pinned requirements (see door.log)")
            gate = [("./gate.sh", "./gate.sh")] if (copy / "gate.sh").is_file() else []
            seen = {**os.environ, "CEO_GATE_RECORD": str(repo / ".ceo" / "gate-green")}  # trees gate.sh saw pass
            failures = result.get("door_failures", [])
            retry = f", a retry after {door_failure(failures[0])}" if failures else ""
            for what, script in [("its done-when block", done_when), *((f"its done-when block (orders/{one}.md)", block) for one, _, _, block in aboard), *gate]:
                if trouble := fresh(): return later(result, f"no checkout of the joined commit could be made: {trouble}")
                mark(log, f"door: {what} on the joined commit {joined}{retry}")
                start = log.tell()
                code = run_bounded(["bash", "-c", script], checks if aboard else copy, log, timeout, [],
                                   env=seen if what == "./gate.sh" else check_environment(seen))
                if code != 0:
                    limit = {"limit_seconds": timeout} if code is None else {}  # named only by a check the clock ended
                    why = door_failure(failure := {"what": what, "exit": code, "joined": joined, "time": now(), **limit})
                    if what == "./gate.sh" and code == 1 and not any(ceo_merge_pending(found) for _, found in pieces) and (red := main_failure(copy, base, joined, log, start, timeout, lock)):
                        for one, _ in pieces: moving(repo, one)  # a piece cut or landed by hand meanwhile files no bug
                        try:  # set aside: each file's bug, one per file by its exact name (fingerprint() would fold
                            for name, tests in red.items():  # test_clock1 and test_clock2 into one), and the piece merges
                                stamp = hashlib.sha256(f"merge check: {name} fails on main".encode()).hexdigest()[:16]
                                bug(repo, f"{name} fails on main {base} as on the joined commit {joined} of {result['order']}, "
                                    f"the file unchanged by it: {', '.join(tests)}. Its proof: .ceo/runs/{slug}/door-main.log.",
                                    "merge check", (), stamp, check=lambda main: [moving(repo, one, source=main) for one, _ in pieces])
                        except Refused as err:  # a cut on origin's main, which the bug is built on, refuses the move
                            for one, _ in pieces: moving(repo, one, source="refs/remotes/origin/main")
                            return later(result, f"main {base} already fails the same unchanged tests, and its bug is not saved: {err}")
                        mark(log, f"door: {' '.join(red)} set aside with a bug each; the joined commit merges")
                        continue
                    if aboard: return RED, pieces  # nothing recorded, moved or pushed: the pieces it held, in halves
                    moving(repo, slug, "RedAlone")  # one cut or landed by hand while its gate ran: its red is recorded nowhere
                    if ceo_merge_pending(result):  # an explicit CEO merge returns its failure to the CEO
                        return attention(repo, slug, result, why)
                    note(repo, slug, door_failures=[*failures, failure])
                    if failures:  # the door's own failed review: its fix round below round_cap, else the CEO's path
                        why = f"{door_failure(failures[0])}; on its retry, {why}"
                        end = path.with_name("door.log").read_text("utf-8", "replace").splitlines()[-40:]
                        edit_record(path, lambda record: {**record, "verdict": "fails", "ended": now(), "door": f"{why}.\n\n" + "".join(f"    {line}\n" for line in end)})
                        event(repo, "failed", slug, f"{result.get('title') or result['order']}: at the merge, {why}.")
                        return 1
                    event(repo, "retry", slug, f"{result.get('title') or result['order']}: a retry of a failed merge: {why}.")
                    return later(result, why)
            for one, found in pieces:
                verdict = read_json(repo / ".ceo" / "runs" / one / "review.json")
                if verdict.get("commit") != found["head"] or (verdict.get("verdict") != "survives" and not ceo_merge_pending(found)): return later(found, "its review changed while the door worked")
            if not main_fetched(repo, lock): return later(result, "origin's main, where a cut may stand, could not be fetched")
            for one, _ in pieces: moving(repo, one)  # one cut or landed by hand while its gate ran: nothing pushed, not even the join
            mark(log, f"door: push and merge the joined commit {joined}")
            if joined != head and not aboard:  # a train's join moves no branch before the atomic push: none carries another's work
                note(repo, slug, joins=[*result.get("joins", ()), joined])  # before it can land
                pushed = git("push", "-q", f"--force-with-lease=refs/heads/{branch}:{head}", "origin", f"HEAD:refs/heads/{branch}", timeout=NET, **in_copy)
                if pushed.returncode: return later(result, f"the joined commit was not pushed: {pushed.stderr.strip()}")
            # The atomic push pins every tip, preserving the tested tree and PR ancestry.
            tips = [(slug, result, head if aboard else joined), *((one, found, tip) for one, found, tip, _ in aboard)]
            if trouble := push_merge(repo, base, joined, log, tips, **in_copy): return later(result, trouble)
            for _, found in pieces:
                for _ in range(10):  # Let GitHub recognize the merge before deleting the PR branch.
                    if server(repo, found["pr"], lock).get("state") == "MERGED": break
                    time.sleep(2)
            return max(clear(repo, one, found, {"mergeCommit": {"oid": found["merge_commit"]}}, lock) for one, found in pieces)
    finally:
        for folder in (copy, checks): unlock(folder)  # what a check left read-only too
def moving(repo, slug, name="merged", source=None):
    """Refused unless the piece still stands where the blueprint's move name starts; read before each push, a set-aside bug's to main too, and
    before its red is recorded, as it may be cut or landed by hand meanwhile. Its cut, so no later door takes it: as order_active reads it in
    the folder, or source's tree (origin's main a bug is built on), or its cut file there, else on origin's main as fetched last, or in the folder, its order filed there or not."""
    ceo = repo / ".ceo"
    result, swept = read_json(ceo / "runs" / slug / "result.json"), read_json(ceo / "swept" / slug)
    order = (result or swept).get("order") or f"orders/{slug}.md"  # a slug may not spell its file
    cut = f"{order[:-3]}.cut"
    records = {"result": result, "review": read_json(ceo / "runs" / slug / "review.json"), "swept": swept,
               "cut": order_snapshot(repo, source).get(order, {}).get("cut") or cut in source_orders(repo, source or "refs/remotes/origin/main") or (repo / cut).exists(),
               "by_hand": (ceo / "landed-by-hand" / slug).exists(), "on_main": False, "begun": True, "at_work": "door"}
    try: ceo_stage.move(ceo_stage.where(records), name)
    except Refused as why: raise Refused(f"{order}: {why}") from None
def later(result, why):
    print(f"ceo: the door takes {result['order']} again later: {why}", flush=True)
    return 2
def is_record(path):
    return path not in READ and any(record.fullmatch(path) if isinstance(record, re.Pattern) else path.startswith(record)
                                    if record.endswith("/") else path == record for record in RECORDS)
def push_merge(repo, base, joined, log, tips, **in_copy):
    """Publish the tested tree, or merge records that arrived on main without changing tested code; tips holds each piece of the check, the first
    first: (slug, result, the tip its branch moves from to the merge, in the same atomic push). Return why the door waits, or "" once it lands."""
    onto, tree, branches = base, f"{joined}^{{tree}}", [f"refs/heads/order/{slug}" for slug, _, _ in tips]
    families = tuple(f"orders/{slug.split('-', 1)[0]}-" for slug, _, _ in tips)
    refused, message = "", "\n\n".join(f"{result['title']} (#{result['pr']})" for _, result, _ in tips)
    for attempt in range(REPUSHES + 1):
        commit = git("commit-tree", tree, "-p", onto, "-p", joined, "-m", message, **in_copy)
        if commit.returncode: return refused + f"the merge commit could not be made: {commit.stderr.strip()}"
        commit = commit.stdout.strip()
        for slug, result, _ in tips:  # recover a push whose caller dies before recording it
            result["merge_commit"] = commit
            note(repo, slug, merge_commit=commit)
        if attempt: mark(log, f"door: push again onto main {onto}: {', '.join(map(ascii, paths)) or '(no changed paths)'}")
        if not main_fetched(repo, *in_copy["pass_fds"]): return refused + "origin's main, where a cut may stand, could not be fetched"
        for slug, _, _ in tips: moving(repo, slug)  # read last: the push, a fetch or commit-tree gave time to cut it
        pushed = git("push", "-q", "--atomic", f"--force-with-lease=refs/heads/main:{onto}", *(f"--force-with-lease={ref}:{tip}" for ref, (_, _, tip) in zip(branches, tips)),
                     "origin", f"{commit}:refs/heads/main", *(f"{commit}:{ref}" for ref in branches), timeout=NET, **in_copy)
        if pushed.returncode == 0: return ""
        refused = f"the tested merge was not pushed: {pushed.stderr.strip()}; "
        if attempt == REPUSHES: return refused + f"{REPUSHES} pushes again were refused"
        fetched = git("fetch", "-q", "origin", "main", *branches, timeout=NET, **in_copy)
        if fetched.returncode: return refused + f"could not fetch both tips: {fetched.stderr.strip()}"
        main = git("rev-parse", "--verify", "refs/remotes/origin/main", **in_copy)
        heads = [git("rev-parse", "--verify", ref.replace("refs/heads/", "refs/remotes/origin/", 1), **in_copy) for ref in branches]
        if main.returncode or any(head.returncode for head in heads): return refused + "could not read both fetched tips"
        main = main.stdout.strip()
        if main == onto: return refused + "main did not move"
        if [head.stdout.strip() for head in heads] != [tip for _, _, tip in tips]: return refused + "the branch on origin moved from the tested join"
        if git("merge-base", "--is-ancestor", base, main, **in_copy).returncode: return refused + "main no longer holds the tested base"
        # Read path bytes: text mode aliases CR and LF, and not every Git path is UTF-8.
        changed = subprocess.run(["git", "diff", "--raw", "--no-renames", "-z", base, main], capture_output=True, **in_copy)
        if changed.returncode: return refused + "could not compare main to the tested base"
        raw = changed.stdout.split(b"\0")[:-1]  # ":old new sha sha status", then its path
        modes, paths = [entry.split()[1] for entry in raw[::2]], [os.fsdecode(path) for path in raw[1::2]]
        if any(not is_record(path) for path in paths): return refused + "main moved outside the record paths"
        # A record is a note: a link or submodule there points a test's read elsewhere, so it is checked again.
        if any(mode not in (b"100644", b"100755", b"000000") for mode in modes): return refused + "main moved a record that is no file"
        if any(path.startswith(families) for path in paths): return refused + "main changed a record of this order's number"
        merged = git("merge-tree", "--write-tree", main, joined, errors="surrogateescape", **in_copy)
        if merged.returncode: return refused + "the records conflict with the tested join or could not be merged"
        tree = merged.stdout.splitlines()[0]
        changed = subprocess.run(["git", "diff-tree", "-r", "--name-only", "--no-renames", "-z", joined, tree], capture_output=True, **in_copy)
        if changed.returncode or not set(map(os.fsdecode, changed.stdout.split(b"\0")[:-1])).issubset(paths):
            return refused + "the merged tree is not the tested tree outside main's moved records"
        onto = main
def attention(repo, slug, result, why, conflicts=()):
    """Record the failure, consuming only the merge decision this attempt used."""
    def mark(current):
        same = (current.get("ceo_merge") or {}).get("decision") == (result.get("ceo_merge") or {}).get("decision")
        tried = {"ceo_merge": {**current["ceo_merge"], "tried": now(), "outcome": why}} if same and ceo_merge_pending(current) else {}
        return {**current, "attention": why, **tried, **({"conflicts": conflicts} if conflicts else {})}
    edit_record(repo / ".ceo" / "runs" / slug / "result.json", mark)
    print(f"ceo: needs attention: {result['order']}: {why}", flush=True)
    event(repo, "blocked", slug, f"{result.get('title') or result['order']}: it cannot be merged: {why}.")
    return 1
def clear(repo, slug, result, pr, lock):
    """Record the merge commit, delete the branch on origin while it still names a commit of this merge,
    then the worktree and the branch here; a door cut off here is finished by the next, for each step can run again."""
    merged = (pr.get("mergeCommit") or {}).get("oid")
    if not merged: return later(result, "the server names no merge commit yet")
    note(repo, slug, merged=merged)
    if not result.get("merged"):  # told once, though a door cut off below clears it again
        event(repo, "merged", slug, f"{result.get('title') or result['order']}: merged into main.")
    ref, wt, here = f"refs/heads/order/{slug}", repo / ".ceo" / "wt" / slug, {"cwd": repo, "pass_fds": (lock,)}
    live = git("ls-remote", "--heads", "origin", ref, timeout=NET, **here)
    if live.returncode: return later(result, f"its branch on origin cannot be read yet: {live.stderr.strip()}")
    tip = dict(line.split("\t")[::-1] for line in live.stdout.splitlines()).get(ref)  # None: already deleted
    if tip and tip in {merged, result.get("merge_commit"), result["head"], *result.get("joins", ())}:
        # Pinned to the tip just read: work pushed after that moves the branch, and the server refuses the delete.
        gone = git("push", "-q", f"--force-with-lease={ref}:{tip}", "origin", "--delete", ref, timeout=NET, **here)
        if gone.returncode: return later(result, f"its branch on origin is not deleted yet: {gone.stderr.strip()}")
    elif tip: print(f"ceo: {result['order']}: {ref} stays on origin at {tip}, work pushed after the merge", flush=True)
    left = git(*CHANGES, cwd=wt, pass_fds=(lock,)) if wt.exists() else None  # work saved there since the review stays, for the owner
    head = rev(wt, "HEAD") if left else ""
    if left and (not head or not on(repo, head, result["head"], "--branches", "--remotes", "--tags")):
        return later(result, "its worktree HEAD is not retained by the reviewed commit, a branch or a tag")
    if left and (left.returncode or left.stdout.strip() or git("worktree", "remove", str(wt), **here).returncode): return later(result, "its worktree holds later work, or git will not remove it")
    git("worktree", "prune", **here)
    git("update-ref", "-d", ref, result["head"], **here)  # only while it names the reviewed commit
    note(repo, slug, cleared=now())
    print(f"ceo: merged {result['order']} as {merged}", flush=True)
    return 0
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
    """A change for record_on_main(): the join at the next explicit ROUND, or ROUND 1 for an unnumbered order."""
    def change(base):
        order, number = found["order"], Path(found["order"]).name.split("-", 1)[0]
        new = f"orders/{number}-join-{found['head'][:7]}.md"  # one join of each head that met a conflict
        if blob(repo, base, new): return None  # filed before
        title, block, worker = parse_order(row["text"])
        round_ = re.search(r"^ROUND:[ \t]*(\d+)[ \t]*\r?$", row["text"].split("\n## ", 1)[0], re.M)
        fills = {"title": title, "number": number, "round": str(int(round_[1]) + 1 if round_ else 1), "order": order, "head": found["head"],
                 "files": ", ".join(found["conflicts"]), "worker": f"\n## Worker\n{worker}\n" if worker else "", "block": block.rstrip("\n")}
        made = re.sub(r"<([a-z]+)>", lambda m: fills.get(m[1], m[0]), blob(repo, base, "routines/join.md") or (KERNEL.parent / "routines" / "join.md").read_text(encoding="utf-8"))
        return {new: made}, f"{order}: its join round {new}", parse_order(made) and new
    return change
def fix_moves(repo, cache=None):
    """Each fresh failed review of a done run of an active filed family, below round_cap: its fix round filed
    once on main. At the cap, with the owner's word waiting, after a stall or for an older review, the CEO's path."""
    source, ceo = rev(repo, "refs/remotes/origin/main") or rev(repo, "refs/heads/main"), repo / ".ceo"
    for path in sorted((ceo / "runs").glob("*/review.json")):
        slug, review, found, fresh = path.parent.name, read_json(path), read_json(path.with_name("result.json")), False
        with contextlib.suppress(TypeError, ValueError):  # no time, or none with its zone, is older
            fresh = datetime.fromisoformat(review.get("ended")) >= FIX_SINCE
        if not (fresh and review.get("verdict") == "fails" and review.get("commit") == found.get("head")
                and found.get("state") == "done" and not any(found.get(key) for key in ("merged", "ceo_merge"))
                and not (ceo / "waiting" / f"{slug}.json").exists() and not (ceo / "stalls" / f"{slug}.json").exists()): continue
        orders = order_snapshot(repo, source, cache)
        family, cap = order_families(orders).get(found["order"]), settings(repo).get("round_cap", 3)
        if family and type(cap) is int and orders[found["order"]]["round"] < cap and order_active(repo, slug, source, cache=cache):
            with contextlib.suppress(Refused):  # the next pass tries again
                record_on_main(repo, f"the fix round of {slug}", fixing(repo, found, review, orders[found["order"]]))
def fixing(repo, found, review, row):
    """A change for record_on_main(): the next round of found's run, its done-when each counting finding of its review
    (routines/fix.md) or none for the door's own failure (routines/door-fix.md), then the order's own block, filed."""
    def change(base):
        order, number, next_ = found["order"], Path(found["order"]).name.split("-", 1)[0], row["round"] + 1
        new = f"orders/{number}-round-{next_}.md"
        if blob(repo, base, new): return None  # filed before, by this or by the CEO
        title, block, worker = parse_order(row["text"])
        counting = [one for one in review.get("findings", ()) if one.get("counts")]
        fills = {"title": re.sub(r": round [0-9]+, its review's findings fixed$", "", title), "number": number,
                 "round": str(next_), "order": order, "head": found["head"], "door": review.get("door", ""),
                 "findings": "\n".join(f"- {' '.join(one['claim'].split())}: `{one['command']}`" for one in counting),
                 "worker": f"\n## Worker\n{worker}\n" if worker else "", "block": block.rstrip("\n"),
                 "checks": "\n".join(f"bash -c {shlex.quote(one['command'])} || {{ echo \"finding {i} of the review still "
                                     "holds\"; exit 1; }" for i, one in enumerate(counting, 1))}  # as replayed: set -e keeps its force
        routine = "routines/door-fix.md" if review.get("door") else "routines/fix.md"
        made = re.sub(r"<([a-z]+)>", lambda m: fills.get(m[1], m[0]), blob(repo, base, routine)
                      or (KERNEL.parent / routine).read_text(encoding="utf-8"))
        return {new: made}, f"{order}: its fix round {new}", parse_order(made) and new
    return change
