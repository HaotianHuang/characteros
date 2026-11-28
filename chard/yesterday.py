"""The night (Act III): in the morning, your cursor waits in yesterday's sentence.

While they write in Write (desktop/write.py), where their caret is gets noted now and then: the file,
the offset, and the sentence it sits in. When they come back after a night away (five hours or more),
Write opens that file again with their caret in that very sentence, found by its words if the text
has moved since, and the sentence lit for a moment. Nothing to ask for, nothing said: the work is
where they left it.

Kept on this computer only, beside the rest of the Fox's state.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

AWAY = float(os.environ.get("CHARACTEROS_YESTERDAY_AFTER", 5 * 3600))   # away this long: a night, not a coffee
ENDS = ".!?"


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "yesterday.json"


def sentence_at(text: str, caret: int):
    """(the sentence the caret is in, how far into it the caret is). A sentence runs from just after
    the last full stop (or line break) before the caret to its next full stop (or line end)."""
    caret = max(0, min(int(caret), len(text)))
    start = max(max(text.rfind(c, 0, caret) for c in ENDS + "\n") + 1, 0)
    while start < caret and text[start] in " \t":
        start += 1
    ends = [i for i in (text.find(c, caret) for c in ENDS) if i >= 0]
    line_end = text.find("\n", caret)
    end = min(ends) + 1 if ends else len(text)
    if line_end >= 0:
        end = min(end, line_end)
    return text[start:end].strip(), caret - start


class Yesterday:
    def __init__(self, path=None, clock=time.time):
        self.path, self.clock = Path(path) if path else default_path(), clock
        try:
            self.kept = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.kept = {}
        self._saved_at = 0.0

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fresh = self.path.with_suffix(".tmp")
            fresh.write_text(json.dumps(self.kept, ensure_ascii=False))
            fresh.replace(self.path)
            self._saved_at = self.clock()
        except OSError:
            pass

    def note(self, shown) -> bool:
        """What Write shows now ({"text", "caret", "path"}, from chard/writing.Writing.read): kept, if it is a
        file of theirs. True if kept."""
        if not shown or not shown.get("path") or not os.path.isfile(shown["path"]):
            return False
        text = shown.get("text") or ""
        sentence, within = sentence_at(text, int(shown.get("caret") or 0))
        now = self.clock()
        fresh = {"path": shown["path"], "caret": int(shown.get("caret") or 0), "sentence": sentence[:400], "within": within}
        moved = any(self.kept.get(k) != v for k, v in fresh.items())
        self.kept = {**fresh, "at": now}
        if moved or now - self._saved_at >= 120:   # (where they are, as it changes; and that they are still at it, now and then)
            self._save()
        return True

    def waiting(self):
        """Where their caret should wait this morning, or None: kept from before a night away, not yet
        waited in, and the file still there."""
        kept = self.kept
        if not kept.get("path") or kept.get("waited") or self.clock() - float(kept.get("at", 0)) < AWAY:
            return None
        return dict(kept) if os.path.isfile(kept["path"]) else None

    def waited(self):
        self.kept["waited"] = self.clock()
        self._save()

    @staticmethod
    def command(kept, python="python3", write=None):
        """The command that opens Write at it."""
        write = write or str(Path(__file__).resolve().parents[1] / "desktop" / "write.py")
        command = [python, write, kept["path"], "--caret", str(int(kept.get("caret", 0)))]
        if kept.get("sentence"):
            command += ["--sentence", kept["sentence"], "--within", str(int(kept.get("within", 0)))]
        return command
