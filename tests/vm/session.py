#!/usr/bin/env python3
"""Headless desktop test of the real login session: starting the compositor with
desktop/session.config is all it takes for the dock and the default cast to appear, and
if the characters' shell dies everything comes back by itself. Runs inside the VM."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs")
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                CHARACTEROS_SETTINGS="tests/vm/settings-scene.json",
                CHARACTEROS_MEMORY=str(out / "memory.db"))
(out / "config" / "characteros").mkdir(parents=True)
# The user's own choice of cast, as the settings would write it.
(out / "config" / "characteros" / "cast").write_text("# who lives here\ncharacters/fox\ncharacters/companion\n")
sock = f"{desk.runtime_dir}/characteros-stage.sock"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def pids(pattern):
    found = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split()
    return sorted(int(p) for p in found)


try:
    desk.start(session=True)
    ready = wait_for("the session to bring up its cast and dock",
                     lambda: (lambda s: s if s and len(s["cast"]) == 2 and s["dock"] else None)(scene()),
                     timeout=40)
    print("cast:", ready["cast"], "| dock:", [d[0] for d in ready["dock"]])
    assert ready["cast"] == ["fox", "companion"], "the cast file was not honoured"
    desk.screenshot(out / "1-session.png")

    shell, daemon = pids("shell/[p]uppet.py"), pids("python3 -m [c]hard")
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    wait_for("everything to come back after the shell died",
             lambda: (lambda s: s and len(s["cast"]) == 2 and s["dock"]
                      and pids("shell/[p]uppet.py") != shell and pids("python3 -m [c]hard") != daemon)(scene()),
             timeout=40)
    print("shell and daemon restarted by themselves")
    print("PASS: one command starts the desktop, and it heals after a crash")
finally:
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
