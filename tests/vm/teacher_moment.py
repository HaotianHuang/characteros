#!/usr/bin/env python3
"""Headless desktop test of the Teacher's moment: you sit on a time-sink site,
the Teacher closes the tab, blocks the site, and brings your work forward.
Runs inside the VM, with example.com standing in for the time sink."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard import blockhelper  # noqa: E402
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from vm.desktop import REPO, Desktop, wait_for  # noqa: E402

SITE = "example.com"
HELPER = ["sudo", "-n", sys.executable, str(REPO / "chard" / "blockhelper.py")]
out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
journal_path = out / "journal.jsonl"


def journal():
    if not journal_path.exists():
        return []
    return [json.loads(line) for line in journal_path.read_text().splitlines()]


def did(action):
    return any(e["action"] == action and e["allowed"] for e in journal())


def resolves_to_nowhere():
    r = subprocess.run(["getent", "ahosts", SITE], capture_output=True, text=True)
    return {line.split()[0] for line in r.stdout.splitlines()} <= {"0.0.0.0", "::"} and bool(r.stdout)


def browser_windows():
    return [w for w in sway.list_windows() if "hrom" in w.app_id]


subprocess.run(HELPER + ["unblock", SITE], check=True)
desk = Desktop(out / "logs").start()
os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
sway = SwayBackend()
stop = threading.Event()
try:
    desk.spawn("foot", ["foot"])  # your work
    wait_for("terminal", lambda: any(w.app_id == "foot" for w in sway.list_windows()))
    desk.start_browser(f"https://{SITE}/")
    browser = wait_for("browser window", lambda: next(
        (w for w in sway.list_windows() if "hrom" in w.app_id), None), timeout=40)
    print("browser app_id:", browser.app_id, "| title:", browser.title)
    desk.start_shell()

    def film():
        n = 0
        while not stop.wait(0.7):
            desk.screenshot(out / f"frame-{n:02d}.png")
            n += 1

    filming = threading.Thread(target=film)
    filming.start()
    desk.spawn("chard", ["python3", "-m", "chard", "--pack", "characters/teacher",
                         "--settings", "tests/vm/settings.json", "--journal", str(journal_path),
                         "--memory", str(out / "memory.db"), "watch"])

    wait_for("the Teacher to close the tab", lambda: did("close_tab"), timeout=40)
    wait_for("the site block", lambda: did("block_site"), timeout=10)
    wait_for("your work to come forward", lambda: did("focus_work"), timeout=20)
    focused = next((w.app_id for w in sway.list_windows() if w.focused), None)
    blocks = blockhelper.parse_blocks(Path("/etc/hosts").read_text())
    print("focused window:", focused, "| blocks:", blocks, "| resolves to nowhere:", resolves_to_nowhere())
    for e in journal():
        print("journal:", e["action"], "allowed" if e["allowed"] else "DENIED",
              {k: v for k, v in e["args"].items() if k != "sent_to_cloud"})
    # With no credentials in the VM the journal must say nothing was sent;
    # with them, whatever was sent is there along with the reply.
    thought = [e["args"] for e in journal() if e["action"] == "think_result"]
    assert len(thought) == 1 and (thought[0]["sent"] or thought[0]["reply"] is None), thought
    print("brain:", thought[0])
    blocks_minutes = next(e["args"]["minutes"] for e in journal() if e["action"] == "block_site")
    assert focused == "foot", "your work is not in front"
    assert SITE in blocks and resolves_to_nowhere(), "the site is not blocked"
    # It was the browser's only tab, so the browser window itself must be gone.
    wait_for("the browser window to close", lambda: not browser_windows(), timeout=10)

    # Try to sneak back while the block is on.
    desk.start_browser(f"https://{SITE}/again")
    closed = next(e["args"]["tab"] for e in journal() if e["action"] == "close_tab")

    def turned_away():
        return [e["args"] for e in journal() if e["action"] == "enforce_block" and e["args"]["tab"] != closed]

    wait_for("the reopened tab to be turned away", turned_away, timeout=30)
    print("reopened tab was turned away:", turned_away()[0])
    assert all(e["args"]["tab"] != closed for e in journal() if e["action"] == "enforce_block"), \
        "the tab the Teacher closed was counted as a sneak"
    wait_for("the sneak to be remembered", lambda: any(
        kind == "sneak" for _, kind, _ in Memory(out / "memory.db", "teacher").moments()), timeout=15)
    wait_for("the reopened browser window to close", lambda: not browser_windows(), timeout=10)
    remembered = [kind for _, kind, _ in Memory(out / "memory.db", "teacher").moments()
                  if kind not in ("seen", "line", "asked_ai")]  # coming on for the day, and which lines it has used
    print("remembered:", remembered)
    assert remembered == ["warning", "offence", "sneak"], "the ladder did not go warning, then close"
    assert blocks_minutes == 3, f"expected 2 minutes plus 1 for the earlier warning, got {blocks_minutes}"
    print("PASS: warned first, then tab closed, site blocked for a limited time, work brought forward")
finally:
    stop.set()
    desk.stop()
    subprocess.run(HELPER + ["unblock", SITE])
    print("after cleanup, resolves to nowhere:", resolves_to_nowhere())
