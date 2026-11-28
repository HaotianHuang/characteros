# Developing: the VM, recordings, and what the Fox took in

[← All docs](README.md)

```bash
./vm/up.sh                                     # create and provision the Fedora VM
python3 tests/all.py                           # every test: logic here, lint and desktop tests in the VM
python3 bridge/run.py --timeout 900 -- python3 tests/vm/monkey.py 10   # ten minutes of a child pressing everything
limactl shell characteros python3 image/test/websites.py   # do YouTube, Khan Academy, Docs, X, Instagram load?
limactl shell characteros python3 vm/live.py   # the session, on a screen you can watch
```

Live desktop: <http://localhost:6080/vnc.html?autoconnect=1&resize=scale&port=5901>.
In live mode the dock has a **record** button (the ring, at the foot of the rail; F10 does the
same). While it is on, the screen is kept twice a second with everything the characters say,
and a **note** button beside it takes a typed note ("this should have asked first") with
the moment it was about. Sittings go to `recordings/` (not committed), and
`limactl shell characteros python3 vm/playback.py` lays the latest one out in its
`review/` folder: a timeline, a sheet of pictures around each note, and the whole sitting
as a storyboard. That is how to show Claude, or anyone, what you mean.

**What the Fox took in, as text.** To paste the past hour, day, week or all of it into another
AI, or to judge how much of what happened the Fox picked up, run this on the Mac:

```bash
vm/context.sh hour        # or day | week | all; --brief leaves out what was sent with each question; --save keeps a copy in context/
```

It goes straight onto the Mac's clipboard as Markdown. Inside the desktop, the page of what they
remember (Settings) has the same four buttons under **Copy what the Fox took in**, and a link to
save it as a file. It is made by `chard/context.py` (`python3 -m chard.context day`) from what is
already kept: in order, what you read, asked and opened, what the Fox answered at once and after,
what it did (pointed at, looked up, opened), what it made of each page, the notebook and the
library; then, for each question, exactly what went to the AI with it (long passages shortened).
Nothing new is written down to make it.

**One moment, rebuilt.** `vm/context.sh at 20:15` (or `"yesterday 8pm"`, `"30m ago"`) copies what
was in front of you in the browser then (the page, the words on the screen, what was under your
eyes and pointer, what had held you), the pages before it, what happened in the ten minutes
before and the five after, and what went into the library. The browser sense lets go after
twenty minutes, so the daemon keeps a few lines every fifteen seconds when the screen changed
(`chard/rewind.py`, `rewind.jsonl`, a week, never a private page). The memory page lists it and
has a box to rebuild any moment.

**For another AI on the Mac.** `mac/context-mcp.py` is a local MCP server (stdio, no packages)
that answers the same things from the VM: `fox_context` (a span), `fox_moment`, `fox_search`
(the library), `fox_model` and `fox_now`. It only reads. To add it to Claude Code:

```bash
claude mcp add characteros -- python3 "$PWD/mac/context-mcp.py"     # from the repository root
```

**The night's digestion.** Once a night (after four in the morning while you are away, or the
morning after if the computer slept), the day as the shorter copy has it goes to Claude, with
the journal recording what was sent (`chard/digest.py`). Back come the claims worth keeping, the
people in it, the ideas you were turning over, where it went against something before, and
changes to **the Fox's model of you**: short lines (what you're working on, into, who is in your
life and reading, how you think, questions left open) that the Fox has in mind when you ask it
something. The model is on the memory page, line by line: change a line or add your own and it
is yours, and the night never changes or drops it. No guesses at health, politics, religion,
sexuality or money. Kept in `model-of-you.json` and `digests/<day>.json`.

**How well it keeps the day, scored.** The same night, Claude writes five questions you might ask
tomorrow ("that post about someone's dad") with the words any right answer needs, and three
guesses at what you will do tomorrow. The Fox answers its quiz as it would the morning after,
once the twenty minutes have passed: from what its library brings up for those words and its
model of you, with no AI. The share it would know is its context score; the next night its
guesses are scored against the day that came. Both are in the export and on the memory page,
night by night. (On one real day in testing it scored 40%: two of five.)
It uses `vm/live-settings.json`, where everything happens in seconds instead of minutes, and
"Turn off" only pretends. Set `CHARACTEROS_FAKE_TIME=12:00` before the command to see it at
another time of day.
