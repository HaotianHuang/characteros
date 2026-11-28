"""What a character remembers about you, kept in a small database on this machine.

It stores only what the character did and when: which site, which kind of moment.
Nothing here leaves the computer except the short summary `history` builds, and
only when the character asks its brain for a line.
"""
from __future__ import annotations

import os
import sqlite3
import time
from collections import Counter
from pathlib import Path

STRIKES = ("warning", "offence")  # the moments that count against you
DAY = 86400
ORDINALS = ["first", "second", "third", "fourth", "fifth", "sixth"]


def default_path():
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "memory.db"


def ordinal(n: int) -> str:
    return ORDINALS[n - 1] if 1 <= n <= len(ORDINALS) else f"{n}th"


class Memory:
    def __init__(self, path=None, character="", clock=time.time):
        """`path=None` keeps the memory in RAM only: it forgets when the daemon stops."""
        if path is not None:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Each character has its own connection and uses it from its own thread only.
        self.db = sqlite3.connect(str(path) if path is not None else ":memory:",
                                  check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS moments (ts REAL, character TEXT, kind TEXT, site TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS notes (ts REAL, character TEXT, text TEXT)")
        self.character = character
        self.clock = clock
        self.persistent = path is not None

    def remember(self, kind: str, site=None) -> None:
        with self.db:
            self.db.execute("INSERT INTO moments VALUES (?, ?, ?, ?)",
                            (self.clock(), self.character, kind, site))

    def moments(self, kinds=None, site=None, since=0.0) -> list:
        """(ts, kind, site) rows for this character, oldest first."""
        rows = self.db.execute(
            "SELECT ts, kind, site FROM moments WHERE character = ? AND ts >= ? ORDER BY ts",
            (self.character, since)).fetchall()
        return [r for r in rows
                if (kinds is None or r[1] in kinds) and (site is None or r[2] == site)]

    def note(self, text: str) -> None:
        """Something learned about what the user likes. Repeats refresh the old note."""
        text = " ".join(text.split())[:80]
        if text:
            with self.db:
                self.db.execute("DELETE FROM notes WHERE character = ? AND lower(text) = lower(?)",
                                (self.character, text))
                self.db.execute("INSERT INTO notes VALUES (?, ?, ?)", (self.clock(), self.character, text))

    def notes(self, limit=12) -> list:
        """What it knows about the user's interests, most recently confirmed first."""
        rows = self.db.execute("SELECT text FROM notes WHERE character = ? ORDER BY ts DESC LIMIT ?",
                               (self.character, limit)).fetchall()
        return [r[0] for r in rows]

    def forget(self) -> int:
        with self.db:
            gone = self.db.execute("DELETE FROM moments WHERE character = ?", (self.character,)).rowcount
            gone += self.db.execute("DELETE FROM notes WHERE character = ?", (self.character,)).rowcount
            return gone

    def _start_of_today(self) -> float:
        now = time.localtime(self.clock())
        return time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 0, 0, 0, 0, 0, -1))

    def strikes_today(self, site) -> int:
        return len(self.moments(STRIKES, site, self._start_of_today()))

    def history(self, site=None) -> dict:
        """A short summary of the past, for rules and for the brain."""
        now, today = self.clock(), self._start_of_today()
        facts = {}
        if site:
            facts["strikes_today"] = self.strikes_today(site)
            facts["strikes_this_week"] = len(self.moments(STRIKES, site, now - 7 * DAY))
            facts["sneaks_today"] = len(self.moments(("sneak",), site, today))
            # A habit: at least three strikes in two weeks, most of them in the same hour.
            hours = Counter(time.localtime(ts).tm_hour
                            for ts, _, _ in self.moments(STRIKES, site, now - 14 * DAY))
            if hours:
                hour, count = hours.most_common(1)[0]
                if count >= 3 and count * 2 >= sum(hours.values()):
                    facts["usual_time"] = f"around {(hour - 1) % 12 + 1}{'am' if hour < 12 else 'pm'}"
        trouble = self.moments(STRIKES + ("sneak",))
        if trouble:
            facts["minutes_since_last_trouble"] = int((now - trouble[-1][0]) // 60)
        return facts
