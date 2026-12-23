"""The architect: reads a clean copy of main once a week and proposes one part to remove as a draft order."""
import contextlib, itertools, re, tempfile, unicodedata
from pathlib import Path
import ceo_decisions, ceo_movers, ceo_orders, ceo_ruling, ceo_serves, ceo_staff, ceo_train, ceo_workspace
from ceo_base import Refused, blob, git, rev, slugify, unlock
NAME, NOTHING, PROBE_CLOCK = "architect", "Nothing this week:", 300
REMOVES, ORDER_BODY = re.compile(r"^Removes:(.*)$", re.M), re.compile(r"^(?:## (?:Goal|Done when|Not asked)|Removes:)", re.M)
SYMBOL = re.compile(r"(?:--?[A-Za-z0-9]|[.#][A-Za-z_]|[A-Za-z_])[A-Za-z0-9_-]*(?:(?:\.|::)[A-Za-z0-9_-]+)*")
def removes_of(text):
    return [" ".join(v.split()) for v in REMOVES.findall(text.split("\n## ", 1)[0])]
def history(repo, base):
    """(named_before, open_orders) from main's book, main's orders and .ceo/decisions/."""
    orders = ceo_orders.order_snapshot(repo, base, disk=False)
    families, named = ceo_orders.order_families(orders), []
    settled = {e["order"]: e for e in ceo_decisions.entries(blob(repo, base, "decisions.md")) if ceo_movers._settled(e) and e["order"].startswith("drafts/orders/")}
    for _, e, s, _ in sorted(ceo_movers._applied_index(repo)[0].values(), key=lambda one: one[3]):
        if ceo_movers._settled(e) and (key := s.get("draft") or e.get("order")): settled[key] = e
    for row in ceo_staff.runs(repo, base):
        draft, (part, _, title) = row["artifact"], row["result"].partition(" — ")
        if row["staff"] != NAME or row["exit"] != 0 or not (isinstance(draft, str) and draft.startswith("drafts/orders/") and part): continue
        e = settled.get(draft, {})
        filed = (e.get("filed") if e.get("filed") in orders else next((p for p in sorted(orders) if p.endswith(f"-{Path(draft).name}")), None)
                 or next((p for p in sorted(orders) if removes_of(orders[p]["text"]) == [part]), None))
        fam = families[filed] if filed else None
        outcome = ("merged" if fam["complete"] else "cut" if fam["finished"] else "open") if fam else ("set aside" if e else "unfiled draft" if (repo / draft).is_file() else "removed")
        why = blob(repo, base, str(Path(fam["latest"]).with_suffix(".cut"))).strip() if outcome == "cut" else e.get("reason", "") if outcome == "set aside" else ""
        named.append({"part": part, "title": title, "outcome": outcome, **({"order": fam["latest"]} if fam else {}), **({"reason": why} if why else {})})
    return named, [{"path": p, "title": ceo_serves.order_title(orders[p]["text"])} for p in sorted({f["latest"] for f in families.values() if not f["finished"]})]
def checked_part(repo, base, answer, prior):
    """The normalized part of answer's single `Removes:` line, verified on base and unseen in prior; else Refused."""
    found = removes_of(answer)
    if len(found) != 1 or not found[0] or any(c in found[0] for c in ",;") or len(tokens := found[0].split()) > 2: raise Refused("its order needs one Removes: line naming one part")
    path, sym = tokens[0].removeprefix("./").rstrip("/"), tokens[1] if len(tokens) == 2 else ""
    held = lambda p: git("cat-file", "-t", f"{base}:{p}", cwd=repo).stdout.strip()
    if not path or path.startswith("/") or ".." in path.split("/") or path == "." or (kind := held(path)) not in ("blob", "tree"): raise Refused(f"main does not hold {tokens[0]}")
    if sym and (kind != "blob" or not SYMBOL.fullmatch(sym) or held(sym.removeprefix("./")) in ("blob", "tree")
                or not all(piece in blob(repo, base, path) for piece in ([sym] if sym.startswith("-") else re.split(r"(?<=.)(?:\.|::)", sym)))): raise Refused(f"main does not hold one part {found[0]}")
    part, seen = f"{path} {sym}".strip(), {one["part"] for one in prior}
    if part in seen or path in seen or not sym and any(p.split()[0] == path for p in seen): raise Refused(f"it named {part} before")
    return part
def write_draft(repo, base, title, text):
    """Write text to one new untracked file under drafts/orders/, returning its relative path."""
    (repo / "drafts" / "orders").mkdir(parents=True, exist_ok=True)
    stem, data = slugify(title)[:60].rstrip("-") or NAME, (text + "\n" * (not text.endswith("\n"))).encode()
    for n in itertools.count(1):
        rel = f"drafts/orders/{stem}{'' if n == 1 else f'-{n}'}.md"
        if git("cat-file", "-e", f"{base}:{rel}", cwd=repo).returncode:
            with contextlib.suppress(FileExistsError):
                ceo_movers._write_new(repo / rel, data)
                return rel
def run(repo, told, fields, brief, why, timeout, keep):
    """Ask the architect in a clean copy of main, check its answer, and save one new draft."""
    if not (base := rev(repo, ceo_staff.main_ref(repo))): return 1, "main has no commits yet", None, True
    prior, open_ = history(repo, base)
    found = {"project": str(repo), "records": str(repo / ".ceo"), "minutes": max(1, round(timeout / 60)), "named_before": prior, "open_orders": open_}
    with tempfile.TemporaryDirectory() as away:
        if trouble := ceo_workspace.clone(repo, base, copy := Path(away) / "copy", keep[0]): return 1, f"a clean copy of main could not be made: {trouble}"[:ceo_staff.RESULT_CAP], None, True
        try: code, answer, err = ceo_staff.ask(repo, told, NAME, fields, base, brief, found, timeout, keep, cwd=copy)
        finally: unlock(copy)
    if answer is None: return code, err, None, True
    lines, fence = re.split(r"\r\n?|\n", answer.strip()), ""
    try:
        if (tail := lines[-1].strip()).startswith(NOTHING):
            if tail.splitlines() != [tail] or not tail[len(NOTHING):].strip(): raise Refused("its 'Nothing this week:' answer must be one sentence with a reason")
            return 0, "".join(" " if unicodedata.category(c) == "Cc" else c for c in tail).strip()[:ceo_staff.RESULT_CAP], None, False
        heads = [i for i, line in enumerate(lines) if not (fence := ceo_serves.fence_next(fence, line)) and line.startswith("# ")]
        if not heads or re.search(r"[\ud800-\udfff\x00]", answer := "\n".join(lines[heads[-1]:]).strip()): raise Refused("its answer is neither an order nor 'Nothing this week:'")
        if any(ORDER_BODY.search("\n".join(lines[i:j])) for i, j in zip(heads, heads[1:])) or any(line.strip().startswith(NOTHING) for line in lines[:heads[-1]]): raise Refused("its answer names more than one order")
        title, part = ceo_orders.parse_order(answer)[0], checked_part(repo, base, answer, prior)
        ceo_decisions.startable(repo, base, {f"orders/{ceo_train.free_number(repo, base):03d}-{NAME}.md": answer})
        ceo_ruling.probe(repo, base, answer, min(timeout, PROBE_CLOCK), red=True)
    except Refused as err:
        return 1, " ".join(str(err).split())[:ceo_staff.RESULT_CAP], None, True
    return 0, f"{part} — {title}"[:ceo_staff.RESULT_CAP], write_draft(repo, base, title, answer), False
