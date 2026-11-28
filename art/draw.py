#!/usr/bin/env python3
"""Draws the pixel characters, in code. No image model, no paid calls.

  python3 art/draw.py [--sheet]                 # redraw every shipped character
  python3 art/draw.py make moss --species cat --fur '#6f8f5a' [--sheet]
                                                # a new creature: sprites for characters/moss

`make` only draws. A character also needs pack.json, persona.md and rules.json;
copy them from characters/fox and edit.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pixel_owl  # noqa: E402
from pixelkit import save  # noqa: E402
from quadruped import SPECIES, Quadruped  # noqa: E402

# pack folder -> how to draw it
SHIPPED = {
    "fox": lambda: Quadruped("fox").frames(),
    "companion": lambda: Quadruped("cat").frames(),
    "bunny": lambda: Quadruped("bunny").frames(),
    "pup": lambda: Quadruped("pup").frames(),
    "teacher": pixel_owl.frames,
}


def rgb(text):
    text = text.lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def shade(colour, factor):
    return tuple(max(0, min(255, round(v * factor))) for v in colour)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sheet", action="store_true", help="also write art/raw/<pack>/_pixel_sheet.png")
    sub = ap.add_subparsers(dest="command")
    make = sub.add_parser("make", help="draw a new four-legged creature")
    make.add_argument("pack")
    make.add_argument("--species", choices=sorted(SPECIES), default="fox")
    make.add_argument("--fur", help="main fur colour, e.g. '#6f8f5a'")
    make.add_argument("--markings", help="belly, muzzle and tail-tip colour")
    make.add_argument("--sheet", action="store_true", dest="make_sheet")
    args = ap.parse_args()

    if args.command == "make":
        species = dict(SPECIES[args.species], palette=dict(SPECIES[args.species]["palette"]))
        if args.fur:
            fur = rgb(args.fur)
            species["palette"].update(o=fur, d=shade(fur, 0.78), k=shade(fur, 0.28))
            if not species["socks"]:
                species["palette"]["s"] = fur
        if args.markings:
            species["palette"]["w"] = rgb(args.markings)
        save(args.pack, Quadruped(species).frames(), sheet=args.sheet or args.make_sheet)
        return
    for pack, draw in SHIPPED.items():
        save(pack, draw(), sheet=args.sheet)


if __name__ == "__main__":
    main()
