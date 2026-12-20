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
PLAN_NAME, KEY_TEXT, MAP_WORD = re.compile(r"plans/[^/\s]+\.md"), r"[a-z][a-z0-9-]{0,23}", "Map"
PIECE_KEY = re.compile(rf"^  - (\S.*?) +#({KEY_TEXT})[ \t\r]*$")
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
def map_keys(text):
    keys = [key for _, pieces in map_plans(text) for _, key in pieces if key]
    return {key: keys.count(key) for key in dict.fromkeys(keys)}
def lineage_root(orders, path):
    seen = {path}
    while (older := orders.get(path, {}).get("replaces") or orders.get(path, {}).get("revises", "")) in orders and older not in seen:
        seen.add(older); path = older
    return path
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
    if count > 1: return {"serves": None, "why": f"it serves `#{key}`, which `{intent}`'s {MAP_WORD} holds on {count} lines"}
    return {"serves": "line", "intent": intent, "line": f"#{key}", **({"ends": hit[3]} if hit[3] else {})}  # its word, when it says one
def serves_of(orders, intents):
    keys, roots = {path: map_keys(text) for path, text in intents.items()}, {}
    answers = {path: dict(roots.setdefault(r := lineage_root(orders, path), root_serves(r, orders[r]["text"], keys))) for path in sorted(orders)}
    gone = {(ip, f"#{key}") for ip, text in intents.items() for _, pieces in map_plans(text) for words, key in pieces if key and len(words) > 4 and words[:2] == words[-2:] == "~~"}
    for answer in (a for a in answers.values() if (a.get("intent"), a.get("line")) in gone): answer["dropped"] = True  # a step the Map gave up
    return {"in_force": any(keys.values()), "orders": answers}
def word_refusal(served, path, orders):
    """Why the order at path says a word about its step that cannot be true, from serves_of's served and orders' merged; "" when none."""
    said, root = served["orders"][path], lineage_root(orders, path)
    own = (hit := len(lines := serves_lines(orders[path]["text"])) == 1 and SERVES_LINE.fullmatch(lines[0])) and hit[3]
    if path != root and said.get("ends") and own and own != said["ends"]:  # a round or revision takes its first's word
        return (f"it says `{own}` where `{root}`, the first order it continues, says `{said['ends']}`: `{said['ends']}` stands, "
                f"so end its `Serves:` line in `{said['ends']}` or no word, or cut it and file a new order that says `{own}`")
    if said.get("serves") != "line" or said.get("ends") == "part": return ""
    if not said.get("ends"): return f"it serves `{said['line']}` of `{said['intent']}` and says neither `finishes` nor `part`: end its `Serves:` line with the one it is"
    if said.get("dropped"): return f"it finishes `{said['line']}`, which `{said['intent']}`'s {MAP_WORD} marks dropped"
    built = sorted(r for p in orders if orders[p].get("merged") and (r := lineage_root(orders, p)) != root and served["orders"][r] == said)  # the same step, finished
    return f"it finishes `{said['line']}`, which `{built[0]}` built already: file it as `part`, or cut it" if built and not any(
        orders[p].get("merged") for p in orders if lineage_root(orders, p) == root) else ""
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
            if said["serves"] != "line": raise Refused(f"`{root}` serves no intent line, so it neither finishes one nor is a part of one")
            writes[root] = re.sub(r"^(Serves:.*?)([^\S\n]*)$", rf"\1 {word}\2", text, count=1, flags=re.M)  # nothing else moves
        served = serves_of(stood := {p: dict(row, text=writes.get(p, row["text"])) for p, row in orders.items()}, intents)  # a receipt read as merged
        if why := next((f"`{r}` cannot say so: {w}" for r in sorted(writes) if (w := word_refusal(served, r, stood))), ""): raise Refused(why)
        return writes, "Declare what each order does to the intent line it serves", sorted(writes)
    return record_on_main(repo, "the declared words", change)
def proof_cli(repo, intent, key, result, words):
    from ceo_tick import now, record_on_main, stages
    if result not in ("passed", "failed"): raise Refused("the proof result must be passed or failed")
    try: (how := " ".join(words)).encode("utf-8")
    except UnicodeEncodeError: raise Refused("the proof words are not valid UTF-8") from None
    if not how.strip() or len(how) > 300 or how.splitlines() != [how]: raise Refused("the proof words must be one line of 1 to 300 characters")
    def change(base):
        entries = set(os.fsdecode(git("ls-tree", "-rz", "--name-only", base, "--", "intents", cwd=repo, text=False).stdout).split("\0"))
        if not re.fullmatch(r"intents/[^/]+\.md", intent) or intent not in entries: raise Refused(f"{intent} is not on main")
        if f"{intent[:-3]}.closed" in entries: raise Refused(f"{intent} is already closed")
        parsed = stages(blob(repo, base, intent))
        if not (pieces := [k for _, n in parsed for _, _, _, ks, _ in n for k in ks if k]): raise Refused(f"{intent} is not keyed")
        proofs = [pk for _, n in parsed for name, *_, pk in n if not PLAN_NAME.fullmatch(name) and pk]
        if not (hit := re.fullmatch(rf"#({KEY_TEXT})", key)) or hit[1] not in proofs or (pieces + proofs).count(hit[1]) != 1:
            raise Refused(f"{key} is not a proof key held once in {intent}'s {MAP_WORD}")
        path, old, at = f"{intent[:-3]}.proof", blob(repo, base, f"{intent[:-3]}.proof"), now()
        row = json.dumps({"at": at, "key": key, "result": result, "proof": how, "main": base}, ensure_ascii=False)
        return {path: old + ("\n" if old and not old.endswith("\n") else "") + row + "\n"}, f"Record {intent} {key} {result}", f"{intent} {key} {result} at {at} on {base}"
    return record_on_main(repo, f"the proof of {intent}", change)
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
