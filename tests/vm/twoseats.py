#!/usr/bin/env python3
"""Headless test of two at one desktop: the person and the Fox typing at the same time, each
into their own window, neither's letters landing in the other's. The person writes in one
editor window with their own keyboard; meanwhile the Fox, asked to do a small job, presses into
another window with its own pointer and types there with its own keyboard (a second seat of the
compositor). Both save, and each file holds only its own words. (The Fox's steps come from a
script, not the AI: CHARACTEROS_SCRIPTED_THINK.) Runs inside the VM."""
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
desk = Desktop(out / "logs")
script = out / "think.json"
script.write_text("[]")
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_CACHE_HOME=str(out / "cache"),
                CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_SCRIPTED_THINK=str(script))
(out / "config" / "characteros").mkdir(parents=True)
# Their notes program on their dock, and the Fox let into it (as they would in Settings): Write is the dock's own now.
dock = json.loads((Path(__file__).resolve().parents[2] / "desktop" / "dock.json").read_text())
dock.append({"id": "notes", "label": "Notes", "icon": "write", "command": "mousepad", "window": "org.xfce.mousepad"})
(out / "dock.json").write_text(json.dumps(dock))
desk.env["CHARACTEROS_DOCK"] = str(out / "dock.json")
(out / "config" / "characteros" / "hands.json").write_text(json.dumps({"allowed": ["web", "write", "files", "notes"]}))
(out / "config" / "characteros" / "cast").write_text("characters/sage\ncharacters/fox\n")   # (the Owl, added in the settings)
(out / "state" / "characteros").mkdir(parents=True)
for pet in ("sage", "fox"):
    Memory(out / "state" / "characteros" / "memory.db", pet).remember("met")
theirs, foxs = out / "theirs.txt", out / "fox.txt"
theirs.write_text("")
foxs.write_text("")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"
THEIR_WORDS = "Dear Sam, the lighthouse keeper is back."
FOX_WORDS = "The Fox was here, typing on its own."


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def window(name):
    return next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows() if name in w.title), None)


def sway(*words):
    return desk.run(["swaymsg", *words], capture_output=True, text=True)


person = None
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["sage", "fox"] and s["dock"])(scene()), timeout=40)
    wait_for("the Fox's own seat", lambda: len(json.loads(sway("-t", "get_seats").stdout)) >= 2, timeout=30)
    wait_for("the greeting to pass", lambda: not SocketStage(sock, who="sage").state()["saying"], timeout=60)
    for path in (theirs, foxs):
        subprocess.Popen(["mousepad", "--opening-mode=window", str(path)], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_for(path.name, lambda: window(path.name), timeout=30)
    sway(f'[con_id={window(foxs.name).id}] floating enable, resize set 500 420, move position 700 60')
    sway(f'[con_id={window(theirs.name).id}] floating enable, resize set 500 420, move position 120 60, focus')
    desk.run(["sleep", "1"])
    mine, its = window(theirs.name), window(foxs.name)
    assert mine.focused, ("their window is not the one in front", SwayBackend(desk.env["SWAYSOCK"]).list_windows())

    # Their own hands: a keyboard on their seat, as a person's.
    os.environ.update(desk.env)
    from chard.hands import Hands
    person = Hands(own=False, port=5930)
    person.scale = person.wide / 1280

    script.write_text(json.dumps([
        {"when": "Take the next step", "reply": json.dumps({"do": "click", "x": its.x + its.w // 2, "y": its.y + its.h // 2, "label": "the page"})},
        {"when": "Take the next step", "reply": json.dumps({"do": "type", "text": FOX_WORDS})},
        {"when": "Take the next step", "reply": json.dumps({"do": "key", "key": "s", "mods": ["ctrl"]})},
        {"when": "Take the next step", "reply": json.dumps({"do": "done", "say": "Written and saved."})}]))

    def typing():
        person.type(THEIR_WORDS, pace=0.06)
    assert SocketStage(sock)._send(cmd="pointer").get("at"), "the shell could not feel their pointer"   # (a nudge of seat0: harmless)
    SocketStage(sock).signal("pilot.do", what="write a line in fox.txt and save it")
    wait_for("the Fox to start", lambda: journal("pilot_job"), timeout=10)
    hand = threading.Thread(target=typing)
    hand.start()
    for n in range(4):
        desk.run(["sleep", "0.8"])
        desk.screenshot(out / f"1-both-typing-{n}.png")
    hand.join()
    person.key("s", held="ctrl")
    wait_for("the Fox to finish", lambda: journal("pilot_finished") or journal("pilot_stuck") or journal("pilot_paused"), timeout=60)
    assert journal("pilot_finished"), [r["action"] for r in journal_file.read_text() and [json.loads(x) for x in journal_file.read_text().splitlines()]][-8:]
    assert [s["args"]["by"] for s in [json.loads(x) for x in journal_file.read_text().splitlines()] if s["action"] == "pilot_step"] == ["seat"] * 3
    wait_for("both saved", lambda: theirs.read_text().strip() and foxs.read_text().strip(), timeout=10)
    print("theirs:", repr(theirs.read_text().strip()), "| the Fox's:", repr(foxs.read_text().strip()))
    assert theirs.read_text().strip() == THEIR_WORDS, theirs.read_text()
    assert foxs.read_text().strip() == FOX_WORDS, foxs.read_text()
    assert window(theirs.name).focused, "the Fox took their window from them"
    print("PASS: they and the Fox typed at once, each in their own window with their own keyboard; nothing crossed over")
finally:
    if person is not None:
        person.close()
    subprocess.run(["pkill", "-f", "[m]ousepad"])
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
