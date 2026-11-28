"""Read ahead (chard/ahead.py): the article a post that held them links to, read quietly and kept as
the Fox's, never theirs; nothing private, nothing of theirs sent, a few an hour."""
import tempfile
import types
import unittest
from pathlib import Path

from chard.ahead import AN_HOUR, ReadAhead, readable, worth_it
from chard.daemon import relay_signals
from chard.journal import Journal
from chard.library import Library
from chard.sense import Sense

ARTICLE = ("<html><head><title>The dadbot, a year on - The Atlantic</title><script>var x = 'not words';</script></head><body>"
           "<svg><title>double quotation mark</title></svg><nav><a>Home</a><p>Subscribe to our newsletter for more stories like this one every week</p></nav>"
           "<h1>The dadbot, a year on</h1>"
           + "".join(f"<p>Paragraph {n}: he recorded his father every Sunday, and the voice that came back was almost his.</p>" for n in range(8))
           + "<footer><p>Copyright and all the small print that nobody reads at the foot of a page</p></footer></body></html>")


class Reading(unittest.TestCase):
    def test_the_words_of_an_article_not_its_menus(self):
        title, text = readable(ARTICLE)
        self.assertEqual(title, "The dadbot, a year on - The Atlantic")
        self.assertTrue(text.startswith("The dadbot, a year on\nParagraph 0"))
        self.assertNotIn("newsletter", text)
        self.assertNotIn("small print", text)
        self.assertNotIn("not words", text)

    def test_only_a_public_article(self):
        self.assertEqual(worth_it("theatlantic.com/technology/dadbot"), "https://theatlantic.com/technology/dadbot")
        self.assertEqual(worth_it("t.co/AbC123"), "https://t.co/AbC123")
        for no in ("x.com/someone/status/1", "youtube.com/watch", "mail.google.com/mail/u/0", "pbs.twimg.com/media/a.jpg",
                   "example.org/paper.pdf", "localhost/x", "ftp://example.org/a", ""):
            self.assertEqual(worth_it(no), "", no)


class Ahead(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.library = Library(self.dir / "library.db")
        self.journal = Journal(self.dir / "journal.jsonl")
        self.got = []

        def get(url, timeout=15.0):
            self.got.append(url)
            if url.startswith("https://t.co/"):
                return url, '<meta http-equiv="refresh" content="0;URL=https://www.theatlantic.com/technology/dadbot/">'
            if "signin" in url:
                return url, "<html><title>Sign in</title><p>Please sign in to continue reading this page.</p></html>"
            return url, ARTICLE
        self.ahead = ReadAhead(self.library, self.journal, get=get)

    def test_a_short_link_is_followed_and_the_article_kept_as_the_fox_s(self):
        self.assertTrue(self.ahead.read("https://t.co/AbC123", "Ada Writer: my dad"))
        self.assertEqual(self.got, ["https://t.co/AbC123", "https://www.theatlantic.com/technology/dadbot/"])
        hit = self.library.search("recorded his father every Sunday")[0]
        self.assertEqual((hit["kind"], hit["source"]), ("ahead", "https://www.theatlantic.com/technology/dadbot/"))
        row = [r for r in self.journal.read() if r["action"] == "read_ahead"][0]
        self.assertEqual(row["args"]["because"], "Ada Writer: my dad")

    def test_a_page_with_hardly_any_words_is_not_kept(self):
        self.assertFalse(self.ahead.read("https://example.org/signin"))
        self.assertEqual(self.library.count(), 0)

    def test_a_few_an_hour_and_each_once(self):
        took = [self.ahead.later(f"example.org/a{n}") for n in range(AN_HOUR + 5)]
        self.assertLessEqual(took.count(True), AN_HOUR)
        self.assertFalse(self.ahead.later("example.org/a0"), "the same one again: not again")
        self.assertFalse(self.ahead.later("x.com/a/status/1"))


class FromThePost(unittest.TestCase):
    def test_the_post_s_link_out_comes_with_what_held_them_and_is_read_ahead_unless_it_is_the_fox_s(self):
        clock = [1000.0]
        sense = Sense(clock=lambda: clock[0], private=lambda host: host.startswith("mail."))
        item = {"id": "p", "kind": "post", "text": "Ada Writer: what my dadbot taught me (theatlantic.com)", "screen": 0.5, "top": 0.2,
                "link": "x.com/bosefina/status/1", "out": "t.co/AbC123"}
        for _ in range(9):
            sense.ingest([{"kind": "view", "tab": 1, "active": True, "url": "https://x.com/home", "title": "Home / X", "t": clock[0] * 1000,
                           "why": "still", "moved": 0, "screen": 800, "focused": True, "items": [item]}])
            clock[0] += 3
        events = sense.signals()
        self.assertEqual(events[0]["out"], "t.co/AbC123")
        asked = []
        ahead = types.SimpleNamespace(later=lambda link, because: asked.append(link))
        relay_signals(types.SimpleNamespace(signals=lambda: events + [dict(events[0], out="example.org/b", fox=True)]),
                      lambda e: None, Library(), ahead=ahead)
        self.assertEqual(asked, ["t.co/AbC123"], "the Fox's own browsing reads nothing ahead")

    def test_a_link_out_to_a_private_site_is_not_even_kept(self):
        clock = [1000.0]
        sense = Sense(clock=lambda: clock[0], private=lambda host: host.startswith("mail."))
        item = {"id": "p", "kind": "post", "text": "see my inbox lol, a long enough post", "screen": 0.5, "top": 0.2, "out": "mail.example.com/x"}
        for _ in range(9):
            sense.ingest([{"kind": "view", "tab": 1, "active": True, "url": "https://x.com/home", "title": "Home / X", "t": clock[0] * 1000,
                           "why": "still", "moved": 0, "screen": 800, "focused": True, "items": [item]}])
            clock[0] += 3
        self.assertNotIn("out", sense.signals()[0])


if __name__ == "__main__":
    unittest.main()
