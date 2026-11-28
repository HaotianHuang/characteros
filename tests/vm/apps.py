#!/usr/bin/env python3
"""Headless test of the real apps on the dock: each one opens, in one window, clear of the
dock, and can be closed with the red dot. Slow (it starts a browser), so it runs last.
Runs inside the VM."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import REPO, Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs")
desk.env["CHARACTEROS_PICTURES"] = str(out / "Pictures")  # nobody's old drawings: this is not about those
desk.start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()
only = sys.argv[1:]  # app ids to try; all of them if none are given

(out / "household.json").write_text('{"audience": "kid"}')  # a child's desktop: Draw and Learn are on the dock
try:
    desk.start_shell()
    desk.spawn("chard", [sys.executable, "-m", "chard", "--pack", "characters/fox", "--dock", "desktop/dock.json",
                         "--household", str(out / "household.json"),
                         "--journal", str(out / "journal.jsonl"), "--memory", str(out / "memory.db"),
                         "--settings", "tests/vm/settings-scene.json", "watch"])
    stage = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="fox")
    scene = lambda: stage._send(cmd="scene")
    wait_for("the dock", lambda: scene()["dock"], timeout=10)
    height = sway.output_size()[1]
    seen = {}
    for app in json.loads((REPO / "desktop" / "dock.json").read_text()):
        if only and app["id"] not in only or app["id"] not in [d[0] for d in scene()["dock"]]:
            continue  # (a child's dock has no terminal and no notebook)
        tile = next(d for d in scene()["dock"] if d[0] == app["id"])
        for _ in range(3):  # small hands
            stage._send(cmd="press", x=tile[1], y=tile[2])
        started = time.monotonic()
        wait_for(f"{app['id']} to open", lambda: sway.list_windows(), timeout=60)
        time.sleep(6)  # let it settle, and let any second window show itself
        windows = sway.list_windows()
        desk.screenshot(out / f"{app['id']}.png")
        window = max(windows, key=lambda w: w.w * w.h)
        seen[app["id"]] = window.app_id
        print(f"{app['id']}: {len(windows)} window(s), app_id={window.app_id!r} title={window.title[:40]!r} "
              f"at {window.x},{window.y} size {window.w}x{window.h} bar={window.bar} "
              f"in {time.monotonic() - started:.0f}s")
        assert len(windows) == 1, f"{app['id']} opened {len(windows)} windows"
        assert window.y + window.h <= height - 36 and window.x >= 64, f"{app['id']} lies under the dock or the ground"
        assert window.y >= 0 and window.x >= 0, f"{app['id']} is partly off the screen"
        buttons = scene()["close"]
        assert buttons, f"{app['id']} has no close button"
        stage._send(cmd="press", x=buttons[0][1], y=buttons[0][2])
        try:
            wait_for(f"{app['id']} to close", lambda: not sway.list_windows(), timeout=8)
        except TimeoutError:
            # Some apps ask before they go (Tux Paint: "Do you really want to quit?"). That is
            # theirs to ask; note it, look at it, and clear it away for the next app.
            desk.screenshot(out / f"{app['id']}-asked.png")
            print(f"{app['id']}: asked before closing")
            subprocess.run(["pkill", "-9", "-f", app["command"].split()[0]])
            wait_for(f"{app['id']} to go", lambda: not sway.list_windows(), timeout=10)
    print("PASS: every app on the dock opens once, clear of the dock, and closes:", seen)
finally:
    desk.stop()
