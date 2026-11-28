#!/usr/bin/env python3
"""Audit 60fps unique frames, build Before->After sheet, and master 6 standalone CharacterOS micro-clips.

Run on macOS host with:
  mac/.venv/bin/python3 trailer/clips_assemble.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from trailer.audio import (  # noqa: E402
    SR,
    _rhodes_note,
    add_mono,
    foley_chime,
    foley_crackle,
    foley_key,
    foley_slam,
    foley_slide,
    foley_typing_burst,
    fox_blips,
    fox_sfx,
    write_wav,
)

RAW_DIR = REPO / "trailer" / "raw_clips"
OV_DIR = REPO / "trailer" / "cards_clips"
OUT_DIR = REPO / "trailer" / "clips_out"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"

CLIPS = [
    "01_burn_to_forget",
    "02_margin_notes",
    "03_undo_the_world",
    "04_fox_own_browser",
    "05_two_cursors",
    "06_window_physics",
]


def probe_clip(path: Path) -> dict:
    data = json.loads(subprocess.check_output([
        FFPROBE, "-v", "error", "-select_streams", "v:0", "-count_packets",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,nb_read_packets:format=duration",
        "-of", "json", str(path),
    ], text=True))
    st = data["streams"][0]
    return {
        "width": int(st["width"]),
        "height": int(st["height"]),
        "r_fps": st["r_frame_rate"],
        "avg_fps": st["avg_frame_rate"],
        "nb_frames": int(st.get("nb_read_packets", 0)),
        "raw_dur": float(data["format"]["duration"]),
    }


def render_clip_audio(name: str, dur: float, marks: dict, t0: float, out_wav: Path):
    """Cozy light Rhodes chord bed + frame-locked Fox voice & desktop foley."""
    n = int(round(dur * SR))
    buf = np.zeros((n, 2), dtype=np.float64)

    # Gentle warm Fmaj9 -> Cmaj9 pad so clips feel alive without drowning foley
    for chord_t, notes in ((0.05, [53, 57, 60, 64, 67]), (dur * 0.50, [48, 52, 55, 59, 62])):
        if chord_t < dur - 0.4:
            for idx, m in enumerate(notes):
                pan = -0.35 + 0.70 * (idx / (len(notes) - 1))
                add_mono(buf, _rhodes_note(m, min(4.2, dur - chord_t), 0.058), chord_t + idx * 0.014, pan)

    def m_at(k: str, fallback: float) -> float:
        return max(0.0, float(marks.get(k, t0 + fallback)) - t0)

    if name == "01_burn_to_forget":
        add_mono(buf, foley_key(seed=1, pitch=1.3, gain=0.42), m_at("click", 1.2), 0.35)
        add_mono(buf, foley_slide(0.55, 0.45), m_at("burn_fly", 1.4), 0.25)
        add_mono(buf, foley_crackle(2.4, 0.40), m_at("burn_fly", 1.5) + 0.25, 0.40)
        add_mono(buf, foley_chime(880.0, 0.25), m_at("burned", 2.8), 0.20)
    elif name == "02_margin_notes":
        add_mono(buf, fox_sfx("notice", 0.75), m_at("ask_note", 0.5) + 0.2, 0.25)
        add_mono(buf, foley_typing_burst(12, 0.9, seed=2, pitch=1.15, gain=0.22), m_at("note_drawn", 2.0) - 0.4, 0.20)
        add_mono(buf, foley_chime(880.0, 0.30), m_at("note_drawn", 2.0), 0.20)
        add_mono(buf, fox_sfx("hop", 0.78), m_at("paw_drawn", 4.5), 0.25)
    elif name == "03_undo_the_world":
        add_mono(buf, foley_typing_burst(14, 1.1, seed=3, pitch=1.1, gain=0.24), m_at("ask_edit", 0.5) + 0.3, 0.15)
        add_mono(buf, foley_chime(783.99, 0.30), m_at("card_shown", 2.5), 0.0)
        add_mono(buf, foley_key(seed=4, pitch=1.3, gain=0.45), m_at("put_back", 4.5), 0.0)
        add_mono(buf, fox_sfx("bounce", 0.72), m_at("put_back", 4.5) + 0.08, 0.0)
        add_mono(buf, foley_key(seed=5, pitch=1.4, gain=0.45), m_at("redo", 6.2), 0.0)
        add_mono(buf, foley_chime(1046.5, 0.30), m_at("redo", 6.2) + 0.06, 0.0)
    elif name == "04_fox_own_browser":
        add_mono(buf, fox_sfx("notice", 0.72), 0.15, 0.30)
        add_mono(buf, foley_slide(0.45, 0.30), 0.20, 0.35)
        add_mono(buf, foley_typing_burst(12, 1.6, seed=6, pitch=1.05, gain=0.18), 1.4, 0.30)
        add_mono(buf, foley_chime(880.0, 0.32), m_at("done", dur - 2.2), 0.20)
        add_mono(buf, fox_blips("Keep it warm", 0.45), m_at("done", dur - 2.2) + 0.15, 0.20)
    elif name == "05_two_cursors":
        t_b = m_at("both_typing", 1.0)
        add_mono(buf, foley_typing_burst(28, 2.8, seed=7, pitch=0.95, gain=0.28), t_b, -0.45)
        add_mono(buf, foley_typing_burst(28, 2.8, seed=8, pitch=1.22, gain=0.26), t_b + 0.12, 0.45)
        add_mono(buf, foley_chime(987.77, 0.28), m_at("done", dur - 1.4), 0.0)
    elif name == "06_window_physics":
        add_mono(buf, foley_slide(0.85, 0.34), m_at("ride_start", 0.45), 0.0)
        add_mono(buf, foley_slam(0.85), m_at("yank", 3.4), -0.15)
        add_mono(buf, fox_sfx("thrown", 0.88), m_at("yank", 3.4) + 0.05, 0.10)
        add_mono(buf, fox_sfx("bounce", 0.75), m_at("huff", 4.1) - 0.15, 0.10)

    # Clean fade-in/out
    fi = min(n, int(SR * 0.15))
    fo = min(n, int(SR * 0.55))
    buf[:fi] *= np.linspace(0.0, 1.0, fi)[:, None]
    buf[-fo:] *= np.linspace(1.0, 0.0, fo)[:, None]
    write_wav(out_wav, buf)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pairs_dir = OUT_DIR / "pairs"
    pairs_dir.mkdir(parents=True, exist_ok=True)

    print(f"{'CLIP':<22} {'WALL':>6} {'RAW':>6} {'RATIO':>6} {'EFF_FPS':>7} {'OUT_DUR':>8} {'STATUS'}")
    print("-" * 72)

    pair_inputs = []
    for name in CLIPS:
        mkv = RAW_DIR / f"{name}.mkv"
        meta = json.loads((RAW_DIR / f"{name}.meta.json").read_text())
        info = probe_clip(mkv)
        wall = float(meta["duration_wall"])
        raw = info["raw_dur"]
        ratio = wall / raw if raw > 0 else 99.0
        eff = info["nb_frames"] / wall if wall > 0 else 0.0
        marks = meta.get("marks", {})

        # Smart trim: cap long waits cleanly (e.g. den research browser can take ~12-18s; keep the crispest 8.5-10s!)
        t0 = 0.0
        dur = raw
        if name == "04_fox_own_browser" and raw > 10.5:
            # Show the browser working & annotating right through the finish summary
            done_t = float(marks.get("done", raw - 2.4))
            t0 = max(0.0, done_t - 6.8)
            dur = min(raw - t0, 9.2)
        elif name == "02_margin_notes" and raw > 10.5:
            t0 = max(0.0, float(marks.get("note_drawn", 2.0)) - 1.5)
            dur = min(raw - t0, 9.5)
        elif name == "03_undo_the_world" and raw > 11.5:
            t0 = max(0.0, float(marks.get("edited", 2.0)) - 1.6)
            dur = min(raw - t0, 10.5)
        elif name == "05_two_cursors" and raw > 10.0:
            t0 = max(0.0, float(marks.get("both_typing", 1.2)) - 0.9)
            dur = min(raw - t0, 8.8)

        n_frames = int(round(dur * 60))
        dur_exact = n_frames / 60.0
        wav = OUT_DIR / f"{name}.wav"
        render_clip_audio(name, dur_exact, marks, t0, wav)

        ov = OV_DIR / f"ov_{name}.png"
        mp4 = OUT_DIR / f"{name}.mp4"
        fc = (
            f"[0:v]scale=1920:1080:flags=lanczos,setsar=1[bg];"
            f"[1:v]format=rgba,fade=t=in:st=0.05:d=0.18:alpha=1[ov];"
            f"[bg][ov]overlay=0:0:shortest=1,fade=t=out:st={dur_exact - 0.35:.3f}:d=0.35,format=yuv420p[v]"
        )
        subprocess.run([
            FFMPEG, "-y", "-v", "error",
            "-ss", f"{t0:.3f}", "-i", str(mkv),
            "-framerate", "60", "-loop", "1", "-i", str(ov),
            "-i", str(wav),
            "-filter_complex", fc,
            "-map", "[v]", "-map", "2:a:0",
            "-frames:v", str(n_frames), "-r", "60",
            "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", "16",
            "-pix_fmt", "yuv420p",
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=9",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", "-shortest",
            str(mp4),
        ], check=True)

        # Before -> After frame pair from the FINAL composited MP4 at 360px width
        t_b = min(0.55, dur_exact * 0.15)
        t_a = max(t_b + 0.5, dur_exact - 0.75)
        pair_png = pairs_dir / f"{name}.png"
        subprocess.run([
            FFMPEG, "-y", "-v", "error",
            "-ss", f"{t_b:.3f}", "-i", str(mp4),
            "-ss", f"{t_a:.3f}", "-i", str(mp4),
            "-filter_complex",
            "[0:v]scale=360:202:flags=lanczos,pad=364:206:2:2:color=#222733[a];"
            "[1:v]scale=360:202:flags=lanczos,pad=364:206:2:2:color=#ee7c34[b];"
            "[a][b]hstack=inputs=2",
            "-frames:v", "1", str(pair_png),
        ], check=True)
        pair_inputs += ["-i", str(pair_png)]

        status = "PASS" if ratio <= 1.05 else "WARN"
        print(f"{name:<22} {wall:6.2f} {raw:6.2f} {ratio:6.3f} {eff:7.1f} {dur_exact:7.2f}s  {status}")

    # Stack 6 Before->After pairs into a 2x3 clarity grid (1456x618)
    sheet = OUT_DIR / "clips_before_after_360.png"
    subprocess.run([
        FFMPEG, "-y", "-v", "error", *pair_inputs,
        "-filter_complex",
        "[0:v][3:v]hstack=inputs=2[r0];"
        "[1:v][4:v]hstack=inputs=2[r1];"
        "[2:v][5:v]hstack=inputs=2[r2];"
        "[r0][r1][r2]vstack=inputs=3[out]",
        "-map", "[out]", str(sheet),
    ], check=True)
    print(f"\nWrote clarity sheet: {sheet}")


if __name__ == "__main__":
    main()
