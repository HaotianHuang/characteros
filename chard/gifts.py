"""Gifts (Act III): once a day at most, the Fox brings you something, and drops it at your feet.

What it brings is from your own reading: a page you read a while ago, and have not been back to,
that bears on one of your threads (chard/threads.py) without being part of it yet: "From
September. For your herons thread." It lands as a folded paper on the ground; pressed, the page
opens at the very words.

It looks only in the library on this computer: no search on the web is made for it, so nothing of
what you think about leaves the machine to find it. Rare by design: once a day, not before ten in
the morning, only when you have just come back to the computer, and never the same page twice.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .library import at_words, landing_words
from .threads import _norm, terms_of

LATEST_HOUR = int(os.environ.get("CHARACTEROS_GIFTS_FROM", 10))   # not before this hour of the morning
FORGOTTEN = 10 * 86400    # not been back to it for this long at least
GIFTS_A_DAY = 1


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "gifts.json"


def pick(library, threads, given=(), now=None):
    """Something to bring: {"thread", "title", "source", "link", "said", "when"}, or None. A page
    of theirs not visited for a while, sharing at least two of a thread's words, not one of the
    thread's own, not given before."""
    now = time.time() if now is None else now
    for thread in threads:
        own = {e["source"] for e in thread["entries"]}
        words = [w for w in thread["words"]]
        for hit in library.search(" ".join(words) + " " + " ".join(thread["name"].split(" and ")), limit=12):
            if hit["kind"] not in ("read", "held") or hit["source"] in own or hit["source"] in given:
                continue
            last = library.db.execute("SELECT last FROM texts WHERE source = ?", (hit["source"],)).fetchone()
            if not last or now - last[0] < FORGOTTEN:
                continue
            row = library.db.execute("SELECT w.body FROM texts t JOIN words w ON w.rowid = t.id WHERE t.source = ?",
                                     (hit["source"],)).fetchone()
            body = row[0] if row else hit["passage"]
            shared = set(terms_of(hit["title"], body, most=40)) & {_norm(w) for w in words}
            if len(shared) < min(2, len(words)):
                continue
            said = landing_words(body, " ".join(words), most=12)
            link = at_words(hit["source"], said) if said and hit["source"].startswith(("http://", "https://")) else hit["source"]
            return {"thread": thread["name"], "title": hit["title"], "source": hit["source"], "link": link, "said": said,
                    "when": time.strftime("%B", time.localtime(last[0])) if now - last[0] > 40 * 86400
                    else time.strftime("%a %d %b", time.localtime(last[0])).replace(" 0", " ")}
    return None


def line(gift) -> str:
    """What the Fox says as it drops it: short."""
    when = gift["when"]
    return f"From {when}. For your {gift['thread']} thread."


class Gifts:
    def __init__(self, path=None, clock=time.time):
        self.path, self.clock = Path(path) if path else default_path(), clock
        try:
            kept = json.loads(self.path.read_text())
        except (OSError, ValueError):
            kept = {}
        self.given = list(kept.get("given", []))     # [{"source", "at", "opened"}]

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"given": self.given[-400:]}))
            tmp.replace(self.path)
        except OSError:
            pass

    def due(self) -> bool:
        """May it bring one now? Not before ten, and once a day."""
        now = self.clock()
        if time.localtime(now).tm_hour < LATEST_HOUR:
            return False
        today = time.strftime("%Y-%m-%d", time.localtime(now))
        return sum(1 for g in self.given if time.strftime("%Y-%m-%d", time.localtime(g["at"])) == today) < GIFTS_A_DAY

    def bring(self, library, threads):
        """Something to bring now, kept as given; or None."""
        if not self.due() or not threads:
            return None
        gift = pick(library, threads, {g["source"] for g in self.given}, self.clock())
        if gift is not None:
            self.given.append({"source": gift["source"], "at": self.clock(), "opened": False})
            self.save()
        return gift

    def opened(self, source):
        for g in self.given:
            if g["source"] == source:
                g["opened"] = True
        self.save()
