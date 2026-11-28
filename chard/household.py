"""Who this computer is for, and what a grown-up has allowed.

Lives in /etc/characteros/household.json on an installed system, where a child's account
cannot change it; changes go through desktop/household-set, which checks the PIN as root.
On a machine with no system file (a developer's), it is kept in the user's own config.
Absent altogether, the computer is treated as a grown-up's.

  {"audience": "kid", "cloud_for_kids": false, "notes_for_kids": false,
   "bedtime": "20:00", "wake": "07:00", "daily_minutes": 120, "pin_hash": "..."}

Set it with `python3 -m chard household set ...` (as root on an installed system).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

from .pack import SENSITIVE

DEFAULT_PATH = Path("/etc/characteros/household.json")
# Where "only chosen websites" starts, until a grown-up writes their own list.
STARTER_SITES = ("simple.wikipedia.org", "wikipedia.org", "kiddle.co", "pbskids.org", "scratch.mit.edu",
                 "khanacademy.org", "kids.nationalgeographic.com", "nasa.gov", "abc.net.au")
SETTER = Path(__file__).resolve().parent.parent / "desktop" / "household-set"


def user_path() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return Path(config) / "characteros" / "household.json"


def locate(path=None) -> Path:
    """Where this machine's household settings are: the given file, else the system's if
    there is one, else the user's own."""
    if path:
        return Path(path)
    return DEFAULT_PATH if DEFAULT_PATH.exists() else user_path()


@dataclass(frozen=True)
class Household:
    audience: str = "grownup"       # or "kid"
    cloud_for_kids: bool = False    # a grown-up has allowed AI lines and reading the screen
    notes_for_kids: bool = False    # ...and letting characters keep notes on what the child likes
    bedtime: str = ""               # "20:00": the screen goes to sleep then...
    wake: str = "07:00"             # ...until this time next morning
    daily_minutes: int = 0          # screen time allowed per day; 0 means no limit
    pin_hash: str = ""              # a grown-up's PIN, hashed; lets them give extra time
    sound: bool = True              # characters make their little noises
    read_aloud: bool = False        # speak their lines in words, for a child who cannot read yet
    web: str = "open"               # "list": only the allowed sites may be opened
    allowed_sites: tuple = ()       # for "list"; empty means the starter list below
    timezone: str = ""              # "Australia/Melbourne"; empty means whatever the machine is set to
    homework_start: str = ""        # "16:00": homework time starts by itself then, every day...
    homework_minutes: int = 0       # ...and lasts this long
    homework_apps: tuple = ()       # dock ids open during homework; empty means write, learn, files, web
    homework_sites: tuple = ()      # the only websites then; empty means the starter list
    watch_social: bool = True       # look out for unkind messages on social sites
    homework_earns: int = 15        # minutes added to that day's limited sites when homework time is seen through
    site_minutes: tuple = ()        # (("youtube.com", 30), ...): minutes a day on a site before it is done for today

    @property
    def kid(self) -> bool:
        return self.audience == "kid"

    def for_person(self, kind: str) -> "Household":
        """The household as it is for whoever is at the keyboard. The limits a grown-up sets
        are for the children: a grown-up signed in as themselves has none, and a child has
        them whatever the computer was first set up as."""
        if kind == "grownup" and self.kid:
            return replace(self, audience="grownup", bedtime="", daily_minutes=0, web="open", homework_start="",
                           homework_minutes=0, site_minutes=(), watch_social=False)
        if kind == "kid" and not self.kid:
            return replace(self, audience="kid")
        return self

    def welcomes(self, pack) -> bool:
        """Is this character suitable here?"""
        return not (self.kid and pack.audience == "grownup")

    def withheld(self) -> frozenset:
        """Permissions no character gets here, whatever it asks for."""
        return SENSITIVE if self.kid and not self.cloud_for_kids else frozenset()

    @property
    def may_learn(self) -> bool:
        return not self.kid or (self.cloud_for_kids and self.notes_for_kids)

    def minutes_to_bedtime(self, clock):
        """Minutes from `clock` (minutes since midnight) until bedtime; 0 during the night,
        None if there is no bedtime."""
        if not self.bedtime:
            return None
        bed, up = _minutes(self.bedtime), _minutes(self.wake)
        asleep = (bed <= clock or clock < up) if bed > up else (bed <= clock < up)
        return 0 if asleep else (bed - clock) % (24 * 60)

    def curfew(self, clock, used_minutes):
        """Why the screen should be asleep right now: "bedtime", "limit", or None."""
        if self.minutes_to_bedtime(clock) == 0:
            return "bedtime"
        if self.daily_minutes and used_minutes >= self.daily_minutes:
            return "limit"
        return None

    def allowed(self):
        """The sites that may be opened, or None if any may."""
        if self.web != "list":
            return None
        return tuple(self.allowed_sites) or STARTER_SITES

    def pin_matches(self, pin: str) -> bool:
        return bool(self.pin_hash) and hash_pin(pin) == self.pin_hash


def _minutes(hhmm: str) -> int:
    hours, _, minutes = hhmm.partition(":")
    return int(hours) * 60 + int(minutes or 0)


def hash_pin(pin: str) -> str:
    return hashlib.sha256(("characteros:" + pin).encode()).hexdigest()


def load(path=None) -> Household:
    path = locate(path)
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return Household()
    return Household(audience="kid" if data.get("audience") == "kid" else "grownup",
                     cloud_for_kids=bool(data.get("cloud_for_kids")),
                     notes_for_kids=bool(data.get("notes_for_kids")),
                     bedtime=str(data.get("bedtime") or ""), wake=str(data.get("wake") or "07:00"),
                     daily_minutes=int(data.get("daily_minutes") or 0),
                     pin_hash=str(data.get("pin_hash") or ""),
                     sound=bool(data.get("sound", True)), read_aloud=bool(data.get("read_aloud")),
                     web="list" if data.get("web") == "list" else "open",
                     allowed_sites=tuple(str(s).lower() for s in data.get("allowed_sites") or ()),
                     timezone=str(data.get("timezone") or ""),
                     homework_start=str(data.get("homework_start") or ""),
                     homework_minutes=int(data.get("homework_minutes") or 0),
                     homework_apps=tuple(str(a) for a in data.get("homework_apps") or ()),
                     homework_sites=tuple(str(s).lower() for s in data.get("homework_sites") or ()),
                     watch_social=bool(data.get("watch_social", True)),
                     homework_earns=int(data.get("homework_earns", 15)),
                     site_minutes=tuple(sorted((str(k).lower(), int(v)) for k, v in (data.get("site_minutes") or {}).items()
                                               if int(v) > 0)))


def save(path, **changes):
    """Change some of the household's settings, keeping the rest."""
    path = locate(path)
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        data = {}
    if "pin" in changes:
        pin = changes.pop("pin")
        data["pin_hash"] = hash_pin(pin) if pin else ""
    data.update({k: v for k, v in changes.items() if v is not None})
    path.parent.mkdir(parents=True, exist_ok=True)
    # All at once: something reading the settings just now must not find half a file.
    fresh = path.with_name(path.name + ".new")
    fresh.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(fresh, path)
    return load(path)


def change(path, current_pin="", **changes):
    """Change settings as the desktop user. If the file is the system's and not ours to
    write, ask the root helper, which checks the PIN itself. Returns the settings after."""
    target = locate(path)
    try:
        return save(target, **changes)
    except PermissionError:
        subprocess.run(["sudo", "-n", str(SETTER), "--file", str(target), "--current-pin", current_pin,
                        "--changes", json.dumps(changes)], capture_output=True, timeout=20)
        return load(target)
