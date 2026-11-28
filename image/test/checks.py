#!/usr/bin/env python3
"""Run by the boot beacon, as the desktop's own user, once the desktop is up: uses the
installed system the way a person would and says what happened, one line each. This is
how the real image is tested (the same script runs on the x86-64 build under emulation).

  characteros-checks.py companion   the computer as it first starts: a grown-up's, with the Owl
  characteros-checks.py family      after it has been set up for a child (the beacon does that)
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("CHARACTEROS_REPO", "/usr/share/characteros"))  # set to try it on a development checkout
sys.path.insert(0, str(ROOT))
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage  # noqa: E402

SLOW = float(os.environ.get("CHARACTEROS_CHECK_PATIENCE", "1"))  # an emulated PC is many times slower
PHASE = sys.argv[1] if len(sys.argv) > 1 else "family"
PROCESS = {"web": "[c]hromium", "draw": "[t]uxpaint", "learn": "[g]compris", "write": "[m]ousepad", "files": "[tT]hunar",
           "terminal": "^foot", "notebook": "[c]hromium"}
sock = f"{os.environ['XDG_RUNTIME_DIR']}/characteros-stage.sock"
sway = SwayBackend()


def say(name, text):
    print(f"{name}: {text}", flush=True)


def scene():
    return SocketStage(sock)._send(cmd="scene")


def wait(check, seconds):
    until = time.monotonic() + seconds * SLOW
    while time.monotonic() < until:
        try:
            found = check()
        except Exception:
            found = None
        if found:
            return found
        time.sleep(0.5)
    return None


def press(x, y):
    return SocketStage(sock)._send(cmd="press", x=x, y=y)


def owl():
    return SocketStage(sock, who="sage")


if PHASE == "companion":
    # 0. Who lives here to begin with, and the Owl's welcome: it learns a name.
    say("who", " ".join(scene()["cast"]) + "; dock: " + " ".join(d[0] for d in scene()["dock"]))
    asked = wait(lambda: scene().get("prompt"), 8)
    owl()._send(cmd="said", text="my name is Sam")
    greeted = wait(lambda: "Sam" in (owl().state()["saying"] or ""), 40)
    say("name", ("asked for, " if asked else "told later, ") + ("and the Owl knows it" if greeted else "but NOT taken in"))
    wait(lambda: not owl().state()["saying"], 40)
else:
    # 1. The welcome asks a name; answer it as the typing box would. (If the question has
    # already come and gone, telling the fox later does the same.)
    asked = wait(lambda: scene().get("prompt"), 8)
    SocketStage(sock, who="fox")._send(cmd="said", who="fox", text="my name is Sam")
    greeted = wait(lambda: SocketStage(sock, who="fox").state()["saying"] == "Hello, Sam!", 40)
    say("name", ("asked for, " if asked else "told later, ") + ("and greeted by name" if greeted else "but NOT greeted by name"))
    wait(lambda: None, 22)  # let the tour of the dock finish

# 2. Every picture on the dock opens its app, in one window, clear of the dock.
height = sway.output_size()[1]
opened = []
on_dock = {d[0] for d in scene()["dock"]}
for app in [a for a in json.loads((ROOT / "desktop" / "dock.json").read_text()) if a["id"] in on_dock]:
    if app["id"] == "notebook":
        continue  # (it opens in the browser; looked at on its own below)
    tile = next(d for d in scene()["dock"] if d[0] == app["id"])
    started = time.monotonic()
    press(tile[1], tile[2])
    windows = wait(lambda: [w for w in sway.list_windows() if w.app_id == app["window"]], 120)
    if not windows:
        opened.append(f"{app['id']}=DID NOT OPEN")
        continue
    def inside():  # the desktop tidies a window clear of the dock within a second or two of it appearing
        w = [x for x in sway.list_windows() if x.app_id == app["window"]][0]
        return w.y >= 0 and w.x >= 64 and w.y + w.h <= height - 36
    time.sleep(2 * SLOW)
    fits = bool(wait(inside, 20))
    w = [x for x in sway.list_windows() if x.app_id == app["window"]][0]
    opened.append(f"{app['id']}={w.title[:22]!r} {time.monotonic() - started:.0f}s{'' if fits else ' UNDER THE DOCK'}")
    subprocess.run(["pkill", "-9", "-f", PROCESS[app["id"]]])  # not the red dot: Tux Paint would ask first
    wait(lambda: not sway.list_windows(), 20)
say("apps-open", "; ".join(opened))

# The companion: asked about a selected passage, it answers (or says in its own words that
# the AI is not there); the page it read and what was said are in the notebook.
def companion_checks():
    # (wl-copy stays behind to hold the selection: it must not hold our output open too.)
    subprocess.Popen(["wl-copy", "--primary", "All models are wrong, but some are useful."], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    time.sleep(1)
    wait(lambda: owl().state()["anim"] in ("idle", "sit", "sleep") and not owl().state()["saying"], 60)  # its welcome is over
    line = None
    for _ in range(2):  # (once more if it was busy the first time)
        subprocess.run([sys.executable, str(ROOT / "desktop" / "poke.py"), "ask"], stdin=subprocess.DEVNULL)
        line = wait(lambda: owl().state()["saying"], 75)
        if line:
            break
    say("ask", f"asked about a selected passage, the Owl said: {(line or 'NOTHING')[:90]!r}")
    wait(lambda: not owl().state()["saying"], 60)
    owl()._send(cmd="said", text="Focus for 5 minutes")
    quiet = wait(lambda: scene()["time_left"] == 5, 20)
    owl()._send(cmd="said", text="I'm done")
    over = wait(lambda: scene()["time_left"] is None, 20)
    say("quiet", f"quiet to work in {'started' if quiet else 'DID NOT START'} and {'ended when told' if over else 'DID NOT END'}")
    owl()._send(cmd="said", text="Show me the notebook")
    shown = wait(lambda: [w for w in sway.list_windows() if w.title.startswith("Notebook")], 90)
    say("notebook", "opened as a page" if shown else "DID NOT OPEN")
    subprocess.run(["pkill", "-9", "-f", "[c]hromium"])
    wait(lambda: not sway.list_windows(), 20)


if PHASE == "companion":
    try:
        companion_checks()
    except Exception as e:
        say("companion", f"FAILED: {e!r}"[:200])
    # The websites people use, in this system's own browser, through its family filter.
    web = subprocess.run([sys.executable, "/usr/libexec/characteros-web/websites.py", "--windowed", str(ROOT / "desktop" / "open-site.sh"),
                          "https://www.youtube.com/", "https://www.khanacademy.org/", "https://docs.google.com/document/u/0/",
                          "https://www.instagram.com/", "https://x.com/", "https://www.netflix.com/"],
                         capture_output=True, text=True).stdout.strip().splitlines() if Path("/usr/libexec/characteros-web").exists() else []
    subprocess.run(["pkill", "-9", "-f", "[c]hromium"])
    for line in web or ["not checked here"]:  # a line each: the serial console cuts long ones short
        say("web", line.replace("site ", ""))


else:
    # 3. A drawing comes to life: a picture Tux Paint really saved, then "Wake my drawing!".
    pictures = Path.home() / "Pictures" / "saved"
    pictures.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "tests" / "unit" / "fixtures" / "tuxpaint-saved.png", pictures / "from-the-test.png")
    SocketStage(sock, who="fox")._send(cmd="said", who="fox", text="Wake my drawing!")
    asking = wait(lambda: scene().get("asking"), 15)
    if asking:
        yes = next(b for b in asking["buttons"] if b[0] == "yes")
        press(yes[1], yes[2])
        alive = wait(lambda: "doodle" in scene()["cast"], 60)
        words = wait(lambda: SocketStage(sock, who="doodle").state()["saying"], 30) if alive else None
        say("drawing", f"came to life and said {words!r}" if alive else "was asked about, but did not appear")
    else:
        say("drawing", "the question never came")

    # 4. A game, a ball, and how much the two programs are using afterwards.
    SocketStage(sock, who="fox")._send(cmd="said", who="fox", text="Hide and seek!")
    hid = wait(lambda: SocketStage(sock, who="fox").state()["anim"] == "hide", 30)
    SocketStage(sock, who="fox")._send(cmd="pet")
    found = wait(lambda: SocketStage(sock, who="fox").state()["saying"] == "You found me!", 15) if hid else None
    ball = next(d for d in scene()["dock"] if d[0] == "ball")
    press(ball[1], ball[2])
    knocked = wait(lambda: scene()["balls"] and scene()["balls"][0][3] >= 1, 40)
    say("play", f"hide and seek {'found' if found else 'FAILED'}; ball {'knocked back' if knocked else 'ignored'}")




# 6. Brothers and sisters: a grown-up adds a second child from their card; she is met as new;
# "It's someone else!" asks who is here; and the first child's world is as it was.
def daemon_pid():
    return subprocess.run(["pgrep", "-f", "python3 -m [c]hard"], capture_output=True, text=True).stdout.split()


try:
    if PHASE != "family":
        raise StopIteration
    before = daemon_pid()
    gear = next(d for d in scene()["dock"] if d[0] == "settings")
    press(gear[1], gear[2])
    more = wait(lambda: next((b for b in (scene().get("panel") or {}).get("buttons", []) if b[0] == "page:1"), None), 10)
    press(more[1], more[2])
    add = wait(lambda: next((b for b in scene()["panel"]["buttons"] if b[0] == "child:add"), None), 10)
    press(add[1], add[2])
    wait(lambda: daemon_pid() and daemon_pid() != before and scene()["cast"], 60)
    wait(lambda: scene().get("prompt"), 90) or SocketStage(sock, who="fox")._send(cmd="pet")
    wait(lambda: scene().get("prompt"), 60)
    SocketStage(sock, who="fox")._send(cmd="said", who="fox", text="Mia")
    met = wait(lambda: SocketStage(sock, who="fox").state()["saying"] == "Hello, Mia!", 40)
    wait(lambda: None, 20)
    hers = list(scene()["cast"])  # the same characters as her brother, but not his drawing
    second = daemon_pid()
    SocketStage(sock, who="fox")._send(cmd="said", who="fox", text="It's someone else!")
    asking = wait(lambda: (scene().get("asking") or {}).get("options") and scene()["asking"], 60)
    names = [o[1] for o in asking["options"]] if asking else []
    if asking:
        first = next(b for b in asking["buttons"] if b[0] == "first")
        press(first[1], first[2])
        wait(lambda: daemon_pid() and daemon_pid() != second and scene()["cast"], 60)
    # (the new daemon takes a moment to say who is on stage: wait for his drawing to be back, not just for a list)
    back = bool(wait(lambda: "doodle" in scene()["cast"], 60)) and "doodle" not in hers  # his drawing is his alone
    say("children", f"second child {'met as new and named' if met else 'NOT greeted'}; asked who is here: {names or 'NEVER'}; "
                    f"first child's world {'as it was' if back else 'NOT restored'}")
except StopIteration:
    pass
except Exception as e:  # a check that falls over says so, and the rest still report
    say("children", f"FAILED: {e!r}"[:200])


def rss(pattern):
    pid = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split()[:1]
    if not pid:
        return "not running"
    line = next(x for x in Path(f"/proc/{pid[0]}/status").read_text().splitlines() if x.startswith("VmRSS"))
    return f"{int(line.split()[1]) // 1024} MB"


say("memory", f"shell {rss('shell/[p]uppet.py')}, daemon {rss('python3 -m [c]hard')}")
say("cast", " ".join(scene()["cast"]))
