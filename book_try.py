"""A try row's words and its link, both read from its trial's `how_to_open` (book.py writes the row)."""
import re
from pathlib import Path
OPEN_HOW, WEB = re.compile(r"^(?:Open|Try):\s*(.+)$", re.I), re.compile(r"https?://[^\s<>\"'`]+")
def try_link(how):
    """The first http(s) link in how, its trailing punctuation stripped; "" when none, bare, or over 2,000 characters."""
    if not (found := WEB.search(how)): return ""
    link = found.group(0).rstrip(".,;:!?)]}'")
    return "" if len(link) > 2000 or link in ("http://", "https://") else link
def try_opens(how):
    """A try with no web link opens by its whole how (a command, separators and all, or a path): kept apart from the
    one-line words, which fold lines and clip; "" when it has a link, is blank, or is over 4,000 characters."""
    how = str(how or "").strip()
    return "" if try_link(how) or len(how) > 4000 else how
def try_what(fresh, path, trial=None):
    """A try row's line: <= 300 chars, `ready for you to try` kept, `saw` cut first."""
    title = " ".join((fresh.get("title") or Path(path).stem).split()) or Path(path).stem
    how = (raw if len((raw := str(trial.get("how_to_open") or "").strip()).splitlines()) < 2 else " ".join(raw.split())) if trial else next(
        (" ".join(m.group(1).split()) for line in fresh.get("words", "").splitlines()
         if (m := OPEN_HOW.match(line.strip())) and m.group(1).strip()), "")
    saw = " ".join(str(trial.get("saw") or "").split()) if trial else ""
    mid, tail = " — ready for you to try", f": {how}" if how else f" (open {path})"
    base = f"{title}{mid}{tail}"
    clip = lambda s, n: s if len(s) <= n else (s[:n - 1].rstrip() + "…" if n > 1 else s[:n])
    if saw and len(base) + 4 <= 300: return f"{base} — {clip(saw, 300 - len(base) - 3)}"
    if len(base) <= 300: return base
    if (room := 300 - len(mid) - len(tail)) >= 1: return f"{clip(title, room)}{mid}{tail}"  # whole how, title cut
    title = clip(title, min(len(title), 100))
    left = 300 - len(mid) - len(title)
    tail = f": {clip(how, left - 2)}" if how else (f" (open {clip(path, left - 8)})" if left >= 10 else clip(tail, left))
    return f"{title}{mid}{tail}"
