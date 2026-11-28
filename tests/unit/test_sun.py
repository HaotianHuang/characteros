"""The real sun (chard/sun.py): where the time zone's city is, its sunrise and sunset, and the drawn
day's clock following them."""
import os
import tempfile
import time
import unittest

from chard import sky, skyart, sun


class Where(unittest.TestCase):
    def test_coordinates(self):
        lat, lon = sun.parse_coordinates("-3749+14458")
        self.assertAlmostEqual(lat, -37.817, places=2)
        self.assertAlmostEqual(lon, 144.967, places=2)
        lat, lon = sun.parse_coordinates("+404251-0740023")   # New York, with seconds
        self.assertAlmostEqual(lat, 40.714, places=2)
        self.assertAlmostEqual(lon, -74.006, places=2)

    def test_place_from_the_zone_table(self):
        with tempfile.NamedTemporaryFile("w", suffix=".tab", delete=False) as f:
            f.write("# comment\nAU\t-3749+14458\tAustralia/Melbourne\tVictoria\nGB\t+513030-0000731\tEurope/London\n")
        try:
            sun._places.clear()
            self.assertAlmostEqual(sun.place("Europe/London", tables=(f.name,))[0], 51.508, places=2)
            self.assertIsNone(sun.place("Atlantis/Capital", tables=(f.name,)))
            self.assertIsNone(sun.place("", tables=(f.name,)))
        finally:
            os.unlink(f.name)
            sun._places.clear()


def clock(minutes):
    h, m = divmod(round(minutes), 60)
    return h, m


class RiseAndSet(unittest.TestCase):
    def assertNear(self, minutes, h, m, slack=6):
        self.assertLessEqual(abs(minutes - (h * 60 + m)), slack, f"{clock(minutes)} is not about {h}:{m:02d}")

    def test_melbourne_late_november(self):   # (summer time, +11)
        rise, sets = sun.rise_and_set(329, -37.817, 144.967, 11 * 60)
        self.assertNear(rise, 5, 58)
        self.assertNear(sets, 20, 21)

    def test_london_midsummer_and_midwinter(self):
        rise, sets = sun.rise_and_set(172, 51.508, -0.128, 60)
        self.assertNear(rise, 4, 43)
        self.assertNear(sets, 21, 21)
        rise, sets = sun.rise_and_set(355, 51.508, -0.128, 0)
        self.assertNear(rise, 8, 4)
        self.assertNear(sets, 15, 54)

    def test_polar_day_and_night(self):
        self.assertEqual(sun.rise_and_set(172, 78.2, 15.6, 120), "up")
        self.assertEqual(sun.rise_and_set(355, 78.2, 15.6, 60), "down")


class TheDrawnDay(unittest.TestCase):
    MELBOURNE = (5 * 60 + 58, 20 * 60 + 21)

    def test_sunrise_and_sunset_fall_where_the_drawings_put_them(self):
        self.assertAlmostEqual(sun.warp(self.MELBOURNE[0], self.MELBOURNE), sun.RISE)
        self.assertAlmostEqual(sun.warp(self.MELBOURNE[1], self.MELBOURNE), sun.SET)
        self.assertEqual(sun.warp(0, self.MELBOURNE), 0)
        previous = -1
        for minute in range(0, 1440, 7):   # (and time never runs backwards)
            now = sun.warp(minute, self.MELBOURNE)
            self.assertGreater(now, previous)
            previous = now

    def test_a_melbourne_summer_evening_stays_light(self):
        self.assertEqual(skyart.part_of_day(17 * 60 + 45), "dusk")    # the clock alone: going down already
        self.assertEqual(skyart.part_of_day(sun.warp(17 * 60 + 45, self.MELBOURNE)), "day")
        self.assertEqual(skyart.part_of_day(20 * 60 + 30), "night")   # the clock alone: dark
        half_past_eight = sun.warp(20 * 60 + 30, self.MELBOURNE)
        self.assertEqual(skyart.part_of_day(half_past_eight), "dusk")  # the sun: just gone down
        self.assertEqual(skyart.part_of_day(sun.warp(22 * 60, self.MELBOURNE)), "night")
        self.assertNotEqual(sky.colour(int(half_past_eight)), sky.colour(20 * 60 + 30))

    def test_a_london_winter_afternoon_is_dark_by_five(self):
        london = (8 * 60 + 4, 15 * 60 + 54)
        self.assertEqual(skyart.part_of_day(17 * 60), "day")          # the clock alone: broad day
        self.assertIn(skyart.part_of_day(sun.warp(16 * 60 + 30, london)), ("dusk", "night"))
        self.assertEqual(skyart.part_of_day(sun.warp(18 * 60 + 30, london)), "night")

    def test_unknown_place_or_polar_sun(self):
        self.assertEqual(sun.warp(612, None), 612)
        self.assertEqual(skyart.part_of_day(sun.warp(23 * 60, "up")), "day")
        self.assertEqual(skyart.part_of_day(sun.warp(13 * 60, "down")), "night")
        self.assertEqual(sun.warp(612, (30, 50)), 612)            # (an odd sun: keep the clock)

    def test_the_far_north_in_summer_still_follows_the_sun(self):
        # Reykjavik at midsummer: up at 2:54 am, down just after midnight (wrapped to 0:04).
        reykjavik = sun.rise_and_set(172, 64.15, -21.95, 0)
        self.assertLess(reykjavik[1], reykjavik[0], "it sets after midnight")
        self.assertEqual(skyart.part_of_day(sun.warp(21 * 60, reykjavik)), "day", "broad day at nine in the evening")
        self.assertEqual(skyart.part_of_day(sun.warp(reykjavik[0] + 30, reykjavik)), "dawn")
        self.assertEqual(skyart.part_of_day(sun.warp(23 * 60, (5 * 60, 23 * 60 + 42))), "dusk", "Anchorage at eleven, the sun setting at 11:42")

    def test_the_day_the_clocks_change(self):
        saved = os.environ.get("TZ")
        os.environ["TZ"] = "Europe/London"
        time.tzset()
        try:
            before = time.mktime((2026, 3, 29, 0, 30, 0, 0, 0, -1))   # (still GMT)
            after = time.mktime((2026, 3, 29, 12, 0, 0, 0, 0, -1))    # (summer time)
            where = (51.5, -0.12)
            self.assertAlmostEqual(sun.today(after, where)[0] - sun.today(before, where)[0], 60, delta=2,
                                   msg="after the change, sunrise an hour later on the clock")
        finally:
            if saved is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = saved
            time.tzset()

    def test_a_zone_with_no_city_has_no_sun(self):
        saved = os.environ.get("TZ")
        try:
            for tz in ("UTC", "EST5EDT"):
                os.environ["TZ"] = tz
                self.assertEqual(sun.zone(), "", tz)
        finally:
            if saved is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = saved

    def test_sky_minutes_never_fails(self):
        saved = sun.today
        try:
            sun.today = lambda when=None: 1 / 0
            self.assertEqual(sun.sky_minutes(612), 612)
        finally:
            sun.today = saved



class TheirOwnStars(unittest.TestCase):
    def test_the_southern_cross_from_the_south_and_the_plough_from_the_north(self):
        for south in (True, False):
            rows = skyart.pixels("night", 320, 180, moon=0.5, south=south)
            lit = [(x, y) for y, row in enumerate(rows) for x, dot in enumerate(row) if dot == skyart.STAR]
            self.assertEqual(len(lit), 7, south)   # the Cross, Epsilon and the two Pointers; the Plough's seven
            self.assertTrue(all(x > 40 for x, _ in lit), "clear of the dock")
            self.assertTrue(all(y < 180 * 0.45 for _, y in lit), "high in the sky")
        south = [(x, y) for y, row in enumerate(skyart.pixels("night", 320, 180, moon=0.5, south=True))
                 for x, dot in enumerate(row) if dot == skyart.STAR]
        north = [(x, y) for y, row in enumerate(skyart.pixels("night", 320, 180, moon=0.5, south=False))
                 for x, dot in enumerate(row) if dot == skyart.STAR]
        self.assertNotEqual(sorted(south), sorted(north))
        day = skyart.pixels("day", 320, 180)
        self.assertFalse(any(dot == skyart.STAR for row in day for dot in row), "and none by day")


if __name__ == "__main__":
    unittest.main()
