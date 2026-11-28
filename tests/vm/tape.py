#!/usr/bin/env python3
"""Act II, undo the world: scrub the Fox's tail backwards and the whole desk rewinds. In the real session
with a real browser: their reading list open in a tab. Asked, the Fox goes to their notes page and tightens
a line in them (two steps). Then its tail is pulled:

  1. a notch back: the line in their notes is as it was, and the page still the notes (held, the tail
     stretches to the pointer and the notch says what the desk was like then);
  2. two notches more: back before it began, the tab back on their reading list, scrolled where it was;
  3. toward its body again, to the end: the notes page, with its line tightened once more.

(The Fox's steps come from a script, not the AI.) Safe beside live mode."""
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
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE, SITE = 16778, 16790
LINE = "Read the heron paper again, maybe, if there is time at some point this week."
TIGHT = "Reread the heron paper this week."

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-tape-"))
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
REPORT = """<script>
setInterval(() => {
  const t = document.getElementById("t");
  document.title = document.body.dataset.name + " " + JSON.stringify({scroll: Math.round(scrollY), text: t ? t.value : null});
}, 150);
</script>"""
(site / "list.html").write_text(
    "<!doctype html><meta charset=utf-8><title>List</title><body data-name=List style='font:20px Georgia,serif;margin:48px'>"
    "<h1>Reading list</h1>" + "".join(f"<p id=p{i}>{i}. A paper about birds and the places they remember, number {i}.</p>" for i in range(1, 60))
    + REPORT)
(site / "notes.html").write_text(
    "<!doctype html><meta charset=utf-8><title>Notes</title><body data-name=Notes style='font:20px Georgia,serif;margin:48px'>"
    f"<h1>Notes</h1><textarea id=t style='width:760px;height:200px;font:19px Georgia,serif'>Herons.\n{LINE}\nBuy milk.</textarea>"
    + REPORT)
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), lambda *a, **k: http.server.SimpleHTTPRequestHandler(
    *a, directory=str(site), **k))
threading.Thread(target=server.serve_forever, daemon=True).start()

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
(out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")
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


def page():
    """Which page the tab is on and how it stands: (name, {"scroll", "text"})."""
    for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows():
        name, _, rest = w.title.partition(" {")
        if name in ("List", "Notes") and rest:
            try:
                return name, json.loads("{" + rest.rsplit(" - Chromium", 1)[0])
            except ValueError:
                return None
    return None


def on(name, text=None):
    p = page()
    return p if p and p[0] == name and (text is None or (p[1]["text"] or "").find(text) >= 0) else None


def tape():
    return (stage(cmd="scene") or {}).get("tape")


def pull(notches, hold=False):
    """Its tail pressed and pulled `notches` frames back (or, less than none, forward)."""
    t = tape()
    fox = SocketStage(sock, who="fox").state()
    back = 1 if t["tail"][0] > fox["x"] else -1
    return (stage(cmd="scrub", x=t["tail"][0], y=t["tail"][1], dx=back * t["notch"] * (notches + 0.4 * (1 if notches > 0 else -1)),
                  dy=-30 if hold else 0, hold=hold) or {}).get("frame")


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s.get("cast") == ["fox"])(stage(cmd="scene")), timeout=40)
    wait_for("the greeting to pass", lambda: not SocketStage(sock, who="fox").state()["saying"], timeout=60)
    subprocess.Popen(["desktop/open-site.sh", f"http://127.0.0.1:{SITE}/list.html#p30"], env=desk.env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for("their reading list", lambda: on("List"), timeout=40)
    desk.run(["sleep", "2"])
    # (they had read down to the middle of it: opened there)
    scrolled = wait_for("scrolled down", lambda: (lambda p: p[1]["scroll"] if p and p[1]["scroll"] > 300 else None)(on("List")), timeout=10)
    print("their list, scrolled to", scrolled)
    desk.run(["sleep", "1.5"])

    script.write_text(json.dumps([
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "go", "say": "", "url": f"http://127.0.0.1:{SITE}/notes.html"})},
        {"when": "Take the next step", "reply": json.dumps({"do": "edit", "say": "", "edits": [{"find": LINE, "put": TIGHT}]})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="tighten the heron line in my notes")
    wait_for("its line in their notes", lambda: on("Notes", TIGHT), timeout=60)
    t = wait_for("its tail, a tape to scrub", lambda: (lambda t: t if t and t["frames"] == 3 and t["at"] == 2 else None)(tape()), timeout=20)
    print("its tape:", t)
    desk.screenshot(out / "1-done.png")

    # 1. A notch back, held.
    print("pulled to", pull(1, hold=True))
    wait_for("their line as it was", lambda: on("Notes", LINE), timeout=20)
    desk.run(["sleep", "0.4"])
    desk.screenshot(out / "2-held.png")
    stage(cmd="scrub", release=True)
    wait_for("the desk at frame 1", lambda: (tape() or {}).get("desk") == 1, timeout=10)

    # 2. Back before it began: their list, where they were in it.
    print("pulled to", pull(2))
    back = wait_for("their list again", lambda: on("List"), timeout=20)
    desk.run(["sleep", "1"])
    back = on("List") or back
    print("their list, at", back[1]["scroll"])
    assert abs(back[1]["scroll"] - scrolled) < 60, (back, scrolled)
    desk.screenshot(out / "3-before.png")

    # 3. Forward again, to the end.
    print("pushed to", pull(-3))
    wait_for("its line once more", lambda: on("Notes", TIGHT), timeout=30)
    wait_for("the desk at the end", lambda: (tape() or {}).get("desk") == 2, timeout=10)
    desk.screenshot(out / "4-again.png")
    assert journal("tape_scrubbed"), "the journal says it was scrubbed"
    print("PASS: pulled by its tail, the desk went back a step (their line as it was), back before it began (their list, "
          "scrolled where it was) and forward again to the end (its line once more)")
    ok = True
finally:
    subprocess.run(["pkill", "-9", "-f", f"user-data-dir={out}/[d]ata"])
    desk.stop()
    server.shutdown()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
