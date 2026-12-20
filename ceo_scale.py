"""Code line scale: count top-level non-test Python lines against code_limit and file one slimming order per merge."""
import io
import os
import re
import stat
import subprocess
from pathlib import Path

from ceo_records import (Refused, git, intent_texts, listed, order_families, order_snapshot, parse_order,
                         parse_settings, read_json, record_on_main, rev, routine_text, settings, source_orders,
                         unstartable, write_json)
from ceo_serves import KEY_TEXT, SERVES_LINE, fence_next, lineage_root, map_keys, map_plans, root_serves, serves_of

DEFAULT_LIMIT = 6700
DEFAULT_SERVES = "on top"
SCALE_KEYS = ("code_limit", "code_limit_serves")
SLIM_ORDER = re.compile(r"orders/\d+-slim-code\.md")
SHA_TEXT = re.compile(r"[0-9a-fA-F]{4,64}")
INTENT_REF = r"intents/[A-Za-z0-9][A-Za-z0-9._-]*\.md"
KEY_ONE = re.compile(rf"(?<![a-z0-9-])#({KEY_TEXT})(?![a-z0-9-])")
KEY_LIST = rf"(?<![a-z0-9-])#{KEY_TEXT}(?![a-z0-9-])`?(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+)`?#{KEY_TEXT}(?![a-z0-9-])`?)*"
STEP_FORWARD = re.compile(rf"(?<![\w/.-])({INTENT_REF})(?![\w/-]|\.\w)`?(?:'s)?\s*\(?`?({KEY_LIST})")
STEP_REVERSE = re.compile(rf"({KEY_LIST})\s+(?:of|in)\s+`?({INTENT_REF})(?![\w/-]|\.\w)")


def code_limit(repo, conf=None):
    """Positive integer code_limit from ceo.toml, defaulting to DEFAULT_LIMIT."""
    limit = (conf if conf is not None else settings(Path(repo))).get("code_limit", DEFAULT_LIMIT)
    if type(limit) is not int or limit < 1:
        raise Refused("code_limit in ceo.toml must be a positive integer")
    return limit


def code_serves(repo, conf=None):
    """Validated Serves: header value from code_limit_serves in ceo.toml, defaulting to 'on top'."""
    serves = (conf if conf is not None else settings(Path(repo))).get("code_limit_serves", DEFAULT_SERVES)
    if not isinstance(serves, str):
        raise Refused("code_limit_serves in ceo.toml must be a string")
    serves = serves.strip()
    hit = SERVES_LINE.fullmatch(f"Serves: {serves}")
    if not hit or hit[2] and hit[3] != "part":
        raise Refused("code_limit_serves in ceo.toml must be 'on top', 'intents/<name>.md on top', or 'intents/<name>.md #<key> part'")
    return serves


def count_disk(repo):
    """Return (newline_count, has_py) for top-level regular non-test *.py files on disk."""
    lines, has_py = 0, False
    for entry in Path(repo).iterdir():
        if not (entry.name.endswith(".py") and not entry.name.startswith("test_")):
            continue
        try:
            info = entry.lstat()
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode):
            has_py = True
            lines += entry.read_bytes().count(b"\n")
    return lines, has_py


def tree_rows(repo, ref):
    """(mode, kind, oid, path) of each direct child in git tree ref, refused when git cannot read the tree."""
    tree = git("ls-tree", "-z", ref, cwd=repo, text=False)
    if tree.returncode:
        raise Refused(f"cannot read tree {ref}")
    rows = []
    for entry in filter(None, tree.stdout.split(b"\0")):
        meta, raw_path = entry.split(b"\t", 1)
        rows.append((*meta.decode("ascii").split(), os.fsdecode(raw_path)))
    return rows


def blob_bytes(repo, oid):
    """Bytes of git blob oid, refused when git cannot read it."""
    raw = git("cat-file", "blob", oid, cwd=repo, text=False)
    if raw.returncode:
        raise Refused(f"cannot read blob {oid}")
    return raw.stdout


def count_tree(repo, ref):
    """Return (newline_count, has_py) for top-level regular non-test *.py blobs in git tree ref."""
    oids = []
    for mode, kind, oid, path in tree_rows(repo, ref):
        if kind == "blob" and mode in ("100644", "100755") and "/" not in path and path.endswith(".py") and not path.startswith("test_"):
            oids.append(oid)
    if not oids:
        return 0, False
    found = subprocess.run(["git", "cat-file", "--batch"], cwd=repo, capture_output=True,
                           input="".join(f"{oid}\n" for oid in oids).encode())
    data, lines = io.BytesIO(b"" if found.returncode else found.stdout), 0
    for oid in oids:
        head = data.readline().split()
        if len(head) == 3 and head[2].isdigit():
            raw = data.read(int(head[2]))
            data.read(1)
        else:
            raw = blob_bytes(repo, oid)
        lines += raw.count(b"\n")
    return lines, True


def reading(repo):
    """Return {'lines': lines, 'limit': limit}, or None when neither code_limit nor top-level *.py exists."""
    conf = settings(Path(repo))
    lines, has_py = count_disk(repo)
    if "code_limit" not in conf and not has_py:
        return None
    return {"lines": lines, "limit": code_limit(repo, conf)}


def open_slim(orders, families):
    """Whether any slimming order or its fix, join, or revision lineage is still open."""
    return any(SLIM_ORDER.fullmatch(lineage_root(orders, path)) and not families[path]["finished"] for path in orders)


def cleanup_steps(text):
    """(intent, key) steps declared in an order's header (outside Serves:) or Goal section."""
    lines, section, fence = [], "", ""
    for line in text.splitlines():
        if (nxt := fence_next(fence, line)) != fence:
            fence = nxt
            continue
        if fence:
            continue
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if section == "" and not line.startswith("Serves:") or section == "Goal":
            lines.append(line)
    body = "\n".join(lines)
    found = []
    for match in STEP_FORWARD.finditer(body):
        found.extend((match[1], key) for key in KEY_ONE.findall(match[2]))
    for match in STEP_REVERSE.finditer(body):
        found.extend((match[2], key) for key in KEY_ONE.findall(match[1]))
    return list(dict.fromkeys(found))


def declared_cleanups(orders, paths):
    """(intent, key) cleanup steps declared on paths or their REPLACES/Revises ancestors."""
    found = []
    for start in sorted(paths):
        cur, seen = start, set()
        while cur in orders and cur not in seen:
            seen.add(cur)
            if steps := cleanup_steps(orders[cur]["text"]):
                found.extend(steps)
                break
            cur = orders[cur].get("replaces") or orders[cur].get("revises", "")
    return list(dict.fromkeys(found))


def commit_on(repo, base, said, seen):
    """Full commit SHA of said when it is a valid commit reachable from base, else ''."""
    if not (isinstance(said, str) and SHA_TEXT.fullmatch(said)):
        return ""
    if said not in seen:
        full = rev(repo, said)
        seen[said] = full if full and git("merge-base", "--is-ancestor", full, base, cwd=repo).returncode == 0 else ""
    return seen[said]


def row_commit(repo, base, row, seen):
    """Full commit SHA of row's merged or landed-by-hand commit on base, else ''."""
    return commit_on(repo, base, row.get("merged"), seen) or commit_on(repo, base, row.get("hand"), seen)


def step_open(repo, base, orders, steps, seen, cache=None):
    """Whether any declared (intent, key) step is open on base."""
    if not steps:
        return False
    intent_files = source_orders(repo, base, cache, "intents")
    intents = intent_texts(repo, intent_files)
    live = set()
    for intent_path, key in steps:
        if intent_path not in intents or f"{intent_path[:-3]}.closed" in intent_files:
            continue
        pieces = [words for _, items in map_plans(intents[intent_path]) for words, k in items if k == key]
        if len(pieces) == 1 and not (len(pieces[0]) > 4 and pieces[0][:2] == pieces[0][-2:] == "~~"):
            live.add((intent_path, f"#{key}"))
    if not live:
        return False
    served = serves_of(orders, intents)["orders"]
    for path, row in orders.items():
        ans = served.get(path, {})
        target = (ans.get("intent"), ans.get("line"))
        if ans.get("serves") == "line" and ans.get("ends") == "finishes" and target in live and row_commit(repo, base, row, seen):
            live.discard(target)
            if not live:
                return False
    return bool(live)


def slim_held(repo, base, orders, families, lines, limit, cache=None):
    """Whether a completed slimming family that ended over its limit holds back a new slimming order on base."""
    slim_members = {m for path in orders if SLIM_ORDER.fullmatch(lineage_root(orders, path))
                    for m in families[path]["members"]}
    seen, landed = {}, {}
    for path in slim_members:
        if sha := row_commit(repo, base, orders[path], seen):
            landed.setdefault(sha, []).append(path)
    if not landed:
        return False
    if len(landed) == 1:
        last_sha = next(iter(landed))
    else:
        last_sha = git("rev-list", "-n", "1", "--topo-order", *sorted(landed), "--", cwd=repo).stdout.strip()
        if not last_sha or last_sha not in landed:
            return False
    reached, _ = count_tree(repo, last_sha)
    try:
        landed_conf = tree_settings(repo, last_sha)
        if "code_limit" not in landed_conf:
            landed_conf = snapshot_settings(repo, last_sha)
        landed_limit = code_limit(repo, landed_conf)
    except Refused:
        landed_limit = limit
    if reached <= landed_limit:
        return False
    return lines <= reached or step_open(repo, base, orders, declared_cleanups(orders, landed[last_sha]), seen, cache)


def sweep_held(repo, at, orders, families, cache=None):
    """Whether the newest slimming family ended by a cut while a step sharing a Map plan line with a step any slimming
    order declares is still open on at."""
    roots = {root for path in orders if SLIM_ORDER.fullmatch(root := lineage_root(orders, path))}
    if not roots:
        return False
    newest = families[max(roots, key=lambda root: int(re.search(r"(\d+)-slim-code", root)[1]))]
    if not newest["finished"] or newest["complete"]:
        return False
    named = declared_cleanups(orders, {member for root in roots for member in families[root]["members"]})
    intents = intent_texts(repo, source_orders(repo, at, cache, "intents")) if named else {}
    steps = set(named)
    for intent_path, key in named:
        for _, pieces in map_plans(intents.get(intent_path, "")):
            if key in (keys := [k for _, k in pieces]):
                steps.update((intent_path, k) for k in keys if k)
    return step_open(repo, at, orders, sorted(steps), {}, cache)


def latest_merge(repo, ref):
    """Newest first-parent merge commit on ref, or empty string when none exists."""
    found = git("rev-list", "--first-parent", "--merges", "-n", "1", ref, cwd=repo)
    return found.stdout.strip() if found.returncode == 0 else ""


def slim_order(repo, base, lines, limit, merge, serves):
    """Build and validate (path, text) for the next slimming order on base."""
    numbers = re.findall(r"^(?:drafts/)?orders/(\d+)-", listed(repo, base, "orders", "drafts/orders"), re.M)
    path = f"orders/{max(map(int, numbers), default=0) + 1:03d}-slim-code.md"
    fills = {"limit": str(limit), "serves": serves, "merge": merge, "lines": str(lines), "over": str(lines - limit)}
    filled = routine_text(repo, base, "routines/slim.md", fills)
    try:
        conf = settings(Path(repo))
    except Refused:
        conf = {}
    worker = ""
    for name in ("neon-high", "opus-high"):
        if f"workers.{name}" in conf and not unstartable(repo, filled.replace("<worker>", f"\n## Worker\n{name}\n")):
            worker = f"\n## Worker\n{name}\n"
            break
    made = filled.replace("<worker>", worker)
    parse_order(made)
    return path, made


def tree_entry(repo, tree_ref, name):
    """Direct child (mode, kind, oid) matching name in git tree_ref, or None when absent."""
    for mode, kind, oid, path in tree_rows(repo, tree_ref):
        if path == name:
            return mode, kind, oid
    return None


def repo_parts(repo, parts, start, hops):
    """(repo_relative_parts, hops) when walking parts from start enters repo, or (None, hops)."""
    try:
        root = Path(repo).resolve(strict=True)
    except (OSError, RuntimeError):
        return None, hops
    cur, queue = start, list(parts)
    if cur == root:
        return queue, hops
    while queue:
        piece = queue.pop(0)
        if piece in (".", ".."):
            if not cur.is_dir():
                return None, hops
            if piece == "..":
                cur = cur.parent
        else:
            nxt = cur / piece
            try:
                info = nxt.lstat()
            except OSError:
                return None, hops
            if stat.S_ISLNK(info.st_mode):
                hops += 1
                if hops > 40:
                    return None, hops
                try:
                    link = os.readlink(nxt)
                except OSError:
                    return None, hops
                if not link or "\0" in link:
                    return None, hops
                if link.startswith("/"):
                    cur = Path("/")
                extra = [part for part in link.split("/") if part]
                if not queue and link.endswith("/"):
                    extra.append(".")
                queue = extra + queue
                if cur == root:
                    return queue, hops
                continue
            cur = nxt
        if cur == root:
            return queue, hops
    return None, hops


def tree_blob(repo, ref, path="ceo.toml"):
    """Bytes of regular blob at path in git tree ref, following repo-internal symlinks, or None."""
    if not path or path.startswith("/") or path.endswith("/") or "\0" in path:
        return None
    stack, parts, hops = [ref], [part for part in path.split("/") if part], 0
    while parts:
        part = parts.pop(0)
        if part == ".":
            if not parts:
                return None
            continue
        if part == "..":
            if len(stack) == 1:
                hops += 1
                if hops > 40:
                    return None
                try:
                    parent = Path(repo).resolve(strict=True).parent
                except (OSError, RuntimeError):
                    return None
                rel, hops = repo_parts(repo, parts, parent, hops)
                if rel is None:
                    return None
                stack, parts = [ref], rel
                continue
            stack.pop()
            continue
        found = tree_entry(repo, stack[-1], part)
        if found is None:
            return None
        mode, kind, oid = found
        if mode == "120000" and kind == "blob":
            hops += 1
            if hops > 40:
                return None
            target = os.fsdecode(blob_bytes(repo, oid))
            if not target or "\0" in target or (not parts and target.endswith("/")):
                return None
            if target.startswith("/"):
                rel, hops = repo_parts(repo, [piece for piece in target.split("/") if piece], Path("/"), hops)
                if rel is None:
                    return None
                stack, parts = [ref], rel + parts
            else:
                parts = [piece for piece in target.split("/") if piece] + parts
            continue
        if parts:
            if kind != "tree":
                return None
            stack.append(oid)
            continue
        if kind != "blob" or mode not in ("100644", "100755"):
            return None
        return blob_bytes(repo, oid)
    return None


def tree_settings(repo, ref):
    """Settings parsed from ref's ceo.toml (following tracked symlinks), or {} when absent."""
    raw = tree_blob(repo, ref, "ceo.toml")
    return parse_settings(raw.decode("utf-8", "replace")) if raw is not None else {}


def snapshot_settings(repo, ref):
    """Settings for commit ref: ref's ceo.toml (following tracked symlinks), with disk fallback for keys unset in ref and HEAD."""
    ref_sha = rev(repo, ref)
    conf = tree_settings(repo, ref_sha or ref)
    missing = [key for key in SCALE_KEYS if key not in conf]
    if not missing:
        return conf
    for _ in range(3):
        head_before = rev(repo, "HEAD")
        disk_err = None
        try:
            disk = settings(Path(repo))
        except Refused as err:
            disk, disk_err = None, err
        head_after = rev(repo, "HEAD")
        if head_before != head_after:
            continue
        if disk is None:
            if head_before and head_before == ref_sha:
                raise disk_err
            return conf
        wanted = [key for key in missing if key in disk]
        if not wanted:
            return conf
        if head_before and head_before == ref_sha:
            head = conf
        elif head_before:
            raw = tree_blob(repo, head_before, "ceo.toml")
            try:
                head = parse_settings(raw.decode("utf-8", "replace")) if raw is not None else {}
            except Refused:
                return conf
        else:
            head = {}
        for key in wanted:
            if key not in head:
                conf[key] = disk[key]
        return conf
    raise Refused("HEAD moved while reading ceo.toml")


def scale_moves(repo, main_ref, cache=None):
    """Weigh main once per merge against code_limit and file at most one open slimming order when over."""
    if not main_ref or not (base := rev(repo, main_ref)) or not (merge := latest_merge(repo, base)):
        return
    state_path = Path(repo) / ".ceo" / "scale.json"
    if read_json(state_path).get("merge") == merge:
        return
    cache = {} if cache is None else cache

    def weigh(at):  # (lines, limit, serves, whether a slimming order is owed) of main at commit at; None: no Python, no code_limit
        conf = snapshot_settings(repo, at)
        lines, has_py = count_tree(repo, at)
        if "code_limit" not in conf and not has_py:
            return None
        limit, serves = code_limit(repo, conf), code_serves(repo, conf)
        if lines <= limit:
            return lines, limit, serves, False
        orders = order_snapshot(repo, at, cache, disk=False)
        families = order_families(orders)
        owed = not (open_slim(orders, families) or slim_held(repo, at, orders, families, lines, limit, cache)
                    or sweep_held(repo, at, orders, families, cache))
        return lines, limit, serves, owed
    try:
        if (weighed := weigh(base)) is None:
            return
        if not weighed[3]:
            state_path.parent.mkdir(exist_ok=True)
            write_json(state_path, {"merge": merge, "lines": weighed[0], "limit": weighed[1]})
            return
        recorded = [None, None, None]

        def change(fresh_base):
            fresh_merge = latest_merge(repo, fresh_base)
            if not fresh_merge or read_json(state_path).get("merge") == fresh_merge:
                recorded[:] = [None, None, None]
                return None
            if (fresh := weigh(fresh_base)) is None:
                recorded[:] = [None, None, None]
                return None
            fresh_lines, fresh_limit, fresh_serves, owed = fresh
            if not owed:
                recorded[:] = [fresh_merge, fresh_lines, fresh_limit]
                return None
            intents = intent_texts(repo, source_orders(repo, fresh_base, cache, "intents"))
            keys = {p: map_keys(t) for p, t in intents.items()}
            path, text = slim_order(repo, fresh_base, fresh_lines, fresh_limit, fresh_merge, fresh_serves)
            checked = root_serves(path, text, keys)
            if checked.get("serves") is None:
                raise Refused(f"code_limit_serves: {checked['why']}")
            recorded[:] = [fresh_merge, fresh_lines, fresh_limit]
            return {path: text}, f"Scale: {path} filed ({fresh_lines:,} lines, over {fresh_limit:,})", path

        filed = record_on_main(repo, "the slimming order", change)
        if recorded[0]:
            state_path.parent.mkdir(exist_ok=True)
            write_json(state_path, {"merge": recorded[0], "lines": recorded[1], "limit": recorded[2]})
        if filed:
            print(f"ceo: scale: {filed} filed ({recorded[1]:,} lines, over {recorded[2]:,}).", flush=True)
    except Refused as why:
        print(f"ceo: scale: {why}.", flush=True)
