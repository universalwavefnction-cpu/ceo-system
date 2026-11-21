#!/usr/bin/env python3
# <xbar.title>Build</xbar.title>
# <xbar.desc>How much of each CEO's signed plan has landed: the number the CEO app's desk shows.</xbar.desc>
"""SwiftBar plugin: mock A, "Rings". The bar holds one ring of every reached CEO's signed plan pooled, with its share and
the questions waiting; the dropdown holds a ring per CEO with a plan, then the quiet and resting CEOs.

It decides nothing: the desk's rulebook (app/ui/model.js) does, run by Node on the board folder as the app's feed.rs gives
it, and this file draws the model it returns. The rulebook is `.model.mjs` beside this file, as tools/menubar.sh installs
it, else ../ui/model.js in the kernel's tree; Node is the one on PATH, else Homebrew's. A quiet CEO's row says the
desk's own word for it. Any failure prints a plain title instead of raising: a plugin that errors shows nothing at all.
"""
import base64
import io
import json
import math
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
S, FINE = 2, 8  # the ring's image scale, and how much finer it is drawn before it is reduced
RED, OFF = "\033[31m", "\033[0m"
ROW = "font=Menlo size=13 ansi=true"
NO_PLAN = "No signed plan"
# Node imports the rulebook, reads the feed on stdin and prints the model at the time it is given, in milliseconds.
RUN = ("const {model} = await import(process.argv[1]); let text = ''; process.stdin.on('data', part => { text += part; })"
       ".on('end', () => process.stdout.write(JSON.stringify(model(JSON.parse(text), Number(process.argv[2])))));")
# Mock A's tokens (menu-bar-mock.html), light unless SwiftBar says the bar is dark.
TOKENS = {"Light": dict(peach=(244, 178, 122), rose=(217, 87, 127), magenta=(142, 68, 173), fog=(201, 196, 207),
                        track=(18, 16, 20, round(.10 * 255)), quiet="#8f8898"),
          "Dark": dict(peach=(248, 194, 145), rose=(224, 112, 154), magenta=(176, 106, 211), fog=(74, 68, 80),
                       track=(255, 255, 255, round(.12 * 255)), quiet="#7d7686")}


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


def quiet(one):
    """A CEO the desk cannot vouch for, as rings.js `troubled` reads its standing: its row says the standing's word."""
    return one["standing"]["colour"] in ("grey", "red") or one["standing"]["word"] == "Login spent"


def ring(size, built, proven, tok, grey=False):
    """Mock A's ring() as a PNG at S times: a track and the built arc at R, the proven arc at R - 3.2, from 12 o'clock."""
    from PIL import Image, ImageDraw  # here alone, so the counting above runs where Pillow is missing
    unit = S * FINE  # pixels per point while drawing
    side, centre, big, small = size * unit, size / 2, size / 2 - 2, size / 2 - 5.2
    image = Image.new("RGBA", (side, side))

    def stroke(radius, width, percent, paint):
        """A round-capped arc of percent, clockwise from 12 o'clock; paint is an RGBA colour or an image under it."""
        mask = Image.new("L", (side, side))
        draw, half = ImageDraw.Draw(mask), width * unit / 2
        box = [centre * unit - radius * unit - half, centre * unit - radius * unit - half,
               centre * unit + radius * unit + half, centre * unit + radius * unit + half]
        if percent >= 100:
            draw.ellipse(box, outline=255, width=round(2 * half))
        else:
            draw.arc(box, -90, -90 + 3.6 * percent, fill=255, width=round(2 * half))
            for degrees in (0, 3.6 * percent):  # PIL's arc ends square; the mock's caps are round
                x = (centre + radius * math.sin(math.radians(degrees))) * unit
                y = (centre - radius * math.cos(math.radians(degrees))) * unit
                draw.ellipse((x - half, y - half, x + half, y + half), fill=255)
        layer = paint.copy() if isinstance(paint, Image.Image) else Image.new("RGBA", (side, side), paint)
        layer.putalpha(Image.composite(layer.getchannel("A"), mask, mask))
        image.alpha_composite(layer)

    stroke(big, 2.6, 100, tok["track"])
    if built > 0:
        stroke(big, 2.6, built, tok["fog"] + (255,) if grey else sunset(side, unit, centre, big, tok))
    if proven > 0 and not grey:
        stroke(small, 1.4, proven, tok["magenta"] + (255,))
    out = io.BytesIO()
    image.resize((S * size, S * size), Image.BOX).save(out, "PNG", dpi=(72 * S, 72 * S))
    return base64.b64encode(out.getvalue()).decode()


def sunset(side, unit, centre, radius, tok):
    """The mock's gradient over the arc's circle, (1, 0) to (0, 1): peach, rose at .55, magenta. It varies with y - x."""
    from PIL import Image
    def colour(t):
        t = min(1, max(0, t))
        low, high, t = (tok["peach"], tok["rose"], t / .55) if t < .55 else (tok["rose"], tok["magenta"], (t - .55) / .45)
        return tuple(round(a + (b - a) * t) for a, b in zip(low, high)) + (255,)
    # u and v are a pixel centre's place across the circle's box; t = ((1 - u) + v) / 2 = 1/2 + (y - x) / (4 radius)
    table = {d: colour(.5 + d / unit / (4 * radius)) for d in range(1 - side, side)}
    image = Image.new("RGBA", (side, side))
    image.putdata([table[y - x] for y in range(side) for x in range(side)])
    return image


def owed_text(count):
    return f"{RED}{count}{OFF} " if count else ""


def main():
    now = time.time()
    tok, m = tokens(), model(board_dir(), int(now * 1000))
    ceos, fleet, unreadable = m["ceos"], m["fleet"], [plain(one["name"]) for one in m["unreadable"]]
    if not ceos:
        print("Build ? | color=#8a8a8a")
        print("---")
        print(plain(m["error"]) if m["error"] else "no status file readable" + (f" ({', '.join(unreadable)})" if unreadable else ""))
        return
    owed, title = fleet["asks"], NO_PLAN if not fleet["plans"] else share(fleet["percent"])
    image = ring(16, fleet["percent"] or 0, fleet["proven"]["percent"] or 0, tok)
    print(f"{title}{f' · {owed}' if owed else ''} | image={image}")
    print("---")
    head = NO_PLAN if not fleet["plans"] else f"{fleet['plans']} plan{'s' * (fleet['plans'] != 1)} · {title} landed"
    finish = fleet["finish"]["day"]  # always an estimate, as model.js makes it
    done = fleet["finish"].get("done")  # every reached plan's orders landed
    head += f" · finish ~{finish}" if finish else " · All landed" if done else " · no estimate yet" if fleet["plans"] else ""
    print(f"{head}{f' · {RED}{owed} need you{OFF}' if owed else ''} | font=Menlo-Bold size=13 ansi=true {OPEN}")
    print("---")
    rows = []
    for one in (one for one in ceos if one["map"] and not one["resting"]):
        said = f" {one['standing']['word'].lower()}" if quiet(one) else ""
        rows.append((plain(one["name"] + said), owed_text(one["desk"]["owed"]), share(one["map"]["percent"]),
                     ring(18, one["map"]["percent"] or 0, one["map"]["proven"]["percent"], tok, grey=not one["reached"]),
                     "" if one["reached"] else f" color={tok['quiet']}"))
    width = max((len(left) + len(re.sub(r"\033\[[0-9;]*m", "", owed)) + len(pct) + 1 for left, owed, pct, *_ in rows),
                default=0)
    for left, owed_part, pct, image, grey in rows:
        pad = width - len(left) - len(re.sub(r"\033\[[0-9;]*m", "", owed_part)) - len(pct)
        print(f"{left}{' ' * pad}{owed_part}{pct} | image={image}{grey} {ROW} {OPEN}")
    lines = [f"{plain(one['name'])} · no signed plan" for one in ceos if one["map"] is None and not one["resting"]]
    resting = [plain(one["name"]) for one in ceos if one["resting"]]
    lines += [f"Resting: {', '.join(resting)}"] if resting else []
    if lines:
        print("---")
        for text in lines:
            print(f"{text} | size=12 color={tok['quiet']} {OPEN}")
    print("---")
    print(f"Open the desk… | {OPEN}")
    note = [time.strftime("Last updated %H:%M", time.localtime(m["feed"]["at"] / 1000)) if m["feed"]["at"] else "Never updated",
            f"{fleet['reached']} of {fleet['of']} reached"]
    note += [f"unreadable: {', '.join(unreadable)}"] if unreadable else []
    print(f"{' · '.join(note)} | size=11 color={tok['quiet']}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # a plugin that raises shows nothing; say what broke instead
        print("Build ! | color=#8a8a8a")
        print("---")
        print(f"{type(error).__name__}: {error} | size=11")
        sys.exit(0)
