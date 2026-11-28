"""A mouse for tests: a virtual pointer that stays plugged in, through the compositor, so pages
and apps get real pointer input (motion, wheel, buttons) exactly as from a mouse.

(wlrctl makes a new pointer for each command and unplugs it at once: an app has not even taken
up the pointer before it is gone. This one speaks Wayland's wire protocol itself, with nothing
to install, and keeps its pointer for as long as the test wants it.)

    with VirtualPointer(env) as mouse:
        mouse.move_to(640, 360)
        mouse.scroll(3)          # three turns of the wheel, down
        mouse.click()
"""
from __future__ import annotations

import os
import socket
import struct
import time

BTN_LEFT, BTN_RIGHT = 0x110, 0x111
WHEEL = 0          # wl_pointer axis_source
VERTICAL = 0       # wl_pointer axis


def _string(text: str) -> bytes:
    raw = text.encode() + b"\0"
    return struct.pack("=I", len(raw)) + raw + b"\0" * (-len(raw) % 4)


def _fixed(value: float) -> bytes:
    return struct.pack("=i", int(round(value * 256)))


class VirtualPointer:
    def __init__(self, env=None, size=None):
        env = env or os.environ
        path = os.path.join(env["XDG_RUNTIME_DIR"], env.get("WAYLAND_DISPLAY", "wayland-0"))
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        self.buffer = b""
        self.next_id = 2
        self.size = size
        registry = self._new()
        self._send(1, 1, struct.pack("=I", registry))          # wl_display.get_registry
        done = self._new()
        self._send(1, 0, struct.pack("=I", done))              # wl_display.sync
        globals_ = {}
        while True:
            obj, opcode, body = self._event()
            if obj == registry and opcode == 0:                # wl_registry.global
                name = struct.unpack_from("=I", body)[0]
                length = struct.unpack_from("=I", body, 4)[0]
                interface = body[8:8 + length - 1].decode()
                version = struct.unpack_from("=I", body, 8 + length + (-length % 4))[0]
                globals_[interface] = (name, version)
            elif obj == done:
                break
            elif obj == 1 and opcode == 0:
                raise RuntimeError(f"wayland error: {body!r}")
        if "zwlr_virtual_pointer_manager_v1" not in globals_:
            raise RuntimeError("the compositor offers no virtual pointers")
        name, version = globals_["zwlr_virtual_pointer_manager_v1"]
        self.manager = self._new()
        self._send(registry, 0, struct.pack("=I", name) + _string("zwlr_virtual_pointer_manager_v1") +
                   struct.pack("=II", min(version, 2), self.manager))   # wl_registry.bind
        self.pointer = self._new()
        self._send(self.manager, 0, struct.pack("=II", 0, self.pointer))  # create_virtual_pointer(seat: the default)
        self.x = self.y = 0
        time.sleep(0.5)   # (the apps hear that there is a pointer now, and take it up)

    def _new(self) -> int:
        self.next_id += 1
        return self.next_id - 1

    def _send(self, obj, opcode, body=b""):
        self.sock.sendall(struct.pack("=II", obj, (8 + len(body)) << 16 | opcode) + body)

    def _event(self):
        while len(self.buffer) < 8 or len(self.buffer) < (struct.unpack_from("=I", self.buffer, 4)[0] >> 16):
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("the compositor hung up")
            self.buffer += chunk
        obj, word = struct.unpack_from("=II", self.buffer)
        size = word >> 16
        body, self.buffer = self.buffer[8:size], self.buffer[size:]
        return obj, word & 0xFFFF, body

    def _ms(self) -> int:
        return int(time.monotonic() * 1000) & 0xFFFFFFFF

    def _frame(self):
        self._send(self.pointer, 4)

    def move_to(self, x, y, size=None):
        """To (x, y) on a screen of `size` (w, h), in the screen's pixels."""
        w, h = size or self.size or (1280, 720)
        self.x, self.y = x, y
        self._send(self.pointer, 1, struct.pack("=IIIII", self._ms(), int(x), int(y), int(w), int(h)))   # motion_absolute
        self._frame()
        time.sleep(0.05)

    def scroll(self, clicks: int = 1, step: float = 15.0, gap: float = 0.08):
        """Turns of the wheel: positive is down the page."""
        for _ in range(abs(clicks)):
            sign = 1 if clicks > 0 else -1
            self._send(self.pointer, 5, struct.pack("=I", WHEEL))                               # axis_source
            self._send(self.pointer, 7, struct.pack("=II", self._ms(), VERTICAL) + _fixed(step * sign) +
                       struct.pack("=i", sign))                                                # axis_discrete
            self._frame()
            time.sleep(gap)

    def click(self, button=BTN_LEFT):
        for state in (1, 0):
            self._send(self.pointer, 2, struct.pack("=III", self._ms(), button, state))
            self._frame()
            time.sleep(0.04)

    def close(self):
        try:
            self._send(self.pointer, 8)   # destroy: unplugged
            self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
