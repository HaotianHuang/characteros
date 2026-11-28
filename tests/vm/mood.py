#!/usr/bin/env python3
"""Act IV, the room has a mood, in the real session (time squeezed by settings):

  1. Late (23:20): the screen is warm and a little dim; the Fox yawns.
  2. Two windows: the one they stay in stays clean, the other gathers dust. Long enough in the
     first, and the second goes to frosted glass; a look at it clears the frost, at once, and
     back in the first, the one they glanced at stays clear (a paper beside what they write).
  3. They step away: the Fox sweeps the dusty window into the drawer (it is in the compositor's
     scratchpad, a drawer on the dock). The drawer pressed: it is back.
  4. A feed: after a while in it, the same turns of the wheel move it less far, and the Fox comes
     and lies down across it.

(No AI: nothing is asked of it.) Safe beside live mode: ports, folders and a browser of its own."""
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 15978
SITE = 15990
out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-mood-"))
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
posts = "".join(f"<div class='post'><b>someone{i}</b><p>Post number {i}: a thought, a picture of lunch, an opinion "
                f"about something that happened today.</p></div>" for i in range(300))
(site / "feed.html").write_text(
    "<!doctype html><html><head><meta charset='utf-8'><title>Feed - Home</title><style>body{font:18px sans-serif;"
    "margin:0 auto;max-width:600px}.post{border-bottom:1px solid #ddd;padding:14px 4px;height:120px}</style></head>"
    f"<body>{posts}<script>let t;addEventListener('scroll',()=>{{clearTimeout(t);"
    "t=setTimeout(()=>{document.title='Feed - Home - '+Math.round(scrollY)},150)})</script></body></html>")
class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(site), **k)

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), Handler)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
FEED = f"http://localhost:{SITE}/feed.html"

desk = Desktop(out / "logs", key=False)
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999], "distractions": ["localhost"]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="23:20", CHARACTEROS_NO_POWEROFF="1", CHARACTEROS_AWAY_SECONDS="9999",
                CHARACTEROS_DUST_AFTER="5", CHARACTEROS_DUST_FULL="22", CHARACTEROS_DEEP_AFTER="8",
                CHARACTEROS_HEAVY_AFTER="22", CHARACTEROS_HEAVY_FULL="40")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"


def stage(**cmd):
    try:
        return SocketStage(sock)._send(**cmd)
    except (OSError, RuntimeError):
        return None


def mood():
    return (stage(cmd="mood") or {}).get("mood") or {}


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def titled(title):
    return next((w for w in windows() if w.title == title), None)


def sway(*args):
    return desk.run(["swaymsg", *args], capture_output=True, text=True)


def fox():
    return SocketStage(sock, who="fox").state()


MOUSE = []


def wheel(x, y, clicks):
    """Turns of the wheel over (x, y), through the compositor, as from a mouse (vm/pointer.py)."""
    if not MOUSE:
        from vm.pointer import VirtualPointer
        MOUSE.append(VirtualPointer(desk.env))
    MOUSE[0].move_to(x, y)
    before = page_y()
    MOUSE[0].scroll(clicks, gap=0.12)
    time.sleep(1.0)
    return page_y() - before


def page_y():
    """How far down the feed is scrolled: the page puts it in its title."""
    title = next((w.title for w in windows() if w.title.startswith("Feed")), "")
    last = title.replace(" - Chromium", "").rsplit(" - ", 1)[-1]
    return int(last) if last.isdigit() else 0


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(stage(cmd="scene")), timeout=40)

    # 1. Late: warm, a little dim, and a yawn.
    wait_for("the room warm", lambda: mood().get("warm", 0) > 0.6, timeout=20)
    yawned = False
    end = time.time() + 12
    while time.time() < end and not yawned:
        yawned = fox().get("anim") == "yawn"
        time.sleep(0.1)
    print("warm:", mood()["warm"], "yawned:", yawned)
    stage(cmd="mood", now=True)   # (the warmth creeps in over a minute: all of it now, for the picture)
    desk.run(["sleep", "1"])
    desk.screenshot(out / "1-warm.png")

    # 2. Dust on the one left alone; frost round the one they stay in.
    desk.spawn("other", ["foot", "--title", "other", "sh", "-c", "seq 1 40; sleep 600"])
    wait_for("the other window", lambda: titled("other"), timeout=20)
    desk.spawn("notes", ["foot", "--title", "notes", "sh", "-c", "echo 'Chapter two, the river'; sleep 600"])
    wait_for("the notes window", lambda: titled("notes"), timeout=20)
    sway("[title=^other$]", "move", "position", "120", "60")
    sway("[title=^other$]", "resize", "set", "640", "420")
    sway("[title=^notes$]", "move", "position", "560", "200")
    sway("[title=^notes$]", "resize", "set", "600", "380")
    sway("[title=^notes$]", "focus")
    other, notes = titled("other").id, titled("notes").id
    wait_for("deep in the notes", lambda: mood().get("deep") == notes, timeout=25)
    wait_for("dust on the other", lambda: mood().get("dust", {}).get(str(other), 0) >= 0.3 or
             mood().get("dust", {}).get(other, 0) >= 0.3, timeout=20)
    now = mood()
    print("deep:", now["deep"], "dust:", now["dust"])
    assert str(notes) not in {str(k) for k in now["dust"]}, "the window in front stays clean"
    desk.run(["sleep", "2"])
    desk.screenshot(out / "2-deep-and-dust.png")
    sway("[title=^other$]", "focus")
    wait_for("the frost gone at a look", lambda: mood().get("deep") is None, timeout=3)
    sway("[title=^notes$]", "focus")
    wait_for("deep again, back from a glance", lambda: mood().get("deep") == notes, timeout=4)
    assert mood().get("clear") == [other], ("what they glanced at stays clear, as part of the work", mood())

    # 3. Away: swept into the drawer. The drawer: back.
    wait_for("the other as dusty as it gets", lambda: max([v for k, v in mood().get("dust", {}).items() if str(k) == str(other)] or [0]) >= 1.0,
             timeout=40)
    stage(cmd="signal", name="away")
    wait_for("swept into the drawer", lambda: journal("swept_to_drawer"), timeout=30)
    assert titled("other") is None, "in the drawer, not on the desktop"
    wait_for("a drawer on the dock", lambda: mood().get("drawer") == 1, timeout=5)
    desk.run(["sleep", "1"])
    desk.screenshot(out / "3-in-the-drawer.png")
    stage(cmd="signal", name="returned")
    stage(cmd="signal", name="drawer.open")
    wait_for("out of the drawer", lambda: titled("other"), timeout=10)
    print("swept and back:", journal("swept_to_drawer")[-1]["args"], journal("drawer_opened")[-1]["args"])

    # 4. A feed: lighter at first, heavier later, and the Fox lying across it.
    desk.start_browser(FEED)
    wait_for("the feed", lambda: (lambda w: w and w.title.startswith("Feed"))(next((w for w in windows() if w.focused), None)), timeout=60)
    browser = next(w for w in windows() if w.focused)
    sway(f"[con_id={browser.id}]", "move", "position", "200", "40")
    sway(f"[con_id={browser.id}]", "resize", "set", "900", "560")
    desk.run(["sleep", "3"])
    browser = next(w for w in windows() if w.id == browser.id)
    cx, cy = browser.x + browser.w // 2, browser.y + browser.h // 2
    light = wheel(cx, cy, 6)
    print("six turns, fresh:", light, "px")
    wait_for("the Fox lying across the feed", lambda: journal("lay_across_feed"), timeout=60)
    wait_for("the feed heavy", lambda: time.sleep(1) or (journal_file.exists() and
             max(r["args"].get("heavy", 0) for r in journal("lay_across_feed")) >= 0) and
             fox().get("on") == browser.id, timeout=30)
    desk.run(["sleep", str(max(0, 18))])   # (on to as heavy as it gets)
    heavy = wheel(cx, cy, 6)
    print("six turns, later:", heavy, "px", "fox:", {k: fox().get(k) for k in ("anim", "on")})
    desk.screenshot(out / "4-lying-across-the-feed.png")
    assert light > 0 and heavy < light * 0.7, (light, heavy)
    assert heavy > 0, "heavier, never stuck"
    print("PASS: warm toward midnight, dust and frost, swept into the drawer and back, and a feed grown heavy with the Fox across it")
    ok = True
finally:
    for mouse in MOUSE:
        mouse.close()
    desk.stop()
    server.shutdown()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
