"""The browser sense and hand. The extension reports its tabs once a second (twice while
the pages have things to tell, at once when something matters), with what its sense.js saw in
the pages meanwhile (chard/sense.py), and picks up commands (close this tab) in the reply. It
also keeps one request waiting here (/browser/wait), answered the moment a command is waiting,
so it reports at once for it: a character's paws and pointer in a page do not wait for the
next report."""
from __future__ import annotations

import errno
import json
import os
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

WAIT_SECONDS = 20.0        # how long the extension's waiting request is held at most
MAX_REPORT = 24_000_000   # bytes in one report from the extension, at most

PORT = int(os.environ.get("CHARACTEROS_PORT") or 7878)   # (another, for a test session beside a live one: the rest follow it)
STALE_AFTER = 5.0  # seconds without a report before we stop trusting the tab list
# What we keep of a page the extension read, and how much of each part.
PAGE_LIMITS = {"title": 200, "description": 300, "selection": 2500, "text": 12000, "error": 200, "wrote": 8,
               "links": 24000, "viewport": 80}
TYPED_LIMIT = (4, 6000)   # how many things they typed into the page are kept, and how much of each


@dataclass(frozen=True)
class Tab:
    id: int
    url: str
    title: str = ""
    active: bool = False

    @property
    def host(self) -> str:
        return (urlsplit(self.url).hostname or "").lower()


class BrowserLink:
    def __init__(self, clock=time.monotonic):
        self._lock = threading.Lock()
        self._tabs = []
        self._commands = []
        self._closing = {}  # tab id -> when we asked for it to be closed
        self._pages = {}    # tab id -> what the extension read from that page
        self._page_arrived = threading.Condition(self._lock)
        self._seen = None
        self._clock = clock
        self._answers = {}  # token -> what the extension answered
        self._asked = 0
        self.door = None    # the paw on the door to a place time goes (chard/steer.py), if there is one
        self.sense = None   # what is going on in the pages, as it happens (chard/sense.Sense), if anyone is following
        self.on_margin = None   # (event): a pencil mark rubbed out in a page (chard/margin.py)
        self.on_front = None   # called with the active tab when its page changes, the moment the browser says (chard/eyes.py)
        self.on_signals = None   # called when a report brought something worth a reaction at once (the daemon wakes for it)
        self._front_page = None

    def _queue(self, command):
        """(with the lock held) A command for the extension, which is told at once that one is waiting."""
        self._commands.append(command)
        self._page_arrived.notify_all()

    def wait_for_commands(self, timeout: float = WAIT_SECONDS) -> bool:
        """Held until a command is waiting for the extension (True), or `timeout` passes (False)."""
        with self._page_arrived:
            return bool(self._page_arrived.wait_for(lambda: self._commands, timeout))

    def read_page(self, tab_id: int, timeout: float = 4.0):
        """Ask the extension for the text of one tab: {title, description, selection, text},
        or None if it could not be read in time (a browser page, a slow tab)."""
        with self._page_arrived:
            self._pages.pop(tab_id, None)
            self._queue({"read_tab": tab_id})
            self._page_arrived.wait_for(lambda: tab_id in self._pages, timeout)
            page = self._pages.pop(tab_id, None)
        return page if page and not page.get("error") else None

    def report(self, raw_tabs, pages=None, answers=None, sense=None, traffic=None) -> list:
        """Called for each extension report. Returns the commands waiting for it."""
        tabs = [Tab(int(t["id"]), str(t.get("url", "")), str(t.get("title", "")), bool(t.get("active")))
                for t in raw_tabs]
        if sense and self.on_margin is not None:   # (a mark rubbed out in a page's margin: for the margin, not the senses)
            for event in [e for e in sense if isinstance(e, dict) and e.get("kind") == "margin"]:
                try:
                    self.on_margin(event)
                except Exception as e:
                    print(f"browser link: {type(e).__name__}: {e}", file=sys.stderr)
            sense = [e for e in sense if not (isinstance(e, dict) and e.get("kind") == "margin")]
        if self.sense is not None:   # (outside the lock: a busy page should not hold up a command)
            if sense:
                self.sense.ingest(sense, traffic)
                if self.on_signals is not None and self.sense.pending():
                    try:
                        self.on_signals()
                    except Exception as e:
                        print(f"browser link: {type(e).__name__}: {e}", file=sys.stderr)
            self.sense.closed([t.id for t in tabs])
        with self._lock:
            now = self._clock()
            # A tab we just asked to close may still be in this report; it is as good as gone.
            self._closing = {i: at for i, at in self._closing.items() if now - at < STALE_AFTER}
            self._tabs = [t for t in tabs if t.id not in self._closing]
            self._seen = now
            for tab_id, page in (pages or {}).items():
                if not isinstance(page, dict):
                    continue   # (a page it could not read, a chrome:// or a crashed one: the rest of the report stands)
                kept = {k: str(v)[:PAGE_LIMITS.get(k, 0)] for k, v in page.items() if k in PAGE_LIMITS}
                typed = page.get("typed")
                if isinstance(typed, list):   # what they wrote in the page's own boxes
                    kept["typed"] = [str(t)[-TYPED_LIMIT[1]:] for t in typed[:TYPED_LIMIT[0]] if str(t).strip()]
                self._pages[int(tab_id)] = kept
                self._page_arrived.notify_all()
            for token, value in (answers or {}).items():
                self._answers[str(token)] = value
                self._page_arrived.notify_all()
            commands, self._commands = self._commands, []
            active = next((t for t in self._tabs if t.active), None)
            page = (active.id, active.url.split("#")[0]) if active is not None and active.url else None
            changed, self._front_page = page != self._front_page and page is not None, page or self._front_page
        if changed and self.on_front is not None:   # (outside the lock: whoever listens may ask the link things)
            try:
                self.on_front(active)
            except Exception as e:
                print(f"browser: on_front went wrong ({type(e).__name__}: {e})", file=sys.stderr)
        return commands

    def request(self, timeout: float = 8.0, **command):
        """Ask the extension to do something and wait for its answer (None if none came in
        time). See extension/background.js, answer()."""
        with self._page_arrived:
            self._asked += 1
            token = str(self._asked)
            self._queue(dict(command, ask=token))
            self._page_arrived.wait_for(lambda: token in self._answers, timeout)
            return self._answers.pop(token, None)

    def input_tab(self, tab_id: int, actions: list, timeout: float = 30.0):
        """Presses and keys inside a page, delivered to the page alone: [{"type": "click", "x", "y"},
        {"type": "text", "text", "pace"}, {"type": "key", "key", "mods"}, {"type": "scroll", "x", "y", "dy"}].
        How many were done; -1 if it would have typed into a box for a secret; None if no answer."""
        done = self.request(timeout, input_tab=tab_id, actions=actions)
        return done if isinstance(done, int) else None

    def release_tab(self, tab_id: int) -> None:
        self.request(4.0, release_tab=tab_id)

    def find_in_tab(self, tab_id: int, words: str, mark: bool = False, colour: str = "", stay: bool = False):
        """Where in the page `words` are: {"box": [x, y, w, h] in the page's pixels, "size": [w, h],
        "control": bool}, or None. With `mark`, a pencil line goes under them. With `stay`, only
        where they are on the screen already: the page is not scrolled to them."""
        found = self.request(6.0, find_in_tab=tab_id, words=words, mark=mark, colour=colour, **({"stay": True} if stay else {}))
        return found if isinstance(found, dict) and found.get("box") else None

    def under_pointer(self, tab_id: int):
        """Where the post or paragraph their pointer rests on in that page is: {"box", "size",
        "text"} in the page's pixels, or None (it rests on nothing, or that is off the screen)."""
        found = self.request(2.0, under_in=tab_id)
        return found if isinstance(found, dict) and found.get("box") else None

    def edit_tab(self, tab_id: int, edits: list, gap_ms: int = 140, pace_ms: int = 0, name: str = "", colour: str = ""):
        """Change what they are writing in that page directly: each {"find", "put"} puts `put`
        where `find` is ("" for find: at the end). {"done": n, "back": [edits that undo it]};
        {"done": -1} for a box for a secret; None if no answer. With `pace_ms` (a letter), it is typed in
        at that pace at a caret of its own, `name` on its flag, beside theirs, which stays where it is."""
        letters = sum(len(str(e.get("put") or "")) for e in edits)
        done = self.request(20.0 + letters * pace_ms * 1.6 / 1000, edit_tab=tab_id, edits=edits, gap=gap_ms, pace=pace_ms,
                            name=name, colour=colour)
        return done if isinstance(done, dict) and "done" in done else None

    def note_in_tab(self, tab_id: int, words: str, note: str, colour: str = "#e8772a", name: str = ""):
        """A note on the page by `words`, a card with `name` on it, the words washed in `colour`:
        {"box": [x, y, w, h] in the page's pixels, "size"}, or None if the words are not there."""
        found = self.request(6.0, note_tab=tab_id, words=words, note=note, colour=colour, name=name)
        return found if isinstance(found, dict) and found.get("box") else None

    def pencil_in_tab(self, tab_id: int, marks: list):
        """The pencil marks kept for that page (chard/margin.py) drawn in its margin, quietly, the page
        not moved: the ids of those that found their words, or None if no answer."""
        placed = self.request(6.0, pencil_tab=tab_id, marks=marks)
        return placed if isinstance(placed, list) else None

    def ring_in_tab(self, tab_id: int, words: str, colour: str = "#e8772a", name: str = "", note: str = ""):
        """A ring drawn round `words` in the page itself, `name` on a tag, and `note` (what was said
        about them) on a note beneath: they scroll with the page and stay with the words.
        {"box": [x, y, w, h] where the words are on the page's screen now, "size"}, or None."""
        found = self.request(6.0, ring_tab=tab_id, words=words, colour=colour, name=name, note=note)
        return found if isinstance(found, dict) and found.get("box") else None

    def activate_tab(self, tab_id: int) -> bool:
        """That tab to the front of its window (the window itself is not raised)."""
        return self.request(4.0, activate_tab=tab_id) == 1

    def navigate_tab(self, tab_id: int, url: str) -> bool:
        return self.request(6.0, navigate_tab=tab_id, url=url) == 1

    def open_url(self, url: str, active: bool = True):
        """Open a new tab: its id, or None."""
        tab = self.request(8.0, open_url=url, active=active)
        return tab if isinstance(tab, int) else None

    def margin_on(self, on: bool) -> None:
        """Whether a page offers them a pencil for its margin (extension/sense.js): only where it is kept."""
        with self._lock:
            self._queue({"margin_on": bool(on)})

    def scroll_tab(self, tab_id: int, y=None):
        """Where that page is scrolled to, [x, y] (after scrolling it to `y`, if given), or None."""
        at = self.request(4.0, scroll_tab=tab_id, **({"y": float(y)} if y is not None else {}))
        return at if isinstance(at, list) and len(at) == 2 else None

    def history_tab(self, tab_id: int, way: str = "back", url: str = "", y=None) -> bool:
        """Back (or forward) in that tab's own history, to the page at `url`; if its history will not take
        it there, the tab goes to `url` itself, scrolled to `y`."""
        return self.request(14.0, history_tab=tab_id, way=way, url=url, **({"y": float(y)} if y is not None else {})) in ("history", "address")

    def viewport_of(self, tab_id: int):
        """[width, height, pixel ratio, outer width, outer height] of the page in that tab, or None."""
        size = self.request(4.0, viewport_of=tab_id)
        return size if isinstance(size, list) and len(size) >= 2 else None

    def tabs(self) -> list:
        with self._lock:
            fresh = self._seen is not None and self._clock() - self._seen < STALE_AFTER
            return list(self._tabs) if fresh else []

    def last_tabs(self) -> list:
        """The tabs as last reported, however long ago (tabs() is empty once they are stale)."""
        with self._lock:
            return list(self._tabs)

    def type_in_tab(self, tab_id: int, text: str = "", pace_ms: int = 45, take: int = 0, timeout: float = 30.0) -> int:
        """Have the page type `text` at its caret, a letter at a time (or take `take` letters
        back). Returns how many letters went in: 0 if there was nowhere to type."""
        with self._page_arrived:
            self._pages.pop(tab_id, None)
            self._queue({"type_tab": tab_id, "text": text, "pace": pace_ms, "take": take})
            self._page_arrived.wait_for(lambda: "wrote" in self._pages.get(tab_id, {}), timeout)
            answer = self._pages.pop(tab_id, None) or {}
        try:
            return int(answer.get("wrote", 0))
        except ValueError:
            return 0

    def focus_tab(self, tab_id: int) -> None:
        """Bring that tab to the front of the browser."""
        with self._lock:
            self._queue({"focus_tab": tab_id})

    def close_tab(self, tab_id: int) -> None:
        with self._lock:
            self._queue({"close_tab": tab_id})
            self._closing[tab_id] = self._clock()
            self._tabs = [t for t in self._tabs if t.id != tab_id]


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        # Only our extension may report. A web page cannot forge its Origin, and
        # the custom header keeps plain cross-site form posts out.
        origin = self.headers.get("Origin", "")
        if (self.path not in ("/browser", "/browser/wait") or not origin.startswith("chrome-extension://")
                or self.headers.get("X-CharacterOS") != "1"):
            self.send_error(403)
            return
        if self.path == "/browser/wait":   # (held until there is a command for it: then it reports at once)
            self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096))
            return self._answer({"ready": self.server.link.wait_for_commands()})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if size > MAX_REPORT:   # (a page gone wild: not read into memory at all)
                self.send_error(413)
                return
            body = json.loads(self.rfile.read(size))
            sense = body.get("sense")
            commands = self.server.link.report(body["tabs"], body.get("pages"), body.get("answers"),
                                               sense if isinstance(sense, list) else None, body.get("traffic"))
        except (ValueError, KeyError, TypeError):
            self.send_error(400)
            return
        self._answer({"commands": commands})

    def _answer(self, what):
        payload = json.dumps(what).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass   # (the browser went away while it waited: closed, or the tab gone; nothing to tell anyone)

    def do_GET(self):
        # The paw on the door: a page of our own that a tab is sent to on its way to a place
        # time goes, and the one way through it. (See chard/steer.py.)
        door = self.server.link.door
        page = door.serve(self.path) if door is not None else None
        if page is None:
            self.send_error(404)
            return
        status, kind, payload = page
        self.send_response(status)
        if status in (302, 303):
            self.send_header("Location", payload.decode())
            payload = b""
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def serve(link: BrowserLink, port: int = PORT, wait: float = 15.0) -> ThreadingHTTPServer:
    """The extension's door. If the port is still held (the daemon before this one, restarting, not quite gone),
    it waits up to `wait` seconds for it rather than failing at once."""
    give_up = time.monotonic() + wait
    while True:
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
            break
        except OSError as e:
            if e.errno != errno.EADDRINUSE or time.monotonic() >= give_up:
                raise
            time.sleep(0.5)
    server.daemon_threads = True   # (the extension's waiting request never holds up the daemon stopping)
    server.link = link
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def tab_for_window(tabs, title, strict=False):
    """The tab showing in a browser window called `title` ("Blank Slate - Chromium"): the active tab of that
    very title; else (not `strict`) the one whose title the window's begins with, the longest (a window's
    title may be cut short; "GitHub" is not "GitHub - repo/x" while that is there too), or the only active
    tab; None if it cannot be told."""
    active = [t for t in tabs if t.active]
    if " - Chromium" in title:   # ("Title - Chromium", or with a profile's name after it)
        name = title.rsplit(" - Chromium", 1)[0].strip()
    else:
        name = title.rsplit(" - ", 1)[0].strip() if " - " in title else title.strip()
    exact = [t for t in active if t.title and t.title.strip() == name]
    if exact or strict:
        return exact[0] if exact else None
    match = [t for t in active if t.title and name.startswith(t.title.strip())]
    if match:
        return max(match, key=lambda t: len(t.title.strip()))
    return active[0] if len(active) == 1 else None


def tab_in(link, title):
    """The tab showing in the browser window called `title`. If the browser has not reported for a few
    seconds (a busy machine), the last tabs it told of, but only a tab whose title says it is that window's."""
    tab = tab_for_window(link.tabs(), title)
    if tab is None and getattr(link, "last_tabs", None) is not None:
        tab = tab_for_window(link.last_tabs(), title, strict=True)
    return tab


class FakeBrowser:
    """A browser for logic tests."""

    def __init__(self, tabs=(), pages=None):
        self._tabs = list(tabs)
        self.closed = []
        self.pages = pages or {}

    def read_page(self, tab_id, timeout=4.0):
        return self.pages.get(tab_id)

    def tabs(self):
        return list(self._tabs)

    def type_in_tab(self, tab_id, text="", pace_ms=45, take=0, timeout=30.0):
        self.typed = getattr(self, "typed", "")
        self.typed = self.typed[:-take] if take else self.typed + text
        return take or len(text)

    def focus_tab(self, tab_id):
        self.focused = tab_id
        self._tabs = [Tab(t.id, t.url, t.title, t.id == tab_id) for t in self._tabs]

    def close_tab(self, tab_id):
        self.closed.append(tab_id)
        self._tabs = [t for t in self._tabs if t.id != tab_id]

    def input_tab(self, tab_id, actions, timeout=30.0):
        self.inputs = getattr(self, "inputs", []) + [(tab_id, list(actions))]
        return len(actions)

    def release_tab(self, tab_id):
        self.released = getattr(self, "released", []) + [tab_id]

    def find_in_tab(self, tab_id, words, mark=False, colour="", stay=False):
        found = getattr(self, "found", {}).get(words)
        if found and mark:
            self.marked = getattr(self, "marked", []) + [words]
        return found

    def edit_tab(self, tab_id, edits, gap_ms=140, pace_ms=0, name="", colour=""):
        self.edits = getattr(self, "edits", []) + [(tab_id, list(edits))]
        self.paces = getattr(self, "paces", []) + [(pace_ms, name)]
        return {"done": len(edits), "back": [{"find": e["put"], "put": e["find"]} for e in reversed(edits)]}

    def navigate_tab(self, tab_id, url):
        self.navigated = getattr(self, "navigated", []) + [(tab_id, url)]
        return True

    def note_in_tab(self, tab_id, words, note, colour="#e8772a", name=""):
        self.notes = getattr(self, "notes", []) + [(tab_id, words, note)]
        return {"box": [40, 300, 200, 18], "size": [1200, 640]}

    def pencil_in_tab(self, tab_id, marks):
        self.pencilled = getattr(self, "pencilled", []) + [(tab_id, list(marks))]
        return [m["id"] for m in marks if m["words"] in getattr(self, "found", {m["words"]: 1 for m in marks})]

    def ring_in_tab(self, tab_id, words, colour="#e8772a", name="", note=""):
        found = getattr(self, "found", {}).get(words)
        if found:
            self.rings = getattr(self, "rings", []) + [(tab_id, words, note)]
        return found

    def activate_tab(self, tab_id):
        self.activated = getattr(self, "activated", []) + [tab_id]
        return True

    def open_url(self, url, active=True):
        self.opened = getattr(self, "opened", []) + [url]
        tab_id = 900 + len(self.opened)
        self._tabs.append(Tab(tab_id, url, "", active))
        return tab_id

    def viewport_of(self, tab_id):
        return getattr(self, "viewport", [1200, 640, 2, 1200, 700])

    def margin_on(self, on):
        self.pencil_offered = bool(on)

    def scroll_tab(self, tab_id, y=None):
        self.scrolls = getattr(self, "scrolls", {})
        if y is not None:
            self.scrolls[tab_id] = float(y)
        return [0, self.scrolls.get(tab_id, 0.0)]

    def history_tab(self, tab_id, way="back", url="", y=None):
        self.went = getattr(self, "went", []) + [(tab_id, way)]
        self.went_to = getattr(self, "went_to", []) + [(url, y)]
        return True
