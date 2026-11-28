"""The real sun, outside the window.

The desktop's sky (chard/sky.py, chard/skyart.py) and the night it has (shell/meteor.py) were drawn
for a clock: peach at half past six, dark by eight. But in Melbourne in December the sun sets at
twenty to nine, and in London it is dark by four. So here is where the sun really is: the computer's
time zone names a city, the system's zone table (zone1970.tab) gives that city's latitude and
longitude, and from those and the date come today's sunrise and sunset (NOAA's formula, to a minute
or two). Nothing is asked for and nothing leaves the computer.

The rest of the desktop keeps its clock-drawn day and asks `sky_minutes(now)`: the real time of day,
stretched so that sunrise falls at half past six and sunset at half past six in the evening, where
the drawings put them. Dusk comes when the sun really goes down.
"""
from __future__ import annotations

import math
import os
import time

RISE, SET = 6 * 60 + 30, 18 * 60 + 30     # where the drawn day puts sunrise and sunset (minutes past midnight)
TABLES = ("/usr/share/zoneinfo/zone1970.tab", "/usr/share/zoneinfo/zone.tab",
          "/usr/share/lib/zoneinfo/tab/zone_sun.tab")
_places: dict = {}
_days: dict = {}


def zone() -> str:
    """The computer's time zone's name ("Australia/Melbourne"), or "" if it can't be told."""
    name = os.environ.get("TZ", "").lstrip(":")
    if name:
        return name if "/" in name else ""   # (TZ=UTC or EST5EDT: no city, so no sun to follow)
    try:
        return os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1]
    except (IndexError, OSError):
        return ""


def _degrees(text: str, whole: int) -> float:
    """"-3749" (whole=2) or "+14458" (whole=3), maybe with seconds, as degrees."""
    sign = -1.0 if text[0] == "-" else 1.0
    digits = text[1:]
    d, m, s = digits[:whole], digits[whole:whole + 2], digits[whole + 2:whole + 4] or "0"
    return sign * (int(d) + int(m) / 60 + int(s) / 3600)


def parse_coordinates(text: str):
    """zone.tab's "-3749+14458" -> (-37.82, 144.97)."""
    cut = max(text.rfind("+"), text.rfind("-"))
    if cut <= 0:
        raise ValueError(text)
    lat, lon = text[:cut], text[cut:]
    return _degrees(lat, 2), _degrees(lon, 3)


def place(name: str = None, tables=TABLES):
    """(latitude, longitude) of the city the time zone is named for, or None."""
    name = zone() if name is None else name
    if not name:
        return None
    if name in _places:
        return _places[name]
    found = None
    for table in tables:
        try:
            with open(table, encoding="utf-8") as f:
                for line in f:
                    if line.startswith("#"):
                        continue
                    cols = line.rstrip("\n").split("\t")
                    if len(cols) >= 3 and cols[2] == name:
                        found = parse_coordinates(cols[1])
                        break
        except (OSError, ValueError):
            continue
        if found:
            break
    _places[name] = found
    return found


def rise_and_set(day_of_year: int, lat: float, lon: float, offset_minutes: float):
    """Sunrise and sunset that day, in minutes past local midnight ((rise, set)); "up" if the sun never
    sets that day, "down" if it never rises."""
    gamma = 2 * math.pi / 365 * (day_of_year - 1)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma)
                       - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma))
    decl = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma) - 0.006758 * math.cos(2 * gamma)
            + 0.000907 * math.sin(2 * gamma) - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    phi = math.radians(lat)
    cos_ha = math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(decl)) - math.tan(phi) * math.tan(decl)
    if cos_ha < -1:
        return "up"
    if cos_ha > 1:
        return "down"
    ha = math.degrees(math.acos(cos_ha))
    rise = 720 - 4 * (lon + ha) - eqtime + offset_minutes
    sets = 720 - 4 * (lon - ha) - eqtime + offset_minutes
    return rise % 1440, sets % 1440


def today(when: float = None, where=None):
    """Today's (rise, set) here, "up"/"down" in a polar summer or winter, or None if where we are is
    not known."""
    when = time.time() if when is None else when
    where = place() if where is None else where
    if not where:
        return None
    local = time.localtime(when)
    key = (local.tm_year, local.tm_yday, local.tm_gmtoff, where)   # (the day the clocks change: either side)
    if key not in _days:
        if len(_days) > 8:
            _days.clear()
        _days[key] = rise_and_set(local.tm_yday, where[0], where[1], local.tm_gmtoff / 60)
    return _days[key]


def warp(minute: float, sun) -> float:
    """The real time of day (minutes past midnight) on the drawn day's clock, given (rise, set)."""
    if sun is None:
        return minute
    if sun == "up":
        return 12 * 60.0
    if sun == "down":
        return 0.0 if minute < 12 * 60 else 23 * 60.0
    rise, sets = sun
    if sets <= rise:
        sets = 1440 - 30   # (it sets after midnight: the drawn day keeps it up as late as it can)
    rise, sets = max(60.0, rise), min(1440.0 - 30, sets)   # (and the night a little room at either end)
    if not rise < sets:   # (a sun this odd: keep the clock)
        return minute
    if minute < rise:
        return minute * RISE / rise
    if minute < sets:
        return RISE + (minute - rise) * (SET - RISE) / (sets - rise)
    return SET + (minute - sets) * (1440 - SET) / (1440 - sets)


def sky_minutes(minute: float = None, when: float = None) -> float:
    """Now (or `minute` past midnight today) on the drawn day's clock: the real sun's time of day."""
    if minute is None:
        at = time.localtime(time.time() if when is None else when)
        minute = at.tm_hour * 60 + at.tm_min + at.tm_sec / 60
    try:
        return warp(minute, today(when))
    except Exception:   # (never let the sun stop the desktop)
        return minute


def told(when: float = None) -> str:
    """Today's sunrise and sunset, for a person: "sunrise 5:58 am, sunset 8:23 pm"."""
    sun = today(when)
    if sun is None:
        return ""
    if sun == "up":
        return "the sun doesn't set today"
    if sun == "down":
        return "the sun doesn't rise today"

    def clock(m):
        h, mm = divmod(int(round(m)) % 1440, 60)
        return f"{(h - 1) % 12 + 1}:{mm:02d} {'am' if h < 12 else 'pm'}"
    return f"sunrise {clock(sun[0])}, sunset {clock(sun[1])}"


if __name__ == "__main__":
    print(zone() or "(no time zone)", place(), told())
