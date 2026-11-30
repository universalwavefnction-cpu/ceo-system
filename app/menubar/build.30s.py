#!/usr/bin/env python3
# <xbar.title>Build</xbar.title>
# <xbar.desc>How much of each CEO's signed plan has landed: the number the CEO app's desk shows.</xbar.desc>
"""SwiftBar plugin: the Number wall's menu. The number leads: every reached CEO's signed plan pooled, after a chip wearing
its look, with the questions waiting; the dropdown holds a row per CEO with a plan in order of trust, the ones the app
vouches for above a line and the others below it with the reason, then those with no plan and those resting.

It decides nothing: the desk's rulebook (app/ui/model.js) does, run by Node on the board folder as the app's feed.rs gives
it, and this file draws the model it returns. The rulebook is `.model.mjs` beside this file, as tools/menubar.sh installs
it, else ../ui/model.js in the kernel's tree; Node is the one on PATH, else Homebrew's. A CEO not reached,
stopped, with its login spent or in a pass running says the desk's own word for it and why. Any failure prints a
plain title instead of raising: a plugin that errors shows nothing at all.
"""
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

# An action keeps a row enabled: AppKit greys out items that do nothing. Every row opens the app by its bundle id.
OPEN = "bash=/usr/bin/open param1=-b param2=app.ceo.board terminal=false"
HERE = Path(__file__).resolve().parent
S, FINE = 2, 8  # the chip's image scale, and how much finer it is drawn before it is reduced
RED, AMBER, OFF = "\033[31m", "\033[33m", "\033[0m"
ROW = "font=Menlo size=13 ansi=true trim=false"  # a row's share is padded on its left, so its spaces stay
NO_PLAN = "No signed plan"
# Node imports the rulebook, reads the feed on stdin and prints the model at the time it is given, in milliseconds.
RUN = ("const {model} = await import(process.argv[1]); let text = ''; process.stdin.on('data', part => { text += part; })"
       ".on('end', () => process.stdout.write(JSON.stringify(model(JSON.parse(text), Number(process.argv[2])))));")
# The wall's tokens (app/ui/wall.css), light unless SwiftBar says the bar is dark.
TOKENS = {"Light": dict(peach=(244, 178, 122), rose=(196, 90, 142), magenta=(142, 68, 173), ink2=(87, 81, 94),
                        ink3=(143, 136, 152), coral=(229, 80, 57), late=(210, 154, 44), stale=(169, 163, 176), quiet="#8f8898"),
          "Dark": dict(peach=(248, 194, 145), rose=(216, 115, 166), magenta=(176, 106, 211), ink2=(180, 173, 187),
                       ink3=(125, 118, 134), coral=(240, 101, 77), late=(210, 154, 44), stale=(93, 87, 100), quiet="#7d7686")}
DOUBT = {"ageing": f"{AMBER}ageing{OFF}", "disagree": "counts disagree", "unchecked": "not checked"}
STILL = ("No answer", "Stopped", "Login spent", "Pass running")  # the standings a row spells out, with their why


def board_dir():
    """$CEO_HOME, an empty one counting as unset, else ~/.ceo, then board/: as the kernel finds it (ceo_base.home())."""
    return Path(os.environ.get("CEO_HOME") or "~/.ceo").expanduser() / "board"


def tokens():
    return TOKENS["Dark" if os.environ.get("OS_APPEARANCE") == "Dark" else "Light"]


def entry(path):
    """One file of the feed, as feed.rs gives it, or None for what is no file (a folder named *.json)."""
    try:
        info = path.stat()
    except OSError as why:  # a dangling link keeps its own time, as feed.rs reads it through symlink_metadata
        try:
            at = int(path.lstat().st_mtime)
        except OSError:
            at = None
        return dict(name=path.name, modified=at, error=f"cannot be read: {why.strerror}")
    if not path.is_file():
        return None
    try:
        return dict(name=path.name, modified=int(info.st_mtime), text=path.read_bytes().decode("utf-8"))
    except OSError as why:
        return dict(name=path.name, modified=int(info.st_mtime), error=f"cannot be read: {why.strerror}")
    except UnicodeDecodeError:
        return dict(name=path.name, modified=int(info.st_mtime), error="not UTF-8")


def feed(folder):
    """The board folder as feed.rs gives it: each *.json not starting with a dot, by name, or why it cannot be read."""
    try:
        names = sorted(path.name for path in folder.iterdir() if path.name.endswith(".json") and not path.name.startswith("."))
    except OSError as why:
        return dict(dir=str(folder), files=[], error=f"{folder} cannot be read: {why.strerror}")
    return dict(dir=str(folder), files=[one for one in map(entry, (folder / name for name in names)) if one])


def rulebook():
    """The rulebook beside this file, as tools/menubar.sh installs it, else the kernel tree's own."""
    beside = HERE / ".model.mjs"
    return beside if beside.is_file() else HERE.parent / "ui" / "model.js"


def node():
    found = shutil.which("node") or next((one for one in ("/opt/homebrew/bin/node", "/usr/local/bin/node")
                                           if os.access(one, os.X_OK)), None)
    if not found:
        raise RuntimeError("no node on PATH, in /opt/homebrew/bin or in /usr/local/bin")
    return found


def model(folder, now):
    """What the rulebook makes of the board folder at now, in milliseconds."""
    done = subprocess.run([node(), "--input-type=module", "-e", RUN, rulebook().as_uri(), str(now)],
                          input=json.dumps(feed(folder)), capture_output=True, text=True, timeout=20)
    if done.returncode:
        said = done.stderr.strip().splitlines() or ["no word"]
        raise RuntimeError(f"the rulebook failed: {next((line for line in said if 'Error' in line), said[-1])}")
    return json.loads(done.stdout)


def share(percent):
    return "–" if percent is None else f"{percent}%"


def plain(text):
    """text safe in a menu line: a pipe or a line break would start parameters or lines SwiftBar acts on."""
    return re.sub(r"[|\x00-\x1f\x7f-\x9f\u2028\u2029]", " ", text)


def chip(look, tok):
    """A 16-point chip wearing a number's look, as a PNG at S times: the sunset; grey over an amber bar; stripes; grey
    (unchecked); red (stopped); yellow (spent); a dashed outline (lost)."""
    from PIL import Image, ImageDraw  # here alone, so the counting above runs where Pillow is missing
    unit, side = S * FINE, 16 * S * FINE  # pixels per point while drawing
    image = Image.new("RGBA", (side, side))

    def box(left, top, right, bottom):  # Pillow's far edges are inside the box
        return [round(left * unit), round(top * unit), round(right * unit) - 1, round(bottom * unit) - 1]

    def fill(paint, place, radius):
        mask = Image.new("L", (side, side))
        ImageDraw.Draw(mask).rounded_rectangle(box(*place), radius * unit, fill=255)
        layer = paint if isinstance(paint, Image.Image) else Image.new("RGBA", (side, side), paint + (255,))
        image.paste(layer, (0, 0), mask)

    body = (2, 3, 14, 13)
    if look == "fresh":
        fill(sunset(side, 2 * unit, 14 * unit, tok), body, 2.5)
    elif look == "ageing":
        fill(tok["ink3"], (2, 2.5, 14, 10.5), 2.5)
        fill(tok["late"], (2, 12, 14, 14), 1)
    elif look == "disagree":
        stripes = Image.new("RGBA", (side, side))
        draw = ImageDraw.Draw(stripes)
        for x in range(-side, side, 4 * unit):
            draw.line((x, side, x + side, 0), fill=tok["ink2"] + (255,), width=round(1.6 * unit))
        fill(stripes, body, 2.5)
        ImageDraw.Draw(image).rounded_rectangle(box(*body), 2.5 * unit, outline=tok["ink2"] + (255,), width=round(.8 * unit))
    elif look == "lost":
        dashed(ImageDraw.Draw(image), unit, tok["stale"] + (255,))
    else:
        fill(tok[{"stopped": "coral", "spent": "late"}.get(look, "ink3")], body, 2.5)
    out = io.BytesIO()
    image.resize((16 * S, 16 * S), Image.BOX).save(out, "PNG", dpi=(72 * S, 72 * S))
    return base64.b64encode(out.getvalue()).decode()


def sunset(side, left, right, tok):
    """The wall's gradient from left to right: peach, rose at .55, magenta."""
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (side, side))
    draw = ImageDraw.Draw(image)
    for x in range(side):
        t = min(1, max(0, (x - left) / (right - left)))
        low, high, t = (tok["peach"], tok["rose"], t / .55) if t < .55 else (tok["rose"], tok["magenta"], (t - .55) / .45)
        draw.line((x, 0, x, side), fill=tuple(round(a + (b - a) * t) for a, b in zip(low, high)) + (255,))
    return image


def dashed(draw, unit, colour):
    """The hollow chip: a rounded outline 1.2 points wide, in eight dashes, its middle open."""
    left, top, right, bottom, radius, width = (round(one * unit) for one in (2, 3, 14, 13, 2.5, 1.2))
    for start in (180, 270, 0, 90):  # a dash around each corner
        x, y = (left if start in (90, 180) else right - 2 * radius), (top if start in (180, 270) else bottom - 2 * radius)
        draw.arc((x, y, x + 2 * radius - 1, y + 2 * radius - 1), start, start + 90, fill=colour, width=width)
    across, down, long, tall = (left + right) / 2, (top + bottom) / 2, 1.7 * unit, 1.1 * unit
    for y in (top, bottom - width):  # and one in the middle of each side
        draw.rectangle((across - long, y, across + long, y + width - 1), fill=colour)
    for x in (left, right - width):
        draw.rectangle((x, down - tall, x + width - 1, down + tall), fill=colour)


def age(ms):
    """How old a reading is, as a row says it: 4m, 5h, 3d; a CEO that never answered has none."""
    if ms is None:
        return "–"
    minutes = max(1, round(ms / 60000))
    return f"{minutes}m" if minutes < 60 else f"{minutes // 60}h" if minutes < 48 * 60 else f"{minutes // (24 * 60)}d"


def need(owed):
    return f"{owed} need{'s' * (owed == 1)} you"


def still(one):
    """The word and why of a standing in STILL, as the desk says them, or None."""
    word = one["standing"]["word"]
    said = f"{word.lower()} · {plain(one['standing']['why'])}"
    return (f"{RED}{said}{OFF}" if word == "Stopped" else said) if word in STILL else None


def row(one, width, tok):
    """The row of a CEO with a plan: its chip, share, name, age and orders on top, then what needs him and the reason."""
    owed, old = one["desk"]["owed"], f"{age(one['age']):>4}"
    said = [f"{RED}{need(owed)}{OFF}" if owed else None, DOUBT.get(one["look"]), still(one)]
    tail = " · ".join(part for part in said if part)
    old = f"{AMBER}{old}{OFF}" if one["fresh"] == "ageing" else old
    text = f"{share(one['map']['percent']):>4}  {plain(one['name']):<{width + 2}}{old}{'+' + str(len(one['top'])):>6}"
    grey = f" color={tok['quiet']}" if one["look"] == "lost" else ""
    return f"{text}{'   ' + tail if tail else ''} | image={chip(one['look'], tok)}{grey} {ROW} {OPEN}"


def foot(m, unreadable):
    """When the board was read and recounted, or whose counts disagree; how many were reached; what cannot be read."""
    fleet, reached = m["fleet"], [one for one in m["ceos"] if one["reached"] and not one["resting"]]
    hour = lambda word, at: time.strftime(f"{word} %H:%M", time.localtime(at / 1000))
    off = [plain(one["name"]) for one in reached if one["check"]["state"] == "disagree"]
    agreed = [one["check"]["at"] for one in reached if one["check"]["state"] == "agree"]
    note = [hour("Read", m["feed"]["at"]) if m["feed"]["at"] else "Never read",
            f"the counts disagree: {', '.join(off)}" if off else hour("checked", min(agreed)) if agreed else "not checked",
            f"{fleet['reached']} of {fleet['of']} reached"]
    return " · ".join(note + ([f"unreadable: {', '.join(unreadable)}"] if unreadable else []))


def main():
    now = time.time()
    tok, m = tokens(), model(board_dir(), int(now * 1000))
    ceos, fleet, unreadable = m["ceos"], m["fleet"], [plain(one["name"]) for one in m["unreadable"]]
    if not ceos:
        print("Build ? | color=#8a8a8a")
        print("---")
        print(plain(m["error"]) if m["error"] else "no status file readable" + (f" ({', '.join(unreadable)})" if unreadable else ""))
        return
    owed, look = fleet["asks"], fleet["look"]
    title = share(fleet["percent"]) + ("≠" if look == "disagree" else "") if fleet["plans"] else NO_PLAN
    print(f"{title}{f' · {need(owed)}' if owed else ''}{f' | image={chip(look, tok)}' if look else ''}")
    print("---")
    print(f"{title}{' of the plan' if fleet['plans'] else ''} · +{fleet['top']} on top | font=Menlo-Bold size=13 {OPEN}")
    planned = [one for one in ceos if one["map"] and not one["resting"]]
    doubted = [one["name"] for one in fleet["unvouched"]]
    sure = [one for one in planned if one["reached"] and one["name"] not in doubted]
    unsure = [one for one in planned if one not in sure]
    width = max((len(plain(one["name"])) for one in planned), default=0)
    if sure or not unsure:  # with nobody vouched for, the heading takes the divider's place: no line to divide
        print("---")
    for one in sure:
        print(row(one, width, tok))
    if unsure:
        if sure:
            print("---")
        print(f"Not double-checked | size=12 color={tok['quiet']} {OPEN}")
        for one in unsure:
            print(row(one, width, tok))
    lines = []
    for one in (one for one in ceos if one["map"] is None and not one["resting"]):
        top = len(one["top"])
        said = [plain(one["name"]), "no signed plan", age(one["age"]), f"{top} order{'s' * (top != 1)}", still(one)]
        lines.append(" · ".join(part for part in said if part))
    resting = [plain(one["name"]) for one in ceos if one["resting"]]
    lines += [f"Resting: {', '.join(resting)}"] if resting else []
    if lines:
        print("---")
        for text in lines:
            print(f"{text} | size=12 ansi=true color={tok['quiet']} {OPEN}")
    print("---")
    print(f"Open the desk… | {OPEN}")
    print(f"{foot(m, unreadable)} | size=11 color={tok['quiet']}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # a plugin that raises shows nothing; say what broke instead
        print("Build ! | color=#8a8a8a")
        print("---")
        print(f"{type(error).__name__}: {error} | size=11")
        sys.exit(0)
