#!/usr/bin/env python3
"""Headless test of the Fox's hands, in the real session with the real browser. A grown-up asks
"show me how to find the bread recipes": the Fox's own cursor goes into the page, presses the
Breads button and types in the box, saying each step, while the grown-up's own pointer stays
exactly where they left it (its presses are made inside the page, not with their mouse). Then
they ask "where's the export button?": its cursor goes over, rings the button, and waits; their
pointer arrives, and it knows. (The steps come from a script, not the AI: CHARACTEROS_SCRIPTED_THINK.)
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
(site / "index.html").write_text("""<html><head><title>Bakery - Recipes</title></head>
<body style="font:20px sans-serif;margin:0">
<button id="breads" style="position:absolute;left:0;top:40px;width:100%;height:320px;font-size:40px"
  onclick="document.title='Breads - Recipes';box.style.display='block';box.focus()">Breads</button>
<input id="box" style="display:none;position:absolute;left:40px;top:380px;width:400px;font-size:24px"
  oninput="document.title='Looking for '+box.value+' - Recipes'">
<button id="export" style="position:fixed;right:40px;bottom:30px;font-size:18px">Export</button>
</body></html>""")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 8795), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs")
script = out / "think.json"
script.write_text("[]")
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_DATA_HOME=str(out / "data"),
                XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_SCRIPTED_THINK=str(script))
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "state" / "characteros").mkdir(parents=True)
for pet in ("fox",):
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


def front():
    return next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows() if w.focused), None)


def their_pointer():
    return SocketStage(sock)._send(cmd="pointer").get("at")


person = []


def put_pointer(x, y):
    """Their mouse, moved there. (The VM has no real mouse: a pointer device on their seat stands in.)"""
    if not person:
        os.environ.update(desk.env)
        from chard.hands import Hands
        person.append(Hands(own=False, port=5934))
        person[0].scale = person[0].wide / 1280
    person[0].pointer(x, y)


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"] and s["dock"])(scene()), timeout=40)
    wait_for("the greeting to pass", lambda: not said("fox"), timeout=60)
    subprocess.Popen(["desktop/open-site.sh", "http://127.0.0.1:8795/"], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = wait_for("the recipes page", lambda: (lambda w: w if w and w.title.startswith("Bakery") else None)(front()), timeout=60)
    desk.run(["sleep", "3"])   # (the extension's first report, and the window settled)
    page = front()

    # Their pointer, parked out of the way.
    put_pointer(1150, 600)
    desk.run(["sleep", "0.4"])
    before = wait_for("their pointer", their_pointer, timeout=5)

    # The steps it will take: the middle of the big button, then the box.
    click = {"when": "Take the first step", "reply": json.dumps({"do": "click", "x": page.x + page.w // 2, "y": page.y + int(page.h * 0.42),
                                                                 "label": "Breads", "say": "Breads, the big button in the middle.",
                                                                 "slow": True, "more": True})}
    script.write_text(json.dumps([
        click, click,   # (a click is looked at first, on the screen itself, and asked again with the picture: chard/pilot.py)
        {"when": "Take the next step", "reply": json.dumps({"do": "type", "text": "sourdough", "say": "Then type what you want.", "slow": True})},
        {"when": "Take the next step", "reply": json.dumps({"do": "done", "say": "And there they are."})},
        # (the second turn: it points)
        {"when": "Take the first step", "reply": json.dumps({"do": "point", "words": "Export", "say": "That one."})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="how would I find the bread recipes?")
    wait_for("its cursor in the page", lambda: SocketStage(sock)._send(cmd="together")["stop"], timeout=15)
    for n in range(10):
        desk.run(["sleep", "0.5"])
        if n in (1, 4):
            desk.screenshot(out / f"1-showing-{n}.png")
    wait_for("the job to finish", lambda: journal("pilot_finished"), timeout=40)
    assert wait_for("the page to say so", lambda: (lambda w: w if w and w.title.startswith("Looking for sourdough") else None)(front()),
                    timeout=10), front().title
    steps = journal("pilot_step", "fox")
    assert [(st["args"]["do"], st["args"]["by"], st["args"]["ok"]) for st in steps] == [("click", "page", True), ("type", "page", True)], steps
    assert steps[0]["args"]["say"] == "Breads, the big button in the middle."
    after = their_pointer()
    assert after and abs(after[0] - before[0]) <= 2 and abs(after[1] - before[1]) <= 2, (before, after)
    print(f"shown: Breads pressed and 'sourdough' typed inside the page; their pointer stayed at {after}")

    # "Where's the export button?": its cursor goes there and rings it; theirs arrives.
    wait_for("its cursor to go", lambda: not scene().get("pilot"), timeout=10)
    wait_for("it to be quiet", lambda: not said("fox"), timeout=20)
    SocketStage(sock, who="fox")._send(cmd="said", text="and getting it out of here?")   # (no phrase: it decides to point)
    # (in a page the ring is drawn into the page itself, so it scrolls with the words: chard/company.point)
    lead = wait_for("it to point", lambda: journal("lead"), timeout=15)[0]["args"]
    sx, sy = lead["at"]
    page = front()
    assert lead["to"] == "Export" and lead["in_page"], lead
    assert sx > page.x + page.w * 0.6 and sy > page.y + page.h * 0.7, (lead, page)   # bottom right, where it is...
    # (30 up from the bottom, less however far the page scrolled to bring it into comfortable view: extension/background.ringOnPage)
    assert page.y + page.h - 30 - 13 - 40 <= sy <= page.y + page.h - 30 - 13 + 2, (lead, page)
    desk.run(["sleep", "1.2"])
    desk.screenshot(out / "2-ringed.png")
    put_pointer(sx, sy)
    wait_for("it to know they got there", lambda: journal("led_to"), timeout=10)
    assert journal("led_to")[0]["args"]["arrived"] is True
    assert not journal("think", "sage") and [r["args"]["mode"] for r in journal("pilot_job", "fox")] == ["ask", "ask"]
    print("PASS: the Fox alone; shown how in the page, their own pointer left alone; pointed to Export, and knew when they got there")
finally:
    for hands in person:
        hands.close()
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
