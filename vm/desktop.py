"""Starts a headless sway desktop plus the character shell. Used by tests and live mode."""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def wait_for(what, check, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.1)
    raise TimeoutError(f"timed out waiting for {what}")


class Desktop:
    def __init__(self, log_dir, key=True):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.runtime_dir = tempfile.mkdtemp(prefix="characteros-")
        os.chmod(self.runtime_dir, 0o700)
        self.env = dict(
            os.environ,
            XDG_RUNTIME_DIR=self.runtime_dir,
            WLR_BACKENDS="headless",
            WLR_LIBINPUT_NO_DEVICES="1",
            WLR_RENDERER="pixman",
            GSK_RENDERER="cairo",
            PYTHONPATH=str(REPO),
            # Each desktop keeps its own settings and state, so one test cannot colour the next.
            XDG_CONFIG_HOME=f"{self.runtime_dir}/config",
            XDG_STATE_HOME=f"{self.runtime_dir}/state",
            CHARACTEROS_REPO=str(REPO),
        )
        # Credentials for the character's brain, saved in the VM by vm/set-key.sh.
        secrets = Path.home() / ".config" / "characteros" / "env"
        if key and secrets.exists():   # (key=False: a test that must not reach the AI service at all)
            for line in secrets.read_text().splitlines():
                name, sep, value = line.partition("=")
                if sep and name.startswith(("ANTHROPIC_", "TYPESAFE_", "CHARACTEROS_BRAIN", "CHARACTEROS_FAST_MODEL")):
                    self.env[name] = value
        self.env.pop("WAYLAND_DISPLAY", None)
        self.env.pop("DISPLAY", None)
        self.procs = []

    def spawn(self, name, argv):
        log = (self.log_dir / f"{name}.log").open("w")
        proc = subprocess.Popen(argv, env=self.env, cwd=REPO, stdout=log, stderr=subprocess.STDOUT)
        self.procs.append(proc)
        return proc

    def run(self, argv, **kw):
        return subprocess.run(argv, env=self.env, cwd=REPO, **kw)

    def start(self, session=False):
        """Start the compositor. With `session`, it also starts the characters itself,
        exactly as a real login would."""
        config = (session if isinstance(session, str) else "session.config") if session else "dev.config"
        # (on ports and in folders of its own, it can run beside live mode)
        beside = self.env.get("CHARACTEROS_PORT", "7878") != "7878" and self.env.get("XDG_DATA_HOME") and self.env.get("XDG_CACHE_HOME")
        if config != "live.config" and not beside and subprocess.run(["pgrep", "-f", "vm/[l]ive.py"], capture_output=True).stdout.strip():
            # Both would want the one port the browser reports to, and the test would fail oddly.
            raise RuntimeError("live mode is running; stop it first (pkill -f vm/live.py)")
        # The Fox's own pointer, drawn by the compositor from a theme of its own (desktop/foxcursor.py).
        icons = Path.home() / ".cache" / "characteros" / "icons"
        subprocess.run([sys.executable, str(REPO / "desktop" / "foxcursor.py"), str(icons)], capture_output=True)
        self.env["XCURSOR_PATH"] = f"{icons}:{Path.home()}/.icons:/usr/share/icons:/usr/share/pixmaps"
        self.spawn("sway", ["sway", "-c", str(REPO / "desktop" / config)])
        rt = self.runtime_dir
        self.env["SWAYSOCK"] = wait_for("sway", lambda: next(iter(glob.glob(f"{rt}/sway-ipc.*.sock")), None))
        display = wait_for("wayland socket", lambda: next(
            (p for p in glob.glob(f"{rt}/wayland-*") if not p.endswith(".lock")), None))
        self.env["WAYLAND_DISPLAY"] = os.path.basename(display)
        return self

    def start_shell(self):
        self.spawn("shell", ["python3", str(REPO / "shell" / "puppet.py")])
        wait_for("character shell", lambda: os.path.exists(f"{self.runtime_dir}/characteros-stage.sock"))

    def start_browser(self, url):
        """Open a URL: starts Chromium with the extension, or adds a tab if it is running."""
        marker = Path(self.runtime_dir) / "characteros-browser-profile"
        first = not marker.exists()
        if first:
            marker.write_text(tempfile.mkdtemp(prefix="characteros-chromium-"))
        return self.spawn("chromium" if first else "chromium-tab",
                          [str(REPO / "desktop" / "open-site.sh"), url])

    def screenshot(self, path):
        # (Their screen only: a character's own room, when it has one, is a second screen far off.)
        try:
            screens = json.loads(self.run(["swaymsg", "-t", "get_outputs"], capture_output=True, text=True, timeout=5).stdout)
            first = min(screens, key=lambda o: (o["rect"]["x"], o["rect"]["y"]))["name"] if len(screens) > 1 else None
        except (ValueError, KeyError, subprocess.SubprocessError):
            first = None
        self.run(["grim", *(["-o", first] if first else []), str(path)], check=True, timeout=20)  # it waits forever on a screen that is off

    def kill_browsers(self):
        """The browsers this desktop started, told by their profiles: its throwaway one, and any
        kept in its data folder (the one opened straight through desktop/open-site.sh, the
        characters' own). Never a browser of another desktop beside it, such as live mode's while
        a test runs: a test beside live mode keeps a data folder of its own, as it must anyway
        (the same profile would hand its pages to the live browser)."""
        profiles = [f"{self.env.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share'}/characteros/"]
        marker = Path(self.runtime_dir) / "characteros-browser-profile"
        if marker.exists():
            profiles.append(marker.read_text().strip())
        for profile in profiles:
            subprocess.run(["pkill", "-9", "-f", f"[c]hromium-browser.*--user-data-dir={profile}"], capture_output=True)

    def kill_own(self):
        """Everything started inside this desktop (the session's characters, its shell, its
        compositor's children), told by the runtime folder it was given: nothing of a live
        desktop beside it, which has another."""
        mark = f"XDG_RUNTIME_DIR={self.runtime_dir}".encode()
        for pid in (int(p) for p in os.listdir("/proc") if p.isdigit() and int(p) != os.getpid()):
            try:
                if mark in open(f"/proc/{pid}/environ", "rb").read().split(b"\0"):
                    os.kill(pid, 15)
            except OSError:
                pass

    def stop(self):
        # (The browser's throwaway profile is a hundred megabytes in a temporary folder that is
        # kept in memory: left behind by every run, they fill it within a day.)
        self.kill_browsers()
        marker = Path(self.runtime_dir) / "characteros-browser-profile"
        if marker.exists():
            shutil.rmtree(marker.read_text().strip(), ignore_errors=True)
        for proc in reversed(self.procs):
            proc.terminate()
        if self.env.get("CHARACTEROS_PORT", "7878") != "7878":
            self.kill_own()   # (beside live mode, the blanket pkills of the older tests are not for it)
        for proc in self.procs:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        shutil.rmtree(self.runtime_dir, ignore_errors=True)
