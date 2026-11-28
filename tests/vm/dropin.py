#!/usr/bin/env python3
"""Headless test of a character dropping in to write a line, in the real session.
In a web page: asked to "drop in", the Fox puts on its headset, a cursor of its own appears
with its name on it, and a sentence is typed at the caret of what they were writing; "Take
it back" removes exactly that sentence. In the text editor the sentence is typed by a second
seat of the compositor (a second pointer and keyboard beside the person's), and Tab keeps it.
(It needs the AI service to have a sentence to write; without one the Fox says it has nothing.)
Runs inside the VM."""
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
START = "The lighthouse keeper had not spoken to anyone in eleven years."
(site / "index.html").write_text(f"""<html><head><title>pad:{START}</title></head><body style="font:18px sans-serif;margin:40px">
<textarea id="p" style="width:620px;height:260px;font:20px serif">{START}</textarea>
<script>const p = document.getElementById("p"); p.focus(); p.setSelectionRange(p.value.length, p.value.length);
p.addEventListener("input", () => document.title = "pad:" + p.value);</script></body></html>""")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 8797), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs")
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999], "glance_minutes": [900, 901]}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_DATA_HOME=str(out / "data"),
                XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_FAKE_TIME="15:00")
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "cast").write_text("characters/sage\ncharacters/fox\n")   # (the Owl, added in the settings)
(out / "state" / "characteros").mkdir(parents=True)
for pet in ("sage", "fox"):
    Memory(out / "state" / "characteros" / "memory.db", pet).remember("met")
(out / "chapter.txt").write_text("Chapter one. The harbour was empty when she arrived. ")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def pad():
    return next((w.title for w in windows() if w.title.startswith("pad:")), "")


def fox_says():
    return SocketStage(sock, who="fox").state()["saying"]


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["sage", "fox"] and s["dock"])(scene()), timeout=40)
    desk.run(["sleep", "12"])
    wait_for("the greeting to pass", lambda: len(journal("think_result")) >= len(journal("think")), timeout=60)
    if not journal("think"):
        SocketStage(sock, who="fox")._send(cmd="said", text="drop in")
        wait_for("the Fox to say it has nothing", lambda: fox_says() and ("nothing" in fox_says().lower()), timeout=30)
        print("PASS: with no AI service there is no line to write, and the Fox says so")
        sys.exit(0)

    # In a web page: the sentence is typed at their caret, and can be taken back exactly.
    subprocess.Popen(["desktop/open-site.sh", "http://127.0.0.1:8797/"], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for("the writing pad", lambda: pad(), timeout=60)
    desk.run(["sleep", "4"])
    SocketStage(sock, who="fox")._send(cmd="said", text="drop in and write the next line")
    wait_for("the Fox to drop in", lambda: (scene().get("pilot") or {}).get("who") == "fox", timeout=30)
    wait_for("it to say so", lambda: fox_says() and "ropping in" in fox_says(), timeout=20)
    wait_for("it to be typing", lambda: (scene().get("pilot") or {}).get("typing"), timeout=60)
    desk.run(["sleep", "1.2"])
    desk.screenshot(out / "1-typing-in-the-page.png")
    choice = wait_for("keep or take back", lambda: scene().get("verdict"), timeout=90)
    wrote = pad()[len("pad:"):]
    print("in the page it wrote:", wrote[len(START):].replace(" - Chromium", ""))
    assert wrote.startswith(START) and len(wrote.replace(" - Chromium", "")) > len(START) + 12, wrote
    assert journal("wrote_line")[-1]["args"]["by"] == "page"
    desk.screenshot(out / "2-keep-or-take-back.png")
    undo = next(b for b in choice if b[0] == "undo")
    SocketStage(sock)._send(cmd="press", x=undo[1], y=undo[2])
    wait_for("the sentence to be taken back", lambda: pad().replace(" - Chromium", "") == "pad:" + START, timeout=30)
    wait_for("its cursor to go", lambda: not scene().get("pilot"), timeout=20)
    assert journal("line_taken_back")
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    wait_for("the browser to go", lambda: not windows(), timeout=20)

    # In the text editor: typed by a seat of its own, beside theirs; Tab keeps it.
    subprocess.Popen(["mousepad", str(out / "chapter.txt")], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    editor = wait_for("the editor", lambda: next((w for w in windows() if "ousepad" in w.app_id), None), timeout=30)
    desk.run(["sleep", "3"])
    seats = [s["name"] for s in json.loads(desk.run(["swaymsg", "-t", "get_seats"], capture_output=True, text=True).stdout)]
    assert len(seats) == 2, f"the characters have no seat of their own beside the person's: {seats}"
    SocketStage(sock, who="fox")._send(cmd="said", text="write the next sentence")
    wait_for("it to be typing", lambda: (scene().get("pilot") or {}).get("typing"), timeout=90)
    desk.run(["sleep", "1.0"])
    desk.screenshot(out / "3-typing-in-the-editor.png")
    wait_for("keep or take back", lambda: scene().get("verdict"), timeout=90)
    assert journal("wrote_line")[-1]["args"]["by"] == "seat"
    assert wait_for("the editor to show it has changed", lambda: next(w for w in windows() if "ousepad" in w.app_id).title.startswith("*"), timeout=10)
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "4-in-the-editor.png")
    desk.run([sys.executable, "desktop/poke.py", "line", "keep"])   # what Tab does while the choice is up
    wait_for("it to be kept", lambda: journal("line_kept"), timeout=10)
    wait_for("its cursor to go", lambda: not scene().get("pilot"), timeout=20)
    print("PASS: the Fox dropped in with a cursor of its own; a sentence was typed at the caret in a web page and taken back; "
          "in the editor it was typed by a second seat and kept")
finally:
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    subprocess.run(["pkill", "-f", "[m]ousepad"])
    subprocess.run(["pkill", "-f", "characteros-hands"])
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
