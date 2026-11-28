"""What the characters and the person share on the screen: no GTK in here, so it can be
tested anywhere. Mixed into the Cast.

- Where the person's pointer is (asked for, read by the overlay in a blink), and a tripwire
  round a spot that says when their pointer has got there.
- Marks: a ring drawn round something on the screen, a line under it, in a character's colour.
- The question a character asks before a step that cannot be undone: a dotted path from its
  cursor to what it would press, and "Go ahead" or "Stop".
- What a character is carrying on its cursor: a scrap of paper with words on it.
- A small tag over a character saying what it is doing (piloting, in its room, reading).
- The post: a letter in the carrier's mouth, the card it holds up, and the satchel of letters
  it is keeping back.
- The characters' own room: a small live picture of the screen nobody else can see, where
  one of them is working.
"""
from __future__ import annotations

import math

POINTER_WAIT = 0.45   # seconds the overlay may take to catch the pointer
LETTER_W, LETTER_H = 300, 128
DEN_W, DEN_H = 300, 196


class Together:
    def _together_init(self):
        self.seeking = None     # someone asked where the pointer is: {"done", "result", "t0", "nudged"}
        self.wires = []         # [{"box", "done", "result", "until"}]: tell me when their pointer gets here
        self.pointer_seen = None  # (x, y, t): the last place the overlay saw their pointer
        self.marks = {}         # id -> {"kind", "rect", "who", "until", "label", "t0"}
        self.pilot_ask = None   # {"to", "text", "yes", "no", "t0"}: before a step that cannot be undone
        self.tags = {}          # who -> text over its head
        self.letters = {}       # who -> {"id", "from", "summary", "body", "urgent", "t0"}: in its mouth
        self.satchel = []       # [{"id", "from", "summary"}]: kept back
        self.den = None         # {"who", "title", "image", "seq", "pilot", "size"}
        self.rebase = False     # the screen was ours for a blink: tell sway again what is under the pointer

    # ---- the pointer -------------------------------------------------------

    def want_pointer(self, done, result):
        if self.seeking:
            self.seeking["done"].set()   # (an earlier asker gives up)
        self.seeking = {"done": done, "result": result, "t0": self.t, "nudged": False}

    def saw_pointer(self, x, y):
        """The overlay felt the pointer at (x, y): answer whoever asked, and trip any wire there."""
        self.pointer_seen = (x, y, self.t)
        if self.seeking:
            self.seeking["result"]["at"] = [round(x), round(y)]
            self.seeking["done"].set()
            self.seeking = None
            self.rebase = True
        for wire in list(self.wires):
            bx, by, bw, bh = wire["box"]
            if bx <= x <= bx + bw and by <= y <= by + bh:
                wire["result"]["arrived"] = True
                wire["done"].set()
                self.wires.remove(wire)
                self.rebase = True

    def _together_step(self):
        if self.seeking and self.t - self.seeking["t0"] > POINTER_WAIT:
            self.seeking["result"]["at"] = None
            self.seeking["done"].set()
            self.seeking = None
            self.rebase = True
        for wire in list(self.wires):
            if self.t >= wire["until"]:
                wire["result"]["arrived"] = False
                wire["done"].set()
                self.wires.remove(wire)
        self.marks = {k: m for k, m in self.marks.items() if self.t < m["until"]}

    def input_boxes(self):
        """What of ours must catch the pointer just now, on top of everything else."""
        if self.seeking:
            return [(0, 0, *self.size)]
        boxes = [tuple(int(v) for v in w["box"]) for w in self.wires]
        boxes += [(int(b[2]), int(b[3]), int(b[4]), int(b[5])) for b in self.ask_buttons()]
        stop = self.stop_button()
        if stop:
            boxes.append(tuple(int(v) for v in stop))
        for card in (self.letter_card(), self.den_frame(), self.satchel_spot()):
            if card:
                boxes.append(tuple(int(v) for v in card[:4]))
        boxes += [tuple(int(v) for v in b[1:]) for b in self.letter_buttons()]
        return boxes

    # ---- marks, the question before a step, what it carries ----------------

    def ask_buttons(self):
        """[(answer, label, x, y, w, h)]: by the dotted path's end, while a step waits for a nod."""
        if not self.pilot_ask:
            return []
        x, y = self.pilot_ask["to"]
        x = min(max(x - 120, 8), self.size[0] - 260)
        y = min(max(y + 34, 8), self.size[1] - self.strip - 90)
        return [("yes", self.pilot_ask["yes"], x, y + 30, 112, 32), ("no", self.pilot_ask["no"], x + 120, y + 30, 112, 32)]

    def stop_button(self):
        """The "Stop" on a character's cursor while it is doing a job: press it and it lets go."""
        p = self.pilot
        if not p or not p.get("job") or self.verdict:
            return None
        spot = self.pilot_at()
        if not spot:
            return None
        name = p["name"].replace("The ", "")
        wide = 20 + len(name) * 7.4 + (26 if p["typing"] else 0)
        return (spot[0] + 14 + wide + 6, spot[1] + 20, 58, 22)

    def press_together(self, x, y):
        """A press on any of ours: what it was, or None."""
        for answer, _label, bx, by, bw, bh in self.ask_buttons():
            if bx <= x <= bx + bw and by <= y <= by + bh:
                self.signals.append({"name": "pilot." + answer})
                self.pilot_ask = None
                return "pilot." + answer
        stop = self.stop_button()
        if stop and stop[0] <= x <= stop[0] + stop[2] and stop[1] <= y <= stop[1] + stop[3]:
            self.signals.append({"name": "pilot.stop"})
            return "pilot.stop"
        for answer, bx, by, bw, bh in self.letter_buttons():
            if bx <= x <= bx + bw and by <= y <= by + bh:
                who, letter = self.letter_shown()
                self.signals.append({"name": "post." + answer, "id": letter["id"]})
                self.letters.pop(who, None)
                return "post." + answer
        spot = self.satchel_spot()
        if spot and spot[0] <= x <= spot[0] + spot[2] and spot[1] <= y <= spot[1] + spot[3]:
            self.signals.append({"name": "post.satchel"})
            return "post.satchel"
        frame = self.den_frame()
        if frame and frame[0] <= x <= frame[0] + frame[2] and frame[1] <= y <= frame[1] + frame[3]:
            self.signals.append({"name": "den.open"})
            return "den.open"
        return None

    # ---- the post ----------------------------------------------------------

    def letter_shown(self):
        """(who, letter) for the letter being held up just now: the carrier has stopped walking."""
        for who, letter in self.letters.items():
            actor = self.actors.get(who)
            if actor is not None and not actor.walking and actor.on is not None and not actor.held and self.t - letter["t0"] > 0.4:
                return who, letter
        return None, None

    def letter_card(self):
        """(x, y, w, h): the letter held up beside the carrier, once it has come to a stop."""
        who, letter = self.letter_shown()
        if letter is None:
            return None
        actor = self.actors[who]
        x = min(max(actor.x - LETTER_W / 2, self.rail + 8), self.size[0] - LETTER_W - 8)
        y = max(8, actor.y - getattr(actor, "height", 90) - LETTER_H - 22)
        return (x, y, LETTER_W, LETTER_H)

    def letter_buttons(self):
        """[(answer, x, y, w, h)] on the letter: open it, keep it for later, or wave it off."""
        card = self.letter_card()
        if not card:
            return []
        x, y, w, h = card
        return [("open", x + 14, y + h - 42, 78, 30), ("later", x + 98, y + h - 42, 78, 30), ("waveoff", x + 182, y + h - 42, 104, 30)]

    def satchel_spot(self):
        """(x, y, w, h): the little pile of letters kept back, on the ground by the goal box."""
        if not self.satchel or self.night or self.panel:
            return None
        goal = self.goal_button()
        left = goal[0] + goal[2] + 10 if goal else self.rail + 10
        return (left, self.size[1] - self.strip + 2, 58, self.strip - 4)

    # ---- the characters' room ------------------------------------------------

    def den_frame(self):
        """(x, y, w, h): the little window onto the characters' room, low on the right."""
        if not self.den or self.night or self.panel:
            return None
        return (self.size[0] - DEN_W - 14, self.size[1] - self.strip - DEN_H - 14, DEN_W, DEN_H)

    # ---- commands ----------------------------------------------------------

    def apply_together(self, cmd, done, result) -> bool:
        """Handles the commands above. True if it was one of them; False leaves `done` to the caller
        only for "pointer" and "tripwire", which answer later."""
        kind = cmd.get("cmd")
        if kind == "pointer":
            self.want_pointer(done, result)
            return "later"
        if kind == "tripwire":   # tell me when their pointer gets within `r` of `at`
            x, y = (float(v) for v in cmd["at"])
            r = float(cmd.get("r", 36))
            self.wires.append({"box": (x - r, y - r, 2 * r, 2 * r), "done": done, "result": result,
                               "until": self.t + float(cmd.get("seconds", 10))})
            return "later"
        if kind == "mark":   # a ring round something, or a line under it
            rect = [float(v) for v in cmd["rect"]]
            key = str(cmd.get("id", len(self.marks)))
            was = self.marks.get(key)
            kept = was is not None and was["kind"] == str(cmd.get("kind", "ring")) and was["until"] > self.t
            self.marks[key] = {   # (the same mark again, a window that moved say: it carries on, not drawn afresh)
                "kind": str(cmd.get("kind", "ring")), "rect": rect, "who": str(cmd.get("who") or ""), "t0": was["t0"] if kept else self.t,
                "until": self.t + float(cmd.get("seconds", 8)), "label": str(cmd.get("label") or "")[:60],
                "calm": bool(cmd.get("calm")),
                # (when it last came to a new line: its name shows a moment, then folds to a nub off their words)
                "t_line": was["t_line"] if kept and abs(was["rect"][1] - rect[1]) < 4 else self.t}
        elif kind == "unmark":
            if cmd.get("id") is None:
                self.marks.clear()
            else:
                self.marks.pop(str(cmd["id"]), None)
        elif kind == "pilot_ask":   # before a step that cannot be undone
            self.pilot_ask = None if not cmd.get("on", True) else {
                "to": [float(v) for v in cmd["to"]], "text": str(cmd.get("text", ""))[:90],
                "yes": str(cmd.get("yes", "Go ahead")), "no": str(cmd.get("no", "Stop")), "t0": self.t}
        elif kind == "tag":     # what a character is doing, over its head
            text = str(cmd.get("text") or "")[:40]
            if text:
                self.tags[str(cmd["who"])] = text
            else:
                self.tags.pop(str(cmd["who"]), None)
        elif kind == "letter":   # the carrier has a letter in its mouth
            if not cmd.get("on", True):
                self.letters.pop(str(cmd["who"]), None)
            else:
                self.letters[str(cmd["who"])] = {
                    "id": str(cmd["id"]), "from": str(cmd.get("from") or "")[:40], "summary": str(cmd.get("summary") or "")[:90],
                    "body": str(cmd.get("body") or "")[:200], "urgent": bool(cmd.get("urgent")), "t0": self.t}
        elif kind == "satchel":   # the letters it is keeping back
            self.satchel = [{"id": str(s.get("id")), "from": str(s.get("from") or "")[:40]} for s in cmd.get("letters") or []][:40]
        elif kind == "den":   # the little window onto their room: on, a fresh picture, off
            if not cmd.get("on", True):
                self.den = None
            else:
                was = self.den or {}
                self.den = {"who": str(cmd.get("who", was.get("who", ""))), "title": str(cmd.get("title", was.get("title", "")))[:60],
                            "image": str(cmd.get("image", was.get("image", ""))), "seq": int(cmd.get("seq", was.get("seq", 0))),
                            "pilot": cmd.get("pilot", was.get("pilot")), "size": cmd.get("size", was.get("size", [1280, 800]))}
        elif kind == "together":   # for tests and tools
            who, letter = self.letter_shown()
            result.update(marks={k: {"kind": m["kind"], "rect": [round(v) for v in m["rect"]], "who": m["who"]} for k, m in self.marks.items()},
                          ask=None if not self.pilot_ask else {"text": self.pilot_ask["text"], "buttons": [
                              [b[0], round(b[2] + b[4] / 2), round(b[3] + b[5] / 2)] for b in self.ask_buttons()]},
                          stop=None if not self.stop_button() else [round(self.stop_button()[0] + 29), round(self.stop_button()[1] + 11)],
                          tags=dict(self.tags), holding=(self.pilot or {}).get("holding"),
                          letters={w: dict(l) for w, l in self.letters.items()},
                          letter=None if letter is None else {"who": who, "id": letter["id"], "buttons": [
                              [b[0], round(b[1] + b[3] / 2), round(b[2] + b[4] / 2)] for b in self.letter_buttons()]},
                          satchel=len(self.satchel), satchel_at=None if not self.satchel_spot() else [
                              round(self.satchel_spot()[0] + 29), round(self.satchel_spot()[1] + 14)],
                          den=None if not self.den else {"who": self.den["who"], "title": self.den["title"], "seq": self.den["seq"],
                                                         "at": [round(self.den_frame()[0] + 150), round(self.den_frame()[1] + 98)]},
                          pointer=None if not self.pointer_seen else [round(v) for v in self.pointer_seen[:2]])
        else:
            return False
        return True

    def together_busy(self) -> bool:
        # (asking where the pointer is needs the overlay redrawn at once; a mark draws itself in)
        return bool(self.seeking or self.pilot_ask or any(self.t - m["t0"] < 1.2 for m in self.marks.values()))


def wobble(t, i, amount=2.2):
    """A hand-drawn line is never quite still, nor quite straight."""
    return math.sin(i * 1.7 + t * 0.9) * amount + math.sin(i * 0.53) * amount * 0.6
