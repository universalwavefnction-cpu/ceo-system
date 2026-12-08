from ceo_records import *  # The review: its brief, the reviewer's copy, the verdict, the PR.
from tools import replay_box
ANSWER = "REVIEW.json"  # where the reviewer answers, in its copy
SPLIT, SPLIT_IT = 300, " lines: split it"  # lines of code a first run may add, and the refusal
UNREADABLE_REVIEW = f"the reviewer's answer in {ANSWER} cannot be read as a summary and findings"
NO_REPLAY = "the finding replay could not start: "  # the host's fault, not the work's: heal() tries it again
BRIEF = """\
You are a fresh reviewer. You did not build this work and owe its builder nothing.
Your working directory is a copy of your own of commit {commit}: the finished work on the order below.
Change nothing outside this directory. It is removed when you are done.

Judge the work only against what the order states in its Goal and Done when; a fault outside them
goes into the summary as an idea, never into findings.
Run the tests the work touches and its done-when; the door runs the whole suite once, on the joined commit.
Check the work against the order, then write your answer as one JSON object to the file {answer} here:
{{"summary": "what you checked and what you found",
 "findings": [{{"claim": "one sentence", "command": "one shell command", "rule": "one sentence: what must hold in every such case"}}]}}
Each finding is a claim plus one shell command that exits non-zero while the claim is true.
The kernel replays every command with bash from the root of a fresh clean checkout of commit {commit}
in another directory, where nothing you made here exists: each command must stand on its own, and no
command or summary may hold an absolute path of this machine. A finding counts only when its command
fails there. When you find nothing, write "findings": [].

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
    model = crew(repo, raw.decode("utf-8"), reviewer=model)[1]  # the reviewer of the named worker's vendor
    admit(repo, model)
    starts = clean(repo, model)  # a ceo.toml that cannot be read refuses before anything is recorded
    uncounted(repo)  # so does a review.uncounted that is no list of globs
    share = draw(repo, kind, slug)  # the reviewer keeps this share if its controller dies
    lock = claim(repo / ".ceo" / "locks" / f"{slug}.{kind}")
    if lock is None:
        raise Refused(f"a {kind} of this order is running")
    sign(lock)
    result, last = read_json(run_dir / "result.json"), read_json(run_dir / RECORD[kind])
    commit = result.get("state") == "done" and result.get("head")
    if not commit or not to_make(run_dir / RECORD[kind]):
        raise Refused(f"a {kind} needs a run that ended done, with no {RECORD[kind]} yet")
    conf = settings(repo)
    if (parse_order(raw.decode("utf-8"))[2] and conf.get("same_vendor_review") is not True
            and vendor_of(conf, result["worker"]) == vendor_of(conf, model)):
        raise Refused("the recorded builder and selected reviewer have the same vendor")
    # The review goes on the run's pull request: without one, it waits for the next tick.
    if origin(repo) and not result.get("pr"):
        if not ensure_pr(repo, slug, result) and "OWNER/REPO" not in result["reason"]:  # else gh cannot name origin: no PR
            raise Refused(result["reason"])
        note(repo, slug, pr=result["pr"])
    copy, log_path = repo / ".ceo" / kind / slug, run_dir / f"{kind}.log"
    record = {"order": result.get("order"), "commit": commit, "verdict": "blocked", "reason": "",
              "summary": "", "findings": [], "posted": None, role: model, f"{role}_exit": None, "survivors": [],
              "started": now(), "ended": None, "log": str(log_path.relative_to(repo)),
              "retries": last.get("retries", [])}
    signal.signal(signal.SIGTERM, on_sigterm)
    try:
        with open(log_path, "a+b", buffering=0) as log:
            # A first run too big to review well, or any run that wrote LESSONS.md, is refused unread: no copy.
            # Each reason is named; size last, so a run refused for its size still ends so and is not rounded.
            since = (result.get("carries") or {}).get("head")  # built on its parent's approved head: only its own change
            record["reason"] = "; ".join(filter(None, (wrote_lessons(record, repo, since), oversized(record, raw, repo, since))))
            if not record["reason"]:
                record["reason"] = look(record, kind, told, raw, repo, copy, starts, log, lock, share, args.timeout, since)
        post(repo, result, record)
        return record
    except (Stopped, OwnerWaits):
        record = None  # an interruption or the owner's question, never a verdict: a later tick starts it
        raise
    except BaseException as err:
        record["reason"] = f"ceo.py itself stopped: {err!r}"
        raise
    finally:
        for path in (copy, copy.with_name(f"{slug}.replay")):
            discard(path)
        if record is not None:
            record["ended"] = now("microseconds")  # an answer in the same second counts only if after it
            edit_record(run_dir / RECORD[kind], lambda _: record)
            verdict, found = record["verdict"], sum(one["counts"] for one in record.get("findings", ()))
            if verdict == "survives" and not result.get("pr"): note(repo, slug, attention="it survived its review, but " + no_github(origin(repo)))
            if verdict in ("fails", "blocked"):  # a verdict that holds the order up
                event(repo, {"fails": "failed"}.get(verdict, verdict), slug, f"{title}: " + (
                    f"a fresh reviewer found {found} problem{'s' * (found != 1)} in it." if verdict == "fails"
                    else f"its {kind} is blocked: {record['reason'].rstrip('.')}."))
def review_brief(commit, earlier=None, since=None):
    """The reviewer's brief; a later round's, given the head the review before it read, adds later-review.md."""
    later = earlier and (KERNEL.parent / "routines" / "later-review.md").read_text(encoding="utf-8")
    return BRIEF.format(commit=commit, answer=ANSWER, later=later.replace("<head>", earlier) + "\n" if later else "").encode() + (since and f"Its branch starts at {since}, the approved work of its parent's order: judge only the change since it.\n".encode() or b"")
def earlier_head(repo, raw, commit):
    """The head the review before this one read whole, when the order REPLACES one whose review failed or survived
    and this commit holds that head; else None, and the reviewer reads the whole work."""
    replaces = re.search(r"^REPLACES:[ \t]*(\S+)", raw.decode("utf-8").split("\n## ", 1)[0], re.M)
    review = replaces and read_json(repo / ".ceo" / "runs" / slugify(Path(replaces[1]).stem) / "review.json")
    head = review and review.get("verdict") in ("fails", "survives") and review.get("commit")
    if isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", head) and not git(
            "merge-base", "--is-ancestor", head, commit, cwd=repo).returncode:  # never on(): it keeps a missing commit
        return head
def uncounted(repo):
    """Pathspecs for the machine-made data ceo.toml's [review] uncounted names: the tick's folder, never the head's."""
    globs = settings(repo).get("review.uncounted", [])
    if not isinstance(globs, list) or not all(isinstance(one, str) and one for one in globs):  # "" is the whole tree
        raise Refused("review.uncounted in ceo.toml must be a list of globs")
    return [f":(exclude,glob){one}" for one in globs]
def oversized(record, raw, repo, since=None):
    """Refuse oversized first-run code additions; tests, a Cargo.lock, records, Markdown, the data ceo.toml names,
    rounds and joins do not count."""
    if re.search(r"^REPLACES:", raw.decode("utf-8").split("\n## ", 1)[0], re.M):
        return ""
    main = "refs/remotes/origin/main" if rev(repo, "refs/remotes/origin/main") else "refs/heads/main"
    numstat = git("diff", "--numstat", f"{since or main}...{record['commit']}", "--", ".", ":(exclude,glob)**/test_*.py",
                  ":(exclude,glob)**/*.test.*", ":(exclude,glob)**/*.spec.*", ":(exclude,glob)**/Cargo.lock",
                  ":(exclude)orders/", ":(exclude)plans/", ":(exclude)results/", ":(exclude,glob)**/*.md", *uncounted(repo),
                  cwd=repo)
    if numstat.returncode:
        return "cannot count added lines: git diff failed: " + " ".join(numstat.stderr.split())
    added = sum(int(row.split("\t")[0]) for row in numstat.stdout.splitlines() if row[:1].isdigit())
    if added <= SPLIT:
        return ""
    return f"adds {added}{SPLIT_IT}"
def wrote_lessons(record, repo, since=None):
    """Refuse a run, a round too, whose commits since its branch left main change LESSONS.md: the kernel's alone."""
    main = "refs/remotes/origin/main" if rev(repo, "refs/remotes/origin/main") else "refs/heads/main"
    diff = git("diff", "--name-only", f"{since or main}...{record['commit']}", "--", "LESSONS.md", cwd=repo).stdout
    return "it changes LESSONS.md, which only the kernel writes; a lesson goes in the final answer" * bool(diff.strip())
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
    mark(log, f"{role} starts: {record[role]}")
    since, began = log.tell(), time.monotonic()
    try:
        record[f"{role}_exit"] = run_bounded(cmd, copy, log, timeout, record["survivors"],
                                             stdin=told + brief, keep=(lock,) if share is None else (lock, share), env=env)
    except OSError as err:
        return f"the {role} could not start: {err}"
    if record[f"{role}_exit"] is None:
        return f"the {role} ran past the {timeout}s wall clock: {LIMIT}"
    why = api_error(log, since, began, record[f"{role}_exit"], (copy / ANSWER).exists())
    if not why:
        if (copy / ANSWER).exists():
            keep_answer(repo, record[role])
        why = judge(record, repo, copy, log, lock, timeout)
        if why != UNREADABLE_REVIEW:  # an unreadable answer is capped as an api error is
            return why
    log.seek(since)  # no usable answer: the provider's own words, such as a refusal, go with the reason
    said = last_words(log.read())
    return retry(record, "verdict", role, why if said in why else f"{why}: {said}")
def last_words(raw):
    """On one line, an agent's last result; of plain text, its newest `ERROR:` line of the last ten, else its end."""
    lines = map(str.strip, raw.decode("utf-8", "replace").splitlines())
    plain = [line for line in lines if line and not line.startswith('{"type"')]  # no stream-json event
    errors = [line for line in plain[-10:] if line.startswith("ERROR:")]  # a trailer may follow a refusal
    said = " ".join((str(last_result(raw).get("result") or "") or " / ".join(errors[-1:])).split())
    return redacted(said)[:600] if said else redacted(" / ".join(plain))[-600:]  # no line names itself: keep the end
def judge(review, repo, copy, log, lock, timeout):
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
        try:
            command, env = replay_box.prepare(replay)
            code = run_bounded([*command, finding["command"]], replay, log, timeout, review["survivors"], env=env)
        except (OSError, subprocess.TimeoutExpired) as err:
            return f"{NO_REPLAY}{err}"
        finally:
            discard(replay)
        unstarted = code in (126, 127)  # the shell could not run it: no command to judge, so no finding counts
        review["findings"].append({"claim": finding["claim"], "command": finding["command"],
                                   "exit": code, "counts": code not in (0, None) and not unstarted})
        if isinstance(rule := finding.get("rule"), str): review["findings"][-1]["rule"] = rule  # none stated still counts
        if unstarted:
            return f"{NO_REPLAY}a replayed command exited {code}, which the shell gives a command it could not start"
    counts = any(finding["counts"] for finding in review["findings"])
    if not counts and any(finding["exit"] is None for finding in review["findings"]):
        return f"a replayed command ran past the {timeout}s wall clock and no finding counts"
    review["verdict"] = "fails" if counts else "survives"
    return ""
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
def post(repo, result, review, override=False, **kw):
    """Post the verdict on the PR, or as a comment if GitHub refuses the author's own review; return its last refusal."""
    if not result.get("pr") or review["verdict"] in ("blocked", "retry") and not override:
        return ""
    words = "\n".join([f"The CEO kernel's review: {review['verdict']}.", "", review["summary"] or review.get("reason", "")] + [
        f"- {finding['claim']} `{finding['command']}` exits {finding['exit']}."
        for finding in review["findings"] if finding["counts"]])
    for how in ("--approve" if review["verdict"] == "survives" else "--request-changes", "--comment"):
        done = gh(origin(repo)[1], "pr", "review", str(result["pr"]), how, "--body", redacted(words), **kw)
        if done.returncode == 0:
            review["posted"] = how[2:]
            return ""
    return " ".join(done.stderr.split())
