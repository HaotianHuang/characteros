"""The page the browser opens on: a child's own start page, made by the system.

Big pictures to press for the places worth going, a search box that asks a search engine
made for children, and, because the system knows what this child has been looking at, a
row of "you were reading about..." to pick up where they left off. If a grown-up has
chosen "only chosen websites", only those are offered. It is a file on the computer.
"""
from __future__ import annotations

import html
import json
import os
import time
from pathlib import Path
from urllib.parse import quote_plus

# (name, address, colour, a picture drawn in text, the site it belongs to)
PLACES = (
    ("Wikipedia", "https://simple.wikipedia.org/", "#6fa8dc", "📖", "wikipedia.org"),
    ("Khan Academy", "https://www.khanacademy.org/", "#8fce6a", "🎓", "khanacademy.org"),
    ("Scratch", "https://scratch.mit.edu/", "#f2a65a", "🐱", "scratch.mit.edu"),
    ("Nat Geo Kids", "https://kids.nationalgeographic.com/", "#f5d04c", "🦁", "kids.nationalgeographic.com"),
    ("NASA", "https://www.nasa.gov/learning-resources/for-kids-and-students/", "#7d8be0", "🚀", "nasa.gov"),
    ("School work", "https://docs.google.com/", "#b28ddb", "✏️", "docs.google.com"),
    ("YouTube", "https://www.youtube.com/", "#ee6e6e", "▶️", "youtube.com"),
    ("ABC Kids", "https://www.abc.net.au/abckids", "#5cc5c0", "🎈", "abc.net.au"),
)
SEARCH = "https://www.kiddle.co/s.php?q="


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "start.html"


def _offered(site, allowed):
    return allowed is None or any(site == a or site.endswith("." + a) or a.endswith("." + site) for a in allowed)


def page(name="", topics=(), allowed=None) -> str:
    """`allowed` is the household's list of sites, or None when any site may be opened."""
    e = html.escape
    hello = f"Hello, {e(name)}!" if name else "Hello!"
    can_search = _offered("kiddle.co", allowed)
    out = ["<!doctype html><meta charset='utf-8'><title>Home</title>", """<style>
body{font:20px/1.4 system-ui,sans-serif;margin:0;background:#eaf3ff;color:#2b2630;text-align:center}
h1{font-size:40px;margin:34px 0 14px} form{margin:0 auto 26px} input{font:24px system-ui;padding:14px 22px;border-radius:30px;border:3px solid #9bbcf0;width:min(560px,70vw)}
button{font:24px system-ui;padding:14px 26px;border-radius:30px;border:0;background:#f2a65a;margin-left:8px}
.places{display:flex;flex-wrap:wrap;justify-content:center;gap:18px;max-width:980px;margin:0 auto}
a.place{display:block;width:200px;padding:22px 0 16px;border-radius:26px;color:#fff;text-decoration:none;font-weight:700;box-shadow:0 4px 0 #0002}
a.place span{display:block;font-size:64px;line-height:1.1} a.place:active{transform:translateY(3px);box-shadow:none}
.again{margin:30px auto 40px;max-width:900px} .again a{display:inline-block;background:#fff;border-radius:22px;padding:8px 20px;margin:6px;color:#2b2630;text-decoration:none;box-shadow:0 2px 0 #0002}
</style>""", f"<h1>{hello}</h1>"]
    if can_search:
        out.append("<form action='https://www.kiddle.co/s.php'><input name='q' placeholder='What do you want to find out?' autofocus>"
                   "<button>Look</button></form>")
    out.append("<div class='places'>")
    for label, address, colour, picture, site in PLACES:
        if _offered(site, allowed):
            out.append(f"<a class='place' style='background:{colour}' href='{e(address)}'><span>{picture}</span>{e(label)}</a>")
    out.append("</div>")
    if topics and can_search:
        out.append("<div class='again'><p>You were looking at&hellip;</p>" + "".join(
            f"<a href='{SEARCH}{quote_plus(t)}'>{e(t)}</a>" for t in list(topics)[:8]) + "</div>")
    return "\n".join(out)


# For a grown-up: fewer, quieter places. (name, address)
GROWNUP_PLACES = (("Wikipedia", "https://en.wikipedia.org/"), ("Docs", "https://docs.google.com/"),
                  ("Mail", "https://mail.google.com/"), ("Scholar", "https://scholar.google.com/"),
                  ("arXiv", "https://arxiv.org/"), ("Gutenberg", "https://www.gutenberg.org/"),
                  ("YouTube", "https://www.youtube.com/"), ("Netflix", "https://www.netflix.com/"))


def night_note(when: float = None, seen: bool = False, now: float = None, slept: bool = True, dreamt=(),
               sunrise: float = None, shower: str = None) -> str:
    """A line for the start page about the night: the shooting star that went over the desktop (shell/meteor.py),
    if it was in the last fourteen hours, and what the Fox dreamt of (chard/dreams.py). "At 2:14 am a shooting
    star went over the desktop. The Fox slept through it; one ear heard. It dreamt of Babel." Or ""."""
    now = time.time() if now is None else now
    parts = []
    if when is not None and 0 <= now - when < 14 * 3600:
        at = time.localtime(when)
        clock = f"{at.tm_hour % 12 or 12}:{at.tm_min:02d} {'am' if at.tm_hour < 12 else 'pm'}"
        parts.append(f"{f'It was the night of {shower}. ' if shower else ''}At {clock} a shooting star went over the desktop.")
        if seen:
            parts.append("The Fox watched it go.")
        elif slept:
            parts.append("The Fox slept through it; one ear heard.")
    dreamt = list(dreamt)
    if dreamt:
        words = dreamt[0] if len(dreamt) == 1 else ", ".join(dreamt[:-1]) + " and " + dreamt[-1]
        fox_named = any(p.startswith("The Fox") for p in parts)
        parts.append(f"{'It' if fox_named else 'In the night the Fox'} dreamt of {words}.")
    if sunrise is not None and 0 <= now - sunrise < 14 * 3600:
        at = time.localtime(sunrise)
        clock = f"{at.tm_hour % 12 or 12}:{at.tm_min:02d} {'am' if at.tm_hour < 12 else 'pm'}"
        parts.append(f"At {clock} {'it' if parts else 'the Fox'} got up to watch the sun rise.")
    return " ".join(parts)


def grownup_page(name="", reads=(), hour=12, companion="The Owl", night_note="") -> str:
    """A grown-up's start page: a search box under the sky, and where they left off.
    `reads` is [(title, address)], most recent first, from the notebook. `night_note`: a line about the night."""
    e = html.escape
    part = ("Still up" if hour < 5 or hour >= 23 else "Good morning" if hour < 12 else "Good afternoon" if hour < 18
            else "Good evening")
    hello = f"{part}, {e(name)}." if name else f"{part}."
    named = json.dumps(name).replace("<", "\\u003c")   # (their name, for the script that greets them by the clock)
    night = hour >= 20 or hour < 6
    moon = ""
    if night_note:   # (the night's moon beside its line, as in the notebook; drawn by the style, the words left as they are)
        from urllib.parse import quote
        from .notebook import moon_drawn
        svg = moon_drawn(time.time() - 6 * 3600).replace('<svg class="moon" ', '<svg xmlns="http://www.w3.org/2000/svg" ')
        moon = f'p.night::before{{content:url("data:image/svg+xml,{quote(svg)}");display:inline-block;vertical-align:-5px;margin-right:9px}}'
    top, low, dot = ("#0b102a", "#1b2a5c", "#8fa6e8") if night else ("#3f6dd9", "#7da6f2", "#ffffff")
    places = "".join(f"<a href='{e(address)}'>{e(label)}</a>" for label, address in GROWNUP_PLACES)
    again = ""
    if reads:
        again = "<section><h2>Where you left off</h2>" + "".join(
            f"<a class='read' href='{e(address)}'>{e(title)}</a>" for title, address in list(reads)[:5]) + "</section>"
    return f"""<!doctype html><meta charset='utf-8'><title>Home</title>
<style>
html,body{{height:100%}} body{{margin:0;font:16px/1.5 Inter,'DejaVu Sans',system-ui,sans-serif;color:#fff;text-align:center;
 background:linear-gradient({top},{low}) fixed}}
body::before{{content:'';position:fixed;inset:0;background-image:radial-gradient({dot} 1.1px,transparent 1.5px);background-size:8px 8px;
 -webkit-mask-image:linear-gradient(transparent 5%,#000 95%);mask-image:linear-gradient(transparent 5%,#000 95%);opacity:.55;pointer-events:none}}
main{{position:relative;max-width:720px;margin:0 auto;padding:17vh 24px 40px}}
h1{{font-weight:600;font-size:44px;letter-spacing:-.02em;margin:0 0 28px}}
form{{display:flex;background:#fff;border-radius:999px;padding:6px;box-shadow:0 10px 30px rgba(0,0,0,.22);margin:0 auto 22px;max-width:620px}}
input{{flex:1;border:0;outline:0;background:transparent;font:17px Inter,'DejaVu Sans',sans-serif;padding:12px 20px;color:#121418}}
button{{border:0;border-radius:999px;background:#121418;color:#fff;font:600 15px Inter,'DejaVu Sans',sans-serif;padding:0 22px;cursor:pointer}}
nav{{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;margin:0 0 44px}}
nav a{{color:#fff;text-decoration:none;font-size:14px;padding:7px 15px;border-radius:999px;background:rgba(10,14,28,.34);backdrop-filter:blur(6px)}}
nav a:hover{{background:rgba(10,14,28,.55)}}
section{{background:rgba(255,255,255,.96);color:#121418;border-radius:24px;padding:18px 22px 20px;text-align:left;box-shadow:0 10px 30px rgba(0,0,0,.18)}}
h2{{font-size:12px;letter-spacing:.09em;text-transform:uppercase;color:#6b7280;margin:0 0 8px;font-weight:600}}
a.read{{display:block;color:#121418;text-decoration:none;padding:8px 0;border-top:1px solid #eceef2;font-size:16px}} a.read:first-of-type{{border-top:0}}
p.night{{margin:-14px 0 26px;font-size:14px;font-style:italic;opacity:.8}} {moon} a.read:hover{{color:#3f6dd9}} p.hint{{margin:26px 0 0;font-size:13px;opacity:.82}} kbd{{background:rgba(10,14,28,.4);border-radius:6px;padding:2px 7px;font:12px Inter,sans-serif}}
</style>
<main><h1 id='hello'>{hello}</h1>{f"<p class='night'>{e(night_note)}</p>" if night_note else ""}
<script>(() => {{   // (the page is written once and opened for hours: the greeting goes by the clock as it is opened)
  const h = new Date().getHours(), name = {named};
  const part = h >= 5 && h < 12 ? "Good morning" : h < 18 && h >= 5 ? "Good afternoon" : h < 23 && h >= 5 ? "Good evening" : "Still up";
  document.getElementById("hello").textContent = name ? `${{part}}, ${{name}}.` : `${{part}}.`;
}})();</script>
<form action='https://duckduckgo.com/'><input name='q' placeholder='Search, or ask a question' autofocus><button>Search</button></form>
<nav>{places}</nav>{again}
<p class='hint'>{e(companion)} reads along. Select any text and press <kbd>Super</kbd> + <kbd>Space</kbd> to ask what it makes of it.</p></main>"""


def write(name="", topics=(), allowed=None, path=None, grownup=False, reads=(), hour=12, companion="The Owl", night_note="") -> Path:
    path = Path(path or default_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    text = grownup_page(name, reads, hour, companion, night_note) if grownup else page(name, topics, allowed)
    try:
        if path.read_text() == text:
            return path
    except OSError:
        pass
    path.write_text(text)
    return path
