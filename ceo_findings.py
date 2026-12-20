from ceo_status import *  # The night's record: its note and ideas, pushed to main before any other record.
DECLINED = "routines/night-declined.md"  # what the owner or the CEO declined, which no night proposes again
# Perl that runs the command after the seconds in its own process group, and kills that group from outside
# once they pass (exit 124), or as perl is stopped: a test that ignores a signal cannot outlast its bound.
BOUND = ("$t = shift; $p = fork // die; if (!$p) { setpgrp; exec @ARGV or die } setpgrp $p, $p; "
         "$SIG{$_} = sub { kill KILL => -$p; exit($_[0] eq \"ALRM\" ? 124 : 1) } for qw(ALRM INT TERM HUP); "
         "alarm $t; waitpid $p, 0; exit($? & 127 ? 128 + ($? & 127) : $? >> 8)")
# The end of a night's morning note once a push of it failed.
RECORDED_FIRST = ("\n## Recorded here first\n\nThe push to origin failed, so this night was recorded on `main` here "
                  "first, for the tick to push once origin takes it; `STATUS.md` says why.\n")
def routine_text(repo, base, name, fills):
    """The routine at name, main's at base or else the kernel's own, each of its <key> placeholders in fills filled."""
    return re.sub(r"<([a-z]+)>", lambda m: fills.get(m[1], m[0]), blob(repo, base, name) or (KERNEL.parent / name).read_text(encoding="utf-8"))
def noted(old, words):
    """(IDEAS.md's text old with words appended verbatim under `## <n> — <date>`, n)."""
    old = old or "# Ideas\n"
    number = max(map(int, re.findall(r"^## (\d+) — ", old, re.M)), default=0) + 1
    entry = f"\n## {number} — {datetime.now().astimezone():%Y-%m-%d}\n\n{words}"
    return old + "\n" * (not old.endswith("\n")) + entry + "\n" * (not words.endswith("\n")), number

def findings_in(text):
    """The findings text holds as the night writes them: a line `Claim: "..."`, and under it a line
    `Command: "..."`, both JSON strings, each indented or not (a bug's report indents them)."""
    found = []
    for claim, command in re.findall(r'^ *Claim: (".*")\n *Command: (".*")$', text, re.M):
        with contextlib.suppress(ValueError):
            found.append({"claim": json.loads(claim), "command": json.loads(command)})
    return found

def alike(one, other):
    """True when two findings are one: their claims or their commands match, case and spacing aside."""
    plain = lambda text: " ".join(str(text).split()).casefold()
    return any(plain(one[key]) == plain(other[key]) for key in ("claim", "command"))

def tests_finding(tests):
    """The finding the project's own tests make, as record["tests"] keeps their run in a fresh clone: they
    fail, or do not finish, which their run under the same bound proves; None when they pass. That claim
    names no bound, so that a night with another still knows it declined or open."""
    command, exited = tests["command"], tests["exit"]
    if exited is None:
        return {"claim": f"A fresh clone of main does not finish its own tests: `{command}` runs past a quarter of "
                         "the night.",
                "command": f"perl -e '{BOUND}' {tests['bound']} bash -c {shlex.quote(command)}",
                "bound": tests["bound"]}
    return {"claim": f"A fresh clone of main does not pass its own tests: `{command}` exits {exited}.",
            "command": command} if exited else None

def ended(finding):
    """How a kept finding's command ended in a clean clone, as the owner reads it."""
    return f"exits {finding['exit']}" if finding["exit"] is not None else f"is stopped at {finding['bound']} s"

def save(at, record, shown=False):
    """Save the night's record to at under the shared lock. Only the tick writes it besides the night, and only
    shown: what the tick saved there stays unless shown says the night sets it itself (a new notice, or filed)."""
    def edit(old):
        ours = {key: value for key, value in record.items() if shown or key != "shown"}
        return ours if shown or "shown" not in old else {**ours, "shown": old["shown"]}
    edit_record(at, edit)

def night_here(repo, record, at):
    """Commit the night on main here, as the owner would by hand, under the record lock: one commit of its
    ideas and its morning note, built on main here whatever the state of origin, which only the push needs, and
    named in its result.json, at, with the numbers it filed its ideas under, before anything else is written: a
    stop from here on leaves what the next tick files."""
    base, what = rev(repo, "refs/heads/main"), f"the night of {record['date']}"
    if not base:
        raise Refused(f"there is no main to record {what} on")
    files, message, ideas = night_filing(repo, record)(base)
    commit = commit_files(repo, base, files, message, what)
    for index, number in ideas:
        record["ideas"][index]["filed"] = number
    record.update(base=base, recorded=commit)
    save(at, record)

def file_night(repo, record, at):
    """Record the night as one step, under the record lock: main here, and the folder when it is on main, at
    its commit; named atop STATUS.md; only then filed in its result.json, at. The next tick finishes a night cut
    in it so, or refused in it, which Needs attention says once, before anything is pushed; built anew on main
    here when main here moved elsewhere since."""
    here, commit = rev(repo, "refs/heads/main"), record["recorded"]
    if not (on(repo, commit, here) or on(repo, record["base"], here) and on(repo, here, commit)):
        night_here(repo, record, at)
    why = follow_night(repo, record, record["recorded"])
    if why:
        if why != record.get("unfiled"):
            record.update(unfiled=why, shown=False)
            save(at, record, shown=True)
        raise Refused(f"the night of {record['date']} is not filed yet: main here cannot move to it: {why}")
    for key in ("unfiled", "shown"):  # a push that fails later is said too
        record.pop(key, None)
    stamp(repo, night=night_line(repo, record))
    record["filed"] = True
    save(at, record, shown=True)

def follow_night(repo, record, target):
    """Move main here, and the folder when it is on main, to target, which holds the night, when main here
    is where the night was built or at one of its commits on the way to target. Return why main here does
    not hold target, or ""."""
    here, why = rev(repo, "refs/heads/main"), "it is not on the way to it"
    if here != target and on(repo, record["base"], here) and on(repo, here, target):
        why = " ".join(follow(repo, target, here).stderr.split()) or "git did not move it"
    return "" if on(repo, target, "refs/heads/main") else why

def night_push(repo, record, at, guard=None):
    """Push the commit that records the night here to origin's main, under the record lock. When main moved
    there since, the night is built anew on it, its ideas numbered after origin's: as a join of the two, which
    main here still follows, while origin's main holds what the night was built on; else alone, so that
    nothing origin lacks goes there with it: a commit it took back, or one of main here not pushed. Nothing here changes before origin has it but the morning note,
    which says once that a push failed. result.json, at, names each commit before it is pushed or main here
    moves to it, and says pushed only once main here has followed where it can, so a stop anywhere leaves
    what the next pass finishes. guard(commit), before anything is saved or pushed, refuses the commit that
    would become origin's main. Return why origin lacks it, or ""."""
    commit, why, base, ideas = record["recorded"], "", record["recorded"], ()
    if origin(repo):
        fetched = git("fetch", "-q", "origin", "main", cwd=repo, timeout=NET)
        base = rev(repo, "refs/remotes/origin/main")
        if fetched.returncode and base:
            live = git("ls-remote", "--heads", "origin", "refs/heads/main", cwd=repo, timeout=NET)
            if live.returncode == 0 and not live.stdout.strip():
                base = ""
        # Origin has it when a push landed before its pass was stopped: as recorded, or as last built anew.
        landed = [one for one in (commit, record.get("pending")) if one and base and on(repo, one, base)]
        if landed:
            commit = landed[-1]
        else:
            kept = on(repo, record["base"], base)
            if anew := base and not (kept and on(repo, base, commit)):
                files, _, ideas = night_filing(repo, record)(base)
                commit = commit_files(
                    repo, base, files, f"Join main into the night of {record['date']}" if kept else
                    f"Night {record['date']}: {record['said']}", "the night", *([commit] if kept else []))
            if guard:
                guard(commit)
            prior = Path(at).read_bytes() if anew and guard else None
            if anew:
                record["pending"] = commit
                save(at, record)
            done = git("push", "-q", "origin", f"{commit}:refs/heads/main", cwd=repo, timeout=NET)
            why, base = (" ".join(done.stderr.split()), base) if done.returncode else ("", commit)
            if why and guard and git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main",
                                     cwd=repo, timeout=NET).returncode == 0 and (moved := rev(repo, "refs/remotes/origin/main")):
                try:  # main moved under the push: what it holds now may refuse, before the failure is noted
                    guard(moved)
                except Refused:
                    if prior is not None:  # the record as it was: the commit it named is on no origin
                        Path(f"{at}.tmp").write_bytes(prior)
                        os.replace(f"{at}.tmp", at)
                    raise
    if why:
        record["push"] = why
        note = blob(repo, record["recorded"], record["note"])
        if RECORDED_FIRST not in note:
            record["recorded"] = commit_files(repo, record["recorded"], {record["note"]: note + RECORDED_FIRST},
                                              f"Night {record['date']}: recorded here first", "the note")
        save(at, record)
        follow_night(repo, record, record["recorded"])
        return why
    follow_night(repo, record, base)
    for index, number in ideas:
        record["ideas"][index]["filed"] = number
    record.update(recorded=commit, pushed=True)
    save(at, record)
    return ""

class Guarded(Refused):
    """A caller's guard refused what a night push would put on origin's main: nothing was pushed."""

def push_nights(repo, guard=None):
    """Under the record lock, push what each night recorded here left unpushed, the oldest first, each filed
    whole before, unless a night is at work, which pushes its own. Return a sentence on each. guard(commit),
    raising Refused, stops them all before the commit that would become origin's main is pushed."""
    said = []
    for at, found in [] if held(repo / ".ceo" / "locks" / "night.lock") else unpushed(repo):
        try:
            if not found.get("filed"):  # cut while it recorded: filed whole first
                file_night(repo, found, at)
            why = night_push(repo, found, at, guard)
        except Guarded:
            raise
        except Refused as err:
            why = str(err)
        said.append(f"the night of {found.get('date')}: " + (f"not on origin yet: {why.rstrip('.')}" if why else
                    "pushed to origin" if origin(repo) else "on main here, with no origin to push to"))
    return said

def unpushed(repo):
    """(path, record) of each night recorded here and not on origin yet, the oldest first."""
    found = ((path, read_json(path)) for path in sorted((repo / ".ceo" / "night").glob("*/result.json")))
    return [(path, record) for path, record in found if record.get("recorded") and not record.get("pushed")]

def remote_main(repo, what):
    """(base, why, empty) for origin's main: freshly fetched SHA; ("", "", True) when origin is reachable with
    no main branch; or ("", why, False) on a fetch error, ("", why, None) when origin answered the probe after it
    all the same: it is in reach. Refuses when origin is unreachable and never fetched."""
    fetched = git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main", cwd=repo, timeout=NET)
    if fetched.returncode == 0:  # never FETCH_HEAD: a fetch of any other branch, at the same time, rewrites it
        return rev(repo, "refs/remotes/origin/main"), "", False
    live = git("ls-remote", "--heads", "origin", "refs/heads/main", cwd=repo, timeout=NET)
    if live.returncode == 0 and not live.stdout.strip():
        return "", "", True
    if live.returncode != 0 and not rev(repo, "refs/remotes/origin/main"):
        raise Refused(f"there is no main to record {what} on")
    return "", " ".join(fetched.stderr.split()) or "origin's main could not be fetched", False if live.returncode else None

def night_preview(repo, nights):
    """The commit push_nights() will establish on an empty origin, or "" when none can be pushed now."""
    if not nights or held(repo / ".ceo" / "locks" / "night.lock"):
        return ""
    first, here = nights[0][1], rev(repo, "refs/heads/main")
    commit, base = first.get("recorded"), first.get("base")
    if not first.get("filed") and not (
            here and (on(repo, commit, here) or base and on(repo, base, here) and on(repo, here, commit))):
        return here
    return commit or ""

def flush_nights(repo, what, change, base, empty):
    """Before pushing pending nights, check change on the fresh base (or the commit push_nights will establish on
    an empty origin). Return True if nothing is left to record, else push the pending nights and return False."""
    check = base or (night_preview(repo, unpushed(repo)) if empty else "")
    if not check:
        raise Refused(f"there is no main to record {what} on")
    # An empty origin takes its main from here: what main here already holds counts, though no night carries it yet.
    if change(check) is None or empty and (here := rev(repo, "refs/heads/main")) and change(here) is None:
        return True

    def guard(commit):  # what origin's main became since the fetch: checked on what the push would make it
        try:
            change(commit)
        except Refused as why:
            raise Guarded(str(why)) from why
    push_nights(repo, guard)  # what a night left goes first: nothing reaches origin's main before it
    return False

def build(repo, what, change, base=None):
    """(main here, base, the commit change(base) makes on base, its result), base being origin's main as
    fetched when there is an origin, else main here; None when change says nothing is left to record."""
    here = rev(repo, "refs/heads/main")
    if base is None:
        base, why, empty = remote_main(repo, what) if origin(repo) else (here, "", False)
        if not base and not empty and why:
            raise Refused(f"{what} is not saved: {why}")
    if not base:
        raise Refused(f"there is no main to record {what} on")
    made = change(base)
    return made and (here, base, commit_files(repo, base, made[0], made[1], what), made[2])

def night_filing(repo, record):
    """The change a night makes of a commit, base: its ideas not already in IDEAS.md added there, and its morning
    note. Its result: (index, number) of each idea added."""
    def change(base):
        files, ideas, text = {}, [], blob(repo, base, "IDEAS.md")
        for index, one in enumerate(record["ideas"]):
            if (one["idea"].casefold() in " ".join(text.split()).casefold()
                    or any(source in text for source in one["sources"])):
                continue  # filed by a night before, or the owner's own
            text, number = noted(text, f"From the night of {record['date']}, not the owner's words: "
                                       f"{one['idea']}\nSources: {' '.join(one['sources'])}")
            ideas.append((index, number))
        if ideas:
            files["IDEAS.md"] = text
        files[record["note"]] = morning(record, ideas, len(findings_in(blob(repo, base, DECLINED))))
        return files, f"Night {record['date']}: {record['said']}", ideas
    return change

def morning(record, ideas, declined):
    """The morning note of a night, which asks nothing: its findings, the most harmful first, and where each
    went; what it found that was declined before; what the project's own tests did; what it dropped; what it
    could not prove; the ideas it added; and, once a push of it failed, that it was recorded here first."""
    shown = lambda one: code(" ".join(one["command"].split())[:300])
    tests, filed = record["tests"], dict(ideas)
    own = tests and tests_finding(tests)
    lines = [f"# The night of {record['date']}", "",
             f"The night looked at `main` at {record['commit'][:12]} with {code(str(record['model']))}. Each "
             "finding whose command fails in a clean clone goes to the bug door, which reproduces and fixes it; "
             "nothing in this note asks you anything.", "",
             f"The model: {record['reason'] or record['summary'] or 'it said nothing'}.", "",
             *([f"The cleaner: {record['dream']}.", ""] if record.get("dream") else []),
             "## Findings, the most harmful first", ""]
    lines += [f"{rank}. {one['claim']} {shown(one)} {ended(one)} in a clean clone: " + (
        f"sent to the bug door: {one['sent']}." if one.get("sent") else f"still open as `{one['order']}`."
        if one.get("order") else f"not sent: {str(one.get('why')).rstrip('.')}; a later night sends it.")
        for rank, one in enumerate(record["findings"], 1)] or ["None."]
    again = record["declined"]
    lines += ["", "## Declined before, so dropped", "",
              f"`{DECLINED}` holds {declined} declined finding{'s' * (declined != 1)}; tonight's model proposed "
              f"{len(again) or 'none'} of them again{':' if again else '.'}",
              *(f"- {one['claim']} {shown(one)}" for one in again),
              "", "## The project's own tests, in a fresh clone of main", "",
              "No tests are named: `test_cmd` in ceo.toml, else `./gate.sh`." if not tests else
              f"{code(tests['command'])} passed." if not own else
              f"{code(tests['command'])} " + (f"ran past its {tests['bound']} s, a quarter of the night"
                                              if tests["exit"] is None else f"exited {tests['exit']}")
              + (": declined before." if any(alike(own, one) for one in again) else ": a finding, above."),
              "", "## Dropped: their commands did not fail in a clean clone", "",
              *(f"- {one['claim']} {shown(one)}: " + (one.get("why") or f"exits {one['exit']}")
                for one in record["dropped"]),
              *(["", "## Unproven: not kept, their replay did not end in time", "",
                 *(f"- {one['claim']} {shown(one)}: {one['why']}" for one in record["unproven"])]
                if record["unproven"] else []),
              "", "## Ideas from the outside world", ""]
    lines += [f"- Idea {filed[index]} in IDEAS.md: {one['idea']} Sources: {', '.join(one['sources'])}"
              for index, one in enumerate(record["ideas"]) if index in filed] or ["None new."]
    return "\n".join(lines) + "\n" + (RECORDED_FIRST if record.get("push") else "")

def night_line(repo, filing=None):
    """STATUS.md's line on the last night that filed its morning note, linking it, and why origin does not
    have it while it does not; "" before any. filing, the record of a night not marked filed yet, counts as
    filed: its line is on disk before its mark."""
    for path in sorted((repo / ".ceo" / "night").glob("*/result.json"), reverse=True):
        found = read_json(path)
        if filing and found.get("date") == filing["date"]:
            found = {**filing, "filed": True}
        if found.get("filed"):
            return (f"Job: the bug hunt of {found['date']}, {found['said'].replace('sent to the bug door', 'filed as bugs')}: [{found['note']}]({found['note']})"
                    + ("" if found.get("pushed", True) else "; not on origin yet"
                       + (f": {str(found['push']).rstrip('.')}" if found.get("push") else "")))
    return ""
