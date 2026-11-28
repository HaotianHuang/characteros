"""The library: everything you have read on this computer, kept on this computer.

An application can remember what you did inside it. The system can remember what you read
anywhere: the browser is its own, so when you have stayed on a page long enough to have read
it, the text of the page is filed here, in a database on your own disk, where it can be
searched in an instant years later. Your own writing is filed too, each time it is saved.

It is what gives the companion a memory worth the name. When you say something, the few
passages from your own reading that bear on it are put in front of it ("you read the
opposite in March, in..."), and "where did I read that?" has an answer.

  python3 -m chard.library search tattered ruins     look something up
  python3 -m chard.library list                      what is in it

Nothing here leaves the machine by itself. A passage goes to the AI service only as part of
a question you put to the companion, and is written to the journal first like everything else.
"""
from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

WORDS = re.compile(r"[^\W\d_]{3,}", re.UNICODE)
# Words that say nothing about what a passage is about.
COMMON = frozenset("""the and for that this with from have has had are was were been being not but you your they them their
what when where which who whom whose why how there here then than into onto over under about above below after before again
also just only very much more most some any each every other another such same own too can could would should will shall may
might must does did done doing its it's i'm i've don't didn't isn't aren't make makes made think thinks thought know known
really actually something anything nothing thing things one two way ways yes because while these those our out off get got
tell say said says like want need use used using see seen look read reading page article this's argue interesting""".split())
MAX_TEXT = 200_000   # letters of one page or file: a long essay, not a whole site


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "library.db"


def keywords(text: str, limit: int = 8) -> list:
    """The words of a remark worth looking up: the longer and rarer ones, in order."""
    seen, found = set(), []
    for word in WORDS.findall(str(text).lower()):
        if word not in COMMON and word not in seen:
            seen.add(word)
            found.append(word)
    return sorted(found, key=len, reverse=True)[:limit]


class Library:
    def __init__(self, path=None, clock=time.time):
        self.clock = clock
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path) if path else ":memory:", check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS texts (id INTEGER PRIMARY KEY, kind TEXT, title TEXT, source TEXT UNIQUE, "
                        "first REAL, last REAL, times INTEGER)")
        self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(title, body, tokenize='porter unicode61')")
        self.db.commit()

    def file_away(self, kind: str, title: str, source: str, text: str) -> bool:
        """Keep a page ("read") or a document of theirs ("wrote"). The same source again
        replaces what was kept and counts as another visit. False if there was nothing to keep."""
        text = " ".join(str(text).split())[:MAX_TEXT]
        title = " ".join(str(title).split())[:200]
        if len(text) < (8 if kind == "searched" else 80) or not source:   # (a search is a few words)
            return False
        now = self.clock()
        with self.db:
            row = self.db.execute("SELECT id FROM texts WHERE source = ?", (source,)).fetchone()
            if row:
                self.db.execute("UPDATE texts SET title = ?, last = ?, times = times + 1 WHERE id = ?", (title, now, row[0]))
                self.db.execute("DELETE FROM words WHERE rowid = ?", (row[0],))
                rowid = row[0]
            else:
                rowid = self.db.execute("INSERT INTO texts (kind, title, source, first, last, times) VALUES (?, ?, ?, ?, ?, 1)",
                                        (kind, title, source, now, now)).lastrowid
            self.db.execute("INSERT INTO words (rowid, title, body) VALUES (?, ?, ?)", (rowid, title, text))
        return True

    def amend(self, source: str, text: str) -> bool:
        """What was kept from `source`, said better (a picture in it described): not another visit."""
        text = " ".join(str(text).split())[:MAX_TEXT]
        with self.db:
            row = self.db.execute("SELECT id, title FROM texts WHERE source = ?", (source,)).fetchone()
            if not row or not text:
                return False
            self.db.execute("DELETE FROM words WHERE rowid = ?", (row[0],))
            self.db.execute("INSERT INTO words (rowid, title, body) VALUES (?, ?, ?)", (row[0], row[1], text))
        return True

    def count(self) -> int:
        return self.db.execute("SELECT count(*) FROM texts").fetchone()[0]

    def search(self, query: str, limit: int = 4, apart_from: str = "") -> list:
        """The passages that bear on `query`, best first:
        [{"title", "source", "kind", "when" (e.g. "Tue 17 Nov"), "passage"}].
        `apart_from` leaves out one source: the page they are looking at already."""
        terms = keywords(query)
        if not terms:
            return []
        match = " OR ".join(f'"{t}"' for t in terms)
        try:
            rows = self.db.execute(
                "SELECT t.kind, t.title, t.source, t.last, snippet(words, 1, '', '', ' ... ', 48) "
                "FROM words JOIN texts t ON t.id = words.rowid WHERE words MATCH ? AND t.source != ? "
                "ORDER BY bm25(words, 4.0, 1.0) LIMIT ?", (match, apart_from, limit)).fetchall()
        except sqlite3.Error:
            return []
        return [{"kind": kind, "title": title, "source": source, "when": time.strftime("%a %d %b", time.localtime(last)),
                 "passage": passage} for kind, title, source, last, passage in rows]

    def recent(self, limit: int = 20) -> list:
        rows = self.db.execute("SELECT kind, title, source, last, times FROM texts ORDER BY last DESC LIMIT ?", (limit,)).fetchall()
        return [{"kind": k, "title": t, "source": s, "when": time.strftime("%a %d %b %H:%M", time.localtime(last)), "times": n}
                for k, t, s, last, n in rows]

    def visits(self, source: str) -> int:
        row = self.db.execute("SELECT times FROM texts WHERE source = ?", (source,)).fetchone()
        return row[0] if row else 0


def landing_words(passage: str, query: str, most: int = 7) -> str:
    """A few consecutive words of a kept passage, the run that bears most on what they said, to
    open the page at: the browser scrolls to them and lights them up. "" if nothing will do.
    (Only whole words, from inside one stretch of the snippet: what is between its " ... ".)"""
    wanted = {k[:5] if len(k) > 5 else k for k in keywords(query)}   # (the start of a word: "herons" finds "heron")
    best, best_score = "", 0
    for piece in str(passage).split(" ... "):
        words = piece.split()
        for i in range(len(words)):
            for n in range(min(most, len(words) - i), 3, -1):
                run = words[i:i + n]
                if any(w[-1:] in ".!?" for w in run[:-1]):
                    continue   # (within one sentence: a run across two may cross from one paragraph to the next)
                score = sum(1 for w in run if any(k in w.lower() for k in wanted))
                if score > best_score or (score == best_score and score and n > len(best.split())):
                    best, best_score = " ".join(run), score
    return best.strip(" ,;:-–—\"'“”‘’()[]") if best_score else ""


def at_words(url: str, words: str) -> str:
    """The address of a web page opened at these words (a text fragment, which Chromium scrolls
    to and highlights), or the address as it was if it is not a web page or there are none."""
    if not words or not str(url).startswith(("http://", "https://")) or "#:~:" in url:
        return url
    from urllib.parse import quote

    def part(text):   # ("-", "," and "&" mean something in a text fragment: written out)
        return quote(text, safe="").replace("-", "%2D")
    words = " ".join(str(words).split())
    if len(words.split()) > 8:   # (a long passage: its first and last few words, and whatever is between)
        parts = words.split()
        directive = part(" ".join(parts[:4])) + "," + part(" ".join(parts[-4:]))
    else:
        directive = part(words)
    return f"{url}{':~:' if '#' in url else '#:~:'}text={directive}"


def documents(home=None, since: float = 0.0, limit: int = 12) -> list:
    """Their own writing: plain-text files in their folders changed since then, newest first."""
    home = Path(home or os.path.expanduser("~"))
    found = []
    for folder in (home, home / "Documents", home / "Downloads", home / "Stories", home / "Notes", home / "Desktop"):
        try:
            entries = list(folder.iterdir())
        except OSError:
            continue
        for path in entries:
            try:
                if path.is_file() and not path.name.startswith(".") and path.suffix.lower() in ("", ".txt", ".md", ".org", ".tex", ".rst", ".pdf") \
                        and 80 <= path.stat().st_size <= (40_000_000 if path.suffix.lower() == ".pdf" else 2_000_000) \
                        and path.stat().st_mtime > since:
                    found.append(path)
            except OSError:
                continue
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)[:limit]


def read_document(path) -> str:
    if str(path).lower().endswith(".pdf"):   # a paper they saved: its words, if the system can get at them
        try:
            out = subprocess.run(["pdftotext", "-l", "60", "-q", str(path), "-"], capture_output=True, timeout=30)
            return out.stdout.decode("utf-8", "replace")[:MAX_TEXT] if out.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""
    try:
        raw = Path(path).read_bytes()[:MAX_TEXT * 2]
    except OSError:
        return ""
    if b"\x00" in raw[:4000]:
        return ""  # not writing: a picture, a program
    return raw.decode("utf-8", "replace")


if __name__ == "__main__":
    shelf = Library(default_path())
    if len(sys.argv) > 2 and sys.argv[1] == "search":
        for hit in shelf.search(" ".join(sys.argv[2:]), limit=8):
            print(f"{hit['when']}  {hit['title']}\n    {hit['source']}\n    {hit['passage']}\n")
    else:
        for row in shelf.recent(40):
            print(f"{row['when']}  {row['kind']:<5} x{row['times']}  {row['title']}  ({row['source']})")
