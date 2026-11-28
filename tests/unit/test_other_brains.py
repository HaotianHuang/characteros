"""The characters' words from any AI the person chooses (chard/openai_compat.py, brain.new_brain,
chard/connect.py), against a small server here that answers the way OpenAI-style services do."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from chard import brain as brains
from chard import connect
from chard.openai_compat import OpenAICompat


class Service(BaseHTTPRequestHandler):
    """Answers /chat/completions (all at once, or streamed) and /models; remembers what it was asked."""
    asked = []
    reply = '{"say": "There it is.", "do": "point", "where": "the heron"}'
    status = 200
    ending = "stop"

    def log_message(self, *a):
        pass

    def do_GET(self):
        self._send(200, {"data": [{"id": "big-model"}, {"id": "small-model"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Service.asked.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        if Service.status != 200:
            return self._send(Service.status, {"error": {"message": "nope"}})
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for i in range(0, len(Service.reply), 7):
                piece = {"choices": [{"delta": {"content": Service.reply[i:i + 7]}, "finish_reason": None}]}
                self.wfile.write(f"data: {json.dumps(piece)}\n\n".encode())
                self.wfile.flush()
            self.wfile.write(f'data: {json.dumps({"choices": [{"delta": {}, "finish_reason": Service.ending}]})}\n\ndata: [DONE]\n\n'.encode())
            return
        self._send(200, {"choices": [{"message": {"content": Service.reply}, "finish_reason": Service.ending}],
                         "usage": {"prompt_tokens": 120, "completion_tokens": 30, "prompt_tokens_details": {"cached_tokens": 100}}})

    def _send(self, status, data):
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class AnyService(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Service)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Service.asked, Service.status, Service.ending = [], 200, "stop"
        Service.reply = '{"say": "There it is.", "do": "point", "where": "the heron"}'

    def brain(self, **env):
        settings = {"CHARACTEROS_BRAIN": "other", "CHARACTEROS_BRAIN_URL": self.url, "CHARACTEROS_BRAIN_KEY": "k-123",
                    "CHARACTEROS_BRAIN_MODEL": "big-model", "CHARACTEROS_FAST_MODEL": "small-model"}
        settings.update(env)
        with mock.patch.dict(os.environ, {k: v for k, v in settings.items() if v is not None}, clear=False):
            for k, v in settings.items():
                if v is None:
                    os.environ.pop(k, None)
            return brains.new_brain(timeout=10)

    def test_a_considered_answer_comes_back_with_the_standing_instructions_as_the_system_message(self):
        b = self.brain()
        reply = b.think("You are the Fox.", "Take the first step.", {"they_said": "where is the heron?"})
        self.assertEqual(json.loads(reply)["say"], "There it is.")
        asked = Service.asked[-1]
        self.assertEqual(asked["auth"], "Bearer k-123")
        self.assertEqual(asked["body"]["model"], "big-model")
        self.assertEqual(asked["body"]["messages"][0], {"role": "system", "content": "You are the Fox."})
        self.assertIn("where is the heron?", asked["body"]["messages"][1]["content"])
        self.assertNotIn("cache_control", json.dumps(asked["body"]), "only Anthropic's service keeps instructions")
        self.assertEqual((b.last_usage.input_tokens, b.last_usage.cache_read_input_tokens, b.last_usage.output_tokens), (20, 100, 30))

    def test_a_picture_goes_as_a_data_address_beside_the_words(self):
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
        self.brain().think("Fox.", "What is on the screen?", {}, image=png)
        parts = Service.asked[-1]["body"]["messages"][1]["content"]
        self.assertEqual(parts[0]["type"], "image_url")
        self.assertTrue(parts[0]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertEqual(parts[-1]["type"], "text")

    def test_streamed_its_say_is_heard_before_the_rest_has_come(self):
        heard = []
        reply = self.brain().think("Fox.", "Take the first step.", {}, on_say=lambda say, do: heard.append((say, do)))
        self.assertEqual(heard, [("There it is.", "point")])
        self.assertIn('"where": "the heron"', reply)
        self.assertTrue(Service.asked[-1]["body"]["stream"])

    def test_the_quick_first_word_comes_from_the_small_model(self):
        Service.reply = '{"say": "Ha, the patient one.", "settled": true}'
        first = []
        self.brain().quick("Fox.", "Their words have just arrived.", {}, on_say=first.append)
        self.assertEqual(first, ["Ha, the patient one."])
        self.assertEqual(Service.asked[-1]["body"]["model"], "small-model")

    def test_without_a_fast_model_there_is_no_quick_word_only_the_considered_one(self):
        b = self.brain(CHARACTEROS_FAST_MODEL="off")
        self.assertIsNone(b.quick("Fox.", "Hello.", {}))
        self.assertEqual(Service.asked, [])

    def test_a_spoken_line_and_its_notes_are_read_the_same_as_from_claude(self):
        Service.reply = "Formula 1 again? Fair enough.\nnote: follows Formula 1"
        said, notes = self.brain().remark("A fox.", "Say something.", {}, learn=True)
        self.assertEqual((said, notes), ("Formula 1 again? Fair enough.", ["follows Formula 1"]))

    def test_a_refusal_is_no_answer(self):
        Service.ending = "content_filter"
        self.assertIsNone(self.brain().think("Fox.", "Hm.", {}))

    def test_a_wrong_key_is_no_answer_and_marks_the_brain_off_for_the_settings_card(self):
        Service.status = 401
        b = self.brain()
        self.assertIsNone(b.think("Fox.", "Hello.", {}))
        self.assertEqual(b.disabled, "AuthenticationError")

    def test_getting_ready_asks_nothing_of_a_service_that_keeps_nothing(self):
        self.assertTrue(self.brain().warm("Fox."))
        self.assertEqual(Service.asked, [])

    def test_a_choice_without_a_model_is_off_and_says_why(self):
        b = self.brain(CHARACTEROS_BRAIN_MODEL=None)
        self.assertIn("no model chosen", b.disabled)
        self.assertIsNone(b.think("Fox.", "Hello.", {}))
        self.assertEqual(Service.asked, [])

    def test_its_models_are_listed_for_choosing(self):
        self.assertEqual(OpenAICompat(self.url, "k").models(), ["big-model", "small-model"])

    def test_openai_itself_is_asked_with_its_own_name_for_the_allowance(self):
        b = self.brain(CHARACTEROS_BRAIN="openai", CHARACTEROS_BRAIN_URL=self.url)
        b.think("Fox.", "Hello.", {})
        self.assertIn("max_completion_tokens", Service.asked[-1]["body"])
        self.assertNotIn("max_tokens", Service.asked[-1]["body"])


class Choosing(unittest.TestCase):
    def test_with_nothing_chosen_it_is_claude_as_before(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            for k in ("CHARACTEROS_BRAIN", "CHARACTEROS_BRAIN_MODEL"):
                os.environ.pop(k, None)
            self.assertEqual(brains.provider(), "anthropic")
            self.assertEqual(brains.new_brain(model="claude-x").model, "claude-x")

    def test_configured_for_the_settings_card(self):
        with mock.patch.dict(os.environ, {"CHARACTEROS_BRAIN": "ollama", "CHARACTEROS_BRAIN_MODEL": "llama"}, clear=False):
            self.assertTrue(brains.configured(), "Ollama needs no key")
        with mock.patch.dict(os.environ, {"CHARACTEROS_BRAIN": "gemini", "CHARACTEROS_BRAIN_MODEL": "g", "CHARACTEROS_BRAIN_KEY": ""},
                             clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            self.assertFalse(brains.configured(), "Gemini does")

    def test_setting_up_typesafe_first_then_a_service_and_its_models_saves_only_those_lines(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "characteros" / "env"
            path.parent.mkdir()
            path.write_text("ANTHROPIC_API_KEY=old\nOTHER=kept\n")
            answers = iter(["3", "2", ""])   # Gemini; its second model for the words; no fast one
            secrets = iter(["ts-key", "g-key"])
            saved = connect.read_env(path)
            changes = connect.connect_typesafe(saved, secret=lambda _p: next(secrets), say=lambda *_: None)
            changes.update(connect.connect_words(saved, ask=lambda _p: next(answers), secret=lambda _p: next(secrets),
                                                 say=lambda *_: None, models=lambda url, key: ["g-big", "g-small"]))
            connect.save_env(path, changes)
            env = connect.read_env(path)
            self.assertEqual(env["TYPESAFE_API_KEY"], "ts-key")
            self.assertEqual((env["CHARACTEROS_BRAIN"], env["CHARACTEROS_BRAIN_KEY"]), ("gemini", "g-key"))
            self.assertEqual((env["CHARACTEROS_BRAIN_MODEL"], env["CHARACTEROS_FAST_MODEL"]), ("g-small", "off"))
            self.assertEqual((env["ANTHROPIC_API_KEY"], env["OTHER"]), ("old", "kept"), "other keys are kept")
            self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")

    def test_a_long_list_is_narrowed_by_a_few_letters(self):
        names = [f"model-{n}" for n in range(50)] + ["llama-3"]
        answers = iter(["lla", "1"])
        self.assertEqual(connect.choose(names, ask=lambda _p: next(answers), say=lambda *_: None), "llama-3")
