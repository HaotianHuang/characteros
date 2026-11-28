"""Four-legged pixel creatures drawn in code: one skeleton, many species.

A species is a palette plus a few choices (ear shape, tail, snout length, markings).
Every pose and animation is shared, so a new species gets the whole set at once.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pixelkit import Canvas  # noqa: E402

W = 48

# Palette keys: o fur, d shaded fur, w markings (belly, muzzle, tail tip), k outline and eyes,
# s socks, p inner ear and tongue.
SPECIES = {
    "fox": {
        "palette": {"o": (236, 124, 38), "d": (196, 88, 26), "w": (252, 244, 228), "k": (58, 36, 30),
                    "s": (92, 52, 36), "p": (244, 150, 150)},
        "ears": "pointed", "tail": "bushy", "snout": 3.6, "socks": True, "tip": True,
    },
    "cat": {
        "palette": {"o": (138, 148, 170), "d": (104, 112, 136), "w": (246, 246, 250), "k": (44, 40, 56),
                    "s": (246, 246, 250), "p": (244, 160, 170)},
        "ears": "pointed", "tail": "thin", "snout": 2.0, "socks": True, "tip": False, "stripes": True,
        "ear_height": 10.0,
    },
    "bunny": {
        "palette": {"o": (232, 222, 208), "d": (198, 184, 168), "w": (255, 255, 255), "k": (70, 54, 50),
                    "s": (232, 222, 208), "p": (246, 170, 180)},
        "ears": "long", "tail": "stub", "snout": 2.2, "socks": False, "tip": True, "height": 42,
    },
    "pup": {
        "palette": {"o": (214, 170, 110), "d": (176, 132, 80), "w": (250, 240, 222), "k": (60, 42, 32),
                    "s": (250, 240, 222), "p": (240, 150, 150)},
        "ears": "floppy", "tail": "thin", "snout": 4.0, "socks": True, "tip": True,
    },
}


class Quadruped:
    def __init__(self, species):
        self.sp = dict(SPECIES[species]) if isinstance(species, str) else dict(species)
        self.w, self.h = W, self.sp.get("height", 36)
        self.ground = self.h - 1

    def canvas(self):
        return Canvas(self.w, self.h, self.sp["palette"])

    # ---- parts -----------------------------------------------------------

    def leg(self, c, x, top, lift=0, lean=0, far=False):
        """One leg from the body down to the ground: fur, then a sock."""
        foot_y = self.ground - 1 - lift
        c.line(x, top, x + lean, foot_y, "d" if far else "o", width=2)
        sock = "s" if self.sp["socks"] else ("d" if far else "o")
        c.line(x + lean * 0.6, foot_y - 3, x + lean, foot_y, sock, width=2)
        c.put(int(round(x + lean)) + 2, foot_y, sock)  # toe

    def tail(self, c, root, angle, length=12.0):
        """From `root`, pointing along `angle` (radians, 0 = right, pi/2 = up)."""
        style = self.sp["tail"]
        tip = (root[0] + math.cos(angle) * length, root[1] - math.sin(angle) * length)
        if style == "stub":
            c.ellipse(root[0] - 1, root[1] - 1, 3.2, 3.0, "w" if self.sp["tip"] else "o")
        elif style == "thin":
            # A slim tail with a curl at the end.
            bend = (root[0] + math.cos(angle) * length * 0.55 - 1.5, root[1] - math.sin(angle) * length * 0.55 + 1)
            c.line(root[0], root[1], bend[0], bend[1], "o", width=2)
            c.line(bend[0], bend[1], tip[0], tip[1] - 2, "o", width=2)
            c.line(tip[0], tip[1] - 2, tip[0] + 2, tip[1] - 4, "w" if self.sp["tip"] else "o", width=2)
        else:
            mid = ((root[0] + tip[0]) / 2, (root[1] + tip[1]) / 2)
            rot = math.atan2(tip[1] - root[1], tip[0] - root[0])
            c.ellipse(mid[0], mid[1], length * 0.68, 5.0, "o", rot)
            c.ellipse(mid[0], mid[1] + 1.5, length * 0.5, 2.2, "d", rot, only=("o",))
            if self.sp["tip"]:
                c.ellipse(tip[0], tip[1], 4.4, 4.0, "w", rot)

    def head(self, c, hx, hy, tilt=0.0, eyes="open", mouth="shut", ears=0.0):
        sp = self.sp

        def at(dx, dy):
            return (hx + dx * math.cos(tilt) - dy * math.sin(tilt), hy + dx * math.sin(tilt) + dy * math.cos(tilt))

        for side, lift in ((-3.6, ears), (2.6, -ears)):
            if sp["ears"] == "long":       # tall, slightly splayed
                c.ellipse(*at(side * 0.9, -12 - lift), 2.3, 8.0, "o", tilt + side * 0.05)
                c.ellipse(*at(side * 0.9, -12 - lift), 1.0, 6.0, "p", tilt + side * 0.05)
            elif sp["ears"] == "floppy":   # hanging down the side of the head
                c.ellipse(*at(side * 1.6 - 1.5, -1 + lift * 0.5), 2.6, 5.6, "d", tilt + 0.25)
            else:
                tall = sp.get("ear_height", 11.5)
                c.triangle(at(side - 2.4, -4), at(side + 2.4, -4.6), at(side + 0.4, -tall - lift), "o")
                c.triangle(at(side - 1.0, -4.6), at(side + 1.4, -5), at(side + 0.4, -tall + 2.5 - lift), "p")
        c.ellipse(hx, hy, 8.0, 7.0, "o", tilt)
        if sp["ears"] == "floppy":         # the near ear lies over the skull
            c.ellipse(*at(-4.5, 0.5), 2.6, 5.8, "d", tilt + 0.25)
        c.ellipse(*at(1.5, 4.0), 7.0, 3.6, "w", tilt, only=("o",))
        reach = sp["snout"]
        c.ellipse(*at(3.0 + reach * 0.66, 2.4), reach, 2.3, "w", tilt)
        nose = at(3.6 + reach, 2.2)
        c.put(nose[0] + 1, nose[1] - 1, "k")
        c.put(nose[0], nose[1] - 1, "k")

        ex, ey = (int(v) for v in at(2.6, -1.2))
        marks = {"open": ((0, -1), (1, -1), (0, 0), (0, 1), (1, 0), (1, 1)),
                 "shut": ((-1, 1), (0, 1), (1, 1), (2, 1)),
                 "happy": ((-1, 1), (0, 0), (1, 0), (2, 1)),
                 "wide": tuple((dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))}[eyes]
        for dx, dy in marks:
            c.put(ex + dx, ey + dy, "k")
        if eyes in ("open", "wide"):
            c.put(ex + 1, ey - 1, "w")  # a glint
        mx, my = at(3.4 + reach * 0.45, 4.2)
        if mouth == "open":
            c.ellipse(mx, my + 0.6, 2.0, 1.8, "k")
            c.put(mx, my + 1, "p")
        elif mouth == "smile":
            c.put(mx, my, "k")
            c.put(mx + 1, my, "k")

    def stripes(self, c, bx, by):
        if self.sp.get("stripes"):
            for dx in (-6, -2, 2):
                c.line(bx + dx, by - 6, bx + dx - 1, by - 2, "d")
                c.line(bx + dx + 1, by - 6, bx + dx, by - 2, "d")

    # ---- poses -----------------------------------------------------------

    def stand(self, body_y=0.0, body_tilt=0.0, head=(0, 0), head_tilt=0.0, legs=(0, 0, 0, 0),
              leans=(0, 0, 0, 0), tail=0.5, eyes="open", mouth="shut", ears=0.0, extras=()):
        """On all fours. Offsets are in pixels; `tail` runs 0 (drooping) to 1 (up)."""
        c = self.canvas()
        bx, by = 21.0, self.ground - 13.0 + body_y
        rear = (bx - 9, by + 9 * math.sin(body_tilt))
        front = (bx + 9, by - 9 * math.sin(body_tilt))
        self.tail(c, (rear[0], rear[1] - 1), math.radians(200 - tail * 75))
        self.leg(c, rear[0] + 3, rear[1] + 2, legs[1], leans[1], far=True)
        self.leg(c, front[0] - 3, front[1] + 2, legs[3], leans[3], far=True)
        c.ellipse(bx, by, 11.5, 6.2, "o", -body_tilt)
        self.stripes(c, bx, by)
        c.ellipse(bx - 1, by + 3.4, 10, 3, "d", -body_tilt, only=("o",))
        c.ellipse(front[0] - 1, front[1] + 3, 4.6, 4.2, "w", only=("o", "d"))
        self.leg(c, rear[0], rear[1] + 2, legs[0], leans[0])
        self.leg(c, front[0], front[1] + 2, legs[2], leans[2])
        self.head(c, front[0] + 4 + head[0], front[1] - 7 + head[1], head_tilt, eyes, mouth, ears)
        c.outline()
        for kind, x, y in extras:
            c.stamp(kind, x, y)
        return c.image()

    def curled(self, breath=0.0, z=0):
        """Asleep: a low loaf with the tail wrapped round and the chin down."""
        c, g = self.canvas(), self.ground
        by = g - 6 - breath
        c.ellipse(22, by, 13, 6.4 + breath, "o")
        self.stripes(c, 22, by + 1)
        c.ellipse(21, by + 3.2, 11.5, 3, "d", only=("o",))
        if self.sp["tail"] == "bushy":   # swept forward along the ground, tip under the chin
            c.ellipse(17, g - 3, 11, 3.2, "o")
            c.ellipse(17, g - 1.8, 9.5, 1.6, "d", only=("o",))
            if self.sp["tip"]:
                c.ellipse(27.5, g - 3, 3.6, 3.0, "w")
        elif self.sp["tail"] == "thin":
            c.line(9, g - 3, 24, g - 1, "o", width=2)
        else:
            self.tail(c, (10, g - 6), math.pi)
        c.outline()
        head = self.canvas()
        self.head(head, 33.0, g - 6.5, 0.25, "shut", "shut", -1.5)
        head.outline()
        c.over(head)
        if z >= 1:
            c.stamp("z", 38, max(0, g - 24))
        if z >= 2:
            c.stamp("Z", 42, max(0, g - 32))
        return c.image()

    def sitting(self, head=(0, 0), head_tilt=0.0, eyes="open", mouth="shut", tail=0.25, ears=0.0, extras=()):
        """Sat upright on its haunches, front legs straight."""
        c, g = self.canvas(), self.ground
        hip = (17.0, g - 6.0)
        self.tail(c, (hip[0] - 3, hip[1] + 2), math.radians(200 - tail * 60), 11.0)
        c.ellipse(hip[0], hip[1], 7.4, 6.6, "o")
        c.ellipse(hip[0] - 0.5, hip[1] + 3.2, 6.4, 3.2, "d", only=("o",))
        c.ellipse(23.5, g - 11, 6.4, 9.6, "o", 0.38)
        c.ellipse(26.5, g - 9.5, 3.6, 6.6, "w", 0.3, only=("o", "d"))
        sock = "s" if self.sp["socks"] else "o"
        c.line(15, g - 1, 21, g - 1, sock)
        c.line(15, g - 2, 20, g - 2, sock)
        for x in (26, 29):
            c.line(x, g - 9, x, g - 1, "o", width=2)
            c.line(x, g - 4, x, g - 1, sock, width=2)
            c.put(x + 2, g - 1, sock)
        c.outline()
        top = self.canvas()
        self.head(top, 30.0 + head[0], g - 23.0 + head[1], head_tilt, eyes, mouth, ears)
        top.outline()
        c.over(top)
        for kind, x, y in extras:
            c.stamp(kind, x, y)
        return c.image()

    def dangling(self, swing=0.0, eyes="wide"):
        """Held by the scruff: body hanging straight down, legs loose."""
        c, g = self.canvas(), self.ground
        cx = 24.0 + swing
        self.tail(c, (cx - 4, g - 9), math.radians(245 + swing * 6), 9.0)
        c.ellipse(cx, g - 13, 6.2, 10, "o", swing * 0.05)
        c.ellipse(cx + 1.5, g - 12, 3.4, 7, "w", only=("o",))
        sock = "s" if self.sp["socks"] else "o"
        for x, lean in ((cx - 4, -1), (cx + 1, 0), (cx + 4, 1)):
            c.line(x, g - 6, x + lean + swing * 0.6, g - 1, "o", width=2)
            c.line(x + lean * 0.5 + swing * 0.4, g - 3, x + lean + swing * 0.6, g - 1, sock, width=2)
        c.outline()
        top = self.canvas()
        self.head(top, cx + 1, g - 26.0, 0.0, eyes, "open" if eyes == "wide" else "shut", 1.5)
        top.outline()
        c.over(top)
        return c.image()

    # ---- animations ------------------------------------------------------

    def frames(self):
        """Every animation, as name -> list of images."""
        s = self.stand
        stride = [(1, 0, 0, 1), (0, 0, 0, 0), (0, 1, 1, 0), (0, 0, 0, 0)]
        reach = [(2, -2, -2, 2), (0, 0, 0, 0), (-2, 2, 2, -2), (0, 0, 0, 0)]
        return {
            "idle": [s(tail=0.55), s(body_y=0.5, tail=0.6)],
            "blink": [s(tail=0.55, eyes="shut")],
            "walk": [s(legs=stride[i], leans=reach[i], body_y=(0, -1, 0, -1)[i], tail=0.6 + 0.1 * (i % 2))
                     for i in range(4)],
            "tilt": [s(tail=0.55, head_tilt=-0.35, head=(-1, 1), ears=1)],
            "happy": [s(tail=0.9, eyes="happy", mouth="smile", body_y=-1 * (i % 2), ears=1) for i in range(2)],
            "yawn": [s(tail=0.3, eyes="shut", mouth="open", head=(0, -1), head_tilt=-0.2)],
            "sniff": [s(tail=0.4, head=(2, 5 + i), head_tilt=0.35, body_tilt=-0.06) for i in range(2)],
            "stretch": [s(body_y=3, body_tilt=-0.2, head=(2, 4), head_tilt=0.2, leans=(0, 0, 4, 4),
                          tail=0.95, eyes="shut")],
            "crouch": [s(body_y=4, body_tilt=-0.18, head=(1, 3), tail=0.75 + 0.15 * i, leans=(1, 1, 2, 2),
                         eyes="wide") for i in range(2)],
            "jump": [s(body_y=-2, body_tilt=0.22, legs=(3, 3, 2, 2), leans=(-4, -4, 4, 4), tail=0.35,
                       eyes="wide", ears=1)],
            "eat": [s(tail=0.7, head=(2, 6), head_tilt=0.4, eyes="happy", mouth="open" if i else "shut")
                    for i in range(2)],
            "sit": [self.sitting(), self.sitting(tail=0.35)],
            "sit_happy": [self.sitting(eyes="happy", mouth="smile", tail=0.5, ears=1)],
            "sleep": [self.curled(0.0, 1), self.curled(0.6, 2)],
            "held": [self.dangling(-1.5), self.dangling(1.5)],
        }
