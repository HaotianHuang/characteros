"""The colour of the desktop behind the windows, following the time of day: dark at
night, peach at sunrise and sunset, blue in between. A small thing that makes the screen
a place with a day in it, and tells a child at a glance that it is getting late."""
from __future__ import annotations

# (hour, colour) around the clock; colours in between are blended.
KEYS = [(0, (15, 21, 38)), (5, (27, 36, 64)), (6.5, (196, 138, 110)), (8.5, (104, 160, 214)),
        (16.5, (104, 160, 214)), (18.5, (214, 132, 96)), (20, (33, 44, 78)), (24, (15, 21, 38))]


def colour(minutes: int) -> str:
    """The sky at `minutes` since midnight, as #rrggbb."""
    hour = (minutes % (24 * 60)) / 60
    for (h0, c0), (h1, c1) in zip(KEYS, KEYS[1:]):
        if h0 <= hour <= h1:
            t = (hour - h0) / (h1 - h0)
            return "#" + "".join(f"{round(a + (b - a) * t):02x}" for a, b in zip(c0, c1))
    return "#0f1526"
