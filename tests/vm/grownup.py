#!/usr/bin/env python3
"""Headless test of a grown-up's own world on the family computer, in the real session.
The household is a child's, with a PIN. "Who is here today?" lets the child straight in;
choosing the grown-up asks for the PIN, and a wrong one lets nobody in. As the grown-up
there is a terminal on the dock, nothing is rationed, and "Help me focus" gets twenty-five
minutes with the characters asleep, counted down on the dock, until "I'm done". Back as
the child, the terminal is gone again. Runs inside the VM."""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard import household as households  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs")
settings = json.loads(Path("tests/vm/settings-scene.json").read_text())
(out / "settings.json").write_text(json.dumps(settings))
(out / "household.json").write_text(json.dumps({"audience": "kid", "daily_minutes": 90, "web": "list",
                                                "pin_hash": households.hash_pin("2468")}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_DATA_HOME=str(out / "data"),
                CHARACTEROS_CHILDREN=str(out / "children"), CHARACTEROS_PICTURES=str(out / "Pictures"),
                CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_HOUSEHOLD=str(out / "household.json"),
                CHARACTEROS_FAKE_TIME="12:00")
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "cast").write_text("characters/fox\ncharacters/companion\n")
(out / "config" / "characteros" / "name").write_text("Sam\n")
(out / "state" / "characteros").mkdir(parents=True)
for pet in ("fox", "companion"):
    Memory(out / "state" / "characteros" / "memory.db", pet).remember("met")
# The grown-up was added from the card on another day (tests/unit covers the button).
number = desk.run([sys.executable, "desktop/who.py", "--add", "--grownup"], capture_output=True, text=True).stdout.strip()
room = out / "children" / number
(room / "config" / "characteros" / "name").write_text("Dana\n")
(room / "state" / "characteros").mkdir(parents=True)
for pet in ("fox", "companion"):
    Memory(room / "state" / "characteros" / "memory.db", pet).remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def fox():
    return SocketStage(sock, who="fox")


def press(spot):
    SocketStage(sock)._send(cmd="press", x=spot[1], y=spot[2])


def hears(part, timeout=30):
    return wait_for(f"the fox to say {part!r}", lambda: (lambda s: s if s and part in s else None)(fox().state()["saying"]),
                    timeout=timeout)


def daemon():
    return subprocess.run(["pgrep", "-f", "python3 -m [c]hard"], capture_output=True, text=True).stdout.split()


def asked(pad):
    return wait_for("the question" if not pad else "the number pad",
                    lambda: (lambda s: s and s.get("asking") and bool(s["asking"].get("pad")) == pad and s["asking"])(scene()), timeout=40)


def key_in(pin):
    for digit in pin:
        press(next(b for b in scene()["asking"]["buttons"] if b[0] == digit))


def dock_ids():
    return [d[0] for d in scene()["dock"]]


try:
    desk.start(session=True)
    who = asked(False)
    assert [o[1] for o in who["options"]] == ["Sam", "Dana"], who
    assert not daemon(), "the characters started before anyone said who they were"

    # The grown-up's world is behind the grown-ups' PIN.
    press(next(b for b in who["buttons"] if b[0] == number))
    pad = asked(True)
    assert "PIN" in pad["text"] and "Dana" in pad["text"], pad
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "1-pin.png")
    key_in("1111")
    again = asked(False)
    assert "Not that one" in again["text"], again
    assert not daemon(), "a wrong PIN let somebody in"
    press(next(b for b in again["buttons"] if b[0] == number))
    asked(True)
    key_in("2468")
    wait_for("the grown-up's session", lambda: (lambda s: s and s["cast"] == ["fox", "companion"] and s["dock"])(scene()), timeout=40)
    assert "terminal" in dock_ids(), dock_ids()
    assert scene()["time_left"] is None, "a grown-up was given the children's screen-time limit"
    grownup = daemon()

    # Quiet to work in: asked for in a press, counted down on the dock, the characters asleep.
    wait_for("them to settle", lambda: fox().state()["anim"] == "idle" and not fox().state()["saying"], timeout=40)
    fox()._send(cmd="pet")
    fox()._send(cmd="offer_talk", who="fox")  # a real click on it does both of these
    talk = wait_for("the speech bubble", lambda: scene().get("talk"), timeout=10)
    press(talk)
    phrases = wait_for("things to say", lambda: scene().get("phrases"), timeout=10)
    assert "Wake my drawing!" not in [p[0] for p in phrases], phrases
    press(next(p for p in phrases if p[0] == "Help me focus"))
    hears("25 minutes")
    wait_for("the countdown on the dock", lambda: scene()["time_left"] == 25, timeout=10)
    wait_for("the fox to sleep", lambda: fox().state()["anim"] == "sleep", timeout=30)
    wait_for("the cat to sleep", lambda: SocketStage(sock, who="companion").state()["anim"] == "sleep", timeout=30)
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "2-quiet.png")
    fox()._send(cmd="said", text="I'm done")
    hears("25 minutes")  # "25 minutes. Done!", or one of its other ways of saying so
    wait_for("the countdown to go", lambda: scene()["time_left"] is None, timeout=10)

    # Someone else: the child is let straight in, and has a child's desktop.
    wait_for("it to finish", lambda: not fox().state()["saying"], timeout=10)
    fox()._send(cmd="said", text="It's someone else!")
    who = asked(False)
    press(next(b for b in who["buttons"] if b[0] == "first"))
    wait_for("the child's session", lambda: daemon() and daemon() != grownup and scene() and scene()["cast"] == ["fox", "companion"]
             and scene()["dock"], timeout=40)
    assert not (scene().get("asking") or {}).get("pad"), "a child was asked for the PIN"
    wait_for("the terminal to go from the dock", lambda: "terminal" not in dock_ids(), timeout=15)
    wait_for("the child's time left on the dock", lambda: scene()["time_left"] is not None, timeout=15)
    print("PASS: the grown-up's world is behind the PIN, has no limits and a terminal, and keeps quiet while they work; "
          "the child's is as it was")
finally:
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
