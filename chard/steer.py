"""Steering: a character's paw on your pointer, and on the door to a place time goes.

The compositor is ours, so a character can do what no program on another computer can: take
hold of the pointer itself. It is a pull, never a lock. The Fox takes your pointer and tugs it,
a little at a time, toward your work; if you pull the other way it lets go (and tumbles), and
that is the end of it for a while.

And the door: you have said what you are working on, and you start for a place time goes. The
first time, a paw is on the door: a page of ours says what you said you were doing, and Enter
(a second press) lets you through. The second time in ten minutes there is no paw.
"""
from __future__ import annotations

import html
import math
import secrets
import subprocess
import time
from urllib.parse import parse_qs, quote, urlsplit

PULL_STEPS = 10        # how many little tugs it takes to bring the pointer over
PULL_GAP = 0.11        # seconds between tugs
LET_GO = 34            # px: the pointer is this far from where it was put: they are pulling back
PASS_MINUTES = 10      # once through the door, it stays open this long


def sway_cursor(x, y, seat="seat0", run=subprocess.run):
    run(["swaymsg", "-q", "seat", seat, "cursor", "set", str(round(x)), str(round(y))], capture_output=True, timeout=3)


def tug(to, where_is, move=sway_cursor, sleep=time.sleep, show=lambda at: None, steps=PULL_STEPS):
    """Take hold of the person's pointer and pull it toward `to`, a little at a time.
    `where_is()` says where their pointer is now (None if it cannot be told).
    Returns "arrived", "let go" (they pulled back), or "no hold" (it could not find the pointer)."""
    start = where_is()
    if start is None:
        return "no hold"
    x0, y0 = start
    put = start
    for i in range(1, steps + 1):
        f = i / steps
        f = f * f * (3 - 2 * f)
        # (a little sideways give in the pull, like a paw would have)
        x = x0 + (to[0] - x0) * f + math.sin(f * math.pi) * 6
        y = y0 + (to[1] - y0) * f
        move(x, y)
        show((x, y))
        put = (x, y)
        sleep(PULL_GAP)
        if i % 3 == 0 or i == steps:
            now = where_is()
            if now is not None and math.hypot(now[0] - put[0], now[1] - put[1]) > LET_GO:
                return "let go"
    return "arrived"


PAW = """<!doctype html><html><head><meta charset="utf-8"><title>{title}</title><style>
html, body {{ margin: 0; height: 100%; background: #f6f1e7; color: #2b2622; font: 18px/1.5 Inter, 'DejaVu Sans', sans-serif; }}
main {{ max-width: 560px; margin: 0 auto; padding: 12vh 28px 0; text-align: center; }}
.paw {{ width: 132px; height: 132px; margin: 0 auto 24px; position: relative; }}
.key {{ position: absolute; left: 6px; right: 6px; bottom: 0; height: 64px; border-radius: 12px; background: #fff;
       box-shadow: 0 4px 0 #cfc3ae, 0 8px 24px rgba(80,60,20,.12); font: 600 15px Inter, sans-serif; color: #7a6f63;
       display: flex; align-items: end; justify-content: center; padding-bottom: 10px; box-sizing: border-box; }}
.pad {{ position: absolute; left: 34px; top: 0; width: 64px; height: 76px; image-rendering: pixelated; }}
h1 {{ font: 600 26px Inter, sans-serif; margin: 0 0 10px; }}
p {{ margin: 8px 0; color: #5a5048; }} .goal {{ color: #2b2622; font-weight: 600; }}
.hint {{ margin-top: 28px; font-size: 14px; color: #8a7f72; }}
button {{ margin-top: 22px; font: 600 15px Inter, sans-serif; padding: 12px 26px; border-radius: 999px; border: 0;
          background: #14161c; color: #fff; cursor: pointer; }}
</style></head><body><main>
<div class="paw"><div class="key">Enter</div>
<svg class="pad" viewBox="0 0 16 19" shape-rendering="crispEdges">
<g fill="#e8772a"><rect x="3" y="6" width="10" height="13"/><rect x="2" y="8" width="12" height="9"/></g>
<g fill="#3b2f2f"><rect x="5" y="12" width="6" height="4"/><rect x="4" y="13" width="8" height="2"/>
<rect x="3" y="8" width="2" height="3"/><rect x="6" y="7" width="2" height="3"/><rect x="9" y="7" width="2" height="3"/><rect x="12" y="8" width="1" height="3"/></g>
<g fill="#fff3e2"><rect x="3" y="17" width="10" height="2"/></g></svg></div>
<h1>{who}'s paw is on the door.</h1>
<p>You said you were working on <span class="goal">{goal}</span>.</p>
<p>This is {host}.</p>
<button id="go" autofocus onclick="location.href='{through}'">Go through anyway</button>
<p class="hint">Press Enter again to go through. Or close this tab and get back to it.</p>
</main><script>
addEventListener("keydown", (e) => {{ if (e.key === "Enter") {{ e.preventDefault(); location.href = "{through}"; }} }});
addEventListener("load", () => document.getElementById("go").focus());   // (Enter works without a click first)
</script></body></html>"""


class Door:
    """The paw on the door. `hold(tab)` says whether a tab on its way somewhere should be sent to
    the paw page first; the page itself, and the way through it, are served from here."""

    def __init__(self, port=None, clock=time.time, who="The Fox", on_through=lambda host: None):
        from .browser import PORT
        self.port = port or PORT   # (the browser's link serves the door's page)
        self.clock = clock
        self.who = who
        self.on_through = on_through
        self.passes = {}    # host -> until when it may be gone to without a paw
        self.waiting = {}   # key -> {"url", "host", "goal"}
        self.goal = ""

    def should_hold(self, host: str) -> bool:
        return self.passes.get(host, 0) < self.clock()

    def hold(self, url: str, host: str, goal: str) -> str:
        """The address of the paw page for a tab on its way to `url`."""
        key = secrets.token_urlsafe(9)
        self.waiting[key] = {"url": url, "host": host, "goal": goal}
        if len(self.waiting) > 40:
            self.waiting.pop(next(iter(self.waiting)))
        self.passes[host] = self.clock() + 20   # (while the page is up, the same tab is not held twice)
        return f"http://127.0.0.1:{self.port}/paw?k={quote(key)}"

    def serve(self, path: str):
        """(status, content type, bytes) for a request to the paw pages, or None."""
        parts = urlsplit(path)
        key = (parse_qs(parts.query).get("k") or [""])[0]
        held = self.waiting.get(key)
        if parts.path == "/paw" and held:
            through = f"/paw/through?k={quote(key)}"
            page = PAW.format(title=html.escape(f"{held['host']}?"), who=html.escape(self.who), goal=html.escape(held["goal"] or "something"),
                              host=html.escape(held["host"]), through=through)
            return 200, "text/html; charset=utf-8", page.encode()
        if parts.path == "/paw/through" and held:
            self.waiting.pop(key, None)
            self.passes[held["host"]] = self.clock() + PASS_MINUTES * 60
            self.on_through(held["host"])
            return 303, "text/plain", held["url"].encode()
        return None
