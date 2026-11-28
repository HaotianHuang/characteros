"""Act III, the night: in the morning, their cursor waits in yesterday's sentence."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chard.yesterday import AWAY, Yesterday, sentence_at

TEXT = "# Summer\n\nThe river was slow. It was brown and wide, the way rivers are in summer. Herons stood in it.\n\nThe end"


class Sentence(unittest.TestCase):
    def test_the_sentence_the_caret_is_in(self):
        caret = TEXT.index("brown") + 2
        sentence, within = sentence_at(TEXT, caret)
        self.assertEqual(sentence, "It was brown and wide, the way rivers are in summer.")
        self.assertEqual(sentence[within:within + 3], "own")

    def test_a_line_without_a_full_stop(self):
        self.assertEqual(sentence_at(TEXT, len(TEXT) - 1)[0], "The end")
        self.assertEqual(sentence_at(TEXT, 3)[0], "# Summer")

    def test_at_the_very_start_and_past_the_end(self):
        self.assertEqual(sentence_at("", 0), ("", 0))
        self.assertEqual(sentence_at("One. Two", 99)[0], "Two")


class Kept(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.essay = base / "essay.md"
        self.essay.write_text(TEXT)
        self.now = [1_000_000.0]
        self.yesterday = Yesterday(base / "state" / "yesterday.json", clock=lambda: self.now[0])

    def tearDown(self):
        self.tmp.cleanup()

    def shown(self, caret=None):
        return {"text": TEXT, "caret": TEXT.index("Herons") + 4 if caret is None else caret, "path": str(self.essay)}

    def test_waits_after_a_night_not_after_a_coffee(self):
        self.assertTrue(self.yesterday.note(self.shown()))
        self.now[0] += 1800
        self.assertIsNone(self.yesterday.waiting(), "half an hour away is not a night")
        self.now[0] += AWAY
        kept = self.yesterday.waiting()
        self.assertEqual(kept["sentence"], "Herons stood in it.")
        self.assertEqual(kept["within"], 4)

    def test_once_and_remembered_across_a_restart(self):
        self.yesterday.note(self.shown())
        self.now[0] += AWAY + 1
        again = Yesterday(self.yesterday.path, clock=lambda: self.now[0])
        self.assertIsNotNone(again.waiting())
        again.waited()
        self.assertIsNone(again.waiting())
        self.assertIsNone(Yesterday(self.yesterday.path, clock=lambda: self.now[0]).waiting())

    def test_only_files_of_theirs_and_only_while_there(self):
        self.assertFalse(self.yesterday.note({"text": "Untitled", "caret": 2, "path": ""}))
        self.assertFalse(self.yesterday.note(None))
        self.yesterday.note(self.shown())
        self.essay.unlink()
        self.now[0] += AWAY + 1
        self.assertIsNone(self.yesterday.waiting(), "the file has gone")

    def test_writing_again_starts_the_night_over(self):
        self.yesterday.note(self.shown())
        self.now[0] += AWAY + 1
        self.yesterday.note(self.shown(caret=5))
        self.assertIsNone(self.yesterday.waiting())

    def test_the_command_opens_write_at_it(self):
        self.yesterday.note(self.shown())
        command = Yesterday.command(self.yesterday.kept, write="write.py")
        self.assertEqual(command[:5], ["python3", "write.py", str(self.essay), "--caret", str(TEXT.index("Herons") + 4)])
        self.assertEqual(command[5:], ["--sentence", "Herons stood in it.", "--within", "4"])


class Morning(unittest.TestCase):
    def company(self, done, waiting):
        from chard.company import Company
        company = Company.__new__(Company)
        company.kid, company.laid_out = False, False
        company.night = mock.Mock(pending=mock.Mock(return_value=done))
        company.yesterday = mock.Mock(waiting=mock.Mock(return_value=waiting), command=lambda kept: ["true"])
        company.journal = mock.Mock()
        company.fox = mock.Mock()
        company.order = []
        company.morning = lambda d: company.order.append("pages and letter")
        company._wait_for_write = lambda path: company.order.append("waited for write") or True
        return company

    def run_morning(self, company):
        started = []
        with mock.patch("chard.company.subprocess.Popen", side_effect=lambda *a, **k: company.order.append("write")), \
                mock.patch("chard.company.time.sleep"), \
                mock.patch("chard.company.threading.Thread",
                           side_effect=lambda target, args, daemon: started.append((target, args)) or mock.Mock()):
            back = company.back_after_a_while()
            for target, args in started:
                target(*args)
        return back

    def test_write_first_then_the_letter_on_top(self):
        company = self.company({"order": ["a"], "said": "x"}, {"path": "/x/essay.md"})
        self.assertTrue(self.run_morning(company))
        self.assertEqual(company.order, ["write", "waited for write", "pages and letter"])
        company.yesterday.waited.assert_called_once()

    def test_only_their_writing_and_the_fox_stretches(self):
        company = self.company(None, {"path": "/x/essay.md"})
        self.run_morning(company)
        self.assertEqual(company.order, ["write"])
        company.fox.hear.assert_called_with({"type": "yesterday.waiting", "seconds": 0})

    def test_nothing_after_a_short_break(self):
        company = self.company(None, None)
        self.assertFalse(self.run_morning(company))
        self.assertEqual(company.order, [])


class Noted(unittest.TestCase):
    def test_only_when_write_is_in_front(self):
        from chard.daemon import note_where_they_write
        yesterday = mock.Mock(note=mock.Mock(return_value=True))
        writing = mock.Mock(here=lambda pid: pid == 7, read=lambda pid: {"path": "/x"})
        win = lambda pid, focused: mock.Mock(pid=pid, focused=focused)
        self.assertFalse(note_where_they_write(yesterday, [win(7, False), win(8, True)], writing))
        self.assertTrue(note_where_they_write(yesterday, [win(7, True)], writing))
        yesterday.note.assert_called_once_with({"path": "/x"})


if __name__ == "__main__":
    unittest.main()
