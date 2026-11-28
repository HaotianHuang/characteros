"""Act I, the body: a character is as deep as what it stands on, it peeks round a window brought
up over it, a window gives under a landing, and its ears hear the compositor before it thinks."""
import threading
import unittest

from shell.body import Body
from shell.cast import Cast, reflex_window
from shell.liveart import Liveliness

BACK = {"id": 7, "x": 200, "y": 300, "w": 700, "h": 300}     # the window it stands on
FRONT = {"id": 9, "x": 450, "y": 150, "w": 300, "h": 400}    # one stacked above it, over its top edge


def make(windows=(BACK,)):
    cast = Cast(Body)
    cast.resize(1280, 720)
    send(cast, cmd="world", windows=list(windows))
    cast.season_now = lambda: "winter"   # (no petal drifting down in the middle of another test: shell/season.py)
    cast.sky_part = lambda: "day"        # (and the same sky whatever the hour the tests are run at)
    cast.sky_hour = lambda: 12.0         # (nor a real sunrise to get up for, run in the half hour after one)
    return cast


def send(cast, **cmd):
    done, result = threading.Event(), {}
    cast.apply(cmd, done, result)
    return done, result


def run(cast, seconds):
    for _ in range(int(seconds * 60)):
        cast.step(1 / 60)


def perched(cast, at_x, windows=(BACK,)):
    """The Fox up on the back window, standing at `at_x`."""
    done, _ = send(cast, cmd="perch", who="fox", window=7, inset=BACK["x"] + BACK["w"] - at_x)
    run(cast, 6)
    fox = cast.actors["fox"]
    assert fox.on == 7, fox.on
    send(cast, cmd="world", windows=list(windows))
    return fox


class Depth(unittest.TestCase):
    def test_on_the_ground_or_in_a_hand_nothing_is_in_front_of_it(self):
        cast = make([BACK, FRONT])
        fox = cast.actor("fox")
        self.assertEqual(cast.occluders(fox), [])
        fox.held = True
        self.assertEqual(cast.occluders(fox), [])

    def test_standing_on_a_window_the_windows_stacked_above_it_are_in_front(self):
        cast = make()
        fox = perched(cast, 600, [BACK, FRONT])
        self.assertEqual(cast.occluders(fox), [(450, 150, 300, 400)])
        self.assertGreater(cast.hidden_share(fox), 0.85)
        # The same window stacked below it instead (the user clicked the back one): nothing is.
        send(cast, cmd="world", windows=[FRONT, BACK])
        self.assertEqual(cast.occluders(fox), [])

    def test_behind_a_window_the_window_keeps_its_clicks(self):
        cast = make()
        fox = perched(cast, 600, [BACK, FRONT])
        self.assertIsNone(cast.at(fox.x, fox.y - 20))

    def test_covered_over_it_peeks_round_the_nearest_edge(self):
        cast = make()
        fox = perched(cast, 600, [BACK, FRONT])
        run(cast, 4)
        self.assertEqual(fox.on, 7)
        self.assertLess(cast.hidden_share(fox), 0.85)
        self.assertGreater(cast.hidden_share(fox), 0.0)     # head round the edge, not walked right out
        self.assertLess(abs(fox.x - 450), abs(fox.x - 750))  # (600 is nearer the left edge)
        self.assertEqual(fox.facing, -1)                     # looking out, the way it came

    def test_asleep_behind_a_window_it_stays_put(self):
        cast = make()
        fox = perched(cast, 600, [BACK, FRONT])
        fox.anim = "sleep"
        x = fox.x
        run(cast, 4)
        self.assertEqual(fox.x, x)


class Landing(unittest.TestCase):
    def test_a_hard_landing_on_a_window_makes_it_give(self):
        cast = make()
        fox = cast.actor("fox")
        fox.place(500, 120)
        fox.throw(0, 900)
        run(cast, 1)
        self.assertEqual(fox.on, 7)
        self.assertEqual(len(cast.sags), 1)
        window, px = cast.sags[0]
        self.assertEqual(window, 7)
        self.assertTrue(3 <= px <= 9)

    def test_walking_on_and_off_makes_no_dip(self):
        cast = make()
        perched(cast, 600)
        self.assertEqual(cast.sags, [])


class PulledFromUnder(unittest.TestCase):
    """A window it is standing on (or asleep on) dragged away: slowly, it rides along; yanked, its feet lose
    their grip, it slides off the edge the way the window went, and lands cross."""

    def body(self):
        b = Body()
        b.resize(1280, 720)
        b.set_windows([dict(BACK)])
        b.x, b.y, b.on = 800, 200, None   # (dropped near the right end of the window, x 200..900)
        for _ in range(60):
            b.step(1 / 60)
        self.assertEqual(b.on, 7)
        b.drain_events()
        return b

    def drag(self, b, per_second, seconds):
        """The window pulled left at that speed, its place told 30 times a second (as the daemon does)."""
        x = BACK["x"]
        for frame in range(int(seconds * 60)):
            if frame % 2 == 0:
                x -= per_second / 30
                b.set_windows([dict(BACK, x=x)])
            b.step(1 / 60)
        for _ in range(120):
            b.set_windows([dict(BACK, x=x)])
            b.step(1 / 60)

    def test_pulled_gently_it_rides_along(self):
        b = self.body()
        start = b.x
        self.drag(b, 300, 1.0)
        self.assertEqual(b.on, 7)
        self.assertAlmostEqual(b.x, start - 300, delta=12)
        self.assertNotIn("pulled_off", b.drain_events())

    def test_yanked_it_slides_off_and_lands_cross(self):
        b = self.body()
        self.drag(b, 2400, 0.5)
        self.assertNotEqual(b.on, 7, "off the window")
        self.assertIn("pulled_off", b.drain_events())
        self.assertGreater(b.x, 800 - 1200 * 0.7, "left well behind as the window went 1200 px left; down where it slid off")

    def test_moved_at_a_stroke_by_a_program_it_goes_with_it_and_does_not_mind(self):
        b = self.body()
        start = b.x
        for _ in range(120):
            b.set_windows([dict(BACK, x=BACK["x"] - 150)])   # (one jump: it reads as fast, but nobody pulled it)
            b.step(1 / 60)
        self.assertEqual(b.on, 7)
        self.assertAlmostEqual(b.x, start - 150, delta=4)
        self.assertNotIn("pulled_off", b.drain_events())

    def test_carrying_a_window_itself_it_keeps_its_feet(self):
        b = self.body()
        b.anim = "drag"   # (the daemon's carry: it rides a window across the screen, fast)
        self.drag(b, 2400, 0.25)
        self.assertEqual(b.on, 7)
        self.assertNotIn("pulled_off", b.drain_events())

    def test_picked_up_meanwhile_it_is_not_cross_about_the_window(self):
        b = self.body()
        self.drag(b, 2400, 0.08)
        b.grab()
        b.release()
        for _ in range(120):
            b.step(1 / 60)
        self.assertNotIn("pulled_off", b.drain_events())


class HandedAWindow(unittest.TestCase):
    """A window dragged onto it and let go there: it is being handed it, to look at. Up it hops onto the
    window's top, as if set there by a hand: "placed", as when they put it on a window to show it."""

    OTHER = {"id": 11, "x": 700, "y": 80, "w": 400, "h": 260}   # (well away from it, to begin with)

    def body(self):
        b = Body()
        b.resize(1280, 720)
        b.headroom = 110
        b.set_windows([dict(self.OTHER)])
        b.x = 300
        for _ in range(30):
            b.set_windows([dict(self.OTHER)])
            b.step(1 / 60)
        self.assertEqual(b.on, "ground")
        b.drain_events()
        return b

    def move(self, b, to, seconds=0.5, rest=1.5):
        """The window dragged to `to` (x, y) over `seconds`, its place told 30 times a second, then left there."""
        x0, y0 = self.OTHER["x"], self.OTHER["y"]
        frames = int(seconds * 60)
        for f in range(1, frames + 1):
            if f % 2 == 0:
                b.set_windows([dict(self.OTHER, x=x0 + (to[0] - x0) * f / frames, y=y0 + (to[1] - y0) * f / frames)])
            b.step(1 / 60)
        for f in range(int(rest * 60)):
            if f % 2 == 0:
                b.set_windows([dict(self.OTHER, x=to[0], y=to[1])])
            b.step(1 / 60)

    def test_dragged_onto_it_it_hops_up_and_is_shown_it(self):
        b = self.body()
        self.move(b, (150, 440))   # (the window now over it: x 150..550, y 440..700; it stands at 300, 712)
        self.assertEqual(b.on, 11, "up on the window it was handed")
        self.assertIn({"name": "handed", "window": 11, "back": [700, 80], "at": [150, 440]}, b.drain_events())

    def test_a_window_moved_elsewhere_is_nothing_to_it(self):
        b = self.body()
        self.move(b, (700, 300))
        self.assertEqual(b.on, "ground")
        self.assertFalse([e for e in b.drain_events() if isinstance(e, dict)])

    def test_a_window_only_brought_forward_over_it_is_not_handed(self):
        b = Body()
        b.resize(1280, 720)
        b.headroom = 110
        over = {"id": 12, "x": 150, "y": 420, "w": 400, "h": 260}
        b.x = 300
        for _ in range(60):
            b.set_windows([over])
            b.step(1 / 60)
        b.drain_events()
        for _ in range(60):
            b.set_windows([dict(over, x=152)])   # (nudged, not handed: it covered it already)
            b.step(1 / 60)
        self.assertEqual(b.on, "ground")

    def test_not_twice_in_a_row(self):
        b = self.body()
        self.move(b, (150, 440))
        b.drain_events()
        b.on, b.y, b.x = "ground", b.ground_y, 900
        self.OTHER = dict(self.OTHER, x=150, y=440)
        self.move(b, (750, 440))
        self.assertEqual(b.on, "ground", "a minute later: it does not hop up for every window")

    def test_a_hand_off_that_comes_to_nothing_leaves_nothing_behind(self):
        b = self.body()
        self.move(b, (150, 440), rest=0.4)   # (let go: it is about to hop up...)
        shelf = {"id": 12, "x": 600, "y": 500, "w": 300, "h": 200}
        for _ in range(120):   # (...and the window is shut before it gets there)
            b.set_windows([shelf])
            b.step(1 / 60)
        self.assertEqual(b.on, "ground")
        b.drain_events()
        b.motions.append({"kind": "perch", "id": 12, "inset": 100, "done": None})   # (later, up onto a window of its own accord)
        for _ in range(240):
            b.set_windows([shelf])
            b.step(1 / 60)
        self.assertEqual(b.on, 12)
        self.assertFalse([e for e in b.drain_events() if isinstance(e, dict) and e.get("name") in ("placed", "handed")],
                         "nobody set it there: nothing to be shown, nothing to give back")


class MindsThePage(unittest.TestCase):
    """Standing on the ground in front of the window they are at, over what they read or write: after a few
    seconds it steps aside, to where it covers least of it. (A grown-up's desk.)"""

    PAGE = {"id": 21, "x": 100, "y": 40, "w": 1080, "h": 640}   # (a browser, nearly the whole screen, down to its feet)

    def fox(self, windows, x=600):
        cast = make(windows)
        cast.kid = False
        fox = cast.actor("fox")
        fox.motions.clear()
        fox.place(x, cast.size[1])
        run(cast, 0.2)
        return cast, fox

    def test_over_the_page_it_steps_aside_to_the_windows_edge(self):
        cast, fox = self.fox([self.PAGE])
        run(cast, 2)
        self.assertEqual(fox.x, 600, "not at once: it may be there on purpose")
        run(cast, 12)
        half = fox.grab_box()[0]
        self.assertTrue(fox.x <= self.PAGE["x"] + half or fox.x >= self.PAGE["x"] + self.PAGE["w"] - half, fox.x)

    def test_beside_a_smaller_window_it_goes_right_out_from_in_front_of_it(self):
        small = {"id": 22, "x": 400, "y": 300, "w": 500, "h": 380}
        cast, fox = self.fox([small], x=600)
        run(cast, 14)
        half = fox.grab_box()[0]
        self.assertTrue(fox.x + half <= small["x"] or fox.x - half >= small["x"] + small["w"], fox.x)

    def test_a_window_the_width_of_the_floor_it_goes_to_the_side_of_the_page_clear_of_the_words(self):
        whole = {"id": 24, "x": 68, "y": 22, "w": 1208, "h": 647}   # (live mode's browser: dock on its left, the hearth's corner right)
        cast, fox = self.fox([whole], x=420)
        fox.left = 42   # (the dock's rail: as far left as it goes is 100)
        run(cast, 14)
        side = min(whole["w"] * 0.18, 240)
        half = fox.grab_box()[0]
        self.assertTrue(fox.x + half <= whole["x"] + side + 1 or fox.x - half >= whole["x"] + whole["w"] - side - 1, fox.x)
        self.assertGreaterEqual(fox.x, 100)

    def test_not_on_a_childs_desk_nor_asleep_nor_with_something_to_say(self):
        cast, fox = self.fox([self.PAGE])
        cast.kid = True
        run(cast, 14)
        self.assertEqual(fox.x, 600)
        cast.kid, fox.anim, fox._nap_minded = False, "sleep", True   # (asleep a while already: let a sleeper lie)
        run(cast, 14)
        self.assertEqual(fox.x, 600)

    def test_curling_up_in_front_of_the_page_it_goes_to_sleep_by_the_fire(self):
        cast, fox = self.fox([self.PAGE])
        cast.hearth, cast.dock = True, True
        fox.anim = "sleep"
        run(cast, 0.5)
        self.assertTrue(fox.motions, "off at once, before it settles")
        run(cast, 12)
        fire = cast.hearth_box()
        self.assertLess(abs(fox.x - (fire[0] - fox.grab_box()[0] - 4)), 3, fox.x)
        self.assertEqual(fox.anim, "sleep")

    def test_clear_of_windows_it_stays_where_it_is(self):
        cast, fox = self.fox([{"id": 23, "x": 100, "y": 40, "w": 1080, "h": 400}])   # (the window ends above its head)
        run(cast, 14)
        self.assertEqual(fox.x, 600)


class Reflexes(unittest.TestCase):
    def fox(self, cast):
        fox = cast.actor("fox")
        fox.alive, fox.height = Liveliness(), 120
        fox.motions.clear()
        fox.place(600, cast.size[1])   # (stood on the ground in the middle, not still walking in)
        run(cast, 0.5)
        return fox

    def test_a_new_window_has_its_eyes_and_an_ear_before_any_thought(self):
        cast = make()
        fox = self.fox(cast)
        cast.reflex("new", {"id": 12, "x": 900, "y": 100, "w": 300, "h": 200, "app": "foot"})
        self.assertIsNotNone(fox.look_at)
        self.assertEqual(fox.look_at[:2], (1050, 100 + 200 / 3))
        self.assertTrue(fox.alive.flicks)
        run(cast, 1 / 60)
        self.assertIsNotNone(fox.watching)

    def test_something_new_behind_it_turns_it_round(self):
        cast = make()
        fox = self.fox(cast)
        fox.facing = 1
        cast.reflex("new", {"id": 12, "x": 0, "y": 100, "w": 50, "h": 200, "app": "foot"})
        self.assertEqual(fox.facing, -1)

    def test_asleep_only_an_ear_hears_it(self):
        cast = make()
        fox = self.fox(cast)
        fox.anim = "sleep"
        cast.reflex("new", {"id": 12, "x": 900, "y": 100, "w": 300, "h": 200, "app": "foot"})
        self.assertIsNone(fox.look_at)
        self.assertTrue(fox.alive.flicks)

    def test_a_window_not_placed_yet_is_looked_at_once_the_world_has_it(self):
        cast = make()
        fox = self.fox(cast)
        cast.reflex("new", {"id": 12, "x": 0, "y": 0, "w": 0, "h": 0, "app": "foot"})
        self.assertIsNone(fox.look_at)
        send(cast, cmd="world", windows=[BACK, {"id": 12, "x": 900, "y": 100, "w": 300, "h": 200}])
        run(cast, 1 / 60)
        self.assertIsNotNone(fox.look_at)

    def test_sway_placing_the_new_window_a_moment_later_is_enough(self):
        cast = make()
        fox = self.fox(cast)
        cast.reflex("new", {"id": 12, "x": 0, "y": 0, "w": 0, "h": 0, "app": "foot"})
        cast.reflex("floating", {"id": 12, "x": 900, "y": 100, "w": 300, "h": 200, "app": "foot"})
        self.assertEqual(fox.look_at[:2], (1050, 100 + 200 / 3))
        self.assertEqual(cast._reflexes, [])

    def test_a_page_being_taken_in_keeps_its_eyes_when_focus_moves(self):
        cast = make()
        fox = self.fox(cast)
        fox.look_at = (10, 10, cast.t + 3)
        cast.reflex("focus", dict(BACK, app="foot"))
        self.assertEqual(fox.look_at[:2], (10, 10))

    def test_title_changes_flick_an_ear_at_most_every_two_seconds(self):
        cast = make()
        fox = self.fox(cast)
        cast.reflex("title", dict(BACK, app="foot"))
        cast.reflex("title", dict(BACK, app="foot"))
        self.assertEqual(len(fox.alive.flicks), 1)

    def test_its_own_windows_are_not_news(self):
        cast = make()
        fox = self.fox(cast)
        cast.reflex("new", {"id": 13, "x": 900, "y": 100, "w": 300, "h": 200, "app": "characteros-den"})
        self.assertIsNone(fox.look_at)

    def test_sways_window_reads_as_the_worlds(self):
        container = {"id": 4, "rect": {"x": 10, "y": 40, "width": 300, "height": 200}, "deco_rect": {"height": 24},
                     "app_id": None, "window_properties": {"class": "Chromium"}}
        self.assertEqual(reflex_window(container), {"id": 4, "x": 10, "y": 16, "w": 300, "h": 224, "app": "Chromium"})

    def test_an_ear_flick_shows_in_what_it_draws(self):
        alive = Liveliness()
        alive.prick(5.0, 1, twice=True)
        self.assertEqual(alive.options(5.1)["earR"], 0.4)
        self.assertEqual(alive.options(5.4)["earR"], 0)
        self.assertEqual(alive.options(5.6)["earR"], 0.4)


class DaemonWakes(unittest.TestCase):
    """The daemon's loop is woken by the compositor, not left to its once-a-second poll."""

    def test_a_window_event_wakes_the_loop_and_a_burst_wakes_it_twice_at_most(self):
        import queue
        import time
        from chard.daemon import WAKE_GAP, stirred_by
        happened = queue.Queue()
        stirred = stirred_by(happened)
        stirred("window", {"change": "move"})
        self.assertTrue(happened.empty())          # (a window dragged about is the world's business)
        for _ in range(20):
            stirred("window", {"change": "title"})
        self.assertEqual(happened.qsize(), 1)      # at once...
        time.sleep(WAKE_GAP + 0.1)
        self.assertEqual(happened.qsize(), 2)      # ...and once more at the end, for its last word
        self.assertEqual(happened.get(), ("wake", None))


if __name__ == "__main__":
    unittest.main()
