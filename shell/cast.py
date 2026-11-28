"""Everyone on screen. Routes stage commands to the right character and lets
characters find each other. No GTK in here, so it can be tested anywhere."""
from __future__ import annotations

import math
import os
import time

try:
    from together import Together
    from meteor import Meteors
    from dream import Dreaming
    from hearth import EMBERS, Tending
    from season import Drifting
except ImportError:   # (imported from outside the shell's folder, by the tests)
    from shell.together import Together
    from shell.meteor import Meteors
    from shell.dream import Dreaming
    from shell.hearth import EMBERS, Tending
    from shell.season import Drifting

ENTRANCE_GAP = 70  # newcomers queue up off the left edge this far apart
RAIL = 64          # the dock: a rail down the left edge, kept clear of windows
STRIP = 36         # the ground: a strip along the bottom, kept clear of windows; the characters live along it
DOCK_HEIGHT = STRIP
TILE = 46          # one dock button
RAIL_HEAD = 62     # where the buttons start, under the clock
CROWDED = 78       # two characters standing closer than this on the ground are in one another's way
MIND_AFTER = 6.0  # seconds standing in front of the page they are at, before it steps aside
MINDING_ITS_OWN = ("sleep", "loaf", "deep", "drag", "point", "eat", "hide", "away", "sweep", "post", "scold", "crouch")   # (there on purpose)
APART = 130        # ...and this is how far apart they are once one has stepped aside
CLOSE = 20         # the close button drawn on a window's title bar
MARGIN_OPEN = 8.0      # seconds a note in the margin stays open before it folds to its tab
MARGIN_KEPT = 180.0    # ...and how long its tab stays, to be opened again
MARGIN_TAB = 28        # the folded note's tab, square
TAPE_NOTCH = 34    # px along the floor its tail is pulled for each frame of the desk it scrubs back through
PANEL_W, PANEL_H = 780, 628   # the grown-ups' settings card
STEP = 15          # minutes: how far a press of + or - moves bedtime or screen time
PHRASES = ["Hello!", "Let's play!", "Hide and seek!", "Tell me a joke!", "I'm bored!", "How do I draw?", "Wake my drawing!",
           "It's someone else!", "Help!", "Goodnight!"]  # one press to say
# ...and for a grown-up: company that knows when to keep quiet.
NOTE = "@note"   # ...or while it is a note for the recording
GOAL = "@goal"   # "who" the typing box belongs to while it is the goal box
GROWNUP_PHRASES = ["What do you make of this?", "Argue with me", "Tell me something interesting", "Where were we?",
                   "Put the desk back", "Read my draft", "Show me the notebook", "Help me focus", "I'm done", "Goodnight!"]


def reflex_window(container) -> dict:
    """A window as a compositor event describes it (sway's "container"), in the world's terms:
    its top is the top of its title bar."""
    rect, bar = container.get("rect") or {}, (container.get("deco_rect") or {}).get("height", 0)
    return {"id": container.get("id"), "x": rect.get("x", 0), "y": rect.get("y", 0) - bar,
            "w": rect.get("width", 0), "h": rect.get("height", 0) + bar,
            "app": container.get("app_id") or (container.get("window_properties") or {}).get("class") or ""}


class Cast(Together, Meteors, Dreaming, Tending, Drifting):
    def __init__(self, make_actor, make_prop=None):
        self._together_init()
        self._meteor_init()
        self._dream_init()
        self._tend_init()
        self._drift_init()
        self.make_actor = make_actor
        self.make_prop = make_prop or make_actor  # props fall like bodies, straight to the ground
        self.actors = {}  # who -> actor, in order of arrival
        self.size = (0, 0)
        self.windows = []
        self.props = {}       # id -> a small falling thing on the desktop (a treat)
        self.signals = []     # things the user did that the daemon should hear about
        self.hidden_until = 0.0
        self.t = 0.0
        self.dock = []        # [{"id", "label", "icon"}]: empty means no dock
        self.pilot = None     # a character has dropped in with a cursor of its own: {"who", "x", "y", "from", "to", "t0", "dur", "typing"}
        self.verdict = None   # what it just wrote can be kept or taken back: {"x", "y", "until"}
        self.snap = None      # a look at the screen just taken: {"id", "thumb", "by", "taken", "send_at", "until", "state"}
        self.hearth = False   # the little fireplace on the floor, for a page to be forgotten (chard/fireplace.py)
        self.burning = None   # a page on its way into it: {"x", "y", "title", "since"}
        # Its tail, to scrub the desk back through its last job (chard/tape.py): {"who", "labels" (one a frame),
        # "at" (the frame scrubbed to), "desk" (the frame the desk has reached), "floor", "since", "held"}
        self.tape = None
        self.gift = None      # something the Fox brought, on the ground at their feet: {"x", "title", "since", "until"} (chard/gifts.py)
        self.threads = []     # balls of yarn on the desk: [{"id", "name", "count", "since" (when it rolled in)}] (chard/threads.py)
        self.world = None     # a job of the Fox's changed files: {"name", "text", "files", "can", "back", "until"} (chard/undo.py)
        self.visit = None     # someone sent away is flying past to look in: {"who", "from", "until"}
        self.recorder = {"available": False, "since": None, "notes": 0}   # recording what they do, to show someone
        self.goal = {"text": "", "inferred": ""}   # what they said they are meant to be doing / what it looks like they are on
        self.margin = None    # {"window", "text", "when", "until"}: a note pinned beside a window for a while
        self.gaze_dot = None  # (x, y, since): a dot to look at, while their eyes are calibrated (mac/gaze.py)
        self.gaze_live = False   # the Mac's camera is telling where their eyes are: a small eye by the clock says so
        self.gaze_seen = None    # (x, y, when): where it thinks they look, drawn while they check it (mac/gaze.sh show)
        self.takein = {}      # who -> a page being taken in: {"words", "from", "t0", "chip", "kind", "private"}
        self.kid = True       # who is at the keyboard: a child, or a grown-up (the daemon says)
        self.night = None     # {"reason", "pin", "entry", "pad", "wrong_until"} while the screen sleeps
        self.speaker = None   # the shell's voice, if it has one
        self.panel = None     # the grown-ups' settings, while open
        self.asking = None    # a yes/no question on screen: {"about", "text", "yes", "no"}
        self.status = {}      # what the dock shows beside the clock: the battery, on a laptop
        self.talk_offer = None  # (who, until): a little speech button over the one you just patted
        self.typing = None    # who the user is typing something to, while the box is open
        self.focus = None     # homework time: the only dock pictures that work, or None for all
        self.named = (None, 0.0)  # the dock picture whose name is showing, and until when
        self.curtain = False  # a window has the whole screen: draw nothing, be in nobody's way
        self.starting = {}    # dock app id -> when to give up bobbing its picture
        self.prompt = None    # what the box asks for, when a character opened it with a question
        self.sags = []        # [(window id, px)]: a window a body has just landed on, to dip under it and spring back
        self._reflexes = []   # [(change, window, until)]: heard of before the window reached the world, to look at once it has
        self._heard = {}      # window id -> when a title change of it last flicked an ear
        self._last_rect = {}  # window id -> where it was, for looking at the gap a closed one leaves
        # The room's mood (chard/mood.py decides, the daemon says): how warm and dim toward
        # midnight, the window they are deep in (the rest frosted), dust on untouched windows,
        # and how many are in the drawer. "shown" eases toward it, so nothing snaps.
        self.mood = {"warm": 0.0, "deep": None, "clear": [], "dust": {}, "drawer": 0}
        self.mood_shown = {"warm": 0.0, "frost": 0.0, "deep": None}
        self._next_prop = 1

    def resize(self, w, h):
        self.size = (w, h)
        for actor in self.actors.values():
            actor.resize(w, h)

    @property
    def floor(self):
        return 0   # the characters stand on the bottom of the screen itself

    @property
    def strip(self):
        """How much of the bottom of the screen is kept clear of windows: the ground."""
        return STRIP if self.dock else 0

    @property
    def rail(self):
        """How much of the left of the screen the dock takes."""
        return RAIL if self.dock else 0

    @property
    def ground_left(self):
        """Where the ground the characters live on begins: past the rail, and past the box
        a grown-up says things in, so nobody stands on that."""
        goal = self.goal_button()
        return goal[0] + goal[2] - 40 if goal else self.rail

    def _lay_floor(self):
        for body in [*self.actors.values(), *self.props.values()]:
            on_ground = body.on == "ground"
            body.floor, body.left = self.floor, self.ground_left
            if on_ground:
                body.y = body.ground_y

    def dock_tiles(self):
        """[(app, x, y, size)] for each dock button, down the rail on the left: the apps under
        the clock, and at the foot of it the toys, the recorder, turning off and settings."""
        _width, height = self.size
        if not self.dock:
            return []
        foot = [{"id": "treat", "label": "Treat", "icon": "treat"}, {"id": "ball", "label": "Ball", "icon": "ball"}]
        if self.recorder["available"]:
            # For showing someone what you mean: record what you do, and leave notes as you go.
            on = self.recorder["since"] is not None
            foot.append({"id": "record", "label": "Stop recording" if on else "Record", "icon": "record"})
            if on:
                foot.append({"id": "note", "label": "Leave a note", "icon": "note"})
        if self.mood["drawer"]:   # windows the Fox swept away, dusty: one press and they are all back
            foot.append({"id": "drawer", "label": f"The drawer ({self.mood['drawer']})", "icon": "drawer"})
        foot.append({"id": "power", "label": "Turn off", "icon": "power"})
        foot.append({"id": "settings", "label": "Settings" if not self.kid else "Grown-ups", "icon": "gear"})
        top, bottom = RAIL_HEAD, height - 14
        step = min(TILE + 4, (bottom - top - 10) / (len(self.dock) + len(foot)))   # (a short screen: closer together)
        x = (RAIL - TILE) / 2

        def hop(app):  # a picture that was pressed bobs until its window is up
            return abs(math.sin(self.t * 7)) * 7 if self.starting.get(app["id"], 0) > self.t else 0
        tiles = [(app, x + hop(app), top + i * step, TILE) for i, app in enumerate(self.dock)]
        tiles += [(app, x, bottom - (len(foot) - i) * step, TILE) for i, app in enumerate(foot)]
        return tiles

    # ---- talking to a character ----------------------------------------------

    def offer_talk(self, who, seconds=4.0):
        """Just patted: for a few seconds it has a speech button over its head."""
        self.talk_offer = (who, self.t + seconds)

    def talk_button(self):
        """(who, x, y, size) of the speech button on screen, or None."""
        if not self.talk_offer or self.typing or self.t > self.talk_offer[1]:
            return None
        actor = self.actors.get(self.talk_offer[0])
        if actor is None:
            return None
        half, tall = actor.grab_box()
        x = min(max(actor.x + half * 0.5, 8), self.size[0] - 44)
        return self.talk_offer[0], x, max(8, actor.y - tall - 40), 36

    def goal_button(self):
        """(x, y, w, h) of the small panel that holds what they are meant to be doing, and
        where they say things: on the ground, beside the foot of the rail. None on a child's desktop."""
        if self.kid or not self.dock:
            return None
        return RAIL + 6, self.size[1] - STRIP + 4, 236, STRIP - 8

    def yarn(self):
        """[(thread, x, y, r)]: each ball of yarn on the ground, at the right end of it; a new one
        rolls in from the edge of the screen over a second and a half."""
        if self.kid or not self.dock or self.night:
            return []
        out = []
        beside = 82 if self.hearth_box() else 0   # (left of the fireplace)
        for i, thread in enumerate(self.threads[:3]):
            home = self.size[0] - 34 - beside - i * 48
            rolled = min(1.0, max(0.0, (self.t - thread.get("since", -9)) / 1.5))
            rolled = 1 - (1 - rolled) ** 3
            x = self.size[0] + 30 + (home - self.size[0] - 30) * rolled
            out.append((thread, x, self.size[1] - 19, 18))
        return out

    def tail_box(self):
        """(x, y, w, h) of the Fox's tail while it has a tape to scrub, or None."""
        t = self.tape
        if not t or self.kid or self.night or self.hidden:
            return None
        actor = self.actors.get(t["who"])
        if actor is None or getattr(actor, "held", False):
            return None
        half, tall = actor.grab_box()
        back = -getattr(actor, "facing", 1)
        near, far = actor.x + back * half * 0.2, actor.x + back * half * 1.35
        return min(near, far), actor.y - tall * 0.55, abs(far - near), tall * 0.55 + 6

    def scrub_begin(self, x, y) -> bool:
        """A press on its tail: it is held, to be pulled back through the frames (or forward again)."""
        box = self.tail_box()
        if box is None or not (box[0] <= x <= box[0] + box[2] and box[1] <= y <= box[1] + box[3]):
            return False
        back = -getattr(self.actors[self.tape["who"]], "facing", 1)
        self.tape["held"] = {"x0": x, "y0": y, "at0": self.tape["at"], "back": back, "x": x, "y": y}
        return True

    def scrub_move(self, x, y):
        """Pulled away from its body, a notch a frame back; toward it, forward again."""
        t = self.tape
        held = t.get("held") if t else None
        if not held:
            return
        held["x"], held["y"] = x, y
        frame = max(t["floor"], min(len(t["labels"]) - 1, held["at0"] - int((x - held["x0"]) * held["back"] / TAPE_NOTCH)))
        if frame != t["at"]:
            t["at"] = frame
            self.signals.append({"name": "tape.to", "frame": frame})

    def scrub_end(self):
        if self.tape:
            self.tape["held"] = None
            self.tape["since"] = self.t

    def tape_notches(self):
        """Where each frame's notch is, [(frame, x)], and the line's y; ([], 0) when none show."""
        t, box = self.tape, self.tail_box()
        if not t or box is None:
            return [], 0
        actor = self.actors[t["who"]]
        held = t.get("held")
        y = actor.y - actor.grab_box()[1] - 20   # (a line above its head: the floor is too near the screen's edge)
        if held:   # (each notch where the pointer pulling its tail reaches that frame)
            origin, at0, back = held["x0"], held["at0"], held["back"]
        else:      # (out from the tip of its tail)
            back = -getattr(actor, "facing", 1)
            origin, at0 = (box[0] if back < 0 else box[0] + box[2]), t["at"]
        return [(k, origin + back * TAPE_NOTCH * (at0 - k)) for k in range(t["floor"], len(t["labels"]))], y

    def hearth_box(self):
        """(x, y, w, h) of the little fireplace, bottom right on the floor, or None."""
        if not self.hearth or self.kid or not self.dock or self.night:
            return None
        return self.size[0] - 72, self.size[1] - 47, 60, 45

    def burn_flight(self):
        """The page on its way into the fire: (x, y, turn, size) for the paper as it flies, None once it is in;
        and how much the fire flares now (0 to 1)."""
        box = self.hearth_box()
        if not self.burning or box is None:
            self.burning = None
            return None, 0.0
        age = self.t - self.burning["since"]
        if age >= 2.6:
            self.burning = None
            return None, 0.0
        flare = 0.0 if age < 0.85 else max(0.0, 1.0 - (age - 0.85) / 1.75)
        if age >= 0.9:
            return None, flare
        k = age / 0.9
        ease = k * k * (3 - 2 * k)
        x0, y0 = self.burning["x"], self.burning["y"]
        x1, y1 = box[0] + box[2] / 2, box[1] + box[3] - 12
        x = x0 + (x1 - x0) * ease
        y = y0 + (y1 - y0) * ease - math.sin(math.pi * ease) * min(160.0, abs(x1 - x0) * 0.35 + 40)
        return (x, y, ease * 2.4, 1.5 - 0.9 * ease), flare

    def gift_box(self):
        """(x, y, w, h) of the folded paper the Fox brought, on the ground, while it is there."""
        if not self.gift or self.t >= self.gift["until"] or self.night:
            self.gift = None if self.gift and self.t >= self.gift["until"] else self.gift
            return None
        fall = min(1.0, (self.t - self.gift["since"]) / 0.45)   # (from its mouth to the ground)
        ground = self.size[1] - 4
        return self.gift["x"] - 15, ground - 22 - (1 - fall * fall) * 34, 30, 22

    def yarn_at(self, x, y):
        return next((t for t, bx, by, r in self.yarn() if (x - bx) ** 2 + (y - by) ** 2 <= (r + 6) ** 2), None)

    def typing_box(self):
        """(x, y, width) for the box the user types in, beside whoever they are talking to."""
        if self.typing == NOTE:   # a note for the recording: beside its button on the rail
            spot = next((t for t in self.dock_tiles() if t[0]["id"] in ("note", "record")), None)
            return RAIL + 12, (spot[2] if spot else self.size[1] - 200), 520
        if self.typing == GOAL:   # the goal box: just above its place on the ground
            spot = self.goal_button()
            return (spot[0], spot[1] - 52, 440) if spot else None
        actor = self.actors.get(self.typing)
        if actor is None:
            return None
        half, tall = actor.grab_box()
        width = 320 if self.kid else 460   # a grown-up has more to say
        x = min(max(actor.x - width / 2, 8), self.size[0] - width - 8)
        # A question is asked in a bubble over its head, so the answer goes above the bubble;
        # otherwise the things to say with one press sit between the box and its head.
        rows = len({top for _, _, top, _ in self._flow(x)})
        return x, max(8, actor.y - tall - (118 if self.prompt else 56 + 44 * rows)), width

    def _flow(self, x):
        """Where each ready-made phrase goes: [(phrase, left, row top from the first row, width)],
        left to right, starting a new row when one is full."""
        placed, left, top = [], x, 0
        for phrase in (PHRASES if self.kid else GROWNUP_PHRASES):
            w = 26 + len(phrase) * 9
            if left > x and left + w > min(self.size[0] - 8, x + (440 if self.kid else 560)):
                left, top = x, top + 44
            placed.append((phrase, left, top, w))
            left += w + 8
        return placed

    def phrase_buttons(self):
        """[(phrase, x, y, w, h)] under the typing box: things to say with one press."""
        box = self.typing_box() if self.typing else None
        if box is None or self.prompt or self.typing in (GOAL, NOTE):
            return []  # a question wants a typed answer, not a ready-made phrase
        x, y, _width = box
        return [(phrase, left, y + 48 + top, w, 38) for phrase, left, top, w in self._flow(x)]

    def press_talk(self, x, y):
        """A click while the typing box is open: a ready-made phrase, or outside to call it off."""
        for phrase, bx, by, bw, bh in self.phrase_buttons():
            if bx <= x <= bx + bw and by <= y <= by + bh:
                self.say_to(self.typing, phrase)
                return phrase
        box = self.typing_box()
        if box and not (box[0] <= x <= box[0] + box[2] and box[1] <= y <= box[1] + 44):
            self.typing_off(self.typing)  # clicked away
        return None

    def typing_off(self, who):
        """They closed the box without saying anything (Escape)."""
        self.typing = self.prompt = None
        if who not in (NOTE, GOAL) and who in self.actors:
            self.signals.append({"name": "user.typing_off", "who": who})

    def drafting(self, who, text):
        """What they have typed to a character so far, not sent yet: the daemon hears the latest of
        it (only the latest, however fast they type), to be ready for it here (chard/company.drafting)."""
        if who in (NOTE, GOAL) or who not in self.actors:
            return
        self.signals = [s for s in self.signals if s.get("name") != "user.drafting"]
        so_far = " ".join(str(text).split())[:600]
        if str(text)[-1:].isspace():   # (a word just finished: the space after it is kept, so it counts as typed)
            so_far += " "
        self.signals.append({"name": "user.drafting", "who": who, "text": so_far})

    def say_to(self, who, text):
        """The user said something to a character. Closes the box and tells the daemon."""
        self.typing = self.talk_offer = self.prompt = None
        text = " ".join(str(text).split())[:600]
        if who == NOTE:   # a note left in the recording: what they noticed, in their words
            if text:
                self.signals.append({"name": "record.note", "text": text})
            return
        if who == GOAL:   # typed into the box on the dock: said to them, or a goal (the daemon tells which)
            if text:
                self.signals.append({"name": "dock.said", "text": text})
            return
        if text and who in self.actors:
            self.signals.append({"name": "user.said", "who": who, "text": text})

    # ---- a yes/no question ---------------------------------------------------

    def ask(self, about, text, yes="Yes", no="No", small=False, who=None, seconds=45.0):
        self.asking = {"about": about, "text": text, "yes": yes, "no": no}
        if small:   # a light question from a character: a little card over its head, the screen left to them
            self.asking.update(small=True, who=who, until=self.t + seconds)

    SMALL_CARD = (330, 100)

    @property
    def blocking(self):
        """A question that has the whole screen (a light one, over a character's head, does not)."""
        return bool(self.asking) and not self.asking.get("small")

    def on_card(self, x, y):
        card = self.question_card()
        return bool(card) and card[0] <= x <= card[0] + card[2] and card[1] <= y <= card[1] + card[3]

    def question_card(self):
        """(x, y, w, h) of a small question's card: over the head of whoever asks, on the screen."""
        if not (self.asking and self.asking.get("small")):
            return None
        w, h = self.SMALL_CARD
        actor = self.actors.get(self.asking.get("who"))
        if actor is not None:
            _half, tall = actor.grab_box()
            x, y = actor.x - w / 2, actor.y - tall - h - 14
        else:
            x, y = self.size[0] / 2 - w / 2, self.size[1] - h - 120
        left = self.rail + 8 if self.dock else 8
        return (max(left, min(self.size[0] - w - 8, x)), max(8, min(self.size[1] - h - 8, y)), w, h)

    def question_buttons(self):
        """[(answer, label, x, y, w, h)] for the question on screen."""
        if not self.asking:
            return []
        card = self.question_card()
        if card:
            x, y, w, h = card
            return [("yes", self.asking["yes"], x + 16, y + h - 50, (w - 44) / 2, 36),
                    ("no", self.asking["no"], x + 28 + (w - 44) / 2, y + h - 50, (w - 44) / 2, 36)]
        cx, cy = self.size[0] / 2, self.size[1] / 2
        if self.asking.get("pad"):  # the grown-ups' PIN, to be let in as a grown-up
            return [(key, {"back": "⌫", "close": "✕"}.get(key, key), x, y, w, h) for key, x, y, w, h in self._pad(cy - 40)]
        options = self.asking.get("options")
        if options:  # a choice among several ("Who is here today?"): a row of big names
            w, gap = 170, 16
            left = cx - (len(options) * w + (len(options) - 1) * gap) / 2
            return [(key, label, left + i * (w + gap), cy + 10, w, 64) for i, (key, label) in enumerate(options)]
        return [("yes", self.asking["yes"], cx - 170, cy + 10, 150, 64),
                ("no", self.asking["no"], cx + 20, cy + 10, 150, 64)]

    def press_question(self, x, y):
        for answer, _label, bx, by, bw, bh in self.question_buttons():
            if bx <= x <= bx + bw and by <= y <= by + bh:
                if self.asking.get("pad"):
                    asked = self.asking
                    if answer == "back":
                        asked["entry"] = asked["entry"][:-1]
                    elif answer != "close":
                        asked["entry"] += answer
                    if answer == "close" or len(asked["entry"]) == 4:
                        self.asking = None
                        asked["result"]["choice"] = "" if answer == "close" else asked["entry"]
                        asked["done"].set()
                    return answer
                if self.asking.get("options"):  # whoever asked is waiting for the answer
                    asked, self.asking = self.asking, None
                    asked["result"]["choice"] = answer
                    asked["done"].set()
                    return answer
                asked, self.asking = self.asking, None
                if answer == "yes":
                    self.signals.append({"name": asked["about"]})
                elif asked.get("no_about"):   # (a "no" that matters to whoever asked)
                    self.signals.append({"name": asked["no_about"]})
                return answer
        return None

    # ---- the grown-ups' settings ------------------------------------------

    def _card(self):
        width, height = self.size
        return (width - PANEL_W) / 2, (height - PANEL_H) / 2

    def _pad(self, top):
        """A number pad centred on the screen: [(key, x, y, w, h)]."""
        size, gap = 62, 10
        left = self.size[0] / 2 - (3 * size + 2 * gap) / 2
        keys = [str(n) for n in range(1, 10)] + ["back", "0", "close"]
        return [(key, left + (i % 3) * (size + gap), top + (i // 3) * (size + gap), size, size)
                for i, key in enumerate(keys)]

    def panel_layout(self):
        """Everything on the settings card: (labels, buttons). A label is (text, x, y, size,
        bold); a button is {"id", "label", "x", "y", "w", "h", "on"} with `on` True, False
        or None for a plain button."""
        if not self.panel:
            return [], []
        left, top = self._card()
        labels, buttons = [("Grown-ups", left + 36, top + 22, 24, True)], []

        def button(key, text, x, y, w=120, h=44, on=None):
            buttons.append({"id": key, "label": text, "x": x, "y": y, "w": w, "h": h, "on": on})

        if self.panel["locked"] or self.panel["new_pin"]:
            wrong = self.t < self.panel["wrong_until"]
            prompt = "Choose a new PIN" if self.panel["new_pin"] else ("Not that one" if wrong else "Enter the PIN")
            labels.append((prompt, self.size[0] / 2 - 70, top + 96, 16, False))
            labels.append(("● " * len(self.panel["entry"]) + "○ " * (4 - len(self.panel["entry"])),
                           self.size[0] / 2 - 52, top + 130, 18, False))
            for key, x, y, w, h in self._pad(top + 180):
                button("pad:" + key, {"back": "←", "close": "×"}.get(key, key), x, y, w, h)
            return labels, buttons

        state = self.panel["state"]
        x0, x1, row = left + 36, left + 300, 58
        y = top + 78
        kid = state.get("audience") == "kid"
        if self.panel.get("page"):  # the second page: homework each day, and looking out for them
            button("page:0", "◂ Back", left + PANEL_W - 150, top + 18, w=114, h=40)
            if not kid and state.get("tempers"):
                # (a grown-up's computer: how the Fox is with them, where a child's has its homework hours)
                labels.append(("The Fox is", x0, y + 10, 15, False))
                bx = x1
                for which, name in state["tempers"]:
                    width = 34 + len(name) * 8
                    button(f"temper:{which}", name, bx, y, w=width, on=which == state.get("temper"))
                    bx += width + 8
                y += row
                labels.append(("Or just tell it: \"be less opinionated\", \"push back more\".", x0, y, 13, False))
                y += 30
            else:
                start = state.get("homework_start") or ""
                labels.append(("Homework time each day", x0, y + 10, 15, False))
                button("hw_start:-", "−", x1, y, w=48)
                labels.append((start or "none", x1 + 64, y + 9, 17, True))
                button("hw_start:+", "+", x1 + 158, y, w=48)
                button("hw_start:off", "Off", x1 + 222, y, w=70, on=not start)
                y += row
                length = int(state.get("homework_minutes") or 0)
                labels.append(("for", x0, y + 10, 15, False))
                button("hw_minutes:-", "−", x1, y, w=48)
                labels.append((f"{length} min" if length else "–", x1 + 64, y + 9, 17, True))
                button("hw_minutes:+", "+", x1 + 158, y, w=48)
                y += row
                labels.append(("Only Write, Learn, Files and the homework websites then.", x0, y, 13, False))
                y += 30
            labels.append(("Homework now", x0, y + 10, 15, False))
            homework = state.get("homework")
            button("homework", f"Stop homework ({homework}m)" if homework else "Start 30 minutes", x1, y, w=200, on=bool(homework))
            button("break", "Break now", x1 + 212, y, w=130)  # dinner time: the screen rests
            y += row
            limits = dict(state.get("site_minutes") or {})
            for site, label in (("youtube.com", "YouTube a day"), ("netflix.com", "Netflix a day")):
                minutes = int(limits.get(site, 0))
                labels.append((label, x0, y + 10, 15, False))
                button(f"site:{site}:-", "−", x1, y, w=48)
                labels.append((f"{minutes} min" if minutes else "any", x1 + 64, y + 9, 17, True))
                button(f"site:{site}:+", "+", x1 + 158, y, w=48)
                button(f"site:{site}:off", "No limit", x1 + 222, y, w=100, on=not minutes)
                y += row - 6
            y += 4
            if kid:
                labels.append(("Look out for unkind messages", x0, y + 10, 15, False))
                button("toggle:watch_social", "On" if state.get("watch_social") else "Off", x1, y, w=90, on=bool(state.get("watch_social")))
                labels.append(("on social sites, on this computer; it tells them", x0, y + 50, 13, False))
                labels.append(("what to do and puts it on the week's page for you.", x0, y + 68, 13, False))
                y += row + 44
            elif state.get("hands_apps"):
                # What the characters' hands may touch when they do something for you on the screen.
                labels.append(("Their hands may touch", x0, y + 10, 15, False))
                bx = x1
                for app_id, label in state["hands_apps"]:
                    button(f"hands:{app_id}", label, bx, y, w=100, on=app_id in (state.get("hands") or []))
                    bx += 108
                labels.append(("Never a password box, a sign-in or a payment; and it asks before", x0, y + 50, 13, False))
                labels.append(("anything that cannot be undone. Esc stops it at once.", x0, y + 68, 13, False))
                y += row + 44
            button("week", "This week's page", x0, y + 6, w=190)
            button("child:add", "Add a child", x0 + 202, y + 6, w=130)  # each has a world of their own here
            button("child:add_grownup", "Add a grown-up", x0 + 342, y + 6, w=158)  # ...with none of the children's limits
            if len(state.get("children") or []) > 1:
                button("child:switch", "Someone else", x0 + 510, y + 6, w=140)
            button("close", "Done", left + PANEL_W - 156, top + PANEL_H - 62, w=120, on=True)
            return labels, buttons
        button("page:1", "More ▸", left + PANEL_W - 150, top + 18, w=114, h=40)
        labels.append(("This computer is for", x0, y + 10, 15, False))
        button("audience:kid", "A child", x1, y, on=kid)
        button("audience:grownup", "A grown-up", x1 + 132, y, w=140, on=not kid)
        homework = state.get("homework")  # half an hour of homework time, now; or stop it
        button("homework", f"Stop homework ({homework}m)" if homework else "Homework: 30 min", x1 + 286, y, w=178,
               on=bool(homework))

        y += row
        bedtime = state.get("bedtime") or ""
        labels.append(("Bedtime", x0, y + 10, 15, False))
        button("bedtime:-", "−", x1, y, w=48)
        labels.append((bedtime or "none", x1 + 64, y + 9, 17, True))
        button("bedtime:+", "+", x1 + 158, y, w=48)
        button("bedtime:off", "Off", x1 + 222, y, w=70, on=not bedtime)

        y += row
        labels.append(("The clock is in", x0, y + 10, 15, False))
        button("zone:-", "◀", x1, y, w=48)
        labels.append((f"{state.get('place', 'Not set')}  {state.get('clock', '')}", x1 + 64, y + 9, 17, True))
        button("zone:+", "▶", x1 + 274, y, w=48)

        y += row
        minutes = int(state.get("daily_minutes") or 0)
        labels.append(("Screen time a day", x0, y + 10, 15, False))
        button("daily:-", "−", x1, y, w=48)
        labels.append((f"{minutes // 60}h {minutes % 60:02d}m" if minutes else "any", x1 + 60, y + 9, 17, True))
        button("daily:+", "+", x1 + 158, y, w=48)
        button("daily:off", "No limit", x1 + 222, y, w=100, on=not minutes)

        y += row
        labels.append(("Sounds", x0, y + 10, 15, False))
        button("toggle:sound", "Noises", x1, y, on=bool(state.get("sound")))
        button("toggle:read_aloud", "Read aloud", x1 + 132, y, w=140, on=bool(state.get("read_aloud")))
        button("week", "This week's page", x1 + 286, y, w=178)  # what they did, what they like, anything worth a talk

        y += row - 8
        labels.append(("AI and screen reading", x0, y + 10, 15, False))
        if kid:
            button("toggle:cloud_for_kids", "On" if state.get("cloud_for_kids") else "Off", x1, y,
                   w=90, on=bool(state.get("cloud_for_kids")))
        else:
            labels.append(("each character asks for itself", x1, y + 10, 13, False))

        y += row - 8
        chosen = state.get("web") == "list"
        labels.append(("Websites", x0, y + 10, 15, False))
        button("web:open", "Any", x1, y, w=90, on=not chosen)
        button("web:list", "Only chosen ones", x1 + 102, y, w=180, on=chosen)

        y += row - 4
        labels.append(("Who lives here", x0, y + 26, 15, False))
        for i, member in enumerate(state.get("cast", [])[:6]):
            button("cast:" + member["id"], member["name"], x1 + i * 78 - 6, y - 4, w=72, h=84, on=bool(member["on"]))

        # (A word on the day, in the room under "Who lives here": clear of the buttons along the bottom.)
        for i, line in enumerate(state.get("report", [])[:2]):
            labels.append((line if len(line) <= 38 else line[:37] + "…", x0, y + 50 + i * 16, 11, False))
        y += row + 34
        button("ai", "AI key" + (" \u2713" if state.get("ai") else ""), left + 36, top + PANEL_H - 62, w=110)  # what the characters think with
        button("wifi", "Wi-Fi", left + PANEL_W - 400, top + PANEL_H - 62, w=86)
        button("memory", "Memory", left + 158, top + PANEL_H - 62, w=104)   # what the characters remember, to look through and remove
        button("pin", "Change PIN" if state.get("pin_set") else "Set a PIN", left + PANEL_W - 300, top + PANEL_H - 62, w=130)
        button("close", "Done", left + PANEL_W - 156, top + PANEL_H - 62, w=120, on=True)
        return labels, buttons

    def press_panel(self, x, y):
        """A click on the settings card. Returns the id of the button pressed, if any."""
        _, buttons = self.panel_layout()
        hit = next((b for b in buttons if b["x"] <= x <= b["x"] + b["w"] and b["y"] <= y <= b["y"] + b["h"]), None)
        if hit is None:
            return None
        key, panel, state = hit["id"], self.panel, self.panel["state"]

        def change(name, value):
            self.signals.append({"name": "settings.change", "key": name, "value": value})
            # Show it at once; the daemon's answer follows. Quick presses then build on
            # each other instead of on what the card showed a moment ago.
            if name == "cast":
                for member in state.get("cast", []):
                    if member["id"] == value:
                        member["on"] = not member["on"]
            elif name == "pin":
                state["pin_set"] = bool(value)
            else:
                state[name] = value

        if key.startswith("pad:"):
            digit = key[4:]
            if digit == "close":
                if panel["new_pin"]:
                    panel.update(new_pin=False, entry="")
                else:
                    self.panel = None
                    self.signals.append({"name": "settings.close"})
            elif digit == "back":
                panel["entry"] = panel["entry"][:-1]
            elif len(panel["entry"]) < 4:
                panel["entry"] += digit
                if len(panel["entry"]) == 4:
                    if panel["new_pin"]:
                        change("pin", panel["entry"])
                        panel.update(new_pin=False, entry="")
                    else:
                        self.signals.append({"name": "settings.unlock", "pin": panel["entry"]})
        elif key.startswith("audience:"):
            change("audience", key.split(":")[1])
        elif key.startswith("bedtime:"):
            how = key.split(":")[1]
            if how == "off":
                change("bedtime", "")
            else:
                hours, _, mins = (state.get("bedtime") or "20:00").partition(":")
                now = int(hours) * 60 + int(mins or 0)
                if state.get("bedtime"):
                    now = (now + (STEP if how == "+" else -STEP)) % (24 * 60)
                change("bedtime", f"{now // 60:02d}:{now % 60:02d}")
        elif key.startswith("daily:"):
            how = key.split(":")[1]
            now = int(state.get("daily_minutes") or 0)
            if how == "off":
                change("daily_minutes", 0)
            elif not now:
                change("daily_minutes", 120)  # from "no limit", start at two hours
            else:
                change("daily_minutes", max(STEP, now + (STEP if how == "+" else -STEP)))
        elif key.startswith("zone:"):
            change("timezone_step", 1 if key.endswith("+") else -1)
        elif key.startswith("web:"):
            change("web", key.split(":")[1])
        elif key.startswith("toggle:"):
            name = key.split(":")[1]
            change(name, not state.get(name))
        elif key.startswith("temper:"):
            change("temper", key.split(":")[1])
        elif key.startswith("hands:"):
            app = key.split(":")[1]
            now = set(state.get("hands") or [])
            change("hands", sorted(now ^ {app}))
        elif key.startswith("cast:"):
            change("cast", key.split(":")[1])
        elif key == "pin":
            panel.update(new_pin=True, entry="")
        elif key.startswith("page:"):
            panel["page"] = int(key.split(":")[1])
        elif key.startswith("hw_start:"):
            how = key.split(":")[1]
            if how == "off":
                change("homework_start", "")
            else:
                hours, _, mins = (state.get("homework_start") or "16:00").partition(":")
                now = int(hours) * 60 + int(mins or 0)
                if state.get("homework_start"):
                    now = (now + (STEP if how == "+" else -STEP)) % (24 * 60)
                change("homework_start", f"{now // 60:02d}:{now % 60:02d}")
                if not state.get("homework_minutes"):
                    change("homework_minutes", 30)
        elif key.startswith("site:"):
            _, site, how = key.split(":")
            limits = dict(state.get("site_minutes") or {})
            now = int(limits.get(site, 0))
            limits[site] = 0 if how == "off" else (30 if not now else max(STEP, now + (STEP if how == "+" else -STEP)))
            change("site_minutes", {s: m for s, m in limits.items() if m})
        elif key.startswith("hw_minutes:"):
            now = int(state.get("homework_minutes") or 30)
            change("homework_minutes", min(180, max(STEP, now + (STEP if key.endswith("+") else -STEP))))
        elif key == "child:add_grownup":
            self.signals.append({"name": "child.add", "kind": "grownup"})
        elif key.startswith("child:"):
            self.signals.append({"name": "child." + key.split(":")[1]})
        elif key == "break":
            self.signals.append({"name": "break.start"})
        elif key == "week":
            self.signals.append({"name": "report.open"})
        elif key == "homework":  # start half an hour of it now, or stop it
            self.signals.append({"name": "homework.toggle", "minutes": 30})
        elif key == "ai":  # a terminal that asks for the key without showing it
            self.panel = None
            self.signals.append({"name": "ai.key"})
            self.signals.append({"name": "settings.close"})
        elif key == "memory":  # the page of what they remember, in the browser
            self.signals.append({"name": "memory.open"})   # (while the card is still unlocked)
            self.panel = None
            self.signals.append({"name": "settings.close"})
        elif key == "wifi":  # opens the network chooser, behind the grown-ups' PIN
            self.panel = None
            self.signals.append({"name": "wifi"})  # while the card is still unlocked
            self.signals.append({"name": "settings.close"})
        elif key == "close":
            self.panel = None
            self.signals.append({"name": "settings.close"})
        return key

    def pilot_at(self):
        """Where the character's cursor is this instant: (x, y), or None if nobody has dropped in."""
        p = self.pilot
        if not p:
            return None
        f = min(1.0, (self.t - p["t0"]) / p["dur"])
        f = f * f * (3 - 2 * f)
        return p["from"][0] + (p["to"][0] - p["from"][0]) * f, p["from"][1] + (p["to"][1] - p["from"][1]) * f

    def verdict_buttons(self):
        """[(answer, label, x, y, w, h)]: "Keep" and "Take it back", by the character's cursor."""
        if not self.verdict or self.t >= self.verdict["until"]:
            self.verdict = None
            return []
        x, y = self.pilot_at() or (self.size[0] / 2, self.size[1] / 2)
        x, y = min(max(x + 18, 8), self.size[0] - 250), min(max(y + 30, 8), self.size[1] - self.strip - 44)
        return [("keep", "Keep  \u21e5", x, y, 92, 32), ("undo", "Take it back  esc", x + 100, y, 142, 32)]

    def press_verdict(self, x, y):
        for answer, _label, bx, by, bw, bh in self.verdict_buttons():
            if bx <= x <= bx + bw and by <= y <= by + bh:
                self.signals.append({"name": "line." + answer})
                self.verdict = None
                return answer
        return None

    def snapshot_card(self):
        """The small card that shows a look was taken, while it is up: (x, y, w, h), bottom right."""
        if not self.snap or self.t >= self.snap["until"]:
            self.snap = None
            return None
        return self.size[0] - 292, self.size[1] - self.strip - 96, 276, 80

    def world_card(self):
        """The card that says which of their files a job changed: (x, y, w, h), bottom right
        (above the snapshot card, if that is up too). With the files' pages, a stack to flip through."""
        if not self.world or self.t >= self.world["until"]:
            self.world = None
            return None
        if self.world.get("pages"):
            y = self.size[1] - self.strip - 286 - (88 if self.snapshot_card() else 0)
            return self.size[0] - 436, y, 420, 270
        y = self.size[1] - self.strip - 92 - (88 if self.snapshot_card() else 0)
        return self.size[0] - 332, y, 316, 76

    def world_page(self):
        """The page of the stack on top, or None (none left to decide)."""
        pages = (self.world or {}).get("pages") or []
        at = (self.world or {}).get("at", 0)
        return pages[at] if 0 <= at < len(pages) and pages[at]["state"] is None else None

    def world_left(self):
        return [i for i, p in enumerate((self.world or {}).get("pages") or []) if p["state"] is None]

    def world_buttons(self):
        """[(answer, label, x, y, w, h)] on that card: "Put back" and "Keep", or once put back, "Undo".
        On a stack: "Put back" and "Keep" for the page on top, arrows to flip; once all are decided,
        "Undo" for what went back, and "Done"."""
        card = self.world_card()
        if not card:
            return []
        x, y, w, h = card
        if self.world.get("pages"):
            bottom = y + h - 38
            if self.world_page() is not None:
                buttons = [("toss", "Put back", x + w - 196, bottom, 92, 26), ("keep", "Keep", x + w - 96, bottom, 80, 26)]
                if len(self.world_left()) > 1:
                    buttons += [("prev", "‹", x + 16, bottom, 30, 26), ("next", "›", x + 52, bottom, 30, 26)]
                return buttons
            tossed = [p for p in self.world["pages"] if p["state"] == "tossed"]
            return ([("forward", "Undo", x + w - 176, bottom, 76, 26)] if tossed else []) + [("done", "Done", x + w - 92, bottom, 76, 26)]
        if self.world["back"]:
            return [("forward", "Undo", x + w - 82, y + h - 34, 68, 24)]
        buttons = [("keep", "Keep", x + w - 70, y + h - 34, 56, 24)]
        if self.world["can"]:
            buttons.insert(0, ("back", "Put back", x + w - 162, y + h - 34, 84, 24))
        return buttons

    def press_world(self, x, y):
        for answer, _label, bx, by, bw, bh in self.world_buttons():
            if bx <= x <= bx + bw and by <= y <= by + bh:
                if self.world.get("pages"):
                    self.press_page(answer)
                elif answer == "keep":
                    self.world = None
                else:
                    self.signals.append({"name": "world." + answer, "job": self.world["name"]})
                    self.world["until"] = self.t + (40 if answer == "back" else 0)
                return answer
        return None

    def press_page(self, answer):
        """A press on the stack: the page on top kept (it slides onto the kept pile) or put back (it drops
        to the floor, and that file is as it was); or the stack flipped; or, once all are decided, the
        tossed ones taken back up again."""
        world = self.world
        page, left = self.world_page(), self.world_left()
        world["until"] = self.t + 60
        if answer in ("keep", "toss") and page is not None:
            page.update(state="kept" if answer == "keep" else "tossed", since=self.t)
            self.signals.append({"name": "world." + answer, "job": world["name"], "path": page["path"], "how": page["how"]})
            rest = [i for i in left if i != world["at"]]
            world["at"] = next((i for i in rest if i > world["at"]), rest[0] if rest else -1)
            world["flipped"] = (page, answer, self.t)
            if not rest and not any(p["state"] == "tossed" for p in world["pages"]):
                world["until"] = self.t + 1.6   # (all kept: the stack goes once the last page has slid away)
        elif answer in ("prev", "next") and len(left) > 1:
            i = left.index(world["at"]) if world["at"] in left else 0
            world["at"] = left[(i + (1 if answer == "next" else -1)) % len(left)]
            world["flipped"] = None
        elif answer == "forward":
            tossed = [p for p in world["pages"] if p["state"] == "tossed"]
            self.signals.append({"name": "world.forward", "job": world["name"], "paths": [p["path"] for p in tossed]})
            for p in tossed:
                p.update(state="kept", since=self.t)
            world["until"] = self.t + 1.6
        elif answer == "done":
            self.world = None

    def press_snapshot(self, x, y) -> bool:
        """The cross on that card: "not that one". True if it was pressed."""
        card = self.snapshot_card()
        if not card or self.snap["state"] == "gone":
            return False
        cx, cy = card[0] + card[2] - 20, card[1] + 20
        if abs(x - cx) <= 16 and abs(y - cy) <= 16:
            self.signals.append({"name": "snapshot.undo", "id": self.snap["id"]})
            self.snap.update(state="gone", until=self.t + 2.5)
            return True
        return False

    def visitor(self):
        """Whoever is flying past just now, and where it is in its flight: (actor, x, y), or None."""
        visit = self.visit
        if not visit or self.t >= visit["until"] or visit["who"] not in self.actors:
            self.visit = None
            return None
        length, since = visit["until"] - visit["from"], self.t - visit["from"]
        width = self.size[0]
        perch = width - 230
        if since < 2.4:                      # in from the left, across the top
            x = -80 + (perch + 80) * (since / 2.4)
        elif since > length - 2.2:           # and off to the right
            x = perch + (width + 90 - perch) * ((since - (length - 2.2)) / 2.2)
        else:
            x = perch
        y = 190 + 14 * math.sin(self.t * 5)  # beating its wings
        return self.actors[visit["who"]], x, y

    def margin_folded(self) -> bool:
        """Is the note in the margin folded away to its little pencil tab? (It folds itself after a
        few seconds, so it never sits over what they are reading; a press opens it again.)"""
        return bool(self.margin) and self.t >= self.margin.get("open_until", self.margin["until"])

    def margin_tab(self):
        """The folded note's tab: (x, y, size), at the side of the note's place, or None."""
        placed = self.margin_note()
        if not placed or not self.margin_folded():
            return None
        x, y, width, _note = placed
        return x + width - MARGIN_TAB, y, MARGIN_TAB

    def margin_close(self):
        """The cross on the open note: (x, y, size), or None."""
        placed = self.margin_note()
        if not placed or self.margin_folded():
            return None
        x, y, width, _note = placed
        return x + width - 30, y + 8, 22

    def press_margin(self, x, y) -> bool:
        """A press on the note in the margin: its cross closes it for good (it is not brought back
        another day); anywhere else on it folds it to its tab; the tab opens it again. True if it was."""
        placed = self.margin_note()
        if not placed:
            return False
        tab, cross = self.margin_tab(), self.margin_close()
        if tab is not None:
            if tab[0] <= x <= tab[0] + tab[2] and tab[1] <= y <= tab[1] + tab[2]:
                self.margin["open_until"] = self.t + MARGIN_OPEN
                return True
            return False
        if cross is not None and cross[0] - 4 <= x <= cross[0] + cross[2] + 4 and cross[1] - 4 <= y <= cross[1] + cross[2] + 4:
            if self.margin.get("id") is not None:
                self.signals.append({"name": "margin.closed", "id": self.margin["id"]})
            self.margin = None
            return True
        box = self.margin_box()
        if box and box[0] <= x <= box[0] + box[2] and box[1] <= y <= box[1] + box[3]:
            self.margin["open_until"] = self.t
            return True
        return False

    def margin_box(self):
        """Where the open note is drawn: (x, y, w, h) (its height as the drawing found it), or None."""
        placed = self.margin_note()
        if not placed or self.margin_folded():
            return None
        x, y, width, note = placed
        return x, y, width, note.get("high", 120)

    def margin_note(self):
        """The note in the margin, while it is up and its window is still there: (x, y, width, note)."""
        note = self.margin
        if not note or self.t >= note["until"]:
            self.margin = None
            return None
        win = next((w for w in self.windows if int(w["id"]) == note["window"]), None)
        if win is None:
            return None
        width = 290
        # In the margin if the screen has one beside the window; else tucked inside its top corner.
        if win["x"] + win["w"] + width + 14 <= self.size[0]:
            x = win["x"] + win["w"] + 10
        elif win["x"] - width - 14 >= 0:
            x = win["x"] - width - 10
        else:
            x = win["x"] + win["w"] - width - 26
        return x, win["y"] + win.get("bar", 0) + 96, width, note

    def close_buttons(self):
        """[(window id, x, y, size)]: one on each title bar the compositor draws, unless
        another window is lying over that spot. Windows arrive bottom-most first."""
        buttons = []
        for i, w in enumerate(self.windows):
            if w.get("bar", 0) < CLOSE - 2:
                continue
            x, y = w["x"] + w["w"] - CLOSE - 4, w["y"] + max(0, (w["bar"] - CLOSE) // 2) + 1
            cx, cy = x + CLOSE / 2, y + CLOSE / 2
            covered = any(o["x"] <= cx <= o["x"] + o["w"] and o["y"] <= cy <= o["y"] + o["h"]
                          for o in self.windows[i + 1:])
            if not covered:
                buttons.append((w["id"], x, y, CLOSE))
        return buttons

    def night_buttons(self):
        """[(label, x, y, w, h)] on the night screen: a small grown-up button, or a number pad."""
        if not self.night or not self.night["pin"]:
            return []
        width, height = self.size
        if not self.night["pad"]:
            return [("grown-up", width - 150, height - 70, 130, 44)]
        size, gap = 64, 10
        left, top = width / 2 - (3 * size + 2 * gap) / 2, height / 2 - 40
        keys = [str(n) for n in range(1, 10)] + ["back", "0", "close"]
        return [(key, left + (i % 3) * (size + gap), top + (i // 3) * (size + gap), size, size)
                for i, key in enumerate(keys)]

    def press_night(self, x, y):
        for label, bx, by, bw, bh in self.night_buttons():
            if bx <= x <= bx + bw and by <= y <= by + bh:
                night = self.night
                if label == "grown-up":
                    night["pad"] = True
                elif label == "close":
                    night.update(pad=False, entry="")
                elif label == "back":
                    night["entry"] = night["entry"][:-1]
                elif len(night["entry"]) < 4:
                    night["entry"] += label
                    if len(night["entry"]) == 4:
                        self.signals.append({"name": "unlock", "pin": night["entry"]})
                return label
        return None

    def ui_at(self, x, y):
        """The desktop control under a point: ("launch", app id), ("close", window id),
        ("settings", None), ("talk", who) or None."""
        if self.night or self.offstage:
            return None  # the desktop is asleep, or a film has the screen
        button = self.talk_button()
        if button and button[1] <= x <= button[1] + button[3] and button[2] <= y <= button[2] + button[3]:
            return ("talk", button[0])
        thread = self.yarn_at(x, y)
        if thread is not None:
            return ("thread", thread["id"])
        paper = self.gift_box()
        if paper and paper[0] - 6 <= x <= paper[0] + paper[2] + 6 and paper[1] - 6 <= y <= paper[1] + paper[3] + 6:
            return ("gift", None)
        hearth = self.hearth_box()
        if hearth and hearth[0] - 4 <= x <= hearth[0] + hearth[2] + 4 and hearth[1] - 4 <= y <= hearth[1] + hearth[3] + 4:
            return ("hearth", None)
        goal = self.goal_button()
        if goal and goal[0] <= x <= goal[0] + goal[2] and goal[1] <= y <= goal[1] + goal[3]:
            return ("goal", None)
        for app, tx, ty, size in self.dock_tiles():
            if tx <= x <= tx + size and ty <= y <= ty + size:
                if app["id"] in ("settings", "power", "treat", "ball", "record", "note", "drawer"):
                    return (app["id"], None)
                return ("launch", app["id"])
        for window_id, bx, by, size in self.close_buttons():
            if bx - 3 <= x <= bx + size + 3 and by - 3 <= y <= by + size + 3:
                return ("close", window_id)
        return None

    def press_ui(self, hit):
        kind, target = hit
        if kind == "talk":
            self.typing = target  # the shell opens a box to type in
            self.signals.append({"name": "user.typing", "who": target})   # (so whoever it is can get ready to answer)
            return
        if kind == "goal":
            self.prompt = None
            self.typing = GOAL    # the same box, over the goal panel
            return
        if kind == "record":
            self.signals.append({"name": "record.toggle"})
            return
        if kind == "hearth":   # the page in front, into the fire: forgotten (the daemon finds which, and burns it)
            if not self.burning:
                self.signals.append({"name": "hearth.pressed"})
            return
        if kind == "gift":     # what it brought: opened (the daemon opens the page at its words)
            self.signals.append({"name": "gift.open"})
            self.gift = None
            return
        if kind == "thread":   # a ball of yarn: it unrolls (the daemon opens the thread's page)
            self.signals.append({"name": "thread.open", "id": target})
            return
        if kind == "note":
            self.prompt = None
            self.typing = NOTE    # the same box again, by the record button
            return
        tile = kind if kind != "launch" else target
        if self.focus is not None and kind not in ("close", "talk") and tile not in self.focus:
            self.signals.append({"name": "homework.pressed", "app": tile})
            return  # switched off until homework is done
        if kind != "close":
            # The picture just pressed shows its name for a moment (and says it, with read
            # aloud on): how a child who cannot read yet learns which is which.
            tile = kind if kind != "launch" else target
            self.named = (tile, self.t + 1.8)
            label = next((app.get("label") for app, *_ in self.dock_tiles() if app["id"] == tile), None)
            if label and self.speaker is not None and getattr(self.speaker, "read_aloud", False):
                self.speaker.say(label)
        if kind == "treat":  # toss one out onto the desktop, a few at most at a time
            if sum(1 for p in self.props.values() if p.kind == "treat") < 3:
                self.drop("treat", self.size[0] * (0.3 + 0.4 * ((self.t * 0.37) % 1)))
            return
        if kind == "ball":  # there is one ball; pressing again throws it in afresh
            for prop_id in [i for i, p in self.props.items() if p.kind == "ball"]:
                del self.props[prop_id]
            ball = self.props[self.drop("ball", self.size[0] * (0.35 + 0.3 * ((self.t * 0.53) % 1)))]
            ball.vx = 260.0 if ball.x < self.size[0] / 2 else -260.0
            return
        if kind == "drawer":  # what the Fox swept away comes back out, all of it
            self.signals.append({"name": "drawer.open"})
            self.mood["drawer"] = 0
            return
        if kind == "power":  # ask first: a child will press everything
            self.ask("power.off", "Turn the computer off?", yes="Turn off", no="Not yet")
            return
        self.signals.append({"name": "launch", "app": target} if kind == "launch"
                            else {"name": "settings.open"} if kind == "settings"
                            else {"name": "close_window", "window": target})

    def actor(self, who):
        """The named character, joining the cast if this is the first we hear of it."""
        if who is None:  # commands that name nobody go to whoever arrived first
            if not self.actors:
                raise ValueError("nobody is on screen yet")
            who = next(iter(self.actors))
        if who not in self.actors:
            actor = self.make_actor()
            actor.floor, actor.left = self.floor, self.ground_left
            actor.resize(*self.size)
            actor.set_windows(self.windows)
            actor.x = -80 - ENTRANCE_GAP * len(self.actors)
            self.actors[who] = actor
        return self.actors[who]

    def apply(self, cmd, done, result):
        """Runs on the GTK thread. Sets `done` when the command has finished."""
        kind = cmd.get("cmd")
        try:
            handled = self.apply_together(cmd, done, result)
            if handled == "later":
                return   # (it answers when it knows: where the pointer is, whether it got there)
            if handled:
                done.set()
                return
            if kind == "panel":  # open the settings, or show them again after a change
                self.panel = {"locked": bool(cmd.get("locked")), "state": cmd.get("state") or {},
                              "page": (self.panel or {}).get("page", 0),
                              "entry": "", "new_pin": False, "wrong_until": 0.0}
            elif kind == "panel_wrong" and self.panel:
                self.panel.update(entry="", wrong_until=self.t + 1.2)
            elif kind == "panel_close":
                self.panel = None
            elif kind == "cast":  # who is meant to be on stage: anyone else leaves
                for who in [w for w in self.actors if w not in cmd["who"]]:
                    del self.actors[who]
            elif kind == "choose":  # ask which of several, and answer whoever asked when one is pressed
                if self.asking and self.asking.get("done"):
                    self.asking["done"].set()  # an earlier asker has given up waiting
                self.asking = {"about": "choose", "text": str(cmd["text"]), "done": done, "result": result,
                               "pad": bool(cmd.get("pad")), "entry": "",
                               "options": [(str(k), str(label)) for k, label in cmd.get("options") or []][:5]}
                return
            elif kind == "on_window":  # who else is standing on that window
                result["names"] = [name for name, a in self.actors.items()
                                   if a.on == int(cmd["window"]) and name != cmd.get("who")]
            elif kind == "question":  # the daemon has something to ask: yes sends `about` back as a signal
                if not (self.blocking or self.night or self.panel):   # (a light one still up gives way to the new)
                    self.ask(str(cmd["about"]), str(cmd["text"]), yes=str(cmd.get("yes", "Yes")), no=str(cmd.get("no", "No")),
                             small=bool(cmd.get("small")), who=cmd.get("who"), seconds=float(cmd.get("seconds") or 45.0))
                    if self.asking and cmd.get("no_about"):
                        self.asking["no_about"] = str(cmd["no_about"])
                result["asked"] = bool(self.asking and self.asking["about"] == cmd["about"])
            elif kind == "time_left":  # how much of today's screen time is left, or None
                self.status.update(left=cmd.get("minutes"), left_of=cmd.get("of"))
            elif kind == "focus":  # homework time begins (a list of dock ids) or ends (None)
                self.focus = None if cmd.get("allowed") is None else set(cmd["allowed"])
            elif kind == "takein":   # a page has come in front of them: its words fly into the character, then what it made of it
                who = str(cmd.get("who"))
                if cmd.get("on", True) is False:
                    self.takein.pop(who, None)
                else:
                    win = next((w for w in self.windows if int(w["id"]) == int(cmd.get("window") or -1)), None)
                    start = cmd.get("from") or ((win["x"] + 60, win["y"] + min(190, win["h"] * 0.3)) if win else None)
                    if start is None:
                        actor = self.actors.get(who)
                        start = (actor.x + 160, actor.y - 260) if actor else (self.size[0] / 2, self.size[1] / 3)
                    old = self.takein.get(who)
                    if cmd.get("words") is None and old is not None:   # (what it made of it, once it knows)
                        landed = old["t0"] + (0 if old["private"] else len(old["words"]) * 0.13 + 0.85)   # (its last word in)
                        chip_at = max(self.t, min(landed, self.t + 1.2))
                        old.update(chip=str(cmd.get("chip") or "")[:60], kind=str(cmd.get("kind") or "plain"),
                                   chip_at=chip_at, until=chip_at + float(cmd.get("seconds", 3.5)))
                    else:
                        words = [str(w)[:24] for w in (cmd.get("words") or [])][:9]
                        self.takein[who] = {"words": words, "from": (float(start[0]), float(start[1])), "t0": self.t,
                                            "chip": str(cmd.get("chip") or "")[:60], "kind": str(cmd.get("kind") or "plain"),
                                            "private": bool(cmd.get("private")),
                                            "chip_at": (self.t + min(1.2, len(words) * 0.13 + 0.85)) if cmd.get("chip") else None,
                                            "until": self.t + float(cmd.get("seconds", 6))}
            elif kind == "look":   # its eyes on a spot of the screen for a while (a page coming in), or back to its own business
                actor = self.actors.get(str(cmd.get("who")))
                if actor is not None:
                    at = cmd.get("at")
                    actor.look_at = None if not at else (float(at[0]), float(at[1]), self.t + float(cmd.get("seconds", 3)))
            elif kind == "gaze_dot":   # calibrating their eyes: look here
                at = cmd.get("at")
                self.gaze_dot = (float(at[0]), float(at[1]), self.t) if isinstance(at, (list, tuple)) and len(at) == 2 else None
            elif kind == "gaze_seen":
                at = cmd.get("at")
                self.gaze_seen = (float(at[0]), float(at[1]), self.t) if isinstance(at, (list, tuple)) and len(at) == 2 else None
            elif kind == "gaze_live":
                self.gaze_live = bool(cmd.get("on"))
                if not self.gaze_live:
                    self.gaze_dot = self.gaze_seen = None
            elif kind == "margin":   # a note beside a window: what was said about this page on another day
                self.margin = {"window": int(cmd["window"]), "text": str(cmd["text"])[:420], "when": str(cmd.get("when", "")),
                               "id": cmd.get("id"), "open_until": self.t + min(MARGIN_OPEN, float(cmd.get("seconds", 20))),
                               "until": self.t + MARGIN_KEPT}
            elif kind == "pilot":   # a character's own cursor: it appears (from its body), travels, types, and goes
                if not cmd.get("on", True):
                    self.pilot = None
                else:
                    actor = self.actors.get(str(cmd.get("who")))
                    now = self.pilot_at() or ((actor.x, actor.y - 60) if actor else (self.size[0] / 2, self.size[1] / 2))
                    to = cmd.get("to") or now
                    self.pilot = {"who": str(cmd.get("who")), "from": tuple(now), "to": (float(to[0]), float(to[1])), "t0": self.t,
                                  "dur": max(0.05, float(cmd.get("seconds", 0.6))), "typing": bool(cmd.get("typing")),
                                  "name": str(cmd.get("name") or cmd.get("who") or ""), "job": bool(cmd.get("job")),
                                  "holding": str(cmd.get("holding") or "")[:120] or None, "ring": bool(cmd.get("ring")),
                                  # (on its own seat: the compositor draws its arrow, the real second pointer; here, only its name)
                                  "seat": bool(cmd.get("seat"))}
            elif kind == "verdict":   # what was just written: keep it, or take it back
                self.verdict = None if not cmd.get("on", True) else {"until": self.t + float(cmd.get("seconds", 12))}
            elif kind == "tape":   # its tail, a tape to scrub: {"who", "labels", "at", "floor"}; {"at", "settle"}; {"on": False}
                if not cmd.get("on", True):
                    self.tape = None
                elif cmd.get("settle"):   # (where the desk has got to, a step at a time)
                    if self.tape:
                        self.tape["desk"] = int(cmd.get("at", 0))
                elif cmd.get("labels"):
                    at = int(cmd.get("at", len(cmd["labels"]) - 1))
                    self.tape = {"who": str(cmd.get("who") or "fox"), "labels": [str(v)[:60] for v in cmd["labels"]][:60],
                                 "at": at, "desk": at, "floor": int(cmd.get("floor", 0)), "since": self.t, "held": None}
            elif kind == "scrub" and self.tape:   # (for tests: a press on its tail, pulled `dx` along, and let go unless `hold`)
                if cmd.get("release"):
                    self.scrub_end()
                else:
                    x, y = float(cmd["x"]), float(cmd["y"])
                    if self.scrub_begin(x, y):
                        for k in range(1, 11):
                            self.scrub_move(x + float(cmd.get("dx", 0)) * k / 10, y + float(cmd.get("dy", 0)) * k / 10)
                        if not cmd.get("hold"):
                            self.scrub_end()
                result["frame"] = self.tape["at"]
            elif kind == "hearth":   # the fireplace on the floor: {"on"}
                self.hearth = bool(cmd.get("on", True))
                box = self.hearth_box()
                result["hearth"] = [round(box[0] + box[2] / 2), round(box[1] + box[3] / 2)] if box else None
            elif kind == "burn":     # a page tossed in: {"x", "y" (where it lifts off), "title"}
                if self.hearth_box() is not None:
                    self.burning = {"x": float(cmd.get("x", self.size[0] / 2)), "y": float(cmd.get("y", self.size[1] / 2)),
                                    "title": str(cmd.get("title") or "")[:80], "since": self.t}
                result["burning"] = self.burning is not None
                box = self.hearth_box()
                result["hearth"] = [round(box[0] + box[2] / 2), round(box[1] + box[3] / 2)] if box else None
            elif kind == "gift":   # the Fox drops something at their feet: {"x", "title"}; on: false takes it away
                if cmd.get("on") is False:
                    self.gift = None
                else:
                    self.gift = {"x": max(self.ground_left + 40, min(float(cmd.get("x", self.size[0] / 2)), self.size[0] - 60)),
                                 "title": str(cmd.get("title") or "")[:80], "since": self.t,
                                 "until": self.t + float(cmd.get("seconds", 6 * 3600))}
                box = self.gift_box()
                result["gift"] = [round(box[0] + box[2] / 2), round(box[1] + box[3] / 2)] if box else None
            elif kind == "threads":   # the balls of yarn on the desk: [{"id", "name", "count"}], and which are new
                new = set(cmd.get("new") or [])
                was = {t["id"]: t.get("since", -9) for t in self.threads}
                self.threads = [{"id": str(t["id"]), "name": str(t.get("name", ""))[:40], "count": int(t.get("count", 0)),
                                 "since": self.t if t["id"] in new else was.get(t["id"], -9)}
                                for t in (cmd.get("threads") or [])][:3]
                result["threads"] = [[t["id"], round(x), round(y)] for t, x, y, _r in self.yarn()]
            elif kind == "changed_files":   # files a job changed (or put back): a card, a while
                if cmd.get("on") is False:
                    self.world = None
                else:
                    pages = [{"path": str(p.get("path") or ""), "file": str(p.get("file") or "")[:60], "how": str(p.get("how") or "changed"),
                              "marks": [[[str(h), str(t)[:400]] for h, t in hunk][:40] for hunk in (p.get("marks") or [])][:4],
                              "state": None, "since": self.t} for p in (cmd.get("pages") or [])][:12]
                    self.world = {"name": str(cmd.get("name") or ""), "text": str(cmd.get("text") or "")[:90],
                                  "files": [str(f) for f in cmd.get("files") or []][:12], "can": bool(cmd.get("can", True)),
                                  "back": bool(cmd.get("back")), "until": self.t + float(cmd.get("seconds", 40 if not pages else 90)),
                                  "pages": pages if cmd.get("can", True) else [], "at": 0, "flipped": None}
                result["world"] = self.world_card() is not None
            elif kind == "snapshot":   # a character has just looked at the screen: say so, and show what it saw
                grace = float(cmd.get("grace", 5))
                self.snap = {"id": str(cmd["id"]), "thumb": str(cmd.get("thumb") or ""), "by": str(cmd.get("by") or ""),
                             "taken": self.t, "send_at": self.t + grace, "until": self.t + grace + 9, "state": "taken"}
                if self.speaker is not None:
                    self.speaker.sound("notice")
            elif kind == "snapshot_state":   # "sent" (it has been looked at), or "gone" (thrown away)
                if self.snap and self.snap["id"] == str(cmd.get("id")):
                    self.snap["state"] = str(cmd.get("state"))
                    self.snap["until"] = self.t + (2.5 if cmd.get("state") == "gone" else 8)
            elif kind == "visit":   # sent away, it flies past to look in on them, and is gone again
                self.visit = {"who": str(cmd["who"]), "from": self.t, "until": self.t + float(cmd.get("seconds", 12))}
            elif kind == "recording":   # the daemon says whether there is a recorder, and whether it is running
                was = self.recorder["since"]
                self.recorder = {"available": bool(cmd.get("available")), "notes": int(cmd.get("notes", 0)),
                                 "since": (was if was is not None else self.t) if cmd.get("on") else None}
            elif kind == "goal":   # what the dock's goal panel shows
                self.goal = {"text": str(cmd.get("text") or "")[:120], "inferred": str(cmd.get("inferred") or "")[:120]}
            elif kind == "audience":
                self.kid = bool(cmd.get("kid"))
                self._lay_floor()
            elif kind == "curtain":
                self.curtain = bool(cmd.get("on"))
            elif kind == "starting":  # an app was pressed (seconds > 0) or its window is up (0)
                self.starting[cmd.get("app")] = self.t + float(cmd.get("seconds", 0))
            elif kind == "mood":   # the room's mood: {"warm", "deep", "dust", "drawer"}, any of them
                if "warm" in cmd:
                    self.mood["warm"] = max(0.0, min(1.0, float(cmd["warm"] or 0)))
                if "deep" in cmd:
                    self.mood["deep"] = int(cmd["deep"]) if cmd["deep"] is not None else None
                if "clear" in cmd:
                    self.mood["clear"] = [int(i) for i in cmd["clear"] or []]
                if "dust" in cmd:
                    self.mood["dust"] = {int(k): max(0.0, min(1.0, float(v))) for k, v in (cmd["dust"] or {}).items()}
                if "drawer" in cmd:
                    self.mood["drawer"] = max(0, int(cmd["drawer"] or 0))
                if cmd.get("now"):   # (a test, or waking to it: no easing)
                    self.mood_shown["warm"] = self.mood["warm"]
                result["mood"] = dict(self.mood, shown=dict(self.mood_shown))
            elif kind == "fire":   # how well the little fire burns (shell/hearth.py): embers, to see it tended
                if "fuel" in cmd:   # (without it: only how it burns)
                    self.fuel = max(EMBERS, min(1.0, float(cmd["fuel"])))
                if cmd.get("bed"):   # asleep across the room: to the fire to sleep, now
                    box = self.hearth_box()
                    result["bed"] = bool(box) and self.tending is None and self._bed_step(box, force=True)
                result["fuel"] = self.fuel
            elif kind == "dreams":   # what the Fox may dream of, asleep (chard/dreams.py)
                self.dream_of(cmd.get("words"), now=bool(cmd.get("now")))
                result["words"] = list(self.dream_words)
            elif kind == "drift":   # a petal or a leaf down the sky now (shell/season.py); `look`: only where it is
                if not cmd.get("look"):
                    self.let_fall(cmd.get("kind"), cmd.get("x"), force=True)
                d = self.drift
                result["drift"] = d is not None and {"kind": d["kind"], "at": [round(v) for v in self.drift_at()],
                                                     "landed": d["landed"] is not None, "looked": d["looked"]}
            elif kind == "fireflies":   # a summer's dusk, now
                result["fireflies"] = self.light_fireflies(force=True)
            elif kind == "gaze":   # the Fox sits and looks up at the moon, now (shell/meteor.py)
                result["gaze"] = self._moon_step(force=True)
            elif kind == "sunrise":   # the Fox up to watch the sun rise, now (shell/meteor.py)
                result["sunrise"] = self.up_for_sunrise(force=True)
            elif kind == "meteor":   # a shooting star now (to see one without waiting up for it)
                result["meteor"] = self.shoot_star(force=True) and {"from": [round(v) for v in self.meteor["from"]],
                                                                     "to": [round(v) for v in self.meteor["to"]],
                                                                     "seen": list(self.meteor["seen"])}
            elif kind == "timezone":  # tell the time where the household says it is
                zone = str(cmd.get("zone") or "")
                if zone:
                    os.environ["TZ"] = zone
                else:
                    os.environ.pop("TZ", None)
                time.tzset()
            elif kind == "sound_settings":  # on/off, and blips or read-aloud
                if self.speaker is not None:
                    if cmd.get("on") == "toggle":
                        self.speaker.enabled = not self.speaker.enabled
                    elif "on" in cmd:
                        self.speaker.enabled = bool(cmd["on"])
                    if "read_aloud" in cmd:
                        self.speaker.read_aloud = bool(cmd["read_aloud"])
                    result.update(on=self.speaker.enabled, read_aloud=self.speaker.read_aloud)
            elif kind == "night":
                was = self.night if self.night and self.night["reason"] == cmd.get("reason") else None
                self.night = {"reason": str(cmd.get("reason", "bedtime")), "pin": bool(cmd.get("pin")),
                              "entry": "", "pad": False, "wrong_until": 0.0, "text": str(cmd.get("text") or "")[:120]}
                if was:   # (the same night, a new line: what it is reading now)
                    self.night.update(entry=was["entry"], pad=was["pad"])
            elif kind == "day":
                self.night = None
            elif kind == "wrong_pin" and self.night:
                self.night.update(entry="", wrong_until=self.t + 1.2)
            elif kind == "dock":
                self.dock = [{"id": str(a["id"]), "label": str(a.get("label", a["id"])),
                              "icon": str(a.get("icon", "app"))} for a in cmd["apps"]]
                self._lay_floor()
            elif kind == "drop":
                result["prop"] = self.drop(cmd.get("kind", "treat"), cmd.get("x"))
            elif kind == "take":
                result["taken"] = self.props.pop(int(cmd["prop"]), None) is not None
            elif kind == "nudge":  # a character noses the ball along
                result["nudged"] = self.nudge(int(cmd["prop"]), self.actors.get(cmd.get("who")))
            elif kind == "ask":  # a character wants an answer typed in
                self.typing, self.prompt = cmd.get("who"), str(cmd.get("prompt", ""))
            elif kind == "offer_talk":  # what a click on a character does, for tests and tools
                self.offer_talk(cmd["who"])
                result["button"] = self.talk_button()   # (who, x, y, size): where to press to talk
            elif kind == "talk":  # the box to say something to that character, opened as a press on its button would
                if cmd.get("toggle") and self.typing == str(cmd.get("who")):
                    self.typing_off(str(cmd.get("who")))   # (the same key again: the box goes)
                elif str(cmd.get("who")) in self.actors and not (self.blocking or self.night or self.panel):
                    self.press_ui(("talk", str(cmd["who"])))
                result["typing"] = self.typing
            elif kind == "typing_off":  # as if the user had pressed Escape in the box
                self.typing_off(str(cmd.get("who")))
            elif kind == "drafting":  # as if the user were typing it to that character, not sent yet
                self.drafting(cmd["who"], cmd.get("text", ""))
            elif kind == "said":  # as if the user had typed it to that character
                self.say_to(cmd["who"], cmd["text"])
            elif kind == "press" and self.press_verdict(float(cmd["x"]), float(cmd["y"])):
                result["hit"] = "verdict"
            elif kind == "press" and self.press_world(float(cmd["x"]), float(cmd["y"])):
                result["hit"] = "world"
            elif kind == "press" and not (self.blocking or self.panel or self.night) and self.press_together(float(cmd["x"]), float(cmd["y"])):
                result["hit"] = "together"
            elif kind == "press" and self.press_snapshot(float(cmd["x"]), float(cmd["y"])):
                result["hit"] = "snapshot"
            elif kind == "press" and self.typing:
                result["hit"] = self.press_talk(float(cmd["x"]), float(cmd["y"]))
            elif kind == "press" and self.asking and (self.blocking or self.on_card(float(cmd["x"]), float(cmd["y"]))):
                result["hit"] = self.press_question(float(cmd["x"]), float(cmd["y"]))
            elif kind == "press" and self.panel:
                result["hit"] = self.press_panel(float(cmd["x"]), float(cmd["y"]))
            elif kind == "press" and self.night:
                result["hit"] = self.press_night(float(cmd["x"]), float(cmd["y"]))
            elif kind == "press":  # a click on the desktop itself, for tests and tools
                hit = self.ui_at(float(cmd["x"]), float(cmd["y"]))
                result["hit"] = list(hit) if hit else None
                if hit:
                    self.press_ui(hit)
            elif kind == "scene":  # who and what is on stage, for tests and tools
                result.update(pilot=None if not self.pilot else {"who": self.pilot["who"], "typing": self.pilot["typing"],
                                                                 "at": [round(v) for v in self.pilot_at()]},
                              verdict=[[b[0], round(b[2] + b[4] / 2), round(b[3] + b[5] / 2)] for b in self.verdict_buttons()],
                              yarn=[[t["id"], round(x), round(y)] for t, x, y, _r in self.yarn()],
                              gift=(lambda b: [round(b[0] + b[2] / 2), round(b[1] + b[3] / 2)] if b else None)(self.gift_box()),
                              hearth=(lambda b: [round(b[0] + b[2] / 2), round(b[1] + b[3] / 2)] if b else None)(self.hearth_box()),
                              burning=self.burning is not None,
                              tape=None if not self.tape else {
                                  "at": self.tape["at"], "desk": self.tape["desk"], "floor": self.tape["floor"],
                                  "frames": len(self.tape["labels"]), "held": bool(self.tape["held"]), "notch": TAPE_NOTCH,
                                  "tail": (lambda b: [round(b[0] + b[2] / 2), round(b[1] + b[3] * 0.7)] if b else None)(self.tail_box())},
                              marks={k: [m["kind"], [round(v) for v in m["rect"]], m["label"]] for k, m in getattr(self, "marks", {}).items()
                                     if m["until"] > self.t},
                              changed_files=None if not self.world_card() else {
                                  "text": self.world["text"], "back": self.world["back"],
                                  "buttons": [[b[0], round(b[2] + b[4] / 2), round(b[3] + b[5] / 2)] for b in self.world_buttons()],
                                  "pages": [[p["file"], p["state"]] for p in self.world.get("pages") or []],
                                  "on_top": (self.world_page() or {}).get("file")},
                              snapshot=None if not self.snapshot_card() else {"id": self.snap["id"], "state": self.snap["state"], "cross": [
                    round(self.snapshot_card()[0] + self.snapshot_card()[2] - 20), round(self.snapshot_card()[1] + 20)]},
                              visiting=self.visit["who"] if self.visitor() else None,
                              recording={"available": self.recorder["available"], "on": self.recorder["since"] is not None,
                                         "notes": self.recorder["notes"]},
                              goal=dict(self.goal, button=None if not self.goal_button() else [
                    round(self.goal_button()[0] + self.goal_button()[2] / 2), round(self.goal_button()[1] + self.goal_button()[3] / 2)]),
                              gaze={"live": self.gaze_live, "dot": [round(v) for v in self.gaze_dot[:2]] if self.gaze_dot else None,
                                    "seen": [round(v) for v in self.gaze_seen[:2]] if self.gaze_seen else None},
                              margin=None if not self.margin_note() else dict({k: self.margin[k] for k in ("window", "text", "when")},
                                                                               folded=self.margin_folded()),
                              takein={who: {k: item[k] for k in ("words", "chip", "kind", "private")} for who, item in self.takein.items()},
                              looking={who: [round(v) for v in a.look_at[:2]] for who, a in self.actors.items() if getattr(a, "look_at", None)},
                              hidden=self.hidden, props=sorted(self.props), focus=None if self.focus is None else sorted(self.focus),
                              time_left=self.status.get("left"),
                              balls=[[i, round(p.x), round(p.y), p.kicks] for i, p in self.props.items() if p.kind == "ball"], cast=list(self.actors),
                              night=dict(self.night) if self.night else None,
                              typing=self.typing, prompt=self.prompt,
                              phrases=[[b[0], round(b[1] + b[3] / 2), round(b[2] + b[4] / 2)]
                                       for b in self.phrase_buttons()],
                              talk=None if not self.talk_button() else [self.talk_button()[0]] + [
                                  round(v + self.talk_button()[3] / 2) for v in self.talk_button()[1:3]],
                              asking=None if not self.asking else dict(
                                  {k: v for k, v in self.asking.items() if k not in ("done", "result")}, buttons=[[b[0], round(b[2] + b[4] / 2), round(b[3] + b[5] / 2)]
                                                        for b in self.question_buttons()]),
                              panel=None if not self.panel else {
                                  "locked": self.panel["locked"], "new_pin": self.panel["new_pin"],
                                  "state": self.panel["state"],
                                  "buttons": [[b["id"], round(b["x"] + b["w"] / 2), round(b["y"] + b["h"] / 2), b["on"]]
                                              for b in self.panel_layout()[1]]},
                              night_buttons=[[b[0], round(b[1] + b[3] / 2), round(b[2] + b[4] / 2)]
                                             for b in self.night_buttons()],
                              dock=[[a["id"], round(x + size / 2), round(y + size / 2)]
                                    for a, x, y, size in self.dock_tiles()],
                              close=[[w, round(x + size / 2), round(y + size / 2)]
                                     for w, x, y, size in self.close_buttons()])
            elif kind == "signal":
                self.signals.append({k: v for k, v in cmd.items() if k not in ("cmd", "who")})
            elif kind == "shoo":
                minutes = float(cmd.get("minutes", 60))
                self.hidden_until = self.t + minutes * 60
                self.signals.append({"name": "shoo", "minutes": minutes})
            elif kind == "back":
                self.hidden_until = 0.0
                self.signals.append({"name": "back"})
            elif kind == "world":
                self.windows = cmd["windows"]
                result["signals"], self.signals = self.signals, []
                result["events"] = []
                for who, actor in self.actors.items():
                    actor.set_windows(self.windows)
                    result["events"] += [dict(e if isinstance(e, dict) else {"name": e}, who=who)
                                         for e in actor.drain_events()]
            elif kind == "leave":
                self.actors.pop(cmd["who"], None)
            elif kind == "approach":
                peer = self.actors.get(cmd["peer"])
                if peer is None:
                    raise ValueError(f"nobody called {cmd['peer']!r} is here")
                self.actor(cmd.get("who")).approach(peer, cmd.get("gap", 80), done)
                return
            else:
                actor = self.actor(cmd.get("who"))
                if kind == "state":   # (how deep it is, and whether its eyes are on something: for the desktop tests)
                    result.update(behind=round(self.hidden_share(actor), 2), looking=getattr(actor, "look_at", None) is not None,
                                  dreaming=self.dream["word"] if self.dream and self.dream["who"] == cmd.get("who") else None,
                                  sunrise=(self.sunrise or {}).get("stage") if (self.sunrise or {}).get("who") == cmd.get("who") else None)
                actor.apply(cmd, done, result)
                return
        except (KeyError, ValueError, TypeError) as e:
            result["error"] = str(e)
        done.set()

    @property
    def hidden(self):
        return self.t < self.hidden_until or self.offstage

    @property
    def offstage(self):
        """A film has the whole screen and nothing of ours is asking for attention."""
        return self.curtain and not (self.night or self.panel or self.asking)

    def tile_label(self, app):
        """The name to show over a dock picture just now, or None."""
        showing = (self.named[0] == app["id"] and self.t < self.named[1]) or self.starting.get(app["id"], 0) > self.t
        return app.get("label") if showing else None

    def balls(self):
        return [p for p in self.props.values() if p.kind == "ball"]

    def nudge(self, prop_id, by=None) -> bool:
        """A character knocks the ball back toward the middle. After a few knocks in a row
        it has had enough and leaves the ball for you. False if it did not knock it."""
        ball = self.props.get(prop_id)
        if ball is None or ball.kind != "ball" or ball.held or ball.on is None or ball.kicks >= 3:
            return False
        if by is not None and abs(by.x - ball.x) > 160:
            return False  # it has rolled away since
        ball.kicks += 1
        toward = 1 if ball.x < self.size[0] / 2 else -1
        # Not far: it has to see where the ball comes down to go after it again.
        ball.vx, ball.vy, ball.on = toward * (150.0 + 25 * ball.kicks), -900.0, None
        return True

    def busy(self):
        """Is anything moving quickly enough to need every frame drawn? When nobody is
        walking, falling or being carried, a few frames a second is plenty, which matters
        for a laptop's battery."""
        if any(not prop.announced or prop.held or prop.on is None for prop in self.props.values()):
            return True
        if self.pilot or self.together_busy() or self.meteor is not None or self.dream is not None or self.drift_busy():
            return True  # its cursor is on the move, or it is typing; a mark is being drawn; a letter is coming
        if self.visit or (self.snap and self.t - self.snap["taken"] < 0.5):
            return True  # a fly-past, or the shutter's flash
        if any(self.t - t.get("since", -9) < 1.7 for t in self.threads) or (self.gift and self.t - self.gift["since"] < 0.6):
            return True  # a ball of yarn rolling in, a gift dropping
        if self.world and self.world.get("flipped") and self.t - self.world["flipped"][2] < 0.7:
            return True  # a page of the stack sliding onto the kept pile, or dropping to the floor
        if self.burning and self.t - self.burning["since"] < 2.7:
            return True  # a page flying into the fire, and the flare
        if 0 < self.mood_shown["frost"] < 1 or abs(self.mood_shown["warm"] - self.mood["warm"]) > 0.004:
            return True  # the frost coming or going, the warmth creeping
        if any(until > self.t for until in self.starting.values()) or self.t < self.named[1] + 0.2:
            return True  # a dock picture is bobbing, or showing its name
        if self.talk_offer and self.t <= self.talk_offer[1] + 0.2:
            return True  # the speech button must appear and vanish on time
        return any(a.motions or a.on is None or a.held or a.squash > 0 or getattr(a, "emotes", None)
                   for a in self.actors.values())

    def drop(self, kind, x=None):
        """Toss something onto the desktop. It falls to the ground and the daemon is told."""
        prop = self.make_prop()
        prop.floor, prop.left = self.floor, self.ground_left
        prop.resize(*self.size)
        prop.kind, prop.announced, prop.kicks = kind, False, 0
        if kind == "ball":
            prop.springy, prop.headroom = 0.62, 24
            prop.grab_box = lambda: (20, 34)
        prop.x = float(x) if x is not None else self.size[0] * 0.5
        prop.x = max(40.0 + self.ground_left, min(prop.x, self.size[0] - 40.0))
        prop.y, prop.on = 60.0, None
        prop_id, self._next_prop = self._next_prop, self._next_prop + 1
        self.props[prop_id] = prop
        return prop_id

    def _mind_the_page(self, who, actor, dt):
        """On the ground in front of the window they are at (the topmost one it stands in front of), over what
        they read or write: after a few seconds of standing there it steps aside, to where it covers least of
        it, right out beside the window if there is room, else over its very edge (a margin, a sidebar). Not on
        a child's desk (there it may be in the middle of things), and never while it is there on purpose: its
        cursor out, a page being taken in, something to say, asleep, carried."""
        anim = getattr(actor, "anim", "idle")
        napping = anim == "sleep" and not getattr(actor, "_nap_minded", False)   # (just curling up: somewhere out of the way)
        if anim != "sleep":
            actor._nap_minded = False
        idle = anim not in MINDING_ITS_OWN or napping   # (reading along, thinking, idling: but not busy)
        if (self.kid or self.curtain or self.night or self.hidden or self.panel or self.pilot is not None or who in self.takein
                or actor.held or actor.motions or actor.on != "ground" or not idle or getattr(actor, "bubble", None)
                or getattr(actor, "hiding", False)):
            actor._in_the_way = None
            return
        half, tall = actor.grab_box()

        def cover(x, w, core=False):
            """How much of its body is in front of window `w` standing at `x` (0 to 1); with `core`, in front of
            the middle of it, where the words are, leaving out its sides (a sidebar, the desk round a page)."""
            side = min(w["w"] * 0.18, 240) if core else 0
            left, right = w["x"] + side, w["x"] + w["w"] - side
            across = max(0.0, min(x + half, right) - max(x - half, left))
            down = max(0.0, min(actor.y, w["y"] + w["h"]) - max(actor.y - tall, w["y"]))
            return across * down / (2 * half * tall)
        page = next((w for w in reversed(self.windows) if cover(actor.x, w) > 0.25), None)
        if page is None or cover(actor.x, page, core=True) < 0.1:   # (in front of its edge only: no matter)
            actor._in_the_way = None
            return
        if napping:   # (lying down in front of the page they are on: it goes and curls up by the fire, or to the side)
            actor._nap_minded, actor._in_the_way = True, None
            self._step_aside(actor, page, cover, half, by_the_fire=True)
            return
        since = getattr(actor, "_in_the_way", None)
        if since is None or since[0] != page["id"]:
            actor._in_the_way = (page["id"], 0.0)
            return
        actor._in_the_way = (page["id"], since[1] + dt)
        if since[1] + dt < MIND_AFTER:
            return
        actor._in_the_way = None
        self._step_aside(actor, page, cover, half)

    def _step_aside(self, actor, page, cover, half, by_the_fire=False):
        """To where it covers least of the middle of `page`: right out beside it, or by its edge; to sleep, by
        the little fireplace if that is as good."""
        low, high = getattr(actor, "wall", 24) + half * 0.5, self.size[0] - 60
        spots = {min(high, max(low, x)) for x in (page["x"] - half - 6, page["x"] + page["w"] + half + 6,   # right out beside it...
                                                   page["x"] + half * 0.6, page["x"] + page["w"] - half * 0.6)}   # ...or by its edge
        fire = self.hearth_box() if by_the_fire else None
        hearth = min(high, max(low, fire[0] - half - 4)) if fire else None
        if hearth is not None:
            spots.add(hearth)
        best = min(spots, key=lambda x: (round(cover(x, page, core=True), 1), x != hearth, round(cover(x, page), 1),
                                         abs(x - actor.x)))
        if abs(best - actor.x) > half * 0.5 and cover(best, page, core=True) < cover(actor.x, page, core=True):
            actor.walk_to(best)
            actor.motions[-1]["aside"] = True   # (a reflex: anything it means to do, or show, comes first)

    def _make_room(self, dt):
        """Two of them have ended up standing in one another on the ground (each came over
        for a reason of its own): after a few seconds the one who came later steps aside.
        Coming up beside a friend on purpose leaves more room than this, and is left alone."""
        still = [a for a in self.actors.values() if a.on == "ground" and not a.motions and not a.held
                 and not getattr(a, "hiding", False)]
        pair = next(((a, b) for i, a in enumerate(still) for b in still[i + 1:] if abs(a.x - b.x) < CROWDED), None)
        if pair is None or any(getattr(a, "bubble", None) for a in pair):
            self._crowded = 0.0
            return
        self._crowded = getattr(self, "_crowded", 0.0) + dt
        if self._crowded < 3.0:
            return
        self._crowded = 0.0
        first, later = pair
        if getattr(later, "anim", "") == "sleep":       # let a sleeper lie: the other one moves
            first, later = later, first
        if getattr(later, "anim", "") == "sleep":
            return
        side = 1 if later.x >= first.x else -1
        low, high = getattr(later, "wall", 24), self.size[0] - 60
        spot = first.x + side * APART
        if not low <= spot <= high:
            spot = first.x - side * APART
        if low <= spot <= high:
            later.walk_to(spot)

    def step(self, dt):
        was_hidden = self.t < self.hidden_until
        self.t += dt
        if self.asking and self.asking.get("small") and self.t >= self.asking["until"]:
            self.asking = None   # (a light question, unanswered: it lets it go)
        if was_hidden and self.t >= self.hidden_until:
            self.signals.append({"name": "back"})  # the hour is up
        shown, mood = self.mood_shown, self.mood
        # (the warmth creeps, over a minute; the frost comes in over a second and a half and
        # goes in half a second: back to everything the moment they look elsewhere)
        shown["warm"] += max(-dt / 60, min(dt / 60, mood["warm"] - shown["warm"]))
        if mood["deep"] is not None and any(int(w["id"]) == mood["deep"] for w in self.windows):
            if shown["deep"] not in (None, mood["deep"]):
                shown["frost"] = 0.0
            shown["deep"] = mood["deep"]
            shown["frost"] = min(1.0, shown["frost"] + dt / 1.5)
        else:
            shown["frost"] = max(0.0, shown["frost"] - dt / 0.5)
            if shown["frost"] == 0.0:
                shown["deep"] = None
        self._meteor_step(dt)
        self._dream_step()
        self._tend_step(dt)
        self._drift_step(dt)
        for actor in self.actors.values():
            actor.step(dt)
            spot = getattr(actor, "look_at", None)
            if spot is not None and self.t < spot[2]:   # (from its head, the way it faces: what liveart's eyes follow)
                actor.watching = ((spot[0] - actor.x) * actor.facing, spot[1] - (actor.y - actor.height * 0.8))
            else:
                actor.look_at, actor.watching = None, None
            self._peek(actor)
        for who, actor in self.actors.items():
            self._mind_the_page(who, actor, dt)
        self._reflex_step()
        self._thuds()
        for who in [w for w, item in self.takein.items() if self.t > item["until"]]:
            del self.takein[who]
        self._together_step()
        self._make_room(dt)
        flying = self.visitor()
        if flying:   # carried along its flight, whatever its feet would rather do
            flying[0].place(flying[1], flying[2])
        for prop_id, prop in self.props.items():
            falling = prop.vy > 0 and prop.on is None
            prop.step(dt)
            if prop.kind == "ball" and falling and self.speaker is not None and (prop.vy < 0 or prop.on is not None):
                self.speaker.sound("bounce")  # it hit something
            prop.events.clear()  # nobody listens to what happens to a thing
            if prop.kind == "ball" and (prop.held or prop.on is None):
                if prop.held:
                    prop.kicks = 0       # back in the user's hand: the game starts over
                prop.announced = False   # in the air again: where it comes down is news
            if prop.on is not None and not prop.announced:
                prop.announced = True
                self.signals.append({"name": f"{prop.kind}.dropped", "x": round(prop.x), "prop": prop_id})

    def at(self, x, y):
        """The character under a point, front-most first."""
        if self.hidden:
            return None
        for actor in reversed([*self.balls(), *self.actors.values()]):
            half, tall = actor.grab_box()
            if abs(x - actor.x) <= half and actor.y - tall <= y <= actor.y + 4 and not any(
                    ox <= x <= ox + ow and oy <= y <= oy + oh for ox, oy, ow, oh in self.occluders(actor)):
                return actor
        return None

    # ---- depth: a body is as deep as what it stands on ----------------------------------------

    def occluders(self, actor) -> list:
        """[(x, y, w, h)] of the windows in front of a body. One standing on a window is at that
        window's depth, so every window stacked above that one hides whatever part of it is
        behind; on the ground, in the air or in a hand, it is in front of everything.
        (`self.windows` arrive bottom-most first, as the compositor stacks them.)"""
        on = getattr(actor, "on", None)
        if getattr(actor, "held", False) or on is None or not isinstance(on, int):
            return []
        ids = [int(w["id"]) for w in self.windows]
        if on not in ids:
            return []
        return [(w["x"], w["y"], w["w"], w["h"]) for w in self.windows[ids.index(on) + 1:]]

    def hidden_share(self, actor, x=None) -> float:
        """How much of a body (0 to 1) the windows in front of it hide, standing at `x`."""
        cover = self.occluders(actor)
        if not cover:
            return 0.0
        half, tall = actor.grab_box()
        x = actor.x if x is None else x
        n, hid = 7, 0
        for i in range(n):
            for j in range(n):
                px, py = x - half + (i + 0.5) * 2 * half / n, actor.y - tall + (j + 0.5) * tall / n
                hid += any(ox <= px <= ox + ow and oy <= py <= oy + oh for ox, oy, ow, oh in cover)
        return hid / (n * n)

    def _peek(self, actor):
        """Covered over by a window brought up in front of it: after a beat it walks along what it
        stands on to the nearest edge of that window, and puts its head round."""
        if (getattr(actor, "held", False) or getattr(actor, "motions", None) or getattr(actor, "anim", "") == "sleep"
                or not isinstance(getattr(actor, "on", None), int) or self.hidden_share(actor) < 0.85):
            actor._covered_since = None
            return
        since = getattr(actor, "_covered_since", None)
        if since is None:
            actor._covered_since = self.t
            return
        if self.t - since < 1.2:
            return
        actor._covered_since = None
        half = actor.grab_box()[0]
        spots = []
        for ox, _oy, ow, _oh in self.occluders(actor):
            spots += [ox + half * 0.4, ox + ow - half * 0.4,       # head round the edge...
                      ox - half - 4, ox + ow + half + 4]           # ...or right out, if that is all there is room for
        good = [x for x in spots if actor.supports(actor.on, x) and self.hidden_share(actor, x) <= 0.8]
        if good:
            actor.walk_to(min(good, key=lambda x: abs(x - actor.x)))

    # ---- reflexes: what the body does the moment the compositor says something happened --------

    def reflex(self, change, window):
        """A window event from the compositor, straight to the bodies, before any thought: an ear
        flicks toward it, the eyes go to it, and something new turns it round. `window`:
        {"id", "x", "y", "w", "h", "app"} as `reflex_window` makes it."""
        if not window or self.hidden or self.night or self.curtain or self.panel or "characteros" in window.get("app", ""):
            return
        wid = window.get("id")
        if change in ("floating", "move", "focus") and window.get("w", 0) > 0:
            # sway says "new" before it has placed the window, and where it put it a moment later.
            waiting = [r for r in self._reflexes if r[1].get("id") == wid]
            self._reflexes = [r for r in self._reflexes if r[1].get("id") != wid]
            for was, _window, _until in waiting:
                self.reflex(was, dict(window))
            if change != "focus":
                return
        if change == "close":   # (where it was: the world has not caught up yet, or a reflex saw it)
            window = next((w for w in self.windows if w["id"] == wid), None) or self._last_rect.pop(wid, None)
            self._last_rect.pop(wid, None)
            if window is None:
                return
        elif window.get("w", 0) <= 0:
            known = next((w for w in self.windows if w["id"] == wid), None)
            if known is None:   # (not placed yet: look once the world has it)
                self._reflexes.append((change, window, self.t + 1.0))
                return
            window = dict(known, app=window.get("app", ""))
        if change == "title":
            if self.t - self._heard.get(wid, -9) < 2.0:
                return
            self._heard[wid] = self.t
        if change != "close":
            self._last_rect[wid] = window
        spot = (window["x"] + window["w"] / 2, window["y"] + min(window["h"] / 3, 120))
        seconds = {"new": 2.4, "urgent": 3.0, "focus": 1.0, "title": 0.8, "close": 1.2}.get(change)
        if seconds is None:
            return
        for actor in self.actors.values():
            alive = getattr(actor, "alive", None)
            ahead = (spot[0] - actor.x) * actor.facing >= 0
            if getattr(actor, "anim", "") == "sleep":
                if change in ("new", "urgent") and alive is not None:
                    alive.prick(actor.t, 1 if ahead else 0)   # asleep: an ear hears it; the rest sleeps on
                continue
            if change in ("new", "urgent") and not ahead and not (actor.held or actor.motions or actor.on is None):
                actor.facing, ahead = -actor.facing, True     # something new behind it: it turns round
            current = getattr(actor, "look_at", None)
            if change in ("new", "urgent") or current is None or self.t >= current[2]:   # (a page being taken in keeps its eyes)
                actor.look_at = (spot[0], spot[1], self.t + seconds)
            if alive is not None and change in ("new", "urgent", "title"):
                alive.prick(actor.t, 1 if ahead else 0, twice=change != "title")

    def _reflex_step(self):
        waiting, self._reflexes = self._reflexes, []
        for change, window, until in waiting:
            if any(w["id"] == window.get("id") for w in self.windows):
                self.reflex(change, window)
            elif self.t < until:
                self._reflexes.append((change, window, until))

    def _thuds(self):
        """A window something landed on dips under it and springs back (the shell moves it)."""
        for actor in [*self.actors.values(), *self.props.values()]:
            thud, actor.thud = getattr(actor, "thud", None), None
            if not thud or not isinstance(thud[0], int):
                continue
            window, speed, by_hand = thud
            if by_hand or speed > 600:
                self.sags.append((window, 3 if by_hand and speed < 600 else min(9, round(2 + speed / 320))))
