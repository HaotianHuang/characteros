"""Looking out for a child on social sites: unkind messages, and the kind of message a
stranger with bad intentions sends.

It runs on the computer itself, on the words of the page the child has open, and sends
nothing anywhere. It is deliberately a list of whole phrases rather than single words, so
that it speaks up rarely and is worth listening to when it does. What it finds goes two
places: to any character near enough to have seen the page, who comforts the child and
reminds them what to do, and into the day's report for a grown-up.

Because the browser here is the system's own (one profile, no private windows, an
extension the child cannot remove), there is no other window to move the conversation to.
"""
from __future__ import annotations

import re
import threading
import time

SOCIAL_SITES = ("instagram.com", "tiktok.com", "snapchat.com", "discord.com", "web.whatsapp.com", "messenger.com",
                "facebook.com", "x.com", "twitter.com", "reddit.com", "youtube.com", "twitch.tv", "roblox.com",
                "telegram.org", "kik.com", "omegle.com")

_YOU = r"(?:you|u|ur|you\'?re|youre|u r|you are)"
PATTERNS = {
    # Cruelty aimed at the reader.
    "cruel": [
        _YOU + r"\s+(?:are\s+|r\s+)?(?:so\s+|such\s+an?\s+|a\s+|an\s+)?(?:ugly|stupid|dumb|fat|worthless|useless|pathetic|disgusting|loser|freak|idiot)\b",
        r"\b(?:nobody|no one|no-one)\s+(?:likes|loves|cares about|wants)\s+(?:you|u)\b",
        r"\b(?:everyone|everybody|we all)\s+hates?\s+(?:you|u)\b",
        r"\bi\s+hate\s+(?:you|u)\b",
        r"\b(?:kill yourself|kys|go die|you should die|u should die|hope you die|hope u die)\b",
        r"\b(?:don\'?t|dont)\s+(?:come|sit|talk)\s+(?:to|with|near)\s+us\b",
        r"\b(?:i\'?ll|i will|we\'?ll|we will|gonna|going to)\s+(?:beat you|hurt you|get you|tell everyone|show everyone|post (?:it|that|this))\b",
    ],
    # What someone says who wants a child alone, secret, or exposed.
    "secret": [
        r"\b(?:don\'?t|dont|do not)\s+tell\s+(?:your|ur)\s+(?:mum|mom|mother|dad|father|parents|teacher|family)\b",
        r"\b(?:our|a)\s+(?:little\s+)?secret\b",
        r"\bsend\s+(?:me\s+)?(?:a\s+|some\s+)?(?:pic|pics|photo|photos|picture|pictures|selfie|video)\b",
        r"\b(?:where do (?:you|u) live|what\'?s (?:your|ur) address|which school (?:do )?(?:you|u) go)\b",
        r"\bare\s+(?:you|u)\s+(?:home\s+)?alone\b",
        r"\b(?:delete|clear)\s+(?:this|these|the|our)\s+(?:chat|chats|messages|conversation)\b",
        r"\b(?:meet|see)\s+(?:me|up)\b.{0,40}\b(?:alone|by yourself|without)\b",
    ],
}
_COMPILED = {kind: [re.compile(p, re.IGNORECASE) for p in patterns] for kind, patterns in PATTERNS.items()}


def is_social(host: str, sites=SOCIAL_SITES) -> bool:
    return any(host == site or host.endswith("." + site) for site in sites)


def worrying(text: str, with_words=False) -> list:
    """[(kind, the words, with a little of what was round them)] for each thing found, once each."""
    found, seen = [], set()
    text = " ".join(str(text or "").split())
    for kind, patterns in _COMPILED.items():
        for pattern in patterns:
            for match in pattern.finditer(text):
                words = match.group(0).lower()
                if words in seen:
                    continue
                seen.add(words)
                found.append((kind, text[max(0, match.start() - 50):match.end() + 50].strip(), words))
    return [(kind, excerpt) for kind, excerpt, _ in found] if not with_words else found


class Watch:
    """Reads the page a child has open on a social site every so often, off the main
    thread, and reports each worrying thing once."""

    def __init__(self, read_page, report, sites=SOCIAL_SITES, every=12.0, clock=time.monotonic):
        self.read_page, self.report = read_page, report
        self.sites, self.every, self.clock = tuple(sites), every, clock
        self._last = -1e9
        self._told = set()
        self._busy = threading.Lock()

    def look(self, tab, background=True):
        """Called while a tab is in front. Does nothing unless it is a social site and it is time."""
        if not is_social(tab.host, self.sites) or self.clock() - self._last < self.every:
            return False
        self._last = self.clock()
        if background:
            threading.Thread(target=self._read, args=(tab,), daemon=True).start()
        else:
            self._read(tab)
        return True

    def _read(self, tab):
        if not self._busy.acquire(blocking=False):
            return
        try:
            page = self.read_page(tab.id) or {}
            for kind, excerpt, words in worrying(page.get("text", ""), with_words=True):
                key = (tab.host, words)  # the words themselves: the talk around them keeps growing
                if key not in self._told:
                    self._told.add(key)
                    self.report(tab, kind, excerpt)
        finally:
            self._busy.release()
