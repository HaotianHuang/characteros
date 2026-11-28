"""The Fox's eyes (chard/eyes.py): a page that comes up is seen going in, judged by Jev, and what the
Fox made of it shows on its body; a private page is never sent; and the routing of what they say."""
import json
import os
import tempfile
import time
import unittest
from types import SimpleNamespace

from chard import questions as Q
from chard.eyes import Eyes, first_words, react, react_to_held, title_words
from chard.jev import Answers, Scripted


def answers(**given):
    raw = {}
    for name, value in given.items():
        if isinstance(value, tuple):
            raw[name] = {"type": "choice", "choice": value[0], "probabilities": {value[0]: value[1]}}
        elif name == "interest":
            raw[name] = {"type": "score", "score": value}
        else:
            raw[name] = {"type": "noul", "noul": value}
    return Answers({"answers": raw})


class ReactTest(unittest.TestCase):
    def test_private_comes_first_and_is_not_kept(self):
        r = react(answers(private=0.95, their_interest=0.99, activity=("chores", 0.9)), has_goal=True, interests=["F1"])
        self.assertEqual((r.anim, r.kind, r.keep), ("away", "private", False))

    def test_broken_page_puzzles_it(self):
        self.assertEqual(react(answers(broken=0.98), False).anim, "puzzled")

    def test_on_goal_and_a_wander(self):
        self.assertEqual(react(answers(on_goal=0.9, activity=("writing", 1.0)), True).chip, "your work")
        r = react(answers(on_goal=0.05, pastime=0.95, activity=("watching", 0.9)), True)
        self.assertEqual((r.anim, r.kind, r.facts["wander"]), ("sideeye", "pastime", True))
        # (no goal said: a pastime is nobody's business)
        self.assertFalse(react(answers(on_goal=0.05, pastime=0.95, activity=("watching", 0.9)), False).facts["wander"])

    def test_one_of_their_things_and_the_tone(self):
        self.assertEqual(react(answers(their_interest=0.97), False, interests=["Borges"]).anim, "perk")
        self.assertEqual(react(answers(tone=("heavy", 0.9)), False).anim, "solemn")
        self.assertEqual(react(answers(tone=("heated", 0.8)), False).anim, "wary")

    def test_unsure_answers_fall_through_to_what_they_are_doing(self):
        r = react(answers(private=0.5, broken=0.5, activity=("reading_to_learn", 0.8), interest=0.8), False)
        self.assertEqual((r.anim, r.chip), ("think", "reading along"))

    def test_title_words(self):
        self.assertEqual(title_words("What is Ownership? - The Rust Programming Language"), ["What", "is", "Ownership?"])
        self.assertEqual(len(title_words("one two three four five six seven eight nine")), 8)


class Shell:
    def __init__(self):
        self.sent = []

    def _send(self, **cmd):
        self.sent.append(cmd)
        return {"ok": True}


class Journal:
    def __init__(self):
        self.rows = []

    def record(self, character, action, args, allowed, undo=None):
        self.rows.append((action, args))


def tab(url, title, host):
    return SimpleNamespace(id=7, url=url, title=title, host=host)


class EyesTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        with open(self.path, "w") as f:
            json.dump([{"when": "Squid Game", "answers": {
                "pastime": {"type": "noul", "noul": 0.97}, "on_goal": {"type": "noul", "noul": 0.02},
                "activity": {"type": "choice", "choice": "watching", "probabilities": {"watching": 0.95}}}}], f)
        self.jev, self.shell, self.journal = Scripted(self.path), Shell(), Journal()
        self.busy = False
        self.eyes = Eyes(self.jev, "fox", stage=self.shell, journal=self.journal, busy=lambda: self.busy,
                         goal=lambda: "finishing the grant application", interests=lambda: ["rock climbing"])
        self.window = SimpleNamespace(id=3, x=100, y=50, w=900, h=600)

    def tearDown(self):
        os.unlink(self.path)

    def wait(self):
        until = time.time() + 3
        while time.time() < until and not self.journal.rows:
            time.sleep(0.02)

    def test_a_page_is_seen_going_in_then_what_it_made_of_it(self):
        self.eyes.arrived(tab("https://netflix.com/watch/1", "Squid Game: Season 3 | Netflix", "netflix.com"), self.window)
        self.wait()
        cmds = [c["cmd"] for c in self.shell.sent]
        self.assertEqual(cmds[:4], ["face", "look", "anim", "takein"])
        self.assertEqual(self.shell.sent[2]["name"], "read")
        self.assertIn("Squid", self.shell.sent[3]["words"])
        purpose, state, questions = self.jev.asked[0]
        self.assertEqual(state["working_on"], "finishing the grant application")
        self.assertIn("on_goal", questions)
        self.assertEqual(self.journal.rows[0][0], "took_in")
        until = time.time() + 2
        while time.time() < until and self.shell.sent[-1].get("chip") is None:
            time.sleep(0.02)
        self.assertEqual(self.shell.sent[-1]["chip"], "not the work...")
        self.assertIn({"cmd": "anim", "name": "sideeye"}, self.shell.sent)
        self.assertTrue(self.eyes.wandering("https://netflix.com/watch/1#t=3"))

    def test_a_private_page_is_never_sent_and_it_looks_away(self):
        self.eyes.arrived(tab("https://my.commbank.com.au/netbank", "NetBank - Accounts", "my.commbank.com.au"), self.window)
        self.wait()
        self.assertEqual(self.jev.asked, [])
        self.assertIn({"cmd": "anim", "name": "away"}, self.shell.sent)
        self.assertFalse(any(c.get("words") for c in self.shell.sent))
        self.assertIsNone(self.eyes.about("https://my.commbank.com.au/netbank"))

    def test_its_own_pages_are_not_for_judging(self):
        """Their start page, the notebook: written by CharacterOS itself. (It took the start page for "a game".)"""
        self.eyes.arrived(tab("file:///home/dana/.local/state/characteros/start.html", "Home", ""), self.window)
        self.eyes.arrived(tab("file:///home/dana/.local/state/characteros/notebook.html", "Notebook", ""), self.window)
        time.sleep(0.2)
        self.assertEqual(self.jev.asked, [])
        self.assertEqual(self.shell.sent, [])
        from chard.eyes import own_page
        self.assertFalse(own_page("file:///home/dana/Documents/start.html"), "a page of theirs, of the same name")

    def test_busy_it_still_judges_but_does_not_turn_to_look(self):
        self.busy = True
        self.eyes.arrived(tab("https://doc.rust-lang.org/book", "The Rust Book", "doc.rust-lang.org"), self.window)
        self.wait()
        self.assertEqual(self.shell.sent, [])
        self.assertEqual(len(self.jev.asked), 1)

    def test_the_same_page_again_soon_is_not_taken_in_twice(self):
        t = tab("https://doc.rust-lang.org/book", "The Rust Book", "doc.rust-lang.org")
        self.eyes.arrived(t, self.window)
        self.wait()
        self.eyes.arrived(t, self.window)
        time.sleep(0.1)
        self.assertEqual(len(self.jev.asked), 1)

    def test_it_keeps_them_company_on_a_page_worth_it_and_lives_its_own_life_otherwise(self):
        self.eyes.browser_window = lambda: self.window
        self.eyes.arrived(tab("https://netflix.com/watch/1", "Squid Game: Season 3 | Netflix", "netflix.com"), self.window)
        self.wait()
        self.assertIsNone(self.eyes.attending())   # (a wander from their work: no keeping them company in it)
        with open(self.path, "w") as f:
            json.dump([{"when": "Ownership", "answers": {"activity": {"type": "choice", "choice": "reading_to_learn",
                                                                      "probabilities": {"reading_to_learn": 0.95}}}}], f)
        self.journal.rows.clear()
        self.eyes.arrived(tab("https://doc.rust-lang.org/book", "What is Ownership?", "doc.rust-lang.org"), self.window)
        self.wait()
        anim, spot = self.eyes.attending()
        self.assertEqual(anim, "read")
        self.assertEqual(spot, (160, 50 + 180))
        self.eyes.browser_window = lambda: None    # (gone to another program)
        self.assertIsNone(self.eyes.attending())
        self.eyes.browser_window = lambda: self.window
        self.busy = True                            # (doing what they asked)
        self.assertIsNone(self.eyes.attending())

    def test_no_judgment_is_no_reaction(self):
        with open(self.path, "w") as f:
            json.dump([{"when": "", "fail": True}], f)
        self.eyes.arrived(tab("https://example.org/a", "A page", "example.org"), self.window)
        time.sleep(0.3)
        self.assertEqual(self.journal.rows, [])
        self.assertIsNone(self.eyes.about("https://example.org/a"))
        self.assertEqual(self.shell.sent[-1], {"cmd": "anim", "name": "idle"})


class HeldTest(unittest.TestCase):
    """A post they stayed on, a clip they watched again: its words go in, and its face follows Jev."""
    def test_the_truth_table(self):
        self.assertEqual(react_to_held(answers(tone=("heavy", 0.9), funny=0.9)).anim, "solemn")
        self.assertEqual(react_to_held(answers(funny=0.92)).kind, "funny")
        self.assertEqual(react_to_held(answers(tone=("heated", 0.8))).anim, "wary")
        self.assertEqual(react_to_held(answers(their_interest=0.9), interests=["F1"]).chip, "one of your things")
        self.assertEqual(react_to_held(answers(their_interest=0.9)).anim, "read")   # (no interests known: not a claim)
        self.assertEqual(react_to_held(answers(interest=2.4)).anim, "perk")
        self.assertEqual(react_to_held(answers(funny=0.5, interest=1.0)).chip, "reading it with you")

    def test_first_words(self):
        self.assertEqual(first_words("  a  b c "), ["a", "b", "c"])
        self.assertEqual(first_words("one two three four five six seven eight")[-1], "…")

    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        self.addCleanup(os.unlink, self.path)
        with open(self.path, "w") as f:
            json.dump([{"when": "Verstappen", "answers": {"their_interest": {"type": "noul", "noul": 0.96}}}], f)
        self.jev, self.shell, self.journal = Scripted(self.path), Shell(), Journal()
        self.eyes = Eyes(self.jev, "fox", stage=self.shell, journal=self.journal, interests=lambda: ["Formula 1"])
        self.window = SimpleNamespace(id=3, x=100, y=50, w=900, h=600)

    def test_a_post_they_stayed_on(self):
        event = {"type": "item.lingered", "what": "Verstappen takes pole in Las Vegas by a tenth", "host": "x.com", "page": "Home / X",
                 "top": 0.5}
        self.assertTrue(self.eyes.held_by(event, self.window))
        until = time.time() + 3
        while time.time() < until and not self.journal.rows:
            time.sleep(0.02)
        purpose, state, questions = self.jev.asked[0]
        self.assertEqual((purpose, state["their_interests"]), ("held", ["Formula 1"]))
        takein = next(c for c in self.shell.sent if c["cmd"] == "takein")
        self.assertEqual(takein["words"][0], "Verstappen")
        self.assertEqual(takein["from"], [160, 50 + 115 + 0.5 * (600 - 115) + 30])   # (from where the post is on their screen)
        self.assertEqual(self.journal.rows[0][1]["made_of_it"], "one of your things")
        self.assertIn({"cmd": "anim", "name": "perk"}, self.shell.sent)

    def test_not_from_a_private_page_and_not_while_busy(self):
        self.assertFalse(self.eyes.held_by({"type": "item.lingered", "what": "Payment to J Smith", "host": "my.commbank.com.au"}))
        self.eyes.busy = lambda: True
        self.assertFalse(self.eyes.held_by({"type": "item.lingered", "what": "a post", "host": "x.com"}))
        self.assertFalse(self.eyes.held_by({"type": "item.lingered", "what": "", "host": "x.com"}))
        time.sleep(0.05)
        self.assertEqual(self.jev.asked, [])


class RoutingTest(unittest.TestCase):
    def company(self, script):
        from chard.company import Company
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        self.addCleanup(os.unlink, path)
        with open(path, "w") as f:
            json.dump(script, f)
        c = Company.__new__(Company)
        c.jev, c.kid, c.journal, c.dock = Scripted(path), False, Journal(), {"web": {}, "files": {}, "write": {}}
        c.backend = SimpleNamespace(list_windows=lambda: [])
        c.tab_now = lambda: None
        c.fox = SimpleNamespace(runtime=SimpleNamespace(pack=SimpleNamespace(id="fox")))
        self.sent = []
        c.send = lambda **cmd: self.sent.append(cmd)
        return c

    def choice(self, option, p):
        return {"type": "choice", "choice": option, "probabilities": {option: p}}

    def test_a_sure_close_is_done_at_once(self):
        c = self.company([{"when": "shut", "answers": {"ability": self.choice("close", 0.98), "close_what": self.choice("close tab", 0.9)}}])
        self.assertEqual(c.routed_deed("shut this"), "close tab")
        takein = next(cmd for cmd in self.sent if cmd["cmd"] == "takein")   # (seen going in, and understood)
        self.assertEqual((takein["words"], takein["chip"]), (["shut", "this"], "closing it"))

    def test_an_unsure_or_open_ended_one_goes_to_the_turn(self):
        c = self.company([{"when": "stuck", "answers": {"ability": self.choice("write_line", 0.35)}},
                          {"when": "think", "answers": {"ability": self.choice("talk", 0.99)}}])
        self.assertEqual(c.routed_deed("I'm stuck"), "")
        self.assertEqual(c.routed_deed("what do you think"), "")
        self.assertEqual(self.sent, [])   # (nothing done at once: the turn shows what it understood)
        self.assertEqual(c.wanted("what do you think"), ("talk", 0.99))

    def test_a_program_that_is_not_on_the_dock_is_not_opened(self):
        c = self.company([{"when": "", "answers": {"ability": self.choice("open_program", 0.95),
                                                   "open_what": self.choice("open terminal", 0.9)}}])
        self.assertEqual(c.routed_deed("open a terminal"), "")
        c.dock["terminal"] = {}
        c._routed = (None, None)
        self.assertEqual(c.routed_deed("open a terminal"), "open terminal")

    def test_a_goal_said_any_way_at_all(self):
        from chard.attention import goal_words, heard_goal
        said = "gotta get these slides done before lunch"
        self.assertEqual(heard_goal(said), "")   # (the phrases miss it)
        c = self.company([{"when": "gotta", "answers": {"ability": self.choice("set_goal", 0.61),
                                                         "states_a_goal": {"type": "noul", "noul": 0.98},
                                                         "asks_a_question": {"type": "noul", "noul": 0.08}}},
                          {"when": "any tips", "answers": {"ability": self.choice("talk", 0.96), "states_a_goal": {"type": "noul", "noul": 0.82},
                                                       "asks_a_question": {"type": "noul", "noul": 0.98}}},
                          {"when": "call mum", "answers": {"ability": self.choice("remind", 1.0), "states_a_goal": {"type": "noul", "noul": 0.84},
                                                      "asks_a_question": {"type": "noul", "noul": 0.06}}}])
        self.assertEqual(c.routed_deed(said), "")   # (not a deed: the daemon sets the goal)
        self.assertTrue(Q.is_goal(c.route(said)))
        self.assertFalse(Q.is_goal(c.route("I need to finish my essay, any tips?")))   # (a question: for a turn)
        self.assertFalse(Q.is_goal(c.route("remind me to call mum at 5")))            # (a thing to do)
        self.assertEqual(goal_words(said), "get these slides done before lunch")
        self.assertEqual(goal_words("ok so today I need to sort out my tax return"), "sort out my tax return")
        self.assertEqual(goal_words("Let's write the grant application now"), "write the grant application")
        self.assertEqual(goal_words("focus: thesis intro"), "thesis intro")

    def test_without_jev_nothing_is_routed(self):
        c = self.company([])
        c.jev = None
        self.assertEqual(c.routed_deed("close everything"), "")
        self.assertEqual(c.wanted("close everything"), (None, 0.0))


class RingInPageTest(unittest.TestCase):
    """Pointing at words in a page: the ring and what it said go into the page itself, so they stay
    with the words when the page scrolls; nothing is drawn on the screen over it."""
    def company(self, found):
        from unittest import mock
        from chard.browser import FakeBrowser
        from chard.company import Company
        c = Company.__new__(Company)
        tab = SimpleNamespace(id=5, url="https://news.example/item", title="Thread", host="news.example")
        window = SimpleNamespace(id=1, x=68, y=22, w=1208, h=647, bar=0, app_id="chromium-browser", focused=True)
        c.link = FakeBrowser()
        c.link.found = found
        c.link.viewport_of = lambda tab_id: [1206, 530]
        c.tab_now = lambda: tab
        c.fox = SimpleNamespace(runtime=SimpleNamespace(pack=SimpleNamespace(id="fox", name="Fox")))
        c.owl, c.pending, c.journal = None, None, Journal()
        self.said, self.sent, self.located = [], [], []
        c.pilot = SimpleNamespace(_front=lambda tab_of: (window, tab, [window]), _speak=lambda job, text: self.said.append(text),
                                  locate=lambda *a, **k: self.located.append(a) or (100, 100, 50, 20), nods=SimpleNamespace(stopped=False))
        c.send = lambda **cmd: self.sent.append(cmd) or {}
        c.where_pointer = lambda: None
        self.patch = mock.patch("chard.company.time.sleep", lambda s: None)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        return c

    def test_the_ring_and_its_note_go_into_the_page(self):
        c = self.company({"the board is a proxy": {"box": [394, 240, 347, 13.5], "size": [1206, 530]}})
        self.assertTrue(c.point({"words": "the board is a proxy", "say": "Wrong on boards."}, job=None, wait=0.01))
        self.assertEqual(c.link.rings, [(5, "the board is a proxy", "Wrong on boards.")])
        self.assertFalse(any(cmd["cmd"] == "mark" for cmd in self.sent))     # (no ring on the screen, to be left behind)
        self.assertIn({"cmd": "pilot", "on": False}, self.sent)               # (and its cursor gets out of the way)
        self.assertEqual(self.located, [])
        self.assertEqual(self.said, ["Wrong on boards."])

    def test_not_in_a_page_it_rings_on_the_screen_as_before(self):
        c = self.company({})
        c.point({"words": "Save", "say": "There."}, job=None, wait=0.01)
        self.assertTrue(any(cmd["cmd"] == "mark" for cmd in self.sent))
        self.assertEqual(len(self.located), 1)


class ContextLabelsTest(unittest.TestCase):
    def test_what_a_turn_was_sent_in_a_few_words(self):
        from chard.company import context_labels
        seen = {"they_said": "what do you make of this?", "page": {"title": "Borges", "text": "word " * 2400},
                "the_notebook_you_keep_together": [{"text": "x"}], "in_the_browser": {"on_their_screen_now": ["a"]},
                "earlier_in_this_conversation": []}
        self.assertEqual(context_labels(seen, picture=True),
                         ["the page (2.4k words)", "your words", "our notebook", "what's on screen", "a screenshot"])
        self.assertEqual(context_labels({"page": {"title": "t"}}), ["the page's title"])


class NotedTest(unittest.TestCase):
    """Words they select or copy (what "this" means, if they ask) are seen going into the Fox."""
    def setUp(self):
        self.jev, self.shell, self.journal = Scripted(os.devnull), Shell(), Journal()
        self.eyes = Eyes(self.jev, "fox", stage=self.shell, journal=self.journal)
        self.window = SimpleNamespace(id=3, x=100, y=50, w=900, h=600)

    def test_a_selection_then_copying_it(self):
        self.assertTrue(self.eyes.noted({"type": "page.selected", "what": "the map of the Empire", "host": "a.org", "top": 0.2}, self.window))
        takein = next(c for c in self.shell.sent if c["cmd"] == "takein")
        self.assertEqual((takein["words"], takein["chip"]), (["the", "map", "of", "the", "Empire"], "noted: your selection"))
        self.assertEqual(self.journal.rows, [("noted", {"what": "selected", "words": 5})])   # (how many words, never which)
        self.shell.sent.clear()
        self.eyes.noted({"type": "page.copied", "what": "the map of the Empire", "host": "a.org"}, self.window)
        self.assertEqual(self.shell.sent, [{"cmd": "takein", "who": "fox", "chip": "copied: I have it too", "kind": "reading", "seconds": 2.5}])
        self.assertEqual(self.jev.asked, [])   # (nothing judged, nothing sent)

    def test_still_choosing_is_shown_once_and_never_on_a_private_page(self):
        self.eyes.noted({"type": "page.selected", "what": "one two three", "host": "a.org"}, self.window)
        n = len(self.shell.sent)
        self.eyes.noted({"type": "page.selected", "what": "one two three four", "host": "a.org"}, self.window)
        self.assertEqual(len(self.shell.sent), n)
        self.assertFalse(Eyes(self.jev, "fox", stage=self.shell).noted({"type": "page.copied", "what": "BSB 062 000", "host": "my.commbank.com.au"}))


class JournalTest(unittest.TestCase):
    def test_what_reached_the_fox_reads_as_a_sentence(self):
        from chard.__main__ import seen_line
        took = {"action": "took_in", "args": {"page": "Your accounts", "made_of_it": "private: not looking", "kept": False, "ms": 246,
                                              "judged": {"private": 0.99, "tone": ["neutral", 1.0]}}}
        self.assertEqual(seen_line(took), 'took in the page "Your accounts" -> private: not looking (not kept)  '
                                          '[Jev 246 ms: private 0.99, tone neutral (1.00)]')
        routed = {"action": "routed", "args": {"words": 5, "ms": 236, "judged": {"ability": ["close", 0.92]}}}
        self.assertIn("wants: close (0.92)", seen_line(routed))
        self.assertEqual(seen_line({"action": "reading_for_a_turn", "args": {"took_in": ["the page (42 words)", "your words"]}}),
                         "sent to Claude for a turn: the page (42 words), your words")
        self.assertIsNone(seen_line({"action": "close_tab", "args": {}}))


class QuestionsTest(unittest.TestCase):
    def test_goal_and_interest_questions_only_when_known(self):
        self.assertNotIn("on_goal", Q.page_questions(False, False))
        self.assertIn("their_interest", Q.page_questions(False, True))
        for q in Q.page_questions(True, True).values():
            self.assertIn(q["type"], ("noul", "choice", "score"))
            self.assertTrue(q["instructions"])


if __name__ == "__main__":
    unittest.main()
