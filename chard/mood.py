"""The room has a mood (Act IV). Attention is shaped by how the room feels, never by a rule:
nothing here blocks anything, closes anything or says no.

  warmth   Toward midnight the screen dims, warmly, a little more each quarter hour, and the Fox
           yawns once. It lifts again before morning.
  dust     A window not touched for hours gathers dust: a few specks along its top first, then
           more. Days later, while they are away, the Fox sweeps it into the drawer (the
           compositor's scratchpad, a picture on the dock: nothing is shut, nothing is lost).
  deep     Long enough in one window (writing, reading), everything else goes to frosted glass.
           A glance elsewhere does not break it; staying elsewhere, or getting up, does.
  heavy    Long enough in a feed, today, and it scrolls heavier (the page does this, see
           extension/sense.js): what the room feels like after an hour of it.

The decisions are here, pure and testable; the daemon feeds it what the compositor and the
pages say, and the overlay draws it (shell/puppet.py draw_room).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

WARM_FROM, WARM_FULL = 21 * 60 + 30, 24 * 60   # minutes of the day: it starts to warm, and is as warm as it gets
WARM_LIFTS, WARM_GONE = 5 * 60, 6 * 60 + 30    # it starts to lift, and is gone
DUST_AFTER = float(os.environ.get("CHARACTEROS_DUST_AFTER", 4 * 3600))   # untouched this long: the first specks
DUST_FULL = float(os.environ.get("CHARACTEROS_DUST_FULL", 48 * 3600))    # ...and as dusty as a window gets
SWEEP_GAP = 30 * 60                  # one sweep at a time, this far apart
DEEP_AFTER = float(os.environ.get("CHARACTEROS_DEEP_AFTER", 10 * 60))    # in one window this long: deep
GLANCE = 20.0                        # seconds elsewhere that are only a glance
KEPT_CLEAR = 5 * 60                  # a window glanced at while deep stays clear (it is part of the work) this long
HEAVY_AFTER = float(os.environ.get("CHARACTEROS_HEAVY_AFTER", 20 * 60))   # seconds in feeds today before the scroll gets heavier
HEAVY_FULL = float(os.environ.get("CHARACTEROS_HEAVY_FULL", 80 * 60))     # ...and as heavy as it gets (never stuck: background.js)
LIE_AT = 0.25                        # that heavy, and the Fox comes and lies down across the tab...
LIE_GAP = 45 * 60                    # ...not more often than this


def smooth(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def warmth(minutes: float) -> float:
    """How warm and dim the screen is at that minute of the day, 0..1."""
    m = minutes % (24 * 60)
    if m >= WARM_FROM:
        return smooth((m - WARM_FROM) / (WARM_FULL - WARM_FROM))
    if m < WARM_LIFTS:
        return 1.0
    if m < WARM_GONE:
        return 1.0 - smooth((m - WARM_LIFTS) / (WARM_GONE - WARM_LIFTS))
    return 0.0


def heaviness(feed_seconds_today: float) -> float:
    """How much heavier a feed scrolls after that long in feeds today, 0..1."""
    return smooth((feed_seconds_today - HEAVY_AFTER) / (HEAVY_FULL - HEAVY_AFTER))


class Room:
    """What the room remembers between polls: when each window was last touched, the one they
    are deep in, what was swept into the drawer. Kept on disk (`path`), since windows outlive
    a restart of the daemon."""

    def __init__(self, path=None, clock=time.time):
        self.path, self.clock = (Path(path) if path else None), clock
        self.touched = {}        # window id -> when it was last in front (or first seen)
        self.drawer = []         # [{"id", "app", "title", "at"}]: swept away, in the scratchpad
        self.swept_at = 0.0
        self.front = None        # (window id, since): the window in front, and since when
        self.deep = None         # the window they are deep in, or None
        self.elsewhere = None    # since when they have been in another window, while deep
        self.glanced = {}        # window id -> when it was last glanced at, while deep (a reference, the notes)
        self.late_yawned = ""    # the night it yawned at the dimming already ("2026-11-24")
        self.feed_seconds, self.feed_day = 0.0, ""   # in a feed, in front, today
        self.lay_at = 0.0        # when it last lay down across a feed
        self._seen_at = None
        self._saved_at = 0.0
        if self.path and self.path.exists():
            try:
                kept = json.loads(self.path.read_text())
                self.touched = {int(k): float(v) for k, v in kept.get("touched", {}).items()}
                self.drawer = list(kept.get("drawer", []))
                self.swept_at = float(kept.get("swept_at", 0.0))
                self.feed_seconds, self.feed_day = float(kept.get("feed_seconds", 0.0)), str(kept.get("feed_day", ""))
            except (ValueError, OSError, AttributeError):
                pass

    def save(self):
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"touched": self.touched, "drawer": self.drawer, "swept_at": self.swept_at,
                                       "feed_seconds": round(self.feed_seconds), "feed_day": self.feed_day}))
            tmp.replace(self.path)
        except OSError:
            pass

    # ---- what the compositor says ---------------------------------------------------------
    def see(self, windows, away: bool = False, feed=lambda window: False):
        """Each poll: the windows open now (chard.backend Window), whether they are away from
        the computer, and which windows are a feed (a social site in front in the browser)."""
        now = self.clock()
        here = {w.id for w in windows}
        for gone in [i for i in self.touched if i not in here]:
            del self.touched[gone]
        for w in windows:
            self.touched.setdefault(w.id, now)
        front = next((w for w in windows if w.focused), None)
        if front is not None and not away:
            self.touched[front.id] = now
        in_feed = feed(front) if front is not None else False
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        if day != self.feed_day:
            self.feed_day, self.feed_seconds = day, 0.0
        if in_feed and not away and self._seen_at is not None:
            self.feed_seconds += max(0.0, min(5.0, now - self._seen_at))
        self._seen_at = now
        if now - self._saved_at > 60:
            self._saved_at = now
            self.save()
        self._deepen(front, away, in_feed, now, here)

    def _deepen(self, front, away, in_feed, now, here):
        if away or front is None:
            self.front, self.deep, self.elsewhere, self.glanced = None, None, None, {}
            return
        if self.front is None or self.front[0] != front.id:
            if self.deep is not None and front.id == self.deep:
                self.front, self.elsewhere = (front.id, self.front[1] if self.front else now), None   # (back from a glance)
            else:
                self.front = (front.id, now)
        if self.deep is not None:
            if self.deep not in here:
                self.deep, self.elsewhere, self.glanced = None, None, {}
            elif front.id != self.deep:
                self.elsewhere = self.elsewhere or now
                self.glanced[front.id] = now
                if now - self.elsewhere > GLANCE:
                    self.deep, self.elsewhere, self.glanced = None, None, {}   # (they have moved on: the room clears)
                    self.front = (front.id, now)
            return
        if not in_feed and len(here) >= 2 and now - self.front[1] >= DEEP_AFTER:
            self.deep = front.id

    # ---- what the overlay draws -------------------------------------------------------------
    def dust(self) -> dict:
        """{window id: 0..1} for the windows with any dust on them."""
        now = self.clock()
        out = {}
        for window_id, at in self.touched.items():
            level = (now - at - DUST_AFTER) / max(1.0, DUST_FULL - DUST_AFTER)
            if level > 0:
                out[window_id] = round(min(1.0, level), 2)
        return out

    def frosted(self) -> int | None:
        """The window they are deep in (everything else is frosted while they are), or None."""
        return self.deep if self.elsewhere is None else None

    def kept_clear(self) -> list:
        """While deep: the windows they have glanced at lately (a paper beside what they write,
        their notes), which stay clear of the frost, as part of the work."""
        now = self.clock()
        return sorted(i for i, at in self.glanced.items() if now - at <= KEPT_CLEAR) if self.frosted() else []

    # ---- the Fox's part ---------------------------------------------------------------------
    def to_sweep(self, windows, away: bool):
        """A window to sweep into the drawer now, or None: as dusty as a window gets, while they
        are away, one at a time, never the one in front, a film or the Fox's own."""
        now = self.clock()
        if not away or now - self.swept_at < SWEEP_GAP:
            return None
        dusty = self.dust()
        for w in windows:
            if dusty.get(w.id, 0) >= 1.0 and not w.focused and not getattr(w, "fullscreen", False) \
                    and not str(w.app_id or "").startswith("characteros"):
                return w
        return None

    def swept(self, window):
        self.swept_at = self.clock()
        self.drawer.append({"id": window.id, "app": window.app_id, "title": str(window.title)[:80], "at": self.swept_at})
        self.touched.pop(window.id, None)
        self.save()

    def empty_drawer(self) -> list:
        """Everything in the drawer comes out (their ids); it is touched again as it comes."""
        out, self.drawer = [d["id"] for d in self.drawer], []
        now = self.clock()
        for window_id in out:
            self.touched[window_id] = now
        self.save()
        return out

    def heavy(self) -> float:
        """How heavy a feed scrolls now, from today's time in feeds."""
        return round(heaviness(self.feed_seconds), 2)

    def to_lie_on(self, front, in_feed: bool):
        """The feed's window, if this is the moment the Fox comes and lies down across it."""
        now = self.clock()
        if front is None or not in_feed or self.heavy() < LIE_AT or now - self.lay_at < LIE_GAP:
            return None
        self.lay_at = now
        return front

    def late(self, minutes: float, day: str) -> bool:
        """Once a night, as the dimming is well under way: time for a yawn."""
        if warmth(minutes) >= 0.5 and minutes >= WARM_FROM and self.late_yawned != day:
            self.late_yawned = day
            return True
        return False
