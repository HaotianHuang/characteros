#!/usr/bin/env python3
"""Turns what vm/simulate.py kept into a film to watch: the screen every few seconds, played
fast, with a line along the bottom saying who is at the computer and what they just did.
Runs inside the VM (it needs ffmpeg).

  python3 vm/timelapse.py [the simulation's folder] [frames a second, default 6]
"""
import json
import subprocess
import sys
from pathlib import Path

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/characteros-sim")
FPS = int(sys.argv[2]) if len(sys.argv) > 2 else 6
EVERY = 4.0   # seconds of the hour between one frame and the next (vm/simulate.py)

rows = [json.loads(line) for line in (OUT / "events.jsonl").read_text().splitlines() if line.strip()]
shown = [r for r in rows if r["kind"] in ("does", "tells", "screen", "PROBLEM") or (r["kind"] == "stage" and "on screen" not in r["text"])]


def stamp(seconds):
    ms = int(round(seconds * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def line(r):
    clock = f"{int(r['t'] // 60):02d}:{int(r['t'] % 60):02d}"
    if r["kind"] == "tells":
        what = f"says to the {r.get('character', 'pets')}: “{r['text']}”"
    elif r["kind"] == "screen":
        what = "the screen " + r["text"]
    elif r["kind"] == "PROBLEM":
        what = "(did not work: " + r["text"][:70] + ")"
    else:
        what = r["text"]
    return f"{clock}  {r['who']}  {what}"[:110]


with (OUT / "captions.srt").open("w") as f:
    for n, r in enumerate(shown):
        start = r["t"] / EVERY / FPS
        end = shown[n + 1]["t"] / EVERY / FPS if n + 1 < len(shown) else start + 3
        end = max(start + 0.35, min(end, start + 6))
        f.write(f"{n + 1}\n{stamp(start)} --> {stamp(end)}\n{line(r)}\n\n")

# (libass sizes and places these as if the picture were 384x288: 7 is small, and 6 is the top, in the middle)
style = "FontName=Inter,FontSize=7,PrimaryColour=&H00FFFFFF,BackColour=&HB0000000,BorderStyle=4,Outline=0.6,Shadow=0,Alignment=6,MarginV=4"
film = OUT / "timelapse.mp4"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(OUT / "frames" / "%05d.jpg"),
                "-vf", f"scale=1280:720,subtitles={OUT / 'captions.srt'}:force_style='{style}'",
                "-c:v", "libopenh264", "-b:v", "1800k", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(film)], check=True)
print(f"{film}: {film.stat().st_size // 1024} KB, {len(list((OUT / 'frames').glob('*.jpg'))) / FPS / 60:.1f} minutes")
