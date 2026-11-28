# Their hands, your screen

[← All docs](README.md)

The characters share the screen with you the way a person at the next chair would: with a
cursor of their own you can see, which points, leads, does small jobs and hands things back.
None of it is an app drawing over the desktop; the compositor, the browser and the shell are
one system, and each part below leans on that.

- **Showing and doing.** Ask how to make this a PDF, and the Fox's cursor, orange with its name
  on it and a line of dots back to the Fox, goes through it in front of you a step at a time
  and says each step as a teacher would ("File, at the top left"). Ask it to do something, and
  it does, quicker (also `desktop/poke.py pilot do "<job>"`). In a web page its presses and typing are made inside
  the page; elsewhere they come from the characters' own seat; your pointer never moves.
- **On a leash.** Only in the programs allowed on the grown-up settings card ("Their hands
  may touch": web, writing and files to start with; the terminal only if you turn it on),
  never in a password box, a sign-in or a payment page. Every step is written in the
  journal, and "undo pilot" takes back what it typed. A step that cannot be undone (delete,
  send, pay) is drawn as a dotted path to the button and waits for your nod. **Stop** on its
  cursor, or **Esc**, lets go at once; "carry on" picks the job up where it stopped.
- **Pointing.** Ask where something is, or a question the page answers, and its cursor goes
  there and rings it (in the page itself, scrolling to it if need be, or, outside a browser,
  wherever it sees it), the words that answer you get a pencil line, and it waits a moment;
  it knows when yours arrives.
- **Carrying.** Select a passage and ask for it in your draft: the words ride on its
  cursor, a scrap of paper, to the end of what you are writing.
- **A tug, not a lock.** When you said what you are meant to be doing and drift, the Fox's
  first move is a gentle pull of your pointer back toward your work; move against it and it
  lets go at once. On the way to a place time goes, a paw on the Enter key: one page that
  says what you meant to be doing, and Enter again goes through (and the door stays open
  for ten minutes).
- **The post.** The system's notifications are the Fox's to carry: it trots over with an
  envelope and holds the letter up (**Open**, **Later**, **Wave it off**). Opened, the program
  is told, as it would be by any notification. While you are deep in work, letters wait in
  its satchel (urgent ones still come); a sender waved off three times running goes in the
  satchel from then on, and the memory page says so and can undo it.
- **A browser of its own.** Ask it to research something, or a question that needs reading
  round, and its own browser opens beside your work, an ordinary window glowing in its orange
  (it does not take your keyboard). Wearing its goggles, it searches, its cursor goes down the
  results, a tab opens for each page worth reading, and on each it leaves a note: a little card
  by the passage that matters, the words washed in its colour (`noteOnPage` in
  `extension/background.js`). You can click in, read along, scroll or close it at any point. It
  comes back with what it found, in a few words and in the notebook, the best page in front;
  "Show me" brings the window to the middle. It stays, glowing quietly, until you close it
  (`chard/den.py`; it has its own profile and reports to its own link, so nothing it does there
  is taken for what you are doing).
- **The night shift.** Turning off with pages open, you are asked whether the Fox should
  read them tonight. Yes, and it reads by lamplight before the screen goes dark; in the
  morning the pages are laid back out, the ones that mattered on top, with its letter on top
  of those. The one time it thinks while you are away is when you have just said so.
- **Two at one desk.** The characters' seat is a second pointer and keyboard of the
  compositor's: you can type in one window while the Fox types in another, and neither's
  letters go astray (`tests/vm/twoseats.py`).
- **Two pointers, one of them orange.** The compositor draws the Fox's pointer itself, from a
  cursor theme of its own (`desktop/foxcursor.py`): an orange arrow, hand and caret, with its
  name beside it, while yours stays as it was. It is set in `desktop/sway.config`: every seat
  gets the Fox's theme and then your seat is given yours, so the Fox's seat, made later, is
  never named (naming it makes the compositor re-sort the input devices and its pointer would
  land on yours). Programs that ask the compositor for their pointer (GTK 4, the browser, the
  terminal) show it as drawn; an older one that draws every pointer itself (GTK 3, such as the
  text editor) gets the shell's orange arrow on top. It never takes your pointer: a window
  opened before it had a seat it can only type to, and in a browser it works only from inside
  the page.
- **Write, for two at once.** The dock's Write is the system's own word processor
  (`desktop/write.py`, GTK 4): a page on a desk, with styles (title, subtitle, three headings,
  quote, code), fonts and sizes, bold, italic, underline, strike-through, ink and highlighter
  colours, alignment, bulleted and numbered lists that nest (Tab and Shift+Tab), Letter or A4
  paper with margin presets or your own, find and replace, and a word count. It opens and saves
  Word documents (.docx) as well as plain text and Markdown. The file format is written by
  hand in `desktop/wordfile.py`, since a .docx is a zip of a few XML files. It has your caret
  and one for the Fox: an orange bar with its
  name on a flag. Ask it to add or change something and it goes to its place in the text and
  types there, a letter at a time, while you go on typing at yours. Neither caret moves the
  other, even at the same spot: its words go after yours, never between your letters. What it
  has just written is washed in orange for a few seconds. The Fox reaches it through the app's
  own socket (`chard/writing.py`), so it knows where you are writing and works somewhere else.
  It saves as you go (to Documents/Untitled.docx until you choose a name).
- **The Fox is yours to set.** On the settings page it can be a *companion* (warm, does what
  you ask), a *sparring partner* (pushes back on ideas, still does the work) or *quiet*
  (says little). It never lectures, and a request is done, not answered with a question. A goal
  you set wears off after two hours, so yesterday's plan doesn't nag you today.

Not tested on real hardware: these run in the VM's headless compositor, where every pointer
is drawn in software. A real graphics card with a hardware cursor may draw the characters'
cursor and yours differently.
