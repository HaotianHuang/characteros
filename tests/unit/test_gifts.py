"""Act III, gifts: once a day, something of their own reading that bears on a thread, from a while ago."""
import tempfile
import time
import unittest
from pathlib import Path

from chard.gifts import Gifts, line, pick
from chard.threads import find
from tests.unit.test_threads import DAY, NOW, library_of

FORGOTTEN_PAGE = ("Pigeons and herons both navigate by landmarks. A heron's memory of a river bend can outlast a season, "
                  "and it will return to the same place to fish.")


def a_library():
    return library_of([
        (70, "read", "Navigation in birds", "https://birds.example/navigation", FORGOTTEN_PAGE),
        (20, "read", "Herons of the Estuary", "https://birds.example/herons",
         "Grey herons return to the same feeding spots for years. Researchers think heron memory for places is "
         "spatial and long lasting, built on landmarks along a river."),
        (14, "searched", "do herons remember places", "searched:1", "they searched google.com for: do herons remember places"),
        (9, "read", "How animals remember places", "https://science.example/memory",
         "How animals remember places: the heron, the salmon and the homing pigeon each carry a memory of a route, "
         "a landmark map that lasts for years. Herons in particular revisit the same bends of a river."),
        (2, "wrote", "heron essay", "file:///home/dana/Documents/heron-essay.md",
         "Notes for my essay. Herons and memory: why does a heron come back to one bend of a river? Landmarks, "
         "spatial memory, and what a place means to an animal."),
        (1, "read", "Tax deadlines", "https://gov.example/tax",
         "Quarterly tax returns are due at the end of the month for small businesses with employees and contractors."),
    ])


class Pick(unittest.TestCase):
    def test_a_page_from_a_while_ago_that_bears_on_a_thread(self):
        library = a_library()
        threads = find(library, NOW)
        gift = pick(library, threads, now=NOW)
        self.assertIsNotNone(gift, [t["name"] for t in threads])
        self.assertEqual(gift["title"], "Navigation in birds")
        self.assertTrue(gift["link"].startswith("https://birds.example/navigation#:~:text="))
        self.assertEqual(line(gift), f"From {gift['when']}. For your herons and places thread.")

    def test_not_a_page_of_the_thread_itself_nor_one_given_before(self):
        library = a_library()
        threads = find(library, NOW)
        self.assertIsNone(pick(library, threads, given={"https://birds.example/navigation"}, now=NOW))


class OnceADay(unittest.TestCase):
    def test_once_a_day_not_before_ten(self):
        library = a_library()
        threads = find(library, NOW)
        clock = [time.mktime((2026, 11, 24, 8, 30, 0, 0, 0, -1))]
        with tempfile.TemporaryDirectory() as d:
            gifts = Gifts(Path(d) / "gifts.json", clock=lambda: clock[0])
            self.assertIsNone(gifts.bring(library, threads), "not before ten")
            clock[0] += 2 * 3600
            self.assertIsNotNone(gifts.bring(library, threads))
            self.assertFalse(gifts.due(), "once a day")
            clock[0] += DAY
            self.assertIsNone(gifts.bring(library, threads), "never the same page twice (and nothing else to bring)")
            self.assertEqual(len(Gifts(Path(d) / "gifts.json").given), 1)


if __name__ == "__main__":
    unittest.main()
