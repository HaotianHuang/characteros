"""Opening things from the dock, for small hands. A child presses a picture, nothing
happens for three seconds, so they press it five more times. So: one press starts the
app, more presses while it is starting do nothing, and once its window is up a press
brings that window to the front instead of opening another."""
from __future__ import annotations

import time

PATIENCE = 15.0  # how long an app gets to put a window up before a press may start it again


class Launcher:
    def __init__(self, backend, run, clock=time.monotonic):
        self.backend, self.run, self.clock = backend, run, clock
        self.starting = {}  # app id -> (when it was pressed, the windows there were then)
        self.windows = {}   # app id -> the window that app put up

    def _windows(self):
        try:
            return self.backend.list_windows()
        except (RuntimeError, OSError):
            return []

    def _ids(self):
        return {w.id for w in self._windows()}

    def press(self, app) -> str:
        """The user pressed this app's picture: "focused", "wait" or "started"."""
        windows = self._windows()
        ids = {w.id for w in windows}
        mine = self.windows.get(app["id"])
        if mine not in ids and app.get("window"):
            # One it did not see open (it was started before the characters last restarted),
            # known by the name the app gives its windows.
            mine = next((w.id for w in windows if w.app_id == app["window"]), None)
        if mine in ids:
            try:
                self.backend.focus(mine)
            except (RuntimeError, OSError):
                pass
            return "focused"
        pressed = self.starting.get(app["id"])
        if pressed and self.clock() - pressed[0] < PATIENCE:
            return "wait"
        self.starting[app["id"]] = (self.clock(), ids)
        self.run(app["command"])
        return "started"

    def tick(self):
        """Notice windows that have appeared. Returns the apps that just finished starting."""
        if not self.starting:
            return []
        ids, done = self._ids(), []
        taken = set(self.windows.values())
        for app_id, (pressed, before) in sorted(self.starting.items(), key=lambda item: item[1][0]):
            new = sorted(ids - before - taken)
            if new:
                self.windows[app_id] = new[0]
                taken.add(new[0])
                done.append(app_id)
            elif self.clock() - pressed >= PATIENCE:
                done.append(app_id)  # it never showed; let a press try again
        for app_id in done:
            del self.starting[app_id]
        return done
