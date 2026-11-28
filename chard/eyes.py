"""The Fox's eyes: every page that comes in front of them, taken in where they can see it.

When a new page or tab comes up, the Fox (if it is there, and not busy with something they asked):

1. at once, before any judgment: turns to the window, sits up, eyes on the page, and the words of
   the title lift off the window and fly into it, with how much more of the page came with them;
2. a fifth of a second later, Jev's judgments of the page are back (questions.page_questions);
3. code (react, below) turns them into what its body does and the few words over its head that
   say what it made of the page: "on your goal", "one of your things", "private: not looking".

A page that looks private by its address is never sent at all: the Fox turns away at once. One
Jev finds private is not kept, and the Fox turns away all the same.

Nothing here writes words for the Fox to say: the judgments only move its body. They are kept
(`seen`) for the rest of the daemon: whether a page is a wander from their work, and what the
Fox already knows about the page in front when they talk to it.
"""
from __future__ import annotations

import re
import sys
import threading
import time
from dataclasses import dataclass, field

from . import questions as Q
from .notebook import clean_title
from .runtime import is_private

BROWSER_BARS = 115   # px: the browser's tabs and address bar, above the page itself
TEXT_WAIT = 0.7       # seconds it waits for the words on the page before judging on the title alone
TEXT_ROOM = 1500      # characters of the page it reads: what it would see at a glance
SAME_PAGE = 20.0      # seconds before the same page, come back to, is taken in again
# While they stay on a page it took in, what it does instead of living its own little life (idling):
# by what it made of the page. Anything not here (a pastime, a chore, a private page) and it goes on
# with its own business.
ATTEND = {"goal": "think", "reading": "read", "interest": "read", "heavy": "solemn"}
ATTEND_ACTIVITY = {"writing": "think", "watching": "sit", "listening": "sit"}


@dataclass
class Reaction:
    """What the body does about a page."""
    anim: str
    chip: str                 # what it made of it, in a few words over its head
    kind: str                 # which colour that is (shell/puppet.py TAKEIN_COLOURS)
    emote: str = ""
    keep: bool = True         # whether what it saw may be kept and used (not for a private page)
    facts: dict = field(default_factory=dict)   # the judgments code reads later


def _sure(answers, name, option, at=0.6):
    chosen, p = answers.choice(name)
    return chosen == option and p >= at


def react(answers, has_goal: bool, interests=()) -> Reaction:
    """The truth table: Jev's judgments of a page in, what the Fox does out. First row that holds wins."""
    yes = lambda name: (answers.yes(name, 0.0) or 0.0) >= Q.YES   # noqa: E731
    no = lambda name: (answers.yes(name, 1.0) if answers.yes(name) is not None else 1.0) <= Q.NO   # noqa: E731
    activity, _ = answers.choice("activity", "")
    facts = {"activity": activity, "tone": answers.choice("tone", "")[0], "interest": answers.score("interest"),
             "on_goal": answers.yes("on_goal"), "pastime": answers.yes("pastime"), "their_interest": answers.yes("their_interest"),
             "private": answers.yes("private"), "broken": answers.yes("broken")}
    facts["wander"] = bool(has_goal and yes("pastime") and no("on_goal"))
    if yes("private"):
        return Reaction("away", "private: not looking", "private", keep=False, facts=facts)
    if yes("broken"):
        return Reaction("puzzled", "that page is broken", "broken", emote="?", facts=facts)
    if _sure(answers, "tone", "heavy"):
        return Reaction("solemn", "hard news", "heavy", facts=facts)
    if has_goal and yes("on_goal"):
        return Reaction("think", "your work" if activity == "writing" else "on your goal", "goal", facts=facts)
    if interests and yes("their_interest"):
        return Reaction("perk", "one of your things", "interest", emote="!", facts=facts)
    if facts["wander"]:
        return Reaction("sideeye", "not the work...", "pastime", facts=facts)
    if _sure(answers, "tone", "heated"):
        return Reaction("wary", "a quarrel", "heated", facts=facts)
    if (answers.score("interest", 0) or 0) >= 1.8:
        return Reaction("perk", "ooh, interesting", "interest", emote="!", facts=facts)
    if activity == "reading_to_learn":
        return Reaction("think", "reading along", "reading", facts=facts)
    plain = {"watching": "watching with you", "listening": "listening", "shopping": "shopping",
             "searching": "a search", "chores": "a chore", "socialising": "people talking",
             "writing": "you're writing", "playing": "a game"}
    return Reaction("sit", plain.get(activity, "a page"), "plain", facts=facts)


def react_to_held(answers, interests=()) -> Reaction:
    """The truth table for something that held them in a page: the judgments in, its face out."""
    yes = lambda name: (answers.yes(name, 0.0) or 0.0) >= Q.YES   # noqa: E731
    facts = {"tone": answers.choice("tone", "")[0], "funny": answers.yes("funny"), "interest": answers.score("interest"),
             "their_interest": answers.yes("their_interest")}
    if _sure(answers, "tone", "heavy"):
        return Reaction("solemn", "that's hard", "heavy", facts=facts)
    if yes("funny"):
        return Reaction("happy", "ha!", "funny", facts=facts)
    if _sure(answers, "tone", "heated"):
        return Reaction("wary", "a fight", "heated", facts=facts)
    if interests and yes("their_interest"):
        return Reaction("perk", "one of your things", "interest", emote="!", facts=facts)
    if (answers.score("interest", 0) or 0) >= 1.8:
        return Reaction("perk", "ooh", "interest", emote="!", facts=facts)
    return Reaction("read", "reading it with you", "reading", facts=facts)


def first_words(text: str, most=7) -> list:
    words = [w for w in " ".join(str(text or "").split()).split(" ") if w]
    return [w[:24] for w in words[:most]] + (["…"] if len(words) > most else [])


def title_words(title: str, most=7) -> list:
    words = [w for w in re.split(r"\s+", clean_title(title or "")) if w and not re.fullmatch(r"[-|·•—–:]+", w)]
    return words[:most] + (["…"] if len(words) > most else [])


class Eyes:
    """Takes in the pages that come in front of them, for one character (the Fox)."""

    def __init__(self, jev, who: str, stage=None, journal=None, sense=None, busy=None, goal=None, interests=None,
                 browser_window=None, quiet=None):
        self.jev = jev
        self.who = who
        self.stage = stage          # a connection of its own to the shell (cast commands carry who)
        self.journal = journal
        self.sense = sense          # chard.sense.Sense, for the words on the page
        self.busy = busy or (lambda: False)          # it is doing something they asked: no turning to look
        self.goal = goal or (lambda: "")             # what they say they are working on, if anything
        self.interests = interests or (lambda: [])   # what it has learned they like
        self.browser_window = browser_window or (lambda: None)   # the browser window in front, or None (not looking at it)
        self.quiet = quiet or (lambda: False)        # nobody is there to see: away, bedtime
        self.seen = {}              # address -> (when, Reaction): what it made of each page
        self.front = None           # the address of the page it last took in
        self._lock = threading.Lock()
        self._turn = 0              # (a newer page overtakes one still being taken in)
        self._began = {}            # address -> when it last began to take that page in
        self.hold = lambda seconds: None   # keeps its body as it is that long (the daemon's Player.hold): no idles over it

    # -- what the rest of the daemon reads
    def about(self, url: str):
        """What it made of a page, or None: the facts dict of its Reaction."""
        got = self.seen.get(_key(url))
        return got[1].facts if got and got[1].keep else None

    def wandering(self, url: str):
        """True/False once it has judged the page against their goal; None if it has not."""
        facts = self.about(url)
        return None if facts is None else facts.get("wander")

    def attending(self):
        """While they are on a page it judged worth attending to: the pose it holds with them, and
        where its eyes go, (anim, (x, y)); else None, and it lives its own life."""
        if self.front is None or self.busy() or self.quiet():
            return None
        got = self.seen.get(self.front)
        if not got or not got[1].keep:
            return None
        reaction = got[1]
        anim = ATTEND.get(reaction.kind) or (ATTEND_ACTIVITY.get(reaction.facts.get("activity")) if reaction.kind == "plain" else None)
        if anim is None:
            return None
        try:
            window = self.browser_window()
        except Exception:
            window = None
        if window is None:   # (they have gone to another program: whatever it made of the page, it is not in front)
            return None
        try:   # (its eyes on what they are reading, as they scroll, where the page has said)
            top = self.sense.looking_at() if self.sense is not None else None
        except Exception:
            top = None
        return anim, (self._spot_on_page(window, top) if top is not None else self._spot(window))

    # -- something in the page held them
    HOLDS = ("item.lingered", "media.taken", "media.replayed")
    NOTES = ("page.selected", "page.copied")
    NOTE_GAP = 6.0   # seconds: a run of selections (dragging out a sentence, then a word more) is shown once

    def noted(self, event, window=None) -> bool:
        """Words they selected or copied: what "this" means if they ask, so the Fox is seen to have
        them (its eyes go to them and they fly in). No judgment of them: nothing is sent anywhere."""
        what = " ".join(str(event.get("what") or "").split())
        host = str(event.get("host") or "")
        if not what or is_private(host) or self.quiet() or self.busy() or self.stage is None:
            return False
        copied = event["type"] == "page.copied"
        now = time.time()
        with self._lock:
            last_what, last_at = getattr(self, "_noted", ("", 0.0))
            self._noted = (what, now)
        if copied and what == last_what and now - last_at < 30:   # (copying what it just saw selected: only the chip changes)
            self._send(cmd="takein", who=self.who, chip="copied: I have it too", kind="reading", seconds=2.5)
            return True
        if not copied and now - last_at < self.NOTE_GAP:
            return True   # (still choosing: it already has its eyes on it)
        if window is None:
            window = self.browser_window()
        spot = self._spot_on_page(window, event.get("top"))
        self.hold(3)
        if spot is not None:
            self._send(cmd="face", x=spot[0])
            self._send(cmd="look", who=self.who, at=list(spot), seconds=2.5)
        self._send(cmd="anim", name="read")
        self._send(cmd="takein", who=self.who, window=window.id if window else None, words=first_words(what, 6), seconds=4,
                   chip="copied: I have it too" if copied else "noted: your selection", kind="reading",
                   **({"from": list(spot)} if spot is not None else {}))
        if self.journal is not None:
            self.journal.record(self.who, "noted", {"what": "copied" if copied else "selected", "words": len(what.split())}, True)
        return True

    def held_by(self, event, window=None) -> bool:
        """A post they stayed on, a clip they watched again: its words go into the Fox, and Jev's
        judgment of it shows on its face. False if it is not the eyes' to take (no words, a private
        page, nobody there), and the rulebook has it as before."""
        what = " ".join(str(event.get("what") or "").split())
        host = str(event.get("host") or "")
        if not what or is_private(host) or self.quiet() or self.busy() or self.stage is None:
            return False
        threading.Thread(target=self._take_in_held, args=(event, what, window), daemon=True).start()
        return True

    def _take_in_held(self, event, what, window):
        try:
            if window is None:
                window = self.browser_window()
            spot = self._spot_on_page(window, event.get("top"))
            self.hold(6)
            if spot is not None:
                self._send(cmd="face", x=spot[0])
                self._send(cmd="look", who=self.who, at=list(spot), seconds=4)
            self._send(cmd="anim", name="read")
            self._send(cmd="takein", who=self.who, window=window.id if window else None, words=first_words(what), seconds=6,
                       **({"from": list(spot)} if spot is not None else {}))
            liked = [i for i in (self.interests() or []) if i][:8]
            state = {"what_held_them": what[:600], "on_the_page": clean_title(str(event.get("page") or ""))[:120]}
            if liked:
                state["their_interests"] = liked
            answers = self.jev.ask(state, Q.held_questions(bool(liked)), purpose="held")
            if answers is None:
                self._send(cmd="anim", name="idle")
                return
            reaction = react_to_held(answers, liked)
            if self.journal is not None:
                self.journal.record(self.who, "took_in", {
                    "held_them": what[:120], "page": clean_title(str(event.get("page") or ""))[:120], "made_of_it": reaction.chip,
                    "kept": True, "ms": round(answers.ms), "judged": answers.summary()}, True)
            self._show_reaction(reaction, window)
        except Exception as e:
            print(f"eyes: {type(e).__name__}: {e}", file=sys.stderr)

    # -- a page has come in front of them
    def arrived(self, tab, window=None, present=True):
        """Called from the daemon's loop when the page in front changes. Returns at once: the
        looking happens on a thread of its own."""
        if tab is None or not (tab.url or "").startswith(("http://", "https://", "file:")) or self.quiet() or own_page(tab.url):
            return
        key = _key(tab.url)
        with self._lock:   # (the browser says at once, and the daemon's poll says again a moment later: once is enough)
            self.front = key   # (in front again, taken in again or not: what it made of it stands)
            if time.time() - self._began.get(key, 0.0) < SAME_PAGE:
                return
            self._began[key] = time.time()
            self._turn += 1
            turn = self._turn
        threading.Thread(target=self._take_in, args=(tab, window, present, turn), daemon=True).start()

    def _take_in(self, tab, window, present, turn):
        if window is None:
            try:
                window = self.browser_window()
            except Exception:
                window = None
            if window is None:   # (the browser is not what they are looking at: a page loading behind)
                with self._lock:
                    self._began.pop(_key(tab.url), None)
                return
        body = present and not self.busy() and self.stage is not None
        private_host = is_private(tab.host or "")
        try:
            if body:
                self._show_noticing(tab, window, private_host)
            if private_host:   # (not even sent: it turns away on the address alone)
                reaction = Reaction("away", "private: not looking", "private", keep=False, facts={"private": 1.0})
                answers = None
            else:
                state = self._state(tab)
                answers = self.jev.ask(state, Q.page_questions(bool(state.get("working_on")), bool(state.get("their_interests"))),
                                       purpose="page")
                if answers is None:   # (no judgment: it settles back, and pretends to nothing)
                    if body and turn == self._turn:
                        self._send(cmd="takein", who=self.who, chip="", kind="plain", seconds=0.8)
                        self._send(cmd="anim", name="idle")
                    return
                reaction = react(answers, bool(state.get("working_on")), state.get("their_interests") or ())
            self.seen[_key(tab.url)] = (time.time(), reaction)
            if self.journal is not None:
                self.journal.record(self.who, "took_in", {
                    "page": clean_title(tab.title or "")[:120], "host": tab.host, "made_of_it": reaction.chip,
                    "kept": reaction.keep, "ms": round(answers.ms) if answers else 0,
                    "judged": answers.summary() if answers else {}}, True)
            if body and turn == self._turn:
                self._show_reaction(reaction, window)
        except Exception as e:   # (whatever went wrong, the rest of the Fox goes on)
            print(f"eyes: {type(e).__name__}: {e}", file=sys.stderr)

    def _state(self, tab) -> dict:
        page = {"title": clean_title(tab.title or "") or tab.title or "", "address": (tab.url or "")[:200]}
        text = self._words_on(tab)
        if text:
            page["text"] = text
        state = {"page": page}
        goal = (self.goal() or "").strip()
        if goal:
            state["working_on"] = goal
        liked = [i for i in (self.interests() or []) if i][:8]
        if liked:
            state["their_interests"] = liked
        return state

    def _words_on(self, tab) -> str:
        """What is on the screen of that page, once the browser has said (up to TEXT_WAIT)."""
        if self.sense is None:
            return ""
        until = time.monotonic() + TEXT_WAIT
        while True:
            try:
                seen = self.sense.context(tab_id=tab.id, budget=4000) or {}
            except Exception:
                seen = {}
            page = seen.get("page") or {}
            if page.get("url", "").split("#")[0] == (tab.url or "").split("#")[0] and seen.get("on_their_screen_now"):
                return " ".join(seen["on_their_screen_now"])[:TEXT_ROOM]
            if time.monotonic() >= until:
                return ""
            time.sleep(0.1)

    # -- the body
    def _send(self, **cmd):
        try:
            self.stage._send(**cmd)
        except Exception as e:   # (the shell may be busy or gone: the looking was only for show)
            print(f"eyes: shell said no ({type(e).__name__}: {str(e)[:80]})", file=sys.stderr)

    def _spot(self, window):
        """Where on the window its eyes go: about where a page's heading is."""
        if window is None:
            return None
        return (window.x + 60, window.y + min(190, window.h * 0.3))

    def _spot_on_page(self, window, top):
        """Where on the window a thing in the page is: `top` is how far down the page's view it
        starts (0 to 1), under the browser's own bars."""
        if window is None:
            return None
        if top is None:
            return self._spot(window)
        view = max(1, window.h - BROWSER_BARS)
        return (window.x + 60, window.y + BROWSER_BARS + min(view - 30, float(top) * view + 30))

    def _turn_away_from(self, spot):
        try:
            x = float(self.stage._send(cmd="state").get("x"))
        except Exception:
            return
        self._send(cmd="face", x=x - (spot[0] - x) if spot[0] != x else x - 1)

    def _show_noticing(self, tab, window, private):
        self.hold(6)
        spot = self._spot(window)
        if spot is not None:
            self._send(cmd="face", x=spot[0])
            self._send(cmd="look", who=self.who, at=list(spot), seconds=4 if not private else 0.4)
        if private:
            if spot is not None:
                self._turn_away_from(spot)
            self._send(cmd="anim", name="away")
            self._send(cmd="takein", who=self.who, window=window.id if window else None, words=[], private=True,
                       chip="private: not looking", kind="private", seconds=3)
            return
        self._send(cmd="anim", name="read")
        self._send(cmd="takein", who=self.who, window=window.id if window else None, words=title_words(tab.title),
                   seconds=6, **({"from": list(spot)} if spot is not None else {}))

    def _show_reaction(self, reaction, window):
        self.hold(5)
        self._send(cmd="anim", name=reaction.anim)
        if reaction.emote:
            self._send(cmd="emote", name=reaction.emote)
        if reaction.kind == "private":
            self._send(cmd="look", who=self.who, at=None)
            spot = self._spot(window)
            if spot is not None:
                self._turn_away_from(spot)
        self._send(cmd="takein", who=self.who, chip=reaction.chip, kind=reaction.kind, seconds=3.5)


OWN_PAGES = ("start.html", "notebook.html", "threads.html", "this-week.html", "morning-letter.html")


def own_page(url: str) -> bool:
    """One of the pages CharacterOS writes for them itself (their start page, the notebook, the threads...):
    nothing for its eyes to judge. (It took the start page for "a game".)"""
    url = str(url or "")
    return url.startswith("file:") and "/characteros/" in url and url.split("?")[0].split("#")[0].rsplit("/", 1)[-1] in OWN_PAGES


def _key(url):
    return (url or "").split("#")[0]
