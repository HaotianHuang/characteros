#!/usr/bin/env python3
"""Act II, the Margin: you write there too. In the real session with a real browser, by their own pointer
and keys (a pointer and keyboard on their seat stand in for a mouse):

  1. Reading about herons, they pick out a phrase with the mouse: a small pencil comes up in the margin
     beside it.
  2. They press it and write a line, and Enter: it is kept in the page's margin, in their name, drawn as a
     pencil note beside the words.
  3. The page opened again another time: their note is back in its margin.

No AI. Safe beside live mode."""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.margin import Margin  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE, SITE = 16878, 16890
PHRASE = "come back to the same bend of a river"
NOTE = "the crux, for my essay"

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-pencil-"))
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
(site / "herons.html").write_text("""<!doctype html><meta charset=utf-8><title>Herons</title>
<body style="font:20px/1.5 Georgia,serif;margin:48px;background:#fbf8f1">
<div style="max-width:560px"><h1>Grey herons</h1>
<p>Grey herons stand for an hour in the shallows. What they remember of a good spot is the strange part: a heron will
<span id=phrase>%s</span> years later, as if the place were written into it.</p>
<p>They nest together in tall trees, in colonies that can last a century.</p></div>
<script>
setInterval(() => {
  const box = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; };
  const ends = (el) => { const r = el.getClientRects(), a = r[0], b = r[r.length - 1];   // (it may wrap: from its first line to its last)
    return [Math.round(a.left), Math.round(a.top + a.height / 2), Math.round(b.right), Math.round(b.top + b.height / 2)]; };
  document.title = "Herons " + JSON.stringify({phrase: ends(document.getElementById("phrase")), offer: box(document.querySelector("characteros-pencil-offer")),
    notes: document.querySelectorAll("characteros-pencil").length, picked: String(getSelection()).trim(), size: [innerWidth, innerHeight]});
}, 150);
</script>""" % PHRASE)
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), lambda *a, **k: http.server.SimpleHTTPRequestHandler(
    *a, directory=str(site), **k))
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{SITE}/herons.html"

desk = Desktop(out / "logs", key=False)
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_NO_POWEROFF="1", CHARACTEROS_THREADS_AFTER="9999")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
state = out / "state" / "characteros"
state.mkdir(parents=True, exist_ok=True)
Memory(state / "memory.db", "fox").remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = state / "journal.jsonl"


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def page():
    """(window, how the page stands) for the herons page in front."""
    for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows():
        if w.title.startswith("Herons {") and w.focused:
            try:
                return w, json.loads(w.title[len("Herons "):].rsplit(" - Chromium", 1)[0])
            except ValueError:
                return None
    return None


def on_screen(w, p, x, y):
    """A place in the page, on the screen (the page is the bottom of its window)."""
    return w.x + x, w.y + w.h - p["size"][1] + y


ok = False
person = None
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s.get("cast") == ["fox"])(SocketStage(sock)._send(cmd="scene")), timeout=40)
    wait_for("the greeting to pass", lambda: not SocketStage(sock, who="fox").state()["saying"], timeout=60)
    subprocess.Popen(["desktop/open-site.sh", url], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    w, p = wait_for("the page", lambda: (lambda got: got if got and got[1]["phrase"] else None)(page()), timeout=40)
    desk.run(["sleep", "3"])   # (the extension's first report in, and the margin said to be kept)

    # 1. The phrase picked out with their mouse.
    os.environ.update(desk.env)
    from chard.hands import Hands
    person = Hands(own=False, port=BASE - 7878 + 5934)
    person.scale = person.wide / 1280
    w, p = page()
    x0, y0, x1, y1 = p["phrase"]
    start, end = on_screen(w, p, x0 + 1, y0), on_screen(w, p, x1 - 1, y1)
    person.pointer(*start)
    time.sleep(0.2)
    person.pointer(*start, buttons=1)
    for k in range(1, 13):
        person.pointer(start[0] + (end[0] - start[0]) * k / 12, start[1] + (end[1] - start[1]) * k / 12, buttons=1)
        time.sleep(0.03)
    person.pointer(*end)
    w, p = wait_for("the pencil in the margin", lambda: (lambda got: got if got and got[1]["offer"] else None)(page()), timeout=12)
    print("picked out:", repr(p["picked"]), "the pencil at", p["offer"])
    assert p["picked"] == PHRASE, p["picked"]
    assert p["offer"][0] > x1, "in the margin, to the right of the words"
    desk.screenshot(out / "1-pencil.png")

    # 2. Pressed, a line written, Enter.
    ox, oy, ow, oh = p["offer"]
    person.click(*on_screen(w, p, ox + 13, oy + 12))
    time.sleep(0.5)
    person.type(NOTE, pace=0.03)
    desk.screenshot(out / "2-writing.png")
    person.key("Return")
    note = wait_for("their note kept", lambda: journal("margin_note"), timeout=10)[-1]
    print("journal:", note["args"])
    wait_for("drawn in the margin", lambda: (page() or (None, {}))[1].get("notes", 0) >= 1, timeout=10)
    kept = Margin(state / "margin.db").on(url)
    print("the margin:", [(m["who"], m["words"], m["note"]) for m in kept])
    assert [(m["who"], m["words"], m["note"]) for m in kept] == [("you", PHRASE, NOTE)], kept
    person.pointer(w.x + w.w - 30, w.y + w.h - 30)
    time.sleep(0.6)
    desk.screenshot(out / "3-kept.png")

    # 3. Another time: there again.
    subprocess.run(["pkill", "-f", f"user-data-dir={out}/[d]ata"])
    wait_for("the browser closed", lambda: page() is None, timeout=15)
    subprocess.Popen(["desktop/open-site.sh", url], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for("their note back in the margin", lambda: (page() or (None, {}))[1].get("notes", 0) >= 1, timeout=40)
    desk.run(["sleep", "1"])
    desk.screenshot(out / "4-again.png")
    print("PASS: words picked out with the mouse brought a pencil into the margin; pressed, a line written and Enter, "
          "the note was kept in their name and drawn beside the words; and it was there again another time")
    ok = True
finally:
    if person is not None:
        person.close()
    subprocess.run(["pkill", "-9", "-f", f"user-data-dir={out}/[d]ata"])
    desk.stop()
    server.shutdown()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
