#!/usr/bin/env python3
"""Headless test of browsing together, with the real browser and no AI: a child opens a
page about volcanoes; the cat comes over to the window, says something about volcanoes,
and remembers it; the week's map for a grown-up lists it. Runs inside the VM."""
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
site = out / "site"
site.mkdir(parents=True)
(site / "index.html").write_text("""<html><head><title>Volcano - Kids Encyclopedia</title></head>
<body style="font: 22px sans-serif; margin: 40px"><h1>Volcano</h1>
<p>A volcano is a mountain that opens downward to a pool of molten rock below the surface of the earth.</p></body></html>""")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 8792), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs")
desk.env.update(CHARACTEROS_FAKE_TIME="12:00", CHARACTEROS_PICTURES=str(out / "Pictures"), XDG_STATE_HOME=str(out / "state"))
desk.start()
settings = json.loads(Path("tests/vm/settings-scene.json").read_text())
settings["learning_sites"] = ["127.0.0.1"]  # stands in for an encyclopedia
(out / "settings.json").write_text(json.dumps(settings))
household = out / "household.json"
household.write_text(json.dumps({"audience": "kid"}))  # a child's computer: no AI, no reading of page text
journal = out / "journal.jsonl"
dock = out / "dock.json"
dock.write_text(json.dumps([{"id": "web", "icon": "web", "label": "Web", "command": "true", "window": "chromium-browser"}]))

try:
    desk.start_shell()
    desk.spawn("chard", [sys.executable, "-m", "chard", "--pack", "characters/companion", "--household", str(household),
                         "--journal", str(journal), "--memory", str(out / "memory.db"), "--dock", str(dock),
                         "--settings", str(out / "settings.json"), "watch"])
    cat = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="companion")
    wait_for("the cat", lambda: cat.state()["x"] > 0, timeout=10)
    desk.start_browser("http://127.0.0.1:8792/")
    line = wait_for("the cat to say something about the page", lambda: (lambda s: s if s and "Volcano" in s else None)(cat.state()["saying"]),
                    timeout=90)
    desk.screenshot(out / "1-reading-along.png")
    print("the cat said:", line)
    assert "saw: Volcano" in Memory(out / "memory.db", "companion").notes(), "it did not keep what the page was about"
    asked = [r for r in map(json.loads, journal.read_text().splitlines()) if r["action"] == "think"] if journal.exists() else []
    assert not asked, "the AI was asked"
    desk.run(["sleep", "8"])  # long enough for the system's own map to note it

    # The characters' program restarts now and then (a new cast, a drawing come to life).
    # The browser must carry on telling the new one what is in front, with nothing done by the child.
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.run(["sleep", "2"])
    (site / "lava.html").write_text("<html><head><title>Lava - Kids Encyclopedia</title></head><body><h1>Lava</h1></body></html>")
    desk.spawn("chard-again", [sys.executable, "-m", "chard", "--pack", "characters/companion", "--household", str(household),
                               "--journal", str(journal), "--memory", str(out / "memory.db"), "--dock", str(dock),
                               "--settings", str(out / "settings.json"), "watch"])
    desk.run(["sleep", "4"])
    desk.start_browser("http://127.0.0.1:8792/lava.html")
    again = wait_for("the cat to speak about the next page after the restart",
                     lambda: (lambda s: s if s and "Lava" in s else None)(cat.state()["saying"]), timeout=120)
    print("after a restart the cat said:", again)
    desk.run(["sleep", "8"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.run(["sleep", "1"])
    week = desk.run([sys.executable, "-m", "chard", "--journal", str(journal), "--household", str(household), "report"],
                    capture_output=True, text=True).stdout
    print(week.strip())
    assert "Looked up or read about:" in week and "Volcano" in week and "Lava" in week, week
    print("PASS: the cat read along, spoke about the page, remembered it, and the week's map has it")
finally:
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    desk.stop()
    server.shutdown()
