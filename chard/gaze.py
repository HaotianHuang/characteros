"""Where their eyes are on the desktop, sent in from mac/gaze.py (the Mac's camera).

The Mac side reads the face and sends points in this desktop's own coordinates; here they are
taken in on a port of this computer's own, smoothed, and asked after by the browser sense, which
weighs what is on the screen by where the eyes actually rest (not where the pointer was left).
During calibration the Mac side asks for dots, which the shell draws.

Nothing of it is kept: the last two seconds of points, in memory, while the Mac side runs.
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from collections import deque

PORT = int(os.environ.get("CHARACTEROS_PORT") or 7878) + 4
FRESH = 0.6          # seconds: an older point is not where they are looking now
SETTLED = 0.25       # seconds of points that make a resting place
SPREAD = 60.0        # desktop points: wider than this, and the eyes are moving, not resting


class Gaze:
    def __init__(self, screen=lambda: (1280, 720), dot=lambda at: None, clock=time.time, on_change=lambda live: None,
                 seen=lambda at: None):
        self.screen, self.dot, self.clock, self.on_change, self.seen = screen, dot, clock, on_change, seen
        self.show = False                 # the Mac side asked for where it thinks they look to be drawn (mac/gaze.sh show)
        self._shown_at = -1.0
        self.points = deque(maxlen=120)   # (when it came, x, y)
        self.live = False                 # a Mac side is connected
        self.lost_at = None               # the face went out of the camera's view
        self._lock = threading.Lock()

    # ---- coming in -------------------------------------------------------------------

    def take(self, message: dict):
        """One line from the Mac side: a point, a lost face, a calibration dot, or goodbye."""
        now = self.clock()
        if "dot" in message:
            at = message["dot"]
            self.dot([float(at[0]), float(at[1])] if isinstance(at, (list, tuple)) and len(at) == 2 else None)
        elif "show" in message:
            self.show = bool(message["show"])
            if not self.show:
                self.seen(None)
        elif message.get("lost"):
            self.lost_at = now
        elif "x" in message and "y" in message:
            w, h = self.screen()
            x, y = float(message["x"]), float(message["y"])
            if 0 <= x <= w and 0 <= y <= h:
                with self._lock:
                    self.points.append((now, x, y))
                self.lost_at = None
                if self.show and now - self._shown_at >= 1 / 15:   # (drawn fifteen times a second, at most)
                    self._shown_at = now
                    self.seen([x, y])

    # ---- asked after -------------------------------------------------------------------

    def where(self):
        """(x, y) where they are looking now, in desktop points: the middle of the last moment's
        points, or None (no Mac side, the face lost, or nothing fresh)."""
        now = self.clock()
        with self._lock:
            recent = [(x, y) for t, x, y in self.points if now - t <= FRESH]
        if not recent or (self.lost_at is not None and now - self.lost_at < FRESH):
            return None
        xs, ys = sorted(p[0] for p in recent[-6:]), sorted(p[1] for p in recent[-6:])
        return xs[len(xs) // 2], ys[len(ys) // 2]

    def resting(self):
        """(x, y) when the eyes are resting (a fixation: the last quarter second's points close
        together), else None: while they move, they are not reading anything."""
        now = self.clock()
        with self._lock:
            recent = [(x, y) for t, x, y in self.points if now - t <= SETTLED]
        if len(recent) < 3:
            return None
        xs, ys = [p[0] for p in recent], [p[1] for p in recent]
        if (max(xs) - min(xs)) + (max(ys) - min(ys)) > SPREAD:
            return None
        return sum(xs) / len(xs), sum(ys) / len(ys)

    def on_page(self, window, viewport_height):
        """Where they are looking within a browser window's page, as fractions of its viewport
        (0..1 across, 0..1 down), or None if their eyes are not on it. The page fills the bottom
        of the window (above it: the tabs and the address bar)."""
        at = self.where()
        if at is None or window is None or not viewport_height:
            return None
        x, y = at
        top = window.y + window.h - viewport_height
        if not (window.x <= x <= window.x + window.w and top <= y <= window.y + window.h):
            return None
        return (x - window.x) / max(1, window.w), (y - top) / viewport_height

    # ---- the port ----------------------------------------------------------------------

    def serve(self, port=PORT):
        """Listen for the Mac side on this computer's own port (Lima forwards it from the Mac). One at a time."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", port))
        server.listen(1)
        threading.Thread(target=self._accept, args=(server,), daemon=True).start()
        return server

    def _accept(self, server):
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            self._talk(conn)

    def _talk(self, conn):
        w, h = self.screen()
        try:
            conn.sendall((json.dumps({"screen": [w, h]}) + "\n").encode())
            self.live = True
            self.on_change(True)
            for line in conn.makefile("r"):
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(message, dict):
                    continue
                if message.get("bye"):
                    break
                self.take(message)
        except OSError:
            pass
        finally:
            self.live = False
            self.dot(None)
            if self.show:
                self.show = False
                self.seen(None)
            with self._lock:
                self.points.clear()
            self.on_change(False)
            try:
                conn.close()
            except OSError:
                pass
