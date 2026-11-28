"""What the Fox dreams of: a word or two at a time, from what the two of you read today.

Asleep on a grown-up's desk, now and then a small bubble rises from it with one word in it, and fades:
"Borges", "Exactitude", "Heron". Nothing is said and nothing is asked; it is only that it was there while
you read. The words come from the notebook (chard/notebook.py), the titles of the pages read in the last
day, one word from each: the one most like a name. The shell draws the bubbles (shell/cast.py, "dreams").
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .notebook import clean_title

# Words a title is made of that are not what it is about.
PLAIN = set("""a an the and or but of in on at to for from by with about into over under after before as is are was were be
been being it its this that these those what which who whom whose why how when where your you our we my me i he she they
them his her their not no new vs via all any some more most very just than then so do does did can could would should will
part chapter page pages home index welcome login sign search results result news blog post posts article review edition
official site online free best guide introduction overview update updates notes note story stories video videos watch
account accounts settings dashboard inbox untitled tab loading gmail mail outlook calendar docs drive
wikipedia youtube google reddit github medium substack twitter facebook amazon""".split())
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]{3,}")


def word_of(title: str) -> str:
    """The word of a title most like what it is about. A short title is kept whole ("Grey heron"); in a longer
    one written in sentence case, a name (a capital
    not at its start) if there is one, else its first long word; in Title Case, what it is "of", or its longest word.
    "" if none will do."""
    title = clean_title(title)
    for mark in (" - ", " | ", " \u2014 ", " \u2013 ", " \u00b7 "):   # (the site's name, even after a short title)
        head, found, tail = title.rpartition(mark)
        if found and head.strip() and tail.strip().lower() in PLAIN:
            title = head.strip()
    every = re.findall(r"[A-Za-z][A-Za-z'\u2019-]*", title)
    if 2 <= len(every) <= 3 and len(title) <= 18 and re.fullmatch(r"[A-Za-z'\u2019-]+( [A-Za-z'\u2019-]+){1,2}", title) \
            and sum(w.lower() not in PLAIN for w in every) >= 2:
        return title[0].upper() + title[1:]   # ("Arctic fox", "Grey heron", "War and Peace": a short title, whole)
    words = [w.strip("'\u2019-") for w in WORD.findall(title)]
    words = [w for w in words if len(w) >= 4 and w.lower() not in PLAIN]
    if not words:
        return ""
    capitals = [w for w in every[1:] if w[0].isupper() and w.lower() not in PLAIN]
    title_case = len(capitals) >= max(1, (len([w for w in every[1:] if w.lower() not in PLAIN]) + 1) // 2) and len(every) > 2
    names = [w for w in words if w[0].isupper() and not w.isupper() and w != every[0]]
    after_of = [w for w in words if title_case and " of " in f" {title.lower()} " and
                f" {w.lower()}" in title.lower().split(" of ", 1)[1].join("  ")]
    if after_of:   # ("The Library of Babel": what it is of)
        best = max(after_of, key=len)
    elif title_case or not names:
        best = max(words, key=len) if title_case or every[0][0].isupper() and len(every) <= 2 else \
            next((w for w in words if len(w) >= 5), max(words, key=len))
    else:
        best = max(names, key=len)
    return best[0].upper() + best[1:] if len(best) <= 14 else ""


def words(rows, now: float = None, hours: float = 20, most: int = 8) -> list:
    """Up to `most` words to dream of, newest first, each once: from the pages read in the last `hours`."""
    now = time.time() if now is None else now
    found, seen = [], set()
    for row in reversed(rows):
        if row.get("ts", 0) < now - hours * 3600:
            break
        if row.get("kind") != "read":
            continue
        word = word_of(row.get("text", ""))
        if word and word.lower() not in seen:
            seen.add(word.lower())
            found.append(word)
            if len(found) >= most:
                break
    return found


def default_night() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "dreamt.json"


class Night:
    """What it dreamt of lately, for a line on the morning's start page: [(when, word)]. Kept apart from the
    journal, and only ever shown while the word is still one it may dream of (a page burnt in the fireplace
    goes from the notebook, and so from its dreams, and so from here)."""

    def __init__(self, path=None, clock=time.time):
        self.path, self.clock = (Path(path) if path else None), clock
        self.dreamt = []
        try:
            self.dreamt = [(float(t), str(w)) for t, w in json.loads(self.path.read_text())][-40:] if self.path else []
        except (OSError, ValueError, TypeError):
            self.dreamt = []

    def add(self, word: str):
        now = self.clock()
        self.dreamt = [(t, w) for t, w in self.dreamt if now - t < 86400][-39:] + [(now, str(word)[:24])]
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fresh = self.path.with_suffix(".new")
                fresh.write_text(json.dumps(self.dreamt))
                fresh.replace(self.path)
            except OSError:
                pass

    def keep_only(self, still: list) -> int:
        """After a page is burnt: what it dreamt of that page, out of the file too. How many went."""
        keep = {w.lower() for w in still}
        before = len(self.dreamt)
        self.dreamt = [(t, w) for t, w in self.dreamt if w.lower() in keep]
        if len(self.dreamt) != before and self.path:
            try:
                self.path.write_text(json.dumps(self.dreamt))
            except OSError:
                pass
        return before - len(self.dreamt)

    def of(self, still: list, hours: float = 14, most: int = 3) -> list:
        """The different words it dreamt of in the last `hours`, oldest first, only those in `still`."""
        now, keep, seen = self.clock(), {w.lower() for w in still}, []
        for t, w in self.dreamt:
            if now - t < hours * 3600 and w.lower() in keep and w not in seen:
                seen.append(w)
        return seen[-most:]


def clock_said(when: float) -> str:
    at = time.localtime(when)
    return f"{at.tm_hour % 12 or 12}:{at.tm_min:02d} {'am' if at.tm_hour < 12 else 'pm'}"


def night_began(now: float = None) -> float:
    """When the night being kept began: six in the evening (yesterday's, until six this evening). So a star
    this evening and this morning's sunrise are never in the same night."""
    now = time.time() if now is None else now
    at = time.localtime(now)
    evening = time.mktime((at.tm_year, at.tm_mon, at.tm_mday, 18, 0, 0, 0, 0, -1))
    if at.tm_hour < 18:
        at = time.localtime(evening - 86400)
        evening = time.mktime((at.tm_year, at.tm_mon, at.tm_mday, 18, 0, 0, 0, 0, -1))
    return evening


def sky(stars, sunrise: float = None, shower: str = None, gazed: float = None) -> str:
    """The night's shooting stars as a line for the notebook, and the Fox up for the sunrise. `stars`:
    [(when, seen, slept)], oldest first; `sunrise`: when it got up to watch the sun come up; `shower`: the
    meteor shower whose night it was ("the Geminids"); `gazed`: when it first sat and looked up at the moon."""
    line = _stars(stars)
    if shower and stars:
        line = f"It was the night of {shower}. {line}"
    if gazed is not None:
        who = "it" if "the Fox" in line else "the Fox"
        line = f"{line} At {clock_said(gazed)} {who} sat a while looking up at the moon.".strip()
    if sunrise is not None:
        who = "it" if "the Fox" in line else "the Fox"
        line = f"{line} At {clock_said(sunrise)} {who} got up to watch the sun rise.".strip()
    return line


def _stars(stars) -> str:
    if not stars:
        return ""
    at = time.localtime(stars[0][0])
    clock = f"{at.tm_hour % 12 or 12}:{at.tm_min:02d} {'am' if at.tm_hour < 12 else 'pm'}"
    seen, slept = sum(1 for s in stars if s[1]), all(s[2] for s in stars)
    if len(stars) == 1:
        line = f"A shooting star went over the desktop at {clock}"
        fox = "; the Fox watched it go" if seen else "; the Fox slept through it" if slept else ""
    else:
        count = {2: "Two", 3: "Three", 4: "Four", 5: "Five"}.get(len(stars), str(len(stars)))
        line = f"{count} shooting stars went over the desktop, the first at {clock}"
        fox = (f"; the Fox watched {'one' if seen == 1 else 'them all' if seen == len(stars) else str(seen)} go" if seen
               else "; the Fox slept through them all" if slept else "")
    return line + fox + "."
