"""No wait but the owner's taste, a blocker or his try outlives its deadline: past stall_minutes, any other waiting
row is moved aside, kept whole, so the stall clock runs again and the decider takes the stop and must end it."""
from ceo_status import *
KEPT = ("taste", "blocker", "try")  # the kinds that reach the owner (809): each waits for him, however old


def minutes(repo, key="stall_minutes", default=45):
    """ceo.toml's key, default when it names none or none that counts: stall_minutes 45 (the stall watch says so itself)."""
    with contextlib.suppress(Refused, OSError):
        found = settings(repo).get(key, default)
        if not isinstance(found, bool) and isinstance(found, (int, float)) and 0 <= found < float("inf"):
            return found
    return default


def asked_at(path, row):
    """When the row was asked, in Unix seconds: its `time`, else its file's change when that cannot be read."""
    with contextlib.suppress(ValueError, TypeError, OverflowError):
        when = datetime.fromisoformat(row.get("time"))
        return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()
    return path.stat().st_mtime


def kept(slug, row):
    """Whether row waits past its deadline: an ask of the owner's own kind, or a kernel cap notice (its own clock)."""
    return (asks_owner(row) and row.get("kind") in KEPT) or row.get("decision") in (f"join-cap-{slug}", f"round-cap-{slug}")


def set_aside(repo, slug, since):
    """Whether a wait of slug's, asked at or after since (an ISO time, a run's end), was set aside past its deadline:
    its question was put once and is the decider's now, so whatever asked it does not ask it again."""
    for path in (repo / ".ceo" / "waiting" / "expired").glob(f"{glob.escape(slug)}-*.json"):
        if re.fullmatch(re.escape(slug) + r"-\d{8}T\d{12}Z\.json", path.name) and isinstance(row := read_json(path, None), dict):
            with contextlib.suppress(OSError, ValueError, TypeError, OverflowError):
                if not since or asked_at(path, row) >= datetime.fromisoformat(since).timestamp():
                    return True
    return False


def aside(repo, at=None):
    """Move every waiting row past stall_minutes but the kept ones to .ceo/waiting/expired/<slug>-<UTC time>.json,
    each with a `moving` event naming why; return the slugs moved. Nothing is deleted. It never waits, since every pass of
    the tick begins here: while another holds .ceo/asks.lock it moves nothing, and the next pass looks again."""
    if (lock := claim(repo / ".ceo" / "asks.lock")) is None:
        return []
    with os.fdopen(lock):
        folder, at, moved = repo / ".ceo" / "waiting", time.time() if at is None else at, []
        limit = minutes(repo) * 60
        for path in sorted(folder.glob("*.json")):
            slug = path.stem
            try:
                row = waiting_row(path) if isinstance(read_json(path, None), dict) else {}
                if kept(slug, row) or at - asked_at(path, row) <= limit:
                    continue
                stamp = datetime.fromtimestamp(at, timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                (aside_folder := folder / "expired").mkdir(exist_ok=True)
                target = aside_folder / f"{slug}-{stamp}.json"
                if target.exists():
                    continue  # one move a slug an instant: the next pass takes it
                os.rename(path, target)
            except OSError:
                continue  # gone meanwhile, or unreadable now: the next pass looks again
            moved.append(slug)
            said = row.get("question") if isinstance(row.get("question"), str) else "an unreadable row"
            event(repo, "moving", slug, f"{slug}: its wait passed its deadline of {minutes(repo):g} minutes and is no taste, "
                                        f"blocker or try: set aside as .ceo/waiting/expired/{target.name}, so its clock "
                                        f"runs again and the decider ends it: {' '.join(said.split())[:300]}")
    return moved
