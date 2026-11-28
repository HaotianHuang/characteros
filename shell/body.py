"""The character's physics: gravity, window tops as platforms, climbing, and
being picked up and thrown. No GTK in here, so it can be tested anywhere."""
from __future__ import annotations

import math

GRAVITY = 2600.0     # px per second squared
WALK_SPEED = 340.0   # px per second
HEADROOM = 110       # the character's height: it never stands closer to the top than this
GROUND_MARGIN = 8
WALL = 24            # how close to the screen edge a thrown character can get
BOUNCE = 0.5
MAX_THROW = 3200.0
THROWN_ABOVE = 500.0  # release speed that counts as a throw rather than a drop
HARD_LANDING = 900.0
SLIP_SPEED = 900.0   # px per second: a window pulled faster than this, and its feet lose their grip on it
HANDED = (80.0, 0.35, 0.6, 30.0)   # a window handed to it: dragged this far (px), at rest this long (s), covering this
                                   # much of it, and once in this many seconds at most
GROUND = "ground"


class Body:
    def __init__(self):
        self.w = self.h = 0
        self.x, self.y = -80.0, 0.0
        self.vx = self.vy = 0.0
        self.facing = 1
        self.headroom = HEADROOM  # how tall it is: it never stands closer to the top than this
        self.floor = 0            # px the ground is raised by
        self.left = 0             # px the left wall is moved in by (the rail down the left edge)
        self.platforms = {}   # window id -> (x, y, w, h)
        self.on = GROUND      # what it stands on: a window id, GROUND, or None in the air
        self.held = False
        self.pinned = 0.0     # physics is suspended until this time (it is being carried along)
        self.motions = []     # scripted moves, done in order whenever it has its feet down
        self.events = []      # things that happened to it, for the daemon to react to
        self.squash = 0.0     # 1 right after a hard landing, easing back to 0
        self.thud = None      # (what it landed on, how fast, set down by a hand?) until the cast has felt it
        self.springy = 0.0    # how much of its speed it keeps when it hits a surface (a ball: 0.6)
        self.t = 0.0
        self._ride_x = 0.0
        self._samples = []

    # ---- the world -------------------------------------------------------

    @property
    def wall(self):
        """As far left as it goes: clear of the rail, if there is one, tail and all."""
        return self.left + 58 if self.left else WALL

    @property
    def ground_y(self):
        return self.h - GROUND_MARGIN - self.floor

    def resize(self, w, h):
        was_on_ground = self.on == GROUND
        self.w, self.h = w, h
        if was_on_ground:
            self.y = self.ground_y

    def set_windows(self, windows):
        now = {int(w["id"]): (w["x"], w["y"], w["w"], w["h"]) for w in windows}
        # How fast each window is going sideways (a person dragging it), from where it was last time.
        seen, speeds = getattr(self, "_seen_at", {}), getattr(self, "speeds", {})
        for pid, rect in now.items():
            was = self.platforms.get(pid)
            gap = self.t - seen.get(pid, self.t)
            if was is not None and gap > 1e-3:
                speeds[pid] = 0.4 * speeds.get(pid, 0.0) + 0.6 * (rect[0] - was[0]) / gap
            seen[pid] = self.t
        self._seen_at = {pid: seen[pid] for pid in now if pid in seen}
        self.speeds = {pid: v for pid, v in speeds.items() if pid in now}
        # Windows being dragged: where each was when the drag began, and when it last moved.
        dragged = getattr(self, "_dragged", {})
        for pid, rect in now.items():
            was = self.platforms.get(pid)
            if was is not None and rect[:2] != was[:2]:
                drag = dragged.setdefault(pid, {"from": was, "moves": 0})
                drag["at"], drag["moves"] = self.t, drag["moves"] + 1
        self.platforms = now
        for pid, drag in list(dragged.items()):
            if pid not in now:
                del dragged[pid]
            elif self.t - drag["at"] >= HANDED[1]:   # (let go: it has come to rest)
                del dragged[pid]
                if drag["moves"] >= 4:   # (dragged there by a hand, not put there at a stroke by a program)
                    self._handed(pid, drag["from"], now[pid])
        self._dragged = dragged

    def covered_by(self, rect, x=None, y=None) -> float:
        """How much of it a window's rectangle covers (0 to 1), standing at (x, y) or where it is."""
        x, y = self.x if x is None else x, self.y if y is None else y
        half, tall = self.grab_box()
        w = max(0.0, min(x + half, rect[0] + rect[2]) - max(x - half, rect[0]))
        h = max(0.0, min(y, rect[1] + rect[3]) - max(y - tall, rect[1]))
        return w * h / (2 * half * tall)

    def _handed(self, pid, before, after):
        """A window dragged onto it and let go there (it did not cover it before): it is being handed the
        window, to look at. Up it hops, onto its top, as if set there by a hand (so it is "placed")."""
        if self.held or self.on is None or self.on == pid or self.motions and "from" in self.motions[0]:
            return
        if math.hypot(after[0] - before[0], after[1] - before[1]) < HANDED[0]:
            return
        if self.covered_by(after) < HANDED[2] or self.covered_by(before) > 0.05:
            return
        if self.t - getattr(self, "_handed_at", -1e9) < HANDED[3]:
            return
        self._handed_at = self.t
        # Which, and where it was (to give it back there). Kept apart from `_from_hand` (a drop by the person's own
        # hand): a hand-off that comes to nothing (the window shut before it got up) must not make some later
        # landing look as if they had set it there to be shown something.
        self._handed_window = (pid, [round(before[0]), round(before[1])])
        inset = after[0] + after[2] - min(max(self.x, after[0] + 20), after[0] + after[2] - 20)
        self.motions.insert(0, {"kind": "perch", "id": pid, "inset": inset, "done": None, "handed": True})

    def top(self, pid):
        if pid == GROUND:
            return self.ground_y
        # On a window whose top is too near the top of the screen it stands lower, in front
        # of the window, so its head stays on the screen. It looks like a ledge, and it means
        # a character can still be put "on" a tall browser window to be shown the page.
        return max(self.platforms[pid][1], self.headroom)

    def supports(self, pid, x):
        if pid == GROUND:
            return True
        rect = self.platforms.get(pid)
        return rect is not None and rect[0] <= x <= rect[0] + rect[2]

    @property
    def walking(self):
        return self.on is not None and bool(self.motions) and self.motions[0]["kind"] == "walk"

    @property
    def airborne(self):
        return self.on is None and not self.held

    # ---- scripted moves --------------------------------------------------

    def walk_to(self, x, done=None):
        self.motions.append({"kind": "walk", "x": max(float(x), self.wall) if self.left else float(x), "done": done})

    def jump_to(self, x, y, done=None):
        self.motions.append({"kind": "jump", "x": float(x), "y": float(y), "done": done})

    def perch(self, window_id, inset, done=None):
        """Walk under a window and climb onto its top edge, `inset` px from the right."""
        self.motions.append({"kind": "perch", "id": int(window_id), "inset": inset, "done": done})

    def approach(self, peer, gap=80, done=None):
        """Go and stand next to another character, wherever it is when we set off."""
        self.motions.append({"kind": "approach", "peer": peer, "gap": gap, "done": done})

    def hop(self):
        """A happy little jump on the spot."""
        if self.on is not None:
            self.on, self.vy = None, -620.0

    def grab_box(self):
        """Half-width and height of the area the user can click or grab it by."""
        return 36, 104

    def place(self, x, y):
        """Carried to an exact spot (while it drags a window, say)."""
        self.x, self.y = float(x), float(y)
        self.vx = self.vy = 0.0
        self.on = None
        self.pinned = self.t + 0.25

    # ---- commands from the daemon ----------------------------------------

    def apply(self, cmd, done, result):
        """Carry out one stage command. Sets `done` once it has finished."""
        try:
            if self.command(cmd, done, result):
                return  # a move that takes time; `done` is set when it completes
        except (KeyError, ValueError, TypeError) as e:
            result["error"] = str(e)
        done.set()

    def command(self, cmd, done, result) -> bool:
        """True if the command is a move that finishes later."""
        kind = cmd.get("cmd")
        if kind == "walk_to":
            self.walk_to(cmd["x"], done)
        elif kind == "jump_to":
            self.jump_to(cmd["x"], cmd["y"], done)
        elif kind == "perch":
            self.perch(cmd["window"], cmd.get("inset", 50), done)
        else:
            if kind == "state":
                result.update(x=round(self.x), y=round(self.y), on=self.on, held=self.held)
            elif kind == "place":
                self.place(cmd["x"], cmd["y"])
            elif kind == "throw":
                self.throw(float(cmd["vx"]), float(cmd["vy"]))
            elif kind == "hop":
                self.hop()
            elif kind == "face":  # turn to look toward a spot
                if float(cmd["x"]) != self.x:
                    self.facing = 1 if float(cmd["x"]) > self.x else -1
            elif kind == "pet":  # what a click on it does
                self._emit("petted")
            elif kind != "ping":
                raise ValueError(f"unknown cmd {kind!r}")
            return False
        return True

    # ---- the user's hand -------------------------------------------------

    def grab(self):
        self.held, self.on, self._pulled = True, None, False
        self.vx = self.vy = 0.0
        self._samples = [(self.t, self.x, self.y)]
        if self.motions:
            self.motions[0].pop("from", None)  # an interrupted jump starts over later
        self._emit("grabbed")

    def drag_to(self, x, y):
        if self.held:
            if x != self.x:
                self.facing = 1 if x > self.x else -1
            self.x, self.y = float(x), float(y)
            self._samples = [s for s in self._samples if self.t - s[0] < 0.1] + [(self.t, self.x, self.y)]

    def release(self):
        if not self.held:
            return
        self.held = False
        # Its speed is how the hand moved over the last tenth of a second.
        recent = [s for s in self._samples if self.t - s[0] < 0.1]
        if not recent or self.t - recent[0][0] < 1 / 120:
            self.throw(0.0, 0.0)
            return
        t0, x0, y0 = recent[0]
        self.throw((self.x - x0) / (self.t - t0), (self.y - y0) / (self.t - t0))

    def throw(self, vx, vy):
        self._from_hand = True  # where it comes down is where the user put it
        speed = math.hypot(vx, vy)
        if speed > MAX_THROW:
            vx, vy = vx * MAX_THROW / speed, vy * MAX_THROW / speed
        self.held = False
        self.vx, self.vy, self.on = vx, vy, None
        self._emit("thrown" if speed > THROWN_ABOVE else "dropped")

    # ---- one frame -------------------------------------------------------

    def step(self, dt):
        self.t += dt
        self.squash = max(0.0, self.squash - dt * 4)
        if self.held or self.t < self.pinned:
            return
        motion = self.motions[0] if self.motions else None
        if motion and "from" in motion:
            self._advance_jump(motion, dt)
        elif self.on is None:
            self._fall(dt)
        else:
            if self.on == GROUND or self.on in self.platforms:
                self._ride()   # (first: a window moved under it carries it before it is asked whether it is still on it)
            if not self.supports(self.on, self.x):
                # Walked off the edge, or the window under it closed or was pulled away.
                if self.t < getattr(self, "_slipping_until", 0.0) and self.on in self.platforms:
                    # Pulled out from under it: it goes off the edge the way the window went, a little, and minds.
                    self.vx, self.vy = self.speeds.get(self.on, 0.0) * 0.35, -120.0
                    self.on, self._pulled = None, True
                    return
                if not self.walking:
                    self._emit("fell")
                self.on, self.vx, self.vy = None, 0.0, 0.0
            elif motion:
                self._advance(motion, dt)

    def _ride(self):
        """Stay on whatever it stands on, even while that moves."""
        if self.on != GROUND:
            rect_x = self.platforms[self.on][0]
            speed = abs(getattr(self, "speeds", {}).get(self.on, 0.0))
            # Yanked by a hand, its feet slide on it. Not a window a program moves at a stroke (one jump, which
            # only reads as fast), nor one it is carrying itself (its own `drag`).
            dragged = getattr(self, "_dragged", {}).get(self.on)
            by_hand = dragged is not None and dragged["moves"] >= 2 and getattr(self, "anim", "") != "drag"
            grip = 1.0 if speed <= SLIP_SPEED or not by_hand else max(0.2, SLIP_SPEED / speed)
            if grip < 1.0:
                self._slipping_until = self.t + 0.4
            self.x += (rect_x - self._ride_x) * grip
            self._ride_x = rect_x
        self.y = self.top(self.on)

    def _stand_on(self, pid):
        handed, self._handed_window = getattr(self, "_handed_window", None), None
        if handed is not None and handed[0] == pid and self.t - self._handed_at < 10:   # (up onto a window it was handed)
            self._from_hand = False
            self._emit("handed", window=pid, back=handed[1], at=[int(v) for v in self.platforms[pid][:2]])
        elif getattr(self, "_from_hand", False):
            self._from_hand = False
            if pid != GROUND:  # set down on a window: the user is showing it something
                self._emit("placed", window=pid)
        self.on = pid
        self.vx = self.vy = 0.0
        if pid != GROUND:
            self._ride_x = self.platforms[pid][0]
        self.y = self.top(pid)

    def _advance(self, m, dt):
        if m["kind"] == "walk":
            dx = m["x"] - self.x
            if dx:
                self.facing = 1 if dx > 0 else -1
            if abs(dx) <= WALK_SPEED * dt:
                self.x = m["x"]
                self._finish()
            else:
                self.x += math.copysign(WALK_SPEED * dt, dx)
        elif m["kind"] == "perch":
            target = self._perch_point(m)
            if target is None:  # the window is gone
                if m.get("handed"):
                    self._handed_window = None
                self._finish()
            elif abs(self.x - target[0]) > 2:
                self.motions.insert(0, {"kind": "walk", "x": target[0]})
            elif self.on == m["id"]:
                self._finish()
            else:
                self._start_jump(m, target)
        elif m["kind"] == "jump":
            self._start_jump(m, (m["x"], m["y"]))
        elif m["kind"] == "approach":
            peer, gap = m["peer"], m["gap"]
            rect = self.platforms.get(peer.on) if peer.on != GROUND else None
            if rect is not None:  # it is up on a window: climb up beside it
                side = -gap if peer.x - gap >= rect[0] else gap
                inset = rect[0] + rect[2] - (peer.x + side)
                self.motions[0] = {"kind": "perch", "id": peer.on, "inset": inset, "done": m["done"]}
            else:
                side = -gap if self.x <= peer.x else gap
                self.motions[0] = {"kind": "walk", "x": peer.x + side, "done": m["done"]}

    def _perch_point(self, m):
        rect = self.platforms.get(m["id"])
        if rect is None:
            return None
        x = rect[0] + rect[2] - m["inset"]
        return min(max(x, rect[0]), rect[0] + rect[2]), self.top(m["id"])

    def _start_jump(self, m, target):
        m["from"], m["p"] = (self.x, self.y), 0.0
        distance = math.hypot(target[0] - self.x, target[1] - self.y)
        m["time"] = 0.3 + distance / 1500
        m["arc"] = 40 + distance * 0.12
        self.on = None
        if target[0] != self.x:
            self.facing = 1 if target[0] > self.x else -1

    def _advance_jump(self, m, dt):
        # A window can move mid-jump; keep aiming at where it is now.
        target = self._perch_point(m) if m["kind"] == "perch" else (m["x"], m["y"])
        if target is None:
            del m["from"]
            self._finish()
            return
        m["p"] = min(1.0, m["p"] + dt / m["time"])
        fx, fy = m["from"]
        self.x = fx + (target[0] - fx) * m["p"]
        self.y = fy + (target[1] - fy) * m["p"] - math.sin(math.pi * m["p"]) * m["arc"]
        if m["p"] >= 1.0:
            self.x, self.y = target
            landing = m["id"] if m["kind"] == "perch" else self._surface_at(self.x, self.y)
            if landing is not None:
                self._stand_on(landing)
            del m["from"]
            self._finish()

    def _surface_at(self, x, y):
        for pid in [*self.platforms, GROUND]:
            if abs(self.top(pid) - y) <= 6 and self.supports(pid, x):
                return pid
        return None

    def _fall(self, dt):
        self.vy += GRAVITY * dt
        nx, ny = self.x + self.vx * dt, self.y + self.vy * dt
        if self.vx:
            self.facing = 1 if self.vx > 0 else -1
        if nx < self.wall and self.vx < 0:
            nx, self.vx = self.wall, -self.vx * BOUNCE
        elif nx > self.w - WALL and self.vx > 0:
            nx, self.vx = self.w - WALL, -self.vx * BOUNCE
        if ny < self.headroom and self.vy < 0:
            ny, self.vy = self.headroom, -self.vy * BOUNCE
        if self.vy > 0:
            # Window tops are one-way platforms: it lands on the first one it crosses going down.
            hits = [pid for pid in [*self.platforms, GROUND]
                    if self.y <= self.top(pid) <= ny and self.supports(pid, nx)]
            if ny >= self.ground_y:
                hits.append(GROUND)
            if hits and self.springy and self.vy * self.springy > 220:
                # A ball: up it goes again, a bit slower each time, until it has no bounce left.
                self.x, self.y = nx, self.top(min(hits, key=self.top))
                self.vy, self.vx = -self.vy * self.springy, self.vx * 0.8
                return
            if hits:
                speed = self.vy
                self.x = nx
                landing = min(hits, key=self.top)
                self.thud = (landing, speed, bool(getattr(self, "_from_hand", False)))   # (for the window under it to give)
                self._stand_on(landing)
                self.squash = min(1.0, speed / 1400)
                if getattr(self, "_pulled", False):   # (down, after the window was pulled from under it: cross)
                    self._pulled = False
                    self._emit("pulled_off")
                elif speed > HARD_LANDING:
                    self._emit("landed")
                return
        self.x, self.y = nx, ny

    def _finish(self):
        m = self.motions.pop(0)
        if m.get("done") is not None:
            m["done"].set()

    def _emit(self, name, **details):
        self.events.append(dict(details, name=name) if details else name)

    def drain_events(self):
        events, self.events = self.events, []
        return events
