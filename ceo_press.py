"""What a member with an `act` prepares waits for the owner as one piece of book.jsonl: the file, one sentence on what a press does and
to whom or where, and the act, a command run on that file. `ceo.py press <key> yes|no|back [-- <line>]` takes his answer, signed on his
Mac (tools/reach.py press): a yes runs the act once, on the bytes he saw; back runs the member again, and the piece waits for its new version.
What a trade of the kernel's own (TRADES) prepares is read first, against main as it stood before the run: what may not wait fails the run."""
import hashlib, json, os, re, secrets, shlex, subprocess, sys, tempfile, time, unicodedata
import book, ceo_staff
from ceo_base import Path, Refused, blob, claim, git, home, now
SEEN, UNSURE = ("staff", "file", "what", "act", "uses", "bytes", "once"), "it is not known whether its act was done"  # SEEN: what a key stands for
WHOLE = 1000  # characters of a sentence he can read before he presses
NEXT, ENDED = {"waiting": ("yes", "no"), "yes": ("no", "done", "failed")}, ("done", "failed", "no")  # each state's next ones on main
SPOKEN, OTHERS = re.compile(r"(?:artifact|press): \S.*"), re.compile(r"(?!press: \S).*")  # lines that are no result; all but `press:`
RULE = (" What you prepare waits for the owner's press: name its one file so, and print one line `press: <what a press does, and to "
        "whom or where>`. Only his press runs the act on that file: never do the act yourself, in any way. The act: `{}`.")
TRADES, APPROVE = ("routines/publisher.md", FINDER := "routines/client-finder.md"), "echo approved:"  # the briefs of the kernel's own trades; their act: it says where the approved copy is
QUIET = re.compile(r"(?!(?:artifact|press): \S).*")  # all lines but those that name what a run prepared
FORM = re.compile(r"For:[ \t]*(\S.*)\nSource:[ \t]*(\S.*)\nAsked:[ \t]*(\S.*)\n(?:Why:[ \t]*(\S.*)\n)?[ \t]*\n((?s:.*))")  # what a file opens with, a lead's also with Why:, and the post
WEB, FIRST = re.compile(r"(?i:https?)://[\w-]+(?:\.[\w-]+)+(?::\d+)?(?:[/?#]\S*)?"), 300  # one page's address; characters of a lead's first line
MARKS = re.compile(r"(?m)^[ \t]*[-=]{3,}[ \t]*$|^(?:[ \t]*(?:>|(?:#{1,6}|[-+*]|\d{1,2}[.)])(?=[ \t])))+|(?<!\w)[*_`]+(?=\S)|(?<=\S)[*_`]+(?!\w)")  # Markdown's, no words
STARTS = re.compile(r"[\s>]*(?:#{1,6}|[-+*]|\d{1,2}[.)])\s")  # a line that goes on from no other: a heading or the item of a list
ENDS = re.compile(r"(?!\W*(?:[Ee]\.g|[Ii]\.e|[Тт]\.е|[MD]rs?|Ms)\.$).*[.!?…][^\w,;:]*")  # a word a sentence may end with: "ms.", not "e.g." or "Ms."
def verify(key, answer, line, signature):
    """Refuse an answer the key of $CEO_HOME/press.pub did not sign, and every answer while there is no such key."""
    pub, text = home() / "press.pub", f"{key}\n{answer}\n{line}\n".encode("utf-8", "surrogateescape")
    try:
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "signature").write_bytes(signature)
            Path(folder, "allowed").write_text("owner {} {}\n".format(*pub.read_text(encoding="utf-8").split()), encoding="utf-8")
            checked = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", "allowed", "-I", "owner", "-n", "ceo-press", "-s", "signature"],
                                     cwd=folder, input=text, capture_output=True)
    except (OSError, ValueError, IndexError) as err: raise Refused(f"no answer can be checked by {pub}: {err}") from None
    if checked.returncode: raise Refused(f"the answer is not signed by the key of {pub}")
def words(act):  # an act's words, () when it is no command
    try: return shlex.split(act) if isinstance(act, str) and "\0" not in act else ()
    except ValueError: return ()
def digest(data): return hashlib.sha256(data).hexdigest()
def key_of(row):  # the digest of all he is shown and all a press compares: none of it can change under his answer
    return digest(json.dumps([row[name] for name in SEEN]).encode())
def taken(repo, fields):
    """A member's act as it stands now: its words, and the digest of each file of the project they name, as `x` or `--opt=x`."""
    named = [part for word in words(fields.get("act")) for part in (word, word.partition("=")[2]) if part and os.path.isfile(path := repo / part)
             and os.access(path, os.R_OK) and repo in (*Path(os.path.abspath(path)).parents, *Path(os.path.realpath(path)).parents)]
    return {"act": fields.get("act"), "uses": "\n".join(f"{digest((repo / name).read_bytes())} {name}" for name in named)}
def prepared(repo, row, act, back):
    """[the row of the piece the run of row prepared]: its file, by one spelling; its last `press:` line, whole; its act as taken before
    the run; else []. A sentence too long to show him whole makes no piece, and row's result says so."""
    if not act["act"] or row["exit"] != 0 or not row["artifact"] or not os.access(file := repo / row["artifact"], os.R_OK): return []
    what = ceo_staff.result_of((repo / ".ceo" / "staff" / f"{row['staff']}.log").read_bytes(), repo, OTHERS, None)[0].removeprefix("press: ")
    if len(what) > WHOLE:
        row["result"] = f"no piece waits: its press sentence has {len(what)} characters, at most {WHOLE}; {row['result']}"[:ceo_staff.RESULT_CAP]
        return []
    one = {"staff": row["staff"], "file": os.path.relpath(os.path.realpath(file), os.path.realpath(repo)), "what": what, **act, "bytes": digest(file.read_bytes()), "once": secrets.token_hex(16)}
    return [{"piece": key_of(one), **one, **({"back": back["piece"]} if back else {})}] if what else []
def trade(fields): return os.path.normpath(str(fields.get("brief"))) in TRADES  # whether a member works by a trade of the kernel's own
def bare(text): return " ".join(MARKS.sub("", text).split())
def his(text, post):
    """The first words of post that are not his, "" when none: post is read as runs of words that stand so in text, each beginning and ending where a
    sentence may. A stop is one always, a line's end is one unless a small letter goes on: where it is not clear it passes, for he reads it before he presses."""
    lines, said, own, ends, upto = text.splitlines(), bare(post).split(), [], {0}, 0
    for line, after in zip(lines, [*lines[1:], ""]):
        for word in bare(line).split():
            own.append(word)
            if ENDS.fullmatch(word): ends.add(len(own))
        if STARTS.match(after) or line.lstrip("> \t").startswith("#") or not bare(after)[:1].islower(): ends.add(len(own))
    here = ends  # where in his words the next word of post may stand
    for n, word in enumerate(said, 1):
        here = {at + 1 for at in here if own[at:at + 1] == [word]}
        if here & ends: here, upto = here | ends, n
    return " ".join(said[upto:][:12])
def flat(text): return " ".join(unicodedata.normalize("NFC", text.casefold()).split())  # one spelling, whatever its letters: STRASSE is Straße
def names(text, *what):  # whether text holds each of what as it stands, no part of a longer word or path
    return all(re.search(rf"(?<![\w./-])(?:\./)?{re.escape(flat(one))}(?![\w/-]|\.\w)", flat(text), re.I) for one in what)
def checked(repo, row, act, back, main, fields):
    """`prepared` for a trade: what may not wait for him makes no piece, and row a failed run whose result says why."""
    made = prepared(repo, row, act, back)
    if row["exit"] != 0 or not (why := unfit(repo, row, made, back, main, os.path.normpath(fields["brief"]) == FINDER)): return made
    row.update(exit=1, result=ceo_staff.one_line(f"not taken: {why}"), artifact=None)
    return []
def unfit(repo, row, made, back, main, lead):
    """Why what a run prepared, a lead or else a post, may not wait for him, main being the commit it stood at before the run; None when
    it may, or on a quiet day. That a page of the web was opened, or says what the lead says, is not known here."""
    if not made:
        spoke = ceo_staff.result_of((repo / ".ceo" / "staff" / f"{row['staff']}.log").read_bytes(), repo, QUIET, None)[0]
        return spoke and (row["result"] if row["result"].startswith("no piece waits") else "it names no file that is there to read, or has no `press:` line")
    file, what, key = made[0]["file"], made[0]["what"], back and back["piece"]
    data = (repo / file).read_bytes()
    form = FORM.fullmatch(data.decode("utf-8", "replace").replace("\r\n", "\n"))
    if (not form or digest(data) != made[0]["bytes"] or not bare(form[5]) or lead != (form[4] is not None)
            or lead and not (bare(form[1]) and bare(form[4]))):
        return (f"{file} does not open with the lines For:, Source:" + (", Asked: and Why:, then a blank line and the first line to them" if lead else
                " and Asked:, then a blank line and the post"))
    whom, source, asked = (form[n].strip() for n in (1, 2, 3))
    if not names(what, whom, source): return f"its `press:` line does not name {whom} and {source}"
    again = lambda old: names(bare(old["what"]), bare(whom)) if lead else names(old["what"], whom, source)  # somebody comes once, from whatever page
    if any(old["file"] == file or again(old) for had in (fold(blob(repo, main, "book.jsonl")), latest(repo))
           for one, old in had.items() if one != key and not (lead and old["state"] == "failed")):
        return f"{whom if lead else f'a post for {whom} from {source}'}, or another piece in {file}, was prepared before"
    text = blob(repo, main, source) if os.path.normpath(source) == source else ""
    if not text and not (lead and WEB.fullmatch(source)): return f"main holds no text {source}" + ", and it is no web address" * lead
    word = max(re.findall(r"[^\W_]+", bare(asked)), key=len, default="")[:60]  # a wish may stand anywhere on main, with marks between any two letters
    how, seek = ("-hIE", "[*_`]*".join(word)) if lead else ("-hIF", source)
    said = git("grep", how, "--no-line-number", "--no-column", "--no-color", "-e", seek, main, "--",
               cwd=repo, encoding="utf-8", errors="surrogateescape").stdout
    if lead:
        if not bare(asked) or bare(asked) not in map(bare, said.split("\n")): return f"no whole line of main says: {asked}"
        fits = len(first := form[5].strip()) <= FIRST and len(first.splitlines()) == 1
        return None if fits else f"its first line to them is not one line of at most {FIRST} characters"
    if not bare(asked) or bare(asked) not in map(bare, [*text.splitlines(), *(line for line in said.splitlines() if names(line, source))]):
        return f"main does not say of {source}: {asked}"
    odd = his(text + "\n\n" + re.sub(r"\[([^][]*)\]\([^()\s]*\)", r"\1", text), form[5])  # a link may go, its words stay
    return f"{source} does not say: {odd}" if odd else None
def before(repo, held):  # {file: its bytes} of the pieces a run that fails must leave as they are, as it starts
    return {one["file"]: file.read_bytes() for one in held if (file := repo / one["file"]).is_file()}
def put_back(repo, was):
    """Undo what a run that failed did to those files, under the same lock: what a run that worked wrote stays, with a new piece or without."""
    for name, data in was.items():
        try: (file := repo / name).is_file() and file.read_bytes() == data or file.write_bytes(data)
        except OSError as why: print(ceo_staff.said_safe(f"ceo: {name} is not as it was before the run that failed: {why}"), file=sys.stderr)
def fold(text):
    """{key: row} of the pieces in book.jsonl's text, each with its `state` there and what it `said`, the last to change last. A newer piece
    takes the place of its member's that still wait and hold the same file, and of the one sent back; a row written again opens nothing."""
    found, seen = {}, set()
    for row in book.json_rows(text):
        if all(isinstance(row.get(k), str) for k in SEEN) and (key := key_of(row)) == row.get("piece") and key not in seen:
            seen.add(key)
            for old in [k for k, one in found.items() if one["state"] == "waiting" and one["staff"] == row["staff"] and (
                    one["file"] == row["file"] or k == row.get("back"))]: del found[old]
            found[key] = {**row, "state": "waiting", "said": ""}
        elif isinstance(key := row.get("pressed"), str) and key in found and row.get("state") in NEXT.get(was := found[key]["state"], ()):
            found[key] = {**found.pop(key), "state": row["state"], "said": str(row.get("said", UNSURE if was == "yes" else ""))}
    return found
def latest(repo): return fold(blob(repo, ceo_staff.main_ref(repo), "book.jsonl"))
def pieces(repo, main):
    """Each piece of main's book, a yes with no outcome under way while its lock is held, else not known."""
    found = fold(blob(repo, main, "book.jsonl") if main else "")
    for key, one in found.items():
        if one["state"] == "yes":  # with its lock free main is read again, since a press records the outcome before it lets go
            one["state"] = "under way" if ceo_staff.working(repo, f"press-{key}") or latest(repo).get(key, one)["state"] in ("done", "failed") else "not known"
    return list(found.values())
def shown(found, name):
    """What `ceo.py staff --json` lists of name's pieces: those not ended, then the last that ended."""
    mine = [{"key": one["piece"], **{k: one[k] for k in ("file", "what", "act", "bytes", "state", "said")}} for one in found if one["staff"] == name]
    return [one for one in mine if one["state"] not in ENDED] + [one for one in mine if one["state"] in ENDED][-1:]
def show(repo, key):
    """`ceo.py press --show <key>`: one piece of main's book as JSON, whether its member is still on the staff or not."""
    if not re.fullmatch("[0-9a-f]{64}", key): raise Refused("a key is 64 hex digits")
    one = next((one for one in pieces(repo, ceo_staff.main_ref(repo)) if one["piece"] == key), None)
    if not one: return print(ceo_staff.dumps({"state": "gone"})) or 0
    away = one["state"] == "waiting" and one["staff"] not in ceo_staff.project_members(repo)
    row = {"key": one["piece"], "name": one["staff"], **{k: one[k] for k in ("file", "what", "act", "bytes", "state", "said")}, **({"away": True} if away else {})}
    return print(ceo_staff.dumps(row)) or 0
def needs(repo, main):
    """The book's needs of kind press: each piece that waits for him, and each not known, which only his no puts away."""
    return [dict(id=one["piece"], kind="press", what="Not known whether this was done: " * (one["state"] == "not known") + one["what"],
                 intent=None, at=one["at"]) for one in pieces(repo, main) if one["state"] in ("waiting", "not known")]
def standing(found, key, state):
    """The piece of key while it still takes state; else refused."""
    if key not in found: raise Refused("no piece waits under this key: a newer one took its place, or there was none")
    if state in NEXT.get(was := found[key]["state"], ()): return found[key]
    raise Refused(f"{UNSURE}, so it is never run again: only a no puts it away" if was == "yes" else f"it is answered already: {was}")
def same(repo, one, copy):
    """Refuse a yes once the file's bytes, kept in copy, or its act are no longer what he saw."""
    if digest(copy.read_bytes()) != one["bytes"]: raise Refused(f"{one['file']} changed after it was prepared")
    new = taken(repo, ceo_staff.project_members(repo).get(one["staff"], {}))
    odd = {file.partition(" ")[2] for file in {*one["uses"].splitlines()} ^ {*new["uses"].splitlines()}} or {"its command"}
    if {**one, **new} != one: raise Refused(f"the act is another one than he saw, so it is not run: {', '.join(sorted(odd))} changed "
                                       "(a file the act writes itself, a log, is not named in its command)")
def record(repo, one, row, lock):
    """Add to the book on main what became of a piece, while it still takes it; else refused."""
    book.add_rows(repo, "the press", lambda base, old: standing(fold(old), one["piece"], row["state"]) and (
        [{"pressed": one["piece"], **row, "at": now(), "main": base}], f"The book: press {one['staff']}", True), (lock,))
def press(repo, told, key, answer, line, signature, timeout):
    """`ceo.py press`: the owner's signed answer to one piece, refused or taken once; the exit, 1 when what it ran failed or was stopped."""
    if not re.fullmatch("[0-9a-f]{64}", key) or line.splitlines() not in ([], [line]) or len(line) > 300 or answer == "back" and not line.strip():
        raise Refused("a key is 64 hex digits, and a line, which back needs, one line of at most 300 characters")
    verify(key, answer, line, signature)
    while (lock := claim((folder := repo / ".ceo" / "staff") / f"press-{key}.lock")) is None:  # a reader lets go in a moment, a press does not
        if ceo_staff.working(repo, f"press-{key}"): raise Refused("it is under way: another press of it has not ended")
        time.sleep(0.02)
    try:
        one = standing(latest(repo), key, "yes" if answer == "back" else answer)
        file, copy = repo / one["file"], repo / ".ceo" / "press" / key / Path(one["file"]).name  # the act is given copy: no change of file reaches it
        if answer == "back":
            note = f"# The owner sends back what you prepared\n\n{one['file']}: {one['what']}\n\n"
            code = ceo_staff.run(repo, told + note.encode("utf-8", "backslashreplace"), one["staff"], [line], timeout, one)
            if not code and key in latest(repo): print("ceo: no new version came: the piece sent back still waits, its file as this run left it", file=sys.stderr)
            return code
        if answer == "yes":
            try: copy.parent.mkdir(parents=True, exist_ok=True), copy.write_bytes(file.read_bytes()), same(repo, one, copy)
            except OSError as err: raise Refused(f"{one['file']} changed after it was prepared: {err}") from None
        record(repo, one, {"state": answer, "line": line}, lock)  # on main before the act starts: one that dies is never run again
        code, said = 0, f"{one['file']} is put away"
        if answer == "yes":
            try:
                same(repo, one, copy)  # asked again: recording his yes took its time
                code, said, *_ = ceo_staff.work(repo, b"", f"press-{key}", {}, b"", timeout, (lock,), [*words(one["act"]), str(copy)])
            except (Refused, OSError) as why: code, said = 1, str(why)
            answer = "not known" if code is None or code < 0 else "failed" if code else "done"
            try: answer == "not known" or record(repo, one, {"state": answer, "said": said}, lock)
            except (Refused, OSError) as why: print(ceo_staff.said_safe(f"ceo: how the act ended is not in the book: {why}."), file=sys.stderr)
        return print(ceo_staff.said_safe(f"ceo: {one['staff']}: {answer}: {said}")) or int(code != 0)
    finally: os.close(lock)
