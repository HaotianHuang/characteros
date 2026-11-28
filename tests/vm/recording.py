#!/usr/bin/env python3
"""Headless test of recording a sitting, in the real session. Where a recordings folder is
set up there is a record button on the dock. Pressed, it keeps a picture of the screen
twice a second and what is said; a note button appears, and a note typed there is kept with
its moment and a full-size picture; pressed again it stops, and vm/playback.py lays the
sitting out: a timeline with the note in it and a sheet of pictures around the note.
Without the folder there is no such button. Runs inside the VM."""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs")
(out / "settings.json").write_text(json.dumps({"idle_seconds": [9999, 9999]}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_CACHE_HOME=str(out / "cache"),
                CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_RECORDINGS=str(out / "recordings"),
                CHARACTEROS_FAKE_TIME="15:00")
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "cast").write_text("characters/fox\n")
(out / "state" / "characteros").mkdir(parents=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def press(tile):
    spot = next(d for d in scene()["dock"] if d[0] == tile)
    SocketStage(sock)._send(cmd="press", x=spot[1], y=spot[2])


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"] and any(d[0] == "record" for d in s["dock"]))(scene()), timeout=40)
    ids = [d[0] for d in scene()["dock"]]
    assert "record" in ids and "note" not in ids, ids
    desk.run(["sleep", "4"])

    press("record")
    wait_for("the recording to start", lambda: scene()["recording"]["on"], timeout=10)
    folder = Path((out / "recordings" / "latest").read_text().strip())
    wait_for("pictures to be taken", lambda: len(list((folder / "frames").glob("*.jpg"))) >= 4, timeout=20)
    SocketStage(sock, who="fox")._send(cmd="said", text="hello fox")
    wait_for("the fox to answer", lambda: SocketStage(sock, who="fox").state()["saying"], timeout=40)
    desk.run(["sleep", "2"])

    # A note, typed by the record button.
    press("note")
    wait_for("the box for a note", lambda: scene()["typing"] == "@note", timeout=5)
    desk.run(["sleep", "0.4"])
    desk.screenshot(out / "1-note-box.png")
    SocketStage(sock)._send(cmd="said", who="@note", text="the fox should hop when it says hello")
    wait_for("the note to be kept", lambda: scene()["recording"]["notes"] == 1, timeout=10)
    wait_for("its picture", lambda: (folder / "note-01.jpg").exists() and (folder / "note-01.jpg").stat().st_size > 5000, timeout=10)
    desk.run(["sleep", "3"])

    press("record")
    wait_for("the recording to stop", lambda: not scene()["recording"]["on"], timeout=15)
    assert "note" not in [d[0] for d in scene()["dock"]]
    notes = [json.loads(line) for line in (folder / "notes.jsonl").read_text().splitlines()]
    assert notes[0]["text"] == "the fox should hop when it says hello" and notes[0]["t"] > 2, notes
    kinds = [json.loads(line)["kind"] for line in (folder / "events.jsonl").read_text().splitlines()]
    assert "says" in kinds and kinds[-1] == "stop", kinds
    assert (folder / "journal.jsonl").exists()

    laid_out = desk.run([sys.executable, "vm/playback.py", str(folder)], capture_output=True, text=True).stdout
    timeline = (folder / "review" / "timeline.txt").read_text()
    assert "NOTE 1  the fox should hop when it says hello" in timeline, timeline
    assert "says" in timeline and (folder / "review" / "note-01.jpg").stat().st_size > 20000, laid_out
    assert list((folder / "review").glob("story-*.jpg"))
    print(timeline[:900])
    print("PASS: a sitting was recorded with a note in it, and laid out for reading")
finally:
    subprocess.run(["pkill", "-f", "desktop/[r]ecord.py"])
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
