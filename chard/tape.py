"""Act II, undo the world: scrub the Fox's tail backwards and the whole desk rewinds.

A job of the Fox's is kept as a tape of frames: frame 0 is the desk before it began, frame k the desk after
its k-th step. Each step keeps how to go back across it and how to come forward again: the words it changed
in their writing (put back as they were, or in again) and the desk around them: the tabs it opened (closed,
or opened again), the page it went to in a tab (back in that tab's own history, or forward), where the page
was scrolled, which window was in front. Across the very first step go their files too (chard/undo.py).

A step that cannot honestly be taken back (one it asked about first, keys pressed into a page, a change
beyond the desk such as a reminder set or a page burnt) is a floor: the tape scrubs back only to just after
it. Scrubbing is play: anywhere between the floor and the end, back and forth, as often as they like.
"""
from __future__ import annotations

import sys
import threading
import time

SCROLL_MOVED = 40          # px: a page scrolled less than this was not moved
BEYOND_THE_DESK = ("tonight", "system", "goal", "remind", "allow", "temper", "forget")   # abilities that change more than the desk


def _try(what):
    if what is None:
        return
    try:
        what()
    except Exception as e:   # (a tab closed meanwhile, a window gone: the rest of the desk still rewinds)
        print(f"tape: {type(e).__name__}: {e}", file=sys.stderr)


class Tape:
    """The desk across one job, to scrub through."""

    def __init__(self, name="", files=None):
        self.name = name          # the job's world, kept before it began (chard/undo.py)
        self.files = files        # (back, forward): their files as they were before the job, and as it left them
        self.steps = []           # {"label", "back", "forward", "solid"}
        self.at = 0               # the frame the desk is at now
        self.target = 0
        self.renamed = {}         # a tab it opened, closed by scrubbing back and opened again: its old id -> its new one
        self._lock = threading.Lock()
        self._working = False

    def add(self, label, back=None, forward=None, solid=True):
        """One more step, the desk now just after it."""
        with self._lock:
            self.steps.append({"label": str(label)[:60], "back": back, "forward": forward,
                               "solid": bool(solid and back is not None and forward is not None)})
            self.at = self.target = len(self.steps)

    def tab(self, tab_id):
        """A tab's id as it is now (it may have been opened again, under a new one)."""
        while tab_id in self.renamed:
            tab_id = self.renamed[tab_id]
        return tab_id

    @property
    def floor(self) -> int:
        """How far back it can go: to just after the last step that cannot be taken back."""
        return next((i + 1 for i in range(len(self.steps) - 1, -1, -1) if not self.steps[i]["solid"]), 0)

    def can_scrub(self) -> bool:
        return self.floor < len(self.steps)

    def labels(self) -> list:
        return [s["label"] for s in self.steps]

    def frame_label(self, frame: int) -> str:
        return "before I began" if frame <= 0 else f"after: {self.steps[min(frame, len(self.steps)) - 1]['label']}"

    def want(self, frame, moved=lambda at: None):
        """Scrubbed to `frame`: the desk goes there, a step at a time, on a thread of its own (it may be
        scrubbed on further meanwhile: it follows). `moved(at)` after each step."""
        with self._lock:
            self.target = max(self.floor, min(len(self.steps), int(frame)))
            if self._working or self.at == self.target:
                return
            self._working = True
        threading.Thread(target=self._work, args=(moved,), daemon=True).start()

    def stop(self, wait=3.0):
        """No further: a scrub under way ends after the step in hand (its tail let go of, a new job begun, or
        it was all taken back another way), and this returns once it has, or after `wait` seconds."""
        with self._lock:
            if not self._working:
                self.target = self.at
                return
            self._halt = True
        deadline = time.monotonic() + wait
        while self._working and time.monotonic() < deadline:
            time.sleep(0.02)

    def go(self, frame) -> int:
        """Scrubbed to `frame`, and back only once the desk is there. The frame it is at."""
        with self._lock:
            self.target = max(self.floor, min(len(self.steps), int(frame)))
            if self._working:
                return self.at
            self._working = True
        self._work(lambda at: None)
        return self.at

    def _work(self, moved):
        while True:
            with self._lock:
                if self.at == self.target or getattr(self, "_halt", False):
                    self.target, self._halt, self._working = self.at, False, False
                    return
                back = self.at > self.target
                frame = self.at
            if back:
                _try(self.steps[frame - 1]["back"])
                if frame == 1 and self.files:
                    _try(self.files[0])
            else:
                if frame == 0 and self.files:
                    _try(self.files[1])
                _try(self.steps[frame]["forward"])
            with self._lock:
                self.at = frame - 1 if back else frame + 1
            moved(self.at)


def desk(link=None, front=None, tab=None) -> dict:
    """How the desk stands, as far as a step of the Fox's can change it: the window in front, the tab in
    front of the browser and its page and how far down it is, and which tabs are open."""
    now = {"front": getattr(front, "id", None), "tab": getattr(tab, "id", None), "url": getattr(tab, "url", None),
           "scroll": None, "tabs": {}}
    if link is not None:
        try:
            now["tabs"] = {t.id: t.url for t in link.tabs()}
            if tab is not None and getattr(link, "scroll_tab", None) is not None:
                at = link.scroll_tab(tab.id)
                now["scroll"] = at[1] if at else None
        except (OSError, RuntimeError, AttributeError):
            pass
    return now


def changed(before: dict, after: dict) -> bool:
    """Did the step change the desk at all?"""
    if set(after.get("tabs") or {}) - set(before.get("tabs") or {}) or before.get("front") != after.get("front"):
        return True
    if before.get("tab") == after.get("tab") and before.get("url") != after.get("url"):
        return True
    a, b = before.get("scroll"), after.get("scroll")
    return a is not None and b is not None and abs(a - b) >= SCROLL_MOVED


def between(tape: Tape, before: dict, after: dict, link=None, focus=None, back_text=None, forward_text=None):
    """(back, forward) across one step: its words (`back_text`, `forward_text`) and the desk from
    `before` to `after` (desk())."""
    opened = [(i, u) for i, u in (after.get("tabs") or {}).items() if i not in (before.get("tabs") or {}) and u]
    went = (before.get("tab") is not None and before.get("tab") == after.get("tab") and after.get("url")
            and before.get("url") != after.get("url"))

    def scroll(state):
        a, b = before.get("scroll"), after.get("scroll")
        if link is not None and state.get("tab") is not None and state.get("scroll") is not None and a is not None \
                and b is not None and abs(a - b) >= SCROLL_MOVED:
            link.scroll_tab(tape.tab(state["tab"]), state["scroll"])

    def back():
        if back_text is not None:
            back_text()
        if link is not None:
            for tab_id, _url in opened:
                link.close_tab(tape.tab(tab_id))
            if went:   # (the page comes back scrolled where it was)
                link.history_tab(tape.tab(before["tab"]), "back", url=before.get("url") or "", y=before.get("scroll"))
            else:
                scroll(before)
        if focus is not None and before.get("front") is not None and before.get("front") != after.get("front"):
            focus(before["front"])

    def forward():
        if link is not None:
            for tab_id, url in opened:
                again = link.open_url(url, active=tab_id == after.get("tab"))
                if again is not None:
                    tape.renamed[tab_id] = again
            if went:
                link.history_tab(tape.tab(after["tab"]), "forward", url=after.get("url") or "", y=after.get("scroll"))
            else:
                scroll(after)
        if forward_text is not None:
            forward_text()
        if focus is not None and after.get("front") is not None and before.get("front") != after.get("front"):
            focus(after["front"])
    return back, forward


def label_of(step: dict, front=None, tab=None) -> str:
    """A few words for what a step did, for the notch on its tail."""
    where = (getattr(tab, "title", "") or getattr(front, "title", "") or "").rsplit(" - ", 1)[0].strip()[:32]
    do = step.get("do", "")
    words = {"edit": "wrote in", "go": "went to a page", "open": "opened", "scroll": "scrolled", "click": "pressed",
             "double_click": "pressed", "type": "typed in", "key": "pressed a key in", "look_up": "looked something up",
             "mark": "marked", "point": "pointed at", "threads": "laid out a thread", "forget": "burnt a page"}.get(do, do)
    if do == "click" and step.get("label"):
        return f"pressed {step['label']}"[:60]
    return f"{words} {where}".strip()[:60] if do in ("edit", "type", "key", "scroll", "mark", "point") else words[:60]


def solid(step: dict, risky: bool) -> bool:
    """Can a step of this kind be taken back (as far as the tape knows)?"""
    if risky:
        return False
    do = step.get("do", "")
    if do in ("type", "key") or do in BEYOND_THE_DESK:
        return False
    return True
