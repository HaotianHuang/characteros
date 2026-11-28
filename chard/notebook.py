"""The notebook: what you and your companion have been reading and thinking about.

A commonplace book the companion keeps for the two of you, on this computer: the pages you
stayed on long enough to have read, what you said to it, and what it said that was worth
keeping. It is what lets it pick up on Thursday a question you left open on Monday, and it
is yours to read: say "notebook" to it, or press the notebook on the dock.

One JSON object a line in ~/.local/state/characteros/notebook.jsonl:
  {"ts": 1795339541.8, "kind": "read", "text": "The Library of Babel", "url": "https://..."}
  {"ts": ..., "kind": "you", "text": "i think the argument about tails is circular"}
  {"ts": ..., "kind": "owl", "text": "It is circular only if ...", "about": "The Library of Babel"}
"""
from __future__ import annotations

import html
import json
import os
import time
import zlib
import re
from pathlib import Path

# Talk about working the screen or the state a page was in, not about what is on it: no margin note another day.
SCREEN_TALK = re.compile(r"\b(click|press|tap|type (it|its|in|the)|button|the box|dropdown|drop-down|menu|top (right|left)|"
                         r"bottom (right|left)|scroll|magnifying glass|search box|address bar|tab\b|loading|loaded|"
                         r"(page|it)('s| is) (blank|empty)|nothing('s| has) been written)", re.I)

# A site's feed or front page ("Home / X", "(3) Home", "YouTube"): what is on it is new each time, so
# what was said there another day is about posts long gone, and is never brought back in its margin.
A_FEED = re.compile(r"^(\(\d+\)\s*)?((home|feed|explore|notifications|for you|following|timeline|front page|popular|"
                    r"trending|news ?feed|subscriptions|latest|top stories)\b.*|x|twitter|youtube|facebook|instagram|"
                    r"linkedin|bluesky|threads|tiktok|mastodon|hacker news|reddit\b.*)$", re.I)

KINDS = ("read", "you", "owl", "letter", "found", "night")   # (found: what the Fox brought back from its room;
# night: the Fox's own night, one a night: a shooting star, what it dreamt of)
KEEP = 4000   # entries; the oldest fall off the end of a long life


def clean_title(title: str) -> str:
    """A page's title without the site's name tacked on the end ("... - Wikipedia")."""
    for mark in (" - ", " | ", " \u2014 ", " \u2013 ", " \u00b7 "):
        head, found, tail = str(title).rpartition(mark)
        if found and len(head) >= 12 and len(tail) <= 40:
            title = head
            break
    return str(title).strip()[:160]


PHASES = ("new moon", "waxing crescent", "first quarter", "waxing gibbous", "full moon", "waning gibbous",
          "last quarter", "waning crescent")


def phase_name(phase: float) -> str:
    """The moon's phase in words: 0.5 is "full moon"."""
    return PHASES[int((phase * 8 + 0.5) % 8)]


def moon_drawn(when: float, south: bool = None, cells: int = 11) -> str:
    """That night's moon as it was, a small pixel drawing (inline SVG) for a night in the notebook: lit where the
    sun lit it, seen the right way up for this side of the world (chard/skyart.moon_lit)."""
    from .skyart import moon_lit, moon_phase, southern
    south = southern() if south is None else south
    phase, dots = moon_phase(when), []
    for j in range(cells):
        for i in range(cells):
            u, v = (i + 0.5) / cells * 2 - 1, (j + 0.5) / cells * 2 - 1
            if u * u + v * v <= 1:
                dots.append(f'<rect x="{i + 1}" y="{j + 1}" width="1" height="1" '
                            f'fill="{"#efe6c4" if moon_lit(u, v, phase, south) else "#4b4566"}"/>')
    name, side = phase_name(phase), cells + 2
    return (f'<svg class="moon" viewBox="0 0 {side} {side}" width="20" height="20" shape-rendering="crispEdges" role="img" '
            f'aria-label="{name}"><title>{name}</title><rect width="{side}" height="{side}" rx="2" fill="#2c2840"/>'
            f'{"".join(dots)}</svg>')


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "notebook.jsonl"


class Notebook:
    def __init__(self, path=None, clock=time.time):
        self.path = Path(path) if path else None   # None: kept only while it runs (tests)
        self.clock = clock
        self.rows = []
        self.closed = set()   # margin notes they closed (by when they were said): never brought back again
        try:
            if self.path is not None and self.closed_path.exists():
                self.closed = {float(ts) for ts in json.loads(self.closed_path.read_text())}
        except (OSError, ValueError, TypeError):
            self.closed = set()
        if self.path and self.path.exists():
            for line in self.path.read_text().splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("kind") in KINDS and row.get("text"):
                    self.rows.append(row)

    def add(self, kind: str, text: str, about: str = "", url: str = "") -> bool:
        """Write something down. The same thing twice running is written once."""
        text = " ".join(str(text).split())[:2400 if kind in ("letter", "found") else 600]
        if kind not in KINDS or not text:
            return False
        if kind == "read":   # a page read again today is not a new entry
            day = time.strftime("%Y-%m-%d", time.localtime(self.clock()))
            if any(r["kind"] == "read" and (r.get("url") == url if url else r["text"] == text)
                   and time.strftime("%Y-%m-%d", time.localtime(r["ts"])) == day for r in self.rows[-200:]):
                return False
        elif self.rows and self.rows[-1]["kind"] == kind and self.rows[-1]["text"] == text:
            return False
        row = {"ts": round(self.clock(), 1), "kind": kind, "text": text}
        if about:
            row["about"] = clean_title(" ".join(str(about).split()))
        if url:
            row["url"] = str(url)[:500]
        self.rows.append(row)
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if len(self.rows) > KEEP:
                self.rows = self.rows[-KEEP:]
                self.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in self.rows))
            else:
                with self.path.open("a") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return True

    def _rewrite(self):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fresh = self.path.with_name(self.path.name + ".new")
            fresh.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in self.rows))
            os.replace(fresh, self.path)

    @staticmethod
    def key(row) -> str:
        """A name for one entry that no other has: when it was written, what kind, and its words."""
        return f"{row['ts']!r}:{row['kind']}:{zlib.crc32(row['text'].encode()):08x}"

    def remove(self, key) -> bool:
        """Take one entry out for good (see key()). True if it was there."""
        keep = [r for r in self.rows if self.key(r) != str(key)]
        if len(keep) == len(self.rows):
            return False
        self.rows[:] = keep
        self._rewrite()
        return True

    def clear(self) -> int:
        """Take everything out for good. How many entries went."""
        count = len(self.rows)
        self.rows[:] = []
        self._rewrite()
        return count

    def note_night(self, text: str, dreamt=(), began: float = None) -> bool:
        """The Fox's night, written down (one entry a night, kept up to date as the night goes on): `text` about
        the sky ("A shooting star went over the desktop at 2:14 am; the Fox watched it go."), and `dreamt`, the
        words it dreamt of (kept apart: shown only while the page they came from is still in the notebook)."""
        began = self.clock() - 12 * 3600 if began is None else began
        text, dreamt = " ".join(str(text).split())[:400], [str(w)[:24] for w in dreamt][:6]
        if not text and not dreamt:
            return False
        row = next((r for r in reversed(self.rows) if r["kind"] == "night" and r["ts"] >= began), None)
        if row is None:
            self.rows.append({"ts": round(self.clock(), 1), "kind": "night", "text": text or "\u2026", "dreamt": dreamt})
        elif row["text"] == (text or "\u2026") and row.get("dreamt") == dreamt:
            return False
        else:
            row.update(text=text or "\u2026", dreamt=dreamt)
        self._rewrite()
        return True

    def _dream_words(self) -> set:
        from .dreams import word_of   # (the words its dreams can come from: the pages still here)
        return {word_of(r["text"]).lower() for r in self.rows if r["kind"] == "read"} - {""}

    def night_said(self, row, words=None) -> str:
        """A night entry as words, its dreams only those still of pages in the notebook."""
        words = self._dream_words() if words is None else words
        dreamt = [w for w in row.get("dreamt") or [] if w.lower() in words]
        sky = "" if row["text"] == "\u2026" else row["text"]
        if dreamt:
            said = dreamt[0] if len(dreamt) == 1 else ", ".join(dreamt[:-1]) + " and " + dreamt[-1]
            sky = f"{sky} {'It' if 'the Fox' in sky else 'The Fox'} dreamt of {said}.".strip()
        return sky

    def scrub_dreams(self) -> int:
        """After a page is burnt: its words out of every night's dreams. How many went."""
        words, gone = self._dream_words(), 0
        for row in self.rows:
            if row["kind"] == "night" and row.get("dreamt"):
                keep = [w for w in row["dreamt"] if w.lower() in words]
                gone += len(row["dreamt"]) - len(keep)
                row["dreamt"] = keep
        if gone:
            self._rewrite()
        return gone

    def last_letter(self):
        """The newest letter, if nothing has been said or read since it was written (the Fox's night aside)."""
        rows = [r for r in self.rows if r["kind"] != "night"]
        if rows and rows[-1]["kind"] == "letter":
            return rows[-1]
        return None

    def owes_a_letter(self, quiet_for: float = 1200.0) -> bool:
        """Is there a sitting's worth of pages (four or more) with no letter written after
        them, and nothing added for a while? Then the last sitting ended without one."""
        rows = [r for r in self.rows if r["kind"] != "night"]   # (the Fox's night is no sitting of theirs)
        since = next((n for n in range(len(rows) - 1, -1, -1) if rows[n]["kind"] == "letter"), -1)
        fresh = rows[since + 1:]
        return len(fresh) >= 4 and self.clock() - fresh[-1]["ts"] >= quiet_for

    @property
    def closed_path(self):
        return self.path.with_name("margin-closed.json") if self.path is not None else None

    def earlier_on(self, title: str, url: str = "", before: float = None):
        """What the companion said about this page on an earlier day: the newest such row worth a margin note
        (a thought about what is on it, not how to work the screen or what state the page was in), or None.
        Never on a feed ("Home / X": its posts are gone by now), and never one they closed."""
        before = self.clock() - 6 * 3600 if before is None else before
        title = clean_title(title)
        if A_FEED.match(title):
            return None
        for row in reversed(self.rows):
            if (row["kind"] == "owl" and row["ts"] < before and row.get("about") and row["about"] == title
                    and not SCREEN_TALK.search(row["text"])):
                return None if row["ts"] in self.closed else row
        return None

    def close_margin(self, ts) -> bool:
        """They closed that margin note (the row said at `ts`): it is not brought back again."""
        try:
            ts = float(ts)
        except (TypeError, ValueError):
            return False
        if not any(r["ts"] == ts for r in self.rows):
            return False
        self.closed.add(ts)
        if self.closed_path is not None:
            try:
                self.closed_path.write_text(json.dumps(sorted(self.closed)[-500:]))
            except OSError:
                pass
        return True

    def left_open(self, limit: int = 4) -> list:
        """The pages of the last sitting: [(title, address)], newest first, each once."""
        seen, found = set(), []
        for row in reversed(self.rows):
            if row["kind"] == "read" and row.get("url", "").startswith("http") and row["url"] not in seen:
                seen.add(row["url"])
                found.append((row["text"], row["url"]))
                if len(found) >= limit:
                    break
        return found

    def last_read(self) -> str:
        """The title of the last thing read: something to pick up from, in a written line."""
        return next((r["text"] for r in reversed(self.rows) if r["kind"] == "read"), "")

    def lately(self, limit: int = 24, days: int = 21) -> list:
        """The recent pages of the notebook, oldest first, as short lines for the companion
        to think with: ["Mon 16 Nov, read: ...", "Mon 16 Nov, they said: ...", ...]."""
        since = self.clock() - days * 86400
        lines = []
        words = self._dream_words()
        for row in [r for r in self.rows if r["ts"] >= since][-limit:]:
            day = time.strftime("%a %d %b", time.localtime(row["ts"]))
            what = {"read": "they read", "you": "they said", "owl": "you said", "letter": "you wrote them a letter",
                    "found": "the Fox looked something up for them", "night": "in the night, on the desktop"}[row["kind"]]
            about = f" (about {row['about']})" if row.get("about") and row["kind"] == "owl" else ""
            text = self.night_said(row, words) if row["kind"] == "night" else row["text"]
            if text:
                lines.append(f"{day}, {what}{about}: {text[:260]}")
        return lines

    def page(self, name: str = "", companion: str = "The Owl") -> str:
        """The notebook as a page to read: newest day first."""
        days = {}
        for row in self.rows:
            days.setdefault(time.strftime("%Y-%m-%d", time.localtime(row["ts"])), []).append(row)
        parts, words = [], self._dream_words()
        for day in sorted(days, reverse=True)[:60]:
            rows = days[day]
            title = time.strftime("%A %-d %B", time.localtime(rows[0]["ts"]))
            body, reading = [], ""
            # (A letter is about the whole day: it goes at the head of it.)
            for row in [r for r in rows if r["kind"] == "letter"] + [r for r in rows if r["kind"] != "letter"]:
                at = time.strftime("%H:%M", time.localtime(row["ts"]))
                text = html.escape(row["text"])
                if row["kind"] == "read":
                    link = f'<a href="{html.escape(row["url"], quote=True)}">{text}</a>' if row.get("url", "").startswith("http") else text
                    body.append(f'<p class="read"><span class="at">{at}</span>Read {link}</p>')
                    reading = row["text"]
                elif row["kind"] == "letter":
                    body.append(f'<div class="letter"><h3>A letter from {html.escape(companion)}</h3><p>{text}</p></div>')
                elif row["kind"] == "night":
                    said = self.night_said(row, words)
                    if said:
                        body.append(f'<p class="night"><span class="at">{at}</span>{moon_drawn(row["ts"])}In the night. '
                                    f'{html.escape(said)}</p>')
                elif row["kind"] == "found":
                    asked = f' &middot; {html.escape(row["about"])}' if row.get("about") else ""
                    body.append(f'<div class="letter"><h3>What the Fox found{asked}</h3><p>{text}</p></div>')
                elif row["kind"] == "you":
                    body.append(f'<p class="you"><span class="at">{at}</span>{html.escape(name or "You")}: {text}</p>')
                else:
                    # (what it was about, unless that is plainly the page just above)
                    about = f'<span class="about">({html.escape(row["about"])})</span>' if row.get("about") and row["about"] != reading else ""
                    body.append(f'<p class="owl"><span class="at">{at}</span>{html.escape(companion)}: {text} {about}</p>')
            parts.append(f"<section><h2>{html.escape(title)}</h2>{''.join(body)}</section>")
        empty = "<p class='empty'>Nothing yet. Read something with the Owl, or tell it what you are thinking about.</p>"
        whose = f"{html.escape(name)}'s notebook" if name else "The notebook"
        return f"""<!doctype html><html><head><meta charset="utf-8"><title>Notebook</title><style>
body {{ background: #f6f1e7; color: #2b2622; font: 18px/1.55 Georgia, 'DejaVu Serif', serif; max-width: 760px; margin: 48px auto; padding: 0 28px; }}
h1 {{ font-size: 34px; margin: 0 0 4px; }} .sub {{ color: #7a6f63; margin: 0 0 36px; font-style: italic; }}
h2 {{ font-size: 15px; letter-spacing: .08em; text-transform: uppercase; color: #8a5a2b; border-bottom: 1px solid #d9cdb8; padding-bottom: 6px; margin: 40px 0 14px; }}
p {{ margin: 10px 0; }} .at {{ color: #a69a8a; font-size: 13px; display: inline-block; width: 52px; font-family: 'DejaVu Sans', sans-serif; }}
.read a {{ color: #2b2622; }} .read {{ color: #4a433c; }} .you {{ padding-left: 52px; text-indent: -52px; }}
.owl {{ padding-left: 52px; text-indent: -52px; color: #3d2f1f; font-style: italic; }} .about {{ color: #a69a8a; font-size: 14px; font-style: normal; }}
.empty {{ color: #7a6f63; }} .night {{ color: #6b6390; font-style: italic; font-size: 16px; }}
.night {{ padding-left: 52px; text-indent: -52px; }} .moon {{ vertical-align: -4px; margin-right: 9px; }}
.letter {{ background: #fffdf7; border: 1px solid #e3d8c3; border-radius: 6px; padding: 18px 26px 20px; margin: 18px 0 18px 52px; box-shadow: 0 2px 10px rgba(80,60,20,.08); }}
.letter h3 {{ font-size: 13px; letter-spacing: .08em; text-transform: uppercase; color: #8a5a2b; margin: 0 0 8px; font-weight: normal; }}
.letter p {{ margin: 0; font-size: 19px; }}
</style></head><body><h1>{whose}</h1><p class="sub">What you and {html.escape(companion)} have been reading and thinking about. It is kept on this computer.</p>
{''.join(parts) or empty}</body></html>"""

    def write_page(self, name: str = "", companion: str = "The Owl") -> Path:
        where = (self.path.parent if self.path else Path("/tmp")) / "notebook.html"
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text(self.page(name, companion))
        return where
