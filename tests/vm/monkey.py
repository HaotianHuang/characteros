#!/usr/bin/env python3
"""A soak test: the real session, five characters, and a child who presses everything.
For some minutes it pats, throws, feeds, talks, opens and closes apps, throws the ball
and makes windows fill the screen, at random. Then: nothing may have crashed, nothing may
have grown without bound, and the desktop must still answer. Runs inside the VM.

  python3 tests/vm/monkey.py [minutes, default 2] [seed]
"""
import os
import random
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from chard.backend import SwayBackend  # noqa: E402
from chard.stage import SocketStage, StageError  # noqa: E402
from vm.desktop import Desktop, wait_for  # noqa: E402

minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 2
seed = int(sys.argv[2]) if len(sys.argv) > 2 else int(time.time())
rng = random.Random(seed)
out = Path(os.environ.get("CHARACTEROS_OUT", "/tmp/characteros-out"))
desk = Desktop(out / "logs")
(out / "household.json").write_text('{"audience": "kid"}')  # a child's desktop: Draw and Learn are on the dock
desk.env["CHARACTEROS_HOUSEHOLD"] = str(out / "household.json")
desk.env.update(XDG_STATE_HOME=str(out / "state"), XDG_CONFIG_HOME=str(out / "config"),
                CHARACTEROS_SETTINGS="tests/vm/settings-scene.json", CHARACTEROS_NO_POWEROFF="1",
                CHARACTEROS_FAKE_TIME="12:00", CHARACTEROS_PICTURES=str(out / "Pictures"),
                CHARACTEROS_SCREEN_OFF="100000",  # nothing here touches a real mouse, and a dark screen cannot be photographed
                CHARACTEROS_MEMORY=str(out / "memory.db"))
(out / "config" / "characteros").mkdir(parents=True)
CAST = ["fox", "companion", "teacher", "bunny", "pup"]
(out / "config" / "characteros" / "cast").write_text("".join(f"characters/{c}\n" for c in CAST))
sock = f"{desk.runtime_dir}/characteros-stage.sock"
SAY = ["Hello!", "Let's play!", "How do I draw?", "Help!", "Goodnight!", "call me Sam", "what is that?", "where is the web"]


def pids(pattern):
    found = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split()
    return sorted(int(p) for p in found)


def rss_mb(pid):
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS"):
            return int(line.split()[1]) / 1024
    return 0.0


def cpu_seconds(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


try:
    desk.start(session=True)
    os.environ["SWAYSOCK"] = desk.env["SWAYSOCK"]
    sway = SwayBackend()
    stage = SocketStage(sock)
    scene = lambda: stage._send(cmd="scene")
    wait_for("the session", lambda: len(scene()["cast"]) == len(CAST) and scene()["dock"], timeout=40)
    time.sleep(3)
    shell, daemon = pids("shell/[p]uppet.py"), pids("python3 -m [c]hard")
    assert len(shell) == 1 and len(daemon) == 1, (shell, daemon)
    start = {"shell": rss_mb(shell[0]), "daemon": rss_mb(daemon[0])}
    cpu0 = {"shell": cpu_seconds(shell[0]), "daemon": cpu_seconds(daemon[0])}
    width, height = sway.output_size()
    counts = {}
    samples = []  # (seconds in, shell MB, daemon MB), every twenty seconds
    began = time.monotonic()
    while time.monotonic() - began < minutes * 60:
        if not samples or time.monotonic() - began - samples[-1][0] >= 20:
            now_daemon = pids("python3 -m [c]hard")
            if len(now_daemon) == 1:
                samples.append((time.monotonic() - began, rss_mb(shell[0]), rss_mb(now_daemon[0])))
        s = scene()
        if s["asking"]:  # something asked a question while it was busy elsewhere: "no", every time
            no = next(b for b in s["asking"]["buttons"] if b[0] == "no")
            stage._send(cmd="press", x=no[1], y=no[2])
            continue
        who = rng.choice(s["cast"])
        act = rng.choices(["pet", "throw", "carry", "say", "dock", "treat", "ball", "close", "fill", "power", "gear", "poke"],
                          weights=[5, 3, 2, 3, 3, 2, 3, 2, 1, 1, 1, 3])[0]
        counts[act] = counts.get(act, 0) + 1
        try:
            if act == "pet":
                stage._send(cmd="pet", who=who)
                if rng.random() < 0.3:
                    stage._send(cmd="hop", who=who)
            elif act == "throw":
                stage._send(cmd="throw", who=who, vx=rng.uniform(-2500, 2500), vy=rng.uniform(-2200, 300))
            elif act == "carry":
                stage._send(cmd="place", who=who, x=rng.uniform(40, width - 40), y=rng.uniform(120, height - 120))
            elif act == "say":
                stage._send(cmd="said", who=who, text=rng.choice(SAY))
            elif act == "dock":
                tile = rng.choice([d for d in s["dock"] if d[0] not in ("power", "settings", "treat", "ball")])
                for _ in range(rng.randint(1, 4)):
                    stage._send(cmd="press", x=tile[1], y=tile[2])
            elif act in ("treat", "ball"):
                tile = next(d for d in s["dock"] if d[0] == act)
                stage._send(cmd="press", x=tile[1], y=tile[2])
            elif act == "close" and s["close"]:
                button = rng.choice(s["close"])
                stage._send(cmd="press", x=button[1], y=button[2])
            elif act == "fill":
                windows = sway.list_windows()
                if windows:
                    victim = rng.choice(windows).id
                    sway._run(f"[con_id={victim}] fullscreen enable")
                    time.sleep(rng.uniform(1, 3))
                    sway._run(f"[con_id={victim}] fullscreen disable")
            elif act == "power":
                tile = next(d for d in s["dock"] if d[0] == "power")
                stage._send(cmd="press", x=tile[1], y=tile[2])
                time.sleep(0.5)
                asking = scene()["asking"]
                if asking:  # always "Not yet": yes would end the session
                    no = next(b for b in asking["buttons"] if b[0] == "no")
                    stage._send(cmd="press", x=no[1], y=no[2])
            elif act == "gear":
                tile = next(d for d in s["dock"] if d[0] == "settings")
                stage._send(cmd="press", x=tile[1], y=tile[2])
                time.sleep(0.8)
                panel = scene().get("panel")
                if panel:
                    # Not bedtime: set at random it is soon night, and the rest of the run is spent asleep.
                    harmless = [b for b in panel["buttons"] if b[0] in ("zone:+", "zone:-", "toggle:sound", "toggle:read_aloud")]
                    for b in rng.sample(harmless, min(2, len(harmless))):
                        stage._send(cmd="press", x=b[1], y=b[2])
                    done = next(b for b in scene()["panel"]["buttons"] if b[0] == "close")
                    stage._send(cmd="press", x=done[1], y=done[2])
            elif act == "poke":  # a click anywhere at all
                stage._send(cmd="press", x=rng.uniform(0, width), y=rng.uniform(0, height))
        except (StageError, StopIteration, KeyError, IndexError) as e:
            print(f"  ({act} was refused: {str(e)[:80]})")
        if len(sway.list_windows()) > 4:  # a parent tidying up now and then
            sway.close(sway.list_windows()[0].id)
        time.sleep(rng.uniform(0.2, 1.6))

    # Let the dust settle, then look.
    for b in (scene().get("panel") or {}).get("buttons", []):
        if b[0] == "close":
            stage._send(cmd="press", x=b[1], y=b[2])
    time.sleep(5)
    desk.screenshot(out / "after.png")
    after = scene()
    took = time.monotonic() - began
    print(f"seed {seed}: {sum(counts.values())} things done in {took:.0f}s:", dict(sorted(counts.items())))
    assert pids("shell/[p]uppet.py") == shell, "the shell crashed and was restarted"
    restarts = (out / "state" / "characteros" / "chard.log").read_text().count("Traceback")
    assert restarts == 0, f"the daemon logged {restarts} traceback(s)"
    assert sorted(after["cast"]) == sorted(CAST), after["cast"]
    daemon_now = pids("python3 -m [c]hard")
    assert len(daemon_now) == 1, daemon_now
    end = {"shell": rss_mb(shell[0]), "daemon": rss_mb(daemon_now[0])}
    # Memory steps up early (the first thought loads the AI library, the first app its
    # icons). What matters is whether it is still climbing later: compare the end with
    # how things stood two fifths of the way through.
    settled = samples[len(samples) * 2 // 5]
    for name, column, ceiling in (("shell", 1, 260), ("daemon", 2, 220)):
        print(f"  {name}: {start[name]:.0f} MB at the start, {settled[column]:.0f} MB settled, {end[name]:.0f} MB at the end |",
              " ".join(f"{sample[column]:.0f}" for sample in samples))
        assert end[name] < ceiling, f"the {name} is using {end[name]:.0f} MB"
        if minutes >= 5:  # in a short run the one-off step can come at any moment; a long one shows a real climb
            assert end[name] < settled[column] * 1.25 + 12, \
                f"the {name} kept growing: {settled[column]:.0f} MB, then {end[name]:.0f} MB"
    if daemon_now == daemon:
        used = {"shell": cpu_seconds(shell[0]) - cpu0["shell"], "daemon": cpu_seconds(daemon[0]) - cpu0["daemon"]}
        print(f"  processor: shell {100 * used['shell'] / took:.0f}%, daemon {100 * used['daemon'] / took:.0f}% of one core")
    else:
        print("  (the daemon restarted itself after a settings change, as it is meant to)")
    for who in CAST:
        state = SocketStage(sock, who=who).state()
        assert -200 <= state["x"] <= width + 200 and -200 <= state["y"] <= height + 50, (who, state)
    print("PASS: nothing crashed, nothing grew, everyone is still on the screen")
finally:
    subprocess.run(["pkill", "-f", "desktop/[s]tart.sh"])
    subprocess.run(["pkill", "-f", "shell/[p]uppet.py"])
    subprocess.run(["pkill", "-f", "python3 -m [c]hard"])
    subprocess.run(["pkill", "-9", "-f", "tuxpaint|gcompris|mousepad|[t]hunar|chromium-browser"])
    desk.stop()
