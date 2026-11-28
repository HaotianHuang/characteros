"""Silky 60 fps Wayland capture + persistent Sway i3-ipc motion driver for CharacterOS trailer v2.

Eliminates the two v1 stutter causes:
  1. Persistent binary i3-ipc Unix socket (`SwayIPC`) replaces 60/sec `swaymsg` fork+exec spawns.
  2. Native 1280x720@60Hz scale 1 + fast planar yuv420p UtVideo to /dev/shm keeps CPU pixman
     at real-time 60 fps (duration_wall / raw_duration <= 1.05, zero setpts frame stretching).
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RAW_DIR = REPO / "trailer" / "raw_v2"

IPC_MAGIC = b"i3-ipc"
IPC_RUN_COMMAND = 0


class SwayIPC:
    """Single persistent connection to SWAYSOCK for sub-millisecond 60 Hz window animation."""

    def __init__(self, sock_path: str):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(sock_path)

    def command(self, cmd: str) -> bytes:
        payload = cmd.encode("utf-8")
        self.sock.sendall(IPC_MAGIC + struct.pack("=II", len(payload), IPC_RUN_COMMAND) + payload)
        head = self._read_exact(14)
        length = struct.unpack("=II", head[6:14])[0]
        return self._read_exact(length)

    def _read_exact(self, n: int) -> bytes:
        chunks, left = [], n
        while left > 0:
            chunk = self.sock.recv(left)
            if not chunk:
                raise RuntimeError("sway ipc closed")
            chunks.append(chunk)
            left -= len(chunk)
        return b"".join(chunks)

    def drag(self, wid: int, x0: float, y0: float, x1: float, y1: float,
             duration: float, ease: bool = True):
        """Move floating window smoothly over `duration` seconds at exact 60 Hz over one socket."""
        steps = max(2, int(round(duration * 60)))
        started = time.monotonic()
        last_pos = None
        for k in range(1, steps + 1):
            u = k / steps
            if ease:
                u = u * u * (3.0 - 2.0 * u)
            x = round(x0 + (x1 - x0) * u)
            y = round(y0 + (y1 - y0) * u)
            if (x, y) != last_pos:
                self.command(f"[con_id={wid}] move position {x} {y}")
                last_pos = (x, y)
            wait = started + k / 60.0 - time.monotonic()
            if wait > 0:
                time.sleep(wait)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class Recorder:
    def __init__(self, env: dict, name: str, geometry: str | None = None,
                 fps: int = 60, out_dir: Path = RAW_DIR):
        self.env = env
        self.name = name
        self.geometry = geometry
        self.fps = fps
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.shm_path = Path(f"/dev/shm/characteros_v2_{name}.mkv")
        self.final_path = self.out_dir / f"{name}.mkv"
        self.meta_path = self.out_dir / f"{name}.meta.json"
        self.log_path = self.out_dir / f"{name}.wf.log"
        self.proc = None
        self.t0 = 0.0
        self.marks = {}

    def start(self):
        if self.shm_path.exists():
            self.shm_path.unlink()
        cmd = [
            "wf-recorder", "-y", "--no-dmabuf", "-D",
            "-r", str(self.fps),
            "-c", "utvideo",
            "-x", "yuv420p",
            "-o", "HEADLESS-1",
        ]
        if self.geometry:
            cmd += ["-g", self.geometry]
        cmd += ["-f", str(self.shm_path)]
        self._log = self.log_path.open("w")
        self.proc = subprocess.Popen(cmd, env=self.env, stdout=self._log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"wf-recorder exited ({self.proc.returncode}): {self.log_path.read_text()}")
            if self.shm_path.exists() and self.shm_path.stat().st_size > 1024:
                break
            time.sleep(0.01)
        self.t0 = time.monotonic()
        return self

    def mark(self, label: str):
        t = round(time.monotonic() - self.t0, 4)
        self.marks[label] = t
        return t

    def stop(self) -> Path:
        dur_wall = round(time.monotonic() - self.t0, 4)
        if self.proc is not None and self.proc.poll() is None:
            self.proc.send_signal(signal.SIGINT)
            try:
                self.proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        self._log.close()
        if not self.shm_path.exists() or self.shm_path.stat().st_size < 4096:
            raise RuntimeError(f"wf-recorder empty for {self.name}: {self.log_path.read_text()}")
        shutil.copy2(self.shm_path, self.final_path)
        self.shm_path.unlink(missing_ok=True)
        meta = {
            "name": self.name,
            "geometry": self.geometry,
            "fps": self.fps,
            "duration_wall": dur_wall,
            "marks": self.marks,
        }
        self.meta_path.write_text(json.dumps(meta, indent=2) + "\n")
        return self.final_path

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
