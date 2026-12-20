"""The scribe: the staff member named `scribe` (ceo_staff.py runs it and the tick starts it) words the book's lines, the
project's and each intent's, from the repository's records after a merge lands on main, each sentence citing the records
it was read from. A sentence the CEO said with `ceo.py say` stands until the records under it change and it is over an
hour old. The scribe is due only while main holds a merge it has not read, or to try again after a failed run."""
import json, os, re, time
import ceo_staff
from ceo_base import Refused, events, git, now, read_json, write_whole
from tools.score import utc

NAME, PROJECT = "scribe", "project"
FRESH, MERGES, EVENTS, GOAL = 3600, 20, 50, 1200  # a CEO's sentence stands an hour; the evidence's caps
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
NUMBERED = re.compile(r" \(#[0-9]+\)$")  # the door's merge subject: `<order title> (#<pr>)`

def merges(repo, main, read=None, limit=None):
    """main's first-parent merges after read, every one when read is none or no ancestor of main, newest first: each
    [commit, committer time in seconds, committer time in ISO 8601, subject]."""
    since = [f"^{read}"] if isinstance(read, str) and SHA.fullmatch(read) and not git(
        "merge-base", "--is-ancestor", read, main, cwd=repo).returncode else []
    got = git("log", "--no-show-signature", "--first-parent", "--merges", *(["-n", str(limit)] if limit else []),
              "--format=%H%x1f%ct%x1f%cI%x1f%s", main, *since, "--", cwd=repo, encoding="utf-8", errors="replace")
    found = [line.split("\x1f", 3) for line in got.stdout.split("\n")] if not got.returncode else []
    return [one for one in found if len(one) == 4 and one[1].isdecimal()]

def due(repo, record, times):
    """The scribe's (due time, grace), the cadence's times narrowed: with a merge on main since the main its record
    read, the later of them and that merge's time; with none, the cadence's after one or two failed runs, else None."""
    if not times:
        return None
    if found := merges(repo, ceo_staff.main_ref(repo), record.get("read")):
        return max(times[0], int(found[-1][1])), times[1]
    failures = record.get("failures")
    return times if type(failures) is int and failures in (1, 2) else None

def orders(repo, main):
    """{title: (path, text)} of main's orders/<name>.md by the title their first line holds, `# <title>`, the first in
    `git ls-tree` order kept; read in one `git cat-file --batch`."""
    listed = git("ls-tree", "-z", main, "--", "orders/", cwd=repo, text=False)
    entries = []
    for item in listed.stdout.split(b"\0") if not listed.returncode else ():
        head, _, path = item.partition(b"\t")
        name, head = os.fsdecode(path), head.split()
        if len(head) == 3 and head[1] == b"blob" and re.fullmatch(r"orders/[^/]+\.md", name):
            entries.append((name, head[2]))
    out = git("cat-file", "--batch", cwd=repo, text=False, input=b"".join(sha + b"\n" for _, sha in entries)).stdout
    found, at = {}, 0
    for name, sha in entries:
        if (end := out.find(b"\n", at)) < 0:
            break
        head, at = out[at:end].split(), end + 1
        if len(head) != 3 or head[1] != b"blob" or not head[2].isdigit():
            continue
        text, at = out[at:at + int(head[2])].decode("utf-8", "replace"), at + int(head[2]) + 1
        first = text.split("\n", 1)[0].rstrip("\r")
        if first.startswith("# "):
            found.setdefault(first[2:], (name, text))
    return found

def goal(text):
    """The order's text between its line `## Goal` and the next line starting `## `, stripped, at most GOAL long."""
    lines = [line.rstrip("\r") for line in text.split("\n")]
    if "## Goal" not in lines:
        return ""
    body = lines[lines.index("## Goal") + 1:]
    body = body[:next((n for n, line in enumerate(body) if line.startswith("## ")), len(body))]
    return "\n".join(body).strip()[:GOAL]

def ordered(subject, titled):
    """(path, text) of the order a merge subject names, or None."""
    return titled.get(NUMBERED.sub("", subject))

def serves(text, intent):
    """Whether an order's text holds a line `Serves:` naming intent."""
    pattern = re.compile(rf"Serves:\s*{re.escape(intent)}(?:\s|$)")
    return any(pattern.match(line) for line in text.split("\n"))

def newest(rows, line):
    """The newest say row of the book's rows for line, or None: the project's is one with no `line`."""
    want = None if line == PROJECT else line
    return next((row for row in reversed(rows) if "say" in row and row.get("line") == want), None)

def changed(repo, main, line, said, titled):
    """Whether line has changed since its sentence: the first row of the order's table that holds."""
    if said is None or git("merge-base", "--is-ancestor", said["main"], main, cwd=repo).returncode:
        return True
    if line == PROJECT:
        return bool(merges(repo, main, said["main"], 1))
    if any((found := ordered(one[3], titled)) and serves(found[1], line) for one in merges(repo, main, said["main"])):
        return True
    touched = git("rev-list", "--first-parent", "-n", "1", main, f"^{said['main']}", "--", line, cwd=repo)
    return bool(touched.stdout.strip())

def lines(repo, main, rows, intents, titled, at):
    """({line: its sentence, changed, protected}, {line: the say row read}) of the project and each intent, in order."""
    shown, read = {}, {}
    for line in (PROJECT, *intents):
        said = read[line] = newest(rows, line)
        moment = utc(said["at"]) if said else None
        protected = bool(said) and "by" not in said and (moment is None or at - moment.timestamp() < FRESH)
        shown[line] = {"text": said and said["say"], "by": said and said.get("by", "ceo"), "at": said and said["at"],
                       "changed": changed(repo, main, line, said, titled), "protected": protected}
    return shown, read

def evidence(repo, status, record, why, at):
    """(the evidence the scribe is told, {line: the say row read}, its record ids)."""
    from book import book_rows
    main, book = status["main"], status["book"]
    titled = orders(repo, main)
    merged = []
    for sha, _, when, subject in merges(repo, main, record.get("read"), MERGES):
        found = ordered(subject, titled)
        merged.append({"id": f"merge:{sha}", "at": when, "subject": subject, "order": found and {
            "id": f"order:{found[0]}", "path": found[0], "title": NUMBERED.sub("", subject), "goal": goal(found[1])}})
    end = utc(record.get("end"))
    rows = [row for row in events(repo)[0]
            if end is None or (moment := utc(row.get("time"))) and moment > end][-EVENTS:]
    happened = [{"id": f"event:{n}", **{key: row.get(key) for key in ("time", "event", "slug", "sentence")}}
                for n, row in enumerate(rows, 1)]
    intents = [{"id": f"intent:{one['intent']}",
                **{key: one.get(key) for key in ("intent", "title", "state", "merged", "planned")},
                "steps": [{key: step.get(key) for key in ("key", "text", "state")} for step in one["steps"]]}
               for one in book["intents"]]
    needs = [{"id": f"need:{one['id']}", **{key: one.get(key) for key in ("kind", "what", "intent")}}
             for one in book["needs"]]
    shown, read = lines(repo, main, book_rows(repo, main), [one["intent"] for one in book["intents"]], titled, at)
    ids = {one["id"] for one in (*merged, *happened, *intents, *needs)}
    ids |= {one["order"]["id"] for one in merged if one["order"]}
    return ({"why": why, "merges": merged, "events": happened, "intents": intents, "needs": needs, "lines": shown,
             "write": [line for line, one in shown.items() if one["changed"] and not one["protected"]]}, read, ids)

def kept(entries, write, ids):
    """The answer's entries kept, each {line, text, records}: an entry is dropped at the first row of the order's table
    that holds."""
    found = []
    for one in entries:
        if not (isinstance(one, dict) and isinstance(one.get("line"), str) and isinstance(one.get("text"), str)
                and isinstance(one.get("records"), list)):
            continue
        text = one["text"].strip()
        if one["line"] not in write or any(other["line"] == one["line"] for other in found):
            continue
        if (not 10 <= len(text) <= 300 or text.splitlines() != [text] or text.startswith("-")
                or re.search("[\ud800-\udfff]", text)):
            continue
        if any(char.isdigit() for char in text) or "%" in text or re.search(r"\bpercent\b", text, re.I):
            continue
        if not one["records"] or any(not isinstance(record, str) or record not in ids for record in one["records"]):
            continue
        found.append({"line": one["line"], "text": text, "records": list(dict.fromkeys(one["records"]))})
    return found

def write(repo, main, entries, read, keep):
    """The kept sentences appended to book.jsonl on main in one commit, each only while its line's newest sentence is
    still the one the evidence read, so a `ceo.py say` that landed meanwhile stands; how many were written."""
    from book import book_rows, book_text
    from ceo_records import record_on_main
    def change(base):
        if not (seen := git("merge-base", main, base, cwd=repo).stdout.strip()):
            raise Refused("the main the scribe read shares no commit with the main it is written on")
        old = book_text(repo, base)
        rows = book_rows(repo, base, old)
        new = [json.dumps({"say": one["text"], **({"line": one["line"]} if one["line"] != PROJECT else {}), "by": NAME,
                           "records": one["records"], "at": now(), "main": seen}, ensure_ascii=False)
               for one in entries if newest(rows, one["line"]) == read[one["line"]]]
        if not new:
            return None
        return ({"book.jsonl": old + "\n" * (old[-1:] not in ("", "\n")) + "".join(f"{row}\n" for row in new)},
                "The book: scribe", len(new))
    return record_on_main(repo, "the scribe's sentences", change, keep=keep) or 0

def run(repo, told, fields, brief, why, timeout, keep):
    """The scribe's run between its start and its row: read main and its records, tell its command the evidence when a
    line is to be written, and write the sentences its answer holds that are kept; (exit, result, artifact, failed)."""
    import board
    from ceo_decisions import last_object
    from ceo_draft import stream_result
    from ceo_findings import routine_text
    path = repo / ".ceo" / "staff" / f"{NAME}.json"
    status = board.status_file(repo, NAME)
    main, record = status["main"], read_json(path)
    write_whole(path, ceo_staff.dumps({**record, "read": main}, indent=2) + "\n")
    found, read, ids = evidence(repo, status, record, why, time.time())
    if not found["write"]:
        return 0, "no line to word: none has changed since its sentence", None, False
    text = routine_text(repo, main, "routines/scribe.md", {})
    text += "\n" * (not text.endswith("\n")) + (f"\n{brief}" if brief is not None else "")
    text += "\n\n## Evidence\n\n" + ceo_staff.dumps(found, indent=1)
    code, result, _ = ceo_staff.work(repo, told, NAME, fields, text.encode("utf-8", "surrogateescape"), timeout, keep)
    if code != 0:
        said = result if code is None else f"its command exited {code}" + (f": {result}" if result else "")
        return code, said[:ceo_staff.RESULT_CAP], None, True
    raw = (repo / ".ceo" / "staff" / f"{NAME}.log").read_bytes()
    end = stream_result(raw)
    answer = end["result"] if isinstance(end.get("result"), str) else raw.decode("utf-8", "replace")
    try:
        answer = json.loads(last_object(answer))
    except (Refused, ValueError, RecursionError):
        answer = None
    if not (isinstance(answer, dict) and isinstance(answer.get("sentences"), list)):
        return code, "its answer holds no list of sentences: nothing was written", None, True
    try:
        written = write(repo, main, kept(answer["sentences"], found["write"], ids), read, keep[:1])
    except (Refused, OSError) as err:
        return code, " ".join(f"its sentences were not saved: {err}".split())[:ceo_staff.RESULT_CAP], None, True
    dropped = len(answer["sentences"]) - written
    return code, f"{written} sentence{'s' * (written != 1)} written, {dropped} dropped", None, False
