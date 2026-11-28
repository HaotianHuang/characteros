#!/usr/bin/env python3
"""Headless desktop test of a child's first minutes and their bedtime. The Fox introduces
itself and waits to be patted; a minute later it is bedtime: the owl has warned, the screen
goes to sleep with the desktop out of reach, a wrong PIN is refused and the right one gives
extra time. Runs inside the VM, with the clock pretended to be 19:59."""
import json
import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
journal_path = out / "journal.jsonl"
household = out / "household.json"
desk = Desktop(out / "logs").start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()
said, stop = [], threading.Event()


def journaled(action):
    if not journal_path.exists():
        return []
    return [r for r in map(json.loads, journal_path.read_text().splitlines()) if r["action"] == action]


try:
    setup = desk.run([sys.executable, "-m", "chard", "--household", str(household), "household", "set",
                      "--audience", "kid", "--bedtime", "20:00", "--wake", "07:00", "--pin", "2580"],
                     capture_output=True, text=True)
    print(setup.stdout.strip())
    assert "2580" not in household.read_text(), "the PIN is stored in the clear"

    # This test is about the welcome too, so unlike the others it does not skip it.
    settings = json.loads(Path("tests/vm/settings-scene.json").read_text())
    settings["skip_welcome"] = False
    (out / "settings.json").write_text(json.dumps(settings))
    desk.env.update(CHARACTEROS_FAKE_TIME="19:59", XDG_STATE_HOME=str(out / "state"))
    desk.start_shell()  # after the pretend time is set, so the dock's clock agrees with the daemon's
    dock = out / "dock.json"
    dock.write_text(json.dumps([{"id": "term", "icon": "app", "command": "foot"}]))
    desk.spawn("chard", [sys.executable, "-m", "chard", "--pack", "characters/fox", "--pack",
                         "characters/teacher", "--household", str(household), "--dock", str(dock),
                         "--journal", str(journal_path), "--memory", str(out / "memory.db"),
                         "--settings", str(out / "settings.json"), "watch"])
    sock = f"{desk.runtime_dir}/characteros-stage.sock"
    fox, owl = SocketStage(sock, "fox"), SocketStage(sock, "teacher")
    scene = lambda: fox._send(cmd="scene")

    def listen():
        ears = {"fox": SocketStage(sock, "fox"), "teacher": SocketStage(sock, "teacher")}
        while not stop.wait(0.2):
            for who, stage in ears.items():
                line = stage.state()["saying"]
                if line and (who, line) not in said:
                    said.append((who, line))

    listening = threading.Thread(target=listen)
    listening.start()

    # The welcome: it asks for a pat and carries on when it gets one.
    wait_for("the fox to ask for a pat", lambda: ("fox", "Click me to pat me!") in said, timeout=20)
    desk.screenshot(out / "1-welcome.png")
    fox._send(cmd="pet")
    wait_for("its thanks", lambda: ("fox", "That's nice!") in said, timeout=8)
    wait_for("it to ask your name", lambda: scene().get("prompt") == "Type your name", timeout=8)
    desk.screenshot(out / "1b-name.png")
    fox._send(cmd="said", text="my name is sam")
    wait_for("a hello by name", lambda: ("fox", "Hello, Sam!") in said, timeout=8)
    assert scene().get("prompt") is None, "the question box closed"
    wait_for("the tour of the dock", lambda: any("pictures open things" in line for _, line in said), timeout=15)

    # Bedtime.
    wait_for("the owl's warning", lambda: any("to bedtime" in line for _, line in said), timeout=15)
    wait_for("night to fall", lambda: scene()["night"], timeout=90)
    wait_for("the fox to go to sleep", lambda: fox.state()["anim"] == "sleep", timeout=40)
    wait_for("the owl to go to sleep", lambda: owl.state()["anim"] == "sleep", timeout=20)
    desk.screenshot(out / "2-night.png")
    _, x, y = scene()["dock"][0]
    assert fox._send(cmd="press", x=x, y=y)["hit"] is None, "the dock still works at night"
    assert not sway.list_windows(), "something opened at night"

    def press(label):
        _, bx, by = next(b for b in scene()["night_buttons"] if b[0] == label)
        fox._send(cmd="press", x=bx, y=by)

    press("grown-up")
    for digit in "1111":
        press(digit)
    wait_for("the wrong PIN to be refused", lambda: journaled("wrong_pin"), timeout=5)
    assert scene()["night"], "a wrong PIN woke the screen"
    desk.screenshot(out / "3-pad.png")
    for digit in "2580":
        press(digit)
    wait_for("the right PIN to wake the screen", lambda: scene()["night"] is None, timeout=5)
    wait_for("the fox to wake", lambda: fox.state()["anim"] != "sleep", timeout=8)
    assert journaled("extra_time")[0]["args"] == {"minutes": 30}
    stop.set()
    listening.join()
    for who, line in said:
        print(f"{who:>8}: {line}")
    print("PASS: welcomed, warned, put to bed, and let back up by a grown-up")
finally:
    stop.set()
    desk.stop()
