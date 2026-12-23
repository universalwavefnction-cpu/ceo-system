from ceo_findings import *  # Records on main: one commit pushed and followed; ideas, answers, the bug door.
import ceo_bugs, ceo_waits, itertools
ERRORISH = re.compile(r"error|exception|fatal|panic", re.I)  # a line of an attachment naming an error
CANNOT = "Cannot reproduce: drop, or add detail?"  # what the owner is asked of a bug not reproduced
DROPPED = ceo_bugs.DROPPED  # why a report its CEO dropped is closed
LESSON = re.compile(r"\s*Lesson:\s*(.+)")  # a worker's lesson, a line of its final answer
UNPASSABLE = re.compile(r"\s*Cannot pass:\s*(\S.*)")  # a worker's word that its done-when cannot pass

def pull(repo):
    """After a merge, git pull --ff-only in the owner's folder, only while it is on main with nothing
    changed but what the tick writes itself (STATUS.md, .ceo/). Return how far main is behind."""
    merged = [found for found in (read_json(path).get("merged")
                                  for path in (repo / ".ceo" / "runs").glob("*/result.json")) if found]
    pending = merged and git("rev-list", "-n", "1", *merged, "--not", "refs/heads/main", cwd=repo)
    if not merged or pending.returncode == 0 and not pending.stdout.strip():
        return 0  # no merge, or every merge is in main already: no call to the server
    changed = git("status", "--porcelain", "-uno", "--", ":!STATUS.md", ":!.ceo", cwd=repo)
    if (changed.returncode == 0 and not changed.stdout.strip()
            and git("symbolic-ref", "-q", "HEAD", cwd=repo).stdout.strip() == "refs/heads/main"):
        # Held here and so in the git started here, a Ctrl-C or SIGTERM waits until the pull is whole.
        signal.pthread_sigmask(signal.SIG_BLOCK, HELD)
        try:  # of what was just fetched: no clock may cut it short
            git("pull", "-q", "--ff-only", "--no-rebase", ".", "refs/remotes/origin/main", cwd=repo)
        finally:
            signal.pthread_sigmask(signal.SIG_UNBLOCK, HELD)
    behind = git("rev-list", "--count", "refs/heads/main..refs/remotes/origin/main", cwd=repo)
    return int(behind.stdout.strip() or 0) if behind.returncode == 0 else 0

_TICKET = itertools.count()

def _ticket_held(path):
    """Whether a ticket in a lock's line is held; an unheld regular ticket (its owner died) is unlinked."""
    try: fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError: return False
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode): return False
        try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: return True
        with contextlib.suppress(OSError):
            if os.path.samestat(os.fstat(fd), os.stat(path, follow_symlinks=False)): path.unlink(missing_ok=True)
        return False
    finally: os.close(fd)

@contextlib.contextmanager
def recording(repo, name=".ceo/record.lock", last=False):
    """Held while a commit is recorded on main, or with name another lock of repo's. Beside tick.lock, not among the
    agents' locks: two ears at once, or an ear and the night, record in turn. Yields whether it waited for the lock.
    Each holds a ticket in <name>.line: longest waiting goes next, last=True after all others; dead tickets are removed."""
    line, waited, lock, mine, new, ticket = repo / f"{name}.line", False, None, None, None, None
    try:
        try:
            line.mkdir(parents=True, exist_ok=True)
            while mine is None:
                ticket = line / f"{int(last)}-{time.monotonic_ns():020d}-{os.getpid()}-{next(_TICKET):06d}"
                new = line / f".{ticket.name}"
                with contextlib.suppress(FileExistsError): mine = os.open(new, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o644)
            fcntl.flock(mine, fcntl.LOCK_EX); new.rename(ticket)
            while (any(one < ticket.name and one[0] != "." and _ticket_held(line / one) for one in sorted(os.listdir(line)))
                   or (lock := claim(repo / name)) is None):
                waited = True; time.sleep(0.1)
        finally:
            if mine is not None: new.unlink(missing_ok=True); ticket.unlink(missing_ok=True); os.close(mine)
        for one in os.listdir(line):
            with contextlib.suppress(OSError):
                if one[0] != "." or time.time() - (line / one).lstat().st_mtime > 60: _ticket_held(line / one)
        yield waited
    finally:
        if lock is not None: os.close(lock)

def record_on_main(repo, what, change, keep=()):
    """Commit on main, as the owner would by hand, what change(base) makes of main's last commit, base:
    (files {path: text}, message, result), or None when nothing is left to record; return result. On
    origin's main, pushed, when there is an origin (built again on a merge that lands between the fetch
    and the push), else on main here. The branch main here, and the folder when it is on main, move with
    it only from where it was built. The git that records it holds keep, a caller's locks, too: a git that
    outlives a killed caller keeps them held until it is done. A refusal records nothing."""
    with recording(repo):
        remote, why, flushed = origin(repo), "", False
        for _ in range(3):
            base, why, empty = remote_main(repo, what)
            if not (why or flushed) and unpushed(repo):
                if flush_nights(repo, what, change, base, empty):
                    return None
                flushed = True
                base, why, empty = remote_main(repo, what)
            if why:  # origin's main could not be fetched: asked again
                time.sleep(0.5)
                continue
            if not base:
                raise Refused(f"there is no main to record {what} on")
            here, made = rev(repo, "refs/heads/main"), change(base)
            if made is None:
                return None
            files, message, result = made
            commit = commit_files(repo, base, files, message, what)
            done = (git("push", "-q", "origin", f"{commit}:refs/heads/main", cwd=repo, timeout=NET, pass_fds=keep,
                        errors="replace")  # a hook may answer in any encoding
                    if remote else follow(repo, commit, here, keep))
            # A push whose reply was lost may have landed: origin's main says.
            landed = done.returncode == 0 or remote and on(repo, commit, remote_main(repo)[0])
            if landed:
                if remote and here == base:  # it is on origin; here it follows, or waits for a pull
                    follow(repo, commit, here)
                return result
            why = " ".join(done.stderr.split())
            time.sleep(0.5)
        raise Refused(f"{what} is not saved: {why}")

def idea(repo, words):
    """Append the owner's words, verbatim, under `## <n> — <date>` to IDEAS.md on main, as
    record_on_main() records, and return n."""
    if not words.strip():
        raise Refused("an idea needs words")
    def change(base):
        new, number = noted(blob(repo, base, "IDEAS.md"), words)
        return {"IDEAS.md": new}, f"Idea {number}", number
    return record_on_main(repo, "the idea", change)

def fingerprint(line):
    """What makes two reports one bug, given their first error line or their words: the line with case,
    spacing and numbers, hex ones too (times, ids, addresses), set aside, as a short hash."""
    plain = " ".join(re.sub(r"[0-9a-f]*\d[0-9a-f]*", "#", line.lower()).split())
    return hashlib.sha256(plain.encode("utf-8", "surrogateescape")).hexdigest()[:16]

def report(source, words, attached=()):
    """One report as bugs/<n>.md keeps it: when, from whom, then its words and each attachment as data,
    every line indented, so that none of them reads as a heading, a fence or a line of the kernel's."""
    lines = [f"### {datetime.now().astimezone():%Y-%m-%d %H:%M}, {source}", ""]
    for label, text in [("", words), *((f"Attached, {name}:", text) for name, text in attached)]:
        lines += [*([label, ""] if label else []), *("    " + line for line in text.splitlines()), ""]
    return "\n" + "\n".join(lines)

def marked(repo, base, mark):
    """The numbers of the reports on base whose fingerprint is mark."""
    found = git("grep", "-a", "-l", "-e", f"^Fingerprint: {mark}$", base, "--", "bugs", cwd=repo).stdout
    return map(int, re.findall(rf"^{base}:bugs/(\d+)\.md$", found, re.M))

def bug_order(repo, base, n, kind, merge=""):
    """(path, text) of bug n's order of kind, reproduce or fix, numbered by free_number() as every filer is:
    its template routines/bug-<kind>.md, of main or else of the kernel's folder, with its placeholders filled."""
    from ceo_train import free_number
    text = routine_text(repo, base, f"routines/bug-{kind}.md", {"n": str(n), "merge": merge})
    # A fix order names a builder under [workers] that crew() starts: the template's own stays, of any vendor; any
    # other Worker line, or none, takes neon first (any vendor), then the first such Claude builder, Sonnet first,
    # an unusable alias or reviewer never hiding the next; with none, nothing is filed.
    if kind == "fix" and (why := unstartable(repo, text)):
        conf, named = settings(repo), parse_order(text)[2]
        builders = sorted((key[8:] for key in conf if key.startswith("workers.")), key=lambda name: (name != "neon", name != "sonnet"))
        fit = [name for name in builders if not unstartable(repo, with_worker(text, name))
               and (name == "neon" or vendor_of(conf, str(conf[f"workers.{name}"])) == "claude")]
        if not fit:
            raise Refused("bug fixes need a Claude builder under [workers] in ceo.toml with a compatible reviewer"
                          + ("" if named in ("", "<worker>") else f"; the template's Worker {named} cannot start: {why}"))
        text = with_worker(text, fit[0])
    if kind == "reproduce":
        text = ceo_bugs.fresh_script(repo, base, n, text)  # an earlier script stays: the order must replace it
    return f"orders/{free_number(repo, base):03d}-bug-{n}-{kind}.md", text

def unstartable(repo, text):
    """Why the order text's Worker cannot start as a builder: no name under [workers], or crew()'s refusal; else None."""
    if f"workers.{parse_order(text)[2]}" not in settings(repo):
        return "it is not under [workers]"
    try:
        crew(repo, text)
    except Refused as why:
        return str(why)

def filing(repo, n, kind, said, merge="", cut=None, cycle=None):
    """A change for record_on_main(): bug n's order of kind filed in orders/ on the owner's standing word (CEO.md),
    said added to its report and the order cut, when named, cut by it; none when its fix order is filed already."""
    def change(base):
        orders = listed(repo, base, "orders")
        if (cycle and not ceo_bugs.current_cycle(repo, base, n, *cycle, orders=orders)
                or kind == "fix" and ceo_bugs.has_fix(repo, base, n, merge, orders)):  # filed before, by this tick or another
            return None
        order, text = bug_order(repo, base, n, kind, merge)
        files = {order: text, **({f"bugs/{n}.md": blob(repo, base, f"bugs/{n}.md") + said} if said else {}),
                 **({f"{cut[:-3]}.cut": f"detail added, and {order} tries again.\n"} if cut else {})}
        return files, f"Bug {n}: {order} filed", order
    return change

def closing(repo, n, why, cut=None, cycle=None):
    """A change for record_on_main(): bug n's report ends with `## Closed` and why, and the order cut, when
    named, is cut beside it, its .cut holding why; of a report closed already, that .cut alone; none when both are."""
    def change(base):
        if cycle and not ceo_bugs.current_cycle(repo, base, n, *cycle):
            return None
        text, mark = blob(repo, base, f"bugs/{n}.md"), {f"{cut[:-3]}.cut": f"{why}.\n"} if cut and not blob(repo, base, f"{cut[:-3]}.cut") else {}
        if not text or re.search(r"^## Closed$", text, re.M):
            return (mark, f"Bug {n}: {cut} cut, its report closed before", why) if mark else None
        when = f"{datetime.now().astimezone():%Y-%m-%d %H:%M}"
        return {f"bugs/{n}.md": f"{text}\n## Closed\n\n{when}: {why}.\n", **mark}, f"Bug {n}: closed, {why}", why
    return change

def bug(repo, words, source, paths, mark=None, check=None):
    """File a quoted report and its reproduce order, or append to its open bug by fingerprint (mark, when given);
    check(base), when given, may refuse the main it would land on."""
    if not words.strip():
        raise Refused("a bug needs words")
    if repo != KERNEL.parent and re.match(r"\s*(?:ceo-)?kernel\s+(?:bug|fault)\b", words, re.I):
        raise Refused("file kernel bugs from the ceo-kernel repository checkout: "
                      "run python3 ceo.py bug there with this report")
    attached = []
    for path in paths:
        try:
            attached.append((" ".join(Path(path).name.split()), Path(path).read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError) as err:
            raise Refused(f"the attachment {path} cannot be read as text: {err}") from None
    errors = [line for _, text in attached for line in text.splitlines() if ERRORISH.search(line)]
    mark, said = mark or fingerprint(errors[0] if errors else words), report(f"from the {source}", words, attached)
    results = []
    def change(base):
        if check:
            check(base)
        made, result = ceo_bugs.decide(repo, base, mark, said, bug_order, marked(repo, base, mark))
        results.append(result)
        return made and (*made, result)
    record_on_main(repo, "the bug", change)
    return results[-1]  # of the main it landed on, or needed no commit on

def bug_moves(repo):
    """The bug door's moves in a tick pass, each made once: a reproduce order that failed asks the owner
    to drop its bug or add detail, or, of a bug the night found, closes it and cuts that order, asking no one;
    one merged files its bug's fix order; a fix merged closes its report. A CEO round or revision of a bug
    order moves its bug as the order would."""
    snapshot = functools.cache(lambda: order_snapshot(repo))  # read once, and only for an order no bug is named in
    source = rev(repo, "refs/remotes/origin/main") or rev(repo, "refs/heads/main")
    for path in sorted((repo / ".ceo" / "runs").glob("*/result.json")):
        slug, found = path.parent.name, read_json(path)
        if found.get("moved") or (repo / found.get("order", "-")).with_suffix(".cut").exists():
            continue  # a cut order moves no further, as the owner said
        named = BUG_ORDER.fullmatch(slug) or bug_of(snapshot(), found.get("order", ""))
        if not named:
            continue
        n, kind, root_num = int(named[1]), named[2], int(named[0].split("-", 1)[0])
        order, merged = found.get("order", "-"), found.get("merged")
        what, cycle, did = f"bug {n}", (kind, root_num, merged), ""
        try:
            if kind == "reproduce" and found.get("state") == "failed":
                text = blob(repo, source, f"bugs/{n}.md")
                closed = re.search(r"^## Closed$", text, re.M)
                night = re.search(r"^## Reported\n\n### .*, from the night$", text, re.M)  # its first report is the night's
                landed = night and closed and blob(repo, source, f"{order[:-3]}.cut")
                if not landed and ((repo / ".ceo" / "waiting" / f"{slug}.json").exists() or not text or closed
                                   or ceo_waits.set_aside(repo, slug, found.get("ended"))  # the decider's now
                                   or not order_active(repo, slug, source)
                                   or not ceo_bugs.current_cycle(repo, source, n, "reproduce", root_num)):
                    continue
                if not night:
                    cannot(repo, slug, n, found)
                    continue
                said = " ".join(tried(repo, n, found).split()).rstrip(".")
                why = f"not reproduced by {order}: " + (f"tried: {said[:300]}" if said else "nothing was tried")
                # landed: by a pass cut off between its push and the note below, which holds why alone
                did, moved = "closed, ", why if landed else record_on_main(repo, what, closing(repo, n, why, order, cycle))
            elif not merged:
                continue
            elif kind == "reproduce":
                filed = record_on_main(repo, what, filing(repo, n, "fix", "", merged, cycle=cycle))
                moved = filed and f"{filed} is filed and runs"
            else:
                why = f"fixed by {order}, merged as {merged}"
                moved = record_on_main(repo, what, closing(repo, n, why, cycle=cycle)) and f"closed, {why}"
            note(repo, slug, moved=moved or "made before")  # once: a later pass passes it by
            print(f"ceo: bug {n}: {did + moved if moved else 'its move was made before'}.", flush=True)
        except Refused as why:
            print(f"ceo: bug {n}: {why}.", flush=True)

def worker_said(text, inside=False, ends=None):
    """The lines of the worker's own output in a log's text: after a `worker starts:` mark (or from the start, inside)
    and before the next mark, of a stream-json line its result's text alone; each result event appended to ends."""
    said = []
    for line in text.splitlines():
        if line.startswith("== ceo "):  # a mark of the kernel's, mark()'s
            inside = ": worker starts: " in line
        elif inside:
            with contextlib.suppress(ValueError):
                if isinstance(event := json.loads(line), dict):  # stream-json: of its events, a result's text alone
                    if event.get("type") == "result":
                        said += str(event.get("result") or "").splitlines()
                        ends is None or ends.append(event)
                    continue
            said.append(line)  # a plain line, as written
    return said

def worker_lessons(log):
    """Each `Lesson:` line of the worker's own output, once, in order."""
    said = worker_said(log.read_text(encoding="utf-8", errors="replace") if log.is_file() else "")
    return list(dict.fromkeys(" ".join(hit[1].split()) for line in said if (hit := LESSON.match(line))))

def tried(repo, n, result):
    """What the worker of bug n's failed reproduce order said it tried, from its worktree, or ""."""
    return text_of(repo / str(result.get("worktree") or "-") / "bugs" / str(n) / "cannot-reproduce.md")
def cannot(repo, slug, n, result):
    """Put bug n, whose reproduce order failed, to its CEO as a waiting row: drop it, or add detail."""
    said = " ".join(tried(repo, n, result).split()).rstrip(".")
    wait_on(repo, slug, {
        "order": result.get("order"), "title": result.get("title"), "bug": n, "question": CANNOT,
        "detail": f"tried: {said[:300]}" if said else "the worker left no account of what it tried",
        "choices": [{"pick": 1, "text": "drop"}, {"pick": 2, "text": "add detail"}]})
    event(repo, "waiting", slug, f"{result.get('title')}: cannot reproduce: drop, or add detail.")

def bug_answer(repo, slug, answer):
    """Its CEO's word on a bug that cannot be reproduced, read once by the tick: 1 drops it; 2 adds its comment to its
    report as detail, with what was tried, and files a new reproduce order; either cuts the failed one in that commit."""
    waiting, run = repo / ".ceo" / "waiting" / f"{slug}.json", repo / ".ceo" / "runs" / slug
    n, result = read_json(waiting).get("bug"), read_json(run / "result.json")
    if answer.get("pick") == 1:
        moved = record_on_main(repo, f"bug {n}", closing(repo, n, DROPPED, result.get("order"))) or DROPPED
    elif answer.get("pick") == 2:
        before = tried(repo, n, result)
        said = report("from its CEO, as detail", answer.get("comment") or "",
                      [("what was tried before, cannot-reproduce.md", before)] if before else [])
        order = record_on_main(repo, f"bug {n}", filing(repo, n, "reproduce", said, cut=result.get("order")))
        moved = f"detail added, and {order} tries again"
    else:
        raise Refused(f"{answer.get('pick')} is no choice of {slug}: 1 drops its bug, 2 adds detail")
    note(repo, slug, moved=moved)
    waiting.unlink(missing_ok=True)
    return f"bug {n}: {moved}"

@one_turn
def decision_answer(repo, slug, answer):
    """The owner's word on a stop its CEO put to him, read once by the tick: answer keeps his words where
    the next decision's brief quotes them, and the stop goes back to the CEO; cut cuts the order."""
    path = repo / ".ceo" / "waiting" / f"{slug}.json"
    waiting, choice = read_json(path), answer.get("pick")
    order, said = str(waiting.get("order") or ""), " ".join(str(answer.get("comment") or "").split())
    if not (re.fullmatch(r"orders/\d+-[a-z0-9-]+\.md", order) and "decision" in waiting):
        raise Refused(f"the waiting row of {slug} is no stop a CEO put to the owner")
    if choice == "cut":
        told = record_on_main(repo, f"the word on {order}", lambda base: (
            {f"{order[:-3]}.cut": f"Cut on the owner's word{': ' + said.rstrip('.') if said else ''}.\n"},
            f"{order}: cut on the owner's word", "cut; no more work goes into it"))
    elif choice == "answer" and said:
        (folder := repo / ".ceo" / "runs" / slug).mkdir(parents=True, exist_ok=True)
        words = read_json(folder / "owner.json").get("words", [])
        write_json(folder / "owner.json", {"words": [*words, {"decision": waiting["decision"], "question": waiting.get("question"),
                                                              "answer": said, "time": now()}]})
        told = "your answer is kept for the CEO, which decides this stop again"
    else:
        raise Refused(f"{choice} is no word on {slug}: answer --comment \"<words>\", or cut")
    path.unlink(missing_ok=True)
    return f"{order}: {told}"
