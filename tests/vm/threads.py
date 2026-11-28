#!/usr/bin/env python3
"""Act III, threads, in the real session. Three weeks of reading, searching and writing are in the
library already, among them a question they keep circling (herons, and how they remember places)
between cakes, tax and football. Then:

  1. A ball of yarn rolls onto the desk: a thread found.
  2. Pressed, it unrolls: a page of everything they touched on it, in order, each linked at its words.
  3. "What have I actually been thinking about?": the Fox shows them their threads.
  4. They step away and come back: the Fox brings a gift, a page they read two months ago and
     forgot, that bears on the thread. Pressed, it opens at the words.

(The Fox's answer comes from a script, not the AI.) Safe beside live mode."""
import http.server
import json
import os
import threading
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.library import Library  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 16378
out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-threads-"))
desk = Desktop(out / "logs", key=False)
script = out / "think.json"
MIND = ("You began by asking whether herons remember places at all; by your essay you had settled on landmarks, "
        "the bend of a river, as what they remember.")
THOUGHT = {"when": "What changed in their thinking", "seconds": 1, "reply": MIND}
script.write_text(json.dumps([THOUGHT]))   # (the scripted answers are used once each, by their place in the list: it stays first)
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_SCRIPTED_THINK=str(script), CHARACTEROS_NO_POWEROFF="1",
                CHARACTEROS_THREADS_AFTER="6")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")

SITE = 16390
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
FORGOTTEN = ("Pigeons and herons both navigate by landmarks. A heron's memory of a river bend can outlast a season, "
             "and it will return to the same place to fish.")
(site / "navigation.html").write_text(f"<!doctype html><title>Navigation in birds</title><h1>Navigation</h1><p>{FORGOTTEN}</p>")
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), lambda *a, **k: http.server.SimpleHTTPRequestHandler(
    *a, directory=str(site), **k))
threading.Thread(target=server.serve_forever, daemon=True).start()
desk.env.update(CHARACTEROS_GIFTS_FROM="0")

DAY, now = 86400, time.time()
at = [0.0]
library = Library(out / "state" / "characteros" / "library.db", clock=lambda: at[0])
for ago, kind, title, source, text in [
        (70, "read", "Navigation in birds", f"http://127.0.0.1:{SITE}/navigation.html", FORGOTTEN),
        (20, "read", "Herons of the Estuary", "https://birds.example/herons",
         "Grey herons return to the same feeding spots for years. Researchers think heron memory for places is spatial "
         "and long lasting, built on landmarks along a river."),
        (19, "read", "Lemon drizzle cake", "https://food.example/lemon",
         "Lemon drizzle cake: butter, sugar, eggs, flour and two lemons. Bake for forty five minutes in a moderate oven."),
        (14, "searched", "do herons remember places", "searched:herons", "they searched google.com for: do herons remember places"),
        (12, "read", "Tax deadlines", "https://gov.example/tax",
         "Quarterly tax returns are due at the end of the month for small businesses with employees and contractors."),
        (9, "read", "How animals remember places", "https://science.example/memory",
         "How animals remember places: the heron, the salmon and the homing pigeon each carry a memory of a route, a landmark "
         "map that lasts for years. Herons in particular revisit the same bends of a river."),
        (6, "read", "Match report", "https://sport.example/match",
         "The match ended in a draw after a late penalty, with the home side pressing for a winner in the final minutes."),
        (2, "wrote", "heron essay", "file:///home/dana/Documents/heron-essay.md",
         "Notes for my essay. Herons and memory: why does a heron come back to one bend of a river? Landmarks, spatial "
         "memory, and what a place means to an animal.")]:
    at[0] = now - ago * DAY
    library.file_away(kind, title, source, text)
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"


def stage(**cmd):
    try:
        return SocketStage(sock)._send(**cmd)
    except (OSError, RuntimeError):
        return None


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def front():
    return next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows() if w.focused), None)


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(stage(cmd="scene")), timeout=40)
    found = wait_for("a thread found", lambda: journal("thread_found"), timeout=40)
    print("found:", found[-1]["args"])
    assert found[-1]["args"]["name"] == "herons and places", found
    desk.run(["sleep", "0.6"])
    desk.screenshot(out / "1-rolling-in.png")
    yarn = wait_for("the yarn on the desk", lambda: (stage(cmd="scene") or {}).get("yarn"), timeout=5)
    desk.run(["sleep", "2"])
    yarn = stage(cmd="scene")["yarn"]
    print("on the desk:", yarn)
    desk.screenshot(out / "2-on-the-desk.png")

    _id, x, y = yarn[0]
    stage(cmd="press", x=x, y=y)
    wait_for("the thread unrolled", lambda: (lambda w: w and w.title.startswith("Your threads"))(front()), timeout=60)
    page = (out / "state" / "characteros" / "threads.html").read_text()
    for title in ("Herons of the Estuary", "do herons remember places", "How animals remember places", "heron essay"):
        assert title in page, title
    assert "Lemon drizzle" not in page and "Tax deadlines" not in page
    assert "What changed in your thinking" in page and "settled on landmarks" in page, "what changed in their thinking"
    desk.run(["sleep", "2.5"])
    desk.screenshot(out / "3-unrolled.png")

    script.write_text(json.dumps([THOUGHT,
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "threads", "say": "Herons, and how they remember places."})}]))
    before = len(journal("threads_shown"))
    SocketStage(sock, who="fox")._send(cmd="said", text="what have I actually been thinking about?")
    wait_for("the Fox showing them", lambda: len(journal("threads_shown")) > before, timeout=30)
    shown = journal("threads_shown")[-1]
    print("the Fox:", shown["character"], shown["args"])
    assert shown["character"] == "fox"

    # 4. Away and back: a gift.
    stage(cmd="signal", name="away")
    desk.run(["sleep", "1"])
    stage(cmd="signal", name="returned")
    brought = wait_for("a gift brought", lambda: journal("gift_brought"), timeout=20)[-1]["args"]
    print("brought:", brought)
    assert brought["title"] == "Navigation in birds" and brought["thread"] == "herons and places", brought
    paper = wait_for("the paper at their feet", lambda: (stage(cmd="scene") or {}).get("gift"), timeout=5)
    desk.run(["sleep", "1.5"])
    desk.screenshot(out / "4-a-gift.png")
    paper = stage(cmd="scene")["gift"]   # (where it lies now: it was still falling when first seen)
    print("pressed the paper at", paper, "->", (stage(cmd="press", x=paper[0], y=paper[1]) or {}).get("hit"))
    wait_for("the gift opened", lambda: (lambda w: w and w.title.startswith("Navigation in birds"))(front()), timeout=30)
    assert journal("gift_opened")
    desk.run(["sleep", "1.5"])
    desk.screenshot(out / "5-opened.png")
    print("PASS: a thread found in three weeks of reading, rolled onto the desk as yarn, unrolled in order, shown when "
          "asked; and a gift from two months ago brought when they came back, opened at its words")
    ok = True
finally:
    desk.stop()
    server.shutdown()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
