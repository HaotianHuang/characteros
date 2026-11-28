#!/usr/bin/env python3
"""Headless desktop test of talking to a character: patting the Fox offers a speech
button, and what is said to it gets an answer on screen: from its brain if it has
credentials, otherwise its own noise. Runs inside the VM; makes one real model call at most."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
journal_path = out / "journal.jsonl"
desk = Desktop(out / "logs").start()


def journaled(action):
    if not journal_path.exists():
        return []
    return [r["args"] for r in map(json.loads, journal_path.read_text().splitlines()) if r["action"] == action]


try:
    desk.start_shell()
    (out / "household.json").write_text('{"audience": "kid", "cloud_for_kids": true}')  # the fox is a child's pet here
    desk.spawn("chard", [sys.executable, "-m", "chard", "--pack", "characters/fox", "--dock", "desktop/dock.json",
                         "--household", str(out / "household.json"),
                         "--settings", "tests/vm/settings-scene.json", "--journal", str(journal_path),
                         "--memory", str(out / "memory.db"), "watch"])
    fox = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="fox")
    scene = lambda: fox._send(cmd="scene")
    wait_for("the fox", lambda: fox.state()["x"] == 90 + 64, timeout=10)   # home: its usual place, past the rail
    desk.run(["sleep", "1.5"])

    # What the user typed arrives as if from the box.
    fox._send(cmd="said", who="fox", text="What do you do all day, fox?")
    said = wait_for("the fox to answer", lambda: fox.state()["saying"], timeout=25)
    desk.screenshot(out / "1-answer.png")
    asked = journaled("think")
    if asked and journaled("think_result") and journaled("think_result")[0]["sent"]:
        assert asked[0]["sent_to_cloud"]["observed"]["they_said"].startswith("What do you do all day")
        assert said == journaled("think_result")[0]["reply"], "it did not say what its brain answered"
        print("the fox's brain answered:", said)
    else:
        assert said == "Yip!", f"without a brain it should make its own noise, not {said!r}"
        print("no brain here; the fox said:", said)
    # The way a child does it: pat it, press the speech button, press something to say.
    wait_for("it to finish speaking", lambda: not fox.state()["saying"], timeout=10)
    fox._send(cmd="pet")
    fox._send(cmd="offer_talk", who="fox")  # a real click on it does both of these
    button = wait_for("the speech button", lambda: scene()["talk"], timeout=5)
    fox._send(cmd="press", x=button[1], y=button[2])
    phrases = wait_for("things to say", lambda: scene()["phrases"], timeout=5)
    assert scene()["typing"] == "fox"
    desk.screenshot(out / "2-talk.png")
    play = next(p for p in phrases if p[0] == "Let's play!")
    fox._send(cmd="press", x=play[1], y=play[2])
    wait_for("the fox to play", lambda: fox.state()["anim"] in ("happy", "crouch"), timeout=6)
    assert scene()["typing"] is None
    print("asked to play with one press, and it played")

    # Real keys: open the box and type, with no click on the box first. A child asked
    # "What's your name?" just starts typing.
    wait_for("it to finish playing", lambda: fox.state()["anim"] == "idle", timeout=20)
    fox._send(cmd="ask", who="fox", prompt="Type your name")
    wait_for("the question box", lambda: scene()["prompt"] == "Type your name", timeout=5)
    desk.run(["sleep", "1"])
    desk.screenshot(out / "3-asked.png")
    # One keyboard for the whole line: it plugs in, waits for the box to notice, types, presses Return.
    desk.run(["wtype", "-s", "1500", "goodnight fox", "-s", "400", "-k", "Return", "-s", "300"])
    wait_for("the box to close", lambda: scene()["typing"] is None, timeout=5)
    wait_for("the fox to go to sleep, as asked", lambda: fox.state()["anim"] in ("yawn", "sleep"), timeout=10)
    print("typed on the keyboard, pressed Return, and it heard")

    # Hide and seek: it runs off and ducks behind the dock; a click on its ears finds it.
    fox._send(cmd="pet")  # wake it from the nap it was just asked to take
    wait_for("it to wake", lambda: fox.state()["anim"] != "sleep", timeout=10)
    fox._send(cmd="said", who="fox", text="Hide and seek!")
    wait_for("the fox to hide", lambda: fox.state()["anim"] == "hide" and not fox.state().get("walking"), timeout=25)
    desk.run(["sleep", "1.5"])
    desk.screenshot(out / "5-hiding.png")
    fox._send(cmd="pet")
    wait_for("it to be found", lambda: fox.state()["saying"] == "You found me!", timeout=10)
    print("played hide and seek, and found it")
    print("PASS: you can say something to a character and it answers")
finally:
    desk.stop()
