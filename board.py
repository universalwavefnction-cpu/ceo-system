"""The wave board: each CEO's status file, by code, never by a model.

`ceo.py board --name <ceo>` writes the status file of the project it runs in: the CEO, its host, the time, STATUS.md's last
tick, `main` the commit read, what `ceo.py status --json` prints, its wave, each signed intent's map (`maps`), the records
it cannot read, its newest 50 `proof` rows (the project's own, never written here), its bells of the last day (`ring` in
ceo.py), its logins down (`outage`) and its recurring jobs (`jobs`, jobs.py). The wave is the newest filed plan and every
filed plan that still has an order neither settled (merged, picked or landed by hand) nor cut; each order family counts
once, however many of its rounds the plans list, as it stands. `tools/fleet.py pull` gathers the files into the CEO home's
board folder, and the desk's rulebook, app/ui/model.js, reads them there."""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ceo_base
import desk
import jobs
from tools.score import utc
from ceo_tick import (LOGIN_LIMIT, MAPPED, STAMPS, UNMAPPED, UNREAD, Refused, added, agents, asks_owner, awake, events, git, now, once, open_intents,
                      order_families, order_title, plan_snapshot, read_json, slugify, source_orders, stages, text_of, toplevel, waiting_row, write_whole)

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
    plans, rounds, filed = snapshot["plans"], snapshot["orders"], added(repo, main, "plans", cache) if main else {}
    for plan in plans.values():  # Invalid syntax blocks starts, but cannot erase the orders from the board's count.
        plan["orders"].extend(dict(number=Path(path).name.split("-")[0], path=path, sentence="")
                              for path in dict.fromkeys(plan.get("listed", ())))
    families = order_families(shas := snapshot["rounds"])  # complete as recorded: cut, settled
    fed = "".join(shas[path]["merged"] + "\n" for path in rounds if rounds[path]["merged"])  # each merge on main
    stamps = {sha: datetime.fromtimestamp(int(at), timezone.utc).isoformat() for sha, at in (line.split() for line in
              git("log", "--no-show-signature", "--no-walk", "--stdin", "--format=%H %ct", cwd=repo, input=fed).stdout.splitlines())}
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
        latest = family["latest"] if family else one["path"]
        own, slug = rounds.get(latest, {}), slugify(Path(latest).stem)
        merges = [stamps.get(shas[p]["merged"]) for p in family["members"] if rounds[p]["merged"]] if family else []
        picked = bool(family and not merges and any(rounds[path]["picked"] for path in family["members"]))
        cut = bool(family and own["cut"] and family["finished"] and not merges and not any(rounds[p]["complete"] for p in family["members"]))
        return dict(number=one["number"], order=one["path"], latest=slug, round=own.get("round", 1),
                    title=heading(latest) or one["sentence"] or slug, merged=bool(merges),
                    merged_at=max(filter(None, merges), default=None), cut=cut,
                    stalled=read.there(repo / ".ceo" / "stalls" / f"{slug}.json"), picked=picked,
                    stage="" if merges or picked or cut else "building" if own.get("phase") == "running" else
                    "in review" if slug in reviewing else own.get("state") or "queued")
    def state(one):  # an order's word on a map: landed as the plan counts it, else the wave's stage while it is not stalled
        done = one["merged"] or any(rounds[p]["complete"] for p in families.get(one["order"], {}).get("members", ()))
        return "cut" if one["cut"] else "landed" if done else one["stage"] if one["stage"] in (
            "building", "in review", "queued") and not one["stalled"] else "held"
    def how(one):  # a landed row's way: a merge on main, else a round landed by hand, else a mock the owner picked
        return "merged" if one["merged"] else "by hand" if any(read.there(repo / ".ceo" / "landed-by-hand" / slugify(Path(p).stem))
                                                              for p in families[one["order"]]["members"]) else "mock"
    times = {path: filed.get(path) or not main and (repo / path).stat().st_mtime or 0 for path in plans}  # else written
    kept, orders, seen, every = [], [], set(), []
    for at, path in enumerate(sorted(plans, key=lambda path: (times[path], path), reverse=True)):
        listed = [standing(one) for one in plans[path]["orders"]]
        rows = [dict(number=one["number"], title=one["title"], state=(said := state(one)), plan=path, merged_at=one["merged_at"],
                     **({"how": how(one)} if said == "landed" else {})) for one in listed]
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
    left = [standing(dict(number=Path(p).name.split("-")[0], path=p, sentence="")) for p in sorted({one["latest"] for one in
            order_families(rounds).values() if not one["finished"]}) if not any(read.there(repo / ".ceo" / "swept" / slug) or asks_owner(waiting_row(
            repo / ".ceo" / "waiting" / f"{slug}.json", read)) for slug in [slugify(Path(p).stem)])]  # may land: unswept, not the owner's to answer
    return dict(plans=kept, orders=orders, every=every, listed={path: {o["path"] for o in plans[path]["orders"]} for path in plans},
                known={path: set().union(*map(known, plans[path]["orders"]), map(spelled, plans[path].get("sentences", ())))
                       for path in plans},  # a plan that cannot be read keeps what its lines' sentences call their pieces
                left=[dict(number=o["number"], title=o["title"], state=state(o), kin=families[o["order"]]["members"]) for o in left])
def status_file(repo, name, host=None):
    """The status file of the CEO name of repo, which is read and never written."""
    live, (main, tree, intents, home) = agents(repo, read := once()), open_intents(repo)  # one read of each main and record
    found, said = wave(repo, live, main, home, read, cache := {}), text_of(repo / "STATUS.md").splitlines()
    pieces = proof(repo)  # every row, so a quiet line's proof never drops out of a busy file's newest 50
    drawn = maps(repo, found, pieces, main, tree, intents)  # on_top: left families no open map lists
    listed, *_ = found.pop("listed"), found.pop("known"), [one.pop("rows") for one in found["every"]]  # for the maps, not the wave
    scopes(repo, drawn, main, home, read)
    named = {p for one in drawn if one["open"] for stage in one["stages"] for plan in stage["plans"] for p in listed.get(plan["plan"], ())}
    return dict(ceo=name, host=(host := host or ceo_base.HOST), time=(time := now()), main=main,  # jobs' own
                last_tick=next((line.split(": ", 1)[1].strip() for line in said if STAMPS["tick"].match(line)), None),
                status={"rows": desk.rows(repo, read, *([{p for p in source_orders(repo, main, cache) if p.endswith(".cut")}, list(filter(None, {home, main}))] if main else [])), "agents": live, "awake": awake(repo),  # as `status --json`
                        "memory": desk.memory(repo)},
                wave=found, maps=drawn, on_top=[one for one in found.pop("left") if not named & one.pop("kin")], bells=rung(repo, read), outage=read_json(repo / ".ceo" / "outage.json"),
                unmapped=[dict(path=found[1], line=line[2:]) for line in said if (found := UNMAPPED.fullmatch(line))],
                proof=pieces[:50], spent=spent(repo, read), unreadable=unreadable(repo, read), jobs=jobs.read(ceo_base.home(), host, name, time), pace=pace(repo, host, time))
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
def maps(repo, waved, pieces, main, tree, intents):
    """Each intent in tree, the intents of main, the commit open_intents names, the open first, and the stages its `## Map`
    draws from waved, main's wave(), in order: done once each plan a stage names settled (every order it lists, and every `  - ` line under it,
    landed or cut), else running while one filed is not. A stage lists `orders`: the rows of each plan it names, then
    each `  - ` line under it that no listed order is `known` by (every line, while the plan is not filed), `sized` while one. Its `proof`
    is each `- ` line naming no plan, standing by the newest of pieces naming this stage's title and that line: failed
    or passed by its `result`, else not yet run; `proven` is failed if one failed, else not yet run if one has no row,
    else passed, and none when the stage draws no such line. Its `words` are its text after its `# ` title line (from
    its start when it has none) up to its first `## ` line, stripped. An open intent that draws a stage, each done, and lists
    no family of waved's `left`, which may still land, is closed "finished", as one with its `.closed` is "by hand"; nothing is written, so either may reopen."""
    drawn, owed = [], {p for one in waved["left"] for p in one["kin"]}  # owed: the families that may land
    for path in sorted(filter(re.compile(r"intents/[^/]+\.md").fullmatch, tree)):
        text, found = git("show", f"{main}:{path}", cwd=repo, encoding="utf-8", errors="replace").stdout, []
        for title, named in stages(text):
            plans = []
            for name, sentence, needs in (one for one in named if MAPPED.fullmatch(one[0])):
                due = [dict(number=None, title=need, state="not filed", plan=name, merged_at=None)
                       for need in needs if spelled(need) not in waved["known"].get(name, ())]
                filed = next((one for one in waved["every"] if one["plan"] == name), None)
                plans.append(dict(filed, orders=filed["orders"] + len(due), stands="filed", rows=filed["rows"] + due) if filed else dict(
                    plan=name, title=sentence, orders=len(due), landed=0, cut=0, building=0, merged_at=None,
                    stands="drafted" if (repo / "drafts" / name).exists() else "planned", rows=due))  # a draft is never opened
            orders = [row for one in plans for row in one.pop("rows")]
            left = [one["stands"] for one in plans if not 0 < one["orders"] == one["landed"] + one["cut"]]
            state = "running" if "filed" in left else "ahead" if left or not plans else "done"
            lines = [name for name, *_ in named if not MAPPED.fullmatch(name)]
            proved = [dict(line=line, row=row, state=row.get("result", "passed") if row else "not yet run") for line in lines
                      for row in [next((one for one in pieces if (one["stage"], one["department"]) == (title, line)), None)]]
            said = {one["state"] for one in proved}
            proven = next((word for word in ("failed", "not yet run") if word in said), "passed" if said else "none")
            found.append(dict(title=title, plans=plans, departments=lines, proof=proved, proven=proven, state=state, orders=orders, sized=bool(orders),
                done_at=max((one["merged_at"] for one in plans if state == "done" and one["merged_at"]), default=None)))
        title, head = re.search(r"^# (.*)$", text, re.M), re.split(r"^## ", text, maxsplit=1, flags=re.M)[0]
        shut = "by hand" if path not in intents else "finished" if found and all(one["state"] == "done" for one in found) and not owed & {
            p for one in found for plan in one["plans"] for p in waved["listed"].get(plan["plan"], ())} else None
        drawn.append(dict(intent=path, title=title[1].strip() if title else Path(path).stem, open=not shut, stages=found,
                          words=head[title.end() if title and title.end() <= len(head) else 0:].strip(), **({"closed": shut} if shut else {})))
    return sorted(drawn, key=lambda one: not one["open"])  # the open first, each kind by its path
def unfinished(repo, main, home, intents):  # of intents, open at main, those maps() does not close as "finished"
    return [one["intent"] for one in maps(repo, wave(repo, (), main, home), [], main, intents, intents) if one["open"]]
def scopes(repo, drawn, main, home, read):
    """Each open intent's `scope`: `signed` its rows not cut at the commit on main that last added it, by this rule on that tree,
    and `added` and `cut` since, so signed + added - cut is its rows not cut now; none when git cannot name that commit honestly."""
    shallow = text_of(Path(repo, git("rev-parse", "--git-path", "shallow", cwd=repo).stdout.strip())).split()  # its boundaries look added
    signing = {one["intent"]: git("log", main, "--no-renames", "--diff-filter=A", "--format=%H", "--", one["intent"], cwd=repo
                                  ).stdout.split()[:1] for one in drawn if one["open"]}
    then = {}
    for sha in {found[0] for found in signing.values() if found and found[0] not in shallow}:
        waved = wave(repo, (), sha, home, read, {})
        then.update((one["intent"], cuts(one)) for one in maps(repo, waved, [], sha, {
            path for path, at in signing.items() if at == [sha]}, set()))
    for one in (one for one in drawn if one["open"]):
        (need, c), was = cuts(one), then.get(one["intent"])
        c = max(c - was[1], 0) if was else 0
        one["scope"] = was and dict(signed=was[0], added=max(need - was[0] + c, 0), cut=c + max(was[0] - need - c, 0))
def cuts(intent):  # its rows not cut, and cut
    states = [row["state"] == "cut" for stage in intent["stages"] for row in stage["orders"]]
    return states.count(False), states.count(True)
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
    text = json.dumps(status_file(toplevel(), name, args.host), indent=2, ensure_ascii=False)
    text = text.encode("utf-8", "backslashreplace").decode() + "\n"  # a lone surrogate a row said as \ud800 stays escaped
    write_whole(Path(args.out), text) if args.out else sys.stdout.write(text)
    return 0
