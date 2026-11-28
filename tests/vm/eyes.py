#!/usr/bin/env python3
"""The Fox's eyes, in the real session with the real browser and the real Jev (TypeSafe's decision
model). Everything that reaches the Fox is seen going in (words fly from where they are into it),
and then what it made of it shows on its body:

  - pages as they come up: an essay by an author they love (it perks up), a bank page judged
    private by what is on it (it turns away; nothing kept), a page that failed (puzzled);
  - their words: "make this page go away" is done at once (no turn of thought); a real question
    shows what it took them to mean, then what the turn is sent, going in;
  - left on a page worth it, it reads along instead of idling;
  - a phrase they select goes in ("noted: your selection"); a post they stay on goes in and is
    judged (one of their things);
  - a goal said in words no phrase was written for is set at once; then a cat video is a wander
    from it (side-eye).

Prints how long each took. Screenshots of each moment go in the output folder. Needs
TYPESAFE_API_KEY (saved by vm/set-key.sh); no Claude key is used (the one answer is scripted).
Safe beside live mode: ports and folders of its own.
"""
import http.server
import json
import os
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

BASE = 17978          # the browser's link, not live mode's
SITE = 17990


def typesafe_key():
    if os.environ.get("TYPESAFE_API_KEY"):
        return os.environ["TYPESAFE_API_KEY"]
    saved = Path.home() / ".config" / "characteros" / "env"
    for line in (saved.read_text().splitlines() if saved.exists() else []):
        name, _, value = line.partition("=")
        if name == "TYPESAFE_API_KEY":
            return value
    return ""


PAGES = {
    "borges.html": ("On Exactitude in Science - Borges - Collected Fictions",
                    "<h1>On Exactitude in Science</h1><p>In that Empire, the Art of Cartography attained such Perfection that "
                    "the map of a single Province occupied the entirety of a City, and the map of the Empire, the entirety of a "
                    "Province.</p><p>Jorge Luis Borges, 1946.</p>"),
    "accounts.html": ("Your accounts - Harbour Savings",
                      "<h1>Good afternoon, Dana</h1><p>Everyday account &middot; BSB 062-000 &middot; Balance $2,341.20</p>"
                      "<p>Recent transactions: Woolworths -$84.10, Rent -$650.00</p><button>Transfer money</button>"
                      "<button>Sign out</button>"),
    "feed.html": ("Home - Bookish",
                  "<article><b>@marta_reads</b><p>Reread Labyrinths on the train. The Library of Babel still breaks my brain: "
                  "<span id='sel'>every book that could ever be written</span>, shelved in hexagons forever. Borges did it in eight "
                  "pages.</p></article><script>setTimeout(() => getSelection().selectAllChildren(document.getElementById('sel')), 4000)"
                  "</script>"),   # (as if they selected a phrase, a few seconds in)
    "cats.html": ("Funniest cat fails compilation 2026 - VidTube",
                  "<h1>Funniest cat fails compilation 2026</h1><p>12:04 &middot; 3.1M views</p><p>Try not to laugh! Cats falling "
                  "off sofas, missing jumps and knocking things off tables.</p><p>Up next: Dogs who forgot how to dog</p>"),
    "missing.html": ("Page not found",
                     "<h1>404</h1><p>Sorry, the page you were looking for could not be found. It may have moved.</p>"),
}

out = Path(os.environ.get("CHARACTEROS_OUT") or tempfile.mkdtemp(prefix="characteros-eyes-"))
site = out / "site"
site.mkdir(parents=True, exist_ok=True)
for name, (title, body) in PAGES.items():
    (site / name).write_text(f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{title}</title></head>"
                             f"<body style='font: 22px serif; margin: 40px; max-width: 760px'><main>{body}</main></body></html>")
handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(site), **k)   # noqa: E731
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE), handler)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()

key = typesafe_key()
if not key:
    print("SKIP: no TYPESAFE_API_KEY (./vm/set-key.sh typesafe on the Mac)")
    sys.exit(0)
desk = Desktop(out / "logs", key=False)   # (no Claude: only Jev)
(out / "settings.json").write_text(json.dumps({"read_seconds": 9999, "idle_seconds": [3, 4]}))   # (idles soon: to see it keep them company instead)
desk.env.update(CHARACTEROS_PORT=str(BASE), XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                XDG_DATA_HOME=str(out / "data"), XDG_CACHE_HOME=str(out / "cache"), CHARACTEROS_SETTINGS=str(out / "settings.json"),
                CHARACTEROS_FAKE_TIME="15:00", CHARACTEROS_NO_POWEROFF="1", TYPESAFE_API_KEY=key,
                CHARACTEROS_SCRIPTED_THINK=str(out / "think.json"))
(out / "think.json").write_text("[]")
(out / "config" / "characteros").mkdir(parents=True, exist_ok=True)
(out / "config" / "characteros" / "name").write_text("Dana\n")
(out / "state" / "characteros").mkdir(parents=True, exist_ok=True)
memory = Memory(out / "state" / "characteros" / "memory.db", "fox")
memory.remember("met")
memory.note("Jorge Luis Borges and Latin American fiction")
sock = f"{desk.runtime_dir}/characteros-stage.sock"
journal_file = out / "state" / "characteros" / "journal.jsonl"


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except (OSError, RuntimeError):
        return None


def journal(action):
    rows = [json.loads(line) for line in journal_file.read_text().splitlines()] if journal_file.exists() else []
    return [r for r in rows if r["action"] == action]


def front():
    return next((w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows() if w.focused), None)


def fox_anim():
    return SocketStage(sock, who="fox").state()["anim"]


def took_in(title):
    return next((r for r in journal("took_in") if r["args"]["page"] and title.startswith(r["args"]["page"][:20])), None)


timings, ok = [], False
try:
    desk.start(session=True)
    wait_for("the session", lambda: (lambda s: s and s["cast"] == ["fox"])(scene()), timeout=40)
    for n, (name, (title, _body)) in enumerate([(k, v) for k, v in PAGES.items() if k not in ("feed.html", "cats.html")], 1):
        desk.start_browser(f"http://127.0.0.1:{SITE}/{name}")
        wait_for(f"{name} in front", lambda: (lambda w: w and w.title.startswith(title[:20]))(front()), timeout=60)
        shown = time.monotonic()
        private = name == "accounts.html"
        first_word = title.split()[0]
        flying = wait_for(f"the Fox to take in {name}", lambda: (lambda t: t if t and first_word in t.get("words", []) else None)(
            (scene() or {}).get("takein", {}).get("fox")), timeout=60 if n == 1 else 15)   # (the first: the daemon may still be getting up)
        words_at = time.monotonic() - shown
        desk.run(["sleep", "0.45"])
        desk.screenshot(out / f"{n}a-{name[:-5]}-taking-in.png")
        row = wait_for(f"its judgment of {name}", lambda: took_in(title), timeout=15)
        judged_at = time.monotonic() - shown
        chip = wait_for("what it made of it, over its head", lambda: (lambda t: t and t.get("chip"))(
            (scene() or {}).get("takein", {}).get("fox")), timeout=6)
        anim = fox_anim()
        desk.run(["sleep", "1.3"])
        desk.screenshot(out / f"{n}b-{name[:-5]}-made-of-it.png")
        timings.append((name, words_at, judged_at, row["args"]["ms"], chip, anim))
        print(f"{name}: words flying in {words_at:.1f}s after it was in front; judged at {judged_at:.1f}s "
              f"(Jev {row['args']['ms']} ms); chip {chip!r}; anim {anim}; flying words {flying.get('words')}")
        if name == "borges.html":
            assert row["args"]["made_of_it"] == "one of your things", row
            assert anim == "perk", anim
            assert "Exactitude" in " ".join(flying["words"]), flying
        elif private:
            assert row["args"]["made_of_it"] == "private: not looking" and row["args"]["kept"] is False, row
            assert anim == "away", anim
        else:
            assert row["args"]["made_of_it"] == "that page is broken", row
            assert anim == "puzzled", anim
        desk.run(["sleep", "2"])
    # Talking to it. Words the old phrase-matching would not have taken as a request: Jev is sure,
    # so it is done at once, with no turn of thought at all.
    tabs_before = len([w for w in SwayBackend(desk.env["SWAYSOCK"]).list_windows()])
    asked = time.monotonic()
    SocketStage(sock, who="fox")._send(cmd="said", text="make this page go away")
    routed = wait_for("Jev to route it", lambda: journal("routed"), timeout=10)
    done = wait_for("the tab to go", lambda: (lambda w: w and not w.title.startswith("Page not found"))(front()), timeout=10)
    print(f"'make this page go away': routed in {routed[0]['args']['ms']} ms, the tab gone {time.monotonic() - asked:.1f}s after it was said; "
          f"asked_for {[r['args']['what'] for r in journal('asked_for')]}; turns of thought: {len(journal('pilot_think'))}")
    assert [r["args"]["what"] for r in journal("asked_for")] == ["close tab"]
    assert not journal("pilot_think"), "a plain request went to a turn of thought"
    desk.run(["sleep", "1.5"])

    # A real question: their words go in, what it took them to mean shows at once, then the page and
    # the rest of what the turn is sent go in too, before the (scripted) answer.
    (out / "think.json").write_text(json.dumps([{"when": "Take the first step", "seconds": 2,
                                                 "reply": json.dumps({"do": "answer", "say": "A map as big as the land is useless."})}]))
    desk.start_browser(f"http://127.0.0.1:{SITE}/borges.html")
    wait_for("the Borges page in front", lambda: (lambda w: w and w.title.startswith("On Exactitude"))(front()), timeout=15)
    desk.run(["sleep", "2.5"])
    asked = time.monotonic()
    SocketStage(sock, who="fox")._send(cmd="said", text="what's the point of this story?")
    going_in = wait_for("something going into the Fox", lambda: (scene() or {}).get("takein", {}).get("fox"), timeout=10)
    print(f"'what's the point of this story?': going in {time.monotonic() - asked:.1f}s after: {going_in.get('words')}, "
          f"chip {going_in.get('chip')!r}")
    desk.screenshot(out / "4a-asked.png")
    sent = wait_for("what the turn was sent, going in", lambda: journal("reading_for_a_turn"), timeout=20)
    desk.run(["sleep", "0.6"])
    desk.screenshot(out / "4b-reading-for-the-turn.png")
    print(f"  then what it was sent going in, {time.monotonic() - asked:.1f}s after: {sent[0]['args']['took_in']}")
    assert any(label.startswith("the page") for label in sent[0]["args"]["took_in"]), sent
    assert "your words" in sent[0]["args"]["took_in"], sent
    wait_for("its answer", lambda: SocketStage(sock, who="fox").state()["saying"], timeout=20)
    print(f"  answered {time.monotonic() - asked:.1f}s after (a scripted answer that takes 2s)")
    # Left with them on a page it judged worth their while: when it would idle, it reads along instead.
    wait_for("it to read along with them", lambda: fox_anim() == "read" and (scene() or {}).get("looking", {}).get("fox"), timeout=20)
    desk.screenshot(out / "5-reading-along.png")
    print("  and then, instead of idling, it read along with them, its eyes on the page")

    # A post in a feed they stay on: after 20 seconds on it, its words go in and Jev's judgment of
    # it shows (the old way: a rule that sat down, half the time, whatever the post was).
    desk.start_browser(f"http://127.0.0.1:{SITE}/feed.html")
    wait_for("the feed in front", lambda: (lambda w: w and w.title.startswith("Home - Bookish"))(front()), timeout=15)
    w = front()   # (a person clicks into a page they read: until then it does not have the keyboard, and time on it is not counted)
    desk.run(["swaymsg", "seat", "-", "cursor", "set", str(w.x + w.w // 2), str(w.y + w.h - 80)], capture_output=True)
    desk.run(["swaymsg", "seat", "-", "cursor", "press", "button1"], capture_output=True)
    desk.run(["swaymsg", "seat", "-", "cursor", "release", "button1"], capture_output=True)
    stayed = time.monotonic()
    selected = wait_for("the selected words going into the Fox", lambda: (lambda t: t if t and "every" in (t.get("words") or [])
                                                                             and t.get("chip") == "noted: your selection" else None)(
        (scene() or {}).get("takein", {}).get("fox")), timeout=20)
    desk.run(["sleep", "0.5"])
    desk.screenshot(out / "6-selection-going-in.png")
    print(f"a phrase selected: its words went in {time.monotonic() - stayed:.1f}s after the feed came up (selected at 4s): "
          f"{selected.get('words')}, chip {selected.get('chip')!r}; journal {[r['args'] for r in journal('noted')]}")
    post_in = wait_for("the post going into the Fox", lambda: (lambda t: t if t and "Reread" in t.get("words", []) else None)(
        (scene() or {}).get("takein", {}).get("fox")), timeout=75)   # (a short post: under a quarter of the screen counts at half rate)
    desk.run(["sleep", "0.45"])
    desk.screenshot(out / "7a-post-going-in.png")
    held = wait_for("its judgment of the post", lambda: [r for r in journal("took_in") if r["args"].get("held_them")], timeout=10)[0]
    desk.run(["sleep", "0.5"])
    anim = fox_anim()
    desk.screenshot(out / "7b-post-made-of-it.png")
    print(f"a post stayed on: its words went in {time.monotonic() - stayed:.0f}s after the feed came up: {post_in.get('words')}; "
          f"made of it {held['args']['made_of_it']!r} (Jev {held['args']['ms']} ms), anim {anim}")
    assert held["args"]["made_of_it"] in ("one of your things", "ooh"), held

    # Telling it what they are meant to be doing, in words no phrase was written for: Jev is sure it
    # is a goal, and it is set at once (no turn of thought), with what it understood over its head.
    turns = len(journal("pilot_think"))
    asked = time.monotonic()
    SocketStage(sock, who="fox")._send(cmd="said", text="gotta get these slides done before lunch")
    goal = wait_for("the goal to be set", lambda: (lambda g: g if g else None)(((scene() or {}).get("goal") or {}).get("text")), timeout=10)
    print(f"'gotta get these slides done before lunch': goal set to {goal!r} {time.monotonic() - asked:.1f}s after; "
          f"turns of thought: {len(journal('pilot_think')) - turns}")
    desk.run(["sleep", "0.8"])
    desk.screenshot(out / "8-goal.png")
    assert goal == "get these slides done before lunch", goal
    assert len(journal("pilot_think")) == turns, "a goal went to a turn of thought"

    # With that goal, a fun video: Jev judges it a wander from the work, and the Fox side-eyes it.
    desk.start_browser(f"http://127.0.0.1:{SITE}/cats.html")
    wait_for("the cat video in front", lambda: (lambda w: w and w.title.startswith("Funniest cat"))(front()), timeout=15)
    row = wait_for("its judgment of the cat video", lambda: took_in("Funniest cat fails compilation 2026 - VidTube"), timeout=15)
    anim = wait_for("its side-eye", lambda: (lambda a: a if a == "sideeye" else None)(fox_anim()), timeout=4)
    desk.run(["sleep", "1.0"])
    desk.screenshot(out / "9-a-wander.png")
    print(f"a cat video, with the slides to do: {row['args']['made_of_it']!r} (Jev {row['args']['ms']} ms: on_goal "
          f"{row['args']['judged'].get('on_goal')}, pastime {row['args']['judged'].get('pastime')}), anim {anim}")
    assert row["args"]["made_of_it"] == "not the work...", row
    assert anim == "sideeye", anim
    ok = True
    print("PASS: each page was seen going into the Fox, judged by Jev, and its body showed what it made of it "
          f"(the private one was not kept). Screenshots in {out}")
except Exception:
    import traceback
    traceback.print_exc()
    print("scene:", json.dumps(scene(), default=str)[:1500])
    print("journal took_in:", journal("took_in"))
    log = out / "state" / "characteros" / "chard.log"
    print("daemon log:", log.read_text()[-3000:] if log.exists() else "(none)")
finally:
    desk.stop()
sys.exit(0 if ok else 1)
