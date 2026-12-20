from ceo_run import *  # The merge door: the joined work tested, main pushed, the PR merged, each try recorded.
import ceo_recheck, ceo_red, ceo_scope, ceo_stage  # a cut-off check taken again; a red main's parked pieces; where a piece stands and the blueprint's moves, kept out of the chain of import *
from ceo_refusal import door_failure, refusal, tracing  # why it refused: cause and evidence
from ceo_join import join_moves, joining  # the join round each conflict files, run by the tick
RECORDS = ("orders/", "plans/", "bugs/", "results/", "intents/", "drafts/", "decisions.md", "IDEAS.md", "LESSONS.md",
           "STATUS.md", "HANDOFF.md", "book.jsonl", re.compile(r"routines/night-\d{4}-\d{2}-\d{2}\.md"))  # paths nothing under check reads
READ = ("orders/README.md", *(f"bugs/{n}/repro.sh" for n in (2, 180, 217, 218, 219, 221, 223, 225, 227, 228, 229, 235, 236, 241, 243, 244, 252, 260)))  # test inputs under record folders
REPUSHES = 3  # tries after a refused merge push, only while main moved by records
CHECK_CLOCK = 1800  # seconds each of the door's checks may run, unless ceo.toml's door_timeout names another
RED = 3  # a red check of several pieces, answered with those it held: nothing recorded, checked again in halves (ceo_train.couple)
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
    return [(slug, result) for _, slug, verdict, result in runs if verdict.get("commit") == result.get("head") and (ceo_merge_pending(result) or again(repo, result)
                or verdict.get("verdict") == "survives" and not result.get("attention") or result.get("merged") and result.get("ceo_merge"))
            and result.get("pr") and not result.get("cleared") and (result.get("merged") or ceo_merge_pending(result) or again(repo, result) or not result.get("door_failures") or ceo_recheck.due(result) or not working)
            and (result.get("merged") or order_active(repo, slug, for_merge=True)) and not ceo_red.parked(repo, result)]  # parked: probed again once main moves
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
    """A check's limit, at most --timeout, so a hung check never holds the merge lane."""
    own = settings(repo).get("door_timeout", CHECK_CLOCK)
    if isinstance(own, bool) or not isinstance(own, (int, float)) or not 0 < own < float("inf"):
        raise Refused("door_timeout in ceo.toml must be a positive number of seconds")
    return min(phase, own)
def main_failure(repo, copy, base, joined, log, start, timeout, lock):
    """Confirm every gate failure in unchanged test files on a fresh copy of the pinned main."""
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
        try: env = node_env(repo, baseline, {k: v for k, v in os.environ.items() if k not in ("CEO_GATE_RECORD", "CEO_ORDER_BASE")})
        except Refused: return {}
        for name in modules:  # gate.sh runs each file alone; empty never runs discovery
            mark(proof, f"door: python3 -B -m unittest {name} on main {base}")
            offset = proof.tell()
            code = run_bounded(["python3", "-B", "-m", "unittest", name], baseline, proof, timeout, [], env=env)
            text = evidence.read_bytes()[offset:].decode("utf-8", "replace")
            if code != 1 or "UNEXPECTED SUCCESS:" in text or not re.search(r"(?m)^FAILED \(.+\)$", text): return {}
            if sorted(re.findall(headers, text)) != sorted(one for one in failed if one[2] == name): return {}
    mark(log, f"door: main {base} already fails the same unchanged tests; no fix round against this order")
    return {name: sorted(f"{one[2]}.{one[3]}.{one[1]}" for one in failed if one[2] == name) for name in modules}
def door_check(script, where, log, timeout, seen, prev, after, joined, lock, traced=None):
    """A stored done-when block run on the joined commit in where, CEO_ORDER_BASE the main it joined (bugs/229); with
    traced, an ERR trap on a line of its own before it appends a record of each failing command to that file."""
    trap = tracing(traced) if traced else ""
    return run_bounded(["bash", "-c", trap + ceo_scope.scope_block(script)], where, log, timeout, [],
                       env={**check_environment(seen), "CEO_ORDER_BASE": rider_base(where, prev, after, joined, lock)})
def merge(repo, slug, result, lock, timeout, riders=()):
    """Test the reviewed commit joined with main and riders, then publish while remote tips still match."""
    if not order_active(repo, slug, for_merge=True): return
    (url, _), reviewed, branch = origin(repo), result["head"], f"order/{slug}"
    copy, in_copy = repo / ".ceo" / "door", {"cwd": repo / ".ceo" / "door", "pass_fds": (lock,)}
    done_when, checks = read_json(repo / ".ceo" / "locks" / f"{slug}.json").get("done_when"), copy.with_name("door-check")
    if not done_when: return attention(repo, slug, result, "its run kept no done-when block to test it with")
    if why := ceo_red.recheck(repo, slug, result, lock, timeout): return later(result, why)  # its command alone on main, not a full run
    for one, found in [*riders, (slug, result)]:  # the first piece's last: its path is read below
        path = repo / ".ceo" / "runs" / one / "review.json"
        review, age = read_json(path), path.stat()
        if review.get("posted") is None:  # Nothing merges without the review on its pull request.
            before = review.copy()
            refused = post(repo, found, review, override=ceo_merge_pending(found), keep_mark=True, pass_fds=(lock,))
            if review["posted"] is None: return later(found, f"its review is not on pull request #{found['pr']} yet: {refused}")
            old_mask = signal.pthread_sigmask(signal.SIG_BLOCK, HELD)
            try:
                with open(repo / ".ceo" / "shared.lock", "a") as shared:
                    fcntl.flock(shared, fcntl.LOCK_EX)
                    if read_json(path) != before: return later(found, "its review changed while posting")
                    write_json(path, review)
                    os.utime(path, ns=(age.st_atime_ns, age.st_mtime_ns))  # its age: the oldest review goes first
                clear_post_mark(repo, found["pr"])
            finally:
                signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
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
            joined = git("merge", "-q", "--no-edit", "-m", f"Join main into {branch}", ours := retired(copy, base, [one for one, _ in riders], pass_fds=(lock,)), **in_copy)
            if joined.returncode:
                conflicts = git("diff", "--name-only", "--diff-filter=U", **in_copy).stdout.split()
                return attention(repo, slug, result, f"it conflicts with main in {', '.join(conflicts)}" if conflicts else f"git cannot join it with main: {joined.stderr}", conflicts)
            retire_own(copy, base, [one for one, _ in riders], pass_fds=(lock,))  # main's left with the join (retired); its own leave here
            first, aboard, left = rev(copy, "HEAD"), [], []  # (slug, result, tip, done-when, prev, after) of each rider joined on
            for one, found in riders:  # one whose tip moved, kept no done-when, cannot join or rides on one left waits
                tip, block, prev = rev(copy, f"refs/remotes/origin/order/{one}"), read_json(repo / ".ceo" / "locks" / f"{one}.json").get("done_when"), rev(copy, "HEAD")
                if tip in (found["head"], *found.get("joins", ())) and block and (found.get("carries") or {}).get("slug") not in left and git("merge", "-q", "--no-edit", "-m", f"Join order/{one} into {branch}", tip, **in_copy).returncode == 0:
                    aboard.append((one, found, tip, block, prev, rev(copy, "HEAD")))
                else: left.append(one); git("merge", "--abort", **in_copy)  # none begun if stopped before it: git refuses, changing nothing
            joined, pieces = rev(copy, "HEAD"), [(slug, result), *((one, found) for one, found, *_ in aboard)]
            if aboard: mark(log, "door: riders " + " ".join(one for one, *_ in aboard))  # for `agents`: they are checked too
            fresh = lambda: aboard and (unlock(checks) or clone(copy, joined, checks, lock))  # each check in a clone of its own: nothing one leaves, read-only or git's, reaches the next
            if any(copy.glob("requirements*.txt")) and not os.access(copy / ".venv/bin/python3", os.X_OK):
                if trouble := fresh(): return later(result, f"no checkout of the joined commit could be made: {trouble}")
                mark(log, "door: check fallback python3 against pinned requirements")
                code = run_bounded(["bash", "-c", "python3 -c " + shlex.quote(PYTHON_PINS)], checks if aboard else copy, log, timeout, [])
                if code != 0: return later(result, "its fallback Python dependencies could not be verified against " "the pinned requirements (see door.log)")
            gate = [("./gate.sh", "./gate.sh", None, None)] if (copy / "gate.sh").is_file() else []
            seen = {**{k: v for k, v in os.environ.items() if k != "CEO_ORDER_BASE"}, "CEO_GATE_RECORD": str(repo / ".ceo" / "gate-green")}
            try: seen = node_env(repo, copy, seen)
            except Refused as err: return mark(log, f"door: {err}") or later(result, err)
            failures = result.get("door_failures", [])
            retry, traced = f", a retry after {door_failure(failures[0])}" if failures else "", Path(log.name).with_name("door-line")
            for what, script, prev, after in [("its done-when block", done_when, ours, first), *((f"its done-when block (orders/{one}.md)", block, prev, after) for one, _, _, block, prev, after in aboard), *gate]:
                if trouble := fresh(): return later(result, f"no checkout of the joined commit could be made: {trouble}")
                mark(log, f"door: {what} on the joined commit {joined}{retry}")
                start = log.tell()
                where = checks if aboard else copy
                traced.unlink(missing_ok=True)
                code = (run_bounded(["bash", "-c", script], where, log, timeout, [], env=seen) if what == "./gate.sh"
                        else door_check(script, where, log, timeout, seen, prev, after, joined, lock, traced))
                if code != 0:
                    output = Path(log.name).read_bytes()[start:].decode("utf-8", "replace")
                    if (cut := ceo_recheck.taken_again(repo, pieces, what, code, joined, output)) is not None: return cut  # a signal's: no verdict
                    limit = {"limit_seconds": timeout} if code is None else dict(zip(("cause", "evidence"), refusal(  # the clock: no cause
                        what, output, script, "" if what == "./gate.sh" or not traced.exists() else traced.read_text("utf-8", "replace"))))
                    why = door_failure(failure := {"what": what, "exit": code, "joined": joined, "time": now(), **limit})
                    if what == "./gate.sh" and code == 1 and not any(ceo_merge_pending(found) for _, found in pieces) and (red := main_failure(repo, copy, base, joined, log, start, timeout, lock)):
                        for one, _ in pieces: moving(repo, one)  # a piece cut or landed by hand meanwhile files no bug
                        try:  # set aside: each file's bug, one per file by its exact name (fingerprint() would fold
                            for name, tests in red.items():  # test_clock1 and test_clock2 into one), and the piece merges
                                stamp = hashlib.sha256(f"merge check: {name} fails on main".encode()).hexdigest()[:16]
                                bug(repo, f"{name} fails on main {base} as on the joined commit {joined} of {result['order']}, "
                                    f"the file unchanged by it: {', '.join(tests)}. Its proof: .ceo/runs/{slug}/door-main.log.",
                                    "merge check", (), stamp, check=lambda main: [moving(repo, one, source=main) for one, _ in pieces])
                        except Refused as err:  # a cut on origin's main, which the bug is built on, refuses the move
                            for one, _ in pieces: moving(repo, one, source="refs/remotes/origin/main")  # one cut there is refused, as before
                            why = f"{why}: main {base} already fails the same unchanged tests, and its bug is not saved: {err}"  # a red as any
                        else:
                            mark(log, f"door: {' '.join(red)} set aside with a bug each; the joined commit merges")
                            continue
                    if aboard: return RED, pieces  # nothing recorded, moved or pushed: the pieces it held, in halves
                    moving(repo, slug, "RedAlone")  # one cut or landed by hand while its gate ran: its red is recorded nowhere
                    if ceo_merge_pending(result):  # an explicit CEO merge returns its failure, cause and evidence to the CEO; one the clock ended, its tail
                        tail = "" if "cause" in failure else " | ".join([s for s in map(str.rstrip, output.splitlines()) if s][-40:])[-4000:]
                        return attention(repo, slug, result, f"{why}: {tail}" if tail else why, main=base, stop=failure)
                    if code == 1 and what == "its done-when block" and (parked := ceo_red.park(repo, slug, result, copy, base, joined, log, start, timeout, lock,
                                                                                         lambda main: moving(repo, slug, source=main))): return later(result, parked)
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
            tips = [(slug, result, head if aboard else joined), *((one, found, tip) for one, found, tip, *_ in aboard)]
            if trouble := push_merge(repo, base, joined, log, tips, **in_copy): return later(result, trouble)
            for _, found in pieces:
                for _ in range(10):  # Let GitHub recognize the merge before deleting the PR branch.
                    if server(repo, found["pr"], lock).get("state") == "MERGED": break
                    time.sleep(2)
            return max(clear(repo, one, found, {"mergeCommit": {"oid": found["merge_commit"]}}, lock) for one, found in pieces)
    finally:
        for folder in (copy, checks): unlock(folder)  # what a check left read-only too
def moving(repo, slug, name="merged", source=None):
    """Refused unless the piece still stands where move name starts."""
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
def again(repo, result):
    """A CEO merge whose check went red on a main that has moved since outside the records: taken again, unasked (bugs/217)."""
    yes, tip = result.get("ceo_merge") or {}, rev(repo, "refs/remotes/origin/main")
    if not (yes.get("tried") and yes.get("main") and yes.get("head") == result.get("head") and not result.get("merged") and tip not in ("", yes["main"])): return False
    moved = git("diff", "--name-only", "--no-renames", "-z", yes["main"], tip, cwd=repo, errors="surrogateescape")
    return bool(moved.returncode or any(not is_record(path) for path in moved.stdout.split("\0")[:-1]))
def rearm(repo, slug, result):
    """The decision again() read, renewed: its try, outcome and the attention it left dropped, the result reread."""
    def renew(current):  # an edit runs no process: unchanged since again() read it, or nothing is saved
        if current.get("ceo_merge") != result.get("ceo_merge") or current.get("head") != result.get("head"): return None
        yes = {k: v for k, v in current["ceo_merge"].items() if k not in ("tried", "outcome", "main")}
        return {**{k: v for k, v in current.items() if k not in ("attention", "door_refusal")}, "ceo_merge": {**yes, "retried": now()}}
    edit_record(repo / ".ceo" / "runs" / slug / "result.json", renew)
    return read_json(repo / ".ceo" / "runs" / slug / "result.json")
def attention(repo, slug, result, why, conflicts=(), main=None, stop=None):
    """Record the failure, its cause and evidence (a stop's) as door_refusal, consuming only the merge decision this attempt used; main, a red check's, lets again() retry it."""
    def mark(current):
        same = (current.get("ceo_merge") or {}).get("decision") == (result.get("ceo_merge") or {}).get("decision")
        tried = {"ceo_merge": {**current["ceo_merge"], "tried": now(), "outcome": why, **({"main": main} if main else {})}} if same and ceo_merge_pending(current) else {}
        refused = {"door_refusal": {key: stop[key] for key in ("cause", "evidence")}} if stop and "cause" in stop else {}
        kept = {key: value for key, value in current.items() if key != "door_refusal"}  # a stop naming no cause keeps none
        return {**kept, "attention": why, **tried, **({"conflicts": conflicts} if conflicts else {}), **refused}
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
