"""The little fire burns down, and the Fox tends it.

Over a few hours its flames sink to embers, and the light it throws at night dims with them. When the fire
is low and the Fox is awake and not about anything, it trots over, gives the logs a nudge, and the fire
takes again: a flare and a few sparks, then it sits a moment and watches it burn. Asleep, it lets it
burn down; so after a night it is embers, and in the morning, once it is up, the first thing it does may
be to see to the fire. And at night, dropping off to sleep somewhere across the room, it gets up again, pads
over and curls up by the fire instead (once a sleep: moved, it stays where it is put). Nothing is said.
Drawn by shell/puppet.draw_hearth (and draw_firelight).
"""
from __future__ import annotations

import threading

BURNS_DOWN = 3 * 3600.0   # seconds from a fire just stoked to embers
EMBERS = 0.15             # as low as it goes: it never quite goes out
LOW = 0.4                 # below this, the Fox will see to it
NUDGE = 1.2               # seconds it spends at the logs
WATCH = 3.0               # ...and sitting watching it take, after
BY_THE_FIRE = 18          # px from the hearth it curls up, at night
FAR = 90                  # ...if it fell asleep further off than this


class Tending:
    """The fire's fuel, and the Fox seeing to it (mixed into shell/cast.Cast)."""

    def _tend_init(self):
        self.fuel = 1.0          # 1: burning well; EMBERS: embers
        self.stoked = -99.0      # self.t it was last stoked
        self.tending = None      # {"who", "x", "stage", "since", "done"} while it sees to the fire
        self.to_bed = None       # {"who", "x", "since", "done"} while it pads over to sleep by the fire
        self._bedded = set()     # who has gone to the fire this sleep (and so stays where it is now)

    def stoke_flare(self) -> float:
        """How much the fire flares just now from being stoked (0 to 1)."""
        return max(0.0, 1.0 - (self.t - self.stoked) / 1.6)

    def stoke(self):
        self.fuel, self.stoked = 1.0, self.t

    def _bed_step(self, box, force=False):
        """At night, asleep across the room, it gets up and goes to curl up by the fire. True if it set off.
        `force`: now, whatever the hour (a test, or to see it)."""
        bed = self.to_bed
        if bed is not None:
            actor = self.actors.get(bed["who"])
            if actor is None or actor.held or self.t - bed["since"] > 40:
                self.to_bed = None
            elif bed["done"].is_set():
                actor.facing = 1 if box[0] + box[2] / 2 > actor.x else -1   # (toward the warmth)
                actor.anim = "sleep"
                self.to_bed = None
            return False
        for who, actor in self.actors.items():
            asleep = getattr(actor, "anim", "") == "sleep"
            if not asleep:
                self._bedded.discard(who)   # (awake: next time it sleeps, it may go to the fire again)
                continue
            part = self.sky_part() if hasattr(self, "sky_part") else "day"
            if (not force and (who in self._bedded or part != "night")) or self.hidden or actor.on != "ground" or actor.held \
                    or actor.motions or getattr(self, "sunrise", None):
                continue
            x = box[0] - actor.grab_box()[0] - BY_THE_FIRE
            self._bedded.add(who)
            if abs(actor.x - x) <= FAR:
                continue   # (it is by the fire already)
            done = threading.Event()
            actor.anim = "idle"
            actor.walk_to(x, done)
            self.to_bed = {"who": who, "x": x, "since": self.t, "done": done}
            return True
        return False

    def _tend_step(self, dt):
        box = self.hearth_box()
        if box is None:
            self.tending = self.to_bed = None
            return
        self.fuel = max(EMBERS, self.fuel - dt / BURNS_DOWN)
        if self.tending is None:
            self._bed_step(box)
        tending = self.tending
        if tending is not None:
            actor = self.actors.get(tending["who"])
            if actor is None or actor.held or self.t - tending["began"] > 30:
                self.tending = None
                return
            if tending["stage"] == "walk":
                if tending["done"].is_set():
                    if abs(actor.x - tending["x"]) > 14:   # (it went somewhere else instead)
                        self.tending = None
                        return
                    actor.facing = 1 if box[0] + box[2] / 2 > actor.x else -1
                    actor.anim = "sniff"
                    tending.update(stage="nudge", since=self.t)
            elif tending["stage"] == "nudge" and self.t - tending["since"] >= NUDGE:
                self.stoke()
                actor.anim = "sit"
                actor.look_at = (box[0] + box[2] / 2, box[1] + box[3] * 0.6, self.t + WATCH)
                tending.update(stage="watch", since=self.t)
            elif tending["stage"] == "watch" and self.t - tending["since"] >= WATCH:
                self.tending = None
            return
        if self.fuel > LOW or self.hidden or self.night or self.burning or getattr(self, "sunrise", None):
            return   # (up for the sunrise, it watches the sun first; the fire can wait)
        for who, actor in self.actors.items():
            if self.free(who, actor) and actor.on == "ground" and getattr(actor, "look_at", None) is None:
                half = actor.grab_box()[0]
                x = box[0] - half - 4
                done = threading.Event()
                actor.walk_to(x, done)
                self.tending = {"who": who, "x": x, "stage": "walk", "since": self.t, "began": self.t, "done": done}
                break
