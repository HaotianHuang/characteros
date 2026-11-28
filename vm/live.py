#!/usr/bin/env python3
"""Live mode: the real CharacterOS session, on a screen you can watch and use from
macOS in a browser.

  http://localhost:6080/vnc.html?autoconnect=1&resize=scale&port=5901

It runs the session a login would, plus developer keys, with vm/live-settings.json so nothing
takes long: a 20-second fuse on time sinks, 2-minute blocks, naps after 45 idle seconds.
Add --everyday for the characters' real timings instead. Use the dock to open things. Keys: F2 terminal, F3 time sink, F4 shoo for an hour,
F5 treat, F6 call them back. Click a character to pet it; right-click for a treat.
"""
import json
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vm.desktop import REPO, Desktop  # noqa: E402

# --everyday: the characters' own timings (minutes, not seconds), for living with them rather than a demo.
EVERYDAY = "--everyday" in sys.argv
if EVERYDAY:
    sys.argv.remove("--everyday")
settings = {} if EVERYDAY else json.loads((REPO / "vm" / "live-settings.json").read_text())
desk = Desktop("/tmp/characteros-live-logs")
if not EVERYDAY:
    desk.env["CHARACTEROS_SETTINGS"] = str(REPO / "vm" / "live-settings.json")
desk.env.update(
    # Live mode keeps its own memory, so demos and tests never mix.
    CHARACTEROS_MEMORY=str(Path.home() / ".local/state/characteros/live-memory.db"),
    CHARACTEROS_AWAY_SECONDS=str(settings.get("away_seconds", 300)),
    XDG_STATE_HOME="/tmp/characteros-live-state",
    CHARACTEROS_NO_POWEROFF="1",
    # A screen watched from another machine stays on: the viewer's server does not survive it going dark.
    CHARACTEROS_SCREEN_OFF="2000000",
    # The record button on the dock: sittings are kept in the repository's recordings/ folder.
    CHARACTEROS_RECORDINGS=str(REPO / "recordings"),  # "Turn off" must not switch off the development VM
    # ...and its own settings, which last between runs: your cast, bedtime and PIN.
    XDG_CONFIG_HOME=str(Path.home() / ".local/state/characteros/live-config"),
    # The characters make a seat of their own (a second pointer and keyboard) with a server
    # like the viewer's. Only one program may hold the screen's power switch, and the viewer
    # shows nothing without it, so the viewer goes first: see watched() below.
    CHARACTEROS_SEAT_AFTER="12",
)
if len(sys.argv) > 1:
    desk.env["CHARACTEROS_HOUSEHOLD"] = sys.argv[1]  # e.g. desktop/household-kid.json


def stop(*_):
    raise KeyboardInterrupt


VIEWER = ["wayvnc", "--websocket", "-s", "seat0", "0.0.0.0", "5901"]   # (the person's own seat, whatever others there are)


def watched():
    """Connect to the viewer's server and stay connected, as a browser would, so that it holds
    the screen from the start and whether or not anybody is watching. Returns the connection."""
    import os
    import socket
    import struct

    def frame(data):   # one websocket message from a client: masked, as the standard insists
        mask = os.urandom(4)
        return bytes([0x82, 0x80 | len(data)]) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    s = None
    for _ in range(40):   # (until the server is listening)
        try:
            s = socket.create_connection(("127.0.0.1", 5901), timeout=5)
            break
        except OSError:
            time.sleep(0.25)
    if s is None:
        return None
    # One connection, made once: a second try while the first is still being let go of is
    # itself enough to lose the server its hold on the screen.
    try:
        s.settimeout(0.5)
        for said in (b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n"
                     b"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n",   # RFC 6455 sample key  gitleaks:allow
                     frame(b"RFB 003.008\n"), frame(b"\x01"), frame(b"\x01"),      # hello; no password; share the screen with others
                     frame(struct.pack(">BBHHHH", 3, 0, 0, 0, 16, 16))):            # and ask for a corner of the picture, once
            s.sendall(said)
            time.sleep(0.5)
            try:
                s.recv(65536)
            except OSError:
                pass
    except OSError:
        pass
    return s


signal.signal(signal.SIGTERM, stop)  # `pkill -f vm/live.py` tidies up after itself too
signal.signal(signal.SIGINT, stop)   # ...even when it was started in the background
desk.start(session="live.config")
try:
    viewer = desk.spawn("wayvnc", VIEWER)
    watching = watched()
    desk.spawn("novnc", ["python3", "-m", "http.server", "6080", "--directory", "/usr/share/novnc"])
    print("live at http://localhost:6080/vnc.html?autoconnect=1&resize=scale&port=5901 (Ctrl+C to stop)", flush=True)
    while True:
        time.sleep(2)
        if viewer.poll() is not None:  # the viewer's server fell over: the desktop is still there, so start it again
            desk.procs.remove(viewer)
            viewer = desk.spawn("wayvnc", VIEWER)
            watching = watched()
except KeyboardInterrupt:
    pass
finally:
    desk.run(["pkill", "-f", "desktop/start.sh"])
    desk.run(["pkill", "-f", "shell/puppet.py"])
    desk.run(["pkill", "-f", "python3 -m chard"])
    desk.stop()
