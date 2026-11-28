"""The post: notifications are letters, and the Fox carries them.

On this desktop nothing pops up in a corner. The system itself answers for notifications (it
is the one service every program sends them to, on the session's message bus), and each one
becomes a letter. The Fox trots over with it in its mouth and holds it up: open it, keep it for
later, or wave it off. While you are deep in something it keeps them in its satchel and says
how many came, unless one is marked urgent. And it learns: a sender you wave off three times
running goes straight in the satchel from then on, until you open one of theirs again.

  gdbus call --session --dest org.freedesktop.Notifications ...   (or simply: notify-send hello)
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

INTERFACE = """<node><interface name="org.freedesktop.Notifications">
<method name="GetCapabilities"><arg direction="out" type="as"/></method>
<method name="Notify"><arg direction="in" type="s"/><arg direction="in" type="u"/><arg direction="in" type="s"/>
<arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="in" type="as"/><arg direction="in" type="a{sv}"/>
<arg direction="in" type="i"/><arg direction="out" type="u"/></method>
<method name="CloseNotification"><arg direction="in" type="u"/></method>
<method name="GetServerInformation"><arg direction="out" type="s"/><arg direction="out" type="s"/>
<arg direction="out" type="s"/><arg direction="out" type="s"/></method>
<signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal>
<signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
</interface></node>"""
EXPIRED, DISMISSED, CLOSED = 1, 2, 3
WAVE_OFF_AFTER = 3   # waved off this many times running: their letters go in the satchel unasked


def default_path() -> Path:
    state = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
    return Path(state) / "characteros" / "post.json"


class Postbook:
    """What the carrier has learned about who writes: how often you open their letters, and how
    many times running you have waved them off."""

    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.senders = {}
        if self.path and self.path.exists():
            try:
                self.senders = json.loads(self.path.read_text()).get("senders", {})
            except (ValueError, OSError):
                self.senders = {}

    def _save(self):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fresh = self.path.with_name(self.path.name + ".new")
            fresh.write_text(json.dumps({"senders": self.senders}, indent=1))
            os.replace(fresh, self.path)

    def _row(self, sender):
        return self.senders.setdefault(sender or "someone", {"opened": 0, "waved": 0, "running": 0, "kept_back": False})

    def opened(self, sender):
        row = self._row(sender)
        row.update(opened=row["opened"] + 1, running=0, kept_back=False)
        self._save()

    def waved(self, sender) -> bool:
        """Waved off. True if that was the time that decides it: from now on theirs are kept back."""
        row = self._row(sender)
        row.update(waved=row["waved"] + 1, running=row["running"] + 1)
        newly = row["running"] >= WAVE_OFF_AFTER and not row["kept_back"]
        if newly:
            row["kept_back"] = True
        self._save()
        return newly

    def keeps_back(self, sender) -> bool:
        return bool(self.senders.get(sender or "someone", {}).get("kept_back"))

    def forget(self, sender=None):
        """Unlearn one sender, or all of them."""
        if sender is None:
            self.senders = {}
        else:
            self.senders.pop(sender, None)
        self._save()


def letter_from(app, replaces, icon, summary, body, actions, hints, timeout, number) -> dict:
    """A notification as the carrier keeps it."""
    pairs = list(actions or [])
    urgency = hints.get("urgency") if isinstance(hints, dict) else None
    try:
        urgency = int(urgency) if urgency is not None else 1
    except (TypeError, ValueError):
        urgency = 1
    return {"id": int(number), "from": " ".join(str(app or "").split())[:40] or "Someone",
            "summary": " ".join(str(summary or "").split())[:200], "body": " ".join(str(body or "").split())[:600],
            "actions": [(str(pairs[i]), str(pairs[i + 1])) for i in range(0, len(pairs) - 1, 2)],
            "urgent": urgency >= 2, "replaces": int(replaces or 0), "at": time.time()}


class PostOffice:
    """Answers for notifications on the session bus, and hands each letter to `deliver`.
    Runs its own small loop on a thread of its own."""

    def __init__(self, deliver, withdraw=lambda number: None):
        self.deliver = deliver
        self.withdraw = withdraw
        self._number = 0
        self._lock = threading.Lock()
        self.connection = None
        self.ready = threading.Event()
        self.owned = False

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="post").start()
        return self

    def _run(self):
        try:
            from gi.repository import Gio, GLib
        except ImportError:
            self.ready.set()
            return
        context = GLib.MainContext()
        context.push_thread_default()
        info = Gio.DBusNodeInfo.new_for_xml(INTERFACE).interfaces[0]

        def call(_connection, _sender, _path, _interface, method, params, invocation):
            if method == "GetCapabilities":
                invocation.return_value(GLib.Variant("(as)", (["body", "actions", "persistence"],)))
            elif method == "GetServerInformation":
                invocation.return_value(GLib.Variant("(ssss)", ("CharacterOS post", "CharacterOS", "1.0", "1.2")))
            elif method == "CloseNotification":
                number = params.unpack()[0]
                self.withdraw(number)
                self.closed(number, CLOSED)
                invocation.return_value(None)
            elif method == "Notify":
                app, replaces, icon, summary, body, actions, hints, timeout = params.unpack()
                with self._lock:
                    if replaces:
                        number = replaces
                    else:
                        self._number += 1
                        number = self._number
                try:
                    self.deliver(letter_from(app, replaces, icon, summary, body, actions, hints, timeout, number))
                except Exception as e:   # a letter that could not be handed over is not worth failing the sender for
                    print(f"post: could not deliver a letter: {e}", flush=True)
                invocation.return_value(GLib.Variant("(u)", (number,)))
            else:
                invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)

        def acquired(connection, _name):
            self.connection = connection
            self.owned = True
            self.ready.set()

        def lost(connection, _name):
            self.owned = False
            self.ready.set()

        def bus(connection, _name):
            connection.register_object("/org/freedesktop/Notifications", info, call, None, None)

        # (Another notification service already running gives way: the system answers for them here.)
        Gio.bus_own_name(Gio.BusType.SESSION, "org.freedesktop.Notifications",
                         Gio.BusNameOwnerFlags.REPLACE | Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT, bus, acquired, lost)
        GLib.MainLoop(context).run()

    def _emit(self, signal, value):
        if self.connection is None:
            return
        try:
            from gi.repository import GLib
            self.connection.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", signal, GLib.Variant(*value))
        except Exception as e:
            print(f"post: could not answer the sender: {e}", flush=True)

    def opened(self, letter):
        """They opened it: the sender is told (its default action), and it is closed."""
        if any(key == "default" for key, _label in letter.get("actions", [])):
            self._emit("ActionInvoked", ("(us)", (letter["id"], "default")))
        self.closed(letter["id"], DISMISSED)

    def closed(self, number, reason=DISMISSED):
        self._emit("NotificationClosed", ("(uu)", (int(number), int(reason))))


class Carrier:
    """Who gets which letter when: one in its mouth at a time, the rest waiting in line, and the
    satchel for what is kept back (while you are deep in something, or from a sender you always
    wave off)."""

    def __init__(self, book=None):
        self.book = book or Postbook()
        self.carrying = None
        self.line = []       # letters waiting their turn to be carried over
        self.satchel = []    # [(letter, why)]: kept back

    def _all(self):
        return ([self.carrying] if self.carrying else []) + self.line + [l for l, _ in self.satchel]

    def arrive(self, letter, busy: str = ""):
        """A letter has come. What becomes of it: "carry" (take it over now), "line" (after the one
        in its mouth), "satchel" (kept back; `busy` says why), or "updated" (it replaced one)."""
        for kept in self._all():
            if letter.get("replaces") and kept["id"] == letter["replaces"]:
                kept.update({k: letter[k] for k in ("summary", "body", "actions", "urgent", "at")})
                return "updated"
        if not letter["urgent"]:
            if busy:
                self.satchel.append((letter, busy))
                return "satchel"
            if self.book.keeps_back(letter["from"]):
                self.satchel.append((letter, "kept back"))
                return "satchel"
        if self.carrying is not None:
            if letter["urgent"]:
                self.line.insert(0, letter)
            else:
                self.line.append(letter)
            return "line"
        self.carrying = letter
        return "carry"

    def find(self, number):
        return next((l for l in self._all() if str(l["id"]) == str(number)), None)

    def answered(self, number, how: str):
        """They opened it, waved it off, or said later. (The letter, whether that sender is kept
        back from now on, and the next letter to carry, or None.)"""
        letter = self.find(number)
        if letter is None:
            return None, False, self._next()
        if self.carrying is letter:
            self.carrying = None
        self.line = [l for l in self.line if l is not letter]
        self.satchel = [(l, why) for l, why in self.satchel if l is not letter]
        newly = False
        if how == "open":
            self.book.opened(letter["from"])
        elif how == "waveoff":
            newly = self.book.waved(letter["from"])
        elif how == "later":
            self.satchel.append((letter, "later"))
        return letter, newly, self._next()

    def withdraw(self, number):
        """The sender took it back."""
        letter = self.find(number)
        if letter is not None:
            self.answered(number, "withdrawn")
        return letter

    def _next(self):
        if self.carrying is None and self.line:
            self.carrying = self.line.pop(0)
        return self.carrying

    def empty_satchel(self):
        """Everything kept back goes in line to be carried over. The first to carry, or None."""
        self.line += [l for l, _ in self.satchel]
        self.satchel = []
        return self._next() if self.carrying is None else None

    def kept_while_busy(self) -> int:
        return sum(1 for _, why in self.satchel if why not in ("kept back", "later"))
