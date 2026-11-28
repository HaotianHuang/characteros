#!/usr/bin/env python3
"""The character's body: a transparent, click-through overlay above every window.

Listens on $XDG_RUNTIME_DIR/characteros-stage.sock for one JSON command per line
(walk_to, jump_to, place, say, anim, body, ping) and replies when it is done.
"""
from ctypes import CDLL

CDLL("libgtk4-layer-shell.so.0")  # must load before libwayland-client

import json
import math
import os
import random
import socketserver
import subprocess
import sys
import threading
import time

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gio, GLib, Gtk, Gtk4LayerShell as LayerShell, Pango, PangoCairo  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from body import GROUND, Body  # noqa: E402
import liveart  # noqa: E402
from cast import GOAL, NOTE, PANEL_H, PANEL_W, Cast  # noqa: E402
from voice import Speaker  # noqa: E402
from together import wobble  # noqa: E402
import meteor  # noqa: E402
import dream  # noqa: E402
import hearth as fireside  # noqa: E402  (the fire burning down, and tended)

SPEAKER = None  # set once the shell is up; None in anything that only draws

FRAME_MS = 16
FLAG_FOR = 1.5   # seconds its name shows on its caret's flag when it comes to a line
CHOICE_COLOURS = [(0.95, 0.65, 0.35), (0.56, 0.81, 0.42), (0.44, 0.66, 0.86), (0.70, 0.55, 0.86), (0.96, 0.82, 0.30)]
# The look of everything that is not a character: white surfaces, one ink, round ends.
FONT = "Inter, DejaVu Sans"
INK = (0.07, 0.08, 0.10)
MUTED = (0.42, 0.45, 0.50)
SURFACE = (1.0, 1.0, 1.0)
DIM = (0.93, 0.94, 0.96)        # a button at rest
ACCENT = (0.25, 0.43, 0.85)     # the sky's own blue, for what is switched on
PANE = (0.055, 0.063, 0.086)    # the dock: one small dark panel
HIDE_DEPTH = 0.62  # how much of a hiding character is down behind the dock
IDLE_EVERY = 6  # when nothing is moving, draw one frame in six: about ten a second
CLICK_SLOP = 6        # px the pointer may move and still count as a click, not a grab
DOUBLE_CLICK = 0.4    # seconds
FRAME_RATES = {"walk": 8, "idle": 1.6, "sleep": 0.7, "happy": 6, "crouch": 7, "held": 4, "sit": 1.2,
               "scold": 5, "point": 2, "jump": 7, "sniff": 4, "eat": 6}
# Little signs above a character's head: (pixel rows, colour, seconds on screen, how many).
EMOTES = {
    "heart": ([".h.h.", "hhhhh", "hhhhh", ".hhh.", "..h.."], (232, 72, 96), 1.3, 3),
    "!": (["hh", "hh", "hh", "hh", "..", "hh"], (250, 204, 60), 1.1, 1),         # it noticed something
    "?": ([".hhh.", "h...h", "...h.", "..h..", ".....", "..h.."], (150, 200, 250), 1.4, 1),  # curious
    "dots": (["h.h.h"], (240, 240, 240), 3.0, 1),                               # thinking
    "huff": (["hh.hh", "h...h", ".....", "h...h", "hh.hh"], (226, 78, 62), 1.6, 1),   # cross (a window pulled from under it)
}
STRAWBERRY = ["..gg..", ".gggg.", "rrrrrr", "rwrrwr", "rrrrrr", ".rwrr.", "..rr.."]
BALL = ["..rrr..", ".rrwwb.", "rrwwbbb", "rwwbbbb", "wwbbbyy", ".bbbyy.", "..byy.."]
BALL_COLOURS = {"r": (0.90, 0.26, 0.28), "w": (0.98, 0.98, 0.98), "b": (0.30, 0.56, 0.90), "y": (0.98, 0.80, 0.30)}
STRAWBERRY_COLOURS = {"g": (0.36, 0.66, 0.30), "r": (0.90, 0.22, 0.26), "w": (1.0, 0.92, 0.80)}


def rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def load_sprites(folder):
    """animation name -> list of frames, from a pack's sprites folder. `walk_0.png`,
    `walk_1.png` are frames of "walk"; `sit.png` is a one-frame "sit". Needs an idle."""
    sprites = {}
    if folder and os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".png"):
                continue
            stem, _, number = name[:-4].rpartition("_")
            anim = stem if stem and number.isdigit() else name[:-4]
            try:
                sprites.setdefault(anim, []).append(
                    cairo.ImageSurface.create_from_png(os.path.join(folder, name)))
            except (cairo.Error, OSError) as e:
                print(f"skipping sprite {name}: {e}", file=sys.stderr)
    return sprites if "idle" in sprites else {}


class Puppet(Body):
    def __init__(self):
        super().__init__()
        self.anim = "idle"
        self.body = {"fill": "#f2c14e", "outline": "#3b2f2f", "accent": "#e4572e", "hat": "none"}
        self.bubble = None  # (text, hide_at)
        self.sprites = {}   # animation name -> frames, when the pack brings drawn art
        self.live = None    # "fox", "owl": drawn afresh for every frame instead (shell/liveart.py)
        self.alive = liveart.Liveliness()   # its blinks, its ears, where it is looking
        self.phase = 0.0    # how far through a stride its legs are
        self.headset = 0.0  # it has dropped in to work: wearing its headset until this time
        self._doing = ("idle", 0.0, 0.0)   # what it is drawn doing, since when, and where it was last drawn
        self.emotes = []    # (kind, started_at, x offset): little hearts and the like

    def command(self, cmd, done, result) -> bool:
        kind = cmd.get("cmd")
        if kind == "say":
            self.bubble = (str(cmd["text"]), self.t + float(cmd.get("seconds", 2)))
            if SPEAKER:
                SPEAKER.say(self.bubble[0], self.body.get("voice"))
        elif kind == "anim":
            self.anim = str(cmd["name"])  # a pack without that drawing shows its idle one
            if self.motions and self.motions[0].get("aside") and self.anim not in ("idle", "sit", "stand", "walk"):
                self.motions.pop(0)   # (stepping out of their way, it stops to show what it made of something)
        elif kind == "emote":
            name = str(cmd["name"])
            if name not in EMOTES:
                raise ValueError(f"unknown emote {name!r}")
            self.emotes += [(name, self.t + i * 0.22, dx) for i, dx in enumerate((-10, 12, 0)[:EMOTES[name][3]])]
            if SPEAKER and name in ("heart", "!"):
                SPEAKER.sound("pet" if name == "heart" else "notice", self.body.get("voice"))
        elif kind == "sound":
            if SPEAKER:
                SPEAKER.sound(str(cmd["name"]), self.body.get("voice"))
        elif kind == "body":
            self.body.update(cmd["body"])
            self.sprites = load_sprites(self.body.get("sprites"))
            self.live = self.body.get("live") if liveart.available() and self.body.get("live") in liveart.PALETTES else None
            self.headroom = self.height + 6
        else:
            pending = super().command(cmd, done, result)
            if kind == "state":
                result.update(saying=self.bubble[0] if self.bubble else None, anim=self.anim,
                              emotes=sorted({e[0] for e in self.emotes}))
            return pending
        return False

    def step(self, dt):
        super().step(dt)
        if self.bubble and self.t >= self.bubble[1]:
            self.bubble = None

    def throw(self, vx, vy):
        super().throw(vx, vy)
        if SPEAKER and math.hypot(vx, vy) > 500:
            SPEAKER.sound("thrown", self.body.get("voice"))

    def hop(self):
        if SPEAKER and self.on is not None:
            SPEAKER.sound("hop", self.body.get("voice"))
        super().hop()

    # ---- drawing ---------------------------------------------------------

    @property
    def height(self):
        return self.body.get("height", 120) if self.sprites or self.live else 104

    @property
    def hiding(self):
        """Ducked down behind the dock with only its ears showing (a game of hide and seek)."""
        return self.anim == "hide" and self.on == GROUND and not (self.walking or self.held) \
            and bool(self.sprites or self.live)

    def grab_box(self):
        if self.live:
            return self.height * 0.46, self.height * (1 - HIDE_DEPTH) if self.hiding else self.height
        if not self.sprites:
            return super().grab_box()
        frame = self.sprites["idle"][0]
        tall = self.height * (1 - HIDE_DEPTH) if self.hiding else self.height  # only the part that shows
        return self.height * frame.get_width() / frame.get_height() * 0.42, tall

    def pose(self):
        """Which drawing to show right now, falling back for animations the pack lacks."""
        if self.held:
            name = "held"
        elif self.airborne:
            name = "jump" if "jump" in self.sprites else "held"
        elif self.walking:
            name = "walk"
        else:
            name = {"point": "point", "drag": "point"}.get(self.anim, self.anim)
        if name not in self.sprites:
            name = "idle"
        if name == "idle" and "blink" in self.sprites and (self.t * 0.27 + self.x * 0.01) % 1 < 0.04:
            name = "blink"
        frames = self.sprites[name]
        if name == "walk" and len(frames) == 1:  # a single walking pose: alternate with standing
            frames = frames + self.sprites["idle"][:1]
        return frames[int(self.t * FRAME_RATES.get(name, 3)) % len(frames)]

    def draw(self, cr):
        if self.on is not None and not self.held and not self.hiding:
            # A soft shadow under its feet sits it on the dock or the window, not in front of it.
            width = self.grab_box()[0] * 1.5
            cr.save()
            cr.translate(round(self.x), round(self.y) + 1)
            cr.scale(width / 2, 5)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
            cr.set_source_rgba(0, 0, 0, 0.22)
            cr.fill()
        elif (self.held or self.on is None) and self.platforms:
            self._draw_cast_shadow(cr)
        if self.live:
            self._draw_live(cr)
        elif self.sprites:
            self._draw_sprite(cr)
        else:
            self._draw_body(cr)

    def _draw_cast_shadow(self, cr):
        """Off its feet over the windows (carried, or in the air), it casts a soft shadow down and
        to the right onto them, as if the light came from the top left of the screen: it is above
        them, in the room, not painted on the glass."""
        half, tall = self.grab_box()
        lift = 30 if self.held else 18
        cx, cy = self.x + lift * 0.6, self.y - tall * 0.42 + lift
        cr.save()
        for x, y, w, h in self.platforms.values():
            cr.rectangle(x, y, w, h)
        cr.clip()   # (only where there is a window for it to fall on)
        cr.translate(cx, cy)
        cr.scale(half * 1.15, tall * 0.5)
        shade = cairo.RadialGradient(0, 0, 0.2, 0, 0, 1)
        shade.add_color_stop_rgba(0, 0, 0, 0, 0.26)
        shade.add_color_stop_rgba(1, 0, 0, 0, 0)
        cr.arc(0, 0, 1, 0, 2 * math.pi)
        cr.set_source(shade)
        cr.fill()
        cr.restore()

    def doing(self):
        """What a live-drawn character is doing right now, in liveart's words."""
        if self.held:
            return "held"
        if self.airborne:
            return "jump"
        if self.walking:
            return "walk"
        if self.t < self.headset:
            return "pilot"
        return {"hide": "idle", "blink": "idle"}.get(self.anim, self.anim)

    def _draw_live(self, cr):
        """Drawn from numbers, this very frame: it breathes, its tail sways, its legs keep step
        with the ground it covers."""
        name = self.doing()
        was, since, last_x = self._doing
        if name != was:
            since = self.t
        px = self.height / 36                      # one dot of the creature, in screen pixels
        if name == "walk":                         # a stride for every few dots of ground
            self.phase += abs(self.x - last_x) / px * (2 * math.pi) / (4 * 2.2)
        self._doing = (name, since, self.x)
        asleep = name == "sleep"
        options = self.alive.options(self.t, getattr(self, "watching", None))
        if asleep:
            options.update(blink=False, look=(0, 0))
        picture = liveart.frame(self.live, name, self.t, since=self.t - since, phase=round(self.phase, 1) if name == "walk" else 0.0,
                                speed=abs(self.vx) if name == "walk" else 0, vy=round(self.vy, -2) if name == "jump" else 0,
                                headset=self.t < self.headset, **options)
        facing = 1 if asleep else self.facing
        cr.save()
        cr.translate(round(self.x), round(self.y + (self.height * HIDE_DEPTH if self.hiding else 0)))
        cr.scale(px * facing * (1 + self.squash * 0.12), px * (1 - self.squash * 0.18))
        cr.set_source_surface(picture.surface(cairo), -picture.centre, -picture.ground)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint()
        cr.restore()
        if asleep:   # z's drifting up from it
            for i in range(2):
                age = (self.t * 0.5 + i * 0.5) % 1
                size = 10 + i * 3
                draw_text(cr, "z", self.x + 26 + age * 14 + i * 8, self.y - self.height * 0.55 - age * 26 - i * 10, size,
                          (0.80, 0.86, 1.0), bold=True)

    def _draw_sprite(self, cr):
        image = self.pose()
        scale = self.height / image.get_height()
        pixel = bool(self.body.get("pixel"))  # pixel art: whole pixels, no smoothing, no wobble
        flying = self.held or self.airborne
        bob = 0 if flying or pixel else (-abs(math.sin(self.t * 12)) * 4 if self.walking else math.sin(self.t * 3) * 2)
        cr.save()
        cr.translate(round(self.x), round(self.y + bob + (self.height * HIDE_DEPTH if self.hiding else 0)))
        if flying and not pixel:
            cr.rotate(math.sin(self.t * 9) * 0.12)
        squash = 0 if pixel else self.squash
        # Sprites are drawn facing right, standing on the bottom edge of the image.
        # Asleep it always faces right, so the z's drawn into the frame read the right way round.
        facing = 1 if self.anim == "sleep" and not (flying or self.walking) else self.facing
        cr.scale(scale * facing * (1 + squash * 0.2), scale * (1 - squash * 0.25))
        cr.set_source_surface(image, -(image.get_width() // 2), -image.get_height())
        cr.get_source().set_filter(cairo.FILTER_NEAREST if pixel else cairo.FILTER_GOOD)
        cr.paint()
        cr.restore()

    def draw_emotes(self, cr):
        """Signs above its head: hearts drift up, the others sit there a moment."""
        self.emotes = [e for e in self.emotes if self.t - e[1] < EMOTES[e[0]][2]]
        for kind, started, dx in self.emotes:
            rows, colour, lasts, count = EMOTES[kind]
            age = self.t - started
            if age < 0:
                continue
            size = 3
            if count == 1:
                dx = 0
            rise = age * 34 if kind == "heart" else min(age * 60, 8)
            if kind == "huff":   # (by the side of its head, throbbing, as a cross face's vein does)
                size, dx, rise = 4 if int(age * 5) % 2 else 3, self.facing * 58, rise - 12
            left = round(self.x + dx - len(rows[0]) * size / 2)
            top = round(self.y - self.height - 8 - len(rows) * size - rise)
            cr.set_source_rgba(*(v / 255 for v in colour), min(1.0, (lasts - age) * 2.5))
            for row, line in enumerate(rows):
                for col, ch in enumerate(line):
                    # Thinking dots light up one after another.
                    if ch == "h" and (kind != "dots" or col // 2 <= int(age * 3) % 4):
                        cr.rectangle(left + col * size, top + row * size, size, size)
            cr.fill()

    def _draw_body(self, cr):
        fill, outline, accent = (rgb(self.body[k]) for k in ("fill", "outline", "accent"))
        x, y, f = self.x, self.y, self.facing
        bob = -abs(math.sin(self.t * 12)) * 4 if self.walking else math.sin(self.t * 3) * 2
        swing = math.sin(self.t * 14) * 9 if self.walking else 0
        flying = self.held or self.airborne
        if flying:
            bob, swing = 0, math.sin(self.t * 22) * 7
        squash = self.squash
        cy = y - 50 + bob + squash * 10
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        if flying:  # arms up
            cr.set_source_rgb(*outline)
            cr.set_line_width(4)
            for side in (-1, 1):
                cr.move_to(x + side * 24, cy - 4)
                cr.line_to(x + side * 40, cy - 34 + side * swing)
                cr.stroke()

        cr.set_source_rgb(*outline)
        cr.set_line_width(5)
        for side in (-1, 1):
            cr.move_to(x + side * 11, y - 22 + bob)
            cr.line_to(x + side * 11 + side * swing, y)
            cr.stroke()

        if self.anim in ("scold", "point", "drag"):
            wave = math.sin(self.t * 10) * 8 if self.anim == "scold" else 0
            cr.set_source_rgb(*accent)
            cr.set_line_width(4)
            cr.move_to(x + f * 24, cy + 6)
            cr.line_to(x + f * 60, cy - 26 + wave)
            cr.stroke()

        cr.save()
        cr.translate(x, cy)
        cr.scale(30 * (1 + squash * 0.25), 34 * (1 - squash * 0.3))
        cr.arc(0, 0, 1, 0, 2 * math.pi)
        cr.restore()
        cr.set_source_rgb(*fill)
        cr.fill_preserve()
        cr.set_source_rgb(*outline)
        cr.set_line_width(3)
        cr.stroke()

        for side in (-1, 1):
            ex = x + f * 6 + side * 10
            cr.arc(ex, cy - 6, 3.5, 0, 2 * math.pi)
            cr.fill()
            if self.anim == "scold":
                cr.set_line_width(3)
                cr.move_to(ex - side * 7, cy - 17)
                cr.line_to(ex + side * 5, cy - 12)
                cr.stroke()
        cr.set_line_width(2.5)
        if flying:
            cr.arc(x + f * 6, cy + 9, 4, 0, 2 * math.pi)
        elif self.anim == "scold":
            cr.arc(x + f * 6, cy + 16, 7, math.pi * 1.15, math.pi * 1.85)
        else:
            cr.arc(x + f * 6, cy + 4, 8, math.pi * 0.2, math.pi * 0.8)
        cr.stroke()

        if self.body.get("hat") == "mortarboard":
            top = cy - 36
            cr.set_source_rgb(*accent)
            cr.move_to(x - 30, top)
            cr.line_to(x, top - 11)
            cr.line_to(x + 30, top)
            cr.line_to(x, top + 11)
            cr.close_path()
            cr.fill()
            cr.set_line_width(2)
            cr.move_to(x + 30, top)
            cr.line_to(x + 30, top + 16)
            cr.stroke()

    def bubble_box(self, cr):
        """Where this character's speech bubble wants to be: layout and rectangle."""
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription(f"{FONT} 12"))
        long = len(self.bubble[0]) > 110   # a considered reply gets room, and air between the lines
        layout.set_width((420 if long else 260) * Pango.SCALE)
        layout.set_spacing((4 if long else 2) * Pango.SCALE)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_text(self.bubble[0], -1)
        _, ext = layout.get_pixel_extents()
        bw, bh = ext.width + (36 if long else 28), ext.height + (30 if long else 20)
        head = self.height + 8
        above = self.y - head - bh >= 8
        left = False
        if above:
            bx = max(8, min(self.x - bw / 2, self.w - bw - 8))
            by = self.y - head - bh
        else:  # no room overhead: speak from whichever side has space
            left = self.x - 50 - bw >= 8
            bx = self.x - 50 - bw if left else self.x + 50
            by = max(8, self.y - 60 - bh / 2)
        return {"layout": layout, "ext": ext, "x": bx, "y": by, "w": bw, "h": bh,
                "above": above, "left": left}

    def draw_bubble(self, cr, box):
        bx, by, bw, bh, above, left = (box[k] for k in ("x", "y", "w", "h", "above", "left"))
        r = 16
        for dx, dy, alpha in ((0, 5, 0.05), (0, 3, 0.08), (0, 1, 0.12)):  # lifted off the page
            cr.save()
            cr.translate(dx, dy)
            cr.new_sub_path()
            cr.arc(bx + bw - r, by + r, r, -math.pi / 2, 0)
            if not above and left:
                cr.line_to(bx + bw, by + bh / 2 - 8)
                cr.line_to(bx + bw + 12, by + bh / 2)
                cr.line_to(bx + bw, by + bh / 2 + 8)
            cr.arc(bx + bw - r, by + bh - r, r, 0, math.pi / 2)
            if above:
                tail = max(bx + 18, min(self.x, bx + bw - 18))
                cr.line_to(tail + 9, by + bh)
                cr.line_to(tail, by + bh + 12)
                cr.line_to(tail - 9, by + bh)
            cr.arc(bx + r, by + bh - r, r, math.pi / 2, math.pi)
            if not above and not left:
                cr.line_to(bx, by + bh / 2 + 8)
                cr.line_to(bx - 12, by + bh / 2)
                cr.line_to(bx, by + bh / 2 - 8)
            cr.arc(bx + r, by + r, r, math.pi, math.pi * 1.5)
            cr.close_path()
            cr.set_source_rgba(0, 0, 0, alpha)
            cr.fill()
            cr.restore()
        cr.new_sub_path()
        cr.arc(bx + bw - r, by + r, r, -math.pi / 2, 0)
        if not above and left and not box.get("tailless"):
            cr.line_to(bx + bw, by + bh / 2 - 8)
            cr.line_to(bx + bw + 12, by + bh / 2)
            cr.line_to(bx + bw, by + bh / 2 + 8)
        cr.arc(bx + bw - r, by + bh - r, r, 0, math.pi / 2)
        if above:
            tail = max(bx + 18, min(self.x, bx + bw - 18))
            cr.line_to(tail + 9, by + bh)
            cr.line_to(tail, by + bh + 12)
            cr.line_to(tail - 9, by + bh)
        cr.arc(bx + r, by + bh - r, r, math.pi / 2, math.pi)
        if not above and not left and not box.get("tailless"):
            cr.line_to(bx, by + bh / 2 + 8)
            cr.line_to(bx - 12, by + bh / 2)
            cr.line_to(bx, by + bh / 2 - 8)
        cr.arc(bx + r, by + r, r, math.pi, math.pi * 1.5)
        cr.close_path()
        cr.set_source_rgb(*SURFACE)
        cr.fill()
        cr.set_source_rgb(*INK)
        pad_x, pad_y = (bw - box["ext"].width) / 2, (bh - box["ext"].height) / 2
        cr.move_to(bx + pad_x - box["ext"].x, by + pad_y - box["ext"].y)
        PangoCairo.show_layout(cr, box["layout"])


ICONS = {
    "web": ["....bbbb....", "..bbwbbwbb..", ".bbwbbbbwbb.", ".bwwwwwwwwb.", "bbwbbbbbbwbb", "bwwwwwwwwwwb",
            "bwwwwwwwwwwb", "bbwbbbbbbwbb", ".bwwwwwwwwb.", ".bbwbbbbwbb.", "..bbwbbwbb..", "....bbbb...."],
    "draw": ["..........rr", ".........rrr", "........yyr.", ".......yyy..", "......yyy...", ".....yyy....",
             "....yyy.....", "...kyy......", "..kkk.......", ".kkk........", "kkk.........", "k..........."],
    "write": ["..wwwwwww...", "..wwwwwwww..", "..wkkkkwwww.", "..wwwwwwwww.", "..wkkkkkkww.", "..wwwwwwwww.",
              "..wkkkkkkww.", "..wwwwwwwww.", "..wkkkkwwww.", "..wwwwwwwww.", "..wwwwwwwww.", "............"],
    "files": ["............", ".yyyy.......", "yyyyyy......", "yoooooooooo.", "yoooooooooo.", "yoooooooooo.",
              "yoooooooooo.", "yoooooooooo.", "yoooooooooo.", "yoooooooooo.", ".ooooooooo..", "............"],
    "learn": ["............", ".....gg.....", "....gggg....", "...rrggrr...", "..rrrrrrrr..", ".rrrwrrrrrr.",
              ".rrwrrrrrrr.", ".rrrrrrrrrr.", ".rrrrrrrrrr.", "..rrrrrrrr..", "...rrrrrr...", "............"],
    "gear": ["....wwww....", ".ww.wwww.ww.", ".wwwwwwwwww.", "..www..www..", "wwww....wwww", "www......www",
             "www......www", "wwww....wwww", "..www..www..", ".wwwwwwwwww.", ".ww.wwww.ww.", "....wwww...."],
    "treat": ["....gggg....", "...gggggg...", "..rrrrrrrr..", ".rrwrrrrwrr.", ".rrrrrrrrrr.", ".rrrrwrrrrr.",
              ".rrrrrrrrrr.", "..rrwrrwrr..", "..rrrrrrrr..", "...rrrrrr...", "....rrrr....", ".....rr....."],
    "ball": ["....rrrr....", "..rrrrwwbb..", ".rrrrwwwbbb.", ".rrrwwwbbbb.", "rrrwwwbbbbbb", "rrwwwbbbbbbb",
             "rwwwbbbbbbyy", "wwwbbbbbbyyy", ".wbbbbbbyyy.", ".bbbbbbyyyy.", "..bbbbyyyy..", "....byyy...."],
    "power": [".....rr.....", ".....rr.....", "..rr.rr.rr..", ".rr..rr..rr.", "rr...rr...rr", "rr...rr...rr",
              "rr........rr", "rr........rr", ".rr......rr.", "..rrr..rrr..", "...rrrrrr...", "............"],
    "terminal": ["............", ".kkkkkkkkkk.", ".kkkkkkkkkk.", ".kgkkkkkkkk.", ".kkgkkkkkkk.", ".kkkgkkkkkk.",
                 ".kkgkkkkkkk.", ".kgkkgggkkk.", ".kkkkkkkkkk.", ".kkkkkkkkkk.", ".kkkkkkkkkk.", "............"],
    "app": ["............", ".bbbbbbbbbb.", ".bwwwwwwwwb.", ".bwwwwwwwwb.", ".bwwwwwwwwb.", ".bwwwwwwwwb.",
            ".bwwwwwwwwb.", ".bwwwwwwwwb.", ".bwwwwwwwwb.", ".bwwwwwwwwb.", ".bbbbbbbbbb.", "............"],
}
ICON_COLOURS = {"b": (0.30, 0.56, 0.90), "w": (0.98, 0.98, 0.98), "r": (0.90, 0.26, 0.28), "y": (0.98, 0.80, 0.30),
                "o": (0.94, 0.64, 0.24), "k": (0.22, 0.20, 0.24), "g": (0.36, 0.68, 0.32)}


def rounded(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    cr.close_path()


def pill(cr, x, y, w, h, colour, alpha=1.0, shadow=True):
    """A surface with round ends, lifted a little off what is behind it."""
    r = min(h / 2, 28)
    if shadow:
        for grow, a in ((6, 0.05), (3, 0.08), (1, 0.12)):
            rounded(cr, x - grow / 2, y + 2 - grow / 4, w + grow, h + grow / 2, r + grow / 2)
            cr.set_source_rgba(0, 0, 0, a)
            cr.fill()
    rounded(cr, x, y, w, h, r)
    cr.set_source_rgba(*colour, alpha)
    cr.fill()


def draw_icon(cr, name, cx, cy, alpha=1.0):
    """A dock picture: a few white lines, 24 across, centred on (cx, cy)."""
    cr.save()
    cr.translate(cx - 12, cy - 12)
    cr.set_source_rgba(1, 1, 1, alpha)
    cr.set_line_width(1.9)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    if name == "web":
        cr.arc(12, 12, 9, 0, 2 * math.pi)
        cr.stroke()
        cr.save()
        cr.translate(12, 12)
        cr.scale(0.45, 1)
        cr.arc(0, 0, 9, 0, 2 * math.pi)
        cr.restore()
        cr.stroke()
        cr.move_to(3, 12)
        cr.line_to(21, 12)
        cr.stroke()
    elif name == "draw":
        cr.move_to(4, 20)
        cr.line_to(5.5, 15)
        cr.line_to(16, 4.5)
        cr.line_to(19.5, 8)
        cr.line_to(9, 18.5)
        cr.close_path()
        cr.stroke()
        cr.move_to(14, 6.5)
        cr.line_to(17.5, 10)
        cr.stroke()
    elif name == "learn":
        cr.move_to(2.5, 9.5)
        cr.line_to(12, 5)
        cr.line_to(21.5, 9.5)
        cr.line_to(12, 14)
        cr.close_path()
        cr.stroke()
        cr.move_to(6.5, 12)
        cr.line_to(6.5, 16.5)
        cr.curve_to(9, 19.5, 15, 19.5, 17.5, 16.5)
        cr.line_to(17.5, 12)
        cr.stroke()
    elif name == "write":
        rounded(cr, 5, 3, 14, 18, 2.5)
        cr.stroke()
        for y in (8, 12, 16):
            cr.move_to(8.5, y)
            cr.line_to(15.5 if y < 16 else 12.5, y)
            cr.stroke()
    elif name == "files":
        cr.move_to(3, 7)
        cr.line_to(3, 18.5)
        cr.line_to(21, 18.5)
        cr.line_to(21, 8.5)
        cr.line_to(12, 8.5)
        cr.line_to(10, 5.5)
        cr.line_to(3, 5.5)
        cr.close_path()
        cr.stroke()
    elif name == "terminal":
        rounded(cr, 3, 4.5, 18, 15, 3)
        cr.stroke()
        cr.move_to(7, 9.5)
        cr.line_to(10, 12)
        cr.line_to(7, 14.5)
        cr.stroke()
        cr.move_to(12.5, 15)
        cr.line_to(16.5, 15)
        cr.stroke()
    elif name == "notebook":
        cr.move_to(12, 6.5)
        cr.curve_to(9, 4.5, 6, 4.5, 3.5, 5.5)
        cr.line_to(3.5, 18)
        cr.curve_to(6, 17, 9, 17, 12, 19)
        cr.curve_to(15, 17, 18, 17, 20.5, 18)
        cr.line_to(20.5, 5.5)
        cr.curve_to(18, 4.5, 15, 4.5, 12, 6.5)
        cr.line_to(12, 19)
        cr.stroke()
    elif name == "power":
        cr.arc(12, 13, 7.5, -math.pi / 2 + 0.7, -math.pi / 2 - 0.7 + 2 * math.pi)
        cr.stroke()
        cr.move_to(12, 3.5)
        cr.line_to(12, 11.5)
        cr.stroke()
    elif name == "drawer":   # a chest of drawers, the top one a little open
        rounded(cr, 4, 6, 16, 14, 2)
        cr.stroke()
        cr.move_to(4, 13)
        cr.line_to(20, 13)
        cr.stroke()
        cr.move_to(3, 6)
        cr.line_to(3, 4)
        cr.line_to(21, 4)
        cr.line_to(21, 6)
        cr.stroke()
        for y in (9.5, 16.5):
            cr.move_to(10, y)
            cr.line_to(14, y)
            cr.stroke()
    elif name == "gear":   # sliders: the settings
        for y, knob in ((7, 15), (12, 8), (17, 13)):
            cr.move_to(4, y)
            cr.line_to(20, y)
            cr.stroke()
            cr.set_source_rgba(*PANE, 1)
            cr.arc(knob, y, 2.6, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, alpha)
            cr.arc(knob, y, 2.6, 0, 2 * math.pi)
            cr.stroke()
    else:
        art = ICONS.get(name)
        if art is None:   # something with no picture of its own: a window
            rounded(cr, 4, 5, 16, 14, 3)
            cr.stroke()
            cr.move_to(4, 9.5)
            cr.line_to(20, 9.5)
            cr.stroke()
        else:             # the toys keep their colours: a strawberry is red
            px = 2
            for row, line in enumerate(art):
                for col, ch in enumerate(line):
                    if ch != ".":
                        cr.set_source_rgba(*ICON_COLOURS[ch], alpha)
                        cr.rectangle(col * px, row * px, px, px)
                        cr.fill()
    cr.restore()


VECTOR_ICONS = {"web", "draw", "learn", "write", "files", "terminal", "notebook", "power", "gear", "drawer"}


def draw_desktop(cr, cast):
    """The parts of the desktop the shell draws: a small dark dock to launch things from,
    and a way to shut every window. The characters stand on the line the dock sits on."""
    width, height = cast.size
    if cast.dock:
        top = height - cast.strip
        # The ground: nothing but a little dusk gathering at the foot of the screen.
        haze = cairo.LinearGradient(0, top - 6, 0, height)
        haze.add_color_stop_rgba(0, 0.02, 0.03, 0.08, 0.0)
        haze.add_color_stop_rgba(1, 0.02, 0.03, 0.08, 0.34)
        cr.set_source(haze)
        cr.rectangle(0, top - 6, width, cast.strip + 6)
        cr.fill()
        tiles = cast.dock_tiles()
        # The rail: one dark panel down the left edge, floating a little clear of it.
        rounded(cr, 7, 8, cast.rail - 14, height - 16, 18)
        cr.set_source_rgba(*PANE, 0.94)
        cr.fill()
        feet = [t for t in tiles if t[0]["id"] in ("treat", "ball", "record", "note", "power", "settings")]
        if feet:   # a hairline between the apps and the things at the foot
            y = min(t[2] for t in feet) - 6
            cr.set_source_rgba(1, 1, 1, 0.12)
            cr.rectangle(18, y, cast.rail - 36, 1)
            cr.fill()
        for app, x, y, size in tiles:
            off = cast.focus is not None and app["id"] not in cast.focus  # homework time: switched off
            icon = "gear" if app["icon"] == "gear" else app["icon"]
            if icon == "record":   # a ring; a red dot, breathing, while it is recording
                on = cast.recorder["since"] is not None
                cx, cy = x + size / 2, y + size / 2
                cr.set_line_width(1.9)
                cr.set_source_rgba(1, 1, 1, 0.94)
                cr.arc(cx, cy, 9, 0, 2 * math.pi)
                cr.stroke()
                cr.set_source_rgba(0.94, 0.27, 0.27, 0.65 + 0.35 * math.sin(cast.t * 4) if on else 0.0)
                cr.arc(cx, cy, 5.2, 0, 2 * math.pi)
                cr.fill()
                if on:
                    spent = int(cast.t - cast.recorder["since"])
                    pill(cr, cast.rail + 2, cy - 11, 44, 22, PANE, 0.94)
                    draw_text(cr, f"{spent // 60}:{spent % 60:02d}", cast.rail + 24, cy - 7, 10, (1, 1, 1), bold=True)
            elif icon == "note":   # a speech bubble with a plus in it
                cx, cy = x + size / 2, y + size / 2
                cr.set_line_width(1.9)
                cr.set_source_rgba(1, 1, 1, 0.94)
                rounded(cr, cx - 10, cy - 9, 20, 15, 4)
                cr.stroke()
                cr.move_to(cx - 4, cy + 6)
                cr.line_to(cx - 6, cy + 10)
                cr.line_to(cx, cy + 6)
                cr.stroke()
                for a, b in (((cx - 4, cy - 1.5), (cx + 4, cy - 1.5)), ((cx, cy - 5.5), (cx, cy + 2.5))):
                    cr.move_to(*a)
                    cr.line_to(*b)
                    cr.stroke()
            elif icon in VECTOR_ICONS or icon not in ICONS:
                draw_icon(cr, icon, x + size / 2, y + size / 2, 0.28 if off else 0.94)
            else:
                draw_icon(cr, icon, x + size / 2, y + size / 2, 0.3 if off else 1.0)
            label = cast.tile_label(app)
            if label:  # its name, beside it, while it was just pressed
                wide = 24 + len(label) * 8.2
                lx, ly = cast.rail + 4, y + size / 2 - 14
                pill(cr, lx, ly, wide, 28, PANE, 0.94)
                draw_text(cr, label, lx + wide / 2, ly + 5, 12, (1, 1, 1))
    if cast.dock:
        draw_status(cr, cast)
        draw_goal(cr, cast)
    for _window, x, y, size in cast.close_buttons():
        cr.arc(x + size / 2, y + size / 2, size / 2 - 1, 0, 2 * math.pi)
        cr.set_source_rgba(1, 1, 1, 0.16)
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 0.92)
        cr.set_line_width(1.8)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for a, b in ((0.34, 0.66), (0.66, 0.34)):
            cr.move_to(x + size * 0.34, y + size * a)
            cr.line_to(x + size * 0.66, y + size * b)
            cr.stroke()


def draw_text(cr, text, x, y, size, colour=(1, 1, 1), centre=True, bold=False):
    layout = PangoCairo.create_layout(cr)
    layout.set_font_description(Pango.FontDescription(f"{FONT} {'Semi-Bold ' if bold else ''}{size}"))
    layout.set_text(text, -1)
    _, ext = layout.get_pixel_extents()
    cr.set_source_rgb(*colour)
    cr.move_to(x - (ext.width / 2 if centre else 0) - ext.x, y - ext.y)
    PangoCairo.show_layout(cr, layout)


def draw_night(cr, cast):
    """The screen asleep: bedtime, or the day's screen time used up. Everything under it is
    out of reach until morning, unless a grown-up enters their PIN."""
    width, height = cast.size
    night = cast.night
    cr.set_source_rgba(0.05, 0.07, 0.16, 0.96)
    cr.rectangle(0, 0, width, height)
    cr.fill()
    for i in range(46):  # a few fixed stars, some of them twinkling
        sx, sy = (i * 197 + 61) % width, (i * 113 + 37) % int(height * 0.62)
        glow = 0.55 + 0.45 * math.sin(cast.t * (0.6 + i % 5 * 0.25) + i)
        cr.set_source_rgba(1, 1, 0.9, 0.35 + 0.5 * glow)
        cr.rectangle(sx, sy, 3, 3)
        cr.fill()
    moon_x, moon_y = width * 0.78, height * 0.22
    cr.set_source_rgb(0.98, 0.95, 0.78)
    cr.arc(moon_x, moon_y, 46, 0, 2 * math.pi)
    cr.fill()
    cr.set_source_rgba(0.05, 0.07, 0.16, 1)
    cr.arc(moon_x + 20, moon_y - 12, 40, 0, 2 * math.pi)
    cr.fill()
    title, under = {"bedtime": ("Goodnight", "See you in the morning."),
                    "break": ("Break time", "Back soon."),
                    "nightshift": ("The night shift", night.get("text") or "Reading by lamplight.")}.get(
        night["reason"], ("All done for today", "Time to play somewhere else."))
    draw_text(cr, title, width / 2, height * 0.16, 44, (0.98, 0.95, 0.80), bold=True)
    draw_text(cr, under, width / 2, height * 0.16 + 70, 18, (0.80, 0.84, 0.95))
    if night["pad"]:
        wrong = cast.t < night["wrong_until"]
        draw_text(cr, "Not that one" if wrong else "Grown-up PIN", width / 2, height / 2 - 118, 16,
                  (0.98, 0.55, 0.50) if wrong else (0.80, 0.84, 0.95))
        for i in range(4):  # one dot per digit typed
            cr.arc(width / 2 - 45 + i * 30, height / 2 - 70, 8, 0, 2 * math.pi)
            cr.set_source_rgb(0.98, 0.95, 0.80) if i < len(night["entry"]) else cr.set_source_rgba(1, 1, 1, 0.25)
            cr.fill()
    for label, x, y, w, h in cast.night_buttons():
        rounded(cr, x, y, w, h, h / 2)
        cr.set_source_rgba(1, 1, 1, 0.12)
        cr.fill()
        shown = {"back": "←", "close": "×", "grown-up": "Grown-up"}.get(label, label)
        draw_text(cr, shown, x + w / 2, y + h / 2 - (11 if label == "grown-up" else 16),
                  12 if label == "grown-up" else 20, (0.92, 0.94, 1.0))


_THUMBS = {}


def thumbnail(folder):
    """A character's idle drawing, for the settings card. None if it has no drawn art."""
    if folder not in _THUMBS:
        frames = load_sprites(folder).get("idle") if folder else None
        _THUMBS[folder] = frames[0] if frames else None
    return _THUMBS[folder]


def draw_panel(cr, cast):
    """The grown-ups' settings: big buttons, plain words, nothing to type but a PIN."""
    width, height = cast.size
    cr.set_source_rgba(0.03, 0.04, 0.08, 0.55)
    cr.rectangle(0, 0, width, height)
    cr.fill()
    left, top = cast._card()
    pill(cr, left, top, PANEL_W, PANEL_H, SURFACE)
    labels, buttons = cast.panel_layout()
    for text, x, y, size, bold in labels:
        draw_text(cr, text, x, y, size - 1, INK if bold or size >= 15 else MUTED, centre=False, bold=bold)
    sprites = {m["id"]: m.get("sprites") for m in cast.panel["state"].get("cast", [])}
    for b in buttons:
        pet = b["id"].startswith("cast:")
        rounded(cr, b["x"], b["y"], b["w"], b["h"], 16 if pet else min(b["h"] / 2, 22))
        if pet:
            cr.set_source_rgb(*((0.91, 0.94, 1.0) if b["on"] else DIM))
        elif b["on"]:
            cr.set_source_rgb(*INK)
        else:
            cr.set_source_rgb(*DIM)
        cr.fill()
        if pet and b["on"]:
            rounded(cr, b["x"] + 1, b["y"] + 1, b["w"] - 2, b["h"] - 2, 15)
            cr.set_source_rgb(*ACCENT)
            cr.set_line_width(2)
            cr.stroke()
        if pet:
            image = thumbnail(sprites.get(b["id"][5:]))
            living = getattr(cast.actors.get(b["id"][5:]), "live", None)
            if living:   # one who is drawn live looks here as it does on the desktop
                image = liveart.frame(living, "idle", 0.0).surface(cairo)
            if image is not None:
                scale = min(48 / image.get_height(), (b["w"] - 8) / image.get_width())
                cr.save()
                cr.translate(round(b["x"] + b["w"] / 2), round(b["y"] + 58))
                cr.scale(scale, scale)
                cr.set_source_surface(image, -(image.get_width() // 2), -image.get_height())
                cr.get_source().set_filter(cairo.FILTER_NEAREST)
                cr.paint_with_alpha(1.0 if b["on"] else 0.45)
                cr.restore()
            draw_text(cr, b["label"].replace("The ", ""), b["x"] + b["w"] / 2, b["y"] + 63, 9, INK if b["on"] else MUTED)
        else:
            colour = (1, 1, 1) if b["on"] else (MUTED if b["on"] is False else INK)
            draw_text(cr, b["label"], b["x"] + b["w"] / 2, b["y"] + b["h"] / 2 - 9, 12, colour, bold=bool(b["on"]))


def battery():
    """(percent, charging) from the first battery this machine has, or None on a desktop."""
    try:
        for name in sorted(os.listdir("/sys/class/power_supply")):
            base = f"/sys/class/power_supply/{name}"
            if open(f"{base}/type").read().strip() == "Battery":
                level = int(open(f"{base}/capacity").read().strip())
                return level, open(f"{base}/status").read().strip() in ("Charging", "Full")
    except (OSError, ValueError):
        pass
    return None


_STARTED = time.monotonic()


def clock_text():
    """The time for the dock. CHARACTEROS_FAKE_TIME=HH:MM pretends the session started then,
    matching the daemon, so a demo of bedtime shows the right clock."""
    fake = os.environ.get("CHARACTEROS_FAKE_TIME")
    if not fake:
        return time.strftime("%H:%M")
    hours, _, minutes = fake.partition(":")
    now = int(int(hours) * 60 + int(minutes or 0) + (time.monotonic() - _STARTED) / 60) % (24 * 60)
    return f"{now // 60:02d}:{now % 60:02d}"


def draw_status(cr, cast):
    """The clock, and the battery on a laptop, at the head of the rail."""
    left, of = cast.status.get("left"), cast.status.get("left_of")
    counting = left is not None and bool(of)
    power = cast.status.get("battery")
    mid = cast.rail / 2
    busy = counting or power
    if counting and left <= 15:
        # The last quarter of an hour: the minutes left matter more than the time of day.
        draw_text(cr, f"{left}m", mid, 18, 13, (1.0, 0.62, 0.55) if left <= 10 else (1.0, 0.86, 0.50), bold=True)
    else:
        draw_text(cr, clock_text(), mid, 18 if busy else 24, 12, (0.96, 0.97, 1.0), bold=True)
    if counting:
        # A bar under it that runs down with the day's screen time, or the last hour before bed.
        rounded(cr, mid - 16, 40, 32, 4, 2)
        cr.set_source_rgba(1, 1, 1, 0.20)
        cr.fill()
        if left > 0:
            rounded(cr, mid - 16, 40, max(4, 32 * min(1.0, left / of)), 4, 2)
            cr.set_source_rgb(*((0.95, 0.40, 0.35) if left <= 10 else (0.98, 0.80, 0.30)))
            cr.fill()
    if power:
        level, charging = power
        x, y = mid - 11, 47 if counting else 41
        cr.set_source_rgba(1, 1, 1, 0.9)
        cr.set_line_width(1.3)
        rounded(cr, x, y, 20, 10, 3)
        cr.stroke()
        cr.rectangle(x + 21, y + 3, 2, 4)
        cr.fill()
        cr.set_source_rgb(*((0.45, 0.85, 0.45) if charging or level > 25 else (0.95, 0.40, 0.35)))
        rounded(cr, x + 2, y + 2, max(2, 16 * level / 100), 6, 1.5)
        cr.fill()


def draw_question(cr, cast):
    width, height = cast.size
    card = cast.question_card()
    if card:   # a light one: a little card over the head of whoever asks, nothing else dimmed or covered
        x, y, w, h = card
        pill(cr, x, y, w, h, SURFACE)
        draw_text(cr, cast.asking["text"], x + w / 2, y + 14, 12, INK, bold=True)
        for answer, label, bx, by, bw, bh in cast.question_buttons():
            primary = answer == "yes"
            rounded(cr, bx, by, bw, bh, bh / 2)
            cr.set_source_rgb(*(INK if primary else DIM))
            cr.fill()
            draw_text(cr, label, bx + bw / 2, by + bh / 2 - 9, 11, (1, 1, 1) if primary else INK, bold=True)
        return
    cr.set_source_rgba(0.03, 0.04, 0.08, 0.55)
    cr.rectangle(0, 0, width, height)
    cr.fill()
    buttons = cast.question_buttons()
    pad = bool(cast.asking.get("pad"))
    wide = max(460, (buttons[-1][2] + buttons[-1][4] - buttons[0][2]) + 96) if buttons and not pad else 460
    top = height / 2 - (170 if pad else 110)
    pill(cr, width / 2 - wide / 2, top, wide, 440 if pad else 220, SURFACE)
    draw_text(cr, cast.asking["text"], width / 2, top + 34, 18, INK, bold=True)
    if pad:  # a dot for each number pressed so far
        for i in range(4):
            cr.arc(width / 2 - 36 + i * 24, top + 88, 5, 0, 2 * math.pi)
            cr.set_source_rgb(*(INK if i < len(cast.asking["entry"]) else DIM))
            cr.fill()
    several = bool(cast.asking.get("options"))
    for n, (answer, label, x, y, w, h) in enumerate(buttons):
        primary = answer == "yes"
        rounded(cr, x, y, w, h, h / 2)
        cr.set_source_rgb(*(INK if primary else DIM))
        cr.fill()
        if several:  # a name, with its initial on a little disc
            cr.arc(x + 30, y + h / 2, 16, 0, 2 * math.pi)
            cr.set_source_rgb(*(ACCENT if n % 2 == 0 else INK))
            cr.fill()
            draw_text(cr, label[:1].upper(), x + 30, y + h / 2 - 10, 12, (1, 1, 1), bold=True)
            draw_text(cr, label, x + 30 + (w - 30) / 2, y + h / 2 - 10, 13, INK, bold=True)
        else:
            draw_text(cr, label, x + w / 2, y + h / 2 - (12 if pad else 10), 16 if pad else 13,
                      (1, 1, 1) if primary else INK, bold=not pad)


def draw_gaze(cr, cast):
    """While their eyes are calibrated: a dot to look at, drawing in to its centre so the eyes settle
    on the middle of it. While the camera tells where they look: a small open eye under the clock."""
    if cast.gaze_live:
        mid, y = cast.rail / 2, 52
        cr.save()
        cr.set_source_rgba(0.96, 0.97, 1.0, 0.75)
        cr.set_line_width(1.4)
        cr.move_to(mid - 9, y)
        cr.curve_to(mid - 4, y - 6, mid + 4, y - 6, mid + 9, y)
        cr.curve_to(mid + 4, y + 6, mid - 4, y + 6, mid - 9, y)
        cr.stroke()
        cr.arc(mid, y, 2.6, 0, 2 * math.pi)
        cr.fill()
        cr.restore()
    if cast.gaze_seen is not None and cast.t - cast.gaze_seen[2] < 0.6:   # (where it thinks they look, while they check it)
        sx, sy, _ = cast.gaze_seen
        cr.save()
        cr.set_source_rgba(0.25, 0.55, 1.0, 0.18)
        cr.arc(sx, sy, 40, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(0.25, 0.55, 1.0, 0.85)
        cr.set_line_width(3)
        cr.arc(sx, sy, 40, 0, 2 * math.pi)
        cr.stroke()
        cr.arc(sx, sy, 3, 0, 2 * math.pi)
        cr.fill()
        cr.restore()
    if cast.gaze_dot is None:
        return
    x, y, since = cast.gaze_dot
    grow = max(0.0, 1.0 - (cast.t - since) / 0.6)
    cr.save()
    cr.set_source_rgba(0.08, 0.09, 0.12, 0.30)
    cr.arc(x, y, 34, 0, 2 * math.pi)
    cr.fill()
    cr.set_source_rgba(1.0, 0.62, 0.26, 0.95)
    cr.arc(x, y, 8 + 18 * grow, 0, 2 * math.pi)
    cr.fill()
    cr.set_source_rgba(1, 1, 1, 1)
    cr.arc(x, y, 2.5, 0, 2 * math.pi)
    cr.fill()
    cr.restore()


def draw_margin(cr, cast):
    """A note in the margin of a page: what the companion said about it another day."""
    placed = cast.margin_note()
    if not placed:
        return
    x, y, width, note = placed
    tab = cast.margin_tab()
    if tab is not None:   # (folded: a little paper tab with a pencil on it, to open it again)
        tx, ty, size = tab
        left = max(0.0, min(1.0, (note["until"] - cast.t) / 1.5))
        cr.push_group()
        pill(cr, tx, ty, size, size, (0.995, 0.985, 0.95))
        cr.set_source_rgb(0.80, 0.62, 0.30)
        cr.rectangle(tx + 4, ty + 6, 2, size - 12)
        cr.fill()
        draw_text(cr, "\u270e", tx + size / 2 + 2, ty + size / 2 - 9, 12, (0.54, 0.40, 0.20))
        cr.pop_group_to_source()
        cr.paint_with_alpha(left)
        return
    layout = PangoCairo.create_layout(cr)
    layout.set_font_description(Pango.FontDescription("DejaVu Serif Italic 11"))
    layout.set_width((width - 36) * Pango.SCALE)
    layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    layout.set_spacing(3 * Pango.SCALE)
    layout.set_text(note["text"], -1)
    _, ext = layout.get_pixel_extents()
    high = ext.height + 62
    note["high"] = high   # (for pressing it: anywhere on it folds it away)
    left = max(0.15, min(1.0, (note["open_until"] - cast.t) / 0.6))   # it fades as it folds to its tab
    cr.push_group()
    pill(cr, x, y, width, high, (0.995, 0.985, 0.95))
    cr.set_source_rgb(0.80, 0.62, 0.30)
    cr.rectangle(x + 18, y + 16, 3, high - 32)
    cr.fill()
    draw_text(cr, ("IN THE MARGIN  \u00b7  " + note["when"]).upper(), x + 30, y + 16, 8, (0.54, 0.40, 0.20), centre=False, bold=True)
    cross = cast.margin_close()
    if cross is not None:   # (closed with this, it is not brought back another day)
        cx, cy, size = cross
        cr.set_source_rgb(0.54, 0.40, 0.20)
        cr.set_line_width(1.6)
        for (ax, ay), (bx, by) in (((cx + 7, cy + 7), (cx + size - 7, cy + size - 7)), ((cx + size - 7, cy + 7), (cx + 7, cy + size - 7))):
            cr.move_to(ax, ay)
            cr.line_to(bx, by)
        cr.stroke()
    cr.set_source_rgb(0.20, 0.17, 0.13)
    cr.move_to(x + 30 - ext.x, y + 38 - ext.y)
    PangoCairo.show_layout(cr, layout)
    cr.pop_group_to_source()
    cr.paint_with_alpha(left)


def draw_goal(cr, cast):
    """What they are meant to be doing, in a small panel on the dock: what they said, or,
    fainter, what the system gathers they are on. Press it to say (or change) what."""
    spot = cast.goal_button()
    if not spot:
        return
    x, y, w, h = spot
    said, seen = cast.goal.get("text"), cast.goal.get("inferred")
    pill(cr, x, y, w, h, PANE, 0.94)
    cx, cy = x + 24, y + h / 2
    cr.set_line_width(1.8)   # a small target: lit when there is a goal
    cr.set_source_rgba(*((0.45, 0.72, 1.0, 1.0) if said else (1, 1, 1, 0.45)))
    cr.arc(cx, cy, 7, 0, 2 * math.pi)
    cr.stroke()
    cr.arc(cx, cy, 2.4, 0, 2 * math.pi)
    cr.fill()
    layout = PangoCairo.create_layout(cr)
    layout.set_font_description(Pango.FontDescription(f"{FONT} {'Medium ' if said else ''}11"))
    layout.set_width(int(w - 52) * Pango.SCALE)
    layout.set_ellipsize(Pango.EllipsizeMode.END)
    layout.set_text(said or (seen and "on: " + seen) or "Say something\u2026", -1)
    _, ext = layout.get_pixel_extents()
    cr.set_source_rgba(1, 1, 1, 0.96 if said else 0.55)
    cr.move_to(x + 40 - ext.x, cy - ext.height / 2 - ext.y)
    PangoCairo.show_layout(cr, layout)


PILOT_COLOURS = {"fox": (0.96, 0.52, 0.16), "sage": (0.55, 0.40, 0.26), "companion": (0.55, 0.60, 0.70)}


def draw_headset(cr, actor):
    """A headset on whoever has dropped in: a band over the head, a cup on the ear, a little
    microphone out in front. Drawn in the same chunky dots as the character."""
    px = max(3, round(actor.height / 30))
    facing = getattr(actor, "facing", 1) or 1
    hx = actor.x + facing * actor.height * 0.24      # its head is toward the way it faces
    top = actor.y - actor.height * 0.90
    dark, light = (0.11, 0.12, 0.16), (0.36, 0.72, 1.0)

    def dot(cx, cy, colour, w=1, h=1):
        cr.set_source_rgb(*colour)
        cr.rectangle(round(hx + cx * px * facing - (px * w if facing < 0 else 0)), round(top + cy * px), px * w, px * h)
        cr.fill()
    for i, cy in enumerate((1, 0, 0, 0, 1)):          # the band, over the top of the head
        dot(i - 3, cy, dark)
    dot(-4, 2, dark, 1, 2)                           # down to the cup
    dot(-5, 3, dark, 2, 3)                           # the cup, on the ear
    dot(-5, 4, light, 1, 1)                          # its little light
    dot(-4, 6, dark, 1, 1)
    for i in range(4):                               # the microphone's arm
        dot(-3 + i, 7, dark)
    dot(1, 6, light, 1, 2)                           # and its tip


def draw_pilot(cr, cast):
    """A character's own cursor: an arrow in its colour with its name on it, tied by a faint
    line of dots to the character that is flying it."""
    spot = cast.pilot_at()
    if not spot:
        return
    p = cast.pilot
    x, y = spot
    colour = PILOT_COLOURS.get(p["who"], (0.25, 0.43, 0.85))
    actor = cast.actors.get(p["who"])
    if actor is not None:
        if getattr(actor, "live", None):
            actor.headset = cast.t + 0.25    # (it wears it in its own picture)
        else:
            draw_headset(cr, actor)
        ax, ay = actor.x, actor.y - actor.height * 0.8
        cr.set_source_rgba(*colour, 0.55)
        steps = max(4, int(math.hypot(x - ax, y - ay) / 16))
        for i in range(1, steps):      # the line of dots, drifting toward the cursor
            f = (i + (cast.t * 2) % 1) / steps
            cr.arc(ax + (x - ax) * f, ay + (y - ay) * f - math.sin(f * math.pi) * 26, 1.6, 0, 2 * math.pi)
            cr.fill()
    if p.get("ring"):                  # "here": it waits there, ringing the spot, for their pointer to come
        for k in range(2):
            age = (cast.t * 0.9 + k * 0.5) % 1
            cr.set_source_rgba(*colour, 0.75 * (1 - age))
            cr.set_line_width(2.5)
            cr.arc(x, y, 10 + age * 30, 0, 2 * math.pi)
            cr.stroke()
    if not p.get("seat"):              # (on its own seat, the compositor draws its arrow: the real second pointer)
        cr.save()
        cr.translate(x, y)
        cr.move_to(0, 0)               # the arrow
        for dx, dy in ((0, 19), (5, 14.5), (9, 22), (12.5, 20.5), (8.5, 13), (15, 13)):
            cr.line_to(dx, dy)
        cr.close_path()
        cr.set_source_rgb(*colour)
        cr.fill_preserve()
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(1.6)
        cr.stroke()
        cr.restore()
    buttons = cast.verdict_buttons()
    if not buttons:   # (its name gives way to the two buttons)
        name = p["name"].replace("The ", "")
        wide = 20 + len(name) * 7.4 + (26 if p["typing"] else 0)
        rounded(cr, x + 14, y + 20, wide, 22, 11)
        cr.set_source_rgb(*colour)
        cr.fill()
        draw_text(cr, name, x + 24, y + 24, 10, (1, 1, 1), centre=False, bold=True)
        if p["typing"]:                    # three dots, hopping: it is writing
            for i in range(3):
                cr.arc(x + 14 + wide - 22 + i * 6, y + 31 - abs(math.sin(cast.t * 7 + i * 0.7)) * 4, 1.8, 0, 2 * math.pi)
                cr.set_source_rgb(1, 1, 1)
                cr.fill()
    for answer, label, bx, by, bw, bh in buttons:
        pill(cr, bx, by, bw, bh, INK if answer == "keep" else SURFACE)
        draw_text(cr, label, bx + bw / 2, by + 8, 10, (1, 1, 1) if answer == "keep" else INK, bold=answer == "keep")


def colour_of(who):
    return PILOT_COLOURS.get(who, (0.25, 0.43, 0.85))


def draw_marks(cr, cast):
    """A ring round what a character is talking about, or a line under it: drawn the way a hand
    draws, quickly and not quite round, in that character's colour."""
    for mark in cast.marks.values():
        x, y, w, h = mark["rect"]
        grow = min(1.0, (cast.t - mark["t0"]) / 0.55)
        fade = max(0.0, min(1.0, (mark["until"] - cast.t) / 0.8))
        colour = colour_of(mark["who"])
        if mark["kind"] == "glow":   # it is working inside this window: a soft light round its edge, breathing
            # (calm: a window of its own that it is not working in just now, a steady line round it)
            pulse = 0.85 if mark.get("calm") else 0.7 + 0.3 * math.sin(cast.t * 3.0)
            for width, alpha in ((7, 0.07), (2, 0.55)) if mark.get("calm") else ((14, 0.08), (7, 0.18), (2.5, 0.75)):
                cr.set_source_rgba(*colour, alpha * pulse * fade * grow)
                cr.set_line_width(width)
                rounded(cr, x - 4, y - 4, w + 8, h + 8, 12)
                cr.stroke()
            continue
        if mark["kind"] == "caret":   # its own caret in their program's text (Act II): a bar, its name on a flag
            cr.set_source_rgba(*colour, fade)
            cr.rectangle(round(x), round(y), max(2, w), h)
            cr.fill()
            # (its name on a flag when it comes to a line, folding after a moment to a nub: the flag would sit on
            # their words above while it types)
            named = max(0.0, min(1.0, (FLAG_FOR - (cast.t - mark.get("t_line", mark.get("t0", cast.t)))) / 0.4))
            if mark["label"] and named > 0:
                layout = PangoCairo.create_layout(cr)
                layout.set_font_description(Pango.FontDescription.from_string("Sans Bold 7.5"))
                layout.set_text(mark["label"], -1)
                tw, th = (v / Pango.SCALE for v in layout.get_size())
                fx, fy = round(x), round(y) - th - 3
                cr.set_source_rgba(*colour, fade * named)
                rounded(cr, fx, fy, tw + 10, th + 2, 3)
                cr.fill()
                cr.set_source_rgba(1, 1, 1, fade * named)
                cr.move_to(fx + 5, fy + 1)
                PangoCairo.show_layout(cr, layout)
            if named < 1:
                cr.set_source_rgba(*colour, fade * (1 - named))
                cr.rectangle(round(x) - 2, round(y) - 4, max(2, w) + 4, 4)
                cr.fill()
            continue
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgba(*colour, 0.92 * fade)
        cr.set_line_width(3.4)
        if mark["kind"] == "underline":
            steps = max(8, int(w / 10))
            for i in range(int(steps * grow) + 1):
                px, py = x + w * i / steps, y + h + 4 + wobble(0, i, 1.6)
                cr.line_to(px, py) if i else cr.move_to(px, py)
            cr.stroke()
        else:
            cx, cy, rx, ry = x + w / 2, y + h / 2, w / 2 + 14, h / 2 + 12
            steps = 48
            for i in range(int(steps * 1.08 * grow) + 1):
                a = -math.pi * 0.6 + 2 * math.pi * i / steps
                k = 1 + wobble(0, i, 0.018) + 0.04 * (i / steps)   # (it overshoots where it began)
                px, py = cx + math.cos(a) * rx * k, cy + math.sin(a) * ry * k
                cr.line_to(px, py) if i else cr.move_to(px, py)
            cr.stroke()
        if mark["label"] and grow >= 1:
            draw_text(cr, mark["label"], x + w / 2, max(4, y - 34), 11, colour, bold=True)


def draw_pilot_ask(cr, cast):
    """Before a step that cannot be undone: a dotted path from its cursor to what it would
    press, a ring there, what it is about to do, and a nod or a no."""
    ask = cast.pilot_ask
    if not ask:
        return
    start = cast.pilot_at() or ask["to"]
    tx, ty = ask["to"]
    colour = colour_of((cast.pilot or {}).get("who", ""))
    cr.set_source_rgba(*colour, 0.9)
    steps = max(6, int(math.hypot(tx - start[0], ty - start[1]) / 12))
    for i in range(steps + 1):
        if (i + int(cast.t * 6)) % 2:
            continue
        f = i / steps
        cr.arc(start[0] + (tx - start[0]) * f, start[1] + (ty - start[1]) * f, 2.2, 0, 2 * math.pi)
        cr.fill()
    pulse = 18 + math.sin(cast.t * 5) * 3
    cr.set_line_width(2.5)
    cr.arc(tx, ty, pulse, 0, 2 * math.pi)
    cr.stroke()
    buttons = cast.ask_buttons()
    if buttons:
        bx, by = buttons[0][2], buttons[0][3] - 34
        pill(cr, bx - 10, by - 6, 252, 82, SURFACE)
        draw_text(cr, ask["text"], bx + 116, by + 2, 11, INK, bold=True)
        for answer, label, x, y, w, h in buttons:
            pill(cr, x, y, w, h, INK if answer == "yes" else DIM, shadow=False)
            draw_text(cr, label, x + w / 2, y + 8, 10, (1, 1, 1) if answer == "yes" else INK, bold=answer == "yes")


def draw_holding(cr, cast):
    """What it is carrying on its cursor: a scrap of paper with the words on it."""
    spot, p = cast.pilot_at(), cast.pilot
    if not spot or not p or not p.get("holding"):
        return
    x, y = spot
    cr.save()
    cr.translate(x + 10, y + 26)
    cr.rotate(-0.06 + math.sin(cast.t * 3) * 0.03)
    pill(cr, 0, 0, 190, 46, (1.0, 0.985, 0.93), shadow=True)
    cr.set_source_rgba(0.72, 0.62, 0.45, 0.5)
    for row in (16, 27, 38):
        cr.rectangle(10, row, 170, 1)
        cr.fill()
    words = p["holding"]
    draw_text(cr, ("“" + words[:34] + ("…" if len(words) > 34 else "") + "”"), 10, 8, 10, (0.20, 0.17, 0.13), centre=False)
    cr.restore()


def draw_stop(cr, cast):
    stop = cast.stop_button()
    if stop:
        x, y, w, h = stop
        pill(cr, x, y, w, h, SURFACE)
        draw_text(cr, "Stop ×", x + w / 2, y + 4, 10, INK, bold=True)


TAKEIN_COLOURS = {   # the dot on what it made of a page (chard/eyes.py says which)
    "goal": (0.30, 0.68, 0.42), "interest": (0.96, 0.66, 0.20), "private": (0.55, 0.57, 0.62),
    "heavy": (0.42, 0.50, 0.68), "heated": (0.88, 0.36, 0.32), "broken": (0.62, 0.46, 0.88),
    "pastime": (0.92, 0.46, 0.64), "reading": (0.36, 0.58, 0.95), "plain": (0.80, 0.82, 0.86),
    "funny": (0.99, 0.84, 0.28)}
WORD_GAP, WORD_FLIGHT = 0.13, 0.85   # seconds between words leaving the page, and each one's flight (cast.py agrees)


def draw_takein(cr, cast):
    """A page coming in, seen going into the character: the words of its title lift off the window
    one after another and fly into its mouth; then, over its head, what it made of the page."""
    for who, item in cast.takein.items():
        actor = cast.actors.get(who)
        if actor is None or cast.hidden:
            continue
        age = cast.t - item["t0"]
        mouth = (actor.x + actor.facing * actor.height * 0.3, actor.y - actor.height * 0.55)
        fx, fy = item["from"]
        words = [] if item["private"] else item["words"]
        if words and age < len(words) * WORD_GAP + WORD_FLIGHT:   # its line of sight to the page while it reads
            cr.save()
            cr.set_line_width(2)
            cr.set_dash([3, 6], -age * 30)                   # (marching toward it: the page coming its way)
            cr.set_source_rgba(0.93, 0.48, 0.18, 0.75 * min(1, age * 4))
            cr.move_to(fx + 20, fy + 14)
            cr.line_to(mouth[0], mouth[1] - 8)
            cr.stroke()
            cr.restore()
        for i, word in enumerate(words):
            k = (age - i * WORD_GAP) / WORD_FLIGHT
            if not 0 <= k < 1:
                continue
            sx = fx + sum(len(w) * 9 + 16 for w in words[(i // 5) * 5:i])   # (lifting off where it sits in the line)
            sy = fy + (i // 5) * 30
            e = k * k * (3 - 2 * k)                       # (slow off the page, quick into its mouth)
            cx, cy = sx + (mouth[0] - sx) * 0.15, mouth[1] - 40   # (it drops, then swoops in)
            x = (1 - e) ** 2 * sx + 2 * (1 - e) * e * cx + e * e * mouth[0]
            y = (1 - e) ** 2 * sy + 2 * (1 - e) * e * cy + e * e * mouth[1]
            size = 15 - 8 * e
            alpha = 1.0 if k < 0.75 else (1 - k) / 0.25
            wide = len(word) * size * 0.6 + 12
            pill(cr, x - wide / 2, y - size * 0.6 - 3, wide, size + 10, PANE, 0.9 * alpha, shadow=False)
            cr.push_group()
            draw_text(cr, word, x, y - size * 0.6, size, (1, 1, 1), bold=True)
            cr.pop_group_to_source()
            cr.paint_with_alpha(alpha)
        if item.get("chip") and item.get("chip_at") is not None and cast.t >= item["chip_at"]:
            shown = cast.t - item["chip_at"]
            fade = min(1.0, shown * 5, (item["until"] - cast.t) * 2.5)
            if fade <= 0:
                continue
            text = item["chip"]
            wide = 34 + len(text) * 6.6
            x, y = actor.x - wide / 2, actor.y - actor.height - 64 + 6 * (1 - min(1, shown * 5))
            if y < 6:   # (sitting up on a window's title bar, at the top of the screen: under its feet instead)
                y = actor.y + 10 - 6 * (1 - min(1, shown * 5))
            try:
                right = cr.clip_extents()[2]
            except Exception:
                right = x + wide + 6
            x = max(6, min(x, right - wide - 6))
            cr.push_group()
            pill(cr, x, y, wide, 22, PANE, 0.92)
            cr.set_source_rgb(*TAKEIN_COLOURS.get(item["kind"], TAKEIN_COLOURS["plain"]))
            cr.arc(x + 14, y + 11, 4.5, 0, 2 * math.pi)
            cr.fill()
            draw_text(cr, text, x + 24 + (wide - 30) / 2, y + 4, 10, (1, 1, 1), bold=True)
            cr.pop_group_to_source()
            cr.paint_with_alpha(fade)


def draw_tags(cr, cast):
    """What a character is doing, over its head: piloting, in its room, reading for you."""
    for who, text in cast.tags.items():
        actor = cast.actors.get(who)
        if actor is None or cast.hidden:
            continue
        wide = 22 + len(text) * 6.4
        x, y = actor.x - wide / 2, actor.y - actor.height - 34
        pill(cr, x, y, wide, 20, colour_of(who), 0.95)
        draw_text(cr, text, actor.x, y + 3, 9, (1, 1, 1), bold=True)


def draw_envelope(cr, x, y, scale=1.0, urgent=False):
    w, h = 22 * scale, 15 * scale
    cr.save()
    cr.translate(x, y)
    cr.rotate(-0.12)
    cr.rectangle(-w / 2, -h / 2, w, h)
    cr.set_source_rgb(0.99, 0.97, 0.90)
    cr.fill_preserve()
    cr.set_source_rgb(0.35, 0.28, 0.22)
    cr.set_line_width(1.4)
    cr.stroke()
    cr.move_to(-w / 2, -h / 2)
    cr.line_to(0, h * 0.12)
    cr.line_to(w / 2, -h / 2)
    cr.stroke()
    if urgent:
        cr.arc(w / 2 - 3, -h / 2 + 3, 3.2 * scale, 0, 2 * math.pi)
        cr.set_source_rgb(0.90, 0.26, 0.28)
        cr.fill()
    cr.restore()


def draw_post(cr, cast):
    """A letter in the carrier's mouth; held up, once it has stopped, with the sender and what
    it says; and the pile it is keeping back."""
    for who, letter in cast.letters.items():
        actor = cast.actors.get(who)
        if actor is None or cast.hidden:
            continue
        facing = getattr(actor, "facing", 1) or 1
        draw_envelope(cr, actor.x + facing * actor.height * 0.34, actor.y - actor.height * 0.40, 1.0, letter["urgent"])
    card = cast.letter_card()
    if card:
        x, y, w, h = card
        who, letter = cast.letter_shown()
        pill(cr, x, y, w, h, (1.0, 0.99, 0.96))
        draw_envelope(cr, x + 26, y + 26, 1.0, letter["urgent"])
        draw_text(cr, ("A letter from " + letter["from"]).upper(), x + 46, y + 14, 8, (0.54, 0.40, 0.20), centre=False, bold=True)
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription(f"{FONT} Medium 11"))
        layout.set_width(int(w - 60) * Pango.SCALE)
        layout.set_height(-2)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_text(letter["summary"] + (("\n" + letter["body"]) if letter["body"] else ""), -1)
        cr.set_source_rgb(*INK)
        cr.move_to(x + 46, y + 32)
        PangoCairo.show_layout(cr, layout)
        for answer, bx, by, bw, bh in cast.letter_buttons():
            label = {"open": "Open", "later": "Later", "waveoff": "Wave it off"}[answer]
            pill(cr, bx, by, bw, bh, INK if answer == "open" else DIM, shadow=False)
            draw_text(cr, label, bx + bw / 2, by + 7, 10, (1, 1, 1) if answer == "open" else INK, bold=answer == "open")
    spot = cast.satchel_spot()
    if spot:
        x, y, w, h = spot
        for i in range(min(4, len(cast.satchel))):
            draw_envelope(cr, x + 18 + i * 4, y + h - 10 - i * 4, 0.9)
        pill(cr, x + 34, y + 2, 22, 16, ACCENT, shadow=False)
        draw_text(cr, str(len(cast.satchel)), x + 45, y + 3, 9, (1, 1, 1), bold=True)


_DEN = {}


def draw_den(cr, cast):
    """A small window onto the characters' own room: the screen nobody else can see, where
    one of them is working just now."""
    frame = cast.den_frame()
    if not frame:
        return
    x, y, w, h = frame
    den = cast.den
    pill(cr, x, y, w, h, PANE, 0.97)
    who = cast.actors.get(den["who"])
    name = getattr(who, "name", None) or den["who"].title()
    draw_text(cr, f"In the {name}'s room" + (f"  ·  {den['title']}" if den["title"] else ""), x + 12, y + 8, 9,
              (1, 1, 1), centre=False, bold=True)
    key = (den["image"], den["seq"])
    if key not in _DEN:
        _DEN.clear()
        try:
            _DEN[key] = cairo.ImageSurface.create_from_png(den["image"])
        except Exception:
            _DEN[key] = None
    picture = _DEN.get(key)
    inner = (x + 8, y + 28, w - 16, h - 36)
    if picture is not None:
        cr.save()
        rounded(cr, *inner, 6)
        cr.clip()
        cr.translate(inner[0], inner[1])
        cr.scale(inner[2] / picture.get_width(), inner[3] / picture.get_height())
        cr.set_source_surface(picture, 0, 0)
        cr.paint()
        cr.restore()
    else:
        rounded(cr, *inner, 6)
        cr.set_source_rgba(1, 1, 1, 0.08)
        cr.fill()
    if den.get("pilot"):   # its cursor, in there
        sw, sh = den.get("size") or (1280, 800)
        px, py = inner[0] + den["pilot"][0] * inner[2] / sw, inner[1] + den["pilot"][1] * inner[3] / sh
        cr.arc(px, py, 4.5, 0, 2 * math.pi)
        cr.set_source_rgb(*colour_of(den["who"]))
        cr.fill_preserve()
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(1.4)
        cr.stroke()


_SNAPS = {}


YARN = ((0.80, 0.40, 0.18), (0.27, 0.46, 0.74), (0.38, 0.58, 0.26))


def draw_yarn(cr, cast):
    """The threads (chard/threads.py): balls of yarn on the ground at the right, in pixels like
    everything else that lives there, a loose end trailing; one just found rolls in, its strands
    turning as it comes."""
    px = 3
    for i, (thread, x, y, r) in enumerate(cast.yarn()):
        base = YARN[i % len(YARN)]
        dark = tuple(c * 0.62 for c in base)
        light = tuple(min(1.0, c * 1.25 + 0.12) for c in base)
        phase = int((x - (cast.size[0] - 34 - i * 48)) / px) // 2   # (rolling: the strands move round)
        n = 12
        left, top = round(x - n * px / 2), round(y - n * px / 2)
        cr.set_source_rgba(0, 0, 0, 0.16)   # its shadow
        cr.rectangle(left + 2 * px, top + n * px - 1, (n - 4) * px, px)
        cr.fill()
        for row in range(n):
            for col in range(n):
                d = math.hypot(col + 0.5 - n / 2, row + 0.5 - n / 2)
                if d > 5.9:
                    continue
                if d > 5.0:
                    colour = dark
                elif (2 * col + row + phase) % 5 == 0:
                    colour = dark
                elif (col - 2 * row - phase) % 6 == 0:
                    colour = light
                else:
                    colour = base
                cr.set_source_rgb(*colour)
                cr.rectangle(left + col * px, top + row * px, px, px)
                cr.fill()
        cr.set_source_rgb(*base)   # the loose end, along the ground
        for dx, dy in ((1, 10), (0, 11), (-1, 11), (-2, 11), (-3, 10), (-4, 10), (-5, 11), (-6, 11)):
            cr.rectangle(left + dx * px, top + dy * px, px, px)
            cr.fill()


def draw_gift(cr, cast):
    """What the Fox brought: a folded paper on the ground at their feet, in pixels, a corner turned."""
    box = cast.gift_box()
    if not box:
        return
    x, y, w, h = (round(v) for v in box)
    px = 2
    art = ["..ooooooooooo..",
           ".owwwwwwwwwwwo.",
           "owwwwwwwwwwwwwo",
           "owgggggggwwwwwo",
           "owwwwwwwwwwwwwo",
           "owggggggggggwwo",
           "owwwwwwwwwwwwso",
           "owgggggwwwwwsso",
           "owwwwwwwwwwssso",
           ".ooooooooooooo."]
    cr.set_source_rgba(0, 0, 0, 0.16)
    cr.rectangle(x + 2, y + len(art) * px + 1, w - 2, 2)
    cr.fill()
    colours = {"o": (0.42, 0.36, 0.28), "w": (0.99, 0.97, 0.92), "g": (0.62, 0.58, 0.52), "s": (0.86, 0.82, 0.74)}
    for row, line in enumerate(art):
        for col, ch in enumerate(line):
            if ch != ".":
                cr.set_source_rgb(*colours[ch])
                cr.rectangle(x + col * px, y + row * px, px, px)
                cr.fill()


HEARTH_STONE = ((0.47, 0.43, 0.40), (0.55, 0.50, 0.46), (0.40, 0.36, 0.34))
FLAME = ((0.78, 0.20, 0.08), (0.95, 0.42, 0.10), (1.0, 0.68, 0.18), (1.0, 0.90, 0.55))


def draw_tape(cr, cast):
    """Its tail, while there is a tape of its last job to scrub: held, it stretches to the pointer, and along the
    line it is pulled a notch for each frame of the desk, the one it is at lit, with what the desk was like then.
    Let go, the notches fade after a few seconds; until then they say the tail can be pulled."""
    t = cast.tape
    notches, floor = cast.tape_notches()
    if not t or not notches:
        return
    held = t.get("held")
    fade = 1.0 if held else max(0.0, min(1.0, 7.0 - (cast.t - t["since"])))
    if fade <= 0:
        return
    orange, cream, ink = (0.91, 0.47, 0.16), (1.0, 0.96, 0.9), (0.16, 0.13, 0.11)
    if held and math.hypot(held["x"] - held["x0"], held["y"] - held["y0"]) > 10:
        # the tail, pulled out from where it was held to the pointer: tapering, orange, its tip white
        sx, sy, px, py = held["x0"], held["y0"], held["x"], held["y"]
        steps = 14
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for outline, colour in ((True, (0.35, 0.16, 0.05)), (False, orange)):
            for i in range(steps):
                f0, f1 = i / steps, (i + 1) / steps
                sag = lambda f: math.sin(f * math.pi) * 10   # (it hangs a little)
                cr.set_source_rgba(*colour, 0.95)
                cr.set_line_width((12 - 5 * f0) + (3 if outline else 0))
                cr.move_to(sx + (px - sx) * f0, sy + (py - sy) * f0 + sag(f0))
                cr.line_to(sx + (px - sx) * f1, sy + (py - sy) * f1 + sag(f1))
                cr.stroke()
        cr.set_source_rgba(0.35, 0.16, 0.05, 0.95)
        cr.arc(px, py, 8.5, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(*cream, 1)
        cr.arc(px, py, 7, 0, 2 * math.pi)
        cr.fill()
    xs = [x for _k, x in notches]
    cr.set_source_rgba(*ink, 0.35 * fade)
    cr.set_line_width(2)
    cr.move_to(min(xs), floor)
    cr.line_to(max(xs), floor)
    cr.stroke()
    for k, x in notches:
        here, desk = k == t["at"], k == t["desk"]
        cr.set_source_rgba(*(orange if here else ink), (1.0 if here else 0.55) * fade)
        if here:
            cr.arc(x, floor, 5, 0, 2 * math.pi)
            cr.fill()
        else:
            cr.rectangle(x - 1, floor - 5, 2, 10)
            cr.fill()
        if desk and not here:   # (where the desk has got to, still catching up)
            cr.set_line_width(1.5)
            cr.arc(x, floor, 7, 0, 2 * math.pi)
            cr.stroke()
    x = dict(notches).get(t["at"])
    if x is not None and (held or cast.t - t["since"] < 7):
        label = t["labels"][t["at"]] if t["at"] < len(t["labels"]) else ""
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.FontDescription.from_string("Sans Bold 8.5"))
        layout.set_text(label, -1)
        tw, th = (v / Pango.SCALE for v in layout.get_size())
        lx = max(8, min(cast.size[0] - tw - 18, x - tw / 2 - 6))
        ly = floor - th - 16
        pill(cr, lx, ly, tw + 12, th + 6, cream, alpha=0.96 * fade, shadow=False)
        cr.set_source_rgba(*ink, fade)
        cr.move_to(lx + 6, ly + 3)
        PangoCairo.show_layout(cr, layout)


def draw_hearth(cr, cast):
    """The little fireplace on the floor: stones, two logs, embers that flicker; a page tossed in flies there
    on an arc, and the fire flares and throws sparks as it burns (chard/fireplace.py)."""
    box = cast.hearth_box()
    if not box:
        return
    x, y, w, h = (round(v) for v in box)
    paper, flare = cast.burn_flight()
    flare = max(flare, 0.7 * cast.stoke_flare())   # (a page burning, or the Fox stoking it)
    burning = 0.3 + 0.7 * (cast.fuel - fireside.EMBERS) / (1 - fireside.EMBERS)   # (how well it burns: low, as it burns down)
    px = 3
    cols, rows = w // px, h // px                  # (20 by 15 squares)
    glow = 0.16 * (0.5 + 0.5 * burning) + 0.30 * flare + 0.03 * math.sin(cast.t * 3.1)
    halo = cairo.RadialGradient(x + w / 2, y + h - 8, 2, x + w / 2, y + h - 8, 46 + 30 * flare)
    halo.add_color_stop_rgba(0, 1.0, 0.62, 0.22, glow)
    halo.add_color_stop_rgba(1, 1.0, 0.62, 0.22, 0)
    cr.set_source(halo)
    cr.rectangle(x - 60, y - 50, w + 120, h + 54)
    cr.fill()

    def square(c, r, colour, alpha=1.0):
        cr.set_source_rgba(*colour, alpha)
        cr.rectangle(x + c * px, y + r * px, px, px)
        cr.fill()
    for r in range(rows):                          # the stones: a mantel, two pillars, a hearthstone
        for c in range(cols):
            inside = 4 <= c < cols - 4 and 3 <= r < rows - 1
            if inside or (r >= 2 and (c == 0 or c == cols - 1) and r < 3):
                continue
            course = (c + (r // 2) * 2) // 3
            square(c, r, HEARTH_STONE[(course + r // 2) % 3])
            if r in (2, rows - 1) or (c % 3 == 2 and r % 2 == 0):
                square(c, r, (0.28, 0.25, 0.24), 0.55)
    for r in range(3, rows - 1):                   # the dark opening
        for c in range(4, cols - 4):
            square(c, r, (0.12, 0.08, 0.07))
    tick = int(cast.t * 7)                         # (the flames, a few columns of squares, a new shape each seventh of a second)
    centre, half = cols / 2 - 0.5, (cols - 8) / 2
    for c in range(5, cols - 5):
        lean = 1.0 - abs(c - centre) / half
        jitter = ((c * 7919 + tick * 104729) % 97) / 97.0
        tall = int(round((2.0 + 4.5 * lean) * (0.65 + 0.5 * jitter) * (burning + 1.2 * flare)))
        for k in range(min(tall, rows - 4)):
            shade = FLAME[min(3, k * 4 // max(1, tall))]
            square(c, rows - 3 - k, shade, 0.92)
    for c in range(5, cols - 5):                   # two logs across the bottom, and the embers under them
        square(c, rows - 2, (0.38, 0.22, 0.12) if (c + 1) % 6 else (0.55, 0.34, 0.18))
        if (c * 31 + tick) % (5 if burning > 0.6 else 3) == 0:
            square(c, rows - 2, (1.0, 0.45, 0.12), 0.8)
    if flare > 0:                                  # sparks rising from the burning page
        age = 1.0 - flare
        for i in range(12):
            seed = (i * 2654435761) % 1000 / 1000.0
            t = (age * 1.75 + seed * 0.6) % 1.2
            sx = x + w / 2 + (seed - 0.5) * 26 + math.sin(t * 6 + i) * 5
            sy = y + h - 12 - t * (70 + seed * 50)
            cr.set_source_rgba(1.0, 0.75 + 0.2 * seed, 0.3, max(0.0, (1 - t / 1.2)) * flare)
            cr.rectangle(round(sx), round(sy), 2, 2)
            cr.fill()
    if paper is not None:                          # the page, folded small, on its way in
        fx, fy, turn, size = paper
        cr.save()
        cr.translate(fx, fy)
        cr.rotate(turn)
        cr.scale(size, size)
        cr.set_source_rgba(0, 0, 0, 0.28)          # (a shadow, so it shows over a white page too)
        cr.rectangle(-9, -10, 24, 28)
        cr.fill()
        cr.set_source_rgb(0.32, 0.26, 0.20)
        cr.rectangle(-13, -15, 24, 28)
        cr.fill()
        cr.set_source_rgb(0.99, 0.97, 0.92)
        cr.rectangle(-11, -13, 20, 24)
        cr.fill()
        cr.set_source_rgb(0.86, 0.82, 0.74)
        cr.rectangle(3, 5, 6, 6)                   # (a corner turned)
        cr.fill()
        cr.set_source_rgb(0.55, 0.50, 0.44)
        for i in range(4):
            cr.rectangle(-8, -9 + i * 5, 14 - (i % 2) * 5, 2)
            cr.fill()
        cr.restore()


PAPER = (0.99, 0.97, 0.92)


def marked(page) -> str:
    """A page's changes as Pango markup: what it wrote on orange, what it took out struck through."""
    esc = GLib.markup_escape_text
    hunks = []
    for hunk in page["marks"]:
        bits = []
        for how, text in hunk:
            if how == "new":
                bits.append(f"<span background='#ffd6a6' foreground='#6b3000'>{esc(text)}</span>")
            elif how == "gone":
                bits.append(f"<span strikethrough='true' foreground='#a2988c'>{esc(text)}</span>")
            else:
                bits.append(f"<span foreground='#5d554b'>{esc(text)}</span>")
        hunks.append(" ".join(bits))
    if not hunks:
        return "<span foreground='#8a8076' style='italic'>" + esc({"new": "A new file.", "gone": "Taken away."}.get(
            page["how"], "Changed (not words: nothing to show).")) + "</span>"
    return "\n<span foreground='#b0a596'>…</span>\n".join(hunks)


def draw_paper(cr, page, x, y, w, h, alpha=1.0):
    """One page of the stack: the file's name, and its changes marked."""
    rounded(cr, x, y, w, h, 6)
    cr.set_source_rgba(*PAPER, alpha)
    cr.fill()
    if alpha < 0.05:
        return
    cr.push_group()
    draw_text(cr, page["file"], x + 14, y + 12, 11, INK, centre=False, bold=True)
    how = {"changed": "changed", "new": "new", "gone": "taken away"}.get(page["how"], page["how"])
    draw_text(cr, how, x + w - 14 - 7 * len(how), y + 14, 8, (0.55, 0.50, 0.44), centre=False)
    layout = PangoCairo.create_layout(cr)
    layout.set_font_description(Pango.FontDescription("Serif 10.5"))
    layout.set_width(int((w - 28) * Pango.SCALE))
    layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    layout.set_height(-7)
    layout.set_ellipsize(Pango.EllipsizeMode.END)
    layout.set_markup(marked(page), -1)
    cr.move_to(x + 14, y + 38)
    PangoCairo.show_layout(cr, layout)
    cr.pop_group_to_source()
    cr.paint_with_alpha(alpha)


def draw_stack(cr, cast, card):
    """Its job's files as a stack of pages it hands over: flip through, keep or put back each one."""
    x, y, w, h = card
    world = cast.world
    pages = world["pages"]
    left = cast.world_left()
    pill(cr, x, y, w, h, PANE, 0.97)
    draw_text(cr, world["text"][:52], x + 16, y + 12, 10, (1, 1, 1), centre=False, bold=True)
    kept = sum(1 for p in pages if p["state"] == "kept")
    tossed = sum(1 for p in pages if p["state"] == "tossed")
    tally = (f"{len(left)} of {len(pages)} to look at" if len(pages) > 1 else "") if left else \
        ", ".join(bit for bit in (f"kept {kept}" if kept else "", f"put {tossed} back" if tossed else "") if bit)
    draw_text(cr, tally, x + w - 16 - 6.2 * len(tally), y + 14, 9, (0.72, 0.76, 0.84), centre=False)
    px, py, pw, ph = x + 16, y + 40, w - 32, h - 92
    for n in range(min(2, max(0, len(left) - 1)), 0, -1):   # (the pages under it, peeking out)
        rounded(cr, px + 4 * n, py - 4 * n, pw, ph, 6)
        cr.set_source_rgba(*PAPER, 0.35 + 0.15 * (2 - n))
        cr.fill()
    page = cast.world_page()
    if page is not None:
        draw_paper(cr, page, px, py, pw, ph)
    else:
        rounded(cr, px, py, pw, ph, 6)
        cr.set_source_rgba(1, 1, 1, 0.06)
        cr.fill()
        said = ("Nothing else was touched." if not tossed else "Put back as they were; the rest as I left them." if kept
                else "Put back as it was." if tossed == 1 else "Put back as they were.")
        draw_text(cr, said, px + pw / 2, py + ph / 2 - 8, 10, (0.80, 0.83, 0.90))
    flipped = world.get("flipped")
    if flipped and cast.t - flipped[2] < 0.6:   # (the last page decided: onto the kept pile, or down to the floor)
        gone, answer, since = flipped
        k = (cast.t - since) / 0.6
        cr.save()
        if answer == "keep":
            cr.translate(px + pw / 2 + k * (pw * 0.7), py + ph / 2 - k * 18)
            cr.rotate(k * 0.25)
        else:
            cr.translate(px + pw / 2 - k * 30, py + ph / 2 + k * k * 260)
            cr.rotate(-k * 0.5)
        draw_paper(cr, gone, -pw / 2, -ph / 2, pw, ph, alpha=1 - k)
        cr.restore()
    for answer, label, bx, by, bw, bh in cast.world_buttons():
        dark = answer in ("toss", "forward", "prev", "next")   # (keeping is the usual answer: the bright one)
        pill(cr, bx, by, bw, bh, INK if dark else SURFACE, shadow=False)
        draw_text(cr, label, bx + bw / 2, by + (3 if answer in ("prev", "next") else 6), 13 if answer in ("prev", "next") else 10,
                  (1, 1, 1) if dark else INK, bold=not dark)


def draw_world(cr, cast):
    """Files one of its jobs changed: which, in the Fox's words, and a press to put them back."""
    card = cast.world_card()
    if not card:
        return
    if cast.world.get("pages"):
        draw_stack(cr, cast, card)
        return
    x, y, w, h = card
    world = cast.world
    pill(cr, x, y, w, h, PANE, 0.96)
    cr.save()   # (a little stack of pages: the files)
    cr.translate(x + 16, y + 14)
    for i in range(3):
        rounded(cr, i * 3, 6 - i * 3, 22, 28, 3)
        cr.set_source_rgba(1, 1, 1, 0.25 + 0.3 * i)
        cr.fill()
    cr.restore()
    draw_text(cr, world["text"][:44], x + 56, y + 12, 10, (1, 1, 1), centre=False, bold=True)
    under = "nothing else was touched" if world["back"] else "what was there before is kept"
    draw_text(cr, under, x + 56, y + 30, 9, (0.72, 0.76, 0.84), centre=False)
    for answer, label, bx, by, bw, bh in cast.world_buttons():
        pill(cr, bx, by, bw, bh, SURFACE if answer != "keep" else INK, shadow=False)
        draw_text(cr, label, bx + bw / 2, by + 5, 10, INK if answer != "keep" else (1, 1, 1), bold=answer != "keep")


def draw_snapshot(cr, cast):
    """A look at the screen was just taken: the screen blinks like a shutter, and a small card
    shows the picture, who took it, and a cross for "not that one"."""
    card = cast.snapshot_card()
    if not card:
        return
    snap = cast.snap
    since = cast.t - snap["taken"]
    if since < 0.28:   # the shutter
        cr.set_source_rgba(1, 1, 1, 0.55 * (1 - since / 0.28))
        cr.rectangle(0, 0, *cast.size)
        cr.fill()
    x, y, w, h = card
    pill(cr, x, y, w, h, PANE, 0.96)
    if snap["thumb"] not in _SNAPS:
        try:
            _SNAPS.clear()
            _SNAPS[snap["thumb"]] = cairo.ImageSurface.create_from_png(snap["thumb"])
        except Exception:
            _SNAPS[snap["thumb"]] = None
    picture = _SNAPS.get(snap["thumb"])
    if picture is not None and snap["state"] != "gone":
        scale = min(92 / picture.get_width(), 56 / picture.get_height())
        cr.save()
        cr.translate(x + 14, y + (h - picture.get_height() * scale) / 2)
        rounded(cr, 0, 0, picture.get_width() * scale, picture.get_height() * scale, 6)
        cr.clip()
        cr.scale(scale, scale)
        cr.set_source_surface(picture, 0, 0)
        cr.paint()
        cr.restore()
    who = snap["by"] or "Someone"
    left = max(0, snap["send_at"] - cast.t)
    top, under = {"gone": ("Thrown away", "nothing was kept"),
                  "sent": (f"{who} looked", "press \u2715 to forget it")}.get(
        snap["state"], (f"{who} is looking", f"\u2715 within {math.ceil(left)}s: unseen"))
    draw_text(cr, top, x + 116, y + 22, 10, (1, 1, 1), centre=False, bold=True)
    draw_text(cr, under, x + 116, y + 44, 9, (0.72, 0.76, 0.84), centre=False)
    if snap["state"] != "gone":
        cx, cy = x + w - 20, y + 20
        cr.arc(cx, cy, 10, 0, 2 * math.pi)
        cr.set_source_rgba(1, 1, 1, 0.16)
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 0.95)
        cr.set_line_width(1.7)
        for a, b in ((-3.5, 3.5), (3.5, -3.5)):
            cr.move_to(cx - 3.5, cy + a)
            cr.line_to(cx + 3.5, cy + b)
            cr.stroke()


def draw_talk_button(cr, cast):
    """A little dark disc over the character you just patted: click it to say something."""
    button = cast.talk_button()
    if not button:
        return
    _who, x, y, size = button
    pill(cr, x, y, size, size - 8, PANE, 0.94)
    cr.set_source_rgb(1, 1, 1)
    for i in range(3):
        cr.arc(x + size / 2 - 8 + i * 8, y + (size - 8) / 2, 2.2, 0, 2 * math.pi)
        cr.fill()


def draw_prop(cr, prop):
    ball = prop.kind == "ball"
    art, colours, size = (BALL, BALL_COLOURS, 4) if ball else (STRAWBERRY, STRAWBERRY_COLOURS, 3)
    left, top = round(prop.x - len(art[0]) * size / 2), round(prop.y - 7 * size)
    for row, line in enumerate(art):
        for col, ch in enumerate(line):
            if ch != ".":
                cr.set_source_rgb(*colours[ch])
                cr.rectangle(left + col * size, top + row * size, size, size)
                cr.fill()


def body_box(actor):
    """Roughly where a character's body is drawn: (left, top, right, bottom)."""
    half = actor.height * 0.62
    return actor.x - half, actor.y - actor.height - 6, actor.x + half, actor.y + 4


def in_the_way(cast):
    """What a bubble must never cover: the characters, what they have ringed, and their cursor
    (with its name). As (left, top, right, bottom)."""
    boxes = [body_box(a) for a in cast.actors.values() if not getattr(a, "hiding", False)]
    for mark in getattr(cast, "marks", {}).values():
        if mark["kind"] == "glow":
            continue   # (a whole window, glowing: a bubble may go over its edge)
        x, y, w, h = mark["rect"]
        boxes.append((x - 10, y - 10, x + w + 10, y + h + 10))
    pilot = getattr(cast, "pilot", None)
    if pilot:
        x, y = pilot["to"]
        boxes.append((x - 14, y - 14, x + 110, y + 48))
    return boxes


def clear_of_bodies(box, cast):
    """What is said never covers whoever is saying it, or anyone else, or what it is pointing at:
    a bubble that would is moved to the nearest place clear of all of them (over a head, beside
    it, above or below the ringed thing), and stays where it was only if there is none."""
    width, height = cast.size if getattr(cast, "size", None) else (1280, 800)
    way = in_the_way(cast)

    def hits(x, y):
        return [b for b in way if x < b[2] and b[0] < x + box["w"] and y < b[3] and b[1] < y + box["h"]]
    if not hits(box["x"], box["y"]):
        return
    gap = 14
    spots = []
    for b in way:
        cx = max(8, min(width - box["w"] - 8, (b[0] + b[2]) / 2 - box["w"] / 2))
        spots += [(cx, b[1] - box["h"] - gap, True), (b[2] + gap, max(8, b[1]), False), (b[0] - gap - box["w"], max(8, b[1]), False),
                  (cx, b[3] + gap, False)]
    fits = [(x, y, up) for x, y, up in spots if 8 <= x <= width - box["w"] - 8 and 8 <= y <= height - box["h"] - 8 and not hits(x, y)]
    if not fits:
        return
    x, y, up = min(fits, key=lambda s: abs(s[0] - box["x"]) + abs(s[1] - box["y"]))   # (the nearest: it stays by whoever said it)
    box.update(x=x, y=y, above=up, left=False, tailless=not up)


def seen_of(cast, window_id):
    """The part of a window not behind the windows stacked above it: a cairo Region, or None."""
    ids = [int(w["id"]) for w in cast.windows]
    if window_id not in ids:
        return None
    at = ids.index(window_id)
    w = cast.windows[at]
    region = cairo.Region(cairo.RectangleInt(int(w["x"]), int(w["y"]), int(w["w"]), int(w["h"])))
    for above in cast.windows[at + 1:]:
        region.subtract(cairo.RectangleInt(int(above["x"]), int(above["y"]), int(above["w"]), int(above["h"])))
    return region


def clip_to(cr, region):
    cr.save()
    for i in range(region.num_rectangles()):
        r = region.get_rectangle(i)
        cr.rectangle(r.x, r.y, r.width, r.height)
    cr.clip()


_GRAIN = {}


def grain(size=96, seed=7):
    """A tile of frosted glass's grain: specks of light and shade, to repeat across a window."""
    if size not in _GRAIN:
        rng = random.Random(seed)
        tile = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        tc = cairo.Context(tile)
        for _ in range(size * size // 5):
            light = rng.random() < 0.6
            tc.set_source_rgba(1, 1, 1, rng.uniform(0.15, 0.45)) if light else tc.set_source_rgba(0.55, 0.6, 0.68, rng.uniform(0.08, 0.2))
            tc.rectangle(rng.randrange(size), rng.randrange(size), 1, 1)
            tc.fill()
        _GRAIN[size] = tile
    return _GRAIN[size]


_DUST = {}


def dust_on(window_id, w, h, level):
    """The dust on a window that has not been touched for a while, drawn once for each look of
    it: a film of it, thicker along the top, where it settles; specks; a hair or two of fluff."""
    key = (window_id, int(w), int(h), round(level * 20))
    if key not in _DUST:
        if len(_DUST) > 40:
            _DUST.clear()
        rng = random.Random(window_id)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, int(w)), max(1, int(h)))
        dc = cairo.Context(surface)
        level = key[3] / 20
        dc.set_source_rgba(0.62, 0.58, 0.50, 0.07 * level)
        dc.paint()
        top = cairo.LinearGradient(0, 0, 0, min(h, 90))
        top.add_color_stop_rgba(0, 0.58, 0.54, 0.46, 0.30 * level)
        top.add_color_stop_rgba(1, 0.58, 0.54, 0.46, 0.0)
        dc.set_source(top)
        dc.rectangle(0, 0, w, min(h, 90))
        dc.fill()
        specks = int(min(900, w * h / 900) * level)
        for _ in range(specks):
            x, y = rng.uniform(0, w), h * rng.random() ** 2.6   # (most of it near the top)
            size = rng.choice((1, 1, 1.5, 2, 2, 3))
            shade = rng.uniform(0.32, 0.5)
            dc.set_source_rgba(shade, shade * 0.95, shade * 0.85, rng.uniform(0.35, 0.75))
            dc.rectangle(x, y, size, size)
            dc.fill()
        for _ in range(int(level * 4)):   # fluff
            x, y = rng.uniform(20, max(21, w - 20)), rng.uniform(2, min(h, 40))
            dc.set_source_rgba(0.45, 0.43, 0.40, 0.5)
            dc.set_line_width(0.8)
            dc.move_to(x, y)
            dc.curve_to(x + rng.uniform(-9, 9), y + rng.uniform(-6, 6), x + rng.uniform(-9, 9), y + rng.uniform(-6, 6),
                        x + rng.uniform(-14, 14), y + rng.uniform(-4, 8))
            dc.stroke()
        _DUST[key] = surface
    return _DUST[key]


def draw_firelight(cr, cast):
    """At night the little fire lights the room a little: a warm pool on the floor round the hearth that flickers
    with the flames and falls on the Fox when it is near (drawn over it), never on a window."""
    box = cast.hearth_box()
    if not box or cast.hidden or not cast.meteor_night():
        return
    x, y, w, h = box
    _paper, flare = cast.burn_flight()
    flare = max(flare, 0.7 * cast.stoke_flare())
    t = cast.t
    burning = (cast.fuel - fireside.EMBERS) / (1 - fireside.EMBERS)   # (embers throw less light)
    alpha = ((0.45 + 0.55 * burning) * 0.19 + 0.035 * math.sin(t * 2.3) + 0.022 * math.sin(t * 5.7 + 1.3)
             + 0.014 * math.sin(t * 11.1) + 0.12 * flare)
    bare = cairo.Region(cairo.RectangleInt(0, 0, int(cast.size[0]), int(cast.size[1])))
    for win in cast.windows:
        bare.subtract(cairo.RectangleInt(int(win["x"]), int(win["y"]), int(win["w"]), int(win["h"])))
    clip_to(cr, bare)
    cr.translate(x + w / 2, y + h - 10)
    cr.scale(1.0, 0.5)   # (a pool of light along the floor, wider than it is tall)
    reach = 340 + 40 * flare
    pool = cairo.RadialGradient(0, 0, 10, 0, 0, reach)
    pool.add_color_stop_rgba(0, 1.0, 0.58, 0.22, alpha)
    pool.add_color_stop_rgba(0.45, 1.0, 0.55, 0.20, alpha * 0.45)
    pool.add_color_stop_rgba(1, 1.0, 0.50, 0.18, 0)
    cr.set_source(pool)
    cr.arc(0, 0, reach, 0, 2 * math.pi)
    cr.fill()
    cr.restore()


def draw_dream(cr, cast):
    """What the sleeping Fox dreams of (shell/dream.py): three little squares rising off it, one after another,
    then a soft bubble with a word in it, drifting up a little as it fades."""
    d = cast.dream
    actor = cast.actors.get(d["who"]) if d else None
    if actor is None:
        return
    age, left = cast.t - d["t0"], d["ends"] - cast.t
    fade = max(0.0, min(1.0, age / 1.0, left / 1.2))
    if fade <= 0:
        return
    rise = -10.0 * age / dream.LASTS
    side = -(actor.facing or 1)   # (up over its back: its z's rise ahead of it)
    hx, hy = actor.x + side * 6, actor.y - actor.height * 0.6 + rise
    for n, (dx, dy, size) in enumerate(((10, -10, 3), (18, -22, 4), (28, -36, 6))):
        a = fade * max(0.0, min(1.0, (age - n * 0.3) / 0.3))
        if a > 0:
            cr.set_source_rgba(1.0, 0.98, 0.93, 0.9 * a)
            cr.rectangle(round(hx + side * dx - size / 2), round(hy + dy - size / 2), size, size)
            cr.fill()
    a = fade * max(0.0, min(1.0, (age - 0.9) / 0.5))
    if a <= 0:
        return
    layout = PangoCairo.create_layout(cr)
    layout.set_font_description(Pango.FontDescription("DejaVu Serif Italic 11"))
    layout.set_text(d["word"], -1)
    _, ext = layout.get_pixel_extents()
    w, h = ext.width + 22, ext.height + 12
    cx, cy = hx + side * (34 + w / 2 - 20), hy - 52 - h / 2
    x = max(8.0, min(cast.size[0] - w - 8, cx - w / 2))
    y = max(8.0, cy - h / 2)
    cr.push_group()
    rounded(cr, x, y, w, h, h / 2)
    cr.set_source_rgba(1.0, 0.98, 0.93, 0.94)
    cr.fill_preserve()
    cr.set_source_rgba(0.45, 0.38, 0.30, 0.35)
    cr.set_line_width(1)
    cr.stroke()
    cr.set_source_rgb(0.30, 0.24, 0.18)
    cr.move_to(x + 11 - ext.x, y + 6 - ext.y)
    PangoCairo.show_layout(cr, layout)
    cr.pop_group_to_source()
    cr.paint_with_alpha(a)


def draw_meteor(cr, cast):
    """A shooting star over the bare night sky (shell/meteor.py): dots on the sky's own grid, a bright head and
    a tail that fades behind it, then away. Never over a window."""
    m = cast.meteor
    if m is None:
        return
    (x0, y0), (x1, y1) = m["from"], m["to"]
    head, fade = cast.meteor_head(), 1.0
    if head is None:   # (over: its tail fades where it went out)
        head, fade = (x1, y1), max(0.0, 1 - (cast.t - m["t0"] - meteor.FLIGHT) / meteor.TRAIL)
    length = math.hypot(x1 - x0, y1 - y0) or 1.0
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    tail = min(math.hypot(head[0] - x0, head[1] - y0), 160.0)
    sky = cairo.Region(cairo.RectangleInt(0, 0, int(cast.size[0]), int(cast.size[1])))
    for w in cast.windows:
        sky.subtract(cairo.RectangleInt(int(w["x"]), int(w["y"]), int(w["w"]), int(w["h"])))
    clip_to(cr, sky)
    lit = {}
    for d in range(0, int(tail) + 1, 2):
        dot = (round((head[0] - ux * d) / 4) * 4, round((head[1] - uy * d) / 4) * 4)
        lit.setdefault(dot, fade * 0.9 * (1 - d / max(tail, 1.0)) ** 1.6)
    for (dx, dy), a in lit.items():
        cr.set_source_rgba(0.80, 0.87, 1.0, a)
        cr.rectangle(dx, dy, 4, 4)
        cr.fill()
    if fade >= 1.0:   # (its head: white, with a dot of glow either side)
        hx, hy = round(head[0] / 4) * 4, round(head[1] / 4) * 4
        cr.set_source_rgba(0.85, 0.90, 1.0, 0.35)
        for ox, oy in ((-4, 0), (4, 0), (0, -4), (0, 4)):
            cr.rectangle(hx + ox, hy + oy, 4, 4)
        cr.fill()
        cr.set_source_rgb(1, 1, 0.96)
        cr.rectangle(hx, hy, 4, 4)
        cr.fill()
    cr.restore()


# A petal's or a leaf's two shapes as it rocks (X: its colour, o: its darker edge, *: a glint), on the sky's 4-px grid.
DRIFT_SHAPES = {
    "petal": ((".X*.", "XXXo", "XXo.", ".o.."), (".*X.", "oXXX", ".oXX", "..o.")),
    "leaf": (("...Xo", "..XXo", ".XXo.", "XXo..", "o...."), ("oX...", "oXX..", ".oXX.", "..oXX", "....o")),
}
DRIFT_COLOURS = {"petal": ((0.97, 0.66, 0.78), (0.82, 0.42, 0.58), (1.0, 0.93, 0.96)),
                 "leaf": ((0.91, 0.52, 0.16), (0.60, 0.28, 0.10), (0.98, 0.74, 0.30))}


def draw_drift(cr, cast):
    """The season (shell/season.py): a petal or a leaf drifting down the bare sky to the floor, and fireflies
    over the floor on a summer's dusk. Never over a window."""
    spot, lights = cast.drift_at(), cast.firefly_lights()
    if spot is None and not lights:
        return
    sky = cairo.Region(cairo.RectangleInt(0, 0, int(cast.size[0]), int(cast.size[1])))
    for w in cast.windows:
        sky.subtract(cairo.RectangleInt(int(w["x"]), int(w["y"]), int(w["w"]), int(w["h"])))
    clip_to(cr, sky)
    if spot is not None:
        d = cast.drift
        alpha = cast.drift_alpha()
        resting = d["landed"] is not None
        frame = 0 if resting else int((cast.t - d["t0"]) * 1.3 / math.pi + d["seed"]) % 2
        shape = DRIFT_SHAPES[d["kind"]][frame]
        colours = dict(zip("Xo*", DRIFT_COLOURS[d["kind"]]))
        px = 4
        x0 = round(spot[0] / px) * px - len(shape[0]) * px // 2
        y0 = round(spot[1] / px) * px - len(shape) * px
        for r, row in enumerate(shape):
            for c, ch in enumerate(row):
                if ch == ".":
                    continue
                cr.set_source_rgba(*colours[ch], alpha)
                cr.rectangle(x0 + c * px, y0 + r * px, px, px)
                cr.fill()
    for x, y, glow in lights:
        if glow <= 0.02:
            continue
        halo = cairo.RadialGradient(x, y, 0, x, y, 12)
        halo.add_color_stop_rgba(0, 0.90, 1.0, 0.45, 0.35 * glow)
        halo.add_color_stop_rgba(1, 0.90, 1.0, 0.45, 0)
        cr.set_source(halo)
        cr.arc(x, y, 12, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(0.94, 1.0, 0.62, glow)
        cr.rectangle(round(x) - 1.5, round(y) - 1.5, 3, 3)
        cr.fill()
    cr.restore()


def draw_room(cr, cast):
    """The room's mood on the windows: frosted glass over all but the one they are deep in, and
    dust on the ones not touched for a while (chard/mood.py)."""
    shown = cast.mood_shown
    if shown["frost"] > 0 and shown["deep"] is not None and len(cast.windows) > 1:
        a = shown["frost"] * shown["frost"] * (3 - 2 * shown["frost"])
        for w in cast.windows:
            if int(w["id"]) == shown["deep"] or int(w["id"]) in cast.mood["clear"]:
                continue   # (the one they are deep in, and what they glance at as part of it)
            region = seen_of(cast, int(w["id"]))
            if region is None or region.is_empty():
                continue
            clip_to(cr, region)
            cr.set_source_rgba(0.93, 0.945, 0.965, 0.74 * a)   # (what is under it shows, as through frosted glass)
            cr.paint()
            pattern = cairo.SurfacePattern(grain())
            pattern.set_extend(cairo.EXTEND_REPEAT)
            cr.set_source(pattern)
            cr.paint_with_alpha(a)
            cr.restore()
    for window_id, level in cast.mood["dust"].items():
        if level <= 0 or (shown["frost"] > 0.5 and window_id != shown["deep"]):
            continue   # (under frost, dust does not show)
        w = next((w for w in cast.windows if int(w["id"]) == window_id), None)
        region = seen_of(cast, window_id) if w is not None else None
        if region is None or region.is_empty():
            continue
        clip_to(cr, region)
        cr.set_source_surface(dust_on(window_id, w["w"], w["h"], level), w["x"], w["y"])
        cr.paint()
        cr.restore()


def draw_warmth(cr, cast):
    """Toward midnight, the whole screen warm and a little dim, like a lamp turned down."""
    warm = cast.mood_shown["warm"]
    if warm <= 0.005:
        return
    cr.set_source_rgba(0.30, 0.15, 0.02, 0.30 * warm)
    cr.paint()
    cr.set_source_rgba(1.0, 0.58, 0.18, 0.10 * warm)
    cr.paint()


def clip_behind(cr, cast, actor) -> bool:
    """Standing on a window, a body is as deep as that window: what of it is behind the windows
    stacked above is not drawn, so the window really is in front. True if it clipped (and saved
    the context, for the caller to restore)."""
    cover = cast.occluders(actor)
    if not cover:
        return False
    region = cairo.Region(cairo.RectangleInt(0, 0, int(cast.size[0]), int(cast.size[1])))
    for x, y, w, h in cover:
        region.subtract(cairo.RectangleInt(int(x), int(y), int(w), int(h)))
    cr.save()
    for i in range(region.num_rectangles()):
        r = region.get_rectangle(i)
        cr.rectangle(r.x, r.y, r.width, r.height)
    cr.clip()   # (nothing left: an empty clip, and nothing of it is drawn)
    return True


def draw_cast(cr, cast):
    """Bodies first, then speech, with bubbles that would overlap stacked upward."""
    if cast.offstage:
        return  # a film has the whole screen
    if cast.night:
        draw_night(cr, cast)  # the characters sleep on in front of it
    else:
        draw_room(cr, cast)   # (frost and dust are on the windows: under everything the shell draws)
        draw_meteor(cr, cast)
        for actor in ([] if cast.hidden else cast.actors.values()):
            if getattr(actor, "hiding", False):
                actor.draw(cr)  # before the dock, so the dock is in front of it
        draw_desktop(cr, cast)
    if cast.hidden:  # shooed: nobody home for now, but the desktop still works
        flying = cast.visitor() if not cast.offstage else None
        if flying:   # ...except whoever is flying past to look in
            flying[0].draw(cr)
            if flying[0].bubble:
                flying[0].draw_bubble(cr, flying[0].bubble_box(cr))
        draw_snapshot(cr, cast)
        draw_warmth(cr, cast)
        if cast.panel:
            draw_panel(cr, cast)
        if cast.asking:
            draw_question(cr, cast)
        return
    draw_yarn(cr, cast)
    draw_gift(cr, cast)
    draw_hearth(cr, cast)
    if not cast.night:
        draw_drift(cr, cast)   # (after the hearth: a petal may settle on its stones)
    for prop in cast.props.values():
        draw_prop(cr, prop)
    for actor in cast.actors.values():
        if cast.night or not getattr(actor, "hiding", False):
            behind = not cast.night and clip_behind(cr, cast, actor)
            actor.draw(cr)
            if behind:
                cr.restore()
    draw_tape(cr, cast)
    draw_firelight(cr, cast)
    draw_dream(cr, cast)
    for actor in cast.actors.values():
        behind = not cast.night and clip_behind(cr, cast, actor)
        actor.draw_emotes(cr)
        if behind:
            cr.restore()
    placed = []
    for actor in cast.actors.values():
        if not actor.bubble:
            continue
        box = actor.bubble_box(cr)
        if len(actor.bubble[0]) > 110 and cast.windows:
            # A long reply goes where it covers least of what they are working in: over its
            # own head by default, or down either side of the screen if there is more room there.
            def covered(x, y):
                return sum(max(0, min(x + box["w"], w["x"] + w["w"]) - max(x, w["x"])) *
                           max(0, min(y + box["h"], w["y"] + w["h"]) - max(y, w["y"])) for w in cast.windows)
            low = cast.size[1] - cast.strip - box["h"] - 14
            right = cast.size[0] - box["w"] - 10
            # (Where it must cover something, the lower right is the kindest: what people read
            # and write starts at the top left. Over its own head counts as a quarter worse.)
            spots = [(box["x"], box["y"], True, 1.25), (right, max(8, low), False, 1.0)]
            x, y, own, _ = min(spots, key=lambda s: (round(covered(s[0], s[1]) * s[3] / 2000), not s[2]))
            if not own:
                box.update(x=x, y=y, above=False, left=x > actor.x, tailless=True)
        for other in placed:
            overlap_x = box["x"] < other["x"] + other["w"] and other["x"] < box["x"] + box["w"]
            overlap_y = box["y"] < other["y"] + other["h"] and other["y"] < box["y"] + box["h"]
            if overlap_x and overlap_y:
                box["y"] = max(8, other["y"] - box["h"] - 16)
        clear_of_bodies(box, cast)
        placed.append(box)
        actor.draw_bubble(cr, box)
    cast.bubbles = [(actor, box["x"], box["y"], box["w"], box["h"]) for actor, box in
                    zip([a for a in cast.actors.values() if a.bubble], placed)]
    draw_margin(cr, cast)
    draw_gaze(cr, cast)
    draw_marks(cr, cast)
    draw_tags(cr, cast)
    draw_takein(cr, cast)
    draw_post(cr, cast)
    draw_den(cr, cast)
    draw_holding(cr, cast)
    draw_pilot(cr, cast)
    draw_stop(cr, cast)
    draw_pilot_ask(cr, cast)
    draw_snapshot(cr, cast)
    draw_world(cr, cast)
    draw_talk_button(cr, cast)
    draw_warmth(cr, cast)
    for phrase, x, y, w, h in cast.phrase_buttons():
        pill(cr, x, y, w, h, SURFACE)
        draw_text(cr, phrase, x + w / 2, y + 10, 12, INK)
    if cast.panel:
        draw_panel(cr, cast)
    if cast.asking:
        draw_question(cr, cast)


class StageServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path, cast):
        if os.path.exists(path):
            os.unlink(path)
        self.cast = cast
        super().__init__(path, StageHandler)


class StageHandler(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            done, result = threading.Event(), {}
            try:
                cmd = json.loads(line)
                GLib.idle_add(self.server.cast.apply, cmd, done, result)
                if not done.wait(60):
                    result["error"] = "timed out"
            except ValueError as e:
                result["error"] = f"bad JSON: {e}"
            reply = {"ok": "error" not in result, **result}
            self.wfile.write((json.dumps(reply) + "\n").encode())
            self.wfile.flush()


def hear_windows(cast):
    """The body's own ears on the compositor: sway says the moment a window opens, closes, comes
    to the front or changes its title, and the cast's reflexes have it before the next frame. No
    thinking is in the way (the daemon hears of it too, later, and decides what to make of it)."""
    import socket
    import struct
    from cast import reflex_window
    path = os.environ.get("SWAYSOCK")
    if not path:
        return
    while True:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.connect(path)
                ask = b'["window"]'
                s.sendall(b"i3-ipc" + struct.pack("=II", len(ask), 2) + ask)   # 2: subscribe
                stream = s.makefile("rb")
                while True:
                    head = stream.read(14)
                    if len(head) < 14:
                        break
                    length, kind = struct.unpack("=II", head[6:])
                    body = json.loads(stream.read(length) or b"{}")
                    if kind == 0x80000003 and body.get("change") in ("new", "close", "focus", "title", "urgent", "floating", "move"):
                        heard = (body["change"], reflex_window(body.get("container") or {}))
                        if os.environ.get("CHARACTEROS_SHOW_PACE"):
                            print(f"reflex: heard {heard[0]} at {time.perf_counter():.4f}", flush=True)

                        def feel(h=heard):
                            cast.reflex(*h)
                            if os.environ.get("CHARACTEROS_SHOW_PACE"):
                                print(f"reflex: felt {h[0]} at {time.perf_counter():.4f}", flush=True)
                            return False
                        GLib.idle_add(feel, priority=GLib.PRIORITY_HIGH)
        except (OSError, ValueError):
            pass
        time.sleep(2)   # (sway restarting, or not up yet)


SAGGING = set()


def sag(window_id, px):
    """The window something landed on gives under it and springs back: down, a little past
    level on the way up, and still."""
    if window_id in SAGGING:
        return
    SAGGING.add(window_id)
    try:
        down = [max(1, round(px * 0.6)), px - max(1, round(px * 0.6))]
        for move in [("down", d) for d in down if d] + [("up", px), ("up", 1), ("down", 1)]:
            subprocess.run(["swaymsg", "-q", f"[con_id={window_id}] move {move[0]} {move[1]} px"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
            time.sleep(0.045)
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        SAGGING.discard(window_id)


def socket_path():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "characteros-stage.sock")


def on_activate(app):
    global SPEAKER
    SPEAKER = Speaker()
    cast = Cast(Puppet, make_prop=Body)
    cast.speaker = SPEAKER
    win = Gtk.ApplicationWindow(application=app)
    LayerShell.init_for_window(win)
    LayerShell.set_namespace(win, "characteros")
    LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
    for edge in (LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT, LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM):
        LayerShell.set_anchor(win, edge, True)
    LayerShell.set_exclusive_zone(win, -1)
    LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)

    css = Gtk.CssProvider()
    css.load_from_string("window { background: transparent; } "
                         "entry { border-radius: 999px; padding: 8px 18px; min-height: 26px; background: #ffffff; color: #121418; "
                         "border: none; box-shadow: 0 3px 14px rgba(0,0,0,0.28); font-family: Inter, 'DejaVu Sans'; font-size: 14px; } "
                         "entry:focus-within { outline: 2px solid rgba(64,110,217,0.55); outline-offset: 1px; }")
    Gtk.StyleContext.add_provider_for_display(
        win.get_display(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    area = Gtk.DrawingArea()
    area.set_draw_func(lambda _a, cr, _w, _h: draw_cast(cr, cast))
    # A box to type in sits over the drawing, hidden until the user wants to say something.
    layers = Gtk.Overlay()
    layers.set_child(area)
    entry = Gtk.Entry()
    entry.set_max_length(600)   # room for a thought, not only a word
    entry.set_placeholder_text("Say something…")
    entry.set_halign(Gtk.Align.START)
    entry.set_valign(Gtk.Align.START)
    entry.set_visible(False)
    layers.add_overlay(entry)
    win.set_child(layers)
    talking_to = [None]

    def close_entry():
        entry.set_visible(False)
        entry.set_text("")
        talking_to[0] = None
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.NONE)

    def on_entry_activate(_entry):
        who, text = talking_to[0], entry.get_text()
        close_entry()
        cast.say_to(who, text)

    def on_entry_key(_controller, keyval, _code, _state):
        if keyval == 0xff1b:  # Escape
            who = talking_to[0]
            close_entry()
            cast.typing_off(who)
            return True
        return False

    entry.connect("activate", on_entry_activate)
    entry.connect("changed", lambda e: talking_to[0] is not None and cast.drafting(talking_to[0], e.get_text()))
    keys = Gtk.EventControllerKey()
    keys.connect("key-pressed", on_entry_key)
    entry.add_controller(keys)

    def follow_typing():
        """Open the box when the user asked to talk; close it if that was called off."""
        if cast.typing and talking_to[0] is None:
            box = cast.typing_box()
            if box is None:
                cast.typing = None
                return
            talking_to[0] = cast.typing
            entry.set_placeholder_text("A note for the recording: what should be different here?" if cast.typing == NOTE
                                       else "Say something to them, or what you are meant to be doing" if cast.typing == GOAL
                                       else cast.prompt or "Say something\u2026")
            entry.set_margin_start(int(box[0]))
            entry.set_margin_top(int(box[1]))
            entry.set_size_request(box[2], -1)
            LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)  # typing goes here at once, no click needed
            entry.set_visible(True)
            entry.grab_focus()
        elif not cast.typing and talking_to[0] is not None:
            close_entry()

    server = []

    def on_resize(_area, w, h):
        cast.resize(w, h)
        if not server:  # the socket appearing means "ready for commands"
            server.append(StageServer(socket_path(), cast))
            threading.Thread(target=server[0].serve_forever, daemon=True).start()
            threading.Thread(target=hear_windows, args=(cast,), daemon=True).start()

    area.connect("resize", on_resize)

    # Everything is click-through except the characters themselves.
    last_region = [None]

    def update_region(*_):
        surface = win.get_surface()
        if surface is None:
            return
        if cast.night or cast.panel or (cast.asking and not cast.question_card()):  # a screen of its own: nothing under it can be reached
            boxes = ((0, 0, cast.size[0], cast.size[1]),)
            if boxes != last_region[0]:
                last_region[0] = boxes
                surface.set_input_region(cairo.Region(cairo.RectangleInt(*boxes[0])))
            return
        if cast.offstage:  # a film has the whole screen: every click is the film's
            if last_region[0] != ():
                last_region[0] = ()
                surface.set_input_region(cairo.Region())
            return
        boxes = [(int(x) - 3, int(y) - 3, size + 6, size + 6) for _w, x, y, size in cast.close_buttons()]
        if cast.dock:
            boxes.append((0, 0, cast.rail, cast.size[1]))
            goal = cast.goal_button()
            if goal:
                boxes.append(tuple(int(v) for v in goal))
            for _t, yx, yy, r in cast.yarn():   # (a ball of yarn can be pressed)
                boxes.append((int(yx - r - 6), int(yy - r - 6), int(2 * r + 12), int(2 * r + 12)))
            paper = cast.gift_box()
            if paper:   # (and what the Fox brought)
                boxes.append((int(paper[0] - 6), int(paper[1] - 6), int(paper[2] + 12), int(paper[3] + 12)))
            hearth = cast.hearth_box()
            if hearth:   # (and the fireplace)
                boxes.append((int(hearth[0] - 4), int(hearth[1] - 4), int(hearth[2] + 8), int(hearth[3] + 8)))
            tail = cast.tail_box()
            if tail:   # (and its tail, while there is a tape to scrub)
                boxes.append((int(tail[0] - 4), int(tail[1] - 4), int(tail[2] + 8), int(tail[3] + 8)))
        for actor in ([] if cast.hidden else [*cast.actors.values(), *cast.balls()]):
            half, tall = actor.grab_box()
            whole = cairo.Region(cairo.RectangleInt(int(actor.x - half), int(actor.y - tall), int(half * 2), int(tall + 4)))
            for x, y, w, h in cast.occluders(actor):   # (behind a window, the window keeps its clicks)
                whole.subtract(cairo.RectangleInt(int(x), int(y), int(w), int(h)))
            for i in range(whole.num_rectangles()):
                r = whole.get_rectangle(i)
                boxes.append((r.x, r.y, r.width, r.height))
        card = cast.snapshot_card()
        if card:
            boxes.append(tuple(int(v) for v in card))
        note = cast.margin_box() or ((lambda t: (t[0], t[1], t[2], t[2]))(cast.margin_tab()) if cast.margin_tab() else None)
        if note:   # (the note in the margin: pressed, it folds away; its tab opens it again)
            boxes.append(tuple(int(v) for v in note))
        for _answer, _label, bx, by, bw, bh in cast.verdict_buttons() + cast.world_buttons():
            boxes.append((int(bx), int(by), int(bw), int(bh)))
        for _actor, bx, by, bw, bh in getattr(cast, "bubbles", []):   # what is being said can be clicked away
            boxes.append((int(bx), int(by), int(bw), int(bh)))
        button = cast.talk_button()
        if button:
            boxes.append((int(button[1]), int(button[2]), button[3], button[3]))
        card = cast.question_card()
        if card:   # (a light question: its little card, and nothing else of the screen)
            boxes.append(tuple(int(v) for v in card))
        boxes += cast.input_boxes()   # (asking where the pointer is: the whole screen, for a blink)
        typing = cast.typing_box() if cast.typing else None
        if typing:  # while the box is open a click anywhere is about the conversation
            boxes = [(0, 0, cast.size[0], cast.size[1])]
        boxes = tuple(boxes)
        if boxes != last_region[0]:
            last_region[0] = boxes
            region = cairo.Region()
            for box in boxes:
                region.union(cairo.RectangleInt(*box))
            surface.set_input_region(region)

    def on_map(_win):
        update_region()
        win.get_surface().connect("layout", lambda *_: last_region.__setitem__(0, None))

    win.connect("map", on_map)

    # A press that moves is a grab (carry it, throw it). One that does not is a pet,
    # and two in quick succession ask for a happy hop.
    drag = Gtk.GestureDrag()
    press = {"actor": None, "grip": (0.0, 0.0), "grabbed": False, "last_click": (None, -9.0)}

    def on_drag_begin(_gesture, x, y):
        card = cast.question_card()
        if cast.asking and (card is None or (card[0] <= x <= card[0] + card[2] and card[1] <= y <= card[1] + card[3])):
            press.update(actor=None, grabbed=False, ui=None)
            cast.press_question(x, y)
            return
        if cast.typing:
            press.update(actor=None, grabbed=False, ui=None)
            cast.press_talk(x, y)
            return
        if cast.panel:
            press.update(actor=None, grabbed=False, ui=None)
            cast.press_panel(x, y)
            return
        if cast.night:
            press.update(actor=None, grabbed=False, ui=None)
            cast.press_night(x, y)
            return
        if cast.press_verdict(x, y) or cast.press_world(x, y) or cast.press_together(x, y) or cast.press_snapshot(x, y) \
                or cast.press_margin(x, y):
            press.update(actor=None, grabbed=False, ui=None)
            return
        if cast.scrub_begin(x, y):   # its tail, held: the desk scrubbed back through its last job as it is pulled
            press.update(actor=None, grabbed=False, ui=None, scrub=(x, y))
            return
        said = next((a for a, bx, by, bw, bh in getattr(cast, "bubbles", []) if bx <= x <= bx + bw and by <= y <= by + bh), None)
        if said is not None and cast.at(x, y) is None:
            said.bubble = None   # read it: a click puts it away
            press.update(actor=None, grabbed=False, ui=None)
            return
        actor = cast.at(x, y)
        press.update(actor=actor, grabbed=False, ui=None if actor is not None else cast.ui_at(x, y))
        if actor is not None:
            press["grip"] = (actor.x - x, actor.y - y)

    def on_drag_update(gesture, dx, dy):
        if press.get("scrub"):
            cast.scrub_move(press["scrub"][0] + dx, press["scrub"][1] + dy)
            return
        actor = press["actor"]
        if actor is None:
            return
        if not press["grabbed"]:
            if math.hypot(dx, dy) < CLICK_SLOP:
                return
            press["grabbed"] = True
            actor.grab()
        _ok, x0, y0 = gesture.get_start_point()
        actor.drag_to(x0 + dx + press["grip"][0], y0 + dy + press["grip"][1])

    def on_drag_end(*_):
        if press.get("scrub"):
            press["scrub"] = None
            cast.scrub_end()
            return
        actor, press["actor"] = press["actor"], None
        if actor is None:
            if press.get("ui"):  # a dock button or a window's close button
                cast.press_ui(press["ui"])
                press["ui"] = None
            return
        if press["grabbed"]:
            actor.release()
            return
        if actor in cast.balls():  # a tap on the ball bounces it
            actor.hop()
            return
        last_actor, last_time = press["last_click"]
        if last_actor is actor and actor.t - last_time < DOUBLE_CLICK:
            press["last_click"] = (None, -9.0)
            actor.hop()
            actor.events.append("hopped")
        else:
            press["last_click"] = (actor, actor.t)
            actor.events.append("petted")
            who = next((w for w, a in cast.actors.items() if a is actor), None)
            if who:
                cast.offer_talk(who)  # ...and for a moment you can say something to it

    # A right-click on a character tosses it a treat.
    treat = Gtk.GestureClick()
    treat.set_button(3)

    def on_right_click(_gesture, _n, x, y):
        if cast.at(x, y) is not None:
            cast.drop("treat", x + 120 * (1 if x < cast.size[0] / 2 else -1))

    treat.connect("pressed", on_right_click)
    area.add_controller(treat)

    # Wherever their pointer goes over anything of ours, the overlay feels it: that is how it
    # answers "where is the pointer?" and knows when a pointer has reached a spot it was led to.
    feel = Gtk.EventControllerMotion()
    feel.connect("enter", lambda _c, x, y: cast.saw_pointer(x, y))
    feel.connect("motion", lambda _c, x, y: cast.saw_pointer(x, y))
    win.add_controller(feel)

    drag.connect("drag-begin", on_drag_begin)
    drag.connect("drag-update", on_drag_update)
    drag.connect("drag-end", on_drag_end)
    area.add_controller(drag)

    # With a dock, windows should keep clear of it. An invisible strip along the bottom
    # reserves that space with the compositor; the dock itself is drawn on the overlay.
    shelf = []

    def reserve_dock_space():
        if cast.dock and not shelf:
            # (the rail down the left first, so the ground runs from the rail to the right edge)
            for name, edges, size, zone in (("rail", (LayerShell.Edge.LEFT, LayerShell.Edge.TOP, LayerShell.Edge.BOTTOM), (cast.rail, 1), cast.rail),
                                            ("ground", (LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT, LayerShell.Edge.BOTTOM), (1, cast.strip), cast.strip)):
                strip = Gtk.Window(application=app)
                LayerShell.init_for_window(strip)
                LayerShell.set_namespace(strip, "characteros-" + name)
                LayerShell.set_layer(strip, LayerShell.Layer.BOTTOM)
                for edge in edges:
                    LayerShell.set_anchor(strip, edge, True)
                strip.set_default_size(*size)
                LayerShell.set_exclusive_zone(strip, zone)
                strip.present()
                shelf.append(strip)

    frame = [0]

    def nudge_pointer():
        seat = os.environ.get("CHARACTEROS_PERSON_SEAT", "seat0")
        subprocess.Popen(f"swaymsg -q seat {seat} cursor move 1 0; swaymsg -q seat {seat} cursor move -1 0", shell=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    last = [time.monotonic()]
    pace = {"since": time.monotonic(), "drawn": 0}

    def tick(*_):
        # Called once for each frame the screen shows (not by a timer of our own, which drifts
        # against it), and moved on by the time that really passed: a late frame catches up
        # instead of everything slowing down, so a character being carried keeps up with the hand.
        now = time.monotonic()
        dt, last[0] = min(0.05, max(0.001, now - last[0])), now
        reserve_dock_space()
        follow_typing()
        if cast.seeking and not cast.seeking["nudged"] and cast.t - cast.seeking["t0"] > 0.06:
            # The whole screen is ours for a blink: a nudge of nothing makes the pointer say where it is.
            cast.seeking["nudged"] = True
            nudge_pointer()
        if int(cast.t) % 30 == 0 and cast.t - cast.status.get("checked", -99) > 5:
            cast.status.update(battery=battery(), checked=cast.t)  # twice a minute is plenty
        cast.step(dt)
        while cast.sags:
            threading.Thread(target=sag, args=cast.sags.pop(0), daemon=True).start()
        update_region()
        if cast.rebase:
            # The screen is theirs again: one more nudge of nothing so the window under the pointer
            # has it back at once, and their next click is not lost on us.
            cast.rebase = False
            GLib.timeout_add(40, lambda: nudge_pointer() and False)
        frame[0] += 1
        # Smooth when moving, frugal when not; a live-drawn character breathes, so it wants a few more.
        calm = min([IDLE_EVERY] + [5 if a.anim != "sleep" else 10 for a in cast.actors.values() if getattr(a, "live", None)]
                   if not cast.hidden else [IDLE_EVERY])
        if cast.busy() or frame[0] % calm == 0:
            area.queue_draw()
            pace["drawn"] += 1
        if os.environ.get("CHARACTEROS_SHOW_PACE") and now - pace["since"] >= 5:
            print(f"pace: {pace['drawn'] / (now - pace['since']):.0f} frames a second drawn"
                  f"{' (moving)' if cast.busy() else ''}", file=sys.stderr, flush=True)
            pace.update(since=now, drawn=0)
        return True

    # The compositor asks for each frame; while nothing is being drawn it stops asking, so a
    # slow timer keeps things ticking over (the clock, a character waking) between frames.
    area.add_tick_callback(tick)
    GLib.timeout_add(100, lambda: (area.queue_draw() if time.monotonic() - last[0] > 0.09 else None, True)[1])
    win.present()


if __name__ == "__main__":
    # NON_UNIQUE: each desktop session gets its own shell, even if another is running.
    app = Gtk.Application(application_id="os.character.Shell", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.connect("activate", on_activate)
    app.run(None)
