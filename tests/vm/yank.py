#!/usr/bin/env python3
"""Act I, the body: a window it is standing on, pulled away. In the real session, with the window moved
by the compositor as a person's drag moves it:

  1. Dragged gently, the Fox rides along on top of it.
  2. Yanked, its feet lose their grip: the window slides out from under it (it is flung a little the way the
     window went, as off a rug pulled away), it comes down, and is cross about it (a little anger mark, twice).

No AI. Safe beside live mode: ports and folders of its own."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 17178

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-yank-"))
out.mkdir(parents=True, exist_ok=True)
desk = Desktop(out / "logs", key=False)
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999], "glance_minutes": [900, 901]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_NO_POWEROFF="1", CHARACTEROS_THREADS_AFTER="9999")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
state = out / "state" / "characteros"
state.mkdir(parents=True, exist_ok=True)
Memory(state / "memory.db", "fox").remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
notes = out / "notes.txt"
notes.write_text("A window to stand on.\n")


def fox():
    try:
        return SocketStage(sock, who="fox").state()
    except (OSError, RuntimeError):
        return {}


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def sway(command):
    subprocess.run(["swaymsg", "-s", desk.env["SWAYSOCK"], "-q", command], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def drag(wid, x0, x1, y, per_second):
    """The window moved from x0 to x1 at that speed, a step every 1/60 s, as a person's drag moves it."""
    steps = max(1, int(abs(x1 - x0) / per_second * 60))
    started = time.monotonic()
    for k in range(1, steps + 1):
        sway(f"[con_id={wid}] move position {round(x0 + (x1 - x0) * k / steps)} {y}")
        time.sleep(max(0.0, started + k / 60 - time.monotonic()))


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s.get("cast") == ["fox"])(SocketStage(sock)._send(cmd="scene")), timeout=40)
    wait_for("the greeting to pass", lambda: not fox().get("saying"), timeout=60)
    desk.spawn("mousepad", ["mousepad", str(notes)])
    win = wait_for("a window", lambda: next((w for w in windows() if "notes" in w.title), None), timeout=30)
    sway(f"[con_id={win.id}] floating enable, resize set 640 360, move position 300 330")
    desk.run(["sleep", "1"])
    win = next(w for w in windows() if w.id == win.id)

    # On it: it climbs up near the right end of its top.
    SocketStage(sock, who="fox").perch(win.id, 110)
    try:
        wait_for("the Fox on the window", lambda: fox().get("on") == win.id, timeout=25)
    except TimeoutError:
        print("the Fox:", fox(), "the window:", win, flush=True)
        raise
    desk.run(["sleep", "1.5"])
    at = fox()
    print(f"on the window {win.id} at x {at['x']} (window {win.x}..{win.x + win.w})")

    # 1. Gently: it rides along.
    drag(win.id, win.x, win.x - 160, win.y, 220)
    desk.run(["sleep", "0.6"])
    rode = fox()
    print(f"1. dragged 160 px at 220 px/s: on {rode['on']}, x {rode['x']} (moved {rode['x'] - at['x']})")
    assert rode["on"] == win.id, rode
    assert abs((rode["x"] - at["x"]) + 160) <= 20, "it went with the window"
    desk.screenshot(out / "1-rode-along.png")

    # 2. Yanked: off, and cross.
    win = next(w for w in windows() if w.id == win.id)
    huffed, came_off, low = False, None, None
    drag(win.id, win.x, win.x - 520, win.y, 3000)
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        now = fox()
        if now.get("on") != win.id and came_off is None:
            came_off = now
        if "huff" in (now.get("emotes") or []):
            huffed = True
            time.sleep(0.3)   # (drawn on a frame or two after)
            desk.screenshot(out / "2-cross.png")
            break
        time.sleep(0.05)
    print(f"2. yanked 520 px at 3000 px/s: came off at {came_off and (came_off['x'], came_off['on'])}; cross: {huffed}")
    assert came_off is not None, "it came off"
    assert huffed, "and minded"
    win = next(w for w in windows() if w.id == win.id)
    landed = wait_for("down somewhere", lambda: (lambda s: s if s.get("on") is not None else None)(fox()), timeout=5)
    print(f"   down on {landed['on']} at x {landed['x']}; the window now {win.x}..{win.x + win.w}")
    assert landed["on"] != win.id, landed
    assert landed["x"] > rode["x"] - 520 + 60, "left behind: it went less far than the window did"
    print("PASS: dragged gently it rode along on the window; yanked, the window slid out from under it, it came down and was cross")
    ok = True
finally:
    subprocess.run(["pkill", "-f", f"mousepad {notes}"])
    desk.stop()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
