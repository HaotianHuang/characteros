#!/usr/bin/env python3
"""One quick first thought and one streamed turn, against the real AI service, with timings:
does System 1 (the small fast model) answer; does getting ready while they type (a request
for no reply, max_tokens 0) work; is the considered answer's "say" heard before the rest of its
step has come; and are the turn's standing instructions, and a page's long words, read from the
cache the second time? About four cents.

  limactl shell characteros python3 vm/try-brain.py

The key is taken the way the session takes it (desktop/start.sh): from ANTHROPIC_API_KEY, or
the saved ~/.config/characteros/env. Nothing of it is printed.
"""
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))


def load_key():
    saved = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "characteros" / "env"
    if os.environ.get("ANTHROPIC_API_KEY") or not saved.exists():
        return
    for line in saved.read_text().splitlines():
        name, eq, value = line.strip().removeprefix("export ").partition("=")
        if eq and name.isidentifier():
            os.environ.setdefault(name, value.strip().strip("'\""))


def cache(usage):
    if usage is None:
        return "?"
    return (f"{getattr(usage, 'cache_read_input_tokens', 0) or 0} tokens from the cache, "
            f"{getattr(usage, 'cache_creation_input_tokens', 0) or 0} kept for next time, {usage.input_tokens} read afresh")


def main():
    load_key()
    from chard.brain import Brain
    from chard.company import FIRST_WORD
    from chard.pilot import SAY_WORDS, SYSTEM_DEEDS, TEMPERS, TURN
    brain = Brain(timeout=30)
    temper = TEMPERS["companion"][1]
    seen = {"they_said": "haha look at this heron",
            "in_the_browser": {"on_their_screen_now": ["The heron waits an hour for one fish, then strikes in a blink."],
                               "videos": [{"what": "a heron catching a fish", "times_round": 4}]}}
    started = time.monotonic()
    ready = brain.warm(FIRST_WORD.format(temper=temper), quick=True)   # (as when the box to type in opens)
    print(f"the fast model got ready (nothing asked): {'yes' if ready else 'no'} in {time.monotonic() - started:.2f}s")
    started = time.monotonic()
    first = []
    reply = brain.quick(FIRST_WORD.format(temper=temper), "Their words have just arrived: your first thought.", seen, max_tokens=200, timeout=8,
                        on_say=lambda say: first.append((time.monotonic() - started, say)))
    if first:   # (streamed: its first word, the moment it came, before the rest of the reply)
        print(f"  its first word came after {first[0][0]:.2f}s: {first[0][1]!r}")
    print(f"quick first thought ({brain.fast_model or 'off'}): {time.monotonic() - started:.2f}s  {reply!r}")
    print("  read:", cache(brain.last_usage))
    system = TURN.format(w=1280, h=800, words=SAY_WORDS, deeds=", ".join(SYSTEM_DEEDS), temper=temper,
                         tempers=", ".join(f'"{k}" ({name})' for k, (name, _h) in TEMPERS.items()))
    started = time.monotonic()
    ready = brain.warm(system, effort="medium")   # (as when the box to type in opens)
    print(f"got ready (nothing asked): {'yes' if ready else 'no'} in {time.monotonic() - started:.2f}s")
    page = " ".join(f"Paragraph {n}: the grey heron stands in the shallows, still for an hour, and strikes in a fifth of a second." for n in range(120))
    seen = {"they_said": "add a few lines to the end of my diary about the heron", "their_writing": "Dear diary,\nToday I went to the river.",
            "page": {"url": "https://example.org/herons", "text": page}, "screenshot": "none this step: you have the words instead"}
    steady = ("page.text",)   # (as a turn sends a page's long words: first, kept for the next question)
    started, early = time.monotonic(), []
    reply = brain.think(system, "Take the first step.", seen, effort="medium", max_tokens=4000, timeout=60, steady=steady,
                        on_say=lambda say, do: early.append((time.monotonic() - started, say, do)))
    total = time.monotonic() - started
    if early:
        print(f"considered turn: said {early[0][1]!r} ({early[0][2]}) at {early[0][0]:.2f}s, whole step at {total:.2f}s")
    else:
        print(f"considered turn: nothing heard early; whole reply at {total:.2f}s")
    print("reply:", (reply or "")[:400])
    print("  read:", cache(brain.last_usage))
    started = time.monotonic()
    again = brain.think(system, "Take the first step.", dict(seen, they_said="and one more line about the river"),
                        effort="medium", max_tokens=600, timeout=60, steady=steady)   # (the page's words: from the cache too)
    print(f"a second turn soon after: {time.monotonic() - started:.2f}s, read: {cache(brain.last_usage)}" if again else "a second turn: no answer")
    if brain.disabled:
        print("brain is off:", brain.disabled)
    return 0 if reply else 1


if __name__ == "__main__":
    sys.exit(main())
