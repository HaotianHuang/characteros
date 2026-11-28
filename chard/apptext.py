"""Their writing in a program (not a web page), read and changed directly through the desktop's
accessibility bus (AT-SPI), the way a screen reader reaches it. No keys are pressed and no cursor
moves: the words are found in the program's own text and changed where they are, anywhere in
it, all at once. (In a web page the browser extension does the same: extension/background.js,
editInPage.)

Only the window's own program is touched (matched by its process), never a box for a secret.
"""
from __future__ import annotations

import re
import time

MAX_NODES = 4000      # how far it looks through a program's insides for its text


def _atspi():
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        return Atspi
    except (ImportError, ValueError, AttributeError):
        return None


def _nearest(text: str, find: str, near=None) -> int:
    """Where `find` is in `text`: the one nearest `near` (an undo whose words have moved since: theirs typed in
    before them), else the first. -1 if nowhere. Never simply the first when it knows where its own were: the
    same words of theirs earlier on are not its to change."""
    best = text.find(find)
    if best < 0 or not isinstance(near, int):
        return best
    i = text.find(find, best + 1)
    while i >= 0:
        if abs(i - near) < abs(best - near):
            best = i
        i = text.find(find, i + 1)
    return best


def apply_to(text: str, edits: list):
    """The edits made to `text`, in order, as offsets: [(start, end, put, find)], and the text after.
    `find` "" is the very end; an edit with "at" is tried at that offset first (an undo); one with
    "after" puts what it puts just after those words, wherever they are by then (nothing is taken out)."""
    out = []
    for e in edits:
        find, put = str(e.get("find") or ""), str(e.get("put") or "")
        at, after = e.get("at"), str(e.get("after") or "")
        if after:
            found = text.find(after)
            if found < 0:
                continue
            start, find = found + len(after), ""
        elif isinstance(at, int) and 0 <= at <= len(text) and text[at:at + len(find)] == find:
            start = at
        elif not find:
            start = len(text)
        else:
            start = _nearest(text, find, at)
            if start < 0:
                continue
        put = _spaced(text, start, find, put)
        out.append((start, start + len(find), put, find))
        text = text[:start] + put + text[start + len(find):]
    return out, text


def _spaced(text, start, find, put):
    """Words of its own put in straight after theirs ("…about." + "The heron…") get the space between them
    that a person would type; nothing is added before punctuation, or where there is a space already."""
    if find or not put or start <= 0 or text[start - 1].isspace() or put[0].isspace() or put[0] in ".,;:!?)]}'\"…":
        return put
    return " " + put


def pieces(put: str):
    """What it types at a time: a word and the space after it (Act II, two-player)."""
    return re.findall(r"\S+\s*|\s+", put)


def pause_after(piece: str, pace_ms: float) -> float:
    """How long it takes over a word, in seconds: a person's pace, a breath after a comma or a stop."""
    return (pace_ms * len(piece) + (260 if re.search(r"[.!?]\s*$", piece) else 120 if re.search(r"[,;:]\s*$", piece) else 0)) / 1000


def _found_again(text, at, written, reach=400, tails=(24, 12, 6)):
    """Where its own words (`written`) end now: at `at` if they are still just before it, else the
    nearest place they are found (their writing moved them). None if they are not there at all."""
    if not written or text[max(0, at - len(written)):at] == written:
        return min(at, len(text))
    for n in tails:   # (shorter and shorter: they may have written right up against its words)
        tail = written[-n:]
        best, k = None, text.find(tail, max(0, at - reach))
        while 0 <= k <= at + reach:
            if best is None or abs(k + len(tail) - at) < abs(best - at):
                best = k + len(tail)
            k = text.find(tail, k + 1)
        if best is not None:
            return best
        if len(written) <= n:
            break
    return None


def _split_word(text, at, written, piece, most=6):
    """Its word, gone in a few letters early, inside its own words: where it starts, or None."""
    for k in range(1, min(most, len(written)) + 1):
        joined = written[:-k] + piece + written[-k:]
        for n in (24, 12):
            tail = joined[-(n + len(piece)):]
            found = _found_again(text, at + len(piece) + k, tail, tails=(len(tail),))
            if found is not None:
                return found - k - len(piece)
    return None


def _landed_late(text, at, written, piece, follow, most=6):
    """Its word, gone in a few letters late (they took letters out earlier in the text meanwhile), inside the
    words that followed its place (`follow`): where it starts, or None."""
    lead = written[-12:]
    for k in range(1, min(most, len(follow)) + 1):
        joined = lead + follow[:k] + piece + follow[k:k + 12]
        found = _nearest(text, joined, at - len(lead))
        if found >= 0 and abs(found + len(lead) - at) <= 400:
            return found + len(lead) + k
    return None


class AppText:
    """The text box of a program's window, through AT-SPI."""

    def __init__(self, atspi=None):
        self._atspi = atspi

    @property
    def atspi(self):
        if self._atspi is None:
            self._atspi = _atspi() or False
        return self._atspi or None

    def _box(self, pid):
        """The program's text box: the focused one, else the biggest; and whether it is a secret.
        (None, False) if there is none to be had."""
        A = self.atspi
        if A is None or not pid:
            return None, False
        try:
            desktop = A.get_desktop(0)
            apps = [desktop.get_child_at_index(i) for i in range(desktop.get_child_count())]
        except Exception:   # (no accessibility bus: GLib.Error and friends)
            return None, False
        best, best_size, focused, seen = None, -1, None, 0
        for app in apps:
            try:
                if app is None or app.get_process_id() != pid:
                    continue
            except Exception:
                continue
            stack = [app]
            while stack and seen < MAX_NODES:
                node = stack.pop()
                seen += 1
                try:
                    if node.get_editable_text_iface() is not None and node.get_text_iface() is not None:
                        states = node.get_state_set()
                        if states.contains(A.StateType.SHOWING) and states.contains(A.StateType.EDITABLE):
                            if node.get_role() == A.Role.PASSWORD_TEXT:
                                if states.contains(A.StateType.FOCUSED):
                                    return node, True
                                continue
                            size = A.Text.get_character_count(node)
                            if states.contains(A.StateType.FOCUSED):
                                focused = node
                            if size > best_size:
                                best, best_size = node, size
                    stack.extend(node.get_child_at_index(i) for i in range(min(node.get_child_count(), 400)))
                except Exception:
                    continue
        return focused or best, False

    def read(self, pid):
        """All the text in it, or None."""
        node, secret = self._box(pid)
        if node is None or secret:
            return None
        try:
            return self.atspi.Text.get_text(node, 0, self.atspi.Text.get_character_count(node))
        except Exception:
            return None

    def apply(self, pid, edits):
        """Make the edits in it. {"done": n, "back": [edits that undo it]}; {"done": -1} for a box
        for a secret; {"done": 0, "why"} if they could not be made; None if there is no reaching it."""
        node, secret = self._box(pid)
        if secret:
            return {"done": -1}
        if node is None:
            return None
        A = self.atspi
        try:
            text = A.Text.get_text(node, 0, A.Text.get_character_count(node))
            made, _after = apply_to(text, edits)
            for start, end, put, _find in made:
                if end > start:
                    A.EditableText.delete_text(node, start, end)
                if put:
                    A.EditableText.insert_text(node, start, put, len(put.encode()))   # (a length in bytes; offsets in letters)
        except Exception as e:
            return {"done": 0, "why": f"it wouldn't take it ({type(e).__name__})"}
        if not made:
            return {"done": 0, "why": "I couldn't find those words in it"}
        back = [{"find": put, "put": find, "at": start} for start, _end, put, find in reversed(made)]
        return {"done": len(made), "back": back}

    def where(self, node, offset):
        """Where a place in its text is in its window: (x, y, height) from the window's top left, or None.
        (Under Wayland a program knows only its own window: "screen" places are in it.)"""
        A = self.atspi
        try:
            count = A.Text.get_character_count(node)
            if offset < count:
                r = A.Text.get_character_extents(node, offset, A.CoordType.WINDOW)
                return (r.x, r.y, r.height) if r.height > 0 else None
            if offset > 0:
                r = A.Text.get_character_extents(node, offset - 1, A.CoordType.WINDOW)
                return (r.x + r.width, r.y, r.height) if r.height > 0 else None
        except Exception:
            pass
        return None

    def _put_word(self, node, text_now, at, written, piece, tries=4):
        """One word of its own in, just after what it has written so far (`written`, ending at `at`), while
        they may be writing too. Where it ends, or None if its words are lost (they rewrote them).

        No program offers to insert at a place that moves with the text, so it reads, inserts, and reads
        again: a letter of theirs that went in earlier in the text between the reading and the inserting
        puts its word one letter early, into its own words; it is taken out there and put in again."""
        A = self.atspi
        n = len(piece)
        for _ in range(tries):
            before = text_now()
            at = _found_again(before, at, written)
            if at is None:
                return None
            follow = before[at:at + 18]
            A.EditableText.insert_text(node, at, piece, len(piece.encode()))   # (a length in bytes; offsets in letters)
            text = text_now()
            # Whole: its word, and some of its own words just before it (the word alone, if it is a long one,
            # would be found wherever it went in).
            whole = _found_again(text, at + n, written + piece, tails=(24 + n, 12 + n))
            if whole is not None:
                return whole
            wrong = _split_word(text, at, written, piece)   # (a letter early: inside its own words)
            if wrong is None:
                wrong = _landed_late(text, at, written, piece, follow)   # (a letter late: inside theirs after it)
            if wrong is None:   # (theirs right up against it: it cannot tell, so it goes on after its word)
                return _found_again(text, at + n, written + piece)
            A.EditableText.delete_text(node, wrong, wrong + n)
        return None

    def write_beside(self, pid, edits, pace_ms=28, show=None, stop=None, sleep=time.sleep):
        """Two-player in a program (Act II): the edits typed in a word at a time at a person's pace, at a
        place of its own, while they go on writing at theirs; their caret is never moved (the text is put
        in where it goes, not typed through their keys). `show(place or None)` is told where its own caret
        is as it goes, for the overlay to draw; `stop()` true and it stops between words. As apply()."""
        node, secret = self._box(pid)
        if secret:
            return {"done": -1}
        if node is None:
            return None
        A = self.atspi
        show = show or (lambda place: None)
        text_now = lambda: A.Text.get_text(node, 0, A.Text.get_character_count(node))
        back, done = [], 0
        try:
            for edit in edits:
                made, _after = apply_to(text_now(), [edit])
                if not made:
                    continue
                start, end, put, find = made[0]
                lead = text_now()[max(0, start - 12):start]   # (the words just before its place: where it is, if theirs move it)
                if end > start:
                    A.EditableText.delete_text(node, start, end)
                at, written = start, ""
                show(self.where(node, at))
                for piece in pieces(put):
                    if stop is not None and stop():
                        break
                    got = self._put_word(node, text_now, at, lead + written, piece)
                    if got is None:   # (they rewrote its words meanwhile: it stops there)
                        break
                    at = got
                    written += piece
                    show(self.where(node, at))
                    sleep(pause_after(piece, pace_ms))
                back.insert(0, {"find": written, "put": find, "at": at - len(written)})
                done += 1
                if stop is not None and stop():
                    break
        except Exception as e:
            return {"done": 0, "why": f"it wouldn't take it ({type(e).__name__})"}
        finally:
            show(None)
        if not done:
            return {"done": 0, "why": "I couldn't find those words in it"}
        return {"done": done, "back": back}
