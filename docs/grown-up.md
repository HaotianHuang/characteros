# What a grown-up gets

[← All docs](README.md)

These are the parts that depend on this being the operating system and not an app on
somebody else's: the child's account cannot quit, uninstall or go round any of it.

- **Homework time.** Started from the grown-ups' card (half an hour) or by itself at a set
  time each day (`python3 -m chard household set --homework 16:00 --homework-minutes 45`).
  Until it ends only the homework apps open, only the homework sites load (Google Docs and
  Classroom and their sign-in, Microsoft 365, Khan Academy, encyclopedias, school `.edu`
  sites; `--homework-sites` to choose), the other dock
  pictures are switched off, and a window from anything else is taken off the desktop by the
  compositor the moment it appears, then given back afterwards with nothing lost. The owl
  sits with the child, the dock counts down, and there is a star at the end. If a grown-up has
  allowed AI, a character asked about the homework gives a hint or a guiding question, never
  the answer. The day's
  report says how long, and how often something else was reached for.
- **Someone to tell.** A child who tells a character they are sad, scared, or that someone was
  mean to them is comforted in the character's own words and told to find a grown-up; the
  week's page then says, under "Worth a talk", that they told the fox about feeling sad, and
  when. What they typed is not kept and nothing goes to an AI service.
- **So much of a site a day.** On the card for YouTube and Netflix, or for any site with
  `python3 -m chard household set --site-limit youtube.com=30`, which gives a site (and every
  address under it) that many minutes a day, counted by the system while it is the page in
  front. The owl says when five minutes are left; when they are
  used up the tab is closed, and stays closed if it is opened again, until tomorrow. Seeing
  homework time through to the end earns fifteen more minutes of them that day. Other
  sites carry on, so YouTube, Netflix and Instagram can be allowed without being endless.
- **Looking out for them on social sites.** On a child's computer the system reads the page
  in front on social sites, on the device, for cruel messages and for the kind a stranger
  with bad intentions sends (keep it secret, send a photo, where do you live). A character
  near enough to have seen it goes over, says it is not their fault, and what to do: do not
  answer, keep it, tell a grown-up. The report says "Worth a talk", with the site; the words
  are in the journal. Nothing is sent anywhere. It is a list of phrases (`chard/kindness.py`),
  so it misses plenty and is no substitute for talking; a grown-up can turn it off.
- **A map of what they are into.** The system knows which window was in front every second,
  so the weekly lines in `python3 -m chard report` are true: how long on drawing, learning
  games, writing, which websites, how many pictures made, and what each character has been
  told ("Told to fox: they like dinosaurs").
- **The week on one page.** "This week's page" on the grown-ups' card (or
  `python3 -m chard report --week`) makes a page on the computer and opens it: anything worth
  a talk first, with the words; time at the computer day by day; what they did and for how
  long; homework time and how often something else was reached for; stars; the pictures they
  made; what they looked up; what they told each character they like. It is a file on that
  computer and is sent nowhere.
- **Characters that know this child.** They are not the same for every child. Each remembers
  what it was told and brings it up; they greet by name, notice an absence ("I missed you!
  3 days!"), ask for more of the favourite thing and suggest the one hardly touched this
  week; each has a mood for the day (playful, sleepy, curious) that changes what it does
  with itself, swayed by how much play there was yesterday; a child can rename any of them ("I'll call you Rusty") and it answers to that from then
  on; a pet warms up over many pats; and no joke or line is repeated until the rest have
  been used. All of that works with AI switched off. With it on, they also remark on what is
  on the screen.
- **Browsing together.** When a page has been open a little while, a character that can see
  the window comes over and says something about *that* page (each new article or video
  counts afresh, with a pause between remarks so it never nags): what was searched for, or what
  the page is about from its title ("Volcano. I like this one."). It keeps the topic and brings
  it up another day ("Shall we draw a volcano?"). No AI is involved; with AI allowed it also
  reads the page and remarks on what it says. What was looked up goes in the week's map. After
  a long run of videos the cat suggests making something instead; the owl's firmer limits on
  time-sink sites (a warning, then the tab is closed for a while) are the Teacher's own rules
  and its settings.
- **A start page of their own.** The browser opens on a page the system makes for this child:
  a greeting by name, a search box that asks a children's search engine, big pictures for the
  places worth going, and "You were looking at…" from what they searched for and read, to
  pick up where they left off. With "only chosen websites" on, it offers only those.
- **A brake on flicking.** Eight pages in four minutes on a video or social site, each left
  within seconds, is flicking rather than watching: the cat comes over and suggests picking
  one, and the day's report mentions it. Watching things through, or hopping about an
  encyclopedia, is left alone.
- **The websites families use, working.** The browser is current Chromium with the formats
  the big sites need (H.264, AAC, VP9, AV1, Opus). `image/test/websites.py` opens YouTube,
  Khan Academy, Google Docs, Instagram, X and Netflix in it and checks each arrives; the booted
  test image runs that on itself, in the real browser, through the family filter and the
  children's policies. For protected films (Netflix, Disney+ and the like) the browser needs
  Google's Widevine module, which cannot be shipped in the image, so on an ordinary PC
  `desktop/films.sh` fetches it from Google the first time the browser starts, checks its
  fingerprint, and it is there from the next start; nobody has to do anything. Google
  publishes none for ARM Linux, so on ARM machines protected films do not play.
- **Brothers and sisters.** "Add a child" on the card gives another child a world of their
  own on the same computer: their name, what the characters remember of them, their week and
  weekly page, their screen time, their drawings, their browser and its sign-ins. With more
  than one, the screen asks "Who is here today?" at the start, and again when anybody tells a
  character "It's someone else!". The limits a grown-up sets apply to each of them, and the
  week's page has a part for each child.
- **Break now.** One press on the card's second page (dinner, bath, visitors) and the screen
  says "Break time. Back soon." until the PIN is given, or for a quarter of an hour if there
  is no PIN. Nothing is closed; it is all there afterwards.
- **Limits that hold.** Bedtime, screen time, the clock's place, chosen websites, the family
  name-lookup filter and the PIN live in files only root can write, on a read-only system.
