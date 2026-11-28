#!/usr/bin/env python3
"""Headless test of wandering off, in the real session with the real browser. A grown-up
types what they are meant to be doing into the small goal box on the dock, and opens their
document. Then they wander to a place time goes. The Owl comes over and asks whether this
is that (first a paw on the Enter key holds the door once); they stay; the Fox goes up to the browser, shuts the tab, and the document is back
in front. They wander again and say it is a break: this time nobody touches anything.
Runs inside the VM."""
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
site = out / "site"
site.mkdir(parents=True)
(site / "index.html").write_text("<html><head><title>Q3 plan - Documents</title></head><body style='font:20px sans-serif;margin:48px'>"
                                 "<h1>Q3 plan</h1><p>1. Ship the onboarding rewrite.</p></body></html>")
(site / "video.html").write_text("<html><head><title>Ten hours of cats - VideoTube</title></head><body style='background:#111;color:#eee;"
                                 "font:20px sans-serif;margin:48px'><h1>Ten hours of cats</h1></body></html>")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 8794), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs")
# "localhost" stands in for a place time goes; the document is at 127.0.0.1.
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999], "distractions": ["localhost"]}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_DATA_HOME=str(out / "data"),
                XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_STRAY_PACE="0.3", CHARACTEROS_FAKE_TIME="15:00")
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "config" / "characteros" / "cast").write_text("characters/sage\ncharacters/fox\n")   # (the Owl, added in the settings)
(out / "state" / "characteros").mkdir(parents=True)
for pet in ("sage", "fox"):
    Memory(out / "state" / "characteros" / "memory.db", pet).remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def journal(action, who=None):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action and (who is None or r["character"] == who)]


def said(who):
    return SocketStage(sock, who=who).state()["saying"]


def front():
    return next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows() if w.focused), None)


def open_page(address):
    subprocess.Popen(["desktop/open-site.sh", address], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["sage", "fox"] and s["dock"])(scene()), timeout=40)
    wait_for("the greeting to pass", lambda: not said("sage"), timeout=60)

    # The goal box: a small panel on the dock. Press it, type, Enter.
    spot = wait_for("the goal panel", lambda: scene()["goal"]["button"], timeout=10)
    SocketStage(sock)._send(cmd="press", x=spot[0], y=spot[1])
    wait_for("the box to type in", lambda: scene()["typing"] == "@goal", timeout=5)
    desk.run(["sleep", "0.4"])
    desk.screenshot(out / "1-goal-box.png")
    os.environ.update(desk.env)
    from chard.hands import Hands
    keyboard = Hands(own=False, port=5932)   # (a keyboard on their seat, as theirs: the browser listens to that one only)
    desk.run(["sleep", "0.6"])                # (the shell takes in the new keyboard's layout)
    keyboard.type("I'm meant to be writing the Q3 plan\n", pace=0.03)
    wait_for("the goal on the dock", lambda: scene()["goal"]["text"] == "writing the Q3 plan", timeout=10)
    line = wait_for("the Owl to take note", lambda: (lambda s: s if s and "Q3 plan" in s else None)(said("sage")), timeout=20)
    print("goal set; the Owl:", line)

    # Their work, then a wander.
    open_page("http://127.0.0.1:8794/")
    wait_for("the document", lambda: (lambda w: w and w.title.startswith("Q3 plan"))(front()), timeout=60)
    desk.run(["sleep", "6"])
    open_page("http://localhost:8794/video.html")
    # First the paw on the door: one page that says what they meant to be doing; Enter again goes through.
    wait_for("the paw", lambda: journal("door_held") and (lambda w: w and w.title.startswith("localhost?"))(front()), timeout=30)
    desk.run(["sleep", "0.8"])
    desk.screenshot(out / "2-paw.png")
    keyboard.key("Return")
    wait_for("the way through", lambda: journal("door_through"), timeout=10)
    wait_for("the video", lambda: (lambda w: w and w.title.startswith("Ten hours of cats"))(front()), timeout=30)
    print("the paw held the door once; Enter again went through")
    asked = wait_for("the Owl to ask about it", lambda: journal("task_strayed") and said("sage"), timeout=40)
    print("wandered off; the Owl:", asked)
    desk.screenshot(out / "2b-asked.png")
    assert journal("task_strayed")[0]["args"]["explicit"] is True

    # They stay. The Fox shuts the tab and their document is in front again.
    wait_for("the Fox to be sent", lambda: journal("task_enforced"), timeout=60)
    for n in range(6):   # (pictures of it at work, to look at)
        desk.run(["sleep", "0.7"])
        desk.screenshot(out / f"3-fox-{n}.png")
    wait_for("the tab to be shut by the Fox", lambda: journal("close_tab", "fox"), timeout=30)
    wait_for("the document to be back in front", lambda: (lambda w: w and w.title.startswith("Q3 plan"))(front()), timeout=30)
    assert journal("bring_work", "fox"), "the Fox did not bring the work back"
    after = wait_for("the Owl to say where they were", lambda: (lambda s: s if s and "Q3 plan" in s else None)(said("sage")), timeout=30)
    print("tab shut, document back; the Owl:", after)
    desk.screenshot(out / "4-back.png")

    # Again, and this time it is a break: nobody touches anything.
    wait_for("it to finish", lambda: not said("sage"), timeout=20)
    open_page("http://localhost:8794/video.html")
    wait_for("the Owl to ask again", lambda: len(journal("task_strayed")) >= 2 and said("sage"), timeout=40)
    SocketStage(sock, who="sage")._send(cmd="said", text="it's a break, leave it")
    wait_for("the break to be granted", lambda: journal("task_excused"), timeout=10)
    desk.run(["sleep", "14"])
    assert len(journal("task_enforced")) == 1 and front().title.startswith("Ten hours of cats"), "it shut the tab on a break"

    # Done: the goal comes off the dock.
    SocketStage(sock, who="sage")._send(cmd="said", text="I'm done with that")
    wait_for("the goal to clear", lambda: scene()["goal"]["text"] == "", timeout=10)
    print("PASS: a goal typed on the dock; the Owl asked about a wander; the Fox shut the tab and brought the work back; "
          "a break was left alone; done cleared it")
finally:
    if "keyboard" in globals():
        keyboard.close()
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
