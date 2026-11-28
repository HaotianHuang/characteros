#!/usr/bin/env python3
"""Draws the Teacher as a pixel owl in a mortarboard, in code.

  python3 art/pixel_owl.py [--sheet]     # writes characters/teacher/sprites/*.png
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pixelkit import Canvas, save  # noqa: E402

W, H = 48, 40
GROUND = H - 1
PALETTE = {
    "b": (150, 104, 68),    # brown feathers
    "d": (110, 74, 48),     # wings and shading
    "c": (238, 216, 172),   # cream chest and face
    "w": (255, 255, 255),   # eyes
    "k": (48, 32, 28),      # outline, pupils
    "o": (240, 156, 40),    # beak and feet
    "n": (40, 58, 94),      # mortarboard
    "g": (246, 202, 64),    # tassel
    "r": (214, 72, 60),     # pointer tip
    "t": (120, 86, 60),     # pointer stick
}


def owl(lean=0.0, bob=0.0, eyes="open", look=1, brows=None, wing_l=0.0, wing_r=0.0, feet=(0, 0),
        beak="shut", pointer=False, cap=True, tuck=0.0, extras=()):
    """One frame. `wing_*` runs 0 (folded) to 1 (raised); `lean` tips the body sideways."""
    c = Canvas(W, H, PALETTE)
    cx = 19.0 + lean * 2
    base = GROUND - 2 - bob           # where the body meets the feet
    top = base - 25 + tuck            # crown of the head

    # Feet first; the body sits on them.
    for i, x in enumerate((cx - 5, cx + 2)):
        y = GROUND - feet[i]
        c.rect(x, y - 1, x + 3, y, "o")
        c.put(x + 4, y, "o")

    # Wings behind the body when folded, in front and out when raised.
    def wing(side, lift):
        root = (cx + side * 9.5, top + 12)
        angle = math.radians(8 + lift * 125) * side  # folded hangs down; raised sweeps up and out
        tip = (root[0] + math.sin(angle) * 11, root[1] + math.cos(angle) * 11)
        mid = ((root[0] + tip[0]) / 2, (root[1] + tip[1]) / 2)
        c.ellipse(mid[0], mid[1], 3.4, 6.6, "d", -angle)
        return tip

    wing(-1, wing_l)
    tip_r = wing(1, wing_r)

    # One egg for body and head, a cream chest, and a few feather ticks.
    c.ellipse(cx, (top + base) / 2 + 1, 10.5, 13.2, "b", lean * 0.08)
    c.ellipse(cx + 0.5, base - 8, 7, 8, "c", only=("b",))
    for fx, fy in ((-3, -11), (1, -11), (4, -9), (-4, -7), (0, -7), (3, -5), (-2, -4)):
        c.put(cx + fx, base + fy, "b")
        c.put(cx + fx + 1, base + fy, "b")
    # Ear tufts.
    for side in (-1, 1):
        c.triangle((cx + side * 9, top + 5), (cx + side * 4, top + 2), (cx + side * 9.5, top - 3), "b")

    # Face: two big discs, a beak between and just below.
    ey = top + 9
    for side in (-1, 1):
        ex = cx + side * 4.6
        c.ellipse(ex, ey, 5.2, 5.2, "c")
        c.ellipse(ex, ey, 4.0, 4.0, "k" if eyes in ("shut", "happy") else "w")
        if eyes in ("shut", "happy"):
            c.ellipse(ex, ey, 4.0, 4.0, "c")
            for dx in (-2, -1, 0, 1):
                dy = (1 if dx in (-2, 1) else 0) if eyes == "happy" else 0
                c.put(ex + dx, ey + dy, "k")
        else:
            px, py = ex - 1 + look * 1.2, ey - 1 + (1 if eyes == "down" else 0)
            size = 3 if eyes == "wide" else 2
            c.rect(px, py, px + size - 1, py + size - 1, "k")
    if brows == "stern":  # angled down toward the beak
        for side in (-1, 1):
            for i in range(5):
                c.put(cx + side * (7.5 - i), top + 3 + i * 0.6, "k")
                c.put(cx + side * (7.5 - i), top + 4 + i * 0.6, "k")
    c.triangle((cx - 1.6, ey + 2.5), (cx + 1.6, ey + 2.5), (cx, ey + 6.2 + (1.5 if beak == "open" else 0)), "o")
    if beak == "open":
        c.put(cx - 0.5, ey + 5, "k")

    c.outline()

    if cap:
        # Mortarboard: a flat board wider than the head, tipped a little, on a short band.
        cy = top - 1
        c.rect(cx - 5, cy - 1, cx + 4, cy + 1, "n")                 # the band round the head
        for row, (left, right) in enumerate(((-3, 11), (-8, 9), (-11, 6), (-6, 1))):
            c.rect(cx + left, cy - 5 + row, cx + right, cy - 5 + row, "n")  # the board, seen from above
        c.put(cx, cy - 4, "g")                                      # its button
        c.line(cx + 9, cy - 3, cx + 11, cy + 3, "g")                # the tassel
        c.put(cx + 11, cy + 4, "g")
        c.put(cx + 12, cy + 4, "g")

    if pointer:  # a stick held in the raised right wing
        c.line(tip_r[0], tip_r[1], tip_r[0] + 8, tip_r[1] - 6, "t")
        c.rect(tip_r[0] + 8, tip_r[1] - 8, tip_r[0] + 9, tip_r[1] - 7, "r")
    for kind, x, y in extras:
        c.stamp(kind, x, y)
    return c.image()


def frames():
    return {
        "idle": [owl(), owl(bob=1)],
        "blink": [owl(eyes="shut")],
        "walk": [owl(lean=-1, feet=(2, 0)), owl(bob=1), owl(lean=1, feet=(0, 2)), owl(bob=1)],
        "tilt": [owl(lean=1.6, look=-1)],
        "point": [owl(wing_r=0.75, pointer=True), owl(wing_r=0.85, pointer=True, bob=1)],
        "scold": [owl(brows="stern", wing_r=0.9, pointer=True, beak="open"),
                  owl(brows="stern", wing_r=0.65, pointer=True, bob=1)],
        "happy": [owl(eyes="happy", wing_l=0.5, wing_r=0.5), owl(eyes="happy", wing_l=0.7, wing_r=0.7, bob=1)],
        "yawn": [owl(eyes="shut", beak="open", wing_l=0.4, wing_r=0.4)],
        "jump": [owl(wing_l=1.0, wing_r=1.0, feet=(2, 2), eyes="wide"),
                 owl(wing_l=0.45, wing_r=0.45, feet=(2, 2), eyes="wide")],
        "sit": [owl(tuck=2, bob=-1), owl(tuck=3, bob=-1)],
        "sleep": [owl(eyes="shut", tuck=3, bob=-1, extras=(("z", 33, 8),)),
                  owl(eyes="shut", tuck=4, bob=-1, extras=(("z", 33, 8), ("Z", 37, 1)))],
        "held": [owl(eyes="wide", wing_l=0.55, wing_r=0.3, feet=(-1, 1), lean=-0.6),
                 owl(eyes="wide", wing_l=0.3, wing_r=0.55, feet=(1, -1), lean=0.6)],
    }


if __name__ == "__main__":
    save("teacher", frames(), sheet="--sheet" in sys.argv)
