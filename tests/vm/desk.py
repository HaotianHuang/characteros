#!/usr/bin/env python3
"""Headless desktop test of the parts a child uses and a grown-up controls: the dock
opens an app, a window's close button closes it, a moved window can be put back, a
character is installed with chosen permissions, and a child's computer keeps a
grown-up's character out. Runs inside the VM."""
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
desk = Desktop(out / "logs", key=False).start()   # (no AI: the desk's own parts, and the Fox's rule-made answers)
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()
journal = out / "journal.jsonl"
dock = out / "dock.json"
dock.write_text(json.dumps([{"id": "term", "icon": "app", "command": "foot"},
                            {"id": "write", "icon": "write", "command": "mousepad", "window": "org.xfce.mousepad"}]))


def chard(*args, **kw):
    return desk.run([sys.executable, "-m", "chard", "--journal", str(journal), *args],
                    capture_output=True, text=True, **kw)


def apps():
    return sorted(w.app_id for w in sway.list_windows())


try:
    desk.start_shell()
    desk.spawn("chard", [sys.executable, "-m", "chard", "--pack", "characters/fox", "--dock", str(dock),
                         "--journal", str(journal), "--memory", str(out / "memory.db"),
                         "--settings", "tests/vm/settings-scene.json", "watch"])
    stage = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="fox")
    scene = lambda: stage._send(cmd="scene")
    wait_for("the dock", lambda: scene()["dock"], timeout=10)
    ground = stage.state()["y"]
    assert ground == sway.output_size()[1] - 8, f"the fox is not standing along the bottom of the screen (y={ground})"

    # The dock opens an app.
    _, x, y = scene()["dock"][0]
    assert stage._send(cmd="press", x=x, y=y)["hit"] == ["launch", "term"]
    wait_for("the app to open", lambda: apps() == ["foot"], timeout=10)
    window = sway.list_windows()[0]
    assert window.y + window.h <= sway.output_size()[1] - 36 and window.x >= 64, "the window is lying under the dock or the ground"
    desk.screenshot(out / "1-dock.png")
    print("dock opened:", apps(), "| window keeps clear of the dock")

    # A window that takes the whole screen (a film) gets it: dock and fox step out, and back.
    sway._run(f"[con_id={window.id}] fullscreen enable")
    wait_for("the curtain to come down", lambda: scene()["hidden"], timeout=5)
    assert stage._send(cmd="press", x=x, y=y)["hit"] is None, "the dock was still in the way of the film"
    desk.screenshot(out / "1b-film.png")
    sway._run(f"[con_id={window.id}] fullscreen disable")
    wait_for("the curtain to lift", lambda: not scene()["hidden"], timeout=5)
    window = sway.list_windows()[0]
    print("a full-screen window had the screen to itself")

    # A character moves the window; undo puts it back.
    start = (window.x, window.y)
    sway.move(window.id, start[0] + 200, start[1] + 60)
    with journal.open("a") as f:  # as a character's drag would have journaled it
        f.write(json.dumps({"ts": 1.0, "character": "teacher", "action": "drag_window",
                            "args": {"window": window.id}, "allowed": True,
                            "undo": {"move_window": window.id, "to": list(start)}}) + "\n")
    done = chard("undo")
    now = next(w for w in sway.list_windows() if w.id == window.id)
    print("undo:", done.stdout.strip())
    assert (now.x, now.y) == start, f"undo did not put the window back: {(now.x, now.y)} vs {start}"
    assert "Nothing to undo" in chard("undo").stdout

    # The close button closes it.
    button = wait_for("a close button", lambda: scene()["close"], timeout=5)[0]
    assert stage._send(cmd="press", x=button[1], y=button[2])["hit"] == ["close", window.id]
    wait_for("the window to close", lambda: apps() == [], timeout=5)
    print("close button closed the window")

    # Small hands: five quick presses open one window, and a press later brings it forward.
    write = next(d for d in scene()["dock"] if d[0] == "write")
    for _ in range(5):
        stage._send(cmd="press", x=write[1], y=write[2])
    wait_for("the writing app", lambda: len(sway.list_windows()) == 1, timeout=20)
    time.sleep(4)  # long enough for any second copy to have shown up
    assert len(sway.list_windows()) == 1, f"pressing five times opened {apps()}"
    stage._send(cmd="press", x=write[1], y=write[2])
    time.sleep(3)
    assert len(sway.list_windows()) == 1, f"a press while it was open started another: {apps()}"
    assert journal.read_text().count('"app": "write"') == 1
    print("five presses opened one window; a later press only brought it forward")

    # Ask where something is and the fox goes and stands by its picture.
    stage._send(cmd="said", text="How do I write?")
    wait_for("the fox to answer", lambda: stage.state()["saying"] == "Press the page to write!", timeout=20)
    assert abs(stage.state()["x"] - 324) <= 6, (stage.state()["x"], write)   # as near the foot of the rail as the ground goes, looking at it
    desk.screenshot(out / "2-show-me.png")
    sway.close(sway.list_windows()[0].id)
    wait_for("the writing app to close", lambda: apps() == [], timeout=5)
    print("asked how to write, the fox stood by the page and said to press it")

    # A treat from the dock: it lands, the fox fetches it.
    treat = next(d for d in scene()["dock"] if d[0] == "treat")
    assert stage._send(cmd="press", x=treat[1], y=treat[2])["hit"] == ["treat", None]
    wait_for("the treat to land", lambda: scene()["props"], timeout=6)
    wait_for("the fox to eat it", lambda: not scene()["props"], timeout=25)
    print("treat button fed the fox")

    # The ball: thrown in from the dock, it bounces, and the fox runs over and knocks it back.
    ball = next(d for d in scene()["dock"] if d[0] == "ball")
    assert stage._send(cmd="press", x=ball[1], y=ball[2])["hit"] == ["ball", None]
    wait_for("the ball", lambda: scene()["balls"], timeout=5)
    desk.screenshot(out / "3-ball.png")
    wait_for("the fox to knock it", lambda: scene()["balls"][0][3] >= 1, timeout=30)
    wait_for("the fox to tire of it", lambda: scene()["balls"][0][3] == 3, timeout=60)
    print("ball thrown in; the fox knocked it back three times and left it for you")

    # The power button asks first. (Only "Not yet" is pressed here: yes would stop this VM.)
    power = next(d for d in scene()["dock"] if d[0] == "power")
    stage._send(cmd="press", x=power[1], y=power[2])
    question = wait_for("the question", lambda: scene()["asking"], timeout=5)
    assert question["text"] == "Turn the computer off?"
    assert stage._send(cmd="press", x=treat[1], y=treat[2])["hit"] is None, "the dock works behind the question"
    no = next(b for b in question["buttons"] if b[0] == "no")
    stage._send(cmd="press", x=no[1], y=no[2])
    assert scene()["asking"] is None
    assert "power_off" not in journal.read_text()
    print("power button asked, and 'Not yet' changed nothing")

    # Installing: the user chooses, and the choice is what the character gets.
    grants = out / "grants.json"
    asked = subprocess.run([sys.executable, "-m", "chard", "--pack", "characters/companion",
                            "--grants", str(grants), "install"], input="1 3\n", capture_output=True,
                           text=True, cwd=REPO, env=desk.env)
    print(asked.stdout.strip())
    assert len(json.loads(grants.read_text())["companion"]) == 2

    # A child's computer: no grown-up's character, and nothing sensitive is on offer.
    kid = chard("--pack", "characters/mommy", "--household", "desktop/household-kid.json", "trigger", "x")
    assert kid.returncode == 1 and "for grown-ups" in kid.stdout, kid.stdout + kid.stderr
    offered = subprocess.run([sys.executable, "-m", "chard", "--pack", "characters/companion",
                              "--grants", str(out / "kid-grants.json"), "--household",
                              "desktop/household-kid.json", "install", "--yes"],
                             capture_output=True, text=True, cwd=REPO, env=desk.env)
    kid_grants = set(json.loads((out / "kid-grants.json").read_text())["companion"])
    assert not kid_grants & {"cloud.model", "screen.see", "browser.page.read"}, kid_grants
    print("child's computer:", kid.stdout.strip(), "|", offered.stdout.strip())

    print(chard("journal", "-n", "6").stdout.strip())
    print("PASS: dock, close button, undo, install and kid mode")
finally:
    desk.stop()
