"""The Fox's System One: quick typed judgments from TypeSafe's Jev, in a fifth of a second.

Jev reads a state (what the Fox's body can perceive) and answers typed questions about it: a
yes/no as the probability of yes (a Noul), one option from a set (a Choice), a level on a scale
(a Score), or where something is on a screenshot (a Box). It writes no words: Claude (brain.py)
still does, and only when the Fox has something to say.

The judgments come from here; what the Fox does with them is decided in code (glance.py), and
the questions themselves are kept together in questions.py, where they are easy to read and edit.

A failed call is never an answer: `ask` returns None, and the caller does what it does with no
judgment at all (it never reads a failure as "no").

Measured from the development VM, November 2026: ~200 ms for a page and five questions, ~400 ms
with a screenshot. The connection is kept open between calls (a new one costs another ~60 ms).
"""
from __future__ import annotations

import base64
import http.client
import json
import os
import ssl
import sys
import threading
import time
import uuid
from collections import deque

HOST = "api.typesafe.ai"
MODEL = "jev-latest"
TIMEOUT = 2.0         # seconds: a judgment later than this is no use to a reflex


class Answers:
    """The answers to one ask, read by question name. Every reader takes a default for a
    question that was not asked or did not come back, so code can ask speculatively."""

    def __init__(self, raw: dict, ms: float = 0.0):
        self.raw = raw or {}
        self.answers = self.raw.get("answers") or {}
        self.ms = ms
        self.model = self.raw.get("model", "")

    def __contains__(self, name):
        return name in self.answers

    def yes(self, name, default=None):
        """A Noul: the probability that the statement is true (0 to 1)."""
        a = self.answers.get(name) or {}
        return a.get("noul", default)

    def choice(self, name, default=None):
        """A Choice: (the option, its probability), or (default, 0.0)."""
        a = self.answers.get(name) or {}
        if "choice" not in a:
            return default, 0.0
        return a["choice"], float((a.get("probabilities") or {}).get(a["choice"], a.get("confidence") or 0.0))

    def probabilities(self, name):
        return dict((self.answers.get(name) or {}).get("probabilities") or {})

    def score(self, name, default=None):
        """A Score: the expected level (0 = the first level given), or default."""
        a = self.answers.get(name) or {}
        return a.get("score", default)

    def box(self, name):
        """A Box: {"top", "bottom", "left", "right"} as fractions of the image, or None."""
        a = self.answers.get(name) or {}
        return a.get("box")

    def summary(self) -> dict:
        """Each answer as one short value, for the journal and the Fox's 'what I took in'."""
        out = {}
        for name, a in self.answers.items():
            kind = a.get("type")
            if kind == "noul":
                out[name] = round(a.get("noul", 0.0), 2)
            elif kind == "choice":
                out[name] = [a.get("choice"), round(self.choice(name)[1], 2)]
            elif kind == "score":
                out[name] = round(a.get("score", 0.0), 2)
            elif kind == "box":
                out[name] = {k: round(v, 3) for k, v in (a.get("box") or {}).items()}
        return out


def image_asset(image: bytes):
    """(a reference no text will contain by accident, the asset for it) for PNG or JPEG bytes."""
    fmt = "png" if image[:8] == b"\x89PNG\r\n\x1a\n" else "jpg"
    ref = f"img-{uuid.uuid4()}"
    return ref, {"type": "image", "format": fmt, "data_base64": base64.b64encode(image).decode()}


class Jev:
    """A kept-open connection to Jev (one per thread that asks), and a record of what was asked."""

    def __init__(self, key: str = None, model: str = None, timeout: float = TIMEOUT, host: str = HOST):
        self.key = key if key is not None else os.environ.get("TYPESAFE_API_KEY", "")
        self.model = model or os.environ.get("CHARACTEROS_JEV_MODEL", MODEL)
        self.timeout = timeout
        self.host = host
        self.disabled = None if self.key else "no TYPESAFE_API_KEY"
        self._local = threading.local()
        self.recent = deque(maxlen=40)   # (when, what for, state, answers summary, ms): what reached the Fox
        self.listeners = []              # called with (purpose, state, answers) after each answer

    @property
    def on(self):
        return self.disabled is None

    def _conn(self, timeout):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = http.client.HTTPSConnection(self.host, timeout=timeout, context=ssl.create_default_context())
            self._local.conn = conn
        conn.timeout = timeout
        if conn.sock is not None:
            conn.sock.settimeout(timeout)
        return conn

    def _drop(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        self._local.conn = None

    def warm(self):
        """Open the connection before the first real question (TLS costs ~60 ms)."""
        if not self.on:
            return False
        try:
            conn = self._conn(5.0)
            conn.connect()
            return True
        except OSError:
            self._drop()
            return False

    def ask(self, state, questions: dict, image: bytes = None, purpose: str = "", timeout: float = None):
        """Answers to `questions` about `state`, or None (no key, no network, too slow, refused).
        With `image` (PNG or JPEG bytes), the state's "screen" is that picture."""
        if not self.on or not questions:
            return None
        body = {"model": self.model, "state": state, "questions": questions}
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        if image:
            ref, asset = image_asset(image)
            state = dict(state) if isinstance(state, dict) else {"context": state}
            state["screen"] = ref
            body["state"] = state
            body["assets"] = {ref: asset}
            headers["TypeSafe-Danger-Zone-Images"] = "true"
        payload = json.dumps(body, ensure_ascii=False).encode()
        wait = timeout or (self.timeout * (2.5 if image else 1))
        started = time.monotonic()
        for attempt in (1, 2):
            try:
                conn = self._conn(wait)
                conn.request("POST", "/v1/systemone", payload, headers)
                response = conn.getresponse()
                data = response.read()
                break
            except (http.client.RemoteDisconnected, http.client.CannotSendRequest, BrokenPipeError,
                    ConnectionResetError, http.client.BadStatusLine) as e:
                self._drop()   # (the kept-open connection had been closed at the far end: once more, afresh)
                if attempt == 2 or time.monotonic() - started > wait:
                    print(f"jev: no answer ({type(e).__name__})", file=sys.stderr)
                    return None
            except (OSError, http.client.HTTPException) as e:
                self._drop()
                print(f"jev: no answer ({type(e).__name__}: {str(e)[:100]})", file=sys.stderr)
                return None
        ms = (time.monotonic() - started) * 1000
        if response.status in (401, 403):
            self.disabled = f"refused the key ({response.status})"
            print(f"jev off: {self.disabled}", file=sys.stderr)
            return None
        if response.status != 200:
            print(f"jev: {response.status} {data[:200].decode(errors='replace')}", file=sys.stderr)
            return None
        try:
            answers = Answers(json.loads(data), ms)
        except ValueError:
            return None
        self._heard(purpose, body["state"], answers)
        return answers

    def _heard(self, purpose, state, answers):
        self.recent.append({"ts": time.time(), "for": purpose, "state": _shorten(state),
                            "answers": answers.summary(), "ms": round(answers.ms)})
        for listener in list(self.listeners):
            try:
                listener(purpose, state, answers)
            except Exception as e:   # (whoever listens, the answer still stands)
                print(f"jev: listener went wrong ({type(e).__name__}: {e})", file=sys.stderr)


def _shorten(value, room=160):
    """What was sent, short enough to keep and show: long text cut, pictures named."""
    if isinstance(value, str):
        return value if len(value) <= room else value[:room] + "…"
    if isinstance(value, dict):
        return {k: _shorten(v, room) for k, v in value.items()}
    if isinstance(value, list):
        return [_shorten(v, room) for v in value[:8]]
    return value


class Scripted:
    """For tests (CHARACTEROS_SCRIPTED_JEV=<file>): answers from a file, the same every time and
    free. The file is a list of {"when": <words in the state or questions>, "answers": {...},
    "seconds": <how long it takes>}; the first that matches is used (and may be used again).
    Without a match, the answer to each question is the middle: unsure."""

    def __init__(self, path):
        self.path = path
        self.disabled = None
        self.recent = deque(maxlen=40)
        self.listeners = []
        self.asked = []   # (purpose, state, questions), for tests to read

    on = True

    def warm(self):
        return True

    def ask(self, state, questions, image=None, purpose="", timeout=None):
        self.asked.append((purpose, state, questions))
        try:
            with open(self.path) as f:
                script = json.load(f)
        except (OSError, ValueError):
            script = []
        said = json.dumps([state, questions], ensure_ascii=False)
        for entry in script:
            if entry.get("when", "") in said:
                time.sleep(float(entry.get("seconds") or 0))
                if entry.get("fail"):
                    return None
                raw = {"answers": {k: v for k, v in entry.get("answers", {}).items() if k in questions}}
                break
        else:
            raw = {"answers": {}}
        for name, q in questions.items():
            raw["answers"].setdefault(name, _unsure(q))
        answers = Answers(raw, 0.0)
        Jev._heard(self, purpose, state, answers)
        return answers


def _unsure(question):
    kind = question.get("type")
    if kind == "noul":
        return {"type": "noul", "noul": 0.5}
    if kind == "choice":
        options = list(question.get("criteria") or {"none": ""})
        return {"type": "choice", "choice": options[0], "confidence": 0.0,
                "probabilities": {o: 1 / len(options) for o in options}}
    if kind == "score":
        return {"type": "score", "score": (len(question.get("criteria") or [0, 0]) - 1) / 2, "confidence": 0.0}
    return {"type": kind}


def connect():
    """The Jev the daemon uses: scripted in tests, else the real one (off without a key)."""
    if os.environ.get("CHARACTEROS_SCRIPTED_JEV"):
        return Scripted(os.environ["CHARACTEROS_SCRIPTED_JEV"])
    return Jev()
