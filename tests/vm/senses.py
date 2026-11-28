#!/usr/bin/env python3
"""Headless desktop test of what a character can perceive. The Companion is put on the
browser window and remarks on the page it finds there; asleep, it misses a new window.
Runs inside the VM and makes one or two real model calls if credentials are present."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import REPO, Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
journal_path = out / "journal.jsonl"
desk = Desktop(out / "logs").start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()


def journal(action):
    if not journal_path.exists():
        return []
    rows = [json.loads(line) for line in journal_path.read_text().splitlines()]
    return [r["args"] for r in rows if r["action"] == action]


def poke(*args):
    desk.run([sys.executable, str(REPO / "desktop" / "poke.py"), *args], check=True)


try:
    desk.start_browser("https://example.com/")
    browser = wait_for("browser window", lambda: next(
        (w for w in sway.list_windows() if "hrom" in w.app_id), None), timeout=40)
    desk.start_shell()
    desk.spawn("chard", ["python3", "-m", "chard", "--pack", "characters/companion",
                         "--settings", "tests/vm/settings.json", "--journal", str(journal_path),
                         "--memory", str(out / "memory.db"), "watch"])
    stage = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="companion")
    wait_for("the cat to walk on and settle", lambda: stage.state()["x"] == 90, timeout=10)
    desk.run(["sleep", "1.5"])  # let the daemon start telling the shell where the windows are
    wait_for("the page title to load", lambda: next(
        (w for w in sway.list_windows() if "Example" in w.title), None), timeout=20)

    # Show it the page: pick it up and set it down on the browser window.
    stage.place(browser.x + 300, 60)  # held above the window, then let go
    stage._send(cmd="throw", vx=0, vy=0)
    sent = wait_for("it to look at the page", lambda: journal("think"), timeout=20)[0]
    page = sent["sent_to_cloud"]["observed"].get("page")
    print("read from the page:", {k: (v[:70] + "...") if len(v) > 70 else v for k, v in (page or {}).items()})
    assert page and "documentation" in page["text"], "it did not read the page it was standing on"
    assert sent.get("screenshot") and Path(sent["screenshot"]).stat().st_size > 2000, "no screenshot kept"
    result = wait_for("the model's answer", lambda: journal("think_result"), timeout=20)[0]
    print("brain:", result)
    if result["sent"]:
        assert result["reply"], "the model was asked but the cat said nothing"
        wait_for("the line on screen", lambda: stage.state()["saying"] == result["reply"], timeout=5)
        desk.screenshot(out / "1-remark.png")
        print("notes kept:", Memory(out / "memory.db", "companion").notes())

    # Asleep, it does not notice a window opening.
    poke("away")
    wait_for("the cat to fall asleep", lambda: stage.state()["anim"] == "sleep", timeout=20)
    spot = stage.state()
    desk.spawn("foot", ["foot"])
    wait_for("the terminal", lambda: any(w.app_id == "foot" for w in sway.list_windows()))
    desk.run(["sleep", "4"])
    after = stage.state()
    desk.screenshot(out / "2-asleep.png")
    assert (after["anim"], after["x"]) == ("sleep", spot["x"]), "a sleeping cat reacted to a new window"
    print("slept through a new window opening")

    # Awake again, it does.
    poke("returned")
    wait_for("the cat to wake", lambda: stage.state()["anim"] != "sleep", timeout=6)
    print("PASS: read the page it was shown, and missed what it slept through")
finally:
    desk.stop()
