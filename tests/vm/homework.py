#!/usr/bin/env python3
"""Headless test of homework time: a grown-up starts it from their card; a window that is
not homework is put away by the compositor, the other dock pictures stop working, the
homework app still opens, the owl says so, and when it is stopped everything comes back.
Runs inside the VM."""
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs")
desk.env.update(CHARACTEROS_FAKE_TIME="12:00", CHARACTEROS_PICTURES=str(out / "Pictures"), XDG_STATE_HOME=str(out / "state"))
desk.start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()
household = out / "household.json"
household.write_text(json.dumps({"audience": "kid", "homework_apps": ["write", "web"], "homework_sites": ["127.0.0.1"]}))
# Two little websites: one stands in for the school's, the other for anything else.
site = out / "site"
site.mkdir(parents=True)
(site / "index.html").write_text("<html><head><title>School work</title></head><body><h1>Fractions worksheet</h1></body></html>")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("0.0.0.0", 8793), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
dock = out / "dock.json"
dock.write_text(json.dumps([{"id": "term", "icon": "app", "label": "Game", "command": "foot", "window": "foot"},
                            {"id": "write", "icon": "write", "label": "Write", "command": "mousepad", "window": "org.xfce.mousepad"},
                            {"id": "web", "icon": "web", "label": "Web", "command": "true", "window": "chromium-browser"}]))
journal = out / "journal.jsonl"
settings = json.loads(Path("tests/vm/settings-scene.json").read_text())
settings["break_minutes"] = 0.1  # six seconds, not a quarter of an hour
(out / "settings.json").write_text(json.dumps(settings))


def apps():
    return sorted(w.app_id for w in sway.list_windows())


try:
    desk.start_shell()
    desk.spawn("chard", [sys.executable, "-m", "chard", "--pack", "characters/fox", "--pack", "characters/teacher",
                         "--household", str(household), "--dock", str(dock), "--journal", str(journal),
                         "--memory", str(out / "memory.db"), "--settings", str(out / "settings.json"), "watch"])
    sock = f"{desk.runtime_dir}/characteros-stage.sock"
    stage, owl = SocketStage(sock, who="fox"), SocketStage(sock, who="teacher")
    scene = lambda: stage._send(cmd="scene")
    press = lambda spot: stage._send(cmd="press", x=spot[1], y=spot[2])
    tile = lambda name: next(d for d in scene()["dock"] if d[0] == name)
    wait_for("the dock", lambda: scene()["dock"], timeout=10)
    said = []

    def heard(line):
        now = owl.state()["saying"]
        if now and now not in said:
            said.append(now)
        return any(line in s for s in said)

    # A game is open when a grown-up starts homework time from their card.
    press(tile("term"))
    wait_for("the game to open", lambda: apps() == ["foot"], timeout=15)
    press(tile("settings"))
    button = wait_for("the card", lambda: next((b for b in (scene().get("panel") or {}).get("buttons", []) if b[0] == "homework"), None), timeout=5)
    desk.screenshot(out / "1-card.png")
    press(button)
    wait_for("homework time", lambda: scene()["focus"] is not None, timeout=5)
    assert "write" in scene()["focus"] and "term" not in scene()["focus"], scene()["focus"]
    wait_for("the owl to say so", lambda: heard("Homework time"), timeout=10)
    wait_for("the game to be put away", lambda: apps() == [], timeout=6)
    assert scene()["time_left"] == 30, scene()["time_left"]
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "2-homework.png")

    # The game's picture is switched off; the homework app opens and stays.
    press(tile("term"))
    press(tile("ball"))
    time.sleep(3)
    assert apps() == [] and not scene()["balls"], (apps(), scene()["balls"])
    wait_for("the owl's no", lambda: heard("Homework first") or heard("After homework") or heard("Not yet"), timeout=10)
    press(tile("write"))
    wait_for("the writing app", lambda: apps() == ["org.xfce.mousepad"], timeout=20)
    time.sleep(3)
    assert apps() == ["org.xfce.mousepad"], "the homework app was put away too"
    # Something started behind its back (a game from a file, say) is put away as well.
    desk.spawn("sneak", ["foot"])
    time.sleep(4)
    assert apps() == ["org.xfce.mousepad"], apps()
    desk.screenshot(out / "3-working.png")

    # The web during homework: the school's site stays; anything else is closed as it opens.
    sway.close(next(w.id for w in sway.list_windows() if w.app_id == "org.xfce.mousepad"))
    desk.start_browser("http://127.0.0.1:8793/")
    wait_for("the school's site", lambda: any("School work" in w.title for w in sway.list_windows()), timeout=40)
    desk.start_browser("http://localhost:8793/")   # the same pages under another name: not on the list
    closed = lambda: [json.loads(line)["args"] for line in journal.read_text().splitlines() if '"enforce_allowlist"' in line]
    wait_for("the other site to be closed", lambda: any(c["host"] == "localhost" for c in closed()), timeout=40)
    time.sleep(3)
    assert any("School work" in w.title for w in sway.list_windows()), "the school's site was closed too"
    assert not any(c["host"] == "127.0.0.1" for c in closed()), closed()
    desk.screenshot(out / "3b-homework-web.png")
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    wait_for("the browser to go", lambda: apps() == [], timeout=10)
    desk.spawn("write-again", ["mousepad"])
    wait_for("the writing app again", lambda: apps() == ["org.xfce.mousepad"], timeout=20)

    # A grown-up stops it: the game comes back as it was, and there is a star.
    press(tile("settings"))
    button = wait_for("the card again", lambda: next((b for b in (scene().get("panel") or {}).get("buttons", []) if b[0] == "homework"), None), timeout=5)
    assert button[0] == "homework"
    press(button)
    wait_for("homework time to end", lambda: scene()["focus"] is None, timeout=5)
    wait_for("what was put away to come back", lambda: apps().count("foot") == 2, timeout=6)
    wait_for("the star", lambda: heard("Homework done"), timeout=10)
    desk.screenshot(out / "4-done.png")
    record = [json.loads(line)["action"] for line in journal.read_text().splitlines()]
    assert "homework_start" in record and "homework_done" in record and record.count("homework_put_away") == 2, record
    # "Break now" on the card: the screen rests, and (with no PIN here) comes back by itself.
    press(tile("settings"))
    more = wait_for("the card once more", lambda: next((b for b in (scene().get("panel") or {}).get("buttons", []) if b[0] == "page:1"), None), timeout=5)
    press(more)
    press(next(b for b in scene()["panel"]["buttons"] if b[0] == "break"))
    wait_for("the break", lambda: (scene()["night"] or {}).get("reason") == "break", timeout=6)
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "5-break.png")
    wait_for("the break to end", lambda: not scene()["night"], timeout=20)
    assert apps().count("foot") == 2, "a break closed something"
    print("the owl said:", said)
    print("PASS: homework time put the game away, kept the homework app, and gave everything back with a star")
finally:
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    desk.stop()
    server.shutdown()
