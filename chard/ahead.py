"""Read ahead: a post that held them links out to an article, and the Fox reads that article
quietly in the background, so that when they ask "what does that piece actually say?" it already
knows, today or on another day.

Only the link in a post that held them (never one they merely scrolled past), only a public web
page (never a private site: mail, banks, messages, sign-ins), fetched plainly with nothing of
theirs (no cookies, no sign-in: what anyone would see), at most one at a time and a few an hour.
Kept in the library as the Fox's own ("ahead"): never as something they read, never in their threads.
"""
from __future__ import annotations

import queue
import re
import threading
import time
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urlsplit

from .runtime import is_private

AGENT = "Mozilla/5.0 (X11; Linux aarch64) CharacterOS-read-ahead"
MOST_BYTES = 1_500_000
MOST_TEXT = 12000          # letters of an article kept
AN_HOUR = 12               # articles read ahead in an hour, at most
WAITING = 4
# Not articles: the site they were on, pictures and video, shops, app stores, short-link previews of themselves.
NOT_ARTICLES = re.compile(r"(^|\.)(x\.com|twitter\.com|facebook\.com|instagram\.com|tiktok\.com|youtube\.com|youtu\.be|"
                          r"reddit\.com|linkedin\.com|threads\.net|bsky\.app|apps\.apple\.com|play\.google\.com|amazon\.[a-z.]+)$")


class _Text(HTMLParser):
    """The title and the readable words of a page: its headings, paragraphs and list items, not its
    scripts, menus or footers."""

    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg", "button", "select"}
    KEEP = {"p", "h1", "h2", "h3", "li", "blockquote", "pre", "figcaption"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.parts = "", []
        self._skip = 0
        self._in = None
        self._now = []
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title" and not self._skip and not self.title:   # (the page's own title: not an icon's, inside an <svg>)
            self._in_title = True
        elif tag in self.KEEP and not self._skip and self._in is None:
            self._in, self._now = tag, []

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag == self._in:
            words = " ".join("".join(self._now).split())
            if len(words) >= (2 if tag.startswith("h") else 30):
                self.parts.append(words)
            self._in = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif self._in is not None and not self._skip:
            self._now.append(data)


def readable(page: str) -> tuple:
    """(title, text) of an HTML page."""
    parser = _Text()
    try:
        parser.feed(page)
    except Exception:   # (a broken page: what was read so far)
        pass
    return " ".join(parser.title.split())[:200], "\n".join(dict.fromkeys(parser.parts))[:MOST_TEXT]


def fetch(url: str, timeout: float = 15.0) -> tuple:
    """(where it ended up, the page's HTML), plainly: no cookies, nothing of theirs. ("", "") if not a page."""
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            if "html" not in (answer.headers.get("Content-Type") or ""):
                return "", ""
            body = answer.read(MOST_BYTES)
            charset = answer.headers.get_content_charset() or "utf-8"
            return answer.geturl(), body.decode(charset, "replace")
    except (OSError, ValueError):
        return "", ""


def worth_it(link: str) -> str:
    """The address to read ahead, from a link in a post ("host/path"), or "" if it is not an article to read."""
    url = link if "://" in link else "https://" + link
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not host or "." not in host or is_private(host) or NOT_ARTICLES.search(host):
        return ""
    if re.search(r"\.(jpe?g|png|gif|webp|mp4|mov|pdf|zip)$", parts.path, re.I):
        return ""
    return url


class ReadAhead:
    def __init__(self, library, journal=None, get=fetch, clock=time.time):
        self.library, self.journal, self.get, self.clock = library, journal, get, clock
        self._queue = queue.Queue(maxsize=WAITING)
        self._worker = None
        self._recent = []          # when each was read, this last hour
        self._asked = set()        # what has been read ahead (or tried) since it started

    def later(self, link: str, because: str = "") -> bool:
        """Read it on a thread of its own, if it is an article and there is room this hour."""
        url = worth_it(str(link or ""))
        now = self.clock()
        self._recent = [t for t in self._recent if now - t < 3600]
        if not url or url in self._asked or len(self._recent) >= AN_HOUR:
            return False
        try:
            self._queue.put_nowait((url, because))
        except queue.Full:
            return False
        self._asked.add(url)
        self._recent.append(now)
        if self._worker is None:
            self._worker = threading.Thread(target=self._work, daemon=True)
            self._worker.start()
        return True

    def _work(self):
        while True:
            url, because = self._queue.get()
            try:
                self.read(url, because)
            except Exception as e:   # noqa: BLE001  (one page going wrong never stops the next)
                print(f"ahead: {type(e).__name__}: {e}", flush=True)

    def read(self, url: str, because: str = "") -> bool:
        """Read one now: kept in the library as the Fox's ("ahead"), under where it ended up."""
        began = time.monotonic()
        landed, page = self.get(url)
        onward = re.search(r"""(?:http-equiv=["']?refresh["']?[^>]*url=|location\.replace\(["'])(https?://[^"'>\s)]+)""", page[:4000], re.I)
        if onward and (urlsplit(landed).hostname or "") in ("t.co", "bit.ly", "buff.ly", "lnkd.in", "ow.ly"):
            landed, page = self.get(onward.group(1))   # (a short link that says where it goes, rather than going)
        host = urlsplit(landed).hostname or ""
        if not page or is_private(host) or NOT_ARTICLES.search(host):
            return False
        title, text = readable(page)
        if len(text) < 400:   # (a page with hardly any words of its own: a sign-in wall, an app shell)
            return False
        kept = self.library.file_away("ahead", title or host, landed.split("#")[0], f"{title}\n{text}")
        if self.journal is not None:
            self.journal.record("fox", "read_ahead", {"url": landed[:300], "title": title[:160], "letters": len(text),
                                                      "because": because[:160], "ms": int((time.monotonic() - began) * 1000)}, kept)
        return kept
