#!/usr/bin/env python3
"""Act III, recall, in the real session with the real browser: "where did I read that thing about
herons coming back to the same place?" The page was read days ago and is in their library. The
Fox opens it again, not at the top but at the very words, scrolled to and lit up: the sentence
they meant is what is on their screen.

(The Fox's answer comes from a script, not the AI: it only says "open" with the page's address;
where on the page is the system's own doing, from their library.) Safe beside live mode: ports,
folders and a browser profile of its own, no key. Runs inside the VM."""
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.library import Library  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 16878          # the browser's link, not live mode's
SITE = 16890
NEEDLE = "a heron will come back to the same bend of a river years later"
FILLER = ["Wading birds keep to the edges of things: the margin of a lake, the slow side of a river, the mud a tide leaves.",
          "A long neck folded in flight is the giveaway; storks and cranes fly with theirs held out straight.",
          "Most of the year they hunt alone, and a heron that finds another on its stretch of bank will see it off."]
out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-recall-"))
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
paragraphs = [FILLER[i % 3] for i in range(36)]
paragraphs[30] = f"What they remember of a good spot is the strange part: {NEEDLE}, as if the place were written into it."
(site / "herons.html").write_text(
    "<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Field Notes - Herons</title></head>"
    "<body style='font: 22px serif; margin: 40px; max-width: 760px'><main><article><h1>Herons</h1>"
    + "".join(f"<p>{p}</p>" for p in paragraphs) + "</article></main></body></html>")
(site / "index.html").write_text("<!doctype html><title>Start</title><p>Nothing much here.</p>")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), handler)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{SITE}/herons.html"

desk = Desktop(out / "logs", key=False)
script = out / "think.json"
script.write_text("[]")
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_SCRIPTED_THINK=str(script), CHARACTEROS_NO_POWEROFF="1")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")
# Read on another day: it is in their library.
Library(out / "state" / "characteros" / "library.db", clock=lambda: 1795000000.0).file_away(
    "read", "Field Notes - Herons", URL, " ".join(paragraphs))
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


def front():
    return next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows() if w.focused), None)


def said():
    return SocketStage(sock, who="fox").state()["saying"]


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(scene()), timeout=40)
    wait_for("the greeting to pass", lambda: not said(), timeout=60)
    desk.start_browser(f"http://127.0.0.1:{SITE}/")
    wait_for("the start page in front", lambda: (lambda w: w and w.title.startswith("Start"))(front()), timeout=60)
    desk.run(["sleep", "3"])
    script.write_text(json.dumps([
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "open", "url": URL, "say": "Field Notes, last week."})},
        {"when": "Take the first step", "reply": json.dumps({"do": "answer", "say": "That bit."})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="where did I read that thing about herons coming back to the same place?")
    wait_for("the page open again", lambda: (lambda w: w and w.title.startswith("Field Notes"))(front()), timeout=30)
    opened = journal("open_page")[-1]["args"]["address"]
    print("opened:", opened)
    assert "#:~:text=" in opened, "not opened at any words"
    context = journal("pilot_think")[0]["args"]["sent_to_cloud"]["observed"]
    print("the library said to open it at:", [h.get("open_at") for h in context.get("from_their_library") or []])
    desk.run(["sleep", "4"])   # (scrolled, and the extension's report of what is on the screen in)
    desk.screenshot(out / "1-at-the-words.png")
    # What is on their screen now, as the browser reports it: asked about it, the turn sees it.
    wait_for("the Fox to be free", lambda: not scene().get("pilot"), timeout=15)
    SocketStage(sock, who="fox")._send(cmd="said", text="what's this bit saying?")
    wait_for("its answer", lambda: said() == "That bit.", timeout=25)
    shown = (journal("pilot_think")[-1]["args"]["sent_to_cloud"]["observed"].get("in_the_browser") or {})
    on_screen = " ".join(shown.get("on_their_screen_now") or [])
    print("on their screen:", on_screen[:300])
    assert NEEDLE in on_screen, "the page did not open at the sentence"
    assert "Herons" not in (shown.get("on_their_screen_now") or [""])[0][:10], "still at the top of the page"
    print("PASS: asked where they read it, the Fox opened the page at the very sentence, lit up")
    ok = True
finally:
    desk.stop()
    server.shutdown()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
