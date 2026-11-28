"""The night's digestion: once a night the Fox thinks over the day with the AI (Claude), from what
CharacterOS kept of it (chard/context.py, the shorter export), and comes away with what it would
otherwise lose: the claims they read, the people in it, the ideas they were turning over, where
today went against something they had thought before, and a model of them it keeps up to date.

The model of them is theirs to read and change, line by line, on the memory page: a line they
wrote or changed is theirs, and the night never changes or drops it. The Fox has it in mind when
they ask it something. What was sent each night is in the journal, as everything sent is.

Not for a child (no browser sense, no digestion). No guesses at health, politics, religion,
sexuality or money unless they said so themselves.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

ABOUT = {"working_on": "What you're working on", "interests": "What you're into", "people": "People in your life and reading",
         "ideas": "Ideas you're turning over", "how_you_think": "How you think and work", "open_questions": "Questions you've left open"}
MOST_LINES = 60
MOST_SENT = 60000      # letters of the day sent, at most
DAY_ENDS = 4           # the day being digested ends at four in the morning

ASK = """You are the Fox, a quiet companion that lives on a grown-up's computer. Each night you think over
their day, from what the computer kept of it (`day`: Markdown: the pages they read, the posts that
held them, what they searched for, what they asked you and what you answered). You keep a model of
them (`model`): short lines about what they are working on, into, who is in their life and their
reading, ideas they are turning over, how they think and work, questions they have left open.
Lines marked "yours": true were written by them: never change or drop those, and take them as true.

Reply with one JSON object and nothing else:
{"morning": "<two plain sentences for the morning: what yesterday was really about>",
 "claims": [{"claim": "<a claim they read that is worth remembering, in a sentence>", "from": "<the post, page or person>"}],
 "people": [{"name": "<a person in their day>", "who": "<who they are, in a few words>", "why": "<why they came up>"}],
 "ideas": ["<an idea they seemed to be turning over, in a sentence>"],
 "against_before": [{"before": "<what they or the model held before>", "now": "<what today said>", "about": "<a few words>"}],
 "model": [{"id": "<the id of a line it updates, or null for a new one>", "about": "working_on|interests|people|ideas|how_you_think|open_questions",
            "text": "<the line, one short sentence, about them, in the second person>", "drop": false}],
 "quiz": [{"q": "<a question they might well ask you tomorrow about today, in their own loose words, as people do
                 ('that post about someone's dad', 'the thing I searched for last night')>",
           "a": "<its answer, from the day>", "key": ["<one to three words any right answer must contain>"]}],
 "tomorrow": [{"guess": "<what they will likely do, read or look into tomorrow>", "key": ["<one to three words that would show it>"]}]}

Exactly 5 quiz questions and 3 guesses for tomorrow (keys: plain words from the day, names best).
At most 8 claims, 8 people, 5 ideas, 3 against_before and 8 changes to the model; fewer is better
than padding. Only what the day shows: never guess at their health, politics, religion, sexuality or
money unless they said it themselves. A post that merely passed by them is not an interest; what
held them, what they searched for and what they asked about are. Drop a model line (drop: true,
with its id) only when the day plainly shows it is no longer so."""


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "characteros"


def day_of(now: float) -> str:
    """The day the night after it digests: before four in the morning, it is still yesterday."""
    return time.strftime("%Y-%m-%d", time.localtime(now - DAY_ENDS * 3600))


def day_end(day: str) -> float:
    y, m, d = (int(x) for x in day.split("-"))
    return time.mktime((y, m, d + 1, DAY_ENDS, 0, 0, 0, 0, -1))


class Model:
    """The model of them, kept in model-of-you.json beside the journal."""

    def __init__(self, path: Path | None = None, clock=time.time):
        self.path, self.clock = Path(path) if path else state_dir() / "model-of-you.json", clock
        self._lock = threading.Lock()
        try:
            kept = json.loads(self.path.read_text())
        except (OSError, ValueError):
            kept = {}
        self.lines = [ln for ln in kept.get("lines", []) if isinstance(ln, dict) and ln.get("text")]
        self.digested = kept.get("digested", {})

    def save(self):
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"lines": self.lines, "digested": self.digested}, ensure_ascii=False, indent=1))
            os.replace(tmp, self.path)

    def line(self, id_):
        return next((ln for ln in self.lines if ln["id"] == id_), None)

    def write(self, id_: str, text: str, about: str = "") -> dict | None:
        """Their own line: a new one (no id), or one of the Fox's changed (it becomes theirs). Empty: removed."""
        text = " ".join(str(text or "").split())[:300]
        if id_:
            found = self.line(id_)
            if found is None:
                return None
            if not text:
                self.lines.remove(found)
                self.save()
                return found
            found.update(text=text, yours=True, changed=self.clock())
        else:
            if not text:
                return None
            found = {"id": secrets.token_hex(4), "about": about if about in ABOUT else "how_you_think", "text": text,
                     "yours": True, "since": self.clock()}
            self.lines.append(found)
        self.save()
        return found

    def remove(self, id_: str) -> bool:
        found = self.line(id_)
        if found is None:
            return False
        self.lines.remove(found)
        self.save()
        return True

    def clear(self) -> int:
        n = len(self.lines)
        self.lines = []
        self.save()
        return n

    def take(self, changes: list, day: str) -> list:
        """The night's changes to the model, as far as they may go: never one of theirs. What changed."""
        done = []
        for c in changes[:12] if isinstance(changes, list) else []:
            if not isinstance(c, dict):
                continue
            found = self.line(str(c.get("id") or "")) if c.get("id") else None
            text = " ".join(str(c.get("text") or "").split())[:300]
            if found is not None and found.get("yours"):
                continue
            if c.get("drop"):
                if found is not None:
                    self.lines.remove(found)
                    done.append({"dropped": found["text"]})
                continue
            if not text:
                continue
            if found is not None:
                if found["text"] != text:
                    done.append({"was": found["text"], "now": text})
                    found.update(text=text, changed=self.clock(), day=day)
            elif not any(ln["text"].lower() == text.lower() for ln in self.lines):
                about = str(c.get("about") or "")
                self.lines.append({"id": secrets.token_hex(4), "about": about if about in ABOUT else "interests", "text": text,
                                   "yours": False, "since": self.clock(), "day": day})
                done.append({"new": text})
        theirs = [ln for ln in self.lines if ln.get("yours")]
        others = [ln for ln in self.lines if not ln.get("yours")]
        self.lines = theirs + others[-max(0, MOST_LINES - len(theirs)):]
        return done

    def brief(self, most=1800) -> list:
        """The model, short, to have in mind in a turn: ["What you're working on: …", …]."""
        out, size = [], 0
        for about, title in ABOUT.items():
            lines = [ln["text"] for ln in self.lines if ln.get("about") == about]
            if lines:
                said = f"{title}: " + " / ".join(lines)
                if size + len(said) > most:
                    break
                out.append(said)
                size += len(said)
        return out


class Digestion:
    """When the night comes, the day thought over (once); the nights kept in digests/<day>.json."""

    def __init__(self, model: Model, state: Path | None = None, clock=time.time):
        self.model, self.clock = model, clock
        self.state = Path(state) if state else model.path.parent
        self.folder = self.state / "digests"
        self.busy = False

    def due(self, away: bool) -> str | None:
        """The day to think over now, or None: once for each day, after four the next morning, while
        they are away (or, if the computer slept through the night, the morning after, any time)."""
        now = self.clock()
        day = day_of(now - 86400)   # (the last whole day: it ended at four this morning)
        if self.busy or day in self.model.digested or (self.folder / f"{day}.json").exists():
            return None
        at = time.localtime(now)
        return day if away or at.tm_hour >= 7 else None

    def digest(self, brain, day: str, journal=None) -> dict | None:
        """The day thought over with the AI. The night's findings, or None (nothing kept that day, or no answer)."""
        from .context import export
        end = day_end(day)
        text = export("day", self.state, now=end, brief=True, thoughts=False)
        if "Nothing was kept from this time." in text and "## In its library" not in text:
            self.model.digested[day] = self.clock()   # (an empty day: nothing to think over, and not asked again)
            self.model.save()
            return None
        sent = {"day": text[:MOST_SENT], "model": [{k: ln[k] for k in ("id", "about", "text") if k in ln} | {"yours": bool(ln.get("yours"))}
                                                   for ln in self.model.lines]}
        reply = None
        if brain is not None and not getattr(brain, "disabled", False):
            try:
                reply = brain.think(ASK, f"Think over their day, {day}.", sent, effort="medium", max_tokens=6000, timeout=180)
            except Exception as e:   # (no answer tonight: tried again tomorrow night)
                print(f"digest: {type(e).__name__}: {e}", flush=True)
        found = parsed(reply)
        if journal is not None:
            journal.record("fox", "digested", {"day": day, "sent_to_cloud": {"letters": len(sent["day"]), "model_lines": len(sent["model"])},
                                               "reply": str(reply or "")[:4000]}, found is not None)
        if found is None:
            return None
        found["changed"] = self.model.take(found.get("model", []), day)
        found.pop("model", None)
        found["quiz"] = quizzed(found.get("quiz", []), self.state, self.model)
        found["score"] = score(found["quiz"])
        before = self.night_before(day)
        if before is not None and before.get("tomorrow"):   # (last night's guesses, against the day that came)
            before["tomorrow"] = foreseen(before["tomorrow"], text)
            before["foresight"] = score(before["tomorrow"])
            (self.folder / f"{before['day']}.json").write_text(json.dumps(before, ensure_ascii=False, indent=1))
        found.update(day=day, at=self.clock())
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{day}.json").write_text(json.dumps(found, ensure_ascii=False, indent=1))
        self.model.digested[day] = self.clock()
        self.model.save()
        return found

    def later(self, brain, day: str, journal=None, then=None):
        """On a thread of its own (it takes a minute): `then(found)` when done."""
        self.busy = True

        def work():
            try:
                found = self.digest(brain, day, journal)
                if then is not None and found is not None:
                    then(found)
            finally:
                self.busy = False
        threading.Thread(target=work, daemon=True).start()

    def nights(self, most=60) -> list:
        """The nights kept, newest first: [{"day", "morning", "claims", "people", "ideas", "against_before", "changed"}]."""
        out = []
        for path in sorted(self.folder.glob("*.json"), reverse=True)[:most]:
            try:
                out.append(json.loads(path.read_text()))
            except (OSError, ValueError):
                continue
        return out

    def night_before(self, day: str) -> dict | None:
        y, m, d = (int(x) for x in day.split("-"))
        before = time.strftime("%Y-%m-%d", time.localtime(time.mktime((y, m, d - 1, 12, 0, 0, 0, 0, -1))))
        try:
            return json.loads((self.folder / f"{before}.json").read_text())
        except (OSError, ValueError):
            return None

    def forget(self, day: str) -> bool:
        path = self.folder / f"{Path(day).name}.json"
        if re.fullmatch(r"\d{4}-\d\d-\d\d", day) and path.exists():
            path.unlink()
            return True
        return False


def parsed(reply) -> dict | None:
    """The night's JSON, from the reply (a code fence or words round it are let go)."""
    text = str(reply or "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        found = json.loads(text[start:end + 1])
    except ValueError:
        return None
    if not isinstance(found, dict):
        return None
    clean = lambda xs, n: [x for x in xs if x][:n] if isinstance(xs, list) else []   # noqa: E731
    keyed = lambda xs, n, field: [{field: str(x.get(field) or "")[:300], "a": str(x.get("a") or "")[:400],   # noqa: E731
                                   "key": [str(k)[:40] for k in x.get("key") or [] if str(k).strip()][:3]}
                                  for x in clean(xs, n) if isinstance(x, dict) and x.get(field) and x.get("key")]
    return {"morning": " ".join(str(found.get("morning") or "").split())[:500],
            "claims": clean(found.get("claims"), 8), "people": clean(found.get("people"), 8), "ideas": clean(found.get("ideas"), 5),
            "against_before": clean(found.get("against_before"), 3), "model": found.get("model") or [],
            "quiz": keyed(found.get("quiz"), 5, "q"), "tomorrow": [{k: v for k, v in t.items() if k != "a"}
                                                                  for t in keyed(found.get("tomorrow"), 3, "guess")]}


# ---- how well it keeps the day: the self-quiz, and how well it foresaw it -----------------------

def _has(text: str, keys: list) -> bool:
    text = " ".join(str(text).lower().split())
    return bool(keys) and all(" ".join(k.lower().split()) in text for k in keys)


def quizzed(quiz: list, state: Path, model: Model) -> list:
    """Each question as the Fox would meet it tomorrow, once the browser sense has let go: what its
    library brings up for those words (as a turn's from_their_library does), and its model of them.
    Passed if what it would have holds every key word. No AI: the same each time."""
    from .library import Library
    path = Path(state) / "library.db"
    library = Library(path) if path.exists() else None
    out = []
    for item in quiz:
        hits = library.search(item["q"], limit=3) if library is not None else []
        bodies = []
        for hit in hits:
            row = library.db.execute("SELECT w.body FROM texts t JOIN words w ON w.rowid = t.id WHERE t.source = ?",
                                     (hit["source"],)).fetchone()
            bodies.append(row[0] if row else hit.get("passage", ""))
        mind = " ".join(model.brief(most=4000))
        where = "library" if _has(" ".join(bodies), item["key"]) else "model" if _has(mind, item["key"]) else \
            "library and model" if _has(" ".join(bodies) + " " + mind, item["key"]) else ""
        out.append(dict(item, passed=bool(where), found_in=where, brought_up=[h.get("title", "")[:80] for h in hits]))
    return out


def foreseen(guesses: list, day_text: str) -> list:
    """Last night's guesses about today, against what today kept: right if every key word is in it."""
    return [dict(g, came_true=_has(day_text, g.get("key", []))) for g in guesses]


def score(items: list) -> float | None:
    """The share passed (or came true), 0..1; None if there was nothing to score."""
    marks = [bool(i.get("passed", i.get("came_true"))) for i in items if "passed" in i or "came_true" in i]
    return round(sum(marks) / len(marks), 2) if marks else None
