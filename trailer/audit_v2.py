#!/usr/bin/env python3
"""Mechanical 60 fps unique-frame gate + Before/After 360px clarity sheet builder.

Run on macOS host with:
  mac/.venv/bin/python3 trailer/audit_v2.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
RAW_DIR = REPO / "trailer" / "raw_v2"
CARDS_DIR = REPO / "trailer" / "cards_v2"
OUT_DIR = REPO / "trailer" / "out"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"

SHOTS = [
    ("v2_01_hook_card",   "card", 5),
    ("v2_02_meet_fox",    "live", 5),
    ("v2_03_browse_essay","live", 7),
    ("v2_04_browse_feed", "live", 6),
    ("v2_05_cowrite",     "live", 7),
    ("v2_06_ring_source", "live", 6),
    ("v2_07_card_context","card", 4),
    ("v2_08_following",   "live", 7),
    ("v2_09_memory_model","live", 7),
    ("v2_10_card_port",   "card", 4),
    ("v2_11_copy_click",  "live", 6),
    ("v2_12_any_llm_web", "live", 9),
    ("v2_13_mcp_terminal","live", 9),
    ("v2_14_night_digest","live", 7),
    ("v2_15_dawn_stretch","live", 2),
    ("v2_16_endcard",     "live", 9),
]


def probe_clip(path: Path) -> dict:
    cmd = [
        FFPROBE, "-v", "error", "-select_streams", "v:0",
        "-count_packets",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,nb_read_packets:format=duration",
        "-of", "json", str(path),
    ]
    data = json.loads(subprocess.check_output(cmd, text=True))
    st = data["streams"][0]
    dur = float(data["format"]["duration"])
    nb = int(st.get("nb_read_packets", 0))
    return {
        "width": int(st["width"]),
        "height": int(st["height"]),
        "r_fps": st["r_frame_rate"],
        "avg_fps": st["avg_frame_rate"],
        "nb_frames": nb,
        "raw_dur": dur,
    }


def decode_gray_frames(path: Path, w: int = 320, h: int = 180) -> np.ndarray:
    cmd = [
        FFMPEG, "-v", "error", "-i", str(path),
        "-vf", f"scale={w}:{h}:flags=fast_bilinear",
        "-f", "rawvideo", "-pix_fmt", "gray", "-",
    ]
    raw = subprocess.check_output(cmd)
    n = len(raw) // (w * h)
    return np.frombuffer(raw[: n * w * h], dtype=np.uint8).reshape(n, h, w)


def motion_metrics(path: Path, meta: dict) -> dict:
    frames = decode_gray_frames(path)
    if frames.shape[0] < 2:
        return {"total_frames": frames.shape[0], "overall_uniq_pct": 0.0}
    diffs = np.abs(frames[1:].astype(np.int16) - frames[:-1].astype(np.int16)).mean(axis=(1, 2))
    # Overall consecutive changed frames (any pixel delta > 0)
    changed_any = (frames[1:] != frames[:-1]).any(axis=(1, 2))
    res = {
        "total_frames": int(frames.shape[0]),
        "overall_uniq_pct": round(100.0 * float(changed_any.mean()), 1),
    }
    marks = meta.get("marks", {})
    # Measure drag window specifically if present
    if "drag_start" in marks and "drag_end" in marks:
        f0 = max(0, int(round(marks["drag_start"] * 60)) + 1)
        f1 = min(len(changed_any), int(round(marks["drag_end"] * 60)) - 1)
        if f1 > f0:
            res["drag_frames"] = f1 - f0
            res["drag_uniq_pct"] = round(100.0 * float(changed_any[f0:f1].mean()), 1)
            res["drag_mean_diff"] = round(float(diffs[f0:f1].mean()), 3)
    # Also find densest 1-second (60-frame) active motion window
    if len(changed_any) >= 45:
        win = min(60, len(changed_any))
        best = max(float(changed_any[i:i + win].mean()) for i in range(len(changed_any) - win + 1))
        res["peak_1s_uniq_pct"] = round(100.0 * best, 1)
    return res


def extract_pair(name: str, kind: str, out_pair: Path):
    if kind == "card":
        src = CARDS_DIR / f"{name}.png"
        subprocess.run([
            FFMPEG, "-y", "-v", "error", "-i", str(src), "-i", str(src),
            "-filter_complex", "[0:v]scale=360:202:flags=lanczos[a];[1:v]scale=360:202:flags=lanczos[b];[a][b]hstack=inputs=2",
            str(out_pair),
        ], check=True)
        return
    mkv = RAW_DIR / f"{name}.mkv"
    meta = json.loads((RAW_DIR / f"{name}.meta.json").read_text())
    info = probe_clip(mkv)
    dur = info["raw_dur"]
    marks = meta.get("marks", {})
    # Choose clear Before (just before/at action start) and After (near climax/end)
    t_before = max(0.15, min(dur - 0.6, marks.get("impact", 0.35)))
    if name in ("v2_11_copy_click", "v2_06_ring_source", "v2_02_meet_fox", "v2_05_cowrite", "v2_12_any_llm_web", "v2_13_mcp_terminal"):
        t_before = max(0.1, min(dur - 0.8, 0.20))
    t_after = max(t_before + 0.4, dur - 0.45)
    subprocess.run([
        FFMPEG, "-y", "-v", "error",
        "-ss", f"{t_before:.3f}", "-i", str(mkv),
        "-ss", f"{t_after:.3f}", "-i", str(mkv),
        "-filter_complex",
        "[0:v]scale=360:202:flags=lanczos,pad=364:206:2:2:color=#222733[a];"
        "[1:v]scale=360:202:flags=lanczos,pad=364:206:2:2:color=#ee7c34[b];"
        "[a][b]hstack=inputs=2",
        "-frames:v", "1", str(out_pair),
    ], check=True)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pairs_dir = OUT_DIR / "pairs_v2"
    pairs_dir.mkdir(parents=True, exist_ok=True)

    print(f"{'CLIP':<22} {'RES':<10} {'WALL':>6} {'RAW':>6} {'RATIO':>6} {'EFF_FPS':>7} {'PEAK1S%':>8} {'DRAG%':>7} {'STATUS'}")
    print("-" * 92)
    all_pass = True
    report = {}
    for name, kind, beats in SHOTS:
        if kind == "live":
            mkv = RAW_DIR / f"{name}.mkv"
            meta_p = RAW_DIR / f"{name}.meta.json"
            if not mkv.exists():
                print(f"{name:<22} MISSING!")
                all_pass = False
                continue
            meta = json.loads(meta_p.read_text())
            info = probe_clip(mkv)
            mot = motion_metrics(mkv, meta)
            wall = float(meta["duration_wall"])
            raw = info["raw_dur"]
            ratio = wall / raw if raw > 0 else 99.0
            eff_fps = info["nb_frames"] / wall if wall > 0 else 0.0
            peak = mot.get("peak_1s_uniq_pct", 0.0)
            drag = mot.get("drag_uniq_pct", None)
            ok = ratio <= 1.05 and (drag is None or drag >= 90.0)
            if not ok:
                all_pass = False
            status = "PASS" if ok else "FAIL"
            drag_s = f"{drag:5.1f}%" if drag is not None else "    -"
            print(f"{name:<22} {info['width']}x{info['height']:<5} {wall:6.2f} {raw:6.2f} {ratio:6.3f} {eff_fps:7.1f} {peak:7.1f}% {drag_s:>7}  {status}")
            report[name] = {**info, "wall": wall, "ratio": round(ratio, 4), "eff_fps": round(eff_fps, 2), **mot, "pass": ok}

        extract_pair(name, kind, pairs_dir / f"{name}.png")

    # Assemble 2-column x 8-row Before->After clarity sheet (each cell is 728x206 -> 1456x1648)
    inputs = []
    for name, _, _ in SHOTS:
        inputs += ["-i", str(pairs_dir / f"{name}.png")]
    # Pad cards to 728x206 so all 16 match exact size
    fparts = []
    for i in range(len(SHOTS)):
        fparts.append(f"[{i}:v]scale=728:206:force_original_aspect_ratio=decrease,pad=728:206:(ow-iw)/2:(oh-ih)/2:color=#11151e[p{i}]")
    rows = []
    for r in range(8):
        a, b = r, r + 8
        fparts.append(f"[p{a}][p{b}]hstack=inputs=2[r{r}]")
        rows.append(f"[r{r}]")
    fparts.append("".join(rows) + "vstack=inputs=8[out]")
    sheet = OUT_DIR / "v2_before_after_360.png"
    subprocess.run([
        FFMPEG, "-y", "-v", "error", *inputs,
        "-filter_complex", ";".join(fparts),
        "-map", "[out]", str(sheet),
    ], check=True)
    (OUT_DIR / "v2_motion_audit.json").write_text(json.dumps(report, indent=2))
    print(f"\nWrote Before->After clarity sheet: {sheet}")
    print(f"Overall motion gate: {'ALL PASS' if all_pass else 'NEEDS FIX'}")


if __name__ == "__main__":
    main()
