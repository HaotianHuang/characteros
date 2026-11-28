#!/usr/bin/env python3
"""Act II, the Margin, in the real session with the real browser:

  1. Reading about herons, they say "note that this is the bit for my essay": a pencil note goes in
     the page's margin by the words, in their name.
     Asked where the heart of the page is, the Fox leaves only its paw print in the margin by those words.
  2. The tab closed and the page opened again another time: the note and the paw print are back in its margin.
  3. On another page, about salmon, they stay on a paragraph that is like the herons page they read
     last week: once they have read it, a pencil connection appears beside it ("like Field Notes"),
     and it links to the herons page at the very words.

(The Fox's answer comes from a script, not the AI.) Safe beside live mode: ports, folders and a
browser profile of its own, no key. Runs inside the VM."""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.library import Library  # noqa: E402
from chard.margin import Margin  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 15878
SITE = 15890
HERONS = ("What they remember of a good spot is the strange part: a heron will come back to the same bend of a river "
          "years later, as if the place were written into it.")
SALMON = ("Salmon come back to the river they were born in, years later, finding the same stretch of gravel by its smell, "
          "as if the place were written into them.")
FILL = "Wading birds keep to the edges of things: the margin of a lake, the slow side of a river, the mud a tide leaves."
out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-margin-"))
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
page = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{title}</title></head>"
        "<body style='font: 21px serif; margin: 40px 0 40px 60px; max-width: 640px'><main><article><h1>{h1}</h1>{body}"
        "</article></main></body></html>")
(site / "herons.html").write_text(page.format(title="Field Notes - Herons", h1="Herons",
                                              body=f"<p>{FILL}</p><p>{HERONS}</p><p>{FILL}</p>"))
(site / "salmon.html").write_text(page.format(title="River Life - Salmon", h1="Salmon",
                                              body=f"<p>{SALMON}</p><p>{FILL}</p>"))
(site / "index.html").write_text("<!doctype html><title>Start</title><p>Nothing much here.</p>")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), handler)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
# (two sites, as they would be: another page of the same site is never a connection)
HERON_URL, SALMON_URL = f"http://127.0.0.1:{SITE}/herons.html", f"http://localhost:{SITE}/salmon.html"

desk = Desktop(out / "logs", key=False)
script = out / "think.json"
script.write_text("[]")
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_SCRIPTED_THINK=str(script), CHARACTEROS_NO_POWEROFF="1",
                CHARACTEROS_READ_AFTER="8")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")
Library(out / "state" / "characteros" / "library.db", clock=lambda: 1795000000.0).file_away(
    "read", "Field Notes - Herons", HERON_URL, f"{FILL} {HERONS} {FILL}")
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


def open_site(url):
    subprocess.Popen(["desktop/open-site.sh", url], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(scene()), timeout=40)
    wait_for("the greeting to pass", lambda: not said(), timeout=60)
    desk.start_browser(HERON_URL)
    wait_for("the herons page", lambda: (lambda w: w and w.title.startswith("Field Notes"))(front()), timeout=60)
    desk.run(["sleep", "3"])

    # 1. "note that this is the bit for my essay"
    script.write_text(json.dumps([
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "mark", "words": "a heron will come back to the same bend",
                                                              "text": "the bit for my essay", "who": "you", "say": "Noted."})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="note that this is the bit for my essay")
    wait_for("the note kept", lambda: journal("margin_note"), timeout=25)
    assert journal("margin_note")[-1]["args"]["kept"], journal("margin_note")
    desk.run(["sleep", "1"])
    desk.screenshot(out / "1-noted.png")
    kept = Margin(out / "state" / "characteros" / "margin.db").on(HERON_URL)
    print("in the margin:", [(m["words"], m["note"], m["who"]) for m in kept])
    assert kept and kept[0]["who"] == "you"

    # 1b. "Where's the heart of this page?": only its paw print, by the words.
    script.write_text(json.dumps(json.loads(script.read_text()) + [
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "mark", "words": "the margin of a lake, the slow side of a river",
                                                              "paw": True, "say": ""})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="where's the heart of this page?")
    wait_for("its paw print", lambda: len(journal("margin_note")) == 2, timeout=25)
    assert journal("margin_note")[-1]["args"]["kept"], journal("margin_note")
    paws = [m for m in Margin(out / "state" / "characteros" / "margin.db").on(HERON_URL) if m["kind"] == "paw"]
    print("its paw print:", [(m["words"], m["who"]) for m in paws])
    assert len(paws) == 1 and paws[0]["who"] == "fox" and not paws[0]["note"], paws
    wait_for("its cursor to go", lambda: not (scene() or {}).get("pilot"), timeout=30)
    desk.run(["sleep", "1"])
    desk.screenshot(out / "1b-paw.png")

    # 2. Another time: the page opened again, the note is back.
    open_site(f"http://127.0.0.1:{SITE}/")
    wait_for("away from it", lambda: (lambda w: w and w.title.startswith("Start"))(front()), timeout=30)
    desk.run(["sleep", "2"])
    before = len(journal("margin_back"))
    open_site(HERON_URL + "?utm_source=newsletter")
    wait_for("the marks put back", lambda: len(journal("margin_back")) > before, timeout=30)
    back = journal("margin_back")[-1]["args"]
    print("opened again:", back)
    assert back["placed"] == 2, back   # (their note, and its paw print)
    desk.run(["sleep", "1"])
    desk.screenshot(out / "2-back-again.png")

    # 3. On the salmon page, read: a connection to the herons page, in pencil.
    open_site(SALMON_URL)
    wait_for("the salmon page", lambda: (lambda w: w and w.title.startswith("River Life"))(front()), timeout=30)
    wait_for("a connection pencilled in", lambda: journal("margin_connection"), timeout=40)
    made = journal("margin_connection")[-1]["args"]
    print("connection:", made)
    assert made["placed"] and made["to"] == HERON_URL, made
    link = Margin(out / "state" / "characteros" / "margin.db").on(SALMON_URL)[0]
    print("its note and link:", link["note"], link["link"])
    assert link["note"].startswith("like Field Notes") and link["link"].startswith(HERON_URL + "#:~:text=")
    desk.run(["sleep", "1"])
    desk.screenshot(out / "3-connection.png")
    from urllib.parse import unquote
    landed = [unquote(w) for w in link["link"].split("text=", 1)[1].split(",")]
    assert all(part in HERONS for part in landed), ("the link lands across two paragraphs", landed)
    print("PASS: noted in their name, there again next time, and a connection to last week's reading in pencil")
    ok = True
finally:
    desk.stop()
    server.shutdown()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
