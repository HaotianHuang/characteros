"""Act III, threads: what they keep coming back to, found in the words of what they read, searched and wrote."""
import tempfile
import time
import unittest
from pathlib import Path

from chard.library import Library
from unittest import mock

from chard.threads import Desk, changed_mind, entries, find, terms_of, unrolled

DAY = 86400
NOW = time.mktime((2026, 11, 24, 12, 0, 0, 0, 0, -1))


def library_of(things):
    """[(days ago, kind, title, source, text)] filed away at those times."""
    at = [0.0]
    library = Library(clock=lambda: at[0])
    for ago, kind, title, source, text in things:
        at[0] = NOW - ago * DAY
        library.file_away(kind, title, source, text)
    return library


HERON_1 = ("Grey herons return to the same feeding spots for years. Researchers think heron memory for places is "
           "spatial and long lasting, built on landmarks along a river.")
HERON_2 = ("How animals remember places: the heron, the salmon and the homing pigeon each carry a memory of a route, "
           "a landmark map that lasts for years. Herons in particular revisit the same bends of a river.")
HERON_3 = ("Notes for my essay. Herons and memory: why does a heron come back to one bend of a river? Landmarks, "
           "spatial memory, and what a place means to an animal.")
TAX = "Quarterly tax returns are due at the end of the month for small businesses with employees and contractors."
CAKE = "Lemon drizzle cake: butter, sugar, eggs, flour and two lemons. Bake for forty five minutes in a moderate oven."
FOOTBALL = "The match ended in a draw after a late penalty, with the home side pressing for a winner in the final minutes."


class Find(unittest.TestCase):
    def setUp(self):
        self.library = library_of([
            (20, "read", "Herons of the Estuary", "https://birds.example/herons", HERON_1),
            (19, "read", "Lemon drizzle cake", "https://food.example/lemon", CAKE),
            (14, "searched", "do herons remember places", "searched:1", "they searched google.com for: do herons remember places"),
            (12, "read", "Tax deadlines", "https://gov.example/tax", TAX),
            (9, "read", "How animals remember places", "https://science.example/memory", HERON_2),
            (6, "read", "Match report", "https://sport.example/match", FOOTBALL),
            (2, "wrote", "heron essay", "file:///home/dana/Documents/heron-essay.md", HERON_3),
            (1, "read", "Lemon drizzle again", "https://food.example/lemon2", CAKE + " A second recipe, with yoghurt."),
        ])

    def test_the_thing_they_keep_circling(self):
        threads = find(self.library, NOW)
        self.assertEqual(len(threads), 1, [t["name"] for t in threads])
        heron = threads[0]
        self.assertIn("heron", heron["words"])
        self.assertGreaterEqual(heron["days"], 4)
        self.assertEqual([e["title"] for e in heron["entries"]],
                         ["Herons of the Estuary", "do herons remember places", "How animals remember places", "heron essay"])
        self.assertEqual([e["kind"] for e in heron["entries"]], ["read", "searched", "read", "wrote"])

    def test_each_thing_with_the_sentence_that_bears_on_it_and_a_link_to_it(self):
        first = find(self.library, NOW)[0]["entries"][0]
        self.assertTrue(first["said"])
        self.assertIn(first["said"].split()[0], HERON_1)
        self.assertTrue(first["link"].startswith("https://birds.example/herons#:~:text="), first["link"])

    def test_not_from_one_day_of_reading_however_much(self):
        library = library_of([(3, "read", f"Cake {n}", f"https://food.example/{n}", CAKE + f" Variation {n}.") for n in range(6)])
        self.assertEqual(find(library, NOW), [])

    def test_not_the_sites_own_name(self):
        library = library_of([(1, "read", "Birdwatch: herons", "https://www.birdwatch.org/herons",
                               "Birdwatch birdwatch birdwatch: the heron at the river, and the heron's memory of the river.")])
        self.assertNotIn("birdwatch", entries(library, NOW)[0]["terms"])
        self.assertIn("heron", entries(library, NOW)[0]["terms"])

    def test_plurals_are_one_word(self):
        self.assertIn("heron", terms_of("Herons", "herons heron studies"))
        self.assertIn("study", terms_of("Herons", "herons heron studies studies"))


class OnTheDesk(unittest.TestCase):
    def test_new_once_then_known_and_its_page(self):
        case = Find()
        case.setUp()
        with tempfile.TemporaryDirectory() as d:
            desk = Desk(Path(d) / "threads.json", clock=lambda: NOW)
            self.assertEqual(len(desk.look(case.library)), 1)
            self.assertEqual(desk.look(case.library), [], "known now: not new again")
            self.assertEqual(desk.on_desk()[0]["count"], 4)
            page = desk.page(desk.on_desk()[0]["id"]).read_text()
            self.assertIn("How animals remember places", page)
            self.assertIn("#:~:text=", page)
            again = Desk(Path(d) / "threads.json", clock=lambda: NOW)
            self.assertEqual(again.look(case.library), [], "remembered across a restart")

    def test_an_empty_desk_says_so(self):
        self.assertIn("No threads yet", unrolled([]))


class ChangedMind(unittest.TestCase):
    MIND = "You started by asking whether herons remember places; by the essay you were sure it is the landmarks they remember."

    def setUp(self):
        case = Find()
        case.setUp()
        self.library = case.library
        self.tmp = tempfile.TemporaryDirectory()
        self.desk = Desk(Path(self.tmp.name) / "threads.json", clock=lambda: NOW)
        self.desk.look(self.library)
        self.brain = mock.Mock(disabled=None, think=mock.Mock(return_value=f'"{self.MIND}"'))

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_once_from_the_thread_and_shown_on_its_page(self):
        journal = mock.Mock()
        self.assertEqual(self.desk.think_about(self.brain, "a fox", journal), 1)
        system, instruction, seen = self.brain.think.call_args[0][:3]
        self.assertIn("what changed in their thinking", system.lower())
        self.assertEqual([t["title"] for t in seen["things"]][-1], "heron essay")
        self.assertIn(self.MIND, self.desk.page().read_text().replace("&#x27;", "'"))
        self.assertEqual(journal.record.call_args[0][1], "thread_mind")
        self.assertIn("sent_to_cloud", journal.record.call_args[0][2])
        self.assertEqual(self.desk.think_about(self.brain, "a fox"), 0, "not again until the thread grows")
        self.assertEqual(self.brain.think.call_count, 1)
        again = Desk(self.desk.path, clock=lambda: NOW)
        self.assertEqual(again.unthought(), [], "remembered across a restart")

    def test_read_again_when_the_thread_grows(self):
        self.desk.think_about(self.brain)
        self.desk.threads[0]["entries"].append(dict(self.desk.threads[0]["entries"][-1], source="file:///second-draft.md"))
        self.assertEqual(len(self.desk.unthought()), 1)

    def test_without_a_mind_the_page_goes_without(self):
        self.assertEqual(changed_mind(None, self.desk.threads[0]), "")
        self.assertEqual(changed_mind(mock.Mock(disabled="no key"), self.desk.threads[0]), "")
        self.assertNotIn("What changed in your thinking", self.desk.page().read_text())


if __name__ == "__main__":
    unittest.main()
