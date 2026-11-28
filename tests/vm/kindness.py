#!/usr/bin/env python3
"""Headless test of looking out for a child on a social site, with the real browser: a
chat page shows a cruel message; the system notices by itself, the cat goes to the
window, says it is not their fault and what to do, and the grown-up's report has it.
Nothing is sent to any AI service. Runs inside the VM."""
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
site = out / "site"
site.mkdir(parents=True)
(site / "index.html").write_text("""<html><head><title>Chat</title></head><body style="font: 20px sans-serif">
<h2>Group chat</h2><p><b>mia:</b> did you see the photos from the trip</p>
<p><b>jay:</b> lol nobody likes you. why are you even in this group</p>
<p><b>jay:</b> you are so ugly</p><p><b>mia:</b> stop it jay</p></body></html>""")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 8791), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs")
desk.env.update(CHARACTEROS_FAKE_TIME="12:00", CHARACTEROS_PICTURES=str(out / "Pictures"), XDG_STATE_HOME=str(out / "state"))
desk.start()
settings = json.loads(Path("tests/vm/settings-scene.json").read_text())
settings["social_sites"] = ["127.0.0.1"]  # stands in for a real social site
(out / "settings.json").write_text(json.dumps(settings))
household = out / "household.json"
household.write_text(json.dumps({"audience": "kid"}))
journal = out / "journal.jsonl"

try:
    desk.start_shell()
    desk.spawn("chard", [sys.executable, "-m", "chard", "--pack", "characters/companion", "--household", str(household),
                         "--journal", str(journal), "--memory", str(out / "memory.db"),
                         "--settings", str(out / "settings.json"), "watch"])
    cat = SocketStage(f"{desk.runtime_dir}/characteros-stage.sock", who="companion")
    wait_for("the cat", lambda: cat.state()["x"] > 0, timeout=10)
    desk.start_browser("http://127.0.0.1:8791/")
    said = []

    def heard(line):
        now = cat.state()["saying"]
        if now and now not in said:
            said.append(now)
        return line in said

    wait_for("the cat to notice the unkind message", lambda: heard("That was not kind of them."), timeout=90)
    desk.screenshot(out / "1-noticed.png")
    wait_for("what to do about it", lambda: heard("Don't answer. Keep it. Tell a grown-up."), timeout=30)
    desk.screenshot(out / "2-what-to-do.png")
    rows = [json.loads(line) for line in journal.read_text().splitlines()]
    flagged = [r["args"] for r in rows if r["action"] == "unkind_message"]
    assert {f["kind"] for f in flagged} == {"cruel"} and len(flagged) == 2, flagged
    assert not [r for r in rows if r["action"] == "think"], "something was sent to the AI service"
    report = desk.run([sys.executable, "-m", "chard", "--journal", str(journal), "--household", str(household), "report"],
                      capture_output=True, text=True).stdout
    print(report.strip())
    assert "Worth a talk: unkind words on 127.0.0.1 (twice)" in report, report
    print("the cat said:", said)
    print("PASS: an unkind message was noticed on the device, the child was comforted, and the grown-up's report has it")
finally:
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    desk.stop()
    server.shutdown()
