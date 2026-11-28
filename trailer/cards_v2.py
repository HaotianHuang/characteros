#!/usr/bin/env python3
"""Renders crisp 1920x1080 title cards, end-card overlay, and sleek 2-4 word
beat-cue pills for CharacterOS Trailer v2 using PangoCairo + Inter."""
from __future__ import annotations

from pathlib import Path
import gi
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402
import cairo  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "trailer" / "cards_v2"
OUT.mkdir(parents=True, exist_ok=True)

W, H = 1920, 1080
FG = "#F6F4EF"
ACCENT = "#EE7C34"


def _rounded_rect(ctx, x, y, w, h, r):
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -1.5708, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, 1.5708)
    ctx.arc(x + r, y + h - r, r, 1.5708, 3.1416)
    ctx.arc(x + r, y + r, r, 3.1416, 4.7124)
    ctx.close_path()


def _draw_center(ctx, markup: str, y_center: float, width: int = 1680):
    layout = PangoCairo.create_layout(ctx)
    layout.set_width(width * Pango.SCALE)
    layout.set_alignment(Pango.Alignment.CENTER)
    layout.set_markup(markup)
    _, log = layout.get_pixel_extents()
    ctx.move_to((W - width) / 2, y_center - log.height / 2)
    PangoCairo.show_layout(ctx, layout)


def render_card(name: str, line1: str, line2: str = "", sub: str = ""):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    ctx = cairo.Context(surf)
    pat = cairo.RadialGradient(W * 0.5, H * 0.45, 60, W * 0.5, H * 0.5, W * 0.72)
    pat.add_color_stop_rgb(0.0, 0x1B / 255, 0x22 / 255, 0x33 / 255)
    pat.add_color_stop_rgb(1.0, 0x11 / 255, 0x14 / 255, 0x1D / 255)
    ctx.set_source(pat)
    ctx.paint()

    ctx.set_source_rgb(0xEE / 255, 0x7C / 255, 0x34 / 255)
    ctx.rectangle(W / 2 - 48, H * (0.31 if line2 else 0.37), 96, 6)
    ctx.fill()

    if line2:
        _draw_center(ctx, line1, H * 0.44)
        _draw_center(ctx, line2, H * 0.57)
    else:
        _draw_center(ctx, line1, H * 0.50)
    if sub:
        _draw_center(ctx, sub, H * 0.70)

    out = OUT / f"{name}.png"
    surf.write_to_png(str(out))
    print(f"wrote {out}", flush=True)


def render_cue_pill(name: str, text: str):
    """Sleek translucent top-left beat-cue badge (zero visual clutter, reads cleanly at 360px)."""
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    ctx = cairo.Context(surf)
    layout = PangoCairo.create_layout(ctx)
    layout.set_markup(
        f'<span font_desc="Inter Heavy 28" letter_spacing="2048" foreground="{FG}">{text}</span>'
    )
    _, log = layout.get_pixel_extents()
    pad_x, pad_y = 26, 16
    dot_r = 8
    bw = pad_x * 2 + dot_r * 2 + 18 + log.width
    bh = pad_y * 2 + log.height
    x, y = 44, 38

    # Soft drop shadow
    _rounded_rect(ctx, x, y + 4, bw, bh, bh / 2)
    ctx.set_source_rgba(0, 0, 0, 0.35)
    ctx.fill()

    # Pill background + crisp orange border
    _rounded_rect(ctx, x, y, bw, bh, bh / 2)
    ctx.set_source_rgba(0x12 / 255, 0x16 / 255, 0x22 / 255, 0.90)
    ctx.fill_preserve()
    ctx.set_source_rgba(0xEE / 255, 0x7C / 255, 0x34 / 255, 0.92)
    ctx.set_line_width(2.5)
    ctx.stroke()

    # Orange live dot
    ctx.arc(x + pad_x + dot_r, y + bh / 2, dot_r, 0, 6.2832)
    ctx.set_source_rgb(0xEE / 255, 0x7C / 255, 0x34 / 255)
    ctx.fill()

    ctx.move_to(x + pad_x + dot_r * 2 + 18, y + pad_y - log.y)
    PangoCairo.show_layout(ctx, layout)

    out = OUT / f"cue_{name}.png"
    surf.write_to_png(str(out))


def render_endcard():
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    ctx = cairo.Context(surf)
    rx, ry, rw, rh, rad = 360, 155, 1200, 410, 36
    _rounded_rect(ctx, rx, ry, rw, rh, rad)
    ctx.set_source_rgba(0x12 / 255, 0x16 / 255, 0x22 / 255, 0.88)
    ctx.fill_preserve()
    ctx.set_source_rgba(0xEE / 255, 0x7C / 255, 0x34 / 255, 0.95)
    ctx.set_line_width(4.0)
    ctx.stroke()

    _draw_center(
        ctx,
        f'<span font_desc="Inter Heavy 92" foreground="{FG}">Character<span foreground="{ACCENT}">OS</span></span>',
        290,
    )
    _draw_center(
        ctx,
        '<span font_desc="Inter SemiBold 38" foreground="#E5E7EB">Your workflow\'s memory. Any LLM\'s brain.</span>',
        405,
    )
    _draw_center(
        ctx,
        f'<span font_desc="Inter Bold 25" letter_spacing="3072" foreground="{ACCENT}">OPEN SOURCE  ·  LINUX  ·  TRY IT TODAY</span>',
        490,
    )
    out = OUT / "v2_endcard_overlay.png"
    surf.write_to_png(str(out))
    print(f"wrote {out}", flush=True)


def main():
    render_card(
        "v2_01_hook_card",
        f'<span font_desc="Inter Heavy 86" foreground="{FG}">EVERY AI FORGETS</span>',
        f'<span font_desc="Inter Heavy 92" foreground="{ACCENT}">YOUR WORKFLOW.</span>',
    )
    render_card(
        "v2_07_card_context",
        f'<span font_desc="Inter Heavy 84" foreground="{FG}">SILENTLY BUILDS</span>',
        f'<span font_desc="Inter Heavy 92" foreground="{ACCENT}">YOUR CONTEXT.</span>',
        '<span font_desc="Inter Medium 32" foreground="#9AA4B8">Across every app · Stored locally on your disk</span>',
    )
    render_card(
        "v2_10_card_port",
        f'<span font_desc="Inter Heavy 86" foreground="{FG}">PORT IT TO</span>',
        f'<span font_desc="Inter Heavy 96" foreground="{ACCENT}">ANY LLM.</span>',
        '<span font_desc="Inter Medium 32" foreground="#9AA4B8">1-click Markdown export · Live MCP server · Zero lock-in</span>',
    )
    render_endcard()

    cues = {
        "v2_02_meet_fox": "MEET CHARACTEROS",
        "v2_03_browse_essay": "1 · JUST WORK NORMALLY",
        "v2_04_browse_feed": "FOLLOWS ACROSS EVERY TAB",
        "v2_05_cowrite": "WRITES BESIDE YOU IN-FLOW",
        "v2_06_ring_source": "REMEMBERS WHERE YOU READ IT",
        "v2_08_following": "LIVE LOCAL CONTEXT",
        "v2_09_memory_model": "INSPECTABLE · ON YOUR DISK",
        "v2_11_copy_click": "1-CLICK MARKDOWN EXPORT",
        "v2_12_any_llm_web": "PASTE INTO ANY LLM",
        "v2_13_mcp_terminal": "OR WIRE DIRECT VIA MCP",
        "v2_14_night_digest": "DIGESTS YOUR DAY OVERNIGHT",
        "v2_15_dawn_stretch": "READY EVERY MORNING",
    }
    for k, label in cues.items():
        render_cue_pill(k, label)
    print(f"rendered {len(cues)} cue pills", flush=True)


if __name__ == "__main__":
    main()
