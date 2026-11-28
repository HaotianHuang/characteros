"""Act II, undo the world: whatever the Fox did to your files, put back, and that too undone."""
import tempfile
import time
import unittest
from pathlib import Path

from unittest import mock

from chard.undo import Before, summary
from shell.body import Body
from shell.cast import Cast
from tests.unit.test_depth import run, send


class World(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.docs = base / "Documents"
        (self.docs / "essays").mkdir(parents=True)
        (self.docs / "essays" / "river.md").write_text("Chapter one.\n")
        (self.docs / "list.txt").write_text("eggs\nmilk\n")
        (self.docs / ".git").mkdir()
        (self.docs / ".git" / "HEAD").write_text("ref: main\n")
        self.before = Before(base / "state" / "before", folders=[self.docs])

    def tearDown(self):
        self.tmp.cleanup()

    def fox_works(self):
        time.sleep(0.01)
        (self.docs / "essays" / "river.md").write_text("Chapter one, rewritten by a fox.\n")
        (self.docs / "list.txt").unlink()
        (self.docs / "essays" / "fox-notes.md").write_text("Ideas.\n")
        (self.docs / ".git" / "HEAD").write_text("ref: fox\n")

    def test_what_a_job_changed(self):
        name = self.before.keep("tidy my essay")
        self.fox_works()
        found = {(Path(c["path"]).name, c["how"]) for c in self.before.changes(name)}
        self.assertEqual(found, {("river.md", "changed"), ("list.txt", "gone"), ("fox-notes.md", "new")},
                         "not the tool folders (.git)")

    def test_put_back_as_it_was_and_that_can_be_put_back_too(self):
        name = self.before.keep("tidy my essay")
        self.fox_works()
        self.before.changes(name)
        done = self.before.put_back(name)
        self.assertEqual((done["back"], done["removed"], done["could_not"]), (2, 1, []))
        self.assertEqual((self.docs / "essays" / "river.md").read_text(), "Chapter one.\n")
        self.assertEqual((self.docs / "list.txt").read_text(), "eggs\nmilk\n")
        self.assertFalse((self.docs / "essays" / "fox-notes.md").exists())
        self.assertEqual(self.before.put_forward(name), 3)
        self.assertEqual((self.docs / "essays" / "river.md").read_text(), "Chapter one, rewritten by a fox.\n")
        self.assertEqual((self.docs / "essays" / "fox-notes.md").read_text(), "Ideas.\n")
        self.assertFalse((self.docs / "list.txt").exists())

    def test_the_stack_newest_first_only_jobs_that_changed_something(self):
        quiet = self.before.keep("look at the essay")
        self.before.changes(quiet)
        busy = self.before.keep("tidy my essay")
        self.fox_works()
        self.before.changes(busy)
        stack = self.before.stack()
        self.assertEqual([j["what"] for j in stack], ["tidy my essay"])
        self.assertEqual(summary(stack[0]["changes"]), "fox-notes.md, river.md and list.txt")

    def test_tidy_keeps_a_week(self):
        now = [time.time()]
        before = Before(self.before.root, folders=[self.docs], clock=lambda: now[0])
        old = before.keep("long ago")
        now[0] += 8 * 86400
        before.keep("today")
        self.assertFalse((before.root / old).exists())

    def test_nothing_to_keep_with_no_folders(self):
        self.assertIsNone(Before(self.before.root, folders=[]).keep("x"))


class PageByPage(World):
    def test_each_files_changes_marked(self):
        name = self.before.keep("tidy my essay")
        self.fox_works()
        self.before.changes(name)
        river = str(self.docs / "essays" / "river.md")
        marks = self.before.marks(name, river)
        hows = {h: t for h, t in marks[0]}
        self.assertIn("rewritten by a fox", hows.get("new", ""))
        self.assertEqual(self.before.marks(name, str(self.docs / "essays" / "fox-notes.md")), [[["new", "Ideas."]]])
        self.assertEqual(self.before.marks(name, str(self.docs / "list.txt")), [[["gone", "eggs milk"]]])

    def test_one_page_put_back_the_rest_as_it_left_them_and_that_undone(self):
        name = self.before.keep("tidy my essay")
        self.fox_works()
        self.before.changes(name)
        river, notes = self.docs / "essays" / "river.md", self.docs / "essays" / "fox-notes.md"
        done = self.before.put_back(name, [str(river)])
        self.assertEqual(done["back"], 1)
        self.assertEqual(river.read_text(), "Chapter one.\n")
        self.assertTrue(notes.exists(), "not that one")
        self.assertFalse((self.docs / "list.txt").exists(), "nor that")
        self.before.put_back(name, [str(notes)])
        self.assertFalse(notes.exists())
        self.assertEqual(self.before.put_forward(name, [str(river)]), 1)
        self.assertEqual(river.read_text(), "Chapter one, rewritten by a fox.\n")
        self.assertFalse(notes.exists(), "only what was asked comes forward")
        self.assertEqual(self.before.put_forward(name), 1)
        self.assertTrue(notes.exists())

    def test_not_text_no_marks(self):
        name = self.before.keep("draw")
        (self.docs / "picture.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0")
        self.assertEqual(self.before.marks(name, str(self.docs / "picture.png")), [])


PAGES = [{"path": "/d/river.md", "file": "river.md", "how": "changed", "marks": [[["same", "Chapter one"], ["new", ", rewritten"]]]},
         {"path": "/d/notes.md", "file": "notes.md", "how": "new", "marks": [[["new", "Ideas."]]]},
         {"path": "/d/list.txt", "file": "list.txt", "how": "gone", "marks": [[["gone", "eggs milk"]]]}]


class Stack(unittest.TestCase):
    def make(self):
        cast = Cast(Body)
        cast.resize(1280, 720)
        send(cast, cmd="audience", kid=False)
        send(cast, cmd="changed_files", name="job1", text="I changed 3 files", pages=PAGES)
        return cast

    def press(self, cast, answer):
        _label, bx, by, bw, bh = next(b[1:] for b in cast.world_buttons() if b[0] == answer)
        return send(cast, cmd="press", x=bx + bw / 2, y=by + bh / 2)[1]

    def test_flip_keep_and_toss_page_by_page(self):
        cast = self.make()
        self.assertEqual(cast.world_page()["file"], "river.md")
        self.assertEqual({b[0] for b in cast.world_buttons()}, {"toss", "keep", "prev", "next"})
        self.press(cast, "next")
        self.assertEqual(cast.world_page()["file"], "notes.md")
        self.press(cast, "keep")
        self.assertIn({"name": "world.keep", "job": "job1", "path": "/d/notes.md", "how": "new"}, cast.signals)
        self.assertEqual(cast.world_page()["file"], "list.txt", "on to the next one left")
        self.assertTrue(cast.busy(), "the page slides away")
        self.press(cast, "toss")
        self.assertIn({"name": "world.toss", "job": "job1", "path": "/d/list.txt", "how": "gone"}, cast.signals)
        self.assertEqual(cast.world_page()["file"], "river.md")
        self.assertNotIn("next", {b[0] for b in cast.world_buttons()}, "one left: nothing to flip")
        self.press(cast, "keep")
        self.assertIsNone(cast.world_page())
        self.assertEqual({b[0] for b in cast.world_buttons()}, {"forward", "done"})
        scene = send(cast, cmd="scene")[1]["changed_files"]
        self.assertEqual(scene["pages"], [["river.md", "kept"], ["notes.md", "kept"], ["list.txt", "tossed"]])

    def test_what_went_back_taken_up_again(self):
        cast = self.make()
        self.press(cast, "toss")
        self.press(cast, "toss")
        self.press(cast, "keep")
        self.press(cast, "forward")
        self.assertIn({"name": "world.forward", "job": "job1", "paths": ["/d/river.md", "/d/notes.md"]}, cast.signals)
        run(cast, 2)
        self.assertIsNone(cast.world_card())

    def test_all_kept_it_goes(self):
        cast = self.make()
        for _ in PAGES:
            self.press(cast, "keep")
        run(cast, 2)
        self.assertIsNone(cast.world_card())


class Company(unittest.TestCase):
    def company(self):
        from chard.company import Company
        company = Company.__new__(Company)
        company.pilot = mock.Mock()
        company.pilot.before.put_back.return_value = {"back": 1, "removed": 0, "could_not": []}
        company.pilot.before.marks.return_value = [[["new", "x"]]]
        company.journal = mock.Mock()
        company.sent = []
        company.send = lambda **cmd: company.sent.append(cmd) or {}
        return company

    def test_the_pages_it_hands_over(self):
        company = self.company()
        company.files_changed(None, "job1", [{"path": "/d/river.md", "how": "changed", "can_put_back": True},
                                             {"path": "/d/notes.md", "how": "new", "can_put_back": True}])
        pages = company.sent[0]["pages"]
        self.assertEqual([(p["file"], p["how"]) for p in pages], [("river.md", "changed"), ("notes.md", "new")])
        self.assertEqual(pages[0]["marks"], [[["new", "x"]]])

    def test_a_page_tossed_puts_that_file_back_alone(self):
        company = self.company()
        self.assertTrue(company.signal("world.toss", {"job": "job1", "path": "/d/river.md", "how": "changed"}))
        company.pilot.before.put_back.assert_called_once_with("job1", ["/d/river.md"])
        self.assertEqual(company.journal.record.call_args[0][1], "file_put_back")
        self.assertTrue(company.signal("world.forward", {"job": "job1", "paths": ["/d/river.md"]}))
        company.pilot.before.put_forward.assert_called_once_with("job1", ["/d/river.md"])


if __name__ == "__main__":
    unittest.main()
