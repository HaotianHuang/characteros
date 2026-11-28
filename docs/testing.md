# How it is tested

[← All docs](README.md)

| What | Where it runs | What it shows |
|---|---|---|
| `tests/unit/` (about 963 tests, 40 seconds) | On the Mac, plain Python | The rules, limits, senses, pages and maths, with fake screens and browsers |
| lint (`pyflakes`) and a start-up check | In the VM, and a unit test | Slips in the daemon's long start-up, which only runs for real on a desktop |
| `tests/vm/*.py` (55 of them) | The dev VM, a real compositor, the real apps and browser | Each feature end to end: the Fox alone answering with its cursor, the Owl when added (reading along, a selection, the notebook, the library, the desk put back, a note in the margin), a grown-up's own world behind the PIN, the Fox's hands (showing how, leading, two seats at once), the post, its own browser and the night shift, homework time, site limits, the kind-words watch, brothers and sisters, a drawing coming to life, real typing, crash recovery; and the desk that forgives and remembers (two-player pages and programs, the stack of pages, scrubbing its tail, the margin, recall, the fireplace, threads and gifts, the night and yesterday's sentence, the room's mood, depth; and after dark: the moon, shooting stars, dreams, the fire tended, sleeping by it, up for the sunrise, a petal; and where your eyes are, from a stand-in for the Mac's camera) |
| `tests/vm/monkey.py` | The dev VM | Minutes to half an hour of a child pressing everything at random: no crash, no growth in memory |
| `tests/vm/realweb.py`, `image/test/websites.py` | The dev VM, with the internet | The cat keeping company on real Wikipedia, a real search and a real YouTube video; the big sites loading |
| `vm/simulate.py`, `vm/timelapse.py` | The dev VM, with the internet and an AI key | Pretend people at the real session for half an hour and more, by pointer and keyboard over the remote-desktop connection: a family (`SIM_STORY=family`), or one grown-up's evening of reading with the Owl (`SIM_STORY=reader`). Everything said is written down and the screen filmed for a time-lapse. Recordings of both are in `sim/` |
| `image/test/checks.py`, run by the boot beacon | The booted OS itself (ARM in a Mac VM; x86-64 in an emulated PC) | The installed system as it first starts (the Owl, the notebook, quiet, the big websites), then set up for a child and used as a child would use it, the family filter, sudo limits, the disk, sound, films, an update to a newer version |

Not tested, because it cannot be from here: real hardware (graphics, Wi-Fi, sound by ear,
laptop keys, sleep), an actual Netflix film (needs an account), and a published image to
update from.
