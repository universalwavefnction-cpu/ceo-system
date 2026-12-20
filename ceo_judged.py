from ceo_base import *  # Who judged each review, and the ledger of every review that ended with a verdict.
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
            proc = subprocess.Popen([str(path), "--print-model"], cwd=away, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.DEVNULL, env=env, start_new_session=True)
        except OSError:
            return "unknown"
        try:
            code = proc.wait(timeout=PROBE)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, signal.SIGKILL)  # and whatever it left behind in its session
            proc.wait()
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
