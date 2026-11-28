#!/usr/bin/env python3
"""Headless test of following by the words, in the real session with the real browser: a grown-up
reading a post presses Super+Space (the Fox's box opens, and it stops to listen, at once) and asks "what's
this one getting at?". As they type "this" its cursor is on the post already; its quick first word comes at once,
before the considered answer; and that answer is thought from the words of the page the browser
reported (extension/sense.js), with no screenshot taken for it.

(The answers come from a script, not the AI: CHARACTEROS_SCRIPTED_THINK, the considered one
taking four seconds as the AI might.) Safe beside live mode: ports, folders and a browser profile
of its own, no key, and only its own processes stopped at the end. Runs inside the VM."""
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 17878          # the browser's link (and the memory page and the den after it), not live mode's
SITE = 17890
QUICK = "Herons, yes. A moment."
CONSIDERED = "That patience is the whole trick: an hour still, for one fish."

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-words-"))
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
(site / "index.html").write_text("""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>The patient heron - Field Notes</title></head>
<body style="font: 22px serif; margin: 40px; max-width: 760px"><main><article><h1>The patient heron</h1>
<p>A grey heron will stand in the shallows for an hour for one fish, so still that the fish forget it is there.</p>
<p>When it strikes, the whole hour is spent in a fifth of a second.</p></article></main></body></html>""")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pagesense import a_pdf  # noqa: E402
(site / "heron-paper.pdf").write_bytes(a_pdf("Grey herons hunt by standing still for an hour in the shallows."))
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), handler)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()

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
    wait_for("the page in front", lambda: (lambda w: w and w.title.startswith("The patient heron"))(front()), timeout=60)
    desk.run(["sleep", "4"])   # (the extension's first reports in)
    page = front()
    # Their pointer comes to rest on the post. (The VM has no mouse: a pointer device on their
    # seat stands in, on a port of its own.)
    os.environ.update(desk.env)
    from chard.hands import Hands
    person = Hands(own=False, port=BASE - 7878 + 5934)
    person.scale = person.wide / 1280
    person.at = (page.x + 40, page.y + page.h - 40)
    person.glide(page.x + 220, page.y + 150)
    desk.run(["sleep", "1.5"])
    desk.screenshot(out / "0-reading.png")
    script.write_text(json.dumps([
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": QUICK, "point": "", "settled": False})},
        {"when": "Take the first step", "seconds": 4, "reply": json.dumps({"do": "answer", "say": CONSIDERED})}]))
    # They press Super+Space with nothing selected: the Fox's box opens at once (it stops to
    # listen, and gets ready while they type), with no screenshot.
    SocketStage(sock).signal("ask.selection")
    wait_for("it to stop and listen", lambda: SocketStage(sock, who="fox").state().get("anim") in ("tilt", "sit"), timeout=3)
    wait_for("its box open", lambda: (journal("ask_selection") or [{}])[-1].get("args", {}).get("opened") == "talk", timeout=3)
    desk.screenshot(out / "1-listening.png")
    # While they are still typing, at "this": its cursor is on the post already (nothing sent yet).
    typing_from = time.monotonic()
    for so_far in ("what's", "what's this"):
        SocketStage(sock, who="fox")._send(cmd="drafting", text=so_far)
    wait_for("its cursor on the post as they type", lambda: journal("pointed_at_once"), timeout=4)
    print(f"its cursor was on the post {time.monotonic() - typing_from:.2f}s after they typed \"this\", before they sent it")
    assert not journal("pilot_think") and not journal("first_word"), "something was thought before they sent it"
    asked = time.monotonic()
    SocketStage(sock, who="fox")._send(cmd="said", text="what's this one getting at?")
    wait_for("the first word", lambda: said() == QUICK, timeout=6)
    first = time.monotonic() - asked
    wait_for("the considered answer", lambda: said() == CONSIDERED, timeout=20)
    second = time.monotonic() - asked
    desk.screenshot(out / "2-answered.png")
    turn = journal("pilot_think")
    assert turn, "no turn was thought"
    sent = turn[0]["args"]["sent_to_cloud"]
    words = json.dumps(sent["observed"].get("in_the_browser") or {})
    assert "an hour for one fish" in words, f"the page's words were not in the turn: {words[:600]}"
    assert sent["picture"] is False, "a screenshot was taken for a page whose words it had"
    assert not journal("pilot_looks"), journal("pilot_looks")
    pointed = journal("pointed_at_once")
    assert len(pointed) == 1, f"pointed at while typing, then again when sent: {pointed}"
    print("pointed at once at what their pointer rests on:", pointed[0]["args"]["box"])
    quick = journal("first_word")
    assert quick and quick[0]["args"]["spoke"] and not quick[0]["args"]["settled"], quick
    assert first < second - 2, (first, second)
    print(f"first word after {first:.1f}s, the considered answer after {second:.1f}s; the turn had the page's words and no picture")

    # Again, naming it this time, not "this": as they type its words its cursor finds it; closed
    # unsent (Escape), its cursor goes back.
    wait_for("the Fox to be free", lambda: not scene().get("pilot"), timeout=10)
    SocketStage(sock).signal("ask.selection")
    wait_for("its box open again", lambda: len([r for r in journal("ask_selection") if r["args"].get("opened") == "talk"]) == 2, timeout=3)
    for so_far in ("why does the heron ", "why does the heron stand in the shallows "):
        SocketStage(sock, who="fox")._send(cmd="drafting", text=so_far)
    wait_for("its cursor on what they named", lambda: [r for r in journal("pointed_at_once") if r["args"].get("how") == "named"], timeout=6)
    assert scene().get("pilot"), "its cursor is not out"
    SocketStage(sock, who="fox")._send(cmd="typing_off")
    wait_for("its cursor back when they closed the box unsent", lambda: not scene().get("pilot"), timeout=4)
    print("named as they typed (\"the heron stand in the shallows\"): pointed at, and back again when the box was closed")

    # A paper, open in the browser's own PDF viewer (no page script runs there): asked about, the
    # turn has its words, read apart, and still no screenshot.
    desk.start_browser(f"http://127.0.0.1:{SITE}/heron-paper.pdf")
    wait_for("the paper in front", lambda: (lambda w: w and "heron-paper" in w.title)(front()), timeout=30)
    desk.run(["sleep", "4"])   # (the extension's word that it is a PDF, and its words read)
    wait_for("the Fox to be free", lambda: not scene().get("pilot"), timeout=10)
    script.write_text(json.dumps(json.loads(script.read_text()) +   # (each answer is used once, in order: this one goes after)
                                 [{"when": "Take the first step", "reply": json.dumps({"do": "answer", "say": "Stillness as a hunting method."})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="what's this paper arguing?")
    wait_for("its answer about the paper", lambda: said() == "Stillness as a hunting method.", timeout=20)
    paper = journal("pilot_think")[-1]["args"]["sent_to_cloud"]
    doc = (paper["observed"].get("in_the_browser") or {}).get("the_document_open") or {}
    assert "standing still for an hour" in doc.get("words", ""), json.dumps(paper["observed"])[:800]
    assert paper["picture"] is False, "a screenshot was taken for a PDF whose words it had"
    desk.screenshot(out / "3-the-paper.png")
    print("a PDF in the browser's own viewer: the turn had its words, and no picture")
    print("PASS: a quick first word, then an answer from the words of the page and of a PDF, with no screenshot")
    ok = True
finally:
    desk.stop()
    server.shutdown()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
