"""How they seem, from their hands: frustrated, confused or lost, read from how the pointer moves,
what they press, how they scroll and type in the browser (extension/sense.js measures; this judges).

After the description of libraries.dev's mood-recognition model (a paid model for React apps, not
used here): the same moods and the same kinds of signs, but hand-written rules with plain
thresholds rather than a learnt model, so it can be read and argued with. Only positions, timings
and facts about what is under the pointer reach it (a button, disabled, its name); never what is typed.

  frustrated  pressing something that cannot be pressed, quick presses on one spot or on nothing,
              shaking the pointer, a form sent again as it was after it would not take it, deleting
              more than typing
  confused    circling one spot, hovering round a control without pressing it
  lost        scrolling back and forth pressing nothing, opening section after section

One number for how strongly (0..1): up at once, held a second once calm, then easing back over a
few seconds (more slowly while the pointer rests: someone stuck may be reading). At ALERT the Fox
notices (a page.stuck reflex) and knows it when they ask.
"""
from __future__ import annotations

import math

ALERT = 0.65
HOLD = 1.0              # seconds a reading is held once the signs stop
EASE, EASE_RESTING = 2.5, 12.0   # seconds for the reaction to halve, moving / with the pointer resting


def judge(signals: dict) -> tuple:
    """(mood, strength 0..1, why) from one measure of the page's signs; ("neutral", 0.0, "") if none."""
    s = signals or {}
    label = str(s.get("label") or "")[:60]
    named = f"“{label}”" if label else "something"
    seen = []   # (mood, strength, why)
    n = int(s.get("disabled") or 0)
    if n:
        seen.append(("frustrated", 0.7 + 0.1 * min(n - 1, 2), f"pressed {named}, which can't be pressed" + (f", {n} times" if n > 1 else "")))
    n = int(s.get("same_spot") or 0)
    if n >= 3:
        seen.append(("frustrated", 0.7 if n < 5 else 0.9, f"pressed the same spot {n} times quickly" + (f" ({named})" if label else "")))
    n = int(s.get("shake") or 0)
    if n >= 4:
        seen.append(("frustrated", 0.7 if n < 7 else 0.85, "shook the pointer back and forth"))
    n = int(s.get("on_nothing") or 0)
    if n >= 3:
        seen.append(("frustrated", 0.55, f"pressed on nothing, {n} times"))
    if s.get("sent_again"):
        seen.append(("frustrated", 0.8, "sent the form again as it was, after it would not take it"))
    n = int(s.get("deleting") or 0)
    if n >= 8:
        seen.append(("frustrated", 0.45, "deleting more than typing"))
    circling = float(s.get("circling") or 0)
    if circling >= 1.5:
        seen.append(("confused", 0.55 if circling < 3 else 0.7, "circled one spot with the pointer"))
    if s.get("hovering"):
        seen.append(("confused", 0.5, f"hovered round {named} without pressing it"))
    n = int(s.get("scroll_back") or 0)
    if n >= 3:
        seen.append(("lost", 0.6 if n < 5 else 0.75, "scrolled back and forth, pressing nothing"))
    n = int(s.get("sections") or 0)
    if n >= 4 and int(s.get("other_presses") or 0) <= 1:
        seen.append(("lost", 0.65, f"opened section after section ({n})"))
    if not seen:
        return "neutral", 0.0, ""
    best = max(seen, key=lambda x: x[1])
    same = [x for x in seen if x[0] == best[0]]
    strength = min(0.95, best[1] + 0.1 * (len(same) - 1))   # (more signs of the same: surer)
    return best[0], round(strength, 2), "; ".join(x[2] for x in sorted(same, key=lambda x: -x[1]))


class Unease:
    """The reading for one page, smoothed so it never flickers."""

    def __init__(self):
        self.mood, self.why, self.label, self.at = "neutral", "", "", None
        self._level, self._since, self._resting = 0.0, 0.0, False   # (the level as of _since)
        self.stuck_at = -1e18     # when it last crossed ALERT (told once a minute at most)

    def level(self, now: float) -> float:
        if now - self._since <= HOLD:
            return self._level
        half = EASE_RESTING if self._resting else EASE
        return self._level * math.pow(0.5, (now - self._since - HOLD) / half)

    def take(self, signals: dict, now: float) -> bool:
        """One measure from the page. True if it has just crossed ALERT (worth the Fox noticing)."""
        mood, strength, why = judge(signals)
        before = self.level(now)
        self._resting = bool((signals or {}).get("resting"))
        if strength > 0 and (strength >= before or mood == self.mood):   # (calm, or a weaker other mood: it eases on as it was)
            self.mood, self.why, self.label = mood, why, str((signals or {}).get("label") or "")[:60]
            at = (signals or {}).get("at")
            self.at = [float(at[0]), float(at[1])] if isinstance(at, (list, tuple)) and len(at) == 2 else self.at
            self._level, self._since = max(strength, before), now
        crossed = before < ALERT <= self.level(now) and now - self.stuck_at >= 60
        if crossed:
            self.stuck_at = now
        return crossed

    def reading(self, now: float) -> dict | None:
        """{"mood", "why", "how_strongly", "about"} while it is 0.3 or more, else None."""
        level = self.level(now)
        if level < 0.3 or self.mood == "neutral":
            return None
        return dict({"mood": self.mood, "why": self.why, "how_strongly": round(level, 2)},
                    **({"about": self.label} if self.label else {}))
