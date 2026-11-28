"""The system hooks. Only the daemon holds one of these; characters never do."""
from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, replace


# Screens that are the characters' own room (chard/den.py), and the person's screen, once there is one.
ROOMS = set()
MAIN = [None]


def grim_screen():
    """grim's arguments for "the person's screen": with a room about, the whole layout is not it."""
    return ["-o", MAIN[0]] if ROOMS and MAIN[0] else []


@dataclass(frozen=True)
class Window:
    id: int
    app_id: str
    title: str
    x: int
    y: int
    w: int
    h: int
    focused: bool = False
    bar: int = 0  # height of the title bar the compositor draws, 0 if the app draws its own
    fullscreen: bool = False  # it asked for the whole screen (a film, say)
    pid: int = 0              # its program's process (for reaching its text: chard/apptext.py)


def windows_from_tree(tree) -> list:
    """Every application window in a sway layout tree."""
    found = []

    def walk(node):
        if node.get("name") == "__i3_scratch":
            return  # windows that have been put away (homework time) are not on the desktop
        if node.get("type") == "workspace" and node.get("name") == "den":
            return  # the characters' own room (chard/den.py): not on anybody's desktop
        children = node.get("nodes", []) + node.get("floating_nodes", [])
        if not children and node.get("pid") and node.get("type") in ("con", "floating_con"):
            r = dict(node["rect"])
            # sway's rect is the content area; the title bar sits above it. A window's
            # top, for standing on and for moving it, is the top of its title bar.
            bar = (node.get("deco_rect") or {}).get("height", 0)
            r["y"] -= bar
            r["height"] += bar
            app_id = node.get("app_id") or (node.get("window_properties") or {}).get("class") or ""
            found.append(
                Window(node["id"], app_id, node.get("name") or "",
                       r["x"], r["y"], r["width"], r["height"], bool(node.get("focused")), bar,
                       bool(node.get("fullscreen_mode")), int(node.get("pid") or 0))
            )
        for child in children:
            walk(child)

    walk(tree)
    return found


class SwayBackend:
    """Talks to a sway compositor over its IPC socket (SWAYSOCK), using sway's own
    wire format: the bytes "i3-ipc", a length, a message type, then JSON."""

    MAGIC = b"i3-ipc"
    RUN_COMMAND, GET_OUTPUTS, GET_TREE = 0, 3, 4

    def __init__(self, path=None):
        self._path = path or os.environ["SWAYSOCK"]
        self._lock = threading.Lock()  # one connection, shared by every character's thread
        self._sock = None
        self._size = (None, 0.0)

    def _ask(self, kind, payload=""):
        body = payload.encode()
        with self._lock:
            for attempt in (1, 2):  # sway may have dropped an idle connection: reconnect once
                try:
                    if self._sock is None:
                        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                        self._sock.connect(self._path)
                    self._sock.sendall(self.MAGIC + struct.pack("=II", len(body), kind) + body)
                    header = self._read(len(self.MAGIC) + 8)
                    length, _kind = struct.unpack("=II", header[len(self.MAGIC):])
                    return json.loads(self._read(length))
                except OSError:
                    if self._sock is not None:
                        self._sock.close()
                    self._sock = None
                    if attempt == 2:
                        raise

    def _read(self, n):
        data = b""
        while len(data) < n:
            chunk = self._sock.recv(n - len(data))
            if not chunk:
                raise OSError("sway closed the connection")
            data += chunk
        return data

    def _run(self, command):
        for result in self._ask(self.RUN_COMMAND, command):
            if not result.get("success", True):
                raise RuntimeError(f"sway refused {command!r}: {result.get('error')}")

    def list_windows(self):
        return windows_from_tree(self._ask(self.GET_TREE))

    def follow(self, on_event, kinds=("window",)):
        """Calls on_event(kind, body) for every event sway sends of these kinds ("window": one
        opened, closed, came forward, changed its title...), on a thread of its own, on a
        connection of its own, for as long as the program runs (reconnecting if sway restarts)."""
        def listen():
            names = {0x80000000 | n: name for n, name in ((3, "window"), (0, "workspace"), (2, "mode"))}
            while True:
                try:
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                        s.connect(self._path)
                        ask = json.dumps(list(kinds)).encode()
                        s.sendall(self.MAGIC + struct.pack("=II", len(ask), 2) + ask)
                        stream = s.makefile("rb")
                        while True:
                            head = stream.read(len(self.MAGIC) + 8)
                            if len(head) < len(self.MAGIC) + 8:
                                break
                            length, kind = struct.unpack("=II", head[len(self.MAGIC):])
                            body = json.loads(stream.read(length) or b"{}")
                            if kind in names:
                                try:
                                    on_event(names[kind], body)
                                except Exception as e:   # (one bad listener must not deafen the rest)
                                    print(f"follow: {e!r}", file=sys.stderr)
                except (OSError, ValueError):
                    pass
                time.sleep(2)
        threading.Thread(target=listen, daemon=True).start()

    def output_size(self):
        size, at = self._size
        if size is None or time.monotonic() - at > 2:  # screens rarely change; ask now and then
            for out in self._ask(self.GET_OUTPUTS):
                if out.get("active") and out.get("name") not in ROOMS:
                    size = (out["rect"]["width"], out["rect"]["height"])
                    break
            else:
                raise RuntimeError("no active output")
            self._size = (size, time.monotonic())
        return size

    def screenshot_full(self):
        """The whole screen as a JPEG, at one picture pixel to one desktop pixel."""
        try:
            return subprocess.run(["grim", *grim_screen(), "-t", "jpeg", "-q", "72", "-s", "1", "-"], capture_output=True, check=True, timeout=6).stdout
        except (OSError, subprocess.SubprocessError):
            return None

    def screenshot(self, region=None, scale=0.5):
        """The screen, or one (x, y, w, h) part of it, as a JPEG; None if it cannot be captured."""
        where = ["-g", "{},{} {}x{}".format(*region)] if region else []
        try:
            return subprocess.run(["grim", *([] if where else grim_screen()), "-t", "jpeg", "-q", "70", "-s", str(scale), *where, "-"],
                                  capture_output=True, check=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return None

    def set_opacity(self, window_id, opacity: float):
        """How solid a window is drawn: 1 as usual, less to let it fall into the background."""
        self._run(f"[con_id={int(window_id)}] opacity {max(0.1, min(1.0, float(opacity))):.2f}")

    def put_away(self, window_id):
        """Take a window off the desktop without closing it; nothing in it is lost."""
        self._run(f"[con_id={int(window_id)}] move scratchpad")

    def bring_back(self, window_id):
        self._run(f"[con_id={int(window_id)}] scratchpad show, floating enable")

    def close(self, window_id):
        self._run(f"[con_id={window_id}] kill")

    def focus(self, window_id):
        self._run(f"[con_id={window_id}] focus")

    def move(self, window_id, x, y):
        self._run(f"[con_id={window_id}] move absolute position {int(x)} {int(y)}")

    def resize(self, window_id, w, h):
        self._run(f"[con_id={window_id}] resize set {int(w)} px {int(h)} px")

    def set_background(self, colour):
        """Paint the desktop behind the windows one flat colour, e.g. "#6fa8dc"."""
        self._run(f"output * bg {colour} solid_color")

    def set_wallpaper(self, path):
        """Hang a picture behind the windows, filling the screen."""
        self._run(f'output * bg "{path}" fill')

    def output_pixels(self):
        """The screen's size in its own dots (more than output_size() on one drawn larger)."""
        for out in self._ask(self.GET_OUTPUTS):
            mode = out.get("current_mode") or {}
            if out.get("active") and mode.get("width") and out.get("name") not in ROOMS:
                return mode["width"], mode["height"]
        return self.output_size()


def keep_clear_of_dock(backend, ground, margin=4, rail=0):
    """Windows may not lie under the dock (a rail down the left, `rail` wide) or the ground
    along the bottom (`ground` high), or hang off the screen, or part of them is lost. Slide
    back any that do, and shrink the ones too big to fit. A window that asked for the whole
    screen is left alone. Returns the ids it touched."""
    if not ground and not rail:
        return []
    screen_w, screen_h = backend.output_size()
    limit = screen_h - ground - margin
    touched = []
    for w in backend.list_windows():
        inside = w.y >= 0 and w.y + w.h <= limit and w.x >= rail and w.x + w.w <= screen_w
        if inside or w.fullscreen:
            continue
        height, width = min(w.h, limit - margin), min(w.w, screen_w - rail - 2 * margin)
        if (width, height) != (w.w, w.h):
            backend.resize(w.id, width, height - w.bar)
        backend.move(w.id, min(max(w.x, rail + margin), screen_w - margin - width),
                     min(max(w.y, margin), limit - height))
        touched.append(w.id)
    return touched


class FakeBackend:
    """In-memory desktop for logic tests."""

    def __init__(self, windows=(), size=(1280, 720)):
        self.windows = {w.id: w for w in windows}
        self.size = size

    def list_windows(self):
        return list(self.windows.values())

    def screenshot(self, region=None, scale=0.5):
        self.screenshot_region = region
        return getattr(self, "screen", None)

    def output_size(self):
        return self.size

    def set_opacity(self, window_id, opacity):
        self.opacity = getattr(self, "opacity", {})
        self.opacity[window_id] = opacity

    def put_away(self, window_id):
        self.away = getattr(self, "away", {})
        self.away[window_id] = self.windows.pop(window_id)

    def bring_back(self, window_id):
        self.windows[window_id] = self.away.pop(window_id)

    def close(self, window_id):
        del self.windows[window_id]

    def focus(self, window_id):
        self.windows = {
            i: replace(w, focused=(i == window_id)) for i, w in self.windows.items()
        }

    def move(self, window_id, x, y):
        self.windows[window_id] = replace(self.windows[window_id], x=int(x), y=int(y))

    def set_background(self, colour):
        self.background = colour

    def set_wallpaper(self, path):
        self.wallpaper = str(path)

    def output_pixels(self):
        return self.size

    def resize(self, window_id, w, h):
        old = self.windows[window_id]
        self.windows[window_id] = replace(old, w=int(w), h=int(h) + old.bar)
