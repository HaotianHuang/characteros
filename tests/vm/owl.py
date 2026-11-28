#!/usr/bin/env python3
"""Headless test of a grown-up's companion in thought, in the real session with the real
browser. On a computer nobody has set up for a child, the Owl and the Fox live there. The
Owl introduces itself and learns a name; reads an essay over your shoulder and the page
goes in the notebook; says what it makes of the page when asked, and of a passage selected
in any window (Super+Space); opens the notebook the two of you keep; keeps quiet for a
while when asked; and after the computer has been off, knows where you had got to.
With no AI service it says so in its own words and everything else still works.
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
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
site = out / "site"
site.mkdir(parents=True)
(site / "index.html").write_text("""<html><head><title>On Exactitude in Science - The Example Review</title></head>
<body style="font: 20px Georgia, serif; margin: 48px; max-width: 640px"><h1>On Exactitude in Science</h1>
<p>In that Empire, the Art of Cartography attained such Perfection that the map of a single Province occupied the
entirety of a City, and the map of the Empire, the entirety of a Province.</p>
<p>In time, the Cartographers Guilds struck a Map of the Empire whose size was that of the Empire, and which coincided
point for point with it. The following Generations saw that that vast Map was Useless.</p></body></html>""")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)
server = http.server.ThreadingHTTPServer(("127.0.0.1", 8793), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs")
(out / "settings.json").write_text(json.dumps({"read_seconds": 8, "read_again_seconds": 600, "idle_seconds": [9999, 9999]}))
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"), XDG_DATA_HOME=str(out / "data"),
                XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_READ_AFTER="6", CHARACTEROS_FAKE_TIME="15:00")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "cast").write_text("characters/sage\ncharacters/fox\n")   # (the Owl, added in the settings)
sock =f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"
notebook_file = out / "state" / "characteros" / "notebook.jsonl"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def owl():
    return SocketStage(sock, who="sage")


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def notebook(kind):
    rows = [json.loads(line) for line in notebook_file.read_text().splitlines()] if notebook_file.exists() else []
    return [r for r in rows if r["kind"] == kind]


def says(part=None, timeout=60):
    """Wait for the Owl to say something (with `part` in it), and return it."""
    return wait_for(f"the Owl to say {part or 'something'}",
                    lambda: (lambda s: s if s and (part is None or part.lower() in s.lower()) else None)(owl().state()["saying"]), timeout=timeout)


def quiet(timeout=60):
    wait_for("the Owl to finish", lambda: not owl().state()["saying"], timeout=timeout)


def answered(before, timeout=70):
    """It was asked something: wait for a reply that came from its brain, or its own way
    of saying that the AI is not there. Returns (line, True if the AI answered)."""
    def reply():
        thought = [r["args"]["reply"] for r in journal("think_result")[before:] if r["args"].get("reply")]
        line = owl().state()["saying"]
        if thought and line == thought[-1]:
            return line, True
        if line and ("cloud" in line or "AI" in line or "Where were we" in line or "make up your mind" in line or "kept thinking" in line):
            return line, False
        return None
    return wait_for("the Owl to answer", reply, timeout=timeout)


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["sage", "fox"] and s["dock"])(scene()), timeout=40)
    ids = [d[0] for d in scene()["dock"]]
    assert "notebook" in ids and "terminal" in ids and "draw" not in ids and "learn" not in ids, ids

    # It introduces itself, and learns what to call you.
    says("I'm the Owl")
    says("Click me")
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "1-meeting.png")
    owl()._send(cmd="pet")
    wait_for("it to ask a name", lambda: scene().get("prompt") == "Your name", timeout=20)
    owl()._send(cmd="said", text="Dana")
    says("Dana. Good.")
    wait_for("the welcome to finish", lambda: owl().state()["anim"] == "idle" and not owl().state()["saying"], timeout=60)

    # Reading together: the page goes in the notebook, and the Owl comes over to read it.
    subprocess.Popen(["desktop/open-site.sh", "http://127.0.0.1:8793/"], env=desk.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for("the page to be written in the notebook", lambda: notebook("read"), timeout=90)
    assert notebook("read")[0]["text"] == "On Exactitude in Science", notebook("read")
    wait_for("the Owl to come and sit by the page", lambda: owl().state()["anim"] == "sit", timeout=90)
    desk.run(["sleep", "8"])   # (it reads for a few seconds before it thinks)
    read = [r for r in journal("think") if "page" in r["args"]["sent_to_cloud"]["observed"]]
    if read:  # it has an AI to think with: let it finish
        wait_for("it to have finished thinking about the page", lambda: len(journal("think_result")) >= len(journal("think")), timeout=90)
    desk.run(["sleep", "2"])
    print("reading along, unasked:", owl().state()["saying"] or "(it kept its thoughts to itself)")
    desk.screenshot(out / "2-reading-along.png")
    quiet()

    # Asked what it makes of it.
    before = len(journal("think_result"))
    owl()._send(cmd="said", text="What do you make of this?")
    line, thought = answered(before)
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "2b-what-it-makes-of-it.png")
    print("asked what it makes of the page:", line)
    if thought:
        sent = journal("think")[-1]["args"]["sent_to_cloud"]["observed"]
        assert "Cartography" in sent.get("page", {}).get("text", ""), "it answered without reading the page"
        assert notebook("you")[-1]["text"] == "What do you make of this?" and notebook("owl"), "the exchange was not kept"
        assert "name" not in sent and "Dana" not in json.dumps(sent), "their name left the computer"
    else:
        assert "cloud" in line or "AI" in line, line
    quiet()

    # A passage selected in any window, and Super+Space.
    desk.run(["wl-copy", "--primary", "The following Generations saw that that vast Map was Useless."])
    before = len(journal("think_result"))
    desk.run([sys.executable, "desktop/poke.py", "ask"])
    line, thought = answered(before)
    print("asked about a selected passage:", line)
    assert journal("ask_selection")[-1]["args"]["characters"] > 20
    if thought:
        assert "vast Map" in journal("think")[-1]["args"]["sent_to_cloud"]["observed"]["selected"]
    quiet()

    # The notebook the two of them keep.
    owl()._send(cmd="said", text="Show me the notebook")
    wait_for("the notebook to open", lambda: [w for w in windows() if w.title.startswith("Notebook")], timeout=40)
    desk.run(["sleep", "2"])
    desk.screenshot(out / "3-notebook.png")
    page = (out / "state" / "characteros" / "notebook.html").read_text()
    assert "Dana's notebook" in page and "On Exactitude in Science" in page, page[:300]

    # The library: the page it read is filed on this computer, and can be found by what it said.
    found = wait_for("the page to be filed in the library", lambda: "On Exactitude in Science" in desk.run(
        [sys.executable, "-m", "chard.library", "search", "cartographers", "guilds"], capture_output=True, text=True).stdout, timeout=30)
    assert found

    # Quiet to work in, and the end of it.
    owl()._send(cmd="said", text="Focus for 5 minutes")
    says("5 minutes")
    wait_for("the countdown", lambda: scene()["time_left"] == 5, timeout=10)
    quiet()
    owl()._send(cmd="said", text="I'm done")
    wait_for("the countdown to go", lambda: scene()["time_left"] is None, timeout=10)
    quiet()

    # Off and on again, some days later: it knows where you had got to.
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    rows = [json.loads(line) for line in notebook_file.read_text().splitlines()]
    notebook_file.write_text("".join(json.dumps(dict(r, ts=r["ts"] - 2 * 86400)) + "\n" for r in rows))
    first = subprocess.run(["pgrep", "-f", "python3 -m [c]hard"], capture_output=True, text=True).stdout.split()
    before = len(journal("think_result"))
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    wait_for("the characters to come back", lambda: (lambda now: now and now != first)(
        subprocess.run(["pgrep", "-f", "python3 -m [c]hard"], capture_output=True, text=True).stdout.split()), timeout=30)
    line, thought = answered(before, timeout=90)
    print("sitting down again:", line)
    if not thought:
        assert "On Exactitude in Science" in line, line
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "4-again.png")
    quiet(90)

    # "Put the desk back": the page of the last sitting is opened again...
    assert not windows(), [w.title for w in windows()]
    owl()._send(cmd="said", text="Put the desk back")
    wait_for("the page to come back", lambda: [w for w in windows() if w.title.startswith("On Exactitude in Science")], timeout=60)
    says("left")   # "There. As you left it.", or one of its other ways of saying so
    # ...and, being back on a page they talked about another day, what was said then is in the margin.
    if [r for r in notebook("owl") if r.get("about") == "On Exactitude in Science"]:   # (with no AI it said nothing to note)
        note = wait_for("the note in the margin", lambda: scene().get("margin"), timeout=40)
        assert note["text"] in [r["text"] for r in notebook("owl")], note
        desk.run(["sleep", "0.6"])
        desk.screenshot(out / "5-margin.png")
        print("in the margin:", note["when"], "|", note["text"][:80])
    print("notebook:", [(r["kind"], r["text"][:50]) for r in notebook("read") + notebook("you")])
    print("PASS: the Owl met a grown-up, read along, said what it made of a page and of a selection, kept the notebook, "
          "kept quiet when asked, knew where they had got to, put the desk back and left a note in the margin")
finally:
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    desk.stop()
