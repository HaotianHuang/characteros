#!/usr/bin/env python3
"""Act II, undo the world, in the real session: the essay open in Write, they ask the Fox to
tighten the first sentence and it does (in Write, at its own caret; Write saves as it goes).
Then:

  1. It hands over what it changed as a stack of pages ("I changed essay.md"): the essay's page shows
     its changes, what it wrote marked in orange, with "Put back" and "Keep".
  2. "Put back": the file on disk is as it was before the Fox started (kept as a copy-on-write
     clone the moment it set its paws on it), and Write, with nothing unsaved, shows it so.
  3. "Undo": the Fox's version again. Nothing is lost either way.

(The Fox's step comes from a script, not the AI.) Safe beside live mode."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from chard.writing import Writing  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 16178
BEFORE = "The river was slow and it was brown and it was wide, the way rivers are in summer."
AFTER = "The river was slow, brown and wide, as rivers are in summer."
# (on the VM's own disk, btrfs, not /tmp: the keeping is by clones there, as on a real machine)
home = Path.home() / ".cache" / "characteros-tests"
home.mkdir(parents=True, exist_ok=True)
out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="undo-", dir=home))
docs = out / "home" / "Documents"
docs.mkdir(parents=True, exist_ok=True)
essay = docs / "essay.md"
essay.write_text(f"# Summer\n\n{BEFORE}\n\nThe second paragraph stays as it is.\n")
(docs / "shopping.txt").write_text("eggs\nmilk\n")

desk = Desktop(out / "logs", key=False)
os.environ["XDG_RUNTIME_DIR"] = desk.runtime_dir   # (where Write keeps its socket: to read what it shows)
script = out / "think.json"
script.write_text("[]")
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_SCRIPTED_THINK=str(script), CHARACTEROS_NO_POWEROFF="1",
                CHARACTEROS_WORLD_FOLDERS=str(docs))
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


def front():
    return next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows() if w.focused), None)


def card():
    return (stage(cmd="scene") or {}).get("changed_files")


def press(answer):
    x, y = next((b[1], b[2]) for b in card()["buttons"] if b[0] == answer)
    stage(cmd="press", x=x, y=y)


def in_write():
    w = front()
    shown = Writing().read(w.pid) if w is not None else None
    return (shown or {}).get("text", "")


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(stage(cmd="scene")), timeout=40)
    wait_for("the greeting to pass", lambda: not SocketStage(sock, who="fox").state()["saying"], timeout=60)
    desk.spawn("write", ["python3", "desktop/write.py", str(essay)])
    wait_for("the essay in Write", lambda: (lambda w: w and w.title.startswith("essay"))(front()), timeout=30)
    desk.run(["sleep", "2"])

    script.write_text(json.dumps([
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "edit", "say": "Tighter.",
                                                              "edits": [{"find": BEFORE, "put": AFTER}]})},
        {"when": "Take the next step", "reply": json.dumps({"do": "done", "say": ""})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="tighten my first sentence")
    wait_for("the Fox's sentence saved", lambda: AFTER in essay.read_text(), timeout=40)
    wait_for("what it changed, said", lambda: journal("files_changed"), timeout=30)
    shown = wait_for("the card", card, timeout=10)
    print("the card:", shown["text"], [b[0] for b in shown["buttons"]], shown["pages"])
    assert shown["text"] == "I changed essay.md", shown
    assert shown["pages"] == [["essay.md", None]] and shown["on_top"] == "essay.md", shown
    desk.run(["sleep", "1"])
    desk.screenshot(out / "1-changed.png")

    press("toss")
    wait_for("put back on disk", lambda: BEFORE in essay.read_text(), timeout=10)
    wait_for("Write showing it as it was", lambda: BEFORE in in_write(), timeout=6)
    assert (docs / "shopping.txt").read_text() == "eggs\nmilk\n", "nothing else touched"
    print("put back:", journal("file_put_back")[-1]["args"])
    desk.run(["sleep", "1"])
    desk.screenshot(out / "2-put-back.png")

    wait_for("the card to offer undo", lambda: "forward" in [b[0] for b in (card() or {}).get("buttons", [])], timeout=5)
    press("forward")
    wait_for("the Fox's version again", lambda: AFTER in essay.read_text(), timeout=10)
    wait_for("Write showing that", lambda: AFTER in in_write(), timeout=6)
    kept = list((out / "state" / "characteros" / "before").iterdir())
    print("kept:", [p.name for p in kept], "put forward:", journal("files_put_forward")[-1]["args"])
    print("PASS: what the Fox changed, said; put back as it was, in the file and in Write; and put forward again")
    ok = True
finally:
    desk.stop()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
