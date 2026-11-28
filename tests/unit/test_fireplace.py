"""Act III, the fireplace: a page tossed in is forgotten wherever it was kept, and nothing says which it was."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chard.backend import Window
from chard.browser import Tab
from chard.fireplace import burn, same_page, told
from chard.gifts import Gifts
from chard.margin import Margin
from chard.notebook import Notebook
from chard.threads import Desk
from shell.body import Body
from shell.cast import Cast
from tests.unit.test_depth import run, send
from tests.unit.test_threads import NOW, Find

HERONS = "https://birds.example/herons"


class Burn(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        case = Find()
        case.setUp()
        self.library = case.library
        self.margin = Margin(base / "margin.db")
        self.margin.keep(HERONS + "#:~:text=grey", "Grey herons return", "the crux", who="you")
        self.margin.keep("https://science.example/memory", "How animals remember", "and this", who="fox")
        self.notebook = Notebook(base / "notebook.jsonl")
        self.notebook.add("read", "Herons of the Estuary", url="https://www.birds.example/herons/")
        self.notebook.add("read", "How animals remember places", url="https://science.example/memory")
        self.notebook.note_night("A shooting star went over the desktop at 2:14 am; the Fox slept through it.",
                                 dreamt=["Estuary", "Animals"])
        self.desk = Desk(base / "threads.json", clock=lambda: NOW)
        self.desk.look(self.library)
        self.gifts = Gifts(base / "gifts.json", clock=lambda: NOW)
        self.gifts.given.append({"source": HERONS, "at": NOW, "opened": True})
        self.link = mock.Mock(request=mock.Mock(return_value=3))

    def tearDown(self):
        self.tmp.cleanup()

    def test_gone_from_everywhere_it_was_kept(self):
        before = len(self.desk.threads[0]["entries"])
        gone = burn(HERONS, library=self.library, margin=self.margin, notebook=self.notebook, threads=self.desk,
                    gifts=self.gifts, link=self.link)
        self.assertEqual(gone, {"library": 1, "marks": 1, "notebook": 1, "dreams": 1, "threads": 1, "gifts": 1, "history": 3})
        night = next(r for r in self.notebook.rows if r["kind"] == "night")
        self.assertEqual(night["dreamt"], ["Animals"], "the Fox's dreams of it gone too")
        self.assertNotIn("Estuary", (Path(self.tmp.name) / "notebook.jsonl").read_text())
        self.assertFalse(any(h["source"] == HERONS for h in self.library.search("grey herons feeding spots", limit=10)))
        self.assertEqual(self.margin.on(HERONS), [])
        self.assertEqual(len(self.margin.on("https://science.example/memory")), 1, "only that page's marks")
        self.assertEqual([r["text"] for r in self.notebook.rows if r["kind"] != "night"], ["How animals remember places"])
        self.assertEqual(len(self.desk.threads[0]["entries"]), before - 1)
        self.assertNotIn(HERONS, json.dumps(json.loads(self.desk.path.read_text())))
        self.assertEqual(self.gifts.given, [])
        self.link.request.assert_called_once_with(timeout=4, forget_url=HERONS)

    def test_the_same_page_however_it_was_reached(self):
        self.assertTrue(same_page("https://www.birds.example/herons/?utm_source=x#top", HERONS))
        self.assertFalse(same_page("https://birds.example/herons/2", HERONS))
        self.assertFalse(same_page("", ""))

    def test_a_document_is_forgotten_but_its_file_untouched(self):
        essay = Path(self.tmp.name) / "heron-essay.md"
        essay.write_text("Notes for my essay.")
        self.library.file_away("wrote", "heron-essay.md", str(essay), "Notes for my essay. " * 10)
        gone = burn(str(essay), library=self.library, link=self.link)
        self.assertEqual(gone["library"], 1)
        self.assertEqual(gone["history"], 0, "a file has no browser history")
        self.assertTrue(essay.exists())

    def test_what_the_journal_is_told_says_nothing_of_which(self):
        self.assertEqual(told({"library": 1, "marks": 2, "notebook": 0}), "1 library, 2 marks")
        self.assertEqual(told({}), "nothing kept")


class Tossed(unittest.TestCase):
    def company(self, front, tab=None):
        from chard.company import Company
        company = Company.__new__(Company)
        company.backend = mock.Mock(list_windows=lambda: [front])
        company.last_front_id = None
        company.browser_apps = {"chromium-browser"}
        company.tab_now = lambda: tab
        company.pilot = mock.Mock(writing=mock.Mock(here=lambda pid: pid == 42, read=lambda pid: {"path": "/home/dana/essay.md"}))
        company.fox = mock.Mock()
        company.sent = []
        company.send = lambda **cmd: company.sent.append(cmd) or {"burning": True, "hearth": [1250, 700]}
        company.library = company.margin = company.notebook = company.gifts = company.threads = None
        company.sense, company.frames = mock.Mock(), mock.Mock()
        company.link = mock.Mock()
        company.journal = mock.Mock()
        return company

    def toss(self, company):
        with mock.patch("chard.company.threading.Thread", side_effect=lambda target, args, daemon: mock.Mock(
                start=lambda: target(*args))), mock.patch("chard.company.time.sleep"):
            return company.toss_in_fire("user")

    def test_a_page_flies_in_its_tab_closes_and_the_journal_keeps_no_address(self):
        page = Window(3, "chromium-browser", "Herons - Chromium", 100, 80, 900, 600, focused=True)
        company = self.company(page, Tab(11, HERONS, "Herons of the Estuary", True))
        self.assertTrue(self.toss(company))
        self.assertEqual(company.sent[0], {"cmd": "burn", "x": 550.0, "y": 220, "title": "Herons of the Estuary"})
        company.fox.hear.assert_called_with({"type": "page.burning", "x": 1180, "seconds": 0})
        company.link.close_tab.assert_called_once_with(11)
        company.sense.forget_page.assert_called_once_with(HERONS, "Herons of the Estuary")
        args = company.journal.record.call_args[0]
        self.assertEqual(args[1], "page_burned")
        self.assertNotIn("birds", json.dumps(args[2]))
        self.assertNotIn("Herons", json.dumps(args[2]))

    def test_their_document_in_write_stays_open(self):
        doc = Window(4, "org.characteros.Write", "essay - Write", 100, 80, 900, 600, focused=True, pid=42)
        company = self.company(doc)
        self.assertTrue(self.toss(company))
        self.assertEqual(company.sent[0]["title"], "essay.md")
        company.link.close_tab.assert_not_called()

    def test_nothing_to_burn(self):
        term = Window(5, "foot", "~", 100, 80, 900, 600, focused=True, pid=9)
        company = self.company(term)
        self.assertFalse(self.toss(company))
        self.assertEqual(company.sent, [])
        company.fox.hear.assert_called_with({"type": "hearth.nothing", "seconds": 0})


class Hearth(unittest.TestCase):
    def make(self):
        cast = Cast(Body)
        cast.resize(1280, 720)
        send(cast, cmd="audience", kid=False)
        send(cast, cmd="dock", apps=[{"id": "web", "label": "Web", "icon": "web"}])
        return cast

    def test_on_the_floor_bottom_right_and_the_yarn_beside_it(self):
        cast = self.make()
        send(cast, cmd="threads", threads=[{"id": "herons", "name": "herons", "count": 4}], new=[])
        run(cast, 2)
        alone = cast.yarn()[0][1]
        _done, result = send(cast, cmd="hearth", on=True)
        box = cast.hearth_box()
        self.assertEqual(result["hearth"], [round(box[0] + box[2] / 2), round(box[1] + box[3] / 2)])
        self.assertGreater(box[0], 1180)
        self.assertEqual(box[1] + box[3], 718, "standing on the floor")
        self.assertLess(cast.yarn()[0][1] + 18, cast.hearth_box()[0], "the yarn moves over for it")
        self.assertLess(cast.yarn()[0][1], alone)

    def test_pressed_it_asks_for_the_page_in_front(self):
        cast = self.make()
        send(cast, cmd="hearth", on=True)
        x, y, w, h = cast.hearth_box()
        _done, result = send(cast, cmd="press", x=x + w / 2, y=y + h / 2)
        self.assertEqual(result["hit"], ["hearth", None])
        self.assertIn({"name": "hearth.pressed"}, cast.signals)

    def test_a_page_flies_in_and_the_fire_flares(self):
        cast = self.make()
        send(cast, cmd="hearth", on=True)
        _done, result = send(cast, cmd="burn", x=500, y=200, title="Herons")
        self.assertTrue(result["burning"])
        self.assertTrue(cast.busy())
        paper, flare = cast.burn_flight()
        self.assertEqual((round(paper[0]), round(paper[1])), (500, 200))
        run(cast, 0.5)
        paper, _ = cast.burn_flight()
        self.assertLess(paper[1], 450, "on an arc, well above the straight line down to the fire")
        run(cast, 0.5)
        paper, flare = cast.burn_flight()
        self.assertIsNone(paper)
        self.assertGreater(flare, 0.9)
        run(cast, 2)
        self.assertEqual(cast.burn_flight(), (None, 0.0))
        self.assertIsNone(cast.burning)

    def test_not_on_a_childs_desktop(self):
        cast = self.make()
        cast.kid = True
        send(cast, cmd="hearth", on=True)
        self.assertIsNone(cast.hearth_box())


if __name__ == "__main__":
    unittest.main()
