#!/usr/bin/env python3
"""Writing together, in the real session (what a sitting on 24 November asked for: the Fox writing
beside you, more than a line at a time, patiently, watching what you write):

  1. Command+K (Alt+K from a Mac's viewer) opens the Fox's box with no click, and again shuts it.
  2. In Write, asked from that box "let's write together, you take the forums", it says what part
     it takes, thinks a while, then writes it after their text at a person's pace, at its own caret,
     while they type on at theirs: their words stay in their paragraph, its words in its own.
  3. It looks up from its work only once they pause, and then does what a co-author would: sometimes
     only thinks, sometimes writes on from its own last words, sometimes says a thought aloud. With
     its part done it stays and reads until told to stop.

Claude's side is scripted (the plan and the passages); no key is used. Needs nothing from TypeSafe
either. Safe beside live mode: ports and folders of its own.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from chard.writing import Writing  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 18979          # the browser's link, not live mode's
THEIRS = "The old internet\n\nSome yearn for the old internet where html and css was all there was."
FIRST = "The forums were where it really lived: a few hundred regulars, a sticky thread of rules, and arguments that ran for years."
SECOND = " Nobody there was building an audience; they were keeping a room warm for people they would never meet."
THEY_TYPE = " Geocities pages had guestbooks."

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-together-"))
desk = Desktop(out / "logs", key=False)
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999], "glance_minutes": [900, 901]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_NO_POWEROFF="1", CHARACTEROS_SCRIPTED_THINK=str(out / "think.json"),
                CHARACTEROS_WRITE_TEST="1")
SAID = "Is it the web you miss, or being nineteen?"
(out / "think.json").write_text(json.dumps([
    {"when": "Decide what your", "reply": json.dumps({"say": "I'll take the forums. Keep going.", "part": "the forums", "where": "end",
                                                      "look_up": "", "first": FIRST})},
    {"when": "looked up from your work", "reply": json.dumps({"ponder": "where they're going with it", "do": "wait",
                                                              "look_again_in": 20})},
    {"when": "looked up from your work", "reply": json.dumps({"ponder": "their guestbooks point", "do": "write", "write": SECOND,
                                                              "look_again_in": 15})},
    {"when": "looked up from your work", "reply": json.dumps({"ponder": "what they really miss", "do": "say", "say": SAID,
                                                              "look_again_in": 15})},
    {"when": "looked up from your work", "reply": json.dumps({"ponder": "is that the forums done", "do": "done",
                                                              "say": "That's the forums. I'll stay and read."})},
]))
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"
writing = Writing(path_for=lambda pid: Path(desk.runtime_dir) / f"characteros-write-{int(pid)}.sock")


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def windows():
    return SwayBackend(desk.env["SWAYSOCK"]).list_windows()


def they_type(pid, words, gap=0.06):
    """As they would, a letter at a time at their own caret. (Through Write itself, for tests: the test's
    virtual keyboard reaches the compositor's keys, like Alt+K, but not into the app.)"""
    for letter in words:
        writing._ask(pid, {"cmd": "as_them", "text": letter})
        time.sleep(gap)


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(scene()), timeout=40)
    (out / "essay.txt").write_text(THEIRS)
    desk.spawn("write", [sys.executable, "desktop/write.py", str(out / "essay.txt")])
    window = wait_for("Write", lambda: next((w for w in windows() if w.app_id == "org.characteros.Write"), None), timeout=30)
    wait_for("Write's socket", lambda: writing.here(window.pid), timeout=10)
    desk.run(["sleep", "1"])
    writing._ask(window.pid, {"cmd": "as_them", "text": "", "end": True})   # (their caret at the end of their text)

    # 1. The key opens its box, and again shuts it.
    desk.run(["wtype", "-M", "alt", "k", "-m", "alt"])
    wait_for("its box, from the key", lambda: (scene() or {}).get("typing") == "fox", timeout=5)
    desk.screenshot(out / "1-box-from-the-key.png")
    desk.run(["wtype", "-M", "alt", "k", "-m", "alt"])
    wait_for("its box gone again", lambda: not (scene() or {}).get("typing"), timeout=5)
    print("1. Alt+K (Command+K from a Mac) opened the Fox's box, and again shut it")

    # 2. Asked from its box: it says what it takes, thinks a while, and then writes it after theirs at a
    #    person's pace, while they type on at theirs.
    desk.run(["wtype", "-M", "alt", "k", "-m", "alt"])
    wait_for("its box", lambda: (scene() or {}).get("typing") == "fox", timeout=5)
    in_front = [w.title for w in windows() if w.focused]
    SocketStage(sock, who="fox")._send(cmd="said", text="lets write together, you take the forums")
    asked = time.time()
    desk.run(["sleep", "0.6"])
    SocketStage(sock)._send(cmd="typing_off", who="fox")
    wait_for("Write in front again", lambda: any(w.focused and w.app_id == "org.characteros.Write" for w in windows()), timeout=10)
    wait_for("its first words", lambda: FIRST[:3] in (writing.read(window.pid) or {}).get("text", "")[len(THEIRS):], timeout=60)
    began_writing = time.time()
    they_type(window.pid, THEY_TYPE, 0.045)   # (they type on at their own caret while it writes)
    desk.screenshot(out / "2-both-writing.png")
    wait_for("its first passage all in", lambda: FIRST in (writing.read(window.pid) or {}).get("text", ""), timeout=90)
    took = time.time() - began_writing
    now = writing.read(window.pid)
    print(f"2. asked with {in_front or 'no window'} in front; it thought {began_writing - asked:.1f}s before its first words, "
          f"and took {took:.1f}s over {len(FIRST)} letters")
    theirs, _, its = now["text"].partition("\n\n" + FIRST[:20])
    assert theirs == THEIRS + THEY_TYPE, theirs          # (their words in their paragraph, at their caret)
    assert now["text"].endswith(FIRST), now["text"]       # (its own, whole, after)
    assert began_writing - asked >= 6, began_writing - asked   # (it thought first)
    assert took >= len(FIRST) / 12, took                  # (a person's pace: not all at once)

    # 3. It looks up only once they pause: the first time it only thinks; then, given more of theirs, it writes
    #    on from its own words; then it says a thought aloud instead of writing; then its part is done, and it
    #    stays until told to stop.
    first_beat = wait_for("it to look up a first time", lambda: journal("together_pondered"), timeout=90)[0]["args"]
    print(f"3. first look up: {first_beat}")
    assert first_beat["do"] == "wait" and first_beat["they_were_quiet_for"] >= 3.9, first_beat
    assert first_beat["sent_to_cloud"]["they_added"] > 10, first_beat     # (it took in what they wrote)
    assert writing.read(window.pid)["text"].endswith(FIRST), "it wrote when it meant only to think"
    desk.screenshot(out / "3a-pondering.png")
    they_type(window.pid, " Some had hit counters.", 0.06)
    typed_until = time.time()
    wait_for("its second passage", lambda: SECOND.strip() in (writing.read(window.pid) or {}).get("text", ""), timeout=90)
    second = journal("together_pondered")[1]
    print(f"   second look up, {second['ts'] - typed_until:.1f}s after they stopped: {second['args']}")
    assert second["ts"] - typed_until >= 3.9, second["ts"] - typed_until
    desk.screenshot(out / "3b-it-wrote-on.png")
    wait_for("its thought said aloud", lambda: journal("together_said"), timeout=120)
    desk.screenshot(out / "3c-a-thought-aloud.png")
    wait_for("its part done", lambda: journal("together_part_done"), timeout=120)
    desk.run(["sleep", "2"])
    assert not journal("together_over"), "it left when its part was done"
    SocketStage(sock, who="fox")._send(cmd="said", text="ok stop")
    wait_for("it to stop", lambda: journal("together_over"), timeout=20)
    final = writing.read(window.pid)["text"]
    over = journal("together_over")[-1]["args"]
    print(f"   said aloud: {len(journal('together_said'))} times; final: {final!r}")
    print(f"   over: {over}")
    assert final.startswith(THEIRS + THEY_TYPE + " Some had hit counters."), final
    assert final.endswith(FIRST + SECOND), final
    assert over["why"] == "asked" and over["passages"] == 2, over
    ok = True
    print("PASS: Command+K opened and shut its box; asked to write together it said what it would take, thought before its first "
          "words and wrote them at a person's pace after theirs while they typed at theirs; it looked up only when they paused, "
          "sometimes only thinking, sometimes writing on from its own words, once saying a thought aloud; with its part done it "
          f"stayed until told to stop. Screenshots in {out}")
except Exception:
    import traceback
    traceback.print_exc()
    print("scene:", json.dumps(scene(), default=str)[:1500])
    for action in ("asked_to_write_together", "together_plan", "together_wrote", "together_pondered", "together_over", "together_failed",
                   "talk_key"):
        print(action, [r["args"] for r in journal(action)][-3:])
    log = out / "state" / "characteros" / "chard.log"
    print("daemon log:", log.read_text()[-2500:] if log.exists() else "(none)")
finally:
    desk.stop()
sys.exit(0 if ok else 1)
