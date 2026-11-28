#!/usr/bin/env python3
"""A picture the Fox found, into their writing, in the real session (asked for on 24 November: "the
fox should be able to find the best photo and paste it into the word processor directly"):

  1. Through Write's socket, a picture goes in on a line of its own after the paragraph it suits,
     with its credit under it, small; their caret stays where it was, and the text the Fox reads
     keeps one character where the picture is (so its offsets stay right).
  2. Write saves it into the .docx itself (word/media), and opened again the picture is back.
  3. A contact sheet of Commons' pictures can be drawn here, numbered, for its mind to choose by sight.

No AI is used. Needs the network for Commons (3 only). Safe beside live mode: ports and folders of its own.
"""
import json
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop"))
import wordfile as wf  # noqa: E402
from chard import den, pictures  # noqa: E402
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from chard.writing import Writing  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 18989
PNG = (Path(__file__).resolve().parents[2] / "characters" / "fox" / "sprites")

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-picture-"))
desk = Desktop(out / "logs", key=False)
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999], "glance_minutes": [900, 901]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_NO_POWEROFF="1", CHARACTEROS_WRITE_TEST="1")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
writing = Writing(path_for=lambda pid: Path(desk.runtime_dir) / f"characteros-write-{int(pid)}.sock")
PARAS = ["The hard thing", "I was learning to pipette! it was going to be great.", "Then the results came back haemolysed."]


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def open_write(path):
    before = {w.id for w in windows()}
    desk.spawn(f"write-{time.time()}", [sys.executable, "desktop/write.py", str(path)])
    window = wait_for("Write", lambda: next((w for w in windows() if w.app_id == "org.characteros.Write" and w.id not in before), None),
                      timeout=30)
    wait_for("Write's socket", lambda: writing.here(window.pid), timeout=10)
    return window


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(SocketStage(sock)._send(cmd="scene")), timeout=40)
    doc = wf.blank()
    doc["paragraphs"] = [wf.paragraph(PARAS[0], "title")] + [wf.paragraph(t) for t in PARAS[1:]]
    wf.save(doc, out / "essay.docx")
    # a real picture to put in: one of the Fox's own drawings (or, with the network, a Commons one)
    found = den.commons("pipette", most=3)
    picture = pictures.keep(found[1] if len(found) > 1 else found[0], folder=out / "pictures") if found else None
    if picture is None:
        picture = next(PNG.rglob("*.png"))
    window = open_write(out / "essay.docx")
    desk.run(["sleep", "1"])
    writing._ask(window.pid, {"cmd": "as_them", "text": "", "end": True})   # (their caret at the end)

    # 1. In, after the paragraph it suits, credited, their caret left alone.
    caption = "Pipette, by A. Person, CC BY-SA 4.0, Wikimedia Commons"
    done = writing.picture(window.pid, picture, after="it was going to be great.", caption=caption)
    now = writing.read(window.pid)
    print(f"1. {done}; text now {now['text']!r}; their caret {now['caret']} of {len(now['text'])}")
    assert done and done.get("done"), done
    assert now["text"] == "\n".join([PARAS[0], PARAS[1], "￼", caption, PARAS[2]]), now["text"]
    assert now["caret"] == len(now["text"]), now                          # (their caret: still at the end)
    desk.screenshot(out / "1-picture-in.png")
    edited = writing.write(window.pid, [{"find": "haemolysed", "put": "all haemolysed"}], pace_ms=0)
    assert edited and edited.get("done"), edited                          # (its words still found, past the picture)
    assert "back all haemolysed." in writing.read(window.pid)["text"]

    # 2. Saved into the .docx, and back again when opened.
    desk.run(["sleep", "3"])   # (it saves itself 1.5s after a change)
    with zipfile.ZipFile(out / "essay.docx") as z:
        media = [n for n in z.namelist() if n.startswith("word/media/")]
        body = z.read("word/document.xml").decode()
    print(f"2. in the file: {media}; drawing in the text: {'<wp:inline' in body}")
    assert media and "<wp:inline" in body and caption in body
    desk.run(["swaymsg", f"[con_id={window.id}] kill"])
    again = open_write(out / "essay.docx")
    desk.run(["sleep", "1"])
    back = writing.read(again.pid)["text"]
    print(f"   opened again: {back!r}")
    assert "￼" in back and caption in back, back
    desk.screenshot(out / "2-opened-again.png")

    # 3. A contact sheet, numbered, to choose by sight.
    many = [p for q in ("pipetting laboratory", "blood collection tubes") for p in den.commons(q, most=6)]
    sheet = pictures.sheet(many)
    print(f"3. a sheet of {min(len(many), pictures.MOST_ON_SHEET)}: {len(sheet or b'')} bytes")
    assert sheet and sheet[:8] == b"\x89PNG\r\n\x1a\n"
    (out / "3-sheet.png").write_bytes(sheet)
    ok = True
    print(f"PASS: the picture went in after the paragraph it suits, with its credit, their caret left alone and its offsets "
          f"right; it was saved into the .docx and came back on opening; and a numbered sheet was drawn. Screenshots in {out}")
except Exception:
    import traceback
    traceback.print_exc()
finally:
    desk.stop()
sys.exit(0 if ok else 1)
