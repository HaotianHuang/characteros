#!/usr/bin/env python3
"""Headless test of the Fox's own browser and the Owl's night shift, in the real session with real
browsers. Asked to look something up, the Fox opens a browser of its own on the person's screen,
beside their work and glowing in its colour, without taking their keyboard; it searches, opens a
tab for each page worth reading and leaves a note on it, wearing its goggles. It comes back with
what it found (in the notebook too), with the best page in front, and, asked, brings its window to
the middle. Later, turning off with pages open, they are asked whether the Owl should read them
tonight; yes, and the Owl reads by lamplight and leaves a letter. Next morning (the daemon starting
again) the pages are laid back out with the letter on top. (The search and the replies come from
here, not the web or the AI: CHARACTEROS_SEARCH and CHARACTEROS_SCRIPTED_THINK.)
Runs inside the VM."""
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
site = out / "site"
site.mkdir(parents=True)
(site / "search.html").write_text("<html><head><title>Search</title></head><body style='font:18px sans-serif;margin:40px'>"
                                  "<p><a href='/a.html'>Sourdough starters, explained</a></p>"
                                  "<p><a href='/shop.html'>Buy a starter kit</a></p>"
                                  "<p><a href='/b.html'>Why starters fail: temperature</a></p></body></html>")
for name, title, text in (("a", "Starters, explained", "A starter is flour and water where wild yeast and bacteria live. "),
                          ("b", "Why starters fail", "Most starters that fail were kept too cold; below 20 degrees they slow right down. "),
                          ("shop", "Starter kits", "Buy now. ")):
    (site / f"{name}.html").write_text(f"<html><head><title>{title}</title></head><body style='font:20px sans-serif;margin:48px'>"
                                       f"<h1>{title}</h1>" + f"<p>{text * 12}</p>" * 6 + "</body></html>")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 8796), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs")
script = out / "think.json"
script.write_text(json.dumps([
    {"when": "Take the first step", "reply": json.dumps({"do": "look_up", "question": "why sourdough starters fail",
                                                          "say": "Off to read round it."})},
    {"when": "You are reading round a question", "reply": '{"read": [0, 2]}'},
    {"when": "Leave them one short note", "reply": json.dumps({"words": "flour and water where wild yeast", "note": "The basics. Skim it."})},
    {"when": "Leave them one short note", "reply": json.dumps({"words": "below 20 degrees they slow right down", "note": "This is your answer."})},
    {"when": "You have read some pages", "reply": json.dumps({"said": "Mostly it's the cold. Keep it warm.",
                                                               "found": "Page one: what a starter is. Page two: below 20 degrees they slow right down.",
                                                               "best": [1]})},
    {"when": "Last night, as they stopped", "reply": json.dumps({"letter": "Dear Dana, the second page has it: warmth.",
                                                                  "mattered": [1], "said": "I read them."})}]))
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_DATA_HOME=str(out / "data"),
                XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_FAKE_TIME="15:00",
                CHARACTEROS_SCRIPTED_THINK=str(script), CHARACTEROS_SEARCH="http://127.0.0.1:8796/search.html?q={q}",
                CHARACTEROS_NO_POWEROFF="1")
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "state" / "characteros").mkdir(parents=True)
for pet in ("fox",):
    Memory(out / "state" / "characteros" / "memory.db", pet).remember("met")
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


def said(who):
    return SocketStage(sock, who=who).state()["saying"]


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def outputs():
    return json.loads(desk.run(["swaymsg", "-t", "get_outputs"], capture_output=True, text=True).stdout)


def answer(about, which):
    asking = wait_for(f"the question ({about})", lambda: (lambda a: a if a and a.get("about") == about else None)(scene()["asking"]), timeout=40)
    x, y = next((bx, by) for b, bx, by in asking["buttons"] if b == which)
    SocketStage(sock)._send(cmd="press", x=x, y=y)
    return asking


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"] and s["dock"])(scene()), timeout=40)
    wait_for("the greeting to pass", lambda: not said("fox"), timeout=60)
    theirs = [(o["name"], o["rect"]) for o in outputs()]
    # Their own work open, as it would be. (On an empty desk the first window of all takes the keyboard whatever
    # it is: sway's no_focus does not hold for a workspace's first window.)
    (out / "notes.txt").write_text("Sourdough: why did it go flat?\n")
    subprocess.Popen(["mousepad", str(out / "notes.txt")], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for("their notes", lambda: next((w for w in windows() if "notes" in w.title and w.focused), None), timeout=30)

    # Off to research, in a browser of its own on their screen.
    SocketStage(sock, who="fox")._send(cmd="said", text="why do sourdough starters fail, do you think?")   # (it decides to go and read)
    wait_for("it to go", lambda: journal("den_go"), timeout=10)
    its = wait_for("its browser on their screen, beside their work", lambda: next(
        (w for w in windows() if w.app_id == "characteros-den" and w.x > 500), None), timeout=40)   # (placed once it has a tab)
    assert [o["name"] for o in outputs()] == [n for n, _r in theirs], "a screen of its own was made"
    assert not its.focused, "its browser took their keyboard"
    assert its.x > 500, its   # (beside their work, on the right)
    wait_for("its goggles", lambda: SocketStage(sock, who="fox").state()["anim"] == "deep", timeout=20)
    glow = wait_for("its window to glow", lambda: (SocketStage(sock)._send(cmd="together").get("marks") or {}).get("den"), timeout=20)
    assert glow["kind"] == "glow" and abs(glow["rect"][0] - its.x) < 4, (glow, its)
    wait_for("its notes", lambda: len(journal("den_note")) >= 2, timeout=90)
    desk.run(["sleep", "1"])
    desk.screenshot(out / "1-its-browser.png")
    wait_for("it to come back", lambda: journal("den_back"), timeout=90)
    chose = journal("den_choose")[0]["args"]["chose"]
    assert chose == ["http://127.0.0.1:8796/a.html", "http://127.0.0.1:8796/b.html"], chose
    assert journal("den_back")[0]["args"]["pages"] == 2 and journal("den_back")[0]["args"]["notes"] == 2, journal("den_back")
    line = wait_for("it to say what it found", lambda: (lambda s: s if s and "cold" in s else None)(said("fox")), timeout=20)
    wait_for("the best page in front", lambda: (lambda w: w if w and "Why starters fail" in w.title else None)(
        next((w for w in windows() if w.app_id == "characteros-den"), None)), timeout=15)
    print(f"researched in its own browser, on their screen; the Fox: {line}")

    # Shown: its window comes to the middle, with the keyboard.
    answer("den.bring", "yes")
    wait_for("its browser in front", lambda: next((w for w in windows() if w.app_id == "characteros-den" and w.focused), None), timeout=15)
    desk.run(["sleep", "0.6"])
    desk.screenshot(out / "2-shown.png")
    book = (out / "state" / "characteros" / "notebook.jsonl")
    assert not book.exists() or "below 20 degrees" in book.read_text(), "what it found is not in the notebook"
    print("its browser brought to the middle, the best page and its note in front")

    # Turning off with pages open: the night shift.
    for page in ("a", "b"):
        subprocess.Popen(["desktop/open-site.sh", f"http://127.0.0.1:8796/{page}.html"], env=desk.env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        desk.run(["sleep", "2.5"])
    wait_for("their pages", lambda: sum(1 for w in windows() if w.app_id == "chromium-browser"), timeout=40)
    desk.run(["sleep", "3"])
    wait_for("them to be quiet", lambda: not said("fox"), timeout=40)
    SocketStage(sock).signal("power.off")
    asking = answer("nightshift.yes", "yes")
    print("asked:", asking["text"])
    wait_for("the lamplight", lambda: (scene().get("night") or {}).get("reason") == "nightshift", timeout=10)
    desk.run(["sleep", "1"])
    desk.screenshot(out / "3-lamplight.png")
    wait_for("the night shift to be done", lambda: journal("night_shift_done"), timeout=60)
    assert journal("night_shift_start")[0]["args"]["pages"] == 2, journal("night_shift_start")
    assert journal("night_shift_done")[0]["allowed"] is True
    wait_for("the lights out", lambda: journal("power_off"), timeout=20)

    # Morning: the daemon starts again; the pages come back, the letter on top.
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])   # (desktop/start.sh brings it straight back)
    wait_for("the morning desk", lambda: journal("morning_desk"), timeout=90)
    letter = wait_for("the letter in front", lambda: next((w for w in windows() if w.focused and "letter" in w.title.lower()), None), timeout=40)
    desk.run(["sleep", "1.5"])
    desk.screenshot(out / "4-morning.png")
    print("morning: the letter on top:", letter.title)
    subprocess.run(["pkill", "-f", f"mousepad {out / 'notes.txt'}"])
    print("PASS: researched in a browser of its own on their screen, glowing, with notes on its pages; showed them; "
          "read their pages by lamplight on the way off; laid them back out in the morning with the letter on top")
finally:
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
