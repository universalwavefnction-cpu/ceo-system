"""The owner's glance at every project, as Rhythm's wall shows it: the lean cut of the calm column he approved on 2026-12-16
(design/2026-12-16-calm-column/shots/a-lean-wall.png), in the wall's ink, drawn from the board's status files (standard library
only; it imports no kernel module, as tools/phone.py does not).

On top are the three kinds that wait on him, pooled over every project, the longest waiting first: Try, Taste and Blocker.
Each lane shows its oldest item, the rest folded under its word; each line ends in one button named for its effect, a link
when the item carries one; a blocker's long act folds whole under its line. Below is one bar a project: its live intent's
whole percent merged of planned orders and how fresh its board's numbers are, its counts and growth in words on hover. At
the foot is one quiet stamp, the oldest check of the books counted, and the old CEOs folded away. Every text is escaped and
the page holds no script."""
import json
import re
import time
import unicodedata
from datetime import datetime, timezone
from html import escape as esc

STATES = {"building": "building", "stuck": "stuck", "next in line": "next", "built": "built"}
STAMP = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]{1,6}))?)?(?:\+00:00|Z)")  # now(any timespec)
MISSING = object()  # a key a book lacks
KINDS = (("try", "Try", "Open and try"), ("taste", "Taste", "Pick"), ("blocker", "Blocker", "Unblock"))
LATER = {"ask": "the-kernel-refuses-an-ask-that-is-not-taste-a-blocker-or-a-try",
         "need": "the-needs-list-holds-only-taste-a-blocker-or-a-try"}
# The narrowest pill (40vw of a 320 px phone less 24 px) holds 104 px, eight of the widest letters at 650 13px: a longer name
# folds whole and wrapped under its line with its whole question, so a press reads both where they are cut, with no hover.
SHORT = 8
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def whole(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def status(text):
    """The status file text holds, as the app's model.js `parsed` takes one, or None."""
    try:
        one = json.loads(text, parse_constant=int)  # int() refuses NaN and Infinity
    except (TypeError, ValueError, RecursionError):
        return None
    ok = isinstance(one, dict) and isinstance(one.get("ceo"), str) and one["ceo"]
    return one if ok and isinstance(one.get("status"), dict) and isinstance(one.get("wave"), dict) else None


def readable(b):
    """calm.js readable(): a book is drawn whole or not at all."""
    says, fixes = b.get("says", MISSING), b.get("fixes")
    return isinstance(b.get("intents"), list) and all(
            isinstance(i, dict) and isinstance(i.get("intent"), str) and isinstance(i.get("title"), str)
            and isinstance(i.get("state"), str) and i["state"] in STATES for i in b["intents"]) \
        and isinstance(b.get("needs"), list) and all(
            isinstance(n, dict) and isinstance(n.get("kind"), str) and isinstance(n.get("what"), str) for n in b["needs"]) \
        and (says is None or isinstance(says, dict) and isinstance(says.get("text"), str) and isinstance(says.get("at"), str)) \
        and (fixes is None or isinstance(fixes, dict) and all(whole(fixes.get(k)) for k in ("built", "building", "stuck")))


def instant(at):
    """at as a UTC datetime, to its microsecond, when STAMP fullmatches it and its fields make a real Gregorian date, else None."""
    try:
        *fields, second, part = STAMP.fullmatch(at).groups()
        return datetime(*map(int, fields), int(second or 0), int((part or "").ljust(6, "0")), tzinfo=timezone.utc)
    except (AttributeError, TypeError, ValueError):
        return None


def ago(at, now):
    """model.js ago(): how long before now (seconds) at (seconds) was, in its words."""
    minutes = int((now - at) // 60)
    if minutes < 1:
        return "under 1 min ago"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // (24 * 60)} days ago"


def freshness(at, now):
    """calm's freshness(): how fresh a board stamped at (a datetime or None) is at now (seconds), as (words, tone)."""
    if at is None:
        return "no time", "warm"
    if now - at.timestamp() < -60:
        return "clock ahead", "warm"
    minutes = int((now - at.timestamp()) // 60)
    if minutes < 60:  # a stamp up to a minute ahead reads as now
        return ago(at.timestamp(), now), "fresh"
    days = minutes // (24 * 60)
    return (f"{days} day{'s' * (days != 1)} ago" if days else f"{minutes // 60} h ago"), "warm"


def day(when):
    """model.js day(): "12 Dec", in the server's zone."""
    try:
        local = time.localtime(when.timestamp())
    except (ValueError, OverflowError, OSError):
        return ""
    return f"{local.tm_mday} {MONTHS[local.tm_mon - 1]}"


def link(value):
    """value when it is an http(s) link of at most 2,000 characters with no whitespace or control character, else None."""
    plain = isinstance(value, str) and len(value) <= 2000 and re.match(r"(?i)https?://", value)
    return value if plain and not any(c.isspace() or unicodedata.category(c)[0] == "C" for c in value) else None


def one_line(value):
    return value if isinstance(value, str) and value.strip() and len(value.splitlines()) == 1 else None


def items(ceo, one, b):
    """(kind, when or None, project, words, shows, act, source, what stands under a try: its CEO's use, then his words) of what waits on him."""
    rows = one["status"].get("rows")
    asks = [r for r in rows if isinstance(r, dict) and r.get("state") == "waiting"] if isinstance(rows, list) else []
    by_intent = {i["intent"]: i.get("wishes") for i in b["intents"]} if b else {}
    found = [(n["kind"], n.get("at"), n["what"], n, "need") for n in (b["needs"] if b else ())]
    found += [(r.get("kind"), r.get("since"), r.get("question"), r, "ask") for r in asks]
    kinds = {k for k, _, _ in KINDS}
    wishes = lambda src, k: [(w["said"], w["answer"]) for w in (by_intent.get(src.get("intent")) if k == "try" and isinstance(src.get("intent"), str) else ()) or ()
                             if isinstance(w, dict) and isinstance(w.get("said"), str) and isinstance(w.get("answer"), str)] if isinstance(
        by_intent.get(src.get("intent")) if k == "try" and isinstance(src.get("intent"), str) else (), list) else []
    use = lambda src, k: [("Used by its CEO", src["used"])] if k == "try" and isinstance(src.get("used"), str) and src["used"].strip() else []
    gold = [(k, instant(at), ceo, words, src.get("shows"), src.get("act"), whence, use(src, k) + wishes(src, k))
            for k, at, words, src, whence in found if k in kinds and isinstance(words, str)]
    return gold, len(gold) < len(found)


def lane(kind, word, label, found):
    """One kind's lane: its oldest line, the rest folded under its word; its word alone when nothing waits."""
    if not found:
        return f'<div class="lane"><div class="ln" data-k="{kind}"><span class="lk">{word}</span></div></div>'
    names = [(one_line(act) or label) if kind == "blocker" else label for _, _, _, _, _, act, _, _ in found]
    folds = len(found) > 1 or any(len(name) > SHORT for name in names) or any(ws for *_, ws in found)
    lines = []
    for n, ((_, _, ceo, words, shows, act, whence, ws), name) in enumerate(zip(found, names)):
        to = link(shows)
        pill = (f'<a class="pill" href="{esc(to)}" title="{esc(name)}">{esc(name)}</a>' if to else
                f'<button class="pill" type="button" disabled title="{esc(name)} · its link comes with {LATER[whence]}">{esc(name)}</button>')
        mark = " <i>▾</i>" if folds and not n else ""
        tag = "summary" if folds and not n else "div"
        whole_line = f'<div class="lx"><span class="lq">{esc(words)}</span><span class="la">{esc(name)}</span></div>'
        said = "".join(f'<p class="wi"><b>{esc(s)}</b> — {esc(a)}</p>' for s, a in ws)
        said_list = f'<div class="lx">{said}</div>' if said else ""
        lines.append(f'<{tag} class="ln{" sub" * bool(n)}" data-k="{kind}"><span class="lk">{word}{mark}</span><span class="lw">'
                     + '<span class="thumb"></span>' * (kind == "taste") + f'<span class="pj">{esc(ceo)}</span>'
                     f'<span class="lt" title="{esc(words)}">{esc(words)}</span></span>{pill}</{tag}>'
                     + whole_line * (len(name) > SHORT) + said_list)
    return f'<details class="lane">{"".join(lines)}</details>' if folds else f'<div class="lane">{lines[0]}</div>'


def newest(intent):
    """The latest merged_at among an intent's orders, as seconds, or None."""
    steps = intent.get("steps") if isinstance(intent.get("steps"), list) else []
    times = [instant(o.get("merged_at")) for s in steps if isinstance(s, dict) and isinstance(s.get("orders"), list)
             for o in s["orders"] if isinstance(o, dict)]
    return max((t.timestamp() for t in times if t), default=None)


def unproven(i):
    """The proof lines and unanswered words of his a built intent waits for: (its words, who moves it, what its failed run said last)."""
    lines = i.get("unproven") if isinstance(i.get("unproven"), list) else ()
    return [(p["line"], p["mover"] if p.get("mover") in ("kernel", "owner") else "CEO", p["said"] if isinstance(p.get("said"), str) else "")
            for p in lines if isinstance(p, dict) and isinstance(p.get("line"), str)]


def waits(i):
    """Whether a Map step (keyed, not built or dropped; or `unkeyed`) or a proof line waits: it keeps a merged-out intent live, after the rest."""
    steps = i.get("steps") if isinstance(i.get("steps"), list) else ()
    return any(isinstance(s, dict) and s.get("state") not in (None, "built", "dropped") for s in steps) or bool(unproven(i)) or whole(u := i.get("unkeyed")) and u > 0


def bar(b):
    """The book's bar: its live intent, (None, True) for an intent not counted yet, built or not, else (None, False)."""
    counts = lambda i: whole(i.get("merged")) and whole(i.get("planned")) and i["planned"] > 0
    live = [i for i in b["intents"] if counts(i) and (i["merged"] < i["planned"] or waits(i))]
    if live:  # max() keeps the first of equals: ties go to the book's order
        return max(live, key=lambda i: (i["merged"] < i["planned"], newest(i) is not None, newest(i) or 0)), True
    return None, not all(map(counts, b["intents"]))  # an uncounted intent, built or not, is no "nothing open"


def project(ceo, live, dot, at, now):
    """One project's row: its bar, its whole percent and how fresh its board (stamped at) is at now; its counts on hover."""
    track, percent, title = "", "–", ""
    if live:
        merged, planned, grew, cut = live["merged"], live["planned"], live.get("grew"), live.get("cut")
        track, percent = f'<i class="m" style="width:{100 * merged / planned:.3f}%"></i>', f"{100 * min(merged, planned) // planned}%"
        when = instant(live.get("grew_at"))
        tail = (f" · {grew} added to the plan" + (f" since {day(when)}" if when else "")) if whole(grew) and grew \
            else f" · {cut} cut from the plan" if whole(cut) and cut else ""
        title = f' title="{esc(live["title"])}\n{merged} of {planned} order{"s" * (planned != 1)}{tail}"'
    words, tone = freshness(instant(at), now)
    dot = f' data-k="{dot}"' if dot else ""
    return (f'<div class="pr"{title}><span class="pd"{dot}></span><span class="pn">{esc(ceo)}</span><span class="lb">{track}</span>'
            f'<span class="pc">{percent}</span><span class="pu {tone}"><i></i>{words}</span></div>')


def proofs(intents):
    """Under a project's row, a line for each proof line its built intents wait for."""
    return "".join(f'<p class="np"><b>{esc(i["title"])}</b> built, not proven: {esc(line)} · waits for the {who}{f"<q>{esc(said)}</q>" if said else ""}</p>'
                   for i in intents for line, who, said in unproven(i))


def stamp(checked, now):
    """The one stamp over the counted books, as (project, checked_at, verdict)."""
    if not checked:
        return ""
    times = [instant(at) if isinstance(v, str) else None for _, at, v in checked]
    if None in times:
        return "not checked yet"
    words = f"checked {ago(min(times).timestamp(), now)}"
    off = [(ceo, v) for ceo, _, v in checked if v != "honest"]
    return words + (f" · {esc(off[0][0])}: {esc(off[0][1])}" if off else " · honest")


def page(files, now, sheet):
    """The whole page from the board's files [(name, text)], at now (a datetime), with its sheet inline."""
    pooled, rows, checked, olds, taken = [], [], [], {"nothing open": [], "no book": [], "unreadable": []}, set()
    for name, text in files:
        one = status(text)
        if one is None or one["ceo"] in taken:
            olds["unreadable"].append(name[:-5])
            continue
        ceo, b = one["ceo"], one.get("book")
        taken.add(ceo)
        b = b if isinstance(b, dict) and readable(b) else None
        gold, other = items(ceo, one, b)
        pooled += gold
        live, shown = bar(b) if b else (None, False)
        if not shown:
            olds["nothing open" if b else "no book"].append(ceo)
            continue
        dot = next((k for k in ("blocker", "taste", "try") if any(g[0] == k for g in gold)), "other" if other else "")
        rows.append(project(ceo, live, dot, one.get("time"), now.timestamp()) + (proofs(b["intents"]) if b else ""))
        if live:
            checked.append((ceo, b.get("checked_at"), b.get("verdict")))
    lanes = []
    for kind, word, label in KINDS:
        mine = sorted((g for g in pooled if g[0] == kind), key=lambda g: (g[1] is None, g[1] or now))
        lanes.append(lane(kind, word, label, mine))  # oldest first; a time that does not read last, in file order
    folded = [(ceo, why) for why, ceos in olds.items() for ceo in ceos]
    said = stamp(checked, now.timestamp())
    said = f'<span class="hs1">{said}</span>' if said else ""
    foot = (f'<details class="olds"><summary class="pfoot"><span class="oldt">old CEOs · {len(folded)} <i>▾</i></span>{said}</summary>'
            + "".join(f'<div class="po"><span></span><span class="pn">{esc(c)}</span><span class="pq">{w}</span></div>' for c, w in folded)
            + "</details>") if folded else f'<div class="pfoot">{said}</div>' if said else ""
    return ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>Kernel</title>\n'
            f'<style>\n{sheet}</style>\n</head>\n<body>\n<main class="col">\n<section class="lanes">{"".join(lanes)}</section>\n'
            f'<section class="list">{"".join(rows)}{foot}</section>\n</main>\n</body>\n</html>\n')
