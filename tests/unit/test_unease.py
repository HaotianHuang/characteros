"""How they seem, from their hands (chard/unease.py, measured by extension/sense.js): frustrated,
confused or lost; up at once, held, easing back; told to the Fox once, and never of its own doing."""
import json
import tempfile
import unittest
from pathlib import Path

from chard.context import moment
from chard.rewind import Rewind, snapshot
from chard.sense import Sense
from chard.unease import ALERT, Unease, judge

ROOT = Path(__file__).resolve().parents[2]


class Judging(unittest.TestCase):
    def test_nothing_is_neutral(self):
        self.assertEqual(judge({}), ("neutral", 0.0, ""))
        self.assertEqual(judge({"same_spot": 2, "shake": 3, "resting": True})[0], "neutral", "a double press, a little wobble: nothing")

    def test_pressing_what_cannot_be_pressed_is_frustrated(self):
        mood, strength, why = judge({"disabled": 2, "label": "Pay now"})
        self.assertEqual(mood, "frustrated")
        self.assertGreaterEqual(strength, ALERT)
        self.assertIn("“Pay now”, which can't be pressed, 2 times", why)

    def test_more_signs_of_the_same_are_surer_but_never_certain(self):
        one = judge({"same_spot": 3})[1]
        three = judge({"same_spot": 6, "shake": 8, "disabled": 3, "on_nothing": 4, "sent_again": True})[1]
        self.assertGreater(three, one)
        self.assertLessEqual(three, 0.95)

    def test_circling_and_hovering_are_confused_scrolling_back_is_lost(self):
        self.assertEqual(judge({"circling": 2.0})[0], "confused")
        self.assertIn("“Settings”", judge({"hovering": 4, "label": "Settings"})[2])
        self.assertEqual(judge({"scroll_back": 5})[0], "lost")
        self.assertEqual(judge({"sections": 5, "other_presses": 0})[0], "lost")
        self.assertEqual(judge({"sections": 5, "other_presses": 4})[0], "neutral", "opening sections while doing things: just reading")

    def test_the_strongest_mood_wins(self):
        self.assertEqual(judge({"hovering": 4, "same_spot": 5})[0], "frustrated")


class Smoothing(unittest.TestCase):
    def test_up_at_once_held_a_second_then_easing_back(self):
        u = Unease()
        self.assertTrue(u.take({"same_spot": 5}, 100.0), "crossing the line: worth noticing")
        self.assertEqual(u.level(100.0), 0.9)
        u.take({}, 100.5)
        self.assertEqual(u.level(100.9), 0.9, "held")
        self.assertLess(u.level(103.0), 0.9)
        self.assertAlmostEqual(u.level(103.5), 0.45, places=2)   # (half, 2.5 s after the hold that began at the last sign)
        self.assertIsNone(u.reading(120.0))

    def test_more_slowly_while_the_pointer_rests(self):
        moving, resting = Unease(), Unease()
        moving.take({"same_spot": 5}, 0.0)
        resting.take({"same_spot": 5}, 0.0)
        moving.take({}, 0.5)
        resting.take({"resting": True}, 0.5)
        self.assertGreater(resting.level(6.0), moving.level(6.0) * 2)

    def test_a_weaker_other_mood_does_not_take_over_a_strong_one(self):
        u = Unease()
        u.take({"disabled": 1, "label": "Send"}, 0.0)
        u.take({"hovering": 4, "label": "Help"}, 0.5)
        self.assertEqual(u.reading(0.6)["mood"], "frustrated")
        self.assertEqual(u.reading(0.6)["about"], "Send")

    def test_told_once_a_minute_at_most(self):
        u = Unease()
        told = []
        for n in range(200):   # (two minutes of pressing the same spot, measured every second, with a lull every 20)
            told.append(u.take({} if n % 20 > 14 else {"same_spot": 5}, float(n)))
        self.assertLessEqual(told.count(True), 4)
        self.assertGreaterEqual(told.count(True), 3)


def page_event(kind, at, **fields):
    return dict({"kind": kind, "tab": 1, "active": True, "url": "https://app.example.com/projects/new", "title": "New project",
                 "t": at * 1000}, **fields)


class InTheSense(unittest.TestCase):
    def setUp(self):
        self.clock = [1000.0]
        self.fox = [False]
        self.sense = Sense(clock=lambda: self.clock[0])
        self.sense.fox_at_work = lambda: self.fox[0]

    def test_stuck_is_signalled_once_with_where_and_known_when_they_ask(self):
        for n in range(4):
            self.sense.ingest([page_event("unease", self.clock[0], signals={"disabled": 2, "label": "Pay now", "at": [0.7, 0.8]})])
            self.clock[0] += 1
        stuck = [s for s in self.sense.signals() if s["type"] == "page.stuck"]
        self.assertEqual(len(stuck), 1)
        self.assertEqual((stuck[0]["mood"], stuck[0]["what"], stuck[0]["top"], stuck[0]["fox"]), ("frustrated", "Pay now", 0.8, False))
        seem = self.sense.context()["how_they_seem"]
        self.assertEqual((seem["mood"], seem["about"]), ("frustrated", "Pay now"))
        self.clock[0] += 60
        self.assertNotIn("how_they_seem", self.sense.context(), "a minute on, calm: gone")

    def test_a_private_page_is_not_read_at_all(self):
        self.sense.ingest([dict(page_event("unease", self.clock[0], signals={"same_spot": 6}), url="https://shop.example.com/checkout")])
        self.assertEqual(self.sense.signals(), [])

    def test_never_of_the_fox_s_own_doing(self):
        self.fox[0] = True
        self.sense.ingest([page_event("unease", self.clock[0], signals={"same_spot": 6})])
        self.assertEqual([s for s in self.sense.signals() if s["type"] == "page.stuck"], [])
        self.assertNotIn("how_they_seem", self.sense.context() or {})

    def test_on_tape_and_in_a_moment(self):
        self.sense.ingest([page_event("unease", self.clock[0], signals={"scroll_back": 5})])
        shot = snapshot(self.sense.context())
        self.assertEqual(shot["seemed"], "lost: scrolled back and forth, pressing nothing")

        state = Path(tempfile.mkdtemp())
        Rewind(state / "rewind.jsonl", clock=lambda: self.clock[0]).record(self.sense.context())
        text = moment(self.clock[0], state=state, now=self.clock[0] + 60)
        self.assertIn("- You seemed lost (you scrolled back and forth, pressing nothing)", text)


class TheFox(unittest.TestCase):
    def test_a_quiet_reflex_no_words(self):
        rules = [r for r in json.loads((ROOT / "characters/fox/rules.json").read_text()) if r.get("on") == "page.stuck"]
        self.assertEqual(len(rules), 1)
        self.assertFalse(any("say" in step or "speak" in step for step in rules[0]["do"]))

    def test_the_page_measures_without_what_is_typed(self):
        js = (ROOT / "extension/sense.js").read_text()
        part = js[js.index("how they seem"):js.index("their own pencil")]
        self.assertIn('send("unease"', part)
        for line in part.splitlines():   # (values only hashed, to tell a form sent again as it was)
            if ".value" in line:
                self.assertIn("sum = (sum * 31", line)


if __name__ == "__main__":
    unittest.main()
