"""The Fox dreams (chard/dreams.py): asleep on a grown-up's desk, now and then a small bubble rises from it
with one word in it from what the two of you read today, and fades. Rarely: the first a minute or so after
it falls asleep, then every few minutes. Woken, the dream goes. Drawn by shell/puppet.draw_dream."""
from __future__ import annotations

import random

FIRST = (45.0, 110.0)    # seconds asleep before its first dream
GAP = (170.0, 420.0)     # seconds between one and the next
LASTS = 7.0              # seconds a dream is there, rising in and fading


class Dreaming:
    """The Cast's dreams (mixed into shell/cast.Cast)."""

    def _dream_init(self, rng=None):
        self.dream_words = []    # what it may dream of, newest first (the daemon says)
        self.dream = None        # {"who", "word", "t0", "ends"} while one is there
        self.dream_next = {}     # who -> self.t of its next dream, while it sleeps
        self.dream_rng = rng or random.Random()
        self._dreamt = None      # (the last word: not the same twice running)

    def dream_of(self, words, now=False):
        """What it may dream of. `now`: a sleeping character dreams at once (to see it without waiting)."""
        if words is not None:   # (None: the same as before)
            self.dream_words = [str(w)[:24] for w in words if str(w).strip()][:12]
        if now:
            for who in self.dream_next:
                self.dream_next[who] = self.t

    def _dream_step(self):
        d = self.dream
        if d is not None and self.t >= d["ends"]:
            self.dream = d = None
        if not self.dream_words or self.kid or self.night or self.hidden:
            self.dream_next.clear()
            if d is not None:
                d["ends"] = min(d["ends"], self.t + 0.6)
            return
        for who, actor in self.actors.items():
            asleep = getattr(actor, "anim", "") == "sleep" and actor.on is not None and not actor.held
            if not asleep:
                self.dream_next.pop(who, None)
                if d is not None and d["who"] == who:
                    d["ends"] = min(d["ends"], self.t + 0.4)   # (woken: it goes)
                continue
            due = self.dream_next.get(who)
            if due is None:
                self.dream_next[who] = self.t + self.dream_rng.uniform(*FIRST)
            elif self.t >= due and self.dream is None and not getattr(actor, "bubble", None):
                choices = [w for w in self.dream_words if w != self._dreamt] or self.dream_words
                # (mostly what was read most lately)
                word = choices[min(len(choices) - 1, int(self.dream_rng.random() ** 2 * len(choices)))]
                self._dreamt = word
                self.dream = {"who": who, "word": word, "t0": self.t, "ends": self.t + LASTS}
                self.signals.append({"name": "fox.dreamt", "who": who, "word": word})   # (for the morning)
                self.dream_next[who] = self.t + self.dream_rng.uniform(*GAP)
