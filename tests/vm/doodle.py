#!/usr/bin/env python3
"""Headless test of a drawing coming to life: the drawing app is shut with a picture
saved, the desktop asks, the child says yes, and the thing they drew walks on and says
hello. Runs inside the VM, in the real session (it restarts the characters itself)."""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard import doodle  # noqa: E402
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs")
(out / "household.json").write_text('{"audience": "kid"}')  # a child's desktop: Draw and Learn are on the dock
desk.env["CHARACTEROS_HOUSEHOLD"] = str(out / "household.json")
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), CHARACTEROS_PICTURES=str(out / "Pictures"),
                CHARACTEROS_SETTINGS="tests/vm/settings-scene.json", CHARACTEROS_FAKE_TIME="12:00",
                CHARACTEROS_MEMORY=str(out / "memory.db"))
(out / "config" / "characteros").mkdir(parents=True)
# The fox has lived here a while, so the newcomer is the one with something to say.
settings = json.loads(Path("tests/vm/settings-scene.json").read_text())
settings["skip_welcome"] = False
(out / "settings.json").write_text(json.dumps(settings))
desk.env["CHARACTEROS_SETTINGS"] = str(out / "settings.json")
Memory(out / "memory.db", "fox").remember("met")
(out / "config" / "characteros" / "cast").write_text("characters/fox\n")
sock = f"{desk.runtime_dir}/characteros-stage.sock"


def a_childs_picture(path):
    """A purple monster with two eyes and a mouth, on white paper, the size Tux Paint saves."""
    w, h = 608, 472
    rgba = bytearray(b"\xff" * (w * h * 4))

    def blob(cx, cy, rx, ry, colour):
        for y in range(cy - ry, cy + ry + 1):
            for x in range(cx - rx, cx + rx + 1):
                if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
                    rgba[(y * w + x) * 4:(y * w + x) * 4 + 3] = bytes(colour)
    blob(300, 230, 126, 106, (40, 20, 60))        # outline
    blob(300, 230, 118, 98, (150, 90, 220))       # body
    for x in (230, 370):                          # legs
        blob(x, 350, 22, 50, (40, 20, 60))
    for x in (255, 345):                          # eyes
        blob(x, 200, 30, 30, (255, 255, 255))
        blob(x + 6, 204, 11, 11, (20, 20, 20))
    blob(300, 270, 50, 16, (240, 80, 110))        # mouth
    for x in (240, 300, 360):                     # horns
        blob(x, 118, 14, 30, (250, 190, 50))
    path.parent.mkdir(parents=True, exist_ok=True)
    doodle.write_png(path, w, h, rgba)


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


try:
    desk.start(session=True)
    os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
    sway = SwayBackend()
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"] and s["dock"])(scene()), timeout=40)

    # The drawing app is open, a picture is saved, and the app is shut.
    desk.spawn("paint", ["foot", "--app-id", "TuxPaint.TuxPaint"])
    window = wait_for("the drawing app", lambda: sway.list_windows(), timeout=10)[0]
    desk.run(["sleep", "2"])  # the daemon looks once a second
    a_childs_picture(out / "Pictures" / "saved" / "monster.png")
    sway.close(window.id)
    asking = wait_for("the question", lambda: (scene() or {}).get("asking"), timeout=10)
    assert asking["text"] == "Bring your drawing to life?", asking
    desk.run(["sleep", "0.5"])  # an idle screen is drawn ten times a second, not sixty
    desk.screenshot(out / "1-asked.png")
    yes = next(b for b in asking["buttons"] if b[0] == "yes")
    SocketStage(sock)._send(cmd="press", x=yes[1], y=yes[2])

    # The characters start afresh, and there is one more of them.
    wait_for("the drawing to walk on", lambda: (lambda s: s and "doodle" in s["cast"] and "fox" in s["cast"])(scene()),
             timeout=40)
    alive = SocketStage(sock, who="doodle")
    wait_for("its first words", lambda: alive.state()["saying"] == "I'm alive!", timeout=20)
    desk.screenshot(out / "2-alive.png")
    fox = SocketStage(sock, who="fox")
    wait_for("the fox to come and sniff the newcomer", lambda: fox.state()["anim"] == "sniff", timeout=15)
    assert abs(fox.state()["x"] - alive.state()["x"]) < 140, (fox.state()["x"], alive.state()["x"])
    desk.screenshot(out / "2b-sniffed.png")
    wait_for("it to settle", lambda: not alive.state()["saying"], timeout=10)
    alive._send(cmd="pet")
    wait_for("it to like a pat", lambda: alive.state()["anim"] == "happy", timeout=6)
    desk.screenshot(out / "3-patted.png")
    frames = sorted(p.name for p in (out / "data" / "characteros" / "characters" / "doodle" / "sprites").glob("*.png"))
    print("the pack:", len(frames), "frames, cast file:", (out / "config" / "characteros" / "cast").read_text().split())

    # Shutting the app again without a new picture asks nothing.
    desk.spawn("paint", ["foot", "--app-id", "TuxPaint.TuxPaint"])
    window = wait_for("the drawing app again", lambda: sway.list_windows(), timeout=10)[0]
    desk.run(["sleep", "2"])
    sway.close(window.id)
    desk.run(["sleep", "4"])
    assert not scene()["asking"], "it asked again about the same picture"
    print("PASS: a saved drawing was offered once, came to life, spoke, and liked a pat")
finally:
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
