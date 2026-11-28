"""Runs a pack's reflex rules. The pack proposes; the grant check decides."""
from __future__ import annotations

from urllib.parse import quote_plus
import os
import random
import time
from urllib.parse import urlsplit

import hashlib
import re

from . import who
from .interests import ACTIVITIES, DAY, LEARNING_SITES, SEARCH_SITES, VIDEO_SITES, topic_of
from .kindness import SOCIAL_SITES
from collections import Counter

from .memory import Memory, ordinal
from .pack import STEPS, step_kind
from .stage import StageError

PERCH_INSET = 120  # how far in from a window's right edge it stands: clear of the close button
HOME_X = 90
GROUND_MARGIN = 8
DRAG_FRAMES = 30
HEADROOM = 110  # matches the shell: the character never stands closer to the top than this


class PermissionDenied(Exception):
    pass


class Interrupted(Exception):
    """Something happened to the character while it was idling; drop what it was doing."""


class _Skip(Exception):
    """The step has nothing to act on (window or tab is gone); drop the rule."""


def host_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


SAW = "saw: "      # something it watched them look up or read about
CALLED = "called: "  # the name this child gave it
LIKE = "likes: "  # how a thing the child said they like is kept among its notes
_LIKE = re.compile(r"(?:\bi (?:really |just )?(?:like|love|adore)|\bmy favou?rite(?: \w+)? is|\bi\'?m (?:really )?into|\bi am (?:really )?into)\s+(.+)", re.IGNORECASE)


_NICK = re.compile(r"(?:\bi(?:\'?ll| will| shall)? (?:call|name) you|\byour (?:new )?name is|\byou are called|\byou\'?re called)\s+([^\W\d_][\w\'-]{1,15})", re.IGNORECASE)


def heard_nickname(said: str) -> str:
    """The name they just gave it ("I'll call you Rusty" -> "Rusty"), or ""."""
    match = _NICK.search(said)
    if not match or match.group(1).lower() in ("a", "the", "my", "what", "not", "so", "very"):
        return ""
    name = match.group(1)
    return name[:1].upper() + name[1:]


def heard_like(said: str) -> str:
    """The thing they said they like, tidied ("I really like big dinosaurs!" -> "big dinosaurs"), or ""."""
    match = _LIKE.search(said)
    if not match:
        return ""
    words = re.sub(r"[^\w\s\'-]", " ", match.group(1)).split()
    stop = {"and", "but", "because", "so", "when", "too", "very", "much", "a", "lot"}
    kept = []
    for word in words:
        if word.lower() in stop and kept:
            break
        if word.lower() not in ("to", "the", "my", "it", "that", "this", "them"):
            kept.append(word.lower())
        if len(kept) == 3:
            break
    like = " ".join(kept)
    return "" if like in ("", "you", "u", "it") or len(like) > 30 else like


ROOM_ON_A_WINDOW = 1  # how many others may already be standing on a window before the next stays down
HOMEWORK_HELP = (" It is homework time. If they ask about their homework, never give the answer or do it for them:"
                 " give one small hint or ask one guiding question, and be encouraging.")
MOODS = ("playful", "sleepy", "curious")
AI_LINES_A_DAY = 60  # per character; a pack's or the household's settings may say otherwise ("ai_lines_a_day")
HOP_SECONDS, HOP_WINDOW, HOPS, HOP_REST = 20, 240, 8, 900  # eight pages each left within 20s, inside four minutes
SITE_KINDS = {"learning_sites": LEARNING_SITES, "video_sites": VIDEO_SITES, "search_sites": SEARCH_SITES,
              "social_sites": SOCIAL_SITES}
WAKES = {"character.petted", "character.grabbed", "character.hopped", "character.placed", "character.pulled_off", "character.handed",
         "character.thrown", "character.dropped", "user.back", "morning", "night.lifted", "night.morning", "yesterday.waiting", "user.said", "user.typing", "ask.selection", "ask.screen", "reminder.due", "task.strayed", "task.enforce"}
# Pages it does not read over your shoulder unless you ask it to: your post, your money,
# your doctor, your passwords. (Asked "what do you make of this?", it reads what you showed it.)
PRIVATE_HOSTS = ("mail.", "webmail", "outlook.", "proton.me", "accounts.", "login.", "signin.", "auth.", "id.", "bank", "paypal",
                 "wise.com", "stripe.com", "pay.", "wallet", "tax", "health", "patient", "clinic", "medical", "mygov",
                 "web.whatsapp.com", "messenger.com", "messages.", "signal.", "telegram", "1password", "bitwarden", "lastpass",
                 "slack.com", "discord.com", "discordapp.com", "teams.microsoft", "teams.live", "chat.google", "web.skype",
                 "zoom.us", "element.io",   # (work chat and calls: messages too)
                 "memory.localhost")   # (the last is the system's own page of what they remember: not theirs to read)


def is_private(host: str) -> bool:
    host = (host or "").lower()
    return any(mark in host for mark in PRIVATE_HOSTS)


READING_DISTANCE = 240  # px: how close it must be to a window to read what is in it
SMELL_WAKES = 260       # px: a treat landing this close wakes a sleeping character


def distance_to(body, window) -> float:
    """From a character (its middle) to the nearest edge of a window; 0 if it is on or in it."""
    x, y = body["x"], body["y"] - 50
    dx = max(window.x - x, 0, x - (window.x + window.w))
    dy = max(window.y - y, 0, y - (window.y + window.h))
    return (dx * dx + dy * dy) ** 0.5


class _Facts(dict):
    def __missing__(self, key):
        return "{" + key + "}"


class Runtime:
    def __init__(self, pack, backend, stage, journal, granted=None, sleep=time.sleep,
                 settings=None, browser=None, blocker=None, brain=None, memory=None,
                 home_x=HOME_X, peers=lambda: [], announce=lambda name, ctx: None,
                 rng=None, hour=lambda: time.localtime().tm_hour, may_learn=True):
        self.pack = pack
        self.backend = backend
        self.stage = stage
        self.journal = journal
        # What the user granted. Never more than the pack asked for.
        self.granted = pack.permissions & (pack.permissions if granted is None else frozenset(granted))
        self.sleep = sleep
        self.settings = dict(pack.settings) if settings is None else settings
        self.browser = browser
        self.sense = None   # what is going on in the pages, as it happens (chard/sense.py), where it is followed
        self.blocker = blocker
        self.brain = brain
        # Without a store on disk it still remembers, but only until the daemon stops.
        self.memory = memory if memory is not None else Memory(None, pack.id)
        self.home_x = home_x
        self.floor = 0  # px of ground along the bottom that windows keep clear of; set by whoever runs this character
        self.rail = 0   # px the dock takes down the left
        self.left = 0   # px from the left edge where the ground the characters live on begins
        self.headroom = pack.body.get("height", 104) + 6  # matches the shell's idea of its height
        # Each character has its own spot on a window, as it has its own spot at home.
        self.perch_inset = PERCH_INSET + (home_x - HOME_X)
        self.peers = peers        # the other characters on screen right now
        self.announce = announce  # tells them what this one is doing
        self.rng = rng or random.Random()
        self.may_learn = may_learn  # may it keep notes on what the user likes?
        # Set by whoever runs this character: block until an event of that type reaches it.
        self.await_event = lambda event_type, timeout: False
        self.hour = hour
        self.interruptible = False  # true while it is only idling
        self._last_look = -1e9      # when it last looked at the screen for a remark
        self.chat = []              # the last few things said between it and the user
        self.name_file = None       # where the user's name is kept; None for the usual place
        self.clock = time.monotonic
        self._rule_at = {}          # rule index -> when it last ran, for rules with "every"
        self.interests = None       # the system's map of what this child does, if it keeps one
        self.notebook = None        # what it and a grown-up have been reading and thinking about, if it keeps one
        self.library = None         # everything they have read and written here, to look things up in
        self.open_page = None       # opens an address in their browser (the daemon lends it), for "show me"
        self.reminders = None       # things it was asked to bring back later, kept by the system
        self.ask_system = None      # hands a request on to the daemon: ("do", "close windows"), ("goal", "the talk")
        # How long since it last saw anybody, and how long it has known them: from its own memory.
        past = self.memory.moments() if hasattr(self.memory, "moments") else []
        now = getattr(self.memory, "clock", time.time)()
        self.away_days = int((now - past[-1][0]) // DAY) if past else 0
        self.days_known = int((now - past[0][0]) // DAY) if past else 0
        self._mood = (None, "")
        self.homework = False       # it is homework time: it helps with hints, never answers
        self.user_away = False      # nobody is at the computer: nothing to remark on, nobody to hear it
        self.engaged_until = 0.0    # (monotonic) listening, thinking or working with them: no idle fidgets till then
        self.asleep = False         # asleep, it perceives nothing but touch
        # How far it can see, in px. None: the whole screen (an owl). Set in pack.json.
        self.sight = (pack.senses or {}).get("sight")
        self._fired = set()
        self._last_fire = {}  # subject -> dwell seconds when a timed rule last fired on it

    def start(self):
        body = dict(self.pack.body)
        sprites = self.pack.path.resolve() / "sprites"
        if list(sprites.glob("idle*.png")):  # drawn art, if the pack brings any
            body["sprites"] = str(sprites)
        self.stage.body(body)

    def resolve(self, value, ctx=None):
        """'@name' is the user's setting of that name; '$name' is a field of the event."""
        if isinstance(value, str) and value.startswith("@"):
            name = value[1:]
            return self.settings[name] if name in self.settings else list(SITE_KINDS[name])  # known kinds of site, unless overridden
        if isinstance(value, str) and value.startswith("$") and ctx is not None:
            return ctx["event"].get(value[1:])
        return value

    def engaged(self) -> bool:
        return time.monotonic() < self.engaged_until

    def handle(self, event: dict) -> int:
        """Run every rule that matches the event. Returns how many fired."""
        if event["type"] == "user.active" and self.engaged():
            return 0   # (a stretch, a "come and sit" in the middle of a conversation: not now; next time)
        if event["type"] in ("focus.changed", "tab.changed"):
            # A new visit: timed rules about windows (int ids) or sites (host names) may fire
            # again. Timers not tied to either, such as time at the keyboard, carry on.
            kind = int if event["type"] == "focus.changed" else str
            self._fired = {key for key in self._fired if not isinstance(key[1], kind)}
            self._last_fire = {s: v for s, v in self._last_fire.items() if not isinstance(s, kind)}
        if event["type"] in ("user.away", "user.back"):  # a fresh stint at the keyboard
            self._fired = {key for key in self._fired if not isinstance(key[1], tuple)}
            self._last_fire = {s: v for s, v in self._last_fire.items() if not isinstance(s, tuple)}
        if event["type"].startswith("homework."):
            self.homework = event["type"] != "homework.done"
        if event["type"] == "user.away":
            self.user_away = True
        elif event["type"] in ("user.back", "user.said", "user.typing") or event["type"].startswith("character."):
            self.user_away = False  # they are back, or have just touched or spoken to it
        if self.asleep and event["type"] in WAKES:
            # Touched, or the user is back: nobody sleeps through that.
            self.asleep = False
            self.stage.anim("idle")
        if event["type"] == "peer.overheard" and event.get("like"):
            self.memory.note(LIKE + str(event["like"]))  # it was said to a friend, within earshot
        fired = 0
        for index, rule in enumerate(self.pack.rules):
            if rule["on"] != event["type"]:
                continue
            ctx = self._context(rule.get("if") or {}, event)
            if ctx is None:
                continue
            if "every" in rule:  # not more often than this, however many pages go by
                last = self._rule_at.get(index)
                if last is not None and self.clock() - last < self.resolve(rule["every"]):
                    continue  # (and its turn is not used up: it may still speak about this page later)
            if "after" in rule:
                tab, window = ctx.get("tab"), ctx.get("window")
                subject = tab.host if tab else window.id if window else None
                if rule["on"] == "page.dwell" and tab:
                    subject = "page:" + tab.url.split("#")[0]  # each page is its own visit
                if rule["on"] == "user.active":
                    subject = ("stint", index)  # time at the keyboard: each rule keeps its own count
                key = (index, subject)
                # "after" counts from the last time a timed rule acted on this visit, so a
                # warning is followed by a grace period rather than an instant second rule.
                waited = event.get("seconds", 0) - self._last_fire.get(subject, 0)
                if waited < self.resolve(rule["after"]) or key in self._fired:
                    continue
                self._fired.add(key)
                self._last_fire[subject] = event.get("seconds", 0)
            if "chance" in rule and self.rng.random() >= rule["chance"]:
                continue
            if "every" in rule:
                self._rule_at[index] = self.clock()
            self._run(rule, ctx)
            fired += 1
            if event["type"] == "user.said":
                break  # one answer to one remark: the first rule that fits
        return fired

    def free_ground(self, body_height=110, room=140):
        """Stretches of the ground with no window behind them: [(left, right)], widest
        first. Standing there, a character covers nothing the user is working in."""
        width, height = self.backend.output_size()
        spans = sorted((w.x - 30, w.x + w.w + 30) for w in self.backend.list_windows()
                       if w.y + w.h > height - self.floor - body_height)
        free, edge = [], self.left + 40
        for left, right in spans:
            if left - edge >= room:
                free.append((edge, left))
            edge = max(edge, right)
        if width - 40 - edge >= room:
            free.append((edge, width - 40))
        return sorted(free, key=lambda span: span[0] - span[1])

    def step_aside(self) -> bool:
        """If it is standing on the ground in front of a window, move somewhere clear, or
        failing that climb up onto the window. True if it had to move."""
        if "windows.read" not in self.granted:
            return False
        body = self.stage.state()
        if body.get("on") != "ground":
            return False
        free = self.free_ground()
        if any(left + 20 <= body["x"] <= right - 20 for left, right in free):
            return False  # already clear
        if free:
            # With clear ground on both sides, characters share it out by their place in the
            # cast rather than all crowding into the nearest gap.
            by_distance = sorted(free, key=lambda span: min(abs(body["x"] - span[0]), abs(body["x"] - span[1])))
            slot = round((self.home_x - HOME_X - self.left) / 170)
            left, right = by_distance[slot % len(by_distance)]
            self.stage.walk_to(round((left + right) / 2 + self.rng.uniform(-20, 20)))
        else:
            windows = self.backend.list_windows()
            on_top = next((w for w in windows if w.focused), windows[-1] if windows else None)
            if on_top is None:
                return False
            if on_top.y < self.headroom:
                # No clear ground, and no room to stand above the window either (it would be
                # standing on the tabs): it waits in a bottom corner, where the least is.
                width = self.backend.output_size()[0]
                slot = round((self.home_x - HOME_X - self.left) / 170)
                corner = self.left + 70 + (slot // 2) * 150 if slot % 2 == 0 else width - 80 - (slot // 2) * 150
                if abs(body["x"] - corner) <= 40:
                    return False  # already there
                self.stage.walk_to(round(corner))
                return True
            self.stage.perch(on_top.id, self.perch_inset)
        return True

    def idle(self) -> bool:
        """Nothing is happening: do one of the pack's idle things, picked by weight."""
        if self.engaged():
            return False   # it is listening, thinking or working: it keeps still and attends
        if not self.asleep and self.step_aside():
            return True  # getting out of the user's way was this turn's thing to do
        choices = [(rule, ctx) for rule in self.pack.rules if rule["on"] == "idle"
                   for ctx in [self._context(rule.get("if") or {}, {"type": "idle"})] if ctx is not None]
        if not choices:
            return False
        rule, ctx = self.rng.choices(choices, weights=[r.get("chance", 1) for r, _ in choices])[0]
        self.interruptible = True
        try:
            self._run(rule, ctx)
        finally:
            self.interruptible = False
        return True

    def listens_for(self, event_type) -> bool:
        return any(rule["on"] == event_type for rule in self.pack.rules)

    def perceives(self, event, body=None) -> bool:
        """Could this character's body have noticed that? `body` is where it is: {x, y}.

        Touch always gets through, and so does the user leaving or coming back. Asleep, nothing
        else does, bar a treat landing under its nose. Awake, it hears the other characters and
        smells a treat from anywhere, but only sees a window or a tab within its eyesight."""
        kind = event["type"]
        if kind.startswith("character.") or kind.startswith(("homework.", "break.", "deepwork.", "ask.", "reminder.", "task.", "glance.", "pilot.", "media.", "item.", "room.", "thread.", "night.", "yesterday.", "page.burning", "hearth.")) or kind in ("tab.distraction", "page.copied", "page.searched", "page.downloaded") or kind.endswith(".changed") or kind in (
                "user.away", "user.back", "bedtime", "morning", "night.lifted", "first.meeting", "user.said", "user.typing", "clock.unset", "goodbye", "session.start", "system.updated"):
            return True
        if kind == "treat.dropped":
            # Smelled, not seen: any distance when awake, and right under its nose even asleep.
            near = body is not None and abs(event.get("x", body["x"]) - body["x"]) <= SMELL_WAKES
            return near or not self.asleep
        if self.asleep:
            return False
        if self.sight is None or body is None:
            return True
        if kind == "ball.dropped":
            return True  # a bouncing ball is heard, wherever it comes down
        if event.get("window") is not None:
            return distance_to(body, event["window"]) <= self.sight
        return True

    def _run(self, rule, ctx):
        was = self.interruptible
        self.interruptible = was or bool(rule.get("interruptible"))
        try:
            for step in rule["do"]:
                self._step(step, ctx)
        except (PermissionDenied, _Skip, StageError, Interrupted):
            pass  # journaled, impossible, or overtaken by events; drop the rest of the rule
        finally:
            self.interruptible = was

    # ---- sensing ---------------------------------------------------------

    def _context(self, cond, event):
        """What this rule may see of the event, or None if its condition fails."""
        ctx = {"seconds": event.get("seconds", 0), "minutes_left": event.get("minutes_left"),
               "from": event.get("from"), "event": event}
        windows = self.backend.list_windows() if "windows.read" in self.granted else []
        window_cond = {k: self.resolve(v) for k, v in cond.items() if k in ("app_id", "title_contains")}
        if event.get("window") is not None and windows:
            ctx["window"] = event["window"]
        elif window_cond:
            ctx["window"] = next((w for w in windows if _window_matches(window_cond, w)), None)
        else:
            ctx["window"] = next((w for w in windows if w.focused), None)
        if window_cond and (ctx["window"] is None or not _window_matches(window_cond, ctx["window"])):
            return None

        if "browser.tabs.read" in self.granted:
            ctx["tab"] = event.get("tab")
            if "tab" not in event and ctx["window"] is not None and self.browser is not None:
                # Not a tab event: it is looking at a window, so see which tab that window shows.
                showing = [t for t in self.browser.tabs()
                           if t.active and t.title and ctx["window"].title.startswith(t.title)]
                ctx["tab"] = showing[0] if showing else None
        if "host" in cond:
            tab = ctx.get("tab")
            site = tab and next((d for d in _as_list(self.resolve(cond["host"]))
                                 if host_matches(tab.host, d)), None)
            if not site:
                return None
            ctx["site"] = site
        elif ctx.get("tab") is not None:
            host = ctx["tab"].host
            ctx["site"] = next((d for d in self.settings.get("timesinks", [])
                                if host_matches(host, d)), host)
        ctx["strikes"] = self.memory.strikes_today(ctx["site"]) if ctx.get("site") else 0
        if "hours" in cond:
            start, end = cond["hours"]
            hour = self.hour()
            if not (start <= hour < end if start <= end else hour >= start or hour < end):
                return None
        if "said_contains" in cond:
            said = str(event.get("text", "")).lower()
            if not any(word.lower() in said for word in _as_list(cond["said_contains"])):
                return None
        if "mood" in cond and self.mood() not in _as_list(cond["mood"]):
            return None
        if "knows" in cond:  # only once it has that to go on: "favourite", "a_like", "untried", "name"
            facts = self._facts(ctx)
            if not all(facts.get(key) for key in _as_list(cond["knows"])):
                return None
        if "away_days" in cond:
            low, high = cond["away_days"]
            if self.away_days < low or (high is not None and self.away_days > high):
                return None
        for kind, want in (cond.get("remembered") or {}).items():
            # How many times so far: a number for "this is the 25th", or [low, high].
            count = len(self.memory.moments((kind,)))
            low, high = want if isinstance(want, list) else (want, want)
            if count < low or (high is not None and count > high):
                return None
        if "strikes_today" in cond:
            low, high = cond["strikes_today"]
            if ctx["strikes"] < low or (high is not None and ctx["strikes"] > high):
                return None
        return ctx

    def mood(self) -> str:
        """How it feels today: the same all day, different from day to day and from the others,
        and a little swayed by yesterday (a lot of pats and play make for a playful morning)."""
        now = self.memory.clock()
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        if self._mood[0] != day:
            start = self.memory._start_of_today()
            fun = len(self.memory.moments(("pet", "ball", "found", "treat"), since=start - DAY)) - \
                len(self.memory.moments(("pet", "ball", "found", "treat"), since=start))
            pick = int(hashlib.sha256(f"{self.pack.id}:{day}".encode()).hexdigest(), 16) % 6
            self._mood = (day, "playful" if fun >= 8 else MOODS[pick % 3] if pick < 5 else "playful")
        return self._mood[1]

    def arrive(self):
        """It has come on for the day: next time it will know how long it has been."""
        self.memory.remember("seen")

    def library_draft(self, fresh_minutes=45):
        """The document they are working on: the one of theirs most recently saved, if that
        was lately. {"name", "text"} (the end of a long one), or None."""
        from .library import documents, read_document
        recent = [p for p in documents(since=time.time() - fresh_minutes * 60) if p.suffix.lower() != ".pdf"][:1]
        if not recent:
            return None
        text = read_document(recent[0])
        return {"name": recent[0].name, "text": text[-6000:]} if text.strip() else None

    def likes(self) -> list:
        """What this child has told this character they like."""
        return [note[len(LIKE):] for note in self.memory.notes(40) if note.startswith(LIKE)]

    def _field_of_view(self, body):
        return _field_of_view_box(body, self.sight, self.backend.output_size())

    def _fresh_window(self, ctx):
        window = ctx.get("window")
        current = window and next((w for w in self.backend.list_windows() if w.id == window.id), None)
        if current is None:
            raise _Skip()
        return current

    def _facts(self, ctx):
        tab = ctx.get("tab")
        minutes = max(1, round(ctx["seconds"] / 60))
        hours, rest = divmod(minutes, 60)
        parts = ([f"{hours} hour" + "s" * (hours != 1)] if hours else []) + \
                ([f"{rest} minute" + "s" * (rest != 1)] if rest or not hours else [])
        facts = _Facts(minutes=minutes, duration=" ".join(parts))
        if ctx["event"].get("earned"):
            facts["earned"] = ctx["event"]["earned"]
        if ctx["event"].get("site"):
            facts["site"] = ctx["event"]["site"]
        if tab:
            facts["host"] = ctx.get("site") or tab.host
        if ctx.get("minutes_left") is not None:
            left = ctx["minutes_left"]
            facts["minutes_left"] = left
            facts["time_left"] = "1 minute" if left == 1 else f"{left} minutes"
        if ctx["event"].get("what"):
            facts["what"] = ctx["event"]["what"]
        if ctx["event"].get("host"):
            facts.setdefault("host", ctx["event"]["host"])
        if ctx.get("blocked_minutes") is not None:
            facts["block_minutes"] = ctx["blocked_minutes"]
        elif "block_minutes" in self.settings:
            facts["block_minutes"] = self.settings["block_minutes"]
        name = who.get_name(self.name_file)  # for written lines only
        facts.update(name=name, comma_name=f", {name}" if name else "", name_comma=f"{name}, " if name else "")
        # What it has come to know about this child: told to it, or noticed by the system.
        likes = self.likes()
        favourite = self.interests.favourite() if self.interests else None
        untried = self.interests.untried() if self.interests else None
        topics = [note[len(SAW):] for note in self.memory.notes(40) if note.startswith(SAW)]
        facts.update(page_topic=topic_of(tab.url, tab.title) if tab else "", a_topic=self.rng.choice(topics) if topics else "")
        facts.update(a_like=self.rng.choice(likes) if likes else "", new_like=ctx.get("new_like", ""),
                     favourite=ACTIVITIES.get(favourite, ""), favourite_app=favourite or "",
                     untried=ACTIVITIES.get(untried, ""), untried_app=untried or "",
                     away_days=self.away_days, days_known=self.days_known)
        called = next((n[len(CALLED):] for n in self.memory.notes(60) if n.startswith(CALLED)), "")
        facts["mood"] = self.mood()
        facts["thread"] = self.notebook.last_read() if self.notebook is not None else ""
        facts["letter"] = "yes" if self.notebook is not None and self.notebook.last_letter() else ""
        facts["unlettered"] = "yes" if self.notebook is not None and self.notebook.owes_a_letter() else ""
        facts.update(my_name=called or self.pack.name.replace("The ", ""), nickname=called,
                     drawings=len(self.memory.moments(("drawing",))), found=len(self.memory.moments(("found",))),
                     week_stars=len(self.memory.moments(("star",), since=self.memory.clock() - 7 * DAY)))
        facts["week_stars_text"] = "1 star" if facts["week_stars"] == 1 else f"{facts['week_stars']} stars"
        stars = len(self.memory.moments(("star",), since=self.memory._start_of_today()))
        facts.update(stars=stars, stars_text="1 star" if stars == 1 else f"{stars} stars")
        facts["strikes_today"] = ctx.get("strikes", 0)
        facts["nth_today"] = ordinal(ctx.get("strikes", 0) + 1)
        return facts

    # ---- acting ----------------------------------------------------------

    def _act(self, kind, args, undo=None):
        """Journal an attempt and refuse it unless the permission was granted."""
        permission = STEPS[kind]
        allowed = permission in self.granted
        self.journal.record(self.pack.id, kind, args, allowed, undo)
        if not allowed:
            raise PermissionDenied(f"{self.pack.id}: {kind} needs {permission}")
        self.announce(kind, self._acting_on)  # the others can see it use its hands

    def _step(self, step, ctx):
        kind = step_kind(step)
        if step.get("with_peers") and not self.peers():
            return  # this beat of the scene needs someone to play it to
        if "if_happened" in step and bool(ctx.get("happened")) != step["if_happened"]:
            return  # a line for when they did (or did not) do what it waited for
        if "if_named" in step and bool(who.get_name(self.name_file)) != step["if_named"]:
            return  # a line that only makes sense once it knows what to call you
        if "if_knows" in step and not self._facts(ctx).get(step["if_knows"]):
            return  # it has nothing of that kind to go on yet
        if "if_knows_not" in step and self._facts(ctx).get(step["if_knows_not"]):
            return
        if "if_thought" in step and bool(ctx.get("thought")) != step["if_thought"]:
            return  # a written line for when its brain had nothing to say (or is switched off)
        value = self.resolve(step[kind], ctx)
        self._acting_on = ctx
        if kind == "say":
            if self.user_away and ctx["event"].get("type") == "idle":
                return  # nobody there to say it to
            if isinstance(value, list):
                # Several ways to say it: the one it has said least, so it does not repeat
                # itself until it has been through them all. It remembers across days.
                told = Counter(site for _, _, site in self.memory.moments(("line",)))
                fewest = min(told[line] for line in value)
                value = self.rng.choice([line for line in value if told[line] == fewest])
                self.memory.remember("line", value)
            if ctx.get("event", {}).get("quietly"):
                return  # one of the others is saying it: no need for a chorus
            text = value.format_map(self._facts(ctx))
            seconds = step.get("seconds", max(1.5, len(text) / 14))
            self.stage.say(text, seconds)
            if step.get("hold", True):  # "hold": false leaves the bubble up and carries on
                self.sleep(seconds)
        elif kind == "think":
            self._think(value, step.get("seconds", 3), ctx, see=step.get("see", ()),
                        learn=bool(step.get("learn")) and self.may_learn, long=bool(step.get("long")),
                        quiet=bool(step.get("quiet")), keep=bool(step.get("notebook")),
                        optional_see=bool(step.get("optional_see")), letter=bool(step.get("letter")))
        elif kind == "remember":
            self.memory.remember(value, ctx.get("site"))
        elif kind == "anim":
            self.asleep = value == "sleep"
            self.stage.anim(value)
        elif kind == "wait":
            self.sleep(self.rng.uniform(*value) if isinstance(value, list) else value)
        elif kind == "wander":
            # Stroll somewhere it will not be standing in front of a window, if there is room.
            free = self.free_ground() if "windows.read" in self.granted else []
            if free:
                left, right = self.rng.choice(free)
                self.stage.walk_to(round(self.rng.uniform(left + 50, right - 50)))
            else:
                self.stage.walk_to(round(self.rng.uniform(60, self.backend.output_size()[0] - 60)))
        elif kind == "hop_on_window":
            if "windows.read" not in self.granted:
                raise PermissionDenied(kind)
            windows = self.backend.list_windows()
            if not windows:
                raise _Skip()
            windows = [w for w in windows if w.y >= self.headroom]  # only where there is room to stand above it
            if not windows:
                raise _Skip()
            w = self.rng.choice(windows)
            self.stage.perch(w.id, round(self.rng.uniform(30, max(31, w.w - 30))))
        elif kind == "emote":
            self.stage.emote(value)
        elif kind == "sound":
            self.stage.sound(value)
        elif kind == "take_topic":
            # It was at the window and saw what the page was about: it keeps that, to bring up later.
            tab = ctx.get("tab")
            topic = topic_of(tab.url, tab.title) if tab else ""
            ctx["happened"] = bool(topic)
            if topic:
                self.memory.note(SAW + topic)
        elif kind == "confide":
            # Not the words, only that it happened and roughly what about; a grown-up reads it on the week's page.
            self.journal.record(self.pack.id, "confided", {"about": str(value), "to": self.pack.name.replace("The ", "")}, True)
        elif kind == "take_nickname":
            # "I'll call you Rusty": the name this child gave it. It answers to it from then on.
            nick = heard_nickname(str(ctx["event"].get("text", "")))
            ctx["happened"] = bool(nick)
            if nick:
                for old in [n for n in self.memory.notes(60) if n.startswith(CALLED)]:
                    self.memory.db.execute("DELETE FROM notes WHERE character = ? AND text = ?", (self.memory.character, old))
                self.memory.note(CALLED + nick)
        elif kind == "take_like":
            # "I like dinosaurs": it keeps that, itself. A character that was not told does not know.
            like = heard_like(str(ctx["event"].get("text", "")))
            ctx["happened"] = bool(like)
            if like:
                ctx["new_like"] = like
                self.memory.note(LIKE + like)
                self.announce("overheard", {"like": like})  # anyone else awake and about hears it too
        elif kind == "take_name":
            said = str(ctx["event"].get("text", ""))
            ctx["happened"] = bool(who.tidy(said) and who.set_name(said, self.name_file))
        elif kind == "ask_name":
            # Opens a box by the character; whatever is typed comes back as something said to it.
            self.stage.ask(value if isinstance(value, str) else "Type your name")
            answer = self.await_event("user.said", step.get("timeout", 45))
            text = answer.get("text", "") if isinstance(answer, dict) else ""
            ctx["happened"] = bool(text and who.set_name(text, self.name_file))
        elif kind == "wait_for":
            # e.g. "pet me" in a welcome: carry on when they do, or after a while anyway.
            ctx["happened"] = self.await_event(value, step.get("timeout", 20))
        elif kind == "walk_to_dock":
            # To the dock; or, given an app's name, to stand beside that picture and look at it.
            if isinstance(value, str) and "{" in value:  # "{untried_app}": wherever that is today
                value = value.format_map(self._facts(ctx))
            spot = self.stage.dock_spot(value) if isinstance(value, str) and value else None
            if isinstance(spot, (int, float)):
                # (The dock is a rail down the left: it stands at the foot of it and looks up at the picture.)
                self.stage.walk_to(self.left + (70 if self.left == self.rail else 14) if self.rail else round(spot - 58))
                self.stage.face(spot)
            else:
                width = self.backend.output_size()[0]
                self.stage.walk_to(round(width / 2 - 230))
        elif kind == "nudge":
            if value is None or not self.stage.nudge(value):
                raise _Skip()  # the ball has gone, or it has had its three goes
        elif kind == "take":
            if value is None or not self.stage.take(value):
                raise _Skip()  # someone else ate it
        elif kind == "hop":
            self.stage.hop()
        elif kind == "set_home":
            self.home_x = self.stage.state()["x"]
        elif kind == "walk_to":
            self.stage.walk_to(value)
        elif kind == "walk_home":
            self.stage.walk_to(self.home_x)
        elif kind == "announce":
            self.announce(value, ctx)
        elif kind == "approach":
            # The character this event came from, or with "any" whoever else is about.
            peers = self.peers()
            peer = self.rng.choice(peers) if value == "any" and peers else ctx.get("from")
            if peer not in peers:
                raise _Skip()  # nobody to go to
            ctx["from"] = peer
            self.stage.approach(peer, 80)
        elif kind == "look_at_window":
            if "windows.read" not in self.granted:
                raise PermissionDenied(kind)
            try:
                w = self._fresh_window(ctx)
            except _Skip:
                return  # nothing open to look at; carry on with the rule
            self.stage.face(w.x + w.w / 2)
        elif kind == "walk_to_window":
            if "windows.read" not in self.granted:
                raise PermissionDenied(kind)
            try:
                w = self._fresh_window(ctx)
            except _Skip:
                if ctx.get("event", {}).get("type", "").startswith(("ask.", "user.said")):
                    return  # asked something with no window open: it answers from where it stands
                raise
            if step.get("onto"):
                # It has business with the window itself (a tab to shut): up it goes, room or no room.
                self.stage.perch(w.id, round(min(max(w.w * 0.3, 90), w.w - 60)))
                return
            there = self.stage.on_window(w.id)
            if w.y < self.headroom or (isinstance(there, list) and len(there) >= ROOM_ON_A_WINDOW):
                # No room to stand above it (it would be standing in the page, on top of the tabs
                # and the address), or enough of them up there already: it comes and stands
                # beside the window instead, where it is in nobody's way.
                width = self.backend.output_size()[0]
                beside = w.x - 70 if w.x >= 110 else w.x + w.w + 70
                # (each has its own place along the ground there, so they do not stand in one another)
                near = self.left + 70 + max(0, min(3, round((self.home_x - HOME_X - self.left) / 170))) * 160
                if not near <= beside <= width - 60:  # the window is as wide as the screen: a corner, then
                    beside = near if abs(self.home_x - near) <= abs(self.home_x - (width - 60)) else width - 60
                self.stage.walk_to(round(min(max(beside, near), width - 60)))
                self.stage.face(w.x + w.w / 2)
            else:
                self.stage.perch(w.id, self.perch_inset)
        elif kind == "bring_work":
            # What they were working on comes back to the front: its tab in the browser, or its
            # window, hauled to the middle with the character riding on it.
            work = ctx["event"].get("work") or {}
            windows = {w.id: w for w in self.backend.list_windows()}
            w = windows.get(work.get("window"))
            if w is None:
                return  # nothing to bring back; carry on with the rule
            self._act(kind, {"window": w.id, "app_id": w.app_id, "tab": work.get("tab")})
            if work.get("tab") is not None and self.browser is not None:
                self.browser.focus_tab(work["tab"])
            width, height = self.backend.output_size()
            tx, ty = self.rail + (width - self.rail - w.w) // 2, max(0, (height - self.floor - w.h) // 2)
            if "windows.move" in self.granted and abs(tx - w.x) + abs(ty - w.y) > 40:
                self.stage.perch(w.id, PERCH_INSET)
                self._drag(w, tx, ty)
            self.backend.focus(w.id)
        elif kind == "focus_window":
            w = self._fresh_window(ctx)
            self._act(kind, {"window": w.id, "app_id": w.app_id})
            self.backend.focus(w.id)
        elif kind == "focus_work":
            apps = self.settings.get("work_apps", [])
            w = next((w for w in self.backend.list_windows() if w.app_id in apps), None)
            if w is None:
                return  # nothing to bring forward; carry on with the rule
            self._act(kind, {"window": w.id, "app_id": w.app_id})
            self.backend.focus(w.id)
        elif kind == "close_window":
            w = self._fresh_window(ctx)
            self._act(kind, {"window": w.id, "app_id": w.app_id, "title": w.title})
            self.backend.close(w.id)
        elif kind == "close_tab":
            tab = ctx.get("tab")
            if tab is None or self.browser is None:
                raise _Skip()
            self._act(kind, {"tab": tab.id, "host": tab.host})
            self.browser.close_tab(tab.id)
        elif kind == "block_site":
            site = ctx.get("site") or (ctx.get("tab") and ctx["tab"].host)
            if not site or self.blocker is None:
                raise _Skip()
            # Repeat visits today earn a longer block; the user's own limit still caps it.
            value += self.resolve(step.get("per_strike", 0)) * ctx.get("strikes", 0)
            self._act(kind, {"site": site, "minutes": value})
            granted_seconds = self.blocker.block(site, int(value * 60))
            ctx["blocked_minutes"] = max(1, round((granted_seconds or value * 60) / 60))
        elif kind == "drag_window":
            w = self._fresh_window(ctx)
            if value == "off_right":  # haul it off the edge of the screen
                value = [self.backend.output_size()[0] + 20, w.y]
            self._act(kind, {"window": w.id, "to": list(value)},
                      undo={"move_window": w.id, "to": [w.x, w.y]})
            self._drag(w, *value)
        elif kind == "give_back":   # a window they handed it: ridden back to where they had it, and theirs again
            w = self._fresh_window(ctx)
            back, at = ctx.get("event", {}).get("back"), ctx.get("event", {}).get("at")
            if not back or abs(back[0] - w.x) + abs(back[1] - w.y) < 40:
                raise _Skip()
            if at and abs(at[0] - w.x) + abs(at[1] - w.y) > 40:
                raise _Skip()   # (they have taken it back meanwhile, and put it where they want it: theirs, left alone)
            self._act(kind, {"window": w.id, "to": list(back)}, undo={"move_window": w.id, "to": [w.x, w.y]})
            self.stage.perch(w.id, PERCH_INSET)
            self._drag(w, *back)
            if "windows.focus" in self.granted:
                self.backend.focus(w.id)
        elif kind == "fetch_work":
            apps = self.settings.get("work_apps", [])
            w = next((w for w in self.backend.list_windows() if w.app_id in apps), None)
            if w is None:
                return  # nothing to bring forward; carry on with the rule
            width, height = self.backend.output_size()
            tx, ty = (width - w.w) // 2, max(0, (height - w.h) // 2)
            if abs(tx - w.x) + abs(ty - w.y) > 40:
                self._act(kind, {"window": w.id, "to": [tx, ty]},
                          undo={"move_window": w.id, "to": [w.x, w.y]})
                self.stage.perch(w.id, PERCH_INSET)
                self._drag(w, tx, ty)
            if "windows.focus" in self.granted:
                self.journal.record(self.pack.id, "focus_work", {"window": w.id, "app_id": w.app_id}, True)
                self.backend.focus(w.id)

    def _drag(self, w, tx, ty):
        """Move a window with the character riding on it, easing in and out."""
        self.stage.anim("drag")
        edge = self.backend.output_size()[0] - 30  # it lets go rather than leave the screen
        for i in range(1, DRAG_FRAMES + 1):
            f = i / DRAG_FRAMES
            f = f * f * (3 - 2 * f)
            x, y = w.x + (tx - w.x) * f, w.y + (ty - w.y) * f
            self.backend.move(w.id, x, y)
            self.stage.place(min(x + w.w - PERCH_INSET, edge), max(y, self.headroom))
            self.sleep(1 / 30)
        self.stage.anim("idle")

    def _think(self, instruction, seconds, ctx, see=(), learn=False, long=False, quiet=False, keep=False,
               optional_see=False, letter=False):
        """Ask the cloud model for one spoken line. Never blocks the rule if it fails.

        `see` adds what the character may look at for this line: "page" (the text of the
        tab you are on) and "screen" (a screenshot). Each needs its own permission and is
        left out without it. `learn` lets it keep short notes on what you like.

        `long` is a companion's considered reply rather than a quip. `quiet` lets it decide
        there is nothing worth saying. `keep` writes what was said into the notebook the two
        of them share. With `optional_see` it answers even if there was nothing to look at."""
        if self.brain is None or self.brain.disabled:
            return
        if ctx.get("event", {}).get("called_off"):
            return  # the look it was going to think about was called off: it never happened
        if self.user_away:
            return  # an empty room: it does not talk to itself, or spend your money doing it
        # A ceiling on how many lines a day it may ask the AI service for (each costs a little):
        # past it, the character falls back on its written lines until tomorrow.
        cap = self.settings.get("ai_lines_a_day", AI_LINES_A_DAY)
        if len(self.memory.moments(("asked_ai",), since=self.memory._start_of_today())) >= cap:
            return
        now = time.monotonic()
        event = ctx.get("event", {})
        asked = event.get("type") in ("user.said", "ask.selection", "ask.screen")  # they want to hear from it
        if see and not (asked or event.get("type") == "character.placed") and now - self._last_look < self.settings.get("remark_cooldown_seconds", 120):
            return  # it only looks at your screen so often, unasked
        facts = dict(self._facts(ctx))
        for private in ("name", "comma_name", "name_comma"):
            facts.pop(private, None)  # their name stays on this computer
        tab = ctx.get("tab")
        if tab:
            facts["page_title"] = tab.title
        history = self.memory.history(ctx.get("site"))
        if history:
            facts["history"] = history
        said = ctx["event"].get("text") if ctx.get("event", {}).get("type") == "user.said" else None
        if said:  # the user is talking to it: their words, and how the chat has gone so far
            if self.chat:
                facts["earlier_in_this_chat"] = list(self.chat)
            facts["they_said"] = said
        if event.get("selected"):
            facts["selected"] = str(event["selected"])[:2500]
        if long and self.notebook is not None:
            pages = self.notebook.lately()
            if pages:
                facts["notebook"] = pages
        if long:
            facts["clock"] = time.strftime("%A %H:%M")
        if "day" in see and self.interests is not None:
            # The system's own count of where the day went: which programs, which sites, how long.
            facts["their_day_on_this_computer"] = dict(self.interests.today(),
                                                       pages_read=[r["text"] for r in (self.notebook.rows[-60:] if self.notebook else [])
                                                                   if r["kind"] == "read" and r["ts"] >= self.memory._start_of_today()][-12:])
        if "draft" in see and self.library is not None:
            # What they are writing, read from the file itself (the system knows where it is kept).
            draft = self.library_draft()
            if draft:
                facts["their_draft"] = draft
        if long and self.library is not None and (said or event.get("selected") or tab):
            # From everything they have read here before: the few passages that bear on this.
            about = said or event.get("selected") or (tab.title if tab else "")
            shelf = self.library.search(str(about), limit=3, apart_from=tab.url if tab else "")
            if shelf:
                facts["from_their_library"] = [{"title": h["title"], "read_or_written": h["kind"], "when": h["when"],
                                                "passage": h["passage"]} for h in shelf]
        allowed = STEPS["think"] in self.granted
        image = None
        body = self.stage.state() if see else None
        window = ctx.get("window")
        if "page" in see and tab is None and self.browser is not None and asked:
            # Asked about "this": whatever page is in front, though no event brought it along.
            front = next((w for w in self.backend.list_windows() if w.focused), None) if "windows.read" in self.granted else None
            showing = [t for t in self.browser.tabs() if t.active]
            tab = next((t for t in showing if front and t.title and front.title.startswith(t.title)),
                       showing[0] if len(showing) == 1 else None)
            if tab:
                facts["page_title"] = tab.title
        if allowed and "page" in see and "browser.page.read" in self.granted and tab and self.browser:
            # It reads over your shoulder: only from the window it is standing at. (Asked what it
            # makes of a page, it walks over first.)
            if (window is None or distance_to(body, window) <= READING_DISTANCE) and (asked or not is_private(tab.host)):
                page = self.browser.read_page(tab.id)
                if page:
                    # Room for the argument, not the whole site; a quip needs only the top of it.
                    page = dict(page, text=str(page.get("text", ""))[:9000 if long else 2000])
                    wrote = [str(t) for t in page.pop("typed", None) or [] if str(t).strip()]
                    if wrote and long:
                        # What they have typed into the page (a writing pad, an editor): theirs, not the site's.
                        facts["they_wrote_in_this_page"] = wrote
                    facts["page"] = page
        if self.sense is not None and (long or see or said) and "browser.tabs.read" in self.granted:
            # What is on their screen in the browser and what held them there, from the pages' own
            # words as they went (chard/sense.py): most of the time this says it, without a picture.
            known = self.sense.context(tab.id if tab else None, budget=7000 if long else 2500)
            if known and not is_private(urlsplit(known.get("page", {}).get("url", "")).hostname or ""):
                facts["in_the_browser"] = known
        seen_words = bool((facts.get("in_the_browser") or {}).get("on_their_screen_now"))
        thin = "page" in see and not facts.get("they_wrote_in_this_page") and not seen_words and \
            len(str((facts.get("page") or {}).get("text", ""))) < 400
        if allowed and "screen.see" in self.granted and ("screen" in see or (asked and long and thin and (window is not None or tab is not None))):
            # Asked about a page that gives it next to nothing to read (a document drawn as a
            # picture, a PDF, a canvas): it looks at the screen instead, as anyone beside you would.
            # (A look it was seen to take, a moment ago, is the look it thinks about: not another.)
            image = event.get("image") or self.backend.screenshot(self._field_of_view(body if body is not None else self.stage.state()))
        if see and "page" not in facts and image is None and not optional_see and not facts.get("selected") \
                and not facts.get("their_draft") and not facts.get("their_day_on_this_computer"):
            return  # it went to look and there was nothing it could see: better silent than guessing
        if see or said:
            self.stage.emote("dots")  # you can see it thinking
        if allowed and (learn or see):
            notes = self.memory.notes()
            if notes:
                facts["what_you_know_they_like"] = notes
        # What it knows of this child, all of it, so that what it says is about them.
        likes = self.likes()
        looked = [note[len(SAW):] for note in self.memory.notes(40) if note.startswith(SAW)]
        if likes:
            facts["they_told_you_they_like"] = likes[:10]
        if looked:
            facts["you_saw_them_look_at"] = looked[:10]
        for passing in ("a_like", "a_topic", "new_like"):
            facts.pop(passing, None)  # one picked at random, for written lines; the lists above say it better
        if self.homework:
            instruction += HOMEWORK_HELP
            facts["homework_time"] = True
        request = {"instruction": instruction, "observed": facts}
        sent = {"sent_to_cloud": request}
        if image:
            sent["screenshot"] = self.journal.keep_file(image, ".jpg")
        # Written before the call, so the journal holds exactly what may leave the machine.
        self.journal.record(self.pack.id, "think", sent, allowed)
        if not allowed:
            return
        self.memory.remember("asked_ai")
        started = time.monotonic()
        line, notes = self.brain.remark(self.pack.persona, instruction, facts, image=image, learn=learn,
                                        **({"long": True} if long else {}))
        if event.get("called_off"):
            # Called off while it was thinking: the picture it kept goes, and it says nothing.
            if sent.get("screenshot"):
                try:
                    os.remove(sent["screenshot"])
                except OSError:
                    pass
            self.journal.record(self.pack.id, "think_result", {"sent": True, "reply": None, "called_off": True}, True)
            return
        chose_silence = bool(line) and line.strip(" .\"'") in ("-", "\u2013", "\u2014", "")
        if chose_silence:
            line = None  # it looked, and kept its thoughts to itself
        ctx["thought"] = line  # so a rule can fall back to a written line if this said nothing
        if quiet and chose_silence:
            ctx["thought"] = "-"  # (silence it chose is not the AI being off: no written line instead)
        if said and line:
            self.chat = (self.chat + [{"they": said, "you": line}])[-(12 if long else 5):]
        showing = getattr(self.brain, "wants_open", "") if said else ""
        if showing and line and self.open_page is not None and "browser.open" in self.granted:
            # They asked to be shown something: it opens the page (the one thing its hands may do).
            address = showing if showing.startswith(("http://", "https://")) else "https://duckduckgo.com/?q=" + quote_plus(showing)
            self.journal.record(self.pack.id, "open_page", {"address": address}, True)
            self.open_page(address)
        if said and line and self.ask_system is not None:
            for kind in ("done", "goal", "point"):
                wanted = getattr(self.brain, "wants_" + kind, "")
                if wanted:
                    self.ask_system({"done": "do"}.get(kind, kind), wanted)
        later = getattr(self.brain, "wants_remind", "") if said else ""
        if later and line and self.reminders is not None and "|" in later:
            when, _, what = later.partition("|")
            due = self.reminders.add(when.strip(), what.strip(), url=tab.url if tab else "")
            self.journal.record(self.pack.id, "remind", {"when": when.strip(), "what": what.strip(), "kept": due is not None}, True)
        if letter:
            # Not said aloud: written down, for them to find (in the notebook) next time.
            if line and self.notebook is not None:
                self.notebook.add("letter", line)
        elif keep and self.notebook is not None:
            about = facts.get("page_title") or ""
            if said:
                self.notebook.add("you", said)
            elif event.get("selected"):
                self.notebook.add("you", "asked about: " + str(event["selected"])[:300])
            if line:
                self.notebook.add("owl", line, about=about)
        if long and line:  # long enough to read it: about three words a second, and a breath
            seconds = max(seconds, min(45.0, 2.5 + len(line.split()) / 2.6))
        for note in notes:
            self.memory.note(note)
        if see and not self.brain.disabled:
            self._last_look = time.monotonic()
        self.journal.record(self.pack.id, "think_result", {
            "sent": not self.brain.disabled, "reply": line, "noted": notes,
            "seconds": round(time.monotonic() - started, 2)}, True)
        if line and not letter:
            self.stage.say(line, seconds)
            # (A long reply stays up to be read while it gets on with things, and so that the
            # next thing said to it is not kept waiting.)
            self.sleep(min(seconds, 5.0) if long else seconds)


def _field_of_view_box(body, sight, screen):
    """The part of the screen around a character that it can see: (x, y, w, h)."""
    if sight is None:
        return None  # all of it
    width, height = screen
    left, top = max(0, int(body["x"] - sight)), max(0, int(body["y"] - 50 - sight))
    right, bottom = min(width, int(body["x"] + sight)), min(height, int(body["y"] - 50 + sight))
    return left, top, max(1, right - left), max(1, bottom - top)


def _as_list(value):
    return value if isinstance(value, list) else [value]


def _window_matches(cond: dict, window) -> bool:
    if "app_id" in cond and window.app_id not in _as_list(cond["app_id"]):
        return False
    if "title_contains" in cond and cond["title_contains"].lower() not in window.title.lower():
        return False
    return True


class Watcher:
    """Turns polled desktop state into events: opened, focus changed, dwell, tabs."""

    def __init__(self, backend, browser=None, browser_apps=(), blocker=None, allowed=lambda: None,
                 spent=lambda host: None, distracting=lambda host: False):
        self.backend = backend
        self.browser = browser
        self.browser_apps = set(browser_apps)
        self.blocker = blocker
        self.allowed = allowed  # the sites this household permits, or None for any
        self.spent = spent      # host -> the site whose daily minutes are used up, or None
        self.distracting = distracting  # host -> is it one they asked to be kept off, just now?
        self._seen = None
        self._focused = None
        self._since = 0.0
        self._host = None
        self._tab = None
        self._host_since = 0.0
        self._page = None        # the page in front (its address, less any #part), and since when
        self._page_since = 0.0
        self._hops = []          # when the page changed, on a video or social site, lately
        self._hop_told = -1e9

    def poll(self, now: float) -> list:
        events = []
        windows = self.backend.list_windows()
        ids = {w.id for w in windows}
        if self._seen is not None:
            events += [{"type": "window.opened", "window": w} for w in windows if w.id not in self._seen]
        self._seen = ids
        focused = next((w for w in windows if w.focused), None)
        focused_id = focused.id if focused else None
        if focused_id != self._focused:
            self._focused, self._since = focused_id, now
            events.append({"type": "focus.changed", "window": focused})
        elif focused is not None:
            events.append({"type": "focus.dwell", "window": focused, "seconds": now - self._since})
        if self.browser is not None:
            events += self._poll_tabs(now, focused)
        return events

    def _poll_tabs(self, now, focused):
        events = []
        tabs = self.browser.tabs()
        if self.blocker is not None:  # the user's commitment holds whoever is on screen
            for tab in tabs:
                left = self.blocker.seconds_left(tab.host)
                if left > 0:
                    self.browser.close_tab(tab.id)
                    events.append({"type": "tab.blocked", "tab": tab, "window": focused,
                                   "minutes_left": max(1, round(left / 60))})
        allowed = self.allowed()
        if allowed is not None:  # "only chosen websites": anything else is closed
            for tab in tabs:
                if tab.url.startswith(("http://", "https://")) and tab.host and \
                        not any(host_matches(tab.host, site) for site in allowed):
                    self.browser.close_tab(tab.id)
                    events.append({"type": "tab.not_allowed", "tab": tab, "window": focused})
        for tab in tabs:  # a site whose minutes for today are used up is done until tomorrow
            site = self.spent(tab.host) if tab.host and tab.id not in {e["tab"].id for e in events} else None
            if site:
                self.browser.close_tab(tab.id)
                events.append({"type": "tab.over_budget", "tab": tab, "window": focused, "site": site})
        for tab in tabs:  # a grown-up asked for quiet to work in: the places time goes are shut for now
            if tab.host and tab.id not in {e["tab"].id for e in events} and self.distracting(tab.host):
                self.browser.close_tab(tab.id)
                events.append({"type": "tab.distraction", "tab": tab, "window": focused, "site": tab.host})
        blocked = {e["tab"].id for e in events}
        current = None
        if focused is not None and focused.app_id in self.browser_apps:
            active = [t for t in tabs if t.active and t.id not in blocked]
            # The compositor, not the browser, says which window you are looking at.
            current = next((t for t in active if t.title and focused.title.startswith(t.title)),
                           active[0] if len(active) == 1 else None)
        host = current.host if current else None
        self._tab = current   # the tab in front, for whoever needs to know which it is
        if host != self._host:
            self._host, self._host_since = host, now
            events.append({"type": "tab.changed", "tab": current, "window": focused})
        elif current is not None:
            events.append({"type": "tab.dwell", "tab": current, "window": focused,
                           "seconds": now - self._host_since})
        # The same, page by page: a new video or article on the same site starts a new count.
        page = current.url.split("#")[0] if current else None
        if page != self._page:
            # Flicking: page after page on a video or social site with hardly a look at any.
            if current is not None and self._page is not None and now - self._page_since < HOP_SECONDS and \
                    any(host_matches(current.host, s) for s in (*VIDEO_SITES, *SOCIAL_SITES)):
                self._hops = [t for t in self._hops if now - t < HOP_WINDOW] + [now]
                if len(self._hops) >= HOPS and now - self._hop_told > HOP_REST:
                    self._hop_told, pages, self._hops = now, len(self._hops), []
                    events.append({"type": "page.hopping", "tab": current, "window": focused, "pages": pages})
            self._page, self._page_since = page, now
            if current is not None:   # (a new page in front: for the Fox's eyes, chard/eyes.py)
                events.append({"type": "page.arrived", "tab": current, "window": focused})
        elif current is not None:
            events.append({"type": "page.dwell", "tab": current, "window": focused,
                           "seconds": now - self._page_since})
        return events
