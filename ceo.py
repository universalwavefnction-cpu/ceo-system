#!/usr/bin/env python3
"""The CEO kernel: run, review and merge (door) orders; keep them moving (tick)."""
import hashlib, os, subprocess, sys
from pathlib import Path
sys.dont_write_bytecode = True  # never cached, as ceo.py never was
if __name__ == "__main__" and sys.argv[1:2] == ["heartbeat"]:
    import ceo_heartbeat
    sys.exit(ceo_heartbeat.main(sys.argv[2:]))
if __name__ == "__main__" and sys.argv[1:2] == ["pen"]:  # a chat's beat, from its hooks: quick, silent, OWNER.md unread
    import ceo_pen
    sys.exit(ceo_pen.main(sys.argv[2:]))
def _startup_hashes():
    if __name__ != "__main__" or sys.argv[1:2] != ["tick"]:
        return None
    if not any(arg == "--every" or arg.startswith("--every=") for arg in sys.argv[2:]):
        return None
    entry = Path(__file__).resolve()
    root, entry_name = entry.parent, entry.name
    loaded = sys._getframe(1).f_code
    try:
        paths, glob_all = None, False
        if (root / ".git").exists():
            ls = subprocess.run(["git", "ls-files", "-z", "--full-name"], cwd=root, capture_output=True)
            tracked = [os.fsdecode(part) for part in ls.stdout.split(b"\0") if part]
            glob_all = ls.returncode != 0  # every candidate is hashed now; started_code() keeps the tracked ones
            if not glob_all and entry_name in tracked:
                paths = [root / rel for rel in dict.fromkeys(tracked)
                         if (parts := rel.split("/")) and parts[-1].endswith(".py")
                         and not parts[-1].startswith("test_") and (len(parts) == 1 or parts[0] == "tools")]
        if paths is None:
            paths = [p for p in root.glob("*.py") if not p.name.startswith("test_")]
            if (root / "tools").is_dir():
                paths += [p for p in (root / "tools").rglob("*.py") if not p.name.startswith("test_")]
        hashes = {}
        for path in paths:
            if path.is_dir():
                continue
            rel = path.relative_to(root).as_posix()
            try:
                data = path.read_bytes()
            except OSError:
                if rel == entry_name:
                    hashes[rel] = b""
                    continue
                return root, None, entry_name, loaded
            if rel == entry_name:
                try:
                    same = compile(data, loaded.co_filename, "exec", dont_inherit=True,
                                   optimize=sys.flags.optimize) == loaded
                except (SyntaxError, ValueError):
                    same = False
                hashes[rel] = hashlib.sha256(data).digest() if same else b""
            else:
                hashes[rel] = hashlib.sha256(data).digest()
        return root, hashes, entry_name, loaded, glob_all
    except OSError:
        return root, None, entry_name, loaded
_STARTED = _startup_hashes()
from ceo_tick import *  # every module of the kernel, each on the one below it
if _STARTED is not None:
    set_started_code(*_STARTED)
EXIT = {"done": 0, "survives": 0, "failed": 1, "fails": 1, "blocked": 2, "retry": 2}

def main(argv=None):
    said = given = sys.argv[1:] if argv is None else list(argv)
    if given[:1] == ["heartbeat"]:
        import ceo_heartbeat
        return ceo_heartbeat.main(given[1:])
    if given[:1] == ["pen"]:
        import ceo_pen
        return ceo_pen.main(given[1:])
    parser = argparse.ArgumentParser(prog="ceo.py", description="Run, review, merge orders.",
                                     epilog="`REFERENCE.md` names the kernel's own commands.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="command")  # the owner's four, listed
    clock = argparse.ArgumentParser(add_help=False)
    clock.add_argument("--timeout", type=int, default=1800, help="seconds of each phase")
    for name, flag in (("run", "--worker"), ("review", "--reviewer")):
        cmd = sub.add_parser(name, parents=[clock])
        cmd.add_argument("order")
        cmd.add_argument(flag)
        cmd.add_argument("--source", help=argparse.SUPPRESS)  # the tick's immutable order and run base
        if name == "run":
            cmd.add_argument("--carries", help=argparse.SUPPRESS)  # the run whose CEO's yes it starts on
            cmd.add_argument("--routed", help=argparse.SUPPRESS)  # the [else] builder chosen when the named one was dry
    sub.add_parser("door", parents=[clock])
    sub.add_parser("decide", parents=[clock]).add_argument("key")
    sub.add_parser("trial", parents=[clock]).add_argument("intent")
    sub.add_parser("sweep").add_argument("--dry-run", action="store_true")
    cmd = sub.add_parser("keep")
    cmd.add_argument("--remove", action="store_true")
    sub.add_parser("init").add_argument("path", nargs="?")
    sub.add_parser("status", help="what runs, waits for you and is held").add_argument("--json", action="store_true")
    sub.add_parser("idea", help="keep your idea, in your own words").add_argument("words", nargs="+")
    cmd = sub.add_parser("tell", help="tell the project's CEO one line, to act on or answer")
    cmd.add_argument("--thread")
    cmd.add_argument("--timeout", type=int, default=7200)
    cmd.add_argument("--detach", action="store_true", help="record the line, print its id, run it in the background")
    cmd.add_argument("--show", metavar="ID", help="print the thread of line ID as JSON")
    cmd.add_argument("words", nargs="*")
    cmd = sub.add_parser("agent", help="open a visible agent beside the CEO, with its trade and your line")
    cmd.add_argument("--trade", required=True)
    cmd.add_argument("words", nargs="*")
    cmd = sub.add_parser("staff", help="the project's headless staff, or one member run on your line")
    cmd.add_argument("--json", action="store_true", help="the list as JSON")
    cmd = cmd.add_subparsers(dest="staff_command", metavar="run").add_parser("run", parents=[clock])
    cmd.add_argument("name")
    cmd.add_argument("words", nargs="*")
    cmd = sub.add_parser("bug", help="report a bug, in your own words")
    cmd.add_argument("words", nargs="+")
    cmd.add_argument("--from", dest="source", choices=("owner", "server"), default="owner")
    cmd.add_argument("--attach", action="append", default=[], help="a text file to quote with the words")
    sub.add_parser("session").add_argument("--continue", dest="again", action="store_true")  # its last conversation
    sub.add_parser("open").add_argument("project")
    cmd = sub.add_parser("answer", help="answer a question with your choice")
    cmd.add_argument("slug")
    cmd.add_argument("choice")
    cmd.add_argument("--comment")
    cmd = sub.add_parser("tick", parents=[clock])
    cmd.add_argument("--every", type=float)
    for flag in ("--worker", "--reviewer"):
        cmd.add_argument(flag)
    cmd.add_argument("--checker", help="accepted and ignored: the kernel makes no vision check")
    cmd = sub.add_parser("night")
    cmd.add_argument("--model")
    cmd.add_argument("--timeout", type=int, help="seconds at most; the night's window ends it anyway")
    cmd.add_argument("--max-findings", type=int, default=3)
    cmd = sub.add_parser("dream", parents=[clock])  # one pass of the cleaner over a page or a folder of notes
    cmd.add_argument("path")
    cmd.add_argument("--model")
    cmd = sub.add_parser("board")  # the wave board: a CEO's status file
    cmd.add_argument("--name", required=True, help="the CEO whose status file this project writes")
    cmd.add_argument("--host", help="its host; the machine's short name by default")
    cmd.add_argument("--out", help="the file to write whole; stdout by default")
    cmd = sub.add_parser("score")  # one week of each repository, measured from its git history
    cmd.add_argument("--from", dest="since", help="its first UTC day, YYYY-MM-DD; six days before --to by default")
    cmd.add_argument("--to", dest="until", help="its last UTC day, YYYY-MM-DD; yesterday by default")
    cmd.add_argument("paths", nargs="*", default=["."], help="a folder in each repository; this one by default")
    cmd.add_argument("--passes", action="store_true", help="the first-review pass rate of one repository instead")
    cmd.add_argument("--drafters", action="store_true", help="each drafter model's drafts, turns and first-review pass rate")
    cmd = sub.add_parser("week", parents=[clock])  # the kernel's own Sunday report, which its tick starts
    cmd.add_argument("--day", required=True, help="the Sunday after the week, YYYY-MM-DD")
    cmd.add_argument("--model")
    cmd = sub.add_parser("serves")
    cmd.add_argument("--declare", action="append", default=[], help="<order>=finishes or <order>=part, given once")
    cmd = sub.add_parser("proof", add_help=False, prefix_chars="\0")
    for arg in ("intent", "key", "result"): cmd.add_argument(arg)
    cmd.add_argument("words", nargs="*")
    sub.add_parser("check-book").add_argument("--due", action="store_true", help="only while one is due: the tick's own start")  # the checker's one try
    cmd = sub.add_parser("draft")
    cmd.add_argument("kind", choices=("foundation", "frontend", "hard", "clear"))
    for arg in ("brief", "name"): cmd.add_argument(arg)
    cmd.add_argument("--timeout", type=int, default=3600)
    sub.add_parser("pin", add_help=False, prefix_chars="\0").add_argument("words", nargs="*")  # --where <place> <words> | --take <id> <did>
    for name in ("say", "need"):  # the CEO's book: where the project stands, and what needs the owner
        cmd = sub.add_parser(name, add_help=False, prefix_chars="\0")
        if name == "need": cmd.add_argument("kind")
        cmd.add_argument("words", nargs="*")
    cmd = sub.add_parser("drop")  # an intent, or with --project a whole CEO (--word restore puts it back)
    cmd.add_argument("intent", nargs="?")
    cmd.add_argument("--project")
    cmd.add_argument("--word", default="")
    cmd.add_argument("--idle", action="store_true")  # a project's delete only while its fetched main holds no open work
    args = parser.parse_args(argv)
    if getattr(args, "timeout", None) is not None and args.timeout <= 0:  # none: the night's window
        parser.error("--timeout must be a positive number of seconds")
    if args.command == "tick" and args.every is not None and args.every <= 0:
        parser.error("--every must be a positive number of seconds")
    if args.command == "drop" and (args.intent is None) == (args.project is None):
        parser.error("drop takes an intent or --project <name>, one of them")
    if args.command == "night" and args.max_findings < 1:
        parser.error("--max-findings must be 1 or more")
    for flag in ("worker", "reviewer", "model"):
        # Checked here, split only when started: the log names the command as it was given.
        given = getattr(args, flag, None)
        try:
            empty = given is not None and not shlex.split(given)
        except ValueError as err:
            parser.error(f"--{flag} is not a valid command: {err}")
        if empty:
            parser.error(f"--{flag} is empty")
    try:
        # Every command makes the owner's file, and run and review tell their model; but the owner's own word, an idea, a bug or
        # an answer, is kept with nothing else read, and a dream, which tells its model none, may step aside before any write.
        told = b"" if args.command in ("idea", "bug", "answer", "decide", "trial", "score", "dream", "week", "serves", "proof", "say", "need", "pin", "check-book", "drop", "agent") else owner()
        if args.command in ("status", "answer"):
            import desk  # the owner's surfaces, apart from the machinery that moves the work
            return desk.main(args)
        if args.command == "decide":
            ceo_decisions.run(toplevel(), args.key, args.timeout)
            return 0
        if args.command == "trial":
            import ceo_trial
            return ceo_trial.run(toplevel(), args.intent, args.timeout)
        if args.command == "idea":
            print(idea(toplevel(), " ".join(args.words)))
            return 0
        if args.command == "tell":
            import ceo_tell
            if args.show is not None:
                return ceo_tell.show(toplevel(), args.show)
            return ceo_tell.tell(toplevel(), told, args.words, args.thread, args.timeout, args.detach)
        if args.command == "pin":
            import book_pin
            return book_pin.main(toplevel(), owner, said[1:])  # as given: argparse drops a standalone `--`
        if args.command == "agent":
            import ceo_visible
            return ceo_visible.agent(toplevel(), args.trade, args.words)
        if args.command == "staff":
            import ceo_staff
            return ceo_staff.staff(toplevel(), told, args)
        if args.command == "night":
            print(f"ceo: {night(args, told)}.")
            return 0
        if args.command == "dream":
            print(f"ceo: dream: {(done := dream(args.path, args.model, args.timeout))[1]}.")
            return done[0]
        if args.command == "session":
            return session(args.again)
        if args.command == "open":
            return open_project(args.project)
        if args.command == "bug":
            print(f"ceo: {bug(toplevel(), ' '.join(args.words), args.source, args.attach)}.")
            return 0
        if args.command in ("tick", "door", "keep"):
            return {"tick": tick, "door": door, "keep": keep}[args.command](args)
        if args.command == "sweep":
            repo = toplevel()
            print(f"ceo: {sweep(repo, args.dry_run, tight=low_disk(repo))}")
            return 0
        if args.command == "init":
            return init(args.path)
        if args.command == "board":
            import board
            return board.main(args)
        if args.command == "serves" and args.declare:
            from ceo_serves import declare_cli
            return print("\n".join(declare_cli(toplevel(), args.declare))) or 0
        if args.command == "check-book":
            import book_check
            return print(f"ceo: {book_check.check(toplevel(), args.due)}.") or 0
        if args.command in ("say", "need"):
            import book
            return print(f"ceo: recorded {book.write(toplevel(), getattr(args, 'kind', None), args.words)}.") or 0
        if args.command == "serves":
            return print(json.dumps(serves_cli(), indent=2, ensure_ascii=False)) or 0
        if args.command == "proof": return print(f"ceo: recorded {proof_cli(toplevel(), args.intent, args.key, args.result, args.words)}.") or 0
        if args.command in ("score", "week"):
            return {"score": score, "week": week}[args.command].main(args)
        if args.command == "draft":
            import ceo_draft
            return ceo_draft.draft(args, told)
        if args.command == "drop":
            import ceo_drop, ceo_drop_project
            print(f"ceo: {ceo_drop_project.drop_project(args.project, args.word, args.idle) if args.project is not None else ceo_drop.drop(toplevel(), args.intent, args.word)}.")
            return 0
        outcome = run(args, told) if args.command == "run" else inspect(args, told)
    except Refused as why:
        if args.command == "run":  # refused before its run began: a pass its order did not start
            refused(args.order, why)
        said = str(why)  # one ending in a line break ends with a shell command, which a period would change
        print(f"ceo: refused: {said[:-1]}" if said.endswith("\n") else f"ceo: refused: {said}.", file=sys.stderr)
        return 2
    except Stopped as why:
        print(f"ceo: interrupted by {why}, so nothing is recorded and the next tick settles this "
              f"{args.command}: {LIMIT}", file=sys.stderr)
        return 2
    state = outcome.get("verdict") or outcome["state"]
    if outcome["reason"]:
        print(f"ceo: {outcome['reason'].rstrip('.')}.", file=sys.stderr)
    print(f"ceo: {state}: {Path(outcome['log']).with_name(RECORD[args.command])}")
    return EXIT[state]

if __name__ == "__main__":
    sys.exit(main())
