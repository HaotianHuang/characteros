#!/usr/bin/env python3
"""Headless test of the Owl looking up at the screen of its own accord, in the real session.
Now and then (here, every few seconds) it takes a look: the screen blinks, and a card shows
the picture with a cross on it. Pressed in time, nothing is done with the look. Left alone,
the look is thought about, and the cross then deletes the picture that was kept. Told to go
away, both of them go; a little later the Owl flies past, takes one look, and is gone again.
(It needs the AI service: without one the Owl does not look, and the test only checks that.)
Runs inside the VM."""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs")
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999],
                                               "glance_minutes": [0.35, 0.37], "flyby_seconds": 9}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_CACHE_HOME=str(out / "cache"),
                CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_FAKE_TIME="15:00")
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "cast").write_text("characters/sage\ncharacters/fox\n")   # (the Owl, added in the settings)
(out / "state" / "characteros").mkdir(parents=True)
for pet in ("sage", "fox"):
    Memory(out / "state" / "characteros" / "memory.db", pet).remember("met")
(out / "notes.txt").write_text("Chapter one. The lighthouse keeper had not spoken to anyone in eleven years.\n")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def a_look(state="taken", timeout=40):
    return wait_for(f"a look that is {state}", lambda: (lambda s: s if s and s["state"] == state else None)(scene().get("snapshot")),
                    timeout=timeout)


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["sage", "fox"] and s["dock"])(scene()), timeout=40)
    subprocess.Popen(["mousepad", str(out / "notes.txt")], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    desk.run(["sleep", "14"])
    if not journal("think"):   # no AI here: it has nothing to think with, so it does not look
        desk.run(["sleep", "10"])
        assert not scene().get("snapshot") and not journal("glance"), "it looked with nothing to think with"
        print("PASS: with no AI service the Owl takes no looks at the screen")
        sys.exit(0)

    # A look, called off in time: nothing is done with it.
    wait_for("any look in progress to pass", lambda: not scene().get("snapshot"), timeout=40)
    look = a_look()
    desk.run(["sleep", "0.3"])
    desk.screenshot(out / "1-looking.png")
    SocketStage(sock)._send(cmd="press", x=look["cross"][0], y=look["cross"][1])
    wait_for("it to be called off", lambda: journal("glance_called_off"), timeout=10)
    assert journal("glance_called_off")[0]["args"]["seen"] is False
    assert look["id"] not in [r["args"]["look"] for r in journal("glance")], "a look that was called off was thought about"

    # The next one is left: it is thought about; the cross then deletes the picture that was kept.
    sent = a_look("sent", timeout=60)
    kept = wait_for("the picture it thought about", lambda: [r["args"]["screenshot"] for r in journal("think")
                                                               if r["args"].get("screenshot") and os.path.exists(r["args"]["screenshot"])], timeout=30)
    wait_for("its thought", lambda: len(journal("think_result")) >= len(journal("think")), timeout=60)
    print("looked, unasked; the Owl:", SocketStage(sock, who="sage").state()["saying"] or "(nothing worth saying)")
    still = scene().get("snapshot")
    if still and still["id"] == sent["id"]:
        SocketStage(sock)._send(cmd="press", x=still["cross"][0], y=still["cross"][1])
        wait_for("it to be forgotten", lambda: journal("glance_forgotten"), timeout=10)
        wait_for("the picture to be deleted", lambda: not os.path.exists(kept[-1]), timeout=10)

    # Sent away, they go; a little later the Owl flies past and takes one look.
    wait_for("it to be quiet", lambda: not SocketStage(sock, who="sage").state()["saying"], timeout=60)
    looks = len(journal("glance")) + len(journal("glance_called_off"))
    SocketStage(sock, who="sage")._send(cmd="said", text="Go away for a bit")
    wait_for("them to go", lambda: scene()["hidden"], timeout=10)
    wait_for("the Owl to fly past", lambda: scene().get("visiting") == "sage", timeout=40)
    desk.run(["sleep", "2.6"])
    desk.screenshot(out / "2-fly-past.png")
    a_look(timeout=20)
    desk.run(["sleep", "0.3"])
    desk.screenshot(out / "3-fly-past-look.png")
    assert journal("fly_past")
    wait_for("it to be gone again", lambda: scene().get("visiting") is None and scene()["hidden"], timeout=40)
    print("PASS: a look called off was not thought about; a look left alone was, and could be forgotten; "
          "sent away, the Owl flew past, looked once, and left")
finally:
    subprocess.run(["pkill", "-f", "[m]ousepad"])
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
