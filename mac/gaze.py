"""Where their eyes are on the Fox's desktop, from the Mac's own camera (run on the Mac).

The VM has no camera, so this runs beside it: MediaPipe finds the face in each frame of the
FaceTime camera (its irises and how the head is turned), and a small fit learned from dots the
VM draws turns that into a point on the VM's desktop, sent to the Fox at 127.0.0.1:7882 (Lima
forwards the VM's port). No picture ever leaves this script: only points, and only while it runs.

  mac/gaze.sh calibrate   look at each dot as it appears (13 of them, ~25 s), then 4 to check; says how
                          good it is, then a ring shows where it thinks you look for 15 s, and it stops
  mac/gaze.sh             send where you are looking, with the fit from the last calibration (Ctrl+C stops)
  mac/gaze.sh show        the same, with the ring on the Fox's screen, to see how good it is
  mac/gaze.sh off         stop it, wherever it was started
  mac/gaze.sh check       no camera: a made-up gaze circling the screen, to test the way in

The fit is learnt in the VM's own coordinates, through the noVNC window: move or resize that
window and calibrate again.
"""
from __future__ import annotations

import json
import math
import os
import socket
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = HERE / "models" / "face_landmarker.task"
FIT = HERE / "gaze-calibration.json"
PORT = int(os.environ.get("CHARACTEROS_PORT") or 7878) + 4

# MediaPipe's face mesh, with irises (478 points): each eye's corners, lids and iris centre.
EYES = ({"corner": (33, 133), "lids": (159, 145), "iris": 468},
        {"corner": (362, 263), "lids": (386, 374), "iris": 473})
DOTS = [(0.1, 0.1), (0.5, 0.1), (0.9, 0.1), (0.1, 0.5), (0.5, 0.5), (0.9, 0.5), (0.1, 0.9), (0.5, 0.9), (0.9, 0.9),
        (0.3, 0.3), (0.7, 0.3), (0.3, 0.7), (0.7, 0.7)]
CHECKS = [(0.25, 0.5), (0.75, 0.5), (0.5, 0.25), (0.5, 0.75)]
SETTLE, HOLD = 0.7, 1.2          # seconds: eyes reach a dot, then are read there


# ---- what a face says --------------------------------------------------------------------------

def eye_features(points, matrix=None) -> list:
    """[across, down, yaw, pitch]: where both irises sit between their eye's corners and lids
    (0..1, averaged), and how the head is turned (radians), from 478 (x, y) points and, if given,
    MediaPipe's 4x4 face transformation matrix."""
    across, down = [], []
    for eye in EYES:
        (ax, ay), (bx, by) = points[eye["corner"][0]], points[eye["corner"][1]]
        ix, iy = points[eye["iris"]]
        span = (bx - ax) ** 2 + (by - ay) ** 2
        if span <= 0:
            return []
        across.append(((ix - ax) * (bx - ax) + (iy - ay) * (by - ay)) / span)
        top, bottom = points[eye["lids"][0]][1], points[eye["lids"][1]][1]
        down.append((iy - top) / (bottom - top) if bottom != top else 0.5)
    yaw = pitch = 0.0
    if matrix is not None:
        r = matrix
        yaw = math.atan2(r[0][2], r[2][2])
        pitch = math.asin(max(-1.0, min(1.0, -r[1][2])))
    return [sum(across) / 2, sum(down) / 2, yaw, pitch]


def _terms(f) -> list:
    """The features, in a second-order polynomial (what a gaze fit needs: a curve, not a line)."""
    a, d, y, p = f
    return [1.0, a, d, y, p, a * a, d * d, a * d, a * y, d * p, y * y, p * p]


class Fit:
    """A ridge regression from eye features to a point on the desktop, one for x and one for y."""

    def __init__(self, wx=None, wy=None, mean=None, scale=None, screen=(1280, 720), report=None):
        self.wx, self.wy, self.mean, self.scale, self.screen = wx, wy, mean, scale, tuple(screen)
        self.report = report or {}   # how good it was when learnt: {"error", "checks", "seen", "at"}

    @classmethod
    def learn(cls, samples, screen, ridge=1e-3):
        """samples: [(features, (x, y))] -> a Fit. Features are standardised first."""
        import numpy as np
        feats = np.array([s[0] for s in samples], dtype=float)
        mean, scale = feats.mean(axis=0), feats.std(axis=0) + 1e-9
        rows = np.array([_terms(list((f - mean) / scale)) for f in feats])
        target = np.array([s[1] for s in samples], dtype=float)
        lhs = rows.T @ rows + ridge * len(rows) * np.eye(rows.shape[1])
        wx = np.linalg.solve(lhs, rows.T @ target[:, 0])
        wy = np.linalg.solve(lhs, rows.T @ target[:, 1])
        return cls(list(wx), list(wy), list(mean), list(scale), screen)

    def at(self, features):
        z = [(f - m) / s for f, m, s in zip(features, self.mean, self.scale)]
        t = _terms(z)
        x = sum(a * b for a, b in zip(t, self.wx))
        y = sum(a * b for a, b in zip(t, self.wy))
        w, h = self.screen
        return max(0.0, min(w - 1, x)), max(0.0, min(h - 1, y))

    def save(self, path=FIT):
        Path(path).write_text(json.dumps({"wx": self.wx, "wy": self.wy, "mean": self.mean, "scale": self.scale,
                                          "screen": list(self.screen), "at": time.time(), "report": self.report}))

    @classmethod
    def load(cls, path=FIT):
        d = json.loads(Path(path).read_text())
        return cls(d["wx"], d["wy"], d["mean"], d["scale"], d["screen"], dict(d.get("report") or {}, at=d.get("at")))


class Smooth:
    """A One Euro filter: still when the eyes rest, quick when they jump (Casiez et al., 2012)."""

    def __init__(self, min_cutoff=0.3, beta=0.003, d_cutoff=1.0):   # (desktop points; tried on 25-point noise)
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.x = self.dx = self.t = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, t, x):
        if self.t is None or t <= self.t:
            self.t, self.x, self.dx = t, list(x), [0.0] * len(x)
            return list(x)
        dt = t - self.t
        dx = [(a - b) / dt for a, b in zip(x, self.x)]
        ad = self._alpha(self.d_cutoff, dt)
        self.dx = [ad * a + (1 - ad) * b for a, b in zip(dx, self.dx)]
        out = []
        for i, value in enumerate(x):
            cutoff = self.min_cutoff + self.beta * abs(self.dx[i])
            a = self._alpha(cutoff, dt)
            out.append(a * value + (1 - a) * self.x[i])
        self.t, self.x = t, out
        return out


# ---- the camera ----------------------------------------------------------------------------------

class Camera:
    """The FaceTime camera through OpenCV, and MediaPipe's face landmarker over each frame."""

    def __init__(self, index=0):
        for name in ("matplotlib", "matplotlib.pyplot"):   # (MediaPipe's drawing helpers want it; nothing here draws)
            sys.modules.setdefault(name, types.ModuleType(name))
        import cv2
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        self.cv2, self.mp = cv2, mp
        self.cap = cv2.VideoCapture(index)
        waited = time.monotonic()
        if not self.cap.isOpened():
            print("Waiting for the camera: if macOS asks, allow it (up to 30 seconds)...", flush=True)
        while not self.cap.isOpened() and time.monotonic() - waited < 30:
            # (the first time, macOS asks whether the app this runs in may use the camera, and OpenCV
            # does not wait for the answer: asked again each second while it is answered)
            time.sleep(1)
            self.cap.release()
            self.cap = cv2.VideoCapture(index)
        if not self.cap.isOpened():
            raise OSError("no camera. macOS lets an app use it only once allowed: System Settings > Privacy & Security > "
                          "Camera, turn on the app you ran this from (Terminal, iTerm, or Claude), then run it again. "
                          "If that app is not listed, run it from Terminal instead, which asks.")
        options = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(MODEL)),
                                               running_mode=vision.RunningMode.VIDEO, num_faces=1,
                                               output_facial_transformation_matrixes=True)
        self.marker = vision.FaceLandmarker.create_from_options(options)
        self.began = time.monotonic()

    def read(self):
        """(t, features) for the next frame, or (t, None) when no face is found."""
        ok, frame = self.cap.read()
        t = time.monotonic()
        if not ok:
            return t, None
        rgb = self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        found = self.marker.detect_for_video(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb),
                                             int((t - self.began) * 1000))
        if not found.face_landmarks:
            return t, None
        points = [(p.x * w, p.y * h) for p in found.face_landmarks[0]]
        matrix = found.facial_transformation_matrixes[0].tolist() if found.facial_transformation_matrixes else None
        feats = eye_features(points, matrix)
        return t, feats or None

    def close(self):
        self.cap.release()
        self.marker.close()


# ---- to the Fox ----------------------------------------------------------------------------------

class Line:
    """The connection to the Fox's gaze port: JSON lines both ways."""

    def __init__(self, port=PORT, connect=socket.create_connection):
        self.sock = connect(("127.0.0.1", port), timeout=5)
        self.file = self.sock.makefile("r")
        hello = json.loads(self.file.readline() or "{}")
        self.screen = tuple(hello.get("screen") or (1280, 720))
        self.sock.settimeout(None)

    def send(self, **message):
        self.sock.sendall((json.dumps(message) + "\n").encode())

    def close(self):
        try:
            self.send(bye=True)
            self.sock.close()
        except OSError:
            pass


def calibrate(camera, line, dots=DOTS, checks=CHECKS, clock=time.monotonic, sleep=time.sleep):
    """Each dot drawn on the VM's desktop in turn; the eyes read while they rest on it. Returns
    (the Fit, the mean error at the check dots, in desktop points)."""
    w, h = line.screen
    samples, frames = [], [0, 0]   # (frames read while a dot was held, of them with a face)

    def gather(dot):
        x, y = dot[0] * w, dot[1] * h
        line.send(dot=[round(x), round(y)])
        began, got = clock(), []
        while clock() - began < SETTLE + HOLD:
            t, feats = camera.read()
            if t - began >= SETTLE:
                frames[0] += 1
                if feats is not None:
                    frames[1] += 1
                    got.append((feats, (x, y)))
        return got

    for dot in dots:
        samples += gather(dot)
    if len(samples) < 40:
        line.send(dot=None)
        raise RuntimeError("the face was not seen well enough: more light, face the camera, and try again")
    fit = Fit.learn(samples, line.screen)
    errors, report = [], []
    for dot in checks:
        got = gather(dot)
        if got:
            xs = [fit.at(f) for f, _ in got]
            mx, my = sum(p[0] for p in xs) / len(xs), sum(p[1] for p in xs) / len(xs)
            (tx, ty) = got[0][1]
            errors.append(math.hypot(mx - tx, my - ty))
            spread = math.sqrt(sum((p[0] - mx) ** 2 + (p[1] - my) ** 2 for p in xs) / len(xs))
            report.append({"at": [round(tx), round(ty)], "off": round(errors[-1]), "dx": round(mx - tx), "dy": round(my - ty),
                           "wobble": round(spread)})
    line.send(dot=None)
    error = sum(errors) / len(errors) if errors else float("nan")
    fit.report = {"error": round(error) if errors else None, "checks": report,
                  "seen": round(frames[1] / frames[0], 2) if frames[0] else 0.0}
    return fit, error


def grade(error, screen=(1280, 720)) -> str:
    """What an average error (desktop points) is good for, in words. (On the Fox's 1280x720 screen a
    post in a feed is about 150-300 points tall, a line of text about 25.)"""
    if error != error:   # (nan: no check dot was seen)
        return "not known: the face was not seen at the check dots. Calibrate again with more light, facing the camera."
    if error <= 45:
        return "very good: it can tell which paragraph you are on, and which post, easily."
    if error <= 90:
        return "good: it can tell which post you are on, though not which line."
    if error <= 150:
        return "rough: it can tell the top, middle or bottom of the screen, and big posts apart, not small ones."
    return ("poor: little better than a guess. Calibrate again: keep your head still, face the camera from where you "
            "usually sit, with light on your face, and look at the very centre of each dot.")


def describe(report, screen=(1280, 720)) -> str:
    """The calibration, said plainly: how far off, where, and what that is good for."""
    lines = []
    error = report.get("error")
    w, h = screen
    if error is None:
        return grade(float("nan"), screen)
    lines.append(f"About {error} points off on average ({100 * error / w:.0f}% of the screen's width): {grade(error, screen)}")
    for c in report.get("checks", []):
        side = ("right" if c["dx"] > 0 else "left") if abs(c["dx"]) >= abs(c["dy"]) else ("low" if c["dy"] > 0 else "high")
        lines.append(f"  the dot at {c['at'][0]},{c['at'][1]}: {c['off']} off, mostly too {side}; it wobbled by {c['wobble']}")
    if report.get("seen", 1) < 0.8:
        lines.append(f"  your face was found in only {round(100 * report['seen'])}% of the frames: more light, or face the camera")
    return "\n".join(lines)


def stream(camera, line, fit, smooth=None, clock=time.monotonic, stop=lambda: False, show=False):
    """Where they are looking, about 20 times a second, till stopped. With `show`, the Fox's screen
    draws a ring where it thinks they look, so they can see how good it is."""
    smooth = smooth or Smooth()
    line.send(show=bool(show))
    while not stop():
        t, feats = camera.read()
        if feats is None:
            line.send(t=round(time.time(), 3), lost=True)
            continue
        x, y = smooth(t, fit.at(feats))
        line.send(t=round(time.time(), 3), x=round(x, 1), y=round(y, 1))


def check(line, seconds=6.0, sleep=time.sleep):
    """No camera: a made-up gaze going round the screen, to test the way in."""
    w, h = line.screen
    began = time.time()
    while time.time() - began < seconds:
        a = (time.time() - began) * 1.2
        line.send(t=round(time.time(), 3), x=round(w / 2 + w / 3 * math.cos(a), 1), y=round(h / 2 + h / 3 * math.sin(a), 1))
        sleep(0.05)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    what = argv[0] if argv else "run"
    try:
        line = Line()
    except OSError:
        sys.exit(f"the Fox's gaze port (127.0.0.1:{PORT}) is not there: is live mode running in the VM?")
    try:
        if what == "check":
            check(line)
            print("sent a made-up gaze circling the screen for 6 seconds")
            return
        camera = Camera()
        try:
            if what == "calibrate":
                print("Look at each dot on the Fox's screen until it moves on (about 30 seconds)...")
                fit, error = calibrate(camera, line)
                fit.save()
                print("Calibrated. " + describe(fit.report, line.screen))
                print("Now look around the Fox's screen for 15 seconds: a blue ring shows where it thinks you are looking.")
                began = time.monotonic()
                stream(camera, line, fit, show=True, stop=lambda: time.monotonic() - began > 15)
                print("Done, and stopped. To have the Fox follow your eyes:  mac/gaze.sh   (Ctrl+C, or mac/gaze.sh off, stops it)")
                return
            if not FIT.exists():
                sys.exit("not calibrated yet: run  mac/gaze.sh calibrate")
            fit = Fit.load()
            if fit.report.get("error") is not None:
                ago = (time.time() - (fit.report.get("at") or time.time())) / 3600
                print(f"Calibrated {ago:.0f} hours ago. " + describe(fit.report, fit.screen).split("\n")[0])
            if what == "show":
                print("A blue ring on the Fox's screen shows where it thinks you are looking. Ctrl+C stops.")
            else:
                print("Sending where you look; the Fox shows a small eye under its clock. Ctrl+C (or mac/gaze.sh off) stops.")
            stream(camera, line, fit, show=what == "show")
        finally:
            camera.close()
    except KeyboardInterrupt:
        pass
    except (BrokenPipeError, ConnectionError):
        print("The Fox's desktop went away (live mode stopped or restarted), so this stopped too. Run it again when it is back.")
    finally:
        line.close()


if __name__ == "__main__":
    main()
