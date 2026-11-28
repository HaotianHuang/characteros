# The Fox

[← All docs](README.md)

On a computer nobody has set up for a child, the Fox (`characters/fox`) lives there alone.

- **One turn, whatever you say.** Click it and type, use the box on the dock, or press
  Super+Space: with words selected it is "what do you make of this?"; with nothing selected
  its box opens to type in, and it gets ready while you type. Super+Shift+Space has it look at
  the screen with you. Each time it takes in what is
  in front of you (by its words first: see below), decides what to do, and does it: answer in a line,
  point, show you how (slowly, saying where each thing is), do it for you, open a page, go
  and read round a question, carry a passage, remember something for later. A turn can take
  several steps ("open it, then point at the part that answers you"). The same `chard/pilot.py`
  loop runs all of it with the `TURN` prompt; `chard/company.py` (`Company.ask`) holds the
  conversation and the abilities. Nothing depends on exact wording.
- **Short, and never in the way.** It says at most a line (`SAY_WORDS`), and the bubble is
  placed clear of the Fox, of what it has ringed and of its cursor (`shell/puppet.py`,
  `clear_of_bodies`).
- **You can see it think.** While it decides it sits still and concentrates (the `think`
  pose in `shell/liveart.py`); while its paws work it wears its headset. While it is listening,
  thinking or working it does nothing idle: no stretching or yawning in the middle of a
  conversation (`Runtime.engaged`).
- **It has a body in the room.** Standing on a window, it is as deep as that window: a window
  brought up over it hides it (and keeps its own clicks), and after a beat it walks to the
  nearest edge and puts its head round (`Cast.occluders`, `_peek`). Carried or thrown over the
  windows it casts a shadow on them; landing hard on one, that window dips under it and springs
  back. Its ears are on the compositor itself: the shell subscribes to sway's window events, so
  a window opening, closing, coming forward or changing its title has its eyes and an ear on it
  in the same frame, before the daemon or any judgment hears of it (`Cast.reflex`,
  `hear_windows` in `shell/puppet.py`). All of this is drawn by the shell over stock sway; a
  compositor of our own comes in only for what the overlay cannot fake. `tests/vm/depth.py`
  shows it on a real desktop. Drag the window it is on and it rides along; yank it, and its feet
  lose their grip: the window slides out from under it, it comes down, and it is cross about it
  for a moment (`SLIP_SPEED` in `shell/body.py`; `tests/vm/yank.py`). Drag a window onto it and
  let go, and you have handed it the window: it hops up onto it, looks it over, and a few seconds
  later rides it back to where you had it (the `give_back` step). Take it back yourself meanwhile
  and it leaves it where you put it. A window a program puts over it at a stroke is not handed;
  it stays behind it and peeks (`HANDED`; `tests/vm/hand.py`).
- **Straight into your writing.** Asked to change what you have written, it does not click and
  type line by line: it puts on its goggles (the `deep` pose), the window glows round its
  edge, and the whole change goes in at once, wherever the words are. In a web page it is
  made from inside the page (`editInPage` in `extension/background.js`, through the page's own
  undo); in a program such as the text editor, straight into the program's own text through
  the desktop's accessibility bus, the way a screen reader reaches it (`chard/apptext.py`).
  No keys are pressed and no pointer moves; "undo pilot" takes it back. If you switch tabs
  while it is working, it looks again before its next step instead of pressing where the old
  page was.
- **A break you bargain for is a break.** "Ten minutes on Hacker News?" and if it agrees, that
  site is let through and the focus watcher stands down for the minutes it said (`allow`).
- **Without a key**, or offline, what you say goes to its written lines, as it always could.

## Following along by the words, not by pictures

The Fox knows what you are looking at from the pages themselves, as it happens, so most turns
need no screenshot at all. Screenshots are the fallback.

- **What is on your screen.** `extension/sense.js` runs in every page. It reports:
  - the posts, paragraphs and videos in view, and how much of the screen each one fills, with
    what a post's pictures show where the site describes them (`[picture: May be an image of
    a heron...]`; not avatars or emoji), and, where it does not (X calls every photo just
    "Image"), that there is a picture there it has not seen (`[a picture the page doesn't
    describe]`). Asked about a picture ("what's in this photo?", "can you see the image?"),
    or pointing at a post with one, the Fox looks at the screen at once; its quick first word
    never settles it, and it never tells you it can't see pictures. Writing together, it has
    the page you were reading just before (and, when you mean "the post", the picture kept of
    it as you read it);
  - the post or paragraph your pointer rests on (often what "this" means), and a link in it
    your pointer rests on: its words and where it goes (site and path only, never what follows
    the "?" or "#", and never a private site's);
  - how far and how fast you scroll, and where you stop;
  - what you select, copy, press and type (never into a box for a password or a card);
  - the page's own text as it changes (not its menus, a site's appeals over the page, cookie
    questions or advertisements);
  - what the page tells the computer's media controls is playing (a song and its artist, a
    video's or an episode's title).
- **What the page fetched.** `extension/tap.js` runs in the page's own world. It picks the
  words out of what the page fetches for itself. That covers a feed's next screenful (before
  it is drawn), a post's replies and a video's captions. It also covers the data a site
  ships inside the page (`ytInitialData`, `__NEXT_DATA__`, JSON-LD) and what comes down a
  live socket or stream of server-sent events. Besides JSON it reads pieces of pages fetched
  to be put in (the next comments, as Reddit and Hacker News-like sites send them: parsed,
  never run), caption files (WebVTT, SubRip), JSON a line at a time, and a server-rendered
  React page's own stream. When a page fetches many things at once (a feed loading), the
  ones past a few a second are read a moment later, when the page is idle, rather than let go.
  A post's or comment's words carry who wrote them ("... (by birdnerd)"). The author is found
  beside the words, or in the post around them (a tweet's author sits next to its text). It is
  never taken from across a list, so a reply isn't put down to the post it answers. Words sent
  as markup (Mastodon sends a post as HTML) are read as plain words. Only what came back is read, never what the page sent, and nothing from a
  login, payment or messages address. Both scripts also run inside the frames of a page (an
  embedded player, an embedded post, a comments box): what is played or fetched there counts
  as part of the page it sits in.
- **Where in a video.** The Fox knows where you are in a video, the part you went back over,
  and the chapter you are in (YouTube sends a video's chapters with the page). When the player
  fetches captions (on YouTube, with CC on), they come with their times. Then the Fox also
  knows what is being said where you are, and what was said in the part you watched again;
  a question gets the whole timed transcript (`what_is_said_in_the_video`). An advertisement
  playing in the player is marked as one, and its name is not taken for what you are watching.
  (YouTube no longer lets a page script fetch captions that the player has not asked for.)
  A video elsewhere with its own caption track (`<track>`) is read from the video itself, CC
  on or not: a track that is off is loaded without being shown.
- **What you downloaded.** The extension says when a download finishes, where it went and
  where it came from (never from a private site). A PDF is read at once where it landed, and
  for a few minutes a question about "the paper" or "the file" gets its words
  (`the_file_just_downloaded`). A question about anything else does not.
- **What you searched for.** This is read from the search page's address (Google, Bing,
  DuckDuckGo, YouTube, X, Reddit, Wikipedia, a shop, a site's own search). The Fox gets your
  last few searches (`searched_for`), and each one is filed in the library (kind `searched`).
- **Your other tabs, and what you have been at.** A turn gets the titles of the other tabs
  you have open (`their_other_tabs`), so "the other tab" means something. It also gets what
  has been in front of you this last quarter of an hour, with minutes for each
  (`what_they_have_been_at_lately`, from the attention watcher). Private tabs and pages are
  never included.
- **A PDF.** The browser shows a PDF in its own viewer, where no page script runs. The
  extension notices one from what the server says it is, and `chard/documents.py` reads its
  words apart with `pdftotext` (a PDF on this computer where it is; one on the web fetched
  again by its address alone, with nothing of yours sent and never from a private host). A
  question about it gets its words (`the_document_open`), and no screenshot unless the Fox
  asks to look to see where you are in it.
- **What held you.** `chard/sense.py` keeps a running account of each tab for twenty minutes.
  It records how long each thing was on your screen while you were at it, and how you are
  reading (still, slowly, skimming, flicking through a feed). It counts a video watched round
  again: going back to see a part again counts at once; a clip that loops by itself counts
  only after you have watched it a while. A page left untouched for two minutes (no pointer,
  scroll or key) stops counting unless a video is playing, so a post left on the screen while
  you make tea does not become what held you. Nor does the time a tab spent behind another.
  Every turn gets the short version
  (`in_the_browser`): what is on your screen now, what held you, the videos, what the page
  holds that you have not reached, and the pages before. So "what's this about?" or "what
  did he mean?" is answered from the words.
- **Your other tabs.** Every turn has the titles of your other open tabs (never mail, a bank or
  messages). Asked "how does this compare with the other tab?", the Fox reads that tab's words
  where it is (a `read` step: `Pilot.read_other`). It doesn't bring the tab to the front or take
  a screenshot, and you stay on the page you were on. When you say "the other tab", the one you
  were on just before comes with your question already, so the answer needs no step of its own
  to fetch it. It reads up to two tabs a turn and keeps both, so "compare these two tabs" works.
  A tab is matched only among the ones it may tell of, never by a private tab's title.
- **It looks only when it must.** A turn in a page the sense is following, in Write, or in a
  program whose text it can read starts without a screenshot (`Pilot.needs_picture`). If the
  Fox needs to see (to look at a picture or a chart, or to press something it cannot name), it
  says `"look"` and is shown the screen. In a page it presses by the words on the thing
  ("Show replies"), found in the page itself, so even pressing needs no picture
  (`Pilot.place`). A job it does with its paws always sees the screen.
- **Pictures at the moments that matter.** When you stop scrolling at something (after as
  little as one feed post), stay on it, or watch it again, a small picture of that browser
  window is kept in memory (`Frames`; up to one every three seconds while you go through a
  feed, never of a private page). "What bird was that in the video?" is
  answered from the picture kept when you were watching it (`"look", "what": "kept"`). The
  Owl's glance waits for such a moment instead of looking at random.
- **Reflexes.** A clip watched round again, a clip you turned the sound on for (one that
  began muted, as feeds play them) or made fill the screen, a post you stayed on, words you
  copied, a search, or a download each reach the Fox's rules at once (`media.replayed`,
  `media.taken`, `item.lingered`, `page.copied`, `page.searched`, `page.downloaded` in its
  `rules.json`): it turns to look, perks up, sits and watches with you. No AI is involved.
- **Remembered on another day.** What held you (a clip whose sound you turned on too) is
  filed in the library (kind `held`): the whole post (up to 1,000 letters, not its first
  lines), under the post's own address where the page gives one (a tweet's time links to it),
  so "open it again" opens the post itself. "What
  was that heron thing I saw?" on Tuesday finds Sunday's clip, and the Fox can say how many
  times you watched it. An advertisement ("Ad from…", "Promoted", "Sponsored") never held you.
- **Its browsing is not yours.** A page the Fox opens or goes to while it works on an answer
  (a search, a post it reopens) is its own until you scroll, click or type there yourself:
  what holds the screen there, its searches and a clip looping on in it are not kept as yours
  (not in the library, the notebook or your threads). When it looks at the screen to answer
  (a picture, a video), what it saw is kept in the library as its own (kind `saw`), so a
  picture can be found again on another day by what was in it.
- **Pictures seen on this computer.** A post that held you whose pictures the page does not
  describe (X calls every one "Image") is looked at closer: the post on the screen goes to a
  small vision model in the VM (SmolVLM-500M through llama.cpp's `llama-mtmd-cli`, about 5
  seconds on the CPU), and its one sentence replaces "[2 pictures the page doesn't describe]"
  in what is known and kept, marked "(as the Fox saw it)". Nothing leaves the computer and
  the picture itself is not kept. It is a small model: it names a face, a scene, a chart, and
  makes things up when asked to read writing, so it is not asked to. Without the model
  (`~/.local/share/characteros/vision/`, 546 MB, from `ggml-org/SmolVLM-500M-Instruct-GGUF`)
  or `llama-cpp` (Fedora's package), it does nothing.
- **Read ahead.** When a post that held you links out to an article, the Fox reads the
  article quietly (`chard/ahead.py`): a plain fetch with nothing of yours (no cookies, no
  sign-in), never a private site, never the site you were on, at most twelve an hour. Kept in
  the library as its own (kind `ahead`), never as something you read nor in your threads.
- **Where your eyes are.** With the Mac's camera (`mac/gaze.py`: MediaPipe's face landmarks,
  a fit learnt on thirteen dots drawn in the VM, then smoothed), the point you look at goes
  to the VM's gaze port (`chard/gaze.py`, 7882, forwarded by Lima). In the browser, what held
  you is then what your eyes rested on, not what filled the screen, and "this" is first what
  is under your eyes. An eye under the clock shows while it is on. Run `mac/setup-gaze.sh`
  once (a Python environment of about 210 MB and a 4 MB face model), then
  `mac/gaze.sh calibrate` (about 30 seconds, looking at each dot: it then says how far off it
  is and what that is good for, and a blue ring follows your eyes for 15 seconds) and
  `mac/gaze.sh` to have the Fox follow them (Ctrl+C or `mac/gaze.sh off` stops it;
  `mac/gaze.sh show` brings the ring back to judge it again); `mac/gaze.sh check` sends a
  made-up gaze to test the way in. Nothing of it is kept: two
  seconds of points, in memory.
- **How you seem, from your hands.** In the browser the page script also reads how the pointer
  goes (`extension/sense.js`, judged in `chard/unease.py`, after the idea of libraries.dev's
  mood recognition but hand-written rules, not its model): pressing a button that can't be
  pressed, the same spot again and again, pressing on nothing, shaking the pointer or sending a
  form again as it was after it was refused reads as frustrated; circling one spot, or hovering
  round a control without pressing it, as confused; scrolling back and forth pressing nothing, or
  opening section after section, as lost. It rises at once, holds a second and eases back (more
  slowly while the pointer rests). Past a line the Fox looks over with a "?" and sits, without a
  word (`page.stuck`, once a minute at most). When you ask it, it knows what you seemed stuck on
  (`how_they_seem`), and a moment rewound says how you seemed. Only positions, timings and the
  name of what was pressed: never what you type, and never on what the Fox itself did.
  `tests/vm/unease.py` checks it with real pointer input in Chromium.
- **Not watched at all:** mail, banks, payments, messages (work chat and calls too: Slack,
  Discord, Teams, Google Chat), health and tax sites, and the password managers. The same goes for the private pages of public sites (`x.com/messages`, an
  inbox, account settings, a sign-in, a checkout), checked again each time a site changes its
  address without loading a page. The page scripts stay out of them, and anything from such a host is
  dropped again in `sense.py`. None of it is written to disk; it reaches the AI only as part
  of a turn, written to the journal first.

To see it for yourself: the page of what they remember (from Settings, or ask the Fox "what do
you remember about me?") links to **What the Fox is following right now**, which shows, live,
exactly what would go with a question you asked it, and its latest picture of a moment that
held you. Nothing on it is written down.

`tests/vm/pagesense.py` runs the real extension in a headless Chromium against a feed page
with a looping video and checks all of the above end to end. `tests/vm/words.py` runs the
whole session: their pointer rests on a post, they press Super+Space and ask "what's this one
getting at?". The Fox's cursor is on the post while they are still typing "this", its quick
first word comes at once, and its considered answer is thought from the page's words with no
screenshot. Then they name a paragraph as they type, and its cursor finds it, and goes back
when they close the box unsent; then a PDF. Both are safe beside
live mode, on ports and in folders of their own (`CHARACTEROS_PORT` moves the browser link,
the memory page, the den and the Fox's hands together), and stop only their own processes.

Chromium 157 now and then leaves the first tab of a browser started with the extension blank,
its address never asked for; the extension asks for it once more (`unstick` in background.js).

## Quick first, considered after

You should not have to send a message and wait. As soon as you speak, two things start at once
(three, when you said "this"). Super+Space opens the box to type in without a click.

- **"This", pointed at at once** (`Company.point_at_once`): say "this", "that" or "what does she
  mean" in a page, and the Fox's cursor goes straight to the post or paragraph your pointer
  rests on, ringed. The extension says where that is; there is no AI and no picture, so it
  happens in a fraction of a second. The quick thought and the considered answer may then point
  more exactly. It doesn't wait for you to send it: as you type "this" into its box, the
  cursor is already there (`Company.drafting`, about 0.1 s). The same goes when you name
  something on your screen instead ("why does the heron stand in the shallows"): once two of
  its less common words are typed, the cursor goes to the post or paragraph that holds them.
  It never scrolls your page to do so. What you type is looked at only on this computer.
  Nothing is sent until you press Enter. If you close the box unsent (Escape), the cursor goes
  back.

- **An address, opened at once** (`company.address_to_open`): if all you say is an address
  ("open arxiv.org", "go to news.ycombinator.com"), it opens straight away. There's nothing to
  think about, so there is no AI call. Anything more ("open arxiv and find the heron paper")
  is an ordinary turn.

- **The quick first thought** (System 1): a small fast model (`claude-haiku-5-5`, no extended
  thinking, `Brain.quick`) answers in about a second (`Company.first_word`). Its reply
  streams in, and its words are said the moment they have come, before the rest of the reply
  (where to point, whether that was all) has arrived.
  - Small talk, thanks or a quick reaction: it answers, and that is the whole turn.
  - Anything to be done or thought through: it says a first word ("That reply of his? Mm.")
    and its cursor goes at once to what you mean on the page, if it is on your screen (a
    quick guess never scrolls your page). Anything that asks for doing
    (write, open, find, and so on) is never settled by it.
  - It never talks over the considered answer.
  - Set `CHARACTEROS_FAST_MODEL=off` to have only the considered answer.
- **The considered turn** (Opus): it streams in, and what it says is said the moment it
  arrives, while the rest of the step (a long edit, say) is still coming
  (`Brain.think(on_say=...)`). It is told what the quick thought already said, so it never
  repeats it.

Before you have even finished typing:

- **It listens.** The moment the box opens, the Fox stops what it was doing, tilts its head
  and sits (a reflex in its rules, `user.typing`: no AI).
- **Getting ready** (`Pilot.get_ready`, `Brain.warm`): the moment the box to type to the Fox
  opens, it opens its connection to the AI. It has the service read and keep the standing
  instructions of both the considered turn and the quick first thought, each by its own model
  (a request for no reply at all: `max_tokens` 0). Nothing is asked and nothing of your screen
  is sent. At most once in four minutes; never on a child's computer.
- **The page read ahead** (`Pilot.read_ahead`): at the same moment, it reads the page in front
  from the browser, on this computer. The turn then has it at once (if you are still on that
  page within a minute) instead of asking the browser for it after you have spoken.
- **Commands at once.** The extension keeps one request waiting at the Fox (`/browser/wait`),
  answered the moment the Fox has something for the browser to do: read a page, find words,
  ring them, press. A page's words now arrive about 0.06 s after the Fox asks, instead of at
  the extension's next report, up to a second away.
- **Kept instructions** (prompt caching): every request marks its standing instructions to be
  kept for five minutes, so a turn soon after another does not read them all again. A page's
  long words (its text, a PDF's words, a video's transcript) go first in a block kept the same
  way (`Brain.think(steady=...)`), so a follow-up question about the same page starts sooner.
- **A connection left open** for 50 seconds between answers rather than the usual five, so a
  question does not wait for a new one to be made (from Australia, a good part of a second).

Reflexes in the rules need no AI at all, and come first of all.

To check all of this against the real service (about four cents, with timings):

```bash
limactl shell characteros python3 vm/try-brain.py
```
