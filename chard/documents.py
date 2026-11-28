"""The words of a document open in the browser that no page script can read: a PDF, which the
browser shows in its own viewer. The extension says when a tab's page is one (from what the
server said it was: extension/background.js); its words are then read here, apart, the way the
library reads a paper saved on this computer (pdftotext), so a question about it is answered from
its words and not from a picture of the screen.

A PDF on this computer (file://) is read where it is. One on the web is fetched again, by its
address alone: no cookies, nothing of theirs is sent, and never from a private host (mail, a bank,
a sign-in; chard/runtime.is_private). Kept in memory only, for the last few documents.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import urllib.request
from collections import OrderedDict
from urllib.parse import quote, unquote, urlsplit

MAX_BYTES = 40_000_000    # a document larger than this is not fetched
MAX_TEXT = 200_000        # characters of it kept
PAGES = 80                # pages of it read
KEEP = 6                  # documents kept in memory


def file_url(path: str) -> str:
    """The address of a file on this computer, as the reader takes one."""
    return "file://" + quote(str(path))


def looks_like_a_document(url: str) -> bool:
    path = urlsplit(url or "").path.lower()
    return path.endswith(".pdf")


class Documents:
    def __init__(self, private=None, fetch=None, extract=None):
        if private is None:
            from .runtime import is_private
            private = is_private
        self.private = private
        self.fetch = fetch or self._fetch
        self.extract = extract or self._extract
        self._kept = OrderedDict()      # url -> text ("" when it could not be read)
        self._reading = {}              # url -> threading.Event, while it is being read
        self._lock = threading.Lock()

    def text(self, url: str, wait: float = 8.0) -> str:
        """Its words ("" if it cannot be read: private, too big, not a PDF, no network). Waits up
        to `wait` seconds for a reading already under way, or that this starts."""
        with self._lock:
            if url in self._kept:
                self._kept.move_to_end(url)
                return self._kept[url]
        self.read_soon(url)
        with self._lock:
            done = self._reading.get(url)
        if done is not None:
            done.wait(wait)
        with self._lock:
            return self._kept.get(url, "")

    def read_soon(self, url: str):
        """Start reading it in the background (it was just opened: by the time they ask, it is read)."""
        with self._lock:
            if url in self._kept or url in self._reading:
                return
            done = self._reading[url] = threading.Event()
        threading.Thread(target=self._read, args=(url, done), daemon=True).start()

    def _read(self, url, done):
        try:
            text = self._words(url)
        except Exception:
            text = ""
        with self._lock:
            self._kept[url] = text
            while len(self._kept) > KEEP:
                self._kept.popitem(last=False)
            self._reading.pop(url, None)
        done.set()

    def _words(self, url):
        parts = urlsplit(url)
        if parts.scheme == "file":
            path = unquote(parts.path)
            return self.extract(path) if os.path.isfile(path) and os.path.getsize(path) <= MAX_BYTES else ""
        if parts.scheme not in ("http", "https") or self.private((parts.hostname or "").lower()):
            return ""
        data = self.fetch(url)
        if not data or not data.startswith(b"%PDF"):
            return ""
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(data)
            f.flush()
            return self.extract(f.name)

    @staticmethod
    def _fetch(url):
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux) CharacterOS-reader"})
        with urllib.request.urlopen(request, timeout=15) as answer:
            if int(answer.headers.get("Content-Length") or 0) > MAX_BYTES:
                return b""
            data = answer.read(MAX_BYTES + 1)
            return data if len(data) <= MAX_BYTES else b""

    @staticmethod
    def _extract(path):
        try:
            out = subprocess.run(["pdftotext", "-l", str(PAGES), "-q", "-enc", "UTF-8", path, "-"], capture_output=True, timeout=40)
        except (OSError, subprocess.SubprocessError):
            return ""
        if out.returncode != 0:
            return ""
        return out.stdout.decode("utf-8", "replace").replace("\f", "\n\n").strip()[:MAX_TEXT]   # (a new page: a blank line)
