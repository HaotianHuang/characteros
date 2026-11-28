"""The night's digestion (chard/digest.py): the day thought over with the AI, once; claims, people,
ideas and what went against before kept; the model of them updated, never a line of theirs."""
import json
import tempfile
import time
import unittest
from pathlib import Path

from chard.context import export
from chard.digest import Digestion, Model, day_of, parsed
from chard.journal import Journal
from chard.library import Library
from chard.remembered import Remembered

NOW = time.mktime((2026, 11, 26, 4, 30, 0, 0, 0, -1))      # half past four in the morning, Thursday
YESTERDAY = "2026-11-25"

REPLY = json.dumps({
    "morning": "Yesterday was about AI and memory: a dadbot, and how the frontier labs name their models.",
    "claims": [{"claim": "Gmail launched on April Fools' Day 2004.", "from": "signüll on X"}],
    "people": [{"name": "Bo Ren", "who": "a writer on X", "why": "building an AI dadbot from weekly interviews with her dad"}],
    "ideas": ["That a companion should remember what you read, not what you clicked."],
    "against_before": [{"before": "You thought AI memory was a gimmick", "now": "You stayed on the dadbot post for a long while",
                        "about": "AI memory"}],
    "model": [{"id": None, "about": "interests", "text": "You're drawn to AI that keeps people's memories.", "drop": False},
              {"id": "old1", "about": "working_on", "text": "You're building CharacterOS's sense of context.", "drop": False},
              {"id": "mine", "about": "how_you_think", "text": "Overwritten!", "drop": False},
              {"id": "stale", "drop": True}],
    "quiz": [{"q": "that post about someone and their dad", "a": "Bo Ren's dadbot", "key": ["Bo Ren", "dadbot"]},
             {"q": "what was the gmail fact", "a": "It launched on April Fools' Day", "key": ["April Fools"]},
             {"q": "what do I spend my evenings on", "a": "X", "key": ["evenings"]},
             {"q": "no key", "a": "x", "key": []}],
    "tomorrow": [{"guess": "More AI memory reading", "key": ["dadbot"]}, {"guess": "Back to the matrix article", "key": ["matrix"]}]})


class FakeBrain:
    def __init__(self, reply=REPLY):
        self.reply, self.asked = reply, []

    def think(self, system, instruction, observed, **kw):
        self.asked.append((system, instruction, observed))
        return self.reply


class TheModel(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "model-of-you.json"
        self.model = Model(self.path, clock=lambda: NOW)
        self.model.lines = [{"id": "old1", "about": "working_on", "text": "You're writing an OS.", "yours": False, "since": 1},
                            {"id": "mine", "about": "how_you_think", "text": "I think best walking.", "yours": True, "since": 1},
                            {"id": "stale", "about": "interests", "text": "You're into crypto.", "yours": False, "since": 1}]

    def test_the_night_changes_its_own_lines_and_never_theirs(self):
        changed = self.model.take(json.loads(REPLY)["model"], YESTERDAY)
        texts = [ln["text"] for ln in self.model.lines]
        self.assertIn("I think best walking.", texts, "theirs is never changed")
        self.assertNotIn("Overwritten!", texts)
        self.assertNotIn("You're into crypto.", texts, "dropped")
        self.assertIn("You're building CharacterOS's sense of context.", texts)
        self.assertIn("You're drawn to AI that keeps people's memories.", texts)
        self.assertEqual(len(changed), 3)
        self.model.take([{"id": None, "about": "interests", "text": "you're drawn to AI that keeps people's memories."}], YESTERDAY)
        self.assertEqual(len(self.model.lines), 3, "the same line twice is one line")

    def test_a_line_they_change_or_write_is_theirs_and_empty_takes_it_away(self):
        self.model.write("old1", "I'm writing an OS for grown-ups.")
        self.assertTrue(self.model.line("old1")["yours"])
        new = self.model.write("", "I read on the train.", "how_you_think")
        self.assertTrue(new["yours"])
        self.model.write("stale", "")
        self.assertIsNone(self.model.line("stale"))
        again = Model(self.path)
        self.assertEqual([ln["text"] for ln in again.lines], ["I'm writing an OS for grown-ups.", "I think best walking.", "I read on the train."])

    def test_it_has_it_in_mind_in_short(self):
        brief = self.model.brief()
        self.assertEqual(brief[0], "What you're working on: You're writing an OS.")
        self.assertTrue(any(b.startswith("How you think and work: I think best walking.") for b in brief))
        self.assertLessEqual(sum(len(b) for b in self.model.brief(most=60)), 60)


class TheNight(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        self.clock = [NOW]
        self.model = Model(self.state / "model-of-you.json", clock=lambda: self.clock[0])
        self.night = Digestion(self.model, self.state, clock=lambda: self.clock[0])
        rows = [{"ts": NOW - 8 * 3600, "character": "fox", "action": "took_in",
                 "args": {"page": "Home / X", "host": "x.com", "held_them": "Bo Ren: interviewing my dad to build a dadbot",
                          "made_of_it": "that's hard"}}]
        (self.state / "journal.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        Library(self.state / "library.db", clock=lambda: NOW - 8 * 3600).file_away(
            "held", "Home / X", "https://x.com/bosefina/status/1", "Bo Ren: interviewing my dad every week to build an AI dadbot "
            "(on Home / X, x.com: stayed on it 24 seconds)")

    def test_which_day_and_when(self):
        self.assertEqual(day_of(NOW), "2026-11-26", "at half past four the 26th has begun")
        self.assertEqual(day_of(NOW - 3600), YESTERDAY, "at half past three it is still the 25th")
        self.assertEqual(self.night.due(away=True), YESTERDAY)
        self.assertIsNone(self.night.due(away=False), "early, and they are at the computer: it waits")
        self.clock[0] = NOW + 3 * 3600
        self.assertEqual(self.night.due(away=False), YESTERDAY, "the computer slept through the night: the morning after will do")

    def test_the_day_is_thought_over_once_and_kept(self):
        brain, journal = FakeBrain(), Journal(self.state / "journal-out.jsonl")
        found = self.night.digest(brain, YESTERDAY, journal)
        system, instruction, sent = brain.asked[0]
        self.assertIn("never change or drop those", system)
        self.assertIn("Bo Ren", sent["day"], "the day, as the shorter export has it")
        self.assertNotIn("What it had in front of it each time", sent["day"])
        self.assertEqual(found["people"][0]["name"], "Bo Ren")
        self.assertTrue((self.state / "digests" / f"{YESTERDAY}.json").exists())
        self.assertIn("You're drawn to AI that keeps people's memories.", [ln["text"] for ln in self.model.lines])
        self.assertIsNone(self.night.due(away=True), "once a night")
        recorded = [json.loads(line) for line in (self.state / "journal-out.jsonl").read_text().splitlines()]
        self.assertEqual(recorded[-1]["action"], "digested")
        self.assertGreater(recorded[-1]["args"]["sent_to_cloud"]["letters"], 100)
        self.assertEqual(self.night.nights()[0]["day"], YESTERDAY)
        text = export("week", self.state, now=NOW + 60)
        self.assertIn("## Its model of you", text)
        self.assertIn("- **What you're into**: You're drawn to AI that keeps people's memories.", text)
        self.assertIn("Worth keeping: “Gmail launched on April Fools' Day 2004.” (signüll on X)", text)
        self.assertIn("- Bo Ren: a writer on X;", text)

    def test_the_morning_after_it_answers_its_own_quiz_from_what_it_keeps_and_the_next_night_scores_its_guesses(self):
        found = self.night.digest(FakeBrain(), YESTERDAY)
        quiz = {q["q"]: q for q in found["quiz"]}
        self.assertEqual(len(quiz), 3, "a question with no key words cannot be scored: left out")
        self.assertEqual(quiz["that post about someone and their dad"]["found_in"], "library")
        self.assertFalse(quiz["what was the gmail fact"]["passed"], "only in the day, never kept: it would not know")
        self.assertFalse(quiz["what do I spend my evenings on"]["passed"])
        self.assertEqual(found["score"], 0.33)
        self.assertNotIn("came_true", found["tomorrow"][0], "not known until tomorrow night")
        # The next night: the 26th, when they read about the dadbot again but not the matrix article.
        self.clock[0] = NOW + 86400
        with open(self.state / "journal.jsonl", "a") as f:
            f.write(json.dumps({"ts": NOW + 10 * 3600, "character": "fox", "action": "took_in",
                                "args": {"page": "The dadbot, a year on", "host": "example.org", "made_of_it": "reading"}}) + "\n")
        self.night.digest(FakeBrain(REPLY.replace("Bo Ren", "Bo")), "2026-11-26")
        before = self.night.night_before("2026-11-26")
        self.assertEqual([t["came_true"] for t in before["tomorrow"]], [True, False])
        self.assertEqual(before["foresight"], 0.5)
        text = export("week", self.state, now=NOW + 86400 + 60)
        self.assertIn("✓ “that post about someone and their dad” (needs: Bo Ren, dadbot; found in its library)", text)
        self.assertIn("What it guessed of the next day: 50% came true", text)
        self.assertIn("Its quiz score night by night: 33%", text)
        kept = Remembered([("fox", "The Fox")])
        kept.digestion = self.night
        meta = next(s for s in kept.sections() if s["key"] == "nights")["items"][1]["meta"]
        self.assertIn("knew 33% of its quiz the morning after", meta)
        self.assertIn("foresaw 1 of 2 of the next day", meta)

    def test_an_empty_day_asks_nothing_and_no_answer_is_tried_again(self):
        empty = Digestion(Model(Path(tempfile.mkdtemp()) / "m.json", clock=lambda: NOW), Path(tempfile.mkdtemp()), clock=lambda: NOW)
        brain = FakeBrain()
        self.assertIsNone(empty.digest(brain, YESTERDAY))
        self.assertEqual(brain.asked, [])
        self.assertIsNone(empty.due(away=True))
        self.assertIsNone(self.night.digest(FakeBrain("I can't help with that."), YESTERDAY))
        self.assertEqual(self.night.due(away=True), YESTERDAY, "tried again")

    def test_the_answer_is_read_through_its_wrapping(self):
        self.assertEqual(parsed("```json\n" + REPLY + "\n```")["people"][0]["name"], "Bo Ren")
        self.assertIsNone(parsed("no"))
        self.assertEqual(parsed('{"claims": "not a list"}')["claims"], [])

    def test_on_the_memory_page_to_read_change_and_take_back(self):
        self.night.digest(FakeBrain(), YESTERDAY)
        kept = Remembered([("fox", "The Fox")])
        kept.digestion = self.night
        model = next(s for s in kept.sections() if s["key"] == "model")
        self.assertTrue(model["editable"])
        line = model["items"][0]
        self.assertTrue(kept.edit("model", line["id"], "Mine now."))
        self.assertIn("yours", next(s for s in kept.sections() if s["key"] == "model")["items"][0]["meta"])
        self.assertTrue(kept.edit("model", "", "I read on the train."))
        page = kept.page("t")
        self.assertIn("Add a line of your own", page)
        self.assertIn('class="edit"', page)
        nights = next(s for s in kept.sections() if s["key"] == "nights")
        self.assertEqual(nights["items"][0]["id"], YESTERDAY)
        self.assertTrue(kept.remove("nights", YESTERDAY))
        self.assertFalse(kept.remove("nights", "../journal"))
        self.assertGreater(kept.clear("model"), 0)
        self.assertEqual(self.model.lines, [])


if __name__ == "__main__":
    unittest.main()
