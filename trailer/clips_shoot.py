#!/usr/bin/env python3
"""Deterministic native 1280x720@60Hz SwayIPC shooter for 6 standalone CharacterOS feature clips.

Run inside the Fedora VM:
  python3 bridge/run.py --timeout 420 -- python3 trailer/clips_shoot.py [all|1..6]
"""
from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from chard.backend import SwayBackend  # noqa: E402
from chard.library import Library  # noqa: E402
from chard.margin import Margin  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from chard.writing import Writing  # noqa: E402
from trailer.capture import Recorder, SwayIPC  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402
from vm.pointer import VirtualPointer  # noqa: E402

RAW_CLIPS = REPO / "trailer" / "raw_clips"
RAW_CLIPS.mkdir(parents=True, exist_ok=True)


def launch(tag: str, port: int, fake_time: str = "14:00", think_script=None,
           extra_env: dict | None = None, base_dir: Path | None = None,
           cast: list[str] | None = None, dock_override: list | None = None,
           hands_allowed: list[str] | None = None):
    if base_dir is not None:
        base_dir.mkdir(parents=True, exist_ok=True)
        out = Path(tempfile.mkdtemp(prefix=f"clip-{tag}-", dir=base_dir))
    else:
        out = Path(tempfile.mkdtemp(prefix=f"characteros-clip-{tag}-"))
    desk = Desktop(out / "logs", key=False)
    (out / "settings.json").write_text(json.dumps({
        "read_seconds": 9999,
        "idle_seconds": [9999, 9999],
        "glance_minutes": [900, 901],
    }))
    sf = out / "think.json"
    sf.write_text(json.dumps(think_script if think_script is not None else []))
    desk.env.update(
        CHARACTEROS_PORT=str(port),
        CHARACTEROS_SETTINGS=str(out / "settings.json"),
        CHARACTEROS_FAKE_TIME=fake_time,
        CHARACTEROS_NO_POWEROFF="1",
        CHARACTEROS_THREADS_AFTER="9999",
        CHARACTEROS_SCRIPTED_THINK=str(sf),
        XDG_STATE_HOME=str(out / "state"),
        XDG_CONFIG_HOME=str(out / "config"),
        XDG_DATA_HOME=str(out / "data"),
        XDG_CACHE_HOME=str(out / "cache"),
    )
    if extra_env:
        desk.env.update(extra_env)
    cfg = out / "config" / "characteros"
    st = out / "state" / "characteros"
    cfg.mkdir(parents=True, exist_ok=True)
    st.mkdir(parents=True, exist_ok=True)
    (cfg / "name").write_text("Alex\n")
    if cast:
        (cfg / "cast").write_text("\n".join(cast) + "\n")
    if dock_override is not None:
        df = out / "dock.json"
        df.write_text(json.dumps(dock_override))
        desk.env["CHARACTEROS_DOCK"] = str(df)
    if hands_allowed is not None:
        (cfg / "hands.json").write_text(json.dumps({"allowed": hands_allowed}))
    pets = ["sage", "fox"] if cast and any("sage" in c for c in cast) else ["fox"]
    for p in pets:
        Memory(st / "memory.db", p).remember("met")
    desk.start(session="trailer.config")
    sock = f"{desk.runtime_dir}/characteros-stage.sock"
    expected_cast = pets
    wait_for("session", lambda: (lambda s: s and s.get("cast") == expected_cast)(SocketStage(sock)._send(cmd="scene")), timeout=40)
    SocketStage(sock)._send(cmd="sound_settings", on=False)
    for p in pets:
        wait_for(f"{p} greeting clear", lambda who=p: not SocketStage(sock, who=who).state().get("saying"), timeout=45)
    time.sleep(1.0)
    with SwayIPC(desk.env["SWAYSOCK"]) as ipc:
        for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows():
            if w.title == "python3":
                ipc.command(f"[con_id={w.id}] move scratchpad")
    return out, desk, sock, sf


def wins(desk):
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def stage(sock, **cmd):
    try:
        return SocketStage(sock)._send(**cmd)
    except (OSError, RuntimeError):
        return None


def fox(sock):
    try:
        return SocketStage(sock, who="fox").state()
    except (OSError, RuntimeError):
        return {}


def journal_rows(out: Path, action: str):
    jf = out / "state" / "characteros" / "journal.jsonl"
    if not jf.exists():
        return []
    return [json.loads(l) for l in jf.read_text().splitlines() if l.strip() and json.loads(l).get("action") == action]


# ---- CLIP 1: Burn to Forget (Fireplace) -------------------------------------

def clip_01_burn_to_forget():
    print("\n=== CLIP 01: BURN TO FORGET (FIREPLACE) ===", flush=True)
    site = Path(tempfile.mkdtemp(prefix="clip-fire-site-"))
    title = "Medical Notes — Private Symptom Check"
    body_txt = (
        "Checking symptoms privately should never linger in your AI's long-term memory. "
        "One click on the hearth tosses this page straight into the fire: gone from the library, "
        "gone from your margin notes, and gone from browser history."
    )
    (site / "private.html").write_text(
        f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title>"
        "<style>body{margin:0;background:#fffdf9;color:#1c1917;font-family:Georgia,serif;}"
        ".bar{padding:12px 36px;border-bottom:1px solid #e7e2d8;font:700 13px Inter,sans-serif;"
        "letter-spacing:.08em;text-transform:uppercase;color:#b91c1c;background:#fef2f2;}"
        "main{max-width:680px;margin:24px 36px;}h1{font-size:32px;margin:0 0 16px;}"
        "p{font-size:21px;line-height:1.55;color:#292524;}</style></head><body>"
        "<div class='bar'>Private Health Lookup · Local Browser</div><main>"
        f"<h1>{title}</h1><p>{body_txt}</p>"
        "<p style='color:#78716c'>Margin note pinned: ask doctor next Tuesday.</p></main></body></html>"
    )
    srv = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k),
    )
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/private.html"

    out, desk, sock, _ = launch("fire", port=17478, fake_time="15:00")
    try:
        st = out / "state" / "characteros"
        lib = Library(st / "library.db")
        lib.file_away("read", title, url, body_txt)
        lib.db.close()
        Margin(st / "margin.db").keep(url, "never linger", "ask doctor next Tuesday", who="you")

        hearth = wait_for("hearth", lambda: (stage(sock, cmd="scene") or {}).get("hearth"), timeout=15)
        subprocess.Popen(["desktop/open-site.sh", url], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        w = wait_for("private page", lambda: next((x for x in wins(desk) if title in x.title), None), timeout=40)
        with SwayIPC(desk.env["SWAYSOCK"]) as ipc:
            ipc.command(f"[con_id={w.id}] floating enable, resize set 820 480, move position 150 95, focus")
        SocketStage(sock, who="fox")._send(cmd="jump_to", x=1060, y=640)
        time.sleep(2.5)  # let extension register page in history & daemon

        with VirtualPointer(desk.env) as mouse:
            hx, hy = int(hearth[0]), int(hearth[1])
            mouse.move_to(780, 420)
            time.sleep(0.25)
            with Recorder(desk.env, "01_burn_to_forget", out_dir=RAW_CLIPS) as rec:
                time.sleep(0.6)
                # Smooth cursor glide down to the cozy fireplace in bottom-right corner
                for k in range(16):
                    u = k / 15
                    mouse.move_to(round(780 + (hx - 780) * u), round(420 + (hy - 420) * u))
                rec.mark("click")
                stage(sock, cmd="press", x=hx, y=hy)
                wait_for("burning", lambda: (stage(sock, cmd="scene") or {}).get("burning"), timeout=6)
                rec.mark("burn_fly")
                wait_for("burned", lambda: journal_rows(out, "page_burned"), timeout=15)
                rec.mark("burned")
                time.sleep(2.6)
        print("  -> 01_burn_to_forget:", rec.marks, flush=True)
    finally:
        srv.shutdown()
        desk.stop()


# ---- CLIP 2: Fox Pencils Margin Notes & Paw Print ---------------------------

def clip_02_margin_notes():
    print("\n=== CLIP 02: FOX PENCILS MARGIN NOTES ===", flush=True)
    out, desk, sock, sf = launch("margin", port=17578, fake_time="15:00")
    try:
        docs = out / "Documents"
        docs.mkdir(exist_ok=True)
        chapter = docs / "harbour-chapter.md"
        chapter.write_text(
            "# Chapter Four — Low Tide\n\n"
            "The harbour was empty when she arrived. Nobody came to meet the boat. "
            "She stood on the wet stones with her one bag and understood, slowly, "
            "that the letter had never been sent.\n\n"
            "Even the gulls had gone somewhere else.\n"
        )
        desk.spawn("write", [sys.executable, "desktop/write.py", str(chapter)])
        w = wait_for("Write", lambda: next((x for x in wins(desk) if x.app_id == "org.characteros.Write"), None), timeout=30)
        writing = Writing(path_for=lambda pid: Path(desk.runtime_dir) / f"characteros-write-{int(pid)}.sock")
        wait_for("Write socket", lambda: writing.here(w.pid), timeout=12)
        with SwayIPC(desk.env["SWAYSOCK"]) as ipc:
            ipc.command(f"[con_id={w.id}] floating enable, resize set 1140 540, move position 85 85, focus")
        SocketStage(sock, who="fox")._send(cmd="jump_to", x=1140, y=640)
        time.sleep(1.0)

        sf.write_text(json.dumps([
            {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
            {"when": "Take the first step", "reply": json.dumps({
                "do": "mark",
                "words": "the letter had never been sent",
                "text": "the turn: she is alone because of herself",
                "say": "Right here.",
            })},
            {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
            {"when": "Take the first step", "reply": json.dumps({
                "do": "mark",
                "words": "Even the gulls had gone somewhere else",
                "paw": True,
                "say": "",
            })},
        ]))

        with Recorder(desk.env, "02_margin_notes", out_dir=RAW_CLIPS) as rec:
            time.sleep(0.5)
            rec.mark("ask_note")
            SocketStage(sock, who="fox")._send(cmd="said", text="where does this chapter turn?")
            wait_for("margin_note 1", lambda: len(journal_rows(out, "margin_note")) >= 1, timeout=25)
            rec.mark("note_drawn")
            wait_for("cursor clear", lambda: not (stage(sock, cmd="scene") or {}).get("pilot"), timeout=25)
            if (stage(sock, cmd="scene") or {}).get("verdict"):
                btn = next(b for b in stage(sock, cmd="scene")["verdict"] if b[0] == "keep")
                stage(sock, cmd="press", x=btn[1], y=btn[2])
            time.sleep(1.1)
            rec.mark("ask_paw")
            SocketStage(sock, who="fox")._send(cmd="said", text="where's the heart of it?")
            wait_for("margin_note 2", lambda: len(journal_rows(out, "margin_note")) >= 2, timeout=25)
            rec.mark("paw_drawn")
            time.sleep(2.2)
        print("  -> 02_margin_notes:", rec.marks, flush=True)
    finally:
        desk.stop()


# ---- CLIP 3: 1-Click Undo the World (Copy-on-Write Diff Card) ---------------

def clip_03_undo_the_world():
    print("\n=== CLIP 03: 1-CLICK UNDO THE WORLD ===", flush=True)
    BEFORE = "The river was slow and it was brown and it was wide, the way rivers are in summer."
    AFTER = "The river was slow, brown and wide, as rivers are in summer."
    cache_home = Path.home() / ".cache" / "characteros-clips"
    out_pre = Path(tempfile.mkdtemp(prefix="clip-undo-docs-", dir=cache_home)) if cache_home.exists() or not cache_home.mkdir(parents=True, exist_ok=True) else Path(tempfile.mkdtemp(prefix="clip-undo-docs-", dir=cache_home))
    docs = out_pre / "Documents"
    docs.mkdir(parents=True, exist_ok=True)
    essay = docs / "essay.md"
    essay.write_text(f"# Summer River\n\n{BEFORE}\n\nThe second paragraph stays untouched.\n")

    out, desk, sock, sf = launch(
        "undo", port=17678, fake_time="15:00",
        extra_env={"CHARACTEROS_WORLD_FOLDERS": str(docs)},
        base_dir=cache_home,
    )
    try:
        desk.spawn("write", [sys.executable, "desktop/write.py", str(essay)])
        w = wait_for("Write", lambda: next((x for x in wins(desk) if x.app_id == "org.characteros.Write"), None), timeout=30)
        writing = Writing(path_for=lambda pid: Path(desk.runtime_dir) / f"characteros-write-{int(pid)}.sock")
        wait_for("Write socket", lambda: writing.here(w.pid), timeout=12)
        with SwayIPC(desk.env["SWAYSOCK"]) as ipc:
            ipc.command(f"[con_id={w.id}] floating enable, resize set 820 480, move position 140 95, focus")
        SocketStage(sock, who="fox")._send(cmd="jump_to", x=1060, y=640)
        time.sleep(1.2)

        sf.write_text(json.dumps([
            {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
            {"when": "Take the first step", "reply": json.dumps({
                "do": "edit", "say": "Tighter.",
                "edits": [{"find": BEFORE, "put": AFTER}],
            })},
            {"when": "Take the next step", "reply": json.dumps({"do": "done", "say": ""})},
        ]))

        def card():
            return (stage(sock, cmd="scene") or {}).get("changed_files")

        with Recorder(desk.env, "03_undo_the_world", out_dir=RAW_CLIPS) as rec:
            time.sleep(0.5)
            rec.mark("ask_edit")
            SocketStage(sock, who="fox")._send(cmd="said", text="tighten my first sentence")
            wait_for("edited", lambda: AFTER in essay.read_text(), timeout=35)
            rec.mark("edited")
            shown = wait_for("diff card", card, timeout=15)
            rec.mark("card_shown")
            time.sleep(1.8)
            tx, ty = next((b[1], b[2]) for b in shown["buttons"] if b[0] == "toss")
            rec.mark("put_back")
            stage(sock, cmd="press", x=tx, y=ty)
            wait_for("restored", lambda: BEFORE in essay.read_text(), timeout=10)
            time.sleep(1.5)
            wait_for("forward btn", lambda: "forward" in [b[0] for b in (card() or {}).get("buttons", [])], timeout=8)
            fx, fy = next((b[1], b[2]) for b in card()["buttons"] if b[0] == "forward")
            rec.mark("redo")
            stage(sock, cmd="press", x=fx, y=fy)
            wait_for("reapplied", lambda: AFTER in essay.read_text(), timeout=10)
            time.sleep(1.5)
        print("  -> 03_undo_the_world:", rec.marks, flush=True)
    finally:
        desk.stop()


# ---- CLIP 4: Fox's Own Research Browser (Never Steals Focus) ----------------

def clip_04_fox_own_browser():
    print("\n=== CLIP 04: FOX'S OWN RESEARCH BROWSER ===", flush=True)
    site = Path(tempfile.mkdtemp(prefix="clip-den-site-"))
    (site / "search.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>Research</title>"
        "<style>body{font:20px Inter,sans-serif;margin:32px;background:#fffdf8;color:#1c1917;}"
        "a{color:#c2571a;font-weight:700;text-decoration:none;}p{margin:16px 0;}</style></head><body>"
        "<h2>Search: why sourdough starters fail</h2>"
        "<p><a href='/a.html'>Sourdough starters, explained</a></p>"
        "<p><a href='/b.html'>Why starters fail: temperature</a></p></body></html>"
    )
    for fn, ttl, body in (
        ("a", "Starters, explained", "A starter is flour and water where wild yeast and bacteria live together in balance. "),
        ("b", "Why starters fail", "Most starters that fail were kept too cold; below 20 degrees they slow right down and stop rising. "),
    ):
        (site / f"{fn}.html").write_text(
            f"<!doctype html><html><head><meta charset='utf-8'><title>{ttl}</title>"
            "<style>body{font:22px Georgia,serif;margin:36px;background:#fffdf8;color:#1c1917;line-height:1.5;}</style>"
            f"</head><body><h1>{ttl}</h1><p>{body * 3}</p><p>{body * 3}</p></body></html>"
        )
    srv = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k),
    )
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    s_port = srv.server_address[1]

    think = [
        {"when": "Take the first step", "reply": json.dumps({
            "do": "look_up", "question": "why sourdough starters fail", "say": "Off to read round it.",
        })},
        {"when": "You are reading round a question", "reply": '{"read": [0, 1]}'},
        {"when": "Leave them one short note", "reply": json.dumps({
            "words": "flour and water where wild yeast", "note": "The basics.",
        })},
        {"when": "Leave them one short note", "reply": json.dumps({
            "words": "below 20 degrees they slow right down", "note": "This is your answer.",
        })},
        {"when": "You have read some pages", "reply": json.dumps({
            "said": "Mostly it's the cold. Keep it above 20°C.",
            "found": "Below 20 degrees starters slow right down.",
            "best": [1],
        })},
    ]
    out, desk, sock, _ = launch(
        "den", port=17778, fake_time="15:00", think_script=think,
        extra_env={"CHARACTEROS_SEARCH": f"http://127.0.0.1:{s_port}/search.html?q={{q}}"},
    )
    try:
        docs = out / "Documents"
        docs.mkdir(exist_ok=True)
        notes = docs / "Baking Notes.md"
        notes.write_text("# Sourdough Log\n\nDay 3: starter still flat on the counter.\nWhy did it stall?\n")
        desk.spawn("write", [sys.executable, "desktop/write.py", str(notes)])
        w = wait_for("Write", lambda: next((x for x in wins(desk) if x.app_id == "org.characteros.Write"), None), timeout=30)
        with SwayIPC(desk.env["SWAYSOCK"]) as ipc:
            ipc.command(f"[con_id={w.id}] floating enable, resize set 540 480, move position 85 95, focus")
        SocketStage(sock, who="fox")._send(cmd="jump_to", x=900, y=640)
        time.sleep(0.8)

        # Trigger Fox research first, start recording right as its glowing browser pops up!
        SocketStage(sock, who="fox")._send(cmd="said", text="why do sourdough starters fail?")
        wait_for("den browser", lambda: next((x for x in wins(desk) if x.app_id == "characteros-den" and x.x > 500), None), timeout=40)
        with Recorder(desk.env, "04_fox_own_browser", out_dir=RAW_CLIPS) as rec:
            rec.mark("browser_open")
            wait_for("den back", lambda: journal_rows(out, "den_back"), timeout=70)
            rec.mark("done")
            time.sleep(2.4)
        print("  -> 04_fox_own_browser:", rec.marks, flush=True)
    finally:
        srv.shutdown()
        desk.stop()


# ---- CLIP 5: Two Cursors & Two Keyboards at Once (Multi-Seat Wayland) -------

def clip_05_two_cursors():
    print("\n=== CLIP 05: TWO CURSORS · TWO KEYBOARDS ===", flush=True)
    dock = json.loads((REPO / "desktop" / "dock.json").read_text())
    dock.append({"id": "notes", "label": "Notes", "icon": "write", "command": "mousepad", "window": "org.xfce.mousepad"})
    out, desk, sock, sf = launch(
        "seats", port=17878, fake_time="15:00",
        cast=["characters/sage", "characters/fox"],
        dock_override=dock,
        hands_allowed=["web", "write", "files", "notes"],
    )
    person = None
    try:
        wait_for("2 seats", lambda: len(json.loads(desk.run(["swaymsg", "-t", "get_seats"], capture_output=True, text=True).stdout)) >= 2, timeout=30)
        notes_dir = Path.home() / "Notes"
        notes_dir.mkdir(exist_ok=True)
        theirs = notes_dir / "my-draft.txt"
        foxs = notes_dir / "fox-notes.txt"
        theirs.write_text("# My Draft\n\n")
        foxs.write_text("# Fox Research Notes\n\n")

        for path in (theirs, foxs):
            subprocess.Popen(["mousepad", "--opening-mode=window", str(path)], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            wait_for(path.name, lambda p=path: next((x for x in wins(desk) if p.name in x.title), None), timeout=30)

        w_mine = next(x for x in wins(desk) if theirs.name in x.title)
        w_fox = next(x for x in wins(desk) if foxs.name in x.title)
        with SwayIPC(desk.env["SWAYSOCK"]) as ipc:
            ipc.command(f"[con_id={w_fox.id}] floating enable, resize set 510 420, move position 690 105")
            ipc.command(f"[con_id={w_mine.id}] floating enable, resize set 510 420, move position 115 105, focus")
        time.sleep(0.8)
        w_fox = next(x for x in wins(desk) if x.id == w_fox.id)

        os.environ.update(desk.env)
        from chard.hands import Hands
        person = Hands(own=False, port=5936)
        person.scale = person.wide / 1280
        # Move user's caret to end of my-draft.txt
        person.key("End", held="ctrl")
        time.sleep(0.2)

        THEIR_WORDS = "Typing in my own window without ever losing focus."
        FOX_WORDS = "Meanwhile the Fox has its own cursor and keyboard!"
        sf.write_text(json.dumps([
            {"when": "Take the next step", "reply": json.dumps({
                "do": "click", "x": w_fox.x + w_fox.w // 2, "y": w_fox.y + w_fox.h // 2 + 20, "label": "fox notes",
            })},
            {"when": "Take the next step", "reply": json.dumps({"do": "key", "key": "End", "mods": ["ctrl"]})},
            {"when": "Take the next step", "reply": json.dumps({"do": "type", "text": FOX_WORDS})},
            {"when": "Take the next step", "reply": json.dumps({"do": "done", "say": "Both written at once!"})},
        ]))

        stage(sock, cmd="pointer")  # wake seat0 pointer
        with Recorder(desk.env, "05_two_cursors", out_dir=RAW_CLIPS) as rec:
            time.sleep(0.3)
            rec.mark("start")
            SocketStage(sock).signal("pilot.do", what="write a line in fox-notes.txt")
            wait_for("pilot started", lambda: journal_rows(out, "pilot_job"), timeout=10)
            time.sleep(0.6)
            rec.mark("both_typing")
            t_user = threading.Thread(target=lambda: person.type(THEIR_WORDS, pace=0.055), daemon=True)
            t_user.start()
            t_user.join(timeout=10)
            wait_for("pilot done", lambda: journal_rows(out, "pilot_finished") or journal_rows(out, "pilot_paused"), timeout=30)
            rec.mark("done")
            time.sleep(1.5)
        print("  -> 05_two_cursors:", rec.marks, flush=True)
    finally:
        if person is not None:
            person.close()
        subprocess.run(["pkill", "-x", "mousepad"], stderr=subprocess.DEVNULL)
        desk.stop()


# ---- CLIP 6: Physical Body — Gentle Ride & High-Speed Yank ------------------

def clip_06_window_physics():
    print("\n=== CLIP 06: PHYSICAL BODY (RIDE & YANK) ===", flush=True)
    site = Path(tempfile.mkdtemp(prefix="clip-phys-site-"))
    (site / "card.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>Desktop Physics</title>"
        "<style>body{margin:0;background:#fffdf8;color:#1c1917;font-family:Inter,sans-serif;padding:28px 34px;}"
        "h1{font-size:28px;margin:0 0 14px;color:#18181b;}p{font-size:19px;line-height:1.5;margin:0 0 12px;color:#44403c;}"
        ".pill{display:inline-block;padding:4px 12px;border-radius:999px;background:#fff7ed;border:1.5px solid #ee7c34;"
        "color:#c2571a;font-weight:700;font-size:13px;letter-spacing:.05em;text-transform:uppercase;margin-bottom:14px;}"
        "</style></head><body><div class='pill'>CharacterOS · Window Physics</div>"
        "<h1>A Real Body on Your Desktop</h1>"
        "<p><b>1. Drag gently:</b> the Fox rides right along on top of the window.</p>"
        "<p><b>2. Yank fast:</b> its paws lose grip, it tumbles off, and huffs!</p></body></html>"
    )
    srv = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k),
    )
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/card.html"

    out, desk, sock, _ = launch("phys", port=17978, fake_time="12:00")
    try:
        desk.spawn("card_app", ["chromium-browser", f"--app={url}", f"--user-data-dir={out}/phys-prof"])
        w = wait_for("Physics card", lambda: next((x for x in wins(desk) if "Desktop Physics" in x.title), None), timeout=35)
        with SwayIPC(desk.env["SWAYSOCK"]) as ipc:
            ipc.command(f"[con_id={w.id}] floating enable, resize set 500 300, move position 540 250, focus")
            SocketStage(sock, who="fox")._send(cmd="jump_to", x=840, y=640)
            time.sleep(0.5)
            # Perch near right side of the 500px window (offset 390)
            SocketStage(sock, who="fox").perch(w.id, 390)
            wait_for("perched", lambda: fox(sock).get("on") == w.id, timeout=15)
            time.sleep(0.8)

            with Recorder(desk.env, "06_window_physics", out_dir=RAW_CLIPS) as rec:
                time.sleep(0.4)
                # 1. Gentle 60Hz ride left (180px over 0.9s = 200 px/s) -> Fox rides along!
                rec.mark("ride_start")
                ipc.drag(w.id, 540, 250, 360, 250, duration=0.90, ease=False)
                rec.mark("ride_end")
                time.sleep(0.35)
                # Gently slide right to give huge yank runway (x=680, Fox at ~1070)
                ipc.drag(w.id, 360, 250, 680, 250, duration=1.15, ease=False)
                time.sleep(0.45)
                # 2. YANK 600px LEFT at ~3300 px/s -> window ends at x=80..580, Fox left at ~1020 and tumbles + huffs!
                rec.mark("yank")
                ipc.drag(w.id, 680, 250, 80, 250, duration=0.18, ease=False)
                deadline = time.monotonic() + 3.2
                while time.monotonic() < deadline:
                    if "huff" in (fox(sock).get("emotes") or []):
                        rec.mark("huff")
                        break
                    time.sleep(0.04)
                time.sleep(2.1)
        print("  -> 06_window_physics:", rec.marks, flush=True)
    finally:
        srv.shutdown()
        desk.stop()


RUNNERS = {
    "1": clip_01_burn_to_forget,
    "2": clip_02_margin_notes,
    "3": clip_03_undo_the_world,
    "4": clip_04_fox_own_browser,
    "5": clip_05_two_cursors,
    "6": clip_06_window_physics,
}


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"
    keys = list(RUNNERS.keys()) if arg == "all" else [k.strip() for k in arg.split(",")]
    for k in keys:
        RUNNERS[k]()
    print("\nALL REQUESTED MICRO-CLIPS COMPLETE!", flush=True)


if __name__ == "__main__":
    main()
