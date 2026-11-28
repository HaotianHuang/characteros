"""Pixel art drawn in code: a small grid, a few filled shapes, and a dark outline.

A creature is a function from a pose (numbers) to a frame, so every frame of every
animation is the same creature and nothing drifts. See pixel_fox.py for the pattern.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parent.parent
STAMPS = {
    "heart": [".h.h.", "hhhhh", "hhhhh", ".hhh.", "..h.."],
    "z": ["zzz", "..z", ".z.", "zzz"],
    "Z": ["zzzz", "...z", "..z.", ".z..", "zzzz"],
}
EXTRA_COLOURS = {"h": (232, 72, 96), "z": (200, 214, 240)}  # hearts and sleepy z's: never outlined


class Canvas:
    def __init__(self, w, h, palette):
        self.w, self.h = w, h
        self.palette = dict(EXTRA_COLOURS, **palette)
        self.px = [[None] * w for _ in range(h)]

    def put(self, x, y, c):
        x, y = int(x), int(y)
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = c

    def get(self, x, y):
        return self.px[y][x] if 0 <= x < self.w and 0 <= y < self.h else None

    def ellipse(self, cx, cy, rx, ry, c, rot=0.0, only=None):
        """A filled ellipse. `only` restricts it to pixels already one of those colours."""
        cos, sin = math.cos(rot), math.sin(rot)
        reach = int(max(rx, ry)) + 2
        for y in range(int(cy) - reach, int(cy) + reach + 1):
            for x in range(int(cx) - reach, int(cx) + reach + 1):
                dx, dy = x + 0.5 - cx, y + 0.5 - cy
                u, v = dx * cos + dy * sin, -dx * sin + dy * cos
                if (u / rx) ** 2 + (v / ry) ** 2 <= 1.0 and (only is None or self.get(x, y) in only):
                    self.put(x, y, c)

    def rect(self, x0, y0, x1, y1, c, only=None):
        for y in range(int(y0), int(y1) + 1):
            for x in range(int(x0), int(x1) + 1):
                if only is None or self.get(x, y) in only:
                    self.put(x, y, c)

    def line(self, x0, y0, x1, y1, c, width=1):
        steps = int(max(abs(x1 - x0), abs(y1 - y0)) * 2) + 1
        for i in range(steps + 1):
            t = i / steps
            x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            for ox in range(width):
                self.put(int(round(x)) + ox, int(round(y)), c)

    def triangle(self, a, b, c3, c):
        xs, ys = [a[0], b[0], c3[0]], [a[1], b[1], c3[1]]

        def side(p, q, r):
            return (p[0] - r[0]) * (q[1] - r[1]) - (q[0] - r[0]) * (p[1] - r[1])

        for y in range(int(min(ys)) - 1, int(max(ys)) + 2):
            for x in range(int(min(xs)) - 1, int(max(xs)) + 2):
                p = (x + 0.5, y + 0.5)
                d = [side(p, a, b), side(p, b, c3), side(p, c3, a)]
                if not (any(v < 0 for v in d) and any(v > 0 for v in d)):
                    self.put(x, y, c)

    def outline(self, colour="k"):
        """A dark pixel around the whole silhouette: the crisp desktop-pet look."""
        edge = [(x, y) for y in range(self.h) for x in range(self.w)
                if self.px[y][x] is None and any(
                    self.get(x + dx, y + dy) not in (None, *EXTRA_COLOURS)
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
        for x, y in edge:
            self.px[y][x] = colour

    def stamp(self, kind, x, y):
        for dy, row in enumerate(STAMPS[kind]):
            for dx, ch in enumerate(row):
                if ch != ".":
                    self.put(x + dx, y + dy, ch)

    def over(self, other):
        """Lay another canvas on top of this one."""
        for y in range(self.h):
            for x in range(self.w):
                if other.px[y][x]:
                    self.px[y][x] = other.px[y][x]

    def image(self):
        img = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        for y in range(self.h):
            for x in range(self.w):
                if self.px[y][x]:
                    img.putpixel((x, y), self.palette[self.px[y][x]] + (255,))
        return img


def save(pack: str, animations: dict, sheet: bool = False, scale: int = 5):
    """Write name -> [frames] into characters/<pack>/sprites, replacing what was there."""
    sprites = REPO / "characters" / pack / "sprites"
    sprites.mkdir(parents=True, exist_ok=True)
    for old in sprites.glob("*.png"):
        old.unlink()
    for name, images in animations.items():
        for i, image in enumerate(images):
            image.save(sprites / (f"{name}.png" if len(images) == 1 else f"{name}_{i}.png"))
    print(f"{pack}: {sum(len(v) for v in animations.values())} frames written to {sprites}")
    if sheet:
        w, h = next(iter(animations.values()))[0].size
        pad, columns = 6, max(len(v) for v in animations.values())
        out = Image.new("RGBA", (columns * (w * scale + pad) + pad, len(animations) * (h * scale + pad) + pad),
                        (39, 55, 77, 255))
        for row, images in enumerate(animations.values()):
            for col, image in enumerate(images):
                big = image.resize((w * scale, h * scale), Image.NEAREST)
                out.alpha_composite(big, (pad + col * (w * scale + pad), pad + row * (h * scale + pad)))
        raw = REPO / "art" / "raw" / pack
        raw.mkdir(parents=True, exist_ok=True)
        out.save(raw / "_pixel_sheet.png")
        print(f"{pack}: sheet at {raw / '_pixel_sheet.png'} | rows: {', '.join(animations)}")
