"""Act IV, the room has a mood: warmth toward midnight, dust, the drawer, deep focus, heavier feeds."""
import tempfile
import time
import unittest
from pathlib import Path

from chard.backend import Window
from chard.mood import DEEP_AFTER, DUST_AFTER, DUST_FULL, GLANCE, HEAVY_AFTER, SWEEP_GAP, Room, heaviness, warmth


def win(i, focused=False, app="foot", fullscreen=False):
    return Window(i, app, f"w{i}", 100 * i, 100, 400, 300, focused, 0, fullscreen)


class Warmth(unittest.TestCase):
    def test_none_by_day_full_by_midnight_gone_by_morning(self):
        self.assertEqual(warmth(15 * 60), 0.0)
        self.assertEqual(warmth(21 * 60), 0.0)
        self.assertTrue(0.1 < warmth(22 * 60 + 45) < 0.9)
        self.assertEqual(warmth(0), 1.0)
        self.assertEqual(warmth(3 * 60), 1.0)
        self.assertTrue(0 < warmth(5 * 60 + 45) < 1)
        self.assertEqual(warmth(7 * 60), 0.0)

    def test_it_only_ever_creeps(self):
        steps = [warmth(21 * 60 + 30 + m) for m in range(0, 151)]
        self.assertTrue(all(b >= a for a, b in zip(steps, steps[1:])))
        self.assertLess(max(b - a for a, b in zip(steps, steps[1:])), 0.02)

    def test_a_yawn_once_a_night(self):
        room = Room()
        self.assertFalse(room.late(21 * 60 + 40, "d1"))
        self.assertTrue(room.late(23 * 60, "d1"))
        self.assertFalse(room.late(23 * 60 + 30, "d1"))
        self.assertFalse(room.late(2 * 60, "d1"), "not after midnight: it is still the same night")
        self.assertTrue(room.late(23 * 60, "d2"))


class Dust(unittest.TestCase):
    def setUp(self):
        self.now = [1_000_000.0]
        self.room = Room(clock=lambda: self.now[0])

    def test_untouched_windows_gather_dust_and_in_front_shakes_it_off(self):
        self.room.see([win(1, focused=True), win(2)])
        self.now[0] += DUST_AFTER + (DUST_FULL - DUST_AFTER) / 2
        self.room.see([win(1, focused=True), win(2)])
        self.assertEqual(self.room.dust(), {2: 0.5})
        self.room.see([win(1), win(2, focused=True)])
        self.assertEqual(self.room.dust(), {})

    def test_away_is_not_touching(self):
        self.room.see([win(1, focused=True)])
        self.now[0] += DUST_FULL
        self.room.see([win(1, focused=True)], away=True)
        self.assertEqual(self.room.dust(), {1: 1.0})

    def test_swept_while_they_are_away_one_at_a_time_and_back_from_the_drawer(self):
        windows = [win(1, focused=True), win(2), win(3, app="characteros-notes"), win(4, fullscreen=True)]
        self.room.see(windows)
        self.now[0] += DUST_FULL + 1
        self.assertIsNone(self.room.to_sweep(windows, away=False), "never while they are here")
        found = self.room.to_sweep(windows, away=True)
        self.assertEqual(found.id, 2, "not the front one, not its own, not a film")
        self.room.swept(found)
        self.assertIsNone(self.room.to_sweep([win(1, focused=True), win(5)], away=True))
        self.now[0] += SWEEP_GAP + 1
        self.assertEqual(self.room.empty_drawer(), [2])
        self.assertEqual(self.room.drawer, [])

    def test_kept_across_a_restart(self):
        with tempfile.TemporaryDirectory() as d:
            room = Room(Path(d) / "room.json", clock=lambda: self.now[0])
            room.see([win(1, focused=True), win(2)])
            room.swept(win(2))
            again = Room(Path(d) / "room.json", clock=lambda: self.now[0])
            self.assertEqual([x["id"] for x in again.drawer], [2])
            self.assertIn(1, again.touched)


class Deep(unittest.TestCase):
    def setUp(self):
        self.now = [1_000_000.0]
        self.room = Room(clock=lambda: self.now[0])

    def stay(self, seconds, windows, **kw):
        end = self.now[0] + seconds
        while self.now[0] < end:
            self.now[0] += 1
            self.room.see(windows, **kw)

    def test_long_enough_in_one_window_and_the_rest_is_frosted(self):
        self.stay(DEEP_AFTER - 5, [win(1, focused=True), win(2)])
        self.assertIsNone(self.room.frosted())
        self.stay(10, [win(1, focused=True), win(2)])
        self.assertEqual(self.room.frosted(), 1)

    def test_a_glance_elsewhere_does_not_break_it_staying_there_does(self):
        self.stay(DEEP_AFTER + 1, [win(1, focused=True), win(2)])
        self.stay(GLANCE / 2, [win(1), win(2, focused=True)])
        self.assertIsNone(self.room.frosted(), "clear while they look")
        self.stay(2, [win(1, focused=True), win(2)])
        self.assertEqual(self.room.frosted(), 1, "back again: still deep")
        self.stay(GLANCE + 2, [win(1), win(2, focused=True)])
        self.stay(2, [win(1, focused=True), win(2)])
        self.assertIsNone(self.room.frosted(), "they moved on: it starts over")

    def test_what_they_glance_at_while_deep_stays_clear(self):
        three = lambda front: [win(i, focused=i == front) for i in (1, 2, 3)]
        self.stay(DEEP_AFTER + 1, three(1))
        self.assertEqual(self.room.kept_clear(), [])
        self.stay(5, three(2))
        self.stay(30, three(1))
        self.assertEqual((self.room.frosted(), self.room.kept_clear()), (1, [2]), "the paper beside it: clear; the rest frosted")

    def test_not_in_a_feed_not_alone_not_while_away(self):
        self.stay(DEEP_AFTER + 2, [win(1, focused=True), win(2)], feed=lambda w: True)
        self.assertIsNone(self.room.frosted())
        room = Room(clock=lambda: self.now[0])
        self.room = room
        self.stay(DEEP_AFTER + 2, [win(1, focused=True)])
        self.assertIsNone(self.room.frosted(), "nothing to frost")
        self.stay(DEEP_AFTER + 2, [win(1, focused=True), win(2)])
        self.stay(1, [win(1, focused=True), win(2)], away=True)
        self.assertIsNone(self.room.frosted())


class Heavy(unittest.TestCase):
    def test_counted_in_feeds_in_front_today(self):
        now = [time.mktime((2026, 11, 18, 12, 0, 0, 0, 0, -1))]   # (noon: the day does not turn over mid-test)
        room = Room(clock=lambda: now[0])
        for _ in range(int(HEAVY_AFTER) + 1200):
            now[0] += 1
            room.see([win(1, focused=True, app="chromium-browser"), win(2)], feed=lambda w: w.id == 1)
        self.assertTrue(0 < room.heavy() < 1)
        lie = room.to_lie_on(win(1, focused=True), True)
        self.assertEqual(lie.id, 1)
        self.assertIsNone(room.to_lie_on(win(1, focused=True), True), "not again so soon")
        before = room.feed_seconds
        for _ in range(100):
            now[0] += 1
            room.see([win(1), win(2, focused=True)], feed=lambda w: w.id == 1)
        self.assertEqual(room.feed_seconds, before, "not counted when the feed is not in front")

    def test_light_then_heavier(self):
        self.assertEqual(heaviness(0), 0.0)
        self.assertEqual(heaviness(HEAVY_AFTER), 0.0)
        self.assertTrue(0 < heaviness(HEAVY_AFTER + 1200) < 1)
        self.assertEqual(heaviness(10 * 3600), 1.0)


class Daemon(unittest.TestCase):
    """chard/daemon.feel_the_room: what goes to the overlay, the page and the characters."""
    def setUp(self):
        from chard.browser import FakeBrowser, Tab
        self.now = [time.mktime((2026, 11, 18, 12, 0, 0, 0, 0, -1))]
        self.room = Room(clock=lambda: self.now[0])
        self.link, self.Tab = FakeBrowser(), Tab
        self.sent, self.heard, self.asked, self.put = [], [], [], []
        self.link.request = lambda timeout, **cmd: self.asked.append(cmd)

        class Control:
            def _send(_, **cmd):
                self.sent.append(cmd)
                return {}

        class Backend:
            def put_away(_, window_id):
                self.put.append(window_id)

        class Journal:
            def record(*a):
                pass
        self.control, self.backend, self.journal = Control(), Backend(), Journal()
        self.mood_sent, self.heavy_sent = [None], {}

    def feel(self, windows, away=False, tab=None, minutes=15 * 60):
        from chard.daemon import feel_the_room
        feel_the_room(self.room, windows, away, tab, ("chromium-browser",), ("feed.example",), self.control, self.link,
                      self.backend, self.journal, self.heard.append, self.mood_sent, self.heavy_sent,
                      wall=lambda: minutes, sleep=lambda s: None)

    def test_the_mood_goes_to_the_overlay_when_it_changes(self):
        self.feel([win(1, focused=True), win(2)])
        self.feel([win(1, focused=True), win(2)])
        self.assertEqual(len([c for c in self.sent if c["cmd"] == "mood"]), 1)
        self.feel([win(1, focused=True), win(2)], minutes=23 * 60 + 30)
        self.assertGreater(self.sent[-1]["warm"], 0.5)
        self.assertIn({"type": "room.late"}, self.heard)

    def test_a_feed_scrolls_heavier_and_the_fox_lies_across_it(self):
        tab = self.Tab(7, "https://feed.example/home", "Home", True)
        for _ in range(int(HEAVY_AFTER) + 1300):
            self.now[0] += 1
            self.feel([win(1, focused=True, app="chromium-browser"), win(2)], tab=tab)
        import threading
        for t in threading.enumerate():
            if t is not threading.current_thread() and t.daemon:
                t.join(0.5)
        self.assertTrue(any(c.get("heavy_tab") == 7 and c["weight"] > 0 for c in self.asked), self.asked[-3:])
        self.assertEqual([e["type"] for e in self.heard if e["type"] == "room.heavy"], ["room.heavy"])

    def test_swept_into_the_drawer_while_they_are_away(self):
        self.feel([win(1, focused=True), win(2)])
        self.now[0] += DUST_FULL + 5
        self.feel([win(1, focused=True), win(2)], away=True)
        import threading
        for t in threading.enumerate():
            if t is not threading.current_thread() and t.daemon:
                t.join(1)
        self.assertEqual(self.put, [2])
        self.assertEqual([d["id"] for d in self.room.drawer], [2])
        self.assertEqual([e["window"].id for e in self.heard if e["type"] == "room.sweep"], [2])


if __name__ == "__main__":
    unittest.main()
