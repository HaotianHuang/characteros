"""The night sky, and the Fox under it.

A shooting star, now and then, across the bare night sky of the desktop: never over a window, never
often, and the Fox, if it is awake and not busy, stops to watch it go (its eyes follow it; asleep, an ear
hears it). Nothing is said. Seen or not, it is told to the daemon, which keeps it in the night's journal.

And the moon: where it is not behind a window, the Fox, awake and idle, sits now and then and looks up
at it for a while; at dawn and at dusk, at the sun, low over the edge of the world.

The sky behind the windows is chard/skyart's picture, night from eight in the evening; the star is drawn
on the overlay (shell/puppet.draw_meteor), clipped out of every window.
"""
from __future__ import annotations

import math
import os
import random
import time

NIGHT_FROM, NIGHT_TO = 21, 5   # o'clock: dark enough
GAP = (9 * 60, 24 * 60)         # seconds between one and the next, at night
FLIGHT = 0.9                    # seconds across the sky
TRAIL = 0.55                    # seconds its tail takes to fade behind it
WATCHED = 2.4                   # seconds the Fox keeps looking where it went
MOON = (0.76, 0.22)             # where the moon hangs in the night sky, as fractions of the screen (chard/skyart.py)
LOW_SUN = {"dawn": (0.74, 0.62), "dusk": (0.26, 0.66)}   # ...and the sun, low, at dawn and at dusk (the same)
GAZE_GAP = (6 * 60, 15 * 60)    # seconds between one look at the moon and the next
GAZE_FOR = 8.0                  # seconds it sits looking up at it
SUNRISE = 6.5                   # the hour on the drawn day's clock the sun really comes up (chard/sun.RISE)
SUN_STRETCH = 1.8               # seconds it stretches, getting up for it
SUN_WATCH = 25.0                # ...and sits watching it come up
# The year's great meteor showers: the evening their peak night begins (month, day), and where on Earth they are
# seen well. On that night the shooting stars come several times as often, and the morning names the shower.
SHOWERS = [((1, 3), "the Quadrantids", ("north",)), ((4, 22), "the Lyrids", ("north", "south")),
           ((5, 5), "the Eta Aquariids", ("south", "north")), ((7, 29), "the Southern Delta Aquariids", ("south",)),
           ((8, 12), "the Perseids", ("north",)), ((10, 21), "the Orionids", ("north", "south")),
           ((11, 17), "the Leonids", ("north", "south")), ((12, 13), "the Geminids", ("north", "south")),
           ((12, 21), "the Ursids", ("north",))]
SHOWER_RATE = 5.0               # ...this many times as often
BUSY = ("drag", "point", "eat", "sweep", "post", "scold", "crouch", "deep", "hide", "away")


_STARTED = time.monotonic()


def sky_hour(when: float = None) -> float:
    """The hour on the drawn day's clock: the real sun's time of day (chard/sun.py), or the clock's if that
    can't be told. CHARACTEROS_FAKE_TIME=HH:MM pretends the shell started then (as chard/daemon.wall_clock)."""
    fake = os.environ.get("CHARACTEROS_FAKE_TIME") if when is None else None
    try:
        from chard import sun
        if fake:
            hours, _, minutes = fake.partition(":")
            return sun.sky_minutes((int(hours) * 60 + int(minutes) + (time.monotonic() - _STARTED) / 60) % 1440) / 60
        return sun.sky_minutes(when=when) / 60
    except Exception:
        at = time.localtime(time.time() if when is None else when)
        return at.tm_hour + at.tm_min / 60


def is_night(when: float = None) -> bool:
    hour = sky_hour(when)
    return hour >= NIGHT_FROM or hour < NIGHT_TO


def part_of_day(when: float = None) -> str:
    """Which sky is behind the windows now (as chard/skyart.part_of_day says): dawn, day, dusk or night."""
    hour = sky_hour(when)
    return "dawn" if 5.5 <= hour < 8 else "day" if 8 <= hour < 17.5 else "dusk" if 17.5 <= hour < 20 else "night"


def shower_tonight(when: float = None, south: bool = False):
    """The meteor shower at its peak tonight, seen from this side of the world ("the Geminids"), or None. A night
    belongs to the evening it begins: the small hours of the 14th of December are still the Geminids' night."""
    when = time.time() if when is None else when
    at = time.localtime(when if time.localtime(when).tm_hour >= 12 else when - 86400)
    side = "south" if south else "north"
    return next((name for (month, day), name, sides in SHOWERS if (at.tm_mon, at.tm_mday) == (month, day) and side in sides), None)


def bare(windows, x, y) -> bool:
    return not any(w["x"] <= x <= w["x"] + w["w"] and w["y"] <= y <= w["y"] + w["h"] for w in windows)


def flight(size, windows, rail=0, rng=random, tries=24):
    """Where one could go: ((x0, y0), (x1, y1)) across the upper sky, over no window, or None if there is no
    bare sky for it."""
    width, height = size
    for _ in range(tries):
        length = rng.uniform(170, 420)
        angle = math.radians(rng.uniform(14, 34))
        leftward = rng.random() < 0.5
        dx, dy = math.cos(angle) * length * (-1 if leftward else 1), math.sin(angle) * length
        x0 = rng.uniform(rail + 40 + (-dx if leftward else 0), width - 40 - (dx if not leftward else 0))
        y0 = rng.uniform(30, height * 0.42 - dy)
        if y0 < 20 or not rail + 20 < x0 < width - 20:
            continue
        points = [(x0 + dx * i / 16, y0 + dy * i / 16) for i in range(17)]
        if all(bare(windows, px, py) for px, py in points):
            return (x0, y0), (x0 + dx, y0 + dy)
    return None


def _southern():
    try:
        from chard import skyart
        return skyart.southern()
    except Exception:
        return False


class Meteors:
    """The Cast's shooting stars (mixed into shell/cast.Cast)."""

    def _meteor_init(self, rng=None, night=is_night):
        self.meteor = None          # {"from", "to", "t0"} while one is crossing, and its tail fades
        self.meteor_rng = rng or random.Random()
        self.meteor_night = night   # (a test's clock)
        self.next_meteor = None     # self.t of the next one, once night has come
        self.next_gaze = None       # self.t it next looks up at the moon (or at the sun, low, at dawn and dusk)
        self.sky_part = part_of_day  # (a test's clock)
        self.sky_hour = sky_hour     # (a test's clock)
        south = _southern()
        self.shower = lambda: shower_tonight(south=south)   # (a test's calendar)
        self._sunrise_init()

    def meteor_head(self):
        """Where it is now, or None once it has gone over (its tail may still be fading)."""
        m = self.meteor
        if m is None:
            return None
        k = (self.t - m["t0"]) / FLIGHT
        if not 0 <= k <= 1:
            return None
        k = 1 - (1 - k) ** 1.6   # (fast, then slowing as it burns out)
        return (m["from"][0] + (m["to"][0] - m["from"][0]) * k, m["from"][1] + (m["to"][1] - m["from"][1]) * k)

    def shoot_star(self, force=False):
        """One goes over now, if there is bare sky for it. True if it did."""
        if self.meteor is not None or self.night or self.offstage or (not force and self.hidden):
            return False
        path = flight(self.size, self.windows, self.rail if self.dock else 0, self.meteor_rng)
        if path is None:
            return False
        self.meteor = {"from": path[0], "to": path[1], "t0": self.t, "seen": [], "asleep": []}
        for who, actor in self.actors.items():
            alive = getattr(actor, "alive", None)
            ahead = (path[0][0] - actor.x) * actor.facing >= 0
            if getattr(actor, "anim", "") == "sleep":
                if alive is not None:
                    alive.prick(actor.t, 1 if ahead else 0)   # (asleep: an ear hears it; the rest sleeps on)
                self.meteor["asleep"].append(who)
                continue
            if not self.free(who, actor):
                continue
            if not ahead:
                actor.facing = -actor.facing   # (it turns to it)
            if alive is not None:
                alive.prick(actor.t, 1, twice=True)
            self.meteor["seen"].append(who)
        self.signals.append({"name": "sky.meteor", "seen": list(self.meteor["seen"]), "asleep": list(self.meteor["asleep"]),
                             "shower": self.shower()})
        return True

    def free(self, who, actor) -> bool:
        """Awake, on its feet somewhere, and not about anything: free to look at the sky."""
        return not (actor.held or actor.motions or actor.on is None or getattr(actor, "bubble", None)
                    or getattr(actor, "anim", "") in BUSY + ("sleep",) or getattr(actor, "hiding", False)
                    or (self.pilot or {}).get("who") == who)

    def _moon_step(self, force=False):
        """Now and then, awake and free at night, it sits and looks up at the moon (at dawn and dusk, toward the
        low sun). `force`: the moon, now (a test, or to see it). True if it looked."""
        part = "night" if force or self.meteor_night() else self.sky_part()
        orb = MOON if part == "night" else LOW_SUN.get(part)
        if not self.dock or self.kid or self.night or self.hidden or self.meteor is not None or orb is None:
            self.next_gaze = None
            return False
        if not force:
            if self.next_gaze is None:
                self.next_gaze = self.t + self.meteor_rng.uniform(*GAZE_GAP)
                return False
            if self.t < self.next_gaze:
                return False
        self.next_gaze = self.t + self.meteor_rng.uniform(*GAZE_GAP)
        moon = (orb[0] * self.size[0], orb[1] * self.size[1])
        if not bare(self.windows, *moon):
            return False   # (behind a window just now)
        for who, actor in self.actors.items():
            if self.free(who, actor) and getattr(actor, "look_at", None) is None:
                if (moon[0] - actor.x) * actor.facing < 0:
                    actor.facing = -actor.facing
                actor.anim = "sit"
                actor.look_at = (moon[0], moon[1], self.t + GAZE_FOR)
                if part == "night":   # (kept for the morning: the daemon notes the night's first)
                    self.signals.append({"name": "sky.gaze", "who": who})
                return True
        return False

    # --- Up for the sunrise: at the real sunrise (chard/sun.py), once a day, the Fox gets up, even from sleep,
    # and sits a while facing the sun coming up over the edge of the world; then, if it was asleep, it curls
    # up again. Nothing is said; the daemon keeps it for the morning ("At 5:58 am it got up to watch the sun rise").

    def _sunrise_init(self, today=None):
        self.sunrise = None          # {"who", "stage", "since", "slept"} while it is up for it
        self.sunrise_seen = None     # the day it last was (year, day of the year)
        self.sunrise_day = today or (lambda: time.localtime()[:1] + time.localtime()[7:8])   # (a test's calendar)
        self._sun_looked = -9.0

    def up_for_sunrise(self, force=False) -> bool:
        """The Fox gets up to watch the sun rise, now. True if it does."""
        if self.sunrise is not None or self.offstage or self.night or (not force and self.hidden):
            return False
        for who, actor in self.actors.items():
            asleep = getattr(actor, "anim", "") == "sleep" and actor.on is not None and not actor.held
            if not (asleep or self.free(who, actor)):
                continue
            sun_at = (LOW_SUN["dawn"][0] * self.size[0], LOW_SUN["dawn"][1] * self.size[1])
            if (sun_at[0] - actor.x) * actor.facing < 0:
                actor.facing = -actor.facing
            actor.anim = "stretch"
            self.sunrise = {"who": who, "stage": "stretch", "since": self.t, "slept": asleep, "at": sun_at}
            self.signals.append({"name": "sky.sunrise", "who": who, "slept": asleep})
            return True
        return False

    def _sunrise_step(self):
        s = self.sunrise
        if s is not None:
            actor = self.actors.get(s["who"])
            if actor is None or actor.held or actor.on is None:
                self.sunrise = None
                return
            if s["stage"] == "stretch" and self.t - s["since"] >= SUN_STRETCH:
                actor.anim = "sit"
                actor.look_at = (s["at"][0], s["at"][1], self.t + SUN_WATCH)
                s.update(stage="watch", since=self.t)
            elif s["stage"] == "watch":
                if actor.anim != "sit" or actor.motions:   # (called away by something: it goes, and that is that)
                    self.sunrise = None
                elif self.t - s["since"] >= SUN_WATCH:
                    actor.look_at = None
                    actor.anim = "sleep" if s["slept"] else "idle"
                    self.sunrise = None
            return
        if self.t - self._sun_looked < 1.0:
            return
        self._sun_looked = self.t
        if not self.dock or self.kid or self.night or self.hidden:
            return
        hour = self.sky_hour()
        day = self.sunrise_day()
        if SUNRISE <= hour < SUNRISE + 0.5 and self.sunrise_seen != day and self.up_for_sunrise():
            self.sunrise_seen = day   # (busy just now: it tries again in a second, until the sun is well up)

    def _meteor_step(self, dt):
        self._moon_step()
        self._sunrise_step()
        m = self.meteor
        if m is not None:
            head = self.meteor_head()
            for who in m["seen"]:
                actor = self.actors.get(who)
                if actor is None:
                    continue
                spot = head or m["to"]
                actor.look_at = (spot[0], spot[1], self.t + (WATCHED if head is None else 0.4))
            if self.t - m["t0"] > FLIGHT + TRAIL:
                self.meteor = None
            return
        if not self.dock or not self.meteor_night():
            self.next_meteor = None
            return
        if self.next_meteor is None:
            self.next_meteor = self.t + self.meteor_rng.uniform(*GAP) / (SHOWER_RATE if self.shower() else 1.0)
        elif self.t >= self.next_meteor:
            self.next_meteor = None if self.shoot_star() else self.t + 120   # (no bare sky just now: a while later)
