# Making a character

A character is a folder. Copy `fox/` and change it; nothing here is code.

| File | What it holds |
|---|---|
| `pack.json` | Its id, name, the permissions it asks for, how it looks and sounds, how far it sees |
| `persona.md` | Who it is, in a few lines. Sent to the AI model when it thinks of a line |
| `rules.json` | What it does: a list of rules |
| `settings.json` | Numbers and lists the rules refer to as `@name`; the user can override them |
| `sprites/` | Its drawings: `idle_0.png`, `walk_0.png` … `python3 art/draw.py make <id> --species cat` |

```json
{
  "id": "moss",
  "name": "Moss",
  "permissions": ["windows.read", "memory.keep"],
  "senses": {"sight": 420},
  "audience": "everyone",
  "body": {"renderer": "sprites", "pixel": true, "height": 108,
           "voice": {"pitch": 700, "wave": "triangle"}}
}
```

`senses.sight` is how far it sees, in pixels; leave it out for a character that sees the
whole screen. `"audience": "grownup"` keeps it off a child's computer.

## Rules

```json
{"on": "tab.dwell", "if": {"host": "@timesinks"}, "after": "@dwell_seconds", "chance": 0.5,
 "do": [{"walk_to_window": true}, {"say": "{duration} on {host}."}]}
```

A rule runs its steps when its event happens and its conditions hold. A rule that uses a
permission the pack did not ask for is refused when the pack loads.

**Events (`on`)**

| Event | When |
|---|---|
| `idle` | Nothing is asking for it. One idle rule is picked, weighted by `chance` |
| `window.opened`, `focus.dwell`, `focus.changed` | A window appears; the same window stays in front (`seconds`); it changes |
| `site.soon`, `tab.over_budget` | Five minutes of a site's daily allowance are left (`{site}`, `{time_left}`); it ran out and the tab was closed |
| `page.hopping` | Page after page on a video or social site with hardly a look at any (eight inside four minutes) |
| `page.dwell` | The same page stays in front (`seconds`); a new video or article on the same site starts again |
| `tab.dwell`, `tab.changed`, `tab.blocked`, `tab.not_allowed` | The same site stays in front; it changes; a blocked site was reopened; a site not on the household's list was closed |
| `character.petted`, `.hopped`, `.grabbed`, `.thrown`, `.dropped`, `.placed`, `.fell`, `.landed`, `.pulled_off`, `.handed` | What happened to its own body (`.handed`: a window dragged onto it, with `back`, where it was, and `at`, where they let it go) |
| `peer.<name>` | Another character announced `<name>`, used its hands, or had something happen to it |
| `treat.dropped`, `ball.dropped` | A treat landed, or the ball came to rest (`$x`, `$prop`). A treat is smelled and a bouncing ball heard from anywhere, by anyone awake |
| `user.away`, `user.back`, `user.active` | You stepped away; came back; have been at the keyboard `seconds` |
| `user.said` | You typed something to this character. A `think` step then sees your words |
| `bedtime.soon`, `limit.soon`, `bedtime`, `morning` | The household's bedtime and screen-time limit |
| `homework.start`, `homework.strayed`, `homework.done` | Homework time begins (`{time_left}`); something else was tried and shut; it is over |
| `page.unkind`, `page.secret` | On a child's computer: cruel words, or a message asking for secrets, photos or an address, on the social site in front. Only a character near enough to see that window hears of it |
| `break.start`, `break.over` | A grown-up called a break from their card, and it has ended |
| `task.set`, `task.strayed`, `task.enforce`, `task.enforced`, `task.excused`, `task.done` | A grown-up said what they are meant to be doing (`{what}`); they have wandered to a place time goes (`{host}`; `{what}` is the goal, or what the system saw them working on); they stayed, so whoever has hands shuts the tab and brings the work back; that was done; they said it is a break; they said they are done |
| `pilot.start`, `pilot.kept`, `pilot.undone`, `pilot.nothing` | It has dropped in, with a cursor of its own, to write a line where they are writing; they kept the line; they took it back; it could think of nothing to write |
| `act.close_window`, `act.close_tab`, `act.done`, `act.handed_on`, `glance.look` | They asked for something to be done: shut this window, this tab; it was done; whoever was asked has handed it to the one with hands. And: it has just looked up at the screen unasked (a `think` step with `see: ["screen"]` gets that look) |
| `first.meeting` | The first time it meets this user |
| `system.updated` | The desktop has started on a newer version of the system than last time (one character hears it) |
| `session.start` | The desktop has just started and it has met this user before (one character hears it) |
| `goodbye` | The user said yes to "Turn the computer off?"; there are a few seconds to say something |
| `clock.unset` | At start-up, while nobody has told the computer where in the world it is |

**Conditions (`if`)**: `app_id`, `title_contains`, `host` (a domain or list), `said_contains`
(words in what the user said; for `user.said` only the first rule that fits answers), `hours`
(`[22, 7]`), `strikes_today` (`[1, 2]`; `[3, null]` for three or more).
`mood` (`"playful"`, `"sleepy"`, `"curious"`, or a list) holds on days it feels that way (`{mood}` in a line).
`knows` (`"favourite"`, `"a_like"`, `"untried"`, `"name"`, or a list) holds once it has that to go on, and
`away_days` (`[2, null]`) when it last saw anybody that long ago.
`remembered` counts moments kept with a `remember` step: `{"pet": 25}` holds on the 25th pat
ever, `{"best_friend": [1, null]}` once there has been one. That is how a pet warms to you over weeks.
`"host": "@learning_sites"`, `"@video_sites"`, `"@search_sites"` and `"@social_sites"` are known kinds of site unless a pack's settings say otherwise.
`every` (seconds) keeps a rule from running more often than that, whatever happens.
`after` waits until the event's `seconds` reach a number, once per visit. `chance` on a
rule other than `idle` is the probability it fires. `interruptible` lets a long wait be cut
short by anything the character has a rule for.

**Steps (`do`)**

| Step | What it does | Needs |
|---|---|---|
| `say` | A speech bubble. `seconds`; `"hold": false` leaves it up and carries on. Given a list, it says the one it has said least: no repeats until it has been through them all | |
| `think` | Asks the AI model for a line. `see: ["page", "screen"]`, `learn: true` | `cloud.model`, and `browser.page.read` / `screen.see` to look |
| `anim`, `emote`, `sound`, `hop` | A pose; a sign over its head (`heart`, `!`, `?`, `dots`); a noise; a jump. `"anim": "hide"` needs no drawing: it ducks behind the dock | |
| `wait`, `wait_for` | Pause (`2` or `[3, 6]`); pause until an event reaches it, or `timeout` | |
| `take_topic` | Keep what the page in front is about (its search, or its title), to bring up later | `browser.tabs.read` |
| `take_nickname` | Take the name they just gave it ("I'll call you Rusty"); `{my_name}` is that from then on | |
| `confide` | Note, for the grown-up's weekly page, that they told it about something (`"feeling sad"`). The words are not kept | |
| `take_like` | Keep the thing they just said they like ("I like dinosaurs"). Only the character told knows it | |
| `ask_name`, `take_name` | Ask what to call the user; or keep the name they just said ("my name is Sam"). It stays on the computer | |
| `walk_to`, `walk_home`, `wander`, `walk_to_dock`, `set_home` | Getting about. `"walk_to_dock": "draw"` stands beside that app's picture | |
| `walk_to_window`, `hop_on_window`, `look_at_window` | Climb onto the window in question, or any; turn to face it | `windows.read` |
| `approach`, `announce` | Go to the character the event came from (or `"any"`); tell the others something | |
| `remember` | Keep a moment (`"pet"`, `"offence"` …) in its memory | `memory.keep` for it to last past a restart |
| `take`, `nudge` | Eat a treat (`"$prop"`); knock the ball back toward the middle. The rule stops if another got there first, or the ball has had three knocks | |
| `bring_work` | Bring back what they were working on (the event's `work`): its tab to the front of the browser, or its window to the middle, ridden there | `windows.focus`, and `windows.move` to haul it |
| `focus_window`, `focus_work`, `fetch_work` | Bring a window forward; the user's work; drag it to the middle first | `windows.focus`, `windows.move` |
| `give_back` | Ride a window the user handed it (`character.handed`) back to where they had it; left alone if they have moved it since | `windows.move` |
| `drag_window`, `close_window` | Move a window (`[x, y]` or `"off_right"`); close it | `windows.move`, `windows.close` |
| `close_tab`, `block_site` | Close the tab; block the site for some minutes (`per_strike` adds more) | `browser.tabs.close`, `network.block` |

Any step can carry `"with_peers": true` (only when other characters are present),
`"if_happened": true|false` (after a `wait_for`), `"if_thought": true|false` (after a `think`)
`"if_named": true|false` (whether it knows the user's name), or `"if_knows"` / `"if_knows_not"` (`"a_like"`, `"favourite"` …).

In `say`, these are filled in: `{host}`, `{duration}`, `{minutes}`, `{time_left}`,
`{block_minutes}`, `{strikes_today}`, `{nth_today}`, `{page_topic}` (what the page in front is about: "Volcano"), `{a_topic}` (one it saw them look at before),
`{a_like}` (something this child told it they like), `{favourite}` and `{untried}`
("drawing", "writing": what the system has seen them do most, and hardly at all, this week; `{untried_app}` is its dock
picture), `{away_days}`, `{days_known}`, `{my_name}` (the name this child gave it, else its own), `{drawings}`, `{week_stars}` and `{week_stars_text}`, `{stars}` and `{stars_text}` ("3 stars": the `star` moments
it has remembered today), and the user's name as `{name}`, `{comma_name}` (", Sam") or
`{name_comma}` ("Sam, "), each empty until it is known.

## What a character cannot do

It cannot reach the computer except through these steps, and each use of its hands is
checked against what the user granted and written to the journal. What it sees is limited
to what its body could see: asleep, far away or shooed, an event never reaches its rules.
