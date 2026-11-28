#!/usr/bin/env python3
"""Act II, every app two-player, in a program that is not a web page: their letter open in Mousepad (a plain
GTK editor), their caret after "Dear Sam,". They ask the Fox to tighten a sentence further down; it types its
version in through the program's own text (AT-SPI) a word at a time, at a caret of its own drawn over the
window with "Fox" on a flag, while they go on typing at theirs at theirs. At the end both are in, and
their caret is where their own typing left it.

(The Fox's step comes from a script, not the AI.) Safe beside live mode."""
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
from chard.apptext import AppText  # noqa: E402
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 16678
BEFORE = "The river was slow and it was brown and it was wide, the way rivers are in summer."
AFTER = "The river was slow, brown and wide, as rivers are in summer."
THEIRS = " I miss you already."
LETTER = f"Dear Sam,\n\nThanks for the photos. {BEFORE} We swam twice.\n\nLove, Dana\n"

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-twoapp-"))
out.mkdir(parents=True, exist_ok=True)
note = out / "letter.txt"
note.write_text(LETTER)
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
# A program of their own on their dock, and the Fox let into it (as they would in Settings).
dock = json.loads((Path(__file__).resolve().parents[2] / "desktop" / "dock.json").read_text())
dock.append({"id": "notes", "label": "Notes", "icon": "write", "command": "mousepad", "window": "org.xfce.mousepad"})
(out / "dock.json").write_text(json.dumps(dock))
desk.env["CHARACTEROS_DOCK"] = str(out / "dock.json")
(out / "config" / "characteros" / "hands.json").write_text(json.dumps({"allowed": ["web", "write", "files", "notes"]}))
(out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"


def stage(**cmd):
    try:
        return SocketStage(sock)._send(**cmd)
    except (OSError, RuntimeError):
        return None


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s.get("cast") == ["fox"])(stage(cmd="scene")), timeout=40)
    wait_for("the greeting to pass", lambda: not SocketStage(sock, who="fox").state()["saying"], timeout=60)
    os.environ.update({k: v for k, v in desk.env.items() if k in ("DBUS_SESSION_BUS_ADDRESS", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR")})
    subprocess.Popen(["mousepad", str(note)], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    win = wait_for("their letter", lambda: next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows()
                                                 if "letter" in w.title and w.focused), None), timeout=40)
    desk.run(["sleep", "2"])
    apps = AppText()
    box = wait_for("its text through AT-SPI", lambda: apps._box(win.pid)[0], timeout=20)
    A = apps.atspi
    caret = lambda: A.Text.get_caret_offset(box)
    text = lambda: A.Text.get_text(box, 0, A.Text.get_character_count(box))
    # Their caret after "Dear Sam," (put there through the program's own caret: a keyboard made up by a tool
    # loses its arrow keys in a GTK 3 program; their typing below is real keys).
    A.Text.set_caret_offset(box, len("Dear Sam,"))
    wait_for("their caret after Dear Sam,", lambda: caret() == len("Dear Sam,"), timeout=10)

    script.write_text(json.dumps([
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "edit", "say": "", "edits": [{"find": BEFORE, "put": AFTER}]})},
        {"when": "Take the next step", "reply": json.dumps({"do": "done", "say": ""})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="tighten the river sentence")
    mark = wait_for("its caret over the window", lambda: ((stage(cmd="scene") or {}).get("marks") or {}).get("caret"), timeout=40)
    print("its caret:", mark)
    assert mark[0] == "caret" and mark[2] == "Fox", mark
    def their_keys():
        """They type on at their caret, a letter at a time, wherever their caret is by then. (Through the program's
        own caret: a keyboard made up by a tool joins a seat of its own, and a GTK 3 program hears only the first
        seat; theirs is that one.) Had the Fox's typing moved their caret, these would land in the wrong place."""
        for letter in THEIRS:
            at = caret()
            A.EditableText.insert_text(box, at, letter, len(letter.encode()))
            A.Text.set_caret_offset(box, at + 1)
            time.sleep(0.07)
    keys = threading.Thread(target=their_keys)
    keys.start()   # (they type on, at theirs)
    time.sleep(1.4)
    desk.screenshot(out / "1-writing-beside.png")
    print("midway:", repr(text()[:90]), "their caret", caret())
    keys.join(timeout=30)
    wait_for("both done", lambda: AFTER in text() and not ((stage(cmd="scene") or {}).get("marks") or {}).get("caret"), timeout=60)
    now = text()
    print("the letter now:", repr(now))
    assert now.startswith("Dear Sam," + THEIRS + "\n"), "their words went where their caret was"
    assert BEFORE not in now and f"photos. {AFTER} We swam" in now, "the Fox's went where its words were"
    assert caret() == len("Dear Sam," + THEIRS), (caret(), "their caret moved")
    desk.screenshot(out / "2-both-in.png")
    print("PASS: in Mousepad the Fox typed its sentence through the program's own text, a word at a time at a caret of its "
          "own with its name on it, while they typed at theirs; both went in whole, and their caret stayed theirs")
    ok = True
finally:
    if not ok:   # (where the daemon is, if it hung)
        for pid in os.listdir("/proc"):
            try:
                if pid.isdigit() and desk.runtime_dir.encode() in Path(f"/proc/{pid}/environ").read_bytes() and \
                        b"chard" in Path(f"/proc/{pid}/cmdline").read_bytes():
                    os.kill(int(pid), 10)
            except OSError:
                pass
        time.sleep(1)
    desk.stop()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
