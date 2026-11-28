#!/usr/bin/env python3
"""Writing with the Fox, and its marks on a page, in the real session (the three things a sitting on
24 November showed going wrong):

  1. A blank page to write on in the browser (like blankslate.io). Asked from the Fox's own box
     (so no window has the keyboard), "write the next line" puts its sentence in the page, and
     Take it back takes exactly that out. (It used to type with a keyboard the browser does not
     listen to: nothing went in, and it offered Keep anyway.)
  2. Write, with their caret put back at the start of the text: the Fox's line goes in at its own
     caret, where their text ends, and theirs stays where they left it.
  3. Pointing at a comment: the ring round it and what it said, on a note, are drawn into the page
     itself, so when they scroll the ring stays round the same words (words with a link in the
     middle of them, as on Wikipedia, where once it could not find them and rang the screen instead).

Claude's side is scripted (the line, and the turn that points); no key is used. Needs nothing from
TypeSafe either. Safe beside live mode: ports and folders of its own.
"""
import http.server
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from chard.writing import Writing  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE = 17979          # the browser's link, not live mode's
SITE = 17992
START = "really this is what hackernews commenters think:"
LINE = "the board is clueless and everyone online could run it better from the couch."
WRITE_START = "The harbour was empty when she arrived. Nobody came to meet the boat."
WRITE_LINE = "Even the gulls had gone somewhere else."

SLATE = f"""<!doctype html><html><head><meta charset="utf-8"><title>Blank Slate</title></head>
<body style="margin:0;font:22px Georgia,serif;background:#fff"><div style="padding:24px 60px;color:#aaa">blank slate</div>
<div id="ed" contenteditable="true" spellcheck="false" style="min-height:400px;margin:0 60px;outline:none">{START}</div>
<script>const ed = document.getElementById("ed"); ed.focus();
const s = getSelection(); s.selectAllChildren(ed); s.collapseToEnd();
setInterval(() => document.title = "Blank Slate|" + ed.innerText.replace(/\\s+/g, " ").trim(), 300);</script></body></html>"""

COMMENTS = "".join(f"<div class='c'><b>user{n}</b> {n} hours ago<p>{text}</p></div>" for n, text in enumerate([
    "Reinstating him without clearance from the government would have been a problem, given the allegations.",
    "Probably integrity and trust. Regardless of how we want to word it, he was sleeping with direct reports.",
    "<span id='target'>Shareholders <a href='#'>demanded him back</a>, so the board had to <i>oblige</i></span>, the board is a proxy for shareholders.",
    "Sleeping with employees is not great, if there will be a financial penalty for that, I'm sure no one will be against it.",
    "Some shareholders demanded him back, as there was no vote no one knows if a majority wanted him back.",
] + [f"Filler comment number {n} about boards, proxies, votes and who gets to decide what, at some length." for n in range(30)], 1))
THREAD = f"""<!doctype html><html><head><meta charset="utf-8"><title>Thread</title>
<style>body{{font:15px Verdana,sans-serif;margin:30px 80px;background:#f6f6ef}} .c{{margin:0 0 22px}} p{{margin:4px 0}}</style></head>
<body><h2>Nvidia reinstates its CEO</h2>{COMMENTS}
<script>let scrolled = false;
setInterval(() => {{   // (as they did: a moment after the ring is drawn, they scroll on down the thread)
  if (!scrolled && document.querySelector("characteros-ring")) {{ scrolled = true; setTimeout(() => scrollBy(0, 420), 2500); }}
}}, 200);
setInterval(() => {{   // (where the ring is against the words it rings: the test reads it in the title)
  const ring = document.querySelector("characteros-ring"), t = document.getElementById("target").getBoundingClientRect();
  const path = ring && ring.shadowRoot && ring.shadowRoot.querySelector("path");
  const r = path && path.getBoundingClientRect();
  document.title = "Thread|" + (r && r.width ? Math.round(r.top - t.top) + "," + Math.round(r.left - t.left) : "none") + "|" + Math.round(scrollY) +
    "|" + (ring && ring.shadowRoot.querySelector(".say") ? ring.shadowRoot.querySelector(".say").textContent : "");
}}, 250);</script></body></html>"""

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-cowrite-"))
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
(site / "slate.html").write_text(SLATE)
(site / "thread.html").write_text(THREAD)
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)   # noqa: E731
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), handler)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs", key=False)
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999], "glance_minutes": [900, 901]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_NO_POWEROFF="1", CHARACTEROS_SCRIPTED_THINK=str(out / "think.json"))
(out / "think.json").write_text(json.dumps([{"when": "ghostwriter", "reply": LINE}]))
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


def titled(start):
    return next((w for w in windows() if w.title.startswith(start)), None)


def ask_from_its_box(words):
    """As they did: the Fox's box open, so the keyboard is in it and no window has it, and their
    words said from it. (The words go by the stage: the test's virtual keyboard does not reach the
    box, but what matters is that no window is in front while it is asked.)"""
    SocketStage(sock)._send(cmd="talk", who="fox")
    wait_for("its box", lambda: (scene() or {}).get("typing"), timeout=5)
    desk.run(["sleep", "0.5"])
    in_front = [w.title for w in windows() if w.focused]
    print(f"   (its box open: windows in front: {in_front})")
    SocketStage(sock, who="fox")._send(cmd="said", text=words)
    desk.run(["sleep", "1.5"])
    SocketStage(sock)._send(cmd="typing_off", who="fox")


def verdict(choose):
    choice = wait_for("keep or take back", lambda: (scene() or {}).get("verdict"), timeout=60)
    button = next(b for b in choice if b[0] == choose)
    SocketStage(sock)._send(cmd="press", x=button[1], y=button[2])
    wait_for("its cursor to go", lambda: not (scene() or {}).get("pilot"), timeout=20)


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(scene()), timeout=40)

    # 1. A blank page in the browser, asked from its box.
    desk.start_browser(f"http://127.0.0.1:{SITE}/slate.html")
    wait_for("the blank slate", lambda: titled("Blank Slate|"), timeout=60)
    desk.run(["sleep", "3"])
    ask_from_its_box("write the next line")
    went_in = wait_for("its line in the page", lambda: (lambda w: w if w and LINE[:30] in w.title else None)(titled("Blank Slate|")),
                       timeout=60)
    row = wait_for("it to be all in", lambda: journal("wrote_line"), timeout=40)[-1]["args"]
    went_in = titled("Blank Slate|")
    desk.screenshot(out / "1-blank-slate-written.png")
    print(f"1. blank slate: by {row['by']}, {row['letters']} letters: {went_in.title.split('|', 1)[1].replace(' - Chromium', '')[len(START):][:90]!r}")
    assert row["by"] == "page", row
    verdict("undo")
    wait_for("exactly it taken back", lambda: (lambda w: w and w.title.split("|", 1)[1].replace(" - Chromium", "").strip() == START)(titled("Blank Slate|")),
             timeout=30)
    print("   taken back exactly")

    # 2. Write, with their caret at the start: the line goes in at the Fox's caret, theirs stays.
    (out / "chapter.txt").write_text(WRITE_START)
    desk.spawn("write", [sys.executable, "desktop/write.py", str(out / "chapter.txt")])
    window = wait_for("Write", lambda: next((w for w in windows() if w.app_id == "org.characteros.Write"), None), timeout=30)
    wait_for("Write's socket", lambda: writing.here(window.pid), timeout=10)
    desk.run(["sleep", "1"])
    desk.run(["wtype", "-M", "ctrl", "-k", "Home", "-m", "ctrl"])   # (their caret: back at the very start)
    wait_for("their caret at the start", lambda: (writing.read(window.pid) or {}).get("caret") == 0, timeout=5)
    before = writing.read(window.pid)
    print(f"2. Write: their caret at {before['caret']}, the Fox's at {before['fox']} of {len(before['text'])}")
    script = [{"when": "ghostwriter", "reply": LINE}, {"when": "ghostwriter", "reply": WRITE_LINE}]   # (each used once, by its place)
    (out / "think.json").write_text(json.dumps(script))
    ask_from_its_box("write the next line")
    wait_for("its line in Write", lambda: WRITE_LINE in (writing.read(window.pid) or {}).get("text", ""), timeout=60)
    wait_for("it to be all in", lambda: len(journal("wrote_line")) == 2, timeout=40)
    desk.screenshot(out / "2-write-at-its-own-caret.png")
    after = writing.read(window.pid)
    print(f"   now: {after['text']!r}; their caret at {after['caret']}; by {journal('wrote_line')[-1]['args']['by']}")
    assert after["text"].startswith(WRITE_START) and after["text"].rstrip().endswith(WRITE_LINE), after
    assert after["caret"] == 0, after
    assert journal("wrote_line")[-1]["args"]["by"] == "write"
    verdict("keep")
    desk.run(["pkill", "-f", "desktop/[w]rite.py"])

    # 3. A ring in the page: it stays round the same words when they scroll.
    (out / "think.json").write_text(json.dumps(script + [{"when": "Take the first step", "reply": json.dumps(
        {"do": "point", "words": "Shareholders demanded him back, so the board had to oblige", "say": "Wrong on boards: they owe a duty, not obedience."})}]))
    desk.start_browser(f"http://127.0.0.1:{SITE}/thread.html")
    wait_for("the thread", lambda: titled("Thread|"), timeout=30)
    desk.run(["sleep", "2"])
    SocketStage(sock, who="fox")._send(cmd="said", text="what do you think of the comment about shareholders?")
    ringed = wait_for("a ring in the page", lambda: (lambda w: w if w and w.title.split("|")[1] not in ("none", "") else None)(titled("Thread|")),
                      timeout=40)
    desk.run(["sleep", "1.2"])
    desk.screenshot(out / "3a-ringed.png")
    _t, at, scrolled, note = titled("Thread|").title.replace(" - Chromium", "").split("|")[:4]
    print(f"3. ringed: ring {at} px from the words (top, left), page at {scrolled}; note: {note!r}")
    wait_for("them to scroll on", lambda: int(titled("Thread|").title.split("|")[2]) > 300, timeout=10)
    desk.run(["sleep", "0.8"])
    _t, at_after, scrolled_after, _note = titled("Thread|").title.replace(" - Chromium", "").split("|")[:4]
    desk.screenshot(out / "3b-after-scrolling.png")
    print(f"   after scrolling to {scrolled_after}: ring {at_after} px from the words")
    assert int(scrolled_after) > int(scrolled) + 100, (scrolled, scrolled_after)
    assert at_after == at, (at, at_after)
    assert "Wrong on boards" in note, note
    assert journal("lead")[-1]["args"].get("in_page") is True, journal("lead")[-1]   # (in the page, not on the screen)
    ok = True
    print("PASS: a line went into a blank page asked from the Fox's box (and came out exactly); in Write it went in at the Fox's "
          f"own caret with theirs left at the start; and its ring stayed round the words as the page scrolled. Screenshots in {out}")
except Exception:
    import traceback
    traceback.print_exc()
    print("scene:", json.dumps(scene(), default=str)[:1200])
    for action in ("wrote_line", "lead", "pilot_job", "turn_step", "think_result"):
        print(action, [r["args"] for r in journal(action)][-3:])
    log = out / "state" / "characteros" / "chard.log"
    print("daemon log:", log.read_text()[-2500:] if log.exists() else "(none)")
finally:
    desk.stop()
sys.exit(0 if ok else 1)
