#!/usr/bin/env python3
"""Act I, the body: hand it a window. In the real session, with the window moved by the compositor as a
person's drag moves it:

  1. A window moved at a stroke over the Fox (a program putting it there): it stays behind it, as ever.
  2. A window dragged onto the Fox and let go there: it is being handed it. Up it hops onto the window's
     top and looks it over.
  3. Then it gives it back: it rides the window back to where they had it.
  4. Handed it again, but taken back while it is still looking it over: it leaves it where they put it.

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

BASE = 17278

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-hand-"))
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


def drag(wid, x0, x1, y, per_second, to_y=None):
    """The window moved from (x0, y) to (x1, to_y) at that speed, a step every 1/60 s, as a person's drag moves it."""
    to_y = y if to_y is None else to_y
    steps = max(1, int(max(abs(x1 - x0), abs(to_y - y)) / per_second * 60))
    started = time.monotonic()
    for k in range(1, steps + 1):
        sway(f"[con_id={wid}] move position {round(x0 + (x1 - x0) * k / steps)} {round(y + (to_y - y) * k / steps)}")
        time.sleep(max(0.0, started + k / 60 - time.monotonic()))


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s.get("cast") == ["fox"])(SocketStage(sock)._send(cmd="scene")), timeout=40)
    wait_for("the greeting to pass", lambda: not fox().get("saying"), timeout=60)
    desk.spawn("mousepad", ["mousepad", str(notes)])
    win = wait_for("a window", lambda: next((w for w in windows() if "notes" in w.title), None), timeout=30)
    sway(f"[con_id={win.id}] floating enable, resize set 420 300, move position 760 90")
    desk.run(["sleep", "1"])
    wait_for("the Fox on the ground", lambda: fox().get("on") == "ground", timeout=20)
    SocketStage(sock, who="fox")._send(cmd="walk_to", x=420)
    desk.run(["sleep", "2"])
    at = fox()
    print(f"the Fox on the ground at x {at['x']}, y {at['y']}")
    over = (at["x"] - 200, at["y"] - 290)   # (the window over it: its top well above its head, its bottom past its feet)

    # 1. At a stroke: it stays behind.
    sway(f"[con_id={win.id}] move position {over[0]} {over[1]}")
    desk.run(["sleep", "1.5"])
    s = fox()
    print(f"1. put over it at a stroke: on {s['on']}, behind {s.get('behind')}")
    assert s["on"] == "ground", s
    sway(f"[con_id={win.id}] move position 760 90")
    desk.run(["sleep", "1.5"])

    # 2. Dragged onto it and let go. (It may have gone to peek round the window: onto where it is now.)
    wait_for("the Fox still", lambda: (lambda st: st if st.get("on") == "ground" and not st.get("walking") else None)(fox()), timeout=8)
    at = fox()
    over = (at["x"] - 200, at["y"] - 290)
    drag(win.id, 760, over[0], 90, 900, to_y=over[1])
    landed = wait_for("up on the window", lambda: (lambda st: st if st.get("on") == win.id else None)(fox()), timeout=6)
    handed_at = time.monotonic()
    print(f"2. dragged onto it: up on window {landed['on']} at x {landed['x']}, y {landed['y']}; emotes {landed.get('emotes')}")
    desk.run(["sleep", "0.8"])
    desk.screenshot(out / "2-handed.png")

    # 3. Looked over, and given back: ridden back to where they had it.
    back = wait_for("the window given back", lambda: (lambda w: w if w and abs(w.x - 760) + abs(w.y - 90) <= 3 else None)(
        next((w for w in windows() if w.id == win.id), None)), timeout=20)
    print(f"3. given back: the window at {back.x}, {back.y} again")
    desk.run(["sleep", "1.5"])
    desk.screenshot(out / "3-given-back.png")
    rode = fox()
    assert rode.get("on") == win.id, rode   # (it rode it back: up near the screen's top it stands a ledge lower, head on screen)

    # 4. Handed it again, and taken back while it is still looking: where they put it, it stays.
    time.sleep(max(0.0, handed_at + 31 - time.monotonic()))   # (handed at most once in 30 seconds)
    SocketStage(sock, who="fox")._send(cmd="jump_to", x=420, y=at["y"])
    wait_for("the Fox down again", lambda: (lambda st: st if st.get("on") == "ground" and not st.get("walking") else None)(fox()), timeout=10)
    desk.run(["sleep", "1"])
    at = fox()
    over = (at["x"] - 200, at["y"] - 290)
    now = next(w for w in windows() if w.id == win.id)
    drag(win.id, now.x, over[0], now.y, 900, to_y=over[1])
    wait_for("up on the window again", lambda: fox().get("on") == win.id, timeout=6)
    desk.run(["sleep", "0.5"])
    drag(win.id, over[0], 320, over[1], 300, to_y=220)   # (gently: it rides along)
    desk.run(["sleep", "10"])
    kept = next(w for w in windows() if w.id == win.id)
    print(f"4. handed again and taken back at 320, 220: the window at {kept.x}, {kept.y} ten seconds on")
    assert abs(kept.x - 320) + abs(kept.y - 220) <= 12, "left where they put it"
    desk.screenshot(out / "4-taken-back.png")
    print("PASS: a window put over it at a stroke left it behind; a window dragged onto it and let go was handed to it: "
          "up it hopped to look it over, and rode it back to where they had it; taken back meanwhile, it was left where they put it")
    ok = True
finally:
    subprocess.run(["pkill", "-f", f"mousepad {notes}"])
    desk.stop()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
