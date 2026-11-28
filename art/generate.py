#!/usr/bin/env python3
"""Draws a character's sprites with Google's Gemini image models.

  python3 art/generate.py characters/fox "a small orange fox with a white-tipped tail"

It asks for an idle pose first, then shows that image back to the model for every
other pose so the character stays the same, cuts each one out of its flat background,
and writes sprites/<pose>.png into the pack. Raw images are kept in art/raw/ to look at.
Needs the key saved by art/set-key.sh. Each pose is one paid image.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

REPO = Path(__file__).resolve().parent.parent
KEY_FILE = Path.home() / ".config" / "characteros" / "gemini.env"
MODEL = "gemini-3.1-flash-image"
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
SPRITE_HEIGHT = 360  # px; the shell scales this down, leaving room for sharp displays

POSES = {
    "idle": "standing relaxed, friendly neutral expression, arms at its sides",
    "walk": "mid-stride walking to the right, one foot forward, arms swinging",
    "point": "pointing forward to the right with one outstretched arm, attentive expression",
    "scold": "stern and disapproving, one hand on hip, the other wagging a finger",
    "held": "dangling in mid-air as if picked up by the scruff, limbs loose, eyes wide in surprise",
}
STYLE = ("2D video game character sprite, clean flat cartoon style, bold dark outline, simple shading. "
         "One character only, full body visible from head to feet, centred, seen from a slight "
         "three-quarter view facing right. The background is a single flat solid {key_name} colour "
         "({key_hex}) filling the whole image: no shadow, no floor, no scenery, no text, no border.")
KEYS = {"magenta": ("#FF00FF", (255, 0, 255)), "green": ("#00FF00", (0, 255, 0)),
        "blue": ("#0000FF", (0, 0, 255))}


def api_key() -> str:
    if not KEY_FILE.exists():
        sys.exit("No Gemini key saved. Run ./art/set-key.sh first.")
    return dict(line.strip().split("=", 1) for line in KEY_FILE.read_text().splitlines() if "=" in line)[
        "GEMINI_API_KEY"]


def ask(model: str, prompt: str, reference: bytes | None = None) -> bytes:
    """One image from the model, optionally given an earlier image to stay consistent with."""
    parts = []
    if reference:
        parts.append({"inline_data": {"mime_type": "image/png", "data": base64.b64encode(reference).decode()}})
    parts.append({"text": prompt})
    body = {"contents": [{"parts": parts}],
            "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "1:1"}}}
    request = urllib.request.Request(
        ENDPOINT.format(model=model), data=json.dumps(body).encode(),
        headers={"x-goog-api-key": api_key(), "Content-Type": "application/json"})
    try:
        reply = json.load(urllib.request.urlopen(request, timeout=180))
    except urllib.error.HTTPError as e:
        sys.exit(f"Gemini refused the request ({e.code}): {e.read()[:600].decode(errors='replace')}")
    for candidate in reply.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            data = part.get("inlineData") or part.get("inline_data")
            if data:
                return base64.b64decode(data["data"])
    sys.exit(f"Gemini returned no image: {json.dumps(reply)[:600]}")


def cut_out(raw: bytes, key_rgb, tolerance=110) -> Image.Image:
    """The character alone on transparency, cropped, with its feet on the bottom edge."""
    image = Image.open(io.BytesIO(raw)).convert("RGB")
    # Only background connected to the border goes, so key-coloured details inside survive.
    distance = ImageChops.difference(image, Image.new("RGB", image.size, key_rgb)).convert("L")
    near_key = distance.point(lambda d: 255 if d < tolerance * 0.45 else 0)
    w, h = image.size
    for corner in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (0, h // 2), (w - 1, h // 2)):
        if near_key.getpixel(corner) == 255:
            ImageDraw.floodfill(near_key, corner, 128)
    alpha = near_key.point(lambda v: 0 if v == 128 else 255)
    # Pockets of background enclosed by the character (between an arm and the body, say)
    # never touch the border; anything almost exactly the key colour goes too.
    pockets = distance.point(lambda d: 0 if d < tolerance * 0.5 else 255)
    alpha = ImageChops.darker(alpha, pockets)
    alpha = alpha.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.GaussianBlur(1.2))
    cut = image.convert("RGBA")
    cut.putalpha(alpha)
    box = alpha.point(lambda v: 255 if v > 40 else 0).getbbox()
    if box is None:
        sys.exit("The cut-out came back empty: the background was not the flat colour asked for.")
    cut = cut.crop(box)
    scale = SPRITE_HEIGHT / cut.height
    return cut.resize((max(1, round(cut.width * scale)), SPRITE_HEIGHT), Image.LANCZOS)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pack", help="the character's folder, e.g. characters/fox")
    ap.add_argument("description", help="what the character looks like")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--key-colour", default="magenta", choices=sorted(KEYS),
                    help="background colour to cut out; pick one the character does not wear")
    ap.add_argument("--poses", default=",".join(POSES), help="comma-separated; idle is always first")
    ap.add_argument("--recut", action="store_true",
                    help="only cut out the drawings already made; never calls the paid API")
    ap.add_argument("--redo", default="", help="comma-separated poses to draw again, keeping the rest")
    args = ap.parse_args()

    pack = (REPO / args.pack).resolve() if not os.path.isabs(args.pack) else Path(args.pack)
    raw_dir = REPO / "art" / "raw" / pack.name
    sprite_dir = pack / "sprites"
    raw_dir.mkdir(parents=True, exist_ok=True)
    sprite_dir.mkdir(parents=True, exist_ok=True)
    key_hex, key_rgb = KEYS[args.key_colour]
    style = STYLE.format(key_name=args.key_colour, key_hex=key_hex)
    wanted = ["idle"] + [p for p in args.poses.split(",") if p and p != "idle"]
    if args.recut:
        wanted = [p for p in wanted if (raw_dir / f"{p}.png").exists()]
    redo = set(filter(None, args.redo.split(",")))

    for pose in wanted:
        raw_file = raw_dir / f"{pose}.png"
        if raw_file.exists() and pose not in redo:
            print(f"{pose}: keeping the existing drawing")
        elif pose == "idle":
            print("idle: drawing the character", flush=True)
            raw_file.write_bytes(ask(args.model, f"{args.description}. Pose: {POSES['idle']}. {style}"))
        else:
            print(f"{pose}: drawing", flush=True)
            raw_file.write_bytes(ask(
                args.model,
                "This is a character sprite. Draw the exact same character again: same design, "
                "colours, proportions, outfit, size in the frame and drawing style. Only the pose "
                f"changes. New pose: {POSES[pose]}. {style}",
                reference=(raw_dir / "idle.png").read_bytes()))
        cut_out(raw_file.read_bytes(), key_rgb).save(sprite_dir / f"{pose}.png")
    print(f"sprites written to {sprite_dir}")


if __name__ == "__main__":
    main()
