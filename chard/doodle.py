"""A child's drawing, brought to life.

Tux Paint saves a picture; this cuts the drawing out of its background, makes a handful of
poses from it, and writes a character pack around them, so the thing the child drew walks
about the desktop with the others. It has no hands on the computer and never calls an AI.

Everything here is plain Python (its own small PNG reader and writer), so it needs nothing
installed and can be tested anywhere.
"""
from __future__ import annotations

import json
import os
import struct
import zlib
from collections import Counter, deque
from pathlib import Path

PACK_ID = "doodle"
HEIGHT = 132          # how tall the cut-out is stored, in pixels; it is drawn a little smaller
MIN_PIXELS = 60       # fewer coloured pixels than this is a blank page, not a drawing
TOLERANCE = 34        # how far from the paper's colour still counts as paper
ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


# ---- PNG, just enough of it ---------------------------------------------------

def read_png(path):
    """(width, height, RGBA bytearray) for an ordinary 8-bit PNG, interlaced or not.
    ValueError for anything else (16-bit, not a PNG, cut short)."""
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    at, chunks, palette, clear = 8, [], None, None
    header = None
    while at + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + length]
        at += 12 + length
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = body
        elif kind == b"tRNS":
            clear = body
        elif kind == b"IDAT":
            chunks.append(body)
        elif kind == b"IEND":
            break
    if header is None:
        raise ValueError("no header")
    width, height, depth, colour, _, _, interlace = header
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colour)
    if depth != 8 or interlace not in (0, 1) or channels is None or not 0 < width * height <= 8_000_000:
        raise ValueError("not a kind of PNG this reads")
    raw = zlib.decompress(b"".join(chunks))
    out = bytearray(width * height * 4)

    def paint(row, x, o):
        if colour == 6:
            out[o:o + 4] = row[x * 4:x * 4 + 4]
        elif colour == 2:
            out[o:o + 3] = row[x * 3:x * 3 + 3]
            out[o + 3] = 255
        elif colour == 0:
            out[o] = out[o + 1] = out[o + 2] = row[x]
            out[o + 3] = 255
        elif colour == 4:
            out[o] = out[o + 1] = out[o + 2] = row[x * 2]
            out[o + 3] = row[x * 2 + 1]
        else:  # a palette
            index = row[x]
            out[o:o + 3] = (palette or b"")[index * 3:index * 3 + 3].ljust(3, b"\0")
            out[o + 3] = clear[index] if clear and index < len(clear) else 255

    # An interlaced picture (Tux Paint saves these) is seven coarser pictures, one after
    # another, each filling in more of the pixels: (first x, first y, x step, y step).
    passes = ADAM7 if interlace else ((0, 0, 1, 1),)
    at = 0
    for x0, y0, dx, dy in passes:
        cols, lines = -(-(width - x0) // dx), -(-(height - y0) // dy)
        if cols <= 0 or lines <= 0:
            continue
        stride = cols * channels
        before = bytearray(stride)
        for line in range(lines):
            if at + 1 + stride > len(raw):
                raise ValueError("the PNG is cut short")
            row = bytearray(raw[at + 1:at + 1 + stride])
            _unfilter(raw[at], row, before, channels)
            at += 1 + stride
            before = row
            base = (y0 + line * dy) * width
            if dx == 1 and colour == 6:
                out[base * 4:(base + width) * 4] = row
            else:
                for x in range(cols):
                    paint(row, x, (base + x0 + x * dx) * 4)
    return width, height, out


def _unfilter(kind, row, before, bpp):
    if kind == 1:
        for i in range(bpp, len(row)):
            row[i] = (row[i] + row[i - bpp]) & 255
    elif kind == 2:
        for i in range(len(row)):
            row[i] = (row[i] + before[i]) & 255
    elif kind == 3:
        for i in range(len(row)):
            left = row[i - bpp] if i >= bpp else 0
            row[i] = (row[i] + ((left + before[i]) >> 1)) & 255
    elif kind == 4:
        for i in range(len(row)):
            a = row[i - bpp] if i >= bpp else 0
            b = before[i]
            c = before[i - bpp] if i >= bpp else 0
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
    elif kind != 0:
        raise ValueError("bad PNG filter")


def write_png(path, width, height, rgba):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    stride = width * 4
    raw = b"".join(b"\0" + bytes(rgba[y * stride:(y + 1) * stride]) for y in range(height))
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


# ---- from a picture to a creature ----------------------------------------------

def cut_out(width, height, rgba):
    """Make the paper transparent: whatever is the colour of the page's corners and joined
    to the edge of the page. White inside the drawing (an eye, a tooth) stays."""
    corners = [bytes(rgba[o:o + 3]) for o in (0, (width - 1) * 4, (height - 1) * width * 4, (height * width - 1) * 4)]
    paper = Counter(corners).most_common(1)[0][0]

    def is_paper(i):
        o = i * 4
        return rgba[o + 3] and abs(rgba[o] - paper[0]) + abs(rgba[o + 1] - paper[1]) + abs(rgba[o + 2] - paper[2]) <= TOLERANCE

    edge = [x for x in range(width)] + [(height - 1) * width + x for x in range(width)] + \
           [y * width for y in range(height)] + [y * width + width - 1 for y in range(height)]
    seen = bytearray(width * height)
    queue = deque()
    for i in edge:
        if not seen[i] and (is_paper(i) or not rgba[i * 4 + 3]):
            seen[i] = 1
            queue.append(i)
    while queue:
        i = queue.popleft()
        rgba[i * 4 + 3] = 0
        x = i % width
        for j in (i - width, i + width, i - 1 if x else -1, i + 1 if x < width - 1 else -1):
            if 0 <= j < width * height and not seen[j] and is_paper(j):
                seen[j] = 1
                queue.append(j)
    return rgba


def crop(width, height, rgba, margin=2):
    """Trim to what was drawn. ValueError if that is nothing."""
    xs, ys, count = [], [], 0
    for y in range(height):
        row = rgba[y * width * 4 + 3:(y + 1) * width * 4:4]
        if any(row):
            ys.append(y)
            hit = [x for x, a in enumerate(row) if a]
            xs += (hit[0], hit[-1])
            count += len(hit)
    if count < MIN_PIXELS:
        raise ValueError("nothing drawn")
    x0, x1 = max(0, min(xs) - margin), min(width - 1, max(xs) + margin)
    y0, y1 = max(0, ys[0] - margin), min(height - 1, ys[-1] + margin)
    w, h = x1 - x0 + 1, y1 - y0 + 1
    out = bytearray(w * h * 4)
    for y in range(h):
        start = ((y0 + y) * width + x0) * 4
        out[y * w * 4:(y + 1) * w * 4] = rgba[start:start + w * 4]
    return w, h, out


def resize(width, height, rgba, new_w, new_h):
    """Scale by averaging the pixels each new pixel covers (so thin crayon lines survive)."""
    new_w, new_h = max(1, int(new_w)), max(1, int(new_h))
    out = bytearray(new_w * new_h * 4)
    for y in range(new_h):
        y0, y1 = y * height // new_h, max(y * height // new_h + 1, (y + 1) * height // new_h)
        for x in range(new_w):
            x0, x1 = x * width // new_w, max(x * width // new_w + 1, (x + 1) * width // new_w)
            r = g = b = a = n = 0
            for sy in range(y0, min(y1, height)):
                o = (sy * width + x0) * 4
                for _ in range(x0, min(x1, width)):
                    alpha = rgba[o + 3]
                    r += rgba[o] * alpha
                    g += rgba[o + 1] * alpha
                    b += rgba[o + 2] * alpha
                    a += alpha
                    n += 1
                    o += 4
            if a:
                o = (y * new_w + x) * 4
                out[o], out[o + 1], out[o + 2], out[o + 3] = r // a, g // a, b // a, a // n
    return new_w, new_h, out


def lean(width, height, rgba, pixels):
    """Tip the top of the picture sideways by `pixels`, feet where they were: one step of a walk."""
    pad = abs(pixels)
    w = width + 2 * pad
    out = bytearray(w * height * 4)
    for y in range(height):
        shift = pad + round(pixels * (1 - y / max(1, height - 1)))
        out[(y * w + shift) * 4:(y * w + shift + width) * 4] = rgba[y * width * 4:(y + 1) * width * 4]
    return w, height, out


def on_canvas(width, height, rgba, canvas_w, canvas_h):
    """Stand the picture on the bottom edge of a transparent canvas, centred."""
    out = bytearray(canvas_w * canvas_h * 4)
    left, top = (canvas_w - width) // 2, canvas_h - height
    for y in range(height):
        if 0 <= top + y < canvas_h:
            out[((top + y) * canvas_w + left) * 4:((top + y) * canvas_w + left + width) * 4] = \
                rgba[y * width * 4:(y + 1) * width * 4]
    return out


def poses(width, height, rgba):
    """animation name -> frames, each (w, h, rgba) the same size, from one cut-out drawing."""
    canvas_w, canvas_h = width + 28, height + 14

    def frame(w, h, pixels):
        return canvas_w, canvas_h, on_canvas(w, h, pixels, canvas_w, canvas_h)

    def stretched(wide, tall):
        return frame(*resize(width, height, rgba, min(canvas_w, width * wide), min(canvas_h, height * tall)))

    standing = frame(width, height, rgba)
    return {
        "idle": [standing, stretched(1.02, 0.97)],                       # breathing
        "walk": [frame(*lean(width, height, rgba, 6)), standing, frame(*lean(width, height, rgba, -6)), standing],
        "happy": [stretched(0.94, 1.08), stretched(1.08, 0.92)],          # bouncing on the spot
        "crouch": [stretched(1.10, 0.84)],
        "sit": [stretched(1.05, 0.92)],
        "sleep": [stretched(1.14, 0.74), stretched(1.16, 0.71)],          # flopped down, breathing slowly
        "eat": [stretched(1.04, 0.95), stretched(0.98, 1.02)],
        "held": [frame(*lean(width, height, rgba, 4)), frame(*lean(width, height, rgba, -4))],
        "tilt": [frame(*lean(width, height, rgba, 9))],
    }


# ---- the pack ------------------------------------------------------------------

def rules_for_a_doodle(pet_rules):
    """A pet's rules, without the parts a drawing has no business with: it does not give
    the tour, does not think with an AI, and has its own first words."""
    rules = [{"on": "first.meeting", "do": [{"hop": True}, {"anim": "happy"}, {"say": "I'm alive!", "seconds": 2.5},
                                             {"announce": "arrived"},  # the others come and have a look
                                             {"emote": "heart"}, {"wait": 1.0}, {"anim": "idle"}]}]
    for rule in pet_rules:
        if rule["on"] in ("first.meeting", "clock.unset", "peer.arrived"):
            continue
        steps = []
        for step in rule["do"]:
            if "think" in step or "ask_name" in step or step.get("if_thought") is True:
                continue
            step = {k: v for k, v in step.items() if k != "if_thought"}
            if step.get("say") in ("Woof!", "Yip!", "…!"):
                step["say"] = "Boop!"
            steps.append(step)
        if steps:
            rules.append(dict(rule, do=steps))
    return rules


def home_dir() -> Path:
    data = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    return Path(data) / "characteros" / "characters" / PACK_ID


def newest_drawing(folder):
    """The picture most recently saved in a folder (Tux Paint keeps them in `saved/`), or None."""
    found = []
    for place in (Path(folder) / "saved", Path(folder)):
        try:
            found += [p for p in place.iterdir() if p.suffix.lower() == ".png" and p.is_file()]
        except OSError:
            pass
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def bring_to_life(picture, pet_folder, folder=None, name="Doodle") -> Path:
    """Write a character pack made from a picture. ValueError if there is nothing in the
    picture to cut out, or it cannot be read."""
    folder = Path(folder or home_dir())
    width, height, rgba = read_png(picture)
    width, height, rgba = crop(width, height, cut_out(width, height, rgba))
    scale = min(HEIGHT / height, 220 / width)  # tall enough to see, never wider than a pet is long
    width, height, rgba = resize(width, height, rgba, width * scale, height * scale)
    sprites = folder / "sprites"
    sprites.mkdir(parents=True, exist_ok=True)
    for old in sprites.glob("*.png"):
        old.unlink()
    for anim, frames in poses(width, height, rgba).items():
        for i, (w, h, pixels) in enumerate(frames):
            write_png(sprites / f"{anim}_{i}.png", w, h, pixels)
    pet_folder = Path(pet_folder)
    pack = {"id": PACK_ID, "name": name, "permissions": ["windows.read", "memory.keep"], "senses": {"sight": 440},
            "body": {"renderer": "sprites", "pixel": False, "height": min(124, height + 14), "outline": "#3a241e",
                     "voice": {"pitch": 660, "wave": "sine"}}}
    (folder / "pack.json").write_text(json.dumps(pack, indent=2) + "\n")
    (folder / "persona.md").write_text(f"# {name}\n\nA drawing that came to life. It was made by the child who uses this computer.\n")
    (folder / "rules.json").write_text(json.dumps(
        rules_for_a_doodle(json.loads((pet_folder / "rules.json").read_text())), indent=2) + "\n")
    (folder / "settings.json").write_text((pet_folder / "settings.json").read_text())
    return folder
