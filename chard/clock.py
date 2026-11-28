"""Which part of the world this computer's clock is in. Bedtime is no use on the wrong
clock, and a freshly installed machine does not know where it is, so the grown-ups' card
has a row for it: a short list of places, west to east."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

ZONES = Path("/usr/share/zoneinfo")
PLACES = (("Honolulu", "Pacific/Honolulu"), ("Los Angeles", "America/Los_Angeles"),
          ("Denver", "America/Denver"), ("Chicago", "America/Chicago"), ("New York", "America/New_York"),
          ("São Paulo", "America/Sao_Paulo"), ("London", "Europe/London"), ("Paris", "Europe/Paris"),
          ("Cairo", "Africa/Cairo"), ("Nairobi", "Africa/Nairobi"), ("Dubai", "Asia/Dubai"),
          ("Karachi", "Asia/Karachi"), ("Delhi", "Asia/Kolkata"), ("Dhaka", "Asia/Dhaka"),
          ("Bangkok", "Asia/Bangkok"), ("Beijing", "Asia/Shanghai"), ("Singapore", "Asia/Singapore"),
          ("Perth", "Australia/Perth"), ("Tokyo", "Asia/Tokyo"), ("Adelaide", "Australia/Adelaide"),
          ("Brisbane", "Australia/Brisbane"), ("Sydney", "Australia/Sydney"),
          ("Melbourne", "Australia/Melbourne"), ("Auckland", "Pacific/Auckland"))


def valid(zone: str) -> bool:
    """A real zone name, and nothing that could be a path to somewhere else."""
    return bool(re.fullmatch(r"[A-Za-z_]+(/[A-Za-z_+-]+){1,2}", str(zone))) and (ZONES / zone).is_file()


def system_zone() -> str:
    """What the machine itself is set to, if it says."""
    try:
        target = os.readlink("/etc/localtime")
    except OSError:
        return ""
    return target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else ""


def place(zone: str) -> str:
    """What to call a zone on the card."""
    zone = zone or system_zone()
    for name, z in PLACES:
        if z == zone:
            return name
    return zone.rsplit("/", 1)[-1].replace("_", " ") if zone else "Not set"


def step(zone: str, by: int) -> str:
    """The next place east (`by` 1) or west (-1) of this one."""
    zones = [z for _, z in PLACES]
    zone = zone or system_zone()
    if zone not in zones:
        return "Europe/London"
    return zones[(zones.index(zone) + by) % len(zones)]


def use(zone: str) -> None:
    """Make this process tell the time there. An empty or unknown zone means the machine's own."""
    if zone and valid(zone):
        os.environ["TZ"] = zone
    else:
        os.environ.pop("TZ", None)
    time.tzset()
