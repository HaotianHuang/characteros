"""The time of year (shell/season.py): a petal or a leaf, now and then, drifting down the bare daytime sky to
the floor, and the Fox turning to it; fireflies on a summer's dusk."""
import random
import time
import unittest

from shell import season
from tests.unit.test_depth import make, run, send


def on(year, month, day=15):
    return time.mktime((year, month, day, 12, 0, 0, 0, 0, -1))


class TheSeason(unittest.TestCase):
    def test_which_season_depends_on_the_side_of_the_world(self):
        self.assertEqual(season.season(on(2026, 11), south=True), "spring")    # Melbourne, now
        self.assertEqual(season.season(on(2026, 11), south=False), "autumn")   # London, now
        self.assertEqual(season.season(on(2027, 1), south=True), "summer")
        self.assertEqual(season.season(on(2027, 7), south=True), "winter")
        self.assertEqual(season.season(on(2027, 7), south=False), "summer")
        self.assertEqual(season.season(on(2027, 4), south=False), "spring")


class Drifts(unittest.TestCase):
    def cast(self, time_of_year="spring", part="day", x=700, windows=()):
        cast = make(list(windows))
        cast._drift_init(rng=random.Random(3), season_now=lambda: time_of_year)
        cast.sky_part = lambda: part
        cast._meteor_init(rng=random.Random(3), night=lambda: part == "night")
        cast.sky_part = lambda: part
        cast.sky_hour = lambda: 12.0
        fox = cast.actor("fox")
        fox.motions.clear()
        fox.place(x, cast.size[1])
        fox.facing, fox.height = -1, 60   # (a puppet's height: where its eyes are)
        run(cast, 0.5)
        return cast, fox

    def fall(self, cast, most=60):
        for _ in range(int(most / 0.1)):
            cast.step(0.1)
            if cast.drift is None or cast.drift["landed"] is not None:
                return

    def test_a_petal_drifts_down_to_the_floor_and_the_fox_turns_to_it(self):
        cast, fox = self.cast(x=760)
        _, result = send(cast, cmd="drift", x=700)
        self.assertTrue(result["drift"])
        self.assertEqual(cast.drift["kind"], "petal")
        self.assertTrue(cast.drift_busy(), "falling: every frame drawn")
        xs = []
        for _ in range(40):
            cast.step(0.1)
            xs.append(cast.drift_at()[0])
        self.assertGreater(max(xs) - min(xs), 4, "it rocks as it falls")
        self.fall(cast)
        landed = cast.drift["landed"]
        self.assertGreaterEqual(landed[1], cast.size[1] - 16, "on the floor")
        self.assertEqual(cast.drift["looked"], "fox")
        self.assertGreater((landed[0] - fox.x) * fox.facing, 0, "it turned to it")
        self.assertEqual(fox.look_at[:2], landed)
        self.assertFalse(cast.drift_busy(), "lying still: no need of every frame")
        run(cast, season.RESTS + season.FADES + 0.5)
        self.assertIsNone(cast.drift, "and then it is gone")

    def test_close_by_it_puts_its_nose_to_it(self):
        cast, fox = self.cast(x=700)
        send(cast, cmd="drift", x=700)
        cast.drift["wind"] = 0.0
        self.fall(cast)
        if abs(cast.drift["landed"][0] - fox.x) < season.SNIFF + fox.grab_box()[0]:
            self.assertEqual(fox.anim, "sniff")

    def test_far_off_or_asleep_it_lets_it_lie(self):
        cast, fox = self.cast(x=1200)
        send(cast, cmd="drift", x=200)
        self.fall(cast)
        self.assertFalse(cast.drift["looked"])
        cast, fox = self.cast(x=720)
        fox.anim = "sleep"
        send(cast, cmd="drift", x=700)
        self.fall(cast)
        self.assertFalse(cast.drift["looked"])

    def test_a_leaf_in_autumn_and_nothing_in_winter(self):
        cast, _ = self.cast("autumn")
        send(cast, cmd="drift")
        self.assertEqual(cast.drift["kind"], "leaf")
        cast, _ = self.cast("winter")
        _, result = send(cast, cmd="drift")
        self.assertFalse(result["drift"])

    def test_rarely_by_day_on_the_desktop(self):
        cast, _ = self.cast(windows=[{"id": 5, "x": 500, "y": 260, "w": 500, "h": 400}])
        cast.dock = [{"id": "web", "label": "Web", "icon": "web"}]
        fell, began = [], cast.t
        for _ in range(int(season.GAP[1] * 2)):
            was = cast.drift
            cast.step(1.0)
            if was is None and cast.drift is not None:
                fell.append(cast.t)
        self.assertTrue(1 <= len(fell) <= 3, fell)
        self.assertGreaterEqual(fell[0] - began, season.GAP[0] - 1, "not at once")
        for a, b in zip(fell, fell[1:]):
            self.assertGreaterEqual(b - a, season.GAP[0], "and minutes apart")
        for part in ("night", "dusk"):
            cast, _ = self.cast(part=part)
            cast.dock = [{"id": "web", "label": "Web", "icon": "web"}]
            for _ in range(int(season.GAP[1] + 5)):
                cast.step(1.0)
            self.assertIsNone(cast.drift, part)

    def test_fireflies_on_a_summers_dusk(self):
        cast, _ = self.cast("summer", part="dusk")
        cast.dock = [{"id": "web", "label": "Web", "icon": "web"}]
        seen = False
        for _ in range(int(season.FIREFLY_GAP[1] + 5)):
            cast.step(1.0)
            for x, y, glow in cast.firefly_lights():
                seen = True
                self.assertGreaterEqual(y, cast.size[1] - 260, "low, over the floor")
                self.assertTrue(0 <= glow <= 1)
        self.assertTrue(seen)
        _, result = send(cast, cmd="fireflies")
        self.assertTrue(result["fireflies"])
        run(cast, season.GLOW + 1)
        self.assertIsNone(cast.fireflies)
        self.assertFalse(cast.drift_busy())


if __name__ == "__main__":
    unittest.main()
