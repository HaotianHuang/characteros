"""Characters drawn afresh for every frame, so they are alive between their poses.

A creature here is not a set of pictures. It is a few soft shapes (ovals, limbs, triangles)
laid onto a tiny grid with hard edges and a dark outline, many times a second, from numbers:
how far through a breath it is, where its tail has swung to, which way it is looking. So a
tail sways, a chest rises, ears twitch and legs cycle smoothly, and it is still crisp pixel
art. The fox is the fox of Desktop Fox (its author's own, the same shapes and poses); the
owl is drawn the same way.

    frame("fox", "walk", t, phase=..., look=(1, 0))   ->  a Frame: .w, .h, .data (BGRA), .ground, .centre

Needs numpy. `available()` says whether it is there; the shell falls back to a pack's
drawn sprites without it.
"""
from __future__ import annotations

import math

try:
    import numpy as np
except ImportError:   # the shell then shows the pack's sprites instead
    np = None

W, H = 64, 48
FOOT = 44.8        # where feet meet the ground, in the grid
ANCHOR_Y = 47      # the row that sits on the ground line
HEAD_SCALE = 1.12

OUT = 1
PALETTES = {
    "fox": [None, (46, 27, 23), (238, 124, 52), (205, 94, 40), (255, 246, 232), (238, 216, 192), (72, 43, 38), (54, 32, 28),
            (33, 21, 19), (255, 255, 255), (255, 138, 128), (252, 196, 172), (96, 32, 38), (236, 100, 112), (252, 162, 94),
            (40, 44, 58), (90, 200, 240)],
    # the owl: outline, feathers, far feathers, cream, cream shade, wing, wing shade, eye, white, blush, beak, -, -, light feather, glasses, -
    "owl": [None, (44, 30, 28), (158, 112, 78), (124, 84, 58), (250, 236, 208), (232, 208, 170), (112, 76, 54), (92, 62, 46),
            (30, 22, 22), (255, 255, 255), (250, 150, 130), (244, 164, 58), (96, 32, 38), (236, 100, 112), (190, 146, 104),
            (40, 44, 58), (90, 200, 240)],
}
C = {"OUT": 1, "OR": 2, "OR2": 3, "CR": 4, "CR2": 5, "DK": 6, "DK2": 7, "EYE": 8, "WH": 9, "BL": 10, "EAR": 11, "MO": 12, "TO": 13,
     "ORL": 14, "SET": 15, "LED": 16}
CH = {"E": 8, "w": 9, "B": 10, "M": 12, "T": 13, "D": 6, "C": 4, "O": 1, "K": 11, "S": 15, "L": 16}


def available() -> bool:
    return np is not None


class Pix:
    """The grid being drawn on: a colour and a layer for every dot."""

    def __init__(self, w=W, h=H):
        self.w, self.h = w, h
        self.col = np.zeros((h, w), np.uint8)
        self.grp = np.zeros((h, w), np.uint8)
        self.out = np.zeros((h, w), np.uint8)
        self.m = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
        self.stack = []
        self.z, self.sc, self.clip = 1, 1.0, h

    def save(self):
        self.stack.append((list(self.m), self.sc))

    def restore(self):
        self.m, self.sc = self.stack.pop()

    def scale(self, s):
        m = self.m
        m[0] *= s; m[1] *= s; m[2] *= s; m[3] *= s
        self.sc *= s

    def translate(self, x, y):
        m = self.m
        m[4] += m[0] * x + m[2] * y
        m[5] += m[1] * x + m[3] * y

    def rotate(self, a):
        m, c, s = self.m, math.cos(a), math.sin(a)
        a0, b0, c0, d0 = m[0], m[1], m[2], m[3]
        m[0], m[1] = a0 * c + c0 * s, b0 * c + d0 * s
        m[2], m[3] = -a0 * s + c0 * c, -b0 * s + d0 * c

    def tf(self, x, y):
        m = self.m
        return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]

    def angle(self):
        return math.atan2(self.m[1], self.m[0])

    def _box(self, x0, y0, x1, y1):
        """The part of the grid a shape could touch: its slices and the centres of its dots."""
        x0, x1 = max(0, math.floor(x0)), min(self.w - 1, math.ceil(x1))
        y0, y1 = max(0, math.floor(y0)), min(self.h - 1, self.clip, math.ceil(y1))
        if x1 < x0 or y1 < y0:
            return None
        ys, xs = np.mgrid[y0:y1 + 1, x0:x1 + 1]
        return (slice(y0, y1 + 1), slice(x0, x1 + 1)), xs + 0.5, ys + 0.5

    def _fill(self, where, mask, c):
        self.col[where][mask] = c
        self.grp[where][mask] = self.z

    def put(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h and y <= self.clip:
            self.col[y, x] = c
            self.grp[y, x] = self.z

    def ellipse(self, cx, cy, rx, ry, c, rot=0.0):
        X, Y = self.tf(cx, cy)
        a = rot + self.angle()
        rx, ry = rx * self.sc, ry * self.sc
        R = max(rx, ry) + 1
        box = self._box(X - R, Y - R, X + R, Y + R)
        if box is None:
            return
        where, px, py = box
        dx, dy = px - X, py - Y
        co, si = math.cos(a), math.sin(a)
        u, v = dx * co + dy * si, -dx * si + dy * co
        self._fill(where, u * u / (rx * rx) + v * v / (ry * ry) <= 1, c)

    def circle(self, cx, cy, r, c):
        self.ellipse(cx, cy, r, r, c)

    def line(self, x0, y0, x1, y1, w, c):
        X0, Y0 = self.tf(x0, y0)
        X1, Y1 = self.tf(x1, y1)
        r = w * self.sc / 2
        box = self._box(min(X0, X1) - r, min(Y0, Y1) - r, max(X0, X1) + r, max(Y0, Y1) + r)
        if box is None:
            return
        where, px, py = box
        vx, vy = X1 - X0, Y1 - Y0
        px, py = px - X0, py - Y0
        t = np.clip((px * vx + py * vy) / (vx * vx + vy * vy or 1e-6), 0, 1)
        dx, dy = px - t * vx, py - t * vy
        self._fill(where, dx * dx + dy * dy <= r * r, c)

    def tri(self, ax, ay, bx, by, cx, cy, c):
        A, B, D = self.tf(ax, ay), self.tf(bx, by), self.tf(cx, cy)
        box = self._box(min(A[0], B[0], D[0]), min(A[1], B[1], D[1]), max(A[0], B[0], D[0]), max(A[1], B[1], D[1]))
        if box is None:
            return
        where, px, py = box

        def edge(p, q):
            return (q[0] - p[0]) * (py - p[1]) - (q[1] - p[1]) * (px - p[0])
        d1, d2, d3 = edge(A, B), edge(B, D), edge(D, A)
        neg = (d1 < 0) | (d2 < 0) | (d3 < 0)
        pos = (d1 > 0) | (d2 > 0) | (d3 > 0)
        self._fill(where, ~(neg & pos), c)

    def block(self, x, y, rows):
        """A small pattern of dots (an eye, a nose) set down whole, never turned."""
        X, Y = self.tf(x, y)
        ox, oy = math.floor(X), math.floor(Y)
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                c = CH.get(ch)
                if c:
                    self.put(ox + i, oy + j, c)

    def finish(self, soft=(4, 3), shade=3):
        """The outline: round the whole shape, and wherever a nearer part overlaps a farther one."""
        col, grp = self.col, self.grp
        out = col.copy()
        filled = col > 0
        decided = np.zeros_like(filled)
        edge = np.zeros_like(filled)
        for dy, dx in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            ncol = np.zeros_like(col)
            ngrp = np.zeros_like(grp)
            src = (slice(max(0, dy), self.h + min(0, dy)), slice(max(0, dx), self.w + min(0, dx)))
            dst = (slice(max(0, -dy), self.h + min(0, -dy)), slice(max(0, -dx), self.w + min(0, -dx)))
            ncol[dst], ngrp[dst] = col[src], grp[src]
            behind = filled & (ncol > 0) & (ngrp < grp) & ~decided
            out[behind] = np.where((grp[behind] == soft[0]) & (ngrp[behind] == soft[1]), shade, OUT)
            decided |= behind
            edge |= ~filled & (ncol > 0)
        out[edge] = OUT
        self.out = out


class Frame:
    """One finished picture: BGRA bytes as the screen wants them, and where its feet are."""

    def __init__(self, pix, palette):
        table = np.zeros((len(palette), 4), np.uint8)
        for i, rgb in enumerate(palette):
            if rgb:
                table[i] = (rgb[2], rgb[1], rgb[0], 255)
        self.w, self.h = pix.w, pix.h
        self.data = bytearray(table[pix.out].tobytes())
        self.ground, self.centre = ANCHOR_Y, 32
        rows = np.flatnonzero(pix.out.any(axis=1))
        self.top = int(rows[0]) if len(rows) else 0
        self._surface = None

    def surface(self, cairo):
        if self._surface is None:
            self._surface = cairo.ImageSurface.create_for_data(self.data, cairo.FORMAT_ARGB32, self.w, self.h, self.w * 4)
        return self._surface


# ------------------------------------------------------------------ the fox

def _ear(p, b1, b2, tip, ang, far):
    mx, my = (b1[0] + b2[0]) / 2, (b1[1] + b2[1]) / 2
    co, si = math.cos(ang), math.sin(ang)
    T = (mx + (tip[0] - mx) * co - (tip[1] - my) * si, my + (tip[0] - mx) * si + (tip[1] - my) * co)
    p.tri(*b1, *b2, *T, C["OR2"] if far else C["OR"])
    cx, cy = (b1[0] + b2[0] + T[0]) / 3, (b1[1] + b2[1] + T[1]) / 3

    def s(q, k):
        return cx + (q[0] - cx) * k, cy + (q[1] - cy) * k + 0.9
    p.tri(*s(b1, 0.55), *s(b2, 0.55), *s(T, 0.6), C["EAR"])

    def L(a, b, t):
        return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
    p.tri(*T, *L(T, b1, 0.34), *L(T, b2, 0.34), C["DK"])


EYES = {
    "open": (["wE", "EE", "EE"], 0, 0),
    "wide": (["wEE", "EEE", "EEE"], -0.5, -0.5),
    "half": (["EE", "EE"], 0, 1),
    "closed": (["EE"], 0, 1.5),
    "happy": ([".E.", "E.E"], -0.5, 0.5),
}


def _fox_head(p, h):
    p.save()
    p.translate(round(h["x"]), round(h["y"]))
    if h.get("tilt"):
        p.rotate(h["tilt"])
    p.scale(HEAD_SCALE)
    flat = h.get("earFlat", 0)
    _ear(p, (1, -5.4), (6.6, -2.6), (5.4, -12.2), flat * 0.95 + h.get("earR", 0), True)
    _ear(p, (-7.2, -2.2), (-1.4, -5.6), (-5.8, -12.8), -flat * 0.95 + h.get("earL", 0), False)
    p.ellipse(0, 0, 7.6, 6.3, C["OR"])
    p.tri(-7.2, 0.4, -4, 3.4, -9.2, 4.6, C["CR"])   # cheek tuft
    p.ellipse(2, 3, 5.8, 3.3, C["CR"])              # lower face
    p.ellipse(6.4, 2.2, 3.4, 2.3, C["CR"])          # snout
    p.block(8.2, 1.1, ["EE"])                       # nose
    rows, ex, ey = EYES.get(h.get("eyes"), EYES["open"])
    look = h.get("look", (0, 0)) if h.get("eyes") in ("open", "wide", "half") else (0, 0)
    p.block(-3.5 + ex + look[0], -2.6 + ey + look[1], rows)
    p.block(2.1 + ex + look[0], -2.6 + ey + look[1], rows)
    if h.get("blush"):
        p.block(-5.6, 1.4, ["BB"])
        p.block(3.3, 1.6, ["BB"])
    mouth, t = h.get("mouth"), h.get("t", 0)
    if mouth == "open":
        p.ellipse(6.6, 4.4, 1.7, 1.2, C["MO"])
        p.block(6.4, 4.8, ["T"])
    elif mouth == "yawn":
        p.ellipse(6.2, 4.6, 2.4, 2.2, C["MO"])
        p.ellipse(6.2, 5.8, 1.4, 0.9, C["TO"])
    elif mouth == "chew":
        if math.sin(t * 16) > 0:
            p.ellipse(6.6, 4.3, 1.5, 1, C["MO"])
        else:
            p.block(6, 4.2, ["MM"])
    if h.get("goggles"):    # gone in deep: a visor over its eyes on a strap, and a light running along the lens
        p.z += 1
        p.line(-7.6, -1.6, -4.6, -2.4, 1.3, C["SET"])
        p.ellipse(-0.4, -2.1, 5.6, 2.6, C["SET"])
        p.line(-4.2, -2.2, 3.6, -2.2, 0.55, C["LED"])
        p.block(-3.6 + ((t * 5.0) % 8.0), -2.7, ["w"])
        p.z -= 1
    if h.get("headset"):    # dropped in: a band over the head, a cup on the ear, a little microphone
        p.z += 1
        for i in range(9):
            a = math.pi * (1.08 + 0.5 * i / 8)
            p.circle(-0.6 + math.cos(a) * 8.6, 0.6 + math.sin(a) * 8.4, 0.9, C["SET"])
        p.ellipse(-6.4, 0.2, 2.2, 3.0, C["SET"])
        p.line(-6.0, 2.4, 2.0, 6.6, 0.9, C["SET"])
        p.block(2.2, 6.0, ["L"] if math.sin(t * 6) > -0.3 else ["S"])
        p.z -= 1
    p.restore()


def _tail(p, T):
    n, s = 26, T.get("s", 1)
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        x = u * u * T["bx"] + 2 * u * t * T["cx"] + t * t * T["tx"]
        y = u * u * T["by"] + 2 * u * t * T["cy"] + t * t * T["ty"]
        r = (2 + 3.7 * math.sin(math.pi * (0.15 + 0.75 * t))) * s
        p.circle(x, y, r, C["CR"] if t > 0.78 else C["OR"])


def _leg(p, L, far):
    w = L.get("w") or (2.3 if far else 2.7)
    up, lo = (C["OR2"], C["DK2"]) if far else (C["OR"], C["DK"])
    if "kx" in L:
        p.line(L["hx"], L["hy"], L["kx"], L["ky"], w + 0.6, up)
        p.line(L["kx"], L["ky"], L["fx"], L["fy"], w, lo)
    else:
        k = L.get("k", 0.42)
        sx, sy = L["hx"] + (L["fx"] - L["hx"]) * k, L["hy"] + (L["fy"] - L["hy"]) * k
        p.line(L["hx"], L["hy"], sx, sy, w, up)
        p.line(sx, sy, L["fx"], L["fy"], w, lo)
    if L.get("paw"):
        p.ellipse(L["fx"] + 0.7, L["fy"] - 0.2, 1.9, 1.15, lo)


def draw_fox(p, r):
    p.col[:] = 0
    p.grp[:] = 0
    p.m, p.sc, p.stack, p.z = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0], 1.0, [], 1
    p.clip = p.h - 1 if r.get("air") else 45
    p.save()
    if r.get("dx") or r.get("dy"):
        p.translate(r.get("dx", 0), r.get("dy", 0))
    if r.get("rot"):
        px, py = r.get("px", 32), r.get("py", 32)
        p.translate(px, py)
        p.rotate(r["rot"])
        p.translate(-px, -py)
    legs = r.get("legs", [])

    def el(name, c):
        o = r.get(name)
        if o:
            p.ellipse(o["x"], o["y"], o["rx"], o["ry"], c, o.get("rot", 0))
    tail = r.get("tail")
    if tail and not tail.get("front"):
        p.z = 1
        _tail(p, tail)
    p.z = 2
    for L in legs:
        if L.get("far"):
            _leg(p, L, True)
    p.z = 3
    el("body", C["OR"]); el("neck", C["OR"]); el("belly", C["CR"]); el("chest", C["CR"])
    for L in legs:
        if L.get("front") and not L.get("far"):
            _leg(p, L, False)
    p.z = 4
    el("thigh", C["OR"])
    for L in legs:
        if not L.get("front") and not L.get("far"):
            _leg(p, L, False)
    el("hindPaw", C["DK"])
    p.z = 5
    if r.get("head"):
        _fox_head(p, r["head"])
    if tail and tail.get("front"):
        p.z = 7
        _tail(p, tail)
    p.restore()
    p.finish()


def _wag(o, amp, spd):
    return math.sin(o.get("t", 0) * o.get("wagSpeed", spd)) * o.get("wag", amp)


def _face(o, **d):
    eyes = o.get("eyes") or d.get("eyes") or "open"
    if o.get("blink") and eyes in ("open", "wide", "half"):
        eyes = "closed"
    return {"eyes": eyes, "look": o.get("look", (0, 0)), "mouth": o.get("mouth") or d.get("mouth"),
            "blush": o.get("blush", d.get("blush")), "earFlat": o.get("earFlat", d.get("earFlat", 0)),
            "earL": o.get("earL", 0), "earR": o.get("earR", 0), "tilt": d.get("tilt", 0) + o.get("tilt", 0),
            "t": o.get("t", 0), "headset": o.get("headset"), "goggles": o.get("goggles")}


def stand(o):
    t, ph, st, low, rp = o.get("t", 0), o.get("phase", 0), o.get("stride", 0), o.get("lower", 0), o.get("rump", 0)
    br = math.sin(t * 2.4) * 0.3
    bob = -abs(math.sin(ph)) * 0.9 * min(1, st / 2) if st else 0
    by = 31.5 + low + bob
    hip = by + 3
    legs = []

    def add(x, ph2, far, front):
        sw = math.sin(ph2) * st
        lift = max(0, -math.cos(ph2)) * min(2, st * 0.6) if st else 0
        if not front:
            x += rp
        L = {"hx": x, "hy": hip, "fx": x + sw, "fy": FOOT - lift, "far": far, "front": front, "paw": True}
        if not front:
            L["kx"], L["ky"] = x - 2 + sw * 0.4, (hip + FOOT) / 2 + 1.2 - lift * 0.5
        legs.append(L)
    add(34.2, ph + math.pi, True, True)
    add(19.2, ph, True, False)
    add(38.6, ph, False, True)
    add(23.6, ph + math.pi, False, False)
    w = _wag(o, 1.2, 1.6)
    if o.get("stalk"):
        neck = {"x": 40, "y": by - 2, "rx": 4.6, "ry": 4.6}
        chest = {"x": 41.2, "y": by + 0.5, "rx": 2.6, "ry": 3}
        hd = dict(_face(o), x=46.5, y=by - 6.5)
    elif o.get("headDown"):
        neck = {"x": 41, "y": by + 0.5, "rx": 4.6, "ry": 4.6}
        chest = {"x": 41, "y": by + 2.5, "rx": 2.4, "ry": 2.4}
        hd = dict(_face(o, tilt=0.5), x=47, y=by + 4.5 + o.get("headBob", 0))
    else:
        neck = {"x": 38.5, "y": by - 3.5, "rx": 4.6, "ry": 5}
        chest = {"x": 40.2, "y": by - 0.5, "rx": 2.8, "ry": 3.6}
        hd = dict(_face(o), x=44, y=by - 9.5)
    tail = ({"bx": 19.5 + rp, "by": by - 1, "cx": 10 + rp, "cy": by + 1.5, "tx": 3 + rp + w * 0.3, "ty": by - 3 + w} if o.get("stalk")
            else {"bx": 19.5, "by": by - 2, "cx": 9, "cy": by, "tx": 5 + w * 0.3, "ty": by - 11 + w})
    return {"body": {"x": 30 + rp * 0.5, "y": by, "rx": 11, "ry": 6 + br}, "neck": neck, "chest": chest,
            "belly": {"x": 31, "y": by + 3, "rx": 8, "ry": 2.4}, "thigh": {"x": 22.5 + rp, "y": by, "rx": 5, "ry": 5.2},
            "legs": legs, "tail": tail, "head": hd, "dx": o.get("dx", 0)}


def sit(o):
    t = o.get("t", 0)
    br, w = math.sin(t * 2.4) * 0.3, _wag(o, 0.8, 1.3)
    return {"body": {"x": 31, "y": 35.5, "rx": 7.2, "ry": 8.6 + br * 0.5, "rot": 0.3},
            "neck": {"x": 36, "y": 27.5, "rx": 4.6, "ry": 4.6}, "chest": {"x": 36.3, "y": 31, "rx": 3, "ry": 5.2, "rot": 0.3},
            "thigh": {"x": 27, "y": 38.8, "rx": 6, "ry": 5.6}, "hindPaw": {"x": 31.5, "y": 44.6, "rx": 3.3, "ry": 1.3},
            "legs": [{"hx": 34, "hy": 35, "fx": 34.3, "fy": FOOT, "far": True, "front": True, "paw": True, "k": 0.5},
                     {"hx": 37, "hy": 35, "fx": 37.5, "fy": FOOT, "far": False, "front": True, "paw": True, "k": 0.5}],
            "tail": {"bx": 25, "by": 40, "cx": 10, "cy": 42, "tx": 8 + w * 0.3, "ty": 32 + w, "s": 0.92},
            "head": dict(_face(o), x=39, y=20), "dx": o.get("dx", 0)}


def loaf(o):
    t = o.get("t", 0)
    br, w = math.sin(t * 2) * 0.3, _wag(o, 0.6, 1.1)
    return {"body": {"x": 30, "y": 39.5, "rx": 12, "ry": 5.6 + br}, "neck": {"x": 38, "y": 36, "rx": 4.6, "ry": 4.6},
            "chest": {"x": 40.5, "y": 39, "rx": 2.8, "ry": 3.2}, "thigh": {"x": 22.5, "y": 39.5, "rx": 5.8, "ry": 5},
            "hindPaw": {"x": 27.5, "y": 44.4, "rx": 3.2, "ry": 1.3},
            "legs": [{"hx": 36, "hy": 42.4, "fx": 44, "fy": 43.6, "far": True, "front": True, "k": 0.25, "w": 2.6},
                     {"hx": 38, "hy": 43, "fx": 46.5, "fy": 44.2, "far": False, "front": True, "k": 0.25, "w": 2.8}],
            "tail": {"bx": 19, "by": 41, "cx": 7, "cy": 44, "tx": 4 + w * 0.3, "ty": 39 + w * 0.5, "s": 0.9},
            "head": dict(_face(o), x=42, y=30)}


def sleep(o):
    t = o.get("t", 0)
    br = math.sin(t * 1.5)
    w = math.sin(t * o.get("wagSpeed", 5)) * o["wag"] if o.get("wag") else 0
    return {"body": {"x": 31, "y": 39, "rx": 12.5, "ry": 6.4 + br * 0.35}, "thigh": {"x": 24, "y": 38.5, "rx": 6, "ry": 5},
            "legs": [], "tail": {"bx": 20, "by": 41, "cx": 22, "cy": 49, "tx": 44 + w * 0.5, "ty": 42.5 + w * 0.3, "front": True, "s": 0.95},
            "head": dict(_face(o, eyes="closed", earFlat=0.55, tilt=0.32), x=40, y=35)}


def bow(o):
    w = _wag(o, 2.5, 7)
    return {"body": {"x": 29.5, "y": 35, "rx": 11, "ry": 5.4, "rot": 0.3}, "neck": {"x": 39, "y": 38.5, "rx": 4.4, "ry": 4.2},
            "chest": {"x": 40.5, "y": 41, "rx": 2.4, "ry": 2.4}, "thigh": {"x": 21.5, "y": 31, "rx": 5, "ry": 5},
            "legs": [{"hx": 36, "hy": 41, "fx": 44, "fy": FOOT, "far": True, "front": True, "k": 0.3, "paw": True},
                     {"hx": 38, "hy": 41.5, "fx": 46.5, "fy": FOOT, "far": False, "front": True, "k": 0.3, "paw": True},
                     {"hx": 19, "hy": 34, "kx": 17.5, "ky": 39.5, "fx": 18.5, "fy": FOOT, "far": True, "front": False, "paw": True},
                     {"hx": 22, "hy": 34, "kx": 20.5, "ky": 39.5, "fx": 21.5, "fy": FOOT, "far": False, "front": False, "paw": True}],
            "tail": {"bx": 19, "by": 28, "cx": 16, "cy": 18, "tx": 9 + w * 0.4, "ty": 14 + w * 0.3},
            "head": dict(_face(o, tilt=-0.1), x=46, y=34)}


def jump(o):
    w = math.sin(o.get("t", 0) * 10) * 0.6
    r = stand(dict(o, stride=0))
    r["legs"] = [{"hx": 35.5, "hy": 34, "fx": 42, "fy": 38.5, "far": True, "front": True, "paw": True, "k": 0.45},
                 {"hx": 20, "hy": 34, "fx": 12.5, "fy": 39, "far": True, "front": False, "k": 0.4},
                 {"hx": 38.5, "hy": 34, "fx": 45.5, "fy": 37.5, "far": False, "front": True, "paw": True, "k": 0.45},
                 {"hx": 23.5, "hy": 34.5, "fx": 15.5, "fy": 40, "far": False, "front": False, "k": 0.4}]
    r["tail"] = {"bx": 19.5, "by": 29.5, "cx": 10, "cy": 29, "tx": 3, "ty": 27 + w}
    r.update(rot=o.get("angle", 0), px=32, py=32, air=True)
    return r


def held(o):
    t = o.get("t", 0)
    s = math.sin(t * 5) * 1.2 * o.get("swing", 1)
    return {"head": dict(_face(o, eyes="wide", earFlat=0.25), x=33, y=15.5), "neck": {"x": 32, "y": 21.5, "rx": 4, "ry": 4},
            "body": {"x": 32, "y": 28, "rx": 6, "ry": 8.5}, "belly": {"x": 33.5, "y": 29.5, "rx": 3.4, "ry": 6},
            "thigh": {"x": 33.5, "y": 34, "rx": 4, "ry": 4.6},
            "legs": [{"hx": 30.5, "hy": 25, "fx": 30 + s * 0.5, "fy": 35, "far": True, "front": True, "k": 0.5},
                     {"hx": 30, "hy": 33, "fx": 29.5 + s * 0.6, "fy": 42, "far": True, "front": False, "k": 0.5},
                     {"hx": 34.5, "hy": 25, "fx": 35.5 + s * 0.5, "fy": 35.5, "far": False, "front": True, "k": 0.5},
                     {"hx": 34, "hy": 34, "fx": 35 + s * 0.6, "fy": 42.5, "far": False, "front": False, "k": 0.5}],
            "tail": {"bx": 31, "by": 35, "cx": 27 + s, "cy": 40, "tx": 30 + s * 2, "ty": 44, "s": 0.85}, "air": True}


def fox_pose(anim, o, since=0.0):
    """What the fox's body is doing for one of the shell's animations. `since` is how long
    it has been doing it, for the ones that unfold (a yawn, a stretch)."""
    t = o.get("t", 0)
    if anim == "walk":
        fast = o.get("speed", 0) > 200
        return stand(dict(o, stride=3.4 if fast else 2.2, mouth="open" if fast else None))
    if anim in ("sit", "tilt"):
        tilt = -0.32 * min(1, since * 5) if anim == "tilt" else 0
        return sit(dict(o, tilt=tilt, earL=-0.25 if anim == "tilt" else o.get("earL", 0)))
    if anim == "sit_happy":
        return sit(dict(o, eyes="happy", blush=True, wag=2.2, wagSpeed=9))
    if anim == "sleep":
        return sleep(o)
    if anim == "loaf":
        return loaf(dict(o, eyes="half"))
    if anim == "happy":
        return stand(dict(o, eyes="happy", blush=True, wag=3, wagSpeed=14, mouth="open", dy=-abs(math.sin(t * 9)) * 1.6))
    if anim == "held":
        return held(dict(o, swing=1.5 + min(2, o.get("swing", 0))))
    if anim == "jump":
        return jump(dict(o, angle=max(-0.35, min(0.35, o.get("vy", 0) / 1500)), eyes="happy", blush=True))
    if anim == "crouch":
        return stand(dict(o, lower=3.5, stalk=True, eyes="wide", rump=math.sin(t * 19) * 0.8, wag=0.6, wagSpeed=19))
    if anim == "sniff":
        return stand(dict(o, headDown=True, headBob=round(math.sin(t * 14) * 0.6)))
    if anim == "eat":
        return stand(dict(o, headDown=True, mouth="chew", eyes="happy" if since > 0.4 else None))
    if anim == "stretch":
        return bow(dict(o, eyes="closed" if since < 1.5 else None, wag=1.5, wagSpeed=3))
    if anim == "yawn":
        wide = 0.25 < since < 1.5
        return sit(dict(o, eyes="closed", mouth="yawn" if wide else None, tilt=-0.25 if wide else 0, earFlat=0.3))
    if anim == "sweep":     # brushing the dust off a window with its tail: head down, tail going hard, side to side
        return stand(dict(o, headDown=True, eyes="half", wag=4.2, wagSpeed=15, dx=round(math.sin(t * 3) * 1.2)))
    if anim == "shake":
        return stand(dict(o, dx=round(math.sin(t * 45)), eyes="closed", earFlat=0.35, wag=3, wagSpeed=30))
    if anim == "alert":
        return stand(dict(o, eyes="wide", wag=2, wagSpeed=10))
    if anim in ("point", "drag", "scold"):
        return stand(dict(o, eyes="wide", wag=1.6, wagSpeed=6))
    if anim == "think":     # concentrating: sat very still, eyes narrowed on the screen, ears pricked, head
        #                    a little on one side, and only the tip of its tail going, slowly
        lean = -0.14 + math.sin(t * 0.7) * 0.05
        return sit(dict(o, eyes="half" if math.sin(t * 0.5) < 0.85 else "open", tilt=lean, earL=0.2, earR=0.2,
                        look=(1, 0.4), wag=0.35, wagSpeed=1.1))
    if anim == "ponder":    # turning over what you wrote: sat back, eyes up and away, head tipped, ears
        #                     soft, the tail barely going; now and then its eyes come back to the page
        back = math.sin(t * 0.35) > 0.8
        return sit(dict(o, eyes="half" if not back else "open", look=(1, 0.5) if back else (-0.6, -1),
                        tilt=-0.2 + math.sin(t * 0.4) * 0.04, earL=0.05, earR=-0.1, wag=0.25, wagSpeed=0.8))
    if anim == "deep":      # working straight into your files and pages: sat bolt still in its goggles, ears up,
        #                     the tail flicking quick and small, the way a cat's does when it concentrates
        return sit(dict(o, goggles=True, tilt=-0.06, earL=0.28, earR=0.28, wag=0.5, wagSpeed=6.5))
    if anim == "pilot":     # dropped in: sitting very still, eyes on its work, ears forward
        return sit(dict(o, headset=True, eyes="half" if math.sin(t * 0.9) > 0.92 else "open", wag=0.5, wagSpeed=2.2))
    # What it does as a page comes in (chard/eyes.py): it takes the page in, then shows what it made of it.
    if anim == "read":      # taking a page in: sat up, ears forward, eyes running along the lines and back
        line = (t * 2.2) % 1
        return sit(dict(o, eyes="wide", earL=0.3, earR=0.3, look=(1 if line < 0.8 else -1, 0 if line < 0.4 else 1),
                        tilt=-0.1 + (0.05 if line < 0.8 else -0.04), mouth="chew" if since < 0.9 else None,
                        wag=0.3, wagSpeed=2))
    if anim == "perk":      # one of the things it knows they love: up on its haunches, ears high, tail going
        return sit(dict(o, eyes="wide", earL=0.38, earR=0.38, blush=True, wag=2.6, wagSpeed=12,
                        dx=0, tilt=-0.06 * math.sin(t * 6)))
    if anim == "away":      # something private: it turns its face away and shuts its eyes, ears down
        return sit(dict(o, eyes="closed", earFlat=0.4, tilt=0.22, wag=0.2, wagSpeed=1))
    if anim == "solemn":    # grim news: still, ears flat, eyes lowered, no wag
        return sit(dict(o, eyes="half", earFlat=0.45, tilt=0.14, look=(0, 1), wag=0))
    if anim == "wary":      # a quarrel on the page: up on its feet, ears back, eyes narrowed
        return stand(dict(o, eyes="half", earFlat=0.35, wag=0.2, wagSpeed=3))
    if anim == "sideeye":   # a pastime while there is work to do: sat, one long sideways look at it
        return sit(dict(o, eyes="half", look=(1, 0), tilt=0.12, earL=-0.15, earR=0.1, wag=0.15, wagSpeed=1))
    if anim == "puzzled":   # the page is broken: head right over on one side, ears askew
        return sit(dict(o, eyes="wide", tilt=-0.34 * min(1, since * 5), earL=-0.3, earR=0.25, wag=0.3, wagSpeed=2))
    return stand(o)


# ------------------------------------------------------------------ the owl

OWL_EYES = {
    # the white of the eye is a disc; these are the dark parts laid on it
    "open": ["EEE", "EwE", "EEE"],
    "wide": ["EEEE", "EwEE", "EEEE", "EEEE"],
    "half": ["...", "EEE", "EEE"],
    "closed": ["...", "...", "EEE"],
    "happy": [".E.", "E.E", "..."],
}


def draw_owl(p, o, anim="idle", since=0.0):
    """The Owl: a round body that is mostly head, two great eyes, small wings and feet."""
    t = o.get("t", 0)
    p.col[:] = 0
    p.grp[:] = 0
    p.m, p.sc, p.stack, p.z = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0], 1.0, [], 1
    air = anim in ("jump", "held", "fly")
    p.clip = p.h - 1 if air else 45
    breath = math.sin(t * 2.0) * 0.35
    asleep = anim == "sleep"
    walking = anim == "walk"
    ph = o.get("phase", 0)
    hop = -abs(math.sin(ph)) * 1.3 if walking else 0
    sway = math.sin(ph) * 0.07 if walking else 0
    squat = 2.2 if asleep else (1.0 if anim == "sit" else 0)
    bounce = -abs(math.sin(t * 9)) * 2.0 if anim == "happy" else 0
    lift = -3 if air else 0
    eyes = o.get("eyes") or {"sleep": "closed", "happy": "happy", "held": "wide", "jump": "wide", "scold": "half",
                             "yawn": "closed", "pilot": "open"}.get(anim, "open")
    if o.get("blink") and eyes in ("open", "wide", "half"):
        eyes = "closed"
    tilt = o.get("tilt", 0) + (-0.26 * min(1, since * 5) if anim == "tilt" else 0) + (0.18 if asleep else 0)
    flap = {"happy": math.sin(t * 16) * 0.9 + 0.9, "jump": math.sin(t * 22) * 1.0 + 1.0, "fly": math.sin(t * 22) * 1.0 + 1.0,
            "held": math.sin(t * 12) * 0.5 + 0.7, "scold": 0.9 + math.sin(t * 10) * 0.35}.get(anim, 0)
    point = anim in ("point", "drag")
    p.save()
    p.translate(32, FOOT + hop + bounce + lift)
    p.rotate(sway)
    # feet: two little orange forks
    p.z = 1
    if not asleep:
        step = math.sin(ph) * 1.6 if walking else 0
        for side, far in ((-1, True), (1, False)):
            fx = side * 4.2 + (step * side)
            fy = -0.4 - (max(0, math.sin(ph) * side) * 1.6 if walking else 0) + (2.5 if air else 0)
            p.line(fx - 1.6, fy, fx + 2.2, fy, 1.5, C["EAR"])
            p.line(fx + 0.2, fy - 1.4, fx + 0.2, fy, 1.4, C["EAR"])
    # the far wing, the body, the near wing
    by = -12.5 + squat
    p.z = 2
    p.save()
    p.translate(9.2, by - 3)
    p.rotate(-0.25 - flap * 0.9 - (1.25 if point else 0))
    p.ellipse(1.5, 4.8, 3.3, 6.8 + (1.5 if point else 0), C["DK2"])
    p.restore()
    p.z = 3
    p.ellipse(0, by, 11.6, 12.4 + breath - squat * 0.5, C["OR"])
    p.ellipse(1.2, by + 4.4, 7.6, 7.6 + breath * 0.6 - squat * 0.4, C["CR"])           # the pale front
    for fx, fy in ((-1.8, 3.0), (3.0, 3.2), (0.6, 6.0), (-3.4, 6.6), (4.8, 6.6)):
        p.put(math.floor(p.tf(fx, by + fy)[0]), math.floor(p.tf(fx, by + fy)[1]), C["CR2"])
        p.put(math.floor(p.tf(fx, by + fy)[0]) + 1, math.floor(p.tf(fx, by + fy)[1]) + 1, C["CR2"])
        p.put(math.floor(p.tf(fx, by + fy)[0]) - 1, math.floor(p.tf(fx, by + fy)[1]) + 1, C["CR2"])
    p.z = 4
    p.save()
    p.translate(-9.6, by - 3)
    p.rotate(0.22 + flap * 0.9)
    p.ellipse(-1.2, 5.2, 3.6, 7.2, C["DK"])
    p.restore()
    # the head: part of the same round shape, turned a little on its own
    p.z = 5
    p.save()
    p.translate(0.6, by - 7.2 + (1.2 if asleep else 0))
    p.rotate(tilt)
    look = o.get("look", (0, 0))
    tw_l, tw_r = o.get("earL", 0), o.get("earR", 0)
    p.tri(-10.2, -3.2, -5.2, -7.4, -10.6 + tw_l * 3, -11.6, C["OR"])     # ear tufts
    p.tri(10.6, -3.2, 5.6, -7.4, 11.4 + tw_r * 3, -11.6, C["OR2"])
    p.ellipse(0, 0, 11.2, 8.6, C["OR"])
    p.ellipse(-4.4, 0.6, 5.4, 5.6, C["CR"])                               # the two discs of the face
    p.ellipse(5.2, 0.6, 5.2, 5.6, C["CR"])
    if eyes in ("open", "wide", "half"):
        r = 3.9 if eyes == "wide" else 3.5
        p.circle(-4.2, 0.4, r, C["WH"])
        p.circle(5.0, 0.4, r, C["WH"])
    rows = OWL_EYES[eyes]
    lx, ly = (look[0], look[1]) if eyes in ("open", "wide", "half") else (0, 0)
    p.block(-5.6 + lx, -1.0 + ly, rows)
    p.block(3.6 + lx, -1.0 + ly, rows)
    if o.get("blush") or anim == "happy":
        p.block(-8.4, 3.4, ["BB"])
        p.block(8.0, 3.4, ["BB"])
    if anim == "yawn" and 0.25 < since < 1.5:
        p.ellipse(0.6, 4.6, 1.8, 2.2, C["MO"])
    else:
        p.tri(-0.9, 2.2, 2.1, 2.2, 0.6, 5.4, C["EAR"])                    # beak
    # round spectacles: it reads a great deal
    if o.get("glasses") and eyes != "happy":
        for cx in (-4.2, 5.0):
            for i in range(14):
                a = 2 * math.pi * i / 14
                x, y = p.tf(cx + math.cos(a) * 4.6, 0.4 + math.sin(a) * 4.6)
                p.put(math.floor(x), math.floor(y), C["SET"])
        x, y = p.tf(0.4, -0.6)
        p.put(math.floor(x), math.floor(y), C["SET"])
    if o.get("headset"):
        p.z = 6
        for i in range(11):
            a = math.pi * (1.0 + i / 10)
            p.circle(math.cos(a) * 11.4, 1.0 + math.sin(a) * 9.6, 0.9, C["SET"])
        p.ellipse(-11.2, 1.6, 2.0, 3.0, C["SET"])
    p.restore()
    p.restore()
    p.finish(soft=(0, 0))


# ------------------------------------------------------------------ frames

_PIX = {}
_CACHE = {}
STILL = {"sleep": 8, "sit": 14, "idle": 16}   # pictures a second for the calm ones; the rest move faster


def rate(anim: str) -> int:
    """How many different pictures a second this animation is worth."""
    return STILL.get(anim, 24)


def frame(creature: str, anim: str, t: float, since: float = 0.0, **o) -> "Frame":
    """The picture of `creature` doing `anim` at time `t` (seconds, running on for ever)."""
    step = rate(anim)
    t = round(t * step) / step
    key = (creature, anim, t, round(since * 12) if since < 3 else 36,
           tuple(sorted((k, round(v, 2) if isinstance(v, float) else v) for k, v in o.items())))
    got = _CACHE.get(key)
    if got is not None:
        return got
    pix = _PIX.get(creature)
    if pix is None:
        pix = _PIX[creature] = Pix()
    o = dict(o, t=t)
    if creature == "owl":
        draw_owl(pix, o, anim, since)
    else:
        draw_fox(pix, fox_pose(anim, o, since))
    made = Frame(pix, PALETTES.get(creature, PALETTES["fox"]))
    if len(_CACHE) > 400:
        _CACHE.clear()
    _CACHE[key] = made
    return made


class Liveliness:
    """The small things a creature does by itself whatever else it is doing: it blinks, an
    ear twitches, its eyes follow something. One of these per character."""

    def __init__(self, rng=None):
        import random
        self.rng = rng or random.Random()
        self.blink_at, self.blink_for = self.rng.uniform(1, 4), 0.0
        self.ear_at, self.ear_until, self.ear_side = self.rng.uniform(3, 9), 0.0, 0
        self.look = (0, 0)
        self.flicks = []   # [(from, until, side)]: an ear turned toward something it heard

    def prick(self, t: float, side: int, twice=False):
        """An ear flicks toward something that just happened (side 1: the ear on the side it faces,
        0: the one behind), before any thought: the body heard it. `twice`: a second flick after
        it, for something new."""
        self.flicks = [f for f in self.flicks if f[1] > t] + [(t, t + 0.32, side)]
        if twice:
            self.flicks.append((t + 0.5, t + 0.78, side))
        self.ear_at = max(self.ear_at, t + 2.5)   # (no idle twitch on top of it)

    def options(self, t: float, toward=None) -> dict:
        """`toward`: (dx, dy) from its head to what it is watching, in the way it faces
        (dx > 0 is ahead of it), or None."""
        if t >= self.blink_at:
            self.blink_for = t + (0.13 if self.rng.random() > 0.2 else 0.34)
            self.blink_at = t + self.rng.uniform(2.2, 6.5)
        if t >= self.ear_at:
            self.ear_until, self.ear_side = t + 0.16, self.rng.randrange(2)
            self.ear_at = t + self.rng.uniform(3, 11)
        if toward is not None:
            dx, dy = toward
            self.look = (1 if dx > 60 else -1 if dx < -60 else 0, -1 if dy < -90 else 1 if dy > 60 else 0)
        else:
            self.look = (0, 0)
        tw = t < self.ear_until
        flick = next((side for start, until, side in self.flicks if start <= t < until), None)
        if flick is not None:
            tw, self.ear_side = True, flick
        return {"blink": t < self.blink_for, "look": self.look,
                "earL": -0.4 if tw and self.ear_side == 0 else 0, "earR": 0.4 if tw and self.ear_side == 1 else 0}


if __name__ == "__main__":   # a sheet of every pose, for looking at:  python3 -m shell.liveart sheet.png
    import sys
    import time
    from PIL import Image
    names = ["idle", "walk", "sit", "tilt", "sit_happy", "sleep", "happy", "held", "jump", "crouch", "sniff", "eat", "stretch",
             "yawn", "pilot", "point", "scold", "read", "perk", "away", "solemn", "wary", "sideeye", "puzzled", "think", "ponder", "sweep", "loaf"]
    scale = 4
    sheet = Image.new("RGBA", (len(names) * W * scale, 2 * H * scale), (120, 150, 220, 255))
    began = time.perf_counter()
    for row, creature in enumerate(("fox", "owl")):
        for n, name in enumerate(names):
            f = frame(creature, name, 0.6 + n * 0.37, since=0.8, phase=1.0 + n)
            im = Image.frombuffer("RGBA", (f.w, f.h), bytes(f.data), "raw", "BGRA", 0, 1).resize((W * scale, H * scale), Image.NEAREST)
            sheet.alpha_composite(im, (n * W * scale, row * H * scale))
    print(f"{(time.perf_counter() - began) / (2 * len(names)) * 1000:.1f} ms a frame")
    sheet.save(sys.argv[1] if len(sys.argv) > 1 else "liveart.png")
