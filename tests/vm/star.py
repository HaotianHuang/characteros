#!/usr/bin/env python3
"""The Fox's night, in the real session: a shooting star over the bare sky, its dreams, its fire:

  1. With a window open high on the screen, one goes over: across bare sky only, never over the window.
  2. The Fox, awake on the ground, watches it go (its eyes on it, and on where it went a moment longer).
  3. The daemon keeps it: a row in the journal, and a line on the grown-up's start page for the morning.
  4. Asleep, the Fox dreams of what was read today: a word from the notebook, in a bubble.
  5. The fire burnt down to embers: the Fox, awake, goes and stokes it.
  6. A petal drifts down past the window to the floor beside the Fox, which turns to look at it.
  7. Asleep, it gets up for the sunrise, sits watching the sun, and curls up again; the start page and notebook have it.
  8. Asleep across the room at night, it gets up, pads over to the fire and curls up there, facing it.
  9. Awake, it sits and looks up at the moon; the night's first look is kept in the notebook.

No AI. Safe beside live mode: ports and folders of its own."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 17318

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-star-"))
out.mkdir(parents=True, exist_ok=True)
desk = Desktop(out / "logs", key=False)
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999], "glance_minutes": [900, 901]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_NO_POWEROFF="1", CHARACTEROS_THREADS_AFTER="9999")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
state = out / "state" / "characteros"
state.mkdir(parents=True, exist_ok=True)
Memory(state / "memory.db", "fox").remember("met")
(state / "notebook.jsonl").write_text(json.dumps({"ts": time.time() - 600, "kind": "read", "text": "The Library of Babel",
                                                  "url": "https://example.org/babel"}) + "\n")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
notes = out / "notes.txt"
notes.write_text("A window high on the screen.\n")


def fox():
    try:
        return SocketStage(sock, who="fox").state()
    except (OSError, RuntimeError):
        return {}


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def sway(command):
    subprocess.run(["swaymsg", "-s", desk.env["SWAYSOCK"], "-q", command], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s.get("cast") == ["fox"])(SocketStage(sock)._send(cmd="scene")), timeout=40)
    wait_for("the greeting to pass", lambda: not fox().get("saying"), timeout=60)
    desk.spawn("mousepad", ["mousepad", str(notes)])
    win = wait_for("a window", lambda: next((w for w in windows() if "notes" in w.title), None), timeout=30)
    sway(f"[con_id={win.id}] floating enable, resize set 360 240, move position 520 40")
    desk.run(["sleep", "1.5"])
    wait_for("the Fox on the ground, still", lambda: (lambda st: st if st.get("on") == "ground" and not st.get("walking") else None)(fox()),
             timeout=20)
    SocketStage(sock)._send(cmd="anim", who="fox", name="idle")
    win = next(w for w in windows() if w.id == win.id)

    # 1. One goes over.
    went = SocketStage(sock)._send(cmd="meteor")["meteor"]
    assert went, "a shooting star, with bare sky to go over"
    (x0, y0), (x1, y1) = went["from"], went["to"]
    print(f"1. a shooting star from {x0}, {y0} to {x1}, {y1}; the window at {win.x}, {win.y}, {win.w} by {win.h}")
    for i in range(17):
        x, y = x0 + (x1 - x0) * i / 16, y0 + (y1 - y0) * i / 16
        assert not (win.x <= x <= win.x + win.w and win.y - 30 <= y <= win.y + win.h), (x, y, "over the window")
    time.sleep(0.15)
    desk.screenshot(out / "1-star.png")

    # 2. The Fox watches it go.
    s = fox()
    print(f"2. the Fox {'watching' if s.get('looking') else 'not watching'}; it saw it: {went['seen']}")
    assert went["seen"] == ["fox"] and s.get("looking"), (went, s)
    time.sleep(1.5)
    assert fox().get("looking"), "and where it went, a moment longer"
    time.sleep(3.5)
    assert not fox().get("looking"), "then back to its own business"
    desk.screenshot(out / "2-after.png")

    # 3. Kept for the morning.
    row = wait_for("the journal", lambda: next((json.loads(line) for line in (state / "journal.jsonl").read_text().splitlines()
                                                 if '"shooting_star"' in line), None), timeout=10)
    page = (state / "start.html").read_text()
    line = page.split("<p class='night'>", 1)[1].split("</p>", 1)[0] if "<p class='night'>" in page else ""
    print(f"3. journal: {row['args']}; start page: {line!r}")
    assert row["args"]["seen"] and "The Fox watched it go." in line

    # 4. Asleep, it dreams.
    SocketStage(sock)._send(cmd="anim", who="fox", name="sleep")
    time.sleep(1)
    SocketStage(sock)._send(cmd="dreams", now=True)
    dreamt = wait_for("a dream", lambda: fox().get("dreaming"), timeout=5)
    time.sleep(1.5)
    desk.screenshot(out / "4-dream.png")
    assert dreamt == "Babel", dreamt
    line = wait_for("the dream on the start page", lambda: (lambda p: p if "dreamt of Babel" in p else None)(
        (state / "start.html").read_text()), timeout=10).split("<p class='night'>", 1)[1].split("</p>", 1)[0]
    print(f"4. asleep, it dreams of {dreamt!r}; the start page: {line!r}")
    entry = wait_for("the night in the notebook", lambda: next((r for r in map(json.loads, (state / "notebook.jsonl").read_text().splitlines())
                                                                 if r["kind"] == "night" and r.get("dreamt")), None), timeout=10)
    print(f"   and in the notebook: {entry['text']!r}, dreamt {entry['dreamt']}")
    assert entry["dreamt"] == ["Babel"] and "the Fox watched it go" in entry["text"], entry

    # 5. Embers: it sees to the fire.
    SocketStage(sock)._send(cmd="anim", who="fox", name="idle")
    time.sleep(0.5)
    low = SocketStage(sock)._send(cmd="fire", fuel=0)["fuel"]
    wait_for("the fire stoked", lambda: SocketStage(sock)._send(cmd="fire")["fuel"] > 0.9, timeout=25)
    s = fox()
    print(f"5. the fire down to {low}: stoked by the Fox, now beside it at x {s['x']}")
    desk.screenshot(out / "5-stoked.png")

    # 6. A petal drifts down past the window to the floor, beside the Fox, which turns to look at it.
    SocketStage(sock)._send(cmd="anim", who="fox", name="idle")
    time.sleep(4)   # (done watching the fire)
    s = fox()
    side = 40 if s["x"] + 40 < 1200 else -40   # (wind and rocking carry it 100 px at most)
    fell = SocketStage(sock)._send(cmd="drift", kind="petal", x=s["x"] + side)["drift"]
    assert fell and fell["kind"] == "petal", fell
    time.sleep(6)
    desk.screenshot(out / "6-petal.png")
    landed = wait_for("the petal on the floor", lambda: (lambda d: d if d and d["landed"] else None)(
        SocketStage(sock)._send(cmd="drift", look=True)["drift"]), timeout=60)
    time.sleep(0.4)
    s = fox()
    print(f"6. a petal fell to {landed['at']}; the Fox at x {s['x']}, {'looking at it' if s.get('looking') else 'not looking'}"
          f" ({landed['looked'] or 'unnoticed'})")
    desk.screenshot(out / "6-landed.png")
    assert landed["at"][1] > 640 and landed["looked"] == "fox" and s.get("looking"), (landed, s)

    # 7. Up for the sunrise: asleep, it gets up, sits facing the low sun a while, and curls up again; kept for the morning.
    SocketStage(sock)._send(cmd="anim", who="fox", name="sleep")
    time.sleep(1)
    assert SocketStage(sock)._send(cmd="sunrise")["sunrise"], "up for the sunrise"
    wait_for("the Fox up and watching", lambda: fox().get("sunrise") == "watch", timeout=6)
    time.sleep(1)
    s = fox()
    desk.screenshot(out / "7-sunrise.png")
    assert s["anim"] == "sit" and s.get("looking"), s
    line = wait_for("the sunrise on the start page", lambda: (lambda p: p if "got up to watch the sun rise" in p else None)(
        (state / "start.html").read_text()), timeout=10).split("<p class='night'>", 1)[1].split("</p>", 1)[0]
    entry = wait_for("the sunrise in the notebook", lambda: next((r for r in map(json.loads, (state / "notebook.jsonl").read_text().splitlines())
                                                                   if r["kind"] == "night" and "sun rise" in r["text"]), None), timeout=10)
    print(f"7. up for the sunrise, sitting and looking; the start page: {line!r}; the notebook: {entry['text']!r}")
    wait_for("back to sleep", lambda: fox().get("anim") == "sleep", timeout=35)
    print("   and back to sleep")

    # 8. Asleep across the room at night: it gets up, pads over and curls up by the fire, facing the warmth.
    SocketStage(sock)._send(cmd="anim", who="fox", name="idle")
    SocketStage(sock, who="fox").walk_to(700)
    wait_for("across the room", lambda: (lambda st: st if abs(st.get("x", 0) - 700) < 30 and not st.get("walking") else None)(fox()),
             timeout=30)
    SocketStage(sock)._send(cmd="anim", who="fox", name="sleep")
    time.sleep(1)
    hearth = SocketStage(sock)._send(cmd="scene")["hearth"]
    went = SocketStage(sock)._send(cmd="fire", bed=True)
    assert went.get("bed"), went
    s = wait_for("asleep by the fire", lambda: (lambda st: st if st.get("anim") == "sleep" and abs(st["x"] - hearth[0]) < 120 else None)(
        fox()), timeout=40)
    desk.screenshot(out / "8-by-the-fire.png")
    print(f"8. asleep at x 700, it went to the fire at {hearth[0]} and curled up at x {s['x']}")

    # 9. Awake, it sits and looks up at the moon: the night's first look, in the notebook.
    SocketStage(sock)._send(cmd="anim", who="fox", name="idle")
    time.sleep(1.5)
    assert SocketStage(sock)._send(cmd="gaze")["gaze"], "it looked up at the moon"
    s = fox()
    assert s["anim"] == "sit" and s.get("looking"), s
    entry = wait_for("the moon in the notebook", lambda: next((r for r in map(json.loads, (state / "notebook.jsonl").read_text().splitlines())
                                                               if r["kind"] == "night" and "looking up at the moon" in r["text"]), None), timeout=10)
    desk.screenshot(out / "9-moon.png")
    print(f"9. it sat and looked up at the moon; the notebook: {entry['text']!r}")
    print("PASS: a shooting star went over bare sky, not over the window; the Fox watched it go, and where it went; "
          "the journal and the morning's start page have it; asleep, it dreamt of what was read today; awake, it stoked the fire; "
          "a petal drifted down to the floor beside it and it turned to look; it got up for the sunrise, kept for the morning; "
          "asleep across the room, it went and curled up by the fire; and its look at the moon was kept")
    ok = True
finally:
    subprocess.run(["pkill", "-f", f"mousepad {notes}"])
    desk.stop()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
