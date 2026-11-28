"""The Margin: pencil marks in the pages you read, kept on this computer, there again next time.

Every page has a margin. The Fox writes in it in pencil, small and rare: the note it left by the
passage that mattered when it read the page for you; what you asked it to note ("note that this is
the bit for the essay"), in your name or its own; and, now and then, a connection: a paragraph
you stayed on is like something you read on another day, and the pencil says so ("like Field
Notes, Tue 17 Nov"). Click that and the other page opens at those very words.

The marks are kept by the page's address (less its #part and the trackers' bits of the query),
so they come back however you get there, in a month or a year. Rub one out and it is gone for good.

  python3 -m chard.margin list          every mark kept
"""
from __future__ import annotations

import os
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

from .library import keywords

TRACKERS = re.compile(r"^(utm_|fbclid$|gclid$|mc_|ref$|ref_src$|si$|igsh$|_hs)", re.I)
CONNECT_SHARED = 3        # rare words a paragraph must share with something from another day to be "like" it
CONNECTIONS_A_DAY = 4     # and never more of those a day than this...
CONNECTION_GAP = 15 * 60  # ...nor closer together than this, in seconds


def page_key(url: str) -> str:
    """A page, however you get there: no scheme, no "www.", no #part, no tracker in the query."""
    parts = urlsplit(str(url))
    if parts.scheme not in ("http", "https"):
        # A document's own path (Write's margin) is kept whole: "Draft #2.docx" is not "Draft ". Only an
        # address with a scheme has a #part to drop.
        return str(url).split("#")[0] if parts.scheme and not str(url).startswith("/") else str(url)
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKERS.match(k)))
    host = parts.netloc.lower().removeprefix("www.")
    return f"{host}{parts.path.rstrip('/') or '/'}{'?' + query if query else ''}"


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "margin.db"


class Margin:
    def __init__(self, path=None, clock=time.time):
        self.clock = clock
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path) if path else ":memory:", check_same_thread=False)
        self._lock = threading.Lock()
        self.db.execute("CREATE TABLE IF NOT EXISTS marks (id INTEGER PRIMARY KEY, page TEXT, url TEXT, words TEXT, note TEXT, "
                        "who TEXT, kind TEXT, link TEXT, at REAL)")
        self.db.execute("CREATE INDEX IF NOT EXISTS marks_page ON marks (page)")
        self.db.commit()

    def keep(self, url: str, words: str, note: str, who: str = "fox", kind: str = "note", link: str = "") -> int:
        """A pencil mark by `words` on the page at `url`. `who`: "fox" or "you". `kind`: "note"
        (what it or you wrote), "connection" (like something read on another day: `link` opens it), "paw"
        (only the Fox's paw print, where it found the crux: `note` may be empty).
        The same words on the same page again rewrite that mark, if it is the same hand's: the Fox never writes over
        a note of theirs (its own goes beside it). Its id, or 0 if nothing to keep."""
        words, note = " ".join(str(words).split())[:300], " ".join(str(note).split())[:300]
        if not words or not url:
            return 0
        page = page_key(url)
        with self._lock, self.db:
            row = self._same(page, words, who)
            if row:
                self.db.execute("UPDATE marks SET note = ?, who = ?, kind = ?, link = ?, at = ? WHERE id = ?",
                                (note, who, kind, link, self.clock(), row[0]))
                return row[0]
            return self.db.execute("INSERT INTO marks (page, url, words, note, who, kind, link, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                   (page, str(url)[:600], words, note, who, kind, link, self.clock())).lastrowid

    def _same(self, page, words, who):
        theirs = "= 'you'" if who == "you" else "!= 'you'"
        return self.db.execute(f"SELECT id FROM marks WHERE page = ? AND lower(words) = lower(?) AND who {theirs}",
                               (page, words)).fetchone()

    def find(self, url: str, words: str, who: str = "fox") -> int:
        """The id of the mark that hand already has by those words on that page, or 0."""
        words = " ".join(str(words).split())[:300]
        with self._lock:
            row = self._same(page_key(url), words, who) if words and url else None
        return row[0] if row else 0

    def on(self, url: str) -> list:
        """The marks in the margin of that page, in the order they were made:
        [{"id", "words", "note", "who", "kind", "link", "when" (e.g. "Tue 17 Nov")}]."""
        with self._lock:
            rows = self.db.execute("SELECT id, words, note, who, kind, link, at FROM marks WHERE page = ? ORDER BY at",
                                   (page_key(url),)).fetchall()
        return [{"id": i, "words": w, "note": n, "who": who, "kind": k, "link": link,
                 "when": time.strftime("%a %d %b", time.localtime(at)).replace(" 0", " ")} for i, w, n, who, k, link, at in rows]

    def erase(self, mark_id: int) -> bool:
        """Rubbed out: gone for good."""
        with self._lock, self.db:
            return self.db.execute("DELETE FROM marks WHERE id = ?", (int(mark_id),)).rowcount > 0

    def connections_today(self) -> list:
        start = time.mktime(time.localtime(self.clock())[:3] + (0, 0, 0, 0, 0, -1))
        with self._lock:
            return [at for (at,) in self.db.execute("SELECT at FROM marks WHERE kind = 'connection' AND at >= ? ORDER BY at",
                                                   (start,)).fetchall()]

    def all(self, limit: int = 200) -> list:
        with self._lock:
            rows = self.db.execute("SELECT url, words, note, who, kind, at FROM marks ORDER BY at DESC LIMIT ?", (limit,)).fetchall()
        return [{"url": u, "words": w, "note": n, "who": who, "kind": k, "when": time.strftime("%a %d %b", time.localtime(at))}
                for u, w, n, who, k, at in rows]


def same_site(a: str, b: str) -> bool:
    """Two addresses on one site (its last two names: news.site.org and site.org are one)."""
    def site(url):
        host = (urlsplit(str(url)).hostname or "").lower()
        return ".".join(host.split(".")[-2:]) if not host.replace(".", "").isdigit() else host
    return bool(site(a)) and site(a) == site(b)


def anchor_words(text: str, most: int = 7) -> str:
    """The words a mark hangs on in a paragraph: its first few, whole."""
    words = str(text).split()
    return " ".join(words[:most]).rstrip(" ,;:-–—\"'“”") if len(words) >= 4 else ""


def connection(library, margin, url: str, title: str, paragraph: str):
    """A paragraph they stayed on, on the page at `url`: is it like something they read on another
    day, enough to say so in the margin? {"words", "note", "link", "source"} or None. Rare by
    design: a few rare words in common, at most CONNECTIONS_A_DAY a day, CONNECTION_GAP apart,
    one on a page, and never to the same page or to a thing that only held them (a post: no page
    to go back to)."""
    if library is None or margin is None or not url.startswith(("http://", "https://")):
        return None
    made = margin.connections_today()
    if len(made) >= CONNECTIONS_A_DAY or (made and margin.clock() - made[-1] < CONNECTION_GAP):
        return None
    if any(m["kind"] == "connection" for m in margin.on(url)):
        return None
    words = anchor_words(paragraph)
    mine = set(keywords(paragraph, limit=40))
    if not words or len(mine) < CONNECT_SHARED:
        return None
    for hit in library.search(paragraph, limit=6, apart_from=url):
        if hit["kind"] not in ("read", "wrote") or page_key(hit["source"]) == page_key(url) or same_site(hit["source"], url):
            continue   # (another page of the same site shares its menus and its boilerplate: no news)
        theirs = set(keywords(hit["passage"], limit=60))
        shared = mine & theirs
        if len(shared) < CONNECT_SHARED or len(shared) >= 0.8 * len(mine):
            continue   # (too little in common, or the very same words: a quotation, a repeated paragraph)
        from .library import at_words, landing_words
        land = landing_words(hit["passage"], " ".join(sorted(shared)))
        name = hit["title"].split(" - ")[0].split(" | ")[0][:48] or "something"
        return {"words": words, "note": f"like {name}, {hit['when'].replace(' 0', ' ')}",
                "link": at_words(hit["source"], land) if hit["source"].startswith("http") else hit["source"],
                "source": hit["source"], "shared": sorted(shared)}
    return None


def pencil_marks(margin, url: str) -> list:
    """What the page script needs to draw the marks of a page."""
    if margin is None:
        return []
    return [{"id": m["id"], "words": m["words"], "note": m["note"], "kind": m["kind"], "link": m["link"],
             "by": ("you" if m["who"] == "you" else "Fox") + ", " + m["when"]} for m in margin.on(url)]


if __name__ == "__main__":
    margin = Margin(default_path())
    for mark in margin.all():
        print(f"{mark['when']}  {mark['who']:<4} {mark['kind']:<10} {mark['url'][:60]}\n    \"{mark['words']}\": {mark['note']}")
    if len(sys.argv) > 1 and sys.argv[1] != "list":
        sys.exit("usage: python3 -m chard.margin list")
