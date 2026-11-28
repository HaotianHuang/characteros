#!/usr/bin/env python3
"""Headless desktop test of the Fox's life: it is petted, eats a treat, naps while you
are away and wakes when you return, and can be shooed away and called back.
Runs inside the VM."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import REPO, Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs").start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()


def poke(*args):
    desk.run([sys.executable, str(REPO / "desktop" / "poke.py"), *args], check=True)


def remembered():
    return [kind for _, kind, _ in Memory(out / "memory.db", "fox").moments()]


try:
    desk.spawn("foot", ["foot"])
    wait_for("terminal", lambda: any(w.app_id == "foot" for w in sway.list_windows()))
    desk.start_shell()
    desk.spawn("chard", ["python3", "-m", "chard", "--pack", "characters/fox",
                         "--settings", "tests/vm/settings.json",
                         "--journal", str(out / "journal.jsonl"), "--memory", str(out / "memory.db"), "watch"])
    stage = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="fox")
    scene = lambda: stage._send(cmd="scene")
    wait_for("the fox to walk on", lambda: stage.state()["x"] >= 60, timeout=10)
    desk.screenshot(out / "1-arrived.png")

    stage._send(cmd="pet")
    wait_for("the pet to be counted", lambda: "pet" in remembered(), timeout=8)
    wait_for("a happy fox", lambda: stage.state()["anim"] == "happy", timeout=5)
    desk.screenshot(out / "2-petted.png")

    poke("treat", "900")
    wait_for("the treat to land", lambda: scene()["props"], timeout=6)
    desk.screenshot(out / "3-treat.png")
    wait_for("the fox to eat it", lambda: not scene()["props"] and "treat" in remembered(), timeout=20)
    assert abs(stage.state()["x"] - 900) < 5, "it did not go to the treat"
    print("ate the treat at x =", stage.state()["x"])

    poke("away")
    wait_for("the fox to fall asleep", lambda: stage.state()["anim"] == "sleep", timeout=20)
    desk.screenshot(out / "4-asleep.png")
    poke("returned")
    wait_for("the fox to wake", lambda: stage.state()["anim"] in ("happy", "idle"), timeout=6)
    print("napped while away, woke on return")

    poke("shoo", "1")
    assert scene()["hidden"], "shoo did not hide the fox"
    desk.screenshot(out / "5-shooed.png")
    poke("back")
    assert not scene()["hidden"]
    print("remembered:", remembered())
    print("PASS: petted, fed, napped, woke, shooed and called back")
finally:
    desk.stop()
