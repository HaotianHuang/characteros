#!/usr/bin/env python3
"""Headless test of the Fox as the mail carrier, in the real session. The desktop's notifications
come to it: a program sends one (notify-send, over D-Bus, as any program would), and the Fox
trots over with an envelope and holds the letter up. Opened, the program hears its letter was
opened, as it would from any notification. Another program's letters are waved off three times
running; the fourth goes in the satchel without being brought over, and the satchel shows.
Runs inside the VM."""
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
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_CACHE_HOME=str(out / "cache"),
                CHARACTEROS_SETTINGS=str(out / "settings.json"), CHARACTEROS_FAKE_TIME="15:00")
bus = f"/run/user/{os.getuid()}/bus"
if "DBUS_SESSION_BUS_ADDRESS" not in desk.env and os.path.exists(bus):
    desk.env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
(out / "config" / "characteros").mkdir(parents=True)
(out / "config" / "characteros" / "cast").write_text("characters/sage\ncharacters/fox\n")   # (the Owl, added in the settings)
(out / "state" / "characteros").mkdir(parents=True)
for pet in ("sage", "fox"):
    Memory(out / "state" / "characteros" / "memory.db", pet).remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def together():
    return SocketStage(sock)._send(cmd="together")


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def send(app, summary, body="", wait=False):
    argv = ["notify-send", "-a", app] + (["-A", "default=Open", "--wait"] if wait else []) + [summary, body]
    return subprocess.Popen(argv, env=desk.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def held_up(n_before=0):
    return wait_for("the letter held up", lambda: (lambda t: t["letter"] if t["letter"] and len(journal("letter")) > n_before else None)(together()),
                    timeout=20)


def press(letter, answer):
    x, y = next((bx, by) for a, bx, by in letter["buttons"] if a == answer)
    SocketStage(sock)._send(cmd="press", x=x, y=y)


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["sage", "fox"] and s["dock"])(scene()), timeout=40)
    wait_for("the Fox to answer for notifications", lambda: subprocess.run(
        ["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus", "--object-path", "/org/freedesktop/DBus",
         "--method", "org.freedesktop.DBus.GetNameOwner", "org.freedesktop.Notifications"],
        env=desk.env, capture_output=True).returncode == 0, timeout=20)
    wait_for("the greeting to pass", lambda: not SocketStage(sock, who="sage").state()["saying"], timeout=60)

    # A letter from the calendar: the Fox brings it; opened, the calendar hears.
    calendar = send("Calendar", "Dentist at 3", "Bring the form", wait=True)
    letter = held_up()
    assert letter["who"] == "fox", letter
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "1-letter.png")
    press(letter, "open")
    answered = calendar.communicate(timeout=10)[0].strip()
    assert answered == "default", f"the calendar heard {answered!r}"
    assert journal("letter_open")[0]["args"]["from"] == "Calendar"
    print("a letter from Calendar: carried, held up, opened; the calendar heard 'default'")

    # Updates, waved off three times running: the fourth goes in the bag.
    for n in range(3):
        wait_for("the Fox's mouth to be empty", lambda: not together()["letter"], timeout=10)
        send("Updates", f"Update {n + 1} ready")
        press(held_up(len(journal("letter"))), "waveoff")
    wait_for("it to say so", lambda: journal("letter_waveoff") and len(journal("letter_waveoff")) == 3, timeout=10)
    send("Updates", "Update 4 ready")
    wait_for("the satchel", lambda: together()["satchel"] == 1, timeout=10)
    assert journal("letter")[-1]["args"]["kept"] == "satchel"
    assert not together()["letter"], "it brought one it had learned to keep back"
    desk.run(["sleep", "0.6"])
    desk.screenshot(out / "2-satchel.png")
    send("Mum", "Call me back")
    assert held_up(len(journal("letter")))["who"] == "fox"
    print("PASS: notifications came to the Fox; one opened told its program; a sender waved off three times went in the satchel, "
          "and others still came straight over")
finally:
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
