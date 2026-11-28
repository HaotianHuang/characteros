#!/usr/bin/env python3
"""Records a sitting at the desktop, to show someone what you mean.

While it runs it keeps, in one folder: a picture of the screen (pointer and all) twice a
second; everything the characters say; which window is in front; and the notes you leave
with the note button ("this should have asked first"). The daemon starts and stops it
(the record button on the dock, where a recordings folder is set up); vm/playback.py lays
a recording out for reading afterwards.

  desktop/record.py <folder>      records into it until told to stop (SIGTERM), or 30 minutes
"""
import json
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402

out = Path(sys.argv[1])
(out / "frames").mkdir(parents=True, exist_ok=True)
EVERY = 0.5          # seconds between pictures
LONGEST = 30 * 60    # nobody means to record for longer than this
began = time.time()
going = [True]
signal.signal(signal.SIGTERM, lambda *_: going.__setitem__(0, False))
signal.signal(signal.SIGINT, lambda *_: going.__setitem__(0, False))
events = (out / "events.jsonl").open("a")


def log(kind, text, **more):
    events.write(json.dumps(dict(t=round(time.time() - began, 1), kind=kind, text=text, **more), ensure_ascii=False) + "\n")
    events.flush()


def scene():
    try:
        return SocketStage()._send(cmd="scene")
    except Exception:
        return None


log("start", time.strftime("%A %-d %B %Y, %H:%M"), began=began)
saying, front_was, cast_was, mode_was, n = {}, None, None, None, 0
sway = None
while going[0] and time.time() - began < LONGEST:
    tick = time.monotonic()
    if n % 20 == 0:   # (their screen only: a character's room, when it has one, is a second screen far off)
        try:
            screens = json.loads(subprocess.run(["swaymsg", "-t", "get_outputs"], capture_output=True, text=True, timeout=3).stdout)
            only = ["-o", min(screens, key=lambda o: (o["rect"]["x"], o["rect"]["y"]))["name"]] if len(screens) > 1 else []
        except (ValueError, KeyError, OSError, subprocess.SubprocessError):
            only = []
    try:   # the screen, at half size, with the pointer in it
        subprocess.run(["grim", "-c", *only, "-s", "0.5", "-t", "jpeg", "-q", "70", str(out / "frames" / f"{n:06d}.jpg")],
                       timeout=5, capture_output=True)
        log("frame", f"{n:06d}.jpg") if n % 20 == 0 else None
        n += 1
    except Exception:
        pass
    s = scene()
    if s:
        cast = s.get("cast") or []
        if cast != cast_was:
            cast_was = cast
            log("stage", "on screen: " + (", ".join(cast) or "nobody"))
        for who in cast:
            try:
                st = SocketStage(who=who).state()
            except Exception:
                continue
            line = st.get("saying")
            if line and saying.get(who) != line:
                log("says", line, who=who, at=[st.get("x"), st.get("y")])
            saying[who] = line
        mode = "asleep" if s.get("night") else "settings" if s.get("panel") else "asking: " + s["asking"]["text"] if s.get("asking") else \
            "typing to " + str(s["typing"]) if s.get("typing") else ""
        if mode != mode_was:
            mode_was = mode
            if mode:
                log("screen", mode)
        goal = (s.get("goal") or {}).get("text")
        if goal and saying.get("@goal") != goal:
            log("goal", goal)
        saying["@goal"] = goal
    try:
        sway = sway or SwayBackend()
        front = next((w for w in sway.list_windows() if w.focused), None)
        now_front = (front.app_id, front.title[:90]) if front else None
        if now_front != front_was:
            front_was = now_front
            log("window", f"{now_front[0]}: {now_front[1]}" if now_front else "no window in front")
    except Exception:
        sway = None
    time.sleep(max(0.05, EVERY - (time.monotonic() - tick)))
log("stop", f"{n} pictures, {int(time.time() - began)} seconds")
