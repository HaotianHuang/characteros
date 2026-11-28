"""A shooting star now and then across the bare night sky, and the Fox, awake and not busy, watching it go."""
import random
import time
import unittest

from chard import sun
from shell import meteor
from tests.unit.test_depth import make, run, send

PAGE = {"id": 21, "x": 300, "y": 40, "w": 700, "h": 620}


class ShootingStars(unittest.TestCase):
    def fox(self, windows=(PAGE,), x=1150, night=True):
        cast = make(list(windows))
        cast._meteor_init(rng=random.Random(4), night=lambda: night)
        cast.sky_hour = lambda: 12.0   # (no real sunrise in the middle of it)
        fox = cast.actor("fox")
        fox.motions.clear()
        fox.place(x, cast.size[1])
        fox.facing, fox.height = 1, 60   # (a puppet's height: where its eyes are)
        run(cast, 0.3)
        return cast, fox

    def test_it_goes_over_bare_sky_and_the_fox_watches_it_go(self):
        cast, fox = self.fox()
        _, result = send(cast, cmd="meteor")
        self.assertTrue(result["meteor"])
        (x0, y0), (x1, y1) = cast.meteor["from"], cast.meteor["to"]
        for i in range(17):
            self.assertTrue(meteor.bare(cast.windows, x0 + (x1 - x0) * i / 16, y0 + (y1 - y0) * i / 16), "never over a window")
        self.assertLess(max(y0, y1), cast.size[1] * 0.45, "high in the sky")
        self.assertEqual(cast.meteor["seen"], ["fox"])
        self.assertIn({"name": "sky.meteor", "seen": ["fox"], "asleep": [], "shower": None}, cast.signals)
        self.assertGreaterEqual((x0 - fox.x) * fox.facing, 0, "it turned to it")
        run(cast, 0.3)
        head = cast.meteor_head()
        self.assertEqual(fox.look_at[:2], head, "its eyes on it as it goes")
        run(cast, meteor.FLIGHT + meteor.TRAIL)
        self.assertIsNone(cast.meteor)
        self.assertEqual(fox.look_at[:2], (x1, y1), "and on where it went, a moment longer")
        run(cast, meteor.WATCHED + 0.5)
        self.assertIsNone(fox.look_at)

    def test_asleep_or_busy_it_does_not_watch(self):
        cast, fox = self.fox()
        fox.anim = "sleep"
        send(cast, cmd="meteor")
        self.assertEqual((cast.meteor["seen"], cast.meteor["asleep"]), ([], ["fox"]))
        run(cast, 2)
        cast, fox = self.fox()
        fox.bubble = ("Hm.", 3.0)
        send(cast, cmd="meteor")
        self.assertEqual(cast.meteor["seen"], [])

    def test_no_bare_sky_no_star(self):
        cast, _ = self.fox(windows=[{"id": 3, "x": 0, "y": 0, "w": 1280, "h": 690}])
        _, result = send(cast, cmd="meteor")
        self.assertFalse(result["meteor"])

    def test_rarely_and_only_at_night_on_the_desktop(self):
        cast, _ = self.fox(windows=[{"id": 5, "x": 500, "y": 260, "w": 500, "h": 400}])
        cast.dock = [{"id": "web", "label": "Web", "icon": "web"}]
        shot = []
        for _ in range(int(meteor.GAP[1] + 5)):
            run_one = cast.meteor is None
            cast.step(1.0)
            if run_one and cast.meteor is not None:
                shot.append(cast.t)
        self.assertEqual(len(shot), 1, "once in the longest gap, no more")
        self.assertGreaterEqual(shot[0], meteor.GAP[0])
        day, _ = self.fox(night=False)
        day.dock = cast.dock
        for _ in range(int(meteor.GAP[1] + 5)):
            day.step(1.0)
            self.assertIsNone(day.meteor)

    def test_now_and_then_it_sits_and_looks_up_at_the_moon(self):
        cast, fox = self.fox(windows=[{"id": 5, "x": 300, "y": 300, "w": 400, "h": 300}], x=700)
        cast.dock = [{"id": "web", "label": "Web", "icon": "web"}]
        cast.kid = False
        cast.next_meteor = 1e9   # (no shooting stars meanwhile)
        moon = (meteor.MOON[0] * cast.size[0], meteor.MOON[1] * cast.size[1])
        looked = set()
        for _ in range(int(meteor.GAZE_GAP[1] * 2.2)):
            cast.step(1.0)
            if fox.look_at is not None and fox.look_at[:2] == moon and fox.look_at[2] not in looked:
                looked.add(fox.look_at[2])
                self.assertEqual(fox.anim, "sit")
                self.assertGreater((moon[0] - fox.x) * fox.facing, 0, "facing it")
        self.assertIn(len(looked), (2, 3, 4, 5))
        self.assertEqual(sum(1 for s in cast.signals if s["name"] == "sky.gaze"), len(looked), "each look, told")
        hidden, fox = self.fox(windows=[{"id": 6, "x": 800, "y": 60, "w": 400, "h": 300}], x=700)
        hidden.dock, hidden.kid, hidden.next_meteor = cast.dock, False, 1e9
        for _ in range(int(meteor.GAZE_GAP[1] * 2.2)):
            hidden.step(1.0)
            self.assertIsNone(fox.look_at, "the moon behind a window tonight")

    def test_at_dawn_it_watches_the_sun_come_up_and_at_noon_nothing(self):
        for part, orb in (("dawn", meteor.LOW_SUN["dawn"]), ("dusk", meteor.LOW_SUN["dusk"]), ("day", None)):
            cast, fox = self.fox(windows=[{"id": 5, "x": 500, "y": 100, "w": 300, "h": 200}], x=700, night=False)
            cast.dock, cast.kid, cast.next_meteor = [{"id": "web", "label": "Web", "icon": "web"}], False, 1e9
            cast.sky_part = lambda part=part: part
            spots = set()
            for _ in range(int(meteor.GAZE_GAP[1] * 1.2)):
                cast.step(1.0)
                if fox.look_at is not None:
                    spots.add(fox.look_at[:2])
            if orb is None:
                self.assertEqual(spots, set(), "nothing to gaze at in the day's sky")
            else:
                self.assertEqual(spots, {(orb[0] * cast.size[0], orb[1] * cast.size[1])}, part)
        saved = sun.today
        try:   # (by the real sun: a Melbourne summer's day, up at 5:58 and down at 8:21; chard/sun.py)
            sun.today = lambda when=None: (5 * 60 + 58, 20 * 60 + 21)
            self.assertEqual([meteor.part_of_day(time.mktime((2026, 11, 25, h, m, 0, 0, 0, -1))) for h, m in
                              ((6, 0), (12, 0), (18, 0), (19, 30), (21, 0), (23, 0), (2, 0))],
                             ["dawn", "day", "day", "dusk", "dusk", "night", "night"])
            self.assertFalse(meteor.is_night(time.mktime((2026, 11, 25, 21, 0, 0, 0, 0, -1))), "still light in the west")
            self.assertTrue(meteor.is_night(time.mktime((2026, 11, 25, 23, 0, 0, 0, 0, -1))))
            sun.today = lambda when=None: None   # (where it is can't be told: the clock)
            self.assertEqual(meteor.part_of_day(time.mktime((2026, 11, 25, 18, 0, 0, 0, 0, -1))), "dusk")
        finally:
            sun.today = saved

    def test_its_flights_keep_off_windows_and_the_dock(self):
        rng = random.Random(1)
        windows = [{"id": 1, "x": 400, "y": 0, "w": 300, "h": 700}]
        for _ in range(200):
            path = meteor.flight((1280, 720), windows, rail=64, rng=rng)
            if path is None:
                continue
            (x0, y0), (x1, y1) = path
            self.assertTrue(all(meteor.bare(windows, x0 + (x1 - x0) * i / 16, y0 + (y1 - y0) * i / 16) for i in range(17)))
            self.assertGreater(min(x0, x1), 64)
            self.assertLess(max(x0, x1), 1280)
            self.assertGreater(min(y0, y1), 0)



class UpForTheSunrise(unittest.TestCase):
    def fox(self, hour=5.0, anim="sleep"):
        cast = make([{"id": 5, "x": 300, "y": 60, "w": 400, "h": 300}])
        cast._meteor_init(rng=random.Random(2), night=lambda: False)
        cast.dock, cast.kid, cast.next_meteor = [{"id": "web", "label": "Web", "icon": "web"}], False, 1e9
        clock = {"hour": hour, "day": (2026, 329)}
        cast.sky_hour = lambda: clock["hour"]
        cast.sky_part = lambda: "dawn"
        cast.sunrise_day = lambda: clock["day"]
        cast.next_gaze = 1e9
        fox = cast.actor("fox")
        fox.motions.clear()
        fox.place(400, cast.size[1])
        fox.facing, fox.height = -1, 60
        run(cast, 0.5)
        fox.anim = anim
        return cast, fox, clock

    def test_a_fire_burnt_down_in_the_night_waits_till_it_has_watched_the_sun(self):
        from shell import hearth
        cast, fox, clock = self.fox()
        send(cast, cmd="hearth", on=True)
        cast.fuel = hearth.EMBERS
        run(cast, 2)
        clock["hour"] = meteor.SUNRISE + 0.02
        run(cast, 1.2 + meteor.SUN_STRETCH + 0.5)
        self.assertEqual((cast.sunrise or {}).get("stage"), "watch")
        self.assertIsNone(cast.tending, "not off to the fire mid-sunrise")
        run(cast, meteor.SUN_WATCH + 6)
        self.assertIsNone(cast.sunrise)
        self.assertEqual(fox.anim, "sleep", "curled up again")

    def test_asleep_it_gets_up_at_sunrise_watches_and_curls_up_again(self):
        cast, fox, clock = self.fox()
        run(cast, 3)
        self.assertIsNone(cast.sunrise, "not before the sun")
        clock["hour"] = meteor.SUNRISE + 0.02
        run(cast, 1.2)
        self.assertEqual(cast.sunrise["stage"], "stretch")
        self.assertEqual(fox.anim, "stretch")
        self.assertIn({"name": "sky.sunrise", "who": "fox", "slept": True}, cast.signals)
        self.assertEqual(fox.facing, 1, "it turned to the sun, low on the right")
        run(cast, meteor.SUN_STRETCH + 0.2)
        self.assertEqual((cast.sunrise["stage"], fox.anim), ("watch", "sit"))
        sun_at = (meteor.LOW_SUN["dawn"][0] * cast.size[0], meteor.LOW_SUN["dawn"][1] * cast.size[1])
        self.assertEqual(fox.look_at[:2], sun_at)
        run(cast, meteor.SUN_WATCH + 0.5)
        self.assertIsNone(cast.sunrise)
        self.assertEqual(fox.anim, "sleep", "and back to sleep")
        cast.signals.clear()
        run(cast, 3)
        self.assertEqual(cast.signals, [], "once a day")
        clock["day"] = (2026, 330)
        run(cast, 1.2)
        self.assertEqual(cast.sunrise["stage"], "stretch", "and again the next")

    def test_awake_it_watches_and_goes_back_to_its_own_business(self):
        cast, fox, clock = self.fox(hour=meteor.SUNRISE + 0.1, anim="idle")
        run(cast, 1.2)
        self.assertIn({"name": "sky.sunrise", "who": "fox", "slept": False}, cast.signals)
        run(cast, meteor.SUN_STRETCH + meteor.SUN_WATCH + 0.5)
        self.assertEqual(fox.anim, "idle")

    def test_called_away_it_goes(self):
        cast, fox, clock = self.fox(hour=meteor.SUNRISE + 0.1)
        run(cast, meteor.SUN_STRETCH + 1.5)
        fox.anim = "happy"   # (woken by a person, say)
        run(cast, 0.2)
        self.assertIsNone(cast.sunrise)
        self.assertEqual(fox.anim, "happy")

    def test_not_after_the_sun_is_well_up_nor_for_a_child_nor_away_from_the_desktop(self):
        cast, fox, clock = self.fox(hour=meteor.SUNRISE + 0.7)
        run(cast, 2)
        self.assertIsNone(cast.sunrise)
        cast, fox, clock = self.fox(hour=meteor.SUNRISE + 0.1)
        cast.kid = True
        run(cast, 2)
        self.assertIsNone(cast.sunrise)
        _, result = send(cast, cmd="sunrise")
        self.assertTrue(result["sunrise"], "asked for, it gets up all the same")



class MeteorShowers(unittest.TestCase):
    def at(self, month, day, hour):
        return time.mktime((2026, month, day, hour, 0, 0, 0, 0, -1))

    def test_the_peak_nights_seen_from_each_side_of_the_world(self):
        self.assertEqual(meteor.shower_tonight(self.at(12, 13, 23), south=True), "the Geminids")
        self.assertEqual(meteor.shower_tonight(self.at(12, 14, 3), south=True), "the Geminids", "the small hours are the same night")
        self.assertIsNone(meteor.shower_tonight(self.at(12, 14, 22), south=True), "the next night is not")
        self.assertIsNone(meteor.shower_tonight(self.at(12, 13, 9), south=True), "nor the morning before")
        self.assertEqual(meteor.shower_tonight(self.at(8, 12, 23)), "the Perseids")
        self.assertIsNone(meteor.shower_tonight(self.at(8, 12, 23), south=True), "hardly seen from the south")
        self.assertEqual(meteor.shower_tonight(self.at(7, 29, 23), south=True), "the Southern Delta Aquariids")
        self.assertIsNone(meteor.shower_tonight(self.at(11, 25, 2), south=True), "tonight: nothing special")

    def test_on_a_shower_night_they_come_far_more_often_and_say_so(self):
        counts = {}
        for name in (None, "the Geminids"):
            cast = make([{"id": 5, "x": 500, "y": 260, "w": 500, "h": 400}])
            cast._meteor_init(rng=random.Random(4), night=lambda: True)
            cast.shower = lambda name=name: name
            cast.dock = [{"id": "web", "label": "Web", "icon": "web"}]
            cast.next_gaze = 1e9
            shot = 0
            for _ in range(3 * 3600):
                had = cast.meteor
                cast.step(1.0)
                shot += had is None and cast.meteor is not None
            counts[name] = shot
            self.assertTrue(all(s.get("shower") == name for s in cast.signals if s["name"] == "sky.meteor"))
        self.assertGreaterEqual(counts["the Geminids"], counts[None] * 3, counts)


if __name__ == "__main__":
    unittest.main()
