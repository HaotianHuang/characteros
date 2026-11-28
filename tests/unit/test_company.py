"""Logic tests for what the characters do with you on the screen: piloting and showing, leading,
steering, the post, their room, the night shift, and what the shell keeps for each."""
import json
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
from pathlib import Path

from chard import apptext, company, den as rooms, nightshift, pilot as pilots, post, steer
from chard.backend import FakeBackend, Window
from chard.browser import FakeBrowser, Tab
from chard.journal import Journal
from chard.notebook import Notebook
from chard.pilot import SAY_WORDS, Job, Leash, Pilot, compose_address, draft_of, is_risky, parse_step, short
from chard.remembered import Remembered
from shell.cast import Cast
from shell.body import Body

DOCK = {"web": {"id": "web", "label": "Web", "window": "chromium-browser"}, "write": {"id": "write", "label": "Write", "window": "org.xfce.mousepad"},
        "files": {"id": "files", "label": "Files", "window": "thunar"}, "terminal": {"id": "terminal", "label": "Terminal", "window": "foot"}}


def browser(**kw):
    base = dict(id=3, app_id="chromium-browser", title="Recipes - Chromium", x=100, y=40, w=1000, h=640, focused=True, bar=30)
    base.update(kw)
    return Window(**base)


def editor(**kw):
    base = dict(id=9, app_id="org.xfce.mousepad", title="chapter.txt - Mousepad", x=300, y=100, w=700, h=500, focused=True, bar=30)
    base.update(kw)
    return Window(**base)


class Brain:
    """Answers with the steps it is given, one per question."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.asked = []
        self.disabled = None

    def think(self, system, instruction, observed, **kw):
        self.asked.append((system, instruction, observed, kw))
        return self.replies.pop(0) if self.replies else '{"do": "done", "say": "All done."}'


class Stage:
    def __init__(self):
        self.sent = []

    def _send(self, **cmd):
        self.sent.append(cmd)
        return {}


class Hands:
    def __init__(self):
        self.did = []
        self.wide, self.scale, self.at = 1280, 1.0, (0, 0)

    def glide(self, x, y, seconds=0.6, steps=24, sleep=None):
        self.did.append(("glide", x, y))

    def click(self, x=None, y=None, sleep=None):
        self.did.append(("click", x, y))

    def pointer(self, x, y, buttons=0):
        self.did.append(("pointer", x, y, buttons))

    def type(self, text, pace=0.045, sleep=None, rng=None, stop=lambda: False):
        self.did.append(("type", text))
        return len(text)

    def key(self, name, held=None):
        self.did.append(("key", name, held))

    def close(self):
        self.did.append(("close",))


class AppTextFake:
    """A program's text, reached directly (chard/apptext.AppText, without the accessibility bus)."""

    def __init__(self, text, secret=False):
        self.text, self.secret = text, secret

    def read(self, pid):
        return None if self.secret else self.text

    def apply(self, pid, edits):
        if self.secret:
            return {"done": -1}
        made, self.text = apptext.apply_to(self.text, edits)
        return {"done": len(made), "back": [{"find": put, "put": find, "at": start} for start, _e, put, find in reversed(made)]} if made \
            else {"done": 0, "why": "I couldn't find those words in it"}


class WriteFake:
    """Write, the app with a caret for each of them (chard/writing.Writing, without its socket)."""

    def __init__(self, text, caret=0, typing_for=1):
        self.start = self.text = text
        self.caret, self.typing_for = caret, typing_for
        self.paces, self.asked_typing, self.stopped = [], 0, False

    def here(self, pid):
        return pid == 777

    def read(self, pid):
        return {"text": self.text, "caret": self.caret, "fox": len(self.text), "path": "", "typing": False}

    def write(self, pid, edits, pace_ms=None):
        self.paces.append(pace_ms)
        made, self.text = apptext.apply_to(self.text, edits)
        return {"done": len(made), "back": [{"find": put, "put": find, "at": start} for start, _e, put, find in reversed(made)]} if made \
            else {"done": 0, "why": "I couldn't find those words in it"}

    def typing(self, pid):
        self.asked_typing += 1
        self.typing_for -= 1
        return self.typing_for > 0

    def stop(self, pid):
        self.stopped = True


def pilot_for(windows, brain, link=None, seat=None, before=()):
    backend = FakeBackend(windows)
    stage = Stage()
    said = []
    p = Pilot(backend, stage, brain, Journal(), link=link, leash=Leash(("web", "write", "files"), DOCK), seat=seat, seat_before=before,
              make_hands=lambda own: Hands(), say=lambda text, seconds: said.append(text), sleep=lambda s: None, screen=lambda: b"jpeg")
    return p, stage, said


class Steps(unittest.TestCase):
    def test_a_step_is_read_out_of_its_reply(self):
        step = parse_step('Sure:\n```json\n{"do": "click", "x": 410.6, "y": "220", "label": "File", "say": "File, top left."}\n```')
        self.assertEqual((step["do"], step["x"], step["y"], step["label"]), ("click", 410, 220, "File"))

    def test_nonsense_is_being_stuck(self):
        self.assertEqual(parse_step("I would click the button")["do"], "stuck")
        self.assertEqual(parse_step('{"do": "dance"}')["do"], "stuck")
        self.assertEqual(parse_step('{"do": "click", "say": "there"}')["do"], "stuck")   # (no place to press)

    def test_steps_that_cannot_be_undone(self):
        self.assertTrue(is_risky({"do": "click", "label": "Delete forever"}))
        self.assertTrue(is_risky({"do": "click", "label": "Save", "risky": True}))
        self.assertTrue(is_risky({"do": "key", "key": "Enter", "say": "Send it."}))
        self.assertFalse(is_risky({"do": "click", "label": "File"}))
        self.assertFalse(is_risky({"do": "type", "text": "delete this line"}))


class OnALeash(unittest.TestCase):
    def test_only_what_was_allowed(self):
        leash = Leash(("web", "write"), DOCK)
        self.assertEqual(leash.may_touch(editor())[0], True)
        self.assertEqual(leash.may_touch(editor(app_id="foot", title="foot")), (False, "I'm not allowed in Terminal"))
        self.assertFalse(leash.may_touch(editor(app_id="something.else"))[0])

    def test_never_a_password_or_a_payment(self):
        leash = Leash(("web",), DOCK)
        self.assertFalse(leash.may_touch(browser(title="Sign in - Google Accounts - Chromium"))[0])
        self.assertFalse(leash.may_touch(browser(), Tab(1, "https://shop.example/checkout/pay"))[0])
        self.assertTrue(leash.may_touch(browser(), Tab(1, "https://en.wikipedia.org/wiki/Bread"))[0])

    def test_a_sign_in_is_known_by_where_it_is_not_what_the_address_carries(self):
        leash = Leash(("web",), DOCK)
        inbox = "https://mail.google.com/mail/u/0/?service=mail&flowName=GlifWebSignIn&flowEntry=AccountChooser#inbox?compose=GTvV"
        self.assertTrue(leash.may_touch(browser(title="Inbox (6) - Gmail - Chromium"), Tab(1, inbox))[0])   # (just signed into)
        self.assertFalse(leash.may_touch(browser(), Tab(1, "https://accounts.google.com/v3/signin/identifier?continue=x"))[0])
        self.assertFalse(leash.may_touch(browser(), Tab(1, "https://login.example.com/?next=/"))[0])


class Emails(unittest.TestCase):
    def test_a_mailto_is_their_webmail_filled_in(self):
        address = compose_address("mailto:hi@coleroberts.dev?subject=Your%20research&body=Hi%20Cole%2C%0A%0AWhat%20surprised%20you%3F")
        self.assertTrue(address.startswith("https://mail.google.com/mail/?view=cm&fs=1&to=hi@coleroberts.dev&"), address)
        self.assertIn("su=Your%20research", address)
        self.assertIn("body=Hi%20Cole%2C%0A%0AWhat%20surprised%20you%3F", address)
        draft = draft_of(address)
        self.assertEqual((draft["to"], draft["subject"]), ("hi@coleroberts.dev", "Your research"))
        self.assertIsNone(draft_of("https://en.wikipedia.org/wiki/Fox"))

    def test_opening_one_opens_the_draft_and_keeps_hold_of_it(self):
        c = company.Company.__new__(company.Company)
        c.fox, c.journal = None, Journal()
        c.pilot = types.SimpleNamespace(draft=None)
        opened = []
        real = company.subprocess.Popen
        company.subprocess.Popen = lambda args, **kw: opened.append(args[-1])
        try:
            self.assertTrue(c.ability({"do": "open", "url": "mailto:a@b.org?subject=Hello&body=Hi"}, None))
            self.assertTrue(c.ability({"do": "open", "url": "https://en.wikipedia.org/wiki/Fox"}, None))
        finally:
            company.subprocess.Popen = real
        self.assertTrue(opened[0].startswith("https://mail.google.com/mail/?view=cm"), opened)
        self.assertEqual(c.pilot.draft["subject"], "Hello")                     # (still held after the next page)
        self.assertEqual(c.pilot.draft["address"], opened[0])


class Piloting(unittest.TestCase):
    def test_in_a_page_it_presses_inside_the_page_and_never_the_pointer(self):
        link = FakeBrowser([Tab(5, "https://recipes.example/", "Recipes", True)])
        link.viewport = [1000, 560, 2, 1000, 640]       # the page: the bottom 560 of a 640-high window
        brain = Brain('{"do": "click", "x": 400, "y": 300, "label": "Breads", "say": "Breads, in the menu."}',
                      '{"do": "type", "text": "sourdough", "say": "Then the name."}', '{"do": "done", "say": "There it is."}')
        p, stage, said = pilot_for([browser()], brain, link=link)
        p.job = Job("find the sourdough recipe", "show")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        clicks = [a for _tab, actions in link.inputs for a in actions if a["type"] == "click"]
        self.assertEqual(clicks, [{"type": "click", "x": 300, "y": 180}])   # (400-100, 300-(40+640-560))
        self.assertIn({"type": "text", "text": "sourdough", "pace": 45}, [a for _t, acts in link.inputs for a in acts])
        self.assertEqual(p.job.state, "finished")
        self.assertEqual(said[:2], ["Breads, in the menu.", "Then the name."])   # (showing: every step said)
        self.assertEqual(link.released, [5])
        self.assertTrue(any(c.get("cmd") == "pilot" and c.get("job") for c in stage.sent))
        self.assertEqual(stage.sent[-1], {"cmd": "tag", "who": "fox", "text": ""})

    def test_a_program_opened_since_the_seat_gets_the_seat(self):
        seat = Hands()
        brain = Brain('{"do": "click", "x": 500, "y": 140, "label": "File"}', '{"do": "key", "key": "s", "mods": ["ctrl"]}')
        p, _stage, _said = pilot_for([editor(id=21)], brain, seat=seat, before={9})
        p.job = Job("save it")
        p.run(p.job)
        self.assertIn(("click", 500, 140), seat.did)
        self.assertIn(("key", "s", ("ctrl",)), seat.did)

    def test_keys_with_more_than_one_held(self):
        """Ctrl+Shift+T, Ctrl+Alt+M: every modifier it names is held round the key, and let go after, in turn."""
        seat = Hands()
        brain = Brain('{"do": "key", "key": "t", "mods": ["ctrl", "shift", "super"]}')
        p, _stage, _said = pilot_for([editor(id=21)], brain, seat=seat, before={9})
        p.job = Job("bring back the tab")
        p.run(p.job)
        self.assertIn(("key", "t", ("ctrl", "shift")), seat.did)
        import struct
        from unittest import mock
        from chard.hands import Hands as RealHands, KEYS
        hands = RealHands.__new__(RealHands)
        sent = []
        hands.s = mock.Mock(sendall=sent.append)
        hands.key("m", held=("ctrl", "alt"))
        events = [struct.unpack(">BBHI", b)[1::2] for b in sent]   # (down?, keysym)
        self.assertEqual(events, [(1, KEYS["ctrl"]), (1, KEYS["alt"]), (1, ord("m")), (0, ord("m")), (0, KEYS["alt"]), (0, KEYS["ctrl"])])
        sent.clear()
        hands.key("space", held="super")
        hands.key("F8")
        self.assertEqual([struct.unpack(">BBHI", b)[3] for b in sent], [KEYS["super"], 0x20, 0x20, KEYS["super"], 0xFFC5, 0xFFC5],
                         "space is a space, not an s; F8 is F8")
        with self.assertRaises(ValueError):
            hands.key("Spacebar")   # (a name it does not know: never its first letter)

    def test_before_a_step_that_cannot_be_undone_it_waits_for_a_nod(self):
        brain = Brain('{"do": "click", "x": 500, "y": 300, "label": "Delete", "say": "Delete the old draft?"}')
        p, stage, _said = pilot_for([editor(id=21)], brain, seat=Hands(), before=set())
        p.job = Job("tidy up")
        answer = threading.Timer(0.05, lambda: p.nods.signal("no"))
        answer.start()
        p.run(p.job)
        self.assertTrue(any(c.get("cmd") == "pilot_ask" and c.get("to") == [500, 300] for c in stage.sent))
        self.assertNotIn(("click", 500, 300), p.seat.did)   # it did not press it
        self.assertEqual((p.job.state, p.job.why), ("paused", "you said no"))

    def test_it_will_not_go_where_it_is_not_allowed(self):
        p, _stage, _said = pilot_for([editor(app_id="foot", title="foot")], Brain())
        p.job = Job("list the files")
        p.run(p.job)
        self.assertEqual(p.job.state, "stuck")
        self.assertIn("not allowed", p.job.why)

    def test_stopped_it_lets_go_and_carries_on_where_it_was(self):
        brain = Brain('{"do": "type", "text": "Dear Sam,"}', '{"do": "type", "text": " thanks"}')
        seat = Hands()
        p, _stage, _said = pilot_for([editor(id=21)], brain, seat=seat)
        p.job = Job("write to Sam")
        original = p.act

        def act_then_stop(*a):
            out = original(*a)
            p.nods.signal("stop")
            return out
        p.act = act_then_stop
        p.run(p.job)
        self.assertEqual((p.job.state, len(p.job.done)), ("paused", 1))
        p.act = original
        p.run(p.job)   # "carry on"
        self.assertEqual(len(p.job.done), 2)
        self.assertEqual(p.undo(), 2)   # and what it typed can be taken back
        self.assertEqual(seat.did.count(("key", "BackSpace", None)), len("Dear Sam,") + len(" thanks"))

    def test_it_never_takes_their_pointer(self):
        brain = Brain('{"do": "click", "x": 500, "y": 140, "label": "File"}')
        lent = []
        p, _stage, _said = pilot_for([editor(id=21)], brain)          # (no seat of its own for this window)
        p.make_hands = lambda own: lent.append(own) or Hands()
        p.job = Job("open a file")
        p.run(p.job)
        self.assertEqual(p.job.state, "stuck")
        self.assertIn("open it again", p.job.why)
        self.assertEqual(lent, [])                                    # (their pointer was never borrowed)

    def test_on_its_own_seat_its_own_pointer_travels_and_the_shell_draws_only_its_name(self):
        seat = Hands()
        p, stage, _said = pilot_for([editor(id=21)], Brain('{"do": "click", "x": 500, "y": 140, "label": "File"}'), seat=seat)
        p.job = Job("open a file")
        p.run(p.job)
        self.assertEqual(seat.did[:2], [("glide", 500, 140), ("glide", 500, 140)])
        self.assertIn(("click", 500, 140), seat.did)
        cursor = next(c for c in stage.sent if c.get("cmd") == "pilot" and c.get("to"))
        self.assertTrue(cursor["seat"])

    def test_in_a_browser_only_ever_inside_the_page(self):
        seat = Hands()
        p, _stage, _said = pilot_for([browser(id=21)], Brain('{"do": "click", "x": 500, "y": 140, "label": "File"}'), seat=seat)
        p.job = Job("press it")
        p.run(p.job)   # (no page to be had: it does not reach for keys or a pointer the browser would not hear)
        self.assertEqual((p.job.state, p.job.why), ("stuck", "I can't see into that page just now"))
        self.assertFalse([d for d in seat.did if d[0] != "pointer"])

    def test_the_page_in_a_browser_window_is_told_by_its_title(self):
        from chard.browser import tab_for_window
        tabs = [Tab(1, "https://a/", "Recipes", False), Tab(5, "https://slate/", "Blank Slate", True), Tab(9, "https://x/", "News", True)]
        self.assertEqual(tab_for_window(tabs, "Blank Slate - Chromium").id, 5)
        self.assertIsNone(tab_for_window(tabs, "Something else - Chromium"))   # (two windows, neither by that name)
        self.assertEqual(tab_for_window(tabs[:2], "Something else - Chromium").id, 5)   # (one window: its tab)
        from chard.browser import Tab as T
        two = [T(1, "https://github.com/", "GitHub", True), T(2, "https://github.com/repo/x", "GitHub - repo/x", True)]
        self.assertEqual(tab_for_window(two, "GitHub - repo/x - Chromium").id, 2, "its very title, not one it begins with")
        self.assertEqual(tab_for_window(two, "GitHub - Chromium - Dana").id, 1, "a profile's name after it")
        self.assertIsNone(tab_for_window(two[:1], "GitHub - repo/y - Chromium", strict=True), "stale: only its very title")
        link = FakeBrowser(tabs[:2], pages={5: {"text": "", "typed": ["x"]}})
        p, _s, _said = pilot_for([browser(title="Blank Slate - Chromium")], Brain(), link=link)
        self.assertEqual(p._front(lambda: None)[1].id, 5)   # (talking to it: no tab from the watcher, but it finds it)

    def test_a_quiet_moment_from_the_browser_does_not_lose_the_page(self):
        """Talking to it from its box, on a busy machine: the browser has not reported for a few seconds. The
        tabs it last told of still say which page is in the window, by its title (and only by its title)."""
        from chard.browser import BrowserLink, tab_in
        clock = [100.0]
        link = BrowserLink(clock=lambda: clock[0])
        link.report([{"id": 5, "url": "https://t/", "title": "Thread", "active": True}])
        clock[0] += 30
        self.assertEqual(link.tabs(), [], "stale")
        self.assertEqual(tab_in(link, "Thread - Chromium").id, 5)
        self.assertIsNone(tab_in(link, "Something else - Chromium"), "not its title: not trusted")

    def test_leading_finds_the_thing_in_the_page(self):
        link = FakeBrowser([Tab(5, "https://docs.example/", "Docs", True)])
        link.found = {"export": {"box": [600, 20, 80, 30], "size": [1000, 560], "control": True}}
        link.viewport = [1000, 560, 2, 1000, 640]
        p, _stage, _said = pilot_for([browser()], Brain(), link=link)
        self.assertEqual(p.locate("export", tab_of=lambda: link.tabs()[0]), (700, 140, 80, 30))

    def test_leading_elsewhere_looks(self):
        p, _stage, _said = pilot_for([editor()], Brain('{"found": true, "x": 40, "y": 60, "w": 90, "h": 24}'))
        self.assertEqual(p.locate("the File menu"), (40.0, 60.0, 90.0, 24.0))


class Steering(unittest.TestCase):
    def test_a_tug_brings_the_pointer_over(self):
        at = [(100, 100)]
        moved = []

        def move(x, y):
            moved.append((x, y))
            at[0] = (x, y)
        self.assertEqual(steer.tug((400, 600), lambda: at[0], move=move, sleep=lambda s: None), "arrived")
        self.assertAlmostEqual(moved[-1][0], 400, delta=1)
        self.assertAlmostEqual(moved[-1][1], 600, delta=1)

    def test_pull_back_and_it_lets_go(self):
        self.assertEqual(steer.tug((400, 600), lambda: (100, 100), move=lambda x, y: None, sleep=lambda s: None), "let go")

    def test_no_pointer_no_tug(self):
        self.assertEqual(steer.tug((400, 600), lambda: None, move=lambda x, y: None, sleep=lambda s: None), "no hold")

    def test_the_paw_on_the_door(self):
        now = [1000.0]
        through = []
        door = steer.Door(clock=lambda: now[0], on_through=through.append)
        self.assertTrue(door.should_hold("reddit.com"))
        address = door.hold("https://reddit.com/r/all", "reddit.com", "the chapter")
        self.assertFalse(door.should_hold("reddit.com"))   # (not held twice while the paw is up)
        status, kind, page = door.serve(address.split("7878", 1)[1])
        self.assertEqual(status, 200)
        self.assertIn(b"the chapter", page)
        self.assertIn(b"Press Enter again", page)
        key = address.split("k=")[1]
        self.assertEqual(door.serve(f"/paw/through?k={key}"), (303, "text/plain", b"https://reddit.com/r/all"))
        self.assertEqual(through, ["reddit.com"])
        now[0] += 9 * 60
        self.assertFalse(door.should_hold("reddit.com"))   # through once: open for a while
        now[0] += 2 * 60
        self.assertTrue(door.should_hold("reddit.com"))
        self.assertIsNone(door.serve("/paw?k=nonsense"))


def letter(n, sender="Updates", urgent=False, replaces=0, summary="News"):
    return post.letter_from(sender, replaces, "", summary, "Body text", ["default", "Open"], {"urgency": 2 if urgent else 1}, -1, n)


class ThePost(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.carrier = post.Carrier(post.Postbook(self.folder / "post.json"))

    def test_one_in_its_mouth_the_rest_in_line(self):
        self.assertEqual(self.carrier.arrive(letter(1)), "carry")
        self.assertEqual(self.carrier.arrive(letter(2)), "line")
        self.assertEqual(self.carrier.arrive(letter(3, urgent=True)), "line")
        _l, _newly, nxt = self.carrier.answered(1, "open")
        self.assertEqual(nxt["id"], 3)   # (the urgent one goes first)

    def test_kept_back_while_they_are_busy_unless_urgent(self):
        self.assertEqual(self.carrier.arrive(letter(1), busy="deep work"), "satchel")
        self.assertEqual(self.carrier.arrive(letter(2, urgent=True), busy="deep work"), "carry")
        self.assertEqual(self.carrier.kept_while_busy(), 1)
        self.carrier.answered(2, "open")
        self.assertEqual(self.carrier.empty_satchel()["id"], 1)

    def test_waved_off_three_times_running_they_go_in_the_bag(self):
        for n in (1, 2, 3):
            self.carrier.arrive(letter(n))
            _l, newly, _ = self.carrier.answered(n, "waveoff")
        self.assertTrue(newly)
        self.assertEqual(self.carrier.arrive(letter(4)), "satchel")
        self.assertEqual(self.carrier.arrive(letter(5, sender="Mum")), "carry")
        again = post.Postbook(self.folder / "post.json")      # (it remembers across days)
        self.assertTrue(again.keeps_back("Updates"))
        again.opened("Updates")
        self.assertFalse(again.keeps_back("Updates"))

    def test_a_letter_that_replaces_another(self):
        self.carrier.arrive(letter(1, summary="Downloading 10%"))
        self.assertEqual(self.carrier.arrive(letter(2, replaces=1, summary="Downloading 90%")), "updated")
        self.assertEqual(self.carrier.carrying["summary"], "Downloading 90%")

    def test_what_it_learned_is_on_the_memory_page(self):
        for n in (1, 2, 3):
            self.carrier.arrive(letter(n))
            self.carrier.answered(n, "waveoff")
        page = Remembered()
        page.postbook = self.carrier.book
        section = next(s for s in page.sections() if s["key"] == "post")
        self.assertEqual(section["items"][0]["text"], "Updates: kept in the bag")
        self.assertTrue(page.remove("post", "Updates"))
        self.assertFalse(self.carrier.book.keeps_back("Updates"))

    def test_urgency_and_actions_come_through(self):
        got = letter(7, urgent=True)
        self.assertTrue(got["urgent"])
        self.assertEqual(got["actions"], [("default", "Open")])


class Asking(unittest.TestCase):
    def test_what_is_asked_for_outright(self):
        self.assertEqual(company.wants_company("Show me how to make this a PDF"), "show make this a PDF")
        self.assertEqual(company.wants_company("show me how to close a tab"), "show close a tab")
        self.assertEqual(company.wants_company("where's the export button?"), "point export")
        self.assertEqual(company.wants_company("Look up how sourdough starters work"), "look up how sourdough starters work")
        self.assertEqual(company.wants_company("carry this into my draft"), "carry")
        self.assertEqual(company.wants_company("carry on"), "carry on")
        self.assertEqual(company.wants_company("read these tonight please"), "read tonight")
        self.assertEqual(company.wants_company("what do you make of this?"), "")
        self.assertEqual(company.wants_company("carry on from here"), "")   # (that one is "write a line")

    def test_grants_are_kept_in_their_own_config(self):
        where = Path(tempfile.mkdtemp()) / "hands.json"
        self.assertEqual(company.load_grants(where), ["web", "write", "files"])
        company.save_grants(["web", "terminal"], where)
        self.assertEqual(company.load_grants(where), ["terminal", "web"])


class Den:
    """Its browser, with nothing behind it but pages."""

    def __init__(self, pages):
        self.pages = pages
        self.tab, self.tabs = None, []
        self.link = types.SimpleNamespace(find_in_tab=lambda tab, words: {"box": [10, 20, 100, 16]})
        self.sleep = lambda s: None
        self.went, self.noted, self.shown = [], [], []

    def go(self, url, new=False):
        self.went.append((url, new))
        self.tab = 100 + len(self.went)
        self.tabs.append(self.tab)
        return self.pages.get(url.split("?")[0], {})

    def to_screen(self, box, tab=None):
        return [700 + box[0], 100 + box[1]]

    def point_in(self, fx, fy):
        return [round(700 + 500 * fx), round(100 + 500 * fy)]

    def note(self, words, text, name=""):
        self.noted.append((self.tab, words, text))
        return [40, 300, 200, 18]

    def show(self, tab):
        self.shown.append(tab)
        self.tab = tab


class TheirOwnBrowser(unittest.TestCase):
    def test_it_reads_round_the_question_in_tabs_of_its_own_and_leaves_notes(self):
        results = {"links": json.dumps([["Starters, explained", "https://a.example/starter"], ["Shop", "https://shop.example/"],
                                        ["Why starters fail", "https://b.example/fail"]])}
        pages = {rooms.SEARCH.split("?")[0]: results, "https://a.example/starter": {"title": "Starters", "text": "Yeast and bacteria " * 30},
                 "https://b.example/fail": {"title": "Failing", "text": "Temperature matters " * 30}}
        brain = Brain('{"read": [0, 2]}', '{"words": "Yeast and bacteria", "note": "The basics. Skim it."}', '{"words": ""}',
                      '{"said": "It is mostly temperature.", "found": "Page one says yeast; page two says warmth.", "best": [1]}')
        shown, den = [], Den(pages)
        found = rooms.look_up(den, brain, "why my starter fails", show=lambda **room: shown.append(room))
        self.assertEqual(found["best"], ["https://b.example/fail"])
        self.assertEqual([p["url"] for p in found["pages"]], ["https://a.example/starter", "https://b.example/fail"])
        self.assertEqual([new for _u, new in den.went], [False, True, True])        # the search, then a new tab for each page
        self.assertEqual(den.noted, [(102, "Yeast and bacteria", "The basics. Skim it.")])   # a note where one was worth leaving
        self.assertEqual([p["note"] for p in found["pages"]], ["The basics. Skim it.", ""])
        self.assertEqual((den.shown[-1], found["best_tab"]), (103, 103))             # the best page in front at the end
        self.assertIn({"pilot": [710, 120]}, shown)                                  # its cursor went to the link, on the screen
        self.assertIn({"pilot": [740, 400], "ring": True}, shown)                     # and rang the passage it noted
        self.assertIn("Starters, explained", json.dumps(brain.asked[0][2]))
        self.assertIn("The basics. Skim it.", json.dumps(brain.asked[-1][2]))      # (its notes go into what it writes up)

    def test_nothing_found_is_nothing(self):
        den = Den({})
        self.assertIsNone(rooms.look_up(den, Brain(), "anything"))
        self.assertEqual(den.why, "turned away")                                     # (a search page with nothing on it at all)
        self.assertEqual(len(den.went), len(rooms.SEARCHES))                         # (each engine tried in turn)

    def test_turned_away_by_one_engine_it_tries_the_next(self):
        engines = [e.split("?")[0] for e in rooms.SEARCHES]
        pages = {engines[0]: {"text": "Please verify you are human (captcha)", "links": "[]"},
                 engines[1]: {"text": "results", "links": json.dumps([
                     ["Bing's own link here", "https://www.bing.com/images"],
                     ["Geocities, remembered well", "https://www.bing.com/ck/a?!&&p=x&u=a1aHR0cHM6Ly9hLmV4YW1wbGUvZ2Vv&ntb=1"]])},
                 "https://a.example/geo": {"title": "Geocities", "text": "Pages and pages " * 30}}
        brain = Brain('{"read": [0]}', '{"words": ""}', '{"said": "It was big.", "found": "One page.", "best": [0]}')
        found = rooms.look_up(Den(pages), brain, "geocities history")
        self.assertEqual([p["url"] for p in found["pages"]], ["https://a.example/geo"])   # (Bing's wrapped link, unwrapped)

    def test_a_long_question_is_searched_in_a_few_words(self):
        brain = Brain('{"query": "geocities history"}')
        self.assertEqual(rooms.query_for(brain, "could you look into what happened to geocities and why people miss it so much"),
                         "geocities history")
        self.assertEqual(rooms.query_for(Brain(), "geocities history"), "geocities history")   # (short: as it is)

    def test_pictures_come_from_commons_with_whom_to_credit(self):
        def fetch(url):
            if "geocities" not in url:
                return {}
            return {"query": {"pages": {
                "1": {"index": 2, "title": "File:Pond.jpg", "imageinfo": [{"descriptionurl": "https://commons.example/Pond", "url": "p.jpg",
                                                                            "extmetadata": {"LicenseShortName": {"value": "CC BY 2.0"}}}]},
                "2": {"index": 1, "title": "File:GeoCities logo.svg", "imageinfo": [{
                    "descriptionurl": "https://commons.example/Geo", "url": "https://upload.example/geo.svg",
                    "extmetadata": {"LicenseShortName": {"value": "Public domain"}, "Artist": {"value": "<a href='x'>Yahoo!</a>"},
                                    "ImageDescription": {"value": "The logo"}}}]}}}}
        brain = Brain('{"queries": ["geocities", "web counter"]}', '{"use": [0], "why": ["the old logo"]}')
        den = Den({})
        found = rooms.look_up_pictures(den, brain, "pictures of the old internet", fetch=fetch)
        self.assertEqual([p["url"] for p in found["pages"]], ["https://commons.example/Geo",
                                                              "https://www.bing.com/images/search?q=geocities"])   # (and the web's)
        self.assertEqual(found["pages"][0]["by"], "Yahoo!")
        self.assertIn("Public domain, by Yahoo!. the old logo", den.noted[0][2])
        self.assertIn("https://upload.example/geo.svg", found["found"])
        self.assertTrue(den.went[0][0].startswith("https://commons.wikimedia.org/w/index.php?search=geocities"))   # (the wall of them first)
        self.assertEqual(json.loads(json.dumps(brain.asked[1][2]))["pictures"][0]["title"], "GeoCities logo.svg")
        none_fit = Brain('{"queries": ["geocities"]}', '{"use": []}')
        den = Den({})
        web_only = rooms.look_up_pictures(den, none_fit, "pictures of the old internet", fetch=fetch)
        self.assertEqual(den.why, "no free pictures that fit")
        self.assertTrue(den.went[-1][0].startswith("https://www.bing.com/images/search"))   # (the web's, open for them...)
        self.assertIn("Nothing free on Commons quite fits", web_only["said"])               # (...and said as what it found)
        self.assertIn("Check whose", web_only["said"])
        self.assertIn("only shares a word with it", rooms.CHOOSE_PICTURES)
        self.assertTrue(rooms.PICTURES.search("example pictures of old internet i can include"))

    def test_its_window_opens_beside_their_work_without_taking_the_keyboard(self):
        said, tree = [], {"nodes": []}
        screen = [{"name": "Virtual-1", "focused": True, "rect": {"x": 0, "y": 0, "width": 1280, "height": 720}}]

        def sway(*args):
            if args[:1] == ("-t",):
                return json.dumps(screen if args[1] == "get_outputs" else tree)
            said.append(" ".join(args))
            return ""
        link = FakeBrowser([Tab(1, "about:blank", "", True)], pages={1: {"text": "x" * 300}})
        tree["nodes"] = [{"id": 77, "app_id": rooms.APP_ID, "pid": 5, "rect": {"x": 626, "y": 73, "width": 640, "height": 546},
                          "deco_rect": {"height": 30}, "nodes": [], "floating_nodes": []}]
        den = rooms.Den(sway, link, Journal(), popen=lambda *a, **k: None, sleep=lambda s: None)
        self.assertTrue(den.open())
        self.assertIn(f'no_focus [app_id="{rooms.APP_ID}"]', said)
        self.assertIn("[con_id=77] floating enable, resize set 512 446, move position 754 234", said)   # (in the corner)
        self.assertEqual(den.rect(), [626, 43, 640, 576])                       # (for its glow: title bar and all)
        den.go("https://a.example/")                                           # (the blank tab it started with)
        self.assertEqual((den.tab, link.navigated), (1, [(1, "https://a.example/")]))
        link.pages[901] = {"text": "y" * 300}
        den.go("https://b.example/", new=True)
        self.assertEqual((den.tab, den.tabs), (901, [1, 901]))
        self.assertEqual(den.note("the words", "A note."), [40, 300, 200, 18])
        self.assertEqual(link.notes, [(901, "the words", "A note.")])
        den.show(1)
        self.assertEqual(link.activated, [1])
        placed = len(said)
        den.go("https://c.example/")
        self.assertEqual(len(said), placed)   # (once placed, where it is is theirs to say: it is not moved back)


class ItsGlowNeverOverTheirWork(unittest.TestCase):
    def den(self, floating):
        tree = {"nodes": [{"nodes": [], "floating_nodes": floating}]}
        return rooms.Den(lambda *a: json.dumps(tree) if a[:1] == ("-t",) else "", FakeBrowser([]), Journal(),
                         popen=lambda *a, **k: None, sleep=lambda s: None)

    def window(self, app, x, y, w, h):
        return {"id": hash(app) % 1000, "app_id": app, "pid": 5, "rect": {"x": x, "y": y, "width": w, "height": h},
                "deco_rect": {"height": 30}, "nodes": [], "floating_nodes": []}

    def test_on_top_all_of_it_glows(self):
        den = self.den([self.window("org.characteros.Write", 79, 33, 1122, 618), self.window(rooms.APP_ID, 754, 264, 512, 416)])
        self.assertEqual(den.seen_part(), [754, 234, 512, 446])

    def test_behind_their_work_only_the_strip_that_shows(self):
        den = self.den([self.window(rooms.APP_ID, 754, 264, 512, 416), self.window("org.characteros.Write", 79, 33, 1122, 618)])
        self.assertEqual(den.seen_part(), [1201, 234, 65, 417])   # (the edge past Write's right side, nothing over their words)

    def test_wholly_behind_nothing_glows(self):
        den = self.den([self.window(rooms.APP_ID, 300, 200, 400, 300), self.window("org.characteros.Write", 0, 0, 1280, 720)])
        self.assertIsNone(den.seen_part())

    def test_what_a_window_leaves_showing(self):
        self.assertEqual(rooms.uncovered([0, 0, 100, 100], [200, 0, 10, 10]), [[0, 0, 100, 100]])
        self.assertEqual(rooms.uncovered([0, 0, 100, 100], [0, 0, 60, 100]), [[60, 0, 40, 100]])


class APictureIntoTheirWriting(unittest.TestCase):
    """What it found for their piece goes into it: the best picture, after the paragraph it suits, credited."""

    class Write:
        def __init__(self, text):
            self.text, self.put = text, []

        def here(self, pid):
            return pid == 42

        def read(self, pid):
            return {"text": self.text, "caret": len(self.text)}

        def picture(self, pid, path, after="", caption=""):
            self.put.append((str(path), after, caption))
            return {"done": True, "at": 10}

    def company(self, write, brain):
        c = TurnsInCompany.company(TurnsInCompany())
        c.brain = brain
        c.pilot.writing = write
        c.focused = []
        c.backend = types.SimpleNamespace(focus=c.focused.append)
        return c

    def found(self):
        return {"said": "2 pictures...", "found": "...", "pages": [
            {"title": "Pipette gallery.jpg", "url": "https://commons.example/Pipette", "thumb": "https://up.example/thumb/480px-P.jpg",
             "licence": "CC BY-SA 4.0", "by": "A. Person", "why": "a pipette at work", "picture": True},
            {"title": "Web images: pipetting", "url": "https://www.bing.com/images/search?q=pipetting", "note": ""}]}

    def test_the_best_one_goes_in_after_the_paragraph_it_suits_with_whose_it_is(self):
        write = self.Write("The hard thing\n\nI was learning to pipette! it was going to be great.\n\nThen the results came.")
        brain = Brain('{"after": "it was going to be great.", "say": "Under your bit about the pipette."}')
        c = self.company(write, brain)
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(company.pictures, "keep",
                                                                             lambda best: Path(d) / "p.jpg"):
            said = c.put_picture_in(self.found(), types.SimpleNamespace(pid=42, id=7))
        self.assertEqual(said, "Under your bit about the pipette.")
        self.assertEqual(c.focused, [7])                                     # (their piece back in front of its browser)
        path, after, caption = write.put[0]
        self.assertTrue(path.endswith("p.jpg"))
        self.assertEqual(after, "it was going to be great.")
        self.assertEqual(caption, "Pipette gallery, by A. Person, CC BY-SA 4.0, Wikimedia Commons")
        self.assertIn("I was learning to pipette", brain.asked[0][2]["their_text"])
        self.assertTrue(next(e for e in c.journal.read() if e["action"] == "picture_put")["args"]["done"])

    def test_never_a_web_picture_whose_rights_are_unknown_and_never_without_write(self):
        write = self.Write("Text.")
        c = self.company(write, Brain())
        web_only = {"pages": [{"title": "Web images: x", "url": "https://www.bing.com/images/search?q=x"}]}
        self.assertEqual(c.put_picture_in(web_only, types.SimpleNamespace(pid=42)), "")
        self.assertEqual(c.put_picture_in(self.found(), None), "")
        self.assertEqual(write.put, [])

    def test_a_commons_thumbnail_at_another_width(self):
        self.assertEqual(company.pictures.sized("https://up.example/a/thumb/1/12/X.jpg/480px-X.jpg", 960),
                         "https://up.example/a/thumb/1/12/X.jpg/960px-X.jpg")


class TheNightShift(unittest.TestCase):
    def test_it_reads_the_pages_and_lays_them_out_with_the_two_that_mattered_on_top(self):
        tabs = [Tab(1, "https://a.example/", "A"), Tab(2, "https://bank.example/", "Bank"), Tab(3, "https://b.example/", "B"),
                Tab(4, "chrome://settings", "Settings"), Tab(5, "https://c.example/", "C"), Tab(6, "https://a.example/#top", "A again")]
        pages = nightshift.worth_reading(tabs)
        self.assertEqual([t.id for t in pages], [1, 3, 5])   # (no bank, no browser page, each once)
        link = FakeBrowser(pages={1: {"title": "A", "text": "a " * 100}, 3: {"title": "B", "text": "b " * 100}, 5: {"title": "C", "text": "c " * 100}})
        shift = nightshift.NightShift(Path(tempfile.mkdtemp()) / "night.json")
        brain = Brain('{"letter": "Dear you, B was right.", "mattered": [1, 2], "said": "Read them."}')
        progress = []
        done = shift.read(link, brain, pages, "is B right?", progress=lambda n, of: progress.append((n, of)))
        self.assertEqual(progress, [(1, 3), (2, 3), (3, 3)])
        self.assertEqual(done["order"], ["https://a.example/", "https://c.example/", "https://b.example/"])   # last opened is on top
        self.assertEqual(shift.pending()["letter"], "Dear you, B was right.")
        self.assertIn("B was right", shift.letter_page(done).read_text())
        shift.laid_out()
        self.assertIsNone(shift.pending())

    def test_nothing_read_no_letter(self):
        shift = nightshift.NightShift(Path(tempfile.mkdtemp()) / "night.json")
        self.assertIsNone(shift.read(FakeBrowser(), Brain(), [Tab(1, "https://a.example/")], ""))
        self.assertIsNone(shift.pending())


class Found(unittest.TestCase):
    def test_what_the_fox_found_goes_in_the_notebook(self):
        book = Notebook()
        self.assertTrue(book.add("found", "Page one says yeast.", about="why my starter fails"))
        self.assertIn("What the Fox found", book.page())
        self.assertIn("the Fox looked something up", book.lately()[0])


class OnTheScreen(unittest.TestCase):
    def cast(self):
        c = Cast(Body)
        c.resize(1280, 720)
        c.apply({"cmd": "dock", "apps": [{"id": "web"}]}, threading.Event(), {})
        return c

    def test_asking_where_the_pointer_is(self):
        c = self.cast()
        done, result = threading.Event(), {}
        c.apply({"cmd": "pointer"}, done, result)
        self.assertFalse(done.is_set())
        self.assertEqual(c.input_boxes(), [(0, 0, 1280, 720)])   # the whole screen, for a blink
        c.saw_pointer(412.4, 300.6)
        self.assertTrue(done.is_set())
        self.assertEqual(result["at"], [412, 301])
        self.assertTrue(c.rebase)   # (and the screen is handed straight back)
        self.assertEqual(c.input_boxes(), [])
        done, result = threading.Event(), {}
        c.apply({"cmd": "pointer"}, done, result)
        c.step(0.5)
        self.assertEqual((done.is_set(), result["at"]), (True, None))   # (nobody there to feel)

    def test_a_tripwire(self):
        c = self.cast()
        done, result = threading.Event(), {}
        c.apply({"cmd": "tripwire", "at": [600, 300], "r": 30, "seconds": 5}, done, result)
        c.saw_pointer(100, 100)
        self.assertFalse(done.is_set())
        c.saw_pointer(610, 290)
        self.assertEqual((done.is_set(), result["arrived"]), (True, True))

    def test_a_letter_is_held_up_once_the_carrier_stops(self):
        c = self.cast()
        c.actors["fox"] = Body()
        fox = c.actors["fox"]
        fox.resize(1280, 720)
        fox.place(600, 720)
        fox.on = "ground"
        c.apply({"cmd": "letter", "who": "fox", "id": "4", "from": "Calendar", "summary": "Dentist at 3"}, threading.Event(), {})
        self.assertIsNone(c.letter_card())
        c.step(0.5)
        self.assertIsNotNone(c.letter_card())
        answer, bx, by, bw, bh = c.letter_buttons()[2]
        self.assertEqual(answer, "waveoff")
        self.assertEqual(c.press_together(bx + 5, by + 5), "post.waveoff")
        self.assertEqual(c.signals[-1], {"name": "post.waveoff", "id": "4"})
        self.assertEqual(c.letters, {})

    def test_the_satchel_and_the_room(self):
        c = self.cast()
        c.apply({"cmd": "satchel", "letters": [{"id": 1, "from": "Updates"}, {"id": 2, "from": "Updates"}]}, threading.Event(), {})
        x, y, w, h = c.satchel_spot()
        self.assertEqual(c.press_together(x + 4, y + 4), "post.satchel")
        c.apply({"cmd": "den", "who": "fox", "title": "searching", "image": "/nowhere.png", "seq": 3}, threading.Event(), {})
        x, y, w, h = c.den_frame()
        self.assertEqual(c.press_together(x + 10, y + 10), "den.open")
        result = {}
        c.apply({"cmd": "together"}, threading.Event(), result)
        self.assertEqual((result["satchel"], result["den"]["title"]), (2, "searching"))

    def test_a_job_has_a_stop_and_a_risky_step_a_nod(self):
        c = self.cast()
        c.actors["fox"] = Body()
        c.apply({"cmd": "pilot", "who": "fox", "name": "The Fox", "to": [500, 300], "seconds": 0.1, "job": True}, threading.Event(), {})
        c.step(0.2)
        x, y, w, h = c.stop_button()
        self.assertEqual(c.press_together(x + 3, y + 3), "pilot.stop")
        c.apply({"cmd": "pilot_ask", "to": [700, 200], "text": "Delete it?"}, threading.Event(), {})
        answer, _label, bx, by, bw, bh = c.ask_buttons()[0]
        self.assertEqual(c.press_together(bx + 2, by + 2), "pilot.yes")
        self.assertIsNone(c.pilot_ask)

    def test_marks_fade(self):
        c = self.cast()
        c.apply({"cmd": "mark", "id": "a", "kind": "ring", "rect": [10, 10, 50, 20], "who": "sage", "seconds": 1}, threading.Event(), {})
        self.assertIn("a", c.marks)
        c.step(1.2)
        self.assertEqual(c.marks, {})

    def test_its_caret_names_itself_when_it_comes_to_a_line(self):
        """Its name on a flag above its caret when it starts or comes to a new line, and only then: a flag that
        stayed would sit on their words above while it types along."""
        c = self.cast()
        caret = lambda x, y: c.apply({"cmd": "mark", "id": "caret", "kind": "caret", "rect": [x, y, 2, 20], "who": "fox",
                                      "label": "Fox", "seconds": 4}, threading.Event(), {})
        caret(100, 200)
        began = c.marks["caret"]["t_line"]
        c.step(1.0)
        caret(140, 200)   # (the next word, on the same line)
        self.assertEqual(c.marks["caret"]["t_line"], began)
        c.step(1.0)
        caret(20, 220)    # (onto the next line)
        self.assertGreater(c.marks["caret"]["t_line"], began)

    def test_the_hands_on_the_settings_card(self):
        c = self.cast()
        c.apply({"cmd": "panel", "locked": False, "state": {"audience": "grownup", "hands": ["web"],
                                                            "hands_apps": [["web", "Web"], ["terminal", "Terminal"]]}},
                threading.Event(), {})
        c.panel["page"] = 1
        button = next(b for b in c.panel_layout()[1] if b["id"] == "hands:terminal")
        self.assertFalse(button["on"])
        c.press_panel(button["x"] + 4, button["y"] + 4)
        self.assertEqual(c.signals[-1], {"name": "settings.change", "key": "hands", "value": ["terminal", "web"]})

    def test_a_no_that_matters(self):
        c = self.cast()
        c.apply({"cmd": "question", "about": "nightshift.yes", "no_about": "nightshift.no", "text": "Read them tonight?"}, threading.Event(), {})
        no = next(b for b in c.question_buttons() if b[0] == "no")
        c.press_question(no[2] + 3, no[3] + 3)
        self.assertEqual(c.signals[-1], {"name": "nightshift.no"})


class OneTurn(unittest.TestCase):
    """Whatever they say to the Fox is one turn: it looks, picks what to do, mostly shows."""

    def turn(self, windows, *replies, link=None, abilities=None):
        brain = Brain(*replies)
        p, stage, said = pilot_for(windows, brain, link=link)
        did, thought = [], []
        p.abilities = abilities or (lambda step, job: did.append(step["do"]) or True)
        p.thinking = thought.append
        return p, brain, stage, said, did, thought

    def test_a_turn_can_use_any_of_its_abilities_and_needs_no_phrase(self):
        step = parse_step('{"do": "point", "words": "Export as PDF", "say": "That one."}', turn=True)
        self.assertEqual((step["do"], step["words"], step["say"]), ("point", "Export as PDF", "That one."))
        self.assertEqual(parse_step('{"do": "point", "words": "x"}')["do"], "stuck")      # (a job's steps are only its paws)
        self.assertEqual(parse_step('{"do": "look_up", "question": "who wrote it?"}', turn=True)["question"], "who wrote it?")
        self.assertEqual(parse_step('{"do": "system", "what": "format the disk"}', turn=True)["do"], "answer")
        self.assertEqual(parse_step('{"do": "point", "say": "Hm."}', turn=True)["do"], "answer")   # (nowhere to point)
        self.assertEqual(parse_step("It is circular, I think.", turn=True), {"do": "answer", "say": "It is circular, I think.", "more": False})

    def test_what_it_says_is_short(self):
        long = "This is a sentence. " * 20
        self.assertLessEqual(len(short(long).split()), SAY_WORDS)
        self.assertTrue(short(long).endswith("."))
        self.assertEqual(short("Fine."), "Fine.")
        self.assertLessEqual(len(parse_step('{"do": "answer", "say": "%s"}' % long, turn=True)["say"].split()), SAY_WORDS)

    def test_an_answer_is_said_and_the_turn_ends_without_hands(self):
        p, brain, stage, said, did, thought = self.turn([browser()], '{"do": "answer", "say": "Thin. Nobody says who pays."}')
        modes = []
        p._hands_mode = modes.append
        p.job = Job("what do you make of this?", "ask", context={"selected": "a passage"})
        p.run(p.job)
        self.assertEqual((p.job.state, said, did), ("finished", ["Thin. Nobody says who pays."], ["answer"]))
        self.assertEqual(brain.asked[0][2]["they_said"], "what do you make of this?")
        self.assertEqual(brain.asked[0][2]["selected"], "a passage")
        self.assertIn("Show rather than tell", brain.asked[0][0])
        self.assertEqual(thought, [True, False])                       # (it was seen thinking, then not)
        self.assertEqual(modes, [])                                       # (no paws: Esc stays theirs)
        self.assertFalse(any(c.get("cmd") == "tag" and c.get("text") for c in stage.sent))   # (not announced)

    def test_open_a_page_and_then_point_into_it(self):
        p, _brain, _stage, _said, did, _ = self.turn([browser()], '{"do": "open", "url": "https://en.wikipedia.org/wiki/Fox", "more": true}',
                                                     '{"do": "point", "words": "Red fox", "say": "Here."}')
        p.job = Job("show me where foxes live", "ask")
        p.run(p.job)
        self.assertEqual(did, ["open", "point"])
        self.assertEqual(p.job.state, "finished")

    def test_after_opening_a_page_it_waits_for_it_to_come_up_before_it_looks(self):
        tabs = [Tab(5, "", "Untitled", True)]
        p, brain, _stage, _said, did, _ = self.turn([browser()], '{"do": "open", "url": "https://gifcities.org/", "more": true}',
                                                    '{"do": "done"}')
        slept = []

        def sleep(seconds):   # (the page comes up after a few seconds)
            slept.append(seconds)
            if sum(slept) >= 4:
                tabs[0] = Tab(5, "https://gifcities.org/", "GifCities", True)
        p.sleep = sleep
        p.job = Job("open gifcities", "ask")
        p.run(p.job, tab_of=lambda: tabs[0])
        self.assertGreaterEqual(sum(slept), 4)
        self.assertEqual(brain.asked[1][2]["page"]["title"], "GifCities")   # (it looked at the page, not the blank tab)

    def test_pictures_and_finding_things_out_go_to_its_own_browser_asked_in_full(self):
        for words in ("pictures, images or photos", "never open a search or a picture site in\n  their browser",
                      "without taking their keyboard", "Put the\n                question in full words"):
            self.assertIn(words, pilots.TURN)

    def test_an_email_it_drafted_is_kept_in_mind_to_bring_back(self):
        p, brain, _stage, _said, _did, _ = self.turn([browser()], '{"do": "answer", "say": "Opening it again."}')
        p.draft = draft_of(compose_address("mailto:a@b.org?subject=Hello&body=Hi"))
        p.job = Job("ok send him the email now", "ask")
        p.run(p.job)
        kept = brain.asked[0][2]["the_email_you_drafted"]
        self.assertEqual((kept["to"], kept["subject"]), ("a@b.org", "Hello"))
        self.assertTrue(kept["address"].startswith("https://mail.google.com/"))

    def test_pointing_needs_no_leave_but_its_paws_do(self):
        p, _b, _s, said, did, _ = self.turn([editor(app_id="foot", title="foot")], '{"do": "point", "x": 40, "y": 50, "say": "There."}')
        p.job = Job("where is the prompt?", "ask")
        p.run(p.job)
        self.assertEqual((did, p.job.state), (["point"], "finished"))
        p, _b, _s, said, did, _ = self.turn([editor(app_id="foot", title="foot")], '{"do": "type", "text": "ls"}')
        p.job = Job("list the files", "ask")
        p.run(p.job)
        self.assertEqual(p.job.state, "stuck")
        self.assertIn("not allowed", said[-1])                          # (it says why, in its own words)

    def test_how_to_is_shown_slowly_and_what_to_do_is_done_quickly(self):
        link = FakeBrowser([Tab(5, "https://recipes.example/", "Recipes", True)], pages={5: {"text": "Rye, spelt, wheat."}})
        link.viewport = [1000, 560, 2, 1000, 640]
        p, brain, _s, said, _d, _ = self.turn([browser()], '{"do": "type", "text": "rye", "slow": true, "say": "The search box, top right."}',
                                              '{"do": "done"}', link=link)
        p.job = Job("how do I search for rye bread?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertIn({"type": "text", "text": "rye", "pace": 45}, [a for _t, acts in link.inputs for a in acts])
        self.assertEqual(said, ["The search box, top right."])
        self.assertEqual(brain.asked[0][2]["page"]["text"], "Rye, spelt, wheat.")   # (it read the page in front)


class NoMindToBeHad(unittest.TestCase):
    def test_no_answer_at_all_and_the_rulebook_answers(self):
        p, _stage, said = pilot_for([browser()], types.SimpleNamespace(think=lambda *a, **k: None, disabled=None))
        over = []
        p.turn_over = over.append
        p.job = Job("hello fox", "ask")
        p.run(p.job)
        self.assertEqual((p.job.state, said), ("offline", []))
        self.assertEqual(over, [p.job])


class TurnsInCompany(unittest.TestCase):
    def company(self):
        c = company.Company.__new__(company.Company)
        fox = types.SimpleNamespace(runtime=types.SimpleNamespace(pack=types.SimpleNamespace(id="fox", name="The Fox"), engaged_until=0.0),
                                    heard=[])
        fox.hear = fox.heard.append
        c.fox, c.kid, c.brain, c.notebook, c.attention, c.chat, c.pending = fox, False, Brain(), None, None, [], None
        c.journal, c.sent, c.reminders, c.link, c.den_busy = Journal(), [], None, None, False
        c.drafted_point, c._drafting, c._looked_for_nothing, c._draft_latest, c._draft_round = None, threading.Lock(), 0.0, "", 0
        c.send = lambda **cmd: c.sent.append(cmd) or {}
        c.tab_now = lambda: None
        c.happened = __import__("queue").Queue()
        c.pilot = types.SimpleNamespace(busy=False, job=None, started=[])
        c.pilot.start = lambda what, mode, **kw: c.pilot.started.append((what, mode, kw)) or True
        return c

    def test_only_an_address_is_opened_at_once_without_a_thought(self):
        c = self.company()
        opened = []
        c.ability = lambda step, job: opened.append(step["url"]) or True
        self.assertTrue(c.ask("open arxiv.org"))
        self.assertTrue(c.ask("Go to https://news.ycombinator.com/item?id=1"))
        self.assertEqual(opened, ["https://arxiv.org", "https://news.ycombinator.com/item?id=1"])
        self.assertEqual(c.pilot.started, [])                                   # (no turn: nothing thought, nothing sent)
        for more in ("open arxiv.org and find the heron paper", "open notes.txt", "open the other tab", "what is arxiv.org?"):
            self.assertEqual(company.address_to_open(more), "", more)
        self.assertTrue(c.ask("open the other tab"))                             # (anything more is a turn)
        self.assertEqual(len(c.pilot.started), 1)

    def test_an_open_with_nowhere_to_go_is_not_done(self):
        c = self.company()
        self.assertFalse(c.ability({"do": "open"}, None))
        self.assertFalse(c.ability({"do": "open", "url": "  "}, None))

    def test_writing_together_only_in_write_and_what_they_say_meanwhile(self):
        c = self.company()
        c.name, c.last_front_id, c.together = "Dana", None, None
        c.engage = lambda seconds: None
        c.say = lambda who, text, seconds=None: c.sent.append({"cmd": "say", "text": text})
        c.backend = FakeBackend([editor(app_id="org.characteros.Write", title="Untitled - Write", pid=42)])
        c.pilot.writing = types.SimpleNamespace(here=lambda pid: pid == 42)
        self.assertFalse(c.write_together("let's write together", window=types.SimpleNamespace(pid=7, id=1)))   # (not Write)
        self.assertIsNotNone(c.writing_window())
        self.assertFalse(c.heard_while_writing("stop"))                     # (not writing together: nothing to stop)
        steered, stopped = [], []
        c.together = types.SimpleNamespace(active=True, steer=steered.append, stop=stopped.append, take_out=lambda: 1, pid=42)
        self.assertFalse(c.heard_while_writing("what's geocities?"))        # (a question: a turn, as ever)
        self.assertTrue(c.heard_while_writing("more about the forums"))
        self.assertEqual(steered, ["more about the forums"])
        # gone over to the browser, "let's write a tweet about it" is about the tweet there, not their essay
        c.backend = FakeBackend([editor(app_id="org.characteros.Write", title="Untitled - Write", pid=42, focused=False),
                                 browser(title="Home / X - Chromium", focused=True)])
        self.assertFalse(c.heard_while_writing("let's write a tweet about something we just read"))
        self.assertEqual(steered, ["more about the forums"])
        c.backend = FakeBackend([editor(app_id="org.characteros.Write", title="Untitled - Write", pid=42)])
        self.assertTrue(c.heard_while_writing("ok stop"))
        self.assertEqual(stopped, ["asked"])
        self.assertIn("Stopping here. It's yours.", [m.get("text") for m in c.sent])

    def test_whatever_they_say_is_one_turn_for_the_fox(self):
        c = self.company()
        self.assertTrue(c.ask("hmm, is this right?"))
        what, mode, kw = c.pilot.started[0]
        self.assertEqual((what, mode), ("hmm, is this right?", "ask"))
        self.assertGreater(c.fox.runtime.engaged_until, 0)              # (no stretching while it thinks)
        self.assertIn({"cmd": "emote", "who": "fox", "name": "dots"}, c.sent)

    def test_their_goal_is_not_held_over_them_in_conversation(self):
        c = self.company()
        c.attention = types.SimpleNamespace(goal={"what": "essay due tonight", "since": 0})
        c.ask("can you add sentences to this with me")
        self.assertNotIn("essay due tonight", json.dumps(c.pilot.started[0][2]["context"]))

    def test_how_it_is_with_them_is_their_choice(self):
        with tempfile.TemporaryDirectory() as d:
            where = Path(d) / "temper.json"
            self.assertEqual(company.load_temper(where), "companion")      # (game, by default: it does what it is asked)
            company.save_temper("quiet", where)
            self.assertEqual(company.load_temper(where), "quiet")
            where.write_text('{"temper": "grumpy"}')
            self.assertEqual(company.load_temper(where), "companion")
        step = parse_step('{"do": "temper", "which": "Sparring partner", "say": "Gloves on."}', turn=True)
        self.assertEqual((step["do"], step["which"]), ("temper", "sparring"))
        self.assertEqual(parse_step('{"do": "temper", "which": "grumpy", "say": "Hm."}', turn=True)["do"], "answer")
        # what it is told about itself follows the choice
        brain = Brain('{"do": "answer", "say": "Sure."}')
        p, _s, _said = pilot_for([editor()], brain)
        p.temper = "sparring"
        p.job = Job("what do you think?", "ask")
        p.run(p.job)
        self.assertIn(company.TEMPERS["sparring"][1], brain.asked[0][0])
        self.assertIn("Do what they ask", brain.asked[0][0])

    def test_asked_to_be_different_it_switches(self):
        c = self.company()
        chosen = []
        c.set_temper = chosen.append
        self.assertTrue(c.ability({"do": "temper", "which": "quiet"}, Job("be less chatty", "ask")))
        self.assertEqual(chosen, ["quiet"])

    def test_said_while_it_is_busy_it_turns_to_it_next(self):
        c = self.company()
        c.pilot.busy, c.pilot.job = True, Job("before", "ask")
        c.ask("and this?")
        self.assertEqual((c.pending, c.pilot.started), (("and this?", "", False), []))
        c.pilot.busy = False
        job = Job("before", "ask")
        job.said = ["That one."]
        c.turn_over(job)
        self.assertEqual(c.chat, [{"they": "before", "you": "That one."}])
        self.assertEqual(c.pilot.started[0][0], "and this?")
        c.pilot.started.clear()
        offline = Job("hello fox", "ask")
        offline.state = "offline"
        c.turn_over(offline)
        self.assertEqual(c.fox.heard, [{"type": "user.said", "text": "hello fox"}])

    def test_no_mind_here_and_the_rulebook_answers(self):
        c = self.company()
        c.brain.disabled = "no credentials"
        self.assertFalse(c.ask("hello"))
        c = self.company()
        c.kid = True
        self.assertFalse(c.ask("hello"))

    def test_its_other_abilities(self):
        c = self.company()
        self.assertTrue(c.ability({"do": "system", "what": "close tab"}, Job("x", "ask")))
        self.assertEqual(c.happened.get_nowait()[1], {"name": "act", "what": "close tab", "who": "fox"})
        self.assertTrue(c.ability({"do": "goal", "text": "the chapter"}, Job("x", "ask")))
        self.assertEqual(c.happened.get_nowait()[1], {"name": "goal.set", "text": "the chapter"})
        self.assertFalse(c.ability({"do": "remind", "when": "+2h", "text": "call"}, Job("x", "ask")))   # (nowhere to keep it)


class KeepingStill(unittest.TestCase):
    def test_no_idle_fidgets_while_it_is_engaged(self):
        import time as clock
        from chard.runtime import Runtime
        runtime = Runtime.__new__(Runtime)
        runtime.engaged_until = clock.monotonic() + 30
        self.assertFalse(runtime.idle())
        self.assertEqual(runtime.handle({"type": "user.active", "seconds": 4000}), 0)


class StraightIn(unittest.TestCase):
    """Into their writing it goes directly, all at once, in its goggles; and it never presses
    where it meant to after they have gone to another tab."""

    def test_an_edit_goes_straight_into_the_page_and_can_be_taken_back(self):
        link = FakeBrowser([Tab(5, "https://slate.example/", "Blank Slate", True)], pages={5: {"text": "", "typed": ["- Grow repeat buyers"]}})
        edit = {"do": "edit", "say": "Measures in.", "edits": [{"find": "- Grow repeat buyers", "put": "- Grow repeat buyers\n  Measure: reorders"}]}
        p, stage, said = pilot_for([browser(title="Blank Slate - Chromium")], Brain(json.dumps(edit)), link=link)
        p.job = Job("put a measure under each", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual((p.job.state, said), ("finished", ["Measures in."]))
        self.assertEqual(link.edits, [(5, edit["edits"])])
        self.assertIn({"cmd": "anim", "who": "fox", "name": "deep"}, stage.sent)          # (goggles on)
        self.assertTrue(any(c.get("cmd") == "mark" and c.get("kind") == "glow" for c in stage.sent))
        self.assertIn({"cmd": "unmark", "id": "deep"}, stage.sent)
        self.assertFalse(any(c.get("cmd") == "pilot" and c.get("to") for c in stage.sent))   # (no cursor walking about)
        self.assertEqual(p.undo(), 1)
        self.assertEqual(link.edits[-1][1], [{"find": edit["edits"][0]["put"], "put": "- Grow repeat buyers"}])

    def test_their_writing_is_what_it_reads(self):
        link = FakeBrowser([Tab(5, "https://slate.example/", "Blank Slate", True)], pages={5: {"text": "menu", "typed": ["My essay."]}})
        brain = Brain('{"do": "answer", "say": "Short."}')
        p, _s, _said = pilot_for([browser()], brain, link=link)
        p.job = Job("is it any good?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(brain.asked[0][2]["page"]["their_writing"], ["My essay."])

    def test_in_a_program_it_adds_at_the_end_with_its_own_keys(self):
        seat = Hands()
        p, _stage, _said = pilot_for([editor(id=21)], Brain('{"do": "edit", "edits": [{"find": "", "put": "The end."}]}'), seat=seat)
        p.job = Job("finish it", "ask")
        p.run(p.job)
        self.assertIn(("key", "End", "ctrl"), seat.did)
        self.assertIn(("type", "The end."), seat.did)
        p, _stage, said = pilot_for([editor(id=21)], Brain('{"do": "edit", "edits": [{"find": "old", "put": "new"}]}'), seat=Hands())
        p.job = Job("change it", "ask")
        p.run(p.job)
        self.assertEqual((p.job.state, said[-1]), ("stuck", "I can't reach the words in that one"))

    def test_in_a_program_it_changes_the_words_wherever_they_are(self):
        text = AppTextFake("an essay about the crypo market\npeople used to think crypto was a scam\n")
        edit = {"do": "edit", "say": "Typos.", "edits": [{"find": "crypo market", "put": "crypto market"},
                                                         {"find": "was a scam", "put": "was a scam, until 2019"}]}
        seat = Hands()
        brain = Brain(json.dumps(edit))
        p, stage, said = pilot_for([editor(id=21, pid=4242)], brain, seat=seat)
        p.apptext = text
        p.job = Job("fix the typos and add the date", "ask")
        p.run(p.job)
        self.assertEqual(brain.asked[0][2]["their_writing"], "an essay about the crypo market\npeople used to think crypto was a scam\n")
        self.assertEqual((p.job.state, said), ("finished", ["Typos."]))
        self.assertEqual(text.text, "an essay about the crypto market\npeople used to think crypto was a scam, until 2019\n")
        self.assertFalse([d for d in seat.did if d[0] in ("key", "type", "click")])   # (not a key pressed, nor a click)
        self.assertIn({"cmd": "anim", "who": "fox", "name": "deep"}, stage.sent)   # (goggles on)
        self.assertEqual(p.undo(), 1)
        self.assertEqual(text.text, "an essay about the crypo market\npeople used to think crypto was a scam\n")

    def test_never_into_a_secret_in_a_program(self):
        text = AppTextFake("", secret=True)
        p, _stage, _said = pilot_for([editor(id=21, pid=4242)], Brain('{"do": "edit", "edits": [{"find": "", "put": "hunter2"}]}'), seat=Hands())
        p.apptext = text
        p.job = Job("fill it in", "ask")
        p.run(p.job)
        self.assertEqual((p.job.state, p.job.why), ("stuck", "that box is for a secret"))

    def test_the_edits_land_where_the_words_are(self):
        made, after = apptext.apply_to("abc def abc", [{"find": "abc", "put": "X"}, {"find": "", "put": "!"}, {"find": "nowhere", "put": "?"}])
        self.assertEqual(after, "X def abc!")
        self.assertEqual([m[:2] for m in made], [(0, 3), (9, 9)])
        # (an undo goes back to the very place, even when the words are elsewhere too)
        _made, back = apptext.apply_to("abc X abc", [{"find": "abc", "put": "Y", "at": 6}])
        self.assertEqual(back, "abc X Y")

    def test_in_write_it_types_at_its_own_caret_beside_theirs(self):
        write = WriteFake("Dear diary,\nToday I went to the park.\n", caret=11)
        edit = {"do": "edit", "say": "Ducks.", "edits": [{"find": "park.", "put": "park. The ducks were loud."}]}
        seat = Hands()
        brain = Brain(json.dumps(edit))
        p, stage, said = pilot_for([editor(id=21, pid=777, title="diary - Write")], brain, seat=seat)
        p.writing, p.apptext = write, AppTextFake("not this way")
        p.job = Job("add something about the ducks", "ask")
        p.run(p.job)
        seen = brain.asked[0][2]
        self.assertEqual((seen["their_writing"], seen["where_they_are_writing"]), (write.start, "Dear diary,"))
        self.assertEqual((p.job.state, said), ("finished", ["Ducks."]))
        self.assertEqual(write.text, "Dear diary,\nToday I went to the park. The ducks were loud.\n")
        self.assertEqual(write.paces, [None])                       # (typed at its pace, a letter at a time)
        self.assertGreaterEqual(write.asked_typing, 1)               # (and it waited, goggles on, while it typed)
        self.assertEqual(p.apptext.text, "not this way")
        self.assertFalse([d for d in seat.did if d[0] in ("key", "type", "click")])
        self.assertEqual(p.undo(), 1)
        self.assertEqual((write.text, write.paces[-1]), (write.start, 0))   # (taken back at once)

    def test_in_write_a_nod_to_stop_stops_its_typing(self):
        write = WriteFake("x", typing_for=99)
        p, _stage, _said = pilot_for([editor(id=21, pid=777)], Brain(), seat=Hands())
        p.writing = write
        p.nods.stopped = True
        p._wait_typing(777, 400)
        self.assertTrue(write.stopped)

    def test_the_client_talks_to_write_over_its_socket(self):
        import socket as so
        import tempfile
        import threading
        from chard.writing import Writing
        folder = tempfile.mkdtemp()
        path = Path(folder) / "w.sock"
        server = so.socket(so.AF_UNIX, so.SOCK_STREAM)
        server.bind(str(path))
        server.listen(1)
        heard = []

        def serve():
            conn, _ = server.accept()
            with conn:
                heard.append(json.loads(conn.makefile("r").readline()))
                conn.sendall(b'{"done": 1, "back": []}\n')
        threading.Thread(target=serve, daemon=True).start()
        w = Writing(path_for=lambda pid: path)
        self.assertEqual(w.write(5, [{"find": "", "put": "hi"}]), {"done": 1, "back": []})
        self.assertEqual(heard, [{"cmd": "write", "edits": [{"find": "", "put": "hi"}]}])
        server.close()
        self.assertFalse(Writing(path_for=lambda pid: Path(folder) / "none.sock").here(5))
        self.assertIsNone(Writing(path_for=lambda pid: Path(folder) / "none.sock").read(5))

    def test_gone_to_another_tab_and_it_looks_again_rather_than_press(self):
        link = FakeBrowser([Tab(5, "https://recipes.example/", "Recipes", True), Tab(6, "https://news.example/", "News", False)])
        link.viewport = [1000, 560, 2, 1000, 640]
        p, _s, _said = pilot_for([browser()], Brain('{"do": "click", "x": 400, "y": 300, "more": true}', '{"do": "done"}'), link=link)
        tabs = iter([link.tabs()[0], link.tabs()[1]])
        current = {"tab": link.tabs()[0]}

        def tab_of():   # (as it decides, tab 5; by the time it would press, they are on tab 6)
            current["tab"] = next(tabs, current["tab"])
            return current["tab"]
        p.job = Job("press breads", "ask")
        p.run(p.job, tab_of=tab_of)
        self.assertEqual(getattr(link, "inputs", []), [])
        self.assertIn("pilot_looked_again", [e["action"] for e in p.journal.read()])

    def test_talking_to_it_the_window_they_were_in_is_still_in_front(self):
        p, _s, _said = pilot_for([editor(focused=False)], Brain())
        self.assertIsNone(p._front(lambda: None)[0])
        p.last_front = lambda: 9
        self.assertEqual(p._front(lambda: None)[0].id, 9)

    def test_a_break_it_agreed_to_counts(self):
        c = TurnsInCompany.company(self)
        c.door = steer.Door(clock=lambda: 1000.0)
        c.tab_now = lambda: Tab(4, "https://news.ycombinator.com/", "Hacker News", True)
        self.assertTrue(c.ability({"do": "allow", "minutes": 10}, Job("just a few minutes pls", "ask")))
        self.assertEqual(c.happened.get_nowait()[1], {"name": "break.allow", "minutes": 10, "host": "news.ycombinator.com"})
        self.assertFalse(c.door.should_hold("news.ycombinator.com"))
        self.assertEqual(parse_step('{"do": "allow"}', turn=True)["minutes"], 10)


class WordsFirst(unittest.TestCase):
    """A screenshot is the fallback: where the words of what is in front will do, it has those."""

    def pilot(self, windows, *replies, link=None, sense=None):
        brain = Brain(*replies)
        p, stage, said = pilot_for(windows, brain, link=link)
        shots = []
        p.screen = lambda: shots.append(1) or b"jpeg"
        p.abilities = lambda step, job: True
        p.sense = sense
        return p, brain, said, shots

    def feed(self):
        from chard.sense import Sense
        sense = Sense()
        now = sense.clock() * 1000
        sense.ingest([{"kind": "view", "tab": 5, "url": "https://x.com/home", "title": "Home / X", "t": now, "active": True,
                       "items": [{"id": "a", "kind": "post", "text": "Herons wait an hour for one fish.", "screen": 0.6}]}])
        link = FakeBrowser([Tab(5, "https://x.com/home", "Home / X", True)], pages={5: {"text": "Herons wait an hour for one fish."}})
        link.viewport = [1000, 560, 2, 1000, 640]
        return sense, link

    def test_where_the_post_under_their_pointer_is_on_the_screen(self):
        sense, link = self.feed()
        link.under_pointer = lambda tab_id: {"box": [40, 100, 500, 120], "size": [1000, 560], "text": "Herons wait"}
        p, brain, said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "answer", "say": "Hm."}', link=link, sense=sense)
        front = p._front(lambda: link.tabs()[0])[0]
        x, y, w, h = p.under_pointer(tab_of=lambda: link.tabs()[0])
        self.assertEqual((x, y, w, h), (front.x + (front.w - 1000) / 2 + 40, front.y + front.h - 560 + 100, 500, 120))
        link.under_pointer = lambda tab_id: None
        self.assertIsNone(p.under_pointer(tab_of=lambda: link.tabs()[0]))

    def test_the_other_tabs_open_are_known_by_title_but_never_the_private_ones(self):
        sense, link = self.feed()
        link._tabs = [Tab(5, "https://x.com/home", "Home / X", True), Tab(6, "https://en.wikipedia.org/wiki/Grey_heron", "Grey heron - Wikipedia"),
                      Tab(7, "https://mail.google.com/mail/u/0/#inbox", "Inbox (3) - dana@example.com"),
                      Tab(8, "https://x.com/messages?x=1", "Messages / X"), Tab(9, "chrome://settings", "Settings")]
        p, brain, said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "answer", "say": "Herons both."}', link=link, sense=sense)
        p.job = Job("is this the same bird as the other tab?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(brain.asked[0][2]["their_other_tabs"], [{"title": "Grey heron - Wikipedia", "host": "en.wikipedia.org"}])

    def test_a_paper_just_downloaded_is_read_where_it_landed_when_asked_about(self):
        from chard.daemon import relay_signals
        from chard.documents import Documents as Reader
        sense, link = self.feed()
        at = sense.clock() * 1000
        sense.ingest([{"kind": "download", "tab": 5, "url": "https://x.com/home", "title": "Home / X", "t": at, "active": True,
                       "file": "/home/dana/Downloads/on herons.pdf", "from": "https://example.org/on-herons.pdf", "mime": "application/pdf"}])
        read = []
        reader = Reader(private=lambda host: False, extract=lambda path: read.append(path) or "Herons wait an hour for one fish.")
        reader._words = lambda url, w=reader._words: (read.append(url), "Herons wait an hour for one fish.")[1]
        relay_signals(sense, lambda e: None, None, reader=reader)
        reader.text("file:///home/dana/Downloads/on%20herons.pdf", wait=2)
        self.assertEqual(read, ["file:///home/dana/Downloads/on%20herons.pdf"])   # (read at once, where it landed)
        p, brain, said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "answer", "say": "Patience."}',
                                           '{"do": "answer", "say": "Hm."}', link=link, sense=sense)
        p.documents = reader
        p.job = Job("what's the paper I just downloaded arguing?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        got = brain.asked[0][2]["in_the_browser"]["the_file_just_downloaded"]
        self.assertEqual((got["file"], got["words"]), ("on herons.pdf", "Herons wait an hour for one fish."))
        p.job = Job("what's the weather like?", "ask")                         # (not about it: not sent)
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertNotIn("the_file_just_downloaded", brain.asked[1][2].get("in_the_browser", {}))

    def test_another_tab_is_read_where_it_is_without_taking_their_screen(self):
        sense, link = self.feed()
        link._tabs.append(Tab(6, "https://www.audubon.org/news/kingfishers", "How kingfishers dive - Audubon", False))
        link._tabs.append(Tab(7, "https://mail.google.com/mail/u/0", "Inbox (3) - Gmail", False))
        link.pages[6] = {"text": "A kingfisher hits the water at forty kilometres an hour."}
        link.pages[7] = {"text": "Your bank statement is ready."}
        p, brain, said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "read", "tab": "How kingfishers dive - Audubon"}',
                                           '{"do": "answer", "say": "Both are about waiting, then speed."}',
                                           '{"do": "read", "tab": "Inbox (3) - Gmail"}', '{"do": "answer", "say": "x"}', link=link, sense=sense)
        p.job = Job("how does this compare with the other tab?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(said, ["Both are about waiting, then speed."])
        other = brain.asked[1][2]["the_other_tab"]
        self.assertEqual((other["host"], other["words"]), ("audubon.org", "A kingfisher hits the water at forty kilometres an hour."))
        self.assertEqual((shots, getattr(link, "activated", None)), ([], None))   # (no picture; its tab not brought in front)
        self.assertNotIn("Inbox (3) - Gmail", json.dumps(brain.asked[0][2]))      # (mail is never among their tabs)
        self.assertIsNone(p.read_other("Inbox (3) - Gmail"))                       # (nor read)

    def test_a_private_tab_is_never_read_even_by_a_public_ones_title(self):
        sense, link = self.feed()
        link._tabs.insert(0, Tab(7, "https://www.bank.example/dashboard", "Dashboard", False))   # (the bank's tab first)
        link._tabs.append(Tab(6, "https://grafana.example.org/d/herons", "Dashboard", False))
        link.pages.update({7: {"text": "Balance: 4,210.00"}, 6: {"text": "Heron sightings this week: 14."}})
        p, *_ = self.pilot([browser(title="Home / X - Chromium")], '{"do": "answer", "say": "x"}', link=link, sense=sense)
        p.leash = types.SimpleNamespace(may_touch=lambda *a: (True, ""))
        from chard import runtime
        private = runtime.is_private
        runtime.is_private = lambda host: "bank.example" in host or private(host)
        try:
            self.assertEqual(p.read_other("Dashboard", link.tabs()[1])["words"], "Heron sightings this week: 14.")
        finally:
            runtime.is_private = private

    def test_which_words_mean_another_tab(self):
        from chard.pilot import OTHER_TAB
        for yes in ("how does this compare with the other tab?", "what was in the previous tab", "summarise these tabs", "compare both tabs"):
            self.assertTrue(OTHER_TAB.search(yes), yes)
        for no in ("is that article right?", "summarise the first page of this PDF", "what's on my page", "the last page of it"):
            self.assertIsNone(OTHER_TAB.search(no), no)

    def test_two_tabs_read_are_both_kept_and_a_third_is_told_to_answer(self):
        sense, link = self.feed()
        link._tabs += [Tab(6, "https://www.audubon.org/news/kingfishers", "How kingfishers dive - Audubon", False),
                       Tab(8, "https://en.wikipedia.org/wiki/Heron", "Heron - Wikipedia", False)]
        link.pages.update({6: {"text": "Kingfishers dive."}, 8: {"text": "Herons wait."}})
        p, brain, said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "read", "tab": "How kingfishers dive - Audubon"}',
                                           '{"do": "read", "tab": "Heron - Wikipedia"}', '{"do": "read", "tab": "Home / X", "say": "Reading..."}',
                                           '{"do": "answer", "say": "One waits, one dives."}', link=link, sense=sense)
        p.job = Job("compare those two", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        last = brain.asked[-1][2]
        self.assertEqual((last["the_other_tab"]["words"], last["and_another_tab"]["words"]), ("Kingfishers dive.", "Herons wait."))
        self.assertIn("no_more_tabs", last)
        self.assertEqual(said[-1], "One waits, one dives.")

    def test_the_other_tab_asked_about_comes_with_the_question(self):
        sense, link = self.feed()
        link._tabs.append(Tab(6, "https://www.audubon.org/news/kingfishers", "How kingfishers dive - Audubon", False))
        link._tabs.append(Tab(8, "https://en.wikipedia.org/wiki/Heron", "Heron - Wikipedia", False))
        link.pages.update({6: {"text": "A kingfisher hits the water at forty kilometres an hour."}, 8: {"text": "Herons are long-legged birds."}})
        now = sense.clock() * 1000   # (they were on the Audubon page just before this one)
        sense.ingest([{"kind": "view", "tab": 6, "url": "https://www.audubon.org/news/kingfishers", "title": "How kingfishers dive - Audubon",
                       "t": now - 60000, "active": True, "items": []},
                      {"kind": "view", "tab": 5, "url": "https://x.com/home", "title": "Home / X", "t": now, "active": True, "items": []}])
        p, brain, said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "answer", "say": "Both: waiting, then speed."}',
                                           '{"do": "answer", "say": "Hm."}', link=link, sense=sense)
        p.job = Job("how does this compare with the other tab?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(said, ["Both: waiting, then speed."])                      # (one step: no "read" of its own)
        self.assertEqual(brain.asked[0][2]["the_other_tab"]["title"], "How kingfishers dive - Audubon")
        self.assertEqual([o["title"] for o in brain.asked[0][2]["their_other_tabs"] if o.get("just_before")], ["How kingfishers dive - Audubon"])
        p.job = Job("what's this one getting at?", "ask")                           # (not about another tab: none read)
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertNotIn("the_other_tab", brain.asked[1][2])

    def test_the_page_read_while_they_type_is_the_one_the_turn_has(self):
        sense, link = self.feed()
        reads = []
        read = link.read_page
        link.read_page = lambda tab_id, timeout=4.0: reads.append(tab_id) or read(tab_id)
        p, brain, said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "answer", "say": "Patience, mostly."}',
                                           '{"do": "answer", "say": "Still herons."}', link=link, sense=sense)
        self.assertTrue(p.read_ahead(link.tabs()[0]))                       # (they opened the box to talk)
        p.job = Job("what's this one getting at?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(reads, [5])                                        # (not asked of the browser again)
        self.assertIn("Herons wait an hour", brain.asked[0][2]["page"]["text"])
        p.job = Job("and this?", "ask")                                     # (no box opened this time: read then)
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(reads, [5, 5])
        link.pages = {}                                                     # (a page that cannot be read: asked once, not twice)
        self.assertFalse(p.read_ahead(link.tabs()[0]))
        self.assertEqual(p.page_now(link.tabs()[0]), {})
        self.assertEqual(reads, [5, 5, 5])

    def test_a_pdf_is_followed_by_its_words_too(self):
        from chard.documents import Documents as Reader
        sense, link = self.feed()
        url = "https://arxiv.org/pdf/2511.00001"
        sense.ingest([{"kind": "doc", "mime": "pdf", "tab": 5, "url": url, "title": "On herons", "t": sense.clock() * 1000, "active": True}])
        link = FakeBrowser([Tab(5, url, "On herons", True)], pages={})
        p, brain, said, shots = self.pilot([browser(title="On herons - Chromium")], '{"do": "answer", "say": "Patience, mostly."}',
                                           link=link, sense=sense)
        p.documents = Reader(private=lambda host: False, fetch=lambda u: b"%PDF-1.4", extract=lambda path: "Herons wait an hour for one fish.")
        p.job = Job("what's this paper arguing?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        observed = brain.asked[0][2]
        self.assertEqual(observed["in_the_browser"]["the_document_open"]["words"], "Herons wait an hour for one fish.")
        self.assertEqual(shots, [])                                         # (its words: no screenshot)
        self.assertIsNone(brain.asked[0][3]["image"])

    def test_in_a_page_it_follows_by_the_words_without_a_screenshot(self):
        sense, link = self.feed()
        p, brain, said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "answer", "say": "Patience, mostly."}',
                                           link=link, sense=sense)
        p.job = Job("what's this about?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        seen, kw = brain.asked[0][2], brain.asked[0][3]
        self.assertEqual(shots, [])
        self.assertIsNone(kw["image"])
        self.assertEqual(seen["in_the_browser"]["on_their_screen_now"], ["Herons wait an hour for one fish."])
        self.assertIn("look", seen["screenshot"])
        self.assertEqual(said, ["Patience, mostly."])

    def test_it_looks_when_it_needs_to_see(self):
        sense, link = self.feed()
        p, brain, said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "look", "say": "Let me see."}',
                                           '{"do": "answer", "say": "A grey heron."}', link=link, sense=sense)
        p.job = Job("what bird is that?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(len(shots), 1)
        self.assertEqual([a[3]["image"] for a in brain.asked], [None, b"jpeg"])
        self.assertEqual(said, ["Let me see.", "A grey heron."])

    def test_what_wants_a_picture_seen(self):
        from chard.sense import about_a_picture
        x = {"under_their_pointer": "komal @itz_komal01 GTA 6 PC ports [a picture the page doesn't describe]"}
        for said in ("so you can't see images on x?", "what's in this photo", "what does it look like", "can you see it?"):
            self.assertTrue(about_a_picture(said, None), said)
        self.assertTrue(about_a_picture("what's this?", x), "pointing at a post whose picture is not described")
        self.assertFalse(about_a_picture("what's this?", {"under_their_pointer": "Herons wait an hour for one fish."}))
        self.assertFalse(about_a_picture("is he right about money?", x))
        from chard.sense import cut
        long = "the heron waits " * 30 + "[picture: a heron in reeds] [a picture the page doesn't describe]"
        short = cut(long, 300)
        self.assertLessEqual(len(short), 300)
        self.assertTrue(short.endswith("[picture: a heron in reeds] [a picture the page doesn't describe]"), short)
        self.assertEqual(cut("plain words " * 40, 300), ("plain words " * 40)[:300])

    def test_asked_about_a_picture_it_looks_at_once(self):
        sense, link = self.feed()
        p, brain, said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "answer", "say": "A grey heron."}',
                                           link=link, sense=sense)
        p.job = Job("so you can't see images on x?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(len(shots), 1)                                     # (a picture: the words are not seeing it)
        self.assertEqual([a[3]["image"] for a in brain.asked], [b"jpeg"])

    def test_to_press_at_a_place_it_looks_first(self):
        sense, link = self.feed()
        p, brain, _said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "click", "x": 400, "y": 300}',
                                            '{"do": "click", "x": 410, "y": 310}', link=link, sense=sense)
        p.job = Job("like that one", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(len(shots), 1)
        presses = [a for _t, acts in link.inputs for a in acts]
        self.assertEqual(len(presses), 1)                              # (only the press it decided with the screen in front)
        self.assertEqual((presses[0]["x"], presses[0]["y"]), (410 - 100, 310 - (40 + 640 - 560)))

    def test_in_a_page_it_presses_by_the_words_without_looking(self):
        sense, link = self.feed()
        link.found = {"Show replies": {"box": [200, 100, 80, 20], "size": [1000, 560]}}
        p, brain, _said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "click", "label": "Show replies"}',
                                            '{"do": "done"}', link=link, sense=sense)
        p.job = Job("open the replies", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(shots, [])
        presses = [a for _t, acts in link.inputs for a in acts]
        self.assertEqual([(a["x"], a["y"]) for a in presses], [(240, 110)])   # (the middle of it, in the page's own pixels)

    def test_words_it_cannot_find_and_it_looks(self):
        sense, link = self.feed()
        p, brain, _said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "click", "label": "Nowhere"}',
                                            '{"do": "click", "x": 400, "y": 300}', link=link, sense=sense)
        p.job = Job("press it", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(len(shots), 1)
        self.assertEqual(len([a for _t, acts in link.inputs for a in acts]), 1)

    def test_asked_about_the_screen_it_looks_at_once(self):
        sense, link = self.feed()
        p, brain, _said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "answer", "say": "A heron."}',
                                            link=link, sense=sense)
        p.job = Job("what's this?", "ask", context={"asked_about": "the screen in front of them"})
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(len(shots), 1)

    def test_a_page_that_has_said_nothing_is_looked_at(self):
        from chard.sense import Sense
        _sense, link = self.feed()
        p, brain, _said, shots = self.pilot([browser()], '{"do": "answer", "say": "Mm."}', link=link, sense=Sense())
        p.job = Job("what's this?", "ask")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(len(shots), 1)

    def test_in_write_it_has_the_text_and_no_need_of_a_picture(self):
        p, brain, _said, shots = self.pilot([editor(id=21, pid=777, title="diary - Write")], '{"do": "answer", "say": "Nice."}')
        p.writing = WriteFake("Dear diary,")
        p.job = Job("how does it read?", "ask")
        p.run(p.job)
        self.assertEqual(shots, [])
        self.assertEqual(brain.asked[0][2]["their_writing"], "Dear diary,")

    def test_a_job_of_its_paws_always_sees_the_screen(self):
        sense, link = self.feed()
        p, brain, _said, shots = self.pilot([browser(title="Home / X - Chromium")], '{"do": "done"}', link=link, sense=sense)
        p.job = Job("rename the files", "do")
        p.run(p.job, tab_of=lambda: link.tabs()[0])
        self.assertEqual(len(shots), 1)

    def test_settled_by_the_quick_first_answer_the_slow_one_keeps_quiet(self):
        p, brain, said, _shots = self.pilot([editor(id=21, pid=777)], '{"do": "answer", "say": "Hello there, you."}')
        p.writing = WriteFake("x")
        p.job = Job("hi fox", "ask")
        p.job.settled = True
        p.run(p.job)
        self.assertEqual((p.job.state, said), ("finished", []))


class QuickBrain(Brain):
    def __init__(self, quick, *replies):
        super().__init__(*replies)
        self.quick_reply, self.fast_model, self.quickly = quick, "claude-haiku-5-5", []

    def quick(self, system, instruction, observed, **kw):
        self.quickly.append((system, observed))
        return self.quick_reply


class FirstWord(unittest.TestCase):
    """System 1: in the second after they speak, a quick answer or a first word."""

    def company(self, quick):
        c = TurnsInCompany.company(self)
        c.brain = QuickBrain(quick)
        c.backend = FakeBackend([browser()])
        c.last_front_id, c.sense = None, None
        c.pilot = types.SimpleNamespace(temper="companion", job=None, locate=lambda *a, **k: None)
        return c

    def job(self, c, said):
        job = Job(said, "ask")
        job.state = "running"
        c.pilot.job = job
        return job

    def said(self, c):
        return [m["text"] for m in c.sent if m.get("cmd") == "say"]

    def test_this_is_pointed_at_the_moment_they_say_it_without_any_thought(self):
        c = self.company('{"say": ""}')
        c.link = object()
        c.pilot.under_pointer = lambda tab_of: (100.0, 300.0, 600.0, 200.0)   # (the post their pointer rests on)
        job = self.job(c, "what's this one getting at?")
        self.assertTrue(c.point_at_once(job))
        cursor = [m for m in c.sent if m.get("cmd") == "pilot"]
        self.assertEqual((cursor[0]["to"], cursor[0]["ring"]), ([220, 340], True))   # (near its start, ringed)
        self.assertFalse(c.point_at_once(job))                                     # (once)
        c.pilot.under_pointer = lambda tab_of: None                                # (resting on nothing, or scrolled away)
        self.assertFalse(c.point_at_once(self.job(c, "and that?")))
        self.assertTrue(company.POINTING_WORDS.search("what does she mean"))
        for plain in ("is it raining in Melbourne?", "thanks", "write me a haiku"):
            self.assertIsNone(company.POINTING_WORDS.search(plain), plain)

    def test_while_they_are_still_typing_this_its_cursor_is_there_already(self):
        c = self.company('{"say": ""}')
        c.link, c.pilot.busy = object(), False
        looks = []
        c.pilot.under_pointer = lambda tab_of: looks.append(1) or (100.0, 300.0, 600.0, 200.0)
        me = c.fox.runtime.pack.id
        self.assertFalse(c.drafting(me, "what's the"))                     # (no "this" yet: nothing looked at)
        self.assertTrue(c.drafting(me, "what's this"))
        self.assertFalse(c.drafting(me, "what's this one getting"))        # (pointed already: not again per key)
        self.assertFalse(c.drafting("owl", "and this"))                    # (only to the Fox)
        self.assertEqual(len(looks), 1)
        self.assertEqual([m["to"] for m in c.sent if m.get("cmd") == "pilot"], [[220, 340]])
        self.assertTrue(c.point_at_once(self.job(c, "what's this one getting at?")))   # (sent: it is there already,
        self.assertEqual(len([m for m in c.sent if m.get("cmd") == "pilot"]), 1)           #  so it does not go again)
        c.drafted_point = ((1.0, 2.0, 3.0, 4.0), time.monotonic(), "pointer", 1)
        c.drafting_over(me)                                               # (closed unsent: it goes back, now)
        self.assertEqual((c.sent[-1], c.drafted_point), ({"cmd": "pilot", "on": False}, None))
        c.pilot.under_pointer = lambda tab_of: looks.append(1) or None    # (their pointer on nothing)
        self.assertFalse(c.drafting(me, "is this"))
        self.assertFalse(c.drafting(me, "is this r"))                     # (not looked again at every key)
        self.assertEqual(len(looks), 3)                                   # (as they typed, when sent, and once more now)

    def test_its_first_word_is_said_as_it_streams_in_and_only_once(self):
        c = self.company('{"say": "Evening. Still at it?", "point": "", "settled": true}')
        quick = c.brain.quick

        def streaming(system, instruction, observed, on_say=None, **kw):
            on_say("Evening. Still at it?")
            self.assertEqual(self.said(c), ["Evening. Still at it?"])         # (said before the rest has come)
            return quick(system, instruction, observed, **kw)
        c.brain.quick = streaming
        job = self.job(c, "hey fox")
        c.first_word(job, "hey fox", {})
        self.assertEqual((self.said(c), job.settled, job.said), (["Evening. Still at it?"], True, ["Evening. Still at it?"]))
        row = next(e for e in c.journal.read() if e["action"] == "first_word")
        self.assertIn("said_after", row["args"])

    def test_while_they_are_still_typing_what_they_name_on_their_screen_is_pointed_at(self):
        c = self.company('{"say": ""}')
        c.link, c.pilot.busy = object(), False
        tab = Tab(5, "https://x.com/home", "Home / X", True)
        c.tab_now = lambda: tab
        c.sense = types.SimpleNamespace(context=lambda tab_id, budget=0: {"on_their_screen_now": [
            "Bird Nerd @birdnerd 2h Kingfishers dive at forty kilometres an hour into cold water.",
            "Herons wait an hour for one fish, and the whole thread is about patience."]})
        found = []
        c.pilot.locate = lambda words, tab_of=None, look=True, stay=False: found.append((words, look, stay)) or (100.0, 300.0, 600.0, 40.0)
        me = c.fox.runtime.pack.id
        self.assertFalse(c.drafting(me, "what's the kingfisher one saying about wat"))   # (one word named, one still being typed)
        self.assertTrue(c.drafting(me, "what's the kingfisher one saying about water "))
        self.assertEqual(found, [("Kingfishers dive at forty kilometres an", False, True)])   # (in the page and on their screen only,
                                                                                               #  no picture, no scrolling; not its author)
        c.drafted_point = None
        c.sense.context = lambda tab_id, budget=0: {"on_their_screen_now": [
            "The patient heron A grey heron will stand in the shallows for an hour for one fish."]}
        self.assertTrue(c.drafting(me, "why does the heron stand in the shallows "))
        self.assertEqual(found[-1][0], "heron will stand in the shallows")       # (not "heron A grey heron": a heading and its paragraph)
        c.drafted_point, c._looked_for_nothing = None, 0.0
        c.pilot.locate = lambda words, tab_of=None, look=True, stay=False: found.append((words, look, stay)) or (
            None if words.startswith("heron A") else (100.0, 300.0, 600.0, 40.0))
        self.assertTrue(c.drafting(me, "why does the heron stand "))           # (the likeliest run not found: the next one is)
        self.assertEqual([f[0] for f in found[-2:]], ["heron A grey heron will stand", "heron will stand in the shallows"])
        c.sense.context = lambda tab_id, budget=0: {"on_their_screen_now": [
            "The patient heron A grey heron will stand in the shallows for an hour for one fish.",
            "Kingfishers dive at forty kilometres an hour into cold water."]}
        moved = len(found)
        self.assertFalse(c.drafting(me, "why does the heron stand in the "))   # (the same thing named: it stays)
        self.assertTrue(c.drafting(me, "why does the heron stand... no wait, the kingfishers in the water "))   # (another: it goes there)
        self.assertEqual(found[moved:], [("Kingfishers dive at forty kilometres an", False, True)])
        c.pilot.start = lambda what, mode, **kw: c.pilot.__dict__.setdefault("started", []).append(kw) or True
        c.brain.fast_model = ""
        c.ask("why do they dive so fast?")                                       # (sent: it is told where its cursor went)
        self.assertEqual(c.pilot.started[-1]["context"]["your_cursor_is_on"], "Kingfishers dive at forty kilometres an hour into cold water.")
        row = [e for e in c.journal.read() if e["action"] == "pointed_at_once"][-1]
        self.assertEqual(row["args"]["how"], "named")
        self.assertEqual(company.named_words("what's the heron's thread saying? "), {"heron", "thread"})
        self.assertEqual(company.named_words("write me a summary of thi"), {"summary"})

    def test_asked_about_the_other_tab_its_first_word_knows_which_are_open(self):
        c = self.company('{"say": "The Audubon one? Mm.", "point": "", "settled": false}')
        c.pilot.other_tabs = lambda tab: [{"title": "How kingfishers dive - Audubon", "host": "audubon.org"}]
        c.first_word(self.job(c, "how does this compare with the other tab?"), "how does this compare with the other tab?", {})
        self.assertEqual(c.brain.quickly[-1][1]["their_other_tabs"][0]["host"], "audubon.org")
        c.first_word(self.job(c, "what's this one getting at?"), "what's this one getting at?", {})
        self.assertNotIn("their_other_tabs", c.brain.quickly[-1][1])

    def test_with_words_selected_this_is_those_and_its_cursor_stays(self):
        c = self.company('{"say": ""}')
        c.link, c.pilot.busy = object(), False
        c.pilot.under_pointer = lambda tab_of: (100.0, 300.0, 600.0, 200.0)
        c.tab_now = lambda: Tab(5, "https://x.com/home", "Home / X", True)
        c.sense = types.SimpleNamespace(context=lambda tab_id, budget=0: {"selected": "an hour for one fish"})
        self.assertFalse(c.drafting(c.fox.runtime.pack.id, "what's this"))

    def test_a_look_still_under_way_when_the_box_closes_does_not_point(self):
        c = self.company('{"say": ""}')
        c.link, c.pilot.busy = object(), False
        me = c.fox.runtime.pack.id

        def slow(tab_of):   # (the page answers only after they have pressed Escape)
            c.drafting_over(me)
            return (100.0, 300.0, 600.0, 200.0)
        c.pilot.under_pointer = slow
        self.assertFalse(c.drafting(me, "what's this"))
        self.assertEqual([m for m in c.sent if m.get("cmd") == "pilot"], [])

    def test_what_was_typed_while_it_looked_is_looked_at_too(self):
        c = self.company('{"say": ""}')
        c.link, c.pilot.busy = object(), False
        me = c.fox.runtime.pack.id
        c.pilot.under_pointer = lambda tab_of: (100.0, 300.0, 600.0, 200.0)
        c.sense, c.tab_now = None, lambda: None

        def first_look(text):   # (while it looks at "the kingfisher thread,", they finish typing "is this right")
            c._draft_once = original
            c._draft_latest = "the kingfisher thread, is this right"
            return False
        original = c._draft_once
        c._draft_once = first_look
        self.assertTrue(c.drafting(me, "the kingfisher thread, "))
        self.assertEqual(c.drafted_point[2], "pointer")

    def test_a_point_made_as_they_typed_is_not_carried_into_the_next_message(self):
        c = self.company('{"say": ""}')
        c.link, c.pilot.busy = object(), False
        c.drafted_point = ((1.0, 2.0, 3.0, 4.0), time.monotonic(), "Kingfishers dive.", 1)
        c.pilot.under_pointer = lambda tab_of: None                      # (resting on nothing now)
        self.assertFalse(c.point_at_once(self.job(c, "what does she mean")))
        self.assertIsNone(c.drafted_point)

    def test_small_talk_is_settled_at_once(self):
        c = self.company('{"say": "Evening. Still at it?", "point": "", "settled": true}')
        job = self.job(c, "hey fox")
        c.first_word(job, "hey fox", {})
        self.assertEqual((self.said(c), job.settled, job.said), (["Evening. Still at it?"], True, ["Evening. Still at it?"]))
        self.assertIn("first_word", [e["action"] for e in c.journal.read()])

    def test_anything_to_be_done_is_never_settled_by_the_quick_thought(self):
        c = self.company('{"say": "On it.", "settled": true}')
        job = self.job(c, "write me a line about herons")
        c.first_word(job, "write me a line about herons", {})
        self.assertEqual((self.said(c), job.settled, job.first_word), (["On it."], False, "On it."))

    def test_a_picture_is_never_settled_by_the_quick_thought(self):
        # (25 Nov: "so you can't see images on x?" was settled with "I can't see the pictures", and it never looked)
        c = self.company('{"say": "Let me look.", "settled": true}')
        job = self.job(c, "so you can't see images on x?")
        c.first_word(job, "so you can't see images on x?", {})
        self.assertFalse(job.settled)
        self.assertIn("never say you can't see pictures", company.FIRST_WORD)

    def test_asked_to_do_something_its_first_word_is_never_a_question_back(self):
        c = self.company('{"say": "Yes, I can look for one. Which image?", "settled": false}')
        job = self.job(c, "could you find an image for this essay?")
        c.first_word(job, "could you find an image for this essay?", {})
        self.assertEqual((self.said(c), job.first_word), ([], ""))

    def test_it_never_talks_over_the_considered_answer(self):
        c = self.company('{"say": "Mm, that one.", "settled": true}')
        job = self.job(c, "what do you think?")
        job.said.append("It is thin: nobody says who pays.")       # (the slower mind was quicker this time)
        c.first_word(job, "what do you think?", {})
        self.assertEqual((self.said(c), job.settled), ([], False))

    def test_its_cursor_goes_at_once_to_what_they_mean(self):
        c = self.company('{"say": "That one?", "point": "Herons wait an hour", "settled": false}')
        c.link = FakeBrowser([Tab(5, "https://x.com/home", "Home / X", True)])
        c.tab_now = lambda: c.link.tabs()[0]
        c.pilot.locate = lambda words, tab_of=None, look=True, stay=False: (100, 200, 300, 20) if not look and stay else None
        job = self.job(c, "what's this about?")
        c.first_word(job, "what's this about?", {})
        cursor = [m for m in c.sent if m.get("cmd") == "pilot"]
        self.assertEqual((cursor[0]["to"], cursor[0]["ring"]), ([250, 210], True))

    def test_in_write_it_knows_where_they_are_writing(self):
        c = self.company('{"say": "Nice opening.", "settled": true}')
        c.backend = FakeBackend([editor(id=21, pid=777, title="diary - Write")])
        c.pilot.writing = WriteFake("Dear diary,\nThe heron stood still.", caret=11)
        job = self.job(c, "how's it sound?")
        c.first_word(job, "how's it sound?", {})
        self.assertEqual(c.brain.quickly[0][1]["where_they_are_writing"], "Dear diary,")

    def test_nonsense_back_is_silence(self):
        c = self.company("I am not JSON")
        job = self.job(c, "hmm")
        c.first_word(job, "hmm", {})
        self.assertEqual((self.said(c), job.settled), ([], False))

    def test_a_turn_starts_the_quick_thought_beside_the_slow_one(self):
        c = self.company('{"say": "", "settled": false}')
        started = []
        c.first_word = lambda job, said, context: started.append(said)
        c.pilot.busy = False
        c.pilot.start = lambda what, mode, **kw: setattr(c.pilot, "job", Job(what, mode)) or True
        self.assertTrue(c.ask("is this right?"))
        for _ in range(100):
            if started:
                break
            threading.Event().wait(0.01)
        self.assertEqual(started, ["is this right?"])


class TheQuickModel(unittest.TestCase):
    def test_a_small_fast_model_without_extended_thinking(self):
        from chard.brain import Brain as RealBrain
        asked = []
        reply = types.SimpleNamespace(stop_reason="end_turn", content=[types.SimpleNamespace(type="text", text=' {"say": "Hi."} ')])
        client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(
            create=lambda **kw: asked.append(kw) or reply)))
        brain = RealBrain(client=client, fast_model="claude-haiku-5-5")
        self.assertEqual(brain.quick("sys", "now", {"they_said": "hi"}), '{"say": "Hi."}')
        kw = asked[0]
        self.assertEqual((kw["model"], kw["thinking"], kw["output_config"]), ("claude-haiku-5-5", {"type": "disabled"}, {"effort": "low"}))
        self.assertNotIn("betas", kw)
        self.assertNotIn("fallbacks", kw)
        self.assertEqual(kw["system"], [{"type": "text", "text": "sys", "cache_control": {"type": "ephemeral"}}])   # (kept: asked again, sooner)
        self.assertIsNone(RealBrain(client=client, fast_model="off").quick("sys", "now", {}))


class ScriptedForTheDesktopTests(unittest.TestCase):
    """CHARACTEROS_SCRIPTED_THINK: the quick model's answers apart from the considered ones."""

    def test_quick_answers_and_considered_ones_are_kept_apart(self):
        from chard.brain import Scripted
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "think.json"
            path.write_text(json.dumps([{"when": "Take", "reply": "considered"}, {"quick": True, "when": "first thought", "reply": "quick"}]))
            brain = Scripted(str(path))
            self.assertTrue(brain.fast_model)
            self.assertIsNone(brain.think("your first thought", "x", {}))   # (the quick one is not for the considered mind)
            self.assertEqual(brain.quick("your first thought", "now", {}), "quick")
            self.assertIsNone(brain.quick("your first thought", "now", {}))   # (each once)
            self.assertIsNone(brain.quick("sys", "Take the first step.", {}))
            self.assertEqual(brain.think("sys", "Take the first step.", {}), "considered")


class GettingReady(unittest.TestCase):
    """They open the box to say something to the Fox: it gets ready to answer while they type."""

    def client(self, fail=None):
        asked = []

        def create(**kw):
            asked.append(kw)
            if fail:
                raise fail
            return types.SimpleNamespace(stop_reason="max_tokens", content=[], usage=None)

        return types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(create=create))), asked

    def test_nothing_is_asked_and_the_instructions_are_kept_as_a_turn_will_ask(self):
        from chard.brain import Brain as RealBrain
        client, asked = self.client()
        brain = RealBrain(client=client)
        self.assertTrue(brain.warm("standing instructions"))
        brain.think("standing instructions", "Take the first step.", {"they_said": "hi"}, effort="medium")
        ready, turn = asked
        self.assertEqual(ready["max_tokens"], 0)
        self.assertEqual("getting ready", ready["messages"][0]["content"])        # (nothing of their screen)
        for same in ("model", "system", "output_config", "betas", "fallbacks"):
            self.assertEqual(ready[same], turn[same], same)
        self.assertEqual(turn["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertFalse(brain.warm("standing instructions"))                      # (once in a few minutes)
        self.assertEqual(len(asked), 2)

    def test_the_quick_first_word_is_got_ready_too_by_the_fast_model(self):
        from chard.brain import Brain as RealBrain
        client, asked = self.client()
        brain = RealBrain(client=client)
        self.assertTrue(brain.warm("the first word's instructions", quick=True))
        self.assertTrue(brain.warm("a turn's instructions"))                       # (each its own model, each once)
        brain.quick("the first word's instructions", "Your first thought.", {"they_said": "hi"})
        ready, _, first = asked
        self.assertEqual(ready["max_tokens"], 0)
        for same in ("model", "system", "output_config", "thinking"):
            self.assertEqual(ready[same], first[same], same)
        self.assertNotEqual(ready["model"], asked[1]["model"])

    def test_a_pages_long_words_go_first_kept_so_a_follow_up_need_not_read_them_again(self):
        from chard.brain import Brain as RealBrain
        client, asked = self.client()
        brain = RealBrain(client=client)
        long = "Herons wait an hour for one fish. " * 200
        for said in ("what's this about?", "and the second part?"):
            brain.think("standing instructions", "Take the first step.", {"they_said": said, "page": {"url": "https://a.example/", "text": long}},
                        steady=("page.text", "in_the_browser.the_document_open"))
        first, follow = asked
        kept, rest = first["messages"][0]["content"]
        self.assertEqual(kept["cache_control"], {"type": "ephemeral"})
        self.assertIn("Herons wait an hour", kept["text"])
        self.assertNotIn("Herons wait an hour", rest["text"])
        self.assertIn("what's this about?", rest["text"])
        self.assertIn("https://a.example/", rest["text"])
        self.assertEqual(follow["messages"][0]["content"][0], kept)                 # (the same, word for word: kept)

    def test_where_it_cannot_be_asked_that_way_the_turns_go_on_without(self):
        from chard.brain import Brain as RealBrain
        BadRequestError = type("BadRequestError", (Exception,), {})
        client, asked = self.client(fail=BadRequestError("max_tokens: 0 is not allowed here"))
        brain = RealBrain(client=client)
        self.assertFalse(brain.warm("sys"))
        self.assertFalse(brain.warm("other"))
        self.assertEqual(len(asked), 1)

    def test_the_turn_finds_exactly_what_was_got_ready(self):
        warmed = []
        p, brain, said, shots = WordsFirst.pilot(self, [browser()], '{"do": "answer", "say": "Hm."}')
        brain.warm = lambda system, effort, quick=False: warmed.append((system, effort)) or True
        self.assertTrue(p.get_ready())
        p.job = Job("what's this?", "ask")
        p.run(p.job, tab_of=lambda: None)
        self.assertEqual(warmed[0], (brain.asked[0][0], brain.asked[0][3]["effort"]))

    def test_the_first_words_instructions_are_got_ready_as_they_will_be_asked(self):
        c = FirstWord.company(self, '{"say": "Hm."}')
        warmed, c.pilot.busy, c.pilot.get_ready = [], False, lambda: True
        c.brain.fast_model = "fast"
        c.brain.warm = lambda system, effort="medium", quick=False: warmed.append((system, quick))
        c.brain.quick = lambda system, *a, **k: warmed.append((system, "asked")) or '{"say": ""}'
        self.assertTrue(c.get_ready("fox"))
        for _ in range(50):
            if warmed:
                break
            time.sleep(0.01)
        c.first_word(FirstWord.job(self, c, "hm?"), "hm?", {})
        (ready, quick), (asked, _) = warmed
        self.assertEqual((ready, quick), (asked, True))

    def test_only_for_the_fox_and_never_on_a_childs_computer(self):
        c = TurnsInCompany.company(self)
        c.pilot.get_ready = lambda: True
        self.assertTrue(c.get_ready("fox"))
        self.assertEqual([e["action"] for e in c.journal.read()], ["got_ready"])
        self.assertFalse(c.get_ready("owl"))
        c.kid = True
        self.assertFalse(c.get_ready("fox"))


class SaidAsItComes(unittest.TestCase):
    """The reply streams in, and what it says is said as soon as it has come, before the rest."""

    def test_the_say_and_the_do_out_of_a_reply_still_coming(self):
        from chard.brain import early_say
        self.assertIsNone(early_say('{"say": "Here it'))
        self.assertIsNone(early_say('{"say": "Here it is."'))             # (not yet what it will do)
        self.assertEqual(early_say('{"say": "He said \\"no\\".", "do": "edit", "edits": [{"find": '), ('He said "no".', "edit"))

    def test_streamed_from_the_api(self):
        from chard.brain import Brain as RealBrain
        pieces = ['{"say": "Two ', 'lines, in your voice.", "do"', ': "edit", "edits": [{"find": "", "put": "Herons."}]}']
        final = types.SimpleNamespace(stop_reason="end_turn", content=[types.SimpleNamespace(type="text", text="".join(pieces))])
        heard, asked = [], []

        class Stream:
            text_stream = iter(pieces)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get_final_message(self):
                return final
        client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(
            stream=lambda **kw: asked.append(kw) or Stream())))
        reply = RealBrain(client=client).think("sys", "now", {}, on_say=lambda say, do: heard.append((say, do)))
        self.assertEqual(heard, [("Two lines, in your voice.", "edit")])
        self.assertEqual(reply, "".join(pieces))
        self.assertEqual(asked[0]["fallbacks"], "default")

    def test_if_streaming_will_not_do_it_asks_again_all_at_once(self):
        from chard.brain import Brain as RealBrain
        final = types.SimpleNamespace(stop_reason="end_turn", content=[types.SimpleNamespace(type="text", text='{"do": "done"}')])

        def stream(**kw):
            raise ValueError("no streaming here")
        client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(stream=stream, create=lambda **kw: final)))
        self.assertEqual(RealBrain(client=client).think("sys", "now", {}, on_say=lambda say, do: None), '{"do": "done"}')

    def test_the_quick_first_word_is_handed_on_the_moment_it_has_come(self):
        from chard.brain import Brain as RealBrain
        pieces = ['{"say": "That rep', 'ly of his? Mm."', ', "point": "nobody says who pays"', ', "settled": false}']
        final = types.SimpleNamespace(stop_reason="end_turn", content=[types.SimpleNamespace(type="text", text="".join(pieces))])
        heard, asked = [], []

        class Stream:
            def __init__(self):
                self.text_stream = (heard.append(("piece", p)) or p for p in pieces)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get_final_message(self):
                return final
        client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(
            stream=lambda **kw: asked.append(kw) or Stream())))
        brain = RealBrain(client=client, fast_model="claude-haiku-5-5")
        reply = brain.quick("sys", "now", {}, on_say=lambda say: heard.append(("say", say)))
        self.assertEqual(heard[:3], [("piece", pieces[0]), ("piece", pieces[1]), ("say", "That reply of his? Mm.")])   # (before where it points)
        self.assertEqual(reply, "".join(pieces))
        self.assertEqual((asked[0]["model"], asked[0]["thinking"]), ("claude-haiku-5-5", {"type": "disabled"}))

    def test_a_fast_model_that_will_not_take_the_question_is_let_be(self):
        from chard.brain import Brain as RealBrain
        BadRequestError = type("BadRequestError", (Exception,), {})

        def create(**kw):
            raise BadRequestError("thinking may not be disabled")
        client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(create=create)))
        brain = RealBrain(client=client, fast_model="claude-haiku-5-5")
        self.assertIsNone(brain.quick("sys", "now", {}))
        self.assertEqual(brain.fast_model, "")                         # (it is not asked again this sitting)

    def test_said_once_as_it_came_and_not_again_when_the_step_is_taken(self):
        class Streaming(Brain):
            def think(self, system, instruction, observed, on_say=None, **kw):
                reply = super().think(system, instruction, observed, **kw)
                if on_say is not None:
                    on_say(json.loads(reply)["say"], json.loads(reply)["do"])
                return reply
        brain = Streaming('{"say": "Two lines, in your voice.", "do": "edit", "edits": [{"find": "", "put": " Herons."}]}')
        p, _stage, said = pilot_for([editor(id=21, pid=777)], brain)
        p.writing = WriteFake("Dear diary,")
        p.job = Job("add a line", "ask")
        p.run(p.job)
        self.assertEqual(said, ["Two lines, in your voice."])
        self.assertEqual(p.writing.text, "Dear diary, Herons.")

    def test_pointing_it_waits_to_talk_until_its_cursor_is_there(self):
        p, _stage, said = pilot_for([editor(id=21, pid=777)], Brain())
        p.job = Job("where?", "ask")
        p.job.state = "running"
        p._early(p.job)("Here.", "point")
        self.assertEqual(said, [])
        p._early(p.job)("On it.", "edit")
        self.assertEqual(said, ["On it."])


class WhatHeldThem(unittest.TestCase):
    def test_for_that_video_it_looks_at_the_picture_it_kept(self):
        from chard.sense import Frames
        frames = Frames()
        frames.add(b"heron-frame", "replayed", "a heron catching a fish")
        brain = Brain('{"do": "look", "what": "kept"}', '{"do": "answer", "say": "Grey heron. Lovely strike."}')
        p, _stage, said = pilot_for([editor(id=21, pid=777)], brain)
        shots = []
        p.screen = lambda: shots.append(1) or b"screen-now"
        p.writing, p.frames = WriteFake("x"), frames
        p.job = Job("what bird was that in the video?", "ask")
        p.run(p.job)
        self.assertEqual(brain.asked[0][2]["picture_kept"]["when_they"], "watched it round again")
        self.assertEqual([a[3]["image"] for a in brain.asked], [None, b"heron-frame"])
        self.assertIn("not the screen now", brain.asked[1][2]["screenshot"])
        self.assertEqual((shots, said), ([], ["Grey heron. Lovely strike."]))

    def test_to_press_it_is_shown_the_screen_as_it_is_not_the_picture_it_kept(self):
        from chard.sense import Frames
        frames = Frames()
        frames.add(b"heron-frame", "replayed", "a heron")
        seat = Hands()
        brain = Brain('{"do": "look", "what": "kept"}', '{"do": "click", "x": 50, "y": 60}', '{"do": "click", "x": 51, "y": 61}')
        p, _stage, _said = pilot_for([editor(id=21, pid=777)], brain, seat=seat)
        p.writing, p.frames = WriteFake("x"), frames
        p.job = Job("press play on it again", "ask")
        p.run(p.job)
        self.assertEqual([a[3]["image"] for a in brain.asked][:3], [None, b"heron-frame", b"jpeg"])
        self.assertIn(("click", 51, 61), seat.did)
        self.assertNotIn(("click", 50, 60), seat.did)


class HeldForAnotherDay(unittest.TestCase):
    def test_what_they_searched_for_is_kept_and_found_again(self):
        from chard.daemon import relay_signals
        from chard.library import Library
        from chard.sense import Sense
        library, heard = Library(), []
        sense = Sense(clock=lambda: 10.0, private=lambda host: False)
        for at, url in ((1, "https://www.google.com/search?q=grey+heron+hunting"), (2, "https://www.google.com/search?q=grey+heron+hunting&start=10"),
                        (3, "https://en.wikipedia.org/wiki/Grey_heron")):
            sense.ingest([{"kind": "page", "tab": 1, "active": True, "url": url, "title": "a page", "t": at * 1000}])
        relay_signals(sense, heard.append, library)
        self.assertEqual([e["type"] for e in heard], ["page.searched"])   # (the next page of results is the same search)
        self.assertEqual(library.count(), 1)
        found = library.search("heron hunting")
        self.assertEqual((found[0]["kind"], found[0]["title"]), ("searched", "grey heron hunting"))

    def test_what_they_have_been_at_lately_but_never_a_private_pages_name(self):
        from chard import attention as attending
        from chard.company import private_key
        clock = [0.0]
        watch = attending.Attention(clock=lambda: clock[0])
        for key, label, seconds in (("app:foot", "~/src: make", 300), ("page:https://mail.google.com/mail/u/0/", "Inbox (3) - dana@example.com", 200),
                                    ("page:https://x.com/messages/123", "Messages / X", 60), ("page:https://en.wikipedia.org/wiki/Heron", "Heron - Wikipedia", 120),
                                    ("app:foot", "~/src: make", 10)):
            for _ in range(seconds):
                clock[0] += 1
                watch.note(key, label)
        self.assertEqual(watch.lately(leave_out=private_key), [{"what": "~/src: make", "minutes": 5.2}, {"what": "Heron - Wikipedia", "minutes": 2.0}])

    def test_what_held_them_is_kept_for_another_day_and_brought_back(self):
        from chard.daemon import file_held
        from chard.library import Library
        library = Library()
        event = {"type": "media.replayed", "what": "a heron catching a fish in one strike", "times": 4, "played": 62,
                 "host": "x.com", "page": "Home / X"}
        self.assertTrue(file_held(library, event))
        self.assertTrue(file_held(library, dict(event, times=8)))       # (the same clip again: another visit, not another entry)
        self.assertEqual(library.count(), 1)
        self.assertEqual(library.recent()[0]["times"], 2)
        self.assertFalse(file_held(library, {"type": "item.lingered", "what": ""}))
        c = FirstWord.company(self, '{"say": ""}')
        c.fox.runtime.library = library
        c.pilot.busy = False
        c.pilot.start = lambda what, mode, **kw: c.pilot.__dict__.update(started=(what, kw)) or False
        c.ask("what was that heron thing I saw?")
        shelf = c.pilot.started[1]["context"]["from_their_library"]
        self.assertEqual((shelf[0]["kind"], shelf[0]["title"]), ("held", "Home / X"))
        self.assertIn("watched round 8 times", shelf[0]["passage"])
        asked = []
        c.brain.quick = lambda system, instruction, observed, **kw: asked.append(observed) or '{"say": "The heron, yes?"}'
        job = FirstWord.job(self, c, "what was that heron thing I saw?")
        c.first_word(job, "what was that heron thing I saw?", c.pilot.started[1]["context"])
        self.assertEqual(asked[0]["from_their_library"][0]["title"], "Home / X")   # (the quick first word knows it too)
        self.assertNotIn("source", shelf[0], "a name of the library's (held:...) is never handed over as a place to open")
        self.assertTrue(asked[0].get("they_mean_something_from_before"), "\"I saw\": not what is on the screen now")
        self.assertFalse(c.ability({"do": "open", "url": "held:x.com:4fe25d4c6dec95c0"}, job), "never searched for as words")

    def test_a_post_that_held_them_is_kept_at_its_own_address_and_the_fox_s_doings_are_not_kept(self):
        from chard.daemon import file_held, relay_signals
        from chard.library import Library
        library = Library()
        post = {"type": "item.lingered", "what": "Bo Ren @Bosefina I've been interviewing my dad every week to build an AI dadbot",
                "host": "x.com", "page": "Home / X", "seconds": 24, "link": "x.com/Bosefina/status/2125"}
        self.assertTrue(file_held(library, post))
        self.assertEqual(library.recent()[0]["source"], "https://x.com/Bosefina/status/2125")
        heard = []
        sense = types.SimpleNamespace(signals=lambda: [
            dict(post, what="signüll weird fun facts", link="", fox=True),
            {"type": "page.searched", "what": "from:signulll weird fun facts", "host": "x.com", "fox": True},
            {"type": "media.replayed", "what": "a looping clip", "host": "x.com", "times": 8, "played": 110, "fox": True},
            {"type": "page.searched", "what": "herons", "host": "duckduckgo.com", "fox": False}])
        relay_signals(sense, heard.append, library)
        self.assertEqual([e["what"] for e in heard], ["herons"])
        self.assertEqual(sorted(r["kind"] for r in library.recent()), ["held", "searched"], "only theirs: the post, and their search")

    def test_the_fox_is_at_work_while_busy_and_only_a_moment_after(self):
        from chard.pilot import Pilot
        now = time.time()
        self.assertTrue(Pilot.at_work(types.SimpleNamespace(busy=True, free_since=-1e18)))
        self.assertTrue(Pilot.at_work(types.SimpleNamespace(busy=False, free_since=now - 1)), "its last page still coming up")
        self.assertFalse(Pilot.at_work(types.SimpleNamespace(busy=False, free_since=now - 5)),
                         "a page they open themselves after its answer is theirs")

    def test_what_it_saw_when_it_looked_is_kept_as_its_own(self):
        from chard.library import Library
        c = FirstWord.company(self, '{"say": ""}')
        c.fox.runtime.library = library = Library()
        job = FirstWord.job(self, c, "what was in that football video earlier")
        job.state, job.looked, job.said = "finished", 1, ["Opening it.", "Keegan-Michael Key fired up in a Penn State locker room."]
        job.done = [{"step": {"do": "open"}}, {"step": {"do": "answer"}}]
        self.assertTrue(c.keep_what_it_saw(job))
        hit = library.search("Penn State locker room", limit=1)[0]
        self.assertEqual(hit["kind"], "saw")
        self.assertIn("the Fox looked at the screen", hit["passage"])
        job.looked = 0
        job.said = ["Something else it said without looking at all."]
        self.assertFalse(c.keep_what_it_saw(job), "only what it saw by looking")
        job.looked, job.said, job.done = 1, ["signüll's fun facts, opening it for you now."], [{"step": {"do": "open"}}]
        self.assertFalse(c.keep_what_it_saw(job), "a page opened is not something seen")


class PapersRead(unittest.TestCase):
    def test_a_paper_they_stayed_with_is_kept_by_its_own_words(self):
        from chard.daemon import file_page
        from chard.documents import Documents as Reader
        from chard.library import Library
        library = Library()
        link = types.SimpleNamespace(sense=None, read_page=lambda *a, **k: self.fail("no page script runs in a PDF"))
        reader = Reader(private=lambda host: False, fetch=lambda u: b"%PDF-1.4", extract=lambda path: "Herons hunt by standing still. " * 20)
        file_page(library, link, Tab(7, "https://example.org/papers/herons.pdf", "herons.pdf", True), reader)
        self.assertEqual(library.search("standing still herons", limit=1)[0]["title"], "herons.pdf")


class InTheLoop(unittest.TestCase):
    """The daemon's once-a-second pieces for the browser sense."""

    def sense_on(self, tab=5):
        from chard.sense import Sense
        sense = Sense()
        now = sense.clock() * 1000
        sense.ingest([{"kind": "view", "tab": tab, "url": "https://x.com/home", "title": "Home / X", "t": now, "active": True,
                       "items": [{"id": "a", "kind": "post", "text": "Herons wait an hour for one fish.", "screen": 0.6}]},
                      {"kind": "copy", "tab": tab, "url": "https://x.com/home", "t": now, "text": "one fish"}])
        return sense

    def test_a_glance_in_a_page_waits_for_a_moment_of_focus(self):
        from chard.daemon import FOCUS_WAIT, focus_moment
        from chard.sense import Frames
        sense, frames, glance, tab = self.sense_on(), Frames(), {}, Tab(5, "https://x.com/home", "Home / X", True)
        self.assertEqual(focus_moment(glance, 100.0, sense, tab, frames), (False, None))        # (nothing telling yet: it waits)
        frames.add(b"stopped-here", "stopped", "herons")
        ready, moment = focus_moment(glance, 101.0, sense, tab, frames)
        self.assertEqual((ready, moment["jpeg"]), (True, b"stopped-here"))
        self.assertEqual(focus_moment({}, 100.0, sense, None, frames), (True, None))           # (not in a page it follows: as before)
        waited = {"due_since": 100.0 - FOCUS_WAIT}
        self.assertEqual(focus_moment(waited, 100.0, sense, tab, Frames()), (True, None))     # (waited long enough: it looks anyway)

    def test_signals_go_to_the_reflexes_and_what_held_them_to_the_library(self):
        from chard.daemon import relay_signals
        from chard.library import Library
        sense, heard, library = self.sense_on(), [], Library()
        sense._signal("media.replayed", sense.pages[5], what="a heron catching a fish in one strike", times=4, played=40)
        window = browser()
        relay_signals(sense, heard.append, library, window)
        self.assertEqual([e["type"] for e in heard], ["page.copied", "media.replayed"])
        self.assertIs(heard[0]["window"], window)
        self.assertEqual(library.count(), 1)
        sense._signal("item.lingered", sense.pages[5], what="a post they stayed on for a long while", seconds=30)
        relay_signals(sense, heard.append, library, quiet=True)                                 # (away: kept, not heard)
        self.assertEqual((len(heard), library.count()), (2, 2))


if __name__ == "__main__":
    unittest.main()
