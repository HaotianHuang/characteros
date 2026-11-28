#!/usr/bin/env python3
"""Developer helper (run inside the VM): talk to the Fox on the live desktop and watch it.

  python3 bridge/livefox.py say "where's the search box?"   say something to the Fox
  python3 bridge/livefox.py shot out.png                    a screenshot of the live screen
  python3 bridge/livefox.py journal [n]                     the last n journal lines
  python3 bridge/livefox.py open <url>                      open a page in the live browser
"""
import glob
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from chard.stage import SocketStage  # noqa: E402


def live_runtime():
    socks = sorted(glob.glob("/tmp/characteros-*/characteros-stage.sock"), key=os.path.getmtime)
    if not socks:
        sys.exit("no live desktop")
    return os.path.dirname(socks[-1])


run = live_runtime()
env = dict(os.environ, XDG_RUNTIME_DIR=run, WAYLAND_DISPLAY=next(
    (Path(p).name for p in glob.glob(f"{run}/wayland-*") if not p.endswith(".lock")), "wayland-1"))
what = sys.argv[1] if len(sys.argv) > 1 else ""
if what == "say":
    print(SocketStage(f"{run}/characteros-stage.sock", who="fox")._send(cmd="said", text=" ".join(sys.argv[2:])))
elif what == "shot":
    outs = json.loads(subprocess.run(["swaymsg", "-t", "get_outputs", "-r"], env=dict(env, SWAYSOCK=glob.glob(f"{run}/sway-ipc.*")[0]),
                                     capture_output=True, text=True).stdout or "[]")
    only = ["-o", sorted(outs, key=lambda o: o["rect"]["x"])[0]["name"]] if len(outs) > 1 else []
    subprocess.run(["grim", *only, sys.argv[2]], env=env, check=True)
elif what == "journal":
    files = sorted(glob.glob("/tmp/characteros-live-state/characteros/journal*.jsonl") +
                   glob.glob(os.path.expanduser("~/.local/state/characteros/journal*.jsonl")), key=os.path.getmtime)
    lines = Path(files[-1]).read_text().splitlines()[-int(sys.argv[2] if len(sys.argv) > 2 else 20):]
    for line in lines:
        print(line[:400])
elif what == "open":
    subprocess.Popen([str(REPO / "desktop" / "open-site.sh"), sys.argv[2]], env=env, start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
