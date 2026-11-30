"""The ledger: what each agent spent, booked as it ends (standard library only). Every agent's end passes
ceo_base.api_error, which hands this module the agent's output; one line of <repo>/.ceo/ledger.jsonl says it,
for `ceo.py score` to read, beside any copied from another host as ledger-<host>.jsonl. The runs' own folders are
swept before their week is scored; the ledger stays."""
import argparse
import contextlib
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from fractions import Fraction
from pathlib import Path

RESULT = re.compile(rb'^\{.*"type": ?"result".*$', re.M)  # the Claude CLI's line at each turn's end
# Codex's last words: a line exactly "tokens used", the count on the next, grouped as the host's locale
# writes it (74,913 on one Linux host, 128.800 on the Mac). A log quoted back ("3346: tokens used") is no such line.
TOKENS = re.compile(rb"^tokens used\r?$\n?(?=(.*))", re.M)  # the count read, not taken: it may be one
COUNT = re.compile(r"\d+(?:[.,'\u2019\s]\d+)*")

def spent(raw):
    """What an agent's output bytes say it spent, (usd, tokens), each None when it does not say: usd sums each
    session's last total_cost_usd, which counts every turn before it; tokens is Codex's last count."""
    last = {}
    for line in RESULT.findall(raw):
        with contextlib.suppress(ValueError):
            found = json.loads(line)
            cost = found.get("total_cost_usd")
            if found.get("type") == "result" and isinstance(cost, (int, float)) and not isinstance(cost, bool):
                last[str(found.get("session_id"))] = cost  # a retry's new session adds to the one before it
    counts = TOKENS.findall(raw)
    count = counts[-1].decode("utf-8", "replace").strip() if counts else ""
    return (sum(last.values()) if last else None,
            int(re.sub(r"\D", "", count)) if COUNT.fullmatch(count) else None)

def book(log, raw):
    """Append what raw, the output of the agent writing log, spent to the ledger of the repository whose
    .ceo folder holds log: the nearest .ceo above it. A log with no name there books nothing, and a ledger
    that cannot be written is said on stderr: the agent's end stands without its line."""
    if not isinstance(getattr(log, "name", None), str):
        return  # an unnamed temporary file, as the login probe's
    path = Path(os.path.abspath(log.name))
    ceo = next((folder for folder in path.parents if folder.name == ".ceo"), None)
    if ceo is None:
        return
    usd, tokens = spent(raw)
    line = json.dumps({"time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "log": str(path.relative_to(ceo.parent)), "usd": usd, "tokens": tokens},
                      ensure_ascii=False)
    try:
        with open(ceo / "ledger.jsonl", "a", encoding="utf-8") as ledger:
            ledger.write(line + "\n")
    except OSError as err:
        print(f"ceo: the ledger did not book {line}: {err}", file=sys.stderr, flush=True)

def bookings(repo):
    """Each booking of repo's ledgers, every .ceo/ledger*.jsonl: (its UTC day, usd, tokens), usd and tokens None where the
    line does not say. A line that is no booking, as a torn last line, is skipped."""
    for path in sorted((Path(repo) / ".ceo").glob("ledger*.jsonl")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            try:
                found = json.loads(line)
                when = datetime.fromisoformat(found["time"].replace("Z", "+00:00"))
                cost, count = found["usd"], found["tokens"]
            except (ValueError, TypeError, KeyError, AttributeError):
                continue
            if not all(value is None or isinstance(value, kind) and not isinstance(value, bool)
                       for value, kind in ((cost, (int, float)), (count, int))):
                continue
            yield (when.astimezone(timezone.utc) if when.tzinfo else when).date(), cost, count


def spend(repo, start, end):
    """What repo's ledgers say its agents spent: (the UTC day of their earliest line, then over the lines of the UTC
    days start..end the usd summed, the tokens summed and the count saying neither); None with no ledger or no line read."""
    first, usd, tokens, unpriced = None, 0.0, 0, 0
    for day, cost, count in bookings(repo):
        first = min(day, first or day)
        if start <= day <= end:
            usd, tokens = usd + (cost or 0), tokens + (count or 0)
            unpriced += cost is None and count is None
    return None if first is None else (first, usd, tokens, unpriced)


def week(repo, start, end):
    """(the UTC day of repo's earliest booking, None with none; the usd of the bookings of the UTC days start..end,
    summed exactly, as a Fraction: no float sum may overflow or round two sums into one; the tokens of those of them
    that book no price): a price hides its line's tokens, which no table prices. A price no number states raises."""
    first, usd, tokens = None, Fraction(0), 0
    for day, cost, count in bookings(repo):
        first = min(day, first or day)
        if start <= day <= end:
            if cost is None:
                tokens += count or 0
            else:
                usd += Fraction(cost)
    return first, usd, tokens


def decimal(value):
    """The JSON number that is exactly value, a sum of ints and floats, so its denominator is a power of two and its
    decimal ends: no float can write what a long sum comes to, and the board pull reads these digits whole."""
    places = value.denominator.bit_length() - 1
    digits = str(abs(value.numerator) * 5 ** places).rjust(places + 1, "0")
    return "-" * (value < 0) + (digits[:-places] + "." + digits[-places:] if places else digits + ".0")


def main(argv=None):
    """Print one line, what week() reads of the repository in the current folder: the board pull's read of a CEO."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    for flag in ("--since", "--until"):
        parser.add_argument(flag, required=True, type=date.fromisoformat, metavar="YYYY-MM-DD")
    args = parser.parse_args(argv)
    try:
        first, usd, tokens = week(Path.cwd(), args.since, args.until)
    except (ValueError, OverflowError) as err:  # a booking of NaN or infinity: no sum, said where the pull reads it
        sys.exit(f"a booking states a price no sum holds: {err}")
    print(f'{{"first": {json.dumps(first and first.isoformat())}, "usd": {decimal(usd)}, "tokens": {tokens}}}')


if __name__ == "__main__":
    main()
