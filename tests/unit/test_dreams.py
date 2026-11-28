"""The Fox dreams, asleep on a grown-up's desk: a word at a time from what the two of you read today."""
import random
import time
import unittest

from chard import dreams
from shell import dream
from tests.unit.test_depth import make, run, send


class Words(unittest.TestCase):
    def test_one_word_from_each_title_the_one_most_like_what_it_is_about(self):
        for title, word in (("On Exactitude in Science - Wikipedia", "Exactitude"), ("The Library of Babel", "Babel"),
                            ("How herons hunt in shallow water", "Herons"), ("Jorge Luis Borges - Wikipedia", "Jorge Luis Borges"),
                            ("The Great Gatsby | Project Gutenberg", "The Great Gatsby"), ("the case against Kant", "Kant"),
                            ("Home", ""), ("Sign in", ""), ("Arctic fox - Wikipedia", "Arctic fox"), ("War and Peace", "War and Peace"),
                            ("Sign in - Google Accounts", ""), ("Home - BBC News", ""), ("Inbox (3) - Gmail", "")):
            self.assertEqual(dreams.word_of(title), word, title)

    def test_from_the_pages_read_today_newest_first_each_once(self):
        now = 1_800_000_000.0
        rows = [{"ts": now - 30 * 3600, "kind": "read", "text": "Moby-Dick; or, The Whale"},
                {"ts": now - 3 * 3600, "kind": "read", "text": "The Library of Babel"},
                {"ts": now - 2 * 3600, "kind": "you", "text": "i think the argument about tails is circular"},
                {"ts": now - 3600, "kind": "read", "text": "Jorge Luis Borges - Wikipedia"},
                {"ts": now - 60, "kind": "read", "text": "Borges and I"}]
        self.assertEqual(dreams.words(rows, now=now), ["Borges", "Jorge Luis Borges", "Babel"])


class TheNight(unittest.TestCase):
    def test_what_it_dreamt_kept_for_the_morning_but_never_a_page_burnt_since(self):
        import tempfile, os
        clock = [1_800_000_000.0]
        with tempfile.TemporaryDirectory() as d:
            night = dreams.Night(os.path.join(d, "dreamt.json"), clock=lambda: clock[0])
            for word in ("Babel", "Borges", "Babel", "Exactitude"):
                night.add(word)
                clock[0] += 600
            again = dreams.Night(os.path.join(d, "dreamt.json"), clock=lambda: clock[0])
            self.assertEqual(again.of(["Babel", "Borges", "Exactitude"]), ["Babel", "Borges", "Exactitude"])
            self.assertEqual(again.of(["Borges", "Exactitude"]), ["Borges", "Exactitude"], "Babel burnt: gone from the morning")
            clock[0] += 15 * 3600
            self.assertEqual(again.of(["Babel", "Borges", "Exactitude"]), [], "last night's, not the night before")


class Dreaming(unittest.TestCase):
    def fox(self, kid=False, words=("Babel", "Borges")):
        cast = make([])
        cast.kid = kid
        cast._dream_init(rng=random.Random(3))
        fox = cast.actor("fox")
        fox.motions.clear()
        fox.place(600, cast.size[1])
        run(cast, 1.0)
        fox.anim = "sleep"
        send(cast, cmd="dreams", words=list(words))
        return cast, fox

    def test_asleep_it_dreams_now_and_then_a_word_at_a_time(self):
        cast, fox = self.fox()
        run(cast, dream.FIRST[0] - 1)
        self.assertIsNone(cast.dream, "not the moment it falls asleep")
        dreamt = []
        for _ in range(int(20 * 60)):
            cast.step(1.0)
            if cast.dream is not None and (not dreamt or dreamt[-1][1] != cast.dream["t0"]):
                dreamt.append((cast.dream["word"], cast.dream["t0"]))
        self.assertGreaterEqual(len(dreamt), 2)
        self.assertLessEqual(len(dreamt), 20 * 60 / dream.GAP[0] + 1, "rarely")
        self.assertTrue({w for w, _ in dreamt} <= {"Babel", "Borges"})
        self.assertTrue(all(a[0] != b[0] for a, b in zip(dreamt, dreamt[1:])), "not the same word twice running")
        gaps = [b[1] - a[1] for a, b in zip(dreamt, dreamt[1:])]
        self.assertGreaterEqual(min(gaps), dream.GAP[0] - 1)

    def test_woken_the_dream_goes(self):
        cast, fox = self.fox()
        run(cast, 0.1)
        send(cast, cmd="dreams", words=["Babel"], now=True)
        run(cast, 1.0)
        self.assertEqual(cast.dream["word"], "Babel")
        self.assertIn({"name": "fox.dreamt", "who": "fox", "word": "Babel"}, cast.signals)
        fox.anim = "idle"
        run(cast, 1.0)
        self.assertIsNone(cast.dream)

    def test_never_on_a_childs_desk_or_with_nothing_read(self):
        for kid, words in ((True, ["Babel"]), (False, [])):
            cast, _ = self.fox(kid=kid, words=words)
            for _ in range(15 * 60):
                cast.step(1.0)
                self.assertIsNone(cast.dream)



class InTheNotebook(unittest.TestCase):
    """One entry a night in the notebook: its shooting stars and what it dreamt of."""

    def test_one_entry_a_night_kept_up_to_date_its_dreams_only_of_pages_still_there(self):
        from chard.notebook import Notebook
        clock = [1_800_000_000.0]
        book = Notebook(clock=lambda: clock[0])
        book.add("read", "The Library of Babel", url="https://example.org/babel")
        book.add("letter", "Dear Dana, ...")
        star = clock[0] + 3600
        book.note_night(dreams.sky([(star, False, True)]), dreamt=["Babel"])
        self.assertEqual(book.last_letter()["text"], "Dear Dana, ...", "its night does not bury the letter")
        self.assertFalse(book.owes_a_letter(quiet_for=0))
        clock[0] += 1800
        book.note_night(dreams.sky([(star, False, True), (star + 900, True, False)]), dreamt=["Babel", "Moby Dick"])
        nights = [r for r in book.rows if r["kind"] == "night"]
        self.assertEqual(len(nights), 1, "the same night, kept up to date")
        said = book.night_said(nights[0])
        self.assertTrue(said.startswith("Two shooting stars went over the desktop, the first at "), said)
        self.assertTrue(said.endswith("; the Fox watched one go. It dreamt of Babel."), said)
        self.assertIn("In the night. Two shooting stars", book.page())
        self.assertTrue(any("in the night, on the desktop: Two shooting stars" in line for line in book.lately()))
        clock[0] += 20 * 3600
        book.note_night("", dreamt=["Babel"])
        self.assertEqual(len([r for r in book.rows if r["kind"] == "night"]), 2, "the next night, an entry of its own")
        self.assertEqual(book.night_said(book.rows[-1]), "The Fox dreamt of Babel.")

    def test_each_night_with_its_moon_as_it_was(self):
        from chard import skyart
        from chard.notebook import Notebook, moon_drawn, phase_name
        full = skyart.NEW_MOON + skyart.SYNODIC * 86400 * 10.5   # (a full moon, ten months on)
        self.assertEqual(phase_name(skyart.moon_phase(full)), "full moon")
        self.assertEqual(phase_name(0.0), "new moon")
        self.assertEqual(phase_name(0.26), "first quarter")
        self.assertEqual(phase_name(0.98), "new moon")
        drawn = moon_drawn(full, south=True)
        self.assertIn("<title>full moon</title>", drawn)
        self.assertNotIn("#4b4566", drawn, "full: lit all over")
        new = moon_drawn(skyart.NEW_MOON, south=False)
        self.assertNotIn("#efe6c4", new, "new: dark all over")
        quarter = skyart.NEW_MOON + skyart.SYNODIC * 86400 * 0.25

        def lit_right(svg):   # (the right half's lit dots)
            return sum(1 for part in svg.split("<rect")[1:] if int(part.split('x="')[1].split('"')[0]) > 6 and "#efe6c4" in part)
        self.assertGreater(lit_right(moon_drawn(quarter, south=False)), 20, "the first quarter lit on the right, in the north")
        self.assertEqual(lit_right(moon_drawn(quarter, south=True)), 0, "and on the left, in the south")
        book = Notebook(clock=lambda: full)
        book.note_night("A shooting star went over the desktop at 2:14 am.")
        page = book.page()
        self.assertIn('<title>full moon</title>', page)
        self.assertIn('</svg>In the night. A shooting star', page)

    def test_and_on_the_start_page_beside_its_line(self):
        from chard import startpage
        page = startpage.grownup_page("Dana", hour=7, night_note="At 2:14 am a shooting star went over the desktop.")
        self.assertIn("p.night::before{content:url(\"data:image/svg+xml,", page)
        self.assertIn("<p class='night'>At 2:14 am a shooting star", page, "the words as they were")
        self.assertNotIn("p.night::before", startpage.grownup_page("Dana", hour=7), "no night, no moon")

    def test_a_night_runs_from_six_in_the_evening(self):
        def at(day, hour, minute=0):
            return time.mktime((2026, 12, day, hour, minute, 0, 0, 0, -1))
        self.assertEqual(dreams.night_began(at(14, 2, 14)), at(13, 18))
        self.assertEqual(dreams.night_began(at(14, 8, 3)), at(13, 18), "the sunrise: still last night's")
        self.assertEqual(dreams.night_began(at(14, 15)), at(13, 18), "the afternoon: still last night's, for the start page")
        self.assertEqual(dreams.night_began(at(14, 19, 40)), at(14, 18), "an evening star: a new night")
        self.assertEqual(dreams.night_began(at(1, 3)), time.mktime((2026, 11, 30, 18, 0, 0, 0, 0, -1)), "across a month")

    def test_the_night_it_looked_up_at_the_moon(self):
        at = time.mktime((2026, 11, 25, 2, 14, 0, 0, 0, -1))
        self.assertEqual(dreams.sky([], gazed=at - 9000), "At 11:44 pm the Fox sat a while looking up at the moon.")
        self.assertEqual(dreams.sky([(at, True, False)], gazed=at + 600, sunrise=at + 13000),
                         "A shooting star went over the desktop at 2:14 am; the Fox watched it go. At 2:24 am it sat a while "
                         "looking up at the moon. At 5:50 am it got up to watch the sun rise.")

    def test_the_skys_line(self):
        at = time.mktime((2026, 11, 25, 2, 14, 0, 0, 0, -1))
        self.assertEqual(dreams.sky([(at, True, False)]), "A shooting star went over the desktop at 2:14 am; the Fox watched it go.")
        self.assertEqual(dreams.sky([(at, False, True), (at + 60, False, True), (at + 99, False, True)]),
                         "Three shooting stars went over the desktop, the first at 2:14 am; the Fox slept through them all.")
        self.assertEqual(dreams.sky([(at, False, False)]), "A shooting star went over the desktop at 2:14 am.")
        self.assertEqual(dreams.sky([]), "")

    def test_up_for_the_sunrise(self):
        at = time.mktime((2026, 11, 25, 2, 14, 0, 0, 0, -1))
        rose = time.mktime((2026, 11, 25, 5, 58, 0, 0, 0, -1))
        self.assertEqual(dreams.sky([(at, False, True)], sunrise=rose),
                         "A shooting star went over the desktop at 2:14 am; the Fox slept through it. "
                         "At 5:58 am it got up to watch the sun rise.")
        self.assertEqual(dreams.sky([], sunrise=rose), "At 5:58 am the Fox got up to watch the sun rise.")
        self.assertEqual(dreams.sky([(at, False, False)], sunrise=rose),
                         "A shooting star went over the desktop at 2:14 am. At 5:58 am the Fox got up to watch the sun rise.")

    def test_up_for_the_sunrise_on_the_start_page(self):
        from chard import startpage
        at = time.mktime((2026, 11, 25, 2, 14, 0, 0, 0, -1))
        rose = time.mktime((2026, 11, 25, 5, 58, 0, 0, 0, -1))
        now = rose + 3600
        self.assertEqual(startpage.night_note(at, seen=False, now=now, slept=True, dreamt=["Babel"], sunrise=rose),
                         "At 2:14 am a shooting star went over the desktop. The Fox slept through it; one ear heard. "
                         "It dreamt of Babel. At 5:58 am it got up to watch the sun rise.")
        self.assertEqual(startpage.night_note(sunrise=rose, now=now), "At 5:58 am the Fox got up to watch the sun rise.")
        self.assertEqual(startpage.night_note(sunrise=rose, now=rose + 15 * 3600), "", "only that morning")

    def test_a_page_burnt_goes_from_what_it_dreamt_too(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            night = dreams.Night(os.path.join(d, "dreamt.json"))
            night.add("Babel")
            night.add("Grey heron")
            self.assertEqual(night.keep_only(["Grey heron"]), 1)
            self.assertNotIn("Babel", open(os.path.join(d, "dreamt.json")).read())

    def test_the_night_of_a_meteor_shower(self):
        from chard import startpage
        at = time.mktime((2026, 12, 14, 2, 14, 0, 0, 0, -1))
        self.assertEqual(dreams.sky([(at - 600, False, True), (at, False, True)], shower="the Geminids"),
                         "It was the night of the Geminids. Two shooting stars went over the desktop, the first at 2:04 am; "
                         "the Fox slept through them all.")
        self.assertEqual(dreams.sky([], shower="the Geminids"), "", "a shower night with nothing seen is not one")
        self.assertEqual(startpage.night_note(at, now=at + 3600, slept=True, shower="the Geminids"),
                         "It was the night of the Geminids. At 2:14 am a shooting star went over the desktop. "
                         "The Fox slept through it; one ear heard.")


if __name__ == "__main__":
    unittest.main()
