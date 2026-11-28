"""The time of year, outside the window.

The moon behind the windows is the real one (chard/skyart.py), and so is the sun (chard/sun.py); this is
the year. Rarely, in the daytime, something of the season drifts down the bare sky: a blossom petal in
spring, a leaf in autumn. It falls slowly, rocking, behind the windows (never drawn over one), comes to
rest on the floor, lies there a little while, and is gone. If it settles near the Fox, awake and not
about anything, it turns to look, and close by it puts its nose to it. On a summer's dusk, a few
fireflies wander low over the floor for a while instead. In winter, nothing: the frost on the room
(chard/mood.py) is winter enough.

Which season comes from the date and which side of the equator the computer is on (its time zone says).
Nothing is said. Drawn by shell/puppet.draw_drift.
"""
from __future__ import annotations

import math
import random
import time

try:
    from meteor import bare
except ImportError:   # (imported from outside the shell's folder, by the tests)
    from shell.meteor import bare

GAP = (6 * 60, 16 * 60)        # seconds between one petal or leaf and the next, in the daytime
FIREFLY_GAP = (8 * 60, 20 * 60)
FALL = 26.0                    # px a second it sinks
RESTS = 14.0                   # seconds it lies on the floor before it goes
FADES = 1.6                    # ...and goes over this long
GLOW = 36.0                    # seconds the fireflies are out
NOTICE = 150                   # px: settling this near a free Fox, it looks
SNIFF = 46                     # px: this near, it puts its nose to it
SPRING = {"south": (9, 10, 11), "north": (3, 4, 5)}
SUMMER = {"south": (12, 1, 2), "north": (6, 7, 8)}
AUTUMN = {"south": (3, 4, 5), "north": (9, 10, 11)}


def season(when: float = None, south: bool = False) -> str:
    month = time.localtime(time.time() if when is None else when).tm_mon
    side = "south" if south else "north"
    for name, months in (("spring", SPRING), ("summer", SUMMER), ("autumn", AUTUMN)):
        if month in months[side]:
            return name
    return "winter"


def _southern():
    try:
        from chard import sun
        where = sun.place()
        if where:
            return where[0] < 0
    except Exception:
        pass
    try:
        from chard import skyart
        return skyart.southern()
    except Exception:
        return False


class Drifting:
    """The season's drifts (mixed into shell/cast.Cast)."""

    def _drift_init(self, rng=None, season_now=None):
        self.drift = None           # {"kind", "x0", "y", "t0", "lands", "landed", "seed"} for a petal or leaf
        self.fireflies = None       # {"t0", "flies": [...]} on a summer's dusk
        self.drift_rng = rng or random.Random()
        south = _southern()
        self.season_now = season_now or (lambda: season(south=south))   # (a test's calendar)
        self.next_drift = None
        self.next_fireflies = None

    def drift_at(self):
        """Where the petal or leaf is now: (x, y), or None if there is none."""
        d = self.drift
        if d is None:
            return None
        age = self.t - d["t0"]
        if d["landed"] is not None:
            return d["landed"]
        y = d["y"] + FALL * age
        x = d["x0"] + math.sin(age * 1.3 + d["seed"]) * 22 + age * d["wind"]
        left = (self.rail if self.dock else 0) + 10   # (never off the screen, nor onto the dock)
        return (min(max(x, left), self.size[0] - 10), min(y, d["lands"]))

    def drift_alpha(self) -> float:
        d = self.drift
        if d is None:
            return 0.0
        if d["landed_t"] is None:
            return 1.0
        return max(0.0, min(1.0, 1 - (self.t - d["landed_t"] - RESTS) / FADES))

    def let_fall(self, kind=None, x=None, force=False):
        """A petal (spring) or leaf (autumn) starts down the sky now, if there is bare sky for it. True if it did."""
        if self.drift is not None or self.offstage or self.night or (not force and self.hidden):
            return False
        kind = kind or {"spring": "petal", "autumn": "leaf"}.get(self.season_now())
        if kind not in ("petal", "leaf"):
            return False
        width, height = self.size
        left = (self.rail if self.dock else 0) + 30
        for _ in range(20):
            x0 = x if x is not None else self.drift_rng.uniform(left, width - 30)
            if bare(self.windows, x0, 14) or force:
                break
        else:
            return False
        self.drift = {"kind": kind, "x0": x0, "y": -8.0, "t0": self.t, "seed": self.drift_rng.uniform(0, 6.3),
                      "wind": self.drift_rng.uniform(-3.0, 3.0), "lands": height - 8 - self.drift_rng.uniform(0, 6),
                      "landed": None, "landed_t": None, "looked": False}
        return True

    def light_fireflies(self, force=False):
        if self.fireflies is not None or self.offstage or self.night or (not force and self.hidden):
            return False
        width, height = self.size
        left = (self.rail if self.dock else 0) + 40
        rng = self.drift_rng
        self.fireflies = {"t0": self.t, "flies": [
            {"x": rng.uniform(left, width - 40), "y": height - rng.uniform(40, 220), "a": rng.uniform(0, 6.3),
             "speed": rng.uniform(10, 22), "blink": rng.uniform(1.6, 3.2), "off": rng.uniform(0, 3)}
            for _ in range(rng.randint(3, 6))]}
        return True

    def firefly_lights(self):
        """[(x, y, how bright)] of the fireflies just now."""
        f = self.fireflies
        if f is None:
            return []
        age = self.t - f["t0"]
        fade = min(1.0, age / 3, (GLOW - age) / 3)
        out = []
        for fly in f["flies"]:
            pulse = 0.5 + 0.5 * math.sin((age + fly["off"]) * 2 * math.pi / fly["blink"])
            out.append((fly["x"], fly["y"], max(0.0, fade) * pulse ** 2))
        return out

    def _drift_step(self, dt):
        self._fireflies_step(dt)
        d = self.drift
        if d is not None:
            spot = self.drift_at()
            if d["landed"] is None and spot[1] >= d["lands"]:
                d["landed"], d["landed_t"] = spot, self.t
                self._drift_noticed(spot)
            if d["landed_t"] is not None and self.t - d["landed_t"] > RESTS + FADES:
                self.drift = None
            return
        part = self.sky_part() if hasattr(self, "sky_part") else "day"
        if not self.dock or self.night or self.hidden or part not in ("dawn", "day") \
                or self.season_now() not in ("spring", "autumn"):
            self.next_drift = None
            return
        if self.next_drift is None:
            self.next_drift = self.t + self.drift_rng.uniform(*GAP)
        elif self.t >= self.next_drift:
            self.next_drift = None if self.let_fall() else self.t + 90

    def _drift_noticed(self, spot):
        for who, actor in self.actors.items():
            if not self.free(who, actor) or actor.on != "ground" or getattr(actor, "look_at", None) is not None:
                continue
            gap = spot[0] - actor.x
            if abs(gap) > NOTICE:
                continue
            if gap * actor.facing < 0:
                actor.facing = -actor.facing
            actor.look_at = (spot[0], spot[1], self.t + 3.0)
            if abs(gap) < SNIFF + actor.grab_box()[0]:
                actor.anim = "sniff"
            self.drift["looked"] = who
            break

    def _fireflies_step(self, dt):
        f = self.fireflies
        if f is not None:
            width, height = self.size
            left = (self.rail if self.dock else 0) + 20
            for fly in f["flies"]:
                fly["a"] += self.drift_rng.uniform(-1.6, 1.6) * dt
                fly["x"] = min(width - 20, max(left, fly["x"] + math.cos(fly["a"]) * fly["speed"] * dt))
                fly["y"] = min(height - 24, max(height - 260, fly["y"] + math.sin(fly["a"]) * fly["speed"] * 0.6 * dt))
            if self.t - f["t0"] > GLOW:
                self.fireflies = None
            return
        part = self.sky_part() if hasattr(self, "sky_part") else "day"
        if not self.dock or self.night or self.hidden or part != "dusk" or self.season_now() != "summer":
            self.next_fireflies = None
            return
        if self.next_fireflies is None:
            self.next_fireflies = self.t + self.drift_rng.uniform(*FIREFLY_GAP)
        elif self.t >= self.next_fireflies:
            self.next_fireflies = None
            self.light_fireflies()

    def drift_busy(self) -> bool:
        """Is a drift moving (so every frame needs drawing)? One lying still on the floor is not."""
        d = self.drift
        moving = d is not None and (d["landed_t"] is None or self.t - d["landed_t"] > RESTS)
        return moving or self.fireflies is not None
