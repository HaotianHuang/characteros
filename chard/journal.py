"""Every action a character attempts, allowed or not, lands here."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path


class Journal:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.entries = []
        self._lock = threading.Lock()  # several characters write here at once
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def keep_file(self, data: bytes, suffix: str):
        """Keep a copy of something sent off the machine (a screenshot) beside the journal,
        so the user can see exactly what it was. Returns where it is, or None in tests."""
        if not self.path:
            return None
        folder = self.path.parent / "sent"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{len(self.entries)}{suffix}"
        target.write_bytes(data)
        return str(target)

    def read(self) -> list:
        """Everything in the journal file, oldest first."""
        if not self.path or not self.path.exists():
            return list(self.entries)
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]

    def last_undoable(self):
        """The most recent action that can be undone and has not been already."""
        rows = self.read()
        undone = {r["args"].get("of") for r in rows if r["action"] == "undo"}
        for row in reversed(rows):
            if row.get("undo") and row["allowed"] and row["ts"] not in undone:
                return row
        return None

    def record(self, character, action, args, allowed, undo=None):
        entry = {
            "ts": time.time(),
            "character": character,
            "action": action,
            "args": args,
            "allowed": allowed,
            "undo": undo,
        }
        with self._lock:
            self.entries.append(entry)
            if self.path:
                with self.path.open("a") as f:
                    f.write(json.dumps(entry) + "\n")
        return entry
