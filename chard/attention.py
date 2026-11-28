"""What you are meant to be doing, and whether you have wandered off from it.

There are two ways the system comes to know. You can say so: a small box on the dock, or
telling a character ("I'm meant to be writing the report"). Or it can see for itself: the
compositor knows which window has been in front, minute by minute, so when one thing has
had most of the last quarter of an hour, that is evidently what you are working on.

Knowing that, a visit to one of the places time goes means something. If you said what you
meant to do, the companion asks whether this is that, and if you stay, the fox shuts the tab
and brings your work back to the front. If it only gathered it from watching, it asks once
and leaves it at that: it was your computer first.

The goal you set is kept in ~/.local/state/characteros/goal.json until you say you are done, or
for a sitting (LASTS, two hours), whichever comes first: it is not meant to follow you about all day.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections import deque
from pathlib import Path

WINDOW = 15 * 60      # how far back "what they have been doing" looks
ENOUGH = 8 * 60       # ...and how much of that one thing must have had, to count as the work in hand
GRACE = 10 * 60       # "it's a break": how long it says nothing more
LASTS = 2 * 60 * 60   # a goal is for a sitting: after this long it wears off of itself


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "goal.json"


MEANT = re.compile(r"(?:i'?m|i am|i was)\s+(?:meant|supposed)\s+to\s+(?:be\s+)?(.+)|i\s+(?:should|ought to)\s+be\s+(.+)|"
                   r"i\s+(?:need|have|want)\s+to\s+(?:finish|write|work on|get|do|study|read|fix|ship|revise|prepare|draft)\b(.*)|"
                   r"(?:my goal(?: today)? is|today i(?:'m| am)|i'?m working on|i am working on|keep me on|goal:)\s*(?:to\s+)?(.+)", re.I)


def heard_goal(said: str) -> str:
    """What they said they are meant to be doing, in their words ("writing the report"), or ""."""
    said = " ".join(str(said).split())
    found = MEANT.search(said)
    if not found:
        return ""
    whole = found.group(0)
    what = next((g for g in found.groups() if g is not None), "").strip(" .!,")
    if found.group(3) is not None:   # "I need to finish the chapter": keep the verb
        verb = re.search(r"to\s+(finish|write|work on|get|do|study|read|fix|ship|revise|prepare|draft)\b", whole, re.I).group(1)
        what = f"{verb} {what}".strip()
    what = re.sub(r"\b(right now|today|now|please|okay|ok)\b[.! ]*$", "", what, flags=re.I).strip(" .!,")
    return what[:120] if len(what) >= 3 else ""


OPENERS = re.compile(r"^(?:(?:ok|okay|right|so|alright|hey fox|fox)[,!. ]+)*(?:(?:today|this morning|this afternoon|tonight)[, ]+)?"
                     r"(?:(?:i(?:'ve| have)? )?got to|i(?:'m| am) going to|(?:i(?:'m| am) )?gonna|(?:i )?gotta|i must|(?:i )?need to|"
                     r"(?:i )?have to|i want to|i(?:'d| would) like to|i(?:'m| am) trying to|i(?:'m| am)(?=\s+\w+ing\b)|let'?s|time to|"
                     r"help me|(?:focus|goal|todo|to do)\s*:)\s+", re.I)


def goal_words(said: str) -> str:
    """The goal in a sentence Jev was sure was one but the phrases above missed ("gotta get these
    slides done before lunch"): the sentence, less how it began and how it ended."""
    said = " ".join(str(said).split()).strip(" .!")
    what = OPENERS.sub("", said)
    what = re.sub(r"\b(right now|today|now|please|okay|ok|for me)\b[.! ]*$", "", what, flags=re.I).strip(" .!,")
    return (what or said)[:120]


def wants_a_break(said: str) -> bool:
    said = said.lower()
    return any(p in said for p in ("break", "it's fine", "its fine", "it is fine", "leave it", "let me", "five minutes", "ten minutes",
                                   "this is for it", "it's for", "research", "i know", "not now", "in a minute"))


def gives_in(said: str) -> bool:
    said = said.lower()
    return any(p in said for p in ("you're right", "youre right", "you are right", "drift", "close it", "take it away", "ok ok",
                                   "fine, close", "back to work", "get me back", "busted"))


def finished(said: str) -> bool:
    said = said.lower()
    return any(p in said for p in ("i'm done", "im done", "i am done", "done with", "finished", "that's it for", "goal done", "clear my goal",
                                   "forget the goal", "no goal"))


class Attention:
    def __init__(self, path=None, clock=time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self._goal = None           # {"what", "since"}: what they said they are meant to be doing (see goal)
        self.seen = deque()         # (when, key, label, window id, tab id) for each second something was in front
        self.excused_until = 0.0    # "it's a break": nothing more is said until then
        self.strays = 0             # times the tab has been shut on them since the goal was set
        if self.path:
            try:
                saved = json.loads(self.path.read_text())
                if saved.get("what"):
                    self.goal = {"what": str(saved["what"])[:120], "since": float(saved["since"])}  # (if it has not worn off)
            except (OSError, ValueError, TypeError):
                pass

    @property
    def goal(self):
        """What they said they are meant to be doing, for a sitting: it wears off after LASTS."""
        if self._goal and self.clock() - self._goal["since"] > LASTS:
            self._goal = None
        return self._goal

    @goal.setter
    def goal(self, value):
        self._goal = value

    def set_goal(self, what: str):
        what = " ".join(str(what).split()).strip(" .")[:120]
        self.goal = {"what": what, "since": self.clock()} if what else None
        self.strays, self.excused_until = 0, 0.0
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.goal or {}) + "\n")
        return self.goal

    def note(self, key, label, window=None, tab=None, distraction=False):
        """A second with this in front. `key` is what it is (a site and page, or a program);
        the places time goes are not counted as work, whatever the hour."""
        now = self.clock()
        if key and not distraction:
            self.seen.append((now, key, label, window, tab))
        while self.seen and now - self.seen[0][0] > WINDOW:
            self.seen.popleft()

    def work_in_hand(self):
        """What has evidently been their work lately: the one thing that had most of the last
        quarter of an hour. {"label", "window", "tab", "seconds"}, or None."""
        totals, last = {}, {}
        for _when, key, label, window, tab in self.seen:
            totals[key] = totals.get(key, 0) + 1
            last[key] = (label, window, tab)
        if not totals:
            return None
        key = max(totals, key=totals.get)
        if totals[key] < ENOUGH:
            return None
        label, window, tab = last[key]
        return {"label": label, "window": window, "tab": tab, "seconds": totals[key]}

    def lately(self, most=5, leave_out=lambda key: False):
        """What has been in front in the last quarter of an hour, the latest first, each with its
        minutes: [{"what", "minutes"}]. (Only what counts as work is noted at all; `leave_out` a key
        not to be told of, a private page's.)"""
        minutes, order = {}, []
        for _when, key, label, _window, _tab in reversed(self.seen):
            if leave_out(key):
                continue
            if key not in minutes:
                order.append((key, label))
                minutes[key] = 0
            minutes[key] += 1
        return [{"what": label, "minutes": round(minutes[key] / 60, 1)} for key, label in order if minutes[key] >= 30][:most]

    def latest_work(self):
        """The window (and tab) of whatever was last in front that was not a place time goes:
        what to bring back. {"label", "window", "tab"}, or None."""
        if not self.seen:
            return None
        _when, _key, label, window, tab = self.seen[-1]
        return {"label": label, "window": window, "tab": tab}

    def task(self):
        """What they are meant to be on, and how it is known: (what, explicit), or (None, False)."""
        if self.goal:
            return self.goal["what"], True
        work = self.work_in_hand()
        return (work["label"], False) if work else (None, False)

    def excuse(self, seconds=GRACE):
        self.excused_until = self.clock() + seconds

    def excused(self) -> bool:
        return self.clock() < self.excused_until
