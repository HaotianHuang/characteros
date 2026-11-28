"""The Fox's side of Write (desktop/write.py), the writing app made for two at once: it reads the
text and where both carets are, and hands over edits, which the app types at the Fox's own caret
while they carry on typing at theirs. Reached through the app's own socket, found by the window's
process, so only that window is touched.
"""
from __future__ import annotations

import json
import os
import random
import socket
from pathlib import Path


def human_gap(typed: str, rng=random) -> int:
    """How long (ms) before its next letter, after the one it just typed, writing at a person's pace rather
    than a machine's: about a letter every seventh of a second, a breath after a comma, a longer one after a
    sentence or a line, and now and then a pause between words, as a word is chosen."""
    gap = min(260.0, max(70.0, rng.gauss(140, 40)))
    if typed in ",;:":
        gap += rng.uniform(250, 550)
    elif typed in ".!?":
        gap += rng.uniform(700, 1500)
    elif typed == "\n":
        gap += rng.uniform(900, 1800)
    elif typed == " " and rng.random() < 0.07:
        gap += rng.uniform(400, 1200)
    return int(gap)


def socket_path(pid: int) -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / f"characteros-write-{int(pid)}.sock"


class Writing:
    """Write's windows, by the process they belong to."""

    def __init__(self, path_for=socket_path, timeout=3.0):
        self.path_for = path_for
        self.timeout = timeout

    def here(self, pid) -> bool:
        """Whether that window is Write's (and so has room for the Fox's caret)."""
        return bool(pid) and self.path_for(pid).exists()

    def _ask(self, pid, what: dict):
        if not self.here(pid):
            return None
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(self.timeout)
                s.connect(str(self.path_for(pid)))
                s.sendall((json.dumps(what) + "\n").encode())
                line = s.makefile("r").readline()
            answer = json.loads(line or "null")
        except (OSError, ValueError):
            return None
        return answer if isinstance(answer, dict) and "error" not in answer else None

    def read(self, pid):
        """{"text", "caret" (theirs), "fox" (its own), "path", "typing"}, or None."""
        return self._ask(pid, {"cmd": "read"})

    def write(self, pid, edits, pace_ms=None, human=False):
        """The edits, typed at its own caret from now on (at a person's pace, with `human`: human_gap).
        {"done": n, "back": [...]}, {"done": 0, "why"} if the words were not there, or None if it could not be reached."""
        ask = {"cmd": "write", "edits": edits}
        if pace_ms is not None:
            ask["pace"] = pace_ms
        if human:
            ask["human"] = True
        return self._ask(pid, ask)

    def typing(self, pid) -> bool:
        """Whether it is still typing there."""
        return bool((self.read(pid) or {}).get("typing"))

    def stop(self, pid):
        return self._ask(pid, {"cmd": "stop"})

    def picture(self, pid, path, after="", caption=""):
        """A picture (a file) into their document, on a line of its own after the paragraph with `after` in it
        (or at the end), `caption` under it. {"done": True, "at"} or {"done": False, "why"}, or None."""
        return self._ask(pid, {"cmd": "picture", "path": str(path), "after": after, "caption": caption})

    def margin(self, pid):
        """Its margin read again (a pencil mark kept for the document just now, chard/margin.py): {"marks": n
        drawn}, or None."""
        return self._ask(pid, {"cmd": "margin"})
