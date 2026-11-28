#!/usr/bin/env python3
"""An hour in the life of a family computer, played by pretend people. Runs inside the VM.

Three people take turns at the real session, with the real apps and the real web: Mia, 7;
her brother Leo, 13; and a grown-up, Dana. They use the pointer and the keyboard as a
person would (the compositor moves the pointer and types the keys; nothing is slipped to
the characters behind the screen's back), and a grown-up sets rules and gives the PIN
along the way. Meanwhile everything said on screen and every picture of it is kept:

  out/events.jsonl   what each person did and what each character said, with the time
  out/frames/        the screen every few seconds, for a time-lapse
  out/shots/         the screen at the moments worth looking at
  out/transcript.txt the same events, to read

  python3 vm/simulate.py [minutes, default 60] [out folder]

It is a tool for looking at how the thing feels over a long sitting, not a test: a step
that does not go as a person would expect is written down ("PROBLEM") and the hour goes on.
"""
import datetime
import json
import os
import random
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chard import household as households, kindness  # noqa: E402
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402
from vm.desktop import REPO, Desktop  # noqa: E402

MINUTES = float(sys.argv[1]) if len(sys.argv) > 1 else 60
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/characteros-sim")
SPEED = MINUTES / 60 if MINUTES < 60 else 1.0   # a short rehearsal waits proportionally less
PIN = "2468"
rng = random.Random(7)
for folder in ("frames", "shots", "logs"):
    (OUT / folder).mkdir(parents=True, exist_ok=True)

desk = Desktop(OUT / "logs")
began = time.monotonic()
bed = datetime.datetime.now() + datetime.timedelta(minutes=37 * MINUTES / 60)
household = OUT / "household.json"
STORY = os.environ.get("SIM_STORY", "family")
household.write_text(json.dumps({"audience": "grownup"}) if STORY == "reader" else json.dumps({
    "audience": "kid", "pin_hash": households.hash_pin(PIN), "cloud_for_kids": True, "notes_for_kids": True,
    "bedtime": bed.strftime("%H:%M"), "wake": "07:00", "site_minutes": {"youtube.com": 3}, "watch_social": True}))
desk.env.update(XDG_STATE_HOME=str(OUT / "state"), XDG_CONFIG_HOME=str(OUT / "config"), XDG_DATA_HOME=str(OUT / "data"),
                CHARACTEROS_CHILDREN=str(OUT / "children"), CHARACTEROS_PICTURES=str(OUT / "Pictures"),
                CHARACTEROS_HOUSEHOLD=str(household), CHARACTEROS_SETTINGS=str(OUT / "settings.json"), CHARACTEROS_NO_POWEROFF="1", HOME=os.environ["HOME"])
(OUT / "settings.json").write_text(json.dumps({"social_sites": [*kindness.SOCIAL_SITES, "127.0.0.1"]}))
sock = f"{desk.runtime_dir}/characteros-stage.sock"
events = (OUT / "events.jsonl").open("a")
lock = threading.Lock()
person = ["nobody"]
running = [True]


def clock():
    return time.monotonic() - began


def log(kind, text, **more):
    with lock:
        row = dict(t=round(clock(), 1), who=person[0], kind=kind, text=text, **more)
        events.write(json.dumps(row) + "\n")
        events.flush()
        by = more.get("character") if kind == "says" else person[0] + (f" to {more['character']}" if more.get("character") else "")
        print(f"{int(row['t'] // 60):02d}:{int(row['t'] % 60):02d} [{by}] {kind}: {text}", flush=True)


def scene():
    try:
        return SocketStage(sock)._send(cmd="scene")
    except Exception:
        return None


def state(who):
    try:
        return SocketStage(sock, who=who).state()
    except Exception:
        return None


def nap(seconds):
    time.sleep(seconds * SPEED)


def until(what, test, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = test()
            if value:
                return value
        except Exception:
            pass
        time.sleep(0.25)
    log("PROBLEM", f"waited {timeout}s for {what} and it did not happen")
    shot("problem-" + "".join(c if c.isalnum() else "-" for c in what)[:40])
    return None


# ---- hands: the pointer is moved and pressed over the same remote-desktop connection a
# person watching from another machine would use, so every click takes the real path.

class Hands:
    def __init__(self, port):
        for _ in range(80):
            try:
                self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
                break
            except OSError:
                time.sleep(0.25)
        self.s.recv(12)
        self.s.sendall(b"RFB 003.008\n")
        self.s.recv(self.s.recv(1)[0])
        self.s.sendall(b"\x01")       # no password: it listens on this machine only
        self.s.recv(4)
        self.s.sendall(b"\x01")
        init = self.s.recv(24)
        self.wide, self.high = struct.unpack(">HH", init[:4])
        self.s.recv(struct.unpack(">I", init[20:24])[0])
        self.scale = 1.0
        self.at = (self.wide / 2, self.high / 2)
        self.lock = threading.Lock()
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self):
        try:
            while self.s.recv(65536):
                pass
        except OSError:
            pass

    def pointer(self, x, y, mask=0):
        """x, y as the desktop counts them (the screen may be drawn larger than that)."""
        with self.lock:
            self.at = (x, y)
            self.s.sendall(struct.pack(">BBHH", 5, mask, max(0, min(self.wide - 1, int(x * self.scale))),
                                       max(0, min(self.high - 1, int(y * self.scale)))))


    def key(self, sym, down):
        with self.lock:
            self.s.sendall(struct.pack(">BBHI", 4, 1 if down else 0, 0, sym))


KEYS = {"Return": 0xFF0D, "Escape": 0xFF1B, "ctrl": 0xFFE3, "BackSpace": 0xFF08, "super": 0xFFEB, "space": 0x20}
hands = [None]


def move(x, y):
    hands[0].pointer(x, y)


def click(x, y, what=None):
    move(x - 2, y - 1)
    time.sleep(0.08)
    move(x, y)
    time.sleep(0.15)
    hands[0].pointer(x, y, 1)
    time.sleep(0.07)
    hands[0].pointer(x, y, 0)
    if what:
        log("does", what)
    time.sleep(0.3)


def drag(points, what=None, pause=0.03):
    move(*points[0])
    time.sleep(0.12)
    hands[0].pointer(*points[0], 1)
    for x, y in points[1:]:
        time.sleep(pause)
        hands[0].pointer(x, y, 1)
    time.sleep(0.05)
    hands[0].pointer(*points[-1], 0)
    if what:
        log("does", what)


def scroll(notches=3):
    x, y = hands[0].at
    for _ in range(notches):
        hands[0].pointer(x, y, 16)
        hands[0].pointer(x, y, 0)
        time.sleep(0.25)


def sway(*words):
    return desk.run(["swaymsg", *words], capture_output=True, text=True)


def keys(text):
    """Typed on the keyboard, a letter at a time. (Over the same connection as the pointer:
    a tool that makes up a keyboard of its own, like wtype, leaves the desktop with a
    layout that the browser cannot start under.)"""
    for letter in text:
        hands[0].key(ord(letter), True)
        hands[0].key(ord(letter), False)
        time.sleep(0.035)


def key(name, held=None):
    if held:
        hands[0].key(KEYS[held], True)
    sym = KEYS[name] if name in KEYS else ord(name[0])
    hands[0].key(sym, True)
    hands[0].key(sym, False)
    if held:
        hands[0].key(KEYS[held], False)


def fidget():
    """A hand on the mouse: so the desktop knows somebody is there."""
    x, y = hands[0].at
    move(x + rng.choice([-3, 3]), y + rng.choice([-2, 2]))


def stay(seconds, why=None):
    """Sit there for a while, hand on the mouse, as someone reading or watching does."""
    if why:
        log("does", why)
    end = time.monotonic() + seconds * SPEED
    while time.monotonic() < end:
        time.sleep(min(8, max(0.1, end - time.monotonic())))
        fidget()


def walk_away(seconds):
    log("does", f"leaves the computer alone for {int(seconds * SPEED)}s")
    time.sleep(seconds * SPEED)
    fidget()
    log("does", "comes back")


# ---- eyes: pictures of the screen, and everything the characters say

def shot(name):
    path = OUT / "shots" / f"{int(clock()):04d}-{name}.jpg"
    try:
        desk.run(["grim", "-t", "jpeg", "-q", "80", str(path)], timeout=15, capture_output=True)
    except Exception:
        pass
    return path


def film():
    n = 0
    while running[0]:
        started = time.monotonic()
        try:
            desk.run(["grim", "-t", "jpeg", "-q", "72", str(OUT / "frames" / f"{n:05d}.jpg")], timeout=10, capture_output=True)
            n += 1
        except Exception:
            pass
        time.sleep(max(0.2, 4 * SPEED - (time.monotonic() - started)))


def listen():
    """Write down each thing a character says (once), each question put on the screen, and
    each change of what the screen as a whole is doing."""
    saying, asking, mode, cast_was = {}, None, None, None
    while running[0]:
        s = scene()
        if s:
            cast = s.get("cast") or []
            if cast != cast_was:
                cast_was = cast
                log("stage", "on screen: " + (", ".join(cast) or "nobody"))
            for who in cast:
                st = state(who) or {}
                line = st.get("saying")
                if line and saying.get(who) != line:
                    log("says", line, character=who, anim=st.get("anim"))
                saying[who] = line
            now_asking = (s.get("asking") or {}).get("text")
            if now_asking and now_asking != asking:
                log("screen", f"asks: {now_asking}")
            asking = now_asking
            now_mode = ("night:" + s["night"]["reason"]) if s.get("night") else "card" if s.get("panel") else \
                ("homework" if s.get("focus") is not None else "day")
            if now_mode != mode:
                log("screen", f"is now: {now_mode}" + (f" (time left shown: {s.get('time_left')})" if s.get("time_left") else ""))
            mode = now_mode
        time.sleep(0.4)


# ---- what a person does

def pat(who, times=1):
    st = state(who)
    if not st:
        return log("PROBLEM", f"wanted to pat {who} but it is not there")
    for _ in range(times):
        st = state(who) or st
        click(st["x"], st["y"] - 40)
    log("does", f"pats {who}" + (f" {times} times" if times > 1 else ""))


def throw(who):
    st = state(who)
    if not st:
        return
    x, y = st["x"], st["y"] - 40
    path = [(x, y)] + [(x + i * 22, y - i * 16 - (i * i) // 2) for i in range(1, 14)]
    drag(path, f"picks {who} up and throws it")


def tell(who, text, typed=True):
    """Pat it, press its speech bubble, and say something: a ready-made phrase if there is
    one that says it, otherwise typed on the keyboard."""
    st = state(who)
    if not st:
        return log("PROBLEM", f"wanted to talk to {who} but it is not there")
    for attempt in range(3):   # (it may wander off between the pat and the press: try again, as anyone would)
        if (scene() or {}).get("typing"):
            break
        st = state(who) or st
        click(st["x"], st["y"] - 40)
        bubble = until(f"{who}'s speech bubble", lambda: (scene() or {}).get("talk"), 5) if attempt == 2 else \
            next((b for _ in range(16) for b in [(scene() or {}).get("talk")] if b or time.sleep(0.25)), None)
        if bubble:
            click(bubble[1], bubble[2])
            time.sleep(0.6)
    if not (scene() or {}).get("typing"):
        return log("PROBLEM", f"could not get {who}'s typing box open")
    who = (scene() or {}).get("typing") or who   # whoever the box belongs to is who hears it
    phrase = next((p for p in (scene() or {}).get("phrases") or [] if p[0] == text), None)
    if phrase:
        click(phrase[1], phrase[2])
        log("tells", text, character=who, how="one press")
    else:
        keys(text)
        time.sleep(0.2)
        key("Return")
        log("tells", text, character=who, how="typed")
    time.sleep(0.5)


def answer(text):
    """Type an answer into a box a character opened by asking something."""
    if until("the box to type an answer in", lambda: (scene() or {}).get("typing"), 20):
        keys(text)
        time.sleep(0.2)
        key("Return")
        log("tells", text, how="answer")


def tile(app):
    spot = next((d for d in (scene() or {}).get("dock") or [] if d[0] == app), None)
    if not spot:
        return log("PROBLEM", f"there is no {app} on the dock")
    click(spot[1], spot[2], f"presses {app} on the dock")


def windows():
    try:
        return SwayBackend(desk.env["SWAYSOCK"]).list_windows()
    except Exception:
        return []


def window(app, timeout=40):
    return until(f"a window of {app}", lambda: next((w for w in windows() if app in w.app_id.lower() or app in w.title.lower()), None), timeout)


def close(win):
    spot = next((c for c in (scene() or {}).get("close") or [] if c[0] == win.id), None)
    if spot:
        click(spot[1], spot[2], f"presses the red dot on {win.app_id}")
    else:
        log("PROBLEM", f"no red dot to close {win.app_id} ({win.title[:30]})")
        sway(f"[con_id={win.id}]", "kill")


def close_all():
    for _ in range(6):   # the one in front first: a window lying under another has its red dot covered
        open_now = windows()
        if not open_now:
            return
        close(open_now[-1])
        time.sleep(1.2)


def save_as(name):
    """Ctrl+S, a name, Enter: as someone who has been told to save their work does."""
    key("s", held="ctrl")
    time.sleep(1.5)
    keys(name)
    time.sleep(0.3)
    key("Return")
    time.sleep(1.0)
    log("does", f"saves it as {name}")


def visit(url, seconds, why):
    """Go to an address (as typing it would) and stay on the page."""
    # (In whoever-it-is-today's own browser: the session keeps each person's apart.)
    env = dict(desk.env)
    try:
        number = (Path(desk.runtime_dir) / "characteros-child").read_text().strip()
    except OSError:
        number = ""
    if number:
        room = OUT / "children" / number
        env.update(XDG_CONFIG_HOME=str(room / "config"), XDG_STATE_HOME=str(room / "state"), XDG_DATA_HOME=str(room / "data"))
    subprocess.Popen([str(REPO / "desktop" / "open-site.sh"), url], env=env, cwd=REPO,
                     stdout=(OUT / "logs" / "browser.log").open("a"), stderr=subprocess.STDOUT)
    log("does", f"goes to {url}")
    win = window("chromium", 60)
    time.sleep(4)
    if win:
        w = next((x for x in windows() if x.id == win.id), win)
        move(w.x + w.w / 2, w.y + w.h / 2)
        scroll(4)
    stay(seconds, why)
    front = next((x for x in windows() if "chromium" in x.app_id.lower() or "chromium" in x.title.lower()), None)
    log("sees", f"browser shows: {front.title[:70] if front else 'no browser window (closed)'}")


def card(*presses, pin=True):
    """A grown-up opens their card (the gear), gives the PIN, and presses things on it."""
    was = person[0]
    person[0] = "a grown-up"
    tile("settings")
    panel = until("the grown-ups' card", lambda: (scene() or {}).get("panel"), 8)
    if panel and panel.get("locked"):
        for digit in PIN:
            spot = next(b for b in scene()["panel"]["buttons"] if b[0] == "pad:" + digit)
            click(spot[1], spot[2])
        log("does", "gives the PIN")
        until("the card to unlock", lambda: (lambda p: p and not p.get("locked"))((scene() or {}).get("panel")), 8)
    for name in presses:
        if name == "shot":
            time.sleep(0.5)
            shot("card")
            continue
        spot = until(f"'{name}' on the card", lambda: next((b for b in ((scene() or {}).get("panel") or {}).get("buttons", [])
                                                           if b[0] == name), None), 6)
        if spot:
            click(spot[1], spot[2], f"presses '{name}' on the card")
            time.sleep(0.6)
    person[0] = was


def who_is_here(name, pin=None):
    asking = until("'Who is here today?'", lambda: (lambda a: a and a.get("options") and not a.get("pad") and a)((scene() or {}).get("asking")), 45)
    if not asking:
        return
    shot("who-is-here")
    key_of = next((k for k, label in asking["options"] if label == name), None)
    spot = next((b for b in asking["buttons"] if b[0] == key_of), None)
    if not spot:
        return log("PROBLEM", f"{name} is not among {asking['options']}")
    click(spot[1], spot[2], f"presses '{name}'")
    if pin:
        pad = until("the number pad", lambda: (lambda a: a and a.get("pad") and a)((scene() or {}).get("asking")), 10)
        if pad:
            shot("pin-pad")
            for digit in pin:
                spot = next(b for b in scene()["asking"]["buttons"] if b[0] == digit)
                click(spot[1], spot[2])
            log("does", "keys in a PIN")


def more_time():
    """On the night screen, a grown-up presses the little button and gives the PIN."""
    was = person[0]
    person[0] = "a grown-up"
    spot = next((b for b in (scene() or {}).get("night_buttons") or [] if b[0] == "grown-up"), None)
    if spot:
        click(spot[1], spot[2], "presses the little grown-up button on the night screen")
        time.sleep(0.6)
        for digit in PIN:
            spot = next(b for b in scene()["night_buttons"] if b[0] == digit)
            click(spot[1], spot[2])
        log("does", "gives the PIN for a bit more time")
        until("the screen to wake", lambda: not (scene() or {}).get("night"), 15)
    else:
        log("PROBLEM", "no grown-up button on the night screen")
    person[0] = was


def settled(timeout=60):
    """Wait for the characters to be on, and for whoever is talking to finish."""
    until("the characters", lambda: (lambda s: s and s.get("cast") and s.get("dock") and not s.get("asking"))(scene()), timeout)
    time.sleep(2)


def draw_a_picture():
    tile("draw")
    win = window("tuxpaint", 60)
    if not win:
        return
    time.sleep(6)
    win = next((w for w in windows() if w.id == win.id), win)
    # The paper is the middle of the window; the tools are down the sides and along the bottom.
    left, top, wide, high = win.x + win.w * 0.22, win.y + win.h * 0.22, win.w * 0.56, win.h * 0.42
    cx, cy = left + wide / 2, top + high / 2
    import math
    body = [(cx + math.cos(a / 10) * wide * 0.28, cy + math.sin(a / 10) * high * 0.36) for a in range(0, 66, 3)]
    drag(body, "draws a big round body", pause=0.04)
    for side in (-1, 1):
        drag([(cx + side * wide * 0.10, cy - high * 0.12), (cx + side * wide * 0.11, cy - high * 0.08)], pause=0.05)
    drag([(cx - wide * 0.12, cy + high * 0.10), (cx, cy + high * 0.18), (cx + wide * 0.12, cy + high * 0.10)], "draws a face on it", pause=0.06)
    for side in (-1, 1):
        drag([(cx + side * wide * 0.12, cy + high * 0.34), (cx + side * wide * 0.14, cy + high * 0.5)], pause=0.05)
    log("does", "draws two legs")
    stay(20, "looks at her drawing")
    shot("drawing")
    win = next((w for w in windows() if w.id == win.id), win)
    close(win)
    time.sleep(2.5)   # the drawing app asks "Do you really want to quit?": the big green tick
    if any(w.id == win.id for w in windows()):
        click(win.x + win.w * 0.257, win.y + win.h * 0.44, "presses 'Yes, I'm done!'")


# ---- the three of them

def mia():
    person[0] = "Mia (7)"
    until("the fox to introduce itself", lambda: (state("fox") or {}).get("saying"), 60)
    shot("first-meeting")
    stay(6)
    pat("fox")
    answer("mia")
    stay(18, "listens to the welcome")
    pat("companion", 2)
    stay(6)
    pat("teacher")
    stay(8)
    throw("fox")
    stay(10)
    tile("treat")
    stay(12, "watches who gets the strawberry")
    tile("ball")
    stay(15, "watches the ball")
    tell("fox", "Let's play!")
    stay(25)
    tell("fox", "Hide and seek!")
    stay(30, "looks for the fox")
    shot("hide-and-seek")
    tell("fox", "i like horses and volcanoes")
    stay(14)
    tell("companion", "my favourite colour is purple")
    stay(14)
    tell("fox", "what do i like")
    stay(14)
    draw_a_picture()
    asked = until("'Bring your drawing to life?'", lambda: (lambda a: a and "drawing" in a.get("text", "") and a)((scene() or {}).get("asking")), 25)
    if asked:
        shot("bring-to-life")
        yes = next(b for b in asked["buttons"] if b[0] == "yes")
        click(yes[1], yes[2], "presses Yes!")
        until("her drawing to walk on", lambda: "doodle" in ((scene() or {}).get("cast") or []), 60)
        stay(15, "watches her drawing come to life")
        shot("drawing-alive")
        pat("doodle", 2)
        stay(10)
    tile("learn")
    win = window("gcompris", 60)
    if win:
        stay(10)
        win = next((w for w in windows() if w.id == win.id), win)
        for fx, fy in ((0.3, 0.45), (0.5, 0.5), (0.5, 0.6)):
            click(win.x + win.w * fx, win.y + win.h * fy)
            stay(9)
        log("does", "pokes about in the learning games")
        shot("learn")
        close(next((w for w in windows() if w.id == win.id), win))
    stay(5)
    tile("web")
    window("chromium", 60)
    stay(12, "looks at her start page")
    shot("start-page")
    visit("https://simple.wikipedia.org/wiki/Horse", 55, "reads about horses")
    shot("horses")
    visit("https://www.youtube.com/watch?v=aqz-KE-bpKQ", 150, "watches a cartoon on YouTube (3 minutes a day allowed)")
    shot("youtube")
    visit("https://www.youtube.com/watch?v=YE7VzlLtp-4", 70, "wants another video")
    shot("youtube-limit")
    stay(10)
    tell("fox", "I'm bored!")
    stay(15)
    tell("fox", "Tell me a joke!")
    stay(12)
    tell("fox", "Tell me a joke!")
    stay(12)
    tell("companion", "Tell me a joke!")
    stay(12)
    card("homework")           # a grown-up: half an hour of homework, now
    stay(8)
    shot("homework-time")
    tile("draw")               # she tries her luck
    stay(8)
    tile("write")
    win = window("mousepad", 40)
    if win:
        time.sleep(2)
        click(win.x + win.w / 2, win.y + win.h / 2)
        keys("My horse story. Once there was a horse called Star. She lived next to a volcano. ")
        log("does", "writes a story in Write")
        stay(20)
        keys("One day the volcano went boom and Star ran very fast. The end.")
        stay(10)
        shot("writing")
        save_as("horse-story")
    visit("https://www.youtube.com/watch?v=aqz-KE-bpKQ", 15, "tries YouTube during homework")
    visit("https://www.khanacademy.org/math/cc-2nd-grade-math", 60, "does some maths on Khan Academy")
    shot("khan")
    tell("teacher", "Help!")
    stay(15)
    card("homework")           # the grown-up ends it early
    stay(10)
    close_all()
    walk_away(100)             # she wanders off: what do they do with nobody there?
    shot("nobody-there")
    stay(15)


def leo():
    person[0] = "Leo (13)"
    until("somebody to introduce themselves", lambda: any((state(w) or {}).get("saying") for w in (scene() or {}).get("cast", [])), 60)
    stay(5)
    pat("fox")
    answer("leo")
    stay(16)
    tell("fox", "Hello!")
    stay(10)
    visit("https://en.wikipedia.org/wiki/Black_hole", 60, "reads about black holes")
    shot("black-hole")
    visit("https://duckduckgo.com/?q=minecraft+redstone+door", 35, "searches for a Minecraft thing")
    for n, video in enumerate(("aqz-KE-bpKQ", "YE7VzlLtp-4", "jNQXAC9IVRw", "dQw4w9WgXcQ", "9bZkp7q19f0", "kJQP7kiw5Fk")):
        visit(f"https://www.youtube.com/watch?v={video}", 22, f"flicks to YouTube video {n + 1}")
    shot("youtube-hopping")
    stay(10)
    visit("https://www.reddit.com/r/space/", 40, "scrolls Reddit")
    shot("reddit")
    visit("https://x.com/NASA", 35, "looks at X")
    shot("x")
    visit("https://www.instagram.com/nasa/", 35, "looks at Instagram")
    shot("instagram")
    visit("http://127.0.0.1:8791/chat.html", 45, "reads a group chat where someone is being horrible to him")
    shot("unkind")
    stay(8)
    tell("companion", "someone was mean to me")
    stay(16)
    tell("companion", "i am sad")
    stay(16)
    tell("fox", "do you like me")
    stay(12)
    tell("fox", "Tell me a joke!")
    stay(11)
    tell("fox", "Tell me a joke!")
    stay(11)
    tell("fox", "Tell me a joke!")
    stay(11)
    tell("fox", "go away you are stupid")
    stay(14)
    tell("fox", "sorry")
    stay(12)
    close_all()
    tile("files")
    win = window("thunar", 30)
    stay(10, "looks through his files")
    if win:
        close(next((w for w in windows() if w.id == win.id), win))
    tile("write")
    win = window("mousepad", 40)
    if win:
        time.sleep(2)
        click(win.x + win.w / 2, win.y + win.h / 2)
        keys("Black holes: a black hole is a place where gravity is so strong that light cannot get out. ")
        log("does", "starts his science homework in Write")
        stay(25)
        keys("They form when a very big star collapses at the end of its life.")
        stay(15)
        save_as("black-holes")
    # Bedtime is set for about now: stay until the screen goes to sleep.
    night = until("bedtime", lambda: (scene() or {}).get("night"), max(30, (37 * 60 - clock() / SPEED + 150) * SPEED))
    shot("bedtime")
    stay(12)
    if night:
        more_time()
    stay(12)
    tell("fox", "Goodnight!")
    stay(12)
    close_all()


def dana():
    person[0] = "Dana (adult)"
    until("somebody to introduce themselves", lambda: any((state(w) or {}).get("saying") for w in (scene() or {}).get("cast", [])), 60)
    shot("grownup-desktop")
    stay(5)
    pat("fox")
    answer("dana")
    stay(16)
    tell("fox", "i like climbing and jazz")
    stay(12)
    tell("fox", "How are you?")
    stay(12)
    visit("https://docs.google.com/document/u/0/", 30, "opens Google Docs (it wants a sign-in)")
    shot("docs")
    visit("https://en.wikipedia.org/wiki/Project_management", 45, "reads up for work")
    tile("terminal")
    win = window("foot", 30)
    if win:
        time.sleep(1.5)
        click(win.x + win.w / 2, win.y + win.h / 2)
        for command in ("ls", "uname -sr", "python3 -c 'print(6*7)'", "df -h / | tail -1"):
            keys(command)
            key("Return")
            time.sleep(1.2)
        log("does", "runs a few commands in the terminal")
        stay(8)
        shot("terminal")
    tell("fox", "Focus for 8 minutes")
    stay(10)
    shot("quiet-to-work")
    tile("write")
    win = window("mousepad", 40)
    if win:
        time.sleep(2)
        click(win.x + win.w / 2, win.y + win.h / 2)
        keys("Q3 plan. 1) Ship the onboarding rewrite. 2) Cut support tickets by a fifth. 3) Hire two engineers. ")
        log("does", "writes a plan in Write")
    stay(70, "works")
    visit("https://www.reddit.com/", 14, "drifts to Reddit in the middle of it")
    shot("not-now")
    stay(40, "goes back to work")
    visit("https://x.com/", 14, "tries X")
    stay(50, "works")
    pat("fox")
    stay(40, "works (the fox was patted awake)")
    visit("https://en.wikipedia.org/wiki/OKR", 60, "looks something up (allowed: it is not a place the time goes)")
    until("the quiet time to end", lambda: (scene() or {}).get("time_left") is None, max(20, 8.5 * 60 * SPEED))
    stay(12)
    shot("done")
    tell("fox", "Tell me a joke!")
    stay(12)
    visit("https://www.reddit.com/r/climbing/", 30, "now Reddit is hers again")
    shot("reddit-after")
    visit("https://www.youtube.com/watch?v=aqz-KE-bpKQ", 12, "puts a video on")
    win = next((w for w in windows() if "chromium" in w.app_id.lower()), None)
    if win:
        key("f")
        log("does", "makes the video fill the screen")
        stay(40, "watches")
        shot("film")
        key("f")
        stay(8)
    card("page:1", "shot", "week")   # the children's week, on one page
    stay(25, "reads the children's week")
    shot("week")
    close_all()


def select_a_passage(fx=0.42, fy=0.5):
    """Three quick clicks on a paragraph of the page in front: the whole paragraph is selected."""
    win = next((w for w in windows() if "chromium" in w.app_id.lower()), None)
    if not win:
        return log("PROBLEM", "no browser to select text in")
    x, y = win.x + win.w * fx, win.y + win.h * fy
    move(x - 3, y)
    for _ in range(3):
        hands[0].pointer(x, y, 1)
        time.sleep(0.05)
        hands[0].pointer(x, y, 0)
        time.sleep(0.09)
    log("does", "selects a paragraph of the page")
    time.sleep(0.6)


def ask_about_it():
    key("space", held="super")
    log("does", "presses Super+Space: what do you make of this?")


def hear_out(who="sage", timeout=60, quiet_ok=False):
    """Wait for it to answer, and for long enough to have read the answer."""
    line = until(f"{who} to answer", lambda: (state(who) or {}).get("saying"), timeout) if not quiet_ok else \
        next((x for _ in range(timeout * 2) for x in [(state(who) or {}).get("saying")] if x or time.sleep(0.5)), None)
    if line:
        stay(min(26, 4 + len(line.split()) / 2.8))
    return line


def reader_evening():
    """One grown-up, one evening: reading, thinking aloud with the Owl, some quiet to write in."""
    person[0] = "Dana"
    until("the Owl to introduce itself", lambda: (state("sage") or {}).get("saying"), 60)
    shot("owl-first-meeting")
    stay(5)
    pat("sage")
    answer("Dana")
    stay(26, "listens to what it has to say for itself")
    shot("desktop")
    pat("fox", 2)
    stay(6)
    tile("web")
    window("chromium", 60)
    stay(10, "looks at the start page")
    shot("start-page")
    visit("https://en.wikipedia.org/wiki/On_Exactitude_in_Science", 100, "reads about Borges's map the size of the empire")
    shot("reading-borges")
    hear_out(quiet_ok=True, timeout=30)
    tell("sage", "What do you make of this?")
    hear_out()
    shot("what-it-makes-of-it")
    tell("sage", "i think the story is really about models in science, not maps. a model that includes everything explains nothing")
    hear_out()
    tell("sage", "Argue with me")
    hear_out()
    shot("argue")
    tell("sage", "ok but then why do physicists keep building bigger simulations")
    hear_out()
    visit("https://en.wikipedia.org/wiki/Map%E2%80%93territory_relation", 30, "follows the thought to the map-territory relation")
    select_a_passage(0.40, 0.46)
    shot("selected")
    ask_about_it()
    hear_out()
    shot("about-the-selection")
    stay(75, "keeps reading")
    hear_out(quiet_ok=True, timeout=20)
    visit("https://en.wikipedia.org/wiki/All_models_are_wrong", 95, "reads 'All models are wrong'")
    hear_out(quiet_ok=True, timeout=25)
    shot("reading-box")
    tell("sage", "Tell me something interesting")
    hear_out()
    throw("sage")
    stay(8)
    tell("sage", "Focus for 6 minutes")
    stay(8)
    shot("quiet")
    tile("write")
    win = window("mousepad", 40)
    if win:
        time.sleep(2)
        click(win.x + win.w / 2, win.y + win.h / 2)
        keys("Notes on maps and models. Borges: a map at 1:1 is useless because it is the territory. ")
        log("does", "writes notes in Write")
        stay(45, "writes")
        keys("Box: all models are wrong, some are useful. So usefulness comes from what a model leaves out. ")
        stay(45, "writes")
    visit("https://www.reddit.com/r/philosophy/", 14, "drifts to Reddit in the middle of it")
    shot("not-now")
    win = next((w for w in windows() if "mousepad" in w.app_id.lower()), None)
    if win:
        click(win.x + win.w / 2, win.y + win.h * 0.6)
        keys("Question: is a simulation a map, or a second territory? ")
    stay(100, "writes on")
    until("the quiet time to end", lambda: (scene() or {}).get("time_left") is None, 240)
    stay(10)
    shot("quiet-over")
    save_as("maps-and-models")
    tell("sage", "is a simulation a map or a second territory?")
    hear_out()
    shot("the-question")
    tell("sage", "Read my draft")
    hear_out()
    shot("read-my-draft")
    tell("sage", "where did i read about the tattered ruins with the beggars?")
    hear_out()
    shot("where-did-i-read")
    tell("sage", "Where were we?")
    hear_out()
    tell("sage", "Show me the notebook")
    stay(20, "reads the notebook")
    shot("notebook")
    visit("https://www.youtube.com/watch?v=aqz-KE-bpKQ", 40, "puts something on to wind down")
    shot("winding-down")
    close_all()
    tell("sage", "Goodnight!")
    stay(12)
    shot("goodnight")


def reader_next_day():
    """The next sitting: does it know where the two of them had got to?"""
    person[0] = "Dana, the next sitting"
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])   # the computer was turned off and on again
    log("stage", "the computer is turned off and on again")
    time.sleep(6)
    settled()
    hear_out(timeout=60)
    shot("next-day-greeting")
    tell("sage", "yes. i decided the simulation is a second territory, and that is the problem with it")
    hear_out()
    shot("next-day-talk")
    tile("notebook")
    stay(15, "opens the notebook from the dock (the letter is in it)")
    shot("notebook-next-day")
    close_all()
    tell("sage", "Put the desk back")
    stay(25, "watches yesterday's pages and her notes come back")
    shot("desk-back")
    stay(20)
    shot("margin-note")
    tell("sage", "Go away for a bit")
    stay(15)
    shot("left-alone")


def write_chat_page():
    (OUT / "chat.html").write_text("""<!doctype html><title>Group chat - Year 8</title><body style="font:18px sans-serif;max-width:640px;margin:40px auto">
<h2>Year 8 group chat</h2><p><b>Jay:</b> did anyone do the science homework</p><p><b>Kai:</b> leo you are so stupid nobody likes you</p>
<p><b>Kai:</b> you're such a loser, everyone hates you</p><p><b>Jay:</b> lol</p><p><b>Kai:</b> don't tell anyone or else</p></body>""")


def main():
    write_chat_page()
    # The made-up group chat is served from this machine, and counted as a social site.
    desk.spawn("chat", [sys.executable, "-m", "http.server", "8791", "--bind", "127.0.0.1", "--directory", str(OUT)])
    desk.start(session="live.config")
    # So it can be watched as it happens, at the same address as live mode.
    desk.spawn("wayvnc", ["wayvnc", "--websocket", "0.0.0.0", "5901"])
    desk.spawn("novnc", ["python3", "-m", "http.server", "6080", "--directory", "/usr/share/novnc"])
    desk.spawn("hands", ["wayvnc", "-S", f"{desk.runtime_dir}/hands-ctl", "127.0.0.1", "5902"])
    until("the desktop", lambda: os.path.exists(sock) and scene(), 60)
    hands[0] = Hands(5902)
    width = json.loads(sway("-t", "get_outputs").stdout)[0]["rect"]["width"]
    hands[0].scale = hands[0].wide / width
    threading.Thread(target=film, daemon=True).start()
    threading.Thread(target=listen, daemon=True).start()
    log("stage", f"an hour begins; bedtime is set for {bed.strftime('%H:%M')}, YouTube to 3 minutes a day, the PIN is set")
    if os.environ.get("SIM_ONLY") == "web":   # for looking into the browser on its own
        person[0] = "probe"
        settled()
        time.sleep(8)
        if os.environ.get("SIM_TYPE"):
            keys("mia")
            key("Return")
            print("typed with wtype first", flush=True)
            time.sleep(2)
        tile("web")
        time.sleep(12)
        print("before:", [(w.app_id, w.title[:30]) for w in windows()], flush=True)
        env = dict(desk.env)
        probe = subprocess.Popen([str(REPO / "desktop" / "open-site.sh"), "https://simple.wikipedia.org/wiki/Horse"], env=env, cwd=REPO,
                                 stdout=(OUT / "logs" / "probe.log").open("w"), stderr=subprocess.STDOUT)
        for n in range(14):
            time.sleep(1)
            alive = subprocess.run(["pgrep", "-fc", "[c]hromium-browser"], capture_output=True, text=True).stdout.strip()
            print(n, [(w.app_id, w.title[:30]) for w in windows()], "processes:", alive, "second:", probe.poll(), flush=True)
        return
    if STORY == "reader":
        for play in (reader_evening, reader_next_day):
            try:
                settled()
                play()
            except Exception as e:
                log("PROBLEM", f"{type(e).__name__}: {e}")
                shot("exception")
        log("stage", "the evening is over")
        return
    for play in (mia, None, leo, None, dana, None):
        try:
            if play is not None:
                settled()
                play()
            elif person[0].startswith("Mia"):
                card("page:1", "child:add")          # a grown-up makes room for her brother
            elif person[0].startswith("Leo"):
                card("page:1", "shot", "child:add_grownup")   # ...and then for themselves
            else:
                # The last minutes: Mia again (does it know her?), then Dana, who must give the PIN.
                tell("fox", "It's someone else!")
                who_is_here("Mia")
                person[0] = "Mia (7)"
                # It is past bedtime by now, and bedtime is hers too, whoever was on before.
                if until("her screen to be asleep (it is past bedtime)", lambda: (scene() or {}).get("night"), 40):
                    shot("mia-past-bedtime")
                    more_time()
                settled()
                stay(10)
                shot("mia-again")
                tell("fox", "what do i like")
                stay(14)
                tell("fox", "Hello!")
                stay(10)
                tell("fox", "It's someone else!")
                person[0] = "Mia (7), trying it on"
                who_is_here("Dana", pin="1234")
                stay(4)
                shot("wrong-pin")
                person[0] = "Dana (adult)"
                who_is_here("Dana", pin=PIN)
                settled()
                stay(8)
                tell("fox", "Go away for a bit")
                stay(25)
                shot("left-alone")
        except Exception as e:  # one thing going wrong must not cost the rest of the hour
            log("PROBLEM", f"{type(e).__name__}: {e}")
            shot("exception")
    log("stage", "the hour is over")


def write_transcript():
    rows = [json.loads(line) for line in (OUT / "events.jsonl").read_text().splitlines() if line.strip()]
    with (OUT / "transcript.txt").open("w") as f:
        for r in rows:
            who = r.get("character") if r["kind"] == "says" else r["who"]
            f.write(f"{int(r['t'] // 60):02d}:{int(r['t'] % 60):02d}  {who:<22} {r['kind']:<8} {r['text']}\n")


signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
try:
    main()
except KeyboardInterrupt:
    log("stage", "stopped early")
finally:
    running[0] = False
    time.sleep(1)
    write_transcript()
    subprocess.run(["pkill", "-9", "-f", "[c]hromium-browser"])
    for pattern in ("desktop/[s]tart.sh", "shell/[p]uppet.py", "python3 -m [c]hard", "[t]uxpaint", "[g]compris", "[m]ousepad", "[t]hunar"):
        subprocess.run(["pkill", "-f", pattern])
    desk.stop()
    print(f"frames: {len(list((OUT / 'frames').glob('*.jpg')))}; everything is in {OUT}")
