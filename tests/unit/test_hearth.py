"""The little fire burns down over a few hours, and the Fox, awake and free, goes and stokes it."""
import unittest

from shell import hearth
from tests.unit.test_depth import make, run


class TheFire(unittest.TestCase):
    def fox(self, x=500):
        cast = make([])
        cast.kid, cast.hearth = False, True
        cast.dock = [{"id": "web", "label": "Web", "icon": "web"}]
        cast.next_meteor = cast.next_gaze = 1e12   # (no stars, no moon, meanwhile)
        cast.meteor_night = lambda: False
        fox = cast.actor("fox")
        fox.motions.clear()
        fox.place(x, cast.size[1])
        fox.height = 60
        run(cast, 1.0)
        return cast, fox

    def test_it_burns_down_to_embers_and_no_further(self):
        cast, fox = self.fox()
        fox.anim = "sleep"   # (asleep, it lets it burn)
        for _ in range(int(hearth.BURNS_DOWN * 1.5 / 10)):
            cast.step(10.0)
        self.assertEqual(cast.fuel, hearth.EMBERS)
        self.assertIsNone(cast.tending)

    def test_low_the_fox_goes_and_stokes_it_and_watches_it_take(self):
        cast, fox = self.fox()
        cast.fuel = hearth.LOW - 0.01
        run(cast, 0.1)
        self.assertEqual(cast.tending["stage"], "walk")
        box = cast.hearth_box()
        run(cast, 12)
        self.assertLess(abs(fox.x - (box[0] - fox.grab_box()[0] - 4)), 14, "by the fire")
        self.assertGreater(cast.fuel, 0.99, "stoked")
        self.assertGreater(fox.facing, 0, "facing the fire")
        self.assertEqual(fox.anim, "sit")
        run(cast, hearth.WATCH + 1)
        self.assertIsNone(cast.tending)
        self.assertGreater(cast.stoked, 0)

    def test_picked_up_on_the_way_it_lets_it_be(self):
        cast, fox = self.fox()
        cast.fuel = hearth.LOW - 0.01
        run(cast, 0.5)
        fox.held = True
        run(cast, 0.2)
        self.assertIsNone(cast.tending)

    def test_while_burning_well_it_leaves_it_alone(self):
        cast, fox = self.fox()
        run(cast, 30)
        self.assertIsNone(cast.tending)
        self.assertLess(cast.fuel, 1.0)



class ByTheFire(unittest.TestCase):
    """At night, dropping off across the room, the Fox goes and curls up by the fire."""

    def fox(self, x=300, part="night"):
        cast, fox = TheFire.fox(self, x)
        cast.sky_part = lambda: part
        return cast, fox

    def test_at_night_it_goes_to_sleep_by_the_fire(self):
        cast, fox = self.fox()
        fox.anim = "sleep"
        run(cast, 0.2)
        self.assertIsNotNone(cast.to_bed, "it gets up")
        box = cast.hearth_box()
        run(cast, 25)
        self.assertIsNone(cast.to_bed)
        self.assertLess(abs(fox.x - (box[0] - fox.grab_box()[0] - hearth.BY_THE_FIRE)), 14, "by the fire")
        self.assertEqual(fox.anim, "sleep", "and asleep again")
        self.assertGreater(fox.facing, 0, "toward the warmth")

    def test_once_a_sleep_moved_it_stays_put_and_by_day_it_sleeps_where_it_is(self):
        cast, fox = self.fox()
        fox.anim = "sleep"
        run(cast, 25)
        fox.place(300, cast.size[1])   # (carried off, asleep)
        fox.anim = "sleep"
        run(cast, 5)
        self.assertIsNone(cast.to_bed)
        self.assertLess(abs(fox.x - 300), 5, "where it was put")
        fox.anim = "idle"
        run(cast, 0.2)
        fox.anim = "sleep"
        run(cast, 0.2)
        self.assertIsNotNone(cast.to_bed, "the next sleep, to the fire again")
        cast, fox = self.fox(part="day")
        fox.anim = "sleep"
        run(cast, 5)
        self.assertIsNone(cast.to_bed)
        self.assertLess(abs(fox.x - 300), 5)


if __name__ == "__main__":
    unittest.main()
