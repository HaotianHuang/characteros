"""What the Fox took in, as Markdown to copy: by the hour, day, week or all time (chard/context.py)."""
import json
import tempfile
import time
import unittest
from pathlib import Path

from chard.context import export, turns
from chard.interests import Interests
from chard.library import Library
from chard.memory import Memory
from chard.notebook import Notebook

NOW = time.mktime((2026, 11, 25, 19, 0, 0, 0, 0, -1))
HOUR, DAY = 3600, 86400

PAGE = "In that Empire, the Art of Cartography attained such Perfection that the map of a single Province occupied the " * 40


def row(ago, who, action, **args):
    return {"ts": NOW - ago, "character": who, "action": action, "args": args, "allowed": True, "undo": None}


def a_question(ago, what, first, then, given):
    sent = {"observed": given}
    return [row(ago, "user", "asked_fox", words=len(what.split())),
            row(ago - 0.1, "fox", "pilot_job", what=what, mode="ask", resumed=False),
            row(ago - 0.2, "fox", "reading_for_a_turn", took_in=["the page (2.1k words)", "your words"]),
            row(ago - 1, "fox", "first_word", sent_to_cloud=sent, reply=json.dumps({"say": first, "settled": False}),
                spoke=True, settled=False),
            row(ago - 4, "fox", "pilot_think", sent_to_cloud={"observed": {"they_said": what, "page": "a later look"}},
                reply=json.dumps({"say": then, "do": "point"})),
            row(ago - 4.1, "fox", "lead", to="the map of a single Province", at=[10, 20]),
            row(ago - 5, "fox", "turn_step", do="point", say=then, ok=True, more=False),
            row(ago - 5.1, "fox", "pilot_finished", what=what, steps=1, why="")]


class WhatTheFoxTookIn(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.state = Path(self.dir.name)
        rows = (a_question(3 * DAY, "what was the week about", "Maps, mostly.", "Mostly Borges and maps.",
                           {"they_said": "what was the week about"})
                + [row(2 * HOUR, "user", "goal_set", what="essay due tonight"),
                   row(50 * 60, "fox", "took_in", page="On Exactitude in Science", host="example.org", made_of_it="reading"),
                   row(49 * 60, "fox", "took_in", page="On Exactitude in Science", host="example.org", made_of_it="reading"),
                   row(45 * 60, "fox", "took_in", page="Home / X", held_them="Bo Ren @Bosefina I've been interviewing my dad",
                       made_of_it="that's hard"),
                   row(44 * 60, "fox", "saw_here", page="Home / X", what="Coinvo: Thomas Markle indicted", saw="A man outside a courthouse.",
                       ms=5012),
                   row(43 * 60, "user", "gaze_on")]
                + a_question(30 * 60, "what's the best part of this article", "The map that outlives the land.",
                             "The Carroll bit: the map so exact they used the country itself.",
                             {"they_said": "what's the best part of this article", "in_the_browser": {"page": {
                              "title": "On Exactitude in Science"}, "on_their_screen_now": [PAGE]}}))
        (self.state / "journal.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        at = [NOW - 50 * 60]
        notebook = Notebook(self.state / "notebook.jsonl", clock=lambda: at[0])
        notebook.add("read", "On Exactitude in Science", url="https://example.org/map")
        at[0] = NOW - 30 * 60
        notebook.add("owl", "The map that outlives the land. The Carroll bit: the map so exact they used the country itself.")
        notebook.add("you", "i think the map is the joke")
        at[0] = NOW - 5 * DAY
        notebook.add("read", "The Library of Babel", url="https://example.org/babel")
        library = Library(self.state / "library.db", clock=lambda: NOW - 50 * 60)
        library.file_away("read", "On Exactitude in Science", "https://example.org/map", PAGE)
        library.file_away("held", "Home / X", "held:x.com:1f947ae3", "Bo Ren @Bosefina I've been interviewing my dad every "
                          "week to build out an AI dadbot (on Home / X, x.com: stayed on it 24 seconds)")
        library.file_away("searched", '"Thomas Markle"', "searched:29903f7f", 'they searched x.com for: "Thomas Markle"')
        Memory(self.state / "memory.db", "fox").note("likes: Borges")
        interests = Interests(self.state / "interests.json")
        interests.add(app="web", host="example.org", seconds=1200)

    def test_the_past_hour_is_what_happened_in_order_with_what_it_had_before_it(self):
        text = export("hour", self.state, now=NOW)
        self.assertTrue(text.startswith("# What the Fox took in: the past hour"))
        self.assertIn("1 question asked; 1 pages read into the notebook", text)
        story = text.split("## What happened, in order")[1].split("## In its library")[0]
        read = story.index("You read: **On Exactitude in Science** <https://example.org/map>")
        took = story.index("On **On Exactitude in Science** (example.org); the Fox made of it: reading")
        asked = story.index("You asked the Fox: “what's the best part of this article”")
        self.assertLess(took, asked)
        self.assertLess(read, asked)
        self.assertEqual(story.count("the Fox made of it: reading"), 1, "the same page taken in again is told once")
        self.assertIn("  - at once: “The map that outlives the land.”", story)
        self.assertIn("  - then: “The Carroll bit: the map so exact they used the country itself.”", story)
        self.assertIn("  - it pointed at “the map of a single Province”", story)
        self.assertNotIn("It said:", story, "what it said is there once, as the answer, not again from the notebook")
        self.assertIn("You said: “i think the map is the joke”", story)
        self.assertNotIn("week about", text, "three days ago is not the past hour")
        self.assertNotIn("Library of Babel", text)
        self.assertNotIn("essay due tonight", text, "nor is a goal set two hours ago")
        self.assertIn("On **Home / X**, what held you there: “Bo Ren @Bosefina I've been interviewing my dad”; the Fox made of it: "
                      "that's hard", story)
        self.assertIn("The Fox looked at the pictures in a post that held you (“Coinvo: Thomas Markle indicted”), on this computer, "
                      "and saw: “A man outside a courthouse.”", story)
        self.assertIn("The Mac's camera began following where your eyes were", story)
        shelf = text.split("## In its library")[1].split("## What it had")[0]
        self.assertIn("You read **On Exactitude in Science** <https://example.org/map>", shelf)
        self.assertIn("Held you: “Bo Ren @Bosefina I've been interviewing my dad every week to build out an AI dadbot (on Home / X, "
                      "x.com: stayed on it 24 seconds)”", shelf, "what held them, in its own words, not the page's title")
        self.assertIn('You searched for **"Thomas Markle"** (on x.com)', shelf)
        self.assertNotIn("held:x.com", shelf)
        given = text.split("## What it had in front of it each time you asked")[1]
        self.assertIn("It took in: the page (2.1k words), your words", given)
        self.assertIn('"title": "On Exactitude in Science"', given, "what went with the first word: the fullest look")
        self.assertNotIn("a later look", given)
        self.assertLess(len(given), 4000, "the page's words are shortened")
        self.assertIn("```json", given)

    def test_longer_spans_reach_further_back_and_brief_leaves_out_what_was_sent(self):
        day = export("day", self.state, now=NOW)
        self.assertIn("essay due tonight", day)
        self.assertNotIn("week about", day)
        week = export("week", self.state, now=NOW)
        self.assertIn("what was the week about", week)
        self.assertIn("Library of Babel", week)
        self.assertIn("2 questions asked", week)
        everything = export("all", self.state, now=NOW)
        self.assertIn("all time", everything.splitlines()[0])
        self.assertIn("from the beginning", everything.lower())
        self.assertIn("Borges", everything.split("## What it knows about you")[1])
        brief = export("all", self.state, now=NOW, brief=True)
        self.assertNotIn("What it had in front of it", brief)
        self.assertLess(len(brief), len(everything))
        self.assertIn("“Mostly Borges and maps.”", brief)

    def test_nothing_kept_is_said_plainly(self):
        empty = Path(self.dir.name) / "empty"
        empty.mkdir()
        text = export("day", empty, now=NOW)
        self.assertIn("0 questions asked", text)
        self.assertIn("Nothing was kept from this time.", text)
        (empty / "journal.jsonl").write_text("not json\n{}\n")
        self.assertIn("Nothing was kept", export("all", empty, now=NOW))

    def test_a_turn_is_its_question_with_what_it_said_and_did(self):
        rows = a_question(10, "how big do they get?", "", "Up to 90 cm, plus the tail.", {"they_said": "x"})
        rows.insert(3, row(9.5, "fox", "open_page", address="https://example.org/foxes"))
        rows.insert(3, row(9.4, "sage", "turn_step", do="answer", say="not the Fox's"))
        rows[3 + 2]["args"]["spoke"] = False
        found = turns(rows)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["first"], "", "a first word not spoken is not told")
        self.assertEqual(found[0]["said"], ["Up to 90 cm, plus the tail."])
        self.assertEqual(found[0]["did"], ["opened https://example.org/foxes", "pointed at “the map of a single Province”"])
        self.assertEqual(found[0]["given"], {"they_said": "x"})


if __name__ == "__main__":
    unittest.main()
