"""What this child spends their time on, kept by the system itself.

An app could only know what happens inside it. The desktop knows which window was in
front every second of the day, so this is a true map of a child's week: how long on
drawing, on learning games, on writing, on which websites, and how many pictures they
made. It never leaves the computer. The characters use it to stop being strangers
("More drawing today?", "You have not written a story this week") and a grown-up reads
it in the weekly report.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from pathlib import Path

DAY = 86400
# dock id -> (what doing it is called, in a sentence)
ACTIVITIES = {"draw": "drawing", "write": "writing", "learn": "learning games", "web": "looking things up", "files": "tidying files"}
SUGGESTABLE = ("draw", "write", "learn")  # what a character may nudge towards
KEEP_DAYS = 60


LEARNING_SITES = ("wikipedia.org", "khanacademy.org", "kiddle.co", "scratch.mit.edu", "nasa.gov", "pbskids.org",
                  "kids.nationalgeographic.com", "nationalgeographic.com", "bbc.co.uk", "duolingo.com", "britannica.com",
                  "docs.google.com", "abc.net.au", "code.org", "ducksters.com")
VIDEO_SITES = ("youtube.com", "youtubekids.com", "vimeo.com", "twitch.tv", "netflix.com")
SEARCH_SITES = ("google.com", "kiddle.co", "bing.com", "duckduckgo.com", "search.brave.com", "ecosia.org")
_NOT_A_TOPIC = {"", "home", "youtube", "instagram", "x", "google", "khan academy", "new tab", "login", "log in", "sign in",
                "sign-in", "search", "main page", "google docs", "scratch", "wikipedia", "facebook", "tiktok", "chat"}


def topic_of(url: str, title: str) -> str:
    """What a page is about, in a word or three, from what was searched for or its title:
    "Volcano - Simple English Wikipedia" -> "Volcano". "" when there is nothing to go on."""
    from urllib.parse import parse_qs, urlsplit
    query = parse_qs(urlsplit(url).query)
    for key in ("q", "search_query", "query"):
        if query.get(key) and query[key][0].strip():
            return " ".join(query[key][0].split())[:40]
    title = re.sub(r"^\(\d+\+?\)\s*", "", title or "")           # "(3) Inbox"
    first = re.split(r"\s+[-|–—:•·/]\s+|\s*\|\s*|:\s+", title.strip(), maxsplit=1)[0].strip()
    first = re.sub(r"[\[(][^\])]*[\])]", " ", first)                                    # "(Official Video)", "[HD]"
    first = re.sub(r"\b(?:\d+\s?fps|[48]k|u?hd|\d{3,4}p|official(?: video| trailer)?|full movie|lyrics)\b", " ", first, flags=re.I)
    first = " ".join(first.split()).strip(" -|:,")
    if first.lower() in _NOT_A_TOPIC or len(first) < 3:
        return ""
    return " ".join(first.split()[:5])[:40]


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "interests.json"


def _span(seconds: float) -> str:
    minutes = int(round(seconds / 60))
    hours, rest = divmod(minutes, 60)
    return f"{hours}h {rest}m" if hours and rest else f"{hours}h" if hours else f"{rest}m"


class Interests:
    def __init__(self, path=None, clock=time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self.days = {}  # "2026-11-22" -> {"apps": {dock id: seconds}, "sites": {host: seconds}, "made": pictures}
        if self.path:
            try:
                self.days = json.loads(self.path.read_text()).get("days", {})
            except (OSError, ValueError):
                pass

    def _today(self):
        key = time.strftime("%Y-%m-%d", time.localtime(self.clock()))
        return self.days.setdefault(key, {"apps": {}, "sites": {}, "made": 0})

    def add(self, app=None, host=None, seconds=1.0):
        """A second (or so) with this app in front, on this site if it is the browser."""
        today = self._today()
        if app:
            today["apps"][app] = today["apps"].get(app, 0) + seconds
        if host:
            today["sites"][host] = today["sites"].get(host, 0) + seconds

    def today(self) -> dict:
        """Where today went on this computer, in whole minutes: {"in": {app: minutes}, "on": {site: minutes}}."""
        day = self._today()
        return {"in": {a: round(s / 60) for a, s in sorted(day["apps"].items(), key=lambda kv: -kv[1]) if s >= 60},
                "on": {h: round(s / 60) for h, s in sorted(day["sites"].items(), key=lambda kv: -kv[1])[:12] if s >= 60}}

    def earn(self, minutes: int):
        """Extra minutes for today's limited sites, earned (by seeing homework time through)."""
        today = self._today()
        today["earned"] = today.get("earned", 0) + minutes

    def earned_today(self) -> int:
        return self._today().get("earned", 0)

    def site_seconds_today(self, site: str) -> float:
        """Seconds today on a site, counting every address under it (www., m., music. ...)."""
        return sum(seconds for host, seconds in self._today()["sites"].items() if host == site or host.endswith("." + site))

    def looked_at(self, topic: str):
        """Something they searched for or read about today (kept once)."""
        topics = self._today().setdefault("topics", [])
        if topic and topic.lower() not in (t.lower() for t in topics) and len(topics) < 40:
            topics.append(topic)

    def topics(self, days=7) -> list:
        since = time.strftime("%Y-%m-%d", time.localtime(self.clock() - (days - 1) * DAY))
        found = []
        for day in sorted(self.days, reverse=True):
            if day >= since:
                found += [t for t in self.days[day].get("topics", []) if t.lower() not in (f.lower() for f in found)]
        return found

    def made_a_picture(self):
        self._today()["made"] += 1

    def save(self):
        if not self.path:
            return
        oldest = time.strftime("%Y-%m-%d", time.localtime(self.clock() - KEEP_DAYS * DAY))
        self.days = {day: data for day, data in self.days.items() if day >= oldest}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"days": self.days}))
        except OSError:
            pass

    def week(self, days=7):
        """(seconds per app, seconds per site, pictures made) over the last `days` days."""
        since = time.strftime("%Y-%m-%d", time.localtime(self.clock() - (days - 1) * DAY))
        apps, sites, made = Counter(), Counter(), 0
        for day, data in self.days.items():
            if day >= since:
                apps.update(data.get("apps", {}))
                sites.update(data.get("sites", {}))
                made += data.get("made", 0)
        return apps, sites, made

    def favourite(self):
        """The dock id of what they have done most this week, once it is at least five minutes."""
        apps = self.week()[0]
        best = max((a for a in apps if a in ACTIVITIES and a != "files"), key=lambda a: apps[a], default=None)
        return best if best and apps[best] >= 300 else None

    def untried(self):
        """Something good they have hardly touched this week, to suggest: a dock id or None.
        Only once there is a week to speak of (they have a favourite), and never the favourite."""
        apps, favourite = self.week()[0], self.favourite()
        if not favourite:
            return None
        rest = [a for a in SUGGESTABLE if a != favourite and apps.get(a, 0) < 120]
        return min(rest, key=lambda a: apps.get(a, 0), default=None)

    def lines(self) -> list:
        """The week in a few plain lines, for a grown-up."""
        apps, sites, made = self.week()
        known = [(a, s) for a, s in apps.most_common() if a in ACTIVITIES and s >= 60]
        if not known and not made and not self.topics():
            return ["This week: too soon to say what they like."]
        out = []
        if known:
            parts = [f"{ACTIVITIES[a]} ({_span(s)})" for a, s in known[:4]]
            out.append("This week, mostly " + ", then ".join(parts) + ".")
        if made:
            out.append(f"Pictures made: {made}.")
        top = [(h, s) for h, s in sites.most_common(5) if s >= 60]
        if top:
            out.append("On the web: " + ", ".join(f"{h} ({_span(s)})" for h, s in top) + ".")
        looked = self.topics()
        if looked:
            out.append("Looked up or read about: " + ", ".join(looked[:10]) + ".")
        untried = self.untried()
        if untried:
            out.append(f"Hardly any {ACTIVITIES[untried]} this week; the characters will suggest it.")
        return out
