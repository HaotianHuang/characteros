"""Pictures seen on this computer (chard/vision.py): a post that held them, whose pictures the page
does not describe, is looked at closer, and from then on it says what is in them."""
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path

from chard.daemon import held_source, relay_signals
from chard.library import Library
from chard.sense import Sense, about_a_picture
from chard.vision import MODEL, PROJECTOR, Vision, item_region, tidy

POST = "Coinvo: Thomas Markle indicted on two counts [2 pictures the page doesn't describe]"


class Seeing(unittest.TestCase):
    def test_what_the_model_says_is_one_clean_sentence(self):
        self.assertEqual(tidy(" Assistant: A man in a suit [left] walks out of a court.\n\nThe end."),
                         "A man in a suit (left) walks out of a court.")
        long = "A crowd. " * 60
        self.assertLessEqual(len(tidy(long)), 260)
        self.assertTrue(tidy(long).endswith("."))

    def test_the_model_runs_on_the_picture_quietly_and_its_sentence_comes_back(self):
        folder = Path(tempfile.mkdtemp())
        ran = []

        def run(argv, **kw):
            ran.append(argv)
            self.assertTrue(Path(argv[argv.index("--image") + 1]).read_bytes() == b"jpeg")
            return subprocess.CompletedProcess(argv, 0, stdout=" A heron standing in shallow water.\n", stderr="")
        vision = Vision(folder, binary=sys.executable, run=run)
        self.assertFalse(vision.ready(), "no model yet")
        (folder / MODEL).write_bytes(b"")
        (folder / PROJECTOR).write_bytes(b"")
        self.assertTrue(vision.ready())
        self.assertEqual(vision.describe(b"jpeg"), "A heron standing in shallow water.")
        self.assertEqual(ran[0][:3], ["nice", "-n", "10"], "it gives way to whatever they are doing")
        self.assertEqual(vision.describe(b""), "")

        def broken(argv, **kw):
            raise subprocess.TimeoutExpired(argv, 90)
        self.assertEqual(Vision(folder, run=broken).describe(b"jpeg"), "")

    def test_pictures_wait_their_turn_one_at_a_time_and_too_many_are_let_go(self):
        gate, done = threading.Event(), []

        def run(argv, **kw):
            gate.wait(5)
            return subprocess.CompletedProcess(argv, 0, stdout="A cat.", stderr="")
        vision = Vision(Path(tempfile.mkdtemp()), run=run)
        took = [vision.later(b"j", lambda words, ms: done.append(words)) for _ in range(6)]
        self.assertIn(False, took)
        gate.set()
        for _ in range(100):
            if len(done) >= took.count(True):
                break
            threading.Event().wait(0.02)
        self.assertEqual(done, ["A cat."] * took.count(True))

    def test_where_a_post_is_on_the_desktop(self):
        window = types.SimpleNamespace(x=100, y=40, w=1000, h=640)       # (its page: the bottom 560)
        self.assertEqual(item_region(window, 560, 0.5, 0.25), (100, 400, 1000, 140))
        self.assertEqual(item_region(window, 560, 0.9, 0.5), (100, 624, 1000, 56), "cut at the window's foot")
        self.assertIsNone(item_region(window, 560, 0.99, 0.3), "a sliver is not worth a look")
        self.assertIsNone(item_region(window, 0, 0.5, 0.25))
        self.assertIsNone(item_region(None, 560, 0.5, 0.25))


class SaidFromThenOn(unittest.TestCase):
    def view(self, at, text):
        return {"kind": "view", "tab": 1, "active": True, "url": "https://x.com/home", "title": "Home / X", "t": at * 1000,
                "why": "still", "moved": 0, "screen": 800, "focused": True,
                "items": [{"id": "p", "kind": "post", "text": text, "screen": 0.5, "top": 0.2, "media": True,
                           "link": "x.com/Coinvo/status/1"}]}

    def test_the_post_says_what_the_fox_saw_in_it_and_needs_no_other_look(self):
        clock = [1000.0]
        sense = Sense(clock=lambda: clock[0], private=lambda host: False)
        for _ in range(9):
            sense.ingest([self.view(clock[0], POST)])
            clock[0] += 3
        lingered = [s for s in sense.signals() if s["type"] == "item.lingered"]
        self.assertEqual(lingered[0]["span"], 0.5, "where it is on the screen, to be looked at")
        self.assertTrue(about_a_picture("what's this?", sense.context()))
        sense.saw(lingered[0]["what"], "A grey-haired man in a dark jacket outside a courthouse.")
        held = sense.context()["what_held_them_here"][0]["what"]
        self.assertEqual(held, "Coinvo: Thomas Markle indicted on two counts [picture: A grey-haired man in a dark jacket outside a "
                               "courthouse. (as the Fox saw it)]")
        self.assertFalse(about_a_picture("what's this?", sense.context()), "it has seen it: no need to look again")
        sense.ingest([self.view(clock[0], POST)])          # (the page tells of it again, as it does)
        self.assertIn("courthouse", sense.context()["on_their_screen_now"][0])
        sense.ingest([self.view(clock[0] + 1, POST.replace("[2 pictures", "[3 pictures"))])   # (however the marks are told)
        self.assertIn("courthouse", sense.context()["on_their_screen_now"][0])


class KeptAndHandedOn(unittest.TestCase):
    def test_the_library_keeps_it_said_better_without_another_visit(self):
        library = Library()
        library.file_away("held", "Home / X", "https://x.com/Coinvo/status/1", POST + " (on Home / X, x.com: stayed on it 24 seconds)")
        self.assertTrue(library.amend("https://x.com/Coinvo/status/1", "Coinvo: Thomas Markle indicted [picture: a courthouse] (on Home / X)"))
        self.assertEqual(library.visits("https://x.com/Coinvo/status/1"), 1)
        self.assertEqual(library.search("courthouse")[0]["source"], "https://x.com/Coinvo/status/1")
        self.assertFalse(library.amend("https://nowhere", "words"))

    def test_only_a_post_with_undescribed_pictures_is_looked_at_closer_and_never_the_fox_s_own(self):
        events = [{"type": "item.lingered", "what": POST, "seconds": 24, "host": "x.com", "page": "Home / X", "tab_id": 1,
                   "link": "x.com/Coinvo/status/1", "top": 0.2, "span": 0.5},
                  {"type": "item.lingered", "what": "Words only, nothing to see here at all, a plain post", "seconds": 22,
                   "host": "x.com", "page": "Home / X", "tab_id": 1},
                  {"type": "item.lingered", "what": POST.replace("Coinvo", "Fox's search"), "seconds": 22, "host": "x.com",
                   "page": "Search / X", "tab_id": 2, "fox": True}]
        sense = types.SimpleNamespace(signals=lambda: list(events))
        closer = []
        relay_signals(sense, lambda e: None, Library(), look_closer=closer.append)
        self.assertEqual([e["what"] for e in closer], [POST])
        relay_signals(sense, lambda e: None, Library(), look_closer=closer.append, quiet=True)
        self.assertEqual(len(closer), 1, "not while they are away")
        self.assertEqual(held_source(events[0]), "https://x.com/Coinvo/status/1")


if __name__ == "__main__":
    unittest.main()
