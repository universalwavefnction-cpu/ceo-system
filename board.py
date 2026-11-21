"""The wave board: each CEO's status file, by code, never by a model.

`ceo.py board --name <ceo>` writes the status file of the project it runs in: the CEO, its host, the time, STATUS.md's last
tick, what `ceo.py status --json` prints, its wave, each signed intent's map (`maps`), the records it cannot read, its
newest 50 `proof` rows (the project's own, never written here) and its bells of the last day (`ring` in ceo.py). The wave
is the newest filed plan and every filed plan that still has an order neither settled (merged, picked or landed by hand)
nor cut; each order family counts once, however many of its rounds the plans list, as it stands. `tools/fleet.py pull`
gathers the files into the CEO home's board folder, and the desk's rulebook, app/ui/model.js, reads them there."""
import json
import re
import socket
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import desk
from tools.score import utc
from ceo_tick import (LOGIN_LIMIT, MAP, STAMPS, Refused, added, agents, awake, events, git, now, open_intents, order_families,
                      order_snapshot, plan_snapshot, read_json, slugify, text_of, toplevel, write_whole)

PROOF = ("at", "stage", "department", "item", "proof")  # what a piece of published work says, one line each

def last_tick(repo):
    """The time on STATUS.md's `Last tick:` line, or None."""
    lines = text_of(repo / "STATUS.md").splitlines()
    return next((line.split(": ", 1)[1].strip() for line in lines if STAMPS["tick"].match(line)), None)

def wave(repo, live=()):
    """The plans of the wave, the newest filed first, and their listed orders once per family, as it stands: number,
    latest round's slug, title, round, plan (the one met first), merged (on main), merged_at (its latest merge
    commit's time), cut, stalled, picked (a mock, unmerged) and stage: none once settled, building, in review while
    live lists its reviewer, queued before a run record, else its state. `every` counts each filed plan, settled or
    not: orders, landed, cut, building and the latest merged_at, and holds its `rows`, one per listed order, for `maps`."""
    snapshot = plan_snapshot(repo)
    plans, rounds, filed = snapshot["plans"], snapshot["orders"], added(repo, "refs/heads/main", "plans")
    families = order_families(shas := order_snapshot(repo))  # complete as recorded: cut and a settled plan mean what they did
    fed = "".join(shas[path]["merged"] + "\n" for path in rounds if rounds[path]["merged"])  # each merge on main
    stamps = {sha: datetime.fromtimestamp(int(at), timezone.utc).isoformat() for sha, at in (line.split() for line in
              git("log", "--no-walk", "--stdin", "--format=%H %ct", cwd=repo, input=fed).stdout.splitlines())}
    reviewing = {row["slug"] for row in live if row["role"] == "reviewer"}

    def standing(one):
        family = families.get(one["path"])
        latest = family["latest"] if family else one["path"]
        own, slug = rounds.get(latest, {}), slugify(Path(latest).stem)
        title = re.search(r"^# (\S.*)$", own.get("text", ""), re.M)
        merges = [stamps.get(shas[p]["merged"]) for p in family["members"] if rounds[p]["merged"]] if family else []
        picked = bool(family and not merges and any(rounds[path]["picked"] for path in family["members"]))
        cut = bool(family and own["cut"] and family["finished"] and not family["complete"])
        return dict(number=one["number"], order=one["path"], latest=slug, round=own.get("round", 1),
                    title=title[1].strip() if title else one["sentence"] or slug, merged=bool(merges),
                    merged_at=max(filter(None, merges), default=None), cut=cut,
                    stalled=(repo / ".ceo" / "stalls" / f"{slug}.json").exists(), picked=picked,
                    stage="" if merges or picked or cut else "building" if own.get("phase") == "running" else
                    "in review" if slug in reviewing else own.get("state") or "queued")
    def state(one):  # an order's word on a map: landed as the plan counts it, else the wave's stage while it is not stalled
        done = families.get(one["order"], {}).get("complete")
        return "cut" if one["cut"] else "landed" if done else one["stage"] if one["stage"] in (
            "building", "in review", "queued") and not one["stalled"] else "held"
    times = {path: filed.get(path) or (repo / path).stat().st_mtime for path in plans}  # filed on main, else written
    kept, orders, seen, every = [], [], set(), []
    for at, path in enumerate(sorted(plans, key=lambda path: (times[path], path), reverse=True)):
        listed = [standing(one) for one in plans[path]["orders"]]
        rows = [dict(number=one["number"], title=one["title"], state=state(one), plan=path, merged_at=one["merged_at"])
                for one in listed]
        landed = sum(row["state"] == "landed" for row in rows)
        cut = sum(one["cut"] for one in listed)
        every.append(dict(plan=path, title=plans[path]["title"], orders=len(listed), landed=landed, cut=cut, rows=rows,
                          building=sum(one["stage"] == "building" for one in listed),
                          merged_at=max(filter(None, (one["merged_at"] for one in listed)), default=None)))
        if at and landed + cut == len(listed):
            continue  # an older plan settled through, merged, picked, landed by hand or cut, is no longer the wave
        kept.append(dict(plan=path, title=plans[path]["title"],
                         filed=datetime.fromtimestamp(times[path], timezone.utc).isoformat()))
        for one in listed:  # a family once, at the first place met, whichever of its rounds a plan lists
            if one["latest"] not in seen:
                seen.add(one["latest"])
                orders.append(dict(one, plan=path))
    return dict(plans=kept, orders=orders, every=every)

def status_file(repo, name, host=None):
    """The status file of the CEO name of repo, which is read and never written."""
    live = agents(repo)
    found = wave(repo, live)
    rows = {one["plan"]: one.pop("rows") for one in found["every"]}  # for the maps; the wave does not carry them
    pieces = proof(repo)  # every row, so a quiet line's proof never drops out of a busy file's newest 50
    return dict(ceo=name, host=host or socket.gethostname().split(".")[0], time=now(), last_tick=last_tick(repo),
                status={"rows": desk.rows(repo), "agents": live, "awake": awake(repo),  # as `status --json`
                        "memory": desk.memory(repo)},
                wave=found, maps=list(maps(repo, found["every"], rows, pieces)), bells=rung(repo),
                unreadable=unreadable(repo), proof=pieces[:50], spent=spent(repo))

def spent(repo):
    """The newest sign of the last half hour that the login is spent, {"at", "back"}, else None: a probe that met a usage
    limit, back its words after "resets " (1 to 40 characters), or a floor's refusal; never the probe's command or words."""
    probes = [(at, re.search(r"\bresets (.{0,39}[^.\s])\.?$", why)) for at, why in [
        one for one in read_json(repo / ".ceo" / "login.json").values() if isinstance(one, list) and len(one) == 2]
        if isinstance(at, (int, float)) and isinstance(why, str) and LOGIN_LIMIT.search(why)]
    floors = [(path.stat().st_mtime, None) for path in (repo / ".ceo" / "ready").glob("*.json")
              if " quota is at " in str(read_json(path).get("reason"))]
    now = datetime.now(timezone.utc).timestamp()  # a future-dated sign is none of the last half hour
    at, back = max((one for one in probes + floors if one[0] <= now), key=lambda one: one[0], default=(0, None))
    if now - at < 1800:
        return dict(at=datetime.fromtimestamp(int(at), timezone.utc).isoformat(), back=back and back[1])

def proof(repo):
    """Every row of .ceo/proof.jsonl whose five keys hold one line of 1 to 300 characters and a time, newest first, its
    `result` copied when it says passed or failed; a row whose `result` says anything else is no row."""
    rows = [{key: one[key] for key in (*PROOF, "result") if key in one} for one in events(repo, "proof.jsonl")[0] if utc(
        one.get("at")) and one.get("result", "passed") in ("passed", "failed") and all(isinstance(one.get(key), str) and len(
            one[key]) <= 300 and one[key].splitlines() == [one[key]] for key in PROOF)]
    return sorted(rows[::-1], key=lambda one: utc(one["at"]), reverse=True)  # of one time, the later line first

def maps(repo, every, rows, pieces):
    """Each intent on the main the stall watch reads, the open first, and the stages its `## Map` draws, in order: done
    once each plan a stage names settled (every order it lists landed or cut), else running while one filed is not.
    A stage lists `orders`: the rows of each plan it names, or, while one is not filed, the `  - ` lines under it. Its
    `proof` is each `- ` line naming no plan, standing by the newest of pieces naming this stage's title and that line:
    failed or passed by its `result`, else not yet run; `proven` is failed if one failed, else not yet run if one has no
    row, else passed, and none when the stage draws no such line. Its `words` are its text after its `# ` title line (from its
    start when it has none) up to its first `## ` line, stripped."""
    main, tree, _ = open_intents(repo)
    closed = {path[:-7] + ".md" for path in tree if path.endswith(".closed")}
    for path in sorted(filter(re.compile(r"intents/[^/]+\.md").fullmatch, tree), key=lambda one: (one in closed, one)):
        text, stages = git("show", f"{main}:{path}", cwd=repo, encoding="utf-8", errors="replace").stdout, []
        drawn = MAP.search(text)
        for chunk in re.split(r"^### ", drawn[1] if drawn else "", flags=re.M)[1:]:
            title, *lines = chunk.split("\n")
            named = []  # each `- ` line's name, sentence and the `  - ` sentences under it
            for line in lines:
                if line.startswith("- "):
                    named.append([*(part.strip() for part in line[2:].partition(" — ")[::2]), []])
                elif named and (need := re.fullmatch(r"  - (\S.*)", line)):
                    named[-1][2].append(need[1].strip())
            plans = [next((dict(one, stands="filed", rows=rows[name]) for one in every if one["plan"] == name), None) or dict(
                plan=name, title=sentence, orders=len(needs), landed=0, cut=0, building=0, merged_at=None,
                stands="drafted" if (repo / "drafts" / name).exists() else "planned",  # a draft is never opened
                rows=[dict(number=None, title=need, state="not filed", plan=name, merged_at=None) for need in needs])
                for name, sentence, needs in named if re.fullmatch(r"plans/[^/\s]+\.md", name)]
            orders = [row for one in plans for row in one.pop("rows")]
            left = [one["stands"] for one in plans if not 0 < one["orders"] == one["landed"] + one["cut"]]
            state = "running" if "filed" in left else "ahead" if left or not plans else "done"
            lines = [name for name, *_ in named if not re.fullmatch(r"plans/[^/\s]+\.md", name)]
            proved = [dict(line=line, row=next((one for one in pieces if (one["stage"], one["department"]) == (
                title.strip(), line)), None)) for line in lines]
            for one in proved:
                one["state"] = one["row"].get("result", "passed") if one["row"] else "not yet run"
            said = {one["state"] for one in proved}
            proven = next((word for word in ("failed", "not yet run") if word in said), "passed" if said else "none")
            stages.append(dict(title=title.strip(), plans=plans, departments=lines, proof=proved, proven=proven,
                               state=state, orders=orders,
                done_at=max((one["merged_at"] for one in plans if state == "done" and one["merged_at"]), default=None)))
        title, head = re.search(r"^# (.*)$", text, re.M), re.split(r"^## ", text, maxsplit=1, flags=re.M)[0]
        yield dict(intent=path, title=title[1].strip() if title else Path(path).stem, open=path not in closed, stages=stages,
                   words=head[title.end() if title and title.end() <= len(head) else 0:].strip())

def unreadable(repo):
    """The files of .ceo/*/*.json and .ceo/runs/*/*.json that hold no JSON object, which read_json reads as none."""
    paths = {*repo.glob(".ceo/*/*.json"), *repo.glob(".ceo/runs/*/*.json")}
    return sorted(str(path.relative_to(repo)) for path in paths if path.is_file() and read_json(path, None) is None)

def rung(repo):
    """The bells ring() wrote in the last day, the newest first."""
    found = [read_json(path) for path in (repo / ".ceo" / "bells").glob("*.json")]
    day = datetime.now(timezone.utc) - timedelta(days=1)
    return sorted((one for one in found if (utc(one.get("time")) or day) > day), key=lambda one: utc(one["time"]),
                  reverse=True)

def named(name):
    if name.strip().lower() == "all": raise Refused("no CEO can be named all, which the desk reads as no CEO")
    return name

def main(args):
    """`ceo.py board --name <ceo>`: the CEO's status file, run in its project."""
    name = named(args.name)  # before the repository is looked for, so the name is refused anywhere
    text = json.dumps(status_file(toplevel(), name, args.host), indent=2, ensure_ascii=False)
    text = text.encode("utf-8", "backslashreplace").decode() + "\n"  # a lone surrogate a row said as \ud800 stays escaped
    write_whole(Path(args.out), text) if args.out else sys.stdout.write(text)
    return 0
