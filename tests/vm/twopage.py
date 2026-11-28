#!/usr/bin/env python3
"""Act II, every app two-player, in a web page with a real browser: their letter in a page's text box, their
caret after "Dear Sam,". They ask the Fox to tighten a sentence further down; it types its version in at a
person's pace at a caret of its own, an orange bar with "Fox" on a flag, while they go on writing at theirs
(the page types for them, as their keys would). At the end both are in, neither caret moved the other, and
their caret is where their own writing left it.

(The Fox's step comes from a script, not the AI.) Safe beside live mode."""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.memory import Memory  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

BASE, SITE = 16578, 16590
BEFORE = "The river was slow and it was brown and it was wide, the way rivers are in summer."
AFTER = "The river was slow, brown and wide, as rivers are in summer."
THEIRS = " I miss you already."
LETTER = f"Dear Sam,\n\nThanks for the photos. {BEFORE} We swam twice.\n\nLove, Dana"

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-twopage-"))
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
# The page says how it stands in its title: where their caret is, whether the Fox's flag is up, and the text.
(site / "letter.html").write_text("""<!doctype html><html><head><meta charset="utf-8"><title>Letter</title></head>
<body style="font:18px Georgia,serif;margin:40px;background:#f6f1e7">
<h2 style="font:600 15px system-ui">A letter</h2>
<textarea id="t" style="width:820px;height:300px;font:19px/1.5 Georgia,serif;padding:14px"></textarea>
<script>
const t = document.getElementById("t");
t.value = %s;
t.focus();
const mine = t.value.indexOf("Dear Sam,") + "Dear Sam,".length;
t.setSelectionRange(mine, mine);
let typed = false, flagSeen = false;
const flag = () => [...document.querySelectorAll("div[aria-hidden=true]")].find((d) => d.textContent === "Fox");
setInterval(() => {
  if (flag()) flagSeen = true;
  if (flagSeen && !typed) {                // (as their keys would: at their caret, where it is now)
    typed = true;
    const theirs = %s;
    let i = 0;
    const key = setInterval(() => {
      if (i >= theirs.length) { clearInterval(key); return; }
      t.setRangeText(theirs[i], t.selectionStart, t.selectionEnd, "end");
      i += 1;
    }, 60);
  }
  document.title = "Letter " + JSON.stringify({caret: t.selectionStart, flag: !!flag(), seen: flagSeen, text: t.value});
}, 120);
</script></body></html>""" % (json.dumps(LETTER), json.dumps(THEIRS)))
# The same letter in rich text (as in a mail or notes app): their caret a place in its words, their typing
# going in at their selection as keys would.
(site / "rich.html").write_text("""<!doctype html><html><head><meta charset="utf-8"><title>Rich</title></head>
<body style="font:18px Georgia,serif;margin:40px;background:#eef2f6">
<h2 style="font:600 15px system-ui">A letter, in rich text</h2>
<div id="t" contenteditable="true" style="width:820px;min-height:260px;font:19px/1.5 Georgia,serif;padding:14px;background:#fff;border:1px solid #889"></div>
<script>
const t = document.getElementById("t");
t.innerHTML = %s.split("\\n\\n").map((p) => "<p>" + p.replace(/\\n/g, "<br>") + "</p>").join("");
t.focus();
const first = t.querySelector("p").firstChild;
const sel = getSelection();
sel.collapse(first, "Dear Sam,".length);
const offset = () => {                     // (their caret, as a place in the box's words)
  if (!sel.rangeCount || !t.contains(sel.anchorNode)) return -1;
  const r = document.createRange();
  r.selectNodeContents(t);
  r.setEnd(sel.anchorNode, sel.anchorOffset);
  return r.toString().length;
};
let typed = false, flagSeen = false;
const flag = () => [...document.querySelectorAll("div[aria-hidden=true]")].find((d) => d.textContent === "Fox");
setInterval(() => {
  if (flag()) flagSeen = true;
  if (flagSeen && !typed) {
    typed = true;
    const theirs = %s;
    let i = 0;
    const key = setInterval(() => {
      if (i >= theirs.length) { clearInterval(key); return; }
      document.execCommand("insertText", false, theirs[i]);
      i += 1;
    }, 60);
  }
  document.title = "Rich " + JSON.stringify({caret: offset(), flag: !!flag(), seen: flagSeen, text: t.innerText});
}, 120);
</script></body></html>""" % (json.dumps(LETTER), json.dumps(THEIRS)))
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), lambda *a, **k: http.server.SimpleHTTPRequestHandler(
    *a, directory=str(site), **k))
threading.Thread(target=server.serve_forever, daemon=True).start()

desk = Desktop(out / "logs", key=False)
script = out / "think.json"
script.write_text("[]")
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [9999, 9999]}))
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_SCRIPTED_THINK=str(script), CHARACTEROS_NO_POWEROFF="1",
                CHARACTEROS_THREADS_AFTER="9999")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
Memory(out / "state" / "characteros" / "memory.db", "fox").remember("met")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def page(which="Letter"):
    """How the letter stands, from its window's title."""
    w = next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows() if w.title.startswith(which + " {")), None)
    if w is None:
        return None
    try:
        return json.loads(w.title[len(which) + 1:].rsplit(" - Chromium", 1)[0])
    except ValueError:
        return None


ok = False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s.get("cast") == ["fox"])(SocketStage(sock)._send(cmd="scene")), timeout=40)
    wait_for("the greeting to pass", lambda: not SocketStage(sock, who="fox").state()["saying"], timeout=60)
    subprocess.Popen(["desktop/open-site.sh", f"http://127.0.0.1:{SITE}/letter.html"], env=desk.env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    first = wait_for("their letter", page, timeout=40)
    print("their caret at the start:", first["caret"])
    desk.run(["sleep", "3"])

    script.write_text(json.dumps([
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "edit", "say": "", "edits": [{"find": BEFORE, "put": AFTER}]})},
        {"when": "Take the next step", "reply": json.dumps({"do": "done", "say": ""})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="tighten the river sentence")
    wait_for("its flag in the page", lambda: (page() or {}).get("flag"), timeout=40)
    time.sleep(0.9)
    desk.screenshot(out / "1-writing-beside.png")
    midway = page()
    print("midway:", {k: midway[k] for k in ("caret", "flag")}, repr(midway["text"][:80]))
    end = wait_for("both done", lambda: (lambda p: p if p and AFTER in p["text"] and THEIRS in p["text"] and not p["flag"] else None)(page()),
                   timeout=60)
    text = end["text"]
    print("the letter now:", repr(text))
    assert text.startswith("Dear Sam," + THEIRS + "\n"), "their words went where their caret was"
    assert BEFORE not in text and f"photos. {AFTER} We swam" in text, "the Fox's went where its words were"
    assert end["caret"] == len("Dear Sam," + THEIRS), (end["caret"], "their caret moved")
    desk.screenshot(out / "2-both-in.png")

    # 2. In rich text: the same, by the page's own editing (its undo, its formatting), not by setting its value.
    subprocess.Popen(["desktop/open-site.sh", f"http://127.0.0.1:{SITE}/rich.html"], env=desk.env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    first = wait_for("their rich letter", lambda: page("Rich"), timeout=40)
    print("their caret in rich text:", first["caret"])
    assert first["caret"] == len("Dear Sam,"), first
    desk.run(["sleep", "2"])
    script.write_text(json.dumps(json.loads(script.read_text()) + [
        {"quick": True, "when": "quick first thought", "reply": json.dumps({"say": "", "point": "", "settled": False})},
        {"when": "Take the first step", "reply": json.dumps({"do": "edit", "say": "", "edits": [{"find": BEFORE, "put": AFTER}]})},
        {"when": "Take the next step", "reply": json.dumps({"do": "done", "say": ""})}]))
    SocketStage(sock, who="fox")._send(cmd="said", text="and tighten it here too")
    wait_for("its flag in the rich page", lambda: (page("Rich") or {}).get("flag"), timeout=40)
    time.sleep(1.2)
    desk.screenshot(out / "3-rich-beside.png")
    end = wait_for("both done in rich text", lambda: (lambda p: p if p and AFTER in p["text"] and THEIRS in p["text"] and not p["flag"] else None)(
        page("Rich")), timeout=60)
    text = end["text"]
    print("the rich letter now:", repr(text))
    assert text.startswith("Dear Sam," + THEIRS + "\n"), "their words went where their caret was"
    assert BEFORE not in text and f"photos. {AFTER} We swam" in text, "the Fox's went where its words were"
    assert end["caret"] == len("Dear Sam," + THEIRS), (end["caret"], "their caret moved")
    print("PASS: the Fox wrote its sentence in a page at a caret of its own with its name on it, at a person's pace, while "
          "they wrote at theirs; both went in whole, and their caret stayed theirs; in plain and in rich text")
    ok = True
finally:
    subprocess.run(["pkill", "-9", "-f", f"user-data-dir={out}/[d]ata"])
    desk.stop()
    server.shutdown()
    if ok and not os.environ.get("CHARACTEROS_OUT"):
        shutil.rmtree(out, ignore_errors=True)
sys.exit(0 if ok else 1)
