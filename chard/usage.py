"""How long the screen has been in use today, for a daily limit. One small file:

  ~/.local/state/characteros/usage.json:  {"2026-11-21": 5400.0}
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "usage.json"


class Usage:
    def __init__(self, path=None, today=lambda: time.strftime("%Y-%m-%d")):
        self.path = Path(path) if path else None
        self.today = today
        self.days = {}
        self._unsaved = 0.0
        if self.path and self.path.exists():
            try:
                self.days = {k: float(v) for k, v in json.loads(self.path.read_text()).items()}
            except (OSError, ValueError):
                self.days = {}

    def add(self, seconds: float) -> None:
        day = self.today()
        self.days[day] = self.days.get(day, 0.0) + seconds
        self._unsaved += seconds
        if self._unsaved >= 30:  # a crash loses half a minute at most
            self.save()

    def minutes_today(self) -> float:
        return self.days.get(self.today(), 0.0) / 60

    def save(self) -> None:
        self._unsaved = 0.0
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            recent = dict(sorted(self.days.items())[-14:])  # two weeks is plenty
            self.path.write_text(json.dumps(recent))
