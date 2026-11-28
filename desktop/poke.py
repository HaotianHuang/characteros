#!/usr/bin/env python3
"""Pokes the running desktop from a key binding or a script.

  poke.py treat            toss a treat onto the desktop
  poke.py star             a shooting star over the bare sky, now (at night they come by themselves, rarely)
  poke.py dream [word ...] the Fox, asleep, dreams now (of these words, or of what was read today)
  poke.py embers           the little fire burnt down to embers (the Fox, awake, will see to it)
  poke.py bed              the Fox, asleep across the room, goes to curl up by the fire now (at night it does, by itself)
  poke.py sunrise          the Fox gets up to watch the sun rise, now (it does, by itself, at the real sunrise)
  poke.py gaze             the Fox, awake, sits and looks up at the moon (at night it does, now and then)
  poke.py petal | leaf [x] a petal (spring) or a leaf (autumn) drifts down the bare sky, now
  poke.py fireflies        a few fireflies over the floor, as on a summer's dusk
  poke.py shoo [minutes]   send every character away (default: an hour)
  poke.py back             call them back
  poke.py sound [on|off]   the characters' noises; no argument flips them
  poke.py away | returned  what swayidle reports when you leave and come back
  poke.py talk             open the Fox's box to say something to it (pressed again, it closes)
  poke.py ask              ask the companion about the text that is selected, in any window
  poke.py look             ask it to look at what is on the screen with you (a picture, a chart, a film)
  poke.py notebook         open the notebook you and it keep
  poke.py record           start or stop recording what you do, to show someone (see desktop/record.py)
  poke.py note "..."       leave a note in the recording
  poke.py pilot stop       a character doing a job on the screen lets go (Esc does this)
  poke.py pilot do <job>   the Fox does a small job on the screen for you (show <how>: shows you how)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chard.stage import SocketStage  # noqa: E402

what = sys.argv[1] if len(sys.argv) > 1 else ""
stage = SocketStage()
if what == "treat":
    stage._send(cmd="drop", kind="treat", **({"x": float(sys.argv[2])} if len(sys.argv) > 2 else {}))
elif what == "embers":
    print(stage._send(cmd="fire", fuel=0))
elif what == "dream":
    print(stage._send(cmd="dreams", now=True, **({"words": sys.argv[2:]} if len(sys.argv) > 2 else {})))
elif what == "star":
    print(stage._send(cmd="meteor"))
elif what in ("petal", "leaf"):
    print(stage._send(cmd="drift", kind=what, **({"x": float(sys.argv[2])} if len(sys.argv) > 2 else {})))
elif what == "sunrise":
    print(stage._send(cmd="sunrise"))
elif what == "gaze":
    print(stage._send(cmd="gaze"))
elif what == "bed":
    print(stage._send(cmd="fire", bed=True))
elif what == "fireflies":
    print(stage._send(cmd="fireflies"))
elif what == "shoo":
    stage._send(cmd="shoo", minutes=float(sys.argv[2]) if len(sys.argv) > 2 else 60)
elif what == "back":
    stage._send(cmd="back")
elif what == "sound":  # on, off, or toggle
    how = sys.argv[2] if len(sys.argv) > 2 else "toggle"
    stage._send(cmd="sound_settings", on={"on": True, "off": False}.get(how, "toggle"))
elif what in ("away", "returned"):
    stage.signal(what)
elif what == "talk":     # the Fox's box, to say something to it, wherever you are (again: it goes)
    stage.signal("talk.open")
elif what == "ask":      # "what do you make of this?", about the text that is selected
    stage.signal("ask.selection")
elif what == "look":     # "look at this with me": whatever is on the screen, text or not
    stage.signal("ask.screen")
elif what == "line":     # what a character just wrote: poke.py line keep | undo
    stage.signal("line." + (sys.argv[2] if len(sys.argv) > 2 else "keep"))
elif what == "record":   # start or stop recording a sitting (where a recordings folder is set up)
    stage.signal("record.toggle")
elif what == "note":     # leave a note in the recording: poke.py note "this should ask first"
    stage.signal("record.note", text=" ".join(sys.argv[2:]))
elif what == "notebook":
    stage.signal("notebook.open")
elif what == "pilot":    # poke.py pilot stop | yes | no | do <job> | show <how to>
    stage.signal("pilot." + (sys.argv[2] if len(sys.argv) > 2 else "stop"), what=" ".join(sys.argv[3:]))
else:
    sys.exit(__doc__)
