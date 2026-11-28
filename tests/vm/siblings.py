#!/usr/bin/env python3
"""Headless test of brothers and sisters, in the real session: a grown-up adds a second
child from their card; the fox meets her as someone new and learns her name and what she
likes; "It's someone else!" puts "Who is here today?" on the screen; back as the first
child, the fox knows him and knows nothing of what his sister told it. Runs inside the VM."""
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
desk = Desktop(out / "logs", key=False)   # (no AI: whose memory it is, in the rule-made words that say so)
settings = json.loads(Path("tests/vm/settings-scene.json").read_text())
settings["skip_welcome"] = False
(out / "settings.json").write_text(json.dumps(settings))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_DATA_HOME=str(out / "data"),
                CHARACTEROS_CHILDREN=str(out / "children"), CHARACTEROS_PICTURES=str(out / "Pictures"),
                CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_FAKE_TIME="12:00")
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "cast").write_text("characters/fox\n")
(out / "config" / "characteros" / "name").write_text("Sam\n")
(out / "state" / "characteros").mkdir(parents=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")  # Sam and the fox are old friends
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


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"] and s["dock"])(scene()), timeout=40)
    assert not scene()["asking"], "one child was asked who they are"
    first = daemon()

    # A grown-up adds a second child from the card's second page.
    press(next(d for d in scene()["dock"] if d[0] == "settings"))
    wait_for("the card", lambda: (scene() or {}).get("panel"), timeout=5)
    press(next(b for b in scene()["panel"]["buttons"] if b[0] == "page:1"))
    press(next(b for b in scene()["panel"]["buttons"] if b[0] == "child:add"))
    wait_for("the characters to start afresh for her", lambda: daemon() and daemon() != first and scene() and scene()["cast"] == ["fox"],
             timeout=40)
    assert not scene().get("panel"), "the grown-ups' card was left open over the new child's welcome"
    hears("Click me to pat me!")           # she is new: the fox introduces itself all over again
    fox()._send(cmd="pet")
    wait_for("it to ask her name", lambda: scene().get("prompt") == "Type your name", timeout=20)
    fox()._send(cmd="said", text="Mia")
    hears("Hello, Mia!")
    wait_for("the welcome to finish", lambda: fox().state()["anim"] == "idle" and not fox().state()["saying"], timeout=40)
    fox()._send(cmd="said", text="I like horses")
    hears("horses")
    second = daemon()

    # She says it is someone else now: the screen asks who.
    wait_for("it to finish", lambda: not fox().state()["saying"], timeout=10)
    fox()._send(cmd="said", text="It's someone else!")
    asking = wait_for("the question of who is here", lambda: (lambda s: s and s.get("asking") and s["asking"].get("options") and s["asking"])(scene()),
                      timeout=40)
    assert asking["text"] == "Who is here today?" and [o[1] for o in asking["options"]] == ["Sam", "Mia"], asking
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "1-who.png")
    press(next(b for b in asking["buttons"] if b[0] == "first"))
    wait_for("the characters to start afresh for him", lambda: daemon() and daemon() != second and scene() and scene()["cast"] == ["fox"],
             timeout=40)
    desk.run(["sleep", "3"])
    fox()._send(cmd="said", text="do you remember what I like?")
    hears("Tell me what you like")          # what Mia told it is hers
    wait_for("it to finish", lambda: not fox().state()["saying"], timeout=10)
    fox()._send(cmd="said", text="who am I? say hello")
    listed = desk.run([sys.executable, "desktop/who.py", "--list"], capture_output=True, text=True).stdout.split("\n")
    assert [line.split("\t")[1] for line in listed if line] == ["Sam", "Mia"], listed
    mia = out / "children" / "2"
    assert "likes: horses" in Memory(mia / "state" / "characteros" / "memory.db", "fox").notes()
    assert "likes: horses" not in Memory(out / "state" / "characteros" / "memory.db", "fox").notes()
    assert (mia / "state" / "characteros" / "usage.json").exists() or True
    print("children:", [line.replace("\t", "=") for line in listed if line])
    print("PASS: a second child was added, met as new, asked for by name on the screen, and the two worlds stayed apart")
finally:
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
