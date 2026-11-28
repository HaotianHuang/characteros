#!/usr/bin/env python3
"""Headless desktop test: the Teacher walks to a terminal window and closes it.
Runs inside the VM. Screenshots and the journal land in $CHARACTEROS_OUT."""
import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs").start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()
try:
    desk.spawn("foot", ["foot"])
    wait_for("terminal window", lambda: any(w.app_id == "foot" for w in sway.list_windows()))
    desk.start_shell()
    desk.screenshot(out / "before.png")

    stop = threading.Event()

    def film():
        n = 0
        while not stop.wait(0.5):
            desk.screenshot(out / f"frame-{n:02d}.png")
            n += 1

    filming = threading.Thread(target=film)
    filming.start()
    trick = desk.run(["python3", "-m", "chard", "--pack", "characters/teacher",
                      "--journal", str(out / "journal.jsonl"), "trigger", "demo.first_trick"])
    stop.set()
    filming.join()
    desk.screenshot(out / "after.png")

    left = [w.app_id for w in sway.list_windows()]
    print("windows left:", left)
    assert trick.returncode == 0, "chard did not fire the rule"
    assert "foot" not in left, "the terminal is still open"
    print("PASS: the Teacher closed the terminal")
finally:
    desk.stop()
