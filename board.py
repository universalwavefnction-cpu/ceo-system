"""The wave board: each CEO's status file, by code, never by a model.

`ceo.py board --name <ceo>` writes the status file of the project it runs in: the CEO, its host, the time, STATUS.md's last
tick, `main` the commit read, what `ceo.py status --json` prints, its wave, each signed intent's map (`maps`), the records
it cannot read, its newest 50 `proof` rows (the project's own, never written here), its bells of the last day (`ring` in
ceo.py) and its logins down (`outage`). The wave is the newest filed plan and every
filed plan that still has an order neither settled (merged, picked or landed by hand) nor cut; each order family counts
once, however many of its rounds the plans list, as it stands. `tools/fleet.py pull` gathers the files into the CEO home's
board folder, and the desk's rulebook, app/ui/model.js, reads them there."""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import book
import ceo_base
import ceo_scale
import ceo_staff
import desk
from mirror import bugged, lane, receipts_of
from tools.score import utc
from ceo_tick import (LOGIN_LIMIT, MAPPED, STAMPS, UNMAPPED, UNREAD, Refused, added, agents, asks_owner, awake, events, git, now, once, open_intents,
                      order_families, order_title, own_latest, own_members, plan_snapshot, read_json, rev, round_active, slugify, source_orders, stages, text_of, toplevel, update_kernel, waiting_row, write_whole)

PROOF = ("at", "stage", "department", "item", "proof")  # what a piece of published work says, one line each
def spelled(words):  # one spelling of a piece's name: a plan's sentence starts in lower case where a map line may not
    return " ".join(words.split()).rstrip(".").casefold()
def wave(repo, live=(), main="", home=None, read=None, cache=None):
    """The plans of the wave, the newest filed first, and their listed orders once per family, as it stands: number,
    latest round's slug, title, round, plan (the one met first), merged (on main), merged_at (its latest merge
    commit's time), cut, stalled, picked (a mock, unmerged) and stage: none once settled, building, in review while
    live lists its reviewer, queued before a run record, else its state. `every` counts each filed plan, settled or
    not: orders, landed, cut, building, latest merged_at, its `rows` for `maps`, one per listed order, and `error`, when
    its blob cannot be read. The plans and orders are main's, the commit open_intents names; the folder's only while the project has no commit."""
    snapshot = plan_snapshot(repo, main or None, cache := {} if cache is None else cache, not main, home, read := read or once())
    stopped = book.cannot_start(snapshot)  # before the rows of plans that cannot be read, which decide_plans cannot
    plans, rounds, filed = snapshot["plans"], snapshot["orders"], added(repo, main, "plans", cache) if main else {}
    for plan in plans.values():  # Invalid syntax blocks starts, but cannot erase the orders from the board's count.
        plan["orders"].extend(dict(number=Path(path).name.split("-")[0], path=path, sentence="")
                              for path in dict.fromkeys(plan.get("listed", ())))
    families = order_families(shas := snapshot["rounds"])  # complete as recorded: cut, settled
    fed = sorted({shas[path]["merged"] for path in rounds if rounds[path]["merged"]})  # each merge on main, as its receipt spells it
    full = git("cat-file", "--batch-check=%(objectname)", cwd=repo, input="".join(f"{s}^{{commit}}\n" for s in fed)).stdout.splitlines()
    times_of = dict(line.split() for line in git("log", "--no-show-signature", "--no-walk", "--stdin", "--format=%H %ct", cwd=repo,
              input="".join(f"{f}\n" for f in full if " " not in f)).stdout.splitlines()) if fed else {}  # short or capitals: the commit's
    stamps = {said: datetime.fromtimestamp(int(times_of[f]), timezone.utc).isoformat() for said, f in zip(fed, full) if f in times_of}
    reviewing = {row["slug"] for row in live if row["role"] == "reviewer"}

    def heading(path):
        return order_title(rounds.get(path, {}).get("text", ""))
    def known(one):  # what a map may call a listed order's piece: its sentence, or a title of its rounds or those they revise
        paths, found = [one["path"]], {spelled(one["sentence"])}
        for path in paths:  # grows as it is read: an order revised under a new number is another family
            for member in families[path]["members"] if path in families else ():
                found.add(spelled(heading(member)))
                if (older := rounds[member]["revises"]) and older not in paths:
                    paths.append(older)
        return found
    def standing(one):
        family = families.get(one["path"])
        members = own_members(rounds, family, one["path"]) if family else ()
        latest = (own_latest(rounds, members) if family and members != family["members"] else family["latest"]) if family else one["path"]
        own, slug = rounds.get(latest, {}), slugify(Path(latest).stem)
        merges = [stamps.get(shas[p]["merged"]) for p in members if rounds[p]["merged"]] if family else []
        picked = bool(family and not merges and any(rounds[path]["picked"] for path in members))
        landed = bool(family and any(rounds[p]["complete"] for p in members))  # by hand, or a mock picked
        finished = family["finished"] if family and members == family["members"] else not any(
            (rounds[p].get("reviewed") or rounds[p].get("held")) and not rounds[p]["cut"] for p in members)
        cut = bool(family and own["cut"] and finished and not merges and not landed)
        return dict(number=one["number"], order=one["path"], latest=slug, round=own.get("round", 1),
                    title=heading(latest) or one["sentence"] or slug, merged=bool(merges),
                    merged_at=max(filter(None, merges), default=None), cut=cut,
                    stalled=read.there(repo / ".ceo" / "stalls" / f"{slug}.json"), picked=picked,
                    stage="" if merges or picked or cut or landed else "building" if own.get("phase") == "running" else
                    "in review" if slug in reviewing else own.get("state") or "queued")
    def state(one):  # an order's word on a map: landed as the plan counts it, else the wave's stage while it is not stalled
        family = families.get(one["order"])
        members = own_members(rounds, family, one["order"]) if family else ()
        latest = (own_latest(rounds, members) if family and members != family["members"] else family["latest"]) if family else one["order"]
        done = one["merged"] or any(rounds[p]["complete"] for p in members)
        waits = one["stage"] == "done" and rounds.get(latest, {}).get("phase") == "in review"
        return "cut" if one["cut"] else "landed" if done else "held" if one["stalled"] else "in review" if waits else one["stage"] if one["stage"] in (
            "building", "in review", "queued") else "held"  # built, its review not begun (a floor holds it): still in review
    def how(one):  # a landed row's way: a merge on main, else a round landed by hand, else a mock the owner picked
        members = own_members(rounds, families[one["order"]], one["order"])
        return "merged" if one["merged"] else "by hand" if any(read.hand(repo / ".ceo" / "landed-by-hand" / slugify(Path(p).stem))[0]
                                                              for p in members) else "mock"
    def row_of(one, plan):
        return dict(number=one["number"], title=one["title"], state=(said := state(one)), plan=plan, merged_at=one["merged_at"],
                    **({"how": how(one)} if said == "landed" else {}))
    times = {path: filed.get(path) or not main and (repo / path).stat().st_mtime or 0 for path in plans}  # else written
    kept, orders, seen, every = [], [], set(), []
    for at, path in enumerate(sorted(plans, key=lambda path: (times[path], path), reverse=True)):
        listed = [standing(one) for one in plans[path]["orders"]]
        rows = [row_of(one, path) for one in listed]
        landed, cut = sum(row["state"] == "landed" for row in rows), sum(one["cut"] for one in listed)
        every.append(dict(plan=path, title=plans[path]["title"], orders=len(listed), landed=landed, cut=cut, rows=rows,
                          building=sum(one["stage"] == "building" for one in listed), **({"error": UNREAD} if plans[path].get("error") == UNREAD else {}),
                          merged_at=max(filter(None, (one["merged_at"] for one in listed)), default=None)))
        if at and landed + cut == len(listed):
            continue  # an older plan settled through, merged, picked, landed by hand or cut, is no longer the wave
        kept.append(dict(plan=path, title=plans[path]["title"],
                         filed=datetime.fromtimestamp(times[path], timezone.utc).isoformat()))
        for one in listed:  # a family once, at the first place met, whichever of its rounds a plan lists
            if one["latest"] not in seen:
                seen.add(one["latest"])
                orders.append(dict(one, plan=path))
    listed_by = {path: {o["path"]: own_members(rounds, families[o["path"]], o["path"]) if o["path"] in families else {o["path"]}
                        for o in plans[path]["orders"]} for path in plans}
    serving, tied, served, bugs = {}, set(), snapshot["served"]["orders"], [] if snapshot["served"]["in_force"] else None
    by_num = lambda p: (len(s := Path(p).name.split("-")[0].lstrip("0")), s, Path(p).name.split("-")[0], p)
    for p in sorted({one["latest"] for one in families.values()}, key=by_num):
        plan = next((e["plan"] for e in every if any(p in m for m in listed_by[e["plan"]].values())), "")
        sentence = next((o["sentence"] for o in plans[plan]["orders"] if p in listed_by[plan][o["path"]]), "") if plan else ""
        one, ans = standing(dict(number=Path(p).name.split("-")[0], path=p, sentence=sentence)), served.get(p, {})
        if not one["cut"] and ans.get("serves") in ("line", "on top") and ans.get("intent"):
            serving.setdefault((ans["intent"], ans.get("line") or "on top"), []).append(row_of(one, plan))
            tied |= families[p]["members"]
        elif ans.get("serves") == "bug fix" and bugs is not None:  # its own lane, mirror.py, while a Map is keyed
            bugs.append(dict(row_of(one, plan), bug=ans["bug"], kin=families[p]["members"], swept=read.there(repo / ".ceo" / "swept" / one["latest"]),
                             asks=asks_owner(waiting_row(repo / ".ceo" / "waiting" / f"{one['latest']}.json", read))))
    live_fams = order_families(rounds)
    left = [standing(dict(number=Path(p).name.split("-")[0], path=p, sentence="")) for p in sorted({one["latest"] for one in
            live_fams.values() if not one["finished"]}) if not any(read.there(repo / ".ceo" / "swept" / slug) or asks_owner(waiting_row(
            repo / ".ceo" / "waiting" / f"{slug}.json", read)) for slug in [slugify(Path(p).stem)])]  # may land: unswept, not the owner's to answer
    active = [(p, live_fams[p]["members"]) for p in sorted(rounds, key=by_num) if round_active(rounds, live_fams, p, for_merge=True)]
    return dict(plans=kept, orders=orders, every=every, stopped=stopped, active=active, listed=listed_by, serving=serving, tied=tied, bugs=bugs, served=served,
                rounds={p: dict(r, landed=shas[p]["merged"] if r["merged"] else r["hand"]) for p, r in rounds.items()},  # each landing's receipt
                receipts={said: (stamps[said], f) for said, f in zip(fed, full) if said in stamps},  # each merge's time and full name
                merges={int(Path(p).name.split("-")[0]): [shas[m]["merged"] for m in fam["members"] if rounds[m]["merged"]] for p, fam in families.items()},
                known={path: set().union(*map(known, plans[path]["orders"]), map(spelled, plans[path].get("sentences", ())))
                       for path in plans},  # a plan that cannot be read keeps what its lines' sentences call their pieces
                left=[dict(number=o["number"], title=o["title"], state=state(o), kin=families[o["order"]]["members"]) for o in left])
def status_file(repo, name, host=None, records=None):
    """The status file of the CEO name of repo, which is read and never written; records, when given, takes the orders and
    their Serves: answers its book was counted from (book_check's checker counts from the same reading)."""
    live, (main, tree, intents, home) = agents(repo, read := once()), open_intents(repo)  # one read of each main and record
    found, said = wave(repo, live, main, home, read, cache := {}), text_of(repo / "STATUS.md").splitlines()
    pieces = proof(repo)  # every row, so a quiet line's proof never drops out of a busy file's newest 50
    drawn = maps(repo, found, pieces, main, tree, intents, keyed := set())  # on_top: left families no open map lists
    listed, serving, tied, bugs, merges, receipts, served, _, stopped, active, rounds, *_ = *map(found.pop, ("listed", "serving", "tied", "bugs", "merges", "receipts", "served", "known", "stopped", "active", "rounds")), [
        one.pop("rows") for one in found["every"]]  # for the maps, not the wave
    if records is not None: records.update(rounds=rounds, served=served)
    named = {p for one in drawn if one["open"] for stage in one["stages"] for plan in stage["plans"] for p in listed.get(plan["plan"], ())}
    opened = {one["intent"] for one in drawn if one["open"]} & keyed
    claimed = {row["number"] for (ip, _), rows in serving.items() if ip in opened for row in rows}
    owned = {}
    for p in served:
        for s in merges.get(int(num := Path(p).name.split("-")[0]), ()):
            if s in receipts and num not in (nums := owned.setdefault(receipts[s][1], [])): nums.append(num)
    return book.page(repo, receipts_of(dict(ceo=name, host=(host := host or ceo_base.HOST), time=(time := now()), main=main,  # pace's own
                last_tick=next((line.split(": ", 1)[1].strip() for line in said if STAMPS["tick"].match(line)), None),
                status={"rows": desk.rows(repo, read, *([{p for p in source_orders(repo, main, cache) if p.endswith(".cut")}, list(filter(None, {home, main})), main, cache] if main else []), live=live), "agents": live, "awake": awake(repo),  # as `status --json`
                        "memory": desk.memory(repo), **({"code": scale} if (scale := ceo_scale.reading(repo)) is not None else {})},
                wave=found, maps=drawn, on_top=[one for one in found.pop("left") if not (named & (kin := one.pop("kin")) or kin & bugged(bugs)
                                                or kin & tied and one["number"] in claimed)], bells=rung(repo, read), outage=read_json(repo / ".ceo" / "outage.json"),
                unmapped=[dict(path=found[1], line=line[2:]) for line in said if (found := UNMAPPED.fullmatch(line))],
                proof=pieces[:50], spent=spent(repo, read), staff=ceo_staff.runnable(repo), unreadable=unreadable(repo, read), pace=pace(repo, host, time),
                **({"bugs": lane(bugs, int(main and git("log", "-1", "--format=%ct", main, cwd=repo).stdout.strip() or 0))} if bugs is not None else {})), merges, receipts, keyed, repo), served, stopped, owned, opened, listed, active, source_orders(repo, main, cache, "intents") if main else {}, rounds, cache)
def pace(repo, host, time):
    """{host, merged_7d}: the orders with a `merged` event this machine wrote in the 7 days up to time, each once."""
    end = utc(time)
    return dict(host=host, merged_7d=len({str(one.get("slug")) for one in events(repo)[0] if one.get("event") == "merged"
                                          and one.get("host") == ceo_base.HOST and (at := utc(one.get("time"))) and end - timedelta(days=7) <= at <= end}))
def spent(repo, read=read_json):
    """The newest sign of the last half hour that the login is spent, {"at", "back"}, else None: a probe that met a usage
    limit, back its words after "resets " (1 to 40 characters), or a floor's refusal; never the probe's command or words."""
    probes = [(at, re.search(r"\bresets (.{0,39}[^.\s])\.?$", why)) for at, why in [
        one for one in read_json(repo / ".ceo" / "login.json").values() if isinstance(one, list) and len(one) == 2]
        if isinstance(at, (int, float)) and isinstance(why, str) and LOGIN_LIMIT.search(why)]
    floors = [(path.stat().st_mtime, None) for path in (repo / ".ceo" / "ready").glob("*.json")
              if " quota is at " in str(read(path).get("reason"))]
    now = datetime.now(timezone.utc).timestamp()  # a future-dated sign is none of the last half hour
    at, back = max((one for one in probes + floors if one[0] <= now), key=lambda one: one[0], default=(0, None))
    return dict(at=datetime.fromtimestamp(int(at), timezone.utc).isoformat(), back=back and back[1]) if now - at < 1800 else None
def proof(repo):
    """Every row of .ceo/proof.jsonl whose five keys hold one line of 1 to 300 characters and a time, newest first, its
    `result` copied when it says passed or failed; a row whose `result` says anything else is no row."""
    rows = [{key: one[key] for key in (*PROOF, "result") if key in one} for one in events(repo, "proof.jsonl")[0] if utc(
        one.get("at")) and one.get("result", "passed") in ("passed", "failed") and all(isinstance(one.get(key), str) and len(
            one[key]) <= 300 and one[key].splitlines() == [one[key]] for key in PROOF)]
    return sorted(rows[::-1], key=lambda one: utc(one["at"]), reverse=True)  # of one time, the later line first
def keyed_proof(repo, main, tree, path, shas):
    if not main or (proof_path := f"{path[:-3]}.proof") not in tree: return {}
    rows, checked = [], {}
    for line in git("show", f"{main}:{proof_path}", cwd=repo, encoding="utf-8", errors="replace").stdout.splitlines():
        try: one = json.loads(line)
        except (ValueError, RecursionError): continue
        if not (isinstance(one, dict) and utc(one.get("at")) and one.get("result") in ("passed", "failed") and re.fullmatch(
                r"[0-9a-fA-F]{4,64}", str(one.get("main"))) and all(isinstance(one.get(k), str) and one[k].strip()
                and len(one[k]) <= 300 and one[k].splitlines() == [one[k]] for k in ("key", "proof", "main"))): continue
        if (m := one["main"]) not in checked:
            rm = rev(repo, m)
            checked[m] = bool(rm) and (not shas or not (r := git("rev-list", "-n", "1", "--stdin", cwd=repo,
                input="".join(f"{s}\n" for s in shas) + f"^{rm}\n")).returncode and not r.stdout.strip())
        if checked[m]: rows.append(one)
    return {one["key"]: one for one in rows}  # of each key, its last line on main: commits append, a clock may run back
def maps(repo, waved, pieces, main, tree, intents, keyed=None):
    """Each intent in tree, the intents of main, the commit open_intents names, the open first, and the stages its `## Map`
    draws from waved, main's wave(), in order: done once each plan a stage names settled (every order it lists, and every `  - ` line under it,
    landed or cut), else running while one filed is not. A stage lists `orders`: the rows of each plan it names, then
    each `  - ` line under it that no listed order is `known` by (every line, while the plan is not filed), `sized` while one. Its `proof`
    is each `- ` line naming no plan, standing by the newest of pieces naming this stage's title and that line: failed
    or passed by its `result`, else not yet run; `proven` is failed if one failed, else not yet run if one has no row,
    else passed, and none when the stage draws no such line. Its `words` are its text after its `# ` title line (from
    its start when it has none) up to its first `## ` line, stripped. An open intent that draws a stage, each done, and lists
    no family of waved's `left`, which may still land, is closed "finished", as one with its `.closed` is "by hand"; nothing is written, so either may reopen."""
    def tally(rows):
        return dict(orders=len(rows), landed=sum(r["state"] == "landed" for r in rows), cut=sum(r["state"] == "cut" for r in rows),
                    building=sum(r["state"] == "building" for r in rows), merged_at=max(filter(None, (r["merged_at"] for r in rows)), default=None))
    drawn, owed = [], {p for one in waved["left"] for p in one["kin"]}  # owed: the families that may land
    own_keyed, unkeyed, by_plan, bug_kin = set(), set(), {}, bugged(waved.get("bugs"))  # a bug fix draws no row of a keyed Map
    for path in sorted(filter(re.compile(r"intents/[^/]+\.md").fullmatch, tree)):
        text, found, plines = git("show", f"{main}:{path}", cwd=repo, encoding="utf-8", errors="replace").stdout, [], []
        parsed, seen, seen_top = stages(text), set(), set()
        pkeys = {k for _, n in parsed for *_, ks, _ in n for k in ks if k}  # a row's line: the key its root serves here, when a piece's
        line_of = lambda a: a.get("line", "") if a.get("intent") == path and a.get("line", "")[1:] in pkeys else ""
        all_keys = [k for _, n in parsed for name, _, _, ks, pk in n for k in (*ks, "" if MAPPED.fullmatch(name) else pk) if k]
        if is_keyed := any(k for _, named in parsed for _, _, _, ks, _ in named for k in ks):
            own_keyed.add(path)
        for at, (title, named) in enumerate(parsed):
            plans = []
            for name, sentence, needs, keys, _ in (one for one in named if MAPPED.fullmatch(one[0])):
                filed = next((one for one in waved["every"] if one["plan"] == name), None)
                if is_keyed:
                    tagged = [(("s", row["number"]) if row["number"] else None, dict(row, piece=("#" + key) * bool(key))) for need, key in zip(needs, keys) for row in (
                        waved["serving"].get((path, f"#{key}")) if key else None) or [dict(number=None, title=need, state="not filed", plan=name, merged_at=None)]]
                    for (p, kin), row in zip(waved["listed"].get(name, {}).items(), filed["rows"] if filed else ()):
                        if p not in waved["tied"] and not kin & seen and not kin & bug_kin:
                            seen |= kin; tagged.append((frozenset(kin), dict(row, piece=line_of(waved["served"].get(p, {})))))
                    plan_kin = set().union(*waved["listed"].get(name, {}).values()) & waved["tied"]
                    for row in waved["serving"].get((path, "on top"), ()):
                        if row["number"] not in seen_top and any(Path(q).name.split("-")[0] == row["number"] for q in plan_kin):
                            seen_top.add(row["number"]); tagged.append((("s", row["number"]), dict(row, piece="")))
                    by_plan.setdefault(name, []).extend(tagged); rows = [r for _, r in tagged]
                    plans.append(dict(filed, **tally(rows), stands="filed", rows=rows) if filed else dict(
                        plan=name, title=sentence, **tally(rows), stands="drafted" if (repo / "drafts" / name).exists() else "planned", rows=rows))
                else:
                    unkeyed.add(name)
                    due = [dict(number=None, title=need, state="not filed", plan=name, merged_at=None)
                           for need in needs if spelled(need) not in waved["known"].get(name, ())]
                    plans.append(dict(filed, orders=filed["orders"] + len(due), stands="filed", rows=filed["rows"] + due) if filed else dict(
                        plan=name, title=sentence, orders=len(due), landed=0, cut=0, building=0, merged_at=None,
                        stands="drafted" if (repo / "drafts" / name).exists() else "planned", rows=due))  # a draft is never opened
            extra = [dict(row, plan="", piece="") for row in waved["serving"].get((path, "on top"), ())
                     if row["number"] not in seen_top] if is_keyed and at == len(parsed) - 1 else []
            orders = [row for one in plans for row in one.pop("rows")] + extra
            left = [one["stands"] for one in plans if not 0 < one["orders"] == one["landed"] + one["cut"]] + ["filed"] * any(
                row["state"] not in ("landed", "cut") for row in extra)
            state = "running" if "filed" in left else "ahead" if left or not plans else "done"
            plines.append(own_lines := [(name, pk) for name, *_, pk in named if not MAPPED.fullmatch(name)])
            found.append(dict(title=title, plans=plans, departments=[name for name, _ in own_lines], proof=[], proven="none", state=state, orders=orders, sized=bool(orders),
                **({"pieces": [dict(key=("#" + k) * bool(k), line=w) for name, _, ws, ks, _ in named if MAPPED.fullmatch(name) for w, k in zip(ws, ks)]} if is_keyed else {}),
                done_at=max((row["merged_at"] for row in orders if state == "done" and row["merged_at"]), default=None)))
        records = keyed_proof(repo, main, tree, path, {s for st in found for r in st["orders"] if r.get("how") == "merged"
                              for s in waved.get("merges", {}).get(int(r["number"]), ())}) if is_keyed else {}
        for st, own_lines in zip(found, plines):
            proved = ([dict(line=line, row=rec and dict(at=rec["at"], item=f"#{pk}", proof=rec["proof"], result=rec["result"]),
                            state=rec["result"] if rec else "not yet run")
                       for line, pk in own_lines for rec in [records.get(f"#{pk}") if pk and all_keys.count(pk) == 1 else None]]
                      if is_keyed else [dict(line=line, row=row, state=row.get("result", "passed") if row else "not yet run")
                      for line, _ in own_lines for row in [next((one for one in pieces if (one["stage"], one["department"]) == (st["title"], line)), None)]])
            said = {one["state"] for one in proved}
            st["proof"], st["proven"] = proved, next((word for word in ("failed", "not yet run") if word in said), "passed" if said else "none")
        title, head = re.search(r"^# (.*)$", text, re.M), re.split(r"^## ", text, maxsplit=1, flags=re.M)[0]
        shut = "by hand" if path not in intents else "finished" if not is_keyed and found and all(one["state"] == "done" for one in found) and not owed & {
            p for one in found for plan in one["plans"] for p in waved["listed"].get(plan["plan"], ())} else None
        drawn.append(dict(intent=path, title=title[1].strip() if title else Path(path).stem, open=not shut, stages=found,
                          words=head[title.end() if title and title.end() <= len(head) else 0:].strip(),
                          **({"closed": shut} if shut else {})))
    if keyed is not None:
        keyed |= own_keyed
    claimed = {r["number"] for (ip, _), rs in waved["serving"].items() if ip in own_keyed for r in rs}
    for filed in waved["every"] if own_keyed else ():
        pool = by_plan.get(filed["plan"])
        if pool is None and filed["plan"] not in unkeyed:
            pool = [(frozenset(kin), r) for (p, kin), r in zip(waved["listed"].get(filed["plan"], {}).items(), filed["rows"])
                    if not (p in waved["tied"] and any(Path(q).name.split("-")[0] in claimed for q in kin)) and not kin & bug_kin]
        if pool is not None:
            seen_f = set()
            filed.update(tally([r for k, r in pool if k is None or not (k in seen_f or seen_f.add(k))]))
    return sorted(drawn, key=lambda one: not one["open"])  # the open first, each kind by its path
def unfinished(repo, main, home, intents):  # of intents, open at main, those maps() does not close as "finished"
    return [one["intent"] for one in maps(repo, wave(repo, (), main, home), [], main, intents, intents) if one["open"]]
def unreadable(repo, read):
    """The files of .ceo/*/*.json and .ceo/runs/*/*.json that hold no JSON object, which read_json reads as none."""
    paths = {*repo.glob(".ceo/*/*.json"), *repo.glob(".ceo/runs/*/*.json")}
    return sorted(str(path.relative_to(repo)) for path in paths if path.is_file() and read.there(path) and read(path, None) is None)
def rung(repo, read=read_json):
    """The bells ring() wrote in the last day, the newest first."""
    found, day = [read(path) for path in (repo / ".ceo" / "bells").glob("*.json")], datetime.now(timezone.utc) - timedelta(days=1)
    return sorted((one for one in found if (utc(one.get("time")) or day) > day), key=lambda one: utc(one["time"]), reverse=True)
def main(args):
    """`ceo.py board --name <ceo>`: the CEO's status file, run in its project."""
    if (name := args.name).strip().lower() == "all":  # before the repository is looked for, so it is refused anywhere
        raise Refused("no CEO can be named all, which the desk reads as no CEO")
    repo = toplevel()
    text = json.dumps(status_file(repo, name, args.host), indent=2, ensure_ascii=False)
    text = text.encode("utf-8", "backslashreplace").decode() + "\n"  # a lone surrogate a row said as \ud800 stays escaped
    write_whole(Path(args.out), text) if args.out else sys.stdout.write(text)
    update_kernel(repo, report=False)
    return 0
