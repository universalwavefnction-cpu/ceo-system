"""The menu bar's dropdown as one picture: the Number wall, small, as the owner picked it on 2026-12-05
(design/menubar-wall/2-tiles.html). It draws what build.30s.py says the panel holds and decides nothing; every size is the
mock's CSS in points, drawn at S pixels a point. Pillow is imported here alone, so the plugin's words are tested without it."""
import base64
import io
import math
from functools import lru_cache
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

S, W, PAD, GAP, LEAD = 2, 468, 14, 10, 1.4  # pixels a point; the panel's width, padding and gap between tiles; line height
TILE, INSET = (W - 2 * PAD - 2 * GAP) / 3, 12  # three tiles a row, their words 12 in from each side
DOOR = "Open the desk ↗"
FONTS = {"num": "/System/Library/Fonts/SFNSRounded.ttf", "word": "/System/Library/Fonts/SFNS.ttf"}

@lru_cache(maxsize=None)
def font(kind, weight, size):
    """SF Pro Rounded (numbers) or SF Pro (words) at size points and weight, its optical size the text's as a browser sets
    it (SF Pro's smallest, 17, is what a 13-point line gets), else Pillow's own font at that size."""
    try:
        face = ImageFont.truetype(FONTS[kind], round(size * S))
    except OSError:
        return ImageFont.load_default(size * S)
    want = {b"Weight": dict(Regular=400, Medium=500, Semibold=600)[weight], b"Optical Size": size}
    try:
        face.set_variation_by_axes([min(one["maximum"], max(one["minimum"], want.get(one["name"], one["default"])))
                                    for one in face.get_variation_axes()])
    except (OSError, ValueError):
        pass
    return face

def wide(face, text, spacing=0):
    """How wide text is in points, each character spaced apart by spacing points."""
    return (face.getlength(text) + spacing * S * len(text)) / S

def normal(face):
    """A line's height in points under CSS's line-height normal: the font's ascent and descent."""
    return sum(face.getmetrics()) / S

def tall(size, look):
    """A number's box in points: .95 of its size, and 10 more for the ageing look's bar under it."""
    return .95 * size + 10 * (look == "ageing")

def fit(face, text, room):
    """text cut with "…" so it is no wider than room points."""
    if wide(face, text) <= room:
        return text
    while text and wide(face, text + "…") > room:
        text = text[:-1]
    return text + "…"

def wrap(face, text, room):
    """text broken into lines no wider than room points, at spaces; a word too long alone is cut."""
    lines = []
    for word in text.split():
        if lines and wide(face, f"{lines[-1]} {word}") <= room:
            lines[-1] += f" {word}"
        else:
            lines.append(fit(face, word, room))
    return lines

def write(draw, x, top, line, words, face, fill, spacing=0):
    """words from x in a line box line points tall from top, its font's ascent and descent centred in it as CSS does,
    each character spaced apart by spacing; returns where they end."""
    ascent, descent = face.getmetrics()
    base = top + (line - (ascent + descent) / S) / 2 + ascent / S
    for one in [words] if not spacing else words:
        draw.text((x * S, base * S), one, font=face, fill=fill, anchor="ls")
        x += wide(face, one, spacing)
    return x

def hatch(size, mode, fill, step, width, rising):
    """Parallel lines at 45 degrees step pixels apart across the picture, rising or falling to the right."""
    image = Image.new(mode, size)
    draw = ImageDraw.Draw(image)
    for x in range(-size[1], size[0] + step, step):
        draw.line((x, size[1] if rising else 0, x + size[1], 0 if rising else size[1]), fill=fill, width=width)
    return image

def sunset(box, size, tok):
    """wall.css's linear-gradient(100deg, peach -25%, rose 42%, magenta) across a number's box, in points. The colour is
    the same along each line at 100 degrees, so one row of it is worked out and laid down shifted under each row."""
    left, top, right, bottom = (round(one * S) for one in box)
    dx, dy = math.sin(math.radians(100)), -math.cos(math.radians(100))
    length, lean = abs((right - left) * dx) + abs((bottom - top) * dy) or 1, dy / dx
    edge, reach = 4, math.ceil(abs(lean) * (bottom - top) / 2) + 5  # glyphs reach past their box; rows shift this far
    stops = ((-.25, tok["peach"]), (.42, tok["rose"]), (1, tok["magenta"]))
    strip = Image.new("RGBA", (right - left + 2 * reach, 1))
    for x in range(strip.width):
        t = (x - reach - (right - left) / 2) * dx / length + .5
        (a, low), (b, high) = stops[:2] if t < stops[1][0] else stops[1:]
        t = min(1, max(0, (t - a) / (b - a)))
        strip.putpixel((x, 0), tuple(round(p + (q - p) * t) for p, q in zip(low, high)) + (255,))
    image, middle = Image.new("RGBA", size), (top + bottom) / 2
    for y in range(max(0, top - edge), min(size[1], bottom + edge)):
        at = reach + round((y - middle) * lean)
        image.paste(strip.crop((at - edge, 0, at + right - left + edge, 1)), (left - edge, y))
    return image

class Panel:
    """The picture being drawn in the wall's tokens, placed in points and drawn at S pixels a point."""
    def __init__(self, height, tok):
        self.tok, self.size = tok, (W * S, height * S)
        self.image = Image.new("RGBA", self.size, tok["bg"] + (255,))
        self.draw = ImageDraw.Draw(self.image)

    def box(self, left, top, right, bottom):
        return [round(left * S), round(top * S), round(right * S) - 1, round(bottom * S) - 1]

    def mask(self):
        return Image.new("L", self.size)

    def paint(self, paint, mask):
        """A colour, or a picture over what is there (its clear parts keep it), laid on through mask."""
        layer = paint if isinstance(paint, Image.Image) else Image.new("RGBA", self.size, paint[:3] + (255,))
        self.image.paste(layer, (0, 0), ImageChops.multiply(mask, layer.getchannel("A")))

    def cards(self, boxes, radius):
        """Rounded surfaces with the wall's shadow under them, all shadows first so none lies over a card."""
        for dx, dy, blur, spread, colour in self.tok["shadow"]:
            mask = self.mask()
            for left, top, right, bottom in boxes:
                grown = self.box(left + dx - spread, top + dy - spread, right + dx + spread, bottom + dy + spread)
                ImageDraw.Draw(mask).rounded_rectangle(grown, max(0, radius + spread) * S, fill=round(255 * colour[3]))
            self.paint(colour, mask.filter(ImageFilter.GaussianBlur(blur * S / 2)))
        for left, top, right, bottom in boxes:  # dark's inset highlight: the card lit, its surface from 1 point lower
            for dy, colour in enumerate(filter(None, (self.tok.get("lit"), self.tok["surface"]))):
                self.draw.rounded_rectangle(self.box(left, top + dy, right, bottom), radius * S, fill=colour + (255,))

    def text(self, x, top, line, words, face, colour):
        return write(self.draw, x, top, line, words, face, self.tok[colour] + (255,))

    def number(self, x, top, size, share, look):
        """A share in its look, as wall.css's .n draws it, its box's top left at x, top; returns its box's width."""
        big, small, tok = font("num", "Semibold", size), font("num", "Medium", size * .45), self.tok
        digits, mark = (share[:-1], "%") if share.endswith("%") else (share, "")
        spacing, line, mask = -.03 * size, .95 * size, self.mask()
        end = write(ImageDraw.Draw(mask), x, top, line, digits, big, 255, spacing) + .05 * size * .45
        width = write(ImageDraw.Draw(mask), end, top, line, mark, small, 255, spacing) - x if mark else end - x
        if look == "lost":  # an outline 1.6 wide astride the glyphs' edge
            grow = 2 * round(.8 * S) + 1
            mask = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(grow)), mask.filter(ImageFilter.MinFilter(grow)))
        self.paint(sunset((x, top, x + width, top + line), self.size, tok) if look == "fresh" else
                   hatch(self.size, "RGBA", tok["ink2"] + (255,), round(4.4 * S * 2 ** .5), round(2.4 * S), True)
                   if look == "disagree" else tok[dict(stopped="coral", spent="late", lost="stale").get(look, "ink3")], mask)
        if look == "ageing":  # grey over a late bar, 7 points under the number
            self.draw.rectangle(self.box(x, top + line + 7, x + width, top + line + 10), fill=tok["late"] + (255,))
        return width

    def png(self, radius=12):
        """The picture with its corners rounded off and clear, as PNG bytes in base64."""
        corners = self.mask()
        ImageDraw.Draw(corners).rounded_rectangle([0, 0, self.size[0] - 1, self.size[1] - 1], radius * S, fill=255)
        self.image.putalpha(ImageChops.multiply(self.image.getchannel("A"), corners))
        out = io.BytesIO()
        self.image.save(out, "PNG", dpi=(72 * S, 72 * S))
        return base64.b64encode(out.getvalue()).decode()

def lay(said):
    """Where each part goes, in points: the tiles' top, each tile's place and its row's height, the pills', the height."""
    top = PAD + 2 + max(tall(58, said["head"]["look"]), 2 * 13 * LEAD, 49.6 if said["head"]["asks"] else 0) + 12
    rows, y, places = [], top, []
    for at, one in enumerate(said["tiles"]):  # a grid row is as tall as its tallest tile
        lines = len(wrap(font("word", "Regular", 11), one["tail"], TILE - 2 * INSET)) if one["tail"] else 0
        rows += [0] * (at % 3 == 0)
        rows[-1] = max(rows[-1], 10 + 13 * LEAD + 6 + tall(40, one["look"]) + 5 + 11 * LEAD * (1 + lines) + 9)
    for at in range(len(said["tiles"])):
        places.append((PAD + (TILE + GAP) * (at % 3), top + sum(rows[:at // 3]) + GAP * (at // 3), rows[at // 3]))
    y += sum(rows) + GAP * (len(rows) - 1) if rows else 0
    pills, face, x, row = [], font("word", "Regular", 11.5), PAD, y + 10
    for one in said["pills"]:  # flex-wrap: a pill that does not fit starts the next row, 6 under
        width = min(wide(face, one["text"]) + 20, W - 2 * PAD)
        if x > PAD and x + width > W - PAD:
            x, row = PAD, row + 24 + 6
        pills.append((x, row, width))
        x += width + 6
    room = W - PAD - 4 - wide(font("word", "Semibold", 10.5), DOOR)  # where the door starts; the reading wraps 8 before it
    reading = wrap(font("word", "Regular", 10.5), said["foot"]["text"], room - 8 - (PAD + 19))
    return top, places, pills, (room, reading), math.ceil((row + 24 if pills else y) + 12 + 10.5 * LEAD * len(reading) + 14)

def draw(said, tok):
    """The panel for what said holds, as (PNG in base64, its height in points)."""
    top, places, pills, (room, reading), height = lay(said)
    panel, head, word = Panel(height, tok), said["head"], lambda weight, size: font("word", weight, size)
    asks, middle, big = head["asks"], PAD + 2 + (top - 12 - PAD - 2) / 2, font("num", "Semibold", 24)
    need = ("needs" if asks == 1 else "need", "you")
    inner = wide(big, str(asks)) + 8 + max(wide(word("Semibold", 12), one) for one in need)
    pill = (W - PAD - 4 - inner - 24, middle - 24.8, W - PAD - 4, middle + 24.8)
    panel.cards([(x, y, x + TILE, y + tall) for x, y, tall in places] + [pill] * bool(asks), 14)
    # The head: the pooled number, its sentence beside it, the asks pill at the right.
    width = panel.number(PAD + 4, middle - tall(58, head["look"]) / 2, 58, head["share"], head["look"])
    for at, line in enumerate(head["said"]):
        bold = at == 0 and len(head["said"]) > 1
        panel.text(PAD + 4 + width + 14, middle + (at - len(head["said"]) / 2) * 13 * LEAD, 13 * LEAD, line,
                   word("Semibold" if bold else "Regular", 13), "ink" if bold else "ink2")
    if asks:
        end = panel.text(pill[0] + 12, middle - normal(big) / 2, normal(big), str(asks), big, "coral") + 8
        for at, one in enumerate(need):
            panel.text(end, middle + (at - 1) * 12 * LEAD, 12 * LEAD, one, word("Semibold", 12), "ink")
    for (x, y, _), one in zip(places, said["tiles"]):
        tile(panel, x, y, one)
    for (x, y, width), one in zip(pills, said["pills"]):
        ring = panel.mask()
        ImageDraw.Draw(ring).rounded_rectangle(panel.box(x, y, x + width, y + 24), 12 * S, outline=255, width=S)
        if not one["red"]:  # dashed: a hatch leaves 3-point pieces of the ring
            ring = ImageChops.multiply(ring, hatch(panel.size, "L", 255, 6 * S, round(3 * S * .5 ** .5), True))
        panel.paint(tok["coral" if one["red"] else "line2"], ring)
        face = word("Regular", 11.5)
        panel.text(x + 10, y + 4, 11.5 * LEAD, fit(face, one["text"], width - 20), face, "coral" if one["red"] else "ink3")
    # The foot: the dot, its halo and the door on the reading's last line, 21.4 over the bottom; a long reading wraps up.
    mid, dot = height - 14 - 10.5 * LEAD / 2, tok["live" if said["foot"]["live"] else "late"]
    halo = Image.new("RGBA", panel.size)
    ImageDraw.Draw(halo).ellipse(panel.box(PAD + 1, mid - 6.5, PAD + 14, mid + 6.5), fill=dot + (round(.18 * 255),))
    panel.image.alpha_composite(halo)
    panel.draw.ellipse(panel.box(PAD + 4, mid - 3.5, PAD + 11, mid + 3.5), fill=dot + (255,))
    panel.text(room, mid - 10.5 * LEAD / 2, 10.5 * LEAD, DOOR, word("Semibold", 10.5), "ink2")
    for at, line in enumerate(reading):
        panel.text(PAD + 19, mid + (at - len(reading) + .5) * 10.5 * LEAD, 10.5 * LEAD, line, word("Regular", 10.5), "ink3")
    return panel.png(), height

def tile(panel, x, y, one):
    """A CEO's tile: its name and asks, its number, its facts, and what it stands on under them."""
    left, room, top = x + INSET, TILE - 2 * INSET, y + 10
    name, small, face = font("word", "Semibold", 13), font("num", "Semibold", 11), font("word", "Regular", 11)
    asked = f"{one['asks']} ask" if one["asks"] else ""
    if asked:
        panel.text(x + TILE - INSET - wide(small, asked), top, normal(small), asked, small, "coral")
    panel.text(left, top, 13 * LEAD, fit(name, one["name"], room - (wide(small, asked) + 6 if asked else 0)), name, "ink")
    line = top + 13 * LEAD + 6 + tall(40, one["look"]) + 5
    panel.number(left, top + 13 * LEAD + 6, 40, one["share"], one["look"])
    end = panel.text(left, line, 11 * LEAD, f"+{one['top']}", font("word", "Semibold", 11), "ink")
    end = panel.text(end, line, 11 * LEAD, " on top · ", face, "ink3")
    panel.text(end, line, 11 * LEAD, one["age"], face, "late" if one["ageing"] else "ink3")
    for at, words in enumerate(wrap(face, one["tail"], room) if one["tail"] else []):
        panel.text(left, line + (at + 1) * 11 * LEAD, 11 * LEAD, words, face, "coral" if one["stopped"] else "ink3")
