#!/usr/bin/env python3
"""Headless desktop test of the character's physics: it climbs onto a window,
rides it when it moves, falls when it closes, and lands after being thrown.
Runs inside the VM."""
import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs").start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()
stop = threading.Event()


def terminal():
    return next((w for w in sway.list_windows() if w.app_id == "foot"), None)


try:
    desk.spawn("foot", ["foot"])
    wait_for("terminal", terminal)
    desk.start_shell()
    desk.spawn("chard", ["python3", "-m", "chard", "--pack", "characters/teacher",
                         "--settings", "tests/vm/settings.json",
                         "--journal", str(out / "journal.jsonl"),
                         "--memory", str(out / "memory.db"), "watch"])
    stage = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="teacher")
    ground = sway.output_size()[1] - 8

    def film():
        n = 0
        while not stop.wait(0.25):
            desk.screenshot(out / f"frame-{n:03d}.png")
            n += 1

    filming = threading.Thread(target=film)
    filming.start()

    wait_for("the character to walk on", lambda: stage.state()["x"] == 90, timeout=10)
    w = terminal()
    stage.perch(w.id, 50)
    s = stage.state()
    print("perched:", s, "| window top:", w.y)
    # The owl is 120 px tall, so on a window near the top it stands a little lower.
    assert (s["on"], s["x"], s["y"]) == (w.id, w.x + w.w - 50, max(w.y, 126)), "not standing on the window"

    sway.move(w.id, w.x + 150, w.y + 90)
    moved = wait_for("the window to move", lambda: (lambda n: n if n.x != w.x else None)(terminal()))
    wait_for("the character to ride along",
             lambda: (lambda s: s["on"] == w.id and s["x"] == moved.x + moved.w - 50
                      and s["y"] == max(moved.y, 126))(stage.state()), timeout=5)
    print("rode the window to:", stage.state())

    sway.close(w.id)
    wait_for("the fall", lambda: stage.state()["on"] == "ground", timeout=5)
    s = stage.state()
    print("fell to:", s)
    assert s["y"] == ground

    stage._send(cmd="throw", vx=2600, vy=-1200)
    assert stage.state()["on"] is None, "should be in the air"
    wait_for("the landing", lambda: stage.state()["on"] == "ground", timeout=6)
    s = stage.state()
    print("thrown, landed at:", s)
    assert s["y"] == ground and 24 <= s["x"] <= sway.output_size()[0] - 24, "landed outside the screen"
    wait_for("the Teacher to walk home after being thrown", lambda: stage.state()["x"] == 90, timeout=20)
    print("PASS: climbs, rides, falls, lands, and walks home")
finally:
    stop.set()
    desk.stop()
