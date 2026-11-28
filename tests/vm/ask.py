#!/usr/bin/env python3
"""Headless test of saying things in the box on the dock, in the real session with the
real browser: what a first user actually did. They have typed the start of a story into a
writing pad on the web. "where should it go next", typed into the dock's box, is a question
for the Owl (not a goal), and the Owl is shown what they wrote in the page. "I'm meant to be
writing a story" is a goal, and goes on the dock. "can you close my windows" is done: the
Fox shuts each one. "open the terminal" opens it. Runs inside the VM."""
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
site = out / "site"
site.mkdir(parents=True)
(site / "index.html").write_text("""<html><head><title>Blank Pad</title></head><body style="font:18px sans-serif;margin:40px">
<p>blank pad &middot; login &middot; instructions &middot; save</p><textarea id="pad" style="width:560px;height:300px;font:18px serif"></textarea>
<script>document.getElementById("pad").value = "It started out with a kiss, how did it end up like this";</script></body></html>""")
DOC = "The lighthouse keeper had not spoken to anyone in eleven years, which suited the gulls."


class handler(http.server.SimpleHTTPRequestHandler):
    """The writing pad, and a stand-in for a Google Doc: a page that draws its words as a
    picture (so there is nothing in it to read) and gives them as plain text when asked."""

    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(site), **k)

    def do_GET(self):
        if self.path.startswith("/document/d/abc123/export"):
            body, kind = DOC.encode(), "text/plain; charset=utf-8"
        elif self.path.startswith("/document/d/abc123/"):
            body, kind = (b"<html><head><title>Lighthouse - Documents</title></head><body style='margin:0;background:#f1f3f4'>"
                          b"<canvas width=900 height=500 style='background:#fff;margin:30px'></canvas></body></html>"), "text/html"
        else:
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass
server = http.server.ThreadingHTTPServer(("127.0.0.1", 8795), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs")
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_DATA_HOME=str(out / "data"),
                XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_FAKE_TIME="15:00")
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "cast").write_text("characters/sage\ncharacters/fox\n")   # (the Owl, added in the settings)
(out / "state" / "characteros").mkdir(parents=True)
for pet in ("sage", "fox"):
    Memory(out / "state" / "characteros" / "memory.db", pet).remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def journal(action, who=None):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action and (who is None or r["character"] == who)]


def said(who):
    return SocketStage(sock, who=who).state()["saying"]


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def in_the_dock_box(text):
    spot = scene()["goal"]["button"]
    SocketStage(sock)._send(cmd="press", x=spot[0], y=spot[1])
    wait_for("the dock's box", lambda: scene()["typing"] == "@goal", timeout=5)
    SocketStage(sock)._send(cmd="said", who="@goal", text=text)


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["sage", "fox"] and s["dock"])(scene()), timeout=40)
    desk.run(["sleep", "12"])   # (its greeting, which with an AI takes a few seconds to arrive)
    wait_for("the greeting to pass", lambda: not said("sage") and len(journal("think_result")) >= len(journal("think")), timeout=60)
    subprocess.Popen(["desktop/open-site.sh", "http://127.0.0.1:8795/"], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for("the writing pad", lambda: [w for w in windows() if w.title.startswith("Blank Pad")], timeout=60)
    desk.run(["sleep", "4"])

    # A question in the dock's box is a question, and the Owl is shown their own writing.
    before = len(journal("think_result"))
    in_the_dock_box("where should it go next")
    line = wait_for("the Owl to answer", lambda: len(journal("think_result")) > before and said("sage")
                    or said("sage") and "cloud" in said("sage") and said("sage"), timeout=90)
    print("asked where the story should go; the Owl:", line)
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "1-asked.png")
    assert scene()["goal"]["text"] == "", "a question was taken for a goal: " + scene()["goal"]["text"]
    assert not journal("goal_set")
    thought = [r for r in journal("think_result")[before:] if r["args"].get("reply")]
    if thought:   # it has an AI to think with: it was shown the story, not only the site
        seen = journal("think")[-1]["args"]["sent_to_cloud"]["observed"]
        assert "started out with a kiss" in json.dumps(seen.get("they_wrote_in_this_page", "")), list(seen)
    wait_for("it to finish", lambda: not said("sage"), timeout=60)

    # A document that is drawn as a picture (as Google Docs are): its words are asked for, and read.
    subprocess.Popen(["desktop/open-site.sh", "http://127.0.0.1:8795/document/d/abc123/edit"], env=desk.env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for("the document", lambda: [w for w in windows() if w.title.startswith("Lighthouse") and w.focused], timeout=60)
    desk.run(["sleep", "3"])
    before = len(journal("think_result"))
    in_the_dock_box("is this opening any good?")
    line = wait_for("the Owl to answer", lambda: len(journal("think_result")) > before and said("sage")
                    or said("sage") and "cloud" in said("sage") and said("sage"), timeout=90)
    print("asked about a document drawn as a picture; the Owl:", line)
    if [r for r in journal("think_result")[before:] if r["args"].get("reply")]:
        seen = journal("think")[-1]["args"]["sent_to_cloud"]["observed"]
        assert "lighthouse keeper" in json.dumps(seen.get("they_wrote_in_this_page", "")), list(seen)
    wait_for("it to finish", lambda: not said("sage"), timeout=60)

    # A goal in the same box is a goal.
    in_the_dock_box("I'm meant to be writing a story")
    wait_for("the goal on the dock", lambda: scene()["goal"]["text"] == "writing a story", timeout=10)
    wait_for("it to finish", lambda: not said("sage"), timeout=30)

    # Asked to close the windows, they are closed: the Fox does it.
    subprocess.Popen(["mousepad"], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for("a second window", lambda: len(windows()) == 2, timeout=30)   # (the browser, with its tabs, and the editor)
    SocketStage(sock, who="sage")._send(cmd="said", text="can you close my windows")
    wait_for("the windows to be shut", lambda: not windows(), timeout=60)
    assert len(journal("close_window", "fox")) == 2, journal("close_window")
    print("asked to close the windows; the Fox shut", len(journal("close_window", "fox")), "| the Owl:", said("sage"))

    # ...and to open something, it is opened.
    in_the_dock_box("open the terminal")
    wait_for("the terminal", lambda: [w for w in windows() if w.app_id == "foot"], timeout=30)
    print("PASS: a question in the dock's box went to the Owl with what they had written; a goal became the goal; "
          "the Fox closed the windows when asked; the terminal opened when asked")
finally:
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    subprocess.run(["pkill", "-f", "^foot"])
    subprocess.run(["pkill", "-f", "[m]ousepad"])
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
