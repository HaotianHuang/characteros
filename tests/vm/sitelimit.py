#!/usr/bin/env python3
"""Headless test of a daily limit on one website, with the real browser: a grown-up allows
a minute a day of a site; the owl says when it is nearly up, and when it is up the tab is
closed and stays closed if it is opened again, while other sites carry on. Runs inside the VM."""
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
site = out / "site"
site.mkdir(parents=True)
(site / "index.html").write_text("<html><head><title>Funny videos</title></head><body><h1>Funny videos</h1></body></html>")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("0.0.0.0", 8794), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs")
desk.env.update(CHARACTEROS_FAKE_TIME="12:00", CHARACTEROS_PICTURES=str(out / "Pictures"), XDG_STATE_HOME=str(out / "state"))
desk.start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()
household = out / "household.json"
household.write_text(json.dumps({"audience": "kid", "watch_social": False, "site_minutes": {"127.0.0.1": 1}}))
dock = out / "dock.json"
dock.write_text(json.dumps([{"id": "web", "icon": "web", "label": "Web", "command": "true", "window": "chromium-browser"}]))
journal = out / "journal.jsonl"

try:
    desk.start_shell()
    desk.spawn("chard", [sys.executable, "-m", "chard", "--pack", "characters/teacher", "--household", str(household),
                         "--dock", str(dock), "--journal", str(journal), "--memory", str(out / "memory.db"),
                         "--settings", "tests/vm/settings-scene.json", "watch"])
    owl = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="teacher")
    wait_for("the owl", lambda: owl.state()["x"] > 0, timeout=10)
    said = []

    def heard(part):
        now = owl.state()["saying"]
        if now and now not in said:
            said.append(now)
        return any(part in s for s in said)

    titles = lambda: [w.title for w in sway.list_windows()]
    desk.start_browser("http://localhost:8794/")  # another site (to this test), open in a tab behind
    wait_for("the other site", lambda: any("Funny videos" in t for t in titles()), timeout=40)
    desk.start_browser("http://127.0.0.1:8794/")  # the limited one, in front: only time in front counts
    time.sleep(3)
    started = time.monotonic()
    wait_for("the warning that it is nearly up", lambda: heard("of 127.0.0.1 left today"), timeout=30)
    wait_for("the minute to be used up", lambda: heard("for today"), timeout=120)
    took = time.monotonic() - started
    assert 40 <= took <= 110, f"it was closed after {took:.0f}s, not about a minute"
    time.sleep(2)
    assert any("Funny videos" in t for t in titles()), "the other site was closed as well"
    desk.screenshot(out / "1-done-for-today.png")
    desk.start_browser("http://127.0.0.1:8794/again")  # trying again does not work
    time.sleep(6)
    closed = [json.loads(line) for line in journal.read_text().splitlines() if '"site_limit"' in line]
    assert len(closed) >= 2 and all(c["args"]["host"] == "127.0.0.1" for c in closed), closed
    print("the owl said:", said)
    print("PASS: a minute a day of one site was warned about, enforced, and stayed enforced; the other site carried on")
finally:
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    desk.stop()
    server.shutdown()
