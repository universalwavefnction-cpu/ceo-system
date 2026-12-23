"""Which intent line each order serves: Map line keys, the `Serves:` header, lineage inheritance and the declared word."""
import shlex
from ceo_base import Path, Refused, blob, git, json, os, re, read_json, slugify, toplevel
BUG_ORDER = re.compile(r"\d+-bug-(\d+)-(reproduce|fix)")  # the slugs of the orders the bug door files
JOIN_CAP, JOIN_ORDER = 3, re.compile(r"orders/[0-9]+-join-[0-9a-f]{7}\.md")  # at most three conflict joins per order
ROUND, REPLACES = re.compile(r"^ROUND:[ \t]*(\d+)[ \t]*\r?$", re.M), re.compile(r"^REPLACES:[ \t]*(orders/\S+\.md)[ \t]*\r?$", re.M)
def is_join(path, text): return bool(JOIN_ORDER.fullmatch(path) and (found := REPLACES.search(text.split("\n## ", 1)[0])) and found[1] != path)
def join_count(orders, members): return sum(is_join(p, orders[p]["text"]) for p in members if p in orders)
def family_joins(files, path):  # conflict joins in path's order family (connected by order number or REPLACES) in files
    from ceo_orders import FILED, order_families
    orders = {p: {"replaces": m[1] if (m := REPLACES.search(t.split("\n## ", 1)[0])) else "", "round": 1, "cut": False} for p, t in files.items() if FILED.fullmatch(p)}
    return sum(is_join(p, files[p]) for p in order_families(orders).get(path, {}).get("members", {path}) if p in files)
def ended_on_origin(repo, upstream, theirs):
    """The orders origin's main (upstream, in families theirs) ends whatever a folder with local changes shows: it runs
    orders from origin and lags it. A round merged there ends the family, a join or the kernel's fix round (titled as
    routines/fix.md titles it) filed there ends the runs before it, and a cut there ends a kernel revision or bug-door move."""
    revised = {row["revises"] for row in upstream.values() if row["revises"]
               and re.match(r"# .+, revised: its last review's findings fixed$", row["text"], re.M)}
    for path, family in theirs.items():
        latest, slug = family["latest"], slugify(Path(path).stem)
        ended = latest != path and (re.search(r"-join-[0-9a-f]{7}\.md$", latest) or re.match(
            r"# .*: round [0-9]+, its review's findings fixed$", upstream[latest]["text"], re.M))
        if family["complete"] or ended or upstream[path]["cut"] and (
                path in revised or read_json(repo / ".ceo" / "runs" / slug / "result.json").get("moved")):
            yield path
def base_order(orders, path):  # last non-join order along path's REPLACES chain (joins spend no round, legacy included)
    seen, cur = set(), path
    while cur in orders and cur not in seen:
        seen.add(cur); row = orders[cur]; text = row["text"] if isinstance(row, dict) else row
        nxt = row["replaces"] if isinstance(row, dict) else (m[1] if (m := REPLACES.search(text.split("\n## ", 1)[0])) else "")
        if not is_join(cur, text) or not nxt or nxt not in orders or nxt in seen: return cur
        cur = nxt
    return path
MAP_BLOCK = re.compile(r"^## Map[^\S\n]*\r?$(.*?)(?=^## |\Z)", re.M | re.S)
WORDS_BLOCK = re.compile(r"^## His words[^\S\n]*\r?$(.*?)(?=^## |\Z)", re.M | re.S)
PLAN_NAME, KEY_TEXT, MAP_WORD = re.compile(r"plans/[^/\s]+\.md"), r"[a-z][a-z0-9-]{0,23}", "Map"
PIECE_KEY = re.compile(rf"^  - (\S.*?) +#({KEY_TEXT})[ \t\r]*$")
WISH_KEYS = re.compile(rf'^- "(.+)"((?:[ \t]+#{KEY_TEXT})+)$')
WISH_OUT, WISH_BARE = re.compile(r'^- "(.+)"[ \t]+—[ \t]+left out:(.*)$'), re.compile(r'^- "(.+)"$')
UNANSWERED = re.compile(r"^- `intents/[^`]+\.md` unanswered wish: ", re.M)
SERVES_LINE = re.compile(rf"^Serves: (?:(intents/[a-z0-9][a-z0-9-]*\.md) (?:#({KEY_TEXT})(?: (finishes|part))?|(on top))|(on top))$")
def bug_of(orders, path):
    """BUG_ORDER's match for path or the bug its REPLACES/Revises chain leads back to in orders; None when none."""
    seen = set()
    while path not in seen:
        seen.add(path)
        if named := BUG_ORDER.fullmatch(Path(path).stem): return named
        path = orders.get(path, {}).get("replaces") or orders.get(path, {}).get("revises", "")
    return None
PROOF_KEY = re.compile(rf"^- (\S.*?) +#({KEY_TEXT})[ \t\r]*$")
def map_entry(line, keyed=True):  # an unkeyed Map's proof line keeps its words whole, a trailing #key too
    hit = PROOF_KEY.fullmatch(line) if keyed and not PLAN_NAME.fullmatch(line[2:].partition(" — ")[0].strip()) else None
    raw, key = (hit[1], hit[2]) if hit and not PLAN_NAME.fullmatch(hit[1].partition(" — ")[0].strip()) else (line[2:], "")
    return [*(part.strip() for part in raw.partition(" — ")[::2]), [], [], key]
def intent_texts(repo, tree_files=None):
    if tree_files is None:
        return {f"intents/{p.name}": p.read_text(encoding="utf-8", errors="replace") for p in (repo / "intents").glob("*.md") if p.is_file()}
    return {p: (raw or b"").decode("utf-8", errors="replace") for p, raw in tree_files.items() if re.fullmatch(r"intents/[^/]+\.md", p)}
def no_try(text):
    """Whether `## Map` holds the line `Try: none`: a repair with nothing in it for the owner to open."""
    return bool((drawn := MAP_BLOCK.search(text)) and re.search(r"^Try:[ \t]*none[ \t]*\r?$", drawn[1], re.M | re.I))
def map_plans(text):
    drawn, found = MAP_BLOCK.search(text), []
    for chunk in re.split(r"^### ", drawn[1] if drawn else "", flags=re.M)[1:]:
        current = None
        for line in chunk.split("\n")[1:]:
            if line.startswith("- "):
                current = [] if PLAN_NAME.fullmatch(name := line[2:].partition(" — ")[0].strip()) else None
                if current is not None: found.append((name, current))
            elif current is not None and re.fullmatch(r"  - \S.*", line.rstrip("\r")):
                hit = PIECE_KEY.fullmatch(line)
                current.append((hit[1].strip() if hit else line[4:].strip(), hit[2] if hit else ""))
    return found
def all_map_keys(text, steps_only=False):
    """{key: count} of every key in text's keyed `## Map` (step lines and stage proof lines); {} when unkeyed.
    With steps_only, only step keys are returned, each with its count across the whole `## Map`."""
    steps = [key for _, pieces in map_plans(text) for _, key in pieces if key]
    if not steps: return {}
    drawn = MAP_BLOCK.search(text)
    keys = steps + [k for chunk in re.split(r"^### ", drawn[1] if drawn else "", flags=re.M)[1:]
                    for line in chunk.split("\n")[1:] if line.startswith("- ") and (k := map_entry(line)[4])]
    return {key: keys.count(key) for key in dict.fromkeys(steps if steps_only else keys)}
def map_keys(text): return all_map_keys(text, steps_only=True)
def his_words(text):
    """Non-blank lines of `## His words` below `## Map`, in order; [] when absent."""
    drawn = MAP_BLOCK.search(text)
    found = WORDS_BLOCK.search(text, drawn.end()) if drawn else None
    return [line for raw in (found[1].split("\n") if found else ()) if (line := raw.rstrip("\r").strip())]
def wishes_of(lines, steps):
    """Each line of `## His words`, in order, answered against steps: {said, answered, answer}."""
    by_key, counts, out = {s["key"]: s for s in steps}, [s["key"] for s in steps], []
    for line in lines or ():
        if (hit := WISH_KEYS.fullmatch(line)) and hit[1].strip():
            keys = list(dict.fromkeys(hit[2].split()))
            bad = [f"{k} is held more than once" if counts.count(k) > 1 else f"{k} is not a step" if k not in by_key else f"{k} was dropped"
                   for k in keys if counts.count(k) != 1 or by_key[k]["state"] == "dropped"]
            ans = "; ".join(bad) if bad else "; ".join(
                f"built: {s['text']} ({'its proof passed' if s.get('proven') else 'no proof of it ran'})" if s["state"] == "built" else f"not built yet: {s['text']}"
                for k in keys for s in [by_key[k]])
            out.append({"said": hit[1], "answered": not bad, "answer": ans})
        elif (hit := WISH_OUT.fullmatch(line)) and hit[1].strip():
            why = hit[2].strip()
            ok = any(c.isalpha() or c.isdecimal() for c in why)
            out.append({"said": hit[1], "answered": ok, "answer": f"left out: {why}" if ok else "no reason given"})
        elif (hit := WISH_BARE.fullmatch(line)) and hit[1].strip():
            out.append({"said": hit[1], "answered": False, "answer": "no step or reason"})
        else:
            out.append({"said": line, "answered": False, "answer": "no step or reason"})
    return out
def unanswered(wishes):
    """Each of wishes with no answer as a row of a built intent's `unproven`: his words; what is missing stays in `wishes` and STATUS.md."""
    return [dict(key="", line=w["said"], state="unanswered", mover="ceo", said="") for w in wishes if not w["answered"]]
def unanswered_line(path, wish): return f"- `{path}` unanswered wish: {wish['said']} — {wish['answer']}"
def stamp_wishes(repo, lines):
    """Put unanswered lines of `## His words` under Held in STATUS.md, or clear old ones once answered."""
    from ceo_tick import stamp
    path = repo / "STATUS.md"
    if lines or path.exists() and UNANSWERED.search(path.read_text(encoding="utf-8", errors="replace")):
        stamp(repo, list(reversed(lines)), anew=UNANSWERED)
def lineage(orders, path):
    """path, then each older order its REPLACES/Revises chain continues, its root last."""
    chain = [path]
    while (older := orders.get(path, {}).get("replaces") or orders.get(path, {}).get("revises", "")) in orders and older not in chain:
        chain.append(path := older)
    return chain
def lineage_root(orders, path): return lineage(orders, path)[-1]
def serves_lines(text): return [line.rstrip() for line in text.split("\n## ", 1)[0].split("\n") if line.startswith("Serves:")]
def root_serves(root, text, keys):
    if hit := BUG_ORDER.fullmatch(slugify(Path(root).stem)): return {"serves": "bug fix", "bug": int(hit[1])}
    found = serves_lines(text)
    if len(found) > 1: return {"serves": None, "why": "its header holds `Serves:` twice"}
    if not found: return {"serves": None, "why": "it names no intent line: neither it nor the order it continues holds a `Serves:` line"}
    if not (hit := SERVES_LINE.fullmatch(found[0])):
        return {"serves": None, "why": "its `Serves:` line is not `intents/<name>.md #<key>`, `intents/<name>.md on top` or `on top`"}
    intent, key = hit[1], hit[2]
    if intent and intent not in keys: return {"serves": None, "why": f"it serves `{intent}`, which main does not hold"}
    if not key: return {"serves": "on top", "intent": intent}
    if not (count := keys[intent].get(key, 0)): return {"serves": None, "why": f"it serves `#{key}`, which no line of `{intent}`'s {MAP_WORD} holds"}
    return {"serves": "line", "intent": intent, "line": f"#{key}", **({"ends": hit[3]} if hit[3] else {}),  # its word, when it says one
            **({"why": f"it serves `#{key}`, which `{intent}`'s {MAP_WORD} holds on {count} lines"} if count > 1 else {})}  # it cannot start, yet its step keeps it
def one_command(text):
    """text, stripped, when it is one shell command on one line; else ""."""
    return said if (said := text.strip()).splitlines() == [said] and not re.search("[\0\ud800-\udfff]", said) else ""
def proof_command(words):
    """The one proof command in words (one string or CLI arguments); refuses a hand-given result or malformed command."""
    if isinstance(words, str): words = [words]
    if words and words[0].split()[:1] in (["passed"], ["failed"]):
        raise Refused("a result is never given by hand: name the command that proves it, and the kernel runs it")
    if len(words) != 1 or not (command := one_command(words[0])):
        raise Refused("a proof is one shell command on one line, given as one argument")
    return command
def proof_line(text):
    """The command of an order header's one `Proof:` line; "" without one, None for one given twice or that is no command."""
    found = [line[6:] for line in text.split("\n## ", 1)[0].split("\n") if line.startswith("Proof:")]
    return (len(found) == 1 and one_command(found[0]) or None) if found else ""
def own_line(text):
    """SERVES_LINE's match for a header's one `Serves:` line; None when it holds none, two or another form."""
    return SERVES_LINE.fullmatch(lines[0]) if len(lines := serves_lines(text)) == 1 else None
def word_giver(orders, path, said):
    """The first order of path's lineage to say a word: its root, else, when that root never ran, the oldest
    later order whose own `Serves:` line names the same step (said's) and says a word; "" when none."""
    *later, root = lineage(orders, path)
    if (hit := own_line(orders[root]["text"])) and hit[3]: return root
    if said.get("serves") != "line" or any(orders[root].get(k) for k in ("merged", "complete", "state")): return ""
    return next((p for p in reversed(later) if (hit := own_line(orders[p]["text"])) and hit[3]
                 and (hit[1], f"#{hit[2]}") == (said["intent"], said["line"])), "")
def serves_of(orders, intents):
    keys, roots = {path: map_keys(text) for path, text in intents.items()}, {}
    answers = {path: dict(roots.setdefault(r := lineage_root(orders, path), root_serves(r, orders[r]["text"], keys))) for path in sorted(orders)}
    for path, answer in answers.items():
        if answer["serves"] == "line" and not answer.get("ends") and (giver := word_giver(orders, path, answer)):
            answer["ends"] = own_line(orders[giver]["text"])[3]
        if answer.get("ends") == "finishes" and (proof := next(filter(None, (proof_line(orders[p]["text"]) for p in lineage(orders, path))), "")):
            answer["proof"] = proof  # its own, else the newest its lineage states
    gone = {(ip, f"#{key}") for ip, text in intents.items() for _, pieces in map_plans(text) for words, key in pieces if key and len(words) > 4 and words[:2] == words[-2:] == "~~"}
    for answer in (a for a in answers.values() if (a.get("intent"), a.get("line")) in gone): answer["dropped"] = True  # a step the Map gave up
    return {"in_force": any(keys.values()), "orders": answers}
def word_refusal(served, path, orders):
    """Why the order at path says a word about its step that cannot be true, from serves_of's served and orders' merged; "" when none."""
    said, root = served["orders"][path], lineage_root(orders, path)
    own = (hit := own_line(orders[path]["text"])) and hit[3]
    if path != root and said.get("ends") and own and own != said["ends"]:  # a round or revision takes its first's word
        giver = word_giver(orders, path, said)
        return (f"it says `{own}` where `{giver}`, {'the first' if giver == root else 'an'} order it continues, says `{said['ends']}`: `{said['ends']}` stands, "
                f"so end its `Serves:` line in `{said['ends']}` or no word, or cut it and file a new order that says `{own}`")
    if said.get("serves") != "line" or said.get("ends") == "part":
        return "its header holds `Proof:`, which only an order that finishes a step may: take the line out" if proof_line(orders[path]["text"]) else ""
    if not said.get("ends"): return f"it serves `{said['line']}` of `{said['intent']}` and says neither `finishes` nor `part`: give the word with `ceo.py serves --declare {root}=finishes|part`"
    if said.get("dropped"): return f"it finishes `{said['line']}`, which `{said['intent']}`'s {MAP_WORD} marks dropped"
    if said.get("proof"):
        try: proof_command(said["proof"])
        except Refused as why: return str(why)
    built = sorted(r for p in orders if orders[p].get("merged") and (r := lineage_root(orders, p)) != root and {**served["orders"][p], "proof": ""} == {**said, "proof": ""})  # the same step, finished
    return f"it finishes `{said['line']}`, which `{built[0]}` built already: file it as `part`, or cut it" if built and not any(
        orders[p].get("merged") for p in orders if lineage_root(orders, p) == root) else ""
def start_refusal(served, path, orders):
    """Why the order at path can never start by its `Serves:` line, once a Map holds keys; "" when it can."""
    return (served["orders"][path].get("why") or word_refusal(served, path, orders)) if served["in_force"] else ""
def serves_cli(repo=None):
    from ceo_tick import open_intents, order_snapshot, source_orders
    repo = repo or toplevel()
    if not (tip := open_intents(repo)[0]): return {"in_force": False, "orders": {}}
    return serves_of(order_snapshot(repo, tip, c := {}, False), intent_texts(repo, source_orders(repo, tip, c, "intents")))
def declare_cli(repo, pairs):
    """`ceo.py serves --declare <order>=finishes|part`: the word each order's lineage root's `Serves:` line ends in, given once,
    in one commit on main; the paths it changed. Every pair is checked before anything is written."""
    from ceo_tick import order_snapshot, record_on_main, source_orders
    def change(base):
        orders, writes = order_snapshot(repo, base, c := {}, False), {}
        intents = intent_texts(repo, source_orders(repo, base, c, "intents"))
        keys = {p: map_keys(text) for p, text in intents.items()}
        for pair in pairs:
            path, _, word = pair.rpartition("=")
            if path not in orders or word not in ("finishes", "part"):
                raise Refused(f"--declare `{pair}` is not <order>=finishes or <order>=part of a filed order")
            root = lineage_root(orders, path)  # its bytes as filed: a blob read as text would turn CRLF into LF
            said = root_serves(root, text := writes.get(root) or (source_orders(repo, base, c)[root] or b"").decode("utf-8", "surrogateescape"), keys)
            if said.get("ends"): raise Refused(f"`{root}` already says `{said['ends']}`: an order's meaning is given once")
            if said["serves"] == "line" and said.get("why"): raise Refused(f"`{root}` cannot say so: {said['why']}")
            if said["serves"] != "line": raise Refused(f"`{root}` serves no intent line, so it neither finishes one nor is a part of one")
            writes[root] = re.sub(r"^(Serves:.*?)([^\S\n]*)$", rf"\1 {word}\2", text, count=1, flags=re.M)  # nothing else moves
        served = serves_of(stood := {p: dict(row, text=writes.get(p, row["text"])) for p, row in orders.items()}, intents)  # a receipt read as merged
        if why := next((f"`{r}` cannot say so: {w}" for r in sorted(writes) if (w := word_refusal(served, r, stood))), ""): raise Refused(why)
        return writes, "Declare what each order does to the intent line it serves", sorted(writes)
    return record_on_main(repo, "the declared words", change)
def proof_cli(repo, intent, key, words, timeout, due=False):
    """`ceo.py proof <intent> <#key> <command>`: run the one command that proves a step or a proof line of an open keyed intent on a
    clean copy of main, one at a time, and record in `<intent>.proof` there what it did: 0 when it passed, else 1. A due proof of a
    step whose key other Map lines hold too runs nothing: its failed row, `shared`, stands only while they do."""
    import board
    from ceo_ruling import ran
    from ceo_tick import now, record_on_main, recording, remote_main
    from ceo_trial import moved
    refused = ""
    try: command = proof_command(words)
    except Refused as why:
        if not (due and len(words) == 1 and (command := one_command(words[0]))): raise
        refused = " ".join(str(why).split())[:300]
    def check(base):
        entries = set(os.fsdecode(git("ls-tree", "-rz", "--name-only", base, "--", "intents", cwd=repo, text=False).stdout).split("\0"))
        if not re.fullmatch(r"intents/[^/]+\.md", intent) or intent not in entries: raise Refused(f"{intent} is not on main")
        if f"{intent[:-3]}.closed" in entries: raise Refused(f"{intent} is already closed")
        if not (keys := all_map_keys(text := blob(repo, base, intent))): raise Refused(f"{intent} is not keyed")
        if (hit := re.fullmatch(rf"#({KEY_TEXT})", key)) and keys.get(hit[1]) == 1: return ""
        why = f"{key} is not a key held once in {intent}'s {MAP_WORD}"
        if due and hit and hit[1] in map_keys(text): return why
        raise Refused(why)
    with recording(repo, ".ceo/trials/proof.lock"):
        main, why, _ = remote_main(repo)
        if why or not main: raise Refused(f"main cannot be read: {why or 'it holds no commit'}")
        if (shared := check(main)) or refused:
            code, said = 1, shared or refused
        else:
            code, _, out = ran(repo, main, command, "proof", timeout)
            said = next((" ".join(line.split()) for line in reversed(out.splitlines()) if line.strip() and not line.startswith("== ceo ")), "it printed nothing")
            said = (f"it ran past its {timeout} s: " * (code is None) + said)[:300]
        row = {"at": now(), "key": key, "result": "failed" if code != 0 else "passed", "proof": command, "main": main, **({"said": said} if code != 0 else {}), **({"shared": True} if shared else {})}
        def change(base):
            if check(base) != shared: raise Refused(f"{intent}'s {MAP_WORD} changed while the proof of {key} ran")
            old = blob(repo, base, path := f"{intent[:-3]}.proof")
            last = [one for one in board.keyed_proof(repo, base, {path}, intent, lambda key: ()) if (one["key"], one["proof"]) == (key, command) and not one.get("shared")][:1]
            if code != 0 and not due and last and last[0]["result"] == "failed" and not moved(repo, last[0]["main"], main): return None  # by hand again: it stands recorded
            return {path: old + "\n" * (old[-1:] not in ("", "\n")) + json.dumps(row, ensure_ascii=False) + "\n"}, f"Record {intent} {key} {row['result']}", True
        record_on_main(repo, f"the proof of {intent}", change)
    print(f"ceo: recorded {intent} {key} {row['result']} at {row['at']} on {main}" + f": {said}" * (code != 0) + ".", flush=True)
    return int(code != 0)
def fence_next(fence, line):
    if not fence: return "```" if line.startswith("```") else "~" * (len(line) - len(line.lstrip("~"))) if line.startswith("~~~") else ""
    if fence == "```": return "" if line.startswith("```") else fence
    return "" if len(s := line.rstrip(" \t\r\n")) >= len(fence) and set(s) == {"~"} else fence
def worker_entry(lines):
    """The one entry of an order's '## Worker' lines: a nonblank line, in backticks or not, or one command whose line breaks
    all fall inside its quotes, kept as written; "" for none, None for more than one."""
    found = [i for i, line in enumerate(lines) if line.strip().strip("`")]
    if len(found) < 2: return lines[found[0]].strip().strip("`") if found else ""
    span = lines[found[0]:found[-1] + 1]
    for end in range(1, len(span) + 1):  # each break must leave a quote open; the whole must close them all
        try: shlex.split("\n".join(span[:end]))
        except ValueError: continue
        return "\n".join(span).strip().strip("`") if end == len(span) else None
    return None
def order_title(text):
    """The first '# ' line outside a code fence, else "": the one reading of an order's title."""
    fence = ""
    for line in text.splitlines():
        if (nxt := fence_next(fence, line)) != fence: fence = nxt  # ignore '#' inside code fences
        elif not fence and re.match(r"# \S", line): return line[2:].strip()
    return ""
def own_members(orders, family, path):
    """Members of family representing path's own work; equals family['members'] unless distinct round-1 orders collide."""
    members = family["members"]
    firsts = [p for p in members if orders[p]["round"] == 1 and not orders[p]["replaces"]]
    if len(firsts) < 2: return members
    comp, stack = set(), [path]
    while stack:
        if (cur := stack.pop()) in comp or cur not in members: continue
        comp.add(cur)
        if (rep := orders[cur].get("replaces")) in members: stack.append(rep)
        stack.extend(p for p in members if orders[p].get("replaces") == cur and p not in comp)
    ran = [f for f in firsts if any(orders[f].get(k) for k in ("merged", "complete", "state", "started", "phase"))]  # a cut alone ran nothing
    if len(ran) == 1 and ran[0] in comp: comp |= {p for p in members if orders[p]["round"] > 1 and not orders[p]["replaces"]}
    return comp
def own_latest(orders, members):
    """Latest round among members, by the same topological (REPLACES, round, path) order as order_families()."""
    pending, latest = set(members), ""
    while pending:
        ready = [p for p in pending if orders[p].get("replaces") not in pending]
        latest = min(ready or pending, key=lambda p: (orders[p]["round"], p))
        pending.remove(latest)
    return latest
def own_family(orders, family, path):
    """family as path's own work sees it: narrowed to own_members when distinct round-1 orders share its number."""
    own = own_members(orders, family, path)
    if own == family["members"]: return family
    return family_of(orders, own)
def family_of(orders, members):
    """The family of members, as order_families() and own_family() both make it: its latest round, landed, finished."""
    latest = own_latest(orders, members)
    complete = any(orders[p].get("merged") or orders[p].get("complete") for p in members)
    pending = any((orders[p].get("reviewed") or orders[p].get("held")) and not orders[p]["cut"] for p in members)
    return dict(members=members, latest=latest, complete=complete, finished=bool(complete or orders[latest]["cut"] and not pending))
def plan_states(orders, families):
    """Per-order (merged, cut, phases, started, latests, clash) for decide_plans, isolating colliding namesakes."""
    merged, cut, phases, started, latests, clash = {}, {}, {}, {}, {}, {}
    ran = lambda paths: any(orders[p].get(k) for p in paths for k in ("merged", "complete", "cut", "state", "started", "phase"))
    for path, family in families.items():
        mine = own_family(orders, family, path)
        own, latest, finished = mine["members"], mine["latest"], mine["finished"]
        firsts = sorted(p for p in family["members"] if orders[p]["round"] == 1 and not orders[p]["replaces"])
        if mine is not family and (own_first := next((p for p in firsts if p in own), None)) and (
                latest != family["latest"] or family["finished"] or ran(family["members"] - own)) and not ran(own):
            clash[latest] = f"it shares number {Path(own_first).name.split('-', 1)[0]} with " + ", ".join(f"`{p}`" for p in firsts if p != own_first)
        latests[path], merged[path] = latest, mine["complete"]
        cut[path] = orders[latest]["cut"] and finished and not any(orders[p].get("merged") or orders[p].get("complete") for p in own if p != latest)
        phases[path] = "" if mine["complete"] else next((orders[p]["phase"] for p in sorted(own) if orders[p]["phase"]), "")
        started[path] = finished or orders[latest]["started"] or orders[latest]["cut"]
    return merged, cut, phases, started, latests, clash
