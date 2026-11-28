#!/usr/bin/env python3
"""Render crisp top-left feature pills and bottom captions for the 6 CharacterOS micro-clips."""
from __future__ import annotations

from pathlib import Path
import cairo
import gi
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "trailer" / "cards_clips"
OUT.mkdir(parents=True, exist_ok=True)

W, H = 1920, 1080
FG = "#F6F4EF"


def _rrect(ctx, x, y, w, h, r):
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -1.5708, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, 1.5708)
    ctx.arc(x + r, y + h - r, r, 1.5708, 3.1416)
    ctx.arc(x + r, y + r, r, 3.1416, 4.7124)
    ctx.close_path()


def render_overlay(name: str, badge: str, caption: str):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    ctx = cairo.Context(surf)

    # Top-left orange-rimmed pill badge
    layout = PangoCairo.create_layout(ctx)
    layout.set_markup(
        f'<span font_desc="Inter Heavy 26" letter_spacing="2048" foreground="{FG}">{badge}</span>'
    )
    _, log = layout.get_pixel_extents()
    pad_x, pad_y, dot_r = 24, 15, 8
    bw = pad_x * 2 + dot_r * 2 + 16 + log.width
    bh = pad_y * 2 + log.height
    x, y = 44, 34

    _rrect(ctx, x, y + 4, bw, bh, bh / 2)
    ctx.set_source_rgba(0, 0, 0, 0.36)
    ctx.fill()

    _rrect(ctx, x, y, bw, bh, bh / 2)
    ctx.set_source_rgba(0x12 / 255, 0x16 / 255, 0x22 / 255, 0.90)
    ctx.fill_preserve()
    ctx.set_source_rgba(0xEE / 255, 0x7C / 255, 0x34 / 255, 0.94)
    ctx.set_line_width(2.5)
    ctx.stroke()

    ctx.arc(x + pad_x + dot_r, y + bh / 2, dot_r, 0, 6.2832)
    ctx.set_source_rgb(0xEE / 255, 0x7C / 255, 0x34 / 255)
    ctx.fill()

    ctx.move_to(x + pad_x + dot_r * 2 + 16, y + pad_y - log.y)
    PangoCairo.show_layout(ctx, layout)

    # Subtle bottom-center translucent explainer bar (reads cleanly muted on mobile!)
    cap = PangoCairo.create_layout(ctx)
    cap.set_markup(
        f'<span font_desc="Inter SemiBold 24" foreground="#F3F4F6">{caption}</span>'
    )
    _, clog = cap.get_pixel_extents()
    cpad_x, cpad_y = 26, 12
    cbw = cpad_x * 2 + clog.width
    cbh = cpad_y * 2 + clog.height
    cx, cy = (W - cbw) / 2, H - cbh - 28

    _rrect(ctx, cx, cy + 3, cbw, cbh, 16)
    ctx.set_source_rgba(0, 0, 0, 0.35)
    ctx.fill()

    _rrect(ctx, cx, cy, cbw, cbh, 16)
    ctx.set_source_rgba(0x11 / 255, 0x15 / 255, 0x20 / 255, 0.86)
    ctx.fill_preserve()
    ctx.set_source_rgba(1, 1, 1, 0.14)
    ctx.set_line_width(1.5)
    ctx.stroke()

    ctx.move_to(cx + cpad_x, cy + cpad_y - clog.y)
    PangoCairo.show_layout(ctx, cap)

    out = OUT / f"ov_{name}.png"
    surf.write_to_png(str(out))
    print(f"wrote {out}", flush=True)


CLIPS = [
    (
        "01_burn_to_forget",
        "BURN TO FORGET · ZERO TRACE",
        "Click the fireplace → page flies into the fire, wiping library, margins &amp; history",
    ),
    (
        "02_margin_notes",
        "FOX PENCILS MARGIN NOTES",
        "Notes &amp; paw prints live in the margin beside your prose — never overwriting your words",
    ),
    (
        "03_undo_the_world",
        "1-CLICK UNDO · COPY-ON-WRITE",
        "Every Fox edit shows an orange diff card with instant Put Back &amp; Undo on disk",
    ),
    (
        "04_fox_own_browser",
        "ITS OWN RESEARCH BROWSER",
        "Fox opens a glowing browser beside you, reads &amp; annotates — never stealing focus",
    ),
    (
        "05_two_cursors",
        "TWO CURSORS · TWO KEYBOARDS",
        "Multi-seat Wayland: you &amp; the Fox type into separate windows at the exact same time",
    ),
    (
        "06_window_physics",
        "PHYSICAL BODY · RIDE &amp; YANK",
        "Drag gently and it rides along — yank the window out from under its paws and it huffs",
    ),
]


def main():
    for name, badge, caption in CLIPS:
        render_overlay(name, badge, caption)


if __name__ == "__main__":
    main()
