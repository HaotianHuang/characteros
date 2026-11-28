#!/usr/bin/env python3
"""Headless test of the page of what the characters remember, in the real session.
"Memory" on the settings card opens it in the browser; it lists what the Fox knows and
what is in the notebook; taking one thing back there takes it from the character itself and
leaves the rest; and the characters do not read the page or file it away.
Runs inside the VM."""
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.notebook import Notebook  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs")
(out / "settings.json").write_text(json.dumps({"read_seconds": 4, "idle_seconds": [9999, 9999], "glance_minutes": [900, 901]}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_DATA_HOME=str(out / "data"),
                XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_FAKE_TIME="15:00")
state = out / "state" / "characteros"
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "cast").write_text("characters/sage\ncharacters/fox\n")   # (the Owl, added in the settings)
state.mkdir(parents=True)
for pet in ("sage", "fox"):
    Memory(state / "memory.db", pet).remember("met")
fox = Memory(state / "memory.db", "fox")
fox.note("likes: big dinosaurs")
fox.note("saw: lighthouses")
book = Notebook(state / "notebook.jsonl")
book.add("you", "i think the map is the joke")
book.add("owl", "It is the joke and the argument.", about="On Exactitude in Science")
sock = f"{desk.runtime_dir}/characteros-stage.sock"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def press(key):
    target = wait_for(f"the {key} button", lambda: next(
        (b for b in (scene() or {}).get("panel", {}).get("buttons", []) if b[0] == key), None)
        if (scene() or {}).get("panel") else None, timeout=8)
    SocketStage(sock)._send(cmd="press", x=target[1], y=target[2])


def address():
    """Where the page was opened: the browser was started with it."""
    lines = subprocess.run(["pgrep", "-fa", "chromium-browser"], capture_output=True, text=True).stdout.split()
    return next((word for word in lines if word.startswith("http://memory.localhost:")), None)


def post(where, body):
    request = urllib.request.Request(where.replace("memory.localhost", "127.0.0.1"), data=json.dumps(body).encode(),
                                     headers={"Host": where.split("/")[2], "Content-Type": "application/json", "X-CharacterOS": "1"})
    with urllib.request.urlopen(request, timeout=5) as answer:
        return json.loads(answer.read())


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["sage", "fox"] and s["dock"])(scene()), timeout=40)
    gear = next(d for d in scene()["dock"] if d[0] == "settings")
    SocketStage(sock)._send(cmd="press", x=gear[1], y=gear[2])
    wait_for("the settings card", lambda: (scene() or {}).get("panel"), timeout=8)
    desk.screenshot(out / "1-card.png")
    press("memory")
    windows = lambda: SwayBackend(desk.env["SWAYSOCK"]).list_windows()
    wait_for("the page in the browser", lambda: any(w.title.startswith("What they remember") for w in windows()), timeout=60)
    assert not scene().get("panel"), "the card stayed up over the page"
    desk.run(["sleep", "2"])
    desk.screenshot(out / "2-page.png")
    where = wait_for("its address", address, timeout=10)
    request = urllib.request.Request(where.replace("memory.localhost", "127.0.0.1"), headers={"Host": where.split("/")[2]})
    page = urllib.request.urlopen(request, timeout=5).read().decode()
    for words in ("What the Fox knows about you", "You told it you like big dinosaurs", "It saw you look at lighthouses",
                  "You said: i think the map is the joke", "Forget everything"):
        assert words in page, f"the page does not say {words!r}"

    # Take one thing back: the Fox no longer has it, and the rest is as it was.
    from chard.remembered import Remembered
    kept = Remembered([("fox", "The Fox")], memory=state / "memory.db")
    dinosaurs = next(i for i in kept.sections()[0]["items"] if "dinosaurs" in i["text"])
    assert post(where + "remove", {"key": "notes:fox", "id": dinosaurs["id"]}) == {"removed": 1}
    assert Memory(state / "memory.db", "fox").notes() == ["saw: lighthouses"], Memory(state / "memory.db", "fox").notes()
    said = Notebook.key(next(r for r in Notebook(state / "notebook.jsonl").rows if r["kind"] == "you"))
    assert post(where + "remove", {"key": "notebook", "id": said}) == {"removed": 1}
    assert "you" not in [r["kind"] for r in Notebook(state / "notebook.jsonl").rows]

    # The characters leave the page alone: not read along with, not kept as something read.
    desk.run(["sleep", "9"])   # (longer than it takes them to count a page as read)
    rows = Notebook(state / "notebook.jsonl").rows
    assert not [r for r in rows if "remember" in r["text"].lower()], rows
    journal = [json.loads(line) for line in (state / "journal.jsonl").read_text().splitlines()]
    assert not [r for r in journal if r["action"] == "think" and "memory.localhost" in json.dumps(r)], "it was sent to be thought about"
    assert [r for r in journal if r["action"] == "forgot"], "taking things back is in the journal"
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    print("PASS: Memory on the settings card opened the page; it listed what the Fox knows and the notebook; one note and one "
          "notebook entry were taken back and the rest stayed; the characters did not read the page")
finally:
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
