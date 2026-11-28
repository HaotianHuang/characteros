#!/usr/bin/env python3
"""Act I, the body, on a real desktop: the Fox is as deep as the window it stands on.

  1. Up on a window, it is behind a window opened over it: hidden, and that window keeps the clicks.
  2. Its eyes go to a new window within a frame or two of the compositor saying so (no daemon:
     the shell's own reflexes), and the time is printed.
  3. After a beat it walks to the nearest edge and puts its head round.
  4. Dropped hard onto a window, the window dips under it and springs back to where it was.
  5. Carried over a window, it casts a shadow on it (in the pictures).

Only sway, the shell and terminals: no daemon, no browser. Safe beside live mode.
Pictures go to $CHARACTEROS_OUT (or a fresh folder in /tmp).
"""
import json
import os
import socket
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-depth-"))
desk = Desktop(out / "logs", key=False)
desk.env.update(CHARACTEROS_SHOW_PACE="1", CHARACTEROS_PORT="18999", XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"))
desk.start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()


def window(title):
    return next((w for w in sway.list_windows() if w.title == title), None)


def terminal(title, x, y, w, h):
    desk.spawn(title, ["foot", "--title", title, "sh", "-c", "sleep 600"])
    win = wait_for(title, lambda: window(title))

    def placed():   # (said again until it takes: a window just opened may still be being placed by sway, or sizing itself)
        now = window(title)
        if now and (now.x, now.w) == (x, w):
            return now
        sway._run(f"[con_id={win.id}] resize set {w} {h}")
        sway._run(f"[con_id={win.id}] move position {x} {y}")
        time.sleep(0.3)
        return None
    return wait_for(f"{title} placed", placed)


def first_new_window():
    """When sway announces the next new window (its own clock, for timing the reflex)."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(desk.env["SWAYSOCK"])
    ask = b'["window"]'
    s.sendall(b"i3-ipc" + struct.pack("=II", len(ask), 2) + ask)
    stream = s.makefile("rb")
    heard = {}

    def listen():
        while True:
            head = stream.read(14)
            if len(head) < 14:
                return
            length, kind = struct.unpack("=II", head[6:])
            body = json.loads(stream.read(length))
            if kind == 0x80000003 and body.get("change") == "new":
                heard["at"] = time.perf_counter()
                return
    threading.Thread(target=listen, daemon=True).start()
    return heard


try:
    back = terminal("back", 300, 260, 900, 380)
    desk.start_shell()

    def feed():   # (what the daemon's feed_world does: the windows, thirty times a second)
        world = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock")
        while True:
            try:
                world.world([{"id": w.id, "x": w.x, "y": w.y, "w": w.w, "h": w.h, "bar": w.bar} for w in sway.list_windows()])
            except Exception:
                return
            time.sleep(1 / 30)
    threading.Thread(target=feed, daemon=True).start()
    stage = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="fox")
    stage.body(json.loads((REPO / "characters" / "fox" / "pack.json").read_text())["body"] | {
        "sprites": str(REPO / "characters" / "fox" / "sprites")})
    stage._send(cmd="perch", window=back.id, inset=360)
    wait_for("the Fox up on the back window", lambda: stage.state()["on"] == back.id, timeout=15)
    time.sleep(1.5)
    stage._send(cmd="anim", name="idle")
    fox = stage.state()
    print("on the back window:", fox)
    desk.screenshot(out / "1-on-the-window.png")

    # 2 and 1: a window opened right over it.
    heard = first_new_window()
    time.sleep(0.3)
    desk.spawn("front", ["foot", "--title", "front", "sh", "-c", "sleep 600"])
    wait_for("sway to say so", lambda: heard.get("at"), timeout=10)
    wait_for("its eyes", lambda: stage.state()["looking"], timeout=3)
    # (Asking the shell is slow, as its answers wait their turn behind drawing: when the shell's own
    # reflex happened is in its log, on the same clock as sway's.)
    felt = wait_for("the shell's own note of it", lambda: [float(line.split(" at ")[1]) for line in
                    (out / "logs" / "shell.log").read_text().splitlines() if line.startswith("reflex: felt")
                    and float(line.split(" at ")[1]) >= heard["at"] - 0.05], timeout=3)
    print(f"its eyes went to the new window {1000 * max(0.0, min(felt) - heard['at']):.1f} ms after sway said it opened"
          " (drawn on the next frame)")
    assert min(felt) - heard["at"] < 0.05, "too slow to notice"
    front = wait_for("front", lambda: window("front"))
    sway._run(f"[con_id={front.id}] resize set 360 420")
    sway._run(f"[con_id={front.id}] move position {fox['x'] - 180} {fox['y'] - 200}")
    wait_for("the front window over it", lambda: stage.state()["behind"] > 0.85 or None, timeout=3)
    desk.screenshot(out / "2-behind.png")
    s = stage.state()
    print("covered over:", s)
    assert s["on"] == back.id

    # 3: it puts its head round the edge.
    wait_for("the peek", lambda: (lambda st: st if 0 < st["behind"] < 0.85 and not st.get("walking") else None)(stage.state()), timeout=8)
    time.sleep(0.6)
    s = stage.state()
    print("peeking:", s)
    desk.screenshot(out / "3-peeking.png")
    assert s["on"] == back.id and 0 < s["behind"] < 0.85, "not peeking round the edge"

    # 4: dropped hard onto the back window, which gives.
    sway._run(f"[con_id={front.id}] kill")
    wait_for("front gone", lambda: window("front") is None)
    before = window("back").y
    stage._send(cmd="place", x=back.x + 160, y=110)
    stage._send(cmd="throw", vx=0, vy=1500)
    lows = []
    deadline = time.time() + 1.2
    while time.time() < deadline:
        lows.append(window("back").y)
        time.sleep(0.01)
    after = wait_for("it to settle", lambda: (lambda y: y if y == before else None)(window("back").y), timeout=3)
    print(f"the window dipped {max(lows) - before} px and came back to {after - before:+d}")
    assert max(lows) > before, "the window did not give"

    # 5: carried over it: a shadow (look at the picture).
    stage._send(cmd="place", x=back.x + 500, y=back.y + 200)
    time.sleep(0.05)
    desk.screenshot(out / "4-in-the-air.png")
    print(f"PASS: behind, noticed, peeked, landed. Pictures in {out}")
finally:
    desk.stop()
