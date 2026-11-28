"""Pictures seen on this computer: when a post holds them and the page does not say what its
pictures show (X calls every one "Image"), the Fox looks at that post on the screen and a small
vision model on this machine (SmolVLM-500M through llama.cpp's llama-mtmd-cli) says what is in it.
Nothing is sent anywhere; the picture itself is not kept, only the sentence.

The model lives in the characters' data folder (vision/, fetched once: see README); without it,
or without llama-mtmd-cli, nothing here does anything.
"""
from __future__ import annotations

import os
import queue
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

MODEL = "SmolVLM-500M-Instruct-Q8_0.gguf"
PROJECTOR = "mmproj-SmolVLM-500M-Instruct-Q8_0.gguf"
ASK = "What is in this image? Answer in one sentence."   # (asked to read the writing too, it made things up: tried 25 Nov)
MOST = 260            # letters of a description kept
WAITING = 3           # pictures waiting their turn, at most (more: the newest are let go; it is only a look)


def folder() -> Path:
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data) / "characteros" / "vision"


def tidy(said: str) -> str:
    """The model's sentence, cleaned: no speaker label, no runaway second paragraph, at most MOST letters."""
    said = re.sub(r"^\s*(assistant|answer)\s*:\s*", "", str(said or ""), flags=re.I).strip()
    said = said.split("\n\n")[0]
    said = " ".join(said.split()).replace("[", "(").replace("]", ")")
    first = re.match(r"(.+?[.!?])(\s|$)", said)
    said = first.group(1) if first else said   # (its first sentence: past it, a small model mostly makes things up)
    if len(said) > MOST:
        cut = said[:MOST]
        said = cut[:cut.rfind(". ") + 1] if ". " in cut else cut.rstrip() + "…"
    return said


class Vision:
    def __init__(self, where: Path | None = None, binary="llama-mtmd-cli", run=subprocess.run, threads=3):
        self.where = Path(where) if where else folder()
        self.binary, self.run, self.threads = binary, run, threads
        self._queue = queue.Queue(maxsize=WAITING)
        self._worker = None
        self.last_ms = 0

    def ready(self) -> bool:
        """The model is here and so is llama.cpp's tool to run it."""
        from shutil import which
        return (self.where / MODEL).exists() and (self.where / PROJECTOR).exists() and bool(
            which(self.binary) or Path(self.binary).exists())

    def describe(self, jpeg: bytes, ask: str = ASK, timeout: float = 90) -> str:
        """One sentence on what the picture shows ("" if it could not be seen). Takes seconds: on a
        thread of its own (later())."""
        if not jpeg:
            return ""
        began = time.monotonic()
        with tempfile.NamedTemporaryFile(suffix=".jpg") as picture:
            picture.write(jpeg)
            picture.flush()
            try:
                done = self.run(["nice", "-n", "10", self.binary, "-m", str(self.where / MODEL), "--mmproj", str(self.where / PROJECTOR),
                                 "--image", picture.name, "-p", ask, "-n", "70", "--temp", "0", "-t", str(self.threads)],
                                capture_output=True, text=True, timeout=timeout)
            except (OSError, subprocess.SubprocessError):
                return ""
        self.last_ms = int((time.monotonic() - began) * 1000)
        return tidy(done.stdout) if done.returncode == 0 else ""

    def later(self, jpeg: bytes, then, ask: str = ASK) -> bool:
        """Described on a thread of its own, one at a time; `then(words, ms)` when done (not called
        if nothing could be seen). False if too many are already waiting."""
        try:
            self._queue.put_nowait((jpeg, then, ask))
        except queue.Full:
            return False
        if self._worker is None:
            self._worker = threading.Thread(target=self._work, daemon=True)
            self._worker.start()
        return True

    def _work(self):
        while True:
            jpeg, then, ask = self._queue.get()
            words = self.describe(jpeg, ask)
            if words:
                try:
                    then(words, self.last_ms)
                except Exception as e:   # noqa: BLE001  (one picture going wrong never stops the next)
                    print(f"vision: {e}")


def item_region(window, viewport_height, top, span, screen=(1280, 720)):
    """Where on the desktop a post is, from where the page says it is (fractions of its viewport):
    (x, y, w, h) in desktop points, or None if it is not there to be seen."""
    if window is None or not viewport_height or span is None or float(span) <= 0.02:
        return None
    page_top = window.y + window.h - viewport_height
    y0 = page_top + float(top or 0) * viewport_height
    y1 = y0 + float(span) * viewport_height
    y0, y1 = max(y0, page_top, 0), min(y1, window.y + window.h, screen[1])
    x0, x1 = max(window.x, 0), min(window.x + window.w, screen[0])
    if y1 - y0 < 40 or x1 - x0 < 40:
        return None
    return int(x0), int(y0), int(x1 - x0), int(y1 - y0)
