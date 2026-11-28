#!/usr/bin/env python3
"""Act III, the night, in the real session:

  1. They are writing an essay in Write, their caret in the middle of a sentence; where it is gets
     noted (chard/yesterday.py).
  2. They turn off with two pages open; the Fox offers to read them tonight; yes: the screen goes to
     lamplight with the Fox at home, reading, then curled up asleep, and the lights go out.
  3. Morning (the daemon starting again, a "night" later: CHARACTEROS_YESTERDAY_AFTER makes it seconds):
     Write is open again with their caret in that same sentence, and on top of it last night's pages
     and the letter. The Fox stretches.
  4. The letter put aside: Write in front, the caret where it was, the sentence lit and fading.

(The letter comes from a script, not the AI: CHARACTEROS_SCRIPTED_THINK.) Runs inside the VM, safe
beside live mode: it restarts only its own daemon."""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from chard.writing import Writing  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

PORT = 16392
SENTENCE = "Herons stood in it like grey posts, and did not move when we passed."
ESSAY = f"# Summer\n\nThe river was slow and brown and wide.\n\n{SENTENCE} The boat went on.\n\nThe second paragraph.\n"

home = Path.home() / ".cache" / "characteros-tests"
home.mkdir(parents=True, exist_ok=True)
out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="night-", dir=home))
docs = out / "home" / "Documents"
docs.mkdir(parents=True, exist_ok=True)
essay = docs / "essay.md"
essay.write_text(ESSAY)

site = out / "site"
site.mkdir(parents=True, exist_ok=True)
for name, title, text in (("a", "Wading birds", "Herons wait in shallow water for fish, standing still for many minutes. "),
                          ("b", "Patience in hunting", "A still hunter spends less energy than a chasing one, and herons are the stillest. ")):
    (site / f"{name}.html").write_text(f"<html><head><title>{title}</title></head><body style='font:20px sans-serif;margin:48px'>"
                                       f"<h1>{title}</h1>" + f"<p>{text * 8}</p>" * 4 + "</body></html>")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs", key=False)
os.environ["XDG_RUNTIME_DIR"] = desk.runtime_dir   # (where Write keeps its socket: to read where its caret is)
script = out / "think.json"
script.write_text(json.dumps([
    {"when": "Last night, as they stopped", "seconds": 8, "reply": json.dumps({
        "letter": "Dana, the second page is the one: a still hunter spends less than a chasing one. Your herons are not idle, "
                  "they are economical. I think your essay wants that word. The Fox", "mattered": [1], "said": "Read them. Letter's on top."})}]))
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(CHARACTEROS_PORT="16193", XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_DATA_HOME=str(out / "data"),
                XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_FAKE_TIME="22:30",
                CHARACTEROS_SCRIPTED_THINK=str(script), CHARACTEROS_NO_POWEROFF="1", CHARACTEROS_YESTERDAY_AFTER="20",
                CHARACTEROS_WORLD_FOLDERS=str(docs))
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"
kept_file = out / "state" / "characteros" / "yesterday.json"


def stage(**cmd):
    try:
        return SocketStage(sock)._send(**cmd)
    except (OSError, RuntimeError):
        return None


def scene():
    return stage(cmd="scene") or {}


def fox():
    try:
        return SocketStage(sock, who="fox").state()
    except (OSError, RuntimeError):
        return {}


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def front():
    return next((w for w in windows() if w.focused), None)


def write_window():
    return next((w for w in windows() if Writing().here(w.pid)), None)


def answer(about, which):
    asking = wait_for(f"the question ({about})", lambda: (lambda a: a if a and a.get("about") == about else None)(scene().get("asking")),
                      timeout=40)
    x, y = next((bx, by) for b, bx, by in asking["buttons"] if b == which)
    stage(cmd="press", x=x, y=y)
    return asking


def kill_ours(pattern, hard=False):
    """Only this test's own processes (live mode may be running beside it): those started with its runtime dir."""
    import signal
    for pid in subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split():
        try:
            if desk.runtime_dir.encode() in Path(f"/proc/{pid}/environ").read_bytes():
                os.kill(int(pid), signal.SIGKILL if hard else signal.SIGTERM)
        except (OSError, ValueError):
            pass


def anims_while(until, seconds):
    """The Fox's animations, sampled until `until()` (or `seconds`)."""
    seen, end = [], __import__("time").monotonic() + seconds
    while __import__("time").monotonic() < end and not until():
        anim = fox().get("anim")
        if anim and (not seen or seen[-1] != anim):
            seen.append(anim)
        desk.run(["sleep", "0.25"])
    return seen


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s.get("cast") == ["fox"] and s.get("dock"))(scene()), timeout=40)
    wait_for("the greeting to pass", lambda: not fox().get("saying"), timeout=60)

    # 1. Writing, the caret in the middle of the heron sentence.
    desk.spawn("write", ["python3", "desktop/write.py", str(essay)])
    w = wait_for("the essay in Write", lambda: (lambda w: w if w and w.title.startswith("essay") else None)(front()), timeout=30)
    caret = ESSAY.index("grey posts") + 2
    Writing()._ask(w.pid, {"cmd": "wait_here", "caret": caret})   # (as their click there would put it)
    kept = wait_for("where their caret is, noted", lambda: (lambda k: k if k.get("sentence") == SENTENCE else None)(
        json.loads(kept_file.read_text()) if kept_file.exists() else {}), timeout=30)
    print("noted:", {k: kept[k] for k in ("caret", "within", "sentence")})
    assert kept["caret"] == caret, kept

    # 2. Two pages open; turning off; the Fox reads them by lamplight, then curls up.
    for page in ("a", "b"):
        subprocess.Popen(["desktop/open-site.sh", f"http://127.0.0.1:{PORT}/{page}.html"], env=desk.env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        desk.run(["sleep", "2.5"])
    wait_for("their pages", lambda: any(w.app_id == "chromium-browser" for w in windows()), timeout=40)
    desk.run(["sleep", "3"])
    wait_for("the Fox quiet", lambda: not fox().get("saying"), timeout=40)
    SocketStage(sock).signal("power.off")
    asking = answer("nightshift.yes", "yes")
    print("asked:", asking["text"])
    wait_for("the lamplight", lambda: (scene().get("night") or {}).get("reason") == "nightshift", timeout=10)
    wait_for("the Fox reading", lambda: fox().get("anim") == "read", timeout=20)
    desk.run(["sleep", "1"])
    desk.screenshot(out / "1-reading.png")
    seen = anims_while(lambda: journal("night_shift_done"), 90)
    seen += anims_while(lambda: fox().get("anim") == "sleep", 6)
    print("in the night:", seen)
    wait_for("the Fox curled up", lambda: fox().get("anim") == "sleep", timeout=10)
    desk.screenshot(out / "2-curled-up.png")
    wait_for("the lights out", lambda: journal("power_off"), timeout=20)
    assert journal("night_shift_start")[0]["args"]["pages"] == 2, journal("night_shift_start")

    # 3. A night later: the daemon starts again (desktop/start.sh brings it back). Write first, then the letter on top.
    subprocess.run(["pkill", "-9", "-f", f"user-data-dir={out}/[d]ata"])   # (its own browser profile: chromium rewrites its environment)
    kill_ours("desktop/[w]rite.py")
    wait_for("the night to pass", lambda: __import__("time").time() - kept_file.stat().st_mtime > 21, timeout=40)
    kill_ours("python3 -m [c]hard")
    wait_for("their essay open again", lambda: journal("yesterday_waiting"), timeout=90)
    if os.environ.get("NIGHT_DEBUG"):
        import time as _t
        t0, last = _t.monotonic(), None
        while _t.monotonic() - t0 < 14:
            f = front()
            name = f.title if f else None
            if name != last:
                print(f"  {(_t.monotonic() - t0):5.1f}s front: {name}  windows: {[w.title for w in windows()]}")
                last = name
            _t.sleep(0.1)
    wait_for("the morning desk", lambda: journal("morning_desk"), timeout=60)
    try:
        letter = wait_for("the letter on top", lambda: (lambda w: w if w and "letter" in w.title.lower() else None)(front()), timeout=40)
    except TimeoutError:
        print("windows:", [(w.title, w.app_id, w.focused) for w in windows()])
        desk.screenshot(out / "3-morning-wrong.png")
        raise
    stretched = wait_for("the Fox stretching", lambda: fox().get("anim") == "stretch", timeout=15)
    desk.run(["sleep", "1.5"])
    desk.screenshot(out / "3-morning.png")
    print("morning: on top:", letter.title, "· the Fox stretched")

    # 4. The letter put aside: their essay, the caret in yesterday's sentence.
    subprocess.run(["pkill", "-9", "-f", f"user-data-dir={out}/[d]ata"])   # (its own browser profile: chromium rewrites its environment)
    w = wait_for("Write in front", lambda: (lambda w: w if w and Writing().here(w.pid) else None)(front()), timeout=20)
    shown = Writing().read(w.pid)
    at = shown["caret"]
    print("the caret:", at, repr(shown["text"][at - 12:at] + "|" + shown["text"][at:at + 12]))
    assert at == caret, (at, caret)
    desk.run(["sleep", "0.8"])
    desk.screenshot(out / "4-yesterdays-sentence.png")
    print("PASS: where they were writing, noted; their pages read by lamplight, the Fox reading then curled up; "
          "in the morning their essay open with the caret in yesterday's sentence, the letter on top, and the Fox stretching")
    ok = True
finally:
    subprocess.run(["pkill", "-9", "-f", f"user-data-dir={out}/[d]ata"])   # (its own browser profile: chromium rewrites its environment)
    kill_ours("desktop/[w]rite.py")
    desk.stop()
    server.shutdown()
sys.exit(0 if ok else 1)
