"""Act II, every app two-player: in a program's own text (through AT-SPI), the Fox types its words a word at
a time at a place of its own, while they go on writing at theirs."""
import types
import unittest
from unittest import mock

from chard.apptext import AppText, pause_after, pieces


class Box:
    """A program's text box, as AT-SPI shows it: its text, and a monospaced grid of where letters are."""

    def __init__(self, text):
        self.text = text
        self.typing = []          # (what they type between the Fox's words: (where, what))
        self.racing = []          # (what they type just as a word of its goes in: (before or after it, where, what))

    def extents(self, offset):
        line = self.text[:offset].count("\n")
        col = offset - (self.text[:offset].rfind("\n") + 1)
        return types.SimpleNamespace(x=4 + col * 9, y=30 + line * 20, width=9, height=20)


def fake_atspi(box):
    def insert(node, at, s, nbytes):
        assert nbytes == len(s.encode())
        if s.strip() and box.racing and box.racing[0][0] == "before":   # (theirs went in between its reading and its inserting)
            _, where, what = box.racing.pop(0)
            box.text = box.text[:where] + what + box.text[where:]
        elif s.strip() and box.racing and box.racing[0][0] == "cut":    # (or they took a letter out, there)
            _, where, n = box.racing.pop(0)
            box.text = box.text[:where] + box.text[where + n:]
        box.text = box.text[:at] + s + box.text[at:]
        if s.strip() and box.racing and box.racing[0][0] == "after":    # (theirs went in just after its word)
            _, where, what = box.racing.pop(0)
            box.text = box.text[:where] + what + box.text[where:]

    def delete(node, a, b):
        box.text = box.text[:a] + box.text[b:]
    return types.SimpleNamespace(
        Text=types.SimpleNamespace(get_text=lambda n, a, b: box.text[a:b], get_character_count=lambda n: len(box.text),
                                   get_character_extents=lambda n, off, ct: box.extents(off)),
        EditableText=types.SimpleNamespace(insert_text=insert, delete_text=delete),
        CoordType=types.SimpleNamespace(WINDOW=1))


class WriteBeside(unittest.TestCase):
    def setUp(self):
        self.box = Box("Dear Sam,\n\nThe river was slow and brown. We swam.")
        self.app = AppText(fake_atspi(self.box))
        self.app._box = lambda pid: (object(), False)
        self.shown, self.slept = [], []

    def sleep(self, s):
        self.slept.append(s)
        if self.box.typing:   # (they type at their caret, between its words)
            at, what = self.box.typing.pop(0)
            self.box.text = self.box.text[:at] + what + self.box.text[at:]

    def write(self, edits, **kw):
        return self.app.write_beside(7, edits, pace_ms=28, show=self.shown.append, sleep=self.sleep, **kw)

    def test_a_word_at_a_time_at_a_caret_of_its_own(self):
        done = self.write([{"find": "slow and brown.", "put": "slow, brown and wide."}])
        self.assertEqual(self.box.text, "Dear Sam,\n\nThe river was slow, brown and wide. We swam.")
        self.assertEqual(len(self.slept), 4, "four words, four waits")
        self.assertGreater(self.slept[-1], self.slept[0], "a breath after the stop")
        places = [p for p in self.shown if p]
        self.assertEqual(places[0], (4 + 14 * 9, 70, 20), "where its words begin, in the window")
        self.assertEqual(places[-1][0], 4 + 35 * 9)
        self.assertIsNone(self.shown[-1], "its caret gone at the end")
        self.assertEqual(done["back"], [{"find": "slow, brown and wide.", "put": "slow and brown.", "at": 14 + 11}])

    def test_they_write_before_it_meanwhile(self):
        self.box.typing = [(9, " I miss"), (16, " you.")]
        self.write([{"find": "slow and brown.", "put": "slow, brown and wide."}])
        self.assertEqual(self.box.text, "Dear Sam, I miss you.\n\nThe river was slow, brown and wide. We swam.")

    def test_their_letter_just_as_its_word_goes_in(self):
        """Their letter goes in earlier in the text between its reading and its inserting: its word lands a letter
        early, inside its own words, and is taken out and put in again where it belongs. (In Mousepad, under load:
        "slow, brownand   We sw".)"""
        self.box.racing = [("before", 9, "I"), ("before", 10, "!"), ("after", 11, "?")]
        done = self.write([{"find": "slow and brown.", "put": "slow, brown and wide."}])
        self.assertEqual(self.box.text, "Dear Sam,I!?\n\nThe river was slow, brown and wide. We swam.")
        self.app.apply(7, done["back"])
        self.assertEqual(self.box.text, "Dear Sam,I!?\n\nThe river was slow and brown. We swam.")

    def test_they_rewrite_its_words_meanwhile(self):
        self.box.typing = [(25, "")]
        def sleep(s):   # (they select its first words and type over them)
            if "slow, " in self.box.text:
                self.box.text = self.box.text.replace("slow, ", "XX", 1)
        done = self.app.write_beside(7, [{"find": "slow and brown.", "put": "slow, brown and wide."}], sleep=sleep)
        self.assertNotIn("brown and", self.box.text[:20])
        self.assertIn("XX", self.box.text)
        self.assertEqual(done["done"], 1)

    def test_a_long_word_of_its_own_lands_whole_too(self):
        self.box.racing = [("before", 9, ""), ("before", 9, ""), ("before", 9, "I")]   # (just as its long word goes in)
        self.write([{"find": "slow and brown.", "put": "slow and incomprehensibly brown."}])
        self.assertEqual(self.box.text, "Dear Sam,I\n\nThe river was slow and incomprehensibly brown. We swam.")

    def test_their_letter_taken_out_just_as_its_word_goes_in(self):
        """Theirs shortened earlier in the text between its reading and its inserting: its word lands a letter late,
        inside their words after it, and is taken out and put in again where it belongs."""
        self.box.racing = [("cut", 8, 1), ("cut", 7, 1)]
        self.write([{"find": "", "put": " Again, soon."}])
        self.assertEqual(self.box.text, "Dear Sa\n\nThe river was slow and brown. We swam. Again, soon.")

    def test_their_letter_taken_out_mid_text_its_words_stay_whole(self):
        self.box.racing = [("cut", 3, 1), ("cut", 2, 1)]
        self.write([{"find": "slow and brown.", "put": "slow, brown and wide."}])
        self.assertEqual(self.box.text, "De Sam,\n\nThe river was slow, brown and wide. We swam.")

    def test_its_undo_puts_back_the_words(self):
        done = self.write([{"find": "slow and brown.", "put": "slow, brown and wide."}])
        self.app.apply(7, done["back"])
        self.assertEqual(self.box.text, "Dear Sam,\n\nThe river was slow and brown. We swam.")

    def test_its_undo_never_changes_the_same_words_of_theirs(self):
        from chard.apptext import apply_to
        made, text = apply_to("I saw the dog; teh cat", [{"find": "teh", "put": "the"}])
        back = [{"find": put, "put": find, "at": start} for start, _end, put, find in reversed(made)]
        text = "Oh " + text   # (they write before it, meanwhile: its "the" is no longer where it was)
        self.assertEqual(apply_to(text, back)[1], "Oh I saw the dog; teh cat")

    def test_its_words_after_theirs_get_the_space_between(self):
        from chard.apptext import apply_to
        self.assertEqual(apply_to("not the kind people preach about.", [{"find": "", "put": "The heron waits."}])[1],
                         "not the kind people preach about. The heron waits.")
        self.assertEqual(apply_to("about. ", [{"find": "", "put": "The heron."}])[1], "about. The heron.")
        self.assertEqual(apply_to("about", [{"find": "", "put": ", truly."}])[1], "about, truly.")
        self.assertEqual(apply_to("", [{"find": "", "put": "Hi."}])[1], "Hi.")

    def test_a_nod_to_stop_and_it_stops_between_words(self):
        stopped = iter([False, False, True])
        done = self.write([{"find": "", "put": " One two three four."}], stop=lambda: next(stopped, True))
        self.assertTrue(self.box.text.endswith("We swam. One "), self.box.text)
        self.assertEqual(done["back"][0]["find"], " One ")

    def test_never_a_box_for_a_secret(self):
        self.app._box = lambda pid: (object(), True)
        self.assertEqual(self.write([{"find": "", "put": "x"}]), {"done": -1})
        self.assertEqual(self.shown, [])

    def test_words_not_found(self):
        self.assertEqual(self.write([{"find": "nowhere", "put": "x"}])["done"], 0)

    def test_pieces_and_pace(self):
        self.assertEqual(pieces("Slow, brown.\nWide"), ["Slow, ", "brown.\n", "Wide"])
        self.assertAlmostEqual(pause_after("wide", 25), 0.1)
        self.assertAlmostEqual(pause_after("wide. ", 25), 0.41)


class Pilot(unittest.TestCase):
    def test_in_a_program_it_types_beside_them_with_its_caret_on_the_overlay(self):
        from chard.backend import Window
        from chard.pilot import Pilot
        pilot = Pilot.__new__(Pilot)
        pilot.stage, pilot.link, pilot.writing = mock.Mock(), None, None
        pilot.browsers = {"chromium-browser"}
        pilot.nods = types.SimpleNamespace(stopped=False)
        pilot.sleep = lambda s: None
        calls = {}

        def write_beside(pid, edits, pace_ms, show, stop, sleep):
            calls.update(pid=pid, pace=pace_ms)
            show((10, 30, 20))
            show(None)
            return {"done": 1, "back": [{"find": "b", "put": "a", "at": 0}]}
        pilot.apptext = types.SimpleNamespace(write_beside=write_beside)
        front = Window(5, "org.xfce.mousepad", "note - Mousepad", 300, 90, 640, 500, focused=True, bar=29, pid=77)
        job = types.SimpleNamespace(who="fox")
        undo, ok, why = pilot.edit(job, {"edits": [{"find": "a", "put": "b"}]}, front, None)
        self.assertTrue(ok)
        self.assertEqual(undo, {"app_edits": [{"find": "b", "put": "a", "at": 0}], "pid": 77})
        self.assertEqual(calls, {"pid": 77, "pace": 28})
        marks = [c.kwargs for c in pilot.stage._send.call_args_list if c.kwargs.get("id") == "caret"]
        self.assertEqual(marks[0]["rect"], [310, 149, 2, 20])
        self.assertEqual((marks[0]["kind"], marks[0]["label"]), ("caret", "Fox"))
        self.assertEqual(marks[1], {"cmd": "unmark", "id": "caret"})


if __name__ == "__main__":
    unittest.main()
