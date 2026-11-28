"""Things the companion was asked to bring back: "remind me of this tomorrow at nine".

They are kept in a file, so they outlast the computer being turned off: one that came due
while it was off is brought up the next time you sit down.

  ~/.local/state/characteros/reminders.json:  [{"due": 1795400000.0, "what": "...", "url": "https://..."}]
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "reminders.json"


def parse_when(text: str, now: float):
    """When they meant, as a time: "+20m", "+2h", "+3d", "16:30", "tomorrow", "tomorrow 09:00",
    "4pm". None if it cannot be made out. A time of day already past means tomorrow."""
    text = " ".join(str(text).lower().split())
    step = re.fullmatch(r"\+?\s*(\d+)\s*(m|min|mins|minutes?|h|hours?|d|days?)", text)
    if step:
        unit = step.group(2)[0]
        return now + int(step.group(1)) * {"m": 60, "h": 3600, "d": 86400}[unit]
    tomorrow = "tomorrow" in text
    clock = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text.replace("tomorrow", ""))
    today = time.localtime(now)
    if clock and (clock.group(2) or clock.group(3) or not tomorrow):
        hour, minute = int(clock.group(1)), int(clock.group(2) or 0)
        if clock.group(3) == "pm" and hour < 12:
            hour += 12
        if clock.group(3) == "am" and hour == 12:
            hour = 0
        if hour > 23 or minute > 59:
            return None
    elif tomorrow:
        hour, minute = 9, 0
    else:
        return None
    due = time.mktime((today.tm_year, today.tm_mon, today.tm_mday, hour, minute, 0, 0, 0, -1))
    if tomorrow or due <= now:
        due += 86400
    return due


class Reminders:
    def __init__(self, path=None, clock=time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self.rows = []
        if self.path:
            try:
                self.rows = [r for r in json.loads(self.path.read_text()) if isinstance(r, dict) and "due" in r and r.get("what")]
            except (OSError, ValueError):
                pass

    def _save(self):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fresh = self.path.with_name(self.path.name + ".new")
            fresh.write_text(json.dumps(self.rows, indent=1) + "\n")
            os.replace(fresh, self.path)

    def add(self, when: str, what: str, url: str = ""):
        """Keep it. Returns when it will come due (a time), or None if `when` made no sense."""
        due = parse_when(when, self.clock())
        what = " ".join(str(what).split())[:200]
        if due is None or not what:
            return None
        self.rows.append({"due": due, "what": what, "url": url if str(url).startswith("http") else "", "asked": self.clock()})
        self.rows = sorted(self.rows, key=lambda r: r["due"])[-50:]
        self._save()
        return due

    def due(self) -> list:
        """Those whose time has come, taken off the list."""
        now = self.clock()
        ready = [r for r in self.rows if r["due"] <= now]
        if ready:
            self.rows = [r for r in self.rows if r["due"] > now]
            self._save()
        return ready
