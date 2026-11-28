#!/usr/bin/env python3
"""Deterministic native 1280x720@60Hz SwayIPC shooter for CharacterOS Trailer v2.

One continuous story across all 13 live clips:
  Browser (essay + forum) -> Write (co-writing + source ring) ->
  Local Memory (What the Fox is following + model-of-you + Copy what the Fox took in) ->
  Porting to ANY LLM (1-click Markdown paste + live Claude Code MCP in Terminal) ->
  Nightly Digestion -> Morning Ready -> End Card.

Run inside the Fedora VM:
  python3 bridge/run.py --timeout 360 -- python3 trailer/shoot_v2.py [group]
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
from chard.digest import Digestion, Model  # noqa: E402
from chard.library import Library  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.notebook import Notebook  # noqa: E402
from chard.remembered import Remembered, serve as serve_remembered  # noqa: E402
from chard.rewind import Rewind  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from chard.writing import Writing  # noqa: E402
from trailer.capture import RAW_DIR, Recorder, SwayIPC  # noqa: E402
from trailer.pages_v2 import write_v2_site  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402
from vm.pointer import VirtualPointer  # noqa: E402

SITE_PORT = 18892
BASE_URL = f"http://127.0.0.1:{SITE_PORT}"


def start_site(site_dir: Path):
    write_v2_site(site_dir)
    handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site_dir), **k)  # noqa: E731
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", SITE_PORT), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def launch(tag: str, fake_time: str = "12:00", think_script: list | None = None):
    out = Path(tempfile.mkdtemp(prefix=f"characteros-v2-{tag}-"))
    desk = Desktop(out / "logs", key=False)
    (out / "settings.json").write_text(json.dumps({
        "read_seconds": 9999,
        "idle_seconds": [9999, 9999],
        "glance_minutes": [900, 901],
    }))
    desk.env.update(
        CHARACTEROS_PORT="18878",
        CHARACTEROS_SETTINGS=str(out / "settings.json"),
        CHARACTEROS_FAKE_TIME=fake_time,
        CHARACTEROS_NO_POWEROFF="1",
        CHARACTEROS_THREADS_AFTER="9999",
        CHARACTEROS_WRITE_TEST="1",
        XDG_STATE_HOME=str(out / "state"),
        XDG_CONFIG_HOME=str(out / "config"),
        XDG_DATA_HOME=str(out / "data"),
        XDG_CACHE_HOME=str(out / "cache"),
    )
    sf = out / "think.json"
    sf.write_text(json.dumps(think_script if think_script is not None else []))
    desk.env["CHARACTEROS_SCRIPTED_THINK"] = str(sf)
    (out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
    (out / "config" / "characteros" / "name").write_text("Alex\n")
    (out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
    Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")
    desk.start(session="trailer.config")
    sock = f"{desk.runtime_dir}/characteros-stage.sock"
    wait_for("session", lambda: (lambda s: s and s.get("cast") == ["fox"])(SocketStage(sock)._send(cmd="scene")), timeout=40)
    SocketStage(sock)._send(cmd="sound_settings", on=False)
    wait_for("greeting clear", lambda: not SocketStage(sock, who="fox").state().get("saying"), timeout=40)
    time.sleep(1.2)
    # Banish any stray GTK helper window (e.g. "python3") into Sway scratchpad if present
    with SwayIPC(desk.env["SWAYSOCK"]) as ipc:
        for w in wins(desk):
            if w.title == "python3":
                ipc.command(f"[con_id={w.id}] move scratchpad")
    return out, desk, sock


def wins(desk):
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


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


def seed_workflow_state(state_dir: Path):
    """Populate real CharacterOS state stores (library, notebook, model-of-you, rewind)
    matching our exact single-workflow story so memory.localhost shows real live data."""
    now = time.time()
    lib = Library(state_dir / "library.db")
    lib.file_away("read", "The Small Tool Advantage — Field Notes", "https://fieldnotes.org/small-tools",
                  "Small tools win when your context lives in plain files on your own disk.")
    lib.file_away("held", "@linus_b on OS-level memory vs. chatbot silos", "https://devforum.org/t/os-memory",
                  "Because memory lives inside the chatbot, not the OS. You should own one portable context file and plug it into Claude, GPT, Gemini, or local Llama.")
    lib.file_away("wrote", "Small Tools Memo.md", "Small Tools Memo.md",
                  "Why Small Tools Win: Every AI forgets your morning workflow because memory lives in a single chat tab.")

    nb = Notebook(state_dir / "notebook.jsonl")
    nb.add("read", "The Small Tool Advantage — Field Notes", url="https://fieldnotes.org/small-tools")
    nb.add("you", "where was that quote about plain files?")
    nb.add("owl", "Field Notes — 'Small tools win when your context lives in plain files on your own disk.'")

    model = Model(state_dir / "model-of-you.json")
    model.write("", "Building local-first developer tools that respect user ownership", about="working_on")
    model.write("", "Prefers portable Markdown & MCP over locked-in cloud chat silos", about="how_you_think")
    model.write("", "Reading essays on small software craft and OS-level AI context", about="interests")

    rw = Rewind(state_dir / "rewind.jsonl")
    rw.record({
        "page": {"title": "The Small Tool Advantage — Field Notes", "url": "https://fieldnotes.org/small-tools", "how_far_down_percent": 42},
        "on_their_screen_now": ["Small tools win when your context lives in plain files on your own disk."],
        "selected": "Small tools win when your context lives in plain files on your own disk.",
        "what_held_them_here": [{"what": "@linus_b: You should own one portable context file and plug it into Claude, GPT, Gemini, or local Llama."}],
    })
    return lib, nb, Digestion(model, state_dir), rw


def shoot_workflow():
    print("\n=== GROUP A: MEET FOX + WORKFLOW (BROWSE -> WRITE -> RING) ===", flush=True)
    think = [
        {"when": "Take the first step", "reply": json.dumps({
            "do": "point",
            "words": "Small tools win when your context lives in plain files",
            "say": "From 4 minutes ago.",
        })},
    ]
    out, desk, sock = launch("wf", fake_time="12:00", think_script=think)
    try:
        with SwayIPC(desk.env["SWAYSOCK"]) as ipc:
            # v2_02_meet_fox: Bright daylight desktop, Fox trots in smoothly & hops up onto your browser window!
            print("Shooting v2_02_meet_fox...", flush=True)
            desk.spawn("essay_app", ["chromium-browser", f"--app={BASE_URL}/essay.html", f"--user-data-dir={out}/app1"])
            w_app = wait_for("Essay app", lambda: next((w for w in wins(desk) if "Small Tool Advantage" in w.title), None), timeout=35)
            ipc.command(f"[con_id={w_app.id}] floating enable, resize set 760 430, move position 160 155, focus")
            SocketStage(sock, who="fox")._send(cmd="jump_to", x=220, y=640)
            time.sleep(0.8)
            with Recorder(desk.env, "v2_02_meet_fox") as rec:
                rec.mark("impact")
                SocketStage(sock, who="fox").perch(w_app.id, 170)
                wait_for("perched", lambda: fox(sock).get("on") == w_app.id, timeout=10)
                rec.mark("landed")
                SocketStage(sock, who="fox")._send(cmd="anim", name="sit_happy")
                time.sleep(1.5)
            print("  -> v2_02_meet_fox:", rec.marks, flush=True)

            # v2_03_browse_essay: Smooth 60Hz scroll + silky 60Hz SwayIPC window drag (Fox rides on top!)
            print("Shooting v2_03_browse_essay...", flush=True)
            with VirtualPointer(desk.env) as mouse:
                mouse.move_to(540, 360)
                time.sleep(0.2)
                with Recorder(desk.env, "v2_03_browse_essay") as rec:
                    rec.mark("impact")
                    # Smooth scroll down and back gently
                    for _ in range(10):
                        mouse.scroll(1, step=16.0, gap=0.06)
                    time.sleep(0.35)
                    for _ in range(6):
                        mouse.scroll(-1, step=16.0, gap=0.06)
                    # Silky 60Hz linear window glide over persistent SwayIPC (230px / 1.25s ~= 3.1 px/frame!)
                    rec.mark("drag_start")
                    ipc.drag(w_app.id, 160, 155, 390, 155, duration=1.25, ease=False)
                    rec.mark("drag_end")
                    time.sleep(1.4)
            print("  -> v2_03_browse_essay:", rec.marks, flush=True)
            ipc.command(f"[con_id={w_app.id}] kill")
            time.sleep(0.3)

            # v2_04_browse_feed: Dev Forum discussion thread — Fox tracks & tilts head on @linus_b reply
            print("Shooting v2_04_browse_feed...", flush=True)
            desk.spawn("feed_app", ["chromium-browser", f"--app={BASE_URL}/feed.html", f"--user-data-dir={out}/app2"])
            w_feed = wait_for("Feed app", lambda: next((w for w in wins(desk) if "Dev Forum" in w.title), None), timeout=35)
            ipc.command(f"[con_id={w_feed.id}] floating enable, resize set 860 520, move position 210 95, focus")
            SocketStage(sock, who="fox")._send(cmd="jump_to", x=1020, y=640)
            time.sleep(0.9)
            with VirtualPointer(desk.env) as mouse:
                mouse.move_to(560, 380)
                with Recorder(desk.env, "v2_04_browse_feed") as rec:
                    rec.mark("impact")
                    for k in range(24):
                        mouse.move_to(560 + k * 4, 340 + k * 2)
                        time.sleep(0.03)
                    SocketStage(sock, who="fox")._send(cmd="anim", name="perk")
                    rec.mark("perk")
                    time.sleep(0.8)
                    SocketStage(sock, who="fox")._send(cmd="anim", name="read")
                    time.sleep(1.8)
            print("  -> v2_04_browse_feed:", rec.marks, flush=True)
            ipc.command(f"[con_id={w_feed.id}] kill")
            time.sleep(0.3)

            # v2_05_cowrite: Write memo — user types top while Fox's orange flag caret weaves in the essay quote!
            print("Shooting v2_05_cowrite...", flush=True)
            memo = out / "Small Tools Memo.md"
            memo.write_text("# Why Small Tools Win\n\n## Every AI forgets your morning.\n\n## From Field Notes:\n")
            desk.spawn("write", [sys.executable, "desktop/write.py", str(memo)])
            w_wr = wait_for("Write", lambda: next((w for w in wins(desk) if w.app_id == "org.characteros.Write"), None), timeout=30)
            writing = Writing(path_for=lambda pid: Path(desk.runtime_dir) / f"characteros-write-{int(pid)}.sock")
            wait_for("Write socket", lambda: writing.here(w_wr.pid), timeout=12)
            ipc.command(f"[con_id={w_wr.id}] floating enable, resize set 760 460, move position 260 110, focus")
            SocketStage(sock, who="fox")._send(cmd="jump_to", x=980, y=640)
            SocketStage(sock, who="fox")._send(cmd="anim", name="pilot")
            time.sleep(0.6)
            writing._ask(w_wr.pid, {"cmd": "wait_here", "caret": 24})
            time.sleep(0.2)
            with Recorder(desk.env, "v2_05_cowrite") as rec:
                time.sleep(0.25)
                rec.mark("impact")
                def fox_write():
                    writing.write(w_wr.pid, [{"find": "", "put": " Small tools win when context lives on your disk."}], pace_ms=48)
                tf = threading.Thread(target=fox_write, daemon=True)
                tf.start()
                time.sleep(0.2)
                for ch in "Keep memory in the OS, not one chat tab. ":
                    writing._ask(w_wr.pid, {"cmd": "as_them", "text": ch, "end": False})
                    time.sleep(0.068)
                tf.join(timeout=8)
                time.sleep(1.6)
            print("  -> v2_05_cowrite:", rec.marks, flush=True)
            ipc.command(f"[con_id={w_wr.id}] kill")
            time.sleep(0.3)

            # v2_06_ring_source: Real extension ring on essay + scroll (zero 127.0.0.1 URL bar via crop below toolbar)
            print("Shooting v2_06_ring_source...", flush=True)
            desk.start_browser(f"{BASE_URL}/essay.html")
            w_chr = wait_for("Essay chr", lambda: next((w for w in wins(desk) if "Small Tool Advantage" in w.title), None), timeout=40)
            ipc.command(f"[con_id={w_chr.id}] floating enable, resize set 880 560, move position 200 70, focus")
            time.sleep(2.0)
            with VirtualPointer(desk.env) as mouse:
                mouse.move_to(540, 340)
                with Recorder(desk.env, "v2_06_ring_source", geometry="210,185 840x472") as rec:
                    time.sleep(0.25)
                    SocketStage(sock, who="fox")._send(cmd="said", text="where was that quote about plain files?")
                    wait_for("ring drawn", lambda: journal_rows(out, "lead"), timeout=30)
                    rec.mark("impact")
                    time.sleep(1.5)
                    rec.mark("scroll")
                    for _ in range(5):
                        mouse.scroll(1, step=22.0, gap=0.06)
                    time.sleep(1.6)
            print("  -> v2_06_ring_source:", rec.marks, flush=True)
    finally:
        desk.stop()


def shoot_context_and_portability():
    print("\n=== GROUP B: LOCAL CONTEXT + PORT TO ANY LLM (WEB + MCP) ===", flush=True)
    out, desk, sock = launch("port", fake_time="12:00")
    mem_srv = None
    try:
        state_dir = out / "state" / "characteros"
        lib, nb, digestion, rw = seed_workflow_state(state_dir)

        # Start the REAL chard/remembered.py HTTP server on localhost with seeded workflow data!
        rem = Remembered(
            characters=[("fox", "The Fox")],
            memory=state_dir / "memory.db",
            notebook=nb,
            library=state_dir / "library.db",
        )
        rem.state = state_dir
        rem.digestion = digestion
        rem.following = lambda: {
            "page": {"title": "The Small Tool Advantage — Field Notes", "how_far_down_percent": 42},
            "on_their_screen_now": [
                "Small tools win when your context lives in plain files on your own disk.",
            ],
            "selected": "Small tools win when your context lives in plain files on your own disk.",
            "what_held_them_here": [
                {"what": "@linus_b: You should own one portable context file and plug it into Claude, GPT, Gemini, or local Llama.", "seconds": 24},
            ],
            "private_pages": "excluded (mail, banks, logins, messages never read)",
        }
        mem_srv, mem_url = serve_remembered(rem, port=0)
        with SwayIPC(desk.env["SWAYSOCK"]) as ipc:
            # v2_08_following: Real `What the Fox is following` page (memory.localhost/.../now) in frameless --app!
            print("Shooting v2_08_following...", flush=True)
            desk.spawn("now_app", ["chromium-browser", f"--app={mem_url}now", f"--user-data-dir={out}/now-prof"])
            w_now = wait_for("Now page", lambda: next((w for w in wins(desk) if "What the Fox is following" in w.title), None), timeout=35)
            ipc.command(f"[con_id={w_now.id}] floating enable, resize set 960 560, move position 160 80, focus")
            SocketStage(sock, who="fox")._send(cmd="jump_to", x=1070, y=640)
            time.sleep(1.5)
            with VirtualPointer(desk.env) as mouse:
                mouse.move_to(560, 320)
                with Recorder(desk.env, "v2_08_following") as rec:
                    rec.mark("impact")
                    time.sleep(0.9)
                    for _ in range(10):
                        mouse.scroll(1, step=20.0, gap=0.08)
                    time.sleep(2.7)
            print("  -> v2_08_following:", rec.marks, flush=True)
            ipc.command(f"[con_id={w_now.id}] kill")
            time.sleep(0.3)

            # v2_11_copy_click + v2_09_memory_model: Real `What they remember` page!
            # COPY card sits right at the top of the page, followed by Model-of-You, Library, Notebook.
            print("Shooting v2_11_copy_click & v2_09_memory_model...", flush=True)
            desk.spawn("mem_app", ["chromium-browser", f"--app={mem_url}", f"--user-data-dir={out}/mem-prof"])
            w_mem = wait_for("Memory page", lambda: next((w for w in wins(desk) if "remember" in w.title.lower()), None), timeout=35)
            ipc.command(f"[con_id={w_mem.id}] floating enable, resize set 980 580, move position 150 70, focus")
            time.sleep(1.4)
            with VirtualPointer(desk.env) as mouse:
                # 1) Shoot v2_11_copy_click at scroll=0 where "Copy what the Fox took in" is front & center!
                mouse.move_to(680, 290)
                time.sleep(0.2)
                with Recorder(desk.env, "v2_11_copy_click") as rec:
                    time.sleep(0.35)
                    # Smooth glide onto dead-center of "The past 24 hours" button (x=438, y=427) & click
                    for k in range(14):
                        u = k / 13
                        mouse.move_to(round(680 + (438 - 680) * u), round(290 + (427 - 290) * u))
                    time.sleep(0.15)
                    rec.mark("impact")
                    mouse.click()
                    time.sleep(2.3)
                print("  -> v2_11_copy_click:", rec.marks, flush=True)

                # 2) Scroll down to "The Fox's model of you" + "Library" for v2_09_memory_model!
                mouse.move_to(620, 360)
                for _ in range(10):
                    mouse.scroll(1, step=28.0, gap=0.03)
                time.sleep(0.4)
                with Recorder(desk.env, "v2_09_memory_model") as rec:
                    rec.mark("impact")
                    time.sleep(0.7)
                    for _ in range(22):
                        mouse.scroll(1, step=24.0, gap=0.065)
                    time.sleep(2.3)
                print("  -> v2_09_memory_model:", rec.marks, flush=True)
            ipc.command(f"[con_id={w_mem.id}] kill")
            time.sleep(0.3)

            # v2_12_any_llm_web: Fresh multi-LLM workspace (ChatGPT -> Gemini -> Local Llama) using the copied context!
            print("Shooting v2_12_any_llm_web...", flush=True)
            desk.spawn("llm_app", ["chromium-browser", f"--app={BASE_URL}/any-llm.html", f"--user-data-dir={out}/llm-prof"])
            w_llm = wait_for("Any LLM", lambda: next((w for w in wins(desk) if "Any LLM" in w.title), None), timeout=35)
            ipc.command(f"[con_id={w_llm.id}] floating enable, resize set 1000 580, move position 140 70, focus")
            time.sleep(0.8)
            with VirtualPointer(desk.env) as mouse:
                mouse.move_to(640, 360)
                with Recorder(desk.env, "v2_12_any_llm_web") as rec:
                    time.sleep(0.15)
                    rec.mark("impact")
                    mouse.click()   # deterministically triggers runDemo() right after Recorder starts!
                    time.sleep(5.8)
            print("  -> v2_12_any_llm_web:", rec.marks, flush=True)
            ipc.command(f"[con_id={w_llm.id}] kill")
            time.sleep(0.3)

            # v2_13_mcp_terminal: Real `foot` terminal showing Claude Code invoking CharacterOS MCP (`mac/context-mcp.py`)!
            print("Shooting v2_13_mcp_terminal...", flush=True)
            mcp_go = out / "mcp_go"
            demo_sh = out / "mcp_demo.py"
            demo_sh.write_text(f"import os, sys, time\nGO = {str(mcp_go)!r}\n" + r'''
O = "\033[38;2;238;124;52m"
G = "\033[38;2;110;231;183m"
C = "\033[38;2;147;197;253m"
D = "\033[38;2;148;163;184m"
W = "\033[1;97m"
R = "\033[0m"
def type_out(s, delay=0.032):
    for ch in s:
        sys.stdout.write(ch); sys.stdout.flush(); time.sleep(delay)
print(f"\n  {O}╭──────────────────────────────────────────────────────────────╮{R}")
print(f"  {O}│{R}  {W}Claude Code{R}  {D}·  MCP connected:{R} {G}characteros (context-mcp.py){R}  {O}│{R}")
print(f"  {O}╰──────────────────────────────────────────────────────────────╯{R}\n", flush=True)
while not os.path.exists(GO):
    time.sleep(0.02)
time.sleep(0.25)
sys.stdout.write(f"  {W}❯ {R}")
type_out("what held my attention this morning?", 0.032)
print("\n", flush=True)
time.sleep(0.30)
print(f"  {C}⏺ characteros · fox_context(span=\"day\", brief=true){R}", flush=True)
time.sleep(0.40)
print(f"    {D}↳ 3 sources · Field Notes essay, Dev Forum thread, Small Tools Memo.md{R}", flush=True)
print(f"  {C}⏺ characteros · fox_model(){R}", flush=True)
time.sleep(0.35)
print(f"    {D}↳ 3 model lines loaded from ~/.local/state/characteros/model-of-you.json{R}\n", flush=True)
time.sleep(0.30)
lines = [
    f"  {O}●{R} {W}You spent the morning on one thread: OS-level memory vs. chatbot silos.{R}",
    f"    {D}•{R} Highlighted {W}Field Notes{R}: \"Small tools win when context lives on your disk.\"",
    f"    {D}•{R} Paused 24s on {W}@linus_b{R} on plugging portable context into any LLM.",
    f"    {D}•{R} Started drafting {W}Small Tools Memo.md{R} beside the Fox.",
    "",
    f"  {G}Want me to turn those three points into a blog post or GitHub README?{R}",
]
for l in lines:
    print(l, flush=True); time.sleep(0.20)
time.sleep(5.0)
''')
            desk.spawn("term", ["foot", "--title", "Claude Code · CharacterOS MCP",
                                "-f", "DejaVu Sans Mono:size=13",
                                "python3", str(demo_sh)])
            w_term = wait_for("MCP Terminal", lambda: next((w for w in wins(desk) if "Claude Code" in w.title), None), timeout=25)
            ipc.command(f"[con_id={w_term.id}] floating enable, resize set 980 540, move position 150 90, focus")
            SocketStage(sock, who="fox")._send(cmd="jump_to", x=1080, y=640)
            time.sleep(0.6)
            with Recorder(desk.env, "v2_13_mcp_terminal") as rec:
                rec.mark("impact")
                mcp_go.write_text("go")
                time.sleep(5.8)
            print("  -> v2_13_mcp_terminal:", rec.marks, flush=True)
    finally:
        if mem_srv is not None:
            mem_srv.shutdown()
        desk.stop()


def shoot_night_dawn_end():
    print("\n=== GROUP C: NIGHT DIGESTION -> DAWN -> END CARD ===", flush=True)
    # v2_14_night_digest
    out, desk, sock = launch("night2", fake_time="22:30")
    try:
        SocketStage(sock)._send(cmd="hearth", on=True)
        SocketStage(sock, who="fox")._send(cmd="jump_to", x=620, y=640)
        time.sleep(0.4)
        with Recorder(desk.env, "v2_14_night_digest") as rec:
            SocketStage(sock)._send(cmd="night", reason="nightshift", pin=False,
                                    text="Digesting today's context into model-of-you.json")
            SocketStage(sock, who="fox")._send(cmd="anim", name="read")
            time.sleep(0.25)
            rec.mark("impact")
            time.sleep(2.3)
            SocketStage(sock)._send(cmd="fire", bed=True)
            SocketStage(sock, who="fox")._send(cmd="anim", name="sleep")
            rec.mark("sleep")
            time.sleep(2.3)
        print("  -> v2_14_night_digest:", rec.marks, flush=True)
    finally:
        desk.stop()

    # v2_15_dawn_stretch
    out2, desk2, sock2 = launch("dawn2", fake_time="06:30")
    try:
        SocketStage(sock2, who="fox")._send(cmd="jump_to", x=640, y=640)
        time.sleep(0.5)
        with Recorder(desk2.env, "v2_15_dawn_stretch") as rec:
            rec.mark("impact")
            SocketStage(sock2, who="fox")._send(cmd="anim", name="stretch")
            time.sleep(1.8)
        print("  -> v2_15_dawn_stretch:", rec.marks, flush=True)
    finally:
        desk2.stop()

    # v2_16_endcard
    out3, desk3, sock3 = launch("end2", fake_time="12:00")
    try:
        SocketStage(sock3, who="fox")._send(cmd="jump_to", x=540, y=640)
        time.sleep(0.5)
        with Recorder(desk3.env, "v2_16_endcard") as rec:
            rec.mark("impact")
            SocketStage(sock3, who="fox")._send(cmd="walk_to", x=640)
            time.sleep(0.9)
            SocketStage(sock3, who="fox")._send(cmd="anim", name="sit_happy")
            time.sleep(2.0)
            SocketStage(sock3, who="fox")._send(cmd="hop")
            time.sleep(0.8)
            SocketStage(sock3, who="fox")._send(cmd="anim", name="sit_happy")
            time.sleep(2.3)
        print("  -> v2_16_endcard:", rec.marks, flush=True)
    finally:
        desk3.stop()


def main():
    group = sys.argv[1] if len(sys.argv) > 1 else "all"
    site_dir = Path(tempfile.mkdtemp(prefix="characteros-v2-site-"))
    srv = start_site(site_dir)
    try:
        if group in ("all", "workflow"):
            shoot_workflow()
        if group in ("all", "port"):
            shoot_context_and_portability()
        if group in ("all", "night"):
            shoot_night_dawn_end()
    finally:
        srv.shutdown()
    print("\nALL V2 SHOOTS COMPLETE!", flush=True)


if __name__ == "__main__":
    main()
