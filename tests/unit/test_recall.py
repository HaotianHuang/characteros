"""Act III, recall: a page from their own reading opens at the very words, lit up."""
import unittest

from chard.library import Library, at_words, landing_words

HERONS = ("Grey herons stand for an hour in the shallows. What they remember of a good spot is the strange part: "
          "a heron will come back to the same bend of a river years later, as if the place were written into it.")


class Landing(unittest.TestCase):
    def test_the_run_of_words_that_bears_most_on_what_they_said(self):
        words = landing_words(HERONS, "that thing about herons and memory, coming back to the same place")
        self.assertIn("heron will come back", words)
        self.assertTrue(4 <= len(words.split()) <= 7, words)
        self.assertIn(words, HERONS)

    def test_nothing_in_common_is_nowhere_in_particular(self):
        self.assertEqual(landing_words(HERONS, "quarterly tax returns"), "")

    def test_never_across_the_gaps_in_a_snippet(self):
        words = landing_words("herons remember ... the river bend", "herons river bend")
        self.assertNotIn("...", words)

    def test_from_a_kept_page(self):
        shelf = Library()
        shelf.file_away("read", "Birds that remember", "https://example.org/herons", HERONS)
        hit = shelf.search("herons memory place")[0]
        self.assertTrue(landing_words(hit["passage"], "herons memory place"))


class Address(unittest.TestCase):
    def test_a_web_page_opens_at_the_words(self):
        self.assertEqual(at_words("https://example.org/herons", "same bend of a river"),
                         "https://example.org/herons#:~:text=same%20bend%20of%20a%20river")

    def test_dashes_commas_and_ampersands_are_written_out(self):
        url = at_words("https://e.org/a", "well-known, salt & pepper")
        self.assertTrue(url.endswith("text=well%2Dknown%2C%20salt%20%26%20pepper"), url)

    def test_a_long_passage_by_its_first_and_last_words(self):
        url = at_words("https://e.org/a", "a heron will come back to the same bend of a river")
        self.assertTrue(url.endswith("text=a%20heron%20will%20come,bend%20of%20a%20river"), url)

    def test_its_own_place_in_the_page_is_kept(self):
        self.assertEqual(at_words("https://e.org/a#notes", "herons"), "https://e.org/a#notes:~:text=herons")

    def test_not_a_web_page_or_no_words_leaves_it_alone(self):
        self.assertEqual(at_words("/home/me/notes.txt", "herons"), "/home/me/notes.txt")
        self.assertEqual(at_words("https://e.org/a", ""), "https://e.org/a")


if __name__ == "__main__":
    unittest.main()
