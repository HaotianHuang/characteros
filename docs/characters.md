# Characters

[← All docs](README.md)

| Pack | Who | Hands |
|---|---|---|
| `fox`, `bunny`, `pup` | Pets with a life of their own. They almost never speak. The first one welcomes a new user. | none |
| `companion` | A tabby cat. Comes to look at what you are doing and remarks on it; pleads with the owl. | none |
| `sage` | The Owl: a grown-up's companion in thought. Reads along, converses, keeps the notebook. For grown-ups only. | none |
| `teacher` | The same owl as a child's teacher. Warns, then closes time-sink tabs and blocks the site. | tabs, blocks, windows |
| Doodle | The child's own drawing, made into a pack by `chard/doodle.py` and kept in `~/.local/share/characteros/characters/doodle`. A pet's rules without the AI. | none |
| `apple`, `mommy` | Earlier drawn-art packs, not in the cast a household chooses from. `mommy` is for grown-ups only. | none |

A pack is rules, not code: `on` an event, `if` a condition, `do` some steps. Idle rules give
a character things to do when nothing is asking for it, picked at random by weight. Rules
can match on memory (`strikes_today`), the clock (`hours`), the app in front (`app_id`),
and chance.

**A body, not a camera.** A character only perceives what its body could.

- Asleep, it notices touch and little else. The owl sleeps at night and misses what you do then.
- Each has an eyesight range (`senses.sight` in `pack.json`; the owl sees the whole screen).
- To read a page it must be standing at that window. A glance at the screen is cropped to
  what is around it. If it could not see anything, it says nothing rather than guess.
- They hear each other from anywhere, and smell a treat.
- They step out from in front of the window you are using, and sleep, wake, play with each
  other and ask for attention on their own. Only two at a time stand on one window; the next
  comes and stands beside it.

**Permissions.** Everything a character senses or does goes through the daemon, which checks
what you granted. `python3 -m chard --pack characters/fox install` asks in plain words.
Every attempt is journaled: `python3 -m chard journal`. `python3 -m chard undo` puts back a
window a character moved, and `python3 -m chard report` sums up the day for a grown-up.

**Memory.** Each character keeps what it did and when, plus short notes on what you like,
in a database on the machine: `python3 -m chard --pack characters/teacher memory show|forget`.

**The brain.** Lines beyond the written ones come from the AI the person chose with
`./vm/set-key.sh` (Claude, where `brain_model` in a pack's settings picks the model, or any
OpenAI-compatible service and the models they picked there). Whatever is sent
(page text, a cropped screenshot, notes) is written to the journal first, and screenshots
are kept beside it. Without credentials the characters use their written lines. Nothing is
asked of the model while you are away from the computer: an empty room gets no remarks. Each
character asks for at most sixty lines a day (`ai_lines_a_day`), then uses its written ones.

**Voices.** Each character has its own pitch and speaks in blips, one per letter. With
"Read aloud" on, lines are spoken in words by espeak-ng for a child who cannot read yet.
