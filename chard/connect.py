"""Connecting the Fox's minds, in a terminal: TypeSafe's Jev first (how it reads what is in front
of it, in a fifth of a second), then whichever AI they like for its words.

  python3 -m chard.connect               everything, step by step
  python3 -m chard.connect typesafe      only the TypeSafe key
  python3 -m chard.connect openai        only the words, from that service (anthropic, openai,
                                         gemini, openrouter, ollama, other)

Keys are typed where they are not shown and kept in ~/.config/characteros/env, readable only by
this account; the session reads that file each time the characters start (desktop/start.sh).
Run from the Mac as ./vm/set-key.sh, or from the settings card's "AI key".
"""
from __future__ import annotations

import argparse
import getpass
import os
import subprocess
import sys
from pathlib import Path

from chard.brain import DEFAULT_MODEL, FAST_MODEL, PROVIDERS

ORDER = ["anthropic", "openai", "gemini", "openrouter", "ollama", "other"]
WHERE_KEYS = {"typesafe": "console.typesafe.ai", "anthropic": "console.anthropic.com", "openai": "platform.openai.com/api-keys",
              "gemini": "aistudio.google.com/apikey", "openrouter": "openrouter.ai/keys"}
SHOWN = 30   # models listed at once; more are narrowed by a few letters of the name


def env_file(config: str = None) -> Path:
    base = config or os.environ.get("CHARACTEROS_FIRST_CONFIG") or os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "characteros" / "env"


def read_env(path: Path) -> dict:
    values = {}
    if path.exists():
        for line in path.read_text().splitlines():
            name, sep, value = line.strip().removeprefix("export ").partition("=")
            if sep and name.isidentifier():
                values[name] = value.strip().strip("'\"")
    return values


def save_env(path: Path, changes: dict) -> None:
    """Only the lines named in `changes` are replaced (None removes one): any other key there is kept."""
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = [line for line in (path.read_text().splitlines() if path.exists() else [])
            if line.partition("=")[0].removeprefix("export ").strip() not in changes]
    kept += [f"{name}={value}" for name, value in changes.items() if value is not None]
    new = path.with_suffix(".new")
    old = os.umask(0o077)
    try:
        new.write_text("\n".join(kept) + "\n")
    finally:
        os.umask(old)
    os.chmod(new, 0o600)
    new.replace(path)


def choose(names: list, ask=input, say=print, allow_none: str = "") -> str:
    """A model from the service's list: by number, or by typing part of its name to narrow the
    list (or the whole name of one not listed). Enter alone: `allow_none` if offered, else ask again."""
    showing = names
    while True:
        for n, name in enumerate(showing[:SHOWN], 1):
            say(f"    {n:2}. {name}")
        if len(showing) > SHOWN:
            say(f"    ... and {len(showing) - SHOWN} more: type a few letters of the name to narrow the list")
        typed = ask(f"  Which one?{' (Enter for ' + allow_none + ')' if allow_none else ''} ").strip()
        if not typed:
            if allow_none:
                return ""
            continue
        if typed.isdigit() and 1 <= int(typed) <= min(len(showing), SHOWN):
            return showing[int(typed) - 1]
        if typed in names:
            return typed
        narrowed = [n for n in names if typed.lower() in n.lower()]
        if narrowed:
            showing = narrowed
        else:
            if ask(f"  '{typed}' is not in the list. Use it anyway? [y/N] ").strip().lower().startswith("y"):
                return typed
            showing = names


def connect_typesafe(saved: dict, ask=input, secret=getpass.getpass, say=print) -> dict:
    say("\n  1. TypeSafe's Jev: how the Fox reads what is in front of it, in a fifth of a second.")
    say(f"     Its body reacts to the page you open before you ask anything. Keys: {WHERE_KEYS['typesafe']}")
    if saved.get("TYPESAFE_API_KEY"):
        say("     A key is already saved: press Enter to keep it.")
    key = secret("     Paste your TypeSafe key and press Enter (it won't be shown; Enter alone to skip): ").strip()
    return {"TYPESAFE_API_KEY": key} if key else {}


def connect_words(saved: dict, chosen: str = None, ask=input, secret=getpass.getpass, say=print, models=None) -> dict:
    """The AI that says the Fox's words: which service, its key, its models. Returns the changes."""
    say("\n  2. The Fox's words: any AI you like. Pick one:")
    current = saved.get("CHARACTEROS_BRAIN") or ("anthropic" if saved.get("ANTHROPIC_API_KEY") else "")
    if chosen is None:
        for n, p in enumerate(ORDER, 1):
            say(f"    {n}. {PROVIDERS[p]['name']}{'   (now)' if p == current else ''}")
        say(f"    {len(ORDER) + 1}. None for now: the Fox lives on the screen without words")
        typed = ask("  Number: ").strip()
        if not typed.isdigit() or not 1 <= int(typed) <= len(ORDER):
            say("  No words model: nothing changed.")
            return {}
        chosen = ORDER[int(typed) - 1]
    preset = PROVIDERS[chosen]
    changes = {"CHARACTEROS_BRAIN": chosen}

    url = preset.get("url", "")
    if chosen in ("ollama", "other"):
        hint = " (Ollama on your Mac: install it from ollama.com, then `ollama pull` a model)" if chosen == "ollama" else ""
        typed = ask(f"  Its address{hint} [{saved.get('CHARACTEROS_BRAIN_URL') or url}]: ").strip()
        url = typed or saved.get("CHARACTEROS_BRAIN_URL") or url
        changes["CHARACTEROS_BRAIN_URL"] = url
    else:
        changes["CHARACTEROS_BRAIN_URL"] = None

    key_name = "ANTHROPIC_API_KEY" if chosen == "anthropic" else "CHARACTEROS_BRAIN_KEY"
    key = ""
    if not preset.get("no_key"):
        where = f" Keys: {WHERE_KEYS[chosen]}." if chosen in WHERE_KEYS else ""
        same = saved.get(key_name) and (chosen == "anthropic" or saved.get("CHARACTEROS_BRAIN") == chosen)
        if same:
            say("  A key for it is already saved: press Enter to keep it.")
        key = secret(f"  Paste your {preset['name']} key and press Enter (it won't be shown).{where} ").strip()
        if key:
            changes[key_name] = key
        elif same:
            key = saved[key_name]
        elif chosen != "other":
            say("  No key: nothing changed.")
            return {}
    if chosen != "anthropic":
        changes.setdefault("CHARACTEROS_BRAIN_KEY", key or None)

    if chosen == "anthropic":
        main = ask(f"  Model for its words [{DEFAULT_MODEL}]: ").strip() or DEFAULT_MODEL
        fast = ask(f"  A small fast model for its first word, while it thinks [{FAST_MODEL}] (or 'none'): ").strip() or FAST_MODEL
        changes.update(CHARACTEROS_BRAIN_MODEL=None if main == DEFAULT_MODEL else main,
                       CHARACTEROS_FAST_MODEL=None if fast == FAST_MODEL else ("off" if fast == "none" else fast))
        return changes

    names = []
    try:
        if models is not None:
            names = models(url, key)
        else:
            from chard.openai_compat import OpenAICompat
            names = OpenAICompat(url, key).models()
    except Exception as e:   # (the list is a help, not a need: the name can be typed)
        say(f"  Couldn't list its models ({type(e).__name__}: {str(e)[:120]}). Type a model's name instead.")
    if names:
        say("  Its models. The one for the Fox's words (a capable one; it can see pictures if the model can):")
        main = choose(names, ask=ask, say=say)
        say("  And a small, fast one for its first word while the other thinks (optional):")
        fast = choose(names, ask=ask, say=say, allow_none="none")
    else:
        main = ""
        while not main:
            main = ask("  The model's name: ").strip()
        fast = ask("  A small fast model for its first word (Enter for none): ").strip()
    changes.update(CHARACTEROS_BRAIN_MODEL=main, CHARACTEROS_FAST_MODEL=fast or "off")
    return changes


def try_it(env: dict, say=print) -> bool:
    """One short question to the chosen model, so a wrong key or name shows now, not later."""
    names = ("CHARACTEROS_BRAIN", "CHARACTEROS_BRAIN_URL", "CHARACTEROS_BRAIN_KEY", "CHARACTEROS_BRAIN_MODEL",
             "CHARACTEROS_FAST_MODEL", "ANTHROPIC_API_KEY")
    before = {n: os.environ.get(n) for n in names}
    try:
        for n in names:
            os.environ.pop(n, None)
            if env.get(n):
                os.environ[n] = env[n]
        from chard.brain import new_brain
        brain = new_brain(timeout=60.0)
        if brain.disabled:
            say(f"  Not ready: {brain.disabled}")
            return False
        said, _ = brain.remark("A small, friendly pixel fox who lives on the desktop.",
                               "Say hello to the person who has just set you up, in a few words.", {})
        say(f"  The Fox ({brain.model}) says: {said}" if said else "  No answer came back: check the key and the model's name.")
        return bool(said)
    finally:
        for n, v in before.items():
            os.environ.pop(n, None)
            if v is not None:
                os.environ[n] = v


def main(argv=None):
    parser = argparse.ArgumentParser(description="Connect the Fox's minds: TypeSafe first, then any AI for its words.")
    parser.add_argument("only", nargs="?", choices=["typesafe"] + ORDER, help="set up only this one")
    parser.add_argument("--config", help="the config folder (default: XDG_CONFIG_HOME or ~/.config)")
    parser.add_argument("--restart", action="store_true", help="restart the characters afterwards, so they use it at once")
    args = parser.parse_args(argv)
    path = env_file(args.config)
    saved = read_env(path)
    changes = {}
    if args.only in (None, "typesafe"):
        changes.update(connect_typesafe(saved))
    if args.only != "typesafe":
        changes.update(connect_words(saved, chosen=args.only))
    if not changes:
        print("\n  Nothing changed.")
        return 0
    save_env(path, changes)
    print(f"\n  Saved in {path} (readable only by you; any other keys there kept).")
    if "CHARACTEROS_BRAIN" in changes and input("  Try it now with one short question? [Y/n] ").strip().lower() in ("", "y", "yes"):
        try_it(read_env(path))
    if args.restart:
        subprocess.run(["pkill", "-f", "python3 -m [c]hard .*watch"], check=False)   # (the daemon, not this)
        print("  Waking the characters up again...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
