#!/usr/bin/env python3
"""Headless desktop test of two characters at once: the Teacher warns and then
closes a time-sink tab while the Companion climbs up beside it and pleads.
Runs inside the VM, with example.com standing in for the time sink."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import REPO, Desktop, wait_for  # noqa: E402

SITE = "example.com"
HELPER = ["sudo", "-n", sys.executable, str(REPO / "chard" / "blockhelper.py")]
out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
journal_path = out / "journal.jsonl"
subprocess.run(HELPER + ["unblock", SITE], check=True)
desk = Desktop(out / "logs").start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()
stop = threading.Event()
script = []          # (who, line) in the order the lines were first seen on screen
side_by_side = []    # how far apart they stood on the same window while the Companion pleaded


def did(action):
    if not journal_path.exists():
        return False
    return any(json.loads(line)["action"] == action for line in journal_path.read_text().splitlines())


try:
    desk.spawn("foot", ["foot"])
    wait_for("terminal", lambda: any(w.app_id == "foot" for w in sway.list_windows()))
    desk.start_browser(f"https://{SITE}/")
    wait_for("browser window", lambda: any("hrom" in w.app_id for w in sway.list_windows()), timeout=40)
    desk.start_shell()
    desk.spawn("chard", ["python3", "-m", "chard", "--pack", "characters/teacher",
                         "--pack", "characters/companion",
                         # The scene is about the argument: no wandering off to read the page.
                         "--settings", "tests/vm/settings-scene.json",
                         "--journal", str(journal_path), "--memory", str(out / "memory.db"), "watch"])
    sock = f"{desk.runtime_dir}/characteros-stage.sock"

    def watch():
        stages = {who: SocketStage(sock, who) for who in ("teacher", "companion")}
        n = 0
        while not stop.wait(0.15):
            states = {who: stage.state() for who, stage in stages.items()}
            for who, state in states.items():
                if state["saying"] and (who, state["saying"]) not in script:
                    script.append((who, state["saying"]))
            pleading = "?" in (states["companion"]["saying"] or "")
            # (On the window if there is room on top of it, else beside it: either way, together.)
            if pleading and states["teacher"]["on"] == states["companion"]["on"]:
                side_by_side.append(abs(states["teacher"]["x"] - states["companion"]["x"]))
            if n % 3 == 0:
                desk.screenshot(out / f"frame-{n // 3:03d}.png")
            n += 1

    watching = threading.Thread(target=watch)
    watching.start()
    wait_for("the Teacher to close the tab", lambda: did("close_tab"), timeout=45)
    wait_for("the Companion to give up", lambda: ("companion", "Worth a try.") in script, timeout=15)
    stop.set()
    watching.join()

    for who, line in script:
        print(f"{who:>10}: {line}")
    lines = [line for _, line in script]

    def order(*fragments):
        spots = [next(i for i, line in enumerate(lines) if f in line) for f in fragments]
        return spots == sorted(spots)

    assert order("First warning today", "Five more minutes?", "Not six"), "the warning scene is out of order"
    assert order("Still on", "One more video?", "Overruled", "Worth a try"), "the closing scene is out of order"
    assert side_by_side, "the Companion never came and stood by the Teacher"
    print("pleading from the same window, this far apart:", sorted(set(side_by_side)))
    assert min(side_by_side) >= 60, "they are standing on top of each other"
    print("PASS: two characters shared the screen and played the scene together")
finally:
    stop.set()
    desk.stop()
    subprocess.run(HELPER + ["unblock", SITE])
