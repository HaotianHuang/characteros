#!/usr/bin/env python3
"""The Fox's own pointer, as the compositor draws it.

The Fox has a seat of its own (chard/hands.py): a second pointer and keyboard beside the
person's. Its pointer is drawn by the compositor, like theirs, from a cursor theme; this writes
that theme, "characteros-fox": an orange arrow, a hand over links and a caret over text, so
the second pointer on the screen is plainly the Fox's and never mistaken for the person's own. The session config gives the person's seat its own theme and every other
seat this one (desktop/sway.config).

  python3 desktop/foxcursor.py <folder>     writes <folder>/characteros-fox/{index.theme,cursors/*}

Written in the Xcursor format (what the compositor's cursor loader reads), in plain Python.
"""
import hashlib
import os
import struct
import sys
from pathlib import Path

ORANGE = (0xE8, 0x77, 0x2A)
EDGE = (0x3A, 0x1E, 0x10)
WHITE = (0xFF, 0xF7, 0xEF)
SIZES = (24, 32, 40, 48, 64, 80)

# Shapes on a 32 x 32 grid: (polygon, hotspot).
ARROW = ([(2, 1), (2, 24), (8, 18.5), (12.5, 28), (16.5, 26.2), (12, 17), (20, 17)], (2, 1))
HAND = ([(10, 3), (14, 3), (14, 12), (24, 13), (25, 25), (20, 30), (11, 30), (5, 21), (7, 17), (10, 19)], (12, 3))
BEAM = ([(11, 3), (21, 3), (21, 6), (17.6, 6), (17.6, 26), (21, 26), (21, 29), (11, 29), (11, 26), (14.4, 26), (14.4, 6), (11, 6)], (16, 16))

NAMES = {
    "arrow": ["default", "left_ptr", "arrow", "top_left_arrow", "context-menu", "help", "progress", "wait", "watch", "copy", "alias",
              "move", "all-scroll", "grab", "grabbing", "not-allowed", "no-drop", "crosshair", "cell", "zoom-in", "zoom-out",
              "col-resize", "row-resize", "n-resize", "s-resize", "e-resize", "w-resize", "ne-resize", "nw-resize", "se-resize",
              "sw-resize", "ew-resize", "ns-resize", "nesw-resize", "nwse-resize", "left_side", "right_side", "top_side", "bottom_side",
              "top_left_corner", "top_right_corner", "bottom_left_corner", "bottom_right_corner", "sb_h_double_arrow",
              "sb_v_double_arrow", "fleur", "dnd-move", "dnd-copy", "dnd-none", "openhand", "closedhand"],
    "hand": ["pointer", "hand1", "hand2", "pointing_hand"],
    "text": ["text", "xterm", "ibeam", "vertical-text"],
}


def inside(poly, x, y):
    hit = False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def coverage(polys, x, y, k, grow=0.0):
    """How much of pixel (x, y) at scale k the polygons cover (4 x 4 samples), grown by `grow` grid units."""
    n = 0
    for sy in range(4):
        for sx in range(4):
            gx, gy = (x + (sx + 0.5) / 4) / k, (y + (sy + 0.5) / 4) / k
            if any(inside(p, gx, gy) or (grow and near(p, gx, gy, grow)) for p in polys):
                n += 1
    return n / 16


def near(poly, x, y, r):
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[i - 1]
        dx, dy = x2 - x1, y2 - y1
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy or 1)))
        if (x1 + t * dx - x) ** 2 + (y1 + t * dy - y) ** 2 <= r * r:
            return True
    return False


def draw(shape, size):
    """ARGB pixels (premultiplied), top row first, for one shape at one size."""
    k = size / 32
    polys = [shape[0]]
    pixels = []
    for y in range(size):
        for x in range(size):
            body = coverage(polys, x, y, k)
            edge = coverage(polys, x, y, k, grow=1.4)
            fill = WHITE if shape is BEAM else ORANGE
            # the edge first, the body over it; then a shadow-free, premultiplied ARGB value
            a = edge
            r, g, b = (EDGE[i] * (edge - body) + fill[i] * body for i in range(3))
            pixels.append((round(a * 255) << 24) | (round(r) << 16) | (round(g) << 8) | round(b))
    return pixels


def xcursor(shape):
    """One Xcursor file holding the shape at each size."""
    images = []
    for size in SIZES:
        hx, hy = (round(v * size / 32) for v in shape[1])
        images.append(struct.pack("<9I", 36, 0xFFFD0002, size, 1, size, size, hx, hy, 0) +
                      struct.pack(f"<{size * size}I", *draw(shape, size)))
    header = struct.pack("<4sIII", b"Xcur", 16, 0x10000, len(images))
    toc, at = b"", 16 + 12 * len(images)
    for size, image in zip(SIZES, images):
        toc += struct.pack("<III", 0xFFFD0002, size, at)
        at += len(image)
    return header + toc + b"".join(images)


def write(folder):
    """Write the theme into `folder` (once: if it is there already, from this same drawing, it is left be)."""
    theme = Path(folder) / "characteros-fox"
    cursors = theme / "cursors"
    stamp = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
    index = f"[Icon Theme]\nName=CharacterOS Fox\nComment=The Fox's own pointer ({stamp})\n"
    if (theme / "index.theme").exists() and (theme / "index.theme").read_text() == index:
        return theme
    cursors.mkdir(parents=True, exist_ok=True)
    for kind, shape in (("arrow", ARROW), ("hand", HAND), ("text", BEAM)):
        first = NAMES[kind][0]
        tmp = cursors / f"{first}.tmp"
        tmp.write_bytes(xcursor(shape))
        os.replace(tmp, cursors / first)
        for name in NAMES[kind][1:]:   # (the other names for the same shape point at it)
            link = cursors / name
            if link.is_symlink() or link.exists():
                link.unlink()
            link.symlink_to(first)
    (theme / "index.theme").write_text(index)
    return theme


if __name__ == "__main__":
    print(write(sys.argv[1] if len(sys.argv) > 1 else Path.home() / ".local/share/icons"))
