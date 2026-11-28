"""The browser sense: what is on their screen and what held them, from the words the pages report
(chard/sense.py), without a picture of the screen."""
import json
import unittest

from chard.sense import Frames, Sense

FEED = "https://x.com/home"


class Clock:
    def __init__(self, at=1_000_000.0):
        self.at = at

    def __call__(self):
        return self.at


def view(at, items, url=FEED, tab=1, moved=0, why="still", focused=True, screen=900):
    return {"kind": "view", "tab": tab, "active": True, "url": url, "title": "Home / X", "t": at * 1000, "why": why,
            "items": items, "moved": moved, "screen": screen, "focused": focused}


def post(pid, text, screen=0.5, media=False):
    return {"id": pid, "kind": "post", "tag": "article", "text": text, "screen": screen, "top": 0.1, "media": media}


def media(at, action, mid="video-1", url=FEED, **kw):
    return dict({"kind": "media", "tab": 1, "url": url, "title": "Home / X", "t": at * 1000, "action": action, "media": mid,
                 "of": "video", "duration": 14, "what": "a heron catching a fish"}, **kw)


class Following(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.sense = Sense(clock=self.clock, private=lambda host: host.endswith("bank.example"))

    def look(self, seconds, items, step=3.0, **kw):
        """They look at the same things for `seconds`, the page reporting every `step`."""
        at = self.clock.at
        end = at + seconds
        while at <= end:
            self.sense.ingest([view(at, items, **kw)])
            at += step
        self.clock.at = at

    def test_what_held_them_is_what_was_on_their_screen_longest(self):
        self.look(30, [post("a", "The heron waits an hour for one fish."), post("b", "Ad: buy shoes", screen=0.1)])
        known = self.sense.context()
        self.assertEqual(known["on_their_screen_now"][0], "The heron waits an hour for one fish.")
        held = known["what_held_them_here"]
        self.assertEqual(held[0]["what"], "The heron waits an hour for one fish.")
        self.assertGreater(held[0]["seconds"], held[-1]["seconds"])     # (a sliver at the edge counts for less)
        signals = self.sense.signals()
        self.assertEqual([s["type"] for s in signals], ["item.lingered"])   # (once, for the one that held them)
        self.assertEqual(signals[0]["host"], "x.com")
        self.assertEqual(signals[0]["top"], 0.1)                        # (where it is on their screen)
        self.assertEqual(self.sense.signals(), [])                      # (each signal is handed on once)
        self.assertEqual(self.sense.frame_due(), (1, "lingered"))       # (and a small picture of it is worth having)

    def test_what_held_them_keeps_the_whole_post_and_its_own_address_and_never_an_ad(self):
        long = "weird fun facts: " + "- the iphone had no copy and paste for two years. " * 30
        held = dict(post("a", long[:1200]), link="x.com/signulll/status/1")
        self.look(30, [held])
        signal = self.sense.signals()[0]
        self.assertEqual(len(signal["what"]), 1000, "the post itself, not its first lines")
        self.assertEqual(signal["link"], "x.com/signulll/status/1")
        self.assertFalse(signal["fox"])
        self.clock.at += 120
        self.look(30, [post("b", "etoro @etoro Get up to US$1,000 in a stock reward. T&Cs apply. Ad from etoro.com 4 150K")])
        self.assertEqual(self.sense.signals(), [], "an advertisement never held them")

    def test_pages_the_fox_opened_while_it_worked_are_its_own_until_they_touch_them(self):
        working = [True]
        self.sense.fox_at_work = lambda: working[0]
        search = "https://x.com/search?q=from%3Asignulll%20weird%20fun%20facts"
        self.sense.ingest([view(self.clock.at, [], url=search)])
        self.look(30, [post("a", "signüll weird fun facts that i think ppl do not appreciate")], url=search)
        found = self.sense.signals()
        self.assertEqual({s["type"] for s in found}, {"page.searched", "item.lingered"})
        self.assertTrue(all(s["fox"] for s in found), "its search, and what was on screen while it looked: its doing")
        self.assertTrue(self.sense.its(1))
        working[0] = False                       # (it has finished; the page is still in front of them)
        self.clock.at += 120
        self.look(30, [post("b", "J.D. Banker I play this video for my kids once a week")], url=search)
        self.assertTrue(all(s["fox"] for s in self.sense.signals()), "not touched by them yet: still its page")
        self.sense.ingest([view(self.clock.at, [], url=search, moved=400, why="settled")])   # they scroll it themselves
        self.assertFalse(self.sense.its(1))
        self.clock.at += 120
        self.look(30, [post("c", "Coinvo Meghan Markle's father has been indicted")], url=search)
        self.assertEqual([s["fox"] for s in self.sense.signals()], [False], "theirs from then on")
        self.sense.ingest([view(self.clock.at, [], url="https://x.com/home")])   # (a page they went to: theirs)
        self.assertFalse(self.sense.its(1))

    def test_a_browser_that_never_says_it_has_the_keyboard_has_it_from_the_compositor(self):
        # (Chromium under sway: its pages never have document focus, whatever is clicked)
        self.look(30, [post("a", "The heron waits an hour for one fish.")], focused=False)
        self.assertEqual(self.sense.signals(), [])           # (unknown: not counted, as before)
        self.sense.browser_focused = True
        self.look(30, [post("b", "A kingfisher, mid-dive.")], focused=False)
        self.assertEqual([s["what"] for s in self.sense.signals()], ["A kingfisher, mid-dive."])
        self.sense.browser_focused = False                    # (another program has it now)
        self.clock.at += 120
        self.look(30, [post("c", "An egret on one leg.")], focused=False)
        self.assertEqual(self.sense.signals(), [])

    def test_where_on_their_screen_they_are_reading(self):
        self.assertIsNone(self.sense.looking_at())
        self.look(4, [post("a", "Ad: buy shoes", screen=0.1), dict(post("b", "The heron waits an hour for one fish."), top=0.4)])
        self.assertAlmostEqual(self.sense.looking_at(), 0.4 + 0.3 / 2)   # (a tall post: its upper part)

    def test_a_selection_of_a_few_words_is_a_signal_once(self):
        sel = lambda text, top=0.4: {"kind": "select", "tab": 1, "url": FEED, "title": "Home / X", "t": self.clock.at * 1000,  # noqa: E731
                                     "text": text, "top": top}
        self.sense.ingest([sel("ok"), sel("The heron waits"), sel("The heron waits")])
        signals = self.sense.signals()
        self.assertEqual([(s["type"], s["what"], s["top"]) for s in signals], [("page.selected", "The heron waits", 0.4)])
        self.assertEqual(self.sense.selected, "The heron waits")

    def test_switched_back_to_the_time_behind_another_tab_is_not_counted(self):
        self.look(6, [post("a", "The heron waits an hour for one fish.")])
        before = self.sense.context()["what_held_them_here"][0]["seconds"]
        self.clock.at += 4   # (behind another tab a while, then shown again: its screen is said at once)
        self.sense.ingest([view(self.clock.at, [post("a", "The heron waits an hour for one fish.")], why="shown")])
        self.assertEqual(self.sense.context()["what_held_them_here"][0]["seconds"], before)

    def test_a_screen_left_untouched_for_minutes_is_not_counted_as_read(self):
        self.look(6, [post("a", "The heron waits an hour for one fish.")])
        before = self.sense.context()["what_held_them_here"][0]["seconds"]
        for _ in range(20):   # (they went to make tea: the page still says what is on its screen)
            self.clock.at += 4
            self.sense.ingest([dict(view(self.clock.at, [post("a", "The heron waits an hour for one fish.")]), idle=200)])
        self.assertEqual(self.sense.context()["what_held_them_here"][0]["seconds"], before)
        self.sense.ingest([media(self.clock.at, "play", what="a heron at dawn")])   # (but a video playing is being watched)
        self.clock.at += 4
        self.sense.ingest([dict(view(self.clock.at, [post("a", "The heron waits an hour for one fish.")]), idle=200)])
        self.assertGreater(self.sense.context()["what_held_them_here"][0]["seconds"], before)

    def test_the_link_their_pointer_rests_on_and_where_it_goes(self):
        here = dict(view(self.clock.at, [post("a", "Read this: why herons wait.")]),
                    pointer={"id": "a", "text": "Read this: why herons wait.", "link": {"text": "why herons wait", "to": "www.audubon.org/news/herons"}})
        self.sense.ingest([here])
        self.assertEqual(self.sense.context()["the_link_under_their_pointer"], {"words": "why herons wait", "goes_to": "www.audubon.org/news/herons"})
        here["pointer"]["link"] = {"text": "your statement", "to": "www.bank.example/statements"}   # (never a private site's)
        self.sense.ingest([dict(here, t=here["t"] + 3000)])
        self.assertNotIn("the_link_under_their_pointer", self.sense.context())

    def test_a_file_they_downloaded_but_never_from_a_private_site(self):
        self.look(3, [post("a", "Herons: a paper")], url="https://arxiv.org/abs/2511.00001")
        at = self.clock.at * 1000
        self.sense.ingest([{"kind": "download", "tab": 1, "url": "https://arxiv.org/abs/2511.00001", "title": "Herons", "t": at, "active": True,
                            "file": "/home/dana/Downloads/2511.00001.pdf", "from": "https://arxiv.org/pdf/2511.00001", "mime": "application/pdf"},
                           {"kind": "download", "tab": 1, "url": "https://arxiv.org/abs/2511.00001", "title": "Herons", "t": at, "active": True,
                            "file": "/home/dana/Downloads/statement.pdf", "from": "https://www.bank.example/statements/1", "mime": "application/pdf"}])
        self.assertEqual(self.sense.context()["downloaded"], [{"file": "2511.00001.pdf", "from": "arxiv.org", "minutes_ago": 0}])
        self.assertEqual(self.sense.downloaded_document(), {"file": "2511.00001.pdf", "path": "/home/dana/Downloads/2511.00001.pdf"})
        self.assertEqual([s["type"] for s in self.sense.signals() if s["type"] == "page.downloaded"], ["page.downloaded"])
        self.clock.at += 600
        self.assertIsNone(self.sense.downloaded_document())                       # (a few minutes on, not "just downloaded")

    def test_how_far_down_a_long_page_they_are(self):
        self.look(3, [post("a", "A long read about herons, part two.")], url="https://blog.example/herons")
        self.sense.ingest([dict(view(self.clock.at, [post("a", "A long read about herons, part two.")], url="https://blog.example/herons"),
                                y=4500, height=10000, screen=1000)])
        self.assertEqual(self.sense.context()["page"]["how_far_down_percent"], 55)
        self.sense.ingest([dict(view(self.clock.at + 1, [], url="https://blog.example/herons"), y=0, height=1500, screen=1000)])
        self.assertNotIn("how_far_down_percent", self.sense.context()["page"])   # (a short page: no telling)

    def test_what_they_searched_for_is_known_from_the_address(self):
        for url in ("https://www.google.com/search?q=grey+heron+hunting&sca_esv=1",
                    "https://www.google.com/search?q=grey+heron+hunting&start=10",          # (the next page of it: once)
                    "https://www.youtube.com/results?search_query=heron+strike",
                    "https://en.wikipedia.org/w/index.php?search=heron",
                    "https://www.google.com/search?q=grey+heron+hunting",                    # (come back to: still once)
                    "https://open.spotify.com/search/heron%20song",
                    "https://www.youtube.com/watch?v=abc", "https://example.com/?p=123",   # (not searches)
                    "https://mail.bank.example/search?q=statement"):                          # (private: never)
            self.look(3, [post("a", "a result")], url=url)
        known = self.sense.context()
        self.assertEqual([(q["words"], q["on"]) for q in known["searched_for"]],
                         [("heron song", "open.spotify.com"), ("heron", "en.wikipedia.org"), ("heron strike", "youtube.com"),
                          ("grey heron hunting", "google.com")])

    def test_where_in_a_video_they_are_and_what_was_said_in_the_part_watched_again(self):
        url = "https://www.youtube.com/watch?v=heron"
        self.look(3, [post("v", "Herons: a field guide", media=True)], url=url)
        at = self.clock.at
        self.sense.ingest([{"kind": "net", "tab": 1, "url": url, "t": at * 1000, "texts": [
            "said in the video at 0:00: Herons are patient.", "said in the video at 1:00: The strike takes a fifth of a second.",
            "said in the video at 1:30: Then it swallows the fish head first.", "said in the video at 3:00: Egrets are smaller.",
            "chapter of the video at 0:00: Patience", "chapter of the video at 0:55: The strike", "chapter of the video at 2:30: Egrets"]},
            dict(media(at, "play", url=url, duration=300), at=50),               # ("at": where in the video)
            dict(media(at + 50, "back", url=url, duration=300), at=58, **{"from": 100}),   # (back over the strike)
            dict(media(at + 52, "playing", url=url, duration=300), at=60)])
        self.clock.at = at + 52
        video = self.sense.context()["videos"][0]
        self.assertEqual(video["where_they_are"], "1:00")
        self.assertEqual(video["went_back_over"], ["0:58 to 1:40"])
        self.assertEqual(video["the_chapter_they_are_in"], "The strike")
        self.assertIn("fifth of a second", video["said_in_the_part_watched_again"])
        self.assertIn("head first", video["said_in_the_part_watched_again"])
        self.assertNotIn("Egrets", video["said_in_the_part_watched_again"])
        self.assertIn("fifth of a second", video["being_said_about_there"])
        self.clock.at += 10   # (still playing: it has gone on since)
        self.assertEqual(self.sense.context()["videos"][0]["where_they_are"], "1:10")
        said = self.sense.transcript()
        self.assertTrue(said.startswith("[chapter: Patience]\n0:00 Herons are patient.\n[chapter: The strike]\n1:00 The strike"), said)
        self.assertIn("3:00 Egrets are smaller.", said)
        self.assertEqual(self.sense.transcript(tab_id=99), "")

    def test_an_advertisement_in_the_player_is_not_what_they_chose_to_watch(self):
        at = self.clock.at
        self.sense.ingest([media(at, "play", named="Herons at dawn \u2014 River Cam"), media(at + 3, "playing", named="", ad=True)])
        self.clock.at = at + 4
        video = self.sense.context()["videos"][0]
        self.assertEqual((video["named"], video["an_ad_is_playing"]), ("Herons at dawn \u2014 River Cam", True))
        self.sense.ingest([media(at + 8, "playing", named="Herons at dawn \u2014 River Cam", ad=False)])
        self.assertNotIn("an_ad_is_playing", self.sense.context()["videos"][0])

    def test_the_sound_turned_on_for_a_clip_in_a_feed_is_a_sign_it_took_them(self):
        at = self.clock.at
        self.sense.ingest([media(at, "play"), media(at + 3, "unmuted"), media(at + 4, "unmuted"), media(at + 5, "rate", rate=1.5)])
        self.clock.at = at + 6
        signals = [s for s in self.sense.signals() if s["type"] == "media.taken"]
        self.assertEqual([(s["what"], s["how"]) for s in signals], [("a heron catching a fish", "turned the sound on")])   # (once)
        video = self.sense.context()["videos"][0]
        self.assertEqual((video["they_turned_the_sound_on"], video["speed"], video["playing"]), (True, 1.5, True))
        self.assertEqual(self.sense.frame_due(), (1, "lingered"))

    def test_a_frame_inside_the_page_is_part_of_the_page(self):
        self.look(6, [post("a", "An article with a video embedded in it.")], url="https://blog.example/herons")
        at = self.clock.at * 1000
        self.sense.ingest([dict(media(self.clock.at, "play", url="https://www.youtube.com/embed/heron"), frame=True),
                           {"kind": "net", "tab": 1, "url": "https://www.youtube.com/embed/heron", "t": at, "frame": True,
                            "texts": ["said in the video: the heron stands so still that fish forget it"]},
                           {"kind": "view", "tab": 1, "url": "https://ads.example/frame", "t": at, "frame": True, "items": []}])
        known = self.sense.context()
        self.assertEqual(known["page"]["url"], "https://blog.example/herons")   # (still the article: no new visit)
        self.assertEqual(list(self.sense.history), [])
        self.assertIn("said in the video: the heron stands so still that fish forget it", known["the_page_also_holds"])
        self.assertIn("a heron catching a fish", self.sense.pages[1].media["video-1"]["what"])

    def test_what_their_pointer_rests_on(self):
        self.sense.ingest([dict(view(self.clock.at, [post("a", "The heron waits.")]),
                                pointer={"id": "a", "text": "The heron waits an hour for one fish.", "since": 3})])
        self.assertEqual(self.sense.context()["under_their_pointer"], "The heron waits an hour for one fish.")
        self.sense.ingest([view(self.clock.at + 1, [post("a", "The heron waits.")])])
        self.assertNotIn("under_their_pointer", self.sense.context())   # (it moved off, or the page went)

    def test_reading_an_article_is_not_lingering_over_each_paragraph(self):
        para = lambda pid, text: {"id": pid, "kind": "block", "tag": "p", "text": text, "screen": 0.4}
        self.look(40, [para("p1", "The first paragraph of a long essay on rivers."), para("p2", "The second, about herons.")])
        self.assertEqual(self.sense.signals(), [])
        self.assertEqual(len(self.sense.context()["what_held_them_here"]), 2)   # (still what held them, for a turn)

    def test_one_thing_they_stayed_on_a_minute_not_several(self):
        self.look(30, [post("a", "The heron waits an hour for one fish."), post("b", "Kingfishers dive at forty.")])
        self.assertEqual(len(self.sense.signals()), 1)

    def test_looking_away_does_not_count(self):
        self.look(40, [post("a", "Something on a page they are not looking at.")], focused=False)
        self.assertNotIn("what_held_them_here", self.sense.context())
        self.assertEqual(self.sense.signals(), [])

    def test_a_video_watched_round_again_and_again(self):
        at = self.clock.at
        events = [media(at, "play")] + [media(at + 14 * n, "loop", loops=n) for n in range(1, 4)] + [media(at + 50, "back")]
        self.sense.ingest(events)
        replayed = [s for s in self.sense.signals() if s["type"] == "media.replayed"]
        self.assertEqual([s["times"] for s in replayed], [3, 4])        # (once it has held them a while; not every time round)
        self.assertEqual(replayed[0]["what"], "a heron catching a fish")
        self.clock.at = at + 52
        video = self.sense.context()["videos"][0]
        self.assertEqual((video["times_round"], video["playing"]), (5, True))
        self.assertEqual(self.sense.frame_due(), (1, "replayed"))

    def test_what_the_page_says_is_playing_is_its_name(self):
        at = self.clock.at
        named = "Heron at dawn \u2014 River Cam"
        self.sense.ingest([media(at, "play", named=named)] + [media(at + 14 * n, "loop", loops=n) for n in range(1, 4)]
                          + [media(at + 50, "back")])
        self.assertEqual([s["what"] for s in self.sense.signals() if s["type"] == "media.replayed"][0], named)
        self.clock.at = at + 52
        self.assertEqual(self.sense.context()["videos"][0]["named"], named)   # (kept, though later reports did not say it)

    def test_a_clip_going_round_by_itself_while_they_read_something_else(self):
        at = self.clock.at
        self.sense.ingest([view(at, [post("a", "Words they are reading beside a looping clip.")], focused=False), media(at, "play")]
                          + [media(at + 2 * n, "loop", loops=n) for n in range(1, 30)])
        self.assertEqual([s for s in self.sense.signals() if s["type"] == "media.replayed"], [])
        self.sense.ingest([media(at + 62, "back")])                      # (but taken back to see again: that is them)
        self.assertEqual([s["times"] for s in self.sense.signals() if s["type"] == "media.replayed"], [31])

    def test_played_again_from_the_end_is_round_again(self):
        at = self.clock.at
        self.sense.ingest([media(at, "play"), media(at + 14, "ended"), media(at + 16, "play")])
        self.assertEqual([s["times"] for s in self.sense.signals()], [2])

    def test_their_bank_and_their_mail_are_not_watched(self):
        self.sense.ingest([view(self.clock.at, [post("a", "Balance: 1,204.00")], url="https://my.bank.example/home"),
                           view(self.clock.at, [post("b", "a local file")], url="file:///home/me/notes.txt")])
        self.assertIsNone(self.sense.context())
        self.assertEqual(self.sense.pages, {})

    def test_their_messages_on_a_public_site_are_not_watched(self):
        self.look(6, [post("a", "The heron waits an hour for one fish.")])
        at = self.clock.at * 1000
        self.sense.ingest([{"kind": "nav", "tab": 1, "url": "https://x.com/messages/123-456", "t": at},
                           {"kind": "typing", "tab": 1, "url": "https://x.com/messages/123-456", "t": at, "text": "a private reply"},
                           view(self.clock.at, [post("m", "A private message to a friend.")], url="https://x.com/messages")])
        self.assertEqual(list(self.sense.context(tab_id=1)), ["earlier_pages"])   # (nothing of it; the feed before is left)
        self.assertEqual(self.sense.history[0]["url"], FEED)
        self.assertNotIn("private", json.dumps(self.sense.context()))

    def test_a_tab_it_was_not_told_about_is_not_some_other_page(self):
        self.look(10, [post("a", "The heron waits an hour for one fish.")])
        self.assertIsNone(self.sense.context(tab_id=99))               # (a private tab, say: nothing is known of it)
        self.assertEqual(self.sense.context(tab_id=1)["page"]["url"], FEED)

    def test_what_the_page_fetched_but_they_have_not_reached(self):
        self.look(6, [post("a", "The heron waits an hour for one fish.")])
        self.sense.ingest([{"kind": "net", "tab": 1, "url": FEED, "t": self.clock.at * 1000,
                            "texts": ["The heron waits an hour for one fish.", "Kingfishers dive at forty kilometres an hour.",
                                      "Kingfishers dive at forty kilometres an hour."]}])
        also = self.sense.context()["the_page_also_holds"]
        self.assertEqual(also, ["Kingfishers dive at forty kilometres an hour."])   # (not what is on screen, and once)

    def test_how_they_are_reading(self):
        self.look(12, [post("a", "A long essay paragraph about rivers and herons.")])
        self.assertEqual(self.sense.context()["how_they_are_reading"], "still, reading")
        for n in range(10):
            self.sense.ingest([view(self.clock.at + n, [post(f"p{n}", f"post number {n} in a feed")], moved=1800, why="settled")])
        self.clock.at += 10
        self.assertEqual(self.sense.context()["how_they_are_reading"], "scrolling fast")

    def test_scrolled_and_stopped_is_worth_a_picture(self):
        self.sense.ingest([view(self.clock.at, [post("a", "Where they stopped scrolling.")], moved=2000, why="settled")])
        self.assertEqual(self.sense.frame_due(), (1, "stopped"))
        self.sense.ingest([view(self.clock.at + 1, [post("b", "And again, a second later.")], moved=2000, why="settled")])
        self.assertIsNone(self.sense.frame_due())                       # (not more than one every few seconds)

    def test_going_to_another_page_leaves_this_one_in_the_history(self):
        self.look(30, [post("a", "The heron waits an hour for one fish.")])
        self.sense.ingest([view(self.clock.at, [post("z", "A recipe for rye bread, with a long rise.")],
                                url="https://bread.example/rye")])
        known = self.sense.context()
        self.assertEqual(known["page"]["url"], "https://bread.example/rye")
        earlier = known["earlier_pages"][0]
        self.assertEqual(earlier["title"], "Home / X")
        self.assertEqual(earlier["held"][0]["what"], "The heron waits an hour for one fish.")

    def test_a_feed_changing_its_address_is_still_one_page(self):
        self.look(6, [post("a", "The heron waits an hour for one fish.")])
        self.sense.ingest([view(self.clock.at, [post("a", "The heron waits an hour for one fish.")], url=FEED + "?s=20#top")])
        self.assertEqual(list(self.sense.history), [])

    def test_another_video_is_another_page_though_the_path_is_the_same(self):
        watch = "https://www.youtube.com/watch?v="
        self.look(10, [post("a", "A heron catching a fish, in slow motion.")], url=watch + "heron&t=42s&si=abc")
        self.sense.ingest([view(self.clock.at, [post("b", "Kingfishers diving, filmed under water.")], url=watch + "kingfisher")])
        self.assertEqual(self.sense.history[0]["url"], watch + "heron&t=42s&si=abc")
        self.sense.ingest([view(self.clock.at + 1, [post("b", "Kingfishers diving, filmed under water.")], url=watch + "kingfisher&t=3")])
        self.assertEqual(len(self.sense.history), 1)                   # (the same video, further on)

    def test_selected_copied_pressed_and_typed(self):
        at = self.clock.at * 1000
        self.sense.ingest([{"kind": "select", "tab": 1, "url": FEED, "t": at, "text": "one fish"},
                           {"kind": "copy", "tab": 1, "url": FEED, "t": at, "text": "waits an hour"},
                           {"kind": "click", "tab": 1, "url": FEED, "t": at, "text": "Show replies", "href": ""},
                           {"kind": "typing", "tab": 1, "url": FEED, "t": at, "field": "Post your reply", "text": "Herons are patient"}])
        known = self.sense.context()
        self.assertEqual((known["selected"], known["copied"], known["pressed"], known["typing_here"]),
                         ("one fish", ["waits an hour"], ["Show replies"], "Herons are patient"))
        self.assertEqual([s["type"] for s in self.sense.signals()], ["page.copied"])

    def test_fresh_while_the_page_keeps_saying_what_is_on_it(self):
        self.look(3, [post("a", "The heron waits an hour for one fish.")])
        self.assertTrue(self.sense.fresh(1))
        self.clock.at += 60
        self.assertFalse(self.sense.fresh(1))
        self.assertTrue(self.sense.fresh(1, within=180))                # (talking to it, the page goes quiet: still what is there)
        self.assertFalse(self.sense.fresh(2))

    def test_the_short_version_fits_its_budget(self):
        self.look(6, [post(f"p{n}", "words " * 60) for n in range(10)])
        self.sense.ingest([{"kind": "net", "tab": 1, "url": FEED, "t": self.clock.at * 1000,
                            "texts": [f"fetched text number {n} " * 10 for n in range(60)]}])
        known = self.sense.context(budget=3000)
        self.assertLessEqual(len(json.dumps(known)), 3500)
        self.assertIn("on_their_screen_now", known)                     # (what is on their screen is the last to go)

    def test_closed_tabs_are_pages_left(self):
        self.look(10, [post("a", "The heron waits an hour for one fish.")])
        self.sense.closed([])
        self.assertEqual(self.sense.pages, {})
        self.assertEqual(self.sense.history[0]["title"], "Home / X")

    def test_nonsense_from_a_page_is_ignored(self):
        self.sense.ingest([{"kind": "view", "tab": "not a number", "url": FEED}, "junk", None,
                           {"kind": "view", "tab": 1, "url": FEED, "t": self.clock.at * 1000, "items": [{"no": "id"}, 7]}])
        self.assertEqual(self.sense.pages[1].visible, [])


class ThroughTheLink(unittest.TestCase):
    def test_the_browser_hands_what_it_sensed_to_the_sense(self):
        from chard.browser import BrowserLink
        link = BrowserLink()
        link.sense = Sense()
        now = link.sense.clock() * 1000
        link.report([{"id": 4, "url": FEED, "title": "Home / X", "active": True}], {}, {},
                    sense=[{"kind": "view", "tab": 4, "url": FEED, "title": "Home / X", "t": now, "active": True,
                            "items": [post("a", "The heron waits an hour for one fish.")]}])
        self.assertEqual(link.sense.context(4)["on_their_screen_now"], ["The heron waits an hour for one fish."])
        link.report([], {}, {}, sense=[])                               # (the tab was closed)
        self.assertIsNone(link.sense.context(4))


class Pictures(unittest.TestCase):
    def test_stops_while_scrolling_never_push_out_a_video_watched_again(self):
        clock = Clock()
        frames = Frames(keep=3, clock=clock)
        frames.add(b"a", "replayed", "the heron clip")
        for n in range(6):
            clock.at += 3
            frames.add(b"s%d" % n, "stopped", f"post {n}")
        kept = [f["about"] for f in frames._frames]
        self.assertEqual(kept, ["the heron clip", "post 4", "post 5"])
        self.assertEqual(frames.best()["about"], "the heron clip")

    def test_the_most_telling_recent_picture(self):
        clock = Clock()
        frames = Frames(keep=4, keep_seconds=600, clock=clock)
        frames.add(b"stopped", "stopped")
        frames.add(b"replayed", "replayed", "a heron")
        frames.add(b"lingered", "lingered")
        frames.add(b"", "stopped")                                      # (no picture, nothing kept)
        self.assertEqual(frames.best()["jpeg"], b"replayed")
        self.assertEqual(len(frames), 3)
        clock.at += 601
        self.assertIsNone(frames.best())                                # (too old to say much about now)


if __name__ == "__main__":
    unittest.main()


class Documents(unittest.TestCase):
    """A PDF open in the browser's own viewer, where no page script runs: its words read apart."""

    def test_the_browser_says_a_tab_is_a_pdf_and_its_words_are_read_apart(self):
        from chard.documents import Documents as Reader
        clock = Clock()
        sense = Sense(clock=clock, private=lambda host: host.endswith("bank.example"))
        url = "https://arxiv.org/pdf/2511.00001"
        sense.ingest([{"kind": "doc", "mime": "pdf", "tab": 3, "url": url, "title": "On herons", "t": clock.at * 1000, "active": True}])
        self.assertEqual(sense.document(), {"url": url, "title": "On herons", "kind": "pdf"})
        self.assertEqual(sense.context()["page"]["is_a_document"], "pdf")
        opened = [s for s in sense.signals() if s["type"] == "doc.opened"]
        self.assertEqual(opened[0]["url"], url)
        fetched = []
        reader = Reader(private=lambda host: host.endswith("bank.example"),
                        fetch=lambda u: fetched.append(u) or (b"<html>a sign-in page" if "not-really" in u else b"%PDF-1.4 ..."),
                        extract=lambda path: "Herons wait an hour for one fish.")
        reader.read_soon(url)
        self.assertEqual(reader.text(url), "Herons wait an hour for one fish.")
        self.assertEqual(reader.text(url), "Herons wait an hour for one fish.")
        self.assertEqual(fetched, [url])                                     # (read once, then kept)
        self.assertEqual(reader.text("https://www.bank.example/statement.pdf"), "")   # (never from a private host)
        self.assertEqual(reader.text("https://example.com/not-really.pdf"), "")       # (not a PDF when it came: nothing)
        self.assertEqual(len(fetched), 2)
        sense.ingest([{"kind": "doc", "mime": "pdf", "tab": 4, "url": "https://www.bank.example/s.pdf", "t": clock.at * 1000}])
        self.assertIsNone(sense.document(4))

    def test_a_pdf_on_this_computer_is_read_where_it_is(self):
        import tempfile
        from chard.documents import Documents as Reader
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(b"%PDF-1.4")
            f.flush()
            reader = Reader(private=lambda host: False, fetch=lambda u: self.fail("not fetched"), extract=lambda path: f"words of {path}")
            self.assertEqual(reader.text("file://" + f.name), f"words of {f.name}")
