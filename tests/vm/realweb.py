#!/usr/bin/env python3
"""Browsing the real web together (needs the internet, so it is not in the everyday run):
the cat keeps a child company on a real encyclopedia page, a real search and a real video
page, with no AI, and says something about each. Runs inside the VM."""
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
desk.env.update(CHARACTEROS_FAKE_TIME="12:00", CHARACTEROS_PICTURES=str(out / "Pictures"), XDG_STATE_HOME=str(out / "state"))
desk.start()
household = out / "household.json"
household.write_text(json.dumps({"audience": "kid"}))
dock = out / "dock.json"
dock.write_text(json.dumps([{"id": "web", "icon": "web", "label": "Web", "command": "true", "window": "chromium-browser"}]))
PAGES = [("an encyclopedia page", "https://simple.wikipedia.org/wiki/Volcano", "Volcano"),
         ("a search", "https://duckduckgo.com/?q=baby+owls", "baby owls"),
         ("a video", "https://www.youtube.com/watch?v=aqz-KE-bpKQ", "Big Buck Bunny")]

try:
    desk.start_shell()
    desk.spawn("chard", [sys.executable, "-m", "chard", "--pack", "characters/companion", "--household", str(household),
                         "--journal", str(out / "journal.jsonl"), "--memory", str(out / "memory.db"), "--dock", str(dock),
                         "--settings", "tests/vm/settings-scene.json", "watch"])
    cat = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="companion")
    wait_for("the cat", lambda: cat.state()["x"] > 0, timeout=10)
    for n, (what, url, about) in enumerate(PAGES, 1):
        desk.start_browser(url)
        line = wait_for(f"the cat to say something about {what}",
                        # (about a video it sometimes just asks to watch too: any remark will do there)
                        lambda: (lambda s: s if s and (about.lower() in s.lower() or what == "a video") else None)(cat.state()["saying"]),
                        timeout=150)
        desk.run(["sleep", "1"])
        desk.screenshot(out / f"{n}-{about.split()[0].lower()}.png")
        print(f"on {what}: {line}")
        wait_for("it to finish", lambda: not cat.state()["saying"], timeout=15)
    print("kept:", [n for n in Memory(out / "memory.db", "companion").notes() if n.startswith("saw: ")])
    print("PASS: the cat kept a child company on a real encyclopedia page, a real search and a real video")
finally:
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    desk.stop()
