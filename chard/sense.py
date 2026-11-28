"""What they are doing in the browser, as it happens, from the words rather than from pictures.

The extension's sense.js in every page reports what is in view (the posts, paragraphs and videos
on the screen, and how much of it each fills), how far and how fast they scroll, videos played,
paused, rewound and watched round again, what they select, copy, press and type (never into a
box for a secret), and, from tap.js, the words in what the page fetched for itself (a feed's
next screenful before it is drawn). All of it comes here, tab by tab, and is kept for a while:

  * how long each thing was on their screen while they were at it (the feed post they stopped
    on for half a minute, the paragraph they read twice), and what they did with it;
  * how they are reading: still, slowly down the page, skimming, flicking fast through a feed;
  * a few signals worth reacting to at once, without thinking first (media.replayed, a video
    watched round again and again; item.lingered; page.copied; page.searched), which go to the
    characters' reflex rules like any other event;
  * what they searched for, from the search page's address (Google, YouTube, X, a shop...);
  * moments worth a small picture (they stopped on something after scrolling, or watched it
    again), so a look at the screen can be of what they were actually taken with.

`context()` is the short version for a character's prompt: what is on their screen now, what
held them, what the page holds that they have not reached, and the pages before this one. A
screenshot is then the fallback, for what the words cannot say.

Their mail, bank, messages and the like are never watched (sense.js stays out of them, and
anything from a private host is dropped here too). Nothing is kept on disk.
"""
from __future__ import annotations

import re
import threading
import time
from collections import deque
from urllib.parse import parse_qsl, unquote, urlsplit

from .runtime import is_private
from .unease import Unease

KEEP_SECONDS = 20 * 60      # what is older than this is let go
SELECTED_WORDS = 3          # a selection this many words long is worth showing going into the Fox
LINGER_SECONDS = 20         # this long on one thing, while at the page, and it held them
LINGER_GAP = 60             # and not told more often than this, in one page
DWELL_STEP_CAP = 6.0        # one report never counts for more than this many seconds of looking
UNTOUCHED_AFTER = 120       # seconds with nothing done in the page (no pointer, scroll or key) after
                            # which its screen is not counted as looked at, unless a video is playing
REPLAY_SIGNALS = (2, 4, 8)  # watched round this many times: worth a reaction
LOOP_WATCHED_SECONDS = 20   # a clip going round by itself has held them once they have watched it this long
FRAME_GAP = 3.0             # seconds between small pictures of what they are looking at
STOPPED_AFTER = 0.3         # screens scrolled, then a stop: a moment worth a picture (about one post of a feed)
NET_KEEP = 240              # words from what the page fetched, kept per page
CHAPTER_AT = re.compile(r"^chapter of the video at (?:(\d+):)?(\d+):(\d\d): (.*)$", re.S)   # (and its chapters)
SAID_AT = re.compile(r"^said in the video at (?:(\d+):)?(\d+):(\d\d): (.*)$", re.S)   # (extension/tap.js, timed captions)


def _host(url):
    return (urlsplit(url).hostname or "").lower()


# A private page on a public site (their messages, inbox, account, a sign-in or a payment): as
# extension/sense.js, and checked again here.
# Words about a picture ("can you see the image?", "what's in this photo", "what does it look like"),
# and the mark the extension puts on a post whose pictures the site does not describe (X calls every
# photo "Image"): the words of the page are then not enough, and the Fox looks at the screen.
PICTURE_WORDS = re.compile(r"\b(images?|pictures?|pics?|photos?|photographs?|memes?|screenshots?|gifs?|drawings?|"
                           r"paintings?|charts?|graphs?|diagrams?|illustrations?|looks? like|looking like|"
                           r"(can|do|did) you see|you see (it|this|that|them|these|those))\b", re.I)
POINTING = re.compile(r"\b(this|that|these|those|it|here)\b", re.I)
UNDESCRIBED = "the page doesn't describe]"
# An advertisement in a feed, by what the site says of it ("Ad from etoro.com", "Promoted", "Sponsored"): never what held them.
AN_AD = re.compile(r"(\bAd from \S+|(^|\s)(Promoted|Sponsored)(\s|$)|\s\u200b?\s*Ad\s*$)")


MARKS = re.compile(r"( \[(picture: [^\]]*|a picture the page doesn't describe|\d+ pictures the page doesn't describe)\])+$")


UNSEEN = re.compile(r"( \[(a picture|\d+ pictures) the page doesn't describe\])+")


def unmarked(text) -> str:
    """A post's words without the marks of its pictures: the same post, however its pictures are told of."""
    return " ".join(MARKS.sub("", str(text or "")).split())[:160]


def cut(text, most) -> str:
    """`text` at most `most` letters long, keeping the marks at its end of what its pictures show (or
    that there are pictures no one described): a long post cut short still says it has a picture."""
    text = str(text or "")
    if len(text) <= most:
        return text
    marks = MARKS.search(text)
    tail = marks.group(0)[-most // 2:] if marks else ""
    return text[:most - len(tail) - 2].rstrip() + "\u2026" + tail if tail else text[:most]


def about_a_picture(said, known=None) -> bool:
    """Do their words want a picture seen: they name one, or they point ("what's this?") at a post
    whose pictures the page does not describe? `known`: what the browser says (Sense.context)."""
    said = str(said or "")
    if PICTURE_WORDS.search(said):
        return True
    if not known or not POINTING.search(said):
        return False
    held = known.get("what_held_them_here") or []
    meant = [str(known.get("under_their_eyes") or ""), str(known.get("under_their_pointer") or "")] + [str(h.get("what", "")) for h in held[:1]]
    return any(UNDESCRIBED in m for m in meant)


PRIVATE_PAGE = re.compile(r"^/(messages|inbox|direct|dm|chat|conversations?|notifications/messages|settings|account|i/flow|login|"
                          r"signin|checkout|payment|billing|wallet)(/|$)", re.I)

# What in an address says where they came from or where in it they are, not which page it is.
PASSING = re.compile(r"^(utm_.*|fbclid|gclid|mc_.*|ref|ref_src|ref_url|s|t|si|pp|feature|start|index|ab_channel|lc|context|cxt|"
                     r"src|source|share|via|igshid|_ga|spm|from|time_continue)$", re.I)


# What a search page's address says they searched for: Google, Bing, DuckDuckGo, YouTube, X,
# Reddit, Wikipedia, a shop, a site's own search box. (By the address alone: what they typed is
# not read from the box.)
SEARCH_PATH = re.compile(r"(^|/)(search|results|find|s)(/|$|\.)", re.I)
SEARCH_KEYS = ("q", "query", "search_query", "search", "k", "p", "text", "keywords", "term")


def _searched(url):
    parts = urlsplit(url)
    asked = dict(parse_qsl(parts.query))
    for key in SEARCH_KEYS:
        words = " ".join(asked.get(key, "").split())
        if words and (SEARCH_PATH.search(parts.path) or key in ("search_query", "search")
                      or key == "q" and parts.path in ("", "/")):
            return words[:200]
    inside = re.search(r"/search/([^/]+)/?$", parts.path)   # (a search in the address itself: Spotify's /search/herons)
    if inside and inside.group(1).lower() not in ("top", "all", "results", "pins", "people", "posts", "videos"):
        return " ".join(unquote(inside.group(1)).replace("+", " ").split())[:200]
    return ""


def _clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}" if seconds >= 3600 else f"{seconds // 60}:{seconds % 60:02d}"


def _visit_key(url):
    """One page, whatever its #fragment says or the parts of its ?query that only say how they
    came (a feed's address changes as it goes); but a different ?v= on YouTube is a different video."""
    parts = urlsplit(url)
    kept = sorted((k, v) for k, v in parse_qsl(parts.query) if not PASSING.match(k))
    return f"{parts.hostname}{parts.path}" + ("?" + "&".join(f"{k}={v}" for k, v in kept) if kept else "")


class _Page:
    def __init__(self, tab, url, title, at):
        self.tab, self.url, self.title = tab, url, title
        self.began = self.seen_at = at
        self.text, self.description = "", ""
        self.visible = []          # [{"id", "text", "kind", "screen", "media"}] on the screen now
        self.view_at = 0.0
        self.focused = True
        self.items = {}            # id -> {"text", "kind", "seconds", "first", "last", "media"}
        self.scrolled = deque()    # (at, pixels, screen height)
        self.media = {}            # id -> {"what", "duration", "played", "since", "loops", "back", "ended", "last_action"}
        self.net = deque(maxlen=NET_KEEP)
        self._net_seen = set()
        self.selected, self.copied, self.clicks, self.typing = "", deque(maxlen=5), deque(maxlen=8), None
        self.pointer = ""          # the post or paragraph their pointer rests on, as last reported
        self.pointer_link = None   # the link it rests on: {"words", "goes_to"}
        self.lingered_at = -1e18   # when it last told of something they stayed on, here
        self.seconds = 0.0         # at this page, in front, while they were at the computer
        self.where = (0, 0, 0)     # (scrolled to, the page's height, the screen's), in pixels
        self.said = {}             # second of the video -> what is said from there (timed captions, by half minutes)
        self.chapters = {}         # second of the video -> the chapter that begins there
        self.doc = ""              # "pdf": the page is a document the browser shows itself (its words: chard/documents.py)
        self.gazes = deque(maxlen=200)   # (at, across, down): where their eyes were on this page (fractions of it), from the camera
        self.unease = Unease()     # how they seem here, by their hands (chard/unease.py): frustrated, confused, lost
        self.fox = False           # come to while the Fox was working the screen (a tab it opened, a search it made), and
        #                            not touched by them since: what happens here is its doing, not theirs


class Sense:
    def __init__(self, clock=time.time, private=is_private, keep=KEEP_SECONDS):
        self.clock, self.private, self.keep = clock, private, keep
        self.pages = {}            # tab id -> _Page
        self.browser_focused = None   # the compositor's word (the daemon's): the browser is the window with the keyboard.
        #                               Some browsers never tell their pages they have it (Chromium under sway): then this does
        self.history = deque(maxlen=40)   # pages left: {"title", "url", "host", "seconds", "left"}
        self.searches = deque(maxlen=8)   # what they searched for: {"words", "on", "at"}
        self.downloads = deque(maxlen=6)  # files they downloaded: {"file", "path", "from", "mime", "at"}
        self.front_tab = None      # the tab they were last seen at
        self._seen = {}            # a post's words (unmarked) -> what the Fox saw in its pictures, on this computer
        self.was_front = deque(maxlen=12)   # the pages of the tabs they were at before, as they switched
        self.selected = ""         # the last thing they selected, anywhere
        self._signals = deque(maxlen=50)
        self._frames_due = deque(maxlen=4)   # (tab, why) moments worth a small picture
        self._frame_at = 0.0
        self._lock = threading.Lock()
        self.fox_at_work = lambda: False   # (the daemon's: the Fox is working the screen, or has just stopped)

    # ---- coming in -----------------------------------------------------------------------

    def ingest(self, events, traffic=None):
        """A report from the extension: sense.js's events, oldest first."""
        with self._lock:
            for event in events or []:
                if isinstance(event, dict):
                    try:
                        self._one(event)
                    except (TypeError, ValueError, KeyError):
                        continue
            self._forget()

    def _one(self, e):
        url = str(e.get("url") or "")
        if not url.startswith(("http://", "https://")) or self.private(_host(url)) or PRIVATE_PAGE.match(urlsplit(url).path):
            if e.get("kind") == "nav" and e.get("tab") is not None:   # (gone somewhere private: what was there is let go)
                self._private_now(int(e["tab"]), url)
            return
        tab = int(e["tab"])
        at = float(e.get("t") or self.clock() * 1000) / 1000
        title = str(e.get("title") or "")[:200]
        page = self.pages.get(tab)
        kind = e.get("kind")
        if e.get("frame"):
            # From a frame inside the page (an embedded video, a post, a comments box): part of
            # the page it is in, whatever its own address.
            if page is None or kind not in ("net", "media", "select", "copy"):
                return
        else:
            if page is None or _visit_key(page.url) != _visit_key(url):
                if page is not None:
                    self._left(page, at)
                page = self.pages[tab] = _Page(tab, url, title, at)
                page.fox = bool(self.fox_at_work())
            self._search(page, url, at)
            page.url, page.title = url, title or page.title
            if e.get("active") or self.front_tab not in self.pages:
                if self.front_tab != tab and self.front_tab in self.pages:
                    before = self.pages[self.front_tab]
                    self.was_front.append({"title": before.title, "url": before.url, "tab": before.tab})
                self.front_tab = tab
        if page.fox and (kind in ("click", "typing", "select", "copy") or (kind == "view" and int(e.get("moved") or 0) > 0)) \
                and not self.fox_at_work():
            page.fox = False   # (they have done something there themselves: from now on it is theirs)
        if kind == "page":
            page.text = str(e.get("text") or "")[:20000]
            page.description = str(e.get("description") or "")[:300]
        elif kind == "view":
            self._view(page, e, at)
        elif kind == "media":
            self._media(page, e, at)
        elif kind == "select":
            text = str(e.get("text") or "")[:1500]
            if len(text.split()) >= SELECTED_WORDS and text != page.selected:   # (what "this" will mean, if they ask: shown going in)
                top = e.get("top")
                self._signal("page.selected", page, what=text[:200], top=None if top is None else min(1.0, max(0.0, float(top))))
            page.selected = self.selected = text
        elif kind == "copy":
            text = str(e.get("text") or "")[:1500]
            if text:
                page.copied.append(text)
                self._signal("page.copied", page, what=text[:200])
        elif kind == "click":
            page.clicks.append({"text": str(e.get("text") or "")[:160], "href": str(e.get("href") or "")[:300], "at": at})
        elif kind == "typing":
            page.typing = {"field": str(e.get("field") or "")[:60], "text": str(e.get("text") or "")[-1500:], "at": at}
        elif kind == "net":
            for text in e.get("texts") or []:
                text = str(text)[:700 if str(text).startswith("said in the video at ") else 500]
                if text and text not in page._net_seen:
                    page._net_seen.add(text)
                    page.net.append(text)
                chapter = CHAPTER_AT.match(text)
                if chapter and len(page.chapters) < 100:
                    hours, minutes, seconds, title = chapter.groups()
                    page.chapters[int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)] = title
                said = SAID_AT.match(text)
                if said and len(page.said) < 400:
                    hours, minutes, seconds, words = said.groups()
                    start = int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)
                    before = page.said.get(start, "")
                    page.said[start] = words if not before or words in before else f"{before} / {words}"   # (two tracks: both)
        elif kind == "focus":
            page.focused = bool(e.get("focused"))
        elif kind == "download":
            source = str(e.get("from") or "")
            path = str(e.get("file") or "")
            if path and not self.private(_host(source)) and not PRIVATE_PAGE.match(urlsplit(source).path):
                got = {"file": path.replace("\\", "/").rsplit("/", 1)[-1][:160], "path": path[:500], "from": _host(source).removeprefix("www."),
                       "mime": str(e.get("mime") or "")[:60], "at": at}
                self.downloads.append(got)
                self._signal("page.downloaded", page, what=got["file"], path=got["path"], mime=got["mime"], source=got["from"])
        elif kind == "unease":   # (how their hands go: measured in the page, judged here; never on the Fox's own doing)
            signals = e.get("signals") if isinstance(e.get("signals"), dict) else {}
            if not (page.fox or self.fox_at_work()) and page.unease.take(signals, at):
                where = page.unease.at
                self._signal("page.stuck", page, mood=page.unease.mood, why=page.unease.why[:200], what=page.unease.label,
                             top=None if not where else round(min(1.0, max(0.0, where[1])), 3))   # (of the window)
        elif kind == "doc":   # (a PDF: the browser's own viewer, where no page script runs; its words are read apart)
            if not page.doc:
                page.doc = str(e.get("mime") or "pdf")[:20]
                self._signal("doc.opened", page, what=page.title or url, url=url)
        page.seen_at = max(page.seen_at, at)

    def _search(self, page, url, at):
        words = _searched(url)
        if not words:
            return
        on = _host(url).removeprefix("www.")
        again = next((q for q in self.searches if q["words"].lower() == words.lower() and q["on"] == on), None)
        if again is not None:   # (the same search, seen again: its next page, or its tab come back to)
            again["at"] = max(again["at"], at)
            return
        self.searches.append({"words": words, "on": on, "at": at})
        self._signal("page.searched", page, what=words)

    def _private_now(self, tab, url):
        """They went to a private page in that tab: the page before is left, and nothing of the
        private one is kept."""
        page = self.pages.pop(tab, None)
        if page is not None:
            self._left(page, self.clock())

    def _looked_at(self, page):
        """The page has their eyes: it says it has the keyboard, or it is the front tab of the
        browser the compositor says has it."""
        return page.focused or (self.browser_focused is True and page.tab == self.front_tab)

    def _view(self, page, e, at):
        dt = min(DWELL_STEP_CAP, max(0.0, (at - page.view_at) if page.view_at else 0.0))

        if e.get("why") == "shown":   # (switched back to: the while it was behind another tab was not spent on it)
            dt = 0.0
        if float(e.get("idle") or 0) >= UNTOUCHED_AFTER and not any(m["since"] is not None for m in page.media.values()):
            dt = 0.0   # (left as it was for minutes, nothing playing: they have stepped away, or are elsewhere)
        if self._looked_at(page) and dt:   # what was on the screen since the last report was being looked at
            page.seconds += dt
            gazes = [g for g in page.gazes if at - dt < g[0] <= at]   # (where their eyes were, meanwhile, if the camera says)
            for item in page.visible:
                kept = page.items.get(item["id"])
                if kept is None:
                    continue
                before = kept["seconds"]
                if gazes:   # (their eyes, not the screen: what they looked at counts in full, the rest hardly)
                    share = self._eyes_share(gazes, item)
                    kept["eyes"] = kept.get("eyes", 0.0) + dt * share
                    kept["seconds"] += dt * (0.1 + 0.9 * share)
                else:
                    # (a sliver at the edge counts for less; a short paragraph all there in view does not)
                    kept["seconds"] += dt * (1.0 if item.get("screen", 0) >= 0.25 or item.get("whole") else 0.5)
                kept["last"] = at
                # (a post or a clip in a feed they stopped on; not each paragraph of an article
                # they are reading, and not more than one a minute: that is just reading)
                if before < LINGER_SECONDS <= kept["seconds"] and (kept["kind"] == "post" or kept["media"]) \
                        and at - page.lingered_at >= LINGER_GAP and not AN_AD.search(kept["text"]):
                    page.lingered_at = at
                    self._signal("item.lingered", page, what=kept["text"][:1000], seconds=round(kept["seconds"]),
                                 top=item.get("top", 0.0),   # (where it is on their screen: the Fox's eyes go there)
                                 span=item.get("screen", 0.0),
                                 **({"link": kept["link"]} if kept.get("link") else {}),
                                 **({"out": kept["out"]} if kept.get("out") else {}))
                    self._want_frame(page.tab, "lingered", at)
        page.focused = bool(e.get("focused", True))
        visible = []
        for item in (e.get("items") or [])[:14]:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            entry = {"id": str(item["id"])[:40], "text": self.seen_in(str(item.get("text") or "")[:1200]), "kind": str(item.get("kind") or ""),
                     "screen": float(item.get("screen") or 0), "whole": bool(item.get("whole")), "media": bool(item.get("media")),
                     "top": min(1.0, max(0.0, float(item.get("top") or 0)))}
            visible.append(entry)
            kept = page.items.setdefault(entry["id"], {"text": entry["text"], "kind": entry["kind"], "seconds": 0.0, "first": at,
                                                       "last": at, "media": entry["media"]})
            if len(entry["text"]) > len(kept["text"]):
                kept["text"] = entry["text"]
            link = str(item.get("link") or "")[:200]
            if link and not self.private(_host("https://" + link)):
                kept["link"] = link
            out = str(item.get("out") or "")[:200]
            if out and not self.private(_host("https://" + out)):
                kept["out"] = out   # (where the post links out to: an article it shares)
        page.visible = visible
        page.view_at = at
        pointer = e.get("pointer")
        page.pointer = str(pointer.get("text") or "")[:600] if isinstance(pointer, dict) else ""
        link = pointer.get("link") if isinstance(pointer, dict) else None
        page.pointer_link = ({"words": str(link.get("text") or "")[:160], "goes_to": str(link.get("to") or "")[:200]}
                             if isinstance(link, dict) and link.get("to") and not self.private(_host("https://" + str(link["to"]))) else None)
        screen = max(1, int(e.get("screen") or 800))
        moved = max(0, int(e.get("moved") or 0))
        page.where = (max(0, int(e.get("y") or 0)), max(0, int(e.get("height") or 0)), screen)   # (how far down the page)
        page.scrolled.append((at, moved, screen))
        if e.get("why") == "settled" and moved >= screen * STOPPED_AFTER:   # they scrolled, and stopped here
            self._want_frame(page.tab, "stopped", at)
        if len(page.items) > 600:   # (a long feed: the least looked at, oldest, go first)
            for key, _ in sorted(page.items.items(), key=lambda kv: (kv[1]["seconds"], kv[1]["last"]))[:200]:
                page.items.pop(key, None)

    def _media(self, page, e, at):
        key = str(e.get("media") or "")[:40]
        if not key:
            return
        m = page.media.setdefault(key, {"what": "", "named": "", "duration": 0, "played": 0.0, "since": None, "loops": 0, "back": 0,
                                        "ended": 0, "last_action": "", "kind": str(e.get("of") or "video")})
        m["what"] = str(e.get("what") or m["what"])[:300]
        m["ad"] = bool(e.get("ad"))   # (an advertisement playing in it just now: its name is not what they chose)
        if not m["ad"]:
            m["named"] = str(e.get("named") or m.get("named") or "")[:200]   # (what the page says is playing: a song and its artist)
        m["duration"] = int(e.get("duration") or m["duration"] or 0)
        action = str(e.get("action") or "")
        if action in ("unmuted", "fullscreen", "rate"):   # (signs it took them, not a change in its playing)
            if action == "rate":
                m["rate"] = float(e.get("rate") or 1)
            elif not m.get(action):
                m[action] = True
                how = "turned the sound on" if action == "unmuted" else "made it fill the screen"
                self._signal("media.taken", page, what=(m.get("named") or m["what"])[:200], how=how)
                self._want_frame(page.tab, "lingered", at)
            return
        if e.get("at") is not None:   # (where in it they are, and when that was so)
            m["at"], m["at_when"] = max(0, int(e.get("at") or 0)), at
        if action == "back" and e.get("from") is not None:   # (the part they went back over)
            m.setdefault("went_back", []).append((max(0, int(e.get("at") or 0)), max(0, int(e["from"]))))
            del m["went_back"][:-3]
        if action in ("play", "playing"):
            if m["since"] is not None:
                m["played"] += max(0.0, min(30.0, at - m["since"]))
            if action == "play" and m["last_action"] == "ended":
                m["back"] += 1    # (played again from the end)
            m["since"] = at
        elif action in ("pause", "ended"):
            if m["since"] is not None:
                m["played"] += max(0.0, min(30.0, at - m["since"]))
            m["since"] = None
            if action == "ended":
                m["ended"] += 1
        elif action in ("loop", "back"):
            if m["since"] is not None:   # (going round, it was playing all the while)
                m["played"] += max(0.0, min(30.0, at - m["since"]))
                m["since"] = at
            m["loops" if action == "loop" else "back"] += 1
        m["last_action"] = action
        times = self.times_round(m)
        level = max((n for n in REPLAY_SIGNALS if n <= times), default=0)
        # Taken back to watch again, or played again from the end, is them; a clip that goes round by
        # itself (a feed's looping GIF) is only them once they have watched it a while, at the page.
        engaged = m["back"] > 0 or (m["played"] >= LOOP_WATCHED_SECONDS and self._looked_at(page))
        if level > m.get("signalled", 1) and engaged and not AN_AD.search(m.get("named") or m["what"] or ""):
            m["signalled"] = level
            self._signal("media.replayed", page, what=(m.get("named") or m["what"])[:600], times=times, played=round(m["played"]))
            self._want_frame(page.tab, "replayed", at)

    @staticmethod
    def times_round(m):
        """How many times round a video has been: once, plus each time it looped by itself, was
        taken back to an earlier part, or was played again from the end."""
        return 1 + m["loops"] + m["back"]

    def _left(self, page, at):
        if page.seconds >= 3 or page.title:
            self.history.append({"title": page.title, "url": page.url, "host": _host(page.url), "seconds": round(page.seconds),
                                 "left": at, "held": self._held(page, 2)})

    def _signal(self, kind, page, **fields):
        self._signals.append(dict({"type": kind, "seconds": 0, "host": _host(page.url), "tab_id": page.tab,
                                   "page": page.title[:120], "fox": bool(page.fox or self.fox_at_work())}, **fields))

    def saw(self, what, words):
        """What the Fox saw in a post's pictures (chard/vision.py): from now on the post says so
        where it said the page doesn't describe them, here and wherever it comes up again."""
        key, words = unmarked(what), " ".join(str(words or "").split())
        if not key or not words:
            return
        with self._lock:
            self._seen[key] = words
            while len(self._seen) > 300:
                self._seen.pop(next(iter(self._seen)))
            for page in self.pages.values():
                for kept in list(page.items.values()) + page.visible:
                    kept["text"] = self.seen_in(kept["text"])

    def seen_in(self, text):
        """The post's words, with what the Fox saw in its pictures where the page did not say."""
        if UNDESCRIBED not in text or not self._seen:
            return text
        words = self._seen.get(unmarked(text))
        return UNSEEN.sub(lambda m: f" [picture: {words} (as the Fox saw it)]", text, count=1) if words else text

    def look(self, tab, across, down, at=None):
        """Where their eyes rest on that tab's page now (fractions of its viewport), from the camera
        (chard/gaze.py). With it, what held them is what their eyes were on, not what was on the screen."""
        with self._lock:
            page = self.pages.get(tab)
            if page is not None:
                page.gazes.append((self.clock() if at is None else at, float(across), float(down)))

    def viewport(self, tab) -> int:
        """How tall that tab's page is on the screen, as it last said (0: not known)."""
        with self._lock:
            page = self.pages.get(tab)
            return page.where[2] if page is not None else 0

    @staticmethod
    def _eyes_share(gazes, item):
        """Of the moments their eyes were on the page, the share on this item (a little slack round it:
        a camera's gaze is a centimetre or two out)."""
        top, span = item.get("top", 0.0), item.get("screen", 0.0)
        return sum(1 for _, _, down in gazes if top - 0.04 <= down <= top + span + 0.04) / len(gazes)

    def _under_eyes(self, page, now):
        """The post or paragraph their eyes rest on now ("" if none, or no camera)."""
        recent = [g for g in page.gazes if now - g[0] <= 1.5]
        if not recent:
            return ""
        down = sorted(g[2] for g in recent)[len(recent) // 2]
        hit = [i for i in page.visible if i["text"] and i.get("top", 0) - 0.02 <= down <= i.get("top", 0) + i.get("screen", 0) + 0.02]
        return min(hit, key=lambda i: i.get("screen", 1))["text"][:400] if hit else ""

    def its(self, tab) -> bool:
        """Whether the page in that tab is the Fox's doing (opened while it worked, not touched by them since)."""
        with self._lock:
            page = self.pages.get(tab)
            return bool(page is not None and page.fox)

    def _want_frame(self, tab, why, at):
        if at - self._frame_at >= FRAME_GAP:
            self._frame_at = at
            self._frames_due.append((tab, why))

    def _forget(self):
        now = self.clock()
        for tab, page in list(self.pages.items()):
            if now - page.seen_at > self.keep:
                self._left(page, page.seen_at)
                del self.pages[tab]
            else:
                while page.scrolled and now - page.scrolled[0][0] > 120:
                    page.scrolled.popleft()
        while self.history and now - self.history[0]["left"] > self.keep * 3:
            self.history.popleft()
        while self.searches and now - self.searches[0]["at"] > self.keep * 3:
            self.searches.popleft()
        while self.downloads and now - self.downloads[0]["at"] > self.keep * 3:
            self.downloads.popleft()

    def forget_page(self, url, title=""):
        """Tossed into the fireplace (chard/fireplace.py): not part of what they have been at lately either."""
        bare = str(url).split("#")[0]
        same = lambda u: str(u or "").split("#")[0] == bare
        with self._lock:
            for tab in [t for t, p in self.pages.items() if same(p.url)]:
                del self.pages[tab]
            for kept in (self.history, self.was_front):
                left = [h for h in kept if not same(h.get("url"))]
                kept.clear()
                kept.extend(left)

    def closed(self, open_tabs):
        """The tabs still open: the rest are pages left."""
        with self._lock:
            for tab in [t for t in self.pages if t not in set(open_tabs)]:
                self._left(self.pages.pop(tab), self.clock())

    # ---- going out -----------------------------------------------------------------------

    def pending(self) -> bool:
        with self._lock:
            return bool(self._signals)

    def signals(self):
        """What happened that is worth a reaction at once, since last asked: events for the
        characters (media.replayed, item.lingered, page.copied)."""
        with self._lock:
            out = list(self._signals)
            self._signals.clear()
        return out

    def frame_due(self):
        """(tab, why) if a small picture of what they are looking at is worth taking now."""
        with self._lock:
            return self._frames_due.popleft() if self._frames_due else None

    def document(self, tab_id=None):
        """{"url", "title", "kind"} if the page in that tab (or in front) is a document the browser
        shows itself, a PDF; else None."""
        with self._lock:
            page = self.pages.get(self.front_tab if tab_id is None else tab_id)
            return {"url": page.url, "title": page.title, "kind": page.doc} if page is not None and page.doc else None

    def downloaded_document(self, within=300.0):
        """{"file", "path"} of a PDF they downloaded in the last few minutes (the latest), or None."""
        with self._lock:
            now = self.clock()
            got = next((d for d in reversed(self.downloads) if now - d["at"] <= within
                        and (d["mime"] == "application/pdf" or d["file"].lower().endswith(".pdf"))), None)
            return {"file": got["file"], "path": got["path"]} if got else None

    def fresh(self, tab_id, within=15.0) -> bool:
        """Whether that page told us what is on its screen just now (so a picture is not needed)."""
        page = self.pages.get(tab_id)
        return page is not None and bool(page.visible or page.text) and self.clock() - page.seen_at <= within

    def reading(self, page, now=None):
        """How they are going through the page, from their scrolling in the last half minute."""
        now = now or self.clock()
        recent = [(m, s) for t, m, s in page.scrolled if now - t <= 30]
        if not recent:
            return "still"
        screens = sum(m / s for m, s in recent) * 2   # (a minute's worth)
        if screens < 0.3:
            return "still, reading"
        if screens < 3:
            return "reading slowly down the page"
        if screens < 15:
            return "skimming"
        return "scrolling fast"

    def _held(self, page, n=5):
        """What held them on that page: the things on their screen longest, and videos watched again."""
        ranked = sorted((i for i in page.items.values() if i["seconds"] >= 4), key=lambda i: -i["seconds"])[:n]
        return [dict({"what": cut(i["text"], 300), "seconds": round(i["seconds"])},
                     **({"eyes_on_it_seconds": round(i["eyes"])} if i.get("eyes") else {})) for i in ranked]

    def _videos(self, page, now):
        out = []
        for m in page.media.values():
            played = m["played"] + (max(0.0, min(30.0, now - m["since"])) if m["since"] is not None else 0)
            if played < 2 and not (m["loops"] or m["back"] or m.get("unmuted") or m.get("fullscreen")):
                continue
            video = {"what": m["what"][:200], "watched_seconds": round(played), "times_round": self.times_round(m),
                     "length_seconds": m["duration"], "playing": m["since"] is not None,
                     **({"named": m["named"]} if m.get("named") else {}),
                     **({"they_turned_the_sound_on": True} if m.get("unmuted") else {}),
                     **({"full_screen": True} if m.get("fullscreen") else {}),
                     **({"speed": m["rate"]} if m.get("rate", 1) != 1 else {}),
                     **({"an_ad_is_playing": True} if m.get("ad") else {})}
            if m.get("at_when"):
                where = m["at"] + (min(30.0, now - m["at_when"]) if m["since"] is not None else 0)
                where = min(where, m["duration"]) if m["duration"] else where
                video["where_they_are"] = _clock(where)
                chapter = max((at for at in page.chapters if at <= where), default=None)
                if chapter is not None:
                    video["the_chapter_they_are_in"] = page.chapters[chapter]
                around = self._said_between(page, where - 30, where + 5)
                if around:
                    video["being_said_about_there"] = around
                if m.get("went_back"):
                    video["went_back_over"] = [f"{_clock(a)} to {_clock(b)}" for a, b in m["went_back"]]
                    again = self._said_between(page, *m["went_back"][-1])
                    if again:
                        video["said_in_the_part_watched_again"] = again
            out.append(video)
        return sorted(out, key=lambda v: (-v["times_round"], -v["watched_seconds"]))[:4]

    @staticmethod
    def _said_between(page, start, end, most=700):
        """What the timed captions say was said from `start` to `end` (seconds), as near as half minutes go."""
        words = " ".join(page.said[at] for at in sorted(page.said) if at <= end and at + 30 > start)
        return words[:most]

    def looking_at(self):
        """How far down their screen (0 to 1) the thing they are most likely reading in the front
        tab is, the post or paragraph that fills most of it; None if no page has said."""
        page = self.pages.get(self.front_tab)
        if page is None or not page.visible:
            return None
        item = max(page.visible, key=lambda i: (i["screen"], -i.get("top", 0.0)))
        return min(0.95, item.get("top", 0.0) + min(item["screen"], 0.3) / 2)

    def context(self, tab_id=None, budget=9000) -> dict | None:
        """The short version, for a character's prompt: what is on their screen now and what held
        them, in the page in front (or `tab_id`), and the pages before it. None if nothing is known."""
        with self._lock:
            # (a tab it was not told about, a private one say, is not some other page: it knows nothing of it)
            page = self.pages.get(self.front_tab if tab_id is None else tab_id)
            now = self.clock()
            searched = [{"words": q["words"], "on": q["on"], "minutes_ago": round((now - q["at"]) / 60)}
                        for q in list(self.searches)[-4:][::-1]]
            downloaded = [{"file": d["file"], "from": d["from"], "minutes_ago": round((now - d["at"]) / 60)}
                          for d in list(self.downloads)[-3:][::-1]]
            if page is None:
                earlier = self._earlier(now)
                out = {k: v for k, v in (("searched_for", searched), ("downloaded", downloaded), ("earlier_pages", earlier)) if v}
                return out or None
            on_screen = [i["text"][:400] for i in page.visible if i["text"]][:10]
            shown = " ".join(on_screen) + " " + page.text
            # (what is said in a video, by when, has a place of its own: its videos, and the transcript)
            timed = ("said in the video at ", "chapter of the video at ") if page.said else ("said in the video at ",)
            unseen = [t for t in page.net if t[:60] not in shown and not t.startswith(timed)]
            # (what reads as something said, a post, a comment, a description, before the site's
            # own short labels: "Save to playlist" is in what a page fetches too)
            said = [t for t in unseen if len(t.split()) >= 6 or t.startswith(("name: ", "screen_name: ", "username: ", "author: "))]
            rest, room = [t for t in unseen if t not in said], max(0, 30 - len(said[-30:]))
            unseen = said[-30:] + (rest[len(rest) - room:] if room else [])
            y, height, screen = page.where
            through = round(100 * min(1.0, (y + screen) / height)) if height > 2.5 * screen else None   # (a long page only)
            out = {
                "page": dict({"title": page.title, "url": page.url[:300], "minutes_here": round(page.seconds / 60, 1)},
                             **({"is_a_document": page.doc} if page.doc else {}),
                             **({"how_far_down_percent": through} if through is not None else {})),
                "on_their_screen_now": on_screen,
                "under_their_pointer": page.pointer[:400],
                "under_their_eyes": self._under_eyes(page, now),
                "the_link_under_their_pointer": page.pointer_link,
                "how_they_are_reading": self.reading(page, now),
                "how_they_seem": page.unease.reading(now),
                "what_held_them_here": self._held(page),
                "videos": self._videos(page, now),
                "selected": page.selected[:1500],
                "copied": list(page.copied)[-2:],
                "pressed": [c["text"] for c in list(page.clicks)[-4:] if c["text"]],
                "typing_here": page.typing["text"][-800:] if page.typing and now - page.typing["at"] < 300 else "",
                "the_page_also_holds": unseen,
                "searched_for": searched,
                "downloaded": downloaded,
                "earlier_pages": self._earlier(now),
            }
        out = {k: v for k, v in out.items() if v}
        return self._fit(out, budget)

    def left_lately(self, most=8) -> list:
        """The pages they were on before, the latest first: [{"title", "url"}]: the tabs they switched
        from, then the pages they went on from."""
        with self._lock:
            out, seen = [], set()
            for h in list(self.was_front)[::-1] + list(self.history)[::-1]:
                if h["title"] and h["title"] not in seen:
                    seen.add(h["title"])
                    out.append({"title": h["title"], "url": h["url"]})
            return out[:most]

    def _earlier(self, now):
        return [{"title": h["title"][:120], "seconds": h["seconds"], "minutes_ago": round((now - h["left"]) / 60),
                 **({"held": h["held"]} if h.get("held") else {})}
                for h in list(self.history)[-8:][::-1] if h["seconds"] >= 5]

    @staticmethod
    def _fit(out, budget):
        """Kept under `budget` characters of JSON, the least needed going first."""
        import json
        size = lambda: len(json.dumps(out, ensure_ascii=False))
        for key, keep in (("the_page_also_holds", 10), ("earlier_pages", 4), ("the_page_also_holds", 0), ("earlier_pages", 0),
                          ("videos", "said"), ("downloaded", 1), ("searched_for", 2), ("what_held_them_here", 3), ("on_their_screen_now", 6)):
            if size() <= budget:
                break
            if key == "videos" and key in out:   # (what is said in them, in fewer words)
                out[key] = [dict(v, **{k: v[k][:200] for k in ("being_said_about_there", "said_in_the_part_watched_again") if k in v})
                            for v in out[key]]
            elif key in out:
                out[key] = out[key][:keep]
                if not out[key]:
                    del out[key]
        for cut in (240, 140, 80):   # (still too long: each thing on their screen in fewer words)
            if size() <= budget:
                break
            for key in ("on_their_screen_now", "the_page_also_holds"):
                if key in out:
                    out[key] = [t[:cut] for t in out[key]]
            for key in ("what_held_them_here",):
                if key in out:
                    out[key] = [dict(i, what=i["what"][:cut]) for i in out[key]]
        return out

    def transcript(self, tab_id=None, most=15000) -> str:
        """What is said in the video in that page (or the one in front), by when ("1:30 ..."), as
        its timed captions came; "" if none came."""
        with self._lock:
            page = self.pages.get(self.front_tab if tab_id is None else tab_id)
            if page is None or not page.said:
                return ""
            chapters = dict(page.chapters)
            lines = []
            for at in sorted(set(page.said) | set(chapters)):
                if at in chapters:
                    lines.append(f"[chapter: {chapters[at]}]")
                if at in page.said:
                    lines.append(f"{_clock(at)} {page.said[at]}")
        return "\n".join(lines)[:most]

    def page_text(self, tab_id):
        page = self.pages.get(tab_id)
        return page.text if page is not None else ""


class Frames:
    """Small pictures of what they were looking at, at the moments that showed it (they stopped
    scrolling on something, watched it again, stayed on it): the last few, in memory only. A look
    at the screen can then be of what took them, not of whatever happened to be up."""

    RANK = {"replayed": 3, "lingered": 2, "stopped": 1}

    def __init__(self, keep=8, keep_seconds=600, clock=time.time):
        self.keep, self.keep_seconds, self.clock = keep, keep_seconds, clock
        self._frames = []
        self._lock = threading.Lock()

    def add(self, jpeg, why, about=""):
        """Kept; with too many, the least telling goes first (a stop while scrolling, before a
        video watched again), the oldest of those."""
        if jpeg:
            with self._lock:
                self._frames.append({"at": self.clock(), "jpeg": jpeg, "why": why, "about": about[:200]})
                while len(self._frames) > self.keep:
                    self._frames.remove(min(self._frames[:-1], key=lambda f: (self.RANK.get(f["why"], 0), f["at"])))

    def best(self, since=0.0):
        """The most telling recent one: watched again beats stayed on beats stopped at; newer wins ties."""
        rank = self.RANK
        now = self.clock()
        with self._lock:
            fresh = [f for f in self._frames if f["at"] >= since and now - f["at"] <= self.keep_seconds]
        return max(fresh, key=lambda f: (rank.get(f["why"], 0), f["at"])) if fresh else None

    def forget(self, about):
        """Pictures of a page burnt in the fireplace: gone."""
        with self._lock:
            self._frames = [f for f in self._frames if not about or about not in f["about"]]

    def __len__(self):
        return len(self._frames)
