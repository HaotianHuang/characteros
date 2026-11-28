"""The Fox's System One (chard/jev.py): typed answers read safely, failures never read as 'no',
and a record of what reached the Fox."""
import json
import os
import tempfile
import unittest

from chard.jev import Answers, Jev, Scripted, image_asset

RAW = {"model": "jev-1.14.0", "answers": {
    "on_goal": {"type": "noul", "noul": 0.91},
    "kind": {"type": "choice", "choice": "reading", "confidence": 0.8, "probabilities": {"reading": 0.9, "writing": 0.1}},
    "interest": {"type": "score", "score": 1.4, "confidence": 0.5},
    "title": {"type": "box", "box": {"top": 0.2, "bottom": 0.3, "left": 0.1, "right": 0.5}, "confidence": 0.9}}}


class AnswersTest(unittest.TestCase):
    def test_reads_each_type(self):
        a = Answers(RAW, 210)
        self.assertEqual(a.yes("on_goal"), 0.91)
        self.assertEqual(a.choice("kind"), ("reading", 0.9))
        self.assertEqual(a.score("interest"), 1.4)
        self.assertEqual(a.box("title")["left"], 0.1)
        self.assertEqual(a.model, "jev-1.14.0")

    def test_missing_answers_give_defaults_not_errors(self):
        a = Answers({"answers": {}})
        self.assertIsNone(a.yes("on_goal"))
        self.assertEqual(a.yes("on_goal", 0.0), 0.0)
        self.assertEqual(a.choice("kind", "none"), ("none", 0.0))
        self.assertIsNone(a.box("title"))

    def test_summary_is_short(self):
        s = Answers(RAW).summary()
        self.assertEqual(s["on_goal"], 0.91)
        self.assertEqual(s["kind"], ["reading", 0.9])
        json.dumps(s)


class JevTest(unittest.TestCase):
    def test_without_a_key_it_is_off_and_asks_nothing(self):
        j = Jev(key="")
        self.assertFalse(j.on)
        self.assertIsNone(j.ask({"x": 1}, {"q": {"type": "noul", "instructions": "Is it?"}}))

    def test_image_reference_and_format(self):
        ref, asset = image_asset(b"\x89PNG\r\n\x1a\n...")
        self.assertTrue(ref.startswith("img-"))
        self.assertEqual(asset["format"], "png")
        self.assertEqual(image_asset(b"\xff\xd8\xff...")[1]["format"], "jpg")


class ScriptedTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".json")
        os.close(fd)

    def tearDown(self):
        os.unlink(self.path)

    def write(self, script):
        with open(self.path, "w") as f:
            json.dump(script, f)

    def test_matching_entry_answers_and_the_rest_are_unsure(self):
        self.write([{"when": "Netflix", "answers": {"off_goal": {"type": "noul", "noul": 0.9}}}])
        j = Scripted(self.path)
        seen = []
        j.listeners.append(lambda purpose, state, answers: seen.append((purpose, answers.yes("off_goal"))))
        a = j.ask({"title": "Netflix"}, {"off_goal": {"type": "noul", "instructions": "?"},
                                          "kind": {"type": "choice", "instructions": "?", "criteria": {"a": "", "b": ""}}},
                  purpose="new page")
        self.assertEqual(a.yes("off_goal"), 0.9)
        self.assertEqual(a.choice("kind")[1], 0.5)
        self.assertEqual(seen, [("new page", 0.9)])
        self.assertEqual(j.recent[-1]["for"], "new page")

    def test_a_scripted_failure_is_none(self):
        self.write([{"when": "", "fail": True}])
        self.assertIsNone(Scripted(self.path).ask("x", {"q": {"type": "noul", "instructions": "?"}}))


if __name__ == "__main__":
    unittest.main()
