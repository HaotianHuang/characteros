"""Writing together (chard/cowriting.py): the Fox sits at the same piece and works on it beside them, at a
person's pace: in beats, writing, saying a thought, or just thinking, and never while they are in full flow."""
import json
import random
import unittest

from chard import cowriting
from chard.apptext import apply_to
from chard.cowriting import Together, added, tail, theirs_only, wants_out, wants_stop, wants_together
from chard.journal import Journal
from chard.writing import human_gap


class FakeWrite:
    """Write's socket, in memory: edits go in at once; `they_type` is what they type."""

    def __init__(self, text, caret=None):
        self.text = text
        self.caret = len(text) if caret is None else caret
        self.writes, self.stopped = [], 0
        self.gone = False

    def here(self, pid):
        return not self.gone

    def read(self, pid):
        if self.gone:
            return None
        return {"text": self.text, "caret": self.caret, "fox": 0, "typing": False}

    def write(self, pid, edits, pace_ms=None, human=False):
        made, after = apply_to(self.text, edits)
        if not made:
            return {"done": 0, "why": "not there"}
        self.text = after
        self.writes.append((edits, pace_ms, human))
        return {"done": len(made), "back": [{"find": put, "put": find, "at": start} for start, _e, put, find in reversed(made)]}

    def typing(self, pid):
        return False

    def stop(self, pid):
        self.stopped += 1

    def they_type(self, words, at=None):
        at = self.caret if at is None else at
        self.text = self.text[:at] + words + self.text[at:]
        self.caret = at + len(words)


class Brain:
    """Answers by which question it is: the plan, then each beat in turn (then: wait)."""

    def __init__(self, plan, beats):
        self.plan, self.beats = plan, list(beats)
        self.asked = []

    def think(self, system, instruction, observed, **kw):
        self.asked.append((system, instruction, observed))
        self.images = getattr(self, "images", []) + [kw.get("image")]
        if "Decide what your" in system:
            return json.dumps(self.plan)
        return json.dumps(self.beats.pop(0)) if self.beats else json.dumps({"do": "wait", "look_again_in": 120})


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.during = []   # (at, do): things that happen while it waits

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        for at, do in list(self.during):
            if self.now >= at:
                self.during.remove((at, do))
                do()


THEIRS = "The old internet\n\nSome yearn for the old internet where html and css was all there was."


def sitting(write, brain, clock=None, research=None, stop_after=None):
    clock = clock or Clock()
    sent, said = [], []
    t = Together(write, brain, lambda **cmd: sent.append(cmd), said.append, Journal(), research=research, clock=clock,
                 sleep=clock.sleep)
    t.pid, t.rng = 1, random.Random(4)
    t._began = t._last_change = clock.now
    if stop_after is not None:   # (the sitting ends: as if they said stop, after so long)
        clock.during.append((clock.now + stop_after, lambda: t.stop("asked")))
    return t, sent, said, clock


def beats(brain):
    return [a for a in brain.asked if "looked up from your work" in a[1]]


class WritingTogether(unittest.TestCase):
    def test_it_has_the_post_they_were_reading_and_its_picture(self):
        # (the recording of 25 Nov: "write with me" about an X post, then "the GTA thing": it had not seen the post)
        post = {"on_their_screen_now": ["komal sharma @itz_komal01 If you're wondering how the GTA 6 PC ports are being made "
                                        "(this is not a joke) [a picture the page doesn't describe]"]}
        write = FakeWrite("Why does one x post end up being what everyone is on about?")
        brain = Brain({"part": "the post", "where": "end", "first": "Take the GTA one."},
                      [{"ponder": "which post", "do": "wait", "look_again_in": 60}])
        t, _sent, _said, clock = sitting(write, brain, stop_after=200)
        t.reading = lambda: {"page": post, "picture": b"jpeg-of-the-post"}
        t.steer("I mean the GTA thing")
        t._sitting("write with me")
        plan = brain.asked[0][2]
        self.assertEqual(plan["what_they_were_reading"], post)
        self.assertEqual(brain.images[0], b"jpeg-of-the-post", "their words reach for the post: its picture goes along")
        told = next(i for i, a in enumerate(brain.asked) if a[2].get("they_told_you"))
        self.assertEqual(brain.asked[told][2]["what_they_were_reading"], post)
        self.assertEqual(brain.images[told], b"jpeg-of-the-post")

    def test_the_picture_only_when_their_words_reach_for_it(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"part": "the forums", "where": "end", "first": "One."}, [])
        t, _sent, _said, clock = sitting(write, brain, stop_after=100)
        t.reading = lambda: {"page": {"on_their_screen_now": ["Herons wait"]}, "picture": b"jpeg"}
        t._sitting("let's write together")
        self.assertIn("what_they_were_reading", brain.asked[0][2])
        self.assertIsNone(brain.images[0])

    def test_it_thinks_first_then_writes_at_a_persons_pace_and_stays_when_its_part_is_done(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"say": "I'll take the forums bit. Keep going.", "part": "the forums", "where": "end", "look_up": "",
                       "first": "The forums were where it really lived."},
                      [{"ponder": "the forums, again", "do": "write", "write": " Strangers argued about nothing for years.",
                        "look_again_in": 40},
                       {"ponder": "is that enough", "do": "done", "say": "That's the forums. I'll stay and read."}])
        t, sent, said, clock = sitting(write, brain, stop_after=500)
        t._sitting("let's write together")
        self.assertTrue(write.text.startswith(THEIRS))                       # (theirs untouched)
        self.assertTrue(write.text.endswith("\n\nThe forums were where it really lived. Strangers argued about nothing for years."),
                        write.text)
        self.assertEqual(said, ["I'll take the forums bit. Keep going.", "That's the forums. I'll stay and read."])
        self.assertTrue(all(w[2] for w in write.writes))                     # (a person's pace, not a machine's)
        self.assertTrue(t.done)
        self.assertEqual(t.why, "asked")                                      # (its part done, it stayed until told)
        self.assertIn({"cmd": "anim", "who": "fox", "name": "ponder"}, sent)    # (it sat back between beats)
        self.assertTrue(any(c.get("chip") == "the forums, again" for c in sent))   # (and showed what it was weighing)
        self.assertGreater(len(beats(brain)), 3)                              # (still looking up now and then, after)

    def test_it_does_not_always_write_it_waits_and_takes_its_time(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"part": "the forums", "where": "end", "first": "One."},
                      [{"ponder": "not yet", "do": "wait", "look_again_in": 90},
                       {"ponder": "now", "do": "write", "write": " Two.", "look_again_in": 30}])
        writes_at = []
        real = write.write
        write.write = lambda *a, **k: writes_at.append(clock.now) or real(*a, **k)
        t, _sent, _said, clock = sitting(write, brain, stop_after=400)
        t._sitting("write with me")
        self.assertTrue(write.text.endswith("One. Two."), write.text)
        self.assertGreaterEqual(writes_at[1] - writes_at[0], 90)            # (it waited, as it said it would, before writing on)

    def test_it_never_looks_up_while_they_are_in_full_flow(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"say": "Mine's the forums.", "part": "the forums", "where": "end", "first": "The forums were the thing."},
                      [{"ponder": "their geocities point", "do": "write", "write": " Geocities was the other half."}])
        clock = Clock()
        # (they type in bursts a second apart for a while after it begins: it waits for them to stop)
        start = clock.now
        words = [" Geocities", " pages", " had", " guestbooks."] + [" more"] * 30
        for n, w in enumerate(words):
            clock.during.append((start + 10 + n, lambda w=w: write.they_type(w, at=write.text.find("\n\nThe forums")
                                                                              if "\n\nThe forums" in write.text else len(write.text))))
        t, sent, said, clock = sitting(write, brain, clock, stop_after=300)
        t._sitting("write with me")
        first = beats(brain)[0]
        self.assertTrue(first[2]["they_added"].startswith("Geocities pages had guestbooks."), first[2]["they_added"])
        self.assertGreaterEqual(t.quiet_for, cowriting.QUIET)                 # (they had stopped when it looked up)
        self.assertTrue(any(c.get("cmd") == "takein" and (c.get("words") or [None])[0] == "Geocities" for c in sent))
        self.assertIn({"cmd": "anim", "who": "fox", "name": "think"}, sent)     # (its eyes on their words as they came)
        self.assertTrue(write.text.endswith("The forums were the thing. Geocities was the other half."), write.text)

    def test_a_thought_said_aloud_rather_than_written_and_not_too_often(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"part": "x", "where": "end", "first": "One."},
                      [{"do": "say", "say": "Is it the web you miss, or being nineteen?", "look_again_in": 20},
                       {"do": "say", "say": "Also, guestbooks.", "look_again_in": 20},
                       {"do": "wait", "look_again_in": 120},
                       {"do": "say", "say": "Webrings, though.", "look_again_in": 120}])
        t, _sent, said, _clock = sitting(write, brain, stop_after=420)
        t._sitting("write with me")
        self.assertEqual(said, ["Is it the web you miss, or being nineteen?", "Webrings, though."])   # (the second: too soon)
        self.assertEqual(write.text, THEIRS + "\n\nOne.")                     # (a thought, not a sentence of the piece)

    def test_it_goes_on_from_its_own_words_wherever_they_have_moved(self):
        write = FakeWrite(THEIRS, caret=0)
        brain = Brain({"say": "", "part": "the end", "where": "end", "first": "It ended quietly."},
                      [{"do": "write", "write": " Nobody noticed."}])
        clock = Clock()
        clock.during.append((clock.now + 3, lambda: write.they_type("A title. ", at=0)))   # (above it, while it thinks)
        t, _sent, _said, clock = sitting(write, brain, clock, stop_after=300)
        t._sitting("keep going")
        self.assertTrue(write.text.startswith("A title. The old internet"), write.text)
        self.assertTrue(write.text.endswith("It ended quietly. Nobody noticed."), write.text)
        self.assertEqual(write.writes[1][0][0]["after"], "It ended quietly.")   # (after its own words, not at an offset)

    def test_it_thinks_a_while_before_its_first_words(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"part": "x", "where": "end", "first": "One."}, [])
        clock = Clock()
        at = []
        real = write.write
        write.write = lambda *a, **k: at.append(clock.now) or real(*a, **k)
        t, *_ = sitting(write, brain, clock, stop_after=60)
        began = clock.now
        t._sitting("write with me")
        self.assertGreaterEqual(at[0] - began, cowriting.FIRST_THOUGHT[0])

    def test_its_part_can_go_after_a_paragraph_they_name(self):
        write = FakeWrite("First para.\nSecond para.")
        brain = Brain({"part": "between", "where": "First para.", "first": "In between."}, [])
        t, *_ = sitting(write, brain, stop_after=60)
        t._sitting("you take the bit after the first paragraph")
        self.assertEqual(write.text, "First para.\n\nIn between.\nSecond para.")

    def test_it_reads_up_first_when_its_part_needs_facts(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"part": "dates", "where": "end", "look_up": "when did geocities close", "first": "Geocities closed once."}, [])
        looked = []
        t, *_ = sitting(write, brain, research=lambda q: looked.append(q) or {"found": "Geocities closed in 2009 (US)."}, stop_after=60)
        orig = brain.think

        def think(system, instruction, observed, **kw):
            if "You have read up" in instruction:
                self.assertEqual(observed["you_found"], "Geocities closed in 2009 (US).")
                return json.dumps({"first": "Geocities closed in 2009."})
            return orig(system, instruction, observed, **kw)
        brain.think = think
        t._sitting("let's write this together")
        self.assertEqual(looked, ["when did geocities close"])
        self.assertTrue(write.text.endswith("\n\nGeocities closed in 2009."), write.text)

    def test_asked_for_pictures_midway_it_goes_and_looks_and_writes_with_what_it_found(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"say": "I'll take the forums.", "part": "the forums", "where": "end", "look_up": "",
                       "first": "The forums were where it really lived."},
                      [{"ponder": "their request for pictures", "do": "look_up", "say": "I'll find some.",
                        "look_up": "pictures of 1990s GeoCities homepages, for an essay on the old internet"},
                       {"ponder": "the guestbook picture", "do": "write", "write": " Every page had a guestbook."}])
        asked = []

        def research(question):
            asked.append(question)
            return {"said": "2 pictures you can use, open in my browser.", "found": "Pictures: GeoCities logo.svg (public domain)"}
        t, sent, said, clock = sitting(write, brain, research=research, stop_after=400)
        t._sitting("let's write together")
        self.assertEqual(asked, ["pictures of 1990s GeoCities homepages, for an essay on the old internet"])
        self.assertEqual(said[1:3], ["I'll find some.", "2 pictures you can use, open in my browser."])
        after = [a for a in beats(brain)][1]
        self.assertIn("GeoCities logo.svg", after[2]["you_found"])          # (it writes on with what it found)
        self.assertIn("in tabs of your browser", after[0])
        self.assertTrue(write.text.endswith("Every page had a guestbook."), write.text)
        self.assertIn("never tell them you can't fetch", beats(brain)[0][0])  # (it knows it can)

    def test_when_it_finds_nothing_it_says_why_plainly(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"say": "", "part": "the forums", "where": "end", "look_up": "", "first": "The forums were it."},
                      [{"ponder": "pictures", "do": "look_up", "look_up": "pictures of forums"}])
        t, sent, said, clock = sitting(write, brain, research=lambda q: {"why": "The search engines turned me away just now."},
                                       stop_after=300)
        t._sitting("let's write together")
        self.assertIn("The search engines turned me away just now.", said)
        self.assertEqual(t.found, "")

    def test_a_look_up_they_asked_for_meanwhile_is_kept_for_what_it_writes(self):
        t, *_ = sitting(FakeWrite(THEIRS), Brain({}, []))
        t.learned("Pictures: one")
        t.learned("Pages: two")
        self.assertEqual(t.found, "Pictures: one\n\nPages: two")

    def test_what_they_say_meanwhile_is_heard_at_once(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"part": "x", "where": "end", "first": "One."}, [{"do": "write", "write": " Two.", "look_again_in": 180}])
        clock = Clock()
        t, *_rest = sitting(write, brain, clock, stop_after=400)
        told_at = clock.now + 40
        clock.during.append((told_at, lambda: t.steer("make it shorter")))
        t._sitting("write with me")
        heard = [a for a in beats(brain) if a[2]["they_told_you"]]
        self.assertEqual(heard[0][2]["they_told_you"], "make it shorter")

    def test_its_whole_part_comes_out_again_and_theirs_stays(self):
        write = FakeWrite(THEIRS)
        brain = Brain({"part": "x", "where": "end", "first": "One."}, [{"do": "write", "write": " Two."}])
        t, *_ = sitting(write, brain, stop_after=200)
        t._sitting("write with me")
        self.assertNotEqual(write.text, THEIRS)
        self.assertEqual(t.take_out(), 2)
        self.assertEqual(write.text, THEIRS)

    def test_it_stops_when_the_window_goes_or_nobody_writes(self):
        write = FakeWrite(THEIRS)
        clock = Clock()
        clock.during.append((clock.now + 30, lambda: setattr(write, "gone", True)))
        t, *_ = sitting(write, Brain({"part": "x", "where": "end", "first": "One."}, []), clock)
        t._sitting("write with me")
        self.assertEqual(t.why, "window closed")
        t, *_ = sitting(FakeWrite(THEIRS), Brain({"part": "x", "where": "end", "first": "One."}, []))
        t._sitting("write with me")
        self.assertEqual(t.why, "nobody writing")

    def test_nothing_to_take_is_said_and_nothing_written(self):
        write = FakeWrite(THEIRS)
        t, _sent, said, _c = sitting(write, Brain({"say": "hm"}, []))
        t._sitting("write with me")
        self.assertEqual(write.text, THEIRS)
        self.assertEqual(said, ["I couldn't find a part to take there."])


class Words(unittest.TestCase):
    def test_what_asks_it_to_write_alongside(self):
        for said in ("can you start writing as well lets write together", "keep goin", "keep going", "let's write this together",
                     "you take the next section", "write with me", "carry on writing", "write the rest"):
            self.assertTrue(wants_together(said), said)
        for said in ("write the next line", "what do you think of this?", "next sentence please", "open write"):
            self.assertFalse(wants_together(said), said)

    def test_stop_and_take_out(self):
        self.assertTrue(wants_stop("ok stop"))
        self.assertTrue(wants_stop("that's enough, I'll take it from here"))
        self.assertFalse(wants_stop("the forums never stop being weird, put that in, and more besides about the regulars"))
        self.assertTrue(wants_out("take your part out"))
        self.assertTrue(wants_out("delete what you wrote"))

    def test_its_words_and_theirs(self):
        self.assertEqual(tail("short"), "short")
        self.assertTrue(("a " * 40 + "the very end of it.").endswith(tail("a " * 40 + "the very end of it.")))
        self.assertLessEqual(len(tail("word " * 50)), 60)
        self.assertEqual(theirs_only("Mine. Theirs. Mine two.", ["Mine.", " Mine two."]), " Theirs. ")
        self.assertEqual(added("Hello there.", "Hello there. And more."), "And more.")
        self.assertEqual(added("same", "same"), "")

    def test_a_persons_pace(self):
        rng = random.Random(2)
        letters = [human_gap("a", rng) for _ in range(200)]
        self.assertTrue(60 <= sum(letters) / len(letters) <= 220, sum(letters) / len(letters))   # (about a letter a seventh of a second)
        self.assertGreater(min(human_gap(".", rng) for _ in range(50)), 700)                    # (a breath after a sentence)
        self.assertGreater(min(human_gap(",", rng) for _ in range(50)), 300)


if __name__ == "__main__":
    unittest.main()
