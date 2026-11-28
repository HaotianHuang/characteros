"""The Fox's context for another AI (mac/context-mcp.py, a local MCP server) and what it answers
(chard/context.answer)."""
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

from chard.context import answer
from chard.library import Library
from chard.rewind import Rewind

spec = importlib.util.spec_from_file_location("context_mcp", Path(__file__).resolve().parents[2] / "mac" / "context-mcp.py")
mcp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mcp)


def talk(*messages, ask=lambda tool, args: (f"{tool} {json.dumps(args, sort_keys=True)}", False)):
    out = io.StringIO()
    mcp.main(io.StringIO("".join(json.dumps(m) + "\n" for m in messages) + "not json\n"), out, ask)
    return [json.loads(line) for line in out.getvalue().splitlines()]


class TheServer(unittest.TestCase):
    def test_it_speaks_mcp_over_stdio(self):
        replies = talk({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                       {"jsonrpc": "2.0", "method": "notifications/initialized"},
                       {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                       {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "fox_search", "arguments": {"query": "dadbot"}}},
                       {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "rm_rf", "arguments": {}}},
                       {"jsonrpc": "2.0", "id": 5, "method": "resources/list"})
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4, 5, None], "a notification has no answer")
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual({t["name"] for t in replies[1]["result"]["tools"]}, {"fox_context", "fox_moment", "fox_search", "fox_model", "fox_now"})
        self.assertEqual(replies[2]["result"]["content"][0]["text"], 'fox_search {"query": "dadbot"}')
        self.assertIn("error", replies[3])
        self.assertIn("error", replies[4])
        self.assertEqual(replies[5]["error"]["code"], -32700)


class ItsAnswers(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp())
        Library(self.state / "library.db").file_away("held", "Home / X", "https://x.com/bosefina/status/1",
                                                     "Bo Ren: interviewing my dad every week to build an AI dadbot (on Home / X, x.com: stayed on it 24 seconds)")
        (self.state / "model-of-you.json").write_text(json.dumps({"lines": [
            {"id": "a", "about": "interests", "text": "You're drawn to AI that keeps people's memories.", "yours": False},
            {"id": "b", "about": "how_you_think", "text": "I think best walking.", "yours": True}]}))

    def test_search_model_now_and_a_moment(self):
        found = answer("fox_search", {"query": "dadbot"}, self.state)
        self.assertIn("Home / X (held them,", found)
        self.assertIn("<https://x.com/bosefina/status/1>", found)
        self.assertEqual(answer("fox_search", {"query": "zebra"}, self.state), "Nothing in the library bears on that.")
        model = answer("fox_model", {}, self.state)
        self.assertIn("- What you're into: You're drawn to AI that keeps people's memories.", model)
        self.assertIn("I think best walking. (written by them)", model)
        self.assertEqual(answer("fox_now", {}, self.state), "Nothing from the browser just now.")
        Rewind(self.state / "rewind.jsonl").record({"page": {"title": "Home / X", "url": "https://x.com/home"},
                                                    "on_their_screen_now": ["Bo Ren: my dad"]})
        now = answer("fox_now", {}, self.state)
        self.assertIn("**Home / X**", now)
        self.assertNotIn("ten minutes before", now)
        self.assertIn("What was in front of you at", answer("fox_moment", {"at": "1m ago"}, self.state))
        self.assertIn("Not a time I know", answer("fox_moment", {"at": "teatime"}, self.state))
        self.assertTrue(answer("fox_context", {"span": "hour"}, self.state).startswith("# What the Fox took in: the past hour"))
        self.assertEqual(answer("nope", {}, self.state), "No such thing: nope")


if __name__ == "__main__":
    unittest.main()
