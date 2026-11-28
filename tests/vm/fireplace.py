#!/usr/bin/env python3
"""Act III, the fireplace, in the real session with a real browser:

  1. A page they read, kept in the library, with a pencil mark of theirs in its margin, open in front.
     They press the little fireplace on the floor: a paper flies from the page into the fire and it
     flares; the tab closes; the page is gone from the library, the margin, and the browser's history.
  2. Another page; they ask the Fox to forget it ("forget this one"): the same, by its paws.
  3. The journal says two pages were burnt and how much of each went, never which.

(The Fox's step comes from a script, not the AI.) Safe beside live mode."""
import http.server
import json
import os
import shutil
import sqlite3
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

BASE, SITE = 16478, 16490
out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-fireplace-"))
desk = Desktop(out / "logs", key=False)
script = out / "think.json"
script.write_text("[]")
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_SCRIPTED_THINK=str(script), CHARACTEROS_NO_POWEROFF="1",
                CHARACTEROS_THREADS_AFTER="9999")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
state = out / "state" / "characteros"
state.mkdir(parents=True, exist_ok=True)
Memory(state / "memory.db", "fox").remember("met")

site = out / "site"
site.mkdir(parents=True, exist_ok=True)
PAGES = {"divorce": ("Filing for divorce", "How to file for divorce in your state: the forms, the fees, and the waiting period. "),
         "symptoms": ("Night sweats and fatigue", "Night sweats and fatigue together can have many causes, most of them harmless. ")}
for name, (title, text) in PAGES.items():
    (site / f"{name}.html").write_text(f"<!doctype html><title>{title}</title><body style='font:20px sans-serif;margin:48px'>"
                                       f"<h1>{title}</h1>" + f"<p>{text * 8}</p>" * 4)
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), lambda *a, **k: http.server.SimpleHTTPRequestHandler(
    *a, directory=str(site), **k))
threading.Thread(target=server.serve_forever, daemon=True).start()
url = {name: f"http://127.0.0.1:{SITE}/{name}.html" for name in PAGES}

library = Library(state / "library.db")
for name, (title, text) in PAGES.items():
    library.file_away("read", title, url[name], text * 8)
library.file_away("read", "Herons of the Estuary", "https://birds.example/herons",
                  "Grey herons return to the same feeding spots for years, built on landmarks along a river. " * 2)
Margin(state / "margin.db").keep(url["divorce"], "the forms, the fees", "ask about the fees", who="you")
library.db.close()

sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = state / "journal.jsonl"


def stage(**cmd):
    try:
        return SocketStage(sock)._send(**cmd)
    except (OSError, RuntimeError):
        return None


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def front():
    return next((w for w in windows() if w.focused), None)


def kept(source):
    db = sqlite3.connect(str(state / "library.db"))
    try:
        return db.execute("SELECT count(*) FROM texts WHERE source = ?", (source,)).fetchone()[0]
    finally:
        db.close()


def open_page(name):
    subprocess.Popen(["desktop/open-site.sh", url[name]], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return wait_for(f"{name} in front", lambda: (lambda w: w if w and w.title.startswith(PAGES[name][0]) else None)(front()), timeout=40)


def in_history(name):
    """Visits to it in the browser's own history (a copy of it: the browser keeps it locked)."""
    copy = out / "History.copy"
    shutil.copy(out / "data" / "characteros" / "browser" / "Default" / "History", copy)
    db = sqlite3.connect(str(copy))
    try:
        return db.execute("SELECT count(*) FROM urls WHERE url LIKE ?", (url[name] + "%",)).fetchone()[0]
    finally:
        db.close()


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s.get("cast") == ["fox"] and s.get("dock"))(stage(cmd="scene")), timeout=40)
    wait_for("the greeting to pass", lambda: not SocketStage(sock, who="fox").state()["saying"], timeout=60)
    hearth = wait_for("the fireplace", lambda: (stage(cmd="scene") or {}).get("hearth"), timeout=10)
    print("the fireplace at", hearth)

    # 1. Pressed, with the page in front.
    open_page("divorce")
    desk.run(["sleep", "4"])   # (the browser has it in its history by now)
    assert kept(url["divorce"]) == 1
    print("pressed:", (stage(cmd="press", x=hearth[0], y=hearth[1]) or {}).get("hit"))
    wait_for("the paper in the air", lambda: (stage(cmd="scene") or {}).get("burning"), timeout=5)
    desk.run(["sleep", "0.35"])
    desk.screenshot(out / "1-tossed.png")
    desk.run(["sleep", "0.75"])
    desk.screenshot(out / "2-flare.png")
    burnt = wait_for("the page burnt", lambda: journal("page_burned"), timeout=15)[-1]
    print("burnt:", burnt["args"])
    wait_for("its tab closed", lambda: not any(w.title.startswith(PAGES["divorce"][0]) for w in windows()), timeout=10)
    assert kept(url["divorce"]) == 0, "still in the library"
    assert kept("https://birds.example/herons") == 1, "something else went too"
    assert Margin(state / "margin.db").on(url["divorce"]) == [], "its pencil mark is still there"
    assert "library" in burnt["args"]["forgot"] and "marks" in burnt["args"]["forgot"], burnt

    # 2. Asked: the Fox burns it.
    open_page("symptoms")
    desk.run(["sleep", "4"])
    script.write_text(json.dumps([
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "forget", "say": ""})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="forget this one")
    wait_for("the second page burnt", lambda: len(journal("page_burned")) >= 2, timeout=40)
    wait_for("its tab closed too", lambda: not any(w.title.startswith(PAGES["symptoms"][0]) for w in windows()), timeout=10)
    assert kept(url["symptoms"]) == 0
    desk.run(["sleep", "1"])
    desk.screenshot(out / "3-asked.png")

    # 3. Nothing in the journal says which; nor in the browser's history.
    text = journal_file.read_text()
    burns = [r for r in journal("page_burned")]
    print("the journal:", [r["args"] for r in burns])
    for r in burns:
        assert "127.0.0.1" not in json.dumps(r) and "divorce" not in json.dumps(r).lower(), r
    subprocess.run(["pkill", "-f", f"user-data-dir={out}/[d]ata"])   # (the browser closed, so its history is written out)
    desk.run(["sleep", "2"])
    gone = {name: in_history(name) for name in PAGES}
    print("in the browser's history:", gone)
    assert gone == {"divorce": 0, "symptoms": 0}, gone
    print("PASS: pressed, the page in front flew into the fire and was forgotten everywhere (library, margin, browser "
          "history, its tab); asked, the Fox did the same; and the journal says only that two pages burnt")
    ok = True
finally:
    subprocess.run(["pkill", "-9", "-f", f"user-data-dir={out}/[d]ata"])
    desk.stop()
    server.shutdown()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
