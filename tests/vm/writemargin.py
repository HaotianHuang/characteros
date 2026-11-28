#!/usr/bin/env python3
"""Act II, the Margin, in Write: every piece of text gets a margin, their own writing too. In the real session:

  1. Asked about their chapter, the Fox pencils a note beside the line that turns it, in the margin of
     their document (never on top of the words). Asked where the heart of it is: only its paw print.
  2. They pick out words of their own (the keyboard: Ctrl+Shift+Right) and press Ctrl+Alt+M: a small box
     by the words, a line written in it, Enter: their note, in their name, beside the Fox's.
  3. Write closed and the chapter opened again another time: both notes are back beside their words.

Claude's side is scripted (one step: the mark). No key is used. Safe beside live mode."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.margin import Margin  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from chard.writing import Writing  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 16978
CHAPTER = ("The harbour was empty when she arrived. Nobody came to meet the boat. She stood on the wet stones with her "
           "one bag and understood, slowly, that the letter had never been sent.\n\nEven the gulls had gone somewhere else.\n")
FOX_WORDS, FOX_NOTE = "the letter had never been sent", "the turn: she is alone because of herself"
THEIR_WORDS, THEIR_NOTE = "The harbour was empty", "open on the gulls instead?"
PAW_WORDS = "Even the gulls had gone somewhere else"

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-writemargin-"))
out.mkdir(parents=True, exist_ok=True)
desk = Desktop(out / "logs", key=False)
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999], "glance_minutes": [900, 901]}))
script = out / "think.json"
script.write_text("[]")
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_NO_POWEROFF="1", CHARACTEROS_THREADS_AFTER="9999",
                CHARACTEROS_SCRIPTED_THINK=str(script))
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
state = out / "state" / "characteros"
state.mkdir(parents=True, exist_ok=True)
Memory(state / "memory.db", "fox").remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = state / "journal.jsonl"
writing = Writing(path_for=lambda pid: Path(desk.runtime_dir) / f"characteros-write-{int(pid)}.sock")
chapter = out / "chapter.txt"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def open_write():
    desk.spawn("write", [sys.executable, "desktop/write.py", str(chapter)])
    window = wait_for("Write", lambda: next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows()
                                             if w.app_id == "org.characteros.Write" and w.focused), None), timeout=30)
    wait_for("Write's socket", lambda: writing.here(window.pid), timeout=10)
    desk.run(["sleep", "1"])
    return window


def notes(window):
    return sorted((n["who"], n["note"]) for n in (writing.read(window.pid) or {}).get("margin", []))


ok = False
person = None
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(scene()), timeout=40)
    wait_for("the greeting to pass", lambda: not SocketStage(sock, who="fox").state()["saying"], timeout=60)
    chapter.write_text(CHAPTER)
    window = open_write()

    # 1. The Fox's pencil, beside the line that turns the chapter.
    script.write_text(json.dumps([
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "mark", "words": FOX_WORDS, "text": FOX_NOTE,
                                                              "say": "There."})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="where does this chapter turn?")
    row = wait_for("its note", lambda: journal("margin_note"), timeout=30)[-1]["args"]
    print("1. journal:", row)
    assert row["in"] == "write" and row["kept"] and row["who"] == "fox", row
    wait_for("drawn in Write's margin", lambda: notes(window) == [("fox", FOX_NOTE)], timeout=5)
    drawn = writing.read(window.pid)["margin"]
    print("   drawn:", drawn)
    assert drawn[0]["full"], "room in the margin for the whole note"
    wait_for("its cursor to go", lambda: not (scene() or {}).get("pilot"), timeout=30)
    if (scene() or {}).get("verdict"):
        button = next(b for b in scene()["verdict"] if b[0] == "keep")
        SocketStage(sock)._send(cmd="press", x=button[1], y=button[2])
    desk.run(["sleep", "1"])
    desk.screenshot(out / "1-its-pencil.png")

    # 1b. "Where's the heart of it?": only its paw print, by the line that is.
    script.write_text(json.dumps(json.loads(script.read_text()) + [
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "mark", "words": PAW_WORDS, "paw": True, "say": ""})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="where's the heart of it?")
    wait_for("its paw print", lambda: len(journal("margin_note")) == 2, timeout=30)
    wait_for("drawn as a paw", lambda: [n["kind"] for n in writing.read(window.pid)["margin"]] == ["note", "paw"], timeout=5)
    wait_for("its cursor to go", lambda: not (scene() or {}).get("pilot"), timeout=30)
    print("1b. a paw print:", writing.read(window.pid)["margin"][-1])

    # 2. Their own: words picked out with the keyboard, Ctrl+Alt+M, a line, Enter. (Their keyboard: one on
    # their own seat, as a real one is; a tool's keyboard joins a seat of its own.)
    os.environ.update(desk.env)
    from chard.hands import Hands
    person = Hands(own=False, port=BASE - 7878 + 5934)
    person.key("Home", held="ctrl")
    desk.run(["sleep", "0.3"])
    for _ in THEIR_WORDS.split():
        person.key("Right", held=("ctrl", "shift"))
        desk.run(["sleep", "0.1"])
    person.key("m", held=("ctrl", "alt"))
    desk.run(["sleep", "0.8"])
    person.type(THEIR_NOTE, pace=0.03)
    desk.screenshot(out / "2-writing-theirs.png")
    person.key("Return")
    wait_for("their note beside the Fox's", lambda: len(notes(window)) == 3, timeout=8)
    desk.run(["sleep", "0.5"])
    doc = writing.read(window.pid)
    print("2. drawn:", notes(window), [n["at"] for n in doc["margin"]], "widgets:", doc["notes_drawn"])
    assert doc["notes_drawn"] == 3, "no note left behind"
    places = [n["at"] for n in doc["margin"]]
    apart = lambda a, b: a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1]   # noqa: E731
    assert all(apart(a, b) for i, a in enumerate(places) for b in places[i + 1:]), ("none on top of another", places)
    kept = Margin(state / "margin.db").on(str(chapter))
    print("   kept:", sorted((m["who"], m["words"], m["note"]) for m in kept))
    assert sorted((m["who"], m["words"], m["note"], m["kind"]) for m in kept) == sorted([
        ("fox", FOX_WORDS, FOX_NOTE, "note"), ("fox", PAW_WORDS, "", "paw"), ("you", THEIR_WORDS, THEIR_NOTE, "note")]), kept
    assert writing.read(window.pid)["text"] == CHAPTER.rstrip("\n") or writing.read(window.pid)["text"].strip() == CHAPTER.strip(), \
        "the text itself untouched"
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "3-both.png")

    # 3. Another time.
    desk.run(["pkill", "-f", f"desktop/[w]rite.py {chapter}"])   # (only its own: not a Write of live mode's)
    desk.run(["sleep", "1"])
    window = open_write()
    wait_for("all back", lambda: notes(window) == [("fox", ""), ("fox", FOX_NOTE), ("you", THEIR_NOTE)], timeout=8)
    desk.screenshot(out / "4-again.png")
    print("PASS: the Fox's pencil note went in the margin of their chapter in Write, beside the words, and its paw print by the "
          "heart of it; theirs went beside them by Ctrl+Alt+M, one under another; the text was untouched; and all were back "
          "when the chapter was opened again")
    ok = True
finally:
    if person is not None:
        person.close()
    desk.run(["pkill", "-f", f"desktop/[w]rite.py {chapter}"])   # (only its own: not a Write of live mode's)
    desk.stop()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
