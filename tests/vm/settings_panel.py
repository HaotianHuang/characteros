#!/usr/bin/env python3
"""Headless desktop test of the grown-ups' settings: the gear on the dock opens them,
changes are saved, a new pet joins after Done, and once a PIN is set the card is locked.
Runs inside the VM, on the real session."""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs")
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                CHARACTEROS_SETTINGS="tests/vm/settings-scene.json", CHARACTEROS_MEMORY=str(out / "memory.db"),
                # Midday, whenever this runs: the test sets a bedtime and must not fall asleep.
                CHARACTEROS_FAKE_TIME="12:00")
household = out / "config" / "characteros" / "household.json"
household.parent.mkdir(parents=True, exist_ok=True)
household.write_text('{"audience": "kid"}')  # it starts as a child's computer, with a child's cast
sock = f"{desk.runtime_dir}/characteros-stage.sock"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def press(key):
    """Press a button on the settings card by its id."""
    target = wait_for(f"the {key} button", lambda: next(
        (b for b in (scene() or {}).get("panel", {}).get("buttons", []) if b[0] == key), None)
        if (scene() or {}).get("panel") else None, timeout=5)
    SocketStage(sock)._send(cmd="press", x=target[1], y=target[2])


def saved():
    return json.loads(household.read_text()) if household.exists() else {}


try:
    desk.start(session=True)
    first = wait_for("the session", lambda: (lambda s: s if s and len(s["cast"]) == 3 and s["dock"] else None)(scene()),
                     timeout=40)
    gear = first["dock"][-1]
    assert gear[0] == "settings"
    SocketStage(sock)._send(cmd="press", x=gear[1], y=gear[2])
    panel = wait_for("the settings card", lambda: (scene() or {}).get("panel"), timeout=5)
    assert not panel["locked"], "no PIN is set, so it should open straight away"
    desk.screenshot(out / "1-settings.png")

    press("audience:kid")
    wait_for("the child setting to save", lambda: saved().get("audience") == "kid", timeout=5)
    press("bedtime:+")
    press("bedtime:+")
    wait_for("bedtime to save", lambda: saved().get("bedtime") == "20:15", timeout=5)
    press("daily:+")
    wait_for("screen time to save", lambda: saved().get("daily_minutes") == 120, timeout=5)
    press("cast:bunny")
    press("cast:teacher")  # the owl moves out
    press("pin")
    for digit in "2580":
        press("pad:" + digit)
    wait_for("the PIN to save", lambda: saved().get("pin_hash"), timeout=5)
    assert "2580" not in household.read_text()
    desk.screenshot(out / "2-changed.png")
    print("saved:", {k: v for k, v in saved().items() if k != "pin_hash"})

    press("close")
    now = wait_for("the new cast to arrive", lambda: (lambda s: s if s and sorted(s["cast"]) == [
        "bunny", "companion", "fox"] and not s["panel"] else None)(scene()), timeout=40)
    print("cast after Done:", now["cast"])
    desk.screenshot(out / "3-new-cast.png")

    # Now that there is a PIN, the card is locked.
    SocketStage(sock)._send(cmd="press", x=gear[1], y=gear[2])
    # (The daemon has just restarted; it answers once its characters have walked on.)
    locked = wait_for("the locked card", lambda: (scene() or {}).get("panel"), timeout=25)
    assert locked["locked"] and all(b[0].startswith("pad:") for b in locked["buttons"])
    for digit in "0000":
        press("pad:" + digit)
    desk.run(["sleep", "1"])
    assert scene()["panel"]["locked"], "a wrong PIN opened the settings"
    for digit in "2580":
        press("pad:" + digit)
    opened = wait_for("the right PIN to open it", lambda: (lambda p: p if p and not p["locked"] else None)(
        (scene() or {}).get("panel")), timeout=5)
    assert opened["state"]["audience"] == "kid" and opened["state"]["bedtime"] == "20:15"
    print("PASS: settings saved, the cast changed, and a PIN locks the card")
finally:
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
