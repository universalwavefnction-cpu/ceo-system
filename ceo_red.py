"""A red main parks the piece: a done-when red only because main's tip fails the same tests itself counts no door failure,
files one repair per failing command (its bug, whose orders start first), and the door takes the piece again, once,
when main's tip passes every module of that command or its bug is closed; it never retries into a red main. Each move of
main is probed once, records too (a test may read them), but the kernel's own commit filing the repair."""
from ceo_records import *
HEADERS = r"(?m)^(FAIL|ERROR): (\w+) \((test_\w+)\.([\w.]+)\)(.*)$"  # a unittest failure: test, module, its class path
COMMAND = "python3 -B -m unittest "  # how each failing module runs alone, as gate.sh and main_failure() run them


def fails_alone(source, repo, base, modules, failed, proof, timeout, lock, every=True):
    """Whether each module (any one, not every), run alone in a fresh copy of base made from source, exits 1 with a
    failure, the same headers as failed names for it when failed is given; None when no copy or environment could be made."""
    with tempfile.TemporaryDirectory(prefix="ceo-red-main-") as folder:
        baseline = Path(folder).resolve() / "main"
        if trouble := clone(source, base, baseline, lock):
            return mark(proof, f"door: cannot check main {base}: {trouble}")
        try:
            env = node_env(repo, baseline, {k: v for k, v in os.environ.items() if k not in ("CEO_GATE_RECORD", "CEO_ORDER_BASE")})
        except Refused as why:
            return mark(proof, f"door: cannot check main {base}: {why}")
        for name in modules:
            mark(proof, f"door: {COMMAND}{name} on main {base}")
            offset = proof.tell()
            code = run_bounded(["python3", "-B", "-m", "unittest", name], baseline, proof, timeout, [], env=env)
            text = Path(proof.name).read_bytes()[offset:].decode("utf-8", "replace")
            red = code == 1 and "UNEXPECTED SUCCESS:" not in text and re.search(r"(?m)^FAILED \(.+\)$", text) and (
                failed is None or sorted(re.findall(HEADERS, text)) == sorted(one for one in failed if one[2] == name))
            if bool(red) != every:
                return not every
    return every


def filed(repo, base):
    """main's tip, when the repair just filed on base moved it by that commit alone: the probe on base holds there too."""
    tip = rev(repo, "refs/remotes/origin/main")
    return {"filed": tip} if tip and tip != base and rev(repo, f"{tip}^") == base else {}


def repair(repo, slug, result, command, base, joined, check=None):
    """The number of the bug that repairs command on main: filed as the gate's are (source `merge check`), keyed by the
    command, so a second piece red on it joins that bug and files none; None when it cannot be saved now."""
    stamp = hashlib.sha256(f"merge check: {command} fails on main".encode()).hexdigest()[:16]
    try:
        said = bug(repo, f"`{command}` fails on main {base} as on the joined commit {joined} of {result['order']}, its "
                         f"tests unchanged by it. Its proof: .ceo/runs/{slug}/door-main.log.", "merge check", (), stamp,
                   check=check)
    except Refused as why:
        print(f"ceo: the repair of `{command}` on main is not saved: {why}", flush=True)
        return None
    found = re.search(r"\bbug (\d+)\b", str(said or ""))
    return int(found[1]) if found else None


def park(repo, slug, result, copy, base, joined, log, start, timeout, lock, check=None):
    """Why the piece is parked, its done-when red only where main's tip fails the same unchanged tests alone, recorded
    as red_main on its result with no door failure; "" when the red is the piece's own (or its red_main is spent)."""
    if isinstance(result.get("red_main"), dict) and result["red_main"].get("spent"):
        return ""  # taken once after main passed: a red now counts as any
    output = Path(log.name).read_bytes()[start:].decode("utf-8", "replace")
    failed = re.findall(HEADERS, output)
    modules = sorted({one[2] for one in failed})
    if not modules or "UNEXPECTED SUCCESS:" in output or git(
            "diff", "--quiet", base, joined, "--", *(f"{name}.py" for name in modules), cwd=copy).returncode:
        return ""
    command, evidence = COMMAND + " ".join(modules), Path(log.name).with_name("door-main.log")
    mark(log, f"door: check `{command}` alone on main {base} (see {evidence.name})")
    with open(evidence, "ab", buffering=0) as proof:
        if not fails_alone(copy, repo, base, modules, failed, proof, timeout, lock):
            return ""
    number = repair(repo, slug, result, command, base, joined, check)
    result["red_main"] = {"command": command, "base": base, "joined": joined, "bug": number, "time": now(), **filed(repo, base)}
    note(repo, slug, red_main=result["red_main"])
    mark(log, f"door: main {base} is red itself on `{command}`: no door failure is counted against the piece")
    return f"main {base} is red itself on `{command}`: the piece waits until main passes it" + f" or bug {number} is closed" * bool(number)


def closed(repo, tip, number):
    """Whether bug number is closed on main's tip."""
    return bool(number) and bool(re.search(r"^## Closed[ \t]*\r?$", blob(repo, tip, f"bugs/{number}.md"), re.M))


def parked(repo, result):
    """For door_runs(): whether the piece waits on its red main: it has an unspent red_main and main's tip, as last
    fetched, is the one it was probed on or that tip with only its repair filed (no probe here). Any other move, of
    records too, lets recheck() probe it once: a test may read a record."""
    red = result.get("red_main")
    if not isinstance(red, dict) or red.get("spent"):
        return False
    tip = rev(repo, "refs/remotes/origin/main")
    return not tip or tip in (red.get("base"), red.get("filed"))


def any_parked(repo):
    """Whether a piece waits on its red main as main was last fetched: the door fetches main before it passes it by."""
    return any(parked(repo, read_json(path)) for path in (repo / ".ceo" / "runs").glob("*/result.json"))


def recheck(repo, slug, result, lock, timeout):
    """In merge(), before a parked piece is joined: its command's modules alone on main's fresh tip. Any one still red,
    its base moves there (its repair filed again if none was saved) and why it waits is returned; every one green, or
    its bug closed, red_main is spent and "" lets the door take it once."""
    red = result.get("red_main")
    if not isinstance(red, dict) or red.get("spent"):
        return ""
    tip, modules = rev(repo, "refs/remotes/origin/main"), red.get("command", "")[len(COMMAND):].split()
    still = False
    if tip and modules and not closed(repo, tip, red.get("bug")):
        evidence = repo / ".ceo" / "runs" / slug / "door-main.log"
        with open(evidence, "ab", buffering=0) as proof:
            still = fails_alone(repo, repo, tip, modules, None, proof, timeout, lock, every=False)
    if still is None:
        return f"main {tip} could not be checked for `{red['command']}`: the piece waits for the next pass to check again"
    if still:
        number = red.get("bug") or repair(repo, slug, result, red["command"], tip, red.get("joined"))
        result["red_main"] = {**{k: v for k, v in red.items() if k != "filed"}, "base": tip, "bug": number, "probed": now(),
                              **(filed(repo, tip) if number and not red.get("bug") else {})}
        note(repo, slug, red_main=result["red_main"])
        return f"main {tip} still fails `{red['command']}`: the piece waits"
    result["red_main"] = {**red, "spent": now()}
    note(repo, slug, red_main=result["red_main"])
    return ""


def repairs(repo):
    """The slugs of the filed reproduce and fix orders of each bug an unspent red_main names, not cut."""
    bugs = {int(red["bug"]) for path in (repo / ".ceo" / "runs").glob("*/result.json")
            for red in [read_json(path).get("red_main")] if isinstance(red, dict) and not red.get("spent")
            and isinstance(red.get("bug"), int) and not isinstance(red.get("bug"), bool)}
    return sorted(path.stem for path in (repo / "orders").glob("*-bug-*-*.md") if (found := BUG_ORDER.fullmatch(path.stem))
                  and int(found[1]) in bugs and not path.with_suffix(".cut").exists())


def ahead(repo, slug):
    """Why a run of slug waits: a red main's repair order is filed and not started yet, and slug is none; else ""."""
    mine, ceo = repairs(repo), repo / ".ceo"  # one held by its own refusal, or a wait, holds no other start
    waiting = [one for one in mine if not run_recorded(repo, one) and not (ceo / "waiting" / f"{one}.json").exists()
               and (not (why := str(read_json(ceo / "ready" / f"{one}.json").get("reason") or "")) or FLOOR.match(why))]
    return f"main is red, and its repair {waiting[0]} starts first" if waiting and slug not in mine else ""
