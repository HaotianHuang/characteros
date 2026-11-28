"""Act II, undo the world: scrub the Fox's tail backwards and the whole desk rewinds (chard/tape.py)."""
import contextlib
import io
import json
import threading
import time
import unittest

from chard import tape as tapes
from chard.browser import FakeBrowser, Tab
from chard.pilot import Job
from shell.body import Body
from shell.cast import TAPE_NOTCH, Cast
from tests.unit.test_company import Brain, WriteFake, browser, editor, pilot_for
from tests.unit.test_depth import run, send


class Frames(unittest.TestCase):
    def tape(self, solid=(True, True, True)):
        self.did = []
        t = tapes.Tape("job", files=(lambda: self.did.append("files back"), lambda: self.did.append("files forward")))
        for i, s in enumerate(solid, 1):
            t.add(f"step {i}", back=lambda i=i: self.did.append(f"back {i}"), forward=lambda i=i: self.did.append(f"forward {i}"), solid=s)
        return t

    def test_back_to_the_start_newest_first_and_the_files_last(self):
        t = self.tape()
        self.assertEqual(t.go(0), 0)
        self.assertEqual(self.did, ["back 3", "back 2", "back 1", "files back"])

    def test_and_forward_again_the_files_first(self):
        t = self.tape()
        t.go(0)
        self.did.clear()
        self.assertEqual(t.go(2), 2)
        self.assertEqual(self.did, ["files forward", "forward 1", "forward 2"])

    def test_not_back_past_a_step_that_cannot_be_taken_back(self):
        t = self.tape(solid=(True, False, True))
        self.assertEqual(t.floor, 2)
        self.assertEqual(t.go(0), 2)
        self.assertEqual(self.did, ["back 3"])
        self.assertTrue(t.can_scrub())
        self.assertFalse(self.tape(solid=(True, True, False)).can_scrub())

    def test_a_step_with_no_way_back_is_a_floor(self):
        t = tapes.Tape()
        t.add("typed", back=lambda: None, forward=None)
        self.assertEqual(t.floor, 1)

    def test_scrubbed_on_while_it_rewinds_it_follows(self):
        t = self.tape()
        moved, slow = [], threading.Event()
        t.steps[2]["back"] = lambda: (slow.wait(1), self.did.append("back 3"))
        t.want(1, moved.append)
        t.want(0, moved.append)   # (pulled further while the first step back is still going)
        slow.set()
        for _ in range(100):
            if t.at == 0 and not t._working:
                break
            time.sleep(0.01)
        self.assertEqual(t.at, 0)
        self.assertEqual(moved, [2, 1, 0])
        self.assertEqual(self.did, ["back 3", "back 2", "back 1", "files back"])

    def test_a_step_that_goes_wrong_does_not_stop_the_rest(self):
        t = self.tape()
        t.steps[1]["back"] = lambda: 1 / 0
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            self.assertEqual(t.go(0), 0)
        self.assertEqual(self.did, ["back 3", "back 1", "files back"])
        self.assertIn("ZeroDivisionError", said.getvalue())

    def test_stopped_a_scrub_under_way_ends_after_the_step_in_hand(self):
        t = self.tape()
        gate = threading.Event()
        t.steps[2]["back"] = lambda: (self.did.append("back 3"), gate.wait(2))
        t.want(0)
        time.sleep(0.05)
        stopper = threading.Thread(target=t.stop)
        stopper.start()
        gate.set()
        stopper.join(3)
        self.assertEqual(t.at, 2)
        self.assertEqual(self.did, ["back 3"], "no further than the step it was on")

    def test_what_each_frame_was(self):
        t = self.tape()
        self.assertEqual(t.frame_label(0), "before I began")
        self.assertEqual(t.frame_label(2), "after: step 2")


class TheDesk(unittest.TestCase):
    def setUp(self):
        self.link = FakeBrowser([Tab(5, "https://a.example/", "A", True)])
        self.focused = []
        self.t = tapes.Tape()

    def test_a_tab_it_opened_is_closed_and_opened_again_under_its_new_id(self):
        before = tapes.desk(self.link, browser(), self.link.tabs()[0])
        self.link._tabs.append(Tab(6, "https://b.example/", "B", False))
        after = tapes.desk(self.link, browser(), self.link.tabs()[0])
        self.assertTrue(tapes.changed(before, after))
        back, forward = tapes.between(self.t, before, after, link=self.link)
        back()
        self.assertEqual(self.link.closed, [6])
        forward()
        self.assertEqual(self.link.opened, ["https://b.example/"])
        self.assertEqual(self.t.tab(6), 901)
        back()
        self.assertEqual(self.link.closed, [6, 901], "the second time, by its new id")

    def test_a_page_it_went_to_is_gone_back_from_in_the_tabs_own_history(self):
        before = {"front": 3, "tab": 5, "url": "https://a.example/", "scroll": 0, "tabs": {5: "https://a.example/"}}
        after = dict(before, url="https://a.example/next", scroll=900, tabs={5: "https://a.example/next"})
        back, forward = tapes.between(self.t, before, after, link=self.link)
        back()
        forward()
        self.assertEqual(self.link.went, [(5, "back"), (5, "forward")])
        self.assertFalse(getattr(self.link, "scrolls", {}), "history keeps its own scroll")

    def test_a_page_it_scrolled_is_scrolled_back(self):
        before = {"front": 3, "tab": 5, "url": "https://a.example/", "scroll": 120, "tabs": {5: "https://a.example/"}}
        after = dict(before, scroll=1400)
        self.assertTrue(tapes.changed(before, after))
        self.assertFalse(tapes.changed(before, dict(before, scroll=130)), "a few pixels is not a move")
        back, forward = tapes.between(self.t, before, after, link=self.link)
        back()
        self.assertEqual(self.link.scrolls[5], 120)
        forward()
        self.assertEqual(self.link.scrolls[5], 1400)

    def test_the_window_in_front_comes_back_to_the_front(self):
        before, after = {"front": 3, "tabs": {}}, {"front": 9, "tabs": {}}
        back, forward = tapes.between(self.t, before, after, focus=self.focused.append)
        back()
        forward()
        self.assertEqual(self.focused, [3, 9])

    def test_its_words_go_with_the_step(self):
        words = []
        back, forward = tapes.between(self.t, {"tabs": {}}, {"tabs": {}}, back_text=lambda: words.append("out"),
                                      forward_text=lambda: words.append("in"))
        back()
        forward()
        self.assertEqual(words, ["out", "in"])

    def test_which_steps_can_be_taken_back(self):
        self.assertTrue(tapes.solid({"do": "edit"}, False))
        self.assertTrue(tapes.solid({"do": "go"}, False))
        self.assertFalse(tapes.solid({"do": "click"}, True), "one it asked about first")
        self.assertFalse(tapes.solid({"do": "type"}, False))
        self.assertFalse(tapes.solid({"do": "forget"}, False))
        self.assertFalse(tapes.solid({"do": "remind"}, False))

    def test_a_few_words_for_each_notch(self):
        self.assertEqual(tapes.label_of({"do": "edit"}, editor(title="essay.md - Write")), "wrote in essay.md")
        self.assertEqual(tapes.label_of({"do": "click", "label": "Breads"}), "pressed Breads")
        self.assertEqual(tapes.label_of({"do": "go"}), "went to a page")


class Piloted(unittest.TestCase):
    def test_a_job_in_write_scrubbed_back_to_before_it_began_and_forward_again(self):
        one = {"do": "edit", "more": True, "edits": [{"find": "slow and brown", "put": "slow, brown"}]}
        two = {"do": "edit", "more": False, "edits": [{"find": "We swam.", "put": "We swam twice."}]}
        p, stage, _said = pilot_for([editor(id=21, pid=777, app_id="org.characteros.Write", title="letter - Write")],
                                    Brain(json.dumps(one), json.dumps(two)))
        p.leash.allowed.add("write")
        p.leash.dock["write"]["window"] = "org.characteros.Write"
        p.writing = WriteFake("The river was slow and brown. We swam.")
        p.job = Job("tighten it", "ask")
        p.run(p.job)
        self.assertEqual(p.writing.text, "The river was slow, brown. We swam twice.")
        self.assertIsNotNone(p.tape)
        self.assertEqual(len(p.tape.steps), 2)
        shown = [c for c in stage.sent if c.get("cmd") == "tape" and c.get("labels")][-1]
        self.assertEqual(shown["labels"], ["before I began", "after: wrote in letter", "after: wrote in letter"])
        self.assertEqual((shown["at"], shown["floor"]), (2, 0))
        p.tape.go(0)
        self.assertEqual(p.writing.text, "The river was slow and brown. We swam.")
        p.tape.go(1)
        self.assertEqual(p.writing.text, "The river was slow, brown. We swam.")
        p.tape.go(2)
        self.assertEqual(p.writing.text, "The river was slow, brown. We swam twice.")

    def test_scrubbed_back_then_undone_it_is_not_taken_back_twice(self):
        edit = {"do": "edit", "edits": [{"find": "teh", "put": "the"}]}
        p, _stage, _said = pilot_for([editor(id=21, pid=777, app_id="org.characteros.Write", title="letter - Write")],
                                     Brain(json.dumps(edit)))
        p.leash.allowed.add("write")
        p.leash.dock["write"]["window"] = "org.characteros.Write"
        p.writing = WriteFake("I saw the dog; teh cat")
        p.job = Job("fix it", "ask")
        p.run(p.job)
        p.tape.go(0)
        self.assertEqual(p.writing.text, "I saw the dog; teh cat")
        p.undo()   # ("undo", said after scrubbing it back: there is nothing of its left to take back)
        self.assertEqual(p.writing.text, "I saw the dog; teh cat", "their own 'the' left alone")

    def test_scrubbed_back_and_forward_again_undo_still_takes_it_back(self):
        edit = {"do": "edit", "edits": [{"find": "teh", "put": "the"}]}
        p, _stage, _said = pilot_for([editor(id=21, pid=777, app_id="org.characteros.Write", title="letter - Write")],
                                     Brain(json.dumps(edit)))
        p.leash.allowed.add("write")
        p.leash.dock["write"]["window"] = "org.characteros.Write"
        p.writing = WriteFake("I saw the dog; teh cat")
        p.job = Job("fix it", "ask")
        p.run(p.job)
        p.tape.go(0)
        p.tape.go(1)
        self.assertEqual(p.writing.text, "I saw the dog; the cat")
        self.assertEqual(p.undo(), 1)
        self.assertEqual(p.writing.text, "I saw the dog; teh cat")

    def test_in_a_page_too(self):
        link = FakeBrowser([Tab(5, "https://slate.example/", "Blank Slate", True)], pages={5: {"text": "", "typed": ["Grow"]}})
        edit = {"do": "edit", "edits": [{"find": "Grow", "put": "Grow repeat buyers"}]}
        p, _stage, _said = pilot_for([browser(title="Blank Slate - Chromium")], Brain(json.dumps(edit)), link=link)
        p.job = Job("say what", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        p.tape.go(0)
        p.tape.go(1)
        self.assertEqual([e for _t, e in link.edits][1:], [[{"find": "Grow repeat buyers", "put": "Grow"}], edit["edits"]])

    def test_a_new_job_takes_its_tail_back(self):
        p, stage, _said = pilot_for([editor()], Brain('{"do": "answer", "say": "Yes."}'))
        p.job = Job("is it?", "ask")
        p.run(p.job)
        self.assertIsNone(p.tape, "nothing changed: nothing to scrub")
        self.assertIn({"cmd": "tape", "on": False}, stage.sent)

    def test_taken_back_all_at_once_its_tail_is_let_go(self):
        p, _stage, _said = pilot_for([editor(id=21, pid=777, app_id="org.characteros.Write", title="letter - Write")],
                                     Brain(json.dumps({"do": "edit", "edits": [{"find": "a", "put": "b"}]})))
        p.leash.allowed.add("write")
        p.leash.dock["write"]["window"] = "org.characteros.Write"
        p.writing = WriteFake("a")
        p.job = Job("b it", "ask")
        p.run(p.job)
        self.assertIsNotNone(p.tape)
        p.undo()
        self.assertIsNone(p.tape)
        self.assertFalse(p.scrub(0))


class Tail(unittest.TestCase):
    def make(self, kid=False):
        cast = Cast(Body)
        cast.resize(1280, 720)
        send(cast, cmd="audience", kid=kid)
        send(cast, cmd="spawn", who="fox", x=600)
        run(cast, 2)
        send(cast, cmd="tape", who="fox", labels=["before I began", "after: one", "after: two", "after: three"], at=3, floor=1)
        return cast

    def test_pulled_away_from_its_body_the_desk_goes_back_a_frame_a_notch(self):
        cast = self.make()
        tail = cast.tail_box()
        self.assertIsNotNone(tail)
        x, y = tail[0] + tail[2] / 2, tail[1] + tail[3] * 0.7
        back = -cast.actors["fox"].facing
        _done, result = send(cast, cmd="scrub", x=x, y=y, dx=back * TAPE_NOTCH * 1.5)
        self.assertEqual(result["frame"], 2)
        self.assertIn({"name": "tape.to", "frame": 2}, cast.signals)
        _done, result = send(cast, cmd="scrub", x=x, y=y, dx=back * TAPE_NOTCH * 9)
        self.assertEqual(result["frame"], 1, "no further back than the floor")
        _done, result = send(cast, cmd="scrub", x=x, y=y, dx=-back * TAPE_NOTCH * 9)
        self.assertEqual(result["frame"], 3, "toward its body, forward again, to the end")

    def test_the_notches_and_where_the_desk_has_got_to(self):
        cast = self.make()
        notches, floor = cast.tape_notches()
        self.assertEqual([k for k, _x in notches], [1, 2, 3])
        self.assertAlmostEqual(abs(notches[0][1] - notches[1][1]), TAPE_NOTCH)
        send(cast, cmd="tape", at=2, settle=True)
        scene = send(cast, cmd="scene")[1]["tape"]
        self.assertEqual((scene["at"], scene["desk"], scene["floor"], scene["frames"]), (3, 2, 1, 4))
        self.assertIsNotNone(scene["tail"])

    def test_a_press_elsewhere_is_not_its_tail(self):
        cast = self.make()
        self.assertFalse(cast.scrub_begin(5, 5))

    def test_let_go_of_and_on_a_childs_desktop_there_is_none(self):
        cast = self.make()
        send(cast, cmd="tape", on=False)
        self.assertIsNone(cast.tail_box())
        cast = self.make(kid=True)
        self.assertIsNone(cast.tail_box())


if __name__ == "__main__":
    unittest.main()
