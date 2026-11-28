"""Hands of their own: a pointer and a keyboard for a character, beside the person's.

The compositor here lets there be more than one "seat": more than one pointer on the screen,
each with its own keyboard and its own idea of which window it is typing into. A character
that drops in to do something gets a seat of its own, so it can press and type in one window
while the person carries on in another, and what it does goes through the same doors as
anything a person does with a mouse and keys. No program on an ordinary desktop can do that:
there, there is one pointer and one place the keys go.

A seat is made by starting a small remote-desktop server (wayvnc) that only this machine can
reach and speaking to it; `own=True` asks it for a seat of its own, `own=False` for a second
keyboard on the person's seat (for the few programs, the browser among them, that only ever
listen to one seat).
"""
from __future__ import annotations

import json
import os
import random
import socket
import struct
import subprocess
import time

KEYS = {"Return": 0xFF0D, "Escape": 0xFF1B, "BackSpace": 0xFF08, "Tab": 0xFF09, "ctrl": 0xFFE3, "shift": 0xFFE1, "super": 0xFFEB, "alt": 0xFFE9,
        "Left": 0xFF51, "Up": 0xFF52, "Right": 0xFF53, "Down": 0xFF54, "End": 0xFF57, "Home": 0xFF50,
        "space": 0x0020, "Page_Up": 0xFF55, "Page_Down": 0xFF56, **{f"F{n}": 0xFFBD + n for n in range(1, 13)}}


class Hands:
    def __init__(self, own=True, port=None, run=subprocess.Popen, connect=socket.create_connection, sway=None):
        self.own = own
        # (a test session beside a live one, on ports of its own, keeps its hands' ports apart too)
        self.port = port or (5921 if own else 5922) + int(os.environ.get("CHARACTEROS_PORT") or 7878) - 7878
        runtime = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
        before = {s["name"] for s in self._seats(sway)}
        self.proc = run(["wayvnc", "-S", f"{runtime}/characteros-hands-{'own' if own else 'shared'}", *(["-t"] if own else ["-s", "seat0"]),
                         "127.0.0.1", str(self.port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.s = None
        for _ in range(60):
            try:
                self.s = connect(("127.0.0.1", self.port), timeout=5)
                break
            except OSError:
                time.sleep(0.15)
        if self.s is None:
            self.close()
            raise OSError("no hands: the seat's server did not start")
        self.s.recv(12)
        self.s.sendall(b"RFB 003.008\n")
        self.s.recv(self.s.recv(1)[0])
        self.s.sendall(b"\x01")       # no password: it listens on this machine only
        self.s.recv(4)
        self.s.sendall(b"\x01")
        init = self.s.recv(24)
        self.wide, self.high = struct.unpack(">HH", init[:4])
        self.s.recv(struct.unpack(">I", init[20:24])[0])
        self.scale = 1.0              # the screen may be drawn larger than the desktop counts it
        self.at = (self.wide / 2, self.high / 2)
        time.sleep(0.2)
        self.seat = next(iter({s["name"] for s in self._seats(sway)} - before), "seat0") if own else "seat0"

    @staticmethod
    def _seats(sway=None):
        try:
            out = (sway or (lambda *w: subprocess.run(["swaymsg", *w], capture_output=True, text=True, timeout=3).stdout))("-t", "get_seats")
            return json.loads(out)
        except (OSError, ValueError, subprocess.SubprocessError):
            return []

    def pointer(self, x, y, buttons=0):
        """Move to (x, y), as the desktop counts them, with these buttons held."""
        self.at = (x, y)
        self.s.sendall(struct.pack(">BBHH", 5, buttons, max(0, min(self.wide - 1, int(x * self.scale))),
                                   max(0, min(self.high - 1, int(y * self.scale)))))

    def glide(self, x, y, seconds=0.6, steps=24, sleep=time.sleep):
        """Travel there the way a hand does: off the mark quickly, settling as it arrives."""
        x0, y0 = self.at
        for i in range(1, steps + 1):
            f = i / steps
            f = f * f * (3 - 2 * f)
            self.pointer(x0 + (x - x0) * f, y0 + (y - y0) * f)
            sleep(seconds / steps)

    def click(self, x=None, y=None, sleep=time.sleep):
        x, y = (x, y) if x is not None else self.at
        self.pointer(x, y)
        sleep(0.08)
        self.pointer(x, y, 1)
        sleep(0.06)
        self.pointer(x, y, 0)
        sleep(0.15)

    def key(self, name, held=None):
        """A key pressed, with `held` (one modifier, "ctrl", or several, ("ctrl", "alt")) held down round it."""
        if name not in KEYS and len(name) != 1:   # (never the first letter of a name it does not know: "space" was "s")
            raise ValueError(f"no key called {name!r}")
        sym = KEYS[name] if name in KEYS else ord(name)
        mods = [m for m in ([held] if isinstance(held, str) else list(held or ())) if m in KEYS]
        for mod in mods:
            self.s.sendall(struct.pack(">BBHI", 4, 1, 0, KEYS[mod]))
        self.s.sendall(struct.pack(">BBHI", 4, 1, 0, sym))
        self.s.sendall(struct.pack(">BBHI", 4, 0, 0, sym))
        for mod in reversed(mods):
            self.s.sendall(struct.pack(">BBHI", 4, 0, 0, KEYS[mod]))

    def type(self, text, pace=0.045, sleep=time.sleep, rng=random, stop=lambda: False):
        """Type it a letter at a time, at about the speed of someone who types well, with the
        small hesitations of a person. Returns how many letters went in (fewer if stopped)."""
        done = 0
        for letter in text:
            if stop():
                break
            sym = 0xFF0D if letter == "\n" else ord(letter)
            self.s.sendall(struct.pack(">BBHI", 4, 1, 0, sym))
            self.s.sendall(struct.pack(">BBHI", 4, 0, 0, sym))
            done += 1
            sleep(pace * rng.uniform(0.5, 1.6) + (pace * 4 if letter in ".,;:!?" else 0))
        return done

    def close(self):
        try:
            if self.s is not None:
                self.s.close()
        except OSError:
            pass
        try:
            self.proc.terminate()
        except (OSError, AttributeError):
            pass
