#!/usr/bin/env python3
"""Lays a recording (desktop/record.py) out for reading: what happened, in order, and for
each note its moment, in pictures. Runs inside the VM (it needs ffmpeg).

  python3 vm/playback.py [recording folder, default the latest] [--film]

It writes, into the recording's review/ folder:
  timeline.txt        every note, every line a character said, every window, with the time
  note-01.jpg ...     for each note: six pictures of the screen leading up to it and just after
  story-01.jpg ...    the whole sitting, a picture every few seconds, twelve to a sheet
  film.mp4            (with --film) the sitting at four times the speed
"""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
args = [a for a in sys.argv[1:] if not a.startswith("--")]
folder = Path(args[0]) if args else Path((REPO / "recordings" / "latest").read_text().strip())
review = folder / "review"
review.mkdir(exist_ok=True)
frames = sorted((folder / "frames").glob("*.jpg"))
EVERY = 0.5


def rows(name):
    path = folder / name
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def clock(t):
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


def sheet(indices, where, columns=3, width=960):
    """Tile those frames into one picture, each stamped with its time."""
    indices = [min(max(0, i), len(frames) - 1) for i in indices]
    if not frames:
        return
    inputs, filters = [], []
    for n, i in enumerate(indices):
        inputs += ["-i", str(frames[i])]
        filters.append(f"[{n}:v]scale={width}:-1,drawtext=text='{clock(i * EVERY).replace(":", chr(92) + ":")}':x=12:y=12:fontsize=28:fontcolor=white:"
                       f"box=1:boxcolor=black@0.6:boxborderw=8[v{n}]")
    rows_ = -(-len(indices) // columns)
    filters.append("".join(f"[v{n}]" for n in range(len(indices))) + f"xstack=inputs={len(indices)}:layout=" + "|".join(
        f"{(n % columns) * width}_{(n // columns) * round(width * 9 / 16)}" for n in range(len(indices))) + "[out]" if len(indices) > 1
        else "[v0]copy[out]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(filters), "-map", "[out]",
                    "-frames:v", "1", "-update", "1", "-q:v", "4", str(where)], check=False)
    return rows_


events, notes, journal = rows("events.jsonl"), rows("notes.jsonl"), rows("journal.jsonl")
began = next((e.get("began") for e in events if e["kind"] == "start"), None)
timeline = [(e["t"], f"{e.get('who', ''):<10} {e['kind']:<7} {e['text']}") for e in events if e["kind"] not in ("frame",)]
timeline += [(n["t"], f"{'YOU':<10} NOTE {n['n']:<2} {n['text']}   (see review/note-{n['n']:02d}.jpg, and {n['picture']})") for n in notes]
for row in journal:   # what the system itself wrote down: presses, launches, what characters did with their hands
    if began and row.get("action") not in ("say", "anim", "emote", "walk_to", "hop", "remember", "think_result", "sound"):
        detail = json.dumps(row.get("args"), ensure_ascii=False)[:150] if row.get("action") != "think" else \
            "asked the AI: " + str(row["args"].get("sent_to_cloud", {}).get("instruction", ""))[:110]
        timeline.append((round(row["ts"] - began, 1), f"{row.get('character', ''):<10} did     {row.get('action')} {detail}"))
with (review / "timeline.txt").open("w") as f:
    f.write(f"Recording {folder.name}: {len(frames)} pictures, {clock(len(frames) * EVERY)} long, {len(notes)} note(s)\n\n")
    for t, line in sorted(timeline, key=lambda item: item[0]):
        f.write(f"{clock(max(0, t))}  {line}\n")
for n in notes:
    at = int(n["t"] / EVERY)
    sheet([at - 16, at - 10, at - 6, at - 3, at, at + 4], review / f"note-{n['n']:02d}.jpg")
step = max(4, len(frames) // 60 or 4)   # a picture every two seconds, fewer for a long sitting
picks = list(range(0, len(frames), step))
for page in range(0, len(picks), 12):
    sheet(picks[page:page + 12], review / f"story-{page // 12 + 1:02d}.jpg", columns=4, width=640)
if "--film" in sys.argv and frames:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "8", "-i", str(folder / "frames" / "%06d.jpg"),
                    "-c:v", "libopenh264", "-b:v", "1500k", "-pix_fmt", "yuv420p", str(review / "film.mp4")], check=False)
print(f"{folder}: {len(frames)} pictures, {len(notes)} note(s); laid out in {review}")
print((review / "timeline.txt").read_text()[:6000])
