# After dark

[← All docs](README.md)

Nothing here says anything. It is there to be noticed, or not.

- **Tonight's moon.** The night wallpaper's moon is that night's real phase, lit on the side
  it is lit from where the computer is (the time zone says which hemisphere), so over a month
  it waxes and wanes (`moon_phase` in `chard/skyart.py`).
- **Shooting stars.** Rarely, between nine at night and five in the morning, a pixel shooting
  star crosses the bare sky, never over a window. The Fox, awake and free, turns and follows
  it with its eyes; asleep, an ear twitches. The start page keeps one quiet line about it in
  the morning (`shell/meteor.py`). `desktop/poke.py star` sends one now.
- **Meteor showers and its own stars.** On the real peak nights of the year's great showers (the
  Geminids, the Perseids, the Leonids and the rest, each only on the side of the world that sees
  it), the stars come several times as often, and the morning names the night: "It was the night
  of the Geminids." And the night sky has the stars everyone knows from where the computer is:
  the Southern Cross and its Pointers from the south, the Plough from the north (`ASTERISMS` in
  `chard/skyart.py`).
- **It looks at the moon.** At night, where the moon is not behind a window, the Fox sits now
  and then and looks up at it for a while; at dawn and dusk, toward the low sun. The night's
  first look is kept in its notebook ("At 11:40 pm it sat a while looking up at the moon.").
  `poke.py gaze`.
- **The Fox dreams.** Asleep on a grown-up's desk, now and then a small bubble rises over its
  back with one word from what you read together today, and fades (`shell/dream.py`,
  `chard/dreams.py`). Burning a page takes it out of its dreams too. `poke.py dream`.
- **Its nights, in the notebook.** One entry a night, kept up to date as it goes: the stars
  that went over, whether it saw them, what it dreamt of. So "how did you sleep?" has a true
  answer. Beside each night is a tiny drawing of that night's moon, as it was ("waxing
  gibbous", on hover), and the morning's start page has it beside its line about the night.
- **The fire.** At night the hearth throws a warm, flickering pool of light along the floor.
  Over about three hours it burns down to embers; when it is low and the Fox is awake and
  free, it trots over, nudges the logs, and sits a moment watching the fire take again
  (`shell/hearth.py`). Asleep, it lets it burn down, so the morning often begins with it
  seeing to the fire. And if it drops off to sleep across the room at night, it gets up
  again, pads over and curls up by the fire instead, facing the warmth (once a sleep:
  moved, it stays where it is put). `poke.py embers`.
- **The real sun.** The day behind the windows follows the real sunrise and sunset where the
  computer is: its time zone names a city, the system's zone table gives where that is, and
  the date does the rest; nothing is asked for or sent (`chard/sun.py`). Dusk comes when the sun
  goes down, in a Melbourne December and a London January alike.
- **Up for the sunrise.** Once a day, at the real sunrise, the Fox gets up, even from sleep,
  stretches, and sits a while facing the sun coming up over the edge of the world; then it
  curls up again. The night's entry in the notebook and the morning's start page say so: "At
  5:58 am it got up to watch the sun rise." `poke.py sunrise`.
- **The seasons.** Rarely, by day, something of the season drifts down the bare sky: a blossom
  petal in spring, a leaf in autumn. It settles on the floor a while; near the Fox, it turns to
  look, and close by it sniffs at it. On a summer's dusk a few fireflies wander low over the
  floor. The hemisphere comes from the time zone (`shell/season.py`). `poke.py petal`, `leaf`,
  `fireflies`.
  (`tests/vm/star.py` covers all of this, beside live mode.)
