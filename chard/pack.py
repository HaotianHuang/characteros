"""Character packs: a folder with pack.json, persona.md and rules.json."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

# Every permission a pack can ask for, in the words the person granting it will read.
PERMISSIONS = {
    "windows.read": "see which windows are open and where they are",
    "windows.focus": "bring a window to the front",
    "windows.move": "move your windows around",
    "windows.close": "close your windows",
    "browser.tabs.read": "see which websites you have open",
    "browser.tabs.close": "close browser tabs",
    "browser.page.read": "read the page you are looking at",
    "screen.see": "look at your screen",
    "network.block": "block a website for a while, up to the limit you set",
    "cloud.model": "send what it notices to an AI service on the internet, to decide what to say",
    "memory.keep": "remember you from one day to the next, on this computer",
    "browser.open": "open a page in your browser, when you ask it to show you something",
}
KNOWN_PERMISSIONS = frozenset(PERMISSIONS)
# What leaves the computer or looks closely at what is on it. For a child's account these
# are off unless a grown-up has turned them on.
SENSITIVE = frozenset({"cloud.model", "browser.page.read", "screen.see"})

# Step name -> permission it needs (None: presence only, always allowed).
STEPS = {
    "say": None,
    "anim": None,
    "wait": None,
    "walk_to": None,
    "walk_home": None,
    "walk_to_window": "windows.read",
    "focus_window": "windows.focus",
    "drag_window": "windows.move",
    "close_window": "windows.close",
    "focus_work": "windows.focus",
    "fetch_work": "windows.move",  # drag the work window to the middle, then focus it
    "give_back": "windows.move",   # a window they handed it, ridden back to where they had it
    "bring_work": "windows.focus",  # bring back what they were working on: its tab, or its window
    "close_tab": "browser.tabs.close",
    "block_site": "network.block",
    "think": "cloud.model",
    "remember": None,
    "announce": None,  # tell the other characters what you are doing
    "approach": None,  # go and stand next to the character this event came from
    "wander": None,    # stroll to a random spot
    "look_at_window": "windows.read",  # turn toward the window you are using
    "hop_on_window": "windows.read",  # climb onto a window, any window
    "emote": None,     # hearts and the like
    "sound": None,     # a little noise: pet, thrown, eat, notice, hop
    "hop": None,       # a happy jump on the spot
    "set_home": None,  # wherever it is standing becomes home
    "nudge": None,     # knock the ball back toward the middle; the rule stops if it cannot
    "take": None,      # pick up (eat) a treat; the rule stops if someone else got it
    "wait_for": None,  # pause until something happens to it (say, a pet), or a timeout
    "take_topic": "browser.tabs.read",  # keep what the page in front is about, to bring up later
    "confide": None,    # they told it something a grown-up should know (sad, scared, someone was mean): note it for the week's page
    "take_nickname": None,  # they just gave it a name of their own ("I'll call you Rusty")
    "take_like": None,  # they just said something they like ("I like dinosaurs"): it remembers
    "take_name": None,  # they just said what to call them ("my name is Sam"): keep it
    "ask_name": None,  # ask what to call the user, and keep the answer on this computer
    "walk_to_dock": None,  # go and stand by the dock's buttons
}
# Condition -> the sense it needs.
CONDITIONS = {"app_id": "windows.read", "title_contains": "windows.read", "host": "browser.tabs.read",
              "strikes_today": None,
              "hours": None,  # [from, to) on the clock, e.g. [22, 7] for late at night
              "mood": None,        # "playful", "sleepy" or "curious": how it happens to feel today
              "knows": None,       # it has this to go on: "favourite", "a_like", "untried", "name"
              "away_days": None,   # [2, null]: it last saw anybody at least two days ago
              "remembered": None,  # {"pet": 25}: exactly that many such moments so far; or [low, high]
              "said_contains": None}  # words (any of them) in what the user just said to it  # [min, max] strikes already recorded for this site today
# "chance": for an idle rule, its weight against the others; for any other rule, the
# probability (0 to 1) that it fires at all.
# "interruptible": the rule is only passing time (a long nap) and anything the character
# has a rule for may cut it short.
RULE_KEYS = frozenset({"on", "if", "after", "chance", "every", "interruptible", "do"})


class PackError(Exception):
    pass


@dataclass(frozen=True)
class Pack:
    id: str
    name: str
    persona: str
    permissions: frozenset
    rules: tuple
    body: dict
    settings: dict
    path: Path
    senses: dict = None  # e.g. {"sight": 400}: how far it sees, in px; absent means everything
    audience: str = "everyone"  # "grownup": not for a child's account


def step_kind(step: dict) -> str:
    kinds = [k for k in step if k in STEPS]
    if len(kinds) != 1:
        raise PackError(f"step must name exactly one action: {step!r}")
    return kinds[0]


def _read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        raise PackError(f"missing {path.name} in {path.parent}")
    except ValueError as e:
        raise PackError(f"{path}: {e}")


def load_pack(path) -> Pack:
    path = Path(path)
    manifest = _read_json(path / "pack.json")
    for key in ("id", "name", "permissions"):
        if key not in manifest:
            raise PackError(f"pack.json is missing '{key}'")
    permissions = frozenset(manifest["permissions"])
    unknown = permissions - KNOWN_PERMISSIONS
    if unknown:
        raise PackError(f"unknown permissions: {sorted(unknown)}")

    rules = _read_json(path / "rules.json")
    for rule in rules:
        _check_rule(rule, permissions)

    settings_file = path / "settings.json"
    settings = _read_json(settings_file) if settings_file.exists() else {}
    persona_file = path / "persona.md"
    persona = persona_file.read_text() if persona_file.exists() else ""
    return Pack(
        id=manifest["id"],
        name=manifest["name"],
        persona=persona,
        permissions=permissions,
        rules=tuple(rules),
        body=manifest.get("body", {}),
        settings=settings,
        senses=manifest.get("senses"),
        audience=manifest.get("audience", "everyone"),
        path=path,
    )


def _check_rule(rule: dict, permissions: frozenset) -> None:
    extra = set(rule) - RULE_KEYS
    if extra or "on" not in rule or "do" not in rule:
        raise PackError(f"bad rule (needs 'on' and 'do', extra keys {sorted(extra)}): {rule!r}")
    needed = set()
    cond = rule.get("if", {})
    if set(cond) - set(CONDITIONS):
        raise PackError(f"unknown condition in rule: {sorted(set(cond) - set(CONDITIONS))}")
    needed.update(CONDITIONS[key] for key in cond if CONDITIONS[key])
    for step in rule["do"]:
        perm = STEPS[step_kind(step)]
        if perm:
            needed.add(perm)
    missing = needed - permissions
    if missing:
        raise PackError(
            f"rule on '{rule['on']}' uses {sorted(missing)} but the pack does not request it"
        )
