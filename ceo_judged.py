from ceo_base import *  # Who judged each review, the head it read whole, and the ledger of verdicts.
LEDGER, PROBE = "reviews.jsonl", 10  # in .ceo/, which the sweep leaves alone; --print-model's seconds


def command_of(value):
    """The command a review record's reviewer names: its "command", or an older kernel's bare string as it is."""
    return value.get("command") if isinstance(value, dict) else value


def model_of(code, out):
    """What a wrapper says for --print-model: its one line, else "unknown" (a non-zero exit, no line, or more)."""
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    return lines[0] if code == 0 and len(lines) == 1 else "unknown"


def wrapper(command, env=None):
    """The file the command's first word names, on env's PATH (else the kernel's) as the review's start finds it;
    None when there is none."""
    try:  # never None: shlex.split(None) reads stdin before 3.12
        first = shlex.split(command)[0] if isinstance(command, str) else ""
    except (ValueError, IndexError):
        return None
    if not first:
        return None
    found = first if os.sep in first else shutil.which(first, path=(os.environ if env is None else env).get("PATH"))
    return Path(found) if found and os.path.isfile(found) else None


def sha_of(path):
    """The sha256 of the file's bytes; None when it cannot be read."""
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as file:
            for block in iter(lambda: file.read(2**20), b""):
                digest.update(block)
    except (OSError, TypeError):
        return None
    return digest.hexdigest()


def said_model(path, env):
    """The wrapper's own answer to --print-model, from an empty folder with no input, within PROBE seconds, in env:
    the review's own environment, so no kernel credential reaches the probe either."""
    with tempfile.TemporaryDirectory() as away, tempfile.TemporaryFile() as out:
        try:
            code = run_bounded([str(path), "--print-model"], away, out, PROBE, [], env=env, errors=subprocess.DEVNULL)
        except OSError:
            return "unknown"
        out.seek(0)
        return model_of(code, out.read().decode("utf-8", "replace"))


def identity(repo, command, env=None):
    """Who judges with command: {"command", "sha256" of its wrapper file, "model" it prints for --print-model}, asked
    in env, the review's environment (else clean()'s): never with a kernel credential. An agent CLI the kernel
    isolates (claude, or an isolation.<program> line) is never asked: it knows no such flag, and would start a
    session; its model is "unknown"."""
    from ceo_workspace import KERNEL_CREDENTIALS, clean, isolation  # late: it reads the whole kernel
    env = {name: value for name, value in (clean(repo, None)[1] if env is None else env).items()
           if name not in KERNEL_CREDENTIALS}  # whatever env a caller hands in
    path, cli = wrapper(command, env), isinstance(command, str) and isolation(repo, command) is not None
    return {"command": command, "sha256": sha_of(path) if path else None,
            "model": said_model(path, env) if path and not cli else "unknown"}


def reviewed_head(repo, raw, commit):
    """The commit the review of the order this one REPLACES or Revises read whole, when that review failed or survived
    and commit holds it; else None. A round's brief names it; a revision's size count also leaves out what it holds."""
    named = re.search(r"^(?:REPLACES|Revises):[ \t]*(\S+)", raw.decode("utf-8").split("\n## ", 1)[0], re.M)
    review = named and read_json(repo / ".ceo" / "runs" / slugify(Path(named[1]).stem) / "review.json")
    head = review and review.get("verdict") in ("fails", "survives") and review.get("commit")
    if isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", head) and not git(
            "merge-base", "--is-ancestor", head, commit, cwd=repo).returncode:  # never on(): it keeps a missing commit
        return head


def ledger(repo, record, slug):
    """Append a finished review (survives or fails) to .ceo/reviews.jsonl, which outlives its run's records."""
    if record.get("verdict") not in ("survives", "fails"):
        return
    row = {"time": record.get("ended") or now(), **{field: record.get(field) for field in ("order", "commit", "verdict")},
           "slug": slug, "reviewer": record.get("reviewer")}
    try:
        with open(repo / ".ceo" / LEDGER, "a+b", buffering=0) as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            cut = file.seek(0, os.SEEK_END) > 0 and file.seek(-1, os.SEEK_END) >= 0 and file.read(1) != b"\n"
            file.write(b"\n" * cut + json.dumps(row, ensure_ascii=False).encode() + b"\n")  # a line cut short ends first
    except OSError as err:  # the review stands without its row
        print(f"ceo: the review was not added to {LEDGER}: {err}", file=sys.stderr, flush=True)


def _when(text):
    with contextlib.suppress(TypeError, ValueError):
        at = datetime.fromisoformat(text)
        return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).replace(microsecond=0)
    return None


def _same_code(kernel, old, new):
    """Whether commit new only adds records to old, as main's report and book rows do: old is its ancestor and every
    file changed since is Markdown or JSONL, which the kernel reads and never runs."""
    if not re.fullmatch("[0-9a-f]{40,64}", old) or git("merge-base", "--is-ancestor", old, new, cwd=kernel).returncode:
        return False
    diff = git("diff", "--name-only", "-z", "--no-renames", old, new, "--", cwd=kernel, text=False)
    return not diff.returncode and all(one.endswith((b".md", b".jsonl")) for one in diff.stdout.split(b"\0") if one)


def ran(kernel, before=None):
    """What a review records of the kernel code it runs: the commit its checkout has, and the files changed there from
    it (Git's own status, untracked files aside, as on every move); with before, the record at its start, what it
    ran start to end, a commit that moved meanwhile among the changes unless it only added records (a report, a book
    row) to the one it started on: that runs the same code."""
    head, changed = rev(kernel, "HEAD"), git("status", "--porcelain", "-z", "-uno", cwd=kernel, text=False)
    found = {os.fsdecode(one[3:]) for one in changed.stdout.split(b"\0") if one[3:]} if not changed.returncode else {"?"}
    if before is not None:
        start = before.get("kernel")
        moved = head != start and not (isinstance(start, str) and head and _same_code(kernel, start, head))
        found |= set(before.get("kernel_changes") or ()) | ({f"HEAD {head}"} if moved else set())
        head = before.get("kernel")
    return {"kernel": head, "kernel_changes": sorted(found)}


def reviews_on(repo, commit, since, same=lambda ran: False):
    """The verdict of each ended review that ran kernel commit, or a commit same says runs its code, as its record
    says (ceo_review keeps it), or, in a record that does not say, that started after the second of since. A review
    that ran the commit with local changes ran other code: it is none of them."""
    found = []
    for path in (repo / ".ceo" / "runs").glob("*/review.json"):
        record = read_json(path)
        started, ended, ran = _when(record.get("started")), _when(record.get("ended")), record.get("kernel")
        mine = ran == commit or same(ran) if isinstance(ran, str) and ran else started and started > since
        if ended and not record.get("kernel_changes") and mine:
            found.append(str(record.get("verdict")))
    return found
