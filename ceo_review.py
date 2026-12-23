from ceo_records import *  # The review: its brief, the reviewer's copy, the verdict, the PR.
import ceo_judged, ceo_scope as _ceo_scope
from tools import replay_box
ANSWER = "REVIEW.json"
SPLIT, SPLIT_IT = 300, " lines: split it"
UNREADABLE_REVIEW = f"the reviewer's answer in {ANSWER} cannot be read as a summary and findings"
NO_REPLAY = "the finding replay could not start: "
BRIEF = """\
You are a fresh reviewer. You did not build this work and owe its builder nothing.
Your working directory is a copy of your own of commit {commit}: the finished work on the order below.
Change nothing outside this directory. It is removed when you are done.

Judge the work only against what the order states in its Goal and Done when; a fault outside them
goes into the summary as an idea, never into findings.
Run the tests the work touches and its done-when; the door runs the whole suite once, on the joined commit.
Check the work against the order, then write your answer as one JSON object to the file {answer} here:
{{"summary": "what you checked and what you found",
 "findings": [{{"claim": "one sentence", "command": "one shell command", "rule": "one sentence: what must hold in every such case", "harm": true, "harm_why": "one sentence naming the harm from the list, or why none"}}]}}
Each finding is a claim plus one shell command that exits non-zero while the claim is true.
The kernel replays every command with bash from the root of a fresh clean checkout of commit {commit}
in another directory, offline with no network or untracked packages and nothing you made here: each
command must stand on its own, with no absolute path of this machine in any command or summary.
Grade every finding with boolean "harm": true or "harm": false and "harm_why".
Harm is a closed list of five kinds: wrong or lost data; a private row or client material shown;
a broken screen or command; a send, post, payment or live act nobody ordered; a security hole.
A finding is harm only when its "harm_why" names a concrete bad result from this list that happens
in ordinary use on the project's real setup, and says which: for example, a failing test (even one
testing a failure path), a broken command, an ordinary flow blocking, dropping, or stalling work,
or wrong items shown or hidden in real or legacy records. A finding that needs a second fault first
(a kill mid-write, a retry after a failure or interruption, a narrow race between two steps, a
failed git or push call, a held lock, a hang, or another fault already in progress) or an unusual
setup, upgrade edge, rare state combination, or far-fetched input (such as nan, 1e304, a colon in
TMPDIR, a NUL byte, or an interrupted syscall) with no path from real use is not harm. Minor noise
that loses no real work (a duplicate row, comment, or ID; deduplicating identical rows; a missing
tag or label when the work is saved; lagging display text when the record is right; a one-pass
delay; or sending work already due to be sent) is not harm either. Lost data and a security hole
stay harm even when rare. Only a reproduced finding with "harm": true holds the merge; a reproduced
finding with "harm": false is saved without holding the merge; a finding with no boolean "harm"
counts as harmful (fail closed). When you find nothing, write "findings": [].

{later}The order:

"""
ENDING = (b"\nFirst, before building anything, judge whether this done-when can pass at all (a contradiction, a check "
          b"of something that cannot exist, a missing tool); when it cannot, change nothing, stop, and say "
          b"`Cannot pass: <why, in one line>` in your final answer. "
          b"Before you end, commit your work and leave git status empty, and run the tests your change "
          b"touches and this done-when; the door runs the whole suite once, on the joined commit. Never change "
          b"LESSONS.md: only the kernel writes it, and work that changes it is refused before review; what this "
          b"work taught the next worker here goes in your final answer, one line `Lesson: <one line>` each.\n")
class OwnerWaits(Refused): """The order waits for its owner: no agent starts, and nothing is recorded."""
def inspect(args, told):
    """Review the run's finished commit in an isolated copy; record the answer beside the result."""
    kind, role = args.command, ROLE[args.command]
    order, raw, title, _, repo, slug, _, run_dir = prepare(args.order, args.source)
    if not order_active(repo, slug, args.source):
        raise Refused("this order family is finished or has a later order")
    model = getattr(args, role) if getattr(args, role) is not None else default_worker(repo)
    model = crew(repo, raw.decode("utf-8"), reviewer=model, result=read_json(run_dir / "result.json"))[1]
    admit(repo, model)
    starts = clean(repo, model)
    uncounted(repo)
    share = draw(repo, kind, slug)
    lock = claim(repo / ".ceo" / "locks" / f"{slug}.{kind}")
    if lock is None:
        raise Refused(f"a {kind} of this order is running")
    sign(lock)
    result, last = read_json(run_dir / "result.json"), read_json(run_dir / RECORD[kind])
    commit = result.get("state") == "done" and result.get("head")
    if not commit or not to_make(run_dir / RECORD[kind]): raise Refused(f"a {kind} needs a run that ended done, with no {RECORD[kind]} yet")
    conf = settings(repo)
    if (parse_order(raw.decode("utf-8"))[2] and conf.get("same_vendor_review") is not True
            and vendor_of(conf, result["worker"]) == vendor_of(conf, model)):
        raise Refused("the recorded builder and selected reviewer have the same vendor")
    starts = (starts[0], node_env(repo, commit, starts[1]))
    who = ceo_judged.identity(repo, model, starts[1])
    if origin(repo) and not result.get("pr"):
        if not ensure_pr(repo, slug, result) and "OWNER/REPO" not in result["reason"]:
            raise Refused(result["reason"])
        note(repo, slug, pr=result["pr"])
    copy, log_path = repo / ".ceo" / kind / slug, run_dir / f"{kind}.log"
    record = {"order": result.get("order"), "commit": commit, "verdict": "blocked", "reason": "",
              "summary": "", "findings": [], "posted": None, role: who, f"{role}_exit": None, "survivors": [],
              "started": now(), "ended": None, "log": str(log_path.relative_to(repo)),
              "retries": last.get("retries", []), **ceo_judged.ran(KERNEL.parent)}
    signal.signal(signal.SIGTERM, on_sigterm)
    try:
        with open(log_path, "a+b", buffering=0) as log:
            since = (result.get("carries") or {}).get("head")
            record["reason"] = "; ".join(filter(None, (wrote_lessons(record, repo, since), oversized(record, raw, repo, since))))
            if not record["reason"]:
                record["reason"] = look(record, kind, told, raw, repo, copy, starts, log, lock, share, args.timeout, since)
        if record["verdict"] in ("survives", "fails") and not record["reason"]:
            note_harmless(repo, record, keep=(lock,) if share is None else (lock, share))
        post(repo, result, record, keep_mark=True)
        return record
    except (Stopped, OwnerWaits):
        if record["posted"] is not None:
            return record
        record = None
        raise
    except BaseException as err:
        record["reason"] = f"ceo.py itself stopped: {err!r}"
        raise
    finally:
        old_mask = signal.pthread_sigmask(signal.SIG_BLOCK, HELD)
        try:
            for path in (copy, copy.with_name(f"{slug}.replay")):
                discard(path)
            if record is not None:
                record.update(ended=now("microseconds"), **ceo_judged.ran(KERNEL.parent, record))
                edit_record(run_dir / RECORD[kind], lambda _: record)
                ceo_judged.ledger(repo, record, slug)
                if record.get("posted") is not None:
                    clear_post_mark(repo, result.get("pr"))
                verdict, found = record["verdict"], sum(one["counts"] for one in record.get("findings", ()))
                if verdict == "survives" and not result.get("pr"): note(repo, slug, attention="it survived its review, but " + no_github(origin(repo)))
                if verdict in ("fails", "blocked"):  # a verdict that holds the order up
                    event(repo, {"fails": "failed"}.get(verdict, verdict), slug, f"{title}: " + (
                        f"a fresh reviewer found {found} problem{'s' * (found != 1)} in it." if verdict == "fails"
                        else f"its {kind} is blocked: {record['reason'].rstrip('.')}."))
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
def review_brief(commit, earlier=None, since=None):
    """The reviewer's brief; a later round's, given the head the review before it read, adds later-review.md."""
    later = earlier and (KERNEL.parent / "routines" / "later-review.md").read_text(encoding="utf-8")
    return BRIEF.format(commit=commit, answer=ANSWER, later=later.replace("<head>", earlier) + "\n" if later else "").encode() + (since and f"Its branch starts at {since}, the approved work of its parent's order: judge only the change since it.\n".encode() or b"")
def earlier_head(repo, raw, commit):
    """The head the review of the order this one REPLACES or Revises read whole, when commit holds it; else None."""
    return ceo_judged.reviewed_head(repo, raw, commit)
def uncounted(repo):
    """Pathspecs for the machine-made data ceo.toml's [review] uncounted names: the tick's folder, never the head's."""
    globs = settings(repo).get("review.uncounted", [])
    if not isinstance(globs, list) or not all(isinstance(one, str) and one for one in globs):  # "" is the whole tree
        raise Refused("review.uncounted in ceo.toml must be a list of globs")
    return [f":(exclude,glob){one}" for one in globs]
def oversized(record, raw, repo, since=None):
    """Refuse oversized first-run code additions; tests, a Cargo.lock, records, Markdown, the data ceo.toml names,
    rounds and joins do not count, nor any line a base of own_change or a revised order's reviewed head holds; a
    submodule's pin is one line."""
    if re.search(r"^REPLACES:", raw.decode("utf-8").split("\n## ", 1)[0], re.M):
        return ""
    paths = [".", ":(exclude,glob)**/test_*.py", ":(exclude,glob)**/*.test.*", ":(exclude,glob)**/*.spec.*",
             ":(exclude,glob)**/tests/**", ":(exclude,glob)**/Cargo.lock", ":(exclude)orders/", ":(exclude)plans/",
             ":(exclude)results/", ":(exclude,glob)**/*.md", *uncounted(repo)]
    bases, why = own_change(repo, record["commit"], since)
    if why:
        return f"cannot count added lines: {why}"
    bases += filter(None, [earlier_head(repo, raw, record["commit"])])  # a Revises: order's; a round returned above
    lines = None  # each file's added lines: the run's own, added from every base
    for base in bases:  # renames found and a pin one line, however this repository's settings show either
        patch = git("diff", "-U0", "--inter-hunk-context=0", "--no-color", "--no-ext-diff", "--no-textconv",
                    "--find-renames", "--submodule=short", "--ignore-submodules=none", "--src-prefix=a/",
                    "--dst-prefix=b/", base, record["commit"], "--", *paths, cwd=repo, text=False)
        if patch.returncode:
            return "cannot count added lines: git diff failed: " + " ".join(patch.stderr.decode(errors="replace").split())
        found = added_lines(patch.stdout)
        lines = found if lines is None else {name: lines[name] & found[name] for name in lines.keys() & found.keys()}
        added = sum(map(len, lines.values()))
        if added <= SPLIT:  # a later base only takes lines away
            return ""
    return f"adds {added}{SPLIT_IT}"
def added_lines(patch):
    """Each file's added line numbers in a -U0 patch, by its +++ line (a binary file has none). Split at LF alone, so
    no line of content reads as a header."""
    files, name = {}, None
    for line in patch.split(b"\n"):
        if line.startswith(b"diff --git "):
            name = b""  # a header until its +++ line
        elif name == b"" and line.startswith(b"+++ "):
            name = line
        elif hunk := re.match(rb"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line):
            files.setdefault(name, set()).update(range(int(hunk[1]), int(hunk[1]) + int(hunk[2] or 1)))
    return files
def wrote_lessons(record, repo, since=None):
    """Refuse a run, a round too, whose own change touches LESSONS.md, the kernel's alone: its page is not the one its
    carried head and the main commits it joined merge to (own_change's first base), even by dropping a joined lesson."""
    bases, why = own_change(repo, record["commit"], since)
    same = why or git("diff", "--quiet", "--no-ext-diff", bases[0], record["commit"], "--", "LESSONS.md", cwd=repo)
    if why or same.returncode not in (0, 1):
        return "cannot tell whether it changes LESSONS.md: " + (why or "git diff failed: " + " ".join(same.stderr.split()))
    return "it changes LESSONS.md, which only the kernel writes; a lesson goes in the final answer" * same.returncode
def own_change(repo, commit, since=None):
    """The bases a run's own change is read from, and why none when Git cannot say (bug 216). First the tree its carried
    head and the main commits it joined (every merge base) merge to: all it would hold with no work of its own, so a
    pure rename adds nothing and a line that both dropped is its own once it restores it. Then main and that head:
    a line or file is its own only when the diff from each base holds it, however it joined or resolved a conflict."""
    main = rev(repo, "refs/remotes/origin/main") or rev(repo, "refs/heads/main") or "refs/heads/main"
    held = since and rev(repo, since)
    if since and not held:
        return [], f"its carried head {since} is not in this repository"
    tops = [held, *git("merge-base", "--all", main, commit, cwd=repo).stdout.split()]
    keep = set(git("merge-base", "--independent", *filter(None, tops), cwd=repo).stdout.split())  # none in another's past
    tops = list(dict.fromkeys(one for one in tops if one in keep)) or [main]
    joined = tops[0]
    for index, one in enumerate(tops[1:], 2):  # as Git merges them; a conflict keeps each side's lines, never its base's
        both = git("-c", "merge.conflictStyle=merge", "merge-tree", "--write-tree", joined, one, cwd=repo)
        if both.returncode not in (0, 1) or not both.stdout.strip():
            return [], "git merge-tree failed: " + " ".join(both.stderr.split())
        tree = both.stdout.split()[0]  # a commit when one more merges in, unsigned: no prompt waits
        joined = tree if index == len(tops) else git("commit-tree", "--no-gpg-sign", tree, "-p", joined, "-p", one,
                                                     "-m", "joined", cwd=repo).stdout.strip()
    return list(dict.fromkeys(filter(None, [joined, main, held]))), ""
def look(record, kind, told, raw, repo, copy, starts, log, lock, share, timeout, since=None):
    """Run the reviewer with clean()'s command and environment and its brief; return why no verdict."""
    commit, role, (cmd, env) = record["commit"], ROLE[kind], starts
    trouble = clone(repo, commit, copy, lock)  # the commit a run ended with, in the repository
    if trouble:
        return f"no copy of commit {commit} could be made: {trouble}"
    (copy / ANSWER).unlink(missing_ok=True)  # only this reviewer's answer can give a verdict
    brief = review_brief(commit, earlier_head(repo, raw, commit), since) + raw
    if cmd is None:
        return f"the {role} could not start: {NO_WORKER}"
    if asks_owner(waiting_row(repo / ".ceo" / "waiting" / f"{copy.name}.json")):  # read last: it may come during the clone
        raise OwnerWaits("this order waits for the owner's answer: no review of it starts until then")
    mark(log, f"{role} starts: {record[role]['command']}")
    offset, began = log.tell(), time.monotonic()
    try:
        record[f"{role}_exit"] = run_bounded(cmd, copy, log, timeout, record["survivors"],
                                             stdin=told + brief, keep=(lock,) if share is None else (lock, share),
                                             env=_ceo_scope.carried_env(copy, since, env))
    except OSError as err:
        return f"the {role} could not start: {err}"
    if record[f"{role}_exit"] is None:
        return f"the {role} ran past the {timeout}s wall clock: {LIMIT}"
    why = api_error(log, offset, began, record[f"{role}_exit"], (copy / ANSWER).exists())
    if not why:
        if (copy / ANSWER).exists():
            keep_answer(repo, record[role]["command"])
        why = judge(record, repo, copy, log, lock, timeout, since)
        if why != UNREADABLE_REVIEW:  # an unreadable answer is capped as an api error is
            return why
    log.seek(offset)  # no usable answer: the provider's words, a refusal too, go with the reason
    said = last_words(log.read())
    why = why if said in why else f"{why}: {said}"
    return retry(record, "verdict", role, why)
def last_words(raw):
    """On one line, an agent's last result; of plain text, its newest `ERROR:` line of the last ten, else its end."""
    lines = map(str.strip, raw.decode("utf-8", "replace").splitlines())
    plain = [line for line in lines if line and not line.startswith('{"type"')]  # no stream-json event
    errors = [line for line in plain[-10:] if line.startswith("ERROR:")]  # a trailer may follow a refusal
    said = " ".join((str(last_result(raw).get("result") or "") or " / ".join(errors[-1:])).split())
    return redacted(said)[:600] if said else redacted(" / ".join(plain))[-600:]  # no line names itself: keep the end
def judge(review, repo, copy, log, lock, timeout, carried=None):
    """Fill in review from the reviewer's answer and the replay of its commands, or say why not."""
    answer = read_answer(copy / ANSWER)
    discard(copy)
    findings = answer.get("findings") if isinstance(answer.get("findings"), list) else [None]
    texts = [answer.get("summary")] + [text for finding in findings for text in (
        (finding.get("claim"), finding.get("command")) if isinstance(finding, dict) else [0])]
    if not all(isinstance(text, str) and text.strip() for text in texts):
        return UNREADABLE_REVIEW
    review["summary"] = answer["summary"]
    replay = copy.with_name(f"{copy.name}.replay")
    for finding in answer["findings"]:
        # A fresh copy for each command: one command must not change what the next one sees.
        try:
            trouble = clone(repo, review["commit"], replay, lock, independent=True)
        except (OSError, subprocess.SubprocessError) as err:
            trouble = str(err)
        if trouble:
            review["verdict"] = "fails"
            review["findings"].extend({"claim": one["claim"], "command": one["command"], "exit": None, "counts": False}
                                      for one in findings[len(review["findings"]):])
            return f"no clean copy of the finished commit could be made: {trouble}"
        mark(log, f"replay: {finding['command']}")
        since = log.tell()
        try:
            command, env = replay_box.prepare(replay, settings(repo), repo=repo)
            code = run_bounded([*command, finding["command"]], replay, log, timeout, review["survivors"],
                               env=_ceo_scope.carried_env(replay, carried, env))
        except (OSError, subprocess.TimeoutExpired, Refused) as err:
            return f"{NO_REPLAY}{err}"
        finally:
            discard(replay)
        stopped = replay_box.unstarted(code, log, since)
        if lacks := replay_box.box_lacks(stopped): stopped = ""  # counts by the reviewer's judgement
        harm, reproduced = finding.get("harm"), code not in (0, None) and not stopped
        row = {"claim": finding["claim"], "command": finding["command"],
               "exit": code, "counts": reproduced and harm is not False}
        if lacks: row["replay"] = lacks
        if isinstance(harm, bool): row["harm"] = harm
        if isinstance(why := finding.get("harm_why"), str) and why.strip(): row["harm_why"] = why
        if isinstance(rule := finding.get("rule"), str): row["rule"] = rule  # none stated still counts
        review["findings"].append(row)
        if stopped: return f"{NO_REPLAY}{stopped}"
    counts = any(finding["counts"] for finding in review["findings"])
    if not counts and any(finding["exit"] is None and finding.get("harm") is not False for finding in review["findings"]):
        return f"a replayed command ran past the {timeout}s wall clock and no finding counts"
    review["verdict"] = "fails" if counts else "survives"
    return ""
def note_harmless(repo, record, keep=()):
    """Append each reproduced harmless finding to book.jsonl on main once per commit; on error, note on stderr and never block."""
    harmless = [one for one in record.get("findings", ()) if one.get("harm") is False and one.get("exit") not in (0, None)]
    if not harmless:
        return
    from book import book_text
    at = record.get("ended") or now()
    def base_key(row):
        key = (row.get("order"), row.get("commit"), row.get("finding"), row.get("command"))
        return key if all(part is None or isinstance(part, str) for part in key) else None
    def full_key(row):
        return (base_key(row),
                row["harm_why"] if isinstance(row.get("harm_why"), str) else None,
                row["rule"] if isinstance(row.get("rule"), str) else None)
    def saved_notes(old):
        saved = []
        for line in old.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            if not line.strip(): continue
            try: row = json.loads(line)
            except (ValueError, RecursionError): continue
            if isinstance(row, dict) and row.get("harm") is False and base_key(row) is not None:
                saved.append(full_key(row))
        return saved
    seen_raw, unique = set(), []
    for one in harmless:
        if (key := (one["claim"], one["command"])) not in seen_raw:
            seen_raw.add(key)
            unique.append(one)
    def change(base):
        old = book_text(repo, base)
        candidates = []
        for one in unique:
            row = {"finding": redacted(one["claim"]), "command": redacted(one["command"]), "harm": False}
            for field in ("harm_why", "rule"):  # kept as given whenever the finding states one
                if isinstance(one.get(field), str): row[field] = redacted(one[field])
            row.update(order=record.get("order"), commit=record.get("commit"), at=at, main=base)
            candidates.append(row)
        pool, matched = saved_notes(old), set()
        for i, row in enumerate(candidates):  # exact match on every displayed field before optional-field fallback
            key = full_key(row)
            if key in pool:
                pool.remove(key)
                matched.add(i)
        unmatched = sorted((i for i in range(len(candidates)) if i not in matched),
                           key=lambda i: (full_key(candidates[i])[1] is None) + (full_key(candidates[i])[2] is None))
        for i in unmatched:
            bkey, why, rule = full_key(candidates[i])
            hit = next((j for j, (sb, sw, sr) in enumerate(pool)
                        if sb == bkey and (why is None or why == sw) and (rule is None or rule == sr)), None)
            if hit is not None:
                pool.pop(hit)
                matched.add(i)
        rows = [re.sub(r"[\x85\u2028\u2029\ud800-\udfff]", lambda m: f"\\u{ord(m[0]):04x}",
                       json.dumps(row, ensure_ascii=False)) + "\n"
                for i, row in enumerate(candidates) if i not in matched]
        if not rows:
            return None
        return {"book.jsonl": old + "\n" * (old[-1:] not in ("", "\n")) + "".join(rows)}, f"The book: review notes for {record.get('order')}", len(rows)
    try:
        record_on_main(repo, "the review notes", change, keep=keep)
    except Stopped:  # told to stop mid-write: no verdict is saved, and a later tick reviews it again
        raise
    except Exception as err:  # any failure, an undecodable diagnostic too: the verdict is saved all the same
        why = " ".join(redacted(f"ceo: review notes for {record.get('order')} are not in the book: "
                                f"{str(err).strip().rstrip('.') or type(err).__name__}.").split())
        if sys.stderr is not None:
            enc = getattr(sys.stderr, "encoding", None) or "utf-8"
            with contextlib.suppress(OSError, ValueError):
                print(why.encode(enc, "replace").decode(enc, "replace"), file=sys.stderr)
def fix_item(one):
    """A counting finding as its fix round lists it, then on lines of its own the rule it breaks, where one is stated."""
    claim, rule = (" ".join(one.get(key, "").split()) for key in ("claim", "rule"))
    return f"- {claim}: `{one['command']}`" + f"\n  The rule it breaks:\n  {rule}" * bool(rule)
def redacted(text):
    """Keep current kernel credentials and recognizable GitHub/bot tokens out of published evidence."""
    for name in KERNEL_CREDENTIALS:
        if value := os.environ.get(name):
            text = text.replace(value, "[REDACTED]")
    return re.sub(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|[0-9]{6,}:[A-Za-z0-9_-]{34,}",
                  "[REDACTED]", text)
def ensure_pr(repo, slug, result):
    """Publish the run's head and PR number in result, or its refusal; branch conflicts wait for a decision."""
    remote = origin(repo)
    if (remote is None or result.get("pr") or read_json(repo / ".ceo" / "waiting" / f"{slug}.json").get("pr_handoff")
            or not order_active(repo, slug, result.get("source"))):
        return result.get("pr")
    branch, record = f"order/{slug}", json.dumps(result, indent=2)
    body = redacted(f"Order: `{result['order']}`\n\nResult:\n```json\n{record}\n```\n")
    step = git("push", "--porcelain", "-q", "origin", f"{result['head']}:refs/heads/{branch}", cwd=repo, timeout=NET)
    if step.returncode == 0:
        step = gh(remote[1], "pr", "create", "--head", branch, "--base", "main",
                  "--title", redacted(result.get("title") or result["order"]), "--body", body)
    found = re.search(r"/pull/(\d+)", step.stdout + step.stderr)
    result["pr"] = int(found.group(1)) if found else None
    if not found:
        result["reason"] = f"no pull request could be opened: {' '.join((step.stdout + step.stderr).split())}"
        # The run records its done event after this call; ask on the review retry so that event cannot expire the row.
        if result.get("ended") and re.search(r"\[rejected\] \((?:non-fast-forward|fetch first)\)", step.stdout):
            live = git("ls-remote", "--heads", "origin", f"refs/heads/{branch}", cwd=repo, timeout=NET)
            if live.returncode == 0 and (heads := live.stdout.split()):
                question = (f"Remote {branch} is at {heads[0]}; the finished run is {result['head']}. "
                            "Reconcile these heads and answer to retry the PR, or cut this order?")
                wait_on(repo, slug, {"order": result["order"], "title": result.get("title") or slug,
                                    "question": question, "detail": result["reason"], "pr_handoff": True,
                                    "decision": f"pr-{result['head']}", "choices": DECIDE_CHOICES})
                event(repo, "waiting", slug, question)
    return result["pr"]
KERNEL_REVIEW = "The CEO kernel's review: "
FINDING_LINE = re.compile(r"- .+ `.*` exits -?\d+\.")
def post_mark(repo, pr):
    locks = repo / ".ceo" / "locks"
    return locks / f"pr-{pr}.post" if pr and locks.is_dir() else None
def clear_post_mark(repo, pr):
    if mark := post_mark(repo, pr):
        mark.unlink(missing_ok=True)
def _same_review(posted, header, body, items):
    """Whether posted (a kernel PR review body) matches this verdict and its reproduced harmful findings."""
    norm = lambda text: text.replace("\r\n", "\n").replace("\r", "\n")
    got, want = norm(posted), norm(body)
    if got == want:
        return True
    lines = got.split("\n")
    if lines[:1] != [header]:
        return False
    if header == f"{KERNEL_REVIEW}survives." and not items:
        return True
    if not items or len(lines) < 3 or lines[1] != "" or any("\n" in item for item in items):
        return False
    cut = len(lines)
    while cut > 2 and FINDING_LINE.fullmatch(lines[cut - 1]):
        cut -= 1
    if any(re.search(r"` exits -?\d+\.$", line) for line in lines[2:cut]):
        return False
    return sorted(lines[cut:]) == sorted(items)
def posted_on_pr(remote, pr, header, body, items, **kw):
    """How the latest kernel review on pr matches (header, body, items), or None, with any read refusal."""
    view = gh(remote, "pr", "view", str(pr), "--json", "reviews", **kw)
    if view.returncode != 0:
        return None, " ".join(view.stderr.split()) or "could not read pull request reviews"
    try:
        reviews = json.loads(view.stdout)["reviews"]
    except (ValueError, TypeError, KeyError, RecursionError):
        return None, "could not read pull request reviews"
    if not isinstance(reviews, list):
        return None, "could not read pull request reviews"
    states = {"APPROVED": "approve", "CHANGES_REQUESTED": "request-changes", "COMMENTED": "comment"}
    for one in reversed(reviews):
        if not (isinstance(one, dict) and isinstance(one.get("body"), str)):
            continue
        first = one["body"].replace("\r\n", "\n").replace("\r", "\n").split("\n", 1)[0]
        if not first.startswith(KERNEL_REVIEW):
            continue
        if _same_review(one["body"], header, body, items):
            state = one.get("state")
            if state is None or state in states:
                return states.get(state, "comment"), ""
        return None, ""
    return None, ""
def post(repo, result, review, override=False, keep_mark=False, **kw):
    """Post the verdict on the PR, or as a comment if GitHub refuses the author's own review; return its last refusal."""
    if not result.get("pr") or review["verdict"] in ("blocked", "retry") and not override:
        return ""
    header = f"{KERNEL_REVIEW}{review['verdict']}."
    raw_items = [f"- {finding['claim']} `{finding['command']}` exits {finding['exit']}."
                 for finding in review["findings"] if finding["counts"]]
    body = redacted("\n".join([header, "", review["summary"] or review.get("reason", ""), *raw_items]))
    items = [redacted(item) for item in raw_items]
    remote, pr = origin(repo)[1], str(result["pr"])
    mark = post_mark(repo, pr)
    def posted(how):  # the review is on the PR: its mark goes, unless kept
        review["posted"] = how
        if mark and not keep_mark:
            mark.unlink(missing_ok=True)
        return ""
    def on_pr():  # the review already on the PR, posted (""), else why the PR could not be read, else None
        found, why = posted_on_pr(remote, pr, header, body, items, **kw)
        return posted(found) if found else why or None
    if mark and mark.exists() and (said := on_pr()) is not None:
        return said
    if mark:
        mark.touch()
    for how in ("--approve" if review["verdict"] == "survives" else "--request-changes", "--comment"):
        done = gh(remote, "pr", "review", pr, how, "--body", body, **kw)
        if done.returncode == 0:
            return posted(how[2:])
        if how != "--comment" and "own pull request" not in done.stderr.lower() and (said := on_pr()) is not None:
            return said
    return " ".join(done.stderr.split())
