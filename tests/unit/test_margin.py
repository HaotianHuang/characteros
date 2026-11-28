"""Act II, the Margin: pencil marks kept by page, back again next time, connections that are rare."""
import json
import tempfile
import time
import unittest
from pathlib import Path

from chard.browser import FakeBrowser as FakeLink, Tab
from chard.daemon import keep_their_note, most_read, on_margin, pencil_back, pencil_connection, read_longest
from chard.library import Library
from chard.margin import CONNECTIONS_A_DAY, Margin, anchor_words, connection, page_key, pencil_marks
from chard.pilot import parse_step

HERONS = ("Grey herons stand for an hour in the shallows. What they remember of a good spot is the strange part: a heron "
          "will come back to the same bend of a river years later, as if the place were written into it.")
SALMON = ("Salmon come back to the river they were born in, years later, finding the same stretch of gravel by its smell, "
          "as if the place were written into them.")


class Keys(unittest.TestCase):
    def test_the_same_page_however_you_get_there(self):
        self.assertEqual(page_key("https://www.example.org/notes/herons/?utm_source=x&fbclid=y#part"),
                         page_key("http://example.org/notes/herons"))

    def test_what_the_query_says_still_counts(self):
        self.assertNotEqual(page_key("https://news.site/item?id=1"), page_key("https://news.site/item?id=2"))


    def test_documents_whose_names_differ_after_a_hash_are_two_documents(self):
        self.assertNotEqual(page_key("/home/dana/Draft #1.docx"), page_key("/home/dana/Draft #2.docx"))
        self.assertEqual(page_key("/home/dana/Draft #1.docx"), "/home/dana/Draft #1.docx")

    def test_a_search_is_not_the_home_page(self):
        self.assertNotEqual(page_key("https://blog.example/?s=herons"), page_key("https://blog.example/"))


class Marks(unittest.TestCase):
    def test_kept_and_there_again_next_time(self):
        margin = Margin(clock=lambda: 1795000000.0)
        mark = margin.keep("https://example.org/herons#top", "a heron will come back", "the bit for the essay", who="you")
        again = margin.on("https://www.example.org/herons?utm_campaign=x")
        self.assertEqual([(m["id"], m["note"], m["who"]) for m in again], [(mark, "the bit for the essay", "you")])
        self.assertTrue(again[0]["when"])

    def test_the_same_words_again_rewrite_the_mark(self):
        margin = Margin()
        first = margin.keep("https://e.org/a", "same bend of a river", "one")
        second = margin.keep("https://e.org/a", "Same bend of a river", "two")
        self.assertEqual(first, second)
        self.assertEqual([m["note"] for m in margin.on("https://e.org/a")], ["two"])

    def test_its_note_by_the_same_words_goes_beside_theirs_never_over_it(self):
        margin = Margin()
        theirs = margin.keep("https://e.org/a", "same bend of a river", "mine, for the essay", who="you")
        its = margin.keep("https://e.org/a", "same bend of a river", "like the salmon", who="fox")
        self.assertNotEqual(theirs, its)
        self.assertEqual([(m["who"], m["note"]) for m in margin.on("https://e.org/a")],
                         [("you", "mine, for the essay"), ("fox", "like the salmon")])
        self.assertEqual(margin.find("https://e.org/a", "same bend of a river", who="you"), theirs)
        self.assertEqual(margin.find("https://e.org/a", "same bend of a river", who="fox"), its)

    def test_rubbed_out_is_gone_for_good(self):
        margin = Margin()
        mark = margin.keep("https://e.org/a", "same bend of a river", "one")
        self.assertTrue(margin.erase(mark))
        self.assertEqual(margin.on("https://e.org/a"), [])

    def test_what_the_page_script_is_given(self):
        margin = Margin(clock=lambda: 1795000000.0)
        margin.keep("https://e.org/a", "same bend of a river", "yes", who="you")
        drawn = pencil_marks(margin, "https://e.org/a")[0]
        self.assertTrue(drawn["by"].startswith("you, "))
        self.assertEqual(json.loads(json.dumps(drawn))["words"], "same bend of a river")


class Connections(unittest.TestCase):
    def setUp(self):
        self.now = [time.mktime((2026, 11, 18, 12, 0, 0, 0, 0, -1))]   # (noon: the day does not turn over mid-test)
        self.library = Library(clock=lambda: self.now[0] - 7 * 86400)
        self.library.file_away("read", "Field Notes - Herons", "https://fieldnotes.org/herons", HERONS + " " * 10)
        self.margin = Margin(clock=lambda: self.now[0])

    def test_a_paragraph_like_something_read_on_another_day(self):
        found = connection(self.library, self.margin, "https://fish.org/salmon", "Salmon", SALMON)
        self.assertIsNotNone(found)
        self.assertTrue(found["note"].startswith("like Field Notes, "), found["note"])
        self.assertTrue(found["link"].startswith("https://fieldnotes.org/herons#:~:text="), found["link"])
        self.assertEqual(found["words"], anchor_words(SALMON))

    def test_not_to_a_paragraph_repeated_word_for_word(self):
        self.assertIsNone(connection(self.library, self.margin, "https://fish.org/herons-again", "", HERONS))

    def test_not_to_another_page_of_the_same_site(self):
        self.assertIsNone(connection(self.library, self.margin, "https://blog.fieldnotes.org/salmon", "", SALMON))

    def test_never_to_the_same_page(self):
        self.assertIsNone(connection(self.library, self.margin, "https://fieldnotes.org/herons", "", HERONS))

    def test_not_for_a_paragraph_with_nothing_much_in_common(self):
        self.assertIsNone(connection(self.library, self.margin, "https://e.org/tax",
                                     "", "Quarterly tax returns are due at the end of the month for most small businesses."))

    def test_rare_one_a_page_a_few_a_day_and_not_too_close_together(self):
        found = connection(self.library, self.margin, "https://fish.org/salmon", "", SALMON)
        self.margin.keep("https://fish.org/salmon", found["words"], found["note"], kind="connection", link=found["link"])
        self.now[0] += 3600
        self.assertIsNone(connection(self.library, self.margin, "https://fish.org/salmon", "", SALMON), "one a page")
        self.now[0] += 60
        self.margin.keep("https://b.org/1", "x y z w", "like", kind="connection")
        self.assertIsNone(connection(self.library, self.margin, "https://fish.org/eels", "", SALMON), "too soon after the last")
        for n in range(CONNECTIONS_A_DAY):
            self.margin.keep(f"https://b.org/{n + 2}", "x y z w", "like", kind="connection")
        self.now[0] += 3600
        self.assertIsNone(connection(self.library, self.margin, "https://fish.org/eels", "", SALMON), "enough for one day")


class Daemon(unittest.TestCase):
    def test_a_page_come_up_again_has_its_marks_put_back(self):
        margin, link = Margin(), FakeLink()
        margin.keep("https://e.org/a", "same bend of a river", "yes")
        placed = pencil_back(link, margin, Tab(4, "https://e.org/a#x", "A", True), sleep=lambda s: None)
        self.assertEqual(len(placed), 1)
        self.assertEqual(link.pencilled[0][0], 4)
        self.assertIsNone(pencil_back(link, margin, Tab(5, "https://e.org/b", "B", True), sleep=lambda s: None))

    def test_a_page_gone_on_from_while_it_settled_gets_none_of_them(self):
        margin = Margin()
        link = FakeLink([Tab(4, "https://e.org/a", "A", True)])
        margin.keep("https://e.org/a", "same bend of a river", "yes")
        def moved_on(seconds):
            link._tabs = [Tab(4, "https://e.org/b", "B", True)]
        link.tabs = lambda: link._tabs if hasattr(link, "_tabs") else [Tab(4, "https://e.org/a", "A", True)]
        self.assertIsNone(pencil_back(link, margin, Tab(4, "https://e.org/a", "A", True), sleep=moved_on))
        self.assertFalse(getattr(link, "pencilled", []))

    def test_a_connection_is_pencilled_in_and_journalled(self):
        library = Library(clock=lambda: 1795000000.0 - 7 * 86400)
        library.file_away("read", "Field Notes - Herons", "https://fieldnotes.org/herons", HERONS + " " * 10)
        margin, link = Margin(clock=lambda: 1795000000.0), FakeLink()
        mark = pencil_connection(link, library, margin, "https://fish.org/salmon", 9, SALMON)
        self.assertTrue(mark)
        self.assertEqual(margin.on("https://fish.org/salmon")[0]["kind"], "connection")
        self.assertEqual(link.pencilled[0][0], 9)

    def test_the_paragraph_read_longest(self):
        class Page:
            items = {"a": {"text": "x" * 90, "seconds": 3}, "b": {"text": SALMON, "seconds": 40}, "c": {"text": "menu", "seconds": 99}}

        class Sense:
            pages = {3: Page()}
        self.assertEqual(most_read(Sense(), 3), SALMON)
        self.assertEqual(most_read(Sense(), 4), "")
        self.assertEqual(read_longest(Sense(), 3), [SALMON])   # ("a" was read for three seconds: not read)

    def test_the_first_of_the_paragraphs_read_that_is_like_something(self):
        library = Library(clock=lambda: 1795000000.0 - 7 * 86400)
        library.file_away("read", "Field Notes - Herons", "https://fieldnotes.org/herons", HERONS + " " * 10)
        margin, link = Margin(clock=lambda: 1795000000.0), FakeLink()
        dull = "Quarterly tax returns are due at the end of the month for most small businesses, whatever they sell."
        self.assertTrue(pencil_connection(link, library, margin, "https://fish.org/salmon", 9, [dull, SALMON]))
        self.assertEqual(margin.on("https://fish.org/salmon")[0]["words"], anchor_words(SALMON))


class Ability(unittest.TestCase):
    def test_a_mark_step_needs_its_words_and_its_note(self):
        step = parse_step(json.dumps({"do": "mark", "words": "same bend of a river", "text": "for the essay", "who": "you"}), turn=True)
        self.assertEqual((step["do"], step["who"]), ("mark", "you"))
        self.assertEqual(parse_step(json.dumps({"do": "mark", "words": "same bend"}), turn=True)["do"], "answer")

    def test_only_its_paw_print_where_it_found_the_crux(self):
        step = parse_step(json.dumps({"do": "mark", "words": "same bend of a river", "paw": True}), turn=True)
        self.assertEqual((step["do"], step["paw"], step["text"]), ("mark", True, ""))
        theirs = parse_step(json.dumps({"do": "mark", "words": "same bend of a river", "paw": True, "who": "you"}), turn=True)
        self.assertEqual(theirs["do"], "answer", "a paw print is only ever its own")
        self.assertEqual(parse_step(json.dumps({"do": "mark", "words": "same bend", "paw": "yes"}), turn=True)["do"], "answer")


class TheirPencil(unittest.TestCase):
    """You write there too: words picked out in a page, a note written by them in its margin (extension/sense.js)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.margin = Margin(Path(self.tmp.name) / "margin.db")
        self.link = FakeLink([Tab(4, "https://birds.example/herons", "Herons", True)])
        self.event = {"kind": "margin", "url": "https://birds.example/herons", "title": "Herons",
                      "write": {"words": "come back to the same bend of a river", "note": "the crux, for my essay"}}

    def tearDown(self):
        self.tmp.cleanup()

    def test_kept_in_their_name_and_drawn_as_the_margins_own(self):
        mark = keep_their_note(self.link, self.margin, self.event)
        self.assertTrue(mark)
        kept = self.margin.on("https://birds.example/herons")
        self.assertEqual([(m["who"], m["note"], m["kind"]) for m in kept], [("you", "the crux, for my essay", "note")])
        tab_id, marks = self.link.pencilled[-1]
        self.assertEqual(tab_id, 4)
        self.assertEqual(marks[0]["id"], mark)
        self.assertTrue(marks[0]["by"].startswith("you, "))

    def test_written_again_by_the_same_words_it_is_rewritten(self):
        keep_their_note(self.link, self.margin, self.event)
        keep_their_note(self.link, self.margin, dict(self.event, write=dict(self.event["write"], note="no: the crux")))
        self.assertEqual([m["note"] for m in self.margin.on("https://birds.example/herons")], ["no: the crux"])

    def test_nothing_kept_from_a_page_that_is_not_on_the_web_or_with_nothing_written(self):
        self.assertEqual(keep_their_note(self.link, self.margin, dict(self.event, url="file:///home/dana/diary.html")), 0)
        self.assertEqual(keep_their_note(self.link, self.margin, dict(self.event, write={"words": "", "note": "x"})), 0)
        self.assertEqual(self.margin.on("https://birds.example/herons"), [])

    def test_heard_from_the_page_rubbed_out_or_written(self):
        heard = on_margin(self.link, self.margin)
        heard(self.event)
        for _ in range(100):
            if self.margin.on("https://birds.example/herons"):
                break
            time.sleep(0.01)
        mark = self.margin.on("https://birds.example/herons")[0]["id"]
        heard({"kind": "margin", "erase": mark})
        self.assertEqual(self.margin.on("https://birds.example/herons"), [])


class InWrite(unittest.TestCase):
    """The Fox's pencil note in the margin of their document in Write, when Write is in front."""

    def company(self, text):
        from unittest import mock
        from chard.backend import Window
        from chard.company import Company
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        company = Company.__new__(Company)
        company.margin = Margin(Path(self.tmp.name) / "margin.db")
        doc = Window(4, "org.characteros.Write", "essay - Write", 100, 80, 900, 600, focused=True, pid=42)
        company.backend = mock.Mock(list_windows=lambda: [doc])
        self.writing = mock.Mock(here=lambda pid: pid == 42, read=lambda pid: {"path": "/home/dana/essay.docx", "text": text},
                                 margin=mock.Mock(return_value={"marks": 1}))
        company.pilot = mock.Mock(writing=self.writing)
        company.journal = mock.Mock()
        company.tab_now = lambda: None
        company.link = None
        return company

    def test_kept_by_the_documents_own_path_and_drawn_in_write(self):
        company = self.company("Herons wait.\nThey come back to the same bend of a river.")
        self.assertTrue(company.mark({"words": "the same bend of  a river", "text": "the crux?", "who": "fox"}))
        kept = company.margin.on("/home/dana/essay.docx")
        self.assertEqual([(m["who"], m["words"], m["note"]) for m in kept], [("fox", "the same bend of a river", "the crux?")])
        self.writing.margin.assert_called_once_with(42)
        args = company.journal.record.call_args[0]
        self.assertEqual((args[1], args[2]["in"], args[2]["page"]), ("margin_note", "write", "essay.docx"))

    def test_its_paw_print_kept_as_a_paw(self):
        company = self.company("Herons wait.\nThey come back to the same bend of a river.")
        self.assertTrue(company.mark({"words": "the same bend of a river", "text": "", "paw": True, "who": "fox"}))
        self.assertEqual([(m["kind"], m["note"]) for m in company.margin.on("/home/dana/essay.docx")], [("paw", "")])

    def test_on_the_web_a_pencil_that_misses_never_rubs_out_a_mark_already_there(self):
        from chard.company import Company
        company = self.company("")
        company.writing = None
        company.pilot = type("P", (), {"writing": None})()
        company.link = FakeLink([Tab(3, "https://e.org/a", "A", True)])
        company.tab_now = lambda: Tab(3, "https://e.org/a", "A", True)
        theirs = company.margin.keep("https://e.org/a", "same bend of a river", "mine", who="you")
        before = company.margin.keep("https://e.org/a", "same bend of a river", "first look", who="fox")
        company.link.found = {}   # (the page has changed under it: the words are not found this time)
        self.assertFalse(Company.mark(company, {"words": "same bend of a river", "text": "second look", "who": "fox"}))
        self.assertEqual({m["id"] for m in company.margin.on("https://e.org/a")}, {theirs, before}, "nothing rubbed out")
        self.assertFalse(Company.mark(company, {"words": "nowhere on it", "text": "?", "who": "fox"}))
        self.assertEqual(len(company.margin.on("https://e.org/a")), 2, "a new mark with nothing to hang on is not kept")

    def test_words_not_in_it_nothing_kept(self):
        company = self.company("Herons wait.")
        self.assertFalse(company.mark({"words": "salmon", "text": "?", "who": "fox"}))
        self.assertEqual(company.margin.on("/home/dana/essay.docx"), [])
        self.writing.margin.assert_not_called()


if __name__ == "__main__":
    unittest.main()
