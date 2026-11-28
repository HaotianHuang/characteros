"""The week, on one page, for a grown-up: what the child did, what they are into, what the
characters learned, and anything worth a talk. Made on the computer from what the system
itself recorded; it is a file on that computer and goes nowhere else.

  python3 -m chard report --week        # writes it and says where
"""
from __future__ import annotations

import html
import os
import time
from collections import Counter
from pathlib import Path

from .interests import ACTIVITIES, DAY, _span

COLOURS = {"draw": "#f2a65a", "write": "#6fa8dc", "learn": "#8fce6a", "web": "#b28ddb", "files": "#c9c9c9"}
WHAT = {"cruel": "Unkind words", "secret": "Asked for a secret, a photo or where they live"}


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "this-week.html"


def gather(rows, usage_days, interests, likes, pictures=(), now=None, name="", stars=0) -> dict:
    """Everything the page shows, as plain data (so it can be checked without reading HTML)."""
    now = now or time.time()
    since = now - 6 * DAY
    day_keys = [time.strftime("%Y-%m-%d", time.localtime(now - i * DAY)) for i in range(6, -1, -1)]
    week = [r for r in rows if r["ts"] >= since - DAY and time.strftime("%Y-%m-%d", time.localtime(r["ts"])) in day_keys]
    did = lambda action: [r for r in week if r["action"] == action and r["allowed"]]
    apps, sites, made = interests.week()
    return {
        "name": name,
        "days": [(time.strftime("%a", time.strptime(d, "%Y-%m-%d")), round(usage_days.get(d, 0) / 60)) for d in day_keys],
        "activities": [(a, ACTIVITIES[a], s) for a, s in apps.most_common() if a in ACTIVITIES and s >= 60],
        "sites": [(h, s) for h, s in sites.most_common(8) if s >= 60],
        "topics": interests.topics()[:14],
        "made": made,
        "pictures": [str(p) for p in pictures][:8],
        "likes": likes,
        "untried": ACTIVITIES.get(interests.untried() or "", ""),
        "homework": (sum(r["args"].get("minutes", 0) for r in did("homework_done")),
                     sum(r["args"].get("strays", 0) for r in did("homework_done"))),
        "stars": stars,
        "talk": [(time.strftime("%a %H:%M", time.localtime(r["ts"])), r["args"].get("host", ""),
                  WHAT.get(r["args"].get("kind"), "A worrying message"), r["args"].get("excerpt", ""))
                 for r in did("unkind_message")],
        "confided": [(time.strftime("%a %H:%M", time.localtime(r["ts"])), r["args"].get("to", "a character"), r["args"].get("about", ""))
                     for r in did("confided")],
        "closed": Counter(r["args"].get("host") for r in did("close_tab")).most_common(5),
        "bedtimes": len(did("bedtime")), "limits": len(did("limit")), "wrong_pins": len(did("wrong_pin")),
        "ai": sum(1 for r in did("think_result") if r["args"].get("sent")),
        "limits_reached": Counter(r["args"].get("host") for r in did("site_limit")).most_common(5),
        "flicking": Counter(r["args"].get("host") for r in did("hopping")).most_common(5),
    }


def page(data) -> str:
    e = html.escape
    who = e(data["name"]) or "This child"
    out = ["<!doctype html><meta charset='utf-8'><title>This week</title>", """<style>
body{font:17px/1.5 system-ui,sans-serif;max-width:860px;margin:32px auto;padding:0 20px;color:#2b2630;background:#f7f1e6}
h1{font-size:30px;margin:0 0 4px} h2{font-size:20px;margin:30px 0 8px} .quiet{color:#6d6672}
.card{background:#fff;border-radius:14px;padding:16px 20px;margin:10px 0;box-shadow:0 1px 3px #0002}
.talk{border-left:6px solid #e0605a} .bar{height:22px;border-radius:6px;display:inline-block;vertical-align:middle;margin-right:10px}
.days{display:flex;gap:10px;align-items:flex-end;height:130px} .days div{flex:1;text-align:center;font-size:13px}
.days i{display:block;background:#f2a65a;border-radius:6px 6px 0 0;margin:0 6px} img{height:120px;border-radius:8px;margin:4px;background:#fff;box-shadow:0 1px 3px #0003}
.tag{display:inline-block;background:#efe6f8;border-radius:12px;padding:2px 12px;margin:3px} table{border-collapse:collapse} td{padding:3px 14px 3px 0}
</style>""", f"<h1>{who}'s week</h1><p class='quiet'>Made on this computer from what it recorded. It has not been sent anywhere.</p>"]

    if data["talk"] or data["confided"]:
        out.append("<h2>Worth a talk</h2>")
    for when, to, about in data["confided"]:
        out.append(f"<div class='card talk'><b>They told the {e(to.lower())} about {e(about)}</b>, {e(when)}<br>"
                   "<span class='quiet'>It comforted them and said to tell a grown-up. What they typed is not kept.</span></div>")
    if data["talk"]:
        for when, host, what, words in data["talk"]:
            out.append(f"<div class='card talk'><b>{e(what)}</b> on {e(host)}, {e(when)}<br><span class='quiet'>&ldquo;{e(words)}&rdquo;</span></div>")
        out.append("<p class='quiet'>The character nearby told them it was not their fault, not to answer, to keep it and to tell a grown-up. "
                   "This is a list of phrases looked for on the page; it can miss things and it can be wrong.</p>")

    out.append("<h2>Time at the computer</h2><div class='card'><div class='days'>")
    most = max([m for _, m in data["days"]] + [1])
    for day, minutes in data["days"]:
        out.append(f"<div><i style='height:{round(96 * minutes / most)}px'></i>{e(day)}<br>{_span(minutes * 60) if minutes else '–'}</div>")
    out.append("</div></div>")

    out.append("<h2>What they did</h2><div class='card'>")
    if data["activities"]:
        top = data["activities"][0][2]
        out.append("<table>")
        for app, label, seconds in data["activities"]:
            out.append(f"<tr><td>{e(label.capitalize())}</td><td><span class='bar' style='width:{max(6, round(300 * seconds / top))}px;"
                       f"background:{COLOURS.get(app, '#ccc')}'></span>{_span(seconds)}</td></tr>")
        out.append("</table>")
    else:
        out.append("Too soon to say.")
    if data["untried"]:
        out.append(f"<p class='quiet'>Hardly any {e(data['untried'])} this week. The characters will suggest it when they say they are bored.</p>")
    out.append("</div>")

    if data["stars"]:
        out.append(f"<div class='card'><b>Stars from the owl:</b> {'&#11088;' * min(data['stars'], 30)} "
                   "<span class='quiet'>(for learning, writing, homework and drawings)</span></div>")
    if data["homework"][0]:
        minutes, strays = data["homework"]
        out.append(f"<div class='card'><b>Homework time:</b> {_span(minutes * 60)} in all. "
                   + (f"Something else was reached for {strays} time{'s' * (strays != 1)}, and put away." if strays else "Nothing else was reached for.") + "</div>")

    if data["pictures"] or data["made"]:
        out.append(f"<h2>Pictures</h2><div class='card'>{data['made']} brought to life this week.<br>")
        out += [f"<img src='file://{e(p)}' alt='a picture they made'>" for p in data["pictures"]]
        out.append("</div>")

    if data["topics"] or data["sites"] or data["likes"]:
        out.append("<h2>What they are into</h2><div class='card'>")
        if data["topics"]:
            out.append("<p>Looked up or read about:<br>" + "".join(f"<span class='tag'>{e(t)}</span>" for t in data["topics"]) + "</p>")
        for character, things in data["likes"].items():
            out.append(f"<p>Told the {e(character)}: they like " + "".join(f"<span class='tag'>{e(t)}</span>" for t in things) + "</p>")
        if data["sites"]:
            out.append("<p>Websites: " + ", ".join(f"{e(h)} ({_span(s)})" for h, s in data["sites"]) + "</p>")
        out.append("</div>")

    notes = []
    if data["closed"]:
        notes.append("Tabs the owl closed: " + ", ".join(f"{e(h)} ({n})" for h, n in data["closed"]) + ".")
    if data["limits_reached"]:
        notes.append("Reached the day's limit on: " + ", ".join(f"{e(h)} ({n} day{'s' * (n != 1)})" for h, n in data["limits_reached"]) + ".")
    if data["flicking"]:
        notes.append("Flicking quickly from page to page: " + ", ".join(f"{e(h)} ({n})" for h, n in data["flicking"]) + ".")
    if data["bedtimes"]:
        notes.append(f"The screen went to sleep at bedtime {data['bedtimes']} time{'s' * (data['bedtimes'] != 1)}.")
    if data["limits"]:
        notes.append(f"The day's screen time ran out {data['limits']} time{'s' * (data['limits'] != 1)}.")
    if data["wrong_pins"]:
        notes.append(f"A wrong PIN was tried {data['wrong_pins']} time{'s' * (data['wrong_pins'] != 1)}.")
    notes.append(f"Lines asked of the AI service: {data['ai']}." if data["ai"] else "Nothing was sent to an AI service.")
    out.append("<h2>The rest</h2><div class='card'>" + "<br>".join(notes) + "</div>")
    good = []
    if data["stars"]:
        good.append(f"{data['stars']} star{'s' * (data['stars'] != 1)} from the owl")
    if data["homework"][0] and not data["homework"][1]:
        good.append("homework time without reaching for anything else")
    if data["made"]:
        good.append(f"{data['made']} drawing{'s' * (data['made'] != 1)} brought to life")
    if len(data["topics"]) >= 3:
        good.append(f"{len(data['topics'])} different things looked up")
    if good:
        out.insert(3, "<div class='card' style='border-left:6px solid #8fce6a'><b>Worth a well done:</b> " + ", ".join(good) + ".</div>")
    out.append("""<h2>What this computer does for you</h2><div class='card quiet'>
<b>The gear</b> on the dock opens your card; set a PIN there and only you can change any of this.<br>
<b>Bedtime and screen time:</b> a warning ten minutes before, then the screen sleeps. Your PIN gives half an hour more.<br>
<b>Homework time</b> (the card's second page): only homework apps and sites until it is over; everything else is put away and given back.<br>
<b>YouTube and Netflix minutes a day,</b> and <b>only chosen websites</b>: on the card.<br>
<b>Break now:</b> the screen rests until your PIN.<br>
<b>Looking out for them:</b> unkind or unsafe messages on social sites are noticed on this computer and appear at the top of this page.<br>
<b>Nothing here leaves the computer</b> unless you turn on "AI and screen reading"; then what is sent is written in the journal first.
</div>""")
    return "\n".join(out)


def write(path, data) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page(data))
    return path


def told_likes(memory) -> dict:
    """character -> the things this child has told it they like (each only knows its own)."""
    rows = memory.db.execute("SELECT character, text FROM notes ORDER BY ts").fetchall()
    found = {}
    for character, text in rows:
        if text.startswith("likes: "):
            found.setdefault(character, []).append(text[len("likes: "):])
    return found


def make(journal, memory_path, pictures_folder=None, path=None) -> Path:
    """Gather the week from what this computer has recorded and write the page. Returns where."""
    from . import who
    from .interests import Interests, default_path as default_interests
    from .memory import Memory
    from .usage import Usage, default_path as default_usage
    saved = Path(pictures_folder or os.environ.get("CHARACTEROS_PICTURES", os.path.expanduser("~/Pictures"))) / "saved"
    pictures = sorted(saved.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True) if saved.is_dir() else []
    stars = len(Memory(memory_path, "teacher").moments(("star",), since=time.time() - 7 * DAY))
    data = gather(journal.read(), Usage(default_usage()).days, Interests(default_interests()),
                  told_likes(Memory(memory_path, "")), pictures, name=who.get_name(), stars=stars)
    return write(path or default_path(), data)


def make_all(rooms, path=None) -> Path:
    """One page for a grown-up with every child on it, each from their own records.
    `rooms` is children.rooms(): (name, state folder, config folder, pictures folder) apiece."""
    from .interests import Interests
    from .journal import Journal
    from .memory import Memory
    from .usage import Usage
    pages = []
    for name, state, _config, pictures in rooms:
        saved = Path(pictures) / "saved"
        made = sorted(saved.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True) if saved.is_dir() else []
        memory = Path(state) / "memory.db"
        stars = len(Memory(memory, "teacher").moments(("star",), since=time.time() - 7 * DAY)) if memory.exists() else 0
        likes = told_likes(Memory(memory, "")) if memory.exists() else {}
        rows = Journal(Path(state) / "journal.jsonl").read() if (Path(state) / "journal.jsonl").exists() else []
        data = gather(rows, Usage(Path(state) / "usage.json").days, Interests(Path(state) / "interests.json"), likes, made,
                      name=name if name not in ("Me", "Someone new") else "", stars=stars)
        pages.append(page(data))
    if not pages:
        pages = [page(gather([], {}, Interests(), {}))]
    head, first = pages[0].split("</style>", 1)
    guide = "<h2>What this computer does for you</h2>"
    bodies = [first] + [p.split("</style>", 1)[1] for p in pages[1:]]
    # the guide to the computer is said once, at the end, not under every child
    bodies = [b.split(guide)[0] for b in bodies[:-1]] + bodies[-1:]
    path = Path(path or default_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(head + "</style>" + "<hr style='margin:44px 0;border:0;border-top:3px dashed #d9cfbd'>".join(bodies))
    return path
