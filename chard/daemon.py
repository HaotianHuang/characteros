"""The running daemon: one thread per character, the loop that senses the desktop and
hears from the shell, and the household's rules (bedtime, screen time, the grown-ups'
settings). `python3 -m chard ... watch` ends up in `run`."""
from __future__ import annotations

import hashlib
import json
import os
import queue
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import attention as attending, browser, children, remembered, clock, doodle, dreams, household as households, kindness, sky, skyart, startpage, sun, weekly, who
from .backend import SwayBackend, grim_screen, keep_clear_of_dock
from .company import Company, wants_company
from . import cowriting, jev as jevs, questions as asked_of_jev
from .eyes import Eyes
from .pilot import TEMPERS
from .blocks import SudoBlocker
from .brain import DEFAULT_MODEL, Brain, Scripted
from .homework import HOMEWORK_SITES, Homework
from .interests import Interests, default_path as default_interests, topic_of
from .hands import Hands
from .launcher import PATIENCE, Launcher
from .library import Library, default_path as default_library, documents, read_document
from .margin import Margin, connection, default_path as default_margin, page_key, pencil_marks
from .mood import Room, warmth
from .undo import Before
from .threads import Desk as ThreadDesk
from .gifts import Gifts, line as gift_line
from .pack import load_pack
from .report import day_report
from .runtime import HOME_X, Interrupted, Runtime, Watcher, is_private
from .documents import Documents, file_url, looks_like_a_document
from .sense import UNDESCRIBED, Frames, Sense, unmarked
from .gaze import Gaze
from .vision import Vision, item_region
from .rewind import EVERY as REWIND_EVERY, Rewind
from .digest import Digestion, Model
from .ahead import ReadAhead
from .stage import SocketStage, StageError
from .memory import Memory, default_path as default_memory
from .reminders import Reminders, default_path as default_reminders
from .notebook import Notebook, clean_title, default_path as default_notebook
from .usage import Usage, default_path as default_usage
from .writing import Writing
from .yesterday import Yesterday

HOME_SPACING = 170  # characters stand this far apart when idle
DOCK_HEIGHT = 36     # the ground along the bottom that windows keep clear of: matches the shell
RAIL = 64            # and the dock, a rail down the left
REPO = Path(__file__).resolve().parent.parent
DEFAULT_CAST = ("fox", "teacher", "companion")   # on a child's computer
GROWNUP_CAST = ("fox",)   # a grown-up's: one companion, the Fox (the Owl can be added in the settings)
PET_ORDER = ["fox", "sage", "companion", "bunny", "pup", "teacher"]  # the cast a household chooses from
HOMEWORK_NOW = [None]   # (minutes left, of how many) for the grown-ups' card to show
BROWSERS = {"chromium-browser", "chromium", "firefox", "org.mozilla.firefox"}  # known whoever is in the cast
GOODBYE_SECONDS = 3.5  # between "Turn off" and the machine going off: time for a wave
EXTRA_MINUTES = 30   # what a grown-up's PIN buys past bedtime or the day's limit
AI_KEY = f"foot --title='AI key' {REPO / 'desktop' / 'connect-ai.sh'}"  # typed at a prompt that does not show it
WIFI_CHOOSER = "foot --title=Wi-Fi nmtui connect"  # plain, but it is what every Fedora has


class PinGuard:
    """Stops a PIN being guessed by trying them all: after five wrong ones in a row, no
    PIN is accepted for a while, and the wait doubles each time it happens again."""

    def __init__(self, tries=5, lockout=60.0, clock=time.monotonic):
        self.tries, self.lockout, self.clock = tries, lockout, clock
        self.misses = 0
        self.locked_until = 0.0
        self.lockouts = 0

    def allows(self) -> bool:
        return self.clock() >= self.locked_until

    def wrong(self):
        self.misses += 1
        if self.misses >= self.tries:
            self.misses = 0
            self.locked_until = self.clock() + self.lockout * 2 ** self.lockouts
            self.lockouts += 1

    def right(self):
        self.misses = self.lockouts = 0


def wall_clock():
    """Minutes since midnight. CHARACTEROS_FAKE_TIME=HH:MM pretends the daemon started then,
    so bedtime can be tested without waiting for it."""
    fake = os.environ.get("CHARACTEROS_FAKE_TIME")
    if fake:
        hours, _, minutes = fake.partition(":")
        return int(int(hours) * 60 + int(minutes) + (time.monotonic() - _STARTED) / 60) % (24 * 60)
    now = time.localtime()
    return now.tm_hour * 60 + now.tm_min


_STARTED = time.monotonic()
# While a grown-up has asked for quiet to work in, a character lets these pass it by.
QUIET_DROPS = ("window.", "focus.", "tab.", "page.", "peer.", "site.", "user.active")
# ...and these are the places the time goes, shut for that while.
DISTRACTIONS = kindness.SOCIAL_SITES + ("netflix.com", "vimeo.com", "9gag.com", "buzzfeed.com", "news.ycombinator.com",
                                        "primevideo.com", "disneyplus.com", "pinterest.com", "tumblr.com")
# News from the household: said by one of them, not chorused by all.
ONE_VOICE = frozenset({"tab.over_budget", "tab.not_allowed", "tab.blocked", "site.soon", "bedtime.soon", "limit.soon",
                       "homework.start", "homework.done", "homework.strayed", "page.unkind", "page.secret", "page.hopping",
                       "break.over", "night.lifted"})
DEEP_WORK_MINUTES = 25
GLANCE_MINUTES = (6, 10)   # how often it looks up at the screen unasked: somewhere between these
GLANCE_GRACE = 5           # seconds a look can be called off before anything is done with it
FLYBY_AFTER = 600          # sent away, it flies past to look in after this long
STRAY_PACE = float(os.environ.get("CHARACTEROS_STRAY_PACE", 1))   # tests hurry the patience shown a wanderer
FADED = 0.32   # how solid the windows they are not working in are drawn, while they asked for quiet
READ_AFTER = float(os.environ.get("CHARACTEROS_READ_AFTER", 45))  # seconds on a page before it counts as read
STALE_AFTER = 3.0  # seconds; a "still there" tick this old is dropped rather than replayed


class Player(threading.Thread):
    """One character: its own rulebook, permissions and memory, on its own thread,
    so several can act at once."""

    def __init__(self, runtime):
        super().__init__(daemon=True, name=runtime.pack.id)
        self.runtime = runtime
        self.inbox = queue.Queue()
        self.stirred = threading.Event()  # something happened to its body while it idled
        self.shooed = lambda: False       # set by the daemon: the user sent everyone away
        self.quiet = lambda: False        # ...or asked for quiet to work in: here, but keeping still
        self.eyes = None                  # a second line to the shell, to ask where its body is
        self.attending = lambda: None     # (anim, spot) while it keeps them company in what they are doing (chard/eyes.py)
        self.held_until = 0.0             # it is showing what it made of something: no idling over it till then
        self._seen_at = (None, -9.0)
        runtime.sleep = self.wait
        runtime.await_event = self.wait_for

    def hear(self, event):
        # Anything this character has a rule for cuts its idling short; the once-a-second
        # "still there" ticks do not, or it would never get to nap.
        if self.shooed():
            return  # sent away: sees nothing, does nothing
        if self.quiet() and event["type"].startswith(QUIET_DROPS) and event["type"] != "tab.distraction":
            return  # keeping quiet: the comings and goings on the screen are none of its business
        if not self.runtime.perceives(event, self.where()):
            return  # asleep, or too far away to see it
        if not event["type"].endswith(".dwell") and event["type"] != "user.active" \
                and self.runtime.listens_for(event["type"]):
            self.stirred.set()
        self.inbox.put((time.monotonic(), event))

    def wait_for(self, event_type, timeout):
        """Mid-rule, wait until that happens to this character. Anything else that arrives
        meanwhile is kept for afterwards (bedtime still comes), bar the every-second ticks."""
        deadline = time.monotonic() + timeout
        later = []
        try:
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                try:
                    at, event = self.inbox.get(timeout=left)
                except queue.Empty:
                    return False
                if event["type"] == event_type:
                    return event  # truthy, and carries what was said
                if not (event["type"].endswith(".dwell") or event["type"] == "user.active"):
                    later.append((at, event))
        finally:
            for item in later:
                self.inbox.put(item)

    def where(self):
        """Where its body is, asked of the shell at most a few times a second."""
        body, at = self._seen_at
        if self.eyes is not None and time.monotonic() - at > 0.3:
            try:
                state = self.eyes.state()
                body = {"x": state["x"], "y": state["y"]}
            except (OSError, ValueError, RuntimeError):
                body = None
            self._seen_at = (body, time.monotonic())
        return body

    def wait(self, seconds):
        """Sleep, but a nap or a sit can be cut short by being petted or picked up."""
        if not self.runtime.interruptible:
            time.sleep(seconds)
        elif self.stirred.wait(seconds):
            raise Interrupted()

    def hold(self, seconds):
        """What its body is doing now stays a while: the idles wait."""
        self.held_until = max(self.held_until, time.monotonic() + seconds)

    def attend(self, anim, spot, seconds):
        """Holds a pose with its eyes on what they are doing, in place of an idle."""
        try:
            stage = self.runtime.stage
            if spot is not None:
                stage.face(spot[0])
                stage._send(cmd="look", at=[round(spot[0]), round(spot[1])], seconds=seconds)
            stage.anim(anim)
        except (OSError, RuntimeError, ValueError):
            pass

    def run(self):
        low, high = self.runtime.settings.get("idle_seconds", [4, 9])
        rng = self.runtime.rng
        idle_at = time.monotonic() + rng.uniform(low, high)
        while True:
            # Idle time is time since this character last did something, not since the
            # last event: the desktop ticks every second whether or not anyone cares.
            try:
                at, event = self.inbox.get(timeout=max(0.05, idle_at - time.monotonic()))
            except queue.Empty:
                if time.monotonic() < self.held_until:   # (still showing what it made of a page)
                    idle_at = self.held_until
                    continue
                self.stirred.clear()
                held = self.attending() if not self.shooed() and not self.quiet() and not self.runtime.asleep else None
                if held is not None:
                    self.attend(*held, seconds=high + 1)   # with them in what they are doing: no stretching now
                elif not self.shooed() and not self.quiet():
                    self.runtime.idle()  # nothing is asking for it: live a little
                idle_at = time.monotonic() + rng.uniform(low, high)
                continue
            self.stirred.clear()
            # While a character is busy, the once-a-second dwell ticks pile up. Skip the old
            # ones; everything else (a sneak, a peer speaking, being thrown) still gets its turn.
            tick = event["type"].endswith(".dwell") or event["type"] == "user.active"
            if time.monotonic() - at < STALE_AFTER or not tick:
                if self.runtime.handle(event):
                    idle_at = time.monotonic() + rng.uniform(low, high)


FOCUS_WAIT = 300   # seconds a glance that is due waits for a moment of focus in the page they are reading


def focus_moment(glance, now, sense, tab, frames, wall=time.time):
    """Is a glance that is due to be taken now, and at which kept moment? (ready, moment).
    Following a page by its words, it looks at a moment that shows what they are taken with
    (they stopped scrolling at it, stayed on it, watched it again), not at random: it waits up
    to FOCUS_WAIT for one, then looks anyway. Anywhere else it looks when due, at the screen."""
    if sense is None or tab is None or not sense.fresh(tab.id):
        return True, None
    moment = frames.best(since=wall() - 30)
    if moment is None and now - glance.setdefault("due_since", now) < FOCUS_WAIT:
        return False, None
    return True, moment


def relay_signals(sense, hear, library, window=None, quiet=False, reader=None, look_closer=None, ahead=None):
    """What happened in the pages worth a reaction at once (a clip watched round again, a post
    they stayed on, words copied, a search) goes to the characters' reflexes, with the browser
    window it happened in; what held them, and what they searched for, is kept in the library. A PDF just opened starts being read (so
    its words are there when they ask: chard/documents.py). A post that held them whose pictures the page
    does not describe is looked at closer (`look_closer`: chard/vision.py), and an article it links to read ahead
    (`ahead`: chard/ahead.py). Nothing is heard while they are away."""
    for event in sense.signals():
        if event.get("fox") and event["type"] in ("item.lingered", "media.replayed", "media.taken", "page.searched"):
            continue   # (the Fox at work: a page it opened, a search it made, a clip playing on while it looked; not theirs)
        if event["type"] in ("item.lingered", "media.replayed", "media.taken"):
            file_held(library, event)
            if look_closer is not None and not quiet and event["type"] == "item.lingered" and UNDESCRIBED in str(event.get("what") or ""):
                look_closer(event)
            if ahead is not None and not quiet and event["type"] == "item.lingered" and event.get("out"):
                ahead.later(event["out"], str(event.get("what") or "")[:160])   # (the article it links to, read ahead: chard/ahead.py)
        if event["type"] == "page.searched":
            file_searched(library, event)
        if event["type"] == "doc.opened":
            if reader is not None and event.get("url") and not quiet:
                reader.read_soon(event["url"])
            continue
        if event["type"] == "page.downloaded" and reader is not None and not quiet and \
                (event.get("mime") == "application/pdf" or str(event.get("path") or "").lower().endswith(".pdf")):
            reader.read_soon(file_url(event["path"]))   # (a paper just downloaded: read where it landed)
        if not quiet:
            hear(dict(event, window=window) if window is not None else event)


def file_held(library, event):
    """Something held them (a post they stayed on, a clip watched round again): kept in the
    library with the page it was on, so it can be remembered on another day."""
    what = " ".join(str(event.get("what") or "").split())
    if library is None or not what:
        return False
    page, host = str(event.get("page") or ""), str(event.get("host") or "")
    return library.file_away("held", (page or host)[:120], held_source(event), held_text(event))


def held_source(event):
    """Where something that held them is kept: under the post's own address where the page gave one
    (so it can be opened again at the post itself), else a name of its own (one entry for each thing,
    however often it held them: a second time is another visit)."""
    what = " ".join(str(event.get("what") or "").split())
    own = str(event.get("link") or "")
    return f"https://{own}" if own and "/" in own else f"held:{event.get('host') or ''}:{hashlib.sha1(what.encode()).hexdigest()[:16]}"


def held_text(event):
    what = " ".join(str(event.get("what") or "").split())
    page, host = str(event.get("page") or ""), str(event.get("host") or "")
    if event["type"] == "media.replayed":
        how = f"watched round {event.get('times', 2)} times, {event.get('played', 0)} seconds in all"
    elif event["type"] == "media.taken":
        how = str(event.get("how") or "watched it")
    else:
        how = f"stayed on it {event.get('seconds', 0)} seconds"
    return f"{what} (on {page or host}, {host}: {how})".ljust(80)


def pencil_back(link, margin, tab, settle=1.2, sleep=time.sleep, journal=None):
    """A page come up again: the pencil marks kept for it go back in its margin, once it has had
    a moment to lay itself out. The ids of those that found their words (None: none kept, or no answer)."""
    marks = pencil_marks(margin, tab.url)
    if not marks:
        return None
    sleep(settle)
    now = next((t for t in (link.tabs() or []) if t.id == tab.id), None)
    if now is not None and page_key(now.url) != page_key(tab.url):
        return None   # (gone on to another page meanwhile: these are not its notes)
    placed = link.pencil_in_tab(tab.id, marks)
    if journal is not None:
        journal.record("system", "margin_back", {"page": tab.title[:80], "marks": len(marks), "placed": len(placed or [])}, True)
    return placed


def keep_their_note(link, margin, event, journal=None) -> int:
    """Their own pencil (extension/sense.js): a note they wrote in a page's margin by words they picked out,
    kept in their name and drawn there as the margin's own, so it can be rubbed out. The mark's id, or 0."""
    write, url = event.get("write") or {}, str(event.get("url") or "")
    if margin is None or link is None or not url.startswith(("http://", "https://")) or not isinstance(write, dict):
        return 0
    mark = margin.keep(url, str(write.get("words") or ""), str(write.get("note") or ""), who="you", kind="note")
    if not mark:
        return 0
    tab = next((t for t in link.tabs() if t.url == url), None)
    placed = link.pencil_in_tab(tab.id, pencil_marks(margin, url)) if tab is not None else None
    if journal is not None:
        journal.record("user", "margin_note", {"page": str(event.get("title") or "")[:80], "who": "you",
                                               "kept": True, "shown": bool(placed and mark in placed)}, True)
    return mark


def on_margin(link, margin, journal=None):
    """What the page's margin says: a mark rubbed out, or a note of theirs written (on a thread of its own:
    this is heard inside the extension's report, and drawing it waits for the next one)."""
    def heard(event):
        if event.get("erase") is not None:
            margin.erase(int(event["erase"]))
        elif event.get("write"):
            threading.Thread(target=keep_their_note, args=(link, margin, event, journal), daemon=True).start()
    return heard


def read_longest(sense, tab_id, most: int = 3) -> list:
    """The paragraphs of a page they spent longest on, longest first (not a menu, not a line;
    four seconds at least)."""
    page = sense.pages.get(tab_id) if sense is not None else None
    if page is None:
        return []
    blocks = [item for item in page.items.values() if len(str(item.get("text") or "")) >= 80 and item.get("seconds", 0) >= 4]
    return [str(item["text"]) for item in sorted(blocks, key=lambda item: -item.get("seconds", 0))[:most]]


def most_read(sense, tab_id) -> str:
    """The paragraph of a page they spent longest on, or ""."""
    return next(iter(read_longest(sense, tab_id, 1)), "")


def pencil_connection(link, library, margin, url, tab_id, text, journal=None):
    """A paragraph they stayed on (or a few, longest read first: the first that is like something
    they read on another day): a pencil connection goes in the margin beside it, linking to it
    (chard/margin.connection: rare)."""
    if link is None or not text:
        return None
    found = next(filter(None, (connection(library, margin, url, "", one) for one in ([text] if isinstance(text, str) else text))), None)
    if found is None:
        return None
    mark = margin.keep(url, found["words"], found["note"], who="fox", kind="connection", link=found["link"])
    placed = link.pencil_in_tab(tab_id, pencil_marks(margin, url))
    if journal is not None:
        journal.record("fox", "margin_connection", {"page": url[:200], "to": found["source"][:200],
                                                    "shared": found["shared"][:8], "placed": bool(placed)}, True)
    return mark


def bring_a_gift(gifts, yarn, library, company, control, journal, gift_now, settle=2.0, sleep=time.sleep):
    """They are back at the computer: once a day, the Fox brings something from their own reading
    that bears on a thread, says so in a line, and drops it at their feet (chard/gifts.py)."""
    sleep(settle)   # (a moment to sit down first)
    try:
        gift = gifts.bring(library, yarn.threads)
    except Exception as e:
        print(f"gift: {type(e).__name__}: {e}", flush=True)
        return None
    if gift is None:
        return None
    gift_now[0] = gift
    try:
        fox = SocketStage(who=company.fox.runtime.pack.id).state() if company.fox is not None else {}
    except (OSError, RuntimeError, StageError):
        fox = {}
    x = float(fox.get("x", 400)) + 84 * (1 if fox.get("facing", 1) >= 0 else -1)   # (in front of its nose, clear of its paws)
    try:
        control._send(cmd="anim", who=company.fox.runtime.pack.id, name="happy")
        control._send(cmd="gift", x=x, title=gift["title"])
    except (OSError, RuntimeError, StageError, AttributeError):
        pass
    company.say(company.fox, gift_line(gift), 6)
    journal.record("fox", "gift_brought", {"title": gift["title"][:80], "thread": gift["thread"], "from": gift["when"]}, True)
    return gift


def note_where_they_write(yesterday, windows, writing=None):
    """If the window in front is Write with a file of theirs in it, where their caret is in it, kept for
    tomorrow morning (chard/yesterday.py)."""
    writing = writing or Writing()
    front = next((w for w in windows if w.focused), None)
    if front is None or not writing.here(front.pid):
        return False
    return yesterday.note(writing.read(front.pid))


def look_for_threads(yarn, library, control, journal, everyone_hears, company=None):
    """The library looked through again for what they keep coming back to: the yarn on the desk
    brought up to date, and a new thread rolled in (chard/threads.py); and, for a thread that has grown,
    what changed in their thinking along it, read afresh (so its page opens with it at once)."""
    try:
        new = yarn.look(library)
    except Exception as e:   # (whatever it was: the desk stays as it was)
        print(f"threads: {type(e).__name__}: {e}", flush=True)
        return
    try:
        control._send(cmd="threads", threads=yarn.on_desk(), new=[t["id"] for t in new])
    except (OSError, RuntimeError, StageError):
        pass
    for thread in new:
        journal.record("fox", "thread_found", {"name": thread["name"], "days": thread["days"], "things": len(thread["entries"])}, True)
    if new:
        everyone_hears({"type": "thread.new"})
    if company is not None and company.fox is not None:
        yarn.think_about(company.brain, company.fox.runtime.pack.persona, journal)


def feel_the_room(room, windows, away, tab, browser_apps, distractions, control, link, backend, journal, everyone_hears,
                  mood_sent, heavy_sent, asked_deep=None, wall=None, sleep=time.sleep):
    """Each poll, for grown-ups: the room's mood (chard/mood.py) from what the compositor and
    the pages say, to the overlay when it changes; the scroll of a feed made heavier; a yawn as it
    dims; the Fox lying across a feed it has been in too long, and sweeping a window dusty for days
    into the drawer while they are away."""
    def in_feed(window):
        return window is not None and window.app_id in browser_apps and tab is not None and bool(tab.host) \
            and kindness.is_social(tab.host, distractions)
    room.see(windows, away=away, feed=in_feed)
    minutes = (wall or wall_clock)()
    front = next((w for w in windows if w.focused), None)
    mood = {"warm": round(warmth(minutes), 2), "deep": room.frosted() or asked_deep or None, "clear": room.kept_clear(),
            "dust": {str(k): v for k, v in room.dust().items()}, "drawer": len(room.drawer)}
    if mood != mood_sent[0]:
        try:
            control._send(cmd="mood", **mood)
            mood_sent[0] = mood
        except (OSError, RuntimeError, StageError):
            pass
    if room.late(minutes, time.strftime("%Y-%m-%d", time.localtime(time.time() - 6 * 3600))):
        everyone_hears({"type": "room.late"})
    if link is not None and tab is not None and in_feed(front):
        heavy = room.heavy()
        if abs(heavy - heavy_sent.get(tab.id, 0.0)) >= 0.05:
            heavy_sent[tab.id] = heavy
            threading.Thread(target=link.request, args=(4.0,), kwargs={"heavy_tab": tab.id, "weight": heavy}, daemon=True).start()
    lie = room.to_lie_on(front, in_feed(front))
    if lie is not None:
        journal.record("fox", "lay_across_feed", {"host": tab.host if tab else "", "heavy": room.heavy()}, True)
        everyone_hears({"type": "room.heavy", "window": lie, "tab": tab})
    dusty = room.to_sweep(windows, away)
    if dusty is not None:
        room.swept_at = room.clock()   # (one at a time: the next waits, whatever happens to this one)
        everyone_hears({"type": "room.sweep", "window": dusty})

        def into_the_drawer():
            sleep(7)   # (the Fox gets up there and brushes it off first)
            try:
                backend.put_away(dusty.id)
            except (RuntimeError, OSError):
                return
            room.swept(dusty)
            mood_sent[0] = None
            journal.record("fox", "swept_to_drawer", {"app": dusty.app_id}, True)
        threading.Thread(target=into_the_drawer, daemon=True).start()


def file_searched(library, event):
    """What they searched for, kept in the library (one entry for each search, wherever)."""
    words = " ".join(str(event.get("what") or "").split())
    if library is None or not words:
        return False
    host = str(event.get("host") or "").removeprefix("www.")
    source = f"searched:{hashlib.sha1(words.lower().encode()).hexdigest()[:16]}"
    return library.file_away("searched", words[:120], source, f"they searched {host} for: {words}")


def take_frame(backend, frames, window, why, sense):
    """A small picture of the browser window they are looking at, kept in memory with why it was
    taken (they stopped there, stayed, watched it again)."""
    try:
        known = sense.context(budget=1500) or {}
        about = " / ".join(known.get("on_their_screen_now", [])[:2])
        frames.add(backend.screenshot((window.x, window.y, window.w, window.h)), why, about)
    except (RuntimeError, OSError):
        pass


def run(args, packs, home, journal, granted, memories, overrides, house=None):
    """Start the characters and keep them going until the session ends. For `trigger`,
    fire the one event and return."""
    wants = set().union(*granted.values())
    # `house` is what the grown-ups set for the household; `home` is that, as it applies to
    # whoever is at the keyboard (a grown-up signed in as themselves has no bedtime).
    house = house or home
    me = who.kind()  # "" unless this person was added as a child or as a grown-up
    backend = SwayBackend()
    if args.command == "watch":
        wait_for_a_screen(backend)
    link = blocker = None
    # The household's own rules (chosen websites, homework sites, looking out for unkind
    # messages) need the browser whoever lives here, not only when the owl does.
    if args.command == "watch" and ("browser.tabs.read" in wants or home.kid or home.web == "list"):
        link = browser.BrowserLink()
        browser.serve(link)
        if not home.kid:   # a grown-up's companion follows along in the words of the pages, as they go (chard/sense.py)
            link.sense = Sense()
    frames = Frames()      # small pictures of what held them, at the moments that showed it (memory only)
    # Pictures the page does not describe, in a post that held them: seen on this computer (chard/vision.py).
    vision = Vision() if link is not None and link.sense is not None else None
    if vision is not None and not vision.ready():
        vision = None
    if "network.block" in wants:
        blocker = SudoBlocker()

    players = []

    def everyone_hears(event):
        """Tell them all. Where it is news from the household (time is up, homework is done),
        one of them says so, the owl if it lives here, and the rest only show what they feel."""
        lead = None
        if event["type"] in ONE_VOICE:
            able = [p for p in players if p.runtime.listens_for(event["type"])]
            lead = next((p for p in able if p.runtime.pack.id in ("teacher", "sage")), able[0] if able else None)
        for player in players:
            player.hear(event if lead is None or player is lead else dict(event, quietly=True))

    def tell_others(sender, name, ctx):
        for player in players:
            if player.runtime.pack.id != sender:
                player.hear({"type": f"peer.{name}", "from": sender, "like": ctx.get("like"),
                             "tab": ctx.get("tab"), "window": ctx.get("window")})

    for index, pack in enumerate(packs):
        settings = dict(pack.settings, **overrides)
        mine = granted[pack.id]
        runtime = Runtime(
            pack, backend, SocketStage(who=pack.id), journal, granted=mine, settings=settings,
            browser=link if "browser.tabs.read" in mine else None,
            blocker=blocker if "network.block" in mine else None,
            brain=Brain(model=settings.get("brain_model", DEFAULT_MODEL), for_child=home.kid)
            if "cloud.model" in mine else None,
            may_learn=home.may_learn, hour=lambda: wall_clock() // 60,
            memory=memories[pack.id], home_x=HOME_X + HOME_SPACING * index,
            peers=lambda me=pack.id: [p.id for p in packs if p.id != me],
            announce=lambda name, ctx, me=pack.id: tell_others(me, name, ctx),
        )
        if runtime.brain is not None and os.environ.get("CHARACTEROS_SCRIPTED_THINK"):   # (desktop tests only: brain.Scripted)
            runtime.brain = Scripted(os.environ["CHARACTEROS_SCRIPTED_THINK"], runtime.brain)
        runtime.floor, runtime.rail = (DOCK_HEIGHT, RAIL) if args.dock else (0, 0)
        runtime.sense = link.sense if link is not None and "browser.tabs.read" in mine else None
        # Where the ground they live on begins: past the rail, and past the box a grown-up says things in.
        runtime.left = (RAIL + (246 if not home.kid else 0)) if args.dock else 0
        runtime.home_x += runtime.left
        runtime.start()
        players.append(Player(runtime))

    if args.command == "trigger":
        fired = sum(player.runtime.handle({"type": args.event}) for player in players)
        print(f"{', '.join(p.id for p in packs)}: {fired} rule(s) fired for {args.event}")
        return 0 if fired else 1

    # A grown-up and their companion keep a notebook: what was read, said and thought.
    notebook = Notebook(default_notebook()) if not home.kid and args.command == "watch" else None
    night = dreams.Night(dreams.default_night())   # (what the Fox dreamt of lately)
    # ...and the system files away what they read and write, to look things up in later.
    library = Library(default_library()) if notebook is not None else None
    # ...and the pencil marks in the margins of what they read: theirs, and the Fox's.
    margin = Margin(default_margin()) if notebook is not None else None
    # The room's mood (chard/mood.py), for grown-ups: warm toward midnight, frost while deep in
    # one window, dust on what is not touched, a heavier feed, the drawer.
    room = Room(default_margin().parent / "room.json") if not home.kid else None
    yarn = ThreadDesk() if library is not None and not home.kid else None   # (what they keep coming back to: chard/threads.py)
    yarn_at = [time.monotonic() + float(os.environ.get("CHARACTEROS_THREADS_AFTER", 20))]
    gifts = Gifts() if yarn is not None else None   # (once a day, from their own reading: chard/gifts.py)
    gift_now = [None]
    yesterday = Yesterday() if not home.kid else None   # (where their caret was, to wait in tomorrow: chard/yesterday.py)
    yesterday_at = [0.0]
    mood_sent = [None]
    heavy_sent = {}   # tab id -> how heavy its scroll was last made
    if margin is not None and link is not None:
        link.on_margin = on_margin(link, margin, journal)
    if link is not None and getattr(link, "margin_on", None) is not None:
        link.margin_on(margin is not None)   # (their own pencil in a page's margin, only where it is kept)
    reminders = Reminders(default_reminders()) if notebook is not None else None
    # ...and what they are meant to be doing: said outright, or gathered from what has been in front.
    attention = attending.Attention(attending.default_path()) if notebook is not None else None
    stray = {"host": None, "since": 0.0, "asked": 0.0, "left": 0.0}   # a visit, just now, to a place time goes
    goal_shown = [None]
    session_began = time.time()
    filed_at = [time.time() - 14 * 86400]   # their own documents are looked over from a fortnight back
    margins = set()                         # pages whose note in the margin has been shown this sitting
    # The system's own map of what this child does; the characters draw on it.
    interests = Interests(default_interests())
    interests_saved = [0.0]
    # Everything they remember, on a page of its own, where any of it can be taken back.
    def let_go(key):   # (what was removed there is dropped from what they are holding in their heads too)
        if key in ("notebook", "library"):
            for p in players:
                p.runtime.chat.clear()
        journal.record("user", "forgot", {"what": key}, True)
    kept = remembered.Remembered([(p.id, p.name) for p in packs], memory=args.memory or default_memory(), notebook=notebook,
                                 library=default_library() if library is not None else None, reminders=reminders,
                                 interests=interests, attention=attention,
                                 looks=Path(journal.path).parent / "sent" if journal.path else None, changed=let_go)
    kept.state = Path(journal.path).parent if journal.path else None   # (what it took in, as Markdown to copy)
    # What was in front of them in the browser, kept a week, so any moment can be rebuilt (chard/rewind.py).
    rewind = Rewind(kept.state / "rewind.jsonl") if kept.state is not None and link is not None and link.sense is not None else None
    rewound = [0.0]
    # Once a night, the day thought over with the AI, and the model of them kept up to date (chard/digest.py).
    digestion = Digestion(Model(kept.state / "model-of-you.json"), kept.state) if rewind is not None else None
    kept.digestion = digestion
    digest_at = [time.time() + 60]
    ahead = ReadAhead(library, journal) if rewind is not None and library is not None else None   # (articles in posts that held them)
    if link is not None and getattr(link, "sense", None) is not None:   # (what it follows in the browser now, to see for yourself)
        kept.following, kept.frames = link.sense.context, frames
    kept_at = None
    if args.command == "watch" and args.dock:
        try:
            _server, kept_at = remembered.serve(kept)
        except OSError as e:
            print(f"the page of what they remember could not be served: {e}", file=sys.stderr)
    for player in players:
        player.runtime.interests = interests
        player.runtime.notebook = notebook
        player.runtime.library = library
        player.runtime.reminders = reminders
        player.runtime.ask_system = lambda kind, what, me=player.runtime.pack.id: happened.put(
            ("signal", {"name": "goal.set", "text": what} if kind == "goal" else
             {"name": "point.words", "text": what, "who": me} if kind == "point" else {"name": "act", "what": what, "who": me}))
        player.runtime.open_page = lambda address: subprocess.Popen(
            [str(REPO / "desktop" / "open-site.sh"), address], start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        player.runtime.arrive()
    welcomed = greeted = False
    for player in players:
        player.runtime.stage.walk_to(player.runtime.home_x)  # walk on so you can see who is here
        player.eyes = SocketStage(who=player.runtime.pack.id)
        player.start()
        # A character that has never met this user gets to introduce itself, once.
        memory = player.runtime.memory
        if player.runtime.listens_for("first.meeting") and not memory.moments(("met",)) \
                and not player.runtime.settings.get("skip_welcome"):
            memory.remember("met")
            if not welcomed:  # one guide is enough; the others just turn up
                welcomed = True
                player.hear({"type": "first.meeting"})
        elif not greeted and not welcomed and player.runtime.listens_for("session.start") \
                and not player.runtime.settings.get("skip_welcome"):
            greeted = True  # an old friend says hello in its own way; one is enough
            player.hear({"type": "session.start"})
    if newly_updated():
        for player in players:  # the system is a newer one than last time: somebody mentions it
            if player.runtime.listens_for("system.updated"):
                player.hear({"type": "system.updated"})
                break
    by_id = {player.runtime.pack.id: player for player in players}
    # Which apps count as browsers is the daemon's business: take every pack's word for it.
    browser_apps = set(overrides.get("browser_apps", ())) | BROWSERS
    for pack in packs:
        browser_apps.update(pack.settings.get("browser_apps", ()))
    # On a child's computer, look out for unkind messages on social sites (nothing leaves the machine).
    social = overrides.get("social_sites") or kindness.SOCIAL_SITES
    kind_watch = kindness.Watch(
        link.read_page if link else (lambda tab_id: None),
        lambda tab, kind, excerpt: happened.put(("signal", {"name": "page.unkind", "host": tab.host, "kind": kind,
                                                            "excerpt": excerpt[:160]})),
        sites=social) if home.kid and home.watch_social else None
    homework = Homework()
    in_homework = [None]  # (minutes left, out of how many) while it is homework time
    def spent(host):
        """The limited site this address belongs to, if its minutes for today are used up."""
        for site, minutes in home.site_minutes:
            if (host == site or host.endswith("." + site)) and \
                    interests.site_seconds_today(site) >= (minutes + interests.earned_today()) * 60:
                return site
        return None

    site_warned = set()  # (day, site) already given their five-minute warning
    distractions = tuple(overrides.get("distractions") or DISTRACTIONS)   # the places time goes
    dimmed = {}  # windows drawn faint just now: id -> how faint
    deep = {"until": 0.0, "length": 0, "strays": 0, "on": False}  # quiet to work in, asked for by a grown-up
    def deep_now():
        return time.monotonic() < deep["until"]
    for player in players:
        player.quiet = deep_now
    watcher = Watcher(backend, link, browser_apps, blocker, spent=spent,
                      distracting=lambda host: deep_now() and kindness.is_social(host, distractions),
                      allowed=lambda: (tuple(home.homework_sites) or HOMEWORK_SITES) if in_homework[0]
                      else home.allowed())
    dock = {}
    if args.dock:
        # Some pictures on the dock are only for a grown-up (a terminal), or only for a child.
        apps = [a for a in json.loads(Path(args.dock).read_text())
                if a.get("for", "kid" if home.kid else "grownup") == ("kid" if home.kid else "grownup")]
        dock = {app["id"]: app for app in apps}
        SocketStage()._send(cmd="dock", apps=apps)
    if dock and clock_unset(home):
        # A new machine does not know where it is, and bedtime is no use on the wrong clock.
        for player in players:
            if player.runtime.listens_for("clock.unset"):
                player.hear({"type": "clock.unset"})
                break
    def write_start_page():
        """The browser's start page: this person's own, with what they were looking at."""
        if home.kid:
            startpage.write(who.get_name(), interests.topics(), home.allowed())
        else:
            reads = [(r["text"], r.get("url", "")) for r in reversed(notebook.rows) if r["kind"] == "read" and r.get("url")] if notebook else []
            began = dreams.night_began()   # (last night's, until six this evening)
            star = next((r for r in reversed(journal.read()[-600:]) if r.get("action") == "shooting_star" and r["ts"] >= began), None)
            rose = next((r for r in reversed(journal.read()[-600:]) if r.get("action") == "sunrise" and r["ts"] >= began), None)
            dreamt = night.of(dreams.words(notebook.rows, hours=40, most=40)) if notebook is not None else []
            startpage.write(who.get_name(), grownup=True, reads=reads, hour=wall_clock() // 60,
                            companion=next((p.runtime.pack.name for p in players if p.runtime.listens_for("ask.selection")), "Your companion"),
                            night_note=startpage.night_note(star["ts"] if star else None, bool(star and star["args"].get("seen")),
                                                           slept=bool(star and star["args"].get("slept")), dreamt=dreamt,
                                                           sunrise=rose["ts"] if rose else None,
                                                           shower=star["args"].get("shower") if star else None))

    if dock:
        write_start_page()
    happened = queue.Queue()  # from the shell: what happened to bodies, and what the user did
    threading.Thread(target=feed_world, daemon=True,
                     args=(backend, "windows.read" in wants, happened)).start()
    if "windows.read" in wants and hasattr(backend, "follow"):
        # The compositor says the moment a window opens, closes, comes forward or changes its title
        # (a browser's title changes with its page): look now, not at the next once-a-second poll.
        backend.follow(stirred_by(happened))
    dropin ={"busy": False, "wrote": None}   # a character has dropped in to write a line: what it wrote, until kept or taken back
    # The characters' own seat: a second pointer and keyboard beside the person's, made now and
    # kept, because a program only ever listens to the seats that were there when it started.
    seat = {"hands": None, "before": set()}
    # Everything else they do with you on the screen: piloting and showing, leading and pointing,
    # carrying, a tug on the pointer and a paw on the door, the post, their room, the night shift.
    state = {"away": False, "curfew": None, "film": False}
    company = Company(backend, players, link, journal, dock, happened, notebook=notebook, attention=attention, watcher=watcher,
                      browser_apps=browser_apps, kid=home.kid, deep_now=deep_now, distractions=distractions,
                      busy_now=lambda: ("deep work" if deep_now() else "a film" if state["film"] else "away" if state["away"]
                                        else "night" if state["curfew"] else ""),
                      selected=lambda: selected_text(link, watcher), name=who.get_name()) if args.command == "watch" else None
    if company is not None:
        company.reminders = reminders
        company.margin = margin
        company.dreamt = night   # (what the Fox dreamt of: a page burnt goes from its dreams too)
        company.pilot.before = Before()   # (your files as they were before each of its jobs: chard/undo.py)
        company.threads = yarn
        company.model_of_you = digestion.model if digestion is not None else None
        company.yesterday = yesterday
        company.library, company.gifts = library, gifts
        company.pilot.world_changed = company.files_changed
        company.use_sense(link.sense if link is not None else None, frames)
        if link is not None and link.sense is not None:   # (what the pages do while the Fox works the screen is not theirs)
            link.sense.fox_at_work = company.pilot.at_work
        if link is not None and link.sense is not None:   # (a PDF open in the browser: its words, read apart)
            company.pilot.documents = Documents()
    # The Fox's System One: Jev's quick judgments of every page that comes up (chard/eyes.py) and of
    # what they ask of it (Company.route). Off without a TypeSafe key: the Fox then goes on as before.
    jev = jevs.connect()
    fox_eyes = None
    if company is not None:
        company.jev = jev if jev.on else None
        if jev.on and company.fox is not None and args.dock:
            fox = company.fox
            fox_eyes = Eyes(jev, fox.runtime.pack.id, stage=SocketStage(who=fox.runtime.pack.id), journal=journal,
                          sense=link.sense if link is not None else None,
                          busy=lambda: company.pilot.busy or bool(company.busy_now()) or fox.shooed(),
                          goal=lambda: (attention.goal or {}).get("what", "") if attention is not None else "",
                          interests=lambda: fox.runtime.memory.notes(8),
                          browser_window=lambda: next((w for w in backend.list_windows() if w.focused and w.app_id in browser_apps), None),
                          quiet=lambda: state["away"] or state["curfew"] is not None)
            company.looker = fox_eyes
            fox.attending = fox_eyes.attending
            fox_eyes.hold = fox.hold
            if link is not None:   # (the moment the browser says the page changed, not at the next poll)
                link.on_front = fox_eyes.arrived
                link.on_signals = lambda: happened.put(("wake", None))   # (a selection, a post they stayed on: seen now, not at the next poll)
            threading.Thread(target=jev.warm, daemon=True).start()
            print(f"eyes: open, judging with {jev.model}", file=sys.stderr, flush=True)
    print(f"jev: {'on' if jev.on else 'off (' + str(jev.disabled) + ')'}; company {'yes' if company is not None else 'no'}; "
          f"fox {'yes' if company is not None and company.fox is not None else 'no'}; dock {'yes' if args.dock else 'no'}",
          file=sys.stderr, flush=True)
    if company is not None and args.dock:
        company.start_post()   # (notifications are letters from now on)
        kept.postbook = company.carrier.book

    def take_a_seat():
        try:
            # (Where the screen is being watched from another machine, the viewer's server must have
            # the screen first: only one program may hold its power switch, and the viewer cannot do without.)
            time.sleep(float(os.environ.get("CHARACTEROS_SEAT_AFTER", 0)))
            seat["before"] = {w.id for w in backend.list_windows()}
            hands = Hands(own=True)
            hands.scale = hands.wide / backend.output_size()[0]
            # (No "seat <its seat> ..." setting of any kind: the compositor then sorts the input devices
            # again, and the seat's own pointer and keyboard fall back onto the person's seat, so its
            # presses and keys move their keyboard. The session's "seat * hide_cursor" hides its arrow
            # when idle; while it works, the shell draws its cursor as its own.)
            hands.pointer(hands.wide / hands.scale - 2, 2)
            seat["hands"] = hands
            if company is not None:
                company.on_seat(hands, seat["before"])
        except Exception as e:  # no second seat: it types with a second keyboard on theirs instead
            print(f"no seat of their own for the characters: {type(e).__name__}: {e}", file=sys.stderr)

    if args.command == "watch" and args.dock and not home.kid:
        threading.Thread(target=take_a_seat, daemon=True).start()
    shooed_until = [0.0]
    # Looking up at the screen of its own accord, now and then: seen to (the screen blinks, a card
    # shows the picture), and able to be undone before it is thought about.
    pace = overrides.get("glance_minutes", GLANCE_MINUTES)
    glance = {"at": time.monotonic() + 60 * random.uniform(*pace) if pace else float("inf"), "pending": None, "last": None, "n": 0,
              "flyby_at": float("inf"), "visit_until": 0.0, "looker": None}
    curtain = Curtain()  # a film has the whole screen: nobody is there, so nobody watches
    for player in players:
        # (Sent away, they see nothing; but one of them may fly past to look in, and is there while it does.)
        player.shooed = lambda me=player: (time.monotonic() < shooed_until[0] and not (
            me is glance.get("looker") and time.monotonic() < glance["visit_until"])) or curtain.down
    usage = Usage(default_usage())
    control = SocketStage()        # for things the daemon itself tells the shell
    control._send(cmd="sound_settings", on=home.sound, read_aloud=home.read_aloud)
    control._send(cmd="audience", kid=home.kid)
    # Where their eyes are, from the Mac's camera (mac/gaze.py), weighing what held them in the browser.
    browser_front = [None]   # (the browser window in front just now, from the loop below)
    gaze = Gaze(screen=backend.output_size, dot=lambda at: control._send(cmd="gaze_dot", at=at),
                seen=lambda at: control._send(cmd="gaze_seen", at=at),
                on_change=lambda live: (control._send(cmd="gaze_live", on=live),
                                        journal.record("user", "gaze_on" if live else "gaze_off", {}, True)))
    if args.command == "watch" and args.dock and link is not None and link.sense is not None:
        try:
            gaze.serve()

            def eyes_to_the_sense(sense=link.sense):
                while True:
                    time.sleep(0.1)
                    window, tab = browser_front[0], sense.front_tab
                    if not gaze.live or window is None or tab is None:
                        continue
                    on = gaze.on_page(window, sense.viewport(tab))
                    if on is not None:
                        sense.look(tab, *on)
            threading.Thread(target=eyes_to_the_sense, daemon=True).start()
        except OSError as e:
            print(f"the gaze port could not be opened: {e}", file=sys.stderr)

    def see_it(event, region):
        """A post that held them, its pictures described on this computer: the sense and the library say
        what is in them from now on (the picture itself is not kept), and the journal what was seen."""
        jpeg = backend.screenshot(region, scale=1)
        what = str(event.get("what") or "")

        def seen(words, ms):
            link.sense.saw(what, words)
            if library is not None:
                library.amend(held_source(event), held_text(dict(event, what=link.sense.seen_in(what))))
            journal.record("fox", "saw_here", {"page": str(event.get("page") or "")[:120], "what": unmarked(what)[:160],
                                               "saw": words, "ms": ms}, True)
        if jpeg and vision is not None:
            vision.later(jpeg, seen)

    def note_the_night():
        """The Fox's night in the notebook: tonight's shooting stars and what it dreamt of (one entry a night)."""
        if notebook is None:
            return
        began = dreams.night_began()
        stars = [(r["ts"], bool(r["args"].get("seen")), bool(r["args"].get("slept"))) for r in journal.read()[-800:]
                 if r.get("action") == "shooting_star" and r["ts"] >= began]
        rose = next((r["ts"] for r in reversed(journal.read()[-800:]) if r.get("action") == "sunrise" and r["ts"] >= began), None)
        shower = next((r["args"]["shower"] for r in reversed(journal.read()[-800:])
                       if r.get("action") == "shooting_star" and r["ts"] >= began and r["args"].get("shower")), None)
        gazed = next((r["ts"] for r in journal.read()[-800:] if r.get("action") == "moon_gaze" and r["ts"] >= began), None)
        dreamt = night.of(dreams.words(notebook.rows, hours=40, most=40), hours=max(0.0, (time.time() - began) / 3600), most=6)
        notebook.note_night(dreams.sky(stars, sunrise=rose, shower=shower, gazed=gazed), dreamt, began=began)

    def tell_dreams():
        """What the Fox may dream of, asleep: a word from each page read today (chard/dreams.py)."""
        if notebook is not None and dock:
            try:
                control._send(cmd="dreams", words=dreams.words(notebook.rows))
            except (OSError, RuntimeError) as e:
                print(f"could not tell the Fox what it may dream of: {e}", file=sys.stderr)
    tell_dreams()
    # Recording a sitting, to show someone what you mean: only where a folder for it is set up.
    recordings = os.environ.get("CHARACTEROS_RECORDINGS") if args.command == "watch" else None
    recording = {"proc": None, "folder": None, "began": 0.0, "notes": 0}
    if recordings:  # (a recorder left running by a daemon that has since restarted)
        subprocess.run(["pkill", "-f", "desktop/[r]ecord.py"], capture_output=True)
    control._send(cmd="recording", available=bool(recordings), on=False)  # what there is to say with one press differs
    clock.use(home.timezone)
    control._send(cmd="timezone", zone=home.timezone)
    control._send(cmd="cast", who=[p.id for p in packs])  # anyone left over from before goes
    control._send(cmd="hearth", on=room is not None and library is not None)   # (the little fireplace, for forgetting a page)
    launcher = Launcher(backend, lambda command: subprocess.Popen(
        command, shell=True, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        cwd=os.path.expanduser("~")))  # so that "Save" starts in their own things, not the system's
    shown_left = None              # what the dock was last told about the time left today
    drawings = Drawings(drawing_apps(dock))  # notices when a picture has just been made
    panel_open = False             # the grown-ups' settings are open and unlocked
    panel_pin = ""                 # the PIN they were opened with, for the root helper
    guesses = PinGuard()           # five wrong PINs and it stops listening for a while
    restart_needed = False         # a change that only takes effect with a fresh start
    curfew = None                  # why the screen is asleep right now, if it is
    extra_until = 0.0              # a grown-up gave more time until then
    break_until = 0.0              # a grown-up called a break until then
    warned = set()
    sky_at = None
    sky_part = [None]              # which of the day's skies is hanging behind the windows
    at_keyboard_since = time.monotonic()
    away = False
    next_poll = 0.0
    while True:
        now = time.monotonic()
        if now >= next_poll:
            next_poll = now + 1
            if dock:
                try:
                    keep_clear_of_dock(backend, DOCK_HEIGHT, rail=RAIL)
                except (RuntimeError, OSError):
                    pass
                try:
                    windows_now = backend.list_windows()
                except (RuntimeError, OSError):
                    windows_now = []
                filling = any(w.fullscreen for w in windows_now)
                picture = drawings.see(windows_now)
                if picture is not None and not curfew:
                    # They have just shut the drawing app with a new picture saved.
                    if control._send(cmd="question", about="doodle.alive", text="Bring your drawing to life?",
                                     yes="Yes!", no="Not now").get("asked"):
                        drawings.offer(picture)
                change = curtain.see(filling, now)
                if change is not None:
                    control._send(cmd="curtain", on=change)
                state["film"] = curtain.down
            if company is not None:
                state.update(away=away, curfew=curfew)
                company.tick(now)
            sense = link.sense if link is not None else None
            if sense is not None:
                # What happened in the pages that is worth a reaction at once (a video watched
                # round again, a post they stayed on, words copied): to the characters' reflexes.
                front_now = next((w for w in windows_now if w.focused), None) if dock else None
                in_browser = front_now if front_now is not None and front_now.app_id in browser_apps else None
                browser_front[0] = in_browser
                sense.browser_focused = (in_browser is not None) if dock else None

                def to_eyes_first(event, window=in_browser):
                    # (what held them goes into the Fox's eyes, judged; anything the eyes do not take, to the rulebook)
                    if fox_eyes is not None and ((event["type"] in fox_eyes.HOLDS and fox_eyes.held_by(event, window)) or
                                                 (event["type"] in fox_eyes.NOTES and fox_eyes.noted(event, window))):
                        for player in players:
                            if player is not company.fox:
                                player.hear(event)
                        return
                    everyone_hears(event)
                def look_closer(event, window=in_browser, tab=getattr(watcher, "_tab", None)):
                    if vision is None or window is None or private_just_now(window, tab):
                        return
                    region = item_region(window, sense.viewport(event.get("tab_id")), event.get("top"), event.get("span"),
                                         backend.output_size())
                    if region is not None:
                        threading.Thread(target=see_it, args=(event, region), daemon=True).start()

                if rewind is not None and in_browser is not None and not away and curfew is None \
                        and time.time() - rewound[0] >= REWIND_EVERY and not private_just_now(in_browser, getattr(watcher, "_tab", None)):
                    rewound[0] = time.time()
                    threading.Thread(target=lambda: rewind.record(sense.context(budget=4000) or {}), daemon=True).start()
                relay_signals(sense, to_eyes_first, library, in_browser, look_closer=look_closer, ahead=ahead,
                              quiet=away or curfew is not None, reader=company.pilot.documents if company is not None else None)
                due = sense.frame_due()
                if due is not None and front_now is not None and front_now.app_id in browser_apps and not away \
                        and curfew is None and not private_just_now(front_now, getattr(watcher, "_tab", None)):
                    threading.Thread(target=take_frame, args=(backend, frames, front_now, due[1], sense), daemon=True).start()
            if notebook is not None and dock:
                glance["looker"] = glance["looker"] or next(
                    (p for p in players if p.runtime.listens_for("glance.look") and "screen.see" in p.runtime.granted), None)
                looker, sent_away = glance["looker"], time.monotonic() < shooed_until[0]
                usable = looker is not None and looker.runtime.brain is not None and not looker.runtime.brain.disabled \
                    and not away and curfew is None and not deep_now()
                if usable and sent_away and now >= glance["flyby_at"]:
                    # Sent away ten minutes ago: it flies past to look in, and is gone again.
                    glance.update(flyby_at=now + 16 + overrides.get("flyby_seconds", FLYBY_AFTER), visit_until=now + 16, at=now + 3.0)
                    control._send(cmd="visit", who=looker.runtime.pack.id, seconds=16)
                    journal.record(looker.runtime.pack.id, "fly_past", {}, True)
                visiting = now < glance["visit_until"]
                front_now = next((w for w in windows_now if w.focused), None)
                seen_tab = getattr(watcher, "_tab", None) if front_now is not None and front_now.app_id in browser_apps else None
                moment = None
                if usable and now >= glance["at"] and glance["pending"] is None:
                    ready, moment = focus_moment(glance, now, sense, seen_tab, frames)
                    usable = usable and ready
                if usable and now >= glance["at"] and (visiting or not sent_away) and glance["pending"] is None:
                    glance.pop("due_since", None)
                    glance["at"] = now + 60 * random.uniform(*pace) if pace else float("inf")
                    if front_now is not None and not looker.runtime.asleep and not private_just_now(front_now, seen_tab):
                        try:
                            picture = moment["jpeg"] if moment is not None else backend.screenshot(None)
                            glance["n"] += 1
                            thumb = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / f"characteros-glance-{glance['n'] % 4}.png"
                            region = ["-g", f"{front_now.x},{front_now.y} {front_now.w}x{front_now.h}", "-s", "0.25"] if moment is not None \
                                else [*grim_screen(), "-s", "0.12"]   # (what it will look at: that window, or the screen)
                            subprocess.run(["grim", *region, "-t", "png", str(thumb)], capture_output=True, timeout=6)
                            glance["pending"] = {"id": str(glance["n"]), "image": picture, "send_at": now + GLANCE_GRACE, "window": front_now}
                            control._send(cmd="snapshot", id=str(glance["n"]), thumb=str(thumb), grace=GLANCE_GRACE,
                                          by=looker.runtime.pack.name)
                        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                            print(f"could not look at the screen: {e}", file=sys.stderr)
                held = glance["pending"]
                if held is not None and now >= held["send_at"]:
                    what, explicit = attention.task() if attention is not None else (None, False)
                    look = {"type": "glance.look", "image": held["image"], "window": held["window"], "what": what or "",
                            "explicit": explicit, "seconds": 0}
                    glance["pending"], glance["last"] = None, {"id": held["id"], "at": time.time(), "event": look}
                    control._send(cmd="snapshot_state", id=held["id"], state="sent")
                    journal.record(looker.runtime.pack.id, "glance", {"look": held["id"]}, True)
                    looker.hear(look)
            if dropin.get("wrote") and time.monotonic() >= dropin["wrote"]["until"]:
                happened.put(("signal", {"name": "line.timeout"}))   # nobody said: it stays
            if reminders is not None and not away and now - at_keyboard_since > 20:
                # Something they asked to have brought back has come due (perhaps while the
                # computer was off): whoever keeps such things walks up with it, and its page.
                for row in reminders.due()[:2]:
                    keeper = next((p for p in players if p.runtime.listens_for("reminder.due")), None)
                    journal.record("user", "reminder_due", {"what": row["what"]}, True)
                    if keeper is not None:
                        keeper.hear({"type": "reminder.due", "what": row["what"], "seconds": 0})
                    if row.get("url"):
                        subprocess.Popen([str(REPO / "desktop" / "open-site.sh"), row["url"]], start_new_session=True,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if library is not None and int(now) % 30 == 0:
                looked = time.time()
                for path in documents(since=filed_at[0]):
                    library.file_away("wrote", path.name, str(path), read_document(path))
                filed_at[0] = looked - 2
            for app_id in launcher.tick():
                control._send(cmd="starting", app=app_id, seconds=0)  # its window is up
            # Blocks the user committed to are enforced here even while characters are away.
            for event in watcher.poll(now):
                if company is not None:
                    company.saw(event)   # (on the way to a place time goes: a paw on the door)
                if event["type"] == "tab.not_allowed":
                    journal.record("household", "enforce_allowlist", {"host": event["tab"].host}, True)
                if event["type"] == "tab.blocked":
                    journal.record("user", "enforce_block", {
                        "tab": event["tab"].id, "host": event["tab"].host,
                        "minutes_left": event["minutes_left"]}, True)
                if event["type"] == "page.arrived":
                    if fox_eyes is not None and not away and curfew is None:
                        fox_eyes.arrived(event["tab"], event.get("window"))
                    if margin is not None and link is not None:   # (its pencil marks, back in its margin)
                        threading.Thread(target=pencil_back, args=(link, margin, event["tab"]), kwargs={"journal": journal}, daemon=True).start()
                    continue   # (the eyes' business: no rule listens for it)
                if event["type"] == "page.hopping":
                    journal.record("household", "hopping", {"host": event["tab"].host, "pages": event.get("pages")}, True)
                if event["type"] == "tab.distraction":
                    deep["strays"] += 1
                    event["minutes_left"] = max(1, round((deep["until"] - now) / 60))
                    journal.record("user", "deep_work_stray", {"host": event["site"]}, True)
                if event["type"] == "tab.over_budget":
                    journal.record("household", "site_limit", {"host": event["site"]}, True)
                if event["type"] == "tab.dwell":  # five minutes before a site's time for today runs out, say so
                    for site, minutes in home.site_minutes:
                        host = event["tab"].host
                        left = (minutes + interests.earned_today()) * 60 - interests.site_seconds_today(site)
                        key = (time.strftime("%Y-%m-%d"), site)
                        if (host == site or host.endswith("." + site)) and 0 < left <= 300 and key not in site_warned:
                            site_warned.add(key)
                            everyone_hears({"type": "site.soon", "site": site, "minutes_left": max(1, round(left / 60)),
                                            "tab": event["tab"], "window": event.get("window")})
                if notebook is not None and event["type"] == "page.dwell" and READ_AFTER <= event.get("seconds", 0) < READ_AFTER + 2 \
                        and (event["tab"].url.startswith("http") or looks_like_a_document(event["tab"].url)) and event["tab"].title \
                        and not is_private(event["tab"].host) \
                        and not (link is not None and link.sense is not None and link.sense.its(event["tab"].id)):
                    # (not a page the Fox opened, or went to, while it worked, and they have not touched since: that is its reading)
                    if notebook.add("read", clean_title(event["tab"].title), url=event["tab"].url):  # stayed long enough to have read it
                        tell_dreams()
                    if library is not None and link is not None:
                        threading.Thread(target=file_page, args=(library, link, event["tab"],
                                                                 company.pilot.documents if company is not None else None), daemon=True).start()
                    if margin is not None and link is not None:   # (like something they read on another day? a pencil line says so)
                        threading.Thread(target=pencil_connection, args=(link, library, margin, event["tab"].url, event["tab"].id,
                                                                         read_longest(link.sense, event["tab"].id), journal), daemon=True).start()
                if notebook is not None and event["type"] == "page.dwell" and 4 <= event.get("seconds", 0) < 6 \
                        and event["tab"].url.startswith(("http://", "https://")) \
                        and clean_title(event["tab"].title) not in margins and event.get("window") is not None:
                    # (a page of the web: not the start page, "Home", where whatever was said last is no talk "about" it)
                    # Back on a page they talked about on another day: what was said then, in the margin. Once
                    # a sitting for each page, by its title (on X the address changes with every post opened).
                    margins.add(clean_title(event["tab"].title))
                    note = notebook.earlier_on(event["tab"].title, before=session_began - 1800)
                    if note:
                        control._send(cmd="margin", window=event["window"].id, text=note["text"], id=note["ts"],
                                      when=time.strftime("%A %-d %B", time.localtime(note["ts"])), seconds=22)
                        journal.record("user", "margin_note", {"page": clean_title(event["tab"].title)}, True)
                if event["type"] == "tab.dwell" and 20 <= event.get("seconds", 0) < 22:
                    interests.looked_at(topic_of(event["tab"].url, event["tab"].title))  # for the weekly map
                    interests.save()
                    if dock:
                        write_start_page()
                if kind_watch and event["type"] == "tab.dwell":
                    kind_watch.look(event["tab"])
                if event["type"] == "tab.distraction":
                    for player in players:
                        if player.runtime.pack.id == deep.get("lead"):
                            player.hear(event)  # (one of them saying "not now" is enough)
                else:
                    everyone_hears(event)
            if not away:
                for player in players:
                    player.hear({"type": "user.active", "seconds": now - at_keyboard_since})
            # Bedtime and the day's screen time: the household's rules, not a character's.
            now_minutes = wall_clock()
            if dock and now_minutes != sky_at:  # the full desktop gets a sky that follows the day
                if sky_at is not None and now_minutes % 10 == 0:
                    tell_dreams()   # (again now and then: a shell just started can lose what it was told at first)
                sky_at = now_minutes
                try:
                    sky_now = int(sun.sky_minutes(now_minutes))   # (the real sun's time of day: dusk when it sets)
                    part = skyart.part_of_day(sky_now)
                    if part != sky_part[0]:
                        # A plain colour at once, and a moment later the picture of that part of the day.
                        sky_part[0] = part
                        backend.set_background(sky.colour(sky_now))
                        threading.Thread(target=hang_sky, args=(backend, part), daemon=True).start()
                except (RuntimeError, OSError):
                    pass
            if not away and curfew is None:
                usage.add(1)
                front = next((w for w in (windows_now if dock else []) if w.focused), None)
                if attention is not None:
                    # What is in front this second, and whether it is their work or a wander from it.
                    tab = getattr(watcher, "_tab", None) if front is not None and front.app_id in browser_apps else None
                    drifting = bool(tab and tab.host and kindness.is_social(tab.host, distractions))
                    judged = fox_eyes.about(tab.url) if fox_eyes is not None and tab is not None and attention.goal else None
                    if judged is not None:   # (Jev read the page against their goal: what it is, not where it is, decides)
                        drifting = bool(judged.get("wander")) or (drifting and (judged.get("on_goal") or 0.0) < asked_of_jev.YES)
                    if front is not None:
                        key = ("page:" + tab.url.split("#")[0].split("?")[0]) if tab else "app:" + front.app_id
                        label = clean_title(tab.title or tab.host) if tab else clean_title(front.title.lstrip("*~/ ")) or front.app_id
                        attention.note(key, label, window=front.id, tab=tab.id if tab else None,
                                       distraction=drifting or (tab is not None and not tab.url.startswith("http")))
                    what, explicit = attention.task()
                    showing = (attention.goal["what"] if attention.goal else "", "" if explicit or not what else what)
                    if showing != goal_shown[0]:
                        goal_shown[0] = showing
                        control._send(cmd="goal", text=showing[0], inferred=showing[1])
                    if drifting and what and not deep_now() and not attention.excused():
                        if stray["host"] is None or now - stray["left"] > 30:
                            stray.update(host=tab.host, since=now, asked=0.0)   # a fresh wander
                        stray.update(left=now, tab=tab, window=front)
                        patience = 8 if attention.strays else (12 if explicit else 40)
                        thinker = next((p for p in players if p.runtime.listens_for("task.strayed")), None)
                        if not stray["asked"] and now - stray["since"] >= patience * STRAY_PACE:
                            stray["asked"] = now
                            journal.record("user", "task_strayed", {"host": tab.host, "what": what, "explicit": explicit}, True)
                            if thinker is not None:
                                thinker.hear({"type": "task.strayed", "what": what, "host": tab.host, "explicit": explicit,
                                              "tab": tab, "window": front, "seconds": now - stray["since"]})
                        elif explicit and stray["asked"] and now - stray["asked"] >= (20 if attention.strays else 40) * STRAY_PACE:
                            happened.put(("signal", {"name": "task.enforce.now"}))
                            stray["asked"] = now + 3600   # (once: the tab is about to go)
                if front is not None:  # a second of whatever is in front, for the interest map
                    app = next((a["id"] for a in dock.values() if a.get("window") == front.app_id), None)
                    interests.add(app, getattr(watcher, "_host", None) if front.app_id in browser_apps else None)
                    if now - interests_saved[0] >= 20:  # often enough that a power cut loses little
                        interests_saved[0] = now
                        interests.save()
            due = home.curfew(now_minutes, usage.minutes_today()) if time.monotonic() >= extra_until else None
            if time.monotonic() < break_until:
                due = "break"  # a grown-up called a break (dinner): the screen rests until it is over
            to_bed = home.minutes_to_bedtime(now_minutes)
            left = home.daily_minutes - usage.minutes_today() if home.daily_minutes else None
            # Homework time: only the homework apps and sites exist until it is over.
            was, now_hw = in_homework[0], (homework.left(home, now_minutes, time.strftime("%Y-%m-%d")) if dock and due is None else None)
            in_homework[0] = HOMEWORK_NOW[0] = now_hw
            if now_hw and not was:
                homework.strays, homework.stopped_early = 0, False
                journal.record("household", "homework_start", {"minutes": now_hw[0]}, True)
                control._send(cmd="focus", allowed=[*Homework.apps(home), "treat", "power", "settings"])
                everyone_hears({"type": "homework.start", "minutes_left": now_hw[0]})
            elif was and not now_hw:
                # Seen through to the end (not stopped early by a grown-up), it earns a little more
                # of whatever is rationed today.
                earned = home.homework_earns if home.site_minutes and not homework.stopped_early else 0
                if earned:
                    interests.earn(earned)
                    interests.save()
                journal.record("household", "homework_done", {"minutes": was[1], "strays": homework.strays, "earned": earned}, True)
                control._send(cmd="focus", allowed=None)
                for window_id in homework.away:  # what was put away comes back
                    try:
                        backend.bring_back(window_id)
                    except (RuntimeError, OSError):
                        pass
                homework.away = []
                everyone_hears({"type": "homework.done", "earned": earned})
            if now_hw:
                for stray in Homework.strayed(windows_now if dock else [], dock, Homework.apps(home)):
                    try:
                        backend.put_away(stray.id)  # the compositor takes it off the desktop; nothing is lost
                    except (RuntimeError, OSError):
                        continue
                    homework.away.append(stray.id)
                    homework.strays += 1
                    journal.record("household", "homework_put_away", {"app": stray.app_id}, True)
                    everyone_hears({"type": "homework.strayed"})
            # Quiet to work in: over when its time is up (or it was called off).
            if deep["on"] and not deep_now():
                deep["on"] = False
                journal.record("user", "deep_work_done", {"minutes": deep["length"], "strays": deep["strays"]}, True)
                for player in players:
                    player.hear({"type": "deepwork.done" if player.runtime.pack.id == deep.get("lead") else "deepwork.over",
                                 "seconds": deep["length"] * 60})
            deep_left = (max(1, round((deep["until"] - now) / 60)), deep["length"]) if deep_now() else None
            # While they work, everything but the window they are working in falls back: the
            # compositor draws the others faint. (Only it can: no program may dim another's window.)
            try:
                # (a child's: faint; a grown-up's: frosted glass, which the overlay draws, see below)
                wanted = {w.id: (1.0 if w.focused or not deep_now() or room is not None else FADED) for w in (windows_now if dock else [])}
                for window_id, opacity in wanted.items():
                    if dimmed.get(window_id, 1.0) != opacity:
                        backend.set_opacity(window_id, opacity)
                dimmed.clear()
                dimmed.update({w: o for w, o in wanted.items() if o != 1.0})
            except (RuntimeError, OSError):
                pass
            if yesterday is not None and dock and not away and now >= yesterday_at[0]:   # where their caret is, if they are writing
                yesterday_at[0] = now + 10
                note_where_they_write(yesterday, windows_now)
            if digestion is not None and dock and company is not None and now >= digest_at[0]:   # (once a night: the day thought over)
                digest_at[0] = now + 300
                day = digestion.due(away)
                if day is not None:
                    digestion.later(company.brain, day, journal)
            if yarn is not None and dock and now >= yarn_at[0]:   # (an hour apart: threads grow over weeks)
                yarn_at[0] = now + float(os.environ.get("CHARACTEROS_THREADS_EVERY", 3600))
                threading.Thread(target=look_for_threads, args=(yarn, library, control, journal, everyone_hears, company),
                                 daemon=True).start()
            if room is not None and dock and curfew is None:
                feel_the_room(room, windows_now, away, getattr(watcher, "_tab", None), browser_apps, distractions,
                              control, link, backend, journal, everyone_hears, mood_sent, heavy_sent,
                              deep_now() and next((w.id for w in windows_now if w.focused), None))
            showing = now_hw or deep_left or (time_left(to_bed, left, home.daily_minutes) if due is None else None)
            if showing != shown_left:  # the dock shows a child how much of today is left
                shown_left = showing
                control._send(cmd="time_left", minutes=showing and showing[0], of=showing and showing[1])
            for name, minutes in (("bedtime.soon", to_bed), ("limit.soon", left)):
                if due is None and minutes is not None and 0 < minutes <= 10 and name not in warned:
                    warned.add(name)
                    if curtain.lift(now, 25):  # the warning matters more than the film
                        control._send(cmd="curtain", on=False)
                    everyone_hears({"type": name, "minutes_left": max(1, round(minutes))})
            if due != curfew:
                was, curfew = curfew, due
                if curfew:
                    usage.save()
                    if curfew != "break":  # (a break was written down when it was called)
                        journal.record("household", curfew, {}, True)
                    control._send(cmd="night", reason=curfew, pin=bool(home.pin_hash))
                    for player in players:  # a break is not bedtime: nobody says goodnight
                        player.hear({"type": "break.start" if curfew == "break" else "bedtime", "reason": curfew})
                else:
                    warned.clear()
                    control._send(cmd="day")
                    # (Let back up by a grown-up's PIN at ten at night is not "good morning".)
                    everyone_hears({"type": "break.over" if was == "break" else
                                    "night.lifted" if time.monotonic() < extra_until else "morning"})
        try:
            kind, payload = happened.get(timeout=max(0.02, next_poll - time.monotonic()))
        except queue.Empty:
            continue
        if kind == "wake":
            next_poll = 0.0
            continue
        if kind == "body":
            body_of, name = payload["who"], payload["name"]
            if body_of in by_id:
                event = {"type": f"character.{name}"}
                if "window" in payload:  # set down on a window: that is what it is looking at
                    event["window"] = next((w for w in backend.list_windows() if w.id == payload["window"]), None)
                if isinstance(payload.get("back"), list) and len(payload["back"]) == 2:   # (handed a window: where it was)
                    event["back"] = [int(v) for v in payload["back"]]
                if isinstance(payload.get("at"), list) and len(payload["at"]) == 2:   # (and where they let it go)
                    event["at"] = [int(v) for v in payload["at"]]
                by_id[body_of].hear(event)
                tell_others(body_of, name, {})
            continue
        name = payload.get("name")
        if company is not None and company.signal(name, payload):
            continue
        if name == "shoo":
            shooed_until[0] = time.monotonic() + float(payload.get("minutes", 60)) * 60
            journal.record("user", "shoo", {"minutes": payload.get("minutes", 60)}, True)
        elif name == "back":
            shooed_until[0] = 0.0
        elif name == "margin.closed":   # they closed the note in the margin: it is not brought back
            if notebook is not None and notebook.close_margin(payload.get("id")):
                journal.record("user", "margin_closed", {}, True)
        elif name == "snapshot.undo":
            # "Not that one." Before the grace is up, nothing has been done with it and nothing is;
            # after, the copy that was kept is deleted (what was said about it cannot be unsaid).
            held, last = glance["pending"], glance["last"]
            if held is not None and held["id"] == str(payload.get("id")):
                glance["pending"] = None
                journal.record("user", "glance_called_off", {"look": held["id"], "seen": False}, True)
            elif last is not None and last["id"] == str(payload.get("id")):
                last["event"]["called_off"] = True   # if it has not got round to thinking about it yet, it will not
                last["event"].pop("image", None)
                gone = 0
                for row in journal.read()[-40:]:
                    shot = (row.get("args") or {}).get("screenshot")
                    if row.get("action") == "think" and shot and row.get("ts", 0) >= last["at"] - 1:
                        try:
                            os.remove(shot)
                            gone += 1
                        except OSError:
                            pass
                journal.record("user", "glance_forgotten", {"look": last["id"], "seen": True, "pictures_deleted": gone}, True)
            control._send(cmd="snapshot_state", id=str(payload.get("id")), state="gone")
        elif name == "fox.dreamt":   # what it dreamt of, asleep (shell/dream.py): for the morning's start page
            night.add(str(payload.get("word") or ""))
            if dock and not home.kid:
                write_start_page()
                note_the_night()
        elif name == "sky.meteor":   # a shooting star went over the desktop (shell/meteor.py): kept, for the morning
            journal.record("fox", "shooting_star", {"seen": "fox" in (payload.get("seen") or []),
                                                    "slept": "fox" in (payload.get("asleep") or []),
                                                    "shower": payload.get("shower") or None}, True)
            if dock and not home.kid:
                write_start_page()
                note_the_night()
        elif name == "sky.gaze":   # the Fox sat and looked up at the moon (shell/meteor.py): the night's first, kept
            began = dreams.night_began()
            if dock and not home.kid and not any(r.get("action") == "moon_gaze" and r["ts"] >= began
                                                 for r in journal.read()[-800:]):
                journal.record("fox", "moon_gaze", {}, True)
                note_the_night()
        elif name == "sky.sunrise":   # the Fox got up to watch the sun rise (shell/meteor.py): kept, for the morning
            journal.record("fox", "sunrise", {"slept": bool(payload.get("slept"))}, True)
            if dock and not home.kid:
                write_start_page()
                note_the_night()
        elif name == "record.toggle" and recordings:
            if recording["proc"] is None:
                folder = Path(recordings) / time.strftime("%Y%m%d-%H%M%S")
                folder.mkdir(parents=True, exist_ok=True)
                recording.update(folder=folder, began=time.time(), notes=0, journal_from=len(journal.read()), proc=subprocess.Popen(
                    [sys.executable, str(REPO / "desktop" / "record.py"), str(folder)], start_new_session=True,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
                (Path(recordings) / "latest").write_text(str(folder) + "\n")
                journal.record("user", "recording_started", {"folder": str(folder)}, True)
            else:
                finish_recording(recording, journal)
            control._send(cmd="recording", available=True, on=recording["proc"] is not None, notes=recording["notes"])
        elif name == "record.note" and recording["proc"] is not None:
            # What they noticed, in their words, with the moment it was about and a full-size picture of it.
            recording["notes"] += 1
            at = round(time.time() - recording["began"], 1)
            picture = f"note-{recording['notes']:02d}.jpg"
            with (recording["folder"] / "notes.jsonl").open("a") as f:
                f.write(json.dumps({"t": at, "n": recording["notes"], "text": str(payload.get("text", ""))[:600], "picture": picture},
                                   ensure_ascii=False) + "\n")
            subprocess.Popen(["grim", *grim_screen(), "-c", "-t", "jpeg", "-q", "85", str(recording["folder"] / picture)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            control._send(cmd="recording", available=True, on=True, notes=recording["notes"])
        elif name == "dock.said":
            # Typed into the box on the dock: a goal if it is plainly one, else it is said to
            # whoever does the talking here (the Owl, where it lives).
            words = str(payload.get("text", "")).strip()
            talker = next((p for p in players if p.runtime.listens_for("task.strayed")), players[0])
            if attention is not None and (attending.heard_goal(words) or words.lower().strip(" .!") in
                                          ("done", "none", "-", "clear", "finished", "nothing")):
                happened.put(("signal", {"name": "goal.set", "text": attending.heard_goal(words) or words}))
            elif words:
                happened.put(("signal", {"name": "user.said", "who": talker.runtime.pack.id, "text": words}))
        elif name in ("line.keep", "line.undo", "line.timeout") and dropin.get("wrote"):
            # What it wrote: kept, or taken back letter by letter the way it came.
            wrote, dropin["wrote"] = dropin["wrote"], None
            control._send(cmd="verdict", on=False)
            backend._run("mode default")
            writer = wrote.get("writer")
            if name == "line.undo":
                try:
                    if wrote["route"] == "write" and wrote.get("write_back"):   # (exactly what it typed, wherever theirs is)
                        pid, back = wrote["write_back"]
                        wrote["writing"].write(pid, back, pace_ms=0)
                    elif wrote["route"] == "page" and link is not None:
                        link.type_in_tab(wrote["tab"], take=wrote["letters"], timeout=10)
                    elif wrote.get("hands") is not None:
                        for _ in range(wrote["letters"]):
                            wrote["hands"].key("BackSpace")
                            time.sleep(0.012)
                except (OSError, RuntimeError):
                    pass
            journal.record("user", "line_" + ("taken_back" if name == "line.undo" else "kept"), {"letters": wrote["letters"]}, True)
            if writer is not None:
                writer.hear({"type": "pilot.undone" if name == "line.undo" else "pilot.kept", "seconds": 0})
            control._send(cmd="pilot", on=False)
            if wrote.get("lent"):
                wrote["hands"].close()   # (a keyboard borrowed for the occasion; their own seat is kept)
            elif wrote.get("hands") is not None:
                wrote["hands"].pointer(wrote["hands"].wide / wrote["hands"].scale - 2, 2)   # out of the way
            dropin["busy"] = False
        elif name == "act":
            # Something they asked to have done on the computer. The Fox has the hands: it goes to
            # each thing in turn and does it. (With no Fox here, the system does it plainly.)
            what = str(payload.get("what", "")).lower()
            hands = next((p for p in players if p.runtime.listens_for("act.close_window")), None)
            asker = payload.get("who")
            journal.record("user", "asked_for", {"what": what}, True)
            if company is not None and company.act(str(payload.get("what", "")).strip() if str(payload.get("what", "")).lower().startswith(
                    ("show ", "pilot ", "point ", "look ")) else what, asker):
                continue   # (shown, done, pointed to, looked up, carried: see chard/company.py)
            open_now = backend.list_windows() if "windows.read" in wants else []
            front = next((w for w in open_now if w.focused), open_now[-1] if open_now else None)
            if what == "write line":
                # "Drop in": a character writes the next line of what they are writing, with a
                # cursor of its own, and it can be kept or taken back.
                if dropin.get("busy"):
                    continue
                dropin["busy"] = True
                if company is not None and not any(w.focused for w in open_now):
                    # (asked in the Fox's own box: the keyboard is there, and what they mean is the
                    # window they were in a moment ago)
                    front = next((w for w in open_now if w.id == company.last_front_id), front)
                in_browser = front is not None and front.app_id in browser_apps
                seen_tab = (company.tab_now() if company is not None else None) or getattr(watcher, "_tab", None) if in_browser else None
                own = seat["hands"] if front is not None and front.id not in seat["before"] else None
                threading.Thread(target=drop_in, daemon=True, args=(
                    dropin, players, backend, control, link, journal, front, seen_tab, happened),
                    kwargs={"seat": own, "in_browser": in_browser}).start()
            elif what.startswith("open ") and what[5:].strip() in dock:
                happened.put(("signal", {"name": "launch", "app": what[5:].strip()}))
                if hands is not None:
                    hands.hear({"type": "act.done", "seconds": 0})
            elif what == "close tab" and link is not None and getattr(watcher, "_tab", None) is not None:
                tab = watcher._tab
                if hands is not None:
                    hands.hear({"type": "act.close_tab", "tab": tab, "window": front, "seconds": 0})
                else:
                    link.close_tab(tab.id)
            elif what in ("close windows", "close window", "close tab"):
                for w in (open_now if what == "close windows" else [front] if front else []):
                    if hands is not None:
                        hands.hear({"type": "act.close_window", "window": w, "seconds": 0})
                    else:
                        backend.close(w.id)
            if hands is not None and asker and asker != hands.runtime.pack.id and asker in by_id:
                by_id[asker].hear({"type": "act.handed_on", "seconds": 0})
        elif name == "goal.set" and attention is not None:
            # Typed into the goal box on the dock (or said to a character, below).
            said_goal = str(payload.get("text", "")).strip()
            listener = next((p for p in players if p.runtime.listens_for("task.set")), None)
            if said_goal.lower().strip(" .!") in ("done", "none", "-", "clear", "finished", "nothing"):
                was, _ = attention.task()
                had = attention.goal
                attention.set_goal("")
                journal.record("user", "goal_cleared", {}, True)
                if had and listener is not None:
                    listener.hear({"type": "task.done", "what": had["what"], "seconds": 0})
            else:
                attention.set_goal(said_goal)
                journal.record("user", "goal_set", {"what": attention.goal["what"]}, True)
                if listener is not None:
                    listener.hear({"type": "task.set", "what": attention.goal["what"], "seconds": 0})
            goal_shown[0] = None
        elif name == "break.allow" and attention is not None:
            # They asked the Fox for a while on what it was holding them from, and it said yes: no
            # nudge, no tug, no closing until that time is up. (Then the usual, if they are still there.)
            minutes = max(1, min(120, int(payload.get("minutes") or 10)))
            attention.excuse(minutes * 60)
            stray.update(host=None, asked=0.0, tab=None)
            journal.record("user", "task_excused", {"minutes": minutes, "by": "asking the fox", "host": payload.get("host")}, True)
        elif name == "task.enforce.now" and attention is not None and stray.get("tab") is not None:
            # They said what they meant to do, were asked, and stayed: first a tug on their pointer,
            # toward what they said (a pull, not a lock: pull back and it lets go); then whoever has
            # hands shuts the tab and brings their work back to the front. (With nobody to do it, the system does.)
            goal_spot = (control._send(cmd="scene").get("goal") or {}).get("button") if company is not None and not home.kid else None
            if goal_spot and not payload.get("tugged"):
                company.tug(goal_spot, lambda outcome: happened.put(("signal", {"name": "task.enforce.now", "tugged": outcome})))
                continue
            if payload.get("tugged") == "let go":
                attention.excuse()
                stray.update(host=None, asked=0.0)
                journal.record("user", "task_excused", {"minutes": 10, "by": "pulling back"}, True)
                if company.fox is not None:
                    company.fox.hear({"type": "tug.let_go", "seconds": 0})
                continue
            what, _explicit = attention.task()
            work = attention.latest_work()
            tab, window = stray["tab"], stray.get("window")
            attention.strays += 1
            stray.update(host=None, asked=0.0)
            journal.record("user", "task_enforced", {"host": tab.host, "what": what, "back_to": work and work["label"]}, True)
            hands = next((p for p in players if p.runtime.listens_for("task.enforce")), None)
            if hands is not None:
                hands.hear({"type": "task.enforce", "tab": tab, "window": window, "work": work, "what": what, "host": tab.host, "seconds": 0})
            elif link is not None:
                link.close_tab(tab.id)
                if work and work.get("tab") is not None:
                    link.focus_tab(work["tab"])
            for player in players:
                if player is not hands and player.runtime.listens_for("task.enforced"):
                    player.hear({"type": "task.enforced", "what": what, "host": tab.host, "seconds": 0})
                    break
        elif name == "talk.open":
            # Command+K (Super+K, Ctrl+Space): the Fox's box, at once, wherever they are; again, and it goes.
            if company is not None and company.fox is not None and not home.kid:
                control._send(cmd="talk", who=company.fox.runtime.pack.id, toggle=True)
                journal.record("user", "talk_key", {}, True)
        elif name == "ask.selection":
            # Super+Space: "what do you make of this?", about whatever text is selected, in any
            # window. Whoever reads here (the first with a rule for it) goes over and answers.
            chosen = selected_text(link, watcher)
            reader = next((p for p in players if p.runtime.listens_for("ask.selection")), None)
            if reader is None and company is not None and not home.kid and not chosen and company.fox is not None:
                # (nothing selected: the Fox's box opens at once, to say what it is, and the Fox
                # gets ready meanwhile; a look at the screen itself is Super+Shift+Space)
                control._send(cmd="talk", who=company.fox.runtime.pack.id)
                journal.record("user", "ask_selection", {"characters": 0, "opened": "talk"}, True)
            elif reader is None and company is not None and not home.kid and company.ask("What do you make of this?" if chosen else
                                                                    "Look at this with me.", selected=chosen, screen=not chosen):
                journal.record("user", "ask_selection", {"characters": len(chosen)}, True)
            elif reader is not None:
                journal.record("user", "ask_selection", {"characters": len(chosen)}, True)
                front = next((w for w in (backend.list_windows() if "windows.read" in wants else []) if w.focused), None)
                reader.hear({"type": "ask.selection", "selected": chosen, "window": front} if chosen else {"type": "ask.nothing"})
        elif name == "ask.screen":
            # Super+Shift+Space: "look at this with me". No text needed: it looks at the screen.
            reader = next((p for p in players if p.runtime.listens_for("ask.screen")), None)
            if reader is None and company is not None and not home.kid and company.ask("Look at this with me.", screen=True):
                journal.record("user", "ask_screen", {}, True)
            elif reader is not None:
                journal.record("user", "ask_screen", {}, True)
                front = next((w for w in (backend.list_windows() if "windows.read" in wants else []) if w.focused), None)
                reader.hear({"type": "ask.screen", "window": front})
        elif name == "notebook.open" or (name == "launch" and payload.get("app") == "notebook"):
            if notebook is not None:
                companion = next((p.runtime.pack.name for p in players if p.runtime.listens_for("ask.selection")), "your companion")
                where = notebook.write_page(who.get_name(), companion)
                subprocess.Popen([str(REPO / "desktop" / "open-site.sh"), f"file://{where}"], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                journal.record("user", "launch", {"app": "notebook"}, True)
        elif name == "gift.open" and gift_now[0] is not None:   # what the Fox brought: opened, at its words
            gift, gift_now[0] = gift_now[0], None
            gifts.opened(gift["source"])
            journal.record("user", "gift_opened", {"title": gift["title"][:80]}, True)
            subprocess.Popen([str(REPO / "desktop" / "open-site.sh"), gift["link"]], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif name == "hearth.pressed" and company is not None:   # the page in front, into the fire
            company.toss_in_fire("user")
        elif name == "thread.open" and company is not None:   # a ball of yarn pressed: it unrolls
            company.show_threads("user", str(payload.get("id") or "") or None)
        elif name == "drawer.open" and room is not None:   # what the Fox swept away, all back out
            back = room.empty_drawer()
            for window_id in back:
                try:
                    backend.bring_back(window_id)
                except (RuntimeError, OSError):
                    pass   # (shut since, while it was in the drawer)
            journal.record("user", "drawer_opened", {"windows": len(back)}, True)
            mood_sent[0] = None
            next_poll = 0.0
        elif name == "launch" and payload.get("app") in dock:
            # The user pressed a dock button. This is their action, not a character's.
            # Pressing again while it starts does nothing; once it is up, a press shows it.
            app = dock[payload["app"]]
            if in_homework[0] and app["id"] not in Homework.apps(home):
                homework.strays += 1
                everyone_hears({"type": "homework.strayed"})
                continue
            if app["id"] == "web":
                write_start_page()   # their start page, as of this moment (their name, where they left off)
            outcome = launcher.press(app)
            if outcome == "started":
                journal.record("user", "launch", {"app": app["id"]}, True)
                control._send(cmd="starting", app=app["id"], seconds=PATIENCE)
        elif name == "close_window":
            journal.record("user", "close_window", {"window": payload.get("window")}, True)
            try:
                backend.close(int(payload["window"]))
            except (RuntimeError, OSError, KeyError, ValueError):
                pass  # already gone
        elif name == "settings.open":
            if home.pin_hash:
                control._send(cmd="panel", locked=True, state={})
            else:
                panel_open = True
                control._send(cmd="panel", locked=False, state=dict(panel_state(house, args, journal, usage), **hands_state(company)))
        elif name == "settings.unlock":
            if guesses.allows() and home.pin_matches(str(payload.get("pin", ""))):
                guesses.right()
                panel_open, panel_pin = True, str(payload["pin"])
                control._send(cmd="panel", locked=False, state=dict(panel_state(house, args, journal, usage), **hands_state(company)))
            else:
                guesses.wrong()
                journal.record("household", "wrong_pin", {}, True)
                control._send(cmd="panel_wrong")
        elif name == "settings.change" and panel_open:
            key, value = payload.get("key"), payload.get("value")
            journal.record("household", "setting", {"key": key, "value": "(hidden)" if key == "pin" else value}, True)
            if key == "cast":
                toggle_cast(str(value), running=[str(Path(p)) for p in args.pack])
                restart_needed = True
            elif key == "hands" and company is not None:   # what their hands may touch (the grown-up's own choice)
                company.set_grants([str(a) for a in value or []])
            elif key == "temper" and company is not None:  # how the Fox is with them
                company.set_temper(str(value))
            elif key == "timezone_step":  # the next place east or west on the card's list
                zone = clock.step(home.timezone, 1 if value == 1 else -1)
                try:
                    house = households.change(args.household, panel_pin, timezone=zone)
                    home = house.for_person(me)
                except (OSError, subprocess.SubprocessError) as e:
                    print(f"could not save the household settings: {e}", file=sys.stderr)
                clock.use(home.timezone)
                control._send(cmd="timezone", zone=home.timezone)
            elif key in ("audience", "bedtime", "daily_minutes", "sound", "read_aloud", "cloud_for_kids",
                         "notes_for_kids", "pin", "web", "homework_start", "homework_minutes", "watch_social", "site_minutes"):
                try:
                    house = households.change(args.household, panel_pin, **{key: value})
                    home = house.for_person(me)
                    if key == "pin":
                        panel_pin = str(value)
                except (OSError, subprocess.SubprocessError) as e:
                    print(f"could not save the household settings: {e}", file=sys.stderr)
                restart_needed = restart_needed or key in ("audience", "cloud_for_kids", "notes_for_kids", "watch_social")
                control._send(cmd="sound_settings", on=home.sound, read_aloud=home.read_aloud)
            control._send(cmd="panel", locked=False, state=dict(panel_state(house, args, journal, usage), **hands_state(company)))
        elif name == "settings.close":
            panel_open, panel_pin = False, ""
            if restart_needed:
                # Who lives here, or what they may do, has changed: start afresh.
                # desktop/start.sh brings the daemon straight back with the new settings.
                usage.save()
                interests.save()
                os._exit(4)
        elif name == "user.typing":
            # About to say something to one of them: the Fox gets ready to answer (an open line to
            # the AI, its standing instructions kept there) while they type. Nothing is asked yet.
            if payload.get("who") in by_id:   # (and it stops what it was doing to listen: a reflex, at once)
                by_id[payload["who"]].hear({"type": "user.typing"})
            if company is not None and not home.kid:
                threading.Thread(target=company.get_ready, args=(payload.get("who"),), daemon=True).start()
        elif name == "user.drafting":
            # What they are typing to it, before they send it: looked at here only, for "this" or
            # "that" (its cursor then goes already to what their pointer rests on). Nothing is sent.
            if company is not None and not home.kid:
                threading.Thread(target=company.drafting, args=(payload.get("who"), str(payload.get("text", ""))[:600]), daemon=True).start()
        elif name == "user.typing_off":   # (they closed the box unsent: its cursor, if it went to "this", goes back)
            if company is not None:
                company.drafting_over(payload.get("who"))
        elif name == "user.said":
            # Said to one character in particular; the others are not listening in.
            said = str(payload.get("text", ""))[:600]
            if wants_someone_else(said) and len(children.children()) > 1:
                happened.put(("signal", {"name": "child.switch"}))
                continue
            to_fox = company is not None and not home.kid and company.fox is not None and \
                payload.get("who") in (None, "", company.fox.runtime.pack.id)
            if to_fox and company.heard_while_writing(said):
                continue   # (writing beside them: stop, take its part out, or what they said steers its next passage)
            if to_fox and company.writing_window() is not None:
                # In Write, asked to write with them ("let's write together", "keep going"): it takes a part
                # and writes it beside them, patiently, rather than one line (chard/cowriting.py).
                paused = company.pilot.job is not None and company.pilot.job.state in ("paused", "stopped")
                together = cowriting.wants_together(said) and not paused
                if not together and not paused and not wants_done(said, dock):
                    judged = company.route(said)
                    ability, sure = judged.choice("ability") if judged is not None else (None, 0.0)
                    together = ability == "write_together" and sure >= asked_of_jev.ROUTE_SURE
                if together and company.write_together(said):
                    continue
            # (For a grown-up there are no phrases to learn: whatever it is goes to the Fox, below, and
            # it decides. Only picking up or taking back what its paws were doing is answered at once.)
            deed = (wants_company(said) if company is not None and not home.kid else "")
            deed = (deed if deed in ("carry on", "undo pilot") else "") or wants_done(said, dock)
            if not deed and company is not None and not home.kid and company.fox is not None and \
                    payload.get("who") in (None, "", company.fox.runtime.pack.id):
                deed = company.routed_deed(said)   # (what the words did not say outright, Jev may still be sure of)
            if deed:   # asked outright for something to be done: no need to think about it
                happened.put(("signal", {"name": "act", "what": deed, "who": payload.get("who")}))
                continue
            if attention is not None:
                asked_lately = stray["asked"] and 0 <= time.monotonic() - stray["asked"] < 150
                meant = attending.heard_goal(said)
                if not meant and company is not None and company.jev is not None and company.fox is not None and \
                        payload.get("who") in (None, "", company.fox.runtime.pack.id):
                    judged = company.route(said)   # (said some other way: Jev is sure it is what they mean to be doing)
                    if judged is not None and asked_of_jev.is_goal(judged):
                        meant = attending.goal_words(said)
                        company.understood(said, "set_goal", judged.yes("states_a_goal") or 0.0)
                if meant:
                    happened.put(("signal", {"name": "goal.set", "text": meant}))
                    continue
                if attention.goal and not deep_now() and attending.finished(said):
                    happened.put(("signal", {"name": "goal.set", "text": "done"}))
                    continue
                if asked_lately and attending.gives_in(said):
                    happened.put(("signal", {"name": "task.enforce.now"}))
                    continue
                if asked_lately and attending.wants_a_break(said):
                    attention.excuse()
                    stray.update(host=None, asked=0.0)
                    journal.record("user", "task_excused", {"minutes": 10}, True)
                    if payload.get("who") in by_id:
                        by_id[payload["who"]].hear({"type": "task.excused", "seconds": 0})
                    continue
            if notebook is not None and wants_desk_back(said):
                # "Put the desk back": the pages of the last sitting, and what they were writing.
                pages = notebook.left_open(4)
                for _title, address in reversed(pages):
                    subprocess.Popen([str(REPO / "desktop" / "open-site.sh"), address], start_new_session=True,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    time.sleep(0.6 if len(pages) > 1 else 0)
                draft = next((p for p in documents(since=time.time() - 14 * 86400) if p.suffix.lower() != ".pdf"), None)
                if draft is not None and "write" in dock:
                    subprocess.Popen([dock["write"]["command"].split()[0], str(draft)], start_new_session=True,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                journal.record("user", "desk_back", {"pages": len(pages), "document": draft.name if draft else None}, True)
                if payload.get("who") in by_id:
                    by_id[payload["who"]].hear({"type": "desk.back", "pages": len(pages), "seconds": 0,
                                                "document": draft.name if draft else ""})
                continue
            if notebook is not None and wants_notebook(said):
                happened.put(("signal", {"name": "notebook.open"}))
                continue
            if not home.kid and wants_memory(said, fireplace=company is not None and room is not None and library is not None):
                happened.put(("signal", {"name": "memory.open"}))
                continue
            if not home.kid and wants_to_be_alone(said):
                control._send(cmd="shoo", minutes=30)   # (the shell hides them, and says so back to us)
                glance["flyby_at"] = time.monotonic() + overrides.get("flyby_seconds", FLYBY_AFTER)
                continue
            if not home.kid and deep_now() and wants_to_stop(said):
                deep["until"] = 0.0  # called off; the poll just below says so
                next_poll = 0.0
                continue
            minutes = wants_quiet_to_work(said) if not home.kid and not deep_now() else 0
            if minutes:
                # A grown-up's own choice, so theirs to call off: for this long the characters keep
                # still, and the places the time goes are shut.
                lead = payload.get("who") if payload.get("who") in by_id else players[0].runtime.pack.id
                deep.update(until=time.monotonic() + minutes * 60, length=minutes, strays=0, on=True, lead=lead)
                journal.record("user", "deep_work_start", {"minutes": minutes}, True)
                for player in players:
                    player.hear({"type": "deepwork.start" if player.runtime.pack.id == lead else "deepwork.hush",
                                 "minutes_left": minutes})
                next_poll = 0.0
                continue
            picture = drawings.newest() if wants_drawing_alive(said) else None
            if picture is not None and dock:
                # "Bring my drawing to life": asked for outright, whenever they like.
                if control._send(cmd="question", about="doodle.alive", text="Bring your drawing to life?",
                                 yes="Yes!", no="Not now").get("asked"):
                    drawings.offer(picture)
            elif company is not None and not home.kid and company.fox is not None and \
                    payload.get("who") in (None, "", company.fox.runtime.pack.id) and company.ask(said):
                pass   # one turn: it looks, decides, and mostly answers with its cursor (chard/company.py)
            elif payload.get("who") in by_id:
                if wants_drawing_alive(said):
                    said = "How do I draw?"  # nothing drawn yet: it shows them where the pencil is
                by_id[payload["who"]].hear({"type": "user.said", "text": said})
        elif name == "doodle.alive" and drawings.offered:
            # Yes to "Bring your drawing to life?": make the character, add it to the cast,
            # and start afresh so that it walks on with the others.
            try:
                doodle.bring_to_life(drawings.offered, REPO / "characters" / "pup")
                interests.made_a_picture()
                interests.save()
                Memory(args.memory or default_memory(), doodle.PACK_ID).forget()  # a new creature, new memories
                toggle_cast(doodle.PACK_ID, on=True, running=[str(Path(p)) for p in args.pack])
                journal.record("user", "doodle", {"picture": drawings.offered.name}, True)
                usage.save()
                interests.save()
                os._exit(4)  # desktop/start.sh brings the daemon straight back with the new cast
            except (ValueError, OSError) as e:
                journal.record("user", "doodle", {"picture": drawings.offered.name, "problem": str(e)}, False)
                drawings.forget()  # it did not work, so it may be asked for again
                for player in players[:1]:
                    player.runtime.stage.say("I can't find a drawing in it.", 3)
        elif name == "power.off":
            # The user asked, and said yes to "Turn the computer off?".
            if company is not None and not payload.get("asked") and company.power_off(
                    lambda: happened.put(("signal", {"name": "power.off", "asked": True}))):
                continue   # (first: shall the Owl read the open pages tonight?)
            journal.record("user", "power_off", {}, True)
            usage.save()
            interests.save()
            for player in players:
                player.hear({"type": "goodbye"})  # a moment to say it, then lights out

            def lights_out():
                if os.environ.get("CHARACTEROS_NO_POWEROFF"):  # a demo inside a development VM
                    SocketStage()._send(cmd="shoo", minutes=0.2)
                else:
                    subprocess.Popen(["systemctl", "poweroff"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            threading.Timer(GOODBYE_SECONDS, lights_out).start()
        elif name == "page.unkind":
            # Found on the page in front. It goes in the grown-up's report whoever is about;
            # a character only speaks up if it was near enough to have seen that window.
            journal.record("household", "unkind_message", {"host": payload.get("host"), "kind": payload.get("kind"),
                                                           "excerpt": payload.get("excerpt")}, True)
            try:
                front = next((w for w in backend.list_windows() if w.focused), None)
            except (RuntimeError, OSError):
                front = None
            everyone_hears({"type": "page.secret" if payload.get("kind") == "secret" else "page.unkind",
                            "host": payload.get("host"), "window": front})
        elif name == "homework.pressed":  # a switched-off picture on the dock was pressed
            homework.strays += 1
            everyone_hears({"type": "homework.strayed"})
        elif name in ("child.add", "child.switch") and (panel_open or name == "child.switch"):
            # Another child: make room for a new one, or ask on the screen who it is now.
            # Either way the characters start afresh, in that child's own world.
            if name == "child.add":
                children.who_file().write_text(children.add(str(payload.get("kind", "kid"))) + "\n")
            elif len(children.children()) < 2:
                continue
            else:
                children.who_file().unlink(missing_ok=True)
            journal.record("household", name.replace(".", "_"), {}, True)
            control._send(cmd="panel_close")
            usage.save()
            interests.save()
            os._exit(5)  # desktop/start.sh starts the daemon again as whoever it is
        elif name == "report.open" and panel_open:
            # The week on one page, made now and opened in the browser, for the grown-up at the card.
            try:
                interests.save()
                usage.save()
                everyone = children.rooms("kid" if house.kid else "grownup")
                where = weekly.make_all(everyone) if everyone and len(children.children()) > 1 else weekly.make(journal, args.memory or default_memory())
                subprocess.Popen([str(REPO / "desktop" / "open-site.sh"), f"file://{where}"], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                journal.record("user", "launch", {"app": "week"}, True)
            except OSError as e:
                print(f"could not make the week's page: {e}", file=sys.stderr)
            control._send(cmd="panel_close")
            panel_open, panel_pin = False, ""
        elif name == "homework.toggle" and panel_open:
            if in_homework[0]:
                homework.stop(time.strftime("%Y-%m-%d"))
                homework.stopped_early = True
            else:
                homework.start(int(payload.get("minutes", 30)))
            next_poll = 0.0  # take effect at once
            control._send(cmd="panel_close")
            panel_open, panel_pin = False, ""
        elif name == "memory.open" and kept_at and (panel_open or not home.kid):
            # What they remember, to look through and take back: from the card (which a child
            # cannot open without the PIN), or, for a grown-up, by asking.
            journal.record("user", "launch", {"app": "memory"}, True)
            subprocess.Popen([str(REPO / "desktop" / "open-site.sh"), kept_at], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif name == "ai.key" and panel_open:
            journal.record("user", "launch", {"app": "ai-key"}, True)
            subprocess.Popen(AI_KEY, shell=True, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif name == "wifi" and panel_open:
            journal.record("user", "launch", {"app": "wifi"}, True)
            subprocess.Popen(WIFI_CHOOSER, shell=True, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif name == "break.start" and panel_open:
            # "Break now" on the grown-ups' card: dinner, bath, bed. With a PIN it lasts until
            # the PIN is given (two hours at most); without one it lasts a quarter of an hour.
            minutes = overrides.get("break_minutes", 120 if home.pin_hash else 15)
            break_until = time.monotonic() + minutes * 60
            journal.record("household", "break", {"minutes": minutes}, True)
            control._send(cmd="panel_close")
            panel_open, panel_pin = False, ""
            next_poll = 0.0
        elif name == "unlock" and curfew == "break":
            if guesses.allows() and home.pin_matches(str(payload.get("pin", ""))):
                guesses.right()
                break_until = 0.0
                next_poll = 0.0
            else:
                guesses.wrong()
                control._send(cmd="wrong_pin")
        elif name == "unlock":
            if guesses.allows() and home.pin_matches(str(payload.get("pin", ""))):
                guesses.right()
                extra_until = time.monotonic() + EXTRA_MINUTES * 60
                journal.record("household", "extra_time", {"minutes": EXTRA_MINUTES}, True)
            else:
                guesses.wrong()
                journal.record("household", "wrong_pin", {}, True)
                control._send(cmd="wrong_pin")
        elif name in ("away", "returned"):
            away = name == "away"
            at_keyboard_since = time.monotonic()
            if name == "returned" and company is not None and curfew is None:   # (the lid open again after a night?)
                company.back_after_a_while()
            if name == "returned" and gifts is not None and company is not None and curfew is None:
                threading.Thread(target=bring_a_gift, args=(gifts, yarn, library, company, control, journal, gift_now),
                                 daemon=True).start()
            for player in players:
                player.hear({"type": "user.away" if away else "user.back"})
        elif name:
            for player in players:
                player.hear(dict(payload, type=name))


def drawing_apps(dock) -> frozenset:
    """What the drawing app calls its windows, from the dock's entry for it."""
    names = {app.get("window") for app in dock.values() if app.get("id") == "draw"}
    return frozenset(n for n in names if n) or frozenset({"TuxPaint.TuxPaint"})


def wants_quiet_to_work(said: str) -> int:
    """"Help me focus", "focus for 50 minutes", "I need to concentrate": how many minutes
    of quiet were asked for (25 unless they said), or 0 if that is not what was said."""
    said = said.lower()
    if not any(word in said for word in ("focus", "concentrate", "deep work", "pomodoro", "need to work", "let me work")):
        return 0
    number = next((int(w) for w in said.replace("-", " ").split() if w.isdigit()), DEEP_WORK_MINUTES)
    if "hour" in said and number <= 4:
        number *= 60
    return min(180, max(5, number))


def hang_sky(backend, part, folder=None):
    """Draw this part of the day's sky for this screen (once; it is kept) and hang it behind
    the windows. Drawing takes a second or two, so it is done off to one side."""
    try:
        folder = folder or Path(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache"))) / "characteros"
        wide, high = backend.output_pixels()
        backend.set_wallpaper(skyart.write(part, folder, (wide, high), dot=4 if wide >= 1900 else 3))
    except Exception as e:  # a plain colour is a perfectly good sky
        print(f"no picture of the sky this time: {e}", file=sys.stderr)


def finish_recording(recording, journal):
    """Stop the recorder and put beside its pictures what the system itself wrote down meanwhile
    (every launch, every thing a character did, everything sent to the AI service)."""
    proc, folder = recording["proc"], recording["folder"]
    recording["proc"] = None
    try:
        proc.terminate()
        proc.wait(timeout=6)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        rows = journal.read()[recording.get("journal_from", 0):]
        (folder / "journal.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows))
    except (OSError, TypeError, ValueError) as e:
        print(f"could not keep the journal with the recording: {e}", file=sys.stderr)
    journal.record("user", "recording_stopped", {"folder": str(folder), "notes": recording["notes"]}, True)


def file_page(library, link, tab, reader=None):
    """They have read this page: keep its words in the library, on this computer. A PDF (which no
    page script can read) by its own words, read apart (chard/documents.py)."""
    try:
        sense = getattr(link, "sense", None)
        if reader is not None and (looks_like_a_document(tab.url) or (sense is not None and sense.document(tab.id))):
            text = reader.text(tab.url, wait=30.0)
            if text:
                library.file_away("read", clean_title(tab.title), tab.url, text)
            return
        page = link.read_page(tab.id, timeout=6.0)
        if page and page.get("text"):
            library.file_away("read", clean_title(page.get("title") or tab.title), tab.url, page["text"])
    except Exception as e:  # a page that would not be read is not worth stopping for
        print(f"could not file a page away: {e}", file=sys.stderr)


def wants_desk_back(said: str) -> bool:
    said = said.lower()
    return any(phrase in said for phrase in ("put the desk back", "put it all back", "put it back", "where we left off", "where i left off",
                                             "open what i was", "bring it all back", "restore my"))


WRITER = ("You are writing one line for someone, in their own voice, at the point where their text stops. You are a ghostwriter, "
          "not a commentator: never explain, never address them, never use quotation marks around what you write.")
NEXT_LINE = ("Their text so far is in `their_text` (it ends where their caret is), or, if that is empty, their document is in the picture "
             "of their screen. Write exactly one next sentence that continues it: same voice, same tense, same person, picking up "
             "exactly where it stops. If it stops in the middle of a sentence, finish that sentence instead. Do not repeat what is "
             "there. Under 28 words. Reply with the sentence alone.")


def drop_in(dropin, players, backend, control, link, journal, front, tab, happened, make_hands=Hands, seat=None, in_browser=None,
            writing=None):
    """A character drops in and writes the next line of what they are writing, with a cursor of
    its own, where their caret is. Run on a thread of its own: it takes several seconds."""
    writing = writing or Writing()
    writer = next((p for p in players if p.runtime.listens_for("pilot.start")), None)
    thinker = next((p for p in players if p.runtime.brain is not None and not p.runtime.brain.disabled), None)
    hands = None
    try:
        if front is None or thinker is None:
            if writer is not None:
                writer.hear({"type": "pilot.nothing", "seconds": 0})
            return
        who = writer.runtime.pack.id if writer is not None else thinker.runtime.pack.id
        name = (writer or thinker).runtime.pack.name
        # 1. What they have written so far: from the page, if it is one; in Write, up to its own
        # caret (theirs is theirs: it writes where it left off, or at the end); else it looks.
        text, picture = "", None
        pid = getattr(front, "pid", 0)
        in_write = tab is None and writing.here(pid)
        fox_at = None
        if in_write:
            here = writing.read(pid) or {}
            fox_at = int(here.get("fox", len(here.get("text", ""))))
            text = str(here.get("text", ""))[:fox_at]
        elif tab is not None and link is not None:
            page = link.read_page(tab.id, timeout=5) or {}
            text = "\n".join(page.get("typed") or [])
        if not text.strip():
            picture = backend.screenshot(None)
        seen = {"their_text": text[-4000:], "window": front.title[:80]}
        sent = {"sent_to_cloud": {"instruction": NEXT_LINE, "observed": seen}}
        if picture:
            sent["screenshot"] = journal.keep_file(picture, ".jpg")
        journal.record(who, "think", sent, True)
        if writer is not None:   # the headset goes on while it thinks of the line
            writer.hear({"type": "pilot.start", "seconds": 0})
        control._send(cmd="pilot", who=who, name=name, to=[front.x + front.w * 0.5, front.y + max(8, front.bar / 2)], seconds=1.1)
        line, _ = thinker.runtime.brain.remark(WRITER, NEXT_LINE, seen, image=picture, long=True)
        journal.record(who, "think_result", {"sent": True, "reply": line}, True)
        line = " ".join((line or "").split()).strip("\"\u201c\u201d")
        if not line or line in ("-", "\u2014"):
            if writer is not None:
                writer.hear({"type": "pilot.nothing", "seconds": 0})
            return
        sentence = ("" if text[-1:].isspace() else " ") + line + " "   # (a space first, unless their text ends in one)
        # 2. Its cursor goes to their text and it types, a letter at a time.
        middle = [front.x + front.w * 0.5, front.y + front.bar + (front.h - front.bar) * 0.42]
        letters, route = 0, "page"
        if in_write:   # (a caret of its own: typed beside theirs, which does not move)
            control._send(cmd="pilot", who=who, name=name, to=middle, seconds=0.6, typing=True)
            done = writing.write(pid, [{"find": "", "put": sentence, "at": fox_at}]) or {}
            if done.get("done"):
                route, letters = "write", len(sentence)
                until = time.monotonic() + 40
                while time.monotonic() < until and writing.typing(pid):   # (Keep is offered once it is all in)
                    time.sleep(0.2)
                dropin["write_back"] = (pid, done.get("back") or [])
        elif tab is not None and link is not None:
            control._send(cmd="pilot", who=who, name=name, to=middle, seconds=0.6, typing=True)
            letters = link.type_in_tab(tab.id, sentence, pace_ms=42, timeout=40)
        if not letters and not in_write:
            # Not a page it can type in from inside: it takes a seat of its own (or, for the
            # browser, which listens to one seat only, a second keyboard on theirs).
            # (`seat` is the characters' own, if this window was opened since it was made: only
            # then does the program in it listen to that seat.)
            if in_browser is None:
                in_browser = tab is not None
            own = seat is not None and not in_browser   # (a browser hears one seat only, theirs: never its own)
            route = "seat" if own else "second keyboard"
            hands = seat if own else make_hands(own=False)
            if not own:
                try:
                    hands.scale = hands.wide / backend.output_size()[0]
                except (RuntimeError, OSError, ZeroDivisionError):
                    pass
                time.sleep(0.6)
            if own:   # a press on the window's title bar: its seat's keys now go there, and nothing in the page moved
                bar = (front.x + front.w * 0.5, front.y + max(8, front.bar / 2))
                hands.pointer(bar[0] - 30, bar[1])
                time.sleep(0.2)
                hands.glide(*bar, seconds=0.3, steps=8)
                hands.click(*bar)
                time.sleep(0.4)
                control._send(cmd="pilot", who=who, name=name, to=middle, seconds=0.5, typing=True)
                hands.glide(*middle, seconds=0.5)
            else:
                control._send(cmd="pilot", who=who, name=name, to=middle, seconds=0.5, typing=True)
            letters = hands.type(sentence)
        journal.record(who, "wrote_line", {"letters": letters, "by": route, "window": front.app_id}, True)
        if not letters:   # (nowhere it could write: said so, and no Keep for a line that is not there)
            control._send(cmd="say", who=who, text="I couldn't get my words in there.", seconds=4)
            if writer is not None:
                writer.hear({"type": "pilot.nothing", "seconds": 0})
            return
        control._send(cmd="pilot", who=who, name=name, to=middle, seconds=0.2, typing=False)
        # 3. Theirs to keep or to take back: Tab, Esc, or the two buttons by its cursor.
        dropin["wrote"] = {"letters": letters, "route": route, "tab": tab.id if tab is not None else None, "hands": hands,
                           "write_back": dropin.pop("write_back", None), "writing": writing,
                           "lent": hands is not None and hands is not seat, "writer": writer, "until": time.monotonic() + 14}
        hands = None   # (kept until the verdict, in case it must take the line back)
        control._send(cmd="verdict", on=True, seconds=14)
        backend._run("mode cowrite")
    except Exception as e:   # whatever went wrong, it must not be left sitting there in its headset
        print(f"dropping in did not work: {type(e).__name__}: {e}", file=sys.stderr)
        if writer is not None:
            writer.hear({"type": "pilot.nothing", "seconds": 0})
    finally:
        if dropin.get("wrote") is None:
            control._send(cmd="pilot", on=False)
            dropin["busy"] = False
            if hands is not None and hands is not seat:
                hands.close()


def private_just_now(window, tab=None) -> bool:
    """Is what is in front something not to look at unasked: their post, their bank, a sign-in?"""
    title = (window.title or "").lower()
    return bool(tab is not None and is_private(tab.host)) or any(
        mark in title for mark in ("password", "sign in", "sign-in", "log in", "login", "bank", "private browsing", "incognito"))


def wants_done(said: str, dock=()) -> str:
    """Something plainly asked to be done on the computer: "close windows", "close window",
    "close tab", "open <app>"; or "" if it was not that."""
    said = " " + " ".join(said.lower().replace("?", " ").replace(".", " ").split()) + " "
    if any(p in said for p in (" drop in ", " dropping in ", " take over ", " you write ", " write the next ", " write a line ",
                               " write one more ", " write a sentence ", " add a sentence ", " add a line ", " continue it ",
                               " carry on from ", " finish this sentence ", " finish the sentence ", " next sentence ", " next line ")):
        return "write line"
    asks = any(w in said for w in (" close ", " shut ", " get rid of ", " clear "))
    if asks and any(w in said for w in (" windows ", " everything ", " them all ", " all of ", " all my ", " all the ")):
        return "close windows"
    if asks and " tab " in said:
        return "close tab"
    if asks and any(w in said for w in (" window ", " this ", " that ", " it ")) and len(said.split()) <= 7:
        return "close window"
    opened = next((app for app in dock if f" open {app} " in said or f" open the {app} " in said or f" open my {app} " in said), None)
    return f"open {opened}" if opened else ""


def wants_memory(said: str, fireplace=False) -> bool:
    """Asking to see, or to wipe, what they remember: "what do you remember about me", "forget that". With a
    `fireplace` on the desk, "forget this" is about the page in front, and goes to the Fox (chard/fireplace.py)."""
    said = " " + " ".join(said.lower().replace("?", " ").replace(".", " ").replace(",", " ").split()) + " "
    one_page = (" forget that ", " forget this ", " forget about ")
    return len(said) < 70 and any(p in said for p in (
        " what do you remember ", " what do you know about me ", " what you remember ", " show me your memory ", " your memories ",
        " forget everything ", " forget what i ", " delete your memory ",
        " clear your memory ", " reset your memory ", " wipe your memory ", " memory page ") + (() if fireplace else one_page))


def wants_notebook(said: str) -> bool:
    said = said.lower()
    return "notebook" in said and any(word in said for word in ("show", "open", "see", "read", "our", "the", "my")) and len(said) < 60


def selected_text(link, watcher, run=subprocess.run) -> str:
    """What the user has selected just now: in any window (the desktop's own selection),
    or failing that in the page in front of the browser."""
    try:
        out = run(["wl-paste", "--primary", "--no-newline"], capture_output=True, text=True, timeout=2)
        chosen = out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        chosen = ""
    if not chosen and link is not None:
        try:
            tab = next((t for t in link.tabs() if t.active), None)
            page = link.read_page(tab.id) if tab else None
            chosen = str((page or {}).get("selection") or "").strip()
        except Exception:
            chosen = ""
    return " ".join(chosen.split())[:2500]


def wants_to_be_alone(said: str) -> bool:
    said = said.lower()
    return any(phrase in said for phrase in ("go away", "leave me alone", "not now", "give me space", "get lost"))


def wants_to_stop(said: str) -> bool:
    said = said.lower()
    return any(word in said for word in ("stop", "done", "finished", "enough", "break", "cancel"))


def wants_someone_else(said: str) -> bool:
    """Did they just say it is a different child at the computer now?"""
    said = said.lower()
    return any(phrase in said for phrase in ("someone else", "somebody else", "my turn", "not me", "i am not", "i'm not", "switch"))


def wants_drawing_alive(said: str) -> bool:
    """Did they just ask for their drawing to be brought to life?"""
    said = said.lower()
    return any(word in said for word in ("drawing", "picture", "doodle")) and \
        any(word in said for word in ("life", "alive", "live", "real", "wake"))


def pictures_dir() -> Path:
    return Path(os.environ.get("CHARACTEROS_PICTURES", os.path.expanduser("~/Pictures")))


class Drawings:
    """Notices the moment the drawing app is shut with a picture saved that nobody has been
    asked about yet. Each picture is offered once."""

    def __init__(self, apps, folder=None, marker=None):
        state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
        self.apps = apps
        self.folder = Path(folder) if folder else pictures_dir()
        self.marker = Path(marker) if marker else Path(state) / "characteros" / "doodle-offered"
        self.was_open = False
        self.looking = 0     # seconds left to keep looking for the picture after the app shut
        self.offered = None  # the picture the question on screen is about

    def see(self, windows):
        """Told each second which windows there are. Returns a picture to ask about, or None."""
        is_open = any(w.app_id in self.apps for w in windows)
        if self.was_open and not is_open:
            self.looking = 6  # the picture is saved as the app goes; give it a few seconds to land
        self.was_open = is_open
        if is_open or not self.looking:
            return None
        self.looking -= 1
        picture = doodle.newest_drawing(self.folder)
        if picture is None:
            return None
        try:
            if picture.stat().st_mtime <= float(self.marker.read_text()):
                return None  # asked about this one already
        except (OSError, ValueError):
            pass
        return picture

    def forget(self):
        """The last offer came to nothing: do not hold it against the picture."""
        self.offered = None
        try:
            self.marker.unlink()
        except OSError:
            pass

    def newest(self):
        return doodle.newest_drawing(self.folder)

    def offer(self, picture):
        """The question is on the screen: remember which picture, and not to ask again."""
        self.offered, self.looking = picture, 0
        try:
            self.marker.parent.mkdir(parents=True, exist_ok=True)
            self.marker.write_text(str(picture.stat().st_mtime))
        except OSError:
            pass


class Curtain:
    """While a window fills the whole screen (a film, a game), the dock and the characters
    get out of the way entirely: not drawn, not in the way of a click, and not watching.
    It can be lifted for a moment for something that has to be said."""

    def __init__(self):
        self.down = False
        self.lifted_until = 0.0

    def see(self, filling: bool, now: float):
        """Told each second whether a window fills the screen. Returns True or False when
        the curtain should change, None when it should stay as it is."""
        want = filling and now >= self.lifted_until
        if want == self.down:
            return None
        self.down = want
        return want

    def lift(self, now: float, seconds: float) -> bool:
        """Raise it for a while. True if it was down."""
        self.lifted_until = now + seconds
        was, self.down = self.down, False
        return was


def time_left(to_bed, left_today, daily_minutes):
    """(minutes left, out of how many) for the dock's little bar, or None when nothing is
    counting down. Screen time counts down all day; bedtime only shows in its last hour."""
    running = []
    if left_today is not None:
        running.append((max(0, round(left_today)), daily_minutes))
    if to_bed is not None and 0 < to_bed <= 60:
        running.append((round(to_bed), 60))
    return min(running) if running else None


def newly_updated(version_file=None, seen_file=None) -> bool:
    """Is this a different version of the system from the one that last ran here? (False the
    very first time: there was nothing before.) Remembers the answer for next time."""
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    version_file = Path(version_file or REPO / "VERSION")
    seen_file = Path(seen_file or Path(state) / "characteros" / "version-seen")
    try:
        version = version_file.read_text().strip()
    except OSError:
        return False  # a development checkout: no versions
    try:
        before = seen_file.read_text().strip()
    except OSError:
        before = None
    if before != version:
        try:
            seen_file.parent.mkdir(parents=True, exist_ok=True)
            seen_file.write_text(version + "\n")
        except OSError:
            pass
    return before is not None and before != version


def wait_for_a_screen(backend, sleep=time.sleep, tries=None):
    """A computer can be on with no screen yet (the monitor is off, unplugged, or slow to
    wake). Nothing here can work without one, so wait for it, quietly, rather than fall over
    and be started again every two seconds. True once there is a screen."""
    waited = 0
    while tries is None or waited < tries:
        try:
            backend.output_size()
            return True
        except (RuntimeError, OSError):
            if not waited:
                print("no screen yet; waiting for one", file=sys.stderr, flush=True)
            waited += 1
            sleep(2)
    return False


def clock_unset(home, system_zone=clock.system_zone) -> bool:
    """Has nobody said where this computer is, and the machine itself does not know?"""
    return not home.timezone and system_zone() in ("", "UTC", "Etc/UTC", "Etc/GMT", "GMT")


def cast_file() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return Path(config) / "characteros" / "cast"


def chosen_cast(running=()):
    """The pack folders the user chose to live here, falling back to whoever is running."""
    try:
        lines = [line.strip() for line in cast_file().read_text().splitlines()]
        chosen = [line for line in lines if line and not line.startswith("#")]
    except OSError:
        chosen = []
    return chosen or list(running)


def toggle_cast(pack_id, on=None, running=None):
    """Add a character to the household's cast or take it out (`on` says which; None means
    the other way from now). Someone always stays."""
    chosen = chosen_cast(running or [f"characters/{p}" for p in DEFAULT_CAST])
    # The child's own drawing lives in their own files, not with the characters that ship.
    path = str(doodle.home_dir()) if pack_id == doodle.PACK_ID else f"characters/{pack_id}"
    if path in chosen:
        if len(chosen) > 1 and on is not True:
            chosen.remove(path)
    elif on is not False and (Path(path) if os.path.isabs(path) else REPO / path).joinpath("pack.json").exists():
        chosen.append(path)
    cast_file().parent.mkdir(parents=True, exist_ok=True)
    cast_file().write_text("# Who lives on this desktop, one pack folder per line.\n" + "\n".join(chosen) + "\n")


def panel_state(home, args, journal, usage):
    """What the grown-ups' settings card shows."""
    running = [str(Path(p)) for p in args.pack]
    chosen = {Path(p).name for p in chosen_cast(running)}
    members = []
    for folder in sorted((REPO / "characters").iterdir(), key=lambda f: PET_ORDER.index(f.name)
                         if f.name in PET_ORDER else 99):
        try:
            pack = load_pack(folder)
        except Exception:
            continue
        if home.welcomes(pack) and folder.name in PET_ORDER:
            members.append({"id": folder.name, "name": pack.name, "on": folder.name in chosen,
                            "sprites": str(folder / "sprites")})
    if (doodle.home_dir() / "pack.json").exists():  # the drawing that came to life, if there is one
        members.append({"id": doodle.PACK_ID, "name": "Doodle", "on": doodle.PACK_ID in chosen,
                        "sprites": str(doodle.home_dir() / "sprites")})
    report = card_report(day_report(journal.read(), usage.minutes_today(), home).splitlines()[1:],
                         Interests(default_interests()).lines())
    return {"audience": home.audience, "bedtime": home.bedtime, "daily_minutes": home.daily_minutes,
            "web": home.web, "place": clock.place(home.timezone), "clock": "%02d:%02d" % divmod(wall_clock(), 60),
            "sound": home.sound, "read_aloud": home.read_aloud, "cloud_for_kids": home.cloud_for_kids,
            "pin_set": bool(home.pin_hash), "cast": members, "report": report,
            "ai": bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")),
            "homework": HOMEWORK_NOW[0] and HOMEWORK_NOW[0][0], "homework_start": home.homework_start,
            "homework_minutes": home.homework_minutes, "watch_social": home.watch_social,
            "site_minutes": dict(home.site_minutes), "children": [name for _, name in children.children()]}


def hands_state(company) -> dict:
    """For the settings card: which programs the characters' hands may touch."""
    if company is None or company.kid:
        return {}
    return {"hands": sorted(company.leash.allowed), "hands_apps": [[a["id"], a.get("label", a["id"])] for a in company.dock.values()
                                                                    if a["id"] in ("web", "write", "files", "terminal")],
            "temper": company.pilot.temper, "tempers": [[k, name] for k, (name, _how) in TEMPERS.items()]}


def card_report(day, week) -> list:
    """The three lines there is room for on the grown-ups' card: anything worth a talk first,
    then the day, and always what they have been into this week."""
    urgent = [line for line in day if line.startswith("Worth a talk")]
    rest = [line for line in day if not line.startswith("Worth a talk")]
    return (urgent + rest)[:2] + week[:1]


WAKE_GAP = 0.12   # seconds: a burst of window events (a page loading retitles its window again and again) wakes the loop once


def stirred_by(happened, clock=time.monotonic):
    """What the daemon does with a compositor event: wake its loop, so the desktop is looked at
    again now. At most once in WAKE_GAP, and the poll it brings forward sees everything at once."""
    last, later = [-1.0], [None]

    def wake():
        later[0] = None
        last[0] = clock()
        happened.put(("wake", None))

    def stirred(kind, body):
        if kind != "window" or body.get("change") not in ("new", "close", "focus", "title", "urgent"):
            return
        wait = WAKE_GAP - (clock() - last[0])
        if wait <= 0:
            wake()
        elif later[0] is None:   # (too soon after the last: once more at the end of the burst, so its last word is seen)
            later[0] = threading.Timer(wait, wake)
            later[0].daemon = True
            later[0].start()
    return stirred


def feed_world(backend, can_see_windows, happened, hz=30):
    """Keep the shell's physics in step with the real windows, on its own connection."""
    stage = SocketStage()
    while True:
        windows = backend.list_windows() if can_see_windows else []
        try:
            events, signals = stage.world(
                [{"id": w.id, "x": w.x, "y": w.y, "w": w.w, "h": w.h, "bar": w.bar} for w in windows])
        except (OSError, ValueError, StageError):
            # The shell is gone (the socket broke, or closed mid-answer), and with it the characters' bodies. Stop, so whatever
            # started us (desktop/start.sh) can bring both back together.
            print("lost the shell; stopping", file=sys.stderr, flush=True)
            os._exit(3)
        for event in events:
            happened.put(("body", event))
        for signal in signals:
            happened.put(("signal", signal))
        time.sleep(1 / hz)
