"""The character's body on screen. The shell draws it; the daemon directs it."""
from __future__ import annotations

import json
import os
import socket
import time


def default_socket_path():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "characteros-stage.sock")


class StageError(RuntimeError):
    """The shell could not do what was asked (say, the user is holding the character)."""


class SocketStage:
    """Sends one JSON command per line to the shell and waits for it to finish."""

    def __init__(self, path=None, who=None):
        self.who = who  # which character this connection speaks for
        # The shell may still be starting (a login, or a restart after a crash): give it a moment.
        for attempt in range(40):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                self.sock.connect(path or default_socket_path())
                break
            except OSError:
                self.sock.close()
                if attempt == 39:
                    raise
                time.sleep(0.25)
        self.reader = self.sock.makefile("r")

    def _send(self, **cmd):
        if self.who is not None:
            cmd.setdefault("who", self.who)
        self.sock.sendall((json.dumps(cmd) + "\n").encode())
        reply = json.loads(self.reader.readline() or '{"ok": false, "error": "shell hung up"}')
        if not reply.get("ok"):
            raise StageError(f"shell refused {cmd}: {reply.get('error')}")
        return reply

    def body(self, body):
        self._send(cmd="body", body=body)

    def walk_to(self, x):
        self._send(cmd="walk_to", x=x)

    def jump_to(self, x, y):
        self._send(cmd="jump_to", x=x, y=y)

    def place(self, x, y):
        self._send(cmd="place", x=x, y=y)

    def perch(self, window_id, inset):
        """Walk under a window and climb onto its top edge."""
        self._send(cmd="perch", window=window_id, inset=inset)

    def approach(self, peer, gap=80):
        """Go and stand next to another character."""
        self._send(cmd="approach", peer=peer, gap=gap)

    def world(self, windows):
        """Tell the shell where the windows are. Returns what happened since: to each
        character's body as {"who", "name"}, and what the user did as {"name", ...}."""
        reply = self._send(cmd="world", windows=windows)
        return reply.get("events", []), reply.get("signals", [])

    def state(self):
        return self._send(cmd="state")

    def on_window(self, window_id):
        """Which other characters are standing on this window just now."""
        return self._send(cmd="on_window", window=window_id).get("names", [])

    def dock_spot(self, app):
        """Where along the dock an app's picture is, or None if there is no such picture."""
        for tile in self._send(cmd="scene").get("dock", []):
            if tile[0] == app:
                return tile[1]
        return None

    def take(self, prop):
        """Pick up (eat) something lying on the desktop. False if someone got there first."""
        return self._send(cmd="take", prop=prop).get("taken", False)

    def nudge(self, prop):
        """Knock the ball along. False if it is not there to knock, or the game has gone on long enough."""
        return self._send(cmd="nudge", prop=prop).get("nudged", False)

    def signal(self, name, **fields):
        """Tell the daemon something the user did (stepped away, tossed a treat)."""
        self._send(cmd="signal", name=name, **fields)

    def ask(self, prompt):
        """Open a box by this character for the user to type an answer in."""
        self._send(cmd="ask", prompt=prompt)

    def emote(self, name):
        self._send(cmd="emote", name=name)

    def hop(self):
        self._send(cmd="hop")

    def sound(self, name):
        self._send(cmd="sound", name=name)

    def face(self, x):
        """Turn to look toward a spot on the screen."""
        self._send(cmd="face", x=x)

    def say(self, text, seconds):
        self._send(cmd="say", text=text, seconds=seconds)

    def anim(self, name):
        self._send(cmd="anim", name=name)


class FakeStage:
    """Records what the character was told to do, for logic tests."""

    def __init__(self, where=None):
        self.calls = []
        self.where = where or {"x": 0, "y": 0}  # where its body is, for anything that asks

    def state(self):
        return dict(self.where)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args: self.calls.append((name, *args))
