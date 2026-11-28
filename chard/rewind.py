"""Rewind: what was in front of them in the browser, a few lines at a time, so any moment of
the past week can be rebuilt (chard/context.py moment()) after the browser sense, which lets go
after twenty minutes, has forgotten it.

Every little while, if it has changed: the page, the words on the screen, what was under their
eyes and pointer, what held them there, what they had selected or were typing. Kept on this
computer only, a week, then let go; shown and wiped on the memory page. Never a private page (the
sense keeps none) and never while a child uses the computer (no sense then at all).
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from pathlib import Path

EVERY = 15             # seconds between looks at what is in front
KEEP = 7 * 86400       # seconds it is kept
NEAR = 10 * 60         # a moment is rebuilt from what was on tape no longer than this before it
AGAIN = 5 * 60         # the same screen, left as it was, is kept again this often (so a moment in the middle of it is still known)
PRUNE_EVERY = 3600


def _seemed(how) -> str:
    return f"{how['mood']}: {how.get('why', '')}"[:200] if isinstance(how, dict) and how.get("mood") else ""


def snapshot(known: dict) -> dict:
    """What of the sense's context goes on tape: what was in front of them, not what it made of it."""
    page = known.get("page") or {}
    held = [str(h.get("what", ""))[:400] for h in (known.get("what_held_them_here") or [])[:3] if h.get("what")]
    shot = {"title": str(page.get("title") or "")[:160], "url": str(page.get("url") or "")[:300],
            "screen": [str(s)[:500] for s in (known.get("on_their_screen_now") or [])[:4]],
            "eyes": str(known.get("under_their_eyes") or "")[:400], "pointer": str(known.get("under_their_pointer") or "")[:400],
            "held": held, "selected": str(known.get("selected") or "")[:400], "typing": str(known.get("typing_here") or "")[-300:],
            "down": page.get("how_far_down_percent"),
            # (how they seemed, by their hands: the mood and why, not how strongly, which changes by the second)
            "seemed": _seemed(known.get("how_they_seem"))}
    return {k: v for k, v in shot.items() if v not in ("", [], None)}


class Rewind:
    def __init__(self, path: Path, clock=time.time, keep=KEEP):
        self.path, self.clock, self.keep = Path(path), clock, keep
        self._last, self._last_at, self._pruned = None, 0.0, 0.0
        self._lock = threading.Lock()

    def record(self, known: dict) -> bool:
        """Keep what is in front of them now, if it is not what was there last time."""
        if not known or not (known.get("page") or {}).get("title"):
            return False
        shot = snapshot(known)
        self._still_there()
        now = self.clock()
        if shot == self._last and now - self._last_at < AGAIN:
            return False
        self._last, self._last_at = shot, now
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a") as f:
                f.write(json.dumps(dict(shot, ts=math.floor(now * 10) / 10)) + "\n")   # (down: never after the moment it was)
            if now - self._pruned > PRUNE_EVERY:
                self._pruned = now
                self._prune(now)
        return True

    def _still_there(self):
        """It looked, and the browser was in front: when, kept in a file of its own (so "now" can be told)."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.with_suffix(".seen").write_text(str(round(self.clock(), 1)))
        except OSError:
            pass

    def seen_at(self) -> float:
        """When it last looked with the browser in front (0: never)."""
        try:
            return float(self.path.with_suffix(".seen").read_text())
        except (OSError, ValueError):
            return 0.0

    def _rows(self):
        try:
            lines = self.path.read_text().splitlines()
        except OSError:
            return []
        rows = []
        for line in lines:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        return rows

    def _prune(self, now):
        rows = [r for r in self._rows() if now - r.get("ts", 0) <= self.keep]
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r) + "\n" for r in rows))
        os.replace(tmp, self.path)

    def at(self, when: float) -> dict | None:
        """What was in front of them at that moment: the last thing put on tape before it (not
        long before), with "ts" when it was; None if nothing was."""
        with self._lock:
            rows = self._rows()
        before = [r for r in rows if r.get("ts", 0) <= when]
        if not before or when - before[-1]["ts"] > NEAR:
            return None
        return before[-1]

    def between(self, since: float, until: float) -> list:
        with self._lock:
            return [r for r in self._rows() if since <= r.get("ts", 0) <= until]

    def span(self):
        """(first, last, how many) on tape, or None."""
        rows = self._rows()
        return (rows[0]["ts"], rows[-1]["ts"], len(rows)) if rows else None

    def visits(self, most=300) -> list:
        """The pages on it, newest first: [(first ts, last ts, title, how many looks)], one for each stay."""
        out = []
        for r in self._rows():
            if out and out[-1][2] == r.get("title", ""):
                out[-1] = (out[-1][0], r["ts"], out[-1][2], out[-1][3] + 1)
            else:
                out.append((r["ts"], r["ts"], r.get("title", ""), 1))
        return list(reversed(out))[:most]

    def remove(self, first: float, last: float) -> int:
        """Take out what was kept between two moments (one stay on a page). How many looks went."""
        with self._lock:
            rows = self._rows()
            kept = [r for r in rows if not first <= r.get("ts", 0) <= last]
            if len(kept) == len(rows):
                return 0
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text("".join(json.dumps(r) + "\n" for r in kept))
            os.replace(tmp, self.path)
            self._last = None
            return len(rows) - len(kept)

    def wipe(self):
        with self._lock:
            self._last = None
            for path in (self.path, self.path.with_suffix(".seen")):
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
