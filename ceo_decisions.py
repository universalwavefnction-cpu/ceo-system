from ceo_release import *  # A stall's CEO answer, a pure file transformation, and its asynchronous process boundary.
import ceo_guard, ceo_movers, ceo_pen, ceo_ruling, ceo_trial
from ceo_ruling import PROBE_ERROR, brief, records, round_cap  # a drafted done-when broken, not failing; what the decider is told
DECISIONS, REVISION_CAP = ("round", "revise", "cut", "ask", "wait", "merge"), 3
def revision_count(files, path):
    """Prior revisions in path's family, walking REPLACES chains and stepping across Revises headers."""
    count, seen, cur, revises = 0, set(), path, ""
    while cur in files and cur not in seen:
        seen.add(cur)
        revises = revises or header(files[cur], "Revises")
        cur = header(files[cur], "REPLACES")
        if revises and (cur not in files or cur in seen):  # this chain's end: on to the order it revised
            count, cur, revises = count + 1, revises, ""
    return count
LINEAGE = re.compile(r"^(?:ORDER|ROUND|REPLACES|Revises):[^\n]*\n?", re.M)  # the header lines the kernel writes itself
JOURNAL = {0x85: "\\u0085", 0x2028: "\\u2028", 0x2029: "\\u2029"}  # breaks str.splitlines() sees: escaped, one entry one line
def journal(text, entry, keep=200):
    """The journal with entry appended, its oldest entries dropped past keep lines: Git history holds them, and a
    project's line ceiling never measures a record that only grows (bug 242)."""
    lines = (text.rstrip() + "\n- " + json.dumps(entry, ensure_ascii=False).translate(JOURNAL) + "\n").splitlines(True)
    while len(lines) > keep and (old := next(i for i, line in enumerate(lines) if line.startswith("- "))) < len(lines) - 1:
        del lines[old]
    return "".join(lines)
class APIError(Exception):
    """No CEO answer yet; leave the stop pending rather than asking the owner."""
def entries(text, report=None, replay=None):
    history, at, done = [], 0, 0  # Lines are str.splitlines()'s, yet an entry may span U+2028-like breaks in its strings.
    for number, piece in enumerate(text.splitlines(True), 1):
        start, at, line = at, at + len(piece), (piece.splitlines() or [""])[0]
        if start < done or not line.startswith('- '): continue
        try:
            try:
                entry = json.loads(line[2:])
            except ValueError as why:
                try: entry, end = json.JSONDecoder().raw_decode(text, start + len(line) - len(line[2:].lstrip(" \t")))
                except ValueError: raise why from None
                if end <= start + len(line) or {"\n", "\r"} & set(text[start:end]) or (text[end:].splitlines() or [""])[0].strip(" \t"): raise why
                done = end
            if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) and entry[k]
                                                     for k in ("id", "order", "decision", "reason")):
                raise ValueError("expected a decision object with id, order, decision and reason")
            if entry["decision"] not in (*DECISIONS, "file"): raise ValueError("unknown decision")  # file: a woken CEO's, on an idle intent
            if entry["decision"] == "merge":
                if not isinstance(entry.get("head"), str) or not entry["head"].strip(): raise ValueError("merge needs a head")
                accepted(entry.get("accepts"))
            if entry["decision"] == "ask" and not (isinstance(entry.get("question"), str) and entry["question"].strip()):
                raise ValueError("ask needs a question")
            if entry["decision"] == "wait": datetime.fromisoformat(entry["time"])
            # Check the nesting and encoding used when the brief quotes this journal.
            json.dumps({"decisions.md": [entry]}, ensure_ascii=False).encode("utf-8")
            if replay: replay(entry)
            history.append(entry)
        except Exception as why:  # One bad journal line must not stop the others.
            if report: report(f"decisions.md:{number}: skipped decision: {type(why).__name__}: {why}")
    return history
def last_object(text):
    decoder, found, pos = json.JSONDecoder(), None, 0
    while (pos := text.find("{", pos)) >= 0:
        try:
            found, pos = decoder.raw_decode(text, pos)
        except ValueError:
            pos += 1
    if found is None: raise Refused("CEO answer refused: no JSON object on stdout")
    return json.dumps(found, ensure_ascii=False)
def accepted(items):
    """The claims a merge explicitly accepts, compared with whitespace collapsed."""
    if not isinstance(items, list) or any(not isinstance(one, dict) or any(
            not isinstance(one.get(key), str) or not one[key].strip() for key in ("claim", "why")) for one in items):
        raise ValueError("merge needs accepts, each with a claim and why")
    return {" ".join(one["claim"].split()) for one in items}
def merge_head(answer, records):
    """Validate the stopped run from supplied records only; return the commit it may land."""
    result, review, lock = (records.get(name, {}) for name in ("result.json", "review.json", "lock.json"))
    if (result.get("state") != "done" or type(result.get("done_when_exit")) is not int
            or result["done_when_exit"] != 0 or not isinstance(result.get("head"), str) or not result["head"].strip()
            or type(result.get("pr")) is not int or result["pr"] < 1
            or any(result.get(key) for key in ("merged", "cleared"))):
        raise Refused("merge needs a done run whose done-when passed, with a head and pull request")
    if not isinstance(lock.get("done_when"), str) or not lock["done_when"].strip():
        raise Refused("merge needs the run's saved done-when")
    if review.get("commit") != result["head"]: raise Refused("merge needs a review of the run's head")
    claims = {" ".join(one["claim"].split()) for one in review.get("findings", []) if one.get("counts")}
    if accepted(answer.get("accepts")) != claims: raise Refused("merge accepts must name exactly every counting finding")
    return result["head"]
def unbuilt(records):
    """Whether the stopped run's worker refused its order as written wrong before it built anything: that round is not spent.
    A run resumed from a kept branch began at work an earlier worker built, so its head at its base proves nothing."""
    result, lock = (records or {}).get("result.json", {}), (records or {}).get("lock.json", {})
    return bool(result.get("state") == "failed" and str(result.get("reason")).startswith(WRITTEN_WRONG)
                and result.get("head") and result["head"] == lock.get("base")
                and not result.get("resumed_from") and not lock.get("resumed_from"))
def startable(repo, base, writes):
    """Refuse a drafted order the scheduler would never start by its `Serves:` line, in the scheduler's own words (bug 268)."""
    drafted = {p: dict(text=t, replaces=header(t, "REPLACES"), revises=header(t, "Revises")) for p, t in writes.items() if t and FILED.fullmatch(p)}
    if not drafted: return
    orders = {**order_snapshot(repo, base, cache := {}, False), **drafted}
    served = serves_of(orders, intent_texts(repo, source_orders(repo, base, cache, "intents")))
    if why := next(filter(None, (start_refusal(served, p, orders) for p in drafted)), ""): raise Refused(why)
def transform(raw, files, stall, cap, at, records=None, check=None):
    """Return the applied answer and tracked writes; malformed or forbidden answers become asks, or a spell's file."""
    key, path, idle, unfiled = identity(stall), f"orders/{stall['slug']}.md", stall.get("state") == "idle", stall.get("state") == "unfiled"
    filing, more = idle or unfiled, {}  # more: what this kind of decision adds to its entry
    history = entries(files.get("decisions.md", ""))
    if old := next((one for one in history if one.get("id") == key), None):
        return old, {}
    writes = {}
    try:
        answer = json.loads(raw)
        if not isinstance(answer, dict) or answer.get("decision") not in DECISIONS and not filing:
            raise Refused("DECISION.json has no valid decision")
        decision, reason = "file" if filing else answer["decision"], answer.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise Refused("DECISION.json needs a reason")
        reason = " ".join(reason.split())
        if unfiled:
            path, filed, writes = ceo_ruling.unfiled_writes(answer, files, stall, reason)
            more = {"filed": filed} if filed else {}
        elif idle and (text := answer.get("order")):  # filed alone
            path = f"orders/{next_number(files):03d}-{slugify(parse_order(text)[0])[:60].rstrip('-') or 'order'}.md"
            writes[path] = text
        if decision in ("round", "merge") and str((records or {}).get("review.json", {}).get("reason")).endswith(SPLIT_IT):
            raise Refused("a run refused for its size is cut, or revised smaller under a new number")
        question = answer.get("question", "")
        if decision == "ask" and (not isinstance(question, str) or not question.strip()):
            raise Refused("DECISION.json needs one question")
        if decision == "ask" and asks_owner(dict(decision=key, question=question, reason=reason)):
            ceo_movers.refuse_ask(records, Refused, files, path, stall)
            ceo_asks.refuse(answer, records, stall, Refused)
        current = "" if filing else files[path]
        if decision == "merge":
            more = {"head": merge_head(answer, records or {}), "accepts": answer["accepts"]}
        if decision == "wait" and any(one["decision"] == "wait" and one["order"] == path
                and stall["last_progress"] <= datetime.fromisoformat(one["time"]).timestamp() for one in history):
            raise Refused("a second wait on the same stop is refused; decide with `round`, `revise`, `cut`, or `merge`")
        if decision in ("round", "revise"):
            text = answer.get("order")
            if not isinstance(text, str):
                raise Refused("DECISION.json needs the whole order text")
            title, gate = parse_order(text)[:2]
            # JSON decoded the order once: refuse extra escaping; the drafter corrects the shell text.
            try:
                before = re.split(r"(\\+)", parse_order(current)[1])
            except Refused:
                before = []
            after = re.split(r"(\\+)", gate)
            if before != after and len(before) == len(after) and all(drafted == prior or i % 2 and drafted == prior * 2
                    for i, (prior, drafted) in enumerate(zip(before, after))):
                raise Refused("the done-when only doubles the current order's backslashes; preserve its shell escaping")
            family, ancestor = set(), path
            while ancestor:
                if ancestor in family or ancestor not in files:
                    raise Refused("the order's REPLACES chain cannot be read")
                family.add(ancestor)
                ancestor = header(files[ancestor], "REPLACES")
            number = int(Path(path).name.split("-", 1)[0])
            spared = unbuilt(records)  # its correction takes the refused round's number, and a file name beside it
            round_ = int(header(files[base_order(files, path)], "ROUND", "1")) + (not spared)
            if decision == "round":
                if (joins := family_joins(files, path)) > JOIN_CAP:
                    raise Refused(f"join {joins} exceeds `join_cap` {JOIN_CAP}; revise or cut")
                if not spared:  # a spared correction never takes a later number: nothing was built to spend it
                    round_ = max(round_, int(header(text, "ROUND", str(round_)).split()[0]))
                if type(cap) is not int or cap < 1 or round_ > cap:
                    raise Refused(f"`ROUND: {round_}` exceeds `round_cap` {cap}; revise or cut")
                target, tries = f"orders/{number:03d}-round-{round_}.md", 1
                while spared and target in files:
                    tries += 1
                    target = f"orders/{number:03d}-round-{round_}-try-{tries}.md"
                lineage = f"REPLACES: {path}"
            else:
                if revision_count(files, path) >= REVISION_CAP:
                    raise Refused(f"a 4th revised order exceeds the cap of {REVISION_CAP}; only `cut` is accepted")
                wait_for = answer.get("after")
                if LINEAGE.sub("", text).split() == LINEAGE.sub("", current).split() and not ceo_movers.repointed(files, family, wait_for):
                    raise Refused("a revised order must change the order it revises")
                number = next_number(files)
                target = f"orders/{number:03d}-{slugify(title)[:60].rstrip('-') or 'revision'}.md"
                round_, lineage = 1, f"Revises: {path}"
                writes.update(revise_plans(files, family, target, number, wait_for))
            if target in files and decision == "round":  # the round it asks for is filed: recorded, never asked
                reason = f"{target} is already filed: {reason}"
            elif target in files:
                raise Refused(f"{target} already exists")
            else:
                head, body = text.split("\n## ", 1)
                writes[target] = f"{LINEAGE.sub('', head).rstrip()}\n\nORDER: {number:03d}\nROUND: {round_}\n{lineage}\n\n## {body}"
                parse_order(writes[target])
        if decision in ("cut", "revise"):
            writes[str(Path(path).with_suffix(".cut"))] = reason + "\n"
        if check: check(writes)
    except (ValueError, TypeError, KeyError, AttributeError, Refused) as why:
        decision, reason, question, writes, answer, more = "file" if filing else "ask", f"{REFUSED}: {why}", f"How should this stop proceed: {why}?", {}, {}, {}
    entry = dict(id=key, time=at, order=path, stop=stall, decision=decision, reason=reason, **more)
    if decision == "ask":
        entry.update(question=question, **ceo_asks.kept(answer, records))
    writes["decisions.md"] = journal(files.get("decisions.md", ""), entry)
    writes.update(dict.fromkeys(p for p in files if p.startswith("drafts/dropped/")))  # old archives leave (bug 242)
    return entry, writes
def superseded(repo, stall, source):
    """The stopped order cut, or a recorded family start, or a word of the owner's the ruling did not read, after this
    stop; edits of orders or plans alone are not progress. For a failed-proof wake, the intent ended, main moved() from
    the commit that failed, or a later `.proof` run passed or replaced the failure."""
    if (gone := ceo_trial.proof_superseded(repo, stall, source)) is not None: return gone
    orders, path = {**order_snapshot(repo), **order_snapshot(repo, source)}, f"orders/{stall['slug']}.md"
    if stall.get("state") == "unfiled": return ceo_ruling.unfiled_superseded(repo, stall, source, orders)
    if orders.get(path, {}).get("cut"):
        return True  # a cut ends its work: no round, revision or question follows it
    family = own_families(orders).get(path, {})  # its own rounds: a namesake's start is no progress on this work
    slugs = {stall["slug"], *(slugify(Path(path).stem) for path in family.get("members", []))}
    starts = [*ceo_ruling.unheard(repo, stall), *(one.get("time") for one in events(repo)[0] if one.get("event") == "started" and one.get("slug") in slugs),
              *(read_json(repo / ".ceo" / path).get("started") for slug in slugs
                for path in (f"locks/{slug}.json", f"runs/{slug}/result.json"))]
    for started in starts:
        with contextlib.suppress(ValueError, TypeError):
            if datetime.fromisoformat(started).timestamp() > stall["last_progress"]:
                return True
    return False
def checked(repo, base, files, stall, raw, timeout, again=False):
    """The ruling raw on base's files: its entry and writes, a refused ask's when the check of the order it drafts refuses
    it (ceo_ruling.verdict, which takes timeout and again), both empty once the stop is superseded."""
    cap, at = round_cap(repo), now("microseconds")
    entry, writes = transform(raw, files, stall, cap, at, records(repo, stall), lambda drafted: startable(repo, base, drafted))
    if writes and superseded(repo, stall, base):
        return {}, {}  # Committed decisions still replay; stale answers only get a local receipt.
    order = next((text for name, text in writes.items() if name.startswith("orders/") and name.endswith(".md")), None)
    if order is not None and entry["decision"] in ("round", "revise") and (  # never for a replayed decision or a filed round
            why := ceo_ruling.verdict(repo, stall, raw, base, writes, order, timeout, again)):
        refused = json.dumps(dict(decision="ask", reason=f"{REFUSED}: {why}", question=f"How should this stop proceed: {why}?"))
        return transform(refused, files, stall, cap, at)
    return entry, writes
def snapshot(repo, base):
    # NUL-delimited bytes preserve names that Git otherwise quotes or text mode changes.
    paths = os.fsdecode(subprocess.run(["git", "ls-tree", "-rz", "--name-only", base, "--", "orders", "drafts/orders", "drafts/dropped", "plans", "intents", "CEO.md", "LESSONS.md", "decisions.md"], cwd=repo, capture_output=True, check=True).stdout).split("\0")[:-1]
    files = {p: "" if p.startswith("orders/") and p.count("/") > 1 or p.startswith("drafts/dropped/") or p.startswith("drafts/") and (p.count("/") > 2 or not p.endswith(".md")) else blob(repo, base, p) for p in paths}
    for path in [*(repo / "orders").glob("*"), *(repo / "drafts" / "orders").glob("*")]:
        files.setdefault(str(path.relative_to(repo)), "")
    files[FILED_EVER] = filed_ever(repo, base)  # numbers once filed stay taken (bug 260)
    return files
@ceo_ruling.checks_between
@one_turn
def apply(repo, stall, raw, again=False):
    """Save the ruling under the locks and return its entry, {} for one superseded. All it rests on is read here again, on
    main as fetched now: what changed while its check ran, with neither lock held, wins."""
    entry = {}
    def change(base):
        nonlocal entry
        pen.free()  # a push that did not land: built again before the clock is read again, holding no chat's beat
        try:
            entry, writes = checked(repo, base, snapshot(repo, base), stall, raw, None, again)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, Refused) as why:
            entry = dict(id=identity(stall), time=now("microseconds"), order=f"orders/{stall['slug']}.md", stop=stall,
                         decision="file" if stall.get("state") in ("idle", "unfiled") else "ask", reason=f"{UNAPPLIED}: {why}",
                         question=f"How should this stop proceed: {why}?")
            writes = {"decisions.md": journal(blob(repo, base, "decisions.md"), entry)}
        if writes:  # read under the pen's turn, which a chat's waking beat waits on, held to the end of the push
            pen.check(f"{stall['slug']}: a living chat's pen is fresh")
        return (writes, f"CEO {stall['slug']}: {entry['decision']}", entry) if writes else None
    # A failed save must propagate: run() writes its receipt only on a published save.
    with ceo_pen.Saving(repo) as pen:
        record_on_main(repo, "CEO decision", change, keep=(pen.fd,))
    if not entry:
        return entry
    slug, decision = stall["slug"], entry["decision"]
    told = any(one.get("event") == decision and one.get("slug") == slug and one.get("time") == entry["time"]
               for one in events(repo)[0])  # a ruling applied again tells its event once
    if decision == "merge":
        path = repo / ".ceo" / "runs" / slug / "result.json"
        def merge(result):  # on the record read under the lock, never on a copy read before it
            if result.get("head") == entry["head"] and result.get("ceo_merge", {}).get("decision") != entry["id"]:
                return {**{key: one for key, one in result.items() if key != "attention"},
                        "ceo_merge": dict(decision=entry["id"], head=entry["head"], time=entry["time"])}
        edit_record(path, merge)
        if not told and read_json(path).get("ceo_merge", {}).get("decision") == entry["id"]:
            event(repo, "merge", slug, entry["reason"], at=entry["time"])
    if decision == "wait" and not told:
        event(repo, "wait", slug, f"{slug}: waiting one more interval.", at=entry["time"])
    rearmed = decision == "ask" and ceo_movers.rearm_plan(repo, slug, stall, entry)
    if decision == "ask" and not rearmed and (row := ceo_asks.held(repo, slug, entry, DECIDE_CHOICES)):
        wait_on(repo, slug, row, f".ceo/decisions/{entry['id']}/applied.json")
        event(repo, "waiting", slug, clipped(entry["question"]))
    path = repo / ".ceo" / "stalls" / f"{slug}.json"
    if (decision == "wait" or rearmed) and read_json(path) == stall:
        path.unlink()
        stamp(repo, remove=[stall_line(stall)])
    return entry
def command(repo):
    """The command a stall's decider starts: ceo.toml's ceo, else its worker, else claude -p; a ceo of "" stays empty."""
    return str((conf := settings(repo)).get("ceo", conf.get("worker", "claude -p")))
def unnamed(repo):
    """Whether that command splits to no words; one that cannot be split, or read, is its decider's own refusal."""
    with contextlib.suppress(ValueError, Refused): return not shlex.split(command(repo))
    return False
def run(repo, key, timeout):
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        raise Refused("a decision key must be a stop's digest")
    folder = repo / ".ceo" / "decisions" / key
    with open(folder / "lock", "a") as lock, ceo_pen.taken(repo, "the decider") as pen:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (folder / "applied.json").exists() or pen is None:
            return  # ruled, or a living chat or another holder has the pen: nothing written
        stall = read_json(folder / "stall.json")
        raw = json.dumps(dict(decision="ask", reason="CEO process interrupted", question="How should this stop proceed?"))
        kept, printed = ceo_ruling.kept_answer(folder), ceo_ruling.given(folder)  # a ruling a save lost, or a check cut off
        if kept is None and printed is None: ceo_ruling.hear(repo, stall)  # its decider is asked: it reads the owner's words
        try:
            base = rev(repo, "refs/remotes/origin/main") or rev(repo, "main")
            files = snapshot(repo, base)
            if kept is None and not any(one["id"] == key for one in entries(files.get("decisions.md", ""))) and not superseded(repo, stall, base):
                if not shlex.split(model := command(repo)):
                    raise Refused("ceo command is empty")
                cmd, env = clean(repo, model)
                def asked(given):
                    """Retry an api error once; no answer leaves the stall for the next tick."""
                    answer = folder / "DECISION.json"
                    for _ in range(2):
                        answer.unlink(missing_ok=True)
                        with open(folder / "ceo.log", "w+b") as log, open(folder / "ceo.stderr.log", "wb") as errors:
                            began = time.monotonic()
                            code = run_bounded(cmd, folder, log, timeout, [], stdin=given, env=env, errors=errors)
                            error = api_error(log, 0, began, code, code == 0)
                            log.seek(0)
                            stdout = log.read().decode("utf-8")
                        if code is None:
                            raise Refused(f"CEO timed out after {timeout} seconds")
                        if not error:
                            break
                    else:
                        raise APIError(f"CEO api error after one retry: {error}")
                    if code:
                        raise Refused(f"CEO exited {code}")
                    found = last_object(stdout)
                    answer.write_text(found + "\n", encoding="utf-8")
                    return found
                raw = printed or asked(brief(repo, files, stall, phase=timeout))
                # Quote a refusal back once; asking the owner is the last resort.
                refused = checked(repo, base, files, stall, raw, timeout)[0]
                if refused.get("decision") in ("ask", "file") and (why := refused["reason"]).startswith(REFUSED):
                    write_json(folder / "refused.json", {"answer": json.loads(raw), "refusal": why})
                    ceo_ruling.hear(repo, stall)
                    raw = asked(brief(repo, files, stall, why, phase=timeout))
                ceo_ruling.keep_answer(folder, raw)
        except APIError as why:
            write_json(folder / "retry.json", {"reason": str(why), "ended": now("microseconds")})
            return
        except (OSError, ValueError, TypeError, KeyError, AttributeError, Refused) as why:
            raw = json.dumps(dict(decision="ask", reason=str(why), question=f"How should this stop proceed: {why}?"))
        try: done = apply(repo, stall, raw if kept is None else kept, timeout)
        except ceo_pen.Held: return  # a chat took the pen mid-ruling: its answer stays kept until the pen goes stale
        write_json(folder / "applied.json", done)  # once main holds it
        (folder / "retry.json").unlink(missing_ok=True)
def dispatch(repo, timeout, children, spell=None):
    if (any(kind == "decide" and proc.poll() is None for (kind, _), proc in children.items())
            or any(held(path) for name in ("launch", "lock") for path in (repo / ".ceo" / "decisions").glob(f"*/{name}"))):
        return
    if (guarded := ceo_guard.guard(repo, children)) is None:
        return  # the pen has a holder: the guard only looked, and no decider starts
    # A replacement can clear its stall before the committed decision's receipt is saved.
    def replay(entry):
        folder = repo / ".ceo" / "decisions" / entry["id"]
        if (folder / "stall.json").exists() and not (folder / "applied.json").exists():
            with contextlib.suppress(ceo_pen.Held):  # replayed once the chat's pen goes stale
                write_json(folder / "applied.json", apply(repo, read_json(folder / "stall.json"), "{}"))
    with open(repo / ".ceo" / "tick.log", "ab") as log:
        # A decider can die after pushing its journal, before local main follows.
        source = rev(repo, "refs/remotes/origin/main") or "main"
        told, said, text = read_json(seen := repo / ".ceo" / "skipped.json").get("told", []), [], blob(repo, source, "decisions.md")
        entries(text, lambda why: said.append(key := why + "\n" + text.splitlines()[int(why.split(":")[1]) - 1])
                or key in told or mark(log, why), replay)  # bug 234: an unchanged line's skip is logged once
        if said != told: write_json(seen, {"told": said})
    model = command(repo)
    with contextlib.suppress(ValueError, IndexError):  # a ceo that cannot be split is its decider's refusal
        if isolation(repo, model) is not None and not healthy(repo, "*"):
            return  # a login waits on '*'; scripts have none
    for stall in [*map(read_json, sorted((repo / ".ceo" / "stalls").glob("*.json"))),
                  *(one for one in ceo_movers.stops(spell) if "row" not in one), *guarded]:  # the guard's, its own alone
        if (ceo_merge_pending(read_json(repo / ".ceo" / "runs" / stall["slug"] / "result.json"))  # restored by replay above
                or FLOOR.match(str(read_json(repo / ".ceo" / "ready" / f"{stall['slug']}.json").get("reason") or ""))  # held by floor
                or (proc := children.get(("review", stall["slug"]))) and proc.poll() is None):  # review running
            continue
        key = identity(stall)
        folder = repo / ".ceo" / "decisions" / key
        folder.mkdir(parents=True, exist_ok=True)
        if ((folder / "applied.json").exists() or held(folder / "launch") or (pending := read_json(folder / "retry.json"))
                and isolation(repo, model) is not None and not login_recovered(repo, model, pending["ended"])):
            continue  # ruled, being ruled, or its login still out
        if call_held(repo, model): return  # a drain, or its login under its floor, holds the decider too (bug 243)
        if (fd := claim(folder / "launch")) is None:
            continue
        try:
            write_json(folder / "stall.json", stall)
            with open(repo / ".ceo" / "tick.log", "ab") as log:
                children["decide", key] = subprocess.Popen([sys.executable, str(KERNEL), "decide", key,
                    "--timeout", str(timeout)], cwd=repo, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                    start_new_session=True, pass_fds=(fd,))
        finally:
            os.close(fd)
        return
