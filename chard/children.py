"""Brothers and sisters. When more than one child uses the computer, each has a world of
their own on it: their name, what the characters remember of them, their week, their
screen time, their drawings, their browser and its sign-ins. Each world is a folder; the
session (desktop/start.sh) points everything at the folder of whoever it is today.

The first child's things stay where they always were; the others are numbered from 2.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import time
from pathlib import Path



def home() -> Path:
    return Path(os.environ.get("CHARACTEROS_CHILDREN") or os.path.expanduser("~/.local/share/characteros/children"))


def first_name_file() -> Path:
    return Path(os.environ.get("CHARACTEROS_FIRST_CONFIG") or os.environ.get("XDG_CONFIG_HOME")
                or os.path.expanduser("~/.config")) / "characteros" / "name"


def who_file() -> Path:
    """Where the session keeps which child it is today (gone again when the computer is turned off)."""
    return Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "characteros-child"


def name_of(number: str) -> str:
    path = first_name_file() if number == "" else home() / number / "config" / "characteros" / "name"
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def kind_of(number: str, default: str = "kid") -> str:
    """"kid" or "grownup": what this person was added as, else what the computer is for."""
    path = (first_name_file().parent if number == "" else home() / number / "config" / "characteros") / "kind"
    try:
        said = path.read_text().strip()
    except OSError:
        said = ""
    return said if said in ("kid", "grownup") else default


def children() -> list:
    """[(number, name)]: the first child (""), then the others in the order they were added."""
    others = sorted((d.name for d in home().iterdir() if d.is_dir() and d.name.isdigit()), key=int) if home().is_dir() else []
    return [(number, name_of(number) or ("Someone new" if number else "Me")) for number in ["", *others]]


def rooms(default: str = "kid") -> list:
    """[(name, state folder, config folder, pictures folder)] for every child, the first first:
    where each one's week, memories, name and drawings are kept. A grown-up who uses the
    computer too is left out: the week's page is about the children."""
    first_config = first_name_file().parent.parent
    first_state = Path(os.environ.get("CHARACTEROS_FIRST_STATE") or os.path.expanduser("~/.local/state"))
    pictures = Path(os.environ.get("CHARACTEROS_FIRST_PICTURES") or os.path.expanduser("~/Pictures"))
    found = []
    for number, name in children():
        if kind_of(number, default) == "grownup":
            continue
        if number == "":
            found.append((name, first_state / "characteros", first_config / "characteros", pictures))
        else:
            room = home() / number
            found.append((name, room / "state" / "characteros", room / "config" / "characteros", pictures / f"child-{number}"))
    return found


def add(kind: str = "kid") -> str:
    numbers = [int(n) for n, _ in children() if n]
    number = str(max(numbers, default=1) + 1)
    room = home() / number / "config" / "characteros"
    room.mkdir(parents=True)
    (room / "kind").write_text(("grownup" if kind == "grownup" else "kid") + "\n")
    try:  # the same characters live here to begin with; this child can change who later
        lines = (first_name_file().parent / "cast").read_text().splitlines()
        # ...but not a drawing the first child brought to life (a path of its own): that is theirs.
        (room / "cast").write_text("\n".join(line for line in lines if not line.strip().startswith("/")) + "\n")
    except OSError:
        pass
    return number


def ask(options, sock_path, text="Who is here today?", pad=False) -> str:
    """Put the question on the screen and wait, for as long as it takes, for a press.
    With `pad`, it is a number pad instead, and the answer is the four digits pressed
    ("" if they backed out)."""
    while True:
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(90)
                s.connect(sock_path)
                s.sendall((json.dumps({"cmd": "choose", "text": text, "options": options, "pad": pad}) + "\n").encode())
                reply = json.loads(s.makefile().readline() or "{}")
            if "choice" in reply:
                return reply["choice"]
        except (OSError, ValueError):
            time.sleep(1)


def choose(everyone, house, sock_path, ask=None) -> str:
    """Who is it today? A grown-up's own world has none of the children's limits, so where
    the household has a PIN, choosing a grown-up asks for it."""
    ask = ask or globals()["ask"]
    text = "Who is here today?"
    while True:
        picked = ask([[number or "first", name] for number, name in everyone[:5]], sock_path, text)
        number = "" if picked == "first" else picked
        default = "kid" if house.kid else "grownup"
        if kind_of(number, default) != "grownup" or not house.pin_hash or not house.kid and len(everyone) < 2:
            return number
        if house.pin_matches(ask([], sock_path, f"The grown-ups' PIN, {name_of(number) or 'please'}", True)):
            return number
        text = "Not that one. Who is here today?"


def main():
    if "--add" in sys.argv:
        print(add("grownup" if "--grownup" in sys.argv else "kid"))
    elif "--list" in sys.argv:
        print("\n".join(f"{number}\t{name}" for number, name in children()))
    else:
        everyone = children()
        if len(everyone) < 2:
            print("")
        else:
            from . import household
            print(choose(everyone, household.load(os.environ.get("CHARACTEROS_HOUSEHOLD")),
                         f"{os.environ['XDG_RUNTIME_DIR']}/characteros-stage.sock"))
