#!/usr/bin/env python3
"""Assemble CharacterOS Trailer v2 (60.00s, 100.0 BPM, true 60 fps, ZERO setpts stretching).

Run on macOS host with:
  mac/.venv/bin/python3 trailer/assemble_v2.py
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from trailer.audio import (  # noqa: E402
    BEAT,
    SR,
    _bass_note,
    _hat,
    _kick,
    _rhodes_note,
    _snare,
    add_mono,
    foley_chime,
    foley_crackle,
    foley_key,
    foley_slide,
    foley_typing_burst,
    fox_blips,
    fox_sfx,
    write_wav,
)

RAW_DIR = REPO / "trailer" / "raw_v2"
CARDS_DIR = REPO / "trailer" / "cards_v2"
OUT_DIR = REPO / "trailer" / "out"
SEG_DIR = OUT_DIR / "segs_v2"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"

# Exact 16-shot, 100-beat (60.000s @ 100.0 BPM, 36 frames/beat) timeline:
# (name, kind, beats, cue_pill, start_mode)
# start_mode:
#   ("fixed", sec)            -> start at exact sec in raw clip
#   ("mark", key, pre_sec)    -> start at max(0, marks[key] - pre_sec)
TIMELINE = [
    ("v2_01_hook_card",    "card", 5, False, ("fixed", 0.0)),
    ("v2_02_meet_fox",     "live", 5, True,  ("fixed", 0.0)),
    ("v2_03_browse_essay", "live", 7, True,  ("fixed", 0.0)),
    ("v2_04_browse_feed",  "live", 6, True,  ("fixed", 0.0)),
    ("v2_05_cowrite",      "live", 7, True,  ("fixed", 0.0)),
    ("v2_06_ring_source",  "live", 6, True,  ("mark", "impact", 0.40)),
    ("v2_07_card_context", "card", 4, False, ("fixed", 0.0)),
    ("v2_08_following",    "live", 7, True,  ("fixed", 0.0)),
    ("v2_09_memory_model", "live", 7, True,  ("fixed", 0.0)),
    ("v2_10_card_port",    "card", 4, False, ("fixed", 0.0)),
    ("v2_11_copy_click",   "live", 6, True,  ("fixed", 0.0)),
    ("v2_12_any_llm_web",  "live", 9, True,  ("fixed", 0.10)),
    ("v2_13_mcp_terminal", "live", 9, True,  ("fixed", 0.05)),
    ("v2_14_night_digest", "live", 7, True,  ("fixed", 0.0)),
    ("v2_15_dawn_stretch", "live", 2, True,  ("fixed", 0.0)),
    ("v2_16_endcard",      "end",  9, False, ("fixed", 0.0)),
]

assert sum(x[2] for x in TIMELINE) == 100, "Timeline must sum to exactly 100 beats (60.00s)"


def run(cmd: list[str]):
    subprocess.run(cmd, check=True)


def clip_duration(path: Path) -> float:
    out = subprocess.check_output(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        text=True,
    ).strip()
    return float(out)


def render_v2_audio(out_wav: Path, shot_starts: dict[str, float], shot_meta: dict[str, dict]):
    """Render 100-beat (60.00s) stereo soundtrack tailored to v2's exact 3-act beats + Fox stems + foley."""
    total_beats = 100
    total_s = total_beats * BEAT + 0.5
    buf = np.zeros((int(SR * total_s), 2), dtype=np.float64)

    chords = [
        (41, [53, 57, 60, 64, 67]),   # Fmaj9
        (40, [52, 55, 59, 62, 67]),   # Em7
        (38, [50, 53, 57, 60, 64]),   # Dm9
        (36, [48, 52, 55, 59, 62]),   # Cmaj9
    ]
    kick_wav = _kick(0.45)
    snare_wav = _snare(0.23)
    hat_c = _hat(0.062, False)
    hat_o = _hat(0.082, True)

    for b in range(total_beats):
        t = b * BEAT
        bar = b // 4
        beat_in_bar = b % 4
        root, notes = chords[bar % len(chords)]

        # v2 dynamic arc:
        # 0..4   Hook card: deep pulse + atmospheric chord
        # 5..35  Act I Workflow: warm upbeat groove
        # 36..39 Card "SILENTLY BUILDS YOUR CONTEXT": tight break
        # 40..53 Act II Inspectable Local Context: crisp groove
        # 54..57 Card "PORT IT TO ANY LLM": tension drop & build
        # 58..81 Act III Port to Any LLM (Copy + Multi-LLM + MCP): full bright climax
        # 82..88 Nightly Digestion: warm stripped Rhodes pad (no drums)
        # 89..90 Dawn Stretch: sunrise shimmer + gentle kick
        # 91..99 End Card: warm resolving chords + fade
        drums_on = (5 <= b <= 35) or (40 <= b <= 53) or (58 <= b <= 81)
        rhodes_on = True
        bass_on = (0 <= b <= 35) or (40 <= b <= 53) or (58 <= b <= 81) or (89 <= b <= 94)
        shimmer = (58 <= b <= 81) or (89 <= b <= 95)

        if bass_on:
            if b < 5:
                if b in (0, 2, 4):
                    add_mono(buf, _bass_note(root, 0.50, 0.34), t, 0.0)
            elif beat_in_bar == 0:
                add_mono(buf, _bass_note(root, 1.05, 0.31), t, -0.04)
            elif beat_in_bar == 2:
                add_mono(buf, _bass_note(root + 7, 0.55, 0.24), t, -0.04)
                add_mono(buf, _bass_note(root + 5, 0.45, 0.19), t + BEAT * 0.5, -0.04)

        if rhodes_on and (beat_in_bar == 0 or b in (5, 36, 54, 58, 82, 89, 91)):
            vel = 0.095 if (82 <= b <= 88) else 0.082
            if b >= 92:
                vel *= max(0.22, 1.0 - (b - 92) / 9.0)
            dur = BEAT * (3.9 if (82 <= b <= 88 or b >= 91) else 3.2)
            for idx, m in enumerate(notes):
                pan = -0.35 + 0.70 * (idx / max(1, len(notes) - 1))
                m_adj = m + (12 if shimmer and idx >= 3 else 0)
                add_mono(buf, _rhodes_note(m_adj, dur, vel), t + idx * 0.013, pan)
        elif rhodes_on and beat_in_bar == 2 and drums_on:
            for idx, m in enumerate(notes[1:4]):
                add_mono(buf, _rhodes_note(m, 0.45, 0.048), t + BEAT * 0.5 + idx * 0.01, 0.22)

        if drums_on:
            if beat_in_bar in (0, 2):
                add_mono(buf, kick_wav, t, 0.0)
            if beat_in_bar == 2 and (bar % 2 == 1):
                add_mono(buf, _kick(0.28), t + BEAT * 0.75, 0.0)
            if beat_in_bar in (1, 3):
                add_mono(buf, snare_wav, t, 0.05)
            add_mono(buf, hat_c, t, -0.18)
            add_mono(buf, hat_o if beat_in_bar == 3 else hat_c, t + BEAT * 0.52, -0.15)
        elif b in (0, 2, 4, 36, 54, 89):
            add_mono(buf, _kick(0.36 if b < 58 else 0.24), t, 0.0)
        elif b == 57:
            # 2-hit pickup into beat 58 climax
            add_mono(buf, _snare(0.18), t + BEAT * 0.5, 0.0)
            add_mono(buf, _snare(0.24), t + BEAT * 0.75, 0.0)

    # ---- Diegetic Fox Voice Stems + Tactile Desktop Foley ----
    def at_mark(name: str, mark: str, fallback: float = 0.2) -> float:
        base = shot_starts[name]
        meta = shot_meta.get(name, {})
        trim_s = meta.get("_trim_start", 0.0)
        m = meta.get("marks", {}).get(mark, trim_s + fallback)
        return base + max(0.0, m - trim_s)

    # 02 Meet Fox: playful hop + landing bounce
    add_mono(buf, fox_sfx("hop", 0.85), shot_starts["v2_02_meet_fox"] + 0.15, -0.25)
    add_mono(buf, fox_sfx("bounce", 0.80), at_mark("v2_02_meet_fox", "landed", 0.9), -0.10)

    # 03 Browse Essay: soft scroll ticks + silky window-drag whoosh
    add_mono(buf, foley_typing_burst(7, 0.8, seed=11, pitch=0.75, gain=0.18), shot_starts["v2_03_browse_essay"] + 0.10, -0.1)
    add_mono(buf, foley_slide(0.95, 0.34), at_mark("v2_03_browse_essay", "drag_start", 1.2), 0.10)

    # 04 Browse Feed: Fox perks up noticing @linus_b
    add_mono(buf, fox_sfx("notice", 0.82), at_mark("v2_04_browse_feed", "perk", 0.8), 0.30)

    # 05 Co-write: dual keyboard typing bursts + quiet Fox blips
    t5 = shot_starts["v2_05_cowrite"]
    add_mono(buf, foley_typing_burst(18, 2.2, seed=21, pitch=1.0, gain=0.28), t5 + 0.35, -0.30)
    add_mono(buf, foley_typing_burst(20, 2.4, seed=22, pitch=1.22, gain=0.22), t5 + 0.30, 0.30)
    add_mono(buf, fox_blips("Small tools win", 0.42), t5 + 0.55, 0.25)

    # 06 Ring Source: crisp notice + warm chime as ring draws
    t6_hit = at_mark("v2_06_ring_source", "impact", 0.4)
    add_mono(buf, fox_sfx("notice", 0.78), t6_hit, 0.10)
    add_mono(buf, foley_chime(880.0, 0.34), t6_hit + 0.05, 0.0)

    # 07 Card Context: subtle warm chime
    add_mono(buf, foley_chime(659.25, 0.24), shot_starts["v2_07_card_context"] + 0.05, 0.0)

    # 08 Following & 09 Memory Model: tactile ticks
    add_mono(buf, foley_chime(783.99, 0.24), shot_starts["v2_08_following"] + 0.12, 0.0)
    add_mono(buf, foley_typing_burst(10, 1.5, seed=31, pitch=0.72, gain=0.16), shot_starts["v2_09_memory_model"] + 0.75, 0.0)

    # 10 Card Port: punchy transition chime
    add_mono(buf, foley_chime(987.77, 0.28), shot_starts["v2_10_card_port"] + 0.05, 0.0)

    # 11 Copy Click: crisp mouse click + confirmation chime!
    t11_hit = at_mark("v2_11_copy_click", "impact", 0.9)
    add_mono(buf, foley_key(seed=44, pitch=1.35, gain=0.45), t11_hit, -0.10)
    add_mono(buf, foley_chime(1046.5, 0.38), t11_hit + 0.06, 0.0)

    # 12 Any LLM Web: crisp UI pops as context pastes & models switch (ChatGPT -> Gemini -> Local Llama)
    t12 = shot_starts["v2_12_any_llm_web"]
    add_mono(buf, foley_key(seed=51, pitch=1.1, gain=0.35), t12 + 0.30, 0.20)
    add_mono(buf, foley_chime(783.99, 0.25), t12 + 1.55, -0.15)
    add_mono(buf, foley_chime(880.0, 0.28), t12 + 3.55, 0.0)
    add_mono(buf, foley_chime(1046.5, 0.32), t12 + 4.45, 0.15)

    # 13 MCP Terminal: crisp typing + tool-call pings
    t13 = shot_starts["v2_13_mcp_terminal"]
    add_mono(buf, foley_typing_burst(24, 1.15, seed=61, pitch=1.08, gain=0.28), t13 + 0.25, -0.10)
    add_mono(buf, foley_chime(880.0, 0.28), t13 + 1.70, 0.15)
    add_mono(buf, foley_chime(1174.66, 0.28), t13 + 2.15, 0.20)

    # 14 Night Digest: cozy hearth crackle + warm Fox sigh/pet
    t14 = shot_starts["v2_14_night_digest"]
    add_mono(buf, foley_crackle(4.1, 0.28), t14 + 0.05, 0.0)
    add_mono(buf, fox_sfx("pet", 0.65), at_mark("v2_14_night_digest", "sleep", 2.5), 0.0)

    # 15 Dawn Stretch: bright sunrise chime + playful hop
    t15 = shot_starts["v2_15_dawn_stretch"]
    add_mono(buf, foley_chime(1046.5, 0.34), t15 + 0.05, 0.0)
    add_mono(buf, fox_sfx("hop", 0.72), t15 + 0.25, 0.0)

    # 16 End Card: joyful Fox chirp + CharacterOS blips
    t16 = shot_starts["v2_16_endcard"]
    add_mono(buf, fox_sfx("hop", 0.75), t16 + 2.90, 0.0)
    add_mono(buf, fox_blips("CharacterOS", 0.55), t16 + 0.65, 0.0)

    # Smooth fade-out on final 1.2s and exact 60.000s trim
    end_idx = int(round(total_beats * BEAT * SR))
    buf = buf[:end_idx]
    fade_n = int(SR * 1.2)
    buf[-fade_n:] *= np.linspace(1.0, 0.0, fade_n)[:, None]
    write_wav(out_wav, buf)
    return out_wav


def build_segments() -> tuple[list[Path], dict[str, float], dict[str, dict]]:
    SEG_DIR.mkdir(parents=True, exist_ok=True)
    segs: list[Path] = []
    shot_starts: dict[str, float] = {}
    shot_meta: dict[str, dict] = {}
    cur_beat = 0

    for idx, (name, kind, beats, has_cue, start_mode) in enumerate(TIMELINE):
        dur = beats * BEAT
        n_frames = beats * 36
        seg_out = SEG_DIR / f"{idx:02d}_{name}.mp4"
        shot_starts[name] = cur_beat * BEAT
        cur_beat += beats

        if kind == "card":
            png = CARDS_DIR / f"{name}.png"
            # Subtle 1.00 -> 1.03 push-in at true 60/1 fps with -framerate 60 BEFORE -loop 1!
            vf = (
                f"scale=1920:1080:flags=lanczos,setsar=1,"
                f"fade=t=in:st=0:d=0.14,format=yuv420p"
            )
            run([
                FFMPEG, "-y", "-v", "error",
                "-framerate", "60", "-loop", "1", "-i", str(png),
                "-vf", vf,
                "-frames:v", str(n_frames),
                "-r", "60", "-c:v", "libx264", "-preset", "fast", "-crf", "14",
                "-pix_fmt", "yuv420p", str(seg_out),
            ])
            shot_meta[name] = {"_trim_start": 0.0, "marks": {}}
        else:
            mkv = RAW_DIR / f"{name}.mkv"
            meta = json.loads((RAW_DIR / f"{name}.meta.json").read_text())
            raw_dur = clip_duration(mkv)
            marks = meta.get("marks", {})
            if start_mode[0] == "fixed":
                t0 = float(start_mode[1])
            else:
                _, key, pre = start_mode
                t0 = max(0.0, float(marks.get(key, pre)) - float(pre))
            # Never start so late that we starve frames
            if raw_dur - t0 < dur - 0.15:
                t0 = max(0.0, raw_dur - dur)
            meta["_trim_start"] = t0
            shot_meta[name] = meta

            # ZERO setpts stretching! Pure 1:1 native 60 fps frames!
            base_vf = (
                "scale=1920:1080:flags=lanczos,setsar=1,"
                "tpad=stop_mode=clone:stop_duration=2.0"
            )
            if kind == "end":
                ov = CARDS_DIR / "v2_endcard_overlay.png"
                fc = (
                    f"[0:v]{base_vf}[bg];"
                    f"[1:v]format=rgba,fade=t=in:st=0.55:d=0.45:alpha=1[ov];"
                    f"[bg][ov]overlay=0:0:shortest=1,"
                    f"fade=t=out:st={dur - 0.70:.3f}:d=0.70,format=yuv420p[v]"
                )
                run([
                    FFMPEG, "-y", "-v", "error",
                    "-ss", f"{t0:.3f}", "-i", str(mkv),
                    "-framerate", "60", "-loop", "1", "-i", str(ov),
                    "-filter_complex", fc, "-map", "[v]",
                    "-frames:v", str(n_frames),
                    "-r", "60", "-c:v", "libx264", "-preset", "fast", "-crf", "14",
                    "-pix_fmt", "yuv420p", str(seg_out),
                ])
            elif has_cue:
                pill = CARDS_DIR / f"cue_{name}.png"
                fc = (
                    f"[0:v]{base_vf}[bg];"
                    f"[1:v]format=rgba,fade=t=in:st=0.05:d=0.16:alpha=1[pill];"
                    f"[bg][pill]overlay=0:0:shortest=1,format=yuv420p[v]"
                )
                run([
                    FFMPEG, "-y", "-v", "error",
                    "-ss", f"{t0:.3f}", "-i", str(mkv),
                    "-framerate", "60", "-loop", "1", "-i", str(pill),
                    "-filter_complex", fc, "-map", "[v]",
                    "-frames:v", str(n_frames),
                    "-r", "60", "-c:v", "libx264", "-preset", "fast", "-crf", "14",
                    "-pix_fmt", "yuv420p", str(seg_out),
                ])
            else:
                run([
                    FFMPEG, "-y", "-v", "error",
                    "-ss", f"{t0:.3f}", "-i", str(mkv),
                    "-vf", base_vf + ",format=yuv420p",
                    "-frames:v", str(n_frames),
                    "-r", "60", "-c:v", "libx264", "-preset", "fast", "-crf", "14",
                    "-pix_fmt", "yuv420p", str(seg_out),
                ])
        print(f"  seg {idx+1:02d}/16 {name:<22} {beats}b ({dur:.2f}s, {n_frames}f)", flush=True)
        segs.append(seg_out)
    return segs, shot_starts, shot_meta


def make_contact_sheets(segs: list[Path]):
    stills = OUT_DIR / "stills_v2"
    stills.mkdir(parents=True, exist_ok=True)
    inputs = []
    for i, seg in enumerate(segs):
        dur = clip_duration(seg)
        t_pick = min(max(0.25, dur * 0.62), max(0.1, dur - 0.35))
        jpg = stills / f"{i:02d}.png"
        run([
            FFMPEG, "-y", "-v", "error", "-ss", f"{t_pick:.3f}", "-i", str(seg),
            "-frames:v", "1", "-vf", "scale=360:202:flags=lanczos", str(jpg),
        ])
        inputs += ["-i", str(jpg)]

    # 4x4 grid (1440x808) crisp mobile sheet + 2.2px grayscale blur silhouette sheet
    fparts = []
    rows = []
    for r in range(4):
        idx_s = "".join(f"[{r*4+c}:v]" for c in range(4))
        fparts.append(f"{idx_s}hstack=inputs=4[r{r}]")
        rows.append(f"[r{r}]")
    fparts.append("".join(rows) + "vstack=inputs=4[grid]")

    mobile_sheet = OUT_DIR / "v2_mobile_360.png"
    run([FFMPEG, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(fparts), "-map", "[grid]", str(mobile_sheet)])

    blur_sheet = OUT_DIR / "v2_silhouette_blur.png"
    run([
        FFMPEG, "-y", "-v", "error", "-i", str(mobile_sheet),
        "-vf", "format=gray,gblur=sigma=2.2", str(blur_sheet),
    ])
    print(f"Wrote {mobile_sheet} and {blur_sheet}", flush=True)


def verify_master(mp4: Path):
    info = json.loads(subprocess.check_output([
        FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4),
    ], text=True))
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    as_ = next(s for s in info["streams"] if s["codec_type"] == "audio")
    print("\n=== FINAL MASTER FFPROBE ===")
    print(f"  File:       {mp4}")
    print(f"  Video:      {vs['width']}x{vs['height']} {vs['codec_name']} {vs['pix_fmt']} r_fps={vs['r_frame_rate']} avg_fps={vs['avg_frame_rate']} frames={vs['nb_frames']}")
    print(f"  Audio:      {as_['codec_name']} {as_['sample_rate']}Hz ch={as_['channels']}")
    print(f"  Duration:   {float(info['format']['duration']):.6f}s  Size: {int(info['format']['size'])/1e6:.2f} MB")

    eb = subprocess.run(
        [FFMPEG, "-i", str(mp4), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True,
    ).stderr
    summary = [l.strip() for l in eb.splitlines() if any(k in l for k in ("I:", "LRA:", "Peak:"))][-4:]
    print("=== LOUDNESS (ebur128) ===")
    for l in summary:
        print(" ", l)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("1/4 Building 16 native-60fps segments (ZERO setpts stretching)...", flush=True)
    segs, shot_starts, shot_meta = build_segments()

    print("2/4 Rendering synced 100.0 BPM stereo soundtrack + Fox stems + foley...", flush=True)
    wav = OUT_DIR / "v2_mix.wav"
    render_v2_audio(wav, shot_starts, shot_meta)

    print("3/4 Concatenating video + mastering audio (-14 LUFS)...", flush=True)
    concat_txt = SEG_DIR / "concat.txt"
    concat_txt.write_text("".join(f"file '{s.resolve()}'\n" for s in segs))
    master = OUT_DIR / "characteros_trailer_v2.mp4"
    run([
        FFMPEG, "-y", "-v", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat_txt),
        "-i", str(wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", "16",
        "-pix_fmt", "yuv420p", "-r", "60",
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=9",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", "-shortest",
        str(master),
    ])

    print("4/4 Exporting 360px mobile & silhouette sheets + running gates...", flush=True)
    make_contact_sheets(segs)
    verify_master(master)


if __name__ == "__main__":
    main()
