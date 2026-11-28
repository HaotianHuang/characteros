#!/usr/bin/env python3
"""How they seem, from their hands, in a real browser: extension/sense.js measuring real pointer
input in Chromium (sent as the mouse is, through the browser's debugging port, so a disabled
button behaves as it does under a hand), reported through background.js to the sense
(chard/sense.py, chard/unease.py).

Five pages, one each: pressing a button that cannot be pressed (frustrated, about it), shaking
the pointer (frustrated), circling one spot (confused), scrolling back and forth pressing nothing
(lost), and plain reading: moving, scrolling down, pressing a link once, which must be nothing.

Self-contained, and safe beside live mode: a headless Chromium with a profile of its own, a copy
of the extension pointed at a port of its own, and a little server here standing in for the
daemon. Nothing is left running.
"""
import base64
import http.server
import json
import math
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))
from chard.sense import Sense  # noqa: E402

PORT = 7902          # the page, and the daemon's stand-in (not 7878: live mode may have that)
WORDS = "".join(f"<p>Paragraph {n} of the guide: how projects are set up, named and shared with others on the team.</p>" for n in range(60))
PAGES = {
    "/projects/new": """<h1>New project</h1><form onsubmit="return false"><label>Name <input name="name"></label>
        <button id="target" disabled style="margin:40px;padding:20px 40px">Create project</button></form>""" + WORDS[:800],
    "/projects/edit": "<h1>Edit project</h1>" + WORDS,
    "/tools/board": "<h1>The board</h1><div id='target' style='margin:80px;width:400px;height:300px;background:#eee'></div>" + WORDS[:600],
    "/docs/guide": "<h1>The guide</h1>" + WORDS,
    "/docs/reading": "<h1>A long read</h1><p><a id='target' href='#more'>more below</a></p>" + WORDS,
}


class Socket:
    """Just enough of a WebSocket to talk to Chromium's debugging port (the VM has no client library)."""

    def __init__(self, url):
        rest = url.split("://", 1)[1]
        host, path = rest.split("/", 1)
        name, port = host.split(":")
        self.s = socket.create_connection((name, int(port)), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                       f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += self.s.recv(1)
        assert b" 101 " in head.split(b"\r\n")[0], head
        self.n = 0

    def _read(self, n):
        out = b""
        while len(out) < n:
            got = self.s.recv(n - len(out))
            if not got:
                raise ConnectionError("closed")
            out += got
        return out

    def call(self, method, **params):
        self.n += 1
        data = json.dumps({"id": self.n, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        size = len(data)
        head = bytes([0x81]) + (bytes([0x80 | size]) if size < 126 else bytes([0x80 | 126]) + struct.pack(">H", size))
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
        while True:
            first, second = self._read(2)
            size = second & 0x7F
            if size == 126:
                size = struct.unpack(">H", self._read(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", self._read(8))[0]
            body = self._read(size)
            if first & 0x0F == 1:
                reply = json.loads(body)
                if reply.get("id") == self.n:
                    return reply.get("result", {})


def main():
    work = Path(tempfile.mkdtemp(prefix="unease-"))
    ext = work / "ext"
    shutil.copytree(REPO / "extension", ext)
    background = (ext / "background.js").read_text()
    (ext / "background.js").write_text(background.replace("http://127.0.0.1:7878/browser", f"http://127.0.0.1:{PORT}/browser"))
    sense = Sense(private=lambda host: False)
    stuck, lock = [], threading.Lock()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, body, kind):
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            body = PAGES.get(self.path.split("#")[0])
            if body is None:
                self.send_response(404)
                return self.end_headers()
            title = body.split("<h1>")[1].split("</h1>")[0]
            self.send(f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title>"
                      "<style>body{font:16px sans-serif;margin:0 20px} p{margin:0 0 18px}</style></head><body>" + body + "</body></html>",
                      "text/html; charset=utf-8")

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if self.path == "/browser/wait":
                time.sleep(5)
                return self.send(json.dumps({"ready": False}), "application/json")
            if body.get("sense"):
                sense.ingest(body["sense"], body.get("traffic"))
                with lock:
                    stuck.extend(s for s in sense.signals() if s["type"] == "page.stuck")
            self.send(json.dumps({"commands": []}), "application/json")

    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = subprocess.Popen(["chromium-browser", "--headless=new", f"--user-data-dir={work / 'profile'}", "--no-first-run",
                                f"--load-extension={ext}", f"--disable-extensions-except={ext}",
                                "--window-size=1200,900", f"--remote-debugging-port={PORT + 2}", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    failures, results = [], {}
    try:
        tab = None
        for _ in range(40):
            try:
                tab = json.loads(urllib.request.urlopen(urllib.request.Request(
                    f"http://127.0.0.1:{PORT + 2}/json/new?http://127.0.0.1:{PORT}/docs/reading", method="PUT"), timeout=2).read())
                break
            except OSError:
                time.sleep(0.5)
        cdp = Socket(tab["webSocketDebuggerUrl"])
        time.sleep(3)

        def mouse(kind, x, y, **more):
            cdp.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, **more)

        def press(x, y):
            mouse("mousePressed", x, y, button="left", clickCount=1)
            mouse("mouseReleased", x, y, button="left", clickCount=1)

        def target():
            got = cdp.call("Runtime.evaluate", expression="JSON.stringify(document.getElementById('target').getBoundingClientRect())",
                           returnByValue=True)
            b = json.loads(got["result"]["value"])
            return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2

        def visit(path):
            cdp.call("Page.navigate", url=f"http://127.0.0.1:{PORT}{path}")
            time.sleep(2.5)

        def settle(path, seconds=6):
            """What the sense made of the page: told the Fox, and what it knows when they ask."""
            time.sleep(seconds)
            with lock:
                told = [s for s in stuck if s["page"] == PAGES[path].split("<h1>")[1].split("</h1>")[0]]
            context = sense.context() or {}
            results[path] = {"told": [{k: s.get(k) for k in ("mood", "why", "what", "top")} for s in told],
                             "seems": context.get("how_they_seem")}
            return told, context.get("how_they_seem")

        # 1. a button that cannot be pressed, pressed three times
        visit("/projects/new")
        x, y = target()
        for _ in range(3):
            mouse("mouseMoved", x, y)
            press(x, y)
            time.sleep(0.4)
        told, seems = settle("/projects/new", 3)
        if not told or told[0]["mood"] != "frustrated" or told[0]["what"] != "Create project":
            failures.append(f"the disabled button: told {told}")
        if not seems or seems.get("about") != "Create project":
            failures.append(f"the disabled button, when they ask: {seems}")

        # 2. shaking the pointer
        visit("/projects/edit")
        t0 = time.monotonic()
        while time.monotonic() - t0 < 1.3:
            s = (time.monotonic() - t0) / 0.15
            mouse("mouseMoved", 600 + 250 * math.sin(s * math.pi), 400)
            time.sleep(0.02)
        told, _ = settle("/projects/edit", 3)
        if not told or told[0]["mood"] != "frustrated" or "shook" not in told[0]["why"]:
            failures.append(f"shaking: told {told}")

        # 3. circling one spot
        visit("/tools/board")
        cx, cy = target()
        t0 = time.monotonic()
        while time.monotonic() - t0 < 3.5:
            a = (time.monotonic() - t0) * 2 * math.pi
            mouse("mouseMoved", cx + 50 * math.cos(a), cy + 50 * math.sin(a))
            time.sleep(0.02)
        told, seems = settle("/tools/board", 2)
        if (seems or {}).get("mood") != "confused":
            failures.append(f"circling: it seems {seems}, told {told}")

        # 4. scrolling back and forth, pressing nothing
        visit("/docs/guide")
        for n in range(6):
            mouse("mouseWheel", 600, 450, deltaX=0, deltaY=700 if n % 2 == 0 else -700)
            time.sleep(0.9)
        told, seems = settle("/docs/guide", 2)
        if not told or told[0]["mood"] != "lost":
            failures.append(f"scrolling back and forth: told {told}, it seems {seems}")

        # 5. plain reading: nothing
        visit("/docs/reading")
        for n in range(40):
            mouse("mouseMoved", 300 + n * 8, 300 + n * 3)
            time.sleep(0.03)
        for _ in range(3):
            mouse("mouseWheel", 600, 450, deltaX=0, deltaY=400)
            time.sleep(1.5)
        cdp.call("Runtime.evaluate", expression="scrollTo(0, 0)")
        time.sleep(0.5)
        x, y = target()
        mouse("mouseMoved", x, y)
        press(x, y)
        told, seems = settle("/docs/reading", 4)
        if told or seems:
            failures.append(f"plain reading was taken for something: told {told}, it seems {seems}")
    finally:
        os.killpg(browser.pid, 15)
        browser.wait(timeout=10)
        server.shutdown()
        shutil.rmtree(work, ignore_errors=True)
    print(json.dumps(results, indent=1, ensure_ascii=False))
    if failures:
        print("FAIL:\n  " + "\n  ".join(failures))
        sys.exit(1)
    print("ok: frustrated at a button that cannot be pressed and at a shaken pointer, confused circling, lost scrolling back "
          "and forth, and plain reading left alone")


if __name__ == "__main__":
    main()
