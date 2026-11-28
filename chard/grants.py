"""What the user allowed each installed character to do.

  ~/.config/characteros/grants.json:  {"fox": ["windows.read", "memory.keep"], ...}

Until that file exists (a developer's checkout, a test), every character gets what it
asks for. Once it exists, a character that was never installed gets nothing.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .pack import PERMISSIONS


def default_path() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return Path(config) / "characteros" / "grants.json"


def load(path=None):
    """{pack id: set of permissions}, or None if nothing has ever been installed."""
    try:
        return {k: frozenset(v) for k, v in json.loads(Path(path or default_path()).read_text()).items()}
    except (OSError, ValueError):
        return None


def save(pack_id, permissions, path=None):
    path = Path(path or default_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    grants = {k: sorted(v) for k, v in (load(path) or {}).items()}
    grants[pack_id] = sorted(permissions)
    path.write_text(json.dumps(grants, indent=2) + "\n")


def allowed(pack, grants, withheld=frozenset(), denied=frozenset()) -> frozenset:
    """What this character may do: what it asked for, that the user granted, and that
    this household does not withhold."""
    granted = pack.permissions if grants is None else pack.permissions & grants.get(pack.id, frozenset())
    return frozenset(granted) - withheld - frozenset(denied)


def ask(pack, household, answer=input, say=print) -> frozenset:
    """Walk the user through what a character wants. Returns what they allowed."""
    say(f"{pack.name} would like to:")
    wants = sorted(pack.permissions)
    off_limits = household.withheld()
    for i, name in enumerate(wants, 1):
        note = "   (needs a grown-up to switch on)" if name in off_limits else ""
        say(f"  {i}. {PERMISSIONS[name]}{note}")
    grantable = [n for n in wants if n not in off_limits]
    if not wants:
        say("  nothing. It only lives on your screen.")
        return frozenset()
    reply = answer("Allow all of these? [Y]es / [n]o / or numbers to allow, e.g. 1 3: ").strip().lower()
    if reply in ("", "y", "yes"):
        return frozenset(grantable)
    if reply in ("n", "no"):
        return frozenset()
    picked = {int(tok) for tok in reply.replace(",", " ").split() if tok.isdigit()}
    return frozenset(n for i, n in enumerate(wants, 1) if i in picked and n in grantable)
