# The Owl (optional)

[← All docs](README.md)

> The Owl is optional and off by default: add it in Settings.

Added in the settings, the Owl (`characters/sage`) lives beside the Fox. What is said to the
Owl is answered by the Owl; what is said to the Fox is the Fox's turn, above. Everything the Owl says beyond a few written lines comes from a cloud model, in the
character `characters/sage/persona.md` describes: widely read, direct, concrete, on your
side, and quiet most of the time.

- **It reads along.** After a minute or so on a page it walks over, reads it (the browser
  hands it the text), and says the one thing a well-read friend would: an objection, what
  is missing, a link to something from last week. It may also decide there is nothing worth
  interrupting you for, and say nothing. It does not summarise unless asked.
- **Talk to it.** Click it, then the small dark button beside it, and type; or press a
  ready-made phrase: "What do you make of this?", "Argue with me", "Tell me something
  interesting", "Where were we?". It answers in a few sentences, with the conversation so
  far, the page in front of you and the notebook behind what it says.
- **Ask about anything, anywhere.** Select text in any window (a paper, a terminal, your
  own draft) and press **Super+Space**. It comes over and says what it makes of the passage.
- **The notebook.** The pages you stayed on long enough to have read, what you said to it
  and what it said back are kept in `~/.local/state/characteros/notebook.jsonl`, on your
  disk. "Show me the notebook", the book on the dock, or **Super+N** opens it as a page.
  It is what lets the Owl pick up on Thursday a question you left open on Monday: when you
  sit down, it starts from there.
- **The library.** When you have stayed on a page long enough to have read it, the system
  files its text away in a database on your disk (`library.db`, full-text indexed); your own
  documents and the PDFs in your folders are filed too. The few passages from your own past
  reading that bear on what you just said are put in front of the Owl, so it can say "you
  read the opposite on Tuesday, in...", and "where did I read that?" has an answer.
  `python3 -m chard.library search <words>` looks things up yourself. Post, banks and the
  like are neither read over your shoulder nor filed.
- **Notes in the margin.** Come back on another day to a page the two of you talked about,
  and what it said then is pinned beside the window for a few seconds, drawn by the desktop
  itself over whatever program is showing the page. After 8 seconds it folds itself to a
  small ✎ tab, so it never sits over what you are reading; press the note to fold it at once,
  the tab to read it again, and its × to close it for good (that note is not brought back on
  another day). Never on a feed ("Home / X", YouTube's front page: its posts are long gone),
  and once a sitting for each page.
- **Put the desk back.** "Put the desk back" reopens the pages of your last sitting and
  the document you were writing, as you left them. A line of thought is something the
  system can restore, not only a list of tabs.
- **It reads your draft from the file.** "Read my draft", or simply writing for a while:
  it reads what you saved (the system knows where it is), not a picture of the screen.
- **Open it.** Asked to open something it has mentioned, it opens the page. It needs the
  `browser.open` permission for that, and never does so unasked. (Showing you *how* is the
  Fox's: see [Their hands, your screen](hands.md).)
- **Where did my day go?** It answers from the system's own count of minutes in each
  program and on each site, and the pages you actually read.
- **It looks up of its own accord.** Every six to ten minutes while you are there, the Owl
  takes a look at the screen. You see it happen: the screen blinks like a shutter and a small
  card at the lower right shows the picture, with a cross. Press the cross within five
  seconds and nothing is done with the look; after that it has been thought about, and the
  cross deletes the copy that was kept. Mostly a look ends in nothing. Sometimes it ends in
  the thing a friend at the next desk would say: the error on the screen and its likely
  cause, a thought about the paragraph you are stuck on, a question if you have wandered.
  It does not look at your post, your bank or a sign-in, or while you have asked for quiet.
- **Sent away, it still looks in.** "Go away for a bit" sends both of them off for half an
  hour. After ten minutes the Owl flies past across the top of the screen, takes one look
  (shutter, card and cross as before), says something if it is worth saying, and is gone.
- **What you are meant to be doing.** A small panel on the ground, at the foot of the dock, holds your goal: press it
  and type ("writing the Q3 plan"), or just tell the Owl ("I'm meant to be..."). If you say
  nothing, the system gathers it for itself from what has been in front for most of the
  last quarter of an hour, and shows that, fainter. Wander to YouTube or X while a goal is
  set and the Owl comes over and asks whether this is that. Stay, and the Fox runs to the
  browser, jumps up to the tabs, shuts that one, and brings your work back to the front:
  its tab, or its window hauled to the middle. "It's a break" buys ten minutes of being
  left alone (or however many you agree with the Fox); "you're right" sends the Fox at once; "I'm done" clears the goal. With only a
  gathered goal it asks once and touches nothing.
- **Quiet to work in.** "Help me focus" (or "focus for 50 minutes") and for that long both
  of them keep still, the minutes count down by the clock, the places time goes (social
  sites, video) are shut the moment they are opened, and the compositor draws every window
  but the one you are working in faint. "I'm done" ends it early. It is your own choice,
  so it is yours to call off.
- **Away and back.** Step away and come back, and now and then it has thought of
  something in the meantime. Say goodnight and it leaves a letter in the notebook for the
  morning: what the day came to, the question still open, one thing to read next.
- **Its own hands are few.** The Owl itself closes, moves and changes nothing; the jobs on
  the screen are the Fox's, below, and only when asked. Everything sent to the model is
  written to the journal first (`python3 -m chard journal`), your name never is, and nothing
  is asked of the model while you are away from the keyboard (the night shift, below, runs
  only on your yes as you turn off).
- **Its brain needs a key.** Settings (the sliders on the dock), then "AI key": a terminal
  asks for your TypeSafe key, then which AI should give the characters their words (Claude,
  OpenAI, Gemini, OpenRouter, Ollama on your own computer, or another OpenAI-compatible service),
  without showing the keys, and keeps them in a file only your account can read. Without one the Owl says so in its own words, and everything that does not need
  the model (the library, the notebook, margin notes, the desk, quiet) still works.
- **The Fox** wanders, naps, climbs onto windows that have room on top, likes being patted
  and thrown, and now and then says a word or two. Its hands are for jobs you ask of it
  (below), and for shutting the tab you wandered to and fetching your work, when you had
  said what you meant to be doing.

- **It drops in.** Say "write the next sentence" (or "drop in", "take over for a line") while
  you are writing. The Fox puts on a headset, and a second cursor in its colour, with its
  name on it and a line of dots back to the Fox, joins yours on the screen, goes to your
  text and types one sentence where your caret is. Then **Keep** (Tab) or **Take it back**
  (Esc); say nothing for a quarter of a minute and it stays. In a web page the letters are
  put in from inside the page; anywhere else they come from a seat of the characters' own:
  a second pointer and keyboard the system makes for them when the session starts, beside
  yours, so yours is never borrowed and never moves. (A program only listens to the seats
  that were there when it started; one opened before the characters had theirs gets a
  second keyboard on your seat instead. Chromium listens to one seat only.)

- **What they remember is yours to see and to take back.** Settings, then **Memory** (or say
  "what do you remember about me", or "forget that") opens a page, served to this computer
  only, with everything the characters keep: what each one has picked up about you, the
  moments it remembers, the notebook, the library of pages you read, reminders, what you
  have been looking into, today's goal, and every picture of the screen that was sent to be
  thought about. Remove one thing, one kind of thing, or all of it; it is gone from the
  character itself at once, and each removal is written in the journal. The characters do
  not read this page. On a child's computer it is behind the grown-ups' PIN.

The dock is a rail down the left edge: the clock at its head, the apps under it (Web, Write,
Files, the Notebook and a Terminal for a grown-up), and at its foot a treat, a ball, turning
off and settings. The characters live along the bottom of the screen. The desktop behind it
is a sky drawn here in two colours a dot (`chard/skyart.py`), one for each part of the day.
