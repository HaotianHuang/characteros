# A desk that forgives, and remembers

[← All docs](README.md)

What the Fox does can be taken back, piece by piece or all at once, and what you read stays
yours: kept where you can find it, and gone when you say so.

- **Every app is two-player.** Not only Write: in any web page's text box, plain or rich (a
  mail or notes app), the Fox types its words a word at a time at a caret of its own, an orange
  bar with its name on a flag, while you go on typing at yours; neither moves the other
  (`writeBeside` in `extension/background.js`). In a program's own text (a GTK editor, through
  the accessibility bus) the same, with its caret drawn over the window by the shell
  (`AppText.write_beside` in `chard/apptext.py`). The Fox is let into a program only if it is
  on your dock and allowed on the settings page. (`tests/vm/twopage.py`, `tests/vm/twoapp.py`)
- **A stack of pages.** When a job of the Fox's changed your files, it brings them as a stack:
  flip through, each change marked in orange (new words washed, old ones struck through), and
  keep a page or toss it back as it was; done, the stack goes (`chard/undo.py`, `draw_stack` in
  `shell/puppet.py`). (`tests/vm/undo.py`)
- **Scrub its tail.** After a job, its tail can be pulled. Each notch back, the desk goes back
  a step: the words it changed are as they were, the tabs it opened close, a page it went to
  goes back in that tab's history (or to its address, scrolled where you were), the window
  you had in front comes forward; all the way back, your files too. Toward its body, forward
  again. A step it cannot honestly undo (one it asked you about first, keys pressed into a
  page, a reminder set) is as far back as it goes (`chard/tape.py`). (`tests/vm/tape.py`)
- **The Margin.** A pencil note in the margin of a page, yours or the Fox's (rare, small: a
  question, a link to something you read last week), is there again whenever you come back to
  that page (`chard/margin.py`). (`tests/vm/margin.py`) Your own pencil, too: pick out a few
  words on a page and a small ✎ comes up in the margin beside them; press it, write a line,
  Enter (`extension/sense.js`). (`tests/vm/pencil.py`) And in Write, beside your own words:
  the Fox's notes, and yours by Ctrl+Alt+M or the ✎ on the toolbar, in the white to the right
  of the text, never over it. (`tests/vm/writemargin.py`)
- **"Where did I read that?"** It opens the page at the very sentence, lit up: what passed in
  front of you is kept in words, never pictures, and only from pages it could see
  (`chard/library.py`, `chard/sense.py`). (`tests/vm/recall.py`)
- **A fireplace.** A little hearth on the floor, bottom right. Press it and the page in front
  flies into the fire, and is forgotten everywhere it was kept: the library, the margin, the
  notebook, the threads, the browser's own history, and its tab closes. "Forget this one" does
  the same. The journal says only that a page was burnt and how much went, never which
  (`chard/fireplace.py`). (`tests/vm/fireplace.py`)
- **Threads.** What you keep coming back to over weeks is found in your reading and rolled
  onto the floor as a ball of yarn; pressed, it unrolls in order, with what changed in your
  thinking along the way (`chard/threads.py`). Coming back after a while, the Fox may bring
  you something from months ago that bears on what you are reading now, opened at its words
  (`chard/gifts.py`). (`tests/vm/threads.py`)
- **The night, and yesterday.** It notes where you were writing. Asked to read tonight, it
  reads by lamplight and curls up; in the morning your document is open with the caret in
  yesterday's sentence, glowing until you start (`chard/yesterday.py`), its letter on top.
  (`tests/vm/night.py`)
- **The room's mood.** The desk warms toward midnight; files left lying about gather dust and
  frost and can be swept into a drawer and back; a feed scrolled too long grows heavy, with the
  Fox lying across it (`chard/mood.py`). (`tests/vm/mood.py`)
- **Depth.** The Fox lives behind your windows as well as in front: it walks behind one,
  peeks round its edge, and lands on top of it (`tests/vm/depth.py`).
