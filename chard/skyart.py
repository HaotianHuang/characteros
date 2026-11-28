"""The desktop's sky: a dithered picture of the weather outside the window, drawn here.

A field of colour and a drift of cloud, rendered the way an old screen would: every dot is
one of two colours, and how thickly the light dots are sown is what makes the cloud. It is
drawn small and shown with every dot four pixels square, so it is as crisp as the
characters standing in front of it. There is one sky for each part of the day.

  python3 -m chard.skyart [folder]     draws them all, for looking at
"""
from __future__ import annotations

import math
import os
import struct
import sys
import time
import zlib
from pathlib import Path

# 8x8 ordered dither: which dots light first as a patch gets brighter.
BAYER = [[0, 32, 8, 40, 2, 34, 10, 42], [48, 16, 56, 24, 50, 18, 58, 26], [12, 44, 4, 36, 14, 46, 6, 38],
         [60, 28, 52, 20, 62, 30, 54, 22], [3, 35, 11, 43, 1, 33, 9, 41], [51, 19, 59, 27, 49, 17, 57, 25],
         [15, 47, 7, 39, 13, 45, 5, 37], [63, 31, 55, 23, 61, 29, 53, 21]]

# For each part of the day: the sky at the top and at the bottom, the colour of the light
# dots, how much cloud, and where the sun or moon hangs (x, y as fractions; None for none).
SKIES = {
    "dawn":  {"top": (0x6d, 0x7f, 0xd6), "low": (0xf0, 0xa9, 0x8c), "dot": (0xff, 0xee, 0xe2), "cloud": 0.50, "orb": (0.74, 0.62), "stars": 0},
    "day":   {"top": (0x3f, 0x6d, 0xd9), "low": (0x7d, 0xa6, 0xf2), "dot": (0xff, 0xff, 0xff), "cloud": 0.56, "orb": (0.74, 0.20), "stars": 0},
    "dusk":  {"top": (0x3c, 0x3f, 0x9a), "low": (0xe8, 0x86, 0x6a), "dot": (0xff, 0xdc, 0xc0), "cloud": 0.50, "orb": (0.26, 0.66), "stars": 0},
    "night": {"top": (0x0b, 0x10, 0x2a), "low": (0x1b, 0x2a, 0x5c), "dot": (0x8f, 0xa6, 0xe8), "cloud": 0.36, "orb": (0.76, 0.22), "stars": 70},
}


def part_of_day(minute: int) -> str:
    """Which sky it is at this many minutes past midnight."""
    hour = minute / 60
    if 5.5 <= hour < 8:
        return "dawn"
    if 8 <= hour < 17.5:
        return "day"
    if 17.5 <= hour < 20:
        return "dusk"
    return "night"


SYNODIC = 29.530588853          # days from one new moon to the next
NEW_MOON = 947182440.0          # a new moon: 6 January 2000, 18:14 UTC
# Time zones south of the equator, where the moon is seen the other way up: a waxing moon lit on its left.
SOUTH = ("Australia/", "Antarctica/", "Pacific/Auckland", "Pacific/Chatham", "Pacific/Fiji", "Pacific/Tongatapu",
         "Pacific/Apia", "Pacific/Noumea", "Pacific/Port_Moresby", "Pacific/Tahiti", "America/Santiago",
         "America/Argentina/", "America/Buenos_Aires", "America/Sao_Paulo", "America/Montevideo", "America/Asuncion",
         "America/Lima", "America/La_Paz", "Africa/Johannesburg", "Africa/Maputo", "Africa/Harare", "Africa/Windhoek",
         "Africa/Lusaka", "Africa/Luanda", "Africa/Gaborone", "Indian/Mauritius", "Indian/Reunion", "Indian/Antananarivo")


def moon_phase(when: float) -> float:
    """How far through its month the moon is at this time (seconds since 1970): 0 new, 0.25 first quarter,
    0.5 full, 0.75 last quarter."""
    return ((when - NEW_MOON) / 86400.0 / SYNODIC) % 1.0


def southern(zone: str = None) -> bool:
    """Is this computer south of the equator, going by its time zone? (Where the moon is seen the other way up.)"""
    if zone is None:
        zone = os.environ.get("TZ", "").lstrip(":")
        if not zone:
            try:
                zone = os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1]
            except (IndexError, OSError):
                zone = ""
    try:   # (the city's latitude, where the zone table has it: Punta Arenas and the Falklands too)
        from . import sun
        where = sun.place(zone) if zone else None
        if where:
            return where[0] < 0
    except Exception:
        pass
    return any(zone.startswith(place) for place in SOUTH)


def moon_lit(u: float, v: float, phase: float, south: bool = False) -> bool:
    """Is this point of the moon's face in sunlight? (u, v) from its middle, its radius 1; u to the right."""
    if u * u + v * v > 1:
        return False
    u = -u if south else u
    edge = math.cos(2 * math.pi * phase) * math.sqrt(max(0.0, 1 - v * v))   # where light meets dark, across this row
    return u > edge if phase < 0.5 else u < -edge


def _hash(x: int, y: int, seed: int) -> float:
    n = (x * 374761393 + y * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def _noise(x: float, y: float, seed: int) -> float:
    xi, yi = math.floor(x), math.floor(y)
    fx, fy = x - xi, y - yi
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    top = _hash(xi, yi, seed) * (1 - fx) + _hash(xi + 1, yi, seed) * fx
    low = _hash(xi, yi + 1, seed) * (1 - fx) + _hash(xi + 1, yi + 1, seed) * fx
    return top * (1 - fy) + low * fy


def _cloud(x: float, y: float, seed: int) -> float:
    """0..1: how much cloud there is here. Long and flat, as clouds are."""
    total = 0.0
    for octave, weight in ((1, 0.5), (2, 0.27), (4, 0.15), (8, 0.08)):
        total += weight * _noise(x * octave / 90.0, y * octave / 38.0, seed + octave)
    return total


# The stars everyone knows on their side of the world, in the night sky: (x, y, magnitude) in units of the
# figure's height, x to the right and y down, then where it hangs (fractions of the screen) and how tall it is.
# From the south, the Southern Cross with its two Pointers, Alpha and Beta Centauri; from the north, the Plough.
ASTERISMS = {
    True: ([(0.0, 0.0, 1.6), (0.06, 1.0, 0.8), (-0.42, 0.42, 1.25), (0.40, 0.30, 2.8), (0.22, 0.64, 3.6),   # the Cross
            (-1.05, 0.62, 0.6), (-1.75, 0.80, -0.3)],                                                           # the Pointers
           (0.42, 0.07), 0.22),
    False: ([(0.0, 0.0, 1.8), (0.02, 0.46, 2.4), (0.56, 0.58, 2.4), (0.62, 0.16, 3.3), (1.10, 0.22, 1.8),
             (1.52, 0.30, 2.2), (1.96, 0.62, 1.9)],
            (0.16, 0.08), 0.15),
}
STAR = (0xf4, 0xf6, 0xff)


def _stamp_stars(rows, wide, high, south):
    """Its side of the world's own stars, over the sky: a bright one a dot with a soft cross of glow."""
    stars, (ax, ay), tall = ASTERISMS[bool(south)]
    sky = SKIES["night"]
    unit = high * tall
    for sx, sy, mag in stars:
        x, y = round(ax * wide + sx * unit), round(ay * high + sy * unit)
        if not (2 <= x < wide - 2 and 2 <= y < high - 2):
            continue
        down = y / max(1, high - 1)
        dark = tuple(round(sky["top"][i] + (sky["low"][i] - sky["top"][i]) * down) for i in range(3))
        for nx in range(x - 2, x + 3):     # (a little clear sky round it, so it stands out of the dither)
            for ny in range(y - 2, y + 3):
                rows[ny][nx] = dark
        rows[y][x] = STAR
        glow = max(0.18, min(0.75, (3.8 - mag) / 4))   # (the brighter, the more it glows)
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            rows[ny][nx] = tuple(round(a + (b - a) * glow) for a, b in zip(dark, STAR))


def pixels(kind: str, wide: int, high: int, seed: int = 7, moon: float = None, south: bool = False) -> list:
    """The sky as rows of (r, g, b), `wide` by `high` dots. At night, with `moon` (its phase, see moon_phase),
    the moon is tonight's: lit as much as it is, on the side it is, as seen from this half of the world."""
    sky = SKIES[kind]
    orb = sky["orb"]
    moon = moon if kind == "night" else None
    full = 1.0 if moon is None else (1 - math.cos(2 * math.pi * moon)) / 2   # (how much of its face is lit)
    rows = []
    for y in range(high):
        down = y / max(1, high - 1)
        base = tuple(round(sky["top"][i] + (sky["low"][i] - sky["top"][i]) * down) for i in range(3))
        row = []
        for x in range(wide):
            # How light this patch is: cloud above a threshold, thicker lower down, plus the orb's glow.
            cloud = _cloud(x, y, seed)
            light = max(0.0, (cloud - (1 - sky["cloud"])) * 3.4) + 0.10 * down
            if orb:
                r = high * 0.085
                far = math.hypot((x - orb[0] * wide), (y - orb[1] * high) * 1.0) / r
                if far < 1 and moon is not None and not moon_lit((x - orb[0] * wide) / r, (y - orb[1] * high) / r, moon, south):
                    light = 0.0   # (the dark of the moon: its round shape, against its own glow)
                else:
                    glow = 0.55 * (0.12 + 0.88 * full)
                    light = max(light, 1.2 if far < 1 else glow * max(0.0, 1 - (far - 1) / 2.2) + light * 0.6)
            lit = light * 64 > BAYER[y & 7][x & 7] + 0.5
            if not lit and sky["stars"] and _hash(x, y, seed + 99) > 1 - sky["stars"] / (wide * high) * 6 and down < 0.75:
                lit = True
            row.append(sky["dot"] if lit else base)
        rows.append(row)
    if kind == "night":
        _stamp_stars(rows, wide, high, south)
    return rows


def png(rows: list, scale: int = 1) -> bytes:
    """Rows of (r, g, b) as a PNG file, every dot `scale` pixels square."""
    high, wide = len(rows) * scale, len(rows[0]) * scale
    raw = bytearray()
    for row in rows:
        line = b"\x00" + b"".join(bytes(p) * scale for p in row)
        raw += line * scale

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))


def write(kind: str, folder, size=(1920, 1080), dot: int = 4, when: float = None, south: bool = None) -> Path:
    """Draw that sky for a screen of this size, unless it is already there. Returns the file. A night sky has
    the moon of that night in it (`when`: now, if not said), the right way up for where this computer is."""
    folder = Path(folder)
    moon = None
    if kind == "night":
        moon = moon_phase(time.time() if when is None else when)
        south = southern() if south is None else south
        moon = round(moon * 60) % 60 / 60   # (one picture a half day or so of its month)
        path = folder / f"sky-night2-moon{round(moon * 60):02d}{'s' if south else 'n'}-{size[0]}x{size[1]}.png"   # (2: with its stars)
    else:
        path = folder / f"sky-{kind}-{size[0]}x{size[1]}.png"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        rows = pixels(kind, math.ceil(size[0] / dot), math.ceil(size[1] / dot), moon=moon, south=bool(south))
        fresh = path.with_suffix(".new")
        fresh.write_bytes(png(rows, dot))
        fresh.replace(path)
    return path


if __name__ == "__main__":
    where = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    for name in SKIES:
        print(write(name, where))
    for days in (0, 4, 7, 11, 15, 19, 22, 26):   # (and the nights of the month ahead)
        print(write("night", where, when=time.time() + days * 86400))
