"""Where their eyes are: the Mac side's fit (mac/gaze.py), the port it sends to (chard/gaze.py), and
the browser sense weighing what held them by it."""
import math
import random
import sys
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mac"))
import gaze as mac  # noqa: E402

from chard.gaze import Gaze  # noqa: E402
from chard.sense import Sense  # noqa: E402

SCREEN = (1280, 720)


def looking_at(x, y, noise=0.0, rng=random.Random(4)):
    """Eye features for someone looking at (x, y): a made-up but curved relation, like a real eye's,
    with the head turned a little towards where they look."""
    u, v = x / SCREEN[0] - 0.5, y / SCREEN[1] - 0.5
    across = 0.5 + 0.28 * u + 0.05 * u * u + rng.gauss(0, noise)
    down = 0.45 + 0.22 * v + 0.04 * u * v + rng.gauss(0, noise)
    return [across, down, 0.12 * u + rng.gauss(0, noise / 2), 0.08 * v + rng.gauss(0, noise / 2)]


class TheMacSide(unittest.TestCase):
    def test_eye_features_are_where_the_irises_sit_between_corners_and_lids(self):
        points = [(0.0, 0.0)] * 478
        for eye, dx in ((mac.EYES[0], 0), (mac.EYES[1], 100)):
            a, b = eye["corner"]
            points[a], points[b] = (dx + 0.0, 50.0), (dx + 40.0, 50.0)
            points[eye["lids"][0]], points[eye["lids"][1]] = (dx + 20.0, 40.0), (dx + 20.0, 60.0)
            points[eye["iris"]] = (dx + 30.0, 45.0)        # (towards the second corner, and up)
        across, down, yaw, pitch = mac.eye_features(points, [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
        self.assertAlmostEqual(across, 0.75)
        self.assertAlmostEqual(down, 0.25)
        self.assertEqual((yaw, pitch), (0.0, 0.0))

    def test_a_fit_from_the_dots_finds_where_they_look_elsewhere(self):
        w, h = SCREEN
        samples = [(looking_at(x * w, y * h, noise=0.004), (x * w, y * h)) for x, y in mac.DOTS for _ in range(20)]
        fit = mac.Fit.learn(samples, SCREEN)
        errors = [math.dist(fit.at(looking_at(x, y)), (x, y)) for x, y in ((400, 300), (900, 200), (640, 600), (200, 650))]
        self.assertLess(max(errors), 40, errors)      # (desktop points: well inside a post)
        again = mac.Fit.load(self._saved(fit))
        for a, b in zip(again.at(looking_at(400, 300)), fit.at(looking_at(400, 300))):
            self.assertAlmostEqual(a, b, places=6)   # (the same point, to the last digit or so: numpy versions round differently)

    def _saved(self, fit):
        import tempfile
        path = Path(tempfile.mkdtemp()) / "fit.json"
        fit.save(path)
        return path

    def test_the_smoothing_stills_a_resting_gaze_and_follows_a_jump(self):
        smooth, rng = mac.Smooth(), random.Random(1)
        out = [smooth(i / 20, [500 + rng.gauss(0, 25), 300 + rng.gauss(0, 25)]) for i in range(40)]
        jitter = max(abs(a[0] - b[0]) for a, b in zip(out[20:], out[21:]))
        self.assertLess(jitter, 20)
        for i in range(40, 60):
            last = smooth(i / 20, [1000, 300])
        self.assertGreater(last[0], 950, "a jump across the screen is followed within a second")

    def test_calibration_draws_each_dot_reads_the_eyes_there_and_says_how_far_off_it_is(self):
        sent, at = [], [0.0]
        line = types.SimpleNamespace(screen=SCREEN, send=lambda **m: sent.append(m))

        class Camera:
            def read(self):
                at[0] += 0.05
                dots = [m["dot"] for m in sent if "dot" in m]
                x, y = dots[-1]
                return at[0], looking_at(x, y, noise=0.003)
        fit, error = mac.calibrate(Camera(), line, clock=lambda: at[0])
        dots = [m["dot"] for m in sent]
        self.assertEqual(len(dots), len(mac.DOTS) + len(mac.CHECKS) + 1)
        self.assertEqual(dots[0], [128, 72])
        self.assertIsNone(dots[-1], "and the last dot is taken away")
        self.assertLess(error, 30)
        report = fit.report
        self.assertEqual(len(report["checks"]), 4)
        self.assertEqual(report["seen"], 1.0)
        said = mac.describe(report, SCREEN)
        self.assertTrue(said.startswith(f"About {report['error']} points off on average"), said)
        self.assertIn("very good", said)
        self.assertIn("the dot at 320,360:", said)

    def test_how_good_a_calibration_is_said_plainly(self):
        self.assertIn("which post you are on", mac.grade(70))
        self.assertIn("top, middle or bottom", mac.grade(120))
        self.assertIn("Calibrate again", mac.grade(300))
        self.assertIn("not known", mac.grade(float("nan")))
        report = {"error": 70, "seen": 0.5, "checks": [{"at": [960, 360], "off": 70, "dx": 66, "dy": -10, "wobble": 20}]}
        said = mac.describe(report)
        self.assertIn("(5% of the screen's width)", said)
        self.assertIn("mostly too right", said)
        self.assertIn("found in only 50% of the frames", said)
        import tempfile
        path = Path(tempfile.mkdtemp()) / "fit.json"
        fit = mac.Fit([0] * 12, [0] * 12, [0] * 4, [1] * 4, SCREEN, report)
        fit.save(path)
        self.assertEqual(mac.Fit.load(path).report["error"], 70, "kept with the fit, to be told again later")


class ThePort(unittest.TestCase):
    def test_while_they_check_it_where_it_thinks_they_look_is_drawn(self):
        clock, seen = [0.0], []
        g = Gaze(clock=lambda: clock[0], seen=seen.append)
        g.take({"x": 100, "y": 100})
        self.assertEqual(seen, [], "not unless asked")
        g.take({"show": True})
        for i in range(10):
            clock[0] += 0.02
            g.take({"x": 200 + i, "y": 300})
        self.assertLessEqual(len(seen), 4, "fifteen times a second at most")
        self.assertEqual(seen[0], [200.0, 300.0])
        g.take({"show": False})
        self.assertIsNone(seen[-1], "and taken away")

    def test_stream_asks_for_the_ring_only_to_show_it(self):
        sent = []
        line = types.SimpleNamespace(send=lambda **m: sent.append(m))
        camera = types.SimpleNamespace(read=lambda: (0.0, None))
        mac.stream(camera, line, None, stop=lambda: len(sent) > 2, show=True)
        self.assertEqual(sent[0], {"show": True})
        sent.clear()
        mac.stream(camera, line, None, stop=lambda: len(sent) > 2)
        self.assertEqual(sent[0], {"show": False})

    def test_points_come_in_and_settle_into_where_they_look(self):
        clock, dots = [100.0], []
        g = Gaze(screen=lambda: SCREEN, dot=dots.append, clock=lambda: clock[0])
        self.assertIsNone(g.where())
        for i in range(8):
            clock[0] += 0.05
            g.take({"x": 600 + (i % 2) * 6, "y": 300})
        self.assertAlmostEqual(g.where()[1], 300)
        self.assertIsNotNone(g.resting())
        g.take({"x": 5000, "y": 300})                 # (off the desktop: not a place they look)
        self.assertLess(g.where()[0], 700)
        g.take({"dot": [128, 72]})
        g.take({"dot": None})
        self.assertEqual(dots, [[128.0, 72.0], None])
        g.take({"lost": True})
        self.assertIsNone(g.where(), "the face gone from the camera: nowhere")
        clock[0] += 5
        self.assertIsNone(g.where(), "and nothing old stands in for now")

    def test_where_on_a_browser_page_they_look(self):
        clock = [0.0]
        g = Gaze(clock=lambda: clock[0])
        window = types.SimpleNamespace(x=100, y=40, w=1000, h=640)      # the page: the bottom 560 of it
        g.take({"x": 600, "y": 400})
        across, down = g.on_page(window, 560)
        self.assertAlmostEqual(across, 0.5)
        self.assertAlmostEqual(down, (400 - 120) / 560)
        g.take({"x": 600, "y": 60})
        g.points.clear()
        g.take({"x": 600, "y": 60})                    # (the address bar, not the page)
        self.assertIsNone(g.on_page(window, 560))

    def test_the_mac_side_connects_is_told_the_screen_and_its_points_and_dots_arrive(self):
        dots, changes = [], []
        g = Gaze(screen=lambda: SCREEN, dot=dots.append, on_change=changes.append)
        server = g.serve(port=0)
        self.addCleanup(server.close)
        port = server.getsockname()[1]
        line = mac.Line(port=port)
        self.assertEqual(line.screen, SCREEN)
        line.send(dot=[640, 360])
        for _ in range(5):
            line.send(t=time.time(), x=320, y=200)
        deadline = time.time() + 3
        while time.time() < deadline and (g.where() is None or not dots):
            time.sleep(0.02)
        self.assertEqual(g.where(), (320.0, 200.0))
        self.assertEqual(dots[0], [640.0, 360.0])
        self.assertTrue(g.live)
        line.close()
        deadline = time.time() + 3
        while time.time() < deadline and g.live:
            time.sleep(0.02)
        self.assertFalse(g.live)
        self.assertEqual(changes, [True, False])
        self.assertIsNone(dots[-1], "a dot left up is taken down when the Mac side goes")


FEED = "https://x.com/home"


def view(at, items, screen=900):
    return {"kind": "view", "tab": 1, "active": True, "url": FEED, "title": "Home / X", "t": at * 1000, "why": "still",
            "items": items, "moved": 0, "screen": screen, "focused": True}


class EyesInTheSense(unittest.TestCase):
    def test_what_held_them_is_what_their_eyes_were_on_not_the_biggest_thing_on_screen(self):
        clock = [1000.0]
        sense = Sense(clock=lambda: clock[0], private=lambda host: False)
        big = {"id": "a", "kind": "post", "text": "A huge photo post that fills the screen", "screen": 0.6, "top": 0.0, "media": False}
        small = {"id": "b", "kind": "post", "text": "Bo Ren: interviewing my dad every week to build an AI dadbot", "screen": 0.2,
                 "top": 0.7, "media": False}
        sense.ingest([view(clock[0], [big, small])])
        for _ in range(12):                          # (eyes on the small post, below, for 36 seconds)
            for k in range(30):
                sense.look(1, 0.5, 0.78, at=clock[0] + k * 0.1)
            clock[0] += 3
            sense.ingest([view(clock[0], [big, small])])
        held = [s["what"] for s in sense.signals() if s["type"] == "item.lingered"]
        self.assertEqual(held, [small["text"]])
        known = sense.context()
        self.assertEqual(known["what_held_them_here"][0]["what"], small["text"])
        self.assertGreater(known["what_held_them_here"][0]["eyes_on_it_seconds"], 30)
        self.assertEqual(known["under_their_eyes"], small["text"])
        self.assertEqual(sense.viewport(1), 900)

    def test_without_a_camera_nothing_changes(self):
        clock = [1000.0]
        sense = Sense(clock=lambda: clock[0], private=lambda host: False)
        big = {"id": "a", "kind": "post", "text": "A post that fills the screen", "screen": 0.6, "top": 0.0, "media": False}
        for _ in range(12):
            sense.ingest([view(clock[0], [big])])
            clock[0] += 3
        self.assertEqual([s["what"] for s in sense.signals()], [big["text"]])
        self.assertNotIn("under_their_eyes", sense.context())


if __name__ == "__main__":
    unittest.main()
