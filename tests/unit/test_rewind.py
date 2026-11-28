"""Any moment rebuilt: what was in front of them in the browser, kept a week (chard/rewind.py), and
the moment as Markdown with what happened around it (chard/context.py moment())."""
import json
import tempfile
import time
import unittest
from pathlib import Path

from chard.context import moment, when
from chard.library import Library
from chard.remembered import Remembered
from chard.rewind import KEEP, Rewind, snapshot

NOW = time.mktime((2026, 11, 25, 20, 30, 0, 0, 0, -1))


def known(title, screen, eyes="", held=(), url="https://x.com/home"):
    return {"page": {"title": title, "url": url, "minutes_here": 2, "how_far_down_percent": 30}, "on_their_screen_now": list(screen),
            "under_their_eyes": eyes, "under_their_pointer": "", "what_held_them_here": [{"what": h, "seconds": 24} for h in held],
            "selected": "", "typing_here": "", "videos": [], "earlier_pages": [{"title": "not on tape"}]}


class OnTape(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.clock = [NOW - 3600]
        self.rewind = Rewind(self.dir / "rewind.jsonl", clock=lambda: self.clock[0])

    def test_only_what_was_in_front_of_them_and_only_when_it_changed(self):
        shot = snapshot(known("Home / X", ["Bo Ren: my dad"], eyes="Bo Ren: my dad"))
        self.assertEqual(shot["title"], "Home / X")
        self.assertNotIn("earlier_pages", shot)
        self.assertNotIn("pointer", shot, "nothing empty is kept")
        self.assertTrue(self.rewind.record(known("Home / X", ["Bo Ren: my dad"])))
        self.clock[0] += 15
        self.assertFalse(self.rewind.record(known("Home / X", ["Bo Ren: my dad"])), "the same again is not kept again")
        self.assertFalse(self.rewind.record({}))
        self.assertFalse(self.rewind.record({"page": {"title": ""}}))
        self.clock[0] += 15
        self.assertTrue(self.rewind.record(known("Home / X", ["signüll: 8 tech facts"])))
        self.assertEqual(self.rewind.span()[2], 2)
        self.assertEqual(self.rewind.seen_at(), self.clock[0])
        self.clock[0] += 400
        self.assertTrue(self.rewind.record(known("Home / X", ["signüll: 8 tech facts"])), "left as it was: kept again now and then")
        self.assertEqual(self.rewind.at(self.clock[0] + 500)["screen"], ["signüll: 8 tech facts"])

    def test_a_moment_is_what_was_last_on_tape_before_it_not_long_before(self):
        self.rewind.record(known("Home / X", ["Bo Ren"]))
        self.clock[0] += 120
        self.rewind.record(known("Thomas Markle - Search / X", ["Coinvo: indicted"]))
        self.assertEqual(self.rewind.at(NOW - 3600 + 60)["title"], "Home / X")
        self.assertEqual(self.rewind.at(NOW - 3600 + 300)["title"], "Thomas Markle - Search / X")
        self.assertIsNone(self.rewind.at(NOW - 3600 - 10), "nothing before the first")
        self.assertIsNone(self.rewind.at(NOW), "nor long after the last: the browser was not in front")

    def test_a_week_is_kept_and_a_stay_or_all_of_it_can_be_taken_out(self):
        self.rewind.record(known("Old page", ["old"]))
        self.clock[0] += KEEP + 7200
        self.rewind.record(known("Home / X", ["Bo Ren"]))
        self.clock[0] += 15
        self.rewind.record(known("Home / X", ["signüll"]))
        self.assertEqual([v[2] for v in self.rewind.visits()], ["Home / X"], "older than a week: let go")
        first, last, title, n = self.rewind.visits()[0]
        self.assertEqual(n, 2)
        self.assertEqual(self.rewind.remove(first, last), 2)
        self.assertIsNone(self.rewind.span())
        self.rewind.record(known("Home / X", ["again"]))
        self.rewind.wipe()
        self.assertFalse((self.dir / "rewind.jsonl").exists())


class Rebuilt(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        clock = [NOW - 14 * 60]
        rewind = Rewind(self.state / "rewind.jsonl", clock=lambda: clock[0])
        rewind.record(known("Home / X", ["Bo Ren: interviewing my dad every week to build an AI dadbot"],
                            eyes="Bo Ren: interviewing my dad every week to build an AI dadbot",
                            held=["Bo Ren: interviewing my dad every week to build an AI dadbot"]))
        clock[0] = NOW - 8 * 60
        rewind.record(known("Thomas Markle - Search / X", ["Coinvo: Thomas Markle indicted on two counts"],
                            url="https://x.com/search?q=Thomas+Markle"))
        rows = [{"ts": NOW - 9 * 60, "character": "user", "action": "goal_set", "args": {"what": "essay due tonight"}},
                {"ts": NOW - 7 * 60, "character": "fox", "action": "saw_here",
                 "args": {"what": "Coinvo: Thomas Markle indicted", "saw": "A man outside a courthouse.", "ms": 5000}},
                {"ts": NOW - 2 * 60, "character": "user", "action": "launch", "args": {"app": "files"}},
                {"ts": NOW - 40 * 60, "character": "user", "action": "launch", "args": {"app": "terminal"}}]
        (self.state / "journal.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        Library(self.state / "library.db", clock=lambda: NOW - 7 * 60).file_away(
            "held", "Thomas Markle - Search / X", "https://x.com/Coinvo/status/1",
            "Coinvo: Thomas Markle indicted [picture: A man outside a courthouse. (as the Fox saw it)] (on x.com: stayed on it 22 seconds)")

    def test_the_moment_is_the_screen_then_and_what_happened_around_it(self):
        text = moment(NOW - 5 * 60, self.state, now=NOW)
        self.assertTrue(text.startswith("# What was in front of you at "))
        screen = text.split("## On the screen")[1].split("## ")[0]
        self.assertIn("**Thomas Markle - Search / X** <https://x.com/search?q=Thomas+Markle>, 30% of the way down", screen)
        self.assertIn("> Coinvo: Thomas Markle indicted on two counts", screen)
        self.assertIn("## The pages before it", text)
        before = text.split("## In the ten minutes before")[1].split("## In the five minutes after")[0]
        self.assertIn("You set a goal: “essay due tonight”", before)
        self.assertIn("saw: “A man outside a courthouse.”", before)
        after = text.split("## In the five minutes after")[1]
        self.assertIn("You opened", after)
        self.assertNotIn("terminal", text.lower(), "forty minutes before is not this moment")
        self.assertIn("Held you: “Coinvo: Thomas Markle indicted [picture: A man outside a courthouse.", text)

    def test_their_eyes_and_what_held_them_are_there_when_they_were(self):
        text = moment(NOW - 13 * 60, self.state, now=NOW)
        self.assertIn("- Your eyes were on: “Bo Ren: interviewing my dad", text)
        self.assertIn("- What had held you there: “Bo Ren", text)

    def test_a_moment_nothing_was_kept_from_says_so(self):
        text = moment(NOW - 3 * 86400, self.state, now=NOW)
        self.assertIn("Nothing was kept from the browser then", text)
        self.assertIn("Nothing kept.", text)

    def test_it_is_on_the_memory_page_to_see_and_take_back(self):
        kept = Remembered([("fox", "The Fox")])
        kept.state = self.state
        section = next(s for s in kept.sections() if s["key"] == "rewind")
        self.assertEqual([i["text"] for i in section["items"]], ["Thomas Markle - Search / X", "Home / X"])
        self.assertTrue(kept.remove("rewind", section["items"][0]["id"]))
        self.assertEqual(len(next(s for s in kept.sections() if s["key"] == "rewind")["items"]), 1)
        self.assertIn("Rebuild and copy", kept.page("t"))
        self.assertIn("What was in front of you at", kept.moment(NOW - 13 * 60))
        kept.clear("rewind")
        self.assertEqual(next(s for s in kept.sections() if s["key"] == "rewind")["items"], [])


class SaidAsATime(unittest.TestCase):
    def test_words_for_a_moment(self):
        self.assertEqual(when("20:15", now=NOW), NOW - 15 * 60)
        self.assertEqual(when("8:15pm", now=NOW), NOW - 15 * 60)
        self.assertEqual(when("8pm", now=NOW), NOW - 30 * 60)
        self.assertEqual(when("30m ago", now=NOW), NOW - 30 * 60)
        self.assertEqual(when("2h", now=NOW), NOW - 7200)
        self.assertEqual(when("yesterday 20:30", now=NOW), NOW - 86400)
        self.assertEqual(when("21:00", now=NOW), NOW + 30 * 60 - 86400, "a time not come yet today: yesterday's")
        self.assertEqual(when(str(NOW), now=NOW), NOW)
        self.assertIsNone(when("teatime", now=NOW))
        self.assertIsNone(when("25:00", now=NOW))


if __name__ == "__main__":
    unittest.main()
