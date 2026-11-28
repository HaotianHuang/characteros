"""What to call the person at the computer. One line in the user's own config, asked for
once by whichever character welcomes them. It is used in the characters' written lines
and is never sent to an AI service."""
from __future__ import annotations

import os
import re
from pathlib import Path


def name_file() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return Path(config) / "characteros" / "name"


def tidy(text: str) -> str:
    """A first name out of whatever was typed: letters only, capitalised, not too long."""
    words = re.findall(r"[^\W\d_]+(?:[\'-][^\W\d_]+)*", str(text))
    lead = [w for w in words if w.lower().replace("'", "") not in ("my", "name", "is", "i", "am", "im", "it", "its", "call", "me", "hi", "hello", "they", "called", "please", "the", "fox", "bunny", "pup", "owl", "cat")]
    first = (lead or words or [""])[0][:20]
    return first[:1].upper() + first[1:]


def kind_file() -> Path:
    return name_file().parent / "kind"


def kind(default: str = "") -> str:
    """"kid" or "grownup" for whoever is at the computer today, if they were added as one or
    the other (chard/children.py); else `default`, which is what the computer as a whole is for."""
    try:
        said = kind_file().read_text().strip()
    except OSError:
        said = ""
    return said if said in ("kid", "grownup") else default


def get_name(path=None) -> str:
    try:
        return tidy(Path(path or name_file()).read_text())
    except OSError:
        return ""


def set_name(text: str, path=None) -> str:
    name = tidy(text)
    target = Path(path or name_file())
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(name + "\n")
    return name
