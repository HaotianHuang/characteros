#!/usr/bin/env python3
"""Where their eyes are, end to end in the real session, with a stand-in for the Mac's camera
(mac/gaze.py's own Line, sending what a calibrated camera would):

  - it connects on the session's gaze port and is told the desktop's size; the eye shows under
    the clock (gaze_on in the journal);
  - a calibration dot it asks for is drawn on the desktop, and taken away;
  - on a page with a big post at the top and a smaller one below, its eyes rest on the smaller
    one: that is what held them (kept in the library), not the post filling the screen;
  - when it goes, the eye goes (gaze_off).

No camera, no Claude, no TypeSafe: nothing leaves the VM. Safe beside live mode: ports and
folders of its own.
"""
import http.server
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "mac"))
import gaze as mac  # noqa: E402
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 18078          # the session's ports (its gaze port: BASE + 4), not live mode's
SITE = 18090
BIG = "A huge photo post that fills most of the screen, about nothing much at all"
SMALL = "Bo Ren: interviewing my dad every week to build an AI dadbot, so I can still ask him things"

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-gaze-"))
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
(site / "feed.html").write_text(
    "<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Home - Feedly</title></head>"
    "<body style='margin:0;font:22px sans-serif'><main>"
    f"<article style='height:62vh;background:#dde;padding:20px;box-sizing:border-box'><p>{BIG}.</p></article>"
    f"<article style='height:30vh;background:#ede;padding:20px;box-sizing:border-box'><p>{SMALL}.</p></article>"
    "</main></body></html>")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)   # noqa: E731
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), handler)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs", key=False)
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_FAKE_TIME="15:00",
                CHARACTEROS_NO_POWEROFF="1", TYPESAFE_API_KEY="")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
state = out / "state" / "characteros"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def journal(action):
    path = state / "journal.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    return [r for r in rows if r["action"] == action]


def front():
    return next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows() if w.focused), None)


def held():
    try:
        db = sqlite3.connect(state / "library.db")
        return [row[0] for row in db.execute("SELECT words.body FROM texts JOIN words ON words.rowid = texts.id WHERE texts.kind = 'held'")]
    except sqlite3.Error:
        return []


ok = False
line = None
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(scene()), timeout=40)
    desk.start_browser(f"http://127.0.0.1:{SITE}/feed.html")
    window = wait_for("the feed in front", lambda: (lambda w: w if w and w.title.startswith("Home - Feedly") else None)(front()), timeout=60)
    print(f"the browser window: x={window.x} y={window.y} w={window.w} h={window.h}")

    deadline = time.time() + 30
    while line is None and time.time() < deadline:
        try:
            line = mac.Line(port=BASE + 4)
        except OSError:
            time.sleep(0.5)
    assert line is not None, "nothing listens on the gaze port"
    print(f"connected; told the screen is {line.screen}")
    assert tuple(line.screen) == tuple(SwayBackend(desk.env["SWAYSOCK"]).output_size()), line.screen
    wait_for("the eye under the clock", lambda: ((scene() or {}).get("gaze") or {}).get("live"), timeout=5)
    wait_for("gaze_on in the journal", lambda: journal("gaze_on"), timeout=5)

    line.send(dot=[640, 360])
    dot = wait_for("the calibration dot", lambda: ((scene() or {}).get("gaze") or {}).get("dot"), timeout=5)
    desk.run(["sleep", "0.3"])
    desk.screenshot(out / "1-calibration-dot.png")
    print(f"the dot drawn at {dot}")
    line.send(dot=None)
    wait_for("the dot taken away", lambda: not ((scene() or {}).get("gaze") or {}).get("dot"), timeout=5)

    # Checking it (mac/gaze.sh show): a ring where it thinks they look, and gone when they stop checking.
    line.send(show=True)
    for _ in range(10):
        line.send(t=time.time(), x=900, y=200)
        time.sleep(0.05)
    ring = wait_for("the ring where it thinks they look", lambda: ((scene() or {}).get("gaze") or {}).get("seen"), timeout=5)
    desk.screenshot(out / "1b-where-it-thinks-you-look.png")
    print(f"the ring drawn at {ring}")
    assert abs(ring[0] - 900) < 20 and abs(ring[1] - 200) < 20, ring
    line.send(show=False)
    wait_for("the ring taken away", lambda: not ((scene() or {}).get("gaze") or {}).get("seen"), timeout=5)

    # Their eyes on the smaller post: the bottom fifth of the window (the page fills its bottom).
    x, y = window.x + window.w * 0.5, window.y + window.h * 0.82
    began = time.time()
    while time.time() - began < 34:
        line.send(t=time.time(), x=x + (time.time() * 37 % 9) - 4, y=y + (time.time() * 53 % 9) - 4)
        time.sleep(1 / 30)
    desk.screenshot(out / "2-eyes-on-the-smaller-post.png")
    kept = wait_for("what held them, kept", lambda: held(), timeout=15)
    print(f"held, kept in the library: {[k[:70] for k in kept]}")
    assert any("dadbot" in k for k in kept), kept
    assert not any("huge photo post" in k for k in kept), "the post filling the screen was taken as what held them"

    line.close()
    line = None
    wait_for("the eye gone", lambda: not ((scene() or {}).get("gaze") or {}).get("live"), timeout=5)
    wait_for("gaze_off in the journal", lambda: journal("gaze_off"), timeout=5)
    ok = True
    print("PASS: the camera's stand-in connected, its dot was drawn, its eyes chose what held them, and it went")
finally:
    if line is not None:
        line.close()
    desk.stop()
    print(f"output in {out}")
sys.exit(0 if ok else 1)
